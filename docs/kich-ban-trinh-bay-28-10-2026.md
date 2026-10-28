# Kịch bản trình bày tối ngày 28 tháng 10 năm 2026

## Kịch bản trình bày tối nay

Bản ngắn cho Sơn ngày 28 tháng 10 năm 2026

Thời lượng gợi ý 5–7 phút. Đi theo một mạch: bài toán → phần việc → cách làm → tiến độ → xin ý kiến. Các đoạn trong dấu ngoặc kép là lời có thể nói trực tiếp; dòng in nghiêng là lời nhắc cho người trình bày.

### Thứ tự mở slide

| Đoạn nói | Slide chính | Thời gian |
| --- | --- | --- |
| Mở đầu và hướng đề tài | 01 → 02 | Khoảng 1 phút |
| Phần việc Sơn và Long | 04 | Khoảng 30 giây |
| Dữ liệu và cách sinh cặp | 05 → 08 | Khoảng 1 phút |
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

Slide 05 → 08. Chỉ cần nhớ hơn 2,22 triệu records, 100 queries và 4.801 cặp. Bản đầy đủ trang 5–6.

“Nguồn đã kiểm có hơn 2,22 triệu bản ghi hợp contract từ 7.186 công ty. Hiện đây là dữ liệu danh mục hàng hóa, chưa phải hóa đơn.”

“Lexical tìm các bản ghi có mô tả đáng so sánh bằng hai kênh giữ dấu và bỏ dấu, rồi kết hợp thứ hạng. Pilot đã chạy 100 truy vấn và tạo 4.801 cặp ứng viên. Sau đó bước lấy mẫu chọn cặp để đưa vào gán nhãn. Đây là cặp chưa nhãn; số lượng nhiều chưa chứng minh hệ thống tìm đúng.”

Sau khi có cặp ứng viên, luồng gán nhãn hiện tại sẽ diễn ra như sau.

### 4 Giải thích rõ LLM Agent và hai người duyệt

Dùng slide 07 để chỉ luồng. Nói rõ slide được tạo trước khi đổi hướng; slide 10 và 16 dùng để giải thích vai trò. Bản đầy đủ trang 7–8.

“Em xin cập nhật so với nội dung cũ trên slide: LLM sẽ đề xuất nhãn trước. Agent xem lại đề xuất đó, có thể giữ, đề xuất sửa hoặc dùng công cụ chỉ đọc để kiểm tra bằng chứng ở ca khó. Code kiểm tra dữ liệu và kết quả có hợp lệ hay không. Cuối cùng, em và Long xem kết quả trên hai form riêng và tự đưa quyết định.”

“Có ba nhãn: match khi đủ bằng chứng cùng mặt hàng theo quy tắc; non_match khi có bằng chứng khác mặt hàng; unknown khi chưa đủ thông tin. Agent không tự biến nhãn máy thành gold. Nếu em và Long bất đồng thì cần bước phân xử, sau đó kiểm chất lượng và mới phát hành dataset.”

“Hai người vẫn review riêng với nhau, nhưng cùng thấy đề xuất máy nên kết quả này là review có hỗ trợ. Nếu muốn đo độ chính xác của LLM hoặc Agent, chúng em cần thêm nhãn chuẩn được tạo độc lập với đề xuất đang đánh giá.”

Với luồng đó, hiện tại chúng em đã làm được những phần nào?

### 5 Báo tiến độ bằng ba mức rõ ràng

Mở slide 15 nhưng dùng số cập nhật, không đọc nguyên bảng cũ. Bản đầy đủ trang 12; checkpoint ngày 26–27/10.

“Đã có kiểm tra nguồn, lexical pilot trên dữ liệu thật và bộ calibration 50 cặp. Phần LLM–Agent đã có prototype, công cụ kiểm tra, form human review và báo cáo đối chiếu. Kiểm thử phần mềm gần nhất có 725 test pass và 1 test skip.”

