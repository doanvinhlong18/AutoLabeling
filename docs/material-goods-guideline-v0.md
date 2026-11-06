# Guideline v0 — annotation có thuộc tính và evidence

Version: **material_goods.evidence_guideline.v0**, 29/10/2026. **DRAFT FOR CALIBRATION**.
Đây là bản mới cho G01; không thay bytes/hash của guideline, approvals, calibration
release hoặc proposals v1 đã seal. Không tự cấp quyền gửi nguồn hoặc publish gold.

## Task và evidence

Catalog–catalog khác công ty, cặp vô hướng, identity mức sellable SKU. Cùng loại,
cùng tổng lượng, có thể thay thế hoặc cùng tên không đủ để cùng SKU. Tenant scope,
record identity và hashes luôn giữ ở backend; internal code không là global model.

Evidence MVP chỉ `raw.name` và `trusted_unit_name` với trạng thái observed/missing/
untrusted. Chỉ observed có giá trị được phép dùng. Category/specs/converted units,
giá, quantity giao dịch, nhà cung cấp, web và precedent không thuộc evidence v0.
Few-shot chỉ lấy từ fabricated hoặc development policy-examples có version, không test.

## Thuộc tính và offsets

- Mỗi fact: name, status, value, spans; transformed facts có transformation version/hash.
- `observed`: value đúng nguyên substring của một nguồn; không sửa Unicode hay dấu phẩy.
- `derived`: có source spans và phép biến đổi versioned; ví dụ `0,5 kg` → đại lượng chuẩn.
  Có reference phép biến đổi chưa chứng minh phép tính đúng; G03 kiểm semantics.
- `missing`: value=null, không span. `ambiguous`: value=null, có spans chỉ chỗ mơ hồ.
- Span `[start,end)` theo Unicode code points trên text gốc với text hash. Không dùng byte
  offsets, UTF-16 code units hoặc offsets của text đã normalize. UI JS cần chuyển đúng.
- Python xác nhận substring; model không phải lặp quote. Span đúng chưa chứng minh giá
  trị là brand/model thật: số `500` trong `M500` không tự là khối lượng hoặc kích thước.
- Không bắt mọi nhóm hàng đủ một checklist thuộc tính chung. Thứ gì phân biệt SKU phụ
  thuộc policy/category đã chốt; thiếu quan trọng không được đoán hoặc tự điền mặc định.

## Nhãn và so sánh

| Label | Điều kiện |
|---|---|
| match | Evidence đủ hỗ trợ cùng identity theo policy, không bỏ qua xung đột phân biệt |
| non_match | Có evidence đáng tin của khác biệt phân biệt identity |
| unknown | Evidence thiếu hoặc còn mâu thuẫn; không đồng nghĩa negative |

Comparison `equal/different/not_comparable` là phân tích, không tự là label. Thiếu hoặc
ambiguous không được so là khác. Cùng unit không đủ match; khác unit không tự non_match.
Brand/model/variant/material/size/color/pack chỉ là discriminators theo rule được khóa,
không do LLM tự phong. Mã khác giữa hai doanh nghiệp có thể chỉ là internal codes.

`500 g` và `0,5 kg` tương đương khối lượng nếu có evidence về cùng đại lượng. `2x500g`
và `1x1kg` bằng tổng lượng nhưng khác cấu trúc pack; theo policy pack-SKU nháp thì khác
SKU nếu những thông tin đó thực sự mô tả pack bán. `0,5 mm` khác `0,7 mm` khi cùng một
loại kích thước phân biệt SKU. Không diễn giải thông số khác nghĩa như cùng đại lượng.
`x12` cần đủ context nhận ra pack count; `X12` trong mã model phải giữ khả năng ambiguous.
`cai/chiếc`, `hop/hộp` chỉ là từ vựng đơn vị cần context, không chứng minh pack conversion.

## Kiểm tra và routing

1. Schema, source/scope/hash hoặc span sai → technical reject; không sinh unknown giả.
2. Thiếu thuộc tính hoặc model/rule disagreement → warning/human review, chưa biết bên sai.
3. Policy conflict đủ chắc → block/review, không auto đổi nhãn bằng rule không được duyệt.
4. Policy chưa rõ → policy_review; lưu blocked/unresolved phù hợp, không thêm reason mới
   vào unknown v1 hoặc giả đây là thiếu dữ liệu.
5. LLM output không phải human acceptance. Agent có thể giữ/sửa dựa evidence cũ đọc đúng;
   không ép phải tìm evidence mới. Failure/timeout/credit không là semantic judgment.

## Review, QA và guideline changes

Calibration/reference và test: hai initial judgments mù với model và với nhau; adjudicate.
Train: một người duyệt toàn bộ; người thứ hai duyệt ca rủi ro và mẫu ngẫu nhiên. Mỗi
assignment giữ mode/exposure hashes, timing và revisions. Xem proposal rồi không thể
đổi cờ để nhận là blind. Người/authority chưa phân lịch là NOT_SET, không phải approval.

10k chỉ gồm unique natural resolved human-reviewed pairs đạt protocol của partition.
Unknown, unresolved, failure, synthetic và silver chưa review từng cặp không tính quota.
Class/hard floors và QA/audit thresholds đóng từ development trước production.

Đổi guideline tạo version/hash mới, giữ judgments cũ bất biến. Editorial change chỉ
được compatible sau impact review có reference; semantic change cần re-review phạm vi
bị ảnh hưởng. Không biết phạm vi → toàn partition/batch liên quan. Nếu held-out đã được
xem để sửa policy, cần đánh dấu evaluation bị ảnh hưởng và protocol/release mới.

## Các quyết định còn mở

- Danh sách discriminator theo nhóm hàng và aliases nghiệp vụ: cần calibration.
- Quota match/non_match/hard, allocations và audit/error/CI thresholds: NOT_SET.
- Lịch primary reviewer, adjudicator, QA/release authority: NOT_SET, không tự bổ nhiệm.
- API keys đang khóa theo yêu cầu người dùng: mọi G01 tests offline; live G05 NOT_RUN.

Nguồn kỹ thuật: `annotation/evidence_contracts.py`; fixtures
`.local-tests/fixtures/evidence_annotation_cases.v1.json`; protocol nháp
`configs/annotation/gold_10k_protocol.draft.json`. Không dùng fixtures làm gold thật.
