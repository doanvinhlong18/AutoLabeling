# Data Explorer — HTML tĩnh

**Để truy cập trực tiếp SQLite/JSON/JSONL trong `data/`, dùng web backend mới:**

```powershell
uv run --locked emlab serve-data --data-dir data --port 8787
```

Dashboard đại diện chạy riêng bằng `uv run --locked emlab serve-representatives --runs-dir data/representatives/runs --port 8788`, mở `http://127.0.0.1:8788`. Nó hiển thị aggregate và danh sách đại diện phân trang; tên và ID nguồn được che mặc định, chỉ hiện khi bật tùy chọn. Không có màn duyệt dữ liệu cũ. Mở `http://127.0.0.1:8787` để dùng Data Explorer độc lập. Web này đọc dữ liệu thật, không demo fallback,
không yêu cầu chọn/upload file. Xem [WEB.md](WEB.md).
Phần còn lại của tài liệu này chỉ mô tả **bản HTML offline cũ**.

Mở **`ui/index.html`** trực tiếp bằng Chrome hoặc Edge. Không cần Node, Python,
web server, API key, backend, CDN hoặc internet để sử dụng.

## Các màn hình

- **Tổng quan:** counts, phân bố doanh nghiệp theo kích thước corpus, tỷ lệ queries
  có retrieval hits và bốn cặp preview.
- **Khám phá cặp:** tìm kiếm, lọc evidence/quality flags, sắp xếp rank hoặc BM25,
  phân trang và so sánh hai record cùng source evidence/provenance.
- **Chất lượng dữ liệu:** QA được khai báo trong report, quality flags và source
  dispositions. Không chạy lại pipeline hoặc QA toàn dataset.
- **Artifacts:** inventory allowlisted và dung lượng được khai báo trong manifest.
  Không đọc SQLite hay tự động mở các sidecar nhiều GB.

## Mở dữ liệu thật

1. Nhấn **Mở snapshot local**, chọn thư mục
   `data/baseline/real_catalog_v0_published`. Thông báo “upload” của trình chọn thư
   mục là wording của browser: ứng dụng chỉ đọc File objects trên máy, không gửi đi.
2. UI đọc `manifest.json`, `profile.json`, `run_summary.json`, `dataset_qa.json`.
   Metadata tối đa **2 MiB/file**. Chỉ nhận `baseline_snapshot.v1` khai báo complete,
   `catalog_profile.v1`, `unlabeled` và `exploratory_not_gold`. Counts giữa các
   report và kích thước các file có mặt phải đối soát.
3. Tab **Khám phá cặp → Nạp preview cặp** đọc đầu `pair_bundles.jsonl`, tối đa
   **1.000 dòng / 24 MiB**, từng chunk 64 KiB. Không materialize toàn file.
   Dòng quá dài hoặc lỗi UTF-8 dừng preview; dòng JSON/schema/reference/scope sai
   hoặc trùng pair được bỏ qua và đếm, không echo giá trị lỗi.
4. Nhấn **Hiện nội dung nhạy cảm** và xác nhận nếu cần xem tên hàng, đơn vị, IDs,
   hashes, tenant và provenance. Khi bị che, tìm kiếm chỉ dùng mã cặp UI; không
   dò tên/tenant ẩn. `P-0001` là vị trí trong preview, không thay identity gốc.
5. Mở lại trang, đổi snapshot hoặc quay về demo sẽ reset nội dung nhạy cảm.

Không chọn `.partial`. Trạng thái complete và QA PASS là **khai báo trong report**;
UI không kiểm tra SHA-256, nguồn gốc publication, hoặc toàn bộ JSONL. Không đổi tên
attempt lỗi để dùng như snapshot published. Kích thước file khớp không chứng minh
nội dung toàn vẹn. UI không phải preflight authoritative thay thế CLI/Pydantic.

## Ranh giới và riêng tư

- Demo là fixture được tạo bằng code trong `demo.js`: tất cả số liệu, tên và IDs
  đều giả, không phải số liệu thực nghiệm hoặc dữ liệu doanh nghiệp.
- Raw input bất biến; UI không có thao tác ghi, export, gán nhãn hay đổi policy.
- Không có network requests, analytics, cookies, localStorage hoặc IndexedDB.
  CSP chặn `connect-src`; mọi assets đều local. Dữ liệu chỉ nằm trong bộ nhớ tab;
  không có đảm bảo secure erase đối với bộ nhớ/browser hoặc phần mềm bên ngoài.
- Tránh screenshot/chia sẻ màn hình sau khi mở dữ liệu nhạy cảm.
- Preview là **prefix theo thứ tự file**, không phải random sample hay held-out
  gold. Không dùng nó để chọn rules, prompts, thresholds hoặc checkpoints.
- BM25 thấp hơn là tốt hơn trong retrieval; không phải xác suất cùng identity.
  Coverage không phải recall. Tên lặp lại không tạo positive/negative labels.
- Không triển khai thêm normalization, extraction, splits, snapshots, labeling,
  training hoặc serving; chỉ visualize artifacts đã tồn tại.

## Kiểm thử

Runtime không cần Node. Nếu có Node 20+, chạy tests dùng fabricated fixtures:

```powershell
node --test .local-tests/ui.test.cjs
node --check ui/core.js
node --check ui/demo.js
node --check ui/app.js
```

Các tests kiểm tra hợp đồng, scope/reference/label guards, lỗi không lộ raw values,
UTF-8/CRLF, giới hạn stream, duplicates, masked search, XSS escaping và input bất biến.
