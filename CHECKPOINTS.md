# Baseline v0 — checkpoints audit

Timezone: UTC+7. Source run: `20261019T111505Z_df67065c`.
Scope: real catalog only; symmetric cross-company candidate pairs; no labels/LLM/training.
Defaults: full eligible corpus, BM25 name-only top-10, seed 42, <=10,000 queries,
<=2,000 queries/size stratum and <=200/company. Raw source immutable.

## Progress

| Checkpoint | Status |
|---|---|
| CP00 Grounding | PASS |
| CP01 Contracts | PASS |
| CP02 Preflight/ingest | PASS |
| CP03 Context/profile | PASS |
| CP04 Views/evidence | PASS |
| CP05 Index/pilot | PASS |
| CP06 Retrieval/pairs | PASS |
| CP07 QA/publication | PASS |
| CP08 Handoff | PASS |

## Audit rules

Historical entries are append-only; corrections use new entries. The progress table
may be updated. PASS requires observed checks, not historical test claims.
Never record credentials, real record names, company IDs, prices or contacts here.
Generated business artifacts remain local/Git-ignored. NOT_RUN must include a reason.

## CP00 — 2026-10-19 19:31 UTC+7 — RUNNING

- Read root AGENTS.md, CLI/config/schema modules, existing CLI tests and pyproject.
- Repository has an existing uncommitted scaffold; no commits/branches/remotes changed.
- No nested AGENTS.md found. Existing CanonicalEntity remains entity.v1.
- Existing tax adapter requires headers; new catalog adapter/manifests will be separate.
- Existing plan assumes within-company retrieval; implementation will explicitly replace
  that with a global corpus and exclusion of same-company targets before LIMIT.
- Environment: uv found; Python/dependency/tests baseline verification follows.
- This file is created before pipeline code changes. No new pipeline has run yet.

### CP00 verification — 2026-10-19 UTC+7

- `uv sync --locked`: passed; existing resolution retained.
- `uv run --locked pytest`: exit 0, 34 passed in 0.61 seconds.
- Python 3.11.15; SQLite 3.53.1; FTS5 compile option = 1.
- Free disk observed: 93,425,287,168 bytes before implementation.
- Initial native `python -c` probe failed due to PowerShell quoting after tests;
  repeated with stdin script, FTS5/disk checks passed. No source data changed.
- CP00 gate PASS. CP01 contracts/configs/fabricated tests now RUNNING.

## CP01/CP02 increment — 2026-10-19 UTC+7

- Added strict catalog contracts/config and a separate streaming catalog adapter/CLI.
- UUIDv5/source names/scopes/positions are reconciled against a read-only SQLite scan;
  quarantine is independently reconciled; uniqueness uses temporary disk SQLite.
- Contract regression: 17 tests passed (new contracts plus existing contracts).
- First lint found two C408 dictionary constructions; fixed using literals.
- Preflight/CLI focused run: 17 passed in 1.78 seconds; source immutability,
  source mismatch, truncated JSON, bad quarantine and sanitized output covered.
- Lint then found one import ordering issue; corrected before full-source run.
- Expected next: full preflight accepted 2,224,014 and quarantine 21,183; this is
  an expectation from the source manifest, not yet an observed preflight result.

## CP02 — observed full-source preflight — 2026-10-19 UTC+7 — PASS

- Command: `uv run --locked emlab inspect-catalog --dataset-dir <locked source>`.
- Exit 0; elapsed 305.004 seconds. Report: `artifacts/catalog_preflight.json`.
- Observed input 2,245,197; accepted 2,224,014; quarantine 21,183; counts reconcile.
- All entity schemas, UUIDv5, raw name/unit/scope/source IDs and source positions
  checked against a read-only SQLite scan. Quarantine reasons checked independently.
- Source SHA-256/bytes checked before and after; six table counts match manifest.
- Eligible companies = 7,186, not the 7,301 companies present in raw catalog.
  Query strata will use eligible counts; raw population is not silently reused.
- Source manifest digest: `ba9cad9bb7f52d9452d8817194f78caf88cd79ecb61dbcc506ea019f0f3eb108`.

