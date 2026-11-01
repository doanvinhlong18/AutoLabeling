# Protocol v1-small để review trước calibration

Version `gold_v1_small_protocol.draft.v1`, 26/10/2026. **DRAFT**. Tài liệu này tổng hợp lựa chọn đã có và đề xuất còn cần chốt; không là policy approval, QA signoff hoặc quyền gọi provider. Không tự ghi `provisional=false` trong config hiện tại.

**Cập nhật approval giới hạn:** Sơn đã xác nhận dùng guideline và calibration50 development; các mục khác giữ chờ chốt. Approval này được ghi riêng ở `configs/annotation/calibration_development_v1.json`; không sửa global retrieval policy. Bộ calibration đã được tạo/kiểm theo [operator guide](calibration-operator-guide.md), chưa có judgments hoặc gold.

## Những quyết định đã có từ Sơn

- Task: catalog↔catalog unordered cross-company identity, sellable SKU.
- Ưu tiên v1-small: **300 resolved labels — 200 train / 50 dev / 50 held-out**, làm mốc kiểm chứng quy trình sớm. Không đủ train M=500 hoặc tự bảo đảm fraction experiments.
- Hai initial reviewers: Sơn và Long; giữ độc lập và blind với nhau/proposals.

## Đề xuất cần review

| Nội dung | Đề xuất cụ thể | Trạng thái |
|---|---|---|
| Identity policy | Theo [guideline và 20 cases giả](material-goods-annotation-guideline.md): identity theo model/brand/variant/pack được evidence hỗ trợ; unit thiếu/untrusted không tự suy match/non_match | Approved cho calibration; full gold scope còn chốt |
| Unknown | Thiếu/mâu thuẫn evidence giữ unknown; không ép binary để đủ quota hoặc agreement | Approved cho calibration |
| Calibration |50 development pairs, hai initial judgments; bao phủ rank/evidence/missing cases, không đụng held-out | Approved; actual packet release đã verify PASS, chờ human judgments |
| Calibration gate | Toàn bộ expected initial judgments được nhận hoặc missing được xử lý; zero structural/hash/scope errors; review các disagreements/unknown patterns và ký quyết định tiếp tục/sửa guideline | Manual signoff; kappa/agree không auto-approve |
| Annotation pool B2 | Đề xuất run riêng 500 queries: tối đa 100 mỗi company-size stratum, 20 mỗi company, seed42, lexical top50; directed-hit upper bound 25.000; reuse locked corpus/index khi verifier hỗ trợ | Scope/runner/config mới cần chốt, chưa implement/chạy; không sửa pilot frozen100 |
| Population claim | Reference từ bounded candidate pool của run B2; không đại diện toàn raw corpus hoặc corpus recall | Cần ghi dataset card |
| Sampling/split | Planner groups candidate edges cả hai phía + source-backed exact lexical/parent/identity links; group weights4:1:1, disjoint strata proportional/hash-order; fail khi quota bất khả thi | [Tooling/config nháp đã kiểm](annotation-sampling.md); chưa chạy data thật |
| Batch size | Tính theo resolved/class yield đo ở calibration; 300 candidates không tự cho 300 resolved labels | Không tự đặt yield hoặc positives từ similarity |
| Class floors | Nháp match≥40/10/10 và non_match≥40/10/10 cho train/dev/held-out; nếu không đạt thì HOLD/review scope theo protocol, không chuyển records qua split | Cần nhóm chốt; chưa đo class yield |
| Disagreements | Đề xuất Sơn và Long thảo luận evidence sau khi khóa hai initials; lưu decision riêng, không sửa initials; còn mơ hồ giữ unresolved | Chờ xác nhận adjudication protocol; runtime adjudication chưa có |
| Final audit | Đề xuất 60 resolved pairs:40 train/10 dev/10 held-out, chọn theo audit design cố định, auditor không phải người tạo hai initials; report errors/coverage và signoff | Auditor/authority chưa được chỉ định; chưa tự có independent QA |
| Release gate | Zero broken refs/raw mutations/duplicates/split leakage; đủ counts/classes đã duyệt, unknown riêng, audit issues được xử lý/trace đầy đủ; missing human approval hoặc critical issue → HOLD | Cần QA/release authority chốt trước publish gold |

Numbers ở các hàng đề xuất không là kết quả đo, power calculation hay yêu cầu đã được phê duyệt. Source/index reuse và tăng query budget phải có contract/run mới; không đổi giới hạn lexical pilot hiện tại để nhận dữ liệu lớn hơn trong cùng version.

## Held-out và thay đổi phiên bản

- Freeze frame/groups/purpose trước tuning; mọi sample của cùng group giữ purpose, không cắt để đạt đúng số lượng. Grouping heuristic chưa chứng minh true-identity-disjoint; phát hiện overlap sau review phải HOLD/new version.
- Calibration chỉ development. Guideline/rules/prompt/threshold/checkpoint/class-prior không chọn từ held-out labels. Người làm tuning không nhận held-out label store; cần access controls phù hợp, không chỉ tên folder.
- Sampling probabilities là conditional trên frame/purpose/stratum, không là raw-corpus inclusion probability. Adaptive batch expansion phải giữ assignments/history và tính lại design; tooling hiện chưa tự hoàn thành resolved quotas bằng nhiều batches.
- Policy thay đổi sau calibration phải có approval/version mới và re-review cases liên quan; không âm thầm nhận lại nhãn theo policy cũ. Held-out audit không là kênh sửa rule rồi đo lại trên cùng test.

## Đầu ra trước và sau calibration

Trước calibration: B1 policy/protocol cho calibration được xác nhận, B2 pool được giao scope/kiểm, B3 source-backed evidence/packets và quyền storage/assignment đủ. Planner/review store hiện chỉ là tooling đã kiểm bằng fixtures, không thay các gate này.

Sau calibration: report confusion3×3/raw agreement/kappa, missing/unknown/disagreements, class/resolved yield, **thời gian review đo riêng** và quyết định chỉnh guideline/batch sizes. Module calibration hiện chưa ghi per-task human timing; không lấy import timestamp làm effort.

Gold release chỉ sau B4/B5/B6 đạt. Thiếu auditor hoặc approval thì giao đúng mức software/provisional reference, không tự gọi independent audited gold.
