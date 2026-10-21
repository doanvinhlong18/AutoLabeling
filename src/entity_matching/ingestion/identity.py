import json
from uuid import UUID, uuid5

from entity_matching.schemas import SourceConfig, nonblank


def make_record_id(config: SourceConfig, scope_id: str, source_row_id: str) -> UUID:
    scope_id = nonblank(scope_id)
    source_row_id = nonblank(source_row_id)
    key = json.dumps(
        [config.source_id, scope_id, source_row_id],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return uuid5(config.namespace, key)
