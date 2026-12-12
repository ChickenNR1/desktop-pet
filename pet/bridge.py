"""A small local server, so the voice agent can send text to the pet.

The server listens on 127.0.0.1 only. It opens apps, nothing else.

    POST /command     {"text": "Hey Pixel, can you open notepad?"}
    POST /command     plain text body also works
    GET  /health
"""

from __future__ import annotations

import json
import threading
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

from .dispatcher import Dispatcher, Reply

OnText = Callable[[str, bool], Reply]


class _Handler(BaseHTTPRequestHandler):
    server_version = "DesktopPet/0.1"

    def log_message(self, fmt: str, *args) -> None:
        return

    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self) -> None:
        if self.path == "/health":
            self._send(200, {"ok": True, "pet": self.server.pet_name})  # type: ignore[attr-defined]
        else:
            self._send(404, {"ok": False, "error": "unknown path"})

    def do_POST(self) -> None:
        if self.path != "/command":
            self._send(404, {"ok": False, "error": "unknown path"})
            return

        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > 20000:
            self._send(400, {"ok": False, "error": "empty or too large body"})
            return

        raw = self.rfile.read(length)
        force = False
        text = ""
        content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip()
        if content_type == "application/json":
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send(400, {"ok": False, "error": "bad json"})
                return
            if not isinstance(data, dict):
                self._send(400, {"ok": False, "error": "json must be an object"})
                return
            text = str(data.get("text", "")).strip()
            force = bool(data.get("force", False))
        else:
            text = raw.decode("utf-8", "replace").strip()

        if not text:
            self._send(400, {"ok": False, "error": "no text"})
            return

        handler: OnText = self.server.on_text  # type: ignore[attr-defined]
        try:
            reply = handler(text, force)
        except Exception as exc:  # never kill the bridge on one bad sentence
            self._send(500, {"ok": False, "error": str(exc)})
            return
        self._send(200, asdict(reply))


class Bridge:
    """Runs the HTTP server on a background thread."""

    def __init__(self, port: int, on_text: OnText, pet_name: str):
        self._server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
        self._server.daemon_threads = True
        self._server.on_text = on_text  # type: ignore[attr-defined]
        self._server.pet_name = pet_name  # type: ignore[attr-defined]
        self._thread = threading.Thread(target=self._server.serve_forever, name="pet-bridge", daemon=True)

    @property
    def port(self) -> int:
        return self._server.server_address[1]

    def start(self) -> None:
        self._thread.start()
        print(f"Bridge: http://127.0.0.1:{self.port}/command")

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
