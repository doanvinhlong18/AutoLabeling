# EntityMatchingLab

Repo Python cho data processing, labeling có QA, học bán giám sát và inference cho Entity Matching. Khởi tạo local ngày **17/10/2026**; chưa có remote hoặc commit.

## Trạng thái hiện tại

- Có src-layout Python package, strict Pydantic schemas, source/domain configs và CPU-only CLI.
- Có D1 **preflight read-only**: đọc JSON arrays, kiểm tra header uniqueness, nối scope, kiểm tra record IDs và trả counts/hashes không chứa raw values.
- Có tests bằng fabricated fixtures, không chứa raw doanh nghiệp.
- Có catalog CLI `inspect-catalog` và `build-baseline`: source validation, context/quality, normalization/evidence, full-corpus FTS5/BM25, cross-company pairs và checkpoint/resume/publication. Xem `docs/catalog-baseline.md` và audit `CHECKPOINTS.md` để phân biệt tests với kết quả chạy thật.
- Full-source preflight và baseline v0 đã nghiệm thu ngày **20/10/2026**: 2.224.014 records, 8.217 queries, 80.345 pairs chưa nhãn; QA và verifier độc lập pass. Xem [kết quả chạy thật](docs/catalog-baseline-results.md). **Chưa có** identity labels/gold, identity-aware split, learned attribute extraction, training hoặc inference API. Không coi baseline retrieval là hoàn tất labeling hoặc toàn bộ Phase 01.
- Policy `sellable_sku` là provisional, phải xác nhận trước khi tạo nhãn; chưa suy identity hoặc positive/negative từ tên.

## Quick start

Cần Python 3.11+ và uv. `uv.lock` khóa dependency resolution; không dùng Python environment của project khác.

```powershell
Set-Location D:\Work\EntityMatchingLab
uv sync --locked
uv run --locked emlab --help
uv run --locked emlab validate-config
uv run --locked emlab inspect-source --rows tests/fixtures/tax_rows.json --headers tests/fixtures/invoice_headers.json
```

CLI cũng chạy bằng `uv run --locked python -m entity_matching --help`.

Exit code: `0` preflight/config hợp lệ; `1` lỗi file/config/header/duplicate IDs; `2` inspect phát hiện blocked rows. Report valid rows chỉ nói schema/scope preflight, không xác nhận quality/mapping labels và không publish artifacts.

## Kiểm tra

```powershell
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
```

## Kiểm chứng scaffold ngày 17/10/2026

- `uv sync --locked`: thành công, môi trường `.venv` riêng và dependencies theo `uv.lock`.
- `uv run --locked pytest`: **34 tests passed**, chỉ dùng dữ liệu giả.
- `uv run --locked ruff check .` và `uv run --locked ruff format --check .`: pass.
- CLI `version`, `validate-config`, `inspect-source` và entry point `python -m entity_matching`: chạy thành công.
- Preflight fixtures: 2 input rows, 2 valid, 0 blocked; tests xác nhận không sửa inputs và không lộ raw values.
- Git ignore đã kiểm tra cho `.venv`, raw data, artifacts, models và `.env`; chưa có commit hoặc remote.

Đây là nghiệm thu **scaffold và preflight**, không phải hoàn tất D0/D1: domain policy còn provisional; D1 manifest/disposition/quarantine export và immutable ingest publication vẫn chưa triển khai.

## Cấu trúc

```text
configs/sources/           Input field mapping, source ID và namespace
configs/domains/           Provisional task/identity policy
src/entity_matching/      Schemas, config loaders, CLI và ingestion preflight
tests/fixtures/           Dữ liệu giả; không copy rows thật vào đây
docs/                     Kiến trúc, nghiên cứu, Phase 01 và block diagrams
data/                     Dữ liệu local sau này; Git-ignored, chưa tạo
```

Python package nằm trực tiếp ở repo root (`pyproject.toml`, `src/`), không cần thêm lớp `python/` như bản layout dự kiến khi còn trong repo Java. Documents nguồn được giữ để truy vết; xem `docs/README.md` để hiểu các đường dẫn lịch sử.

## Dữ liệu và an toàn

- Không commit raw data, giá/thuế/contact/headers thật, credentials, model artifacts hoặc generated datasets.
- File dữ liệu thật để ngoài repo hoặc vùng `data/` đã ignore; ignore không thay filesystem permissions/retention.
- Không tự copy raw từ MaterialGoodsMatchingEngine. Inspect chỉ đọc explicit paths và không thay input.
- Unit missing không được tự đoán. Missing scope không được default sang tenant khác.
- Duplicate header IDs/record IDs làm preflight fail, không last-write-wins hoặc nhân dòng join.
- CLI chỉ emit aggregate counts/hashes; invalid schema không echo input values.
- Baseline có immutable publication cho candidate pairs chưa nhãn; gold/test isolation và xuất bản dataset có nhãn vẫn là các bước riêng, chưa coi đã có từ scaffold.

## Bước tiếp theo

1. Sử dụng snapshot đã nghiệm thu tại `data/baseline/real_catalog_v0_published`; xem `docs/catalog-baseline-results.md` và `CHECKPOINTS.md`, không dùng failed `.partial`.
2. Chốt identity/shared-lookup policy và xây evaluation protocol độc lập.
3. Thử retrieval/evidence ablations; sau đó mới proposals, verification, gold và training.

Baseline hiện tại dùng catalog thật, global corpus và pairs **khác company**; không tạo dữ liệu giả lập nghiệp vụ. Các fixtures giả chỉ phục vụ software tests.

Tài liệu triển khai chính: `docs/phase-01-data-processing-implementation-plan.md`.