## CP03–CP07 implementation checks — 2026-10-19 19:52 UTC+7

- Added context/ownership/category-chain checks, normalized/evidence sidecars,
  disk-backed staging, full-corpus FTS5 index and deterministic query selection.
- Added build CLI, SQLite retrieval checkpoints, dedup/bundles, QA and immutable publish.
- Integration tests cover source immutability, cross-owner unit redaction,
  one-to-many references, pause/resume, config/artifact drift, deterministic replay,
  same-company filtering before top-k and output privacy.
- Observed `uv run --locked pytest`: 53 passed in 3.89 seconds.
- Observed `uv run --locked ruff check .`: passed after correcting import/UTC lint findings.
- Full-corpus foundation/index/retrieval are NOT_RUN at this entry; tests alone
  do not mark these real-data gates PASS.
- Additional hardening underway: native rank cursor with complete boundary ties,
  per-query QA, interruption/code drift tests before freezing code for the real run.

## Code freeze / real build start — 2026-10-19 19:54 UTC+7

- `uv run --locked pytest`: exit 0, 57 passed in 5.47 seconds.
- `uv run --locked ruff check .`: passed. `ruff format --check .`: 29 files formatted.
- Added exact rank-cursor/reference-sort equivalence, Unicode accent separation,
  quota/no-transfer, simulated interruption/resume and code/source drift tests.
- Native FTS rank cursor consumes every score-boundary tie and then sorts by entity
  ID; reference SQL tests confirm identical BM25 ASC/entity-ID ASC results.
- Runtime errors are sanitized; a recovered failed attempt stays in hashed history.
- Starting full-corpus preparation, then 100-query checkpoint. Subsequent benchmarks
  will resume unchanged code/config to 1,000 and the full selected pilot.
- Commands use the locked uv environment; run output `data/baseline/real_catalog_v0`.
- Source remains read-only; raw business artifacts are confined to ignored output.

## Additional verification / documentation — 2026-10-19 20:03 UTC+7

- Runtime code remains frozen; only tests/docs/audit were changed during the real build.
- Added no-hit/empty-token abstention, tampered per-query count rejection, source/output
  overlap protection and financial-column allowlist tests. A test insertion initially
  split a test function; lint caught the misplaced block and it was restored before tests.
- `uv run --locked pytest`: exit 0, **61 passed in 6.68 seconds**.
- `uv run --locked ruff check .`: pass; `ruff format --check .`: 30 files formatted.
- Build CLI help and Git-ignore verified for real-data output and execution logs.
- Runtime code SHA-256: `ee955adef5acb598daf04bc06ad665de704740af3859dbd2c71750ca4aa135e5`.
- Baseline config SHA-256: `45213152e377cbb9a93299b56b3e43df1785f61800e0b320513cbb62e327b3d6`.
- Added detailed `docs/catalog-baseline.md`; updated project README and replaced
  crawl-data's old within-company plan with the approved cross-company design.
- Markdown links/fences, UTF-8 and aggregate evidence JSON validated.
- Real helper start observed 19:55:03 UTC+7; foundation output creation 19:55:08.
  At 20:02, process working set ~298 MB and live catalog file ~2.35 GB; preparation
  still RUNNING. Open Windows file directory lengths can remain stale until close;
  progress inspection uses active read-only file handles, not raw record contents.
- No real index/pilot completion is claimed at this entry.

## CP03–CP05 real preparation progress — 2026-10-19 20:07 UTC+7

- Accepted-record sidecars closed at 20:04:46 UTC+7 after the full source scan.
  Context 919,241,092 bytes; dispositions 268,004,946; normalized views 763,657,219;
  evidence 2,008,200,935; quality 568,257,323. These are protected local artifacts.
- Preparation/index/profile/query selection still RUNNING; no complete manifest yet.
- Observed process peak working set 396,410,880 bytes (~378 MiB), not a full in-RAM
  materialization of 2.2 million Python record objects.
- Individual CP03/CP04/CP05 durations are not instrumented; final prepared.json records
  their combined preparation time. No per-stage duration is invented from estimates.

## Resume grounding - 2026-10-20 14:03 UTC+7

