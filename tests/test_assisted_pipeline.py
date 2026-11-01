import html
import json
import re
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest
from assisted_fixtures import decision, fake_config, fake_input, final
from typer.testing import CliRunner

from entity_matching.annotation.assisted_contracts import (
    AssistedError,
    AssistedHumanReview,
    AssistedSubmission,
    checked,
    validate_assisted_submission,
)
from entity_matching.annotation.assisted_form import SCRIPT, render_assisted_form
from entity_matching.annotation.contracts import HumanJudgment, contract_sha256
from entity_matching.annotation.legacy.assisted_demo import fabricated_demo, fabricated_inputs
from entity_matching.annotation.legacy.assisted_evaluation import (
    AssistedReference,
    ReferenceJudgment,
    evaluate_assisted,
)
from entity_matching.annotation.legacy.assisted_human import compare_assisted_reviews
from entity_matching.annotation.legacy.assisted_io import (
    AssistedBatch,
    load_assisted_run,
    publish_assisted_run,
)
from entity_matching.annotation.legacy.assisted_runtime import run_assisted_pair
from entity_matching.annotation.model_provider import ProviderError, ScriptedProvider
from entity_matching.catalog.source import digest_file
from entity_matching.cli import app

CASES = Path(__file__).parent / "fixtures/annotation_calibration_cases.json"


@pytest.fixture
def demo(tmp_path):
    output = tmp_path / "fabricated-demo"
    report = fabricated_demo(output, CASES)
    loaded = load_assisted_run(output, expected_manifest_sha256=report["manifest_sha256"])
    return output, report, loaded


def human_submission(packet, labels=None):
    reviews = []
    for index, (item, result) in enumerate(zip(packet.inputs, packet.results, strict=True)):
        label = labels[index] if labels else result.agent.label
        reviews.append(
            AssistedHumanReview(
                result_sha256=contract_sha256(result),
                judgment=HumanJudgment(
                    task_id=item.task.task_id,
                    label=label,
                    reason_codes=(
                        {
                            "match": "identity_supported",
                            "non_match": "identity_conflict",
                            "unknown": "insufficient_evidence",
                        }[label],
                    ),
                    evidence_ids=tuple(
                        p.reference.evidence_id
                        for p in item.evidence
                        if p.reference.field == "raw.name"
                    ),
                ),
            )
        )
    return AssistedSubmission(
        packet_sha256=contract_sha256(packet),
        reviewer_id=packet.reviewer_id,
        submitted_at=packet.created_at + timedelta(minutes=5),
        reviews=tuple(reviews),
    )


def test_fabricated_e2e_has_benefits_and_harms_not_business_quality(demo):
    output, report, (batch, config, results, packets, metrics) = demo
    assert report["input_pairs"] == 20 and report["review_ready"] == 20
    assert report["model_calls"] == 45 and report["tool_calls"] == 5
    assert metrics["quality_status"] == "SOFTWARE_FIXTURE_ONLY"
    assert metrics["gold_release"] == "NOT_APPROVED"
    assert metrics["agent_correction_effect"]["wrong_to_correct"] == 2
    assert metrics["agent_correction_effect"]["correct_to_wrong"] == 2
    assert len(packets) == 2 and packets[0].reviewer_id != packets[1].reviewer_id
    assert not (output.with_name(output.name + ".lock")).exists()
    assert all(r.config_sha256 == contract_sha256(config) for r in results)
    assert "expected_label" not in batch.model_dump_json()


@pytest.mark.parametrize(
    "name",
    [
        "inputs.json",
        "results.json",
        "config.json",
        "report.json",
        "reviewer-01.html",
        "reviewer-02.json",
    ],
)
def test_tamper_refused(demo, name):
    output, report, _ = demo
    (output / name).write_bytes((output / name).read_bytes() + b" ")
    with pytest.raises(AssistedError, match="integrity"):
        load_assisted_run(output, expected_manifest_sha256=report["manifest_sha256"])


def test_wrong_manifest_and_partial_refused(demo):
    output, _, _ = demo
    with pytest.raises(AssistedError):
        load_assisted_run(output, expected_manifest_sha256="0" * 64)
    partial = output.with_name(output.name + ".partial")
    output.rename(partial)
    with pytest.raises(AssistedError):
        load_assisted_run(
            partial, expected_manifest_sha256=digest_file(partial / "manifest.json")["sha256"]
        )


def test_no_overwrite_or_lock_stealing(demo, tmp_path):
    output, _report, (batch, config, _, _, _) = demo
    before = digest_file(output / "manifest.json")
    with pytest.raises(AssistedError):
        publish_assisted_run(output, batch, config, ScriptedProvider([]))
    assert digest_file(output / "manifest.json") == before
    other = tmp_path / "locked"
    lock = other.with_name("locked.lock")
    lock.write_text("another-owner")
    with pytest.raises(AssistedError):
        publish_assisted_run(other, batch, config, ScriptedProvider([]))
    assert lock.read_text() == "another-owner"


