# Nghiên cứu chọn một mã VTHH từ nhiều ứng viên

**06/11/2026 · Thiết kế thí nghiệm, chưa chạy pilot.** Câu hỏi chính là liệu
LLM xem cả shortlist có chọn được nhiều mã đúng hơn ở cùng mức rủi ro so với
chấm từng cặp rồi tổng hợp hay không. Chấm từng cặp là phương án đối chứng và
phương án mặc định nếu listwise chưa đạt tiêu chí ở mục 4.

Thí nghiệm đầu dùng đối sánh catalog–catalog theo chính sách **cùng SKU ở
cấp đơn vị bán**, gồm model, biến thể và quy cách đóng gói khi chúng phân
biệt SKU. Quan hệ cùng SKU đối xứng. Vai trò query–target, phạm vi được phép
tìm và thứ hạng retrieval có hướng. Mapping hóa đơn vào mã nội bộ hoặc quy
tắc cho phép dùng mã thay thế cần chính sách và tập đánh giá riêng.

## 1. Bằng chứng và quyết định

Mỗi ứng viên trong shortlist thuộc đúng một trạng thái. Lưu trạng thái cùng
tham chiếu bằng chứng và phiên bản chính sách. [Đề cương nghiên cứu](weakly-supervised-entity-matching-research-proposal.md)

| Trường | Điều kiện |
| --- | --- |
| `valid_ids` | Có bằng chứng xác nhận phù hợp theo chính sách |
| `excluded_ids` | Có bằng chứng loại ứng viên cụ thể |
| `open_ids` | Thiếu bằng chứng để xác nhận hoặc loại |

Ví dụ giả lập, “Keo X200” thiếu dung tích thì cả tuýp 30 ml và 50 ml nằm trong
`open_ids` nếu dung tích phân biệt SKU. Nếu mô tả ghi “X200 50 ml” và bằng chứng
đủ xác nhận mã 50 ml, mã này vào `valid_ids`, còn mã 30 ml vào `excluded_ids`.

- `SELECT(id)` yêu cầu đúng một ứng viên đã xác nhận và tất cả ứng viên còn
  lại đã bị loại. Nếu còn mã mở hoặc nhiều mã hợp lệ, chuyển sang `REVIEW`.
- `NO_MATCH_IN_LIST` yêu cầu shortlist có ứng viên và từng ứng viên đều có
  bằng chứng loại. Shortlist rỗng ghi riêng là `NO_CANDIDATES` ở bước retrieval.
- `REVIEW` lưu lý do thiếu bằng chứng, nhiều mã đã xác nhận hợp lệ, hoặc cả hai
  nếu cùng xảy ra. Nếu nghiệp vụ có quy tắc ưu tiên, lưu mã chốt theo quy tắc
  đó riêng với trạng thái đối sánh.

