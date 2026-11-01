"""LEX05 – pilot comparison report.

Reads a complete lexical run (produced by LEX04 build-lexical-run) and an
optional v0 baseline snapshot.  Produces an operational comparison of
candidate sets at K=10/20/50, per-stratum counts and channel coverage.

Design constraints (from the implementation plan):
- The report is operational only.  It NEVER invents quality scores.
- Quality metrics only appear when a valid DevelopmentGold is supplied and the
  evaluate_development_rankings harness returns COMPLETED.
- No record identifiers, scope IDs or raw names appear in the report output.
- The v0 baseline is read from candidate_pairs.jsonl in the snapshot directory;
  its pairs are matched to pilot queries by their directed retrieval references.
- Omitted v0 baseline → operational counts only. Supplied invalid baselines
  fail closed; snapshot and candidate/config digests must match the locked source.
- Output schema: lexical_pilot_report.v2 (internal artifact only; not a
  training-handoff schema; not written to the run directory by this module).
"""

import json
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from entity_matching.catalog.contracts import CandidatePair
from entity_matching.catalog.source import digest_file
from entity_matching.lexical.contracts import LexicalContract
from entity_matching.lexical.evaluation import (
    EvaluationReport,
    evaluate_development_rankings,
)
from entity_matching.lexical.pairs import to_ranking_set
from entity_matching.lexical.pipeline import (
    EVALUATION_ARTIFACTS,
    LexicalRunError,
    evaluate_run,
    read_gold_bytes,
    read_manifest,
    read_snapshot,
    verify_run,
)
from entity_matching.lexical.retrieval import QueryRetrieval

REPORT_KS = (10, 20, 50)
REPORT_SCHEMA = "lexical_pilot_report.v2"


# ---------------------------------------------------------------------------
# Output models
# ---------------------------------------------------------------------------


class PrefixComparison(LexicalContract):
    """Candidate-set comparison at a single K prefix."""

    k: int
    v0_k_available: int | None = None
    comparison_basis: Literal["v2_only", "same_k", "v2_prefix_vs_shallower_v0"]
    v2_queries_with_candidates: int = Field(ge=0)
    v2_no_hit_queries: int = Field(ge=0)
    v2_total_candidates: int = Field(ge=0)
    # v0 baseline comparison; None when no baseline is supplied.
    v0_queries_with_candidates: int | None = None
    v0_no_hit_queries: int | None = None
    v0_total_candidates: int | None = None
    shared_candidates: int | None = None
    v2_only_candidates: int | None = None
    v0_only_candidates: int | None = None
    overlap_rate: float | None = None


class StratumSummary(LexicalContract):
    """Per-stratum operational counts (no identifiers)."""

    stratum: int
    v2_queries: int = Field(ge=0)
    v2_queries_with_candidates: int = Field(ge=0)
    v2_directed_hits: int = Field(ge=0)


class ChannelCoverage(LexicalContract):
    """Aggregate channel hit counts across all pilot queries."""

    channel: str
    total_hits: int = Field(ge=0)
    queries_with_hits: int = Field(ge=0)


class PilotReport(LexicalContract):
    """Top-level LEX05 pilot report (internal artifact, not a training output)."""

    schema_version: Literal["lexical_pilot_report.v2"] = REPORT_SCHEMA
    run_id: str
    retrieval_version: str
    retrieval_method: str
    snapshot_id: str
    pilot_queries: int = Field(ge=0)
    pilot_unique_pairs: int = Field(ge=0)
    pilot_directed_hits: int = Field(ge=0)
    pilot_no_hit_queries: int = Field(ge=0)
    pilot_no_hit_rate: float = Field(ge=0, le=1)
    v0_baseline_compared: bool
    prefix_comparisons: list[PrefixComparison]
    strata: list[StratumSummary]
    channel_coverage: list[ChannelCoverage]
    evaluation: EvaluationReport | None = None
    scope_statement: Literal["operational_counts_only_not_matching_quality"] = (
        "operational_counts_only_not_matching_quality"
    )

    @model_validator(mode="after")
    def check_evaluation_alignment(self) -> "PilotReport":
        if (
            self.evaluation is not None
            and self.evaluation.status == "COMPLETED"
            and self.evaluation.method is None
        ):
            raise ValueError("Completed evaluation must have a method")
        return self


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _load_retrievals(run_dir: Path) -> list[QueryRetrieval]:
    """Load lexical_retrievals.jsonl from a verified complete run directory."""
    path = run_dir / "lexical_retrievals.jsonl"
    try:
        return [QueryRetrieval.model_validate_json(line) for line in path.read_bytes().splitlines()]
    except (OSError, ValueError) as error:
        raise LexicalRunError("Lexical retrievals cannot be read") from error


def _load_pilot_selection(run_dir: Path) -> list[dict]:
    """Load pilot_selection.jsonl from the run directory."""
    path = run_dir / "pilot_selection.jsonl"
    try:
        return [json.loads(line) for line in path.read_bytes().splitlines()]
    except (OSError, ValueError) as error:
        raise LexicalRunError("Pilot selection cannot be read") from error


