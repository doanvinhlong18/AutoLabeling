# Hướng dẫn từng file dữ liệu và kết quả baseline v0

Kiểm kê ngày **21/10/2026**, UTC+7. Run được nghiệm thu ngày **20/10/2026**.
Tài liệu đối chiếu tên file, dung lượng, schema và code sinh artifact; không chứa
raw records hay IDs doanh nghiệp và không chạy lại full QA/hash toàn dataset.

## 1. Kết quả chính được lưu ở đâu?

**Chỉ dùng snapshot đã publish tại:**

```text
D:\Work\EntityMatchingLab\data\baseline\real_catalog_v0_published\
```

Ba file kết quả cần quan tâm nhất:

1. **`pair_bundles.jsonl`**: 80.345 cặp kèm tên hai bên, đơn vị đáng tin cậy,
   quality flags, evidence và nguồn retrieval. Đây là file thuận tiện nhất khi
   muốn xây bước review/gán nhãn sau này, nhưng chưa phải UI hay gold dataset.
2. **`candidate_pairs.jsonl`**: cùng 80.345 cặp, dạng gọn chỉ giữ IDs/version,
   scope, retrieval provenance và trạng thái nhãn; không nhúng toàn bộ record hai bên.
3. **`retrieval_hits.jsonl`**: 80.437 kết quả có hướng, để xem query nào tìm ra
   target nào, hạng bao nhiêu và điểm BM25 bao nhiêu, trước khi gộp cặp trùng hướng.

Nếu chỉ muốn xem số liệu tổng quan, đọc **`run_summary.json`** và
**`dataset_qa.json`**; không cần mở các JSONL vài GB.

**Tất cả pairs hiện chưa nhãn.** Điểm BM25 không phải xác suất match; không có
precision/recall hay model đã huấn luyện trong các file này.

## 2. Phân biệt ba thư mục data hiện có

```text
D:\My Space\Work\crawl-data\data\
└── 20261019T111505Z_df67065c\           Nguồn clone: 4 file, khoảng 1,824 GB

D:\Work\EntityMatchingLab\data\baseline\
├── real_catalog_v0_published\          Snapshot dùng chính thức: 26 file, khoảng 8,899 GB
└── real_catalog_v0.partial\            Attempt cũ thất bại: 26 file, khoảng 8,899 GB
```

| Thư mục | Vai trò | Có dùng downstream không? |
|---|---|---|
| `20261019T111505Z_df67065c` | Bản clone/export catalog đầu vào; được giữ bất biến | Dùng làm nguồn cho pipeline, không phải output matching |
| `real_catalog_v0_published` | Snapshot đã QA, rename thành công và được verifier độc lập kiểm tra | **Có**, đây là bộ kết quả baseline hiện tại |
| `real_catalog_v0.partial` | Attempt cũ bị lỗi format metadata rồi bị PyCharm giữ file khi rename; giữ lại để audit | **Không**, kể cả khi có `manifest.json` ghi complete |

Hai thư mục baseline không phải hai tập kết quả nghiên cứu độc lập. Snapshot mới
được tạo từ bản sao checkpoint đã kiểm tra, giữ nguyên source/code/config/policy,
rồi chạy lại QA/export/publication để tránh khóa file của attempt cũ. Không chạy
lại 8.217 queries và không đóng PyCharm. Có gần hai bản dữ liệu nên dung lượng
baseline hiện khoảng **17,798 GB**.

Dung lượng dưới đây dùng đơn vị thập phân: 1 kB = 1.000 bytes,
1 MB = 1.000.000 bytes, 1 GB = 1.000.000.000 bytes. Các số làm tròn chỉ để dễ đọc.

## 3. Vì sao sinh nhiều file và file lớn?

Pipeline hiện tách **nguồn**, **corpus/index**, **context/quality/evidence**,
**query/checkpoint**, **kết quả** và **QA/hash/config** thành các artifact riêng.
Mục đích là có thể tái lập, truy nguồn, kiểm tra lỗi và resume mà không trộn dữ liệu
gốc với dữ liệu suy ra. Không phải file nào cũng là một bộ kết quả matching mới.

