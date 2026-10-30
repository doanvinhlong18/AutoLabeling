# Pipeline tối ưu v2 — offline trước API thật

Ngày cập nhật: 30/10/2026, Asia/Saigon. Theo
[checklist tối ưu](../nhatky/CHECKLIST_TOI_UU_PIPELINE.md).
Không có paid API call trong bước triển khai/fixture này.

## Contract và binding

Config `candidate_labeling_config.v2` độc lập v1, hỗ trợ Haiku/Sonnet labeler và
Sonnet/Opus Agent. Provider chọn API_KEY_LLM cho annotator, API_KEY_AGENT cho Agent,
kể cả hai vai trò cùng model Sonnet. Legacy v1 giữ serialized fields/hash; không
sửa model defaults của các artifact đã trả tiền. Không fallback model khi sai quyền.
ID/quyền/tariff HH Tech chưa được xác minh qua live call cho profile mới.

Protocol `compact_profile.v1` dùng response riêng:

- LLM: label, reason_code coarse, evidence_ids, explanation ngắn, attributes khi
  cần. Thuộc tính dùng source+quote hoặc fact_id; không sinh hash/offset.
- Agent: keep + explanation, hoặc revise + replacement decision. Keep tái dùng
  những trích dẫn đã xác minh nguồn; không bắt Agent trả lại toàn bộ extraction.
- Backend tìm quote chính xác, duy nhất, theo Unicode code point; bind scope/record/
  evidence ID/hash và giữ profile facts ngoài legacy AttributeName. Không hợp thức
  hóa quote không có nguồn, sai phía hoặc chọn một trong nhiều vị trí tùy tiện.
- Retry schema/truncation dùng lỗi field đã lọc dữ liệu, dùng chung tối đa1/cặp;
  không gửi raw reply lỗi. Source failure không retry. Tools tắt cho phép so model.

Result `candidate_labeling_result.v2` giữ cả judgment và ProfileAssessment hai vai
trò; review packet v2 bind toàn bộ kết quả này. v1/v2 parser explicit version;
không đổi byte contract packet/result v1. Review UI hiển thị nhãn máy, thuộc tính
trích có nguồn và các field chưa xác minh. Nhãn gold không được tự phê duyệt.

## Profile registry và ý nghĩa coverage

Binding runtime:
[identity_profiles.runtime.v1.json](../configs/annotation/identity_profiles.runtime.v1.json),
SHA `0725301dc434019a0a164e6e7abb75a791d4cf6fd72d55e002afd9589436c112`.
Nó pin design v1 immutable; condition/subtype logic được version bằng implementation
hash. Không sửa status/bảng của design v1 để giả đã có quality calibration.

Resolver dùng pattern subtype bảo thủ; không accent-fold bia và bìa thành một.
Unsupported/ambiguous không ép vào một trong bảy profile. Hàng công nghiệp generic
chỉ xác minh được đường generic khi có explicit unbranded/generic và standard;
trường hợp chưa đủ bằng chứng để xác định applicability được đưa review.

Coverage nghĩa là có trích dẫn nguồn cho các required/conditional fields và không
có disagreement còn treo theo kiểm tra hiện có. **Không xác nhận role của mọi
thuộc tính do model gán hoặc nhãn SKU đúng.** Các scalar quantities được chuẩn hóa
chỉ trong đúng slot; nominal sizes/model codes và pack expressions không bị đổi
theo số đơn thuần. Extra source conflict là review flag, không auto non_match.

Match không đủ coverage giữ nguyên raw proposal và routing=policy_review; không
âm thầm biến thành unknown hoặc gọi đủ gold. Nó có thể review-ready về kỹ thuật,
nhưng không được hiểu là match đã qua policy/quality. Report đếm policy queue riêng.
Human/gold protocol cuối vẫn phải xử lý flag, không lấy technical yield thay accuracy.

## Đo offline trên đúng40 đã khóa

- Rich first-call Sonnet text: trung bình **12.895,025 bytes**.
- Compact first-call text: trung bình **3.424,525 bytes**, tối đa **3.704 bytes**.
- Giảm **73,44% UTF-8 text bytes**. Chưa đo token, model latency hay tiền mới.
- Resolver: **2 identified / 38 unsupported**. Tập40 không đại diện bảy nhóm phổ biến;
  phần lớn vẫn cần guideline chung. Không dùng phép thử này để claim precision hay
  coverage của bảy profile trên toàn catalog.
- Source/bundle40 không đổi. Aggregate local:
  `artifacts/compact-profile-offline-2026-10-30/summary.json`.

## Giới hạn và bước tiếp

Phần model thật chưa chạy. Corpus-level extraction accuracy, alias equivalence,
conditional applicability và human agreement chưa nghiệm thu. Profile resolution
cố ý có fallback thay vì cố đạt coverage100%. Không bật rule auto-label hoặc selective
Agent giữa hai cấu hình đang so; đó là ablation sau.

Tạo setup mới và launch pin sau khi hoàn tất code tối ưu; không sửa chữ ký run cũ.
Các lượt lặp dùng run IDs riêng, cùng ordered40; sau user xem kết quả cũ mới smoke/
chạy Sonnet→Opus rồi Haiku→Sonnet theo budget đã khóa. Reference mù/confirmation là
bước riêng; assisted review hiện có không được đổi tên thành reference độc lập.

Kiểm K11: 38 compact tests mới, focused81 và full1001 PASS/1 Windows symlink skip;
Ruff check/format176 files PASS. V1 archived packet hashes và selection40 pin replay
PASS. Fixtures chỉ kiểm phần mềm, không chứng minh matching accuracy/token pricing.

## Đo thời gian và cache ở K12

Mỗi cặp hoàn tất có queue time từ submission tới worker start, processing wall,
tổng native-call time và controller overhead. Wall cặp không gồm queue/final commit;
processing phase không gồm setup verification/export. Report p50 và p95 nearest-rank,
kèm số observations và chia theo trạng thái cuối, không lấy call-sum làm wall latency.
Không có streaming nên time_to_first_token giữ NULL.

Execution phases được lưu khi chạy/resume, không reset call/token budget. Phase
không gọi model được tách khỏi tổng processing của các phase có calls; cặp đã hoàn
tất không được gọi lại hay ghi timing giả. Legacy timing thiếu giữ missing/NULL.

Shared extraction cache có khóa giữa workers, giữ key identity/scope/evidence và
version của extractor/rules/policy từ cache gốc. Cache chỉ giữ extraction độc lập
profile trong phase của run đã pin; profile assessment và model judgments không
được cache. Hit/miss/failure local tách khỏi provider cache read/write có thể tính phí.

Report mới có stage_metrics với mẫu số cố định và entered count riêng; first-pass,
final, retry attribution và not-entered tách nhau. End-to-end đếm thêm policy hold,
không gọi mọi review-ready là identity đã được kiểm. Agent keep/revise action counts
tách khỏi số thay đổi nhãn. Provider usage tách total/read/write/uncached và thiếu
usage; metadata cache sai kiểu không được log thô hay dùng làm bill hợp lệ.
