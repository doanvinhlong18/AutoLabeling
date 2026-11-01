# Thử nhanh Sonnet–Sonnet trên 40 cặp cũ

Ngày **30/10/2026 — K29/K30; đối chiếu K31**. User yêu cầu ưu tiên chạy lại 40 cặp và chạy
10k nếu ổn, thay cho chờ audit/reference 300. Đây là diagnostic trên development
đã có exposure; không đổi protocol gold hoặc giả có human reference.

## Kết luận hiện tại

**API và contract chạy ổn; chưa đạt điều kiện mở 10k.** Lượt cuối hoàn tất 40/40,
không lỗi kỹ thuật/retry, nhưng 7 non_match đều có discriminator role chưa được
controller verify. Còn 33 unknown, 33 cặp ở policy_review, 0 resolved qua gate.
Không biến schema success hoặc việc hai model cùng nhãn thành quality approval.

Đã chuẩn bị workset có **10.000 train candidates**, chưa gọi model trên workset đó.
Giữ HOLD scale để không nhân vấn đề yield/verification lên 10k và tính phí vô ích.

## Phạm vi và các lượt thực hiện

- Giữ đúng frozen selection 40 cặp, thứ tự/identity/source hashes không đổi:
  `f5796053f0b4be2e1170b63fd69054ea3210629a8851186c41fbcc7e0f730821`.
- Cả hai role dùng `claude-sonnet-5-5`, key riêng; minimal review v4, không explanation,
  tools=0, output caps 512/768, workers=4, shared retry=1, scope/router shadow.
- Smoke 2 cặp: 4 calls, 15,562 giây processing, 16.203 input/72 output tokens,
  không retry/failure; 2 unknown. Binding hai role thành công theo model ID gateway trả.
- Baseline v4 chưa chỉnh: 40 cặp, cap120calls/600k tokens, execution
  `cmp-cd46d659beff-sonnet-sonnet-r1`; 40 unknown, 1 schema retry được phục hồi.
- Một ablation wording có giới hạn: nhắc unsupported profile không tự là unknown,
  và verifier chưa xác minh không tự chứng minh role sai. Không nới source/role/
  discriminator/patch gates, không sửa evidence hay thêm facts/tool/model.
- Bản wording dài ban đầu bị focused positive fixture bắt lỗi `request_too_large`
  ở cap12.000 bytes; không chạy API bản này. Rút còn hai câu ngắn, focused PASS,
  tạo fresh setup v2; không tăng cap để che lỗi hoặc overwrite setup cũ.
- Lượt wording cuối: execution `cmp-2a0d9e1ee36d-sonnet-sonnet-r1`.
  Không chạy R2 hoặc các smoke khác. Tổng mới **165 paid calls** cho smoke và hai
  lượt40; không tính 82 pair executions thành 82 cặp dữ liệu unique.

## Số đo trên cùng 40 cặp

| Pipeline snapshot | Ready | Calls | Input tokens | Output tokens | Processing giây | Final NM / U | Đồng thuận tham chiếu AI / 40 |
|---|---:|---:|---:|---:|---:|---|---:|
| Sonnet–Opus R1 cũ | 40 | 85 | 333.812 | 9.102 | 153,531 | 12 / 28 | 39 |
| Haiku–Sonnet R1 cũ | 39 | 97 | 404.238 | 10.028 | 210,766 | 9 / 30 + 1 lỗi | 35 |
| Sonnet–Sonnet v4 baseline | 40 | 81 | 329.012 | 1.636 | 128,297 | 0 / 40 | 29 |
| Sonnet–Sonnet wording cuối | 40 | 80 | 329.819 | 1.678 | 133,109 | 7 / 33 | 36 |

Không pipeline nào trả match trên tập này. Các snapshots khác cả contract/prompt/
model, nên bảng không tách được riêng tác động model. Wording chỉ thử một lượt;
không coi thay đổi là hiệu quả bền vững. Lượt cuối chạy cùng lúc offline checks/
preparation, không phải latency benchmark có workload được cô lập.

Tham chiếu là review Codex có exposure, pin
`f141d64fd3dab6271257f8989cf8a710df2437e495c6af60f256331429f1f3fd`.
Đồng thuận AI **không là accuracy** hoặc human gold. Mẫu40 được chọn từ63 ca thành
công của test100 cũ, không đại diện toàn train và không chứa reference match.

### Đối chiếu bốn bên theo yêu cầu user — K31

Ghép lại theo đúng40item hashes, dùng nhãn cuối sau Agent. Sonnet–Sonnet là
lượt wording mới nhất; Sonnet–Opus/Haiku–Sonnet là các R1 cũ, không chạy API thêm.

| Bên gán nhãn | Match | Non_match | Unknown | Lỗi kỹ thuật | Trùng nhãn Codex / 40 |
|---|---:|---:|---:|---:|---|
| Codex — nhãn mình gán trước đó | 0 | 11 | 29 | 0 | Mốc AI, không tự chấm100% |
| Sonnet–Opus | 0 | 12 | 28 | 0 | 39/40 =97,5% |
| Haiku–Sonnet | 0 | 9 | 30 | 1 | 35/40 =87,5% |
| Sonnet–Sonnet mới nhất | 0 | 7 | 33 | 0 | 36/40 =90,0% |

Sonnet–Opus có **đồng thuận cao nhất với Codex**; chưa thể gọi là accuracy cao
nhất nếu chưa có reference người độc lập. Nhãn Codex có exposure, không là ground
truth hoặc một ứng viên tự chứng nhận100% đúng. Prompt/contract giữa các snapshots
khác nhau; không quy hết chênh lệch cho năng lực model.

