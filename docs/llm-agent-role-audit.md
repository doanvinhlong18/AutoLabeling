# Báo cáo phân quyền và mức kiểm soát LLM–Agent

**K24:** các gap và quyền rộng dưới đây mô tả code tại K21. User đã yêu cầu sửa;
xem [reviewer tối giản v4](minimal-review-v4.md) cho hiện trạng mới, proof gates,
patch không tạo facts và shadow routing. Source-line pointers cuối báo cáo là
snapshot K21; code hiện tại đã refactor, không coi line cũ là vị trí mới.

Ngày kiểm: **30/10/2026, Asia/Saigon — K21**. Code được đọc tại commit `2d6f75a`,
runtime mới nhất `9ebdbd4`. Phạm vi: protocol `compact_profile.no_explanation.v1`,
hai config không giải thích v3. Các số đo model thật bên dưới thuộc hai R1 v2 có
giải thích; v3 mới kiểm offline. Báo cáo này **không sửa pipeline, không gọi API**.

## 1. Kết luận để đánh giá thiết kế

**Hiện tại Agent là model review lần hai có thấy đề xuất của LLM.** Nó khác LLM ở
đầu vào bổ sung và quyền giữ/sửa proposal, nhưng dùng cùng nguồn evidence, không
có tool calling, không tự tìm thông tin mới và chưa có checklist review được bắt
buộc trong output. Tên gọi chính xác cho cấu hình đang chạy là **labeler + LLM
reviewer có giới hạn**, chưa nên mô tả như Agent chủ động điều tra bằng tools.

Thiết kế này phù hợp làm baseline so sánh hai tầng và đã có kiểm soát nguồn, ngân
sách, phiên bản. **Chưa đủ sát để đưa thẳng lên sản xuất10k gold:** source validation
không đồng nghĩa kiểm đúng ý nghĩa thuộc tính; kiểm quyết định `non_match` còn
lỏng; prompt chưa nhận đầy đủ một số required fields conditional của controller.

Không cần bật nhiều tool để làm Agent khác LLM. Điều cần trước là **nhiệm vụ review
riêng, bằng chứng cho quyết định rõ, đầu ra kiểm chứng được**, rồi mới thêm tool
khi nó giải quyết một thiếu hụt evidence cụ thể.

## 2. Luồng thực tế và ai nắm quyền

```mermaid
flowchart TD
    A[Controller: evidence, extraction, profile] --> B[LLM: đề xuất nhãn và thuộc tính]
    B --> C[Controller: schema và source binding]
    C -->|Hợp lệ| D[Agent: xem evidence + proposal + flags]
    C -->|Source lỗi hoặc hết retry| X[Technical failure: chưa có nhãn cuối]
    D --> E[Keep hoặc revise + replacement]
    E --> F[Controller: kiểm lại và tính coverage/routing]
    F --> H[Người duyệt: human review hoặc policy review]
```

Schema/truncation được retry có giới hạn, dùng chung1 lần/cặp; không phải một vòng
Agent suy xét tiếp. Controller quyết định có gọi model không, khi nào retry/dừng,
đọc config, gắn hash/span, tính routing, lưu result và xuất trang review. Model
không điều khiển những quyền này.

**Agent không phải controller.** Các phần extraction/cache/validator/budget/log là
code Python của controller, không phải hành động model tự chọn hoặc tự thực hiện.

## 3. Tôi đang cho phép từng vai trò làm gì?

