# Báo cáo kỹ thuật: Giai đoạn xây dựng danh mục đại diện VTHH

**Phiên bản:** `representative_catalog.v2`  
**Phạm vi đánh giá thực nghiệm:** run `pilot-v2-500k-50k-fixed` trên 500.000 dòng đầu vào; kết quả 50.000 đại diện.  
**Trạng thái:** báo cáo hiện trạng triển khai, không phải chứng nhận chất lượng matching hay nhãn gold.

## 1. Bối cảnh và bài toán

Snapshot danh mục nguồn có 2.224.014 bản ghi thuộc 7.186 scope. Nếu dùng tất cả bản ghi làm query để truy xuất cặp ứng viên rồi đưa đi gán nhãn, khối lượng xử lý và rà soát lớn; tên gần giống nhau có thể lặp lại, trong khi các khác biệt quan trọng về mã, quy cách, số và đơn vị dễ bị chìm trong các tên phổ biến. Giai đoạn này chọn một tập **bản ghi thật** nhỏ hơn, đủ đa dạng để làm **đầu vào cho bước truy xuất ứng viên/gán nhãn tiếp theo**.

Bài toán được mô tả là chọn tập `S` gồm tối đa `B` đầu vào khác nhau từ tập đầu vào hợp lệ `U`, có xét phân bố ngữ nghĩa và các tín hiệu đặc trưng. Cụm chỉ hỗ trợ phân tầng và phân bổ ngân sách; **cùng cụm không có nghĩa là cùng vật tư**, khác cụm không chứng minh khác vật tư. Tương tự, một bản ghi được chọn không tự tạo ra cặp match/non-match hoặc gold label.

Mục tiêu kỹ thuật:

1. Giảm số query cần đưa sang bước retrieval có kiểm soát ngân sách `B`.
2. Giữ đa dạng tên, thông số nhìn thấy, mã và trusted unit, thay vì chỉ lấy các điểm gần tâm.
3. Giữ identity, scope và đường truy vết về mọi dòng nguồn; không sửa snapshot gốc.
4. Đo mức bao phủ đặc trưng và chi phí tài nguyên để quyết định có thể mở rộng hay không.

## 2. Đầu vào, ràng buộc và đầu ra

### 2.1 Đầu vào

- Snapshot `baseline_snapshot.v1` đã publish: `catalog.sqlite3/records` có `entity_id`, `source_row_id`, `scope_id`, `raw_name`, `trusted_unit_name`, `record_sha256`, `selection_hash`. `scope_id` không được thiếu; `trusted_unit_name` có thể null.
- Hybrid index đã publish phải trỏ về cùng snapshot, cùng matching scope; thư mục `semantic_model` chứa model ONNX local đã pin. Index cũ **không cung cấp vector cho việc chia cụm v2**. Nó còn là đích tùy chọn của retrieval pilot khi `retrieval_queries > 0`.
- Domain policy phải cho phép `identity_matching`; config schema `representative_catalog.v2` ghi rõ seed, ngân sách, số cụm, trọng số và giới hạn mẫu.
- Một `run_id` mới và thư mục output riêng. Dữ liệu nguồn chỉ được đọc; output business nằm dưới `data/` và không đưa vào Git.

Config hiện tại `configs/experiments/representatives_v2.json` đặt `max_records=500000`, `budget=50000`, `cluster_count=256`, `fit_sample_size=null`: mỗi vòng học tâm quét toàn bộ vector hợp lệ theo lô. Run lịch sử `pilot-v2-500k-50k-fixed` dùng `config.json` đã lưu với 64 cụm, học tâm trên mẫu tối đa 8.192 vector. Các tham số hiện tại khác gồm `batch_size=256`, `iterations=10`, `candidate_pool_size=1024`, `evaluation_sample_size=1024`, `retrieval_queries=0`. Cách học toàn bộ cần run ID mới; không resume checkpoint cũ sau thay đổi code/config.

### 2.2 Đầu ra

