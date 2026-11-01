# Bản đồ repository — 01/11/2026, K46

| Vị trí | Nội dung | Giữ ngoài Git |
|---|---|---|
| `src/entity_matching/ingestion/` | Source contract, identity/scope, read-only preflight | Raw doanh nghiệp |
| `src/entity_matching/catalog/` | Catalog ingestion/snapshot/candidate baseline | Snapshot và source catalog |
| `src/entity_matching/lexical/` | BM25/RRF, expansion và report | Index/candidate artifacts |
| `src/entity_matching/annotation/` | V5/10k, contracts, evidence, review, QA | Ledger/nhãn/proposal người và máy |
| `src/entity_matching/annotation/legacy/` | Compatibility và thí nghiệm V1–V4 | Output cũ có source thật |
| `configs/annotation/` | Active launch, template V5/v2, policy và planning | Key, generated run config/results |
| `configs/annotation/legacy/` | Recipes/index/template cũ vẫn có consumers | Checkpoint của thí nghiệm |
| `tests/` | Regression và fabricated fixtures, JS harness | Không copy raw vào fixtures |
| `ui/` | Data/pair browsers và static flow/demo, vẫn có route/tests | Browser-local decisions không tự thành gold |
| `docs/` | Hướng dẫn hiện hành và nghiên cứu; `archive/experiments/` chứa 17 bản thí nghiệm cũ | Word/PDF/export lớn ở artifacts |
| `nhatky/` | Checklist/research tracked; nhật ký ngày local ignored | Nhật ký ngày và số đo private |
| `data/`, `artifacts/`, `models/`, `.env` | Dữ liệu và đầu ra local | Toàn bộ |

Luồng 10k: raw catalog → lexical candidates → workset train đã khóa → V5 labeler
→ source/contract checks → review của Sơn/Long → adjudication/QA/release còn riêng.
Đây chưa phải invoice→catalog và chưa có reranker hoặc Agent trong run10k.

K45 đã gỡ 8 launcher/index/utility hết hiệu lực. K46 tổ chức lại module/config có
consumers; không xóa tests rồi coi là giảm lỗi. Không xóa dữ liệu trả phí, không
đổi source hoặc label để làm đẹp cấu trúc. Các module common còn import legacy
được giữ rõ để đọc schema cũ; không tuyên bố hai phần đã hoàn toàn độc lập.

Đổi source/layout làm implementation pin khác. Continuation `annotation-layout.v1`
chỉ chấp nhận parent job config v2, kiểm snapshot/ledger/frame và giữ config nguyên
vẹn. Root/manifest mới, parent bất biến; review origin và ancestor chain được giữ
để submission/backup cũ vẫn tương thích. Không repin manifest cũ hoặc gọi API để
tái tạo nhãn trong việc dọn repo.

Xem [vận hành 10k](labeling-provider-resilience.md), [review/import](review-v5-operator-guide.md),
[checklist](../nhatky/CHECKLIST_HE_THONG_GAN_NHAN_10K.md).
