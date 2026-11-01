# Checkpoint triển khai gold v1 — 26/10/2026

Mốc này ghi phần đã kiểm chứng trên nhánh `data-handoff`. Đây chưa là dataset gold hoặc báo cáo chất lượng nhãn. Nhật ký vận hành chi tiết ở thư mục local `nhatky/` được Git-ignore; business data/output không nằm trong Git.

## Quyết định và phạm vi

- Sơn giao bắt đầu hoàn thành checklist, commit sau mỗi task lớn hoàn tất; không push hoặc tạo thêm nhánh.
- Task D4 được chọn theo ủy quyền: **catalog↔catalog, unordered cross-company identity, sellable SKU**, phù hợp clone MaterialGoods hiện có. Không có invoice input cho invoice→catalog.
- Sơn xác nhận Long chưa có published baseline/lexical output. Technical pilot mới kiểm khả năng bàn giao code hiện có; không ghi là output Long đã chạy hoặc final annotation pool.
- Sơn và Long là hai reviewers được Sơn chỉ định. Initial judgments phải độc lập. Adjudication/audit/capacity, detailed guideline, sampling/split/size/quality protocol chưa được phê duyệt bởi mốc này.
- Gold v1 đi đường human-only. LLM/Agent là hướng mở rộng; không provider calls hoặc auto-gold.

## Các task đã kiểm chứng

| Task | Kết quả | Evidence trong Git |
|---|---|---|
| A01 baseline checks | Sửa lint/format, không đổi thuật toán lexical | Commit `c0d0c6c` |
| A02 symlink boundary | Exact security test PASS trên Linux, không skip/monkeypatch | Module/test hashes và command bên dưới |
| A03 experiment draft | Task, recipe alternatives, sizing/resource assumptions và matcher interface nháp | [Experiment contract](gold-v1-experiment-contract.md) |
| A04 typed contracts | Reference-only packet/submission/revision/release + pure validation, 85 fabricated tests PASS | [Contracts](annotation-contracts.md), commit `1b5dc60` |
| A05 guideline draft | 20 fabricated examples: 6 match, 8 non_match, 6 unknown | [Guideline](material-goods-annotation-guideline.md), commit `68b4626` |
| A06 dependency requests | Draft requests local đã soạn; chưa gửi ai, owner/need-by còn cần xác nhận | Local checklist/dependency register, không chứa business values |
| B0 handoff verifier | 56 fabricated tests PASS, source/bundle/hit/summary reconciliation, required digests/rank integrity và sanitized CLI | [Verifier](candidate-handoff-verification.md), initial commit `3d0e378` |

Draft hoàn tất không có nghĩa policy/protocol đã approved. Contracts không tự triển khai packet store/importer, ACL, adjudication, split hoặc gold publisher/loader.

## Software verification

```powershell
uv sync --locked
uv run --locked pytest tests/test_annotation_contracts.py tests/test_annotation_handoff.py -q
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
git diff --check
```

- Contracts: 85 fabricated tests; focused handoff sau hardening: **56 passed in 10.59s**. Mốc focused chung trước hardening: 135 passed in 10.04s.
- Full suite mới nhất: **547 passed, 1 skipped in 60.04s**, exit 0, Windows/Python 3.11.9. Skip duy nhất là `test_symlink_escape_is_denied`, vì host Windows không có symlink permission.
- Ruff lint/format PASS, lần format check mới nhất 70 files; dependency lock không đổi, không thêm provider/model dependencies. UI không đổi nên không rerun Node/browser checks ở mốc này.

### Security evidence Linux riêng

Chạy đúng test trên Linux/Python 3.11.17 trong local image `python:3.11-slim-bookworm`, ID `sha256:0a310eeecf4e1f5a0743f9a6520c90c88d089c903ca5fd283f501e3a805f5f89`. Read-only code snapshot/rootfs, tmpfs venv, locked/hash-checked dependencies, không mount business data. Không bật Developer Mode/admin hoặc sửa guard.

```text
python -m pytest tests/test_data_browser.py::test_symlink_escape_is_denied -vv -rs --junitxml=/tmp/a02-result.xml
1 passed, 0 skipped, 0.14s
```

SHA-256 của files trên host khớp snapshot được test:

