# Live Data Explorer — đọc dữ liệu thật

## Khởi động

Chạy tại repository root, dùng môi trường đã khóa của project:

```powershell
uv sync --locked
uv run --locked emlab serve-data --data-dir data --port 8787
```

Mở `http://127.0.0.1:8787`. Dừng bằng Ctrl+C trong terminal chạy server.
Không mở `data.html` bằng `file://`: trang này cần backend. Không cần npm, CDN,
dịch vụ database ngoài hoặc internet. UI assets lấy từ checkout `ui/`; không
đóng gói assets trong wheel Python hiện tại.

`--data-dir` là root filesystem được cho phép đọc, không phải tenant scope suy
diễn. Mặc định root là `data/` trong thư mục chạy lệnh. Có thể chỉ định hẹp hơn,
ví dụ `--data-dir data/baseline/real_catalog_v0_published`. Server không có tuỳ
chọn bind public/LAN; luôn chỉ bind `127.0.0.1`. Đổi port nếu port đang bận.

Sau khi cập nhật code Python, dừng server cũ bằng Ctrl+C rồi chạy lại; backend
không có hot reload. Không chạy nhiều phiên trên cùng cổng. Tải lại trang để
lấy assets và session token của phiên mới.

## Web hiển thị gì?

- **Data files:** inventory thực tế của thư mục, kích thước file và điều hướng
  vào/ra. Mặc định đi thẳng tới `baseline/real_catalog_v0_published` nếu có.
- **SQLite:** schema, danh sách bảng, columns/types/primary keys, đọc các hàng
  thật theo trang và lọc `column = value`. Không có SQL console hoặc lệnh ghi.
- **JSON:** xem object/scalar hoặc phân trang top-level array.
- **JSONL:** parse từng dòng từ byte cursor, đi tới/lùi các trang đã đọc. Không
  materialize cả file hoặc dừng cố định ở prefix 1.000 hàng như bản HTML offline.
- **Text liên quan:** Markdown, TXT, log, CSV, YAML được đọc từng trang dòng UTF-8.
  CSV/YAML là text view, không diễn giải thành bảng/domain policies mới.
- **Chi tiết record:** nhấn ↗ để xem nguyên record trả về, gồm identity/scope,
  quality và evidence khi nguồn có chúng; không tự bổ sung tenant thiếu.
- **Snapshot overview:** counts và biểu đồ từ aggregate reports được đối soát.
  Không có report hợp lệ thì hiển thị “—”, tuyệt đối không fallback mock.
- **So sánh cặp:** ở thư mục snapshot, chọn **So sánh cặp** trên menu hoặc mở
  `candidate_pairs.jsonl`, rồi xác nhận **Hiện nội dung nhạy cảm**. Backend lấy
  từng trang cặp từ JSONL và lookup hai phía trong `catalog.sqlite3.records`
  theo `entity_id`; đối soát tenant scope, record hash và evidence hash, không
  join theo tên giống nhau. Không cần load/export cả catalog hoặc tạo bảng mới.
- Mỗi cặp hiển thị **tên hàng A/B**, **đơn vị tin cậy**, quality flags, chiều
  retrieval A → B/B → A, rank và BM25. Nhấn **Evidence & chi tiết** để xem
  nguồn bảng/cột/dòng, trạng thái observed/missing/untrusted, identity, scope,
  hash, policy và record JSON. Đơn vị raw chỉ ở phần chi tiết, ghi rõ chưa xác
  nhận độ tin cậy; không thay thế đơn vị trusted bị thiếu bằng giá trị raw.

Màn hình cặp dùng các artifacts hiện có trong cùng thư mục; thiếu file hoặc
reference/scope/hash không khớp sẽ dừng trang và báo lỗi đã khử giá trị nhạy cảm,
không fallback demo. `pair_bundles.jsonl` cũng hiển thị bằng thẻ so sánh khi hợp
đồng hợp lệ, nhưng là nội dung bundle đã lưu, không lookup lại SQLite. Hai chế
độ đều là candidate **chưa nhãn**, không phải xác nhận matching/gold.

Các thư mục `.partial` được xem để **audit**, luôn có cảnh báo và không có
overview published. Việc xem trực tiếp không biến attempt lỗi thành snapshot
được xuất bản hoặc một corpus nghiên cứu độc lập.

