# Checklist tối ưu trước Sonnet–Opus live

**Workboard hiện tại K26:** [CHECKLIST_HOAN_THIEN_GOLD](CHECKLIST_HOAN_THIEN_GOLD.md).
Phần dưới giữ lịch sử triển khai kỹ thuật; chưa có human reference thì không tiếp tục
mở rộng Agent/tools hoặc dùng test phần mềm để coi pipeline đã đạt quality.

Ngày chốt: **30/10/2026, Asia/Saigon**. Version `pipeline-optimization.plan.v1`.
Người dùng ủy quyền chốt bảng thuộc tính và lập checklist; **task này không chạy API**.
Đường gold tổng thể vẫn theo [CHECKLIST_GOLD_10K](CHECKLIST_GOLD_10K.md).

## Mục tiêu và phạm vi

- Giảm input/output, retry và độ trễ; tăng first-pass validity, không bỏ source/policy
  validation hoặc đổi technical error thành unknown để tăng số đẹp.
- Chốt bảy profile trong [bảng thuộc tính v1](../docs/required-identity-attributes-v1.md)
  và [config](../configs/annotation/identity_profiles.v1.json). Profile đã chốt thiết
  kế; runtime source/coverage đã tích hợp, quality calibration chưa làm,
  auto-rule labels vẫn tắt.
- Dùng đúng bundle40 đã khóa: user review cũ → Sonnet/Opus mới → Haiku/Sonnet mới.
  Cả hai cấu hình mới dùng cùng evidence/policy/contract/tool/retry/concurrency;
  không so kết quả mới với cũ rồi quy riêng tác động model. Đây là so hai pipeline.
- Tập40 chỉ gồm historical-ready, đã lộ nhãn máy, không phải blind reference hay mẫu
  đại diện pool. Confirmation40 và benchmark class coverage là công việc riêng.
- Không sửa code/manifest/cặp/nhãn cũ tại chỗ. Không đưa raw datasets, keys hoặc
  packets vào Git. Commit sau task lớn đã kiểm chứng; không push/tạo nhánh.

## Điểm xuất phát đã kiểm chứng

- [x] OPT-00 — Train-only discovery: 8.000 cặp, 8.496 record identity; không dùng
  dev/heldout để chốt profile. Keyword probes không phải phân loại đã xác minh.
- [x] OPT-01 — Bảng thuộc tính bảy nhóm và chính sách chung đã chốt thiết kế v1.
  Required để match, conditional theo subtype, generic-industrial path tường minh;
  không suy pack=1 hoặc generic từ thiếu brand. K11–K13 đã nối runtime qua binding
  riêng pin design immutable; không sửa artifact design cũ.
- [x] OPT-02 — Diagnostics theo field/attempt và native finish/stop đã triển khai:
  956 tests pass/1 Windows skip, Ruff pass ở commit `b4b805c`. Đây là fixtures,
  chưa có log diagnostics chi tiết từ model thật. Retry nguồn không được bật.
- [x] OPT-03 — Khóa đúng40 và xuất hai trang review, commit `6449808`.
  Manifest pin `f5796053f0b4be2e1170b63fd69054ea3210629a8851186c41fbcc7e0f730821`.
  Baseline đúng40: **91 calls, 923.964 input, 48.301 output tokens**; median tổng
  thời gian call/cặp **38,633s**, không phải wall/pair latency. Không có tiền riêng40.
- [ ] OPT-04 — Nhập review người sau khi user xem xong, verify packet/result hashes,
  lưu exposure/revisions. Chưa nhận JSON hoàn tất, không tick đã duyệt40 hoặc gold.
  K14: user ủy quyền Codex review thay để tiếp phép thử; đã lưu40 nhận xét AI riêng
  trước run mới (29 unknown/11 non_match), không giả human review hoặc nhập vào
  reviewer-01/02. Hai người duyệt/reference/gold vẫn chờ.

## P0 — Bắt buộc trước một lượt smoke trả phí

### OPT-05 — Model/key/launch bindings

- [x] Credential theo **role trong từng run**, giữ API_KEY_LLM và API_KEY_AGENT;
  không chọn key bằng tên model. Test Sonnet→Opus lẫn Haiku→Sonnet; không đọc/print key.
  Config v2 riêng giữ serialized contract v1; fixture kiểm cả Sonnet ở hai role.
