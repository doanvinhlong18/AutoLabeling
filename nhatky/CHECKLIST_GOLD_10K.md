# Checklist triển khai LLM–Agent → 10k gold

**Ưu tiên từ 30/10/2026 K26:** dùng [checklist hoàn thiện mới](CHECKLIST_HOAN_THIEN_GOLD.md)
để triển khai theo calibration/reference và số đo. File này giữ quyết định/lịch sử
cũ; checkbox phần mềm không thay nghiệm thu chất lượng hoặc trạng thái plan mới.

Ngày chốt: **29/10/2026, Asia/Saigon**. Version kế hoạch: **gold-10k.plan.v1**.
Nguồn quyết định: bản chốt và bốn bổ sung được Sơn giao trong chat hiện tại.
Đây là workboard mới cho giai đoạn này; checklist cũ giữ làm lịch sử, không suy
trạng thái hoàn thành từ các checkbox cũ. File này và checklist tối ưu mới được
allowlist riêng trong Git; các
nhật ký, dữ liệu nghiệp vụ, credentials và artifacts khác vẫn nằm ngoài Git.

## 1. Mục tiêu và phạm vi đã chốt

- **Ưu tiên trước API mới:** [CHECKLIST_TOI_UU_PIPELINE](CHECKLIST_TOI_UU_PIPELINE.md),
  ngày 30/10. [Bảy identity profiles v1](../docs/required-identity-attributes-v1.md)
  đã chốt thiết kế theo ủy quyền người dùng; chưa load vào runtime/đổi nhãn cũ.
  Hai cấu hình mới phải dùng cùng policy/compact contract, rule auto-label tắt.
- **MVP:** đối sánh catalog–catalog khác công ty, cặp vô hướng, mức sellable SKU.
- **Đầu ra chính:** tối thiểu **10.000 cặp tự nhiên, unique, resolved match/non_match**,
  đã được human review và đạt protocol/QA của partition. Đảo A/B không tạo cặp mới.
- **Mở rộng:** 30.000 cặp chỉ sau khi 10k đạt gate, đủ coverage, năng lực reviewer
  và ngân sách; không tự chạy thêm để đạt mốc tùy chọn.
- Unknown, unresolved, execution failure, synthetic và silver chưa được duyệt
  từng cặp không tính vào quota. Giữ chúng riêng cùng provenance.
- Dataset card phải tách **human-reviewed train** với **independent reference/test**;
  không khẳng định chúng có cùng mức kiểm chứng. Counts train/dev/test không đếm trùng.
- Sonnet 5.5 gán nhãn (`API_KEY_LLM`); Opus 5.5 hỗ trợ/review (`API_KEY_AGENT`) qua HH Tech.
  Không dùng DeepSeek trong đợt này. Key chỉ ở môi trường, không vào output/Git.
- Evidence MVP: tên gốc + trusted unit và trạng thái. Context/catalog search là
  thí nghiệm sau; precedent/web chưa là dependency của MVP.
- Chưa triển khai training matcher, phục vụ inference hoặc invoice-to-catalog.
- Không dùng similarity, retrieval rank, tên trùng hay model agreement làm gold.

## 2. Điểm xuất phát đã kiểm tra — không phải nghiệm thu gold

- [x] Đã có source/evidence/candidate contracts và lexical pilot 100 queries/4.801 cặp.
- [x] Đã có controller, hai key HH Tech, validators cơ bản và form assisted review.
- [x] Đã có **blind review packet/form riêng** trong `annotation/review_form.py` và
  `ReviewPacket.v1(review_mode=blind_reference)`; cần mở rộng, không xây lại từ số 0.
- [x] Pilot thật ngày 29/10 đã thử 50 cặp development: 50 lượt Sonnet, 24 lượt Opus,
  24 cặp review-ready, 20 invalid_output và 6 provider_error. Không retry/tools.
  Đây là bằng chứng kết nối/cost pilot, không matching accuracy hoặc human gold.
- [x] Mốc kiểm thử phần mềm sau cost-pilot: 750 passed, 1 Windows symlink skip;
  Ruff check/format PASS. Không dùng số test phần mềm thay quality gate nghiệp vụ.
- [ ] Chưa có nghiệm thu extractor đầy đủ, semantic validator, router đã calibration,
  reference mù mới, assisted adjudication store hoàn chỉnh hoặc gold release 10k.

Bằng chứng local: `artifacts/hhtech-cost-pilot-2026-10-29/cost-summary.json`,
`run-v1/manifest.json`, `run-v1/report.json`. Không copy rows/payload/labels thật vào checklist.

## 3. Quy tắc làm việc và commit

1. Mỗi task lớn: kiểm bằng chứng → nêu expected behavior → làm từng logical step
   → kiểm observed behavior → ghi giới hạn → cập nhật checklist → commit riêng.
2. `[x]` chỉ khi toàn bộ DoD đạt, có evidence. Code/fixture PASS khác live acceptance.
   Dùng TODO / IN_PROGRESS / WAITING_DECISION / WAITING_REVIEW / PASS / HOLD khi cần.
3. **Commit sau mỗi task lớn hoàn tất**, không dồn nhiều giai đoạn; dùng Conventional
   Commits, mô tả tiếng Việt. Chỉ stage file đúng scope; không gom thay đổi có sẵn,
   không `git add .`. Không tạo branch, đổi remote hoặc push khi chưa được yêu cầu.
4. Thay đổi Python: `uv sync --locked`, focused tests, `uv run --locked pytest`,
   `uv run --locked ruff check .`, `uv run --locked ruff format --check .` và
   `git diff --check`. Giải thích skip; không coi SKIPPED là PASS. Docs-only kiểm
   nội dung, liên kết, diff và phạm vi staged; không chạy lại toàn bộ Python vô cớ.
