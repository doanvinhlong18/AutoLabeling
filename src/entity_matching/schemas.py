from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator


def nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("A nonblank string is required")
    return value


Nonblank = Annotated[str, AfterValidator(nonblank)]


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class FieldMapping(StrictModel):
    row_id: Nonblank
    invoice_id: Nonblank
    name: Nonblank
    unit_name: Nonblank
    header_id: Nonblank
    scope_id: Nonblank


class SourceConfig(StrictModel):
    config_version: Literal["source.v1"]
    source_id: Nonblank
    adapter: Literal["tax_json_array"]
    namespace: UUID
    fields: FieldMapping


class DomainPolicy(StrictModel):
    policy_version: Nonblank
    domain: Nonblank
    task_type: Literal["identity_matching", "business_mapping"]
    identity_level: Nonblank
    provisional: bool


class RawRecord(StrictModel):
    source_row_id: Nonblank
    invoice_id: Nonblank
    name: Nonblank
    unit_name: str | None = None


class Evidence(StrictModel):
    field: Nonblank
    text: Nonblank


class AttributeEvidence(StrictModel):
    value: str | None
    status: Literal["observed", "derived", "missing", "ambiguous"]
    evidence: Evidence | None = None
    extractor_version: Nonblank

    @model_validator(mode="after")
    def check_evidence(self) -> "AttributeEvidence":
        if self.status == "missing" and self.value is not None:
            raise ValueError("Missing attributes cannot have a value")
        if self.status != "missing" and (self.value is None or self.evidence is None):
            raise ValueError("Nonmissing attributes require a value and evidence")
        return self


class RawFields(StrictModel):
    name: Nonblank
    unit_name: str | None = None


class NormalizedViews(StrictModel):
    semantic_text: Nonblank
    lexical_key: Nonblank


class Provenance(StrictModel):
    ingest_id: Nonblank
    source_row_position: int = Field(ge=0)


class CanonicalEntity(StrictModel):
    schema_version: Literal["entity.v1"] = "entity.v1"
    entity_id: UUID
    source_id: Nonblank
    source_row_id: Nonblank
    scope_id: Nonblank
    identity_id: None = None
    raw: RawFields
    normalized: NormalizedViews | None = None
    attributes: dict[str, AttributeEvidence] = Field(default_factory=dict)
    provenance: Provenance
    is_synthetic: Literal[False] = False


class Disposition(StrictModel):
    source_row_position: int = Field(ge=0)
    status: Literal["accepted", "quarantined"]
    reason_codes: list[Nonblank] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_quarantine_reason(self) -> "Disposition":
        if self.status == "quarantined" and not self.reason_codes:
            raise ValueError("Quarantined records require a reason code")
        return self


class RunManifest(StrictModel):
    schema_version: Literal["ingest.v1"] = "ingest.v1"
    ingest_id: Nonblank
    source_id: Nonblank
    source_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    headers_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    config_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    input_rows: int = Field(ge=0)
    accepted_rows: int = Field(ge=0)
    quarantined_rows: int = Field(ge=0)

    @model_validator(mode="after")
    def reconcile(self) -> "RunManifest":
        if self.input_rows != self.accepted_rows + self.quarantined_rows:
            raise ValueError("Disposition counts must reconcile")
        return self
