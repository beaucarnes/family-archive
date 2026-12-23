#!/usr/bin/env python3
"""
Unified local SPA dev server for the multi-family hub on a single port (default 8765).
Mirrors Firebase Hosting rewrites:
  - /families/<slug>/... -> serves static files directly (404 if missing)
  - /, /beau, /nielda, /<slug>, /family/<slug> -> serves public/index.html

Usage:
  python3 hosting/serve_local.py [port]
"""
import http.server
import os
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent / "public"
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765


class SPAHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        # Prevent stale caching during local development
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_GET(self):
        clean_path = unquote(self.path.split("?", 1)[0])
        rel = clean_path.lstrip("/")
        target = ROOT / rel
        if not rel or (not target.exists() or target.is_dir()):
            if clean_path.startswith("/families/"):
                self.send_error(404, "Not Found")
                return
            self.path = "/index.html"
        return super().do_GET()

    def log_message(self, fmt, *args):
        pass


class ReuseAddrServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True


if __name__ == "__main__":
    os.chdir(ROOT)
    with ReuseAddrServer(("127.0.0.1", PORT), SPAHandler) as httpd:
        print(f"Serving multi-family hub at http://localhost:{PORT}/")
        print(f"  Beau:   http://localhost:{PORT}/  or  http://localhost:{PORT}/beau")
        print(f"  Nielda: http://localhost:{PORT}/nielda")
        httpd.serve_forever()
