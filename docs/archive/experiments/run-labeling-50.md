# Chạy model và hai người kiểm duyệt — batch train 50 cặp

> **Lịch sử — cập nhật K45, 01/11/2026:** launcher 50/100 và tiện ích status cũ
> đã được gỡ. Các lệnh bên dưới chỉ ghi nhận thử nghiệm cũ. Dùng
> [hướng dẫn 10k](../../labeling-provider-resilience.md) để vận hành hiện tại.

**Đường chạy tại thời điểm ghi chép:** dùng [pipeline tối ưu v2](optimized-pipeline-v2.md)
và `scripts/Run-Optimized40.ps1` cho bộ40 đã khóa. Các lệnh50 dưới đây chỉ là
hướng dẫn lịch sử; không dùng lại launch cũ sau khi implementation đổi.

**Lưu ý phiên bản 30/10/2026:** diagnostics theo field/attempt đã đổi implementation
hash. Setup/launch pin cũ được giữ để bảo toàn lịch sử; cần setup mới hoặc upgrade
có audit trước chạy lại. Chưa đổi binding sang Haiku labeler / Sonnet Agent.
Xem [protocol và diagnostics](labeling-diagnostics-and-paired-protocol.md).

## Lệnh của cấu hình Sonnet/Opus trước thay đổi diagnostics

Hai biến trong `.env`: `API_KEY_LLM` cho Sonnet và `API_KEY_AGENT` cho Opus.
Không đưa key vào command line hoặc chat. Giữ `.env` ngoài Git.

Từ thư mục repo, kiểm offline nếu muốn:

```powershell
.\scripts\Run-Labeling50.ps1 -PreflightOnly
```

Sau khi mở API/key và có credit, chạy live:

```powershell
.\scripts\Run-Labeling50.ps1
```

Hoặc kiểm 5 cặp trước rồi tiếp tục phần còn lại bằng lệnh mặc định:

```powershell
.\scripts\Run-Labeling50.ps1 -MaxNewPairs 5
```

Script dùng `uv run --env-file .env --locked`. Nếu PowerShell chặn chạy script,
dùng lệnh CLI tương đương, không cần đổi execution policy toàn máy:

```powershell
uv run --env-file .env --locked emlab run-labeling --live
```

Không có `--live`, CLI chỉ preflight và gửi **0 request**. Preflight không thử key;
key có giá trị/credit hay không chỉ xác nhận được khi user thực sự chạy live.
Không có smoke trả phí ẩn trước batch. Biến process env có sẵn được uv ưu tiên
hơn `.env`; nếu từng đặt key cũ trong terminal, xóa hai biến process cũ trước.

## Batch đã chuẩn bị gì

Launch recipe: `configs/annotation/labeling_launch_50.json`, pin setup manifest.
Setup local: `data/annotation/labeling-ready-50-v3/` gồm batch/config/manifest.
Setup manifest SHA-256:
`f5c7687c550b557ff26c8ac5f5eee69cd3aedd02df610b9cf86d11e3ff302d78`.
Preflight PowerShell đã chạy PASS: 50 train pairs, 0 API calls, live run chưa
khởi tạo. Max initial prompt 14.728 bytes, dưới request cap 64.000 bytes.
Readiness aggregate: `artifacts/labeling-live-launch-readiness-2026-10-29.json`.
Launcher dùng v3, đã xử lý HTTP102/cache và giữ checkpoint của hai lượt lỗi cũ; không tự gọi lại chúng. Xem [chẩn đoán live](http102-and-live-timing.md).
50 cặp train từ workset 10k đã kiểm nguồn; không gửi development/held-out vào model.
Guideline evidence v0 được pin nguyên text/hash; đây vẫn là policy calibration
draft, không tự tạo approval release hoặc quy tắc nghiệp vụ đã được người chốt.

Đây là giao thức `candidate-evidence-labeling.v1`, tách khỏi assisted development
v2 đã seal. Sonnet trả facts/spans/comparisons/decision, controller kiểm exact
source và bổ sung fact xác định còn thiếu. Opus review proposal hoặc chạy mode
independent khi cấu hình cho thí nghiệm khác; mặc định review có proposal.

Agent có tool JSON allowlist: `get_evidence`, `extract_attributes`,
`compare_quantity_unit`. Chỉ thao tác nguồn của cặp hiện tại; không shell, SQL,
web, catalog search hoặc precedent test labels. Scope/record IDs không gửi như
metadata; chỉ tên, unit/status, facts/span/hash, guideline và schema.

Mỗi cặp có retry kỹ thuật tối đa 1 lần dùng chung hai model. Chỉ JSON/schema và
truncation được retry; source/hash sai, refusal/incomplete khác, usage thiếu/sai,
model trả về sai hoặc provider lỗi không bị biến thành semantic unknown.
Unknown hợp lệ vẫn chuyển Agent một lượt theo baseline hiện tại; không lặp để
ép resolved. Model/rule conflict là cờ cần người xem, không tự chứng nhận nhãn đúng.

## Giới hạn và chi phí

Config `labeling_hhtech_50.json`: tối đa 50 cặp, 250 requests, 1.000.000 tổng token
được accounting/reserve, 2.048 output tokens/request, 5 calls/cặp, 3 Agent steps,
2 tools/cặp, 60s/call và 300s/cặp. Ba cặp lỗi liên tiếp thì dừng.

