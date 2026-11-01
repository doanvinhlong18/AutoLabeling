"""Bounded pair workers sharing transactional call/token reservations and stop signal."""

import sqlite3
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing

from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.labeling_runtime import CallLedger, run_labeling_pair


def run_parallel_pairs(
    root,
    db,
    batch,
    config,
    provider,
    *,
    workers,
    max_new_pairs,
    cache,
    reservation_guard=None,
):
    stop = threading.Event()
    pending = [
        item
        for item in batch.items
        if db.execute(
            "SELECT status FROM pairs WHERE item_sha256=?", (contract_sha256(item),)
        ).fetchone()[0]
        == "pending"
    ]
    if max_new_pairs is not None:
        pending = pending[:max_new_pairs]

    def process(item, queued):
        from entity_matching.annotation.labeling_observability import observe_pair

        started = time.monotonic()
        with closing(sqlite3.connect(root / "ledger.sqlite3", timeout=30)) as connection:
            ledger = CallLedger(
                connection, config, stop_event=stop, reservation_guard=reservation_guard
            )
            result, halt = run_labeling_pair(item, batch, config, provider, ledger, cache=cache)
            if halt:
                stop.set()
            with connection:
                sha = contract_sha256(item)
                undispatched = (
                    reservation_guard is not None
                    and result.status == "failed"
                    and result.reason
                    in {"budget_exhausted", "deadline_exceeded", "ambiguous_dispatch"}
                    and ledger.last_seq is None
                    and connection.execute(
                        "SELECT COUNT(*) FROM calls WHERE item_sha256=?", (sha,)
                    ).fetchone()[0]
                    == 0
                )
                if undispatched:
                    # A global cap/stop before any intent is not a failed model
                    # prediction; retain pending so no fake error label is counted.
                    connection.execute(
                        "UPDATE pairs SET status='pending',result=NULL WHERE item_sha256=?", (sha,)
                    )
                else:
                    connection.execute(
                        "UPDATE pairs SET status=?,result=? WHERE item_sha256=?",
                        (result.status, result.model_dump_json(), sha),
                    )
                    observe_pair(connection, sha, queued, started, time.monotonic())
            return result, halt

    todo = iter(pending)
    running = {}
    failures = 0
    reason = None

    def submit_one(pool):
        item = next(todo, None)
        if item is None:
            return False
        queued = time.monotonic()
        with db:
            db.execute(
                "UPDATE pairs SET status='in_flight' WHERE item_sha256=?", (contract_sha256(item),)
            )
        running[pool.submit(process, item, queued)] = item
        return True

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for _ in range(workers):
            if not submit_one(pool):
                break
        while running:
            finished, _ = wait(running, return_when=FIRST_COMPLETED)
            for future in finished:
                del running[future]
                result, halt = future.result()
                failures = failures + 1 if result.status in {"failed", "interrupted"} else 0
                circuit = (
                    reservation_guard.pair_outcome(result)
                    if reservation_guard is not None and hasattr(reservation_guard, "pair_outcome")
                    else None
                )
                should_stop = (
                    circuit if circuit is not None else failures >= config.max_consecutive_failures
                )
                if halt or should_stop:
                    stop.set()
                    if reason is None:
                        reason = result.reason
            while len(running) < workers and not stop.is_set():
                if not submit_one(pool):
                    break
    remaining = db.execute("SELECT COUNT(*) FROM pairs WHERE status='pending'").fetchone()[0]
    return (
        getattr(reservation_guard, "stop_reason", None)
        or reason
        or ("operator_pair_limit" if remaining and max_new_pairs is not None else None)
    )