Haiku–Sonnet giữ lỗi pair33 trong mẫu số đầu-cuối40; riêng39 cặp có nhãn thì
35/39≈89,7%. Không chuyển lỗi thành unknown. Các cặp khác Codex/lỗi theo từng bên:
SO19; HS12/23/28/33(lỗi)/40; SS12/13/28/40.

Bảng chi tiết có evidence và nhãn bốn bên, lọc7cặp bất đồng/lỗi, nằm local ngoàiGit:
`artifacts/four-pipeline-comparison-2026-10-30-k31/comparison.html` và `comparison.json`.
Copy phục vụ trên review server: `comparison-four-pipelines.html` trong run hiện tại.
Bảng chỉ đọc, không tạo judgment, approval hoặc sửa dữ liệu nguồn.

API không trả số tiền. User từng báo khoảng700/400 VND cho hai R1 cũ; chưa có số
đồng mới từ external meter. Output giảm mạnh không chứng minh bill giảm tương ứng:
input hiện vẫn329.819 tokens, chưa kể cách gateway tính cache theo hợp đồng user.

## Lỗi/yield và ảnh hưởng của Agent

- Baseline: LLM 38 unknown + 2 non_match; 26 unknown tự ghi cause unsupported_profile.
  Agent hạ cả2 non_match xuống unknown. Đó là cause do model tự ghi, chưa là giải
  thích nhân quả đã kiểm chứng về evidence của26 cặp.
- Sau wording: LLM 31 unknown + 9 non_match; Agent hạ2 thành unknown, còn7 non_match.
  Việc cause unsupported_profile biến mất không chứng minh đủ evidence; gate vẫn
  ghi role unverified trên cả9 proposal non_match.
- Cả7 non_match giữ lại đồng thuận AI cũ nhưng chưa có human proof. Controller
  không verify role nên giữ policy_review; không tự gọi chúng sai hoặc gold.
- Hai patch cuối ở pair28/40 đổi non_match → unknown, issue role_issue. Tham chiếu
  AI giữ non_match; đồng thuận LLM38/40 giảm còn36/40 sau Agent. Đây là dấu hiệu cần
  kiểm vai trò Agent, **chưa phải metric đúng→sai so với người**.
- Scope signal:10 in/7 out/23 review. Profile resolver:2 identified/38 unsupported.
  Đây là rule outputs; scope shadow không loại cặp hoặc tạo negative tự động.
- Lượt cuối p50/p95 pair wall11,6095/18,281 giây. First-pass40/40 ở cả hai role,
  retry0, technical/source/provider/truncation failures0. Các gate vẫn có thể
  thiếu coverage, chưa thể gọi 33 holds là đúng hoặc sai nếu chưa audit người.

Nếu giữ throughput này,10k candidates khoảng9,2 giờ processing,20k calls và82,5M
input tokens trước retry/khác biệt composition/cache; chỉ là ngoại suy sơ bộ từ40,
không là cam kết thời gian/bill hoặc số gold. Tỷ lệ17,5% proposal resolved không
được dùng làm ước lượng resolved thật của pool vì selection bias và chưa review.

## Workset sẵn để scale sau khi xử lý gate

Config [workset_train10k_candidate.v1.json](../../../configs/annotation/workset_train10k_candidate.v1.json)
giữ seed42, weights và grouping/reservations cũ, chỉ tăng train quota8k→10k.
Version mới; không sửa workset10k cũ (vốn là8k train+1k dev+1k held-out).

- Local: `data/annotation/workset-train10k-2026-10-30`.
- Manifest: `8d5b0a2cf8c85543dbc8ad9b21c5ae97c898ee97855331a9a9c1b80a7f22f7f1`.
- 12.000 candidates tổng:10.000 train,1.000 dev,1.000 held-out.
- Purpose/group của toàn candidate frame không đổi. Dev/held-out selections và
  evidence files **byte-identical** với workset cũ; không lấy test bù train.
- Train là SRS quota mới, không phải append2k: overlap7.761 cặp với train8k cũ;
  probabilities theo sample plan mới. Không suy exposure sạch từ việc được lấy lại mẫu.
- Builder và independent verifier replay nguồn/frame/grouping/sample/evidence PASS.
  Workset mới có API0/human0/gold0, không tự dùng làm launch permission.

## Xem kết quả và bước tiếp theo nhỏ nhất

Form thật từ runtime ở:
`data/annotation/sonnet-sonnet-profile-wording-v2/sonnet-sonnet-r1/run/reviewer-01.html`
và `reviewer-02.html`. Hiện cả40 có proposal; chưa có human submissions.
Hai người dùng gói/draft riêng, nhãn máy hiện nên không gọi blind reference.

Ưu tiên kiểm9 proposal non_match, đặc biệt hai patch28/40, rồi phân tích các gate
role chưa verify. Tách `unverified` khỏi evidence sai; không tắt gate/ép nhãn chỉ để
đạt quota. Nếu Agent chỉ nhắc hạn chế verifier, thử advisory hoặc labeler-only bằng
contract thật; không fake Agent đã review bằng copy nhãn LLM. Không thêm một vòng
paid trial hoặc scale lớn tự động khi chưa có quyết định xử lý các điểm này.

Kiểm cuối: focused65 PASS; full1.081 PASS/1 Windows symlink skip191,02s, Ruff
check/format PASS. Full run của wording dài trước đó fail đúng fixture request-size;
đã rút prompt và chạy full lại. Phần mềm PASS không thay matching QA.
