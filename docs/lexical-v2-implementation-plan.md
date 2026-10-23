# Lexical v2: triển khai theo từng chặng review

Ngày chốt kế hoạch: **23/10/2026, UTC+7**. Chỉ nâng candidate retrieval, chưa
quyết định match. Baseline v0 là đối chứng bất biến. Checkpoint thực thi và các
kết quả quan sát nằm ở [CHECKPOINTS.md](../CHECKPOINTS.md).

## Phạm vi và điểm dừng

- Lexical trước; chưa embedding, reranker, Elasticsearch, Agent hoặc provider.
- Chuẩn bị harness nhận development gold do người duyệt; không làm UI ghi nhãn.
- Mỗi chặng: kiểm thử, cập nhật checkpoint, báo kết quả rồi **dừng chờ review**.
  Chỉ làm LEX00 trong đợt đầu. Chưa được tự chạy pilot trên dữ liệu thật.
- Không sửa raw, snapshot đã publish, config/schema v0, nhãn hoặc domain policy;
  không tự promote kết quả sang downstream/Web Explorer, commit hoặc tạo branch.

## Thiết kế đã khóa

Experiment đọc catalog từ snapshot hoàn chỉnh bằng kết nối read-only. Workspace
output mới nằm dưới thư mục bị Git-ignore, không trùng/đè/nằm trong snapshot nguồn.
Khóa manifest snapshot, catalog, query selection, config, code và policy. Resume
khác khóa phải dừng; output dang dở không phải publication hoàn chỉnh.

Config riêng: `configs/experiments/catalog_lexical_v2.json`, schema
`catalog_lexical_experiment.v1`. Các tham số là protocol cố định của lần thử này,
không phải kết quả tối ưu hóa; scope cross-company luôn phải khai báo rõ.

| Thành phần | Hành vi dự kiến, chưa có runtime trong LEX00 |
|---|---|
| Kênh A | Normalization/query hiện tại, giữ dấu |
| Kênh B | Từ view đã normalize, NFD, bỏ Unicode combining marks, `đ` thành `d`, rồi NFC; không sửa raw hoặc bỏ chữ số |
| Tokenizer | `unicode61 remove_diacritics 0` cho cả hai kênh; folding là view rõ version |
| Candidate/channel | Top-50, loại cùng company trước top-k; tie-break theo entity ID |
| Fusion | Tổng `1 / (60 + rank)` từ các kênh có candidate, rank bắt đầu từ 1; không cộng điểm BM25; hòa điểm theo entity ID |
| Output | Tối đa 50 candidate/query, đánh giá prefix 10/20/50; giữ provenance từng kênh và chiều retrieval, dedup cặp; nhãn null |
| Đối chứng | V0 đã publish tại K=10 và name-only hiện tại tại K=10/20/50 trên cùng query/corpus |
| Pilot | Tối đa 20 query/size stratum theo thứ tự selection v0, không bù quota; tổng tối đa 100; corpus vẫn toàn bộ eligible catalog |

## Contracts của LEX00

Module `entity_matching.lexical.contracts` không import hay thay đổi pipeline v0.

- `LexicalExperimentConfig`: version, scope, hai kênh và tham số protocol bắt buộc;
  strict types, cấm extra fields và thay đổi tham số ngoài protocol.
- `SourceSnapshotLock`: snapshot ID, schema `baseline_snapshot.v1`, trạng thái
  complete và SHA-256 của manifest snapshot, catalog, query selection. Đây là
  khai báo cần đối chiếu với file thật ở chặng runtime, không phải bằng chứng đã
  kiểm tra publication. Manifest hash là manifest của snapshot đã publish.
- `LexicalExperimentLock`: source lock cộng hash config/code/policy và policy
  version. Chưa có chức năng tạo lock, kiểm tra hash hay resume.
- `ScopedRecordReference`: entity ID, scope ID bắt buộc và record hash.
- `DevelopmentJudgment`: query/target references, nhãn match/non_match/unknown,
  reviewer ID, review reference và thời điểm có timezone. Cấm self/same-company.
