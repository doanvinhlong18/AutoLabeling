"""Name-only lexical shortlist baseline over a handed-off canonical catalog."""

import re
import sqlite3
from contextlib import closing

from entity_matching.annotation.catalog_choice import ChoiceTask
from entity_matching.lexical.views import accent_folded_view, match_expression

METHOD = "catalog_choice_bm25_names.v1"
MODEL_HYPHEN = re.compile(r"\b([a-z]+)[-‐‑–](?=[0-9])")


def lexical_name(name):
    folded = accent_folded_view(name).casefold()
    joined = MODEL_HYPHEN.sub(r"\1", folded)
    return folded if joined == folded else folded + " " + joined


def build_shortlists(catalog, queries, top_k=5):
    if not 5 <= top_k <= 10:
        raise ValueError("Shortlist size must be between five and ten")
    canonical_ids = {item.canonical_id for item in catalog}
    catalog_records = {item.record.entity_id for item in catalog}
    query_records = {item.query.record.entity_id for item in queries}
    if (
        len(catalog) < 5
        or "NONE" in canonical_ids
        or len(canonical_ids) != len(catalog)
        or len(catalog_records) != len(catalog)
        or not queries
        or len(query_records) != len(queries)
        or len({item.task_id for item in queries}) != len(queries)
        or catalog_records & query_records
    ):
        raise ValueError("Invalid catalog or query frame")
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(
            "CREATE VIRTUAL TABLE names USING fts5("
            "canonical_id UNINDEXED, name, tokenize='unicode61 remove_diacritics 0')"
        )
        db.executemany(
            "INSERT INTO names VALUES (?, ?)",
            ((item.canonical_id, lexical_name(item.fields["name"])) for item in catalog),
        )
        tasks = []
        for item in queries:
            expression = match_expression(lexical_name(item.query.fields["name"]))
            if not expression:
                continue
            hits = db.execute(
                "SELECT canonical_id FROM names WHERE names MATCH ? "
                "ORDER BY rank, canonical_id COLLATE BINARY LIMIT ?",
                (expression, top_k),
            ).fetchall()
            if len(hits) >= 5:
                tasks.append(
                    ChoiceTask(
                        task_id=item.task_id,
                        query=item.query,
                        candidate_ids=tuple(code for (code,) in hits),
                    )
                )
    return tasks
