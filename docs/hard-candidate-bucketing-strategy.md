# Chiến lược chia bucket để tạo candidate pairs đủ khó

**Trạng thái:** thiết kế cho phase candidate generation trước gán nhãn.

Tài liệu này mô tả cách lấy mẫu khoảng 100.000 cặp từ kết quả hybrid retrieval
để gửi sang LLM/agent gán nhãn. Bucket chỉ biểu diễn **cách cặp được chọn** và
mức độ khó dự kiến; bucket không phải nhãn MATCH, NON_MATCH hoặc UNKNOWN.

## Mục tiêu

- Giữ hybrid index dùng lại được; chỉ scale số query và candidate pool.
- Không xuất thẳng 100.000 top-RRF pairs đầu tiên vì chúng dễ bị exact/easy
  pairs chiếm phần lớn.
- Tạo tập pair đa dạng về độ giống lexical, semantic, chữ số, model, quy cách,
  đơn vị và mức đồng thuận giữa các retrieval channel.
- Giữ một phần pair dễ để kiểm soát pipeline và chất lượng agent, nhưng dành
  phần lớn ngân sách cho pair khó hoặc bất đồng.
- Giữ nguyên handoff `candidate_pair.v1` và `pair_bundle.v1`, với
  `label=null`, `label_status="unlabeled"`.

## Không thuộc phạm vi

- Không suy luận MATCH/NON_MATCH từ bucket hoặc feature.
- Không tự gán nhãn exact-signature pair.
- Không sửa pipeline LLM/agent gán nhãn.
- Không dùng held-out label để chọn bucket, rule hoặc threshold.
- Không in raw name, scope ID hoặc raw row trong CLI/error/report aggregate.

## Vấn đề của cách lấy top-k trực tiếp

Luồng hiện tại có dạng:

```text
query
  → BM25 giữ dấu
  → BM25 bỏ dấu
  → semantic ANN
  → RRF
  → top-50
  → dedupe
  → dừng khi đủ minimum_unique_pairs
```

RRF phù hợp để đưa ứng viên liên quan lên cao, nhưng không bảo đảm tập pair cuối
đủ khó. Top đầu thường bị chi phối bởi:

- tên giống hệt hoặc gần giống hệt;
- cùng model, dung tích và đơn vị;
- nhiều record thuộc cùng một exact-name cluster;
- các negative quá rõ do khác nhiều token hoặc thông số;
- một số query phổ biến sinh quá nhiều pair gần như lặp lại.

Điều kiện `minimum_unique_pairs=100000` chỉ kiểm soát số lượng. Nó không kiểm
soát 100.000 pair gồm những loại độ khó nào.

## Luồng mục tiêu

```text
hybrid index dùng lại
        │
        ▼
query selection đa dạng
        │
        ▼
retrieval rộng từ 3 channel
        │
        ▼
raw candidate pool 300k–500k
        │
        ▼
tính feature quan sát được
        │
        ▼
gán selection bucket theo precedence
        │
        ▼
quota + diversity cap + dedupe A↔B
        │
        ▼
100k candidate pairs unlabeled
        │
        ├── candidate_pair.v1
        ├── pair_bundle.v1
        └── pair_selection.jsonl (sidecar audit)
        │
        ▼
LLM/agent gán nhãn ở phase sau
```

## Hai tầng target

Không dùng cùng một target cho retrieval và output cuối:

| Target | Mặc định đề xuất | Vai trò |
|---|---:|---|
| `raw_candidate_target` | 400.000 | Pool rộng để sampler có quyền lựa chọn |
| `selected_pair_target` | 100.000 | Số pair handoff sang phase gán nhãn |

Raw pool có thể nằm trong khoảng 300.000–500.000 tùy khả năng lấp đầy bucket.
Nếu raw pool chỉ có đúng 100.000 pair thì sampler gần như không thể loại pair dễ
hoặc giới hạn cluster mà vẫn đạt output target.

## Retrieval rộng

Giá trị khởi đầu:

```text
per_channel_k = 150
raw_output_k = 250
max_queries = 8217
query_batch_size = 100
```

Mỗi query lấy union trước khi selection:

- BM25 giữ dấu;
- BM25 bỏ dấu;
- semantic ANN;
- rank và score của từng channel;
- RRF rank dùng như một feature, không phải điều kiện duy nhất để xuất pair.

Tiếp tục loại self-pair và same-company pair tại retrieval, selection và
validator.

## Feature dùng để chia bucket

Feature chỉ được tính từ dữ liệu quan sát và retrieval provenance:

### Lexical

- `normalized_name_exact`
- `token_jaccard`
- `character_similarity`
- `shared_token_count`
- `name_length_ratio`
- `accent_preserving_rank`
- `accent_folded_rank`

