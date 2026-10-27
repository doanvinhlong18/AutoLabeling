# Tài liệu EntityMatchingLab

Tài liệu được chuyển từ MaterialGoodsMatchingEngine ngày 17/10/2026. Không chuyển raw datasets, checkpoints, dependencies hoặc lịch sử Git.

- [Kiến trúc end-to-end](entity-matching-end-to-end-architecture-plan.md): raw → labeling/QA → semi-supervised training → Python serving.
- [Luồng Agent-first ngày 27/10](agent-first-human-review-workflow.md): Agent đề xuất nhãn trước, Sơn và Long review sau; vai trò, phần tái sử dụng/gap, assisted/reference distinction và điều kiện model run thật. Đây là quyết định hiện hành, chưa có Agent runtime.
- [Plan Agent hỗ trợ gán nhãn](agent-assisted-labeling-plan.md): thiết kế cascade lịch sử; ưu tiên mới dẫn tại đầu tài liệu, chưa có runtime/provider calls.
- [Flow candidate → gold](candidate-to-gold-flow.md): dẫn quyết định Agent-first mới; giữ cascade one-shot/routing/Agent ca khó của ngày 23/10 để truy lịch sử, giữ schema candidate cũ.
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
