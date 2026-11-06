# Pilot development 360 cặp

Pilot so hai lượt Sonnet baseline, baseline cộng rule, và rule cộng Agent Sonnet
chạy chọn lọc. Tập này dành cho hiệu chỉnh pipeline. Giữ riêng khi chuẩn bị
held-out và release.

## Chạy và xuất nhãn mặc định

Tại thư mục repo, PowerShell dùng môi trường uv tự quản lý.

```powershell
.\scripts\Run-DevelopmentPilot.ps1
.\scripts\Run-DevelopmentPilot.ps1 -Live
```

Lệnh đầu kiểm offline và chuẩn bị gói mù nếu chưa có. Lệnh thứ hai tính phí,
dùng `API_KEY_LLM` cho hai baseline và `API_KEY_AGENT` cho Agent. Hai model
đều là `claude-sonnet-5-5`. Tối đa 720 lượt baseline và 360 lượt Agent cho
360 cặp. Mỗi lượt có đúng một lần thử. Lỗi kỹ thuật lưu riêng. Dùng Ctrl+C để
dừng rồi chạy lại cùng lệnh để tiếp tục từ SQLite. Lượt đã lưu intent và chưa
có kết quả cuối được ghi là gián đoạn, tránh tự gửi lại lượt có thể đã tính phí.

Pilot gửi yêu cầu tắt extended thinking. Adapter đọc phần câu trả lời `text`
trong phản hồi HHtech và đếm toàn bộ token gateway báo. Timeout của lượt gọi
là 120 giây. Khi dừng ở provider, terminal hiển thị mã lỗi chuẩn hóa của lượt
cuối để đối chiếu checkpoint.

Pilot dự phòng thêm 4.096 input token mỗi lượt để chứa tiền tố phát sinh ở
gateway. Phần dự phòng nằm trong trần tổng token của mỗi phase. Ledger ghi
số token thực tế khi gateway trả đủ usage trong giới hạn.

Lỗi mạng tạm thời được lưu rồi tiếp tục sang cặp kế. Launcher dừng khi có 3
lỗi tạm thời liên tiếp hoặc 10 lỗi tạm thời trong cùng lượt chạy. Lỗi key,
thanh toán, ngân sách và phản hồi sai định dạng cần kiểm tra trước khi tiếp tục.
Xem tiến độ từ SQLite ngay trong hoặc sau khi chạy bằng lệnh offline:

```powershell
.\scripts\Run-DevelopmentPilot.ps1 -Status
```

Khi benchmark hoàn tất, lệnh `-Live` tự xuất
`artifacts/development-pilot-360-v2/run/resolved-machine.json` từ kết quả
rule + Agent. File chỉ chứa `match` và `non_match`, kèm nguồn nhãn và provenance
development. Nhãn `unknown`, các cặp bị lọc và lỗi kỹ thuật vẫn được đếm trong
metadata và lưu ở kết quả gốc. Bản xuất dùng nhãn máy theo quyết định của nhóm.
Các phép đo độ chính xác theo nhãn người cần tham chiếu riêng.

## Duyệt mù khi cần đo chất lượng

Output mặc định nằm trong `artifacts/development-pilot-360-v2/`.
Mỗi người mở `review.html` trong thư mục reviewer của mình. Khi chia sẻ cho Long,
chỉ gửi thư mục `reviewer-02`. Khi xong, đặt hai JSON đã nộp vào
`submissions/reviewer-01.json` và `submissions/reviewer-02.json`. Có thể
đặt timing tương ứng với hậu tố `-timing.json`. Chạy:

```powershell
.\scripts\Run-DevelopmentPilot.ps1 -Evaluate
```

Nếu có bất đồng, hai người mở `adjudication/review.html`, đối chiếu bằng chứng,
lưu quyết định chung vào `submissions/adjudication.json` rồi chạy lại. Giữ
`unknown` khi bằng chứng chưa đủ. Báo cáo cuối nằm ở `evaluation.json`.
Tính agreement trước adjudication, coverage, số nhãn thêm đúng/sai, nhãn đúng bị
mất, biến động baseline, và số lượt/token/thời gian provider. Chi phí VND đối
chiếu bằng đồng hồ của người dùng.

## Phạm vi và cách đọc kết quả

- Rút 150 cặp ngẫu nhiên từ frame trước lọc, sau đó chọn 60 cặp có tín hiệu
  chuẩn hóa, 75 ứng viên non-match khó và 75 ứng viên match khó. Manifest ghi
  quota, thiếu hụt, kênh, và digest. Selection lưu reason, khung, seed trong
  launch và xác suất chọn có điều kiện theo lượt rút.
- Frame dùng nhóm development từ workset đã pin, loại nhóm reservation đã biết.
  Kênh bổ sung gồm mã model tường minh và n-gram ký tự, trên bản ghi development
  đã qua kiểm. Cần rà thêm SKU thật giao với held-out sau khi có review.
- Gói mù dùng thứ tự riêng theo reviewer, mã cặp trung tính và tên/unit có nguồn.
  Nhãn máy, tầng và kênh ở hồ sơ coordinator riêng.
- Rule thử nghiệm chỉ tự đề xuất non-match trong ca dung tích đồ uống xung đột
  rõ và phần tên còn lại khớp chặt. Agent chỉ nhận proposal unknown đủ điều kiện,
  policy nhóm hàng và kết quả đối chiếu thuộc tính offline. Kết quả qua kiểm
  tham chiếu nguồn và mâu thuẫn định lượng trước khi dùng vào phép so.
- Nhánh ngẫu nhiên dùng để ước lượng trong frame đã khóa. Nhóm chủ đích chẩn đoán
  khi tín hiệu có mặt. Khoảng tin cậy bootstrap theo nhóm được báo khi đủ nhóm
  và có biến thiên. Trường hợp hiếm hoặc biên cần đợt xác nhận riêng.
- Báo cáo bật cờ khi cần audit thêm, mở rộng mẫu hoặc thử kênh đa ngôn ngữ.
  Coordinator lập đợt tiếp theo riêng, gồm cả đợt xác nhận độc lập nếu pilot đạt
  tiêu chí. Các mốc 5%/10% của K54 dùng khi có tham chiếu người.