| Nội dung | LLM labeler | Agent reviewer hiện tại |
|---|---|---|
| Mục tiêu | Đề xuất `match / non_match / unknown` từ evidence | Kiểm proposal rồi `keep` hoặc `revise` |
| Tên hai hàng | Có, từ `raw.name` | Có, cùng nguồn với LLM |
| Unit | Chỉ text unit observed; missing/untrusted có status, không có text để suy thêm | Giống LLM; không tự nâng unit thành trusted |
| Facts xác định | Có registry `F0…`, trích bằng code trước model | Có registry đó, cộng facts LLM đã trích được kiểm span dưới ID `P0…` |
| Policy/profile | Policy ngắn, profile resolution, required fields và keys trong prompt | Cùng policy/profile, thêm issues từ assessment của proposal |
| Thấy proposal LLM | Không | Có nhãn/reason, claims thuộc tính và profile flags |
| Trích thuộc tính mới | Có, quote đúng nguồn hoặc fact_id | Có khi revise; phải trả replacement đủ, quote/fact_id vẫn kiểm nguồn |
| Đổi nhãn | Tự đưa proposal đầu tiên | Có thể đổi sang bất kỳ1 trong3 nhãn, không chỉ đổi về unknown |
| Sửa facts mà giữ nhãn | Có thể đưa facts trong proposal đầu | Có, `revise` vẫn có thể giữ nguyên label nhưng sửa facts |
| Giữ nguyên proposal | Không có action keep riêng | `keep` tái dùng proposal/facts cũ; không tự bổ sung facts |
| Giải thích tự do v3 | Không | Không |
| Confidence/phần trăm calibrated | Không được yêu cầu trong contract | Không được yêu cầu trong contract |
| Tool calling trong cấu hình này | Không | **Không: tools=0, steps=1** |
| Tìm catalog/web/context mới | Không | Không |
| Đọc/sửa file, SQL, shell | Không được cấp công cụ | Không được cấp công cụ |
| Chọn cặp tiếp theo, lặp vô hạn, đổi model | Không | Không |
| Chốt routing/gold | Không; chỉ đề xuất nhãn | Không; controller tính routing, người xử lý nghiệp vụ |

Model được phép diễn giải ngôn ngữ, nhận diện loại hàng/model/variant và đề xuất
chuẩn hóa trong phạm vi evidence; không được bịa thuộc tính thiếu hoặc lấy kiến
thức ngoài làm evidence mới. Đây là **yêu cầu trong prompt**, không phải bằng chứng
rằng model luôn tuân thủ. Code kiểm được quote có trong nguồn, không kiểm toàn bộ
kiến thức ngầm mà model dùng để hiểu quote đó.

Provider không đưa key vào messages; key dùng ở HTTP header do code xử lý. Model
không được cấp đường dẫn thư mục, credential, nguồn catalog tùy ý hoặc quyền gọi
dịch vụ khác. Prompt không có retrieval score hoặc cột nghiệp vụ ngoài evidence.
Tuy nhiên `raw.name` vẫn là nguyên văn: nếu tên chứa mã/giá bên trong thì chúng
vẫn có thể xuất hiện trong text tên; không được tuyên bố đã loại mọi thông tin đó.

## 4. Contract mới không giải thích, cụ thể đến mức nào?

Ví dụ shape của LLM, dùng dữ liệu giả:

```json
{
  "label": "unknown",
  "reason_code": "insufficient_evidence",
  "evidence_ids": ["L0", "R0"],
  "attributes": [["L0", "brand", "AX"]]
}
```

`L0/R0` là tên trái/phải; `L1/R1` là unit trái/phải. `attributes` hiện **không bắt
buộc có phần tử**. `key` phải thuộc danh sách field được hỗ trợ; quote phải duy
nhất trong nguồn đúng phía, hoặc tham chiếu fact_id tồn tại đúng phía.

Agent có hai lựa chọn:

```json
{"action":"keep"}
```

```json
{
  "action":"revise",
  "proposal":{
    "label":"unknown",
    "reason_code":"evidence_conflict",
    "evidence_ids":["L0","R0"],
    "attributes":[]
  }
}
```

Revise thay toàn bộ proposal, **không phải patch**: field/fact không trả lại sẽ
không tự kế thừa. Agent có thể dùng `P…` đã được cấp để giữ một claim của LLM.
Keep không trả lại extraction hoặc lời giải.

Các reason hiện chỉ là coarse codes:

- Match: `identity_supported`.
- Non_match: `identity_conflict`.
- Unknown: `insufficient_evidence` hoặc `evidence_conflict`.

**Chưa có** field bắt buộc nói rõ Agent đã kiểm mục nào, vì sao revise, discriminator
nào xung đột hoặc policy nào chưa rõ. `identity_conflict` hợp enum không chứng minh
đã có conflict đúng nghĩa. Bỏ lời giải giúp gọn và tránh lỗi dài chữ, nhưng những
chi tiết audit cần thiết phải được thiết kế dạng cấu trúc, không tự xuất hiện.

Phân biệt hai giá trị log: `agent_action=revise` là hành động sửa proposal;
`review_action=revise` trong result chỉ khi **label** cuối khác label đầu. Vì thế
22 revise actions không đồng nghĩa22 lần Agent sửa nhãn.

