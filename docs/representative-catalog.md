# Representative catalog v2 — operator guide

Current implementation: [detailed Vietnamese specification](representative-version-current.md). The old i8 index is **not** the clustering vector source in v2; the local pinned model freshly encodes normalized names to float32. The old global hybrid index remains the optional retrieval target. No paid service calls and no inferred identity labels.

```powershell
uv sync --locked --group semantic
uv run --locked --group semantic emlab preflight-representatives `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --index-dir data/indexes/catalog_hybrid_v1 `
  --config configs/experiments/representatives_v2.json
uv run --locked --group semantic emlab build-representatives `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --index-dir data/indexes/catalog_hybrid_v1 `
  --config configs/experiments/representatives_v2.json `
  --run-id new-v2-run
```

The sample config caps input at 500,000 rows and disables retrieval by default. Use a new run ID each time. Resume an interrupted `<run-id>.partial` with identical source, index, config, policy and code by adding `--resume`. Inspect `data/representatives/runs/<run-id>/manifest.json`, `metrics.json`, `representatives.jsonl`, `clusters.jsonl` and `lineage.sqlite3` only after a completed run. Never commit business artifacts. This 50,000-representative target is a proposed bounded build configuration, not a completed run. Fresh encoding and greedy selection may be expensive; measure time, RAM and disk on intermediate caps before running 500,000 rows. Do not remove `max_records` until resource usage and feature coverage have been evaluated.

The [v1 pilot report](representative-pilot-report.md) used quantized vectors from the old index; it must **not** be cited as validation of the v2 vector path.
The [v2 pilot report](representative-v2-pilot-report.md) records a bounded 64-row fresh-vector smoke test, not full-catalog quality validation.

Build progress is rendered live on stderr (stage, completed/total, elapsed, process RAM, run-directory disk and free disk); stdout remains the final JSON. Non-interactive runs log stage transitions. `metrics.json` records sampled `peak_ram_bytes` (process RSS), `resources.peak_run_disk_bytes` (partial run directory including SQLite WAL) and `resources.minimum_free_disk_bytes`. Samples are taken at most once per second during batches and at stage boundaries; these are sampled peaks, not continuous system-wide high-water marks. Preflight runs before sampling starts.

## Representative-only dashboard

Run `uv run --locked emlab serve-representatives --runs-dir data/representatives/runs --port 8788` and open `http://127.0.0.1:8788`. This separate localhost server exposes completed-run charts and a read-only, 25-row paginated representative table; source names, scope and source IDs stay masked until explicitly revealed. Filter by cluster or search normalized names after reveal. No vectors or Data Explorer routes are exposed. Select a run in the dropdown. The dashboard does not evaluate match labels.