5. Test dùng fabricated fixtures. Raw bất biến; giữ ID/scope/hash/policy/evidence;
   không log rows, identifiers nghiệp vụ, giá, contacts, key hoặc raw provider errors.
6. Held-out tuyệt đối không tham gia chọn rules, prompts, tools, thresholds,
   checkpoints, quotas theo nhãn hay router. Không gọi API thêm ngoài batch/budget được giao.

## 4. Protocol duyệt và trách nhiệm

| Partition | Protocol | Điều kiện được tính quota |
|---|---|---|
| Calibration/reference | Hai người initial judgments mù với model và với nhau; adjudicate | Resolved, đúng policy hiện hành, không đếm trùng với release |
| Held-out test | Hai người duyệt đầy đủ, độc lập trước adjudication | Đủ judgments, xử lý bất đồng, source/split/QA PASS |
| Train | Một người duyệt toàn bộ; người kia duyệt mọi ca rủi ro + mẫu ngẫu nhiên | Mỗi cặp có human decision explicit; audit/QA của block PASS |
| Dev | Reference mù dùng để calibration/so cấu hình; ghi rõ exposure nếu assisted | Purpose development, không tái đặt thành held-out |
| Chưa duyệt từng cặp | Silver, có thể audit nhưng giữ tên/provenance riêng | Không tính vào 10k |

- Sơn và Long là hai reviewer dự kiến theo workflow hiện có. Phân lịch, người duyệt
  chính từng batch, adjudicator và quyền release phải được ghi nhận thực tế ở G01.
- Nếu hai người không giải quyết được: HOLD/unresolved; cần người nghiệp vụ phù hợp
  hoặc evidence bổ sung. Không ép đồng thuận hoặc tự bổ nhiệm một adjudicator giả.
- Human đã xem proposal không được ghi lại thành blind judgment bằng cách đổi cờ UI.

## 5. Các quyết định bắt buộc có cấu trúc từ G01

### D01 — Thành phần và khả năng đạt 10k (sơ bộ G02, khóa số tại G07)

- [ ] Định nghĩa hard/challenge slices bằng tín hiệu quan sát và policy; freeze trước
  sản xuất. Không dùng confidence tự khai hoặc disagreement đơn lẻ làm ground truth.
- [ ] Ghi `min_match_pairs`, `min_non_match_pairs`, `min_hard_pairs`/tỷ lệ hard,
  coverage nhóm hàng/scope, số resolved theo train/dev/test và điều kiện mở rộng pool.
- [ ] Chốt giá trị bằng thống kê pool + yield/pilot có nhãn development; ban đầu là
  **NOT_SET**, không tự coi đã approved. Không suy số match từ điểm retrieval.
- [ ] Tính examined pairs, positive yield và giờ người cần thiết; nếu không đủ
  positive thì mở rộng tìm candidates/evidence, không nới policy hoặc ép nhãn.
- [ ] Reconcile `N_match + N_non_match >= 10.000`; đồng thời mọi class/slice/split
  floor đã duyệt phải đạt. Tổng đủ nhưng thiếu composition → HOLD release.

### D02 — QA/audit và quyền quyết định (cấu trúc G01, số khóa tại G07)

- [ ] Khai báo audit frame: người thứ hai review 100% ca rủi ro/Agent sửa nhãn,
  cùng mẫu ngẫu nhiên từ phần còn lại; phân tầng theo nhãn/slice/batch/model/policy.
- [ ] Ghi `initial_audit_rate` hoặc cỡ mẫu mỗi tầng, xác suất/weights, seed,
  `error_tolerance` theo tầng/nhãn, confidence level, kế hoạch mở rộng mẫu và
  số vòng/cỡ mẫu tối đa. Giá trị số chưa khóa → không chạy production.
- [ ] Audit lỗi nội dung ưu tiên judgment không thấy đề xuất máy/người duyệt trước;
  ghi exposure. Dữ liệu hỗ trợ và independent audit phải báo riêng.
- [ ] Quy tắc PASS: đủ review bắt buộc, class/slice floors, không lỗi integrity/leakage
  và chất lượng đạt ngưỡng/độ bất định đã khóa. Agreement/kappa không thay accuracy.
- [ ] Nếu khoảng tin cậy chưa đủ kết luận: HOLD và mở mẫu theo kế hoạch đã định;
  nếu lỗi vượt tolerance theo quy tắc đã khóa: HOLD, review lại toàn block bị ảnh hưởng
  hoặc sửa quy trình rồi tạo version mới. Không lặp lấy mẫu đến khi tình cờ PASS.
- [ ] Lỗi source/scope/hash/leakage → HOLD ngay, không chờ tỷ lệ audit.
- [ ] Ghi named QA owner, adjudicator, release approver và lịch sử quyết định.
  Không publish chỉ bằng hai model đồng ý hoặc một checkbox máy complete.

### D03 — Guideline đổi giữa chừng (đóng tại G01)

- [ ] Mọi sửa đổi có version/hash/changelog và phân loại tác động; không sửa ngược
  policy trong judgments/artifacts đã seal.
- [ ] Sửa chính tả/trình bày không đổi semantics: giữ judgment cũ; chỉ tạo compatibility
  decision có căn cứ sau impact review, không tự thay hash/version cũ.
- [ ] Đổi identity/thuộc tính phân biệt/unknown rules/evidence: flag các cặp có thể bị
  ảnh hưởng để review lại; chưa chứng minh tương thích thì không tính vào release mới.
- [ ] Không xác định được impact scope → coi toàn partition/batch liên quan bị ảnh hưởng.
  Giữ initial decisions, revisions và adjudication append-only, không ghi đè.
