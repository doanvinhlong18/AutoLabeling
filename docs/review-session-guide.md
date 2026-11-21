# G04 — duyệt mù/assisted, timing và checkpoint

29/10/2026. Form mới dùng chung `review_session.py`. Không gọi API hoặc tự submit human
judgments. Blind và assisted vẫn là hai packet/protocol khác nhau, không chỉ ẩn bằng CSS.

## Chế độ mù và tương thích

- Blind renderer revalidate `ReviewPacket.v1(review_mode=blind_reference)` và exact
  record/evidence bindings; chỉ đưa records của assignment vào HTML. Không có machine
  proposals, reviewer khác hoặc gold judgments trong payload. Source text dùng textContent,
  JSON escaped và CSP hash, không trở thành instructions/HTML.
- Assisted mode giữ initial/post-Agent proposals, result hashes và packet/exposure binding.
  Không thể biến exposure cũ thành blind bằng đổi cờ UI. Review assignments phải kiểm tra
  lịch sử exposure bên ngoài form trước khi dùng làm independent reference.
- Submission JSON cũ giữ nguyên schema: `annotation_submission.v1` hoặc
  `assisted_review_submission.v1`. Timing/checkpoint là sidecars riêng, không thêm field
  làm hỏng importer v1. Giữ export timestamp/bytes khi judgments không đổi.
- Loader assisted vẫn kiểm digest/pin/packet, chấp nhận đúng hai HTML renderers đã biết:
  legacy không session và session mới, trong prompt protocol mà loader đang hỗ trợ.
  Arbitrary HTML dù được hash lại vẫn bị từ chối; đây không phải migration mọi prompt cũ.
  Old HTML/manifests không bị sửa; muốn UI mới thì render view fresh ở thư mục khác.

## Các thao tác mới

1. **Tự lưu nháp:** yêu cầu autosave mỗi 5 giây, ngoài các lần lưu theo thao tác. Browser
   có thể trì hoãn timer khi tab nền/sleep; đây không phải SLA chống mất điện. Có cảnh báo
   nếu storage/quota lỗi. Mỗi assignment chỉ nên mở một tab; chưa có lock nhiều tab.
2. **Tải checkpoint:** lưu `review_checkpoint.v1` gồm draft, timing và binding
   reviewer/packet/mode/task IDs. Browser có thể chặn download: kiểm file thực tế trong Downloads.
3. **Khôi phục checkpoint:** chọn file JSON <=2 MiB. Kiểm toàn bộ trước mutation; file
   khác assignment/mode hoặc timing/state sai bị từ chối, giữ draft đang có. Restore là
   thay local draft có chủ ý, không nhập judgments vào backend hoặc approve gold.
4. **Chọn file backup định kỳ:** dùng File System Access API khi browser hỗ trợ và người
   dùng tự chọn/cho quyền file. Ghi lần đầu rồi yêu cầu ghi khoảng mỗi 60 giây; timer có
   thể bị throttle. File handle không giữ sau reload, phải chọn lại. Không hỗ trợ/cancel/
   mất quyền thì giữ draft browser và nhắc tải checkpoint, không tự nhận đã backup.
5. **Xuất timing:** `review_timing.v1`, binding exact packet/reviewer/mode, từng task có
   wall_ms, active_ms, visits và bộ đếm thao tác chọn nhãn/lý do/accept/edit/save/cancel/
   prev-next. Visit được ghi khi đổi cặp; không log phím, tên hàng hoặc nội dung source.

Checkpoint không lặp raw names, evidence values hay machine explanations; nó vẫn chứa
quyết định nháp và task references, nên lưu trong storage được phép và ngoài Git.

## Cách hiểu timing

- Dùng `performance.now()` nếu có, fallback Date được gắn cờ và đếm clock rollback.
- Wall time là thời gian cặp đang mở trong phiên trang, gồm hidden/idle; không cộng
  thời gian browser đã đóng. Active time chỉ khi visible/focused và trong cửa sổ
  tương tác 30 giây. Đây là heuristic, không chứng minh reviewer đang đọc.
- Không dùng captured/export timestamp làm số giây đọc; timing cũ thiếu thì giữ thiếu,
  không đoán ngược. Draft từ form cũ có thể có decisions nhưng chưa có timing lịch sử.
- Khi đo công/cặp nghiệm thu phải join timing với judgments explicit đúng task/revision;
  không chia tổng thời gian cho toàn packet nếu mới duyệt một phần. Actions là thao tác
  quan sát được, không phải số quyết định đúng hoặc số gold.
- `validate_timing_binding` kiểm schema/mode/packet/reviewer/task IDs trước phân tích;
  sidecar local không được xác thực như đọc thật hay approval. G06a đã có báo cáo
  opt-in [calibration timing](calibration-timing-guide.md); store chưa tự nhập timing
  vào revisions. Báo cáo cumulative không tách được thời gian initial review.

## Kiểm tra trên máy reviewer

Native file picker, permission và direct-file storage phụ thuộc browser thực tế.
Kiểm autosave, checkpoint restore và timing bằng dữ liệu giả trên browser sẽ dùng.
Không ghi đè sealed artifacts hoặc dùng human judgments thật cho kiểm thử UI.
Báo cáo QA, ảnh và views của từng lần chạy nằm trong storage local đã ignore.
