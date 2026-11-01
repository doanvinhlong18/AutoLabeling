# Phản biện và chốt hướng Agent tối giản — 30/10/2026, K22

**Cập nhật K24:** sau user yêu cầu thực hiện, phần nền tảng đã triển khai bằng
[protocol v4](minimal-review-v4.md); shadow vẫn gọi mọi proposal hợp lệ, selective
và quality nghiệm thu còn cần human reference. Phần dưới giữ quyết định tại K22.

Trạng thái: **định hướng cho bước triển khai tiếp, chưa thay runtime/prompt/config**.
Đối chiếu code hiện tại và báo cáo K21; không gọi API, không sửa dữ liệu/ledger.

## Kết luận

Đồng ý thu gọn quyền sửa nội dung của Agent và chưa có bằng chứng để bắt mọi cặp
hợp lệ đi qua Agent trong vận hành lớn. Giữ controller nắm điều khiển, keep rẻ,
revise là patch hẹp có issue_code, không thêm giải thích tự do/checklist dài.

Tuy nhiên chưa tắt Agent dựa trên40 cặp và tham chiếu AI. Trước hết sửa requirements/
evidence contract, đo shadow routing và tác động trên reference người. Quyền hiện
tại rộng ở **phạm vi sửa proposal**, không phải quyền truy cập hệ thống: không có
shell/SQL/tools trong compact nhưng vẫn có thể thay nhãn và claims quá tự do.

## Các ý tiếp nhận, cùng những chỗ cần chỉnh

| Nhận định | Chốt |
|---|---|
| Agent chạy mọi cặp chưa có đủ lý do kinh tế/chất lượng | Đồng ý. Đây là baseline thí nghiệm, chưa là policy vận hành lớn. Chuyển sang router ở chế độ bóng trước khi giảm calls thật. |
| Replacement proposal quá rộng | Đồng ý chuyển patch. Bản hiện tại đã có P fact refs nên không bắt chép toàn bộ quote; chi phí thực cần đo, không suy từ cap768. |
|22 revise nhưng2 đổi label có thể ít giá trị | Cần đo thêm. Sửa evidence có thể giúp audit/người duyệt dù label giữ nguyên; revise count không tự chứng minh giá trị hoặc lãng phí. |
| Agent là extractor thứ hai | Đồng ý bỏ quyền thêm claims. Agent chỉ phản bác/tham chiếu facts đang có và báo extractor_gap/role_issue. |
| Bỏ “independently” khi proposal đã lộ | Đồng ý. Đặt tên review mode rõ; blind judgment là thí nghiệm khác. |
| Legacy gây nhầm lẫn | Cô lập entrypoint/module trước, không xóa vội parser/import/historical replay. Code legacy không được đi vào dispatcher của protocol mới. |
| Bảng quyền dài với nhiều “Không” | Đồng ý rút bảng vận hành xuống quyền đọc input, đề xuất/sửa decision/facts, tools, routing. Các giới hạn hệ thống gom thành một boundary chung. |
| Profile chỉ phục vụ~5% pool | Chưa có bằng chứng.2/40 chỉ là coverage trên tập40 đã chọn từ historical-ready, không phải 5% của pool. Đo train pool theo cả pairs và unique records trước khi mở rộng. |
| Sửa C và B rẻ nhất | C là sửa nhất quán rõ ràng. B cần một phần A cùng lúc: fact cùng tên role chưa chắc thật cùng nghĩa, nên controller không chỉ so hai chuỗi khác nhau. |
| Khác biệt1–2 cặp nằm trong nhiễu | Nên nói chưa đủ chứng minh khác biệt tổng thể/bền vững. Một lỗi cụ thể được tái hiện vẫn đáng sửa; không mặc định mọi lỗi nhỏ đều chỉ là noise. |

18 lỗi schema của Sonnet Agent ở lượt Haiku–Sonnet đều do explanation dài, không
phải bằng chứng replacement/claims gây18 lỗi đó. Bỏ explanation đã xử lý yêu cầu
sinh văn bản này ở protocol v3 nhưng chưa có model run. Lợi ích riêng của patch
cần thí nghiệm khác, giữ các thay đổi được version rõ.

