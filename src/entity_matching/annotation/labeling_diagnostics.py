"""Allowlisted, field-level diagnostics; never persist raw inputs or error messages."""

from pydantic import ValidationError

from entity_matching.annotation.evidence_contracts import EvidenceValidationError

FIELDS = frozenset(
    [
        "discriminator",
        "role",
        "unknown_cause",
        "refs",
        "field",
        "issue_code",
        "left",
        "right",
        "facts",
        "comparisons",
        "decision",
        "name",
        "status",
        "value",
        "spans",
        "transformation",
        "version",
        "sha256",
        "evidence_id",
        "text_sha256",
        "start",
        "end",
        "label",
        "reason_codes",
        "evidence_ids",
        "explanation",
        "attribute",
        "attributes",
        "key",
        "source",
        "quote",
        "fact_id",
        "reason_code",
        "relation",
        "policy_rule_id",
        "action",
        "proposal",
        "tool",
        "record",
        "evidence",
        "policy",
        "extractor",
        "purpose",
        "schema_version",
    ]
)
ERROR_TYPES = frozenset(
    [
        "json_invalid",
        "missing",
        "extra_forbidden",
        "string_type",
        "string_too_short",
        "string_too_long",
        "string_pattern_mismatch",
        "int_type",
        "int_parsing",
        "greater_than",
        "greater_than_equal",
        "less_than",
        "less_than_equal",
        "literal_error",
        "tuple_type",
        "list_type",
        "model_type",
        "model_attributes_type",
        "value_error",
        "too_short",
        "too_long",
        "enum",
        "frozen_instance",
    ]
)
SOURCE_CODES = frozenset(
    [
        "source_alias",
        "source_hash",
        "source_span",
        "source_side",
        "source_value",
        "source_quote",
        "source_status",
        "source_names",
        "source_record",
        "source_consistency",
        "source_unknown",
    ]
)


def safe_path(location):
    """An extra key or a custom-validator location can itself contain private text."""
    parts = []
    for part in location:
        if type(part) is int and 0 <= part <= 100000:
            parts.append(f"[{part}]")
        elif isinstance(part, str) and part in FIELDS:
            parts.append("." + part)
        else:
            parts.append(".*")
    return "$" + "".join(parts)


def validation_diagnostics(error, *, prefix=()):
    if isinstance(error, ValidationError):
        rows = []
        for entry in error.errors(include_input=False, include_context=False, include_url=False):
            code = entry["type"] if entry["type"] in ERROR_TYPES else "schema_other"
            family = (
                "format"
                if code == "json_invalid"
                else "required_field"
                if code == "missing"
                else "type"
                if code.endswith("_type") or code == "int_parsing"
                else "contract"
            )
            rows.append(
                {
                    "family": family,
                    "validator_code": code,
                    "field_path": safe_path(prefix + tuple(entry["loc"])),
                }
            )
        return rows
    if isinstance(error, EvidenceValidationError):
        code = error.diagnostic_code
        code = code if code in SOURCE_CODES else "source_unknown"
        return [
            {
                "family": code.removeprefix("source_"),
                "validator_code": code,
                "field_path": safe_path(prefix + error.field_path),
            }
        ]
    return [
        {"family": "contract", "validator_code": "schema_other", "field_path": safe_path(prefix)}
    ]


def safe_finish_reason(value):
    return (
        value if isinstance(value, str) and value in {"stop", "length", "incomplete"} else "other"
    )


def safe_stop_reason(value):
    if value is None:
        return None
    return (
        value
        if isinstance(value, str)
        and value
        in {"end_turn", "max_tokens", "stop_sequence", "tool_use", "pause_turn", "refusal"}
        else "other"
    )