- [ ] Nếu đã xem held-out để quyết định sửa policy: ghi test đã bị ảnh hưởng, dừng claim
  test độc lập và lập evaluation release mới; không tune bằng test rồi giữ tên test cũ.

## 6. Workboard — làm từng task lớn

### G00 — Chốt checklist và baseline trạng thái

- [x] Khảo sát code/forms/checklists/artifacts hiện có; phân biệt triển khai và kết quả thật.
- [x] Ghi mục tiêu 10k, protocol, D01–D03, dependencies và commit gates trong file mới.
- [x] Kiểm file/links/diff/staged scope; commit riêng checklist và ngoại lệ ignore. Hash tra Git history; ghi lại ở lần cập nhật sau.
- **DoD:** file đọc được trong `nhatky`, không raw/key; chỉ checklist mới và ngoại lệ
  Git ignore tương ứng được commit. Không commit code HH Tech có sẵn trong worktree.
- **Commit:** `docs(plan): chốt checklist triển khai dataset 10k có kiểm duyệt`.

### G01 — Guideline, contracts, fixtures và protocol nền tảng

- [x] Soạn guideline v0 để calibration, dựa policy hiện tại; giữ nguyên version đã pin.
- [x] Đặc tả `execution_status`, `human_review_status`, `release_status`; semantic labels
  tách error/routing; unknown lý do data khác policy_review/unresolved.
- [x] Đặc tả attributes/comparisons/decision; value/status/evidence/span trên raw text
  cố định, Unicode code point; derived phải có phép biến đổi và source refs.
- [x] Đặc tả policy-version compatibility, cache key (record/text hash + extractor/config
  version), sampling probabilities/purpose/split và review/exposure lineage.
- [x] Tạo fabricated fixtures + expected behavior cho: `500 g = 0,5 kg`, `0,5 mm != 0,7 mm`,
  số trong model không là size, unit viết tắt/không dấu, pack `x12`, `2x500g` khác
  `1x1kg` ở pack SKU, missing/ambiguous/untrusted và evidence spans sai.
- [x] Fixtures có cả lỗi extractor/rule; match/non_match phụ thuộc full identity policy,
  không suy nhãn chỉ vì hai đại lượng bằng/khác nhau.
- [x] Điền cấu trúc D01–D03, ghi reviewers dự kiến và roles/thresholds còn NOT_SET; đặc tả retry/batch/token/budget policy. Sonnet/
  Opus keys và gateway route phải giữ tách biệt trong traces/đo chi phí.
- **DoD:** schemas/guideline/fixtures versioned, không mâu thuẫn; ghi quyết định còn mở
  và người phụ trách. Draft schema/fixtures có thể commit trước sign-off nghiệp vụ;
  không ghi trạng thái approved giả. Chưa cho phép production.
- **Commit:** `feat(annotation): thêm contracts và fixtures cho gán nhãn có evidence`.

### G02 — Candidate pool, composition, sampling và split

- [x] G02a — Read-only candidate graph profiler: 4.801 cặp/4.751 records/90 components,
  lớn nhất 193 records (~4,06%); chưa chia split hoặc suy yield. Xem [preflight G02a](../docs/candidate-pool-readiness.md).

- [x] G02b — Planner reservation-aware version riêng: giữ 1.715 records/29 groups ở development;
  thử metadata plan 200 train/300 development/50 held-out candidates, replay PASS; chưa final split 10k.
  Xem [reserved sampling](../docs/reserved-sampling.md).
- [x] G02c — Tích hợp chọn lọc báo cáo lexical của Long (`22e7c43`), sửa directed-rank
  cutoff, baseline snapshot/hash và monitor failure. Schema report v2 ghi rõ v0
  chỉ có top-10; chạy read-only pilot 100 queries/4.801 pairs, quality NOT_RUN.
  Xem [đánh giá và kết quả tích hợp](../docs/lexical-report-integration.md).
- [x] G02d — Capacity preflight: source chỉ có 100 queries, output_k=50 → trần
  5.000 directed hits; full handoff kiểm lại PASS, frame 4.801 pairs đối chiếu nguồn.
  Muốn 10k cần source query selection/baseline mới, không chỉ tăng config pilot.
- [x] G02e — Query expansion version mới, reuse catalog/index immutable, thêm
  1.200 queries: pool **63.655 unique pairs** / 1.300 queries, vượt quota 30k.
  Checkpoint/resume và independent source/bundle checker PASS, không gọi API.
  [Kết quả và lệnh chạy](../docs/expanded-pool-30k.md).
- [x] G02f — Chuẩn bị **10.000 unique candidate work items**: 8k train / 1k dev /
  1k held-out. Frame+grouping+sampling replay, source evidence/hash, loader và
  record-disjoint acceptance PASS. Giữ 2.028 reservation records ở development.
  Execution blocked, human/gold=0; [hướng dẫn](../docs/workset-10k.md).

- [ ] Reuse lexical/evidence đã kiểm; đo diversity, rank/unit/missing slices; không
  coi pilot 100 queries là full annotation pool. Embedding chỉ thêm nếu có lợi ích đo được.
- [x] Đo component count/size/largest share trên candidate graph; chọn split strategy
  bảo toàn record-disjoint. Nếu bỏ cross-boundary pairs, báo số bị loại/coverage ảnh hưởng.
- [ ] Lock sampling frame, strata, seed, inclusion probabilities/weights; phân biệt random
  trong corpus và random trong candidate pool. Không gọi candidates là hard negatives sẵn.
