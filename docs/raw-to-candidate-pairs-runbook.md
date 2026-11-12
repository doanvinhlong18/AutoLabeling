# Hướng dẫn chạy full pipeline từ raw data đến candidate pairs

Tài liệu này hướng dẫn chạy toàn bộ pipeline:

```text
raw crawl/export
    ↓
baseline snapshot đã khóa SHA và QA
    ↓
prepared semantic model
    ↓
full-catalog hybrid index
    ↓
unlabeled candidate pairs
    ↓
handoff preflight PASS
```

Pipeline dừng tại candidate pairs. Tài liệu này **không chạy gán nhãn, review, training,
evaluation bằng gold hoặc serving**.

## 1. Input và output của run

Raw input hiện tại:

```text
D:\My Space\Work\crawl-data\data\20261019T111505Z_df67065c
```

Raw folder phải giữ bất biến và gồm các source artifact như `manifest.json`,
`entities.jsonl`, `clone.sqlite3` và `quarantine.jsonl`.

Run mới nên đặt dưới một root riêng trong `artifacts/`. Không dùng lại hoặc ghi đè
snapshot hiện có trong `data/baseline/`.

> `build-baseline` hiện từ chối output nằm trong project `data/`. Vì vậy tài liệu này
> dùng `artifacts/` cho toàn bộ run mới.

Mở PowerShell tại repository root:

```powershell
Set-Location D:\Work\EntityMatchingLab

$Raw = 'D:\My Space\Work\crawl-data\data\20261019T111505Z_df67065c'
$RunRoot = 'artifacts\raw-to-pairs-20261110'
$Baseline = Join-Path $RunRoot 'baseline-v1'
$Model = Join-Path $RunRoot 'multilingual-e5-small-avx2'
$Index = Join-Path $RunRoot 'hybrid-index-v1'
$Experiments = Join-Path $RunRoot 'experiments'
$RunId = 'hybrid-100k-v1' # Legacy v1 example below; v2 uses a separate run ID.
$CandidateRun = Join-Path $Experiments "catalog_hybrid_semantic_v1\$RunId"
```

Đổi hậu tố ngày/version khi chạy lại. Mỗi run phải dùng `$RunRoot` mới để không trộn
artifact của các lần chạy.

## 2. Cài dependency

```powershell
uv sync --locked --group semantic --group dev
```

Kiểm tra CLI:

```powershell
uv run --locked emlab --help
```

Không tiếp tục nếu dependency lock hoặc CLI import thất bại.

## 3. Preflight raw source

Kiểm tra source path và bốn file chính mà không đọc/in raw rows:

```powershell
Get-Item `
  (Join-Path $Raw 'manifest.json'), `
  (Join-Path $Raw 'entities.jsonl'), `
  (Join-Path $Raw 'clone.sqlite3'), `
  (Join-Path $Raw 'quarantine.jsonl')
```

Chạy full read-only source validation:

```powershell
uv run --locked emlab inspect-catalog `
  --dataset-dir $Raw
```

`inspect-catalog` quét toàn bộ entity source, kiểm tra schema, identity, duplicate,
source positions, manifest reconciliation và quarantine. CLI chỉ trả aggregate.

Chỉ tiếp tục khi lệnh trả exit code `0`. Không sửa source để bỏ qua lỗi validation.

## 4. Build baseline snapshot từ raw

Baseline là bước chuyển raw source thành snapshot ổn định mà các pipeline retrieval sử
dụng. Nó không gán nhãn và không suy diễn match từ độ giống tên.

Baseline thực hiện:

1. khóa source bằng SHA-256 và byte count;
2. ingest accepted records, đối soát quarantine;
3. tạo `catalog.sqlite3` và record identity ổn định;
4. tạo semantic/lexical views, context, quality flags và evidence;
5. tạo `query_selection.jsonl` theo seed/quota đã version;
6. chạy lexical baseline v0 cho pilot queries;
7. export pairs/bundles baseline, chạy QA và publish snapshot atomically.

### 4.1 Chạy baseline hoàn chỉnh

```powershell
uv run --locked emlab build-baseline `
  --dataset-dir $Raw `
  --output $Baseline `
  --config configs/baselines/catalog_v0.json `
  --domain-config configs/domains/material_goods.json
