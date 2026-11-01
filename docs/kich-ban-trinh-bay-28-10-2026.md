# Kịch bản trình bày tối ngày 28 tháng 10 năm 2026

## Kịch bản trình bày tối nay

Bản ngắn cho Sơn ngày 28 tháng 10 năm 2026

Thời lượng gợi ý khoảng 6–8 phút khi nói rõ cách đếm số liệu; đây là phân bổ để tập nói, chưa bấm giờ thực tế. Đi theo mạch: bài toán → phần việc → cách làm → tiến độ → xin ý kiến. Đọc các đoạn trong ngoặc kép; dòng in nghiêng là lời nhắc. Trang 4 ghi cách kiểm lại từng con số.

### Thứ tự mở slide

| Đoạn nói | Slide chính | Thời gian |
| --- | --- | --- |
| Mở đầu và hướng đề tài | 01 → 02 | Khoảng 1 phút |
| Phần việc Sơn và Long | 04 | Khoảng 30 giây |
| Dữ liệu và cách sinh cặp | 05 → 08 | Khoảng 1–2 phút |
| Luồng LLM Agent và human | 07, đối chiếu 10 và 16 | Khoảng 1–1,5 phút |
| Tiến độ và phần còn thiếu | 15 | Khoảng 1 phút |
| Xin ý kiến và kết thúc | 17 → 18 | Khoảng 1–2 phút |

Không cần trình bày tuần tự cả 20 slide. Các slide còn lại để trả lời câu hỏi. Slide 07, 10, 14, 15 và 16 mang nội dung lịch sử; nói cập nhật theo lời thoại dưới đây.

### 1 Mở đầu bằng bài toán và lý do mở rộng

Mở slide 01 rồi chuyển slide 02. Chưa cần nói về code hoặc API.

“Em xin trình bày ngắn về hướng đề tài và phần dữ liệu mà em cùng Long đang làm. Ban đầu, bài toán xuất phát từ nhu cầu đối sánh vật tư hàng hóa cho doanh nghiệp: hai cách viết khác nhau có thể đang chỉ cùng một mặt hàng.”

“Hướng hiện tại mở rộng thành Entity Matching trong điều kiện ít nhãn, tức xác định hai bản ghi có cùng thực thể hay không khi chưa có nhiều dữ liệu đã gán nhãn. Hàng hóa là miền đầu tiên. Khả năng áp dụng sang miền khác là mục tiêu cần kiểm chứng bằng thực nghiệm, chưa phải kết quả đã đạt.”

Từ bài toán đó, em xin xác định phần Sơn và Long đang phụ trách.

### 2 Đặt phần việc của hai người vào toàn đồ án

Chuyển slide 04. Tham khảo bản đầy đủ trang 2–4.

“Toàn đồ án có ba khối: tạo dữ liệu có nhãn, học mô hình đối sánh và đưa mô hình vào ứng dụng. Em và Long phụ trách khối đầu, từ dữ liệu thô đến golden dataset. Long phụ trách lexical để tìm cặp ứng viên. Đầu ra hai chúng em cần bàn giao là các cặp đã được duyệt, có bằng chứng và nguồn gốc, để phần matcher sử dụng.”

Vậy dữ liệu hiện có là gì, và hệ thống chọn hai bản ghi nào để gán nhãn?

## Cách hệ thống hoạt động và tiến độ

Tiếp tục từ slide 05 đến phần cập nhật ở slide 15

### 3 Nói số liệu rồi giải thích ai sinh cặp

Slide 05 → 08. Nói số kèm cách đếm và ý nghĩa. Bản đầy đủ trang 5–6; nguồn kiểm lại ở trang 4 bản này.

“Nguồn là catalog, chưa phải hóa đơn. Chúng em đã chạy bộ kiểm tra đọc toàn bộ bảng hàng hóa trong SQLite, đối chiếu từng dòng với file accepted hoặc quarantine, kiểm ID, company, tên, tham chiếu và schema. Bộ đếm đối chiếu đủ 2.245.197 dòng nguồn, gồm 2.224.014 dòng accepted và 21.183 dòng cách ly.”

