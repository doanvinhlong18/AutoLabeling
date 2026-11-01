# Guideline gán nhãn VTHH — bản nháp để calibration

Version: `material_goods.guideline.draft.v1`, 26/10/2026. **DRAFT, chưa được nghiệp vụ/nhóm phê duyệt.** Không thay `configs/domains/material_goods.json`; config hiện tại vẫn provisional. Expected labels trong fixtures dưới đây minh họa policy nháp, không là business gold.

## 1. Task giả định và identity level

Task đã chọn theo ủy quyền của Sơn ngày 26/10: **cross-company catalog identity, unordered pairs** tương thích data/candidate hiện tại. Mỗi record có source identity/scope riêng; việc khác company không làm mất tenant restrictions. Detailed policy và exact matcher interface vẫn cần nhóm chốt.

Giả định identity là **sellable SKU**: cùng hàng hóa ở cùng biến thể/quy cách bán. Brand/manufacturer khi có evidence rõ, model, vật liệu/kích thước/màu liên quan, số lượng mỗi pack và cấu trúc pack là tiêu chí identity nếu domain cần. Model hoặc tên trùng một mình không chứng minh mọi thuộc tính bị thiếu đều trùng.

Đây là nơi nhóm phải review: có cần coi hai đơn vị bán/quy cách khác là cùng hàng cơ sở hay SKU khác? Nháp hiện phân biệt pack SKU, không tự áp cho business mapping hoặc product-family matching.

## 2. Quyết định theo evidence

| Judgment | Khi dùng | Reason code v1 |
|---|---|---|
| `match` | Evidence đủ xác nhận các tiêu chí identity của hai phía tương đương theo policy | `identity_supported` |
| `non_match` | Evidence đáng tin cho thấy khác một tiêu chí identity phân biệt SKU, không chỉ thiếu giá trị | `identity_conflict` |
| `unknown` | Thiếu evidence quan trọng hoặc source evidence còn mâu thuẫn | `insufficient_evidence`, `evidence_conflict` |

Reviewer cite evidence hai phía, không chỉ nhập label/rationale. Name similarity, BM25/RRF, repeated names và số model đồng ý không là ground truth. Unknown được giữ riêng; rejected proposal không mặc định non_match.

## 3. Quy tắc đọc bằng chứng

1. Kiểm đúng records/snapshot/policy/scope/hashes. Sai quyền/source/hash là BLOCK/REJECT kỹ thuật, không phải một judgment unknown để vượt gate.
2. Đọc name và trusted-unit/quality/evidence được phép. Unit có owner khác scope là untrusted, không dùng giá trị raw đó để khẳng định pack hoặc identity.
3. Giữ model digits và dấu thập phân. Có thể đối chiếu 500 g=0.5 kg hoặc 4 m=400 cm khi đây là physical quantity được quan sát, không phải transaction quantity.
4. Phân biệt pack count và per-unit quantity: 2×500 g và 1×1 kg có cùng tổng nhưng là cấu trúc pack khác theo nháp SKU này.
5. Mã nội bộ tenant không là model/manufacturer code toàn cục. Mã trùng không tạo match; mã khác không tự non_match nếu identity evidence khác đủ.
6. Thiếu brand/model/size/color/pack quan trọng không được đoán từ kiến thức LLM. Tên “xanh”, alias hoặc abbreviation mơ hồ giữ ambiguity theo context.
7. Source name/specification mâu thuẫn thì ghi evidence_conflict và chuyển adjudication/lookup được phép; không chọn tùy tiện field thuận cho nhãn mong muốn.
8. Unit names khác một mình chưa đủ non_match nếu chưa biết conversion/pack semantics. Các khác biệt rõ ràng về pack count có evidence đủ thì áp policy SKU đã chốt.
9. No-hit là retrieval outcome, không phải pair label hoặc catalog-wide no-match. Timeout/model/tool error là execution status riêng, không negative.
10. Không dùng giá/contact/invoice IDs làm shortcut identity; không log raw values, gửi provider hoặc truy scope ngoài quyền.

