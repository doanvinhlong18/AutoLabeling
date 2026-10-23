from typing import Annotated, Literal

from pydantic import AwareDatetime, ConfigDict, Field, field_validator, model_validator

from entity_matching.schemas import Nonblank, StrictModel

Sha256 = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class LexicalContract(StrictModel):
    model_config = ConfigDict(hide_input_in_errors=True)


class LexicalExperimentConfig(LexicalContract):
    schema_version: Literal["catalog_lexical_experiment.v1"]
    source_snapshot_schema: Literal["baseline_snapshot.v1"]
    matching_scope: Literal["cross_company"]
    method: Literal["bm25_dual_channel_rrf"]
    channels: tuple[Literal["accent_preserving"], Literal["accent_folded"]]
    normalization_version: Literal["catalog_lexical_views.v1"]
    tokenizer: Literal["unicode61 remove_diacritics 0"]
    per_channel_k: int = Field(ge=50, le=50)
    output_k: int = Field(ge=50, le=50)
    evaluation_ks: tuple[int, int, int]
    rrf_constant: int = Field(ge=60, le=60)
    pilot_queries_per_stratum: int = Field(ge=20, le=20)
    pilot_max_queries: int = Field(ge=100, le=100)

    @field_validator("evaluation_ks")
    @classmethod
    def fixed_evaluation_ks(cls, value: tuple[int, int, int]) -> tuple[int, int, int]:
        if value != (10, 20, 50):
            raise ValueError("Evaluation prefixes must follow the experiment protocol")
        return value


class SourceSnapshotLock(LexicalContract):
    snapshot_schema: Literal["baseline_snapshot.v1"]
    snapshot_status: Literal["complete"]
    snapshot_id: Nonblank
    manifest_sha256: Sha256
    catalog_sha256: Sha256
    query_selection_sha256: Sha256


class LexicalExperimentLock(LexicalContract):
    schema_version: Literal["catalog_lexical_lock.v1"]
    source_snapshot: SourceSnapshotLock
    config_sha256: Sha256
    code_sha256: Sha256
    policy_version: Nonblank
    policy_sha256: Sha256


class ScopedRecordReference(LexicalContract):
    entity_id: Nonblank
    scope_id: Nonblank
    record_sha256: Sha256


class HumanReview(LexicalContract):
    reviewer_id: Nonblank
    review_reference: Nonblank
    reviewed_at: AwareDatetime


class ApprovedLabelingPolicy(LexicalContract):
    policy_version: Nonblank
    policy_sha256: Sha256
    domain: Literal["material_goods"]
    task_type: Literal["identity_matching"]
    identity_level: Literal["sellable_sku"]
    provisional: bool
    approved_by: Nonblank
    approval_reference: Nonblank

    @field_validator("provisional")
    @classmethod
    def require_approved_policy(cls, value: bool) -> bool:
        if value:
            raise ValueError("Development gold requires a nonprovisional approved policy")
        return value


class DevelopmentJudgment(LexicalContract):
    query: ScopedRecordReference
    target: ScopedRecordReference
    label: Literal["match", "non_match", "unknown"]
    review: HumanReview

    @model_validator(mode="after")
    def check_pair_scope(self) -> "DevelopmentJudgment":
        if self.query.entity_id == self.target.entity_id:
            raise ValueError("Self judgments are forbidden")
        if self.query.scope_id == self.target.scope_id:
            raise ValueError("Same-company judgments are forbidden")
        return self


class DevelopmentGold(LexicalContract):
    schema_version: Literal["lexical_development_gold.v1"]
    purpose: Literal["development"]
    origin: Literal["human_review"]
    gold_id: Nonblank
    source_snapshot: SourceSnapshotLock
    policy: ApprovedLabelingPolicy
    judgments: list[DevelopmentJudgment] = Field(min_length=1)

    @model_validator(mode="after")
    def check_consistency(self) -> "DevelopmentGold":
        references: dict[str, ScopedRecordReference] = {}
        directed_pairs: set[tuple[str, str]] = set()
        pair_labels: dict[tuple[str, ...], str] = {}
        for judgment in self.judgments:
            for reference in (judgment.query, judgment.target):
                previous = references.get(reference.entity_id)
                if previous is not None and previous != reference:
                    raise ValueError("Record references must have consistent scope and hash")
                references[reference.entity_id] = reference
            directed = (judgment.query.entity_id, judgment.target.entity_id)
            if directed in directed_pairs:
                raise ValueError("Duplicate directed judgments are forbidden")
            directed_pairs.add(directed)
            undirected = tuple(sorted(directed))
            previous_label = pair_labels.get(undirected)
            if previous_label is not None and previous_label != judgment.label:
                raise ValueError("Conflicting identity judgments are forbidden")
            pair_labels[undirected] = judgment.label
        return self
