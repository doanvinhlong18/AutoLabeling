# Tài liệu EntityMatchingLab

- [Bản đồ repository](repository-layout.md): luồng V5, common code và namespace/config legacy sau K46.
- [Kho thí nghiệm lịch sử](archive/experiments/README.md): 17 báo cáo/protocol cũ,
  giữ số đo và provenance; các link đã chuyển theo vị trí mới.

**Vận hành hiện tại (01/11/2026):** dùng [hướng dẫn checkpoint 10k](labeling-provider-resilience.md)
và [duyệt V5](review-v5-operator-guide.md). Các launcher 40/50/100 cùng index cũ
được gỡ ở K45. Tài liệu thử nghiệm vẫn giữ số liệu/lệnh tại thời điểm đo để truy
nguồn, không dùng các lệnh lịch sử đó làm hướng dẫn chạy hiện tại.

- [Checklist hệ thống gán nhãn10k hiện tại](../nhatky/CHECKLIST_HE_THONG_GAN_NHAN_10K.md):
  workboard duy nhất thay các checklist cũ; mục tiêu vận hành, benchmark và review/QA.
- [Cơ sở nghiên cứu gán nhãn](research-annotation-policy.md): nguồn, giới hạn và đề xuất K33.
- [Hồ sơ tham khảo chi tiết](../nhatky/THAM_KHAO_NGHIEN_CUU_GAN_NHAN.md):
  phần/mục/bảng/trang đã tham khảo, lý do vận dụng và task liên quan.
- [Contract quyết định và verification v5](decision-first-contract.md): audit luồng cũ,
  policy ngắn, optional advisory, source hard checks và migration SYS-01.
- [Coordinator gán nhãn10k](labeling-job-coordinator.md): job manifest, ngân sách
  toàn job, batch/worker, checkpoint/stop/resume và lệnh preflight offline SYS-05.
- [Duyệt/import V5 và job10k](review-v5-operator-guide.md): index/chunks, hai reviewer,
  nháp/backup/timing, provenance import và gói ZIP offline riêng từng người.

Tài liệu được chuyển từ MaterialGoodsMatchingEngine ngày 17/10/2026. Không chuyển raw datasets, checkpoints, dependencies hoặc lịch sử Git.

