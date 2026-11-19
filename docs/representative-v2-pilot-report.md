# Representative catalog v2: bounded pilot (2026-11-18)

Run `pilot-v2-verified-64` completed with `representative_catalog.v2`. `verify_run()` checked the manifest, five artifact checksums, config binding and lineage counts. Business artifacts remain under ignored `data/representatives/runs/`.

| Measure | Observed |
| --- | ---: |
| Published source catalog / scopes | 2,224,014 / 7,186 |
| Sampled rows / unique inputs / rejected | 64 / 64 / 0 |
| Fresh normalized-name float32 embeddings / cache hits | 64 / 0 |
| Model batches / paid API calls | 1 / 0 |
| Nonempty / unrepresented clusters | 4 / 0 |
| Requested / selected representatives / represented scopes | 16 / 16 / 16 |
| Fixed coverage sample | 32 |
| Nearest-global cosine distance p50 / p90 / p99 | 0.0970 / 0.1204 / 0.1330 |
| Token / bigram / number coverage | 38.55% / 34.59% / 62.50% |
| Number-unit / code / trusted-unit coverage | 22.22% / 31.58% / 66.67% |
| Global retrieval queries / unique pairs / touched records | 2 / 10 / 12 |
| Preflight / ingestion / fresh embedding | 35.469s / 2.875s / 11.125s |
| Clustering / selection / coverage / retrieval | 0.031s / 0.172s / 0.016s / 2.875s |
| Total wall time / peak RSS | 52.672s / not measured |

The local pilot capped `max_records=64`, `budget=16`, `cluster_count=4`, `fit_sample_size=32`, `evaluation_sample_size=32`, `retrieval_queries=2`, `retrieval_top_k=5`. The pinned local `intfloat/multilingual-e5-small` ONNX model has 384 dimensions and a 128-token sequence limit. The old i8 global index was used only for optional retrieval and source/model preflight, not as the clustering vector source. No held-out labels were used.

These distances and signal coverage are feature-space proxies, **not** matching accuracy or candidate recall. This small sample cannot establish full-catalog memory, runtime, truncation frequency, duplicate behavior, budget allocation quality or cache savings. Validate progressively larger bounded samples and labeled downstream retrieval before removing the cap or claiming production readiness.
