import hashlib
import json
import os
import shutil
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from entity_matching.catalog.source import digest_file, encoded, read_only
from entity_matching.lexical.index import (
    LexicalIndexError,
    build_lexical_index,
    verify_lexical_index,
)
from entity_matching.lexical.pipeline import read_snapshot
from entity_matching.semantic.contracts import HybridIndexConfig, HybridIndexLock
from entity_matching.semantic.model import (
    SemanticModelError,
    SentenceEncoder,
    verify_semantic_model,
)

INDEX_SCHEMA = "catalog_hybrid_index_artifact.v1"
SEMANTIC_INDEX_NAME = "semantic.usearch"
MODEL_DIRECTORY = "semantic_model"


class HybridIndexError(ValueError):
    pass


def _sha256(value) -> str:
    return hashlib.sha256(encoded(value)).hexdigest()


def _code_sha256() -> str:
    roots = [Path(__file__).resolve().parent, Path(__file__).resolve().parents[1] / "lexical"]
    files = sorted(path for root in roots for path in root.glob("*.py"))
    return _sha256([[str(path.relative_to(path.parents[1])), digest_file(path)] for path in files])


def _write_json(path: Path, value) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(encoded(value) + b"\n")
    os.replace(temporary, path)


def _artifact_digests(root: Path, excluded=()) -> dict[str, dict]:
    excluded = set(excluded)
    return {
        path.relative_to(root).as_posix(): digest_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
        and path.relative_to(root).as_posix() not in excluded
        and not path.name.endswith(".tmp")
    }


def _usearch():
    try:
        from usearch.index import Index
    except ImportError:
        raise HybridIndexError("Semantic dependency group is not installed") from None
    return Index


def _new_index(config: HybridIndexConfig):
    return _usearch()(
        ndim=config.model.dimension,
        metric=config.metric,
        dtype=config.dtype,
        connectivity=config.connectivity,
        expansion_add=config.expansion_add,
        expansion_search=config.expansion_search,
    )


def _save_index(index, path: Path) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.unlink(missing_ok=True)
    index.save(str(temporary))
    os.replace(temporary, path)


def _catalog_shape(catalog: sqlite3.Connection) -> int:
    count, minimum, maximum = catalog.execute(
        "SELECT COUNT(*),MIN(rowid),MAX(rowid) FROM records"
    ).fetchone()
    if count < 1 or minimum != 1 or maximum != count:
        raise HybridIndexError("Catalog rowids are not dense and stable")
    return count


def _start_partial(partial: Path, lock: HybridIndexLock, config, model_dir, resume) -> None:
    expected = lock.model_dump(mode="json")
    if resume:
        try:
            stored = json.loads((partial / "lock.json").read_bytes())
            stored_config = HybridIndexConfig.model_validate_json(
                (partial / "index_config.json").read_bytes()
            )
        except (OSError, ValueError):
            raise HybridIndexError("No valid hybrid index checkpoint was found") from None
        if stored != expected or stored_config != config:
            raise HybridIndexError("Source, model, config or code changed; resume refused")
        return
    if partial.exists():
        raise HybridIndexError("Partial hybrid index exists; resume or choose a new output")
    partial.mkdir(parents=True)
    _write_json(partial / "lock.json", expected)
    _write_json(partial / "index_config.json", config.model_dump(mode="json"))
    shutil.copytree(Path(model_dir).resolve(), partial / MODEL_DIRECTORY)


def _load_or_create_index(path: Path, config: HybridIndexConfig):
    if not path.exists():
        return _new_index(config)
    try:
        index = _usearch().restore(str(path))
    except (OSError, RuntimeError, ValueError):
        raise HybridIndexError("Semantic index checkpoint cannot be loaded") from None
    if index is None:
        raise HybridIndexError("Semantic index checkpoint cannot be loaded")
    return index


