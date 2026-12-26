# Настройка

## Мост

| переменная | по умолчанию | смысл |
|---|---|---|
| `GIGA_EDGE_SDK` | `/home/vinny/gigaedge/giga-edge-sdk` | каталог SDK (`build/` и `example/offline_assistant`) |
| `GIGA_EDGE_MODEL` | `<SDK>/example/offline_assistant/model` | каталог моделей |
| `GIGA_EDGE_HA_URL` | `http://10.50.0.2:8123/api/mcp/assist` | MCP-эндпоинт HA |
| `GIGA_EDGE_ANSWER_TIMEOUT_S` | `45` | сколько ждать ответа модели |
| `GIGA_EDGE_ESCALATE_TIMEOUT_S` | `30` | сколько ждать ответа внешней LLM |
| `--port` | `8765` | порт HTTP-моста |
| `--token-file` | `~/.config/gigaedge/ha_token` | LLAT для MCP |

Эндпоинты: `POST /ask {"text": "..."}` → `{"text","intent_answer","escalated","elapsed_ms"}`,
`GET /health` → `{"ok","host","ha_url","uptime_s","turns"}`.

## Агент HA (`gigaedge_conversation`)

| поле | смысл |
|---|---|
| `url` | адрес моста, например `http://127.0.0.1:8791` |
| `timeout` | таймаут HTTP-запроса к мосту, секунды (нужно больше, чем `GIGA_EDGE_ANSWER_TIMEOUT_S`) |

Агент объявляет `supported_languages = ["ru"]` — язык конвейера должен быть `ru`,
иначе HA не даст выбрать агента.

## TTS: Yandex SpeechKit (`yandex_speechkit_tts`)

| поле | смысл |
|---|---|
| `api_key` | API-ключ сервисного аккаунта с ролью `ai.speechkit-tts.user` на каталог |
| `folder_id` | `folderId` каталога (не путать с id ключа) |
| `voice` | `filipp`, `ermil`, `zahar`, `alena`, `oksana`, `jane`, `omazh`, `madirus` |
| `fallback_engine` | сущность локального TTS на случай недоступности облака, по умолчанию `tts.silero_ru` |

Поведение: синтез через `tts.api.cloud.yandex.net/speech/v1/tts:synthesize`, `format=lpcm`,
`sampleRateHertz=48000`, из ответа собирается WAV. При любой ошибке (сеть, 401/403, 5xx, пустой ответ)
компонент берёт аудио у `fallback_engine` и пишет в лог:

```
WARNING SpeechKit недоступен (Cannot connect to host ...), озвучено локально: tts.silero_ru
```

Так ответ всё равно звучит, пусть и другим голосом.

## Конвейер Assist

Рабочая комбинация:

```
язык: ru
Conversation agent: GigaEdge
STT: faster-whisper (small-int8, ru — поддерживается)
TTS: Yandex SpeechKit / ru-RU / filipp       (или piper / ru_RU / ru_RU-irina-medium)
Обработка локальных команд: выключено
```

Пара замеров на i5-7500T (почему облачный TTS не проигрывает по скорости):

| движок | синтез | где считает |
|---|---|---|
| SpeechKit `filipp` | 326–383 мс | облако |
| Silero `kseniya` | 366–446 мс | локальный CPU |
| piper `irina` | 592–696 мс | локальный CPU |

## Что модель видит

Ровно то, что экспонировано в Assist (**Настройки → Голосовые помощники → Expose**).
Практика:

- убирайте `unavailable`-сущности из Expose — иначе на «какая температура в душевой» модель может
  выбрать мёртвый сенсор вместо рабочего термостата и ответить «данные недоступны»;
- дубли («термостат» и отдельный датчик температуры в одной комнате) лучше не экспонировать вместе;
- новые сущности попадают в Expose автоматически, если включён тумблер «Expose new entities» —
  после добавления новых устройств стоит просматривать список.

## Эскалация

Если модель ответила отказом и не сделала ни одного вызова, демо (с патчем) спрашивает внешнюю LLM.
Мост распознаёт отказ по маркерам из `REFUSAL_MARKERS` — при смене промптов модели этот список надо
проверять, иначе эскалация перестанет срабатывать молча.
