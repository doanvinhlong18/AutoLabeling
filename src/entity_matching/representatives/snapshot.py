from pathlib import Path

from entity_matching.catalog.source import digest_file
from entity_matching.representatives.contracts import RepresentativeError, SourceSnapshotLock

SNAPSHOT_SCHEMA = "baseline_snapshot.v1"
SNAPSHOT_ARTIFACTS = ("catalog.sqlite3", "query_selection.jsonl")


def read_snapshot(snapshot_dir: Path) -> SourceSnapshotLock:
    root = Path(snapshot_dir).resolve()
    try:
        manifest = __import__("json").loads((root / "manifest.json").read_bytes())
        artifacts = manifest.get("artifacts")
        if (manifest.get("schema_version") != SNAPSHOT_SCHEMA
                or manifest.get("status") != "complete"
                or not isinstance(artifacts, dict)):
            raise RepresentativeError("Source is not a complete catalog snapshot")
        digests = {}
        for name in SNAPSHOT_ARTIFACTS:
            path = root / name
            if not path.is_file() or name not in artifacts:
                raise RepresentativeError("Source snapshot artifact is missing")
            actual = digest_file(path)
            if actual != artifacts[name]:
                raise RepresentativeError("Source snapshot artifact does not match its manifest")
            digests[name] = actual["sha256"]
        return SourceSnapshotLock(
            snapshot_schema=SNAPSHOT_SCHEMA,
            snapshot_status="complete",
            snapshot_id=manifest.get("snapshot_id"),
            manifest_sha256=digest_file(root / "manifest.json")["sha256"],
            catalog_sha256=digests["catalog.sqlite3"],
            query_selection_sha256=digests["query_selection.jsonl"],
        )
    except RepresentativeError:
        raise
    except (OSError, TypeError, ValueError, KeyError):
        raise RepresentativeError("Cannot read catalog snapshot") from None
