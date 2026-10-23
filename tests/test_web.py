import base64
import hashlib
import http.client
import json
import sqlite3
import threading
from contextlib import contextmanager
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from pair_fixtures import make_pair_snapshot

from entity_matching.data_browser import BrowserError
from entity_matching.web import ExplorerServer


@pytest.fixture
def shared_server(tmp_path):
    root = tmp_path / "shared"
    root.mkdir()
    (root / "records.json").write_text('[{"name":"fabricated-private-value"}]', encoding="utf-8")
    with ExplorerServer(root, 0, share_password="fabricated-test-password-32chars") as instance:
        thread = threading.Thread(target=instance.serve_forever, daemon=True)
        thread.start()
        yield instance
        instance.shutdown()
        thread.join(timeout=5)


def shared_headers(password="fabricated-test-password-32chars"):
    encoded = base64.b64encode(f"viewer:{password}".encode()).decode("ascii")
    return {"Authorization": f"Basic {encoded}"}


@pytest.fixture
def public_server(tmp_path):
    root = tmp_path / "shared"
    root.mkdir()
    (root / "records.json").write_text('[{"name":"fabricated-private-value"}]', encoding="utf-8")
    with ExplorerServer(
        root,
        0,
        share_password="fabricated-test-password-32chars",
        share_origin="https://review.example.invalid",
    ) as instance:
        thread = threading.Thread(target=instance.serve_forever, daemon=True)
        thread.start()
        yield instance
        instance.shutdown()
        thread.join(timeout=5)


def navigation_headers(site="cross-site"):
    return {
        "Sec-Fetch-Site": site,
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-User": "?1",
    }


@pytest.mark.parametrize("path", ["/", "/index.html", "/data.html"])
@pytest.mark.parametrize("site", ["cross-site", "same-site"])
def test_clicked_shared_link_requires_password_then_opens_html(public_server, path, site):
    headers = navigation_headers(site)
    status, response_headers, payload = request(public_server, path, headers=headers)
    assert status == 401
    assert response_headers["WWW-Authenticate"].startswith("Basic ")
    assert public_server.token.encode() not in payload
    assert request(public_server, path, headers=headers | shared_headers("wrong"))[0] == 401
    status, _, payload = request(public_server, path, headers=headers | shared_headers())
    assert status == 200
    assert public_server.token.encode() in payload


def test_only_configured_public_origin_can_read_authenticated_api(public_server):
    headers = shared_headers() | {
        "Origin": "https://review.example.invalid",
        "Sec-Fetch-Site": "same-origin",
    }
    assert request(public_server, "/", headers=headers)[0] == 200
    assert request(public_server, "/api/status", headers=headers, authenticated=False)[0] == 403
    status, response_headers, payload = request(public_server, "/api/status", headers=headers)
    assert status == 200
    assert "Access-Control-Allow-Origin" not in response_headers
    assert b"fabricated-private-value" not in payload
    status, _, payload = request(
        public_server, "/api/json", {"path": "records.json"}, headers=headers
    )
    assert status == 200
    assert b"fabricated-private-value" not in payload
    assert (
        request(
            public_server,
            "/api/status",
            headers={"Origin": "https://review.example.invalid", "Sec-Fetch-Site": "same-origin"},
        )[0]
        == 401
    )


@pytest.mark.parametrize(
    "path",
    [
        "/api/status",
        "/api/json?path=records.json&reveal=1",
        "/data-app.js",
        "/styles.css",
        "/flow.js",
        "/flow-app.js",
        "/flow.css",
    ],
)
def test_cross_site_navigation_exception_never_applies_to_api_or_assets(public_server, path):
    status, _, payload = request(
        public_server, path, headers=navigation_headers() | shared_headers()
    )
    assert status == 403
    assert json.loads(payload) == {"error": "ORIGIN_FORBIDDEN"}
    assert public_server.token.encode() not in payload
    assert b"fabricated-private-value" not in payload


