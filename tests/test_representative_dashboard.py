import json
import sqlite3

import pytest

from entity_matching.data_browser import BrowserError
from entity_matching.representatives.dashboard import dashboard_data, representative_rows


def test_dashboard_returns_only_aggregate_fields(tmp_path):
    directory = tmp_path / "representatives" / "runs" / "fabricated-run"
    directory.mkdir(parents=True)
    (directory / "manifest.json").write_text(json.dumps({
        "status": "complete", "schema_version": "representative_run.v2",
        "run_id": "fabricated-run", "secret": "source-name"}), encoding="utf-8")
    (directory / "metrics.json").write_text(json.dumps({
        "schema_version": "representative_metrics.v2", "run_id": "fabricated-run",
        "summary": {**dict.fromkeys(("input_rows", "unique_inputs", "duplicate_rows",
            "rejected_rows", "clusters_nonempty", "clusters_unrepresented",
            "scopes_with_representatives", "representatives", "budget_requested"), 1),
            "raw_name": "source-name"},
        "coverage": {"sample_size": 2, "distance_to_nearest_global": {"50": 0.1},
                     "signal_coverage": {"tokens": 0.5}},
        "stages_seconds": {"embedding": 3}, "total_seconds_before_export": 4,
        "embedding": {"cache_hits": 0, "cache_misses": 1, "model_batches": 1},
        "resources": {"peak_ram_bytes": 10, "peak_run_disk_bytes": 20,
                      "minimum_free_disk_bytes": 30},
        "config": {"max_records": 2, "budget": 1, "cluster_count": 1,
                   "retrieval_queries": 0}, "raw_name": "source-name"}), encoding="utf-8")
    (directory / "clusters.jsonl").write_text(json.dumps({
        "cluster": 0, "size": 2, "dispersion": 0.1, "requested": 1,
        "selected": 1, "raw_name": "source-name"}) + "\n", encoding="utf-8")
    with sqlite3.connect(directory / "lineage.sqlite3") as db:
        db.executescript("""CREATE TABLE inputs (input_key TEXT PRIMARY KEY,entity_id TEXT,
            scope_id TEXT,raw_name TEXT,normalized_name TEXT,trusted_unit_name TEXT,
            duplicate_count INTEGER);
            CREATE TABLE selected (input_key TEXT,cluster INTEGER,rank INTEGER,reason TEXT);
            CREATE TABLE assignments (input_key TEXT,distance REAL);""")
        db.execute("INSERT INTO inputs VALUES (?,?,?,?,?,?,?)",
                   ("key", "source-id", "scope-id", "Fabricated Item",
                    "fabricated item", "mm", 2))
        db.execute("INSERT INTO selected VALUES (?,?,?,?)", ("key", 0, 1, "diversity"))
        db.execute("INSERT INTO assignments VALUES (?,?)", ("key", 0.12))
    assert dashboard_data(tmp_path)["runs"] == ["fabricated-run"]
    result = dashboard_data(tmp_path, "fabricated-run")
    assert result["summary"]["representatives"] == 1
    assert result["clusters"][0]["size"] == 2
    assert "source-name" not in json.dumps(result)
    masked = representative_rows(directory.parent, "fabricated-run")
    assert masked["total"] == 1 and "raw_name" not in masked["rows"][0]
    revealed = representative_rows(directory.parent, "fabricated-run", reveal=True,
                                   cluster=0, query="FABRICATED")
    assert revealed["rows"][0]["raw_name"] == "Fabricated Item"
    assert representative_rows(directory.parent, "fabricated-run", cluster=1)["total"] == 0
    with pytest.raises(BrowserError):
        representative_rows(directory.parent, "fabricated-run", query="fabricated")
    import threading
    from urllib.request import Request, urlopen

    from entity_matching.representatives.dashboard_server import RepresentativeServer

    with RepresentativeServer(directory.parent, port=0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_address[1]
        try:
            endpoint = f"http://127.0.0.1:{port}/api/representatives/rows?run=fabricated-run"
            with urlopen(Request(endpoint, headers={"X-Explorer-Token": server.token})) as response:
                assert "raw_name" not in json.load(response)["rows"][0]
            with urlopen(Request(endpoint + "&reveal=1",
                                 headers={"X-Explorer-Token": server.token})) as response:
                assert json.load(response)["rows"][0]["raw_name"] == "Fabricated Item"
        finally:
            server.shutdown()
            thread.join()
    with pytest.raises(BrowserError):
        dashboard_data(tmp_path, "../other")
    (directory / "metrics.json").unlink()
    with pytest.raises(BrowserError):
        dashboard_data(tmp_path, "fabricated-run")


def test_dashboard_served_with_token(tmp_path):
    import threading
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen

    from entity_matching.representatives.dashboard_server import RepresentativeServer

    runs = tmp_path / "representatives" / "runs"
    runs.mkdir(parents=True)
    with RepresentativeServer(runs, port=0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_address[1]
        try:
            with urlopen(f"http://127.0.0.1:{port}/") as response:
                html = response.read().decode("utf-8")
                assert server.token in html
                assert "Bản đồ đại diện" in html
            request = Request(f"http://127.0.0.1:{port}/api/representatives",
                              headers={"X-Explorer-Token": server.token})
            with urlopen(request) as response:
                assert json.load(response)["runs"] == []
            with pytest.raises(HTTPError) as error:
                urlopen(f"http://127.0.0.1:{port}/api/representatives")
            assert error.value.code == 403
            with pytest.raises(HTTPError) as error:
                urlopen(f"http://127.0.0.1:{port}/data.html")
            assert error.value.code == 404
        finally:
            server.shutdown()
            thread.join()
