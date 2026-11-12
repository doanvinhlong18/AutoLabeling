# Hướng dẫn chạy Hybrid Semantic v1

Nếu cần chạy toàn bộ từ raw crawl/export đến candidate pairs, xem
[`raw-to-candidate-pairs-runbook.md`](raw-to-candidate-pairs-runbook.md).

Tài liệu này hướng dẫn tạo candidate pairs **trước phase gán nhãn** bằng ba kênh:

- BM25 giữ dấu;
- BM25 bỏ dấu;
- semantic embedding với `intfloat/multilingual-e5-small`.

Ba danh sách được hợp nhất bằng Reciprocal Rank Fusion (RRF). Output giữ nguyên
`candidate_pair.v1` và `pair_bundle.v1`, với `label=null` và
`label_status="unlabeled"`.

Pipeline không suy đoán nhãn, không dùng API embedding bên ngoài và không in raw row,
tên hàng hoặc company ID ra CLI. Chỉ bước chuẩn bị model cần kết nối mạng.

## 1. Phạm vi vận hành

Luồng chuẩn gồm bốn artifact độc lập:

1. Published baseline snapshot, mặc định:
   `data/baseline/real_catalog_v0_published`.
2. Prepared semantic model, ví dụ:
   `models/multilingual-e5-small-avx2`.
3. Reusable full-catalog hybrid index, ví dụ:
   `data/indexes/catalog_hybrid_v1`.
4. Candidate run, ví dụ:
   `data/experiments/catalog_hybrid_semantic_v1/hybrid-100k-v1`.

Model và hybrid index chỉ cần build lại khi model, index config hoặc source snapshot
thay đổi. Nếu chỉ đổi số lượng pair, giữ nguyên index và dùng candidate config khác.

## 2. Điều kiện trước khi chạy

Chạy tất cả lệnh từ thư mục gốc repository:

```powershell
Set-Location D:\Work\EntityMatchingLab
```

Yêu cầu:

- Python và `uv` đã được cài;
- source snapshot đã publish hoàn chỉnh;
- đủ dung lượng cho model, file index và thư mục `.partial`;
- không chỉnh sửa `catalog.sqlite3`, `query_selection.jsonl` hoặc manifest trong lúc chạy;
- không chạy đồng thời hai process cùng ghi vào một output path hoặc cùng `run-id`.

Kiểm tra các file đầu vào chính:

```powershell
Get-Item `
  data/baseline/real_catalog_v0_published/manifest.json, `
  data/baseline/real_catalog_v0_published/catalog.sqlite3, `
  data/baseline/real_catalog_v0_published/query_selection.jsonl, `
  configs/experiments/catalog_hybrid_index_v1.json, `
  configs/experiments/catalog_hybrid_candidates_100k_v1.json
```

## 3. Cài dependency đã khóa

```powershell
uv sync --locked --group semantic --group dev
```

Kết quả mong đợi: lệnh kết thúc với exit code `0`. Không tiếp tục nếu lock file không
đồng bộ hoặc dependency semantic không cài được.

## 4. Chuẩn bị semantic model

Lệnh này tải đúng revision đã pin trong index config, export ONNX dynamic int8 AVX2,
probe embedding 384 chiều và publish artifact atomically.

```powershell
uv run --locked --group semantic emlab prepare-semantic-model `
  --output models/multilingual-e5-small-avx2 `
  --config configs/experiments/catalog_hybrid_index_v1.json
```

Output chính:

```text
models/multilingual-e5-small-avx2/
├── manifest.json
└── model/
    ├── modules.json
    ├── tokenizer/config files
    ├── pooling config
    └── onnx/model_qint8_avx2.onnx
