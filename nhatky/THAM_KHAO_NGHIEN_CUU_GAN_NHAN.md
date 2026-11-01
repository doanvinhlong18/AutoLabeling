# Hồ sơ tham khảo nghiên cứu cho hệ thống gán nhãn 10k

Ngày lập/đối chiếu nguồn: **30/10/2026 — Asia/Saigon — K35**.
Version `annotation-research.references.v1`. Phạm vi: 8 công trình đã chọn, không
phải systematic review. File này giải thích **tham khảo phần nào, từ nguồn nào,
vì sao phù hợp và áp dụng vào đâu**; không phải checklist thứ hai.

Liên quan: [checklist hệ thống10k](CHECKLIST_HE_THONG_GAN_NHAN_10K.md),
[phân tích nghiên cứu K33](../docs/research-annotation-policy.md),
[số đo pipeline hiện tại](../docs/archive/experiments/accelerated-sonnet40-results.md).

## Cách đọc và sử dụng để viết đồ án

- **Nội dung từ nghiên cứu:** điều tác giả định nghĩa, thực nghiệm hoặc báo cáo.
- **Vận dụng cho đồ án:** suy luận/lựa chọn của nhóm, cần thử trên dữ liệu của mình.
- **Trạng thái:** các đề xuất bên dưới chưa mặc nhiên được triển khai/nghiệm thu.
- Chỉ dẫn **trang PDF** tính từ trang đầu file là 1, có thể khác số trang in của
  proceedings hoặc bản reprint. Tên mục/phiên bản là mốc kiểm chính.
- Link trỏ bài gốc, proceedings hoặc HTML do tác giả/arXiv cung cấp, không dùng
  blog làm căn cứ. Không sao chép dài nguyên văn; phần mô tả được diễn giải lại.

## Bảng tra nhanh

| ID | Công trình | Phần tham khảo chính | Áp dụng vào |
|---|---|---|---|
| R01 | Fellegi & Sunter 1969 | Abstract; §2 về quyết định linkage | Ba nhãn và vùng chưa quyết định |
| R02 | SelectiveNet 2019 | §2; Figure 2 | Đo risk–coverage |
| R03 | Snorkel 2017 | §2.1; §2.2 | Rule abstain, noise, tương quan nguồn |
| R04 | Entity Matching using LLMs 2025 | §3; §4.1; §4.2; §5 | Prompt, examples/rules và chi phí |
| R05 | Labeling Training Data for EM 2026 v2 | §2.2–2.4; §4.4; §6 | Labeler-only, review optional, giới hạn |
| R06 | WDC Products 2024 | §2; §3.5; §3.6 | Ca khó, split và cấu trúc mẫu |
| R07 | Huang và cộng sự 2024 | §2–3; Table 3; Figure 1 | Đo sửa có ích/có hại của Agent |
| R08 | Self-Refine 2023 | §2; Algorithm 1; §3; Table 1 | Thử feedback cụ thể, có giới hạn |

## R01 — A Theory for Record Linkage

