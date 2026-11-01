# Báo cáo tiến độ pipeline tạo golden dataset

Ngày làm việc 26 tháng 10 năm 2026 • Asia/Saigon UTC+7

Tài liệu để Sơn hiểu công việc đã thực hiện và trình bày lại với Long, các thành viên và giảng viên. Các thao tác kỹ thuật được trợ lý thực hiện theo chỉ đạo của Sơn. Phần lexical đã có trong repo trước lượt triển khai hôm nay; Long là người phụ trách lexical theo phân công Sơn cung cấp.

## 1 Kết quả cần nhớ

**Đến lúc chốt báo cáo, đã có pipeline kỹ thuật chạy trên catalog thật và bộ calibration sẵn sàng cho hai reviewer. Chưa có golden dataset được phát hành.**

| Mốc | Kết quả đã kiểm | Ý nghĩa |
|---|---|---|
| Kiểm tra nguồn | 2.245.197 input; 2.224.014 accepted; 21.183 quarantine | Nguồn đáp ứng contract; chưa xác nhận các cặp cùng hàng |
| Lexical pilot | 100 queries; 4.801 cặp chưa nhãn; 4.751 records được đối chiếu | Đã chạy và kiểm handoff trên data thật |
| Calibration | 50 cặp; 2 packet và 2 ZIP riêng | Sơn và Long có thể ghi initial judgments độc lập |
| Review store | 2 packets; 50 tasks; 0 submissions; 0 revisions | Chưa có kết quả review được import vào store |
| Software | 645 tests passed; 1 Windows skip | Kiểm chứng phần mềm; không phải matching accuracy |

Nguồn: [E02] [E05] [E06] [E09] [E10] [E11]. Số submissions được kiểm trực tiếp khi tổng hợp báo cáo. Draft trong browser hoặc JSON chưa import không nằm trong thống kê này.

**Ba điều cần nói đúng:** candidate chưa có nhãn; calibration 50 cặp chưa phải gold 300 nhãn resolved; QA kỹ thuật PASS chưa chứng minh độ chính xác nghiệp vụ.

Tài liệu gồm giải thích các bước, kết quả và giới hạn; trạng thái checklist và quyết định cần chốt; lời trình bày gợi ý; đối chiếu đầy đủ 20 slide; danh mục dẫn chứng. Các mục ghi “đề xuất” hoặc “chờ chốt” chưa phải cam kết của nhóm.

**Cách đọc nhanh:** trang 1–12 để hiểu việc đã làm; trang 13–14 để chuẩn bị trao đổi với nhóm và giảng viên; trang 15–16 để tập trình bày; trang 17–27 để tra từng slide; trang 28–31 để kiểm nguồn và thuật ngữ.

**Đối chiếu slide:** 01, 03, 07, 14, 15 và 18. Slide 15 phản ánh thời điểm tạo deck trước các bước triển khai cuối ngày, cần bổ sung trạng thái mới khi nói lại.

<!-- PAGE -->
## 2 Bài toán và ranh giới trách nhiệm

Một hàng hóa có thể được các công ty mô tả khác nhau. Pipeline cần tìm những cặp đáng kiểm tra, cung cấp bằng chứng và thu nhận quyết định của con người theo cùng một định nghĩa identity. Đối tượng đã chọn là **catalog với catalog, giữa các company khác nhau, ở mức sellable SKU**. Cặp là unordered: đảo hai phía không tạo một identity task mới. [E01] [E08]

SKU ở đây là biến thể hoặc quy cách bán cụ thể. Brand, model, màu, kích thước và cấu trúc pack có thể làm hai mặt hàng khác SKU khi có evidence phù hợp. Tên trùng hoặc mã nội bộ trùng chưa đủ kết luận. Những tiêu chí chi tiết đã được Sơn duyệt cho calibration development; approval này chưa phê duyệt toàn bộ gold protocol.

**Ví dụ giả lập:** hai mô tả cùng brand/model/ngòi/màu có thể là match; ngòi 0,5 mm và 0,7 mm có thể là non_match theo policy phân biệt SKU; chỉ có “bút bi xanh” có thể phải giữ unknown. Đây là ví dụ dạy quy tắc, không phải kết quả review dữ liệu thật. [E07]

| Vai trò | Đã biết | Còn cần chốt |
|---|---|---|
| Long | Phụ trách lexical; code đã có trong repo | Full pool run, contract matcher và phối hợp review |
| Sơn | Điều phối scope; được trợ lý hỗ trợ contracts, kiểm nhận, sampling và review tooling | Protocol toàn bộ, kế hoạch công người và quyền release |
| Sơn và Long | Hai initial reviewers cho calibration | Mỗi người hoàn thành 50 judgments độc lập |
| Adjudicator và auditor | Chưa chỉ định đầy đủ | Ai xử lý bất đồng; ai audit và ký QA |

Nguồn hiện có là MaterialGoods và lookup tables; không có invoice rows/headers thật trong clone này. Không thể gọi kết quả hiện tại là bộ invoice-to-catalog. Training, serving và tác vụ của matcher nằm ngoài phần pipeline dữ liệu đang thực hiện. [E03]

**Đối chiếu slide:** 02, 03, 04, 11, 17 và 19.

<!-- PAGE -->
## 3 Những việc chuẩn bị và nghiên cứu đã làm

Đầu ngày, yêu cầu còn là nghiên cứu và chuẩn bị. Đã đọc code, tài liệu kế hoạch, schemas, cấu trúc dữ liệu và review; sau đó sửa checklist v1 thành workboard v2. Hướng v2 ưu tiên gold v1 bằng human review. Extractor đầy đủ, one-shot LLM và Agent được tách thành đường mở rộng, không nằm trên critical path của v1. Khi Sơn yêu cầu triển khai, scope mới được mở và từng bước có kiểm thử riêng. [E01]

| Việc | Quan sát trong ngày | Giới hạn |
|---|---|---|
| Nhánh | research-gold được đổi thành data-handoff | Không tạo thêm nhánh hoặc push |
| Môi trường | .venv; Python 3.11.9; uv 0.11.21; 19 packages | pyproject.toml và uv.lock giữ nguyên resolution |
| Runtime smoke | CLI import, config validation, SQLite 3.45.1 và FTS5 chạy được | Config valid chưa là approval nghiệp vụ |
| Ghi tiến độ | Tạo nhatky, checklist, requirement matrix và dependency register | nhatky được gitignore; không force-add |
| Kiểm tra nền | 406 passed, 1 skip; Node UI 52 passed | Ban đầu còn 3 lint findings và 3 files cần format |

Các lỗi lint/format đã được sửa; không thay thuật toán lexical trong bước sửa nền. Lịch sử FAIL ban đầu được giữ trong nhật ký, không đổi thành PASS sau sự kiện. Yêu cầu commit theo từng task lớn được áp dụng sau khi Sơn giao rõ. [E01] [E12]

**Bộ slide đã tạo:** 20 trang gồm 18 trang chính và 2 phụ lục, 4 bảng native, 1 chart native, 6 hình minh họa AI; có notes và nguồn cho từng trang. Các hình minh họa dùng nội dung giả lập, không gửi business records vào image generation. Không có LLM gán nhãn nghiệp vụ được gọi. [E15]

Deck được tạo trước các run và approval cuối ngày. Báo cáo dùng ảnh/layout lưu của bộ deck này để đối chiếu, không tự sửa slide. Những câu trạng thái đã cũ được chỉ ra cụ thể ở phần đối chiếu 20 slide.

**Đối chiếu slide:** 04, 14, 15 và 16. Ngày hôm nay đã mở rộng phần A và B của lộ trình; không triển khai đường C.