“Con số 7.186 là số company khác nhau xuất hiện trong các dòng accepted, không phải số công ty đã được đánh giá matching. Accepted chỉ có nghĩa hợp contract nguồn; chưa xác nhận nội dung hàng hóa hoặc nhãn match đúng.”

“Pilot lexical dùng quy mô đặt trước là 100 bản ghi làm query: chia công ty theo năm nhóm quy mô và lấy 20 query mỗi nhóm bằng cách chọn tái lập được. Mỗi query tìm candidates khác công ty qua hai kênh giữ dấu và bỏ dấu, rồi hợp nhất thứ hạng.”

“Sau khi chạy, hệ thống đếm cặp theo hai ID và loại cặp trùng; bộ kiểm bàn giao đọc lại, đối chiếu cặp với records và evidence. Kết quả là 4.801 cặp duy nhất, chưa có nhãn. Đây là số đầu ra của pilot, chưa phải số match đúng hay tỷ lệ chính xác.”

Sau khi có cặp ứng viên, luồng gán nhãn hiện tại sẽ diễn ra như sau.

### 4 Giải thích rõ LLM Agent và hai người duyệt

Dùng slide 07 để chỉ luồng. Nói rõ slide được tạo trước khi đổi hướng; slide 10 và 16 dùng để giải thích vai trò. Bản đầy đủ trang 7–8.

“Em xin cập nhật so với nội dung cũ trên slide: LLM sẽ đề xuất nhãn trước. Agent xem lại đề xuất đó, có thể giữ, đề xuất sửa hoặc dùng công cụ chỉ đọc để kiểm tra bằng chứng ở ca khó. Code kiểm tra dữ liệu và kết quả có hợp lệ hay không. Cuối cùng, em và Long xem kết quả trên hai form riêng và tự đưa quyết định.”

“Có ba nhãn: match khi đủ bằng chứng cùng mặt hàng theo quy tắc; non_match khi có bằng chứng khác mặt hàng; unknown khi chưa đủ thông tin. Agent không tự biến nhãn máy thành gold. Nếu em và Long bất đồng thì cần bước phân xử, sau đó kiểm chất lượng và mới phát hành dataset.”

“Hai người vẫn review riêng với nhau, nhưng cùng thấy đề xuất máy nên kết quả này là review có hỗ trợ. Nếu muốn đo độ chính xác của LLM hoặc Agent, chúng em cần thêm nhãn chuẩn được tạo độc lập với đề xuất đang đánh giá.”

Với luồng đó, hiện tại chúng em đã làm được những phần nào?

### 5 Báo tiến độ bằng ba mức rõ ràng

Mở slide 15 nhưng dùng số cập nhật, không đọc nguyên bảng cũ. Bản đầy đủ trang 12; checkpoint ngày 26–27/10.

“Đã chuẩn bị bộ calibration 50 cặp. Đây là số đặt trước trong protocol để thử guideline và quy trình: chia pool theo thứ hạng retrieval và số phía có unit tin cậy, rồi lấy mẫu tái lập được. Bộ kiểm xác nhận đủ 50 cặp trong packet; chưa có nghĩa đã duyệt xong 50 nhãn.”

“Phần mềm đã chạy pytest trên dữ liệu giả, kiểm các tình huống như hash sai, JSON lỗi, gọi tool ngoài quyền và hết budget. Kết quả gần nhất là 725 test pass, 1 test bỏ qua vì quyền symlink Windows. Đây là số ca kiểm thử, không phải 725 cặp hàng hóa đúng.”

“Demo assisted dùng 20 cặp tự tạo, với phản hồi máy đã viết sẵn, để kiểm luồng và phép tính báo cáo. Chưa gọi LLM thật, chưa có gold release và chưa train matcher. Vì vậy chúng em chưa báo accuracy hoặc kết quả đa miền.”

Để chuyển từ prototype sang kết quả trên dữ liệu thật, em xin chốt các bước và xin ý kiến nhóm.

