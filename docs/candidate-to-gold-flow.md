# Flow candidate → gold và lịch sử thay đổi

**Checkpoint implementation27/10:** [cơ chế LLM/Agent assisted development](llm-agent-acceptance.md) đã có code và scripted demo. Model/provider calls thật, human assisted review và semantic quality chưa được nghiệm thu. Các trạng thái “chưa runtime” tại mốc quyết định bên dưới là lịch sử trước implementation.

**Quyết định hiện hành 27/10/2026, sau khi Sơn làm rõ:** **LLM gán nhãn ban đầu → Agent review/hỗ trợ ca khó → Sơn và Long duyệt cuối → adjudication/QA → gold**. Xem [luồng LLM/Agent/human](llm-agent-human-review-workflow.md). Agent không thay LLM annotator hoặc human authority; code validators kiểm source/contract/evidence. Thay ưu tiên human-only26/10 và sửa diễn giải Agent trực tiếp gán nhãn ở20e1053. Routing/độ sâu review Agent còn chốt; phần dưới là cascade lịch sử, chưa là runtime hoặc kết quả thật.

**Cập nhật thực thi 26/10/2026:** người dùng đã giao bắt đầu checklist và commit sau task lớn hoàn tất. Gold v1 ưu tiên **human-only**: candidate/evidence → blind review/adjudication → QA → release, theo [experiment contract nháp](gold-v1-experiment-contract.md), [annotation contracts](annotation-contracts.md) và [handoff verifier](candidate-handoff-verification.md). Cascade dưới đây giữ làm thiết kế mở rộng, không là dependency bắt buộc của gold v1. Technical pilot chưa nhãn được triển khai riêng; policy/protocol/human QA chưa tự được duyệt. Không có quyền gọi provider từ cập nhật này.

Ngày chốt: **23/10/2026, UTC+7**. Người dùng duyệt flow dưới đây để cập nhật
plan và UI giải thích; **chưa cho phép triển khai labeling runtime, gọi model,
ghi nhãn hoặc chạy dữ liệu thật**. Đây là thiết kế ưu tiên kiểm soát chi phí và
chất lượng, không phải phương án đã chứng minh tối ưu bằng benchmark.

Tài liệu này là nguồn chốt thứ tự của cascade; plan Agent, kiến trúc L3–L5 và
UI mô tả cascade theo flow này. Runtime lexical hiện đã có trong code; kết quả chạy thật phải kiểm artifact/report, không suy từ kế hoạch LEX00. Lexical không tự tạo match labels. UI lịch sử: `/flow.html#candidate-to-gold`.

## 1. Flow cascade ngày 23/10 — lịch sử

```mermaid
flowchart TD
    LOCK["Snapshot + policy + quyền truy cập được khóa"] --> RET["Retrieval bằng code xác định"]
    RET --> PAIRS["Candidate pairs + source-backed evidence"]
    PAIRS --> COMPARE["So sánh thuộc tính bằng tools xác định"]
    COMPARE --> ONESHOT["One-shot LLM đề xuất nhãn"]
    ONESHOT --> ROUTE["Kiểm tra sơ bộ / phân luồng bằng code"]
    ROUTE -->|"Ca đơn giản"| SIMPLE["Giữ proposal; bỏ qua Agent"]
    ROUTE -->|"Ca khó / mâu thuẫn / thiếu evidence"| AGENT["Bounded Agent điều tra bằng tools chỉ đọc"]
    ROUTE -->|"Sai quyền / snapshot / hash"| BLOCK["BLOCK / REJECT; không mở rộng quyền"]
    SIMPLE --> VALIDATE["Validator độc lập"]
    AGENT --> VALIDATE
    VALIDATE -->|"Hợp lệ hoặc unknown có thể review"| HUMAN["Human review / adjudication"]
    VALIDATE -->|"Sai quyền / lineage / contract chưa khắc phục"| BLOCK
    HUMAN -->|"Judgment được duyệt"| QA["QA + gold release"]
    HUMAN -->|"Chưa đủ bằng chứng"| UNRESOLVED["Unknown / unresolved; không ép nhãn"]
    QA -->|"Gates đạt"| OUTPUT["Output versioned, không ghi đè"]
    QA -->|"Bất nhất / leakage / audit chưa đạt"| HOLD["HOLD release; review lại theo protocol"]
```