<!-- PAGE -->
## 4 Đã nhận và kiểm tra dữ liệu gì

Input của pipeline hôm nay là một clone local gồm bốn files, tổng **1.824.069.325 bytes**, khoảng 1,824 GB thập phân. clone.sqlite3 giữ catalog/lookup; entities.jsonl giữ canonical records accepted; quarantine.jsonl giữ disposition của rows bị loại; manifest.json khóa schema, counts và digests. [E02] [E03]

| Chỉ tiêu | Số lượng | Cách hiểu |
|---|---:|---|
| MaterialGoods nguồn | 2.245.197 | Tổng rows trước disposition |
| Accepted | 2.224.014 | Đáp ứng source contract |
| Quarantine | 21.183 | 21.177 thiếu unit reference; 6 thiếu tên |
| Company trong raw | 7.301 | Chưa phải số company đủ điều kiện |
| Company có accepted | 7.186 | Population dùng ở bước catalog |

Full source preflight chạy read-only trong **252,037 giây**; counts khớp input = accepted + quarantine; raw mutations bằng 0. Không sửa raw hoặc đưa quarantine trở lại bằng suy đoán. Accepted entity vẫn giữ identity_id=null, normalized=null và attributes rỗng ở lớp raw canonical. [E02]

**Unit trên accepted records:**

| Trạng thái | Records | Xử lý |
|---|---:|---|
| Cùng scope và tên unit không rỗng | 2.058.493 | Cho phép làm observed evidence; chưa chứng minh pack semantics |
| Không cung cấp UnitID | 158.165 | Giữ missing |
| Unit thuộc company khác | 7.356 | Giữ untrusted; không đưa raw unit value vào trusted comparison |

Ba nhóm cộng đúng 2.224.014. Tên hoặc unit hợp lệ về schema vẫn có thể thiếu thông tin định danh. Vì thế 99,06% rows qua source gate, nếu tự tính từ counts, **không phải 99,06% matching accuracy**. [E03]

Metadata bổ sung đã được profile: ExtraAttributes có nội dung trên 398.669 records; Description có nội dung trên 3.719 records; specifications tham chiếu 9.441 goods. Chưa xác minh ý nghĩa toàn bộ attributes, conversions hoặc specifications; chưa có full extractor dùng các trường đó. [E03]

**Đối chiếu slide:** 05, 06 và 20. Các số trên slide 05/06/20 vẫn phù hợp với source reports.

<!-- PAGE -->
## 5 Lexical đã chạy như thế nào

Lexical có nhiệm vụ tìm các cặp đáng đưa cho người xem. Code lexical đã có trước phần triển khai hôm nay; việc mới là ghép input, cấu hình pilot, chạy thật và kiểm nhận output. Không xác nhận đây là output Long đã chạy trên máy Long. [E01] [E04] [E05]

Baseline tạo catalog/evidence/normalized views trên toàn accepted corpus, sau đó retrieve tối đa 100 queries. Lexical v2 dùng hai kênh giữ dấu và bỏ dấu, top-50 mỗi kênh, kết hợp thứ hạng bằng RRF với constant 60 và giữ tối đa 50 candidates/query. Đây là cách tìm ứng viên, không phải mô hình phân loại match. [E13]

| Chỉ tiêu | Baseline pilot | Lexical v2 pilot |
|---|---:|---:|
| Queries | 100 | 100 |
| Ngân sách output mỗi query | Tối đa 10 | Tối đa 50 |
| Directed hits | 979 | 4.801 |
| Unique unordered pairs | 979 | 4.801 |
| No-hit queries | 0 | 0 |
| Same-company pairs | 0 | 0 |
| Trạng thái nhãn | Unlabeled | Unlabeled |

Lexical handoff đối chiếu **4.751 distinct records** với source catalog. Tăng số cặp từ 979 lên 4.801 không chứng minh precision/recall tăng: K và phương pháp khác nhau, chưa có reference labels. Không so sánh trực tiếp BM25 score với fused RRF score như cùng thang xác suất. [E05] [E06]

Baseline ghi preparation_seconds=842,422 và current_session_seconds=978,922, khoảng 16 phút 19 giây theo chỉ số của runner; peak process memory khoảng 394,4 MB. Đây là số đo ở máy/run này, không phải SLA hay runtime của full annotation pool. [E04]

**Điểm cần hiểu:** 100 là số queries, không phải số records được index. Index/source checks vẫn bao phủ 2.224.014 accepted records. Output 4.801 pairs có thể chia sẻ record; không phải 9.602 records độc lập.

**Đối chiếu slide:** 07, 08, 09 và 15. Slide 08 mô tả thuật toán; số liệu run thật là cập nhật cần bổ sung khi trình bày.

<!-- PAGE -->
## 6 Kiểm nhận và contracts đã bổ sung

Một file candidate tồn tại chưa đủ để dùng annotation. Handoff verifier kiểm manifest/lock và nguồn; đối chiếu candidate với bundle, record với catalog, directions với hits; kiểm scope, hashes, evidence, counts và ranks. CLI chỉ xuất aggregates/hashes hoặc lỗi tổng quát. [E06] [E13]

| Nhóm kiểm | Hành vi đã triển khai | Evidence |
|---|---|---|
| Source và publication | Complete, không partial; source/run riêng; files khớp digest | Independent verification |
| Pair và record | Cặp không cùng company; không duplicate; scope/hash/name/unit/evidence khớp catalog | 4.801 pairs và 4.751 records |
| Retrieval provenance | Directions/hits khớp một một; rank duy nhất, liên tục trong query | 56 handoff tests |
| Candidate contract | Giữ candidate_pair.v1 và pair_bundle.v1; label=null | Schema regression và real inspection |
| Annotation contracts | Context, pair/evidence refs, packet, submission, revision và release manifest types | 85 fabricated tests |

Trong review verifier đã phát hiện hai gap: manifest có thể bỏ digest của handoff file dù file còn tồn tại; dữ liệu bị sửa đồng bộ có thể giữ pair/hit agreement nhưng làm rank trùng hoặc đứt. Đã bổ sung required digests, unique/contiguous ranks và regression tests. Không thay expected hashes để hợp thức hóa file drift. [E01] [E06]

Kiểm độc lập hôm nay xác nhận raw 4 files, baseline 24 artifacts và lexical 10 artifacts khớp digests. Calibration sau đó có thêm 10 artifacts được kiểm riêng. Hash giống nhau giúp chứng minh không đổi bytes; hash không chứng minh sản phẩm cùng identity hoặc người review đúng nghiệp vụ. [E05] [E09]

Typed GoldReleaseManifest mới là model/contract. **Calibration release loader đã có; gold publisher và independent gold consumer loader chưa có.** Hai loại release này phục vụ mục đích khác nhau.

**Đối chiếu slide:** 09 và 13. Slide 13 vẫn là mục tiêu gold release, không phải kết quả đã phát hành hôm nay.

<!-- PAGE -->
## 7 Bộ calibration thật đã chuẩn bị

Sơn đã duyệt guideline SKU/unknown và calibration **50 cặp development**, đồng thời giữ các đề xuất khác chờ chốt. Approval được ghi riêng, pin guideline bytes/hash và đúng baseline/run manifests. Global retrieval policy không bị đổi thành approved gold policy. [E08]

| Mục | Quan sát | Ý nghĩa |
|---|---|---|
| Sample | 50 pairs từ pilot đã verify | Chưa là full annotation pool |
| Strata | 12 nhóm rank và trusted-unit; 4–5 pairs mỗi nhóm | Calibration có nhiều tình huống evidence |
| Records hiển thị | 80 distinct records | Hai đầu pair có thể được dùng lại |
| Reservation | 1.715 records trong 29 components | Giữ các nhóm bị chạm cho development |
| Packet | 2 bản riêng, cùng task set, thứ tự riêng | Sơn và Long ghi initial judgments riêng |
| Labels do bước chuẩn bị tạo | 0 | Không tự gán match/non_match/unknown |

