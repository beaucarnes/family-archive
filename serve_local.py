#!/usr/bin/env python3
"""
Unified local SPA dev server for the multi-family hub on a single port (default 8765).
Mirrors Firebase Hosting rewrites + Firebase Storage optional per-family read passwords:
  - /families/<slug>/... -> serves static files directly (401 if password-protected and unauthorized, 404 if missing)
  - /, /beau, /nielda, /<slug>, /family/<slug> -> serves public/index.html

Usage:
  python3 hosting/serve_local.py [port]
"""
import hmac
import http.server
import json
import os
import sys
from pathlib import Path
from urllib.parse import unquote

HOSTING_DIR = Path(__file__).resolve().parent
ROOT = HOSTING_DIR / "public"
PW_STORE = HOSTING_DIR / ".family_passwords.local.json"
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765


def get_protected_bearer(slug: str) -> str | None:
    if not PW_STORE.exists():
        return None
    try:
        data = json.loads(PW_STORE.read_text(encoding="utf-8"))
        entry = data.get(slug)
        return entry.get("localBearer") if isinstance(entry, dict) else None
    except Exception:
        return None


class SPAHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        if self.path.split("?", 1)[0].startswith("/era/"):
            self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        else:
            self.send_header("Cache-Control", "no-cache")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        clean_path = unquote(self.path.split("?", 1)[0])
        rel = clean_path.lstrip("/")

        if clean_path.startswith("/families/"):
            parts = rel.split("/")
            slug = parts[1].lower() if len(parts) >= 2 else ""
            expected = get_protected_bearer(slug)
            if expected:
                auth_hdr = self.headers.get("Authorization", "")
                provided = auth_hdr[7:].strip() if auth_hdr.startswith("Bearer ") else ""
                if not provided or not hmac.compare_digest(provided, expected):
                    self.send_response(401)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"error":"password_required"}')
                    return

        if clean_path.startswith("/era/"):
            era = ROOT / rel
            if not (era.is_file() and era.suffix.lower() == ".jpg" and era.resolve().parent == (ROOT / "era").resolve()):
                self.send_error(404, "Not Found")
                return
            return super().do_GET()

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
