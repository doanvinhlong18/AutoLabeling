# Kịch bản cho từng slide ngày 28 tháng 10 năm 2026

Đủ 20 slide của deck Pipeline tạo Golden Dataset ngày 26/10. Lời thoại dùng trạng thái checkpoint 26–27/10 và quyết định LLM → Agent → human hiện hành; không có run mới để tạo số liệu cho kịch bản.

Đọc lời thoại và câu chuyển trang. Ghi chú cùng nguồn chỉ để tra cứu, không cần đọc tên file. Slide 07/10/14/15/16 cần nói rõ nội dung trên hình là lịch sử. Slide 19–20 là phụ lục có lời thoại riêng. Chưa bấm giờ thực tế.

## Slide 01 Pipeline tạo Golden Dataset

Mục đích: Mở đầu bằng vấn đề và xác định vị trí phần dữ liệu trong toàn đồ án.

“Em xin trình bày phần pipeline dữ liệu mà em và Long đang phụ trách. Ban đầu, đề tài xuất phát từ nhu cầu đối sánh vật tư hàng hóa trong doanh nghiệp: các cách viết khác nhau có thể đang chỉ cùng một mặt hàng.”

“Hướng hiện tại mở rộng thành Entity Matching trong điều kiện ít nhãn. Toàn đồ án gồm tạo nhãn, học mô hình và đưa mô hình vào ứng dụng. Phần em và Long là xây đầu vào có nhãn đáng tin cậy cho bước học mô hình. Hàng hóa là miền đầu tiên; khả năng tổng quát sang miền khác vẫn cần thực nghiệm.”

Chuyển trang: “Trước hết, em xin làm rõ thế nào là hai mô tả chỉ cùng một mặt hàng.”

Nguồn và cách kiểm: Bản tổng kết đầy đủ trang 2–4; docs/weakly-supervised-entity-matching-research-proposal.md và docs/entity-matching-end-to-end-architecture-plan.md.

## Slide 02 Bài toán đối sánh hàng hóa

Mục đích: Giải thích identity và vì sao tên gần giống chưa đủ.

Lời nhắc: Ví dụ trên slide là tự tạo để minh họa, không phải hai dòng nghiệp vụ đã được xác nhận.

“Ví dụ ở đây là hai cách viết mô tả bút, cùng nhắc model M05, màu xanh và ngòi 0,5 mm. Những thông tin này là thuộc tính được đặt trong ví dụ, không phải kết quả đo dữ liệu thật. Câu hỏi cần trả lời là hai mô tả có cùng SKU, tức cùng biến thể hoặc quy cách bán cụ thể, hay không.”

“Chúng em không kết luận match chỉ vì hai tên gần giống. Nếu chưa rõ brand, model, màu hoặc cấu trúc pack là gì và thuộc tính nào quyết định SKU, cặp đó vẫn có thể phải giữ unknown. Cùng loại hàng hoặc thay thế được trong nghiệp vụ cũng chưa đồng nghĩa cùng SKU.”

Chuyển trang: “Từ định nghĩa này, đầu ra cần tạo sẽ là các cặp có quyết định và bằng chứng.”

Nguồn và cách kiểm: artifacts/son-long-slides/build-deck.mjs, slide 02; docs/material-goods-annotation-guideline.md, mục 1–3.

## Slide 03 Đầu ra nhóm cần

Mục đích: Mô tả sản phẩm bàn giao bằng ngôn ngữ dễ hiểu.

“Đầu ra chúng em cần là một bộ cặp hàng hóa có nhãn theo cùng quy tắc, kèm bằng chứng và lịch sử duyệt. Match nghĩa là đủ bằng chứng cùng identity; non_match nghĩa là có bằng chứng khác identity; unknown nghĩa là chưa đủ thông tin để quyết định.”

“File candidate do retrieval tạo ra vẫn chưa có nhãn. Đề xuất LLM hay Agent là một lớp riêng. Chỉ khi nhãn đáp ứng quy trình human review, xử lý bất đồng và QA đã chốt thì mới được đưa vào gold release. Unknown vẫn phải lưu riêng, không đổi thành non_match để làm đầy bộ dữ liệu.”

