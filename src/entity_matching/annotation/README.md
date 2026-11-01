# Annotation hiện hành

- `labeling_decision_*`: quyết định V5, policy/source checks, export/review.
- `labeling_job_*`: jobconfigv2, preflight, global budget, resume và handoff/import.
- `labeling_runtime.py`, `labeling_parallel.py`, `labeling_observability.py`: call
  ledger và thực thi V5; `model_provider.py` chỉ giữ HH Tech adapter.
- `labeling_contracts.py`, `labeling_review.py`: chỉ nhận labeler/result/reviewV5.
  `labeling_pipeline.py` là helper hiện hành để kiểm một batch V5, không CLI chạy cũ.
- `review_ui.py`, `review_form.py`, `review_session.py`, `review_store.py`: UI V5,
  blind reference và human revision/timing. Không tự approve gold.
- `audit_scope.py`, `audit_profiles.py`, `train_audit.py`: feature/strata audit;
  không có Agent patch/gate hoặc quyết định match của pipeline cũ.
- Contracts, evidence, extraction, handoff/workset/sampling/reference/calibration:
  giữ identity/scope/hash/provenance và QA của hệ thống hiện tại.

Không còn legacy runtime/config/CLI; không import source V1–V4. Version của batch,
raw/evidence và human schemas độc lập, không phải phiên bản chạy model. Dữ liệu và
kết quả không đặt trong source tree. Code đổi cần continuation có snapshot pin;
không repin job đã có phí. Các gói review V5 hiện tại được giữ nguyên.
