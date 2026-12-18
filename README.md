# Representative Catalog Pipeline

This branch contains one pipeline: read an immutable catalog snapshot, normalize
material names, create fresh local embeddings, cluster the inputs, allocate a
diversity budget, and export real source records as a representative catalog.

Clusters and similarity are selection signals. They do not create match labels or
replace an approved category decision. The source snapshot is read-only and every
selected row keeps its source identity, tenant scope and lineage.

## Run

Install Python 3.11+ and `uv`, then install the semantic dependency group:

```powershell
uv sync --locked --group semantic
```

Validate the snapshot, model and configuration:

```powershell
uv run --locked --group semantic emlab preflight-representatives `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --index-dir data/indexes/catalog_hybrid_v1 `
  --config configs/experiments/representatives_v2.json
```

Build the representative catalog:

```powershell
uv run --locked --group semantic emlab build-representatives `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --index-dir data/indexes/catalog_hybrid_v1 `
  --config configs/experiments/representatives_v2.json `
  --run-id representative-v2
```

Verify a completed run:

```powershell
uv run --locked --group semantic emlab verify-representatives `
  data/representatives/runs/representative-v2
```

The output directory contains `representatives.jsonl`, `clusters.jsonl`,
`lineage.sqlite3`, `metrics.json`, `config.json` and `manifest.json`. Business
artifacts stay local and must not be committed.

Focused tests:

```powershell
.venv\\Scripts\\python.exe -m pytest tests/test_representatives.py
```
