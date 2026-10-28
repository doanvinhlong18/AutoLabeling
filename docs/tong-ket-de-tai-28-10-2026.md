# Tổng kết đề tài Entity Matching và tiến độ triển khai

Ngày tổng hợp 28/10/2026 Asia/Saigon. Số liệu checkpoint26–27/10.

## Tổng kết đề tài Entity Matching và tiến độ triển khai

Tài liệu đọc hiểu và chuẩn bị trình bày ngày 28 tháng 10 năm 2026

Phần việc dữ liệu của Sơn và Long trong bức tranh toàn đồ án

### Điều cần nắm trước khi trình bày

Đồ án xuất phát từ nhu cầu đối sánh vật tư hàng hóa của doanh nghiệp. Hướng hiện tại là nghiên cứu Entity Matching trong điều kiện ít nhãn: tạo dữ liệu có nhãn đáng tin cậy, tận dụng nhãn yếu và dữ liệu chưa nhãn để học matcher, rồi đánh giá khả năng áp dụng ở nhiều miền. VTHH là miền ứng dụng đầu tiên và là nơi nhóm đang có dữ liệu thật.

Sơn và Long đang xây khối raw data đến golden dataset. Đã kiểm dữ liệu nguồn, chạy lexical pilot thật, chuẩn bị calibration và triển khai prototype LLM gán nhãn rồi Agent review. Chưa chạy model thật, chưa có kết quả human review được nhập trong các checkpoint đã ghi, và chưa phát hành golden dataset. [E03–E08]

### Ba mức trạng thái trong báo cáo

| Đã kiểm chứng | Đã thiết kế hoặc đề xuất | Chưa có kết quả |
| --- | --- | --- |
| Nguồn, lexical pilot, contracts, tooling và demo giả | Nghiên cứu đa miền, bán giám sát, QA và serving | Model thật, gold thật, benchmark và model được train |

### Cách sử dụng tài liệu

Trang 2–4 giải thích vì sao đề tài mở rộng và toàn bộ hệ thống. Trang 5–8 giải thích phần việc dữ liệu. Trang 9–11 mô tả hướng nghiên cứu, training và đánh giá. Trang 12–14 tổng hợp tiến độ, điều kiện và kế hoạch. Trang 15 là lời trình bày gợi ý. Trang 16 giải nghĩa thuật ngữ, trang 17 ghi nguồn. Trang 18–27 đối chiếu đủ 20 slide, kèm ảnh và nội dung cần cập nhật.

Mốc tổng hợp là 28/10/2026. Các số liệu vận hành và kiểm thử gần nhất được dẫn theo checkpoint 26–27/10, không trình bày như một lượt chạy mới ngày 28/10. Bộ slide hiện có mang ngày 26/10 và tập trung vào phần Sơn–Long, không bao phủ toàn bộ nghiên cứu. [E01]

## 1 Quá trình mở rộng đề tài

Đối chiếu slide 01 02 03 04 và 18

### Bài toán xuất phát từ nhu cầu doanh nghiệp

Ở cách diễn đạt ban đầu, hệ thống giúp xử lý các cách gọi vật tư hàng hóa để tìm mặt hàng phù hợp trong danh mục công ty. Ví dụ một mô tả đầu vào có thể viết tắt, thiếu dấu hoặc thay thứ tự từ. Bài toán ứng dụng quan tâm tìm đúng mặt hàng hoặc mã phù hợp theo quy tắc nghiệp vụ. Phần mô tả lịch sử này cần phân biệt với dữ liệu hiện có: clone hiện tại chứa catalog, chưa có hóa đơn thật để chứng minh luồng hóa đơn vào catalog. [E02, E05]

| Giai đoạn | Phạm vi và câu hỏi chính | Bằng chứng cần có |
| --- | --- | --- |
| Ứng dụng doanh nghiệp | Mô tả này tương ứng mặt hàng nào trong danh mục công ty | Catalog, mô tả đầu vào và quy tắc mapping |
| Bài toán hiện tại | Hai bản ghi catalog khác company có cùng sellable SKU không | Candidate pairs, evidence và judgment theo policy |
| Hướng học thuật | Tạo nhãn và học matcher thế nào khi ít nhãn và chuyển sang miền mới | Benchmark nhiều miền, đối chứng, ablation và test độc lập |

### Sự thay đổi cốt lõi

Điểm mở rộng là tách cơ chế đối sánh khỏi một danh mục doanh nghiệp cụ thể. Lõi chung xử lý cặp bản ghi, bằng chứng, nhãn, provenance và đánh giá. Mỗi miền cung cấp schema, mức định danh và policy riêng. Hàng hóa dùng brand/model/quy cách khi đủ bằng chứng; xuất bản có thể cần tác giả, tên bài, năm và quan hệ giữa các phiên bản. Không mang nguyên luật SKU áp cho bài báo. [E02]

Phần tổng quát hiện là mục tiêu thiết kế và thực nghiệm. Có nhiều company trong cùng dữ liệu hàng hóa chưa chứng minh khả năng tổng quát sang miền khác. Cấu hình luật theo miền cũng chưa đủ để gọi hệ thống tự thích nghi miền.

### Tên đề tài dùng khi trao đổi

Gợi ý để nhóm và giảng viên chốt: Nghiên cứu tạo dữ liệu có nhãn có kiểm soát chất lượng cho Entity Matching trong điều kiện ít nhãn. Nếu giữ toàn bộ hướng training, có thể bổ sung học bán giám sát và đánh giá đa miền. Đây là tên đề xuất, chưa là tên chính thức được duyệt.

## 2 Định nghĩa đúng bài toán đối sánh

Đối chiếu slide 02 03 11 17 và 19

Entity Matching hỏi hai bản ghi có cùng thực thể theo một định nghĩa identity đã chốt hay không. Đầu vào là hai bản ghi, thông tin về nguồn và các bằng chứng được phép sử dụng; đầu ra annotation là match, non_match hoặc unknown. Định nghĩa này cần giữ ổn định trong từng experiment. [E02, E06]

### Task hiện tại trên dữ liệu thật

Đối sánh catalog với catalog giữa các company khác nhau, ở mức sellable SKU, tức một biến thể hoặc quy cách bán cụ thể. Cặp identity là không có hướng: đảo hai phía không tạo task mới. Quyền và phạm vi so sánh khác company phải được khai báo; không có nghĩa tất cả tác vụ tenant đều được phép trộn dữ liệu. [E05]

