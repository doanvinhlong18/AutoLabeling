# API cho luồng hiện hành

`.env` local chứa `API_KEY_LLM` cho Sonnet5.5; không đưa key vào command line/chat/Git.
`.env.example` chỉ có tên biến trống. Job hiện tại Agent off; API_KEY_AGENT không
được đọc để fallback cho LLM. Mặc định không có API call khi preflight hoặc review.

```powershell
.\scripts\Run-Labeling10k.ps1
```

Chỉ thêm `-Live` khi chủ động chạy model và chấp nhận chi phí. Scope/evidence chỉ
là input đã được task cho phép. Gateway không tự quyết policy hoặc approve gold.
Report giữ tokens/reservations; VND đối soát meter ngoài, không tự suy giá gateway.
Xem [lệnh vận hành và giới hạn](labeling-job-coordinator.md).