## Hiểu dữ liệu và giới hạn baseline

- Banner **BASELINE BM25 · PAIRS CHƯA NHÃN** luôn hiển thị ở các màn hình;
  modal chi tiết cặp cũng nhắc lại cảnh báo. Dữ liệu thật không đồng nghĩa
  kết quả matching đã được xác nhận. BM25 hiện chỉ dựa tên VTHH; pair có thể
  sai/bỏ sót, chất lượng chưa được bảo đảm và chưa có gold để công bố
  precision/recall. Không dùng để tự động gộp VTHH hoặc làm nhãn training.
- Menu **Hiểu dữ liệu** giải thích luồng input → BM25 retrieval → output,
  record/query/hit/pair, quan hệ nhiều cặp, QA kỹ thuật và các bước nghiên cứu
  tiếp theo chưa triển khai. Input chính là `clone.sqlite3` / `entities.jsonl`;
  output chính là `pair_bundles.jsonl`, `candidate_pairs.jsonl`,
  `retrieval_hits.jsonl`. Corpus/index/evidence/checkpoints/locks/reports là
  các artifact hỗ trợ, không phải nhiều dataset matching độc lập.
- Mỗi file có badge vai trò và mục **Giải thích dữ liệu & cách đọc file**:
  nội dung, đơn vị mỗi dòng, fields đáng chú ý và điều không được suy ra. Khi
  đổi bảng SQLite, giải thích cập nhật cho bảng đang xem nếu có mô tả.
- Mô tả theo quy ước baseline v0, không phải kiểm chứng nội dung chỉ bằng tên
  file. `manifest.json` có thể là nguồn `clone.v1` hoặc output
  `baseline_snapshot.v1`; cần đọc schema. File nguồn có thể nằm ngoài data root,
  không được tự mở/copy. File/bảng lạ không được tự đoán hợp đồng hoặc tenant.
- QA PASS/complete không chứng minh pair đúng nghiệp vụ; coverage không phải
  recall. Các hướng lexical + semantic, thuộc tính đáng tin, reranker/verifier
  và review/gold độc lập chỉ là bước tiếp theo, không tự đảm bảo cải thiện.
  Không dùng held-out gold để tuning rules/prompts/thresholds/checkpoints.

Nội dung UI đối chiếu với `docs/catalog-baseline-artifacts.md` và
`docs/catalog-baseline-results.md`; không thay pipeline, policy, raw hoặc nhãn.

## Structure và bàn giao cho người training

Trong **Hiểu dữ liệu**, click block hoặc dùng Enter/Space để mở **modal chi tiết**,
không xổ nội dung xuống trang:

- Ba block luồng **Input → Retrieval → Output**: đơn vị entity/query/hit/pair,
  biến đổi tên, hướng retrieval và những bước chưa triển khai.
- Tất cả 29 block file (kể cả các file hỗ trợ): hợp đồng
  schema/version, đơn vị mỗi sample, bảng trường/type/nullability/ràng buộc,
  ý nghĩa và cách dùng cho training, ví dụ JSON giả, join keys và đối soát.
  Thẻ chỉ giữ tóm tắt; schema, bảng và ví dụ chỉ render khi mở modal.
- Khi duyệt file, mục **Giải thích dữ liệu & cách đọc file** cũng có phần
  nút **Structure, ví dụ giả & cách dùng cho training** mở cùng modal tương ứng.

Modal có tiêu đề/nút đóng cố định, nội dung cuộn riêng và responsive trên mobile.
Đóng bằng **X**, **Esc** hoặc click nền bên ngoài. Tab/Shift+Tab ở trong modal;
đóng sẽ trả focus về block vừa chọn và giữ nguyên vị trí/bố cục trang nền.
Nội dung được xoá khi đóng, mở block khác bắt đầu từ đầu, không giữ chi tiết cũ.
Block **Bàn giao cho người training model** cũng mở tài liệu trong modal riêng.