| Khái niệm | Ví dụ giả lập | Hệ quả |
| --- | --- | --- |
| Cùng SKU | Cùng brand/model, màu, ngòi và pack theo policy | Có thể match nếu evidence đủ |
| Cùng loại hàng | Hai bút bi khác model hoặc khác quy cách | Không tự là cùng SKU |
| Thay thế nghiệp vụ | Hai hàng khác nhau được cho phép dùng thay nhau | Cần task mapping riêng |
| Thiếu định danh | Hai bên chỉ ghi bút bi xanh | Giữ unknown khi không phân biệt được |

### Vì sao một danh sách chưa đủ cho mọi tuyên bố

Một list có thể dùng tìm bản ghi trùng trong cùng bảng hoặc tạo các view biến đổi để kiểm độ bền. Nó không tự tạo ra hai nguồn độc lập, nhãn hóa đơn vào catalog, hoặc bằng chứng rằng có duplicates tự nhiên. Dữ liệu tổng hợp có thể hỗ trợ phát triển nhưng không thay thế test tự nhiên.

### Cặp bản ghi không phải chỉ là cặp từ

Tên hàng là một trường đầu vào. Mỗi phía còn gắn ID bản ghi, scope, record hash, nguồn và evidence. Hai tên giống nhau có thể khác SKU; hai tên khác nhau có thể cùng SKU. LLM không thể khôi phục một thuộc tính thực tế chưa được quan sát chỉ bằng suy đoán.

Một query cũng có thể có nhiều candidate đúng. Top 1 là cách xếp hạng, không phải quy tắc rằng mỗi query chỉ được có duy nhất một match.

## 3 Bức tranh toàn bộ đồ án

Slide 07 14 16 và 18 nói chủ yếu về khối dữ liệu

Kiến trúc trong repo chia toàn hệ thống thành ba khối có vòng đời riêng. Việc hoàn thành pipeline dữ liệu là điều kiện đầu vào cho phần học mô hình; chưa đồng nghĩa toàn bộ đồ án đã hoàn thành. [E02]

| Khối | Luồng và đầu ra | Trạng thái hiện tại |
| --- | --- | --- |
| Data and Label Factory | Raw, evidence, candidates, LLM, Agent, human, QA và dataset có version | Đang triển khai; đã có nguồn, pilot và prototype; chưa gold |
| Offline Learning | Gold nhỏ, silver và unlabeled; train matcher; baseline và ablation | Có đề cương; chưa có bằng chứng training mới trong phạm vi này |
| Online Serving | Artifact đã duyệt; Python API embedding và score pairs; kết nối ứng dụng | Kiến trúc đích; chưa nghiệm thu triển khai mới |

### Dòng dữ liệu toàn hệ thống

Raw bất biến → profiling và evidence → candidate generation → tạo nhãn có review → QA và dataset snapshot → training offline → evaluation và promotion gate → model artifact → inference service. Feedback từ ứng dụng trở về hàng đợi review, không tự sửa gold hoặc tự train lại ngoài kiểm soát.

### Vị trí của Sơn và Long

Theo phân công đã xác nhận, hai bạn phụ trách raw đến golden dataset; Long phụ trách lexical. Phần annotation, kiểm nhận, QA và bàn giao được Sơn điều phối cùng Long. Hai bạn sẽ duyệt cuối sau LLM và Agent. Chưa có đủ bằng chứng để gán tên người cho training, serving, adjudicator hoặc auditor; nhóm cần phân công thêm. [E04, E06]

### Tách ba loại model để tránh nhầm

Retrieval encoder tạo vector để tìm candidates. LLM annotator và Agent reviewer tạo hoặc kiểm đề xuất nhãn ở khâu dữ liệu. Pair matcher là model học cách quyết định từng cặp để dùng trong ứng dụng. Ba vai trò này có thể dùng các công nghệ khác nhau, không tự thay thế nhau.

Kiến trúc cũ có Java/gRPC, Elasticsearch và TEI; đề cương hướng tới Python serving. Đây là mô tả thiết kế trong repo, chưa phải xác nhận các service đó đang chạy tại checkout hiện tại. [E02]

## 4 Dữ liệu hiện có và các giới hạn

Đối chiếu slide 05 06 và 20

Nguồn local là catalog MaterialGoods và lookup tables, gồm bốn file được kiểm tra read-only. Tổng dung lượng 1.824.069.325 bytes, khoảng 1,824 GB thập phân. Không có invoice rows hoặc invoice headers thật trong clone này. [E03]

| Chỉ tiêu nguồn | Số lượng | Ý nghĩa |
| --- | --- | --- |
| Raw rows | 2.245.197 | Tổng trước disposition |
| Accepted records | 2.224.014 | Đáp ứng contract nguồn |
| Quarantine | 21.183 | Rows bị cách ly; không tự đưa trở lại |
| Company có accepted records | 7.186 | Đa doanh nghiệp trong miền hàng hóa |
| Raw mutations trong preflight | 0 | Giữ nguyên nguồn |

### Evidence về đơn vị tính

| Trạng thái unit trên accepted records | Số lượng | Cách sử dụng |
| --- | --- | --- |
| Cùng scope và tên không rỗng | 2.058.493 | Evidence quan sát; chưa đủ kết luận pack |
| Không cung cấp UnitID | 158.165 | Giữ missing |
| Tham chiếu unit khác company | 7.356 | Giữ untrusted; không dùng làm chứng cứ tin cậy |

Kiểm tra nguồn PASS xác nhận counts, schema, references và hashes theo contract, không xác nhận hai mặt hàng giống nhau. Hash khóa đúng bytes; nó không chứng minh nội dung nghiệp vụ đúng. Quarantine chiếm khoảng 0,94% raw rows, là phép tính từ các số trên. [E03]

### Giới hạn đối với hướng nghiên cứu

Nguồn lớn chưa đồng nghĩa có nhiều positive hay đủ thuộc tính định danh. Nhiều record chỉ có tên và unit sẽ làm tăng unknown. Khi thiếu nhãn độc lập, chưa thể công bố precision, recall, F1 hoặc tỷ lệ match của toàn bộ catalog. Nếu nhóm muốn đánh giá invoice-to-catalog, cần thêm nguồn hóa đơn và policy có hướng tương ứng.

## 5 Lexical quyết định những cặp nào được xem

Đối chiếu slide 08 và 09

Thành phần sinh cặp là candidate generation. Lexical tìm các bản ghi có mô tả đáng so sánh; sampler chọn cặp trong pool cho pilot hoặc review. LLM chỉ bắt đầu gán nhãn sau khi đã có cặp và evidence. Web review là một giao diện của pipeline, không phải toàn bộ cơ chế. [E04, E06]

### Cách lexical v2 hoạt động

Hai kênh tìm kiếm dùng view giữ dấu và view bỏ dấu, vẫn giữ raw. Mỗi kênh lấy top 50 sau khi loại cùng company, rồi hợp nhất bằng Reciprocal Rank Fusion. Công thức đóng góp là 1/(60 + rank); output tối đa 50 candidates mỗi query và có khử cặp lặp. Điểm export không phải xác suất match. [E04]

