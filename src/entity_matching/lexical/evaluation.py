from collections import defaultdict
from typing import Literal

from pydantic import Field, ValidationError, model_validator

from entity_matching.lexical.contracts import (
    DevelopmentGold,
    LexicalContract,
    LexicalExperimentLock,
)
from entity_matching.schemas import Nonblank

EVALUATION_KS = (10, 20, 50)
MAX_RANKED_CANDIDATES = 50

NotRunReason = Literal[
    "gold_missing",
    "gold_invalid",
    "source_mismatch",
    "policy_mismatch",
    "no_approved_positives",
    "rankings_inconsistent",
    "rankings_incomplete",
]


class RankedCandidate(LexicalContract):
    entity_id: Nonblank
    scope_id: Nonblank


class RankedQuery(LexicalContract):
    entity_id: Nonblank
    scope_id: Nonblank
    candidates: list[RankedCandidate] = Field(max_length=MAX_RANKED_CANDIDATES)

    @model_validator(mode="after")
    def check_candidates(self) -> "RankedQuery":
        seen: set[str] = set()
        for candidate in self.candidates:
            if candidate.entity_id == self.entity_id:
                raise ValueError("Self candidates are forbidden")
            if candidate.scope_id == self.scope_id:
                raise ValueError("Same-company candidates are forbidden")
            if candidate.entity_id in seen:
                raise ValueError("Duplicate candidates are forbidden")
            seen.add(candidate.entity_id)
        return self


class RankingSet(LexicalContract):
    method: Nonblank
    queries: list[RankedQuery]

    @model_validator(mode="after")
    def check_queries(self) -> "RankingSet":
        seen: set[str] = set()
        for query in self.queries:
            if query.entity_id in seen:
                raise ValueError("Duplicate ranked queries are forbidden")
            seen.add(query.entity_id)
        return self


class PrefixCoverage(LexicalContract):
    candidates: int = Field(ge=0)
    judged_match: int = Field(ge=0)
    judged_non_match: int = Field(ge=0)
    judged_unknown: int = Field(ge=0)
    unjudged: int = Field(ge=0)


class PrefixMetrics(LexicalContract):
    k: int
    queries_with_positive_retrieved: int = Field(ge=0)
    query_hit_rate: float = Field(ge=0, le=1)
    positives_retrieved: int = Field(ge=0)
    micro_recall: float = Field(ge=0, le=1)
    macro_recall: float = Field(ge=0, le=1)
    coverage: PrefixCoverage


class EvaluationReport(LexicalContract):
    schema_version: Literal["lexical_evaluation_report.v1"] = "lexical_evaluation_report.v1"
    status: Literal["COMPLETED", "NOT_RUN"]
    reason: NotRunReason | None = None
    method: str | None = None
    gold_id: str | None = None
    scope_statement: Literal["approved_positives_only_not_corpus_wide_recall"] = (
        "approved_positives_only_not_corpus_wide_recall"
    )
    queries_evaluated: int | None = None
    queries_without_approved_positive: int | None = None
    approved_positive_pairs: int | None = None
    non_match_pairs: int | None = None
    unknown_pairs: int | None = None
    metrics: list[PrefixMetrics] | None = None

    @model_validator(mode="after")
    def check_status(self) -> "EvaluationReport":
        if (self.status == "NOT_RUN") != (self.reason is not None):
            raise ValueError("NOT_RUN requires exactly one reason")
        if (self.status == "COMPLETED") != (self.metrics is not None):
            raise ValueError("Metrics are required only for completed evaluations")
        return self


def not_run(reason: NotRunReason, method: str | None = None) -> EvaluationReport:
    return EvaluationReport(status="NOT_RUN", reason=reason, method=method)


def read_development_gold(raw: bytes | None) -> tuple[DevelopmentGold | None, NotRunReason | None]:
    if raw is None:
        return None, "gold_missing"
    try:
        return DevelopmentGold.model_validate_json(raw), None
    except (ValidationError, ValueError):
        return None, "gold_invalid"


