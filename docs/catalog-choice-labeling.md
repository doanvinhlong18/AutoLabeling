# Gán nhãn catalog 5 + NONE

`emlab catalog-choice` hỗ trợ duyệt offline trên một catalog và một shortlist
đã được khóa. Mỗi ca giữ năm ứng viên đầu để xuất bài 5 + NONE và có thể
thêm tối đa năm ứng viên để rà soát. Người duyệt có thể tìm thêm trong
catalog để xác minh mã đúng ngoài top-5.

## Chuẩn bị batch

Batch bàn giao mới dùng `catalog_choice_batch.v2` và khai báo rõ
`catalog_identity_verified`. Đầu vào đại diện Long bàn giao dùng
`false` trong khi đang rà trùng SKU. Schema `catalog_choice_batch.v1`
được giữ cho các batch cũ với hợp đồng danh mục đã xác minh duy nhất.

| Trường | Nội dung |
| --- | --- |
| `catalog_snapshot_id`, `source_snapshot_id`, `retrieval_run_id` | Phiên bản catalog, nguồn raw và lượt sinh shortlist |
| `identity_policy_version`, `purpose` | Phiên bản định danh SKU và mục đích `development`, `train` hoặc `held_out` |
| `catalog` | Danh sách mã đã duyệt, mỗi mục gồm `canonical_id`, `record` và `fields` |
| `tasks` | Mỗi ca gồm `task_id`, `query` có `record` và `fields`, cùng 5–10 `candidate_ids` theo hạng. Năm mã đầu là shortlist xuất nhãn |
| `catalog_identity_verified` | `false` khi các mã đại diện đang chờ xác minh trùng SKU |

`record` giữ `entity_id`, `scope_id` và `record_sha256` của bản ghi nguồn.
`fields` là các trường văn bản người duyệt được xem và dùng làm bằng
chứng. Cần có `name`. Có thể thêm đơn vị, dung tích hay quy cách từ nguồn.
Để trường thiếu khỏi danh sách. Chỉ đưa vào batch những dữ liệu người
nhận có quyền xem vì HTML chứa các mục catalog dùng để tìm rộng.

Validator kiểm mỗi bản ghi có ID và phạm vi nguồn, năm ứng viên khác nhau
và ngăn ca tự khớp cùng bản ghi. Tính duy nhất ở cấp SKU do nhóm xác minh
trước khi bàn giao.

### Khi Long bàn giao

Phần việc của Sơn bắt đầu sau khi nhận output đại diện của Long. Run
`pilot-v2-500k-50k-fixed` có 50.000 bản ghi đại diện trong 64 cụm.
Sơn lấy mẫu đại diện làm seed, tìm query từ kho gốc và tạo shortlist
trước khi gán nhãn.

```powershell
uv run --locked emlab catalog-choice prepare-representatives data/representatives/runs/pilot-v2-500k-50k-fixed seeds20.json --limit 20
uv run --locked emlab catalog-choice preflight-handoff data/representatives/runs/pilot-v2-500k-50k-fixed --snapshot-dir data/baseline/real_catalog_v0_published --index-dir data/indexes/catalog_hybrid_v1
```

Lệnh lấy mẫu giữ lineage, scope, hash bản ghi, stratum và xác suất
chọn của các seed. Với 20 suất, chọn 20 cụm khác nhau bằng seed cố định.
Khi ngân sách đủ, chia quota phủ đủ cụm. Đây là frame cho lượt retrieval
đầu. Số query raw cuối được kiểm sau bước truy hồi và khử trùng query.
Lệnh preflight kiểm checksum run, snapshot, index và binding nguồn.
Output `ready_for_retrieval` phản ánh khả năng dùng các artifact đã tải.

Mỗi dòng `catalog.jsonl` theo cấu trúc mục `catalog` ở trên. Mỗi dòng
`queries.jsonl` có `task_id` và `query`. `manifest.json` chứa
`schema_version: "catalog_choice_batch.v2"`,
`catalog_identity_verified: false` cùng metadata phiên bản trong
bảng, với `catalog` và `tasks` lấy từ các file dòng.

```powershell
uv run --locked emlab catalog-choice build-shortlists catalog.jsonl queries.jsonl tasks.jsonl --top-k 10
uv run --locked emlab catalog-choice prepare-batch manifest.json catalog.jsonl tasks.jsonl batch.json
uv run --locked emlab catalog-choice validate batch.json
```

