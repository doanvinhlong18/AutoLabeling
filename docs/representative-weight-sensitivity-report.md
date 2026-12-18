**Thực nghiệm ngày 04/12/2026 chưa cho thấy tổng trọng số 1,20 có ưu thế rõ ràng so với tổng 1,00 khi giữ nguyên tỷ lệ sáu thành phần.** Bao phủ tín hiệu đạt 77,6127% và 77,6094%, chênh 0,0033 điểm phần trăm theo chiều 1,20 trừ 1,00. Khoảng tin cậy 95% của chênh lệch là [-0,0204, 0,0289] điểm phần trăm và chứa 0.

Nguồn là run đã hoàn tất `pilot-v2-500k-50k-fixed`, gồm 500.000 dòng nguồn và 491.637 input duy nhất. Manifest và checksum được xác minh trước khi chạy. Giữ riêng 49.341 input bằng hash nhóm `normalized_name`, còn 442.296 input được phép tham gia chọn. Mọi bản ghi cùng tên chuẩn hóa, kể cả khác scope hoặc unit, đều vào cùng một phía. Đánh giá 8.192 input theo priority cố định từ phía dành riêng, phủ đủ 64 cụm. Đối soát trực tiếp xác nhận không có input dành riêng trong hợp các tập đại diện của bảy cấu hình.

Mỗi cấu hình chọn đúng 50.000 đại diện. Vector, assignment K=64 lịch sử, quota từng cụm, cách tạo candidate pool và seed phá hòa được cố định. Đại diện đầu của mỗi cụm được giữ giống nhau vì sáu trọng số D chỉ áp dụng từ suất thứ hai. Phép chia phạt/thưởng trong cấu hình kiểm soát cũng chỉ áp dụng từ suất thứ hai.

Chỉ số chính được ghi vào `protocol.json` trước khi chạy. Với mỗi loại tín hiệu, tính tỷ lệ phần tử của từng input đánh giá xuất hiện trong tập đại diện, lấy trung bình trên những input có tín hiệu đó, rồi lấy trung bình đều sáu loại token, bigram, số, số-unit, mã và trusted unit. Khoảng cách cosine được tính tới đại diện gần nhất trên toàn bộ 50.000 đại diện. Khoảng tin cậy dùng bootstrap ghép cặp theo 64 cụm, 2.000 lần lấy mẫu, seed 20261205. Đây là các chỉ số proxy về bao phủ và đa dạng.

| Cấu hình | Bao phủ tín hiệu ↑ | Cosine p90 ↓ | Giữ lại so với tổng 1,20 | Tên dưới 2 token |
| --- | ---: | ---: | ---: | ---: |
| Sáu trọng số, tổng 0,80 | 77,6294% | 0,074625 | 96,750% | 0,340% |
| Sáu trọng số chuẩn hóa, tổng 1,00 | 77,6094% | 0,074534 | 98,528% | 0,418% |
| Sáu trọng số gốc, tổng 1,20 | 77,6127% | 0,074508 | 100,000% | 0,494% |
| Sáu trọng số, tổng 1,40 | 77,6324% | 0,074540 | 98,674% | 0,694% |
| Sáu trọng số, tổng 1,60 | 77,6266% | 0,074514 | 98,008% | 0,752% |
| Tổng 1,00 và chia phạt/thưởng cho 1,20 | 77,6127% | 0,074508 | 100,000% | 0,494% |
| Bốn trọng số đầu, bỏ bigram/unit, tổng 1,00 | 77,7097% | 0,074594 | 79,674% | 0,900% |

Các cấu hình tổng 0,80–1,60 cùng giữ tỷ lệ sáu trọng số ban đầu và giữ nguyên các hệ số phạt/thưởng. Bao phủ cao nhất trong nhóm này là tổng 1,40, đạt 77,6324%. Tất cả so sánh bao phủ của năm mức thang điểm với tổng 1,20 đều có khoảng tin cậy chứa 0. Dãy thử này chưa xác lập được một mức tổng tối ưu.

Chuẩn hóa riêng sáu trọng số thay 736/50.000 đại diện, tương đương 1,472%. Cosine p90 thay từ 0,074508 lên 0,074534. Khoảng tin cậy của chênh lệch khoảng cách cosine trung bình cũng chứa 0. Số đại diện có tên dưới 2 token giảm từ 247 xuống 209.

Gọi P là tổng phạt và F là thưởng tần suất. Từ suất thứ hai, điểm chọn có dạng

```text
S_1.2 = D_1.2 - P + F
S_1.0 = D_1.2/1.2 - P + F
      = (D_1.2 - 1.2*P + 1.2*F)/1.2
```

