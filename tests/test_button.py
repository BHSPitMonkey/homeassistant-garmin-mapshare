"""Tests for the Garmin MapShare button platform."""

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
)
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

IMEI_ONE = "100110011001100"
IMEI_TWO = "200220022002200"


def _make_coordinator(raw_values: dict) -> MagicMock:
    coordinator = MagicMock()
    coordinator.map_link_name = "MyName"
    coordinator.raw_values = raw_values
    coordinator.async_locate_device = AsyncMock(return_value={"status": 200})
    return coordinator


@pytest.mark.asyncio
async def test_button_not_created_without_device_id(hass: HomeAssistant) -> None:
    """Ensure no button entity is added when assigned_device_id is omitted."""
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_LINK_NAME: "MyName"})
    coordinator = _make_coordinator(
        {IMEI_ONE: {"Device Type": "inReach Mini", "Map Display Name": "John Muir"}}
    )
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    added_entities = []
    await async_setup_entry(hass, entry, added_entities.extend)
    assert added_entities == []


@pytest.mark.asyncio
async def test_button_attached_when_single_device(hass: HomeAssistant) -> None:
    """Ensure button attaches to the single IMEI device."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_LINK_NAME: "MyName", CONF_ASSIGNED_DEVICE_ID: "123456"},
    )
    coordinator = _make_coordinator(
        {IMEI_ONE: {"Device Type": "inReach Mini", "Map Display Name": "John Muir"}}
    )
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    added_entities = []
    await async_setup_entry(hass, entry, added_entities.extend)

    assert len(added_entities) == 1
    button = added_entities[0]
    assert isinstance(button, MapShareAttachedLocateButton)
    assert button.unique_id == f"MyName-{IMEI_ONE}-123456-locate"
    assert (DOMAIN, IMEI_ONE) in button.device_info["identifiers"]

    await button.async_press()
    coordinator.async_locate_device.assert_awaited_once_with("123456")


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
    assert (DOMAIN, "MyName-123456") in button.device_info["identifiers"]