- [ ] Xác minh model ID/quyền và tariff HH Tech cho từng profile. K15–18 đã kiểm
  requested/returned binding của cả Sonnet/Opus và Haiku/Sonnet bằng smoke/R1 thật;
  tariff/meter còn chờ. Không suy quyền Opus từ key Haiku/Sonnet khi đổi lại.
  Không silent fallback model hoặc coi gateway ID là xác thực backend độc lập.
- [x] Setup/launch manifest mới, bind code/config/profile/prompt/selection hashes;
  run IDs/ledgers riêng, không sửa chữ ký cũ hoặc resume để giả một lượt lặp mới.
- [x] Offline preflight không network; báo model/role/key-variable-name, số cặp,
  caps và hashes; không có raw name/tenant/unit values hay secret.
- **DoD:** fixtures đúng key/role, model mismatch fail-closed; pins/replay/40 identity
  kiểm được. Commit riêng scope provider/contracts sau focused/full checks.
  Mốc K10: focused43/full963 PASS/1 Windows skip, Ruff171 files PASS. K13 đã tạo
  sáu setup độc lập (2 pipeline × smoke/R1/R2), preflight thực PASS, không API/key
  access. Quyền model/tariff còn pending; chưa đánh dấu toàn OPT05 hoàn tất.
  K17–18: Haiku/Sonnet requested/returned binding cũng PASS qua5 smoke +97 R1 calls;
  ID theo gateway đã kiểm, tariff/meter và backend thực độc lập chưa xác minh.

### OPT-06 — Profile resolution và evidence coverage

- [x] Resolve subtype từ evidence được phép; unknown/ambiguous profile được route
  human/policy review, không auto-match. Không dùng keyword probes làm phân loại thật.
- [x] Load config profile có version/hash, tách required/conditional/not applicable;
  N/A cần lý do theo subtype, không dùng để né thuộc tính chưa biết.
- [x] Required cả hai phía + đúng vai trò/pack phải được kiểm trước match; một
  conflict chắc chắn có thể cho non_match khi các thuộc tính khác còn thiếu.
  Guard kiểm source coverage; không chứng minh semantic role/nhãn đúng. Raw match
  chưa đủ coverage đi policy_review, vẫn lưu proposal chứ không đổi thành unknown.
- [x] Giữ provenance của facts; parse thêm lượng trong unit tổng hợp khi có nguồn
  observed. Phân biệt không trích được với thực sự thiếu. Không tự suy brand/variant.
- [x] Cache extraction theo record/scope/evidence identity + extractor/rules/policy/
  profile version; kiểm cross-tenant isolation và reuse giữa workers. Cache local
  không tự giảm token nếu vẫn gửi lại full facts; không cache judgment để giả lượt
  sinh độc lập trong benchmark lặp.
- [x] Fixture cases: unit thiếu nhưng tên đủ pack; chỉ cái/hộp; pack x12 một phía;
  mass/volume hay tổng/per-item khác role; số trong model; đa chiều; generic-standard
  đủ/thiếu spec; ngoài profile; mâu thuẫn name/unit.
  K11–K13 đã kiểm source/quote/unit/pack/fallback, scalar/orientation, generic path
  đủ/thiếu pitch và coverage từ facts cụ thể. Đây là fabricated software fixtures,
  chưa có precision extractor/profile trên corpus hoặc bảo đảm semantic roles.
- **DoD:** không thay nghĩa missing/observed của schema cũ; profile fields mới có
  contract version riêng. Report coverage/unsupported trên40, không ép phủ100%.
  K11: runtime binding riêng pin design immutable, 2/40 identified và 38 unsupported;
  mới source/coverage validation, chưa có precision/calibration thật. Cache workers
  và đo runtime overhead tiếp ở OPT08/09.

### OPT-07 — Compact input/output cho hai vai trò

- [x] Backend giữ hash/span/record/scope, cấp evidence/fact IDs ngắn. Model không
  phải chép toàn bộ facts và hash. Fact mới cần quote/source được backend xác minh,
  không gắn nguồn giả; quote không khớp/không định vị duy nhất cần xử lý rõ.