Ca đơn giản **chỉ bỏ qua Agent**, không bỏ qua validator, người duyệt hoặc QA.
Đây là một workflow có Agent ở điểm điều tra, không phải Agent tự điều khiển,
phê duyệt và xuất bản toàn bộ pipeline. ECJ nhiều vai trò không nằm trong mặc định.

## 2. Hợp đồng từng bước

| Bước | Cách thực hiện dự kiến | Gate / đầu ra |
|---|---|---|
| Snapshot/policy/access | Code khóa version/hash và scope; người có thẩm quyền duyệt identity policy và provider payload | Policy provisional chưa đủ; quyền xem Explorer không phải quyền gửi dữ liệu sang LLM |
| Retrieval | Code deterministic; lexical v2 hai kênh giữ dấu/không dấu + RRF là bước nâng hiện tại | Cross-company trong scope được duyệt; không suy nhãn từ điểm hay từ cặp không được retrieve |
| Pairs/evidence | Dedup cặp, giữ chiều retrieval, record identity, tenant và evidence refs/hashes | Giữ candidate_pair.v1/pair_bundle.v1 và label=null; evidence không đáng tin phải được đánh dấu |
| Compare tools | Python/rules/Decimal so sánh model/số/đơn vị/pack khi có evidence | Kết quả compatible/conflict/missing/untrusted; không tự tạo ground truth hoặc đoán thuộc tính |
| One-shot LLM | Một model call/pair với policy, evidence tối thiểu và kết quả compare đã cho phép; không có vòng tự chọn tool | Proposal match/non_match/unknown, reason codes và evidence refs; không phải nhãn chính thức |
| Routing | Code kiểm input/output tối thiểu rồi áp quy tắc đã version; chọn trước trên development | Ca đầy đủ/nhất quán đi thẳng validator; ca khó được cấp một lượt điều tra có budget; random audit để tránh chỉ nhìn ca khó |
| Bounded Agent | LLM trong controller có giới hạn, lookup_record/get_source_evidence/compare_attributes chỉ đọc | Cùng scope/policy; không SQL/shell/URL tùy ý; không đọc nhãn đúng hoặc tự ghi labels |
| Independent validator | Code ngoài quyền sửa/bỏ qua của Agent; kiểm schema/scope/hash/evidence refs/constraints/run status | Schema valid không chứng minh đúng; lỗi xử lý không biến thành non_match |
| Human review | Reviewer quyết định/revise theo policy; bất đồng qua adjudication, evidence còn thiếu có thể giữ unknown | Revision có reviewer/evidence lineage; không coi rationale hoặc số Agent đồng ý là xác nhận gold |
| QA/gold release | Kiểm consistency, evidence, scope, leakage, review/adjudication và quality audit theo protocol đã khóa | Proposal/silver không tự thành gold; unknown không bị đổi thành negative để tăng coverage |
| Versioned output | Code xuất bản bất biến sau QA; hash/manifest và purpose rõ ràng | Không ghi đè, không tự promote training hoặc thay dataset downstream |

Thiếu evidence, timeout hoặc hết budget không bảo đảm Agent sẽ tìm được câu trả
lời: giữ run_status/reason riêng, chuyển unknown/human review khi input còn hợp
lệ. Sai quyền/hash/source phải BLOCK/REJECT, không nhờ Agent vòng qua gate.
Budget/retry/route thresholds cụ thể còn phải duyệt trước pilot; không hard-code
ngưỡng confidence như chứng minh nhãn đúng hoặc route chỉ bằng self-confidence.

## 3. Gold, sampling và evaluation độc lập

- Phân biệt candidate chưa nhãn, proposal/silver, reviewed revision và gold release.
  Gold là kết quả annotation/QA theo protocol có provenance, không phải bảo đảm
  tuyệt đối không lỗi. Missing, unknown và failure không phải negative.
- Match/non_match là quyết định **trên cặp** theo approved identity policy; không
  retrieve được candidate không chứng minh trong catalog không tồn tại match.
- Khóa sampling và cách tách train/development/held-out trước vòng tune/model
  calls. Không random split từng pair có chung record/entity/parent; grouping
  heuristic không chứng minh entity-disjoint. Phát hiện overlap phải chặn release
  và xử lý theo protocol versioned, không sửa held-out im lặng.
