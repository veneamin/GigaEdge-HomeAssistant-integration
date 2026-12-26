"""Conversation platform: GigaEdge отвечает вместо встроенного агента Assist."""

from __future__ import annotations

import logging
from typing import Literal, override

import aiohttp

from homeassistant.components import conversation
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import intent
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_TIMEOUT, CONF_URL, DEFAULT_TIMEOUT, DEFAULT_URL, DOMAIN

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the GigaEdge conversation entity."""
    async_add_entities([GigaEdgeConversationEntity(entry)])


class GigaEdgeConversationEntity(
    conversation.ConversationEntity, conversation.AbstractConversationAgent
):
    """Разговорный агент поверх моста GigaEdge."""

    _attr_name = "GigaEdge"

    def __init__(self, entry: ConfigEntry) -> None:
        """Initialize the agent."""
        self.entry = entry
        self._attr_unique_id = entry.entry_id

    @property
    @override
    def supported_languages(self) -> list[str] | Literal["*"]:
        """Модель отвечает только по-русски."""
        return ["ru"]

    @override
    async def async_added_to_hass(self) -> None:
        """Register the agent in Home Assistant."""
        await super().async_added_to_hass()
        conversation.async_set_agent(self.hass, self.entry, self)

    @override
    async def async_will_remove_from_hass(self) -> None:
        """Unregister the agent."""
        conversation.async_unset_agent(self.hass, self.entry)
        await super().async_will_remove_from_hass()

    @override
    async def _async_handle_message(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
    ) -> conversation.ConversationResult:
        """Ask the GigaEdge bridge and return its answer as speech."""
        response = intent.IntentResponse(language=user_input.language or "ru")
        text = (user_input.text or "").strip()
        if not text:
            response.async_set_error(
                intent.IntentResponseErrorCode.NO_INTENT_MATCH, "Пустой запрос"
            )
            return conversation.ConversationResult(
                response=response, conversation_id=user_input.conversation_id
            )

        url = (self.entry.data.get(CONF_URL) or DEFAULT_URL).rstrip("/")
        timeout = self.entry.data.get(CONF_TIMEOUT) or DEFAULT_TIMEOUT
        session = async_get_clientsession(self.hass)
        try:
            async with session.post(
                f"{url}/ask",
                json={"text": text},
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as request:
                if request.status != 200:
                    raise RuntimeError(f"bridge answered HTTP {request.status}")
                payload = await request.json()
        except Exception as error:  # noqa: BLE001
            _LOGGER.error("GigaEdge bridge %s: %s", url, error)
            response.async_set_error(
                intent.IntentResponseErrorCode.FAILED_TO_HANDLE,
                "Не удалось связаться с GigaEdge",
            )
            return conversation.ConversationResult(
                response=response, conversation_id=user_input.conversation_id
            )

        answer = (payload.get("text") or "").strip() or "Не поняла запрос."
        if payload.get("escalated"):
            _LOGGER.debug("GigaEdge: ответ внешней модели: %s", answer)
        response.async_set_speech(answer)
        chat_log.async_add_assistant_content_without_tools(
            conversation.AssistantContent(agent_id=user_input.agent_id, content=answer)
        )
        return conversation.ConversationResult(
            response=response, conversation_id=user_input.conversation_id
        )
