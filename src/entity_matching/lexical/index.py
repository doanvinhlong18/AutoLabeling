import hashlib
import os
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path

from entity_matching.catalog.source import read_only
from entity_matching.lexical.contracts import LexicalContract, LexicalExperimentConfig, Sha256
from entity_matching.lexical.views import VIEW_VERSION, accent_folded_view

INDEX_NAME = "lexical.sqlite3"
BATCH_SIZE = 10_000
CHANNEL_TABLES = {"accent_preserving": "preserving_names", "accent_folded": "folded_names"}


class LexicalIndexError(Exception):
    pass


class LexicalIndexSummary(LexicalContract):
    view_version: str
    tokenizer: str
    record_count: int
    source_catalog_sha256: Sha256
    views_sha256: Sha256
    index_sha256: Sha256


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def update_views_digest(digest, entity_id: str, preserving: str, folded: str) -> None:
    for part in (entity_id, preserving, folded):
        digest.update(part.encode("utf-8"))
        digest.update(b"\0")
    digest.update(b"\n")


def check_paths(source: Path, target_directory: Path) -> None:
    if not source.is_file():
        raise LexicalIndexError("Source catalog is not a file")
    source_directory = source.parent
    if (
        target_directory == source_directory
        or source_directory in target_directory.parents
        or target_directory in source_directory.parents
    ):
        raise LexicalIndexError("Index workspace must be separate from the source snapshot")
    if target_directory.exists() and not target_directory.is_dir():
        raise LexicalIndexError("Index workspace is not a directory")


def create_schema(index: sqlite3.Connection, tokenizer: str) -> None:
    index.executescript(f"""
        CREATE TABLE records (
            entity_id TEXT PRIMARY KEY, scope_id TEXT NOT NULL, record_sha256 TEXT NOT NULL,
            preserving TEXT NOT NULL, folded TEXT NOT NULL);
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE VIRTUAL TABLE preserving_names USING fts5(
            preserving, content='records', content_rowid='rowid', tokenize='{tokenizer}');
        CREATE VIRTUAL TABLE folded_names USING fts5(
            folded, content='records', content_rowid='rowid', tokenize='{tokenizer}');
    """)


def write_index(
    source: Path,
    temporary: Path,
    config: LexicalExperimentConfig,
    source_sha256,
    progress_callback: Callable[[int, int, float], None] | None = None,
):
    catalog = read_only(source)
    index = sqlite3.connect(temporary)
    try:
        index.execute("PRAGMA journal_mode=OFF")
        index.execute("PRAGMA synchronous=OFF")
        index.execute("PRAGMA cache_size=-131072")
        create_schema(index, config.tokenizer)
        digest = hashlib.sha256()
        count = 0
        total = catalog.execute("SELECT COUNT(*) FROM records").fetchone()[0]
        started = time.monotonic()
        if progress_callback is not None:
            progress_callback(0, total, 0.0)
        batch = []
        cursor = catalog.execute(
            "SELECT entity_id,scope_id,record_sha256,lexical FROM records ORDER BY entity_id"
        )
        for entity_id, scope_id, record_sha256, lexical in cursor:
            folded = accent_folded_view(lexical)
            update_views_digest(digest, entity_id, lexical, folded)
            batch.append((entity_id, scope_id, record_sha256, lexical, folded))
            count += 1
            if len(batch) == BATCH_SIZE:
                index.executemany("INSERT INTO records VALUES (?,?,?,?,?)", batch)
                batch.clear()
                if progress_callback is not None:
                    progress_callback(count, total, time.monotonic() - started)
        if batch:
            index.executemany("INSERT INTO records VALUES (?,?,?,?,?)", batch)
            if progress_callback is not None:
                progress_callback(count, total, time.monotonic() - started)
        if count == 0:
            raise LexicalIndexError("Source catalog has no records")
        for table in CHANNEL_TABLES.values():
            index.execute(f"INSERT INTO {table}({table}) VALUES('rebuild')")
            index.execute(f"INSERT INTO {table}({table},rank) VALUES('integrity-check',1)")
        views_sha256 = digest.hexdigest()
        index.executemany(
            "INSERT INTO meta VALUES (?,?)",
            [
                ("view_version", VIEW_VERSION),
                ("tokenizer", config.tokenizer),
                ("record_count", str(count)),
                ("source_catalog_sha256", source_sha256),
                ("views_sha256", views_sha256),
            ],
        )
        index.commit()
        return count, views_sha256
    finally:
        index.close()
        catalog.close()


