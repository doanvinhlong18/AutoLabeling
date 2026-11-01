import json

from entity_matching.annotation.attribute_tools import (
    ConsistencyPolicy,
    extractor_reference,
    load_attribute_rules,
)
from entity_matching.annotation.contracts import PairReference, VersionedReference, contract_sha256
from entity_matching.annotation.evidence_contracts import EvidenceText, text_sha256
from entity_matching.annotation.labeling_contracts import LabelingBatch
from entity_matching.annotation.workset import PreparedWorkItem
from entity_matching.lexical.contracts import ScopedRecordReference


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


def fixture_batch(left=None, right=None, unit=None):
    batch = fabricated_labeling_batch(1)
    item = batch.items[0]
    evidence = []
    for e in item.evidence:
        side = "left" if e.record == item.pair.left else "right"
        text = (left if side == "left" else right) if e.field == "raw.name" else unit
        if text is not None:
            e = EvidenceText.model_validate_json(
                json.dumps(
                    {
                        **e.model_dump(mode="json"),
                        "text": text,
                        "text_sha256": text_sha256(text),
                        "status": "observed",
                    }
                )
            )
        evidence.append(e)
    return batch.model_copy(
        update={"items": (item.model_copy(update={"evidence": tuple(evidence)}),)}
    )