## Các ý cần chốt và lời kết

Mở slide 17 rồi kết thúc ở slide 18

### 6 Đề xuất bước tiếp theo

“Bước gần nhất là test kết nối model trên vài cặp giả, rồi chạy pilot thật khi chốt quyền dữ liệu và ngân sách. Em và Long duyệt, xử lý bất đồng và QA trước khi phát hành gold. Target 300 nhãn resolved là quy mô v1-small đã chọn để kiểm chứng quy trình sớm; đây là kế hoạch, chưa phải kết quả đo hoặc quy mô đã chứng minh đủ thống kê. Unknown không được tính vào 300 nhãn này.”

### 7 Xin ý kiến bằng các câu hỏi cụ thể

“Thứ nhất, về phạm vi đồ án, nhóm mình và thầy/cô muốn mức nghiệm thu cuối gồm những gì: pipeline tạo nhãn, thêm học bán giám sát, hay cả phục vụ mô hình? Phần đánh giá trên miền khác ngoài hàng hóa có bắt buộc không, và mức thử nghiệm tối thiểu là gì?”

“Thứ hai, nếu dùng DeepSeek, tên hàng và đơn vị tính có được phép gửi ra API không, ai xác nhận quyền này, và nhóm chốt bao nhiêu cặp cùng ngân sách nào cho pilot?”

“Thứ ba, em và Long sẽ duyệt cuối. Khi hai người bất đồng thì ai phân xử và ai duyệt chất lượng release? Nếu cần công bố accuracy của LLM/Agent, nhóm tổ chức phần nhãn chuẩn độc lập như thế nào?”

“Cuối cùng, phần matcher cần nhận dữ liệu theo từng cặp hay theo nhóm ứng viên của một query, gồm những trường gì? Nhóm mình cần chốt format để hai bên bàn giao đúng.”

### 8 Kết thúc ở mục tiêu bàn giao

Slide 18. Dừng sau câu này để nghe phản hồi. Bản đầy đủ trang 13–14.

“Mục tiêu của em và Long là bàn giao dataset có thể kiểm chứng và sử dụng được cho bước học mô hình. Hiện nền tảng kỹ thuật đã có; phần tiếp theo là pilot model thật, human review và QA. Em xin ý kiến về các điều kiện trên để nhóm thống nhất bước triển khai tiếp theo.”

### Nếu chỉ còn một phút

“Đề tài đang mở từ hàng hóa doanh nghiệp sang Entity Matching ít nhãn. Sơn và Long phụ trách raw đến gold. Chúng em đã kiểm nguồn bằng cách đọc toàn bộ và đối chiếu từng record. Pilot lexical đã chạy, đếm lại cặp sau loại trùng và kiểm evidence. Prototype LLM–Agent mới kiểm bằng dữ liệu và phản hồi giả, chưa có model run thật hoặc gold. Bước tiếp theo cần chốt quyền dữ liệu, budget pilot, người phân xử/QA và format matcher. Khả năng tổng quát còn cần thực nghiệm.”

### Ba câu trả lời nên chuẩn bị

Đã có gold chưa? “Chưa, hiện có candidates và tooling; còn review, phân xử và QA.”

Agent đã tốt hơn LLM chưa? “Chưa có reference độc lập hoặc model run thật để kết luận.”

Hệ thống đã tổng quát chưa? “Kiến trúc hướng tới dùng lại theo miền; khả năng tổng quát chưa được chứng minh.”

Nguồn: bản Tổng kết đề tài và tiến độ ngày 28/10/2026, trang 2–15 và phần hướng dẫn 20 slide. Không cập nhật trạng thái bằng một lượt chạy mới trong bản tóm tắt này.

## Cách kiểm lại từng số liệu

Trang tra cứu khi được hỏi số này ở đâu ra

Các kết quả dưới đây thuộc checkpoint 26–27/10/2026. Lượt sửa tài liệu này đọc lại báo cáo, config và code để xác minh phương pháp; không chạy lại toàn bộ nguồn hoặc pytest. Khi trình bày, phân biệt số đếm quan sát với quy mô đặt trước.

