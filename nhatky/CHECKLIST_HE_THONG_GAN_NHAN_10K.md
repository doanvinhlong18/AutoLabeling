# Checklist chính — hoàn thiện hệ thống gán nhãn 10.000 cặp

Ngày lập: **30/10/2026, Asia/Saigon — K34**. Version `label10k.system.plan.v1`.
Trạng thái: **IN_PROGRESS — SYS-01/02/05/06 DONE offline; chưa chạy API10k/gold**.
Đây là workboard duy nhất trong `nhatky`, thay toàn bộ checklist cũ theo yêu cầu user.
Các kết quả đo và quyết định lịch sử giữ trong nhật ký, báo cáo và Git history.

## 1. Mục tiêu nghiệm thu

Trong đề tài catalog–catalog, “10k bản ghi” ở đây là **10.000 cặp ứng viên unique**,
không phải 10.000 record endpoints. Mục tiêu trực tiếp là hệ thống vận hành được:

- Nhận bộ cặp đã khóa; gán `match / non_match / unknown` dựa trên evidence hợp lệ.
- Chạy batch có budget, checkpoint, dừng/tiếp tục và không gọi/ghi nhãn trùng cặp.
- Xuất kết quả, số đo và giao diện để Sơn–Long đọc, đồng ý/sửa và lưu quyết định.
- Phân biệt label máy, lỗi kỹ thuật, trạng thái verification và nhãn người.
- Đối soát đủ đầu vào/đầu ra; không báo hoàn tất khi còn pending/in-flight/lỗi chưa xử lý.

**Hai mốc tách biệt:**

| Mốc | Điều kiện |
|---|---|
| Hệ thống xử lý 10k | Có manifest đầu vào10k, kết quả/trạng thái mỗi cặp, chạy/resume đúng, log/budget/form/export dùng được, đạt gate pilot |
| Dataset 10k gold | Đủ 10k natural unique resolved được người duyệt và QA theo protocol; máy gán chưa duyệt vẫn silver |

Unknown hợp lệ được giữ trong kết quả máy, không tính vào quota10k resolved gold.
Cặp ngoài scope ghi riêng, không ép non_match; nếu có exclusions thì số nhãn có thể
ít hơn số đầu vào. Muốn đủ 10k cặp hàng hóa có nhãn phải bù từ train hợp lệ và tạo
manifest mới, không đếm exclusions/errors thành nhãn hoặc lấy dev/test bù số lượng.
Mục tiêu 30k là bước sau, không mở rộng phạm vi trước khi hệ thống10k được nghiệm thu.

## 2. Thiết kế chốt cho lần triển khai tới

- **LLM là labeler chính.** Mặc định Sonnet 5.5; output ngắn, không explanation dài
  hoặc confidence% tự khai. Chạy được labeler-only thật, không fake Agent bằng copy nhãn.
- **Agent là tùy chọn có điều kiện.** Vẫn Sonnet 5.5, key role riêng; trước mắt đưa
  challenge/advisory có ref. Chỉ giữ trong luồng chính khi đo được lợi ích.
- **Controller giữ nguồn, định tuyến và ngân sách.** Schema/ID/tenant/hash/span,
  request limits và phép quy đổi xác định vẫn kiểm chặt. Profile/role chưa được
  verifier hỗ trợ là `unverified`, không tự là semantic unknown hoặc nhãn sai.
- **Giữ identity sellable SKU.** Thiếu thuộc tính chỉ chặn khi cần phân biệt đúng
  biến thể/pack của ca đó; không đổi sang product family hoặc giả pack=1 để tăng yield.
- **Policy ngắn, có applicability.** Non_match cần khác biệt nhận diện có căn cứ;
  không cần thỏa checklist completeness dùng cho match. Dùng policy nhóm/examples
  liên quan, không nhồi toàn bộ thư viện vào mọi request.
- **Tái dùng code.** Không xây thêm framework, full taxonomy, web/catalog tools,
  training/student hoặc model mới nếu chưa có lỗi/nhu cầu đã đo.

Cơ sở và giới hạn: [nghiên cứu K33](../docs/research-annotation-policy.md).
[Hồ sơ nguồn K35](THAM_KHAO_NGHIEN_CUU_GAN_NHAN.md) ghi cụ thể mục/bảng/trang
tham khảo, lý do vận dụng và mapping task; đây là tài liệu tham khảo, không checklist khác.
Đây là định hướng triển khai; từng phần chỉ hoàn thành theo bằng chứng bên dưới.

