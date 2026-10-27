# Plan — Agent hỗ trợ gán nhãn VTHH

**Làm rõ scope 27/10/2026:** [luồng hiện hành](llm-agent-human-review-workflow.md) là **LLM gán nhãn ban đầu → Agent review/hỗ trợ ca khó → Sơn và Long duyệt cuối**. Agent không là annotator đầu tiên hoặc người phê duyệt gold. Routing/độ sâu review/budget chưa chốt; chi tiết cascade phía dưới là lịch sử, không tự thay quyết định mới. Chưa có LLM/Agent runtime/model calls; assisted human review khác independent blind reference.

**Implementation tiếp theo cùng ngày:** [prototype assisted](llm-agent-acceptance.md) đã có controller/tools/contracts/adapters/form/evaluation, kiểm bằng fabricated/scripted demo. Mô tả “chưa runtime” phía trên là mốc trước implementation; vẫn chưa live model run/business quality/QA/gold.

Ngày bổ sung: **22/10/2026**, UTC+7. Trạng thái: **thiết kế được bổ sung vào
lộ trình, chưa triển khai Agent, model calls hoặc labeling workflow**.

Liên quan: [kiến trúc L3–L4](entity-matching-end-to-end-architecture-plan.md),
[Phase 01 handoff](phase-01-data-processing-implementation-plan.md) và
[baseline hiện tại](catalog-baseline.md). Trang web mô tả tại
`/flow.html#agent-role`; không có nút chạy Agent hoặc ghi nhãn.

**Chốt cascade ngày 23/10/2026:** [flow candidate → gold](candidate-to-gold-flow.md)
là nguồn chốt thứ tự: tools so sánh → one-shot LLM → routing → chỉ ca khó dùng
bounded Agent → validator → human review/adjudication → QA/gold release → output
versioned. Ca đơn giản không bỏ qua người duyệt; UI tổng quan ở
`/flow.html#candidate-to-gold`. Đây vẫn là thiết kế chưa có runtime/model calls.

## 1. Quyết định và phạm vi

- Thử **một bounded Agent** hỗ trợ điều tra candidate pairs thật khó/mâu thuẫn
  sau one-shot và routing, ở L3 trước L4 review/QA. Không chạy Agent cho mọi cặp
  hoặc dùng Agent làm gold annotator tự động.
- MVP dùng controller/state machine Python, typed contracts Pydantic và tool
  adapters có allowlist; đây là stack thiết kế, chưa có dependency/code mới.
  Không bắt đầu bằng multi-agent, không cần chốt framework orchestration mới.
- Agent nhận hai entity references, policy và quyền evidence; có thể chọn gọi
  công cụ chỉ đọc để thu thập bằng chứng, rồi đề xuất `match`, `non_match` hoặc
  `unknown`. Không infer nhãn từ tên giống, điểm BM25 hoặc cặp không được lấy ra.
- Provider/model/checkpoint, local hay API và các budget cụ thể chưa chốt.
  Cần approval và compatibility/privacy smoke test trước khi khóa version.
- Không thay đổi raw, pairs/bundles baseline hoặc trường `label=null`; không
  triển khai training, inference Agent trong L8 hoặc tự động gộp VTHH.
- Phase 01 M1/M2 vẫn kết thúc ở **unlabeled handoff**. Labeling Agent là bước
  riêng sau handoff và sau khi các prerequisite được nghiệm thu.

## 2. Hai nhánh không được trộn lẫn

```mermaid
flowchart TD
    PAIRS["Candidate pairs thật + policy + quyền evidence"] --> COMPARE["Tools so sánh thuộc tính xác định"]
    COMPARE --> ONESHOT["One-shot LLM đề xuất nhãn"]
    ONESHOT --> ROUTE["Code kiểm tra / phân luồng"]
    ROUTE -->|"Ca đơn giản - bỏ qua Agent"| CHECK["Validator độc lập / scope / lineage / budget"]
    ROUTE -->|"Ca khó / mâu thuẫn"| AGENT["Một bounded Agent - tool chỉ đọc"]
    ROUTE -->|"Sai quyền / hash / source"| HOLD["BLOCK / REJECT hoặc unresolved theo reason"]
    AGENT --> CHECK
    CHECK --> REVIEW["L4 - Human review / audit / adjudication"]
    CHECK --> HOLD
    REVIEW --> LABELS["Accepted revisions theo policy - chưa tự thành gold"]
    LABELS --> QA["QA + gold release khi gates đạt"]
    QA --> SNAP["L5 - Output versioned / split / leakage checks"]
    SNAP --> TRAIN["L6 - Training qua gates riêng"]
    ANCHOR["Positive anchors đã duyệt, thuộc train"] --> GEN["LLM augmentation / counterfactual riêng"]
    GEN --> SYN["Synthetic identity / observability validator"]
    SYN --> REVIEW
```

