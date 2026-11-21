"""Durable raw pool: full-catalog forward top-5, then reverse top-5. No label inference."""

import hashlib
import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Literal

from pydantic import Field

from entity_matching.annotation.catalog_choice import CatalogEntry, SourceRecord
from entity_matching.annotation.catalog_choice_pilot import interleave_strata
from entity_matching.annotation.contracts import AnnotationContract
from entity_matching.catalog.source import digest_file, encoded


class PoolConfig(AnnotationContract):
    schema_version: Literal["catalog_roundtrip_pool.v1"]
    target_groups: int = Field(ge=1, le=100000)
    forward_k: Literal[5] = 5
    reverse_k: Literal[5] = 5
    all_catalog_before_reverse: Literal[True] = True
    seed: int = 20261121
    cross_scope_only: Literal[True] = True
    missing_unit_policy: Literal["flag"] = "flag"
    candidate_text_collision_policy: Literal["review"] = "review"
    history_runs: tuple[str, ...] = ()


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _hash(value):
    return hashlib.sha256(encoded(value)).hexdigest()


class RoundtripPool:
    def __init__(self, directory, binding, config):
        self.root = Path(directory)
        self.root.mkdir(parents=True, exist_ok=True)
        self.config = config
        self.binding = binding
        self.runtime = None
        self.db = sqlite3.connect(self.root / "pool.sqlite3")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY,value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS seeds (
                id TEXT PRIMARY KEY,ordinal INTEGER UNIQUE,source TEXT NOT NULL,stratum TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending');
            CREATE TABLE IF NOT EXISTS raw_queries (
                id TEXT PRIMARY KEY,source TEXT NOT NULL,stratum TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',flags TEXT NOT NULL DEFAULT '[]',
                fingerprint TEXT,alias_of TEXT);
            CREATE UNIQUE INDEX IF NOT EXISTS unique_ready_input
                ON raw_queries(fingerprint) WHERE status='ready';
            CREATE INDEX IF NOT EXISTS raw_status_lookup ON raw_queries(status);
            CREATE INDEX IF NOT EXISTS raw_alias_lookup ON raw_queries(alias_of);
            CREATE TABLE IF NOT EXISTS forward_links (
                seed_id TEXT NOT NULL REFERENCES seeds(id),raw_id TEXT NOT NULL REFERENCES raw_queries(id),
                rank INTEGER NOT NULL,channels TEXT NOT NULL,
                PRIMARY KEY(seed_id,raw_id));
            CREATE INDEX IF NOT EXISTS raw_origin_lookup ON forward_links(raw_id,seed_id);
            CREATE TABLE IF NOT EXISTS reverse_candidates (
                raw_id TEXT NOT NULL REFERENCES raw_queries(id),canonical_id TEXT NOT NULL REFERENCES seeds(id),
                rank INTEGER NOT NULL,channels TEXT NOT NULL,
                label INTEGER CHECK(label IS NULL),PRIMARY KEY(raw_id,canonical_id),UNIQUE(raw_id,rank));
            CREATE TABLE IF NOT EXISTS issues (
                issue_key TEXT PRIMARY KEY,reason TEXT NOT NULL,seed_id TEXT,raw_id TEXT,details TEXT);
        """)
        value = _json({"binding": binding, "config": config.model_dump(mode="json")})
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO meta VALUES ('binding',?)", (value,))
        if self.db.execute("SELECT value FROM meta WHERE key='binding'").fetchone()[0] != value:
            self.db.close()
            raise ValueError("Pool is bound to different sources or configuration")
        self.started = time.monotonic()
        self.last_progress = 0

    def close(self):
        self.db.close()

    def issue(self, reason, seed_id=None, raw_id=None, details=None):
        self.db.execute(
            "INSERT OR IGNORE INTO issues VALUES (?,?,?,?,?)",
            (_hash([reason, seed_id, raw_id, details]), reason, seed_id, raw_id, _json(details)),
        )

    def register(self, seeds):
        if self.binding.get("catalog_population", len(seeds)) != len(seeds):
            raise ValueError("Entire bound catalog is required")
        ids = set()
        with self.db:
            for ordinal, seed in enumerate(seeds):
                entry = seed["entry"]
                if entry.canonical_id in ids:
                    raise ValueError("Duplicate canonical identity in the source frame")
                ids.add(entry.canonical_id)
                self.db.execute(
                    "INSERT OR IGNORE INTO seeds(id,ordinal,source,stratum) VALUES (?,?,?,?)",
                    (entry.canonical_id, ordinal, entry.model_dump_json(), _json(seed["stratum"])),
                )
                actual = self.db.execute(
                    "SELECT ordinal,source,stratum FROM seeds WHERE id=?", (entry.canonical_id,)
                ).fetchone()
                if actual != (ordinal, entry.model_dump_json(), _json(seed["stratum"])):
                    raise ValueError("Registered catalog evidence or order changed")
            if self.db.execute("SELECT count(*) FROM seeds").fetchone()[0] != len(seeds):
                raise ValueError("Registered catalog population differs")

    def stats(self, phase):
        seed_states = dict(self.db.execute("SELECT status,count(*) FROM seeds GROUP BY status"))
        raw_states = dict(
            self.db.execute("SELECT status,count(*) FROM raw_queries GROUP BY status")
        )
        covered = self.db.execute("""
            SELECT count(DISTINCT f.seed_id) FROM forward_links f
            JOIN raw_queries q ON q.id=f.raw_id
            LEFT JOIN raw_queries a ON a.id=q.alias_of
            WHERE q.status='ready' OR a.status='ready'
        """).fetchone()[0]
        return {
            "phase": phase,
            "target_groups": self.config.target_groups,
            "catalog_total": sum(seed_states.values()),
            "catalog_processed": sum(
                value for key, value in seed_states.items() if key != "pending"
            ),
            "seed_states": seed_states,
            "forward_pairs": self.db.execute("SELECT count(*) FROM forward_links").fetchone()[0],
            "unique_raw_queries": sum(raw_states.values()),
            "raw_states": raw_states,
            "clean_groups": raw_states.get("ready", 0),
            "clean_pairs": raw_states.get("ready", 0) * 5,
            "catalog_represented_in_clean_pool": covered,
            "catalog_ids_in_clean_reverse_top5": self.db.execute("""SELECT count(DISTINCT r.canonical_id)
                FROM reverse_candidates r JOIN raw_queries q ON q.id=r.raw_id WHERE q.status='ready'""").fetchone()[
                0
            ],
            "issues": dict(self.db.execute("SELECT reason,count(*) FROM issues GROUP BY reason")),
            "labeling_api_calls": 0,
            "runtime": self.runtime,
        }

    def progress(self, phase, callback=None, force=False):
        now = time.monotonic()
        if force or now - self.last_progress >= 30:
            self.last_progress = now
            report = self.stats(phase)
            report["elapsed_this_session_seconds"] = round(now - self.started, 1)
            temporary = self.root / "progress.partial.json"
            temporary.write_text(_json(report) + "\n", encoding="utf-8")
            os.replace(temporary, self.root / "progress.json")
            if callback:
                callback(report)

    def forward_all(
        self, seeds, forward, blocked_ids, exposed_ids, callback=None, *, map_forward=None
    ):
        self.register(seeds)
        pending = [
            seed
            for seed in seeds
            if self.db.execute(
                "SELECT status FROM seeds WHERE id=?", (seed["entry"].canonical_id,)
            ).fetchone()[0]
            == "pending"
        ]
        results = map_forward(pending) if map_forward else (forward(seed) for seed in pending)
        for seed, hits in zip(pending, results, strict=True):
            entry = seed["entry"]
            if len(hits) > 5:
                raise ValueError("Forward retrieval must return at most five eligible hits")
            with self.db:
                seen = set()
                accepted = 0
                for hit in hits:
                    raw = hit["record"]
                    raw_id = raw.record.entity_id
                    reason = None
                    if raw_id in seen:
                        reason = "duplicate_forward_id"
                    elif raw_id in blocked_ids or raw_id == entry.record.entity_id:
                        reason = "reference_source_or_self"
                    elif raw.record.scope_id == entry.record.scope_id:
                        reason = "same_scope_forward"
                    seen.add(raw_id)
                    if reason:
                        self.issue(reason, entry.canonical_id, raw_id)
                        continue
                    value = raw.model_dump_json()
                    existing = self.db.execute(
                        "SELECT source FROM raw_queries WHERE id=?", (raw_id,)
                    ).fetchone()
                    if existing and SourceRecord.model_validate_json(existing[0]) != raw:
                        self.issue("identity_conflict", entry.canonical_id, raw_id)
                        self.db.execute(
                            "UPDATE raw_queries SET status='quarantined' WHERE id=?", (raw_id,)
                        )
                        continue
                    flags = [] if "trusted_unit_name" in raw.fields else ["missing_unit"]
                    self.db.execute(
                        "INSERT OR IGNORE INTO raw_queries(id,source,stratum,status,flags) VALUES (?,?,?,?,?)",
                        (
                            raw_id,
                            value,
                            _json(seed["stratum"]),
                            "previously_exposed" if raw_id in exposed_ids else "pending",
                            _json(flags),
                        ),
                    )
                    self.db.execute(
                        "INSERT OR IGNORE INTO forward_links VALUES (?,?,?,?)",
                        (entry.canonical_id, raw_id, hit["rank"], _json(hit["channels"])),
                    )
                    accepted += 1
                if accepted < 5:
                    self.issue("fewer_than_five_forward_hits", entry.canonical_id)
                self.db.execute("UPDATE seeds SET status='done' WHERE id=?", (entry.canonical_id,))
            self.progress("forward", callback)
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO meta VALUES ('forward_complete','true')")
        self.progress("forward_complete", callback, True)

    def _reverse_one(self, raw_id, reverse):
        row = self.db.execute(
            "SELECT source,status,flags FROM raw_queries WHERE id=?", (raw_id,)
        ).fetchone()
        if row[1] != "pending":
            return
        raw = SourceRecord.model_validate_json(row[0])
        hits = reverse(raw)
        reason = None
        codes = [hit["canonical_id"] for hit in hits]
        if len(hits) != 5:
            reason = "insufficient_reverse_candidates"
        elif len(set(codes)) != 5:
            reason = "duplicate_reverse_identity"
        entries = []
        for code in codes:
            value = self.db.execute("SELECT source FROM seeds WHERE id=?", (code,)).fetchone()
            if value is None:
                reason = "unknown_reverse_identity"
                break
            entry = CatalogEntry.model_validate_json(value[0])
            entries.append(entry)
            if entry.record.scope_id == raw.record.scope_id:
                reason = "same_scope_reverse"
        with self.db:
            if reason:
                self.issue(reason, raw_id=raw_id)
                self.db.execute("UPDATE raw_queries SET status='quarantined' WHERE id=?", (raw_id,))
                return
            for rank, hit in enumerate(hits, 1):
                self.db.execute(
                    "INSERT INTO reverse_candidates VALUES (?,?,?,?,NULL)",
                    (raw_id, hit["canonical_id"], rank, _json(hit["channels"])),
                )
            texts = [encoded(entry.fields) for entry in entries]
            if len(set(texts)) != len(texts):
                self.issue("candidate_text_collision", raw_id=raw_id, details=codes)
                self.db.execute(
                    "UPDATE raw_queries SET status='review_required' WHERE id=?", (raw_id,)
                )
                return
            fingerprint = _hash(
                [
                    raw.record.scope_id,
                    raw.fields,
                    [(entry.canonical_id, entry.fields) for entry in entries],
                ]
            )
            previous = self.db.execute(
                "SELECT id FROM raw_queries WHERE fingerprint=? AND status='ready'", (fingerprint,)
            ).fetchone()
            if previous:
                self.issue(
                    "duplicate_model_input", raw_id=raw_id, details={"alias_of": previous[0]}
                )
                self.db.execute(
                    "UPDATE raw_queries SET status='duplicate_input',alias_of=? WHERE id=?",
                    (previous[0], raw_id),
                )
                return
            flags = json.loads(row[2])
            origins = {
                row[0]
                for row in self.db.execute(
                    "SELECT seed_id FROM forward_links WHERE raw_id=?", (raw_id,)
                )
            }
            if not origins.intersection(codes):
                flags.append("no_origin_in_reverse_top5")
            self.db.execute(
                "UPDATE raw_queries SET status='ready',fingerprint=?,flags=? WHERE id=?",
                (fingerprint, _json(flags), raw_id),
            )
        return True

    def reverse_after_full_catalog(self, reverse, callback=None):
        if (
            self.db.execute("SELECT 1 FROM seeds WHERE status='pending' LIMIT 1").fetchone()
            or not self.db.execute("SELECT 1 FROM meta WHERE key='forward_complete'").fetchone()
        ):
            raise ValueError(
                "Entire catalog must finish forward retrieval before reverse retrieval"
            )
        self.progress("reverse_coverage", callback, True)
        target = self.config.target_groups

        ready = self.db.execute("SELECT count(*) FROM raw_queries WHERE status='ready'").fetchone()[
            0
        ]

        for (seed_id,) in self.db.execute("SELECT id FROM seeds ORDER BY ordinal").fetchall():
            if ready >= target:
                break
            linked = self.db.execute(
                """SELECT q.id,q.status,a.status FROM forward_links f
                JOIN raw_queries q ON q.id=f.raw_id LEFT JOIN raw_queries a ON a.id=q.alias_of
                WHERE f.seed_id=? ORDER BY f.rank,q.id""",
                (seed_id,),
            ).fetchall()
            if any(status == "ready" or alias == "ready" for _, status, alias in linked):
                continue
            for raw_id, status, _ in linked:
                if status == "pending":
                    ready += bool(self._reverse_one(raw_id, reverse))
                    state = self.db.execute(
                        "SELECT status FROM raw_queries WHERE id=?", (raw_id,)
                    ).fetchone()[0]
                    if state in {"ready", "duplicate_input"}:
                        break
            self.progress("reverse_coverage", callback)
        pending = [
            {"id": raw_id, "stratum": json.loads(stratum)}
            for raw_id, stratum in self.db.execute(
                "SELECT id,stratum FROM raw_queries WHERE status='pending' ORDER BY id"
            )
        ]
        for item in interleave_strata(pending):
            if ready >= target:
                break
            ready += bool(self._reverse_one(item["id"], reverse))
            self.progress("reverse_fill", callback)
        self.progress("complete" if ready == target else "shortfall", callback, True)
        return self.stats("complete" if ready == target else "shortfall")

    def groups(self):
        for raw_id, source, stratum, flags in self.db.execute(
            "SELECT id,source,stratum,flags FROM raw_queries WHERE status='ready' ORDER BY id"
        ):
            raw = SourceRecord.model_validate_json(source)
            candidates = []
            for code, rank, channels, payload in self.db.execute(
                """SELECT r.canonical_id,r.rank,r.channels,s.source
                FROM reverse_candidates r JOIN seeds s ON s.id=r.canonical_id
                WHERE r.raw_id=? ORDER BY r.rank""",
                (raw_id,),
            ):
                entry = CatalogEntry.model_validate_json(payload)
                candidates.append(
                    {
                        "canonical_id": code,
                        "rank": rank,
                        "record": entry.record.model_dump(mode="json"),
                        "fields": entry.fields,
                        "channels": json.loads(channels),
                    }
                )
            yield {
                "schema_version": "catalog_roundtrip_group.v1",
                "group_id": _hash(raw.record.model_dump(mode="json"))[:24],
                "query": raw.model_dump(mode="json"),
                "candidates": candidates,
                "stratum": json.loads(stratum),
                "flags": json.loads(flags),
                "label_status": "unlabeled",
                "answer": None,
                "none_option": "NONE",
                "origin_canonical_ids": [
                    row[0]
                    for row in self.db.execute(
                        """SELECT seed_id FROM forward_links WHERE raw_id=?
                        UNION
                        SELECT f.seed_id FROM raw_queries q JOIN forward_links f ON f.raw_id=q.id
                        WHERE q.alias_of=? ORDER BY seed_id""",
                        (raw_id, raw_id),
                    )
                ],
            }

    def export(self):
        report = self.stats("exported")
        if report["clean_groups"] != self.config.target_groups:
            raise ValueError("Pool target not reached; preserve checkpoint and inspect shortfall")
        groups_path, pairs_path = self.root / "pool_groups.jsonl", self.root / "pool_pairs.jsonl"
        with (
            groups_path.with_suffix(".partial").open("w", encoding="utf-8") as groups,
            pairs_path.with_suffix(".partial").open("w", encoding="utf-8") as pairs,
        ):
            for group in self.groups():
                groups.write(_json(group) + "\n")
                for candidate in group["candidates"]:
                    pairs.write(
                        _json(
                            {
                                "group_id": group["group_id"],
                                "query": group["query"],
                                "candidate": candidate,
                                "label": None,
                                "label_status": "unlabeled",
                            }
                        )
                        + "\n"
                    )
        os.replace(groups_path.with_suffix(".partial"), groups_path)
        os.replace(pairs_path.with_suffix(".partial"), pairs_path)
        with (self.root / "issues.jsonl").open("w", encoding="utf-8") as issues:
            for reason, seed_id, raw_id, details in self.db.execute(
                "SELECT reason,seed_id,raw_id,details FROM issues ORDER BY issue_key"
            ):
                issues.write(
                    _json(
                        {
                            "reason": reason,
                            "seed_id": seed_id,
                            "raw_id": raw_id,
                            "details": json.loads(details),
                        }
                    )
                    + "\n"
                )
        report["cluster_coverage"] = self.cluster_coverage()
        manifest = {
            "schema_version": "catalog_roundtrip_manifest.v1",
            "status": "complete",
            "binding": json.loads(
                self.db.execute("SELECT value FROM meta WHERE key='binding'").fetchone()[0]
            ),
            "summary": report,
            "artifacts": {
                name: digest_file(self.root / name)
                for name in ("pool_groups.jsonl", "pool_pairs.jsonl", "issues.jsonl")
            },
        }
        path = self.root / "manifest.partial.json"
        path.write_text(_json(manifest) + "\n", encoding="utf-8")
        os.replace(path, self.root / "manifest.json")
        return report

    def cluster_coverage(self):
        result = []
        for stratum, total in self.db.execute(
            "SELECT stratum,count(*) FROM seeds GROUP BY stratum"
        ):
            covered = self.db.execute(
                """SELECT count(DISTINCT s.id) FROM seeds s
                JOIN forward_links f ON f.seed_id=s.id JOIN raw_queries q ON q.id=f.raw_id
                LEFT JOIN raw_queries a ON a.id=q.alias_of
                WHERE s.stratum=? AND (q.status='ready' OR a.status='ready')""",
                (stratum,),
            ).fetchone()[0]
            result.append(
                {
                    "stratum": json.loads(stratum),
                    "catalog_total": total,
                    "catalog_represented": covered,
                }
            )
        return result
