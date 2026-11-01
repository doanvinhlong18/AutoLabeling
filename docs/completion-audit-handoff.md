# HT-00/01 — Audit train trước reference và thử API

Ngày **30/10/2026 — K27/K28**, theo checklist `gold-completion.plan.v1`.
Đây là bước đọc/audit/lập mẫu; chưa có người gán nhãn mới hoặc quyết định release.

## Quyết định và việc chưa được phép coi hoàn tất

[Registry quyết định](../configs/annotation/completion_gates.v1.json) phân biệt
thiết kế user đã đồng ý với tham số phải đo/chốt sau. Registry là tài liệu versioned,
không được runtime dùng để tự phê duyệt hoặc tự cấp ngân sách API.
Model mặc định hai vai trò vẫn Sonnet 5.5; key riêng theo vai trò.

Identity sellable SKU, quota resolved có người duyệt, protocol hai reviewer và
evidence MVP kế thừa quyết định đã có. Applicability của pack/generic và những
ngoại lệ nghiệp vụ vẫn cần calibration. Không bịa tên adjudicator/QA/release owner.
Đã ghi quy tắc HOLD, rollback và migration guideline; giá trị audit/quality/class
floors và budget còn TO_SET, có owner/deadline. HT-00 chưa được tick hoàn thành cả khối.

## Audit offline có thể tái lập

Lệnh `plan-train-audit` chỉ mở evidence `train.jsonl`, metadata `plan.json`,
manifest và những batch exposure được khai báo/pin. Không mở evidence development,
held-out, model results, nhãn người hay `.env`; không gọi provider.
Train và plan phải khớp byte hashes của manifest caller pin. Parent plan được tin
theo pin có sẵn, không tái chạy retrieval/grouping hoặc tự chứng minh plan gốc đúng.

- Giữ nguyên purpose train và parent groups; không biến train thành reference/test.
- Tái dùng scope/profile resolver hiện có ở chế độ quan sát, không sửa rule.
- Group exposure lấy từ năm batch cũ 50/50/50/100/40, gộp theo record rồi parent group.
  Overlap giữa batch không bị cộng thành số cặp mới. Đây là registry bảo thủ,
  không chứng minh những gì từng người đã xem hoặc toàn bộ exposure ngoài hệ thống.
- SRS không hoàn lại, seed `20261030`. Tầng = scope signal × profile resolver ×
  unit-status hai bên × group exposure. Không dùng nhãn hoặc retrieval score để chọn.
- Quota scope chủ động: 50 would-exclude, 75 in-scope, 175 scope-review.
  Đây là phân bổ audit rủi ro, không là tỷ lệ thật hay class quota match/non_match.
- Mỗi tầng không rỗng có ít nhất một mẫu; phần còn lại phân bổ proportional largest
  remainder trên capacity còn lại. Ghi `N_h`, `n_h`, xác suất `n_h/N_h` cho mỗi cặp.
  Không thể lấy đủ hoặc bao phủ các tầng thì chặn, không tự giảm mẫu/reroll seed.
- File plan chỉ chứa metadata/ref/hash/xác suất; report chỉ aggregates. Không có raw
  names, nhãn hay người phê duyệt. Output ngoài Git, không overwrite bundle cũ.
- Replay dựng lại lựa chọn từ nguồn pinned và so toàn plan/report; chỉ sửa checksum
  sau khi đổi selection không đủ làm verification PASS.
- Code provenance dùng UTF-8 source với xuống dòng LF để ổn định giữa các checkout.
  Hash dữ liệu, config, policy, manifest và exposure vẫn theo bytes nguyên gốc.

## Kết quả và giới hạn lấy mẫu

| Chỉ tiêu trên selected train workset | Kết quả |
|---|---:|
| Cặp / record identities | 8.000 / 8.496 |
| Parent groups / nhiều cặp nhất trong một group | 545 / 98 |
| Scope signals in / out / review | 756 / 147 / 7.097 |
| Cặp cùng profile được resolver nhận diện | 211 |
| Record unit observed / missing / untrusted | 7.523 / 932 / 41 |
| Groups từng chạm batch cũ / cặp thuộc các groups này | 90 / 1.867 |
| Cặp ở nhóm chưa đăng ký exposure | 6.133 |
| Scope signals in / out / review trong phần chưa đăng ký | 558 / 0 / 5.575 |
| Mẫu audit / record identities / parent groups | 300 / 502 / 184 |
| Tầng / tầng có xác suất bằng 0 | 35 / 0 |
| Human judgments / gold mới / API calls | 0 / 0 / 0 |

Đồ thị chỉ từ 8.000 cặp train có 666 components, lớn nhất 89 cặp; parent plan
gom rộng hơn nhờ toàn candidate graph và source links. Sample dùng parent groups,
không dùng 666 components này để tuyên bố disjointness. Cả hai không là true identity.