## 3. Phần đã có để tái dùng

- [x] Workset mới có 10.000 train, 1.000 dev, 1.000 held-out; verifier nguồn PASS.
  Dev/held-out giữ nguyên selection/evidence bytes; không đổi purpose/group.
- [x] HH Tech đã live binding Sonnet cho cả 2 role bằng key riêng; có ledger/token/
  retry/timing và provider stop. Đây không là bảo đảm key/quota còn mở lần sau.
- [x] Đã có controller, extractor/cache, source binding, minimal patch, scope/router
  shadow, packet/form assisted và review import; không tự kế thừa thành nghiệm thu thiết kế mới.
- [x] Có frozen 40, kết quả SO/HS/SS và bảng đối chiếu4bên. Codex là AI có exposure,
  không human ground truth.40 cặp không có reference match, chỉ dùng dev/hồi quy.
- [x] Có form blind/timing và review store để tái dùng cho reference mới; chưa có
  packet mới tương thích đã nghiệm thu hoặc nhãn người mới.
- [x] Snapshot code K30 full 1.081 tests PASS/1 Windows skip, Ruff PASS; chỉ SOFTWARE QA.

Evidence chính: [kết quả40](../docs/archive/experiments/accelerated-sonnet40-results.md),
[mặc định model/role](../docs/archive/experiments/sonnet-default-roles.md),
[workset config](../configs/annotation/workset_train10k_candidate.v1.json).
Local workset: `data/annotation/workset-train10k-2026-10-30`;
manifest `8d5b0a2cf8c85543dbc8ad9b21c5ae97c898ee97855331a9a9c1b80a7f22f7f1`.

## 4. Thứ tự triển khai

| Task | Kết quả cần có | Trạng thái |
|---|---|---|
| SYS-01 | Contract và policy gọn, tách label với verification | DONE offline K36; nối runtime ở SYS-02 |
| SYS-02 | LLM-only chạy thật, output compact/source-valid | DONE offline K39, gồm UI V5 |
| SYS-03 | Agent advisory/selective, đo giá trị và bỏ lọt | TODO |
| SYS-04 | Tập kiểm người nhỏ và báo cáo chất lượng/coverage | TODO |
| SYS-05 | Runner10k: batch, budget, checkpoint, resume | DONE offline K38; live gate ở SYS-07 |
| SYS-06 | Review UI và export đủ 10k, drafts/provenance ổn định | DONE offline K39; không là nghiệm thu nhãn |
| SYS-07 | Thử thật theo tầng và khóa cấu hình | TODO |
| SYS-08 | Chạy 10k, đối soát và bàn giao | TODO |
| SYS-09 | Duyệt/QA và phát hành gold | TODO |

Codex chịu phần triển khai, kiểm thử và báo cáo. Sơn–Long gán nhãn tham chiếu,
duyệt kết quả và xử lý những quyết định nghiệp vụ còn mơ hồ; phân công QA/release
authority trước SYS-09, không tự tạo approval bằng metadata.

Đường kỹ thuật: **01→02→05→06**.04 bắt đầu song song;03 không chặn baseline labeler-only.
Smoke/frozen 40 kiểm kỹ thuật có thể chạy sớm sau01/02 và budget/preflight phù hợp.
Chọn cấu hình/GO scale ở07 cần01/02/04/05/06; chỉ đưa03 vào production nếu qua phép so.
08 sau gate07; smoke sớm không tự là nghiệm thu chất lượng.
Không bắt người duyệt hết300 trước khi tiếp tục code/offline; quality claim và scale
vẫn cần reference/QA phù hợp.50–100 mẫu khởi đầu chỉ để sàng lọc, không chứng minh lỗi rất thấp.

### SYS-01 — Contract và policy: nhãn không bị đồng nhất với verifier

- [x] Audit luồng hiện tại, viết bảng hard error / semantic contradiction / warning /
  unverified / policy gap; xác định chỗ đổi nhãn hoặc chặn chỉ vì chưa phủ profile.
- [x] Version contract cho labeler-only và optional reviewer; giữ raw proposal,
  chosen machine label, verification flags, execution status và human state riêng.
- [x] Chuẩn hóa cause: evidence thiếu thật, model abstain, verifier gap, policy gap,
  lỗi kỹ thuật. Cause do model tự khai không được controller coi là đã chứng minh.