Điểm quan trọng: **index và sidecars được tạo cho toàn bộ 2.224.014 records hợp lệ**,
không chỉ 8.217 queries pilot. JSONL lặp lại khóa/version để từng dòng có thể đối
chiếu độc lập, còn SQLite giữ dữ liệu và index phục vụ lookup/retrieval. Vì vậy có
sự lặp thông tin có chủ đích giữa SQLite và JSONL, đổi lại là khả năng audit.

Phần lớn dung lượng của snapshot nằm ở:

| Artifact lớn | Dung lượng gần đúng | Nguyên nhân |
|---|---:|---|
| `catalog.sqlite3` | 4,02 GB | Corpus đầy đủ, các index thông thường và FTS5 |
| `record_evidence.jsonl` | 2,01 GB | Evidence có provenance/version cho từng record toàn corpus |
| `catalog_context.jsonl` | 919,24 MB | Context và các danh sách lookup/quy cách của toàn corpus |
| `normalized_views.jsonl` | 763,66 MB | Hai view tên chuẩn hóa kèm entity ID và record hash |
| `record_quality.jsonl` | 568,26 MB | Quality flags và điều kiện sử dụng evidence cho từng record |
| `catalog_disposition.jsonl` | 268,00 MB | Ledger đối soát từng record accepted |

Ba file kết quả trực tiếp chỉ khoảng **332,18 MB** cộng lại. Snapshot hoàn chỉnh có
26 file, tổng **8.899.223.783 bytes**. Attempt cũ có **8.899.223.643 bytes**; chênh
lệch nhỏ ở lịch sử benchmark, không phải một corpus khác.

## 4. Chi tiết 4 file nguồn

Các file trong mục này nằm ở:

```text
D:\My Space\Work\crawl-data\data\20261019T111505Z_df67065c\
```

| File | Dung lượng | Nội dung và mục đích |
|---|---:|---|
| `clone.sqlite3` | 719,96 MB | Bản export local của các bảng catalog/lookup trong phạm vi clone. Có dữ liệu nguồn như tên/mã hàng, đơn vị, nhóm, quy cách, đơn vị chuyển đổi và các cột đã clone. Không phải backup toàn bộ SQL Server; pipeline chỉ mở nguồn ở chế độ read-only. |
| `entities.jsonl` | 1,10 GB | 2.224.014 canonical entities accepted. Mỗi dòng có `entity_id`, `source_id`, `source_row_id`, `scope_id`, `raw.name`, `raw.unit_name`, provenance; `identity_id=null`, `normalized=null`, `attributes={}`. Tên/đơn vị gốc chưa được normalize ở bước export. Đây là input entity, chưa phải danh sách pairs. |
| `quarantine.jsonl` | 3,25 MB | 21.183 dòng bị cách ly. Lưu vị trí/ID dòng nguồn, `status=quarantined` và `reason_codes`, không phải bản đầy đủ của raw row. Run này có 21.177 trường hợp thiếu unit reference và 6 thiếu tên. Không tự sửa hoặc đưa lại vào corpus. |
| `manifest.json` | 18,80 kB | Manifest **nguồn**, schema `clone.v1`: trạng thái clone, thời gian, scope/filter, bảng đã export, số input/accepted/quarantine, cảnh báo, SHA-256/bytes của các artifact nguồn. Dùng để xác nhận clone complete và đối soát `accepted + quarantined = 2.245.197`. |

Run này không có `tax_rows.json` hay `invoice_headers.json`: không bật export hóa đơn.
Tổng bốn file nguồn là **1.824.069.325 bytes**.

## 5. Chi tiết 26 file trong snapshot published

Tất cả file dưới đây nằm trong `real_catalog_v0_published`. Attempt cũ `.partial`
có cùng 26 tên file; không cần đọc hai bản như hai bộ kết quả khác nhau.

### 5.1. Kết quả matching ứng viên: 3 file

