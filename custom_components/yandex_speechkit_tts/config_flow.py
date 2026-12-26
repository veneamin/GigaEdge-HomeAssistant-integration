"""Настройка: API-ключ сервисного аккаунта, folderId, голос по умолчанию."""

from __future__ import annotations

import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    CONF_API_KEY,
    CONF_FALLBACK,
    CONF_FOLDER_ID,
    CONF_VOICE,
    DEFAULT_FALLBACK,
    DEFAULT_VOICE,
    DOMAIN,
    TTS_URL,
    VOICES,
)

_LOGGER = logging.getLogger(__name__)

SCHEMA = vol.Schema(
    {
        vol.Required(CONF_API_KEY): str,
        vol.Optional(CONF_FOLDER_ID, default=""): str,
        vol.Optional(CONF_VOICE, default=DEFAULT_VOICE): vol.In(list(VOICES)),
        vol.Optional(CONF_FALLBACK, default=DEFAULT_FALLBACK): str,
    }
)


async def _check(hass, api_key: str, folder_id: str) -> str | None:
    """Пробный синтез: ловит 401 на неправильном ключе сразу."""
    payload = {
        "text": "проверка",
        "lang": "ru-RU",
        "voice": DEFAULT_VOICE,
        "format": "lpcm",
        "sampleRateHertz": "8000",
    }
    if folder_id:
        payload["folderId"] = folder_id
    try:
        session = async_get_clientsession(hass)
        async with session.post(
            TTS_URL,
            data=payload,
            headers={"Authorization": f"Api-Key {api_key}"},
            timeout=aiohttp.ClientTimeout(total=30),
        ) as response:
            if response.status == 200:
                return None
            body = (await response.read())[:200].decode("utf-8", "replace")
            _LOGGER.warning("SpeechKit проверка: HTTP %s %s", response.status, body)
            return "invalid_auth" if response.status in (401, 403) else "cannot_connect"
    except Exception as error:  # noqa: BLE001
        _LOGGER.warning("SpeechKit проверка не удалась: %s", error)
        return "cannot_connect"


class SpeechKitConfigFlow(ConfigFlow, domain=DOMAIN):
    """Один ключ на дом."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the key and check it with a tiny synthesis."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_API_KEY] = user_input[CONF_API_KEY].strip()
            user_input[CONF_FOLDER_ID] = (user_input.get(CONF_FOLDER_ID) or "").strip()
            await self.async_set_unique_id(f"speechkit-{user_input[CONF_FOLDER_ID]}")
            self._abort_if_unique_id_configured()
            error = await _check(
                self.hass, user_input[CONF_API_KEY], user_input[CONF_FOLDER_ID]
            )
            if error:
                errors["base"] = error
            else:
                return self.async_create_entry(title="Yandex SpeechKit", data=user_input)
        return self.async_show_form(step_id="user", data_schema=SCHEMA, errors=errors)
