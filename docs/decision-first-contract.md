# Contract V5 hiện hành

LLM chỉ đề xuất match/non_match/unknown từ raw name và observed trusted unit.
Output gồm label, reason_code, evidence_ids; non_match có discriminator hai phía,
unknown có unknown_cause. Không sinh prose rationale, confidence hoặc tool calls.

Quote phải exact/unique trên text cố định, source ref/hash/role hợp lệ; controller
bind quote thành Unicode code-point span. Source-valid không đồng nghĩa role đã
verified hay nhãn SKU đúng. Verification ghi riêng, không dùng regex/profile để
chặn mọi quyết định khi controller chưa hỗ trợ mặt hàng đó.

Match cần evidence đủ xác nhận cùng sellable SKU. Non_match cần khác biệt identity;
thiếu thuộc tính một phía không tự là conflict. Unknown ngữ nghĩa không phải lỗi
kỹ thuật. Source/schema/usage/provider failure không được giả thành unknown.

Agent off ở run hiện tại; reviewer_result null thật, không copy labeler làm Agent.
Các field contract dành cho reviewer không cấp quyền chạy Agent; controller từ
chối advisory runtime chưa bật. Máy không tự approve human/gold.

Jobconfigv2 điều khiển cap/budget/resume. Parser chỉ nhận labeler/result/reviewV5;
không còn runtime/decoderV1–V4. Batch/candidate/human schema versions giữ riêng để
bảo toàn identity/evidence. Đổi source cần snapshot continuation, không đổi nhãn,
config hoặc hash result đã bàn giao.