Ví dụ là fabricated, hash là placeholder, không phải raw data/gold/training
fixtures của một run thật. Projection nguồn/metadata rút gọn được ghi rõ;
không tự đoán toàn bộ DDL clone hoặc schema nested metadata chưa được định nghĩa.
Schema dictionary đối chiếu `schemas.py`, `catalog/contracts.py`, `source.py`,
`foundation.py` và `pipeline.py`; đây là tài liệu version baseline v0, không tự
introspect hoặc xác nhận nội dung của file chỉ theo tên.

Phần **Bàn giao cho người training model** phân biệt input tiềm năng, target
`label=null`, provenance và output BM25; nêu phần còn thiếu: policy/guideline
chốt, nhãn độc lập, leakage-safe splits và đánh giá riêng retrieval/decision.
Không coi candidate là positive, no-hit/quarantine/cross-tenant là negative,
hoặc candidate graph là identity clusters đã xác nhận. Random split theo dòng
pair có thể rò rỉ entity/identity; held-out gold không dùng tuning. Đây chỉ là
hướng dẫn yêu cầu bước tiếp theo, không tạo labels, split hoặc pipeline training.

Mở/đóng guide không gọi API nghiệp vụ và không cần bật hiển thị nhạy cảm.

## Flow xử lý và công nghệ

Menu **Flow xử lý** mở trang riêng `/flow.html` trên cùng server; cần khởi động
lại backend sau khi thêm route. Có thể mở `/flow.html#target` để đi thẳng tới
kiến trúc đích, hoặc `#baseline` cho hiện trạng. Trang chỉ dùng assets nội bộ,
không gọi business API, đọc raw, thực thi pipeline hay tải model/CDN.

- **Baseline hiện tại:** 9 block từ source lock, preflight, context/quality,
  normalized views/evidence, FTS5/query selection, BM25, pairs/bundles,
  QA/publication tới UI đọc dữ liệu. Công nghệ thực tế là Python/Typer/Pydantic,
  SQLite FTS5, JSONL/JSON, HTML/CSS/Vanilla JS; kiểm thử pytest/Ruff/Node.
- **Kiến trúc đích L0–L9:** data/label factory → offline learning → serving và
  feedback về L4. Phân biệt rõ lựa chọn thiết kế từ tài liệu 16/10/2026 với code
  hiện có: Elasticsearch/Sentence Transformers, Streamlit/FastAPI/PostgreSQL,
  Parquet/PyArrow, PyTorch/Transformers và MLflow chưa được coi là đã tích hợp.
- **Đọc nhanh (23/10/2026):** Flow candidate → gold là nội dung chính. Mỗi bước
  chỉ có tên + một câu tóm tắt; input/output/gates vẫn nằm trong modal. Agent,
  augmentation, kiến trúc, stack và handoff chuyển sang mục **Tìm hiểu thêm**,
  mặc định thu gọn; link hash mở đúng mục, kể cả khi mở trực tiếp hoặc bấm lại.
  Quy tắc schema/gold/output có phần mở riêng, các nguyên tắc chính luôn hiện.
  Chữ nội dung chính/modal tăng lên 16px, tiêu đề block 18–20px; dùng rem để theo
  cỡ chữ của trình duyệt, không khóa zoom. Typography chung áp dụng cả Explorer
  và demo; file guide trong Explorer mặc định đóng để ưu tiên bảng dữ liệu.
  Không thay masking, API, source scope, contracts hoặc labeling runtime.
- **Click block:** modal hiển thị input, output, công việc, công nghệ, gates,
  giới hạn và đường dẫn code/tài liệu đối chiếu. X/Esc/backdrop đóng; giữ focus
  trong modal, trả focus cho block và giữ vị trí scroll khi đóng. Không xổ schema
  inline làm rối sơ đồ.
- **Vai trò LLM:** mục riêng `/flow.html#llm-role`, hiển thị cả khi đang chọn
  baseline. Ba block mở modal: L3a LLM generator → L3b validator tách kênh → L4
  human review/QA. Chỉ mô tả augmentation/counterfactual theo thiết kế, từ
  accepted train-only positive anchors; không coi cặp BM25 chưa nhãn là positive.
  L3 có nhãn LLM rõ ngay trên sơ đồ đích và dòng công nghệ riêng trong bảng stack.
  Giải thích input tối thiểu, proposal/parent/prompt/model lineage, reject/review,
  retries có giới hạn, thiếu chứng cứ thì unknown và isolation của held-out gold.
  Phân biệt encoder L2, LLM generator L3 và pair matcher L6/L8; provider/model,
  local/API chưa chốt. Quyền chia sẻ Explorer không cấp quyền gửi dữ liệu tới LLM.
