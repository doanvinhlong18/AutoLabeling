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

## Read-only joined pair explorer - 2026-10-22 UTC+7

- Resumed the local conversation titled "Tạo UI visualize dữ liệu". Its last
  unfinished request was joining references to visualize pairs with meaningful
  names/units/evidence instead of ID-only tables. Existing uncommitted UI/backend
  work was preserved; scope is inspection of existing artifacts, not a new pipeline.
- Added a paginated pair API: candidate_pairs.jsonl references are batch-looked-up
  in catalog.sqlite3.records by entity_id. Candidate/bundle contracts, explicit
  source identity, tenant scope, record/evidence hashes and retrieval references
  are checked; ambiguous/missing references fail closed. No join by repeated name.
- Added side-by-side comparison cards, trusted units, quality flags, directed
  retrieval/rank/BM25, formatted evidence/provenance and raw record details. Raw
  units are separately identified, never substituted for missing trusted units.
  Opening candidate_pairs.jsonl uses the joined view; existing valid pair bundles
  also render cards. API-side masking, bounded buffers/cursors, read-only SQLite,
  same-origin/token/path guards and both-file revision checks remain in force.
- Observed locked-environment validation: uv sync --locked passed; full pytest
  129 passed, 1 skipped (Windows symlink permission); Node UI 21 passed. Ruff check,
  Ruff format --check, JavaScript syntax checks and git diff --check passed.
  Tests use fabricated fixtures only, including broken scope/hash/evidence,
  duplicate/missing identities, SQL injection, cursor drift and response budgets.
- Real-data Chromium smoke passed: masked/revealed API responses, names on both
  sides, evidence details, next/previous cursors, direct-file navigation and
  responsive widths 320/390/768/1440. No browser runtime errors or external HTTP
  requests. All 52 current input files retained inventory, size and mtime during
  this check; full business-data SHA-256/QA was not rerun or claimed.
- Initial browser smoke hit an older backend without the new API. Identified two
  local server processes and restarted only the verified EntityMatchingLab
  serve-data instances; repeated smoke passed. Documented explicit server restart
  after Python updates. The local read-only web remains on 127.0.0.1:8787.
- No business rows/IDs in tests, documentation or stdout; no raw data mutation,
  labeling, normalization/extraction, splits, training, model serving, external
  API/LLM calls, commits, remotes or branches.

## Data explanations and baseline limitations in UI - 2026-10-22 UTC+7

- Scope: explanatory UI content only, grounded in the artifact guide, baseline
  results, source contracts/config and producer code. No retrieval/policy changes.
- Added a data guide separating main source inputs (clone database/entities)
  from the three candidate outputs (bundles, compact pairs, directed hits), with
  descriptions for every baseline artifact, row granularity, notable fields and
  interpretation limits. File-list roles and selected-file/SQLite-table help
  remain available while business values are masked; no data reads for guide nav.
- Added a persistent BM25 name-only/unlabeled warning and repeated it in pair
  details. Explained many-pair membership, no 1:1/clustering guarantee, BM25 not
  match probability, coverage not recall and technical QA not matching accuracy.
  Quality is not established by independent gold; no measured poor accuracy was
  invented. More advanced retrieval/reranking/evidence and controlled review/gold
  are explicitly future work, not already implemented or guaranteed improvements.
- Ambiguous manifest names require schema to distinguish clone.v1 from
  baseline_snapshot.v1. Unknown files/tables do not acquire inferred schemas or
  tenant defaults. Source paths outside the allowed root are not auto-opened/copied.
- Observed uv sync --locked pass; full pytest 130 passed, 1 Windows symlink skip;
  Node UI 27 passed; Ruff check/format, JavaScript syntax and git diff checks pass.
  Chromium verified guide/file/table help, navigation, persistent warning and
  responsive 320/390/768/1440px layout with values masked and no external requests.
  All 52 current data files retained inventory, size and mtime during smoke checks;
  full dataset hash/QA was not rerun. Local server updated on 127.0.0.1:8787.
- No raw rows, business identifiers, labels or generated datasets added to Git;
  no data mutations, new matching methods, model calls/training, commits or branches.

## Password-protected group Internet review - 2026-10-22 UTC+7

- Owner explicitly approved group access to the entire project data/ directory
  through Cloudflare with a shared username/password. Scope does not include
  external source directories, workspace files or credentials outside data/.
- Added opt-in EMLAB_SHARE_PASSWORD authentication with fixed username viewer;
  strong password validation and a timing-safe digest comparison protect HTML,
  assets and APIs before exposing the explorer token. Existing loopback binding,
  Host/Origin/Sec-Fetch-Site/API-token guards and API-side masking remain enabled.
  Password is supplied only in the dedicated server child environment, not CLI
  arguments. Auth failures do not log credentials or business request values.
- Started a separate authenticated server on 127.0.0.1:8789 and an approved
  Cloudflare Quick Tunnel over HTTPS with an explicit upstream Host rewrite.
  The original local-only server on 8787 remains available and is not tunneled.
  Credentials, URL, PIDs, private logs and verification metadata are Git-ignored
  under artifacts/internet-share/, outside the served root. No secret or public
  URL is copied into tracked documentation. The temporary link requires the
  workstation/server/tunnel to remain running; stopping the tunnel revokes it.
- UI explains the approved data-root scope, shared credential limitations and
  tunnel transit. Default values remain masked until explicit per-file reveal;
  archived .partial attempts retain audit-only warnings and no published status.
- Observed public HTTPS checks: anonymous/wrong-password requests return 401
  with Basic challenge; authenticated HTML returns 200; API still requires its
  separate token. Assets require authentication, cross-site requests and paths
  escaping data/ are blocked; credentials cannot be read through the explorer.
