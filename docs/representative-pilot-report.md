# Historical v1 representative pilot — 2026-11-18

> This run reused i8 vectors; it is not validation of the current v2 fresh-float32 implementation.

Local, read-only-source pilot on the published catalog and its existing hybrid index. Run `pilot-20261118-verified` under ignored `data/representatives/runs/`. The run manifest and all five declared artifacts passed checksum verification; the lineage database reconciled 256 source rows and 40 selected inputs. No paid inference and no held-out labels were used.

| Measure | Observed |
| --- | ---: |
| Published source catalog | 2,224,014 records, 7,186 scopes |
| Deterministically sampled input rows | 256 |
| Eligible unique query inputs | 256 |
| Exact duplicate reductions / rejected rows | 0 / 0 in this sample |
| Nonempty clusters / represented clusters | 8 / 8 |
| Requested / actual representatives | 40 / 40 |
| Distinct scopes among representatives | 40 |
| Evaluation sample | 128 seeded-priority inputs |
| Nearest-global-representative cosine distance p50 / p90 / p99 | 0.1088 / 0.1268 / 0.1444 |
| Token / numeric / code signal coverage on sample | 33.49% / 29.10% / 24.55% |
| Optional global retrieval queries / unique unordered pairs / source records touched | 3 / 15 / 18 |
| Cache hits / misses / paid model calls | 0 / 256 / 0 |
| Preflight / input preparation / embedding-vector reuse | 34.828s / 2.844s / 0.391s |
| Clustering / selection / coverage / retrieval | 0.062s / 0.469s / 0.031s / 19.703s |
| End-to-end wall time reported by command | 58.484s |
| Peak RSS | Not measured |

The default config is a capped **50,000-row sample**, not an authorized 2-million-row run. This pilot did not measure full-catalog memory, disk footprint, runtime, cache benefit on repeats, duplicate reduction at scale, matching accuracy or candidate-pair recall. The three retrieval queries exercise the existing cross-company global index and self-exclusion; 15 is a measured unique-pair count, not a guarantee from `3 × 5`. These diversity and distance numbers are only feature-space proxies. The 256 rows are ordered by the existing seeded `selection_hash`; they do not establish representative quality over the full catalog.

The v1 config and pipeline have been removed; this historical run is not reproducible from the current branch. For a supported fresh-vector run, use `docs/representative-catalog.md`. The historical local config was `data/representatives/pilot-256.json`. No stored business data or model artifacts are checked into Git.