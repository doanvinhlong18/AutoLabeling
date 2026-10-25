import hashlib
import json
import random

import pytest
from pydantic import ValidationError

from entity_matching.lexical.contracts import LexicalExperimentLock
from entity_matching.lexical.evaluation import (
    EvaluationReport,
    RankedCandidate,
    RankedQuery,
    RankingSet,
    evaluate_development_rankings,
)

QUERY_SCOPE = "fabricated-scope-query"
TARGET_SCOPE = "fabricated-scope-target"
FILLER_SCOPE = "fabricated-scope-filler"
SNAPSHOT = {
    "snapshot_schema": "baseline_snapshot.v1",
    "snapshot_status": "complete",
    "snapshot_id": "fabricated-snapshot",
    "manifest_sha256": "a" * 64,
    "catalog_sha256": "b" * 64,
    "query_selection_sha256": "c" * 64,
}
POLICY_SHA = "d" * 64


def reference(entity_id, scope_id):
    return {
        "entity_id": entity_id,
        "scope_id": scope_id,
        "record_sha256": hashlib.sha256(entity_id.encode()).hexdigest(),
    }


def judgment(query_id, target_id, label):
    return {
        "query": reference(query_id, QUERY_SCOPE),
        "target": reference(target_id, TARGET_SCOPE),
        "label": label,
        "review": {
            "reviewer_id": "fabricated-reviewer",
            "review_reference": "fabricated-review",
            "reviewed_at": "2026-10-23T10:00:00+07:00",
        },
    }


def gold_payload(judgments):
    return {
        "schema_version": "lexical_development_gold.v1",
        "purpose": "development",
        "origin": "human_review",
        "gold_id": "fabricated-development-set",
        "source_snapshot": dict(SNAPSHOT),
        "policy": {
            "policy_version": "fabricated.approved.v1",
            "policy_sha256": POLICY_SHA,
            "domain": "material_goods",
            "task_type": "identity_matching",
            "identity_level": "sellable_sku",
            "provisional": False,
            "approved_by": "fabricated-policy-reviewer",
            "approval_reference": "fabricated-policy-review",
        },
        "judgments": judgments,
    }


def encode(payload):
    return json.dumps(payload).encode()


@pytest.fixture
def lock():
    return LexicalExperimentLock.model_validate(
        {
            "schema_version": "catalog_lexical_lock.v1",
            "source_snapshot": dict(SNAPSHOT),
            "config_sha256": "1" * 64,
            "code_sha256": "2" * 64,
            "policy_version": "fabricated.approved.v1",
            "policy_sha256": POLICY_SHA,
        }
    )


def ranked_query(query_id, length, placements, scope_id=QUERY_SCOPE):
    candidates = []
    for rank in range(1, length + 1):
        if rank in placements:
            candidates.append(RankedCandidate(entity_id=placements[rank], scope_id=TARGET_SCOPE))
        else:
            filler = f"{query_id}-filler-{rank}"
            candidates.append(RankedCandidate(entity_id=filler, scope_id=FILLER_SCOPE))
    return RankedQuery(entity_id=query_id, scope_id=scope_id, candidates=candidates)


def standard_gold():
    return [
        judgment("query-one", "target-a", "match"),
        judgment("query-one", "target-b", "match"),
        judgment("query-two", "target-c", "match"),
        judgment("query-two", "target-n", "non_match"),
        judgment("query-two", "target-u", "unknown"),
        judgment("query-three", "target-d", "unknown"),
        judgment("query-three", "target-e", "non_match"),
    ]


def standard_rankings(first_positive_rank=10):
    return RankingSet(
        method="fabricated-method",
        queries=[
            ranked_query("query-one", 30, {first_positive_rank: "target-a", 20: "target-b"}),
            ranked_query("query-two", 25, {1: "target-n", 2: "target-u", 21: "target-c"}),
            ranked_query("query-three", 5, {1: "target-d", 2: "target-e"}),
        ],
    )


def metrics_by_k(report):
    return {metric.k: metric for metric in report.metrics}


def evaluate(lock, gold=None, rankings=None):
    payload = encode(gold_payload(standard_gold())) if gold is None else gold
    return evaluate_development_rankings(payload, rankings or standard_rankings(), lock)


