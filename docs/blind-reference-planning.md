# G06b — Mẫu reference mới 300 cặp, chưa là packet được duyệt

## Phạm vi đã hoàn thành

Planner `reference_planning.py` lập reference development 300–500 cặp từ
`ReservedFrame` và `ReservedPlan` đã replay. Chỉ dùng metadata record/scope/hash,
không đọc nhãn model, gold hoặc gọi API. Không thay purpose/group của split.

Mẫu lấy từ toàn bộ population development đủ điều kiện, không giới hạn ở cờ
`selected` của sample cũ. Đây là sample reference mới, không ghi đè sample cũ.
Toàn bộ nhóm chứa record thuộc `development_reservations` bị loại bảo thủ.
Danh sách exposure bổ sung, nếu có, phải có version/hash nguồn và record ref
đúng frame; planner loại toàn bộ group tương ứng, không bỏ qua ref sai/ngoài frame.

Loại trừ reservations không chứng minh mọi record đã được xem; đây là over-exclusion
để tránh tái dùng vùng development cũ. Ngược lại, không có trong registry không
chứng minh chưa có người xem proposal ngoài hệ thống. Chưa có xác thực exposure
theo từng người. Không gọi mẫu này là independent gold trước kiểm tra protocol.

## Thiết kế lấy mẫu và replay

- Giữ nguyên component/purpose từ planner G02b; không reroll split, cắt group hoặc
  lấy bù từ train/held-out. Thiếu 300–500 cặp thì chặn, không tự giảm quota.
- Phân bổ proportional largest remainder trên strata development sau loại trừ;
  seeded SRS không hoàn lại trong mỗi stratum. Mỗi selected pair giữ `N_h`, `n_h`;
  inclusion probability là `n_h/N_h`, có điều kiện trên frame/purpose/exclusions.
- Các tầng có `n_h=0`, nếu xảy ra, được đếm rõ. Không suy coverage đầy đủ hoặc
  prevalence corpus từ sample. Seed là giá trị protocol draft, chưa được chọn bằng
  kết quả matching. Không hỗ trợ tune seed để tìm sample có nhãn mong muốn.
- Inspector dựng lại parent plan rồi chọn lại sample để so toàn bộ nội dung,
  không chỉ kiểm shape/digest. Đổi selected pair/denominator cũng bị phát hiện.
- Bundle fresh gồm `draft.json`, `report.json`, `manifest.json`. Source files bên
  ngoài được pin theo vai trò và byte hash; loader yêu cầu manifest pin của caller,
  kiểm artifacts và full replay. Không có raw names, labels, human approvals hoặc
  training export trong bundle. Metadata IDs vẫn cần lưu trữ nội bộ.
- Partial không có nghĩa published; CLI không overwrite/resume output đã tồn tại.
  Source model/metadata replay chưa thay thế full handoff checker. Trên dữ liệu
  thật ở dưới đã chạy riêng checker và đối chiếu mọi PairReference với nguồn.

## Kết quả local ngày 29/10/2026

`artifacts/g06-reference-300-2026-10-29/` (ngoài Git):

| Chỉ tiêu | Kết quả |
|---|---:|
| Development pairs trước loại trừ | 2.546 |
| Cặp development bị loại theo prior-reserved groups | 1.811 |
| Population đủ điều kiện | 735 |
| Selected pairs | 300 |
| Selected groups | 15 |
| Số cặp nhiều nhất từ một selected group | 42 |
| Strata / strata xác suất bằng 0 | 8 / 0 |
| Nhãn người / gold pairs | 0 / 0 |

Manifest SHA-256:
`1bbc214f00736d245f11f3a6c901d5fabc5f32275d0edfffc8f2bf433c1dac9d`.
Reference config: `configs/annotation/blind_reference_300.draft.json`.

Handoff integrity PASS; frame đối chiếu 4.801 pairs với nguồn, input byte hashes
giữ nguyên qua generator/loader. Không thay raw data hoặc sealed artifacts.
Source capacity aggregate riêng:
`artifacts/g06-reference-source-capacity-2026-10-29.json`.

Mẫu chỉ có 15 dependency groups, không phải 300 quan sát độc lập về entity.
Khi báo CI hoặc chọn cấu hình cần xét dependency theo group/record và sample design.
Chưa đo positive/hard yield, thời gian người hoặc độ đúng matching.

## Cách chạy và kiểm lại

```powershell
uv run --locked emlab plan-blind-reference `
  --frame artifacts/g02-reserved-pilot-2026-10-29/frame.json `
  --reserved-plan artifacts/g02-reserved-pilot-2026-10-29/plan.json `
  --sampling-config artifacts/g02-reserved-pilot-2026-10-29/config.json `
  --config configs/annotation/blind_reference_300.draft.json `
  --output artifacts/<fresh-reference-draft>
```

Kiểm lại cùng arguments, thêm `--verify --manifest-sha256 <trusted-pin>` và chỉ
đúng output cũ. CLI chỉ in aggregates/hashes; lỗi cố định không lộ paths/IDs/rows.
Không đưa nguyên draft có IDs vào Git hoặc công khai.

## Các bước còn lại

Nghiệm thu G06b: 22 focused tests (planner, parent reservations, bundle/CLI,
rank-independent exclusions, tamper/replay) PASS; full suite 908 passed,
1 Windows symlink skip; Ruff check/format và diff check PASS.

1. G06c: protocol và packet builder/loader version mới, bind đúng draft, guideline,
   assignments/exposure và approval có thật. Protocol v1 hiện giới hạn 50 cặp;
   không sửa ngầm giới hạn hoặc tái dùng approval cũ để phát 300 cặp.
2. G06: hai người gán mù, import submissions/timing; adjudicate và giữ unresolved.
   Không tạo human judgments thay Sơn/Long hoặc suy nhãn từ retrieval score.
3. G02: source query selection hiện chỉ có 100 queries, top-50 có trần 5.000
   directed hits; 4.801 unique pairs hiện không thể cho release 10k. Cần version
   baseline/query selection mới, chạy thêm retrieval, đối chiếu exposure/reservations
   và đo lại components trước khóa final frame. Tăng config pilot mà không mở rộng
   source query selection không giải quyết được vấn đề này.
4. API keys đang khóa: G05/G07 live vẫn NOT_RUN. Việc lấy reference mù có thể đi
   trước API khi protocol/evidence/assignments đầy đủ.