- Chọn review cả ca đơn giản, ca khó, conflict, missing và mẫu ngẫu nhiên; không
  chỉ chọn model-confidence cao. Gold để đo retrieval còn cần positives được tìm
  độc lập ngoài top-k đang đánh giá; nếu chưa đầy đủ, chỉ báo known-positive recall.
- Reference gold evaluation được dựng độc lập: hai reviewer có quyết định ban
  đầu blind với model/proposal và với nhau; human adjudicator xử lý bất đồng.
  Không dùng nhãn đúng của mẫu đang đánh giá trong input one-shot, Agent, tools
  hoặc router. Dev feedback chỉ vào development; held-out không chọn rules,
  prompts, route thresholds, checkpoints hoặc model.
- Gold dùng training và held-out gold có purpose/access riêng. Không chuyển gold
  evaluation thành training data, không dùng label store làm tool evidence. Nhánh
  augmentation vẫn riêng, cần accepted train-only anchors và gates của nó.

## 4. Output và khả năng so sánh training

Giữ nguyên tên file, schema/key/type/nullability của candidate_pairs.jsonl,
pair_bundles.jsonl và retrieval objects như đã khóa trong plan lexical. Các file
candidate cũ không bị sửa label=null thành match/non_match: contract hiện tại
chỉ nhận null. Gold release gồm candidate/evidence references và approved
judgments/review/QA metadata riêng, có thể join bằng identity/hash đã có; không
nhúng field mới vào output chính. Hợp đồng exporter/loader cho gold train/test
là bước review riêng, chưa có trong repo. DevelopmentGold hiện chỉ nhận purpose
development, không tự dùng cho train/test hoặc sửa Literal để lách giới hạn.

```text
data/baseline/real_catalog_v0_published/            # giữ nguyên
data/experiments/<retrieval_version>/<run_id>/     # candidate output riêng
data/gold/<gold_version>/<run_id>/                 # gold release tương lai
```

Mỗi run riêng; trước QA chỉ là .partial, không phải complete dataset. Resume cần
locks khớp; complete output không sửa/xóa/ghi đè. Lineage metadata giữ source,
retrieval version/run, policy, model/prompt/tool/router versions, review revisions,
QA protocol và hashes mà không đổi pair schema. Training sau này pin dataset
version/run/manifest hash và label/split protocol; không chọn một folder latest
hoặc nhầm thay đổi score/phương pháp với thay đổi schema.

## 5. Đo hiệu quả và thứ tự triển khai

Không dùng các chữ A/B/C mơ hồ từ các thảo luận khác nhau để định danh run:

| Experiment ID | Vai trò |
|---|---|
| HUMAN_ONLY | Đối chứng chi phí/chất lượng annotation, reference vẫn độc lập |
| ONE_SHOT | One-shot + validator + cùng human/QA gates, không Agent |
| CASCADE_AGENT | Flow đã chốt: one-shot → routing → chỉ ca khó chạy Agent |
| ECJ_WORKFLOW | Ablation optional sau này, không phải bước bắt buộc của cascade |

ONE_SHOT/CASCADE_AGENT giữ cùng model/revision, source/policy và quyền evidence.
So riêng ca đơn giản/khó và toàn bộ weighted sample; tính cả chi phí one-shot
trước escalation, tool/retry, review/adjudication. Đo chất lượng theo nhãn/slice,
coverage/unknown/overrides, latency và cost/công review trên nhãn đúng được chấp
nhận. Muốn tách lợi ích tool khỏi vòng Agent, thêm one-shot với evidence tương
đương do code thu thập; không chỉ cấp Agent thêm dữ liệu rồi quy mọi gain cho Agent.

Retrieval metrics và label metrics tách nhau; downstream training comparison là
bước sau với cùng matcher/protocol. Chỉ giữ cascade nếu vượt gate development
đã định trước; không tự nhận là tối ưu hoặc dùng held-out chọn phương án.

Thứ tự triển khai sau các chặng lexical: policy/access/reference/proposal contracts
→ deterministic tools/validator → provider approval + one-shot → routing/bounded
Agent → pilot → review/QA/gold exporter. Mỗi chặng nhỏ có tests/checkpoint và dừng
review; không chạy LEX01 hoặc labeling runtime chỉ vì flow đã được duyệt.
