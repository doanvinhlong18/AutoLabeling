"""Controlled, aggregate-only sensitivity experiment on an existing representative run."""

import argparse
import hashlib
import json
import sqlite3
import time
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix
from threadpoolctl import threadpool_limits

from entity_matching.representatives.contracts import RepresentativeConfig
from entity_matching.representatives.inputs import decode_vector, fingerprint
from entity_matching.representatives.pipeline import verify_run
from entity_matching.representatives.selection import _score

WEIGHT_FIELDS = (
    "embedding_weight",
    "lexical_weight",
    "numeric_weight",
    "code_weight",
    "ngram_weight",
    "unit_weight",
)
SIGNALS = ("tokens", "ngrams", "numbers", "number_units", "codes", "unit")
SPLIT_SEED = 20261204
BASELINE = "sum_1.2"


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def group_hash(name):
    return hashlib.sha256(name.encode("utf-8")).hexdigest()


def held_out(name):
    return int(hashlib.sha256(f"{SPLIT_SEED}\0{name}".encode()).hexdigest()[:16], 16) % 10 == 0


def feature_sets(features):
    return [
        set(features["tokens"]),
        set(features["numbers"]) | set(features["number_units"]),
        set(features["codes"]),
        set(features["ngrams"]),
        {features["unit"]} if features["unit"] else set(),
    ]


def jaccard_matrix(sets):
    vocabulary = {}
    rows, columns = [], []
    for row, values in enumerate(sets):
        for value in sorted(values):
            rows.append(row)
            columns.append(vocabulary.setdefault(value, len(vocabulary)))
    matrix = csr_matrix(
        (np.ones(len(rows), dtype=np.int32), (rows, columns)),
        shape=(len(sets), len(vocabulary)),
    )
    intersection = (matrix @ matrix.T).toarray()
    sizes = np.asarray([len(values) for values in sets])
    union = sizes[:, None] + sizes[None, :] - intersection
    result = np.zeros(union.shape, dtype=np.float64)
    np.divide(intersection, union, out=result, where=union != 0)
    return np.where(union != 0, 1 - result, 0)


class PairwiseDistances:
    """Cache exact float32 dot products and feature distances for a bounded pool."""

    def __init__(self, candidates):
        self.candidates = candidates
        self.vectors = np.stack([row[0] for row in candidates])
        self.embedding = np.zeros((len(candidates), len(candidates)), dtype=np.float64)
        self.ready = np.zeros(len(candidates), dtype=bool)
        features = [feature_sets(row[1]) for row in candidates]
        self.signals = [jaccard_matrix([row[field] for row in features]) for field in range(5)]

    def row(self, index, weights):
        if not self.ready[index]:
            missing = np.flatnonzero(~self.ready)
            # The production scorer uses scalar float32 dot, so preserve that arithmetic.
            values = np.fromiter(
                (float(self.vectors[position] @ self.vectors[index]) for position in missing),
                dtype=np.float64,
                count=len(missing),
            )
            self.embedding[index, missing] = values
            self.embedding[missing, index] = values
            self.ready[index] = True
        result = weights[0] * (1 - self.embedding[index]) / 2
        for weight, matrix in zip(weights[1:], self.signals, strict=True):
            result = result + weight * matrix[index]
        return result


def choose_pool(records, target, config):
    pool_size = max(config.candidate_pool_size, min(target, config.candidate_pool_size * 4))
    near = sorted(records, key=lambda row: (row["distance"], row["key"]))[:pool_size]
    chosen = {row["key"]: row for row in near}
    if len(records) > pool_size:
        priority = sorted(records, key=lambda row: (row["priority"], row["key"]))[:pool_size]
        far = sorted(records, key=lambda row: (-row["distance"], row["key"]))[: min(64, pool_size)]
        chosen.update((row["key"], row) for row in priority + far)
    if target > len(chosen):
        raise ValueError("Experiment requires quota to fit the initial production candidate pool")
    return sorted(chosen.values(), key=lambda row: row["key"])


def candidates_from_pool(pool, dimension):
    return [
        (
            decode_vector(row["vector"], row["sha256"], dimension),
            json.loads(row["features"]),
            row["distance"],
            row["frequency"],
        )
        for row in pool
    ]


