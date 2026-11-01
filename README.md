# EntityMatchingLab

Hệ thống hiện tại chỉ giữ **V5 labeler-only và coordinator 10k**. Sonnet gán nhãn;
Agent tắt. Retrieval dùng BM25 hai kênh/RRF, chưa có reranker.

Bộ đang duyệt: **9.991 kết quả hợp lệ, 9 lỗi kỹ thuật**, trong frame10.000cặp.
551 match / 3.471 non_match / 5.969 unknown. Chưa có human review được import/gold.
Đây là catalog–catalog khác công ty, chưa phải hóa đơn→danh mục đích của Long.

## Bắt đầu

Chạy tại root repository, cần Python3.11+ và uv. Không cần activate venv.

```powershell
uv sync --locked
uv run --locked emlab --help
.\scripts\Run-Labeling10k.ps1
```

Script không có `-Live` chỉ kiểm offline. Root và pin lấy từ
`configs/annotation/labeling_job_active.v1.json`, không dùng path/run lịch sử.

- [Chạy, status, dừng và resume](docs/labeling-job-coordinator.md).
- [Sơn và Long duyệt/import](docs/review-v5-operator-guide.md).
- [Bản đồ source và cấu hình](docs/repository-layout.md).
- [Checklist và mục tiêu gold](nhatky/CHECKLIST_HE_THONG_GAN_NHAN_10K.md).
- [Nghiên cứu và nguồn áp dụng](nhatky/THAM_KHAO_NGHIEN_CUU_GAN_NHAN.md).

## Những phần được giữ

`catalog/`, `lexical/`, `ingestion/` chuẩn bị và kiểm nguồn. `annotation/` thực thi
V5, quản lý ledger/source integrity, review và lập mẫu reference/audit. `ui/` là
browser đọc dữ liệu/pairs và minh họa flow. Các fixtures chỉ kiểm phần mềm.

Không còn runtime/config/CLI để chạy labeler V1–V4, assisted prototype,
optimized40, DeepSeek hoặc Ollama. Quá trình và số đo cũ nằm trong nhật ký/Git.
Version của candidate/batch/human schemas độc lập với version labeler; không đổi
identity hoặc artifact hash chỉ để đổi tên version.

## Kiểm tra

```powershell
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
```

## Dữ liệu local

Raw, snapshots, ledger, model outputs, review ZIP, `.env` và nhật ký ngày không vào
Git. Không sửa raw hoặc suy identity từ tên trùng/BM25. Nhãn máy, human review và
gold là các trạng thái riêng. Đã chạy xong batch không tự trở thành10k gold.