Thử thiết kế loại toàn bộ registered exposure groups đã **HOLD do thiếu capacity**:
không có would-exclude nào còn lại. Không kết luận hết hàng ngoài scope hoặc scope
rule đúng; đây chỉ là output của rule. Toàn bộ 147 would-exclude nằm trong vùng
exposure group bảo thủ, không có nghĩa tất cả 147 cặp từng được người xem.

Vì vậy config audit chọn rõ `exposure_handling=annotate_only`, lấy trên cả 8.000 cặp,
giữ cờ exposure trong private plan. Chế độ `exclude_registered_groups` vẫn có và
chặn khi thiếu mẫu. Không có fallback tự động giữa hai chế độ.

Audit này phù hợp kiểm false exclusion/fallback trên train. **Không gọi nó là
reference mù mới, confirmation độc lập, hoặc accuracy của model.** Nhãn scope/profile
ở bảng trên đều chưa được người xác minh. Khi ước lượng từ audit phải dùng trọng số
theo thiết kế; CI cần xét record/group dependency, không coi 300 cặp độc lập.

## Cách kiểm lại bundle local

```powershell
uv run --locked emlab plan-train-audit `
  --workset data/annotation/workset-10k-2026-10-29 `
  --workset-pin cabb6c38a689c3007aaf4531bc39292ba99ea51f2493126230d37fa81feed3f8 `
  --config configs/annotation/train_audit_300.v1.json `
  --exposures artifacts/completion-inputs-2026-10-30-k27/exposures.json `
  --output artifacts/completion-train-audit-2026-10-30-k27-v2 `
  --verify-pin 5390d89607b76538fd0410ac706bbf978225e63c0a16417892147e22c57ad16f
```

Pin áp dụng bundle local v2 sau kiểm K28. Bundle K27 đầu được giữ làm lịch sử:
post-commit phát hiện code hash phụ thuộc CRLF/LF, không dùng làm bundle portable.
V2 giữ đúng selection/probabilities/source digests/report, đổi provenance code pins.
Code/config/source đổi thì tạo bundle mới;
không cập nhật pin âm thầm để resume bundle cũ. Bỏ `--verify-pin` chỉ khi tạo một
output mới. CLI chỉ in số tổng hợp, lỗi cố định không chứa paths/IDs/raw values.

## Chuẩn bị bước người duyệt và reference

Tái dùng [guideline evidence v0](material-goods-guideline-v0.md),
[form/calibration hiện có](calibration-operator-guide.md) và
[timing sidecar](calibration-timing-guide.md). Không sửa bytes của protocol/approval
hoặc packet cũ để nhét sample mới vào. Planner reference cũ vẫn là draft của frame
cũ; chưa kiểm tương thích với workset mở rộng thì chưa gọi là reference sẵn sàng.

1. Chuẩn bị packet audit riêng từ item hashes, chỉ đưa evidence tên + unit/status
   và câu hỏi audit cho người được giao. `plan.json` là coordinator metadata,
   **chưa phải packet/form để Sơn/Long bắt đầu duyệt**. Không giao scope signal,
   profile, proposal hay score làm gợi ý cho reviewer. Ghi exposure từng người có thật.
2. Các câu hỏi audit: hàng hóa/dịch vụ/mơ hồ; nhóm hàng thực tế; evidence thiếu thật,
   không được extractor nhận, role mơ hồ hay policy chưa rõ. Giữ scope ngoài label
   match/non_match/unknown; không biến loại khỏi phạm vi thành negative.
3. Dùng kết quả người để quyết định nhóm ưu tiên và scope policy. Không viết thêm
   profile chỉ theo keyword counts, không ép kết quả gán để đủ resolved quota.
4. Lập reference calibration/dev/confirmation riêng, giữ purpose/reservations và
   exposure đúng nguồn. Dùng metadata để đo capacity trước, không đọc held-out
   labels hoặc lấy bù held-out cho dev. Không gọi vùng chưa có exposure registry
   là đã xác nhận mù với từng người.
5. Hai người training nhỏ, initial judgments độc lập; unknown giữ nguyên khi thiếu
   evidence, disagreement sinh ticket trước khi sửa guideline. Chốt sample coverage,
   adjudicator và những applicability còn mở trước phát packet reference mới.
6. Reference dùng sửa policy thành calibration/dev. Chỉ sau human reference, quality
   gates và trial budget mới chạy so Sonnet-only; Agent challenge là bước có điều kiện.

Đổi guideline: giữ judgments cũ cùng policy hash. Editorial cần impact/compatibility
review; semantic tạo version mới và re-review affected slice. Không biết affected
slice thì gắn cờ toàn batch/partition liên quan, không âm thầm nâng nhãn cũ sang version mới.
