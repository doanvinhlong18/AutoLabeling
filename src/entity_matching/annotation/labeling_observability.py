"""Persist measured processing phases/pair latency; no fabricated historical timing."""

import math
import statistics
import threading
import time
from collections import Counter
from contextlib import contextmanager
from datetime import UTC, datetime

from entity_matching.annotation.attribute_tools import ExtractionCache


class SharedExtractionCache(ExtractionCache):
    """One phase, pinned batch/profile; the base cache retains scope/evidence identity."""

    def __init__(self):
        super().__init__()
        self.lock = threading.Lock()
        self.requests = self.hits = self.misses = self.failures = 0

    def extract(self, *args, **kwargs):
        with self.lock:
            self.requests += 1
            before = len(self._entries)
            try:
                result = super().extract(*args, **kwargs)
            except (ValueError, TypeError, KeyError, AttributeError):
                self.failures += 1
                raise
            if len(self._entries) == before:
                self.hits += 1
            else:
                self.misses += 1
            return result

    def metrics(self):
        with self.lock:
            return self.requests, self.hits, self.misses, self.failures, len(self._entries)


def initialize_observations(db):
    db.execute("""CREATE TABLE IF NOT EXISTS pair_observations(
        item_sha256 TEXT PRIMARY KEY,queue_seconds REAL,wall_seconds REAL,
        call_seconds REAL,controller_seconds REAL,completed_at TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS execution_phases(
        seq INTEGER PRIMARY KEY,started_at TEXT,workers INTEGER,processing_seconds REAL,
        new_calls INTEGER,cache_requests INTEGER,cache_hits INTEGER,cache_misses INTEGER,
        cache_failures INTEGER,cache_entries INTEGER,completed INTEGER)""")


def observe_pair(db, item_sha, queued, started, finished):
    calls = db.execute(
        "SELECT COALESCE(SUM(elapsed_seconds),0) FROM calls WHERE item_sha256=?", (item_sha,)
    ).fetchone()[0]
    wall = max(0.0, finished - started)
    queue = max(0.0, started - queued)
    previous = db.execute(
        "SELECT queue_seconds,wall_seconds FROM pair_observations WHERE item_sha256=?", (item_sha,)
    ).fetchone()
    if previous is not None:
        queue += previous[0]
        wall += previous[1]
    db.execute(
        "INSERT INTO pair_observations VALUES(?,?,?,?,?,?) ON CONFLICT(item_sha256) DO UPDATE SET queue_seconds=excluded.queue_seconds,wall_seconds=excluded.wall_seconds,call_seconds=excluded.call_seconds,controller_seconds=excluded.controller_seconds,completed_at=excluded.completed_at",
        (
            item_sha,
            queue,
            wall,
            calls,
            max(0.0, wall - calls),
            datetime.now(UTC).isoformat(),
        ),
    )


@contextmanager
def execution_phase(db, *, workers, cache):
    start = time.monotonic()
    calls_before = db.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
    with db:
        seq = db.execute(
            "INSERT INTO execution_phases(started_at,workers,completed) VALUES(?,?,0)",
            (datetime.now(UTC).isoformat(), workers),
        ).lastrowid
    complete = False
    try:
        yield
        complete = True
    finally:
        calls_after = db.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
        with db:
            db.execute(
                "UPDATE execution_phases SET processing_seconds=?,new_calls=?,cache_requests=?,"
                "cache_hits=?,cache_misses=?,cache_failures=?,cache_entries=?,completed=? WHERE seq=?",
                (
                    time.monotonic() - start,
                    calls_after - calls_before,
                    *cache.metrics(),
                    int(complete),
                    seq,
                ),
            )


def distribution(values):
    values = sorted(values)
    return {
        "observations": len(values),
        "p50": statistics.median(values) if values else None,
        "p95": values[math.ceil(0.95 * len(values)) - 1] if values else None,
    }


def observation_report(db):
    rows = list(
        db.execute(
            "SELECT queue_seconds,wall_seconds,call_seconds,controller_seconds FROM pair_observations"
        )
    )
    phases = list(
        db.execute(
            "SELECT workers,processing_seconds,new_calls,cache_requests,cache_hits,cache_misses,cache_failures,cache_entries,completed FROM execution_phases"
        )
    )
    pair = {
        key: distribution([r[index] for r in rows])
        for index, key in enumerate(
            ("queue_seconds", "wall_seconds", "call_seconds", "controller_seconds")
        )
    }
    roles = {}
    for role in ("annotator", "agent"):
        durations = list(db.execute("SELECT elapsed_seconds FROM calls WHERE role=?", (role,)))
        roles[role] = distribution([r[0] for r in durations if r[0] is not None]) | {
            "missing_elapsed_calls": sum(r[0] is None for r in durations)
        }
    by_status = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pairs'").fetchone():
        for status, duration in db.execute(
            "SELECT p.status,o.wall_seconds FROM pair_observations o JOIN pairs p USING(item_sha256)"
        ):
            by_status.setdefault(status, []).append(duration)
    return {
        "pair": pair,
        "pair_wall_by_final_status": {s: distribution(v) for s, v in by_status.items()},
        "role_call_seconds": roles,
        "processing_wall_seconds_sum": sum(p[1] or 0 for p in phases),
        "phases_with_calls_processing_wall_seconds_sum": sum(p[1] or 0 for p in phases if p[2]),
        "workers_seen": sorted({p[0] for p in phases}),
        "phase_count": len(phases),
        "interrupted_phases": sum(not p[8] for p in phases),
        "extraction_cache": {
            "scope": "execution_phase_within_pinned_run",
            **{
                key: sum(p[index] or 0 for p in phases)
                for key, index in (
                    ("requests", 3),
                    ("hits", 4),
                    ("misses", 5),
                    ("failures", 6),
                    ("entries_loaded_sum", 7),
                )
            },
        },
        "time_to_first_token": None,
        "basis": "processing_excludes_setup_verification_and_export;queue_is_submission_to_worker_start;pair_wall_excludes_queue_and_final_commit;p95_nearest_rank;legacy_missing_not_backfilled",
    }


def stage_report(db, total_pairs):
    result = {}
    for role in ("annotator", "agent"):
        rows = list(
            db.execute(
                "SELECT item_sha256,stage_call_index,turn_attempt,code FROM calls WHERE role=? ORDER BY seq",
                (role,),
            )
        )
        first = [r for r in rows if r[1] == 1]
        entered = len({r[0] for r in rows})
        accepted_first = sum(r[3] == "accepted" for r in first)
        result[role] = {
            "fixed_denominator": total_pairs,
            "entered_pairs": entered,
            "not_entered_pairs": total_pairs - entered,
            "first_pass_accepted": accepted_first,
            "first_pass_not_success_over_fixed_denominator": total_pairs - accepted_first,
            "first_pass_failure_codes": dict(Counter(r[3] for r in first if r[3] != "accepted")),
            "final_accepted_pairs": len({r[0] for r in rows if r[3] == "accepted"}),
            "retry_calls": sum(r[2] is not None and r[2] > 1 for r in rows),
            "calls_missing_attempt_metadata": sum(r[1] is None or r[2] is None for r in rows),
        }
    return result
