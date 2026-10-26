# Lập sample và split theo nhóm

Module `entity_matching.annotation.sampling` thực hiện phần planner của B3. Pure API chưa đọc data, tạo packet, ghi nhãn hoặc publish split thật. Đầu vào tests đều fabricated. Config `configs/annotation/v1_small_sampling.draft.json` là **nháp**, không thay policy approval.

## Target và batch

Ngày 26/10/2026, Sơn chọn ưu tiên **v1-small: 300 resolved judgments — 200 train, 50 development, 50 held-out**. Chưa có reviewer yield nên 300 candidates không bảo đảm 300 resolved labels. Config nháp hiện mô tả số candidates lấy ở một batch; sau calibration cần tính thêm unknown/rejection/class yield để chốt batch sizes. Positive floors, QA và protocol còn cần duyệt; lựa chọn target không phê duyệt các phần đó.

## Thiết kế đã triển khai

1. `SamplingStudy` bắt buộc ba purpose contexts có chung source/retrieval/policy/protocol; policy provisional bị schema hiện có từ chối. Hash/reference đúng không chứng minh approval là thật; coordinator phải xác minh authority và quyền sử dụng trước khi chạy trên data thật.
2. Frame là population hữu hạn được khai rõ, mỗi pair có source/scope/hash và stratum; không có labels/scores trong planner. Pair ID/undirected pair trùng, source/policy/record drift bị từ chối.
3. Union các cạnh candidate trên **cả left và right**, cộng các links được nguồn tin cậy cung cấp: exact lexical key, parent lineage hoặc identity có sẵn trước nghiên cứu. Caller phải cung cấp links tường minh, kể cả tuple rỗng. Không lấy links từ held-out judgments hoặc dùng nhãn sau review để âm thầm đổi split.
4. Component hash từ sorted record references; purpose hash dùng seed, group và weights. Mọi record/pair trong component cùng purpose. Weights 4:1:1 là phân bổ kỳ vọng theo groups, không bảo đảm số lượng pairs theo tỷ lệ đó.
5. Trong mỗi purpose, phân quota proportional theo disjoint strata bằng largest remainder, tie-break stratum name; chọn hash-order theo seed. Có metadata `stratum_sample_size / stratum_population`, kể cả với rows không chọn.
6. Thiếu population của một purpose hoặc giant component làm quota bất khả thi: **FAIL**, không giảm quota, cắt group hoặc thử nhiều seeds. Không đọc held-out labels để chọn seed/frame/strata.
7. `inspect_plan` tái tạo toàn bộ plan từ inputs đã pin, so sánh cả rows được chọn và không chọn. Plan bị đổi purpose/hash/group/count/selection hoặc thiếu row bị từ chối.

Xác suất lưu là **conditional on frozen purpose and stratum**, với giả định hash ordering dùng như cách lấy mẫu giả ngẫu nhiên đã định trước. Không gọi đây là xác suất chọn record từ raw corpus: query selection/retrieval/filtering trước frame có selection bias riêng. Stratum có quota 0 được ghi rõ; không suy coverage cho nó. Tên stratum không phải nhãn match/non_match.

Grouping bảo thủ chỉ chứng minh không tách những links đã biết trong frame. Không tự chứng minh true-identity-disjoint, không tự bao phủ duplicates/lineage ngoài frame. Identity overlap phát hiện sau review phải HOLD/invalidate theo protocol.

## API

```python
from entity_matching.annotation.sampling import plan_sample, inspect_plan

plan = plan_sample(study, frame, config, grouping_links=source_links)
report = inspect_plan(plan, study, frame, config, grouping_links=source_links)
```

Các objects phải do coordinator tạo từ source/run đã kiểm và metadata allowlist, không nhận arbitrary submitter frame làm nguồn tin cậy. Ba contexts được pin riêng để packet của mỗi purpose kiểm đúng context hash. API revalidate cả nested legacy models trước xử lý.

Plan metadata có record/scope references nên thuộc storage được phép ngoài Git, không dump CLI/log. Report chỉ counts/status. Chưa có ACL/storage/publication trong pure planner; folder name không thay quyền held-out.

Các batch sau phải giữ purpose assignments của frame đã freeze, pin version và kiểm duplicate/history. Không bỏ records đã review rồi dựng lại graph nhỏ hơn; không giả các mẫu adaptive có cùng inclusion probability. Planner hiện làm một plan/batch, chưa tự xử lý adaptive expansion hoặc gold quota completion.

## Kiểm chứng

30 fabricated tests: disjoint cả hai phía, shared record đổi vai left/right, link/giant components, permutation stability, exact selected counts/stratum denominators, quota failure, context/record/source/policy drift, forbidden labels, nested mutation, plan tamper/replay và sanitized errors. Full suite tại mốc planner: 577 passed, 1 Windows symlink skip; exact security test đã có Linux evidence riêng.
