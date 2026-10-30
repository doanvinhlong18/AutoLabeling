# Diagnostics theo field/attempt và protocol dev–confirmation

Ngày kiểm: 30/10/2026, Asia/Saigon. Nhật ký `2026-10-30/K06`.
Lần này thực hiện diagnostics offline bằng fabricated fixtures; không gọi API mới.
Không có kết quả Haiku hoặc nhãn tham chiếu người được tạo tự động.

## 1. Xác nhận và sửa cách diễn giải số cũ

### Source không được retry

Ở run Sonnet→Opus cũ, chỉ schema_invalid/output_truncated đủ điều kiện retry;
source_invalid dừng ngay. Vì vậy 14 source-invalid calls ở LLM ứng với 14 cặp dừng
vì source tại LLM; 2 calls ở Agent ứng với 2 cặp dừng vì source tại Agent.
Cột calls đếm mọi lần gọi, không chỉ lần cuối; cột cặp đếm outcome cuối duy nhất.

Trong 38 cặp có retry: 15 đủ review, 23 thất bại. Phân rã 23 cặp thất bại:

| Kết thúc | Số cặp | Diễn biến |
|---|---:|---|
| Schema invalid | 21 | Có retry nhưng kết thúc vẫn lỗi schema |
| Source invalid tại LLM | 1 | LLM schema_invalid → retry source_invalid |
| Source invalid tại Agent | 1 | LLM schema_invalid → retry accepted → Agent source_invalid |

14 cặp source-invalid còn lại không có retry. Không có source error nào được retry
để thử phục hồi. Vì vậy nhận xét về hiệu quả retry không áp dụng trực tiếp cho nhóm
source. Ba Agent schema failures không có retry vì labeler đã dùng lượt của cặp.

**Hồ sơ lỗi trước và sau retry khác nhau:** LLM first pass có 21 schema / 13 source;
kết thúc 9 schema / 14 source. Agent first pass 20 schema / 2 source, kết thúc
12 schema / 2 source. Không kết luận contract LLM thiên lỗi nguồn chỉ từ bảng cuối;
khả năng retry khác nhau theo loại lỗi là một nguyên nhân tạo chênh lệch.

### Truncation: có kiểm runtime, chưa lưu native reason lịch sử

Adapter HH Tech đọc stop_reason; end_turn ánh xạ finish_reason=stop. Runtime kiểm
finish_reason và stop_reason, sẽ ghi output_truncated cho max_tokens/length.
Ledger nguồn có 215 calls, không có code output_truncated, incomplete_response hay
provider_error. Tuy nhiên nó **không có cột finish_reason/stop_reason** để đối soát
native response sau chạy; raw reply lỗi cũng không lưu. Kết luận đúng: không có
truncation được đường kiểm hiện tại ghi nhận; không tuyên bố đã lưu 215 native
end_turn values hay đã kiểm lại raw response. Không thể backfill dữ kiện bị thiếu.

## 2. Diagnostics đã triển khai

SQLite calls và calls.json thêm metadata nullable:

- stage_call_index: thứ tự call trong cùng cặp và role; turn_index tách Agent tool
  turn; turn_attempt phân biệt lần đầu/retry của từng turn.
- retry_budget_scope=shared_pair, retry_remaining_before, retry_disposition:
  retry_scheduled / retry_budget_exhausted / not_retryable / accepted / tool_completed.
- finish_reason và stop_reason từ ModelReply, chỉ lưu giá trị allowlist hoặc other;
  không lưu nội dung tự do. NULL là chưa có giá trị, không phải end_turn.
- validation_errors_json: danh sách lỗi gồm target, family, validator_code, field_path.
  target=response_schema dùng đường dẫn trên response; analysis_binding dùng đối
  tượng analysis chuẩn hóa, ví dụ $.left.facts[0].spans[0].text_sha256.

Các nhóm schema: format/json_invalid, required_field/missing, type, contract.
Các nhóm source: alias, hash, span, side, value, status, names, record, consistency.
Pydantic errors được ghi từng field khi parser trả loc; custom validator ở root
có thể chỉ cho đường dẫn `$`, không tự đoán field. Source validation vẫn fail-fast:
ghi field đầu tiên gây dừng, không khẳng định đã liệt kê tất cả lỗi tiềm ẩn trong reply.

Không lưu raw output, input, ctx hoặc error message. Mã lỗi/field name allowlist;
extra key và location động được thay bằng `*`. Không đưa dữ liệu lỗi thô vào retry.
Thông điệp retry và số lượt cho phép **chưa đổi** để tách instrumentation khỏi thay
đổi prompt/contract. Thêm metadata không làm nhãn pass validator trở thành nhãn đúng.

Fixture tests kiểm parse lỗi cả hai role, nhiều field errors, secret trong extra key,
alias không tồn tại, sai hash, span bounds, cite nhầm phía, value không khớp quote,
truncation/retry và exhausted shared budget. Legacy rows thêm cột vẫn NULL, không
được gán stop reason hoặc attempt history giả.

**Ảnh hưởng version:** code hash đã thay đổi. Setup/run cũ vẫn được giữ nguyên và
không gọi lại; launcher cũ sẽ bị chặn nếu pin implementation không khớp. Cần setup
mới khi làm Haiku/Sonnet hoặc upgrade có audit, không sửa chữ ký cũ tại chỗ. Review
HTML đã xuất vẫn có thể mở. Chưa hoàn tất model/key binding G05i.