| Run | Queries | Cặp chưa nhãn | Phạm vi bằng chứng |
| --- | --- | --- | --- |
| Baseline pilot tại checkout | 100 | 979 | Mốc so sánh kỹ thuật |
| Lexical v2 pilot tại checkout | 100 | 4.801 | Đã kiểm handoff; 4.751 records được join |
| Baseline v0 lịch sử | 8.217 | 80.345 | Báo cáo run ở D:/Work/EntityMatchingLab; chưa kiểm lại artifact tại đây |

979 và 4.801 là số candidates của hai cấu hình pilot, không phải số nhãn hoặc số match. Không thể kết luận v2 tốt hơn chỉ vì tạo nhiều cặp hơn. Con số 80.345 thuộc baseline name-only top 10 lịch sử, không phải full run lexical v2. [E04, E10]

### Contract bàn giao

Mỗi cặp giữ ID và hash của hai record, scope, snapshot nguồn, retrieval method/direction/rank và evidence. Candidate vẫn label=null, status=unlabeled. Nhãn máy, human judgments và gold được lưu riêng; không sửa ngược file candidate đã publish.

### Điểm còn thiếu để đánh giá retrieval

Cần gold phù hợp để biết các mặt hàng đúng có được đưa vào pool hay không. Chỉ đánh giá trong top K không đủ xác nhận đã tìm hết match trên toàn catalog; no-hit cũng chưa chứng minh catalog không có đáp án.

## 6 Luồng LLM Agent và human hiện hành

Cập nhật lời nói khi dùng slide 07 10 14 và 16

Luồng được Sơn làm rõ ngày 27/10 là LLM gán nhãn ban đầu, Agent review và hỗ trợ nhãn khó, Sơn và Long duyệt cuối. Mốc này thay ưu tiên human-only của slide ngày 26/10. Prototype hiện thực hiện Agent review trên mỗi cặp được chọn, còn độ sâu và routing tối ưu vẫn cần chốt bằng pilot. [E06, E07]

| STT | Ai hoặc thành phần | Quyết định và đầu ra |
| --- | --- | --- |
| 1 | Nguồn, lexical và sampler | Khóa cặp, evidence, policy và purpose development |
| 2 | LLM annotator | Đề xuất match/non_match/unknown và lý do ngắn |
| 3 | Validator bằng code | Kiểm schema, evidence refs, scope và trạng thái thực thi |
| 4 | Agent reviewer | Giữ hoặc đề xuất sửa; gọi tools chỉ đọc khi cần |
| 5 | Validator bằng code | Kiểm kết quả Agent, lineage và giới hạn run |
| 6 | Sơn và Long | Mỗi người đưa judgment explicit trên form riêng |
| 7 | Đối chiếu và adjudication | Xử lý bất đồng; giữ unresolved nếu cần |
| 8 | QA và release | Chỉ publish gold khi đạt gate đã chốt |

### Agent hiện có thể làm gì

Controller Python nhận action JSON theo allowlist. Tools hiện chỉ đọc evidence đã khóa của cặp và so sánh unit được phép. Có giới hạn steps, tools, retries, tokens, thời gian và chi phí; chưa có external web search, full attribute extractor hoặc quyền tự publish gold. Agent ở đây là cơ chế dùng model với vòng điều khiển và tools, không mặc định là nhiều agent độc lập. [E07]

### Hai tầng kiểm khác nhau

Validator kiểm hợp lệ kỹ thuật; Agent và con người đánh giá nội dung. JSON đúng schema vẫn có thể mang nhãn sai. Agent đồng ý với LLM cũng chưa đủ bảo đảm đúng, đặc biệt khi cả hai dùng cùng model. Nhãn LLM gốc phải được giữ để so sánh với nhãn sau Agent.

## 7 Nhãn human và golden dataset

Đối chiếu slide 03 10 11 12 và 13

### Ý nghĩa của ba nhãn

Match cần evidence đủ để khẳng định cùng identity theo policy. Non_match cần evidence phân biệt identity. Unknown giữ trường hợp thiếu thông tin hoặc mâu thuẫn chưa giải quyết. Timeout, API error hoặc JSON lỗi là execution failure, không phải một judgment unknown. Không tự biến unknown thành negative để đạt đủ số lượng. [E06, E07]

### Cách Sơn và Long duyệt cuối

Hai người xem evidence và đề xuất LLM/Agent trong packet riêng, sau đó tự chọn nhãn và lý do. Initial review của mỗi người không hiển thị judgment của người kia. Tuy nhiên hai người cùng xem đề xuất máy nên đây là assisted review, có nguy cơ cùng bị ảnh hưởng bởi đề xuất đó. Agreement cao không tự là độ chính xác độc lập.

| Lớp dữ liệu | Nội dung | Có thể dùng để nói gì |
| --- | --- | --- |
| Candidate | Cặp chưa có judgment | Quy mô retrieval |
| Weak hoặc machine labels | Đề xuất từ rule/LLM/Agent | Kết quả máy cần kiểm chứng |
| Human-reviewed assisted labels | Judgments sau khi thấy đề xuất máy | Công sửa nhãn, bất đồng và mức đồng thuận |
| Independent reference | Nhãn theo protocol độc lập với proposal đang chấm | Đánh giá chất lượng LLM/Agent |
| Gold release | Nhãn đủ adjudication, QA và approval theo purpose | Training hoặc evaluation đúng partition đã khóa |

### Định dạng đầu ra dự kiến

Bàn giao cần có cặp và label, evidence/source references, policy và schema versions, human decisions, adjudication, split/purpose, dataset version và manifest hashes. Gold runtime publisher, loader và matcher adapter cuối cùng chưa hoàn tất. JSONL/Parquet là các lựa chọn trong kiến trúc; canonical interface cho matcher vẫn cần nhóm chốt. [E02, E05–E07]

Target đã chọn là 300 nhãn resolved gồm 200 train, 50 dev và 50 held-out. Đây là target v1-small, chưa phải số đã có hoặc phê duyệt đủ mọi class floor và QA criterion. 50 cặp calibration hiện có thuộc development; không tự lấy làm held-out. [E05, E08]

## 8 Nội dung học thuật cần chứng minh

Phần bổ sung cho toàn đồ án ngoài phạm vi deck Sơn và Long

Câu hỏi nghiên cứu là liệu kiểm soát bằng chứng identity, cho phép abstain và dùng review có giúp tạo nhãn tốt hơn ở cùng ngân sách, rồi giúp matcher học tốt hơn khi ít nhãn hay không. Agent chỉ có giá trị nghiên cứu khi đối chứng cho thấy lợi ích; việc ghép nhiều thành phần chưa tự là đóng góp mới. [E02]

