# G06a — Công cụ tổng hợp timing cho calibration mù

## Có thể dùng ngay khi thu reference

Trong mỗi form blind reference, người duyệt xuất submission nhãn và dùng **Xuất
timing** để lấy sidecar `review_timing.v1`. Coordinator import submission theo
workflow review store hiện có. Sau đó chạy báo cáo với đúng store development:

```powershell
uv run --locked emlab calibration-report --store-dir <development-store> `
  --timing <timing-reviewer-01.json> --timing <timing-reviewer-02.json>
```

Không có `--timing`, CLI giữ nguyên output `annotation_calibration_report.v1`.
Có sidecars, output `annotation_timed_calibration_report.v1` gồm agreement cũ
và khối timing mới. Lệnh chỉ đọc, xuất JSON tổng hợp; không nhập nhãn hoặc ghi DB.
File timing được giới hạn 2 MiB. Checkpoint chứa draft không được dùng thay timing.

## Kiểm tra trước tổng hợp

- Store phải có purpose development, lịch sử/assignments/hashes hợp lệ. Không dùng
  train hoặc held-out để điều chỉnh guideline hay cấu hình.
- Sidecar phải đúng packet hash, reviewer, mode `blind_reference`, tập task và
  captured_at không trước lúc tạo packet. Không echo file path/IDs/raw rows trong lỗi.
- Một snapshot tích lũy cho mỗi packet. Hai bản xuất của cùng packet bị từ chối,
  kể cả byte-identical, để không cộng trùng thời gian. Coordinator chọn một bản
  cần dùng, lưu hash của nó trong báo cáo; không tự chọn bản có số giờ lớn nhất.
- Nếu store đổi nhãn hoặc assignments giữa các lần đọc thì chặn báo cáo, chạy lại
  sau khi coordinator hoàn thành import. Đây là phát hiện drift giữa các lần đọc,
  chưa là distributed snapshot/lock hoặc chữ ký bảo đảm tính xác thực.

## Đọc kết quả đúng nghĩa

Mỗi reviewer dùng index, không xuất tên/ID hoặc nhãn từng task. Báo số assignment,
initial judgments, timing hiện có/còn thiếu, timing không có judgment tương ứng;
tổng wall/active và median active trên **các task có quan sát**. Thiếu timing là
`null`/missing count, không phải 0 giây và không biến thành semantic unknown.

Agreement/kappa vẫn chỉ từ initial blind judgments. Sửa nhãn sau đó không viết lại
agreement. Timing tích lũy có thể bao gồm đọc lại và sửa nhãn; không suy ra thời
gian riêng của initial review (`initial_review_duration=NOT_ISOLATED`). Không tự
ngoại suy giờ/10k từ sample thiếu hoặc lệch thành phần.

Clock anomalies, Date fallback và zero-active được báo để kiểm tra. Timestamp và
active time từ browser không xác thực việc đọc, độ đúng hoặc danh tính người duyệt.
Không có sidecar chỉ có nghĩa timing chưa được ghi nhận; không kết luận chưa duyệt.
Sidecars không tạo judgments, adjudication, QA approval hoặc gold release.

## Kiểm chứng và công việc còn lại

Demo local `artifacts/g06-calibration-timing-2026-10-29/report.json` được đánh dấu
`SOFTWARE_FIXTURE_ONLY`: hai cặp giả, hai reviewer giả, có missing/conflict cases
trong tests. Đây không phải reference thật hoặc kết quả matching của model.

Focused tests cover binding, partition/mode isolation, duplicates, partial coverage,
clock flags, concurrent store/assignment changes, privacy, CLI compatibility và
read-only behavior. Nghiệm thu G06a: 60 focused tests, full suite 891 passed,
1 Windows symlink skip; Ruff check/format và diff check PASS.
Kiểm tra bản Git index trong thư mục sạch (không có các thay đổi HH Tech chưa
commit): 90 tests cho report lexical, timing/calibration/review store PASS;
Ruff check/format PASS. Các task mới không cần phần HH Tech dang dở để chạy.
G06 vẫn IN_PROGRESS: cần bộ development 300–500 cặp phù hợp,
hai người gán mù thật, xử lý bất đồng/adjudication và quy tắc guideline revision.
Không chờ API để thu blind reference nếu evidence/protocol/assignments đã sẵn sàng.
