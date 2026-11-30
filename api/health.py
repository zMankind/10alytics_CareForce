from http.server import BaseHTTPRequestHandler

from _common import provider, provider_ready, send_json, send_options


class handler(BaseHTTPRequestHandler):
    def do_OPTIONS(self) -> None:
        send_options(self)

    def do_GET(self) -> None:
        send_json(self, 200, {
            "ok": True,
            "live": provider_ready(),
            "provider": provider(),
        })
