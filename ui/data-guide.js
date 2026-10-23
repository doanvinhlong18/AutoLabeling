"use strict";

(function (root) {
  const core = typeof module !== "undefined" && module.exports ? require("./core.js") : root.EntityLab;
  const escape = core.escapeHtml;
  const entry = (role, data, row, fields, caution) => ({ role, data, row, fields, caution });
  const FILES = {
    "clone.sqlite3": entry("INPUT CHÍNH", "Bản clone các bảng catalog và lookup: VTHH, đơn vị, nhóm hàng, quy cách và đơn vị chuyển đổi. Đây là nguồn trước baseline, không phải database kết quả.", "Một hàng trong từng bảng nguồn.", "MaterialGoods, Unit, MaterialGoodsCategory, MaterialGoodsConvertUnit, MaterialGoodsSpecifications, EbOrganizationUnit", "Không phải backup toàn bộ hệ thống. Nguồn chỉ đọc; không tự sửa lookup sai owner hoặc bổ sung tenant thiếu."),
    "entities.jsonl": entry("INPUT CHÍNH", "Các VTHH accepted được biểu diễn dưới hợp đồng canonical entity. Giữ tên/đơn vị raw, identity của record, tenant scope và provenance.", "Một dòng JSONL = một entity accepted, chưa phải một cặp.", "entity_id, source_row_id, scope_id, raw.name, raw.unit_name, identity_id, provenance", "entity_id là định danh record, không khẳng định hai record cùng mặt hàng. identity_id chưa được gán; raw.unit_name chưa chắc đáng tin."),
    "quarantine.jsonl": entry("INPUT · ĐỐI SOÁT", "Ledger các dòng nguồn bị cách ly cùng mã lý do; dùng xem vì sao không được đưa vào corpus accepted.", "Một dòng = một disposition quarantined, không phải toàn bộ raw row.", "source_row_position, source_row_id, status, reason_codes", "Không phải negative pairs. Không tự đưa các dòng này lại vào corpus hoặc sửa raw input."),
    "manifest.json": entry("MANIFEST · NGUỒN / OUTPUT", "Cùng tên nhưng khác hợp đồng: clone.v1 mô tả nguồn clone; baseline_snapshot.v1 mô tả snapshot baseline cùng inventory/hash/summary.", "Một object metadata của nguồn hoặc publication.", "schema_version, status, files hoặc artifacts, counts/summary, SHA-256, bytes", "Phải đọc schema_version để phân biệt hai manifest; không suy vai trò từ tên file. complete không có nghĩa pairs match đúng; UI chưa rehash toàn dataset."),
    "pair_bundles.jsonl": entry("OUTPUT CHÍNH", "Các cặp ứng viên kèm đầy đủ hai bên: tên VTHH, đơn vị tin cậy, quality flags, evidence và provenance retrieval. Dễ đọc nhất để khảo sát/review sau này.", "Một dòng = một cặp không hướng và record A/B được nhúng.", "pair, left, right; name, trusted_unit_name, quality_flags, evidence", "Cùng danh sách cặp với candidate_pairs.jsonl, không phải dataset độc lập. label=null, label_status=unlabeled; không dùng như nhãn đúng để training."),
    "candidate_pairs.jsonl": entry("OUTPUT CHÍNH", "Danh sách cặp ứng viên gọn, giữ IDs/scope/hash hai bên và các chiều retrieval. UI join với catalog.sqlite3.records để hiện tên và evidence.", "Một dòng = một cặp A–B không hướng, đã gộp A→B/B→A nếu cả hai được tìm thấy.", "pair_id, left/right_entity_id, left/right_scope_id, left/right_record_sha256, retrieval, label_status", "Một VTHH có thể thuộc nhiều cặp; không phải ánh xạ 1–1 hoặc nhóm cùng identity. Không tự suy nhãn từ tên giống nhau hay BM25."),
    "retrieval_hits.jsonl": entry("OUTPUT CHÍNH", "Các kết quả tìm kiếm có hướng trước khi gộp cặp: query nào tìm thấy target nào, rank và điểm BM25.", "Một dòng = một hit query → target; một cặp có thể có hit ở cả hai chiều.", "query_position, query_entity_id, target_entity_id, rank, score, score_direction", "BM25 thấp hơn là tốt hơn trong run này, không phải xác suất match. Không có hit không có nghĩa non-match; số hits không phải số cặp unique."),
    "catalog.sqlite3": entry("CORPUS / INDEX", "Corpus accepted, tên/raw units/trusted units, evidence và SQLite FTS5 index dùng cho lookup/retrieval. Khác clone.sqlite3 là database nguồn.", "records: một hàng/entity; scopes: một hàng/tenant; queries: một hàng/query được chọn.", "records, scopes, queries, names và các bảng nội bộ names_*", "Chứa toàn corpus, không chỉ query pilot. Đây là artifact hỗ trợ, không phải output nhãn matching; không sửa trực tiếp hoặc coi names_* là dữ liệu nghiệp vụ mới."),
    "catalog_context.jsonl": entry("CONTEXT / EVIDENCE", "Context nguồn: mã nội bộ, trạng thái/loại VTHH, references unit/category, các đơn vị chuyển đổi và quy cách giữ thành danh sách.", "Một dòng/entity accepted, join bằng entity_id và record version.", "entity_id, record_sha256, source_row_id, unit_id, category_id, convert_units, specifications", "Quan hệ một-nhiều không được nhân thành nhiều entity. Context không tự trở thành thuộc tính identity hoặc nhãn match."),
    "catalog_disposition.jsonl": entry("ĐỐI SOÁT INGEST", "Ledger xác nhận từng entity accepted đã đi qua ingest.", "Một dòng/entity accepted; không gồm tất cả raw rows bị quarantine.", "entity_id, source_row_position, status, reason_codes", "accepted chỉ là disposition đầu vào, không phải đã được xác nhận matching đúng."),
    "normalized_views.jsonl": entry("VIEW PHỤ TRỢ", "Các view tên đã chuẩn hóa tối thiểu: semantic_text dùng NFC/gom khoảng trắng, lexical_key thêm casefold. Raw input không bị thay đổi.", "Một dòng/entity accepted.", "entity_id, record_sha256, normalizer_version, semantic_text, lexical_key", "Không phải embedding hoặc hiểu ngữ nghĩa sản phẩm; giữ dấu/chữ số. Tên giống sau chuẩn hóa vẫn chưa chứng minh cùng identity."),
    "record_quality.jsonl": entry("CONTEXT / EVIDENCE", "Quality flags và eligibility của evidence tên/đơn vị cho từng record.", "Một dòng/entity accepted.", "entity_id, record_sha256, flags, eligible_for_name_retrieval, eligible_for_unit_evidence", "Đủ điều kiện retrieval không có nghĩa đủ chất lượng matching. Flags không phải xác suất/nhãn; một record có thể có nhiều flags."),
    "record_evidence.jsonl": entry("CONTEXT / EVIDENCE", "Evidence quan sát cho tên và đơn vị tin cậy, giữ nguồn bảng/cột/dòng, trạng thái và record hash.", "Một dòng/entity; danh sách bên trong chứa các evidence items.", "entity_id, evidence[]; mỗi item có record_sha256, field, value, status, source_table, source_column", "observed/missing/untrusted nói về evidence nguồn, không xác nhận pair là match. Evidence phải đối soát đúng record version."),
    "query_selection.jsonl": entry("QUERY PILOT", "Các entity được chọn làm query theo chính sách sampling đã khóa, không phải toàn bộ corpus.", "Một dòng/query được chọn.", "position, entity_id, stratum, selection_sha256", "Không phải danh sách tên tìm kiếm hoặc train/test split. selection hash không phải similarity score."),
    "query_manifest.json": entry("QUERY PILOT", "Tổng hợp quy mô query, seed, phân bố strata và phiên bản chọn query.", "Một object aggregate sampling metadata.", "queries, seed, stratum_counts, selection_version", "Quota thực tế có thể thấp hơn trần cấu hình; đây không phải báo cáo precision/recall."),
    "retrieval.sqlite3": entry("CHECKPOINT RETRIEVAL", "Checkpoint của retrieval: query_results giữ cả query có/không có hit; hits giữ query/target, rank và score.", "query_results: một hàng/query; hits: một hàng/kết quả có hướng.", "query_results(position, entity_id, status, hit_count), hits(position, query_id, target_id, rank, score)", "Mutable khi run đang chạy; viewer chỉ đọc bản SQLite standalone ổn định. abstain/no-hit không phải nhãn negative."),
    "source_lock.json": entry("LOCK / PROVENANCE", "Fingerprint nguồn: run/source, namespace, counts và hash/bytes của source artifacts để đối soát đúng nguồn.", "Một object lock nguồn.", "source identity, counts, manifest/file digests", "Không chứa pairs; không sửa hashes để bỏ qua drift."),
    "baseline_config.json": entry("CONFIG ĐÃ KHÓA", "Cấu hình thực tế của run baseline: BM25 name-only, top-k, cross-company scope, tokenizer, seed/quota và checkpoint size.", "Một object cấu hình run.", "method, top_k, matching_scope, tokenizer, seed, max_queries, queries_per_company, queries_per_stratum", "Đây là bản cấu hình đã dùng, không phải nơi chỉnh run đã publish. Viewer không chạy phương pháp mới hoặc tuning tham số."),
    "policy_status.json": entry("POLICY / GIỚI HẠN", "Phiên bản và phạm vi policy identity matching; run hiện thuộc retrieval_only với policy provisional.", "Một object policy metadata.", "policy_version, domain, task_type, identity_level, provisional, mode", "Không có nghĩa đã phê duyệt quy tắc gán nhãn/gold. Không âm thầm suy identity theo tên hoặc tenant khác."),
    "ingest_manifest.json": entry("ĐỐI SOÁT INGEST", "Counts, source digests và fingerprint code/config khi ingest accepted corpus.", "Một object reconciliation metadata.", "schema, counts, source manifest/files, code/config hashes", "Đối soát corpus với input, không đánh giá pairs có đúng nghiệp vụ hay không."),
    "prepared.json": entry("CHECKPOINT / LOCK", "Seal sau bước chuẩn bị corpus/index/sidecars/query, giữ fingerprint và digests để resume đúng artifact.", "Một object checkpoint metadata.", "fingerprint, snapshot_id, artifact hashes/bytes, runtime metadata", "Không phải output matching; không sửa lock để resume một run bị drift."),
    "profile.json": entry("REPORT TỔNG QUAN", "Phân bố corpus/tenant, source dispositions, quality flags và các thống kê tên, loại/trạng thái hàng.", "Một object aggregate profile.", "eligible_records, eligible_companies, source_dispositions, scope_size_strata, quality flags", "Counts/collision tên không phải nhãn. Coverage và số lượng record không cho biết precision/recall matching."),
    "profile.md": entry("REPORT TỔNG QUAN", "Bản Markdown cho người đọc xem aggregate profile.", "Một tài liệu tổng hợp, không phải danh sách VTHH.", "Corpus counts, distributions, quality metadata", "Không phải dataset khác so với profile.json; không có accuracy matching."),
    "lookup_report.json": entry("REPORT CHẤT LƯỢNG NGUỒN", "Tổng hợp quality flags về unit/category/convert-unit trên population eligible; mẫu số lấy từ profile.eligible_records.", "Một object aggregate lookup quality.", "population, counts", "Flags có thể chồng nhau; không cộng thành số record lỗi duy nhất hoặc suy ra tỷ lệ pair sai."),
    "dataset_qa.json": entry("QA KỸ THUẬT", "Kết quả kiểm tra schema/counts, source integrity, raw mutations, references, duplicate/same-company pairs.", "Một object QA gate report.", "status, source_integrity, validated_records, raw_mutations, broken_evidence_references, pair counts", "QA PASS chỉ nói về kiểm tra tính toàn vẹn/kỹ thuật; KHÔNG xác nhận accuracy/precision/recall hoặc pair match đúng."),
    "run_summary.json": entry("REPORT TỔNG QUAN", "Counts queries/hits/pairs/no-hit, purpose/unlabeled và các số đo thời gian/bộ nhớ/dung lượng của run.", "Một object aggregate run summary.", "queries, directed_hits, unique_pairs, no_hit_queries, label_status, dataset_purpose", "Coverage không phải recall. Đừng dùng số cặp lớn hoặc thời gian chạy để kết luận chất lượng matching."),
    "progress.json": entry("TRẠNG THÁI RUN", "Tiến độ của retrieval: số query completed/total cùng thông tin phiên chạy.", "Một object trạng thái vận hành.", "completed, total, session queries/time", "Chạy xong không có nghĩa các cặp là đúng; đây không phải quality benchmark."),
    "benchmarks.jsonl": entry("LOG VẬN HÀNH", "Các sự kiện đo thời gian/tài nguyên của pipeline, không phải benchmark chất lượng matching.", "Log lịch sử; có thể chứa object pretty-printed nhiều dòng, không phải strict JSONL.", "Runtime events, timings, resource measurements", "Reader JSONL từng dòng có thể báo parse errors trên log này. Không rewrite lịch sử để sửa format; không suy accuracy từ runtime."),
    "failure.json": entry("AUDIT THẤT BẠI", "Thông tin lỗi của attempt/checkpoint lịch sử để audit.", "Một object mô tả trạng thái lỗi, không phải dữ liệu pair.", "Failure status and operational metadata", "Tên thư mục hoặc manifest complete không biến .partial thành publication hợp lệ; không dùng attempt lỗi làm corpus độc lập."),
  };
  const UNKNOWN = entry("CHƯA CÓ MÔ TẢ BASELINE", "File này chưa nằm trong từ điển artifacts của baseline v0; xem schema/nội dung thật theo quyền hiển thị.", "Phụ thuộc định dạng và hợp đồng của file.", "Không tự đoán cấu trúc/tenant còn thiếu.", "Mô tả file theo quy ước tên, không phải xác minh tự động về nội dung hoặc chất lượng.");
  const TABLES = {
    "catalog.sqlite3": {
      records: "Corpus accepted: một hàng/VTHH, gồm identity record, source ID, scope, tên/raw/trusted units, hash, flags/evidence và các view tên. Dùng lookup hai phía của cặp; không phải nhóm canonical identity.",
      scopes: "Một hàng/tenant, số records eligible và stratum quy mô. Đây là tenant scope, không phải nhóm các VTHH giống nhau.",
      queries: "Các entity được chọn làm query pilot cùng position/stratum/selection hash. Không phải mọi record đều làm query; đây không phải train/test split.",
      names: "Virtual FTS5 index trên tên lexical dùng để tìm BM25. Không phải bảng nghiệp vụ mới; các names_* là cấu trúc index nội bộ, viewer không đọc rows trực tiếp.",
    },
    "retrieval.sqlite3": {
      query_results: "Một hàng/query đã xử lý, kể cả query không có hit; status và hit_count là kết quả retrieval, không phải nhãn match/non-match.",
      hits: "Một hàng/query→target, giữ position/rank/score. Join query_id và target_id với catalog.sqlite3.records.entity_id để hiểu hai bên; BM25 không phải xác suất match.",
    },
    "clone.sqlite3": {
      MaterialGoods: "Các VTHH nguồn trong phạm vi clone: ID, CompanyID, tên/mã hàng và references unit/category. Giữ nguyên scope và record identity; không join theo tên trùng.",
      Unit: "Danh mục đơn vị nguồn và owner. Unit chỉ đáng tin khi reference tồn tại và owner hợp lệ với scope; raw unit không tự động là trusted evidence.",
      MaterialGoodsCategory: "References nhóm hàng/parent theo owner; cần kiểm tra chain/scope. Nhóm hàng không phải nhãn identity.",
      MaterialGoodsConvertUnit: "References đơn vị chuyển đổi của VTHH; quan hệ có thể một-nhiều, không được nhân số entity khi join.",
      MaterialGoodsSpecifications: "Quy cách nguồn của VTHH, giữ như evidence/context một-nhiều; không mặc định là định nghĩa identity đã được phê duyệt.",
      EbOrganizationUnit: "Metadata đơn vị tổ chức trong phạm vi clone; không tự default tenant thiếu hoặc gộp doanh nghiệp từ metadata này.",
    },
  };
  const EXAMPLE_IDS = ["11111111-1111-5111-8111-111111111111", "22222222-2222-5222-8222-222222222222"];
  const evidenceFields = [
    ["evidence_id", "string · bắt buộc", "Định danh evidence theo record/field/version.", "Provenance, không phải feature similarity."],
    ["record_sha256", "string · bắt buộc", "Hash canonical entity mà evidence mô tả.", "Phải trùng hash của record bên tương ứng."],
    ["field", "string · bắt buộc", "raw.name hoặc trusted_unit_name trong producer hiện tại.", "Phân biệt loại evidence trước khi dùng."],
    ["value", "string | null · bắt buộc", "Giá trị quan sát; null nếu missing/untrusted.", "Không điền giá trị đoán vào evidence thiếu."],
    ["status", "observed | missing | untrusted", "Độ tin cậy nguồn, không phải nhãn matching.", "Chỉ observed mới khẳng định value; trạng thái khác phải null."],
    ["source_table / source_column", "string · bắt buộc", "Bảng/cột nguồn, ví dụ MaterialGoods.MaterialGoodsName.", "Truy vết để review; không thay thế giá trị thuộc tính."],
    ["source_row_id", "string | null · bắt buộc", "Dòng nguồn của evidence, có thể là ID Unit thay vì ID VTHH.", "Không join tất cả evidence vào MaterialGoods theo cùng một ID."],
    ["start / end", "integer ≥ 0 | null · mặc định null", "Span [start, end) theo ký tự của chuỗi nguồn; hai đầu cùng có hoặc cùng null.", "start ≤ end; tên hiện có span, unit có thể không có."],
    ["extractor_version", "observed.v1 · mặc định", "Phiên bản tạo evidence quan sát.", "Chưa phải kết quả attribute extraction nâng cao."],
  ];
  const retrievalFields = [
    ["query_entity_id / target_entity_id", "string · bắt buộc", "Hai vai trò có hướng của hit.", "Join records.entity_id; không đảo chiều khi học retrieval."],
    ["rank", "integer · 1…top_k", "Thứ tự trong kết quả của riêng query.", "Không phải mức độ đúng của cặp."],
    ["score", "number · hữu hạn", "Điểm SQLite FTS5 BM25 tên VTHH.", "Thấp hơn tốt hơn; không là xác suất hay nhãn."],
    ["score_direction", "lower_is_better", "Quy ước chiều điểm của run này.", "Đọc cùng config; không so score như accuracy."],
  ];
  const pairFields = [
    ["schema_version", "candidate_pair.v1 · mặc định", "Phiên bản hợp đồng cặp.", "Đối chiếu schema trước khi ingest."],
    ["pair_id / snapshot_id", "string · bắt buộc", "ID cặp và snapshot chứa cặp.", "Khóa đối soát/version, không là identity sản phẩm."],
    ["task / policy_version", "identity_matching / string", "Task và policy provisional của run.", "Không tự biến thành business_mapping hay policy gán nhãn."],
    ["left_entity_id / right_entity_id", "string · bắt buộc", "Hai entity khác nhau, left_entity_id < right_entity_id theo thứ tự chuỗi.", "Cặp không hướng; mỗi entity có thể xuất hiện trong nhiều cặp."],
    ["left_scope_id / right_scope_id", "string · bắt buộc, khác nhau", "Tenant của từng bên; cross_company.", "Giữ scope; tenant khác nhau KHÔNG là nhãn non-match."],
    ["left_record_sha256 / right_record_sha256", "string · bắt buộc", "Pin phiên bản canonical record của từng bên.", "Phải đối soát với catalog, bundle và evidence."],
    ["retrieval", "array<object> · bắt buộc", "Các chiều đã tìm thấy A→B và/hoặc B→A, không phải danh sách cặp khác.", "Không đếm hai chiều thành hai nhãn độc lập."],
    ...prefixFields("retrieval[]", retrievalFields),
    ["retrieval[].method / retrieval[].k", "bm25_name_only / integer", "Method và top-k đã dùng, producer hiện xuất k=10.", "Đây là provenance baseline, không là prediction model."],
    ["label", "null · mặc định và duy nhất", "Chưa có ground truth cho cặp.", "Không đổi null thành 0 hay 1; không dùng làm target supervised."],
    ["label_status", "unlabeled · mặc định", "Trạng thái nhãn hiện tại.", "Candidate không mặc nhiên là positive."],
  ];
  const bundleRecordFields = [
    ["entity_id / record_sha256", "string · bắt buộc", "Khóa/version record nhúng.", "Phải trùng entity/hash trong pair tương ứng."],
    ["name", "string không rỗng", "Tên raw VTHH, không phải tên identity đã chuẩn hóa.", "Nội dung đầu vào tiềm năng, không là label."],
    ["trusted_unit_name", "string | null · bắt buộc", "Đơn vị chỉ được giữ khi lookup/owner hợp lệ.", "Giữ null và trạng thái evidence; không thay bằng raw unit lỗi."],
    ["quality_flags", "array<string> · bắt buộc", "Các cảnh báo chất lượng record, có thể rỗng.", "Không chuyển flags thành nhãn pair."],
    ["evidence", "array<SourceEvidence> · bắt buộc", "Evidence tên/đơn vị của đúng record version.", "Hash evidence phải bằng hash record."],
    ...prefixFields("evidence[]", evidenceFields),
  ];
  function prefixFields(prefix, fields) {
    return fields.map(([path, ...description]) => [path.split(" / ").map((part) => `${prefix}.${part}`).join(" / "), ...description]);
  }
  function sampleRecord(index) {
    const record = { entity_id: EXAMPLE_IDS[index], record_sha256: (index ? "b" : "a").repeat(64), name: `Vật tư minh họa ${index ? "B" : "A"} 10 mm`, trusted_unit_name: null, quality_flags: ["UNIT_NOT_PROVIDED"] };
    record.evidence = [
      { evidence_id: `fabricated-name-${index}`, record_sha256: record.record_sha256, field: "raw.name", value: record.name, status: "observed", source_table: "MaterialGoods", source_column: "MaterialGoodsName", source_row_id: `fabricated-row-${index}`, start: 0, end: record.name.length, extractor_version: "observed.v1" },
      { evidence_id: `fabricated-unit-${index}`, record_sha256: record.record_sha256, field: "trusted_unit_name", value: null, status: "missing", source_table: "Unit", source_column: "UnitName", source_row_id: null, start: null, end: null, extractor_version: "observed.v1" },
    ];
    return record;
  }
  const samplePair = {
    schema_version: "candidate_pair.v1", pair_id: "fabricated-pair-a-b", snapshot_id: "fabricated-snapshot",
    task: "identity_matching", policy_version: "material_goods.provisional.v1",
    left_entity_id: EXAMPLE_IDS[0], right_entity_id: EXAMPLE_IDS[1],
    left_scope_id: "fabricated-scope-a", right_scope_id: "fabricated-scope-b",
    left_record_sha256: "a".repeat(64), right_record_sha256: "b".repeat(64),
    retrieval: [{ query_entity_id: EXAMPLE_IDS[0], target_entity_id: EXAMPLE_IDS[1], rank: 1, score: -1.2, score_direction: "lower_is_better", method: "bm25_name_only", k: 10 }],
    label: null, label_status: "unlabeled",
  };
  const structure = (schema, fields, example, joins, training, completeness = "Các trường trong hợp đồng/producer baseline v0; kiểu và nullability bên dưới mô tả artifact, không suy từ tên file.") => ({ schema, fields, example, joins, training, completeness });
  const STRUCTURES = {
    "entities.jsonl": structure("entity.v1 · CanonicalEntity", [
      ["schema_version", "entity.v1", "Phiên bản entity.", "Một dòng JSONL là một entity, không là pair."],
      ["entity_id", "UUID · bắt buộc", "UUIDv5 theo namespace và [source_id, scope_id, source_row_id].", "Định danh RECORD nguồn; không là identity cluster."],
      ["source_id / source_row_id / scope_id", "string không rỗng · bắt buộc", "Nguồn, ID VTHH và tenant gốc.", "Giữ đủ ba thành phần; không default scope hoặc join theo tên."],
      ["identity_id", "null · chưa gán", "Chưa biết identity chung giữa các record.", "Không dùng entity_id thay identity_id để tạo gold."],
      ["raw.name", "string không rỗng · bắt buộc", "Tên giữ nguyên từ nguồn.", "Đầu vào tiềm năng cho model; không sửa raw."],
      ["raw.unit_name", "string | null · mặc định null", "Tên unit raw từ lookup, chưa khẳng định owner hợp lệ.", "Dùng trusted_unit_name/evidence nếu cần unit đáng tin."],
      ["normalized", "null trong nguồn baseline này", "Schema chung cho phép semantic_text/lexical_key nhưng adapter nguồn yêu cầu null.", "View baseline nằm riêng ở normalized_views.jsonl, không có embedding."],
      ["attributes", "object · {} trong nguồn này", "Chưa có attributes được trích xuất cho run này.", "Không coi thiếu brand/spec là xác nhận không có thuộc tính."],
      ["provenance.ingest_id", "string không rỗng", "Run clone/ingest nguồn.", "Đối soát manifest.run_id."],
      ["provenance.source_row_position", "integer ≥ 0", "Vị trí quét nguồn theo ID, bắt đầu 0; có khoảng trống do quarantine.", "Không join bằng số dòng JSONL sau lọc."],
      ["is_synthetic", "false · literal của artifact nguồn", "Hợp đồng nguồn không nhận entity synthetic.", "Ví dụ tài liệu là giả, không được đưa vào artifact thật."],
    ], { schema_version: "entity.v1", entity_id: EXAMPLE_IDS[0], source_id: "fabricated-source", source_row_id: "fabricated-row-0", scope_id: "fabricated-scope-a", identity_id: null, raw: { name: "Vật tư minh họa A 10 mm", unit_name: null }, normalized: null, attributes: {}, provenance: { ingest_id: "fabricated-ingest", source_row_position: 0 }, is_synthetic: false },
    ["entity_id → catalog.sqlite3.records.entity_id và sidecars.entity_id; đối soát record_sha256 từ canonical entity.", "source_row_id → clone.sqlite3.MaterialGoods.ID; scope_id phải khớp CompanyID; provenance.ingest_id → manifest clone.run_id."],
    "Có thể dùng để hiểu corpus/thiết kế đầu vào. Chưa có label, identity clusters, embedding hoặc split train/validation/test."),
    "candidate_pairs.jsonl": structure("candidate_pair.v1 · CandidatePair", pairFields, samplePair,
      ["left/right_entity_id → catalog.sqlite3.records.entity_id (hai lookup độc lập); kiểm tra scope và record_sha256 mỗi bên.", "pair_id → pair_bundles.jsonl.pair.pair_id trong cùng snapshot. retrieval query/target phải thuộc đúng hai bên."],
      "Danh sách đề xuất để review/thiết kế sampling, KHÔNG là tập positive. Chưa có negative/gold hoặc phép ánh xạ 1–1; một entity lặp lại ở nhiều pair."),
    "pair_bundles.jsonl": structure("pair_bundle.v1 · PairBundle", [
      ["schema_version", "pair_bundle.v1", "Phiên bản bundle on-disk.", "Không nhầm với joined_pair.v1 do API/UI bổ sung."],
      ["pair", "CandidatePair", "Toàn bộ hợp đồng cặp gọn bên dưới.", "Scope/label/snapshot ở pair, không nằm trong left/right record on-disk."],
      ...prefixFields("pair", pairFields),
      ["left / right", "BundleRecord · bắt buộc", "Hai record nhúng, không là hai samples có nhãn độc lập.", "Dùng tên/unit đáng tin cùng evidence, không suy nhãn."],
      ...prefixFields("left", bundleRecordFields), ...prefixFields("right", bundleRecordFields),
    ], { schema_version: "pair_bundle.v1", pair: samplePair, left: sampleRecord(0), right: sampleRecord(1) },
    ["pair.left/right_entity_id và pair.left/right_record_sha256 phải khớp left/right.entity_id và record_sha256.", "Bundle không nhúng scope_id/source_row_id/raw_unit_name ở cấp left/right. Lấy scope từ pair; source ID từ catalog/evidence. API joined_pair.v1 có thể bổ sung các trường này."],
    "Điểm vào dễ nhất cho người thiết kế model đọc A/B và bằng chứng. Chỉ có inputs + retrieval provenance; y=label vẫn null. Không train supervised bằng cách coi mọi bundle là match."),
    "retrieval_hits.jsonl": structure("Object do export_pairs xuất · chưa có schema_version riêng", [
      ["query_position", "integer ≥ 0", "Thứ tự query pilot bắt đầu 0.", "Không phải index của entity trong corpus."], ...retrievalFields,
    ], { query_position: 0, query_entity_id: EXAMPLE_IDS[0], target_entity_id: EXAMPLE_IDS[1], rank: 1, score: -1.2, score_direction: "lower_is_better" },
    ["query_position → query_selection.position; query_entity_id phải khớp query được chọn.", "query/target_entity_id → records.entity_id; gộp unordered A–B mới ra candidate_pairs. Không có hàng cho query abstain; xem retrieval.sqlite3.query_results."],
    "Dùng phân tích candidate generation và sampling bias của BM25. Rank/score là output baseline, không ground truth; không-hit không là non-match."),
    "clone.sqlite3": structure("SQLite nguồn · projection bảng/cột baseline đọc", [
      ["MaterialGoods.ID / CompanyID / MaterialGoodsName", "ID / tenant / tên nguồn", "Nguồn của source_row_id, scope_id, raw.name; thiếu/invalid sẽ quarantine.", "Giữ record identity + scope; không join theo tên."],
      ["MaterialGoods.UnitID / MaterialGoodsCategoryID", "reference | null", "References tới Unit.ID / MaterialGoodsCategory.ID.", "Kiểm tra target tồn tại và owner trước khi dùng làm evidence."],
      ["MaterialGoods.MaterialGoodsCode / IsActive / MaterialGoodsType / ExtraAttributes", "giá trị nguồn; có thể null", "Context, không được dùng chấm điểm BM25 tên hiện tại.", "Mã nội bộ không phải mã sản phẩm chung cross-tenant; không tự parse thành nhãn."],
      ["Unit.ID / UnitName / CompanyID", "reference / tên / owner", "Đơn vị và owner nguồn.", "Owner thiếu/khác tenant tạo evidence untrusted, không được fallback tùy ý."],
      ["MaterialGoodsCategory.ID / CompanyID / ParentID", "reference / owner / parent | null", "Chain nhóm hàng.", "Kiểm tra chain/scope/cycle; category không định nghĩa identity."],
      ["MaterialGoodsConvertUnit.ID / MaterialGoodsID / UnitID", "quan hệ một-nhiều", "Một VTHH có nhiều đơn vị chuyển đổi.", "Giữ array khi enrich; không làm nhân bản entity/pair khi join."],
      ["MaterialGoodsSpecifications.ID / MaterialGoodsID / MaterialGoodsSpecificationsCode / MaterialGoodsSpecificationsName", "quan hệ một-nhiều", "Quy cách source, có thể chưa đáng tin/đủ nghĩa.", "Giữ reference và context, không suy identity từ tên quy cách."],
      ["EbOrganizationUnit", "bảng metadata nguồn", "Có trong clone; không được dùng infer scope thiếu cho VTHH.", "Không phải corpus hàng hóa hoặc nhãn."],
    ], { MaterialGoods: [{ ID: "fabricated-row-0", CompanyID: "fabricated-scope-a", MaterialGoodsName: "Vật tư minh họa A 10 mm", UnitID: null, MaterialGoodsCategoryID: null }], Unit: [], MaterialGoodsConvertUnit: [], MaterialGoodsSpecifications: [] },
    ["MaterialGoods.ID → entities.source_row_id; CompanyID → entities.scope_id.", "Unit/category là lookup; convert-unit/specifications là một-nhiều. Đọc schema SQLite thật để biết DDL/columns ngoài projection này."],
    "Dùng truy vết và đánh giá chất lượng nguồn, không ghi hoặc tạo labels trên raw. Nguồn này có thể ở ngoài data root được chia sẻ; tài liệu không tự mở hoặc copy nó.",
    "Projection các cột producer đọc, KHÔNG phải DDL toàn bộ database. Ví dụ rút gọn; nullable/type thực tế xem schema SQLite nguồn."),
  };
  Object.assign(STRUCTURES, {
    "catalog.sqlite3": structure("SQLite · records / scopes / queries / names FTS5", [
      ["records.entity_id / records.source_row_id", "TEXT UNIQUE NOT NULL", "Định danh entity và dòng nguồn.", "Khóa nối hai bên pair; giữ nguyên scope/hash."],
      ["records.scope_id / records.raw_name", "TEXT NOT NULL", "Tenant và tên raw.", "Scope là provenance, tên là input tiềm năng."],
      ["records.raw_unit_name / records.trusted_unit_name", "TEXT nullable", "Unit raw và unit qua kiểm tra owner/reference.", "Không thay trusted null bằng raw unit không đáng tin."],
      ["records.semantic_text / records.lexical", "TEXT NOT NULL", "Tên NFC/gom whitespace và thêm casefold.", "Tên semantic_text không có nghĩa là semantic embedding."],
      ["records.record_sha256", "TEXT NOT NULL", "Hash canonical entity, không phải hash SQL row hoặc tên.", "Pin version; không đưa hash vào model như feature."],
      ["records.source_position", "INTEGER UNIQUE NOT NULL", "Vị trí raw source, không là thứ tự query.", "Đối soát provenance.source_row_position."],
      ["records.flags / records.evidence", "TEXT NOT NULL · JSON serialized", "JSON array được lưu trong cột TEXT.", "Parse JSON trước khi đọc; không xử lý như câu natural language."],
      ["records.selection_hash", "TEXT NOT NULL", "Hash phục vụ chọn query deterministic.", "Không là label, embedding hoặc similarity."],
      ["scopes.scope_id / scopes.records / scopes.stratum", "TEXT PRIMARY KEY / INTEGER / INTEGER", "Một hàng/tenant, corpus count, bucket 0…4.", "Stratum quy mô không là category sản phẩm."],
      ["queries.position / queries.entity_id / queries.stratum / queries.selection_hash", "INTEGER PRIMARY KEY / TEXT UNIQUE / INTEGER / TEXT", "Subset corpus được chọn làm query pilot.", "Không là train/test split; selection_hash tương ứng selection_sha256 trong JSONL."],
      ["names.lexical / names.rowid", "FTS5 virtual index / rowid", "names.rowid ↔ records.rowid trong external-content index.", "Index và names_* không là records hay labels mới."],
    ], { records: [{ entity_id: EXAMPLE_IDS[0], source_row_id: "fabricated-row-0", scope_id: "fabricated-scope-a", raw_name: "Vật tư minh họa A 10 mm", raw_unit_name: null, trusted_unit_name: null, semantic_text: "Vật tư minh họa A 10 mm", lexical: "vật tư minh họa a 10 mm", record_sha256: "a".repeat(64), source_position: 0, flags: '["UNIT_NOT_PROVIDED"]', evidence: JSON.stringify(sampleRecord(0).evidence), selection_hash: "c".repeat(64) }], scopes: [{ scope_id: "fabricated-scope-a", records: 1, stratum: 0 }], queries: [{ position: 0, entity_id: EXAMPLE_IDS[0], stratum: 0, selection_hash: "c".repeat(64) }] },
    ["Sidecars và left/right pair nối vào records.entity_id; kiểm tra scope + hash trước khi dùng.", "queries.entity_id → records.entity_id; queries.position → query_selection.position → hits.query_position. Không join theo row number hoặc tên."],
    "Corpus lớn hơn query pilot. Đọc read-only, parse flags/evidence JSON TEXT. Không dùng ID/hash/selection_hash làm target. Ví dụ bảng không là một run retrieval hoàn chỉnh."),
    "record_evidence.jsonl": structure("catalog_evidence.v1 · SourceEvidence[]", [
      ["schema_version / entity_id / evidence", "catalog_evidence.v1 / string / array", "Một wrapper/entity; record_sha256 nằm trong từng evidence item.", "Không tìm record_sha256 ở top-level file này."], ...prefixFields("evidence[]", evidenceFields),
    ], { schema_version: "catalog_evidence.v1", entity_id: EXAMPLE_IDS[0], evidence: sampleRecord(0).evidence }, ["entity_id → records.entity_id; evidence[].record_sha256 → records.record_sha256; source_table/column/row là provenance của từng evidence."], "Dùng audit/thiết kế đầu vào. missing/untrusted giữ value=null; không tự suy nhãn từ observed."),
    "record_quality.jsonl": structure("catalog_quality.v1 · RecordQuality", [
      ["schema_version / entity_id / record_sha256", "catalog_quality.v1 / string / string", "Phiên bản quality và khóa/version record.", "Join đúng entity + record hash."],
      ["flags", "array<string>", "Có thể rỗng hoặc nhiều flags chồng nhau.", "Không là nhãn pair hoặc confidence."],
      ["eligible_for_name_retrieval", "true · literal", "Record accepted được phép vào name retrieval.", "Không xác nhận chất lượng matching."],
      ["eligible_for_unit_evidence", "boolean", "trusted_unit_name tồn tại sau kiểm tra.", "False không có nghĩa pair non-match."],
    ], { schema_version: "catalog_quality.v1", entity_id: EXAMPLE_IDS[0], record_sha256: "a".repeat(64), flags: ["UNIT_NOT_PROVIDED"], eligible_for_name_retrieval: true, eligible_for_unit_evidence: false }, ["entity_id + record_sha256 → records và bundle record cùng version."], "Hỗ trợ phân tầng review/kiểm tra missingness. Không chuyển quality flag thành supervision."),
    "normalized_views.jsonl": structure("catalog_normalized.v1", [
      ["schema_version / entity_id / record_sha256", "catalog_normalized.v1 / string / string", "Khóa/version của view.", "Đối soát canonical record, không hash chuỗi normalized thay vào đây."],
      ["normalizer_version", "nfc_casefold_whitespace.v1", "Phiên bản normalizer baseline.", "Pin version để tái lập input."],
      ["semantic_text / lexical_key", "string / string", "NFC + gom whitespace; lexical thêm casefold, giữ dấu/chữ số.", "Không có embedding; key giống không chứng minh identity."],
    ], { schema_version: "catalog_normalized.v1", entity_id: EXAMPLE_IDS[0], record_sha256: "a".repeat(64), normalizer_version: "nfc_casefold_whitespace.v1", semantic_text: "Vật tư minh họa A 10 mm", lexical_key: "vật tư minh họa a 10 mm" }, ["entity_id → records; lexical_key ↔ records.lexical; semantic_text ↔ records.semantic_text; kiểm tra hash."], "View tên được version hóa, không phải semantic model hoặc attribute extraction."),
    "catalog_context.jsonl": structure("catalog_context.v1", [
      ["schema_version / entity_id / record_sha256 / source_row_id", "catalog_context.v1 / string / string / string", "Khóa record/version/source.", "Join entity + hash, source_row_id → MaterialGoods.ID."],
      ["unit_id / category_id / internal_code / is_active / material_goods_type", "giá trị nguồn | null", "Context lookup/mã nội bộ/trạng thái/loại.", "Không tự đoán enum/identity; chưa tham gia điểm BM25."],
      ["convert_units[]", "array<object>", "Mỗi item: reference_id, unit_id, quality, trusted_unit_name (nullable).", "Một-nhiều; trusted name chỉ khi quality=OBSERVED; không tự suy conversion ratio."],
      ["specifications[]", "array<object>", "Mỗi item: reference_id, code, name giữ từ nguồn (nullable theo nguồn).", "Context chưa là thuộc tính SKU đã xác thực; không nhân bản entity khi join."],
    ], { schema_version: "catalog_context.v1", entity_id: EXAMPLE_IDS[0], record_sha256: "a".repeat(64), source_row_id: "fabricated-row-0", unit_id: null, category_id: null, internal_code: "fabricated-local-code", is_active: null, material_goods_type: null, convert_units: [], specifications: [] }, ["entity_id + record_sha256 → records; convert/spec arrays gắn với source_row_id, không tạo nhiều training entities."], "Context tiềm năng cần review, không có labels hoặc bảo đảm attributes đầy đủ."),
    "catalog_disposition.jsonl": structure("Object ledger accepted · chưa có schema_version riêng", [
      ["entity_id / source_row_position", "string / integer ≥ 0", "Entity accepted và vị trí raw nguồn.", "Position không là index sau lọc."],
      ["status / reason_codes", "accepted / array rỗng", "Disposition ingest, không là matching decision.", "Không dùng accepted làm positive."],
    ], { entity_id: EXAMPLE_IDS[0], source_row_position: 0, status: "accepted", reason_codes: [] }, ["entity_id → records; source_row_position → canonical provenance."], "Chỉ đối soát ingest; không chứa negative hoặc tập train."),
    "quarantine.jsonl": structure("Object ledger nguồn · chưa có schema_version riêng", [
      ["source_row_position / source_row_id", "integer ≥ 0 / ID nguồn có thể invalid hoặc null", "Vị trí raw và ID bị cách ly.", "Không tự sinh scope/entity để cứu dòng."],
      ["status / reason_codes", "quarantined / array<string> không rỗng", "Mã lỗi như SCOPE_MISSING, NAME_MISSING, UNIT_REFERENCE_NOT_FOUND.", "Data-quality disposition, KHÔNG là negative pairs."],
    ], { source_row_position: 1, source_row_id: null, status: "quarantined", reason_codes: ["INVALID_SOURCE_ROW_ID"] }, ["source_row_position đối soát raw; không join theo dòng entities.jsonl đã lọc."], "Không relabel, sửa raw hoặc đưa lại vào corpus bằng heuristic."),
    "query_selection.jsonl": structure("QuerySelection · chưa có schema_version riêng", [
      ["position", "integer ≥ 0", "Thứ tự query bắt đầu 0.", "Nối query_position, không nối corpus offset."],
      ["entity_id", "string không rỗng", "Entity được chọn làm query.", "Query chỉ là subset corpus."],
      ["stratum", "integer 0…4", "Quy mô tenant: 1, 2–100, 101–1k, 1k–10k, >10k records.", "Không là category hoặc train/val/test bucket."],
      ["selection_sha256", "string không rỗng", "Hash cho sampling, khác record_sha256.", "↔ queries.selection_hash; không làm feature/label."],
    ], { position: 0, entity_id: EXAMPLE_IDS[0], stratum: 0, selection_sha256: "c".repeat(64) }, ["position → catalog.queries.position và retrieval_hits.query_position; entity_id → records.entity_id."], "Quota tenant/stratum và BM25 gây sampling bias; không là split hoặc mẫu đại diện tự nhiên của mọi cặp."),
    "query_manifest.json": structure("Aggregate query selection", [
      ["queries / stratum_counts", "integer / object<stratum,count>", "Số query thực tế và counts theo strata.", "Quota trần không là count bảo đảm."],
      ["seed / selection_version", "integer / sha256_sorted_json.v1", "Cấu hình tái lập sampling.", "Không là model checkpoint hay quality score."],
    ], { queries: 1, stratum_counts: { "0": 1 }, seed: 42, selection_version: "sha256_sorted_json.v1" }, ["queries đối soát query_selection; seed/quota đối chiếu baseline_config và profile.query_selection."], "Mô tả population pilot/sampling bias, không làm feature/nhãn."),
    "retrieval.sqlite3": structure("SQLite checkpoint · query_results / hits", [
      ["query_results.position / query_results.entity_id / query_results.status / query_results.hit_count", "INTEGER PK / TEXT UNIQUE / TEXT / INTEGER", "Một query; status=hits hoặc abstain, kể cả query không có hit.", "abstain không là negative; hit_count có thể 0."],
      ["hits.position / hits.query_id / hits.target_id / hits.rank / hits.score", "INTEGER / TEXT / TEXT / INTEGER / REAL", "Có hướng, PK(position,rank), UNIQUE(query_id,target_id).", "query_id/target_id ↔ query_entity_id/target_entity_id JSONL."],
    ], { query_results: [{ position: 0, entity_id: EXAMPLE_IDS[0], status: "abstain", hit_count: 0 }], hits: [] }, ["hits.position → query_results.position → query_selection.position; query_id/target_id → records.entity_id."], "Checkpoint có thể mutable khi run đang chạy; chỉ đọc SQLite standalone ổn định, không bỏ qua WAL/journal. Không dùng run chưa published để training."),
  });
  const summaryFields = [
    ["queries / directed_hits / unique_pairs / no_hit_queries", "integer ≥ 0", "Counts query, hit có hướng, pair không hướng, query không hit.", "Hit không đồng nghĩa pair, coverage không phải recall."],
    ["no_hit_rate", "number | null", "no_hit_queries / queries; null nếu không có query.", "Không là error rate hoặc tỷ lệ non-match."],
    ["same_company_pairs / duplicate_pair_keys", "integer · 0 khi QA hợp lệ", "Gate kỹ thuật của scope/dedup cặp.", "0 lỗi kỹ thuật không chứng minh matching đúng."],
    ["label_status / dataset_purpose", "unlabeled / exploratory_not_gold", "Mục đích khám phá, chưa có nhãn.", "Không là train set hay gold độc lập."],
  ];
  const sampleSummary = { queries: 1, directed_hits: 1, no_hit_queries: 0, no_hit_rate: 0, unique_pairs: 1, same_company_pairs: 0, duplicate_pair_keys: 0, label_status: "unlabeled", dataset_purpose: "exploratory_not_gold" };
  const digestExample = { sha256: "d".repeat(64), bytes: 123 };
  const progressFields = [
    ["stage / status", "retrieval / retrieved hoặc paused · tùy thời điểm", "Checkpoint giữa run có stage; summary cuối phiên có status.", "retrieved chỉ kết thúc retrieval, không xác nhận published."],
    ["completed_queries / total_queries", "integer ≥ 0", "Queries đã xử lý / queries cần xử lý.", "Không phải số match hoặc recall."],
    ["session_queries", "integer ≥ 0 · summary cuối phiên", "Queries xử lý riêng lần chạy/resume này.", "Có thể 0 khi resume một run đã retrieval xong."],
    ["session_seconds / peak_memory_bytes", "number / integer | null", "Thời gian phiên và RAM đỉnh, có thể không đo được RAM.", "Chỉ là vận hành, không là metric chất lượng."],
  ];
  const sampleProgress = { status: "retrieved", completed_queries: 1, total_queries: 1, session_queries: 1, session_seconds: 0.1, peak_memory_bytes: null };
  const metadataScope = "Cấu trúc metadata theo producer; ví dụ là projection giả lập rút gọn, không phải manifest/report dùng để kiểm chứng một run. Nested metadata động không được tự đoán schema.";
  Object.assign(STRUCTURES, {
    "manifest.json": structure("Hai hợp đồng khác nhau: clone.v1 HOẶC baseline_snapshot.v1", [
      ["schema_version / status", "clone.v1 hoặc baseline_snapshot.v1 / complete", "Discriminator quyết định bộ fields bên dưới.", "Không gộp hai loại manifest thành một schema."],
      ["clone.v1: run_id / started_at / finished_at / source_id / entity_namespace / isolation", "string / UUID namespace", "Run/nguồn/namespace/isolation của clone.", "Pin nguồn trước khi đọc entities; không infer tenant."],
      ["clone.v1: source / filters / tables / tax_inputs / warnings / tls_certificate_verified", "object / object / array<object> / object|null / string[] / boolean", "Metadata nguồn/clone và cảnh báo; nested schema phụ thuộc nguồn.", "Không là features, labels hay bằng chứng match."],
      ["clone.v1: entities", "EntityCounts", "input_rows, accepted_rows, quarantined_rows, missing_unit_references; integers ≥0.", "input_rows = accepted_rows + quarantined_rows."],
      ["clone.v1: files", "object<filename, FileDigest>", "clone.sqlite3, entities.jsonl, quarantine.jsonl; mỗi digest có sha256 64 hex và bytes ≥0.", "Đối soát bytes/hash; không coi hash là similarity."],
      ["baseline_snapshot.v1: snapshot_id / created_at / fingerprint / summary / artifacts", "string / timestamp / object / object / object<FileDigest>", "Publication metadata; artifacts không tự hash manifest chính nó. fingerprint gồm source_lock/config_sha256/code_sha256/policy_sha256.", "Phải kiểm nguồn/hash/publication; complete không bảo đảm nhãn đúng."],
    ], { source_manifest_projection: { schema_version: "clone.v1", status: "complete", run_id: "fabricated-ingest", files: { "entities.jsonl": digestExample } }, output_manifest_projection: { schema_version: "baseline_snapshot.v1", status: "complete", snapshot_id: "fabricated-snapshot", artifacts: { "candidate_pairs.jsonl": digestExample } } }, ["Nguồn: run_id ↔ entities.provenance.ingest_id. Output: snapshot_id ↔ pair.snapshot_id; artifacts ↔ file bytes/hash."], "Bắt đầu kiểm provenance/publication từ đây; UI hướng dẫn không tự rehash hoặc công nhận .partial published.", metadataScope),
    "source_lock.json": structure("catalog_source_lock.v1", [
      ["schema_version / run_id / source_id / entity_namespace / isolation", "catalog_source_lock.v1 / string / string / UUID / string", "Đóng băng danh tính nguồn và namespace.", "Không sửa để bỏ qua drift."],
      ["manifest / files / entities", "FileDigest / object<FileDigest> / EntityCounts", "Digest manifest và ba artifacts nguồn; counts nguồn.", "Đối soát cùng source manifest, không sinh labels."],
    ], { schema_version: "catalog_source_lock.v1", source_id: "fabricated-source", manifest: digestExample, files: { "entities.jsonl": digestExample } }, ["Nguồn của fingerprint.source_lock; entities.accepted_rows phải khớp corpus eligible."], "Chỉ dùng pin nguồn/tái lập; không đưa hash/metadata kết nối vào model.", metadataScope),
    "baseline_config.json": structure("catalog_baseline.v1 · BaselineConfig", [
      ["schema_version / adapter / matching_scope / method", "catalog_baseline.v1 / catalog_jsonl / cross_company / bm25_name_only", "Task retrieval lexical đã khóa.", "Không là cấu hình training model nâng cao."],
      ["tokenizer", "unicode61 remove_diacritics 0", "FTS5 tokenizer giữ dấu.", "Không tự thay tokenizer ở snapshot đã publish."],
      ["seed / top_k", "integer / integer 1…10", "Seed sampling và tối đa hits/query.", "top-k không giới hạn tổng số pair mà một entity tham gia."],
      ["max_queries / queries_per_stratum / queries_per_company", "integer 1…10000 / 1…2000 / 1…200", "Trần query pilot; thực tế có thể thấp hơn.", "Không là train/val/test quotas."],
      ["checkpoint_queries / batch_size", "integer 1…100 / 1…10000", "Thông số vận hành.", "Không là hyperparameter model đã đánh giá trên gold."],
    ], { schema_version: "catalog_baseline.v1", adapter: "catalog_jsonl", matching_scope: "cross_company", method: "bm25_name_only", tokenizer: "unicode61 remove_diacritics 0", seed: 42, top_k: 10, max_queries: 10000, queries_per_stratum: 2000, queries_per_company: 200, checkpoint_queries: 100, batch_size: 2000 }, ["Config hash nằm trong manifest.fingerprint; đối chiếu method/k trong pair.retrieval."], "Mô tả baseline để tái lập và nhận biết bias; cấu hình phương pháp mới là bước riêng."),
    "policy_status.json": structure("DomainPolicy + mode của baseline", [
      ["policy_version / domain / task_type / identity_level", "string / material_goods / identity_matching / sellable_sku", "Policy hiện tại; schema chung có business_mapping nhưng run này không dùng.", "sellable_sku là mục tiêu provisional, chưa là hướng dẫn gán nhãn được duyệt."],
      ["provisional / mode", "true / retrieval_only", "Policy chưa chốt; mới truy hồi ứng viên.", "Không có field status=approved; không tuyên bố đã có gold policy."],
    ], { policy_version: "material_goods.provisional.v1", domain: "material_goods", task_type: "identity_matching", identity_level: "sellable_sku", provisional: true, mode: "retrieval_only" }, ["policy_version ↔ candidate pair; policy_sha256 trong fingerprint pin nội dung."], "Trước supervised training phải chốt policy identity, guideline review và nhãn độc lập. UI không tạo các phần đó."),
    "ingest_manifest.json": structure("catalog_ingest.v1", [
      ["schema_version / source / counts / accepted_records", "catalog_ingest.v1 / object<FileDigest> / EntityCounts / integer", "Digest nguồn và đối soát số record.", "accepted_records = counts.accepted_rows; accepted không là positive."],
      ["source_manifest_sha256 / config_sha256 / code_sha256", "string SHA-256", "Pin nguồn, config và code ingest.", "Dùng tái lập, không làm features/labels."],
    ], { schema_version: "catalog_ingest.v1", counts: { input_rows: 2, accepted_rows: 1, quarantined_rows: 1, missing_unit_references: 0 }, accepted_records: 1 }, ["counts ↔ source_lock.entities; accepted_records ↔ profile.eligible_records."], "Đối soát population trước thiết kế dataset; không là accuracy report.", metadataScope),
    "prepared.json": structure("Seal preparation checkpoint", [
      ["fingerprint / snapshot_id / artifacts", "object / string / object<FileDigest>", "Nguồn + config/code/policy hashes và artifact digests đã chuẩn bị.", "Resume phải đối soát, không sửa để vượt drift."],
      ["preparation_seconds / peak_memory_bytes", "number / integer | null", "Tài nguyên bước chuẩn bị.", "Không là checkpoint weights hoặc metric model."],
    ], { snapshot_id: "fabricated-snapshot", artifacts: { "catalog.sqlite3": digestExample }, preparation_seconds: 0.1, peak_memory_bytes: null }, ["fingerprint ↔ manifest fingerprint; artifacts dùng verify_prepared khi resume."], "Checkpoint pipeline không phải model checkpoint và không cho phép dùng .partial downstream.", metadataScope),
    "profile.json": structure("catalog_profile.v1", [
      ["schema_version / raw_catalog / source_dispositions", "catalog_profile.v1 / object / EntityCounts", "raw_catalog gồm rows, companies, null_company, null_unit; counts nguồn trước lọc.", "Không trộn mẫu số raw/accepted."],
      ["eligible_records / eligible_companies / scope_size_strata", "integer / integer / object<stratum,count>", "Corpus accepted, tenant count và strata 0…4.", "Không là số identities chung hoặc distribution của gold."],
      ["record_flag_counts / activity_counts / type_counts / extra_attributes_parseability", "object<key,count>", "Các phân bố nguồn, flags có thể chồng nhau.", "Không suy precision/recall từ data quality."],
      ["name_length / exact_name_collisions / normalized_key_collisions", "object / object / object", "minimum/maximum; collisions có groups, records, cross_company_groups.", "Tên trùng không là positive hoặc identity cluster."],
      ["identity_clusters_inferred / query_selection", "false / object", "Không suy cluster; query_selection có queries/stratum_counts/seed/selection_version.", "Query sampling không là dataset split."],
    ], { schema_version: "catalog_profile.v1", eligible_records: 2, eligible_companies: 2, scope_size_strata: { "0": 2 }, identity_clusters_inferred: false }, ["eligible_records là mẫu số quality; query_selection ↔ query_manifest; source_dispositions ↔ source_lock.entities."], "Dùng hiểu coverage/bias/missingness, không được suy labels từ collisions hoặc counts.", metadataScope),
    "profile.md": structure("Markdown chứa aggregate profile JSON", [
      ["Heading / note / fenced JSON", "Markdown text", "Bản trình bày của profile.json: Aggregate catalog profile; No identity labels inferred.", "Không có record-level sample hoặc dataset khác."],
    ], { presentation_of: "profile.json", identity_labels_inferred: false }, ["Cùng aggregate với profile.json; đây chỉ là mô tả format, không phải object JSON on-disk."], "Tài liệu vận hành, không ingest Markdown này như training examples.", "File là Markdown, JSON bên dưới chỉ minh họa vai trò, KHÔNG là schema file hoặc nội dung thật."),
    "lookup_report.json": structure("Aggregate lookup quality", [
      ["population", "string", "eligible records; flags overlap.", "Mẫu số lấy riêng từ profile.eligible_records, không có field denominator."],
      ["counts", "object<flag, integer>", "Số records mang từng flag.", "Nhiều flags có thể thuộc cùng một record."],
    ], { population: "eligible records; flags overlap", counts: { UNIT_NOT_PROVIDED: 1 } }, ["counts ↔ profile.record_flag_counts; denominator ↔ profile.eligible_records."], "Dùng chọn vấn đề cần audit, không dùng flags làm nhãn pair."),
    "dataset_qa.json": structure("QA gate kỹ thuật + retrieval summary", [
      ["validated_records / raw_mutations / broken_evidence_references", "integer ≥ 0", "Corpus đã kiểm; raw mutations và broken refs phải 0 khi pass.", "Không đánh giá đúng/sai matching."],
      ["status / source_integrity", "pass hoặc fail", "Trạng thái gate kỹ thuật và đối soát nguồn.", "QA PASS không tạo nhãn gold."], ...summaryFields,
    ], { validated_records: 2, raw_mutations: 0, broken_evidence_references: 0, ...sampleSummary, status: "pass", source_integrity: "pass" }, ["Counts summary ↔ run_summary và manifest.summary; validated_records ↔ eligible_records."], "Một điều kiện toàn vẹn cần kiểm trước training, không thay gold, precision/recall hay leakage audit."),
    "run_summary.json": structure("Retrieval summary + runtime metrics", [
      ...summaryFields,
      ["preparation_seconds / current_session_seconds / peak_memory_bytes / artifact_bytes", "number / number / integer / integer", "Thời gian/RAM/disk tại thời điểm đo.", "artifact_bytes có thể chưa gồm summary/manifest cuối; không là metric matching."],
    ], { ...sampleSummary, preparation_seconds: 0.1, current_session_seconds: 0.2, peak_memory_bytes: 1024, artifact_bytes: 123 }, ["Counts ↔ manifest.summary và dataset_qa; no_hit_queries đối chiếu query_results.status=abstain."], "Mô tả quy mô run; không có accuracy, independent recall hoặc labels."),
    "progress.json": structure("Checkpoint tiến độ · hai biến thể theo thời điểm", progressFields, sampleProgress, ["completed_queries/total_queries đối soát retrieval.sqlite3; publication phải kiểm manifest riêng."], "Log vận hành, không có supervision hoặc model metrics."),
    "benchmarks.jsonl": structure("Log summary của mỗi phiên retrieval", progressFields, sampleProgress, ["Fields tương ứng summary retrieval/progress cuối phiên. Không là benchmark accuracy."], "Chỉ để audit runtime. Artifact lịch sử có thể pretty-print nhiều dòng; không rewrite để làm strict JSONL.", "Producer hiện append JSON/object một dòng; lịch sử có thể chứa object nhiều dòng. Ví dụ chỉ là một event, không cam kết format của cả file."),
    "failure.json": structure("Sanitized audit event", [
      ["status / occurred_at / error_type / message", "failed_attempt / timestamp / string / sanitized string", "Lịch sử lỗi attempt, không chứa raw row hoặc credential.", "File có thể còn trong published sau resume; không suy trạng thái cuối chỉ từ sự hiện diện của nó."],
    ], { status: "failed_attempt", occurred_at: "2000-01-01T00:00:00+00:00", error_type: "FabricatedError", message: "Run failed; no complete snapshot published" }, ["Đối chiếu manifest/publication và checkpoint; không nối vào records làm feature."], "Chỉ audit. .partial không là published dù chứa file complete; không dùng attempt để nhân dataset."),
  });
  function describe(name) {
    return Object.hasOwn(FILES, name) ? FILES[name] : UNKNOWN;
  }
  function tableDescription(file, table) {
    const tables = Object.hasOwn(TABLES, file) ? TABLES[file] : null;
    if (tables && Object.hasOwn(tables, table)) return tables[table];
    if (file === "catalog.sqlite3" && table.startsWith("names_")) return TABLES[file].names;
    return "";
  }
  function describeStructure(name) {
    return Object.hasOwn(STRUCTURES, name) ? STRUCTURES[name] : null;
  }
  function renderStructure(name) {
    const contract = describeStructure(name);
    if (!contract) return '<p class="guide-schema-note">Chưa có structure được đối chiếu cho file này. Không tự đoán schema, nhãn hoặc tenant.</p>';
    return `<div class="guide-structure"><div class="guide-schema-title"><span class="small-tag">STRUCTURE / DATA CONTRACT</span><h4>${escape(contract.schema)}</h4></div><p class="guide-schema-note">${escape(contract.completeness)}</p><h4>1. Mỗi sample là gì?</h4><p>${escape(describe(name).row)}</p><h4>2. Từ điển trường & cách dùng</h4><p>Kiểu có <code>null</code> là nullable, không phải giá trị 0 hoặc nhãn negative. Fields nhóm bằng dấu / có cùng vai trò; xem kiểu tương ứng và ràng buộc từng dòng.</p><div class="guide-field-scroll" role="region" tabindex="0" aria-label="Từ điển trường dữ liệu"><table class="guide-field-table"><thead><tr><th scope="col">Trường / đường dẫn</th><th scope="col">Kiểu & ràng buộc</th><th scope="col">Ý nghĩa</th><th scope="col">Đối với training</th></tr></thead><tbody>${contract.fields.map(([path, type, meaning, usage]) => `<tr><th scope="row"><code>${escape(path)}</code></th><td>${escape(type)}</td><td>${escape(meaning)}</td><td>${escape(usage)}</td></tr>`).join("")}</tbody></table></div><h4>3. Ví dụ cấu trúc · DỮ LIỆU GIẢ</h4><p class="guide-example-note">Tất cả ID, tên, hash và counts dưới đây đều giả lập. Hash chỉ là placeholder, không kiểm chứng nội dung; ví dụ không phải business data, gold hoặc sample để training. Projection rút gọn được ghi rõ ở mô tả schema.</p><pre class="guide-code" tabindex="0" aria-label="Ví dụ cấu trúc giả lập"><code>${escape(JSON.stringify(contract.example, null, 2))}</code></pre><h4>4. Nối file & đối soát</h4><ul>${contract.joins.map((join) => `<li>${escape(join)}</li>`).join("")}</ul><div class="guide-training-note"><h4>5. Người training cần lưu ý</h4><p>${escape(contract.training)}</p><p>${escape(describe(name).caution)}</p></div></div>`;
  }
  const FLOW_STAGES = [
      ["01 · INPUT", "Catalog nguồn", "Entity record, tenant scope, tên/đơn vị raw và các lookup. Giữ nguồn bất biến; accepted/quarantine là trạng thái dữ liệu, không phải nhãn match.", "clone.sqlite3.MaterialGoods\n  + Unit / category / convert-units / specifications\n  → entities.jsonl (accepted) + quarantine.jsonl\n  → catalog.sqlite3.records + context/quality/evidence", "Một entity = một record trong tenant, không là sản phẩm global. Giữ source ID/scope/record hash; lookup một-nhiều không được nhân bản entity. Tên/unit raw giữ nguyên, trusted unit chỉ sau kiểm tra nguồn."],
      ["02 · RETRIEVAL", "BM25 tên VTHH", "Chuẩn hóa tên tối thiểu, tìm lexical BM25 top-10 khác doanh nghiệp cho mỗi query được chọn. Đơn vị/nhóm/quy cách chưa tham gia điểm BM25; chưa có semantic model hay reranker.", "query_selection.entity_id → records.entity_id\n  raw_name → NFC + whitespace → casefold → FTS5\n  query → tối đa 10 targets khác scope\n  → retrieval_hits (có hướng) + query_results (kể cả abstain)", "Query pilot được chọn deterministic theo quota tenant/stratum, không là split. Rank/score là output của baseline, chưa là supervision. Không-hit không xác nhận negative; ứng viên được chọn bởi BM25 gây selection bias."],
      ["03 · OUTPUT", "Candidate pairs chưa nhãn", "Gộp các hit hai chiều thành cặp không hướng, bổ sung evidence để khảo sát. Không quyết định match, không gộp VTHH hay tạo canonical identity.", "hits A→B và/hoặc B→A\n  → candidate_pairs A–B (unordered, label=null)\n  + records A/B + evidence\n  → pair_bundles (cùng pair, không dataset mới)", "Một VTHH có nhiều cặp, có thể hơn top-k do được query khác tìm thấy. Bundle là nguồn đọc inputs/evidence, không tập positive. Chưa có negative, independent gold, train/val/test split hoặc model checkpoint."],
  ];
  function renderFlow() {
    return `<div class="guide-flow" aria-label="Luồng dữ liệu baseline">${FLOW_STAGES.map(([step, title, description], index) => `<button type="button" class="guide-flow-block" data-guide-kind="flow" data-guide-key="${index}" aria-haspopup="dialog" aria-controls="guide-dialog"><span class="guide-step">${escape(step)}</span><strong>${escape(title)}</strong><span class="guide-card-description">${escape(description)}</span><span class="guide-open-label">Xem luồng & đơn vị dữ liệu</span></button>`).join("")}</div>`;
  }
  function renderTrainingHandoff() {
    return `<section class="guide-section guide-handoff" aria-labelledby="training-handoff-title"><div class="eyebrow">BÀN GIAO CHO NGƯỜI TRAINING MODEL</div><h3 id="training-handoff-title">Có inputs và provenance; chưa có tập supervised training.</h3><p>Đây là tài liệu đọc artifact hiện tại, không phải pipeline train đã triển khai. Click từng block để xem schema, nullability, ví dụ giả và join keys; không cần bật hiển thị dữ liệu nhạy cảm.</p><div class="guide-readiness"><div><strong>Đã có</strong><p>Corpus accepted, tenant/record identity, normalized name views, evidence/quality, query pilot, hits BM25 và candidate pairs chưa nhãn.</p></div><div><strong>Chưa có / chưa nghiệm thu</strong><p>Gold match/non-match độc lập, identity clusters đã xác nhận, label guideline chốt, dataset split, embeddings, trained weights hoặc precision/recall matching.</p></div></div><h4>Đọc một pair như một sample dự kiến — không tự tạo target</h4><pre class="guide-code" tabindex="0"><code>${escape("Input A.name ← bundle.left.name ← records.raw_name ← entity.raw.name\nInput B.name ← bundle.right.name ← records.raw_name ← entity.raw.name\nUnit tin cậy ← trusted_unit_name + evidence.status (có thể null)\nContext khác ← catalog_context + quality (cần review policy/độ tin cậy)\nTarget y ← pair.label = null (CHƯA CÓ NHÃN)\nProvenance ← entity_id + scope_id + record_sha256 + snapshot/policy\nBaseline output ← retrieval rank/score/method (KHÔNG phải gold)")}</code></pre><ol class="guide-training-checklist"><li><strong>Chốt task và policy trước.</strong> Mục tiêu hiện là identity_matching mức sellable_sku với policy provisional. Quy định rõ cùng/khác hàng, quy cách, đơn vị, trường hợp không đủ bằng chứng và quy trình adjudication; đây là bước riêng chưa thực hiện.</li><li><strong>Tách input, target và metadata.</strong> Tên/unit/context là inputs tiềm năng sau kiểm tra; IDs/hashes/snapshot dùng nối và kiểm soát version, không dùng làm shortcut feature/target. BM25 score có thể là feature baseline trong một thiết kế được đánh giá riêng, không phải label hay probability.</li><li><strong>Tạo nhãn độc lập, không suy từ candidate.</strong> Không coi candidate là positive, quarantine/no-hit/cross-tenant là negative, hoặc null là 0. Giữ được unknown/insufficient evidence theo policy; review cả hard cases và các vùng BM25 bỏ sót để hiểu selection bias. Candidate edges không là identity clusters đã xác nhận.</li><li><strong>Thiết kế split chống leakage trước tuning.</strong> Random theo dòng pair có thể để cùng entity hoặc cùng identity đã xác nhận ở cả train/test. Chọn split entity/identity, tenant chưa thấy hoặc thời gian theo mục tiêu triển khai và kiểm tra overlaps thực tế; không tự suy identity từ BM25 để tạo split. Sampling query hiện tại KHÔNG là train/validation/test split.</li><li><strong>Đóng băng provenance và held-out gold.</strong> Xác minh publication, source/config/policy/code hashes và record/evidence references; không dùng .partial downstream. Fit transforms học từ dữ liệu trên train, version hóa artifact mới, không sửa raw. Không dùng held-out gold chọn rules, prompts, thresholds hoặc checkpoints.</li><li><strong>Đánh giá retrieval và decision riêng.</strong> Recall@k cần gold liên quan độc lập; precision/recall/F1 của verifier cần nhãn và split đã chốt. Coverage, runtime và QA PASS không thay các metric này. UI chưa tính hoặc công bố các metric matching đó.</li></ol><p class="guide-schema-note">Nguồn đối chiếu: schemas.py, catalog/contracts.py, catalog/source.py, catalog/foundation.py và catalog/pipeline.py. Đây là từ điển version theo baseline v0, không tự introspect file đang mở hoặc xác nhận publication chỉ qua tên.</p></section>`;
  }
  function renderDetail(kind, key = "") {
    if (kind === "file" && describeStructure(key)) return { title: key, subtitle: describe(key).role, body: renderStructure(key) };
    if (kind === "flow" && ["0", "1", "2"].includes(key)) {
      const [step, title, description, flow, training] = FLOW_STAGES[Number(key)];
      return { title, subtitle: step, body: `<div class="guide-flow-body"><p>${escape(description)}</p><h3>Cấu trúc luồng dữ liệu</h3><pre class="guide-code" tabindex="0"><code>${escape(flow)}</code></pre><h3>Đơn vị dữ liệu & lưu ý training</h3><p>${escape(training)}</p></div>` };
    }
    if (kind === "training" && key === "") return { title: "Bàn giao cho người training model", subtitle: "INPUTS / TARGET / PROVENANCE", body: renderTrainingHandoff() };
    return null;
  }
  function renderFile(name, table = "") {
    const info = describe(name);
    const explanation = tableDescription(name, table);
    return `<div class="file-guide-heading"><span class="small-tag">${escape(info.role)}</span><strong>Dữ liệu trong file này là gì?</strong></div><p>${escape(info.data)}</p><dl>${[["Đơn vị dữ liệu", info.row], ["Fields / bảng đáng chú ý", info.fields]].map(([label, value]) => `<div><dt>${escape(label)}</dt><dd>${escape(value)}</dd></div>`).join("")}</dl>${explanation ? `<div class="table-guide"><strong>Bảng đang xem</strong><p>${escape(explanation)}</p></div>` : ""}<p class="file-guide-caution">${escape(info.caution)}</p>${describeStructure(name) ? `<button type="button" class="guide-inline-structure" data-guide-kind="file" data-guide-key="${escape(name)}" aria-haspopup="dialog" aria-controls="guide-dialog">Structure, ví dụ giả & cách dùng cho training ↗</button>` : ""}<small>Mô tả theo quy ước baseline v0; không thay kiểm tra schema/nội dung thực tế.</small>`;
  }
  function fileCards(names) {
    return names.map((name) => `<button type="button" class="guide-file-card" data-guide-kind="file" data-guide-key="${escape(name)}" aria-haspopup="dialog" aria-controls="guide-dialog"><code>${escape(name)}</code><span class="small-tag">${escape(describe(name).role)}</span><span class="guide-card-description">${escape(describe(name).data)}</span><span class="guide-caution">${escape(describe(name).caution)}</span><span class="guide-open-label">Xem cấu trúc & hướng dẫn training</span></button>`).join("");
  }
  function renderGuide() {
    const main = ["clone.sqlite3", "entities.jsonl", "pair_bundles.jsonl", "candidate_pairs.jsonl", "retrieval_hits.jsonl"];
    return `<div class="guide-intro"><div class="eyebrow">CÁCH ĐỌC DỮ LIỆU · BASELINE V0</div><h2>Từ VTHH nguồn đến cặp ứng viên — chưa phải kết quả matching.</h2><p>Hướng dẫn theo hợp đồng và artifacts hiện có của baseline catalog. Không tạo dữ liệu mới, không thay policy hoặc chạy phương pháp nâng cao trong màn hình này.</p></div>
      <p class="guide-interaction-hint">Click hoặc dùng Enter/Space trên từng block để xem chi tiết trong modal riêng, không xổ nội dung trên trang. Nội dung này không đọc raw data.</p>${renderFlow()}
      <section class="guide-section"><h3>Input chính — bắt đầu từ đâu?</h3><p>Nguồn clone có thể nằm ngoài data root đang được phép đọc. Các tên dưới đây mô tả vai trò file, không khẳng định chúng đang có trong thư mục hiện tại; UI không tự copy hoặc mở đường dẫn ngoài root.</p><div class="guide-file-grid">${fileCards(["clone.sqlite3", "entities.jsonl"])}</div><p class="guide-related"><code>manifest.json</code> nguồn dùng schema <code>clone.v1</code> để đối soát counts/hash; <code>quarantine.jsonl</code> giữ các dòng bị cách ly và reason codes.</p></section>
      <section class="guide-section"><h3>Output chính — xem cặp và nguồn retrieval</h3><div class="guide-file-grid">${fileCards(["pair_bundles.jsonl", "candidate_pairs.jsonl", "retrieval_hits.jsonl"])}</div><p class="guide-related">Thứ tự đọc gợi ý: <code>run_summary.json</code> / <code>dataset_qa.json</code> để hiểu phạm vi và QA kỹ thuật → <code>pair_bundles.jsonl</code> hoặc So sánh cặp để xem A/B → <code>retrieval_hits.jsonl</code> để truy chiều/rank/score. Ba file kết quả không phải ba dataset matching độc lập.</p></section>
      <section class="guide-section"><h3>Hiểu đúng record, query, hit và pair</h3><dl class="guide-glossary"><div><dt>Record / entity</dt><dd>Một VTHH của một tenant. entity_id định danh record; scope_id giữ phạm vi doanh nghiệp; không có nghĩa đã biết identity chung giữa các record.</dd></div><div><dt>Query & hit</dt><dd>Chỉ các record được chọn làm query mới có lượt tìm kiếm; mỗi query lấy tối đa 10 targets khác tenant. Hit A→B có hướng; không có hit không chứng minh non-match.</dd></div><div><dt>Pair & bundle</dt><dd>Pair A–B không hướng, gộp các chiều retrieval nếu có. Một VTHH có thể thuộc nhiều cặp, thậm chí hơn 10 cặp tổng cộng do được query khác tìm thấy. Không phải 1–1 hoặc clustering.</dd></div><div><dt>BM25 & coverage</dt><dd>Điểm lexical để xếp hạng, thấp hơn tốt hơn trong run này; không phải xác suất match và không so như accuracy. Query coverage không phải recall.</dd></div><div><dt>Evidence & quality</dt><dd>trusted_unit_name chỉ dùng evidence đáng tin theo kiểm tra nguồn; missing/untrusted không được đoán. Quality flags là cảnh báo dữ liệu, không phải nhãn pair. Hash dùng đối soát version, không đo similarity.</dd></div><div><dt>QA PASS / complete</dt><dd>Chỉ nói về các gate kỹ thuật và trạng thái publication đã khai báo, KHÔNG xác nhận cặp đúng nghiệp vụ. UI chưa rehash toàn dataset; .partial chỉ để audit, không dùng downstream.</dd></div></dl></section>
      <section class="guide-section guide-next"><div class="eyebrow">CHƯA TRIỂN KHAI / CHƯA NGHIỆM THU</div><h3>Vì sao cần cải thiện trước khi dùng thực tế?</h3><p>BM25 đơn giản chủ yếu dựa vào từ xuất hiện trong tên: có thể ghép nhầm các hàng cùng từ nhưng khác quy cách, hoặc bỏ sót tên viết tắt/đồng nghĩa. Chất lượng pair chưa được bảo đảm; chưa có gold độc lập để công bố precision/recall. Không dùng pairs này làm đáp án đúng hoặc tự động gộp VTHH.</p><ul><li>Chốt policy identity và cách dùng đơn vị/quy cách/thuộc tính; chỉ khai thác evidence đáng tin theo scope.</li><li>Nghiên cứu retrieval kết hợp lexical + semantic và reranker/verifier để lọc ứng viên, thay vì chỉ lấy top-k theo tên.</li><li>Review/gán nhãn có kiểm soát, xây gold và protocol đánh giá độc lập; đo precision/recall trước khi triển khai nghiệp vụ hoặc training.</li></ul><p>Phương pháp phức tạp hơn không tự đảm bảo tốt hơn: phải kiểm chứng bằng đánh giá phù hợp. Không dùng held-out gold để chọn rules, prompts, thresholds hoặc checkpoints. Các hướng này chỉ là bước nghiên cứu tiếp theo, không có nghĩa hệ thống hiện đã chạy chúng.</p></section>
      <button type="button" class="guide-handoff-card" data-guide-kind="training" aria-haspopup="dialog" aria-controls="guide-dialog"><span class="eyebrow">BÀN GIAO CHO NGƯỜI TRAINING MODEL</span><strong>Có inputs và provenance; chưa có tập supervised training.</strong><span class="guide-card-description">Phân biệt inputs/target, nhãn còn thiếu, sampling bias và leakage; xem checklist trước khi xây dựng tập training.</span><span class="guide-open-label">Xem hướng dẫn training trong modal</span></button><section class="guide-section guide-secondary"><h3>Các file hỗ trợ khác: corpus, evidence, query, QA và locks</h3><div class="guide-file-grid">${fileCards(Object.keys(FILES).filter((name) => !main.includes(name)))}</div></section>`;
  }
  const api = { describe, describeStructure, tableDescription, renderStructure, renderDetail, renderFile, renderGuide };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.EntityLabGuide = api;
})(typeof window !== "undefined" ? window : globalThis);