| Câu hỏi | Thiết kế kiểm chứng đề xuất | Kết quả cần báo |
| --- | --- | --- |
| RQ1 Chất lượng nhãn | Cùng cặp, guideline và budget; so one-shot với thêm Agent/validator | Sai đúng trước/sau, precision và coverage |
| RQ2 Giá trị cho matcher | Cùng backbone, train budget; so các nguồn nhãn | F1 trên natural test độc lập và công người |
| RQ3 Khả năng tổng quát | Thêm miền khác, khai báo target-label budget và config changes | Chất lượng và chi phí chuyển miền |

### Benchmark và supervision phải gọi đúng

Đề cương chọn Amazon–Google cho sản phẩm, DBLP–ACM cho publications và VTHH tự nhiên khi có gold. WDC Products là mở rộng theo tài nguyên. Đây là danh sách đề xuất, chưa có benchmark run được tái lập trong phạm vi triển khai này. Hai bộ products không đủ thay cho một miền khác. [E02]

Low-label cho phép một ngân sách gold train và validation công khai. Zero-target-label transfer có thể học từ nhãn source domain nhưng không dùng nhãn target train/dev. Strict zero-gold không được xem gold để chọn rule, threshold hay recipe. Vì hướng hiện tại có human calibration, không nên gọi toàn bộ quy trình là zero-label.

### Các hướng tham khảo và vai trò

ZeroER nghiên cứu ER không cần nhãn cặp. Sudowoodo học biểu diễn contrastive từ dữ liệu chưa nhãn. Ditto là đối chứng pair matcher dùng pretrained language model. LEMONADE là hướng tham khảo augmentation và knowledge transfer, chưa được tái lập ở repo hiện tại. [P1–P4]

Đóng góp có thể đề xuất gồm policy kiểm identity và missing evidence, cơ chế giữ unknown, quy trình QA tái lập được và đánh giá quality–coverage–cost. Novelty còn phải được nhóm rà soát với nghiên cứu gần, không nhận là đã chứng minh.

## 9 Học bán giám sát và phục vụ mô hình

Bức tranh sau khi có dataset đủ điều kiện

### Các tập dữ liệu đóng vai trò khác nhau

G_train là gold train; S_train là nhãn yếu hoặc synthetic có provenance và mức tin cậy; U_train là cặp chưa nhãn. G_valid dùng chọn model hoặc threshold trong setting được phép. G_test được evaluator giữ độc lập. Weak labels không tự trở thành gold vì đã qua schema validator. [E02]

### Training dự kiến

Đề cương đề xuất tổng loss gồm phần gold, phần weak có weights và phần unlabeled có teacher/consistency mask. Teacher–student hoặc EMA teacher là hướng thử nghiệm, chưa triển khai. Chỉ sinh views bảo toàn identity; không ép nhãn cho mọi unknown. Nếu chỉ train trên nhãn rule/LLM thì cần gọi đúng weak supervision thay vì khẳng định đã có đầy đủ học bán giám sát.

| Đối chứng training tối thiểu | Điều muốn kiểm |
| --- | --- |
| Gold only | Mốc khi chỉ có nhãn human |
| Gold và silver | Phần lợi ích từ nhãn yếu |
| Gold và unlabeled | Phần lợi ích từ unlabeled loss |
| Gold silver và unlabeled | Giá trị của tổ hợp đầy đủ |

### Serving dự kiến

Python inference service load model artifact đã duyệt, phục vụ embedding và score-pairs theo hai contract riêng. Training chạy offline, tách khỏi request. Có kiểm version, readiness, batch limit, timeout và rollback. Nếu đổi retrieval encoder thì phải kiểm vector space và re-index tương thích; chỉ thay pair matcher không mặc định phải tạo lại vectors. [E02]

### Giới hạn tiến độ của khối này

Chưa có checkpoint matcher học từ gold mới, learning curve, teacher–student experiment, ablation, đa miền hoặc serving mới được nghiệm thu trong phần việc đang báo cáo. Các tên công nghệ như FastAPI, PyTorch, MLflow và PostgreSQL trong kiến trúc là hướng triển khai, không phải bằng chứng chúng đều đã cài và chạy.

## 10 Cách đánh giá để kết luận có căn cứ

Đối chiếu slide 12 13 và 17

| Đối tượng | Chỉ tiêu | Điều kiện trước khi kết luận |
| --- | --- | --- |
| Nguồn và phần mềm | Counts, hashes, tests, error handling | PASS kỹ thuật không thay semantic accuracy |
| Retrieval | Hit@K, Recall@K, MRR@K | Gold phù hợp; công bố mẫu số và multi-positive |
| LLM và Agent | Confusion, P/R/F1, coverage, unknown, failures | Reference độc lập; cùng pool khi so sánh |
| Agent effect | Sửa sai thành đúng và sửa đúng thành sai | Giữ cả initial và post-Agent judgments |
| Human review | Missing, disagreements, edit rate, thời gian | Không gọi assisted agreement là model accuracy |
| Toàn hệ thống | Chi phí, p50/p95 latency và downstream F1 | Ghi hardware, tokens, review time và phạm vi đo |

### Các phép so sánh quan trọng

Dùng cùng sample, evidence, policy và budget để so human-only, LLM rồi human, LLM rồi Agent rồi human nếu nhóm chọn các nhánh này. Với augmentation, cần có nhánh bỏ validator hoặc bỏ abstain, so rule-only/LLM-only và khớp số mẫu. Chỉ giữ các thí nghiệm đủ nguồn lực; đây chưa phải lịch thực nghiệm đã duyệt. [E02, E07]

### Chống leakage

Khóa train/dev/held-out theo record, identity và parent lineage trước augmentation hoặc tuning. Không chia ngẫu nhiên cặp rồi để cùng record ở hai tập. Grouping bảo thủ chỉ giảm rủi ro, chưa chứng minh entity-disjoint. Không dùng held-out để sửa prompts, rules, thresholds hoặc chọn checkpoint.

### Báo cáo đúng mẫu số

Precision của match là số match dự đoán đúng trên số dự đoán match; recall là số positive tìm đúng trên positive reference; F1 tổng hợp hai đại lượng. Cần báo cả abstention/failures để tránh tăng precision bằng cách bỏ nhiều ca khó. Không có mẫu số thì để chưa tính, không thay bằng 0 hoặc 100%.

Evaluator prototype hiện tính metrics không trọng số trên các cặp được chọn. Chưa tính group confidence intervals, sampling weights hoặc population retrieval recall. Thí nghiệm đa seed và CI theo query/identity groups thuộc kế hoạch nghiên cứu sau. [E07]

