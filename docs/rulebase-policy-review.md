# Review đề xuất rulebase và policy tên/unit

Ngày kiểm: 30/10/2026, Asia/Saigon. Nhật ký `2026-10-30/K08`.
Phạm vi: review thiết kế, đọc guideline/code và thống kê metadata của 40 cặp đã khóa.
Không gọi API, không đổi policy/extractor/nhãn, không thay tập so sánh.

## Kết luận

Đồng ý hướng rulebase có evidence và human review để giảm API. Chưa nên triển khai
nguyên bản các rule quyết định. Giữ phân biệt missing/conflict và cấu trúc pack;
sửa điều kiện unit, tính đầy đủ theo SKU và thứ tự admissibility trước conflict.

## Hai trường hợp chính

**Tên trùng, thiếu unit một phía:** không mặc định match + unit_unverified. Tên phải
tự cung cấp đủ bằng chứng về identity/variant/sellable pack theo policy của nhóm hàng,
hoặc có định danh được policy công nhận thực sự tới cấp SKU. Nếu tên đã xác nhận đủ,
thiếu trường unit riêng không nhất thiết chặn match. Nếu cấp bán/pack còn chưa rõ thì
unknown; flag không bù được bằng chứng. Không lấy đơn vị có vẻ cơ bản như chai/cái/kg
để suy ra pack=1 hay quy cách bán của record bên kia. Ngược lại, unit hộp/thùng một
phía cũng không tự bắt unknown nếu tên cả hai đã mô tả đủ cùng pack rõ ràng.

**Pepsi và Pepsi 1.5L:** đồng ý unknown khi evidence chỉ có vậy. Nếu unit quan sát
đúng record bên mơ hồ ghi chai 1.5L thì có thể trích volume từ đó, giữ nguồn/spans.
Khớp volume mới giải quyết một chiều; vẫn cần xét biến thể và pack trước match.
Tên và unit cùng một record mâu thuẫn thì không tùy ý chọn giá trị thuận cho match.
Extractor hiện chưa parse số đo trong unit tổng hợp, chỉ chuẩn hóa nguyên chuỗi
unit bằng từ điển. Ngoại lệ này là năng lực cần bổ sung/kiểm, chưa có sẵn.

## Các điểm sửa trong bảng 19 tình huống

| Mục | Đánh giá / sửa cần thiết |
|---|---|
| 1, điều kiện R-M | Tập thuộc tính đã trích không phải tập identity đầy đủ. Hai bên cùng thiếu không biến missing thành equal. Cần profile theo nhóm hàng và variant/sellable-pack; brand + một thuộc tính hoặc model rõ chưa là điều kiện đủ phổ quát. |
| 2 | Đảo từ/alias có thể tương đương, nhưng từ điển viết tắt/loại bỏ token phải version và có scope. Không xóa token được coi là quảng cáo khi nó có thể là tên dòng/phiên bản. |
| 3–4 | Chỉ so cùng vai trò thuộc tính và cùng cấp pack. Tổng 1 L không xác nhận cùng SKU với 2×500 ml. Đúng phép đổi đơn vị không tự cho match. |
| 5–7 | Conflict chỉ quyết định khi role thuộc tính, alias và policy discriminator đã rõ. Brand khác manufacturer không phải hai brand khác nhau; category/type chưa chuẩn hóa không phải conflict chắc chắn. |
| 8 | Thiếu thuộc tính quan trọng thường unknown nếu không có bằng chứng khác đủ để match/non_match. Thuộc tính tùy chọn thiếu một phía không tự veto match. |
| 9–10 | Đồng ý generic/ambiguous thường unknown; nếu một discriminator độc lập đã rõ khác biệt thì vẫn có thể non_match. Không dùng câu chữ chung làm luật phủ mọi bằng chứng khác. |
| 11 | Sửa thành unknown + flag nếu chỉ biết unit cái/hộp khác nhau. observed/trusted xác nhận nguồn trường, không chứng minh cách đếm/cấp bán. Chỉ non_match khi chứng minh bán lẻ 1 chiếc so hộp 12 chiếc cùng base product và policy phân biệt pack. Phù hợp guideline hiện tại mục 3.8/CAL-19. |
| 12 | Đồng nghĩa unit chỉ cho unit_equal, không cho SKU_equal. Từ điển có thể cần scope theo domain. |
| 13 | Không dùng giá trị unit untrusted làm evidence, nhưng giữ trạng thái/provenance. Không thay bằng giả định unit mặc định. |
| 14 | Kiểm mâu thuẫn nội bộ trước khi dùng chính field đó để quyết định conflict cross-record. Chuyển review/unknown khi mâu thuẫn ảnh hưởng quyết định; không để R-N dùng nguồn đang xung đột. |
| 15 | x12 một phía không đủ để suy bên kia x1. Unit cái/chai đơn thuần chưa chứng minh single-item offer. Cần evidence số lượng/cấp bán cụ thể, nếu không unknown. |
| 16–17 | Đồng ý route ca khó trong MVP; LLM chỉ phân tích evidence được phép, không giải quyết thiếu evidence/policy bằng kiến thức đoán. Có thể cần human/policy review thay vì gọi nhiều model. |
| 18 | Chỉ mã nội bộ cross-company thường unknown; mã có namespace/định nghĩa identity đáng tin có thể có thông tin. Không gom mọi chuỗi mã vào unknown hoặc tự coi chúng là global model code. |
| 19 | Đồng ý không tự hoán vị kích thước. Ý nghĩa chiều/orientation phải có evidence/policy; hỏi LLM không tự tạo ra quy tắc hay kích thước còn thiếu. |