- [ ] Đặt targets D01 sơ bộ và kế hoạch nguồn/tài nguyên; khóa targets tại G07 sau pilot; kiểm yield theo lớp/split,
  ghi NOT_ESTIMATED khi chưa có nhãn. Giữ calibration reservations ở development.
- [ ] Freeze purpose/groups/split trước tuning; chặn record overlap, reverse duplicates,
  synthetic-parent leakage; chuẩn bị kiểm identity overlap sau review.
- **DoD:** targets sơ bộ có căn cứ từ pool (chưa coi yield nhãn đã đo), split/sampler tái lập và test leakage bằng
  fixtures; artifact thật ở storage local, Git chỉ config/code và aggregate reports an toàn.
- **Commit:** `feat(sampling): khóa lấy mẫu và chia dữ liệu cho mục tiêu 10k`.

### G03 — Extractor, tools MVP và validator ba mức

- [x] Implement `extract_attributes` MVP cho quantity/size/pack/model có context/unit, có span/ambiguity; memory cache có record/scope/evidence binding. Chưa support brand/material/color hoặc cache persistent.
- [x] Implement/verify `get_evidence`, `compare_quantity_unit`; không quy đổi pack toàn cục,
  không suy identity từ cùng unit/tổng lượng; giữ nguyên raw và evidence provenance.
- [x] Phân loại: reject kỹ thuật; flag nghiệp vụ; policy violation đủ chắc thì block/review.
- [x] Đo extraction và validator trên fixtures có ambiguity/negative controls, không chỉ
  happy paths. Model–rule disagreement là flag, không mặc định model sai.
- **DoD:** G01 fixtures PASS, focused/full/lint/format đạt; docs nêu những gì chưa support.
- **Commit:** `feat(evidence): thêm extractor và validator nhất quán theo policy`.

### G04 — Review UI mù/assisted, timing và backup (dependency cứng của G06)

- [x] Reuse blind packet/form; **không chỉ giấu nhãn bằng CSS**: blind payload/DOM/export
  không chứa machine proposals, reviewer khác hoặc gold judgments.
- [x] Assisted mode giữ proposal/exposure hashes; dữ liệu đã xem proposal không tái dùng
  như initial blind reference. Packet/version/storage riêng cho từng assignment/mode.
- [x] Ghi timing từng cặp và thao tác, active vs wall-clock, focus/visibility/idle;
  không dùng export timestamp làm thời gian đọc; bảo vệ draft/review replay.
- [x] Lưu draft định kỳ, có trạng thái thành công/lỗi và khôi phục; phân biệt localStorage
  với backup độc lập. Thiết kế periodic checkpoint export/file write phù hợp quyền browser,
  tránh hứa browser tự download được. Test mất trang, reload, clock và draft chưa lưu.
- [x] Browser QA bằng data giả: mù thật, explicit accept/edit, unknown reason, progress,
  backup/recovery, export và reviewer isolation. Không thao tác judgment thay người thật.
- **DoD:** mode không rò nhãn; timing/backup có evidence test; hai người dùng được form
  mà không xem quyết định nhau. UI evidence local không chứa dữ liệu thật trong Git.
- **Commit:** `feat(review): bổ sung duyệt mù timing và khôi phục bản nháp`.

### G05 — Sonnet theo schema mới và bounded retry

- [x] G05n — Chốt 7 identity profiles v1 và checklist tối ưu trước API theo ủy quyền
  ngày30/10, nhật ký K09. Train-only probes8000 cặp/8496 records; config design-only,
  chưa tích hợp hoặc auto-label. Xem [bảng bắt buộc](../docs/required-identity-attributes-v1.md)
  và [OPT-00–15](CHECKLIST_TOI_UU_PIPELINE.md). Frozen40 và old results không đổi.
- [x] G05m — Review thiết kế rulebase, nhật ký K08:
  [phản biện policy](../docs/rulebase-policy-review.md). Chưa bật rule hoặc đổi nhãn.
  Sửa missing unit→match có điều kiện; cái/hộp khác chưa tự non_match; identity
  coverage theo profile, kiểm admissibility trước R-N. Review40 có 8 cặp unit thiếu
  một phía, 3 cặp trong đó tên bằng NFC/trim/casefold; không suy prevalence pool.
  Rulebase phải là ablation riêng sau hai cấu hình đang chuẩn bị so.
- [x] G05l — Xuất bản xem 40 kết quả cũ, nhật ký K07:
  [hướng dẫn](../docs/comparison-40-review.md). SRS40/63 ready, seed20261030,
  giữ source/identity/evidence; 34 unknown/6 non_match, 2 Agent changes. Hai trang
  reviewer riêng; manifest và old-results khóa để tái dùng đúng 40 cặp. Chưa API.
  Theo yêu cầu mới: user xem trước → Sonnet/Opus mới → Haiku/Sonnet mới; đây là
  so hai pipeline, không còn phép tách riêng labeler. Tập này train/assisted đã thấy
  nhãn, chỉ lấy historical-ready, không phải blind dev/reference hay confirmation.
- [x] G05k — Diagnostics offline theo field/attempt, native finish/stop reason và
  retry disposition; không raw/input/context/message. 15 tests mới, focused 64 PASS;
  full 956 PASS / 1 Windows skip; Ruff check/format PASS (165 files). Source errors
  không retry; 23 cặp có retry vẫn hỏng = 21 schema + 2 source sau retry khác.
  [Protocol K06](../docs/labeling-diagnostics-and-paired-protocol.md). Legacy missing
  reason giữ NULL; code hash mới, setup cũ cần bản mới/upgrade có audit trước launch.
  Chưa gọi API, chưa thay model/key binding G05i.