## 4. Calibration examples giả

Nguồn đầy đủ: [annotation_calibration_cases.json](../tests/fixtures/annotation_calibration_cases.json). Tất cả brand FBR-A/FBR-B, model, mã và sản phẩm là fabricated. Phân bố 6 match / 8 non_match / 6 unknown phục vụ cover rules, **không là prevalence thật** hoặc bộ evaluation độc lập.

| ID | Tình huống | Expected theo nháp |
|---|---|---|
| CAL-01 | Cùng brand/model/màu/ngòi/pack, khác thứ tự mô tả | match |
| CAL-02 | Unicode tổ hợp/NFC, các tiêu chí identity trùng | match |
| CAL-03 | Túi 500 g và túi 0.5 kg, cùng SKU/pack | match |
| CAL-04 | Dài 4 m và 400 cm, cùng kích thước/pack | match |
| CAL-05 | Hộp 2×500 g và hộp 2 gói mỗi gói 500 g | match |
| CAL-06 | Khác mã nội bộ nhưng full identity evidence trùng | match |
| CAL-07 | Khác model chính thức, không alias được biết | non_match |
| CAL-08 | Cùng dòng model nhưng ngòi 0.5/0.7 mm khác | non_match |
| CAL-09 | Màu xanh dương và đỏ được quan sát rõ | non_match |
| CAL-10 | Gói 1 cây và hộp 12 cây | non_match |
| CAL-11 | Đường kính thực 20/25 mm khác | non_match |
| CAL-12 | Túi 1 kg và túi 500 g | non_match |
| CAL-13 | Hai manufacturer/brand riêng, không alias | non_match |
| CAL-14 | Hộp 2×500 g và hộp 1×1 kg, cùng tổng khác pack | non_match |
| CAL-15 | Mô tả chung thiếu brand/model/variant | unknown |
| CAL-16 | Tên/model trùng nhưng thiếu variant/pack quan trọng | unknown |
| CAL-17 | Unit cross-scope, pack evidence còn thiếu | unknown |
| CAL-18 | Cùng local code và tên chung giữa tenants | unknown |
| CAL-19 | Cây/hộp khác nhưng thiếu pack/conversion | unknown |
| CAL-20 | Name và specification nội bộ mâu thuẫn | unknown |

Ví dụ không chứng minh extractor hoặc model đã xử lý được những case này. Nhãn expected cần được nhóm review, đặc biệt CAL-07/08/11/14 phụ thuộc cách định nghĩa model/variant và SKU.

## 5. Workflow calibration/human review đề xuất

- Hai reviewer đọc cùng guideline nhưng đưa judgments ban đầu độc lập, không thấy model proposal/nhãn người kia. Dùng packet/version/purpose đã khóa.
- Bắt đầu development calibration 40–60 pairs thật khi có approval và nguồn hợp lệ; con số là planning đề xuất, chưa là allocation được nhóm nhận.
- Report raw agreement, 3×3 confusion, Cohen's kappa cho hai reviewers, unknown/missing và class/slice disagreements. Kappa undefined phải NOT_ESTIMABLE; agreement cao không thay correctness.
- Adjudicator xử lý bất đồng; lưu initial judgments và revisions append-only, chưa đủ evidence tiếp tục unknown. Không một người review hai lần rồi gọi độc lập.
- Sửa guideline bằng version mới và re-calibrate development nếu cần. Held-out không sửa rules/prompt/threshold hoặc dùng examples.
- Ngưỡng quality/coverage/CI, reviewer roles/capacity, adjudicator và actual policy approval là **TBD**. Guideline nháp chưa cho phép publish gold hay gọi provider.

Liên quan: [experiment contract](gold-v1-experiment-contract.md), [annotation contracts](annotation-contracts.md), [candidate→gold](candidate-to-gold-flow.md).
