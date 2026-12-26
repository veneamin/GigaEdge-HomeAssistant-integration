"""GigaEdge как разговорный агент Home Assistant.

Агент отправляет текст запроса в мост GigaEdge (offline_assistant_demo в текстовом режиме) и возвращает его
ответ как речь. Действия с устройствами выполняет сам мост через MCP-сервер HA, поэтому агенту не нужны
инструменты HA: любой сателлит (приложение на планшете, ESP32-колонка, Assist в браузере) получает ответ
локальной модели.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

PLATFORMS: list[Platform] = [Platform.CONVERSATION]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up GigaEdge Conversation from a config entry."""
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
