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

Cần Python3.11+ và uv. Chạy tại root repository:

```powershell
uv sync --locked
.\scripts\Run-Labeling10k.ps1
```

Lệnh trên kiểm offline, không gọi API.
Xem [vận hành](docs/labeling-job-coordinator.md),
[duyệt kết quả](docs/review-v5-operator-guide.md) và
[checklist](nhatky/CHECKLIST_HE_THONG_GAN_NHAN_10K.md).

Raw data, API key và kết quả private không đưa vào Git.
