"""Config flow for an Awox SL-W10 on the home network."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow

from .const import CONF_HOST, DOMAIN
from .upnp import CannotConnect, discover

class AwoxConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the speaker address and confirm the light root."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        """Connect to the address the user entered."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            try:
                root = await self.hass.async_add_executor_job(discover, host, None)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(root.udn)
                self._abort_if_unique_id_configured(updates={CONF_HOST: host, "port": root.port})
                return self.async_create_entry(
                    title=root.name,
                    data={CONF_HOST: host, "port": root.port, "name": root.name},
                )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_HOST): str}),
            errors=errors,
        )
