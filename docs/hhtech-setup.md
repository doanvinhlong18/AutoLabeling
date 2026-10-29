# HH Tech: Sonnet 5.5 annotator, Opus 5.5 Agent

Setup 29/10/2026. Chỉ HH Tech trong đợt test này. Không cần chạy script cài Claude
Code; pipeline gọi trực tiếp Anthropic Messages tại `https://hhtechapi.net/v1/messages`.
Hai key đọc riêng từ `API_KEY_LLM` và `API_KEY_AGENT`, không được ghi vào config, run, log hoặc Git.
Nguồn giao thức: https://hhtechapi.com/setup.html (SDK/HTTP examples).

## 1. Nhập key local

Tại thư mục gốc repo, sửa `.env` và điền key mới sau dấu `=`:

```dotenv
API_KEY_LLM=
API_KEY_AGENT=
```

`.env` được Git ignore. Nếu chưa có file, copy `.env.example` sang `.env` (không
ghi đè file đang có). Không dán key vào chat hoặc truyền key trên command line.
`uv --env-file` nạp key vào process; bản thân provider không tự đọc `.env`.
Biến môi trường có sẵn được uv ưu tiên hơn file: nếu bạn đã đặt một key cũ ở
process env, hãy xóa biến cũ trước bằng `Remove-Item Env:API_KEY_LLM, Env:API_KEY_AGENT -ErrorAction SilentlyContinue`.

```powershell
uv sync --locked
uv run --env-file .env --locked emlab smoke-hhtech
```

Lệnh trên **offline**, không request; cần thấy `credential_available: true`, `calls: 0`.

Sonnet luôn dùng `API_KEY_LLM`; Opus luôn dùng `API_KEY_AGENT`.
Không fallback sang key chung hoặc key model kia. Batch kiểm đủ hai key trước call đầu.
Hai key giúp đối chiếu usage/chi phí riêng trên HH Tech; estimate trong pipeline vẫn
theo rates cấu hình, không thay hóa đơn gateway. Biến cũ `HHTECH_API_KEY` không còn được đọc.

## 2. Smoke từng model

Mỗi lệnh `--live` gửi đúng một request giả lập, tối đa 128 output tokens,
timeout 30 giây, không retry. Có thể phát sinh phí; không gửi business data.

```powershell
uv run --env-file .env --locked emlab smoke-hhtech --live --model claude-sonnet-5-5
uv run --env-file .env --locked emlab smoke-hhtech --live --model claude-opus-5-5
```

PASS xác nhận request trả JSON mong đợi; không chứng minh matching accuracy,
backend thực tế hay billing. Output chỉ có usage, latency và cờ so tên model;
không in response body/key. `returned_model_matches_requested: false` có thể
do gateway canonicalize alias; cần kiểm catalog trước benchmark. Failed smoke
giữ exit 1, không tự đổi model/provider hoặc thử lại. Kiểm credit, expiry,
entitlement và endpoint tại nhà cung cấp. Không gửi key cho người khác để debug.

## 3. Nối vào LLM–Agent

Config: `configs/annotation/assisted_hhtech.draft.json`:

- Annotator: `claude-sonnet-5-5`.
- Agent reviewer: `claude-opus-5-5`.
- Controller vẫn dùng JSON actions với tools chỉ đọc; không bật native tools,
  web, shell hay extended thinking. Không ép temperature để tránh khác biệt model.
- Giữ nguyên DeepSeek/Ollama nhưng không gọi trong smoke HH Tech.

Template cố ý có rates 0 và `UNVERIFIED`: **batch bị chặn trước model call**.
Trước batch phải nhập giá gateway quy đổi USD/1M token, dùng ceiling cao nhất
cho cả Sonnet/Opus, và thay pricing reference bằng nguồn/ngày thực tế. Không
dùng giá Anthropic trực tiếp để giả định giá HH Tech. Runtime tính estimate tại
rates cấu hình, không phải bill hoặc hard account spending cap. Usage cache có
phí riêng thì adapter trả unknown accounting để runtime giữ reservation; không
ghi giả chi phí 0. Đặt thêm spending limit phía tài khoản nếu dịch vụ hỗ trợ.

Sau khi source/payload/protocol và giá được chốt, dùng `prepare-assisted` hiện có
với config HH Tech và assisted approval riêng. `run-assisted` hỗ trợ provider
`hhtech`, giữ exact input/config/context permits và manifests như providers cũ.
Không tự dùng approval nguồn cũ để gửi business data tới gateway mới.

Ví dụ chạy **chỉ khi đã có prepared inputs và permits phù hợp**:

```powershell
uv run --env-file .env --locked emlab run-assisted --inputs <PREPARED>/inputs.json --config <PREPARED>/config.json --permits <PREPARED>/permits.json --output <NEW_RUN_DIR>
```

## 4. Phạm vi nghiệm thu

Mocked tests kiểm protocol mapping, credential isolation, usage/stop/error handling,
offline/live-smoke CLI và LLM→Agent với hai model. Chỉ smoke live sau khi operator
nhập key mới. Không đổi cấu hình Claude Code toàn máy, không chạy installer từ xa,
không tạo nhãn business/gold chỉ bằng setup. Gateway là bên trung gian nhận payload;
benchmark ghi rõ route HH Tech cùng requested/returned model và thời điểm chạy.

## 5. Kiểm tra thực tế 29/10/2026

Offline đọc được credential từ process có sẵn, trong khi `.env` mới vẫn trống;
chưa kiểm tra key mới người dùng sẽ nhập. Hai lần smoke Sonnet giả lập chưa thành công;
lượt chẩn đoán trả HTTP 401. Chưa thử Opus hoặc dữ liệu nghiệp vụ. HTTP 401 là
request chưa được xác thực/chấp nhận, chưa đủ để phân biệt key sai/hết hạn, sai
gói hoặc gateway chỉ chấp nhận cách auth/client cụ thể. Không kết luận model hỏng.
Kiểm key mới và gói tại dịch vụ; nếu env cũ ghi đè `.env`, xóa process variable
như bước 1 rồi chạy smoke Sonnet lại. Không gửi key hoặc raw response vào chat.

## 6. Pilot chi phí với external meter

Theo yêu cầu trực tiếp của Sơn ngày 29/10, hỗ trợ cost pilot không có đơn giá
gateway trong pipeline: reference bắt đầu `EXTERNAL_METER_REQUEST_LIMITED:`,
hai rates bằng 0, max_agent_steps=1, max_tool_calls=0, max_retries=0 và output
không quá 512 tokens. Mọi điều kiện phải khớp; draft `UNVERIFIED` vẫn bị chặn.
Đây là giới hạn request/token, **không phải monetary spending cap**. Với batch
50 cặp, tối đa 100 calls: Sonnet gán nhãn và Opus final review, không điều tra
bằng tools. Nếu Sonnet trả kết quả không hợp lệ, không gọi Opus cho cặp đó.

Giá 0 trong mode này có nghĩa **chưa biết giá**, không có nghĩa inference miễn
phí. Call cost và cost estimate trong report giữ null. Token usage có thể thiếu
khi gateway có cache accounting riêng; dùng công cụ đo của operator để đối
chiếu bill thật. Hai key và call traces theo role giúp tách usage LLM/Agent.

Prepared inputs và kết quả pilot được lưu local trong
`artifacts/hhtech-cost-pilot-2026-10-29/`, không đưa dữ liệu thật vào Git.
Không tự retry/rerun batch; kiểm checkpoints và công cụ đo trước lượt mới.