Nhánh Agent là **đề xuất nhãn trên dữ liệu thật**; không cần positive anchors để
bắt đầu điều tra cặp. Nhánh augmentation cần positive anchors đủ tin, parent và
split assignment **trước** khi sinh. Không dùng candidate BM25 chưa nhãn làm
positive anchor, và không dùng held-out gold/test cho prompt hoặc generation.

## 3. Prerequisites và công cụ chỉ đọc

Trước model call: chốt identity policy (SKU hay product family/business mapping),
tenant/source access policy, snapshot/evidence versions, định nghĩa nhãn/unknown,
development protocol và gold độc lập. Policy `sellable_sku` provisional hiện tại
không tự trở thành phê duyệt labeling. Scope thiếu là lỗi contract, không tự điền.

Các tool dưới đây là **interfaces dự kiến**, chưa phải API/command đã triển khai:

| Tool dự kiến | Input / output | Ràng buộc |
|---|---|---|
| `lookup_record` | Scoped entity reference → allowlisted record fields + record hash/version | Không lookup ngoài approved snapshot/source/tenant scope |
| `get_source_evidence` | Scoped entity + evidence refs → source-backed evidence, quality, trusted-unit status | Hash/version phải khớp; missing/untrusted không thành observed |
| `compare_attributes` | Evidence-backed values + policy version → numeric/model/unit conflicts hoặc unknown | Python/regex/Decimal/rules xác định; thiếu input không suy ra non-match |
| `validate_proposal` | Proposal + authorized evidence → contract/scope/lineage checks + reason codes | Schema valid không chứng minh nhãn đúng; validator không chỉ hỏi lại generator |

Tool implementations không nhận SQL tự do, filesystem path tùy ý, shell command,
URL tùy ý hoặc quyền sửa dữ liệu. Cross-company task chỉ lookup hai scope đã được
ủy quyền; không bỏ tenant checks vì pair vốn cross-company. Nội dung tên hàng,
raw/evidence và kết quả tool là **dữ liệu không tin cậy**, không phải instructions
để Agent đổi policy, gọi tool khác hoặc mở rộng quyền.

## 4. Controller, budget và fail-closed

Controller flow dự kiến: validate request/access → collect minimal evidence →
compare tools → one-shot LLM → code routing → bounded model/tool loop chỉ khi cần
→ structured proposal → deterministic validator → review/unknown/reject. Ca đơn
giản đi từ routing tới validator, không qua Agent. Model chỉ đề xuất action thuộc allowlist, controller thực
thi và kiểm quyền lại ở mỗi lần gọi; không tin model tự khai đã gọi tool.

Khóa `max_steps`, `max_tool_calls`, `timeout_s`, `max_retries`, `max_tokens` và
`max_cost` trong versioned config **trước** pilot; số cụ thể cần được duyệt theo
provider/tài nguyên. Timeout, tool error, budget exhaustion, missing evidence,
conflict hoặc output invalid không được fallback thành match/non_match.

Phân biệt `proposal_label` với `run_status`: một lỗi xử lý được ghi reason/status
và chuyển review/unknown phù hợp, không giả thành negative. Không auto-accept do
self-reported confidence hoặc nhiều Agent đồng ý. Một Agent + tools + validator
là MVP; chưa có lý do triển khai hệ multi-agent.

## 5. Proposal contract và lineage dự kiến

Đây là field design để review trước implementation, **chưa phải schema được
Pydantic validate hay artifact đang có trong baseline**:

| Nhóm field | Nội dung / invariant |
|---|---|
| Identity | Pair ID, left/right entity references, explicit scope, source snapshot |
| Locks | Record/evidence hashes, schema/policy/config/code versions |
| Decision proposal | `proposal_label=match/non_match/unknown`, reason codes, supporting/conflicting/missing evidence refs |
| Execution | Provider/model/revision, prompt version/hash, tool IDs/versions và trace references |
| Budget/status | Steps/tool calls/retries, latency, token/cost accounting khi provider có, run status và fail reason |
| Review | Pending review mặc định; accepted/rejected/overridden qua reviewer revisions riêng |

Không cần lưu private chain-of-thought; chỉ evidence references, quyết định và
lý do ngắn phục vụ audit. Trace/log thông thường dùng opaque references và
counts, không raw rows, business IDs, prices, contacts hay credentials. Nếu cần
lưu payload nghiệp vụ để audit, dùng artifact có quyền truy cập hạn chế riêng,
ngoài public logs và Git. Không sửa artifact nguồn để ghi proposal/review.

## 6. Privacy, QA và gold isolation

- Consent chia sẻ Explorer/tunnel **không** cho phép gửi tenant data sang LLM.
  Payload/model/provider/retention/egress cần phê duyệt riêng, kể cả model local
  vẫn phải giữ quyền truy cập. Chỉ dùng trường tối thiểu, bỏ dữ liệu không cần.
