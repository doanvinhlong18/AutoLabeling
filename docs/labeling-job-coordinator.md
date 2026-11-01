# Vận hành V5/10k

Luồng hiện hành: Sonnet gán3nhãn, Agent off. Chỉ dùng script bên dưới; active root
và manifest pin lấy từ `configs/annotation/labeling_job_active.v1.json`.

```powershell
# Preflight/status offline, không đọc key
.\scripts\Run-Labeling10k.ps1
# Chạy pending và cho phép provider recovery có giới hạn
.\scripts\Run-Labeling10k.ps1 -Live -RecoverProviderFailures
# Dừng sạch, chạy từ terminal khác và chờ phiên chính kết thúc
.\scripts\Run-Labeling10k.ps1 -Stop
# Resume sau khi đã dừng bằng STOP
.\scripts\Run-Labeling10k.ps1 -Live -ClearStop -RecoverProviderFailures
```

`uv` tự dùng `.venv`; `-Live` mới nạp `.env`/`API_KEY_LLM`. Không fallback sang key
Agent. `-MaxNewPairs50` (viết thành `-MaxNewPairs 50`) giới hạn tối đa50lượt xử lý
cặp thêm trong phiên; không đặt thì xử lý toàn pending theo cap job.

## Checkpoint và giới hạn

- SQLite commit từng cặp, intent ghi trước HTTP. Cặp đã có kết quả không gọi lại.
- Job cap12k calls/120M tokens/2k retry calls/12hprocessing,2workers. Mỗi cặp2calls
  tổng; schema/truncation có retry kỹ thuật trong cap. Đây là caps, không dự báo tiền.
- Provider lỗi đơn lẻ được cô lập, cooldown2s;5provider-error liên tiếp hoặc100error
  calls lịch sử thì dừng. Auth/billing/request fatal dừng ngay. In-flight có thể hoàn tất.
- Recovery opt-in tối đa1lần/provider-failed nếu còn budget. Reservation chưa rõ giữ
  nguyên; call lỗi có thể đã tính phí. Source/usage errors và interrupted không tự replay.
- Unknown ngữ nghĩa là nhãn hợp lệ, không phải technical failure hoặc lý do retry.
- STOP ngăn dispatch mới. Không kill process/tắt máy để pause; call chưa rõ thành
  interrupted và phase bị kill tính cả downtime vào time cap theo cách bảo thủ.
- Progress sau mỗi batch. Recovery có thể quay về batch nhỏ hơn để xử lý cặp lỗi
  trước đó; không có nghĩa đã gọi lại cặp thành công. Snapshot status có thể trễ tới hết batch.
- Exit2/INCOMPLETE khi còn failed/interrupted/pending. Không gọi đó hoàn tất10k.

## Đầu ra

Tại `run/` của active root: `ledger.sqlite3`, `report.json`, `results/` và
`review/index.html`. Console chỉ aggregate; raw/evidence/response ở private artifacts.
Report tách state/label/failure, calls/tokens/reservation, retries và timing;
VND dùng meter ngoài. Hiện có9.991review-ready/9failed,0pending; không cần gọi lại
model để bắt đầu review phần hợp lệ.

## Bảo toàn khi code đổi

Run/preflight luôn kiểm implementation/config/source/policy pin. Chỉ continuation
được operator chuẩn bị rõ ràng mới đọc snapshot parent đã pin; parent phải dừng,
ledger còn nguyên và config/frame không đổi. Không sửa pin của parent, không nới
budget qua migration. Review-origin/ancestor chain giữ submission cũ tương thích.
Mọi continuation của luồng hiện tại dùng jobconfigv2 và protocol labelerV5.

[Hướng dẫn review](review-v5-operator-guide.md). Chất lượng và release gold theo
[checklist](../nhatky/CHECKLIST_HE_THONG_GAN_NHAN_10K.md), tách khỏi nghiệm thu phần mềm.
