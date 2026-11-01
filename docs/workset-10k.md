# Chuẩn bị workset 10.000 cặp từ pool mở rộng

## Hành vi và giới hạn

`annotation.workset` chuẩn bị evidence v1 và luồng kiểm duyệt, không gán nhãn,
không gọi provider, không ghi human judgments. `PREPARED_NOT_EXECUTABLE` nghĩa
artifact đã được chuẩn bị, còn policy/protocol/budget/permit và adapter thực thi.
10.000 candidates chưa phải 10.000 resolved hoặc gold; unknown/loại bỏ sau duyệt
có thể khiến cần lấy thêm cặp từ pool 63.655.

Config draft: `configs/annotation/workset_10k.draft.json`, seed 42:

| Purpose | Số cặp | Review lane |
|---|---:|---|
| Train | 8.000 | Assisted review, người đồng ý/sửa nhãn |
| Development | 1.000 | Blind reference |
| Held-out | 1.000 | Blind test, không chọn prompt/router/threshold |

Số lượng/phân bổ này là work planning, không chứng nhận đủ match/hard cases hoặc
production approval. Chưa biết positive yield, công duyệt và chi phí model.
Mẫu reference 300 cũ giữ riêng theo source/protocol cũ; không cộng đếm hai lần
vào quota release, không mặc định cả 300 cặp xuất hiện trong sample 10k mới.

## Nguồn, grouping và reservation

Nguồn expansion đã kiểm chứng ≥30k. Reconcile toàn bộ frame với pair bundles và
source record scope/hash; tạo strata theo min directed rank và số unit observed.
Lưu exact lexical links từ catalog để group bảo thủ, không coi trùng tên là match.

Hợp development reservations G02b với record refs từ draft reference 300 G06b:
**2.028 records**; source manifests được kiểm và hash provenance lưu local tại
`artifacts/expanded-development-reservations-2026-10-29.json`. Nhóm chứa bất kỳ
record reserve nào ở development; không cắt component hoặc lấy bù khi quota thiếu.

Pool mới có purpose/group hashes mới; đây không phải tái dùng final test đã có
nhãn, vì split pilot vẫn planning và chưa có human gold. Identity thật giao nhau
giữa split chưa được loại trừ hoàn toàn; sau review vẫn cần kiểm identity overlap.

Dung lượng nhóm sau grouping/reservations:

| Purpose | Population candidates |
|---|---:|
| Train | 37.060 |
| Development | 21.933 |
| Held-out | 4.662 |

Chọn seeded SRS không hoàn lại theo purpose/stratum từ G02b. Assignment giữ
population/sample counts, inclusion probability `n_h/N_h` chỉ có điều kiện trên
frame/purpose/stratum đã khóa, không phải xác suất inclusion trong toàn corpus.

## Nội dung workset

Đường dẫn local: `data/annotation/workset-10k-2026-10-29/` (ngoài Git).
Manifest SHA-256:
`cabb6c38a689c3007aaf4531bc39292ba99ea51f2493126230d37fa81feed3f8`.
Independent loader PASS trước publication; acceptance bổ sung tại
`artifacts/workset-10k-acceptance-2026-10-29.json`: đủ 10.000 unique unordered
pairs, scope/hash consistent, không record overlap giữa purposes, reservations
đúng development. API/human judgments/gold đều 0.

- `train.jsonl`, `development.jsonl`, `held_out.jsonl`: mỗi cặp một
  `gold_candidate_work_item.v1`, có PairReference, purpose/review_lane và bốn
  EvidenceText (tên + unit mỗi phía). Missing/untrusted unit không được đoán.
- Text/hash và trạng thái giữ nguyên từ source evidence. Không thêm category,
  specs, prices, contacts hay model proposal vào blind payload.
- Mỗi item có execution blocked và release not_released. Đây chưa là
  AssistedInput/permit v2 hoặc instruction cho API; không feed JSONL thẳng vào
  runtime cũ rồi mặc định tương thích.
- `frame.json`, `plan.json`, `config.json`, `grouping_links.json`, `report.json`,
  `manifest.json`: metadata để tái lập và kiểm lại. IDs/evidence vẫn là dữ liệu
  nội bộ, không commit hoặc chia sẻ công khai.

Builder chỉ ghi vào fresh partial rồi publish sau independent loader PASS.
Loader yêu cầu manifest pin, kiểm source expansion, dựng lại frame/links, replay
split/sample và so từng work item với source bundle. Sửa lane/evidence/report hoặc
tự rehash manifest không bỏ qua được source replay. Report không tự cấp gold.

## Kiểm chứng và bước tiếp

Fabricated E2E có 50 component độc lập và workset nhỏ để kiểm ba purposes,
evidence missing, lane isolation, immutable publication, tamper và false gold
report. Full workspace 916 tests pass, 1 Windows symlink skip; Ruff check/format
và diff check PASS. Dữ liệu thật dùng loader/invariant checks, không dùng nhãn giả.

Sau chuẩn bị: G06c protocol/packet 300–500 cho reference thật; G05 adapter/schema
và budget/permit; G07 calibration/benchmark/router. Khóa quota match/hard và QA
thresholds trước batch lớn. Khi có API, chạy batch nhỏ với cap đã khóa trước;
không tự gửi cả 8k train hoặc dùng held-out để điều chỉnh model.