```

Trong lúc chạy, dữ liệu nằm tại:

```text
<Baseline>.partial
```

Chỉ khi source integrity, retrieval, pair export và QA đều đạt thì `.partial` mới được
rename thành `$Baseline`.

### 4.2 Theo dõi baseline từ PowerShell khác

```powershell
Set-Location D:\Work\EntityMatchingLab
$Baseline = 'artifacts\raw-to-pairs-20261110\baseline-v1'

uv run --locked emlab watch-baseline `
  --output $Baseline
```

Kiểm tra một lần rồi thoát:

```powershell
uv run --locked emlab watch-baseline `
  --output $Baseline `
  --once
```

### 4.3 Chạy baseline theo checkpoint có chủ đích

Nếu không muốn chạy retrieval baseline trong một phiên, có thể dừng tại progress
boundary. Khác với hybrid index, `--stop-after-queries` của baseline là **mốc progress
tuyệt đối**, không phải số query cộng thêm của invocation hiện tại.

Chạy đến query 100:

```powershell
uv run --locked emlab build-baseline `
  --dataset-dir $Raw `
  --output $Baseline `
  --config configs/baselines/catalog_v0.json `
  --domain-config configs/domains/material_goods.json `
  --stop-after-queries 100
```

Chạy tiếp đến query 1.000:

```powershell
uv run --locked emlab build-baseline `
  --dataset-dir $Raw `
  --output $Baseline `
  --config configs/baselines/catalog_v0.json `
  --domain-config configs/domains/material_goods.json `
  --resume `
  --stop-after-queries 1000
```

Hoàn tất phần còn lại:

```powershell
uv run --locked emlab build-baseline `
  --dataset-dir $Raw `
  --output $Baseline `
  --config configs/baselines/catalog_v0.json `
  --domain-config configs/domains/material_goods.json `
  --resume
```

Exit code `2` tại checkpoint là pause có chủ đích, không phải failure.

Resume chỉ hợp lệ khi raw source, config, domain policy, code và prepared artifact hash
không thay đổi. Không format hoặc chỉnh sửa JSON/JSONL/SQLite trong `.partial`.

## 5. Kiểm tra baseline đã publish

```powershell
uv run --locked emlab watch-baseline `
  --output $Baseline `
  --once
```

Kiểm tra manifest aggregate:

```powershell
$BaselineManifest = Get-Content `
  (Join-Path $Baseline 'manifest.json') `
  -Raw | ConvertFrom-Json

$BaselineManifest | Select-Object `
  schema_version, `
  status, `
  snapshot_id, `
  summary
```

Điều kiện bắt buộc:

- `schema_version = baseline_snapshot.v1`;
- `status = complete`;
- có `snapshot_id`;
- có `catalog.sqlite3`, `query_selection.jsonl` và `manifest.json`;
- `dataset_qa.json` có `status = pass` và được khóa hash trong manifest;
- source lock/fingerprint trong manifest khớp raw source;
- thư mục không có hậu tố `.partial`.

Hybrid pipeline chỉ dùng các phần sau của baseline:

- `catalog.sqlite3`;
- `query_selection.jsonl`;
- `manifest.json` và source locks.

Các `candidate_pairs.jsonl`, `pair_bundles.jsonl` và `retrieval_hits.jsonl` do baseline
lexical v0 sinh ra **không phải đầu vào của semantic retrieval**. Chúng là kết quả lịch
sử/audit của baseline.

## 6. Chuẩn bị semantic model local

Bước này là bước duy nhất cần kết nối mạng. Lệnh tải đúng model revision đã pin, export
ONNX dynamic int8 AVX2, probe dimension và publish model artifact.

```powershell
uv run --locked --group semantic emlab prepare-semantic-model `
  --output $Model `
  --config configs/experiments/catalog_hybrid_index_v1.json
```

Điều kiện hoàn tất:

- CLI trả `status = complete`;
- model ID là `intfloat/multilingual-e5-small`;
- revision là `614241f622f53c4eeff9890bdc4f31cfecc418b3`;
- dimension là `384`;
- có `manifest.json` và `model/onnx/model_qint8_avx2.onnx`.