def _load_v0_candidate_sets(snapshot_dir, pilot_query_ids, lock):
    """Verify the locked baseline and retain directed ranks, never join by names."""
    try:
        if read_snapshot(snapshot_dir) != lock.source_snapshot:
            raise ValueError("Baseline snapshot differs from the run source")
        manifest = read_manifest(snapshot_dir / "manifest.json")
        for name in ("candidate_pairs.jsonl", "baseline_config.json"):
            if digest_file(snapshot_dir / name) != manifest["artifacts"][name]:
                raise ValueError("Baseline artifact changed")
        config = json.loads((snapshot_dir / "baseline_config.json").read_bytes())
        depth = config["top_k"]
        if type(depth) is not int or not 1 <= depth <= 10:
            raise ValueError("Invalid baseline depth")
        sets = {q: {} for q in pilot_query_ids}
        ranks = {q: set() for q in pilot_query_ids}
        pairs = set()
        with (snapshot_dir / "candidate_pairs.jsonl").open("rb") as stream:
            for line in stream:
                pair = CandidatePair.model_validate_json(line)
                key = (pair.left_entity_id, pair.right_entity_id)
                if key in pairs or pair.snapshot_id != lock.source_snapshot.snapshot_id:
                    raise ValueError("Invalid baseline pair identity")
                pairs.add(key)
                if pair.policy_version != lock.policy_version or not pair.retrieval:
                    raise ValueError("Invalid baseline pair policy")
                for item in pair.retrieval:
                    query, target, rank = (
                        item["query_entity_id"],
                        item["target_entity_id"],
                        item["rank"],
                    )
                    if (
                        {query, target} != set(key)
                        or type(rank) is not int
                        or not 1 <= rank <= depth
                        or item["k"] != depth
                    ):
                        raise ValueError("Invalid directed retrieval")
                    if query in sets:
                        if rank in ranks[query] or target in sets[query]:
                            raise ValueError("Duplicate directed retrieval")
                        sets[query][target] = rank
                        ranks[query].add(rank)
        for query_ranks in ranks.values():
            if query_ranks != set(range(1, len(query_ranks) + 1)):
                raise ValueError("Non-contiguous baseline ranks")
        return sets, depth
    except (LexicalRunError, OSError, ValueError, KeyError, TypeError, AttributeError):
        raise LexicalRunError("Baseline comparison verification failed") from None


def _prefix_comparisons(
    retrievals: list[QueryRetrieval],
    v0_sets: dict[str, dict[str, int]] | None,
    v0_depth: int | None = None,
) -> list[PrefixComparison]:
    """Build PrefixComparison for each K in REPORT_KS."""
    comparisons = []
    for k in REPORT_KS:
        v2_with = 0
        v2_no_hit = 0
        v2_total = 0
        v0_with: int | None = 0 if v0_sets is not None else None
        v0_no_hit: int | None = 0 if v0_sets is not None else None
        v0_total: int | None = 0 if v0_sets is not None else None
        shared: int | None = 0 if v0_sets is not None else None
        v2_only: int | None = 0 if v0_sets is not None else None
        v0_only: int | None = 0 if v0_sets is not None else None

        for retrieval in retrievals:
            top_k = {c.entity_id for c in retrieval.candidates[:k]}
            v2_total += len(top_k)
            if top_k:
                v2_with += 1
            else:
                v2_no_hit += 1

            if v0_sets is not None:
                v0_top = {
                    target
                    for target, rank in v0_sets.get(retrieval.query_entity_id, {}).items()
                    if rank <= k
                }
                v0_candidates = len(v0_top)
                v0_total += v0_candidates  # type: ignore[operator]
                if v0_top:
                    v0_with += 1  # type: ignore[operator]
                else:
                    v0_no_hit += 1  # type: ignore[operator]
                intersection = top_k & v0_top
                shared += len(intersection)  # type: ignore[operator]
                v2_only += len(top_k - v0_top)  # type: ignore[operator]
                v0_only += len(v0_top - top_k)  # type: ignore[operator]

        overlap_rate: float | None = None
        if v0_sets is not None and (v2_total or (v0_total or 0)):
            union = (v2_total or 0) + (v0_total or 0) - (shared or 0)
            overlap_rate = (shared or 0) / union if union else 1.0

        comparisons.append(
            PrefixComparison(
                k=k,
                v0_k_available=min(k, v0_depth) if v0_depth is not None else None,
                comparison_basis=(
                    "v2_only"
                    if v0_depth is None
                    else "same_k"
                    if k <= v0_depth
                    else "v2_prefix_vs_shallower_v0"
                ),
                v2_queries_with_candidates=v2_with,
                v2_no_hit_queries=v2_no_hit,
                v2_total_candidates=v2_total,
                v0_queries_with_candidates=v0_with,
                v0_no_hit_queries=v0_no_hit,
                v0_total_candidates=v0_total,
                shared_candidates=shared,
                v2_only_candidates=v2_only,
                v0_only_candidates=v0_only,
                overlap_rate=overlap_rate,
            )
        )
    return comparisons