## 11 Tiến độ đã có bằng chứng

Cập nhật thay cho trạng thái cũ ở slide 15

Checkpoint dữ liệu ngày 26/10 và phần assisted ngày 27/10 là bằng chứng gần nhất của báo cáo. Không thực hiện model call hay training để tạo số liệu cho tài liệu này. [E03–E09]

| Hạng mục | Đã làm và kiểm chứng | Phần chưa hoàn thành |
| --- | --- | --- |
| Môi trường và quản lý | .venv, uv lock, CLI, checklist và nhatky gitignore | Tiếp tục theo dõi các gate nghiệp vụ |
| Nguồn | 2.224.014 accepted, full source preflight PASS | Không có nhãn semantic hoặc invoice source |
| Lexical | 100 queries, 4.801 pairs; handoff/hash verification PASS | Chưa có full v2 pool hoặc quality benchmark |
| Calibration blind | 50 cặp, 80 displayed records, 2 packet; reserve 1.715 records/29 groups | Checkpoint store 0 submissions/0 revisions |
| LLM và Agent | Typed contracts, controller, tools; DeepSeek và Ollama adapters | Live provider smoke NOT_RUN |
| Assisted human | Form riêng, export, exposure hashes và comparator hai file | Chưa có assisted correction store append-only/adjudication |
| Nghiệm thu phần mềm | 725 passed, 1 skipped; 80 tests mới cho assisted | Không chứng minh độ chính xác matching |
| Gold và downstream | Typed contracts và kiến trúc bàn giao | Chưa gold publisher/loader hoàn chỉnh; chưa train/serving |

### Demo assisted đã chạy

20 cặp giả lập, 20 cặp sẵn sàng review, 45 scripted model calls và 5 tool calls. Kịch bản chủ động có 2 ca Agent sửa sai thành đúng và 2 ca sửa đúng thành sai để kiểm evaluator. Đây không phải 45 lần gọi LLM thật, không phải bằng chứng Agent tốt lên và không phải chi phí API thật. Trạng thái nghiệm thu là PASS_SOFTWARE_ONLY, gold NOT_APPROVED. [E09]

Full test checkpoint là 725 passed và 1 skip trong 98 giây; skip thuộc test symlink Windows cần quyền OS. Đây là kết quả đã ghi ngày 27/10, không chạy lại toàn bộ suite trong lượt viết báo cáo. Nhánh hiện tại data-handoff; các task assisted lớn đã commit riêng. [E07, E09]

## 12 Những điều cần nhóm và giảng viên chốt

Dùng để thảo luận sau slide 17

### Phạm vi và chuẩn thành công của đề tài

Nhóm muốn nghiệm thu ở mức xây label factory đáng tin cậy, hay phải có thêm bán giám sát và serving? Phần đa miền là yêu cầu bắt buộc hay hướng mở rộng? Với thời gian và tài nguyên thực tế, thí nghiệm tối thiểu nào đủ để chứng minh đóng góp? Cần thống nhất tên chính thức, task identity và tiêu chí đánh giá với giảng viên. [E02]

### Dữ liệu được phép gửi lên model

Người có thẩm quyền có cho phép gửi tên hàng và unit đã xác nhận tin cậy lên DeepSeek không, với scope và retention nào? Payload không gửi company IDs dưới dạng metadata vẫn có thể chứa thông tin nghiệp vụ trong tên. API key không tự cấp quyền sử dụng dữ liệu. Nếu không được gửi, cần dùng local hoặc dữ liệu giả/public. [E06, E11]

### Pilot LLM và Agent

Dùng model nào cho từng vai trò, có cùng model không? Mỗi run xử lý bao nhiêu cặp, tổng budget bao nhiêu, Agent review sâu mọi cặp hay chỉ ca khó, và xử lý retry/failure ra sao? Cần approval assisted mới, không đổi nghĩa approval calibration blind trước đó. Đề xuất thực dụng là smoke vài cặp giả rồi pilot development nhỏ. [E07]

### Human QA và nhãn chuẩn để đánh giá

Sơn và Long là hai người duyệt cuối. Ai xử lý khi hai bạn bất đồng, ai audit và ai được phép duyệt release? Nếu muốn đo độ chính xác LLM/Agent, ai tạo reference độc lập và làm thế nào tránh nhìn proposal trước? Nếu không có reference độc lập, cần thống nhất chỉ báo chỉ tiêu vận hành và assisted alignment.

### Target gold và format cho matcher

300 resolved labels với 200/50/50 đã chọn làm target nhỏ. Nhóm còn cần chốt class floors, sampling frame, grouping/split, lượng unknown chấp nhận và QA thresholds. Matcher sẽ đọc schema nào, cần cặp hay query-group, có hỗ trợ multi-positive không? Các tên D4 hoặc F1/F5/F10 chưa có định nghĩa dùng chung được xác minh; không tự gắn nhãn cho các bộ dữ liệu hoặc experiment. [E05]

### Những việc có thể bị chặn

Không có quyền dữ liệu thì chưa chạy API trên data thật. Thiếu evidence identity có thể không đạt đủ 300 resolved dù tăng calls. Không có reference thì chưa kết luận model accuracy. Không có test hoặc benchmark miền khác thì chưa kết luận đa miền. Không có adjudication/QA và consumer contract thì chưa bàn giao gold như release chính thức.

## 13 Thứ tự tiếp theo và mức nghiệm thu

Thay lộ trình cũ trên slide 14 bằng các gate hiện tại

| Mốc | Công việc kế tiếp | Điều kiện đạt |
| --- | --- | --- |
| M1 Kiểm kết nối thật | Chọn config, đặt key local; smoke khoảng 5 cặp giả | Có response hợp lệ; đo usage, lỗi và chi phí |
| M2 Pilot development | Chốt payload/protocol/budget; prepare source-backed inputs; chạy mẫu nhỏ | Trace đủ; LLM và Agent outputs tách riêng |
| M3 Human và reference | Sơn/Long duyệt; chốt adjudicator và reference theo mục tiêu | Judgments có evidence; bất đồng được quản lý |
| M4 Gold v1-small | Hoàn thiện revisions, adjudication, semantic QA và publish/reload | Đạt tiêu chí đã duyệt; không ép đủ số bằng nhãn yếu |
| M5 Nghiên cứu downstream | Chạy baseline, ablation, low-label và miền khác | Test độc lập; cùng ngân sách; công bố giới hạn |
| M6 Tích hợp ứng dụng | Python serving và consumer adapter theo scope nhóm chốt | Contract, parity, latency và rollback được kiểm |

### API hay local ở thời điểm hiện tại

