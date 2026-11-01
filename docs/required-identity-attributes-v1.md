# Bảng thuộc tính nhận diện bắt buộc — v1 đã chốt

Ngày chốt: **30/10/2026, Asia/Saigon**. Theo ủy quyền của người dùng tự chốt thiết
kế. Version `material_goods.identity_profiles.v1`. Đây là baseline để triển khai,
không phải draft chờ chốt lại; hiệu quả phải được kiểm chứng bằng calibration.
Không tự phê duyệt gold, đổi nhãn cũ hoặc bật rule auto-match.

Cấu hình: [identity_profiles.v1.json](../configs/annotation/identity_profiles.v1.json).
File này là design contract riêng được giữ immutable. Sau bước tích hợp K11, runtime
v2 đọc bảng qua [binding riêng](../configs/annotation/identity_profiles.runtime.v1.json)
và kết quả profile v2; không chèn field mới vào AttributeName/reason_codes cũ.
Xem [pipeline v2](archive/experiments/optimized-pipeline-v2.md) để phân biệt source coverage và quality.

## 1. Ý nghĩa bắt buộc

**Bắt buộc để đề xuất match:** hai phía phải đủ bằng chứng cho mọi trường required
và các điều kiện conditional đang áp dụng; giá trị tương đương theo phép chuẩn hóa
được phép; không có conflict còn ảnh hưởng quyết định. Chỉ một discriminator khác
chắc chắn, đúng role và có nguồn có thể đủ non_match dù trường khác thiếu.

- Mọi nhóm đều cần **loại hàng đúng subtype, đơn vị/cấp bán và cấu trúc pack**.
  Pack là hierarchy: số đơn vị và lượng mỗi đơn vị, không chỉ tổng. Không mặc định
  pack=1 vì thấy cái/chai hoặc không thấy xN. Tên có thể cung cấp evidence này;
  thiếu cột unit riêng không tự chặn match nếu evidence còn lại đã đủ.
- Mỗi thuộc tính required cần provenance từ raw.name hoặc trusted_unit_name observed.
  Không thêm category/specs/web làm evidence ở bước này. Nhóm hàng suy từ tên là
  profile resolution, không phải bằng chứng identity. Ambiguous/unsupported profile
  không được ép vào nhóm gần nhất hay auto-match.
- Phân biệt observed/derived/missing/ambiguous với **chưa trích được**. Không dùng
  regex không tìm được để khẳng định nguồn thiếu. Conditional không áp dụng phải
  có lý do theo subtype, không gán N/A để né required. Đây là khái niệm design mới,
  chưa thêm status vào wire contract hiện hành.
- Mã model/MPN không tự miễn toàn bộ trường variant/pack. Không có shortcut chỉ vì
  trùng mã hay tên; chưa lookup định danh bên ngoài. Không lấy mã nội bộ tenant làm MPN.
- Không chốt non_match từ unit strings khác nhau, số khác role, số trong mã hoặc
  nominal/actual size chưa biết hệ. Không quy đổi mass↔volume khi thiếu evidence riêng.

## 2. Bảng chốt bảy nhóm

Các cột sau **cộng thêm ba thuộc tính chung** ở trên.