Model preparation không hỗ trợ resume. Nếu bị ngắt, kiểm tra artifact `.partial` và dùng
output path mới hoặc xử lý attempt cũ trước khi chạy lại.

## 7. Build reusable hybrid index

Hybrid index được build một lần trên toàn bộ baseline catalog:

- BM25 giữ dấu;
- BM25 bỏ dấu;
- semantic E5 passage embeddings;
- USearch HNSW cosine với vector `i8`.

```powershell
uv run --locked --group semantic emlab build-hybrid-index `
  --snapshot-dir $Baseline `
  --model-dir $Model `
  --output $Index `
  --config configs/experiments/catalog_hybrid_index_v1.json
```

Artifact chính:

```text
<Index>/
├── lexical.sqlite3
├── semantic.usearch
├── semantic_model/
├── lock.json
├── progress.json
├── index_summary.json
└── manifest.json
```

Khi chạy trong terminal tương tác, lệnh hiển thị hai thanh tiến trình nối tiếp:
`Lexical [###...] completed/total records (%) | session MM:SS`, sau đó
`Semantic [###...] completed/total records (%) | session MM:SS`. Các thanh chỉ hiển thị
số đếm, không in dữ liệu record.
Nếu output bị redirect (không phải TTY), thanh tiến trình tự tắt; khi đó theo dõi
`progress.json` trong thư mục `.partial` (cập nhật theo checkpoint).

### 7.1 Pause/resume hybrid index

`--stop-after-records` là số record xử lý trong invocation hiện tại.

```powershell
uv run --locked --group semantic emlab build-hybrid-index `
  --snapshot-dir $Baseline `
  --model-dir $Model `
  --output $Index `
  --config configs/experiments/catalog_hybrid_index_v1.json `
  --stop-after-records 100000
```

Resume:

```powershell
uv run --locked --group semantic emlab build-hybrid-index `
  --snapshot-dir $Baseline `
  --model-dir $Model `
  --output $Index `
  --config configs/experiments/catalog_hybrid_index_v1.json `
  --resume
```

Không thay source snapshot, model, config hoặc code giữa hai lần chạy.

### 7.2 Inspect hybrid index

```powershell
uv run --locked --group semantic emlab inspect-hybrid-index `
  --index-dir $Index
```

Chỉ tiếp tục khi output trả:

- `status = complete`;
- record count khớp baseline catalog;
- dimension `384`;
- đúng model ID;
- source catalog SHA và manifest SHA hợp lệ.

## 8. Build khoảng 100k unlabeled candidate pairs

Config mặc định:

```text
minimum_unique_pairs = 100000
max_queries          = 3000
query_batch_size     = 100
per_channel_k        = 50
output_k             = 50
semantic hits        = 200 -> 400 -> 800 -> 1600 -> 3200
```

Retrieval cho mỗi query chạy độc lập trên ba channel, sau đó hợp nhất bằng RRF:

```text
BM25 giữ dấu ───────┐
BM25 bỏ dấu ────────┼── RRF ──> top-50
Semantic ANN ───────┘
```

Semantic không lấy lexical hits làm shortlist. Cả ba channel cùng search trên full
catalog, lọc self/same-company, rồi mới fusion.

Chạy candidate generation:

```powershell
uv run --locked --group semantic emlab build-hybrid-candidates `
  --snapshot-dir $Baseline `
  --index-dir $Index `
  --experiments-root $Experiments `
  --run-id $RunId `
  --config configs/experiments/catalog_hybrid_candidates_100k_v1.json `
  --domain-config configs/domains/material_goods.json
