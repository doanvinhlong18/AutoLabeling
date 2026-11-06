"""Current V5 call ledger, extraction diagnostics and bounded dispatch."""

import json
import time

from entity_matching.annotation.attribute_tools import extractor_reference, load_attribute_rules
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.evidence_contracts import text_sha256
from entity_matching.annotation.labeling_contracts import (
    LabelingBatch,
    output_token_limit,
    parse_labeling_config,
)
from entity_matching.annotation.labeling_diagnostics import (
    safe_finish_reason,
    safe_stop_reason,
    validation_diagnostics,
)
from entity_matching.annotation.labeling_observability import initialize_observations
from entity_matching.annotation.model_provider import (
    PROVIDER_ERROR_KINDS,
    ModelReply,
    ProviderError,
)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class StopLabeling(Exception):
    def __init__(self, code, *, halt=False):
        self.code, self.halt = code, halt


class CallLedger:
    """Commit intent BEFORE network dispatch. Uncertain calls retain full reservation."""

    def __init__(
        self,
        connection,
        config,
        *,
        stop_event=None,
        reservation_guard=None,
        extra_input_reserve_tokens=0,
    ):
        if (
            type(extra_input_reserve_tokens) is not int
            or not 0 <= extra_input_reserve_tokens <= 32768
        ):
            raise ValueError("Invalid extra input token reservation")
        self.db, self.config = connection, config
        self.stop_event = stop_event
        self.reservation_guard = reservation_guard
        self.extra_input_reserve_tokens = extra_input_reserve_tokens
        self.last_seq = None
        self.db.execute("""CREATE TABLE IF NOT EXISTS calls(
            seq INTEGER PRIMARY KEY,item_sha256 TEXT,role TEXT,request_sha256 TEXT,
            requested_model TEXT,response_model TEXT,response_sha256 TEXT,
            status TEXT,code TEXT,reserved_tokens INTEGER,charged_tokens INTEGER,
            input_tokens INTEGER,output_tokens INTEGER,elapsed_seconds REAL,http_status INTEGER,
            tool_name TEXT,tool_attribute TEXT,tool_evidence_alias TEXT,tool_result_sha256 TEXT)""")
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(calls)")}
        for name in ("cache_creation_input_tokens", "cache_read_input_tokens"):
            if name not in columns:
                self.db.execute("ALTER TABLE calls ADD COLUMN " + name + " INTEGER")
        for name, kind in (
            ("stage_call_index", "INTEGER"),
            ("turn_index", "INTEGER"),
            ("turn_attempt", "INTEGER"),
            ("retry_remaining_before", "INTEGER"),
            ("retry_budget_scope", "TEXT"),
            ("retry_disposition", "TEXT"),
            ("finish_reason", "TEXT"),
            ("stop_reason", "TEXT"),
            ("validation_errors_json", "TEXT"),
            ("output_token_limit", "INTEGER"),
            ("agent_action", "TEXT"),
            ("provider_error_kind", "TEXT"),
        ):
            if name not in columns:
                self.db.execute("ALTER TABLE calls ADD COLUMN " + name + " " + kind)
        initialize_observations(self.db)
        if "item_sha256" in columns:
            self.db.execute("CREATE INDEX IF NOT EXISTS calls_item ON calls(item_sha256)")
        self.db.commit()

    def dispatch(
        self,
        item_sha,
        role,
        messages,
        provider,
        timeout,
        *,
        turn_index=1,
        turn_attempt=1,
        retry_remaining=None,
    ):
        self.last_seq = None
        config = self.config
        if role not in {"annotator", "agent"}:
            raise StopLabeling("invalid_role", halt=True)
        output_limit = output_token_limit(config, role)
        request = encoded(messages)
        size = len(request.encode("utf-8"))
        # Gateway may add a system/cache prefix. Allow an explicit, budgeted margin.
        input_reservation = size + 512 + 4096 + self.extra_input_reserve_tokens
        reserved = input_reservation + output_limit
        if size > config.max_request_bytes:
            raise StopLabeling("request_too_large")
        if self.reservation_guard is not None and hasattr(
            self.reservation_guard, "before_dispatch"
        ):
            waited = self.reservation_guard.before_dispatch(self.stop_event)
            if waited is not None:
                timeout -= waited
                if timeout <= 0:
                    raise StopLabeling("pair_deadline_exceeded")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            if self.stop_event is not None and self.stop_event.is_set():
                raise StopLabeling("batch_stopped", halt=True)
            calls, tokens = self.db.execute(
                "SELECT COUNT(*),COALESCE(SUM(reserved_tokens+charged_tokens),0) FROM calls"
            ).fetchone()
            pair_calls = self.db.execute(
                "SELECT COUNT(*) FROM calls WHERE item_sha256=?", (item_sha,)
            ).fetchone()[0]
            if pair_calls >= config.max_pair_calls:
                raise StopLabeling("pair_call_cap")
            if self.reservation_guard is None:
                if calls >= config.max_calls or tokens + reserved > config.max_total_tokens:
                    raise StopLabeling("batch_budget_exhausted", halt=True)
            else:
                # The job guard checks GLOBAL and batch caps in this same write
                # transaction, before dispatch intent is committed by any worker.
                timeout = self.reservation_guard.check(
                    self.db, item_sha, reserved, turn_attempt, timeout
                )
            model = config.annotator_model if role == "annotator" else config.agent_model
            cursor = self.db.execute(
                "INSERT INTO calls(item_sha256,role,request_sha256,requested_model,status,code,reserved_tokens,charged_tokens) VALUES (?,?,?,?,?,?,?,0)",
                (
                    item_sha,
                    role,
                    text_sha256(request),
                    model,
                    "dispatch_intent",
                    "uncertain",
                    reserved,
                ),
            )
            seq = cursor.lastrowid
            stage_call_index = self.db.execute(
                "SELECT COUNT(*) FROM calls WHERE item_sha256=? AND role=?", (item_sha, role)
            ).fetchone()[0]
            self.db.execute(
                "UPDATE calls SET stage_call_index=?,turn_index=?,turn_attempt=?,"
                "retry_remaining_before=?,output_token_limit=?,retry_budget_scope='shared_pair' WHERE seq=?",
                (stage_call_index, turn_index, turn_attempt, retry_remaining, output_limit, seq),
            )
            self.db.commit()
            self.last_seq = seq
        except BaseException:
            self.db.rollback()
            raise
        start = time.monotonic()
        try:
            reply = provider.complete_for_role(
                role=role,
                model=model,
                messages=messages,
                max_tokens=output_limit,
                timeout=timeout,
            )
            if not isinstance(reply, ModelReply) or not isinstance(reply.content, str):
                raise ProviderError("Invalid response")
        except (ProviderError, OSError, ValueError, TypeError, KeyError, AttributeError) as error:
            status = getattr(error, "status_code", None)
            status = status if type(status) is int and 100 <= status <= 599 else None
            self.db.execute(
                "UPDATE calls SET status='provider_error',code='provider_error',elapsed_seconds=?,http_status=? WHERE seq=?",
                (time.monotonic() - start, status, seq),
            )
            self.db.commit()
            kind = getattr(error, "kind", "unknown")
            kind = kind if isinstance(kind, str) and kind in PROVIDER_ERROR_KINDS else "unknown"
            self.db.execute("UPDATE calls SET provider_error_kind=? WHERE seq=?", (kind, seq))
            self.db.commit()
            halt = True
            if self.reservation_guard is not None and hasattr(
                self.reservation_guard, "provider_error"
            ):
                halt = self.reservation_guard.provider_error(self.db, status, kind)
            raise StopLabeling("provider_error", halt=halt) from None
        self.db.execute(
            "UPDATE calls SET status='received',response_sha256=?,response_model=?,elapsed_seconds=? WHERE seq=?",
            (
                text_sha256(reply.content),
                reply.model
                if reply.model in {config.annotator_model, config.agent_model}
                else "unrecognized",
                time.monotonic() - start,
                seq,
            ),
        )
        self.db.execute(
            "UPDATE calls SET finish_reason=?,stop_reason=? WHERE seq=?",
            (safe_finish_reason(reply.finish_reason), safe_stop_reason(reply.stop_reason), seq),
        )
        input_tokens = (
            reply.total_input_tokens if reply.total_input_tokens is not None else reply.input_tokens
        )
        output_tokens = (
            reply.reported_output_tokens
            if reply.reported_output_tokens is not None
            else reply.output_tokens
        )
        raw_cache_counts = (reply.cache_creation_input_tokens, reply.cache_read_input_tokens)
        safe_cache_counts = tuple(
            v if type(v) is int and v >= 0 else None for v in raw_cache_counts
        )
        cache_valid = all(v is None or (type(v) is int and v >= 0) for v in raw_cache_counts)
        if all(v is not None for v in safe_cache_counts) and type(input_tokens) is int:
            cache_valid = cache_valid and sum(safe_cache_counts) <= input_tokens
        valid_usage = (
            type(input_tokens) is int
            and type(output_tokens) is int
            and 0 <= input_tokens <= input_reservation
            and 0 <= output_tokens <= output_limit
            and cache_valid
        )
        code = "received" if valid_usage else "usage_unavailable_or_invalid"
        if valid_usage:
            self.db.execute(
                "UPDATE calls SET reserved_tokens=0,charged_tokens=?,input_tokens=?,output_tokens=? WHERE seq=?",
                (
                    input_tokens + output_tokens,
                    input_tokens,
                    output_tokens,
                    seq,
                ),
            )
        self.db.execute(
            "UPDATE calls SET cache_creation_input_tokens=?,cache_read_input_tokens=? WHERE seq=?",
            (*safe_cache_counts, seq),
        )
        if reply.model != model:
            code = "model_mismatch"
        if len(reply.content.encode()) > output_limit * 16:
            code = "output_too_large"
        self.db.execute("UPDATE calls SET code=? WHERE seq=?", (code, seq))
        self.db.commit()
        if code != "received":
            raise StopLabeling(code, halt=True)
        if reply.finish_reason != "stop":
            self.outcome(
                "output_truncated"
                if reply.stop_reason == "max_tokens" or reply.finish_reason == "length"
                else "incomplete_response"
            )
            raise StopLabeling(
                "output_truncated"
                if reply.stop_reason == "max_tokens" or reply.finish_reason == "length"
                else "incomplete_response"
            )
        return reply.content

    def outcome(self, code):
        self.db.execute("UPDATE calls SET code=? WHERE seq=?", (code, self.last_seq))
        self.db.commit()

    def diagnostics(self, error, *, target):
        rows = [{"target": target, **row} for row in validation_diagnostics(error)]
        self.db.execute(
            "UPDATE calls SET validation_errors_json=? WHERE seq=?", (encoded(rows), self.last_seq)
        )
        self.db.commit()

    def retry_outcome(self, disposition):
        if self.last_seq is not None:
            self.db.execute(
                "UPDATE calls SET retry_disposition=? WHERE seq=?", (disposition, self.last_seq)
            )
            self.db.commit()

    def report(self):
        roles = {}
        for role in ("annotator", "agent"):
            n, tokens, reserved, inp, out = self.db.execute(
                "SELECT COUNT(*),COALESCE(SUM(charged_tokens),0),COALESCE(SUM(reserved_tokens),0),SUM(input_tokens),SUM(output_tokens) FROM calls WHERE role=?",
                (role,),
            ).fetchone()
            roles[role] = {
                "calls": n,
                "accounted_tokens": tokens,
                "reserved_uncertain_tokens": reserved,
                "input_tokens": inp,
                "output_tokens": out,
                "cost_usd": None,
            }
        return roles