- [x] Bỏ yêu cầu explicit regex anchor như điều kiện duy nhất công nhận một nhãn
  semantic; giữ nguồn quote/span đúng và cờ role-unverified khi chưa xác nhận được.
- [x] Policy v2 ngắn: đường match / discriminator non_match / unknown hợp lệ;
  required có điều kiện, namespace/model/size/pack được so đúng nghĩa; không đoán default.
- [x] Migration version rõ; không đổi schema/hash hoặc diễn giải lại các runs cũ.
- [x] Đồng bộ registry/launch policy phiên bản mới với thiết kế trên; các registry
  và trạng thái HOLD của lượt cũ là lịch sử, không tự trở thành approval cho lượt mới.
- **DoD:** fabricated cases chứng minh role chưa verify không tự biến nhãn thành
  unknown, đồng thời source giả/khác tenant/quote sai vẫn bị chặn. Có ca match,
  non_match, unknown, thiếu profile, lỗi số đo/model digits và pack applicability.

**K36 — 31/10/2026:** [bảng audit và contract](../docs/decision-first-contract.md),
config/result v5, policy `source_decision.v2`, registry v2 riêng. V5 không kế thừa
completion bắt buộc hai model; source/hash/span/tenant vẫn hard-check. Role chỉ
model khai giữ unverified, unknown cause giữ model-reported. Contradiction số học
gắn cờ, không sửa nhãn. Launch guard từ chối v5 cho tới khi SYS-02 nối runtime;
không dùng contract mới để tự chạy legacy hoặc phê duyệt scale.
Kiểm K36:107 focused PASS; full1.116 PASS/1 Windows symlink skip (148,63s),
Ruff/format/link/diff PASS. Đây là software QA, không đo accuracy.

### SYS-02 — Labeler-only thực sự hoạt động

- [x] Sonnet nhận tên gốc + unit observed/status + policy liên quan; không thêm
  giá/category/specs/web vào evidence khi chưa có phiên bản thử riêng.
- [x] Output tối thiểu3 nhãn, coarse reason/cause và refs cần kiểm; không bắt chép
  lại mọi facts, giải thích dài hoặc tự chứng nhận những check controller đã làm.
- [x] Labeler-only không gọi Agent, không tạo kết quả Agent giả; result/report/UI
  nhận diện được reviewer chưa chạy. Cache extraction theo record hash/version.
- [x] Cấp policy/examples liên quan từ cùng nguồn versioned; examples fabricated
  hoặc dev được chốt, không test. Profile thiếu đi generic path có hướng dẫn.
- [x] Retry lỗi kỹ thuật có cap và field diagnostics; không retry semantic unknown
  chỉ để ép ra resolved. Ghi first-pass, mọi attempts và usage thiếu/uncertain.
- **DoD:** offline E2E+fake HTTP đúng key/model/contract,0callsAgent ở labeler-only;
  preserve item/tenant/evidence; bound output/request và không lộ raw/keys trong logs.

**K37 — 31/10/2026:** runtime V5 dùng runner/ledger/worker/cache cũ, chỉ reviewer off;
fake HTTP xác nhận chỉ key/model role LLM và0call Agent. Policy group là hint explicit
hoặc generic, examples hiện rỗng. JSON/report/manifest mới nhận reviewer null thật;
không xuất packet v4 giả. Checkbox có UI còn mở cho SYS-06, không gọi CORE DONE là
hoàn thiện toàn bộ pipeline.58 tests contract/E2E offline PASS (6,21s);
full1.139 PASS/1 Windows symlink skip (150,38s), Ruff/format/link/diff PASS.
Smoke2 và frozen40 private setup/preflight PASS, giữ selection/order/item hashes
gốc, chỉ policy/config/batch version mới. Launch tại
`artifacts/labeler-only-v5-2026-10-31-k37/{smoke2,frozen40}-launch.json`;
chưa chạy Live, chưa kiểm key/quota hoặc đo chất lượng/chi phí. API trả phí0.
K39 đã khép phần UI/import với packet V5 thật; không fake Agent để dùng renderer cũ.

### SYS-03 — Agent có giá trị đo được

- [ ] Đầu ra keep/challenge ngắn với issue/ref; không tạo fact mới, tự chứng nhận
  gold hoặc đổi label chỉ vì verifier đỏ. Advisory giữ cả proposal gốc và đề nghị.