| Artifact | Vai trò |
| --- | --- |
| `representatives.jsonl` | Danh sách bản ghi thật đã chọn: source/scope ID, tên gốc/chuẩn hóa, trusted unit, cụm, hạng chọn, duplicate count, snapshot/run ID; `label_status=unlabeled`. |
| `lineage.sqlite3` | `sources` giữ mọi identity/hash nguồn; `inputs` giữ đầu vào duy nhất và đặc trưng; `vectors` giữ float32 mới và checksum; `assignments` giữ cụm/khoảng cách; `selected` giữ lựa chọn. |
| `clusters.jsonl` | Quy mô, độ phân tán, quota yêu cầu và số đã chọn của từng cụm không rỗng. |
| `metrics.json` | Số dòng, cache/model batches, coverage proxy, thời gian/throughput, RAM/đĩa lấy mẫu. |
| `config.json`, `manifest.json` | Cấu hình thực thi, trạng thái hoàn tất, binding nguồn/model/code/policy và checksum năm artifact cốt lõi. |
| `checkpoint.json`, `embedding_cache.sqlite3` | Resume và tái sử dụng vector **trong cùng run**; không phải index truy xuất mới. |

Đường dẫn chuẩn là `data/representatives/runs/<run-id>/`. Trong khi chạy dùng hậu tố `.partial`; chỉ publish tên cuối khi hoàn thành. Output chứa dữ liệu business, cần kiểm soát truy cập và không commit.

## 3. Phương pháp xử lý

Luồng dữ liệu tổng quát:

```text
Snapshot bất biến -> preflight -> input duy nhất + lineage
    -> tên chuẩn hóa -> embedding float32 mới -> fit tâm trên toàn bộ vector theo lô -> gán tối đa 256 cụm
    -> quota theo size/dispersion -> chọn bản ghi thật theo đa dạng
    -> coverage proxy -> artifact + checksum -> retrieval/gán nhãn ở giai đoạn sau
```


### 3.1 Preflight và lấy mẫu nguồn

Preflight đối chiếu snapshot/index/policy, đếm bản ghi và scope, kiểm tra scope không null/rỗng, và từ chối `max_records` lớn hơn snapshot. Không gọi model ở bước này. Với giới hạn mẫu, SQL đọc theo `ORDER BY selection_hash, entity_id LIMIT max_records`. Đây là thứ tự xác định để tái lập, **không phải lấy ngẫu nhiên có bảo đảm đại diện thống kê**. Mẫu 500.000 dòng không chứng minh chất lượng trên 1.724.014 dòng chưa lấy.

Mỗi dòng được kiểm tra identity, scope và tên; dòng hợp lệ có `normalized_name = NFC(casefold(raw_name))` sau khi gom khoảng trắng. Khóa đầu vào là SHA-256 của phiên bản chuẩn hóa/biểu diễn, matching scope, `scope_id`, tên chuẩn hóa và trusted unit chuẩn hóa. Hai tên giống nhau **trong cùng scope và cùng unit** gộp thành một input; khác scope hoặc khác unit vẫn là hai input. Bảng `sources` vẫn giữ các dòng nguồn gốc; `duplicate_count` phản ánh số lần lặp của input, không phải nhãn trùng vật tư.

### 3.2 Vector và các đặc trưng song song