`build-shortlists` là baseline BM25 trên tên chuẩn, dùng để chạy thử
luồng khi đã có frame query. Nó trả số query thiếu năm hit. Giữ frame
gốc để các query này còn có mặt trong mẫu số đánh giá recall. Lệnh trả
exit 2 nếu không sinh được ca nào. Ca thiếu hit cần luồng truy hồi tiếp
theo, kết quả này chưa đủ để gán `NONE`. Nếu đã có retriever riêng, dùng
trực tiếp `tasks.jsonl` chứa năm `candidate_ids` duy nhất theo thứ hạng
và ghi đúng `retrieval_run_id` trong manifest. Khi chạy baseline, ghi
phiên bản `catalog_choice_bm25_names.v1` trong mã lượt truy hồi cùng ID
riêng của lượt chạy. Baseline tìm cả biến thể có gạch nối trước chữ số
như `X-200` và giữ tên gốc làm bằng chứng.

Chuyển file Long gửi và frame raw đã chọn sang hợp đồng này trước khi chạy.
Luồng yêu cầu danh mục chuẩn và query có bằng chứng nguồn, giữ nguyên dữ
liệu gốc. Việc lấy mẫu từ toàn kho raw có thể dùng retriever hiện có. Ưu
tiên các biến thể gần nhau có thuộc tính phân biệt rõ cho train. Dùng
frame tự nhiên riêng để đo recall và độ phủ.

## Duyệt và xuất

```powershell
uv run --locked emlab catalog-choice validate batch.json
uv run --locked emlab catalog-choice prepare-review batch.json review-son.html --reviewer-id son
uv run --locked emlab catalog-choice export batch.json labels.json --submission son.json
```

Mở HTML, chọn mã đúng, `NONE` hoặc chưa đủ bằng chứng, rồi nhấn **Lưu ca**.
Với `NONE`, ghi lý do và chọn trường nguồn cho từng mã bị loại. Khi tra
rộng thấy mã đúng, chọn mã đó dù nó nằm ngoài top-5. Nhấn **Tải JSON đã lưu**
và dùng file đó làm submission. Trình duyệt lưu nháp theo batch và người
duyệt nếu cho phép local storage. Export ghi ra một đường dẫn mới.

Với `held_out`, tạo hai form riêng và chạy export với hai lần
`--submission`. Xem các ca `adjudication_required` trong bản xuất. Tạo
form cho người phân xử bằng `--task ID`, lặp tùy chọn nếu có nhiều ca.
Xuất sang file mới cùng hai submission gốc và
`--adjudication adjudication.json`. Mã người duyệt do điều phối viên cấp.
Việc giao form riêng và kiểm quy trình duyệt độc lập do nhóm quản lý.

Đầu ra JSON chứa `groups`, `pairs` và các bản duyệt đã nhập. Với batch
đại diện chưa xác minh duy nhất, người duyệt chọn mã khớp và đánh dấu
từng mã đã xác minh loại, cùng lý do và trường nguồn. Nhãn âm chỉ được
xuất cho mã có bằng chứng loại. `training_ready: true` nghĩa là đã có
đủ năm nhãn cặp trong shortlist. Khi đã xác minh mã đúng
ngoài top-5, hệ thống lưu `NONE` kèm `retrieval_miss`. Khi chỉ xác nhận
cả năm mã sai, hệ thống lưu `all_excluded`. Nếu người duyệt đã tra toàn
snapshot và ghi bằng chứng vắng trong form, hệ thống lưu `catalog_gap`.
Ca chờ duyệt, cần phân xử hoặc thiếu bằng chứng được giữ trong `groups`
với đáp án `null`. Tham chiếu bằng chứng
giữ bản ghi, trường, phạm vi ký tự và hash văn bản của trường đã hiển thị.

[Quy trình bàn giao và lấy mẫu](catalog-query-labeling-protocol-2026-11-17.md)

## Chạy teacher qua API

```powershell
uv run --locked --env-file .env emlab catalog-choice run-teacher batch20.json teacher-run --policy teacher-policy.json --provider deepseek --max-calls 20 --call-budget 20 --max-output-tokens 4096 --live
uv run --locked emlab catalog-choice prepare-review batch20.json assisted.html --reviewer-id son --teacher-run teacher-run
uv run --locked emlab catalog-choice export batch20.json labels.json --submission son.json --teacher-run teacher-run
```