- [ ] Router dựa tín hiệu quan sát được, không dựa confidence% tự khai. Ghi quyết
  định route trước output Agent; thiếu evidence không giải được thì không gọi nhiều vòng.
- [ ] Policy nhóm ưu tiên preload cho labeler/reviewer. Nếu cần tool get_policy,
  chỉ đọc policy/version được cấp; thử tool sau khi có nhu cầu, không mở web/SQL/shell.
- [ ] So baseline và Agent trên cùng dữ liệu; đo nhãn bị sửa, harm/benefit theo
  người, cost và thời gian review. Không lấy agreement AI/keep count làm accuracy.
- [ ] Sample ngẫu nhiên nhóm không route và log xác suất để đo missed errors;
  trước nghiệm thu router có thể shadow trong phép thử budget nhỏ.
- **DoD:** quyết định KEEP/DEFER/OFF dựa số đo; OFF phải chạy được10k bình thường.
  Không giữ Agent trong mọi cặp chỉ vì tên đồ án có chữ Agent.

### SYS-04 — Reference và phép đo đủ dùng để quyết định

- [ ] Tái dùng40 cũ kiểm hồi quy, ưu tiên9 proposal non_match/2 patch đã phát hiện và
  sample unknown; không gọi review Codex là nhãn người hoặc confirmation độc lập.
- [ ] Chuẩn bị reference mới ban đầu 50–100 cặp từ vùng phù hợp, có stratification,
  exposure/probability/seed. Tìm candidates match/hard bằng retrieval rồi người xác
  minh; không tự tạo positive hoặc suy label từ score để đủ cơ cấu.
- [ ] Sơn/Long initial-label mù riêng, lưu timing/draft; xử lý bất đồng, unresolved
  giữ riêng. Policy/example dùng sửa từ reference thì tập đó trở thành calibration/dev.
- [ ] Chốt applicability/scope/pack còn mơ hồ trên ca cụ thể. Scope phải là trạng
  thái riêng; không tự dùng rule would-exclude chưa audit làm ground truth.
- [ ] Chốt quality constraints, acceptable degradation, class coverage và confidence
  requirement trước chọn cấu hình. Mẫu nhỏ không đủ thì mở rộng, không suy 0 lỗi là tuyệt đối.
- [ ] Report precision/recall theo class, resolved coverage, missed opportunities
  (model unknown/người resolved), unsupported resolved, technical failures và uncertainty.
- **DoD:** có reference người và bảng so A:LLM-only / B:+policy-examples / C:+Agent
  khi cần. Cùng ordered pairs/settings/retry, lặp theo budget; chưa có match thì chưa
  kết luận hiệu quả lớp match. Confirmation/held-out giữ ngoài mọi vòng chọn cấu hình.

### SYS-05 — Runner xử lý 10k có kiểm soát

- [x] Một coordinator chia workset thành batch có ID/hash/policy version; tận dụng
  runtime≤100 cặp/batch, không sửa cap để nhét10k vào một request/run legacy.
- [x] Khóa ordered execution manifest/seed để batch đầu không chỉ là đầu file một
  nhóm hàng; dedupe cả giữa batches và qua resume, không đổi tập cặp/split khi đang chạy.
- [x] Chốt global calls/tokens/retries/concurrency/time caps trước live; workers
  tính trên toàn job. Tổng cap không bị nhân vô tình khi chạy nhiều batch song song.
- [x] Ghi VND thực nếu meter có nguồn tin cậy; chưa có thì null và báo giới hạn.
  Dừng bằng calls/tokens phải enforce được; không giả có VND hard stop khi chưa tích hợp giá/meter.
- [x] Checkpoint bền: pending/in-flight/completed/failed/interrupted tách rõ; resume
  bỏ qua kết quả đã commit. Call kết quả không rõ không tự replay tính tiền lần nữa.
- [x] Stop/resume rõ cho invalid key/quota/credit/HTTP errors/timeouts và operator
  stop; log mã lỗi, không key/raw response. Không silent fallback model/key/policy.
- [x] Progress/report atomic theo batch và toàn job: attempted/labelled/failed/
  excluded/pending, label counts, usage/cache, wall/p50/p95, stop reason và resume command.