| Artifact | SHA-256 |
|---|---|
| `tests/test_data_browser.py` | `f616872dbe2e10e6255f4b1bfbede4f4ca9e7fd6e30d9d61a4969e4b5b537b4b` |
| `src/entity_matching/data_browser.py` | `e82552120ed528d877d0381542c4c8b0f8cc9047d69ae061732e9dafdd68ecac` |

Linux PASS bổ sung evidence cho đúng test bị skip trên Windows; không tuyên bố mọi platform hoặc mọi security property đã được kiểm chứng. Lần container đầu lỗi import native extension do tmpfs noexec; lần retry dùng tmpfs exec PASS, không đổi production/test logic.

## Technical pilot trên data thật

**PASS B0 kỹ thuật** — baseline/lexical đã publish complete, handoff và independent publication verification PASS. Source code giữ nguyên trong từng run để fingerprint tái lập không bị drift. Handoff hardening được thực hiện sau khi baseline đã publish và trước khi chạy lexical, không sửa output đã khóa. Quyền sử dụng annotation/export/retention, detailed policy/protocol và gold QA vẫn thuộc các gate tiếp theo.

| Baseline pilot đã quan sát | Kết quả |
|---|---|
| Output | `data/baseline/catalog_handoff_pilot_v1`, status complete |
| Validated records / companies | 2.224.014 / 7.186 |
| Query selection | 100, 20 mỗi stratum, seed 42 |
| Directed hits / unique pairs | 979 / 979 |
| No-hit / same-company / duplicate keys | 0 / 0 / 0 |
| Raw mutations / broken evidence refs | 0 / 0 |
| Labels / purpose | unlabeled / exploratory_not_gold |
| Preparation / current-session seconds | 842.422 / 978.922 |
| Peak memory bytes | 394.407.936 |
| Artifact bytes metric | 8.552.515.051, trước final run-summary/manifest |

QA của baseline là structural/source integrity PASS; không có matching precision/recall hoặc gold judgments ở mốc này.

| Lexical v2 pilot đã quan sát | Kết quả |
|---|---|
| Output | `data/experiments/catalog_lexical_v2/handoff-pilot-v1`, status complete |
| Queries / directed hits / unique pairs | 100 / 4.801 / 4.801 |
| Distinct records được handoff join với nguồn | 4.751 |
| No-hit / same-company pairs | 0 / 0 |
| Label status / purpose | unlabeled / exploratory_not_gold |
| Evaluation | NOT_RUN, gold_missing |
| Handoff integrity/content reconciliation | PASS, 18.313 giây |
| Independent publication verification | Raw 4 files / baseline 24 artifacts / lexical 10 artifacts, tất cả digest PASS |

Manifest SHA-256 để pin đúng artifact:

| Input/output | SHA-256 |
|---|---|
| Immutable source clone | `ba9cad9bb7f52d9452d8817194f78caf88cd79ecb61dbcc506ea019f0f3eb108` |
| Baseline snapshot | `64c389a5ea9cad4aed675bc4ca78e8aafae484dba67dd2a51c66053ba16cff86` |
| Lexical run | `c7be09cc681b34a030cb3a341c0df6dea3a67286c853ff3d40fecb88b57e46be` |

### Inventory phục vụ chốt protocol

Read-only inventory chỉ trên pilot này, không gán sample/split/labels:

- 90 connected components theo candidate edges; thêm exact nonempty lexical-key grouping giữa records trong pilot vẫn 90. Component lớn nhất: 193 records/200 pairs; median 51 records/50 pairs. Đây là nhóm bảo thủ phục vụ lập kế hoạch, **không là gold identity clusters**; chưa chứng minh entity-disjoint và chưa khảo sát duplicate identity ngoài pilot.
- Unit evidence: 3.717 pairs có hai trusted sides, 643 có một, 441 không có bên nào; 1.084 pairs có quality flag. Không dùng raw cross-scope unit để suy identity.
- 627 pairs có identical nonempty lexical keys; **không coi là 627 positives**. Best rank slices: rank1=100, rank2–10=879, rank11–20=961, rank21–50=2.861. Chưa có class/resolved yield hoặc reviewer timings.
- 4.801 pairs lớn hơn baseline v0 pilot 979 không chứng minh recall/precision tốt hơn; cần independent reference và protocol đúng population.