- [x] Prompt dùng policy ngắn + profile đang áp dụng + evidence cần thiết; bỏ full
  Pydantic schema và missing facts lặp khỏi request khi contract mới đã có fixtures.
- [x] Labeler trả quyết định, reason coarse, references và explanation ngắn; Agent
  review giữ/sửa quyết định, không làm lại full extraction. Dùng schema phù hợp từng
  role, không một mẫu sửa chung cho cả hai hồ sơ lỗi.
- [x] Detail codes/flags tách coarse reason_codes; không nhét field/enum mới vào
  schema v1, không làm vỡ import/review/old artifacts.
- [x] Không gửi source IDs, scores retrieval, raw untrusted unit hoặc context ngoài
  evidence policy. Không thêm category/specs/web vào prompt trong scope này.
- [x] Prefix policy/profile ổn định, evidence động phía sau; chỉ dùng cache-control
  nếu gateway xác nhận hỗ trợ. Đo read/write và tariff thật, không coi mọi cached
  input là miễn phí hoặc mặc định provider đang cache đúng ý mình.
  Chưa gửi cache_control do chưa xác minh gateway hỗ trợ; tariff/usage live còn pending.
- **DoD:** đo serialized bytes từng phần, fixture alias/quote/privacy/format fail;
  UI vẫn cho người xem đúng nguồn và máy nào thực sự đã xử lý. So token thật sau
  smoke, không gọi % giảm bytes là % giảm tiền.
  K11: focused81/full1001 PASS/1 Windows skip, Ruff176 files PASS. Mean first-call
  text bytes đúng40 giảm73,44%; source old40/v1 packet hashes không đổi. Token,
  latency và tiền thật mới chưa đo.

### OPT-08 — Limits, retry và observability

- [x] Run so sánh đầu: Agent final-review, **tools=0, agent steps=1**. Rule-only và
  selective router để ablation sau; mọi proposal hợp lệ vẫn được Agent review.
- [x] **Shared technical retry tối đa1/cặp**, max3 calls/cặp, max120 calls/run40
  khi tools0; ghi retry riêng role/turn/attempt, budget remaining/disposition.
  Source failure không retry; thay retry policy là thí nghiệm khác có version.
- [x] Sau compact, cấu hình cap output theo role (mốc bắt đầu: labeler512,
  Agent768 tokens); fixtures chứng minh đủ cho contract. Không hạ trần schema cũ
  để giả tối ưu. Native truncation vẫn là error riêng, không semantic unknown.
  Fixtures kiểm cap/counter/shape; độ dài sinh thực tế và đủ cap trên positives thật
  còn cần smoke/calibration, không suy từ fabricated output_tokens=100.
- [x] Ghi queue/controller/call/pair wall times, workers, source/cache/extractor
  hit; diagnostics giữ field path an toàn. Dữ kiện không có ghi NULL/NOT_MEASURED.
- [x] Các cap request/token/timeout/failure phải có trước dispatch, không reset
  khi resume. Một lỗi quyền/model/usage/billing bất thường thì halt và báo.
- **DoD:** budget fixture và retry attribution pass; report phân biệt technical,
  semantic unknown, interrupted/pending, không lấy pending khỏi mẫu số end-to-end.
  K12: full1012 PASS/1 Windows skip, new cluster49 PASS, Ruff179 files PASS.
  Legacy timing không backfill; provider cached-input và local extraction cache
  báo riêng. Tiền/tốc độ model thực vẫn chưa đo.

## P1 — Gate trước lượt40 Sonnet–Opus thật

### OPT-09 — Kiểm chứng offline và độ toàn vẹn

- [x] Mỗi logical step chạy focused tests và Ruff cho Python đổi; dependencies qua
  uv sync --locked; cuối task uv run --locked pytest -q, ruff check ., ruff format
  --check ., git diff --check. Fixtures fabricated, không copy raw rows vào tests/Git.
- [x] Replay manifest40, source pins và exact pair order; kiểm hash ledger/bundle cũ
  không đổi. Two-reviewer drafts không overwrite, archive report trước/sau.
