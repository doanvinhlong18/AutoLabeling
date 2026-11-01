# Mở rộng candidate pool ≥30k — không gọi model

## Thiết kế và phạm vi

Run `candidate_expansion_run.v1` mở rộng query từ catalog immutable đã có và dùng
chỉ mục lexical đã khóa. Không dựng lại raw/normalization/index, không sửa pilot
100 queries, không nới ngầm contract `catalog_lexical_experiment.v1`.

Config `configs/experiments/catalog_expansion_30k.json`: thêm tối đa 1.200 queries,
tối đa 300 queries mới/tầng quy mô công ty; cap 10 queries/công ty gồm query cũ.
Các công ty đã có >10 query cũ được giữ nguyên nhưng không thêm query. Chọn từ
catalog selection_hash đã khóa rồi seed/hash theo tầng; đây là thiết kế candidate
generation, không phải lấy mẫu xác suất đại diện corpus.

Giữ và tái dùng kết quả 100 queries cũ; query mới dùng cùng BM25 hai kênh/RRF
top-50, chỉ cross-company. Output mới giữ `candidate_pair.v1` và `pair_bundle.v1`,
nhưng có snapshot/pair IDs mới. Dùng record refs/unordered identities để nối
reservation với pool cũ, không join theo tên hoặc mặc định pair IDs giữ nguyên.

SQLite checkpoint từng query; resume phải khớp source/config/code/selection.
Source scope/hash và raw names/unit/evidence được giữ nguyên. Manifest chỉ được
publish khi đủ minimum_unique_pairs=30.000 và independent checker PASS; thiếu
số lượng không padding hoặc tự hạ ngưỡng. Không suy nhãn từ similarity.

## Kiểm chứng

Independent checker kiểm source/index manifest pin và source snapshot, artifact
digests, replay query selection, query/candidate scope, dedupe/directed ranks,
pair IDs/hashes, bundle evidence đối chiếu catalog và retrieval_hits/counts.
Pool profile kiểm unordered uniqueness, components và record binding. Đây là
integrity của candidate generation; không xác thực matching quality hay gold.

Tests dùng fabricated catalog: mở rộng vượt prior query selection, source giữ
nguyên, pause/resume giống fresh run, drift config bị chặn, insufficient capacity,
tamper và CLI pin/error privacy. Không copy dữ liệu thật vào Git.

## Chạy và kiểm lại

```powershell
uv run --locked emlab build-expanded-pool `
  --snapshot-dir data/baseline/catalog_handoff_pilot_v1 `
  --index-run data/experiments/catalog_lexical_v2/handoff-pilot-v1 `
  --output data/experiments/catalog_expansion_v1/<fresh-run>
```

Gián đoạn thì dùng cùng arguments và `--resume` khi code/config/source chưa đổi.
Theo dõi aggregate `progress.json` trong `<fresh-run>.partial`. Partial không phải
complete pool. Kiểm lại complete run bằng `--verify --manifest-sha256 <trusted-pin>`.
Không dùng lệnh report lexical v2/handoff v1 trực tiếp cho manifest expansion mới;
dùng checker mới để không giả source query selection cũ đã chứa queries mới.

## Kết quả local 29/10/2026

Run: `data/experiments/catalog_expansion_v1/pool-30k-2026-10-29`.
Manifest SHA-256:
`de5bd7f0db71e0cc30ff08a4d9d47483ef634c98cc759d57f58bbfb630344df7`.

| Chỉ tiêu | Quan sát |
|---|---:|
| Query cũ / query mới | 100 / 1.200 |
| Directed hits | 63.756 |
| Unique unordered pairs | 63.655 |
| Query không có hit | 6 |
| Unique records / scopes | 57.910 / 5.789 |
| Components theo candidate graph | 803 |
| Component lớn nhất | 4.159 records, khoảng 7,18% |
| API calls / gold labels | 0 / 0 |

Đối chiếu unordered identities giữ đủ 4.801 cặp pilot cũ, thêm 58.854 cặp mới.

Independent verification PASS trước publication. Đây là pool chưa nhãn, không
phải 63.655 non_match, match hoặc gold. Quota ≥30k tính trên unique candidates.
5 focused tests cho expansion/CLI PASS; full workspace tests ghi ở nghiệm thu
workset 10k cùng đợt. Ruff check/format và diff check PASS.

## Chuẩn bị 10k sau mở rộng

Đo lại graph trên pool mới, thêm exact lexical grouping bảo thủ và giữ record refs
từ reservations cũ + mẫu reference 300 vào development. Draft split cũ của pilot
không phải final split; pool mới có group hashes mới và cần replay riêng.
Sampling phải lưu inclusion probability `n_h/N_h` theo purpose/stratum.
10k ở bước này là candidate workset, chưa phải 10k resolved human-reviewed pairs.
