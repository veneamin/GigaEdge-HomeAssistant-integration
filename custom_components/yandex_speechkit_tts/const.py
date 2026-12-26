"""Константы Yandex SpeechKit TTS."""

DOMAIN = "yandex_speechkit_tts"

CONF_API_KEY = "api_key"
CONF_FOLDER_ID = "folder_id"
CONF_VOICE = "voice"
CONF_FALLBACK = "fallback_engine"
DEFAULT_FALLBACK = "tts.silero_ru"  # локальный движок на случай недоступности облака

TTS_URL = "https://tts.api.cloud.yandex.net/speech/v1/tts:synthesize"
DEFAULT_VOICE = "filipp"
SAMPLE_RATE = 48000  # lpcm, 16 бит моно; SpeechKit v1 принимает только 8000/16000/48000

VOICES: dict[str, str] = {
    "filipp": "Филипп",
    "ermil": "Ермил",
    "zahar": "Захар",
    "alena": "Алёна",
    "oksana": "Оксана",
    "jane": "Джейн",
    "omazh": "Омаж",
    "madirus": "Мадирус",
}
