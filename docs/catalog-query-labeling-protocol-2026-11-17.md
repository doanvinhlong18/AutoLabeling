# Gán nhãn query–catalog từ danh mục chuẩn

**17/11/2026 · Đề xuất cho pilot.** Long phân cụm để lấy mẫu đa dạng và
bàn giao danh mục chuẩn đã kiểm tra. Sơn dùng danh mục đó để tìm query từ
kho gốc, xác minh query thuộc mã nào và xuất cùng một nguồn nhãn cho bài
1–1 và bài chọn 5 + `NONE`.

## Bàn giao từ Long

Catalog pilot cần mã chuẩn ổn định, tên chuẩn, nhóm hàng, họ sản phẩm nếu
có, thuộc tính phân biệt SKU, đơn vị/quy cách và các record nguồn đã được
xác nhận. Mỗi liên kết nguồn giữ phạm vi, phiên bản bản ghi, bằng chứng và
trạng thái duyệt. Bàn giao cả phiên bản snapshot và identity policy để Sơn
dùng lại đúng nghĩa của nhãn. Cụm phục vụ độ phủ có thể chứa nhiều SKU.
Mỗi mã chuẩn đại diện cho một SKU bán được theo quy cách đã chốt.

Giữ các biến thể gần nhau đã xác minh khác SKU, chẳng hạn cùng model bút
nhưng khác màu hoặc cỡ ngòi. Lưu thẻ ca khó độc lập với nhóm hàng để một
mẫu có thể mang nhiều thẻ. Chọn mẫu theo nhóm hàng, nguồn và loại thuộc tính.
Rà riêng cả lỗi gộp hai SKU và lỗi cấp hai mã cho cùng SKU. Có thể bàn giao
theo đợt nhỏ để kiểm quy trình trong khi Long xây bản lớn hơn.
[WDC Products, EDBT 2024, mục 3](https://openproceedings.org/2024/conf/edbt/paper-14.pdf)

## Sơn lấy query và xác minh nhãn

1. **Tìm ngược để làm giàu train.** Từ mã chuẩn, tìm các bản ghi raw bằng
   retriever hiện có và khóa thuộc tính có nguồn, như model hoặc quy cách.
   Lấy ở nhiều hạng, nhiều nguồn và nhiều cách viết. Ưu tiên positive khác
   tên và các họ có đối thủ gần. Giữ một phần query lấy từ raw theo khung
   xác định trước để đo phân bố tự nhiên trong phạm vi catalog pilot.
2. **Gán `raw_query → canonical_id` trước.** Dùng guideline theo nhóm
   hàng, tham chiếu trường nguồn của hai phía và ghi lý do nếu còn mơ hồ.
   LLM có thể đề xuất mã và trích bằng chứng. Người duyệt kiểm đoạn nguồn
   và ý nghĩa của thuộc tính như model, màu, điện áp hoặc pack. Tập đánh
   giá do hai người gán độc lập khi dự đoán máy bị ẩn, cho phép tra rộng
   trong catalog. Phân xử bất đồng và khóa nhãn trước khi chấm mô hình.
3. **Chạy xuôi để xuất top-5.** Dùng query raw đã xác minh để truy hồi năm
   mã chuẩn khác nhau từ snapshot cố định. Gom aliases theo mã trước khi
   lấy top-5. Luồng tìm từ mã chuẩn sang raw tạo ứng viên cho việc chọn
   query. Nếu muốn đánh giá trực tiếp top-5 bản ghi raw, cần gom các bản ghi
   cùng SKU hoặc đánh dấu nhóm nhiều positive trước khi đánh giá mục tiêu
   một đáp án.

Ví dụ query đã xác minh thuộc `C3`. Shortlist
`[C8,C3,C12,C6,C1]` cho nhãn danh sách `C3` và vector cặp
`[0,1,0,0,0]`. Suy ra các số 0 từ mapping đã xác minh và tính duy nhất
của mã theo policy. Nếu đổi retriever và `C3` tụt khỏi top-5, vẫn dùng
mapping cũ để tạo `NONE` và ghi lỗi truy hồi. Kiểm tra trước khi xuất
những ca có hai mã cùng claim một SKU, các query tổng quát và nguồn thiếu
thuộc tính quyết định.

| Bằng chứng | Nhãn danh sách | Trạng thái catalog |
| --- | --- | --- |
| Mã đúng đã xác minh trong top-5 | ID mã đúng | Có trong snapshot |
| Mã đúng đã xác minh ngoài top-5 | `NONE` | Có trong snapshot, lỗi truy hồi |
| Đã loại đủ năm mã, chưa xác minh ngoài shortlist | `NONE` | Chưa xác minh |
| Xác minh vắng trong snapshot, hoặc loại một nhóm mã cùng toàn bộ aliases khỏi snapshot đối chứng | `NONE` | Vắng đã xác minh hoặc vắng có kiểm soát, lưu riêng |
| Chưa đủ bằng chứng để chọn hoặc loại hết | `unresolved` | Chưa xác minh |

Giữ `unresolved` cho review và loại khỏi dữ liệu chọn sáu đáp án đã giải
quyết. Đánh giá `NONE` tự nhiên riêng với `NONE` có kiểm soát. Trên luồng
phục vụ, `NONE` có thể mở rộng tìm kiếm. Đề xuất mã mới cần bằng chứng
vắng đủ cho catalog và người có nghiệp vụ xác nhận.
[BLINKout, CIKM 2023](https://arxiv.org/html/2302.07189v4)

## Nghiên cứu áp dụng vào pilot

| Nghiên cứu gốc | Áp dụng và giới hạn |
| --- | --- |
| [WDC Products, EDBT 2024, mục 3](https://openproceedings.org/2024/conf/edbt/paper-14.pdf) | Tác giả dùng mã sản phẩm làm tín hiệu gom offer, làm sạch cụm rồi lấy SKU gần nhau để tạo ca khó, kèm mẫu ngẫu nhiên. VTHH cần xác minh nguồn của trường model, quy cách và mã trước khi dùng làm bằng chứng định danh. |
| [CrowdER, PVLDB 2012](https://www.vldb.org/pvldb/vol5/p1483_jiannanwang_vldb2012.pdf) | Máy lọc ứng viên và người xác minh. Tác giả thử giao diện duyệt theo cụm để bớt so lặp. Mượn cách nhóm bằng chứng để người duyệt thấy các biến thể cạnh tranh, giữ quyết định riêng theo SKU. |
| [Meduri và cộng sự, SIGMOD 2020](https://doi.org/10.1145/3318464.3380597) | Active learning có thể đạt chất lượng gần phương án học giám sát với ít nhãn hơn trên các bộ họ thử. Sau một lô gán ban đầu, ưu tiên query mà các hệ thống truy hồi hoặc matcher bất đồng. Giữ mẫu ngẫu nhiên để đo chất lượng nhãn và so hiệu quả trên cùng ngân sách người duyệt. |
| [Peeters, Steiner và Bizer, EDBT 2025, mục 4.1–4.2](https://www.openproceedings.org/2025/conf/edbt/paper-81.pdf) | Ví dụ và quy tắc trong prompt có hiệu quả khác nhau theo model và bộ dữ liệu. Thử teacher với guideline và ví dụ SKU đã duyệt trên dev trước khi mở rộng. Span trỏ về văn bản gốc để người duyệt kiểm tra. |
| [ComEM, COLING 2025, mục 3.4 và 4.3](https://aclanthology.org/2025.coling-main.8.pdf) | Cho LLM xem shortlist với lựa chọn `NONE` là một phương án đề xuất nhãn, có ảnh hưởng của vị trí đáp án. Có thể thử trên một tập con và đối chiếu với mapping gán mù. Phép thử này khác với so hai mục tiêu train pairwise và listwise trên cùng nguồn nhãn. |
| [Steiner và Bizer, preprint 2026, mục 2](https://arxiv.org/html/2606.28823v2) | Nghiên cứu gần với teacher tạo nhãn cho student, có so cách lấy cặp và hậu xử lý. Xem như tham khảo cho train silver. Ở VTHH, giữ nhãn máy, nhãn có người kiểm và nhãn test độc lập theo nguồn. |

Đợt đầu nên đo số mapping xác minh được trên mỗi giờ duyệt, độ đồng thuận
trước phân xử, tỷ lệ unresolved và lỗi nhãn trên một mẫu kiểm mù phân tầng.
Phân tầng theo nguồn query, nhóm hàng, loại ca khó và tình trạng đơn vị.
Ghi cả số mã và query thực sự khác nhau. Với selector, báo Hit@5 trên
query có mã đúng trong catalog, top-1 khi mã đúng có trong shortlist, và
tỷ lệ chọn nhầm khi shortlist vắng đáp án. Giữ khung khó và khung tự nhiên
riêng khi báo cáo.

Chia theo query gốc và nhóm bản sao trước khi mở rộng thành các cặp. Khóa
thêm theo SKU nếu đo khả năng tổng quát sang SKU chưa thấy trong train,
và giữ query đánh giá ngoài aliases dùng để xây chỉ mục. Cả hai student
dùng cùng mapping, shortlist và snapshot cho phép so tác dụng của cách
học. Các số liệu về độ lệch nhãn hiện có là mốc chọn ưu tiên cho pilot.
Báo cáo audit theo lần chạy được lưu local trong `.local-reports/` và `nhatky/`;
không dùng số liệu từ đợt cũ làm kết quả của đợt mới.
