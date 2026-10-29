import json

import pytest

from entity_matching.annotation.pool_profile import PoolProfileError, profile_candidate_pool


def pair(a, b):
    return {
        "schema_version": "candidate_pair.v1",
        "pair_id": f"fabricated-{a}-{b}",
        "snapshot_id": "fabricated-pool",
        "task": "identity_matching",
        "policy_version": "fabricated-policy.v0",
        "left_entity_id": a,
        "right_entity_id": b,
        "left_scope_id": "fabricated-scope-" + a,
        "right_scope_id": "fabricated-scope-" + b,
        "left_record_sha256": "a" * 64,
        "right_record_sha256": "a" * 64,
        "label": None,
        "label_status": "unlabeled",
        "retrieval": [{"method": "fabricated-bm25", "rank": 1, "query_entity_id": a}],
    }


def write(tmp_path, rows):
    path = tmp_path / "fabricated-candidates.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def test_components_group_shared_records_without_asserting_true_identity(tmp_path):
    path = write(tmp_path, [pair("a", "b"), pair("b", "c"), pair("d", "e")])
    before = path.read_bytes()
    report = profile_candidate_pool(path)
    assert report["unique_pairs"] == 3 and report["unique_records"] == 5
    assert report["component_size_histogram"] == {2: 1, 3: 1}
    assert report["largest_component_share"] == 0.6
    assert report["identity_disjointness"] == "NOT_ESTABLISHED"
    assert report["split_status"] == "NOT_ASSIGNED"
    assert "fabricated-scope" not in json.dumps(report)
    assert path.read_bytes() == before


def test_nonidentity_candidate_edges_can_make_a_single_large_component(tmp_path):
    report = profile_candidate_pool(write(tmp_path, [pair("a", "b"), pair("b", "c")]))
    assert report["components"] == 1 and report["largest_component_share"] == 1
    assert report["label_yield"] == "NOT_ESTIMATED"


@pytest.mark.parametrize("kind", ["label", "scope", "mixed", "duplicate", "record_drift", "query"])
def test_bad_or_labeled_pool_is_rejected_without_source_values(tmp_path, kind):
    rows = [pair("a", "b"), pair("b", "c")]
    if kind == "label":
        rows[0]["label"] = "match"
    elif kind == "scope":
        rows[0]["right_scope_id"] = rows[0]["left_scope_id"]
    elif kind == "mixed":
        rows[1]["snapshot_id"] = "fabricated-different-snapshot"
    elif kind == "duplicate":
        rows[1] = rows[0]
    elif kind == "record_drift":
        rows[1]["left_record_sha256"] = "b" * 64
    else:
        rows[0]["retrieval"][0]["query_entity_id"] = "fabricated-outside"
    with pytest.raises(PoolProfileError) as error:
        profile_candidate_pool(write(tmp_path, rows))
    assert str(error.value) == "Candidate pool profile failed validation"


def test_empty_and_malformed_rows_are_rejected(tmp_path):
    path = write(tmp_path, [])
    with pytest.raises(PoolProfileError):
        profile_candidate_pool(path)
    path.write_text("fabricated-private-row", encoding="utf-8")
    with pytest.raises(PoolProfileError) as error:
        profile_candidate_pool(path)
    assert "private" not in str(error.value)


def test_arbitrary_retrieval_strings_are_not_exposed_in_report(tmp_path):
    row = pair("a", "b")
    row["retrieval"][0]["method"] = "fabricated-private-source-value"
    report = profile_candidate_pool(write(tmp_path, [row]))
    assert report["retrieval_method_counts"] == {"other": 1}
    assert "private" not in json.dumps(report)