Chuyển trang: “Để tạo được đầu ra đó, phần việc của em và Long được chia như sau.”

Nguồn và cách kiểm: docs/llm-agent-human-review-workflow.md, mục 2–3; docs/gold-v1-experiment-contract.md.

## Slide 04 Phần việc của Sơn và Long

Mục đích: Nêu phần đã phân công và trách nhiệm chung.

Lời nhắc: Slide ghi hướng phân công ở thời điểm tạo deck. Hai bạn cùng phụ trách pipeline raw đến gold; chưa tự gán training hoặc serving cho ai.

“Long phụ trách lexical, tức bước tìm các cặp bản ghi đáng so sánh. Phần annotation tập trung vào quy tắc gán nhãn, bằng chứng hiển thị, human review, QA và bàn giao dữ liệu cho matcher. Em điều phối phần này cùng Long.”

“Ở luồng hiện tại, LLM đề xuất nhãn và Agent review trước, sau đó em và Long duyệt cuối trên hai form riêng. Mỗi người phải tự đưa quyết định, có thể đồng ý hoặc sửa nhãn máy. Nhóm còn cần chốt người phân xử khi bất đồng và người duyệt chất lượng release.”

Chuyển trang: “Về đầu vào, chúng em hiện có nguồn catalog với quy mô và tình trạng như sau.”

Nguồn và cách kiểm: Phân công của Sơn trong hội thoại; docs/llm-agent-human-review-workflow.md, mục 2 và 5.

## Slide 05 Dữ liệu nguồn đã sẵn sàng

Mục đích: Nêu cách đếm trước khi diễn giải quy mô.

Lời nhắc: Số liệu thuộc checkpoint ngày 26/10/2026, không phải lượt quét mới trong lúc viết kịch bản.

“Nguồn hiện có là danh mục hàng hóa và các bảng tra cứu, chưa có hóa đơn thật. Để kiểm nguồn, bộ preflight đọc toàn bộ bảng MaterialGoods trong SQLite, kiểm ID, company, tên và tham chiếu, rồi đối chiếu từng dòng với file accepted hoặc quarantine và schema tương ứng.”

“Bộ đếm xác nhận 2.224.014 bản ghi accepted. Khi gom các company khác nhau xuất hiện trong những bản ghi accepted đó, có 7.186 company. Accepted là hợp contract nguồn, chưa có nghĩa nội dung hàng hóa đúng hoặc đã có nhãn match.”

“Dung lượng khoảng 1,824 GB là tổng kích thước theo bytes của bốn file nguồn, gồm database, accepted, quarantine và manifest, chia theo đơn vị GB thập phân. Đây là dung lượng file trên đĩa, không phải RAM sử dụng hay tốc độ xử lý.”

Chuyển trang: “Dù hợp contract nguồn, một số thông tin vẫn chưa đủ tin cậy để dùng làm bằng chứng.”

Nguồn và cách kiểm: nhatky/data-preflight-2026-10-26.json; nhatky/DATA_OVERVIEW.md; src/entity_matching/catalog/source.py, iter_catalog và inspect_catalog. Tổng bytes 1.824.069.325 / 1.000.000.000 ≈ 1,824 GB.

## Slide 06 Chất lượng evidence cần kiểm soát

Mục đích: Giải thích cách tính chart về đơn vị tính và tác động lên gán nhãn.

“Biểu đồ này được tạo từ SQL đọc-only trên các dòng thỏa điều kiện accepted. Chúng em nối hàng hóa với bảng Unit bằng UnitID, kiểm có tham chiếu hay không, rồi so company của unit với company của hàng hóa và kiểm tên unit có rỗng không.”

“Đếm theo các điều kiện đó cho ra 2.058.493 bản ghi có unit cùng scope và tên không rỗng, 158.165 không cung cấp UnitID, và 7.356 tham chiếu unit thuộc company khác. Ba nhóm cộng lại đúng tổng accepted.”

“Số 7.356 là số bản ghi có lookup unit khác company, không phải số cặp non_match. Các unit này phải giữ untrusted. Ngay cả unit cùng scope cũng chưa đủ chứng minh hai hàng có cùng quy cách đóng gói.”

