# Hướng dẫn chạy project

## 0. Cài `uv` (chỉ làm một lần)

```powershell
winget install --id=astral-sh.uv -e
```

Đóng rồi mở lại PowerShell, sau đó kiểm tra:

```powershell
uv --version
```

Mục đích: cài công cụ quản lý môi trường/dependency mà project sử dụng.

## 1. Mở thư mục project

```powershell
Set-Location D:\Work\AutoLabeling
```

Mục đích: chạy mọi lệnh từ thư mục gốc của project.

## 2. Cài dependency theo lock file

```powershell
uv sync --locked
```

Mục đích: tạo/cập nhật môi trường Python bằng đúng phiên bản dependency đã khóa.

## 3. Kiểm tra CLI

```powershell
uv run --locked emlab --help
```

Mục đích: xác nhận package và các lệnh CLI chạy được.

## 4. Kiểm tra cấu hình

```powershell
uv run --locked emlab validate-config
```

Mục đích: kiểm tra cấu hình nguồn và domain policy trước khi xử lý dữ liệu.

## 5. Kiểm tra dataset nguồn (chỉ đọc)

```powershell
uv run --locked emlab inspect-catalog --dataset-dir data/20261019T111505Z_df67065c
```

Mục đích: xác thực cấu trúc và tính toàn vẹn của dataset nguồn hiện tại; không sửa dữ liệu.

## 6. Tạo baseline candidate pairs

```powershell
$runId = Get-Date -Format "yyyyMMddTHHmmssZ"
uv run --locked emlab build-baseline --output "artifacts/baseline/bm25_name_only/$runId"
```

Mục đích: chạy baseline BM25 và xuất candidate pairs chưa gán nhãn. Dataset nguồn mặc định lấy từ `configs/baselines/catalog_v0.json`: `data/20261019T111505Z_df67065c`.

`data/` chỉ chứa dataset nguồn. `--output` phải nằm ngoài `data/`; `artifacts/` đã được Git ignore.

Terminal chạy `build-baseline` hiển thị progress bar sau từng query trong retrieval. Giai đoạn chuẩn bị catalog chưa có phần trăm vì chưa xác định được query đã xử lý.

## 6.1. Theo dõi tiến trình baseline

Mở PowerShell khác và chạy:

```powershell
uv run --locked emlab watch-baseline --output "artifacts/baseline/bm25_name_only/<run_id>"
```

Mục đích: hiển thị progress bar theo checkpoint với số query đã xử lý, tổng query, phần trăm và thời gian session. Lệnh chỉ đọc metadata `progress.json`; nhấn `Ctrl+C` để dừng theo dõi, không dừng baseline.

## 7. Mở giao diện đọc dữ liệu

```powershell
uv run --locked emlab serve-data --data-dir artifacts --port 8787
```

Mục đích: mở Data Explorer chỉ đọc tại `http://127.0.0.1:8787` để xem snapshot/output.

## 8. Chạy kiểm tra mã

```powershell
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
```

Mục đích: chạy test, kiểm tra lint và định dạng mã.