## Non_match: cần proof đủ dùng, không chỉ hai giá trị khác nhau

Một discriminator tối thiểu cần có hai claim hoặc bằng chứng conflict được policy
cho phép, source refs, vai trò tương thích và phép so có quy tắc. Controller chỉ
xác nhận conflict khi có căn cứ tương ứng, không chỉ `left_value != right_value`.

Ví dụ fabricated:

- `500 g` và `0,5 kg`: khác chuỗi nhưng cùng đại lượng, không phải conflict.
- “cái” và “chiếc”: đồng nghĩa, không phải hai cấp pack khác nhau.
- 500 g mỗi gói và500 g tổng pack: cùng số nhưng khác role, chưa được so ngang.
- Hai tên/model token khác nhau nhưng namespace chưa rõ: chưa tự thành conflict.
- Một phía thiếu giá trị: thiếu evidence, không phải giá trị khác.

Nếu role/type/normalization/namespace chưa kiểm được, ghi unverified hoặc chuyển
review; không báo controller đã chứng minh nhãn đúng. Với product_type/brand và
các trường ngữ nghĩa mở, code có thể chưa đủ để tự xác nhận conflict: cần policy
mapping hoặc người tham chiếu, không ép có một comparator xác định giả.

Vì vậy B và phần A tối thiểu phải đi cùng: giữ original extractor key, claim key,
source binding và trạng thái role riêng; không để đổi `mass` thành `brand` rồi dùng
hai “brand” khác nhau làm proof non_match.

## Phân quyền đề xuất sau tinh gọn

| Vai trò | Quyền thực sự |
|---|---|
| Controller | Extraction xác định, source/role checks, compare hỗ trợ được, requirements, scope gate, rule/routing/budget/log; ghép patch rồi kiểm lại toàn quyết định. |
| LLM | Đề xuất nhãn/reason, ref discriminator hoặc unknown cause. Tái dùng facts sẵn; chỉ trích claim bổ sung có nguồn khi thực sự thiếu, qua validator như hiện hành. |
| Agent | Chỉ review packet rủi ro khi router đã được nghiệm thu; keep hoặc đề xuất patch decision với issue_code/ref; báo extractor_gap, không tạo fact/value mới. |

Không cần một cặp model tự tick lại toàn bộ checks controller đã thực hiện.
Missing/requirements do controller tính thì controller tự log, không bắt model
chép lại. Giữ facts có origin xác định và claims của LLM tách nhau; source-valid
không tự nâng thành role-verified.

### Keep và patch

Keep vẫn chỉ:

```json
{"action":"keep"}
```

Patch chỉ được sửa một allowlist decision fields, không dùng JSON Patch đường dẫn
tùy ý. Một shape **đề xuất, chưa là wire schema đang chạy**:

```json
{"action":"revise","label":"unknown","issue_code":"unsupported_discriminator","refs":["F2","F7"]}
```

Controller giữ bản gốc, áp patch trong bộ nhớ, tính lại reason/coverage/routing và
kiểm invariants; không chấp nhận sửa policy, scope hay arbitrary facts. Nếu patch
tham chiếu một claim có vấn đề thì đánh dấu/reject claim đó theo policy, không tự
coi Agent đã sửa giá trị về đúng. Chỉ lưu final sau khi kiểm, log cả attempted patch
và outcome nếu bị chặn. Thay label phải có decision/evidence phù hợp sau ghép.

`extractor_gap` cần cho phép chỉ ra **field và evidence ref** khi chưa có fact ID;
không yêu cầu tham chiếu một fact chưa tồn tại. Đây là ticket cải thiện extractor/
chuyển review, không phải fact mới, không tự biến unknown thành match. Nếu dùng
evidence pointer thì không kèm value mới do Agent trích.