def evaluate_development_rankings(
    gold_json: bytes | None, rankings: RankingSet, lock: LexicalExperimentLock
) -> EvaluationReport:
    gold, reason = read_development_gold(gold_json)
    if gold is None:
        return not_run(reason, rankings.method)
    if gold.source_snapshot != lock.source_snapshot:
        return not_run("source_mismatch", rankings.method)
    if (
        gold.policy.policy_version != lock.policy_version
        or gold.policy.policy_sha256 != lock.policy_sha256
    ):
        return not_run("policy_mismatch", rankings.method)

    positives: dict[str, set[str]] = defaultdict(set)
    labels: dict[tuple[str, str], str] = {}
    scopes: dict[str, str] = {}
    for judgment in gold.judgments:
        labels[(judgment.query.entity_id, judgment.target.entity_id)] = judgment.label
        scopes[judgment.query.entity_id] = judgment.query.scope_id
        scopes[judgment.target.entity_id] = judgment.target.scope_id
        if judgment.label == "match":
            positives[judgment.query.entity_id].add(judgment.target.entity_id)
    if not positives:
        return not_run("no_approved_positives", rankings.method)

    ranked = {query.entity_id: query for query in rankings.queries}
    for query in rankings.queries:
        known_scope = scopes.get(query.entity_id)
        if known_scope is not None and known_scope != query.scope_id:
            return not_run("rankings_inconsistent", rankings.method)
        for candidate in query.candidates:
            known_scope = scopes.get(candidate.entity_id)
            if known_scope is not None and known_scope != candidate.scope_id:
                return not_run("rankings_inconsistent", rankings.method)
    if any(query_id not in ranked for query_id in positives):
        return not_run("rankings_incomplete", rankings.method)

    evaluated = sorted(positives)
    metrics = [prefix_metrics(k, evaluated, positives, ranked, labels) for k in EVALUATION_KS]
    pair_labels = list(labels.values())
    return EvaluationReport(
        status="COMPLETED",
        method=rankings.method,
        gold_id=gold.gold_id,
        queries_evaluated=len(evaluated),
        queries_without_approved_positive=len({key[0] for key in labels} - set(positives)),
        approved_positive_pairs=pair_labels.count("match"),
        non_match_pairs=pair_labels.count("non_match"),
        unknown_pairs=pair_labels.count("unknown"),
        metrics=metrics,
    )


def prefix_metrics(
    k: int,
    evaluated: list[str],
    positives: dict[str, set[str]],
    ranked: dict[str, RankedQuery],
    labels: dict[tuple[str, str], str],
) -> PrefixMetrics:
    hits = 0
    retrieved_total = 0
    positive_total = 0
    recall_sum = 0.0
    counts = {"candidates": 0, "match": 0, "non_match": 0, "unknown": 0, "unjudged": 0}
    for query_id in evaluated:
        prefix = [candidate.entity_id for candidate in ranked[query_id].candidates[:k]]
        retrieved = len(positives[query_id].intersection(prefix))
        hits += retrieved > 0
        retrieved_total += retrieved
        positive_total += len(positives[query_id])
        recall_sum += retrieved / len(positives[query_id])
        for target_id in prefix:
            counts["candidates"] += 1
            counts[labels.get((query_id, target_id), "unjudged")] += 1
    return PrefixMetrics(
        k=k,
        queries_with_positive_retrieved=hits,
        query_hit_rate=hits / len(evaluated),
        positives_retrieved=retrieved_total,
        micro_recall=retrieved_total / positive_total,
        macro_recall=recall_sum / len(evaluated),
        coverage=PrefixCoverage(
            candidates=counts["candidates"],
            judged_match=counts["match"],
            judged_non_match=counts["non_match"],
            judged_unknown=counts["unknown"],
            unjudged=counts["unjudged"],
        ),
    )
