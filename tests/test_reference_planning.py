import json
from collections import Counter

import pytest

from entity_matching.annotation.contracts import PairReference, VersionedReference
from entity_matching.annotation.evidence_contracts import text_sha256
from entity_matching.annotation.reference_planning import (
    AdditionalExposureExclusions,
    ReferencePlanningConfig,
    inspect_reference_draft,
    plan_blind_reference,
)
from entity_matching.annotation.reference_planning_io import (
    prepare_reference_draft,
    verify_reference_draft,
)
from entity_matching.annotation.reserved_sampling import ReservedFrame, plan_reserved_frame
from entity_matching.annotation.sampling import (
    FramePair,
    GroupingLink,
    SamplingConfig,
    SamplingError,
)
from entity_matching.lexical.contracts import ScopedRecordReference


@pytest.fixture(scope="module")
def source():
    values = []
    for i in range(1000):
        refs = tuple(
            ScopedRecordReference(
                entity_id=f"fabricated-{i:04d}-{side}",
                scope_id="fabricated-scope-" + side,
                record_sha256=text_sha256(f"fabricated-{i}-{side}"),
            )
            for side in ("a", "b")
        )
        values.append(
            FramePair(
                pair=PairReference(
                    pair_id=f"fabricated-pair-{i:04d}",
                    candidate_snapshot_id="fabricated-snapshot",
                    retrieval_policy_version="fabricated-retrieval.v1",
                    left=refs[0],
                    right=refs[1],
                ),
                stratum="fabricated-stratum-" + str(i % 3),
            )
        )
    frame = ReservedFrame(
        candidate_snapshot_id="fabricated-snapshot",
        retrieval_policy_version="fabricated-retrieval.v1",
        pairs=tuple(values),
        development_reservations=(values[0].pair.left,),
        reservation_source=VersionedReference(version="fabricated-prior.v1", sha256="d" * 64),
    )
    sampling = SamplingConfig(
        version="fabricated-partition.v1",
        seed=42,
        train_pairs=1,
        development_pairs=1,
        held_out_pairs=1,
        train_weight=1,
        development_weight=8,
        held_out_weight=1,
        grouping="candidate_components_plus_source_links.v1",
        allocation="proportional_strata_largest_remainder.v1",
    )
    plan = plan_reserved_frame(frame, sampling)
    config = ReferencePlanningConfig(version="fabricated-reference.v1", sample_pairs=300, seed=42)
    return frame, plan, sampling, config


def test_300_new_pairs_stay_development_exclude_reservations_and_reconcile_probabilities(source):
    frame, plan, _, _ = source
    draft = plan_blind_reference(*source)
    report = inspect_reference_draft(draft, *source)
    assert report["selected_pairs"] == 300 and report["gold_pairs"] == 0
    assert report["status"] == "PASS_PLANNING_ONLY"
    purposes = {a.pair.pair.pair_id: a.purpose for a in plan.assignments}
    assert {purposes[s.pair.pair.pair_id] for s in draft.selected} == {"development"}
    assert frame.pairs[0].pair.pair_id not in {s.pair.pair.pair_id for s in draft.selected}
    assert len({s.pair.pair.pair_id for s in draft.selected}) == 300
    sampled = Counter(s.pair.stratum for s in draft.selected)
    for stratum in draft.strata:
        assert stratum.sample_size == sampled[stratum.stratum]
        assert 0 <= stratum.sample_size <= stratum.population
    for selected in draft.selected:
        assert selected.stratum_sample_size == sampled[selected.pair.stratum]
        assert selected.stratum_population > 0  # Conditional inclusion probability is n/N.
    assert len([a for a in plan.assignments if a.selected and a.purpose == "development"]) == 1
    assert draft.eligible_pairs > 300  # New sample uses eligible population, not old selected flag.
    assert "fabricated-pair" not in str(report)


def test_order_and_extra_exclusion_permutations_do_not_change_selection(source):
    frame, plan, sampling, config = source
    refs = (frame.pairs[1].pair.left, frame.pairs[2].pair.right)
    exposure = AdditionalExposureExclusions(
        source=VersionedReference(version="fabricated-exposure.v1", sha256="e" * 64), records=refs
    )
    first = plan_blind_reference(*source, additional_exclusions=exposure)
    second = plan_blind_reference(
        frame.model_copy(update={"pairs": tuple(reversed(frame.pairs))}),
        plan,
        sampling,
        config,
        additional_exclusions=exposure.model_copy(update={"records": tuple(reversed(refs))}),
    )
    assert first == second


def test_whole_linked_group_is_excluded_and_missing_grouping_links_fail_replay(source):
    frame, _, sampling, config = source
    link = GroupingLink(
        basis="parent_lineage",
        record_ids=(frame.pairs[0].pair.left.entity_id, frame.pairs[1].pair.right.entity_id),
        provenance_sha256="f" * 64,
    )
    plan = plan_reserved_frame(frame, sampling, grouping_links=(link,))
    draft = plan_blind_reference(frame, plan, sampling, config, grouping_links=(link,))
    excluded_group = next(a.group_sha256 for a in plan.assignments if a.development_reserved)
    assert all(s.group_sha256 != excluded_group for s in draft.selected)
    assert draft.excluded_development_pairs == 2
    with pytest.raises(SamplingError):
        plan_blind_reference(frame, plan, sampling, config)


@pytest.mark.parametrize("change", ["scope_id", "record_sha256", "entity_id"])
def test_exclusion_binding_errors_are_not_silently_ignored(source, change):
    frame, _, _, _ = source
    record = frame.pairs[1].pair.left.model_copy(
        update={change: "a" * 64 if change == "record_sha256" else "FABRICATED-PRIVATE-INVALID"}
    )
    exposure = AdditionalExposureExclusions(
        source=VersionedReference(version="fabricated-exposure.v1", sha256="e" * 64),
        records=(record,),
    )
    with pytest.raises(SamplingError) as error:
        plan_blind_reference(*source, additional_exclusions=exposure)
    assert "FABRICATED-PRIVATE" not in str(error.value)


def test_insufficient_capacity_blocks_without_using_train_or_held_out(source):
    _, plan, _, _ = source
    all_dev = {
        r.entity_id: r
        for a in plan.assignments
        if a.purpose == "development"
        for r in (a.pair.pair.left, a.pair.pair.right)
    }
    exposure = AdditionalExposureExclusions(
        source=VersionedReference(version="fabricated-exposure.v1", sha256="e" * 64),
        records=tuple(all_dev.values()),
    )
    with pytest.raises(SamplingError):
        plan_blind_reference(*source, additional_exclusions=exposure)


def test_modified_parent_or_reference_plan_is_rejected(source):
    frame, plan, sampling, config = source
    first = plan.assignments[0].model_copy(update={"purpose": "held_out"})
    forged = plan.model_copy(update={"assignments": (first, *plan.assignments[1:])})
    with pytest.raises(SamplingError):
        plan_blind_reference(frame, forged, sampling, config)
    draft = plan_blind_reference(*source)
    forged = draft.model_copy(update={"eligible_pairs": draft.eligible_pairs + 1})
    with pytest.raises(SamplingError):
        inspect_reference_draft(forged, *source)


def test_repeated_exclusions_and_missing_reference_are_rejected(source):
    frame, _, _, _ = source
    ref = frame.pairs[1].pair.left
    exposure = AdditionalExposureExclusions(
        source=VersionedReference(version="fabricated-exposure.v1", sha256="e" * 64),
        records=(ref, ref),
    )
    with pytest.raises(SamplingError):
        plan_blind_reference(*source, additional_exclusions=exposure)


@pytest.fixture
def source_files(source, tmp_path):
    root = tmp_path / "fabricated-inputs"
    root.mkdir()
    sources = {}
    for role, value in zip(
        ("frame", "reserved_plan", "sampling_config", "reference_config"), source, strict=True
    ):
        path = root / (role + ".json")
        path.write_text(value.model_dump_json(), encoding="utf-8")
        sources[role] = path
    return sources


def test_bundle_roundtrip_pins_replay_and_preserves_inputs(source_files, tmp_path):
    before = {key: path.read_bytes() for key, path in source_files.items()}
    root = tmp_path / "fabricated-output"
    report = prepare_reference_draft(root, source_files)
    assert report["selected_pairs"] == 300 and report["api_calls"] == 0
    verified = verify_reference_draft(
        root, source_files, expected_manifest_sha256=report["manifest_sha256"]
    )
    assert verified["draft_sha256"] == report["draft_sha256"]
    assert {key: path.read_bytes() for key, path in source_files.items()} == before
    assert "fabricated-pair" not in json.dumps(report)
    with pytest.raises(SamplingError):
        prepare_reference_draft(root, source_files)
    with pytest.raises(SamplingError):
        verify_reference_draft(root, source_files, expected_manifest_sha256="0" * 64)


@pytest.mark.parametrize("artifact", ["draft.json", "report.json", "manifest.json"])
def test_bundle_changed_artifact_is_rejected(source_files, tmp_path, artifact):
    root = tmp_path / "fabricated-output"
    report = prepare_reference_draft(root, source_files)
    file = root / artifact
    file.write_bytes(file.read_bytes() + b" ")
    with pytest.raises(SamplingError):
        verify_reference_draft(
            root, source_files, expected_manifest_sha256=report["manifest_sha256"]
        )


def test_changed_source_is_rejected_even_if_json_semantics_are_unchanged(source_files, tmp_path):
    root = tmp_path / "fabricated-output"
    report = prepare_reference_draft(root, source_files)
    file = source_files["reference_config"]
    file.write_bytes(file.read_bytes() + b" ")
    with pytest.raises(SamplingError):
        verify_reference_draft(
            root, source_files, expected_manifest_sha256=report["manifest_sha256"]
        )


def test_self_rehashed_forgery_fails_full_replay(source_files, tmp_path):
    from entity_matching.catalog.source import digest_file

    root = tmp_path / "fabricated-output"
    prepare_reference_draft(root, source_files)
    file = root / "draft.json"
    data = json.loads(file.read_bytes())
    data["eligible_pairs"] += 1
    file.write_text(json.dumps(data), encoding="utf-8")
    manifest_file = root / "manifest.json"
    manifest = json.loads(manifest_file.read_bytes())
    manifest["artifacts"]["draft.json"] = digest_file(file)
    manifest_file.write_text(json.dumps(manifest), encoding="utf-8")
    new_pin = digest_file(manifest_file)["sha256"]
    with pytest.raises(SamplingError):
        verify_reference_draft(root, source_files, expected_manifest_sha256=new_pin)


def test_cli_requires_manifest_pin_for_verification_and_sanitizes_errors(source_files, tmp_path):
    from typer.testing import CliRunner

    from entity_matching.cli import app

    root = tmp_path / "fabricated-output"
    flags = {
        "frame": "--frame",
        "reserved_plan": "--reserved-plan",
        "sampling_config": "--sampling-config",
        "reference_config": "--config",
    }
    arguments = ["plan-blind-reference", "--output", str(root)]
    for role, path in source_files.items():
        arguments.extend((flags[role], str(path)))
    result = CliRunner().invoke(app, arguments)
    assert result.exit_code == 0
    report = json.loads(result.stdout)
    verified = CliRunner().invoke(
        app, [*arguments, "--verify", "--manifest-sha256", report["manifest_sha256"]]
    )
    assert verified.exit_code == 0
    failed = CliRunner().invoke(app, [*arguments, "--verify"])
    assert failed.exit_code == 1 and "fabricated" not in failed.output


def test_output_inside_source_bundle_or_partial_is_blocked(source_files, tmp_path):
    with pytest.raises(SamplingError):
        prepare_reference_draft(source_files["frame"].parent / "nested", source_files)
    with pytest.raises(SamplingError):
        prepare_reference_draft(tmp_path / "fabricated.partial", source_files)