- Read the previous conversation ending on 2026-10-19: the last observed build paused
  successfully after 100 queries; the user interrupted before the 1,000-query resume.
- Checked local process command lines: no baseline Python worker was running. Existing
  output remains `data/baseline/real_catalog_v0.partial`, not a complete publication.
- Observed prior helper exit code 2, matching an intentional pause. `progress.json`
  records 100/8,217 queries, 16.985 retrieval seconds and 396,410,880 peak memory bytes.
- Prepared artifacts report 2,224,014 eligible records, 7,186 eligible companies,
  747.171 seconds combined preparation and query strata 417/2,000/2,000/2,000/1,800.
  These are existing observations; current hash validation still must run on resume.
- Next command: `uv run --locked emlab build-baseline --dataset-dir
  "D:\My Space\Work\crawl-data\data\20261019T111505Z_df67065c" --output
  data/baseline/real_catalog_v0 --resume --stop-after-queries 1000`.
- Gate: source/config/policy/code and prepared hashes must reconcile, then exit 2 at
  exactly 1,000 queries. Only after observing this gate, resume the full selected pilot.
- Runtime code/config remain unchanged; no source mutations, labels, LLM calls,
  additional datasets, commits or branches are included in this continuation.
- Initial audit patch invocation failed before changes (Windows batch argument
  forwarding); retried with the same apply_patch engine using direct native invocation.

## CP03-CP06 resume gate observed - 2026-10-20 14:07 UTC+7

- The documented 1,000-query resume completed with exit 2 (intentional pause).
  It validated the unchanged source/config/policy/code fingerprint and every sealed
  prepared artifact before continuing; no rebuild or source modification occurred.
- Observed progress: exactly 1,000/8,217 queries; this session processed 900 in
  186.328 seconds, peak working set 109,367,296 bytes. The previous preparation peak
  remains 396,410,880 bytes. Logs: `artifacts/real_build_1000.*`.
- CP03/CP04/CP05 now PASS: the completed and hash-verified preparation contains the
  full 2,224,014-record corpus, context/views/evidence, profile, FTS index and pilot.
  CP06 remains RUNNING; 1,000 queries alone is not the full selected pilot.
- Fresh checks: `uv sync --locked` exit 0; `uv run --locked pytest` exit 0,
  61 passed in 8.96 seconds; `uv run --locked ruff check .` exit 0;
  `uv run --locked ruff format --check .` exit 0, 30 files already formatted.
- Added ignored operational helper `artifacts/verify_real_catalog_snapshot.py`, not
  part of the frozen runtime. It reads published/source files without mutation,
  verifies all manifest hashes and source/code fingerprints, database integrity and
  corpus/FTS/query counts, quota limits, every pair/bundle/evidence version and
  retrieval provenance, plus five deterministic queries against reference BM25 SQL.
- Helper checks on fabricated data: complete snapshot accepted and changed artifact
  rejected; exit 0. Explicit Ruff check/format passed. Initial BLE001 lint finding
  was corrected with specific exception classes before these checks.
- Starting `uv run --locked emlab build-baseline --dataset-dir
  "D:\My Space\Work\crawl-data\data\20261019T111505Z_df67065c" --output
  data/baseline/real_catalog_v0 --resume`, then read-only post-publication verification.
- Expected: remaining 7,217 queries, full catalog QA, artifact export, immutable
  rename and exit 0; verification must independently pass. No completion claimed yet.

## CP06 retrieval / CP07 format drift refusal - 2026-10-20 14:36 UTC+7

- Full retrieval completed: 8,217/8,217 queries. This continuation processed 7,217
  queries in 1,468.515 seconds, peak working set 109,981,696 bytes.
- Publication correctly refused with exit 1 at the prepared-artifact hash gate;
  no final snapshot was created. Runtime code SHA-256 still exactly matches the
  original lock. Full catalog QA and pair export had not yet started.
- Four sealed metadata files changed at 14:11:03 UTC+7 while retrieval was running:
  baseline_config.json, policy_status.json, ingest_manifest.json and lookup_report.json.
  The writer is unknown. Canonical JSON exactly reproduces every original locked
  byte count and SHA-256, proving formatting-only drift, not just equivalent values.
