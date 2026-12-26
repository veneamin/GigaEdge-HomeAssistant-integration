#!/usr/bin/env python3
"""Мост GigaEdge ↔ Home Assistant Assist.

Держит демо `offline_assistant_demo` в текстовом режиме и превращает его в HTTP-сервис:
HA (или что угодно) шлёт POST /ask {"text": "..."} — демо выполняет вызовы через MCP-сервер HA
и возвращает ответ, который затем озвучивает конвейер Assist.

Пути и адреса берутся из окружения, чтобы один файл работал и на Mozg, и на debiha:
    GIGA_EDGE_SDK       каталог SDK, где лежат build/ и example/ (по умолчанию /home/vinny/gigaedge/giga-edge-sdk)
    GIGA_EDGE_HA_URL    MCP-эндпоинт HA (по умолчанию http://10.50.0.2:8123/api/mcp/assist)
    GIGA_EDGE_HA_TOKEN_FILE, GIGA_EDGE_ANSWER_TIMEOUT_S, GIGA_EDGE_ESCALATE_TIMEOUT_S
"""

import argparse
import json
import os
import selectors
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SDK = os.environ.get("GIGA_EDGE_SDK", "/home/vinny/gigaedge/giga-edge-sdk")
DEMO = os.path.join(SDK, "build/offline_assistant/offline_assistant_demo")
WORKDIR = os.path.join(SDK, "example/offline_assistant")
MODEL = os.environ.get("GIGA_EDGE_MODEL", os.path.join(WORKDIR, "model"))
HA_URL = os.environ.get("GIGA_EDGE_HA_URL", "http://10.50.0.2:8123/api/mcp/assist")
ANSWER_PREFIX = ">> answer: "
ESCALATED_PREFIX = ">> escalated: "
REQUEST_PREFIX = ">> request: "

START_TIMEOUT_S = 120
ANSWER_TIMEOUT_S = float(os.environ.get("GIGA_EDGE_ANSWER_TIMEOUT_S", "45"))
ESCALATE_TIMEOUT_S = float(os.environ.get("GIGA_EDGE_ESCALATE_TIMEOUT_S", "30"))
REFUSAL_MARKERS = (
    "не умею", "только управля", "управляю умным домом", "управляю устройствами", "только с умным домом",
    "могу помочь только", "пошло не так",
)
# Маркеры «отравленного контекста»: демо живёт долго, и один неудачный вызов инструмента оседает в истории —
# после этого модель повторяет «данные недоступны» на любой вопрос про это устройство. Лечится перезапуском демо.
STALE_MARKERS = tuple(
    marker.strip().lower()
    for marker in os.environ.get(
        "GIGA_EDGE_STALE_MARKERS",
        "не удалось получить данные,устройство недоступно,устройства недоступны",
    ).split(",")
    if marker.strip()
)


