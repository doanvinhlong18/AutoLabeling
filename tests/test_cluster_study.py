import numpy as np
import pytest
from pydantic import ValidationError
from usearch.index import Index

from entity_matching.semantic.cluster_preflight import ClusterPreflightError
from entity_matching.semantic.cluster_study import (
    ClusterStudyConfig,
    boundary_coverage,
    fit_sample,
    nearest_centroids,
    normalized_vectors,
)


def study_config(**values):
    return ClusterStudyConfig.model_validate(
        {
            "schema_version": "cluster_feasibility.v1",
            "sample_size": 4,
            "cluster_count": 2,
            "probe_count": 2,
            "iterations": 3,
        }
        | values
    )


def test_study_contract_rejects_unbounded_or_invalid_probes():
    with pytest.raises(ValidationError):
        study_config(sample_size=32_769)
    with pytest.raises(ValidationError):
        study_config(probe_count=3)


def test_stored_vectors_and_boundary_metrics_on_fabricated_index():
    index = Index(ndim=4, metric="cos", dtype="i8")
    fabricated = np.array(
        [[1, 0, 0, 0], [0.9, 0.1, 0, 0], [0, 1, 0, 0], [0.1, 0.9, 0, 0]], dtype=np.float32
    )
    keys = np.array([1, 2, 3, 4], dtype=np.uint64)
    index.add(keys, fabricated)
    vectors = normalized_vectors(index, keys)
    assert vectors.shape == (4, 4)
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1)
    centers, probes = fit_sample(vectors, study_config())
    assert probes.shape == (4, 2)
    assert nearest_centroids(vectors, centers, 1).shape == (4, 1)
    result = boundary_coverage(index, keys, vectors, probes, centers, 3)
    assert result["sample_neighbor_checks"] == 12
    assert result["sample_neighbor_coverage"] == 1.0


def test_missing_index_vector_is_rejected():
    index = Index(ndim=4, metric="cos", dtype="i8")
    with pytest.raises(ClusterPreflightError, match="missing"):
        normalized_vectors(index, np.array([1], dtype=np.uint64))
