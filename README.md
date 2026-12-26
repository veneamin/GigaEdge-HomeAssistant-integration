# GigaEdge в Home Assistant: локальный голосовой диспетчер умного дома

Обвязка, которая превращает мини-LLM [GigaEdge](https://huggingface.co/ai-sage/GigaEdge-LLM)
(129M параметров, ~90 МБ весов, CPU) из демо-примера SDK в полноценного голосового агента Home Assistant:
вопрос → распознавание → GigaEdge разбирает фразу и дёргает устройства через MCP → ответ озвучивается.

```
телефон/сателлит ──► HA Assist ──► faster-whisper (STT, локально)
                         │
                         ▼
                conversation.gigaedge  (custom_components/gigaedge_conversation)
                         │ POST /ask {"text": "..."}
                         ▼
                gigaedge_bridge.py ──► offline_assistant_demo --text   (GigaEdge SDK 1.0.0)
                         │                        │
                         │                        └─► MCP-сервер HA (/api/mcp/assist) — реальные устройства
                         └─► внешняя LLM (опционально, если модель отказалась: «я умею только умный дом»)
                         ▼
                   TTS: Yandex SpeechKit (custom_components/yandex_speechkit_tts) или локальные piper/Silero
```

## Что внутри

| путь | что это |
|---|---|
| `custom_components/gigaedge_conversation/` | агент HA: HTTP-клиент к мосту, отдаёт ответ как речь |
| `custom_components/yandex_speechkit_tts/` | TTS-движок Yandex SpeechKit v1 + автоматический фолбек на локальный движок |
| `bridge/gigaedge_bridge.py` | держит демо GigaEdge в текстовом режиме, HTTP `POST /ask`, `GET /health` |
| `bridge/gigaedge-bridge.service` | шаблон systemd user-unit |
| `patches/escalation.h`, `patches/escalation.patch` | патч SDK: эскалация внедоменных вопросов во внешнюю модель |
| `docs/` | архитектура, установка, настройка, wake word, разбор грабель |

## Что уже проверено на живом доме

Железо: i5-7500T, 7.8 ГБ RAM, AVX2, без GPU. HA 2026.12.2 в docker, рядом на том же хосте.

| метрика | значение |
|---|---|
| загрузка модели | ~4 с |
| RSS демо + мост | 742 МБ + 20 МБ |
| ответ по дому | 2.0–2.4 с |
| полный ход конвейера (STT уже не считается) | 2.4–3.2 с |
| синтез речи | SpeechKit 326–383 мс, Silero 366–446 мс, piper 592–696 мс |
| эскалация во внешнюю LLM | 1.5–3 с |
| внедоменные фразы без эскалации | 0.6–2.8 с, 0 вызовов инструментов |

Понимает: «сделай в душевой потеплее» (относительное изменение на +1), «какая температура в душевой»,
«выключи всё, кроме ночника», несколько действий в одной фразе, уточнения по контексту диалога.

## Быстрый старт

```bash
# 1. SDK и сборка (нужен AVX2; сборка лучше в docker)
git clone https://github.com/salute-developers/giga-edge-sdk
cd giga-edge-sdk && ./tools/scripts/build_giga_edge.sh   # долго: собирает ONNX Runtime

# 2. патч эскалации (необязательно)
git apply /path/to/patches/escalation.patch && cp /path/to/patches/escalation.h example/offline_assistant/

# 3. мост
cp bridge/gigaedge_bridge.py ~/gigaedge-bridge/ && chmod +x ~/gigaedge-bridge/gigaedge_bridge.py
cp bridge/gigaedge-bridge.service ~/.config/systemd/user/ && systemctl --user enable --now gigaedge-bridge

# 4. компоненты HA
cp -r custom_components/* /config/custom_components/   # в контейнере/HAOS
# перезапустить HA и добавить интеграции:
#   Настройки → Устройства и службы → Добавить интеграцию → GigaEdge (url моста)
#   ... → Yandex SpeechKit TTS (ключ + folderId + голос)
```

Подробно: [docs/install.md](docs/install.md). Настройка конвейера и голосов: [docs/configuration.md](docs/configuration.md).
Wake word: [docs/wake-word.md](docs/wake-word.md). Если что-то не работает — [docs/troubleshooting.md](docs/troubleshooting.md), там собраны все грабли, на которые мы наступили.

## Требования

- x86_64 с **AVX2** (на Haswell и новее; на Sandy Bridge модель падает по несовместимым инструкциям).
- Linux, glibc не ниже сборочной; демо — статически собранный бинарь, зависимостей почти нет.
- Home Assistant с включённым MCP-сервером Assist (`/api/mcp/assist`) и LLAT-токеном.
- Для TTS-фолбека — любой локальный TTS-движок HA (`tts.piper`, `tts.silero_ru`).

## Ограничения

- Модель умеет **только умный дом**: на «расскажи анекдот» отвечает отказом (если не включена эскалация).
- Отвечает только по-русски (агент объявляет `supported_languages = ["ru"]`).
- Понимает только те сущности, что **экспонированы** в Assist. Мёртвые (`unavailable`) датчики лучше убирать
  из Expose — иначе модель может выбрать их вместо рабочего устройства и ответить «данные недоступны».
- Однопоточное демо: реплики обрабатываются по очереди, параллельные запросы встают в очередь.

## Лицензия

MIT. GigaEdge SDK и веса модели — собственность их авторов (Salute Developers / ai-sage),
здесь лежит только обвязка.
