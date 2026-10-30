# Checklist hoàn thiện dataset — đo trước, mở rộng sau

Ngày chốt: **30/10/2026, Asia/Saigon — K26**. Version `gold-completion.plan.v1`.
Trạng thái: **IN_PROGRESS; diagnostic40 live xong, scale10k HOLD, chưa nghiệm thu chất lượng**. Đây là workboard ưu tiên
mới sau đánh giá K26; các checklist cũ giữ lịch sử, không tự kế thừa checkbox PASS.

## Mục tiêu và ranh giới

- Release tối thiểu **10.000 cặp unique, tự nhiên, resolved match/non_match**,
  có quyết định người và đạt QA theo partition. Không tính đảo A/B, unknown,
  unresolved, excluded, lỗi kỹ thuật, synthetic hoặc silver chưa duyệt vào quota.
- Đạt cả composition: số match/non_match, hard cases, nhóm hàng và split đã khóa;
  không hoàn thành quota bằng phần lớn negative dễ hoặc ép unknown thành resolved.
- Tối ưu đồng thời **VND/cặp resolved nghiệm thu** và **phút người/cặp nghiệm thu**.
  Chỉ gộp thành tiền nếu đã chốt đơn giá phút công; không cộng VND với phút trực tiếp.
- Mặc định Sonnet 5.5 cho LLM và reviewer, key tách theo role. Evidence MVP vẫn tên
  gốc + unit observed/status; không tự thêm web/catalog/context vào policy.
- Dừng mở rộng kiến trúc. Không thêm model/tool/profile hoặc siết gate chỉ vì một
  giả thuyết mới; phải có lỗi quan sát, tiêu chí đo, budget và điều kiện dừng.
- Raw/identity/scope/evidence bất biến; version/hash và exposure phải truy lại được.
  Không đưa raw rows, credentials, datasets, ledger hoặc model outputs thật vào Git.

## Điểm xuất phát — phần mềm có sẵn, chất lượng chưa được chứng minh

- [x] Controller, extraction/source checks, profile/role/discriminator gates,
  reviewer patch, scope/router shadow và forms blind/assisted đã có code.
- [x] Preset Sonnet–Sonnet minimal v4 và ba setup smoke/R1/R2 đã preflight offline.
  Code tại `377b4d0`; full 1.068 tests PASS/1 Windows skip là SOFTWARE QA, không accuracy.
- [x] Có thống kê train 8.000 cặp/8.496 record identities: resolver nhận cùng
  profile 211 cặp; scope rule gắn 147 would-exclude,7.097 scope-review. Đây là output
  của rules/resolver, không phải phân bố nhóm hàng hoặc scope ground truth.
- [x] Bộ 40 và review Codex đã được dùng phát triển; giữ để chẩn đoán/hồi quy,
  không làm reference người mù hoặc confirmation độc lập.
- [x] K29/K30 theo user ưu tiên test40 thật trước audit300: Sonnet–Sonnet baseline
  và một wording ablation đã chạy; lượt cuối40/40 technical success,7 non_match/
  33 unknown,0 resolved qua gate. [Báo cáo](../docs/accelerated-sonnet40-results.md).
- [ ] Chưa có human reference mới, acceptance thresholds/composition khóa đầy đủ,
  nghiệm thu scope/router/semantic gates hoặc release 10k gold.

**Steering K29/K30:** user yêu cầu bỏ chờ audit300 để thử nhanh40 cũ, sau đó10k
nếu ổn. Đã làm diagnostic có cap, không coi thay đổi ưu tiên là bỏ protocol gold.
Không mở10k vì tất cả7 non_match cuối vẫn role-unverified; Agent hạ2 proposal so
với tham chiếu AI (chưa nhãn người). Tổng165 calls mới gồm smoke và2lượt40;
actual VND chưa có. Không có human judgments/gold hoặc API trên10k mới.

Giá user báo ~700/~400 VND cho 40 cặp thuộc hai R1 cũ có giải thích, không phải giá
Sonnet–Sonnet v4 và không phải chi phí 10k gold. API cost lịch sử vẫn giữ nguồn số đo.