## 5. Controller kiểm chặt được gì, chưa kiểm chặt được gì?

| Lớp kiểm | Thực tế hiện tại | Giới hạn |
|---|---|---|
| Schema | Kiểu/field/enum, extra fields, label–reason, cite cả hai tên, không trùng key cùng phía | Không biết label đúng về nghiệp vụ |
| Evidence | Alias/status/side; quote duy nhất; backend tính Unicode span/hash | Quote thật vẫn có thể được hiểu sai vai trò |
| Fact reference | ID tồn tại, đúng phía; giữ nguồn span | Cho phép gán key khác lên fact; chưa có mapping tương thích field/role đầy đủ |
| Profile | Resolve subtype, required coverage, pack guard, conditional và một số disagreement flags | Resolver hẹp; coverage không chứng minh semantic equivalence |
| Match thiếu coverage | Giữ raw label nhưng chuyển `policy_review` | Không tự sửa thành unknown; không được hiểu là match đã đạt chất lượng |
| Non_match | Schema/source vẫn kiểm | Chưa bắt buộc có cặp discriminator claims/comparison đủ cho quyết định |
| Routing | Controller tính human/policy queue | Policy queue hiện chủ yếu chặn match thiếu coverage, chưa bao trùm service scope/policy ambiguity |
| Ngân sách | Role key/cap, calls/tokens/deadline, retry trước dispatch, checkpoint binding | Không có hard cap VND suy ra từ token; không bảo đảm chất lượng nhãn |
| Người duyệt | Giữ/sửa và submission/import explicit, provenance theo run | Đây là assisted review, không tự trở thành blind reference/gold |

Giới hạn hiện khóa: output LLM512/Agent768; tối đa3 calls/cặp với shared retry1;
Agent1 lượt quyết định, tools0; call timeout60s/pair timeout180s; run40 tối đa120
calls/600k tokens, workers4. Agent không được tự vượt các giới hạn này.

Lỗi source của LLM **kết thúc cặp trước khi gọi Agent**. Agent hiện không phải
công cụ sửa binding/schema cho LLM; schema/truncation là controller cho chính
stage đó retry. Nếu Agent source lỗi thì cũng không có final judgment hợp lệ.

Tất cả proposal hợp lệ đều đi Agent; chưa có selective router hay phân loại ca
dễ để bỏ lượt2. Nhãn cuối đang là judgment Agent qua validator, không phải voting
hoặc adjudication tự động; hai model đồng ý không biến thành gold.

## 6. Tool calling: cái gì có trong code, cái gì đang được bật?

| Khả năng | Trạng thái hiện tại |
|---|---|
| Extraction/cache trước model | Code Python đang chạy; không phải Agent gọi tool |
| Source/coverage/quantity checks compact | Code controller; Agent nhận facts/flags |
| `get_evidence` | Có trong nhánh legacy `evidence.v1`; không bật compact hiện tại |
| `extract_attributes` | Có trong legacy; compact đã đưa facts sẵn, không có lượt tool |
| `compare_quantity_unit` | Có tool dispatcher legacy; compact không cấp quyền gọi |
| `search_catalog`, precedent, web | Chưa có trong luồng compact đang đánh giá |
| Provider-native function/tool calling | Không dùng: request text-only, không gửi tool definitions; response block khác text bị từ chối |

Legacy tool loop cũng là controller đọc action JSON rồi chạy hàm allowlist, không
phải shell/SQL tự do. Có code legacy không có nghĩa Agent mới đang có quyền đó.
`agent_mode=independent` có nhánh ở legacy; compact bắt buộc `review`. Prompt nói
“independently” chỉ là yêu cầu tự đánh giá, **không phải thí nghiệm gán mù**.

## 7. Những chỗ chưa sát, có bằng chứng từ code và probe

Ba probe dưới đây dùng dữ liệu **fabricated**, chỉ chạy hàm local,0 API. Artifact:
`artifacts/role-audit-2026-10-30/fabricated-probes.json`.

### A. Source đúng chưa chắc role đúng — cần ưu tiên cao

