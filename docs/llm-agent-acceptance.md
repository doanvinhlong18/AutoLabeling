# Cơ chế LLM → Agent → human: nghiệm thu và đánh giá

Triển khai27/10/2026. Luồng: lexical/sample đã khóa → **LLM annotator → validator → Agent reviewer/tools → validator → Sơn và Long duyệt cuối**. Machine outputs, human decisions và gold tách riêng. Raw/candidate/blind calibration26/10 không bị sửa. Đổi workflow không tạo quyền provider hoặc nhãn gold thật.

## 1. Đã có gì trong phần mềm?

| Thành phần | Hành vi |
|---|---|
| Contracts | Development-only inputs với scope/source/record/evidence/hash và guideline bytes; LLM proposal, Agent action/result, assisted packet/submission có exposure hashes riêng |
| LLM stage | Structured match/non_match/unknown, reasons và evidence aliases; kiểm observed names cả hai phía, resolved không cite untrusted evidence |
| Agent stage | Nhận proposal LLM; tự chọn final decision hoặc allowlisted tool, giữ initial label; controller thực thi/recheck, không model tự khai đã gọi tool |
| Tools MVP | `get_evidence` chỉ một alias trong cặp; `compare_units` chỉ so observed unit text, không kết luận identity. Chưa có full model/brand/pack/specification extractor hoặc evidence ngoài bundle |
| Providers | Scripted replay chỉ fabricated; DeepSeek fixed HTTPS JSON/non-thinking; Ollama loopback JSON. Không dependency SDK mới, không cài model/key tự động |
| Budgets | Explicit cap steps/tool calls/retries/request bytes/output/total tokens, per-pair/run cost, socket timeout và deadline giữa calls; thiếu usage giữ null/reservation |
| Preparation | Read-only handoff/calibration verifier, guideline hash, approval assisted mới, source-backed inputs/permits; giữ development reservations |
| Run artifacts | Fresh staging/lock/checkpoints, no overwrite/automatic paid resume, digest manifest/code/prompt version; loader pin manifest rồi reconcile input/result/report/form |
| Human review | Hai packet/form offline riêng, thấy initial LLM và Agent review; human label explicit, unknown reason, local draft/JSON replay; exposure/reviewer/source/hash kiểm khi đối chiếu |
| Evaluation | Initial LLM/post-Agent metrics riêng, coverage/failures/unknown, Agent sửa đúng/sửa sai, cost và missing; không auto approve gold |

`ExecutionPermit`/preparation approval là assertion của coordinator tin cậy, không authentication hoặc chứng minh authority. Không expose CLI thành service công khai cho submitter tự nhận quyền. Khung blind `ReviewPacket.v1`/review store cũ không bị sửa để giả assisted history.

## 2. Nghiệm thu phần mềm bằng demo

```powershell
uv sync --locked
uv run --locked emlab assisted-demo --output artifacts/assisted-demo-new
```

Thư mục cha phải tồn tại, output mới. Demo dùng20cases fabricated trong repo, scripted provider đã biết kịch bản; **không gọi LLM/Agent thật**. In ra `manifest_sha256`; dùng đúng giá trị đó ở bước đọc lại:

```powershell
uv run --locked emlab evaluate-assisted --run-dir artifacts/assisted-demo-new --expected-manifest <SHA256_IN_RA>
```

Kết quả demo nghiệm thu:20input/20review-ready,45scripted model calls/5tools;4nhãn thay đổi, gồm2wrong-to-correct và2correct-to-wrong trên reference giả. Status **SOFTWARE_FIXTURE_ONLY**, gold **NOT_APPROVED**. Thời gian/tokens/cost demo là harness/scripted accounting, không latency/usage/bill model thật. Các điểm precision/recall/F1 chỉ kiểm phép tính, không dùng báo chất lượng model.

Artifacts: `inputs.json`, `config.json`, `results.json`, `report.json`, `reference.json` (nếu có), `reviewer-01.json/html`, `reviewer-02.json/html`, `manifest.json`. Packet chứa dữ liệu được phép/lineage, không chứa judgments người kia. Failed pairs giữ status/reason, không sinh assisted packet có nhãn giả.