- Authenticated Chromium smoke through the public URL passed: assets, masked
  initial view, ten revealed joined pairs, full-root navigation, .partial warning
  and 390/1440px layouts. No runtime errors or unexpected third-party requests.
  Three absent overview responses at root/baseline/.partial are expected; the
  smoke check distinguishes these from unexpected API failures.
- Locked validation: full pytest 142 passed, 1 Windows symlink-permission skip;
  Node UI 27 passed; Ruff check/format and git diff --check passed. All 52 data
  files retained inventory, size and mtime through the share checks; full data
  SHA-256/QA was not rerun or claimed. No raw data mutation, labeling, training,
  model calls, commits, branches or remotes.

## Interactive data structures for training handoff - 2026-10-22 UTC+7

- Scope is explanatory, read-only UI only. Grounded the dictionary in actual
  CanonicalEntity, CandidatePair, PairBundle, SourceEvidence and quality/query
  contracts, producer JSON keys and SQLite DDL; no pipeline or auth changes.
- All 29 artifact cards and the three Input/Retrieval/Output blocks now expand
  with native keyboard-accessible details. File blocks show schema/version,
  sample granularity, types/nullability/invariants, field meanings/training use,
  fabricated JSON, join keys/version checks and interpretation limits. The same
  structure is available in the selected-file guide. Source DDL projections and
  shortened metadata examples are explicitly marked, not invented full schemas.
- Distinguished on-disk bundle fields from API joined_pair enrichment, serialized
  flags/evidence TEXT from JSON objects, record/evidence hashes from file/selection
  hashes, and provisional policy metadata from approval. Corrected guide fields
  for policy_status and lookup_report against their producers.
- Added training handoff: feature/target/provenance lineage, label=null and missing
  gold/labels/splits, candidate-selection bias, no inferred positives/negatives,
  identity/tenant/time split design and entity-overlap leakage, held-out gold
  isolation and separate retrieval/decision evaluation. No labels/splits/metrics
  or model method are generated or claimed as implemented.
- Observed 33 Node UI tests and 26 focused HTTP tests pass; JS syntax and
  git diff --check pass. Six fabricated examples validate against their actual
  Python/Pydantic models. Public authenticated Chromium verified all 29 blocks,
  three workflow blocks, Enter/Space, tables/examples and 320/390/768/1440px layouts.
  Opening the guide made zero additional business API requests, with no runtime
  errors or unexpected third-party requests. Screenshots contain guide examples
  only and stay in ignored artifacts. No business values copied into the guide.

## Guide details moved to modal - 2026-10-22 UTC+7

- Replaced inline disclosure cards with compact buttons opening one native
  dialog: all 29 file structures, three workflow stages and training handoff.
  Supporting artifacts no longer require an outer disclosure. The selected-file
  structure button uses the same modal; contract/example content stays unchanged.
- Detail HTML is created only on demand and cleared on close. Added fixed dialog
  heading/close control, independent content scrolling, X/Escape/backdrop close,
  explicit Tab/Shift+Tab containment, background scroll lock and focus restoration
  without losing the original page layout/scroll position. Unknown keys fail closed.
- Observed 34 Node UI tests and 26 focused HTTP tests pass; JavaScript syntax
  and git diff --check pass. HTTPS Chromium verified every file/stage/handoff
  modal, selected-file entry point, keyboard close/reopen, focus wrapping/return,
  backdrop, stale-content cleanup and scroll reset, and four viewport widths
  320/390/768/1440. No inline schema tables/disclosures remain in the guide.
- Guide modal interactions made no business API calls, retained masked state,
  and produced no browser errors or unexpected external requests. Screenshots
  and local verification scripts remain in ignored artifacts outside data/.
  No new labels/splits/model methods, raw-data changes or authentication changes.

## Explicit shared origin and clicked-link access - 2026-10-22 UTC+7

- Reproduced ORIGIN_FORBIDDEN when a valid shared HTML link is clicked from a
  different site: the previous Sec-Fetch-Site guard rejected user-activated
  top-level navigation, as well as the legitimate public HTTPS Origin.
- Added explicit canonical HTTPS EMLAB_SHARE_ORIGIN, only with a configured
  strong share password. Allow only that exact additional Origin and narrowly
  allow user-activated top-level HTML entry navigation. Do not trust forwarded
  headers, remove Origin, enable CORS or relax API-token/Host/path/masking guards.
- Fabricated HTTP tests cover authentication, invalid origins/configuration,
  clicked-link metadata, blocked frames/assets/API and forwarded-header spoofing.
  Actual public HTTPS checks still require password and API token. Browser
  clicked-link verification is recorded with the flow-page entry below.

## Pipeline flow page and technology decisions - 2026-10-22 UTC+7

- Added a separate /flow.html page linked from Live Data Explorer. Scope is
  explanatory UI only: no ingestion/pipeline/model execution, label generation,
  training or new data access. Description follows implemented catalog code and
  catalog-baseline.md, with target decisions from the 2026-10-16 architecture plan.
- Two diagrams distinguish nine implemented baseline blocks from target L0-L9.
  Each of the 19 blocks opens a native modal showing inputs, work, technology,
  outputs, gates, interpretation limits and source-code/document references.
  Keyboard focus is contained/restored; X/Escape/backdrop close, independent
  detail scrolling and background scroll lock keep the map compact.
- Technology matrix explicitly separates actual Python/Typer/Pydantic,
  SQLite FTS5/BM25, JSONL/JSON and vanilla web stack from target Elasticsearch,
  Sentence Transformers, Streamlit/FastAPI/PostgreSQL, Parquet/PyArrow,
  PyTorch/Transformers and MLflow. Target choices do not imply installed
  dependencies, completed integration, an approved checkpoint or production.