## HT-00 — Khóa phạm vi, gate và người chịu trách nhiệm

- [ ] Sơn/Long xác nhận identity level sellable SKU, scope hàng hóa, generic path,
  pack hierarchy, cách giữ unknown/unresolved và ai xử lý bất đồng nghiệp vụ.
- [x] Lập bảng tham số có value/owner/version/status. Giá trị chưa biết ghi TO_SET;
  phải có trước bước phụ thuộc, không tự điền bằng phỏng đoán để tick PASS.
- [ ] Khóa code/config/policy/model/prompt/sampling versions cho từng phép so;
  ghi các thay đổi được phép, không đổi nhiều yếu tố rồi quy kết riêng Agent/model.
- [x] Ghi pause/rollback/escalation criteria và quyền quyết định QA/release;
  registry giữ adjudicator/QA/release authority chưa phân công là null.
- **DoD:** quyết định có provenance; HT-01–04 có thể bắt đầu, chưa cho sản xuất.

**K27 (30/10):** [registry versioned](../configs/annotation/completion_gates.v1.json)
đã ghi quyết định user chấp nhận và TO_SET có owner/deadline. Chưa chốt applicability
pack/generic, quality floors, coverage reference, budget hay nhân sự QA/release.
Source/config/policy/code pins đã khóa riêng cho audit, chưa khóa các trial model.

| Tham số cần chốt | Thời điểm chậm nhất |
|---|---|
| Calibration ban đầu: dự kiến 300 cặp, điều chỉnh theo feasibility và coverage | HT-01, trước xuất packet |
| Min reference match/non_match, hard slices, groups; cỡ dev và confirmation | HT-01 sau audit khả năng lấy mẫu |
| Precision/error floors theo class, unsupported-resolved tolerance, confidence level, acceptable degradation margin | Trước HT-06 |
| Budget calls/tokens/VND/retries, human capacity và trần lượt lặp | Trước mỗi phép thử trả phí |
| Min release composition 10k, audit frame/rates, mở rộng audit và lỗi tối đa | Trước HT-09 |
| Policy-change review/migration và trách nhiệm adjudication/release | HT-02, khóa trước HT-09 |

Không chọn cấu hình rẻ hơn chỉ vì CI chênh lệch chứa 0: thiếu bằng chứng khác biệt
không chứng minh không suy giảm quá mức chấp nhận được. Không đặt precision gần 1
mà mẫu không đủ chứng minh rồi coi 0 observed errors là đạt tuyệt đối.

## HT-01 — Audit dữ liệu và tạo các frame mới

- [x] Read-only census + plan audit train 300 cặp có seed/N_h/n_h/xác suất,
  parent groups và exposure tags; replay nguồn pinned PASS. Đây là chuẩn bị audit,
  chưa phải human audit hoặc reference mới. Xem [bàn giao K27](../docs/completion-audit-handoff.md).
- [ ] Dùng train frame được phép; scope/type audit người trên mẫu có xác suất,
  lưu strata/probability/seed. Báo cả pair-level và unique-record-level.
- [ ] Kiểm scope rules: sampled would-exclude và would-keep, đo false exclusion;
  không lấy 147 rule outputs hoặc 12/40 làm tỷ lệ loại đúng/toàn pool.
- [ ] Kiểm các nhóm fallback và chất lượng evidence: thiếu thật, không trích được,
  role mơ hồ, policy thiếu, ngoài phạm vi. Phân biệt các nguyên nhân làm giảm yield.
- [ ] Tạo frame calibration, dev evaluation mới và reserve confirmation riêng;
  tránh record/component overlap khi khả thi và ghi đúng mức disjoint đã kiểm.
- [ ] Có strata tìm positive/hard candidates; score/tên gần chỉ để sampling,
  không coi candidate là match. Nếu thiếu positive thật sau review thì mở rộng
  retrieval/evidence có kiểm soát, không nới policy hoặc đổi nhãn cho đủ lớp.
