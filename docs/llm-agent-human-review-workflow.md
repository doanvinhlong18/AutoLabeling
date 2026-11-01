# Luồng hiện hành: LLM gán nhãn → Agent review → Sơn và Long duyệt cuối

Sơn làm rõ ngày **27/10/2026**, Asia/Saigon: “llm gán nhãn, agent duyệt và hỗ trợ các nhãn khó; tôi và Long sẽ duyệt cuối”. LLM là bước gán nhãn ban đầu; Agent là bước review/hỗ trợ điều tra, không thay LLM annotator hoặc người duyệt cuối. Tài liệu chốt thứ tự/vai trò, chưa ghi nhận model run thật.

**Cập nhật sau khi Sơn giao implementation:** [cơ chế assisted development](llm-agent-acceptance.md) đã có contracts/controller/readonly tools, DeepSeek/Ollama adapters, source-backed preparation, offline assisted forms và evaluation/comparison CLI. Đã chạy scripted demo, chưa model calls/human review/semantic QA thật. [API/local](model-provider-decision.md) vẫn là đề xuất để Sơn chốt.

Diễn giải Agent trực tiếp gán nhãn ở commit `20e1053` đã được đính chính bằng lời làm rõ này. Luồng mới thay ưu tiên human-only ngày 26/10; cách routing/cấp budget cho Agent chưa chốt. Cascade ngày 23/10 có phần thứ tự LLM trước/Agent sau phù hợp, nhưng giả định chỉ ca khó mới qua Agent chưa tự thành quyết định mới. Báo cáo26/10 giữ là snapshot lịch sử.

## 1. Luồng đang hướng tới

```mermaid
flowchart TD
    RAW["Raw catalog bất biến"] --> SOURCE["Kiểm nguồn và tạo evidence"]
    SOURCE --> LEX["Lexical tìm cặp ứng viên khác công ty"]
    LEX --> SAMPLE["Khóa mẫu, purpose và nhóm dữ liệu"]
    SAMPLE --> LLM["LLM gán nhãn đề xuất ban đầu"]
    LLM --> PRECHECK["Code kiểm contract, nguồn và evidence refs"]
    PRECHECK -->|"Proposal hợp lệ"| AGENT["Agent review nhãn LLM; hỗ trợ điều tra ca khó"]
    PRECHECK -->|"Sai quyền / nguồn / contract / execution"| HOLD["Ghi lỗi / HOLD / chạy lại theo protocol"]
    AGENT --> CHECK["Code kiểm kết quả Agent và lineage"]
    CHECK -->|"Kết quả hợp lệ, kể cả unknown"| HUMAN["Sơn và Long duyệt cuối: giữ / sửa / unknown"]
    CHECK -->|"Lỗi quyền, hash, contract hoặc execution"| HOLD["Ghi lỗi / HOLD / chạy lại theo protocol"]
    HUMAN --> RESOLVE["Đối chiếu hai người và xử lý bất đồng"]
    RESOLVE --> QA["QA và duyệt release"]
    QA -->|"Đạt điều kiện"| GOLD["Gold versioned và loader cho matcher"]
    QA -->|"Chưa đạt"| HOLD
```

Khóa mẫu trước model calls để kiểm soát chi phí và tránh chỉ chọn proposals trông thuận lợi. LLM đưa nhãn match/non_match/unknown cùng evidence/reason; Agent review tính hợp lý, có thể giữ hoặc đề xuất sửa nhãn, tìm thêm evidence được phép ở ca khó, hoặc giữ unknown. Kết quả máy phải qua Sơn/Long duyệt cuối. Chưa chốt review sâu mọi cặp hay routing theo tiêu chí nào, không tự bỏ Agent/human gates cho ca dễ.

## 2. Vai trò từng phần

