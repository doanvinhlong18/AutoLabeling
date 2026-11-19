import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from entity_matching.catalog.source import read_only
from entity_matching.data_browser import BrowserError
from entity_matching.representatives.inputs import normalize

RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")


def dashboard_data(data_root: Path, run_id: str = "") -> dict:
    runs_root = (data_root / "representatives" / "runs").resolve()
    return dashboard_runs(runs_root, run_id)


def dashboard_runs(runs_root: Path, run_id: str = "") -> dict:
    runs_root = runs_root.resolve()
    if not runs_root.is_dir():
        return {"runs": [], "selected": None}
    runs = []
    for directory in runs_root.iterdir():
        if (directory.is_dir() and not directory.is_symlink()
                and RUN_ID.fullmatch(directory.name)
                and (directory / "manifest.json").is_file()):
            runs.append(directory.name)
    runs.sort(reverse=True)
    if not run_id:
        return {"runs": runs, "selected": None}
    if run_id not in runs:
        raise BrowserError("RUN_NOT_FOUND", 404)
    directory = runs_root / run_id
    if not directory.resolve().is_relative_to(runs_root):
        raise BrowserError("RUN_NOT_FOUND", 404)
    try:
        if any((directory / name).is_symlink() or (directory / name).stat().st_size > 2_000_000
               for name in ("manifest.json", "metrics.json", "clusters.jsonl")):
            raise BrowserError("RUN_INVALID")
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        metrics = json.loads((directory / "metrics.json").read_text(encoding="utf-8"))
        if (manifest.get("status") != "complete"
                or manifest.get("schema_version") != "representative_run.v2"
                or metrics.get("schema_version") != "representative_metrics.v2"
                or manifest.get("run_id") != run_id or metrics.get("run_id") != run_id):
            raise BrowserError("RUN_INVALID")
        clusters = [json.loads(line) for line in
                    (directory / "clusters.jsonl").read_text(encoding="utf-8").splitlines()]
        if len(clusters) > 1024:
            raise BrowserError("RUN_INVALID")
        safe_clusters = [{key: row[key] for key in
                          ("cluster", "size", "dispersion", "requested", "selected")}
                         for row in clusters]
        summary = metrics["summary"]
        safe_summary = {key: summary[key] for key in
                        ("input_rows", "unique_inputs", "duplicate_rows", "rejected_rows",
                         "clusters_nonempty", "clusters_unrepresented",
                         "scopes_with_representatives", "representatives", "budget_requested")}
        coverage = metrics["coverage"]
        return {"runs": runs, "selected": run_id, "summary": safe_summary,
                "coverage": {"sample_size": coverage["sample_size"],
                             "distance": coverage["distance_to_nearest_global"],
                             "signals": coverage["signal_coverage"]},
                "stages": metrics["stages_seconds"],
                "total_seconds": metrics.get("total_seconds_before_export"),
                "embedding": {key: metrics["embedding"].get(key) for key in
                              ("cache_hits", "cache_misses", "model_batches")},
                "resources": {key: metrics.get("resources", {}).get(key) for key in
                              ("peak_ram_bytes", "peak_run_disk_bytes",
                               "minimum_free_disk_bytes")},
                "config": {key: metrics["config"][key] for key in
                           ("max_records", "budget", "cluster_count", "retrieval_queries")},
                "clusters": safe_clusters}
    except (OSError, ValueError, TypeError, KeyError):
        raise BrowserError("RUN_INVALID") from None


def representative_rows(runs_root: Path, run_id: str, *, cluster: int | None = None,
                        offset: int = 0, limit: int = 25, query: str = "",
                        reveal: bool = False) -> dict:
    if not RUN_ID.fullmatch(run_id) or run_id.endswith(".partial"):
        raise BrowserError("RUN_NOT_FOUND", 404)
    if (cluster is not None and not 0 <= cluster <= 1023 or not 0 <= offset <= 100_000
            or not 1 <= limit <= 50 or len(query) > 80 or query.strip() and not reveal):
        raise BrowserError("QUERY_INVALID")
    root = runs_root.resolve()
    directory = root / run_id
    database = directory / "lineage.sqlite3"
    if (not directory.is_dir() or directory.is_symlink() or database.is_symlink()
            or not database.is_file() or not directory.resolve().is_relative_to(root)):
        raise BrowserError("RUN_NOT_FOUND", 404)
    try:
        manifest_path = directory / "manifest.json"
        if manifest_path.is_symlink() or manifest_path.stat().st_size > 2_000_000:
            raise BrowserError("RUN_INVALID")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (manifest.get("status") != "complete"
                or manifest.get("schema_version") != "representative_run.v2"
                or manifest.get("run_id") != run_id):
            raise BrowserError("RUN_INVALID")
        filters = []
        parameters = []
        if cluster is not None:
            filters.append("s.cluster=?")
            parameters.append(cluster)
        if query.strip():
            filters.append("instr(i.normalized_name, ?) > 0")
            parameters.append(normalize(query))
        where = " WHERE " + " AND ".join(filters) if filters else ""
        joined = " FROM selected s JOIN inputs i USING(input_key) JOIN assignments a USING(input_key)"
        with closing(read_only(database)) as connection:
            count = connection.execute("SELECT count(*)" + joined + where, parameters).fetchone()[0]
            records = connection.execute("""SELECT s.cluster,s.rank,s.reason,i.duplicate_count,
                i.entity_id,i.scope_id,i.raw_name,i.normalized_name,i.trusted_unit_name,
                a.distance""" + joined + where +
                " ORDER BY s.cluster,s.rank LIMIT ? OFFSET ?", (*parameters, limit, offset)).fetchall()
        rows = []
        for cluster_id, rank, reason, duplicates, entity, scope, raw, normalized, unit, distance in records:
            row = {"cluster": cluster_id, "rank": rank, "reason": reason,
                   "duplicate_count": duplicates, "distance": distance}
            if reveal:
                row.update({"source_id": entity, "scope_id": scope, "raw_name": raw,
                            "normalized_name": normalized, "trusted_unit_name": unit})
            rows.append(row)
        return {"total": count, "offset": offset, "limit": limit, "rows": rows,
                "revealed": reveal}
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        raise BrowserError("RUN_INVALID") from None