**Luồng đo lường** dùng hai người gán mù độc lập. Sơn và Long tìm và gán
nhãn khi đề xuất máy, bằng chứng do máy chọn, thứ hạng thử nghiệm và nhãn
của người kia đều bị ẩn. Khóa kết quả và phân xử bất đồng trong cùng chế
độ mù trước khi ghép với dự đoán. **Luồng có hỗ trợ** hiển thị đề xuất để
người duyệt xác nhận hoặc sửa. Lưu nhãn đã tiếp xúc với đề xuất máy ở
luồng riêng và dùng tham chiếu được gán mù độc lập nếu muốn kiểm định chất
lượng luồng hỗ trợ. Workset 10.000 cặp là khung ứng viên. Nhãn có hỗ trợ
và kết quả audit mẫu được ghi riêng khi xét điều kiện phát hành gold.
[Beck và cộng sự, HDSR 2026](https://hdsr.mitpress.mit.edu/pub/nrcn4h7d) · [Schroeder và cộng sự, preprint 2025, mục 5.4](https://arxiv.org/html/2507.15821v1#S5.SS4) · [Workset 10.000 cặp](workset-10k.md)

Đo tỷ lệ trùng hoàn toàn
`valid_ids` theo nhóm, kèm tỷ lệ cả hai trả tập rỗng và mức trùng trên nhóm có
ít nhất một người xác nhận mã. Báo thêm bảng chéo ba trạng thái và Cohen’s κ
ở cấp ứng viên trước adjudication. Chuyển bất đồng qua bước đối chiếu bằng
chứng, giữ hai bản gốc và trạng thái chưa phân xử được. Tách nhận định của
người duyệt khỏi đề xuất máy. [Luồng adjudication hiện có](development-pilot.md#L60) · [Cohen, 1960](https://doi.org/10.1177/001316446002000104)

**Bằng chứng** tham chiếu bản ghi và snapshot đã khóa, trường nguồn,
`start`/`end` theo chỉ số ký tự `[start, end)` và hash trường. Validator
đọc lại trường gốc để xác minh đoạn trích. Giữ đoạn văn giải thích của
LLM ở trường ghi chú riêng nếu cần, hoặc bỏ khỏi dữ liệu. So khớp đoạn
trích xác minh nguồn gốc. Ý nghĩa của đoạn trích và kết luận SKU được
kiểm theo policy hoặc người duyệt.
[Evidence contract](evidence-annotation-contracts.md) · [Turpin và cộng sự, NeurIPS 2023](https://neurips.cc/virtual/2023/poster/71118)

Áp cùng validator cho B và C. Xung đột xác minh được trên thuộc tính có
tính phân biệt theo policy có quyền chặn `SELECT` và chuyển `REVIEW`. Lưu
cả đề xuất gốc và quyết định sau kiểm tra. Lỗi kỹ thuật của extractor hoặc
span sai được ghi riêng và chuyển review. Khi extractor trả thiếu,
ambiguous hoặc không so sánh được, trạng thái của ứng viên vẫn là `open`
nếu thuộc tính đó cần cho quyết định. Chỉ phát `NO_MATCH_IN_LIST` khi mọi
ứng viên đều có bằng chứng loại hợp lệ.
[Công cụ kiểm tra thuộc tính](deterministic-attribute-tools.md)

## 2. Nhóm tự nhiên và ca vắng đáp án có kiểm soát

Dự kiến 60 query development để tìm lỗi, hiệu chỉnh prompt và khảo sát
K = 3, 5, 10. Trước khi chấm B–C, đo độ phủ retrieval trên mẫu query tự nhiên
từ dữ liệu thật. Hai người tìm mã phù hợp trên **toàn catalog trong phạm
vi được phép**, độc lập với shortlist của BM25. Cho phép tra model, quy cách,
tên khác và dữ liệu định danh được duyệt. Ghi mã đã xác minh, phạm vi đã
tìm và trạng thái chưa xác minh. Báo `Hit@K` trên query có ít nhất một mã
hợp lệ đã biết, `Recall@K` trên tập mã hợp lệ đã xác minh đầy đủ, và nếu
tập tham chiếu còn thiếu thì báo recall trên **known positives** riêng.
Báo tử số, mẫu số và số query chưa xác minh. Chọn K trên development theo
độ phủ retrieval, lỗi chọn mã và chi phí.

Lấy shortlist tự nhiên từ
`retrieval_hits.jsonl` theo `query_entity_id` và `rank`. Khi cần thống kê
no-hit, dùng khung query đầy đủ vì file hits chỉ có dòng cho truy vấn có hit.
Khóa snapshot, hướng truy vấn, phạm vi nguồn/tenant và phiên bản retrieval.
Đầu vào baseline: báo cáo `catalog-baseline-artifacts.md` lưu local.

| Tập | Cách tạo và báo cáo |
| --- | --- |
| Tự nhiên | Giữ shortlist gốc. Ghi retrieval miss khi mã hợp lệ đã xác minh ở ngoài shortlist và trong danh sách không còn mã hợp lệ, với bằng chứng đủ để kết luận. Nếu máy trả `NO_MATCH_IN_LIST` trong ca này, nó đúng ở cấp shortlist nhưng pipeline vẫn bỏ lỡ mã đúng ở cấp catalog. Khi downstream cần tìm mã, định tuyến ca này sang tìm rộng hơn hoặc review. Chỉ phát nhãn vắng ở cấp catalog nếu có bằng chứng đủ cho phạm vi đó. Giữ riêng ca chưa xác minh. Báo theo nhóm ca và theo tình trạng SKU đã xuất hiện trong development hay chưa, nếu có identity đủ tin cậy. |
| Có kiểm soát | Bắt đầu từ shortlist có mã hợp lệ và đã giải quyết hết `open_ids`. Bỏ **tất cả** mã hợp lệ, thay bằng ứng viên sai đã xác minh trong cùng phạm vi. Giữ K, dùng cùng retriever và ghép độ khó bằng dải chênh lệch điểm lexical đã khóa trên development, kèm đặc điểm như cùng dòng nhưng khác quy cách. Ghi chênh lệch điểm và số nhóm không ghép được. Loại nhóm không đạt điều kiện khỏi tập đối chứng. |

Chia split theo query gốc trước khi dựng biến thể. Mọi shortlist, hoán vị và
phiên bản đổi mã tạm của query đó cùng split. Khi có định danh đáng tin cậy,
gom cả các query cùng SKU hoặc cùng nguồn gốc biến thể để tránh rò rỉ.
Hai phiên bản của cùng query được phân tích ghép cặp. Báo tỷ lệ chọn nhầm
riêng cho tập tự nhiên và tập có kiểm soát. Các tầng lấy mẫu chủ đích mô tả
khung đã lấy mẫu. Ước lượng cho luồng thực tế cần mẫu tự nhiên có thiết kế
lấy mẫu tương ứng. [WDC Products, Peeters và cộng sự](https://arxiv.org/abs/2301.09521)

## 3. Đối chứng và router

| Nhánh | Cách ra quyết định |
| --- | --- |
| A · BM25 có quyền bỏ qua | Chọn top-1 khi điểm qua ngưỡng, hoặc dùng biên `score_2 - score_1` vì điểm thấp hơn tốt hơn. Chọn trước tín hiệu chính trên development. Với K = 1, dùng ngưỡng điểm riêng đã khóa hoặc trả review. Với K = 0, ghi `NO_CANDIDATES`. Nếu không đạt ngưỡng, chuyển sang review. |
| B · Chấm từng cặp | Mỗi lượt chỉ thấy query và một ứng viên, trả trạng thái và span theo mục 1. Chạy hai quy tắc tổng hợp bên dưới. |
| C · Xem cả nhóm | Một lượt thấy cả shortlist và trả cùng kiểu nhận định cho từng ứng viên. Dùng đúng các quy tắc tổng hợp của B để đo giá trị của ngữ cảnh nhóm. Chạy thứ tự BM25 và một thứ tự xáo có seed. Ẩn điểm và trường rank trong prompt. |
| D · Lọc rồi chọn | Thử riêng sau đối chứng B–C. Dùng nhánh chấm cặp để rút gọn, chuyển ca router gắn cờ sang selector mạnh hơn. Báo tỷ lệ mã đúng bị lọc hết, lỗi của selector trên shortlist rút gọn và tổng chi phí. |

Hai quy tắc tổng hợp B–C được định nghĩa trước. **R1** áp trực tiếp các
điều kiện `SELECT`, `NO_MATCH_IN_LIST` và `REVIEW` ở mục 1. **R2** dùng
cùng điều kiện R1 và thêm ngưỡng cho mức mạnh của bằng chứng có cấu trúc
theo policy. Nếu không đạt ngưỡng, trả `REVIEW` và giữ nguyên trạng thái
từng ứng viên. Mức mạnh lấy từ loại bằng chứng đã xác minh, chẳng hạn mã
hãng kèm đủ thuộc tính phân biệt theo policy, với rubric chung khóa trên
development. Cả hai nhánh dùng cùng model, dữ kiện, extractor, validator
và policy. Báo B–C dưới cùng từng quy tắc. Khóa điểm vận hành của B trên
development trước khi dùng làm đối chứng chính.

Trên tập con định trước, xoay vòng K vị trí với mã tạm giữ nguyên theo ứng
viên. Trong phép thử thứ hai, giữ thứ tự và hoán đổi mã tạm. Đối chiếu kết
quả bằng ID ứng viên gốc. Khả năng mã tạm trung tính giúp giảm thiên lệch là
giả thuyết của pilot. Ghi cả lượt gọi lỗi kỹ thuật và số lượt hợp lệ theo
nhóm, tránh coi nhóm có lượt thiếu là hoàn toàn nhất quán. [Zheng và cộng sự, ICLR 2024, mục 2.4 và Bảng 2](https://arxiv.org/pdf/2309.03882)

Đo tỷ lệ đổi quyết định và **tỷ lệ chọn sai trong các query luôn chọn cùng
một mã qua mọi lượt hợp lệ theo thiết kế**, kèm tử số, mẫu số và số query có
đủ lượt. Router kết hợp dấu hiệu đổi quyết định với xung đột thuộc tính có
bằng chứng. Repo có `compare_quantity_unit` và `validate_consistency` cho
phạm vi thuộc tính được hỗ trợ. Xung đột trên thuộc tính phân biệt SKU có
thể chuyển ca sang review ngay cả khi các lượt đều chọn cùng một mã. Thiếu
fact hoặc đơn vị không so được vẫn là thiếu bằng chứng. So các cấu hình
router trên development và tính chi phí các lượt hoán vị bổ sung.
[Giới hạn công cụ trong repo](deterministic-attribute-tools.md) · [Plaut và cộng sự, TMLR 2025, về tín hiệu xác suất đầu ra](https://openreview.net/pdf?id=E6LOh5vz5x)

## 4. Đánh giá độc lập

- **Độ phủ chọn mã** là số query có `SELECT` chia tổng query trong khung báo
  cáo. **Rủi ro chọn mã** là số lượt chọn sai chia số lượt chọn có tham chiếu
  phân xử được. Tách chọn mã đã loại và chọn mã hợp lệ ở ca chính sách
  yêu cầu người duyệt. Báo thêm độ phủ trên cùng tập phân xử được, số ca
  chưa phân xử và số lượt chọn trên các ca đó. Các nhánh dùng chung khung
  và tập tham chiếu. Nếu mẫu số bằng 0, báo rủi ro là không xác định.
- **Tiêu chí chính** là độ phủ cao hơn tại mức rủi ro mục tiêu định trước.
  Chọn lưới ngưỡng, điểm vận hành và router trên development rồi khóa trước
  khi mở held-out. Vẽ các điểm đánh giá đã định trước. Báo riêng `SELECT`
  sai, `NO_MATCH_IN_LIST` đúng và `REVIEW` trên tập vắng đáp án đã xác minh.
  Báo thời gian duyệt, chi phí trên mỗi lựa chọn được xác nhận và lỗi kỹ thuật.
- **So sánh ghép cặp** theo query gốc. Dùng khoảng tin cậy ghép cặp cho chênh
  lệch độ phủ/rủi ro ở các điểm vận hành đã khóa, lấy lại mẫu theo cụm nếu
  query có chung SKU hoặc biến thể. Nếu kiểm định McNemar, định nghĩa trước
  kết quả nhị phân trên cùng query, chẳng hạn “chọn đúng được một mã”. Ghi
  riêng hai ô bất đồng, chọn sai và bỏ qua. McNemar kiểm định kết quả nhị
  phân đó. [Dietterich, 1998](https://doi.org/10.1162/089976698300017197)
- **Cỡ mẫu** 150–200 query là dự trù. Tính cỡ chính thức theo chênh lệch tối
  thiểu cần phát hiện, tần suất và chiều bất đồng B–C, độ phủ, số ca vắng đáp
  án và phụ thuộc trong cụm. Với 2 lỗi trên 40 lượt chọn, Wilson 95% là
  1,38%–16,50% trong ví dụ nhị thức. Mẫu cố ý làm giàu ca khó và các biến
  thể cùng query không đáp ứng giả định i.i.d. từ phân phối vận hành của
  đảm bảo trong Geifman và El-Yaniv. [NeurIPS 2017, mục 2 và Định lý 3.2](https://proceedings.neurips.cc/paper/2017/hash/4a8423d5e91fda00bb7e46540e2b0cf1-Abstract.html)

**Đo công duyệt.** Giai đoạn này người vẫn duyệt mọi query. Đo thời gian
chủ động từ lúc mở ca đến lúc lưu quyết định, gồm đọc span, tra cứu và sửa
nhãn. Trên tập riêng cho phép đo thời gian, phân ngẫu nhiên và cân bằng theo
người duyệt và loại ca giữa giao diện gán tay và giao diện có đề xuất.
Mỗi người chỉ xem một phiên bản của mỗi query. So thời gian và lỗi với
tham chiếu mù do người khác lập cho ca đó. Nếu chưa bố trí đủ người cho
hai vai trò độc lập, báo thời gian như đo thử và để phần đánh giá lợi ích
có đối chứng sang đợt sau. Báo cả phần thời gian
chờ máy nếu nằm trên luồng làm việc. Chỉ thử tự bỏ qua người duyệt ở bước
riêng, có mẫu kiểm mù lấy từ chính vùng được bỏ qua.

**Điều kiện tiếp tục.** Trước khi xem development, ghi mức cải thiện tối
thiểu cần phát hiện và mức sai có thể chấp nhận. Trước khi mở held-out,
khóa K, prompt, rubric và điểm vận hành. Trên development chỉ chuyển C
sang đánh giá độc lập nếu C có tín hiệu tăng độ phủ ở cùng mức rủi ro và
tỷ lệ chọn bừa trên ca vắng đáp án có kiểm soát không tăng so với B.
Trên held-out, dùng chênh lệch ghép cặp và khoảng tin cậy để kiểm mức tăng
độ phủ tối thiểu và giới hạn tăng tỷ lệ chọn bừa đã đăng ký. Nếu C thua
hoặc dữ liệu chưa đủ để phân biệt, giữ B làm mặc định. Mốc khởi điểm đề
xuất để nhóm chốt là tăng ít nhất 5 điểm phần trăm độ phủ tại mức rủi ro
5%, với mức tăng tỷ lệ chọn bừa chấp nhận được bằng 0 trên ca có kiểm
soát. Khi số ca vắng tự nhiên đủ, áp cùng tiêu chí cho tập đó và báo riêng.
Các mốc này là tiêu chí thiết kế, chưa có dữ liệu VTHH để hiệu chỉnh.

## 5. Dữ liệu đầu ra dự kiến

Lưu một dòng JSONL cho mỗi nhóm query–shortlist. Các lượt máy và lượt
duyệt có thể có nhiều dòng cho một nhóm. Ghép tệp bằng `group_id`. Giữ tệp
tham chiếu mù tách khỏi tệp inference và giao diện có hỗ trợ cho đến khi
khóa nhãn.

| Tệp | Trường chính |
| --- | --- |
| `candidate_groups.jsonl` | `group_id`, `parent_query_id`, split, loại ca, phạm vi, snapshot, policy, K, danh sách `{candidate_id, original_rank, score}` |
| `machine_runs.jsonl` | `group_id`, nhánh và ID lượt chạy, thứ tự thực tế và bảng ánh xạ mã tạm, phiên bản model, hash prompt, phiên bản tool, nhận định từng mã `{candidate_id, state, source, evidence_refs}`, đề xuất gốc, quyết định sau validator |
| `blind_reference.jsonl` | `group_id`, nhận định riêng của từng người và kết quả phân xử, nhận định và bằng chứng từng mã, `review_status`, `machine_visible: false`, mã đã xác minh trong phạm vi và `shortlist_match_status` (`present`, `absent_confirmed`, `unresolved`) |
| `assisted_reviews.jsonl` | `group_id`, lượt máy đã hiển thị, nhận định của người và bằng chứng từng mã, `review_status`, `machine_visible: true`, thời gian duyệt |

Mỗi bộ nhận định hoàn tất có đúng một trạng thái cho mỗi ứng viên của
shortlist. Ba tập ID được suy ra từ các trạng thái để tránh lưu trùng.
Trạng thái duyệt tách `pending`, `completed`, `adjudication_required` và
`not_required`. Pilot duyệt mọi ca nên `not_required` chỉ dành cho giao
thức tương lai có quyền bỏ qua. Quy tắc `SELECT` ở mục 1 áp cho B và C.
Nhánh A là đối chứng xếp hạng và chỉ xuất lựa chọn top-1 hoặc bỏ qua.

## 6. Căn cứ và giả thuyết cần kiểm chứng

- ComEM cho thấy *selecting* nhạy với vị trí đáp án trong thí nghiệm và thử
  giảm ảnh hưởng bằng lọc trước rồi chọn. [Wang và cộng sự, COLING 2025, mục 4.3 và Hình 3](https://aclanthology.org/2025.coling-main.8.pdf)
- Ruan và cộng sự định nghĩa đầu ra là vector nhị phân ở mục 3.1. Phần kết
  luận ghi triển khai Mistral4SelectEM giới hạn một positive dự đoán do
  `argmax`. Đây là mô hình đã fine-tune trên dữ liệu sản phẩm.
  [Advanced Engineering Informatics, 2025, mục 3.1 và kết luận](https://www.sciencedirect.com/science/article/pii/S1474034625004318)
- Tam và cộng sự đo sự suy giảm trên MMLU khi “None of the above” thay đáp
  án đúng. Kết quả gợi ý cần đo riêng khả năng bác bỏ shortlist trong VTHH.
  [Findings of ACL 2025](https://aclanthology.org/2025.findings-acl.1031.pdf)

Ba trạng thái ứng viên, cách ghép shortlist có kiểm soát và tín hiệu
“nhất quán nhưng sai” là lựa chọn thiết kế của pilot. Câu hỏi cần trả lời
bằng dữ liệu VTHH là khi nào chúng giúp giảm lựa chọn sai và giảm công duyệt.