- [x] Preflight verify source/code/config/model-role mapping; quyền API thực tế
  kiểm riêng bằng smoke Live. Không Live thì không đọc key hoặc gọi mạng; không
  ghi đè artifact cũ để vượt pin/checkpoint.
- **DoD:** fabricated multi-batch E2E pause/resume/duplicate/tamper/provider stop
  PASS; calls không lặp cho cặp đã hoàn tất, global caps đúng khi cạnh tranh; không mất kết quả.

**K38 — 31/10/2026:** [coordinator](../docs/labeling-job-coordinator.md), job config v1,
200×50 theo seed, một ledger/guard toàn job; batches tuần tự,≤4 workers trong batch.
Caps global và batch cùng transaction; stop trước intent giữ pending, không tạo
model failure giả. Resume không replay complete/failed/uncertain dispatch. JSON
snapshot atomic, chunk tên theo hash bất biến, report tổng không tự là gold.
Load fixture10k tạo200 batches và chỉ một fake call; không10k model calls.
Full1.158 PASS/1 Windows symlink skip185,47s sau sửa legacy index; Ruff/format/diff PASS.
Business job10k/200 batches đã qua source/code/config offline preflight, API0,
`data/annotation/sonnet-labeler-job10k-v1`, manifest
`518d064b93b8dc1b76779aed25f7ccaf3ded8474e79274db8274d4383878a64a`.
Caps versioned là draft để enforce, không là budget/quality approval cho Live.
UI/import V5 vẫn SYS-06, không packet v4 giả; K37 setup pins giữ lịch sử, không tự cập nhật.

### SYS-06 — Người dùng xem và duyệt được kết quả 10k

- [x] Index/progress chung, lọc batch/label/unknown cause/flags/challenge/pending;
  pagination hoặc chunk loading, không render10k cặp nặng trong một trang.
- [x] Hiện tên/unit-status và nhãn LLM; Agent chỉ hiện nếu thực sự đã chạy, tách
  unverified/technical errors khỏi label. Có thể đối chiếu trước/sau Agent.
- [x] Hai reviewer độc lập về assignment/draft; Agree/Edit/Save rõ, không tự tính
  đã duyệt khi mở trang. Unknown cần reason; cancel không ghi đè quyết định đã lưu.
- [x] Task IDs/drafts/progress giữ ổn định khi resume/re-export; có autosave/backup
  và export/restore. Import có source/policy/revision binding, không gộp sai reviewer.
- [x] Duy trì blind mode đúng dữ liệu cho reference, không chỉ CSS ẩn nhãn máy;
  assisted review không được đổi cờ thành blind sau khi xem proposal.
- [x] Export máy/human riêng, giữ trạng thái adjudication/release riêng; manifest/hash/version, evidence refs,
  execution/human/release statuses và thời gian. Raw/model outputs chỉ private artifacts.
  **K39 điều chỉnh phụ thuộc công khai:** phần xuất adjudicated thực chuyển sang
  SYS-09 cùng adjudication/QA, không bỏ yêu cầu hoặc tạo dataset adjudicated giả.
- **DoD:** QA bằng fabricated data ở quy mô10k về load/filter/draft/resume/import;
  human progress không mất/trùng, terminal không lộ nghiệp vụ. Software load test không là label QA.

**K39 — 31/10/2026:** [hướng dẫn UI/import](../docs/review-v5-operator-guide.md).
V5 assisted packets không kế thừa fake Agent; index25 batches/trang, form≤100 cặp.
Nguồn đã import có thể nạp lại đúng reviewer; không ghi đè nháp browser. Namespace
origin/batch/execution/reviewer ổn định, archive packet/result hashes bảo vệ resume/
restore/import. Unknown cần reason, cancel không commit; import replay idempotent,
stale/conflicting revision/wrong origin/reviewer/result bị chặn. Timing sidecar riêng.
ZIP local riêng reviewer, không gửi file ra ngoài. Blind reference cũ giữ payload
không nhãn máy; V5 assisted không được đổi exposure thành blind, chưa có reference mới.

Load test10k synthetic results/200 batches/400 forms, import/replay50 scripted labels,
chỉ1fake provider call rồi populate fixtures offline; không10k model predictions.
Full1.168 PASS/1 Windows symlink skip319,71s, Ruff/format/link/diff PASS. Native QA
demo riêng đã kiểm Agree, unknown reason, cancel, reload và reviewer isolation;
nhãn scripted/nhấp demo không tính human reference hoặc gold.

