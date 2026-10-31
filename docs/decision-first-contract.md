# Contract quyết định và verification — SYS-01

Ngày **31/10/2026, Asia/Saigon — K36**. Contract config/result `v5`, protocol
`source_decision.v2`, policy `sellable-sku-2026-10-31.v2`.

K36 hoàn thành contract/controller offline. **K37 đã nối labeler-only V5 vào
runner hiện có**, chỉ cho `reviewer_mode=off`. Advisory runtime vẫn bị chặn trước
dispatch, chờ SYS-03. Không có API trả phí, nhãn người hay kết luận accuracy mới.
Giao diện và import duyệt V5 chưa nối, thuộc SYS-06.

**Cập nhật K39:** UI/import V5 đã nối, xem [hướng dẫn reviewer](review-v5-operator-guide.md).
Các mô tả “chưa có” ở K37 dưới đây là checkpoint lịch sử, không trạng thái hiện tại.

## Điều tra luồng cũ

| Điểm trong v4 | Hành vi đã xác nhận | Thiết kế v5 |
|---|---|---|
| `labeling_minimal_policy.role_value` | Role phần lớn cần anchor tường minh trước quote | Exact quote xác nhận nguồn; role chưa chứng minh ghi `unverified` |
| `decision_gate` | Role/coverage/namespace chưa xác nhận làm `accepted=False` | Tách source error, semantic contradiction, warning và unverified; không có boolean chứng nhận nhãn đúng |
| `requirements_for_item(...fallback_common=True)` | Profile thiếu vẫn có common required | Generic policy có applicability, không ép required rỗng hay required toàn bộ thành bằng chứng identity |
| `run_compact_pair` | Gọi Agent cho mọi proposal nguồn hợp lệ, patch có thể hạ nhãn | Contract reviewer nullable; advisory không sửa `chosen_machine_label` |
| `MinimalLabelingResult` và exporter | `review_ready` cần cả hai judgments | V5 không kế thừa contract hai model; SYS-02/06 phải hỗ trợ reviewer chưa chạy thật |
| Routing compact | Gate đỏ/scope chưa xác nhận làm `policy_review` | Mọi proposal vẫn chờ người duyệt; chưa verify không tự là policy gap hay unknown |

V4 thường giữ proposal rồi gắn hold, không phải mọi gate đỏ tự đổi nhãn. Những
lần hạ nhãn đã đo còn đến từ Agent. Không sửa lịch sử để quy mọi unknown cho regex.

## Phân loại kết quả controller

| Loại | Ví dụ | Xử lý |
|---|---|---|
| Hard error kỹ thuật/nguồn | Sai JSON/enum, citation thiếu tên hai phía, non_match không có hai claim cùng role, quote không có/không unique, hash/span/tenant sai | Không tạo chosen label; source failure không gọi Agent; retry kỹ thuật phải có cap ở runtime |
| Semantic contradiction có điều kiện | Hai quote có cùng giá trị sau đổi 500 g = 0,5 kg; role mass nhưng quote đơn vị thể tích | Gắn cờ riêng, giữ proposal để người kiểm; phép tính không chứng minh role hay label truth |
| Warning | Unit unavailable, scope chưa được xác minh | Không đoán unit/pack; không đổi nhãn chỉ vì flag |
| Unverified | Role chỉ do model khai, identity chưa được người xác minh, profile chưa hỗ trợ | Giữ nhãn đề xuất, không giả role_verified hay certainty |
| Policy gap/abstention model khai | `unknown_cause=policy_unclear/missing_identity/...` | `model_reported_unverified`; không coi model khai là controller đã chứng minh thiếu evidence |
| Human/release | Người chưa quyết định; chưa QA | `not_reviewed`, `not_released`, `gold_approved=false` bất biến trong machine artifact |

Non_match cần hai quote **cùng role được model đề xuất** trên hai phía. Quote đúng
nguồn không đồng nghĩa discriminator đúng nghĩa. Hiện chưa có independent role
verifier trong v5, nên tất cả claim đều `role_verified=false`; đây là giới hạn rõ
ràng, không dùng explicit anchor như điều kiện được đề xuất nhãn.

## JSON labeler

```json
{
  "label": "non_match",
  "reason_code": "identity_conflict",
  "evidence_ids": ["L0", "R0"],
  "discriminator": [
    {"source": "L0", "role": "mass", "quote": "500 g"},
    {"source": "R0", "role": "mass", "quote": "700 g"}
  ]
}
```

Match chỉ cần label/reason/citations; unknown thêm `unknown_cause` bắt buộc.
Không chép toàn bộ attributes, không explanation/confidence/hash/offset do model
sinh. Controller tìm quote unique và tính span theo Unicode code point trên nguồn
nguyên bản. Quote không unique là lỗi binding, không tự chọn vị trí đầu tiên.
MVP không hỗ trợ claim bằng fact ID trong contract mới; extractor/caching vẫn có
thể tái dùng phía controller ở SYS-02, không ép model lặp lại output extractor.

Policy có generic path và ba hướng dẫn nhóm nhỏ (đồ uống, bút, ống). Chỉ cấp nhóm
liên quan khi controller có hint; nhóm thiếu đi generic, không tự đoán taxonomy.
Policy dùng JSON canonical hash để cùng nội dung CRLF/LF không drift; mọi nội dung
policy thay đổi vẫn phải có pin/version mới. Các ví dụ hiện rỗng; không đưa test gold
hay các ca business vào policy.

