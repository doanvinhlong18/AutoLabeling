"""Ordered forward retrieval with default chunk readers and opt-in experiments."""

import sqlite3
import threading
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing, contextmanager
from functools import partial
from itertools import islice
from queue import Empty, Queue
from typing import Literal

from pydantic import Field

from entity_matching.annotation.contracts import AnnotationContract
from entity_matching.catalog.source import read_only
from entity_matching.lexical.retrieval import adaptive_channel_hits
from entity_matching.semantic.retrieval import HybridRetriever


class ForwardRuntime(AnnotationContract):
    schema_version: Literal[
        "catalog_roundtrip_runtime.v1",
        "catalog_roundtrip_runtime.v2",
        "catalog_roundtrip_runtime.v3",
    ] = "catalog_roundtrip_runtime.v1"
    workers: int = Field(default=1, ge=1, le=8)
    sqlite_mmap_mib: int = Field(default=0, ge=0, le=2048)
    sqlite_cache_kib: int = Field(default=32768, ge=32768, le=131072)
    bm25_strategy: Literal["legacy", "adaptive"] = "legacy"
    scheduler: Literal["chunked", "persistent"] = "chunked"
    backend: Literal["threads", "processes", "lexical_processes"] = "threads"
    process_prefetch: int = Field(default=2, ge=1, le=4)
    process_timeout_seconds: int = Field(default=300, ge=30, le=1800)
    release_parent_model: bool = False
    parent_threads: int = Field(default=4, ge=1, le=8)


def tune_reader(connection, runtime):
    connection.execute(f"PRAGMA mmap_size={runtime.sqlite_mmap_mib * 1024 * 1024}")
    connection.execute(f"PRAGMA cache_size={-runtime.sqlite_cache_kib}")


class _SharedEncoder:
    def __init__(self, encoder):
        self.encoder, self.lock = encoder, threading.Lock()

    def encode_queries(self, texts):
        # Keep singleton query encoding and avoid concurrent use of the model/tokenizer.
        with self.lock:
            return self.encoder.encode_queries(texts)


class _SharedIndex:
    def __init__(self, index):
        self.index, self.lock = index, threading.Lock()

    def __len__(self):
        return len(self.index)

    def search(self, *args, **kwargs):
        with self.lock:
            return self.index.search(*args, **kwargs)


@contextmanager
def _reader_context(source, encoder, index, runtime, lexical_hits):
    from entity_matching.annotation.catalog_roundtrip_source import RoundtripSource

    with (
        HybridRetriever(
            source.index_directory,
            source.catalog_path,
            source.hybrid.index_config,
            source.hybrid.run_config,
            encoder_factory=lambda *_: encoder,
            semantic_index=index,
            channel_retriever=lexical_hits,
        ) as hybrid,
        closing(read_only(source.catalog_path)) as catalog,
    ):
        for connection in (hybrid.lexical, hybrid.catalog, catalog):
            tune_reader(connection, runtime)
        catalog.row_factory = sqlite3.Row
        worker = object.__new__(RoundtripSource)
        worker.hybrid, worker.catalog, worker.blocked_ids = hybrid, catalog, source.blocked_ids
        yield worker


def ordered_forward(source, seeds, workers, *, chunk_size=4, runtime=None, _lexical_retriever=None):
    """Keep the legacy schedule by default; experimental readers preserve seed order."""
    if not 1 <= workers <= 8 or not 1 <= chunk_size <= 32:
        raise ValueError("Invalid retrieval worker budget")
    runtime = runtime or ForwardRuntime(workers=workers)
    if runtime.workers != workers:
        raise ValueError("Runtime worker count disagrees with execution budget")
    if runtime.backend == "processes":
        from entity_matching.annotation.catalog_roundtrip_process import ordered_process_forward

        yield from ordered_process_forward(source, seeds, runtime, chunk_size=chunk_size)
        return
    if runtime.backend == "lexical_processes":
        from entity_matching.annotation.catalog_roundtrip_process import ordered_lexical_forward

        yield from ordered_lexical_forward(source, seeds, runtime, chunk_size=chunk_size)
        return
    if getattr(source, "_parent_retriever_parked", False):
        source.restore_parent_retriever()
    lexical_hits = _lexical_retriever or (
        partial(adaptive_channel_hits) if runtime.bm25_strategy == "adaptive" else None
    )
    if workers == 1:
        for connection in (source.hybrid.lexical, source.hybrid.catalog, source.catalog):
            tune_reader(connection, runtime)
        previous = getattr(source.hybrid, "channel_retriever", None)
        source.hybrid.channel_retriever = lexical_hits
        try:
            yield from (source.forward(seed) for seed in seeds)
        finally:
            source.hybrid.channel_retriever = previous
        return
    seeds = list(seeds)
    if not seeds:
        return
    workers = min(workers, (len(seeds) + chunk_size - 1) // chunk_size)
    encoder = _SharedEncoder(source.hybrid.encoder)
    index = _SharedIndex(source.hybrid.semantic)
    if runtime.scheduler == "chunked":

        def retrieve_chunk(items):
            with _reader_context(source, encoder, index, runtime, lexical_hits) as worker:
                return [worker.forward(seed) for seed in items]

        chunks = iter(seeds)
        with ThreadPoolExecutor(max_workers=workers) as executor:
            pending = deque()
            for _ in range(workers):
                items = list(islice(chunks, chunk_size))
                if items:
                    pending.append(executor.submit(retrieve_chunk, items))
            while pending:
                yield from pending.popleft().result()
                items = list(islice(chunks, chunk_size))
                if items:
                    pending.append(executor.submit(retrieve_chunk, items))
        return
    stop = threading.Event()
    tasks = Queue(maxsize=workers * 4)
    ready = [Future() for _ in range(workers)]

    def run_reader(worker_index):
        try:
            with _reader_context(source, encoder, index, runtime, lexical_hits) as worker:
                ready[worker_index].set_result(True)
                while not stop.is_set():
                    try:
                        request, items = tasks.get(timeout=0.1)
                    except Empty:
                        continue
                    try:
                        request.set_result([worker.forward(seed) for seed in items])
                    except BaseException as error:  # noqa: BLE001 - Propagate to the waiting consumer.
                        request.set_exception(error)
        except BaseException as error:
            if not ready[worker_index].done():
                ready[worker_index].set_exception(error)
            raise

    with ThreadPoolExecutor(max_workers=workers) as executor:
        readers = [executor.submit(run_reader, i) for i in range(workers)]
        try:
            for startup in ready:
                startup.result()
            chunks = iter(seeds)
            pending = deque()

            def submit_next():
                items = list(islice(chunks, chunk_size))
                if items:
                    request = Future()
                    tasks.put((request, items))
                    pending.append(request)

            for _ in range(workers * 4):
                submit_next()
            while pending:
                request = pending.popleft()
                while True:
                    try:
                        results = request.result(timeout=0.1)
                        break
                    except TimeoutError:
                        if request.done():
                            raise
                        for reader in readers:
                            if reader.done():
                                reader.result()
                                raise ValueError("Reader exited before completing its work")
                # Refill before the writer consumes results to keep readers busy.
                submit_next()
                yield from results
        finally:
            stop.set()