- Initial recovery precheck allowed only the first three files and correctly aborted
  on the fourth, before modifying any checkpoint file. Its partial backup directory
  remains preserved. A subsequent full scan identified exactly these four drifts.
- Independently scanned every prepared artifact: no other sealed artifact drift.
  Preserved changed files, prepared/benchmark/progress/failure metadata and before/
  after digests under `artifacts/format_drift_20261020T073650Z` (Git-ignored). No historical failure was erased.
- Recovery restored only those four files to their cryptographically proven original
  bytes using apply_patch. Did not change expected hashes, fingerprint, code/config,
  source/business data, index, query selection or retrieved hits. The formatted
  prepared.json was preserved as observed; its parsed contents/locks are unchanged.
- The full gate remains enabled. Next resume must revalidate all source/prepared
  hashes before continuing from 8,217 queries, then run QA/export/publication and
  independent verification. A successful recovery does not itself mean publication.

## CP06 export / CP07 Windows sharing lock - 2026-10-20 14:45 UTC+7

- Resume revalidated the original locked hashes, processed zero additional queries,
  and completed full catalog QA plus export. Observed: 80,437 directed hits,
  80,345 undirected pairs, 96 no-hit queries (1.1683096020445418%).
- Dataset QA passed for all 2,224,014 records: zero raw mutations, broken evidence
  references, same-company pairs or duplicate pair keys. CP06 now PASS.
- Publication then failed with PermissionError at directory rename, exit 1; final
  output remains absent. A complete-looking manifest inside .partial is NOT publication.
- Read-only diagnosis: output absent, directory ACLs permit modify/delete, no read-only
  attribute, approximately 84.5 GB disk free. Windows Restart Manager identified
  PyCharm PID 18640 holding generated files. No application was stopped/restarted.
- Preserve the original failed/locked directory. Copy only sealed preparation plus
  retrieval/progress/benchmark/failure checkpoints into a new, previously absent
  `data/baseline/real_catalog_v0_published.partial`; do not copy old derived exports
  or stale publication metadata. New output: `data/baseline/real_catalog_v0_published`.
- Resume under unchanged source/code/config/policy and all original hash gates;
  re-run QA/export/publication and independent verification. This relocates a verified
  checkpoint, not a rebuild, hash bypass, forced unlock or manual manifest publication.
- Added formatter/drift guidance to docs/catalog-baseline.md and results navigation
  to docs/README.md. Full completion remains NOT YET PASS until rename and verification.

## CP07 immutable publication / CP08 handoff - 2026-10-20 14:54 UTC+7

- Relocated only sealed preparation and completed retrieval checkpoints, excluding
  stale derived exports/publication metadata. The original locked failed attempt
  remains untouched; no PyCharm process was stopped and no source data was changed.
- Command: `uv run --locked emlab build-baseline --dataset-dir
  "D:\My Space\Work\crawl-data\data\20261019T111505Z_df67065c" --output
  data/baseline/real_catalog_v0_published --resume`. Observed exit 0, status complete;
  atomic directory rename succeeded and its .partial path no longer exists.
- Snapshot ID: `4312c51c-04e8-5637-b091-892f6f586359`. Runtime code, source/config/policy
  fingerprints and prepared hashes match the original locks. No retrieval rerun:
  zero new queries; successful QA/export/publication session 147.891 seconds, excluding
  initial source/prepared validation. Original preparation: 747.171 seconds.
- Final operational counts: 2,224,014 eligible records, 7,186 eligible companies,
  8,217 queries from 3,455 companies, 80,437 directed hits and 80,345 unique unlabeled
  pairs; 96 no-hit queries (1.1683096020445418%). No precision/recall is claimed.
- Full catalog QA: all 2,224,014 raw hashes/normalization/evidence replayed; zero raw
  mutations, broken evidence references, same-company pairs or duplicate pair keys.
  Source hashes revalidated before publication. Historical failure.json is hashed
  attempt history, not the final dataset status; final manifest status is complete.
