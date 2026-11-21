"""Spawned read-only retrieval workers; the caller remains the only pool writer."""

import multiprocessing
import sqlite3
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack, closing
from functools import partial
from itertools import islice
from multiprocessing.util import Finalize
from pathlib import Path

_source = None
_resources = None
_lexical_connection = None
_lexical_strategy = "legacy"


def _close_reader():
    global _source, _resources
    if _resources is not None:
        _resources.close()
    _resources = _source = None


def _initialize_reader(spec):
    global _source, _resources
    from entity_matching.annotation.catalog_roundtrip_parallel import ForwardRuntime, tune_reader
    from entity_matching.annotation.catalog_roundtrip_source import RoundtripSource
    from entity_matching.catalog.source import read_only
    from entity_matching.lexical.retrieval import adaptive_channel_hits
    from entity_matching.semantic.contracts import HybridCandidateConfig, HybridIndexConfig
    from entity_matching.semantic.retrieval import HybridRetriever

    _resources = ExitStack()
    try:
        config = HybridIndexConfig.model_validate_json(spec["index_config"])
        run = HybridCandidateConfig.model_validate_json(spec["run_config"])
        runtime = ForwardRuntime.model_validate_json(spec["runtime"])
        lexical_hits = (
            partial(adaptive_channel_hits) if runtime.bm25_strategy == "adaptive" else None
        )
        hybrid = _resources.enter_context(
            HybridRetriever(
                Path(spec["index_directory"]),
                Path(spec["catalog_path"]),
                config,
                run,
                channel_retriever=lexical_hits,
            )
        )
        catalog = _resources.enter_context(closing(read_only(Path(spec["catalog_path"]))))
        catalog.row_factory = sqlite3.Row
        for connection in (hybrid.lexical, hybrid.catalog, catalog):
            tune_reader(connection, runtime)
        _source = object.__new__(RoundtripSource)
        _source.hybrid, _source.catalog = hybrid, catalog
        _source.blocked_ids = set(spec["blocked_ids"])
        Finalize(None, _close_reader, exitpriority=10)
    except Exception:  # noqa: BLE001 - Do not expose initialization payloads across processes.
        _close_reader()
        raise ValueError("Process retrieval initialization failed") from None


def _retrieve_chunk(seeds):
    if _source is None:
        raise ValueError("Process retrieval reader is unavailable")
    try:
        return [_source.forward(seed) for seed in seeds]
    except Exception:  # noqa: BLE001 - Return only a sanitized worker failure.
        # Never serialize source rows or Pydantic input values in worker errors.
        raise ValueError("Process retrieval failed") from None


def _abort_executor(executor):
    # Python 3.11 has no public terminate_workers(); bound cancellation on failures.
    processes = list((getattr(executor, "_processes", None) or {}).values())
    for process in processes:
        if process.is_alive():
            process.terminate()
    executor.shutdown(wait=True, cancel_futures=True)
    for process in processes:
        process.join(timeout=5)
        if process.is_alive():
            process.kill()


def ordered_spawn_map(
    function,
    items,
    *,
    workers,
    chunk_size=4,
    prefetch=2,
    timeout=300,
    initializer=None,
    initargs=(),
):
    """Bounded process jobs, ordered output, bounded shutdown on failure/early close."""
    if not 1 <= workers <= 8 or not 1 <= chunk_size <= 32 or not 1 <= prefetch <= 4 or timeout <= 0:
        raise ValueError("Invalid process retrieval budget")
    items = iter(items)
    first = list(islice(items, chunk_size))
    if not first:
        return
    executor = ProcessPoolExecutor(
        max_workers=workers,
        mp_context=multiprocessing.get_context("spawn"),
        initializer=initializer,
        initargs=initargs,
    )
    completed = False
    pending = deque()
    try:
        pending.append(executor.submit(function, first))
        for _ in range(workers * prefetch - 1):
            chunk = list(islice(items, chunk_size))
            if chunk:
                pending.append(executor.submit(function, chunk))
        while pending:
            values = pending.popleft().result(timeout=timeout)
            chunk = list(islice(items, chunk_size))
            if chunk:
                pending.append(executor.submit(function, chunk))
            yield from values
        completed = True
    finally:
        if completed:
            executor.shutdown(wait=True)
        else:
            _abort_executor(executor)


