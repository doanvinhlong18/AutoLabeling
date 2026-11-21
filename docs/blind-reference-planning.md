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
  Source model/metadata replay chưa thay thế full handoff checker; cần chạy
  checker và đối chiếu mọi PairReference với nguồn trước khi dùng dữ liệu thật.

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

## Điều kiện trước khi dùng làm reference

Bind draft với guideline, protocol, assignments/exposure và approval có thật.
Không tái dùng approval của packet nhỏ để phát packet lớn hơn. Hai người gán
mù và adjudicate bất đồng; giữ unresolved khi chưa có kết luận.

Các cặp có thể phụ thuộc theo group/record; số cặp không tự là số quan sát độc lập.
Khi báo khoảng tin cậy hoặc so cấu hình, xét dependency và thiết kế lấy mẫu.

Dùng frame đủ capacity và kiểm lại grouping/reservations khi mở rộng pool;
xem [mở rộng candidate pool](expanded-pool-30k.md). Thu reference mù không
cần API model khi evidence, protocol và assignments đã sẵn sàng.