Chuyển trang: “Vì vậy pipeline phải giữ cả bằng chứng và mức độ tin cậy ở từng bước.”

Nguồn và cách kiểm: nhatky/data-schema-profile-2026-10-26.json, eligible_unit_profile; slide 06 speaker notes. 2.058.493 + 158.165 + 7.356 = 2.224.014.

## Slide 07 Quy trình tạo gold v1

Mục đích: Trình bày luồng hiện hành và sửa cách hiểu human-only trên slide cũ.

Lời nhắc: Cần nói ngay: slide mang lộ trình cũ ngày 26/10; phần LLM–Agent đã được đưa vào flow chính theo quyết định sau đó.

“Em xin cập nhật luồng so với hình cũ. Dữ liệu nguồn được kiểm và tạo evidence; lexical tìm candidates; bước lấy mẫu khóa những cặp cần xem. LLM gán nhãn đề xuất trước, code kiểm hợp lệ, rồi Agent review và hỗ trợ điều tra ca khó bằng tools chỉ đọc.”

“Kết quả máy tiếp tục qua validator, sau đó em và Long tự duyệt. Những bất đồng cần phân xử và những nhãn đủ điều kiện mới qua QA để phát hành gold. Code kiểm được schema, hash và quyền evidence; việc các kiểm tra đó pass chưa chứng minh nhãn đúng về hàng hóa.”

“Hiện khung phần mềm đã có prototype, nhưng chưa chạy LLM thật và chưa có gold release.”

Chuyển trang: “Trong luồng này, thành phần chọn hai bản ghi để so sánh là lexical, em xin giải thích cụ thể hơn.”

Nguồn và cách kiểm: docs/llm-agent-human-review-workflow.md; docs/llm-agent-acceptance.md, mục 1 và 6–7.

## Slide 08 Lexical tìm các cặp đáng xem

Mục đích: Phân biệt cấu hình top K, quy mô pilot và số cặp thực tế.

Lời nhắc: Các số 50 và 100 là quy mô cấu hình; 4.801 là số cặp quan sát sau chạy và kiểm lại.

“Lexical có hai kênh trên view giữ dấu và bỏ dấu, vẫn giữ nguyên raw. Mỗi kênh được cấu hình lấy tối đa 50 kết quả sau khi loại cùng company; RRF hợp nhất thứ hạng và giữ tối đa 50 candidate cho mỗi query. Mức 50 là lựa chọn cấu hình, chưa phải ngưỡng tối ưu đã đo bằng gold.”

“Pilot đặt trước 100 bản ghi làm query: chia company thành năm nhóm theo số accepted records và lấy 20 query mỗi nhóm bằng hash với seed cố định để chạy lại ra cùng mẫu. Đây là pilot kỹ thuật, chưa chứng minh đại diện toàn catalog.”

“Sau retrieval và khử cặp trùng theo ID hai phía, bộ đếm ghi nhận 4.801 cặp duy nhất. Bộ kiểm bàn giao đọc lại và đối chiếu cặp với records, scope, hash và evidence nguồn. Đây vẫn là candidates chưa nhãn, chưa thể suy ra accuracy hoặc recall.”

Chuyển trang: “Để phần gán nhãn sử dụng được, mỗi cặp phải được bàn giao cùng bằng chứng và nguồn gốc.”

Nguồn và cách kiểm: configs/experiments/catalog_lexical_v2.json; configs/baselines/catalog_handoff_pilot_v1.json; nhatky/b0-lexical-pilot.log; nhatky/b0-handoff-inspection.json. Seed là 42, tham số tái lập, không phải kết quả đánh giá.

## Slide 09 Bàn giao một cặp kèm evidence

Mục đích: Giải thích contract giữa retrieval và annotation.

“Bàn giao không chỉ gồm hai chuỗi tên. Mỗi record có ID, scope/company, hash và bằng chứng như tên hàng, unit được phép tin cậy hoặc cờ missing/untrusted. Retrieval còn giữ phương pháp, hướng tìm và thứ hạng để truy lại vì sao cặp xuất hiện.”

