"use strict";

(function (root) {
  const core = typeof module !== "undefined" && module.exports ? require("./core.js") : root.EntityLab;
  const escape = core.escapeHtml;
  const baseline = [
    {
      id: "B0", group: "Nguồn & data foundation", title: "Khóa nguồn đầu vào", brief: "Xác định đúng bản clone, phạm vi và checksum trước khi đọc dữ liệu.", tech: ["Python", "SHA-256", "JSON manifest"],
      inputs: [["manifest.json", "Manifest hoàn tất của nguồn clone."], ["clone.sqlite3 / entities.jsonl / quarantine.jsonl", "Catalog và các bản ghi đã được phân loại tại nguồn; đọc bất biến."]],
      outputs: [["source_lock.json", "Dấu vết nguồn, kích thước/hash và namespace để đối soát các bước sau."]],
      work: ["Kiểm tra source manifest, ba artifact và đường dẫn hợp lệ.", "Giữ nguyên source ID, record ID và tenant; không dùng tên làm khóa identity."],
      gates: ["Nguồn phải hoàn tất; hash/bytes phải khớp.", "Không dùng bản partial hoặc source thay đổi giữa pipeline."],
      caution: "Nguồn nằm ngoài data root chia sẻ không tự trở thành file có thể duyệt. UI không import hoặc sao chép nguồn.", source: "src/entity_matching/catalog/source.py",
    },
    {
      id: "B1", group: "Nguồn & data foundation", title: "Preflight & đối soát", brief: "Đọc toàn corpus, kiểm tra contract và disposition từng bản ghi.", tech: ["Pydantic", "SQLite read-only", "Python CLI"],
      inputs: [["entities.jsonl + clone.sqlite3", "Canonical entities và catalog gốc được scan có thứ tự."], ["quarantine.jsonl", "Disposition lỗi từ nguồn, không tự phục hồi vào corpus."]],
      outputs: [["ingest_manifest.json", "Tổng accepted/quarantine và dấu vết ingestion."], ["catalog_disposition.jsonl", "Ledger theo record cho việc đối soát."]],
      work: ["Kiểm schema, UUID, source/scope, name/unit và vị trí nguồn.", "Dùng chỉ mục uniqueness trên đĩa; không nạp toàn corpus vào RAM."],
      gates: ["Accepted + quarantine phải khớp raw input; staging phải khớp accepted.", "Schema/identity/duplicate/source mismatch là lỗi dừng, không bỏ qua âm thầm."],
      caution: "PASS ở đây là hợp lệ về contract và reconciliation, không nói hai VTHH có match hay không.", source: "src/entity_matching/catalog/source.py",
    },
    {
      id: "B2", group: "Nguồn & data foundation", title: "Context & chất lượng", brief: "Gắn lookup có kiểm soát; giữ một bản ghi là một bản ghi.", tech: ["Python", "SQLite", "JSONL sidecars"],
      inputs: [["Accepted catalog records", "Các bản ghi hợp lệ sau preflight."], ["Allowlisted lookup columns", "Thông tin Unit, category, specifications và converted units cần thiết."]],
      outputs: [["catalog_context.jsonl", "Context và danh sách lookup, không nhân bản record do join."], ["record_quality.jsonl / profile.json", "Flags và tổng hợp missingness, ownership, reference consistency."]],
      work: ["Kiểm ownership của đơn vị, reference và category chain/cycle/depth.", "Lưu specifications và converted units thành sidecar lists; không copy toàn bộ ExtraAttributes."],
      gates: ["Không multiplicative join; giữ identity/scope.", "Unit thiếu, chưa xác minh hoặc cross-owner không được coi là trusted evidence."],
      caution: "Không suy brand/model/pack từ thông tin thiếu. Giá, contacts và accounting fields không được đưa vào derived payloads.", source: "src/entity_matching/catalog/foundation.py",
    },
    {
      id: "B3", group: "Retrieval & tạo cặp", title: "Views & source evidence", brief: "Tạo representation để tìm kiếm, giữ raw và evidence để audit.", tech: ["Unicode NFC", "casefold", "Pydantic"],
      inputs: [["Raw name + resolved unit", "Tên gốc và đơn vị đã kiểm tra nguồn."]],
      outputs: [["normalized_views.jsonl", "Semantic text (NFC/spacing) và lexical text (casefold), kèm identity/hash."], ["record_evidence.jsonl", "Evidence gắn record/source/version; name spans theo Unicode code points."]],
      work: ["Tách normalized views khỏi raw; không ghi đè tên nguồn.", "Lưu observed name span và unit source reference; hash record và evidence riêng."],
      gates: ["Span phải khớp raw; evidence phải truy ngược được tới record và version.", "Không tạo thuộc tính suy đoán hoặc gộp record do tên normalize giống nhau."],
      caution: "Baseline giữ dấu; không tự biến lexical normalization thành một identity policy hoặc nhãn match.", source: "src/entity_matching/catalog/foundation.py",
    },
    {
      id: "B4", group: "Retrieval & tạo cặp", title: "Index & chọn query pilot", brief: "Index toàn corpus, nhưng chỉ một pilot được chọn làm query.", tech: ["SQLite FTS5", "unicode61", "SHA-256 seed 42"],
      inputs: [["Normalized names + scope IDs", "Toàn corpus accepted cho index; company strata cho query selection."]],
      outputs: [["catalog.sqlite3", "Staging corpus và global FTS5 index."], ["query_selection.jsonl / query_manifest.json", "Query IDs được chọn ổn định và cấu hình/counts để tái lập."]],
      work: ["FTS5 tokenizer unicode61 remove_diacritics 0.", "Pilot: tối đa 2.000 query/stratum, 200/company và 10.000 tổng; seed 42."],
      gates: ["Index phải chứa đủ accepted corpus, không chỉ query pilot.", "Selection phải tái lập được từ source/config/seed."],
      caution: "Pilot không phải full all-pairs và không phải train/validation/test split. Coverage query không phải recall matching.", source: "src/entity_matching/catalog/foundation.py",
    },
    {
      id: "B5", group: "Retrieval & tạo cặp", title: "BM25 cross-company", brief: "Với mỗi query, lấy tối đa top-10 candidate từ doanh nghiệp khác.", tech: ["SQLite FTS5 BM25", "Python", "Checkpoint / resume"],
      inputs: [["Selected queries + full FTS corpus", "Tên query được tìm trên corpus đã index, có ràng buộc khác company."]],
      outputs: [["retrieval_hits.jsonl", "Kết quả có hướng query → target, rank và BM25 score."], ["retrieval.sqlite3 / progress.json", "Hits/query results được checkpoint trên SQLite và metadata tiến độ để resume."]],
      work: ["Truy vấn lexical theo tên; lọc scope khác query.", "Không random padding khi thiếu hits; giữ provenance của mỗi chiều."],
      gates: ["Candidate phải có record thật, đúng scope, không self-pair.", "Rank/top-k và checkpoint phải khớp config, không sinh inferred negatives."],
      caution: "Đây là baseline lexical đơn giản, chưa hybrid/embedding/reranker. Một VTHH có thể có nhiều candidate. BM25 không phải xác suất match.", source: "src/entity_matching/catalog/pipeline.py",
    },
    {
      id: "B6", group: "Đóng gói & bàn giao", title: "Dedup pairs & bundles", brief: "Gộp hit A → B và B → A thành cặp không hướng, giữ evidence.", tech: ["Python pair keys", "Pydantic", "JSONL"],
      inputs: [["Directed retrieval hits", "Các hits qua kiểm tra."], ["Versioned records + evidence", "Hai phía của cặp lookup bằng entity_id, không join theo tên."]],
      outputs: [["candidate_pairs.jsonl", "Cặp gọn với left/right IDs, scope, versions và retrieval provenance."], ["pair_bundles.jsonl", "Cặp kèm record/evidence/quality cho bước review; label_status=unlabeled, label=null."]],
      work: ["Dedup cặp không hướng; giữ cả hai chiều nếu thực sự được retrieve.", "Khóa record/evidence versions để downstream không join nhầm snapshot."],
      gates: ["Foreign keys/hash/scope hai phía phải khớp.", "Không ép một-một và không tạo nhãn từ retrieval score."],
      caution: "Nhiều pair dùng chung một VTHH là bình thường với candidate generation. Đây không phải mapping cuối hay training labels.", source: "src/entity_matching/catalog/pipeline.py",
    },
    {
      id: "B7", group: "Đóng gói & bàn giao", title: "QA & publish snapshot", brief: "Chặn output chưa hoàn tất, khóa file/config/policy và báo cáo.", tech: ["Python validators", "SHA-256", "Immutable manifest"],
      inputs: [["Prepared artifacts + retrieval hoàn tất", "Corpus, sidecars, hits, pairs và bundles cùng run."]],
      outputs: [["dataset_qa.json / run_summary.json", "QA cấu trúc và thống kê retrieval; không có accuracy gold."], ["manifest.json + baseline_config.json + policy_status.json", "Publication/file hashes, config và tình trạng policy để downstream audit."]],
      work: ["Đối soát counts/FK/span/hash/scope và source hashes trước publication.", "Publish snapshot hoàn tất; không overwrite output đã hoàn tất."],
      gates: ["Không dùng .partial làm snapshot chính thức.", "Metadata complete/PASS cần verifier thích hợp, không chỉ tin tên thư mục."],
      caution: "QA PASS không chứng nhận match đúng. Policy metadata không thay cho phê duyệt nghiệp vụ hoặc gold độc lập.", source: "src/entity_matching/catalog/pipeline.py",
    },
    {
      id: "B8", group: "Đóng gói & bàn giao", title: "Đọc & giải thích dữ liệu", brief: "UI chỉ đọc file, phân trang, so sánh cặp và giải thích contract.", tech: ["Python http.server", "Vanilla JS / CSS", "SQLite read-only"],
      inputs: [["Approved data root", "File SQLite/JSON/JSONL/text trong phạm vi được phép."]],
      outputs: [["Live Data Explorer", "Preview có masking mặc định, pair comparison và modal schema."], ["Handoff cho reviewer / training owner", "Hiểu provenance, cấu trúc và các giới hạn trước khi tạo nhãn."]],
      work: ["JSONL theo byte cursor, SQLite theo trang; không load cả file vào browser.", "API token và Host/Origin guards; phiên Internet thêm Basic auth qua HTTPS tunnel đã duyệt."],
      gates: ["Xác nhận reveal từng file trước khi nhận giá trị gốc.", "Không endpoint ghi, label, training hoặc model inference."],
      caution: "Data Explorer không phải Streamlit review app ở kiến trúc đích. Phiên chia sẻ không phải hệ thống tài khoản/RBAC nhiều người dùng.", source: "src/entity_matching/web.py + ui/data-app.js",
    },
  ];
  const target = [
    {
      id: "L0", group: "Data & Label Factory", title: "Raw ingestion", brief: "Nhập dữ liệu có định danh, scope và quyền sử dụng rõ ràng.", tech: ["Python / Typer", "Pydantic", "Filesystem / PostgreSQL"],
      inputs: [["Raw VTHH + source metadata", "Adapter nguồn phù hợp; CSV/JSONL/XLSX là hướng mở rộng, không mặc định đã hỗ trợ."]], outputs: [["Immutable raw + ingest metadata", "Raw không đổi, checksum, stable row ID, source/tenant scope và quarantine."]],
      work: ["Lưu lineage và metadata nhập; đối soát accepted/quarantine.", "Thêm pandas/Excel reader chỉ khi nguồn yêu cầu."], gates: ["Idempotent; không mất dòng/identity/scope.", "Không silently default tenant bị thiếu."], caution: "Baseline đã có adapter clone catalog riêng. Ingestion tổng quát và PostgreSQL metadata là phạm vi đích.",
    },
    {
      id: "L1", group: "Data & Label Factory", title: "Profile, normalize, extract", brief: "Chuẩn hóa có version và trích thuộc tính có evidence.", tech: ["pandas", "Unicode / regex", "Pydantic / domain config"],
      inputs: [["Raw records + versioned policy", "Tên, đơn vị và thuộc tính quan sát được; không điền giả trường thiếu."]], outputs: [["Canonical entities + views + evidence", "Raw song song normalized; provenance và trạng thái observed/derived/missing/ambiguous."], ["Profile / conservative grouping plan", "Missingness, collisions và grouping phục vụ chống leakage, không phải gold clusters."]],
      work: ["Trích brand/model/unit/pack khi có source span hoặc bằng chứng phù hợp.", "Kiểm normalization collisions và bảo toàn identity keys."], gates: ["Không mất thông tin phân biệt SKU.", "Không coi grouping heuristic là nhãn identity."], caution: "Baseline hiện chỉ có name views, source-backed name/unit evidence và quality/context; chưa có extractor thuộc tính đầy đủ.",
    },
    {
      id: "L2", group: "Data & Label Factory", title: "Hybrid candidate retrieval", brief: "Kết hợp lexical và semantic retrieval để tăng coverage có kiểm chứng.", tech: ["Elasticsearch BM25 / vector", "Sentence Transformers", "Python union / RRF"],
      inputs: [["Canonical entities + frozen encoder", "Có ràng buộc scope/split; encoder và index cùng version."]], outputs: [["Candidate pairs + retrieval provenance", "Union/RRF các nguồn lexical/vector, giữ score/rank/source; chưa phải nhãn."]],
      work: ["Giữ Elasticsearch trong stack đích; phục vụ encoder bằng Python thay TEI ở target runtime.", "Frozen multilingual encoder; kiểm chứng revision, dimension và query/document prefixes trước migration."], gates: ["Đánh giá retrieval trên tập được phép, không dùng held-out test để tune.", "Version encoder/index tương thích, không lẫn tenant/split."], caution: "Hiện baseline dùng SQLite FTS5, không phải Elasticsearch/vector. Exact embedding checkpoint/revision chưa được trang này chốt hay kích hoạt.",
    },
    {
      id: "L3", group: "Data & Label Factory", title: "One-shot, Agent & LLM augmentation", brief: "Cặp thật → compare tools → one-shot LLM → routing → Agent chỉ ca khó; augmentation là nhánh riêng.", tech: ["Python compare tools / router", "Bounded Agent · thiết kế", "LLM adapter / validators"],
      inputs: [["Candidates + evidence + approved policy", "Cặp thật cho LF/Agent, không cần giả định positive; chỉ dùng evidence đúng scope/hash/version."], ["Accepted train-only positive anchors", "Chỉ cho nhánh augmentation sau split/identity checks, không phải điều kiện điều tra cặp thật."]], outputs: [["Real-pair proposals / validated synthetic pairs", "Hai nhánh giữ provenance riêng; evidence/parent/tool/prompt/model versions và reason codes, unknown khi chưa đủ chứng cứ."]],
      work: ["Compare tools chỉ tạo evidence-backed facts; LF/voting là đối chứng riêng, không auto-gold.", "Một lần LLM/pair đề xuất nhãn, sau đó code routing; chỉ ca khó/mâu thuẫn dùng bounded Agent với tools chỉ đọc. Hết budget/tool lỗi/thiếu chứng cứ thì unknown/review.", "Nhánh riêng: LLM sinh biến thể/counterfactual từ positive anchors đã duyệt, chỉ trong train. Tham khảo LEMONADE, không dùng nguyên script chưa audit.", "Hai nhánh ca đơn giản/khó cùng qua validator độc lập → L4 human review/adjudication → QA/gold release; giữ schema cũ và output version/run riêng."], gates: ["Mọi proposal có scope/hash/lineage và bằng chứng; JSON hợp lệ không đủ chứng minh identity.", "Agent có tool allowlist/budget và chỉ là escalation. So ONE_SHOT/CASCADE_AGENT trước promotion; confidence hay nhiều Agent đồng ý không đủ auto-accept.", "Counterfactual phải đổi identity key; không coi candidate BM25 chưa nhãn là positive anchor.", "Không leakage từ held-out gold; provider/payload cần được duyệt riêng."], caution: "Cascade đã chốt 23/10/2026 tại docs/candidate-to-gold-flow.md, chưa có labeling/Agent/provider/model calls. Agent không nằm trong inference L8, không tự quyết gold và không chạy mọi cặp.",
    },
    {
      id: "L4", group: "Data & Label Factory", title: "Human review & QA", brief: "Reviewer xác minh nhãn, xử lý bất đồng và audit chất lượng.", tech: ["Streamlit → FastAPI", "PostgreSQL", "SQLAlchemy / Alembic"],
      inputs: [["Candidates / weak proposals + audit samples", "Bằng chứng hai phía, uncertainty và mẫu audit không chỉ các cặp dễ."]], outputs: [["Reviewed labels + revisions", "match/non_match/unknown, reviewer/adjudication history và evidence."], ["QA reports + independent gold", "Audit chất lượng nhãn và gold được cô lập theo policy."]],
      work: ["UI gọi backend cho task assignment, business rules và authorization; không ghi DB trực tiếp.", "Lưu transaction/revision; phân biệt gold đã duyệt với silver proposals."], gates: ["Policy identity rõ ràng và có adjudication.", "Không promotion khi audit/độ đồng thuận chưa đạt gate đã định trước."], caution: "Review stack này là thiết kế đích, chưa được thay bằng tài khoản viewer hoặc nút reveal của Data Explorer.",
    },
    {
      id: "L5", group: "Offline Learning", title: "Versioned dataset snapshots", brief: "Đóng gói gold, silver, unlabeled và split chống leakage.", tech: ["JSONL / Parquet", "PyArrow", "Manifest / hashes"],
      inputs: [["Label revisions + entities + lineage", "Accepted revisions từ review và evidence/record versions cố định."]], outputs: [["Train / validation / test snapshots", "Phân biệt gold/silver/unlabeled, label provenance và immutable manifest."]],
      work: ["Split theo identity/tenant/time phù hợp task; khóa parent trước augmentation.", "JSONL để inspect, Parquet cho batch training; artifacts trên filesystem volume."], gates: ["Không entity/parent overlap trái policy giữa splits.", "Held-out test gold không tham gia chọn rule/prompt/threshold/checkpoint."], caution: "Baseline publication không đồng nghĩa training snapshot. Hiện chưa có gold/labels/splits; Parquet/PyArrow chưa thuộc output baseline.",
    },
    {
      id: "L6", group: "Offline Learning", title: "Train pair matcher", brief: "Học quyết định từng cặp, không buộc một query chỉ có một positive.", tech: ["PyTorch", "Hugging Face Transformers", "MLflow"],
      inputs: [["Versioned train / validation data", "Gold/weak/unlabeled có QA masks và nguồn nhãn tách biệt."]], outputs: [["Checkpoint + run lineage", "Model/config/seeds, dataset version và experiment metrics."]],
      work: ["Pair classifier đa ngôn ngữ, sigmoid từng cặp; retrieval encoder giữ frozen trong MVP.", "Training job riêng, có baseline/ablation trước thí nghiệm bán giám sát."], gates: ["Tái lập run và kiểm tra bias/label quality.", "Không train trên unknown như negative hoặc tune theo test gold."], caution: "Teacher–student/EMA là hướng thử nghiệm, không phải hiệu quả đã chứng minh. Chưa có trained matcher trong baseline.",
    },
    {
      id: "L7", group: "Offline Learning", title: "Evaluate & promotion", brief: "Đo retrieval và decision riêng; release cần gate, không chỉ có checkpoint.", tech: ["scikit-learn / pandas", "Grouped bootstrap", "MLflow versions"],
      inputs: [["Frozen model + evaluation snapshots", "Validation để chọn threshold/calibration; test độc lập cho đánh giá cuối."]], outputs: [["Evaluation report + approved release", "Metrics theo scope/slice, uncertainty và version đủ điều kiện deploy/rollback."]],
      work: ["Đo candidate recall riêng khỏi precision/recall của matcher trên gold.", "Lưu params/metrics/checkpoint/lineage và approval gates rõ ràng."], gates: ["Threshold/checkpoint khóa trước final test.", "Registry version không tự động được coi là production approval."], caution: "Không có số precision/recall đáng tin chỉ từ QA PASS hoặc BM25 score. Trang này không công bố metric model.",
    },
    {
      id: "L8", group: "Online Serving & Feedback", title: "Python inference service", brief: "Phục vụ retrieval + matcher qua contract versioned, có rollback.", tech: ["FastAPI / Uvicorn", "Sentence Transformers / PyTorch", "Docker Compose"],
      inputs: [["Request + scope + approved model/index", "Request/response Pydantic; adapter hệ thống hiện có qua contract đã kiểm thử."]], outputs: [["Ranked candidates + pair decisions", "Scores/abstain, model/index versions và provenance phục vụ vận hành."]],
      work: ["Load model ở vòng đời service; training chạy process riêng.", "Python target runtime thay TEI; giữ retrieval infrastructure Elasticsearch."], gates: ["Auth/scope, latency/resource và regression contract phải đạt trước cutover.", "Có rollback version; không tự gộp VTHH khi chưa được nghiệp vụ phê duyệt."], caution: "Data Explorer dùng http.server chỉ để đọc dữ liệu, không phải FastAPI inference. no_accepted_candidate không chứng minh không có match trong toàn catalog.",
    },
    {
      id: "L9", group: "Online Serving & Feedback", title: "Feedback & drift", brief: "Đưa lỗi vận hành về review, không tự sửa gold hoặc tự train lại.", tech: ["Structured logs", "PostgreSQL feedback", "Java / Micrometer hiện có"],
      inputs: [["Reviewed operational feedback + drift signals", "Feedback theo quyền sử dụng và policy riêng tư, không log raw không kiểm soát."]], outputs: [["Review tasks → L4", "Mẫu lỗi/khó cần xác minh; revision mới chỉ sau review và QA."]],
      work: ["Theo dõi thay đổi dữ liệu và lỗi theo scope/slice.", "Feedback đi qua L4 → L5 → training/evaluation/release, không bỏ qua gates."], gates: ["Không biến feedback chưa duyệt thành gold.", "Log hạn chế, giữ privacy và version lineage."], caution: "Prometheus/Grafana là mở rộng khi cần vận hành; feedback không kích hoạt tự động retraining hay thay checkpoint production.",
    },
  ];
  const AGENT_STEPS = [
    {
      id: "investigate", label: "L3 · Agent", group: "Agent hỗ trợ nhãn cặp thật", title: "Agent điều tra & đề xuất nhãn", brief: "Sau one-shot và routing, một Agent chỉ điều tra ca khó bằng tools chỉ đọc để đề xuất match/non_match/unknown.", tech: ["Python bounded controller", "Pydantic contracts dự kiến", "Scoped read-only tools"], source: "docs/agent-assisted-labeling-plan.md",
      inputs: [["Real candidate pair + scoped references", "Hai entity từ approved snapshot; giữ source/tenant và record/evidence hashes. Không suy nhãn từ BM25; không cần positive anchor để điều tra cặp thật."], ["Approved identity/access policy + budget", "Policy SKU/family phải rõ; scope thiếu là lỗi. Provider/model và payload cần duyệt trước model call."]],
      outputs: [["Label proposal · contract dự kiến", "proposal_label=match/non_match/unknown, evidence refs, supporting/conflicting/missing facts, reason codes, model/prompt/tool versions, run status và budget accounting. Không sửa label=null của baseline."]],
      work: ["lookup_record và get_source_evidence lấy allowlisted fields trong đúng snapshot/tenant scope; compare_attributes kiểm mã/số/đơn vị bằng rules xác định.", "Controller kiểm lại allowlist/quyền ở mỗi tool call; không tin model tự khai đã gọi tool. Raw/evidence là untrusted data, không phải instructions.", "Khóa max_steps, max_tool_calls, timeout_s, max_retries, max_tokens và max_cost trước pilot; không multi-agent trong MVP."],
      gates: ["Không tùy ý SQL, shell, filesystem path, URL hoặc tool ghi; không mở rộng tenant/source scope.", "Tool error, hết budget, missing/conflicting evidence → unknown/review; không fallback match/non_match.", "Không dùng held-out gold/test để chọn rules/prompts/thresholds/checkpoints hoặc tạo examples. Không dùng self-reported confidence làm điều kiện accept."],
      caution: "Chỉ là plan, chưa triển khai controller/tools/proposal schema hoặc gọi model. Consent Explorer không cho phép gửi raw tenant sang LLM; logs chỉ references/counts đã redacted, không raw rows/credentials. Không lưu private chain-of-thought.",
    },
    {
      id: "validate", label: "L3 · Gate", group: "Agent hỗ trợ nhãn cặp thật", title: "Validator & chuyển review", brief: "Kiểm contract, scope, hashes, evidence và budget; kiểm tra hợp lệ không đồng nghĩa nhãn đúng.", tech: ["Python deterministic checks", "validate_proposal · dự kiến", "Versioned policy / reasons"], source: "docs/agent-assisted-labeling-plan.md",
      inputs: [["Agent proposal + authorized trace references", "Evidence/tool outputs có version, locks/policy và trạng thái run/budget."]],
      outputs: [["Valid proposal / reject / unknown / review", "Reason codes và review routing. Tách proposal_label khỏi run_status; lỗi xử lý không biến thành non_match."]],
      work: ["Kiểm schema và explicit scope, record/evidence hashes, source snapshots và tool versions.", "Đối chiếu evidence nguồn và policy constraints, không chỉ hỏi lại Agent/generator có đúng không.", "Thiếu thuộc tính phân biệt identity hoặc stale references thì reject/review, không cho proposal giả mạo vượt gate."],
      gates: ["Không coi schema valid, QA PASS, confidence hay nhiều Agent đồng ý là ground truth.", "Unknown là kết quả hợp lệ; không ép nhãn để tăng coverage.", "Validator không có quyền sửa raw, labels/gold hoặc tự chạy training."],
      caution: "Deterministic validator cho Agent proposals chưa được xây. Fabricated fixture tests cho scope/hash/tool failures/prompt injection phải có trước pilot; Agent không được tự phê duyệt output của mình.",
    },
    {
      id: "review", label: "L4 · QA", group: "Agent hỗ trợ nhãn cặp thật", title: "Human review & pilot A/B/C", brief: "Reviewer audit/adjudicate đề xuất; đo chất lượng và công review trước khi giữ Agent.", tech: ["Streamlit / FastAPI dự kiến", "PostgreSQL revisions", "Independent evaluation protocol"], source: "docs/agent-assisted-labeling-plan.md",
      inputs: [["Real-pair proposals + evidence + audit samples", "Proposal qua validator, cặp khó và mẫu ngẫu nhiên. Reference/adjudication độc lập, không mặc định rationale của Agent đúng."]],
      outputs: [["Reviewed revisions + pilot report", "Accepted/rejected/overridden theo policy; nhãn/gold chỉ được nhận theo quy trình QA. L5 snapshot và L6 training vẫn là gates triển khai riêng."]],
      work: ["So sánh HUMAN_ONLY, ONE_SHOT, CASCADE_AGENT (one-shot + routing, Agent chỉ ca khó); B/C cùng model/revision/policy/snapshot và quyền evidence, không cấp C thêm data.", "Đo chất lượng theo slice, coverage/unknown/override, công review và latency/token/cost trên mỗi nhãn đúng được chấp nhận; tính cả one-shot trước escalation và failures/adjudication.", "Chỉ giữ Agent nếu hơn B về nhãn hoặc giảm công review ở mức chất lượng/budget định trước; nếu không thì giữ one-shot + tools + review đơn giản hơn."],
      gates: ["Khóa sampling/prompt/rules/budget/gates trên development trước final test; held-out gold cô lập khỏi Agent.", "Retrieval recall đo riêng, không suy từ các pairs đã retrieve; không giấu unknown để tăng accuracy.", "Không tự retrain, merge entities hoặc thay gold; feedback đi qua L4/L5 và approval."],
      caution: "Pilot chưa chạy, chưa có metric chứng minh Agent hiệu quả trên VTHH. Không auto-accept bằng confidence/đa số Agent; provider/model/budget chưa chốt và không thay review bằng nút reveal của Explorer.",
    },
  ];
  const CASCADE_STEPS = [
    {
      id: "lock", summary: "Nguồn, policy và quyền đã được duyệt.", label: "01 · Khóa", title: "Snapshot + policy + quyền truy cập được khóa", brief: "Chốt nguồn, identity policy, scope và quyền xử lý trước bất kỳ model call nào.", tech: ["Versioned policy", "Manifest / SHA-256", "Access gates"],
      inputs: [["Snapshot nguồn + policy/access approval", "Nguồn complete, tenant rõ ràng; identity level và quyền gửi payload cần được duyệt riêng."]],
      outputs: [["Locked source / policy / access references", "Giữ version/hash và allowlist; không thay dữ liệu gốc hoặc tự duyệt policy."]],
      work: ["Kiểm snapshot/evidence locks và phân quyền bằng code; thiếu scope thì dừng.", "Khóa sampling/development/held-out protocol trước tune; không dùng gold để chọn prompt/rules."],
      gates: ["Policy sellable_sku hiện còn provisional: chưa đủ để gán nhãn thật.", "Quyền xem Explorer không phải quyền gửi raw tenant sang LLM/provider."],
      caution: "Thiết kế chưa triển khai. Agent không tự đổi policy/quyền, truy cập gold hoặc bỏ qua khóa nguồn.",
    },
    {
      id: "retrieval", summary: "Tìm cặp đáng xem; chưa quyết định match.", label: "02 · Retrieve", title: "Retrieval bằng code xác định", brief: "Lấy cặp đáng xem bằng thuật toán có version; không dùng Agent quyết định mọi bước retrieval.", tech: ["SQLite FTS5 / BM25", "Lexical v2 · kế hoạch", "Deterministic ranking"],
      inputs: [["Locked catalog + query selection", "Chỉ nguồn và tenant được cho phép; corpus và query population được công bố rõ."]],
      outputs: [["Directed candidate hits", "Entity references, rank/score và retrieval lineage; chưa có nhãn."]],
      work: ["Baseline hiện có BM25 top-10. Lexical v2 dự kiến hai view giữ dấu/không dấu và RRF theo config riêng.", "Loại cùng company trước top-k; giữ tie-break tái lập và đối chứng v0, không thay snapshot cũ."],
      gates: ["Scope/version/lineage đúng; không dùng held-out để tune K hoặc rules.", "Không có candidate không chứng minh catalog-wide absence; coverage không phải recall khi chưa có gold phù hợp."],
      caution: "LEX00 mới có contracts/config, chưa có lexical v2 index/retrieval runtime. Embedding/hybrid không bắt buộc trong đợt lexical này.",
    },
    {
      id: "pairs", summary: "Giữ tham chiếu và bằng chứng nguồn.", label: "03 · Evidence", title: "Candidate pairs + evidence", brief: "Giữ identity, tenant, raw references và bằng chứng nguồn; pair chưa phải positive hay negative.", tech: ["candidate_pair.v1", "pair_bundle.v1", "Source evidence"],
      inputs: [["Directed hits + catalog references", "Nguồn/record/evidence hash phải cùng snapshot và scope được phép."]],
      outputs: [["Candidate pairs / pair bundles", "Giữ nguyên tên file, key/type/nullability và label=null, label_status=unlabeled."]],
      work: ["Dedup cặp theo identity keys, không gộp record chỉ vì tên trùng; giữ chiều retrieval.", "Đánh dấu missing/untrusted evidence thay vì coi giá trị thiếu là quan sát được."],
      gates: ["Không same-company/self-pair hoặc reference sai hash.", "Thông tin channel/proposal/trace mới nằm trong artifact nội bộ riêng, không thêm field vào schema output chính."],
      caution: "Điểm BM25/RRF hoặc tên giống không phải nhãn; không sửa label=null của baseline để chứa gold.",
    },
    {
      id: "compare", summary: "Kiểm model, đơn vị và quy cách.", label: "04 · Compare", title: "So sánh thuộc tính bằng tools", brief: "Tools xác định kiểm các thuộc tính có evidence trước khi gọi LLM.", tech: ["Python / rules / Decimal", "Evidence-backed attributes", "Read-only tools"],
      inputs: [["Candidate pair + authorized evidence", "Model/số/đơn vị/pack chỉ được so sánh khi có dữ kiện và semantics phù hợp."]],
      outputs: [["Compatible / conflict / missing / untrusted facts", "Facts và evidence refs cho LLM và reviewer, không phải quyết định ground truth."]],
      work: ["Áp rules versioned; chỉ quy đổi đơn vị khi có bằng chứng và cùng loại đại lượng.", "Không đoán brand/model, không tạo thuộc tính hoặc giá trị để điền chỗ trống."],
      gates: ["Scope/hash đúng, nguồn input có thể kiểm chứng; unknown khi thiếu evidence.", "Không SQL/shell tùy ý, không ghi raw/labels hoặc đọc label store làm evidence."],
      caution: "Tools so sánh thuộc tính đầy đủ là bước runtime riêng chưa triển khai; conflict không tự động trở thành non_match nếu policy/evidence chưa đủ.",
    },
    {
      id: "one-shot", summary: "Một lần LLM đề xuất, không tạo gold.", label: "05 · One-shot", title: "One-shot LLM đề xuất nhãn", brief: "Một lần gọi LLM/pair với policy, evidence và kết quả compare đã chuẩn bị; chưa có vòng tự chọn tool.", tech: ["LLM adapter · dự kiến", "Versioned prompt", "Minimal allowed payload"],
      inputs: [["Policy + evidence bundle + compare facts", "Chỉ field được duyệt; raw/tool text là dữ liệu không tin cậy, không phải lệnh."]],
      outputs: [["Proposal match / non_match / unknown", "Reason codes, evidence refs, model/prompt version và run status; artifact nội bộ, không phải nhãn chính thức."]],
      work: ["Code chuẩn bị payload rồi gọi model một lần; one-shot không tự lookup hay chọn công cụ.", "Provider/model/revision và data-egress approval phải được khóa trước pilot; không truy cập nhãn đúng của cặp."],
      gates: ["Không confidence/JSON-valid nào tự chứng minh label đúng.", "Lỗi model, thiếu evidence hay hết budget không được fallback thành non_match."],
      caution: "Chưa chọn provider/model, chưa gọi LLM. Proposal không sửa candidate_pair.v1/pair_bundle.v1 và không tự trở thành gold.",
    },
    {
      id: "route", summary: "Code tách ca đơn giản và ca khó.", label: "06 · Route", title: "Kiểm tra / phân luồng bằng code", brief: "Tách ca đơn giản và ca khó theo policy/rules đã version; không dùng Agent làm chủ mọi gate.", tech: ["Deterministic router", "Development-only tuning", "Budget / audit sampling"],
      inputs: [["One-shot result + evidence status + locks", "Kiểm tối thiểu contract, quyền/hash và lý do chưa đủ evidence."]],
      outputs: [["Simple / investigate / block or unresolved", "Ca đơn giản bỏ qua Agent; ca khó/mâu thuẫn được điều tra có giới hạn; sai quyền/hash phải BLOCK/REJECT."]],
      work: ["Chốt route rules trên development trước pilot; không chỉ dựa vào self-reported confidence.", "Tính budget tổng cả one-shot và escalation; giữ mẫu audit ngẫu nhiên của ca đơn giản."],
      gates: ["Không cho Agent vòng qua lỗi quyền/source/hash hoặc tự tăng budget.", "Route thresholds chưa được duyệt; không lấy held-out gold/test để chọn chúng."],
      caution: "Invalid output không được route như proposal hợp lệ; giữ lỗi/reason và bounded retry hoặc manual review theo protocol, không ép nhãn.",
    },
    {
      id: "simple", summary: "Giữ proposal, chuyển thẳng validator.", label: "07A · Bypass", title: "Ca đơn giản · bỏ qua Agent", brief: "Giữ proposal và evidence, đi thẳng tới validator độc lập, không auto-accept.", tech: ["No extra model loop", "Same review gates"],
      inputs: [["Proposal đủ điều kiện route đơn giản", "Rules/locks hợp lệ theo protocol đã duyệt, không phải chỉ vì model nói tự tin."]],
      outputs: [["Proposal chuyển validator", "Vẫn là đề xuất; chưa có gold hoặc training label."]],
      work: ["Bỏ qua bước Agent điều tra để tránh trả chi phí vòng lặp không cần thiết.", "Giữ evidence/proposal lineage và mẫu audit để kiểm router có bỏ sót ca khó không."],
      gates: ["Không bỏ qua validator, human review hoặc QA/gold release.", "Cùng tiêu chuẩn phê duyệt gold với nhánh ca khó."],
      caution: "Đơn giản không có nghĩa chắc đúng; không auto-gold theo confidence, tên giống hoặc nhiều Agent đồng ý.",
    },
    {
      id: "agent", summary: "Tools chỉ đọc, budget cố định.", label: "07B · Escalate", title: "Ca khó · bounded Agent điều tra", brief: "Một Agent chọn tools chỉ đọc để kiểm tra missing/conflicting evidence trong budget đã khóa.", tech: ["Python bounded controller", "LLM + scoped tools", "No label writes"],
      inputs: [["Hard pair + prior proposal + authorized evidence", "Cùng source/tenant/policy permissions với one-shot; không cấp thêm gold hoặc scope mới."]],
      outputs: [["Revised proposal / unknown + run status", "Evidence refs và supporting/conflicting/missing facts, không quyết định phê duyệt cuối."]],
      work: ["lookup_record, get_source_evidence, compare_attributes do controller kiểm allowlist và scope ở mỗi call.", "Khóa max_steps, max_tool_calls, timeout_s, max_retries, max_tokens và max_cost; ghi trace redacted, không private chain-of-thought."],
      gates: ["Không SQL/shell/URL tùy ý, không sửa policy, raw, labels hoặc gold.", "Timeout/tool error/hết budget/thiếu bằng chứng → unknown/review; Agent không tự approve output."],
      caution: "Một Agent cho ca khó, không multi-agent full flow. Tool access và vòng lặp có lợi hay không phải đo bằng pilot, không mặc định tối ưu.",
    },
    {
      id: "validator", summary: "Code kiểm hợp đồng và bằng chứng.", label: "08 · Validate", title: "Validator độc lập", brief: "Hai nhánh nhập lại cùng gate bằng code; Agent không được sửa hoặc bỏ qua validator.", tech: ["Deterministic checks", "Scope / hash / evidence", "Fail closed"],
      inputs: [["Proposal từ ca đơn giản hoặc Agent", "Contract, authorized evidence, source/policy/version và run/budget status."]],
      outputs: [["Reviewable proposal / unknown / block", "Tách proposal_label khỏi run_status; quyền/hash/lineage sai không được release."]],
      work: ["Đối chiếu schema, source/tenant/record/evidence hashes và policy constraints.", "Không chỉ hỏi lại LLM có đúng không; giữ reasons cho người review."],
      gates: ["Schema valid không chứng minh label đúng; validator không truy cập nhãn đúng để phân xử.", "Unknown còn hợp lệ có thể chuyển human review; input không được phép phải BLOCK/REJECT."],
      caution: "Validator không tự biến proposal thành gold hoặc tự ghi nhãn; false certainty không được thay cho human/QA gates.",
    },
    {
      id: "human", summary: "Người duyệt quyết định, xử lý bất đồng.", label: "09 · Review", title: "Human review / adjudication", brief: "Người duyệt quyết định theo evidence và policy; bất đồng qua adjudication, thiếu chứng cứ có thể giữ unknown.", tech: ["Human review protocol", "Versioned revisions", "Independent references"],
      inputs: [["Reviewable proposals + source evidence", "Reviewer có quyền kiểm lại nguồn; rationale LLM không thay nguồn hoặc quyết định người."]],
      outputs: [["Approved / revised / unresolved judgments", "Reviewer/revision/evidence lineage; chưa tự thành gold release."]],
      work: ["Đo overrides và công review trên cả ca đơn giản/khó, không chỉ chọn proposal confidence cao.", "Reference evaluation dùng hai reviewer quyết định ban đầu blind với nhau và model, adjudicator xử lý bất đồng."],
      gates: ["Held-out gold độc lập, không làm input cho one-shot/Agent/router/tools hoặc tuning.", "Không biết nhãn đúng thì unresolved, không gán negative vì không tìm ra match."],
      caution: "Human review/revisions backend chưa triển khai. Gold dùng train khác reference held-out; không tự chuyển reference thành training data.",
    },
    {
      id: "gold", summary: "Chỉ công bố judgments qua review và QA.", label: "10 · Gold gate", title: "QA + gold release", brief: "Chỉ judgments đạt annotation/QA protocol mới được công bố thành gold; không gold hóa mọi proposal.", tech: ["QA / audit protocol", "Leakage / consistency gates", "Human approval"],
      inputs: [["Reviewed/adjudicated judgments + lineage", "Policy, evidence, review history và sample/access/split purpose rõ ràng."]],
      outputs: [["Approved gold release / HOLD / unresolved", "Quyết định trên cặp theo policy, không phải đảm bảo tuyệt đối không lỗi hoặc catalog-wide absence."]],
      work: ["Kiểm scope/hash, duplicate/conflicting judgments, evidence, review protocol và leakage; audit chất lượng theo gate đã khóa.", "Unknown/failure không bị đổi thành negative; phát hiện overlap/bất nhất phải HOLD release, không sửa test im lặng."],
      gates: ["Không dùng validator PASS, confidence hoặc agent consensus làm ground truth.", "DevelopmentGold hiện chỉ nhận development; train/test gold exporter cần review contract riêng."],
      caution: "Chưa có gold release runtime hoặc dataset mới. Gold judgments/review metadata riêng, không đổi label=null trong các file candidate/bundle hiện tại.",
    },
    {
      id: "publish", summary: "Mỗi version/run riêng, không ghi đè.", label: "11 · Publish", title: "Output versioned, không ghi đè", brief: "Code xuất bản sau QA, mỗi version/run có output riêng và khóa lineage để so sánh training sau này.", tech: ["Immutable manifest / hashes", "Version / run isolation", "No automatic promotion"],
      inputs: [["QA-approved release + source/config/policy locks", "Output complete khác .partial; artifact references không lẫn snapshot/version."]],
      outputs: [["Versioned candidate/gold references", "Giữ nguyên candidate_pair.v1/pair_bundle.v1; gold judgments và metadata là artifact riêng."]],
      work: ["Candidate: data/experiments/<retrieval_version>/<run_id>/; gold tương lai: data/gold/<gold_version>/<run_id>/; baseline cũ giữ nguyên.", "Từ chối overwrite; resume đúng .partial khi locks khớp; training sau này pin version/run và manifest hash."],
      gates: ["Không tự đổi schema/key/type/nullability, xóa output cũ hoặc chuyển downstream sang run mới.", "Không claim output đã đủ để train: labeled export/loader/splits/training là các bước riêng chưa triển khai."],
      caution: "Chỉ mô tả layout dự kiến; trang này không tạo folder/dataset, ghi nhãn, gọi model hoặc chạy pipeline.",
    },
  ].map((stage) => ({ ...stage, group: "Candidate → gold · flow đã chốt", source: "docs/candidate-to-gold-flow.md" }));
  const LLM_STEPS = [
    {
      id: "generate", label: "L3a", group: "LLM hỗ trợ tạo dữ liệu", title: "LLM generator", brief: "Đề xuất biến thể giữ identity hoặc counterfactual có kiểm soát; chưa phải nhãn tin cậy.", tech: ["LLM provider adapter · tùy chọn", "Versioned prompts", "Structured JSON proposal"],
      inputs: [["Accepted train-only positive anchors", "Positive anchors đã được chấp nhận và khóa split/parent lineage; không lấy candidate BM25 chưa nhãn làm positive."], ["Minimal context + source evidence + identity policy", "Tên/thuộc tính thực sự quan sát được trong phạm vi đã duyệt, policy và prompt version; không gửi toàn bộ raw record."]],
      outputs: [["Synthetic proposals · contract dự kiến", "Biến thể/counterfactual, đề xuất quan hệ, parent IDs, trường thay đổi, evidence references, prompt/model/provider version và reason codes. Chưa phải file/schema đã triển khai."]],
      work: ["Sinh biến thể spacing/viết tắt/đảo cụm khi giữ đủ thuộc tính phân biệt identity.", "Counterfactual chỉ là đề xuất negative khi đã đổi key thực sự quyết định identity theo policy, không chỉ thay cách viết.", "Tham khảo LEMONADE cho serialization/generation; không chạy nguyên script chưa audit. Giới hạn retries/cost, lưu trạng thái lỗi, không fallback nhãn mặc định."],
      gates: ["Cần positive anchors đủ tin và split/parent assignment trước khi augmentation; baseline hiện chưa có labels/gold/splits cho việc này.", "Không dùng held-out gold/test làm ví dụ, sinh dữ liệu hoặc chỉnh prompts.", "Chỉ gọi provider sau khi được duyệt model, payload, quyền dùng dữ liệu và lưu trữ; local hay API hiện chưa chốt."],
      caution: "Đây là slot LLM tùy chọn trong thiết kế, chưa có provider/checkpoint/SDK được chọn hoặc model call trong baseline. Candidate pairs BM25 và output LLM đều không tự trở thành gold.",
    },
    {
      id: "validate", label: "L3b", group: "LLM hỗ trợ tạo dữ liệu", title: "Validator tách khỏi generator", brief: "Kiểm schema, identity, observability và lineage; không tin output chỉ vì JSON parse được.", tech: ["Python / Pydantic dự kiến", "Versioned identity rules", "Evidence / lineage checks"],
      inputs: [["LLM proposals + parent evidence", "Payload đề xuất và source/parent versions từ L3a, không chỉ lời giải thích do LLM tự viết."]],
      outputs: [["Accept / reject / review disposition", "Chấp nhận để đưa vào bước audit, hoặc từ chối/chuyển review kèm reason codes. Accept ở validator không đồng nghĩa gold."]],
      work: ["Kiểm JSON/schema và fields bắt buộc; xác nhận thay đổi thực tế so với parent.", "Kiểm thuộc tính phân biệt identity, đơn vị/quy cách và source evidence theo policy; rút gọn mất thông tin phải abstain/review.", "Đối soát parent IDs, split, prompt/model version; generator và validator tách kênh nhưng không tuyên bố độc lập thống kê."],
      gates: ["Prompt yêu cầu giữ identity không được coi là validator.", "Chung parent không đủ chứng minh positive; đổi token không đủ chứng minh negative.", "Thiếu bằng chứng thì unknown/review, không ép thành match/non_match; lỗi parse/retry không sinh nhãn mặc định."],
      caution: "Validator này là thiết kế cần xây và test bằng fabricated fixtures, không phải validator đã có cho synthetic data. Baseline QA cấu trúc không thay thế kiểm định này.",
    },
    {
      id: "review", label: "L4", group: "LLM hỗ trợ tạo dữ liệu", title: "Human review & QA", brief: "Audit đề xuất và bằng chứng, adjudicate bất đồng trước khi chấp nhận nhãn/snapshot.", tech: ["Streamlit → FastAPI dự kiến", "PostgreSQL revisions", "Review / adjudication policy"],
      inputs: [["Validated proposals + evidence + audit samples", "Đề xuất qua validator cùng lineage, conflict/uncertainty và mẫu audit; không chỉ chọn cặp dễ."]],
      outputs: [["Reviewed labels / measured silver quality", "Revisions có provenance; gold chỉ theo quy trình duyệt độc lập. Downstream tạo versioned snapshots ở L5 trước training L6."]],
      work: ["Reviewer gán match/non_match/unknown theo policy, xem source evidence thay vì chỉ rationale của LLM.", "Lưu reviewer/revision/adjudication; audit silver quality trước khi nhận vào snapshot.", "Tách nhãn đề xuất từ LLM khỏi nhãn được duyệt; LLM không tự đánh giá rồi promotion output của chính nó."],
      gates: ["Gold độc lập phải cô lập; không tune rules/prompts/thresholds/checkpoints theo held-out gold.", "Không tự train lại hoặc tạo gold từ proposal được validator accept.", "Chốt QA/approval gates trước khi đưa dữ liệu vào L5 → L6."],
      caution: "Review/labeling stack chưa được triển khai. Explorer viewer/reveal chỉ cho đọc, không có quyền review/label tự động. Chất lượng phải được đo, không suy từ BM25 hay LLM confidence.",
    },
  ];
  const STACK = [
    ["Điều phối & contracts", "Python ≥3.11 · uv.lock · Typer · Pydantic", "Giữ Python CLI + versioned contracts", "Có trong pyproject.toml/uv.lock; không cần workflow orchestrator mới."],
    ["Chuẩn hóa & evidence", "Python Unicode / casefold · SQLite · JSONL", "pandas · regex/domain rules · Pydantic", "Extractor thuộc tính đầy đủ chưa triển khai; không suy thuộc tính thiếu."],
    ["Candidate retrieval", "SQLite FTS5 / unicode61 · BM25", "Elasticsearch lexical/vector · Sentence Transformers · union/RRF", "Stack đích chọn theo kiến trúc; baseline không gọi Elasticsearch/encoder."],
    ["Labeling & review", "Chỉ candidates chưa nhãn; chưa có review backend", "Python LF/voting · Streamlit → FastAPI · PostgreSQL", "SQLAlchemy/Alembic cho revision; LLM/Snorkel tùy chọn, chưa là dependency."],
    ["One-shot + routing · L3", "Chưa gọi LLM hoặc gán nhãn", "Compare tools → một lần LLM/pair → code routing", "Ca đơn giản không qua Agent nhưng vẫn qua validator/human/QA; provider/payload cần duyệt riêng."],
    ["Agent nhãn cặp thật · L3", "Chưa có Agent/model calls; label=null giữ nguyên", "Chỉ ca khó sau one-shot → bounded read-only controller → independent validator → L4 review/QA", "Chốt cascade 23/10/2026; budget/unknown, không auto-gold; pilot ONE_SHOT/CASCADE_AGENT trước promotion."],
    ["LLM tạo dữ liệu · L3", "Chưa gọi LLM; chưa có positive anchors/splits cho augmentation", "LLM adapter tùy chọn · prompts có version → validator → review/QA", "Chưa chốt provider/model/local hay API. Proposal không phải gold; quyền gửi dữ liệu cần duyệt riêng."],
    ["Snapshots", "SQLite · JSONL · JSON reports / hashes", "JSONL + Parquet/PyArrow · filesystem volume", "Baseline published không phải labeled training split; object storage chưa bắt buộc."],
    ["Training & đánh giá", "Chưa có model đã train hoặc gold metrics", "PyTorch / Transformers · scikit-learn · MLflow", "Pair matcher sigmoid từng cặp; semi-supervised là hướng thí nghiệm."],
    ["Web & serving", "Python http.server · HTML/CSS/Vanilla JS", "FastAPI/Uvicorn · Python model runtime · Docker Compose", "Explorer chỉ đọc; không nhầm với inference API hoặc Streamlit review app."],
    ["Kiểm thử & lineage", "pytest · Ruff · Node built-in tests · SHA-256", "Giữ invariants/contracts · evaluation/promotion gates", "Fabricated fixtures; không lấy raw data vào tests hoặc dùng held-out gold để tune."],
  ];
  const MODES = {
    baseline: { name: "Baseline hiện tại", status: "Đã có code", caption: "9 block đang có trong repo: source lock → data foundation → lexical BM25 → pairs chưa nhãn → QA/publication → UI chỉ đọc. Không có bước labeling/training/inference model trong luồng này.", stages: baseline },
    target: { name: "Kiến trúc đích L0–L9", status: "Stack đích · thiết kế", caption: "10 tầng theo thiết kế 16/10/2026; cascade chốt 23/10/2026: compare tools → one-shot LLM → routing → Agent chỉ ca khó → validator → human review/QA → gold release versioned. Augmentation train-only riêng. Chưa triển khai labeling runtime; schema output cũ giữ nguyên.", stages: target },
  };
  function modeInfo(mode) {
    return Object.hasOwn(MODES, mode) ? MODES[mode] : null;
  }
  function getStage(mode, id) {
    return modeInfo(mode)?.stages.find((stage) => stage.id === id) || null;
  }
  function chips(values) {
    return `<span class="flow-chips">${values.map((value) => `<span>${escape(value)}</span>`).join("")}</span>`;
  }
  function renderBoard(mode) {
    const info = modeInfo(mode);
    if (!info) return "";
    const groups = [...new Set(info.stages.map((stage) => stage.group))];
    return groups.map((group, index) => {
      const stages = info.stages.filter((stage) => stage.group === group);
      return `<section class="flow-lane" aria-labelledby="lane-${index}"><div class="flow-lane-heading"><span>0${index + 1}</span><h3 id="lane-${index}">${escape(group)}</h3></div><ol class="flow-nodes" start="${info.stages.indexOf(stages[0]) + 1}">${stages.map((stage) => `<li class="flow-node"><button type="button" data-stage="${escape(stage.id)}" aria-haspopup="dialog" aria-controls="flow-dialog"><span class="flow-node-top"><span class="flow-node-id">${escape(stage.id)}</span><span class="flow-badge${mode === "target" ? " flow-badge-target" : ""}">${escape(info.status)}</span></span><strong class="flow-node-title">${escape(stage.title)}</strong><span class="flow-node-brief">${escape(stage.brief)}</span>${chips(stage.tech)}<span class="flow-node-output">OUT / ${escape(stage.outputs[0][0])}</span><span class="flow-node-open">Xem input, output & gate <span aria-hidden="true">↗</span></span></button></li>`).join("")}</ol>${index < groups.length - 1 ? `<div class="flow-lane-connector">Tiếp: ${escape(groups[index + 1])}</div>` : ""}</section>`;
    }).join("") + (mode === "target" ? '<div class="flow-feedback">↶ L9 → L4: feedback quay lại review/QA; không tự sửa gold hoặc tự retrain.</div>' : "");
  }
  function renderDetail(mode, id) {
    const stage = getStage(mode, id);
    return stage ? renderStageDetail(stage, modeInfo(mode), mode !== "baseline") : null;
  }
  function renderLlmDetail(id) {
    const stage = LLM_STEPS.find((entry) => entry.id === id);
    return stage ? renderStageDetail({ ...stage, id: stage.label }, { name: "Vai trò LLM · kiến trúc đích", status: "Tùy chọn · chưa triển khai" }, true) : null;
  }
  function renderLlmFlow() {
    return renderSubflow(LLM_STEPS, "llm-step");
  }
  function renderAgentDetail(id) {
    const stage = AGENT_STEPS.find((entry) => entry.id === id);
    return stage ? renderStageDetail({ ...stage, id: stage.label }, { name: "Agent nhãn cặp thật · kiến trúc đích", status: "Đã thêm vào plan · chưa triển khai" }, true) : null;
  }
  function renderAgentFlow() {
    return renderSubflow(AGENT_STEPS, "agent-step");
  }
  function renderCascadeDetail(id) {
    const stage = CASCADE_STEPS.find((entry) => entry.id === id);
    return stage ? renderStageDetail({ ...stage, id: stage.label }, { name: "Candidate → gold · cascade đã chốt", status: "Đã chốt flow · chưa triển khai runtime" }, true) : null;
  }
  function renderCascadeFlow() {
    const nodes = (stages) => `<ol class="flow-nodes">${stages.map((stage) => `<li class="flow-node"><button type="button" data-cascade-step="${escape(stage.id)}" aria-haspopup="dialog" aria-controls="flow-dialog"><span class="flow-node-top"><span class="flow-node-id">${escape(stage.label.split(" · ")[0])}</span></span><strong class="flow-node-title">${escape(stage.title)}</strong><span class="flow-node-brief">${escape(stage.summary)}</span><span class="flow-node-open" aria-hidden="true">↗</span></button></li>`).join("")}</ol>`;
    return `<div class="cascade-flow">${nodes(CASCADE_STEPS.slice(0, 6))}<aside class="cascade-blocked"><strong>BLOCK / REJECT</strong> nếu sai quyền, snapshot hoặc hash.</aside><div class="cascade-branches" role="group" aria-label="Hai nhánh thay thế sau routing"><section><h3>Ca đơn giản · không cần Agent</h3>${nodes([CASCADE_STEPS[6]])}</section><section><h3>Ca khó / mâu thuẫn · điều tra có giới hạn</h3>${nodes([CASCADE_STEPS[7]])}</section></div><p class="cascade-rejoin">↓ Cùng qua validator → người duyệt → QA. Không auto-accept.</p>${nodes(CASCADE_STEPS.slice(8))}</div>`;
  }
  function renderSubflow(stages, attribute) {
    return `<ol class="flow-nodes">${stages.map((stage) => `<li class="flow-node"><button type="button" data-${attribute}="${escape(stage.id)}" aria-haspopup="dialog" aria-controls="flow-dialog"><span class="flow-node-top"><span class="flow-node-id">${escape(stage.label)}</span><span class="flow-badge flow-badge-target">Thiết kế · chưa triển khai</span></span><strong class="flow-node-title">${escape(stage.title)}</strong><span class="flow-node-brief">${escape(stage.brief)}</span>${chips(stage.tech)}<span class="flow-node-open">Xem input, output & gate <span aria-hidden="true">↗</span></span></button></li>`).join("")}</ol>`;
  }
  function renderStageDetail(stage, info, planned) {
    if (!stage) return null;
    const definitions = (values) => `<dl>${values.map(([name, meaning]) => `<dt>${escape(name)}</dt><dd>${escape(meaning)}</dd>`).join("")}</dl>`;
    const list = (values) => `<ul>${values.map((value) => `<li>${escape(value)}</li>`).join("")}</ul>`;
    const source = stage.source || "docs/entity-matching-end-to-end-architecture-plan.md";
    return {
      title: `${stage.id} · ${stage.title}`,
      subtitle: `${info.name} / ${stage.group}`,
      body: `<article class="flow-detail"><p class="flow-detail-intro">${escape(stage.brief)}</p><div class="flow-detail-meta"><span class="flow-badge${planned ? " flow-badge-target" : ""}">${escape(info.status)}</span></div><h3>Công nghệ ${planned ? "trong thiết kế · chưa triển khai đầy đủ" : "đang dùng trong code"}</h3>${chips(stage.tech)}<div class="flow-detail-columns"><section><h3>Input · nhận gì?</h3>${definitions(stage.inputs)}</section><section><h3>Output · bàn giao gì?</h3>${definitions(stage.outputs)}</section></div><h3>Block thực hiện những gì?</h3>${list(stage.work)}<h3>Gate · điều kiện chuyển bước</h3>${list(stage.gates)}<aside class="flow-detail-caution"><h3>Ranh giới & lưu ý</h3><p>${escape(stage.caution)}</p></aside><p class="flow-detail-source">Đối chiếu: <code>${escape(source)}</code>. Mô tả hợp đồng, không xác nhận một run cụ thể đã đạt gate.</p></article>`,
    };
  }
  function renderStack() {
    return `<div class="flow-stack-scroll" role="region" aria-label="Bảng công nghệ, cuộn ngang trên màn hình nhỏ" tabindex="0"><table class="flow-stack-table"><caption>Stack baseline thực tế so với stack đích đã chọn trong thiết kế</caption><thead><tr><th scope="col">Khối</th><th scope="col">Baseline · đã có</th><th scope="col">Đích · đã chọn thiết kế</th><th scope="col">Ranh giới triển khai</th></tr></thead><tbody>${STACK.map((row) => `<tr>${row.map((value, index) => index === 0 ? `<th scope="row">${escape(value)}</th>` : `<td>${escape(value)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  }
  const api = { modeInfo, getStage, renderBoard, renderDetail, renderLlmFlow, renderLlmDetail, renderAgentFlow, renderAgentDetail, renderCascadeFlow, renderCascadeDetail, renderStack };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.EntityLabFlow = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