- Preserve warnings: candidates are many-to-many, labels null, BM25 is not a
  probability and QA PASS is not matching quality. Training handoff lists missing
  gold/labels/splits and label-review, leakage prevention and evaluation gates;
  optional LLM/Snorkel/teacher-student methods are not claimed as implemented.
- Allowlisted new HTML/JS/CSS assets retain the same password/Origin/CSP guards;
  clicked navigation exception applies to /flow.html only as another HTML entry,
  not to cross-site assets, API or frames. Restarted verified local and shared
  loopback servers to load routes; retained the same tunnel, URL, password and
  approved data root. No source directories or workspace paths added to sharing.
- Validation observed: 90 focused HTTP/CLI tests; full pytest 199 passed with one
  Windows symlink-permission skip; 38 Node UI tests; JS syntax, Ruff check/format
  and git diff --check passed. Fixtures are fabricated; no raw copied into tests.
- Actual HTTPS Chromium clicked from an intercepted fabricated different-origin
  launcher (cross-site/navigate/document/?1) and loaded successfully. All 19 block
  modals, target deep link, keyboard/focus/close behavior and 320/390/768/1440px
  layouts passed with no business API requests, browser errors or external asset
  requests. Guide regression also passed all 29 file, 3 workflow and 1 training
  modal, selected-file detail and the same four viewport widths.
- Public HTTP probes still return 401 without login and 403 for cross-site assets,
  frames, unapproved origins and API requests without token. All 52 data files
  retain inventory/size/mtime; full dataset SHA-256/QA was not rerun or claimed.
  Browser reports/screenshots/scripts stay in ignored artifacts, outside data/.
  No commits, branches, remotes, raw-data mutation or model calls.

## Make the LLM role visible in the pipeline UI - 2026-10-22 UTC+7

- User feedback: LLM was only mentioned in L3 notes, not visible enough in the
  flow. Added a dedicated /flow.html#llm-role section and navigation link,
  available in both baseline and target views. L3 now explicitly names optional
  LLM augmentation and the technology table has a separate LLM row.
- Three compact modal blocks explain the proposed L3a generator -> L3b validator
  -> L4 human review/QA path, grounded in the existing architecture plan. Each
  includes inputs, outputs, work, gates, provenance/version requirements and
  boundaries. Reuses the existing native dialog/focus/close behavior; no inline
  schema expansion or new backend route.
- Explain train-only accepted positive anchors, controlled variations and
  identity-key counterfactual proposals, minimal payload/evidence/policy, prompt
  and model/provider lineage, bounded retries and reject/review/unknown outcomes.
  JSON validity, shared parent, generator rationale and BM25 similarity are not
  sufficient labels. Held-out gold/test must not guide prompts or generation.
- Distinguish L2 embedding encoder, L3 generative LLM and L6/L8 pair matcher.
  Baseline still has no LLM calls; provider/model/local-vs-API remains unselected.
  LLM and synthetic validators are optional planned components, not installed
  dependencies or completed contracts. Explorer sharing consent does not permit
  sending raw tenant data to an LLM; provider payload needs separate approval.
- Validation: 41 Node tests, 13 focused flow HTTP tests, JS syntax, Ruff
  check/format and git diff --check passed. Actual authenticated HTTPS Chromium
  verified all 19 existing block modals, the three LLM modals in both modes,
  keyboard/focus/close behavior, target/LLM deep links and 320/390/768/1440px
  layouts. Zero business API requests, browser errors or external asset requests.
  Reports/screenshots remain in ignored artifacts. No server/tunnel restart,
  new provider, model invocation, labeling, pipeline run or raw-data changes.

## Plan and UI for bounded Agent-assisted labeling - 2026-10-22 UTC+7

- Scope explicitly requested: add the proposed Agent role to plans and web UI,
  not implement an Agent, provider calls, label writes or training. Added
  docs/agent-assisted-labeling-plan.md and links in the architecture, docs index,
  Phase 01 handoff boundary, root README and web guide.
- The plan separates real candidate pairs -> one bounded read-only-tool Agent
  -> deterministic proposal validator -> L4 human review/audit from train-only
  accepted positive anchors -> optional LLM augmentation -> synthetic validator.
  Phase 01 still ends at unlabeled M2 handoff; baseline label=null is unchanged.
- Specify planned Python controller/Pydantic contracts, scoped lookup/evidence/
  comparison tools, tool allowlist, source/tenant/hash checks, budget/timeouts/
  retries/token/cost caps, redacted trace and prompt-injection boundaries. Tools
  and proposal fields are explicitly drafts, not implemented API/schema claims.
  Failures, missing evidence and exhausted budgets do not become forced labels.
- Require separate provider/data-egress approval and held-out-gold isolation;
  self-reported confidence, structural QA or multi-agent agreement cannot
  auto-accept labels. No multi-agent MVP, auto-gold, retraining or entity merge.
- Pilot A/B/C compares human-only, one-shot LLM and bounded Agent. B/C share
  model/revision/policy/snapshot and evidence permissions; measure label quality,
  coverage/unknown/overrides, review effort and cost/latency per correct accepted
  label. No pilot metrics claimed; keep Agent only under predeclared gates.
- Added /flow.html#agent-role navigation/section with three native modal blocks,
  tool/controller constraints and pilot comparison cards. L3 and the technology
  matrix now explicitly name the Agent branch; LLM section explains both roles
  rather than implying LLM only generates synthetic pairs. Reused modal renderer
  and controller; no new assets/routes, dependencies or server/tunnel restart.
- Validation observed: 44 Node UI tests, 13 focused flow HTTP tests, JavaScript
  syntax, Ruff check/format and git diff --check passed. Authenticated HTTPS
  Chromium verified 19 existing block modals, three LLM and three Agent modals
  in both diagram modes, target/LLM/Agent deep links, keyboard/focus/backdrop,
  scroll preservation and 320/390/768/1440px layouts. Zero business API requests,
  browser errors or unexpected external asset requests; screenshots/reports stay
  in ignored artifacts. No model/provider call, labels, raw-data mutation, Git
  commits, branches or remotes.