- [ ] Tập 40 cũ có exposure tag; không trộn vào mẫu mới rồi gọi sạch. Không xem
  held-out labels hoặc đổi held-out thành dev để chọn rules/prompt/router.
- **Đầu ra/DoD:** frame manifest pinned, sampling report, coverage khả thi;
  chưa có đủ class coverage thì chưa bắt đầu so chất lượng model.

**K27:** 8.000 cặp / 8.496 records / 545 parent groups; largest group 98 cặp.
Audit lấy 50 would-exclude, 75 in-scope, 175 scope-review, gồm 35 strata / 184 groups.
Giữ nguyên purpose train; sample là metadata draft, chưa có form/packet mới để duyệt.
Đã phát hiện 147 would-exclude đều nằm trong registered exposure groups; bỏ cả
những groups này còn 6.133 cặp nhưng 0 would-exclude. Thiết kế reference fresh cần
xử lý capacity, không dùng audit có exposure rồi gọi independent blind reference.
**K28:** sửa riêng code pins để ổn định CRLF/LF; primary bundle là `k27-v2`,
giữ selection/probabilities/report. Raw/config/policy pins vẫn byte-exact, bản đầu
giữ lịch sử; không dùng sửa metadata để tạo human reference hoặc QA approval.

**K30 chuẩn bị scale:** đã có workset version mới10.000 train+1.000dev+1.000held-out,
khác workset10k cũ chỉ8k train. Parent purpose/group và dev/held-out selections/
evidence bytes giữ nguyên; train resample theo quota mới, overlap7.761 cặp với8k cũ.
[Config mới](../configs/annotation/workset_train10k_candidate.v1.json); integrity
builder/verifier PASS, chưa chạy model hoặc tính vào quota gold.

## HT-02 — Guideline tối thiểu và chuẩn bị reviewer

- [ ] Tái dùng guideline/forms/contracts đã có; chốt label definitions và các
  rule phổ quát: thiếu không là khác, source-valid khác role-verified, unknown hợp lệ.
- [ ] Discriminator cần đúng role/namespace/dimension và comparator được hỗ trợ;
  không lấy khác chuỗi, trùng tên chuẩn hóa hoặc cùng unit làm proof tự động.
- [ ] Tách scope eligibility khỏi matching labels; trường hợp mơ hồ có hàng đợi
  policy. Hàng rời/pack không áp dụng phải có căn cứ, không default pack = 1.
- [ ] Thử training/calibration nhỏ cho hai người, không lộ nhãn máy/nhãn người kia;
  ghi exposure thật và thống nhất cách dùng guideline trước review diện rộng.
- [x] Chốt policy-change protocol: editorial hay semantic, affected slice,
  giữ/review lại các nhãn cũ, không âm thầm coi đã có cùng policy mới.
- **DoD:** guideline v0, mẫu và protocol đủ dùng; không cần viết policy mọi nhóm.

**K27:** tái dùng guideline evidence v0 và protocol migration đã có; registry/handoff
ghi rõ compatibility review cho editorial, version/re-review cho semantic, không biết
impact thì gắn cờ toàn batch/partition. Training hai người và packet mới còn chờ thực hiện.

## HT-03 — Human calibration mù và adjudication

- [ ] Hai người initial-label độc lập; blind packet không chứa proposal/flags/score
  gợi nhãn, không chỉ ẩn bằng giao diện. Giữ task/reviewer IDs và drafts riêng.
- [ ] Lưu label/reason, active time, revisions và exposure; thời gian UI là proxy,
  ghi thêm công tra cứu/adjudication/audit nếu ngoài UI, không coi click là đã đọc.
- [ ] Adjudicate bất đồng; unresolved giữ riêng, không ép đồng thuận. Ca vượt
  năng lực hai người chuyển người nghiệp vụ/policy review, không giả reviewer mới.
- [ ] Bất đồng sinh ticket phân tích, **không mặc định một bất đồng=một rule**.
  Tách reviewer error, evidence thiếu, role ambiguity và policy chưa rõ.
