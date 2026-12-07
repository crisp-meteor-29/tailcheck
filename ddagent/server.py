"""Tiny web UI server (standard library only).

Serves the single-page UI from web/ and one API endpoint:
    GET /api/diligence?q=BONK&format=html|md|json
Results are cached for 120 seconds per query so repeated demo clicks do
not hammer the free APIs.
"""

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .agent import DiligenceAgent
from .render import to_html, to_markdown

_CACHE = {}
_CACHE_TTL = 120
_HERE = os.path.dirname(os.path.abspath(__file__))
_WEB_DIR = os.path.join(os.path.dirname(_HERE), "web")


def _run_cached(query):
    now = time.time()
    entry = _CACHE.get(query.lower())
    if entry and now - entry[0] < _CACHE_TTL:
        return entry[1]
    agent = DiligenceAgent()
    report = agent.run(query)
    _CACHE[query.lower()] = (now, report)
    return report


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep the console quiet
        pass

    def _send(self, status, body, content_type):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            path = os.path.join(_WEB_DIR, "index.html")
            with open(path, "r", encoding="utf-8") as fh:
                self._send(200, fh.read(), "text/html; charset=utf-8")
            return
        if parsed.path == "/health":
            self._send(200, json.dumps({"ok": True}), "application/json")
            return
        if parsed.path == "/api/diligence":
            params = parse_qs(parsed.query)
            query = (params.get("q") or [""])[0].strip()
            fmt = (params.get("format") or ["html"])[0]
            if not query:
                self._send(400, json.dumps({"error": "missing ?q=ticker-or-mint"}),
                           "application/json")
                return
            try:
                report = _run_cached(query)
            except Exception as exc:  # noqa: BLE001 - surface the failure
                self._send(502, json.dumps({"error": str(exc)}), "application/json")
                return
            if fmt == "md":
                self._send(200, to_markdown(report), "text/markdown; charset=utf-8")
            elif fmt == "json":
                self._send(200, json.dumps(report, indent=2, ensure_ascii=False),
                           "application/json")
            else:
                self._send(200, to_html(report), "text/html; charset=utf-8")
            return
        self._send(404, "not found", "text/plain")


def serve(host="127.0.0.1", port=8000):
    server = ThreadingHTTPServer((host, port), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