## LEX00 - lexical v2 contracts - 2026-10-23 UTC+7 - RUNNING

- Authorized scope: LEX00 only, then stop for review. Add versioned experiment
  configuration, development-judgment contracts, fabricated tests and the staged
  implementation plan. No evaluation, normalization, index or retrieval runtime.
- Expected: explicit cross-company scope; immutable v0 contracts/config; reject
  incompatible versions and held-out/test judgments; approved human-reviewed
  development judgments remain separate from unlabeled candidate pairs.
- Grounded in existing catalog contracts, retrieval/query implementation, CLI,
  fixtures, published-baseline documentation and append-only checkpoint rules.
  Existing uncommitted UI/Agent changes are outside this patch and preserved.
- Environment: initial `uv sync --locked` exited 2 because the sandbox could not
  access the shared uv cache. Approved retry exited 0 (19 packages checked).
- Before changes: `uv run --locked pytest tests/test_catalog_contracts.py
  tests/test_contracts.py -q` exited 0: 17 passed. This is contract regression
  evidence, not a full-suite result or matching-quality measurement.
- LEX01-LEX05 NOT_RUN: subsequent stages require separate review; a real-data
  pilot additionally requires explicit approval. No raw data or published
  snapshot was opened, modified or rehashed during this checkpoint.

### LEX00 verification - 2026-10-23 UTC+7 - PASS / WAITING_REVIEW

- Added a separate lexical contracts package, versioned experiment JSON, staged
  docs plan/index link and 64 fabricated contract tests. No runtime command,
  index builder, normalization, fusion, evaluator or real-data run was added.
- Observed versus expected: cross-company scope is mandatory; incompatible
  versions, protocol drift, same-company/self judgments, duplicates, conflicting
  reverse labels and inconsistent record scope/hash are rejected. Human-reviewed
  development judgments round-trip; held-out/test purpose, provisional approval,
  missing reviewer/approval metadata and raw-row extra fields are rejected.
- Source/status/hash and approval metadata are declarations only. Comparing them
  with files, approved access/policy and actual catalog records remains NOT_RUN
  until the appropriate runtime stage. Schema validity does not prove gold
  correctness or grant approval to the current provisional domain policy.
- Initial patch-launcher attempts failed on stdin/argument quoting and a Python
  wrapper delimiter; failed attempts made no partial edits. Corrected the UTF-8
  apply_patch invocation, without replacing it with direct filesystem writes.
- First validation: 80 passed, 1 failed; Ruff lint passed, format check exited 1.
  A test supplied a JSON timestamp through strict Python-object validation;
  corrected all JSON gold tests to use JSON validation so intended rejection
  checks are not masked by datetime errors. Applied Ruff's one wrapping change.
- Final focused command: `uv run --locked pytest tests/test_lexical_contracts.py
  tests/test_catalog_contracts.py tests/test_contracts.py -q`, exit 0: 81 passed
  (64 new lexical tests and 17 existing contract tests).
- Additional full regression: `uv run --locked pytest`, exit 0: 263 passed,
  1 skipped in 43.18 seconds. Skip is the existing Windows symlink-permission
  test, not a lexical or matching-quality skip.
- `uv run --locked ruff check .`, exit 0. `uv run --locked ruff format --check
  src/entity_matching/lexical tests/test_lexical_contracts.py`, exit 0: all three
  changed/new Python files already formatted. `git diff --check`, exit 0.
- SHA-256 comparison against the pre-change readings confirms unchanged v0
  config, catalog contracts, foundation and pipeline files. This is source-file
  integrity evidence, not a revalidation of business data or the published
  snapshot; the existing whole-source code lock is not claimed unchanged.
- No real approval/gold file, business labels, provider/model calls, raw-data
  changes, baseline resume, snapshot replacement, commits, branches or remotes.
  Existing unrelated uncommitted work remains intact.
- STOP: LEX00 complete and waiting for user review. LEX01-LEX05 NOT_RUN by design;
  do not implement the evaluation harness or run a pilot until separately approved.

### LEX00 review clarification - 2026-10-23 UTC+7 - OUTPUT SCHEMA FROZEN

- User clarified that only the process may change, not the downstream/training
  output schema. Updated the staged plan to make this a compatibility gate.
- Observed: CandidatePair/PairBundle and the v0 exporter remain unchanged. Keep
  candidate_pair.v1, pair_bundle.v1, filenames, all existing keys/types and nested
  retrieval/evidence structures; do not add lexical-specific training fields.
- New LEX00 schemas are internal experiment config/locks and external development
  evaluation input, not replacement training output. Existing handoff remains
  unlabeled; no labeled training snapshot is implemented or claimed.
- Planned implementation: per-channel diagnostics stay in separate internal
  artifacts. Preserve lower_is_better using negative fused RRF for exported
  fusion scores, and identify the method truthfully in the existing method field.
  Changed candidates/ranks/scores do not imply the same quality or score scale.
- LEX04 must test exact output keys/types and old-model compatibility, including
  retrieval objects whose existing list[dict] type alone cannot enforce keys.
- This clarification changes documentation only; no Python/config/schema/runtime
  edits or real-data work. Python tests NOT_RUN again because code did not change;
  the preceding observed test results remain historical evidence. LEX01-LEX05
  remain NOT_RUN and require review; no permission to advance was inferred.

### LEX00 review clarification - 2026-10-23 UTC+7 - VERSIONED OUTPUT ISOLATION

- User confirmed separate output per retrieval version to preserve datasets for
  later training comparisons. Recorded version/run isolation in the staged plan.