Nguồn: [E08] [E09]. Bốn rank bins là rank 1, 2–10, 11–20 và 21–50; mỗi bin giao với 0/1/2 trusted-unit sides. Thuật toán chọn cân bằng các strata có dữ liệu và hash-order theo seed42. Tên stratum không phải nhãn class.

Reservation rộng hơn 80 displayed records vì lấy toàn components có cặp được chọn. Khi xây frame mới, phải propagate reservation qua grouping mới; nếu nối thành group lớn gây thiếu quota thì HOLD/review design, không cắt group hoặc đưa calibration records sang held-out. Đây là grouping bảo thủ, chưa chứng minh true-identity-disjoint. [E09] [E13]

Target tiếp theo Sơn chọn là **300 resolved labels: 200 train, 50 dev, 50 held-out**. Đây là target lập kế hoạch. Calibration 50 có thể có unknown; không tự đáp ứng 50 resolved dev labels và không tự được dùng làm gold mà bỏ QA.

**Đối chiếu slide:** 10, 11, 12 và 17. Các số 50/300/reservations là cập nhật sau lúc tạo deck.

<!-- PAGE -->
## 8 Sơn và Long sẽ sử dụng form như thế nào

Sơn dùng reviewer-01; Long dùng reviewer-02. Mỗi gói có packet.json, evidence.json, review.html, guideline.html và CHECKSUMS.json trong ZIP. Gói của Long đã được tạo local, **chưa gửi cho Long hoặc người khác**. Review store nằm riêng, không nằm trong gói reviewer. [E09] [E14]

![Form review kiểm thử bằng dữ liệu giả](../artifacts/calibration-review-preview.png)

Ảnh này dùng dữ liệu giả để kiểm giao diện, không hiển thị một trong 50 cặp nghiệp vụ thật. Form thật có cùng cách thao tác. [E14]

- Đọc guideline; từng người làm initial judgment trước khi trao đổi.
- Chọn match, non_match hoặc unknown. Nhãn ban đầu để trống; unknown phải có reason.
- Form hiển thị name/trusted unit, missing/untrusted flags và evidence refs; không score/proposal hoặc nhãn người kia.
- Tải partial hoặc toàn bộ JSON; draft lưu theo packet trên browser. File chưa tự được import hoặc gửi đi. Ghi thời gian review riêng.

Browser UI được kiểm trên HTTP localhost và Node. Lượt automation mở file:// bị công cụ từ chối theo URL policy; không kết luận người dùng không thể tự mở HTML, không claim direct-file mode đã được kiểm ở đó. Draft/browser permissions tại máy reviewer cần được kiểm khi sử dụng. [E01]

**Đối chiếu slide:** 09, 10 và 11. Đây là đầu ra mới để biến phần human review trên slide thành công việc có thể bắt đầu.

<!-- PAGE -->
## 9 Review store và báo cáo calibration

Review store là workspace mutable của coordinator, không phải gold release. Store khóa context/purpose và assignment của hai reviewers. Submission phải trỏ đúng packet/hash, task, evidence và reviewer được giao. Caller ID trong CLI là assertion của coordinator tin cậy, chưa phải hệ thống đăng nhập xác thực con người. [E10] [E13]

**Cách xử lý:** cả batch nằm trong một transaction; một entry sai làm rollback batch. Import lại cùng payload trả replayed, không tăng revisions. Sửa nhãn tạo correction trỏ đúng previous revision; initial judgment vẫn được giữ. Event chain/checkpoint giúp kiểm history; cần giữ checkpoint tin cậy ngoài live DB để phát hiện coordinated rollback. Không gọi hash chain là chữ ký hoặc immutable ledger.

| Trạng thái store lúc chốt | Giá trị |
|---|---:|
| Registered packets | 2 |
| Distinct tasks | 50 |
| Submissions đã import | 0 |
| Revisions | 0 |
| Tasks có đủ hai initial judgments | 0 |

Nguồn live inspection và [E10]. Số 0 này chỉ phản ánh store; không đọc draft đang có trong browser của reviewer.

Calibration report dùng **initial development judgments**, không dùng latest corrections làm agreement đẹp hơn. Có ma trận 3×3, raw agreement, Cohen's kappa, missing và unknown. Train/held-out bị từ chối trước khi đọc labels cho calibration. Chưa có per-task human timing, nên timing là NOT_RECORDED. [E13]

**Ví dụ test giả:** 6 paired judgments có raw agreement 1/2, expected agreement 1/3 và kappa 1/4. Đây là kiểm toán phép tính, không phải kết quả của Sơn/Long. Với store thật hiện chưa có paired judgments, kappa=null và NOT_ESTIMABLE. Agreement cao cũng không tự chứng minh labels đúng. [E11]

**Đối chiếu slide:** 10, 11, 12 và 19. Adjudication và final audit chưa được thay bằng các phép tính agreement này.

<!-- PAGE -->
## 10 Phần mềm đã được kiểm chứng đến đâu

Mốc đầu ngày là 406 passed/1 skip. Mốc cuối lượt triển khai là **645 passed/1 skip**, tăng 239 tests passed. Breakdown dưới đây cộng đúng 239; các test mới dùng dữ liệu hoặc approvals giả. [E01] [E11]

| Phần bổ sung | Tests mới | Kiểm những rủi ro chính |
|---|---:|---|
| Annotation contracts | 85 | Sai source/scope/hash/evidence, unknown, strict schemas |
| Handoff verifier | 56 | Manifest omission, tamper, rank/direction/count drift |
| Sampling planner | 30 | Cả hai phía records, group links, quotas và replay |
| Review store và calibration | 46 | Atomic import, replay, correction, crash recovery, metrics |
| Calibration packet và form | 22 | Source-backed export, approval scope, HTML escaping, Node behavior |
| Tổng mới | 239 | Software correctness theo cases đã kiểm |

Full suite cuối: 645 passed, 1 skipped trong 75,25 giây. Ruff lint/format và git diff check PASS. Node UI 52 tests ở đầu ngày là suite riêng; không cộng thêm 52 vào con số 645 để tạo tổng giả. Node harness của form mới đã được gọi trong packet tests. [E01] [E11]

Skip duy nhất của full suite Windows là test symlink escape vì host thiếu quyền symlink. Đã chạy **đúng test đó** trên Linux/Python 3.11.17: 1 passed, 0 skipped; module/test hashes khớp bản Windows. Không sửa guard hoặc bật Developer Mode/admin để ép PASS. Điều này không có nghĩa mọi đường I/O mới đều có cross-platform security test. [E17]

Browser visual QA kiểm form giả, không review semantic correctness của 50 cặp thật. Preflight/integrity PASS, test PASS và UI PASS là các loại evidence khác nhau; chưa có precision, recall hoặc chất lượng gold để báo.

**Đối chiếu slide:** 09, 13, 15 và 20; số tests mới cần nói bổ sung, không có trên mặt slide gốc.

<!-- PAGE -->
## 11 Các thay đổi đã được commit

Repo được chốt ở **6fe1dfc**, nhánh data-handoff, trước khi tạo báo cáo này. Có 12 commits triển khai trong ngày 26/10; báo cáo văn bản là task tài liệu riêng sau mốc này. Không push, đổi remote hoặc tạo thêm branch. nhatky, data và artifacts không được force-add. [E12]

