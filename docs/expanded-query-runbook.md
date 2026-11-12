# Tạo lại bộ query lớn hơn và dùng với Hybrid Bucketed v2

Bộ query mới được chọn từ toàn bộ catalog trong snapshot đã publish. Mỗi query là
một record có sẵn; bước này không encode embedding. Hybrid index hiện tại tiếp tục
được sử dụng nguyên trạng. Snapshot, SQLite catalog và bộ query cũ giữ bất biến.

Code và các lệnh dưới đây được chuẩn bị để bạn tự chạy. Kiểm thử implementation
chỉ dùng catalog giả; chưa tạo bộ query hay candidate run trên dữ liệu thật.

## 1. Tham số mặc định

| Thành phần | Config mới | Giá trị |
|---|---|---|
| Bộ query | `configs/experiments/catalog_queries_50k_v1.json` | 50.000 record khác nhau |
| Giới hạn company | Config query và candidate | Tối đa 20 query/company |
| Ngân sách candidate run | `configs/experiments/catalog_hybrid_bucketed_candidates_100k_queries50k_v2.json` | Tối đa 50.000 query |
| Số query thực sự phải xử lý | `minimum_processed_queries` | Ít nhất 15.000 |
| Pair cuối cùng | `selected_pair_target` | Đúng 100.000, đủ mọi quota bucket |
| Pair/query và pair/record | `caps` của config candidate mới | Tối đa 10 |

`max_queries` là trần; `minimum_processed_queries` là sàn. Chỉ tăng trần không đảm bảo
pipeline sẽ xử lý nhiều query hơn. Config mới chờ ít nhất 15.000 query trước khi
thử hoàn tất selection, kể cả khi raw pool đã đủ 400k từ trước.

400k là **raw pool tối thiểu**, không phải giới hạn kích thước. Với 15.000 query và
top-250, có thể thu được tới 3,75 triệu directed hits trước khi dedupe; SQLite pool
có thể lớn hơn đáng kể so với run dùng ít query. Số query đã xử lý cũng không đồng
nghĩa với số query đóng góp pair cuối cùng: selection còn phụ thuộc bucket và caps.
Nếu còn thiếu quota và xử lý hết 50.000 query, trần tương ứng là 12,5 triệu directed hits.

## 2. Cách chọn query

- Quét catalog read-only, giữ tối đa 20 record/company theo SHA256 của seed, entity
  ID và record SHA; không dùng nhãn, giá, tên hàng hay kết quả LLM để chọn.
- Trong mỗi stratum theo quy mô company, ưu tiên query thứ nhất của các company
  trước query thứ hai, rồi tiếp tục các lượt sau.
- Luân phiên qua 5 stratum. Khi một stratum hết record hợp lệ, các stratum còn lại
  tiếp tục cấp query đến đủ target; không ép quota bằng nhau khiến strata nhỏ bị lặp.
- `query_selection.jsonl` lưu vị trí mới; `query_lineage.jsonl` lưu source position
  và record SHA gốc. Không sao chép tên hàng hoặc company ID vào hai file này.
- Nếu tổng capacity sau company cap nhỏ hơn target, build fail và không publish.

## 3. Chuẩn bị đường dẫn

Chạy PowerShell tại thư mục repo. Đổi các biến nếu dữ liệu nằm ở vị trí khác.

```powershell
uv sync --locked --group semantic

$Snapshot = 'data/baseline/real_catalog_v0_published'
$Index = 'data/indexes/catalog_hybrid_v1'
$QuerySet = 'data/query_sets/catalog_queries_50k_v1'
$Experiments = 'data/experiments'
$RunId = 'hybrid-bucketed-100k-queries50k-v2'
$Run = Join-Path $Experiments "catalog_hybrid_bucketed_v2/$RunId"
```

Dùng đúng snapshot đã pin trong hybrid index. Không sửa `query_selection.jsonl`
hoặc bảng `queries` bên trong snapshot cũ; SHA của snapshot đang ràng buộc với index.

## 4. Build và kiểm tra bộ query mới

```powershell
uv run --locked emlab build-catalog-queries `
  --snapshot-dir $Snapshot `
  --output $QuerySet `
  --config configs/experiments/catalog_queries_50k_v1.json

uv run --locked emlab inspect-catalog-queries `
  --snapshot-dir $Snapshot `
  --query-set-dir $QuerySet
```

Build hiển thị tiến trình quét catalog trong terminal tương tác. Inspect trả aggregate
`status=PASS`, tổng query, số company được phủ (`companies_with_queries`),
số query mỗi stratum và capacity sau company cap.

```text
<QuerySet>/
  manifest.json
  query_selection.jsonl
  query_lineage.jsonl
