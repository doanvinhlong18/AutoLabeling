# Phân tích trước thử Haiku 5.5 → Sonnet 5.5

Ngày kiểm: 30/10/2026, Asia/Saigon. Nhật ký: `2026-10-30/K04`.
**Cập nhật sau K04/K05:** diagnostics theo field/attempt đã được triển khai offline
ở K06; model/key binding vẫn chưa thay. Benchmark có 40 dev và 40 confirmation
riêng theo [protocol mới](labeling-diagnostics-and-paired-protocol.md); mẫu chưa chọn.
Code hash mới yêu cầu setup mới trước khi dùng launcher cũ. Mô tả "không đổi runtime"
bên dưới là phạm vi lịch sử của lần phân tích K04, không phải trạng thái sau K06.
Người dùng ưu tiên thử Haiku gán nhãn, Sonnet làm Agent trước Jev; báo đã cập nhật key.
Lần này chỉ đọc code/artifacts và phân tích, không đọc giá trị key, không gọi API,
không đổi runtime/config/checkpoint. Tên model theo yêu cầu người dùng; ID và quyền
truy cập thực tế trên HH Tech chưa xác minh cho cấu hình mới.

## Quyết định đề xuất

Nên thử cấu hình mới với mẫu nhỏ, nhưng không kỳ vọng đổi model tự giải quyết vấn đề
pipeline. Ưu tiên sửa binding model/key và thu chẩn đoán lỗi trước; tách phép thử
đổi model khỏi phép thử compact prompt để biết thay đổi nào tạo hiệu quả.
Jev tạm DEFERRED theo thứ tự người dùng yêu cầu, chưa bị loại vì chất lượng.

## 1. Vấn đề và ảnh hưởng

| Vấn đề hiện tại | Bằng chứng | Đổi sang Haiku/Sonnet giải quyết gì? |
|---|---|---|
| Model và key gắn cứng | LabelingConfig chỉ nhận Sonnet/Opus; provider map Sonnet → API_KEY_LLM, Opus → API_KEY_AGENT | Phải sửa trước; chỉ thay .env không chuyển được model |
| Input lớn và lặp qua hai vai trò | Sonnet lần đầu trung bình 12.899 bytes text; guideline 6.164, facts 1.978, schema 3.103 bytes | Không giảm lượng thông tin chỉ bằng đổi model |
| Output vượt nhu cầu quyết định | Proposal chứa facts hai phía, comparisons, decision; observed facts cần span/hash | Có thể vẫn lỗi; chưa biết model nhỏ xử lý contract tốt tới đâu |
| Agent đánh giá mọi proposal hợp lệ | 77 proposal Sonnet qua validator đều tới Agent, tổng 94 Agent calls | Giảm đơn giá nếu tariff mới thấp hơn; không giảm số lượt gọi |
| Retry chưa có chẩn đoán cụ thể | 38 lượt, 414.259 tokens; chỉ thêm repair_code chung | Model nhỏ có thể retry nhiều hơn, cần đo lại |
| Lỗi kỹ thuật cao | 37/100 cặp thất bại: 21 schema, 16 source | Không có bằng chứng đổi model tự giảm lỗi |
| Cache read thấp | 205.898 / 2.195.991 input tokens, khoảng 9,4% | Chưa biết gateway sẽ cache cấu hình mới thế nào |
| Hai model tuần tự trong một cặp | Haiku phải xong trước Sonnet review; run cũ đã dùng 4 workers cho 99 cặp | Model nhanh có thể giảm call latency; dependency vẫn còn |
| Chưa đo hiệu quả Agent so nhãn người | 5 lần đổi nhãn, chưa biết đúng→sai hay sai→đúng | Chưa thể khẳng định Sonnet Agent đủ hoặc kém Opus |
| Chưa có đơn giá gateway được đối soát | Tiền từ meter người dùng; hệ thống ghi cost_usd = null | Chưa dự báo đáng tin số đồng/cặp mới |

Nguồn: [phân tích cost/latency](labeling-cost-latency-review.md);
`src/entity_matching/annotation/{labeling_contracts,labeling_runtime,model_provider}.py`;
`data/annotation/labeling-timing-100-v1/run/ledger.sqlite3`.

## 2. Điểm bắt buộc sửa trước khi chạy lại

### Model/key phải độc lập theo vai trò

Cấu hình mong muốn:

- annotator: Haiku 5.5, key từ `API_KEY_LLM`.
- agent: Sonnet 5.5, key từ `API_KEY_AGENT`.

Hiện provider chọn key theo model, không theo role. Nếu chỉ thêm Haiku mà giữ map cũ,
Sonnet Agent vẫn lấy API_KEY_LLM. Nếu chạy script cũ ngay, config còn yêu cầu
Sonnet/Opus với các key người dùng vừa đổi, có thể bị từ chối hoặc dùng sai tài khoản
chi phí. Không khuyến nghị chạy lệnh cũ trước khi có config mới.

Cần thiết kế binding provider/credential theo role hoặc provider instance theo role,
giữ tương thích artifact cũ; fixture kiểm riêng hai vai trò và trường hợp dùng cùng
model nhưng key khác nhau. Xác minh ID HH Tech chấp nhận, không đoán alias hoặc tự
fallback sang model khác.

### Setup và checkpoint phải tách phiên bản

Implementation hash bao gồm runtime/contracts/provider. Đổi code/config sẽ cần
setup/manifest mới; không sửa chữ ký run cũ hay dùng lại kết quả cũ như kết quả mới.
Run 100 đã xử lý đủ cặp; resume cùng run không phải benchmark lại. Batch mới phải
giữ ánh xạ cặp để so sánh, source/evidence và giới hạn dữ liệu cũ. Không replay API
ngoài số cặp pilot đã định.

