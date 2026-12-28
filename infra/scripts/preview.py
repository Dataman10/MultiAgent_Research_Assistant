"""Serve the UI without a backend:  python infra/scripts/preview.py  then open http://localhost:8000/?demo"""
import functools
import http.server
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


class Handler(http.server.SimpleHTTPRequestHandler):
    # Windows can report .js as text/plain, which browsers refuse to run as a module.
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript"}

    def translate_path(self, path):
        return super().translate_path(path.removeprefix("/static"))


print("Open http://localhost:8000/?demo")
http.server.ThreadingHTTPServer(("127.0.0.1", 8000), functools.partial(Handler, directory=FRONTEND)).serve_forever()