@pytest.mark.parametrize(
    "overrides",
    [
        {"Sec-Fetch-Mode": "cors"},
        {"Sec-Fetch-Mode": ""},
        {"Sec-Fetch-Dest": "iframe"},
        {"Sec-Fetch-Dest": "empty"},
        {"Sec-Fetch-User": ""},
        {"Sec-Fetch-User": "?0"},
        {"Sec-Fetch-Site": "unknown"},
    ],
)
def test_shared_link_exception_requires_user_top_level_navigation(public_server, overrides):
    headers = navigation_headers() | shared_headers() | overrides
    assert request(public_server, "/", headers=headers)[0] == 403


@pytest.mark.parametrize(
    "origin",
    [
        "https://unapproved.example.invalid",
        "null",
        "https://review.example.invalid.attacker.invalid",
        "http://review.example.invalid",
        "https://review.example.invalid/",
        "https://review.example.invalid:444",
    ],
)
def test_unapproved_origin_and_forwarded_headers_cannot_bypass_guard(public_server, origin):
    headers = (
        navigation_headers()
        | shared_headers()
        | {
            "Origin": origin,
            "X-Forwarded-Host": "review.example.invalid",
            "X-Forwarded-Proto": "https",
            "Forwarded": "proto=https;host=review.example.invalid",
        }
    )
    assert request(public_server, "/", headers=headers)[0] == 403
    assert request(public_server, "/api/status", headers=headers)[0] == 403
    assert (
        request(public_server, "/", headers=shared_headers() | {"Host": "review.example.invalid"})[
            0
        ]
        == 403
    )


def test_local_only_and_unconfigured_shared_modes_keep_strict_navigation(server, shared_server):
    headers = navigation_headers() | shared_headers()
    assert request(server, "/", headers=headers)[0] == 403
    assert request(shared_server, "/", headers=headers)[0] == 403


@pytest.mark.parametrize(
    "origin",
    [
        "",
        "null",
        "http://review.example.invalid",
        "https://review.example.invalid/",
        "https://review.example.invalid/path",
        "https://review.example.invalid?token=fabricated-secret",
        "https://review.example.invalid#fragment",
        "https://user:password@review.example.invalid",
        "https://review.example.invalid\n",
        "https://review.example.invalid\x00",
        "https://review.example.invalid:0",
        "https://review.example.invalid:65536",
        "https://review.example.invalid:443",
        "https://REVIEW.example.invalid",
        "https://review..example.invalid",
        "https://review.example.invalid.",
        "https://[invalid",
    ],
)
def test_invalid_public_origin_is_rejected_without_echo(tmp_path, origin):
    with pytest.raises(BrowserError, match="^SHARE_ORIGIN_INVALID$"):
        ExplorerServer(
            tmp_path,
            0,
            share_password="fabricated-test-password-32chars",
            share_origin=origin,
        )


def test_public_origin_requires_password(tmp_path):
    with pytest.raises(BrowserError, match="^SHARE_ORIGIN_INVALID$"):
        ExplorerServer(tmp_path, 0, share_origin="https://review.example.invalid")


def test_serve_data_reads_explicit_share_origin_from_environment(monkeypatch, tmp_path, capsys):
    from entity_matching import web

    observed = {}

    @contextmanager
    def fake_server(root, port, **options):
        observed.update(options)
        yield SimpleNamespace(server_address=("127.0.0.1", port), serve_forever=lambda: None)

    monkeypatch.setenv("EMLAB_SHARE_PASSWORD", "fabricated-test-password-32chars")
    monkeypatch.setenv("EMLAB_SHARE_ORIGIN", "https://review.example.invalid")
    monkeypatch.setattr(web, "ExplorerServer", fake_server)
    web.serve_data(tmp_path, 8789)
    assert observed == {
        "share_password": "fabricated-test-password-32chars",
        "share_origin": "https://review.example.invalid",
    }
    output = capsys.readouterr()
    assert "fabricated-test-password" not in output.out + output.err
    assert "review.example.invalid" not in output.out + output.err


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/data-guide.js",
        "/flow.html",
        "/flow.js",
        "/flow-app.js",
        "/flow.css",
        "/api/status",
        "/api/list",
        "/api/json?path=records.json&reveal=1",
    ],
)
def test_sharing_requires_password_before_html_assets_and_data(shared_server, path):
    status, headers, payload = request(shared_server, path)
    assert status == 401
    assert headers["WWW-Authenticate"].startswith("Basic ")
    assert headers["Cache-Control"] == "no-store"
    assert json.loads(payload) == {"error": "AUTH_REQUIRED"}
    assert shared_server.token.encode() not in payload
    assert b"fabricated-private-value" not in payload