| Profile | Thuộc tính bắt buộc | Bắt buộc theo subtype/điều kiện |
|---|---|---|
| Đồ uống/sữa uống đóng gói | Brand; dòng sản phẩm; biến thể công thức; dung tích/khối lượng tịnh mỗi đơn vị cơ sở; loại bao bì | Vị/đường/béo/cồn/đối tượng khi phân biệt biến thể. Không điền bản thường khi tên không ghi. |
| Thực phẩm đóng gói | Brand; dòng/loại thực phẩm; biến thể công thức; lượng tịnh mỗi đơn vị; bao bì | Hương vị, cấp hạng, dạng nguyên liệu/chế biến khi dòng hàng phân biệt. Hàng rời chưa thuộc profile này. |
| Thép thanh/tấm/tôn | Nhánh identity công nghiệp; dạng sản phẩm; mác/vật liệu; tiêu chuẩn; bề mặt/lớp phủ; bộ kích thước đúng vai trò | Thanh tròn/thép cốt: đường kính danh nghĩa + loại thanh. Tấm: dày/rộng/hình học. Cắt cố định: chiều dài. Cuộn bán nguyên: quy cách cuộn rõ. |
| Ống/phụ kiện nối | Nhánh identity công nghiệp; subtype; vật liệu; tiêu chuẩn; hệ kích cỡ; bộ kích thước; kiểu nối | Ống: đường kính có role + quy cách thành ống. Phụ kiện: số/cỡ cổng + hình học. Ren: hệ/cỡ/đực-cái. Loại chịu áp: cấp áp/quy cách tiêu chuẩn rõ. Chiều dài khi bán đoạn cố định. |
| Bu lông/vít/đai ốc/long đền | Nhánh identity công nghiệp; subtype; tiêu chuẩn; vật liệu/cấp; bề mặt; bộ kích thước | Bu lông/vít: hệ ren/đường kính/bước ren/dài/đầu-rãnh. Đai ốc: hệ ren/đường kính/bước ren/dạng. Long đền: đường kính trong/ngoài/dày/loại. Cấp bền khi subtype phân biệt. |
| SSD/RAM | Brand; model hãng; dung lượng mỗi module; form factor | SSD: interface/protocol + biến thể. RAM: thế hệ/tốc độ/ECC-registered + số module. MPN nếu ghi phải được giải nghĩa namespace và đối chiếu variant. Chưa bao phủ mọi điện tử. |
| Bút/ruột bút/chì/marker | Brand; model/dòng; công nghệ viết; subtype/biến thể | Bút bi/gel: cỡ ngòi/màu mực. Marker: loại mực/màu/đầu. Chì: độ cứng/cỡ hoặc quy cách chì rõ. Ruột: mã/tương thích + ngòi/màu. Màu thân/cơ chế nếu là biến thể thương mại. |

**Nhánh identity công nghiệp được chốt như sau:**

1. Hàng theo nhà sản xuất: cần xác nhận manufacturer/brand và đầy đủ biến thể/spec.
2. Hàng tiêu chuẩn generic: chỉ được dùng khi nguồn mô tả rõ một sản phẩm tiêu chuẩn
   có đủ tiêu chuẩn/mác/hình học/cấp/bề mặt và không có biến thể proprietary còn mơ hồ.
   Ở nhánh này brand không bắt buộc. Không suy generic chỉ từ việc cả hai thiếu brand.
3. Nếu một phía có brand/manufacturer thì cần đối chiếu cả hai, không bỏ qua bên đã
   ghi để đi đường generic. Nếu chưa thiết lập được nhánh nào, chưa đủ match.

Đây là lựa chọn equivalence của đề tài cho hàng tiêu chuẩn, không phải khẳng định mọi
hàng cùng mác/kích thước của các nhà sản xuất đều đồng nhất trong mọi ứng dụng.
Hàng có yêu cầu nhà sản xuất riêng nằm ở nhánh 1.

## 3. Quyết định cho các ca dễ tranh luận

| Ca fabricated | Chốt |
|---|---|
| Nước X vị A 1,5 L chai, hai phía cùng ghi pack 6; thiếu cột unit riêng một phía | Có thể match nếu các thuộc tính còn lại đủ, unit_missing là flag |
| Nước X 1,5 L so Nước X, phía sau không có volume ở nguồn được phép | Unknown; không suy biến thể |
| 2×500 g so 1×1 kg, cùng mọi thuộc tính khác | Non_match theo sellable-pack policy |
| Bu lông chỉ ghi M8×20, thiếu hệ/bước ren/cấp/bề mặt | Chưa đủ match; không tự điền bước ren hoặc tiêu chuẩn |
| Hai SSD cùng hãng/model chung nhưng thiếu dung lượng một phía | Unknown, trừ khi nguồn được phép đã cung cấp dung lượng rõ nơi khác |
| Bút cùng dòng, màu mực đỏ so đen | Non_match nếu đúng cùng role màu mực, không nhầm màu thân |
| Cái so hộp, không có số lượng/cấp bán cụ thể | Unknown/need evidence; chưa đủ non_match |