```

Pipeline đọc prefix của `query_selection.jsonl`, xử lý theo batch 100 query và dừng ở
batch đầu tiên đạt ít nhất 100k unique pairs.

Khi chạy trong terminal tương tác, lệnh hiển thị thanh tiến trình
`Retrieval [###...] completed/max_queries (%) | session MM:SS`. Số `unique_pairs`
chi tiết hơn nằm trong `progress.json` của thư mục `.partial`, cập nhật theo
từng query batch.

Nếu chạy hết `max_queries` mà chưa đạt target, run fail và không publish output hoàn
chỉnh. Không coi similarity hoặc repeated names là nhãn match.

### 8.1 Pause/resume candidate generation

Pause sau một số query trong invocation hiện tại:

```powershell
uv run --locked --group semantic emlab build-hybrid-candidates `
  --snapshot-dir $Baseline `
  --index-dir $Index `
  --experiments-root $Experiments `
  --run-id $RunId `
  --config configs/experiments/catalog_hybrid_candidates_100k_v1.json `
  --domain-config configs/domains/material_goods.json `
  --stop-after-queries 100
```

Resume:

```powershell
uv run --locked --group semantic emlab build-hybrid-candidates `
  --snapshot-dir $Baseline `
  --index-dir $Index `
  --experiments-root $Experiments `
  --run-id $RunId `
  --config configs/experiments/catalog_hybrid_candidates_100k_v1.json `
  --domain-config configs/domains/material_goods.json `
  --resume
```

Không đổi baseline, index, candidate config, policy hoặc code trước khi resume.

## 9. Inspect candidate handoff

Output hoàn chỉnh nằm tại `$CandidateRun`:

```text
<Experiments>/catalog_hybrid_semantic_v1/<RunId>/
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

Chạy read-only handoff preflight:

```powershell
uv run --locked emlab inspect-handoff `
  --snapshot-dir $Baseline `
  --run-dir $CandidateRun
```

Chỉ coi pipeline hoàn tất khi preflight trả:

- `status = PASS`;
- `same_company_pairs = 0`;
- `label_status = unlabeled`;
- unique pair count đạt target;
- source/run manifest SHA hợp lệ;
- pair, bundle và retrieval hit counts reconcile.

Đây là điểm dừng của tài liệu. Không gọi các command chuẩn bị labeling job, model labeler,
review import, gold build hoặc training.

## 10. Schema đầu ra cuối

`candidate_pairs.jsonl` giữ contract:

```text
schema_version = candidate_pair.v1
label          = null
label_status   = unlabeled
retrieval.method = bm25_dual_channel_semantic_rrf
```

`pair_bundles.jsonl` giữ contract `pair_bundle.v1` và chứa record/evidence tương ứng để
phase gán nhãn sử dụng sau này.

Invariant bắt buộc:

- không self-pair;
- không same-company pair;
- `left_entity_id < right_entity_id`;
- A→B/B→A được dedupe thành một unordered pair;
- không suy nhãn từ score, rank, semantic similarity hoặc repeated names.

## 11. Scale số lượng pair

Muốn đổi target pair, copy candidate config thành version mới:

```powershell
Copy-Item `
  configs/experiments/catalog_hybrid_candidates_100k_v1.json `
  configs/experiments/catalog_hybrid_candidates_custom_v1.json
```

Chỉnh:

- `minimum_unique_pairs`;
- `max_queries`;
- nếu cần, `query_batch_size`, `output_k` và `per_channel_k`.

Ràng buộc:

```text
minimum_unique_pairs <= max_queries * output_k
max_queries <= số dòng hợp lệ trong query_selection.jsonl
semantic_initial_hits >= per_channel_k
semantic_max_hits >= semantic_initial_hits
```

Số pair thực tế phụ thuộc:

- số query đã xử lý;
- số candidate hợp lệ mỗi query;
- self/same-company filtering;
- no-hit queries;
- overlap giữa các query;
- dedupe A→B/B→A.

Nếu chỉ đổi pair volume, không rebuild baseline, model hoặc hybrid index. Dùng candidate
config version mới và `run-id` mới.

Nếu query selection hiện tại không đủ lớn, phải tạo/version baseline snapshot mới hoặc
triển khai một query-selection phase mới; không tự ý thêm dòng vào snapshot đã publish.

## 12. Resume map

| Stage | Partial path | Có resume? | Điều kiện |
|---|---|---:|---|
| Inspect raw | Không tạo output | Không cần | Raw source hợp lệ |
| Build baseline | `<Baseline>.partial` | Có, sau khi `prepared.json` đã seal | Source/config/policy/code/artifact hash không đổi |
| Prepare model | `<Model>.partial` | Không | Dùng output fresh |
| Build hybrid index | `<Index>.partial` | Có | Source/model/config/code không đổi |
| Build candidates | `<CandidateRun>.partial` | Có | Source/index/config/policy/code không đổi |
| Inspect handoff | Read-only | Không cần | Run đã publish hoàn chỉnh |

Các build command trả exit code:

- `0`: hoàn tất;
- `1`: validation/build thất bại;
- `2`: pause có chủ đích, cần resume.

## 13. Không được làm

- Không sửa raw source, kể cả whitespace trong JSONL/manifest.
- Không ghi baseline output vào project `data/` bằng CLI hiện tại.
- Không overwrite complete output; dùng `$RunRoot`, output path hoặc `run-id` mới.
- Không format generated JSON/JSONL hoặc vacuum/rewrite generated SQLite.
- Không đổi expected SHA để ép resume.
- Không dùng baseline lexical pairs làm semantic input.
- Không dùng held-out gold để chọn rule, query budget, threshold hoặc model checkpoint.
- Không gửi product names, company identifiers hoặc business rows ra API bên ngoài.
- Không coi candidate pairs là match labels.

## 14. Checklist hoàn tất

- [ ] `inspect-catalog` pass trên raw source;
- [ ] baseline manifest có `schema_version=baseline_snapshot.v1` và `status=complete`;
- [ ] baseline source integrity và dataset QA pass;
- [ ] prepared semantic model có đúng revision và dimension 384;
- [ ] `inspect-hybrid-index` trả `status=complete`;
- [ ] hybrid index record count khớp baseline catalog;
- [ ] candidate run đạt `minimum_unique_pairs`;
- [ ] `inspect-handoff` trả `status=PASS`;
- [ ] `same_company_pairs=0`;
- [ ] `label_status=unlabeled`;
- [ ] lưu `$RunRoot`, config versions, run ID và manifest SHA vào nhật ký vận hành;
- [ ] chưa chạy bất kỳ phase gán nhãn nào.

## 15. Developer validation

Các test dùng fabricated fixtures, không dùng raw business data và không chạy full
production pipeline:

```powershell
uv run --locked --group semantic pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
```

Tài liệu chi tiết riêng cho semantic/index/candidate operation nằm tại
[`semantic-retrieval-plan.md`](semantic-retrieval-plan.md).

## Lộ trình v2 sau khi có baseline và hybrid index

Để thay bộ query baseline bằng bộ 50k query mới, tiếp tục với
[runbook mở rộng query](expanded-query-runbook.md). Bước này đọc lại catalog đã publish,
giữ nguyên raw data/snapshot/index và tạo query set riêng.

Các mục cũ phía trên minh họa v1 và vẫn chạy khi truyền config v1 tường minh. Với
run bucketed mới, giữ nguyên `$Baseline`, `$Index`, `$Experiments` đã chuẩn bị ở
các bước trên; **bỏ qua bước build index** nếu index đã publish/inspect thành công.

```powershell
$RunId = 'hybrid-bucketed-100k-v2'
$CandidateRun = Join-Path $Experiments "catalog_hybrid_bucketed_v2\$RunId"
uv run --locked --group semantic emlab build-hybrid-candidates `
  --snapshot-dir $Baseline `
  --index-dir $Index `
  --experiments-root $Experiments `
  --run-id $RunId `
  --config configs/experiments/catalog_hybrid_bucketed_candidates_100k_v2.json `
  --attribute-rules configs/annotation/attribute_rules.v1.json `
  --domain-config configs/domains/material_goods.json
uv run --locked emlab inspect-handoff --snapshot-dir $Baseline --run-dir $CandidateRun
```

Pause: thêm `--stop-after-queries 100`; resume: giữ nguyên mọi path/config và thêm
`--resume` (bỏ `--stop-after-queries`). Theo dõi aggregate trong `.partial/progress.json`
và `.partial/bucket_summary.json`. Nếu thiếu bucket dù raw pool đủ thì không publish;
tăng query budget hoặc thay quota bằng config/run ID mới, không ép resume với config mới.
Run v2 giữ pool SQLite và sidecar chọn pair, xuất đúng 100k pair chưa gán nhãn theo quota.
