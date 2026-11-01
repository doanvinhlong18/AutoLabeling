# 40 cặp kết quả cũ để duyệt trước hai lượt chạy mới

Ngày chuẩn bị: 30/10/2026, Asia/Saigon. Nhật ký `2026-10-30/K07`.
Không gọi API. Kết quả giữ nguyên từ run Sonnet 5.5 → Opus 5.5 ngày 29/10.

## Mở kết quả

Mở `data/annotation/comparison-40-2026-10-30/review/index.html` trên trình duyệt,
hoặc mở riêng `reviewer-01.html` cho Sơn và `reviewer-02.html` cho Long trong cùng
thư mục. Trang hiển thị tên/unit hai phía, nhãn Agent, nhãn LLM ban đầu và giải thích.

Chọn Đồng ý và tiếp hoặc Sửa nhãn rồi lưu. Cuối buổi chọn Hoàn tất và tải JSON;
có thể tải phần đã duyệt trước đó. Hai reviewer có packet/storage riêng, trang
không tự gửi kết quả. Giữ JSON xuất ra để nhập/đối soát sau. Đây là review assisted,
không phải initial blind reference và chưa phê duyệt gold.

## Danh sách đã khóa

- Nguồn: `data/annotation/labeling-timing-100-v1`, 100 cặp thử, 63 đủ review.
- Chọn SRS không hoàn lại 40/63, seed `20261030`, giữ thứ tự batch gốc khi hiển thị.
  Chọn theo chỉ số, không cân bằng hoặc ưu tiên nhãn; không ép chứa các cặp Agent đổi.
- Kết quả sau Agent: **34 unknown, 6 non_match, 0 match**; **2 cặp Agent đổi nhãn**.
  Ba cặp đổi nhãn còn lại trong run cũ không nằm trong tập 40 này.
- Không gồm 37 cặp lỗi kỹ thuật cũ. Đây là tập so sánh trên những cặp từng trả kết
  quả hợp lệ, không đại diện toàn pool hay tỷ lệ lỗi 37%. Không chọn lại tập vì kết
  quả người review/model không như mong đợi.
- Record identity, scope, evidence và result được giữ nguyên; `purpose=train` vẫn
  giữ nguyên, không đổi thành dev/test để vượt contract. Dữ liệu và packets ngoài Git.

Bundle tại `data/annotation/comparison-40-2026-10-30` gồm:

- `selection-manifest.json`: seed/frame, ordered item hashes, source/artifact pins.
- `batch.json`: 40 cặp với evidence, dùng làm đầu vào cho các lượt mới.
- `old-results.json`, `source-config.json`: nhãn gốc và cấu hình nguồn.
- `reviewer-01.json`, `reviewer-02.json`: packet nguồn của hai trang review.
- `review/`: trang index và hai HTML có thể mở offline.

Manifest pin: `f5796053f0b4be2e1170b63fd69054ea3210629a8851186c41fbcc7e0f730821`.
Chưa tạo setup live mới; selection manifest không thay cho launch manifest.

## Thứ tự theo yêu cầu mới nhất của người dùng

1. Người dùng xem/duyệt 40 kết quả cũ trước. Chưa tự chạy khi chưa hoàn tất bước này.
2. Chạy mới Sonnet → Opus trên đúng ordered item hashes của bundle.
3. Chạy mới Haiku → Sonnet trên đúng 40 cặp đó; mỗi run có ID/ledger/output riêng.

Đây là so **hai cấu hình pipeline** vì cả labeler và Agent đều thay đổi, không dùng
kết quả để quy riêng tác động Haiku so Sonnet. Nếu sau đó muốn tách riêng labeler,
thêm phép so với Agent cố định như protocol trước. Quyền model/key cần được kiểm
tra theo từng cấu hình, nhất là Opus sau khi người dùng cập nhật key cho Haiku/Sonnet.

Smoke chỉ kiểm binding; ít nhất hai lượt/cấu hình và tập confirmation riêng vẫn là
protocol đề xuất để đánh giá biến động/xác nhận. Chưa có lượt chạy mới, confirmation
hay blind reference trong task tạo bản xem này. Không gọi số nhãn người đã xem máy
là reference mù. Lưu exposure khi nhập các JSON review.

## Kiểm chứng

Đã kiểm batch/config nguồn khớp setup manifest, files run cũ khớp review manifest;
40 items unique và đúng thứ tự pin; mọi kết quả khớp nguyên bản; source validation
hai analyses mỗi cặp pass; hai packet có hash khác nhau; HTML qua HTTP có đúng 40
tasks, đủ initial/agent và đúng packet hash; source ledger hash không đổi.
Không sửa UI/runtime hay chạy lại pytest cho lần tạo artifact này.
