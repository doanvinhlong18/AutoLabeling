# EntityMatchingLab

**Hiện trạng 01/11/2026:** đã xử lý frame 200 batch, có 9.991 kết quả máy hợp lệ
và 9 lỗi kỹ thuật; chưa có human review được import hoặc gold. Lượt này dùng Sonnet
labeler-only, Agent tắt; retrieval BM25 hai kênh/RRF, chưa có model reranker.
Task hiện tại là catalog–catalog khác công ty, chưa phải hóa đơn→danh mục đích.

- [Chạy, status, stop và resume](docs/labeling-provider-resilience.md): chỉ dùng
  `scripts/Run-Labeling10k.ps1` với launch `configs/annotation/labeling_job_active.v1.json`.
- [Duyệt và import kết quả Sơn/Long](docs/review-v5-operator-guide.md).
- [Checklist hệ thống và QA/gold](nhatky/CHECKLIST_HE_THONG_GAN_NHAN_10K.md).
- [Bản đồ repository và ranh giới legacy](docs/repository-layout.md).

Launcher 40/50/100 và các index thử nghiệm đã hết hiệu lực được gỡ tại K45;
các tài liệu kết quả cũ giữ làm lịch sử. Cấu hình/decoder cũ còn được CLI và
checkpoint dùng vẫn giữ để đọc/reproduce có kiểm soát, không dùng để resume job 10k.

Repo Python cho data processing và labeling có QA, hướng tới học bán giám sát và
inference cho Entity Matching. Khởi tạo local ngày **17/10/2026**. Các mốc triển khai
27/10 và baseline bên dưới giữ lịch sử; hiện trạng mới nhất ở đầu trang và checklist.

## Các mốc triển khai đến 27/10/2026 (lịch sử)

- Có src-layout Python package, strict Pydantic schemas, source/domain configs và CPU-only CLI.
- Có D1 **preflight read-only**: đọc JSON arrays, kiểm tra header uniqueness, nối scope, kiểm tra record IDs và trả counts/hashes không chứa raw values.
- Có tests bằng fabricated fixtures, không chứa raw doanh nghiệp.
- Có annotation contracts, grouped sampling planner, transactional review store và calibration report; có source-backed packet/evidence exporter và form review offline. Chưa có adjudication/gold publisher/loader hoặc gold thật. Xem [hướng dẫn calibration](docs/calibration-operator-guide.md) và [review store](docs/annotation-review-store.md).
- Có catalog CLI `inspect-catalog` và `build-baseline`: source validation, context/quality, normalization/evidence, full-corpus FTS5/BM25, cross-company pairs và checkpoint/resume/publication. Xem `docs/catalog-baseline.md` và audit `CHECKPOINTS.md` để phân biệt tests với kết quả chạy thật.
- Có lexical v2 runtime hai kênh/RRF và CLI `inspect-handoff` đối chiếu read-only source/run/record/evidence/counts. [Handoff verifier và pilot config](docs/candidate-handoff-verification.md) có fabricated tests; trạng thái real pilot phải đọc report tương ứng, không suy từ tests.
- [Checkpoint 26/10](docs/gold-v1-implementation-checkpoint.md): technical pilot thật100 queries→4.801 lexical pairs chưa nhãn; source/artifact/handoff verification PASS, quality NOT_RUN. Pilot chưa thay full annotation pool hoặc gold reference.
- Cập nhật tiếp: software suite **645 passed/1 Windows skip**; scoped approval và bộ calibration50 development pairs đã sẵn sàng cho Sơn/Long, có development reservations và review store trống. Chưa có human submissions hoặc full annotation pool cho300 resolved labels.
- Tài liệu [baseline v0 ngày 20/10/2026](docs/catalog-baseline-results.md) ghi 2.224.014 records, 8.217 queries, 80.345 pairs chưa nhãn. Đây là evidence lịch sử; source clone ở checkout hiện tại đã preflight toàn bộ nhưng Long chưa có baseline/lexical output theo xác nhận của Sơn ngày 26/10. **Chưa có** identity labels/gold, identity-aware split, learned attribute extraction, training hoặc inference API. Không coi baseline retrieval là hoàn tất labeling hoặc toàn bộ Phase 01.
- Global retrieval policy `sellable_sku` vẫn provisional; guideline đã được Sơn duyệt riêng cho calibration development trong config scoped approval. Chưa là full gold policy/QA approval; không suy identity labels từ tên hoặc similarity.
- **Làm rõ luồng ngày 27/10:** candidate/evidence → sampling → **LLM gán nhãn ban đầu → Agent review và hỗ trợ ca khó → Sơn và Long duyệt cuối** → adjudication/QA → versioned release. Code validator kiểm contract/source/evidence giữa các stage. [Luồng hiện hành](docs/llm-agent-human-review-workflow.md) thay ưu tiên human-only26/10 và sửa diễn giải Agent trực tiếp gán nhãn. Prototype phần mềm đã bổ sung ở checkpoint dưới; chưa live model/business labels. Bộ calibration cũ vẫn blind mode, model/payload rights/budgets chưa chốt. Task catalog↔catalog cross-company unordered sellable SKU giữ nguyên.
- **Triển khai tiếp 27/10:** đã có [cơ chế assisted development và hướng dẫn nghiệm thu](docs/llm-agent-acceptance.md): LLM stage, bounded Agent/tools/validators, DeepSeek/Ollama adapters, source-backed preparation, immutable run loader, hai form assisted và evaluator/comparator. Demo20cặp dùng scripted provider, không model thật; chuẩn bị/live calls cần protocol/payload/budget/key phù hợp. [So sánh API/local](docs/model-provider-decision.md). Blind v1 và raw/candidate không đổi; chưa adjudication/QA/gold thật. Kiểm thử mới: **725 passed/1 Windows skip**, thêm80tests assisted; fixtures không là matching accuracy.