```

Ví dụ kết quả aggregate:

```json
{
  "status": "complete",
  "model_id": "intfloat/multilingual-e5-small",
  "revision": "614241f622f53c4eeff9890bdc4f31cfecc418b3",
  "dimension": 384,
  "files": 12
}
```

Giá trị `files` có thể khác nếu metadata của revision thay đổi cách đóng gói; các trường
`status`, `model_id`, `revision` và `dimension` phải đúng config.

Lưu ý:

- output phải là path mới;
- lệnh này không hỗ trợ resume;
- nếu process bị ngắt, kiểm tra và xử lý thư mục
  `models/multilingual-e5-small-avx2.partial` trước khi chạy lại;
- không sửa file trong prepared model sau khi publish vì SHA sẽ không còn hợp lệ.

## 5. Build hybrid index toàn catalog

Index gồm lexical BM25 và semantic USearch HNSW. ANN key dùng trực tiếp SQLite
`rowid`, vì vậy source snapshot phải bất biến trong toàn bộ quá trình.

### 5.1 Chạy toàn bộ

```powershell
uv run --locked --group semantic emlab build-hybrid-index `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --model-dir models/multilingual-e5-small-avx2 `
  --output data/indexes/catalog_hybrid_v1 `
  --config configs/experiments/catalog_hybrid_index_v1.json
```

Đây là bước CPU-heavy và đọc toàn bộ catalog. Không chạy thêm một builder trên cùng
output path.

Khi chạy trong terminal tương tác, lệnh hiển thị hai thanh tiến trình nối tiếp:
`Lexical [###...] completed/total records (%) | session MM:SS`, sau đó
`Semantic [###...] completed/total records (%) | session MM:SS`. Các thanh chỉ hiển thị
số đếm, không in dữ liệu record.
Nếu output bị redirect (không phải TTY), thanh tiến trình tự tắt; khi đó theo dõi
`progress.json` trong thư mục `.partial` (cập nhật theo checkpoint).

Artifact chính:

```text
data/indexes/catalog_hybrid_v1/
├── lexical.sqlite3
├── semantic.usearch
├── semantic_model/
├── index_config.json
├── index_summary.json
├── lock.json
├── progress.json
└── manifest.json
```

Thư mục hoàn chỉnh chỉ xuất hiện sau khi tất cả kiểm tra thành công. Trong lúc build,
trạng thái nằm tại `data/indexes/catalog_hybrid_v1.partial`.

### 5.2 Chạy có chủ đích rồi pause

Dùng để kiểm tra checkpoint hoặc chia phiên chạy. `--stop-after-records` tính số record
xử lý trong invocation hiện tại, không phải mốc tuyệt đối của toàn index.

```powershell
uv run --locked --group semantic emlab build-hybrid-index `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --model-dir models/multilingual-e5-small-avx2 `
  --output data/indexes/catalog_hybrid_v1 `
  --config configs/experiments/catalog_hybrid_index_v1.json `
  --stop-after-records 100000
```

Khi pause thành công, CLI trả `status="paused"` và exit code `2`. Đây không phải lỗi.

### 5.3 Resume index

```powershell
uv run --locked --group semantic emlab build-hybrid-index `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --model-dir models/multilingual-e5-small-avx2 `
  --output data/indexes/catalog_hybrid_v1 `
  --config configs/experiments/catalog_hybrid_index_v1.json `
  --resume
```

Resume chỉ được chấp nhận khi source SHA, model manifest SHA, config SHA và code SHA vẫn
khớp checkpoint. Không thay config hoặc code giữa hai lần chạy nếu muốn resume.

### 5.4 Inspect index

Luôn inspect trước khi build candidates:

```powershell
uv run --locked --group semantic emlab inspect-hybrid-index `
  --index-dir data/indexes/catalog_hybrid_v1