“Trước khi review, bộ kiểm đối chiếu các tham chiếu với nguồn đã khóa. Nhãn LLM, kết quả Agent và human judgments được lưu riêng, không ghi đè candidate đã publish. Nhờ đó, khi một nhãn thay đổi, chúng em vẫn biết thay đổi ở bước nào và đang nói về đúng cặp nào.”

Chuyển trang: “Sau bước máy đề xuất và review, em và Long sẽ duyệt cuối như thế nào?”

Nguồn và cách kiểm: docs/candidate-handoff-verification.md; docs/llm-agent-human-review-workflow.md, mục 3; src/entity_matching/annotation/handoff.py.

## Slide 10 Human review độc lập

Mục đích: Làm rõ độc lập giữa hai người khác với độc lập với model.

Lời nhắc: Slide mô tả blind review lịch sử. Luồng hiện hành là assisted review sau LLM và Agent.

“Ở flow cập nhật, em và Long cùng thấy evidence, nhãn ban đầu của LLM và kết quả Agent, nhưng mỗi người tự nộp judgment trên form riêng, không xem judgment người kia trước khi nộp initial review.”

“Vì cùng thấy đề xuất máy, đây là review có hỗ trợ. Hai người đồng ý với nhau có thể vẫn cùng chịu ảnh hưởng từ một đề xuất sai. Do đó agreement chưa đủ để gọi là độ chính xác độc lập của LLM hoặc Agent.”

“Nếu cần chấm chất lượng máy, nhóm phải tổ chức reference được tạo hoặc audit độc lập với proposal đang đánh giá. Người xử lý bất đồng và người audit release vẫn cần phân công rõ.”

Chuyển trang: “Khi duyệt, cả máy và người đều phải dùng cùng định nghĩa cho ba nhãn sau.”

Nguồn và cách kiểm: docs/llm-agent-human-review-workflow.md, mục 2 và 6; docs/llm-agent-acceptance.md, mục 4–5.

## Slide 11 Ba kết quả annotation

Mục đích: Định nghĩa nhãn mà người nghe có thể áp dụng được.

“Match là đủ bằng chứng để kết luận cùng identity theo policy. Non_match là có bằng chứng phân biệt hai identity. Unknown là thông tin còn thiếu hoặc xung đột chưa giải quyết, nên chưa quyết định được.”

“Ví dụ, khác model chính thức có thể là non_match nếu policy xác định model đó phân biệt SKU. Chỉ khác cách viết hoặc thiếu brand/model thì không tự thành non_match. Mặt khác, tên giống mà thiếu thuộc tính phân biệt cũng không tự thành match.”

“Timeout, API lỗi hoặc JSON không hợp lệ là lỗi thực thi, phải báo riêng. Không tạo một judgment unknown giả để lấp lỗi, và cũng không đổi unknown thành negative để đủ số lượng.”

Chuyển trang: “Ngoài định nghĩa nhãn, cách chia dữ liệu cũng quyết định kết quả đánh giá có đáng tin hay không.”

Nguồn và cách kiểm: docs/material-goods-annotation-guideline.md, mục 2–3; docs/llm-agent-human-review-workflow.md, mục 3.

## Slide 12 Tách dữ liệu trước tối ưu

Mục đích: Giải thích train dev held-out và trạng thái target v1-small.

Lời nhắc: Các số về target là kế hoạch đã chọn; chưa phải lượng nhãn đã hoàn thành hoặc cỡ mẫu đã chứng minh đủ thống kê.

“Train dùng để học model. Development dùng thử và chọn prompt, rule hoặc cấu hình. Held-out giữ riêng để đánh giá cuối, không dùng sửa phương pháp. Cần tách theo record và lineage trước khi tối ưu; nếu cùng record xuất hiện ở cả train và test thì kết quả có thể bị lạc quan do rò dữ liệu.”

“Target v1-small đã chọn là 300 nhãn resolved, dự kiến 200 train, 50 dev và 50 held-out. Đây là quy mô kế hoạch để kiểm chứng quy trình sớm, không phải kết quả đo hoặc tính toán chứng minh đủ statistical power. Class balance, split và QA chi tiết vẫn cần chốt.”

“Bộ calibration hiện tại thuộc development, không tự chuyển thành held-out. Unknown không được tính vào target resolved.”

