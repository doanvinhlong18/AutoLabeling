# Real-catalog cross-company baseline v0

Implementation: Python CLI, strict Pydantic contracts, SQLite staging/FTS5 BM25,
JSONL sidecars, pytest/Ruff. No SQL Server connection, LLM, labels, training or API.

## Purpose and trust boundary

Source run `20261019T111505Z_df67065c` contains catalog records, not invoices or
identity ground truth. Record identity, CompanyID scope and raw fields remain
immutable. Cross-company comparison is an explicit local research task; it does
not authorize trusting a unit/category reference owned by another company.

This document supersedes earlier within-company/pilot-corpus assumptions.
The operational audit is [CHECKPOINTS.md](https://github.com/doanvinhlong18/AutoLabeling/blob/6dc08413ecd78888ea37a0332e04ff57f1d8ec97/CHECKPOINTS.md); source business artifacts stay out of Git.

## Commands

Run from the EntityMatchingLab root after `uv sync --locked`:

```powershell
uv run --locked emlab inspect-catalog --dataset-dir "D:\My Space\Work\crawl-data\data\20261019T111505Z_df67065c"

uv run --locked emlab build-baseline `
  --dataset-dir "D:\My Space\Work\crawl-data\data\20261019T111505Z_df67065c" `
  --output data/baseline/real_catalog_v0 `
  --config configs/baselines/catalog_v0.json `
  --domain-config configs/domains/material_goods.json `
  --stop-after-queries 100

uv run --locked emlab build-baseline `
  --dataset-dir "D:\My Space\Work\crawl-data\data\20261019T111505Z_df67065c" `
  --output data/baseline/real_catalog_v0 --resume --stop-after-queries 1000

uv run --locked emlab build-baseline `
  --dataset-dir "D:\My Space\Work\crawl-data\data\20261019T111505Z_df67065c" `
  --output data/baseline/real_catalog_v0 --resume
```

Exit 0 = complete build or successful preflight; exit 2 = deliberately paused build,
not a complete snapshot; exit 1 = failed validation/execution. CLI errors/counts are
redacted; detailed business records are never printed. An existing complete output
cannot be overwritten: choose a different output for a new run.

`--stop-after-queries` is an absolute progress boundary, not additional queries.
The algorithm/config does not change between 100, 1,000 and the full selected pilot.

## Pipeline / I/O

| Stage | Input | Output / invariant |
|---|---|---|
| Source lock | Complete clone manifest and three artifacts | SHA-256/bytes, source/namespace lock; no partial/path escape |
| Preflight | JSONL plus sorted read-only SQLite scan | Every entity's schema, UUID, source/scope/name/unit/position checked; quarantine reconciled |
| Context/profile | Accepted records and allowlisted lookup columns | One record stays one record; ownership/reference/category-chain flags; aggregate profile |
| Views/evidence | Raw name and resolved unit | NFC/whitespace semantic text, casefold lexical text, source-backed evidence |
| Index | All accepted normalized names | Global SQLite FTS5 corpus, tokenizer `unicode61 remove_diacritics 0` |
| Query pilot | Eligible company-size strata | Stable SHA-256 selection, seed 42, <=2,000/stratum and <=200/company, <=10,000 total |
| Retrieval | Selected names against full corpus | Cross-company top-10 BM25; no random padding or inferred negatives |
| Pairs/bundles | Directed hits and versioned records/evidence | Undirected dedup, provenance in both directions when present, null labels |
| QA/publication | Prepared artifacts and completed retrieval | Counts/FK/span/hash/scope checks, immutable complete manifest |

### Source and quarantine

`inspect-catalog` scans all entity rows, not a sample; its temporary uniqueness index
is disk-backed. `build-baseline` repeats source reconciliation and persists staging.
Malformed JSON/schema/identity/duplicate/mismatched source is a hard failure.
Source quarantine is preserved and never automatically recovered into the corpus.
`source accepted + source quarantine = raw input`; the complete staged corpus must
equal source accepted. Hashes are checked again before publication.

JSONL provenance positions refer to the raw catalog scan, not line numbers after
quarantine. Record hashes cover canonical schema content using sorted compact UTF-8
JSON; file hashes cover exact bytes. Both are versioned independently.

### Context and evidence

The source database is opened with `mode=ro` and `query_only=ON`. New SQLite staging
files are separate. Only names/internal codes, type/status and lookup/specification
context are selected; prices, accounting fields, contacts and organization names are
not copied into the derived payloads. ExtraAttributes is profiled for presence/JSON
parseability, not copied wholesale or used to invent product attributes.

UnitID NULL is missing information. Missing/unverified/cross-owner units cannot
assert trusted evidence; the original raw unit remains available in protected staging.
Category ownership/parent chains/cycles/depth and converted-unit lookups are checked.
Specifications and converted units are stable sidecar lists, never multiplicative joins.

Observed name evidence has Unicode code-point offsets `[0,len(raw_name))`; unit
evidence uses a Unit source reference. No inferred brand/model/pack facts are added.
Shared lookup ownership requires an approved future policy, not an automatic exception.

### Normalization, query selection and ranking

Semantic view: NFC plus whitespace collapse. Lexical view: semantic casefold then NFC.
Diacritics/digits/model/pack text are retained; no unit conversion or record merging.
Query tokens are distinct Unicode letter/number sequences in first-occurrence order,
joined by OR with quoted/escaped tokens. Punctuation may split size/decimal tokens;
the raw text remains intact. Accent-insensitive retrieval is deliberately not v0.

Strata use accepted record counts/company: 1, 2-100, 101-1,000, 1,001-10,000, >10,000.
Stable hash input is canonical `[seed,source_id,scope_id,entity_id]`. Rank at most 200
records per company by hash/ID, then select at most 2,000 per stratum and 10,000 total.
Missing quota is not reassigned; the actual number is normally below 10,000.

Same-company targets are excluded before top-k selection. Ranking is exactly BM25
ascending, entity ID ascending; the optimized native rank cursor consumes all ties at
the k boundary and maintains a bounded top-k list. Reference-SQL tests enforce
equivalence. Scores are lower-is-better, not confidence and not a match threshold.
Empty-token/no-hit queries are abstentions, never negative labels.

## Artifacts and resume

Start with `manifest.json`, `run_summary.json` and `dataset_qa.json` for a
complete published output. `candidate_pairs.jsonl` contains compact candidate
references; `pair_bundles.jsonl` adds source evidence; `retrieval_hits.jsonl` keeps
directed query hits. Source data and preserved `.partial` attempts remain separate.
Run inventories, file sizes and observed execution reports stay local.

Prepared output includes source/config/policy locks, an ingest manifest, protected
`catalog.sqlite3`, dispositions/context/quality/normalized/evidence JSONL sidecars,
aggregate JSON/Markdown profile, lookup report and query selection/manifest.

Runtime uses a separate `retrieval.sqlite3`, atomic progress JSON and benchmark JSONL.
The sealed catalog/sidecars are hashed in `prepared.json`. Resume requires identical
source/config/policy/code fingerprints and prepared artifact hashes. Retrieval commits
every 100 queries; an interrupted batch rolls back. Preparation interrupted before
`prepared.json` cannot resume: use a new output, do not silently adopt partial data.

Do not run IDE auto-format or bulk JSON formatters on generated `data/` or
`artifacts/` files. Even whitespace-only changes to sealed metadata break its byte
hash and correctly block resume/publication. Never change expected hashes to accept
drift. Preserve the changed files and failure audit; restoring accidentally formatted
generated metadata requires proof that the recovered bytes exactly match the
original locked SHA-256 and byte count. Semantic JSON equality alone is insufficient.
Otherwise use a fresh output and rebuild. Source business artifacts stay immutable.

Final output adds retrieval hits, candidate pairs, bundles, dataset QA, run summary
and a complete manifest hashing artifacts. Data is written under `<output>.partial`
and renamed only after QA; complete runs are immutable. A recovered failed attempt
is retained as a hashed historical failure report, not as the final snapshot status.

Raw/derived business output belongs in Git-ignored local storage. Ignore rules do
not provide encryption, access control or retention; protect the output like the source.

## QA, audit and limitations

Required gates: no raw changes, no same-company pairs, no duplicate pair keys,
no broken record/evidence references, no unsupported evidence assertions, and full
count/hash reconciliation. Fixtures are fabricated only for software tests; they are
not part of the business dataset. Existing invoice CLI behavior is regression-tested.

Execution audits stay in Git-ignored local reports or daily journals. Record
commands/exit codes, expected versus observed behavior, failures, hashes and
NOT_RUN reasons there; update progress only from observed checks.

Reports measure corpus/queries/hits/pairs, no-hit rate, evidence availability,
company-size coverage, runtime, peak process memory and output disk. They do not
measure matching precision/recall. This is an exploratory unlabeled pool, not gold
or a train/test benchmark. Future gold requires independent review and lineage/
identity-aware evaluation splits; pilot data is not untouched held-out gold.

Source READ COMMITTED is not a consistent transaction snapshot. Source hash agreement
does not establish business correctness. Provisional sellable-SKU policy permits
retrieval only, not automatic label decisions or gold publication.

## Improvement backlog

1. Approve shared-lookup/unit policy and type/ExtraAttributes codebooks; recover
   quarantine only in a separately audited run with reconciliation.
2. Compare accent-insensitive/char-ngram/exact-key channels and top-k variants on a
   frozen evaluation protocol. Exact-name collision is not a positive label.
3. Add source-grounded brand/model/size/pack extraction with reviewed span evidence.
4. Implement rule proposals with match/non_match/unknown after identity-policy approval;
   retrieval scores are not truth and missing information is not contradiction.
5. Add independent verification, review/adjudication, frozen-pool audit and HOLD/release;
   accepted weak proposals remain distinct from gold.
6. Only then consider approved LLM/semantic retrieval/larger pilots/training, with
   privacy budgets, leakage isolation and verified targets for Recall@k evaluation.