def ordered_process_forward(source, seeds, runtime, *, chunk_size=4):
    if not seeds:
        return
    spec = {
        "index_directory": str(source.index_directory.resolve()),
        "catalog_path": str(source.catalog_path.resolve()),
        "index_config": source.hybrid.index_config.model_dump_json(),
        "run_config": source.hybrid.run_config.model_dump_json(),
        "runtime": runtime.model_dump_json(),
        "blocked_ids": tuple(source.blocked_ids),
    }
    if runtime.release_parent_model:
        source.park_parent_retriever()
    yield from ordered_spawn_map(
        _retrieve_chunk,
        seeds,
        workers=runtime.workers,
        chunk_size=chunk_size,
        prefetch=runtime.process_prefetch,
        timeout=runtime.process_timeout_seconds,
        initializer=_initialize_reader,
        initargs=(spec,),
    )


def _close_lexical():
    global _lexical_connection
    if _lexical_connection is not None:
        _lexical_connection.close()
    _lexical_connection = None


def _initialize_lexical(spec):
    global _lexical_connection, _lexical_strategy
    from entity_matching.annotation.catalog_roundtrip_parallel import ForwardRuntime, tune_reader
    from entity_matching.catalog.source import read_only

    try:
        runtime = ForwardRuntime.model_validate_json(spec["runtime"])
        _lexical_connection = read_only(Path(spec["lexical_path"]))
        tune_reader(_lexical_connection, runtime)
        _lexical_strategy = runtime.bm25_strategy
        Finalize(None, _close_lexical, exitpriority=10)
    except Exception:  # noqa: BLE001 - Never include configuration or data in remote errors.
        _close_lexical()
        raise ValueError("Lexical process initialization failed") from None


def _retrieve_lexical(channel, scope_id, view_text, limit):
    from entity_matching.lexical.retrieval import adaptive_channel_hits, channel_hits

    if _lexical_connection is None:
        raise ValueError("Lexical reader is unavailable")
    try:
        function = adaptive_channel_hits if _lexical_strategy == "adaptive" else channel_hits
        return function(_lexical_connection, channel, scope_id, view_text, limit)
    except Exception:  # noqa: BLE001 - Source text must not appear in remote exception payloads.
        raise ValueError("Lexical process retrieval failed") from None


def ordered_lexical_forward(source, seeds, runtime, *, chunk_size=4):
    """Parallelize CPU-heavy BM25 only; preserve singleton parent encoder and ANN."""
    from entity_matching.annotation.catalog_roundtrip_parallel import (
        ForwardRuntime,
        ordered_forward,
    )
    from entity_matching.lexical.index import INDEX_NAME

    if not seeds:
        return
    if runtime.release_parent_model:
        raise ValueError("Lexical workers require the parent model")
    if getattr(source, "_parent_retriever_parked", False):
        source.restore_parent_retriever()
    spec = {
        "lexical_path": str((source.index_directory / INDEX_NAME).resolve()),
        "runtime": runtime.model_dump_json(),
    }
    executor = ProcessPoolExecutor(
        max_workers=runtime.workers,
        mp_context=multiprocessing.get_context("spawn"),
        initializer=_initialize_lexical,
        initargs=(spec,),
    )

    def remote_hits(_connection, channel, scope, text, limit):
        return executor.submit(_retrieve_lexical, channel, scope, text, limit).result(
            timeout=runtime.process_timeout_seconds
        )

    thread_runtime = ForwardRuntime(
        **{**runtime.model_dump(), "backend": "threads", "workers": runtime.parent_threads}
    )
    rows = ordered_forward(
        source,
        seeds,
        runtime.parent_threads,
        chunk_size=chunk_size,
        runtime=thread_runtime,
        _lexical_retriever=remote_hits,
    )
    completed = False
    try:
        for result in rows:  # noqa: UP028 - Abort remote jobs before closing blocked parent threads.
            yield result
        completed = True
    finally:
        if completed:
            rows.close()
            executor.shutdown(wait=True)
        else:
            # Abort lexical work before waiting for parent threads blocked on remote results.
            _abort_executor(executor)
            rows.close()