Không dùng giá, người bán, mã nội bộ tenant, tồn kho, batch/lot hoặc ngày giao dịch
làm thuộc tính nhận diện SKU. Các thuộc tính vật lý/công thức khác có evidence rõ
mà profile chưa bao phủ phải gắn extra_identity_attribute và đưa review, không bỏ
qua chỉ để đạt checklist required.

## 4. Cơ sở chọn nhóm — train-only, không phải prevalence catalog

Đã đọc train.jsonl đã khóa: **8.000 cặp, 8.496 record có tên unique theo identity**.
Không đọc development.jsonl/held_out.jsonl hoặc nhãn reference để chọn profile.
Probe từ khóa trên tên sau accent-fold chỉ nhằm tìm nhóm ứng viên; có false positive,
overlap và không phân loại được toàn bộ record. Không coi keyword hit là profile
activation hay class label. Không xuất raw names/IDs trong báo cáo/CLI.

| Bộ dò ứng viên | Records hit | Cặp cả hai phía hit |
|---|---:|---:|
| Thực phẩm | 414 | 333 |
| Ống/phụ kiện | 293 | 222 |
| Thép/tôn (bộ dò hẹp) | 290 | 191 |
| Đồ uống | 159 | 122 |
| Ốc vít | 98 | 82 |
| SSD/RAM | 24 | 14 |
| Bút viết | 15 | 9 |

SSD/RAM là phạm vi con đã chốt của nhóm máy tính/điện tử rộng hơn (115 record hits).
Bút là nhóm bổ sung cho ví dụ nghiệp vụ, không tuyên bố thuộc top phổ biến. Tên
"ống" có thể thuộc ngành khác, và từ khóa thực phẩm có thể trúng hàng rời; cần
resolve subtype trước dùng profile. Không cộng các hàng để suy coverage không overlap.
Aggregate và regex definitions lưu local tại
`artifacts/policy-profile-discovery-2026-10-30/summary.json`.

## 5. Nguồn tham chiếu và giới hạn

Thiết kế do đề tài chốt theo identity sellable SKU. Tham khảo nguyên tắc GS1 phân
biệt primary brand, declared net content và pack/case quantity:
[GTIN Management Standard 1.1.0](https://ref.gs1.org/standards/gtin-management/1.1.0/).
Không áp máy móc toàn bộ quy tắc cấp GTIN thành nhãn matching; catalog hiện không
có verified GTIN để thay thế evidence. Những trường kỹ thuật trong bảng là policy
thiết kế của đề tài, không phải tuyên bố đã xác minh mọi tiêu chuẩn ngành.

## 6. Áp dụng mà không làm sai phép thử

Giữ nguyên bundle40 và nhãn cũ. Ghi config/profile/prompt hashes mới cho cả hai
cấu hình Sonnet→Opus và Haiku→Sonnet. So mới-với-mới cùng policy/contract; kết quả cũ
chỉ là baseline lịch sử vì protocol khác. Rule auto-label vẫn tắt trong phép so model.
Nếu profile chưa áp dụng cho một cặp, giữ fallback guideline có version và routing
human/policy review, không chế tạo required facts hoặc gọi unsupported thành unknown.

Các bước triển khai và gate trước live:
[checklist hệ thống10k hiện tại](../nhatky/CHECKLIST_HE_THONG_GAN_NHAN_10K.md).
K34 thay checklist cũ; bảng thuộc tính v1 là đầu vào cần đánh giá applicability,
không phải yêu cầu mọi cặp phải qua đủ verifier để được đề xuất nhãn semantic.
