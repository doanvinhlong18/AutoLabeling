import json
import math
import os
import sqlite3
import time
from pathlib import Path, PurePosixPath

MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_LINE_BYTES = 512 * 1024
MAX_SCAN_BYTES = 4 * 1024 * 1024
MAX_PAGE_ROWS = 100
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
MASKED = "[Nội dung đã ẩn]"
TEXT_SUFFIXES = {".md", ".txt", ".log", ".csv", ".yaml", ".yml"}


class BrowserError(Exception):
    def __init__(self, code: str, status: int = 400):
        super().__init__(code)
        self.code = code
        self.status = status


def page_integer(value: str, maximum: int, default: int = 0) -> int:
    if value == "":
        return default
    if not value.isascii() or not value.isdecimal() or len(value) > 18:
        raise BrowserError("INVALID_PAGE")
    parsed = int(value)
    if parsed > maximum:
        raise BrowserError("INVALID_PAGE")
    return parsed


def file_kind(path: Path) -> str:
    if path.is_dir():
        return "directory"
    suffix = path.suffix.lower()
    if suffix in {".sqlite", ".sqlite3", ".db"}:
        return "sqlite"
    if suffix in {".json", ".jsonl"}:
        return suffix[1:]
    return "text" if suffix in TEXT_SUFFIXES else "other"


def revision(path: Path) -> str:
    stat = path.stat()
    return f"{stat.st_mtime_ns}-{stat.st_size}"


def encode_response(value: object) -> bytes:
    try:
        payload = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise BrowserError("CONTENT_INVALID") from None
    if len(payload) > MAX_RESPONSE_BYTES:
        raise BrowserError("PAGE_TOO_LARGE", 413)
    return payload


def load_json(path: Path):
    if path.stat().st_size > MAX_JSON_BYTES:
        raise BrowserError("JSON_TOO_LARGE", 413)
    try:
        with path.open("rb") as stream:
            payload = stream.read(MAX_JSON_BYTES + 1)
        if len(payload) > MAX_JSON_BYTES:
            raise BrowserError("JSON_TOO_LARGE", 413)
        return parse_json(payload)
    except (ValueError, UnicodeError, RecursionError):
        raise BrowserError("CONTENT_INVALID") from None


def invalid_json_constant(value):
    raise ValueError("CONTENT_INVALID")


def json_integer(value):
    integer = int(value)
    return integer if abs(integer) <= 2**53 - 1 else {"type": "integer", "decimal": value}


def json_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("CONTENT_INVALID")
    return number


def parse_json(payload):
    return json.loads(
        payload,
        parse_constant=invalid_json_constant,
        parse_int=json_integer,
        parse_float=json_float,
    )


