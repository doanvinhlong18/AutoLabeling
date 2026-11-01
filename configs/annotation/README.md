# Cấu hình annotation

| Nhóm | File | Cách dùng |
|---|---|---|
| Job đang vận hành | `labeling_job_active.v1.json` | Root + manifest pin hiện hành; script10k đọc file này |
| Template mới | `sonnet_labeler_job10k.v2.json`, `sonnet_labeler_only.v5.json` | Chỉ để prepare job mới; không ghi đè config của job đã có ledger |
| Policy/evidence | `decision_policy.v2.json`, `attribute_rules.v1.json`, `identity_profiles*.json` | Nội dung versioned, được source/config hash kiểm tra |
| Protocol/QA/planning | `gold_10k_protocol.draft.json`, `completion_gates*.json`, `calibration_development_v1.json`, `blind_reference_300.draft.json`, `train_audit_300.v1.json` | Draft không đồng nghĩa đã duyệt hoặc gate đã đạt |
| Sampling/workset | `*sampling*.json`, `workset*.json` | Frame/selection/split có provenance; không dùng held-out để tuning |
| Thí nghiệm cũ | `legacy/` | 16 recipes/index/policy/template cũ; common compatibility code còn dùng một phần |

Template job v2 dùng 2 workers và provider isolation/circuit breaker. Manifest của
job đang chạy mới là nguồn cấu hình thực, không suy từ filename/template. Chuyển
layout ở K46 không thay model, labeler policy, ngân sách hoặc bật Agent.

Không ghi API key, raw record hoặc generated manifest kết quả vào config tracked.