- [Tổng kết đề tài và tiến độ ngày 28/10](tong-ket-de-tai-28-10-2026.md): quá trình mở rộng từ ứng dụng VTHH sang Entity Matching ít nhãn, kiến trúc toàn đồ án, bằng chứng tiến độ, điều kiện còn thiếu và hướng dẫn theo đủ 20 slide. Bản Word 27 trang nằm trong artifacts local.
- [Kịch bản trình bày tối 28/10](kich-ban-trinh-bay-28-10-2026.md): bản ngắn khoảng 6–8 phút, thứ tự mở slide, lời thoại có giải thích cách đếm số liệu, câu hỏi cần chốt và phương án rút gọn một phút. Bản Word 4 trang gồm 3 trang lời thoại và 1 trang phương pháp/dẫn chứng, nằm cùng thư mục artifacts của báo cáo đầy đủ.
- [Kịch bản riêng cho từng slide](kich-ban-tung-slide-28-10-2026.md): đủ 20 slide, mỗi slide có lời thoại trực tiếp, câu chuyển trang, lưu ý nội dung lịch sử và nguồn/cách đếm số liệu. Bản Word 11 trang nằm cùng thư mục artifacts của báo cáo đầy đủ.
- [Kiến trúc end-to-end](entity-matching-end-to-end-architecture-plan.md): raw → labeling/QA → semi-supervised training → Python serving.
- [Luồng LLM → Agent → human ngày 27/10](llm-agent-human-review-workflow.md): LLM gán nhãn ban đầu, Agent review/hỗ trợ ca khó, Sơn và Long duyệt cuối; roles/lineage/gaps/điều kiện run thật. Quyết định hiện hành đã có prototype, chưa live model run.
- [Nghiệm thu cơ chế LLM/Agent](llm-agent-acceptance.md): prototype development đã chạy demo scripted, source preparation, provider adapters, assisted review và evaluation CLI; chưa có live model/business quality hoặc gold.
- [DeepSeek API hay local](model-provider-decision.md): hardware hiện có, chi phí hai stage theo giả định, cấu hình nháp và điều kiện pilot.
- [Plan Agent hỗ trợ gán nhãn](agent-assisted-labeling-plan.md): thiết kế cascade lịch sử; ưu tiên mới dẫn tại đầu tài liệu, chưa có runtime/provider calls.
- [Flow candidate → gold](candidate-to-gold-flow.md): dẫn quyết định LLM/Agent/human hiện hành; giữ cascade/routing23/10 để truy lịch sử, không đổi schema candidate cũ.
- [Annotation contracts v1](annotation-contracts.md): typed packet/submission/revision/release references; importer/history runtime cập nhật ở review store, chưa có gold thật.
- [Sampling/split theo nhóm](annotation-sampling.md): deterministic planner, cả hai phía records/lineage, conditional sampling probabilities và replay verifier; chưa chạy split thật khi protocol còn nháp.
- [Review store và calibration](annotation-review-store.md): transactional import/replay/corrections, history/checkpoint verification và initial development agreement; chưa adjudication/gold publisher.
- [Bắt đầu calibration — Sơn và Long](calibration-operator-guide.md):50 pairs thật, hai packet/ZIP riêng, source/evidence verification, development reservations và quy trình import; đang chờ human judgments.
- [Kiểm nhận lexical handoff](candidate-handoff-verification.md): CLI read-only đối chiếu snapshot/run, record/evidence lineage và counts; technical pilot chưa nhãn, không thay annotation pool.
- [Checkpoint triển khai gold v1 — 26/10](gold-v1-implementation-checkpoint.md): contracts/drafts/tests đã hoàn tất, technical pilot thật và hashes/limits; không là gold release hoặc báo cáo chất lượng nhãn.
- [Experiment contract gold v1 nháp](gold-v1-experiment-contract.md): task/matcher alignment, absolute versus fraction budgets, sampling/split, targets và decisions còn chờ duyệt.
- [Guideline annotation nháp](material-goods-annotation-guideline.md): định nghĩa judgment/evidence và 20 ví dụ giả cho calibration; không thay policy provisional hiện tại hoặc tạo business gold.
- [Catalog baseline v0](catalog-baseline.md): real-only cross-company CLI, full corpus/BM25, I/O, resume/publication, privacy và cải tiến. Audit vận hành ở `../CHECKPOINTS.md`.
- [Lexical v2 theo từng chặng review](lexical-v2-implementation-plan.md): kế hoạch lịch sử và cập nhật thực thi 26/10; runtime hai kênh/RRF hiện có, real technical pilot tách biệt v0, quality evaluation vẫn cần human reference.
- [Kết quả baseline v0](catalog-baseline-results.md): snapshot đã nghiệm thu, số liệu corpus/pilot, hiệu năng và QA; không phải precision/recall.
- [Giải thích từng file data](catalog-baseline-artifacts.md): kết quả ở đâu, vai trò/dung lượng của 4 file nguồn và 26 artifact baseline, phân biệt published với failed .partial, đọc/giữ/dọn dữ liệu an toàn.
- [Kế hoạch Phase 01](phase-01-data-processing-implementation-plan.md): M1 data foundation, M2 candidate handoff, checklist D0–D7.
- [Đề cương nghiên cứu](weakly-supervised-entity-matching-research-proposal.md): giả thuyết, nguồn, LEMONADE audit và experiment protocol.
- Block diagram: `images/entity-matching-layer-blocks.png`; vector: `images/entity-matching-layer-blocks.svg`.

## Cách đọc các đường dẫn lịch sử

Các references `benchmark/...`, Java `src/main/...`, `infra/...` trong tài liệu trỏ về **D:\Work\MaterialGoodsMatchingEngine**, không phải file được copy sang repo mới. Counts/hash raw là evidence tại ngày khảo sát, không chứng minh pipeline mới đã ingest dữ liệu thật.

Layout `python/` trong plan ban đầu ánh xạ thành root repo này: `pyproject.toml`, `src/entity_matching`, `configs`, `tests`. Chưa scaffold training/serving/labeling UI để tránh đi trước data contracts.

Status/checklists trong tài liệu là kế hoạch lịch sử; README root và kết quả tests của repo mới là bằng chứng implementation hiện tại. Schema/split/QA gates chưa triển khai không được tự tick thành done.

Để regenerate block diagram, script dùng Pillow (không phải runtime dependency): `uv run --with pillow python docs/generate_entity_matching_blocks.py`.