## 3. Protocol chốt theo góp ý người dùng

### Mẫu và lượt lặp

- Khóa tập dev 40 cặp cho so sánh theo cặp (nằm trong yêu cầu 30–50), mọi cấu hình
  cùng evidence; mỗi cấu hình ít nhất hai lượt, run ID riêng. 40 là kế hoạch,
  **chưa chọn cặp/chưa xuất manifest** trong task diagnostics này.
- Giữ Agent Sonnet cố định để so Haiku/Sonnet labeler; compact được thử riêng.
  Thứ tự/chạy song song/cap phải ghi trước. Smoke 5–10 chỉ kiểm binding/quyền/usage.
- Để riêng 40 cặp confirmation chưa xem output hoặc dùng để chỉnh contract/prompt/
  router; khóa config trước khi mở kết quả. Ưu tiên tách record/component với dev.
  Không dùng confirmation để tinh chỉnh rồi vẫn gọi là xác nhận độc lập.
- Đây là dev + confirmation cho pilot; không thay held-out test cuối của dataset.
  Mẫu 40 chỉ sàng lọc khác biệt lớn. Lặp cùng cặp không tăng số cặp độc lập; cặp
  chia sẻ record/component cũng cần được phản ánh trong uncertainty.

### Retry: chọn phương án log riêng, chưa đổi budget

Giữ budget một lượt dùng chung như baseline, nhưng ghi riêng call/retry trước/sau
của mỗi role và lý do mất quyền retry; báo cả first-pass và final. Đây là lựa chọn
"hoặc ghi riêng và báo cả hai" người dùng cho phép. Không âm thầm đổi thành một
retry mỗi role vì sẽ đổi số call/budget và làm phép so không còn cùng protocol.
Nếu muốn thử budget riêng, tạo nhánh cấu hình khác sau khi baseline được đo.

### Mẫu số và báo cáo

- End-to-end dùng **40** làm mẫu số cho mỗi cấu hình/lượt: hỏng ở LLM hoặc Agent
  đều tính pipeline failure. Không loại cặp hỏng để so quality/cost giữa cấu hình.
- Báo conditional riêng: Agent failure / số cặp thật sự tới Agent, kèm chính mẫu
  số đó; Agent first-pass không nhận cặp LLM chưa qua.
- Báo labeler first-pass failures/40, pipeline final failures/40; Agent first-pass
  failures/Agent-entered. Không gọi chung tất cả là một tỷ lệ lỗi.
- Khi có reference, báo end-to-end correct/40 (không có output tính không thành
  công) và correctness conditional trên cặp có output riêng. Unknown đúng theo
  reference là judgment đúng nhưng không tăng quota resolved gold.
- Paired table và delta theo cùng cặp; báo từng lượt và biến động lặp, confidence
  interval phù hợp phụ thuộc. Chênh nhỏ/không rõ thì mở rộng mẫu mới theo kế hoạch,
  không tuyên bố tương đương. Không coi calls/retries/lượt lặp là mẫu độc lập mới.
- Chi phí, tokens, p50/p95 và wall time báo cùng mẫu số/cap, kể cả các cặp thất bại.

### Reference hai người và giá trị Agent

Hai người gán **mù độc lập** cho toàn bộ 40 dev, dùng guideline/evidence cùng phiên
bản; không thấy nhãn model hoặc lời giải thích của người kia trước khi chốt draft.
Sau đó adjudicate bất đồng, giữ unresolved nếu chưa thể chốt. Thời gian/khó thực tế
cần đo; không coi ít cặp là chắc chắn tốn ít công.

So labeler và Agent với reference để đếm sai→đúng, đúng→sai, cùng đúng, cùng sai và
unknown transitions. Thiếu final output tính failure, không tự chốt thành unknown.

**Năm nhãn Agent đổi thuộc run 100 cũ, không chắc đều nằm trong 40 dev.** Muốn kiểm
cả năm thì chuẩn bị thêm blind diagnostic review của năm cặp đó, hoặc đối chiếu
nếu có overlap. Ghi rõ đó là mẫu được chọn vì Agent đổi nhãn, không dùng riêng nó
để ước lượng hiệu quả Agent toàn bộ dữ liệu. Không kéo các cặp này vào confirmation.
Reference/packet selection chưa được xuất và chưa có người review trong task này.

## 4. Trạng thái và việc tiếp theo

- Diagnostics: triển khai, kiểm bằng fixtures; không API.
- Protocol: cập nhật; dev/confirmation manifests, hai packet mù, người review và
  model/key binding còn pending. Không tuyên bố đã có 80 cặp reference.
- Tiếp theo: kiểm model/key offline, chọn/khóa mẫu đúng partition/lane, xuất packet
  mù bằng contract phù hợp; rồi smoke và benchmark theo budget đã định.

Kiểm chứng implementation: `uv sync --locked` PASS; focused diagnostics/evidence/
pipeline **64 passed**; `uv run --locked pytest -q` **956 passed, 1 skipped**
(Windows symlink permission); Ruff check và format toàn repo **PASS, 165 files**.
Các kiểm tra này xác nhận phần mềm/fixture, không đánh giá độ đúng matching thực.
