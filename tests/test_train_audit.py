"""Fabricated train populations only; no business rows or model output."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from entity_matching.annotation.evidence_contracts import text_sha256
from entity_matching.annotation.legacy.labeling_demo import fabricated_labeling_batch
from entity_matching.annotation.reserved_sampling import ReservedAssignment, ReservedPlan
from entity_matching.annotation.sampling import FramePair, SamplingError
from entity_matching.annotation.train_audit import prepare_train_audit
from entity_matching.catalog.source import digest_file
from entity_matching.cli import app


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    batch = fabricated_labeling_batch(12)
    items = []
    for index, item in enumerate(batch.items):
        name = ("Bút bi mẫu giả", "cước vận chuyển", "Mặt hàng giả chung")[index // 4]
        evidence = tuple(
            e.model_copy(update={"text": name, "text_sha256": text_sha256(name)})
            if e.field == "raw.name"
            else e
            for e in item.evidence
        )
        items.append(item.model_copy(update={"evidence": evidence}))
    assignments = tuple(
        ReservedAssignment(
            pair=FramePair(pair=item.pair, stratum="fabricated"),
            group_sha256=text_sha256(f"fabricated-parent-group-{index // 2}"),
            purpose="train",
            selected=True,
            stratum_population=12,
            stratum_sample_size=12,
            development_reserved=False,
        )
        for index, item in enumerate(items)
    )
    plan = ReservedPlan(
        frame_sha256="a" * 64,
        config_sha256="b" * 64,
        grouping_links_sha256="c" * 64,
        assignments=assignments,
    )
    (root / "train.jsonl").write_text(
        "\n".join(i.model_dump_json() for i in items) + "\n", encoding="utf-8"
    )
    (root / "plan.json").write_text(plan.model_dump_json(), encoding="utf-8")
    for name in ("development.jsonl", "held_out.jsonl"):
        (root / name).write_text("FORBIDDEN: MUST NOT OPEN", encoding="utf-8")
    write(
        root / "manifest.json",
        {
            "schema_version": "gold_candidate_workset.v1",
            "artifacts": {name: digest_file(root / name) for name in ("train.jsonl", "plan.json")},
        },
    )
    pin = digest_file(root / "manifest.json")["sha256"]
    exposure = batch.model_copy(
        update={"items": (items[0],), "source_workset_manifest_sha256": pin}
    )
    (tmp_path / "exposed.json").write_text(exposure.model_dump_json(), encoding="utf-8")
    write(
        tmp_path / "exposures.json",
        {
            "schema_version": "train_audit_exposures.v1",
            "version": "fixture.v1",
            "batches": [
                {"path": "exposed.json", "sha256": digest_file(tmp_path / "exposed.json")["sha256"]}
            ],
        },
    )
    write(
        tmp_path / "config.json",
        {
            "version": "fixture.v1",
            "seed": 42,
            "exposure_handling": "exclude_registered_groups",
            "scope_quotas": {
                "in_scope": 2,
                "out_of_scope": 2,
                "scope_review": 2,
            },
        },
    )
    return root, pin, tmp_path / "config.json", tmp_path / "exposures.json"


def test_replay_excludes_entire_parent_groups_and_never_reads_other_partitions(
    source, tmp_path, monkeypatch
):
    root, *_ = source
    original = Path.open

    def guarded(path, *args, **kwargs):
        assert path.name not in {"development.jsonl", "held_out.jsonl"}
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded)
    monkeypatch.setenv("API_KEY_LLM", "fabricated-unused")
    before = {
        p.name: digest_file(p)
        for p in root.iterdir()
        if p.name not in {"development.jsonl", "held_out.jsonl"}
    }
    out = tmp_path / "audit"
    report = prepare_train_audit(*source, out)
    assert report["pairs"] == 12 and report["excluded_pairs"] == 2
    assert report["eligible_pairs"] == 10 and report["selected_pairs"] == 6
    assert report["scope_sample_counts"] == {"in_scope": 2, "out_of_scope": 2, "scope_review": 2}
    assert report["human_judgments"] == report["gold_pairs"] == report["api_calls"] == 0
    assert not report["purpose_changed"]
    plan = json.loads((out / "plan.json").read_bytes())
    assert not {"fabricated-pair-000", "fabricated-pair-001"} & {
        r["pair"]["pair_id"] for r in plan["selection"]
    }
    assert "Bút bi mẫu giả" not in (out / "plan.json").read_text(encoding="utf-8")
    assert "fabricated-pair" not in json.dumps(report)
    assert all(0 < r["inclusion_probability"] <= 1 for r in plan["selection"])
    assert sum(h["N_h"] for h in report["strata"]) == 10
    assert prepare_train_audit(*source, out, verify_pin=report["manifest_sha256"]) == report
    second = prepare_train_audit(*source, tmp_path / "second")
    assert second == report
    assert before == {p.name: digest_file(p) for p in root.iterdir() if p.name in before}


@pytest.mark.parametrize(
    "kind",
    [
        "train_drift",
        "exposure_drift",
        "wrong_pin",
        "capacity",
        "missing_scope",
        "duplicate",
        "non_train",
    ],
)
def test_invalid_sources_fail_closed_and_do_not_publish(source, tmp_path, kind):
    root, pin, config, registry = source
    if kind == "train_drift":
        with (root / "train.jsonl").open("ab") as stream:
            stream.write(b" ")
    elif kind == "exposure_drift":
        (tmp_path / "exposed.json").write_text("SENSITIVE_FAKE_PAYLOAD", encoding="utf-8")
    elif kind == "wrong_pin":
        pin = "0" * 64
    elif kind in {"capacity", "missing_scope"}:
        data = json.loads(config.read_bytes())
        if kind == "capacity":
            data["scope_quotas"]["in_scope"] = 99
        else:
            del data["scope_quotas"]["out_of_scope"]
        write(config, data)
    else:
        rows = (root / "train.jsonl").read_text(encoding="utf-8").splitlines()
        if kind == "duplicate":
            rows.append(rows[0])
        else:
            row = json.loads(rows[0])
            row.update(purpose="development", review_lane="blind_reference")
            rows[0] = json.dumps(row)
        (root / "train.jsonl").write_text("\n".join(rows) + "\n", encoding="utf-8")
        manifest = json.loads((root / "manifest.json").read_bytes())
        manifest["artifacts"]["train.jsonl"] = digest_file(root / "train.jsonl")
        write(root / "manifest.json", manifest)
        pin = digest_file(root / "manifest.json")["sha256"]
    output = tmp_path / "not-published"
    with pytest.raises(SamplingError, match="^Train audit planning or verification failed$"):
        prepare_train_audit(root, pin, config, registry, output)
    assert not output.exists()


def test_tampered_selection_rejected_even_after_rehash(source, tmp_path):
    output = tmp_path / "audit"
    report = prepare_train_audit(*source, output)
    plan = json.loads((output / "plan.json").read_bytes())
    plan["selection"][0]["inclusion_probability"] = 0.01
    write(output / "plan.json", plan)
    manifest = json.loads((output / "manifest.json").read_bytes())
    manifest["artifacts"]["plan.json"] = digest_file(output / "plan.json")
    write(output / "manifest.json", manifest)
    with pytest.raises(SamplingError):
        prepare_train_audit(
            *source, output, verify_pin=digest_file(output / "manifest.json")["sha256"]
        )
    with pytest.raises(SamplingError):
        prepare_train_audit(*source, output, verify_pin=report["manifest_sha256"])


def test_audit_can_annotate_exposure_but_fresh_mode_must_not_fallback(source, tmp_path):
    root, pin, config, registry = source
    rows = (root / "train.jsonl").read_bytes().splitlines()
    batch = json.loads((tmp_path / "exposed.json").read_bytes())
    batch["items"] = [json.loads(row) for row in rows[4:8]]
    write(tmp_path / "exposed.json", batch)
    exposure = json.loads(registry.read_bytes())
    exposure["batches"][0]["sha256"] = digest_file(tmp_path / "exposed.json")["sha256"]
    write(registry, exposure)
    with pytest.raises(SamplingError):
        prepare_train_audit(*source, tmp_path / "fresh")
    assert not (tmp_path / "fresh").exists()
    settings = json.loads(config.read_bytes())
    settings["exposure_handling"] = "annotate_only"
    write(config, settings)
    report = prepare_train_audit(root, pin, config, registry, tmp_path / "scope-audit")
    assert report["eligible_pairs"] == 12 and report["excluded_pairs"] == 0
    assert report["unregistered_group_scope_capacity"]["out_of_scope"] == 0
    assert report["registered_exposure_group_pairs"] == 4
    plan = json.loads((tmp_path / "scope-audit/plan.json").read_bytes())
    assert all(
        row["registered_exposure_group"]
        for row in plan["selection"]
        if row["scope_signal"] == "out_of_scope"
    )
    assert report["probability_scope"] == "conditional_on_selected_train_workset"


def test_code_pins_survive_checkout_line_endings_without_normalizing_data(monkeypatch):
    from entity_matching.annotation import train_audit

    expected = train_audit._implementation()
    original = train_audit._read

    def crlf_checkout(path, *args):
        raw = original(path, *args)
        return raw.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")

    monkeypatch.setattr(train_audit, "_read", crlf_checkout)
    assert train_audit._implementation() == expected
    assert train_audit._digest(b"a\r\nb") != train_audit._digest(b"a\nb")


def test_refuses_overwrite_and_source_destination(source, tmp_path):
    output = tmp_path / "audit"
    prepare_train_audit(*source, output)
    with pytest.raises(SamplingError):
        prepare_train_audit(*source, output)
    with pytest.raises(SamplingError):
        prepare_train_audit(*source, source[0] / "nested-output")


def test_cli_failure_is_sanitized_and_replay_is_supported(source, tmp_path):
    root, pin, config, registry = source
    args = [
        "plan-train-audit",
        "--workset",
        str(root),
        "--workset-pin",
        pin,
        "--config",
        str(config),
        "--exposures",
        str(registry),
        "--output",
        str(tmp_path / "audit"),
    ]
    runner = CliRunner()
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert runner.invoke(app, args + ["--verify-pin", report["manifest_sha256"]]).exit_code == 0
    (tmp_path / "exposed.json").write_text("SENSITIVE_FAKE_PAYLOAD", encoding="utf-8")
    failure = runner.invoke(app, args)
    assert failure.exit_code == 1
    assert failure.output.strip() == "Error: Train audit planning or verification failed"
    assert "SENSITIVE_FAKE_PAYLOAD" not in failure.output and str(root) not in failure.output