- [x] Export/import UI và provenance vẫn đúng sau compact; không hiển thị Agent đã
  review nếu không có actual Agent judgment. Không auto-approve gold. Fixture
  export/import và v1 replay PASS; browser QA sau dữ liệu model thật còn chờ.
- **DoD:** checks pass, new setup pin ready; commit code/docs/checklist sau task lớn.
  K13: focused53/full1022 PASS/1 Windows skip, Ruff181 PASS, uv sync --locked và
  PowerShell AST PASS; cả6 job preflight PASS, không ledger/API call.4 archived v1
  packet hashes và source ledger giữ nguyên. Báo cáo offline cuối giảm73,53% mean
  first-call text bytes, không phải token/tiền. Xem
  [hướng dẫn mới](../docs/optimized-pipeline-v2.md); smoke/quyền/bill vẫn OPT10.

### OPT-10 — Smoke binding và khóa budget

- [ ] Chỉ thực hiện khi user đã xem/duyệt kết quả cũ theo thứ tự yêu cầu; chưa chạy
  API vì checklist này tồn tại. Smoke vài cặp, chỉ kiểm binding/quyền/usage/contract,
  không dùng để so tỷ lệ lỗi hai model.
- [ ] Ghi meter trước/sau theo từng key và cửa sổ run; tariff uncached/cache-write/
  cache-read/output. Chốt trần chi phí từ meter/gateway nếu có; local caps không
  tự trở thành hard monetary cap. Không dự báo bill từ bảng giá nhà cung cấp khác.
- [ ] Nếu smoke sai binding/model, thiếu usage hoặc contract chưa ổn: dừng sửa,
  ghi nhật ký, chưa chạy40. Cặp smoke có overlap phải có exposure/run accounting.
- **DoD:** không nhầm role/key, usage/finish reasons đo được; paid smoke được ghi
  riêng khỏi run40. Model đáp ứng contract là kết quả smoke, chưa là quality pass.
  K15 smoke Sonnet/Opus đã đạt2/2,4 calls,15,453s processing, không retry. User đã
  ủy quyền Codex review rồi chạy; không phải human gold approval. Meter tiền chưa
  có nên chưa tick toàn OPT10 hoặc tự coi token caps là monetary cap.
  K17 smoke Haiku/Sonnet2/2 ready,5 calls,1 Agent schema retry phục hồi,24,687s;
  tiếp R1 theo ủy quyền user. Meter tiền chưa có ở cả hai pipeline.

## P2 — Đo kết quả, không tự scale

### OPT-11 — Hai pipeline trên cùng40

- [x] Sonnet→Opus lượt1 trên đúng40; xong báo cáo rồi Haiku→Sonnet lượt1.
- [ ] Thêm lượt2 mỗi cấu hình để thấy biến động; không resume thay cho repeat. Có thể
  dừng sau lượt1 để xem chi phí trước, chưa tự nhân số lượt ngoài budget đã khóa.
- [x] Giữ cùng compact contract/policy/evidence/retry/tools/workers; role prompt
  nhất quán giữa cấu hình. Ghi khác biệt được phép duy nhất là model pair trong
  phép so này; thay policy giữa lượt thì phải có phép so riêng.
- [x] First-pass/final technical failure dùng mẫu số40 cho endpoint; conditional
  Agent dùng entered count ghi riêng. Report paired table, per-attempt field errors,
  usage theo key/role và latency p50/p95, bao gồm cặp thất bại.
- [x] Mục tiêu kỹ thuật để sàng lọc: labeler first-pass pass ít nhất38/40,
  pipeline final ready ít nhất39/40. Đây là gate mẫu nhỏ, không ước lượng chắc
  precision thật hoặc kết luận hai model tương đương. Agent conditional báo riêng.
- [x] Mục tiêu tối ưu cần đo: input/output tokens mỗi cặp giảm ít nhất40% và median
  call-sum/cặp giảm ít nhất30% so baseline đúng40 khi so tương thích. Nếu không
  đạt thì phân tích trước mở rộng; không hạ quality để đạt tốc độ. Tiền/p95/wall
  report độc lập vì chưa có bill40 và wall baseline tương đương để đặt gate chắc.
