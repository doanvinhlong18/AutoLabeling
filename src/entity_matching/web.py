import base64
import hashlib
import hmac
import os
import re
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from entity_matching.data_browser import (
    MAX_PAGE_ROWS,
    BrowserError,
    DataBrowser,
    encode_response,
    page_integer,
)
from entity_matching.pair_browser import joined_pairs

UI_ROOT = Path(__file__).resolve().parents[2] / "ui"
ASSETS = {
    "/": ("data.html", "text/html; charset=utf-8"),
    "/index.html": ("data.html", "text/html; charset=utf-8"),
    "/data.html": ("data.html", "text/html; charset=utf-8"),
    "/flow.html": ("flow.html", "text/html; charset=utf-8"),
    "/flow.css": ("flow.css", "text/css; charset=utf-8"),
    "/flow.js": ("flow.js", "text/javascript; charset=utf-8"),
    "/flow-app.js": ("flow-app.js", "text/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/data-styles.css": ("data-styles.css", "text/css; charset=utf-8"),
    "/core.js": ("core.js", "text/javascript; charset=utf-8"),
    "/data-app.js": ("data-app.js", "text/javascript; charset=utf-8"),
    "/pair-view.js": ("pair-view.js", "text/javascript; charset=utf-8"),
    "/data-guide.js": ("data-guide.js", "text/javascript; charset=utf-8"),
}
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; "
    "object-src 'none'; frame-ancestors 'none'"
)


class ExplorerServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        root: Path,
        port: int = 8787,
        *,
        share_password: str | None = None,
        share_origin: str | None = None,
    ):
        self.access_digest = None
        if share_password is not None:
            if not 24 <= len(share_password) <= 1024 or any(
                character in share_password for character in ("\r", "\n", "\x00")
            ):
                raise BrowserError("SHARE_PASSWORD_INVALID")
            authorization = b"Basic " + base64.b64encode(f"viewer:{share_password}".encode())
            self.access_digest = hashlib.sha256(authorization).digest()
        if share_origin is not None:
            try:
                parsed = urlsplit(share_origin)
                valid = (
                    share_password is not None
                    and re.fullmatch(r"https://[a-z0-9.-]+(?::[0-9]{1,5})?", share_origin)
                    and parsed.hostname is not None
                    and all(
                        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", label)
                        for label in parsed.hostname.split(".")
                    )
                    and (parsed.port is None or 1 <= parsed.port <= 65535)
                    and share_origin
                    == f"https://{parsed.hostname}"
                    + (f":{parsed.port}" if parsed.port not in (None, 443) else "")
                )
            except ValueError:
                valid = False
            if not valid:
                raise BrowserError("SHARE_ORIGIN_INVALID")
        self.share_origin = share_origin
        self.browser = DataBrowser(root)
        self.token = secrets.token_hex(32)
        self.slots = threading.BoundedSemaphore(4)
        if not all((UI_ROOT / name).is_file() for name, _ in ASSETS.values()):
            raise BrowserError("UI_MISSING")
        super().__init__(("127.0.0.1", port), ExplorerHandler)

    def handle_error(self, request, client_address):
        return None


