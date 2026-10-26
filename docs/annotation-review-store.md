# Review store và calibration cho hai reviewer

Modules `annotation.review_store` và `annotation.calibration` triển khai phần import/history của B4 và phép đo agreement của B4a. Đã kiểm bằng fabricated fixtures; chưa có business labels, adjudication hoặc gold release. Không thay B1 approval, B2 pool hay B3 packet/evidence exporter.

## Vận hành và trust boundary

Store là workspace mutable của coordinator, tách khỏi raw/published retrieval outputs. Mỗi store pin một `AnnotationContext`/purpose và hai reviewer IDs khác nhau. Tạo ở path mới qua staging `.partial`; không overwrite, nhận partial hoặc tự tạo lại database bị mất khi inspect/import.

Coordinator phải xác minh policy approval thật, nguồn/scope/hash/evidence và quyền purpose trước khi đăng ký packet. `provisional=true` bị schema từ chối; strings `approved_by`/reference hợp lệ không tự chứng minh authority. Store hiện chưa thay source-backed packet builder/loader của B3.

`expected_packet_sha256` là **canonical packet hash** `contract_sha256(packet)` từ registry tin cậy sau khi đã kiểm file bytes/source. Không nhầm với SHA-256 của file JSON định dạng tùy ý, không dùng expected hash do submitter tự khai. `assigned_reviewer_id`/CLI `--reviewer-id` là assertion của coordinator tin cậy, **không là đăng nhập hoặc bằng chứng người thật đã review**. Không expose CLI như endpoint công khai nhận identity tự khai.

Storage cần quyền filesystem phù hợp; held-out cần ACL/process riêng. Tên purpose không thay access control. Parent directory phải tồn tại và được phép dùng.

```python
from pathlib import Path
from entity_matching.annotation.review_store import (
    create_review_store,
    register_review_packet,
    reviewer_checkpoint,
    import_review_submission,
    inspect_review_store,
)

# context, packet, trusted_packet_hash đã được coordinator kiểm từ nguồn tin cậy.
store = Path("data/annotation/reviews/development-v1")
create_review_store(store, context, ("reviewer-a", "reviewer-b"))
register_review_packet(
    store,
    packet,
    assigned_reviewer_id="reviewer-a",
    expected_packet_sha256=trusted_packet_hash,
)
checkpoint = reviewer_checkpoint(
    store,
    assigned_reviewer_id="reviewer-a",
    expected_packet_sha256=trusted_packet_hash,
)
result = import_review_submission(
    store,
    submission,
    assigned_reviewer_id="reviewer-a",
    expected_previous={item.task_id: checkpoint[item.task_id] for item in submission.judgments},
)
inspect_review_store(store, expected_head_sha256=result["head_sha256"])
```

## Import/history đã triển khai

- Kiểm context, packet hash, assignment, task/pair identity, scope/record hash xuyên packets, evidence refs, explicit labels/reasons và aware timestamps.
- Một `BEGIN IMMEDIATE` transaction cho cả batch. Writer khác bị từ chối khi đang có writer; batch lỗi một judgment/predecessor bị rollback toàn bộ.
- First judgment là `initial`; correction trỏ đúng head revision của chính reviewer/task. Stale/conflicting submissions bị từ chối. Correction tạo event mới, không cập nhật/xóa initial.
- Canonical submission hash phục vụ replay: payload đã nhận trả `replayed`, không tăng revisions hoặc đưa head về nhãn cũ sau correction. Payload khác không được xem như replay chỉ vì cùng pair/label.
- Event sequence liên tục/chained SHA-256; nội dung revision/submission/packet và task/head indices được kiểm trước/sau write. Inspection dùng một SQLite read transaction để không trộn snapshots khi có writer.
- `reviewer_checkpoint` chỉ trả predecessor IDs thuộc packet/reviewer được giao, không trả judgment người kia; checkpoint lưu restricted, không public log.
- Process interruption trước commit và retry/replay sau SQLite recovery đã được test bằng subprocess thoát đột ngột.

Coordinator cần lưu `head_sha256` ở checkpoint tin cậy ngoài live DB, dùng `expected_head_sha256` khi kiểm rollback. Hash chain phát hiện thay đổi không nhất quán; **không là chữ ký/immutable external ledger**. Người kiểm soát DB/metadata/checkpoint có thể viết lại lịch sử. Không pin external checkpoint thì coordinated rollback về trạng thái cũ hợp lệ không tự bị phát hiện.

## CLI chỉ xuất counts/hashes

```powershell
uv run --locked emlab inspect-review-store --store-dir <restricted-store>
uv run --locked emlab import-review-submission --store-dir <restricted-store> --submission <submission.json> --previous <predecessors.json> --reviewer-id <assigned-reviewer>
uv run --locked emlab calibration-report --store-dir <development-store>
```

`predecessors.json` có đúng các task trong submission: `null` cho initial hoặc revision ID cho correction; không tự default khi file/key thiếu. Exit 1 trả lỗi tổng quát, không raw Pydantic/database exception hoặc IDs nghiệp vụ. Không có CLI để submitter tự đăng ký packet, đổi reviewer/policy.

## Calibration

- Chỉ purpose development; train/held-out bị từ chối **trước khi đọc labels cho calibration**.
- Dùng initial judgments, không latest corrections để làm agreement đẹp hơn. Missing khác unknown; ma trận 3×3 giữ match/non_match/unknown.
- Raw agreement và unweighted Cohen's kappa trên tasks đủ hai judgments. Tính rational rồi chuyển float; zero paired tasks/degenerate marginals: kappa `null`, `NOT_ESTIMABLE` kèm reason, không giả 0/1. Giữ kappa âm.
- `reviewer_timing=NOT_RECORDED`: timestamp packet/import không là thời gian đọc từng pair. Agreement không là accuracy, quality `NOT_EVALUATED`, release decision `NOT_MADE`.
- Chưa có adjudication/reference acceptance, gold export hoặc QA signoff. Hai reviewers cùng label không tự biến cặp thành gold.

## Kiểm chứng

46 fabricated tests: replay/corrections, rollback cả batch, caller/packet/task/evidence/context drift, metadata/event/index tamper, pinned checkpoint rollback detection, writer contention, process interruption/recovery và CLI privacy. Kappa đối chiếu tính tay: agreement 1/2, chance 1/3, kappa 1/4; có negative/constant/missing/unknown và correction không đổi initial report.

Mốc này: focused sampling/review/calibration 76 passed; full suite 623 passed, 1 Windows symlink skip; lint/format PASS. Exact security test bị skip có Linux evidence riêng; không suy các đường I/O mới đều đã kiểm symlink trên mọi host.