def greedy(pool, pairs, target, config, weights, adjustment_scale=1):
    candidates = pairs.candidates
    distances = np.asarray([row[2] for row in candidates])
    incomplete = np.asarray(
        [
            int(row[1]["token_count"] < config.minimum_tokens)
            + int(row[1]["length"] > config.long_name_characters)
            for row in candidates
        ]
    )
    frequency = np.asarray([row[3] for row in candidates], dtype=np.float64)
    outlier = (
        config.outlier_penalty
        * adjustment_scale
        * np.maximum(0, distances - config.outlier_distance)
    )
    penalty = config.completeness_penalty * adjustment_scale * incomplete
    bonus = config.frequency_weight * adjustment_scale * frequency / (frequency + 10)
    hashes = [fingerprint([config.seed, row["key"]]) for row in pool]
    # All treatments keep the first medoid proxy fixed. D only applies after the first slot.
    anchor = min(
        range(len(pool)),
        key=lambda index: (
            distances[index] + config.completeness_penalty * bool(incomplete[index]),
            pool[index]["key"],
        ),
    )
    available = np.ones(len(pool), dtype=bool)
    nearest = np.full(len(pool), np.inf)
    selected = []
    for rank in range(target):
        if rank == 0:
            index = anchor
        else:
            scores = nearest - outlier - penalty + bonus
            scores[~available] = -np.inf
            tied = np.flatnonzero(scores == scores.max())
            index = max(tied, key=lambda position: hashes[position])
        selected.append(int(index))
        available[index] = False
        if rank + 1 < target:
            nearest = np.minimum(nearest, pairs.row(index, weights))
    return selected


def variants(config):
    original = [getattr(config, field) for field in WEIGHT_FIELDS]
    treatments = {
        f"sum_{total:.1f}": {
            "weights": [value * total / sum(original) for value in original],
            "adjustment_scale": 1.0,
        }
        for total in (0.8, 1.0, 1.2, 1.4, 1.6)
    }
    # Keep the original bit patterns for the fidelity comparison.
    treatments[BASELINE]["weights"] = original
    treatments["sum_1.0_all_terms_scaled"] = {
        "weights": [value / sum(original) for value in original],
        "adjustment_scale": 1 / sum(original),
    }
    treatments["base_four_sum_1.0"] = {
        "weights": original[:4] + [0.0, 0.0],
        "adjustment_scale": 1.0,
    }
    return treatments


def check_score_equivalence(pool, pairs, config):
    weights = [getattr(config, field) for field in WEIGHT_FIELDS]
    maximum_error = 0.0
    for selected in range(min(3, len(pool))):
        diversity = pairs.row(selected, weights)
        for index, candidate in enumerate(pairs.candidates):
            _, features, distance, frequency = candidate
            score = (
                diversity[index]
                - config.outlier_penalty * max(0, distance - config.outlier_distance)
                - config.completeness_penalty
                * (
                    int(features["token_count"] < config.minimum_tokens)
                    + int(features["length"] > config.long_name_characters)
                )
                + config.frequency_weight * frequency / (frequency + 10)
            )
            expected = _score(candidate, [pairs.candidates[selected]], config)
            maximum_error = max(maximum_error, abs(score - expected))
    if maximum_error > 1e-14:
        raise ValueError("Cached scores differ from the production scorer")
    return maximum_error


def signal_values(features, field):
    if field == "unit":
        return {features[field]} if features[field] else set()
    return set(features[field])


def evaluation(nearest, row_coverage):
    field_means = {}
    for field, values in zip(SIGNALS, row_coverage.T, strict=True):
        present = values >= 0
        field_means[field] = float(values[present].mean()) if present.any() else None
    return {
        "primary_macro_signal_coverage": float(
            np.mean([value for value in field_means.values() if value is not None])
        ),
        "mean_row_signal_coverage": field_means,
        "cosine_distance": {
            "mean": float(nearest.mean()),
            **{
                f"p{percentile}": float(np.percentile(nearest, percentile))
                for percentile in (50, 90, 99)
            },
        },
    }


