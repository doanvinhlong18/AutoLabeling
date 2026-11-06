# Repository chỉ giữ luồng hiện tại

| Thư mục | Vai trò |
|---|---|
| `src/entity_matching/annotation/` | V5 labeler, jobv2, ledger/resume, review, reference/audit |
| `src/entity_matching/catalog/` | Catalog snapshot và source preflight |
| `src/entity_matching/lexical/` | BM25/RRF, expansion, report |
| `src/entity_matching/ingestion/` | Source contract, identity/scope |
| configs/annotation/ | Cấu hình, mẫu và policy hiện hành |
| scripts/ | Lệnh vận hành các đợt gán nhãn, gồm DeepSeek 10k và 20k |
| `.local-tests/` | Bộ kiểm thử và fixture giả lưu local, bỏ qua trong Git |
| `ui/` | Browser dữ liệu/pairs và flow tĩnh |
| `docs/`, `nhatky/` | Hướng dẫn hiện hành, nguồn nghiên cứu, checklist và nhật ký |
| `data/`, `artifacts/`, `models/`, `.env` | Dữ liệu private, không vào Git |

Không còn `annotation/legacy/` hoặc `configs/annotation/legacy/`, prototype assisted,
optimized40 hay parser/runtime labelerV1–V4. Không có shim alias để chạy lại bản cũ.
`review_ui.py` chỉ là presentation của V5; `audit_scope.py`/`audit_profiles.py` chỉ
lập tầng audit, không tự đổi nhãn hoặc cấp quyền Agent.

Luồng được giữ: immutable catalog→BM25/RRF→workset train đã khóa→Sonnet V5→source
checks→Sơn/Long duyệt→adjudication/QA. Agent/reranker chưa chạy. Dữ liệu hiện tại
không phải invoice→catalog.9.991kết quả máy chưa tự thành10k gold.

Hướng dẫn: [vận hành](labeling-job-coordinator.md), [review](review-v5-operator-guide.md),
[checklist](../nhatky/CHECKLIST_HE_THONG_GAN_NHAN_10K.md). Quá trình/phiên bản cũ
truy bằng nhật ký ngày và Git, không giữ thêm bản code chạy trong worktree.
