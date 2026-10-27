# DeepSeek API hay local cho pilot gán nhãn?

Khảo sát27/10/2026, Asia/Saigon. **Khuyến nghị dùng DeepSeek API cho pilot nhỏ nếu payload được phép gửi; local là phương án khi cần giữ dữ liệu trên máy.** Đây là đề xuất, chưa lựa chọn/call provider thay Sơn.

## Máy hiện tại

Đọc bằng Win32 CIM và `nvidia-smi`: GIGABYTE G5 MD, i5-11400H (6 cores/12 threads),15.78GiB RAM,RTX3050Ti Laptop4096MiB VRAM. Ollama chưa được tìm thấy trong PATH; chưa tải/chạy model hoặc đo tokens/s. D còn khoảng126.5GiB trống tại lúc kiểm.

Model local tham khảo: [Qwen3 4B Q4_K_M khoảng2.5GB weights](https://ollama.com/library/qwen3:4b), [8B khoảng5.2GB](https://ollama.com/library/qwen3:8b). Weights8B đã vượt4GiB VRAM; runtime/context còn cần bộ nhớ. 4B có thể thử context nhỏ hoặc CPU offload, nhưng chưa kiểm fit/tốc độ/chất lượng trên máy này. Không coi model4B local tương đương DeepSeek API hoặc hứa xong pilot trong một thời gian cụ thể.

## Chi phí API theo giả định hai stage

[Giá DeepSeek chính thức](https://api-docs.deepseek.com/quick_start/pricing/), đọc27/10: Flash peak cache-miss input **0.30USD/1M**, output **1.20USD/1M**; off-peak bằng một nửa. Alias hiện `deepseek-flash`, trang giá nêu DeepSeek-V4.1-Flash-1017. Giá/alias có thể đổi; kiểm lại trước run.

Giả định mỗi cặp: annotator1500input/200output; Agent review2000/300;20%ca khó thêm2calls, mỗi2000/300 → trung bình **4300input/620output**. Không giả cache hit. Thinking dài/retry/history lớn hơn giả định làm chi phí tăng.

| Cặp được xử lý, chưa phải nhãn resolved | Flash off-peak–peak (USD) |
|---:|---:|
| 50 |0.05085–0.10170 |
| 300 |0.30510–0.61020 |
| 4.801 |4.882617–9.765234 |

Công thức: `N*(4300*input_rate + 620*output_rate)/1_000_000`. Đây là estimate, không bill/measurement;300candidates không bảo đảm300resolved. Không quy đổi VND để tránh nhầm với tỷ giá hiện hành.

## Cách triển khai đề xuất

- Cùng một API key có thể phục vụ hai roles; prompts, stage outputs và chi phí vẫn tách. Hai roles cùng model không là hai nguồn độc lập và chưa chứng minh Agent cải thiện.
- Draft Flash/Flash dùng JSON, thinking disabled và temperature0. Agent thực hiện vòng JSON action/controller tools chỉ đọc; không sử dụng external web/search. Giới hạn nháp0.02USD/cặp,1USD/run; đây là cap cấu hình, **chưa phải quyền chi tiền/run thật được Sơn chốt**. Token/giá đều phải kiểm bằng pilot.
- Cho phép thay hai model trong config. Nếu thử Pro, điều chỉnh đơn giá ceiling theo trang giá hiện tại và chốt budget trước; không hứa Pro chính xác hơn khi chưa có evaluation.
- Payload runtime chỉ gồm guideline và name/trusted-unit/status/evidence aliases của hai phía, không gửi company/record IDs như metadata. Nội dung tên vẫn có thể là thông tin nghiệp vụ; người có quyền cần xác nhận trường/payload/provider cụ thể. Không tự coi provider là zero-retention hoặc dữ liệu đã được ẩn danh hoàn toàn.
- Key chỉ đọc từ `DEEPSEEK_API_KEY` khi chạy, không lưu vào config/run/log/Git và không cần gửi key trong chat. Ollama adapter gọi loopback, không cài/pull model tự động; operator cần bảo đảm server/model thực sự local.

**Nên làm trước:** khóa payload và giới hạn pilot, smoke nhỏ, chạy50development, đo tokens/latency/error/unknown/chi phí và công sửa nhãn. Chưa cần mua GPU, tải nhiều model hoặc chạy toàn4.801cặp để chứng minh cơ chế.

API references: [JSON Output](https://api-docs.deepseek.com/guides/json_mode/), [thinking mode](https://api-docs.deepseek.com/guides/thinking_mode/), [chat completions](https://api-docs.deepseek.com/api/create-chat-completion/), [Ollama chat](https://docs.ollama.com/api/chat).