## 3. Chuẩn bị chạy thật — chưa thực hiện

Xem [API/local và estimate](model-provider-decision.md). Chốt model/payload/retention/budget và protocol assisted trước run. Configs `configs/annotation/assisted_deepseek.draft.json` / `assisted_ollama.draft.json` là đề xuất, không approval.

Operator có thẩm quyền lập approval mới schema `assisted_preparation_approval.v1`: protocol_version, approval_scope=`llm_annotation_agent_review_human_final_development`, approved_by/reference thật, calibration_manifest_sha256, config_sha256 canonical của AssistedConfig và allowed_fields=[raw.name,trusted_unit_name]. Reference phải khác blind calibration approval; không tạo fake approval để chạy data thật.

```powershell
uv run --locked emlab prepare-assisted `
  --snapshot-dir <BASELINE_DA_KIEM> --run-dir <LEXICAL_DA_KIEM> `
  --calibration-dir data/annotation/calibration-v1 `
  --calibration-protocol configs/annotation/calibration_development_v1.json `
  --config configs/annotation/assisted_deepseek.draft.json `
  --assisted-approval <APPROVAL_ASSISTED_RIENG.json> `
  --guideline docs/material-goods-annotation-guideline.md `
  --output <THU_MUC_INPUT_ASSISTED_MOI>
```

Prepare không gọi model hoặc tạo labels. Source handoff/manifest và calibration evidence bytes được kiểm; input context dùng protocol mới, guideline và release cũ bất biến. Giữ reservations1715records/29groups ở release hiện tại; không đổi sample này thành held-out. Không tự chạy preparation thật khi provider/payload/protocol chưa chốt.

Sau khi operator đặt key local qua environment (không vào chat/Git/log), DeepSeek chạy bằng:

```powershell
uv run --locked emlab run-assisted --inputs <PREPARED>/inputs.json `
  --config <PREPARED>/config.json --permits <PREPARED>/permits.json `
  --output <RUN_ASSISTED_MOI>
```

Mọi input cần permit pin exact input/config/context/provider; toàn batch được preflight trước call đầu. CLI exit0 khi complete và không failed pairs; exit2 khi run có failed pairs; exit1 khi validation/publication thất bại. Chưa smoke live DeepSeek hoặc Ollama; mocked transport không thay compatibility/latency/quality thật.

## 4. Sơn và Long duyệt sau máy

Mỗi người nhận riêng HTML/JSON reviewer slot; source evidence và guideline nhúng trong HTML. Chọn explicit label, có thể khác cả LLM/Agent; unknown phải có reason. Draft lưu theo packet SHA trong browser, JSON giữ timestamp nếu nội dung không đổi. Không tự gửi/import. Đo thời gian review riêng; timestamp export không là công đọc từng cặp.

```powershell
uv run --locked emlab compare-assisted-reviews --run-dir <RUN_ASSISTED> `
  --expected-manifest <MANIFEST_SHA256_TIN_CAY> `
  --first <JSON_CUA_SON> --second <JSON_CUA_LONG>
```

Comparator kiểm đúng hai assignments/packet/exposure/source/evidence và labels, báo missing/unknown/disagreements cùng alignment trên consensus. **Đây là đối chiếu hai file tại thời điểm đọc, chưa importer append-only cho assisted corrections hoặc quyết định adjudication.** Giữ các bản export và hash trong storage riêng nếu cần sửa, không ghi đè file cũ. Existing blind review store không bị dùng để giả lưu assisted history.

## 5. Đánh giá có reference

```powershell
uv run --locked emlab evaluate-assisted --run-dir <RUN_ASSISTED> `
  --expected-manifest <MANIFEST_SHA256_TIN_CAY> --reference <REFERENCE.json>
```

Reference schema `assisted_evaluation_reference.v1`: purpose=development, context_sha256, provenance_reference, origin và judgments[{input_sha256,label}]. Origins:

