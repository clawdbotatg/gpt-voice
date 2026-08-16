#!/usr/bin/env python3
"""Minimal server for the gpt-realtime WebRTC demo.

Serves index.html and mints ephemeral client secrets so the real
OPENAI_API_KEY never reaches the browser. Pure stdlib.

Run:  python3 serve.py   (reads OPENAI_API_KEY from ./.env or the environment)
"""
import json
import os
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).parent
PORT = int(os.environ.get("DEMO_PORT", "8123"))
MODEL = os.environ.get("REALTIME_MODEL", "gpt-realtime")


def load_env():
    env_file = HERE / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def mint_client_secret():
    key = os.environ.get("OPENAI_API_KEY", "")
    if not key or key == "XXX":
        return 500, {"error": "OPENAI_API_KEY missing — copy .env.example to .env and fill it in"}
    body = json.dumps({
        "session": {
            "type": "realtime",
            "model": MODEL,
            "instructions": (
                "You are a friendly, concise voice assistant for a demo. "
                "Keep answers short and conversational."
            ),
            "audio": {
                "input": {
                    "turn_detection": {"type": "semantic_vad", "eagerness": "auto"},
                    "transcription": {"model": "gpt-4o-mini-transcribe"},
                },
                "output": {"voice": "marin"},
            },
            "tools": [{
                "type": "function",
                "name": "flip_coin",
                "description": "Flip a coin and return heads or tails.",
                "parameters": {"type": "object", "properties": {}},
            }],
        }
    }).encode()
    req = urllib.request.Request(
        "https://api.openai.com/v1/realtime/client_secrets",
        data=body,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return 200, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read().decode()[:2000]}
    except Exception as e:  # network etc.
        return 502, {"error": str(e)}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, data, ctype="application/json"):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path.split("?")[0] in ("/", "/index.html"):
            self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path == "/token":
            code, data = mint_client_secret()
            self._send(code, data)
        else:
            self._send(404, {"error": "not found"})

    def log_message(self, fmt, *args):
        print("%s %s" % (self.address_string(), fmt % args))


if __name__ == "__main__":
    load_env()
    print(f"http://127.0.0.1:{PORT}  (model: {MODEL})")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
