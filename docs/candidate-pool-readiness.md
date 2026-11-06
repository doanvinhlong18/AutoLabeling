# G02a — preflight candidate pool và connected components

29/10/2026. Read-only profile trên **pilot đang có**, không chạy lexical full hoặc model.
Module `annotation/pool_profile.py` chỉ nhận candidate_pair.v1 chưa nhãn, kiểm unique
unordered pair, scope/hash consistency và snapshot/policy binding. Nó không gán split,
không đọc gold, không suy label hoặc xác suất chọn mẫu từ rank.

## Kết quả kiểm local

File: `data/experiments/catalog_lexical_v2/handoff-pilot-v1/candidate_pairs.jsonl`.
SHA256: `8383278bc911df9bd67791716ea78a9619376089691091758f4c4c3272e23f0b`.

| Chỉ tiêu | Quan sát |
|---|---:|
| Unique pairs | 4.801 |
| Unique records | 4.751 |
| Scopes | 1.834 |
| Query identities trong retrieval metadata | 100 |
| Connected components | 90 |
| Component lớn nhất | 193 records, khoảng 4,06% |
| Số component có 51 records | 79 |

Rank counts: rank 1 = 100; 2–10 = 879; 11–20 = 961; >=21 = 2.861.
Đây là ranks được ghi trong retrieval metadata, không phải độ khó hoặc match probability.
Profile JSON đầy đủ ở `artifacts/g02-pool-profile-2026-10-29.json` (local, ngoài Git).

## Diễn giải và giới hạn

- Pilot hiện không có giant component chiếm đa số. Có cơ sở để thử record-disjoint
  component assignment trên pilot, chưa chứng minh split cân bằng hoặc entity-disjoint.
- Component từ candidate edges có thể chứa nhiều SKU khác nhau; edge không là match.
- Source integrity của module này là hash file + contract checks, **không phải** chạy
  lại full source/handoff verifier. Không thay source permissions hoặc sealed manifests.
- Pool 4.801 cặp không đủ phát hành 10k unique resolved pairs ngay cả nếu tất cả resolved.
  Cần mở rộng candidate pool, giữ development reservations và kiểm lại graph sau mở rộng.
- Chưa biết positive/hard yield, class composition hoặc inclusion probabilities của
  annotation sampling mới. Không dùng số scopes/queries để claim representative corpus quality.
- G02 **IN_PROGRESS**: full annotation frame, sampling probabilities/weights, composition
  targets và locked split chưa có. Không tự biến 50 calibration đã xem proposal thành held-out.

## Nghiệm thu module

Fabricated tests cover component sizes, duplicate/mixed/labeled pools, record drift,
out-of-pair query, sanitized errors và không echo arbitrary retrieval strings. File
input giữ nguyên bytes. Report chỉ counts/hashes, không record IDs/scope values.

```powershell
uv run --locked pytest -q .local-tests/test_pool_profile.py
```

G02a là một logical step riêng đã kiểm; chưa đóng DoD G02 trong checklist. Các lựa chọn
split/class floors cần dữ liệu pool mở rộng và development yield, không phải API access.