| Commit | Nội dung | Vì sao cần |
|---|---|---|
| c0d0c6c | Sửa lint và format lexical tests | Khép lỗi nền mà không đổi retrieval algorithm |
| 1b5dc60 | Annotation contracts | Ràng buộc source/evidence/review/release references |
| 68b4626 | Experiment contract và guideline nháp | Có định nghĩa để nhóm review trước annotation |
| 3d0e378 | Handoff verifier và pilot config | Ghép phần lexical với annotation boundary |
| d665a97 | Gitignore nhatky | Giữ local progress ngoài Git theo yêu cầu |
| 651f224 | Đồng bộ docs | Tách historical results và trạng thái checkout |
| 30caf99 | Required digests và ranks | Chặn manifest omission và rank corruption |
| 6343bac | Checkpoint pilot thật | Lưu outcomes/hashes/limits trong docs |
| 752bc36 | Grouped sampling planner | Chặn chia cùng record/group sang hai purpose |
| 356eaf1 | Review store và calibration | Import/replay/history/metrics cho hai reviewers |
| c7eda0c | Format ví dụ docs | Khép format finding của fenced code |
| 6fe1dfc | Packet và form calibration | Bộ 50 thật có thể bàn giao để human review |

Commit messages theo feat(scope)/fix(scope), ưu tiên tiếng Việt. Các timings trong Git phản ánh commit time, không phải time spent. Lần format docs sau commit review store đã được sửa bằng commit riêng; không sửa history để giấu lần kiểm tra FAIL. [E01]

Những gì không thay đổi trong lượt này gồm immutable raw inputs, frozen candidate contract và dependency lock. Generated business packets/ZIP ở local storage được ignore; chúng không trở thành dữ liệu Git chỉ vì đã có checkpoint tài liệu.

**Đối chiếu slide:** 04, 14 và 15. Việc Long có lexical code không bị trình bày thành trợ lý đã viết lại toàn bộ lexical trong ngày.

<!-- PAGE -->
## 12 Trạng thái toàn bộ checklist

| Mục | Trạng thái chốt | Đầu ra hoặc phần còn thiếu |
|---|---|---|
| A01 và A02 | PASS kỹ thuật | Lint/format; exact symlink test có Linux evidence |
| A03 và A05 | Có tài liệu; approval giới hạn | Guideline được duyệt cho calibration; full experiment chưa |
| A04 | PASS contracts | Không tự thay publisher hoặc QA runtime |
| A06 | Draft requests | Đã soạn; chưa gửi; chưa đủ owner/need-by |
| B0 | PASS kỹ thuật | Source, pilot, handoff và artifacts đã kiểm |
| B1 | PARTIAL | Target 300, reviewers 2, guideline/calibration được xác nhận; pool/classes/QA còn mở |
| B2 | TODO | Full annotation pool theo scope được duyệt; không tự lấy pilot thay thế |
| B3 | IN PROGRESS | Planner và calibration packet ready; chưa full split/ACL/batch adapters |
| B4a | WAITING HUMAN | Mỗi reviewer 50 initial judgments, rồi đo yield/time/agreement |
| B4b | IN PROGRESS | Import/history có; adjudication và accepted export chưa |
| B5 và B6 | TODO | Audit, gold publisher/loader/adapter/dataset card chưa hoàn tất |
| C | DEFERRED | Extractor đầy đủ, LLM/Agent nghiên cứu mở rộng |

Nguồn: [E01] [E13]. Không chuyển tỷ lệ checkbox thành tỷ lệ hoàn thành đồ án: một human review/QA gate có thể tốn nhiều công hơn nhiều dòng code.

**Chưa làm về code:** source-backed full attribute extraction/compare; full annotation-pool run mới; full-purpose sample publication/access enforcement; JSONL/CSV full-batch reviewer adapters; adjudication/reference acceptance; semantic quality audit; gold publisher/loader/canonical matcher adapter và dataset card hoàn chỉnh.

**Đã có nền tảng nhưng chưa nghiệm thu trên nhãn thật:** review store/importer/corrections, calibration metrics và grouped planner. Hai packet 50 thật đã qua integrity/source checks, chưa có human judgments trong store để chứng minh quy trình annotation hoàn tất.

**Đối chiếu slide:** 07, 13, 14, 15 và 18. “Gold release” trên sơ đồ vẫn nằm phía trước.

<!-- PAGE -->
## 13 Những việc cần trao đổi với nhóm và giảng viên

| Cần chốt | Câu hỏi nên đưa ra | Nếu chưa chốt |
|---|---|---|
| Mục tiêu D4 và matcher | Catalog cross-company SKU có đáp ứng đề tài không; consumer cần schema/roles/official splits nào | Chỉ giao đúng scope đã chọn, chưa hứa tương thích mọi thí nghiệm |
| Recipe thí nghiệm | Dùng absolute M hay F1/F5/F10; các tên F có thực sự là 1/5/10% không | Không tự suy denominator hoặc claim đủ budgets |
| Quy mô và class floors | V1-small 300 là feasibility; positive/negative minima và unknown xử lý ra sao | Không ép nhãn hoặc đổi split cho đủ quota |
| Pool và sampling | Reuse bounded run hay mở rộng; scope 500 queries có được duyệt không | Không sửa frozen pilot 100 hoặc tự gọi full pool |
| Adjudication | Ai xử lý bất đồng; có cho consensus của hai người không; lưu decision nào | Giữ unresolved; không sửa initial cho khớp |
| QA và release authority | Ai audit độc lập; error/coverage/uncertainty criteria; ai ký APPROVE/HOLD | Chưa có independent audited gold |
| Quyền và storage | Ai được đọc/export; retention; nơi giữ held-out labels và external checkpoints | Local artifacts không tự thành quyền chia sẻ/public/provider |
| Deadline và công người | Hai reviewer có bao nhiêu giờ; adjudicator/auditor nhận mốc nào | Không thể cam kết lịch từ estimates đơn thuần |

Nguồn: [E01] [E13] [E16]. Owner/need-by trong dependency register mới là đề xuất nếu người thật chưa nhận việc. Phân công Sơn/Long làm initial reviewers đã được xác nhận; không tự suy họ đồng thời là auditor độc lập.

Với giảng viên, nên đề nghị xác nhận phạm vi scientific claim và mức nghiệm thu: feasibility reference 300 hay đủ main experiments; cách kiểm leakage khi chưa biết true identity; yêu cầu independent audit/held-out; và fallback nếu source names không đủ evidence.

Ưu tiên trước mắt là hai bản review calibration. Dùng kết quả đó để trao đổi về mức unknown/disagreement và effort thực tế, thay vì hứa target từ cảm giác hoặc similarity score.

**Đối chiếu slide:** 12, 14, 17 và 18. Một số quyết định trên slide 17 đã tiến triển; nhiều điều kiện khoa học và nghiệm thu vẫn còn.

<!-- PAGE -->
## 14 Những kết quả chưa thể làm hoặc có thể không đạt

**Không thể chứng minh matching quality từ input chưa nhãn.** Hiện chưa có reference judgments được import, nên không báo precision/recall/F1 hay “độ chính xác gold”. Reviewer agreement cũng chỉ là agreement; ground truth còn phụ thuộc evidence, guideline và audit. [E05] [E10]

**Có thể không đủ 300 resolved labels nếu evidence quá thiếu.** Source có generic names, missing/untrusted unit và metadata coverage hạn chế. Không được bịa brand/model/pack hoặc đổi unknown thành negative. Khi resolved/class yield thấp, phải thêm evidence, tăng phạm vi/giờ review hoặc thu hẹp claim có quyết định. [E03] [E07]

