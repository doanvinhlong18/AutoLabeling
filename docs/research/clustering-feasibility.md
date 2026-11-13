# Cluster feasibility: first sampled run

The study runs on `experiment/cluster-aware-pair-generation` only; no baseline
benchmark or comparison was made. The input is the published snapshot with
2,224,014 rows, 7,186 scopes and the existing 384-dimensional cosine/i8
USEARCH index. The stored vectors can be read with `Index.get(rowid)`; they
are **quantized index vectors**, not the original float32 passage embeddings.
The input snapshot and index were verified without modification.

The first actual run used the versioned `cluster_feasibility.v1` configuration:
8,192 randomly sampled stable rowids (seed 20261112), 64 clusters,
5 centroid iterations and 2 centroid probes. Metrics are under
`data/experiments/cluster_feasibility_v1/sample-20261112-a/metrics.json`
(ignored by Git). Measured sample cluster sizes: min 5, median 127, mean 128,
p95 223.2, max 348, empty 0. Vector load: 282 ms; training: 265 ms;
boundary checks: 27,875 ms; total within the measured study region: 28,906 ms.

Among **311** sampled neighbors found by querying the existing full index,
246 (79.1%) had a primary centroid in one of the query's two probed
centroids. The other global hits were outside the sampled IDs and were not
counted. This is a biased and small boundary proxy, **not matching recall**;
there is no gold label use. These figures are specific to this one sample;
no full-catalog assignment, pair generation, resource profiling, or handoff
export was run.

A second run on the same sample and centroids with eight centroid probes is at
`data/experiments/cluster_feasibility_v1/sample-20261112-probes8/metrics.json`.
It covered 297/311 sampled neighbors (95.5%). This is still a biased proxy, not
quality or full-catalog recall. Both runs used quantized passage vectors and
excluded neighbors whose rowid was outside the sample.

**Decision:** implement eight-probe local-index generation as an opt-in
experiment, not a validated improvement or IVF index. The 200K-per-cluster
resource cap and explicit `target_unmet` status prevent forced completion.
Do not claim speedup over the untouched `master`.

To reproduce, from repo root:

```powershell
uv run --locked --group semantic emlab study-cluster-feasibility `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --index-dir data/indexes/catalog_hybrid_v1 `
  --output data/experiments/cluster_feasibility_v1/<new-run-id>
```
