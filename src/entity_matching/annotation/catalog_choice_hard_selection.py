"""Opt-in teacher selection of five evidenced, distinct candidates from ten."""

from typing import Literal

from pydantic import Field, model_validator

from entity_matching.annotation.contracts import AnnotationContract
from entity_matching.catalog.source import encoded
from entity_matching.schemas import Nonblank

Slot = Literal["A", "B", "C", "D", "E", "F", "G", "H", "I", "J"]
HARD_PROMPT_VERSION = "catalog_choice_hard_selection.v1"
HARD_INSTRUCTION = """
Bạn nhận đúng 10 ứng viên A-J. Ngoài assessments đủ cả 10, thêm training_selection:
{"status":"selected","selected_slots":["A","C","F","H","J"],
 "selection_reasons":{"A":"lý do chọn A", "C":"...", "F":"...", "H":"...", "J":"..."},
 "duplicate_groups":[{"members":[{"slot":"B","quote":{"field":"name","text":"trích nguyên văn"}},
 {"slot":"C","quote":{"field":"name","text":"trích nguyên văn"}}],"reason":"bằng chứng cùng SKU và quy cách"}],
 "reason":"giải thích ngắn cách chọn năm"}.
Ví dụ slot chỉ minh họa cấu trúc, không phải đáp án. Không có trùng thì duplicate_groups=[].
Giữ ứng viên supported nếu có; không bỏ mã khớp để tạo NONE. Nếu nhiều mã cùng SKU,
chọn một đại diện, ghi nhóm nghi trùng và trích bằng chứng từng mã; không xóa danh mục.
Ưu tiên các negative KHÓ: gần giống query nhưng có thuộc tính phân biệt xung đột được trích dẫn.
Chọn 5 mã thuộc 5 hàng hóa/quy cách khác nhau; không chọn hai đại diện của cùng nhóm trùng.
Ưu tiên supported/excluded có bằng chứng trước open. Chỉ bổ sung open khi không đủ mã đã xác nhận;
open vẫn là chưa rõ, không phải non_match. Mỗi slot được chọn phải có selection_reasons tương ứng.
Nếu sau rà trùng không còn đủ 5 hàng hóa phân biệt: status="insufficient_distinct",
selected_slots=[], selection_reasons={}, vẫn ghi duplicate_groups và đánh giá đủ cả 10.
Mọi quote phải xuất hiện duy nhất trong đúng trường nguồn. Chỉ trả JSON.
"""


class DuplicateQuote(AnnotationContract):
    field: Nonblank
    text: Nonblank = Field(repr=False)


class DuplicateMember(AnnotationContract):
    slot: Slot
    quote: DuplicateQuote


class DuplicateGroup(AnnotationContract):
    members: tuple[DuplicateMember, ...] = Field(min_length=2, max_length=10)
    reason: Nonblank = Field(repr=False)


class TrainingSelection(AnnotationContract):
    status: Literal["selected", "insufficient_distinct"]
    selected_slots: tuple[Slot, ...] = Field(max_length=5)
    selection_reasons: dict[Slot, Nonblank] = Field(repr=False)
    duplicate_groups: tuple[DuplicateGroup, ...] = Field(max_length=10)
    reason: Nonblank = Field(repr=False)

    @model_validator(mode="after")
    def check_shape(self):
        expected = 5 if self.status == "selected" else 0
        if len(self.selected_slots) != expected or len(set(self.selected_slots)) != expected:
            raise ValueError("Selection must contain five distinct slots or no resolved selection")
        if set(self.selection_reasons) != set(self.selected_slots):
            raise ValueError("Every selected slot needs a reason")
        return self


def validate_selection(context, candidates, reply):
    from entity_matching.annotation.catalog_choice_teacher import (
        TeacherValidationError,
        _validated_span,
    )

    selection = reply.training_selection
    if selection is None:
        raise TeacherValidationError("missing_training_selection")
    states = {item.slot: item.state for item in reply.assessments}
    parent = {slot: slot for slot in candidates}

    def find(slot):
        while parent[slot] != slot:
            slot = parent[slot]
        return slot

    def join(left, right):
        parent[find(left)] = find(right)

    signatures = {}
    for slot, entry in candidates.items():
        signature = encoded(entry.fields)
        if signature in signatures:
            join(slot, signatures[signature])
        else:
            signatures[signature] = slot
    duplicate_evidence = []
    for group in selection.duplicate_groups:
        slots = [member.slot for member in group.members]
        if len(set(slots)) != len(slots) or not set(slots) <= candidates.keys():
            raise TeacherValidationError("invalid_duplicate_group")
        evidence = []
        for member in group.members:
            evidence.append(
                {
                    "canonical_id": candidates[member.slot].canonical_id,
                    "evidence": _validated_span(candidates[member.slot], member.quote),
                }
            )
            join(slots[0], member.slot)
        duplicate_evidence.append(
            {"members": evidence, "reason": group.reason, "review_status": "pending"}
        )
    components = {}
    for slot in candidates:
        components.setdefault(find(slot), []).append(slot)
    for slots in components.values():
        if {states[slot] for slot in slots} >= {"supported", "excluded"}:
            raise TeacherValidationError("duplicate_state_conflict")
    selected = selection.selected_slots
    if selection.status == "insufficient_distinct":
        if len(components) >= 5:
            raise TeacherValidationError("unsubstantiated_insufficient_distinct")
    else:
        if len({find(slot) for slot in selected}) != 5:
            raise TeacherValidationError("selected_duplicate_candidates")
        positive_components = {find(slot) for slot, state in states.items() if state == "supported"}
        retained = {find(slot) for slot in selected if states[slot] == "supported"}
        if not positive_components <= retained:
            raise TeacherValidationError("positive_omitted_from_selection")
        available = len({find(slot) for slot, state in states.items() if state != "open"})
        selected_resolved = sum(states[slot] != "open" for slot in selected)
        if selected_resolved < min(5, available):
            raise TeacherValidationError("unnecessary_open_selection")
    return {
        "selection_status": selection.status,
        "training_candidate_ids": [candidates[slot].canonical_id for slot in selected],
        "selection_reasons": {
            candidates[slot].canonical_id: reason
            for slot, reason in selection.selection_reasons.items()
        },
        "duplicate_groups": duplicate_evidence,
        "selection_reason": selection.reason,
        "indistinguishable_candidate_groups": [
            [candidates[slot].canonical_id for slot in slots]
            for slots in components.values()
            if len(slots) > 1
        ],
        "hardness_validation": "source_quotes_and_selection_constraints_only",
    }
