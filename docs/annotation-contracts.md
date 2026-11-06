# Annotation contracts v1 — nền tảng human-only

**Làm rõ workflow 27/10:** LLM annotator → Agent reviewer/hỗ trợ ca khó → Sơn và Long duyệt cuối (đã ngừng hỗ trợ; xem nhật ký/Git) cần initial proposal, Agent review và assisted human lineage riêng. Contracts v1 bên dưới vẫn blind-reference, không đổi semantics và chưa nhận output máy/exposure.

**Đã triển khai riêng:** `assisted_contracts.py` định nghĩa inputs/proposals/actions/results/assisted packets/submissions với exposure binding; xem nghiệm thu assisted (đã ngừng hỗ trợ; xem nhật ký/Git). Không thay các schemas blind v1 hoặc coi comparator mới là append-only assisted importer/gold runtime.

**Cập nhật triển khai:** contracts giữ nguyên. [Sampling planner](annotation-sampling.md), [review store/calibration](annotation-review-store.md) và [packet/evidence/form calibration](calibration-operator-guide.md) được thêm ở các bước riêng. Mô tả runtime chưa có của mốc A04 bên dưới là lịch sử; adjudication và gold publisher/loader vẫn chưa có. Scope/task hiện đã chọn theo ủy quyền, guideline chỉ mới approved cho calibration development.

Ngày 26/10/2026. Phạm vi triển khai A04: **typed contracts và pure validation trên references**, không có file/DB importer, catalog lookup, task assignment service, annotation UI, provider hoặc gold exporter runtime.

Module: `entity_matching.annotation.contracts`. Tests dùng references và approvals giả trong `.local-tests/annotation_fixtures.py`; không có nhãn hay approval nghiệp vụ thật được tạo trong bước này.

## 1. Phạm vi contract

Contract v1 chỉ nhận `identity_matching`, `cross_company`, cặp `unordered` đã sắp theo entity ID. Đây là phạm vi tương thích candidate hiện tại, **chưa là xác nhận D4/thesis matcher chính thức có cùng task**. Nếu nhóm chọn invoice→catalog hoặc business mapping có hướng, phải review contract/version phù hợp trước khi dùng data thật, không đổi input cho vừa schema này.

Candidate v0 vẫn giữ nguyên schema và `label=null`. DevelopmentGold lexical vẫn purpose development; các types mới không thay hoặc mở rộng nó để dùng cho train/test.

## 2. Các envelope

| Model / schema | Vai trò | Ràng buộc chính |
|---|---|---|
| `AnnotationContext` | Nguồn, retrieval, policy/protocol, task và purpose | Catalog source snapshot khác candidate snapshot; scope/direction/purpose bắt buộc; policy provisional bị từ chối; hai policy versions khác nhau cần compatibility reference |
| `PairReference` | References hai records của một candidate pair | Không self/same-company, order ổn định, scope/record hashes rõ |
| `EvidenceReference` / `ReviewTask` | Evidence refs cho task | Chỉ name/trusted-unit fields của hai records, đúng record hashes, ID không trùng; mỗi phía có observed name evidence |
| `ReviewPacket` / `annotation_packet.v1` | Packet một purpose cho một reviewer | Blind reference, không model proposal/true-label fields; tasks và unordered pairs duy nhất, retrieval lineage khớp context, record refs nhất quán |
| `HumanJudgment` | Quyết định người review | `match/non_match/unknown` bắt buộc, reason codes theo nhãn, cited evidence IDs rõ; không default nhãn |
| `ReviewSubmission` / `annotation_submission.v1` | Batch judgments trả về | Packet ID/hash, reviewer, timestamp có timezone; không lặp task. Cho phép subset để resume, tasks chưa nộp vẫn pending |
| `ReviewRevision` / `annotation_revision.v1` | Reference lưu history ban đầu/correction | Initial không predecessor; correction cần previous revision khác chính nó, packet/context/pair/submission hashes và judgment giữ rõ |
| `GoldReleaseManifest` / `annotation_gold_release.v1` | Declaration cho release tương lai | Purpose theo context, resolved=match+non_match, unknown count riêng, ít nhất một resolved pair; đủ artifact roles, confined relative paths và QA reference |

