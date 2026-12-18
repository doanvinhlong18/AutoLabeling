# Bản đồ thư mục dữ liệu và output

Các đường dẫn dưới đây tính từ gốc repository. `data/` và `models/` bị Git ignore; chuyển nhánh Git **không** chuyển hoặc xóa nội dung của chúng. `<run-id>` là tên riêng của mỗi lần chạy.

| Thư mục | Vai trò trong luồng chọn đại diện |
| --- | --- |
| `data/baseline/real_catalog_v0_published/` | Snapshot catalog đã publish (`catalog.sqlite3`); nguồn đọc-only cho index và chọn đại diện. Không lấy dữ liệu từ `configs/experiments/`. |
| `models/multilingual-e5-small-avx2/` | Model ONNX đã chuẩn bị để build index khi cần; pipeline đại diện dùng bản model đã pin trong index để encode lại tên chuẩn hóa thành float32. |
| `data/indexes/catalog_hybrid_v1/` | Hybrid index đã publish, phải khớp snapshot/scope; chứa `semantic_model/` đã pin. Dùng cho preflight/model và retrieval tùy chọn, **không lấy vector i8 để chia cụm**. |
| `configs/experiments/catalog_hybrid_index_v1.json`, `configs/experiments/representatives_v2.json` | Cấu hình versioned cho index và đại diện; **không chứa dữ liệu đầu vào**. Config đại diện hiện giới hạn 500.000 dòng, 256 cụm, tối đa 50.000 đại diện. |
| `data/representatives/runs/<run-id>/` | Output `build-representatives`: `representatives.jsonl`, `clusters.jsonl`, `lineage.sqlite3` (input, đặc trưng, vector float32 mới, assignment), `metrics.json`, `config.json`, `manifest.json`. `<run-id>.partial/` là checkpoint chưa publish; không phải master đã xác nhận nghiệp vụ. |

Với output đại diện, `<run-id>.partial/` là run chưa hoàn tất; `<run-id>/` là run đã publish. Không dùng lại run ID hoặc ghi đè run có sẵn.

## Luồng chọn đại diện v2

`catalog.sqlite3` (snapshot bất biến) + model ONNX -> kiểm tra hoặc build hybrid index (chỉ build mới khi cần) -> preflight -> `build-representatives` đọc snapshot, trích xuất tín hiệu token/số/mã/đơn vị, encode tên thành float32 mới, fit/gán cụm theo vector tên và chọn đại diện theo quota + tín hiệu đặc trưng. Không có lệnh chia cụm riêng; đặc trưng số/mã/đơn vị **chưa dùng để gán cụm**.

Dùng `data/indexes/catalog_hybrid_v1/` nếu đã verify; không build đè. Run lịch sử `pilot-v2-500k-50k-fixed` dùng 64 cụm; config demo hiện tại là 256 cụm và cần run ID mới để tạo output theo cấu hình đó. Lệnh PowerShell từng bước: `docs/BAO_CAO_GIAI_DOAN_CHON_DAI_DIEN.md` mục 8.