def build_lexical_index(
    source_catalog: Path,
    workspace: Path,
    config: LexicalExperimentConfig,
    *,
    expected_catalog_sha256: str,
    progress_callback: Callable[[int, int, float], None] | None = None,
) -> LexicalIndexSummary:
    source = Path(source_catalog).resolve()
    target_directory = Path(workspace).resolve()
    check_paths(source, target_directory)
    final = target_directory / INDEX_NAME
    temporary = target_directory / (INDEX_NAME + ".building")
    if final.exists() or temporary.exists():
        raise LexicalIndexError("Lexical index output already exists")
    before = file_sha256(source)
    if before != expected_catalog_sha256:
        raise LexicalIndexError("Source catalog does not match the locked digest")
    target_directory.mkdir(parents=True, exist_ok=True)
    try:
        count, views_sha256 = write_index(
            source,
            temporary,
            config,
            before,
            progress_callback,
        )
        if file_sha256(source) != before:
            raise LexicalIndexError("Source catalog changed during index build")
        index_sha256 = file_sha256(temporary)
        os.replace(temporary, final)
    except sqlite3.Error:
        temporary.unlink(missing_ok=True)
        raise LexicalIndexError("Lexical index build failed on the source catalog") from None
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return LexicalIndexSummary(
        view_version=VIEW_VERSION,
        tokenizer=config.tokenizer,
        record_count=count,
        source_catalog_sha256=before,
        views_sha256=views_sha256,
        index_sha256=index_sha256,
    )


def verify_lexical_index(workspace: Path, config: LexicalExperimentConfig) -> LexicalIndexSummary:
    path = Path(workspace).resolve() / INDEX_NAME
    if not path.is_file():
        raise LexicalIndexError("Lexical index is missing")
    try:
        index = read_only(path)
        try:
            return check_index(index, path, config)
        finally:
            index.close()
    except sqlite3.Error:
        raise LexicalIndexError("Lexical index is unreadable or inconsistent") from None


def check_index(index, path: Path, config: LexicalExperimentConfig) -> LexicalIndexSummary:
    meta = dict(index.execute("SELECT key,value FROM meta"))
    if meta.get("view_version") != VIEW_VERSION or meta.get("tokenizer") != config.tokenizer:
        raise LexicalIndexError("Lexical index version does not match the experiment")
    digest = hashlib.sha256()
    count = 0
    for entity_id, preserving, folded in index.execute(
        "SELECT entity_id,preserving,folded FROM records ORDER BY entity_id"
    ):
        if folded != accent_folded_view(preserving):
            raise LexicalIndexError("Lexical index views do not match the locked normalizer")
        update_views_digest(digest, entity_id, preserving, folded)
        count += 1
    if count == 0 or str(count) != meta.get("record_count"):
        raise LexicalIndexError("Lexical index record count does not match its metadata")
    if digest.hexdigest() != meta.get("views_sha256"):
        raise LexicalIndexError("Lexical index views digest does not match its metadata")
    for table in CHANNEL_TABLES.values():
        indexed = index.execute(f"SELECT COUNT(*) FROM {table}_docsize").fetchone()[0]
        if indexed != count:
            raise LexicalIndexError("Lexical channel index does not cover every record")
    return LexicalIndexSummary(
        view_version=VIEW_VERSION,
        tokenizer=config.tokenizer,
        record_count=count,
        source_catalog_sha256=meta["source_catalog_sha256"],
        views_sha256=meta["views_sha256"],
        index_sha256=file_sha256(path),
    )