- [x] G05h — Phân tích trước thử Haiku 5.5 → Sonnet 5.5 theo yêu cầu 30/10:
  [báo cáo](../docs/haiku-sonnet-pretest-analysis.md), nhật ký `2026-10-30/K04`.
  Xác nhận model allowlist và credential mapping còn gắn cứng Sonnet/Opus;
  chưa đổi runtime, chưa gọi API. Jev tạm lùi sau phép thử này.
- [ ] G05i — Chuẩn bị binding model/key theo role cho Haiku labeler + Sonnet Agent,
  fixture/diagnostics và setup mới; xác minh ID/quyền model tại gateway. Sau đó mới
  pilot nhỏ có cap, đo riêng thay model và compact contract, giữ checkpoint cũ.
- [x] G05j — Bảng lỗi theo stage/call/first-pass/retry từ run 100, nhật ký K05:
  [bảng lỗi](../docs/labeling-error-breakdown.md). Chưa tách format/ID chi tiết;
  truncation ghi nhận 0, semantic NOT_MEASURED. Smoke chỉ kiểm binding; benchmark
  cùng 30–50 cặp cho mọi cấu hình, ít nhất hai lượt mỗi cấu hình. Muốn so labeler
  riêng thì giữ Agent cố định; lượt lặp không tăng số cặp độc lập. Chưa chạy API mới.
- [x] G05e — Phân tích offline chi phí/latency hai run 50/100 và đánh giá Jev-first:
  [báo cáo](../docs/labeling-cost-latency-review.md). Calls/cặp tăng 1,48 → 2,15;
  38 retry / 414.259 tokens; cache read khoảng 9,4% input. Chi phí/cặp thử người dùng
  báo tăng 9,29 lần; chưa đối soát hóa đơn và thiếu usage run cũ nên chưa quy hết
  mức tăng cho từng nguyên nhân. Không gọi API mới, không sửa checkpoint/runtime.
- [ ] G05f — Contract compact: backend giữ span/hash, model dùng evidence/fact IDs;
  thêm chẩn đoán validation đã lọc dữ liệu. Đo payload trước/sau, first-pass validity
  và retry recovery; giữ nguyên source/policy validation. Phác thảo offline giảm
  39,7% Sonnet text bytes chưa phải kết quả token/tiền/chất lượng.
- [ ] G05g — Thử Jev như labeler đầu và router chọn lọc (chưa tích hợp, chưa gọi).
  So Jev-only / Sonnet compact / Jev + Agent trên reference dev mù; lưu probabilities
  riêng confidence, phân biệt unknown ngữ nghĩa với model uncertainty. Chốt quyền
  truy cập/ngân sách pilot, đo lỗi ngoài router và chất lượng từng lớp trước scale.
- [x] G05c — Sửa live compatibility sau khi mở key: HTTP102 interim trên cùng
  POST, total input có cache counters, reservation atomic theo worker, nâng cấp
  checkpoint không replay/làm mất 2 failed calls cũ. Live đầu tiên đủ hai model
  review-ready (23,16s). 941 full tests PASS, 1 Windows skip; fix `3e4daf7`.
  [Chẩn đoán và protocol timing](../docs/http102-and-live-timing.md).
- [x] G05d — Đã chạy **100 train pairs mới**: 18 phút 00,48s inference active
  (1 serial + 99/4 workers), 215 requests; 63 review-ready, 37 technical failures
  (21 schema / 16 source); provider/HTTP errors=0. Xuất 2 trang review63, human/gold=0.
  Kết luận **chưa PASS reliability để scale 10k**; không gộp failed thành unknown.

- [x] G05b — Setup end-to-end train batch 50: Sonnet evidence schema → Opus
  review/independent mode, 3 tools read-only, source/alias validator, retry chung
  tối đa 1; durable call/token reservations, OS lock, không replay uncertain calls.
  Hai trang review và import JSON append revisions đã kiểm bằng fixture/HTTP mock.
  Setup thật + PowerShell preflight PASS, **0 API calls**, chỉ cần mở key và chạy.
  [Lệnh chạy](../docs/run-labeling-50.md). HH Tech provider nền: `6967d39`.

- [x] **G05a offline:** diễn tập schema/extractor/validator bằng fixture tape,
  alias evidence, source preflight, retry JSON/truncation tối đa một lần và caps
  call/token/request/output/time; không provider/API. Xem
  [phạm vi và phần còn thiếu](../docs/evidence-labeler-rehearsal.md).
  Đây chưa là adapter Sonnet, dollar budget hay artifact publisher mới.

- [x] Nối schema/extractor/validator; lỗi kỹ thuật retry tối đa **1 lần** với diagnostic
  được khử nhạy cảm; retry nằm trong call/token/time/budget caps, trace riêng.
- [x] Không retry semantic unknown; source/scope/hash sai không sửa bằng model. Không
  tự replay cả batch có phí; lưu checkpoints và failure queue rõ ràng.
- [ ] Chạy live 50 **train assisted** từ setup đã chuẩn bị, rồi nghiệm thu trước scale.
  Reference development 300 giữ mù, không gửi proposal trước khi thu nhãn người.
  Dev live benchmark thuộc G07 sau reference. Scope/caps/stop rules đã có;
  live vẫn NOT_RUN vì key khóa, không ép đủ counts bằng rerun.
- [ ] Đo valid-first-pass, retry recovery, unrecovered failures, usage missing/cache,
  latency và chi phí theo key. Giá/bill unknown giữ null, không ghi giả 0.
- **DoD:** retry/output có fixture tests và live evidence; ngưỡng lỗi tạm từ dev có
  decision record trước batch kế tiếp. Chưa gọi reliability đạt vì API trả HTTP 200.
- **Commit:** `feat(labeling): ổn định Sonnet theo schema evidence và retry giới hạn`.

