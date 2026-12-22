"""DataUpdateCoordinator for Garmin MapShare."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
import logging
from typing import Any
from urllib.parse import quote

import async_timeout
import httpx

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    CONF_ASSIGNED_DEVICE_ID,
    CONF_LINK_NAME,
    CONF_LINK_PASSWORD,
    DOMAIN,
    LOCATE_HOST,
    LOCATE_PENDING_TIMEOUT,
    LOCATE_STORAGE_VERSION,
)
from .kml_fetch import KmlFetch

_LOGGER = logging.getLogger(__name__)

BROWSER_HEADERS = {
    "Accept-Language": "en-US,en;q=0.9",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/159.0.0.0 Safari/537.36"
    ),
}


def _parse_feed_utc(value: Any) -> datetime | None:
    """Parse a MapShare Time UTC string or ISO timestamp into a timezone-aware UTC dt."""
    if not value:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if not text:
        return None
    for fmt in ("%m/%d/%Y %I:%M:%S %p", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(text)
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


class _HiddenInputParser(HTMLParser):
    """Extract hidden <input> name/value pairs from MapShare HTML."""

    def __init__(self) -> None:
        super().__init__()
        self.fields: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "input":
            return
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if attr_map.get("type", "").lower() != "hidden":
            return
        name = attr_map.get("name")
        if name:
            self.fields[name] = attr_map.get("value", "")


class MapShareCoordinator(DataUpdateCoordinator[dict[str, dict[str, str | int]]]):
    """Coordinator for Garmin MapShare polling and locate requests."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the coordinator."""
        _LOGGER.debug("MapShareCoordinator: %s", entry.data)

        self.entry = entry
        self.mapshare = KmlFetch(
            hass, entry.data[CONF_LINK_NAME], entry.data.get(CONF_LINK_PASSWORD)
        )
        self.map_link_name: str = entry.data[CONF_LINK_NAME]
        self.map_link_password: str | None = entry.data.get(CONF_LINK_PASSWORD)
        raw_device_id = entry.data.get(CONF_ASSIGNED_DEVICE_ID)
        self.assigned_device_id: str | None = (
            str(raw_device_id).strip() if raw_device_id is not None else None
        ) or None
        self.raw_values: dict[str, dict[str, str | int]] = {}
        self.last_locate_requested_utc: datetime | None = None
        self._store: Store[dict[str, Any]] = Store(
            hass,
            LOCATE_STORAGE_VERSION,
            f"{DOMAIN}_{entry.entry_id}_locate",
        )

        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}-{entry.data[CONF_LINK_NAME]}",
            update_interval=timedelta(minutes=10),
        )

    async def async_load_locate_state(self) -> None:
        """Load persisted locate request state from storage."""
        data = await self._store.async_load()
        if not isinstance(data, dict):
            return
        parsed = _parse_feed_utc(data.get("last_locate_requested_utc"))
        self.last_locate_requested_utc = parsed

    async def _async_save_locate_state(self) -> None:
        """Persist locate request state to storage."""
        payload = {
            "last_locate_requested_utc": (
                self.last_locate_requested_utc.isoformat()
                if self.last_locate_requested_utc is not None
                else None
            )
        }
        await self._store.async_save(payload)

    def get_last_location_utc(self, imei: str | None = None) -> datetime | None:
        """Return the latest location UTC timestamp for a given IMEI or across all devices."""
        if imei is not None:
            values = self.raw_values.get(imei)
            if not values:
                return None
            return _parse_feed_utc(values.get("Time UTC"))

        latest: datetime | None = None
        for values in self.raw_values.values():
            dt = _parse_feed_utc(values.get("Time UTC"))
            if dt is not None and (latest is None or dt > latest):
                latest = dt
        return latest

    def is_locate_waiting(
        self, imei: str | None = None, now: datetime | None = None
    ) -> bool:
        """Return True if a locate request is still waiting (<5 days and no newer location)."""
        last_req = self.last_locate_requested_utc
        if last_req is None:
            return False

        current_utc = (
            now.astimezone(timezone.utc)
            if now is not None
            else datetime.now(timezone.utc)
        )
        if (current_utc - last_req) >= LOCATE_PENDING_TIMEOUT:
            return False

        last_loc = self.get_last_location_utc(imei=imei)
        if last_loc is not None and last_loc >= last_req:
            return False

        return True

    async def _async_update_data(self) -> dict[str, dict[str, str | int]]:
        """Fetch data from API endpoint."""
        async with async_timeout.timeout(10):
            self.raw_values = await self.mapshare.fetch_data()
            return self.raw_values

    async def async_locate_device(
        self, device_id: str | None = None, imei: str | None = None
    ) -> dict[str, Any]:
        """Trigger Map/LocateDevices using the cookie-jar MapSharePassword flow."""
        target_id = (device_id or self.assigned_device_id or "").strip()
        if not target_id:
            raise HomeAssistantError("No assigned_device_id configured for locate")

        if self.is_locate_waiting(imei=imei):
            raise HomeAssistantError(
                f"Locate request already pending for device {target_id} "
                f"(requested at {self.last_locate_requested_utc.isoformat()})"
            )

        encoded_token = quote(self.map_link_name, safe="")
        page_url = f"{LOCATE_HOST}/share/{encoded_token}"
        password_url = f"{LOCATE_HOST}/mapshare/{encoded_token}/Map/MapSharePassword"
        locate_url = f"{LOCATE_HOST}/{encoded_token}/Map/LocateDevices"

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                # 1. Load share page to collect initial cookies and hidden inputs.
                get_resp = await client.get(
                    page_url,
                    follow_redirects=True,
                    headers={
                        **BROWSER_HEADERS,
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    },
                )
                get_resp.raise_for_status()

                parser = _HiddenInputParser()
                parser.feed(get_resp.text)
                form_fields = parser.fields
                form_fields.setdefault("mapshareNamepart", self.map_link_name)
                if self.map_link_password is not None:
                    form_fields["mapsharePassword"] = self.map_link_password

                # 2. Submit password form without following redirects so Set-Cookie stays in jar.
                auth_resp = await client.post(
                    password_url,
                    data=form_fields,
                    follow_redirects=False,
                    headers={
                        **BROWSER_HEADERS,
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                        "Origin": LOCATE_HOST,
                        "Referer": page_url,
                    },
                )
                if auth_resp.status_code not in (200, 302, 303):
                    auth_resp.raise_for_status()
                if auth_resp.status_code == 200 and "mapsharePassword" in auth_resp.text:
                    raise HomeAssistantError(
                        "MapSharePassword authentication failed (password form returned)"
                    )

                # 3. Trigger LocateDevices with cookies from the jar.
                locate_resp = await client.post(
                    locate_url,
                    data={"deviceIds": target_id},
                    follow_redirects=True,
                    headers={
                        **BROWSER_HEADERS,
                        "Accept": "application/json, text/javascript, */*; q=0.01",
                        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                        "Origin": LOCATE_HOST,
                        "Referer": page_url,
                        "X-Requested-With": "XMLHttpRequest",
                    },
                )
                locate_resp.raise_for_status()

                body_text = locate_resp.text
                _LOGGER.debug(
                    "LocateDevices for %s returned %s: %s",
                    target_id,
                    locate_resp.status_code,
                    body_text,
                )
                try:
                    parsed: Any = locate_resp.json()
                except ValueError:
                    parsed = body_text

                if isinstance(parsed, dict):
                    if parsed.get("success") is False or parsed.get("error"):
                        raise HomeAssistantError(
                            f"LocateDevices rejected request for {target_id}: {parsed}"
                        )

                self.last_locate_requested_utc = datetime.now(timezone.utc)
                await self._async_save_locate_state()
                self.async_update_listeners()
                return {"status": locate_resp.status_code, "response": parsed}
        except httpx.HTTPError as err:
            raise HomeAssistantError(
                f"Locate request failed for device {target_id}: {err}"
            ) from err