- **Flow candidate → gold đã chốt:** `/flow.html#candidate-to-gold` hiển thị cả ở
  baseline/target, có modal từng bước: locks → deterministic retrieval → pairs/
  evidence → compare tools → one-shot LLM → code routing → hai nhánh ca đơn giản
  bỏ qua Agent / ca khó dùng bounded Agent → validator → human review/adjudication
  → QA/gold release → immutable versioned output. Hai nhánh đều qua validator,
  người duyệt và QA; lỗi quyền/hash phải block, không dùng Agent vượt gate. Đây
  là sơ đồ thiết kế, không có model call, job, business API hoặc label write.
  Gold judgments/metadata riêng không đổi candidate_pair.v1/pair_bundle.v1 hoặc
  label=null. Source: `docs/candidate-to-gold-flow.md`.
- **Agent gán nhãn:** mục riêng `/flow.html#agent-role` có ba modal: một bounded
  Agent chỉ điều tra ca khó sau one-shot/routing → deterministic validator → human
  review/QA và pilot A/B/C. Tools chỉ đọc là interfaces dự kiến, không có SQL/shell
  tự do hoặc quyền ghi; có tool/scope/hash checks, budget và unknown/review khi
  lỗi/thiếu bằng chứng. Provider/model chưa chốt, không có Agent/model calls hoặc
  nhãn mới trong baseline. Phân biệt cặp thật với nhánh augmentation cần positive
  anchors train-only. Controller Python/Pydantic là stack thiết kế, không thêm
  framework/dependency trong bước UI. Plan: `docs/agent-assisted-labeling-plan.md`.
  Pilot so sánh human-only, one-shot LLM và bounded Agent; B/C cùng model/policy/
  snapshot/quyền evidence. Chỉ giữ Agent nếu chất lượng hoặc công review tốt hơn
  trong gates định trước; chưa có kết quả pilot và không auto-accept theo confidence.
- **Bảng stack và training handoff:** nhắc rõ cặp nhiều-nhiều, nhãn null, missing
  gold/splits, retrieval bias và test isolation. LLM/Snorkel/teacher–student là
  tùy chọn/thí nghiệm; không tự chốt provider/checkpoint/version chưa kiểm chứng.

Đây là documentation versioned cùng UI, không phải màn hình theo dõi job hoặc
bằng chứng một run đã đạt gate. Không dùng `.partial` downstream; QA PASS không
thay cho kiểm chứng chất lượng nhãn/matching. HTTP route và assets vẫn nằm sau
cùng Basic auth/Origin guards của phiên chia sẻ, không mở thư mục mới.

## Giới hạn và pagination

- Mỗi trang 10/25/50/100 hàng. SQL/JSON offset tối đa 2.147.483.647; JSONL/text dùng
  byte cursor nên không có giới hạn prefix 1.000 hàng. Không COUNT toàn bảng SQL.
- SQLite sắp xếp theo primary key, hoặc rowid nếu bảng không có primary key;
  fallback tất cả columns nếu cả ba tên rowid đều bị shadow. Ngân sách 2 giây
  mỗi truy vấn; exact filter không có index có thể bị dừng thay vì treo server.
- SQLite mở `mode=ro&immutable=1`, query-only và authorizer allowlist; **chỉ dùng
  standalone database ổn định**, không phải database đang có writer. Có WAL hoặc
  rollback journal sẽ bị từ chối, không tự checkpoint/copy/xoá journal.
- Virtual/shadow SQLite tables chỉ hiển thị metadata, không đọc rows trực tiếp.
  Mỗi database tối đa 500 bảng, mỗi bảng 128 columns trong explorer.
- JSON tối đa 2 MiB/file; không tự chuyển đổi JSON array lớn thành JSONL.
- JSONL/text tối đa 512 KiB/dòng, scan budget tối đa 4 MiB/trang; dòng quá dài
  dừng request, parse errors được đếm và bỏ qua mà không echo nội dung lỗi.