**V1-small không đáp ứng mọi recipe.** Train 200 không đủ M=500. Nếu F1 thực sự là 1% của train 200 thì chỉ có 2 labels, chưa kể class/group constraints. Muốn tối thiểu 100 labels ở 1% thì cần train ít nhất 10.000 theo phép tính cần, chưa phải power calculation. Chưa xác nhận fractions là recipe chính thức. [E16]

**Có thể không chia được các splits mong muốn.** Candidate/source links có thể tạo giant component. Planner phải FAIL/HOLD thay vì cắt group hoặc reroll seeds dựa trên kết quả thuận lợi. Record-disjoint theo links đã biết vẫn chưa chứng minh true-identity-disjoint. [E13]

**Thiếu người duyệt/quyền dữ liệu/QA thì không phát hành gold.** Có thể bàn giao prototype hoặc provisional reference đúng tên; không tự giảm chuẩn và đổi tên thành gold. Thiếu invoice data thì không chuyển scope thành invoice-to-catalog. Thiếu contract consumer thì chưa hứa matcher dùng ngay. [E01]

**LLM và Agent có thể không cần làm.** Human-only v1 có thể hoàn thành trước. Chỉ cân nhắc provider/one-shot khi có rights, budget, model/payload/retention protocol; Agent chỉ khi pilot cho thấy cần. Chưa gọi provider trên business data. Training/serving là scope khác. [E13]

**Effort chưa đo:** giả sử 300 examined pairs, hai reviewers và 45 giây mỗi judgment thì khoảng 7,5 giờ người, chưa calibration/adjudication/audit. Nếu resolved yield 75% thì khoảng 400 examined pairs cho 300 resolved, tương đương 10 giờ theo cùng giả định. Đây là minh họa tính toán, không số liệu quan sát hoặc deadline. [E16]

**Đối chiếu slide:** 11, 12, 14, 16, 17 và 18.

<!-- PAGE -->
## 15 Khung trình bày phần kết quả

Khung nói dưới đây dành cho Sơn điều chỉnh và tập trước; chưa đo thời lượng thực tế. Có thể dùng cho phần báo cáo 5–7 phút, rồi mở các phụ lục khi nhóm hỏi sâu. Những câu “mình/nhóm” chỉ là gợi ý phát biểu; không thay phân công thực tế.

### Mở đầu với slide 01 đến 04

“Phần việc của Sơn và Long là xây pipeline từ raw data tới golden dataset cho bài toán đối sánh hàng hóa. Long phụ trách lexical; hôm nay phần code đã có được ghép với kiểm nhận nguồn và quy trình annotation. Mục tiêu cuối là các cặp có judgment, evidence và người duyệt theo cùng policy. Hiện chúng ta đã đi tới mốc có thể bắt đầu calibration thật, chưa có gold phát hành.”

### Nguồn và run thật với slide 05 đến 09

“Nguồn hiện có 2.245.197 rows; 2.224.014 qua source gate và 21.183 bị quarantine. Trên accepted records vẫn có 158.165 thiếu unit và 7.356 unit khác company, nên hệ thống giữ missing/untrusted. Chúng ta đã chạy pilot 100 queries; baseline có 979 cặp, lexical v2 có 4.801 cặp chưa nhãn. Handoff đã kiểm hashes, scope, record và evidence. Các số này chứng minh luồng chạy được, chưa chứng minh cặp đúng về nghiệp vụ.”

### Human review với slide 10 và 11

“Đã chuẩn bị 50 cặp development cho Sơn và Long, hai gói có cùng tasks nhưng thứ tự riêng. Mỗi người chọn match, non_match hoặc unknown độc lập. Form không có score/proposal, không default label; unknown cần reason. Review store sẽ kiểm file, từ chối sai assignment/hash và lưu revisions thay vì ghi đè. Hiện store chưa nhận submission, nên chưa báo agreement hoặc label quality.”

Các số liệu trong đoạn nói trên được dẫn ở [E02] [E05] [E06] [E09] [E10]. Khi ai hỏi “PASS nghĩa là gì”, mở mục 6 và mục 10 để phân biệt technical verification, software test và semantic QA.

<!-- PAGE -->
## 16 Khung trình bày phần điều kiện và câu hỏi

### Split và publication với slide 12 đến 15

“Calibration giữ development;1.715 records trong 29 components đã được reserve để không đưa nhầm sang held-out khi mở rộng frame. Full train/dev/held-out split chưa được tạo. Có contracts và review history nhưng gold publisher, loader, adjudication và audit vẫn còn. Slide 15 được tạo đầu ngày nên phần ‘chưa có run/runtime’ cần cập nhật: hiện đã có pilot và bộ calibration.”

### Phần sau với slide 16 đến 18

“Gold v1 ưu tiên human-only. LLM hoặc Agent là hướng mở rộng sau, chưa có model labeling calls trên business data. Target đầu tiên đã chọn là 300 resolved labels, 200 train / 50 dev / 50 held-out. Nhóm cần chốt full pool, class/split/QA protocol, người xử lý bất đồng và auditor; giảng viên cần xác nhận scope này có đủ cho recipe của đề tài không.”

### Câu hỏi thường gặp

**Đã có golden dataset chưa?** Chưa. Có candidates và packet calibration; cần human judgments, adjudication/QA và release/reload gates.

**Đã dùng LLM gán nhãn chưa?** Chưa. Có dùng AI minh họa slide bằng prompt giả lập; đó không phải labeling model hoặc business-data inference.

**4.801 cặp có phải 4.801 matches không?** Không. Tất cả vẫn unlabeled; similarity và identical names không tự tạo positive.

**645 tests có phải accuracy 64,5% hay bảo đảm dataset đúng không?** Không. Đây là số software tests passed trên cases giả; quality dữ liệu nhãn chưa được đánh giá.

**Tại sao phải giữ unknown và reservations?** Unknown tránh ép thiếu evidence thành nhãn sai. Reservations giảm nguy cơ calibration records/group đi sang evaluation cuối; grouping vẫn có giới hạn khi chưa biết true identity.

**Việc ngay sau buổi họp là gì?** Sơn/Long làm 50 initial judgments mỗi người, xuất JSON và ghi thời gian review. Sau import mới có cơ sở bàn yield, disagreement, evidence thiếu và resources.

<!-- PAGE -->
## 17 Đối chiếu từng slide

Phần này dùng đúng 20 bản ảnh/layout lưu của deck được tạo trong ngày 26/10. Mỗi slide có thông điệp gốc, liên hệ với việc đã làm và câu nói cập nhật. Ảnh minh họa trong deck là AI/concept; ví dụ judgment là giả lập. Slide không tự là bằng chứng runtime; nguồn repo/report đi kèm mới chứng minh kết quả. [E15]

| Slide | Chủ đề | Trang báo cáo |
|---|---|---|
| 01 | Pipeline tạo Golden Dataset | Trang 18 |
| 02 | Bài toán đối sánh hàng hóa | Trang 18 |
| 03 | Đầu ra nhóm cần | Trang 19 |
| 04 | Phần việc của Sơn và Long | Trang 19 |
| 05 | Dữ liệu nguồn đã sẵn sàng | Trang 20 |
| 06 | Chất lượng evidence cần kiểm soát | Trang 20 |
| 07 | Quy trình tạo gold v1 | Trang 21 |
| 08 | Lexical tìm các cặp đáng xem | Trang 21 |
| 09 | Bàn giao một cặp kèm evidence | Trang 22 |
| 10 | Human review độc lập | Trang 22 |
| 11 | Ba kết quả annotation | Trang 23 |
| 12 | Tách dữ liệu trước tối ưu | Trang 23 |
| 13 | Gold release có thể truy vết | Trang 24 |
| 14 | Lộ trình triển khai | Trang 24 |
| 15 | Tiến độ tại ngày 26 tháng 10 | Trang 25 |
| 16 | LLM hỗ trợ mở rộng | Trang 25 |
| 17 | Những quyết định cần nhóm chốt | Trang 26 |
| 18 | Golden dataset có thể kiểm chứng | Trang 26 |
| 19 | Phụ lục ví dụ judgment | Trang 27 |
| 20 | Phụ lục số liệu và nguồn kiểm chứng | Trang 27 |

