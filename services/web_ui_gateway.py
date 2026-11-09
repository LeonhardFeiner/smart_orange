"""
Stand-in for the EB7000's own `POST /bin/modbus` endpoint.

The controller's web UI posts raw Modbus TCP frames to `/bin/modbus` on the
device and expects the raw reply bytes back. That handler on the device
sometimes breaks and answers every request with HTTP 500 (static files and
the Modbus TCP server on port 502 keep working); the UI only retries on 400,
so it then hangs on "Regelungsdatenlesen ..." until the controller is power
cycled. The reverse proxy routes `/bin/modbus` here instead, and we forward
the frame over port 502.

On no reply we answer 400 after a short pause, which makes the UI retry
instead of hanging.
"""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from eb7000.core import _send_modbus

MAX_FRAME = 260  # Modbus TCP ADU limit
RETRY_DELAY = 1.0


def _make_handler(host: str, port: int):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            frame = self.rfile.read(length) if 0 < length <= MAX_FRAME else b""
            resp = _send_modbus(frame, host, port, timeout=3.0) if len(frame) >= 8 else None
            if resp:
                self._reply(200, resp)
            else:
                threading.Event().wait(RETRY_DELAY)
                self._reply(400, b"")

        def _reply(self, status: int, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args) -> None:
            pass

    return Handler


def start(bind: str, listen_port: int, host: str, port: int) -> None:
    server = ThreadingHTTPServer((bind, listen_port), _make_handler(host, port))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, name="web-ui-gateway", daemon=True).start()
    print(f"[INFO] Web UI gateway listening on {bind}:{listen_port}")
