# Bỏ giải thích tự do khỏi LLM và Agent — 30/10/2026, K19

> **Lịch sử — K45, 01/11/2026:** launcher 40 và index no-explanation local đã
> được gỡ; các path/lệnh bên dưới không là cấu hình active. Dùng
> [hướng dẫn 10k](../../labeling-provider-resilience.md) cho job hiện tại.

**K24:** phần không giải thích được giữ trong [reviewer v4](minimal-review-v4.md),
Agent chuyển từ replacement sang patch; runner mặc định trỏ index minimal mới.
Các path/version bên dưới mô tả bản v3 tại K19, không phải launcher mới nhất.

Theo yêu cầu user, các run mới dùng `compact_profile.no_explanation.v1` và config/
result/review packet v3. Không yêu cầu model sinh `explanation` hoặc rationale;
field thừa vẫn bị validator từ chối, không âm thầm nuốt response sai contract.

Labeler trả:

```json
{"label":"unknown","reason_code":"insufficient_evidence","evidence_ids":["L0","R0"],"attributes":[]}
```

Agent giữ kết quả:

```json
{"action":"keep"}
```

Agent sửa kết quả:

```json
{"action":"revise","proposal":{"label":"unknown","reason_code":"insufficient_evidence","evidence_ids":["L0","R0"],"attributes":[]}}
```

Ví dụ chỉ minh họa shape, không là nhãn business. `attributes` có thể dùng quote
triplet hoặc fact_id như protocol trước, vẫn phải được kiểm nguồn. Backend giữ
span/hash/scope; profile required/conditional, evidence hai phía, label–reason
consistency và policy routing không đổi. Không rút xuống ba label trần mà mất audit.

Để tương thích EvidenceAnalysis/reviewer hiện có, field explanation **nội bộ** giữ
chuỗi rỗng và v3 result ghi `explanation_origin=not_requested`; không sinh lời giải
thay model. Validator v3 chặn result có explanation không rỗng. UI bỏ disclosure
giải thích LLM; phần facts/flags/thuộc tính thiếu vẫn hiển thị cho người đối chiếu.
Quyết định người vẫn phải Agree/Edit/Save và import explicit, không tự approve gold.

## Ý nghĩa so với lượt vừa đo

Hai R1 trước có5 và18 lỗi schema đều do giải thích vượt400 ký tự; bỏ trường này
loại bỏ yêu cầu sinh văn bản gây nhóm lỗi đó. Không hứa mọi retry sẽ hết: model có
thể vẫn vi phạm contract khác hoặc trả field thừa. Lỗi alias/fact_id ở cặp33 không
được bỏ qua; vẫn source_invalid, không retry ngoài policy hoặc đổi thành unknown.

Giữ nguyên512/768 output caps, shared retry1, tools0, workers4 và40 cặp. Không thêm
fix fact_id hint hoặc thay router/model giữa lần sửa này. Chưa đo token/tiền/latency/
nhãn mới sau bỏ explanation; không suy chất lượng bất biến chỉ từ test phần mềm.
Đây là protocol mới để đo tiếp, không resume checkpoint cũ như cùng thí nghiệm.

## Setup mới đã chuẩn bị offline

- Root: `data/annotation/optimized-comparison-40-no-explanation-v1`.
- Index: `configs/annotation/optimized40_no_explanation_launches.v2.json`.
- Experiment: `cmp-7332c0d8041e`;6 jobs riêng cho2 pipelines × smoke/R1/R2.
- Source ordered40 vẫn pin `f5796053f0b4be2e1170b63fd69054ea3210629a8851186c41fbcc7e0f730821`.
- Guideline reference mới `material_goods.compact_policy.no_explanation.v1`, giữ
  cùng identity policy/profile nhưng bỏ yêu cầu giải thích khỏi phần bổ sung.

`Run-Optimized40.ps1` mặc định đã trỏ index mới. Với key hiện tại Haiku/Sonnet,
kiểm offline (không đọc `.env`/không gọi mạng):

```powershell
.\scripts\Run-Optimized40.ps1 -Pipeline HaikuSonnet -Smoke
```

**K19 chỉ triển khai và kiểm offline, không chạy API thêm.** Khi thực hiện phép đo
trả phí tiếp mới thêm `-Live` cho smoke, xem report rồi chạy R1; không tự nối lượt.
Không dùng CLI default index lịch sử v1 để chạy bản mới; CLI trực tiếp cần
`--index configs/annotation/optimized40_no_explanation_launches.v2.json`.

Tạo lại trên root/index mới nếu code thay đổi:

```powershell
uv run --locked emlab prepare-optimized40 --no-explanations --output <fresh-root> --index <fresh-index>
```

Không overwrite nguồn/bundle/review/ledger lịch sử. Parser v1/v2 giữ serialized
hashes cũ để đọc/audit; code hash đổi nên setup cũ bị chặn resume đúng thiết kế.
Khi user muốn trở lại model Sonnet/Opus, phải bảo đảm key đúng quyền trước Live.

Kiểm K19:12 test mới fabricated; full1.034 PASS/1 Windows symlink skip, Ruff185
files PASS, PowerShell AST và preflight thực PASS. Audit6 setup mới chưa ledger/
API;12 archived packets v1/v2 giữ hash,184 results lịch sử parse được; hai R1 report
cũ khớp bản CLI đã lưu và source ledger giữ nguyên. Fixture human import vẫn đòi
submission explicit và không tự tạo gold. Không có model/token/latency mới được đo.
