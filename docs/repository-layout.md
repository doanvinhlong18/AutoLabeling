# Repository chỉ giữ luồng hiện tại

| Thư mục | Vai trò |
|---|---|
| `src/entity_matching/annotation/` | V5 labeler, catalog-choice, pool hai chiều, hard5, ledger/resume, hợp nhất, review/reference |
| `src/entity_matching/catalog/` | Catalog snapshot và source preflight |
| `src/entity_matching/lexical/` | BM25/RRF, expansion, report |
| `src/entity_matching/semantic/` | Model, ANN index và truy hồi semantic; dùng nhóm dependency `semantic` |
| `src/entity_matching/ingestion/` | Source contract, identity/scope |
| configs/annotation/ | Cấu hình, mẫu và policy hiện hành |
| scripts/ | Lệnh tạo pool, gán nhãn/retry/hợp nhất và các đợt DeepSeek trước |
| `.local-tests/` | Bộ kiểm thử và fixture giả lưu local, bỏ qua trong Git |
| `ui/` | Browser dữ liệu/pairs và flow tĩnh |
| `docs/`, hai tài liệu `nhatky/` được cho phép | Hướng dẫn, nguồn nghiên cứu và checklist |
| `.local-reports/`, nhật ký ngày trong `nhatky/` | Báo cáo, kiểm kê và lịch sử kiểm thử local, bỏ qua trong Git |
| `data/`, `artifacts/`, `models/`, `.env` | Dữ liệu private, không vào Git |

Không còn `annotation/legacy/` hoặc `configs/annotation/legacy/`, prototype assisted,
optimized40 hay parser/runtime labelerV1–V4. Không có shim alias để chạy lại bản cũ.
`review_ui.py` chỉ là presentation của V5; `audit_scope.py`/`audit_profiles.py` chỉ
lập tầng audit, không tự đổi nhãn hoặc cấp quyền Agent.

Luồng catalog-choice: đại diện Long bàn giao → toàn bộ chiều danh mục sang raw →
raw sang danh mục → pool chưa nhãn → chọn query → teacher → kiểm bằng chứng →
retry có ngân sách riêng → hợp nhất. Luồng V5 chấm cặp và duyệt người được giữ
riêng. Nhãn máy hợp lệ kỹ thuật vẫn cần người kiểm và QA trước khi gọi là gold.
Dữ liệu hiện tại không phải invoice→catalog.

Hướng dẫn: [vận hành](labeling-job-coordinator.md), [review](review-v5-operator-guide.md),
[checklist](../nhatky/CHECKLIST_HE_THONG_GAN_NHAN_10K.md). Quá trình/phiên bản cũ
truy bằng nhật ký ngày và Git, không giữ thêm bản code chạy trong worktree.