Probe đặt quote một đại lượng khối lượng vào key `brand`: binding nguồn chấp nhận
vì quote có thật và đúng phía. Điều này chứng minh giới hạn của source validation,
không phải controller công nhận đại lượng đó là brand thật. Với fact_id, code cũng
có thể đổi key của fact sang key model yêu cầu.

**Hệ quả:** bảng thuộc tính có provenance vẫn có thể sai cách hiểu; Agent cùng
evidence và prompt chung có thể lặp lại sai sót. Cần kiểm mapping role/type, giữ
original extractor key khi retype và tách source-valid khỏi role-verified.

### B. Non_match thiếu discriminator cấu trúc vẫn qua binding — ưu tiên cao

Probe trả `non_match/identity_conflict`, cite hai tên, không attributes, trong khi
hai tên giả giống nhau và chưa có evidence phân biệt. Binding vẫn trả analysis
hợp lệ kèm warning profile; không có bước chứng minh conflict. Kết quả vẫn phải
người duyệt, không phải đã đạt gold.

**Hệ quả:** hiện một non_match “có nguồn” chưa cho biết phần nào của nguồn là
discriminator và vì sao cùng role có thể so khác. Cần field conflict evidence,
không chỉ reason enum, nhất là sau bỏ lời giải.

### C. Required conditional chưa được truyền đầy đủ vào prompt — ưu tiên cao

Probe tên ống có ren: controller assessment đòi thêm `thread_system`, `thread_size`,
`thread_gender`, nhưng chúng không có trong `profile_prompt.required` của ví dụ.
Prompt lấy `required_fields()` trước, còn điều kiện phát sinh nằm ở `assess_profile()`.
Agent chỉ nhận issues của initial assessment, không nhận đầy đủ map
`required_not_verified` đã tính sau conditional.

**Hệ quả:** model có thể bị yêu cầu hậu kiểm bổ sung field mà prompt không nêu rõ.
Cần dùng cùng một hàm tính requirements theo evidence để cấp prompt cho cả hai
stage và để validator kiểm; không duy trì hai danh sách lệch nhau.

### D. Agent có cùng evidence, đã thấy nhãn đầu, chưa có checklist riêng

Đầu vào thêm giúp review nhưng tạo nguy cơ bám proposal. Agent không có thông tin
để giải quyết biến thể thực sự thiếu trong nguồn. Keep hiện chỉ1 enum; không biết
nó đã kiểm những mục gì. Một checklist model tự tick vẫn không là proof, nhưng
cần issue codes và evidence liên quan để audit thay đổi nhãn.

### E. Profile/scope và routing còn thiếu

Chỉ2/40 cặp trong bộ đang thử được resolver nhận diện profile;38 fallback. Với
profile chưa nhận diện, required base trả rỗng nhưng assessment đánh dấu unsupported
và coverage không complete. Match vì thế vẫn bị giữ policy review, không được tự
cho qua. Tuy nhiên chưa có một bộ required riêng đủ cho mọi nhóm fallback.

Review Codex nhận ra12 cặp có yếu tố dịch vụ/vé/phiếu, report lại policy_queue0:
controller chưa có scope classification/gate tương ứng. Non_match/unknown có
policy gap cũng thường chỉ ở human_review. Cần tránh hiểu policy_queue0 là đã
không còn vấn đề policy.

### F. Agent chưa hỗ trợ khi labeler hỏng kỹ thuật

Cặp33 Haiku source-invalid không tới Agent. Đây là lựa chọn policy hiện tại,
không thể mô tả Agent đã kiểm toàn bộ40 hoặc đã cứu mọi ca LLM làm chưa được.
Nếu sau này thêm repair lane, phải tách technical repair khỏi semantic review,
giữ evidence gốc, budget riêng và đo; không bật retry source âm thầm.

### G. Guideline được pin không có nghĩa toàn bộ guideline được gửi cho model

Compact chỉ dùng `POLICY` rút gọn cùng profile prompt và evidence/facts; không gửi
toàn bộ `batch.guideline` như nhánh rich legacy. Full guideline được lưu/bind phiên
bản và hiển thị cho người review. Đây là lựa chọn giảm input, nhưng cần bảng ánh
xạ các quyết định nghiệp vụ quan trọng sang prompt/validator/required fields.
Hash đúng chỉ chứng minh đúng phiên bản artifact, không chứng minh mọi rule đã
được model nhận hoặc hiểu đúng. Cần kiểm coverage của policy rút gọn, nhất là
nhóm fallback, thay vì mặc định full guideline đang trực tiếp điều khiển model.