| Thành phần | Việc thực hiện | Đầu ra |
|---|---|---|
| Lexical, Long phụ trách | Tìm hai bản ghi đáng xem; không xác định gold | Candidate pairs, label vẫn null |
| Sampling | Chọn cặp từ pool theo protocol, giữ groups/purpose/probabilities | Sample/split references |
| LLM annotator | Xem thông tin hai phía và evidence được phép; gán nhãn đề xuất ban đầu | Initial proposal match/non_match/unknown cùng reasons/evidence, model/prompt/run lineage |
| Agent reviewer | Kiểm proposal LLM; giữ/đề xuất sửa, hỗ trợ ca khó qua tools chỉ đọc hoặc giữ unknown | Agent review riêng, trỏ hash proposal LLM và evidence/tools đã dùng; chưa là human acceptance |
| Validator bằng code | Kiểm contract, source/scope/hash/evidence refs và trạng thái chạy | Valid hoặc failure; chưa chứng minh nhãn đúng |
| Sơn và Long | Duyệt cuối sau LLM/Agent; xác nhận hoặc sửa bằng judgment riêng, có thể giữ unknown | Hai human judgments và lịch sử revisions |
| Người phân xử, auditor, người duyệt | Giải quyết bất đồng và kiểm chất lượng theo phân công | Accepted/unresolved decisions, QA APPROVE/HOLD |
| Publisher/loader | Xuất và đọc lại đúng phiên bản sau khi đủ gate | Gold artifacts tách candidate/proposal |

Sơn và Long vẫn review độc lập với nhau theo phân công hiện có; có thể xem kết quả LLM/Agent nhưng không xem judgment người kia trước khi nộp initial review. Nhãn human phải là quyết định explicit, không tự submit nhãn máy khi chưa thao tác. Cần lưu chính xác proposal/review nào đã hiển thị; mức hiển thị rationale/evidence sẽ ghi trong protocol mới. Agent “duyệt” là machine review, không quyền phê duyệt gold.

## 3. Dữ liệu phải tách riêng

- **Candidate:** giữ schema cũ, `label=null`; không ghi nhãn LLM/Agent vào file lexical đã publish.
- **LLM proposal:** nhãn ban đầu/reasons/evidence, source/policy/model/prompt/run versions/hashes và execution status.
- **Agent review:** kết quả giữ/đề xuất sửa/unknown, trỏ exact LLM proposal hash, reasons/evidence/tool refs và execution status riêng. Giữ nhãn LLM gốc, không ghi đè. Budget/accounting tách LLM và Agent rồi cộng tổng; thiếu usage không ghi giả0. Không lưu private chain-of-thought.
- **Human review:** quyết định của từng reviewer, proposal/version đã được hiển thị, giữ/sửa label, evidence và revision history. Match/non_match/unknown vẫn là label; đồng ý/sửa là trạng thái review riêng.
- **Gold:** chỉ sau xử lý bất đồng và QA theo protocol; unknown/unresolved giữ riêng, không đổi thành non_match.

Failure không là một nhãn. Timeout, tool error, invalid output hoặc hết budget phải có status/reason và hướng xử lý; không tạo một unknown judgment giả để lấp execution failure. Sai quyền/hash/source phải HOLD/BLOCK. Nhóm cần chốt retry/manual fallback trước run thật.

## 4. Khả năng tái sử dụng và phần phải bổ sung

Bảng dưới là gap tại mốc quyết định; các contracts/controller/form/adapter development đã được bổ sung trong [checkpoint implementation](llm-agent-acceptance.md). Source/provider/protocol thật, assisted append-only history, adjudication và gold acceptance vẫn là gate riêng.

| Đã có và có thể tái sử dụng | Phải bổ sung / kiểm chứng |
|---|---|
| Source preflight, lexical runtime và real pilot 100 queries/4.801 pairs | Chốt scope annotation pool và mẫu cho pilot LLM→Agent→human |
| Source-backed evidence, grouping và development reservations | LLM annotator, Agent review/tool contracts, payload allowlist và validators độc lập |
| Review store initial/correction/replay và calibration metrics cho blind mode | Assisted packet/submission/history với proposal hash và exposure; không gọi agreement có hỗ trợ là blind agreement |
| Bộ 50 cặp development, 80 displayed records | Protocol và gói assisted phiên bản mới nếu dùng lại cùng sample; không sửa release/approval cũ |
| Form blind review hiện có | Form assisted hiển thị initial LLM/Agent review/evidence và thu quyết định explicit của hai người |
| Gold release typed contract | Adjudication, semantic QA, publisher/loader và matcher adapter runtime |

`ReviewPacket.v1` hiện chỉ nhận `review_mode=blind_reference`; không chèn proposal vào schema này hoặc chỉ đổi Literal để lách semantics. Assisted review cần contract/version riêng hoặc thay đổi version được review với regression tests giữ nguyên blind mode. Existing store chưa được coi hỗ trợ assisted lineage chỉ vì nhận được một human label.