- Planned layout: keep the published v0 baseline unchanged; new output uses
  data/experiments/<retrieval_version>/<run_id>/, with a sibling run_id.partial
  until QA/publication. Current experiment namespace is catalog_lexical_v2.
- Re-running a version creates a new run. Existing complete output must not be
  overwritten or deleted; explicit resume is limited to the matching partial
  run with unchanged source/config/code/policy locks. No automatic data switch.
- Dataset/retrieval version is not schema version: retain existing pair/bundle
  schemas and keep extra run lineage in separate internal metadata. LEX04 must
  cover overwrite rejection, version/run isolation and resume-lock mismatch.
- Future training must pin dataset version/run and manifest hash plus labeling,
  split and training protocol/config/seed for interpretable comparisons. This
  is a recorded requirement, not a new training/split implementation.
- Documentation-only clarification; no dataset/output directory created, no
  Python/config changes or real-data work. Python tests NOT_RUN again because
  code is unchanged. LEX01-LEX05 still await separate review/approval.

## Approved candidate-to-gold cascade: plans and UI - 2026-10-23 UTC+7 - RUNNING

- User approved the specific cascade and requested plan/checkpoint plus web UI:
  locked snapshot/policy/access -> deterministic retrieval -> pairs/evidence ->
  compare tools -> one-shot LLM -> routing -> simple bypass / bounded read-only
  Agent for difficult pairs -> independent validator -> human review/adjudication
  -> QA/gold release -> immutable versioned output.
- Scope is documentation and explanatory UI only. No labeling/Agent runtime,
  provider calls, real-data pilot, label writes, new output schema or LEX01 work.
- Grounded in existing plans, renderer/controller/CSS, Node and HTTP tests.
  Before edits, all 44 Node UI tests passed; recorded v0 core/config file hashes
  for an unchanged-source comparison. Existing uncommitted checkpoint and lexical
  plan changes are preserved. Scope/hash failures must block rather than escalate.
- Expected: visible branch/rejoin, per-block modals, one-shot explicitly uses LLM;
  simple pairs still go through validator/human/QA. Gold approval is not delegated
  to Agent; unknown/failure cannot become forced negatives. New info stays in
  internal artifacts, not candidate schema; complete output never overwritten.

### Approved cascade verification - 2026-10-23 UTC+7 - PASS / WAITING REVIEW

- Observed: docs/candidate-to-gold-flow.md is the approved flow reference. Linked
  the README/docs index and aligned lexical, Phase 01, architecture and Agent
  plans plus ui/WEB.md. Updated the explanatory UI at
  /flow.html#candidate-to-gold, including 12 step modals, alternative simple/hard
  branches and their common validator/human/QA path. No backend route added.
- Preserved candidate_pair.v1/pair_bundle.v1 keys, types, nullability and null
  labels. Proposal/review/gold metadata remain separate planned artifacts;
  train/test gold exporter contracts need separate approval. Documented per-
  version/per-run output, partial/QA gates and rejection of complete overwrite.
- PASS: node --check ui/flow.js and node --check ui/flow-app.js; exit 0 each.
- PASS: node --test --test-reporter=spec tests/ui.test.cjs; 50 passed, exit 0.
  Six new tests cover cascade order, branches, modal contracts, authority,
  unchanged output boundaries and controller allowlisting/no API calls.
- PASS: uv sync --locked; exit 0. Initial sandbox attempt failed on cache
  permissions (exit 2); approved retry used the existing external uv cache.
- PASS: uv run --locked pytest tests/test_web.py -k flow; 13 passed,
  70 deselected, exit 0. Full uv run --locked pytest: 263 passed, 1 skipped,
  exit 0; skip is the OS-permission-dependent symlink test.
- PASS: uv run --locked ruff check . and
  uv run --locked ruff format --check tests/test_web.py; exit 0 each.
- PASS: node artifacts/cascade_flow_smoke.mjs; exit 0 after approved retry for
  external local Chromium/tool paths (initial sandbox EPERM). Static fabricated
  loopback fixture only: widths 320/390/768/1440, 48 step-modal checks,
  keyboard/focus/close behavior, baseline/target switching and no page overflow.
  Observed zero page errors, external page requests or API calls. Screenshots
  visually reviewed; ignored local smoke artifacts are not dataset output.
  Public HTTPS deployment NOT_RUN; this does not claim live-site verification.
- Corrections: a combined edit needed a narrower exact-context patch; no runtime
  behavior changed by that correction. First expanded Node run was 49/50 because
  an existing L3 title assertion was stale; updated it, then reran all 50 passing.
- PASS: git diff --check, exit 0. New flow doc checked separately using
  git diff --no-index --check -- NUL docs/candidate-to-gold-flow.md: exit 1
  denotes added content; no whitespace diagnostics. Published v0 config and
  catalog contracts/foundation/pipeline SHA-256 match the pre-edit capture.
- NOT_RUN: labeling/model/Agent runtime, provider calls, real-data retrieval,
  gold creation, training, snapshots, migrations and deployment. No commit,
  branch, remote or automatic downstream promotion. Existing history retained.
- STOP: this plan/UI increment is complete and waiting for user review.
  LEX00 remains complete/waiting review; LEX01-LEX05 remain NOT_RUN. Approval
  of the cascade is not approval to start the next lexical stage or pilot.

## UI-R01 - Readability and progressive disclosure - 2026-10-23 UTC+7 - PASS / WAITING REVIEW

- Scope: reduce visible prose and increase typography, prioritizing the recently
  approved Flow page and shared Explorer styles. No pipeline/data contract changes.
- Expected: primary cascade visible first; secondary explanations available on
  demand; larger readable copy; preserve safety gates, modal access and deep links.
