# Đối sánh hàng hóa — Entity Matching

Đồ án nghiên cứu cách xác định hai bản ghi có mô tả **cùng một sản phẩm và quy
cách bán** hay không, kể cả khi tên gọi khác nhau. Hướng ứng dụng là tìm sản phẩm
trong danh mục doanh nghiệp tương ứng với từng dòng hàng trên hóa đơn.

## Phạm vi hiện tại

Pipeline đang xây bộ dữ liệu từ **các cặp hàng hóa trong danh mục của nhiều doanh
nghiệp**. Đây chưa phải bộ dữ liệu hóa đơn → danh mục đích.

Mỗi cặp nhận một trong ba nhãn:

- `match`: cùng sản phẩm và quy cách bán.
- `non_match`: có khác biệt xác định hai mặt hàng khác nhau.
- `unknown`: thiếu hoặc mâu thuẫn bằng chứng, chưa thể kết luận.

Quy trình: **truy hồi cặp ứng viên → LLM gán nhãn → người kiểm duyệt → QA**.
Mục tiêu là tối thiểu **10.000 cặp match/non_match được người duyệt và đạt QA**; nhãn máy
chưa duyệt và các cặp unknown được báo cáo riêng.

## Sử dụng

### Pool query–catalog và bài 5 + NONE

Luồng `catalog-choice` tiếp nhận đại diện của Long, truy hồi hai chiều để tạo
pool chưa nhãn, chọn query rồi dùng teacher đánh giá các ứng viên. Chế độ hard5
cho teacher xem mười ứng viên và chọn năm ca khó khác nhau để xuất. Từng ứng
viên giữ bằng chứng và trạng thái `supported`, `excluded` hoặc `open`; `NONE`
chỉ nói về shortlist. Kết quả máy chưa phải nhãn gold đã duyệt.

Xem [hướng dẫn tạo pool, gán nhãn và hợp nhất](docs/catalog-choice-labeling.md).
Nhóm dependency `semantic` cần cho model/index; raw, model và checkpoint phải
được bàn giao riêng, không nằm trong Git.

### Luồng chấm cặp V5

Cần Python3.11+ và uv. Chạy tại root repository:

```powershell
uv sync --locked
.\scripts\Run-Labeling10k.ps1
```

Lệnh trên kiểm offline, không gọi API.
Xem [vận hành](docs/labeling-job-coordinator.md),
[duyệt kết quả](docs/review-v5-operator-guide.md) và
[checklist](nhatky/CHECKLIST_HE_THONG_GAN_NHAN_10K.md).

### Đợt DeepSeek 10.000 ứng viên

`Run-DeepSeek10k.ps1 -Prepare` khóa danh sách cặp train và khởi tạo checkpoint
offline. `-Live` dùng `API_KEY_LLM` và dừng ở 500 ứng viên đầu để kiểm tỷ lệ
`unknown`, lỗi và chi phí. Sau mốc 500, chạy
`Run-DeepSeek10k.ps1 -Live -Continue` để xử lý các cặp còn lại với 12 worker.
SQLite lưu từng lượt trước khi gọi API và khi ghi kết quả. Khi chạy tiếp,
job lấy các cặp còn ở trạng thái `pending`.

Giai đoạn hai dừng khi có 20 lỗi kỹ thuật trong tối đa 50 phản hồi gần nhất,
5 lỗi kết nối hoặc gateway liên tiếp, hoặc chạm ngưỡng an toàn của API.
Chạy script không tham số để xem tiến độ. Dùng `-Stop` để dừng nhận cặp mới,
rồi `-Live -Continue -ClearStop` để bỏ cờ dừng và chạy tiếp giai đoạn hai.
File `resolved-machine.json` chỉ chứa nhãn máy `match` và `non_match`.

Đợt mở rộng dùng `Run-DeepSeek20k.ps1` và checkpoint riêng. Chạy
`Run-DeepSeek20k.ps1 -Live` để xử lý các cặp còn chờ với 8 worker.
Khi cần chạy tiếp sau gián đoạn, dùng lại lệnh trên. Sau khi dùng `-Stop`,
thêm `-ClearStop` khi chạy lại. Chạy script không tham số để xem tiến độ,
hoặc dùng `-Export` để lấy kết quả đã lưu.

Bộ kiểm thử dùng dữ liệu giả được lưu trong thư mục local `.local-tests/`.
Khi đã có thư mục này, chạy `uv run --locked pytest` tại root.

Raw data, API key và kết quả private không đưa vào Git.