Model local `intfloat/multilingual-e5-small`, revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`, backend ONNX AVX2, tạo vector 384 chiều từ **tên đã chuẩn hóa** qua `encode_passages` (prefix `passage: `, giới hạn chuỗi 128 token của model). Vector được kiểm tra shape, finite và norm, chuẩn hóa L2, lưu `float32` cùng SHA-256. Đây không phải đọc vector `i8` từ `semantic.usearch` cũ, cũng không tạo một USEARCH index mới. Cache key gồm model manifest/config và text được encode; một tên có thể dùng chung vector qua nhiều scope/unit trong cùng run, nhưng identity và đặc trưng của từng input vẫn tách biệt. Checkpoint vector theo batch.

Ngoài embedding, mỗi tên có các tín hiệu độc lập:

| Nhóm | Cách tạo | Ý nghĩa khi chọn |
| --- | --- | --- |
| Token | Các token chữ/số, khử trùng trong một tên | Đa dạng từ vựng. |
| Bigram từ | Cặp token liên tiếp | Giữ khác biệt cụm từ/ngữ cảnh. |
| Số | Mẫu số nguyên/thập phân trong tên | Giữ biến thể thông số. |
| Số + đơn vị | Mẫu như `0.5 mm`, `500 ml` với tập unit regex hữu hạn | Giữ khác biệt quy cách nhìn thấy; không phải parser đơn vị đầy đủ. |
| Mã nghi vấn | Token có cả chữ và số, ví dụ `AB-120` | Đa dạng mã/model. |
| Trusted unit | Trường unit nguồn đã được chấp nhận, chuẩn hóa riêng | Đa dạng unit; **không trộn vào text embedding**. |
| Độ đầy đủ/tần suất | Độ dài, số token, `duplicate_count` | Phạt tên quá ngắn/dài; bonus phổ biến có chặn. |

Các đặc trưng regex chỉ là heuristic; một chuỗi giống mã/số không được tự suy ra là thuộc tính đúng về nghiệp vụ.

### 3.3 “Bucket” ở đây là gì?

Ở v2, “bucket” được hiểu là **cụm vector ngữ nghĩa toàn cục (64 trong run lịch sử đã đo, tối đa 256 trong config hiện tại)**, không phải bucket theo doanh nghiệp, unit, mã HS hay lexical bucket của pipeline cũ. Mọi input vẫn giữ `scope_id`, nhưng phép gán cụm **không phân vùng trước theo scope**. Unit/số/mã tác động vào bước chọn đại diện, **không quyết định bucket**. Các cụm là phương tiện phân bổ ngân sách, không phải nhóm đồng nhất vật tư.

Quy trình chia cụm:

1. Với `fit_sample_size=null`, toàn bộ U vector hợp lệ trong phạm vi run đều tham gia học tâm. Chọn tối đa `min(cluster_count,U)` vector khởi tạo bằng rút vị trí có seed, không hoàn lại, trên toàn bộ tập theo thứ tự input key.
2. Lặp 10 vòng: giữ tâm cố định, đọc từng lô tối đa 256 vector, gán theo cosine lớn nhất và cộng dồn tổng vector/số lượng vào từng cụm. Sau khi quét hết U vector mới cập nhật tâm bằng trung bình và chuẩn hóa L2. Cụm rỗng hoặc có trung bình bằng 0 giữ tâm cũ. Đây là **spherical k-means trên toàn bộ vector theo lô**, bộ nhớ không cần chứa toàn bộ ma trận vector. Lưu tâm và số vòng hoàn tất vào checkpoint để tiếp tục sau gián đoạn; vòng dở dang được chạy lại.
3. Sau khi fit, quét **toàn bộ input duy nhất** theo batch 256. Với vector `x` và tâm chuẩn hóa `c_k`: `bucket(x) = argmax_k dot(x, c_k)`; `distance(x) = max(0, 1 - dot(x, c_bucket(x)))`. Lưu assignment trong SQLite.
4. `size_k` là số input gán vào cụm `k`; `dispersion_k` là trung bình khoảng cách tới tâm của cụm. Không sử dụng nhãn gold để điều chỉnh số cụm hoặc tâm.

Quy trình trên mô tả code hiện tại; bảng kết quả ở mục 4 vẫn thuộc run lịch sử học tâm trên mẫu 8.192 vector với K=64. Config có `fit_sample_size` là số nguyên vẫn hỗ trợ cách cũ để kiểm chứng lịch sử. Thay cách học tâm cần chạy và đánh giá lại; sweep K cũ không xác nhận K tối ưu cho cách mới. Một tên/đơn vị khác nhau có thể rơi cùng cụm.

### 3.4 Phân bổ 50.000 suất giữa các cụm

Với cụm không rỗng `k`, trọng số dùng để chia ngân sách là:

`w_k = size_k^0.5 * (0.05 + min(dispersion_k, 1))^1`

Ngân sách hiệu lực `B_effective = min(B, |U|)`, không vượt capacity từng cụm. Nếu `B_effective` ít hơn số cụm, chọn các cụm có trọng số theo rút mẫu có seed, không hoàn lại; một số cụm có thể không được đại diện và sẽ được báo cáo. Nếu `B_effective` đủ, mỗi cụm không rỗng nhận ít nhất một suất. Phần còn lại được chia theo tỷ lệ trọng số, làm tròn có ràng buộc capacity và phá hòa xác định bằng seed/hash. Căn bậc hai của size tránh để cụm lớn chiếm toàn bộ ngân sách; dispersion lớn hơn tăng cơ hội được chọn, nhưng vẫn chỉ là giả định thiết kế, chưa được hiệu chỉnh bằng nhãn.

Quota là **theo cụm**, không phải quota cứng theo scope. Vì vậy việc có 4.483 scope trong đại diện là kết quả quan sát, không phải cam kết phủ mọi scope của snapshot.

### 3.5 Chọn bản ghi thật trong từng cụm

Bước này không dùng tâm trung bình làm output vì tâm không phải bản ghi nguồn. Candidate pool gồm: tối đa `pool_size=max(candidate_pool_size,min(quota,4*candidate_pool_size))` input gần tâm; thêm tối đa từng ấy input theo priority hash nếu cụm lớn hơn pool; thêm tối đa 64 input xa tâm. Khử trùng theo `input_key`. Khi pool cạn mà quota chưa đủ, lấy tiếp input chưa chọn theo khoảng cách tới tâm. Đây là **xấp xỉ có giới hạn candidate pool**, không phải tối ưu toàn cục trên mọi tổ hợp 50.000 phần tử.

- Suất đầu: chọn input có khoảng cách tới tâm nhỏ nhất trong pool, cộng phạt mềm nếu tên quá ngắn (dưới 2 token) **hoặc** quá dài (trên 512 ký tự). Gọi là `medoid_proxy`: không phải medoid chính xác của toàn cụm.
- Các suất tiếp: chọn ứng viên tối đa hóa độ khác biệt nhỏ nhất với những đại diện đã chọn trong **cùng cụm** (greedy max-min), với phá hòa theo hash/seed. Không chọn lại cùng `input_key`.

Với ứng viên `x` và đại diện `s`, độ khác biệt cặp được tính bằng tổng có trọng số:

`D(x,s) = 0.42 * (1 - dot(x,s))/2 + 0.21*J(Tx,Ts) + 0.13*J(Nx,Ns) + 0.08*J(Cx,Cs) + 0.08*J(Gx,Gs) + 0.08*J(Ux,Us)`

Ở đây `J(A,B) = 1 - |A giao B| / |A hop B|` (bằng 0 khi cả hai tập rỗng); `T`: token, `N`: hợp số và số+đơn vị, `C`: mã, `G`: bigram, `U`: tập rỗng hoặc một trusted unit. Sáu trọng số hiện tại được làm tròn thành 0,42 / 0,21 / 0,13 / 0,08 / 0,08 / 0,08, tổng **1,00**. Hàm `_score` cộng trực tiếp theo các giá trị cấu hình. Run lịch sử `pilot-v2-500k-50k-fixed` và thực nghiệm độ nhạy dùng bộ gốc 0,50 / 0,25 / 0,15 / 0,10 / 0,10 / 0,10, tổng 1,20. Bộ làm tròn hiện tại chưa được đo lại chất lượng. Điểm để chọn tiếp là:

`score(x) = min_{s in S_k} D(x,s) - 0.1*max(0, distance(x)-0.8) - 0.1*(I[token_count<2]+I[length>512]) + 0.05*duplicate_count/(duplicate_count+10)`

Các penalty/bonus có tác dụng mềm, không loại cứng outlier hoặc tên ngắn. `duplicate_count` chỉ biểu thị tần suất input trong snapshot; bonus bị chặn, **không suy ra match label**.

### 3.6 Đánh giá proxy và retrieval tùy chọn

Coverage lấy tối đa 1.024 input theo priority hash; so mỗi vector mẫu với **toàn bộ 50.000 đại diện** theo các block, báo p50/p90/p99 khoảng cách cosine tới đại diện gần nhất. Tỷ lệ tín hiệu là giao của tập token/bigram/số/số-unit/mã/unit xuất hiện ở đại diện với tập tín hiệu quan sát trong mẫu. Tập mẫu không được loại đại diện đã chọn, nên p50 gần 0 có thể là **self-overlap**, không phải bằng chứng generalization. Các số này là proxy đa dạng/bao phủ, **không phải precision, recall hoặc độ chính xác gán nhãn**.

Nếu `retrieval_queries > 0`, hệ thống dùng hybrid index toàn cục cũ để thử lookup cho một số đại diện, bỏ self và cặp cùng scope, khử trùng cặp vô hướng rồi chỉ báo aggregate. Run 500k đặt `retrieval_queries=0`; chưa tạo tập cặp ứng viên hay giao diện gán nhãn. Đây cũng là lý do hybrid index vẫn là dependency của preflight/model, nhưng không phải nguồn vector chia cụm.

## 4. Kết quả thực nghiệm 500k → 50k

Run `pilot-v2-500k-50k-fixed` đã được `verify_run()` xác minh manifest, checksum các artifact cốt lõi, config binding và số dòng lineage. Số liệu dưới đây lấy từ `metrics.json`, không lấy từ tên hay ID business.

| Chỉ số | Kết quả |
| --- | ---: |
| Dòng nguồn đọc / input duy nhất / dòng trùng | 500.000 / 491.637 / 8.363 |
| Dòng bị loại / tên dài theo ngưỡng 512 ký tự | 0 / 0 |
| Số cụm không rỗng / cụm không có đại diện | 64 / 0 |
| Ngân sách yêu cầu / đại diện đã chọn | 50.000 / 50.000 |
| Scope có đại diện | 4.483 |
| Embedding mới / tái dùng cache trong run / model batches | 436.722 / 54.915 / 1.921 |
| Cỡ cụm nhỏ nhất / trung vị / lớn nhất | 1.212 / 7.575,5 / 16.422 |
| Thời gian preflight / ingestion / embedding | 37,406 s / 150,843 s / 6.920,375 s |
| Thời gian clustering + assignment / selection / coverage | 125,782 s / 1.752,859 s / 12,312 s |
| Tổng thời gian thực thi | 9.008,078 s ≈ 150,1 phút |
| Peak RSS tiến trình / peak thư mục run (lấy mẫu) | 2.693.640.192 / 2.820.398.782 byte |
| Dung lượng đĩa trống thấp nhất (lấy mẫu) | 33.228.300.288 byte |

Trên mẫu coverage 1.024 input: token 91,43%; bigram 82,87%; số 89,27%; số+đơn vị 97,42%; mã 80,70%; trusted unit 98,96%. Khoảng cách cosine tới đại diện gần nhất p50 ≈ 0,00000012; p90 ≈ 0,0557; p99 ≈ 0,0852. Cả 1.024 dòng đều thuộc các cụm có đại diện. Vì mẫu có thể trùng với tập đã chọn, không diễn giải p50 thấp thành chất lượng matching. Run không chạy retrieval (`status=not_run`).

RAM/đĩa được lấy mẫu tại ranh giới stage và tối đa một lần/giây trong các đoạn có callback; chúng **không phải peak tuyệt đối**, RAM là RSS của process chứ không phải toàn hệ thống. Progress bar hiển thị các mốc `preflight → ingestion → embedding → assignment → selection → coverage → export`; thời gian hiển thị trên bar bắt đầu sau preflight, còn `stages_seconds.preflight` đo preflight riêng.

## 5. Kiểm soát tính đúng đắn và tái lập

- Raw snapshot không bị sửa; các bảng lineage nối `input_key` với identity/hash nguồn. Thiếu tenant scope bị từ chối; tên/đơn vị thiếu được xử lý theo hợp đồng dữ liệu, không mặc định ngầm một scope.
- Seed, config, policy, model manifest và code hash được lưu trong checkpoint/manifest. Resume chỉ hợp lệ khi cùng source, index, policy, config và code; thay code giữa chừng phải dùng run ID mới.
- Mỗi vector có checksum; artifact đầu ra có checksum trong manifest. `verify_run()` đối chiếu status, checksums, config hash và số nguồn/đại diện. Không nên đọc `.partial` như kết quả hoàn tất.
- Progress CLI và lỗi validation không in raw rows, company/invoice identifiers, giá hoặc contact. Dashboard riêng dùng aggregate; danh sách chi tiết phân trang và **che tên/ID theo mặc định**, chỉ hiện khi người dùng bật chế độ xem.
- Không dùng gold held-out để chọn trọng số, ngưỡng, số cụm hay checkpoint. Không có nhãn thì không giả định nhãn từ similarity hoặc tên lặp.

Có thể kiểm chứng lại artifact local bằng:

```powershell
uv run --locked --group semantic python -c "from entity_matching.representatives.pipeline import verify_run; print(verify_run('data/representatives/runs/pilot-v2-500k-50k-fixed'))"
```

## 6. Giới hạn, rủi ro và bước tiếp theo

1. **Phạm vi mẫu:** 50.000 đại diện chỉ chọn từ 500.000 dòng theo hash, chưa phủ toàn bộ 2.224.014 dòng; 4.483 scope quan sát không đồng nghĩa phủ đủ 7.186 scope của toàn snapshot.
2. **Tính đại diện của cụm:** run pilot lịch sử fit 64 tâm trên 8.192 input. Sweep holdout cũ thử nhiều K và K=256 đạt macro coverage cao nhất với cách học trên mẫu. Cấu hình hiện tại học tối đa 256 tâm trên toàn bộ vector hợp lệ theo lô; chưa chạy lại dữ liệu thật để so sánh độ bao phủ hoặc chi phí. Kết quả sweep cũ không xác nhận K tối ưu cho cách mới; không có ràng buộc per-scope/per-unit.
3. **Embedding:** model giới hạn 128 token; chưa đo tỷ lệ tên bị cắt. Unit có mặt trong đặc trưng chọn nhưng không được encode cùng tên. Regex unit/mã/số có tập bao phủ giới hạn.
4. **Đánh giá:** coverage tự chồng mẫu/selected và đo trên tập input đã dùng để build; chưa có kiểm tra holdout ngoài mẫu hoặc đánh giá người gán nhãn. Không có gold để tuyên bố recall/precision.
5. **Chi phí:** embedding và selection chiếm phần lớn thời gian. Ngoại suy tuyến tính sang full data chỉ là dự đoán, chưa bao gồm thay đổi cache, SQLite, pool và tài nguyên. Cache hiện không chia sẻ giữa run.
6. **Bước nghiệp vụ kế tiếp:** từ các đại diện đã xác minh, truy xuất ứng viên **xuyên scope** bằng index retrieval, lưu evidence/cặp với lineage, sau đó để người có thẩm quyền gán nhãn; chỉ các quyết định đã phê duyệt mới có thể thành bộ đánh giá. Không tự biến cluster/similarity thành gold.

## 7. Vị trí triển khai

| Thành phần | Mã nguồn |
| --- | --- |
| Config/hợp đồng | `src/entity_matching/representatives/contracts.py`, `configs/experiments/representatives_v2.json` |
| Nạp nguồn, chuẩn hóa, đặc trưng, encode/cache | `src/entity_matching/representatives/inputs.py` |
| Fit/gán cụm, phân quota, chọn greedy, coverage | `src/entity_matching/representatives/selection.py` |
| Preflight, checkpoint, export, verify | `src/entity_matching/representatives/pipeline.py` |
| Telemetry và CLI | `src/entity_matching/representatives/telemetry.py`, `src/entity_matching/representatives/commands.py` |
| Dashboard chỉ đọc | `src/entity_matching/representatives/dashboard.py`, `ui/representatives.html` |

Báo cáo ghi số liệu run pilot lịch sử **64 cụm** và sweep holdout nhiều giá trị K, trong đó **K=256 đạt macro coverage cao nhất**. Cấu hình demo hiện tại là **256 cụm**; cần tạo run ID mới và verify artifact nếu muốn phát hành danh mục được dựng theo cấu hình mới.


## 8. Chạy lại từ index đến đại diện

Chạy từng bước tại root repo trong PowerShell. Snapshot và model local đã chuẩn bị; giữ nguyên dữ liệu nguồn. Cài dependency một lần:

```powershell
uv sync --locked --group semantic
```

**Bước 1 — Index (chỉ khi chưa có index hợp lệ).** Dùng tên output mới, không ghi đè index đã publish:

```powershell
uv run --locked --group semantic emlab build-hybrid-index `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --model-dir models/multilingual-e5-small-avx2 `
  --output data/indexes/catalog_hybrid_v1_128_new `
  --config configs/experiments/catalog_hybrid_index_v1.json
```