```

Manifest pin snapshot SHA, config, seed, code SHA và digest từng artifact. Cùng source,
config và code tạo cùng query order/digest. Không ghi đè output đã tồn tại.

Build query dùng thư mục `<QuerySet>.partial` và publish atomically. Bước quét query
không hỗ trợ resume: nếu bị ngắt/thất bại, kiểm tra aggregate `failure.json` nếu có,
chọn output path mới và chạy lại. Không sửa SHA để ép dùng artifact dở dang.

## 5. Ghép cặp với query mới

Sau khi inspect query set thành công, bạn có thể tự chạy:

```powershell
uv run --locked --group semantic emlab build-hybrid-candidates `
  --snapshot-dir $Snapshot `
  --index-dir $Index `
  --query-set-dir $QuerySet `
  --experiments-root $Experiments `
  --run-id $RunId `
  --config configs/experiments/catalog_hybrid_bucketed_candidates_100k_queries50k_v2.json `
  --attribute-rules configs/annotation/attribute_rules.v1.json `
  --domain-config configs/domains/material_goods.json
```

Cần truyền **cả** `--query-set-dir` và config candidate mới. CLI mặc định vẫn giữ config
v2 cũ để các lệnh cũ hoạt động như trước; config v1 không nhận query set bên ngoài.

Pipeline chỉ publish khi đã xử lý ít nhất 15.000 query, raw pool đủ minimum, mọi quota
bucket đủ và đúng 100k unique pairs. Hết 50k query mà thiếu bucket thì fail, không backfill.
Query set/source/index/config/rules/code mismatch sẽ chặn resume trước retrieval.

## 6. Pause/resume candidate run

Thử dừng sau 100 query trong invocation hiện tại:

```powershell
uv run --locked --group semantic emlab build-hybrid-candidates `
  --snapshot-dir $Snapshot `
  --index-dir $Index `
  --query-set-dir $QuerySet `
  --experiments-root $Experiments `
  --run-id $RunId `
  --config configs/experiments/catalog_hybrid_bucketed_candidates_100k_queries50k_v2.json `
  --attribute-rules configs/annotation/attribute_rules.v1.json `
  --domain-config configs/domains/material_goods.json `
  --stop-after-queries 100
```

Exit code `2` là pause có chủ đích. Để tiếp tục, chạy nguyên lệnh trên, bỏ
`--stop-after-queries 100` và thêm `--resume`. Giữ nguyên query set và mọi config/path.
Pause giữa batch vẫn cho cùng kết quả như fresh build nếu source/config không đổi.

Theo dõi `$Run.partial/progress.json` và `bucket_summary.json` nếu có. Candidate run
giữ `candidate_pool.sqlite3`; không xóa file này để giải phóng dung lượng lúc resume.

## 7. Kiểm tra handoff

```powershell
uv run --locked emlab inspect-handoff `
  --snapshot-dir $Snapshot `
  --run-dir $Run
```

Run hoàn chỉnh lưu bản sao đã pin của query set tại `query_set_manifest.json`,
`source_query_selection.jsonl`, `source_query_lineage.jsonl`. Inspect xác minh query
và source lineage từ các file này, kể cả khi query không nằm trong bộ query baseline.
Không cần chỉ lại đường dẫn query set khi inspect một run đã hoàn chỉnh.

`candidate_pair.v1`, `pair_bundle.v1`, `label=null`, `label_status=unlabeled` giữ nguyên.
Bucket là metadata chọn mẫu; phase gán nhãn LLM/agent thực hiện sau.

## 8. Đổi quy mô

Tạo config file mới và output/run ID mới khi đổi tham số:

- Đổi số record query bằng `query_target` trong config query; `queries_per_company`
  quyết định capacity. Inspect báo capacity để kiểm tra target có khả thi.
- `max_queries` của candidate không được vượt số query đã publish. Có thể đặt thấp
  hơn để dùng một phần bộ query mới; pipeline giữ source position trong provenance.
- Đổi sàn query thực sự xử lý bằng `minimum_processed_queries`, không vượt
  `max_queries` và số query còn lại sau company cap của candidate run.
- Đổi số pair bằng `selected_pair_target` và tổng `bucket_targets` tương ứng.
  Preflight kiểm tra trần pair theo query/record caps; đủ trần vẫn chưa đảm bảo đủ
  từng bucket trên dữ liệu thật.

Index không cần rebuild cho các thay đổi trên. Không dùng held-out gold để chọn
seed, target, thresholds hoặc checkpoint.