### G06 — Reference mù và calibration 300–500 cặp

- [ ] Pilot dev 40 cặp + confirmation 40 cặp riêng: chọn/khóa manifest trước test,
  giữ confirmation ngoài prompt/contract/router tuning, ưu tiên record/component
  disjoint. Hai người initial mù rồi adjudicate. Các mẫu chưa chọn, chưa có packet
  hoặc nhãn người. Năm Agent changes ở run 100 cũ kiểm riêng nếu không thuộc dev40;
  không suy hiệu quả toàn bộ từ mẫu chọn theo thay nhãn.
- [x] G06a — Join timing sidecar với assignments đã kiểm của development store;
  tổng hợp coverage/active/wall, giữ agreement initial độc lập, chặn nhầm mode,
  cộng trùng snapshot và store drift. CLI `calibration-report --timing ...`;
  [hướng dẫn](../docs/calibration-timing-guide.md). Demo chỉ SOFTWARE_FIXTURE_ONLY.
- [x] G06b — Planner draft reference 300–500 cặp, chỉ development, loại toàn bộ
  prior-reserved/exposure groups, seeded SRS n/N và bundle loader full replay.
  Local chọn 300/735 eligible pairs (15 groups, 8 strata), chưa nhãn người/approval.
  [Hướng dẫn và giới hạn](../docs/blind-reference-planning.md).
- [ ] G06c — Protocol/packet builder/loader mới cho sample 300–500, bind reference
  draft và approval/exposure thật; v1 hiện max 50, không tái dùng approval cũ.
- [ ] G04 PASS trước thu human reference; sample thuộc development, có diversity/class
  coverage và sampling design. Không mặc định 300–500 đủ mọi metric/slice.
- [ ] Sơn/Long initial judgments mù, ghi timing/exposure, đối chiếu và adjudicate; giữ
  unresolved nếu cần. Đo unknown yield, công đọc/sửa và lỗi policy trước scale.
- [ ] Chỉnh guideline chỉ trên development, áp D03 và re-review cặp bị ảnh hưởng;
  freeze reference version để so cấu hình. Có ledger nếu reuse mẫu 50/300 ở G05.
- **DoD:** reference adjudicated có provenance; báo counts/lớp/slices, timing và độ
  bất định; không gọi assisted acceptance là independent reference.
- **Commit:** `feat(calibration): thêm quy trình reference mù và báo cáo công duyệt`.

### G07 — Benchmark Agent, router và khóa production config

- [ ] So cùng reference: Sonnet-only; Sonnet+Opus thấy proposal không tools;
  Sonnet+Opus có tools; Opus judgment không thấy proposal. Controller suy keep/revise.
- [ ] Ablation repetition A/B1, A/B2, B/A trên dev; ánh xạ evidence hai phía đúng.
  Không mặc định chạy ba lượt cho mọi cặp production.
- [ ] Đánh giá feature router và khả năng tool giải quyết; sample ngẫu nhiên có trọng số
  từ nhóm không chuyển Agent. Không tune routing bằng held-out.
- [ ] Chốt số D02, D01 còn lại; giới hạn tools/calls/retries/cost và stop criteria bằng
  dữ liệu calibration. Sonnet/Opus agreement không là routing ground truth.
- [ ] Khóa guideline/prompt/extractor/tools/router/model request/response versions,
  snapshot, sampling/split và reference bằng manifests/hashes. Không cần Git tag.
- **DoD:** bảng đối chứng đủ denominator/CI/chi phí; xác định Agent đáng giữ ở slice nào;
  acceptance thresholds và approvers có record thật trước chạy batch lớn.
- **Commit:** `feat(evaluation): đánh giá Agent và khóa router trên development`.

### G08 — Review store, adjudication và QA/release runtime

- [x] G08a — Machine-assisted review mới: hai packet riêng, explicit đồng ý/sửa,
  backup/timing/export, kiểm exposure/source/result/reviewer và append human
  revisions idempotent; báo paired disagreements. Không dùng như initial blind
  reference, không tự consensus thành gold. Node UI harness/export/import PASS.
- [ ] Import/replay assisted và blind đúng contracts; initial/revisions/adjudication
  append-only; chống exposure/source/assignment mismatch và double counting.
- [ ] Implement audit sampler/weights, escalation/HOLD/PASS và change-impact queue theo
  D02–D03; không auto approve gold từ consensus máy hoặc thiếu human decisions.
- [ ] Publisher + independent loader + manifest + dataset card + matcher export contract;
  validate source/split/hash/policy và identity overlap phát hiện sau review.
- **DoD:** fixture E2E từ pair đến release/reload; test bị chặn khi QA/leakage/approval
  chưa đủ; không giả quyền publish bằng config strings.
- **Commit:** `feat(dataset): hoàn thiện adjudication QA và phát hành có kiểm chứng`.

### G09 — Sản xuất theo batch và phát hành 10k

- [ ] G01–G08 PASS đúng phạm vi; roles/capacity/budget/payload permission thật đủ;
  held-out được khóa và tránh exposure qua tools/precedent/cache.
- [ ] Chạy fresh batches có checkpoint; theo dõi composition/yield/errors/chi phí và
  thời gian người; dừng theo rule đã khóa, không tự tăng ngân sách/mở rộng model calls.
- [ ] Thực hiện protocol theo partition, audit và xử lý bất đồng; sample nhóm không
  chuyển Agent để đo bỏ lọt. Không sửa rules từ kết quả test cuối.
- [ ] Release >=10k unique natural resolved reviewed pairs và mọi class/slice floor đạt;
  unknown/silver/unresolved/errors tách riêng; final held-out evaluation đúng một protocol.
