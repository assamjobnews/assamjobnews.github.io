#!/usr/bin/env python3
"""
JobNews server: serves the website AND updates jobs automatically.

    python3 server.py              # port 8001, update every 30 minutes
    python3 server.py 8080 15      # port 8080, update every 15 minutes

Open http://localhost:8001 in your browser.

This server is fine for testing and for small/medium traffic. For very large traffic
(lakhs of visitors) put the site on a CDN instead — see "BIG TRAFFIC" in README.md.

Speed features: files are kept in memory, sent gzip-compressed, with ETag / 304 replies
and short cache times, and only public website files are served.
"""
import gzip
import hashlib
import os
import re
import sys
import threading
import time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

import update_jobs

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", 8001))
EVERY_MIN = float(sys.argv[2]) if len(sys.argv) > 2 else float(os.environ.get("UPDATE_MINUTES", 30))

# only these files are public (code, settings and hidden files are never served)
PUBLIC = {
    "/": ("index.html", "text/html; charset=utf-8", "no-cache"),
    "/index.html": ("index.html", "text/html; charset=utf-8", "no-cache"),
    "/jobs.json": ("jobs.json", "application/json; charset=utf-8", "public, max-age=60, stale-while-revalidate=600"),
    "/schemes.json": ("schemes.json", "application/json; charset=utf-8", "public, max-age=60, stale-while-revalidate=600"),
    "/robots.txt": ("robots.txt", "text/plain; charset=utf-8", "public, max-age=86400"),
    "/favicon.ico": (None, "image/x-icon", "public, max-age=86400"),
}
for _p in ['about', 'contact', 'privacy', 'disclaimer', 'terms', 'guides', 'guide-apply-online', 'guide-documents', 'guide-fake-jobs', 'guide-photo-size']:
    PUBLIC["/" + _p + ".html"] = (_p + ".html", "text/html; charset=utf-8", "no-cache")
PUBLIC["/admin.html"] = ("admin.html", "text/html; charset=utf-8", "no-store")
PUBLIC["/config.js"] = ("config.js", "application/javascript; charset=utf-8", "no-cache")
PUBLIC["/ads.txt"] = ("ads.txt", "text/plain; charset=utf-8", "public, max-age=3600")
PUBLIC["/tools.html"] = ("tools.html", "text/html; charset=utf-8", "no-cache")
PUBLIC["/favicon.svg"] = ("favicon.svg", "image/svg+xml", "public, max-age=604800")
PUBLIC["/404.html"] = ("404.html", "text/html; charset=utf-8", "public, max-age=3600")
PUBLIC["/sw.js"] = ("sw.js", "application/javascript; charset=utf-8", "no-cache")
PUBLIC["/bg-engine.js"] = ("bg-engine.js", "application/javascript; charset=utf-8", "public, max-age=300")
PUBLIC["/models/modnet.onnx"] = ("models/modnet.onnx", "application/octet-stream", "public, max-age=2592000, immutable")
# phone app (install) + share image
PUBLIC["/manifest.webmanifest"] = ("manifest.webmanifest", "application/manifest+json; charset=utf-8", "public, max-age=3600")
PUBLIC["/og-image.png"] = ("og-image.png", "image/png", "public, max-age=604800")
for _f in sorted(os.listdir(os.path.join(HERE, "icons"))) if os.path.isdir(os.path.join(HERE, "icons")) else []:
    if _f.endswith(".png"):
        PUBLIC["/icons/" + _f] = ("icons/" + _f, "image/png", "public, max-age=604800")
# organisation logos (logos/*.webp) — cached for 7 days
for _f in sorted(os.listdir(os.path.join(HERE, "logos"))) if os.path.isdir(os.path.join(HERE, "logos")) else []:
    if _f.endswith(".webp"):
        PUBLIC["/logos/" + _f] = ("logos/" + _f, "image/webp", "public, max-age=604800")

_cache = {}            # filename -> (mtime, raw, gz, etag)
_cache_lock = threading.Lock()


def get_file(name):
    path = os.path.join(HERE, name)
    mtime = os.path.getmtime(path)
    item = _cache.get(name)
    if item and item[0] == mtime:
        return item
    with _cache_lock:
        item = _cache.get(name)
        if item and item[0] == mtime:
            return item
        with open(path, "rb") as f:
            raw = f.read()
        item = (mtime, raw, gzip.compress(raw, 6), '"' + hashlib.md5(raw).hexdigest()[:16] + '"')
        _cache[name] = item
        return item


def updater_loop():
    while True:
        try:
            update_jobs.update()
            wait = EVERY_MIN * 60
        except Exception as e:
            update_jobs.log("Update error:", e, "– 🩺 trying again in 5 minutes")
            wait = 5 * 60                     # self-healing: a failed update is retried soon, not after 30 min
        time.sleep(wait)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"      # keep-alive: one connection for many requests
    server_version = "JobNews"
    sys_version = ""

    def _send(self, head_only):
        path = self.path.split("?", 1)[0].split("#", 1)[0]
        entry = PUBLIC.get(path)
        if entry is None and re.fullmatch(r"/job/[a-z0-9-]{1,90}\.html", path):
            entry = (path[1:], "text/html; charset=utf-8", "no-cache")      # job pages (seo_pages.py)
        elif entry is None and re.fullmatch(r"/d/[0-9A-Za-z_-]{1,40}\.json", path):
            entry = (path[1:], "application/json; charset=utf-8", "public, max-age=300")   # full details (rich_details.py)
        elif entry is None and path == "/sitemap.xml":
            entry = ("sitemap.xml", "application/xml; charset=utf-8", "public, max-age=3600")
        if not entry or (entry[0] and not os.path.exists(os.path.join(HERE, entry[0]))):
            return self._not_found(head_only)
        name, ctype, cache = entry
        if name is None:                       # no favicon file: answer quickly instead of 404 spam
            self.send_response(204)
            self.send_header("Cache-Control", cache)
            self.send_header("Content-Length", "0")
            return self.end_headers()
        _, raw, gz, etag = get_file(name)
        common = [("Cache-Control", cache), ("ETag", etag), ("Vary", "Accept-Encoding"),
                  ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "strict-origin-when-cross-origin")]
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            for k, v in common:
                self.send_header(k, v)
            self.send_header("Content-Length", "0")
            return self.end_headers()
        use_gz = "gzip" in (self.headers.get("Accept-Encoding") or "")
        body = gz if use_gz else raw
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        for k, v in common:
            self.send_header(k, v)
        if use_gz:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def _not_found(self, head_only):
        try:
            with open(os.path.join(HERE, "404.html"), "rb") as f:
                body = f.read()
        except OSError:
            return self._plain(404, b"Not found", head_only)
        self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def _plain(self, code, msg, head_only):
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(msg)))
        self.end_headers()
        if not head_only:
            self.wfile.write(msg)

    def do_GET(self):
        try:
            self._send(False)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_HEAD(self):
        try:
            self._send(True)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, fmt, *args):
        pass  # keep the console clean


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 2048      # bigger waiting line for traffic spikes (default is only 5)
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        # visitors closing the page / mobile network drops are normal — do not print tracebacks
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)


if __name__ == "__main__":
    threading.Thread(target=updater_loop, daemon=True).start()
    httpd = Server(("0.0.0.0", PORT), Handler)
    update_jobs.log(f"JobNews running on http://0.0.0.0:{PORT}  ·  auto-update every {EVERY_MIN:g} min")
    httpd.serve_forever()