def test_shared_access_keeps_api_token_and_masking_guards(shared_server):
    headers = shared_headers()
    status, _, payload = request(shared_server, "/", headers=headers, authenticated=False)
    assert status == 200
    assert b'content="password"' in payload
    assert b"__EXPLORER_ACCESS_MODE__" not in payload
    assert shared_server.token.encode() in payload
    assert request(shared_server, "/api/status", headers=headers, authenticated=False)[0] == 403
    assert request(shared_server, "/api/status", headers=headers)[0] == 200
    status, _, payload = request(
        shared_server, "/api/json", {"path": "records.json"}, headers=headers
    )
    assert status == 200
    assert b"fabricated-private-value" not in payload
    status, _, payload = request(
        shared_server, "/api/json", {"path": "records.json", "reveal": 1}, headers=headers
    )
    assert status == 200
    assert b"fabricated-private-value" in payload


def test_shared_auth_cannot_be_replaced_by_query_params_or_forwarded_headers(shared_server):
    assert request(shared_server, "/", headers=shared_headers("wrong"))[0] == 401
    assert request(shared_server, "/", headers={"Authorization": "Basic malformed"})[0] == 401
    assert request(shared_server, "/", {"password": "fabricated-test-password-32chars"})[0] == 401
    assert request(shared_server, "/", headers={"X-Forwarded-User": "viewer"})[0] == 401
    headers = shared_headers()
    headers["Origin"] = "https://example.invalid"
    assert request(shared_server, "/api/status", headers=headers)[0] == 403
    headers = shared_headers()
    headers["Host"] = "example.invalid"
    assert request(shared_server, "/", headers=headers)[0] == 403


@pytest.mark.parametrize("password", ["", "short", "a" * 1025, "a" * 24 + "\n"])
def test_unsafe_shared_password_is_rejected_without_secret_echo(tmp_path, password):
    with pytest.raises(BrowserError, match="^SHARE_PASSWORD_INVALID$"):
        ExplorerServer(tmp_path, 0, share_password=password)


def test_auth_errors_do_not_log_credentials_or_data(shared_server, capsys):
    request(
        shared_server,
        "/api/json",
        {"path": "records.json", "reveal": 1},
        headers=shared_headers("fabricated-secret-failed"),
    )
    output = capsys.readouterr()
    assert not output.out and not output.err


def test_static_data_guidance_and_warning_do_not_require_revealing_rows(server):
    status, _, payload = request(server, "/", authenticated=False)
    html = payload.decode("utf-8")
    assert status == 200
    assert 'id="baseline-warning"' in html
    assert "BASELINE BM25 · PAIRS CHƯA NHÃN" in html
    assert 'data-nav="guide"' in html
    assert 'id="file-guide"' in html
    assert "data-guide.js" in html
    status, headers, payload = request(server, "/data-guide.js", authenticated=False)
    assert status == 200
    assert headers["Content-Type"] == "text/javascript; charset=utf-8"
    assert "INPUT CHÍNH" in payload.decode("utf-8")
    assert b"fabricated-private-value" not in payload
    assert server.token.encode() not in payload