- Observed: shorter heading/warning, two implementation-status cards, compact
  cascade steps with one-sentence summaries and no repeated per-step badges/chips.
  Agent/augmentation/architecture/stack/handoff/sources are native closed details;
  output rules have a separate disclosure, with three key principles always shown.
  Detailed input/output/evidence gates remain in the existing escaped modals.
- Explorer: shortened introduction and baseline warning; file guide starts closed
  so records take priority. Shared content/modal text is 16px at default settings,
  block headings 18-20px, metadata 12-14px, with rem-based small typography.
  Mobile viewer headings/buttons stack instead of squeezing the file title.
- PASS: node --check ui/flow.js and node --check ui/flow-app.js, exit 0 each;
  node --test --test-reporter=spec tests/ui.test.cjs, 52 passed, exit 0.
  Added progressive-disclosure/typography checks and updated intentional copy
  assertions; existing contract, escaping, authority and privacy tests remain.
- PASS: uv sync --locked, exit 0; focused pytest tests/test_web.py -k flow,
  13 passed/70 deselected, exit 0. Final uv run --locked pytest tests/test_web.py,
  83 passed, exit 0; uv run --locked ruff check ., exit 0.
- PASS: node artifacts/cascade_flow_smoke.mjs, exit 0: 48 modal checks over
  320/390/768/1440px; keyboard/focus/close and baseline/target switching intact;
  zero flow API requests, external page requests or page errors.
- PASS: node artifacts/readability_smoke.mjs, exit 0: Flow/Explorer/demo across
  the same four widths, no page horizontal overflow. Seven disclosures work by
  Enter/Space; direct hashes, changed hashes and same-hash reopening work.
  Flow also passes 200% text sizing with modal copy scaling. Explorer uses only
  fabricated masked API responses. Default Flow main text measures 470 whitespace-
  separated tokens; this is an operational UI count, not a usability benchmark.
  Desktop/mobile screenshots reviewed; reports/screenshots/helpers stay ignored.
- Corrections: Windows patch argument length and unsupported numbered diff hunks
  required smaller native apply_patch batches; failed attempts did not edit files.
  Two old Node text/layout expectations were updated, then all 52 passed.
  Browser found 200%-text overflow at 320px; fixed heading min-width, text wrapping
  and breadcrumb layout. A fixture token initially failed the existing format
  guard; corrected only the fabricated token, not production authentication.
- PASS: git diff --check, exit 0. No tracked Python implementation edits in this
  increment; Python format check and full pytest NOT_RUN again (HTTP suite run).
- NOT_RUN: public deployment/live URL verification, real-data reading/pilot,
  model/provider calls, labeling, training or release. Output schema, null labels,
  source immutability, masking and version/run isolation remain unchanged.
- STOP: UI-R01 ready for user review. LEX00 still waits review; LEX01-LEX05 remain
  NOT_RUN. No commit, branch, remote or downstream promotion.

## LEX01 - development evaluation harness - 2026-10-24 UTC+7 - PASS / WAITING_REVIEW

- Authorized scope: LEX01 only after the user reported LEX00 review complete. Add a
  pure in-memory metric harness over fabricated rankings and development gold, then
  stop. No views, index, retrieval, CLI, file/DB I/O, real data or provider calls.
- Expected: recall at K=10/20/50 matches hand calculation; unknown and non_match are
  never counted as positives or negatives in recall; missing, invalid, mismatched or
  positive-free gold yields NOT_RUN with a generic reason and no metrics.
- Added `entity_matching.lexical.evaluation` (ranking input models, report models,
  `evaluate_development_rankings`) and 34 fabricated tests in
  `tests/test_lexical_evaluation.py`. Candidate/pair schemas and v0 code unchanged.
- Observed: hand-calculated micro/macro recall, query hit rate and judged/unjudged
  coverage match at each K; moving a positive across the K=10 boundary changes only
  the affected prefixes; judgment order does not change the report. Gold missing,
  malformed bytes, held-out/test purpose, provisional policy, same-company, conflicting
  or extra-field judgments report gold_invalid; snapshot or policy lock drift report
  source_mismatch/policy_mismatch; no match judgment reports no_approved_positives;
  a positive query without a ranking reports rankings_incomplete and scope drift
  reports rankings_inconsistent. An empty ranking for a judged query counts as a miss.
- Reports carry only counts, the method label and gold ID; tests assert no entity or
  scope identifiers or raw gold bytes appear. The report states that recall covers
  approved positives only and is not corpus-wide recall. These are harness behaviors on
  fabricated data, not retrieval quality measurements.
- Not claimed: gold correctness, reviewer independence or leakage; record hash/scope
  checks against the real catalog remain NOT_RUN until the runtime stage.
- Commands (project .venv invoked directly because uv could not open its shared cache
  under the sandbox, so the `uv run --locked` form was not run this increment):
  focused pytest 34 passed; `ruff check .` passed; `ruff format --check` initially
  flagged the two new files for blank lines, applied ruff format, then passed;
  `git diff --check` exit 0; full pytest 297 passed, 1 skipped (existing Windows
  symlink permission skip).
- Correction: the apply_patch launcher dropped double quotes and truncated multi-line
  arguments; failed attempts made no partial edits. A temporary probe file was created
  and deleted. Patches were then applied through the same patch tool with escaped
  quotes and smaller batches.
- NOT_RUN: LEX02-LEX05, real-data pilot, retrieval, labeling, training, deployment. No
  commit, branch or remote.
- STOP: LEX01 complete and waiting for user review; LEX02 not started.
## LEX02 - lexical views and index code - 2026-10-24 UTC+7 - CODE_WRITTEN / NOT_EXECUTED

- Authorized scope: LEX01 reviewed by the user; LEX02 code generation only. The user
  will run every command. No pytest, ruff, format check, build or other command that
  executes the new code was run by the agent, so nothing here is a PASS.