- [ ] Dataset card công bố evidence available vs matcher input, limitations, audit CI,
  residual leakage, model route và công duyệt; loader tái lập đúng version.
- **DoD:** release APPROVE có người chịu trách nhiệm, QA/loader PASS và metrics độc lập;
  đủ 10k về số nhưng fail quality/composition → HOLD, không đánh dấu hoàn thành.
- **Commit:** `docs(dataset): ghi nhận nghiệm thu release 10k và giới hạn đánh giá`;
  chỉ đưa báo cáo an toàn/config vào Git, không dataset thật hoặc artifacts.

### G10 — Mở rộng 30k (tùy chọn, chưa giao chạy)

- [ ] Review cost/quality/capacity của 10k, xác định dữ liệu thiếu; có yêu cầu/budget mới
  trước chạy. Không chỉ thêm negatives dễ để đạt 30k.
- **DoD:** đủ protocol như G09; không ảnh hưởng held-out đã khóa. Commit scope tương ứng
  chỉ khi có thay đổi code/config/báo cáo đã nghiệm thu.

## 7. Metrics bắt buộc trước nghiệm thu

- Confusion ba nhãn; precision/recall/F1 theo lớp, coverage/unknown; CI và denominators.
- Human agreement/kappa trên initial blind judgments; undefined → NOT_ESTIMABLE;
  accuracy so reference adjudicated báo riêng, không gọi kappa là độ đúng.
- Agent sai→đúng, đúng→sai, abstain/resolved transitions; source subset comparable rõ.
- First-pass validity, retry recovery, technical failure riêng semantic unknown.
- Extraction field/span correctness và validator false alarm/missed conflict.
- Router selection rate, lỗi có trọng số ngoài router và remaining error sau routing;
  dependency theo record/component được phản ánh khi ước tính uncertainty.
- Model calls/tokens/cache/usage missing/latency/chi phí theo key và role; human active
  time/adjudication/audit; chi phí và giờ người **trên mỗi cặp nghiệm thu**.
- Counts/yield theo nhãn, hard slice, nhóm hàng và split; không suy prevalence từ
  stratified sample unweighted. Không claim corpus retrieval recall chỉ từ top-k.

## 8. Ledger hoàn thành và commit

**Quy tắc nhật ký từ 30/10/2026:** mỗi task lớn/lần thử/đổi phương án phải được ghi
trong `nhatky/YYYY-MM-DD.md`, có ID `YYYY-MM-DD/K01`, `K02`… tăng trong ngày.
Mỗi mục ghi mục tiêu, ngày chạy và ngày kiểm lại (nếu khác), phiên bản/đầu vào,
cách đo, expected → observed, số liệu và nguồn, lỗi/giới hạn, phương án/rẽ nhánh
cùng trạng thái PROPOSED/AGREED/IMPLEMENTED/REJECTED/DEFERRED, việc tiếp theo và
commit liên quan. Số đo thật, người dùng báo và ước tính phải tách rõ. Ghi bù phải
nói rõ, correction bổ sung mục mới thay vì xóa lịch sử. Nhật ký vẫn local theo
quy ước Git ở đầu file; không force-add dữ liệu hay credentials. Mẫu và các nhật ký
ngày nằm trong folder `nhatky`, không đòi hỏi thay đổi ignore để áp dụng quy tắc.

| Task | Trạng thái | Evidence / giới hạn | Commit |
|---|---|---|---|
| G00 | PASS | Checklist/gates, local links và ignore isolation PASS | `63faa17` |
| G01 | PASS (offline foundation) | Contracts mới + guideline v0 + protocol D01–D03 draft + 12 fabricated cases; 28 focused / 778 full passed, 1 Windows skip; Ruff 113 files PASS; chưa runtime integration/approval nghiệp vụ | `efa13c8` |
| G03 | PASS (offline MVP) | 31 tools tests + 28 contracts tests = 59 focused; full 809 passed, 1 Windows skip; Ruff 116 files PASS. Tools library chưa nối Agent runtime; chưa quality trên business data | `7a8a178` |
| G02 | IN_PROGRESS (pool >=30k / workset 10k PASS kỹ thuật) | G02e `9907097`: 63.655 candidates; G02f 10k items source/sampling/partition replay PASS. 916 full passed, 1 Windows skip; Ruff PASS. Class/hard targets và final approval vẫn mở | Commit G02f trong Git history |
| G04 | PASS (offline UI MVP) | Blind/assisted timing/checkpoint/opt-in backup; strict blind evidence + legacy HTML compatibility. 53 focused / 830 full passed, 1 Windows skip; Ruff 125 files PASS. Browser QA fabricated, sealed 24-pair run verified và fresh views tạo không API | `0a64570` |
| G05 | LIVE_TIMING_DONE / QUALITY_HOLD | G05c `3e4daf7`; G05d 100 attempts / 63 ready / 37 technical failures, 18m00,48s (mixed 1+4 workers), 215 requests, không lỗi provider/HTTP. 941 tests PASS/1 skip. Cần giảm lỗi schema/source trước scale, USD meter ngoài | Commit báo cáo timing trong Git history |
| G06 | IN_PROGRESS (G06a/G06b offline) | G06a timing `355e717`; G06b `846be2f`, draft 300 pairs replay PASS, 22 focused / 908 full passed, 1 Windows skip, Ruff PASS. Chưa protocol/packet v2, human reference/adjudication | `846be2f` |
| G07 | TODO | Chờ blind human reference và benchmark; không claim quality từ máy đồng thuận | — |
| G08 | IN_PROGRESS (G08a assisted review PASS) | Export/import hai người có revisions và disagreements; chưa adjudication/audit/release gold | Cùng commit setup G05b |
| G09–G10 | TODO | Chờ human/reference, benchmark và gates tương ứng; không claim gold | — |