## 8. Số đo cho biết Agent có ích đến đâu?

| Trên40 cặp R1 có giải thích | Sonnet labeler → Opus review | Haiku labeler → Sonnet review |
|---|---:|---:|
| Cặp vào Agent | 40 | 39 |
| Agent calls, gồm retry | 45 | 57 |
| Agent actions keep / revise | 34 / 6 | 17 / 22 |
| Số đổi label | 1 | 2 |
| Đồng thuận Codex trước → sau Agent, mẫu số40 | 38 → 39 | 33 → 35 |
| Agent schema retry | 5 | 18 |

Theo tham chiếu AI này có cải thiện nhỏ, chưa đủ để gọi Agent nâng accuracy thật.
Revise cũng có thể sửa evidence chứ không đổi label, nên không kết luận Agent vô
dụng chỉ từ số đổi nhãn thấp. Cần người xác định sửa có đúng không, tốn thêm bao
nhiêu công duyệt và lỗi nào Agent vẫn bỏ lọt. Bản không giải thích chưa có số đo.

Tiền user báo~700/~400 VND là **toàn pipeline40**; chưa suy riêng tiền Agent hoặc
giá trị tiền của mỗi sửa đúng. Hai model pair đổi cả labeler lẫn Agent nên không
dùng phép so này để kết luận riêng Haiku hoặc riêng Sonnet tốt/kém do model.

## 9. Phân công tôi đề xuất để thảo luận — chưa triển khai

### LLM: đề xuất có cấu trúc và chỉ rõ chỗ thiếu

Giữ3 nhãn, coarse reason và claims có nguồn. Với non_match, yêu cầu ít nhất một
discriminator có hai phía hoặc một loại conflict được policy cho phép; với match,
đủ required/conditional hiện hành; với unknown, ghi cause code và phần identity
chưa đủ bằng field ngắn. Không trả phần văn giải thích, không giả confidence %.

Những missing fields controller đã biết nên controller tự ghi, không bắt model
chép toàn bộ hoặc tự xác nhận lại facts xác định để tốn token.

### Agent: reviewer theo tiêu chí, không chỉ hỏi lại “cặp này nhãn gì?”

Cấp cùng evidence, proposal, requirements sau conditional, missing map, source
flags và claims giữ rõ origin. Nhiệm vụ riêng: kiểm discriminator đúng role;
match đã đủ identity/pack chưa; unknown do thật thiếu hay labeler bỏ sót; quyết
định có mâu thuẫn facts/policy không. Keep/revise kèm **issue codes ngắn** và refs
khi có vấn đề, thay vì explanation tự do. Revise không được xóa evidence quan trọng
để làm coverage trông đẹp hơn.

Có thể thêm yêu cầu chuyển human/policy riêng dưới dạng đề xuất; controller vẫn
là nơi kiểm và quyết routing. Agent không được tự nâng missing thành observed,
override unit trust, đổi policy hoặc tự approve gold.

### Controller: kiểm xác định trước, bảo toàn proof và chủ trì routing

Ưu tiên sửa3 gap A/B/C, thêm scope gate và policy ambiguity routing; giữ checks
source và limits. Không nhầm backend warning với nhãn đã được kiểm semantic.
Không bắt model đóng vai compiler/checksum hoặc cho model tự chứng nhận các check
mà code đã làm được. Log audit theo field, action và phiên bản.

### Tools: chỉ thêm khi tạo giá trị vượt evidence hiện có

Chưa đề xuất mở web hoặc toàn bộ catalog ngay. Extraction/comparison xác định đã
có thể chạy bằng controller, không cần một model call chỉ để chọn lại cùng hàm.
Nếu thử bounded tool Agent: ưu tiên compare/normalize có role evidence, chỉ đọc,
có reason và caps; baseline không tool giữ riêng. Catalog lookup chỉ khi policy
cho phép; tìm thấy một biến thể không chứng minh record mơ hồ thuộc biến thể đó.
Precedent nếu có chỉ từ dev đã khóa, không lấy test/held-out. Đây là ablation sau.

## 10. Điều kiện để nói thiết kế đã đủ sát

