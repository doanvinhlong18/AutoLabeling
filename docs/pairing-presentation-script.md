# Kịch bản trình bày ngắn: Cơ chế ghép cặp

Mục tiêu của bước ghép cặp là chuẩn bị 100.000 cặp hàng hóa đa dạng, có cả trường hợp dễ và khó, để chuyển sang bước gán nhãn.

Đầu tiên, hệ thống dùng danh mục khoảng 2,2 triệu mặt hàng đã được lập chỉ mục tìm kiếm. Từ đó, chọn một bộ 50.000 mặt hàng làm query, tức là đầu vào tìm kiếm. Các query được phân bổ theo công ty và quy mô danh mục để hạn chế việc tập trung vào một vài nguồn dữ liệu.

Với mỗi query, hệ thống tìm ứng viên bằng ba kênh: so khớp tên giữ dấu, so khớp tên bỏ dấu và tìm theo ý nghĩa bằng model semantic. Kết quả được kết hợp theo thứ hạng để tìm được cả những tên viết gần giống nhau lẫn những tên khác chữ nhưng gần nghĩa.

Sau đó, hệ thống loại các cặp tự ghép và cùng công ty. Cặp A–B và B–A cũng được gộp thành một cặp, đồng thời giữ thông tin tìm kiếm của hai chiều nếu có.

Cuối cùng, các cặp được chia thành nhóm: chẳng hạn tên gần giống nhưng khác dung tích hoặc model, gần nghĩa nhưng khác cách viết, hay các kênh tìm kiếm cho kết quả khác nhau. Hệ thống chọn đúng 100.000 cặp theo hạn mức từng nhóm và giới hạn số lần một mặt hàng xuất hiện.

Đầu ra vẫn là các cặp chưa có nhãn. Nhóm lấy mẫu và điểm tương đồng chỉ giúp chọn dữ liệu; việc kết luận hai mặt hàng có thực sự trùng nhau hay không thuộc bước LLM và agent gán nhãn phía sau.
