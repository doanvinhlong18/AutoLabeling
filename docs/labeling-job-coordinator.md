# Coordinator gán nhãn 10k — SYS-05

Ngày **31/10/2026, Asia/Saigon — K38**. Offline software implementation;
chưa gọi API hoặc phê duyệt chất lượng/scale10k.

**K39:** đã nối UI/import/chunk review, xem [hướng dẫn](review-v5-operator-guide.md).
**K46:** active root kế thừa là `sonnet-labeler-job10k-v6`; dùng script và
[hướng dẫn checkpoint/recovery](labeling-provider-resilience.md).
Các root/pin K38/K39 bên dưới là lịch sử, không re-pin để dùng với code mới.

Job khóa toàn bộ train frame và shuffle theo seed, sau đó chia thành batch≤100;
template hiện là200 batches×50. Mọi batch dùng **một SQLite ledger chung**;
batches chạy lần lượt, tối đa4 worker trong batch. Không tăng cap của một batch
legacy lên10k và không nhân ngân sách khi chạy nhiều batch.

## Các bảo đảm và giới hạn

- Manifest pin config/code/source/policy, ID/hash và ordered item list. Dedupe bằng
  endpoint identity cùng record/scope binding, không chỉ pair ID/hash của whole item.
  Business job phải đúng toàn bộ train workset đã khóa; pilot là prefix của execution
  order bằng `max_new_pairs`, không tạo frame mới hoặc dùng dev/test bù quota.
  Dedupe/budget áp dụng trong một job; các manifest thử nghiệm khác là lượt độc lập.
- Ledger ghi dispatch intent trước HTTP; guard kiểm global calls/tokens/retries,
  cap batch và deadline trong **cùng transaction write**. Timeout của call được
  chặn theo thời gian job còn lại. Worker count là cap toàn job.
- Config template:12k calls,120M tokens,2k retry calls,12h processing,4 workers;
  mỗi cặp tối đa một retry kỹ thuật. Đây là **giới hạn dự thảo**, không phải dự báo
  số tiền/thời gian hoặc sự phê duyệt chạy12k calls. VND vẫn null, dùng meter ngoài.
- Pending, in-flight, completed (`review_ready`), failed và interrupted tách rõ.
  Cặp đã commit không gọi lại. Intent chưa rõ chuyển interrupted, reservation
  chưa rõ vẫn giữ. Config v1 dừng với mọi provider error; config v2 cô lập lỗi
  đơn lẻ và dùng circuit breaker, key/quota fatal vẫn dừng (chi tiết K41).
  Không đổi key/model/policy tự động.
- Cap/stop trước intent đầu tiên giữ cặp pending, không đếm thành model failure.
  Retry bị chặn sau một call đã hỏng vẫn có failure record; không gọi đó unknown.
- `STOP` ngăn dispatch tiếp theo; tối đa số call đang chạy có thể hoàn tất. Resume
  xóa STOP chỉ khi có `--clear-stop`. Pause sạch tính thời gian xử lý; nếu process
  bị kill, khoảng thời gian từ phase chưa đóng **kể cả downtime** được tính bảo thủ
  vào time cap khi resume. Không claim time là tiền hoặc chứng cứ label quality.
- Kết quả mỗi cặp commit vào SQLite. Snapshot JSON/report atomic; report publish
  sau các chunks có hash trong tên. Snapshot cũ vẫn trỏ các chunks bất biến cũ,
  tránh đọc report mới với dữ liệu cũ. Chunks cũ giữ lại, không tự xóa lịch sử.
- Report tổng và từng batch có states, labelled/pending, actual dispatched pairs,
  labels, failures, usage/uncertain reservations, retries, HTTP status, timing và
  stop/resume metadata. Chỉ báo complete khi tất cả input có machine result hợp lệ.
  Còn errors/interrupted thì `INCOMPLETE`, dù không còn pending. Human/gold vẫn0.
- Failed/interrupted **không tự replay** khi resume thông thường. Config v2 có
  opt-in recovery provider-failed tối đa một lần, giữ provenance và budget cũ;
  interrupted không replay. Không sửa manifest hoặc reset checkpoint để vượt cap.
  Không hỗ trợ nâng budget/config ngay giữa job đã pin.

## Lệnh vận hành

`prepare-labeling-job` cần đủ source paths/pin, xác minh workset trước khi tạo job.
Mọi đường dẫn trong ví dụ tính từ root repository. Thay `<PIN>` bằng manifest SHA
được preparation trả ra. Không có `--live` thì không đọc key hoặc gọi provider.

```powershell
uv run --locked emlab labeling-job-status --job data/annotation/sonnet-labeler-job10k-v1 --manifest-pin <PIN>
uv run --locked emlab run-labeling-job --job data/annotation/sonnet-labeler-job10k-v1 --manifest-pin <PIN>
```

Khi có trial gate/budget phù hợp, operator có thể chạy pilot rồi tiếp tục **cùng job**:

```powershell
uv run --locked --env-file .env emlab run-labeling-job --job data/annotation/sonnet-labeler-job10k-v1 --manifest-pin <PIN> --live --max-new-pairs 100
uv run --locked emlab stop-labeling-job --job data/annotation/sonnet-labeler-job10k-v1 --manifest-pin <PIN>
uv run --locked --env-file .env emlab run-labeling-job --job data/annotation/sonnet-labeler-job10k-v1 --manifest-pin <PIN> --live --clear-stop --max-new-pairs 100
```

`--max-new-pairs 100` là thêm tối đa100 cặp pending mỗi lần, không phải chạy lại100
cặp cũ. Để chạy phần còn lại chỉ bỏ limit sau gate scale; lệnh trong tài liệu không
là hành động đã thực thi hoặc quyền tự mở API. `status` đọc snapshot được publish
gần nhất; khi đang chạy có thể trễ tới hết batch. Không chỉnh ledger trực tiếp.

Machine output: `run/ledger.sqlite3`, `run/report.json`, `run/results/batch-…-HASH.json`.
Source/quotes/record IDs chỉ trong private artifacts; console chỉ số liệu tổng.
UI/import V5 và packet reviewer thuộc SYS-06, chưa phải đầu ra của coordinator ở K38.

## Kiểm nghiệm

Fabricated E2E: multi-batch pause/resume, global cap với1/2/4 workers, retry cap,
provider uncertainty, stop/clear, tamper, endpoint dedup, replay seed, time guard,
batch cap. Load test chuẩn bị đúng10k unique synthetic pairs,200 chunks và chỉ
dispatch **một fake call** theo operator limit. Không gán10k nhãn thật hoặc đo accuracy.
Số đo full checks và commit ghi trong checklist/nhật ký K38.

K38 full:1.158 PASS/1 Windows symlink skip185,47s, Ruff/format PASS. Business job
10k/200batches offline preflight PASS, manifest
`518d064b93b8dc1b76779aed25f7ccaf3ded8474e79274db8274d4383878a64a` tại root job
trong ví dụ. API0, key availability/quota NOT_TESTED; chưa có ledger hoặc model labels.
Code mới làm implementation pin của các K37 setups hết hiệu lực; không re-pin artifacts
cũ hoặc diễn giải preflight cũ là readiness hiện tại. Bản mới luôn có root/manifest mới.
