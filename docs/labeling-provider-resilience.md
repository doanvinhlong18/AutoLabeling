# Chạy tiếp 10k với checkpoint — K41, 31/10/2026

**K46, 01/11/2026:** active root là `sonnet-labeler-job10k-v6` sau chuyển code/config
lịch sử vào `legacy/`. Script vẫn dùng launch đã pin, không đổi lệnh. Root mới kế thừa
nguyên config và 9.991 kết quả/9 lỗi/10.265 calls của v3, giữ review origin để các
ZIP K44 vẫn import được. Không re-pin hoặc overwrite parent, không gọi API để migrate.

Chạy từ repository root trong PowerShell. `uv` tự dùng `.venv` của dự án;
không cần activate venv. Script đọc cấu hình launch đã pin, không cần chép hash.

```powershell
# Kiểm tra offline, không đọc .env hoặc gọi API
.\scripts\Run-Labeling10k.ps1

# Chạy toàn bộ phần còn lại, cho phép recovery provider có giới hạn
.\scripts\Run-Labeling10k.ps1 -Live -RecoverProviderFailures
```

Không đặt `-MaxNewPairs` nghĩa là không giới hạn số cặp của phiên, nhưng các cap
của job vẫn áp dụng. Nếu muốn chạy thử thêm tối đa 50 lượt xử lý cặp:
`-Live -RecoverProviderFailures -MaxNewPairs 50`. Recovery cũng tính vào giới hạn này.
`.env` dùng `API_KEY_LLM`; job hiện tại là **Sonnet labeler-only, Agent tắt**.

## Dừng và chạy nhiều buổi

Mở terminal khác, chạy:

```powershell
.\scripts\Run-Labeling10k.ps1 -Stop
```

Chờ terminal chạy chính xuất report và kết thúc; call đang chạy có thể hoàn tất.
Lần sau:

```powershell
.\scripts\Run-Labeling10k.ps1 -Live -ClearStop -RecoverProviderFailures
```

Mỗi kết quả được commit vào SQLite trước khi sang cặp khác. Cặp đã hoàn tất không
bị gọi lại. Không xóa ledger hoặc chạy lại job cũ v2. Không tắt máy đột ngột để
pause: call chưa rõ kết quả giữ reservation và thành `interrupted`, không tự replay;
phase bị kill tính cả downtime vào time cap theo cách bảo thủ.

Console báo tiến độ sau mỗi batch 50 cặp. Báo trạng thái không Live đọc snapshot
gần nhất nên có thể trễ trong lúc batch đang chạy. Exit code 2 là **INCOMPLETE**,
cần xem `stop_reason`/failed/pending; không có nghĩa mất checkpoint.

## Vì sao lần trước dừng sau vài call?

Job v2 có 6 call: 5 thành công, 1 `provider_error`. Runtime cũ dừng toàn job ngay
khi gặp bất kỳ lỗi provider nào. Không có HTTP status/subtype cho call cũ, nên
không kết luận đó là timeout, hết tiền hay lỗi gateway. Global cap chưa hết.

Job v3 kế thừa nguyên 10k identities/order, 5 kết quả, 6 call và toàn bộ usage/
reservation, review provenance từ snapshot đã khóa. Job cũ giữ nguyên; manifest
mới ghi rõ continuation và implementation mới. Không sửa pin của job trả phí cũ.
Điều chỉnh vận hành là giảm từ 4 xuống **2 workers** và dùng config job v2:

| Tình huống | Xử lý |
| --- | --- |
| Lỗi provider đơn lẻ chưa phân loại hoặc transport/server | Ghi failed riêng, cooldown 2 giây, tiếp tục cặp khác |
| 5 cặp provider-error liên tiếp | Circuit breaker dừng phiên |
| Tổng 100 provider-error call, kể cả lịch sử | Dừng theo cap lỗi |
| Authentication, billing hoặc request không hợp lệ đã nhận diện | Dừng ngay, không chạy qua hàng nghìn cặp |
| Schema/truncation | Retry kỹ thuật theo budget hiện có |
| Unknown ngữ nghĩa | Kết quả hợp lệ, không retry để ép nhãn |

Call đang bay có thể hoàn tất sau khi ngưỡng lỗi kích hoạt; ngưỡng lỗi có thể vượt
thêm tối đa số call đã dispatch. Cap calls/tokens kiểm trong transaction trước HTTP.
Giữ nguyên global cap **12.000 calls / 120M tokens / 2.000 retry calls / 12 giờ xử lý**,
mỗi cặp tối đa **2 calls tổng**, gồm cả schema retry và recovery.

`-RecoverProviderFailures` là opt-in rõ ràng: mỗi cặp provider-failed được xếp thử
lại tối đa một lần, chỉ khi còn pair/global budget. Có một lượt recovery cuối sau
lượt pending, không lặp vô hạn. Lịch sử lỗi và timing cũ được lưu; timing tổng của
cặp recovery cộng các lần làm việc, không cộng thời gian nghỉ giữa phiên.
**Call lỗi trước có thể đã bị tính phí**: reservation chưa rõ vẫn giữ và recovery
có thể phát sinh thêm phí. Bật flag không xóa tiền/call cũ hoặc đảm bảo hết lỗi.
Failed đã dùng hết 2 calls và interrupted cần đối soát riêng, không tự replay.

## Xem đầu ra

- `data/annotation/sonnet-labeler-job10k-v6/run/report.json`: counts, failure reasons,
  stop reason, calls/tokens/reservations, provider subtype mới; lỗi cũ là
  `legacy_unclassified`, không gán ngược nguyên nhân.
- `run/ledger.sqlite3`: checkpoint gốc của job mới.
- `run/results/`: snapshots kết quả theo batch; không sửa trực tiếp.
- `run/review/index.html`: danh sách và form riêng từng reviewer, cập nhật khi
  phiên kết thúc. Human review/import theo [hướng dẫn V5](review-v5-operator-guide.md),
  dùng root/pin từ launch hiện tại. Origin của packet kế thừa v2 để giữ draft/import.

Kiểm tra phần mềm và preflight không xác nhận gateway/key/số dư hiện hoạt động.
K41 không gọi API trả phí. Kết quả máy vẫn là silver cho đến review/QA;
hoàn tất 10k machine outputs không tự thành 10k gold.
