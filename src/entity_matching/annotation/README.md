# Annotation: luồng hiện hành và compatibility

Luồng 10k hiện tại là **V5 labeler-only**. Entry point CLI nằm trong
`labeling_job_commands.py`; thao tác từ repo root bằng `scripts/Run-Labeling10k.ps1`.

| Nhóm | Module | Vai trò |
|---|---|---|
| Job 10k | `labeling_job_*` | Prepare, pin, ledger, budget, batch, resume, review/import và continuation |
| Judgment V5 | `labeling_decision_*` | Policy, source binding, output 3 nhãn, verification, export/review |
| Execution dùng chung | `labeling_runtime.py`, `labeling_parallel.py`, `labeling_observability.py`, `model_provider.py` | Call ledger, dispatch, scheduler, diagnostics/timing và provider |
| Evidence và contracts | `contracts.py`, `evidence_*`, `attribute_tools.py`, `labeling_contracts.py`, `labeling_profiles.py`, `assisted_contracts.py` | ID/scope/hash, extraction, validation, common serializers và profile |
| Dữ liệu và QA | `handoff.py`, `workset.py`, `sampling.py`, `reserved_sampling.py`, `calibration*`, `reference_*`, `train_audit.py`, `pool_profile.py`, `expansion_commands.py` | Chuẩn bị pool/split/reference/audit; không tự chứng nhận nhãn đúng |
| Review dùng chung | `assisted_form.py`, `review_*`, `labeling_review.py` | Form, session, draft, revision store và đọc packet nhiều phiên bản |
| Compatibility | `legacy/` | Assisted prototype, runtime/contracts V1–V4, optimized40, demo và upgrade lịch sử |

`labeling_pipeline.py` và `labeling_contracts.py` là cầu nối nhiều phiên bản.
Các common loaders vẫn import decoder trong `legacy/` để đọc kết quả cũ; không
coi việc có import là Agent được bật trong V5. Không copy contract cũ ra bản mới.

K46 chuyển module sang namespace `entity_matching.annotation.legacy`. Import và
monkeypatch của code/tests đã cập nhật, không để shim trùng chức năng ở root.
Các CLI thử nghiệm cũ vẫn đăng ký để tái lập có kiểm soát; không dùng để resume10k.

Implementation hash bao gồm mọi Python module trong cây annotation cùng relative
path. Đổi layout/code phải tạo continuation có snapshot pin; không sửa manifest
đã có chi phí. Layout continuation giữ nguyên config/policy/frame/calls/results và
review origin gốc, không được dùng để nới cap hoặc đổi model. Test bằng fixture
kiểm submission trước migration vẫn import/replay được sau nhiều đời continuation.

Không đặt raw data, ledger, output model hoặc gói review trong source tree.