class Demo:
    """Живой процесс демо: одна реплика за раз, ответ читается из stdout."""

    def __init__(self, token: str) -> None:
        self.token = token
        self.process: subprocess.Popen | None = None
        self.lock = threading.Lock()
        self.started_at = 0.0
        self.turns = 0

    def _start(self) -> None:
        env = dict(os.environ)
        env["GIGA_EDGE_HA_TOKEN"] = self.token
        env["NO_PROXY"] = "10.50.0.2,127.0.0.1,localhost,polza.ai"
        env["no_proxy"] = env["NO_PROXY"]
        self.process = subprocess.Popen(
            ["stdbuf", "-o0", "-e0", DEMO, "--text", "--mute", "--ha-url", HA_URL, MODEL],
            cwd=WORKDIR,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=open("/tmp/gigaedge_bridge_demo.log", "a", buffering=1),
            text=True,
            bufsize=1,
        )
        deadline = time.time() + START_TIMEOUT_S
        while time.time() < deadline:
            line = self._readline(1.0)
            if line is None:
                if self.process.poll() is not None:
                    raise RuntimeError("демо завершилось на старте, см. /tmp/gigaedge_bridge_demo.log")
                continue
            if "model loaded" in line:
                self.started_at = time.time()
                return
        raise RuntimeError("демо не загрузилось за %d с" % START_TIMEOUT_S)

    def _readline(self, timeout: float) -> str | None:
        assert self.process is not None and self.process.stdout is not None
        with selectors.DefaultSelector() as selector:
            selector.register(self.process.stdout, selectors.EVENT_READ)
            if not selector.select(timeout):
                return None
        return self.process.stdout.readline()

    def ensure(self) -> None:
        if self.process is None or self.process.poll() is not None:
            self._start()

    def ask(self, text: str) -> dict:
        with self.lock:
            self.ensure()
            assert self.process is not None and self.process.stdin is not None
            started = time.time()
            self.process.stdin.write(text.strip() + "\n")
            self.process.stdin.flush()
            answer = None
            while time.time() - started < ANSWER_TIMEOUT_S:
                line = self._readline(1.0)
                if line is None:
                    if self.process.poll() is not None:
                        self.process = None
                        return {"error": "демо упало", "text": ""}
                    continue
                line = line.rstrip("\n")
                if line.startswith(ANSWER_PREFIX):
                    answer = line[len(ANSWER_PREFIX):]
                    break
                if line.startswith(REQUEST_PREFIX):
                    continue
            if answer is None:
                return {"error": "нет ответа за %.0f с" % ANSWER_TIMEOUT_S, "text": ""}
            # Отказ («не умею») демо отправляет во внешнюю модель и печатает строку эскалации: ждём её долго,
            # иначе Assist озвучит отказ вместо ответа внешней модели.
            refusal = any(marker in answer.lower() for marker in REFUSAL_MARKERS)
            extra_deadline = time.time() + (ESCALATE_TIMEOUT_S if refusal else 1.5)
            escalated = None
            while time.time() < extra_deadline:
                line = self._readline(0.3)
                if line is None:
                    continue  # тишина: демо ещё считает внешнюю модель, ждём до дедлайна
                line = line.rstrip("\n")
                if line.startswith(ESCALATED_PREFIX):
                    escalated = line[len(ESCALATED_PREFIX):]
                    break
                if not line.startswith(">> "):
                    break
            self.turns += 1
            if any(marker in (escalated or answer).lower() for marker in STALE_MARKERS):
                # Один повтор с чистым контекстом: обычно со второго раза ответ нормальный.
                self.restart("ответ-заглушка: %s" % (escalated or answer)[:80])
                retry_started = time.time()
                self.process.stdin.write(text.strip() + "\n")
                self.process.stdin.flush()
                retry_answer = None
                while time.time() - retry_started < ANSWER_TIMEOUT_S:
                    line = self._readline(1.0)
                    if line is None:
                        if self.process.poll() is not None:
                            self.process = None
                            break
                        continue
                    line = line.rstrip("\n")
                    if line.startswith(ANSWER_PREFIX):
                        retry_answer = line[len(ANSWER_PREFIX):]
                        break
                if retry_answer and not any(m in retry_answer.lower() for m in STALE_MARKERS):
                    sys.stderr.write("[bridge] повтор с чистым контекстом дал ответ\n")
                    return {
                        "text": retry_answer,
                        "intent_answer": retry_answer,
                        "escalated": False,
                        "retried": True,
                        "elapsed_ms": int((time.time() - started) * 1000),
                    }
            return {
                "text": escalated or answer,
                "intent_answer": answer,
                "escalated": escalated is not None,
                "elapsed_ms": int((time.time() - started) * 1000),
            }

    def restart(self, reason: str) -> None:
        """Перезапустить демо, чтобы стереть историю диалога."""
        sys.stderr.write("[bridge] перезапуск демо: %s\n" % reason)
        self.stop()
        self.ensure()

    def stop(self) -> None:
        if self.process is None:
            return
        try:
            if self.process.stdin:
                self.process.stdin.close()
            self.process.terminate()
            self.process.wait(timeout=5)
        except Exception:  # noqa: BLE001
            self.process.kill()
        self.process = None


def make_handler(demo: Demo):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # noqa: A003
            sys.stderr.write("[bridge] %s %s\n" % (time.strftime("%H:%M:%S"), fmt % args))

        def _reply(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.split("?")[0] == "/health":
                demo.ensure()
                self._reply(200, {
                    "ok": True,
                    "host": os.uname().nodename,
                    "ha_url": HA_URL,
                    "uptime_s": int(time.time() - demo.started_at),
                    "turns": demo.turns,
                })
            else:
                self._reply(404, {"error": "not found"})

        def do_POST(self):
            path = self.path.split("?")[0]
            if path not in ("/ask", "/v1/ask"):
                self._reply(404, {"error": "not found"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                self._reply(400, {"error": "bad json"})
                return
            text = str(payload.get("text") or "").strip()
            if not text:
                self._reply(400, {"error": "empty text"})
                return
            try:
                self._reply(200, demo.ask(text))
            except Exception as error:  # noqa: BLE001
                self._reply(500, {"error": str(error), "text": ""})

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--token-file", default=os.path.expanduser("~/.config/gigaedge/ha_token"))
    args = parser.parse_args()

    token = open(os.path.expanduser(args.token_file), encoding="utf-8").read().strip()
    demo = Demo(token)
    demo.ensure()
    server = ThreadingHTTPServer((args.host, args.port), make_handler(demo))
    print("gigaedge bridge: http://%s:%d/ask, HA %s, демо загружено за %.1f с"
          % (args.host, args.port, HA_URL, time.time() - demo.started_at), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        demo.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