## Quick start

Cần Python 3.11+ và uv. `uv.lock` khóa dependency resolution; không dùng Python environment của project khác.

```powershell
Set-Location D:\clone\DO-AN\AutoLabeling
uv sync --locked
uv run --locked emlab --help
uv run --locked emlab validate-config
uv run --locked emlab inspect-source --rows tests/fixtures/tax_rows.json --headers tests/fixtures/invoice_headers.json
```

CLI cũng chạy bằng `uv run --locked python -m entity_matching --help`.

Exit code: `0` preflight/config hợp lệ; `1` lỗi file/config/header/duplicate IDs; `2` inspect phát hiện blocked rows. Report valid rows chỉ nói schema/scope preflight, không xác nhận quality/mapping labels và không publish artifacts.

## Web đọc trực tiếp data — SQLite / JSON / JSONL

```powershell
uv run --locked emlab serve-data --data-dir data --port 8787
```

Mở **`http://127.0.0.1:8787`** bằng Chrome/Edge. Đây là web có backend đọc file
thật trong `data/`, **không dùng mock hoặc yêu cầu upload/chọn lại file**. Mặc định
mở inventory của `baseline/real_catalog_v0_published` nếu có. Có duyệt thư mục,
schema/bảng SQLite, lọc bằng (=), phân trang SQL/JSON/JSONL và xem source record.

Chọn **So sánh cặp** hoặc mở `candidate_pairs.jsonl` để join hai phía với
`catalog.sqlite3.records`: xem tên hàng, đơn vị tin cậy, quality flags, chiều
retrieval/rank/BM25 và evidence nguồn thay vì chỉ ID. Nhấn **Hiện nội dung nhạy
cảm** để xem giá trị; join đối soát scope/hash và không tạo nhãn matching.

Menu **Hiểu dữ liệu** phân biệt input/output chính, giải thích từng file/bảng
và giới hạn của **baseline BM25 name-only**. Banner và chi tiết cặp nhắc rõ
pairs chưa nhãn, chất lượng chưa được kiểm chứng bằng gold; QA PASS không phải
matching accuracy. Không dùng cặp làm nhãn training hoặc tự động gộp VTHH.

Menu **Flow xử lý** mở trang `flow.html`: sơ đồ 9 block baseline thực tế và
kiến trúc đích L0–L9, kèm bảng công nghệ đã chọn. Click block mở modal input,
công việc, công nghệ, output và gate. Stack đích là lựa chọn thiết kế, không
đồng nghĩa đã cài/triển khai; trang không chạy pipeline hoặc tải bản ghi nghiệp vụ.
Mục **Vai trò LLM** tại `flow.html#llm-role` mô tả LLM augmentation tùy chọn
ở L3 → validator → human review/QA, input/output và quyền gửi dữ liệu. Baseline
hiện không gọi LLM; chưa chốt provider/model, không tự tạo nhãn gold.
Mục **Agent gán nhãn** tại `flow.html#agent-role` tách nhánh đề xuất nhãn cặp
thật (một Agent + tools chỉ đọc → validator → review/QA) khỏi augmentation, kèm
budget/unknown và pilot human-only / one-shot LLM / bounded Agent. Đây là thiết
kế, chưa chạy Agent. Xem `docs/agent-assisted-labeling-plan.md`.

Server chỉ bind loopback, root-confined và read-only; giá trị nghiệp vụ mặc định
được che ngay ở API. JSONL dùng byte cursor; SQLite đọc từng trang, không COUNT
toàn bảng. Xem [hướng dẫn web và giới hạn](ui/WEB.md). Bản HTML tĩnh cũ tại
`ui/index.html` vẫn được giữ riêng, xem [hướng dẫn offline](ui/README.md).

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