def bootstrap_comparison(query_clusters, arrays, baseline_arrays, repetitions=2000):
    clusters = np.unique(query_clusters)
    counts = np.asarray([(query_clusters == cluster).sum() for cluster in clusters])
    summaries = []
    for distances, coverage in (arrays, baseline_arrays):
        sums, denominators, distance_sums = [], [], []
        for cluster in clusters:
            values = coverage[query_clusters == cluster]
            sums.append(np.maximum(values, 0).sum(axis=0))
            denominators.append((values >= 0).sum(axis=0))
            distance_sums.append(distances[query_clusters == cluster].sum())
        summaries.append((np.asarray(sums), np.asarray(denominators), np.asarray(distance_sums)))
    random = np.random.default_rng(SPLIT_SEED + 1)
    multiplicity = random.multinomial(
        len(clusters), [1 / len(clusters)] * len(clusters), size=repetitions
    )
    estimates = []
    for sums, denominators, distance_sums in summaries:
        totals = multiplicity @ sums
        present = multiplicity @ denominators
        feature_means = np.divide(
            totals, present, out=np.full_like(totals, np.nan), where=present > 0
        )
        estimates.append(
            (
                np.nanmean(feature_means, axis=1),
                (multiplicity @ distance_sums) / (multiplicity @ counts),
            )
        )
    return {
        "primary_difference_95_ci": np.percentile(
            estimates[0][0] - estimates[1][0], [2.5, 97.5]
        ).tolist(),
        "mean_cosine_distance_difference_95_ci": np.percentile(
            estimates[0][1] - estimates[1][1], [2.5, 97.5]
        ).tolist(),
        "method": "paired cluster bootstrap, 2000 resamples, percentile 95% CI",
    }