- [ ] Báo agreement/confusion/kappa khi ước lượng được, số lượng theo group/class,
  missing/unresolved và độ bất định; nhóm quá ít không kết luận chắc.
- **DoD:** reference có judgments/adjudication/policy version; không phải review AI.
  Dữ liệu đã dùng sửa guideline/prompt thành calibration/dev, không gọi held-out.

## HT-04 — Khóa policy nhỏ, có dữ liệu hỗ trợ

- [ ] Policy chung + policy nhóm ưu tiên từ HT-01/03; không suy non_match/unknown
  hoàn toàn độc lập loại hàng, cũng không cố viết mọi nhóm trước khi đo.
- [ ] Rule mới có rationale nghiệp vụ, applicability, positive/negative/near-miss
  fixtures và version. Không tạo rule theo mã nội bộ hoặc một tên riêng lẻ.
- [ ] Controller nạp policy liên quan cho cả labeler; không cần trả full thư viện/
  schema. Một hàm requirements dùng chung với validator, đúng snapshot/conditional.
- [ ] Kiểm gates quá bảo thủ: label đúng nhưng controller chưa verify phải ghi
  hold/unverified riêng, không tự chấm là LLM sai hoặc ghi technical success thành gold.
- **DoD:** policy release để so A/B, danh sách unsupported rõ; từ đây thay policy
  phải có trial/version mới, không âm thầm sửa trong cùng phép so.

## HT-05 — Harness đánh giá tối thiểu, không viết lại production

- [x] K29/K30 diagnostic dùng runtime hiện có; smoke2 + baseline40 + wording40,
  giữ caps/keys/role/patch/source checks. Bổ sung đúng2câu prompt phân biệt
  unsupported/unverified với evidence sai; không nới discriminator gates. Full1081
  PASS/1skip và Ruff PASS. Đây chưa phải harness labeler-only/policy A/B đã nghiệm thu.
- [ ] Tái dùng request/binding/logging hiện có; chỉ bổ sung đường labeler-only và
  các mode đánh giá thực sự cần. Không giả Agent đã review bằng cách copy nhãn LLM.
- [ ] Lưu riêng raw label, technical status, gate outcome/hold cause, suggestion,
  human final và release eligibility. Không ép source error thành unknown.
- [ ] Stage metrics dùng mẫu số đầu-cuối cố định, entered/not-entered riêng;
  output ngắn, không explanation/confidence tự khai hoặc checklist model tự tick.
- [ ] Scope/rule deterministic chạy shadow trước; technical duplicate chỉ khử
  đếm trùng, không biến “tên giống” thành auto-match. Rule-only labels chưa đạt QA tắt.
- [ ] Tái dùng fabricated tests cho phần code đổi, privacy/source/hash/limits và
  review import. Chỉ sửa blocker đã tái hiện, không refactor theo giả thuyết mới.
- **DoD:** offline parity/pins/report PASS; mới có thể chạy smoke trong budget giao.

## HT-06 — Đo giá trị policy trước Agent/tools

- [ ] A: Sonnet labeler-only với policy chung. B: cùng Sonnet, cùng ordered pairs,
  cùng settings/retry/evidence nhưng thêm policy nhóm đã khóa khi áp dụng.
- [ ] Trên dev evaluation mới có human reference; schema/source/gate metrics tách
  khỏi chất lượng nhãn. Dữ liệu mới dùng tuning thì vẫn là dev, không confirmation.
- [ ] Smoke chỉ kiểm binding/usage/contract; meter/calls/tokens/latency và exposure
  smoke ghi riêng. Không tự nối lần chạy hoặc đổi model vì gặp lỗi quyền.
- [ ] Chạy repetition theo trần đã giao để thấy biến động; báo paired outcomes,
  denominators và uncertainty, không coi chênh 1–2 cặp là hiệu quả bền vững.
- [ ] Quyết định chọn A/B theo quality constraints, yield, cost và công người;
  không tăng resolved bằng các quyết định thiếu evidence hoặc hạ class coverage.
