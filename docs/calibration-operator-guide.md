# Calibration 50 cặp — hướng dẫn Sơn và Long

**Lưu ý thay đổi 27/10:** Sơn làm rõ LLM gán nhãn trước → Agent review/hỗ trợ ca khó → hai người duyệt cuối (đã ngừng hỗ trợ; xem nhật ký/Git). Gói dưới đây vẫn là **blind calibration v1 ngày26/10**, không hiển thị kết quả LLM/Agent, chưa thực hiện luồng assisted mới. Giữ release/approval; cần protocol/contracts/form mới, không ghi nhãn model vào packet cũ.

**Prototype mới đã có:** prepare-assisted/run-assisted và form riêng (đã ngừng hỗ trợ; xem nhật ký/Git) đã kiểm trên fixtures. Tái sử dụng50cặp thật cần approval assisted/payload/model/budget mới và model run thật trước khi Sơn/Long review sau máy; không sửa packet/approval blind bên dưới.

Ngày 26/10/2026. Sơn đã duyệt guideline SKU/unknown và calibration **development-only**; approval lưu trong `configs/annotation/calibration_development_v1.json`, pin chính xác guideline/source/run hashes. Pool500, class floors, final audit và release authority vẫn chờ chốt. Global retrieval domain policy giữ provisional; không suy approval này thành quyền phát hành gold.

## Trạng thái bàn giao

| Mục | Kết quả |
|---|---|
| Packet release | `data/annotation/calibration-v1`, complete |
| Sample | 50 pairs, 12 rank/unit strata, 4–5 pairs mỗi stratum |
| Reviewers | Sơn=`reviewer-01`, Long=`reviewer-02`; cùng tasks, thứ tự riêng |
| Development reservation | 1.715 records trong29 connected components của pilot |
| Mutable review store | `data/annotation/calibration-v1-review-store`, tách khỏi packet release |
| Store lúc bàn giao | 2 packets / 50 tasks / 0 submissions / 0 revisions |
| Gold / label quality | Chưa có human judgments, chưa là gold; quality NOT_EVALUATED |

Reservation bao phủ toàn component được chạm bởi sample, không chỉ100 endpoints tối đa. Khi tạo frame/split mới phải propagate các reservations qua grouping mới; nếu không giữ được disjointness thì HOLD, không cắt/shrink group hoặc đưa calibration records sang held-out. Component là heuristic, không tự chứng minh true goods identity.

## Hai người bắt đầu review

1. Sơn dùng `data/annotation/calibration-v1/reviewer-01/review.html` hoặc ZIP `data/annotation/calibration-handoff-v1/reviewer-01.zip`.
2. Long nhận riêng ZIP `data/annotation/calibration-handoff-v1/reviewer-02.zip`; giải nén đủ files, dùng `review.html` của gói được giao. **Chưa có gói nào được agent gửi ra ngoài.** Không gửi toàn coordinator store hoặc packet người khác.
3. Đọc guideline trong gói, mỗi người ghi initial judgments riêng trước khi trao đổi. Form không có score/proposal/label người kia, không default nhãn.
4. Chọn match/non_match/unknown từ observed evidence. Unknown phải chọn reason; untrusted/missing unit không mang raw value. Form gắn evidence refs tương ứng, không tự chứng minh quyết định đúng.
5. Có thể lưu partial JSON, hoặc hoàn tất50 rồi tải JSON. Draft lưu theo packet trong browser; unchanged export giữ timestamp để exact replay không tạo duplicate. File tải về không tự được import hoặc gửi đi.
6. Đo thời gian review riêng, trừ thời gian nghỉ, ghi cùng kết quả. Form/import timestamps không là human effort; báo cáo hiện ghi NOT_RECORDED.

ZIP mỗi người gồm4 files nguồn và `CHECKSUMS.json`, chỉ chứa packet/evidence/form/guideline của người được giao. Raw names nằm trong private artifact này, không Git. Nếu cần kiểm nhận gói, coordinator đối chiếu ZIP/file hashes từ nguồn tin cậy; checksums bên trong cùng ZIP không là chữ ký độc lập.

UI được kiểm bằng fabricated data qua HTTP localhost và Node. In-app browser từ chối `file://`; không bypass policy hoặc tuyên bố direct-file mode đã được kiểm ở đó. Gói HTML offline không gọi network; local draft còn phụ thuộc browser/storage permissions tại máy reviewer. Nếu browser không giữ draft, tải JSON trước khi đóng. Ảnh QA trong `artifacts/calibration-review-preview.png` dùng dữ liệu giả, không phải50 cặp thật.

## Coordinator kiểm và import

Đã kiểm byte hashes, source-backed names/trusted unit/evidence/record reservations, đối chiếu cùng task set của hai reviewers và khởi tạo store trống. Manifest tin cậy của release:

```text
e0811c63d1de34a1366ade6212ef25cfce7d46619647162ed7bec1057c14e3ff
```

```powershell
uv run --locked emlab inspect-calibration --release-dir data/annotation/calibration-v1 --expected-manifest e0811c63d1de34a1366ade6212ef25cfce7d46619647162ed7bec1057c14e3ff
uv run --locked emlab inspect-review-store --store-dir data/annotation/calibration-v1-review-store
```

Trước import, xác nhận file thực sự đến từ reviewer được giao qua kênh phù hợp. Reviewer ID trong JSON/CLI không tự là authentication. Coordinator dùng API `reviewer_checkpoint` lấy head IDs của đúng packet/reviewer, lưu `predecessors.json` có đúng các task trong submission; initial=null, correction=expected current revision ID. Xem [review-store API](annotation-review-store.md).

```powershell
uv run --locked emlab import-review-submission --store-dir data/annotation/calibration-v1-review-store --submission <submission.json> --previous <predecessors.json> --reviewer-id reviewer-01
uv run --locked emlab calibration-report --store-dir data/annotation/calibration-v1-review-store
```

Không lấy upload bất kỳ làm trusted packet, không default missing label/previous ID. Batch stale/invalid bị reject toàn bộ; correction tạo revision mới. Initial judgments không bị sửa để làm agreement tốt hơn. Store live là mutable workspace, phải giữ checkpoint hash tin cậy ngoài DB để kiểm rollback.

## Sau khi có đủ judgments

Chạy confusion3×3/raw agreement/kappa, review missing/unknown/disagreements; kappa có thể NOT_ESTIMABLE. Ghi class/resolved yield và actual timing rồi chốt batch/resource plan. Không suy accuracy từ agreement hoặc audit PASS từ schema.

Tiếp theo cần quyết định adjudication, full annotation pool, split/class floors và QA/auditor trước300 resolved labels/gold release. Không dùng calibration hoặc held-out labels để hợp thức hóa thresholds/rules rồi tự gọi independent audited gold.
