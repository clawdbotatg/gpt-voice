#!/usr/bin/env python3
"""Minimal server for the gpt-realtime WebRTC demo.

Serves index.html and mints ephemeral client secrets so the real
OPENAI_API_KEY never reaches the browser. Pure stdlib.

Run:  python3 serve.py   (reads OPENAI_API_KEY from ./.env or the environment)
"""
import json
import os
import socket
import ssl
import subprocess
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).parent
PORT = int(os.environ.get("DEMO_PORT", "8123"))
TLS_PORT = int(os.environ.get("DEMO_TLS_PORT", "8443"))
MODEL = os.environ.get("REALTIME_MODEL", "gpt-realtime")
CERT_DIR = HERE / ".cert"  # gitignored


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


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return ""


def ensure_cert(ip):
    """Self-signed cert so getUserMedia works over the LAN (http on a LAN IP
    is not a secure context — the browser refuses the mic). Regenerated if the
    LAN IP is no longer in the SAN list."""
    cert, key = CERT_DIR / "cert.pem", CERT_DIR / "key.pem"
    san = f"subjectAltName=DNS:localhost,IP:127.0.0.1" + (f",IP:{ip}" if ip else "")
    stamp = CERT_DIR / "san.txt"
    if not (cert.exists() and key.exists() and stamp.exists() and stamp.read_text() == san):
        CERT_DIR.mkdir(exist_ok=True)
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
            "-keyout", str(key), "-out", str(cert), "-days", "365",
            "-subj", "/CN=gpt-voice-demo", "-addext", san,
        ], check=True, capture_output=True)
        stamp.write_text(san)
    return cert, key


if __name__ == "__main__":
    load_env()
    ip = lan_ip()
    threading.Thread(
        target=ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever,
        daemon=True,
    ).start()
    print(f"http://127.0.0.1:{PORT}  (model: {MODEL})")
    try:
        cert, key = ensure_cert(ip)
        tls_srv = ThreadingHTTPServer(("0.0.0.0", TLS_PORT), Handler)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        tls_srv.socket = ctx.wrap_socket(tls_srv.socket, server_side=True)
        if ip:
            print(f"https://{ip}:{TLS_PORT}  (LAN — accept the self-signed cert warning)")
        print(f"https://127.0.0.1:{TLS_PORT}")
        tls_srv.serve_forever()
    except FileNotFoundError:
        print("openssl not found — LAN HTTPS disabled, http://127.0.0.1 only")
        threading.Event().wait()