def run(source, output, query_count):
    began = time.monotonic()
    output.mkdir(parents=True, exist_ok=False)
    source_summary = verify_run(source)
    config = RepresentativeConfig.model_validate_json((source / "config.json").read_bytes())
    manifest = json.loads((source / "manifest.json").read_bytes())
    dimension = manifest["source"]["dimension"]
    treatments = variants(config)
    protocol = {
        "source": str(source.resolve()),
        "source_manifest_sha256": hashlib.sha256(
            (source / "manifest.json").read_bytes()
        ).hexdigest(),
        "source_summary": source_summary,
        "source_lineage_sha256": manifest["artifacts"]["lineage.sqlite3"]["sha256"],
        "source_config": config.model_dump(mode="json"),
        "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "split_seed": SPLIT_SEED,
        "holdout_rule": "sha256(seed NUL normalized_name) first 64 bits modulo 10 == 0",
        "evaluation_sample": "lowest stored priority among held-out normalized-name groups",
        "query_count": query_count,
        "fixed": [
            "vectors",
            "historical K=64 assignments",
            "historical per-cluster quotas",
            "candidate-pool algorithm",
            "tie seed",
            "first medoid proxy per cluster",
        ],
        "primary": "mean of six per-signal row coverage means on rows with that signal",
        "secondary": [
            "held-out global nearest cosine p50/p90/p99 and mean",
            "vocabulary signal coverage",
            "within-cluster nearest cosine diversity",
            "short/long-name rate",
            "frequency",
            "scope count",
            "selection overlap",
        ],
        "treatments": treatments,
        "limitations": [
            "Selection holdout only; historical centers were fitted before this split.",
            "All equal normalized names across scopes/units are assigned to the same split.",
            "Feature proxies without gold or human quality labels.",
            "Confidence intervals are conditional on frozen geometry and one group split.",
            "Exploratory scale sweep; no claim that its best point is a tuned optimum.",
        ],
    }
    write_json(output / "protocol.json", protocol)
    db = sqlite3.connect(f"file:{source.resolve().as_posix()}/lineage.sqlite3?mode=ro", uri=True)
    db.execute("PRAGMA query_only=ON")
    clusters = [json.loads(line) for line in (source / "clusters.jsonl").read_text().splitlines()]
    selected = {name: [] for name in treatments}
    covered = {name: {field: set() for field in SIGNALS} for name in treatments}
    diversity = {name: [] for name in treatments}
    query_candidates = []
    vector_union = {}
    training_count = heldout_count = fidelity_rank_mismatches = fidelity_set_changes = 0
    maximum_score_error = 0.0
    for cluster_number, cluster in enumerate(clusters, 1):
        cluster_id, target = cluster["cluster"], cluster["requested"]
        records = [
            dict(
                zip(
                    (
                        "key",
                        "features",
                        "distance",
                        "vector",
                        "sha256",
                        "frequency",
                        "priority",
                        "name",
                        "scope",
                    ),
                    row,
                    strict=True,
                )
            )
            for row in db.execute(
                """SELECT i.input_key,i.features,a.distance,v.vector,v.sha256,i.duplicate_count,
                          i.priority,i.normalized_name,i.scope_id
                   FROM assignments a JOIN inputs i USING(input_key) JOIN vectors v USING(input_key)
                   WHERE a.cluster=?""",
                (cluster_id,),
            )
        ]
        # Reproduce the published selection with the same scorer before using the cached path.
        original_pool = choose_pool(records, target, config)
        original_pairs = PairwiseDistances(candidates_from_pool(original_pool, dimension))
        if cluster_number == 1:
            maximum_score_error = check_score_equivalence(original_pool, original_pairs, config)
        reproduced = greedy(
            original_pool, original_pairs, target, config, treatments[BASELINE]["weights"]
        )
        expected = [
            row[0]
            for row in db.execute(
                "SELECT input_key FROM selected WHERE cluster=? ORDER BY rank", (cluster_id,)
            )
        ]
        reproduced_keys = [original_pool[index]["key"] for index in reproduced]
        fidelity_rank_mismatches += sum(
            first != second for first, second in zip(expected, reproduced_keys, strict=True)
        )
        fidelity_set_changes += len(set(expected) - set(reproduced_keys))
        if fidelity_rank_mismatches:
            raise ValueError("Cached greedy selection failed published-run fidelity check")
        del original_pairs
        training, holdout = [], []
        for row in records:
            if held_out(row["name"]):
                holdout.append(row)
            else:
                training.append(row)
        training_count += len(training)
        heldout_count += len(holdout)
        for row in sorted(holdout, key=lambda value: (value["priority"], value["key"]))[
            :query_count
        ]:
            query_candidates.append(
                (
                    row["priority"],
                    row["key"],
                    cluster_id,
                    row["vector"],
                    row["sha256"],
                    row["features"],
                )
            )
        query_candidates = sorted(query_candidates)[:query_count]
        pool = choose_pool(training, target, config)
        pairs = PairwiseDistances(candidates_from_pool(pool, dimension))
        cluster_selections = {}
        for name, treatment in treatments.items():
            indices = greedy(pool, pairs, target, config, **treatment)
            keys = [pool[index]["key"] for index in indices]
            cluster_selections[name] = keys
            # Nearest selected neighbor within the frozen cluster, excluding the row itself.
            similarities = np.stack(
                [1 - 2 * pairs.row(index, [1, 0, 0, 0, 0, 0])[indices] for index in indices]
            )
            np.fill_diagonal(similarities, -np.inf)
            diversity[name].extend(np.maximum(0, 1 - similarities.max(axis=1)).tolist())
            for index in indices:
                row = pool[index]
                features = pairs.candidates[index][1]
                selected[name].append(
                    {
                        "key": row["key"],
                        "cluster": cluster_id,
                        "scope": row["scope"],
                        "name_hash": group_hash(row["name"]),
                        "frequency": row["frequency"],
                        "incomplete": int(features["token_count"] < config.minimum_tokens),
                        "too_long": int(features["length"] > config.long_name_characters),
                    }
                )
                vector_union[row["key"]] = pairs.candidates[index][0]
                for field in SIGNALS:
                    covered[name][field].update(signal_values(features, field))
        if cluster_selections[BASELINE] != cluster_selections["sum_1.0_all_terms_scaled"]:
            raise ValueError("Joint rescaling did not preserve selection order")
        print(
            json.dumps(
                {
                    "stage": "selection",
                    "clusters_complete": cluster_number,
                    "clusters_total": len(clusters),
                    "seconds": round(time.monotonic() - began, 1),
                    "fidelity_rank_mismatches": fidelity_rank_mismatches,
                }
            ),
            flush=True,
        )
        del pairs
    db.close()
    queries = sorted(query_candidates)[:query_count]
    query_vectors = np.stack([decode_vector(row[3], row[4], dimension) for row in queries])
    query_features = [json.loads(row[5]) for row in queries]
    query_clusters = np.asarray([row[2] for row in queries])
    union_keys = sorted(vector_union)
    union_vectors = np.stack([vector_union[key] for key in union_keys])
    selections = {name: {row["key"] for row in rows} for name, rows in selected.items()}
    masks = {
        name: np.asarray([key in keys for key in union_keys]) for name, keys in selections.items()
    }
    nearest = {name: np.ones(len(queries), dtype=np.float64) for name in treatments}
    for start in range(0, len(queries), 128):
        block = query_vectors[start : start + 128]
        best = {name: np.full(len(block), -1, dtype=np.float32) for name in treatments}
        for offset in range(0, len(union_keys), 4096):
            similarities = block @ union_vectors[offset : offset + 4096].T
            for name in treatments:
                mask = masks[name][offset : offset + 4096]
                if mask.any():
                    best[name] = np.maximum(best[name], similarities[:, mask].max(axis=1))
        for name in treatments:
            nearest[name][start : start + len(block)] = np.maximum(0, 1 - best[name])
    observed = {field: set() for field in SIGNALS}
    for features in query_features:
        for field in SIGNALS:
            observed[field].update(signal_values(features, field))
    arrays, results = {}, {}
    baseline_keys = selections[BASELINE]
    for name in treatments:
        row_coverage = np.full((len(queries), len(SIGNALS)), -1.0)
        for position, features in enumerate(query_features):
            for field_number, field in enumerate(SIGNALS):
                values = signal_values(features, field)
                if values:
                    row_coverage[position, field_number] = len(values & covered[name][field]) / len(
                        values
                    )
        arrays[name] = (nearest[name], row_coverage)
        rows = selected[name]
        result = evaluation(nearest[name], row_coverage)
        result.update(
            {
                "selected": len(rows),
                "vocabulary_signal_coverage": {
                    field: len(covered[name][field] & observed[field]) / len(observed[field])
                    if observed[field]
                    else None
                    for field in SIGNALS
                },
                "scopes_represented": len({row["scope"] for row in rows}),
                "unique_normalized_names": len({row["name_hash"] for row in rows}),
                "short_name_rate": sum(row["incomplete"] for row in rows) / len(rows),
                "long_name_rate": sum(row["too_long"] for row in rows) / len(rows),
                "mean_duplicate_count": float(np.mean([row["frequency"] for row in rows])),
                "within_cluster_mean_nearest_cosine_distance": float(np.mean(diversity[name])),
                "baseline_retention": len(selections[name] & baseline_keys) / len(baseline_keys),
                "baseline_jaccard": len(selections[name] & baseline_keys)
                / len(selections[name] | baseline_keys),
                "selection_key_sha256": fingerprint(sorted(selections[name])),
                "selection_order_sha256": fingerprint([row["key"] for row in rows]),
            }
        )
        results[name] = result
    for name in treatments:
        results[name]["comparison_to_sum_1.2"] = {
            "primary_difference": results[name]["primary_macro_signal_coverage"]
            - results[BASELINE]["primary_macro_signal_coverage"],
            **bootstrap_comparison(query_clusters, arrays[name], arrays[BASELINE]),
        }
    payload = {
        "schema_version": "representative_weight_sensitivity.v1",
        "status": "complete",
        "protocol": protocol,
        "training_inputs": training_count,
        "heldout_inputs": heldout_count,
        "evaluation_rows": len(queries),
        "evaluation_clusters": len(set(query_clusters.tolist())),
        "published_fidelity": {
            "checked_representatives": source_summary["representatives"],
            "rank_mismatches": fidelity_rank_mismatches,
            "set_changes": fidelity_set_changes,
            "max_pair_score_absolute_error": maximum_score_error,
        },
        "joint_rescaling_identical_order": (
            results[BASELINE]["selection_order_sha256"]
            == results["sum_1.0_all_terms_scaled"]["selection_order_sha256"]
        ),
        "results": results,
        "seconds": round(time.monotonic() - began, 3),
    }
    write_json(output / "results.json", payload)
    write_json(
        output / "selections.json",
        {name: [row["key"] for row in rows] for name, rows in selected.items()},
    )
    np.savez_compressed(
        output / "paired_metrics.npz",
        clusters=query_clusters,
        **{f"{name}_distance": value[0] for name, value in arrays.items()},
        **{f"{name}_coverage": value[1] for name, value in arrays.items()},
    )
    write_json(
        output / "checksums.json",
        {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(output.iterdir())
            if path.is_file()
        },
    )
    print(
        json.dumps(
            {
                "status": "complete",
                "output": str(output),
                "seconds": payload["seconds"],
                "results": {
                    name: {
                        "primary": result["primary_macro_signal_coverage"],
                        "p90": result["cosine_distance"]["p90"],
                        "retention": result["baseline_retention"],
                    }
                    for name, result in results.items()
                },
            }
        ),
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--queries", type=int, default=8192)
    arguments = parser.parse_args()
    with threadpool_limits(limits=4):
        run(arguments.source, arguments.output, arguments.queries)


if __name__ == "__main__":
    main()