Teacher hỗ trợ `--provider deepseek` cho `deepseek-v4.1-flash`,
và `--provider sonnet` cho `claude-sonnet-5-5`, qua HHTech và
`API_KEY_LLM`. Giá trị mặc định của provider giữ là `sonnet`.
Mỗi lượt gửi hướng dẫn, các trường bằng chứng đã cho phép của query và
5–10 ứng viên. Chỉ đưa vào `fields` những dữ liệu được phép gửi qua
gateway. Chạy `--task ID` để thử một ca hoặc lặp tùy chọn cho nhiều
ca. SQLite giữ trạng thái, số token, thời gian và phản hồi đã kiểm;
batch, prompt, policy, model và thiết lập transport được cố định cho
mỗi thư mục. `--max-calls` giới hạn từng lần thực thi, còn
`--call-budget` khóa tổng số lần gửi cho cả thư mục, kể cả trạng thái
`in_flight` và phản hồi bị từ chối. Chạy lại
cùng thư mục chỉ gọi ca chưa từng gửi. Dùng thư mục mới nếu cần thử lại
ca đã gửi với cấu hình khác. Khi lỗi gateway, lệnh trả trạng thái an
toàn và dừng gọi thêm. Phản hồi bị cắt, JSON sai hoặc bằng chứng sai
được ghi trạng thái thất bại và lệnh báo exit khác 0. Bộ đếm token giữ
riêng input, output, cache, model thực gateway báo và cờ output vượt
mức request. Cờ này phục vụ đối soát với số dư thực tế.

Form hiển thị đề xuất và nguồn trích. Người duyệt chọn và lưu nhãn, kể
cả khi đồng ý với máy. Export xác minh dấu vết đề xuất từ thư mục chạy
teacher. Với `held_out`, dùng form duyệt mù và hai người độc lập.

## Thử teacher offline

Hướng dẫn nghiệp vụ được truyền bằng file JSON, với `identity_policy_version`
trùng batch. Ví dụ cho batch giả:

```json
{
  "schema_version": "catalog_choice_teacher_policy.v1",
  "identity_policy_version": "demo-sku-v1",
  "guideline": "Cùng model và dung tích theo đơn vị bán. Khác dung tích thì khác SKU.",
  "quantity_fields": {"specification": "volume"}
}
```

```powershell
uv run --locked emlab catalog-choice prepare-teacher batch.json request.json --task Q1 --policy teacher-policy.json
uv run --locked emlab catalog-choice import-teacher batch.json request.json response.json proposal.json --model fixture
```

`prepare-teacher` tạo `messages` cho một query với mã tạm A–J tùy số
ứng viên. `response.json` là JSON teacher trả về, gồm `request_id` và đủ
`assessments`. Mỗi mục có `slot`, `state`, `query_quote` và
`candidate_quote`. Trạng thái `supported` hoặc `excluded` cần đoạn
trích cả hai phía dạng `{ "field": "...", "text": "..." }`. Trạng thái
`open` dùng hai giá trị `null`.

`import-teacher` kiểm request, mã tạm, đoạn trích duy nhất trong trường
nguồn và lưu offset cùng hash trường. Kết quả chờ người duyệt. Một mã
`supported` và các mã còn lại `excluded` cho đề xuất mã đó. Mã khớp
ngoài top-5 giữ ở `proposed_canonical_id`, đáp án shortlist là `NONE`.
Nếu mọi mã `excluded`, đề xuất là `NONE`. Nhiều mã `supported` giữ
`answer: null` và cờ `catalog_duplicates_suspected`. Proposal lưu riêng
`supported_ids`, `excluded_ids`, `open_ids`. Bước này
kiểm nguồn của trích dẫn. Tính đúng nghiệp vụ của đề xuất vẫn cần được
duyệt. Hai lệnh chạy offline. `quantity_fields` là tùy chọn và chỉ dùng
cho trường cấu trúc biểu thị cùng vai trò định danh ở hai phía.
Bộ kiểm sử dụng bảng đơn vị đã phiên bản hóa cho khối lượng, độ dài và
dung tích. Nếu chuẩn hóa được cả hai giá trị và phát hiện mâu thuẫn,
form gắn cờ xung đột và để trống đề xuất chọn. Hai giá trị bằng nhau
vẫn cần bằng chứng nghiệp vụ khác để xác nhận cùng SKU.