| File | Dung lượng | Nội dung và khi nào dùng |
|---|---:|---|
| `pair_bundles.jsonl` | 243,27 MB | 80.345 dòng. Mỗi bundle có `schema_version`, `pair`, `left`, `right`. `pair` chứa cặp và provenance; mỗi bên chứa `entity_id`, `record_sha256`, `name`, `trusted_unit_name`, `quality_flags`, `evidence`. Dùng khi cần xem đầy đủ hai bên và cơ sở dữ liệu trước bước review. |
| `candidate_pairs.jsonl` | 71,90 MB | 80.345 cặp không hướng đã deduplicate, mỗi cặp có `pair_id`, `snapshot_id`, `task`, `policy_version`, IDs và scope hai bên, record hashes, danh sách `retrieval`, `label=null`, `label_status=unlabeled`. Không nhúng tên/raw record đầy đủ; cần join bằng IDs nếu không dùng bundle. |
| `retrieval_hits.jsonl` | 17,01 MB | 80.437 hits có hướng. Trường: `query_position`, `query_entity_id`, `target_entity_id`, `rank`, `score`, `score_direction=lower_is_better`. Một cặp có thể được tìm thấy ở cả hai hướng, nên số hits lớn hơn số pairs. Không có hit thì không có dòng tương ứng trong file này. |

### 5.2. Corpus, chuẩn hóa và evidence: 6 file

| File | Dung lượng | Nội dung và khi nào dùng |
|---|---:|---|
| `catalog.sqlite3` | 4,02 GB | DB chuẩn bị cho retrieval, khác với `clone.sqlite3` nguồn. Bảng `records` giữ 2.224.014 record gồm IDs/scope, tên và đơn vị gốc, đơn vị đáng tin, tên chuẩn hóa, record hash, vị trí nguồn, flags/evidence và selection hash. `scopes` giữ quy mô/stratum công ty; `queries` giữ pilot đã chọn; `names` và các bảng nội bộ `names_*` phục vụ FTS5. Dùng để lookup và tìm kiếm, không sửa trực tiếp. |
| `catalog_context.jsonl` | 919,24 MB | Một dòng/entity: schema/version, entity/record/source IDs, unit/category references, `internal_code`, `is_active`, `material_goods_type`, `convert_units`, `specifications`. Các quan hệ một-nhiều được giữ thành danh sách để không nhân record khi join. Context không tự trở thành thuộc tính identity hay nhãn match. |
| `catalog_disposition.jsonl` | 268,00 MB | Một dòng cho mỗi entity accepted: `entity_id`, `source_row_position`, `status=accepted`, `reason_codes=[]`. Ledger chứng minh accepted record đã được đi qua ingest. Không phải bản sao của `quarantine.jsonl` và không chứa toàn bộ 2.245.197 raw rows. |
| `normalized_views.jsonl` | 763,66 MB | Một dòng/entity gồm schema, entity ID, record hash, `normalizer_version`, `semantic_text`, `lexical_key`. Semantic view là NFC + gom khoảng trắng; lexical view thêm casefold và NFC. Giữ dấu/chữ số, không sửa raw. Trong SQLite, trường tương ứng lexical được đặt tên `lexical`. |
| `record_quality.jsonl` | 568,26 MB | Một dòng/entity: schema, entity ID, record hash, `flags`, `eligible_for_name_retrieval`, `eligible_for_unit_evidence`. Cảnh báo như unit thiếu/khác owner hoặc category/convert-unit không đáng tin. Eligible cho retrieval không có nghĩa đã xác nhận business identity đúng. |
| `record_evidence.jsonl` | 2,01 GB | Một dòng/entity với danh sách evidence cho tên và đơn vị. Mỗi evidence giữ ID/version, field/value/status, bảng/cột/dòng nguồn và span nếu có. Tên có span `[0, len(raw_name))`; unit không đáng tin không được đưa thành giá trị evidence tin cậy. Đây là observed evidence, chưa phải brand/model/size do model trích xuất. |

Năm sidecars JSONL ở nhóm này đều theo population accepted 2.224.014 entities.
`record_evidence.jsonl` có hai evidence items trong mỗi dòng, không phải hai dòng
JSONL/entity. Khi đối chiếu các sidecars, join theo `entity_id` và record version;
không dựa vào vị trí dòng để thay thế khóa định danh.

### 5.3. Query pilot và checkpoint retrieval: 3 file

