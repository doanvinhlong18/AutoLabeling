# Experiment contract nháp cho gold v1

**Cập nhật 27/10/2026 sau làm rõ:** [LLM gán nhãn → Agent review/hỗ trợ ca khó → Sơn và Long duyệt cuối](llm-agent-human-review-workflow.md) thay ưu tiên human-only26/10. Lưu nhãn LLM gốc, Agent review và human revisions riêng; assisted labels không tự là independent reference đo accuracy LLM/Agent. Task/target giữ nguyên, protocol assisted/model/payload/budget/QA còn chốt; không tái diễn giải approval blind cũ hoặc tự gọi provider.

Version tài liệu: `gold_v1_experiment.draft.v1`, ngày 26/10/2026. **DRAFT, chưa approved**, chưa là config kích hoạt annotation. A03 hoàn tất ở mức bản nháp; task đã chọn theo ủy quyền của Sơn, còn matcher/budgets/QA targets và detailed policy cần nhóm xác nhận trước annotation thật.

**Cập nhật scope:** Sơn đã chọn v1-small300 resolved labels và duyệt guideline/calibration50 development. [Bộ calibration](calibration-operator-guide.md) đã chuẩn bị và kiểm riêng, chưa có judgments. Approval này không đóng full experiment/pool/split/class-floor/QA protocol trong tài liệu nháp này.

## 1. Task và nguồn

| Mục | Nháp dựa repo hiện tại | Cần chốt |
|---|---|---|
| Input | Catalog clone của MaterialGoods và lookup tables, đã source-preflight toàn bộ | Raw boundary downstream, quyền annotation/export/retention |
| Candidate task | Cross-company catalog identity, unordered pairs, sellable SKU; đã chọn theo ủy quyền của Sơn ngày 26/10 | Matcher adapter và benchmark protocol còn cần chốt |
| Identity level | Sellable SKU theo guideline nháp | Approver, tiêu chí brand/model/variant/pack/unit |
| Invoice task | Không có invoice rows/headers trong bộ clone vừa nhận | Nếu cần invoice→catalog phải có nguồn/contract có hướng riêng |
| Labels | `match`, `non_match`, `unknown` | Guideline calibration và semantic evidence minimum |
| Baseline retrieval | Lexical v2 hai kênh + RRF, output contract v0 giữ nguyên | Sơn xác nhận Long chưa có output; chuẩn bị technical pilot riêng, annotation pool vẫn cần protocol |

Sơn đã giao chọn phương án phù hợp và xác nhận Long chưa có baseline/lexical run. Chọn catalog–catalog vì clone hiện có là MaterialGoods và lookup tables; invoice task cần thêm nguồn khác. Đây là quyết định task theo ủy quyền, không là approval chi tiết về policy/QA. Technical pilot 100 queries đã complete: 4.801 lexical pairs chưa nhãn, handoff PASS theo [checkpoint](gold-v1-implementation-checkpoint.md), giữ provisional retrieval-only. Không gọi pilot là full annotation pool.

## 2. Target đã chọn và recipe còn cần chốt

Sơn chọn **v1-small: 300 resolved judgments (200 train / 50 dev / 50 held-out)** ngày 26/10/2026, ưu tiên kiểm chứng quy trình sớm. Theo số lượng, mốc này chưa bao phủ train M=500 trong proposal. Lựa chọn target không phê duyệt positive floors, detailed guideline, sampling/split/QA hoặc cam kết có đủ 300 resolved từ 300 candidates. [Sampling planner/config nháp](annotation-sampling.md) chuẩn bị tooling độc lập trong khi chờ protocol.

| Recipe | Bằng chứng | Input cần khóa |
|---|---|---|
| Absolute budget | Proposal trong repo §7.2: target-train M=50/100/200/500, validation V riêng | N_train, P/Q per budget, V và held-out H, groups, seeds/subset nesting |
| Fraction budget | Review nhắc F1/F5/F10 và ablation F5; người dùng nói bảng có thể ở Long hoặc chưa có | Denominator, 1/5/10% có đúng không, rounding, minimum class counts, metric và ablation matrix |

Không gọi F1-budget là F1-score. Không dùng bảng fractions chưa nhận để claim target đã đủ. Không train hoặc chọn recipe bằng held-out trong task dữ liệu này.

### Lower bounds nếu dùng fractions

Giả sử f=0.01, rounding xuống và yêu cầu minimum m labels tại fraction nhỏ nhất:

```text
N_train >= ceil(m_total / f)
P_train >= ceil(m_positive / f)
Q_train >= ceil(m_negative / f)
```

Đây là điều kiện số học cần, chưa đủ để cùng allocation/group constraints đạt hoặc có statistical power. Ví dụ minh họa m_total=100, m_positive=m_negative=20 cần N_train≥10.000, P_train≥2.000, Q_train≥2.000. Chưa áp con số này thành target nghiệp vụ.

### Target planning để thảo luận, chưa approved

