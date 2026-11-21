# Checklist hệ thống gán nhãn 10k

## Đợt hiện hành từ 20/11/2026: catalog-choice 10.000 query

**Lệnh hiện hành sau review:** `scripts/Run-CatalogChoice10k.ps1 -Prepare -Live
-Overnight -Balanced`. Giữ 183 attempt pilot; chuẩn bị/chạy 9.817 query mới
với seed xen kẽ đủ cụm, tổng budget 10.000. Chi tiết K12 trong nhật ký ngày.

- [x] Balanced/continuation và diagnostics đã kiểm: 1.070 test đạt, một symlink
  skip; Ruff/format đạt; smoke offline ba query thật đạt, gọi 0 API mới.

- [x] Đã chốt DeepSeek, 20 request đồng thời, tối đa 10.000 lượt API/thư mục chạy.
- [x] Có launcher `scripts/Run-CatalogChoice10k.ps1 -Prepare -Live`, checkpoint
  từng query và bỏ qua attempt đã gửi khi chạy tiếp cùng thư mục.
- [x] Có chế độ `-Live -Overnight`: cooldown lỗi tạm thời, probe một query mới
  khi outage, ngưỡng dừng lỗi kéo dài, heartbeat/progress file và chống idle sleep.
  Tiếp tục cùng ledger, giữ tổng budget 10.000 attempt; ca lỗi không tự replay.
  Kiểm sau thay đổi: 1.059 test đạt, một symlink skip; Ruff/format đạt.
- [x] Preflight bàn giao đạt: 50.000 đại diện, 64 cụm, snapshot/index khớp.
- [x] Smoke offline ba query đạt: model/index mở được, đủ 10 ứng viên/query,
  không trùng nguồn đại diện/cùng scope, request teacher chuẩn bị được.
- [x] 75 kiểm thử tập trung kiểm lại đạt; Ruff/format đạt. Lượt toàn repo trước
  đó cùng phiên đạt 1.037 test, một symlink skip do quyền Windows.
- [ ] Chạy đợt 10.000 query, đối soát usage/chi phí và ca lỗi thực tế.
- [ ] Người duyệt xác nhận/sửa proposal, xử lý REVIEW/trùng/miss, kiểm chất lượng
  và xuất nhãn đã duyệt. Chưa có accuracy hoặc nghiệm thu gold cho đợt này.

Mỗi query xét 10 ứng viên để rà thêm; shortlist đầu ra là năm ứng viên đầu +
NONE. Không đếm 10.000 query thành 10.000 cặp 1–1 hoặc mặc định 50.000 nhãn đủ
bằng chứng. Ghi chi tiết và kết quả smoke cuối ở Nhật ký local: `nhatky/2026-11-20.md`..

## Lịch sử luồng V5/10k cặp — giữ để đối chiếu

Cập nhật **01/11/2026 — K48**. Lịch sử thay đổi và thử nghiệm nằm trong nhật ký
ngày/Git; checklist chỉ giữ trạng thái và việc còn phải làm của hệ thống hiện tại.

## Mục tiêu và phạm vi

- Hệ thống xử lý10.000cặp unique có checkpoint và công cụ review dùng được.
- Gold tối thiểu10.000cặp **resolved match/non_match**, được người duyệt và đạt QA.
  Unknown giữ riêng; nhãn máy chưa duyệt là silver, không tính gold.
- Frame hiện tại là **catalog–catalog khác công ty, sellable SKU/quy cách bán**.
  Chưa phải hóa đơn→danh mục của Long. Cần xác nhận mục tiêu ứng dụng với Long
  trước khi dùng bộ này làm benchmark của invoice matching.
- Chỉ giữ runtime labelerV5, jobconfigv2, Sonnet5.5 labeler-only; Agent off.
  BM25 hai kênh/RRF top50, chưa có reranker. Không confidence/prose rationale.

## Đã có và cần giữ

- [x] Immutable source, ID/tenant/evidence/hash; input thiếu scope không tự default.
- [x] Pool mở rộng≥30k và workset train10k đã khóa; không đảo cặp/padding để đủ số.
- [x] V5 gán3nhãn, citation nguồn hai phía, discriminator cho non_match, cause
  cho unknown; source/technical integrity khác với semantic verification.
- [x] Extraction cache có scope/version, chỉ hỗ trợ diagnostics; không lấy rule
  hoặc similarity tự chứng nhận cùng SKU, không tự đổi unknown thành non_match.
- [x] Global transactional calls/tokens/retry/time caps, bounded workers, request
  intent trước HTTP, checkpoint từng cặp, STOP/resume, uncertain reservation.
- [x] Provider error isolation/circuit breaker, fatal auth/billing/request dừng;
  provider recovery opt-in có giới hạn, source/usage/interrupted không tự replay.
