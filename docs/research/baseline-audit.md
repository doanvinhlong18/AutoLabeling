# Cluster-aware experiment: baseline audit and first implementation step

## Reference and scope

The repository was clean at inspection. HEAD on `longdv` was
`337ca38c3f61c877b67efd805e051e3e46c93e1c`; local `master` was
`d2b977fd0fb78670498577923610e74e7a771447`. The experiment branch was created from `longdv` without a worktree, commit, baseline run, or baseline instrumentation. The first step adds a versioned contract and read-only preflight; the second adds a bounded feasibility study. Neither step runs full-catalog clustering or candidate export; an opt-in generator is now implemented but not yet run at full scale.

## Observed pipeline

- `catalog/foundation.py` publishes a catalog with `entity_id`, `scope_id`,
  source evidence, and `semantic_text`; `lexical/pipeline.py:read_snapshot`
  checks the manifest and digests of immutable snapshot artifacts.
- `semantic/model.py:SentenceEncoder` produces normalized 384-dimensional
  passage/query vectors from the pinned multilingual-e5-small ONNX model.
- `semantic/index.py:_build_semantic` embeds catalog rows in batches into a
  cosine/i8 USEARCH index keyed by dense SQLite rowid; it persists the index,
  not a separate float32 embedding matrix. `verify_hybrid_index` checks
  artifact hashes, source binding, record count, and model metadata.
- `semantic/retrieval.py:HybridRetriever` queries USEARCH, excludes the
  query row and same-scope rows, merges semantic and lexical results with
  RRF, and returns ranked candidates. `semantic/pipeline.py` checkpoints
  retrievals, exports via the existing handoff, verifies outputs, and
  rechecks source/index integrity before publication. The bucketed path in
  `semantic/bucketed.py` selects across named buckets and applies caps.
- `catalog/contracts.py:CandidatePair` requires sorted, distinct IDs,
  different scopes, and unlabeled output; `PairBundle` carries evidence.

## Read-only preflight and observed result

Run:

```powershell
uv run --locked emlab preflight-cluster-candidates `
  --snapshot-dir data/baseline/real_catalog_v0_published `
  --index-dir data/indexes/catalog_hybrid_v1
```

Preflight verifies complete source and index digests, their mutual binding,
explicit cross-company scope, a valid policy, nonblank catalog scope, record
count, and a feasible configuration budget without writing source artifacts.
Observed locally: ready, 2,224,014 records, 7,186 scopes, cosine/i8 index,
384 dimensions. These are input checks, **not** generated-pair results.

## Remaining full-run blocker

The USEARCH index supplies stored i8 vectors by stable rowid, not a separately
versioned original float32 embedding matrix. The feasibility study in
`clustering-feasibility.md` evaluates these quantized vectors on a sample.
Full-catalog partition memory and 500K accepted pairs are not yet measured.
Clustering does not guarantee fewer queries or more relevant matches; no
held-out labels were used to choose the algorithm.

An opt-in generator with bounded local indexes, checkpointed deduplication,
existing cross-scope handoff contracts and per-run metrics is implemented.
The full-catalog run remains blocked by low available memory; see
`experiment-run-report.md`. Keep generated artifacts out of Git; do not
benchmark or instrument `master`.