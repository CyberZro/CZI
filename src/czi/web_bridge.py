"""Optional loopback-only, read-only bridge for the CZI browser edition."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import sqlite3
from urllib.parse import parse_qs, unquote, urlsplit

from .newsroom import SCHEMA, edition_json, story_payload


MAX_PORT = 65535


class CziHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, address, store, weights, static_dir: Path):
        super().__init__(address, CziRequestHandler)
        self.store = store
        self.weights = weights
        self.static_dir = static_dir.resolve()


class CziRequestHandler(BaseHTTPRequestHandler):
    server_version = "CZI"
    sys_version = ""

    def log_message(self, format_, *args):
        print(f"CZI web · {self.address_string()} · {format_ % args}", flush=True)

    def valid_request_origin(self) -> bool:
        expected_port = self.server.server_port
        hosts = {f"127.0.0.1:{expected_port}", f"localhost:{expected_port}"}
        if expected_port == 80:
            hosts.update(("127.0.0.1", "localhost"))
        if self.headers.get("Host", "") not in hosts:
            return False
        origin = self.headers.get("Origin")
        if not origin:
            return True
        try:
            parts = urlsplit(origin)
            port = parts.port
        except ValueError:
            return False
        if (parts.scheme != "http" or parts.hostname not in {"127.0.0.1", "localhost"}
                or parts.username or parts.password):
            return False
        return (port in {expected_port, 5173, 4173} and not parts.path
                and not parts.query and not parts.fragment)

    def common_headers(self, content_type: str, length: int, *, cache: str = "no-store"):
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")

    def send_bytes(self, status: int, body: bytes, content_type: str, *, cache="no-store"):
        self.send_response(status)
        self.common_headers(content_type, len(body), cache=cache)
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status: int, value):
        body = (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        self.send_bytes(status, body, "application/json; charset=utf-8")

    def deny(self, status=403):
        self.send_json(status, {"error": "Request rejected by the local CZI bridge policy"})

    def do_GET(self):
        if not self.valid_request_origin():
            self.deny()
            return
        try:
            parts = urlsplit(self.path)
            if parts.path == "/api/health":
                if parts.query:
                    self.deny(400)
                    return
                self.send_json(200, {"status": "ok", "schema": SCHEMA, "mode": "read-only"})
                return
            if parts.path == "/api/edition":
                if parts.query:
                    self.deny(400)
                    return
                self.send_bytes(200, edition_json(self.server.store, self.server.weights),
                                "application/json; charset=utf-8")
                return
            if parts.path == "/api/story":
                try:
                    query = parse_qs(parts.query, keep_blank_values=False, max_num_fields=4)
                except ValueError:
                    self.deny(400)
                    return
                if set(query) != {"id"} or len(query["id"]) != 1 or not query["id"][0].isdigit():
                    self.deny(400)
                    return
                event_id = int(query["id"][0])
                if not 1 <= event_id <= 9223372036854775807:
                    self.deny(400)
                    return
                story = story_payload(self.server.store, event_id)
                if story is None:
                    self.send_json(404, {"error": "Story not found in the local edition"})
                    return
                self.send_json(200, {"schema": "czi.story.v1", "story": story})
                return
            if parts.path.startswith("/api/"):
                self.send_json(404, {"error": "Unknown read-only CZI endpoint"})
                return
            self.serve_static(parts.path)
        except (ValueError, OSError, UnicodeError, sqlite3.Error):
            self.send_json(500, {"error": "The local edition could not be read"})

    def serve_static(self, raw_path: str):
        try:
            decoded = unquote(raw_path, errors="strict")
        except UnicodeError:
            self.deny(400)
            return
        if "\x00" in decoded or "\\" in decoded or any(part == ".." for part in decoded.split("/")):
            self.deny(400)
            return
        relative = "index.html" if decoded == "/" else decoded.lstrip("/")
        if not relative or relative.endswith("/"):
            self.deny(404)
            return
        root = self.server.static_dir
        target = (root / relative).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            self.deny(403)
            return
        if not target.is_file():
            self.send_json(404, {"error": "Publication asset not found"})
            return
        body = target.read_bytes()
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type in {"application/javascript", "application/json",
                                                                  "application/manifest+json"}:
            content_type += "; charset=utf-8"
        cache = "no-cache" if target.name in {"index.html", "sw.js", "manifest.webmanifest"} else "public, max-age=86400"
        self.send_response(200)
        self.common_headers(content_type, len(body), cache=cache)
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data: https:; font-src 'self'; connect-src 'self'; object-src 'none'; "
                         "base-uri 'none'; frame-ancestors 'none'; manifest-src 'self'; worker-src 'self'")
        self.end_headers()
        self.wfile.write(body)

    def reject_mutation(self):
        self.deny(405 if self.valid_request_origin() else 403)

    def do_POST(self):
        self.reject_mutation()

    def do_PUT(self):
        self.reject_mutation()

    def do_PATCH(self):
        self.reject_mutation()

    def do_DELETE(self):
        self.reject_mutation()


def default_static_dir(module: Path = Path(__file__)) -> Path:
    """web/dist beside the installed package, or at the root of a checkout."""
    package = module.resolve().parent
    installed, checkout = (base / "web" / "dist" for base in (package.parent, package.parents[1]))
    return installed if (installed / "index.html").is_file() else checkout


def make_server(store, weights=(5, 3, 2), static_dir: Path | None = None, port: int = 0) -> CziHTTPServer:
    if not 0 <= port <= MAX_PORT:
        raise ValueError("CZI web port must be between 0 and 65535")
    return CziHTTPServer(("127.0.0.1", port), store, weights, static_dir or default_static_dir())


def run_web(store, prefs, port: int = 8765):
    if not 1 <= port <= MAX_PORT:
        raise ValueError("CZI web port must be between 1 and 65535")
    server = make_server(store, prefs.weights, port=port)
    if not (server.static_dir / "index.html").is_file():
        server.server_close()
        raise ValueError("The browser edition is not built; build web/ before running 'czi web'")
    print(f"CZI browser edition · http://127.0.0.1:{server.server_port}/ · read-only loopback", flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        server.server_close()
    return 0
