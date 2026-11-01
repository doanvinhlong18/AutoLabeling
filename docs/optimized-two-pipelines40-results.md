# Đánh giá hai pipeline tối ưu trên40 cặp — 30/10/2026, K17–K18

**K20 bổ sung tiền user đo:** khoảng700 VND/40 Sonnet–Opus và400 VND/40 Haiku–Sonnet;
xem [đánh giá chi phí–chất lượng](cost-quality40-assessment.md). Các ghi chú thiếu
meter dưới đây mô tả thời điểm K18, ledger cost lịch sử vẫn NULL.

**Cập nhật K19:** user chọn bỏ giải thích thay vì tiếp tục yêu cầu văn bản<=400
ký tự. [Protocol không giải thích](no-explanation-protocol.md) đã triển khai offline,
chưa API mới. Các số đo và đánh giá dưới đây thuộc hai R1 có giải thích, giữ nguyên.

**Chốt hiện tại: giữ Sonnet–Opus làm baseline cho bước phát triển tiếp.** Haiku–Sonnet
chưa thể thay ngay: lượt này chậm hơn, cần nhiều retry và có1 cặp hỏng tham chiếu
nguồn. Chưa có meter tiền để kết luận pipeline nào rẻ hơn bằng hóa đơn. Không scale10k
hoặc gọi kết quả này là gold. Haiku vẫn là ứng viên đáng thử sau khi sửa lỗi contract
Agent, vì Haiku labeler hợp lệ39/40 ngay lượt đầu.

## Phép so đã thực hiện

Giữ cùng ordered40, evidence, policy, compact contract, caps512/768, shared retry1,
tools0, workers4; chỉ khác model pair và execution ID. Không sửa prompt/code giữa hai
run. Review Codex assisted đã khóa trước hai run, không thay nhãn người. Một R1 mỗi
pipeline; không tự chạy R2 trả phí. Selection hash và ledger nguồn cũ giữ nguyên.

| Chỉ số trên40 cặp | Sonnet–Opus tối ưu | Haiku–Sonnet |
|---|---:|---:|
| Có kết quả kỹ thuật | 40/40 | 39/40 |
| Non_match / unknown | 12 / 28 | 9 / 30 |
| Lỗi cuối / pending | 0 / 0 | 1 / 0 |
| Calls | 85 | 97 |
| Input tokens, gồm cached | 333.812 | 404.238 |
| Output tokens | 9.102 | 10.028 |
| Processing wall run40 | 153,531s | 210,766s |
| Median tổng call time/cặp | 12,976s | 19,141s |
| Pair processing wall p50 / p95 | 13,000 / 21,313s | 19,242 / 30,562s |
| Labeler first-pass hợp lệ | 40/40 | 39/40 |
| Agent first-pass, trên số đã vào Agent | 35/40 | 21/39 |
| Agent retries | 5 | 18 |
| Đồng thuận với review Codex, mẫu số cố định | 39/40 | 35/40 |

Haiku–Sonnet dùng thêm21,10% input,10,17% output, processing lâu hơn37,28%, median
call-sum cao hơn47,51%. Đây là số đo một lượt tại gateway, không khẳng định Haiku
tự thân luôn chậm hơn: Agent cũng đổi, tokenizer/cache và tải gateway khác thời điểm.
Input/output của Haiku–Sonnet vẫn giảm56,25%/79,24% so protocol cũ trên cùng40.
Tác dụng compact đáng kể ở cả hai, nhưng cũ khác policy/contract nên không dùng
so cũ–mới để tách riêng tác động của model.

## Lỗi nằm ở đâu

- **Haiku labeler:**40 calls,164.522 input/3.994 output,39/40 first-pass. Cặp33
  hỏng `source_invalid`; diagnostic alias tại `$.attributes[0].fact_id`.
  Tham chiếu fact không hợp lệ bị chặn; policy nguồn không retry, không đổi lỗi thành
  unknown. Agent không được gọi cho cặp này.1 cặp lỗi vẫn ở mẫu số40.
- **Sonnet Agent:**57 calls,239.716 input/6.034 output;39 cặp vào,21 first-pass,
 18 lỗi schema đều `string_too_long`:15 tại `$.explanation`,3 tại
  `$.proposal.explanation`, vượt400 ký tự.18 retries phục hồi đủ39 cặp.
- 97/97 native stop=`end_turn`; không ghi nhận native truncation hay provider error.
  Không có usage missing hoặc reserved-uncertain còn treo. Requested/returned IDs
  khớp Haiku/Sonnet. Đây là binding theo gateway, không xác thực backend độc lập.

Agent first-pass failure18/39=46,15%; không báo19/40 như thể19 lỗi Agent: một cặp
không vào Agent. Mẫu số end-to-end vẫn40. Cả hai pipeline đạt các gate sàng lọc đã
đặt (labeler>=38/40, final>=39/40, token/median giảm so cũ), nhưng Agent dựa quá
nhiều retry nên đạt gate này chưa có nghĩa là sẵn sàng chạy lớn.

## Nhãn khác nhau và đóng góp Agent

