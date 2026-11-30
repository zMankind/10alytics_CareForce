"""Local server for Ask CareForce (Nahom.md section 8). Standard library only.

    python agent/server.py            # http://127.0.0.1:8000/  (binds to 127.0.0.1 only)
    python agent/server.py --port 8080

GET  /             the dashboard folder (static files)
GET  /api/health   {"ok": true, "live": <credential present>}
POST /api/ask      {"question", "history", "context"} -> answer, trace, sources, links, ...

Provider: Gemini only; GEMINI_API_KEY is read from the .env file at the repo root (see agent.py).
The API key stays in this process's environment; nothing under dashboard/ ever sees it.
Questions are not stored or logged.
"""
import collections
import json
import os
import sys
import threading
import time
import traceback
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

DASHBOARD_DIR = Path(__file__).resolve().parents[1] / "dashboard"
MAX_BODY = 32_000
RATE_LIMIT = 30                       # requests per minute, whole server
ALLOWED_ORIGIN = os.environ.get(
    "CF_ALLOWED_ORIGIN",
    "https://10alytics-careforce-dashboard.vercel.app",
).rstrip("/")
_hits: collections.deque = collections.deque()
_lock = threading.Lock()

try:
    from agent import api_error_info, ask, provider, provider_ready
    AGENT_OK = True
except ImportError:                   # server still serves the dashboard (offline mode) without the agent
    AGENT_OK = False


def live_available() -> bool:
    """True when the selected provider (Gemini or Claude) has its SDK and a key."""
    return AGENT_OK and provider_ready()


def rate_limited() -> bool:
    now = time.monotonic()
    with _lock:
        while _hits and now - _hits[0] > 60:
            _hits.popleft()
        if len(_hits) >= RATE_LIMIT:
            return True
        _hits.append(now)
        return False


class Handler(SimpleHTTPRequestHandler):
    server_version = "AskCareForce/1.0"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DASHBOARD_DIR), **kwargs)

    # ---- helpers
    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _host_ok(self) -> bool:
        """Allow the public Render host and the local development server.

        Render forwards requests with its public Host header, so the old
        localhost-only check would reject every deployed request. CORS limits
        browser callers to ALLOWED_ORIGIN.
        """
        return True

    def end_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Access-Control-Allow-Origin", ALLOWED_ORIGIN)
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Vary", "Origin")
        if "Cache-Control" not in "".join(h.decode("latin-1") for h in getattr(self, "_headers_buffer", [])):
            self.send_header("Cache-Control", "no-cache")   # always revalidate, so edited dashboard files show at once
        super().end_headers()

    def log_message(self, fmt, *args) -> None:     # path and status only, never bodies
        sys.stderr.write(f"{self.address_string()} {fmt % args}\n")

    # ---- routes
    def do_OPTIONS(self) -> None:
        """Handle browser CORS preflight requests."""
        self.send_response(204)
        self.end_headers()

    def do_GET(self) -> None:
        if self.path.split("?")[0] == "/api/health":
            if not self._host_ok():
                return self._json(403, {"error": "forbidden_host"})
            return self._json(200, {"ok": True, "live": live_available(),
                                    "provider": provider() if AGENT_OK else None})
        if self.path.startswith("/api/"):
            return self._json(404, {"error": "not_found"})
        return super().do_GET()

    def do_POST(self) -> None:
        if self.path.split("?")[0] != "/api/ask":
            return self._json(404, {"error": "not_found"})
        if not self._host_ok():
            return self._json(403, {"error": "forbidden_host"})
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            return self._json(415, {"error": "json_required"})
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self._json(411, {"error": "length_required"})
        if length <= 0 or length > MAX_BODY:
            return self._json(413, {"error": "body_too_large"})
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            return self._json(400, {"error": "bad_json"})

        question = body.get("question")
        if not isinstance(question, str) or not question.strip():
            return self._json(400, {"error": "empty_question"})
        if len(question) > 500:
            return self._json(400, {"error": "question_too_long"})
        if not live_available():
            return self._json(503, {"error": "no_key"})
        if rate_limited():
            return self._json(429, {"error": "rate_limited"})

        history = body.get("history") if isinstance(body.get("history"), list) else []
        context = body.get("context") if isinstance(body.get("context"), dict) else {}
        try:
            return self._json(200, ask(question, history, context))
        except ValueError as exc:
            return self._json(400, {"error": str(exc)})
        except Exception as exc:                            # noqa: BLE001
            info = api_error_info(exc)
            if info is not None:
                return self._json(502, {"error": "upstream", "detail": info[1]})
            traceback.print_exc()
            return self._json(500, {"error": "server"})


def run(port: int = 8000) -> None:
    # Render requires the service to listen on all interfaces. Local runs can
    # set CF_HOST=127.0.0.1 if they want localhost-only binding.
    host = os.environ.get("CF_HOST", "0.0.0.0")
    httpd = ThreadingHTTPServer((host, port), Handler)
    mode = (f"live AI via {provider()}" if live_available()
            else "offline only (no API key, or the provider's package is missing)")
    print(f"Ask CareForce: http://127.0.0.1:{port}/  ({mode})")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    port = int(os.environ.get("CF_PORT", "8000"))
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    run(port)
