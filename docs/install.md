# Установка

Проверено на Debian 13, HA 2026.12.2 в docker, x86_64 (i5-7500T, AVX2, 8 ГБ).

## 0. Проверить железо

```bash
grep -o 'avx2' /proc/cpuinfo | head -1       # должно что-то напечатать
free -g                                      # модели нужно ~800 МБ RSS постоянно
```

Без AVX2 не взлетит: ONNX Runtime собирается под него и падает на старых CPU.

## 1. Собрать GigaEdge SDK

```bash
git clone https://github.com/salute-developers/giga-edge-sdk
cd giga-edge-sdk
./tools/scripts/build_giga_edge.sh
```

Сборка долгая (ONNX Runtime, десятки минут, ~3 ГБ в каталоге `build`). Практичный приём: собрать в контейнере
и зафиксировать образ, иначе каждый `docker start` будет заново тянуть веса моделей через `hf` и затирать
правки в `model/*/config.yaml`:

```bash
docker run --name gigaedge-build -v "$PWD":/w -w /w debian:trixie bash -c "./tools/scripts/build_giga_edge.sh"
docker commit gigaedge-build gigaedge-builder:1.0
docker run -d --name gigaedge-builder -v "$PWD":/w -w /w gigaedge-builder:1.0 sleep infinity
# дальше все команды сборки/запуска — docker exec gigaedge-builder bash -c '...'
# (именно bash -c, а не bash -lc: логин-профиль теряет /usr/local/go/bin, если он нужен зависимостям)
```

Модели качаются при первом запуске демо (~600 МБ) в `example/offline_assistant/model`.

## 2. (Опционально) патч эскалации

```bash
cd giga-edge-sdk
git apply /path/to/patches/escalation.patch
cp /path/to/patches/escalation.h example/offline_assistant/
cmake --build build/offline_assistant -j3 --target offline_assistant_demo
```

Флаги: `--escalate-url`, `--escalate-model`, `--escalate-token`, `--escalate-timeout`
(env-варианты `GIGA_EDGE_ESCALATE_URL/_MODEL/_TOKEN/_TIMEOUT`).

## 3. Токен и мост

```bash
# LLAT из HA: профиль → Безопасность → Долгосрочные токены
install -d -m 700 ~/.config/gigaedge
printf '%s' 'ВАШ_ТОКЕН' > ~/.config/gigaedge/ha_token && chmod 600 ~/.config/gigaedge/ha_token

git clone <этот репозиторий> ~/gigaedge-bridge
cd ~/gigaedge-bridge
```

Мост запускается так (пути/адреса — через env):

```bash
GIGA_EDGE_SDK=~/giga-edge-sdk GIGA_EDGE_HA_URL=http://127.0.0.1:8123/api/mcp/assist ~/gigaedge-bridge/bridge/gigaedge_bridge.py --port 8791
```

Проверка:

```bash
curl -s localhost:8791/health
# {"ok":true,"host":"...","ha_url":"...","uptime_s":12,"turns":0}
curl -s -X POST localhost:8791/ask -H 'Content-Type: application/json'   -d '{"text":"какая температура в душевой"}'
```

## 4. Как сервис

Скопировать `bridge/gigaedge-bridge.service` в `~/.config/systemd/user/`, поправить пути и токен-файл, затем:

```bash
systemctl --user daemon-reload
systemctl --user enable --now gigaedge-bridge
sudo loginctl enable-linger "$USER"     # чтобы сервис жил без активной сессии и после перезагрузки
```

## 5. Компоненты HA

```bash
# хост, где HA в docker
docker cp custom_components/gigaedge_conversation homeassistant:/config/custom_components/
docker cp custom_components/yandex_speechkit_tts    homeassistant:/config/custom_components/
docker restart homeassistant
```

В логе появится `We found a custom integration ... which has not been tested by Home Assistant` — это нормально.

Затем в UI:

1. **Настройки → Устройства и службы → Добавить интеграцию → GigaEdge**:
   `url = http://<хост моста>:8791`, `timeout = 120`.
   Появится агент `conversation.gigaedge`.
2. **Настройки → Устройства и службы → Добавить интеграцию → Yandex SpeechKit TTS**
   (если нужен облачный голос): API-ключ сервисного аккаунта, `folderId`, голос.
   Интеграция при добавлении делает пробный синтез и сразу скажет, если ключ не тот.
3. **Настройки → Голосовые помощники → Добавить помощника**:
   язык `ru`, Conversation agent = `GigaEdge`, STT = `faster-whisper`, TTS = `Yandex SpeechKit`
   (`filipp`) или `piper` (`ru_RU-irina-medium`), «Обработка локальных команд» — **выключить**.

Почему локальные интенты выключать: с ними простые фразы («включи свет») HA обрабатывает сам,
и до GigaEdge они не доходят — весь смысл в том, чтобы модель разбирала фразу целиком.

## 6. Проверка без микрофона

Можно прогнать конвейер текстом по WebSocket HA (`assist_pipeline/run`, `start_stage: intent`):
в ответ придут события `intent-end` (текст ответа) и `tts-end` (ссылка на аудио). Так удобно проверять
после каждой правки, не вставая с дивана.