Hai pipeline cùng nhãn ở34/39 cặp đều có kết quả. Có5 bất đồng nhãn thật và1 cặp
hỏng kỹ thuật; không gộp cả6 thành lỗi semantic:

| Cặp | Sonnet–Opus | Haiku–Sonnet | Review Codex trước run / điểm cần chốt |
|---|---|---|---|
| 12 | non_match | unknown | non_match, high; khác loại hàng/dịch vụ rõ, nhưng scope cần xử lý |
| 19 | non_match | unknown | unknown, medium; cần chốt dòng sản phẩm và hierarchy pack |
| 23 | unknown | non_match | unknown, medium; cần xác nhận namespace model |
| 28 | non_match | unknown | non_match, medium; cần xác nhận cách đọc đường kính danh nghĩa |
| 33 | unknown | **technical error** | unknown, high; không có nhãn Haiku–Sonnet hợp lệ |
| 40 | non_match | unknown | non_match, medium; policy cấp nhiên liệu cần chuyên môn |

Sonnet–Opus: đồng thuận Codex trước/sau Agent38→39/40,1 lần đổi label (cặp13),
6 revise actions. Haiku–Sonnet:33→35/40,2 lần đổi label (cặp1/19, non_match→unknown),
22 revise actions. Theo tham chiếu AI này, Agent không làm mất đồng thuận trên cặp
hợp lệ; nhưng không gọi đây là sai→đúng đối với gold. Revise có thể chỉ sửa facts/
explanation, không phải22 lần sửa nhãn. Dữ kiện hiện tại chưa đủ quyết định bỏ Agent.

39/40 so35/40 là đồng thuận với AI có thấy nhãn cũ, không phải accuracy97,5%/87,5%.
Một phần bất đồng nằm ở chính các ca Codex confidence medium. Cả hai run không có
match; chưa đánh giá được precision/recall positive. Bộ40 chọn từ63 historical-ready,
loại37 failures cũ.12 cặp có yếu tố dịch vụ/vé/phiếu; không lọc hậu nghiệm để làm
đẹp kết quả. Runtime policy queue0 chưa bao phủ các scope flags này.

## Chi phí và accounting

Token ghi theo từng key/role, nhưng tiền vẫn NULL vì chưa có tariff/meter HH Tech.
Không dùng giá vendor khác để tuyên bố mức tiết kiệm VND. Haiku–Sonnet R1 cache
read309.706/write36.788/uncached57.744 input; Sonnet–Opus read258.371/write20.242/
uncached55.199. Cached token vẫn có thể tính phí, không cộng read/write lần nữa
vào total input đã gồm chúng.

Smoke Haiku–Sonnet riêng:2 cặp đầu,5 calls,20.167 input/495 output,24,687s processing.
Tổng paid activity Haiku–Sonnet trong lần này (smoke+R1):102 calls,424.405 input/
10.523 output=434.928 tokens. Smoke overlap2 cặp không tăng mẫu số40.

## Hướng tiếp theo đã chốt từ kết quả này

1. Giữ Sonnet–Opus là baseline, giữ Haiku–Sonnet làm ứng viên; chưa chọn theo giá
   model suy đoán. Đối chiếu meter từng key để tính tiền/cặp có kết quả và cặp được
   người nghiệm thu. Chưa nhập nhãn máy hoặc Codex thành human/gold.
2. Phiên bản tiếp trên dev: ghi rõ explanation<=400 ký tự và khuyến nghị ngắn hơn
   trong prompt Agent/repair; làm rõ chỉ dùng fact_id được cấp. Không nâng output
   token cap để chữa giới hạn ký tự, không tự cắt câu hoặc bỏ source validation.
3. Tách scope dịch vụ và bổ sung positive/hard cases có người tham chiếu. Sau khi
   khóa thay đổi mới, dùng cùng bộ cho hai pipeline, lặp để đo biến động;40 hiện tại
   đã là dev, confirmation giữ riêng. Không dùng held-out để sửa prompt.
4. Đánh giá selective Agent sau reference, đo lỗi lọt ngoài router. Hiện Agent xem
   mọi proposal; không tự bật router hoặc suy số calls tiết kiệm chưa đo.

Đây là kế hoạch tiếp, chưa sửa prompt hoặc tự chạy thêm lượt trả phí sau R1.

## Bằng chứng local

- `artifacts/codex-review40-2026-10-30/DOI_CHIEU_HAI_PIPELINE.md`: bảng40 từng cặp.
- `artifacts/codex-review40-2026-10-30/two-pipelines-comparison.json`: metrics/diagnostics.
- `data/annotation/optimized-comparison-40-v1/haiku-sonnet-r1/run/`: report/calls/results
  và hai trang reviewer, chỉ39 cặp có judgment hợp lệ; failed giữ trong report/results.
- `nhatky/2026-10-30.md`: K17 smoke/K18 R1 và kiểm lại. Raw artifacts/journal không Git.

Audit xác minh ordered40, config parity trừ model/execution, source ledger/policy,
model binding và packet hash/execution. R2 không có ledger; human/gold imports0.