def test_real_submissions_require_two_reviewers_and_exact_exposure(demo):
    _, _, (_, _, _, packets, _) = demo
    first, second = [human_submission(p) for p in packets]
    validate_assisted_submission(packets[0], first)
    report = compare_assisted_reviews(packets, (second, first))
    assert report["agreements"] == 20 and report["gold_release"] == "NOT_APPROVED"
    alignment = report["consensus_alignment"]
    assert alignment["metrics"] is None
    assert alignment["quality_status"] == "ASSISTED_ALIGNMENT_NOT_INDEPENDENT_ACCURACY"
    with pytest.raises(AssistedError):
        compare_assisted_reviews(packets, (first, first))
    bad = first.model_copy(
        update={"reviews": (first.reviews[0].model_copy(update={"result_sha256": "0" * 64}),)}
    )
    with pytest.raises(AssistedError):
        validate_assisted_submission(packets[0], bad)


def test_disagreement_unknown_and_missing_stay_separate(demo):
    _, _, (_, _, _, packets, _) = demo
    first = human_submission(packets[0])
    labels = [r.judgment.label for r in first.reviews]
    labels[0] = "unknown" if labels[0] != "unknown" else "match"
    second = human_submission(packets[1], labels)
    second = second.model_copy(update={"reviews": second.reviews[:-1]})
    report = compare_assisted_reviews(packets, (first, second))
    assert report["missing_tasks"] == 1 and report["disagreements"] == 1
    assert report["adjudication_required"] == 1 and report["paired_tasks"] == 19


def test_duplicate_submission_tasks_and_wrong_reviewer_refused(demo):
    _, _, (_, _, _, packets, _) = demo
    submission = human_submission(packets[0])
    with pytest.raises(AssistedError):
        validate_assisted_submission(
            packets[0],
            submission.model_copy(
                update={"reviews": (submission.reviews[0], submission.reviews[0])}
            ),
        )
    with pytest.raises(AssistedError):
        validate_assisted_submission(packets[1], submission)


def test_no_reference_no_accuracy_and_failures_not_negatives():
    item = fake_input()
    result = run_assisted_pair(item, fake_config(), ScriptedProvider([ProviderError("private")]))
    report = evaluate_assisted([item], [result])
    assert report["metrics"] is None and report["failed"] == 1
    assert (
        report["agent_label_counts"] == {}
        and report["estimated_cost_usd_at_configured_rates"] is None
    )
    ref = AssistedReference(
        purpose="development",
        origin="fabricated_expected",
        context_sha256=contract_sha256(item.context),
        provenance_reference="fabricated",
        judgments=(ReferenceJudgment(input_sha256=contract_sha256(item), label="match"),),
    )
    score = evaluate_assisted([item], [result], reference=ref)["metrics"]["after_agent"]
    assert score["missing_predictions"] == 1 and score["recall_match"] == 0
    assert score["coverage_on_resolved_reference"] == 0 and score["precision_match"] is None


def test_reference_omission_not_silently_total_population(demo):
    _, _, (batch, _, results, _, _) = demo
    ref = AssistedReference(
        purpose="development",
        origin="independent_blind_adjudication",
        context_sha256=contract_sha256(batch.inputs[0].context),
        provenance_reference="fabricated-reference-attestation",
        judgments=(
            ReferenceJudgment(input_sha256=contract_sha256(batch.inputs[0]), label="match"),
        ),
    )
    report = evaluate_assisted(batch.inputs, results, reference=ref)
    assert report["unreferenced_input_pairs"] == 19
    assert report["metrics"]["after_agent"]["reference_pairs"] == 1


def test_reference_drift_and_input_mismatch_refused(demo):
    _, _, (batch, _, results, _, _) = demo
    with pytest.raises(AssistedError):
        evaluate_assisted(batch.inputs, results[::-1])
    ref = AssistedReference(
        purpose="development",
        origin="fabricated_expected",
        context_sha256="0" * 64,
        provenance_reference="fabricated",
        judgments=(ReferenceJudgment(input_sha256="0" * 64, label="match"),),
    )
    with pytest.raises(AssistedError):
        evaluate_assisted(batch.inputs, results, reference=ref)


def test_empty_or_inconsistent_batches_fail_before_provider(tmp_path):
    item = fake_input()
    with pytest.raises(ValueError):
        checked(AssistedBatch(inputs=(item, item)))
    provider = ScriptedProvider([decision(), final()])
    with pytest.raises(AssistedError):
        publish_assisted_run(
            tmp_path / "wrong",
            AssistedBatch(inputs=(item,)),
            fake_config(),
            provider,
            reviewers=("same", "same"),
        )
    assert provider.requests == []


def test_budget_stop_keeps_checkpoint_and_no_complete_output(tmp_path):
    cases = json.loads(CASES.read_bytes())["cases"][:2]
    batch = AssistedBatch(inputs=fabricated_inputs(cases))
    provider = ScriptedProvider([decision(), final()])
    with pytest.raises(AssistedError):
        publish_assisted_run(
            tmp_path / "bounded", batch, fake_config(max_run_cost_usd="0.00001"), provider
        )
    assert not provider.requests
    assert (tmp_path / "bounded.partial").exists()
    assert not (tmp_path / "bounded").exists()


def test_form_is_explicit_escaped_and_has_no_other_reviewer_or_network(demo):
    output, _, (_, _, _, packets, _) = demo
    page = (output / "reviewer-01.html").read_text(encoding="utf-8")
    assert packets[1].reviewer_id not in page
    assert "Nhãn máy" in page and 'aria-pressed="false"' in page
    assert "fetch(" not in page and "XMLHttpRequest" not in page
    assert "default-src 'none'" in html.unescape(page)
    payload = json.loads(re.search(r'id="payload">(.*?)</script>', page, re.DOTALL)[1])
    assert payload["packet_sha256"] == contract_sha256(packets[0])


def test_cli_demo_report_compare_and_privacy(tmp_path):
    runner = CliRunner()
    output = tmp_path / "cli-demo"
    run = runner.invoke(app, ["assisted-demo", "--output", str(output)])
    assert run.exit_code == 0, run.output
    summary = json.loads(run.stdout)
    args = ["--run-dir", str(output), "--expected-manifest", summary["manifest_sha256"]]
    report = runner.invoke(app, ["evaluate-assisted", *args])
    assert report.exit_code == 0 and "SOFTWARE_FIXTURE_ONLY" in report.output
    _, _, _, packets, _ = load_assisted_run(
        output, expected_manifest_sha256=summary["manifest_sha256"]
    )
    paths = []
    for i, packet in enumerate(packets):
        path = tmp_path / f"human-{i}.json"
        path.write_text(human_submission(packet).model_dump_json(), encoding="utf-8")
        paths.append(path)
    compared = runner.invoke(
        app,
        ["compare-assisted-reviews", *args, "--first", str(paths[0]), "--second", str(paths[1])],
    )
    assert compared.exit_code == 0 and json.loads(compared.stdout)["agreements"] == 20
    bad = runner.invoke(
        app, ["evaluate-assisted", "--run-dir", str(output), "--expected-manifest", "0" * 64]
    )
    assert bad.exit_code == 1 and "Fabricated pen" not in bad.output


def test_assisted_form_node_download_roundtrip_and_replay(demo, tmp_path):
    output, _, (_, _, _, packets, _) = demo
    node = shutil.which("node")
    assert node, "Node.js is required for the offline form behavior test"
    page = (output / "reviewer-01.html").read_text(encoding="utf-8")
    data = re.search(r'id="payload">(.*?)</script>', page, re.DOTALL)[1]
    payload, program = tmp_path / "payload.json", tmp_path / "form.js"
    payload.write_text(data, encoding="utf-8")
    program.write_text(SCRIPT, encoding="utf-8")
    run = subprocess.run(
        [
            node,
            str(Path(__file__).with_name("assisted_form_harness.cjs")),
            str(payload),
            str(program),
        ],
        capture_output=True,
        check=False,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert run.returncode == 0, run.stderr
    submission = AssistedSubmission.model_validate_json(run.stdout)
    validate_assisted_submission(packets[0], submission)
    assert len(submission.reviews) == 2


def test_untrusted_names_and_machine_explanation_are_html_safe(demo):
    _, _, (_, _, _, packets, _) = demo
    packet = packets[0]
    item = packet.inputs[0]
    proof = item.evidence[0].model_copy(
        update={"value": "</script><script>window.PWNED=1</script>"}
    )
    changed = item.model_copy(update={"evidence": (proof, *item.evidence[1:])})
    aliases = [key for key, p in changed.aliases().items() if p.reference.field == "raw.name"]
    proposal = decision(evidence_ids=aliases)
    result = run_assisted_pair(
        changed, fake_config(), ScriptedProvider([proposal, final() | {"decision": proposal}])
    )
    packet = packet.model_copy(update={"inputs": (changed,), "results": (result,)})
    page = render_assisted_form(packet)
    assert "</script><script>window.PWNED=1" not in page
    assert r"\u003c/script\u003e" in page
    assert ".innerHTML" not in SCRIPT


@pytest.mark.parametrize(
    "path", ["../secret.json", "/absolute.json", "C:/private.json", "nested/extra.json"]
)
def test_manifest_cannot_expand_artifact_paths_even_with_new_anchor(demo, path):
    output, _, _ = demo
    manifest = output / "manifest.json"
    payload = json.loads(manifest.read_bytes())
    payload["artifacts"][path] = {"sha256": "0" * 64, "bytes": 0}
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(AssistedError):
        load_assisted_run(output, expected_manifest_sha256=digest_file(manifest)["sha256"])