Chuyển trang: “Khi nhãn đạt điều kiện, chúng em cần đóng gói thành một release có thể truy lại đầy đủ.”

Nguồn và cách kiểm: docs/gold-v1-experiment-contract.md; docs/gold-v1-small-protocol.draft.md; docs/annotation-sampling.md.

## Slide 13 Gold release có thể truy vết

Mục đích: Giải thích manifest và gold còn là mục tiêu cần hoàn thiện.

“Một gold release cần trả lời được: nhãn dựa trên source nào, evidence nào, policy nào, LLM/Agent version nào nếu có dùng, ai đã review và bất đồng được giải quyết thế nào. Dataset phải có version và manifest khóa các file bằng hash.”

“Hash giúp phát hiện bytes thay đổi và kiểm đúng bộ dữ liệu đang dùng; nó không chứng minh nhãn đúng về nghiệp vụ. Vì vậy vẫn cần QA semantic và người duyệt release. Consumer matcher phải đọc đúng version đã được chấp nhận.”

“Hiện đã có publish và reload cho assisted run kỹ thuật. Gold publisher/loader nghiệp vụ, adjudication và release approval vẫn chưa hoàn tất; chúng em chưa phát hành gold thật.”

Chuyển trang: “Em xin chuyển sang lộ trình cập nhật để đi từ prototype đến kết quả nghiệm thu.”

Nguồn và cách kiểm: docs/llm-agent-acceptance.md, mục 2 và 6; docs/llm-agent-human-review-workflow.md, mục 3–4.

## Slide 14 Lộ trình triển khai

Mục đích: Thay lộ trình human-only cũ bằng các gate hiện hành.

Lời nhắc: Không đọc nguyên nội dung gold human-only trước rồi mới thêm LLM trên slide cũ.

“Lộ trình trên slide được tạo trước khi chốt LLM gán nhãn, Agent review, human duyệt cuối. Lộ trình cập nhật bắt đầu bằng test model thật trên vài cặp giả để kiểm kết nối, format và ghi usage. Sau đó mới chạy pilot development bằng data thật khi quyền dữ liệu, provider, budget và protocol đã chốt.”

“Tiếp theo là em và Long review, xử lý bất đồng, hoàn thiện lịch sử sửa nhãn, QA và gold publish/reload. Khi có dữ liệu đủ điều kiện, nhóm mới chạy các đối chứng training và đánh giá miền khác. Phần serving triển khai theo phạm vi nghiệm thu đã thống nhất.”

“Các mốc sau phụ thuộc người review, reference và QA; chúng em chưa cam kết lịch hoàn thành khi các điều kiện đó còn mở.”

Chuyển trang: “Với lộ trình đó, em xin cập nhật chính xác phần nào đã làm được đến checkpoint gần nhất.”

Nguồn và cách kiểm lịch sử: docs/llm-agent-human-review-workflow.md;
docs/llm-agent-acceptance.md, mục 3 và 6. Checklist cũ đã được thay ở K34 bằng
[workboard hệ thống10k](../nhatky/CHECKLIST_HE_THONG_GAN_NHAN_10K.md).

## Slide 15 Tiến độ tại ngày 26 tháng 10

Mục đích: Báo checkpoint mới và giải thích số test số mẫu.

Lời nhắc: Bảng trên slide đã cũ. Dùng lời thoại dưới đây, số liệu kiểm nhận gần nhất thuộc ngày 26–27/10.

“Em xin cập nhật bảng cũ: nguồn và lexical pilot đã chạy, output đã được kiểm bàn giao. Calibration đã chuẩn bị 50 cặp. Số 50 là quy mô đặt trước: planner chia cặp theo rank retrieval và số phía có unit tin cậy, lấy mẫu cân bằng bằng hash/seed, rồi kiểm packet đủ số cặp; chưa phải đã duyệt xong 50 nhãn.”

“Prototype assisted đã có controller LLM–Agent, tools, validator, form và evaluator. Lệnh pytest chạy bộ kiểm thử trên dữ liệu giả ghi 725 test pass và 1 skip do quyền symlink Windows. Đó là số ca kiểm hành vi phần mềm, không phải số cặp hàng hóa đúng.”

