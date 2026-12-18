# Representative catalog v2

The branch exposes one operational flow: preflight an immutable catalog snapshot and local model, then build and verify a representative catalog. There is no labeling, candidate-pair generation, retrieval pilot or dashboard in this flow.

## Inputs

- A complete `baseline_snapshot.v1` directory with `catalog.sqlite3` and `query_selection.jsonl`.
- A published local hybrid-index directory containing the pinned ONNX model under `semantic_model`; the index is used only for source/model binding and model verification.
- `configs/domains/material_goods.json` and `configs/experiments/representatives_v2.json`.

## Processing

1. Validate snapshot and index manifests, checksums, scope and model binding without writing to the source.
2. Normalize names and trusted units while preserving every source identity and scope in lineage.
3. Encode unique normalized names with the pinned local model and store checksummed float32 vectors.
4. Fit spherical k-means in bounded batches, assign every input to a cluster, and measure coverage.
5. Allocate the configured budget across non-empty clusters and select real source rows using the configured diversity signals.
6. Publish the run atomically with lineage, cluster counts, metrics and checksums.

A cluster is a budget and diversity aid. It is not a match label or a verified category assignment.

## Commands

```powershell
uv run --locked --group semantic emlab preflight-representatives `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --index-dir data/indexes/catalog_hybrid_v1

uv run --locked --group semantic emlab build-representatives `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --index-dir data/indexes/catalog_hybrid_v1 `
  --run-id representative-v2

uv run --locked --group semantic emlab verify-representatives `
  data/representatives/runs/representative-v2
```

Completed runs contain `representatives.jsonl`, `clusters.jsonl`,
`lineage.sqlite3`, `config.json`, `metrics.json` and `manifest.json`. Keep business
artifacts outside Git.
