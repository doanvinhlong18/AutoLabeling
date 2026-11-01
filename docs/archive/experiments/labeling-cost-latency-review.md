# Phân tích chi phí, độ trễ và phương án Jev

Ngày kiểm tra: 30/10/2026. Phân tích offline trên hai run đã có, không gọi API
gán nhãn mới. Đây là đề xuất thí nghiệm, chưa thay runtime hay phê duyệt chất lượng.

## 1. Kết luận để quyết định

Pipeline mới yêu cầu model làm quá nhiều việc ở giao diện input/output: đọc schema
đầy đủ, tái diễn giải thuộc tính, sinh span/hash và làm lại ở Agent. Có validator
chặt là cần thiết, nhưng không đồng nghĩa phải bắt model sinh toàn bộ hồ sơ kiểm toán.
Backend nên giữ provenance và tạo phần lớn hồ sơ đó.

Khuyến nghị so sánh **Jev-first** và **Sonnet compact** trên cùng reference dev mù;
Agent chỉ xử lý trường hợp có khả năng bổ sung giá trị. Chưa scale cấu hình hiện tại.
Chưa có bằng chứng Jev đủ tốt cho tiếng Việt/tên VTHH của đề tài để thay trực tiếp.

## 2. Số liệu kiểm chứng

Nguồn cũ: `artifacts/hhtech-cost-pilot-2026-10-29/cost-summary.json` và
`run-v1/{inputs,results,config}.json`.
Nguồn mới: `artifacts/labeling-timing-100-2026-10-29.json` và SQLite mở read-only
`data/annotation/labeling-timing-100-v1/run/ledger.sqlite3`.

| Chỉ số | Pilot 50 cặp cũ | Run 100 cặp mới |
|---|---:|---:|
| Chi phí người dùng báo từ meter | khoảng 700 đồng | khoảng 13.000 đồng |
| Chi phí / cặp thử | 14 đồng | 130 đồng |
| Cặp đủ để review | 24/50 | 63/100 |
| Chi phí / cặp đủ review | khoảng 29 đồng | khoảng 206 đồng |
| Sonnet calls | 50 | 121 |
| Opus calls | 24 | 94 |
| Calls / cặp thử | 1,48 | 2,15 |
| Tool dispatch thực tế | 0 | 0 |
| Median một Sonnet call | 5,914 giây | 20,578 giây |
| Median một Opus call | 5,821 giây | 14,899 giây |
| Wall time inference | khoảng 6 phút 41 giây | 18 phút 00,48 giây |
| Thiết kế concurrency | tuần tự | 1 cặp tuần tự, rồi 99 cặp / 4 workers |

Đơn vị là **cặp**, không phải từng record. Chi phí/cặp thử tăng 9,29 lần;
chi phí/cặp đủ review tăng 7,07 lần. Các khoản đồng do người dùng cung cấp,
chưa đối soát hóa đơn theo request. Cửa sổ meter cũng có thể chứa probe ngoài run.
Không gọi cặp đủ review là cặp đúng hay gold. Hai tập đầu vào và concurrency khác
nhau, nên đây chưa phải thí nghiệm đối chứng chất lượng/tốc độ giữa hai protocol.

## 3. Nguyên nhân đã xác nhận và giới hạn suy luận

### 3.1. Request nặng hơn, dù guideline ngắn hơn

Đo lại bằng chính serializer và batch đã lưu, chỉ xuất thống kê UTF-8 bytes:

| Thành phần | Cũ: trung bình | Mới: trung bình |
|---|---:|---:|
| Guideline đã serialize | 7.314 | 6.164 |
| Evidence | 409 | 738 |
| Deterministic facts | không có | 1.978 |
| JSON schema Proposal | không gửi | 3.103 |
| System + user text của Sonnet, lần đầu | 8.692 | 12.899 |

Schema AgentTurn riêng dài 3.899 bytes. Agent còn nhận lại guideline, evidence,
facts, proposal Sonnet và controller flags. Những phần này nằm trong request thật.
Python cache extractor giúp giảm tính toán local, không tự giảm dữ liệu gửi API.

Request Sonnet tăng khoảng 48,4% về bytes; **không đủ để tự giải thích mức tăng
9,29 lần về tiền**. Bytes không phải token, càng không phải hóa đơn.

### 3.2. Output phức tạp và calls bổ sung

Bản cũ chỉ yêu cầu Decision ngắn. Bản mới yêu cầu left/right facts, comparisons,
decision; thuộc tính observed có span và hash nguồn. Hai vai trò đều trả cấu trúc
này. Run mới sinh 117.145 output tokens: Sonnet 64.510, Opus 52.635, trung bình
khoảng 533 và 560 tokens/call tương ứng. Usage cũ không được lưu đủ nên chưa thể
tính output tăng chính xác bao nhiêu lần.

Giới hạn output tăng từ 512 lên 2.048, nhưng đó là **trần**, không phải lượng token
tự động bị tính tiền. Không thể kết luận tăng trần gây tăng hóa đơn bốn lần.