<!-- PAGE -->
## Đối chiếu slide 01 và 02

### Slide 01 Pipeline tạo Golden Dataset

<!-- SMALL_IMAGE -->
![Slide 01 Pipeline tạo Golden Dataset](../artifacts/son-long-slides/previews/01.png)

**Trên slide:** Trang mở đầu giới thiệu nhiệm vụ raw tới gold của Sơn và Long.

**Dẫn chứng và trạng thái:** Mục 1–3 và [E15]. Đã có bộ 20 slide; kết quả mới nhất nằm trong báo cáo này.

**Câu nói gợi ý:** “Hôm nay pipeline đã tới mốc sẵn sàng human calibration; golden dataset vẫn là đầu ra cần hoàn thành.”

### Slide 02 Bài toán đối sánh hàng hóa

<!-- SMALL_IMAGE -->
![Slide 02 Bài toán đối sánh hàng hóa](../artifacts/son-long-slides/previews/02.png)

**Trên slide:** Hai mô tả bút M05 được đặt cạnh câu hỏi có cùng SKU hay không.

**Dẫn chứng và trạng thái:** Mục 2 và [E07]. Đây là ví dụ giả; không là cặp nghiệp vụ đã gán nhãn.

**Câu nói gợi ý:** “Tên gần giống chỉ giúp đặt câu hỏi. Match cần evidence đủ theo policy SKU, còn thiếu thì giữ unknown.”

<!-- PAGE -->
## Đối chiếu slide 03 và 04

### Slide 03 Đầu ra nhóm cần

<!-- SMALL_IMAGE -->
![Slide 03 Đầu ra nhóm cần](../artifacts/son-long-slides/previews/03.png)

**Trên slide:** Slide nêu cặp có nhãn được duyệt và ba judgments MATCH/NON_MATCH/UNKNOWN.

**Dẫn chứng và trạng thái:** Mục 1, 2, 9 và [E10]. Hiện store mới có tasks, chưa có imported judgments.

**Câu nói gợi ý:** “Đầu ra cuối phải có nhãn và lineage. Candidate hoặc packet chưa tự trở thành gold.”

### Slide 04 Phần việc của Sơn và Long

<!-- SMALL_IMAGE -->
![Slide 04 Phần việc của Sơn và Long](../artifacts/son-long-slides/previews/04.png)

**Trên slide:** Long phụ trách retrieval lexical; hướng tiếp theo của Sơn là annotation và gold release.

**Dẫn chứng và trạng thái:** Mục 2, 3, 11; [E01] [E12]. Code lexical có trước lượt triển khai hôm nay; phần chia tiếp theo còn có yếu tố đề xuất.

**Câu nói gợi ý:** “Đã ghép lexical với source checks, contracts và review tooling; không nói rằng lexical được viết mới toàn bộ hôm nay.”

<!-- PAGE -->
## Đối chiếu slide 05 và 06

### Slide 05 Dữ liệu nguồn đã sẵn sàng

<!-- SMALL_IMAGE -->
![Slide 05 Dữ liệu nguồn đã sẵn sàng](../artifacts/son-long-slides/previews/05.png)

**Trên slide:** 2.224.014 records accepted, 7.186 companies và khoảng 1,824 GB source.

**Dẫn chứng và trạng thái:** Mục 4; [E02] [E03]. Source preflight full corpus PASS, chưa xác nhận labels.

**Câu nói gợi ý:** “Nguồn đã kiểm disposition và hashes. Đủ điều kiện xử lý kỹ thuật không có nghĩa mọi tên hay identity đều đúng.”

### Slide 06 Chất lượng evidence cần kiểm soát

<!-- SMALL_IMAGE -->
![Slide 06 Chất lượng evidence cần kiểm soát](../artifacts/son-long-slides/previews/06.png)

**Trên slide:** Chart unit cùng scope/thiếu/khác scope; nhấn mạnh 7.356 unit khác company.

**Dẫn chứng và trạng thái:** Mục 4, 6; [E03] [E09]. Unit untrusted bị giữ null trong trusted display.

**Câu nói gợi ý:** “Một record có thể dùng tìm theo tên nhưng unit không đáng tin; reviewer cần nhìn flags thay vì suy pack từ giá trị sai scope.”

<!-- PAGE -->
## Đối chiếu slide 07 và 08

### Slide 07 Quy trình tạo gold v1

<!-- SMALL_IMAGE -->
![Slide 07 Quy trình tạo gold v1](../artifacts/son-long-slides/previews/07.png)

**Trên slide:** Raw catalog tới kiểm nguồn, candidates, human review/QA rồi gold release.

**Dẫn chứng và trạng thái:** Mục 5–12; [E05] [E09]. Đã chạy tới packet calibration; QA semantic và gold publication còn thiếu.

**Câu nói gợi ý:** “Luồng đã có run thật và đầu vào review. Phần bên phải sơ đồ chưa được coi hoàn tất chỉ vì phần bên trái PASS.”

### Slide 08 Lexical tìm các cặp đáng xem

<!-- SMALL_IMAGE -->
![Slide 08 Lexical tìm các cặp đáng xem](../artifacts/son-long-slides/previews/08.png)

**Trên slide:** Hai kênh giữ/bỏ dấu, top 50 mỗi kênh và RRF; candidates vẫn chưa nhãn.

**Dẫn chứng và trạng thái:** Mục 5; [E05] [E13]. Pilot 100 queries tạo 4.801 pairs; chưa có quality metrics.

**Câu nói gợi ý:** “Lexical tạo shortlist cho con người. Top 50 hay fused score không là xác suất match hoặc nhãn positive.”

<!-- PAGE -->
## Đối chiếu slide 09 và 10

### Slide 09 Bàn giao một cặp kèm evidence

<!-- SMALL_IMAGE -->
![Slide 09 Bàn giao một cặp kèm evidence](../artifacts/son-long-slides/previews/09.png)

**Trên slide:** Bảng gồm records/scope/hash, evidence, retrieval và label=null.

**Dẫn chứng và trạng thái:** Mục 6–9; [E06] [E09]. Handoff đã join 4.751 records, calibration đã join 80 displayed records.

**Câu nói gợi ý:** “Đã kiểm cặp tham chiếu đúng nguồn và evidence. Judgment/revisions lưu riêng để không sửa candidate contract.”

### Slide 10 Human review độc lập

<!-- SMALL_IMAGE -->
![Slide 10 Human review độc lập](../artifacts/son-long-slides/previews/10.png)

**Trên slide:** Hai initial judgments riêng biệt; adjudicator xử lý bất đồng.

**Dẫn chứng và trạng thái:** Mục 7–9; [E09] [E10]. Sơn và Long đã có hai packet 50; adjudicator/audit chưa chốt đầy đủ.

**Câu nói gợi ý:** “Hai người cần làm initial trước khi trao đổi. Form và store đã sẵn; chưa có imported human results để báo agreement.”

<!-- PAGE -->
## Đối chiếu slide 11 và 12

### Slide 11 Ba kết quả annotation

<!-- SMALL_IMAGE -->
![Slide 11 Ba kết quả annotation](../artifacts/son-long-slides/previews/11.png)