Adapter cho cả DeepSeek và Ollama đã có, chưa live smoke. Khảo sát máy ngày 27/10 ghi RTX 3050 Ti Laptop 4 GiB VRAM và khoảng 15,78 GiB RAM. API là lựa chọn đề xuất cho pilot nhỏ nếu quyền dữ liệu cho phép; local cần đo fit, tốc độ và chất lượng riêng. Không có bằng chứng local không chạy được hoặc API chắc chắn chính xác hơn. [E11]

Ước tính ngày 27/10 cho 300 cặp là khoảng 0,31–0,61 USD theo giả định 4.300 input và 620 output tokens mỗi cặp cùng đơn giá Flash lúc khảo sát. Đây là dự toán lịch sử, không bill hoặc ngân sách đã duyệt; giá/model cần kiểm lại trước khi chạy. 300 cặp được xem không bảo đảm 300 nhãn resolved. [E11]

### Phân biệt ba lần nghiệm thu

Nghiệm thu phần mềm kiểm cơ chế chạy đúng hợp đồng, đã có prototype và demo giả. Nghiệm thu dữ liệu cần review/QA và gold release thật, chưa đạt. Nghiệm thu nghiên cứu cần baseline, test độc lập và bằng chứng cho giả thuyết, chưa có kết quả. Trình bày theo ba mức này giúp nhóm hiểu đúng tiến độ mà vẫn thấy rõ phần việc đã hoàn thành.

## 14 Lời trình bày gợi ý

Khoảng 6 đến 8 phút phần Sơn và Long cùng đoạn mở rộng toàn đề tài

### Mở bài cùng slide 01 và 02

“Ban đầu chúng em xuất phát từ việc đối sánh vật tư hàng hóa cho doanh nghiệp, tức các cách viết khác nhau có thể chỉ cùng một mặt hàng. Khi mở rộng đề tài, chúng em đặt bài toán dưới dạng Entity Matching trong điều kiện ít nhãn. Hàng hóa là miền đầu tiên; mục tiêu tổng quát phải được kiểm bằng benchmark và miền khác.”

### Vị trí phần dữ liệu cùng slide 03 và 04

“Toàn đồ án có ba khối: làm nhãn, học mô hình và phục vụ mô hình. Sơn và Long phụ trách raw đến golden dataset. Long làm lexical để tìm cặp đáng xem. Sau đó LLM đề xuất nhãn, Agent kiểm và hỗ trợ ca khó, rồi hai chúng em duyệt cuối. Bộ dữ liệu có kiểm soát chất lượng này sẽ là đầu vào cho phần matcher.”

### Dẫn chứng dữ liệu cùng slide 05 06 và 08

“Nguồn đã kiểm có hơn 2,22 triệu accepted records từ 7.186 công ty. Đây là catalog, chưa có hóa đơn thật. Pilot lexical v2 đã chạy 100 queries và tạo 4.801 cặp chưa nhãn. Số cặp này chỉ thể hiện khả năng tìm ứng viên, chưa nói được độ chính xác. Một số unit thiếu hoặc khác scope phải giữ trạng thái không tin cậy.”

### Giải thích luồng mới cùng slide 07 10 11 và 16

“Slide được tạo trước khi đổi flow. Cập nhật hiện tại là máy gán nhãn và review trước, Sơn và Long duyệt sau. Mỗi người vẫn tự đưa judgment trên form riêng. Match cần đủ bằng chứng, non_match cần bằng chứng khác identity, còn thiếu thông tin thì unknown. Agent không được tự quyết định một nhãn là gold.”

### Tiến độ cùng slide 14 và 15

“Đã có source verification, lexical pilot, calibration 50 cặp và prototype assisted review. Kiểm thử gần nhất là 725 pass, 1 skip. Demo 20 cặp giả kiểm controller và form, chưa gọi model thật. Chưa có gold release, chưa train matcher và chưa có kết quả đa miền.”

### Kết thúc cùng slide 17 và 18

“Bước tiếp theo là chốt provider, quyền gửi dữ liệu, budget và protocol pilot; chốt người phân xử, QA và format matcher. Nếu cần đánh giá LLM/Agent, chúng em cần reference độc lập. Sau khi gold đủ điều kiện, nhóm mới có cơ sở chạy baseline và ablation để chứng minh giá trị học thuật. Em muốn xin ý kiến về phạm vi nghiệm thu và mức đa miền bắt buộc.”

## 15 Thuật ngữ để đọc và giải thích lại

Tra cứu khi gặp các từ dùng chung trong repo và slide

| Thuật ngữ | Nghĩa trong đề tài | Điểm cần nhớ |
| --- | --- | --- |
| Record và entity | Record là dòng mô tả; entity là thực thể mà dòng đó đề cập | ID record chưa phải ID hàng hóa chuẩn |
| SKU và identity policy | Mức mặt hàng cụ thể và quy tắc xác định cùng identity | Cùng loại hoặc thay thế được chưa đủ cùng SKU |
| Candidate và retrieval | Cặp ứng viên và bước tìm các cặp đáng so sánh | Tìm thấy chưa có nghĩa là match |
| Evidence và scope | Bằng chứng quan sát và phạm vi nguồn/company được phép | Không dùng unit khác scope làm bằng chứng tin cậy |
| Provenance và lineage | Nguồn gốc cùng đường đi của bản ghi, nhãn và dữ liệu phát sinh | Giúp truy ngược một nhãn về nguồn và các bước xử lý |
| Weak label và silver | Nhãn do máy/rule đề xuất, có thể có nhiễu | Cần audit; không tự gọi là gold |
| Gold và reference | Nhãn chuẩn theo protocol; reference là chuẩn dùng chấm một phép đánh giá | Độc lập hay assisted phụ thuộc cách tạo, không chỉ tên file |
| Abstain và unknown | Chưa đưa quyết định nhị phân vì bằng chứng chưa đủ | Phải giữ riêng với lỗi kỹ thuật và non_match |
| Adjudication và QA | Phân xử bất đồng và kiểm soát chất lượng trước release | Cần người có trách nhiệm và tiêu chí được chốt |
| Baseline và ablation | Phương án gốc để so sánh và thí nghiệm bỏ từng thành phần | Giúp biết cải thiện đến từ đâu |
| Benchmark và domain | Bài kiểm chuẩn và miền dữ liệu như hàng hóa hoặc publications | Nhiều công ty cùng miền chưa là nhiều miền |
| Coverage và leakage | Tỷ lệ mẫu có quyết định; rò thông tin giữa các tập | Báo coverage cùng quality; khóa test khỏi tuning |
| Manifest và snapshot | Bảng kê versions/hashes và bộ dữ liệu cố định tại một mốc | Khóa đúng bytes và cấu hình, không chứng minh nhãn đúng |
| Teacher và student | Model tạo tín hiệu hướng dẫn và model được học từ tín hiệu đó | Là hướng thí nghiệm; chưa có model đã train ở mốc này |