| File | Dung lượng | Nội dung và khi nào dùng |
|---|---:|---|
| `query_selection.jsonl` | 1,37 MB | 8.217 dòng chọn entity làm query. Mỗi dòng có `position` bắt đầu từ 0, `entity_id`, `stratum`, `selection_sha256`. Đây là metadata chọn mẫu, không chứa sẵn tên hay chuỗi FTS. Pipeline tra tên/scope trong `catalog.sqlite3`; hash không phải similarity score. |
| `query_manifest.json` | 134 B | Tổng số queries, seed 42, số queries theo stratum và `selection_version`. Dùng kiểm tra quy mô/cấu hình chọn mẫu, không phải danh sách chi tiết từng query. 8.217 là quota thực tế đã chọn, không phải run thiếu so với trần 10.000. |
| `retrieval.sqlite3` | 17,44 MB | Checkpoint mutable khi run đang chạy, sau publish được hash như artifact khác. Bảng `query_results` giữ `position`, `entity_id`, `status` (`hits`/`abstain`), `hit_count` cho đủ 8.217 queries; bảng `hits` giữ 80.437 kết quả với query/target IDs, rank, score. Commit mỗi 100 queries để resume. File này giữ cả queries không có hit, khác với `retrieval_hits.jsonl`. |

Retrieval hiện chỉ dùng tên sản phẩm, tìm BM25 top-10 khác công ty; unit/category
không tham gia tính điểm. Chuỗi FTS được tạo khi chạy từ tên lexical, không được
lưu thành một file query text riêng.

### 5.4. Source/config/policy locks và ingest: 5 file

| File | Dung lượng | Nội dung và khi nào dùng |
|---|---:|---|
| `source_lock.json` | 807 B | Khóa nguồn đã dùng: run/source/namespace, isolation, counts accepted/quarantine và hash/bytes của source manifest cùng các file nguồn. Dùng kiểm tra pipeline đang resume đúng bản dữ liệu, không phải output pairs. |
| `baseline_config.json` | 307 B | Bản cấu hình thực tế của run: adapter catalog, scope cross-company, BM25 name-only, top-10, tokenizer giữ dấu, seed 42, trần queries/quota/company/stratum, batch/checkpoint size. Đây là bản ghi cấu hình đã khóa, không phải file để chỉnh tham số cho run kế tiếp. |
| `policy_status.json` | 184 B | Policy identity matching, mức sellable-SKU, phiên bản, trạng thái provisional và `mode=retrieval_only`. Ghi rõ run này chưa phê duyệt quyết định nhãn/gold. |
| `ingest_manifest.json` | 785 B | Kết quả ingest: schema, accepted/counts, source file digests, source manifest hash, code/config hashes. Dùng đối soát input với corpus accepted; không chứa từng raw record. |
| `prepared.json` | 3,68 kB | Checkpoint seal sau khi chuẩn bị corpus/index/sidecars/query xong. Có `fingerprint` của source/config/policy/code, `snapshot_id`, thời gian chuẩn bị, RAM đỉnh và hash/bytes của artifact đã chuẩn bị. Resume phải kiểm đúng các lock này; không sửa expected hashes để bỏ qua drift. |

### 5.5. Profile, QA, trạng thái và manifest: 9 file

