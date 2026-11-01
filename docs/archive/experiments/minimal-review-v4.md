# Pipeline reviewer tối giản v4 — triển khai offline 30/10/2026

> **Lịch sử — K45, 01/11/2026:** launcher 40 và index minimal local đã được
> gỡ; không dùng các lệnh này để resume 10k. Job hiện tại là labeler-only,
> xem [hướng dẫn vận hành](../../labeling-provider-resilience.md).

**Mặc định mới K25:** cả LLM và reviewer dùng Sonnet5.5, giữ đúng quyền v4. Xem
[Sonnet hai vai trò](sonnet-default-roles.md); runner không truyền `-Pipeline`
trỏ preset SonnetSonnet/index mới3 jobs. Các setup2pipeline bên dưới giữ lịch sử.

K23–K24 thực hiện hướng đã chốt ở K22. Protocol `compact_profile.minimal_review.v1`,
config/result/review packet v4; index comparison v3. Không sửa artifact/nhãn cũ,
không API thật trong bước triển khai. Không dùng held-out hoặc nhãn AI làm gold.

## Đã thay đổi

| Task | Hành vi mới |
|---|---|
| C: requirements | `requirements_for_item` dùng chung cho prompt/validator; conditional theo evidence; sau claims tính lại requirements và missing map gửi Agent. |
| A: vai trò/nguồn | Controller ghi source_valid, role_verified, original_key/claimed_key cho F/C refs. Retype không xóa key gốc hoặc tự chứng minh role. |
| B: discriminator | Non_match phải có hai refs đúng phía, cùng role, có comparator được hỗ trợ và khác sau chuẩn hóa. Thiếu proof là policy hold, không technical error/unknown giả. |
| Agent patch | Keep chỉ enum; revise chỉ label/issue_code/refs và field khi extractor_gap. Không proposal replacement, facts/value mới, explanation hoặc tool. |
| Match guard | Agent không nâng unknown/non_match lên match. Match ban đầu vẫn qua coverage/role gate. Match→non_match cũng cần proof. |
| Fallback | Required tối thiểu product_type/sellable_unit/pack_structure; ngoài profile vẫn chưa đủ điều kiện tự xác nhận match. |
| Scope | Eligibility riêng; shadow ghi would-exclude, enforce có thể excluded trước model. Không biến excluded thành matching label/gold. |
| Router | Ghi would_route/signals trước Agent output, nhưng vẫn gọi Agent trên mọi proposal hợp lệ trong run shadow. Chưa có mode selective được phép. |
| Legacy | Tool loop chuyển sang `labeling_legacy_runtime.py`, lazy dispatch theo protocol; compact không đi qua loop này. Giữ parsers/import lịch sử. |
| Resume/audit | Tính lại scope, source claims, role proofs, gates, shadow route và attempted patch; chỉnh saved metadata thì bị từ chối. |

## Decision và patch

Labeler có các field: label, reason_code, evidence_ids, attributes khi cần,
discriminator refs cho non_match, unknown_cause cho unknown. C0/C1… là claims theo
thứ tự attributes; F0… là facts controller cấp. Không phải chép lại F facts nếu
đã có; claim mới vẫn phải quote hoặc fact_id hợp lệ.

Ví dụ fabricated:

```json
{"label":"non_match","reason_code":"identity_conflict","evidence_ids":["L0","R0"],"attributes":[["L0","mass","500 g"],["R0","mass","700 g"]],"discriminator":["C0","C1"]}
```

Quote có trong nguồn chưa đủ: controller chỉ chấp nhận role khi có cách xác định
hỗ trợ được. Với role đo lường, cần đại lượng đúng dimension và role rõ từ nguồn;
không so nominal/actual hoặc per-item/total tùy tiện.500 g=0,5 kg không là conflict.
Model/type/màu dùng các quy tắc/closed mappings bảo thủ; model khác phải có
namespace brand tương thích. Brand có thể xác định role theo nhãn nguồn nhưng
hai brand strings khác nhau chưa được dùng làm proof khi thiếu alias registry.
Các role chưa hỗ trợ giữ unverified, không giả đã
kiểm semantic hoặc suy từ kiến thức model. Facts gốc không đổi theo role output.

Agent nhận proposal, facts/claims F/C, requirements/missing map và gate/role checks.
Nó không được tạo claims. Keep:

```json
{"action":"keep"}
```

Patch quyết định:

```json
{"action":"revise","label":"unknown","issue_code":"unsupported_discriminator","refs":["C0","C1"]}
```

Ticket thiếu extraction không cần trỏ fact chưa tồn tại:

```json
{"action":"revise","label":"unknown","issue_code":"extractor_gap","field":"brand","refs":["L0"]}
```

Issue codes: unsupported_discriminator, missing_identity, role_issue, extractor_gap,
policy_unclear, internal_conflict, scope_issue. Refs phải tồn tại/đúng loại; field
phải được hỗ trợ. Không có đường dẫn JSON Patch tùy ý. Controller ghép trong bộ
nhớ, tính lại gate, lưu attempted/applied/blocked; patch sai bị chặn và giữ proposal
cũ vào policy review, không phát sinh model retry vì bất đồng semantic.

`extractor_gap` là dữ liệu cải thiện extractor, không là fact/value hoặc sửa unit
trust. Raw claims vẫn giữ để audit nhưng unverified không được dùng làm proof.
Controller lưu metadata, không bắt Agent chép checklist hoặc hash.

## Hiểu đúng trạng thái

`review_ready` chỉ là có hai judgment và đủ artifacts kỹ thuật cho người xem.
`agent_gate.accepted` là đạt các kiểm controller hỗ trợ, **không label_truth_verified**.
Report `final_labels` giữ raw final proposals; `controller_gate_passed_labels` tách
những cặp không policy hold. Không lấy raw labels để tính accepted/gold.

Model có thể giữ non_match thiếu discriminator; controller giữ nguyên raw proposal
nhưng gate false/routing policy_review, không tự sửa thành unknown hoặc technical
failure. Đây là phân biệt model proposal và policy acceptance theo thiết kế.

Scope enforce tạo status `excluded`, không initial/final label, không model calls
cho cặp đó. Report tách input denominator, eligible denominator, excluded và lỗi;
không đổi quota resolved/gold. Shadow giữ nguyên mẫu số và mọi cặp của bộ40.

Scope rules v1 chỉ hard-exclude một danh sách tên dịch vụ chính xác; các dấu hiệu
dịch vụ/thiết bị lẫn nhau đi scope_review. “Máy in vé” không bị loại bằng token vé.
Rules cố ý hẹp và chưa nghiệm thu false-exclusion trên human reference.

## Shadow routing và việc chưa được phép bật

Signals gồm proposed_match, gate issues, claim role unverified, uncertainty có thể
review và scope review. Would-route được tính trước Agent trả kết quả và được ký
trong result; Agent sửa nhãn không thay ngược quyết định router ban đầu.

Vẫn gọi Agent cho tất cả proposal hợp lệ trong chế độ shadow; source-invalid không
đi Agent. Config chỉ nhận router_mode=shadow, chưa cho production selective bằng
một switch khi chưa có reference. Helper `shadow_reference_metrics` tính lỗi ngoài
router từ reference ngoài do evaluation caller cung cấp; không tự đọc Codex labels,
không tune router/test held-out, không tự coi file labels đó là human gold.
Report mặc định NOT_EVALUATED_NO_HUMAN_REFERENCE. Chưa đo CI/weighted pool error
từ reference thật vì chưa có dữ liệu người; cần protocol lấy mẫu và adjudication.

## Train census để ưu tiên công việc

Chỉ đọc train.jsonl đã khóa:8.000 pairs/8.496 record identities.211 cặp cùng profile
được resolver nhận diện (2,64%);330 records identified (3,88%),2 ambiguous và8.164
unsupported. Đây là **coverage resolver trên train workset**, không prevalence
toàn63.655 pool hay coverage semantic được người xác nhận.

| Profile cùng hai phía | Pairs |
|---|---:|
| Fastener | 71 |
| Food packaged | 55 |
| Beverage packaged | 42 |
| SSD/RAM | 14 |
| Pipe/fitting | 11 |
| Steel/tôn | 9 |
| Writing instrument | 9 |

Scope shadow:756 in_scope,147 out_of_scope,7.097 scope_review. Không gọi147 là số
loại đúng đã được người xác minh; không suy12/40 thành30% tiết kiệm toàn pool.
Scope và router đều còn bảo thủ, có thể over-route nhiều; chưa claim savings.