“Demo dùng 20 cặp tự tạo, lấy từ fixture, với phản hồi máy viết sẵn để kiểm luồng. Chưa gọi model thật, chưa có gold, chưa train matcher và chưa có kết quả đa miền. Vì vậy hiện chỉ kết luận phần mềm đã được kiểm kỹ thuật.”

Chuyển trang: “Phần LLM và Agent đã có khung, nhưng còn cần kiểm gì trước khi chạy và đánh giá thật?”

Nguồn và cách kiểm: nhatky/calibration-preparation-2026-10-26.json; artifacts/assisted-acceptance-2026-10-27/final-acceptance.json; docs/llm-agent-acceptance.md. Demo không dùng một LLM thật.

## Slide 16 LLM hỗ trợ mở rộng

Mục đích: Giải thích Agent cụ thể và điều kiện chạy thật.

Lời nhắc: LLM–Agent hiện đã vào flow chính, không còn mặc định chờ sau gold v1. Routing chỉ ca khó chưa phải quyết định tối ưu đã chốt.

“Trong prototype hiện tại, LLM annotator đưa nhãn ban đầu. Agent reviewer xem lại, có thể giữ, đề xuất sửa hoặc giữ unknown, và dùng tools chỉ đọc evidence của đúng cặp hoặc so sánh unit. Controller đang thực hiện stage review cho từng cặp; độ sâu và routing ca khó còn cần pilot.”

“Đã có adapter DeepSeek và Ollama, nhưng chưa live smoke. API key chỉ giải quyết truy cập provider. Muốn chạy data thật còn cần chốt trường được gửi, model, budget và protocol. Agent không có quyền tự mở rộng tool hoặc tự duyệt gold.”

“Để biết Agent có ích không, cần so LLM ban đầu với sau Agent trên cùng reference độc lập, đếm cả ca sửa sai thành đúng lẫn sửa đúng thành sai, cùng chi phí và công human. Hiện chưa có kết quả đó trên data thật.”

Chuyển trang: “Do đó những nội dung cần nhóm và thầy/cô cùng chốt có ngữ cảnh cụ thể như sau.”

Nguồn và cách kiểm: docs/llm-agent-acceptance.md, mục 1 và 3–6; docs/llm-agent-human-review-workflow.md, mục 5–6.

## Slide 17 Những quyết định cần nhóm chốt

Mục đích: Xin ý kiến bằng câu hỏi cụ thể, tránh ký hiệu nội bộ.

Lời nhắc: Task hiện tại là catalog identity; target nhỏ và Sơn/Long duyệt cuối đã có lựa chọn. Không hỏi lại như mọi thứ đều chưa quyết.

“Task hiện tại đã chọn là đối sánh catalog khác company ở mức SKU. Em xin ý kiến về phần còn mở: với đề tài tổng quát, mức nghiệm thu cuối bắt buộc gồm label factory, học bán giám sát, serving và thí nghiệm ngoài miền hàng hóa đến đâu?”

“Nếu dùng API, tên hàng và đơn vị tính nào được phép gửi, ai xác nhận quyền, và budget pilot bao nhiêu? Khi em và Long bất đồng thì ai phân xử, ai audit và duyệt release? Nếu muốn đo chất lượng LLM/Agent, nhóm tổ chức nhãn chuẩn độc lập thế nào?”

“Về bàn giao, matcher cần dữ liệu theo cặp hay theo nhóm candidates của một query, gồm những trường nào? Nhóm cần thống nhất contract này cùng cách lấy mẫu, split và QA. Em mong chốt các quyết định này để tránh tạo dữ liệu đúng kỹ thuật nhưng chưa đúng mục đích sử dụng.”

Chuyển trang: “Sau khi chốt các điều kiện đó, sản phẩm bàn giao của hai chúng em sẽ hướng tới mục tiêu ở slide cuối.”

Nguồn và cách kiểm: docs/gold-v1-experiment-contract.md; docs/llm-agent-human-review-workflow.md, mục 5–6; bản tổng kết đầy đủ trang 13.

## Slide 18 Golden dataset có thể kiểm chứng

Mục đích: Kết bài trước phần phụ lục và mời phản hồi.