| File | Dung lượng | Nội dung và khi nào dùng |
|---|---:|---|
| `profile.json` | 1,16 kB | Thống kê corpus: raw/eligible counts, quy mô công ty, flags, loại/trạng thái hàng, độ dài tên, khả năng parse extraAttributes, collisions tên và query selection. Collision tên không phải nhãn match. Dùng phân tích tổng quan chất lượng/phân bố đầu vào. |
| `profile.md` | 1,70 kB | Bản Markdown để người đọc xem cùng nội dung aggregate profile. Không phải dataset khác, không chứa danh sách hàng hóa. |
| `lookup_report.json` | 223 B | Tổng hợp số record mang các quality flags về unit/category/convert-unit và mẫu số eligible. Flags có thể chồng nhau, không cộng các nhóm để suy ra số record lỗi duy nhất. |
| `dataset_qa.json` | 349 B | Kết quả gate QA: số record đã validate, source integrity, raw mutations, broken evidence refs, số hits/pairs, same-company pairs, duplicate keys và `status=pass`. Đây là kiểm tra tính toàn vẹn/kỹ thuật, không phải báo cáo accuracy/precision/recall. |
| `run_summary.json` | 373 B | Counts tổng quan: queries/hits/pairs/no-hit, unlabeled/purpose, thời gian chuẩn bị và phiên chạy hiện tại, RAM đỉnh, artifact bytes tại thời điểm đo. `artifact_bytes` được đo trước khi ghi summary/manifest cuối nên có thể nhỏ hơn tổng dung lượng thư mục. |
| `progress.json` | 140 B | Trạng thái mới nhất của riêng retrieval: completed/total queries, session queries/seconds và RAM đỉnh. Sau resume để publish, `session_queries=0` là bình thường vì queries đã chạy đủ. `status=retrieved` không phải trạng thái cuối của toàn snapshot. |
| `benchmarks.jsonl` | 796 B | Lịch sử số queries/thời gian/RAM của từng lần chạy retrieval, không phải benchmark chất lượng matching. Run này có 5 events, số queries mới lần lượt 100/900/7.217/0/0. Có lưu ý định dạng riêng ở mục 7; không sửa file đã publish. |
| `failure.json` | 163 B | Bản ghi sanitized của attempt lỗi trước: thời gian, loại exception và thông báo không lộ raw/credentials. Trong snapshot này nó là lịch sử PermissionError khi rename, được giữ/hash sau resume thành công; sự hiện diện của file không có nghĩa snapshot published hiện tại thất bại. |
| `manifest.json` | 4,33 kB | Manifest **snapshot**, schema `baseline_snapshot.v1`: `status=complete`, snapshot ID, thời gian tạo, source/config/policy/code fingerprint, summary và hash/bytes của **25 artifact còn lại**. Đây là điểm vào để kiểm tính toàn vẹn publication; manifest không tự hash chính nó. Khác với manifest của nguồn clone ở mục 4. |

## 6. Khóa nào dùng để nối các file?

| Khóa/trường | Ý nghĩa và cách sử dụng |
|---|---|
| `entity_id` | ID của catalog record chuẩn hóa danh tính nguồn; nối query, corpus, sidecars và hai bên của pair. Không phải ID một cụm sản phẩm đã xác nhận giống nhau. |
| `source_row_id` | ID record ở bảng MaterialGoods nguồn, không thay thế tùy tiện bằng `entity_id`. |
| `scope_id` | CompanyID, dùng làm provenance và loại target cùng công ty; không phải bằng chứng hai sản phẩm giống/khác nhau. |
| `source_row_position` / `source_position` | Vị trí quét catalog nguồn, có thể có khoảng trống do quarantine; không phải line number sau khi lọc `entities.jsonl`. |
| `record_sha256` | Hash nội dung canonical entity để pin record version/evidence; khác SHA-256 của toàn file trong manifest. |
| `position` / `query_position` | Thứ tự query pilot bắt đầu từ 0. Nối `query_selection`, `query_results` và hits. |
| `query_entity_id`, `target_entity_id` | Hai vai trò có hướng của một hit. A tìm ra B và B tìm ra A có thể được gộp thành một candidate pair. |
| `pair_id`, `snapshot_id` | Khóa cặp và khóa snapshot chứa cặp; không phải nhãn sản phẩm hay identity cluster. |

Luồng đọc dữ liệu thường dùng:

```text
query_selection.jsonl.entity_id
    → catalog.sqlite3.records
    → retrieval_hits.jsonl / retrieval.sqlite3
    → candidate_pairs.jsonl
    → pair_bundles.jsonl (đã nhúng hai bên + evidence)
```

## 7. Các trạng thái dễ hiểu nhầm

1. **`.partial` là attempt/workspace, không phải output complete.** Attempt cũ có
   thể chứa đầy đủ pairs, QA pass và manifest ghi complete nhưng rename bị Windows
   chặn. Chỉ bộ published đã nghiệm thu mới được dùng downstream.
2. **`failure.json` trong published là lịch sử lỗi.** Trạng thái cuối của bộ hiện tại
   là manifest complete, rename đã thành công và verifier đã pass. Không xóa file
   failure để làm thư mục "trông sạch hơn" vì nó cũng được hash.
3. **`progress.status=retrieved` chỉ nói retrieval xong.** Nó không tự xác nhận đã QA
   hay publish. Ngược lại, nó không phủ định snapshot complete sau publication.
4. **`no-hit`/`abstain` không phải nhãn negative.** Có 96 query không có hit; chưa thể
   suy ra corpus chắc chắn không có sản phẩm tương ứng.