- `DevelopmentGold`: JSON envelope version `lexical_development_gold.v1`, purpose
  development, origin human_review, gold ID, source lock, policy approval và danh
  sách judgment không rỗng. Gold không khóa code/config ranker để cùng một bộ dev
  có thể đánh giá nhiều phương án trên đúng source/policy.
- Policy approval yêu cầu domain material_goods, identity_matching/sellable_sku,
  version/hash, provisional=false, người duyệt và approval reference rõ ràng.
  Đây chỉ là attestation đầu vào; schema valid không chứng minh approval hoặc
  judgment đúng. Không tạo file approval thật, không tự phê duyệt policy hiện tại.
- Cấm duplicate cùng chiều, nhãn mâu thuẫn kể cả đảo chiều và record reference
  khác scope/hash giữa các judgment. Hai chiều cùng nhãn được phép vì retrieval
  được đo theo query có hướng, không phải hai identity assertions độc lập.

Fixtures chỉ là phần mềm giả lập. Runtime sau này phải kiểm tra record tồn tại,
hash/scope khớp catalog và source/policy khớp experiment; LEX00 không làm I/O này.
Không có free-text raw row trong contract. IDs/reviewer/approval references phải
là opaque references, không chứa liên hệ. Business gold và output ở local ignored
storage; không đưa vào Git. CandidatePair v0 vẫn chỉ nhận label=null/unlabeled.

Các model mới ẩn input trong chuỗi ValidationError; cấu trúc `errors()` và traceback
vẫn có thể giữ input. Runtime/CLI phải trả lỗi tổng quát như loader hiện tại, không
log payload, model repr, chained exceptions hoặc lỗi Pydantic thô. Đây không phải
thay đổi privacy policy cho các model v0.

## Trình tự review và nghiệm thu

| Chặng | Phần việc | Điều kiện review |
|---|---|---|
| LEX00 | Plan, config, schemas, fabricated contract tests | Version/scope/approval sai bị từ chối; v0 không đổi; dừng |
| LEX01 | Metric harness với gold và rankings giả lập | Khớp tính tay; unknown không thành negative; missing/invalid gold không tạo quality score |
| LEX02 | Views/index trong workspace riêng | Giữ số/model/pack, kiểm tra Unicode và nguồn bất biến; không chạy corpus thật; dừng |
| LEX03 | Retrieval hai kênh, fusion, provenance, dedup | Scope/top-k/tie-break deterministic, nhãn null; dừng |
| LEX04 | CLI build/evaluate, export, lock/resume/report | Fixture end-to-end, tamper/failure/privacy và full pytest đạt; dừng |
| LEX05 | Pilot tối đa 100 query sau phê duyệt riêng | Báo cáo đúng nguồn, vận hành, candidate differences; quality chỉ khi có gold hợp lệ; dừng |

Quality evaluation chỉ dùng development gold có policy được duyệt và source/policy
khớp experiment. Purpose held-out/test không hợp lệ; khai báo development không tự
chứng minh chưa leak nên vẫn cần review provenance độc lập. Báo cáo thu hồi các
positive đã duyệt tại K=10/20/50, công bố mẫu số và giới hạn độ đầy đủ; không gọi là
corpus-wide recall nếu gold chưa đầy đủ. Thiếu gold hợp lệ ghi NOT_RUN kèm lý do,
không tự tạo nhãn, negatives hay metric 0. Invalid input phải được báo lý do tổng
quát và không được im lặng coi như một gold rỗng. Vận hành có thể đo riêng.

Mỗi chặng chạy focused pytest, `uv run --locked ruff check .`, format check cho
Python thay đổi và `git diff --check`; chuẩn bị dependency bằng `uv sync --locked`.
Trước review LEX04 chạy thêm `uv run --locked pytest`. Test fixtures gồm dấu/không
dấu, đ/d, Unicode tổ hợp, model/số/pack, tên trùng, same-company và lỗi lineage.

Checkpoint append-only ghi expected/observed, commands/exit codes, lỗi/cách sửa,
PASS/FAIL/NOT_RUN và điểm chờ review. Không chép dữ liệu thật hoặc identifiers vào
audit. Không thay lịch sử CP00-CP08, không đặt trước mức tăng recall và không tự
chọn/promote phương án thắng khi chưa có evidence.
