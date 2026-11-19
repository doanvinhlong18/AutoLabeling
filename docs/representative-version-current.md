# Danh mục VTHH đại diện v2: vector mới và đặc trưng chọn mẫu

Đây là phiên bản đang triển khai trên `feature/longdv/cluster`, không phải danh mục vật tư đã xác nhận. Cluster, đầu vào trùng và khoảng cách vector không phải nhãn cùng vật tư. Kết quả chỉ phục vụ giảm số query và giữ đa dạng trước lookup/gán nhãn.

## Input và ràng buộc

- Snapshot `baseline_snapshot.v1` đã publish: `catalog.sqlite3` bảng `records`, với `rowid`, `entity_id`, `source_row_id`, `scope_id`, `raw_name`, `trusted_unit_name`, `record_sha256`, `selection_hash`. Raw không bị sửa. `scope_id` phải có; `trusted_unit_name` là chứng cứ unit đã được baseline chấp nhận, thiếu unit được giữ là `NULL`.
- Hybrid index đã publish dùng để **xác minh cùng snapshot**, lấy model local và (nếu bật pilot retrieval) lookup toàn cục. **Không dùng vector `semantic.usearch` cũ để cluster v2**. Model lấy từ `index_dir/semantic_model` qua `SentenceEncoder` và kiểm chứng manifest, revision và artifact.
- Domain policy `identity_matching`, config `representative_catalog.v2`, seed, budget B và run ID mới. `configs/experiments/representatives_v2.json` mặc định `max_records=500000`, `budget=50000`, `cluster_count=128`, `fit_sample_size=8192`, `retrieval_queries=0`. Vì B có thể lớn hơn input mẫu, kết quả khi đó là tối đa U input duy nhất, không cố tạo thêm bản ghi.
- `max_records` lấy đầu vào theo `selection_hash,entity_id`; đây là mẫu xác định, không đại diện chắc chắn cho toàn bộ 2,224,014 bản ghi. Không dùng held-out gold để chọn trọng số.

## Các bước thực tế

1. **Preflight đọc-only:** đối chiếu checksum snapshot/index, liên kết index với snapshot, policy/scope và số dòng. Cấu hình, model manifest, policy và SHA-256 của code lõi được khóa vào checkpoint để resume. Không xuất raw rows trong lỗi CLI.
2. **Chuẩn hóa và gom input:** NFC, casefold, gộp khoảng trắng; giữ dấu, số, ký tự mã và dấu phân cách. `input_key = SHA256([normalization_version, representation_version, matching_scope, scope_id, normalized_name, normalized_trusted_unit])`. Khác với v1, `semantic_text` cũ **không nằm trong key**: tên khác hoa/thường cùng unit/scope được gom. `sources` giữ mọi entity/source-row ID và hash; tên rỗng/sai kiểu được đếm, ID lặp hoặc scope thiếu làm run lỗi.
3. **Build vector float32 mới:** với mỗi `normalized_name` duy nhất (cache có thể dùng chung giữa scope/unit khi tên giống nhau), gọi model local `encode_passages` với prefix `passage: `, giới hạn `max_sequence_length=128`; kiểm tra dimension, giá trị hữu hạn, norm rồi chuẩn hóa L2. Lưu float32 + checksum trong SQLite; không lượng tử hóa i8, không gọi API trả phí. Cache key gồm model manifest/revision/config, normalization/representation và chính text được encode. Encode theo batch, checkpoint vector theo batch. Cache hiện chỉ nằm trong một run; không chia sẻ giữa run.
4. **Tín hiệu độc lập với embedding:** từ tên lấy token (giữ `-`/`.`/`/` trong token), word bigram, số, các cặp số–đơn vị nhận biết được bằng regex (chẳng hạn `0.5 mm`, `500 ml`), token nghi là mã (chữ và số như `AB-120`), độ dài và số token. Từ catalog lấy `trusted_unit_name`; từ gom input lấy `duplicate_count`. Regex và unit list là heuristic, không phải NER hoặc chuyển đổi đơn vị nghiệp vụ. Unit ngoài danh sách vẫn có thể xuất hiện ở trường trusted unit riêng.
5. **Cluster rộng:** lấy tối đa `fit_sample_size` vector theo priority có seed, khởi tạo tâm từ mẫu, lặp gán tâm bằng cosine và chuẩn hóa tâm trung bình; sau đó gán U input theo batch bằng `argmax(vectors @ centers.T)`. Đây là thuật toán centroid trên mẫu, **không phải sklearn MiniBatchKMeans**. Cluster rỗng không có quota. Khoảng cách là `max(0,1-cosine)`; không tạo ma trận N×N.
6. **Phân bổ ngân sách:** `B_effective=min(B,U)`. Nếu B đủ cho K cluster không rỗng, cấp trước 1 suất/cluster, phần còn lại phân theo `size^size_exponent × (dispersion_floor + min(mean_distance,1))^dispersion_exponent`, làm tròn phần dư và giới hạn capacity. Nếu B<K, lấy mẫu cluster có trọng số, không hoàn lại, theo seed; cluster nhỏ vẫn có cơ hội. Những trường hợp không được đại diện được báo rõ.
7. **Chọn nhiều đại diện:** suất đầu là bản ghi thật gần tâm, có phạt mềm tên quá ngắn/quá dài. Các suất sau tối đa hóa khoảng cách **nhỏ nhất đến tập đã chọn**, cộng trọng số cosine, Jaccard token, bigram, số/số–đơn vị, mã và trusted unit; trừ phạt outlier và thiếu độ đầy đủ, cộng bonus tần suất có chặn `count/(count+10)`. Candidate pool lấy vùng gần tâm, theo priority và một phần xa tâm; thiếu quota thì nạp tiếp theo batch. Không chọn lại `input_key`; điểm ngoại lệ không bị loại cứng. Trọng số/ngưỡng trong config v2 đều là giả định ban đầu, chưa được hiệu chỉnh bằng gold.
8. **Coverage và thử retrieval:** mẫu cố định theo seed được so với tập đại diện **toàn cục** theo block; báo p50/p90/p99 cosine distance và tỷ lệ bao phủ token/bigram/số/số–đơn vị/mã/unit. Đây là proxy, không phải accuracy/recall. Nếu `retrieval_queries>0`, đại diện được truy vấn bằng **global hybrid index cũ**, không khóa trong cluster; lọc self/cùng scope, khử trùng cặp vô hướng và đếm entity được chạm tới. Đây chỉ là pilot aggregate, chưa xuất cặp cho gán nhãn.