**Bước 2 — Kiểm tra index.** Nếu bỏ qua bước 1, đổi đường dẫn thành `data/indexes/catalog_hybrid_v1`. Dùng cùng đường dẫn này ở bước 3–4:

```powershell
uv run --locked --group semantic emlab inspect-hybrid-index `
  --index-dir data/indexes/catalog_hybrid_v1_128_new
```

**Bước 3 — Preflight nguồn và cấu hình:**

```powershell
uv run --locked --group semantic emlab preflight-representatives `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --index-dir data/indexes/catalog_hybrid_v1_128_new `
  --config configs/experiments/representatives_v2.json
```

**Bước 4 — Chia cụm và chọn đại diện:**

```powershell
uv run --locked --group semantic emlab build-representatives `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --index-dir data/indexes/catalog_hybrid_v1_128_new `
  --config configs/experiments/representatives_v2.json `
  --run-id pilot-v2-500k-50k-k256-fullfit
```

`build-representatives` học tối đa 256 tâm trên toàn bộ vector hợp lệ theo lô, gán cụm rồi chọn tối đa 50.000 đại diện từ tối đa 500.000 dòng; không có lệnh chia cụm riêng. Đổi run ID nếu đã tồn tại; chỉ dùng `--resume` cho run mới có cùng code/config. Tiến độ `clustering` hiển thị U × 10 lượt vector; `metrics.json.clustering` ghi phương pháp và số vector tham gia học tâm.
