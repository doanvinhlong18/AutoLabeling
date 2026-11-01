import json
import shutil

import pytest
from test_labeling_compact import CompactFixture
from typer.testing import CliRunner

from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.labeling_pipeline import LabelingPipelineError, run_labeling_setup
from entity_matching.annotation.legacy.labeling_demo import fabricated_labeling_batch
from entity_matching.annotation.legacy.labeling_optimized_setup import (
    JOBS,
    pin,
    prepare_optimized_comparison,
    resolve_optimized_job,
)
from entity_matching.cli import app


def frozen_fixture(tmp_path):
    source = tmp_path / "selection"
    source.mkdir()
    batch = fabricated_labeling_batch(40)
    (source / "batch.json").write_text(batch.model_dump_json(), encoding="utf-8")
    meta = {
        "schema_version": "historical_comparison_selection.v1",
        "count": 40,
        "ordered_item_sha256": [contract_sha256(i) for i in batch.items],
        "selected_batch_sha256": contract_sha256(batch),
        "artifacts": {
            "batch.json": {
                "sha256": pin(source / "batch.json"),
                "bytes": (source / "batch.json").stat().st_size,
            }
        },
    }
    (source / "selection-manifest.json").write_text(json.dumps(meta), encoding="utf-8")
    return source, pin(source / "selection-manifest.json")


def prepared_fixture(tmp_path):
    source, source_pin = frozen_fixture(tmp_path)
    root, index = tmp_path / "comparison", tmp_path / "index.json"
    report = prepare_optimized_comparison(
        root, index, selection=source, selection_pin=source_pin, fixture=True
    )
    return source, source_pin, root, index, report


def test_prepare_six_jobs_without_network_keys_or_runtime_database(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "entity_matching.annotation.model_provider.HHTechProvider.role_credential_available",
        lambda *a: pytest.fail("No env access"),
    )
    monkeypatch.setattr(
        "entity_matching.annotation.model_provider._http_json",
        lambda *a, **kw: pytest.fail("No network"),
    )
    source, source_pin, root, index, report = prepared_fixture(tmp_path)
    assert (
        report["api_calls"] == 0
        and report["jobs"] == 6
        and pin(source / "selection-manifest.json") == source_pin
    )
    ids = []
    configs = []
    for job in JOBS:
        directory, _setup_pin, config, count = resolve_optimized_job(index, job)
        assert count == (2 if job.endswith("-smoke") else 40)
        assert config.max_calls == (6 if count == 2 else 120)
        assert not (directory / "run").exists()
        ids.append(config.execution_id)
        if count == 40:
            configs.append(
                config.model_dump(exclude={"execution_id", "annotator_model", "agent_model"})
            )
    assert len(set(ids)) == 6 and all(c == configs[0] for c in configs)
    assert (root / "sonnet-opus-r1/manifest.json").read_bytes() != (
        root / "sonnet-opus-r2/manifest.json"
    ).read_bytes()


def test_repeat_rejects_copied_first_run_checkpoint(tmp_path):
    _, _, _root, index, _ = prepared_fixture(tmp_path)
    first, pin1, _, _ = resolve_optimized_job(index, "sonnet-opus-r1")
    second, pin2, _, _ = resolve_optimized_job(index, "sonnet-opus-r2")
    provider = CompactFixture()
    run_labeling_setup(first, expected_manifest_sha256=pin1, provider=provider, max_new_pairs=1)
    (second / "run").mkdir()
    shutil.copy2(first / "run/ledger.sqlite3", second / "run/ledger.sqlite3")
    with pytest.raises(LabelingPipelineError, match="signature"):
        run_labeling_setup(second, expected_manifest_sha256=pin2, provider=provider)
    with pytest.raises(LabelingPipelineError, match="validation failed"):
        resolve_optimized_job(index, "sonnet-opus-r2")
    assert len(provider.requests) == 2


def test_tampered_frozen_input_rejected_before_keys_or_network(tmp_path):
    source, _, _, index, _ = prepared_fixture(tmp_path)
    (source / "batch.json").write_text("FABRICATED-PRIVATE", encoding="utf-8")
    with pytest.raises(LabelingPipelineError) as error:
        resolve_optimized_job(index, "haiku-sonnet-r1")
    assert "FABRICATED-PRIVATE" not in str(error.value)