def _build_semantic(
    catalog_path: Path,
    partial: Path,
    config: HybridIndexConfig,
    stop_after_records: int | None,
    encoder_factory,
    progress_callback: Callable[[int, int, float], None] | None = None,
) -> tuple[bool, int, int]:
    index_path = partial / SEMANTIC_INDEX_NAME
    index = _load_or_create_index(index_path, config)
    completed = len(index)
    encoder = encoder_factory(partial / MODEL_DIRECTORY, config.model)
    session = 0
    started = time.monotonic()
    checkpoint_at = completed + config.checkpoint_records
    with closing(read_only(catalog_path)) as catalog:
        total = _catalog_shape(catalog)
        if completed > total:
            raise HybridIndexError("Semantic index contains more keys than the catalog")
        if progress_callback is not None:
            progress_callback(completed, total, 0.0)
        cursor = catalog.execute(
            "SELECT rowid,semantic_text FROM records WHERE rowid>? ORDER BY rowid",
            (completed,),
        )
        while completed < total:
            allowance = config.model.batch_size
            if stop_after_records is not None:
                remaining = stop_after_records - session
                if remaining <= 0:
                    _save_index(index, index_path)
                    _write_json(
                        partial / "progress.json",
                        {"status": "paused", "indexed_records": completed, "total_records": total},
                    )
                    return True, completed, total
                allowance = min(allowance, remaining)
            rows = cursor.fetchmany(allowance)
            if not rows:
                raise HybridIndexError("Catalog ended before all records were indexed")
            keys = [row[0] for row in rows]
            if keys != list(range(completed + 1, completed + 1 + len(rows))):
                raise HybridIndexError("Catalog rowids changed during semantic indexing")
            vectors = encoder.encode_passages([row[1] for row in rows])
            try:
                import numpy as np

                index.add(
                    np.asarray(keys, dtype=np.uint64),
                    vectors,
                    threads=config.add_threads,
                )
            except (ImportError, RuntimeError, ValueError):
                raise HybridIndexError("Semantic index insertion failed") from None
            completed += len(rows)
            session += len(rows)
            if progress_callback is not None:
                progress_callback(completed, total, time.monotonic() - started)
            if completed >= checkpoint_at:
                _save_index(index, index_path)
                _write_json(
                    partial / "progress.json",
                    {"status": "building", "indexed_records": completed, "total_records": total},
                )
                checkpoint_at = completed + config.checkpoint_records
        _save_index(index, index_path)
        _write_json(
            partial / "progress.json",
            {"status": "complete", "indexed_records": completed, "total_records": total},
        )
        return False, completed, total