- **DoD:** report có denominators/uncertainty, chưa scale10k, chưa gọi rulebase là
  nguyên nhân tiết kiệm vì rule auto-label đang tắt.
  K16 Sonnet/Opus R1 đã chạy:40/40 ready,85calls,333.812input/9.102output,
  processing153,531s, wall/pair p50=13,000s,p95=21,313s; labels12 non_match/28unknown.
  Labeler first-pass40/40; Agent35/40 first-pass,5 lỗi string_too_long tại explanation
  (>400 ký tự) được retry phục hồi. Native stop end_turn85/85, không truncation/source
  failure. Đạt gate kỹ thuật/token/median trên mẫu này, chưa quality nghiệm thu.
  So đúng40 cũ: input giảm63,87%,output81,16%,median call-sum38,633→12,976s (-66,41%).
  Đổi nhãn6cặp17/19/28/34/35/36; đồng thuận với review Codex39/40 so35/40 cũ,
  không gọi đây là accuracy. Cặp19 còn bất đồng;28/35 và ngoài scope cần kiểm người.
  Agent mới sửa nhãn1cặp13;6 revise actions không đồng nghĩa6 đổi nhãn.
  Tại K16 Haiku/Sonnet R1 và R2 chưa chạy; trạng thái mới nhất ở K18 dưới đây.
  Sửa prompt nhắc giới hạn explanation là phiên bản SAU phép so, chưa thay giữa lượt.
  Xem [báo cáo Sonnet–Opus R1](../docs/sonnet-opus-optimized40-results.md).
  **K18 mới nhất:** Haiku/Sonnet R1 đã xong39/40 ready,1 source_invalid ở labeler
  (cặp33, fact_id),0 pending.97calls,404.238input/10.028output,210,766s processing;
  median call-sum19,141s, labels9 non_match/30unknown/1technical error.
  Labeler39/40 first-pass; Agent21/39 first-pass,18 schema string_too_long phục hồi
  sau retry. Không truncation/provider error được ghi. Đồng thuận Codex35/40,
  không phải accuracy; Agent2 lần đổi nhãn,22 revise actions. Đạt gate sàng lọc
  đã đặt nhưng chưa đủ ổn định để scale, cần sửa explanation/fact_id protocol.
  So Sonnet/Opus mới: input +21,10%,output +10,17%,processing +37,28%; tiền chưa đo.
  Chốt giữ Sonnet/Opus baseline phát triển, Haiku/Sonnet ứng viên sau sửa contract;
  chưa claim Haiku nói chung kém hơn vì Agent/tải gateway cũng khác. R2 chưa chạy,
  không sửa prompt giữa hai R1. Xem [đánh giá cuối R1](../docs/optimized-two-pipelines40-results.md).

### OPT-12 — Reference và confirmation riêng

- [ ] Assisted review40 hiện có không đổi tên thành blind reference. Thu initial
  blind judgments qua protocol/packet phù hợp, hai reviewer độc lập rồi adjudicate;
  nếu đã thấy model thì lưu exposure và giới hạn. Không tự giả lập người duyệt.
- [ ] Hai Agent changes trong40 so với human; ba changes cũ còn lại có thể review
  chẩn đoán riêng, không đưa lén vào confirmation hay suy hiệu quả toàn bộ từ5.
- [ ] Khóa confirmation40 tách khỏi development tuning, ưu tiên record/component
  disjoint; không dùng để sửa prompt/rules rồi vẫn gọi xác nhận độc lập.
- [ ] Đo đúng→sai/sai→đúng, unknown transitions, per-class precision/recall/coverage;
  nếu reference không có positive thì NOT_ESTIMABLE. Tập40 hiện có 0 machine match,
  không đủ kết luận khả năng nhận match hay precision rule-match.
- **DoD:** đủ evidence quality trước chọn router/model/scale, giữ held-out cuối khóa.

## Sau hai phép so, chưa nằm trong gate chạy40

- [ ] OPT-13 — Shadow rulebase: evidence/admissibility → R-N/R-M/R-U; R-M tắt tới
  calibration từng rule. Rule outputs có provenance và human review riêng.
- [ ] OPT-14 — Selective Agent/router: đo missed errors ngoài router, chi phí mỗi
  resolved/human-accepted pair; thiếu evidence không gọi nhiều vòng để ép nhãn.