- **DoD:** có bảng A/B và quyết định KEEP/REVISE/STOP có số đo; thiếu reference/
  positive coverage thì HOLD kết luận chất lượng, không tiếp viết Agent cho đủ kiến trúc.

## HT-07 — Agent challenge có điều kiện, chỉ khi còn bài toán cần giải

- [ ] Phân tích lỗi còn lại: controller đã có proof thì gắn cờ cho người;
  lỗi kỹ thuật xử lý riêng; thiếu evidence thật giữ unknown; thiếu policy vào
  policy queue. Agent chỉ thử ở mơ hồ cách đọc có khả năng tạo giá trị.
- [ ] Trong harness, thử advisory challenge không tự áp patch; dùng issue/suggested
  label và fact/evidence refs đủ để kiểm. Không vội tạo thêm production protocol.
- [ ] Keep/agree ngắn; challenge không thêm fact/policy, không lời giải dài. Hai
  model đồng ý không là gold; suggested label có thể gây anchoring cho người.
- [ ] Router would-route/signal/version ghi trước Agent output. Trong mẫu shadow
  gọi reviewer theo thiết kế đo, có reference ở cả would-route và would-not-route;
  không tự bật selective production dựa trên agreement với LLM/Codex.
- [ ] Đo challenge precision/recall, router missed errors, báo động giả, sửa có
  hại và phút người; có sampling weights/cluster caveats nếu frame yêu cầu.
- [ ] So reviewer với thông tin controller cấp sẵn trước. Tool calling chỉ là
  OPTIONAL sau khi chứng minh thiếu thông tin/khả năng mà preload không giải quyết.
- **DoD:** Agent KEEP/DEFER/REMOVE khỏi đường sản xuất theo gate đã khóa. Nếu không
  đủ giá trị thì dừng mở rộng Agent; vẫn giữ thí nghiệm/negative result đúng phạm vi.

## HT-08 — Confirmation sau khi khóa cấu hình

- [ ] Khóa policy/prompt/router/tools/code/model/settings trước khi mở kết quả
  confirmation; hai người tham chiếu theo protocol, không model-assisted giả blind.
- [ ] Báo cáo cùng các chỉ số HT-06/07 trên frame đã reserve, chất lượng theo class/
  hard/group/scope; không chỉ aggregate nhiều easy negatives.
- [ ] Không dùng nhãn held-out chọn cấu hình/threshold. Nếu sửa sau confirmation,
  ghi failure và version mới, không tái gọi chính tập đó là xác nhận độc lập.
- **DoD:** quality/yield/cost/uncertainty đạt gate hoặc HOLD; không hiểu nonsignificant
  là non-inferior, không claim precision/recall lớp không có reference positives.

## HT-09 — Pilot sản xuất và audit trước scale

- [ ] Chạy một block đủ nhỏ theo budget và năng lực người đã khóa. Train một người
  duyệt toàn bộ, người kia duyệt ca rủi ro + mẫu ngẫu nhiên; xử lý bất đồng.
- [ ] Dev/reference/test theo protocol hai người mù, adjudication; các level
  kiểm chứng báo tách, không tự gọi train assisted là independent reference.
- [ ] QA frame, rates/probabilities, error tolerance/class, confidence level và
  escalation/rollback đã có value. Audit scope false exclusions và phần không route.
- [ ] Audit semantic độc lập khi khả thi, tính công người thực gồm audit/rework;
  không dùng chỉ hai model đồng ý để chấp nhận block.
- **DoD:** block đạt QA + báo cáo chi phí/cặp được nghiệm thu. Fail thì mở rộng
  audit/xử lý affected slice theo quy tắc, không chạy tiếp chỉ để đạt count.

## HT-10 — Release 10k và chỉ mở rộng 30k khi đủ điều kiện

- [ ] Đủ 10k unique resolved, class/hard/group/split floors và tất cả block QA PASS.
  Không cộng trùng calibration/dev/train/test hoặc tăng quota bằng đảo A/B.
- [ ] Kiểm record/component leakage và identity overlap phát hiện sau review;
  công bố đúng mức disjoint thực sự đạt, không suy candidate graph là identity thật.