Active job tại K39: `data/annotation/sonnet-labeler-job10k-v2`, manifest
`7622610a3117428101ebf9cb6320ede09216c2854cc7940e7aaa299b85a35807`.
Source/code/config preflight PASS; UI `run/review/index.html` có10k pending,
ledger0calls, human0/gold0; key/quota NOT_TESTED. K37/K38 roots giữ nguyên lịch sử.

**K41 — 31/10/2026, khắc phục dừng sớm và chạy tiếp checkpoint:**

- [x] Chẩn đoán từ ledger: 6 calls, 5 review-ready, 1 provider-error, 9.994 pending;
  nguyên nhân dừng là fail-fast mọi provider error, chưa rõ subtype của lỗi cũ.
- [x] Config job v2 cô lập lỗi provider đơn lẻ, cooldown, circuit breaker; auth/
  billing/request fatal dừng ngay. Diagnostics subtype an toàn, không raw response.
- [x] Recovery opt-in tối đa một lần/cặp, trong cap 2 calls/cặp và global budget;
  reservation chưa rõ không xóa, lịch sử lỗi/timing giữ riêng. Không replay cặp đã xong.
- [x] Continuation mới có pin/code/config riêng, bảo toàn frame, 5 kết quả, 6 calls,
  usage và review-origin; parent v2 không sửa. Không re-pin hoặc tạo job trắng.
- [x] Script PowerShell preflight/live/stop/resume, tiến độ mỗi batch, một launch
  config đã pin; [hướng dẫn vận hành](../docs/labeling-provider-resilience.md).
- [ ] Quan sát live tiếp theo: key/gateway/quota, lỗi mới và hiệu quả recovery;
  K41 chỉ kiểm phần mềm/offline, không gọi API hoặc tick QA/gold.

Active root tại K41 **`data/annotation/sonnet-labeler-job10k-v3`**, manifest
`504e32f9b5fda76b2429787b614a5c6f3b04720d08daeb6e6bfd9a94cf7877aa`.
Giữ global cap12k calls/120M tokens/2k retries/12h, giảm worker4→2.
Lệnh không cần activate venv: `.\scripts\Run-Labeling10k.ps1` để preflight;
thêm `-Live -RecoverProviderFailures` để chạy toàn bộ phần còn lại.
Kiểm K41: **1.188 PASS / 1 Windows symlink skip, 295,28 giây**, Ruff/format
toàn repo PASS; PowerShell parse/preflight và mock live/stop arguments PASS.
Audit checkpoint độc lập PASS, 0 API calls trong lượt sửa/kiểm này.

### SYS-07 — Thử thật theo tầng, chọn cấu hình rồi khóa

- [ ] Chốt batch/budget và tiêu chí dừng trước từng thử; kế thừa quyền user đã giao,
  không hỏi lại thao tác thường lệ. Tạo checklist không tự là lệnh mở API hàng loạt.
- [ ] Smoke nhỏ kiểm binding/schema/usage; frozen 40 so cấu hình trên cùng đầu vào,
  report cả labeler-only và Agent nếu có.40 cũ không thay reference người mới.
- [ ] Pilot 100 từ execution manifest đa dạng, rồi 1000 khi pilot đạt; review mẫu
  các resolved/unknown/flags theo xác suất. Không cần chờ đủ 300 audit để viết code.
- [ ] Khóa decision rule/model/policy/router/budget trước scale; nếu đổi sau pilot,
  version/bundle mới, không nối lượt hoặc gọi kết quả dev là confirmation.
- [ ] Gate scale gồm source integrity + technical stability + quality/coverage
  theo reference người + ngân sách/công duyệt. Không dùng “0 qua regex gate” làm lý
  do duy nhất chặn, cũng không dùng “không lỗi JSON” làm lý do duy nhất mở10k.
- [ ] Nếu cặp có đủ evidence nhưng model thường abstain, sửa đúng failure class;
  nếu input thực sự thiếu, giữ unknown. Không tối ưu đến một unknown ratio tùy ý.
- **DoD:** có quyết định GO/HOLD có số đo và cấu hình đã pin, dự báo thời gian/chi
  phí có giả định rõ. Thiếu độ chính xác phép đo thì bổ sung mẫu, không tự tick đạt.

### SYS-08 — Chạy và bàn giao10k