Mode **external_meter_request_token_capped** theo công cụ đo phí HH Tech của user.
USD luôn `null` khi chưa có rate/bill; không ghi 0 giả hoặc lấy giá hãng thay giá
gateway. Đây là request/token cap, **không phải hard USD/account spending cap**.
Token cache có counter hợp lệ được cộng vào input total và ghi riêng; usage thiếu hoặc ngoài reservation vẫn dừng để tránh đếm thiếu.
Hai key có role usage riêng trong `report.json` và `calls.json` để đối chiếu meter.
Max cap không bảo đảm batch đủ 50 nếu payload/error/tool usage vượt budget.

## Resume và khi lỗi

Mỗi dispatch được commit intent trước network trong `run/ledger.sqlite3`.
Call/token accounting tích lũy qua mọi lần chạy, không reset budget khi resume.
Lệnh mặc định dùng cùng setup/run, bỏ qua cặp đã hoàn tất hoặc đã failed.
Gián đoạn lúc in-flight → `interrupted/ambiguous_dispatch_not_replayed`; không
tự gọi lại vì có thể đã bị tính phí. Các cặp pending còn lại được tiếp tục.

Provider/auth/credit/model/usage error dừng batch; terminal exit 2 khi có failure,
interrupted hoặc operator limit. `calls.json`/report giữ mã lỗi và HTTP status nếu
có, không response body/key. Kiểm key/credit/meter ở HH Tech; bật lại rồi chạy
tiếp pending. Cặp failed/interrupted giữ failure queue, chưa có nhãn accepted;
retry lại các cặp đó cần một batch mới rõ ràng, không tự re-bill cả batch cũ.
OS file lock chặn hai process chạy cùng run và tự nhả khi process chết.

Không sửa source/config/guideline/code trong setup đang chạy. Đổi phiên bản cần
prepare setup mới, không sửa manifest/ledger để bypass pin. Run trực tiếp HTTP,
không chạy installer Claude Code từ Internet.

## Sơn và Long xem, lưu và nhập kết quả ở đâu

Sau khi có review-ready results:

- Sơn: `data/annotation/labeling-ready-50-v3/run/reviewer-01.html`.
- Long: `data/annotation/labeling-ready-50-v3/run/reviewer-02.html`.
- `report.json`: trạng thái, usage theo role, final labels, agent đổi nhãn và lỗi.
- `results.json`: phân tích/evidence và nhãn hai model, flags; chưa có human approval.

Mở HTML trong browser, kiểm hai hàng hóa, nhãn Sonnet/Agent và flags/evidence rồi
**Đồng ý** hoặc **Sửa nhãn → Lưu**. Unknown phải có lý do. Draft/localStorage,
checkpoint/timing/backup riêng theo người và packet; không tự gửi dữ liệu.
Chỉ thao tác Đồng ý/Lưu mới tính đã duyệt. Mỗi người tải JSON phần đã duyệt/hoàn tất.
Không dùng machine-assisted review này làm initial blind reference.

Coordinator nhập mỗi JSON đã tải bằng lệnh offline:

```powershell
uv run --locked emlab import-labeling-review --submission <file-reviewer-01.json>
uv run --locked emlab import-labeling-review --submission <file-reviewer-02.json>
```

Importer kiểm packet/reviewer/source/result exposure, append revision, chống replay
trùng và báo số cả hai đã duyệt/bất đồng. Không xác thực danh tính qua file JSON;
operator phải gán file đúng người. Consensus chưa tự thành gold hoặc QA approval.
Nếu tiếp tục batch sau review một phần, export/import trước: packet có thêm cặp
sẽ có hash mới và browser draft cũ không tự chuyển. Packet cũ được giữ trong
`review-packets/` để import review đã xuất, không trộn hai assignment.

## Kiểm thử và giới hạn nghiệm thu

`labeling-demo --output <fresh-folder>` tạo dữ liệu/nhãn fixture có banner DEMO,
gửi 0 network request. Tests kiểm retry, caps, source errors, tools, role/key
isolation qua HTTP mock, checkpoint, không replay uncertain calls, OS lock và UI
export/restore/import. Legacy assisted HTML compatibility được giữ nguyên.
Setup offline ban đầu chưa thử API; lượt live sau khi user mở key đã phát hiện/sửa HTTP102 và cache usage. Xem báo cáo live100 riêng; không suy matching accuracy hoặc phí từ việc request thành công.
Nghiệm thu: 49 focused tests, 934 full passed / 1 Windows symlink skip; Ruff
check/format và diff check PASS. Demo đã tạo tại
`artifacts/labeling-launch-acceptance-2026-10-29/run/`, có hai HTML reviewer và
fixtures dùng để kiểm UI/export/restore. Không có matching accuracy/gold từ demo.

Setup này hoàn tất đường chạy model → hai người review. Golden dataset vẫn cần
reference mù/adjudication, quality/composition targets, audit và release approval;
không coi 50 machine results hoặc consensus hai người là release 10k gold.

Xem tiến độ (không gọi API):

```powershell
uv run --locked python scripts/labeling_status.py --watch
```