- Added `entity_matching.lexical.views` (accent-folded view: replace d-stroke, NFD,
  drop combining marks, NFC; digits/models/packs untouched; FTS match-expression
  builder) and `entity_matching.lexical.index` (builds a separate SQLite FTS5 index
  with one channel table per view, tokenizer `unicode61 remove_diacritics 0`).
- Design: the source catalog is opened read-only and hashed before and after the build;
  a digest mismatch with the locked catalog hash, a changed source, an empty catalog or
  a workspace equal to, inside or containing the source directory is refused. Output is
  written to `lexical.sqlite3.building` then renamed; existing output or leftovers are
  refused, never overwritten. Failures are generic and carry no record content.
  `verify_lexical_index` rechecks version, tokenizer, count, per-record folding, views
  digest and per-channel coverage.
- Added fabricated tests `tests/test_lexical_views.py` and `tests/test_lexical_index.py`
  covering Unicode composition, d-stroke, digit/model/pack preservation, channel
  differences, determinism, source immutability, overwrite/overlap/lock refusals,
  cleanup, tamper detection and error privacy. They are written but NOT_RUN.
- Review-by-reading only: assumptions not verified by execution include FTS5 external
  content rebuild/integrity-check behavior, `_docsize` shadow-table coverage check,
  sqlite error types on corrupt files and Ruff formatting of the new files.
- Existing v0 code, configs, published snapshot and real data untouched; the real corpus
  was not opened and no index was built. No output schema change. LEX03-LEX05 NOT_RUN.
- Expected user verification: `uv run --locked pytest tests/test_lexical_views.py
  tests/test_lexical_index.py`, `uv run --locked ruff check .`, `ruff format --check`
  on the new files and `git diff --check`, then the full pytest suite.
- STOP: LEX02 code awaits user execution and review; LEX03 not started.
## LEX03 - two-channel retrieval, fusion and pair dedup code - 2026-10-24 UTC+7 - CODE_WRITTEN / NOT_EXECUTED

- Authorized scope: LEX03 code generation only, same as LEX02. The user runs all
  commands. The agent ran no pytest, ruff, format check or retrieval; nothing below is a
  PASS. LEX02 also remains unexecuted, and LEX03 depends on its index.
- Added `entity_matching.lexical.retrieval`: `LexicalRetriever` verifies then opens the
  LEX02 index read-only; per channel it takes the BM25 top-50 after excluding the query's
  own company in SQL (before the limit), with entity-ID tie-break; `fuse_channels` sums
  exact `Fraction(1, 60+rank)` over channels that returned the candidate, ignores BM25
  scores, breaks ties by entity ID and truncates to output K=50. Exported score is the
  negative fused RRF (`lower_is_better`); method keeps `bm25_dual_channel_rrf`; per-channel
  rank/score stay in an internal `channels` field.
- Added `entity_matching.lexical.pairs`: `dedupe_pairs` collapses A->B and B->A into one
  undirected, unlabeled pair (`label` None, `label_status` unlabeled) with per-direction
  provenance (rank, score, method, K, channel evidence); output order is independent of
  input order. `to_ranking_set` adapts retrievals to the LEX01 `RankingSet`.
- These are new internal experiment models. They are NOT `candidate_pair.v1` or
  `pair_bundle.v1`, and nothing writes files or touches v0 code; mapping to the frozen
  v0 output schemas and key/type regression is deferred to LEX04.
- Added fabricated tests `tests/test_lexical_retrieval.py` and `tests/test_lexical_pairs.py`
  (hand-computed RRF, tie-break, same-company exclusion, accent channel recovery, output
  cap, determinism, unknown-query privacy, tampered index, reverse-hit dedup, scope drift).
  They are written but NOT_RUN.
- Review-by-reading only. Unverified assumptions: FTS5 `rank` equality for identical
  documents (cap/tie test), FTS5 behavior when a query matches nothing, strict-mode
  validation of nested dict payloads in the pair tests, and Ruff format/lint of new files.
- Real corpus not opened; no index built; v0, published snapshot and configs unchanged.
  LEX04-LEX05 NOT_RUN. No commit, branch or remote.
- Expected user verification: `uv run --locked pytest tests/test_lexical_views.py
  tests/test_lexical_index.py tests/test_lexical_retrieval.py tests/test_lexical_pairs.py`,
  `uv run --locked ruff check .`, `uv run --locked ruff format --check` on new files,
  `git diff --check`, then full pytest.
- STOP: LEX03 code awaits user execution and review; LEX04 not started.
## LEX04 - lexical run pipeline, export and CLI code - 2026-10-25 UTC+7 - CODE_WRITTEN / NOT_EXECUTED

- Authorized scope: LEX04 code generation only; the user runs every command. The agent
  ran no pytest, ruff, format check, CLI command or build. Nothing below is a PASS. LEX02
  and LEX03 also remain unexecuted and LEX04 depends on both.
- Added `entity_matching.lexical.pipeline` and two CLI commands, `build-lexical-run` and
  `evaluate-lexical-run`. Build reads a published v0 snapshot read-only, verifies its
  manifest and the catalog/query-selection digests, and writes
  `data/experiments/catalog_lexical_v2/<run_id>.partial` then renames to `<run_id>`.
  It refuses unsafe run IDs, existing complete runs, workspace overlap with the snapshot,
  non-identity policy, a changed snapshot and a changed lock on resume.
- Locks: source snapshot (manifest/catalog/query-selection hashes), config, lexical code
  and policy are written to `lock.json`; resume must match exactly. Pilot selection is the
  first 20 per stratum in v0 selection order, at most 100, no backfill, stored and
  re-checked on resume. Queries are checkpointed one by one in `results.sqlite3`.