“Mục tiêu của em và Long là dataset có nhãn được duyệt, có bằng chứng, nguồn gốc, version và báo cáo QA để matcher sử dụng được. Bộ dữ liệu đó cũng là nền cho các đối chứng học ít nhãn và đánh giá khả năng áp dụng ở miền khác.”

“Hiện đã có nền tảng dữ liệu, lexical pilot và prototype assisted. Việc tiếp theo là model pilot thật, human review, phân xử và gold QA. Chúng em chưa khẳng định đã có gold hoặc phương pháp tổng quát tốt hơn. Em xin ý kiến nhóm và thầy/cô về scope cùng các điều kiện vừa nêu.”

Chuyển trang: “Phần trình bày chính của em kết thúc ở đây. Em có thêm ví dụ nhãn và cách kiểm số liệu ở phần phụ lục để trao đổi nếu cần.”

Nguồn và cách kiểm: docs/llm-agent-human-review-workflow.md; docs/llm-agent-acceptance.md; bản tổng kết đầy đủ trang 4 và 12–14.

## Slide 19 Phụ lục ví dụ judgment

Mục đích: Dùng khi được hỏi gán nhãn dựa vào đâu.

Lời nhắc: Có lời thoại dù là phụ lục; nếu không dùng thì dừng sau slide 18. Toàn bộ cặp trên slide là ví dụ tự tạo.

“Các ví dụ này minh họa quy tắc, không phải nhãn đo trên business data. Cặp A giả định có đủ bằng chứng cùng brand, model, màu, ngòi và quy cách theo policy, nên minh họa match.”

“Cặp B giả định cùng dòng model nhưng ngòi 0,5 mm khác 0,7 mm. Hai giá trị do người soạn đặt để tạo tình huống phân biệt SKU, không phải số đo vật lý của hàng thật. Nếu policy coi thuộc tính này quyết định identity và evidence đủ thì minh họa non_match.”

“Cặp C chỉ có bút bi xanh, thiếu thông tin phân biệt, nên giữ unknown. Điểm cần thống nhất là thuộc tính nào thực sự quyết định identity và evidence nào đã quan sát được; không dùng tên gần giống để ép nhãn.”

Chuyển trang: “Còn các số liệu quy mô trong báo cáo được đếm và kiểm lại theo nguồn ở slide phụ lục tiếp theo.”

Nguồn và cách kiểm: artifacts/son-long-slides/build-deck.mjs, slide 19; docs/material-goods-annotation-guideline.md. Ví dụ là policy-qualified fixtures, không phải evidence model accuracy.

## Slide 20 Phụ lục số liệu và nguồn kiểm chứng

Mục đích: Trả lời ngắn gọn số liệu từ đâu ra và cho phép kết luận gì.

Lời nhắc: Không đọc các con số như tỷ lệ thành công matching.

“Các số ở đây là kết quả kiểm nguồn ngày 26/10. Bộ preflight duyệt toàn bộ MaterialGoods và đối chiếu từng dòng với entities hoặc quarantine. Tổng 2.245.197 dòng phải bằng 2.224.014 accepted cộng 21.183 quarantine; nếu số dòng hay tham chiếu không khớp thì kiểm tra không được coi là pass.”

“Số 7.186 đếm company khác nhau trong accepted, không đếm số dòng của bảng organization. Các file được khóa hash và kiểm lại trước/sau để phát hiện thay đổi bytes. Đó là kiểm tính nhất quán và truy vết nguồn, không chứng minh nhãn hàng hóa đúng.”

“Nếu cần kiểm lại, em có báo cáo preflight, schema profile và handoff/evaluation reports đã lưu. Accuracy của LLM/Agent chỉ có thể báo khi có model run thật và reference phù hợp; hiện chưa có số để kết luận phần đó.”

Chuyển trang: “Em xin hết và xin nhận câu hỏi của nhóm cùng thầy/cô.”

Nguồn và cách kiểm: nhatky/data-preflight-2026-10-26.json; nhatky/data-schema-profile-2026-10-26.json; nhatky/b0-handoff-inspection.json; artifacts/assisted-acceptance-2026-10-27/final-acceptance.json.