def test_existing_output_or_bad_selection_pin_never_overwritten(tmp_path):
    source, source_pin = frozen_fixture(tmp_path)
    index = tmp_path / "index.json"
    index.write_text("keep")
    with pytest.raises(LabelingPipelineError):
        prepare_optimized_comparison(
            tmp_path / "out", index, selection=source, selection_pin=source_pin, fixture=True
        )
    assert index.read_text() == "keep" and not (tmp_path / "out").exists()
    with pytest.raises(LabelingPipelineError):
        prepare_optimized_comparison(
            tmp_path / "other",
            tmp_path / "other-index.json",
            selection=source,
            selection_pin="f" * 64,
            fixture=True,
        )
    assert not (tmp_path / "other").exists()


def test_cli_preflight_never_reads_keys_and_does_not_claim_existing_run_unexecuted(
    tmp_path, monkeypatch
):
    _, _, _, index, _ = prepared_fixture(tmp_path)
    monkeypatch.setattr(
        "entity_matching.annotation.model_provider.HHTechProvider.role_credential_available",
        lambda *a: pytest.fail("No env access"),
    )
    result = CliRunner().invoke(
        app, ["optimized-preflight", "--index", str(index), "--run-id", "sonnet-opus-r1"]
    )
    assert result.exit_code == 0
    report = json.loads(result.stdout)
    assert (
        report["pairs"] == 40
        and not report["checkpoint_present"]
        and report["api_calls_this_command"] == 0
    )
    directory, setup_pin, _, _ = resolve_optimized_job(index, "sonnet-opus-r1")
    run_labeling_setup(
        directory, expected_manifest_sha256=setup_pin, provider=CompactFixture(), max_new_pairs=1
    )
    result = CliRunner().invoke(
        app, ["optimized-preflight", "--index", str(index), "--run-id", "sonnet-opus-r1"]
    )
    assert result.exit_code == 0 and json.loads(result.stdout)["checkpoint_present"]


def test_invalid_job_and_smoke_limit_fail_before_provider(tmp_path, monkeypatch):
    _, _, _, index, _ = prepared_fixture(tmp_path)
    monkeypatch.setattr(
        "entity_matching.annotation.model_provider._http_json",
        lambda *a, **kw: pytest.fail("No network"),
    )
    for args in [
        ["--run-id", "unknown", "--live"],
        ["--run-id", "sonnet-opus-smoke", "--max-new-pairs", "3", "--live"],
    ]:
        result = CliRunner().invoke(app, ["run-optimized40", "--index", str(index), *args])
        assert result.exit_code == 1


def test_identical_outputs_do_not_allow_review_packet_from_another_round(tmp_path):
    from datetime import timedelta

    from entity_matching.annotation.labeling_pipeline import import_labeling_review
    from entity_matching.annotation.labeling_review import parse_work_review_packet

    _, _, _, index, _ = prepared_fixture(tmp_path)
    provider = CompactFixture()
    roots = []
    packets = []
    for job in ["sonnet-opus-r1", "sonnet-opus-r2"]:
        directory, setup_pin, _, _ = resolve_optimized_job(index, job)
        run_labeling_setup(
            directory, expected_manifest_sha256=setup_pin, provider=provider, max_new_pairs=1
        )
        packet_file = next(
            p
            for p in (directory / "run/review-packets").glob("*.json")
            if parse_work_review_packet(p.read_bytes()).reviewer_id == "reviewer-01"
        )
        packets.append((packet_file, parse_work_review_packet(packet_file.read_bytes())))
        roots.append((directory, setup_pin))
    original, packet = packets[0]
    assert contract_sha256(packet.results[0]) == contract_sha256(packets[1][1].results[0])
    shutil.copy2(original, roots[1][0] / "run/review-packets" / original.name)
    submission = {
        "schema_version": "candidate_review_submission.v1",
        "packet_sha256": contract_sha256(packet),
        "reviewer_id": "reviewer-01",
        "submitted_at": (packet.created_at + timedelta(seconds=1)).isoformat(),
        "reviews": [
            {
                "result_sha256": contract_sha256(packet.results[0]),
                "judgment": {
                    "task_id": packet.items[0].pair.pair_id,
                    "label": "unknown",
                    "reason_codes": ["insufficient_evidence"],
                    "evidence_ids": [
                        e.evidence_id for e in packet.items[0].evidence if e.field == "raw.name"
                    ],
                },
            }
        ],
    }
    path = tmp_path / "submission.json"
    path.write_text(json.dumps(submission), encoding="utf-8")
    with pytest.raises(LabelingPipelineError, match="import failed"):
        import_labeling_review(roots[1][0], path, expected_manifest_sha256=roots[1][1])