1. Requirements trong prompt và validator thống nhất; probe conditional không lệch.
   Các rule guideline quan trọng có nơi thực thi hoặc hướng dẫn cụ thể, không chỉ hash.
2. Mọi non_match có discriminator kiểm lại được; match có required coverage và
   không còn conflict ảnh hưởng identity; unknown tách thiếu evidence/policy chưa rõ.
3. Source-valid và role-verified được phân biệt; kiểm retyping, nominal/actual,
   per-item/total và unit/pack bằng fabricated adversarial fixtures.
4. Agent có hợp đồng review/issue riêng, lưu các sửa evidence/label, không chỉ enum
   tự chứng nhận. Đo cả sửa đúng lẫn làm hỏng bằng human reference.
5. Scope/fallback/policy queues phản ánh các ca thực tế; nếu selective Agent được
   thử thì có mẫu audit cặp không đi Agent để đo bỏ lọt.
6. So labeler-only với reviewer không tool, rồi reviewer có tool nếu cần, trên dev
   có positives/hard cases và người gán mù; khóa confirmation/held-out riêng.

**Đánh giá cuối:** đủ làm baseline có kiểm soát, chưa đủ để claim một Agent hỗ trợ
LLM toàn diện hoặc pipeline đã nghiệm thu cho gold. Hướng sửa nên bắt đầu từ
contract evidence/requirements và nhiệm vụ review riêng; tăng model/tools chỉ sau
khi biết chúng giải quyết failure mode nào. Các thay đổi mục9–10 là đề xuất để
user đánh giá, chưa được áp dụng trong báo cáo này.

## Phụ lục: điểm kiểm code

| Nội dung | File và vị trí tại lần kiểm |
|---|---|
| Policy, schema text và quyền không tools | [labeling_compact_runtime.py:42](D:/clone/DO-AN/AutoLabeling/src/entity_matching/annotation/labeling_compact_runtime.py:42) |
| Evidence/facts/profile prompt | [labeling_compact_runtime.py:136](D:/clone/DO-AN/AutoLabeling/src/entity_matching/annotation/labeling_compact_runtime.py:136) |
| Quote/fact_id binding và retyping | [labeling_compact_runtime.py:218](D:/clone/DO-AN/AutoLabeling/src/entity_matching/annotation/labeling_compact_runtime.py:218) |
| Agent nhận proposal/flags/P facts | [labeling_compact_runtime.py:435](D:/clone/DO-AN/AutoLabeling/src/entity_matching/annotation/labeling_compact_runtime.py:435) |
| Keep/revise, validate và routing | [labeling_compact_runtime.py:466](D:/clone/DO-AN/AutoLabeling/src/entity_matching/annotation/labeling_compact_runtime.py:466) |
| Required ban đầu và assessment conditional | [labeling_profiles.py:152](D:/clone/DO-AN/AutoLabeling/src/entity_matching/annotation/labeling_profiles.py:152) |
| Contract quyết định và action không giải thích | [labeling_compact_contracts.py:89](D:/clone/DO-AN/AutoLabeling/src/entity_matching/annotation/labeling_compact_contracts.py:89) |
| Compact bắt buộc review, tools0/steps1 | [labeling_contracts.py:60](D:/clone/DO-AN/AutoLabeling/src/entity_matching/annotation/labeling_contracts.py:60) |
| Budget/dispatch/retry provenance | [labeling_runtime.py:100](D:/clone/DO-AN/AutoLabeling/src/entity_matching/annotation/labeling_runtime.py:100) |
| Tool dispatcher chỉ ở legacy | [labeling_runtime.py:507](D:/clone/DO-AN/AutoLabeling/src/entity_matching/annotation/labeling_runtime.py:507) |
| Provider text-only, không tool definitions | [model_provider.py:205](D:/clone/DO-AN/AutoLabeling/src/entity_matching/annotation/model_provider.py:205) |
| Unit missing/untrusted không mang text | [evidence_contracts.py:56](D:/clone/DO-AN/AutoLabeling/src/entity_matching/annotation/evidence_contracts.py:56) |
| Gold chưa tự quyết định từ assisted review | [labeling_review.py:236](D:/clone/DO-AN/AutoLabeling/src/entity_matching/annotation/labeling_review.py:236) |

Các probe là kiểm phần mềm bằng dữ liệu giả, không là phép đo matching accuracy.