- [ ] OPT-15 — Context/category/specs hoặc Jev là ablation riêng, không đổi evidence
  và kiến trúc giữa hai pipeline đang so.

## Nhật ký và commit

Sau mỗi task ghi ngày, ID lần kiểm, expected→observed, lệnh/số đo, lỗi, lựa chọn/
rẽ nhánh và commit. Nhật ký hiện tại: 30/10 K09 chốt bảng và checklist này.
Không tick việc tích hợp/quality chưa có bằng chứng. Bản ghi dữ liệu và nhật ký
ngày vẫn ngoài Git; hai checklist được allowlist riêng để team theo dõi.

Mốc hoàn thành offline 30/10: K10 `b5b0187` role binding; K11 `fc4bdcb` compact/
profiles; K12 `282f126` timing/cache; K13 setup độc lập + execution binding +
source/coverage guards + verification cuối (`bf3076b`). K14–16 đã review AI40 và
chạy smoke/R1 Sonnet–Opus thật. Haiku–Sonnet, meter, human reference và quality
gates chưa hoàn thành; không scale10k trước các gate OPT10–12.
K17–18: Haiku–Sonnet smoke/R1 cũng đã chạy; xong hai phép thử R1. R2, meter,
human reference/positive coverage và sửa lỗi contract theo version mới còn chờ.

## K19 — Quyết định bỏ giải thích theo yêu cầu user

- [x] Tách protocol `compact_profile.no_explanation.v1`, config/result/packet v3;
  LLM trả label/reason/evidence/attributes, Agent keep hoặc revise+replacement.
  Không có explanation/rationale trên provider response, không bắt Agent viết văn.
- [x] Giữ source/span/hash/profile/policy/label–reason checks; backend compatibility
  explanation rỗng, provenance not_requested. Không cho import/result ghi lời giải
  model giả, không tự review/gold. UI bỏ disclosure giải thích LLM của v3.
- [x] Giữ nguyên output caps512/768/shared retry1/tools0/workers4; fixture fact_id
  sai vẫn bị chặn không retry. Không trộn fix alias/router vào phép sửa này.
- [x] Tạo6 setup mới offline, index `optimized40_no_explanation_launches.v2.json`;
  runner mặc định trỏ bản mới, không sửa ledgers/nhãn/review đã đo.
- [ ] Smoke/R1 thật sau bỏ explanation, đo token/calls/latency/nhãn và meter;
  K19 không API. So đối xứng nếu chạy lại hai pipelines, không quy toàn bộ chênh
  lệch cho model. R2/reference/positive coverage vẫn pending.

Hướng dẫn: [bỏ giải thích](../docs/no-explanation-protocol.md). Chưa hạ output cap
hoặc khẳng định matching accuracy/chi phí đã cải thiện khi chưa có số đo mới.
Kiểm K19:12 fabricated tests mới, full1034 PASS/1 Windows skip159,34s; Ruff185,
PowerShell AST/preflight PASS.6 setup mới0 ledger/API;12 old packet hashes và184
old results replay/parse PASS, hai R1 reports khớp bản CLI cũ. Không có human/gold
import trên dữ liệu thật; fixture import không tự approve gold.

K20: user báo tiền khoảng700 VND/40 Sonnet–Opus,400 VND/40 Haiku–Sonnet cho R1
có giải thích; HS rẻ hơn~42,9% theo cặp chạy. Chưa invoice verification/smoke scope
riêng, không sửa ledger cost=NULL. Chốt giữ SO baseline, HS ứng viên sau bỏ giải
thích; agreement trên cùng39 có nhãn38/39 so35/39 là AI agreement, không accuracy.
Xem [đánh giá tiền và chất lượng](../docs/cost-quality40-assessment.md). Chưa đo tiền
protocol không explanation hoặc chi phí/cặp gold được người nghiệm thu.

## OPT-16 — Audit vai trò LLM/Agent và contract review (K21)

- [x] Đọc luồng thực tế, prompt/schema/config, phân biệt model reviewer với Python
  controller; [báo cáo phân quyền](../docs/llm-agent-role-audit.md) và3 probe fabricated
  local đã hoàn thành,0 API, không sửa runtime/pins. Agent hiện cùng evidence,
  có thấy proposal, tools0, chưa reviewer mù hoặc tự tìm thông tin.