Reports local: `nhatky/b0-handoff-inspection.json`, `b0-pilot-publication-verification.json`, `b0-pilot-readiness-inventory.json`; đều aggregates/hashes, không business values. Handoff hardening commit `30caf99`. Full annotation pool B2 và các bước B3–B6 chưa được đánh dấu hoàn tất từ technical pilot này.

## Điểm còn mở trước gold

- Duyệt detailed guideline/policy và compatibility với provisional retrieval policy; không tự đổi `provisional=true` để vượt gate.
- Chốt experiment recipe/targets, sampling/split/group/access protocol và QA/coverage/uncertainty criteria. Targets 300/800 trong draft chỉ là planning.
- Tạo annotation pool đủ scope sau B1; 100-query technical pilot không thay pool đó.
- Triển khai và kiểm sampling/packets/importer/revisions/adjudication/QA/export/loader từng bước; human review thật của Sơn và Long không được thay bằng fixtures hoặc model output.
- Phát hành gold chỉ sau human QA và quyền/phạm vi sử dụng tương ứng; unknown không thành negative, held-out không dùng chọn rule/prompt/model.

## Cập nhật tiếp — sampling, review runtime và calibration sẵn sàng

Sơn chọn v1-small300 resolved labels (200train/50dev/50held-out), sau đó **duyệt guideline và calibration50 development** qua câu trả lời trực tiếp. Approval chỉ scope này, ghi tại `configs/annotation/calibration_development_v1.json`; pool500queries/class floors/final audit/QA vẫn chờ chốt. Global retrieval policy không đổi.

- [Sampling planner](annotation-sampling.md):30 fabricated tests, giữ group cả hai phía, conditional inclusion probabilities và replay verifier; config full-study sampling còn nháp.
- [Review store/calibration](annotation-review-store.md):46 fabricated tests cho transaction/import/replay/correction/history/tamper/checkpoint/process interruption và initial development metrics.
- [Packet/form](calibration-operator-guide.md):22 fabricated tests, gồm source-backed reference/evidence, manifest/approval scope, reviewer separation, development reservations, HTML injection escaping và Node form/download logic. Browser visual/interaction QA chạy trên fabricated HTTP fixture; direct-file URL bị in-app browser policy chặn, không bypass hoặc claim đã kiểm.
- Full suite mới nhất **645 passed,1 Windows skip in75.25s**, exit0; lint/format PASS trước actual preparation. Exact skipped security test có Linux evidence từ A02; không suy mọi đường I/O mới đều có cross-platform symlink test.

### Real calibration acceptance

| Mục | Observed |
|---|---|
| Release | `data/annotation/calibration-v1`, complete/development |
| Sample |50 pairs,12 disjoint rank/unit strata,4–5 mỗi stratum |
| Source-backed displayed records |80 distinct records, fields/status/hash/quality đúng catalog |
| Development reservations |1.715 records/29 connected components; chưa true-identity-disjoint proof |
| Packet/ZIP |2 riêng, Sơn reviewer-01/Long reviewer-02, cùng tasks/thứ tự riêng; ZIP chưa gửi ra ngoài |
| Store |2 packets/50tasks/0 submissions/0 revisions; mutable, tách release |
| Independent artifact checks |Raw4files/baseline24/lexical10/calibration10 artifacts digest PASS; raw mutations0 |
| Release manifest SHA-256 |`e0811c63d1de34a1366ade6212ef25cfce7d46619647162ed7bec1057c14e3ff` |
| Human/calibration quality |WAITING_INPUT; empty kappa NOT_ESTIMABLE/no_paired_judgments; timing NOT_RECORDED, quality NOT_EVALUATED |

Đây là mốc **sẵn sàng cho human calibration**, không là gold hoặc full B2 pool/split acceptance. Cần Sơn và Long ghi50 initial judgments mỗi người; sau đó import, report disagreements/unknown/yield/time và chốt protocol còn mở. Chi tiết thao tác tại [operator guide](calibration-operator-guide.md). Không lấy UI test giả hoặc packet generation làm human approvals/judgments.
