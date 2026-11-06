# Baseline v0: observed real-catalog run

Updated: **2026-10-20**, UTC+7. Source run: `20261019T111505Z_df67065c`.
This report records operational evidence, not matching quality or ground truth.
The append-only execution audit is [CHECKPOINTS.md](https://github.com/doanvinhlong18/AutoLabeling/blob/6dc08413ecd78888ea37a0332e04ff57f1d8ec97/CHECKPOINTS.md).

## Publication status

**COMPLETE / VERIFIED**: all 8,217 queries were retrieved, full catalog QA/export
passed, atomic publication returned exit 0 and independent verification returned
exit 0 at **14:53:13 UTC+7 on 2026-10-20**. All CP00-CP08 gates are PASS.

Published output: `D:\Work\EntityMatchingLab\data\baseline\real_catalog_v0_published`.
Its manifest status is complete and its .partial path no longer exists. The original
`data/baseline/real_catalog_v0.partial` remains a preserved failed attempt, not a
dataset for downstream consumption. A manifest inside .partial is not publication.

Runtime code/config remain frozen from the original prepared checkpoint. The
continuation resumed existing work rather than rebuilding or changing the source.

## Population and fixed protocol

| Population | Observed count |
|---|---:|
| Raw catalog rows | 2,245,197 |
| Accepted and indexed records | 2,224,014 |
| Quarantined rows, not reintroduced | 21,183 |
| Raw companies | 7,301 |
| Eligible companies | 7,186 |
| Companies represented by queries | 3,455 |
| Selected queries | 8,217 |

All accepted records form the global corpus. Retrieval is BM25 name-only, top-10,
accent-preserving FTS5, with same-company targets excluded before top-k. Seed 42,
at most 200 queries/company and 2,000/size stratum; unused quota is not reassigned.

| Eligible records/company | Eligible companies | Query companies | Queries |
|---|---:|---:|---:|
| 1 | 417 | 417 | 417 |
| 2-100 | 3,941 | 1,352 | 2,000 |
| 101-1,000 | 2,321 | 1,217 | 2,000 |
| 1,001-10,000 | 498 | 460 | 2,000 |
| More than 10,000 | 9 | 9 | 1,800 |

The 8,217 total is intentional, not an incomplete 10,000-query run: the singleton
stratum supplies 417 queries and nine large companies supply at most 1,800.
Maximum observed selection per company: 200.

## Observed execution

| Stage/session | Queries processed in session | Seconds | Peak working set, bytes |
|---|---:|---:|---:|
| Full preparation, context/views/index/selection | Not applicable | 747.171 | 396,410,880 |
| Initial pause at 100 | 100 | 16.985 | 396,410,880 |
| Resume to 1,000 | 900 | 186.328 | 109,367,296 |
| Full-pilot continuation | 7,217 | 1,468.515 | 109,981,696 |

The first session's peak includes preparation. Preparation is measured jointly,
not as invented per-stage timings. Retrieval session timings exclude source and
prepared-artifact validation performed before each resumed session. A run paused
overnight does not represent continuous processing time. Total measured retrieval:
1,671.828 seconds. The successful publication-only resume took 147.891 seconds;
initial resume hash validation, earlier failed attempts and checkpoint copying are
not included in that session figure. Overall reported peak: 396,410,880 bytes.
Final publication size: **8,899,223,783 bytes**, including the manifest.

## Verification

- Fresh locked environment check: `uv sync --locked`, exit 0.
- Final fresh regression: `uv run --locked pytest`, **61 passed in 6.82 seconds**.
- `uv run --locked ruff check .`: pass. Format check: 31 files already formatted.
- The 1,000-query resume validated source/config/policy/code and all sealed hashes;
  exit 2 means intentional pause, not failure or publication.
- The ignored operational helper `artifacts/verify_real_catalog_snapshot.py` passed
  fabricated complete-snapshot and tamper-rejection checks. Its real read-only run
  passed in **226.796 seconds**: all 25 manifest artifact hashes and source/code locks,
  database integrity and FTS counts, quotas, every pair/bundle/evidence version,
  retrieval provenance and five deterministic reference-SQL BM25 top-k queries.
  These five queries are not a quality benchmark. Aggregate verification report:
  `artifacts/real_catalog_v0.verification.json`.
- Full catalog QA passed for all 2,224,014 records; exports contain 80,437 directed
  hits and 80,345 unique pairs, with 96 no-hit queries (1.1683%). These are operational
  counts only. Immutable publication and independent verification are **PASS**.
  QA observed zero raw mutations, broken evidence references, same-company pairs
  and duplicate pair keys. All published labels remain null/unlabeled.

## Preserved execution incidents

The first publication attempt correctly stopped when four sealed metadata JSON
files were formatted during retrieval. The writer is unknown. Recovery preserved
the modified files and proved that canonical serialization reproduced the exact
original locked SHA-256 and byte count before restoring those original bytes.
No hash lock, runtime code, source data or retrieval result was changed to bypass QA.

A subsequent full QA/export passed, but Windows blocked the directory rename.
Restart Manager identified PyCharm holding generated files; no application was
closed. The original failed directory is preserved. A copy of the sealed preparation
and completed retrieval checkpoint was resumed under the new output, with every
source/hash/QA/publication gate enabled. Atomic publication and verification then
succeeded. The snapshot hashes the preserved failed-attempt marker as history;
its final manifest status is complete. See the audit for commands and backups.

## Interpretation and boundaries

Candidate pairs and evidence are **unlabeled exploratory output**. BM25 scores,
exact-name collisions and cross-company comparison do not establish product identity.
No precision, recall, accuracy, identity clusters, gold or training split is claimed.
No LLM/API calls, invoices, model training or source/quarantine mutations are included.

Missing units are missing information. Cross-owner unit/category lookups remain
untrusted according to the current policy; retrieval does not approve shared lookup
semantics. The sellable-SKU policy remains provisional for labeling. The source clone
used READ COMMITTED, not a transaction-consistent snapshot, and matching source
hashes do not establish business correctness.

Runtime data, generated bundles and logs are local/Git-ignored business artifacts;
ignore rules are not access control, encryption or retention. See the implementation
and commands in [catalog-baseline.md](catalog-baseline.md). Subsequent labeling or
quality evaluation requires approved identity/unit policy and independent review.