## Artifact và migration

- `proposal` giữ quyết định gốc, `verification` bind hash proposal/policy và spans.
- `chosen_machine_label` bằng proposal trong advisory mode. Agent có thể challenge
  hoặc đề nghị nhãn khác nhưng không tự thay quyết định đã chọn.
- `execution_status` complete/failed/interrupted tách human/release. Failed không
  có chosen label; nguồn hỏng không được biến thành unknown ngữ nghĩa.
- `reviewer_status=not_requested` có `reviewer=null`; không copy proposal giả Agent.
- Checkpoint verifier tính lại từ item/evidence/policy, không tin flags tự lưu.
- Config/result v1–v4 vẫn parse theo version cũ; serialized shape/hash không đổi.
  Không chuyển runs/packets/approvals cũ sang v5. Implementation pin của setup cũ
  sẽ phát hiện code checkout đã đổi như cơ chế hiện có; không re-pin run cũ cho chạy lại.
- Registry mới: [completion_gates.v2.json](../configs/annotation/completion_gates.v2.json).
  Registry là kế hoạch/gate, không phải quyền chi tiền hoặc phê duyệt scale.

## Runtime labeler-only — K37

Template [sonnet_labeler_only.v5.json](../configs/annotation/sonnet_labeler_only.v5.json)
dùng Sonnet, reviewer off, tối đa50 cặp/100 calls/600k tokens, output512, request12k
bytes, một technical retry. Đây là template, không tự tạo launch hoặc gọi API.
Runner≤100 cặp vẫn giữ nguyên; chưa có coordinator10k SYS-05.

- Dùng lại CLI `prepare-labeling`, `labeling-preflight`, `run-labeling`, ledger,
  transactional reservation và worker pool cũ. Mỗi setup mới pin code/config/batch.
- Chuẩn bị V5 tạo guideline từ policy v2 đã pin và group hint explicit trong config
  (`null` là generic). Không đọc guideline legacy rồi âm thầm bỏ qua khi dispatch;
  setup từ chối batch có guideline/reference không đúng policy mới.
- Payload chỉ bốn source aliases với text/status: không gửi giá, specs, category,
  ID nghiệp vụ, toàn bộ facts hoặc verifier gate. Policy là system instructions,
  record text là untrusted data. Group hint là cấu hình, không evidence sản phẩm.
- Controller tái dùng extractor/cache có record/scope/evidence/policy/rules binding;
  facts phục vụ diagnostics, không đưa inventory vào prompt hoặc giả role proof.
- `reviewer_mode=off` chỉ kiểm key LLM; không yêu cầu/đọc key Agent. Non-live CLI
  chỉ preflight, không kiểm key. HTTP giả xác minh đúng role/model/header/cap.
- Chỉ schema/truncation được retry có cap; source failure không retry/không gọi
  Agent; semantic unknown và contradiction không được retry để ép resolved.
- Mọi attempt có field diagnostics/first-pass/usage/stop reason; usage thiếu giữ
  token reservation uncertain, dừng. Không tự replay provider/ambiguous dispatch.
- Resume bỏ qua complete và đánh dấu interrupted cho dispatch chưa rõ. Tính lại
  source checks từ checkpoint; không tin flags được lưu hoặc advisory giả.
- Scheduler dùng trạng thái nội bộ `review_ready`; artifact V5 ghi execution
  `complete`, human `not_reviewed`, release `not_released`. Ready không phải gold.

Xuất riêng `results.json`, `calls.json`, `report.json`, `machine_manifest.json`.
Report Agent off/0call, quality metrics của Agent not-applicable; không gọi zero
Agent calls là100% lỗi Agent. VND `null`, chỉ dùng meter ngoài. File JSON có evidence
quotes/spans là private artifact. CLI output báo cáo aggregate, không raw replies.

**Chưa có ở K37:** reviewer HTML/import V5, pagination10k, coordinator/global
multi-batch budget, human reference và live quality/cost measurements. Không xuất
review packet v4 giả để dùng UI cũ. `import-labeling-review` V5 từ chối rõ cho tới SYS-06.

## Kiểm nghiệm

Fabricated fixtures kiểm ba nhãn không đổi do profile/role chưa verify, source
tamper, Unicode spans, đại lượng tương đương/khác nhau, model digits, pack x6/x12,
advisory không overwrite, checkpoint flag tamper, policy pin và legacy launch guard.
Số đo test cụ thể được ghi ở checklist/nhật ký sau lượt kiểm. Chưa có bằng chứng
quality/cost của v5 trên dữ liệu thật; đây là **SOFTWARE QA**.

K37:58 contract/E2E PASS; full1.139 PASS/1 Windows symlink skip (150,38s), Ruff và
format PASS. Private smoke2/frozen40 từ đúng frozen selection cũ đã qua offline
setup/source/code/policy preflight,0API. Manifest setup lần lượt
`9d729bf5f84921cfdc29e2012c5d8a3ec59c8bb2c33646a363459c5ef2581a13` và
`fb91dade2fa0dcc9c46f2d29bd27ed895afb3b6f93efc56412776dac2c50f657`.
Launch nằm tại `artifacts/labeler-only-v5-2026-10-31-k37/`; không chuyển chúng vào Git.
Những bundle này vẫn là train/dev đã exposure, không tạo reference người mới.
