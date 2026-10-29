# Tích hợp phần báo cáo lexical của Long — G02c

## Quyết định sau kiểm tra lần hai

Tiếp tục dùng nền lexical của Long. Chọn lọc `report.py`, tests và hai lệnh
`report-lexical-run`/`watch-baseline` từ commit `22e7c43` (26/10/2026), không merge
đè nhánh annotation. Code Long độc lập đã chạy 436 tests pass, 1 Windows skip;
Ruff còn lỗi. Báo cáo hỗ trợ G02, không thay workflow LLM–Agent hoặc human gold.

Giữ nguyên BaselineConfig, pipeline và đường dẫn mặc định hiện có. Chưa lấy
`dataset_dir` hoặc progress callback từ Long: thêm trường config làm đổi
fingerprint/resume; hiện chưa cần thay contract để chạy báo cáo read-only.

## Các sửa đổi bắt buộc

- Schema mới `lexical_pilot_report.v2`: dùng directed rank của v0 để lọc prefix.
  Trường `v0_k_available` và `comparison_basis` phân biệt cùng K với baseline
  nông hơn. Baseline v0 chỉ hỗ trợ tối đa top-10; K20/K50 không được trình bày là
  so sánh cùng độ sâu. Overlap là Jaccard trên directed candidate sets theo query.
- Baseline được cung cấp phải đúng SourceSnapshotLock của lexical run; kiểm
  manifest, catalog/query selection, digest candidate pairs/config và contract
  pair, snapshot/policy, rank liên tục/unique. Sai nguồn hoặc file lỗi bị chặn;
  muốn báo v2-only thì bỏ hẳn `--snapshot-dir`.
- `watch-baseline` ưu tiên failure trước progress, thoát code 2 khi failed.
  Không hiển thị nội dung failure/raw rows. Đây là quan sát trạng thái file,
  không chứng nhận integrity hoặc matching quality của snapshot hoàn tất.
  Failure file có thể thuộc lượt cũ khi resume; monitor chưa xác định liveness
  của process hoặc quản lý vòng đời file failure, nên cần kiểm tra trạng thái run.
- Tách commands thành module riêng; giữ các lệnh annotation/HH Tech đang có.
  Thiếu gold hợp lệ, report vẫn xuất operational JSON và CLI thoát code 2.

## Kết quả read-only trên pilot hiện có

Artifact local: `artifacts/g02-lexical-comparison-2026-10-29/report.json`, kèm
manifest nguồn/output hash; không đưa business data/artifacts vào Git.

| Chỉ tiêu | Kết quả |
|---|---:|
| Pilot queries | 100 |
| Unique pairs v2 | 4.801 |
| Directed candidates top-10 v0 / v2 | 979 / 979 |
| Shared top-10 | 895 |
| Chỉ có ở mỗi phía top-10 | 84 / 84 |
| Jaccard top-10 | 0,842 |
| v0 top-10 được giữ trong v2 top-50 | 979 / 979 |

Nguồn giữ nguyên bytes qua kiểm tra hash trước/sau. Evaluation NOT_RUN vì thiếu
human development gold; không suy recall corpus hay độ đúng từ overlap. Pool
4.801 cặp vẫn không đủ release 10k; full frame và composition targets còn mở.

## Kiểm chứng và bước kế

30 focused tests gồm tests Long và regression rank cutoff, baseline integrity,
snapshot mismatch, monitor failure precedence, CLI và privacy. Nghiệm thu:
877 full tests passed, 1 Windows symlink skip; Ruff check/format và diff check PASS.

Tiếp theo: G06 nối timing sidecar với assignment và initial blind judgments,
chuẩn bị công cụ reference; chỉ người thật có thể cung cấp nhãn/adjudication.
G05 live tiếp tục NOT_RUN khi API keys khóa. Không tạo nhãn giả để đủ quota.
