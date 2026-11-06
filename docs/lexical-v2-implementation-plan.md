# Lexical v2: triển khai theo từng chặng review

**Cập nhật 26/10/2026:** runtime lexical v2 đã có trong repo và được kiểm bằng fabricated tests. Sơn giao bắt đầu hoàn thành checklist, chọn catalog↔catalog và xác nhận Long chưa có published output; technical pilot 100 queries đã complete/verify PASS, 4.801 pairs chưa nhãn, quality NOT_RUN theo checkpoint (đã ngừng hỗ trợ; xem nhật ký/Git). Người dùng cũng đã yêu cầu commit sau mỗi task lớn hoàn tất. Các điểm dừng/quyền cũ bên dưới mô tả kế hoạch ngày 23/10; không thay authorization mới, không tự cấp policy approval, nhãn thật hoặc provider access. Full annotation pool vẫn cần B1 protocol.

Ngày chốt kế hoạch: **23/10/2026, UTC+7**. Chỉ nâng candidate retrieval, chưa
quyết định match. Baseline v0 là đối chứng bất biến. Checkpoint thực thi và các
kết quả quan sát nằm ở [CHECKPOINTS.md](https://github.com/doanvinhlong18/AutoLabeling/blob/6dc08413ecd78888ea37a0332e04ff57f1d8ec97/CHECKPOINTS.md).

## Phạm vi và điểm dừng

- Lexical trước; chưa embedding, reranker, Elasticsearch, Agent hoặc provider.
- Chuẩn bị harness nhận development gold do người duyệt; không làm UI ghi nhãn.
- Mỗi chặng: kiểm thử, cập nhật checkpoint, báo kết quả rồi **dừng chờ review**.
  Chỉ làm LEX00 trong đợt đầu. Chưa được tự chạy pilot trên dữ liệu thật.
- Không sửa raw, snapshot đã publish, config/schema v0, nhãn hoặc domain policy;
  không tự promote kết quả sang downstream/Web Explorer, commit hoặc tạo branch.
- Yêu cầu review bổ sung: **chỉ đổi quá trình retrieval, không đổi schema output
  handoff/downstream**. Các schema mới của LEX00 là config, lock và đầu vào đánh
  giá nội bộ, không phải schema dữ liệu train thay thế.

Luồng sau retrieval đã chốt tại candidate → gold (đã ngừng hỗ trợ; xem nhật ký/Git):
tools so sánh → one-shot LLM → routing, chỉ ca khó dùng bounded Agent → validator
→ human review/QA → output versioned. Đây là phase labeling riêng, không bổ sung
runtime hoặc model calls vào LEX00–LEX05.

## Output compatibility: giữ nguyên contract cũ

- `candidate_pairs.jsonl` tiếp tục dùng `candidate_pair.v1`; `pair_bundles.jsonl`
  tiếp tục dùng `pair_bundle.v1`. Giữ nguyên tên file, toàn bộ key/type/nullability,
  cấu trúc pair/left/right, evidence và quy tắc ID/tenant/record references.
- Không thêm, xóa hoặc đổi tên field, không bump schema version để chứa thông tin
  lexical mới. `retrieval_hits.jsonl` và các object trong `pair.retrieval` giữ đúng
  tập key cũ, không dựa vào kiểu `list[dict]` để lén thêm nested fields.
- Nội dung candidate, rank, score, giá trị method và K có thể thay đổi theo thuật
  toán; đây là thay đổi kết quả, không phải thay schema. Giữ score_direction là
  lower_is_better: score export của phương án fusion là âm của tổng RRF; method
  ghi đúng bm25_dual_channel_rrf, không giả thành điểm BM25. Không coi score giữa
  các method là cùng thang đo, label hoặc calibrated probability.
- Rank/score từng kênh, fused diagnostics, config/code locks và báo cáo đánh giá
  nằm trong artifact nội bộ riêng của experiment, không nhúng field mới vào
  training/handoff records và không bắt downstream phải đọc chúng.
- DevelopmentGold là input riêng cho evaluation, không thay CandidatePair hoặc
  PairBundle, không tự chuyển thành training dataset. Output baseline hiện tại
  vẫn label=null, label_status=unlabeled; chưa phải labeled training snapshot.
- LEX04 phải có regression kiểm tra chính xác key/type/schema version ở mọi lớp
  output và từng retrieval object, ngoài việc validate bằng model cũ. Không yêu
  cầu consumer hiện tại migrate schema; không hứa byte-identical hay cùng số cặp.

## Thiết kế đã khóa

Experiment đọc catalog từ snapshot hoàn chỉnh bằng kết nối read-only. Workspace
output mới nằm dưới thư mục bị Git-ignore, không trùng/đè/nằm trong snapshot nguồn.
Khóa manifest snapshot, catalog, query selection, config, code và policy. Resume
khác khóa phải dừng; output dang dở không phải publication hoàn chỉnh.

### Lưu output riêng theo phiên bản và lần chạy

Quy ước thư mục đã được người dùng xác nhận để giữ dữ liệu đối chứng cho các
thí nghiệm training sau này:

```text
data/baseline/real_catalog_v0_published/          # baseline cũ, giữ nguyên
data/experiments/<retrieval_version>/<run_id>/   # output hoàn chỉnh của run mới
data/experiments/<retrieval_version>/<run_id>.partial/  # run chưa hoàn chỉnh
```

- Đợt hiện tại dùng retrieval_version `catalog_lexical_v2`. Mỗi phiên bản có
  namespace riêng; chạy lại cùng phiên bản cũng tạo run_id mới, không đè run cũ.
- Output hoàn chỉnh là bất biến. Từ chối đường dẫn đã tồn tại; chỉ được tiếp tục
  đúng `.partial` bằng resume rõ ràng khi source/config/code/policy locks khớp.
  Chỉ công bố thư mục hoàn chỉnh sau QA; không tự xóa, ghi đè hay đổi current data.
- Phiên bản retrieval/dataset khác với schema version: output vẫn theo contract
  cũ. Version, run ID và lineage bổ sung nằm trong metadata/artifact nội bộ riêng,
  không thêm field vào candidate/pair records.
- Khi triển khai training ở bước riêng, mỗi training run phải tham chiếu chính
  xác dataset version/run và manifest hash, không chỉ một đường dẫn latest.
  So sánh train cần ghi rõ nguồn, policy, labeling/split versions, training config
  và seed; giữ protocol đánh giá nhất quán, không dùng held-out gold để chọn rules,
  threshold hoặc checkpoint. Chưa triển khai labeling/splits/training ở đợt này.
- LEX04 bổ sung test chống overwrite, run isolation theo version/run_id và resume
  sai locks; không yêu cầu tạo dataset thật để kiểm chứng các hành vi này.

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

## Lệnh LEX04 (đã viết code, chưa chạy)

```text
emlab build-lexical-run --snapshot-dir <snapshot đã publish> --run-id <id duy nhất>
    [--experiments-root data/experiments] [--gold <development gold>] [--resume]
    [--stop-after-queries N]
emlab evaluate-lexical-run --run-dir data/experiments/catalog_lexical_v2/<id> [--gold <file>]
```

Build đọc snapshot v0 chỉ-đọc, khóa manifest/catalog/query selection/config/code/policy,
chọn pilot theo thứ tự selection v0 (tối đa 20 query/stratum, 100 tổng), dựng index và
retrieval trong `<id>.partial`, kiểm tra key/type của `candidate_pairs.jsonl`,
`pair_bundles.jsonl`, `retrieval_hits.jsonl` với schema v0 rồi mới đổi tên thành thư mục
hoàn chỉnh. Lineage, rank từng kênh và báo cáo đánh giá nằm ở artifact riêng
(`lock.json`, `lexical_retrievals.jsonl`, `evaluation_report.json`). Exit code 2 nghĩa là
tạm dừng (build) hoặc `NOT_RUN` (evaluate). Lệnh build vẫn chạy trên toàn bộ catalog thật
nếu trỏ vào snapshot thật; chỉ chạy pilot thật sau phê duyệt riêng của LEX05.

## Trình tự review và nghiệm thu
| Chặng | Phần việc | Điều kiện review |
|---|---|---|
| LEX00 | Plan, config, schemas, fabricated contract tests | Version/scope/approval sai bị từ chối; v0 không đổi; dừng |
| LEX01 | Metric harness với gold và rankings giả lập | Khớp tính tay; unknown không thành negative; missing/invalid gold không tạo quality score |
| LEX02 | Views/index trong workspace riêng | Giữ số/model/pack, kiểm tra Unicode và nguồn bất biến; không chạy corpus thật; dừng |
| LEX03 | Retrieval hai kênh, fusion, provenance, dedup | Scope/top-k/tie-break deterministic, nhãn null; dừng |
| LEX04 | CLI build/evaluate, export, lock/resume/report | Fixture end-to-end, output schema/key compatibility, tamper/failure/privacy và full pytest đạt; dừng |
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
