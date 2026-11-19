import hashlib
import json
import re
import sqlite3
import unicodedata
from collections import Counter
from itertools import pairwise

import numpy as np

from entity_matching.catalog.source import encoded
from entity_matching.representatives.contracts import RepresentativeError

UNIT_PATTERN = re.compile(r"(?<!\w)\d+(?:[.,]\d+)?\s*(?:mm|cm|km|m|ml|l|kg|mg|g|w|kw|v|a|gb|tb)\b", re.IGNORECASE)
NUMBER_PATTERN = re.compile(r"(?<!\w)\d+(?:[.,]\d+)?")
TOKEN_PATTERN = re.compile(r"[^\W_]+(?:[-./][^\W_]+)*", re.UNICODE)


def fingerprint(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def normalize(text):
    return unicodedata.normalize("NFC", " ".join(text.casefold().split()))


def signals(text, unit=None):
    normalized = normalize(text)
    sequence = TOKEN_PATTERN.findall(normalized)
    return {
        "tokens": sorted(set(sequence)),
        "ngrams": sorted({" ".join(pair) for pair in pairwise(sequence)}),
        "numbers": sorted(set(NUMBER_PATTERN.findall(normalized))),
        "number_units": sorted({match.group().replace(" ", "") for match in
                                UNIT_PATTERN.finditer(normalized)}),
        "codes": sorted({token for token in sequence if any(char.isalpha() for char in token)
                         and any(char.isdigit() for char in token)}),
        "unit": normalize(unit) if unit else None,
        "length": len(normalized), "token_count": len(sequence),
    }


def database(path):
    db = sqlite3.connect(path)
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA cache_size=-32768")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS inputs (
            input_key TEXT PRIMARY KEY, scope_id TEXT NOT NULL, entity_id TEXT NOT NULL,
            source_rowid INTEGER NOT NULL, raw_name TEXT NOT NULL,
            normalized_name TEXT NOT NULL, trusted_unit_name TEXT,
            features TEXT NOT NULL, duplicate_count INTEGER NOT NULL, priority TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sources (
            entity_id TEXT PRIMARY KEY, source_row_id TEXT NOT NULL, scope_id TEXT NOT NULL,
            record_sha256 TEXT NOT NULL, input_key TEXT REFERENCES inputs(input_key),
            UNIQUE(scope_id, source_row_id));
        CREATE TABLE IF NOT EXISTS vectors (
            input_key TEXT PRIMARY KEY REFERENCES inputs(input_key),
            vector BLOB NOT NULL, sha256 TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS assignments (
            input_key TEXT PRIMARY KEY REFERENCES inputs(input_key),
            cluster INTEGER NOT NULL, distance REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS cluster_members ON assignments(cluster, distance, input_key);
        CREATE INDEX IF NOT EXISTS sample_priority ON inputs(priority, input_key);
        CREATE TABLE IF NOT EXISTS selected (
            input_key TEXT PRIMARY KEY REFERENCES inputs(input_key),
            cluster INTEGER NOT NULL, rank INTEGER NOT NULL, reason TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS state (name TEXT PRIMARY KEY, value TEXT NOT NULL);
    """)
    return db


def get_state(db, name):
    row = db.execute("SELECT value FROM state WHERE name=?", (name,)).fetchone()
    return json.loads(row[0]) if row else None


def set_state(db, name, value):
    db.execute("INSERT OR REPLACE INTO state VALUES (?,?)", (name, json.dumps(value)))


def ingest(catalog, db, config, progress=None):
    existing = get_state(db, "ingestion")
    if existing is not None:
        return existing
    counts = Counter()
    query = ("SELECT rowid,entity_id,source_row_id,scope_id,raw_name,trusted_unit_name,"
             "record_sha256 FROM records ORDER BY selection_hash,entity_id")
    parameters = ()
    if config.max_records is not None:
        query += " LIMIT ?"
        parameters = (config.max_records,)
    with db:
        db.execute("DELETE FROM sources")
        db.execute("DELETE FROM inputs")
        for rowid, entity, source, scope, raw, unit, digest in catalog.execute(query, parameters):
            counts["input_rows"] += 1
            if progress and counts["input_rows"] % 1000 == 0:
                progress("ingestion", counts["input_rows"])
            if not all(isinstance(value, str) and value.strip()
                       for value in (entity, source, scope, digest)):
                raise RepresentativeError("Missing record identity or tenant scope")
            reason = None
            if not isinstance(raw, str) or (unit is not None and not isinstance(unit, str)):
                reason = "invalid_text"
            elif not normalize(raw):
                reason = "empty_name"
            key = None
            if reason is None:
                normalized = normalize(raw)
                trusted_unit = normalize(unit) if unit and unit.strip() else None
                key = fingerprint([config.normalization, config.representation,
                                   config.matching_scope, scope, normalized, trusted_unit])
                db.execute("""INSERT INTO inputs VALUES (?,?,?,?,?,?,?,?,1,?)
                    ON CONFLICT(input_key) DO UPDATE SET duplicate_count=duplicate_count+1""",
                           (key, scope, entity, rowid, raw, normalized, trusted_unit,
                            json.dumps(signals(raw, trusted_unit)), fingerprint([config.seed, key])))
                counts["accepted_rows"] += 1
                counts["long_names"] += len(raw) > config.long_name_characters
            else:
                counts[reason] += 1
            try:
                db.execute("INSERT INTO sources VALUES (?,?,?,?,?)",
                           (entity, source, scope, digest, key))
            except sqlite3.IntegrityError:
                raise RepresentativeError("Duplicate source record identity") from None
        counts["unique_inputs"] = db.execute("SELECT count(*) FROM inputs").fetchone()[0]
        counts["duplicate_rows"] = counts["accepted_rows"] - counts["unique_inputs"]
        counts["rejected_rows"] = counts["input_rows"] - counts["accepted_rows"]
        set_state(db, "ingestion", dict(counts))
    return dict(counts)


def decode_vector(blob, digest, dimension):
    if hashlib.sha256(blob).hexdigest() != digest:
        raise RepresentativeError("Vector checksum mismatch")
    vector = np.frombuffer(blob, dtype="<f4")
    if vector.shape != (dimension,) or not np.isfinite(vector).all():
        raise RepresentativeError("Invalid vector shape or values")
    if not np.isclose(np.linalg.norm(vector), 1, atol=1e-4):
        raise RepresentativeError("Invalid vector normalization")
    return vector


def embed(db, encoder, dimension, cache_path, binding, batch_size, progress=None):
    cache = sqlite3.connect(cache_path)
    cache.execute("CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, vector BLOB, sha TEXT)")
    checkpoint_vectors = db.execute("SELECT count(*) FROM vectors").fetchone()[0]
    processed = misses = model_batches = 0
    try:
        while True:
            rows = db.execute("""SELECT i.input_key,i.normalized_name FROM inputs i
                LEFT JOIN vectors v USING(input_key) WHERE v.input_key IS NULL
                ORDER BY i.input_key LIMIT ?""", (batch_size,)).fetchall()
            if not rows:
                break
            cached_vectors = {}
            fresh_texts = {}
            for key, text in rows:
                cache_key = fingerprint([binding, text])
                cached = cache.execute("SELECT vector,sha FROM cache WHERE key=?",
                                       (cache_key,)).fetchone()
                if cached:
                    decode_vector(*cached, dimension)
                    cached_vectors[cache_key] = cached

                elif cache_key not in fresh_texts:
                    fresh_texts[cache_key] = text
            if fresh_texts:
                vectors = encoder.encode_passages(list(fresh_texts.values()))
                if vectors.shape != (len(fresh_texts), dimension) or not np.isfinite(vectors).all():
                    raise RepresentativeError("Encoder returned invalid vectors")
                model_batches += 1
                for cache_key, vector in zip(fresh_texts, vectors, strict=True):
                    norm = np.linalg.norm(vector)
                    if not np.isfinite(norm) or norm <= 0:
                        raise RepresentativeError("Encoder returned invalid vector norm")
                    blob = (np.asarray(vector, dtype=np.float32) / norm).astype("<f4").tobytes()
                    cached_vectors[cache_key] = (blob, hashlib.sha256(blob).hexdigest())
                    misses += 1
            with cache, db:
                for cache_key in fresh_texts:
                    cache.execute("INSERT INTO cache VALUES (?,?,?)",
                                  (cache_key, *cached_vectors[cache_key]))
                for key, text in rows:
                    cache_key = fingerprint([binding, text])
                    blob, digest = cached_vectors[cache_key]
                    db.execute("INSERT INTO vectors VALUES (?,?,?)", (key, blob, digest))
            processed += len(rows)
            if progress:
                progress("embedding", db.execute("SELECT count(*) FROM vectors").fetchone()[0])
        return {"cache_hits": processed - misses, "cache_misses": misses,
                "reused_checkpoint_vectors": checkpoint_vectors,
                "model_batches": model_batches, "model_calls": model_batches,
                "origin": "fresh_normalized_float32"}
    finally:
        cache.close()