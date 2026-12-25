#!/usr/bin/env python3
"""Try the whole thing on a computer: the review page with the Python analysis behind it.

    python3 webengine/fetch_pyodide.py && python3 webengine/pack.py && python3 webengine/serve.py
    then open http://127.0.0.1:8017/web/index.html, go to Files and open fixtures/linked_turns.skr

Serves this computer only. The page itself is not changed; one script line is added on the way out, as the iPhone app does. Standard library only.
"""
import http.server
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
OPEN = ("web", "webengine", "fixtures", "out")
CSP = "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; connect-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:"


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {"": "application/octet-stream", ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".json": "application/json",
                      ".wasm": "application/wasm", ".zip": "application/zip", ".png": "image/png"}
    script = os.environ.get("EDGEHOLD_SCRIPT", "engine.js")  # the test sets phone.js

    def __init__(self, *a):
        super().__init__(*a, directory=str(ROOT))

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        super().end_headers()

    def do_GET(self):
        path = pathlib.Path(self.translate_path(self.path))
        if not any((ROOT / d) in path.parents for d in OPEN) or not path.is_file():
            return self.send_error(404)
        if path != ROOT / "web" / "index.html":
            return super().do_GET()
        b = path.read_bytes().replace(b"</body>", f'<script type="module" src="../webengine/{self.script}"></script></body>'.encode())
        self.send_response(200)
        self.send_header("Content-Type", self.extensions_map[".html"])
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8017
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler) as s:
        print(f"http://127.0.0.1:{s.server_address[1]}/web/index.html", flush=True)
        try:
            s.serve_forever()
        except KeyboardInterrupt:
            pass
