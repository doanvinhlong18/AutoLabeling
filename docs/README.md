# Hướng dẫn hiện hành

- [Bản đồ repository](repository-layout.md).
- [Pool hai chiều và gán nhãn catalog 5 + NONE](catalog-choice-labeling.md).
- [Hợp đồng bàn giao query–catalog](catalog-query-labeling-protocol-2026-11-17.md).
- [Vận hành job10k](labeling-job-coordinator.md).
- [Review/import V5](review-v5-operator-guide.md).
- [Contract quyết định V5](decision-first-contract.md).
- [Guideline hàng hóa](material-goods-guideline-v0.md).
- [Evidence contracts](evidence-annotation-contracts.md).
- [Công cụ thuộc tính xác định](deterministic-attribute-tools.md).
- [Pool mở rộng30k](expanded-pool-30k.md).
- [Workset/split](workset-10k.md).
- [Reference mù](blind-reference-planning.md).
- [Review store](annotation-review-store.md).
- [Nghiên cứu áp dụng](research-annotation-policy.md).
- [API gateway](hhtech-setup.md).
- [Checklist](../nhatky/CHECKLIST_HE_THONG_GAN_NHAN_10K.md).
- [Nguồn nghiên cứu chi tiết](../nhatky/THAM_KHAO_NGHIEN_CUU_GAN_NHAN.md).

Báo cáo từng lần chạy, ảnh QA, số liệu nghiệm thu và nhật ký kiểm thử chỉ lưu local
trong `artifacts/`, `.local-reports/` hoặc nhật ký ngày đã ignore. Bốn báo cáo cũ
`catalog-baseline-artifacts.md`, `catalog-baseline-results.md`,
`candidate-pool-readiness.md`, `lexical-report-integration.md` cũng chỉ giữ local.
Contract, policy, cấu hình và hướng dẫn vận hành vẫn được version trong Git.
Xem lịch sử Git để truy các quyết định trước. Không dùng nhãn/reference từ
held-out để chọn prompt, rule hoặc threshold.