def _context(item, batch, cache):
    rules = load_attribute_rules()
    if batch.extractor != extractor_reference() or batch.attribute_rules_sha256 != contract_sha256(
        rules
    ):
        raise StopLabeling("extractor_or_rules_drift")
    for record in (item.pair.left, item.pair.right):
        fields = {e.field: e for e in item.evidence if e.record == record}
        cache.extract(
            fields["raw.name"], fields["trusted_unit_name"], rules, batch.policy.reference
        )


def run_labeling_pair(item, batch, config, provider, ledger, *, cache=None, clock=time.monotonic):
    from entity_matching.annotation.labeling_decision_contracts import SourceLabelingResult
    from entity_matching.annotation.labeling_decision_runtime import run_source_pair

    try:
        batch = LabelingBatch.model_validate_json(batch.model_dump_json(warnings="error"))
        config = parse_labeling_config(config.model_dump_json(warnings="error"))
        if (
            provider.name != config.provider
            or (config.provider == "fixture" and batch.data_kind != "fabricated")
            or item not in batch.items
        ):
            raise ValueError("Execution binding invalid")
        return run_source_pair(item, batch, config, provider, ledger, cache=cache, clock=clock)
    except (ValueError, TypeError, KeyError, AttributeError, OSError):
        return SourceLabelingResult(
            item_sha256=contract_sha256(item),
            execution_status="failed",
            error_code="controller_error",
        ), True