### Diagnostics đủ để sửa lỗi

Run cũ chỉ lưu mã schema_invalid/source_invalid và response hash, không đủ chỉ ra
field gây lỗi. Lần tiếp theo cần mã lỗi và đường dẫn field đã lọc dữ liệu, phân biệt
parse/schema/span/hash/alias nếu validator thực sự cung cấp thông tin đó. Không log
raw response lỗi, key hoặc raw row. Bổ sung measurement local/controller với call
latency; chưa có streaming nên không hứa có time-to-first-token.

## 3. Đâu là phần cần tối ưu về thiết kế?

**Backend giữ hồ sơ; model quyết định.** Khuyến nghị không bắt hai model tự viết lại
toàn bộ facts/span/hash mà backend đã có. Model có thể trả nhãn + reason code + ID
evidence/facts liên quan + giải thích ngắn. Thuộc tính mới cần cơ chế riêng để kiểm
chứng; không được gắn evidence giả hoặc bỏ kiểm tra nguồn để tăng tỷ lệ pass.

Input nên có tên/unit/trạng thái, facts liên quan và policy ngắn đã version. Giảm
schema đầy đủ và các thuộc tính missing lặp; chỉ rút policy sau khi kiểm giữ đúng
quy tắc nghiệp vụ. Phác thảo compact trước đó giảm khoảng 39,7% text bytes, chưa
phải số token, tiền hay độ đúng đã đo. Chưa áp phác thảo vào runtime.

Agent nên hỗ trợ khi có nguy cơ sai và có hành động hữu ích: kiểm xung đột mã/số đo,
pack hoặc evidence. Unknown do thiếu thông tin mà tools không giải quyết được có
thể chuyển người; không gọi model lớn nhiều vòng chỉ để có nhãn resolved. Ngưỡng
router cần reference dev và audit nhóm không routing; hiện chưa có router hiệu chỉnh.

Không ưu tiên tăng concurrency hoặc hạ max_output_tokens ngay. Run 100 đã có 4
workers; tăng workers không giảm token. Hạ trần output trước khi đổi contract có
thể làm truncation và retry tăng. Trần 2.048 không có nghĩa model dùng đủ 2.048;
run trước trung bình output khoảng 533 tokens/Sonnet call và 560/Opus call.

## 4. Đo chi phí và tốc độ thế nào?

Với N cặp, tổng chi phí xấp xỉ:

`N × (chi phí Haiku lần đầu + r × chi phí Sonnet lần đầu + retry/tool trung bình)`.

r là tỷ lệ cặp tới Agent. Hiện mọi proposal hợp lệ đều đi Agent; 77/100 tới Agent
ở run cũ do 23 cặp đã hỏng trước đó, không phải thành quả của router tiết kiệm.
Khi giảm lỗi labeler, số cặp tới Agent có thể tăng. Không nhân đơn giá Haiku vào
toàn bộ token cũ để dự báo vì role, output, cache và tỷ lệ retry đều có thể thay đổi.

Cần ghi riêng từng key/role: request count, uncached/cache write/cache read/output,
usage thiếu, tiền từ meter đúng cửa sổ, p50/p95 call và pair, wall time, retry,
first-pass validity, số cặp đủ review và số người nghiệm thu. Giá model ở nhà cung
cấp khác không thay được bảng giá HH Tech. Người dùng đã cập nhật key không có nghĩa
hệ thống đã kiểm quyền model hoặc xác nhận tariff.

## 5. Thứ tự thử đề xuất — chưa thực hiện

1. **Offline trước:** cho phép model pair mới, binding key đúng role, fixture về
   credentials/model/usage/validation, setup riêng và chẩn đoán đã lọc dữ liệu.
2. **Smoke nhỏ, khoảng 5–10 cặp train:** chỉ kiểm binding, quyền model, usage và
   khả năng trả contract. Không dùng smoke để so tỷ lệ lỗi hay chất lượng.
3. **So sánh theo cặp:** khóa cùng 30–50 cặp (đề xuất 40) cho mọi cấu hình; mỗi cấu
   hình chạy ít nhất hai lượt độc lập. Muốn tách tác động Haiku/Sonnet labeler thì
   giữ Sonnet Agent cố định hoặc đo riêng labeler; model trước, compact sau.
4. **Nhánh compact trên cùng tập đã khóa:** thay contract/prompt rõ phiên bản, đo
   bytes/tokens/calls/latency/validity và tiền. Không gộp đổi model, schema và router
   vào cùng một phép so rồi kết luận nguyên nhân.
5. **Giới hạn trước chạy:** cap và failure gate rõ ràng, không mặc định chạy lại
   100. Số tiền trần phải theo meter/tariff thực, không chỉ
   dựa max_calls/max_tokens vì hiện chưa có hard monetary cap.
6. **Benchmark chất lượng riêng:** reference dev người gán mù, đo từng lớp, unknown,
   Agent sửa đúng/làm sai và lỗi ngoài router; held-out không dùng chọn cấu hình.

Chi tiết bảng lỗi và protocol được cập nhật theo góp ý 30/10 tại
[bảng lỗi theo giai đoạn](labeling-error-breakdown.md).

Đề xuất chốt: **Haiku → Sonnet trước Jev; sửa binding + đo lỗi trước; pilot theo cặp;
compact và selective Agent là các bước tối ưu tiếp theo, chưa claim đã triển khai.**