- `fabricated_expected`: chỉ kiểm phần mềm, bị từ chối khi inputs business.
- `independent_blind_adjudication`: so với reference coordinator khai báo độc lập. Schema không chứng minh reviewers/audit thật độc lập; cần evidence provenance và protocol.
- `assisted_human_review`: chỉ báo assisted alignment, không ghi thành independent model accuracy.

Metrics unweighted trên đúng selected/reference pairs:3×3 confusion (rows truth/columns predictions); precision/recall/F1 của match trên reference resolved; prediction unknown/failure không thành negative, match bị abstain/fail vẫn là missed positive. Accuracy tính trên toàn resolved reference, coverage báo riêng. Unknown reference loại khỏi binary metrics và đếm riêng; missing prediction có counter. Denominator0→null, không giả0/1. Reference subset phải báo số chưa có reference.

Agent effect tách wrong→correct, correct→wrong và wrong→wrong trên comparable resolved reference. Không có reference thì quality NOT_EVALUATED. Chưa tính sampling weights/group confidence intervals hoặc population retrieval recall, không claim representative precision/recall toàn catalog.

## 6. Giới hạn nghiệm thu hiện tại

- Chưa có provider/model run thật, human assisted submissions thật, adjudication/semantic audit/gold release. Demo không thay các bước đó.
- Source-backed adapter hiện reuse calibration development đã verify; full annotation pool/train/held-out còn pending.
- Controller dùng JSON action protocol và tools scoped; không framework multi-agent hoặc external search. Không đo/claim lợi ích so với one-shot khi chưa có pilot/reference phù hợp.
- Cost là estimate theo đơn giá cấu hình, không bill provider: cache/giờ giá/alias có thể khác; usage thiếu giữ null và reserve bảo thủ. Byte-token bound là engineering reserve, không tokenizer guarantee hoặc chặn khoản đã bị provider tính trước response. Cần billing/provider account cap phù hợp cho run thật.
- HTTP socket timeout và controller deadline được kiểm giữa calls, không hard-kill process cho mọi kiểu slow stream. Không cài server public/auth/ACL/retention thay người vận hành.
- Không automatic resume/retry toàn run có phí. Run lỗi để lại `.partial` và checkpoints, không được consumer đọc như complete; coordinator kiểm lỗi/usage rồi lập run mới có quyết định, không xóa/ghi đè để chạy lại âm thầm.
- Browser visual/interaction QA dùng HTTP localhost với data giả; Node harness kiểm draft/download/replay. Không suy đã kiểm mọi browser/direct-file behavior.

Checklist local: `nhatky/CHECKLIST_LLM_AGENT.md`; nhật ký ghi focused/full checks và commit. Training/serving, full extractor và gold publisher là các bước khác.

## 7. Checkpoint nghiệm thu27/10/2026

- Focused assisted: **80 passed**. Full suite: **725 passed,1 skipped trong98.00giây**. Skip là baseline Windows symlink test thiếu quyền OS; không giả test mới về filesystem đã chạy security checks trên mọi nền tảng.
- `uv run --locked ruff check .`, `uv run --locked ruff format --check .` (103files) và diff check PASS. Lock/dependencies, guideline/scoped blind approval không đổi.
- Browser HTTP trên20fake pairs kiểm decision blank, unknown cần reason, progress/download enable, máy đề xuất nhưng human explicit. Node harness kiểm JSON schema/exposure/partial/draft/replay. Không có nhãn thật được import.
- Run chốt local: `artifacts/assisted-acceptance-2026-10-27/run-v2`, manifest SHA256 `5557c2cd8457a2f931339dc4e8a444cee8b243d5e963b89eb851dff7e008c96c`, independent loader/evaluation PASS. Artifacts ignored, không copy vào Git.
- Runv1 được giữ là attempt QA trước khi bổ sung code/prompt lock; dùng runv2 cho kiểm nhận hiện tại. Scripts vẫn chỉ fake provider, không có model/business accuracy để báo.