- [x] UI200batch, hai reviewer riêng, Agree/Edit/Save, backup/draft/timing và import
  có packet/current-result/policy/reviewer/time binding. Replay không đếm trùng.
- [x] Machine/human/release statuses tách riêng. Blind reference không chứa nhãn
  máy; không đổi assisted exposure thành initial blind sau khi đã thấy proposal.
- [x] Chỉ continuation rõ snapshot pin mới kế thừa run; giữ config/frame/results/
  calls và review-origin, không re-pin parent hoặc nới budget/model qua migration.

## Tình hình dữ liệu

- [x] Frame200batch/10.000unique đã xử lý: **9.991 review_ready, 9 failed, 0pending**.
- [x] Có2gói Sơn/Long ở `artifacts/review-handoff-2026-11-01-k44/`, mỗi gói200form;
  vẫn giữ nguyên sau dọn code. Bản source/pin hiện hành lấy từ
  `configs/annotation/labeling_job_active.v1.json`, không chép hash lịch sử.
- [x] Nhãn máy551match/3.471non_match/5.969unknown. Chỉ4.022proposal resolved.
  Human đã import0, gold0; chưa có con số accuracy theo human reference.
- [ ] Xử lý8source_invalid và1usage invalid có provenance/budget rõ. Không điền
  unknown giả để che lỗi, không coi job INCOMPLETE là đủ10k kết quả hợp lệ.
- [ ] Cùng Long xem30–50cặp thuộc3nhãn, chốt task/guideline, kiểm input có đủ bằng
  chứng và nguyên nhânunknown. Nếu target là invoice→catalog thì định nghĩa input,
  target catalog và no-correspondence riêng, không đổi tên dataset hiện tại.

## Review, reference và QA còn lại

- [x] Chuẩn bị pilot development 360 cặp, gói mù riêng cho hai reviewer,
  checkpoint hai baseline/rule/Agent và báo cáo theo tầng.
  Xem [lệnh chạy pilot](../docs/development-pilot.md).
- [x] Pilot có lệnh xem checkpoint, tự tiếp tục sau lỗi mạng tạm thời và
  dự phòng token đầu vào cho tiền tố gateway. Pilot v2 kế thừa checkpoint v1.
- [ ] Chạy pilot với API thật. Lệnh tự xuất match/non_match theo quyết định của
  nhóm. Nếu cần đo sai số và giá trị Agent theo người, dùng luồng duyệt mù riêng.
- [x] Chuẩn bị đợt silver 1.000 ứng viên theo quyết định thông qua audit ở cấp
  đợt chạy. Preflight dùng `Run-SilverWave1000.ps1`; thêm `-Live` để chạy tới
  mốc 500, rồi `-Live -Continue` để chạy nửa sau. Agent tắt và file nhị phân
  tách khỏi unknown/lỗi.

- [ ] Sơn/Long review thực và import submission/timing riêng; backup cuối buổi.
- [ ] Train theo protocol một người duyệt toàn bộ, người thứ hai duyệt ca rủi ro
  và mẫu ngẫu nhiên; reference/test hai người initial mù và adjudication.
- [ ] Calibration300–500cặp với human reference độc lập, đo thời gian thật; khóa
  dev/config trước held-out confirmation. Không dùng held-out chọn rule/prompt/cap.
- [ ] Đo precision/recall theo class, agreement/kappa, coverage/unknown, technical
  failures, CI; nếu thử Agent sau này đo sai→đúng/đúng→sai và lỗi router bỏ lọt.
- [ ] Khóa thành phần quota match/hard/group, audit rates/threshold/escalation và
  release owner từ dev. Chưa đủ dữ liệu thì báo uncertainty, không tự tick QA.
- [ ] Bất đồng không giải quyết giữ unresolved. Thay guideline phải version và
  đánh giá impact; semantic change review lại affected slice, không rõ thì flag.
- [ ] Xây export adjudicated từ quyết định người thật, giữ history/provenance;
  chưa thực hiện thì NOT_PERFORMED/not_released, không giả gold.
- [ ] Đối soát class/hard composition, identity leakage và unique counts sau review.
- [ ] Nếu thiếu10k resolved đạt QA, bổ sung train theo manifest mới; không tính
  unknown/silver/exclusions/technical failures vào quota gold.
- [ ] Release có manifest/dataset card, giới hạn chất lượng và người chốt.

## Lệnh kiểm tra và thao tác

```powershell
uv sync --locked
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
.\scripts\Run-Labeling10k.ps1
```

Hướng dẫn [vận hành](../docs/labeling-job-coordinator.md),
[review/import](../docs/review-v5-operator-guide.md),
[cơ sở nghiên cứu](THAM_KHAO_NGHIEN_CUU_GAN_NHAN.md).

Dữ liệu/keys/ledger/ZIP/results/nhật ký ngày không vào Git. Kết quả fixture là kiểm
phần mềm, không accuracy hoặc human approval. Thực thi xong không tự thành gold.
