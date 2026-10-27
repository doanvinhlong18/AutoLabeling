# Luồng mới: Agent gán nhãn trước, Sơn và Long review sau

Quyết định của Sơn ngày **27/10/2026**, Asia/Saigon: “trong luồng, agent sẽ review; tôi và Long chỉ review sau khi đã có kết quả gán nhãn”. Tài liệu này chốt thay đổi thứ tự và vai trò; chưa ghi nhận Agent runtime hoặc model run đã hoàn tất.

Quyết định này thay ưu tiên human-only ngày 26/10 và giả định one-shot trước, chỉ ca khó mới dùng Agent trong cascade ngày 23/10. Không tự giữ hai nhánh cũ làm dependency bắt buộc. Tài liệu lịch sử và báo cáo ngày 26/10 vẫn phản ánh đúng mốc lúc tạo, cần giải thích thay đổi khi trình bày.

## 1. Luồng đang hướng tới

```mermaid
flowchart TD
    RAW["Raw catalog bất biến"] --> SOURCE["Kiểm nguồn và tạo evidence"]
    SOURCE --> LEX["Lexical tìm cặp ứng viên khác công ty"]
    LEX --> SAMPLE["Khóa mẫu, purpose và nhóm dữ liệu"]
    SAMPLE --> AGENT["Agent xem evidence và đề xuất nhãn"]
    AGENT --> CHECK["Code kiểm proposal, nguồn và evidence refs"]
    CHECK -->|"Proposal hợp lệ, kể cả unknown"| HUMAN["Sơn và Long review sau kết quả Agent"]
    CHECK -->|"Lỗi quyền, hash, contract hoặc execution"| HOLD["Ghi lỗi / HOLD / chạy lại theo protocol"]
    HUMAN --> RESOLVE["Đối chiếu hai người và xử lý bất đồng"]
    RESOLVE --> QA["QA và duyệt release"]
    QA -->|"Đạt điều kiện"| GOLD["Gold versioned và loader cho matcher"]
    QA -->|"Chưa đạt"| HOLD
```

Thứ tự mặc định cho pilot: khóa mẫu trước khi gọi Agent để kiểm soát chi phí và tránh chỉ chọn các proposal trông thuận lợi. Pool/sampling/targets chính thức còn cần chốt. Cặp hợp lệ đã chọn phải qua bước Agent trước human review trong luồng mới; routing/one-shot riêng chỉ bổ sung nếu nhóm quyết định sau.

## 2. Vai trò từng phần

| Thành phần | Việc thực hiện | Đầu ra |
|---|---|---|
| Lexical, Long phụ trách | Tìm hai bản ghi đáng xem; không xác định gold | Candidate pairs, label vẫn null |
| Sampling | Chọn cặp từ pool theo protocol, giữ groups/purpose/probabilities | Sample/split references |
| Agent | Xem thông tin hai phía và evidence được phép; đề xuất match/non_match/unknown | Proposal cùng reason/evidence refs, model/prompt/tool/run lineage |
| Validator bằng code | Kiểm contract, source/scope/hash/evidence refs và trạng thái chạy | Valid hoặc failure; chưa chứng minh nhãn đúng |
| Sơn và Long | Kiểm nhãn Agent, xác nhận hoặc sửa bằng judgment riêng, có thể giữ unknown | Hai human judgments và lịch sử revisions |
| Người phân xử, auditor, người duyệt | Giải quyết bất đồng và kiểm chất lượng theo phân công | Accepted/unresolved decisions, QA APPROVE/HOLD |
| Publisher/loader | Xuất và đọc lại đúng phiên bản sau khi đủ gate | Gold artifacts tách candidate/proposal |

Sơn và Long vẫn review độc lập với nhau theo phân công hiện có. Trong assisted review, hai người có thể xem cùng proposal của Agent nhưng không xem judgment người kia trước khi nộp initial review. Nhãn human phải là quyết định explicit, không tự submit nhãn Agent khi chưa thao tác. Mức hiển thị rationale và evidence sẽ được ghi trong protocol mới.

## 3. Dữ liệu phải tách riêng

- **Candidate:** giữ schema cũ, `label=null`; không ghi nhãn Agent vào file lexical đã publish.
- **Agent proposal:** label/reasons/evidence, request và run status, versions/hashes, budget/accounting khi có. Thiếu hoặc không xác định usage không ghi giả thành 0. Không lưu private chain-of-thought.
- **Human review:** quyết định của từng reviewer, proposal/version đã được hiển thị, giữ/sửa label, evidence và revision history. Match/non_match/unknown vẫn là label; đồng ý/sửa là trạng thái review riêng.
- **Gold:** chỉ sau xử lý bất đồng và QA theo protocol; unknown/unresolved giữ riêng, không đổi thành non_match.

Failure không là một nhãn. Timeout, tool error, invalid output hoặc hết budget phải có status/reason và hướng xử lý; không tạo một unknown judgment giả để lấp execution failure. Sai quyền/hash/source phải HOLD/BLOCK. Nhóm cần chốt retry/manual fallback trước run thật.

