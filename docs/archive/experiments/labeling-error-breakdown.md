# Bảng lỗi và thiết kế so sánh theo cặp

Ngày kiểm: 30/10/2026, Asia/Saigon. Nhật ký `2026-10-30/K05`.
Đính chính/bổ sung K06: [diagnostics và protocol dev–confirmation](labeling-diagnostics-and-paired-protocol.md).
Source errors không được retry; bảng sau retry không đại diện hồ sơ lỗi lượt đầu.
Native stop_reason chưa được lưu trong ledger cũ; diagnostics mới không backfill.
Nguồn: SQLite read-only `data/annotation/labeling-timing-100-v1/run/ledger.sqlite3`,
`results.json` cùng thư mục và code `labeling_runtime.py`. Không gọi API mới.
Run nguồn là Sonnet labeler / Opus Agent; chưa có số đo Haiku.

## 1. Kết quả cuối theo giai đoạn — đơn vị cặp

| Giai đoạn | Cặp tới giai đoạn | Dừng vì schema_invalid | Dừng vì source_invalid | Qua giai đoạn |
|---|---:|---:|---:|---:|
| LLM / Sonnet | 100 | 9 | 14 | 77 |
| Agent / Opus | 77 | 12 | 2 | 63 |
| Toàn pipeline | 100 | 21 | 16 | 63 |

23/100 dừng ở LLM; 14/77 dừng ở Agent, tức 18,2% số cặp thực sự tới Agent.
37/100 là lỗi kỹ thuật sau retry, không phải tỷ lệ gán nhãn sai ngữ nghĩa.
Hai hàng giai đoạn không có cùng mẫu số; 77 cặp Agent là nhóm đã được LLM chọn qua
validator, không phải một mẫu độc lập để so năng lực hai model.

## 2. Theo loại lỗi người dùng yêu cầu — đơn vị calls trừ khi ghi khác

| Loại | LLM / Sonnet | Agent / Opus | Mức xác định |
|---|---:|---:|---|
| Format / JSON parse thuần | Chưa tách | Chưa tách | Có thể nằm trong schema_invalid |
| Contract/schema, gồm parse và custom validation | 30 | 29 | Có 59 calls bị từ chối; không được gọi cả 59 là format thuần |
| ID / alias / hash / span nguồn | Chưa tách | Chưa tách | Có thể nằm trong source_invalid; chưa biết từng nhóm bao nhiêu |
| Binding/source/technical consistency gộp | 14 | 2 | Có 16 calls source_invalid; không đồng nhất với lỗi ID |
| Truncation được logger nhận diện | 0 | 0 | Không có code output_truncated trong run này |
| Provider / model mismatch / usage failure được ghi nhận | 0 | 0 | Không có các code này trong ledger run |
| Semantic: nhãn match/non_match/unknown sai theo người | NOT_MEASURED | NOT_MEASURED | Chưa có reference người; không được ghi 0 |

Format và ID là các phân nhóm chưa biết của hai nhóm gộp, không cộng các hàng thành
tổng lỗi mới. Validator có thể chặn một số vi phạm consistency/policy, nhưng pass
validator không chứng minh đúng nhãn. Không có policy_review_required được ghi nhận
trong run này; điều đó không phải bằng chứng mọi quyết định đều đúng policy.

## 3. First pass và retry — đơn vị calls

| Vai trò / lượt | Accepted | Schema invalid | Source invalid | Tổng |
|---|---:|---:|---:|---:|
| Sonnet lần đầu | 66 | 21 | 13 | 100 |
| Sonnet retry | 11 | 9 | 1 | 21 |
| Opus lần đầu | 55 | 20 | 2 | 77 |
| Opus retry | 8 | 9 | 0 | 17 |
| Tổng | 140 | 59 | 16 | 215 |

140 accepted calls không phải 140 cặp, vì một cặp đủ review có hai accepted calls.
First-pass validity ở Sonnet là 66/100; ở Agent là 55/77. Sau retry, kết quả giai
đoạn tương ứng 77/100 và 63/77; chưa có đo độ đúng nhãn.

**Retry budget hiện dùng chung cả cặp:** max_technical_retries=1. Ba trong 20 Agent
first-pass schema failures không có Agent retry, vì lượt retry đã dùng ở labeler.
Đây là hành vi có chủ đích giới hạn chi phí, nhưng phải công khai khi so cấu hình:
labeler lỗi nhiều hơn có thể làm Agent mất cơ hội sửa. Không tự tăng budget để sửa
triệu chứng; ghi retry_available, retry_used_by_role và lý do không retry.