Chia riêng D cho 1,20 làm phạt và thưởng mạnh thêm 20% so với đa dạng. Trong cấu hình kiểm soát, chia đồng thời D, P và F cho 1,20 tạo điểm bằng `S_1.2/1.2`. Thực nghiệm xác nhận toàn bộ 50.000 đại diện và thứ tự chọn trùng nhau khi giữ cùng đại diện đầu mỗi cụm. Tổng 1,20 thể hiện một thang tương đối với phạt/thưởng trong hàm chọn.

Trong 442.296 input được phép chọn có 9.763 tên dưới 2 token, 0 tên dài hơn 512 ký tự, 0 input vượt ngưỡng outlier 0,80 và 4.250 input có `duplicate_count > 1`. Các thành phần thực sự có thể tạo khác biệt khi đổi thang điểm được xác định bằng những số đếm này.

Bỏ hai trọng số bigram và trusted unit làm tỷ lệ thành phần cũng đổi. Cấu hình bốn trọng số giữ 79,674% đại diện của tổng 1,20 và đạt bao phủ 77,7097%. Khoảng tin cậy 95% của chênh lệch bao phủ vẫn chứa 0. Bao phủ vocabulary trusted unit giảm từ 87,50% xuống 83,48%. Bao phủ vocabulary bigram giảm từ 41,4560% xuống 41,2407%. Các tín hiệu khác có thể tăng, thể hiện sự đánh đổi khi thêm hai thành phần.

| Tín hiệu | Tổng 1,20, trung bình theo dòng | Tổng 1,00 chuẩn hóa | Bốn trọng số |
| --- | ---: | ---: | ---: |
| tokens | 85,7395% | 85,7329% | 85,7934% |
| ngrams | 53,1759% | 53,1800% | 53,0785% |
| numbers | 88,4165% | 88,4260% | 88,6153% |
| number_units | 92,0277% | 92,0277% | 92,4180% |
| codes | 46,6855% | 46,6585% | 46,8534% |
| unit | 99,6311% | 99,6311% | 99,4993% |

Kết quả dùng tâm cụm lịch sử K=64, học trên mẫu 8.192 vector trước khi chia tập dành riêng. Mẫu dành riêng tách bước chọn đại diện. Cấu hình làm việc hiện tại dùng K=256 và học tâm trên toàn bộ vector, nên cần đo lại nếu muốn kết luận cho cách đó. Khoảng tin cậy hiện tại có điều kiện theo một phép chia nhóm tên và hình học cố định. Các chỉ số chưa đo chất lượng matching hoặc đánh giá chuyên gia. Việc khảo sát nhiều mức thang điểm mang tính thăm dò.

Có thể dùng đoạn sau trong báo cáo

> Bộ trọng số sáu thành phần được đặt theo heuristic, có tổng 1,20. Trong thực nghiệm kiểm soát trên 491.637 input, mỗi cấu hình chọn 50.000 đại diện và được đánh giá trên 8.192 input thuộc các nhóm tên dành riêng. Cấu hình tổng 1,20 và cấu hình chuẩn hóa tổng 1,00 đạt bao phủ lần lượt 77,6127% và 77,6094%. Chênh lệch 0,0033 điểm phần trăm có khoảng tin cậy 95% [-0,0204, 0,0289] điểm phần trăm. Kết quả chưa chứng minh ưu thế của tổng 1,20. Chuẩn hóa riêng trọng số làm thay đổi tương quan với phạt/thưởng và thay 736 đại diện. Khi chia đồng thời các thành phần điểm và giữ đại diện đầu mỗi cụm, kết quả chọn trùng khớp hoàn toàn.

Bộ tính điểm có cache đã tái tạo đúng thứ tự toàn bộ 50.000 đại diện của run gốc, sai số điểm cặp bằng 0 trong phần đối chiếu trực tiếp. Bộ test của repo đạt 48/48 và Ruff đạt. Thời gian thực nghiệm chính là 620,219 giây. Sau khi hoàn tất, checksum, hash tập/thứ tự chọn, chỉ số và khoảng tin cậy đã được tính lại từ artifact để đối soát.

Script và kiểm tra dữ liệu giả nằm trong repo. [Script thực nghiệm](../scripts/evaluate_representative_weights.py) [Kiểm tra](../tests/test_representative_weight_experiment.py)

Các artifact cục bộ nằm tại `data/representatives/experiments/weight-scale-20261204/`, gồm `protocol.json`, `results.json`, `paired_metrics.npz`, `selections.json`, `population_diagnostics.json` và `checksums.json`. Hash SHA-256 của script đã chạy là `ba003866a80c428fb3052036efa8a68ed7b40df651f3c659b50f4007d1107b66`.

Tái lập từ root repo bằng một thư mục output mới

```powershell
uv run --locked --group semantic python scripts/evaluate_representative_weights.py `
  --source data/representatives/runs/pilot-v2-500k-50k-fixed `
  --output data/representatives/experiments/weight-scale-reproduction `
  --queries 8192
```