## 5. Điều kiện cần chốt trước LLM/Agent run thật

1. **Provider/model cho hai vai trò:** local hay API, tên model/revision cho LLM annotator và Agent reviewer, cùng hay khác model, phương thức truy cập và máy chạy. Hai vai trò khác nhau không tự chứng minh hai model độc lập.
2. **Quyền dữ liệu:** chính xác trường nào được đọc/gửi, scope nguồn, ai xác nhận quyền với provider đã chọn và retention. Không tự suy quyền gửi business data ra ngoài từ việc yêu cầu có Agent.
3. **Agent behavior và budget:** review mỗi proposal sâu đến đâu, tiêu chí gọi tools/ca khó, tool allowlist chỉ đọc, max steps/tool calls/tokens/retries/timeout/cost cho từng stage và cả pipeline; semantic unknown khác execution failure; fallback nào được phép.
4. **Protocol human:** guideline phù hợp, phạm vi calibration assisted, số người và thời gian review, cách xử lý bất đồng, QA và release authority. Approval calibration blind cũ không bị viết lại để mang nghĩa mới.
5. **Mục tiêu đánh giá:** tạo human-reviewed dataset, chất lượng LLM ban đầu, phần Agent sửa đúng/sửa sai, hay cả ba. Các claim khác nhau cần evidence khác nhau.

Code/tests dùng fabricated fixtures có thể được triển khai trước các lựa chọn provider và quyền run thật. Không cần gọi model hoặc tạo nhãn nghiệp vụ để hoàn tất phần hợp đồng/controller giả lập.

## 6. Đánh giá phải nói đúng

Sơn và Long xem kết quả máy rồi review tạo **human-reviewed assisted labels**. Hai người cùng thấy một proposal có thể cùng chịu ảnh hưởng của nó; agreement giữa họ hoặc giữa LLM/Agent không tự chứng minh nhãn đúng. Cần lưu exposure, nhãn LLM gốc và nhãn sau Agent để hiểu công sửa nhãn.

Nếu muốn báo precision/recall/F1 của LLM hoặc Agent, hay Agent sửa đúng/sửa sai, cần quyết định reference được tạo/audit độc lập với proposal đang đánh giá. Reference/control là quyết định còn mở; không tự giao thêm đợt blind review cho Sơn/Long. Khi chưa có reference phù hợp, chỉ báo quy mô, failures/unknown, human edits/disagreements, thời gian/chi phí; không claim accuracy độc lập từ chính assisted labels đó.

Held-out labels không được dùng chọn prompt/rule/model/router/threshold. Nếu sau này chạy Agent cố định trên held-out để đánh giá, input chỉ gồm evidence được phép; gold labels không là tool evidence. Calibration vẫn thuộc development; giữ reservations khi đổi sample frame.

## 7. Trạng thái triển khai tại quyết định

- **Có:** raw/source/lexical pilot, evidence, sampler, hai packet blind và review store. Kiểm gần nhất: 2 packets/50 tasks/0 submissions/0 revisions.
- **Đã thêm sau quyết định:** prototype LLM/Agent controller, providers, assisted contracts/forms và evaluator; scripted demo không model thật. Source-backed preparation yêu cầu approval assisted mới; chưa chạy trên business data trong phiên này.
- **Chưa có:** live model/proposals/reviews máy thật, human assisted submissions thật, assisted append-only correction store/adjudication/gold publisher/loader và gold thật.
- **Không thay đổi:** raw, candidate outputs, calibration release/ZIP, guideline và scoped approval đã pin. Không có nhãn nào được tạo chỉ bằng việc đổi flow.
- **Báo cáo/slide:** mốc26/10 là lịch sử; khi trình bày slide07/10/14/15/16 cần nói LLM gán nhãn→Agent review/ca khó→Sơn/Long duyệt cuối là thay đổi27/10, chưa là implementation đã hoàn tất.

Checklist hiện tại: [hệ thống gán nhãn10k](../nhatky/CHECKLIST_HE_THONG_GAN_NHAN_10K.md),
thay checklist cũ ở K34. Chi tiết cascade cũ tại `candidate-to-gold-flow.md` và
`agent-assisted-labeling-plan.md` được giữ để truy lịch sử, không thay workboard mới.
