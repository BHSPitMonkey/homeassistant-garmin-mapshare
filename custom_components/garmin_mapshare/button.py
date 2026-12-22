"""Button platform for Garmin MapShare."""

from __future__ import annotations

import logging

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    CONF_ASSIGNED_DEVICE_ID,
    DATA_ATTRIBUTION,
    DOMAIN,
    MANUFACTURER,
    WEB_BASE_URL,
)
from .coordinator import MapShareCoordinator
from .entity import MapShareBaseEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up button platform only when assigned_device_id is configured."""
    raw_device_id = config_entry.data.get(CONF_ASSIGNED_DEVICE_ID)
    if raw_device_id is None:
        return

    assigned_device_id = str(raw_device_id).strip()
    if not assigned_device_id:
        return

    coordinator: MapShareCoordinator = hass.data[DOMAIN][config_entry.entry_id]
    imeis = list(coordinator.raw_values.keys())

    if len(imeis) == 1:
        entity: ButtonEntity = MapShareAttachedLocateButton(
            imeis[0], coordinator, assigned_device_id
        )
    else:
        entity = MapShareStandaloneLocateButton(coordinator, assigned_device_id)

    async_add_entities([entity])


class _LocateButtonMixin:
    """Shared metadata, availability, and press behavior for locate buttons."""

    _attr_attribution = DATA_ATTRIBUTION
    _attr_has_entity_name = True
    _attr_translation_key = "locate_device"
    _attr_icon = "mdi:crosshairs-gps"

    _locate_coordinator: MapShareCoordinator
    _assigned_device_id: str
    _locate_imei: str | None

    def _init_locate(
        self,
        coordinator: MapShareCoordinator,
        assigned_device_id: str,
        imei: str | None = None,
    ) -> None:
        self._locate_coordinator = coordinator
        self._assigned_device_id = assigned_device_id
        self._locate_imei = imei

    @property
    def available(self) -> bool:
        """Return False while a locate request is waiting for a newer location."""
        base_available = getattr(super(), "available", True)
        if not base_available:
            return False
        return not self._locate_coordinator.is_locate_waiting(imei=self._locate_imei)

    async def async_press(self) -> None:
        """Trigger the locate request when pressed."""
        await self._locate_coordinator.async_locate_device(
            device_id=self._assigned_device_id,
            imei=self._locate_imei,
        )


class MapShareAttachedLocateButton(
    _LocateButtonMixin, MapShareBaseEntity, ButtonEntity
):
    """Locate button attached to the sole MapShare device."""

    def __init__(
        self,
        imei: str,
        coordinator: MapShareCoordinator,
        assigned_device_id: str,
    ) -> None:
        MapShareBaseEntity.__init__(self, imei, coordinator)
        self._init_locate(coordinator, assigned_device_id, imei=imei)
        self._attr_unique_id = (
            f"{coordinator.map_link_name}-{imei}-{assigned_device_id}-locate"
        )


class MapShareStandaloneLocateButton(
    _LocateButtonMixin, CoordinatorEntity[MapShareCoordinator], ButtonEntity
):
    """Standalone locate button when 0 or multiple devices are in the feed."""

    def __init__(
        self,
        coordinator: MapShareCoordinator,
        assigned_device_id: str,
    ) -> None:
        CoordinatorEntity.__init__(self, coordinator)
        self._init_locate(coordinator, assigned_device_id, imei=None)
        self._attr_unique_id = (
            f"{coordinator.map_link_name}-{assigned_device_id}-locate"
        )
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{coordinator.map_link_name}-{assigned_device_id}")},
            manufacturer=MANUFACTURER,
            model="inReach Device",
            name=f"inReach {assigned_device_id}",
            configuration_url=f"{WEB_BASE_URL}{coordinator.map_link_name}",
        )