Development dùng để thử và chọn cấu hình. Held-out là tập giữ lại để chấm cuối, không dùng chỉnh phương pháp. Annotation là việc đưa judgment cho cặp; inference là lúc model đã học đưa kết quả trong ứng dụng.

## Danh mục nguồn

- [E01] Bộ 20 slide ngày 26/10: `artifacts/son-long-slides/build-deck.mjs`. Tên, nội dung, notes và nguồn của 20 slide; ảnh trong previews/01.png đến 20.png.
- [E02] Đề cương và kiến trúc toàn đồ án: `docs/weakly-supervised-entity-matching-research-proposal.md`. Mục 1–2, 7–8 và 12; xem thêm docs/entity-matching-end-to-end-architecture-plan.md.
- [E03] Preflight và profile nguồn: `nhatky/data-preflight-2026-10-26.json`. Đọc cùng data-schema-profile-2026-10-26.json và docs/bao-cao-tien-do-26-10-2026.md mục 4.
- [E04] Lexical pilot và kiểm bàn giao: `nhatky/b0-pilot-publication-verification.json`. Đọc cùng docs/lexical-v2-implementation-plan.md và báo cáo 26/10 mục lexical.
- [E05] Task và target v1-small: `docs/gold-v1-experiment-contract.md`. Bản nháp; xem thêm docs/gold-v1-small-protocol.draft.md; không phải full experiment approval.
- [E06] Luồng hiện hành: `docs/llm-agent-human-review-workflow.md`. Luồng, quyền, failure semantics và phân biệt assisted với independent reference.
- [E07] Cơ chế assisted và giới hạn: `docs/llm-agent-acceptance.md`. Contracts, CLI, preparation, evaluation, known limits và checkpoint tests.
- [E08] Calibration development: `nhatky/calibration-final-acceptance-2026-10-26.json`. 50 pairs, 80 displayed records, reservations và store checkpoint; không phải nhãn hoàn tất.
- [E09] Nghiệm thu assisted giả lập: `artifacts/assisted-acceptance-2026-10-27/final-acceptance.json`. 20 pairs, 45 scripted calls, 5 tools, 725 pass / 1 skip; live NOT_RUN.
- [E10] Baseline v0 lịch sử: `docs/catalog-baseline-results.md`. 8.217 queries và 80.345 pairs; run lịch sử ngoài checkout, không phải lexical v2.
- [E11] API và local: `docs/model-provider-decision.md`. Khảo sát phần cứng và ước tính ngày 27/10; kiểm giá trước run thực tế.
- [P1] ZeroER: `https://arxiv.org/abs/1908.06049`. Nguồn tác giả về ER không cần labeled examples; đọc lại abstract 28/10.
- [P2] Sudowoodo: `https://arxiv.org/abs/2207.04122`. Nguồn tác giả về contrastive self-supervised representation learning.
- [P3] Ditto: `https://arxiv.org/abs/2004.00584`. Nguồn tác giả về fine-tune pretrained LM cho pair classification.
- [P4] LEMONADE repository: `https://github.com/lemonade3576/lemonade_kbs25`. Nguồn code tác giả; tham khảo augmentation/transfer; chưa tái lập thí nghiệm.

## Hướng dẫn theo 20 slide

### Slide 01 Pipeline tạo Golden Dataset

Nội dung trên slide: Giới thiệu phần việc raw đến gold của Sơn và Long.

Cách giải thích: Đây là khối dữ liệu của đồ án Entity Matching. Bổ sung rằng toàn đề tài còn training và serving; deck hiện có không trình bày đầy đủ các khối này.

Cập nhật cần nói: Đã có nguồn, lexical pilot và prototype assisted. Chưa có gold release. Đọc trang 2–4 và 12. [E01, E06, E09]

### Slide 02 Bài toán đối sánh hàng hóa

Nội dung trên slide: Ví dụ hai cách mô tả bút để hỏi có cùng SKU không.

Cách giải thích: Giải thích identity theo policy. Trùng một số từ hoặc model chưa đủ nếu thiếu thuộc tính phân biệt. Đây là ví dụ giả, không phải raw nghiệp vụ.

Cập nhật cần nói: Nguồn thật đang là catalog-to-catalog khác company. Chưa chứng minh invoice-to-catalog. Đọc trang 3. [E01, E05]

### Slide 03 Đầu ra nhóm cần

Nội dung trên slide: Cặp hàng hóa có nhãn được duyệt cùng evidence.

Cách giải thích: Phân biệt candidate chưa nhãn, đề xuất máy, human judgment và gold đã QA. Match/non_match/unknown phải giữ rõ, không biến unknown thành negative.

Cập nhật cần nói: Target 300 resolved là kế hoạch v1-small, số đã phát hành hiện chưa có. Đọc trang 8. [E05, E06]

### Slide 04 Phần việc của Sơn và Long

Nội dung trên slide: Long phụ trách lexical, Sơn tập trung annotation và gold release.

Cách giải thích: Hai bạn cùng phụ trách pipeline và sẽ duyệt cuối sau máy. Đây là phạm vi nhóm dữ liệu; không tự gán training hoặc serving cho hai bạn.

Cập nhật cần nói: Lexical không còn chỉ ở mức báo đã xong code: đã có pilot thực chạy và kiểm handoff. Đọc trang 4, 6 và 12. [E04, E06]

### Slide 05 Dữ liệu nguồn đã sẵn sàng

Nội dung trên slide: 2.224.014 accepted records, 7.186 company, khoảng 1,824 GB.

Cách giải thích: Nêu rõ nguồn là catalog và lookup; accepted là hợp contract nguồn, chưa phải nhãn đúng. Full preflight read-only và raw mutations bằng 0.

Cập nhật cần nói: Số trên slide vẫn khớp checkpoint nguồn; không dùng để suy accuracy. Đọc trang 5. [E03]

### Slide 06 Chất lượng evidence cần kiểm soát

Nội dung trên slide: Unit cùng scope, thiếu hoặc khác scope.

Cách giải thích: 2.058.493 có unit cùng scope, 158.165 thiếu UnitID, 7.356 khác company. Unit cùng scope vẫn chưa xác nhận pack semantics.

Cập nhật cần nói: Giữ missing/untrusted và không suy đoán để làm đầy bằng chứng. Đọc trang 5. [E03]

### Slide 07 Quy trình tạo gold v1

Nội dung trên slide: Slide cũ mô tả nguồn, candidates, human review và gold.

Cách giải thích: Cập nhật thứ tự hiện hành: raw/evidence, lexical, sample, LLM, validator, Agent, validator, Sơn/Long, adjudication và QA.

