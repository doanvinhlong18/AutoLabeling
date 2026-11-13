import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from entity_matching.semantic import cluster_preflight as preflight


def experiment_config(**values):
    return preflight.ClusterExperimentConfig.model_validate(
        {
            "matching_scope": "cross_company",
            "max_queries": 10,
            "top_k": 5,
            "target_unique_pairs": 4,
            "cluster_count": 2,
            "adjacent_probes": 2,
        }
        | values
    )


def test_config_requires_explicit_scope_and_feasible_budget():
    with pytest.raises(ValidationError):
        preflight.ClusterExperimentConfig.model_validate({"max_queries": 10, "top_k": 5})
    with pytest.raises(ValidationError):
        experiment_config(target_unique_pairs=51)


@pytest.mark.parametrize(
    ("scopes", "error"),
    [(["a", "b", "c"], None), (["a", "", "b"], "scope"), (["a", "a", "a"], "multiple")],
)
def test_read_only_scope_checks(tmp_path: Path, monkeypatch, scopes, error):
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    database = snapshot / "catalog.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE records (scope_id TEXT)")
        connection.executemany("INSERT INTO records VALUES (?)", [(scope,) for scope in scopes])
    lock = SimpleNamespace(manifest_sha256="safe")
    monkeypatch.setattr(preflight, "read_snapshot", lambda _: lock)
    monkeypatch.setattr(
        preflight,
        "verify_hybrid_index",
        lambda _: (
            {"summary": {"records": len(scopes)}},
            SimpleNamespace(source_snapshot=lock, config_sha256="config"),
            SimpleNamespace(
                lexical=SimpleNamespace(matching_scope="cross_company"),
                model=SimpleNamespace(dimension=384),
                metric="cos",
            ),
        ),
    )
    policy = SimpleNamespace(task_type="identity_matching", policy_version="test.v1")
    if error:
        with pytest.raises(preflight.ClusterPreflightError, match=error):
            preflight.preflight_cluster_experiment(snapshot, tmp_path, policy, experiment_config())
    else:
        report = preflight.preflight_cluster_experiment(
            snapshot, tmp_path, policy, experiment_config()
        )
        assert report["status"] == "ready"
        assert report["records"] == 3
        assert "scope_id" not in report
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 3


def test_snapshot_index_mismatch_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(preflight, "read_snapshot", lambda _: object())
    monkeypatch.setattr(
        preflight,
        "verify_hybrid_index",
        lambda _: ({}, SimpleNamespace(source_snapshot=object()), None),
    )
    with pytest.raises(preflight.ClusterPreflightError, match="bindings"):
        preflight.preflight_cluster_experiment(
            tmp_path,
            tmp_path,
            SimpleNamespace(task_type="identity_matching"),
            experiment_config(),
        )


def test_core_cli_import_does_not_require_semantic_extras():
    import subprocess
    import sys

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.modules['numpy'] = None; import entity_matching.cli",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