### Semantic và fusion

- `semantic_rank`
- `semantic_distance`
- `channel_count`
- `rrf_rank`
- `rrf_score`
- `channel_rank_gap`

### Thuộc tính biểu diễn

- `same_numeric_signature`
- `numeric_conflict`
- `same_unit`
- `unit_conflict`
- `model_token_overlap`
- `model_token_conflict`
- `unit_missing`
- `numeric_missing`

### Diversity và cluster

- `query_name_frequency`
- `exact_signature_cluster_size`
- `query_selected_degree`
- `candidate_selected_degree`
- `company_pair_selected_count`

Các feature như `numeric_conflict` hoặc `model_token_conflict` chỉ là tín hiệu
chọn mẫu. Chúng không được chuyển thẳng thành nhãn NON_MATCH.

## Bucket target cho 100k pairs

| Bucket | Target | Tỷ lệ | Mục đích |
|---|---:|---:|---|
| `exact_signature_control` | 5.000 | 5% | Pair dễ để kiểm soát pipeline/agent |
| `hybrid_consensus_nonexact` | 15.000 | 15% | Nhiều channel đồng thuận nhưng tên không exact |
| `semantic_bridge` | 25.000 | 25% | Semantic gần nhưng lexical overlap thấp |
| `lexical_collision` | 25.000 | 25% | Tên rất giống nhưng có tín hiệu xung đột |
| `channel_disagreement` | 15.000 | 15% | Các retrieval channel bất đồng mạnh |
| `mid_rank_boundary` | 10.000 | 10% | Pair ở vùng giữa/tail có liên quan |
| `coverage_control` | 5.000 | 5% | Mẫu tự nhiên và các nhóm thiếu dữ liệu |
| **Tổng** | **100.000** | **100%** | |

Các target là cấu hình versioned, không phải hằng số khoa học. Sau mỗi vòng gán
nhãn có thể điều chỉnh bằng thống kê aggregate theo bucket, nhưng không dùng
held-out gold để tối ưu sampling policy.

## Định nghĩa bucket

### 1. `exact_signature_control`

Pair có biểu diễn gần như trùng hoàn toàn:

```text
normalized_name_exact = true
same_numeric_signature = true
unit_conflict = false
model_token_conflict = false
```

Bucket này chỉ chiếm 5%. Không loại toàn bộ exact pair vì chúng cần cho kiểm tra
pipeline, agent và phân phối tự nhiên. Tuy nhiên không sinh toàn bộ tổ hợp trong
một cluster lớn.

### 2. `hybrid_consensus_nonexact`

Pair được ít nhất hai channel tìm thấy nhưng tên không exact:

```text
normalized_name_exact = false
channel_count >= 2
0.40 <= token_jaccard < 0.80
không có conflict mạnh đã đưa pair vào lexical_collision
```

Bucket này thu thập cách viết khác nhau nhưng vẫn có nhiều tín hiệu truy hồi
đồng thuận.

### 3. `semantic_bridge`

Pair semantic rank cao nhưng lexical overlap thấp:

```text
semantic_rank <= 30
token_jaccard < 0.50
```

Ưu tiên mạnh hơn nếu:

```text
semantic_rank <= 20
accent_preserving_rank is null hoặc > 100
accent_folded_rank is null hoặc > 100
```

Bucket có thể chứa viết tắt, đảo thứ tự từ, tên thương mại, mô tả khác ngôn ngữ,
đơn vị biểu diễn khác hoặc semantic false positive. Agent quyết định nhãn sau.

### 4. `lexical_collision`

Pair có bề mặt rất giống nhưng có ít nhất một tín hiệu xung đột:

```text
token_jaccard >= 0.75 hoặc character_similarity >= 0.85
```

và một trong:

```text
numeric_conflict = true
model_token_conflict = true
unit_conflict = true
```

Khi extraction hỗ trợ thêm thuộc tính, có thể bổ sung conflict về variant,
pack count, dimensions hoặc technical grade. Bucket không mặc định là
NON_MATCH; đây chỉ là nhóm collision đáng gửi agent.

### 5. `channel_disagreement`

Pair có chênh lệch rank lớn giữa các channel, ví dụ:

```text
semantic_rank <= 20
min(BM25 ranks) is null hoặc > 100
```

hoặc:

```text
min(BM25 ranks) <= 20
semantic_rank is null hoặc > 100
```

Bucket này giúp bắt lỗi token trùng ngẫu nhiên, tên chung chung, mất dấu/OCR,
model code bị semantic bỏ qua hoặc semantic association không đủ định danh.