5. **JSONL dữ liệu dùng một object mỗi dòng.** Riêng `benchmarks.jsonl` của run này
   có 5 JSON objects trên 19 dòng: hai events cũ từng bị format nhiều dòng, các events
   sau được append. Vì vậy file lịch sử này không còn strict một object/dòng; cần
   đọc như chuỗi JSON objects bằng parser phù hợp, không mặc định `json.loads(line)`.
   Không chỉnh lại snapshot chỉ để format benchmark. Counts chi tiết đã có trong
   [báo cáo kết quả](catalog-baseline-results.md) và [audit](https://github.com/doanvinhlong18/AutoLabeling/blob/6dc08413ecd78888ea37a0332e04ff57f1d8ec97/CHECKPOINTS.md).

## 8. File audit nằm ngoài data

| Vị trí tương đối từ root EntityMatchingLab | Vai trò |
|---|---|
| `CHECKPOINTS.md` | Audit CP00–CP08, commands, expected/observed, lỗi, recovery, nghiệm thu và giới hạn; không chứa raw record. |
| `docs/catalog-baseline-results.md` | Báo cáo số liệu, runtime, QA, các sự cố đã xử lý; dễ đọc hơn xem từng metadata JSON. |
| `artifacts/real_catalog_v0.verification.json` | Kết quả verifier độc lập đã pass ngày 20/10/2026: hash 25 artifacts, source/code locks, DB/counts/quotas, mọi pair/bundle và 5 truy vấn reference SQL. Không phải kiểm chứng precision/recall. |
| `artifacts/verify_real_catalog_snapshot.py` | Helper cục bộ read-only tạo báo cáo verifier; không phải model hay dữ liệu đầu vào. |
| `artifacts/real_build_100.*`, `real_build_1000.*`, `real_build_full.*` | Stdout/stderr/exit code của các mốc retrieval; full retrieval đã xong nhưng attempt publication ban đầu bị chặn. |
| `artifacts/real_publish_resume.*`, `real_publish_copy.*`, `real_catalog_v0.verify.*` | Logs của các lần retry publication và verify; một số file lưu helper PID. Lần copy/publish cuối và verify trả exit 0. |
| `artifacts/format_drift_*/` | Bản sao metadata trước recovery và báo cáo before/after hash. Giữ để giải thích phục hồi byte chính xác, không phải dataset matching thứ ba. |

## 9. Có thể xóa bớt không?

- **Không xóa/sửa/format riêng file trong snapshot published.** Nó hash cả index,
  sidecars, metadata và lịch sử attempt; bỏ một file sẽ làm snapshot không còn đúng
  manifest. Không thêm README ngay trong thư mục này; tài liệu được đặt ở `docs/`.
- **Không sửa nguồn clone hoặc quarantine** để giảm dung lượng hay làm sạch dữ liệu
  trong cùng run. Recovery dữ liệu nghiệp vụ phải là run riêng có đối soát.
- **Attempt `.partial` cũ là phần trùng dung lượng lớn nhất**, gần 8,90 GB. Có thể
  xem xét dọn cả attempt theo quyết định retention riêng sau khi xác nhận published,
  nguồn và audit cần giữ; không xóa riêng vài file của một snapshot đang dùng. Cần
  đóng handle PyCharm liên quan trước khi thao tác, không tự đóng ứng dụng người dùng.
- Nếu cần một gói bàn giao nhẹ chỉ chứa pairs/bundles, phải xuất sang thư mục mới với
  manifest/phạm vi kiểm tra riêng; không cắt bớt published rồi coi đó vẫn là full run.
- Mở DB bằng read-only và đọc JSONL theo stream; tránh mở file vài GB trong IDE hoặc
  dùng formatter hàng loạt. Metadata thay đổi chỉ một khoảng trắng cũng đổi byte hash.
- Git-ignore không thay access control/encryption/retention. Không đưa raw names,
  scope/IDs hoặc bundle doanh nghiệp lên Git, dịch vụ web/LLM chưa được phê duyệt.

**Tác vụ tài liệu này không xóa, sửa, di chuyển hay tái sinh file data nào.**
Hướng dẫn pipeline: [catalog-baseline.md](catalog-baseline.md).
