import json
import shutil
import subprocess
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

import pytest
from catalog_fixtures import make_catalog
from typer.testing import CliRunner

from entity_matching.annotation.calibration_packets import (
    CalibrationPacketError,
    CalibrationProtocol,
    DisplayRecord,
    load_calibration_release,
    prepare_calibration,
)
from entity_matching.annotation.contracts import (
    ReviewSubmission,
    contract_sha256,
    validate_submission,
)
from entity_matching.annotation.review_form import SCRIPT, render_review_form
from entity_matching.annotation.review_store import (
    create_review_store,
    inspect_review_store,
    register_review_packet,
)
from entity_matching.catalog.contracts import BaselineConfig
from entity_matching.catalog.pipeline import build_baseline
from entity_matching.catalog.source import digest_file
from entity_matching.cli import app
from entity_matching.lexical.contracts import LexicalExperimentConfig
from entity_matching.lexical.pipeline import build_lexical_run
from entity_matching.schemas import DomainPolicy

CREATED = datetime.fromisoformat("2026-10-26T10:00:00+07:00")


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    root = tmp_path_factory.mktemp("fabricated-calibration-source")
    policy = DomainPolicy(
        policy_version="fabricated-retrieval.v1",
        domain="material_goods",
        task_type="identity_matching",
        identity_level="sellable_sku",
        provisional=True,
    )
    snapshot = root / "snapshot"
    build_baseline(make_catalog(root / "source"), snapshot, BaselineConfig(top_k=2), policy)
    config = LexicalExperimentConfig.model_validate_json(
        (
            Path(__file__).resolve().parents[1] / "configs/experiments/catalog_lexical_v2.json"
        ).read_bytes()
    )
    build_lexical_run(snapshot, root / "experiments", "fabricated-calibration", config, policy)
    run = root / "experiments/catalog_lexical_v2/fabricated-calibration"
    guideline = root / "fabricated-guideline.md"
    guideline.write_text(
        "FABRICATED GUIDELINE ONLY: missing evidence means unknown.\n", encoding="utf-8"
    )
    return snapshot, run, guideline


@pytest.fixture
def protocol(source):
    snapshot, run, guideline = source
    return CalibrationProtocol.model_validate_json(
        json.dumps(
            {
                "schema_version": "development_calibration_protocol.v1",
                "protocol_version": "fabricated-calibration.v1",
                "approval_scope": "guideline_and_development_calibration_only",
                "approval_reference": "fabricated-approval",
                "approved_by": "fabricated-owner",
                "recorded_at": "2026-10-26T09:00:00+07:00",
                "purpose": "development",
                "sample_pairs": 4,
                "seed": 42,
                "selection": "balanced_rank_unit_strata_hash.v1",
                "reviewer_ids": ["reviewer-01", "reviewer-02"],
                "baseline_manifest_sha256": digest_file(snapshot / "manifest.json")["sha256"],
                "retrieval_manifest_sha256": digest_file(run / "manifest.json")["sha256"],
                "guideline_sha256": digest_file(guideline)["sha256"],
                "policy": {
                    "policy_version": "fabricated-calibration-policy.v1",
                    "policy_sha256": digest_file(guideline)["sha256"],
                    "domain": "material_goods",
                    "task_type": "identity_matching",
                    "identity_level": "sellable_sku",
                    "provisional": False,
                    "approved_by": "fabricated-owner",
                    "approval_reference": "fabricated-approval",
                },
                "policy_compatibility_reference": "fabricated-unlabeled-retrieval-compatibility",
            }
        )
    )


@pytest.fixture
def release(source, protocol, tmp_path):
    snapshot, run, guideline = source
    output = tmp_path / "fabricated-release"
    report = prepare_calibration(
        snapshot, run, output, protocol, guideline_path=guideline, created_at=CREATED
    )
    return output, report


def test_source_backed_blind_packets_reservations_and_store_bootstrap(source, protocol, tmp_path):
    snapshot, run, guideline = source
    before = {
        str(path): digest_file(path)
        for root in (snapshot, run)
        for path in root.iterdir()
        if path.is_file()
    }
    output = tmp_path / "fabricated-calibration"
    report = prepare_calibration(
        snapshot, run, output, protocol, guideline_path=guideline, created_at=CREATED
    )
    plan, packets = load_calibration_release(
        output, protocol, expected_manifest_sha256=report["manifest_sha256"]
    )
    assert report["sample_pairs"] == 4 and report["labels_created"] == 0
    assert report["reserved_development_records"] == 5
    assert plan.context.purpose == "development"
    assert {task.task_id for task in packets[0].tasks} == {
        task.task_id for task in packets[1].tasks
    }
    assert packets[0].packet_id != packets[1].packet_id
    assert packets[0].reviewer_id != packets[1].reviewer_id
    for packet in packets:
        payload = json.loads(packet.model_dump_json())
        for task in payload["tasks"]:
            assert not {"label", "score", "rank", "proposal", "judgments"} & set(task)
            assert all(
                proof["record_sha256"]
                in {task["pair"]["left"]["record_sha256"], task["pair"]["right"]["record_sha256"]}
                for proof in task["evidence"]
            )
    assert before == {
        str(path): digest_file(path)
        for root in (snapshot, run)
        for path in root.iterdir()
        if path.is_file()
    }
    store = tmp_path / "fabricated-review-store"
    create_review_store(store, plan.context, protocol.reviewer_ids)
    for packet in packets:
        register_review_packet(
            store,
            packet,
            assigned_reviewer_id=packet.reviewer_id,
            expected_packet_sha256=contract_sha256(packet),
        )
    assert inspect_review_store(store)["tasks"] == 4
    assert inspect_review_store(store)["revisions"] == 0


