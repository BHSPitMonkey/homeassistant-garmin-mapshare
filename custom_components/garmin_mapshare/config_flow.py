"""Config flow for Garmin MapShare integration."""

from __future__ import annotations

import logging
import re
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import AbortFlow, FlowResult
from homeassistant.exceptions import HomeAssistantError

from .const import (
    CONF_ASSIGNED_DEVICE_ID,
    CONF_LINK_NAME,
    CONF_LINK_PASSWORD,
    DOMAIN,
    PRODUCT_NAME,
)
from .kml_fetch import KmlFetch, LinkInvalid, PasswordInvalid, PasswordRequired

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_LINK_NAME): str,
        vol.Optional(CONF_LINK_PASSWORD): str,
        vol.Optional(CONF_ASSIGNED_DEVICE_ID): str,
    }
)


def _normalize_device_id(value: Any) -> str | None:
    """Normalize optional assigned_device_id into a non-empty string or None."""
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


async def validate_input(
    hass: HomeAssistant, data: dict[str, Any]
) -> tuple[dict[str, str], dict[str, Any]]:
    """Validate the user input allows us to connect.

    Data has the keys from STEP_USER_DATA_SCHEMA with values provided by the user.
    """
    validated_data: dict[str, Any] = dict(data)
    link_name_pattern = r"share/(\w+)"
    given_link_name = str(data[CONF_LINK_NAME])
    match = re.search(link_name_pattern, given_link_name)
    if match:
        validated_data[CONF_LINK_NAME] = match.group(1)
    else:
        validated_data[CONF_LINK_NAME] = given_link_name.strip()

    password = data.get(CONF_LINK_PASSWORD)
    if password is not None:
        cleaned_password = str(password).strip()
        if cleaned_password:
            validated_data[CONF_LINK_PASSWORD] = cleaned_password
        else:
            validated_data.pop(CONF_LINK_PASSWORD, None)

    assigned_device_id = _normalize_device_id(data.get(CONF_ASSIGNED_DEVICE_ID))
    if assigned_device_id is not None:
        validated_data[CONF_ASSIGNED_DEVICE_ID] = assigned_device_id
    else:
        validated_data.pop(CONF_ASSIGNED_DEVICE_ID, None)

    return ({"title": PRODUCT_NAME}, validated_data)


async def test_connection(hass: HomeAssistant, data: dict[str, Any]) -> None:
    """Test the credentials by attempting to fetch."""
    hub = KmlFetch(hass, data[CONF_LINK_NAME], data.get(CONF_LINK_PASSWORD))
    if not await hub.authenticate():
        raise CannotConnect


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Garmin MapShare."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> OptionsFlowHandler:
        """Create the options flow."""
        return OptionsFlowHandler()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step."""
        data_schema = STEP_USER_DATA_SCHEMA
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                info, normalized_input = await validate_input(self.hass, user_input)
                await self.async_set_unique_id(normalized_input[CONF_LINK_NAME].lower())
                self._abort_if_unique_id_configured()
                await test_connection(self.hass, normalized_input)
            except AbortFlow as e:
                raise e
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except LinkInvalid:
                errors[CONF_LINK_NAME] = "invalid_link"
            except PasswordInvalid:
                errors[CONF_LINK_PASSWORD] = "invalid_auth"
            except PasswordRequired:
                errors[CONF_LINK_PASSWORD] = "password_required"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                return self.async_create_entry(
                    title=info["title"], data=normalized_input
                )
            data_schema = self.add_suggested_values_to_schema(data_schema, user_input)

        return self.async_show_form(
            step_id="user", data_schema=data_schema, errors=errors
        )


class OptionsFlowHandler(config_entries.OptionsFlow):
    """Handle an options flow for Garmin MapShare."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage the options."""
        if user_input is not None:
            assigned_device_id = _normalize_device_id(
                user_input.get(CONF_ASSIGNED_DEVICE_ID)
            )
            new_data = dict(self.config_entry.data)
            if assigned_device_id is None:
                new_data.pop(CONF_ASSIGNED_DEVICE_ID, None)
            else:
                new_data[CONF_ASSIGNED_DEVICE_ID] = assigned_device_id

            self.hass.config_entries.async_update_entry(
                self.config_entry,
                data=new_data,
            )
            await self.hass.config_entries.async_reload(self.config_entry.entry_id)
            return self.async_create_entry(title="", data={})

        current_device_id = self.config_entry.data.get(CONF_ASSIGNED_DEVICE_ID)
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_ASSIGNED_DEVICE_ID,
                    default="" if current_device_id is None else str(current_device_id),
                ): str,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)


class CannotConnect(HomeAssistantError):
    """Error to indicate we cannot connect."""