Run mới gọi Agent cho mọi proposal Sonnet đã qua kiểm tra: 77 cặp tới Agent,
94 Agent calls sau retry. Chưa có router chọn lọc theo giá trị hỗ trợ đã calibration.
Không có tool call thực tế; tăng chi phí lần này không đến từ vòng lặp gọi tool.

### 3.3. Lỗi và retry tiêu tốn đáng kể

- 215 calls = 100 Sonnet lần đầu + 77 Agent lần đầu + **38 retry**.
- Retry dùng 414.259 input+output tokens, khoảng 17,9% tổng token run.
- 38 cặp có retry: 15 cuối cùng đủ review, 23 vẫn thất bại.
- 75 calls bị từ chối: 59 schema_invalid và 16 source_invalid; tiêu thụ tổng
  815.044 tokens, khoảng 35,2% tổng token. Phần này **giao với retry**, không cộng hai tỷ lệ.
- Cuối cùng thất bại 37 cặp: 21 schema_invalid, 16 source_invalid. Toàn bộ calls
  thuộc 37 cặp này dùng 798.288 tokens, khoảng 34,5% tổng token.
- 14 source_invalid ở Sonnet, 2 ở Agent; schema failure cuối ở Sonnet 9, Agent 12.

schema_invalid là không thỏa contract đầu ra; source_invalid là lỗi binding hoặc
kiểm tra nguồn/consistency ở controller. Run không lưu raw reply lỗi hay đường dẫn
validation chi tiết, nên **chưa xác định** từng lỗi do offset, hash, alias hay kiểu
dữ liệu nào. Cần log mã lỗi + đường dẫn field đã lọc dữ liệu trước lần thử tiếp.
Không được bỏ validator hoặc đổi lỗi thành unknown để làm đẹp tỷ lệ hoàn tất.

Retry hiện gửi thêm repair_code chung, không kèm nội dung trả lời lỗi trước đó
hay lỗi field cụ thể. Vì vậy khả năng sửa đúng có giới hạn. Đây là điểm cần cải tiến,
không phải lý do tăng số lần retry.

### 3.4. Cache chưa có nhiều lượt đọc lại

| Usage run mới | Sonnet | Opus | Tổng |
|---|---:|---:|---:|
| Input, gồm cache | 1.183.076 | 1.012.915 | 2.195.991 |
| Cache creation | 194.212 | 868.303 | 1.062.515 |
| Cache read | 75.818 | 130.080 | 205.898 |
| Input còn lại | 913.046 | 14.532 | 927.578 |
| Output | 64.510 | 52.635 | 117.145 |

Cache read chỉ khoảng 9,4% input; cache creation khoảng 48,4%. Không được xem toàn
bộ input có cache là miễn phí. Adapter hiện không gửi cache_control; cơ chế gateway
và đơn giá read/write thực tế chưa được xác minh. Cần meter riêng hai key và đơn giá
của HH Tech; không lấy bảng giá Anthropic thay cho giá HH Tech.

### 3.5. Độ trễ

Median Sonnet call tăng khoảng 3,48 lần, Opus khoảng 2,56 lần. Hai vai trò tuần tự
trong mỗi cặp và retry khiến đường xử lý dài hơn. Tổng thời gian các call mới là
4.134,302 giây, được chồng lấp một phần bởi 4 workers.

Run mới không có provider_error/HTTP error; lỗi HTTP102 trước đó không phải nguyên
nhân 37 cặp hỏng này. Tuy nhiên, không có time-to-first-token hay số đo prefill/decode,
nên chưa tách được phần model, tải gateway và mạng. Không quy toàn bộ độ trễ cho model
hay gateway từ các số đo hiện có. Thêm workers không tự giảm token hay chi phí.

## 4. Phương án ưu tiên

1. **Thu gọn giao diện model.** Backend giữ hash, offset, provenance; cấp ID ngắn cho
   evidence/facts. Model trả nhãn, reason code, ID hỗ trợ và giải thích ngắn nếu có khả
   năng sinh text. Facts mới do model đề xuất vẫn phải kiểm chứng nguồn; không gắn
   nguồn tự động cho một nhận định chưa được xác minh.
2. **Bỏ schema đầy đủ khỏi prompt**, dùng contract ngắn phù hợp provider. Một phác thảo
   offline giữ nguyên guideline, rút gọn facts và output example giảm Sonnet text từ
   12.899 xuống 7.776 bytes trung bình, khoảng 39,7%. Đây chỉ là phép đo dung lượng,
   chưa phải prompt đã nghiệm thu hay dự báo chắc chắn mức tiết kiệm token/tiền.
3. **Agent có chọn lọc.** Dựa vào bất đồng với extractor, xung đột mã/số đo/pack,
   sự bất định và khả năng tool bổ sung thông tin. Lấy mẫu ngẫu nhiên nhóm không
   chuyển Agent để đo bỏ lọt. Unknown do thiếu thông tin không tự động cần Opus.
