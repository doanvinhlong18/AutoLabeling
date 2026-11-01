# Sửa lỗi chạy live và đo 100 cặp — 29/10/2026

> **Lịch sử — K45, 01/11/2026:** launcher/index 100 cặp đã được gỡ khỏi đường
> vận hành. Lệnh và pin bên dưới chỉ là evidence của lần đo cũ. Dùng
> [hướng dẫn 10k](../../labeling-provider-resilience.md) cho job hiện tại.

## Chẩn đoán từ run thật

Hai lần user chạy batch 50 đã vào provider và dừng sau khoảng 15,22s / 15,08s.
Ledger ghi HTTP 102, annotator provider_error; chưa có nhãn accepted. Vì vậy chưa
có bằng chứng venv hay đường dẫn là nguyên nhân. Script offline vẫn preflight PASS.

Client Python cũ dùng HTTPResponse.begin chỉ bỏ qua 100, nên urllib xem 102 là
HTTPError thay vì chờ final response. [RFC 9110 mục 15.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.2)
yêu cầu xử lý informational responses trước final response. Handler mới tiêu thụ
100/102/103 trên cùng connection, không resend POST, có header deadline và giới
hạn số 1xx; 101 protocol switching vẫn bị từ chối. TLS verification, no-proxy,
no-redirect và response size cap giữ nguyên.

Live probe cho thấy có usage cache. Adapter legacy cố ý trả unknown accounting
cho cache, khiến runtime mới không thể tiếp tục dù response hợp lệ. ModelReply
hiện bổ sung total input/reported output/cache counters cho runtime mới; fields
legacy vẫn giữ behavior cũ để không đổi accounting những artifacts đã seal.
Theo [tài liệu cache Claude](https://platform.claude.com/docs/en/build-with-claude/prompt-caching#tracking-cache-performance),
total input = uncached input + cache creation + cache read. Không lấy giá Claude
làm giá HH Tech; USD vẫn null, meter ngoài quyết định phí thực.

Reservation thêm 4.096 token overhead cho prefix gateway; input vẫn phải nằm trong
reservation mới. Không bỏ validation usage hoặc tự tăng ngân sách khi server
báo token ngoài cap. Dữ liệu cached được ghi riêng trong calls.json.

## Sửa setup 50 mà không replay request cũ

Upgrader kiểm manifest/hash batch/config và chữ ký ledger cũ; backup DB read-only
sang setup mới, kiểm lại source/result, ghi audit. Không sửa DB gốc, không xóa
hai failed rows, không reset request/token accounting. Cặp in-flight bất định
vẫn không tự được gọi lại.

Launch 50 hiện trỏ `data/annotation/labeling-ready-50-v3`, manifest
`f5c7687c550b557ff26c8ac5f5eee69cd3aedd02df610b9cf86d11e3ff302d78`.
Đã giữ 2 failed và 48 pending, 2 dispatches cũ; xem checkpoint_upgrade.json local.
Khi user chạy tiếp, chỉ pending được xử lý, không coi failed là semantic unknown.

## Protocol test thời gian 100

- 100 train pairs từ offset 50 trong workset 8k train, không trùng batch 50 cũ.
- Config `labeling_hhtech_100.json`: max500 calls, 3M tokens, output2048/call,
  timeout120s/call, pair600s, retry kỹ thuật chung1, tools2, agent steps3.
- Kiểm cặp đầu bằng live trước: 23,16s, Sonnet12,69s + Opus10,09s, review-ready.
- Còn 99 chạy 4 pair workers; mỗi pair vẫn Sonnet rồi Agent tuần tự. Không gửi
  development/held-out. SQLite BEGIN IMMEDIATE giữ reservation atomic, receipt
  update theo seq của worker, shared stop flag ngừng dispatch mới khi lỗi/budget.
- Đo wall time bằng perf_counter của hai phase. Không tính thời gian sửa code,
  chuẩn bị nguồn hoặc khoảng nghỉ giữa hai phase vào tốc độ inference. Đây là
  operational run, không đối chứng model quality hay thực nghiệm latency độc lập.
- Technical failures được đếm riêng; 100 attempted không tự là 100 review-ready.
  Báo rõ denominator và không ép valid label bằng thay policy/ground truth.

Setup100: `data/annotation/labeling-timing-100-v1`, manifest
`3c66808e1041b4176d870589c063f1ff54b6b44d8fbd0307a2e3ed52b29ba16c`.
Chạy/lấy pending bằng `scripts/Run-Labeling100.ps1`; preflight dùng `-PreflightOnly`.
Run đang giữ OS lock thì không chạy thêm bản khác cùng setup. Các kết quả đã chạy
không bị gọi lại. API requests có phí, USD không đoán từ token khi thiếu giá gateway.

## Verification

Local HTTP server kiểm 102→200 và 100/102/103→200 chỉ có một POST, reject101.
Fixture tests kiểm cache totals, parallel receipts, cap atomic và checkpoint upgrade
không sửa source DB/gọi lại cặp done. Full suite: 941 passed, 1 Windows symlink skip.
Live probes (2 request giả nhỏ) được ghi tách, không trộn vào latency100 pairs;
probe thứ hai không tạo kết quả label, không dùng làm matching quality evidence.

## Kết quả hoàn tất 100 attempts

Aggregate local: `artifacts/labeling-timing-100-2026-10-29.json`.

| Chỉ tiêu | Quan sát |
|---|---:|
| Cặp đầu kiểm riêng (1 worker) | 23,16s |
| 99 cặp còn lại (4 workers) | 1.057,32s = 17 phút 37,32s |
| Tổng hai phase inference đang chạy | 1.080,48s = **18 phút 00,48s** |
| Amortized wall/candidate ở thiết kế này | 10,80s |
| Median tổng call-time/cặp, không phải queue latency | 39,82s |
| Unique pairs attempted / pending sau chạy | 100 / 0 |
| Review-ready / technical failures | 63 / 37 |
| Schema failures / source span-evidence failures | 21 / 16 |
| Provider-error calls / HTTP error status | 0 / 0 |
| Annotator calls / Agent calls | 121 / 94 |
| Tổng requests trong test100 | 215 |
| Reported input tokens (gồm cache) / output | 2.195.991 / 117.145 |

63 accepted machine outputs gồm 1 match, 9 non_match và 53 unknown; Agent đổi
nhãn ở 5 cặp, chưa biết sửa đúng hay sai vì chưa có human reference. 37 failures
không bị chuyển thành unknown và không xuất như kết quả gán nhãn hợp lệ.
Human-reviewed/gold vẫn 0. USD chưa quy đổi; đối chiếu meter riêng hai key.

Hai trang review chỉ chứa 63 review-ready items, đã được xuất:

- `data/annotation/labeling-timing-100-v1/run/reviewer-01.html`
- `data/annotation/labeling-timing-100-v1/run/reviewer-02.html`

Importer dùng đúng launch recipe của batch100, không mặc định recipe50:

```powershell
uv run --locked emlab import-labeling-review --launch-config configs/annotation/labeling_launch_100.json --submission <reviewer-json>
```

Raw ledger/results và failure reasons ở cùng thư mục run. Không tự chạy lại
37 failed items. Pipeline đã đi qua API thật và xuất review; **technical failure
rate 37% chưa đạt để scale 10k**. Tối ưu schema/span theo development trước scale,
không tuyên bố quality/precision/recall từ run timing này.
