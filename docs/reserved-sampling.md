# G02b — sampling có development reservations

29/10/2026. `reserved_sampling.py` là planner offline version mới, không đổi schemas
hoặc thuật toán sampling v1 đã seal. Không gọi API, đọc nhãn, approve policy/release
hoặc claim identity-disjoint. Model outputs cũ không được dùng làm grouping truth.

## Bảo đảm kỹ thuật

- Kiểm pair/frame/snapshot/policy, record scope/hash, duplicate và reservations.
- Connected components gồm candidate edges + source links explicit. Một record đã
  reserved development kéo **toàn component** vào development trước khi lấy mẫu.
- Chia mục đích cố định theo group/seed/weights; không cắt group hoặc reroll khi thiếu
  capacity. Thiếu population cho quota thì fail và giữ nguồn bất biến.
- Largest-remainder allocation theo stratum, SRS không hoàn lại với PRNG/seed có domain
  separation. Mỗi assignment giữ population N và sample n, xác suất **n/N conditional
  trên frame/purpose/stratum đã khóa**, weight N/n khi n>0. Tầng n=0 không đại diện được.
- Không suy xác suất cặp được retrieval/corpus-wide inclusion từ xác suất conditional
  trên annotation frame. Pseudorandom seed là thiết kế tái lập, không uncertainty về gold.
- Inspector replay từ exact inputs/config/links trước khi dùng plan. JSON chứa record
  references ở local storage; public report chỉ aggregate counts/hashes.

## Cấu hình pilot và giới hạn

`configs/annotation/reserved_pilot_sampling.draft.json` mô tả quota candidate
cho pilot; đây không phải allocation cuối của resolved gold. Trước publication
phải dùng full source/handoff verifier và kiểm approval/evidence/purpose.
Form blind không xóa exposure lịch sử nếu reviewer đã thấy proposal.

Mở rộng pool bằng [run mới](expanded-pool-30k.md), rồi replay grouping,
reservations và sampling. Không sửa run pilot đã publish hoặc tự cấp quyền
human labeling/release từ một config draft.

## Kiểm chứng

Fixtures: reservations lan qua source links, record-disjoint hai phía, exact quotas,
conditional counts/weights, đảo input giữ replay, tamper rejection, thiếu capacity
không reroll và reservation scope/hash sai bị từ chối. `test_annotation_sampling.py`
cũ vẫn chạy regression cùng tests mới. Dữ liệu thật/plan ở artifacts ngoài Git.