**K44 — 01/11/2026:** user đã chạy hết 200 batches; đối soát frame 10.000 unique
items/positions, 200 batches; SQLite OK, không open phase/in-flight/pending.
Có **9.991 review_ready + 9 failed** (8 source_invalid, 1 usage invalid), nên
machine processing vẫn `INCOMPLETE`, SYS-08 chưa đóng. 10.265 annotator calls,
Agent0; 551 match / 3.471 non_match / 5.969 unknown, human0/gold0. Chỉ 4.022
proposal resolved, chưa đạt quota 10k resolved được người duyệt.

- [x] Bàn giao phần đã hợp lệ: hai gói offline riêng reviewer-01 (Sơn) và
  reviewer-02 (Long), mỗi gói200forms,9.991cặp; audit hash/packet/reviewer isolation
  PASS, giữ nguyên calls/results. Artifacts private tại
  `artifacts/review-handoff-2026-11-01-k44/`, hướng dẫn trong folder và review guide.
- [ ] Chẩn đoán/giải quyết 9 lỗi còn lại theo provenance và budget rõ; không giả
  unknown hoặc sửa checkpoint để đủ10k. K44 không phát sinh API.
- [ ] Xác nhận phạm vi với Long: frame hiện là catalog–catalog khác công ty,
  không phải invoice→target catalog. Nếu mục tiêu cuối khác, ghi đúng vai trò bộ
  này và xây input/eval protocol phù hợp; không đổi tên kết quả hoặc dùng sai benchmark.
- [ ] Duyệt chung30–50cặp thuộc cả3nhãn trước khi huy động review toàn bộ;
  kiểm guideline/evidence sufficiency và nguyên nhânunknown; assisted không là blind.

**K45 — 01/11/2026, dọn repo theo yêu cầu:** gỡ 3 launcher 40/50/100, tiện ích
status batch50 và4launch/index trỏ các run cũ; không còn executable references tới
8file đã gỡ. Bản gốc/hash lưu private artifacts và có lịch sử Git. README và6hướng
dẫn cũ phân biệt đường chạy10k với lệnh thí nghiệm lịch sử; ignore temp/backup/log.
Giữ các decoder/runtime/config còn được CLI/test/checkpoint tham chiếu. Kiểm độc
lập implementation pin, manifest và machine results/calls không đổi; API0. Không
đổi trạng thái9lỗi hoặc QA/gold khi dọn file. Kiểm K45: **1.188 PASS / 1 Windows
symlink skip, 362,06 giây**; Ruff/format/preflight và71local links PASS. Commit/push
và dọn cache local ghi ở nhật ký ngày, không đưa dữ liệu hoặc key vào Git.

**K46 — 01/11/2026, dọn cấu trúc toàn repo:** 15 module cũ chuyển vào
`src/entity_matching/annotation/legacy/`, 16 config lịch sử vào `configs/annotation/legacy/`;
import/monkeypatch/recipe paths cập nhật, không xóa regression coverage. Thêm bản đồ
repo và README từng nhóm; 17 tài liệu thử nghiệm chuyển `docs/archive/experiments/`,
link nội bộ được chuyển theo. Job template v2 thay template v1 lịch sử cho prepare mới.
Implementation hash bao gồm cả namespace legacy. Layout continuation chỉ giữ
nguyên job config v2, kiểm snapshot/frame/ledger, giữ ancestor chain và review origin.
Fixture kiểm submission cũ qua nhiều đời continuation, chặn đổi worker/config.

Active root **`data/annotation/sonnet-labeler-job10k-v6`**, manifest
`df8973b22689e77782552078731211f42f5f5f13d8e3fbed451bbaaf5f7d30e7`.
Kế thừa nguyên9.991ready/9failed/10.265calls, không API mới. ZIP K44 không đổi;
import dùng root/pin mới, namespace packet vẫn gốc. Không đạt QA/gold chỉ vì dọn code.
Kiểm K46: full **1.189 PASS / 1 Windows symlink skip, 367,19 giây**; sau chuẩn hóa
source LF, 45 job/recovery/review tests PASS206,63s. Ruff/format,217local links và
preflight active root PASS; config bytes, mọi non-meta table và446packet cũ đối
soát nguyên vẹn. Snapshot/attempts giữ private, không API hoặc dữ liệu mới vào Git.

- [ ] Chạy phần còn lại theo coordinator đã nghiệm thu; giám sát stop rules và
  audit định kỳ. Không đồng thời rerun/reroll cùng cặp gây nhân tiền hoặc đếm trùng.
