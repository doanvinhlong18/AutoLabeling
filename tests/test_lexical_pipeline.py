import json
import shutil
import sqlite3
from contextlib import closing

import pytest
from catalog_fixtures import make_catalog
from typer.testing import CliRunner

from entity_matching.catalog.contracts import BaselineConfig, CandidatePair, PairBundle
from entity_matching.catalog.pipeline import build_baseline
from entity_matching.catalog.source import digest_file
from entity_matching.cli import app
from entity_matching.lexical.contracts import LexicalExperimentConfig
from entity_matching.lexical.pipeline import (
    LexicalRunError,
    build_lexical_run,
    evaluate_run,
    select_pilot,
    sha256_of,
    verify_outputs,
)
from entity_matching.schemas import DomainPolicy


def policy():
    return DomainPolicy(
        policy_version="fabricated.provisional.v1",
        domain="material_goods",
        task_type="identity_matching",
        identity_level="sellable_sku",
        provisional=True,
    )


@pytest.fixture(scope="session")
def published_snapshot(tmp_path_factory):
    base = tmp_path_factory.mktemp("lexical-source")
    source = make_catalog(base / "source")
    output = base / "published"
    build_baseline(source, output, BaselineConfig(top_k=2), policy())
    return output


@pytest.fixture
def snapshot(published_snapshot, tmp_path):
    target = tmp_path / "snapshot"
    shutil.copytree(published_snapshot, target)
    return target


@pytest.fixture
def config(repository_root):
    path = repository_root / "configs/experiments/catalog_lexical_v2.json"
    return LexicalExperimentConfig.model_validate_json(path.read_bytes())


@pytest.fixture
def root(tmp_path):
    return tmp_path / "experiments"


def run(snapshot, root, config, run_id="run-one", **options):
    return build_lexical_run(snapshot, root, run_id, config, policy(), **options)


def run_directory(root, run_id="run-one"):
    return root / "catalog_lexical_v2" / run_id