def test_pair_api_joins_real_records_with_masking_and_origin_guards(server):
    root = make_pair_snapshot(server.browser.root / "pairs")
    before = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in root.iterdir()}
    assert request(server, "/api/pairs", {"path": "pairs"}, authenticated=False)[0] == 403
    assert (
        request(
            server, "/api/pairs", {"path": "pairs"}, headers={"Origin": "https://example.invalid"}
        )[0]
        == 403
    )
    status, _, payload = request(server, "/api/pairs", {"path": "pairs"})
    assert status == 200
    assert b"fabricated" not in payload
    status, _, payload = request(
        server, "/api/pairs", {"path": "pairs", "reveal": "1", "limit": "1"}
    )
    first = json.loads(payload)
    assert status == 200
    assert first["rows"][0]["left"]["name"] == "fabricated-private-name"
    assert first["rows"][0]["right"]["trusted_unit_name"] is None
    status, _, payload = request(
        server,
        "/api/pairs",
        {
            "path": "pairs",
            "reveal": "1",
            "cursor": first["next_cursor"],
            "revision": first["revision"],
        },
    )
    assert status == 200
    assert json.loads(payload)["rows"][0]["pair"]["pair_id"] != first["rows"][0]["pair"]["pair_id"]
    assert request(server, "/pair-view.js", authenticated=False)[0] == 200
    assert {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in root.iterdir()
    } == before