### 6. `mid_rank_boundary`

Pair không nằm ở top đầu nhưng vẫn đủ liên quan để retrieval giữ lại:

```text
30 <= rrf_rank <= 150
```

hoặc rank của ít nhất một channel nằm trong khoảng 30–100. Lấy mẫu có seed theo
rank band để kết quả deterministic:

```text
1–10, 11–30, 31–60, 61–100, 101–200
```

Ưu tiên band 31–100. Top 1–5 thường quá rõ, còn tail vô hạn dễ trở thành random
negative không có giá trị.

### 7. `coverage_control`

Giữ một phần nhỏ dữ liệu đại diện và ca thiếu thông tin:

- query không có chữ số;
- thiếu hoặc không tin cậy unit;
- tên rất ngắn hoặc rất dài;
- model-like token chiếm phần lớn tên;
- query/company ít xuất hiện;
- pair được lấy theo phân phối retrieval tự nhiên.

Bucket này ngăn tập cuối chỉ gồm hard cases nhân tạo và cung cấp control để phân
tích output của agent.

## Precedence để bucket loại trừ nhau

Một pair có thể thỏa nhiều điều kiện. Gán bucket theo thứ tự cố định:

```text
1. exact_signature_control
2. lexical_collision
3. semantic_bridge
4. channel_disagreement
5. hybrid_consensus_nonexact
6. mid_rank_boundary
7. coverage_control
```

Ví dụ pair tên giống mạnh nhưng khác dung tích phải vào `lexical_collision`,
không được tính là consensus. Precedence là thành phần của config fingerprint;
đổi thứ tự phải tạo config version mới.

## Query selection đa dạng

Không chỉ đọc các query đầu tiên rồi dừng. Chọn query theo round-robin hoặc
deterministic strata dựa trên:

- company/scope;
- có hoặc không có chữ số;
- unit đầy đủ, thiếu hoặc không tin cậy;
- name length bucket;
- exact-name/signature cluster size;
- model-like token presence;
- semantic text completeness;
- query phổ biến và query hiếm.

Không mặc định thiếu field là một nhãn. Đây chỉ là cách bảo đảm pool có độ phủ.

## Diversity cap

Giá trị khởi đầu:

```text
max_selected_pairs_per_query = 30
max_selected_pairs_per_record = 10
max_pairs_per_exact_cluster = 50
max_pairs_per_company_pair = 200
```

Với exact cluster lớn:

- chỉ giữ tối đa một record đại diện mỗi company trong một vòng lấy mẫu;
- không sinh toàn bộ `n × (n - 1) / 2` pair;
- chọn deterministic cross-company edges;
- giới hạn degree mỗi record;
- dùng seed và sort key đã khóa để fresh/resume cho cùng output.

Không dedupe theo normalized name vì hai record cùng tên vẫn có thể là hai SKU
khác nhau. Chỉ dedupe unordered record pair và áp dụng cluster cap sau đó.

## Selection algorithm

```text
for query in locked_query_selection:
    retrieve broad candidates from all channels
    filter self and same-company

    for candidate in channel union:
        pair_key = canonical_unordered_pair(query, candidate)
        skip if pair_key already seen

        features = compute_observed_features(query, candidate, provenance)
        bucket = assign_bucket(features, precedence)

        if bucket quota is full:
            continue
        if any diversity cap would be exceeded:
            continue

        accept pair into bucket reservoir
        update pair, record, cluster and company-pair counters

    checkpoint after each query batch

    if all bucket targets are filled:
        stop after the current batch
```

Nếu cần bảo đảm không phụ thuộc thứ tự query quá mạnh, mỗi bucket có thể dùng
deterministic priority/reservoir key thay vì nhận pair đầu tiên. Priority key phải
được tính từ config SHA, pair key và seed; không dùng random state không checkpoint.

## Điều kiện dừng

Không dừng chỉ vì tổng unique pair đạt 100.000. Chỉ complete khi mọi bucket đạt
target hoặc một policy bù quota được kích hoạt rõ ràng.

Ví dụ trạng thái chưa đủ:

```json
{
  "selected_pairs": 100000,
  "bucket_shortfalls": {
    "semantic_bridge": 3420,
    "channel_disagreement": 610
  },
  "status": "target_not_met"
}
```

Không publish complete handoff nếu còn shortfall và config không cho phép bù.

Nếu cho phép bù, config phải ghi:

- bucket nguồn và bucket nhận;
- thứ tự bù;
- số lượng tối đa được bù;
- summary trước/sau bù;
- lý do kết thúc do hết query budget.

## Pause/resume và tính lặp lại

Checkpoint cần lưu aggregate, không lưu raw names trong log:

```text
completed_queries
raw_unique_pairs_seen
selected_pairs
selected_by_bucket
rejected_by_cap
bucket_shortfalls
selection_seed
config_sha256
source/index manifest SHA
```

Fresh build và pause/resume phải tạo cùng pair keys, bucket assignment và thứ tự
output. Thay config, source snapshot, hybrid index hoặc code fingerprint phải từ
chối resume.

## Handoff và sidecar

Output chính giữ nguyên:

- `candidate_pairs.jsonl` theo `candidate_pair.v1`;
- `pair_bundles.jsonl` theo `pair_bundle.v1`;
- `label=null`;
- `label_status="unlabeled"`;
- retrieval method vẫn là `bm25_dual_channel_semantic_rrf`.

Không thêm bucket vào schema gán nhãn nếu chưa version contract. Lưu selection
metadata trong sidecar `pair_selection.jsonl`, liên kết bằng stable pair key:

```json
{
  "pair_key": "sha256:...",
  "bucket": "lexical_collision",
  "feature_version": "candidate_hardness_features.v1",
  "token_jaccard_band": "ge_0_75",
  "numeric_relation": "conflict",
  "channel_presence": [
    "accent_preserving",
    "accent_folded",
    "semantic"
  ],
  "rrf_rank_band": "1_10"
}
```

Sidecar không cần chứa raw name, scope ID hoặc company ID. Nó dùng để audit,
thống kê nhãn theo bucket và điều chỉnh quota ở vòng sau.

## Config đề xuất

```json
{
  "schema_version": "catalog_hard_candidate_sampling.v1",
  "raw_candidate_target": 400000,
  "selected_pair_target": 100000,
  "max_queries": 8217,
  "query_batch_size": 100,
  "per_channel_k": 150,
  "raw_output_k": 250,
  "selection_seed": 20261111,
  "bucket_precedence": [
    "exact_signature_control",
    "lexical_collision",
    "semantic_bridge",
    "channel_disagreement",
    "hybrid_consensus_nonexact",
    "mid_rank_boundary",
    "coverage_control"
  ],
  "bucket_targets": {
    "exact_signature_control": 5000,
    "hybrid_consensus_nonexact": 15000,
    "semantic_bridge": 25000,
    "lexical_collision": 25000,
    "channel_disagreement": 15000,
    "mid_rank_boundary": 10000,
    "coverage_control": 5000
  },
  "caps": {
    "pairs_per_query": 30,
    "pairs_per_record": 10,
    "pairs_per_exact_cluster": 50,
    "pairs_per_company_pair": 200
  },
  "allow_bucket_backfill": false
}
```

## Kiểm thử bắt buộc

Dùng fabricated catalog, không dùng business data trong test:

- exact cluster lớn không vượt cap;
- semantic-only pair vào `semantic_bridge`;
- tên gần giống nhưng khác model/number vào `lexical_collision`;
- channel rank bất đồng vào `channel_disagreement`;
- precedence tạo đúng một bucket cho mỗi pair;
- self/same-company bị loại trước selection;
- A→B/B→A chỉ xuất một pair;
- không complete nếu tổng đủ 100k nhưng bucket còn shortfall;
- pause/resume bằng fresh build về pair keys và bucket counts;
- output chính validate bằng `CandidatePair` và `PairBundle`;
- sidecar không chứa raw name, company/scope ID hoặc raw row.

## Tiêu chí nghiệm thu

- Tạo đúng 100.000 pair khi mọi bucket đạt target.
- Exact-signature pair không vượt quota/cap.
- Summary báo số seen, selected và rejected theo bucket/cap.
- Không suy luận hoặc ghi nhãn trong candidate phase.
- Handoff vẫn tương thích nguyên trạng với LLM/agent labeling phase.
- Chỉ cần đổi target/quota/max query để scale số pair; không rebuild hybrid index.


## Trạng thái triển khai v2

V2 dùng lại hybrid index, xây `candidate_pool.sqlite3` checkpoint rồi chọn hard-first
bằng 7 quota và 4 diversity caps. `pair_selection.jsonl` chỉ bổ sung metadata sampling;
`candidate_pair.v1`/`pair_bundle.v1` và phase LLM/agent giữ nguyên. Xem runbook
`semantic-retrieval-plan.md` để chạy thủ công và xử lý quota shortfall.

Lưu ý khi áp dụng config 100k: cap 10 pair/record trong thiết kế ban đầu không khả thi
với 6.597 query hợp lệ sau giới hạn 20 query/company (trần 65.970 pair).
Config thực thi dùng cap 20 pair/record; preflight từ chối config có trần
lý thuyết thấp hơn target trước khi chạy retrieval.
