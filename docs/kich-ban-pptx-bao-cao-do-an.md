# Kịch bản tạo PowerPoint — Entity Matching Lab

## Prompt gửi cho AI tạo slide

Tạo PowerPoint 16:9, ngôn ngữ tiếng Việt, 8 slide, phong cách công nghệ tối giản và chuyên nghiệp. Chủ đề: **Entity Matching Lab — từ dữ liệu catalog đến candidate pairs có thể kiểm tra**.

Dùng nền trắng/xanh navy, điểm nhấn xanh dương, xanh lá và vàng. Ưu tiên sơ đồ khối, thẻ số liệu và timeline; không dùng ảnh minh họa ngẫu nhiên. Mỗi slide chỉ giữ 3–5 ý ngắn.

Không hiển thị dữ liệu thô, tên doanh nghiệp, ID record, giá, contact, raw row hoặc kết luận match/non-match. Candidate pair là **chưa nhãn**, không phải gold dataset. QA PASS không phải matching accuracy.

Xuất file `.pptx` với tên `bao-cao-do-an-entity-matching.pptx`.

## Thông tin dự án

- Bài toán: tìm các cặp hàng hóa có khả năng cùng thực thể giữa các tenant nhưng không tự gộp nhầm.
- Nguồn `data/` là bất biến và chỉ đọc.
- Output candidate/experiment đặt trong `artifacts/`, tách khỏi dữ liệu nguồn.
- Baseline hiện tại: BM25 lexical, cross-company retrieval.
- Candidate pair giữ evidence và provenance, `label = null`.
- Semantic search, reranker, gold labels, split chống leakage, training và inference API là các phase tiếp theo.
- Kết quả baseline v0 đã nghiệm thu ngày 20/10/2026: 2.224.014 records, 8.217 queries, 80.345 candidate pairs chưa nhãn.

## Bố cục slide

### Slide 1 — Trang bìa

- Tiêu đề: `ENTITY MATCHING LAB`
- Phụ đề: `Từ dữ liệu catalog đến candidate pairs có thể kiểm tra`
- Dòng nhỏ: `Báo cáo đồ án — ý tưởng, thiết kế, hiện trạng và kết quả baseline`
- Visual: nền navy, một khối xanh dương và motif các node kết nối đơn giản.

### Slide 2 — Ý tưởng và bài toán

- Tiêu đề: `Bài toán cần giải quyết`
- Cột trái: một mặt hàng có thể có tên/mô tả khác nhau giữa các tenant.
- Cột phải: mục tiêu là tạo danh sách candidate để review, không tự suy luận match/non-match.
- Chốt slide: `Đầu ra hiện tại là candidate pool có evidence và provenance.`
- Visual: hai thẻ “Bài toán” và “Mục tiêu”.

### Slide 3 — Thiết kế pipeline

- Tiêu đề: `Thiết kế pipeline`
- Sơ đồ ngang 5 khối:
  `Nguồn bất biến → Preflight chỉ đọc → Retrieval BM25 → Candidate pool → Review / gold`
- Ghi dưới Retrieval: `Semantic search là phase kế tiếp`.
- Ghi dưới Candidate pool: `label = null`.
- Chốt slide: mỗi run khóa source/config/policy và không ghi đè output.

### Slide 4 — Nguyên tắc dữ liệu và an toàn

- Tiêu đề: `Nguyên tắc thiết kế dữ liệu`
- Bốn thẻ:
  - `Nguồn bất biến`: chỉ đọc, có hash/source lock.
  - `Tenant scope`: không mặc định tenant, không gộp chỉ vì tên giống.
  - `Tách output`: `data/` là nguồn, `artifacts/` là output.
  - `Gold độc lập`: không dùng held-out gold để chọn rule/threshold/checkpoint.
- Visual: lưới 2×2, icon khóa/đường dẫn/kính lúp/checklist.

### Slide 5 — Hiện trạng triển khai

- Tiêu đề: `Hiện trạng`
- Cột xanh lá “Đã có”:
  - data contract và strict config
  - read-only catalog preflight
  - BM25 cross-company baseline
  - candidate pair + evidence + QA
  - Data Explorer chỉ đọc
- Cột vàng “Chưa triển khai / chưa nghiệm thu”:
  - semantic embedding retrieval
  - reranker
  - gold labels và split chống leakage
  - model training/inference API
  - precision/recall matching
- Dòng cảnh báo: `Candidate pair không phải gold dataset.`

### Slide 6 — Kết quả baseline

- Tiêu đề: `Kết quả baseline v0 đã nghiệm thu`
- Ba thẻ số liệu lớn:
  - `2.224.014` — records đã xử lý
  - `8.217` — queries được chọn
  - `80.345` — candidate pairs chưa nhãn
- Ghi chú: `Số liệu aggregate, nghiệm thu ngày 20/10/2026.`
- Cảnh báo cuối slide: `QA PASS xác nhận tính toàn vẹn kỹ thuật; không chứng minh precision/recall/accuracy matching.`

### Slide 7 — Semantic search và rerank

- Tiêu đề: `Phase tiếp theo: mở rộng candidate và xếp hạng lại`
- Sơ đồ:
  `BM25 retrieval ─┐`
  `Semantic retrieval ─┼→ Gộp & loại trùng → Rerank → Human review / gold`
- Giải thích ngắn:
  - Semantic retrieval tìm candidate khác cách diễn đạt mà BM25 có thể bỏ sót.
  - Rerank chỉ đổi thứ hạng/đề xuất, không tự tạo nhãn.
  - Mỗi experiment tạo output mới trong `artifacts/` và giữ provenance.

### Slide 8 — Kết luận và lộ trình

- Tiêu đề: `Kết luận`
- Ba ý:
  - Đã có baseline tái lập, candidate pairs có evidence và QA.
  - Chưa có bằng chứng accuracy matching vì chưa có gold độc lập.
  - Ưu tiên tiếp theo: semantic retrieval → rerank → human review/gold → đánh giá held-out.
- Visual: timeline 4 bước và dòng `Cảm ơn`.

## Kiểm tra trước khi bàn giao

- Đủ 8 slide, khổ 16:9, tiếng Việt hiển thị đúng dấu.
- Không có raw data hoặc định danh nghiệp vụ.
- Không gọi candidate là match, positive, gold hoặc training set.
- Không diễn giải QA PASS thành accuracy.
- Số liệu chỉ xuất hiện ở slide 6 và đúng như phần “Thông tin dự án”.
