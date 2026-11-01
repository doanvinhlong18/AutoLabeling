# Config thí nghiệm lịch sử

Chứa assisted provider drafts, config labeling50/100, recipes optimized V2–V4,
minimal-review policy và job template V1. File JSON giữ nguyên bytes khi di chuyển;
chỉ code đọc recipe đổi đường dẫn. Launch/index trỏ run cũ không tự trở thành
hợp lệ với code mới: cần prepare/upgrade và pin đúng phiên bản trước khi chạy.

Các file này phục vụ compatibility/reproduction, không là cấu hình của job10k.
Config đang dùng được trỏ bởi `../labeling_job_active.v1.json`.
