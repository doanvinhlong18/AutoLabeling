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

## Lượt planning thật trên pilot

Config `configs/annotation/reserved_pilot_sampling.draft.json`: 200 train, 300 development,
50 held-out **candidate pairs**; đây không phải allocation cuối của 10k resolved gold.

`artifacts/g02-reserved-pilot-2026-10-29/report.json` ghi nhận:

- 4.801 cặp trong frame, 90 components.
- Giữ 1.715 record reservations hiện có, tương ứng 29 development components.
- Chọn đúng 200/300/50 candidates; replay PASS_PLANNING_ONLY.
- Hashes nguồn trước/sau khớp; 0 API calls, không đổi source/calibration artifacts.

Source integrity của lượt này chỉ revalidate contracts/file hashes; trước publication
thật phải dùng full source/handoff verifier và kiểm approval/evidence/purpose. Old dev
exposure vẫn phải giữ; form blind không xóa exposure lịch sử nếu reviewer đã thấy proposal.

## G02 còn mở

Full annotation pool lớn hơn 4.801, targets class/hard/slices, final allocations và
freeze release split chưa hoàn tất. Pilot config chỉ giúp lập kế hoạch 300-cặp development;
không authorize human labeling hoặc phát hành test dưới policy chưa được khóa.
Candidate expansion cần retrieval config/run mới, không sửa run pilot đã publish.

## Kiểm chứng

Fixtures: reservations lan qua source links, record-disjoint hai phía, exact quotas,
conditional counts/weights, đảo input giữ replay, tamper rejection, thiếu capacity
không reroll và reservation scope/hash sai bị từ chối. `test_annotation_sampling.py`
cũ vẫn chạy regression cùng tests mới. Dữ liệu thật/plan ở artifacts ngoài Git.
