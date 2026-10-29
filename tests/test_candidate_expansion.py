import json
from pathlib import Path

import pytest
from catalog_fixtures import make_catalog

from entity_matching.catalog.contracts import BaselineConfig
from entity_matching.catalog.pipeline import build_baseline
from entity_matching.catalog.source import digest_file
from entity_matching.lexical.contracts import LexicalExperimentConfig
from entity_matching.lexical.expansion import (
    ExpansionConfig,
    ExpansionError,
    expand_candidate_pool,
    select_expansion_queries,
    verify_expanded_pool,
)
from entity_matching.lexical.pipeline import build_lexical_run
from entity_matching.schemas import DomainPolicy


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    root = tmp_path_factory.mktemp("fabricated-expansion")
    policy = DomainPolicy(
        policy_version="fabricated.v1",
        domain="material_goods",
        task_type="identity_matching",
        identity_level="sellable_sku",
        provisional=True,
    )
    snapshot = root / "snapshot"
    build_baseline(
        make_catalog(root / "input"),
        snapshot,
        BaselineConfig(max_queries=2, queries_per_stratum=1),
        policy,
    )
    lexical = LexicalExperimentConfig.model_validate_json(
        Path("configs/experiments/catalog_lexical_v2.json").read_bytes()
    )
    build_lexical_run(snapshot, root / "experiments", "fabricated-index", lexical, policy)
    index = root / "experiments/catalog_lexical_v2/fabricated-index"
    config = ExpansionConfig(
        seed=42,
        new_queries=4,
        new_queries_per_stratum=4,
        queries_per_company=10,
        minimum_unique_pairs=1,
    )
    return snapshot, index, config, lexical, policy


def run(source, output, **kwargs):
    snapshot, index, config, lexical, policy = source
    return expand_candidate_pool(snapshot, index, output, config, lexical, policy, **kwargs)


def test_new_queries_expand_source_selection_with_pause_resume_and_immutable_sources(
    source, tmp_path
):
    snapshot, index, config, _, _ = source
    before = [digest_file(snapshot / "catalog.sqlite3"), digest_file(index / "lexical.sqlite3")]
    selection = select_expansion_queries(snapshot, index, config)
    assert len(selection) > 2 and len({r["entity_id"] for r in selection}) == len(selection)
    assert sum(r["origin"] == "prior" for r in selection) == 2
    output = tmp_path / "expanded"
    paused = run(source, output, stop_after_new_queries=1)
    assert paused["status"] == "paused" and not output.exists()
    completed = run(source, output, resume=True)
    assert completed["unique_pairs"] >= 1 and completed["queries"] == len(selection)
    report = verify_expanded_pool(
        output, snapshot, index, expected_manifest_sha256=completed["manifest_sha256"]
    )
    assert report["status"] == "PASS" and report["api_calls"] == 0
    assert [
        digest_file(snapshot / "catalog.sqlite3"),
        digest_file(index / "lexical.sqlite3"),
    ] == before
    with pytest.raises(ExpansionError):
        run(source, output)


def test_fresh_and_resumed_outputs_match_and_wrong_resume_config_fails(source, tmp_path):
    snapshot, index, config, lexical, policy = source
    a, b = tmp_path / "a", tmp_path / "b"
    run(source, a)
    run(source, b, stop_after_new_queries=1)
    changed = config.model_copy(update={"seed": 99})
    with pytest.raises(ExpansionError):
        expand_candidate_pool(snapshot, index, b, changed, lexical, policy, resume=True)
    run(source, b, resume=True)
    for name in ("candidate_pairs.jsonl", "pair_bundles.jsonl", "lexical_retrievals.jsonl"):
        assert (a / name).read_bytes() == (b / name).read_bytes()


def test_threshold_does_not_pad_fake_pairs_and_errors_are_sanitized(source, tmp_path):
    snapshot, index, config, lexical, policy = source
    output = tmp_path / "insufficient"
    with pytest.raises(ExpansionError) as error:
        expand_candidate_pool(
            snapshot,
            index,
            output,
            config.model_copy(update={"minimum_unique_pairs": 10000}),
            lexical,
            policy,
        )
    assert not output.exists() and "fabricated" not in str(error.value)


def test_tamper_and_wrong_source_pin_are_rejected(source, tmp_path):
    snapshot, index, _, _, _ = source
    output = tmp_path / "expanded"
    result = run(source, output)
    with pytest.raises(ExpansionError):
        verify_expanded_pool(output, snapshot, index, expected_manifest_sha256="0" * 64)
    file = output / "pair_bundles.jsonl"
    file.write_bytes(file.read_bytes() + b" ")
    with pytest.raises(ExpansionError):
        verify_expanded_pool(
            output, snapshot, index, expected_manifest_sha256=result["manifest_sha256"]
        )


def test_cli_verification_requires_pin_and_keeps_errors_private(source, tmp_path):
    from typer.testing import CliRunner

    from entity_matching.cli import app

    snapshot, index, _, _, _ = source
    output = tmp_path / "expanded"
    result = run(source, output)
    args = [
        "build-expanded-pool",
        "--snapshot-dir",
        str(snapshot),
        "--index-run",
        str(index),
        "--output",
        str(output),
        "--verify",
    ]
    failed = CliRunner().invoke(app, args)
    assert failed.exit_code == 1 and "fabricated" not in failed.output
    passed = CliRunner().invoke(app, [*args, "--manifest-sha256", result["manifest_sha256"]])
    assert passed.exit_code == 0 and json.loads(passed.stdout)["status"] == "PASS"