## Tạo pool hai chiều

Cài dependency trước khi dùng index/model:

```powershell
uv sync --locked --group semantic
pwsh -NoProfile -ExecutionPolicy Bypass -File .\scripts\Prepare-RoundtripPool.ps1
```

Launcher sử dụng các đường dẫn bàn giao dưới `data/` và runtime
`configs/experiments/catalog_roundtrip_runtime.v3.json`. Cấu hình pool tại
`configs/experiments/catalog_roundtrip_pool.v1.json` đặt mục tiêu **100.000 nhóm
query × 5 ứng viên = 500.000 cặp**, chưa gán nhãn. Kiểm đường dẫn và phiên bản
input trước khi chạy trên máy khác; không tải lại model hoặc raw qua Git.

Chiều đi dùng toàn bộ đại diện tìm raw, loại self, cùng scope và nguồn/alias của
đại diện. Chỉ khi mọi seed đã xong mới mở chiều raw → danh mục. Không ép mã seed
vào top-5 hoặc coi liên kết truy hồi là nhãn dương. Có thể tách bằng `-Stage
forward` và `-Stage reverse`; chiều ngược từ chối checkpoint chưa xong chiều đi.

Runtime v3 dùng bốn process BM25 chỉ đọc, tám thread điều phối và một encoder/ANN
trong parent. Một writer ghi checkpoint; runtime v1/v2 giữ cho đối chiếu và
tương thích, không phải mặc định. Đổi runtime không cho phép đổi input, scope,
thứ hạng hoặc policy của checkpoint đã khóa.

Thư mục `-Output` chứa `pool.sqlite3`, `progress.json` và, khi hoàn chỉnh,
`pool_groups.jsonl`, `pool_pairs.jsonl`, `issues.jsonl`, `manifest.json`.
Chạy lại cùng lệnh tiếp tục phần chưa xong. Pool giữ lineage/alias, kiểm query
trùng, thiếu/lặp ứng viên, scope và xung đột identity/hash. Ca nghi trùng SKU
được ghi để review, không tự xóa mã danh mục. Thiếu số lượng trả trạng thái
`shortfall`; không nhân bản để bù. Lệnh tạo pool không gọi LLM.

## Chọn query và chạy teacher

Lệnh chuẩn bị chọn query từ pool đã hoàn chỉnh, kiểm hash/binding và tạo batch:

```powershell
pwsh -NoProfile -ExecutionPolicy Bypass -File .\scripts\Run-RoundtripLabeling10k.ps1
```

Chỉ thêm `-Live` khi muốn gọi API có phí; launcher này dùng top-5 cố định và cấu
hình `catalog_roundtrip_labeling.v1.json`. `-WaitForPool -Live` chờ manifest hợp lệ
rồi mới gán nhãn; `-StartBefore` đặt hạn khởi động ISO 8601 có múi giờ. Không dùng
script cũ này để gửi lại các query đã chuyển sang chiến dịch hard5.

Chế độ hard5 mở rộng ứng viên của phần chưa gửi từ năm lên mười, giữ nguyên pool
gốc và prefix top-5, rồi dùng policy `teacher_hard5.v1`:

```powershell
pwsh -NoProfile -ExecutionPolicy Bypass -File .\scripts\Run-HardSelectionRemaining.ps1
pwsh -NoProfile -ExecutionPolicy Bypass -File .\scripts\Run-HardSelectionRemaining.ps1 -Live -Resume
```

Teacher đánh giá cả mười, chọn năm ứng viên khó phân biệt và ghi nhận nghi trùng.
Mã khác nhau không tự bảo đảm SKU khác nhau; bộ kiểm kiểm tính nhất quán kỹ
thuật, còn kết luận nghiệp vụ cần người duyệt. `open` không thành nhãn âm. Policy,
prompt, model, transport và batch được khóa theo run; thay chúng cần run mới.

## Resume, giới hạn luồng và retry

Các launcher bên dưới gắn với đường dẫn chiến dịch trong source/config. Khi tạo
chiến dịch khác phải khai báo đường dẫn và ngân sách riêng; không đổi tên thư
mục của chiến dịch cũ để tái sử dụng ledger.