- [x] Thống nhất requirements theo evidence cho prompt và validator, gồm conditional;
  audit các rule guideline đã có trong policy rút gọn, không chỉ pin hash guideline.
- [x] Non_match phải nêu discriminator evidence cấu trúc, đúng role/khả năng so;
  không dựa vào coarse reason enum hoặc quote đúng nguồn để tự nhận semantic đúng.
- [x] Tách source-valid/role-verified, giữ provenance khi đổi key fact_id và kiểm
  mapping role/type; bổ sung adversarial fixtures trước triển khai.
- [x] Agent patch hẹp/issue_code/ref khi revise, keep enum; không output checklist
  hay thêm facts/explanation. Controller tự tính role/required/missing và giữ audit.
- [x] Common fallback và scope eligibility có shadow/enforce; policy hold khi gate
  không đạt, patch bị chặn hoặc scope chưa rõ. Source fail vẫn dừng trước Agent.
- [ ] Nghiệm thu semantic coverage/false exclusion/scope routing bằng người; repair
  lane nếu thử là thí nghiệm riêng, chưa bật hoặc âm thầm retry source.
- [ ] Tool Agent chỉ ablation khi có lợi ích evidence cụ thể; tools legacy chưa
  được bật compact. Đo sửa đúng/làm hỏng và human effort bằng reference người,
  không dùng Codex agreement hoặc revise count để tự chốt Agent hiệu quả.

K23–K24 đã triển khai phần đánh dấu x bằng protocol v4 riêng sau user yêu cầu làm.
Các mục nghiệm thu còn mở cần human reference, không dùng test phần mềm hoặc
Codex agreement để tick quality.3 probe K21 giữ nguyên như bằng chứng lịch sử.

## K22 — Hướng tinh gọn Agent sau phản biện (chưa runtime)

[Bản phản biện/chốt thiết kế](../docs/minimal-agent-design-review.md) thu gọn quyền
sửa proposal; keep enum, revise patch allowlist có issue_code/ref, Agent không tạo
facts, extractor_gap chỉ field/evidence pointer. Không tự nâng match; mọi non_match
vẫn cần discriminator kể cả khi hạ từ match. Chưa bật các quyền/contract mới.

Thứ tự kế tiếp của OPT16:

1. Requirements dùng chung cả prompt/validator trên cùng snapshot (C).
2. Discriminator B đi cùng role/type/provenance A tối thiểu; khác chuỗi không phải
   conflict. Nếu chưa kiểm được thì giữ unverified/review, không giả semantic proof.
3. Patch/issue_code, bỏ “independently”, cô lập legacy nhưng giữ historical parsers.
4. Fallback common requirements và scope eligibility gate có audit false exclusion;
   không xóa cặp khỏi benchmark40 hoặc đếm excluded như resolved/gold.
5. Shadow routing trên mẫu dev/human reference có positives/hard cases, sau đó mới
   selective calls; lấy audit nhóm không route, không chọn router bằng held-out.

2/40 profile identified chưa đại diện5% pool. Đo train theo pairs và unique records
để ưu tiên profile;18 schema retries cũ do explanation, chưa phải bằng chứng patch
sẽ chữa schema. Các mục triển khai OPT16 vẫn chưa tick, K22 không API/code.

## K23–K24 — Triển khai reviewer tối giản v4

- [x] K23 C: một hàm requirements, Agent nhận required/missing sau claims;
  focused63 PASS; commit `426c103`.
- [x] V4 labeler có discriminator/unknown cause; controller kiểm nguồn/role/type/
  canonical comparison. Thiếu proof vào policy hold, không technical error hoặc
  nhãn unknown giả. Raw proposals vẫn tách gate-passed labels, gold luôn0.
- [x] Agent chỉ keep/patch; giữ claims immutable, blocked upgrade/ref/proof có
  audit; extractor_gap có field/evidence pointer, không giá trị mới.
- [x] Tool loop legacy tách module lazy dispatch; compact không đi legacy. Parsers
  cũ giữ hash, v4 replay tính lại scope/gates/patch/route thay vì tin saved flags.