def test_metrics_match_hand_calculation(lock):
    report = evaluate(lock)

    assert report.status == "COMPLETED"
    assert report.reason is None
    assert report.queries_evaluated == 2
    assert report.queries_without_approved_positive == 1
    assert report.approved_positive_pairs == 3
    assert report.non_match_pairs == 2
    assert report.unknown_pairs == 2
    assert report.scope_statement == "approved_positives_only_not_corpus_wide_recall"
    by_k = metrics_by_k(report)
    assert sorted(by_k) == [10, 20, 50]
    expected = {
        10: (1, 0.5, 1, 1 / 3, 0.25),
        20: (1, 0.5, 2, 2 / 3, 0.5),
        50: (2, 1.0, 3, 1.0, 1.0),
    }
    for k, (hit_queries, hit_rate, retrieved, micro, macro) in expected.items():
        metric = by_k[k]
        assert metric.queries_with_positive_retrieved == hit_queries
        assert metric.query_hit_rate == pytest.approx(hit_rate)
        assert metric.positives_retrieved == retrieved
        assert metric.micro_recall == pytest.approx(micro)
        assert metric.macro_recall == pytest.approx(macro)


def test_coverage_reports_judged_and_unjudged_candidates(lock):
    by_k = metrics_by_k(evaluate(lock))

    coverage = by_k[10].coverage
    assert coverage.candidates == 10 + 10
    assert coverage.judged_match == 1
    assert coverage.judged_non_match == 1
    assert coverage.judged_unknown == 1
    assert coverage.unjudged == 17
    assert by_k[50].coverage.candidates == 55
    assert by_k[50].coverage.judged_match == 3
    assert by_k[50].coverage.unjudged == 55 - 3 - 1 - 1


def test_ranking_position_changes_prefix_metrics(lock):
    by_k = metrics_by_k(evaluate(lock, rankings=standard_rankings(first_positive_rank=11)))

    assert by_k[10].positives_retrieved == 0
    assert by_k[10].query_hit_rate == 0
    assert by_k[20].positives_retrieved == 2


def test_unknown_and_non_match_do_not_change_recall(lock):
    matches_only = [item for item in standard_gold() if item["label"] == "match"]

    baseline = evaluate(lock, gold=encode(gold_payload(matches_only)))
    with_extras = evaluate(lock)

    assert [metric.model_dump(exclude={"coverage"}) for metric in baseline.metrics] == [
        metric.model_dump(exclude={"coverage"}) for metric in with_extras.metrics
    ]
    assert baseline.unknown_pairs == 0
    assert with_extras.unknown_pairs == 2


@pytest.mark.parametrize("labels", [("unknown", "unknown"), ("non_match", "unknown")])
def test_no_approved_positive_is_not_run_without_zero_metrics(lock, labels):
    judgments = [
        judgment("query-one", "target-a", labels[0]),
        judgment("query-two", "target-c", labels[1]),
    ]

    report = evaluate(lock, gold=encode(gold_payload(judgments)))

    assert report.status == "NOT_RUN"
    assert report.reason == "no_approved_positives"
    assert report.metrics is None
    assert report.queries_evaluated is None


def test_missing_gold_is_not_run(lock):
    report = evaluate_development_rankings(None, standard_rankings(), lock)

    assert report.status == "NOT_RUN"
    assert report.reason == "gold_missing"
    assert report.metrics is None
    assert report.method == "fabricated-method"


def mutate(mutator):
    payload = gold_payload(standard_gold())
    mutator(payload)
    return encode(payload)


def make_heldout(payload):
    payload["purpose"] = "held_out"


def make_test_purpose(payload):
    payload["purpose"] = "test"


def make_provisional(payload):
    payload["policy"]["provisional"] = True


def make_same_company(payload):
    payload["judgments"][0]["target"]["scope_id"] = QUERY_SCOPE


def make_conflict(payload):
    payload["judgments"].append(
        {
            **judgment("query-one", "target-a", "match"),
            "query": reference("target-a", TARGET_SCOPE),
            "target": reference("query-one", QUERY_SCOPE),
            "label": "non_match",
        }
    )


def make_empty(payload):
    payload["judgments"] = []


def make_row_leak(payload):
    payload["judgments"][0]["raw_row"] = {"name": "fabricated"}


@pytest.mark.parametrize(
    "mutator",
    [
        make_heldout,
        make_test_purpose,
        make_provisional,
        make_same_company,
        make_conflict,
        make_empty,
        make_row_leak,
    ],
)
def test_invalid_gold_is_not_run_not_empty_gold(lock, mutator):
    report = evaluate(lock, gold=mutate(mutator))

    assert report.status == "NOT_RUN"
    assert report.reason == "gold_invalid"
    assert report.metrics is None


@pytest.mark.parametrize("raw", [b"", b"not json", b"[]", b"{}", b"\xff\xfe"])
def test_malformed_gold_bytes_are_not_run(lock, raw):
    report = evaluate(lock, gold=raw)

    assert report.status == "NOT_RUN"
    assert report.reason == "gold_invalid"


@pytest.mark.parametrize(
    "field", ["snapshot_id", "manifest_sha256", "catalog_sha256", "query_selection_sha256"]
)
def test_source_lock_mismatch_is_not_run(lock, field):
    def change(payload):
        payload["source_snapshot"][field] = "fabricated-other" if "id" in field else "9" * 64

    report = evaluate(lock, gold=mutate(change))

    assert report.status == "NOT_RUN"
    assert report.reason == "source_mismatch"


