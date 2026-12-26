# Просыпание по слову (wake word)

Цепочка целиком: микрофон → детектор слова → STT → GigaEdge → TTS → колонка.
В HA это три отдельные настройки, и без любой из них слово не заработает.

## 1. Детектор слова (сервер)

```bash
docker run -d --name wyoming-openwakeword --restart unless-stopped \
  -p 127.0.0.1:10400:10400 rhasspy/wyoming-openwakeword:2.1.0 --preload-model okay_nabu
```

Готовые модели: `okay_nabu`, `hey_jarvis`, `hey_mycroft`, `alexa`, `hey_rhasspy`.
Затем в HA: Настройки → Устройства и службы → Добавить интеграцию → Wyoming,
хост `127.0.0.1`, порт `10400` → появится `wake_word.openwakeword`.

## 2. Сателлит с постоянным микрофоном

Важно: приложение HA на телефоне/планшете **не умеет** слушать постоянно — только кнопкой.
Нужно устройство, которое стримит звук в HA:

- ESP32-S3 с прошивкой ESPHome `voice_assistant` (Waveshare ESP32-S3 AI AUDIO, ATOM Echo);
- Home Assistant Voice PE или клон;
- Linux/x86 с микрофоном: пакет `wyoming-satellite` (готового docker-образа нет, ставится из PyPI/git).

Пример для Linux (микрофон и колонка на самом хосте):

```bash
python3 -m venv ~/sat-venv && ~/sat-venv/bin/pip install "git+https://github.com/rhasspy/wyoming-satellite"

~/sat-venv/bin/wyoming-satellite --uri tcp://0.0.0.0:10700 --name debiha-satellite \
  --mic-command 'arecord -q -r 16000 -c 1 -f S16_LE -t raw' \
  --snd-command 'aplay -q -r 22050 -c 1 -f S16_LE -t raw' \
  --wake-uri tcp://127.0.0.1:10400 --wake-word-name okay_nabu
```

Затем интеграция Wyoming на порт `10700` → появится `assist_satellite.<имя>`.
У спутника есть селектор конвейера (`select.<имя>_assistant`): `preferred` означает
«предпочтительный конвейер HA», то есть наш GigaEdge, если он помечен звёздочкой.

## 3. Конвейер

В конвейере (Настройки → Голосовые помощники) выставить wake word —
либо на уровне конвейера (`wake_word_entity` + `wake_word_id`), либо через настройки спутника.

## Грабли

- **Телефон и планшет wake word не умеют** — только ESP32/ESPHome-сателлиты и Linux-сателлиты.
- **Синтетическая речь не срабатывает.** Мы проверяли: и прямая подача PCM в openWakeWord,
  и воспроизведение фразы «Okay Nabu» в колонку того же хоста — детекции нет.
  Модели обучены на живых голосах, для проверки нужно говорить самому.
- **Микрофон молчит.** Проверить уровень: `arecord -d 4 -f S16_LE -r 16000 -c 1 -t wav /tmp/m.wav`
  и посчитать RMS (у нас «тишина» = rms 0 при отсутствии микрофона).
- **Своя фраза требует обучения.** «Гига Ёж» готовой модели не имеет: нужен тренинг
  (Colab из репозитория openWakeWord / microWakeWord), на выходе `.tflite` кладётся в контейнер.
- Zeroconf-предупреждения `[Errno 126] Required key not available` в логе сателлита безобидны.