Probe các nhóm tiềm năng bằng từ khóa, có overlap/false positives:

| Ứng viên | Unique records hit | Pairs cả hai hit |
|---|---:|---:|
| Nhiên liệu/dầu bôi trơn | 153 | 136 |
| IT/in ấn | 137 | 91 |
| Phụ tùng cơ khí | 110 | 80 |
| Nhôm | 106 | 87 |
| Điện gia dụng | 97 | 70 |
| Thiết bị điện | 72 | 60 |
| Thực phẩm rời | 61 | 49 |
| Lốp | 56 | 20 |
| Ứng viên dược phẩm | 9 | 5 |

Đây là gợi ý lấy mẫu domain review tiếp, không phải profiles đã bật. Không biến
keyword hits thành nhãn. Ưu tiên sửa fallback/role gates đã triển khai, rồi khảo
sát nhiên liệu, IT/in ấn, cơ khí/nhôm và gia dụng; chọn thuộc tính sau kiểm record
đại diện và guideline riêng, không thêm tất cả schema theo suy đoán.

## Setup và cách kiểm

Root cuối: `data/annotation/optimized-comparison-40-minimal-v5`.
Index: `configs/annotation/optimized40_minimal_launches.v3.json`.
Policy role/scope/router: `configs/annotation/minimal_review_policy.v1.json`, pin
`0c0e6b3617896589243baf9acca11927bf56e52532bd5c0be34b4b5bd31e3c31`.
Giữ limits512/768, shared retry1, tools0/steps1, workers4; scope/router mặc định shadow.

```powershell
.\scripts\Run-Optimized40.ps1 -Pipeline HaikuSonnet -Smoke
```

Mặc định preflight, không đọc key hoặc gọi network. Lần này không thêm `-Live`.
Khi user yêu cầu phép thử trả phí mới, smoke rồi xem report trước R1; không resume
run v2/v3 cũ hoặc so như cùng protocol. Model Sonnet/Opus cần key đúng quyền khi đổi.

Tạo setup mới trên máy khác hoặc sau đổi code:

```powershell
uv run --locked emlab prepare-optimized40 --minimal-review --output <fresh-root> --index <fresh-index>
```

`scope_mode=enforce` đã có và được fixture kiểm0 calls cho excluded, nhưng templates
comparison40 giữ shadow. Thay scope mode phải tạo config/setup mới có pin/audit,
không chỉnh tại chỗ template/manifest của run đã đo. Legacy parsing/import giữ
nguyên; code hash đổi nên checkpoint cũ không được chạy với code mới.

## Kiểm chứng và giới hạn

Fixtures kiểm source-vs-role, giữ original key, discriminator/đổi đơn vị, thiếu proof
không technical error, patch quyền hẹp, match upgrade denied, lower match vẫn có
proof, extractor_gap, scope false-exclusion, scope shadow/enforce, route trước
Agent, resume/tampered gate và positive đủ coverage đi human review mà không gold.
Full suite được ghi theo snapshot trong nhật ký/checklist; không dùng unit tests để claim
matching accuracy, giá hoặc tốc độ. Chưa API mới, chưa human reference để nghiệm
thu selective routing hoặc scope gate, chưa release gold/scale10k.

Kiểm theo bước: full1.063 PASS/1 Windows symlink skip trước sửa integration
excluded/resume; minimal26 PASS sau sửa; final full ghi bổ sung bên dưới. Ruff194
files PASS. Sáu setup final được pin sau khi code ổn định; setup tạm trước các
fixture hoàn thiện được giữ riêng, không dùng để gọi model.

Kết thúc trên pin LF đúng Git: **1.065 PASS/1 Windows symlink skip137,45s**;
minimal26 PASS, Ruff194 files/PowerShell AST PASS. Excluded batch4 đã kiểm serial,
parallel và resume0calls. Git blob của policy khớp pin0c0e…3c31 sau chuẩn hóa LF.
Audit6 setup final0ledger/API,12 archived packets giữ hash và184 results cũ parse
được; source ledger/selection không đổi. Chưa có model results/token/bill mới.

Artifacts local: `artifacts/minimal-pipeline-2026-10-30/train-census.json` và
`profile-expansion-priorities.json`; journal K23–K24. Raw data/artifacts không Git.