**Trên slide:** Match cần evidence cùng hàng, non_match có evidence khác, unknown khi chưa đủ rõ.

**Dẫn chứng và trạng thái:** Mục 2, 8, 9; [E07] [E13]. UI không default nhãn; unknown bắt buộc reason.

**Câu nói gợi ý:** “Unknown là kết quả hợp lệ, không bị đổi thành negative để đủ quota. Resolved labels còn cần QA mới vào binary gold.”

### Slide 12 Tách dữ liệu trước tối ưu

<!-- SMALL_IMAGE -->
![Slide 12 Tách dữ liệu trước tối ưu](../artifacts/son-long-slides/previews/12.png)

**Trên slide:** Train/development/held-out có purposes riêng; kiểm overlap cả hai đầu.

**Dẫn chứng và trạng thái:** Mục 7, 12–14; [E09] [E13]. Đã reserve 1.715 records / 29 groups development; chưa full train/held-out split.

**Câu nói gợi ý:** “Planner đã kiểm bằng fixtures. Reservation giảm rủi ro nhưng chưa chứng minh true-identity-disjoint; không nói đã chia xong bộ 300.”

<!-- PAGE -->
## Đối chiếu slide 13 và 14

### Slide 13 Gold release có thể truy vết

<!-- SMALL_IMAGE -->
![Slide 13 Gold release có thể truy vết](../artifacts/son-long-slides/previews/13.png)

**Trên slide:** Gold cần hashes, policy, review revisions, split và QA manifest.

**Dẫn chứng và trạng thái:** Mục 6, 9, 12; [E13]. Có typed release contract và calibration loader; gold publisher/loader chưa có.

**Câu nói gợi ý:** “Calibration package có thể kiểm lại, nhưng gold release còn phải có human QA và consumer loader đúng version.”

### Slide 14 Lộ trình triển khai

<!-- SMALL_IMAGE -->
![Slide 14 Lộ trình triển khai](../artifacts/son-long-slides/previews/14.png)

**Trên slide:** A chuẩn bị, B human-only gold v1, C LLM mở rộng sau.

**Dẫn chứng và trạng thái:** Mục 3, 12–14; [E01]. A/tooling và B0 đã tiến triển; B3 calibration ready, B4a chờ con người.

**Câu nói gợi ý:** “Chưa đưa deadline cứng khi chưa biết reviewer effort và resolved yield. LLM không chặn mốc human-only.”

<!-- PAGE -->
## Đối chiếu slide 15 và 16

### Slide 15 Tiến độ tại ngày 26 tháng 10

<!-- SMALL_IMAGE -->
![Slide 15 Tiến độ tại ngày 26 tháng 10](../artifacts/son-long-slides/previews/15.png)

**Trên slide:** Bảng cũ ghi kết quả lexical chờ bàn giao và human review chưa có runtime.

**Dẫn chứng và trạng thái:** Mục 1, 5–12; [E05] [E09]. Đây là snapshot trước triển khai, cần nói cập nhật.

**Câu nói gợi ý:** “Hiện đã có pilot 100 queries/4.801 pairs, review runtime và packet 50 development. Vẫn chưa có gold; không đọc nguyên trạng thái cũ.”

### Slide 16 LLM hỗ trợ mở rộng

<!-- SMALL_IMAGE -->
![Slide 16 LLM hỗ trợ mở rộng](../artifacts/son-long-slides/previews/16.png)

**Trên slide:** One-shot trước, Agent cho ca khó; proposal vẫn qua validator và người duyệt.

**Dẫn chứng và trạng thái:** Mục 3, 14; [E13] [E18]. Mới là hướng mở rộng, chưa có business-labeling model calls.

**Câu nói gợi ý:** “Hình slide dùng AI minh họa không phải LLM gán nhãn. Chỉ nghiên cứu provider/Agent khi có quyền, budget và evidence về lợi ích.”

<!-- PAGE -->
## Đối chiếu slide 17 và 18

### Slide 17 Những quyết định cần nhóm chốt

<!-- SMALL_IMAGE -->
![Slide 17 Những quyết định cần nhóm chốt](../artifacts/son-long-slides/previews/17.png)

**Trên slide:** Identity policy, label budget, reviewers/adjudicator và matcher contract.

**Dẫn chứng và trạng thái:** Mục 7, 12–14; [E08] [E16]. Task, target 300, reviewers 2 và calibration được xác nhận; nhiều điều kiện khác còn mở.

**Câu nói gợi ý:** “Nhóm cần chốt full pool, classes/split/QA và consumer contract; giảng viên xác nhận mức feasibility có đủ cho đề tài không.”

### Slide 18 Golden dataset có thể kiểm chứng

<!-- SMALL_IMAGE -->
![Slide 18 Golden dataset có thể kiểm chứng](../artifacts/son-long-slides/previews/18.png)

**Trên slide:** Mục tiêu bàn giao dataset, manifest, QA report và loader cho matcher.

**Dẫn chứng và trạng thái:** Mục 1, 12–14; [E13]. Đây vẫn là target; hiện mới calibration readiness.

**Câu nói gợi ý:** “Chưa nghiệm thu toàn task raw-to-gold. Mốc hôm nay có thể bàn giao để hai người bắt đầu tạo reference judgments.”

<!-- PAGE -->
## Đối chiếu slide 19 và 20

### Slide 19 Phụ lục ví dụ judgment

<!-- SMALL_IMAGE -->
![Slide 19 Phụ lục ví dụ judgment](../artifacts/son-long-slides/previews/19.png)

**Trên slide:** Ba cặp giả minh họa match, khác ngòi non_match và thiếu chi tiết unknown.

**Dẫn chứng và trạng thái:** Mục 2, 8, 9; [E07]. Guideline còn có 20 fabricated cases, không phải business gold.

**Câu nói gợi ý:** “Các ví dụ giúp reviewer hiểu cùng rule. Không lấy labels minh họa hoặc UI test làm bằng chứng chất lượng trên 50 cặp thật.”

### Slide 20 Phụ lục số liệu và nguồn kiểm chứng

<!-- SMALL_IMAGE -->
![Slide 20 Phụ lục số liệu và nguồn kiểm chứng](../artifacts/son-long-slides/previews/20.png)

**Trên slide:** 2.245.197 input = 2.224.014 accepted + 21.183 quarantine; 7.186 companies.

**Dẫn chứng và trạng thái:** Mục 4, 6 và nguồn E02/E03. Các counts vẫn khớp; manifest hashes được ghi ở phụ lục báo cáo.

**Câu nói gợi ý:** “Đây là số đo source compliance, không precision/recall. Có thể mở reports counts/hashes để tái kiểm mà không đưa raw rows lên slide.”


<!-- PAGE -->
## 18 Danh mục nguồn kiểm chứng

Các mã E được dùng xuyên báo cáo. Paths tính từ repo D:\clone\DO-AN\AutoLabeling. Word đã nhúng ảnh slide và các số liệu cần hiểu; người đọc không cần truy cập raw để theo dõi lập luận. Muốn tái kiểm sâu cần source files/repo tương ứng và quyền phù hợp; local links không tự tạo quyền chia sẻ.

### E01 Nhật ký và checklist

Entry 01–13, A/B/C gates, expected/observed, command exits và các quyết định trong ngày.

- `nhatky/2026-10-26.md`
- Checklist tại thời điểm báo cáo đã được thay ở K34; xem
  [workboard hệ thống10k hiện tại](../nhatky/CHECKLIST_HE_THONG_GAN_NHAN_10K.md).
- `nhatky/YEU_CAU_KY_THUAT.md`

### E02 Full source preflight

