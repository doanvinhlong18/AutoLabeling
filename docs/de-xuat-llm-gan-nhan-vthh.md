# Đề xuất pilot dùng LLM gán nhãn VTHH

**17/11/2026 · Bản sau review, xin duyệt pilot development.** Công việc của
Sơn **bắt đầu sau khi nhận danh mục chuẩn từ Long**. Phân cụm, khử trùng
và xây danh mục trước bàn giao thuộc phần của Long và nằm ngoài phạm vi
nhận xét, đánh giá của đề xuất này.

Sau bàn giao, Sơn tạo query và shortlist, thử các cách dùng một LLM để
đề xuất mã, kiểm tra bằng chứng rồi để người duyệt chốt. Cùng một quyết
định đã xác minh sinh dữ liệu 1–1 và `5 + NONE`. Duyệt mù độc lập làm chuẩn
đánh giá. Cỡ mẫu và ngưỡng mở rộng sẽ được chốt sau development, trước
khi mở tập đánh giá độc lập.

## 1. Bối cảnh và mục tiêu của nhóm

Nhóm đang xây dữ liệu để nối các mô tả vật tư hàng hóa (VTHH) về cùng mã
chuẩn. Kho gốc có khoảng **2,2 triệu bản ghi** từ nhiều danh mục doanh
nghiệp. Một hàng có thể được ghi bằng tên đầy đủ, viết tắt hoặc quy cách
khác nhau. Hai tên rất giống nhau cũng có thể chỉ hai mặt hàng khác nhau
nếu lệch model, màu, dung tích hoặc quy cách bán. Kho hiện chưa có mapping
đầy đủ từ từng bản ghi sang mã chuẩn chung.
Tổng quan nội bộ của nhóm, mục 1–5: `nhatky/tong-quan-du-an-va-dinh-huong-nghien-cuu.md` (bàn giao riêng, không nằm trong Git).

Nhóm cần tạo hai dạng dữ liệu từ cùng nguồn nhãn. **Bài 1–1** hỏi một
bản ghi gốc và một mã chuẩn có cùng SKU hay không. **Bài `5 + NONE`**
đưa một bản ghi gốc cùng năm mã chuẩn khác nhau và yêu cầu chọn một mã
hoặc `NONE` khi xác minh cả năm đều sai. `NONE` trả lời về năm lựa chọn
đang xét. Luồng nghiệp vụ có thể tìm rộng hơn hoặc xem xét bổ sung hàng
khi đã xác minh tình trạng trong catalog.

## 2. Điểm bàn giao và phạm vi của Sơn

| Người phụ trách | Việc làm | Bàn giao cho nhóm |
| --- | --- | --- |
| **Long** | Phụ trách phần xây danh mục chuẩn trước bàn giao. | Catalog có phiên bản, mã chuẩn theo SKU, tên và các thuộc tính nguồn dùng để phân biệt khi có. |
| **Sơn** | Dùng mã Long bàn giao để tìm thêm cách ghi trong kho gốc. Ưu tiên bản ghi khác cách viết và có ứng viên cùng họ dễ nhầm. Dùng từng bản ghi raw làm query để lấy năm mã chuẩn, rồi tổ chức chạy LLM đề xuất và người duyệt xác minh mapping. | Bộ query–catalog có nhãn, lý do và nguồn đối chiếu. Xuất dữ liệu 1–1 và `5 + NONE` từ cùng mapping, cùng báo cáo chất lượng nhãn, công duyệt và lỗi truy hồi. |

Sơn dùng phiên bản catalog được bàn giao làm đầu vào cố định cho mỗi
đợt. Kiểm mã, phiên bản và trường nguồn ở bước nhập để tạo ca gán nhãn.
Nếu một ca chưa thể chọn duy nhất theo dữ liệu đã nhận, giữ
`unresolved`. Chỉ số sau bàn giao mô tả các query so với phiên bản này.
[Phần bàn giao và lấy mẫu](catalog-query-labeling-protocol-2026-11-17.md)

Luồng của Sơn dùng truy hồi theo hai chiều. **Mã chuẩn → kho raw** giúp
tìm query có cách viết đa dạng. **Query raw → danh mục chuẩn** tạo năm
đáp án để gán nhãn và mô phỏng lúc sử dụng. Ở chiều thứ hai, mỗi đáp án
là một mã chuẩn, dù kho raw có nhiều tên cho cùng một SKU. Để đo độ phủ
thực tế trong phạm vi pilot, nhóm còn lấy một phần query trực tiếp từ
kho raw theo khung lấy mẫu đã định trước.