- [x] Scope shadow/enforce và common fallback; template40 default shadow bảo toàn
  denominator; enforce fixture excluded0calls. Không loại bằng token vé thô.
- [x] Shadow route trước Agent, helper đo lỗi ngoài router với external reference;
  chưa selective mode, report NOT_EVALUATED_NO_HUMAN_REFERENCE cho dữ liệu thật.
- [x] Train census8.000pairs/8.496records:211pairs cùng profile (2,64%);330records
  identified. Scope shadow147would-exclude/756in-scope/7.097scope-review. Các số là
  resolver/rule outputs chưa semantic truth; không đọc dev/heldout.
- [x] Keyword probes để ưu tiên profile tiếp: nhiên liệu153 records,IT/in137,
  cơ khí110,nhôm106,gia dụng97; không tự bật profiles từ keywords.
- [x]6 setup v4 mới, root `optimized-comparison-40-minimal-v5`, index
  `configs/annotation/optimized40_minimal_launches.v3.json`; runner mặc định trỏ mới.
  Preflight offline, không API. Limits512/768/shared retry1/tools0/workers4 giữ.
- [x] Full1063 PASS/1 Windows symlink skip trước sửa excluded/resume; minimal26 PASS
  sau sửa, cluster107 PASS trước positive bổ sung; final full cập nhật ở cuối.
  Ruff194files PASS. Fixture positive đủ coverage vẫn
  vào human review không gold; negatives/invalid roles/patch/scope/resume đã kiểm.
- [ ] Human reference/false-exclusion audit/calibration/router thresholds và
  repetition xác nhận; chưa selective calls/scale10k hoặc claim matching accuracy.
- [ ] Smoke/R1 model thật của v4 khi user yêu cầu, meter riêng và báo nhãn/coverage/
  gates/bytes; bản này chưa có token/tiền/latency thật.

Hướng dẫn và giới hạn: [reviewer tối giản v4](../docs/minimal-review-v4.md). Role
verifier cố ý bảo thủ; chưa hỗ trợ role thì unverified/policy review, không giả
nghiệm thu semantic. Các dataset/log/results cũ không sửa tại chỗ.

**Kiểm cuối K24:** full1065 PASS/1 Windows skip137,45s sau tất cả sửa và pin LF;
minimal26 PASS10,66s; Ruff194/PS AST/preflight PASS. Policy Git blob khớp pin,
6setup final0ledger/API;12 packet hashes và184 results cũ replay/parse PASS,
source selection/ledger không đổi. V4 chưa measured model quality hoặc tiền.

## K25 — Mặc định Sonnet5.5 cho cả hai vai trò

- [x] Preset mới `optimized_sonnet_sonnet_minimal.v4.json`; MinimalConfig mặc
  định agent Sonnet, annotator Sonnet. Legacy v1/v2/v3 và explicit model pair cũ
  giữ nguyên để đọc lịch sử, không đổi tên model/artifact đã đo.
- [x] Runner mặc định SonnetSonnet, index `sonnet_default_launches.v1.json`;
 3 jobs mới smoke/R1/R2, execution IDs riêng,0 API. Scope/router shadow và toàn bộ
  quyền patch/proof/no-new-facts/no-match-upgrade của v4 không thay đổi.
- [x] Hai key vẫn theo role: API_KEY_LLM/API_KEY_AGENT; fixture HTTP xác nhận
  cùng model nhưng không chọn nhầm key theo model name. Key thật chưa kiểm quyền.
- [x] Focused36 PASS13,16s; full1068 PASS/1 Windows skip132,34s, Ruff195/PS AST
  và preflight default PASS. Chưa model call hoặc số đo chất lượng/tiền của SS.
- [ ] Sonnet-only vs Sonnet+reviewer trên human reference/positive cases, lặp
  theo budget; không coi cùng model đồng ý là independent verification/gold.

Chốt user: từ nay default luồng v4 là một model/hai vai trò; khác nhiệm vụ, inputs
và quyền được controller thực thi, không phải Agent có model thông minh hơn hoặc
được mở thêm tools. Xem [mặc định Sonnet và quyền hai vai trò](../docs/sonnet-default-roles.md).