@pytest.mark.parametrize(
    ("field", "value"),
    [("policy_version", "fabricated.other.v1"), ("policy_sha256", "8" * 64)],
)
def test_policy_mismatch_is_not_run(lock, field, value):
    def change(payload):
        payload["policy"][field] = value

    report = evaluate(lock, gold=mutate(change))

    assert report.status == "NOT_RUN"
    assert report.reason == "policy_mismatch"


def test_missing_ranking_for_positive_query_is_incomplete(lock):
    rankings = standard_rankings()

    report = evaluate(
        lock, rankings=RankingSet(method=rankings.method, queries=rankings.queries[:1])
    )

    assert report.status == "NOT_RUN"
    assert report.reason == "rankings_incomplete"
    assert report.metrics is None


def test_empty_ranking_for_positive_query_counts_as_miss(lock):
    rankings = standard_rankings()
    queries = list(rankings.queries)
    queries[1] = RankedQuery(entity_id="query-two", scope_id=QUERY_SCOPE, candidates=[])

    report = evaluate(lock, rankings=RankingSet(method=rankings.method, queries=queries))

    assert report.status == "COMPLETED"
    assert metrics_by_k(report)[50].positives_retrieved == 2


def test_query_scope_disagreement_is_not_run(lock):
    rankings = standard_rankings()
    queries = list(rankings.queries)
    queries[0] = ranked_query(
        "query-one", 30, {10: "target-a", 20: "target-b"}, scope_id="fabricated-scope-other"
    )

    report = evaluate(lock, rankings=RankingSet(method=rankings.method, queries=queries))

    assert report.status == "NOT_RUN"
    assert report.reason == "rankings_inconsistent"


def test_candidate_scope_disagreement_is_not_run(lock):
    rankings = standard_rankings()
    queries = list(rankings.queries)
    candidates = list(queries[0].candidates)
    candidates[9] = RankedCandidate(entity_id="target-a", scope_id="fabricated-scope-other")
    queries[0] = RankedQuery(entity_id="query-one", scope_id=QUERY_SCOPE, candidates=candidates)

    report = evaluate(lock, rankings=RankingSet(method=rankings.method, queries=queries))

    assert report.reason == "rankings_inconsistent"


def test_judgment_order_does_not_change_report(lock):
    shuffled = standard_gold()
    random.Random(7).shuffle(shuffled)

    assert evaluate(lock) == evaluate(lock, gold=encode(gold_payload(shuffled)))


def test_extra_ranking_queries_without_gold_are_ignored(lock):
    rankings = standard_rankings()
    extra = ranked_query("query-unjudged", 10, {1: "target-z"})

    report = evaluate(
        lock, rankings=RankingSet(method=rankings.method, queries=[*rankings.queries, extra])
    )

    assert report.queries_evaluated == 2
    assert metrics_by_k(report)[10].coverage.candidates == 20


def test_ranking_contract_rejects_invalid_candidate_lists():
    with pytest.raises(ValidationError):
        RankedQuery(
            entity_id="query-one",
            scope_id=QUERY_SCOPE,
            candidates=[RankedCandidate(entity_id="query-one", scope_id=TARGET_SCOPE)],
        )
    with pytest.raises(ValidationError):
        RankedQuery(
            entity_id="query-one",
            scope_id=QUERY_SCOPE,
            candidates=[RankedCandidate(entity_id="target-a", scope_id=QUERY_SCOPE)],
        )
    duplicate = RankedCandidate(entity_id="target-a", scope_id=TARGET_SCOPE)
    with pytest.raises(ValidationError):
        RankedQuery(entity_id="query-one", scope_id=QUERY_SCOPE, candidates=[duplicate, duplicate])
    with pytest.raises(ValidationError):
        ranked_query("query-one", 51, {})
    first = ranked_query("query-one", 1, {})
    with pytest.raises(ValidationError):
        RankingSet(method="fabricated-method", queries=[first, first])


def test_report_contract_rejects_inconsistent_status():
    with pytest.raises(ValidationError):
        EvaluationReport(status="NOT_RUN")
    with pytest.raises(ValidationError):
        EvaluationReport(status="COMPLETED")
    with pytest.raises(ValidationError):
        EvaluationReport(status="NOT_RUN", reason="gold_missing", metrics=[])


def test_reports_do_not_expose_record_identifiers(lock):
    completed = evaluate(lock)
    not_run = evaluate(lock, gold=b"not json fabricated-secret")

    for report in (completed, not_run):
        text = report.model_dump_json()
        for forbidden in ("query-", "target-", "filler", "fabricated-scope", "fabricated-secret"):
            assert forbidden not in text