def read_lines(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def make_gold(run_dir, snapshot, destination, label="match"):
    lock = json.loads((run_dir / "lock.json").read_bytes())
    retrievals = read_lines(run_dir / "lexical_retrievals.jsonl")
    first = next(item for item in retrievals if item["candidates"])
    query_id = first["query_entity_id"]
    target_id = first["candidates"][0]["entity_id"]
    with closing(sqlite3.connect(snapshot / "catalog.sqlite3")) as catalog:
        rows = {
            entity_id: (scope_id, record_sha256)
            for entity_id, scope_id, record_sha256 in catalog.execute(
                "SELECT entity_id,scope_id,record_sha256 FROM records WHERE entity_id IN (?,?)",
                (query_id, target_id),
            )
        }

    def reference(entity_id):
        return {
            "entity_id": entity_id,
            "scope_id": rows[entity_id][0],
            "record_sha256": rows[entity_id][1],
        }

    payload = {
        "schema_version": "lexical_development_gold.v1",
        "purpose": "development",
        "origin": "human_review",
        "gold_id": "fabricated-development-set",
        "source_snapshot": lock["source_snapshot"],
        "policy": {
            "policy_version": lock["policy_version"],
            "policy_sha256": lock["policy_sha256"],
            "domain": "material_goods",
            "task_type": "identity_matching",
            "identity_level": "sellable_sku",
            "provisional": False,
            "approved_by": "fabricated-policy-reviewer",
            "approval_reference": "fabricated-policy-review",
        },
        "judgments": [
            {
                "query": reference(query_id),
                "target": reference(target_id),
                "label": label,
                "review": {
                    "reviewer_id": "fabricated-reviewer",
                    "review_reference": "fabricated-review",
                    "reviewed_at": "2026-10-23T10:00:00+07:00",
                },
            }
        ],
    }
    destination.write_text(json.dumps(payload), encoding="utf-8")
    return destination


def test_complete_run_publishes_isolated_output_and_leaves_source_untouched(snapshot, root, config):
    before = {path.name: digest_file(path) for path in snapshot.iterdir() if path.is_file()}

    result = run(snapshot, root, config)

    final = run_directory(root)
    assert result["status"] == "complete"
    assert result["queries"] == 5
    assert result["same_company_pairs"] == 0
    assert result["label_status"] == "unlabeled"
    assert result["evaluation_status"] == "NOT_RUN"
    assert final.is_dir()
    assert not final.with_name("run-one.partial").exists()
    assert before == {path.name: digest_file(path) for path in snapshot.iterdir() if path.is_file()}
    manifest = json.loads((final / "manifest.json").read_bytes())
    assert manifest["retrieval_version"] == "catalog_lexical_v2"
    assert manifest["status"] == "complete"
    for name, expected in manifest["artifacts"].items():
        assert digest_file(final / name) == expected
    report = json.loads((final / "evaluation_report.json").read_bytes())
    assert report["status"] == "NOT_RUN"
    assert report["reason"] == "gold_missing"
    assert report["metrics"] is None


def test_output_keys_and_types_match_the_frozen_v0_schemas(snapshot, root, config):
    run(snapshot, root, config)
    final = run_directory(root)

    for name in ("candidate_pairs.jsonl", "retrieval_hits.jsonl", "pair_bundles.jsonl"):
        old = read_lines(snapshot / name)
        new = read_lines(final / name)
        assert new
        assert set(new[0]) == set(old[0])
    old_pair = read_lines(snapshot / "candidate_pairs.jsonl")[0]
    new_pairs = read_lines(final / "candidate_pairs.jsonl")
    assert set(old_pair) == set(CandidatePair.model_fields)
    for pair in new_pairs:
        assert set(pair) == set(CandidatePair.model_fields)
        assert pair["schema_version"] == "candidate_pair.v1"
        assert pair["label"] is None and pair["label_status"] == "unlabeled"
        for item in pair["retrieval"]:
            assert set(item) == set(old_pair["retrieval"][0])
            assert item["score_direction"] == "lower_is_better"
            assert item["method"] == "bm25_dual_channel_rrf"
            assert item["k"] == 50
            assert isinstance(item["rank"], int) and isinstance(item["score"], float)
            assert item["score"] < 0
    for line in (final / "pair_bundles.jsonl").read_bytes().splitlines():
        bundle = PairBundle.model_validate_json(line)
        assert bundle.schema_version == "pair_bundle.v1"
        assert bundle.pair.left_scope_id != bundle.pair.right_scope_id


def test_pair_ids_are_unique_and_directional_hits_are_deduplicated(snapshot, root, config):
    result = run(snapshot, root, config)
    final = run_directory(root)

    pairs = read_lines(final / "candidate_pairs.jsonl")
    hits = read_lines(final / "retrieval_hits.jsonl")
    assert len({pair["pair_id"] for pair in pairs}) == len(pairs) == result["unique_pairs"]
    assert len(hits) == result["directed_hits"]
    assert result["unique_pairs"] <= result["directed_hits"]
    assert sum(len(pair["retrieval"]) for pair in pairs) == len(hits)


def test_each_run_is_isolated_and_never_overwritten(snapshot, root, config):
    run(snapshot, root, config, run_id="run-one")
    first = {path.name: digest_file(path) for path in run_directory(root).iterdir()}

    with pytest.raises(LexicalRunError):
        run(snapshot, root, config, run_id="run-one")
    run(snapshot, root, config, run_id="run-two")

    assert first == {path.name: digest_file(path) for path in run_directory(root).iterdir()}
    assert run_directory(root, "run-two").is_dir()
    one = read_lines(run_directory(root, "run-one") / "lexical_retrievals.jsonl")
    two = read_lines(run_directory(root, "run-two") / "lexical_retrievals.jsonl")
    assert one == two
    ids_one = {row["pair_id"] for row in read_lines(run_directory(root) / "candidate_pairs.jsonl")}
    other = run_directory(root, "run-two") / "candidate_pairs.jsonl"
    assert ids_one.isdisjoint({row["pair_id"] for row in read_lines(other)})


@pytest.mark.parametrize("run_id", ["", "../escape", "a/b", ".hidden", "x" * 80, "has space"])
def test_unsafe_run_ids_are_refused(snapshot, root, config, run_id):
    with pytest.raises(LexicalRunError):
        run(snapshot, root, config, run_id=run_id)

    assert not root.exists()


@pytest.mark.parametrize("location", ["snapshot", "subdirectory"])
def test_workspace_overlapping_the_source_snapshot_is_refused(snapshot, config, location):
    target = snapshot if location == "snapshot" else snapshot / "experiments"

    with pytest.raises(LexicalRunError):
        run(snapshot, target, config)

    assert not (snapshot / "experiments").exists()


def test_pause_then_resume_matches_an_uninterrupted_run(snapshot, root, config, tmp_path):
    paused = run(snapshot, root, config, stop_after_queries=1)

    assert paused == {"status": "paused", "completed_queries": 1, "total_queries": 5}
    assert not run_directory(root).exists()
    assert run_directory(root).with_name("run-one.partial").is_dir()
    with pytest.raises(LexicalRunError):
        run(snapshot, root, config)

    resumed = run(snapshot, root, config, resume=True)
    run(snapshot, tmp_path / "fresh", config)

    assert resumed["status"] == "complete"
    fresh = run_directory(tmp_path / "fresh")
    final = run_directory(root)
    assert (final / "lexical_retrievals.jsonl").read_bytes() == (
        fresh / "lexical_retrievals.jsonl"
    ).read_bytes()
    assert (final / "retrieval_hits.jsonl").read_bytes() == (
        fresh / "retrieval_hits.jsonl"
    ).read_bytes()


def test_resume_refuses_changed_policy_and_missing_partial(snapshot, root, config):
    with pytest.raises(LexicalRunError):
        run(snapshot, root, config, resume=True)
    run(snapshot, root, config, stop_after_queries=1)
    other = policy().model_copy(update={"policy_version": "fabricated.other.v1"})

    with pytest.raises(LexicalRunError):
        build_lexical_run(snapshot, root, "run-one", config, other, resume=True)

    assert not run_directory(root).exists()


def test_resume_refuses_a_tampered_pilot_selection_or_index(snapshot, root, config):
    run(snapshot, root, config, stop_after_queries=1)
    partial = run_directory(root).with_name("run-one.partial")
    (partial / "pilot_selection.jsonl").write_bytes(b"")

    with pytest.raises(LexicalRunError):
        run(snapshot, root, config, resume=True)


def test_resume_refuses_a_checkpoint_outside_the_selection(snapshot, root, config):
    run(snapshot, root, config, stop_after_queries=1)
    partial = run_directory(root).with_name("run-one.partial")
    with closing(sqlite3.connect(partial / "results.sqlite3")) as results:
        results.execute("UPDATE results SET entity_id='forged'")
        results.commit()

    with pytest.raises(LexicalRunError):
        run(snapshot, root, config, resume=True)

    assert not run_directory(root).exists()


def test_source_snapshot_drift_is_refused(snapshot, root, config):
    with (snapshot / "query_selection.jsonl").open("ab") as stream:
        stream.write(b"\n")

    with pytest.raises(LexicalRunError):
        run(snapshot, root, config)

    assert not root.exists() or not run_directory(root).exists()


def test_incomplete_snapshot_is_refused(snapshot, root, config):
    manifest = json.loads((snapshot / "manifest.json").read_bytes())
    manifest["status"] = "partial"
    (snapshot / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(LexicalRunError):
        run(snapshot, root, config)


def test_non_identity_policy_is_refused(snapshot, root, config):
    other = policy().model_copy(update={"task_type": "business_mapping"})

    with pytest.raises(LexicalRunError):
        build_lexical_run(snapshot, root, "run-one", config, other)


def test_pilot_selection_follows_file_order_without_backfill(tmp_path, config):
    path = tmp_path / "query_selection.jsonl"
    rows = [(position, f"entity-{position:03d}", 1) for position in range(25)]
    rows += [(25 + offset, f"entity-{25 + offset:03d}", 2) for offset in range(3)]
    path.write_text(
        "".join(
            json.dumps(
                {
                    "position": position,
                    "entity_id": entity_id,
                    "stratum": stratum,
                    "selection_sha256": "x" * 8,
                }
            )
            + "\n"
            for position, entity_id, stratum in rows
        ),
        encoding="utf-8",
    )

    selected = select_pilot(path, config)

    assert len(selected) == 23
    assert [item["position"] for item in selected[:20]] == list(range(20))
    assert [item["position"] for item in selected[20:]] == [25, 26, 27]
    assert {item["stratum"] for item in selected} == {1, 2}


def test_pilot_selection_never_exceeds_the_total_cap(tmp_path, config):
    path = tmp_path / "query_selection.jsonl"
    path.write_text(
        "".join(
            json.dumps(
                {
                    "position": index,
                    "entity_id": f"entity-{index:03d}",
                    "stratum": index % 5,
                    "selection_sha256": "x" * 8,
                }
            )
            + "\n"
            for index in range(400)
        ),
        encoding="utf-8",
    )

    assert len(select_pilot(path, config)) == 100


def test_pilot_selection_refuses_duplicates_and_empty_files(tmp_path, config):
    row = {"position": 0, "entity_id": "entity-a", "stratum": 1, "selection_sha256": "x" * 8}
    duplicate = tmp_path / "duplicate.jsonl"
    duplicate.write_text(json.dumps(row) + "\n" + json.dumps(row) + "\n", encoding="utf-8")
    empty = tmp_path / "empty.jsonl"
    empty.write_bytes(b"")

    with pytest.raises(LexicalRunError):
        select_pilot(duplicate, config)
    with pytest.raises(LexicalRunError):
        select_pilot(empty, config)


def test_evaluate_run_scores_gold_bound_to_the_run_lock(snapshot, root, config, tmp_path):
    run(snapshot, root, config)
    final = run_directory(root)
    gold = make_gold(final, snapshot, tmp_path / "gold.json")

    report = evaluate_run(final, gold)

    assert report.status == "COMPLETED"
    assert report.approved_positive_pairs == 1
    assert report.queries_evaluated == 1
    by_k = {metric.k: metric for metric in report.metrics}
    assert by_k[50].positives_retrieved == 1
    assert by_k[50].micro_recall == 1.0
    assert report.scope_statement == "approved_positives_only_not_corpus_wide_recall"


def test_build_with_gold_records_the_evaluation_status_only(snapshot, root, config, tmp_path):
    run(snapshot, root, config, run_id="seed-run")
    gold = make_gold(run_directory(root, "seed-run"), snapshot, tmp_path / "gold.json")
    run(snapshot, root, config, run_id="seed-run-two", gold_path=gold)

    saved = run_directory(root, "seed-run-two") / "evaluation_report.json"
    report = json.loads(saved.read_bytes())

    assert report["status"] == "COMPLETED"
    assert report["approved_positive_pairs"] == 1
    assert "entity" not in json.dumps(report)


def test_evaluate_run_without_or_with_bad_gold_is_not_run(snapshot, root, config, tmp_path):
    run(snapshot, root, config)
    final = run_directory(root)
    broken = tmp_path / "broken.json"
    broken.write_text("not json", encoding="utf-8")

    assert evaluate_run(final, None).reason == "gold_missing"
    assert evaluate_run(final, broken).reason == "gold_invalid"
    with pytest.raises(LexicalRunError):
        evaluate_run(final, tmp_path / "missing.json")


def test_evaluate_run_refuses_a_gold_from_another_snapshot(snapshot, root, config, tmp_path):
    run(snapshot, root, config)
    final = run_directory(root)
    gold = make_gold(final, snapshot, tmp_path / "gold.json")
    payload = json.loads(gold.read_bytes())
    payload["source_snapshot"]["snapshot_id"] = "fabricated-other-snapshot"
    gold.write_text(json.dumps(payload), encoding="utf-8")

    assert evaluate_run(final, gold).reason == "source_mismatch"


def test_evaluate_run_does_not_count_unknown_as_a_positive(snapshot, root, config, tmp_path):
    run(snapshot, root, config)
    final = run_directory(root)
    gold = make_gold(final, snapshot, tmp_path / "gold.json", label="unknown")

    report = evaluate_run(final, gold)

    assert report.status == "NOT_RUN"
    assert report.reason == "no_approved_positives"
    assert report.metrics is None


@pytest.mark.parametrize(
    "name",
    ["candidate_pairs.jsonl", "retrieval_hits.jsonl", "lexical_retrievals.jsonl", "lock.json"],
)
def test_evaluate_run_refuses_a_tampered_artifact(snapshot, root, config, name):
    run(snapshot, root, config)
    final = run_directory(root)
    with (final / name).open("ab") as stream:
        stream.write(b" ")

    with pytest.raises(LexicalRunError):
        evaluate_run(final, None)


def test_evaluate_run_refuses_a_partial_directory(snapshot, root, config):
    run(snapshot, root, config, stop_after_queries=1)

    with pytest.raises(LexicalRunError):
        evaluate_run(run_directory(root).with_name("run-one.partial"), None)


def test_verify_outputs_rejects_added_or_missing_keys(snapshot, root, config, tmp_path):
    result = run(snapshot, root, config)
    copied = tmp_path / "copied"
    shutil.copytree(run_directory(root), copied)
    summary = {key: result[key] for key in ("unique_pairs", "directed_hits")}
    verify_outputs(copied, summary)

    rows = read_lines(copied / "candidate_pairs.jsonl")
    rows[0]["lexical_extra"] = "added"
    (copied / "candidate_pairs.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    with pytest.raises(LexicalRunError):
        verify_outputs(copied, summary)

    rows[0].pop("lexical_extra")
    rows[0]["retrieval"][0]["channels"] = {}
    (copied / "candidate_pairs.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    with pytest.raises(LexicalRunError):
        verify_outputs(copied, summary)

    rows[0]["retrieval"][0].pop("channels")
    rows[0]["retrieval"][0]["rank"] = "1"
    (copied / "candidate_pairs.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    with pytest.raises(LexicalRunError):
        verify_outputs(copied, summary)


def test_failure_leaves_only_a_sanitized_partial_and_no_published_run(
    snapshot, root, config, monkeypatch
):
    from entity_matching.lexical import pipeline

    def explode(*arguments, **options):
        raise sqlite3.OperationalError("secret-record-name leaked")

    monkeypatch.setattr(pipeline, "export_outputs", explode)

    with pytest.raises(LexicalRunError) as caught:
        run(snapshot, root, config)

    partial = run_directory(root).with_name("run-one.partial")
    failure = json.loads((partial / "failure.json").read_bytes())
    assert not run_directory(root).exists()
    assert failure["status"] == "failed_attempt"
    assert "secret-record-name" not in str(caught.value)
    assert "secret-record-name" not in json.dumps(failure)
    assert caught.value.__cause__ is None


def test_run_lock_binds_source_config_policy_and_code(snapshot, root, config):
    run(snapshot, root, config)
    lock = json.loads((run_directory(root) / "lock.json").read_bytes())
    manifest = json.loads((snapshot / "manifest.json").read_bytes())

    assert lock["source_snapshot"]["snapshot_id"] == manifest["snapshot_id"]
    assert (
        lock["source_snapshot"]["manifest_sha256"]
        == digest_file(snapshot / "manifest.json")["sha256"]
    )
    assert (
        lock["source_snapshot"]["catalog_sha256"]
        == manifest["artifacts"]["catalog.sqlite3"]["sha256"]
    )
    assert lock["config_sha256"] == sha256_of(config.model_dump(mode="json"))
    assert lock["policy_sha256"] == sha256_of(policy().model_dump())
    assert lock["policy_version"] == "fabricated.provisional.v1"


def invoke(arguments):
    return CliRunner().invoke(app, arguments)


def test_cli_build_pause_resume_and_evaluate(snapshot, root, repository_root, tmp_path):
    base = [
        "build-lexical-run",
        "--snapshot-dir",
        str(snapshot),
        "--run-id",
        "cli-run",
        "--experiments-root",
        str(root),
        "--config",
        str(repository_root / "configs/experiments/catalog_lexical_v2.json"),
        "--domain-config",
        str(repository_root / "configs/domains/material_goods.json"),
    ]

    paused = invoke([*base, "--stop-after-queries", "1"])
    assert paused.exit_code == 2, paused.output
    assert json.loads(paused.output)["status"] == "paused"
    done = invoke([*base, "--resume"])
    assert done.exit_code == 0, done.output
    assert json.loads(done.output)["status"] == "complete"

    final = run_directory(root, "cli-run")
    not_run = invoke(["evaluate-lexical-run", "--run-dir", str(final)])
    assert not_run.exit_code == 2, not_run.output
    assert json.loads(not_run.output)["reason"] == "gold_missing"

    gold = make_gold(final, snapshot, tmp_path / "gold.json")
    scored = invoke(["evaluate-lexical-run", "--run-dir", str(final), "--gold", str(gold)])
    assert scored.exit_code == 0, scored.output
    assert json.loads(scored.output)["status"] == "COMPLETED"
    for output in (paused.output, done.output, not_run.output, scored.output):
        assert "fabricated-company" not in output
        assert "fabricated-code" not in output


def test_cli_errors_are_generic_and_exit_nonzero(snapshot, root, repository_root, tmp_path):
    result = invoke(
        [
            "build-lexical-run",
            "--snapshot-dir",
            str(tmp_path / "missing-secret-directory"),
            "--run-id",
            "cli-run",
            "--experiments-root",
            str(root),
        ]
    )
    assert result.exit_code == 1
    assert "secret" not in result.output
    assert "Traceback" not in result.output

    evaluated = invoke(["evaluate-lexical-run", "--run-dir", str(tmp_path / "missing-secret")])
    assert evaluated.exit_code == 1
    assert "secret" not in evaluated.output