def build_hybrid_index(
    snapshot_dir: Path,
    model_dir: Path,
    output: Path,
    config: HybridIndexConfig,
    *,
    resume: bool = False,
    stop_after_records: int | None = None,
    encoder_factory=SentenceEncoder,
    lexical_progress_callback: Callable[[int, int, float], None] | None = None,
    progress_callback: Callable[[int, int, float], None] | None = None,
) -> dict:
    snapshot = Path(snapshot_dir).resolve()
    final = Path(output).resolve()
    partial = final.with_name(final.name + ".partial")
    try:
        if final == snapshot or final in snapshot.parents or snapshot in final.parents:
            raise HybridIndexError("Hybrid index must be separate from the source snapshot")
        source_lock = read_snapshot(snapshot)
        model_manifest = verify_semantic_model(model_dir, config.model)
        lock = HybridIndexLock(
            source_snapshot=source_lock,
            config_sha256=_sha256(config.model_dump(mode="json")),
            code_sha256=_code_sha256(),
            model_manifest_sha256=digest_file(Path(model_dir) / "manifest.json")["sha256"],
        )
        if final.exists():
            raise HybridIndexError("Complete hybrid index already exists")
        _start_partial(partial, lock, config, model_dir, resume)
        catalog_path = snapshot / "catalog.sqlite3"
        if not (partial / "lexical.sqlite3").exists():
            build_lexical_index(
                catalog_path,
                partial,
                config.lexical,
                expected_catalog_sha256=source_lock.catalog_sha256,
                progress_callback=lexical_progress_callback,
            )
        paused, indexed, total = _build_semantic(
            catalog_path,
            partial,
            config,
            stop_after_records,
            encoder_factory,
            progress_callback,
        )
        if paused:
            return {"status": "paused", "indexed_records": indexed, "total_records": total}
        lexical = verify_lexical_index(partial, config.lexical)
        if lexical.source_catalog_sha256 != source_lock.catalog_sha256 or indexed != total:
            raise HybridIndexError("Hybrid index does not cover the locked catalog")
        if read_snapshot(snapshot) != source_lock:
            raise HybridIndexError("Source snapshot changed during index construction")
        _write_json(
            partial / "index_summary.json",
            {
                "records": total,
                "dimension": config.model.dimension,
                "metric": config.metric,
                "dtype": config.dtype,
                "model_id": model_manifest.model_id,
            },
        )
        _write_json(
            partial / "manifest.json",
            {
                "schema_version": INDEX_SCHEMA,
                "status": "complete",
                "created_at": datetime.now(UTC).isoformat(),
                "lock": lock.model_dump(mode="json"),
                "config": config.model_dump(mode="json"),
                "summary": {"records": total, "dimension": config.model.dimension},
                "artifacts": _artifact_digests(partial, excluded=("manifest.json",)),
            },
        )
        os.rename(partial, final)
        return {"status": "complete", "records": total, "dimension": config.model.dimension}
    except HybridIndexError:
        raise
    except LexicalIndexError as error:
        raise HybridIndexError(f"Lexical index failed: {error}") from None
    except SemanticModelError as error:
        raise HybridIndexError(f"Semantic model failed: {error}") from None
    except OSError:
        raise HybridIndexError(
            "Hybrid index filesystem operation failed; check free space and output permissions"
        ) from None
    except (
        ImportError,
        KeyError,
        RuntimeError,
        TypeError,
        ValueError,
        sqlite3.Error,
        shutil.Error,
    ):
        raise HybridIndexError("Hybrid index build failed; no complete index published") from None


def verify_hybrid_index(directory: Path):
    root = Path(directory).resolve()
    try:
        manifest = json.loads((root / "manifest.json").read_bytes())
        if manifest.get("schema_version") != INDEX_SCHEMA or manifest.get("status") != "complete":
            raise HybridIndexError("Directory is not a complete hybrid index")
        config = HybridIndexConfig.model_validate_json(encoded(manifest.get("config")))
        lock = HybridIndexLock.model_validate_json(encoded(manifest.get("lock")))
        for name, expected in manifest.get("artifacts", {}).items():
            path = (root / name).resolve()
            if root not in path.parents or not path.is_file() or digest_file(path) != expected:
                raise HybridIndexError("Hybrid index artifact integrity mismatch")
        if digest_file(root / "manifest.json")["sha256"] == "":
            raise HybridIndexError("Hybrid index manifest digest is invalid")
        lexical = verify_lexical_index(root, config.lexical)
        if lexical.source_catalog_sha256 != lock.source_snapshot.catalog_sha256:
            raise HybridIndexError("Hybrid index source binding failed")
        semantic = _usearch().restore(str(root / SEMANTIC_INDEX_NAME), view=True)
        if semantic is None or len(semantic) != manifest["summary"]["records"]:
            raise HybridIndexError("Semantic index count does not match its manifest")
        verify_semantic_model(root / MODEL_DIRECTORY, config.model)
        return manifest, lock, config
    except (OSError, ValueError, KeyError, TypeError):
        raise HybridIndexError("Cannot verify hybrid index") from None


def inspect_hybrid_index(directory: Path) -> dict:
    manifest, lock, config = verify_hybrid_index(directory)
    return {
        "status": "complete",
        "records": manifest["summary"]["records"],
        "dimension": config.model.dimension,
        "model_id": config.model.model_id,
        "source_catalog_sha256": lock.source_snapshot.catalog_sha256,
        "manifest_sha256": digest_file(Path(directory).resolve() / "manifest.json")["sha256"],
    }
