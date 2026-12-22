"""Tests for the Garmin MapShare button platform."""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.garmin_mapshare.button import (
    MapShareAttachedLocateButton,
    MapShareStandaloneLocateButton,
    async_setup_entry,
)
from custom_components.garmin_mapshare.const import (
    CONF_ASSIGNED_DEVICE_ID,
    CONF_LINK_NAME,
    DOMAIN,
    LOCATE_PENDING_TIMEOUT,
)
from custom_components.garmin_mapshare.coordinator import _parse_feed_utc
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

IMEI_ONE = "100110011001100"
IMEI_TWO = "200220022002200"


def _make_coordinator(
    raw_values: dict,
    last_locate_requested_utc: datetime | None = None,
) -> MagicMock:
    coordinator = MagicMock()
    coordinator.map_link_name = "MyName"
    coordinator.raw_values = raw_values
    coordinator.last_locate_requested_utc = last_locate_requested_utc
    coordinator.async_locate_device = AsyncMock(return_value={"status": 200})

    def _get_last_location_utc(imei: str | None = None) -> datetime | None:
        if imei is not None:
            values = raw_values.get(imei)
            return _parse_feed_utc(values.get("Time UTC")) if values else None
        latest = None
        for values in raw_values.values():
            dt = _parse_feed_utc(values.get("Time UTC"))
            if dt is not None and (latest is None or dt > latest):
                latest = dt
        return latest

    def _is_locate_waiting(
        imei: str | None = None, now: datetime | None = None
    ) -> bool:
        req = coordinator.last_locate_requested_utc
        if req is None:
            return False
        current = now or datetime.now(timezone.utc)
        if (current - req) >= LOCATE_PENDING_TIMEOUT:
            return False
        loc = _get_last_location_utc(imei=imei)
        if loc is not None and loc >= req:
            return False
        return True

    coordinator.get_last_location_utc = _get_last_location_utc
    coordinator.is_locate_waiting = _is_locate_waiting
    return coordinator


@pytest.mark.asyncio
async def test_button_not_created_without_device_id(hass: HomeAssistant) -> None:
    """Ensure no button entity is added when assigned_device_id is omitted."""
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_LINK_NAME: "MyName"})
    coordinator = _make_coordinator(
        {
            IMEI_ONE: {
                "Device Type": "inReach Mini",
                "Map Display Name": "John Muir",
                "Time UTC": "8/26/2023 8:58:45 PM",
            }
        }
    )
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    added_entities = []
    await async_setup_entry(hass, entry, added_entities.extend)
    assert added_entities == []


@pytest.mark.asyncio
async def test_button_attached_when_single_device(hass: HomeAssistant) -> None:
    """Ensure button attaches to the single IMEI device and calls async_locate_device."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_LINK_NAME: "MyName", CONF_ASSIGNED_DEVICE_ID: "123456"},
    )
    coordinator = _make_coordinator(
        {
            IMEI_ONE: {
                "Device Type": "inReach Mini",
                "Map Display Name": "John Muir",
                "Time UTC": "8/26/2023 8:58:45 PM",
            }
        }
    )
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    added_entities = []
    await async_setup_entry(hass, entry, added_entities.extend)

    assert len(added_entities) == 1
    button = added_entities[0]
    assert isinstance(button, MapShareAttachedLocateButton)
    assert button.available is True

    await button.async_press()
    coordinator.async_locate_device.assert_awaited_once_with(
        device_id="123456", imei=IMEI_ONE
    )


@pytest.mark.asyncio
async def test_button_unavailable_while_waiting_and_available_after_update(
    hass: HomeAssistant,
) -> None:
    """Button is unavailable if last_loc < last_req (<5 days), then available after newer loc."""
    now = datetime.now(timezone.utc)
    req_time = now - timedelta(hours=1)
    old_loc = (req_time - timedelta(minutes=30)).strftime("%m/%d/%Y %I:%M:%S %p")

    raw_values = {
        IMEI_ONE: {
            "Device Type": "inReach Mini",
            "Map Display Name": "John Muir",
            "Time UTC": old_loc,
        }
    }
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_LINK_NAME: "MyName", CONF_ASSIGNED_DEVICE_ID: "123456"},
    )
    coordinator = _make_coordinator(raw_values, last_locate_requested_utc=req_time)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    added_entities = []
    await async_setup_entry(hass, entry, added_entities.extend)
    button = added_entities[0]
    assert button.available is False

    new_loc = (req_time + timedelta(minutes=5)).strftime("%m/%d/%Y %I:%M:%S %p")
    raw_values[IMEI_ONE]["Time UTC"] = new_loc
    assert button.available is True


@pytest.mark.asyncio
async def test_button_available_after_five_days_expired(hass: HomeAssistant) -> None:
    """Button becomes available again after 5 days even without a newer location."""
    now = datetime.now(timezone.utc)
    expired_req = now - timedelta(days=5, seconds=1)
    old_loc = (expired_req - timedelta(hours=1)).strftime("%m/%d/%Y %I:%M:%S %p")

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_LINK_NAME: "MyName", CONF_ASSIGNED_DEVICE_ID: "123456"},
    )
    coordinator = _make_coordinator(
        {
            IMEI_ONE: {
                "Device Type": "inReach Mini",
                "Map Display Name": "John Muir",
                "Time UTC": old_loc,
            }
        },
        last_locate_requested_utc=expired_req,
    )
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    added_entities = []
    await async_setup_entry(hass, entry, added_entities.extend)
    button = added_entities[0]
    assert button.available is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "raw_values",
    [
        {},
        {
            IMEI_ONE: {"Device Type": "inReach Mini", "Map Display Name": "One"},
            IMEI_TWO: {"Device Type": "inReach Mini", "Map Display Name": "Two"},
        },
    ],
)
async def test_button_standalone_when_zero_or_multiple_devices(
    hass: HomeAssistant, raw_values: dict
) -> None:
    """Ensure button uses its own device identifier when 0 or >1 devices exist."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_LINK_NAME: "MyName", CONF_ASSIGNED_DEVICE_ID: "123456"},
    )
    coordinator = _make_coordinator(raw_values)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    added_entities = []
    await async_setup_entry(hass, entry, added_entities.extend)

    assert len(added_entities) == 1
    button = added_entities[0]
    assert isinstance(button, MapShareStandaloneLocateButton)
    assert button.unique_id == "MyName-123456-locate"