- [ ] Policy versions/lineage, sampling probabilities, exposure/revisions,
  adjudication, unknown/unresolved/excluded/error artifacts truy lại được.
- [ ] Dataset card + audit uncertainty + quality limitations + manifest release;
  gold/silver/reference tách rõ. Quyền release do người đã xác nhận thực hiện.
- [ ] 30k chỉ sau 10k đạt gate, đủ composition/coverage/budget/người duyệt; không
  mở rộng tự động, không dùng thêm counts để che nhóm thiếu hoặc QA chưa đạt.
- **DoD:** release được nghiệm thu, có version/snapshot/reproducibility; số dòng
  hoặc test phần mềm PASS không phải tiêu chí hoàn thành riêng.

## Bảng số đo bắt buộc

| Nhóm | Báo cáo tối thiểu |
|---|---|
| Frame/yield | Input, excluded/eligible, failures/pending, raw resolved, gate-held, human-resolved đạt QA và counts match/non_match/unknown/unresolved |
| Chất lượng | Theo class/slice/group; precision trên reference có thể kết luận, abstention/coverage, unsupported resolved khi reference chưa đủ; confusion và CI phù hợp |
| Controller | False exclusion, false/unsupported hold, role/discriminator/extractor errors so với reference; source-valid không thay role correctness |
| Agent/router | Routed/not-routed, challenge đúng/sai, missed errors cả ngoài router, harm/benefit và uncertainty; không dùng revise count làm success |
| Nguồn lực | Actual calls/tokens/cache/usage missing/retries; wall/p50/p95; meter theo role, phút người/rework/adjudication/audit; VND và phút trên mỗi cặp nghiệm thu |

Mẫu số đầu-cuối giữ cả lỗi/cặp chưa hoàn tất; tỷ lệ conditional báo riêng. Chi phí
tính cả attempts rốt cuộc unknown/error. Quota/feasibility dùng yield joint được
đo, không mặc định chỉ có unknown hoặc nhân các tỷ lệ như độc lập.

## Điều kiện dừng sửa pipeline

- [ ] Đã đạt quality/composition/yield constraints và năng lực reviewer trong
  budget; lỗi kỹ thuật nằm trong ngưỡng đã chốt, không chỉ “test đều pass”.
- [ ] Không có lỗi nghiêm trọng về source/privacy/leakage/policy còn mở.
- [ ] Chuyển sản xuất theo block, đóng backlog cải tiến tùy chọn; không tiếp thử
  model/Agent/tools chỉ vì có ý tưởng mới. Giữ audit và policy feedback hoạt động.
- [ ] Lỗi nghiệp vụ mới vào ticket; thêm rule khi có applicability/generalization
  và fixtures, mở lại affected slice có version, không rewrite toàn pipeline.

## Nhật ký, commit và bản gốc tham chiếu

Mỗi task lớn: evidence → expected/observed → kiểm thích hợp → nhật ký ngày/lần kiểm
→ checklist → commit riêng. Docs-only kiểm nội dung/liên kết/diff; Python đổi mới
chạy focused/full/ruff theo AGENTS. Không tạo test mirror hoặc chạy lại fullsuite
để làm số khi không có code đổi. Chỉ stage đúng scope, không push/branch mới.

Không tự gọi API vì checklist được tạo. Paid execution phải đúng batch/budget đã
được user giao; quyền model/key/preflight không thay cho matching quality gate.
Các tham số nghiệp vụ cần Sơn/Long chốt theo calibration; không hỏi lại các quyền
thao tác kỹ thuật thường lệ đã được ủy quyền.

Tham chiếu lịch sử: [gold 10k](CHECKLIST_GOLD_10K.md),
[tối ưu kỹ thuật](CHECKLIST_TOI_UU_PIPELINE.md),
[protocol v4](../docs/minimal-review-v4.md),
[mặc định Sonnet](../docs/sonnet-default-roles.md).
Đã có code thì tái dùng và đo trước, không mặc định xây lại từ đầu.
