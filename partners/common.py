"""Petit socle HTTP commun aux faux partenaires (bibliothèque standard uniquement)."""
import json
import os
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

TOKENS = set()


def new_token():
    token = secrets.token_hex(16)
    TOKENS.add(token)
    return token


class Base(BaseHTTPRequestHandler):
    """Routes déclarées par les sous-classes : ROUTES = [(méthode, préfixe, nom_de_méthode)]."""
    ROUTES = []
    NAME = "partenaire"

    def log_message(self, fmt, *args):
        print(f"[{self.NAME}] {self.command} {self.path} -> {args[1] if len(args) > 1 else ''}", flush=True)

    # -- outils --
    def send_json(self, code, body):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        ctype = self.headers.get("Content-Type", "")
        if "json" in ctype and raw:
            return json.loads(raw)
        if raw:
            return {k: v[0] for k, v in parse_qs(raw.decode()).items()}
        return {}

    def bearer_ok(self):
        auth = self.headers.get("Authorization", "")
        return auth.startswith("Bearer ") and auth[7:] in TOKENS

    def query(self):
        return {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}

    # -- routage --
    def dispatch(self, method):
        path = urlparse(self.path).path
        if path == "/health":
            return self.send_json(200, {"status": "UP", "service": self.NAME})
        for m, prefix, handler in self.ROUTES:
            if m == method and path.startswith(prefix):
                return getattr(self, handler)(path[len(prefix):])
        self.send_json(404, {"error": "route inconnue", "path": path})

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")


def serve(handler):
    port = int(os.environ.get("PORT", "8000"))
    print(f"{handler.NAME} écoute sur le port {port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), handler).serve_forever()