**Thông tin:** Ivan P. Fellegi, Alan B. Sunter. JASA 64(328), 1183–1210, 1969.
DOI `10.1080/01621459.1969.10501049`.
**Nguồn:** [publisher](https://www.tandfonline.com/doi/full/10.1080/01621459.1969.10501049),
[bản reprint toàn văn](https://www.cs.cornell.edu/~shmat/courses/cs6434/fellegi-sunter.pdf).

- **Phần tham khảo:** Abstract, trang PDF 1; §2 bắt đầu trang PDF 2, định nghĩa
  matched/unmatched sets, ba quyết định và optimal linkage rule.
- **Nội dung sử dụng:** phân biệt link/non-link/possible-link; giảm xác suất chưa
  quyết định trong khi giữ mức lỗi quy định.
- **Vì sao áp dụng:** pipeline cần quyền trả unknown nhưng cũng phải tạo đủ quyết
  định hữu ích. Chỉ tối đa abstention sẽ không giúp hoàn thành dữ liệu huấn luyện.
- **Vận dụng:** giữ 3 nhãn; phân biệt unresolved với lỗi kỹ thuật; đo coverage và lỗi,
  không đặt quota ép unknown thành resolved. Liên quan **SYS-01/04/07**.
- **Giới hạn:** possible-link là quyết định xử lý, không một loại entity vật lý.
  Không tự chuyển theorem thành ngưỡng confidence của API hoặc policy SKU.

## R02 — SelectiveNet: A Deep Neural Network with an Integrated Reject Option

**Thông tin:** Yonatan Geifman, Ran El-Yaniv. ICML 2019, PMLR 97:2151–2159.
**Nguồn:** [trang proceedings](https://proceedings.mlr.press/v97/geifman19a.html),
[PDF](https://proceedings.mlr.press/v97/geifman19a/geifman19a.pdf).

- **Phần tham khảo:** §2, trang PDF 2: mô hình dự đoán/selection và định nghĩa
  coverage, selective risk; Figure 2, trang PDF 7: đường risk–coverage.
- **Nội dung sử dụng:** đánh giá đồng thời vùng nhận dự đoán và lỗi trên vùng đó.
- **Vì sao áp dụng:** hệ thống trả gần hết unknown có thể ít sai trên số nhãn còn
  lại nhưng vẫn không hữu ích cho mục tiêu 10k.
- **Vận dụng:** báo resolved coverage, lỗi theo nhãn người và unknown mà người
  vẫn kết luận được; so cấu hình ở mức chất lượng chấp nhận. **SYS-04/07**.
- **Giới hạn:** mượn cách đánh giá, không triển khai kiến trúc SelectiveNet hoặc
  coi confidence tự khai đã calibrated. Không có một unknown ratio chuẩn chung.

## R03 — Snorkel: Rapid Training Data Creation with Weak Supervision

**Thông tin:** Alexander Ratner, Stephen H. Bach, Henry Ehrenberg, Jason Fries,
Sen Wu, Christopher Ré. PVLDB 11(3):269–282, 2017. DOI `10.14778/3157794.3157797`.
**Nguồn:** [PDF của PVLDB](https://www.vldb.org/pvldb/vol11/p269-ratner.pdf).

- **Phần tham khảo:** §2.1, trang PDF 4: labeling functions được trả nhãn hoặc
  abstain; §2.2, trang PDF 5: generative model kết hợp nguồn có noise/tương quan.
- **Nội dung sử dụng:** rule là nguồn yếu có phạm vi giới hạn, không phải ground truth.
- **Vì sao áp dụng:** profile/regex không nhận được thuộc tính là hạn chế của nguồn
  kiểm; không tự chứng minh cặp hàng không thể được người/LLM phân loại.
- **Vận dụng:** giữ proposal và verification flags riêng; đo false holds và
  không coi nhiều nguồn tương quan cùng nhãn là gold. **SYS-01/03/04**.
- **Giới hạn:** chưa cài Snorkel/generative label model. Role verifier hiện tại
  không mặc nhiên thỏa các giả định của mô hình trong bài.

## R04 — Entity Matching using Large Language Models

**Thông tin:** Ralph Peeters, Aaron Steiner, Christian Bizer. EDBT 2025.
DOI `10.48786/edbt.2025.42`.
**Nguồn:** [proceedings PDF](https://openproceedings.org/2025/conf/edbt/paper-81.pdf),
[HTML arXiv:2310.11244v4](https://arxiv.org/html/2310.11244v4).
Năm xuất bản lấy từ EDBT; số mục đối chiếu thêm HTML v4 của tác giả, không dùng v3.

- **Phần tham khảo:** §3: zero-shot prompt; §4.1: in-context examples;
  §4.2: textual matching rules; §5: cost/runtime.
- **Nội dung sử dụng:** prompt phù hợp phụ thuộc model/dataset; examples và rules
  là những yếu tố cần thực nghiệm.
- **Vì sao áp dụng:** hiện guideline dài và profile hẹp có thể làm model quá dè
  dặt; cần so với hướng dẫn gọn trên cùng dữ liệu.
- **Vận dụng:** ablation policy ngắn → examples/rules liên quan; đo chất lượng,
  input/output và latency, không chỉ nhìn unknown giảm. **SYS-02/04/07**.
- **Giới hạn:** không khẳng định prompt gọn luôn tốt hơn; kết quả model của bài
  không xếp hạng Sonnet/Opus hiện dùng hoặc quy định required SKU của mình.

## R05 — Labeling Training Data for Entity Matching Using Large Language Models

**Thông tin:** Aaron Steiner, Christian Bizer. Preprint arXiv:2606.28823,
**v2 ngày 05/10/2026**.
**Nguồn:** [toàn văn v2](https://arxiv.org/html/2606.28823v2).
Không trộn số liệu v1 với v2; không giả định preprint đã phản biện.

- **Phần tham khảo:** §2.2: pair selection; §2.3/Listing 1: JSON nhãn ngắn;
  §2.4: review/post-processing và confidence; §4.4/Table 5: kết quả lọc;
  §6: giới hạn thực nghiệm.
- **Nội dung sử dụng:** teacher trả binary; confidence bị bỏ do nhiễu; review/lọc
  không cải thiện đều mọi task; nghiên cứu teacher–student trên 8 benchmarks.
- **Vì sao áp dụng:** bài gần trực tiếp quy trình candidate→LLM→review của đồ án;
  cần kiểm lợi ích Agent và chọn mẫu trước khi trả phí cho 10k.
- **Vận dụng:** baseline labeler-only, JSON compact, reviewer optional; so cùng
  dữ liệu/settings và tính toàn bộ calls/chi phí. **SYS-02/03/04/05/07**.
- **Giới hạn:** benchmark binary khác tri-state SKU; pool tương đối dày matches,
  mỗi set teacher-label một lượt. Không bắt chước binary để ép evidence thiếu,
  không dùng student performance để tự công nhận machine labels là gold.

## R06 — WDC Products: A Multi-Dimensional Entity Matching Benchmark

**Thông tin:** Ralph Peeters, Reng Chiz Der, Christian Bizer. EDBT 2024.
DOI `10.48786/edbt.2024.03`.
**Nguồn:** [proceedings PDF](https://openproceedings.org/2024/conf/edbt/paper-14.pdf),
[benchmark của nhóm tác giả](https://webdatacommons.org/largescaleproductcorpus/wdc-products/index.html).

- **Phần tham khảo:** §2, PDF 2–3: corner cases/unseen entities;
  §3.5, PDF 5: splitting; §3.6, PDF 6: pair generation.
- **Nội dung sử dụng:** phân tầng độ khó/unseen và tách record offers giữa splits.
- **Vì sao áp dụng:**40 cặp hiện không có reference match; accuracy/coverage một
  phía không phản ánh khả năng tạo bộ dữ liệu cân nhắc đủ trường hợp.
- **Vận dụng:** bổ sung candidates match/hard để người xác minh; giữ exposure,
  record/group reservations và kiểm overlap. **SYS-04/05/09**.
- **Giới hạn:** retrieval chỉ tìm ứng viên, không xác nhận label. Record-disjoint
  không tự là identity-disjoint; không sao chép class ratios sang corpus doanh nghiệp.

## R07 — Large Language Models Cannot Self-Correct Reasoning Yet

**Thông tin:** Jie Huang và cộng sự. ICLR 2024.
**Nguồn:** [proceedings](https://proceedings.iclr.cc/paper_files/paper/2024/hash/8b4add8b0aa8749d80a34ca5d941c355-Abstract-Conference.html),
[PDF](https://proceedings.iclr.cc/paper_files/paper/2024/file/8b4add8b0aa8749d80a34ca5d941c355-Paper-Conference.pdf).

- **Phần tham khảo:** §2, PDF 2: internal/external feedback; §3/Table 3, PDF 3–4:
  intrinsic correction; Figure 1, PDF 6: các hướng đổi đúng/sai.
- **Nội dung sử dụng:** self-correction không có external feedback có thể hạ chất
  lượng reasoning; cần đếm sửa có ích và sửa có hại riêng.
- **Vì sao áp dụng:** hai role cùng Sonnet không tự là hai nguồn xác minh độc lập;
  hiện Agent đã hạ một số nhãn mà chưa có human reference để kiểm đúng/sai.
- **Vận dụng:** đo trước/sau Agent theo người và cùng budget; không dùng số patch
  hoặc model đồng thuận làm accuracy. **SYS-03/04/07**.
- **Giới hạn:** bài về reasoning, không chứng minh matching Agent luôn kém.
  Controller feedback của mình cũng khác intrinsic correction thuần túy.

## R08 — Self-Refine: Iterative Refinement with Self-Feedback

**Thông tin:** Aman Madaan và cộng sự. NeurIPS 2023.
**Nguồn:** [proceedings](https://papers.neurips.cc/paper_files/paper/2023/hash/91edff07232fb1b55a505a9e9f6c0ff3-Abstract-Conference.html),
[PDF](https://papers.neurips.cc/paper_files/paper/2023/file/91edff07232fb1b55a505a9e9f6c0ff3-Paper-Conference.pdf).

- **Phần tham khảo:** §2, PDF 2–4 và Algorithm 1, PDF 3: vòng generation/feedback/refine,
  điều kiện dừng; §3/Table 1, PDF 4–5: đánh giá theo task.
- **Nội dung sử dụng:** feedback/refinement có lợi trong các task được thử; feedback
  cụ thể, có thể hành động và vòng lặp có điều kiện dừng là thành phần phương pháp.
- **Vì sao áp dụng:** cần xét bằng chứng có lợi cho reviewer, không chỉ chọn nguồn
  phản đối Agent. Khác task/prompt có thể cho kết quả khác.
- **Vận dụng:** thử challenge có issue/ref cụ thể, cap vòng/calls, đo lợi ích thực
  so với labeler-only; không mặc định bật cho mọi cặp. **SYS-03/07**.
- **Giới hạn:** chưa có bằng chứng chuyển mức cải thiện sang entity matching của
  mình; không nhập vòng lặp không giới hạn hoặc explanation dài vào pipeline.

## Liên kết nghiên cứu → quyết định → bằng chứng cần thu

| Quyết định đề xuất của nhóm | Cơ sở tham khảo | Vì sao hợp bài toán | Cách kiểm ở đồ án |
|---|---|---|---|
| Giữ 3 nhãn, giảm unknown không cần thiết | R01/R02 | Tên hàng có thể thiếu evidence, nhưng vẫn cần yield | Người review resolved/unknown; coverage và lỗi theo lớp |
| Verifier thiếu coverage chỉ là cờ, không tự là nhãn sai | R03; suy luận kỹ thuật của nhóm | Pattern hẹp không bao quát ngôn ngữ tên hàng | Sample role-unverified; false holds so với người |
| Prompt/schema gọn, examples liên quan | R04/R05 | Chi phí request lớn và nhiều điều kiện có thể ảnh hưởng quyết định | Cùng pairs/settings, so quality/token/latency |
| Labeler-only là baseline thật | R05/R07/R08 | Chưa chứng minh lợi ích trả thêm một lượt Agent | Không gọi/fake Agent; so trước/sau, cả harm và benefit |
| Agent có điều kiện, feedback cụ thể, có cap | R07/R08; routing là thiết kế của nhóm | Chỉ đáng gọi khi có khả năng giải quyết điểm rủi ro | Reference cả routed/non-routed, cost và missed errors |
| Tập kiểm có match/hard/unseen, split có truy vết | R06 | Bộ40 không kiểm được lớp match và có exposure | Nhãn người, class counts, overlap/exposure audit |
| Machine-labeled và gold tách biệt | R03/R05 + protocol riêng của nhóm | Utility huấn luyện không là chứng nhận từng nhãn | Human review/QA, versioned gold release |

“Vận dụng” không có nghĩa đã đạt. Mapping SYS chỉ vị trí cần triển khai/đánh giá;
trạng thái thật xem checklist và nhật ký, không tick hoàn thành từ việc tìm được paper.

## Các lựa chọn không được trình bày như kết luận của literature

- Identity sellable SKU/pack, các thuộc tính bắt buộc, đơn vị nào đáng tin và
  commodity/generic path là policy nghiệp vụ của nhóm, chưa được 8 paper này quy định.
- Cách lưu tenant/record hash/span, role key, caps, batch ≤100, resume, UI 10k và
  quota 10k gold là yêu cầu/thiết kế hệ thống của đề tài, không trích thành định luật.
- Không có căn cứ ở đây quy định unknown phải dưới 10% hay 30%, hoặc SO 97,5% đồng
  thuận Codex là accuracy thật. Không lấy confidence tự khai để tự đặt ngưỡng chấp nhận.
- Không kết luận thiếu regex anchor là claim sai; cũng không suy mọi claim LLM đúng.
- Không dùng paper làm quyền gọi API hoặc phê duyệt gold; vẫn theo nguồn, budget,
  reference, review và QA đã chốt. Các phép thử/cấu hình mới phải có version riêng.

## Quy tắc cập nhật hồ sơ tham khảo

1. Thêm/sửa nguồn phải ghi ngày, phiên bản bài, mục/bảng/trang đã đọc và nội dung đổi.
2. Tách phát hiện của tác giả với diễn giải áp dụng; ưu tiên nguồn gốc và đối chiếu
   nguồn trái chiều. Thông tin abstract/cache khác full version phải kiểm lại.
3. Khi áp dụng thật, dẫn task/commit và kết quả đo. Khi bỏ phương án, ghi lý do;
   không xóa nguồn hoặc sửa nhật ký cũ để biến đề xuất thành kết quả đã được kiểm chứng.
4. Chỉ lưu ghi chú/bibliography trong Git, không đưa PDF tải về, raw business rows,
   credentials hoặc outputs/dataset thật vào hồ sơ này.