```powershell
pwsh -NoProfile -ExecutionPolicy Bypass -File .\scripts\Resume-HardLabeling.ps1 -Workers 100 -FirstPass
```

Đây là lệnh có phí, tiếp tục task chưa attempt của lượt đầu. `100` là trần;
rate limit có thể giảm concurrency và kích hoạt cooldown. `-FirstPass` giữ lỗi
nhãn và lỗi mạng tạm thời để xử lý sau, tiếp tục task chưa gửi; không bỏ pacing
429 hoặc tự retry task đã thử. Lỗi xác thực/billing, sai model và lỗi worker
vẫn dừng. Không kết hợp `-FirstPass` với `-RecoverQualityStop`.

Lượt hai có ledger và call budget riêng. Chế độ reasoning dùng request binding
riêng, không sửa binding của lượt cũ:

```powershell
pwsh -NoProfile -ExecutionPolicy Bypass -File .\scripts\Resume-HardLabeling.ps1 -Workers 100 -SecondPass -ThinkingEnabled
```

Chạy lại bỏ qua task đã attempt trong chính lượt đó. Request lịch sử còn
`in_flight` được giữ là chưa rõ kết quả; không tự gửi lại vì có thể đã tính phí.
Không xóa attempt để vượt budget. Không dùng độ dài phản hồi hoặc `accepted`
làm bằng chứng độ đúng nhãn. Reasoning token, nếu gateway báo riêng, có thể là
phần nằm trong output token, không cộng hai lần khi đối soát.

Tạm dừng an toàn ở terminal khác:

```powershell
uv run --locked --group semantic emlab catalog-choice request-teacher-pause artifacts/catalog-hard5-remaining-2026-11-21/teacher-run
```

Marker ngừng cấp request mới, chờ request đang chạy và lưu kết quả. Dùng đúng
thư mục `teacher-run` của lượt đang hoạt động, kể cả thư mục con lượt hai.
Terminal báo tiến độ, checkpoint, `PAUSED`, `STOPPED WITH ERROR` hoặc `FINISHED`
và đường dẫn log. Kết thúc lượt không có nghĩa mọi query đã có nhãn hợp lệ.
Giữ terminal mở, có mạng và nguồn điện; không có cam kết API/mạng luôn ổn định
hoặc theo dõi nền định kỳ ngoài phiên chạy.

## Hợp nhất và xuất bàn giao

Nguồn hợp nhất khai báo tại `configs/annotation/catalog_consolidation_10k.v1.json`.
Các đường dẫn là ledger local, không phải dữ liệu được đóng gói cùng code.

```powershell
pwsh -NoProfile -ExecutionPolicy Bypass -File .\scripts\Run-ConsolidatedLabeling.ps1
```

Không có `-Live`, lệnh kiểm nguồn, hợp nhất và chuẩn bị kế hoạch retry offline.
Thêm `-Workers 100 -Live` mới gửi phần retry đủ điều kiện trong ngân sách riêng.
Lệnh kiểm hash nguồn, giữ provenance từng phương pháp/lượt chạy và xuất lại
cùng một đích hợp nhất. Không tự bắt đầu lượt retry kế tiếp sau khi hết budget.

`training_groups.jsonl` chứa nhóm đủ năm ứng viên, gồm cả quyết định `REVIEW`;
`training_pairs.jsonl` có `label: 1` cho supported, `0` cho excluded và `null`
cho open. Giữ `query`, ứng viên, bằng chứng, identity/scope/hash và provenance.
Không dùng `label: null` làm NONE. Nhóm `SELECT`, `NONE`, `REVIEW` được thống kê
riêng; ca không đủ năm ứng viên, lỗi hoặc chưa rõ kết quả nằm ngoài bộ nhóm
đủ năm, với lý do được ghi trong manifest/hàng đợi.

Khi bàn giao, gộp các nhóm hợp lệ vào một bộ cùng danh mục tham chiếu và README
giải thích schema, số lượng, NONE/open/REVIEW, nguồn nhãn và checksum. Không đưa
raw, ledger, key, báo cáo từng lần chạy hoặc dữ liệu bàn giao vào Git. Nhật ký
ngày, benchmark và số liệu của chiến dịch được lưu local trong `nhatky/`,
`artifacts/`, `.local-reports/`; hướng dẫn này chỉ mô tả cách vận hành.
