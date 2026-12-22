"""Test the Garmin MapShare config flow and options flow."""

from unittest.mock import AsyncMock, patch

import pytest

from custom_components.garmin_mapshare.config_flow import CannotConnect
from custom_components.garmin_mapshare.const import (
    CONF_ASSIGNED_DEVICE_ID,
    CONF_LINK_NAME,
    CONF_LINK_PASSWORD,
    DOMAIN,
    PRODUCT_NAME,
)
from custom_components.garmin_mapshare.kml_fetch import (
    LinkInvalid,
    PasswordInvalid,
    PasswordRequired,
)
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

pytestmark = pytest.mark.usefixtures("mock_setup_entry")


@pytest.mark.asyncio
async def test_form_without_device_id(
    hass: HomeAssistant, mock_setup_entry: AsyncMock
) -> None:
    """Test config flow succeeds when assigned_device_id is omitted."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {}

    with patch(
        "custom_components.garmin_mapshare.config_flow.test_connection",
        return_value=None,
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_LINK_NAME: "https://share.garmin.com/share/MyName",
                CONF_LINK_PASSWORD: "secret",
            },
        )
        await hass.async_block_till_done()

    assert result2["type"] == FlowResultType.CREATE_ENTRY
    assert result2["title"] == PRODUCT_NAME
    assert result2["data"] == {
        CONF_LINK_NAME: "MyName",
        CONF_LINK_PASSWORD: "secret",
    }
    assert len(mock_setup_entry.mock_calls) == 1


@pytest.mark.asyncio
async def test_form_with_device_id(
    hass: HomeAssistant, mock_setup_entry: AsyncMock
) -> None:
    """Test config flow stores normalized assigned_device_id when provided."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    with patch(
        "custom_components.garmin_mapshare.config_flow.test_connection",
        return_value=None,
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_LINK_NAME: "MyName",
                CONF_LINK_PASSWORD: "secret",
                CONF_ASSIGNED_DEVICE_ID: " 123456 ",
            },
        )
        await hass.async_block_till_done()

    assert result2["type"] == FlowResultType.CREATE_ENTRY
    assert result2["title"] == PRODUCT_NAME
    assert result2["data"] == {
        CONF_LINK_NAME: "MyName",
        CONF_LINK_PASSWORD: "secret",
        CONF_ASSIGNED_DEVICE_ID: "123456",
    }
    assert len(mock_setup_entry.mock_calls) == 1


@pytest.mark.asyncio
async def test_form_invalid_auth(hass: HomeAssistant) -> None:
    """Test we handle invalid auth."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    with patch(
        "custom_components.garmin_mapshare.config_flow.test_connection",
        side_effect=PasswordInvalid,
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_LINK_NAME: "MyName",
                CONF_LINK_PASSWORD: "wrong-password",
            },
        )

    assert result2["type"] == FlowResultType.FORM
    assert result2["errors"] == {CONF_LINK_PASSWORD: "invalid_auth"}


@pytest.mark.asyncio
async def test_form_password_required(hass: HomeAssistant) -> None:
    """Test we handle missing password error."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    with patch(
        "custom_components.garmin_mapshare.config_flow.test_connection",
        side_effect=PasswordRequired,
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_LINK_NAME: "MyName"},
        )

    assert result2["type"] == FlowResultType.FORM
    assert result2["errors"] == {CONF_LINK_PASSWORD: "password_required"}


@pytest.mark.asyncio
async def test_form_invalid_link(hass: HomeAssistant) -> None:
    """Test we handle invalid link error."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    with patch(
        "custom_components.garmin_mapshare.config_flow.test_connection",
        side_effect=LinkInvalid,
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_LINK_NAME: "BadName"},
        )

    assert result2["type"] == FlowResultType.FORM
    assert result2["errors"] == {CONF_LINK_NAME: "invalid_link"}


@pytest.mark.asyncio
async def test_form_cannot_connect(hass: HomeAssistant) -> None:
    """Test we handle cannot connect error."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    with patch(
        "custom_components.garmin_mapshare.config_flow.test_connection",
        side_effect=CannotConnect,
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_LINK_NAME: "MyName"},
        )

    assert result2["type"] == FlowResultType.FORM
    assert result2["errors"] == {"base": "cannot_connect"}


@pytest.mark.asyncio
async def test_options_flow_update_and_clear_device_id(hass: HomeAssistant) -> None:
    """Test options flow updates and clears assigned_device_id and reloads."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=PRODUCT_NAME,
        data={CONF_LINK_NAME: "MyName", CONF_LINK_PASSWORD: "secret"},
        unique_id="myname",
    )
    entry.add_to_hass(hass)

    with patch.object(
        hass.config_entries, "async_reload", return_value=True
    ) as mock_reload:
        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] == FlowResultType.FORM
        assert result["step_id"] == "init"

        result2 = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {CONF_ASSIGNED_DEVICE_ID: " 123456 "},
        )
        assert result2["type"] == FlowResultType.CREATE_ENTRY
        assert entry.data[CONF_ASSIGNED_DEVICE_ID] == "123456"
        mock_reload.assert_awaited_once_with(entry.entry_id)

        mock_reload.reset_mock()

        result3 = await hass.config_entries.options.async_init(entry.entry_id)
        result4 = await hass.config_entries.options.async_configure(
            result3["flow_id"],
            {CONF_ASSIGNED_DEVICE_ID: "   "},
        )
        assert result4["type"] == FlowResultType.CREATE_ENTRY
        assert CONF_ASSIGNED_DEVICE_ID not in entry.data
        mock_reload.assert_awaited_once_with(entry.entry_id)