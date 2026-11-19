import hmac
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from entity_matching.data_browser import BrowserError, encode_response, page_integer
from entity_matching.representatives.dashboard import dashboard_runs, representative_rows

UI_ROOT = Path(__file__).resolve().parents[3] / "ui"
ASSETS = {"/": ("representatives.html", "text/html; charset=utf-8"),
          "/representatives.html": ("representatives.html", "text/html; charset=utf-8"),
          "/representatives.css": ("representatives.css", "text/css; charset=utf-8"),
          "/representatives.js": ("representatives.js", "text/javascript; charset=utf-8")}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
       "img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class RepresentativeServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, runs_dir: Path, port: int = 8788):
        self.runs_dir = runs_dir.resolve(strict=True)
        if not self.runs_dir.is_dir():
            raise BrowserError("RUNS_DIR_INVALID")
        self.token = secrets.token_hex(32)
        if not all((UI_ROOT / name).is_file() for name, _ in ASSETS.values()):
            raise BrowserError("UI_MISSING")
        super().__init__(("127.0.0.1", port), RepresentativeHandler)

    def handle_error(self, request, client_address):
        return None


class RepresentativeHandler(BaseHTTPRequestHandler):
    server_version = "EntityMatchingLab"
    sys_version = ""

    def log_message(self, format, *arguments):
        return None

    def respond(self, status, payload, content_type="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        try:
            if len(self.path) > 512:
                raise BrowserError("REQUEST_REJECTED", 413)
            target = urlsplit(self.path)
            port = self.server.server_address[1]
            if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                raise BrowserError("REQUEST_REJECTED", 403)
            if self.headers.get("Origin") not in (None, f"http://127.0.0.1:{port}",
                                                  f"http://localhost:{port}"):
                raise BrowserError("REQUEST_REJECTED", 403)
            if self.headers.get("Sec-Fetch-Site") not in (None, "none", "same-origin"):
                raise BrowserError("REQUEST_REJECTED", 403)
            if target.path in ASSETS and not target.query:
                name, content_type = ASSETS[target.path]
                payload = (UI_ROOT / name).read_bytes()
                if name == "representatives.html":
                    payload = payload.replace(b"__EXPLORER_TOKEN__", self.server.token.encode())
                self.respond(200, payload, content_type)
                return
            if target.path not in ("/api/representatives", "/api/representatives/rows"):
                raise BrowserError("NOT_FOUND", 404)
            if not hmac.compare_digest(self.headers.get("X-Explorer-Token", ""),
                                       self.server.token):
                raise BrowserError("REQUEST_REJECTED", 403)
            values = parse_qs(target.query, keep_blank_values=True, max_num_fields=6)
            allowed = {"run"} if target.path == "/api/representatives" else (
                {"run", "cluster", "offset", "limit", "q", "reveal"})
            if set(values) - allowed or any(len(value) != 1 for value in values.values()):
                raise BrowserError("REQUEST_REJECTED")
            params = {key: value[0] for key, value in values.items()}
            if target.path == "/api/representatives":
                result = dashboard_runs(self.server.runs_dir, params.get("run", ""))
            else:
                cluster = params.get("cluster", "")
                if params.get("reveal", "0") not in ("0", "1"):
                    raise BrowserError("REQUEST_REJECTED")
                result = representative_rows(
                    self.server.runs_dir, params.get("run", ""),
                    cluster=page_integer(cluster, 1023) if cluster else None,
                    offset=page_integer(params.get("offset", ""), 100_000),
                    limit=page_integer(params.get("limit", ""), 50, 25),
                    query=params.get("q", ""), reveal=params.get("reveal") == "1")
            payload = encode_response(result)
            self.respond(200, payload)
        except BrowserError as error:
            self.respond(error.status, b'{"error":"REQUEST_REJECTED"}')
        except (OSError, ValueError, TypeError, KeyError):
            self.respond(400, b'{"error":"READ_FAILED"}')


def serve_representatives(runs_dir: Path, port: int) -> None:
    with RepresentativeServer(runs_dir, port) as server:
        print(f"Representative dashboard: http://127.0.0.1:{server.server_address[1]}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