- Command: `uv run --locked python artifacts/verify_real_catalog_snapshot.py
  --snapshot data/baseline/real_catalog_v0_published --source
  "D:\My Space\Work\crawl-data\data\20261019T111505Z_df67065c" --report
  artifacts/real_catalog_v0.verification.json`. Exit 0, independently observed PASS
  at 14:53:13 UTC+7, 226.796 seconds. All 25 manifest artifact hashes, source/code
  locks, database integrity, corpus/FTS/query counts, quota caps and all 80,345 pairs/
  bundles/evidence/retrieval references reconciled. Five deterministic real queries
  exactly matched reference SQL BM25 top-k; this is not a quality benchmark.
- Published files total 8,899,223,783 bytes. Reported peak working set, including
  original preparation: 396,410,880 bytes. Retrieval session seconds sum to 1,671.828;
  these do not include resume validation, publication retries or overnight idle time.
- Final fresh checks: `uv run --locked pytest` exit 0, 61 passed in 6.82 seconds;
  `uv run --locked ruff check .` exit 0; `ruff format --check .` exit 0, 31 files
  already formatted. Explicit Ruff check for the ignored verifier also passed.
- Handoff docs: README.md, docs/README.md, docs/catalog-baseline.md and new
  docs/catalog-baseline-results.md; crawl-data baseline plan updated to the observed
  completion. Navigation correction: the earlier multi-file docs patch applied the
  formatter guide but not the UTF-8 navigation context; final patch fixes the link.
- Scope complete: CP00-CP08 PASS for exploratory unlabeled baseline v0 only. No
  identity labels/gold, training/evaluation split, LLM/API, source/quarantine recovery
  or model training. Those remain separate policy/review-approved work, not failed
  baseline gates. No commits/branches or deletion of failed attempts were performed.
- Final handoff validation exit 0: six UTF-8 Markdown files, nine local links,
  balanced code fences, all nine checkpoint rows PASS, unchanged runtime code digest,
  complete publication and independent verification pass. `git diff --check` exit 0.
  The first link-check shell invocation had a PowerShell parser error before running;
  corrected the executable call operator and reran successfully without data changes.

## Data artifact documentation - 2026-10-21 19:17 UTC+7

- User requested result locations, why data contains many files and a Markdown guide
  describing each file. Scope: documentation/inventory only; no dataset regeneration,
  cleanup, formatter pass on data or runtime/config changes.
- Read-only inventory: four source files, 26 published files and 26 files in the
  preserved failed .partial attempt. Source totals 1,824,069,325 bytes; publication
  8,899,223,783 bytes; failed attempt 8,899,223,643 bytes. All 25 manifest artifact
  names plus manifest.json exactly match the published file inventory.
- Added docs/catalog-baseline-artifacts.md (Vietnamese): every source/snapshot file,
  sizes, schemas/keys, producer purpose, which three result exports to read, why
  full-corpus sidecars/index are large, duplicate-attempt storage, statuses, external
  audit files, immutable-data handling and retention boundaries.
- Linked the guide from docs/README.md, docs/catalog-baseline.md and crawl-data's
  README.md. The guide is outside data to avoid changing sealed artifact inventories.
- Read-only observation: benchmarks.jsonl contains five JSON objects across 19 lines
  (historical pretty-formatted events followed by compact appended events), so it is
  not strict one-object-per-line JSONL. Documented the parser caveat; did not rewrite
  immutable history. This operational log is not a matching-quality benchmark.
- Validation exit 0: exactly 4/4 source files and 26/26 snapshot files documented
  once in their respective tables; byte totals/result-export totals match inventory;
  four UTF-8 documents, balanced code fences and 12 local links pass. Runtime code
  digest still matches the snapshot fingerprint. `git diff --check` exit 0.
- Data preservation checked during edits: all 56 data files retain size/mtime and
  the published manifest retains its exact byte hash. Full business-data hashes/QA
  and pytest/Ruff were NOT_RUN for this documentation-only task; existing real-run
  verification dated 2026-10-20 is not presented as a fresh 2026-10-21 verification.
- No business rows/IDs copied to docs or stdout; no data removed/moved, source/policy
  changes, commits, branches or external API/LLM calls.
