"""Bounded, read-only feasibility sample for clustering persisted USEARCH vectors."""

import os
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from pydantic import Field, model_validator

from entity_matching.catalog.source import encoded
from entity_matching.lexical.contracts import LexicalContract
from entity_matching.semantic.cluster_preflight import (
    ClusterPreflightError,
    preflight_cluster_experiment,
)
from entity_matching.semantic.index import SEMANTIC_INDEX_NAME, _usearch


class ClusterStudyConfig(LexicalContract):
    schema_version: str = Field(pattern=r"^cluster_feasibility\.v1$")
    sample_size: int = Field(default=8192, ge=4, le=32_768)
    cluster_count: int = Field(default=64, ge=2, le=256)
    iterations: int = Field(default=5, ge=1, le=30)
    neighbor_count: int = Field(default=10, ge=1, le=100)
    probe_count: int = Field(default=2, ge=1, le=16)
    seed: int = 20261112

    @model_validator(mode="after")
    def valid_sample(self):
        if self.cluster_count > self.sample_size or self.probe_count > self.cluster_count:
            raise ValueError("Study clusters/probes exceed the sample")
        return self


def normalized_vectors(index, keys: np.ndarray) -> np.ndarray:
    """Fetch the stored, quantized vectors; never pretend they are original float embeddings."""
    vectors = []
    for key in keys:
        value = index.get(int(key))
        if value is None:
            raise ClusterPreflightError("Index has a missing catalog vector")
        vectors.append(value)
    matrix = np.asarray(vectors, dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    if not np.isfinite(matrix).all() or (norms == 0).any():
        raise ClusterPreflightError("Index contains invalid sampled vectors")
    return matrix / norms


def nearest_centroids(vectors: np.ndarray, centers: np.ndarray, count: int) -> np.ndarray:
    similarities = vectors @ centers.T
    return np.argsort(-similarities, axis=1, kind="stable")[:, :count]


def fit_sample(vectors: np.ndarray, config: ClusterStudyConfig) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(config.seed)
    centers = vectors[rng.choice(len(vectors), config.cluster_count, replace=False)].copy()
    for _ in range(config.iterations):
        assignments = nearest_centroids(vectors, centers, 1)[:, 0]
        sums = np.zeros_like(centers)
        counts = np.bincount(assignments, minlength=config.cluster_count)
        np.add.at(sums, assignments, vectors)
        nonempty = counts > 0
        centers[nonempty] = sums[nonempty] / counts[nonempty, None]
        norms = np.linalg.norm(centers, axis=1, keepdims=True)
        centers /= np.maximum(norms, 1e-12)
    return centers, nearest_centroids(vectors, centers, config.probe_count)


def boundary_coverage(index, keys, vectors, probes, centers, neighbor_count):
    """Fraction of ANN neighbors sharing at least one probed centroid in the sample."""
    assignments = nearest_centroids(vectors, centers, 1)[:, 0]
    key_to_assignment = dict(zip(keys.tolist(), assignments.tolist(), strict=True))
    covered = checked = 0
    for key, vector, selected in zip(keys, vectors, probes, strict=True):
        hits = index.search(vector, count=neighbor_count + 1)
        for neighbor in hits.keys:
            neighbor = int(neighbor)
            if neighbor == key or neighbor not in key_to_assignment:
                continue
            checked += 1
            covered += key_to_assignment[neighbor] in selected
    return {
        "sample_neighbor_checks": checked,
        "covered": covered,
        "sample_neighbor_coverage": covered / checked if checked else None,
    }


def study_cluster_feasibility(
    snapshot_dir, index_dir, policy, experiment_config, config: ClusterStudyConfig, output: Path
) -> dict:
    """Inspect a representative subset; this is not a full-catalog quality benchmark."""
    report = preflight_cluster_experiment(snapshot_dir, index_dir, policy, experiment_config)
    output = Path(output).resolve()
    source = Path(snapshot_dir).resolve()
    index_root = Path(index_dir).resolve()
    if (
        output.exists()
        or output == source
        or output == index_root
        or any(root in output.parents or output in root.parents for root in (source, index_root))
    ):
        raise ClusterPreflightError("Study output must be a new path separate from inputs")
    started = time.monotonic()
    index = _usearch().restore(str(index_root / SEMANTIC_INDEX_NAME), view=True)
    if index is None or len(index) != report["records"]:
        raise ClusterPreflightError("Index size differs from the checked catalog")
    rng = np.random.default_rng(config.seed)
    keys = np.sort(
        rng.choice(
            report["records"], size=min(config.sample_size, report["records"]), replace=False
        )
        + 1
    ).astype(np.uint64)
    loaded = time.monotonic()
    vectors = normalized_vectors(index, keys)
    vector_load_ms = round((time.monotonic() - loaded) * 1000, 3)
    trained = time.monotonic()
    centers, probes = fit_sample(vectors, config)
    training_ms = round((time.monotonic() - trained) * 1000, 3)
    counts = np.bincount(
        nearest_centroids(vectors, centers, 1)[:, 0], minlength=config.cluster_count
    )
    examined = time.monotonic()
    coverage = boundary_coverage(index, keys, vectors, probes, centers, config.neighbor_count)
    coverage_ms = round((time.monotonic() - examined) * 1000, 3)
    result = {
        "schema_version": "cluster_feasibility_result.v1",
        "status": "sample_only",
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "input": report,
        "study_config": config.model_dump(),
        "sample_count": len(keys),
        "vector_source": "usearch_i8_dequantized_not_original_embeddings",
        "cluster_sizes": {
            "min": int(counts.min()),
            "median": float(np.median(counts)),
            "mean": float(counts.mean()),
            "p95": float(np.percentile(counts, 95)),
            "max": int(counts.max()),
            "empty": int((counts == 0).sum()),
        },
        "boundary": coverage,
        "timings_ms": {
            "vector_load": vector_load_ms,
            "training": training_ms,
            "boundary_check": coverage_ms,
            "total_wall": round((time.monotonic() - started) * 1000, 3),
        },
        "limitations": "ANN neighbors outside the sampled keys are excluded; no gold labels used",
    }
    output.mkdir(parents=True, exist_ok=False)
    temporary = output / "metrics.json.tmp"
    temporary.write_bytes(encoded(result) + b"\n")
    os.replace(temporary, output / "metrics.json")
    return result