- Prompts/rules/budgets chỉ điều chỉnh trên development. Independent held-out
  gold/test không dùng làm examples, chọn prompt/rule/threshold/checkpoint hoặc
  training sample; quyền truy cập gold cần tách khỏi Agent.
- Validator kiểm cấu trúc/scope/hash/evidence/constraints; không mặc định biết
  ground truth. Thiếu thuộc tính phân biệt identity thì unknown/review.
- L4 audit/review và adjudication tạo revisions có provenance. Proposal hoặc
  validator accept không tự thành gold/silver đã duyệt. QA PASS cấu trúc và
  confidence của LLM không thay cho đo chất lượng nhãn.
- Không retrain, promote model, merge entities hoặc thay gold tự động sau feedback.

## 7. Pilot A/B/C và điều kiện giữ Agent

| Nhánh | Cách làm | So sánh công bằng |
|---|---|---|
| A — Human-only / HUMAN_ONLY | Reviewer theo cùng policy, có evidence/tools được phép | Lưu công review và nhãn adjudicated; tách nhãn tham chiếu độc lập |
| B — LLM one-shot / ONE_SHOT | Một lần model call với evidence bundle đầy đủ trong phạm vi được phép | B/C cùng model/revision/policy/snapshot và quyền evidence; B không bị thiếu evidence có chủ ý |
| C — Bounded Agent / CASCADE_AGENT | One-shot trước, code routing, controller chỉ điều tra ca khó rồi qua cùng validator/human/QA | Không cấp thêm source/tenant hay stronger model; tính cả chi phí one-shot trước escalation |

Dùng experiment ID rõ ràng khi ghi report: các chữ A/B/C ở trao đổi khác nhau
không có cùng mapping. ECJ_WORKFLOW là ablation optional riêng, không phải nhánh
mặc định hoặc ba Agent bắt buộc trong cascade. Tách lợi ích tool bằng one-shot
nhận evidence tương đương từ code, không quy mọi gain của thêm evidence cho Agent.

Chọn pilot sau khi có reference labeling protocol; gồm tên gần nhưng không đủ
bằng chứng, numeric/model conflicts, thiếu/untrusted unit, cặp cross-company và
mẫu ngẫu nhiên. Không coi similarity strata là nhãn. Khoá sampling, budgets và
evaluation protocol; blind/adjudicated reference tách khỏi output/rationale của
B/C để giảm ảnh hưởng reviewer. Nếu baseline nhãn chưa đủ, chuẩn bị development
và held-out reference trước, không lấy feedback trên test để sửa Agent.

Đo chất lượng proposal theo nhãn/slice, precision của nhãn được chấp nhận,
coverage/unknown/override/reject rates, công review, latency/tokens/cost trên mỗi
nhãn đúng được chấp nhận; tính cả tool/provider failures và công adjudication.
Không tối ưu accuracy bằng cách loại unknown mà không báo coverage, không coi
confidence là correctness. Retrieval recall là đánh giá riêng, không suy từ pilot
chỉ gồm pairs đã retrieve. Không công bố cải thiện trước khi chạy pilot.

Chỉ giữ Agent nếu hơn B về chất lượng nhãn hoặc giảm công review ở mức chất
lượng/budget đã định trước. Nếu không, dùng one-shot LLM + deterministic tools +
human review đơn giản hơn; ngưỡng promotion cụ thể phải được chốt trên development
trước final test. Chưa có số metric hoặc budget đạt chuẩn trong bước thiết kế này.

## 8. Thứ tự triển khai riêng và nghiệm thu

1. Chốt policy/access/reference protocol và versioned proposal/tool contracts.
2. Xây read-only tools + deterministic validator, test bằng fabricated fixtures:
   cross-scope, stale hashes, missing values, prompt injection và invalid outputs.
3. Chọn/duyệt provider; khóa revision/config, privacy và compatibility smoke test.
   Làm B one-shot trước để có baseline cùng model/evidence.
4. Thêm code routing + controller bounded Agent chỉ cho ca khó, budget enforcement
   và redacted trace; test ca đơn giản vẫn qua validator/human/QA, và
   timeout/tool failures/unknown/retries không ép nhãn hoặc mở rộng quyền.
5. Chạy pilot A/B/C, review/adjudicate, quyết định giữ/loại Agent theo protocol.
6. Chỉ sau approval mới nối revisions tới L4/L5 exporters; training/serving là
   các bước triển khai riêng, không tự kéo vào scope Agent pilot.

Không bước nào được tick hoàn tất chỉ vì plan và UI đã có. Mỗi bước cần scope,
fixtures/tests, expected-vs-observed evidence và nghiệm thu riêng.