class DataBrowser:
    def __init__(self, root: Path):
        self.root = root.resolve(strict=True)
        if not self.root.is_dir():
            raise BrowserError("ROOT_INVALID")

    def resolve(self, relative: str) -> Path:
        if "\\" in relative or ":" in relative or "\x00" in relative:
            raise BrowserError("PATH_FORBIDDEN", 403)
        requested = PurePosixPath(relative)
        if requested.is_absolute() or ".." in requested.parts:
            raise BrowserError("PATH_FORBIDDEN", 403)
        try:
            path = self.root.joinpath(*requested.parts).resolve(strict=True)
        except (OSError, RuntimeError, ValueError):
            raise BrowserError("PATH_NOT_FOUND", 404) from None
        if not path.is_relative_to(self.root):
            raise BrowserError("PATH_FORBIDDEN", 403)
        return path

    def relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix() if path != self.root else ""

    def status(self) -> dict:
        default = ""
        candidate = self.root / "baseline" / "real_catalog_v0_published"
        if candidate.is_dir() and candidate.resolve().is_relative_to(self.root):
            default = self.relative(candidate)
        return {
            "schema_version": "data_browser.v1",
            "mode": "read_only",
            "default_path": default,
            "limits": {"page_rows": MAX_PAGE_ROWS, "json_bytes": MAX_JSON_BYTES},
        }

    def listing(self, relative: str, offset: int = 0) -> dict:
        path = self.resolve(relative)
        if not path.is_dir():
            raise BrowserError("NOT_DIRECTORY")
        entries = []
        with os.scandir(path) as children:
            for index, child in enumerate(children):
                if index >= 5000:
                    raise BrowserError("DIRECTORY_TOO_LARGE", 413)
                try:
                    target = Path(child.path)
                    resolved = target.resolve(strict=True)
                    if not resolved.is_relative_to(self.root):
                        continue
                    stat = target.stat()
                    kind = file_kind(target)
                    entries.append(
                        {
                            "name": target.name,
                            "path": self.relative(target),
                            "kind": kind,
                            "size": stat.st_size if kind != "directory" else None,
                            "partial": any(
                                part.lower().endswith(".partial") for part in resolved.parts
                            ),
                        }
                    )
                except (OSError, RuntimeError):
                    continue
        entries.sort(key=lambda entry: (entry["kind"] != "directory", entry["name"]))
        return {
            "path": self.relative(path),
            "parent": self.relative(path.parent) if path != self.root else None,
            "partial": any(part.lower().endswith(".partial") for part in path.parts),
            "entries": entries[offset : offset + 200],
            "total": len(entries),
            "next_offset": offset + 200 if len(entries) > offset + 200 else None,
        }

    def file(self, relative: str, kind: str) -> Path:
        path = self.resolve(relative)
        if not path.is_file() or file_kind(path) != kind:
            raise BrowserError("FILE_TYPE_UNSUPPORTED")
        return path

    def json_page(
        self, relative: str, offset: int, limit: int, reveal: bool, expected_revision: str = ""
    ) -> dict:
        path = self.file(relative, "json")
        before = revision(path)
        if expected_revision and expected_revision != before:
            raise BrowserError("FILE_CHANGED", 409)
        value = load_json(path)
        values = value if isinstance(value, list) else [value]
        rows = values[offset : offset + limit]
        if before != revision(path):
            raise BrowserError("FILE_CHANGED", 409)
        return {
            "kind": "json",
            "shape": "array" if isinstance(value, list) else "object_or_scalar",
            "rows": rows if reveal else [MASKED] * len(rows),
            "total": len(values),
            "offset": offset,
            "next_offset": offset + limit if len(values) > offset + limit else None,
            "revision": before,
            "masked": not reveal,
        }

    def lines_page(
        self,
        relative: str,
        cursor: int,
        limit: int,
        reveal: bool,
        expected_revision: str = "",
        kind: str = "jsonl",
    ) -> dict:
        path = self.file(relative, kind)
        before = revision(path)
        if expected_revision and expected_revision != before:
            raise BrowserError("FILE_CHANGED", 409)
        size = path.stat().st_size
        if cursor > size:
            raise BrowserError("CURSOR_INVALID")
        rows, invalid, scanned = [], 0, 0
        with path.open("rb") as stream:
            if cursor:
                stream.seek(cursor - 1)
                if stream.read(1) != b"\n":
                    raise BrowserError("CURSOR_INVALID")
            stream.seek(cursor)
            while scanned < limit and stream.tell() - cursor < MAX_SCAN_BYTES - MAX_LINE_BYTES:
                line = stream.readline(MAX_LINE_BYTES + 1)
                if not line:
                    break
                if len(line) > MAX_LINE_BYTES:
                    raise BrowserError("LINE_TOO_LARGE", 413)
                scanned += 1
                try:
                    text = line.decode("utf-8-sig" if cursor == 0 and scanned == 1 else "utf-8")
                    if kind == "jsonl":
                        if not text.strip():
                            continue
                        value = parse_json(text)
                    else:
                        value = text.rstrip("\r\n")
                    rows.append(value if reveal else MASKED)
                except (ValueError, UnicodeError, RecursionError):
                    invalid += 1
            next_cursor = stream.tell() if stream.tell() < size else None
        if before != revision(path):
            raise BrowserError("FILE_CHANGED", 409)
        return {
            "kind": kind,
            "rows": rows,
            "scanned": scanned,
            "invalid": invalid,
            "cursor": cursor,
            "next_cursor": next_cursor,
            "revision": before,
            "masked": not reveal,
            "total": None,
        }

    def sqlite_page(
        self,
        relative: str,
        table: str,
        offset: int,
        limit: int,
        reveal: bool,
        column: str = "",
        value: str = "",
        expected_revision: str = "",
    ) -> dict:
        path = self.file(relative, "sqlite")
        before = revision(path)
        if expected_revision and expected_revision != before:
            raise BrowserError("FILE_CHANGED", 409)
        if any(Path(str(path) + suffix).exists() for suffix in ("-wal", "-journal")):
            raise BrowserError("SQLITE_LIVE_UNSUPPORTED", 409)
        deadline = time.monotonic() + 2.0
        try:
            connection = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
            try:
                connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_JSON_BYTES)
                connection.execute("PRAGMA query_only=ON")
                connection.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
                connection.set_authorizer(sqlite_authorizer)
                tables = [
                    {"name": entry[1], "type": entry[2], "readable": entry[2] == "table"}
                    for entry in connection.execute("PRAGMA table_list")
                    if entry[0] == "main" and not entry[1].startswith("sqlite_")
                ]
                tables.sort(key=lambda entry: entry["name"])
                if len(tables) > 500:
                    raise BrowserError("SCHEMA_TOO_LARGE", 413)
                result = {
                    "kind": "sqlite",
                    "tables": tables,
                    "columns": [],
                    "rows": [],
                    "offset": offset,
                    "next_offset": None,
                    "revision": before,
                    "masked": not reveal,
                    "total": None,
                }
                if table:
                    if not any(entry["name"] == table and entry["readable"] for entry in tables):
                        raise BrowserError("TABLE_UNSUPPORTED")
                    schema = list(connection.execute(f"PRAGMA table_info({quote_name(table)})"))
                    if len(schema) > 128:
                        raise BrowserError("SCHEMA_TOO_LARGE", 413)
                    columns = [entry[1] for entry in schema]
                    result["columns"] = [
                        {"name": entry[1], "type": entry[2], "primary_key": entry[5] > 0}
                        for entry in schema
                    ]
                    selection = ",".join(quote_name(name) for name in columns) if reveal else "1"
                    statement = f"SELECT {selection} FROM {quote_name(table)}"
                    parameters = []
                    if column:
                        if not reveal:
                            raise BrowserError("REVEAL_REQUIRED", 403)
                        if column not in columns:
                            raise BrowserError("COLUMN_UNSUPPORTED")
                        if len(value) > 512:
                            raise BrowserError("FILTER_TOO_LONG")
                        statement += f" WHERE {quote_name(column)} = ?"
                        parameters.append(value)
                    primary = sorted(
                        (entry for entry in schema if entry[5]), key=lambda row: row[5]
                    )
                    if primary:
                        statement += " ORDER BY " + ",".join(
                            quote_name(entry[1]) for entry in primary
                        )
                    else:
                        aliases = ("_rowid_", "rowid", "oid")
                        names = {name.casefold() for name in columns}
                        rowid = next((name for name in aliases if name not in names), None)
                        statement += " ORDER BY " + (
                            quote_name(rowid)
                            if rowid
                            else ",".join(quote_name(name) for name in columns)
                        )
                    statement += " LIMIT ? OFFSET ?"
                    parameters.extend([limit + 1, offset])
                    response_bytes = 0
                    for index, row in enumerate(connection.execute(statement, parameters)):
                        if index == limit:
                            result["next_offset"] = offset + limit
                            break
                        values = (
                            [sqlite_value(item) for item in row]
                            if reveal
                            else [MASKED] * len(columns)
                        )
                        response_bytes += len(encode_response(values))
                        if response_bytes > MAX_RESPONSE_BYTES // 2:
                            raise BrowserError("PAGE_TOO_LARGE", 413)
                        result["rows"].append(values)
            finally:
                connection.close()
        except sqlite3.Error:
            raise BrowserError("SQLITE_READ_FAILED") from None
        if any(Path(str(path) + suffix).exists() for suffix in ("-wal", "-journal")):
            raise BrowserError("SQLITE_LIVE_UNSUPPORTED", 409)
        if before != revision(path):
            raise BrowserError("FILE_CHANGED", 409)
        return result

    def overview(self, relative: str) -> dict:
        directory = self.resolve(relative)
        if not directory.is_dir() or any(
            part.lower().endswith(".partial") for part in directory.parts
        ):
            raise BrowserError("REPORT_UNAVAILABLE")
        names = ("manifest.json", "profile.json", "run_summary.json", "dataset_qa.json")
        paths = [self.resolve(self.relative(directory / name)) for name in names]
        revisions = [revision(path) for path in paths]
        try:
            manifest, profile, summary, qa = [load_json(path) for path in paths]
            if (
                manifest["schema_version"] != "baseline_snapshot.v1"
                or manifest["status"] != "complete"
                or profile["schema_version"] != "catalog_profile.v1"
                or any(
                    report["label_status"] != "unlabeled"
                    or report["dataset_purpose"] != "exploratory_not_gold"
                    for report in (summary, qa, manifest["summary"])
                )
            ):
                raise BrowserError("REPORT_UNAVAILABLE")
            for key in ("queries", "directed_hits", "unique_pairs", "no_hit_queries"):
                if summary[key] != qa[key] or summary[key] != manifest["summary"][key]:
                    raise BrowserError("REPORT_UNAVAILABLE")
            data = {
                "records": profile["eligible_records"],
                "companies": profile["eligible_companies"],
                "raw_rows": profile["source_dispositions"]["input_rows"],
                "quarantined": profile["source_dispositions"]["quarantined_rows"],
                "queries": summary["queries"],
                "pairs": summary["unique_pairs"],
                "hits": summary["directed_hits"],
                "no_hit": summary["no_hit_queries"],
            }
            strata = [profile["scope_size_strata"].get(str(index), 0) for index in range(5)]
            if (
                not all(
                    type(value) is int and 0 <= value <= 2**53 - 1
                    for value in [*data.values(), *strata]
                )
                or data["raw_rows"] != data["records"] + data["quarantined"]
                or sum(strata) != data["companies"]
                or data["no_hit"] > data["queries"]
                or data["pairs"] > data["hits"]
                or qa["validated_records"] != data["records"]
                or qa["status"] not in ("pass", "fail")
                or qa["source_integrity"] not in ("pass", "fail")
                or (
                    qa["status"] == "pass"
                    and (
                        qa["source_integrity"] != "pass"
                        or any(
                            type(qa[key]) is not int or qa[key] != 0
                            for key in (
                                "raw_mutations",
                                "same_company_pairs",
                                "duplicate_pair_keys",
                                "broken_evidence_references",
                            )
                        )
                    )
                )
            ):
                raise BrowserError("REPORT_UNAVAILABLE")
            data["strata"] = strata
            data["qa_status"] = qa["status"]
            data["hashes_verified"] = False
        except (KeyError, TypeError, AttributeError):
            raise BrowserError("REPORT_UNAVAILABLE") from None
        if revisions != [revision(path) for path in paths]:
            raise BrowserError("FILE_CHANGED", 409)
        return data


def quote_name(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def sqlite_value(value):
    if isinstance(value, bytes):
        return {"type": "blob", "bytes": len(value)}
    if isinstance(value, float) and not math.isfinite(value):
        return "[non-finite number]"
    if isinstance(value, int) and abs(value) > 2**53 - 1:
        return {"type": "int64", "decimal": str(value)}
    return value


def sqlite_authorizer(action, argument, extra, database, trigger):
    if action in (sqlite3.SQLITE_READ, sqlite3.SQLITE_SELECT):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_PRAGMA and argument in ("table_list", "table_info"):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY
