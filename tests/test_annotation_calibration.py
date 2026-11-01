import pytest
from review_store_fixtures import load, make_store

from entity_matching.annotation.calibration import calibration_report


def test_confusion_unknown_and_cohen_kappa_against_hand_calculation(tmp_path):
    root = tmp_path / "fabricated-calibration"
    first, second = make_store(root, count=6)
    load(root, first, ["match", "match", "non_match", "non_match", "unknown", "unknown"])
    load(root, second, ["match", "non_match", "non_match", "unknown", "unknown", "match"])
    report = calibration_report(root)
    assert report["confusion_matrix"] == [[1, 1, 0], [0, 1, 1], [1, 0, 1]]
    assert report["raw_agreement"] == 0.5
    assert report["expected_agreement"] == pytest.approx(1 / 3)
    assert report["cohen_kappa"] == 0.25
    assert report["paired_tasks"] == 6 and report["disagreements"] == 3
    assert report["label_quality"] == "NOT_EVALUATED"
    assert report["reviewer_timing"] == "NOT_RECORDED"


def test_missing_is_not_unknown_and_unpaired_judgments_are_reported(tmp_path):
    root = tmp_path / "fabricated-missing"
    first, second = make_store(root, count=3)
    load(root, first, ["unknown", "match"])
    load(root, second, ["unknown"])
    report = calibration_report(root)
    assert report["expected_tasks"] == 3 and report["paired_tasks"] == 1
    assert report["missing"] == {
        "both_missing": 1,
        "only_first_missing": 0,
        "only_second_missing": 1,
    }
    assert report["confusion_matrix"] == [[0, 0, 0], [0, 0, 0], [0, 0, 1]]
    assert report["reviewer_counts"][0] == {"match": 1, "non_match": 0, "unknown": 1}
    assert report["cohen_kappa"] is None
    assert report["kappa_not_estimable_reason"] == "degenerate_marginals"


@pytest.mark.parametrize("label", ["match", "non_match", "unknown"])
def test_perfect_constant_agreement_does_not_fabricate_a_kappa(tmp_path, label):
    root = tmp_path / "fabricated-constant"
    packets = make_store(root)
    for packet in packets:
        load(root, packet, [label, label])
    report = calibration_report(root)
    assert report["raw_agreement"] == 1.0
    assert report["cohen_kappa"] is None and report["kappa_status"] == "NOT_ESTIMABLE"


def test_empty_paired_sample_is_not_estimable(tmp_path):
    root = tmp_path / "fabricated-empty"
    make_store(root)
    report = calibration_report(root)
    assert report["paired_tasks"] == 0 and report["raw_agreement"] is None
    assert (
        report["cohen_kappa"] is None
        and report["kappa_not_estimable_reason"] == "no_paired_judgments"
    )


def test_negative_kappa_is_retained(tmp_path):
    root = tmp_path / "fabricated-opposite"
    first, second = make_store(root)
    load(root, first, ["match", "non_match"])
    load(root, second, ["non_match", "match"])
    assert calibration_report(root)["cohen_kappa"] == -1.0


def test_corrections_never_rewrite_initial_calibration_agreement(tmp_path):
    root = tmp_path / "fabricated-correction"
    first, second = make_store(root)
    load(root, first, ["match", "non_match"])
    load(root, second, ["non_match", "match"])
    before = calibration_report(root)
    load(root, second, ["match", "non_match"], minute=11)
    assert calibration_report(root) == before