4. **Retry có chẩn đoán**, giữ cap nhỏ; thống kê first-pass validity, recovery và
   chi phí lỗi. Không tăng cap output/retry trước khi hiểu lỗi.
5. **Đo cost đúng** theo role, read/write/uncached/output và meter ngoài. So chi phí
   trên cặp đủ review và cặp người nghiệm thu, không chỉ trên số lần thử.

## 5. Jev: ứng viên phù hợp cho tầng phân loại đầu

Tài liệu chính thức TypeSafe mô tả Jev trả Choice gồm lựa chọn, phân phối xác suất
và confidence; không sinh đoạn giải thích tự do. API phù hợp trực tiếp với ba nhãn
của bài toán: [Choice](https://docs.typesafe.ai/primitives/choice),
[Introduction](https://docs.typesafe.ai/introduction).

Ba criteria cần phân biệt rõ:

- match: đủ bằng chứng hai record cùng SKU bán được theo policy.
- non_match: bằng chứng phân biệt hai SKU theo policy.
- unknown: evidence hiện có thiếu hoặc mâu thuẫn, chưa đủ kết luận.

**Unknown là nhãn ngữ nghĩa; confidence thấp là trạng thái không chắc của model.**
Model có thể rất chắc rằng dữ liệu chưa đủ. Không ép mọi confidence thấp thành unknown,
và không mặc định mọi unknown phải chuyển Agent.

Phân phối xác suất không phải evidence sản phẩm. Confidence được tính từ phân phối,
không bảo đảm tỷ lệ đúng trên dữ liệu của đề tài. Ngưỡng theo từng lớp cần kiểm tra
bằng reference người trên dev, giữ held-out khóa:
[Confidence](https://docs.typesafe.ai/confidence).

Input Jev nên là cặp tên/unit gốc, trạng thái evidence, facts xác định đã rút gọn và
criteria ngắn. Không gửi schema span/hash như hiện tại. UI hiển thị nhãn, xác suất,
facts và nguồn thật; không tạo một lời giải thích giả rồi gán cho Jev. Có thể thử
thêm câu hỏi về loại xung đột sau baseline một Choice, nhưng đáp án đó vẫn là phán
đoán của model, không phải trích dẫn hay tool evidence.

Giá niêm yết kiểm tra 30/10/2026: TypeSafe công bố $0,042/triệu input tokens,
output miễn phí; Cloudflare cũng niêm yết mức này cho Jev:
[TypeSafe](https://typesafe.ai/),
[Cloudflare](https://developers.cloudflare.com/ai/models/typesafe/jev/).
Ví dụ giả định 1.000 input tokens/cặp thì 10k cặp tốn $0,42 riêng Jev; chưa gồm
Agent, retry, phí gateway hay nhân công. Không áp giá này cho HH Tech, cũng không
khẳng định HH key/model hiện tại hỗ trợ Jev. Chưa đo tốc độ hoặc độ đúng Jev tại repo.

Đề xuất luồng để thí nghiệm: extractor/backend → Jev → router → review của người;
nhánh rủi ro có thể thêm Sonnet hoặc Opus. **Không mặc định nối đủ Jev → Sonnet →
Opus cho mọi cặp**, vì thêm tầng như vậy có thể làm mất lợi ích tiết kiệm.

## 6. Thí nghiệm tiếp theo và điều kiện mở rộng

- Chuẩn bị offline contract compact và adapter Jev tách phiên bản; giữ nguyên batch,
  checkpoint đã trả tiền. Không âm thầm đổi implementation pin của run cũ.
- Có quyền truy cập Jev và ngân sách pilot rõ ràng trước gọi dịch vụ mới. Dùng fixtures
  để kiểm adapter/usage/error trước, không coi fixtures là bằng chứng matching.
- Smoke nhỏ để đo usage, p50/p95, schema validity; sau đó so Jev-only, Sonnet compact,
  Jev + selective Agent trên cùng reference dev mù. Các mốc chất lượng cần reference
  người, không lấy Sonnet/Opus làm chân lý hay lấy 63 cặp máy hiện có làm gold.
- Kiểm riêng ca tiếng Việt viết tắt, unit/pack, mã và chỉ khác token số; đo precision
  match/non_match, coverage, unknown, calibration và lỗi ngoài router. Có thể kiểm
  hoán đổi A/B và lặp trên dev; không dùng held-out để chọn ngưỡng.
- Chỉ chọn cấu hình sau khi thấy trade-off chất lượng/chi phí/thời gian. Chưa mở
  batch 10k bằng cấu hình hiện tại.

Phạm vi thay đổi lần phân tích này: tài liệu và checklist; chưa gọi Jev/HH Tech,
chưa tối ưu runtime đang chạy hay tuyên bố đã đạt số tiền/tốc độ mục tiêu.
