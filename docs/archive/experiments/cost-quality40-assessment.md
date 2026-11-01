# Chi phí và chất lượng hai pipeline40 — 30/10/2026, K20

**Chốt: giữ Sonnet–Opus làm baseline cho giai đoạn chuẩn bị gold. Haiku–Sonnet là
ứng viên tiết kiệm cần đo lại sau bỏ giải thích.** Số tiền mới cho thấy Haiku–Sonnet
rẻ hơn thực tế theo meter user báo, dù dùng nhiều tokens hơn. Không lấy tổng token
để xếp tiền giữa các model có đơn giá khác nhau.

User báo khoảng700 VND/40 cho Sonnet–Opus và400 VND/40 cho Haiku–Sonnet.
Đây là giá user cung cấp, chưa đối soát invoice độc lập; không sửa cost=NULL của
ledger lịch sử. Chuẩn hóa theo40 như user mô tả, inclusion của smoke chưa được xác
nhận riêng. Các số thuộc R1 **có giải thích**, không phải protocol vừa bỏ explanation.

| Chỉ số | Sonnet–Opus | Haiku–Sonnet |
|---|---:|---:|
| Tiền user báo /40 | ~700 VND | ~400 VND |
| Tiền /cặp đưa vào chạy | ~17,5 VND | ~10 VND |
| Tiền /cặp technical-ready | ~17,5 VND | ~10,26 VND |
| Technical-ready | 40/40 | 39/40 |
| Processing run40 | 153,531s | 210,766s |
| Agent schema retries | 5 | 18 |
| Đồng thuận Codex trên cùng39 cặp đều có nhãn | 38/39 | 35/39 |

Haiku–Sonnet tiết kiệm khoảng42,9% tiền/cặp chạy, hoặc41,4% trên cặp technical-ready.
Technical-ready không phải resolved/gold/human-accepted; chưa tính được tiền/cặp
gold nghiệm thu từ những số này. Bỏ explanation chưa được chạy, nên chưa suy giá
hoặc thứ hạng latency/chất lượng của phiên bản mới.

## Chất lượng nhãn: nhỉnh hơn, chưa chứng minh thắng toàn diện

Mẫu số endpoint40 cho agreement Codex là39/40 so35/40. Tuy nhiên Haiku–Sonnet có
1 technical failure tại33; trên đúng39 cặp có nhãn ở cả hai thì38/39 so35/39. Không
gọi chênh4 cặp là4 lỗi semantic. Không gọi các tỷ lệ này là accuracy so với gold.

Hai pipeline bất đồng nhãn ở5 cặp. Theo review Codex đã khóa trước hai run:

- Sonnet–Opus phù hợp review hơn ở12/23/28/40; cặp12 khác loại hàng/dịch vụ rõ,
  còn23/28/40 phụ thuộc cách đọc namespace model/đường kính/cấp nhiên liệu và
  Codex chỉ confidence medium. Cần người chuyên môn, không mặc định Codex đúng.
- Haiku–Sonnet phù hợp review hơn ở19: giữ unknown vì dòng/pack còn mơ hồ;
  Sonnet–Opus mạnh hơn không có nghĩa là mọi non_match của nó đúng hơn.
- Cặp33 Haiku–Sonnet hỏng fact_id, không có nhãn hợp lệ; giữ riêng lỗi kỹ thuật.

Sonnet–Opus có tín hiệu phân biệt khác model/spec tốt hơn trong mẫu này và ổn định
hơn về contract. Nhưng0 match ở cả hai run,12 scope flags và40 selected-success
cases không đủ đánh giá khả năng nhận match hoặc chất lượng tổng thể toàn pool.
Codex review là AI assisted đã thấy nhãn cũ, không phải human reference độc lập.
Chưa có lượt lặp nên chưa kết luận khác biệt nhỏ bền vững qua stochastic/gateway load.

## Đánh giá thực dụng

Mức chênh khoảng7,5 VND/cặp chạy là nhỏ so với yêu cầu chất lượng của dữ liệu gold.
Nếu giữ nguyên đơn giá/cơ cấu mẫu thì thêm75k VND cho10k cặp chạy,225k cho30k cặp.
Đây chỉ là phép nhân minh họa, **không phải dự toán10k/30k gold**: còn unknown,
sample composition, cache, retry, smoke và human review/adjudication.

Do đó chưa đổi baseline sang Haiku–Sonnet chỉ để tiết kiệm300 VND của lượt40.
Ngược lại, không loại Haiku: labeler39/40 first-pass và phần lớn retry vừa rồi ở
Sonnet Agent do giải thích quá dài. Việc bỏ explanation có thể giảm overhead này;
chưa biết mức giảm hoặc ảnh hưởng nhãn cho tới khi đo lại.

Bước tiếp hợp lý: so đối xứng hai pipeline không giải thích trên cùng dev, có
repetition trong ngân sách, rồi kiểm các bất đồng bằng người và bổ sung positives.
Chọn Haiku–Sonnet nếu đáp ứng chất lượng/coverage đã thống nhất và vẫn rẻ hơn theo
meter; Sonnet–Opus giữ baseline hoặc hỗ trợ ca khó sau khi router được đánh giá.
Chưa tự bật selective Agent, chưa chạy API thêm ở K20, chưa scale10k.

Bằng chứng: [báo cáo hai R1](optimized-two-pipelines40-results.md),
[protocol không giải thích](no-explanation-protocol.md), local
`artifacts/codex-review40-2026-10-30/cost-quality-user-reported.json` và
`nhatky/2026-10-30.md` K20.