Ví dụ giả lập, Long bàn giao mã `C3` cho tuýp keo X200 50 ml, cùng các
mã riêng cho X200 30 ml và X210 50 ml. Sơn tìm được bản ghi gốc
“Keo X-200 0,05 L” và xác minh cùng SKU với `C3`. Nếu `C3` có trong
top-5 thì đó là đáp án đúng. Nếu `C3` đứng hạng 7, nhãn top-5 là
`NONE` và lưu lỗi truy hồi. Nếu bản ghi chỉ ghi “Keo X200” và dung tích
là thuộc tính phân biệt, giữ ca để duyệt thêm.

## 3. Các phương pháp và bằng chứng

| Phương pháp | Bài báo, cách thử và kết quả cụ thể | Quyết định áp dụng |
| --- | --- | --- |
| **Một LLM chấm từng cặp với guideline hoặc ví dụ** | Peeters, Steiner và Bizer thử trên sáu benchmark entity matching. Ví dụ trong prompt cải thiện khoảng 61% tổ hợp model–dataset mà họ thử. GPT-4 giảm trên WDC Products với cả ba cách chọn ví dụ, trong khi GPT-4o hưởng lợi trên các bộ được báo cáo. [EDBT 2025, mục 4.1–4.2, Bảng 5–6](https://www.openproceedings.org/2025/conf/edbt/paper-81.pdf) | Dùng làm đối chứng offline với cùng model và cùng hồ sơ nguồn. Nếu thêm ví dụ, thử trên dev đã gán, có cả viết tắt và biến thể gần nhau. |
| **Chấm từng cặp, so hai ứng viên và chọn cả danh sách** | Trên tám bộ record linkage với GPT-4o Mini, F1 trung bình của matching, matching 6-shot, comparing, selecting và ComEM lần lượt là **67,80; 77,94; 84,36; 82,26; 86,42** trên thang 100. Comparing thắng selecting trên **5/8** bộ. Cột chi phí trong bài là **1,21 USD** cho comparing và **0,17 USD** cho selecting. Mỗi bộ lấy 400 query, 300 query có match, với 10 ứng viên sau blocking và recall@10 từ 86,57% đến 99,96%. Kết quả 86,42 dùng thêm Flan-T5-XL lọc xuống top-4. [COLING 2025, mục 4.1–4.3, Bảng 4 và Hình 3](https://arxiv.org/html/2405.16884v3#S4) · [Bản xuất bản](https://aclanthology.org/2025.coling-main.8/) | So đủ ba cách trên cùng shortlist VTHH và kiểm ảnh hưởng thứ tự. Giữ selecting là ứng viên tiết kiệm lượt gọi. Xem luồng lọc rồi chọn là thí nghiệm riêng nếu dữ liệu chỉ ra lý do để thử. |
| **Teacher tạo silver để huấn luyện student** | Steiner và Bizer dùng GPT-5.2 gán cặp rồi train Ditto. Trên WDC Products, AL-Ditto + teacher đạt **72,17 ± 1,01** và bộ train benchmark đạt **71,23 ± 0,83**. Bài báo trung bình ± độ lệch chuẩn từ ít nhất ba seed train trên mỗi tập đã lấy. Bảng 2 không đánh dấu chênh lệch WDC có ý nghĩa thống kê. Trên billiger.de, hai con số là **60,00 và 65,09**. Khi giữ nguyên cặp WDC và chỉ đổi nhãn, kết quả là **70,90**. [Preprint v2 ngày 05/10/2026, mục 3–4.1, Bảng 2–3](https://arxiv.org/html/2606.28823v2) | Giữ nguồn nhãn để sau pilot đo riêng giá trị của teacher và cách chọn mẫu trên student. |
| **Người duyệt gợi ý của LLM** | Schroeder, Roy và Kabbara thấy người gán làm tác vụ văn bản chủ quan không nhanh hơn khi có gợi ý. Gợi ý làm đổi phân phối nhãn và nâng điểm báo cáo nếu dùng nhãn có hỗ trợ để chấm cùng LLM. Tóm tắt trên trang ACL Anthology ghi **350 người, 7.000 lượt, 4 điều kiện**. PDF và arXiv lại ghi **410 người**. Đề xuất dùng kết luận chung và ghi rõ chênh lệch phiên bản khi dẫn quy mô mẫu. [Tóm tắt ACL Anthology](https://aclanthology.org/2025.findings-acl.1323/) · [PDF](https://aclanthology.org/2025.findings-acl.1323.pdf) · [arXiv](https://arxiv.org/abs/2507.15821) | Dùng tham chiếu mù và đo thời gian thật. Lợi ích về chất lượng, độ phủ và chi phí được đo riêng. |

Nghiên cứu nền về chọn ca khó và nhãn yếu giúp giải thích thiết kế lấy
mẫu. WDC Products chủ động tạo bộ có 20%, 50% hoặc 80% sản phẩm có đối
thủ gần. Meduri và cộng sự thử chọn mẫu chủ động để giảm số nhãn cần
dùng. SIMPLE-EM đạt F1 cao nhất trên 9/11 bộ trong nhóm đối chứng yếu/
không giám sát ở Bảng 3, với trung bình 0,861 so với 0,772 của Snorkel.
Pilot dùng mẫu ca khó và quy tắc kiểm bằng chứng. Hai thuật toán active
learning và hợp nhất nhiều nguồn nhãn nằm ngoài phép so này.
[WDC Products, EDBT 2024, mục 3.4](https://openproceedings.org/2024/conf/edbt/paper-14.pdf) · [Meduri và cộng sự, SIGMOD 2020](https://doi.org/10.1145/3318464.3380597) · [Wu và cộng sự, SIGMOD 2023, Bảng 3](https://www.microsoft.com/en-us/research/uploads/prod/2023/06/Ground-Truth-Inference-for-Weakly-Supervised-Entity-Matching.pdf)

Hai đề phòng cụ thể có cơ sở thực nghiệm. Turpin và cộng sự cho thấy LLM
có thể viết lời giải thích hợp lý cho đáp án sai khi bị thiên lệch đầu vào.
Vì vậy, kiểm **đoạn trích và thuộc tính**, thay vì chấm theo văn giải thích.
Tam và cộng sự đo suy giảm hiệu năng trên MMLU khi `None of the above` thay
đáp án đúng. Điều này đặt ra phép thử riêng cho khả năng bác bỏ cả shortlist
VTHH. [Turpin và cộng sự, NeurIPS 2023](https://neurips.cc/virtual/2023/poster/71118) · [Tam và cộng sự, Findings of ACL 2025](https://aclanthology.org/2025.findings-acl.1031/)

Teofili và cộng sự thử ba LLM trên mười bộ entity resolution, trong đó
có Claude 4.6 Sonnet và ChatGPT-5. Lời tự giải thích thường thiếu ổn định,
bám yếu vào tiêu chí mô hình thực sự dùng và lệch với kết quả khi sửa đầu
vào. Điều này củng cố việc yêu cầu bằng chứng nguồn có thể đối chiếu.
Phép sửa một thuộc tính cho VTHH bên dưới là thiết kế của nhóm dựa trên
bài này. Fu và cộng sự cũng khảo sát kích thước và thứ tự nhóm, trong
bài toán dedup/phân cụm. Giữ K = 5 và kiểm thứ tự trên dev là cách áp
dụng vào phép so hiện tại. [Teofili và cộng sự, PVLDB 2026, mục 4.1](https://www.vldb.org/pvldb/vol19/p3538-teofili.pdf) · [Fu và cộng sự, SIGMOD 2026, mục 3](https://arxiv.org/html/2506.02509)

Với SKU chưa xuất hiện trong dữ liệu train, cần giữ kết quả riêng. Trong
preprint của Steiner và Bizer, GPT-5.2 đối sánh cặp trực tiếp đạt **84,47 F1**
trên WDC Products, còn Ditto học nhãn của teacher đạt **72,17 ± 1,01**.
WDC có 100% thực thể chưa thấy trong train. Trên billiger.de với 50%
thực thể chưa thấy, teacher đạt **75,71** và student **60,25 ± 3,87**.
Hai hàng này nằm trong Bảng 7, cột GPT-5.2 `Direct` và `Ditto`,
trang 9 của PDF v2. Các số teacher là một lượt zero-shot. Ditto là
cross-encoder. Nếu nhóm dùng bi-encoder cho student, cần đo riêng theo
SKU đã thấy/chưa thấy với chính kiến trúc đó.
[Steiner và Bizer, preprint v2, trang 9, Bảng 7](https://arxiv.org/pdf/2606.28823v2#page=9)

Cũng cần đo chi phí và tốc độ để thấy khi nào lợi ích F1 đáng chi trả.
Bản **v1** trên năm benchmark báo Ditto nhanh hơn LLM trực tiếp
**41,5–534 lần**. API gán nhãn cho năm bộ tốn **28,31–40,88 USD**,
còn khoảng **470 giờ** là ước lượng công gán tay của tác giả. Bản **v2**
mở rộng lên tám benchmark và báo **34–459 lần** trên cấu hình của họ,
với API trung bình **5,86–8,11 USD mỗi bộ train** theo cách chọn mẫu.
Đây là số theo benchmark và hạ tầng trong bài. Khi đánh giá vận hành
VTHH, đo riêng **chi phí tạo nhãn một lần** và **chi phí, thông lượng,
độ trễ mỗi query**, giữ cùng phạm vi và ngân sách truy hồi khi so
student với LLM chấm trực tiếp. Báo chất lượng theo SKU đã thấy/chưa
thấy song song với chi phí.
[Preprint v1, mục 4.7–4.8](https://arxiv.org/html/2606.28823v1) · [Preprint v2, mục 4.7, Bảng 8–9](https://arxiv.org/html/2606.28823v2#S4.SS7)

## 4. Quy trình đề xuất

1. **Khóa danh mục và quy tắc định danh.** Long bàn giao snapshot có mã
   chuẩn, thuộc tính định danh, quy cách, aliases và bằng chứng nguồn. Sơn
   dùng chiều danh mục → raw để tìm cách gọi khó, rồi truy hồi raw → danh
   mục để tạo năm mã chuẩn khác nhau. Giữ mẫu lấy trực tiếp từ raw trong
   phạm vi pilot. Chia tập theo query và nhóm bản sao trước khi sinh
   shortlist, và theo SKU nếu đánh giá khả năng tổng quát sang SKU mới.
2. **LLM đề xuất mapping trên nhóm.** Dùng một model cố định ở pilot. Input
   gồm mô tả raw, các trường có nguồn, năm ứng viên và quy tắc cùng SKU theo
   nhóm hàng. Output có cấu trúc gồm mã đề xuất hoặc `NONE`/`unresolved`,
   các thuộc tính quyết định và tham chiếu trường hoặc đoạn trích hai
   phía. Sắp xếp ứng viên theo thứ tự có thể tái lập, lưu thứ tự thực tế
   và kiểm độ nhạy khi đảo vị trí trên tập dev. Nếu LLM chưa chọn được,
   người duyệt có thể tìm mã ngoài shortlist bằng giao diện hiện có.
3. **Kiểm và duyệt.** Kiểm JSON, ID, trường/đoạn trích với nguồn, định dạng
   đơn vị và xung đột thuộc tính có thể xác minh. Giữ đề xuất gốc và kết
   quả kiểm. Thiếu chứng cứ hoặc xung đột thì chuyển người duyệt. Giao
   diện hỗ trợ để lựa chọn ban đầu trống, hiện đoạn trích và cho phép sửa
   dễ dàng. Pilot cho người duyệt chốt mọi ca. Phân biệt đề xuất máy,
   quyết định có trợ giúp và tham chiếu gán mù trong dữ liệu.
4. **Sinh đầu ra từ quyết định đã chốt.** Mapping đã xác minh + snapshot
   duy nhất theo SKU cho phép suy nhãn từng cặp, và dùng lại khi chạy
   retriever khác trong cùng snapshot. Ví dụ mã đúng `C3` đứng hạng 2,
   nhãn nhóm là `C3`, nhãn cặp là `[0,1,0,0,0]`. Nếu mã đúng ở ngoài top-5,
   nhãn nhóm là `NONE` với `none_reason = retrieval_miss`. Nếu người
   duyệt loại được từng mã trong top-5 thì cũng có thể chốt `NONE`.
   Trường `none_reason` mô tả mức bằng chứng trên snapshot đang dùng.

| `none_reason` | Khi nào ghi | Ý nghĩa ở cấp catalog |
| --- | --- | --- |
| `retrieval_miss` | Đã xác minh mã đúng có trong catalog nhưng nằm ngoài top-5. | Đã có mã. |
| `all_excluded` | Có bằng chứng loại đủ năm mã, còn thiếu kết luận ở ngoài shortlist. | Chưa xác minh SKU có trong catalog hay không. |
| `catalog_gap` | Đã xác định SKU của query và có đủ bằng chứng theo quy trình tra rộng rằng SKU vắng trong snapshot. | Vắng trong snapshot được dùng cho đợt này. |

Nếu thiếu bằng chứng để cả chọn mã lẫn loại đủ năm mã, giữ
`unresolved`, không sinh nhãn cặp 0/1. Tỷ lệ chọn `NONE` có thể đổi khi
retriever hoặc catalog đổi. SKU vắng trong snapshot cũng chưa chứng minh
hàng mới phát sinh. Chỉ chuyển sang luồng đề xuất mã mới khi đủ bằng chứng
và có người phê duyệt nghiệp vụ.

Pilot dùng giao diện offline đang có cho gán tay và xuất nhãn. Sau khi
được duyệt, cần nối đầu ra LLM và thời gian duyệt vào giao diện, đồng thời
bổ sung `none_reason` cho cả ba tình huống ở trên. Adapter nhận catalog
thật phụ thuộc định dạng bàn giao.
[Hướng dẫn bản offline](catalog-choice-labeling.md) · [Đặc tả bàn giao](catalog-query-labeling-protocol-2026-11-17.md)

## 5. Các tối ưu để chốt cho pilot

**Cấu hình triển khai đầu tiên.** Selecting một lượt, JSON có trích
dẫn, kiểm bằng chứng rồi xuất đề xuất chờ duyệt. Chọn theo nhóm vẫn là
phương án gần bài toán nhất để so, dựa vào ComEM. Dùng kết quả kiểm độ
tin cậy của lời giải thích trong Teofili để yêu cầu trích dẫn kiểm được.
Phần tạo request và nhập phản hồi offline có thể thử trước bàn giao
trên batch giả. [ComEM, COLING 2025](https://aclanthology.org/2025.coling-main.8/) · [Teofili và cộng sự, PVLDB 2026](https://www.vldb.org/pvldb/vol19/p3538-teofili.pdf) · [Hướng dẫn CLI](catalog-choice-labeling.md)

Hai hướng mới có thể đưa vào phép thử theo thứ tự:

- **Ví dụ đa dạng trong prompt.** Akashi, Ogawa và Tayama báo
  D-diversity thường cải thiện trung bình so với chọn ngẫu nhiên và
  cạnh tranh với chỉ 10 cặp đã gán trong thiết lập của họ. Bài làm
  matching từng cặp. Với VTHH, thử prompt chỉ có guideline và prompt
  thêm một số ví dụ dev khóa trước, gồm cùng hàng khác tên, khác quy
  cách, `NONE` và thiếu bằng chứng. Đo tác dụng trên các ca dev chưa dùng
  làm ví dụ. Giữ ít biến số trước khi thử chọn ví dụ tự động theo query.
  [Akashi và cộng sự, IEEE Access, 01/07/2026](https://doi.org/10.1109/ACCESS.2026.3708863)
- **Chấm điểm nhị phân rồi chuyển ca khó.** Preprint ngày 25/10/2026
  của Steiner, Peeters và Bizer báo mô hình chấm điểm PPLX v1.2 tăng từ
  **89,13 lên 91,07 F1 trung bình** khi chuyển ca bất định sang nhóm
  LLM, với thiết lập đối sánh cặp. Hướng này đáng thử sau khi pilot
  có nhãn mù và cho thấy chi phí lượt đầu là nút thắt. Tín hiệu nhị
  phân trong bài chưa cho nhóm bằng chứng cấp thuộc tính hay quyết định
  `NONE` trên shortlist. [Preprint, mục 6.3 và Bảng 12](https://arxiv.org/html/2610.34626#S6.SS3)

Preprint của LinkedIn ngày 26/10/2026 nghiên cứu chấm điểm nhiều nhãn
độc lập. Hệ thống chấm điểm của họ đạt **1,24 lần thông lượng offline**
so với sinh một danh sách nhãn trong thiết lập Bảng 3. Hai hệ thống
cũng khác checkpoint và cách chạy. Đây là tài liệu cho giai đoạn tối
ưu thông lượng khi đã biết việc sinh JSON là nút thắt. Bài VTHH còn cần
chọn duy nhất, giữ `NONE` và kiểm truy vết từng nhận định.
[From Generation to Scoring, preprint tháng 10/2026, mục 6.3](https://arxiv.org/html/2610.36383#S6.SS3)

| Tối ưu | Thực hiện | Cách biết có lợi |
| --- | --- | --- |
| **Một lượt xem đủ năm mã** | Gửi query, năm mã và các trường nguồn có tác dụng phân biệt SKU. Giữ tên gốc và trạng thái thiếu thuộc tính. Ẩn điểm retriever, dùng mã tạm ổn định trong từng nhóm. Yêu cầu JSON ngắn có trạng thái từng mã, thuộc tính quyết định và tham chiếu bằng chứng hai phía. | So selecting với matching và comparing trên cùng ca. Đo chi phí mỗi đề xuất đúng, số ca đề xuất đúng, tỷ lệ bỏ qua và tỷ lệ chọn bừa trên nhóm vắng đáp án. Một lượt là ngân sách thông thường của selecting. Tính cả mọi lượt retry. |
| **Kiểm bằng code trước khi hiển thị đề xuất** | Kiểm ID, đoạn trích và vai trò thuộc tính. Với số đo cùng vai trò, so ở cùng đơn vị, ví dụ `0,05 L = 50 ml`. Nếu có xung đột trên thuộc tính mà policy dùng để phân biệt SKU, chuyển người duyệt. Nếu thiếu bằng chứng, giữ `unresolved`. `NONE` phải có căn cứ loại cả năm. | Báo số đề xuất sai bị chặn và số đề xuất đúng cũng bị chặn, cùng lỗi còn lọt qua. Kiểm đoạn trích xác nhận nguồn văn bản, còn người duyệt xác minh ý nghĩa nghiệp vụ. |
| **Thử một lượt so bổ sung theo điều kiện khóa sẵn** | Trước khi chạy, khóa tín hiệu kích hoạt, cách chọn hai mã và cách dùng kết quả. Đề xuất thử khi hai mã cùng họ chỉ khác một thuộc tính phân biệt và trường nguồn đủ để đối chiếu thuộc tính đó. Ví dụ 30 ml và 50 ml cùng model và query có dung tích đọc được. Chọn cặp theo quy tắc cố định trên dữ liệu đầu vào. Ca thiếu thuộc tính gốc chuyển người duyệt. | Đây là thăm dò trên dev. Giữ kết quả trước/sau để tính số ca sai thành đúng trừ số ca đúng thành sai. Báo riêng chuyển sang hoặc rời `unresolved`, độ phủ và chi phí tăng thêm. Hai lượt đọc cùng nguồn nên có thể mắc cùng lỗi. |
| **Prompt ít nhiễu và khả năng tái lập** | Khóa model, prompt, schema, policy, snapshot và thứ tự hiển thị. Giữ ví dụ đã thẩm định theo nhóm hàng nếu có ích trên dev. Có thể dùng lại phản hồi cho đầu vào và phiên bản giống hệt. Lượt đo biến động và thử nghiệm đổi thứ tự cần ghi là lượt riêng. | Đo tỷ lệ lỗi JSON, đoạn trích sai, token, chi phí và độ phủ. Giữ nguyên đặc tả đánh giá khi thử prompt ngắn hơn hoặc bỏ trường dư. |

**Kiểm thử phản thực trên tập con dev.** Chọn query đã xác minh mà
shortlist chứa cả mã X200 50 ml và mã anh em X200 30 ml, cùng các
thuộc tính định danh khác. Người duyệt chốt trước đáp án cho từng bản.
Giữ danh mục, năm ứng viên, thứ tự và mã tạm cố định.

- **Biến thể quyết định.** Đổi dung tích **phía query** từ 50 ml thành
  30 ml. Sửa đồng bộ tên và trường cấu trúc có chứa giá trị đó. Loại ca
  khỏi phép thử nếu một mã hoặc trường nguồn khác vẫn mã hóa 50 ml và
  không thể giữ các thuộc tính còn lại nhất quán. Đáp án phải chuyển sang
  mã X200 30 ml nếu nó là mã đúng duy nhất.
- **Đối chứng âm.** Đổi chữ hoa/thường ở tên hãng hoặc thêm từ đệm không
  có ý nghĩa định danh. Kỳ vọng giữ mã X200 50 ml. Có thể thêm đối chứng
  quy đổi `50 ml → 0,05 L`, cũng kỳ vọng giữ mã.
- **Chấm hành vi và bằng chứng.** Báo số ca đổi đúng sang mã anh em, số
  ca giữ đúng ở đối chứng, số ca mà trích dẫn trỏ tới đúng trường dung
  tích vừa chỉnh và chi phí lượt thử. Chấm cặp gốc–biến thể theo query
  gốc. Các bản chỉnh dùng cho chẩn đoán dev và được đánh dấu giả lập.
[Teofili và cộng sự, PVLDB 2026, mục 4.1](https://www.vldb.org/pvldb/vol19/p3538-teofili.pdf)

**Ghi thiết kế lấy mẫu ngay từ dev.** Với mẫu tự nhiên, khóa khung
lấy mẫu và quy tắc chia tầng trước khi rút. Lưu phiên bản khung,
tầng, số lượng trong tầng `N_h`, số được lấy `n_h`, seed và xác suất
chọn từng query. Khi rút ngẫu nhiên đều trong tầng, xác suất là
`n_h / N_h`. Nếu chỉ một phần được gán mù, lưu thêm xác suất vào mẫu
gán mù có điều kiện ở bước hai. Giữ xác suất dương ở các tầng cần báo
cáo. Mẫu chọn có chủ đích phục vụ chẩn đoán và được báo riêng. Khi
mở rộng, độ tự tin của LLM có thể giúp phân bổ công kiểm. Nhãn tham
chiếu vẫn dựa vào người gán và việc tra cứu.

PPI cho phép ước lượng một đại lượng bằng dự đoán trên khung lớn cộng
hiệu chỉnh sai biệt đo trên mẫu có nhãn thật. Bản finite-population gốc
dùng mẫu con đều. Nếu lấy phân tầng hoặc ưu tiên theo confidence, cần
dùng công thức và khoảng tin cậy phù hợp với thiết kế. CDI giảm nhu cầu
nhãn người hơn 25% trên ba tác vụ của bài gồm lịch sự, lập trường và
thiên lệch. Đây là tín hiệu để thử khi khung VTHH đủ lớn và có đại
lượng dự đoán cùng mục tiêu cần ước lượng. Ví dụ ước lượng `catalog_gap`
cần tín hiệu về catalog; nhãn `NONE` cấp shortlist có một phạm vi khác.
So độ rộng khoảng tin cậy với kiểm toán dùng nhãn người ở cùng ngân
sách trước khi áp dụng PPI/CDI.
[Angelopoulos và cộng sự, Science 2023, phụ lục B và E](https://arxiv.org/html/2301.09633) · [Gligorić và cộng sự, NAACL 2025](https://aclanthology.org/2025.naacl-long.179/)

Đề xuất chốt ngay **một teacher, K = 5, selecting một lượt làm phương án
chính để thử, cùng validator và người duyệt chốt**. Giữ matching và
comparing làm đối chứng. Phép so bổ sung theo điều kiện trên dùng để
thăm dò. PPI/CDI, student và chọn backbone phục vụ giai đoạn sau.

Với 60 query và đủ năm mã mỗi query, một lượt selecting cho mỗi nhóm
tốn 60 lượt gọi trước retry. Hỏi từng cặp riêng tốn 300 lượt. Comparing
nếu chạy đủ bốn lượt so và một lượt xác minh mã đứng đầu cũng tốn 300
lượt, cộng phần kiểm các mã còn lại khi cần. Đây là dự toán theo giao
thức dev, chưa quy ra tiền vì số token và chi phí thực tế còn phải đo.

## 6. Phép thử để cả nhóm quyết định

**Hiệu chỉnh.** Dự kiến 60 query dev gồm **24 query tự nhiên** và
**36 query làm giàu ca khó**. Đặt mục tiêu tối thiểu **18 ca vắng đáp
án đã xác minh** trong phần làm giàu. Giữ nguyên mẫu tự nhiên dù có
ít ca `NONE`. Khóa cách nhận diện ca khó trước khi xem kết quả máy,
chẳng hạn cùng SKU nhưng tên khác cách viết, hoặc hai mã cùng họ chỉ
lệch một thuộc tính phân biệt. Nếu chưa gom đủ 18 ca, báo thiếu bao
nhiêu và xem kết quả vắng đáp án là thăm dò. Báo số chọn bừa trên số ca
đã xác minh, kèm danh sách ID ca để kiểm. Tách `retrieval_miss`,
`all_excluded` và `catalog_gap` khi đủ dữ liệu và ghi số ca mỗi loại
kể cả khi số nhỏ. Trên cùng model, dữ kiện, shortlist và policy, so
ba cách:

1. **Matching.** Chấm từng cặp. Tổng hợp theo hai quy tắc khóa trước. Quy
   tắc cơ bản chỉ chốt mã khi đúng một mã được xác nhận và bốn mã còn lại
   được loại. Quy tắc thứ hai giữ điều kiện này và yêu cầu thêm mức bằng
   chứng tối thiểu theo rubric. Cả hai chỉ trả `NONE` khi loại đủ năm mã.
2. **Comparing.** Cho LLM so hai ứng viên mỗi lần, chọn mã có bằng chứng
   phù hợp hơn hoặc ghi chưa phân biệt. Dùng cây so sánh cố định và kiểm
   độc lập mã đứng đầu với query. Thắng tương đối chỉ cho biết thứ tự.
   Muốn trả `NONE` vẫn cần loại đủ năm mã. Tính chi phí cả lượt so, lượt
   xác minh và lượt mở rộng để kiểm các mã còn lại.
3. **Selecting.** Cho LLM đọc cả năm mã trong một lượt và trả dự đoán cấp
   nhóm có dẫn chứng. Kiểm thay đổi kết quả khi đổi thứ tự trên tập con.

So cả ba với tham chiếu mù và ghi lỗi, số lượt gọi, chi phí và độ phủ.
Dev dùng để chọn nhánh đưa sang đợt đánh giá độc lập. Một chênh lệch
nhỏ quan sát được trên 60 query là tín hiệu để thử lại. Quy tắc gọi thêm
cần được kiểm lại trên tập độc lập nếu được đưa sang đợt sau.
Luồng lọc rồi chọn kiểu ComEM chỉ là thí nghiệm tiếp theo nếu dev cho thấy
lợi ích đáng đo thêm. Khi thử luồng đó, đo cả số mã đúng bị lọc mất.
Nếu Sơn và Long đã gán tham chiếu cho cùng query rồi mới xem đề xuất,
thời gian ở dev chỉ phục vụ ước lượng nguồn lực. Phép đo hiệu quả duyệt
cần người xem ca đó lần đầu và có phân công chéo như bên dưới.

**Đo truy hồi và độ phủ catalog sau bàn giao.** Ước lượng trên mẫu query
tự nhiên lấy trực tiếp từ raw trong phạm vi đã định, trước khi xem thứ
hạng. Người gán có thể tìm ngoài top-5 để xác minh mã đúng hoặc tình
trạng vắng. Báo `Hit@5` (cũng là recall theo query khi chỉ có một mã
đúng), với mẫu số là số query có mã đúng đã xác minh trong snapshot.
Báo số `catalog_gap` xác minh được trên tổng mẫu tự nhiên, kèm số ca
chưa xác minh ở cấp catalog. Nếu còn nhiều ca chưa rõ, báo khoảng từ
tỷ lệ vắng đã xác minh đến tỷ lệ nếu mọi ca chưa rõ đều vắng.
Các query tìm ngược từ mã chuẩn dùng để phân tích lỗi và làm giàu train.
Chỉ số trên nhóm này mô tả nhóm đã chọn và được báo riêng.

**Đánh giá quy trình.** Trên tập độc lập, so **gán tay** và **LLM đề xuất
+ người duyệt**. Cùng query, cùng khả năng tìm rộng và cùng quy tắc gán.
Dùng cùng giao diện, chỉ thay việc hiển thị đề xuất. Cho người duyệt làm
quen bằng vài ca ngoài tập đo, rồi đảo thứ tự các phiên gán tay và có
hỗ trợ giữa những người duyệt để cân bằng hiệu ứng học. Mỗi người chỉ
thấy một phiên bản của cùng query. Trước khi phân ca, ghi rõ ai gán mỗi
nhánh, hai người nào gán tham chiếu mù và ai phân xử mù khi bất đồng.
Người đã thấy đề xuất của ca không tham gia xác minh mù ca đó. Khóa
tham chiếu trước khi ghép kết quả. Nếu nhân sự mới có Sơn và Long, dùng
đợt đó cho hiệu chỉnh dev. Phép so chính thức cần thêm người để giữ các
vai trò độc lập.

| Câu hỏi của nhóm | Thước đo |
| --- | --- |
| Có chốt sai mã nhiều hơn không? | Tỷ lệ chốt sai trên cùng tập query có tham chiếu đủ rõ, kèm độ phủ chốt trên toàn bộ tập. Báo riêng nối sai SKU, chọn mã khi cả năm đều sai, bỏ qua mã có trong top-5 và ca thiếu bằng chứng. Với ca chưa có tham chiếu phân xử được, tính chênh lệch ghép cặp theo kịch bản thuận lợi và bất lợi cho nhánh LLM, dùng cùng một đáp án khả dĩ cho hai nhánh trên mỗi query. |
| Có tiết kiệm công và tiền không? | Thời gian từ mở ca đến lưu, số mapping đúng trên mỗi giờ duyệt và tổng chi phí mỗi mapping đúng. Tính API, lượt lỗi/retry, thời gian duyệt, kiểm toán mù định kỳ và công xử lý bất đồng. Chi phí xây tập đánh giá độc lập dùng chung được ghi riêng để tránh tính hai lần. Báo thời gian chờ riêng nếu không chặn người duyệt. |
| Có học được ca khó hơn không? | Sau pilot gán nhãn, so student cùng backbone và cùng test mù giữa train có bộ nhãn mới và baseline hiện tại. Báo trên ca khó và mẫu tự nhiên. Đối chứng cùng lượng mẫu nếu muốn tách tác dụng của việc chọn ca khỏi tác dụng tăng số lượng. Báo Hit@5 riêng với top-1 điều kiện có đáp án. |

**Chốt ngưỡng sau dev.** Các mốc giảm 20% thời gian và tăng tối đa 3 điểm
phần trăm lỗi là kịch bản để lập kế hoạch. Cỡ chính thức cần tính từ tỷ
lệ bất đồng theo query, số ca `NONE` từng nguyên nhân, phụ thuộc theo SKU
và nguồn lực. Chọn biên có ý nghĩa nghiệp vụ, cách tính khoảng tin cậy và
cỡ mẫu trước khi mở tập độc lập. Minh họa, với 200 query độc lập, chênh
lệch quan sát bằng 0 và xấp xỉ chuẩn, cận trên một phía 95% là
*1,645 × √d / 200*, trong đó *d* là số query hai nhánh bất đồng về việc
chốt sai. Mốc 3 điểm phần trăm chỉ qua được khi *d* tối đa 13 theo
xấp xỉ này. Kết luận chính thức cần phương pháp phù hợp cho bất đồng ít
và query có chung SKU.

Các kết cục dự kiến gồm:

- Nhanh hơn với chất lượng đạt ngưỡng, hoặc cùng thời gian nhưng chất
  lượng hay độ phủ tốt hơn ở mức chi phí nhóm chấp nhận. Xem xét mở rộng
  trong phạm vi đã thử.
- Chưa đủ để kết luận. Giữ quy trình gán tay và bổ sung dữ liệu nếu cần.
- Nhánh hỗ trợ thua về tiêu chí đã khóa. Quay về gán tay.

**Đề nghị duyệt**

1. Duyệt phạm vi **khoảng 60 query development sau bàn giao**, một teacher
   cố định và người chốt mọi ca. So matching, comparing và selecting
   trên dev. Gán tay làm mốc cho phép so quy trình.
2. Duyệt cách ghi `none_reason` và phép đo mẫu tự nhiên nêu trên.
3. Chốt nhân sự, cỡ mẫu, ngưỡng chất lượng, thời gian và ngân sách sau dev,
   trước khi mở tập đánh giá độc lập.

Kết quả cần mang về là một bộ mapping truy vết được, so sánh chất lượng
và chi phí với gán tay, và quyết định mở rộng dựa trên dữ liệu của nhóm.
