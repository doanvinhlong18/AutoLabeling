# G03 — deterministic tools và validator MVP

29/10/2026. Offline implementation trên fabricated fixtures; không gọi API, không
đọc dữ liệu business/held-out để đặt rule, chưa đo extraction accuracy trên dữ liệu thật.

## Tools đã có

- `get_evidence`: đọc chỉ trong tuple evidence của cặp đã khóa; deny ID ngoài tuple.
- `extract_attributes`: phát hiện physical quantity (mass/volume/length/size/diameter),
  pack count/per-unit quantity, manufacturer model có context `model`, trusted unit alias.
  Trả `RecordAttributes` với spans/hash, không trả label.
- `compare_quantity_unit`: so cùng attribute role theo Decimal, các đơn vị g/kg/mg,
  mm/cm/m, ml/l; mass khác volume → not_comparable, không tự thêm density.
- `ExtractionCache`: memory-only validated JSON copies; key gồm record/text/unit trạng
  thái, policy, extractor code/config hash và binding record/scope/evidence IDs. Chưa có
  persistent cache, eviction hoặc tuning throughput cho corpus lớn.

Rules ở `configs/annotation/attribute_rules.v1.json`, hash/ref bằng canonical contract.
Unit aliases `cai/cái/chiếc`, `hop/hộp` chỉ là vocabulary, không quy đổi hộp → số cái.
Derived unit facts gắn transformation version/hash và được tính lại khi so sánh.
Quantity facts giữ exact observed substring; conversion chỉ diễn ra trong tool.

## Giới hạn quan trọng

- Chưa extract brand/product type/material/color hoặc suy mã nội bộ: các thuộc tính
  chưa support **không được emit**. Không có fact không chứng minh raw text không có
  thông tin đó; labeler vẫn phải đọc evidence gốc.
- Model token không có context chỉ ambiguous, không tự gán manufacturer model. Không
  suy mass từ M500 hoặc pack từ model X12. Case-fold/aliases model chưa được hỗ trợ.
- Pack `Nxquantity` chỉ được hiểu là pack chắc chắn khi có packaging context và đơn
  vị mass/volume. `20x30 mm`, `2x500g` thiếu context, range `10-20mm` và dấu phân cách
  ba chữ số `1.000g` giữ ambiguous. Đây là conservative MVP, không extractor tổng quát.
- Mass lấy trong pack là **lượng mỗi đơn vị quan sát được**, không tự tính hoặc xác
  nhận tổng lượng/sellable SKU. Cùng tổng lượng không chứng minh cùng cấu trúc pack.
- Chưa có source context/category router, catalog search, web, precedent hoặc model
  inference trong tools. Chưa đăng ký tools mới vào AgentAction/provider runtime;
  việc nối vào controller/schema mới thuộc G05/G07, giữ runtime v1 hiện có nguyên.

## Validator ba mức

`validate_consistency(analysis, evidence, rules, policy)` kiểm source/span/policy binding
trước; sau đó tính lại quantity/unit/count relations, không tin bảng so sánh do LLM tự khai.

| Kết quả | Ý nghĩa |
|---|---|
| technical_reject | Schema/source/span/policy binding sai, cần sửa kỹ thuật đúng scope |
| warning | Thiếu required facts, comparison chưa kiểm được, rule/model bất đồng, rule chưa phê duyệt |
| policy_block | Có xung đột quantity/count/unit thuộc discriminator trong policy có approval reference |
| pass | Các kiểm tra thực hiện không phát hiện vấn đề; **không** chứng minh label đúng |

Validator duyệt cả discriminator dù LLM bỏ nó khỏi comparisons. Không auto relabel,
không publish gold và luôn `label_truth_verified=false`. `ConsistencyPolicy` do caller
backend cung cấp, không nhận từ model như authority. Approval reference là assertion,
G08 phải verify quyền/provenance thật; rule chưa có approval chỉ warning.

## Kiểm thử và sử dụng offline

```powershell
uv run --locked pytest -q .local-tests/test_attribute_tools.py .local-tests/test_evidence_contracts.py
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
```

12 fixture cases G01 kiểm attributes/relations, không kế thừa `expected.label` thành
nhãn máy. Tests bổ sung cover dimension roles, ambiguity, cache tamper/alias/policy,
untrusted units, missing comparisons và ba mức validator. Các tests không là business QA.
Protocol/guideline vẫn draft; class quotas, audit thresholds và named authorities chưa chốt.