### Nguồn và số company

2.245.197 raw = 2.224.014 accepted + 21.183 quarantine. Lệnh emlab inspect-catalog duyệt toàn bộ MaterialGoods ở chế độ read-only, kiểm ID/scope/tên/unit-reference, đối chiếu với entities.jsonl hoặc quarantine.jsonl và kiểm schema/provenance. Counts phải khớp manifest. 7.186 = số scope/company khác nhau trong records accepted; không phải số dòng bảng organization hay số doanh nghiệp đã chấm chất lượng matching.

Dẫn chứng: nhatky/data-preflight-2026-10-26.json; logic src/entity_matching/catalog/source.py, iter_catalog và inspect_catalog.

### 100 query và 4.801 cặp

100 là giới hạn pilot đặt trước: 20 query cho mỗi nhóm company có 1, 2–100, 101–1.000, 1.001–10.000 hoặc hơn 10.000 accepted records. Cách chọn dùng seed 42 và hash để tái lập. Đây không phải chứng minh mẫu đại diện toàn bộ catalog. Query là bản ghi dùng để tìm, không phải nhãn.

4.801 là số unique pair keys sau retrieval, fusion và khử trùng. Lệnh emlab inspect-handoff đọc lại outputs, đối chiếu pair/bundle/directions với IDs, scope, hash và evidence nguồn. Report ghi 100 queries, 4.801 unique_pairs và 4.751 records được kiểm; records có thể xuất hiện ở nhiều cặp nên hai số không bằng nhau. Không có gold để tính accuracy/Recall@K.

Dẫn chứng: configs/baselines/catalog_handoff_pilot_v1.json; configs/experiments/catalog_lexical_v2.json; nhatky/b0-lexical-pilot.log; nhatky/b0-handoff-inspection.json.

### 50 cặp calibration

50 là sample_pairs đặt trước, không phải 50 nhãn đúng. Planner chia 12 strata: 4 nhóm rank gồm 1, 2–10, 11–20, 21–50 nhân với 0/1/2 phía có trusted unit. Phân bổ cân bằng 4 hoặc 5 cặp mỗi stratum, xếp theo hash với seed 42 rồi chọn; kiểm lại plan và packet đủ 50 cặp. Mục tiêu là thử guideline development, chưa là ước lượng accuracy đại diện.

Dẫn chứng: configs/annotation/calibration_development_v1.json; nhatky/calibration-preparation-2026-10-26.json; src/entity_matching/annotation/calibration_packets.py.

### 725 pass 1 skip và demo 20 cặp

Lệnh uv run --locked pytest chạy bộ kiểm thử tự động với fabricated fixtures; pytest đếm 725 test cases pass, 1 case symlink bị skip. Các test kiểm hành vi phần mềm, không chấm nhãn hàng hóa thật. Demo lấy 20 case giả từ tests/fixtures/annotation_calibration_cases.json; ScriptedProvider trả quyết định soạn sẵn, evaluator đối chiếu nhãn kỳ vọng của fixture. Không dùng F1 demo như F1 model thật.

Dẫn chứng: artifacts/assisted-acceptance-2026-10-27/final-acceptance.json và run-v2/report.json trong cùng thư mục; src/entity_matching/annotation/assisted_demo.py; docs/llm-agent-acceptance.md.

### 300 nhãn target

Đây là lựa chọn kế hoạch của Sơn cho v1-small, dự kiến 200 train, 50 dev, 50 held-out. Chưa có phép đo cho thấy đủ statistical power, class balance hoặc đa miền. Cần đếm nhãn resolved sau review/adjudication/QA; số cặp phải xem có thể lớn hơn target do unknown hoặc lỗi.

Dẫn chứng: docs/gold-v1-experiment-contract.md và docs/gold-v1-small-protocol.draft.md. Mốc đầu là kiểm chứng quy trình, chưa chốt đủ toàn bộ experiment protocol.
