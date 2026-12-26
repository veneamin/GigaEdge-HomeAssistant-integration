"""TTS-платформа: Yandex SpeechKit v1 tts:synthesize → WAV."""

from __future__ import annotations

import logging
import struct
from typing import Any, override

import aiohttp

from homeassistant.components.tts import TextToSpeechEntity, Voice
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from homeassistant.components.tts.const import DATA_COMPONENT

from .const import (
    CONF_API_KEY,
    CONF_FALLBACK,
    CONF_FOLDER_ID,
    CONF_VOICE,
    DEFAULT_FALLBACK,
    DEFAULT_VOICE,
    DOMAIN,
    SAMPLE_RATE,
    TTS_URL,
    VOICES,
)

_LOGGER = logging.getLogger(__name__)
_CHUNK = 4096


def _wav_header(pcm_size: int, sample_rate: int, channels: int, bits: int) -> bytes:
    """WAV-заголовок для сырого lpcm, который отдаёт SpeechKit."""
    block = channels * bits // 8
    return (
        b"RIFF"
        + struct.pack("<I", 36 + pcm_size)
        + b"WAVEfmt "
        + struct.pack("<IHHIIHH", 16, 1, channels, sample_rate, sample_rate * block, block, bits)
        + b"data"
        + struct.pack("<I", pcm_size)
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the SpeechKit engine."""
    async_add_entities([YandexSpeechKitEntity(entry)])


class YandexSpeechKitEntity(TextToSpeechEntity):
    """Русский голос Яндекса для конвейеров Assist."""

    _attr_name = "Yandex SpeechKit"
    _attr_default_language = "ru-RU"
    _attr_supported_languages = ["ru-RU"]
    _attr_supported_options = ["voice"]
    _attr_default_options = {"voice": DEFAULT_VOICE}

    def __init__(self, entry: ConfigEntry) -> None:
        """Initialize the engine."""
        self.entry = entry
        self._attr_unique_id = entry.entry_id
        self._api_key = entry.data[CONF_API_KEY]
        self._folder_id = (entry.data.get(CONF_FOLDER_ID) or "").strip()
        self._fallback = (entry.data.get(CONF_FALLBACK) or DEFAULT_FALLBACK).strip()

    @callback
    @override
    def async_get_supported_voices(self, language: str) -> list[Voice] | None:
        """Voices of SpeechKit v1."""
        return [Voice(voice_id=voice_id, name=name) for voice_id, name in VOICES.items()]

    @override
    async def async_get_tts_audio(
        self, message: str, language: str, options: dict[str, Any]
    ) -> tuple[str, bytes]:
        """Synthesize with SpeechKit; если облако недоступно — локальный движок."""
        try:
            return await self._async_speechkit(message, options)
        except HomeAssistantError as error:
            fallback = await self._async_fallback(message, language)
            if fallback is None:
                raise
            _LOGGER.warning("SpeechKit недоступен (%s), озвучено локально: %s", error, self._fallback)
            return fallback

    async def _async_fallback(
        self, message: str, language: str
    ) -> tuple[str, bytes] | None:
        """Озвучить тем же текстом через локальный TTS-движок HA."""
        if not self._fallback or self._fallback == self.entity_id:
            return None
        component = self.hass.data.get(DATA_COMPONENT)
        entity = component.get_entity(self._fallback) if component else None
        if entity is None:
            _LOGGER.error("Фолбек %s не найден среди TTS-движков", self._fallback)
            return None
        fallback_language = language
        if language not in entity.supported_languages:
            fallback_language = entity.default_language
        fallback_options = dict(entity.default_options or {})
        try:
            audio = await entity.async_internal_get_tts_audio(
                message, fallback_language, fallback_options
            )
        except Exception as error:  # noqa: BLE001
            _LOGGER.error("Фолбек %s тоже не смог озвучить: %s", self._fallback, error)
            return None
        if not audio or not audio[1]:
            return None
        return audio

    async def _async_speechkit(
        self, message: str, options: dict[str, Any]
    ) -> tuple[str, bytes]:
        """Синтез через SpeechKit v1."""
        voice = options.get(CONF_VOICE) or self._attr_default_options[CONF_VOICE]
        if voice not in VOICES:
            raise HomeAssistantError(f"SpeechKit: неизвестный голос {voice}")
        payload = {
            "text": message,
            "lang": "ru-RU",
            "voice": voice,
            "format": "lpcm",
            "sampleRateHertz": str(SAMPLE_RATE),
        }
        if self._folder_id:
            payload["folderId"] = self._folder_id
        session = async_get_clientsession(self.hass)
        try:
            async with session.post(
                TTS_URL,
                data=payload,
                headers={"Authorization": f"Api-Key {self._api_key}"},
                timeout=aiohttp.ClientTimeout(total=45),
            ) as response:
                body = await response.read()
                status = response.status
        except Exception as error:  # noqa: BLE001
            raise HomeAssistantError(f"SpeechKit недоступен: {error}") from error
        if status != 200:
            snippet = body[:200].decode("utf-8", "replace")
            _LOGGER.error("SpeechKit HTTP %s: %s", status, snippet)
            raise HomeAssistantError(f"SpeechKit вернул HTTP {status}: {snippet}")
        if not body:
            raise HomeAssistantError("SpeechKit вернул пустой звук")
        return "wav", _wav_header(len(body), SAMPLE_RATE, 1, 16) + body