input_rows, accepted_rows, quarantined_rows, eligible_companies, raw_mutations, elapsed_seconds=252.037.

- `nhatky/data-preflight-2026-10-26.json`

### E03 Source và metadata profile

Bốn files/bytes, unit quality, tables, attribute/description/specification coverage; chỉ aggregates.

- `nhatky/DATA_OVERVIEW.md`
- `nhatky/data-schema-profile-2026-10-26.json`
- `nhatky/data-metadata-profile-2026-10-26.json`

### E04 Baseline pilot thật

100 queries / 979 hits / 979 pairs, current_session_seconds=978.922 và peak_memory_bytes=394407936.

- `nhatky/b0-baseline-pilot.log`
- `data/baseline/catalog_handoff_pilot_v1/run_summary.json`

### E05 Lexical pilot và publication

100 queries / 4.801 hits / 4.801 pairs, unlabeled, evaluation NOT_RUN, artifact digests.

- `nhatky/b0-lexical-pilot.log`
- `nhatky/b0-pilot-publication-verification.json`

### E06 Handoff và inventory

4.751 records, scope/evidence/directions/count checks, 90 components và unit/rank slices.

- `nhatky/b0-handoff-inspection.json`
- `nhatky/b0-pilot-readiness-inventory.json`

### E07 Guideline và ví dụ giả

20 cases: 6 match / 8 non_match / 6 unknown. Bytes guideline được pin trong scoped approval, không sửa file để đổi nghĩa approval.

- `docs/material-goods-annotation-guideline.md`
- `tests/fixtures/annotation_calibration_cases.json`

### E08 Approval calibration

Sơn duyệt guideline/calibration development; sample_pairs=50; purpose development; source/run/guideline hashes và approval_scope.

- `configs/annotation/calibration_development_v1.json`

### E09 Real calibration acceptance

50 pairs/80 displayed records/1.715 reserved/29 groups; source 4 và baseline 24/lexical 10/calibration 10 artifacts digest PASS; ZIP byte checks.

- `nhatky/calibration-final-acceptance-2026-10-26.json`
- `nhatky/calibration-preparation-2026-10-26.json`
- `nhatky/calibration-handoff-archives.json`



### E10 Store hiện tại và initial report

Fresh inspect-review-store khi tổng hợp vẫn 2 packets/50 tasks/0 submissions/0 revisions. Không bao gồm browser drafts hoặc JSON chưa import.

- `nhatky/calibration-store-initial-state.json`
- `nhatky/calibration-before-review.json`

### E11 Software test evidence

Entry 07–13 ghi các command/exit/counts. Mốc cuối 645 passed/1 skip; tăng 239 từ 406. Node harness đi qua packet tests.

- `nhatky/2026-10-26.md`
- `tests/test_annotation_contracts.py`
- `tests/test_annotation_handoff.py`
- `tests/test_annotation_sampling.py`
- `tests/test_annotation_review_store.py`
- `tests/test_annotation_calibration.py`
- `tests/test_calibration_packets.py`

### E12 Git history

Base 0090bcc tới HEAD 6fe1dfc; 12 commits triển khai ngày 26/10. Có thể kiểm bằng git log --date=iso-strict; commit time không phải effort.

- `.git`
- `AGENTS.md`

### E13 Code và thiết kế thực thi

Phân biệt contracts/planner/importer/calibration loader đã có và adjudication/gold publisher/consumer loader còn thiếu.

- `src/entity_matching/annotation/`
- `docs/annotation-contracts.md`
- `docs/annotation-sampling.md`
- `docs/annotation-review-store.md`
- `docs/candidate-handoff-verification.md`
- `docs/gold-v1-implementation-checkpoint.md`

### E14 Hướng dẫn và gói reviewer

Sơn 01 / Long 02; hai ZIP riêng chưa gửi; screenshot là fabricated UI. Business packets không nằm trong Git.

- `docs/calibration-operator-guide.md`
- `data/annotation/calibration-v1/`
- `data/annotation/calibration-handoff-v1/`
- `artifacts/calibration-review-preview.png`

### E15 Deck 20 slides

20 PNG/layouts và speaker-note source. Validation 20 slides/4 native tables/1 native chart/6 illustrations, issues=[]; đọc snapshot trước implementation, không claim PowerPoint app QA.

- `artifacts/son-long-slides/build-deck.mjs`
- `artifacts/son-long-slides/previews/`
- `artifacts/son-long-slides/validation.json`

### E16 Experiment và decisions

Target 300 được chọn; pool 500/classes/audit còn proposal. Scope approval calibration khác approval full experiment.

- `docs/gold-v1-experiment-contract.md`
- `docs/gold-v1-small-protocol.draft.md`
- `nhatky/YEU_CAU_BAN_GIAO.md`

### E17 Exact Linux symlink test

1 passed/0 skipped, Linux / Python 3.11.17; host module/test SHA matches; không mount business data hoặc thay guard.

- `nhatky/a02-linux-result.json`
- `nhatky/a02-linux-test-retry.log`

### E18 Đề cương và cascade lịch sử

Proposal §7.2 dùng M=50/100/200/500, V riêng; LLM/Agent là hướng thiết kế, không runtime nghiệm thu hôm nay.

- `docs/weakly-supervised-entity-matching-research-proposal.md`
- `docs/candidate-to-gold-flow.md`
- `docs/agent-assisted-labeling-plan.md`


<!-- PAGE -->
## 19 Phiên bản và cách tái kiểm

Các hashes dưới đây đã được đối chiếu với reports. Chỉ sử dụng đúng versions khi kiểm nhận; không lấy thư mục latest làm quyền sử dụng.

### Các manifest đã pin

Raw clone
```text
ba9cad9bb7f52d9452d8817194f78caf88cd79ecb61dbcc506ea019f0f3eb108
```
Baseline snapshot
```text
64c389a5ea9cad4aed675bc4ca78e8aafae484dba67dd2a51c66053ba16cff86
```
Lexical run
```text
c7be09cc681b34a030cb3a341c0df6dea3a67286c853ff3d40fecb88b57e46be
```
Calibration packet release
```text
e0811c63d1de34a1366ade6212ef25cfce7d46619647162ed7bec1057c14e3ff
```

Các hashes nhận diện đúng artifact/version, không là chữ ký con người hoặc chứng nhận semantic correctness. Tài liệu này không thay đổi dữ liệu nguồn, không nhập nhãn, không tự sửa deck và không phát hành gold.


### Tái kiểm tại repo

```text
uv run --locked emlab inspect-review-store --store-dir data/annotation/calibration-v1-review-store
uv run --locked emlab calibration-report --store-dir data/annotation/calibration-v1-review-store
git log --date=iso-strict
```

### Thuật ngữ cần hiểu

| Thuật ngữ | Nghĩa trong báo cáo |
|---|---|
| Record | Một bản ghi nguồn; không tự là shared identity |
| Query và candidate | Record đi tìm và records được retrieval đề cử |
| Evidence | Thông tin quan sát có refs/hash/status, không phán quyết |
| Resolved và unknown | Match/non_match đã đủ điều kiện; unknown giữ riêng |
| Calibration | Thử guideline và quy trình trên development trước batch lớn |
| Manifest và hash | Bản kê phiên bản/file digest để kiểm integrity |
| Adjudication và audit | Xử lý bất đồng; kiểm chất lượng theo protocol/authority |

Báo cáo chốt trạng thái triển khai tại HEAD 6fe1dfc và source reports ngày 26/10/2026. Báo cáo hoặc bản source tài liệu có thể có commit riêng sau mốc đó; không làm tăng số 12 commits triển khai được thống kê ở mục 11.