- Response tối đa 4 MiB; hàng SQL được giữ trong buffer tối đa khoảng 2 MiB/trang
  trước overhead. Trang quá lớn yêu cầu giảm page size, không cắt record âm thầm.
- JSON/JSONL integers ngoài miền an toàn JavaScript được biểu diễn bằng object
  `{type: "integer", decimal: "…"}`; SQLite int64 bằng `{type: "int64", decimal:
  "…"}` để không làm tròn identity. BLOB chỉ hiện `{type: "blob", bytes: N}`,
  không tải binary. Đây là representation của viewer, không sửa giá trị nguồn.
- JSON/SQLite floating-point hiển thị theo số máy; không dùng viewer để xác nhận
  tính chính xác tài chính. Không-finite JSON bị từ chối, không tự tạo giá trị.
- Cursor/pages kèm revision theo mtime/size. Drift bị dừng và yêu cầu đọc lại;
  đây không phải content hash hoặc transaction snapshot cho file đang thay đổi.
  Màn hình cặp kiểm tra revision của cả JSONL và SQLite; tối đa 100 cặp/trang,
  lookup theo batch, budget SQLite 2 giây, buffer response bị giới hạn. Dòng
  JSONL lỗi/hợp đồng cặp sai sẽ dừng trang join, không âm thầm bỏ qua cặp lỗi.
- Inventory tối đa 5.000 mục/thư mục, 200 mục/trang. Tìm tên chỉ lọc các mục
  đang nạp. File không được hỗ trợ chỉ xem metadata, không có raw download API.

## Bảo vệ dữ liệu

### Chia sẻ Internet: cần xác nhận riêng

Mặc định vẫn chỉ bind loopback, không tự tạo link Internet. Mở tunnel tới dữ
liệu thật cần người sở hữu xác nhận rõ phạm vi thư mục được phép chia sẻ và dịch vụ
tunnel nhận lưu lượng. Ví dụ Cloudflare sẽ trung chuyển lưu lượng/response;
người có link và mật khẩu có thể duyệt phạm vi đó, đọc giá trị gốc sau khi bật hiển thị. Không coi
URL khó đoán hoặc nút che nội dung là cơ chế xác thực.

Backend có chế độ opt-in `EMLAB_SHARE_PASSWORD`: mật khẩu ngẫu nhiên mạnh
(24–1024 ký tự, không có CR/LF/NUL), username cố định `viewer`. Mật khẩu bảo vệ
HTML, assets và API trước khi trả session token; không đặt mật khẩu trong query
string/CLI arguments. Không cấu hình hoặc mật khẩu quá ngắn không được tự biến
thành một phiên chia sẻ public. Dùng biến môi trường chỉ trong process cần chia
sẻ, giới hạn `--data-dir` vào phạm vi đã duyệt. Ưu tiên một snapshot hẹp; chỉ
dùng toàn bộ `data/` khi người sở hữu đã xác nhận rõ toàn bộ phạm vi này.

Chế độ này chỉ hỗ trợ phiên review tạm có kiểm soát qua HTTPS proxy/tunnel đã
được duyệt, không phải triển khai production hay hệ thống tài khoản nhiều người
dùng. Vẫn giữ Host/Origin/Sec-Fetch-Site/API-token guards; proxy phải giới hạn đúng
upstream loopback/Host, không bỏ qua hoặc xoá Origin để né kiểm tra. Không bật
debug/request inspection có thể ghi lại Authorization hoặc nội dung nghiệp vụ.
Dừng tunnel để thu hồi link; khởi động lại với mật khẩu mới để thay thông tin
đăng nhập. UI có cảnh báo riêng khi chạy chế độ mật khẩu.

Với link HTTPS ngoài, cấu hình thêm `EMLAB_SHARE_ORIGIN` bằng **exact HTTPS
origin** của phiên được duyệt: không path, dấu `/` cuối, query hay fragment;
hostname viết thường, không ghi port mặc định `:443`. Chỉ chấp nhận cấu hình này
khi có mật khẩu hợp lệ. Tunnel đổi URL thì cập nhật origin và restart server
chia sẻ; không tin `X-Forwarded-*` để mở origin tự động.

