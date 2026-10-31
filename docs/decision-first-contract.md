# Contract quyết định và verification — SYS-01

Ngày **31/10/2026, Asia/Saigon — K36**. Contract config/result `v5`, protocol
`source_decision.v2`, policy `sellable-sku-2026-10-31.v2`.

Đây là bước contract/controller offline. V5 chưa được nối vào runner ở K36;
`validate_protocol` chủ động từ chối v5 để không rơi vào legacy gọi hai model.
SYS-02 sẽ mở đường thực thi sau khi có kiểm thử E2E tương ứng. Không có API call,
nhãn người hoặc kết luận accuracy mới ở bước này.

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

## Kiểm nghiệm

Fabricated fixtures kiểm ba nhãn không đổi do profile/role chưa verify, source
tamper, Unicode spans, đại lượng tương đương/khác nhau, model digits, pack x6/x12,
advisory không overwrite, checkpoint flag tamper, policy pin và legacy launch guard.
Số đo test cụ thể được ghi ở checklist/nhật ký sau lượt kiểm. Chưa có bằng chứng
quality/cost của v5 trên dữ liệu thật; đây là **SOFTWARE QA**.