def _stratum_summaries(
    retrievals: list[QueryRetrieval],
    selection: list[dict],
) -> list[StratumSummary]:
    """Per-stratum operational counts."""
    stratum_map: dict[int, str] = {item["position"]: item.get("stratum", 0) for item in selection}
    # Build position → entity_id from selection
    entity_to_stratum: dict[str, int] = {}
    for item in selection:
        entity_to_stratum[item["entity_id"]] = item.get("stratum", 0)

    counts: dict[int, dict] = {}
    for retrieval in retrievals:
        stratum = entity_to_stratum.get(retrieval.query_entity_id, 0)
        bucket = counts.setdefault(
            stratum,
            {"queries": 0, "with_candidates": 0, "hits": 0},
        )
        bucket["queries"] += 1
        hits = len(retrieval.candidates)
        bucket["hits"] += hits
        if hits:
            bucket["with_candidates"] += 1

    return [
        StratumSummary(
            stratum=stratum,
            v2_queries=bucket["queries"],
            v2_queries_with_candidates=bucket["with_candidates"],
            v2_directed_hits=bucket["hits"],
        )
        for stratum, bucket in sorted(counts.items())
    ]


def _channel_coverage(retrievals: list[QueryRetrieval]) -> list[ChannelCoverage]:
    """Aggregate channel hit counts across retrievals."""
    totals: dict[str, dict] = {}
    for retrieval in retrievals:
        for channel, count in retrieval.channel_hit_counts.items():
            bucket = totals.setdefault(channel, {"total": 0, "queries": 0})
            bucket["total"] += count
            if count:
                bucket["queries"] += 1
    return [
        ChannelCoverage(
            channel=channel,
            total_hits=bucket["total"],
            queries_with_hits=bucket["queries"],
        )
        for channel, bucket in sorted(totals.items())
    ]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def build_pilot_report(
    run_dir: Path,
    snapshot_dir: Path | None = None,
    gold_path: Path | None = None,
) -> PilotReport:
    """
    Produce the LEX05 pilot report for a complete lexical run.

    Parameters
    ----------
    run_dir:
        Path to the complete (not .partial) lexical run directory.
    snapshot_dir:
        Path to the v0 published snapshot, used only to load the v0
        candidate_pairs.jsonl for comparison. Optional; omit this argument for
        v2-only reporting. A supplied mismatched or unreadable baseline is rejected.
    gold_path:
        Optional development gold JSON file.  If valid and matching the run
        lock, quality metrics are appended; otherwise evaluation.status is
        NOT_RUN with a reason.

    Returns
    -------
    PilotReport
        Operational report.  No record identifiers, scope IDs, raw names or
        business values appear in the returned object.

    Raises
    ------
    LexicalRunError
        If the run directory is not a valid complete run or its artifacts are
        tampered.
    """
    run_dir = Path(run_dir).resolve()
    manifest, lock = verify_run(run_dir)

    retrievals = _load_retrievals(run_dir)
    selection = _load_pilot_selection(run_dir)

    pilot_query_ids = {item["entity_id"] for item in selection}

    # Optional v0 baseline comparison
    v0_sets = None
    v0_depth = None
    if snapshot_dir is not None:
        snapshot_dir = Path(snapshot_dir).resolve()
        v0_sets, v0_depth = _load_v0_candidate_sets(snapshot_dir, pilot_query_ids, lock)

    prefix_comparisons = _prefix_comparisons(retrievals, v0_sets, v0_depth)
    strata = _stratum_summaries(retrievals, selection)
    channel_coverage = _channel_coverage(retrievals)

    # Operational totals from manifest summary (already validated by verify_run)
    run_summary = manifest.get("summary", {})
    pilot_queries = run_summary.get("queries", len(retrievals))
    unique_pairs = run_summary.get("unique_pairs", 0)
    directed_hits = run_summary.get("directed_hits", 0)
    no_hit_queries = run_summary.get("no_hit_queries", 0)
    no_hit_rate = run_summary.get("no_hit_rate", 0.0)

    # Quality evaluation (optional)
    gold_bytes = read_gold_bytes(gold_path)
    ranking_set = to_ranking_set(retrievals)
    evaluation = evaluate_development_rankings(gold_bytes, ranking_set, lock)

    return PilotReport(
        run_id=manifest.get("run_id", ""),
        retrieval_version=manifest.get("retrieval_version", ""),
        retrieval_method=ranking_set.method,
        snapshot_id=manifest.get("snapshot_id", ""),
        pilot_queries=pilot_queries,
        pilot_unique_pairs=unique_pairs,
        pilot_directed_hits=directed_hits,
        pilot_no_hit_queries=no_hit_queries,
        pilot_no_hit_rate=no_hit_rate,
        v0_baseline_compared=v0_sets is not None,
        prefix_comparisons=prefix_comparisons,
        strata=strata,
        channel_coverage=channel_coverage,
        evaluation=evaluation,
    )
