# Sonnet–Opus tối ưu trên bộ40 — 30/10/2026, K14–K16

**Cập nhật K18:** Haiku–Sonnet đã chạy sau user đổi key; xem
[đánh giá hai pipeline](optimized-two-pipelines40-results.md). Phần dưới giữ kết
quả và trạng thái tại K16; bước đổi key/chạy Haiku–Sonnet bên dưới đã thực hiện.

User đã ủy quyền Codex review40 cũ rồi chạy Sonnet–Opus mới. Review AI đã khóa
trước run mới, không nhập vào quyết định Sơn/Long hoặc gọi là human/gold reference.
Không sửa prompt/config/code sau review. Chưa chạy Haiku–Sonnet hoặc lượt2.

## Kết quả chính

| Chỉ số trên cùng40 | Cũ | Sonnet–Opus mới |
|---|---:|---:|
| Cặp đủ kết quả kỹ thuật | 40 | 40 |
| Non_match / unknown / match | 6 / 34 / 0 | 12 / 28 / 0 |
| Calls | 91 | 85 |
| Input tokens (gồm cached) | 923.964 | 333.812 |
| Output tokens | 48.301 | 9.102 |
| Median tổng call time/cặp | 38,633s | 12,976s |
| Processing wall của run40 | Không có số riêng tương thích | 153,531s |
| Pair processing wall p50 / p95 | Không đo tương thích | 13,000s / 21,313s |
| Đồng thuận với review Codex assisted | 35/40 | 39/40 |

Input giảm63,87%, output81,16%, tổng token64,73%, median call-sum66,41%.
Không suy mức giảm tiền từ token: tariff từng role/cache-write/read và meter VND
chưa được cung cấp. Cũng không lấy 18phút của run100 làm baseline wall cho run40.

Sonnet40 calls:154.504 input/4.781 output; Opus45 calls:179.308 input/4.321 output.
Cache read258.371, cache creation20.242, uncached55.199 input tokens. Local extraction
cache6 hits/80 requests,74 entries; không nhầm local cache với provider billing cache.
Requested/returned model binding đúng cả85 calls. Các tên model là ID gateway trả
về, chưa có xác thực độc lập về backend thực sự của gateway.

Smoke trước R1 tách riêng:2 cặp đầu,4 calls,15.106 input/381 output,15,453s processing.
Tổng hoạt động trả phí trong lần này gồm smoke+R1:89 calls,348.918 input/9.483 output,
358.401 tokens; không cộng smoke vào mẫu số40 hoặc giả smoke độc lập về cặp.

## Review nhãn và giới hạn chất lượng

Codex review trước run:29 unknown/11 non_match, confidence riêng từng cặp.
Nhãn mới khác nhãn cũ ở17/19/28/34/35/36, đều unknown→non_match.

- Cặp17/34/36: cùng hãng, model máy khác rõ; nhãn cũ quá dè dặt khi coi mọi mã
  model có thể là mã nội bộ. Nhãn mới có cơ sở tốt hơn theo review Codex.
- Cặp28/35: kích cỡ danh nghĩa/dòng sản phẩm khác theo ngữ cảnh; review Codex
  mức vừa, cần người chuyên môn xác nhận role/ký hiệu. Chưa gọi là negative gold.
- Cặp19: mới non_match nhưng Codex vẫn unknown vì cách đọc dòng và hierarchy
  pack chưa đủ chắc. Giữ bất đồng để Sơn/Long xử lý, không sửa review sau khi thấy
  kết quả mới để làm tăng đồng thuận.
- Cặp13: Agent mới đổi unknown→non_match, phù hợp review Codex mức vừa.6 actions
  revise chỉ có1 lần đổi label; còn lại thay evidence/explanation trong cùng nhãn.

Có12 cặp có yếu tố dịch vụ/vé/phiếu cần scope review; không loại âm thầm khỏi40.
Không có match trong cả nhãn cũ, mới và Codex: không đo được năng lực nhận positive.
Bộ40 lấy từ63 cặp historical-ready, loại37 technical failures của run100; không đại
diện error rate toàn pool. Đồng thuận39/40 không phải accuracy97,5% đối với gold:
Codex là AI, đã thấy nhãn cũ, chưa có reference người độc lập. Policy/rich→compact
cũng đổi so cũ nên không diễn giải chênh lệch như tác động model thuần.

## Lỗi và hướng tối ưu tiếp

Labeler first-pass40/40; Agent35/40 first-pass,40/40 sau retry. Cả5 lỗi đều schema
string_too_long:4 tại `$.explanation`,1 tại `$.proposal.explanation`, vượt400 ký tự.
85/85 native stop=end_turn; không truncation/source failure/provider error được ghi.
Không tăng cap output để chữa giới hạn ký tự. Sau phép so cùng protocol, thử prompt
nêu rõ trần400 ký tự/khuyến nghị1–2 câu và đo lại trên dev bằng phiên bản mới.
Chưa đổi prompt giữa Sonnet–Opus và Haiku–Sonnet vì sẽ mất tính so sánh.

Policy queue runtime báo0, trong khi review Codex nhận ra12 scope flags.0 ở report
không chứng minh hết vấn đề policy: guard hiện tại chưa bao phủ scope dịch vụ và
nhiều subtype. Cần scope preflight/shadow audit sau benchmark, không tự nhận40 gold.

## Artifacts và bước tiếp

Local, ngoài Git:

- `artifacts/codex-review40-2026-10-30/codex-review.json`: review AI đã khóa trước run.
- `artifacts/codex-review40-2026-10-30/REVIEW_VA_DOI_CHIEU.md`: bảng40 nhận xét/nhãn.
- `artifacts/codex-review40-2026-10-30/comparison.json`: metrics và từng cặp.
- `data/annotation/optimized-comparison-40-v1/sonnet-opus-r1/run/`: report/calls/results,
  reviewer-01.html/reviewer-02.html. Chưa có quyết định người được nhập.

Source selection pin `f5796053f0b4be2e1170b63fd69054ea3210629a8851186c41fbcc7e0f730821`;
execution `cmp-21d7c9372f18-sonnet-opus-r1`. Source ledger/bundle cũ giữ nguyên.

**Bước tiếp:** user đổi `API_KEY_LLM` sang key Haiku và `API_KEY_AGENT` sang key
Sonnet, rồi báo đã đổi (không gửi key). Chạy smoke Haiku–Sonnet và R1 trên đúng40,
giữ nguyên contract/policy/tools/retry/workers. Sau đó mới kết luận hai pipeline
mới về lỗi kỹ thuật/token/tốc độ/đồng thuận AI; tiền cần meter, quality cần người.