Release roles bắt buộc: `judgments`, `unresolved`, `review_revisions`, `split_assignments`, `quality_report`. Paths tách khỏi roles; chưa bắt consumer dùng một tên file cụ thể. Reject absolute/traversal, silent path normalization, `.partial` folders, control characters, Windows reserved device names và path collisions không phân biệt hoa/thường.

**Revision hiện hỗ trợ initial/correction.** Runtime adjudication cần contract/store consistency và kiểm hai judgments/reviewers thực sự độc lập ở bước B4; v1 này chưa tạo hoặc xác minh adjudication history. Có một manifest valid không chứng minh đã có QA, artifacts thật hoặc gold đủ điều kiện publish.

## 3. API dùng ở boundary

```python
from entity_matching.annotation.contracts import (
    AnnotationContractError,
    ReviewPacket,
    ReviewSubmission,
    parse_contract,
    validate_submission,
)

# packet_bytes phải đến từ packet store/manifest tin cậy, không lấy tùy ý từ submitter.
packet = parse_contract(packet_bytes, ReviewPacket)
submission = parse_contract(submission_bytes, ReviewSubmission)
try:
    validate_submission(packet, submission)
except AnnotationContractError:
    # Chỉ log generic reason phù hợp; không log raw input/model repr/exception context.
    raise
```

`parse_contract` đọc bytes trong memory, trả lỗi tổng quát và suppress exception chaining. Không log raw Pydantic `errors()`/repr/traceback có input. `hide_input_in_errors` không bảo đảm mọi diagnostic object của Pydantic đều không giữ input.

`contract_sha256` hash canonical JSON của model. Hash phục vụ tamper/lineage check, **không là chữ ký hoặc bằng chứng người duyệt có thẩm quyền**. `frozen=True` chặn top-level assignment của types mới, không thay access control, immutable artifact storage hoặc revalidation dữ liệu khi đọc lại.

`validate_submission` không I/O: kiểm packet ID/hash, assigned reviewer/time, task membership, cited evidence của đúng task, observed names hai phía. Match/non_match không được cite untrusted/missing evidence; unknown được giữ riêng. Semantic evidence sufficiency theo policy vẫn do human và runtime QA quyết định.

## 4. Những kiểm tra còn phải làm khi có runtime

- Xác minh record/evidence tồn tại trong catalog đã khóa, field/span/value và scope/hash đúng nguồn; context/policy compatibility approvals có thật và đúng authority.
- Kiểm assignment/auth, packet manifest tin cậy, purpose/ACL/held-out separation và completeness của review sample.
- Single-writer importer: append-only events, duplicate replay/concurrent/stale submission conflict, timestamps/history/pair linkage; revision typed không tự thực hiện lưu trữ.
- Adjudication/reference independence, policy/guideline quality, audit thật và split leakage checks.
- Exporter/loader kiểm artifact contents/digests/counts/path confinement thực, `.partial` publication, resume, immutable release và consumer pinning.
- CSV/spreadsheet evidence view chưa có ở đây; phải xử lý formula-like data an toàn khi triển khai B3.

## 5. Kiểm chứng

- 85 fabricated tests: schema strictness, missing scope/identity, wrong task/purpose, provisional policy, compatibility binding, duplicate pairs/tasks, record/evidence drift, blind packet fields, assignment/digest tamper, partial submission, unknown, revision history, artifact path/count/role và sanitized boundary errors.
- Full suite sau thêm contracts: 491 passed, 1 Windows symlink skip; exact symlink test đã PASS riêng trên Linux với cùng module/test hashes, không thay skip guard.
- Tests structural không chứng minh semantic correctness, independent human review hoặc real-data gold quality. Không raw/business artifacts/model calls ở bước này.

Liên quan: guideline nháp (đã ngừng hỗ trợ; xem nhật ký/Git), experiment contract nháp (đã ngừng hỗ trợ; xem nhật ký/Git), candidate→gold (đã ngừng hỗ trợ; xem nhật ký/Git), [lexical v2](lexical-v2-implementation-plan.md).