## Output

`data/representatives/runs/<run-id>.partial/` chứa checkpoint; chỉ đổi tên thành `<run-id>/` sau khi đối soát B và viết manifest. Các file:

| File | Schema/nội dung |
| --- | --- |
| `representatives.jsonl` | `representative.v2`: `representative_id`, `source_id` (entity ID), `scope_id`, `input_key`, `raw_name`, `normalized_name`, `trusted_unit_name`, `cluster_id`, `selection_reason`, `selection_rank`, `duplicate_count`, `run_id`, `snapshot_id`, `label_status=unlabeled`. |
| `lineage.sqlite3` | `inputs` (input key, bản ghi nguồn đầu tiên, name/unit, signals, duplicate count), `sources` (toàn bộ source identity/hash), `vectors` (fresh normalized float32 + checksum), `assignments`, `selected`, `state`. Assignment không phải nhãn. |
| `clusters.jsonl` | Cluster không rỗng: ID, size, dispersion, requested/selected quota. |
| `config.json`, `metrics.json` | Config đầy đủ; số lượng/loại bỏ, thời gian/throughput từng stage, cache hit/miss/model batches, coverage và pilot retrieval. Các run mới ghi sampled peak RAM (process RSS), peak dung lượng thư mục run và mức free disk thấp nhất; run cũ vẫn giữ `null`. |
| `manifest.json` | `representative_run.v2`, snapshot, model/index binding, policy/config/code hashes và checksums của năm artifact cốt lõi. |
| `checkpoint.json`, `embedding_cache.sqlite3` | Khóa resume và cache local; không phải artifact lõi được manifest checksum. |

Raw name và identity nằm trong artifact cục bộ; không commit output business vào Git. Khi đọc output, dùng `verify_run(run_dir)` trước rồi `representative_query_ids(run_dir)` để lấy entity IDs đưa sang retrieval. Truy vấn bằng index cũ vẫn dùng biểu diễn của index cũ; vector mới v2 chỉ dùng cho cluster/chọn đại diện, **chưa thay thế global retrieval index**.

## Cách chạy

```powershell
uv sync --locked --group semantic
uv run --locked --group semantic emlab preflight-representatives `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --index-dir data/indexes/catalog_hybrid_v1 `
  --config configs/experiments/representatives_v2.json
uv run --locked --group semantic emlab build-representatives `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --index-dir data/indexes/catalog_hybrid_v1 `
  --config configs/experiments/representatives_v2.json `
  --run-id my-v2-run
```

Mặc định chỉ có tối đa 1.000 dòng đầu vào, không chạy retrieval. Dùng run ID khác cho lần mới. Nếu bị ngắt, giữ nguyên snapshot/index/config/policy/code và chạy cùng lệnh với `--resume`; không dùng checkpoint v1 cho v2. Kiểm tra: `uv run --locked pytest tests/test_representatives.py`, `uv run --locked pytest`, `uv run --locked ruff check .`.

## Giới hạn chưa chứng minh

Chưa đo peak RSS, disk/cost/throughput ở 2 triệu bản ghi, chất lượng recall matching, tỉ lệ tên bị model cắt ở giới hạn 128 token, lợi ích cache giữa các run, hoặc so sánh trực tiếp với vector i8 cũ trên cùng mẫu đánh giá. Vector tên mới vẫn không mang trusted unit vào text embedding; **unit là tín hiệu riêng khi gom/chọn**, tránh ngầm trộn hai ngữ cảnh mà chưa kiểm chứng. Nên làm pilot lớn hơn và đối chiếu coverage theo số/mã/unit trước khi bỏ giới hạn `max_records`.