@pytest.fixture
def server(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    (root / "records.json").write_text('[{"name":"fabricated-private-value"}]', encoding="utf-8")
    (root / "records.jsonl").write_text(
        "\n".join(
            json.dumps({"id": index, "scope_id": "fabricated-private-value"}) for index in range(30)
        ),
        encoding="utf-8",
    )
    database = sqlite3.connect(root / "catalog.sqlite3")
    database.execute("CREATE TABLE records (id INTEGER PRIMARY KEY, scope_id TEXT)")
    database.executemany(
        "INSERT INTO records VALUES (?, ?)",
        [(index, "fabricated-private-value") for index in range(30)],
    )
    database.commit()
    database.close()
    with ExplorerServer(root, 0) as instance:
        thread = threading.Thread(target=instance.serve_forever, daemon=True)
        thread.start()
        yield instance
        instance.shutdown()
        thread.join(timeout=5)


def request(server, path, parameters=None, headers=None, method="GET", authenticated=True):
    connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
    request_headers = {"X-Explorer-Token": server.token} if authenticated else {}
    request_headers.update(headers or {})
    query = "?" + urlencode(parameters) if parameters else ""
    connection.request(method, path + query, headers=request_headers)
    response = connection.getresponse()
    payload = response.read()
    result = response.status, dict(response.headers), payload
    connection.close()
    return result


def test_html_bootstrap_is_real_local_api_not_demo(server):
    status, headers, payload = request(server, "/", authenticated=False)
    assert status == 200
    assert server.token.encode() in payload
    assert b"__EXPLORER_TOKEN__" not in payload
    assert b"data-app.js" in payload
    assert b"demo.js" not in payload
    assert headers["Cache-Control"] == "no-store"
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert server.server_address[0] == "127.0.0.1"


@pytest.mark.parametrize("path", ["/flow.html", "/flow.js", "/flow-app.js", "/flow.css"])
def test_flow_page_assets_are_read_only_same_origin(server, path):
    status, headers, payload = request(server, path, authenticated=False)
    assert status == 200
    assert headers["Cache-Control"] == "no-store"
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert b"fabricated-private-value" not in payload
    assert server.token.encode() not in payload
    assert request(server, path, headers={"Origin": "https://unapproved.example.invalid"})[0] == 403
    if path.endswith(".html"):
        assert b'content="local"' in payload
        assert b"__EXPLORER_ACCESS_MODE__" not in payload
        assert b"flow-app.js" in payload
        assert b"data-app.js" not in payload
        assert b"demo.js" not in payload
        assert b'id="candidate-to-gold"' in payload
        assert b'id="cascade-flow-content"' in payload
        assert "CHƯA TRIỂN KHAI LABELING / GOLD RUNTIME".encode() in payload
        assert b"candidate_pair.v1" in payload
        assert b"pair_bundle.v1" in payload


@pytest.mark.parametrize("site", ["cross-site", "same-site"])
def test_clicked_public_flow_page_keeps_password_and_navigation_guards(public_server, site):
    headers = navigation_headers(site)
    assert request(public_server, "/flow.html", headers=headers)[0] == 401
    status, _, payload = request(public_server, "/flow.html", headers=headers | shared_headers())
    assert status == 200
    assert b'content="password"' in payload
    assert b"__EXPLORER_ACCESS_MODE__" not in payload
    assert public_server.token.encode() not in payload
    for overrides in ({"Sec-Fetch-Dest": "iframe"}, {"Sec-Fetch-User": "?0"}):
        assert (
            request(public_server, "/flow.html", headers=headers | shared_headers() | overrides)[0]
            == 403
        )


def test_api_requires_token_and_rejects_cross_site_and_dns_rebinding(server):
    assert request(server, "/api/list", authenticated=False)[0] == 403
    assert request(server, "/api/list", headers={"X-Explorer-Token": "wrong"})[0] == 403
    assert request(server, "/api/list", headers={"Origin": "https://example.invalid"})[0] == 403
    assert request(server, "/api/list", headers={"Host": "example.invalid"})[0] == 403
    assert request(server, "/api/list", headers={"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert request(server, "/", headers={"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert request(server, "/api/status")[0] == 200


def test_real_inventory_and_json_values_require_explicit_reveal(server):
    status, _, payload = request(server, "/api/list")
    assert status == 200
    assert len(json.loads(payload)["entries"]) == 3
    status, _, payload = request(server, "/api/json", {"path": "records.json"})
    assert status == 200
    assert b"fabricated-private-value" not in payload
    status, _, payload = request(server, "/api/json", {"path": "records.json", "reveal": "1"})
    assert status == 200
    assert b"fabricated-private-value" in payload


def test_jsonl_and_sqlite_http_pagination_returns_real_data(server):
    status, _, payload = request(
        server, "/api/jsonl", {"path": "records.jsonl", "limit": 10, "reveal": 1}
    )
    page = json.loads(payload)
    assert status == 200
    assert page["rows"][-1]["id"] == 9
    status, _, payload = request(
        server,
        "/api/jsonl",
        {
            "path": "records.jsonl",
            "cursor": page["next_cursor"],
            "revision": page["revision"],
            "limit": 10,
            "reveal": 1,
        },
    )
    assert status == 200
    assert json.loads(payload)["rows"][0]["id"] == 10
    status, _, payload = request(
        server,
        "/api/sqlite",
        {"path": "catalog.sqlite3", "table": "records", "offset": 10, "limit": 10, "reveal": 1},
    )
    assert status == 200
    assert json.loads(payload)["rows"][0] == [10, "fabricated-private-value"]


@pytest.mark.parametrize(
    "parameters",
    [
        {"path": "../outside.json"},
        {"path": "C:/outside.json"},
        {"path": "records.json", "limit": 101},
        {"path": "records.json", "limit": 0},
        {"path": "records.json", "offset": 2**31},
        {"path": "records.json", "reveal": "maybe"},
        {"path": "records.json", "sql": "DROP TABLE records"},
    ],
)
def test_unsafe_requests_are_rejected_without_values(server, parameters):
    status, _, payload = request(server, "/api/json", parameters)
    assert status in (400, 403)
    assert set(json.loads(payload)) == {"error"}
    assert b"outside" not in payload


def test_no_raw_download_or_write_endpoint_and_no_private_request_logs(server, capsys):
    before = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in server.browser.root.iterdir()
    }
    assert request(server, "/data/records.json")[0] == 404
    assert request(server, "/api/json", {"path": "fabricated-private-path.json"})[0] == 404
    assert (
        request(
            server, "/api/sqlite", {"path": "catalog.sqlite3", "table": "fabricated-private-table"}
        )[0]
        == 400
    )
    assert request(server, "/api/sqlite", method="POST")[0] == 501
    assert request(server, "/api/sqlite", {"path": "catalog.sqlite3", "table": "records"})[0] == 200
    after = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in server.browser.root.iterdir()
    }
    assert after == before
    output = capsys.readouterr()
    assert "fabricated-private" not in output.out + output.err