Guard cho phép điều hướng HTML top-level có user activation từ trang khác tới
`/`, `/index.html`, `/data.html`, `/flow.html` của phiên chia sẻ đã cấu hình.
Không mở ngoại lệ cho assets, API hoặc iframe cross-site; vẫn cần mật khẩu và
API token như cũ, không thêm CORS hoặc bỏ Origin header. Nếu gặp
`ORIGIN_FORBIDDEN`, mở link trực tiếp ở tab mới, kiểm tra origin được cấu hình;
sau restart, reload trang để lấy token mới (Ctrl+F5), không tái sử dụng trang cũ.

Thông tin đăng nhập/runtime tạm, nếu tạo, phải nằm ngoài data root được chia
sẻ và trong vùng Git-ignored; không commit hoặc gửi kèm link trong tài liệu công
khai. Không tạo tunnel công khai nếu chưa có xác nhận cụ thể của người sở hữu.

Phiên nhóm được người sở hữu duyệt ngày 2026-10-22: toàn bộ `data/`, chỉ đọc,
qua Cloudflare HTTPS và tài khoản nhóm `viewer`. Không bao gồm các thư mục
nguồn nằm ngoài `data/` hoặc toàn bộ workspace. Thông tin đăng nhập và process
tạm nằm trong `artifacts/internet-share/access.json` và `processes.json`, ngoài
data root và không được commit. `processes.json` chứa URL và PID của tunnel;
dừng đúng tunnel đó để thu hồi link. Link chỉ tồn tại khi máy và hai process
còn chạy; khởi động lại có thể đổi URL. Đăng nhập rồi dùng **Data root** để
duyệt toàn bộ phạm vi, **Hiện nội dung nhạy cảm** để xem giá trị gốc từng file.
Các thư mục `.partial` vẫn chỉ dùng audit, không phải snapshot published.

Raw input bất biến: không có endpoint ghi/xoá, export hay gán nhãn. SQLite không
tạo sidecar trên input. Không inference matching, normalization/extraction mới,
split, training, tuning rules/thresholds hoặc serving model trong bước này.

Giá trị mặc định được che **phía API**, không chỉ bằng CSS. Nhấn **Hiện nội dung
nhạy cảm** và xác nhận để đọc giá trị thật của file đang mở. Chuyển file/thư mục
sẽ reset bảo vệ. Lọc SQLite theo giá trị chỉ được bật khi đã cho phép hiển thị.
Tên file, tên bảng/columns và aggregate counts vẫn là metadata nhìn thấy được.

API yêu cầu session token trong custom header, chặn Host/Origin/Sec-Fetch-Site
khác origin và không có CORS. Path traversal và symlink/junction thoát data root
bị chặn qua canonical path. Không request logging chứa paths/query values, không
telemetry/localStorage/IndexedDB. Chế độ local không gửi dữ liệu tới dịch vụ ngoài;
chế độ chia sẻ đã duyệt chuyển response qua tunnel như mô tả ở trên. Dữ liệu từ
server được đưa vào bộ nhớ tab khi bạn cho phép xem; tránh screenshot/chia
sẻ màn hình hoặc browser extensions không tin cậy. Token không phải hệ thống
đăng nhập nhiều người dùng, filesystem ACL hay mã hoá; không expose qua proxy
mặc định hoặc khi chưa có xác thực/phạm vi chia sẻ được duyệt.

Report PASS/complete là khai báo từ các file, UI chưa rehash toàn dataset và
không chứng minh publication chỉ qua tên thư mục. BM25 không phải xác suất match;
coverage không phải recall; không suy nhãn từ tên trùng. Không dùng held-out gold
để chọn rules/prompts/thresholds/checkpoints.

## Kiểm thử

```powershell
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
node --check ui/data-app.js
node --check ui/pair-view.js
node --check ui/data-guide.js
node --check ui/flow.js
node --check ui/flow-app.js
node --test .local-tests/ui.test.cjs
```

Reader/API tests dùng SQLite/JSON/JSONL/text fixtures hoàn toàn giả trong pytest
tmp paths; không copy business records vào tests hoặc Git. Có kiểm tra input
hash/inventory không đổi, pagination/cursor, exact filter và injection, missing
reports, masking ở wire response, token/origin/host guards và sanitized errors.
