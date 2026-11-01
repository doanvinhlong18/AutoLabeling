"""Fabricated offline acceptance data; never evaluate matching accuracy from this demo."""

import json

from entity_matching.annotation.attribute_tools import (
    ConsistencyPolicy,
    extractor_reference,
    load_attribute_rules,
)
from entity_matching.annotation.contracts import PairReference, VersionedReference, contract_sha256
from entity_matching.annotation.evidence_contracts import EvidenceText, text_sha256
from entity_matching.annotation.labeling_contracts import LabelingBatch, LabelingConfig
from entity_matching.annotation.labeling_pipeline import run_labeling_setup, write_labeling_setup
from entity_matching.annotation.model_provider import ModelReply
from entity_matching.annotation.workset import PreparedWorkItem
from entity_matching.lexical.contracts import ScopedRecordReference


class FixtureLabeler:
    name = "fixture"

    def __init__(self):
        self.requests = []

    def complete(self, *, model, messages, max_tokens, timeout):
        self.requests.append(
            {"model": model, "messages": messages, "max_tokens": max_tokens, "timeout": timeout}
        )
        proposal = {
            "left": [],
            "right": [],
            "comparisons": [],
            "decision": {
                "label": "unknown",
                "reason_codes": ["insufficient_evidence"],
                "evidence_ids": ["left:raw.name", "right:raw.name"],
                "explanation": "Fabricated fixture: identity is intentionally unresolved.",
            },
        }
        value = (
            proposal if model == "claude-sonnet-5-5" else {"action": "final", "proposal": proposal}
        )
        return ModelReply(json.dumps(value), model, 100, 100)


def fabricated_labeling_batch(count=5):
    guideline = "FABRICATED POLICY ONLY: incomplete identity evidence requires unknown."
    policy = ConsistencyPolicy(
        reference=VersionedReference(version="fabricated.v1", sha256=text_sha256(guideline)),
        discriminators=("mass", "pack_count"),
        required_for_match=(),
    )
    items = []
    for index in range(count):
        refs = tuple(
            ScopedRecordReference(
                entity_id=f"fabricated-{index:03d}-{side}",
                scope_id="fabricated-scope-" + side,
                record_sha256=text_sha256(f"fabricated-record-{index}-{side}"),
            )
            for side in ("a", "b")
        )
        pair = PairReference(
            pair_id=f"fabricated-pair-{index:03d}",
            candidate_snapshot_id="fabricated-snapshot",
            retrieval_policy_version="fabricated-retrieval.v1",
            left=refs[0],
            right=refs[1],
        )
        evidence = []
        for side, ref in zip(("left", "right"), refs, strict=True):
            text = f"🧪 Fabricated model F{index} 500 g"
            evidence.extend(
                (
                    EvidenceText(
                        evidence_id=f"fabricated-{index}-{side}-name",
                        record=ref,
                        field="raw.name",
                        status="observed",
                        text=text,
                        text_sha256=text_sha256(text),
                    ),
                    EvidenceText(
                        evidence_id=f"fabricated-{index}-{side}-unit",
                        record=ref,
                        field="trusted_unit_name",
                        status="missing",
                        text=None,
                        text_sha256=None,
                    ),
                )
            )
        items.append(
            PreparedWorkItem(
                pair=pair, purpose="train", review_lane="assisted_review", evidence=tuple(evidence)
            )
        )
    return LabelingBatch(
        data_kind="fabricated",
        source_workset_manifest_sha256="a" * 64,
        guideline=guideline,
        policy=policy,
        extractor=extractor_reference(),
        attribute_rules_sha256=contract_sha256(load_attribute_rules()),
        items=tuple(items),
    )


def labeling_demo(output):
    batch = fabricated_labeling_batch()
    config = LabelingConfig(provider="fixture")
    setup = write_labeling_setup(output, batch, config)
    report = run_labeling_setup(
        output, expected_manifest_sha256=setup["manifest_sha256"], provider=FixtureLabeler()
    )
    return {"validation_scope": "SOFTWARE_FIXTURE_ONLY", "setup": setup, "run": report}
