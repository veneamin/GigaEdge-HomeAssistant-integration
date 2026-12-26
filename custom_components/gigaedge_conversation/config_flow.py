"""Config flow: адрес моста GigaEdge."""

from __future__ import annotations

import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import CONF_TIMEOUT, CONF_URL, DEFAULT_TIMEOUT, DEFAULT_URL, DOMAIN

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_URL, default=DEFAULT_URL): str,
        vol.Optional(CONF_TIMEOUT, default=DEFAULT_TIMEOUT): int,
    }
)


class GigaEdgeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Адинственный экземпляр: один мост на дом."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the bridge URL and check /health."""
        errors: dict[str, str] = {}
        if user_input is not None:
            url = user_input[CONF_URL].rstrip("/")
            user_input[CONF_URL] = url
            await self.async_set_unique_id(url)
            self._abort_if_unique_id_configured()
            try:
                session = async_get_clientsession(self.hass)
                async with session.get(
                    f"{url}/health", timeout=aiohttp.ClientTimeout(total=20)
                ) as request:
                    if request.status != 200:
                        raise RuntimeError(f"HTTP {request.status}")
            except Exception as error:  # noqa: BLE001
                _LOGGER.warning("GigaEdge bridge %s: %s", url, error)
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(title="GigaEdge", data=user_input)

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_DATA_SCHEMA, errors=errors
        )