def test_untrusted_units_never_carry_raw_values_in_evidence(release, protocol):
    root, report = release
    _, packets = load_calibration_release(
        root, protocol, expected_manifest_sha256=report["manifest_sha256"]
    )
    displays = json.loads((root / "reviewer-01/evidence.json").read_bytes())
    assert any(
        item["reference"]["status"] != "observed"
        for record in displays
        for item in record["evidence"]
    )
    for record in displays:
        for proof in record["evidence"]:
            if proof["reference"]["status"] != "observed":
                assert proof["value"] is None
    assert all(task.evidence for packet in packets for task in packet.tasks)


def test_deterministic_selection_and_distinct_reviewer_packets(source, protocol, tmp_path):
    snapshot, run, guideline = source
    plans = []
    for name in ("first", "second"):
        root = tmp_path / name
        report = prepare_calibration(
            snapshot, run, root, protocol, guideline_path=guideline, created_at=CREATED
        )
        plan, _ = load_calibration_release(
            root, protocol, expected_manifest_sha256=report["manifest_sha256"]
        )
        plans.append(plan)
    assert plans[0] == plans[1]


@pytest.mark.parametrize(
    "artifact",
    [
        "plan.json",
        "reviewer-01/packet.json",
        "reviewer-01/evidence.json",
        "reviewer-01/review.html",
        "reviewer-02/guideline.html",
        "report.json",
    ],
)
def test_packet_release_tamper_is_rejected(release, protocol, artifact):
    root, report = release
    with (root / artifact).open("ab") as stream:
        stream.write(b"\nPRIVATE_TAMPER")
    with pytest.raises(CalibrationPacketError) as error:
        load_calibration_release(root, protocol, expected_manifest_sha256=report["manifest_sha256"])
    assert "PRIVATE" not in str(error.value)


@pytest.mark.parametrize("kind", ["missing_digest", "traversal", "wrong_scope", "wrong_protocol"])
def test_manifest_schema_and_inventory_must_match(release, protocol, kind):
    root, _ = release
    manifest = json.loads((root / "manifest.json").read_bytes())
    if kind == "missing_digest":
        del manifest["artifacts"]["reviewer-01/review.html"]
    elif kind == "traversal":
        manifest["artifacts"]["../PRIVATE_OUTSIDE"] = {"sha256": "0" * 64, "bytes": 1}
    elif kind == "wrong_scope":
        manifest["purpose"] = "held_out"
    else:
        manifest["protocol_sha256"] = "0" * 64
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(CalibrationPacketError):
        load_calibration_release(
            root, protocol, expected_manifest_sha256=digest_file(root / "manifest.json")["sha256"]
        )


@pytest.mark.parametrize("kind", ["guideline", "baseline", "retrieval", "created_time", "too_many"])
def test_approval_scope_and_budget_drift_are_rejected(source, protocol, tmp_path, kind):
    snapshot, run, guideline = source
    payload = protocol.model_dump(mode="json")
    created = CREATED
    if kind == "guideline":
        payload["guideline_sha256"] = "0" * 64
        payload["policy"]["policy_sha256"] = "0" * 64
    elif kind in {"baseline", "retrieval"}:
        payload[kind + "_manifest_sha256"] = "0" * 64
    elif kind == "created_time":
        created = datetime.fromisoformat("2026-10-26T08:00:00+07:00")
    else:
        payload["sample_pairs"] = 50
    changed = CalibrationProtocol.model_validate_json(json.dumps(payload))
    with pytest.raises(CalibrationPacketError):
        prepare_calibration(
            snapshot,
            run,
            tmp_path / "not-published",
            changed,
            guideline_path=guideline,
            created_at=created,
        )
    assert not (tmp_path / "not-published").exists()


def test_output_never_overwrites_or_writes_into_source(source, protocol, tmp_path):
    snapshot, run, guideline = source
    existing = tmp_path / "existing"
    existing.mkdir()
    marker = existing / "marker"
    marker.write_text("fabricated-existing", encoding="utf-8")
    for output in (existing, snapshot / "forbidden", run / "forbidden"):
        with pytest.raises(CalibrationPacketError):
            prepare_calibration(
                snapshot, run, output, protocol, guideline_path=guideline, created_at=CREATED
            )
    assert marker.read_text() == "fabricated-existing"


class Scripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = []
        self.current = None
        self.ids = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if "id" in values:
            self.ids.append(values["id"])
        if tag == "script":
            self.current = {"attrs": values, "text": ""}

    def handle_data(self, data):
        if self.current is not None:
            self.current["text"] += data

    def handle_endtag(self, tag):
        if tag == "script" and self.current is not None:
            self.scripts.append(self.current)
            self.current = None


def test_offline_form_escapes_source_and_exports_valid_explicit_submissions(
    release, protocol, tmp_path
):
    root, report = release
    _, packets = load_calibration_release(
        root, protocol, expected_manifest_sha256=report["manifest_sha256"]
    )
    display = tuple(
        DisplayRecord.model_validate_json(json.dumps(row))
        for row in json.loads((root / "reviewer-01/evidence.json").read_bytes())
    )
    poisoned = json.loads(display[0].model_dump_json())
    name = next(item for item in poisoned["evidence"] if item["reference"]["field"] == "raw.name")
    name["value"] = (
        "</script><script>globalThis.PRIVATE_XSS=true</script><img src=x onerror=alert(1)>"
    )
    display = (DisplayRecord.model_validate_json(json.dumps(poisoned)), *display[1:])
    markup = render_review_form(packets[0], display)
    parser = Scripts()
    parser.feed(markup)
    assert len(parser.scripts) == 2
    assert "</script>" not in parser.scripts[0]["text"]
    payload = json.loads(parser.scripts[0]["text"])
    assert payload["records"][0]["evidence"] == poisoned["evidence"]
    assert parser.scripts[1]["text"] == SCRIPT
    assert "sha256-" in markup and "fetch(" not in SCRIPT
    fixture = tmp_path / "ui-fixture.json"
    fixture.write_text(json.dumps({"payload": payload, "ids": parser.ids}), encoding="utf-8")
    script = tmp_path / "review-form.js"
    script.write_text(SCRIPT, encoding="utf-8")
    executable = shutil.which("node")
    if executable is None:
        pytest.skip("Node is required to verify offline form behavior")
    harness = Path(__file__).with_name("review_form_harness.cjs")
    child = subprocess.run(
        [executable, str(harness), str(fixture), str(script)],
        capture_output=True,
        check=False,
        timeout=20,
    )
    assert child.returncode == 0, child.stderr.decode(errors="replace")
    exported = json.loads(child.stdout)
    submission = ReviewSubmission.model_validate_json(json.dumps(exported))
    validate_submission(packets[0], submission)
    assert len(submission.judgments) == 2
    assert submission.judgments[0].label == "match"
    assert submission.judgments[1].label == "unknown"


def test_cli_preparation_verification_and_resumable_store_bootstrap(source, protocol, tmp_path):
    snapshot, run, guideline = source
    config = tmp_path / "fabricated-protocol.json"
    config.write_text(protocol.model_dump_json(), encoding="utf-8")
    output = tmp_path / "fabricated-packet-release"
    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "prepare-calibration",
            "--snapshot-dir",
            str(snapshot),
            "--run-dir",
            str(run),
            "--output",
            str(output),
            "--protocol",
            str(config),
            "--guideline",
            str(guideline),
        ],
    )
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["sample_pairs"] == 4 and report["labels_created"] == 0
    arguments = [
        "--release-dir",
        str(output),
        "--expected-manifest",
        report["manifest_sha256"],
        "--protocol",
        str(config),
    ]
    inspection = runner.invoke(app, ["inspect-calibration", *arguments])
    assert inspection.exit_code == 0, inspection.output
    assert json.loads(inspection.output)["status"] == "PASS"
    store = tmp_path / "fabricated-review-store"
    for _ in range(2):
        initialized = runner.invoke(
            app, ["init-calibration-store", *arguments, "--store-dir", str(store)]
        )
        assert initialized.exit_code == 0, initialized.output
        assert json.loads(initialized.output)["tasks"] == 4
        assert json.loads(initialized.output)["revisions"] == 0
    forbidden = runner.invoke(
        app, ["init-calibration-store", *arguments, "--store-dir", str(output / "store")]
    )
    assert forbidden.exit_code == 1 and not (output / "store").exists()
    assert "fabricated-record" not in result.output + inspection.output + initialized.output


def test_cli_rejects_invalid_approval_without_raw_output(source, tmp_path):
    snapshot, run, guideline = source
    config = tmp_path / "fabricated-invalid-protocol.json"
    config.write_text('{"PRIVATE_COMPANY":"PRIVATE_CONTACT"}', encoding="utf-8")
    result = CliRunner().invoke(
        app,
        [
            "prepare-calibration",
            "--snapshot-dir",
            str(snapshot),
            "--run-dir",
            str(run),
            "--output",
            str(tmp_path / "not-published"),
            "--protocol",
            str(config),
            "--guideline",
            str(guideline),
        ],
    )
    assert result.exit_code == 1
    assert "PRIVATE" not in result.output