- Output compatibility: `candidate_pairs.jsonl`, `pair_bundles.jsonl` and
  `retrieval_hits.jsonl` are written with the existing v0 models and key sets
  (`candidate_pair.v1`, `pair_bundle.v1`, `retrieval` objects with the original seven
  keys, `label` null, `lower_is_better`, score = negative fused RRF). `verify_outputs`
  rejects added or missing keys, wrong types and count mismatches before publication.
  Per-channel ranks, lock and evaluation report live only in internal artifacts
  (`lexical_retrievals.jsonl`, `lock.json`, `evaluation_report.json`).
- Evaluation: `evaluate_run` verifies every artifact digest in the run manifest, then
  applies the LEX01 harness; missing, invalid or mismatched gold yields NOT_RUN. Errors in
  both commands are generic and carry no records, paths or chained exceptions.
- Added `tests/test_lexical_pipeline.py` (fabricated snapshot built by the existing v0
  fixtures; isolation, schema key/type regression, pause/resume determinism, lock drift,
  tamper detection, failure sanitization, gold scoring, CLI). Written, NOT_RUN. The docs
  plan has a short LEX04 command section.
- Review-by-reading only. Unverified: Ruff lint/format of all new code and tests; the
  session-scoped v0 snapshot fixture and `shutil.copytree` copying SQLite artifacts; that
  the v0 fixture yields hits with distinct pairs so the dedup/gold tests find a candidate;
  FTS5 behavior carried over from LEX02/LEX03; `retrieve_many` unused by the pipeline.
- Known scope limits: the run uses the v0 snapshot's catalog and query selection as is;
  it does not compare against v0 K=10 results (LEX05 reporting). Training-run pinning,
  v0-vs-v2 diff reporting and real-data execution are NOT_RUN. No commit or branch.
- Expected user verification: `uv sync --locked`; `uv run --locked pytest
  tests/test_lexical_pipeline.py`, then all lexical tests, then full `uv run --locked
  pytest`; `uv run --locked ruff check .`; `ruff format --check` on new/changed files;
  `git diff --check`. Do not point `build-lexical-run` at the real snapshot until LEX05
  is approved.
- STOP: LEX04 code awaits user execution and review; LEX05 not started.
## LEX05 - pilot comparison report code - 2026-10-25 UTC+7 - CODE_WRITTEN / NOT_EXECUTED

- Authorized scope: LEX04 reviewed by the user; LEX05 code generation only. The user
  runs every command. The agent ran no pytest, ruff, format check or retrieval; nothing
  below is a PASS. LEX02, LEX03 and LEX04 also remain unexecuted and LEX05 depends on
  all three.
- Added `entity_matching.lexical.report` with `build_pilot_report`, `PilotReport`,
  `PrefixComparison`, `StratumSummary` and `ChannelCoverage`. The function reads a
  complete lexical run (verified by the LEX04 `verify_run` gate), loads
  `lexical_retrievals.jsonl` and `pilot_selection.jsonl`, computes per-K candidate-set
  counts and optionally compares against the v0 baseline `candidate_pairs.jsonl`.
- Comparison design: v0 baseline pairs are matched to pilot queries by the directed
  retrieval references inside each `candidate_pair.v1` row; no join by repeated name.
  A missing or unreadable v0 file yields `v0_baseline_compared=False` and all v0 fields
  None; this is not an error. Missing v0 entry for a query is treated as an empty set.
- Quality evaluation is optional and uses the existing LEX01 harness
  (`evaluate_development_rankings`). No gold → `evaluation.status = NOT_RUN /
  gold_missing`; invalid gold → `gold_invalid`; no approved positives → `not_run`.
  The report itself is always `operational_counts_only_not_matching_quality`.
- Added CLI command `report-lexical-run` to `cli.py`:
  `emlab report-lexical-run --run-dir <run> [--snapshot-dir <v0>] [--gold <file>]`.
  Exit code 0 when complete (evaluation COMPLETED or not provided with gold);
  exit code 2 when evaluation is NOT_RUN; exit code 1 on any error.
- Added `tests/test_lexical_report.py` with 23 fabricated tests covering: schema
  version and method, operational counts against manifest, prefix comparisons with and
  without baseline, set-arithmetic invariants (shared + exclusive = union), overlap rate
  bounds, stratum totals, channel coverage, evaluation COMPLETED/NOT_RUN paths, error
  propagation for missing/partial/tampered run, privacy (no entity IDs or scope IDs in
  report JSON), and graceful fallback for missing or corrupt v0 baseline file. Written,
  NOT_RUN.
- Review-by-reading only. Unverified assumptions: Ruff lint/format of the two new files;
  that the fabricated catalog produces at least one retrieval with candidates (otherwise
  the gold tests are skipped); exact JSON keys of the v0 `candidate_pairs.jsonl` used
  for the retrieval reference join; that `stratum` in `pilot_selection.jsonl` is always
  an int (the pipeline writes it as an int from `QuerySelection.stratum`). The v0 pilot
  stratum comparison uses the full v0 candidate set (not a K-filtered v0 rank list),
  which is noted in the schema comment; this is a design constraint because v0 hits are
  stored as undirected pairs without per-direction ranks.
- Existing v0 code, configs, published snapshot and real data untouched; no index built;
  no output schema change. LEX01-LEX04 remain unexecuted. No commit, branch or remote.
- Expected user verification: `uv sync --locked`; `uv run --locked pytest
  tests/test_lexical_report.py`; `uv run --locked ruff check .`; `uv run --locked ruff
  format --check src/entity_matching/lexical/report.py tests/test_lexical_report.py
  src/entity_matching/cli.py`; `git diff --check`; then full `uv run --locked pytest`.
- Do not point `report-lexical-run` at the real snapshot until the real
  `build-lexical-run` pilot has been approved and executed (LEX05 pilot approval is
  separate from LEX05 code review).
- STOP: LEX05 code awaits user execution and review; real pilot NOT_RUN.