## 4. Khả năng tái sử dụng và phần phải bổ sung

| Đã có và có thể tái sử dụng | Phải bổ sung / kiểm chứng |
|---|---|
| Source preflight, lexical runtime và real pilot 100 queries/4.801 pairs | Chốt scope annotation pool và mẫu cho Agent pilot |
| Source-backed evidence, grouping và development reservations | Tool adapter chỉ đọc, payload allowlist, proposal contract và independent validator |
| Review store initial/correction/replay và calibration metrics cho blind mode | Assisted packet/submission/history với proposal hash và exposure; không gọi agreement có hỗ trợ là blind agreement |
| Bộ 50 cặp development, 80 displayed records | Protocol và gói assisted phiên bản mới nếu dùng lại cùng sample; không sửa release/approval cũ |
| Form blind review hiện có | Form assisted hiển thị proposal/evidence và thu quyết định explicit của hai người |
| Gold release typed contract | Adjudication, semantic QA, publisher/loader và matcher adapter runtime |

`ReviewPacket.v1` hiện chỉ nhận `review_mode=blind_reference`; không chèn proposal vào schema này hoặc chỉ đổi Literal để lách semantics. Assisted review cần contract/version riêng hoặc thay đổi version được review với regression tests giữ nguyên blind mode. Existing store chưa được coi hỗ trợ assisted lineage chỉ vì nhận được một human label.

## 5. Điều kiện cần chốt trước Agent run thật

1. **Provider/model:** local hay API, tên model/revision, phương thức truy cập và máy chạy. Quyết định đổi workflow chưa xác định model hoặc provider cụ thể.
2. **Quyền dữ liệu:** chính xác trường nào được đọc/gửi, scope nguồn, ai xác nhận quyền với provider đã chọn và retention. Không tự suy quyền gửi business data ra ngoài từ việc yêu cầu có Agent.
3. **Agent behavior và budget:** tool allowlist chỉ đọc, max steps/tool calls/tokens/retries/timeout/cost; semantic unknown khác execution failure; fallback nào được phép.
4. **Protocol human:** guideline phù hợp, phạm vi calibration assisted, số người và thời gian review, cách xử lý bất đồng, QA và release authority. Approval calibration blind cũ không bị viết lại để mang nghĩa mới.
5. **Mục tiêu đánh giá:** tạo human-reviewed dataset, đánh giá chất lượng riêng của Agent, hay cả hai. Các claim khác nhau cần evidence khác nhau.

Code/tests dùng fabricated fixtures có thể được triển khai trước các lựa chọn provider và quyền run thật. Không cần gọi model hoặc tạo nhãn nghiệp vụ để hoàn tất phần hợp đồng/controller giả lập.

## 6. Đánh giá phải nói đúng

Sơn và Long xem proposal rồi review tạo **human-reviewed assisted labels**. Hai người cùng thấy một proposal có thể cùng chịu ảnh hưởng của nó; agreement giữa họ không tự chứng minh Agent đúng. Cần lưu exposure để hiểu kết quả và công sửa nhãn.

Nếu muốn báo precision/recall/F1 của Agent một cách độc lập, nhóm cần quyết định bộ tham chiếu được tạo/audit độc lập với proposal đang đánh giá. Tách reference/control là quyết định thí nghiệm còn mở; không tự thêm một đợt blind review cho Sơn/Long mà gọi đó là yêu cầu họ đã duyệt. Khi chưa có reference phù hợp, chỉ báo quy mô, failures/unknown, human edits/disagreements, thời gian và chi phí đo được, không claim accuracy của Agent từ chính nhãn assisted đó.

Held-out labels không được dùng chọn prompt/rule/model/router/threshold. Nếu sau này chạy Agent cố định trên held-out để đánh giá, input chỉ gồm evidence được phép; gold labels không là tool evidence. Calibration vẫn thuộc development; giữ reservations khi đổi sample frame.

## 7. Trạng thái triển khai tại quyết định

- **Có:** raw/source/lexical pilot, evidence, sampler, hai packet blind và review store. Kiểm gần nhất: 2 packets/50 tasks/0 submissions/0 revisions.
- **Chưa có:** Agent labeling runtime/provider calls/proposals thật, assisted form/contracts/import lineage, adjudication/gold publisher/loader và gold thật.
- **Không thay đổi:** raw, candidate outputs, calibration release/ZIP, guideline và scoped approval đã pin. Không có nhãn nào được tạo chỉ bằng việc đổi flow.
- **Báo cáo/slide:** mốc 26/10 là lịch sử; khi trình bày slide 07/10/14/15/16 cần nói luồng mới Agent-first là thay đổi ngày 27/10, chưa là implementation đã hoàn tất.

Checklist cập nhật ở đầu `nhatky/CHECKLIST.md`; chi tiết cascade cũ tại `candidate-to-gold-flow.md` và `agent-assisted-labeling-plan.md` được giữ để truy lịch sử.