Cập nhật cần nói: Không nói gold v1 đang human-only hoặc LLM bắt buộc chờ sau gold. Prototype có nhưng chưa live. Đọc trang 7–8. [E06, E07]

### Slide 08 Lexical tìm các cặp đáng xem

Nội dung trên slide: Hai kênh giữ dấu và bỏ dấu, kết hợp RRF.

Cách giải thích: Lexical sinh pool, sampler chọn mẫu. Top 50/kênh và tối đa 50/query là candidate retrieval; score không là xác suất match.

Cập nhật cần nói: Pilot v2: 100 queries, 4.801 pairs chưa nhãn; chưa có Recall@K thực. Đọc trang 6. [E04]

### Slide 09 Bàn giao một cặp kèm evidence

Nội dung trên slide: Records, scope, hashes, evidence và retrieval provenance.

Cách giải thích: Cần kiểm record tồn tại và evidence đúng nguồn trước khi gán nhãn. Lưu proposal và judgment riêng để raw/candidate bất biến.

Cập nhật cần nói: Source-backed preparation đã có code và test giả; chưa prepare business assisted run thật. Đọc trang 6–7. [E04, E07]

### Slide 10 Human review độc lập

Nội dung trên slide: Slide cũ là blind initial judgments của hai người.

Cách giải thích: Flow hiện tại là assisted: mỗi người thấy LLM/Agent và tự chọn judgment; vẫn không thấy judgment người kia trước khi nộp. Không coi đây là blind reference.

Cập nhật cần nói: Hai người đồng ý chưa chứng minh model accuracy; reference độc lập là quyết định còn mở. Đọc trang 8, 12–13. [E06–E08]

### Slide 11 Ba kết quả annotation

Nội dung trên slide: Match, non_match và unknown.

Cách giải thích: Match cần đủ evidence identity; non_match cần evidence phân biệt; unknown khi thiếu thông tin. API lỗi là failure kỹ thuật, không tạo unknown giả.

Cập nhật cần nói: Giữ unknown riêng khỏi target 300 resolved. Không bù số lượng bằng suy luận thiếu evidence. Đọc trang 3,8. [E05–E07]

### Slide 12 Tách dữ liệu trước tối ưu

Nội dung trên slide: Train, development và held-out có mục đích riêng.

Cách giải thích: Khóa record/identity/lineage trước augmentation hoặc tuning. Không để cùng record rò từ train sang test; không dùng test chỉnh prompt/model.

Cập nhật cần nói: Target 200 train / 50 dev / 50 held-out đã chọn; detailed split và QA chưa chốt hết. Calibration 50 cặp là dev. Đọc trang 8, 11–12. [E05, E08]

### Slide 13 Gold release có thể truy vết

Nội dung trên slide: Dataset version, run ID và manifest hash.

Cách giải thích: Trace từ nhãn về nguồn, policy, model/Agent và human/adjudication. Manifest khóa bytes và versions; QA semantic là gate riêng.

Cập nhật cần nói: Assisted run có publisher/loader kỹ thuật, nhưng chưa là gold publisher/loader nghiệp vụ hoàn chỉnh. Đọc trang 8, 12. [E06, E07]

### Slide 14 Lộ trình triển khai

Nội dung trên slide: Slide cũ ưu tiên human-only rồi mở rộng LLM.

Cách giải thích: Thay bằng các mốc: smoke giả, pilot development thật, human/reference, gold nhỏ, downstream research và serving theo scope.

Cập nhật cần nói: LLM/Agent đã vào flow chính theo yêu cầu mới; chưa có lịch cam kết cho các gate phụ thuộc nhóm. Đọc trang 14. [E06, E07]

### Slide 15 Tiến độ tại ngày 26 tháng 10

Nội dung trên slide: Slide được tạo trước các bước triển khai cuối ngày.

Cách giải thích: Báo lại số mới: lexical pilot 100 queries / 4.801 cặp; calibration 50 cặp; assisted prototype; checkpoint 725 pass, 1 skip. Phân biệt data thật với demo giả.

Cập nhật cần nói: Không đọc nguyên trạng chờ run hoặc chưa runtime. Gold, model thật và downstream vẫn chưa có. Đọc trang 12. [E04, E08, E09]

### Slide 16 LLM hỗ trợ mở rộng

Nội dung trên slide: Slide cũ coi LLM là giai đoạn sau gold và Agent chỉ ca khó.

Cách giải thích: Flow mới dùng LLM gán nhãn trước, Agent review rồi human duyệt cuối. Controller hiện review từng cặp; độ sâu/routing cần pilot.

Cập nhật cần nói: Đã có DeepSeek/Ollama adapter và tools chỉ đọc; chưa model thật. Chưa chứng minh Agent hơn one-shot. Đọc trang 7, 13–14. [E06, E07]

### Slide 17 Những quyết định cần nhóm chốt

Nội dung trên slide: Identity, ngân sách nhãn, reviewer và matcher contract.

Cách giải thích: Task catalog identity và target 300 đã chọn; Sơn/Long duyệt cuối. Còn payload/provider/budget, QA/adjudication, independent reference và consumer schema.

Cập nhật cần nói: Đặt câu hỏi có ngữ cảnh theo trang 13; đừng dùng D4/F1/F5/F10 như ký hiệu mọi người đã biết. [E05–E07]

### Slide 18 Golden dataset có thể kiểm chứng

Nội dung trên slide: Dataset, manifest, QA report và loader cho matcher.

Cách giải thích: Mục tiêu là nguồn dữ liệu tái lập được, có review lineage và đúng task. Đây là đầu vào cho học mô hình và thực nghiệm học thuật.

Cập nhật cần nói: Chưa công bố gold hoàn thành hoặc đã đủ dữ liệu cho mọi thí nghiệm. Đọc trang 4, 8, 14. [E02, E05–E07]

### Slide 19 Phụ lục ví dụ judgment

Nội dung trên slide: Ba cặp giả minh họa match, non_match và unknown.

Cách giải thích: Dùng để dạy policy: cùng các thuộc tính định danh, xung đột thuộc tính quyết định, hoặc thiếu thông tin. Không lấy tên gần nhau làm nhãn.

Cập nhật cần nói: Đây là ví dụ giả theo policy giả định, không là business gold hoặc số liệu accuracy. Đọc trang 3,8. [E01]

### Slide 20 Phụ lục số liệu và nguồn

Nội dung trên slide: Raw bằng accepted cộng quarantine.

Cách giải thích: 2.245.197 = 2.224.014 + 21.183. 7.186 là companies có accepted, không phải số company được đánh giá matching.

Cập nhật cần nói: Gắn checkpoint 26/10; số test/demo mới nằm trang 12, không gán ngược cho chart nguồn. Đọc trang 5, 12, 17. [E03, E09]