Không cho Agent tự nâng lên match ở phiên bản tinh gọn đầu. Nếu sau này thử cho
phép, phải qua cùng required/role/conflict checks của controller và là ablation
riêng. Chiều match→non_match cũng phải có discriminator: “hạ match” không miễn proof.
Match→unknown được dùng để abstain khi thiếu evidence; non_match không là mức
confidence thấp hơn match mà là một kết luận khác cần chứng cứ.

## Required, fallback và scope

**C:** một hàm requirements dùng chung cho prompt và validator, với cùng evidence/
facts snapshot. Khi claim bổ sung làm phát sinh một condition mới, tính lại và cấp
map mới cho reviewer; không chỉ hợp nhất tên hàm nhưng vẫn dùng inputs khác nhau.
Controller lưu provenance requirements; không bắt model sinh hash/version.

**Fallback:** không trả required rỗng. Tối thiểu cần loại hàng/subtype đủ cụ thể,
đơn vị hoặc cấp bán và cấu trúc bán/pack khi áp dụng; thêm mọi discriminator thấy
trong evidence. Hàng rời có đường applicability tường minh, không mặc định pack=1.
Đây là sàn kiểm, chưa là điều kiện đủ để match các nhóm chưa có profile.

**Scope gate:** quyết định eligibility riêng `in_scope / out_of_scope / scope_review`
ở controller, không ép thành match/non_match/unknown. Có rule ID/version và audit
false exclusion; chỉ chặn xác định trước model khi đủ bằng chứng ngoài phạm vi.
“Máy in vé” là hàng hóa dù có token “vé”; dịch vụ thuê/bán thiết bị, combo hàng–dịch
vụ hoặc tên rút gọn cần xét ngữ cảnh, không dùng blacklist token thô.

Excluded không tính quota resolved/gold và phải được báo cáo. Không xóa12 cặp khỏi
benchmark40 đã đo hoặc đổi mẫu số hậu nghiệm; ghi shadow scope quyết định trên
nguyên40. Phép thử sau scope gate là stage/version mới, báo riêng eligible yield.

## Selective Agent và human reference

Trên train/dev cho phép, ghi `would_route`, signal/rule version và lấy mẫu audit
phù hợp **trước khi thấy Agent output**. Ở shadow evaluation, vẫn gọi Agent cho
tất cả cặp eligible có proposal hợp lệ trong mẫu đo; source-invalid không được
lén đưa qua Agent và out-of-scope không phải mục tiêu matching mặc định.

Đo lỗi còn lại, sửa có hại, human review effort và missed errors ở nhóm would-not-
route bằng reference người, kèm sampling weights khi cần. Agreement của Agent với
LLM không đủ xác định lỗi lọt. Không dùng labels/test held-out để chọn router.
Chỉ khi đạt gate đã khóa mới giảm calls thật; giữ audit ngẫu nhiên ngoài router.

Không cần gọi tất cả Agent trên toàn10k để làm shadow: dùng mẫu calibration/dev
có phân tầng và positives/hard cases đủ; khóa ngân sách trước. Các lượt40 vừa rồi
không có match và reference người nên chưa làm được phép nghiệm thu này.

## Thứ tự triển khai điều chỉnh

1. Sửa C bằng một nguồn requirements và fixtures cho conditional/snapshot.
2. Sửa B cùng phần A tối thiểu để discriminator không dựa vào role giả; giữ thiếu
   proof tách khỏi lỗi format, không tự gọi mọi thiếu proof là lỗi kỹ thuật.
3. Patch hẹp, issue_code khi revise, extractor_gap; bỏ “independently”, cô lập
   legacy. Không xóa historical parsers hoặc thay chữ ký run cũ.
4. Common fallback và scope gate có audit; đo train pool để ưu tiên thêm profile.
5. Shadow router trên dev/reference người trước selective calls thật; đánh giá
   tiền/cặp được người nghiệm thu, không chỉ calls hay số thay nhãn.

Đây là các task kế tiếp, chưa làm trong K22. Nền tảng controller/privacy/source
giữ nguyên; không bật tools, rule-only labels hoặc selective Agent ngay từ bản
phản biện này. Báo cáo K21 và số đo cũ giữ nguyên để truy lại quyết định.
