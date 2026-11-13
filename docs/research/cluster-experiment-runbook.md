# Cluster candidate experiment

`build-cluster-candidates` requires the `experiment/cluster-aware-pair-generation` branch and is an explicit, isolated experiment: it never
changes the existing hybrid or bucketed commands. It partitions the stored
quantized passage vectors by seeded centroids; each partition gets its own
USEARCH cosine/i8 index. Queries use the existing pinned E5 query encoder,
search the nearest eight partition indexes, merge by cosine distance and
keep up to 50 cross-scope neighbors. This is **not** FAISS IVF, and the sample
boundary study is not an estimate of label quality. Output is unlabeled
`candidate_pair.v1` and `pair_bundle.v1` plus matching `retrieval_hits.jsonl`.

```powershell
uv sync --locked --group semantic --group dev
uv run --locked --group semantic emlab build-cluster-candidates `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --index-dir data/indexes/catalog_hybrid_v1 `
  --run-id <new-run-id>
```

The default 500K config has 64 clusters, eight probes, 20K query budget,
50 neighbors per query, seed 20261112, and a 200K-record upper bound per
cluster. This limits per-cluster index memory; larger clusters fail rather
than being silently truncated. The run path is
`data/experiments/cluster_candidates_v1/<run-id>/`; incomplete runs use a
`.partial` suffix. Resume with identical arguments and `--resume`. Never
run two processes on the same run ID. Input is immutable and is reverified
before publication. The output root must be separate from source/index.

`metrics.json` and `events.jsonl` contain aggregate metadata and counters,
not raw records. On resume, total wall time sums sessions with recorded
failure events; abruptly killed sessions cannot be reconstructed exactly.
Stage timers on resume describe the current session. `search_and_dedup`
includes query embedding, local search and dedup substage timers; do not
sum parent and child durations. `candidate_pairs.jsonl` and
`pair_bundles.jsonl` contain
business data and must remain in ignored storage. `target_unmet` means the
query budget was exhausted: it is a valid **incomplete-target** artifact,
not 500K pairs. No labeling or held-out gold is involved. A production-scale
run may require substantial disk and time; measured run metrics, not these
sample figures, must be used to describe its performance.