## 4. Thứ tự sửa đề xuất

1. **Chẩn đoán an toàn trước:** lưu stage, attempt_index, error_family, validator_code,
   field_path đã chuẩn hóa, retry_remaining và outcome. Với Pydantic, chỉ lấy mã lỗi
   được allowlist và đường dẫn theo schema; không log input, context, message tự do
   hoặc raw response. Field path có dữ liệu động phải thay bằng placeholder.
2. **Binding/key/model trước test mới:** role và credential không gắn cứng vào tên
   model; fixture kiểm cả hai key tách biệt. Giữ dữ liệu nguồn và checkpoint cũ.
3. **Dựa lỗi field thật để sửa contract/prompt:** 14/16 source failures ở labeler
   đáng ưu tiên kiểm, nhưng chưa có bằng chứng lỗi ID chiếm đa số. 59 schema failures
   cũng cần phân biệt parse, kiểu, required field và custom validator trước kết luận.
4. **Compact output/provenance backend:** là phương án giảm gánh cho model; phải so
   như nhánh riêng. Giữ source/policy validation, không ép lỗi thành unknown.
5. **Chưa ưu tiên tăng output cap hoặc retry:** truncation được ghi nhận bằng 0;
   thêm cap không xử lý bằng chứng lỗi đang có. Semantic phải đợi người đánh giá.

## 5. Protocol so Haiku/Sonnet cập nhật theo góp ý người dùng

- Smoke 5–10 cặp chỉ kiểm quyền model, binding key, usage và khả năng xuất contract;
  không dùng để kết luận chênh lệch tỷ lệ lỗi.
- Khóa **một tập 30–50 cặp**, đề xuất 40, trước khi xem output; lưu manifest/evidence
  hash và dùng cùng các cặp trong tất cả cấu hình/lượt. Không chọn lại cặp theo kết quả.
  Mẫu thử kỹ thuật có thể là train; kết luận chất lượng cần reference dev mù, không held-out.
- Mỗi cấu hình chạy ít nhất **hai lượt độc lập**, cùng prompt/config/tool/retry/concurrency;
  không resume để thay thế lượt lặp vì checkpoint sẽ bỏ qua cặp đã xử lý. Có run ID
  riêng và ghi lượt/sequence/time window, counterbalance thứ tự cấu hình để giảm nhiễu tải.
- Muốn so riêng **labeler Haiku với Sonnet**: đánh giá first-pass labeler trên cùng
  cặp và protocol, hoặc giữ **Sonnet Agent cố định** cho cả hai cấu hình. So
  Haiku→Sonnet với Sonnet→Opus chỉ kết luận về hai pipeline, không tách tác động labeler.
- Model trước, compact sau; thay router là nhánh riêng. Chỉ thay một yếu tố trong
  từng phép đối chiếu; không dùng output model cũ làm reference đúng/sai.
- Ví dụ 40 cặp × 2 model-labeler × 2 lượt = **160 lần xử lý cặp-cấu-hình**;
  chưa kể smoke, Agent, retry và nhánh compact. Đây là thiết kế, chưa phải lệnh chạy
  hay ngân sách tiền đã chốt. Cần cap request/token và meter trước khi thực hiện.
- Báo cáo first-pass và lỗi cuối riêng, bảng paired: cả hai pass, chỉ Haiku fail,
  chỉ Sonnet fail, cả hai fail. Đo delta lỗi, tokens, tiền, latency và biến động giữa lượt.
  So semantic chỉ khi có nhãn người. Retry/call không được coi là mẫu độc lập.
- Báo khoảng bất định phù hợp dữ liệu theo cặp; lượt lặp cùng cặp không làm cỡ mẫu
  độc lập tăng từ 40 thành 80. Nếu cặp chia sẻ record/component, ghi phụ thuộc đó
  và tránh CI giả định độc lập quá mạnh. 30–50 cặp là pilot, không đảm bảo đủ power
  phát hiện chênh lệch nhỏ. Không kết luận ngang nhau chỉ vì chưa thấy khác biệt.

Trạng thái: **ANALYSIS_ONLY**. Chưa sửa runtime, chưa tạo batch mới, chưa gọi API.