- [ ] Đối soát10k unique inputs với outputs; không thiếu/trùng identities, pending/
  in-flight chưa xử lý. Technical failure còn tồn tại thì trạng thái chưa hoàn tất.
- [ ] Xuất label counts/coverage, technical/verification/policy/exclusion counts,
  total calls/tokens/cache/VND hoặc missing cost, wall time và source/code/config pins.
- [ ] Test resume và review import trên kết quả đã hoàn tất bằng thao tác không
  phát model call mới; archive manifest/results bất biến, giữ human store riêng.
- [ ] Bàn giao một lệnh chạy/preflight/resume/status/stop và link/packets review
  cho từng người. Localhost chỉ máy hiện tại; có gói offline nếu Long dùng máy khác.
- **DoD hệ thống:**10k inputs được đối soát, mọi cặp eligible có3-label result hợp
  lệ, exclusions riêng, không còn lỗi/pending chưa xử lý; UI/export/report dùng được.
  Không gọi là10k nhãn nếu có exclusions; không gọi là10k gold khi chưa review/QA.

### SYS-09 — Nghiệm thu nhãn và gold, không đánh đồng với chạy xong

- [ ] Xây và kiểm export adjudicated từ quyết định adjudicator thực, cùng provenance/
  history riêng khỏi machine và initial human labels. Chuyển từ SYS-06 tại K39;
  chưa adjudicate thì trạng thái NOT_PERFORMED, không xuất gold giả.
- [ ] Train theo protocol một người duyệt toàn bộ, người thứ hai kiểm ca rủi ro
  và mẫu ngẫu nhiên; reference/test hai người initial mù, có adjudication/unresolved.
- [ ] Khóa audit frame/rates/error thresholds/escalation/release owner trước QA;
  thu timing thực, mở rộng audit/affected-slice review khi fail, không ép đồng thuận.
- [ ] Đủ class/hard/group composition đã chốt; kiểm record overlap và identity
  leakage sau review. Không bù số bằng đảo cặp, synthetic hoặc silver chưa duyệt.
- [ ] Policy đổi có version/impact; semantic change review lại affected slice,
  editorial phải có compatibility review; không biết impact thì flag cả batch liên quan.
- [ ] Release gold có manifest/dataset card/provenance/quality limits và người
  chốt. Chưa đủ 10k resolved đạt QA thì lấy bổ sung train theo manifest mới và tiếp tục review.
- **DoD gold:** đủ 10k resolved human-reviewed đạt QA, công bố riêng unknown/silver/
  excluded/errors. Đây là gate dữ liệu, không thay thế DoD vận hành SYS-08.

## 5. Kỷ luật tiến độ và điều kiện dừng mở rộng

- Chỉ tick khi expected/observed, đầu ra và kiểm tương ứng đã có bằng chứng.
  Không chuyển checkbox baseline thành hoàn thành các task mới.
- Mỗi task lớn: làm một logical step → kiểm thích hợp → ghi ngày/Kxx và số đo/
  lỗi/correction/phương án → cập nhật checklist → commit đúng scope. Không push/branch mới.
- Python thay đổi: focused tests và checks theo AGENTS, `uv sync --locked`,
  `uv run --locked pytest`, `uv run --locked ruff check .`, format check.
  Docs-only kiểm liên kết/nội dung/diff, không chạy tests để tăng số.
- Test dùng fabricated fixtures; raw/credentials/datasets/results/ledger không
  Git hoặc console. Nhật ký ngày local ignored, không sửa lịch sử FAIL thành PASS.
- Khi đạt SYS-08, dừng thêm model/tool/framework không cần thiết, tập trung review/
  QA. Vấn đề mới có ticket/evidence/impact/version; không viết lại toàn pipeline.

**Bắt đầu tiếp theo (K41):** user đã yêu cầu vận hành toàn bộ; continuation v3 và
script đã sẵn cho operator chạy phần còn lại. SYS-04 reference người và SYS-07
quality/pilot gates vẫn chưa nghiệm thu, không tự tick theo preflight phần mềm.
SYS-03 vẫn tùy chọn sau baseline. Cần setup mới cho frozen40 sau thay đổi code;
không re-pin artifacts cũ. Phân biệt rõ lệnh chạy được với chất lượng gold đã đạt.
