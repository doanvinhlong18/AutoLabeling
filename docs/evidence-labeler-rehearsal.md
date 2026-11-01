# G05a — Diễn tập schema evidence và retry offline

## Mục tiêu và phạm vi

`annotation.evidence_rehearsal.rehearse_labeler` nối contracts G01, extractor/cache
G03 và validator ba mức thành một luồng development có thể kiểm thử. Luồng chỉ
chấp nhận đúng kiểu `FixtureTape`, chứa phản hồi JSON giả lập trong bộ nhớ. Không
có provider callback, HTTP client, CLI chạy dữ liệu thật hay đọc API key.

Đây là G05a offline, **chưa hoàn thành G05**. Tên record/scope phải có tiền tố
`fabricated-`; đây là quy ước fixture, không phải bằng chứng dữ liệu tổng hợp hay
cơ chế cấp quyền dùng dữ liệu. Chỉ dùng fixture tự soạn trong repository.

Luồng pilot `assisted-sku-json.v2` và sealed artifacts giữ giao thức hiện có.

## Hành vi đã triển khai

1. Revalidate sources, scope, canonical pair, evidence IDs và policy text/hash trước
   khi tiêu thụ phản hồi. Sai preflight trả `blocked`, không hỏi model sửa nguồn.
2. Extract mỗi record qua `ExtractionCache`; gửi raw name/unit theo trạng thái,
   facts xác định, guideline và JSON schema. Không gửi backend record/scope IDs.
   Model chỉ dùng alias `left:raw.name`, `right:trusted_unit_name`, v.v.
3. JSON trả về gồm `left`, `right` (các AttributeFact), `comparisons`, `decision`.
   Backend gắn lại record identity, purpose development, policy và extractor
   version. Model không có trường để tự cấp scope, approval hoặc provenance.
4. Kiểm exact span/hash/alias rồi gọi `validate_consistency`. `warning` được giữ
   trong result để định tuyến sau; `policy_block` trả blocked, giữ proposal để
   điều tra, không tự đổi nhãn. Không kết luận gold hoặc nhãn đúng từ validator.
5. JSON/schema sai hoặc truncated được sửa tối đa một lần. Repair chỉ gửi mã
   `schema_invalid` hoặc `output_truncated`, không đưa exception/raw reply cũ vào
   prompt. Source/hash/reference sai bị chặn ngay. `unknown` hợp lệ hoàn thành sau
   một lượt; không retry vì muốn lấy nhãn resolved.
6. Retry chia sẻ giới hạn calls, total tokens, request bytes, output tokens và
   thời gian. Trước mỗi lượt dự trữ input = UTF-8 bytes + 512 và output tối đa;
   usage giả lập vượt reservation bị từ chối. Tape đã dùng không được chạy lại.

Các attempt đã parse/validate lưu request/response SHA-256, outcome và usage,
không lưu raw output. Lỗi usage/deadline sau khi tiêu thụ reply kết thúc ngay,
chưa tạo attempt record; số request vẫn nằm trong tape của test. Tape có chứa
prompt và chỉ dùng trong test, không phải log vận hành để phát hành. Trace bền
vững cho mọi thất bại sau dispatch phải làm khi nối provider thật.

## Kiểm chứng và giới hạn

Chạy `uv run --locked pytest -q tests/test_evidence_rehearsal.py`.
17 cases kiểm first-pass/repair, unknown, truncation, source violations, Unicode
code points, privacy của diagnostics, caps, policy block và chống replay tape.
Nghiệm thu 29/10/2026: full suite 847 passed, 1 skipped (Windows symlink permission);
`uv sync --locked`, Ruff check/format và `git diff --check` PASS.
Chưa đo first-pass validity, recovery rate hoặc matching accuracy trên dữ liệu thật.

`cost_usd=null`: không có measured API cost. Caps hiện là phần diễn tập token/time;
chưa có dollar reservation hoặc giá model vì không gọi provider trả phí. Thời gian
được kiểm trước/sau phản hồi đồng bộ, không chứng minh hủy request mạng đang chạy.
Cache là in-memory, chưa đo cache hit từ provider.

## Phần còn lại của G05

- Nối adapter Sonnet thật với execution permit, payload approval, model/endpoint
  allowlist và dollar reservation; không bật chỉ nhờ đổi tên provider/config.
- Ghi trace mọi dispatch/failure; xử lý usage thiếu, timeout, finish reason và
  model trả về khác model yêu cầu. Không tự retry cả paid batch.
- Đảm bảo rules/config/prompt được pin và kiểm lại khi reload. Harness hiện dùng
  rules v1 trên filesystem, chưa thay thế manifest runtime.
- Nối Agent/router và artifact publisher theo schema mới; chưa có Opus/tool loop
  trong harness này. Kiểm tương thích loader độc lập trước tạo artifact thật.
- Khi key/budget/approval sẵn sàng: chạy 50 rồi development calibration, ghi chi
  phí riêng LLM/Agent và chọn thresholds trên dev. Không dùng held-out để tune.