## Thứ tự rule nên sửa

1. Technical/source integrity: lỗi hash/binding/scope là reject, không phải unknown.
2. Evidence admissibility: xác định field dùng được, ambiguity và mâu thuẫn nội bộ
   liên quan, role của số đo, pack hierarchy và policy còn thiếu.
3. R-N: discriminator conflict chắc chắn bằng các field dùng được → non_match.
4. R-M: identity coverage đủ theo profile, values tương đương, pack rõ → match.
5. R-U: thiếu bằng chứng thật không thể giải quyết bằng các tool được phép → unknown.
6. Còn lại → extractor hỗ trợ/LLM; chỉ Agent khi có hành động hữu ích; human/policy
   review nếu thiếu evidence hoặc thiếu định nghĩa, không lặp API để ép resolved.

Thứ tự conflict trước match hợp lý, nhưng phải sau kiểm chất lượng evidence.
R-U không kích hoạt chỉ vì regex không trích được: not_extracted khác với nguồn
không ghi. LLM vẫn có thể đọc thuộc tính hiện diện nhưng extractor không hỗ trợ.

## Khoảng cách với implementation hiện tại

- Extractor xác định hỗ trợ manufacturer_model theo ngữ cảnh rõ, một số số đo/pack
  và unit; chưa có bộ brand/product_type/color đủ để áp toàn bộ bảng. Không suy từ
  fixture pass rằng precision extractor trên catalog đã đủ cho rule auto-decision.
- ConsistencyPolicy có discriminators và required_for_match, nhưng runtime batch
  chưa có profile identity đầy đủ theo từng nhóm hàng được nghiệm thu. Giá trị
  required_for_match trống không chứng minh mọi proposal match đều đủ evidence.
- Unit được chuẩn hóa từ toàn chuỗi trusted_unit_name; composite chai 1.5L chưa
  được parse thành volume. Unit_alias different chỉ là kết quả so unit, không nhãn.
- Reason contract hiện chỉ chấp nhận identity_supported / identity_conflict /
  insufficient_evidence / evidence_conflict. Các attr_agree, unit_unverified,
  size_conflict… là đề xuất mới, không nhét trực tiếp vào reason_codes v1 vì sẽ
  tạo schema_invalid. Nên thiết kế detail_codes/quality_flags version riêng, ánh xạ
  về reason coarse hiện có khi phù hợp; không đổi artifact cũ.
- Review-ready contract/UI hiện cần initial LLM và Agent. Rule-only sẽ cần contract
  riêng hoặc mở rộng result provenance: labeler=rule, rule_id/version, agent_status=
  not_invoked, zero actual API calls. Không giả tạo hai model judgments để qua validator
  hoặc hiển thị Agent đã review khi thực tế không gọi.

## Đo và thí nghiệm

Thống kê offline trên **40 historical-ready cặp đang review**, không phải pool63k:

| Trạng thái unit | Cặp |
|---|---:|
| Cả hai observed | 30 |
| Cả hai missing | 1 |
| Một observed, một untrusted | 1 |
| Một observed, một missing | 8 |
| Trong 8 cặp trên: tên bằng sau NFC/trim/casefold | 3 |

Tên bằng sau xử lý này không đồng nghĩa raw text giống 100%. Các count không xác
nhận đúng/sai SKU hoặc đại diện prevalence pool; 40 đã được chọn từ run thành công.
Không sửa nhãn tám cặp hoặc gán chúng thành match bằng rule mới trong lần review này.

Đo per-rule support, coverage, precision/CI và false_unknown/missed_resolvable trên
reference adjudicated. Rule ít support vẫn chưa đủ bằng chứng để tự quyết dù chưa
thấy lỗi. Đo cả tương tác khi rule ưu tiên khác nhau và lỗi ngoài router; không chỉ
test từng rule riêng. Dùng dev để chỉnh, giữ confirmation/held-out khóa.

Giữ human review theo protocol. API tiết kiệm phải tính trên số calls thực kể cả
retry/Agent, và chi phí mỗi cặp resolved được nghiệm thu; nhiều unknown rẻ không tự
đáp ứng quota 10k. False match và false non_match đều phải báo, ưu tiên rủi ro theo
mục tiêu thay vì mặc định rule non_match luôn an toàn.

Hai lượt Sonnet→Opus và Haiku→Sonnet trên đúng40 giữ cùng evidence/policy/prompt
theo từng phép so; không bật rulebase giữa chừng. Rulebase là nhánh ablation riêng.
Nếu phê duyệt guideline mới, version và re-review cặp bị ảnh hưởng, không sửa nhãn
hay guideline của bundle cũ âm thầm.

**Đề xuất chốt:** trước mắt dùng rules làm attribute evidence + flags/router. Sau
calibration mới mở auto-decision cho từng rule cụ thể đạt chất lượng; R-M mở sau cùng.
Chưa implement rule engine hoặc thay chuẩn match trong task review này.
