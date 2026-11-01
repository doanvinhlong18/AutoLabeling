# Sơn và Long duyệt kết quả V5

Có9.991cặp hợp lệ trong200batch; còn8source_invalid và1usage invalid xử lý riêng.
Nhãn máy:551match/3.471non_match/5.969unknown. Human đã import0, gold0. Đây là
assisted review: thấy nhãn máy trước, không phải initial blind reference.

## Mở và lưu

Hai gói đã bàn giao tại `artifacts/review-handoff-2026-11-01-k44/`:
`son-reviewer-01.zip` và `long-reviewer-02.zip`. Giải nén gói riêng, mở index.html,
dùng đúng reviewer; không mở HTML trực tiếp trong ZIP. Không cần key hoặc venv.

Các gói này vẫn giữ nguyên sau dọn code. Tiếp tục dùng thư mục/browser origin cũ
để giữ local draft. Nếu đổi máy/origin, tải và restore checkpoint.

1. Đọc tên/unit-status, guideline và nhãn máy. Chỉ Đồng ý hoặc Sửa→Lưu mới tính
   đã duyệt; mở trang không tăng progress. Unknown cần lý do; Hủy không ghi đè.
2. Cuối mỗi buổi tải checkpoint, phần đã duyệt và timing. Draft/browser progress
   là local, không thay các file backup hoặc quyết định đã import trên server.
3. Mỗi người giữ file riêng. Hai bạn cùng xem30–50cặp thuộc cả3nhãn để chốt phạm
   vi/guideline, rồi phân công theo protocol. Bộ này là catalog–catalog khác công
   ty, chưa phải hóa đơn→danh mục của Long. Không ép unknown thành resolved.

## Import và đóng gói

Tại root repo, đọc active launch; các lệnh dưới không gọi model:

```powershell
$reviewJob = Get-Content -Raw configs/annotation/labeling_job_active.v1.json | ConvertFrom-Json
uv run --locked emlab import-labeling-job-review --job $reviewJob.job_directory --manifest-pin $reviewJob.manifest_sha256 --submission PATH_TO_REVIEW.json --timing PATH_TO_TIMING.json
uv run --locked emlab export-labeling-job-review --job $reviewJob.job_directory --manifest-pin $reviewJob.manifest_sha256
uv run --locked emlab pack-labeling-job-review --job $reviewJob.job_directory --manifest-pin $reviewJob.manifest_sha256 --reviewer reviewer-02 --output artifacts/long-review-new.zip
```

Timing tùy chọn. Import kiểm source/current-result/policy/packet/reviewer/time;
replay không đếm trùng, stale/conflicting revisions bị chặn. Kết quả máy không
bị sửa khi người chỉnh nhãn; history/latest/timing của người tách riêng. Không
nhập một phần nếu file chứa bản ghi lỗi. Index toàn job chỉ phản ánh phần đã import.

Đổi root/code đã dùng continuation giữ packet origin, result hash và namespace.
Các submission V5 từ gói đã bàn giao vẫn import được vào active job. Không còn
bộ đọc/chạy review V1–V4. Reference mù/human schemas là luồng QA riêng vẫn được giữ.

ZIP chỉ có evidence cần duyệt và tài sản reviewer tương ứng; không key/.env/SQLite.
Người dùng tự chuyển file cho Long; localhost chỉ truy cập được trên máy phục vụ.
Adjudication/QA/release vẫn riêng; chưa đủ10k resolved được duyệt thì chưa đạt gold.
