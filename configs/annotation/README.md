# Cấu hình hiện hành

- `labeling_job_active.v1.json`: root/pin mà script10k sử dụng.
- `sonnet_labeler_job10k.v2.json`, `sonnet_labeler_only.v5.json`: templates prepare
  mới; không ghi đè config của job đã có ledger.
- `decision_policy.v2.json`, `attribute_rules.v1.json`: policy và source tools V5.
- `audit_scope.v1.json`, `identity_profiles*.json`: tầng audit, không label gates.
- Gold/reference/calibration/completion/workset/sampling JSON: planning/QA, draft
  không đồng nghĩa đã phê duyệt hoặc đã đạt chất lượng.

Không còn config DeepSeek/Ollama, optimized40 hoặc labelerV1–V4. Nhãn máy, human
và gold tách riêng. Không ghi key, raw row hoặc generated outputs vào config tracked.
