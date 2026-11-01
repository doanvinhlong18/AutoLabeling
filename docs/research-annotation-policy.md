# Cơ sở nghiên cứu và đề xuất sửa quy trình gán nhãn

Ngày tìm/kiểm nguồn: **30/10/2026 — K33**. Phạm vi: tìm có mục tiêu 8 công trình,
không là systematic review. Ưu tiên bài gốc và proceedings; không lấy blog tóm tắt
làm bằng chứng. Đây là đề xuất, chưa thay policy/runtime hoặc bật API10k.

## Nhận định để thảo luận

Nên giữ khả năng không kết luận nhưng tối ưu cả coverage và lỗi, thay vì coi nhiều
unknown là an toàn hoặc tự ép giảm unknown. Đề xuất cho đồ án là **semantic labeling
có kiểm nguồn + trạng thái verification riêng + review người**, với Agent là thành
phần cần chứng minh giá trị. Những thay đổi cụ thể bên dưới là suy luận ứng dụng,
không phải quy chuẩn SKU mà các bài báo đã chứng minh cho dữ liệu của mình.

## Tám công trình và mức áp dụng

### 1. Fellegi & Sunter — A Theory for Record Linkage, JASA 1969

- Nguồn: [bài gốc, bản reprint](https://www.cs.cornell.edu/~shmat/courses/cs6434/fellegi-sunter.pdf),
  [publisher/DOI](https://www.tandfonline.com/doi/full/10.1080/01621459.1969.10501049).
- **Kết quả gốc:** ba quyết định link, non-link, possible-link; tối thiểu hóa vùng
  chưa quyết định ở các mức lỗi đã quy định. Xem abstract và phần optimal linkage rule.
- **Suy ra cho đồ án:** ba nhãn có cơ sở về quyết định, nhưng unknown không nên là
  nơi gom mọi lỗi công cụ. Mục tiêu là ít abstention không cần thiết khi vẫn kiểm lỗi.
- **Giới hạn:** lý thuyết xác suất record linkage; không tự cấp ngưỡng cho LLM hoặc
  một checklist thuộc tính bắt buộc đối với hàng hóa Việt Nam.

### 2. Geifman & El-Yaniv — SelectiveNet, ICML 2019

- Nguồn: [PMLR 97:2151–2159](https://proceedings.mlr.press/v97/geifman19a.html).
- **Kết quả gốc:** nghiên cứu selective prediction/reject option và đánh đổi risk–coverage.
- **Suy ra:** báo đồng thời tỷ lệ cặp có quyết định resolved và lỗi trên phần quyết
  định đó; tránh khen hệ thống gần như luôn trả unknown chỉ vì ít nhãn bị bắt lỗi.
- **Giới hạn:** kiến trúc neural được huấn luyện, không phải chỉ dẫn lấy confidence
  tự khai của API rồi áp một ngưỡng tùy ý. Không có tỷ lệ unknown chuẩn cho mọi dữ liệu.

### 3. Ratner và cộng sự — Snorkel: Rapid Training Data Creation with Weak Supervision, PVLDB 2017

- Nguồn: [PVLDB 11(3), DOI 10.14778/3157794.3157797](https://www.vldb.org/pvldb/vol11/p269-ratner.pdf).
- **Kết quả gốc:** labeling functions là nguồn noisy/có coverage giới hạn, có thể
  abstain; mô hình kết hợp xem xét chất lượng và tương quan giữa nguồn. Xem §2 và §5.
- **Suy ra:** rule không áp dụng không chứng minh cặp thật sự không thể gán nhãn.
  Không lấy nhiều rule/model cùng nguồn tương quan làm chứng nhận gold.
- **Giới hạn:** không đề xuất cài cả Snorkel ngay. Bộ role verifier của mình không
  tự động tương đương một hệ labeling functions được mô hình hóa đúng giả định.

### 4. Peeters, Steiner & Bizer — Entity Matching using Large Language Models, EDBT 2025

- Nguồn: [bản proceedings chính thức](https://www.openproceedings.org/2025/conf/edbt/paper-81.pdf),
  DOI **10.48786/edbt.2025.42**. Bài có các preprint sớm từ2023; năm proceedings là2025.
- **Kết quả gốc:** prompt tốt phụ thuộc tổ hợp model/dataset; nghiên cứu zero-shot,
  in-context examples, matching rules và phân tích lỗi. Không có một prompt tốt nhất chung.
- **Suy ra:** so prompt ngắn có nguyên tắc và ví dụ đã chốt với prompt/profile hiện
  tại trên cùng dữ liệu, thay vì tiếp tục tăng điều kiện hoặc trường output theo trực giác.
- **Giới hạn:** kết quả model cũ không xếp hạng các alias Sonnet/Opus trên gateway
  hiện dùng; nghiên cứu không chốt identity/pack policy cho đồ án này.

### 5. Steiner & Bizer — Labeling Training Data for Entity Matching Using Large Language Models, 2026

- Nguồn: [arXiv2606.28823v2, 05/10/2026](https://arxiv.org/html/2606.28823v2).
  Dùng đúng **v2 preprint**, không số liệu abstract/cache v1.
- **Kết quả gốc:** khảo sát LLM teacher, pair selection, post-processing và student
  trên8benchmarks. §2.3 dùng JSON binary ngắn. §2.4 bỏ confidence tự khai vì nhiễu;
  §4.4 không có phương pháp review/lọc nào cải thiện mọi task.
- **Suy ra:** cần baseline labeler-only; Agent và output giàu metadata không được
  mặc định tạo giá trị. Hướng teacher→student đáng cân nhắc sau khi có dữ liệu.
- **Giới hạn:** binary benchmark khác tri-state SKU; dữ liệu nghiên cứu tương đối
  dày matches, chưa thử nguồn lớn thưa matches; teacher labeling mỗi set một lượt
  (§6). Machine-labeled training có ích không đồng nghĩa human-approved gold.

### 6. Peeters, Der & Bizer — WDC Products, EDBT 2024

- Nguồn: [bài gốc](https://openproceedings.org/2024/conf/edbt/paper-14.pdf),
  [trang benchmark của nhóm tác giả](https://webdatacommons.org/largescaleproductcorpus/wdc-products/index.html).
- **Kết quả gốc:** benchmark theo corner cases, unseen entities, development size;
  record offers được tách giữa splits. Xem §2–3 và trang benchmark.
- **Suy ra:** tập kiểm phải có match/non_match, hard cases và kiểm overlap.40 cặp
  không có reference match không đủ chọn pipeline cho mục tiêu10k gold.
- **Giới hạn:** candidate graph/record-disjoint không tự chứng minh identity-disjoint;
  không tự sao chép class ratios của benchmark vào corpus doanh nghiệp.

### 7. Huang và cộng sự — Large Language Models Cannot Self-Correct Reasoning Yet, ICLR 2024

- Nguồn: [proceedings ICLR](https://proceedings.iclr.cc/paper_files/paper/2024/hash/8b4add8b0aa8749d80a34ca5d941c355-Abstract-Conference.html).
- **Kết quả gốc:** intrinsic self-correction không có external feedback gặp khó
  trên các reasoning tasks được xét, có trường hợp chất lượng giảm.
- **Suy ra:** hai lượt gọi cùng model không tự là kiểm chứng độc lập; cần đo sửa
  có ích và sửa có hại theo reference người, không dùng revise count làm thành công.
- **Giới hạn:** không phải nghiên cứu matching cụ thể hoặc chứng minh Agent luôn
  vô ích; controller feedback của mình cũng khác hoàn toàn với không có feedback.

### 8. Madaan và cộng sự — Self-Refine: Iterative Refinement with Self-Feedback, NeurIPS 2023

- Nguồn: [proceedings NeurIPS](https://papers.neurips.cc/paper_files/paper/2023/hash/91edff07232fb1b55a505a9e9f6c0ff3-Abstract-Conference.html).
- **Kết quả gốc:** báo lợi ích của vòng feedback/refinement trên7tasks của bài.
- **Suy ra:** không nên kết luận reviewer cùng model chắc chắn kém. Lợi ích phụ
  thuộc task, prompt và cách feedback; phải làm ablation trong chính pipeline.
- **Giới hạn:** không bảo đảm uplift tương tự trên tên hàng/SKU của mình.

## Điều chỉnh nhận định trước đó

Việc verifier đòi explicit role anchors trong tên hàng là lựa chọn triển khai bảo
thủ của mình, không là yêu cầu chung của literature. Không tìm thấy căn cứ trong
các công trình trên buộc mọi quyết định nhãn phải qua một bộ chứng minh role bằng
regex. Nhưng không được suy điều ngược lại rằng mọi claim semantic của LLM đều đúng.

Tương tự, required fields là policy nghiệp vụ cần kiểm applicability, không nên
trình bày như một bảng chuẩn SKU phổ quát do nghiên cứu quy định. Match/non_match
được quyết định theo identity đã chốt; thiếu evidence phân biệt thì unknown vẫn hợp lệ.
Không đổi từ sellable SKU sang product family chỉ để có ít unknown hơn.

## Đề xuất cho pipeline — cần thử nghiệm, chưa triển khai

### A. Giữ3nhãn, phân biệt nguyên nhân và nơi chịu trách nhiệm

| Tình huống | Cách xử lý đề xuất |
|---|---|
| Evidence thực sự thiếu/mơ hồ | Unknown được phép; ghi cause để người kiểm, không ép binary |
| Model không đọc được nhưng người có thể kết luận | Abstention của model; audit để cải thiện prompt/examples |
| Code chưa verify role hoặc chưa có profile | Giữ proposal và cờ unverified; không tự suy label unknown/sai |
| Chưa chốt policy/scope/pack applicability | Policy queue; chưa tính vào gold |
| JSON/source/hash/ID/request lỗi | Technical failure riêng; giữ hard checks và retry có cap |

Các trường proposal/gate/cause đã tồn tại. Không cần thêm explanation dài,
confidence% tự khai hoặc một schema output lớn hơn để thực hiện sự phân biệt này.
Cause do model ghi là giả thuyết, không tự là sự thật về vì sao evidence thiếu.

### B. Viết policy ngắn theo đường quyết định

- Non_match: cần một khác biệt đủ phân biệt identity, đúng role/namespace; không
  đòi bộ completeness dùng cho match. Đây là đề xuất nghiệp vụ, cần fixtures/người kiểm.
- Match: xét nhận diện theo nhóm và đường nhận diện thực tế; một thuộc tính vắng
  chỉ chặn khi thực sự cần phân biệt biến thể/pack trong ca đó. Không tự điền default.
- Dùng ví dụ ít nhưng sát nhóm phổ biến, bao gồm ca gần đúng. Ví dụ phải là fabricated
  hoặc dev đã adjudicate, có version; không lấy nhãn held-out làm precedent.
- Giữ checks xác định chắc về nguồn/kiểu/hash/unit arithmetic. Những kiểm semantic
  coverage hạn chế chỉ là tín hiệu review nếu chưa có căn cứ chặn đúng nhãn.

### C. So3cấu hình tối thiểu, giữ Sonnet ở mọi lượt

| Cấu hình | Mục đích |
|---|---|
| A — Labeler-only, policy ngắn | Baseline chất lượng/coverage/chi phí thật |
| B — A + policy nhóm/examples liên quan | Đo lợi ích của hướng dẫn cụ thể |
| C — B + reviewer có tín hiệu rủi ro | Đo giá trị thêm của Agent và lỗi ngoài router |

Đây là đề xuất đường chạy thực sự labeler-only, không copy kết quả sang trường
Agent để giả đã review. Reviewer trước mắt đưa challenge/advisory, chưa tự áp nhãn
chỉ vì verifier đỏ. Tool retrieval/catalog không mở thêm nếu chưa chỉ ra bài toán cần nó.

40 cặp cũ vẫn là dev/hồi quy. Ưu tiên kiểm9proposalnon_match và2patch đã phát hiện,
đồng thời lấy một mẫu unknown có phân tầng để biết bao nhiêu là thiếu evidence thật.
Một reference mới50–100cặp có người gán là bước khởi đầu nhanh, không chứng minh
precision cao hoặc thay calibration300–500 đã lên kế hoạch. Nếu chưa có match thật,
tìm thêm candidates có khả năng match rồi người xác minh; không suy match từ retrieval.

Khóa cùng ordered pairs/model/settings/retry; lặp trong budget, kiểm mẫu held-out
riêng sau chọn cấu hình. Dữ liệu đã dùng sửa policy trở thành dev; không gọi confirmation.

### D. Đo giá trị thay vì chỉ nhìn tỷ lệ unknown

- Resolved coverage trên eligible frame đã chốt; denominator và exclusions tường minh.
- Precision/recall/F1 theo class trên reference có thể kết luận; unknown/abstention,
  reference unresolved và unsupported resolved báo riêng, không biến thành negative.
- Missed opportunities: model unknown nhưng người resolved được, theo group/cause.
- Agent sửa đúng→sai/sai→đúng theo người; unresolved báo riêng, không lấy đồng thuận
  Codex làm truth. Router missed errors cần sample cả nhóm không route.
- Technical success/first-pass/retry, token/cache, latency và VND/phút người trên
  mỗi cặp resolved được nghiệm thu. Report CI/dependency khi cỡ mẫu cho phép.
- Khi có student, thêm downstream test F1 để đo utility của silver training;
  metric đó không thay tiêu chí gold label theo protocol của đồ án.

## Điều kiện trước scale

Không dùng paper để hợp thức hóa hiện trạng10k hoặc tự gọi machine labels là gold.
Theo protocol đã chốt: nhãn chưa người duyệt là silver;10k gold vẫn cần natural unique
resolved, review và QA. Không tìm thấy nguồn nào ở đây quy định unknown phải dưới
một con số cố định hoặc đảm bảo pipeline gateway hiện tại đạt chất lượng trên dữ liệu mình.

Ưu tiên đề xuất: **tháo abstention do thiếu coverage công cụ, giữ unknown do evidence
thiếu thật, đo Sonnet-only trước rồi mới chọn Agent**. Các tham số/ngưỡng cụ thể lấy từ
development và reference người, không từ tỷ lệ benchmark hoặc đồng thuận model.