Sau mỗi task lớn cập nhật: expected → observed → commands/results → known limits →
commit hash. Các quyết định nghiệp vụ chưa có vẫn WAITING_DECISION, không tick giả.
Ghi hash của G00 ở lần cập nhật sau để tránh vòng lặp commit tự chứa hash của chính nó.

## 9. Việc kế tiếp

**Ưu tiên mới ngày 30/10: phân tích rồi thử Haiku labeler → Sonnet Agent trước Jev**,
theo G05h–G05i; diagnostics G05k đã triển khai offline, chưa chạy API mới hay đổi
model runtime. Cần setup mới vì implementation hash đã đổi; không chạy launcher
cũ như thể vẫn tương thích. Xem
[phân tích trước test](../docs/haiku-sonnet-pretest-analysis.md).
**Thứ tự mới nhất sau G05l:** chờ user xem 40 nhãn cũ đã khóa, sau đó chạy Sonnet/Opus
mới rồi Haiku/Sonnet mới trên đúng tập đó. K10–K13 đã tích hợp compact/profile,
role keys, timing/cache và chuẩn bị sáu setup mới có execution ID độc lập; cả6
preflight offline PASS. Full1022 PASS/1 Windows skip, Ruff181 PASS. Xem
[hướng dẫn chạy mới](../docs/optimized-pipeline-v2.md) và checklist tối ưu.
Chưa chạy API hai pipeline này; quyền model/key, tariff và paid smoke vẫn chờ.
Không tự replay run cũ hoặc lấy test phần mềm thay quality/reference.
**Cập nhật K14–K16:** user đã ủy quyền review Codex thay để tiếp thí nghiệm; AI
review40 giữ riêng, không nhập human/gold. Sonnet–Opus smoke/R1 đã chạy:40/40 ready,
85 calls,333.812input/9.102output,153,531s processing;6 nhãn thay đổi so cũ.
Xem [báo cáo mới](../docs/sonnet-opus-optimized40-results.md). Chờ user đổi key
Haiku–Sonnet để chạy phép so tiếp; tariff/meter và reference người vẫn chờ.
**Cập nhật K18:** Haiku–Sonnet cũng đã chạy39/40 ready,1 source_invalid,
97calls,404.238input/10.028output,210,766s processing. Hai R1 dùng cùng policy,
chưa R2; [đánh giá cuối](../docs/optimized-two-pipelines40-results.md) chốt giữ
Sonnet–Opus baseline phát triển, sửa explanation/fact_id và scope trước scale.
Đồng thuận Codex là AI assisted, không phải human/gold accuracy. Meter còn chờ.
**K19:** user chọn bỏ explanation tự do của cả LLM/Agent. Đã triển khai protocol/
config/result/review v3 và setup mới offline, không API thêm; evidence, thuộc tính,
mã lý do, human/gold gate giữ nguyên. Xem [hướng dẫn mới](../docs/no-explanation-protocol.md).
**K24:** đã triển khai [reviewer tối giản v4](../docs/minimal-review-v4.md): proof
role/discriminator, patch Agent, common fallback, scope và shadow router;1062tests
PASS/1 Windows skip, không API mới. Setup mới sẵn offline; selective routing/scope
nghiệm thu, human reference và benchmark/model thật vẫn là gate trước scale/gold.
Kiểm kết thúc K24 trên pin cuối:1065tests PASS/1 Windows skip; role/scope gates
vẫn chỉ phần mềm và shadow, không tự nghiệm thu human quality hoặc release gold.
**K25:** user chọn mặc định Sonnet5.5 cho LLM và Agent, giữ quyền minimal v4;
3 setup riêng mới sẵn offline, default runner SonnetSonnet. Full1068 PASS/1skip;
chưa API, human reference và giá/chất lượng model mới. Không suy hai role là
hai nguồn kiểm chứng độc lập hoặc tự gold vì cùng đồng ý.
Giảm chi phí và lỗi trước scale, theo G05e–G05g và
[phân tích chi phí/Jev](../docs/labeling-cost-latency-review.md). Đã test live 100 cặp
và có 63 cặp đủ để Sơn/Long xem, run `labeling-timing-100-v1`; 37 technical failures
cần xử lý. HTTP102/cache accounting đã sửa, nhưng cache hit và chi phí vẫn cần đo.
Batch50 cũ giữ checkpoint (2 failed/48 pending), không replay. Song song thu reference
mù G06/G07, rồi adjudication/QA/release G08. Không coi 100 attempts hoặc 63 machine
results là gold. API đã được người dùng mở lại; lần phân tích này không gọi model.
Phần soạn draft/fixtures không cần chờ chốt con số D01/D02, nhưng phải ghi rõ TBD.
G02 đo pool giúp đóng composition; G04 là dependency kỹ thuật của reference mù G06.
Checkpoint implementation 29/10: G01/G03, G02a/G02b và G04 có code/tests/doc.
Xem [contracts G01](../docs/evidence-annotation-contracts.md) và [tools G03](../docs/deterministic-attribute-tools.md).

Tham chiếu: [guideline hiện có](../docs/material-goods-annotation-guideline.md),
[workflow](../docs/llm-agent-human-review-workflow.md),
[HH Tech setup](../docs/hhtech-setup.md), [experiment contract](../docs/gold-v1-experiment-contract.md).

G04 how-to: [review session guide](../docs/review-session-guide.md). File System Access
API cần browser hỗ trợ và người dùng chọn file; mocked write tests không chứng minh
permission/filepicker trên mọi máy. Chỉ có timing mới từ khi mở form có session.
