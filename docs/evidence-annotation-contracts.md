# G01 — contracts và fixtures cho annotation có evidence

Ngày 29/10/2026. **Offline foundation, không phải release production**.
Modules mới độc lập với assisted/blind v1 đã seal. Không đổi schema/hashes hoặc
relabel artifacts cũ. `evidence_analysis.v1` chưa nối vào provider/controller/form.

## Những gì đã implement

| Contract | Ràng buộc |
|---|---|
| evidence_text.v1 | Explicit record/scope/hash, field allowlist, status; unavailable không lộ giá trị |
| EvidenceSpan | `[start,end)` không rỗng, hash text, Unicode code point trên bytes/text gốc |
| AttributeFact | observed phải đúng một span; missing/ambiguous không assert value; derived có transform ref |
| evidence_analysis.v1 | Pair cross-company ordered; unique facts/comparisons, decision/reasons và evidence hai phía |
| extraction_cache_key.v1 | Record/text/unit state/extractor/config/policy đều góp vào digest |
| pair_workflow_state.v1 | Execution, human review, release/routing tách riêng; failure không có label |
| sampling_inclusion.v1 | Frame/hash, corpus/candidate population, purpose, stratum, probability explicit |
| policy_change.v1 | Version/bytes mới; semantic change yêu cầu review, editorial compatibility cần impact ref |

`validate_analysis_sources` revalidate contracts, kiểm record/hash, span, exact observed
values và name citations cả hai phía; public error không chứa text/IDs. Reference
đến transformation/policy chưa xác nhận phép biến đổi đúng; semantic tools/validator ở G03.
Không tự suy match vì hai extracted values bằng nhau. Contract release-approved yêu cầu
QA/approval references nhưng **không chứng minh authority**, G08 phải verify provenance.

## Dữ liệu/model contract

- Backend giữ ID/scope/source/record hash. Khi tích hợp provider, map sang aliases;
  không chuyển toàn contract backend sang prompt để vô tình gửi identifiers.
- Mỗi record có facts duy nhất theo thuộc tính. Attribute không có là missing,
  không ngầm điền pack=1, brand hoặc unit. Ambiguous phải cite đúng đoạn gây mơ hồ.
- Số đo chuẩn hóa dùng derived + transform version; observed phải giữ đúng nguồn,
  ví dụ dấu phẩy `0,5` không tự được đổi thành `0.5` trong observed value.
- So sánh khác/giống không được dùng khi một phía missing/ambiguous. Derived vẫn cần
  semantic validation trước khi coi comparison là đáng tin hoặc dùng policy block.
- JSON schema có thể xuất từ `EvidenceAnalysis.model_json_schema()`; cần version mới
  nếu đổi contract. Không sửa schemas cũ chỉ để nhận output model không hợp lệ.

Ví dụ fact **fabricated** khi tên nguồn chứa `M500`:

```json
{
  "name": "manufacturer_model",
  "status": "observed",
  "value": "M500",
  "spans": [
    {"evidence_id": "E_LEFT_NAME", "text_sha256": "<sha256-cua-text-goc>", "start": 8, "end": 12}
  ],
  "transformation": null
}
```

Offsets trên chỉ minh họa; dùng substring thực tế, không copy offsets của ví dụ sang
nguồn khác. UTF-16 JS/UTF-8 bytes có thể lệch khi có emoji hoặc combining marks.

## Protocol/decision ledger nháp

`configs/annotation/gold_10k_protocol.draft.json` mô tả D01–D03, roles, QA/escalation,
retry và budget fields. Null là NOT_SET, không phải 0 hoặc approval. `api_calls_enabled`
false theo việc user khóa keys; **đây chưa là provider runtime enforcement**, chỉ
ghi trạng thái vận hành. G05 cần explicit preflight permit/budget/stop rules.

Phân công chắc chắn mới là planned reviewers Sơn/Long; primary schedule, adjudicator,
QA/release approver chưa xác nhận. Không tự gán các vai trò đó cho người dùng.

## Fixtures và cách nghiệm thu

12 cases trong `.local-tests/fixtures/evidence_annotation_cases.v1.json` đều fabricated.
Case expectations minh họa guideline v0, không phải nhãn business và không chứng minh
extractor đã chạy. G03 phải implement rồi chạy các expectations riêng theo loại check:

- Đại lượng tương đương và khác kích thước, nhưng full pair label theo identity policy.
- Model M500/X12 không bị đọc thành mass/pack.
- Unit viết tắt/không dấu, `x12`, pack count/per-unit/total quantity.
- Missing/untrusted, ambiguity và đại lượng không chuyển đổi được.
- Emoji/Unicode combining giữ offsets và text hash.

```powershell
uv sync --locked
uv run --locked pytest -q .local-tests/test_evidence_contracts.py
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
```

Full tests dùng mock/fabricated fixtures; không chạy live smoke, không đọc `.env`,
không dùng held-out hoặc tạo gold. Runtime cache, semantic extraction/validator,
UI timing/backup và release engine vẫn là các task khác trong checklist.
