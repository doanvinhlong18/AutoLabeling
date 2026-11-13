# Bản đồ thư mục dữ liệu và output

Các đường dẫn dưới đây tính từ gốc repository. `data/`, `artifacts/` và
`models/` và `raw_data/` đều bị Git ignore: chuyển nhánh Git **không** chuyển, xóa hay tách
nội dung của các thư mục này. `<run-id>` là tên riêng của mỗi lần chạy.

| Thư mục | Lưu gì / để làm gì | Nhánh sử dụng |
| --- | --- | --- |
| `raw_data/20261019T111505Z_df67065c/` | Input thô, bất biến; dùng để tạo baseline. Không ghi output vào đây. | `longdv` và `experiment/cluster-aware-pair-generation` khi cần build lại baseline |
| `data/baseline/real_catalog_v0_published/` | Snapshot catalog đã publish; input cho hybrid index và các lần ghép cặp. Có cả candidate pairs baseline trong snapshot, **không** phải output của cluster experiment. | Dùng chung: `longdv`, `experiment/cluster-aware-pair-generation` |
| `data/baseline/real_catalog_v0.partial/` | Dữ liệu/checkpoint của baseline chưa publish; không dùng thay snapshot published. | Baseline build trên `longdv` (có sẵn trên ổ đĩa, không theo nhánh Git) |
| `models/multilingual-e5-small-avx2/` | Model semantic đã chuẩn bị; input cho index/retrieval. | Dùng chung: `longdv`, `experiment/cluster-aware-pair-generation` |
| `data/indexes/catalog_hybrid_v1/` | Hybrid index của catalog; input cho các lệnh sinh candidate pairs. Thư mục `semantic_model/` bên trong gắn với model đã dùng. | Dùng chung: `longdv`, `experiment/cluster-aware-pair-generation` |
| `data/experiments/catalog_hybrid_bucketed_v2/<run-id>/` | Output mặc định của `build-hybrid-candidates` với config bucketed v2 trên `longdv`; chứa candidate pairs và pair bundles. | `longdv` |
| `data/experiments/catalog_hybrid_semantic_v1/<run-id>/` | Output của `build-hybrid-candidates` với config hybrid v1 (không bucketed). | `longdv` |
| `data/experiments/cluster_feasibility_v1/<run-id>/` | Báo cáo/nghiên cứu khả thi cluster, không phải bộ cặp đã ghép. Hiện có các run `sample-20261112-a` và `sample-20261112-probes8`. | `experiment/cluster-aware-pair-generation` |
| `data/experiments/cluster_candidates_v1/<run-id>/` | Output **mặc định** của `build-cluster-candidates`: `clusters/<cluster-id>.usearch` là index riêng từng cluster; cùng run có `candidate_pairs.jsonl`, `pair_bundles.jsonl`, retrieval và metrics. Index được tạo trong `<run-id>.partial/` rồi publish cùng run, không nằm trong `data/indexes/`. Chưa có run trong thư mục này lúc lập tài liệu. | `experiment/cluster-aware-pair-generation` |
| `artifacts/` | Các run, log, báo cáo thử nghiệm và output tùy chọn; không mặc định là output của mọi pipeline. Runbook raw-to-pairs hướng dẫn đặt root mới ở đây vì `build-baseline` từ chối output trong `data/`. | Có thể dùng trên cả hai nhánh; phải đặt tên root riêng |
| `artifacts/codex-cluster-aware-20261113/` | Thư mục rỗng dành riêng cho audit/log nếu cần; **không phải nơi lưu index hay candidate pairs của pipeline cluster**. Lệnh cluster không tự động ghi vào đây. | Dự kiến cho `experiment/cluster-aware-pair-generation` |

Với output ghép cặp, thư mục `<run-id>.partial/` là run chưa hoàn tất;
`<run-id>/` là run đã publish. Không dùng lại run ID hoặc ghi đè run có sẵn.
Index cluster và candidate pairs nằm cùng một run trong `data/experiments/cluster_candidates_v1/` theo mặc định. Chỉ đổi vị trí bằng `--experiments-root` khi chủ động chọn root output khác.