“Tuy nhiên, phần assisted mới được kiểm bằng 20 cặp giả lập; chưa gọi model thật, chưa có gold release và chưa train matcher. Vì vậy hôm nay chúng em báo cáo cơ chế đã xây dựng và kết quả kiểm kỹ thuật, chưa báo độ chính xác đối sánh hay kết quả tổng quát đa miền.”

Để chuyển từ prototype sang kết quả trên dữ liệu thật, em xin chốt các bước và xin ý kiến nhóm.

## Các ý cần chốt và lời kết

Mở slide 17 rồi kết thúc ở slide 18

### 6 Đề xuất bước tiếp theo

“Bước gần nhất là test kết nối model trên vài cặp giả, rồi chạy pilot development nhỏ bằng dữ liệu thật khi đã chốt quyền dữ liệu và ngân sách. Em và Long duyệt kết quả, xử lý bất đồng và hoàn thiện QA trước khi phát hành gold. Target đầu tiên là 300 nhãn resolved, tức đã quyết định match hoặc non_match; đây là mục tiêu, chưa phải số nhãn đã có.”

### 7 Xin ý kiến bằng các câu hỏi cụ thể

“Thứ nhất, về phạm vi đồ án, nhóm mình và thầy/cô muốn mức nghiệm thu cuối gồm những gì: pipeline tạo nhãn, thêm học bán giám sát, hay cả phục vụ mô hình? Phần đánh giá trên miền khác ngoài hàng hóa có bắt buộc không, và mức thử nghiệm tối thiểu là gì?”

“Thứ hai, nếu dùng DeepSeek, tên hàng và đơn vị tính có được phép gửi ra API không, ai xác nhận quyền này, và nhóm chốt bao nhiêu cặp cùng ngân sách nào cho pilot?”

“Thứ ba, em và Long sẽ duyệt cuối. Khi hai người bất đồng thì ai phân xử và ai duyệt chất lượng release? Nếu cần công bố accuracy của LLM/Agent, nhóm tổ chức phần nhãn chuẩn độc lập như thế nào?”

“Cuối cùng, phần matcher cần nhận dữ liệu theo từng cặp hay theo nhóm ứng viên của một query, gồm những trường gì? Nhóm mình cần chốt format để hai bên bàn giao đúng.”

### 8 Kết thúc ở mục tiêu bàn giao

Slide 18. Dừng sau câu này để nghe phản hồi. Bản đầy đủ trang 13–14.

“Mục tiêu của em và Long là bàn giao dataset có thể kiểm chứng và sử dụng được cho bước học mô hình. Hiện nền tảng kỹ thuật đã có; phần tiếp theo là pilot model thật, human review và QA. Em xin ý kiến về các điều kiện trên để nhóm thống nhất bước triển khai tiếp theo.”

### Nếu chỉ còn một phút

“Đề tài đang mở từ đối sánh hàng hóa doanh nghiệp sang Entity Matching trong điều kiện ít nhãn. Sơn và Long phụ trách raw đến gold. Đã kiểm hơn 2,22 triệu records, chạy lexical pilot 100 queries ra 4.801 cặp chưa nhãn và dựng prototype LLM gán nhãn, Agent review, hai người duyệt cuối. Chưa chạy model thật và chưa có gold. Bước tiếp theo cần chốt quyền dữ liệu, provider và ngân sách pilot, người phân xử/QA và format matcher. Tính tổng quát phải được kiểm bằng thực nghiệm sau.”

### Ba câu trả lời nên chuẩn bị

Đã có gold chưa? “Chưa, hiện có candidates và tooling; còn review, phân xử và QA.”

Agent đã tốt hơn LLM chưa? “Chưa có reference độc lập hoặc model run thật để kết luận.”

Hệ thống đã tổng quát chưa? “Kiến trúc hướng tới dùng lại theo miền; khả năng tổng quát chưa được chứng minh.”

Nguồn: bản Tổng kết đề tài và tiến độ ngày 28/10/2026, trang 2–15 và phần hướng dẫn 20 slide. Không cập nhật trạng thái bằng một lượt chạy mới trong bản tóm tắt này.