class ExplorerHandler(BaseHTTPRequestHandler):
    server_version = "EntityMatchingLab"
    sys_version = ""

    def log_message(self, format, *arguments):
        return None

    def respond(self, status: int, payload: bytes, content_type: str):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        if status == 401:
            self.send_header(
                "WWW-Authenticate", 'Basic realm="EntityMatchingLab shared viewer", charset="UTF-8"'
            )
        self.end_headers()
        self.wfile.write(payload)

    def send_error(self, code, message=None, explain=None):
        self.respond(code, b'{"error":"REQUEST_REJECTED"}', "application/json")

    def guard(self, path: str):
        api = path.startswith("/api/")
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if self.headers.get("Host", "") not in hosts:
            raise BrowserError("HOST_FORBIDDEN", 403)
        origins = {f"http://{host}" for host in hosts}
        if self.server.share_origin is not None:
            origins.add(self.server.share_origin)
        origin = self.headers.get("Origin")
        if origin and origin not in origins:
            raise BrowserError("ORIGIN_FORBIDDEN", 403)
        site = self.headers.get("Sec-Fetch-Site")
        shared_navigation = (
            self.server.share_origin is not None
            and path in ("/", "/index.html", "/data.html", "/flow.html")
            and site in ("cross-site", "same-site")
            and self.headers.get("Sec-Fetch-Mode") == "navigate"
            and self.headers.get("Sec-Fetch-Dest") == "document"
            and self.headers.get("Sec-Fetch-User") == "?1"
        )
        if site not in (None, "none", "same-origin") and not shared_navigation:
            raise BrowserError("ORIGIN_FORBIDDEN", 403)
        if self.server.access_digest is not None and not hmac.compare_digest(
            hashlib.sha256(self.headers.get("Authorization", "").encode("utf-8")).digest(),
            self.server.access_digest,
        ):
            raise BrowserError("AUTH_REQUIRED", 401)
        if api and not hmac.compare_digest(
            self.headers.get("X-Explorer-Token", "").encode("utf-8"),
            self.server.token.encode("ascii"),
        ):
            raise BrowserError("TOKEN_REQUIRED", 403)

    def do_GET(self):
        acquired = False
        try:
            if len(self.path) > 8192:
                raise BrowserError("REQUEST_TOO_LARGE", 413)
            target = urlsplit(self.path)
            self.guard(target.path)
            if target.path in ASSETS:
                name, content_type = ASSETS[target.path]
                payload = (UI_ROOT / name).read_bytes()
                if name in ("data.html", "flow.html"):
                    payload = payload.replace(
                        b"__EXPLORER_TOKEN__", self.server.token.encode("ascii")
                    )
                    payload = payload.replace(
                        b"__EXPLORER_ACCESS_MODE__",
                        b"password" if self.server.access_digest is not None else b"local",
                    )
                self.respond(200, payload, content_type)
                return
            if not target.path.startswith("/api/"):
                raise BrowserError("NOT_FOUND", 404)
            acquired = self.server.slots.acquire(blocking=False)
            if not acquired:
                raise BrowserError("SERVER_BUSY", 429)
            values = parse_qs(target.query, keep_blank_values=True, max_num_fields=12)
            if any(len(value) != 1 for value in values.values()):
                raise BrowserError("QUERY_INVALID")
            parameters = {key: value[0] for key, value in values.items()}
            payload = encode_response(self.api(target.path, parameters))
            self.respond(200, payload, "application/json; charset=utf-8")
        except BrowserError as error:
            self.respond(error.status, encode_response({"error": error.code}), "application/json")
        except (OSError, ValueError, RuntimeError, RecursionError):
            self.respond(400, b'{"error":"READ_FAILED"}', "application/json")
        except (AttributeError, KeyError, TypeError, OverflowError):
            self.respond(500, b'{"error":"INTERNAL_ERROR"}', "application/json")
        finally:
            if acquired:
                self.server.slots.release()

    def api(self, route: str, parameters: dict):
        allowed = {
            "path",
            "offset",
            "cursor",
            "limit",
            "reveal",
            "table",
            "column",
            "value",
            "revision",
        }
        if set(parameters) - allowed or parameters.get("reveal", "0") not in ("0", "1"):
            raise BrowserError("QUERY_INVALID")
        relative = parameters.get("path", "")
        offset = page_integer(parameters.get("offset", ""), 2**31 - 1)
        cursor = page_integer(parameters.get("cursor", ""), 2**53 - 1)
        limit = page_integer(parameters.get("limit", ""), MAX_PAGE_ROWS, 25)
        if not limit:
            raise BrowserError("INVALID_PAGE")
        reveal = parameters.get("reveal") == "1"
        browser = self.server.browser
        if route == "/api/status":
            return browser.status()
        if route == "/api/list":
            return browser.listing(relative, offset)
        if route == "/api/overview":
            return browser.overview(relative)
        if route == "/api/pairs":
            return joined_pairs(
                browser, relative, cursor, limit, reveal, parameters.get("revision", "")
            )
        if route == "/api/json":
            return browser.json_page(
                relative, offset, limit, reveal, parameters.get("revision", "")
            )
        if route in ("/api/jsonl", "/api/text"):
            return browser.lines_page(
                relative, cursor, limit, reveal, parameters.get("revision", ""), route[5:]
            )
        if route == "/api/sqlite":
            return browser.sqlite_page(
                relative,
                parameters.get("table", ""),
                offset,
                limit,
                reveal,
                parameters.get("column", ""),
                parameters.get("value", ""),
                parameters.get("revision", ""),
            )
        raise BrowserError("NOT_FOUND", 404)


def serve_data(root: Path, port: int):
    with ExplorerServer(
        root,
        port,
        share_password=os.environ.get("EMLAB_SHARE_PASSWORD"),
        share_origin=os.environ.get("EMLAB_SHARE_ORIGIN"),
    ) as server:
        print(f"Data Explorer: http://127.0.0.1:{server.server_address[1]} · read-only")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