```

Ví dụ output:

```json
{
  "status": "complete",
  "records": 2224014,
  "dimension": 384,
  "model_id": "intfloat/multilingual-e5-small",
  "source_catalog_sha256": "<sha256>",
  "manifest_sha256": "<sha256>"
}
```

Với snapshot hiện tại, `records` dự kiến là `2224014`. Nếu count hoặc SHA không đúng,
không chạy candidate generation.

## 6. Build khoảng 100k candidate pairs

Config mặc định:

```text
minimum_unique_pairs = 100000
max_queries          = 3000
query_batch_size     = 100
per_channel_k        = 50
output_k             = 50
rrf_constant         = 60
semantic hits        = 200 -> 400 -> 800 -> 1600 -> 3200
```

Pipeline đọc query theo thứ tự đã khóa trong `query_selection.jsonl`. Sau mỗi batch 100
query, pipeline dedupe A→B/B→A và dừng ở batch đầu tiên đạt ít nhất 100k unique pairs.

Khi chạy trong terminal tương tác, lệnh hiển thị thanh tiến trình
`Retrieval [###...] completed/max_queries (%) | session MM:SS`. Số `unique_pairs`
chi tiết hơn nằm trong `progress.json` của thư mục `.partial`, cập nhật theo
từng query batch.

```powershell
uv run --locked --group semantic emlab build-hybrid-candidates `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --index-dir data/indexes/catalog_hybrid_v1 `
  --experiments-root data/experiments `
  --run-id hybrid-100k-v1 `
  --config configs/experiments/catalog_hybrid_candidates_100k_v1.json `
  --domain-config configs/domains/material_goods.json
```

Quy tắc `run-id`:

- dài tối đa 64 ký tự;
- bắt đầu bằng chữ hoặc số;
- các ký tự tiếp theo chỉ dùng chữ, số, `_`, `-` hoặc `.`;
- mỗi run hoàn chỉnh phải dùng một `run-id` mới.

Output:

```text
data/experiments/catalog_hybrid_semantic_v1/hybrid-100k-v1/
├── candidate_pairs.jsonl
├── pair_bundles.jsonl
├── retrieval_hits.jsonl
├── hybrid_retrievals.jsonl
├── pilot_selection.jsonl
├── results.sqlite3
├── run_summary.json
├── lock.json
└── manifest.json
```

Trong đó:

- `candidate_pairs.jsonl`: contract `candidate_pair.v1`, chưa gán nhãn;
- `pair_bundles.jsonl`: dữ liệu bundle tương ứng từng pair;
- `retrieval_hits.jsonl`: directed retrieval evidence theo query;
- `manifest.json`: khóa source/index/config/policy và SHA toàn bộ artifact;
- `results.sqlite3`: checkpoint nội bộ, không dùng thay cho handoff JSONL.

Với batch 100 và tối đa 50 output/query, mức overshoot lý thuyết nhỏ hơn 5.000 pair.
Kết quả thực tế phụ thuộc dedupe và số candidate hợp lệ sau khi loại self/same-company.

### 6.1 Pause candidate run

```powershell
uv run --locked --group semantic emlab build-hybrid-candidates `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --index-dir data/indexes/catalog_hybrid_v1 `
  --experiments-root data/experiments `
  --run-id hybrid-100k-v1 `
  --config configs/experiments/catalog_hybrid_candidates_100k_v1.json `
  --domain-config configs/domains/material_goods.json `
  --stop-after-queries 100
```

Khi pause thành công, CLI trả exit code `2` và giữ checkpoint trong thư mục `.partial`.

### 6.2 Resume candidate run

```powershell
uv run --locked --group semantic emlab build-hybrid-candidates `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --index-dir data/indexes/catalog_hybrid_v1 `
  --experiments-root data/experiments `
  --run-id hybrid-100k-v1 `
  --config configs/experiments/catalog_hybrid_candidates_100k_v1.json `
  --domain-config configs/domains/material_goods.json `
  --resume
```

Không đổi source, index, candidate config, domain policy hoặc code trước khi resume.

## 7. Kiểm tra handoff

Chỉ chuyển output sang phase gán nhãn sau khi preflight trả `status="PASS"`.

```powershell
uv run --locked emlab inspect-handoff `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --run-dir data/experiments/catalog_hybrid_semantic_v1/hybrid-100k-v1
```

Preflight kiểm tra:

- source và run manifest SHA;
- pair/bundle/hit schema;
- pair và bundle có cùng số dòng;
- không self-pair;
- không same-company pair;
- pair đã canonicalize và dedupe;
- retrieval method là `bm25_dual_channel_semantic_rrf`;
- `label=null` và `label_status="unlabeled"`;
- summary aggregate khớp nội dung handoff.

Ví dụ output aggregate:

```json
{
  "schema_version": "candidate_handoff_inspection.v1",
  "status": "PASS",
  "mode": "read_only_preflight",
  "queries": 2100,
  "unique_pairs": 101234,
  "same_company_pairs": 0,
  "label_status": "unlabeled",
  "quality_evaluation": "NOT_RUN"
}
```

Các count trên chỉ là ví dụ hình dạng output, không phải kết quả cam kết của production
run.

## 8. Đổi số lượng pair mà không rebuild index

Copy config 100k thành file version mới:

```powershell
Copy-Item `
  configs/experiments/catalog_hybrid_candidates_100k_v1.json `
  configs/experiments/catalog_hybrid_candidates_custom_v1.json
```

Chỉnh các trường:

- `minimum_unique_pairs`: target unique pairs;
- `max_queries`: query budget tối đa;
- `query_batch_size`: tần suất kiểm tra target và mức overshoot;
- `output_k`: số candidate tối đa mỗi query, chỉ đổi khi thực sự cần;
- `per_channel_k`: số hit tham gia RRF từ mỗi channel.

Ràng buộc bắt buộc:

```text
minimum_unique_pairs <= max_queries * output_k
semantic_initial_hits >= per_channel_k
semantic_max_hits >= semantic_initial_hits
```

Sau đó chạy `build-hybrid-candidates` với config mới và `run-id` mới. Không cần chạy
lại `prepare-semantic-model` hoặc `build-hybrid-index` nếu chỉ đổi candidate volume.

Nếu hết `max_queries` mà chưa đạt target, pipeline fail và không publish thư mục run
hoàn chỉnh. Tăng `max_queries` trong một config version mới rồi chạy bằng `run-id` mới;
không sửa config của checkpoint cũ và cố resume.

## 9. Exit code

| Exit code | Ý nghĩa | Hành động |
|---:|---|---|
| `0` | Hoàn tất và publish artifact | Chạy bước inspect tiếp theo |
| `1` | Validation/build thất bại | Đọc thông báo aggregate, kiểm tra path/SHA/config |
| `2` | Pause có chủ đích | Chạy lại cùng tham số với `--resume` |

CLI cố ý không in raw record hoặc identifier nhạy cảm. Khi cần điều tra, ưu tiên xem
`progress.json`, `failure.json`, manifest và SHA thay vì dump catalog rows.

## 10. Xử lý lỗi thường gặp

### `Semantic dependency group is not installed`

Chạy lại:

```powershell
uv sync --locked --group semantic --group dev
```

### `Model output must be fresh`

Output model hoặc `.partial` đã tồn tại. Không ghi đè artifact cũ. Chọn output path mới,
hoặc kiểm tra và lưu trữ/xử lý artifact dở dang trước khi chạy lại.

### `Partial hybrid index exists; resume or choose a new output`

Nếu checkpoint hợp lệ, chạy đúng lệnh cũ với `--resume`. Nếu không cần checkpoint đó,
kiểm tra nguyên nhân trước khi lưu trữ hoặc xóa thủ công thư mục `.partial`.

### `Source, model, config or code changed; resume refused`

Checkpoint không còn reproducible. Không ép resume. Dùng output path mới và build lại
từ đầu với source/model/config/code hiện tại.

### `Hybrid index was built from a different snapshot`

`--snapshot-dir` của candidate run không trùng snapshot đã khóa trong index. Dùng đúng
snapshot hoặc build index mới cho snapshot mới.

### `Query budget ended before the minimum unique pair target`

`max_queries` không đủ sau dedupe và filtering. Tạo candidate config version mới với
budget lớn hơn và dùng `run-id` mới.

### `Complete ... already exists`

Pipeline không overwrite artifact đã publish. Dùng output path hoặc `run-id` mới.

### `inspect-hybrid-index` hoặc `inspect-handoff` thất bại

Không dùng artifact cho bước sau. Kiểm tra xem file có bị sửa, copy thiếu, source có đổi
hoặc run có bị trộn từ nhiều lần chạy hay không.

## 11. Checklist nghiệm thu

Trước khi bàn giao candidate run:

- [ ] dependency sync bằng `--locked` thành công;
- [ ] prepared model có `status="complete"`;
- [ ] `inspect-hybrid-index` trả `status="complete"`;
- [ ] record count của index khớp source snapshot;
- [ ] candidate run đạt `minimum_unique_pairs`;
- [ ] `inspect-handoff` trả `status="PASS"`;
- [ ] `same_company_pairs=0`;
- [ ] `label_status="unlabeled"`;
- [ ] lưu lại config, run ID, model revision và manifest SHA trong nhật ký vận hành;
- [ ] không chỉnh sửa artifact sau khi publish.

## 12. Lệnh kiểm thử dành cho developer

Các lệnh này dùng fabricated fixtures, không tải model và không chạy production index:

```powershell
uv run --locked --group semantic pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
```

Không dùng held-out gold để chọn model, rule, threshold, query budget hoặc checkpoint.

## Hybrid Bucketed v2 (mặc định cho run mới)

Muốn chọn lại nhiều query từ toàn catalog, xem [runbook mở rộng query](expanded-query-runbook.md).
Bộ query ngoài snapshot có manifest riêng và dùng qua `--query-set-dir`; config mới
có `minimum_processed_queries` để không dừng sớm chỉ vì đã đủ số pair.

Các lệnh v1 ở trên vẫn dùng được khi truyền rõ `--config` v1. V2 là mặc định của
`build-hybrid-candidates`; tái sử dụng nguyên index đã publish, **không build lại index**.
Dùng đúng snapshot đã pin trong index. Không chạy production job trong lúc sửa code.

```powershell
uv run --locked --group semantic emlab build-hybrid-candidates `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --index-dir data/indexes/catalog_hybrid_v1 `
  --experiments-root data/experiments `
  --run-id hybrid-bucketed-100k-v2 `
  --config configs/experiments/catalog_hybrid_bucketed_candidates_100k_v2.json `
  --attribute-rules configs/annotation/attribute_rules.v1.json `
  --domain-config configs/domains/material_goods.json
```

Có thể dùng `--stop-after-queries 100` để dừng có checkpoint (`exit 2`), rồi chạy lại
nguyên lệnh với `--resume` (bỏ `--stop-after-queries`). Không đổi snapshot, index,
code, config, policy hoặc attribute rules trước khi resume. `progress.json` chứa số
query/pair aggregate; CLI hiển thị `Retrieval` và `Selection` (bucket còn thiếu).

Run chỉ publish nếu raw pool đạt tối thiểu 400.000 unique pairs và mọi bucket đủ quota,
đúng 100.000 pair; tổng raw đủ nhưng thiếu bucket vẫn **fail**, không tự backfill.
Nếu fail, kiểm tra aggregate tại
`data/experiments/catalog_hybrid_bucketed_v2/hybrid-bucketed-100k-v2.partial/bucket_summary.json`;
không chỉnh artifact trong `.partial`. Muốn đổi quota/target/query budget, tạo config
version và run ID mới; không cần rebuild index.

Output tại `data/experiments/catalog_hybrid_bucketed_v2/hybrid-bucketed-100k-v2/`
gồm `candidate_pool.sqlite3` (IDs, evidence/feature/checkpoint),
`pair_selection.jsonl` (bucket/feature bands/raw rank/priority), `bucket_summary.json`,
`progress.json`, `hybrid_retrievals.jsonl` và handoff v1 chuẩn: `candidate_pairs.jsonl`,
`pair_bundles.jsonl`, `retrieval_hits.jsonl`. Không đưa bucket vào schema gán nhãn;
`label=null`, `label_status="unlabeled"`.

```powershell
uv run --locked emlab inspect-handoff `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --run-dir data/experiments/catalog_hybrid_bucketed_v2/hybrid-bucketed-100k-v2
```

Chỉ dùng run hoàn chỉnh sau khi preflight báo `PASS`. Bucket là sampling metadata,
không phải nhãn match/non-match. Không dùng held-out gold để chọn bucket/threshold.

**Lưu ý quota/cap đã hiệu chỉnh:** Snapshot hiện có 8.217 query, sau giới hạn 20
query/company còn 6.597 query. Cap 10 pair/record chỉ cho tối đa 65.970 pair vì
mỗi selected pair chứa ít nhất một query record: không thể đạt 100k. Vì vậy
config chạy được đặt `max_selected_pairs_per_record=20` (giữ cap query=30,
exact cluster=50, company pair=200). Luồng preflight chặn config không khả thi
trước khi retrieval; cap 20 vẫn chưa đảm bảo quota từng bucket sẽ đủ. Đây là
thay đổi có chủ đích so với bản plan cap 10, không nới cap âm thầm lúc chạy.