| Mốc | Counts nháp | Positive floor nháp | Giới hạn |
|---|---|---|---|
| Calibration | 40–60 development pairs, hai initial judgments | Bao phủ case/nhãn, chưa quota cứng | Sửa guideline/đo effort, không final test |
| v1-small | 200 train + 50 dev + 50 held-out | 40/10/10 match | Feasibility, không mặc định đủ mọi experiment |
| v1-main absolute | 500 train + 100 dev + 200 held-out | 100/20/40 match | Chỉ cover M≤500 về số lượng; quality/CI cần tính riêng |

Unknown/unresolved không tính vào resolved binary quota. Tránh cắt identity groups để đạt đúng tỷ lệ/counts. Các số trên kế thừa workboard đề xuất, không là mẫu đã annotate hoặc yêu cầu được nhóm duyệt.

## 3. Sampling, split và leakage

- Population phải ghi rõ là candidate pool hay corpus-wide retrieval evaluation. Pool v2 pilot ≤100 queries không tự là annotation pool đầy đủ.
- Khóa selection seed/strata/probabilities/weights. Có random stratum cùng suspected-positive/conflict/missing slices; score chỉ chọn mẫu, không là nhãn.
- Freeze conservative groups trên cả hai phía theo record/identity/parent lineage trước tune. Grouping heuristic còn residual leakage, không tự chứng minh entity-disjoint.
- Train/dev/held-out purpose và quyền tách biệt; calibration ở development, không dùng held-out cho rules/prompt/model/router/threshold hoặc class-prior selection.
- True identity overlap phát hiện sau review gây HOLD/invalidate release và xử lý version mới; giữ lịch sử, không sửa test assignments âm thầm.
- Corpus recall cần independent positives ngoài top-k ranker đang đánh giá; thiếu thì chỉ known-positive recall. No-hit không là no-match.

## 4. Human annotation và quality

- Guideline theo [bản nháp](material-goods-annotation-guideline.md); chốt actual approver, reviewer 1/2 độc lập, adjudicator/auditor và capacity.
- Reference initial judgments blind với nhau và model/proposals, adjudication theo evidence; unknown là kết quả hợp lệ, không ép binary.
- Calibration report: raw agreement, 3×3 confusion, Cohen's kappa cho hai reviewers, missing/unknown và class/slice disagreements. Kappa undefined phải NOT_ESTIMABLE, agreement cao không chứng minh đúng.
- Quality target, coverage và CI/group uncertainty: **TBD, nhóm duyệt trước batch lớn**. Không dùng model confidence thay precision hoặc schema-valid thay quality audit.
- Release human-only có thể nghiệm thu không cần LLM/Agent. LLM-assisted training labels phải giữ provenance riêng với independent reference.

## 5. Effort và resource plan

```text
Examined pairs ≈ ceil(target resolved / resolved yield)
Human hours ≈ examined*(t1+t2)/3600
              + disagreements*t_adjudication/3600
              + calibration + audit + thao tác packet/import
Directed retrieval upper bound ≈ Q_selected_queries * K
```

Kiểm thêm positive/negative yield từng split/stratum; estimate tổng không bảo đảm đủ class. Minh họa 800 examined × 2 reviewers × 45 giây = 20 giờ người, chưa unknown/adjudication/audit. Chốt counts/runtime/disk theo pilot, không dùng con số minh họa làm observed result.

Runner/host/quyền/disk, deadline, reviewer hours/tuần: **TBD**. Nháp kỹ thuật có thể làm độc lập; không tự cam kết timeline thay người ngoài.

## 6. Canonical interface dự kiến cho matcher

| Nhóm | Fields/concepts tối thiểu |
|---|---|
| Identity | Pair ID, left/right record references, source/snapshot và record hashes |
| Inputs | Allowlisted text/attributes và source-backed evidence; preserve missing/untrusted |
| Labels | Explicit match/non_match; unknown pool riêng, không negative mặc định |
| Evaluation | Purpose/split/groups, sampling protocol/weights và policy version |
| Reproduce | Dataset version/run/manifest hash, review/QA lineage |

Exact schema và benchmark adapters chờ matcher owner xác nhận; không đổi directed task thành unordered cho vừa head. D1–D3 và benchmark versions/official splits cũng cần bảng experiment trước khi implement adapters.

## 7. Acceptance và fallback

- v1-small: gold thật đúng protocol trên quy mô nhỏ được duyệt, công bố giới hạn/không đủ fraction experiments nếu thiếu.
- v1-main: source/task/budgets/class/quality/split/CI targets đã duyệt và đạt, independent loader đọc được exact version.
- Thiếu source rights hoặc reviewer: chỉ prototype/provisional/benchmark study đúng tên, không tự gọi VTHH gold.
- Bản nháp này không cấp egress/provider permission, không là policy approval hoặc quyền tự tạo nhãn. Các mục TBD phải có decision reference/người chịu trách nhiệm khi đóng B1.
