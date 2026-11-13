"""Read-only admission checks for a future cluster-aware candidate run."""

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from entity_matching.catalog.source import read_only
from entity_matching.lexical.contracts import LexicalContract
from entity_matching.lexical.pipeline import read_snapshot
from entity_matching.schemas import DomainPolicy
from entity_matching.semantic.index import verify_hybrid_index


class ClusterExperimentConfig(LexicalContract):
    schema_version: Literal["cluster_candidate_experiment.v1"] = "cluster_candidate_experiment.v1"
    matching_scope: Literal["cross_company"]
    target_unique_pairs: int = Field(default=500_000, ge=1)
    max_queries: int = Field(ge=1)
    top_k: int = Field(ge=1)
    batch_size: int = Field(default=100, ge=1)
    cluster_count: int = Field(default=64, ge=2, le=256)
    adjacent_probes: int = Field(default=8, ge=1, le=16)
    max_cluster_records: int = Field(default=200_000, ge=100)
    seed: int = 20261112

    @model_validator(mode="after")
    def check_budget(self):
        if self.adjacent_probes > self.cluster_count:
            raise ValueError("Probe count exceeds cluster count")
        if self.max_queries * self.top_k < self.target_unique_pairs:
            raise ValueError("Candidate budget cannot reach the target")
        return self


class ClusterPreflightError(ValueError):
    pass


def preflight_cluster_experiment(
    snapshot_dir: Path,
    index_dir: Path,
    policy: DomainPolicy,
    config: ClusterExperimentConfig,
) -> dict:
    """Validate source bindings and scope without mutating or exposing record data."""
    try:
        source_lock = read_snapshot(Path(snapshot_dir))
        manifest, index_lock, index_config = verify_hybrid_index(Path(index_dir))
        if index_lock.source_snapshot != source_lock:
            raise ClusterPreflightError("Index and snapshot bindings differ")
        if index_config.lexical.matching_scope != config.matching_scope:
            raise ClusterPreflightError("Index and experiment matching scopes differ")
        if policy.task_type != "identity_matching":
            raise ClusterPreflightError("Domain policy does not allow identity matching")
        with closing(read_only(Path(snapshot_dir) / "catalog.sqlite3")) as connection:
            records, missing_scope, distinct_scopes = connection.execute(
                "SELECT COUNT(*), SUM(CASE WHEN scope_id IS NULL OR trim(scope_id) = '' "
                "THEN 1 ELSE 0 END), COUNT(DISTINCT scope_id) FROM records"
            ).fetchone()
            if missing_scope or records != manifest["summary"]["records"]:
                raise ClusterPreflightError("Catalog scope or record count is invalid")
            if distinct_scopes < 2:
                raise ClusterPreflightError("Cross-company matching needs multiple scopes")
            if config.cluster_count > records:
                raise ClusterPreflightError("Cluster count exceeds eligible records")
        return {
            "status": "ready",
            "schema_version": config.schema_version,
            "snapshot_sha256": source_lock.manifest_sha256,
            "index_config_sha256": index_lock.config_sha256,
            "records": records,
            "scope_count": distinct_scopes,
            "embedding_dimension": index_config.model.dimension,
            "metric": index_config.metric,
            "embedding_storage": "usearch_i8_index",
            "target_unique_pairs": config.target_unique_pairs,
            "policy_version": policy.policy_version,
        }
    except ClusterPreflightError:
        raise
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        raise ClusterPreflightError("Cluster experiment preflight failed") from None
