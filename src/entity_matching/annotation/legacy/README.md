# Compatibility và thí nghiệm cũ

15 module được gom tại K46 (01/11/2026), giữ tên module để truy lịch sử:

- `assisted_*`: pipeline assisted development trước luồng labeling versioned.
- `labeling_legacy_runtime.py`: evidence/tool-loop V1.
- `labeling_compact_*`: runtime và output compact V2/V3/V4.
- `labeling_minimal_*`: contract/policy patch-review V4.
- `labeling_optimized_setup.py`, `labeling_commands.py`, `labeling_demo.py`:
  chuẩn bị/CLI/demo cho các thí nghiệm một batch, gồm frozen40.
- `setup_upgrade.py`: API nâng setup cũ, giữ paid/uncertain ledger.

Config tương ứng nằm tại `configs/annotation/legacy/`. Không xóa decoder/policy
chỉ vì không chạy ở V5: common loaders, review và regression tests vẫn dùng chúng.
Không thêm tính năng 10k vào đây; luồng hiện hành nằm ở parent annotation.
