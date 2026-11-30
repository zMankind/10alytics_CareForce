import json
from http.server import BaseHTTPRequestHandler

from _common import MAX_BODY, api_error_info, ask, provider_ready, send_json, send_options


class handler(BaseHTTPRequestHandler):
    def do_OPTIONS(self) -> None:
        send_options(self)

    def do_POST(self) -> None:
        if not provider_ready():
            send_json(self, 503, {"error": "no_key"})
            return

        if "application/json" not in (self.headers.get("Content-Type") or ""):
            send_json(self, 415, {"error": "json_required"})
            return

        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            send_json(self, 411, {"error": "length_required"})
            return

        if length <= 0 or length > MAX_BODY:
            send_json(self, 413, {"error": "body_too_large"})
            return

        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            send_json(self, 400, {"error": "bad_json"})
            return

        question = body.get("question")
        if not isinstance(question, str) or not question.strip():
            send_json(self, 400, {"error": "empty_question"})
            return
        if len(question) > 500:
            send_json(self, 400, {"error": "question_too_long"})
            return

        history = body.get("history") if isinstance(body.get("history"), list) else []
        context = body.get("context") if isinstance(body.get("context"), dict) else {}
        try:
            send_json(self, 200, ask(question, history, context))
        except ValueError as exc:
            send_json(self, 400, {"error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            info = api_error_info(exc)
            if info is not None:
                send_json(self, 502, {"error": "upstream", "detail": info[1]})
            else:
                send_json(self, 500, {"error": "server"})
