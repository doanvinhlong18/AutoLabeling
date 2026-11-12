# Cơ chế ghép cặp ứng viên — Hybrid Semantic v1

Tài liệu mô tả candidate generation **trước gán nhãn**. Output giữ nguyên
`candidate_pair.v1` và `pair_bundle.v1`; pipeline này không gán hoặc suy đoán nhãn.

## Luồng tổng quát

```
baseline_snapshot.v1 (catalog.sqlite3 + query_selection.jsonl, pin SHA-256)
        │
        ├── BM25 FTS5: giữ dấu + bỏ dấu
        └── E5 passage embedding → USearch HNSW cosine i8
                       │
                       ▼
query theo published position order
        │
        ├── BM25 top-50 mỗi channel
        ├── semantic ANN, lọc self/same-company, top-50
        └── RRF Σ 1/(60 + rank) → top-50
                       │
                       ▼
dedupe A→B/B→A → candidate_pair.v1 + pair_bundle.v1 (unlabeled)
```

## Index dùng lại

- `build-hybrid-index` build toàn catalog một lần: `lexical.sqlite3`,
  `semantic.usearch`, model ONNX đã pin, lock, progress và manifest.
- Semantic model: `intfloat/multilingual-e5-small`, revision
  `614241f622f53c4eeff9890bdc4f31cfecc418b3`, ONNX dynamic int8 AVX2,
  384 chiều, input `passage: <semantic_text>`.
- ANN key là SQLite `rowid`. Builder yêu cầu rowid dense, snapshot bất biến và
  kiểm tra catalog SHA trước/sau build.
- Build checkpoint mỗi 100.000 records; `.partial` hỗ trợ pause/resume.

## Retrieval hybrid

1. Query lexical view qua FTS5 `accent_preserving` và `accent_folded`.
2. Encode `query: <semantic_text>` rồi search ANN 200 hits.
3. Loại query record và mọi record cùng `scope_id`. Nếu chưa đủ 50 candidate,
   tăng 400 → 800 → 1.600 → 3.200 hits.
4. Hợp nhất ba danh sách bằng Reciprocal Rank Fusion. Score xuất ra là âm của
   RRF và giữ `score_direction=lower_is_better` để tương thích handoff hiện tại.
5. `dedupe_pairs` chuẩn hóa `left_entity_id < right_entity_id`, gộp tối đa hai
   chiều provenance và cấm same-company lần nữa ở contract.

## Scale số lượng pair

Hybrid index không đổi khi cần nhiều hoặc ít pair. Candidate run đọc query theo
thứ tự đã khóa trong `query_selection.jsonl`, xử lý từng batch và dừng sau batch
đầu tiên đạt `minimum_unique_pairs`.

Config mặc định 100k:

- `minimum_unique_pairs=100000`
- `max_queries=3000`
- `query_batch_size=100`
- `output_k=50`

Do dừng theo batch, output dự kiến từ 100.000 đến dưới 105.000 unique pairs.
Muốn đổi quy mô, tạo config version mới và đổi target/max query; không rebuild
semantic index.

## Bất biến handoff

- `CandidatePair.schema_version = candidate_pair.v1`
- `PairBundle.schema_version = pair_bundle.v1`
- `label = null`, `label_status = unlabeled`
- self-pair và same-company pair bị cấm ở retrieval, dedupe và validator
- CLI/error chỉ xuất aggregate, không in raw rows, tên hàng hay company ID

## Hybrid Bucketed v2

Query có thể lấy từ baseline hoặc query set versioned bên ngoài qua `--query-set-dir`.
`build-catalog-queries` chọn lại từ toàn catalog, cân bằng company trong từng stratum,
luân phiên 5 strata và lưu source lineage. Candidate config hỗ trợ
`minimum_processed_queries` để bảo đảm xử lý nhiều query trước khi hoàn tất selection.
Xem [hướng dẫn mở rộng query](expanded-query-runbook.md).

Mặc định CLI mới dùng `catalog_hybrid_bucketed_candidates.v2` với index v1 đang có:
không rebuild lexical/semantic index. V2 truy xuất top-250/query, gom raw pool ít nhất
400k unordered pairs, gán feature quan sát được và chọn đúng 100k pair bằng quota/cap.
Query luân phiên theo 5 stratum, tối đa 20 query/company. SQLite checkpoint và
`pair_selection.jsonl` lưu rank/evidence, bucket, hash; không lưu raw names trong pool.
`exact_signature_control` không phải nhãn MATCH. Mọi bucket vẫn là pair unlabeled.
Nếu thiếu bucket, run fail dù tổng pair đủ; v1 top-RRF chỉ còn dùng bằng config v1 rõ ràng.
Lệnh và resume/inspect: `docs/semantic-retrieval-plan.md`.
