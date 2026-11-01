"""Prepared train batches, resumable dispatch ledger and two assisted review views."""

import json
import os
import sqlite3
import time
from collections import Counter
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

from entity_matching.annotation.attribute_tools import (
    ConsistencyPolicy,
    extractor_reference,
    load_attribute_rules,
)
from entity_matching.annotation.contracts import VersionedReference, contract_sha256
from entity_matching.annotation.evidence_contracts import text_sha256, validate_analysis_sources
from entity_matching.annotation.labeling_contracts import (
    LabelingBatch,
    LabelingResult,
    OptimizedLabelingConfig,
    SourceLabelingConfig,
    parse_labeling_config,
    parse_labeling_result,
)
from entity_matching.annotation.labeling_observability import (
    SharedExtractionCache,
    execution_phase,
    observation_report,
    observe_pair,
    stage_report,
)
from entity_matching.annotation.labeling_review import (
    CompactWorkReviewPacket,
    MinimalWorkReviewPacket,
    NoExplanationWorkReviewPacket,
    WorkReviewPacket,
    WorkReviewSubmission,
    human_review_report,
    import_work_review,
    parse_work_review_packet,
    render_work_review,
)
from entity_matching.annotation.labeling_runtime import (
    PROMPT_VERSION,
    CallLedger,
    run_labeling_pair,
)
from entity_matching.annotation.model_provider import HHTechProvider
from entity_matching.annotation.workset import PreparedWorkItem, verify_workset
from entity_matching.catalog.source import digest_file
from entity_matching.lexical.pipeline import artifact_digests, write_json


class LabelingPipelineError(ValueError):
    pass


def compact_config(config):
    return isinstance(config, OptimizedLabelingConfig) and config.protocol in {
        "compact_profile.v1",
        "compact_profile.no_explanation.v1",
        "compact_profile.minimal_review.v1",
    }


def protocol_version(config):
    if isinstance(config, SourceLabelingConfig):
        return "candidate-source-decision.v2"
    if compact_config(config) and config.protocol == "compact_profile.minimal_review.v1":
        return "candidate-minimal-review.v1"
    if compact_config(config) and config.protocol == "compact_profile.no_explanation.v1":
        return "candidate-compact-profile.no-explanation.v1"
    return "candidate-compact-profile.v1" if compact_config(config) else PROMPT_VERSION


def validate_protocol(config):
    if isinstance(config, SourceLabelingConfig):
        from entity_matching.annotation.labeling_decision_policy import load_decision_policy

        load_decision_policy(config.decision_policy_sha256)
        if config.reviewer_mode != "off":
            raise ValueError("Advisory runtime requires SYS-03")
    if compact_config(config):
        from entity_matching.annotation.labeling_profiles import load_profiles

        load_profiles(config.profile_config_sha256)
        if config.protocol == "compact_profile.minimal_review.v1":
            from entity_matching.annotation.labeling_minimal_policy import load_minimal_policy

            load_minimal_policy(config.minimal_policy_sha256)


def implementation_sha256():
    directory = Path(__file__).parent
    paths = list(directory.glob("labeling_*.py")) + [
        directory / n
        for n in (
            "model_provider.py",
            "assisted_form.py",
            "review_session.py",
            "attribute_tools.py",
            "evidence_contracts.py",
            "evidence_rehearsal.py",
            "workset.py",
        )
    ]
    return text_sha256(
        json.dumps([[p.name, digest_file(p)] for p in sorted(set(paths))], sort_keys=True)
    )


def _workset_anchor(root, pin):
    root = Path(root).resolve()
    if digest_file(root / "manifest.json")["sha256"] != pin:
        raise ValueError("Workset manifest mismatch")
    manifest = json.loads((root / "manifest.json").read_bytes())
    if manifest["schema_version"] != "gold_candidate_workset.v1":
        raise ValueError("Wrong workset")
    for name, expected in manifest["artifacts"].items():
        path = root / name
        if path.resolve().parent != root or digest_file(path) != expected:
            raise ValueError("Workset artifact mismatch")


def write_labeling_setup(output, batch, config, *, source_workset=None):
    """Business sources require an exact pinned train membership; no invented approvers."""
    try:
        batch = LabelingBatch.model_validate_json(batch.model_dump_json())
        config = parse_labeling_config(config.model_dump_json())
        validate_protocol(config)
        if isinstance(config, SourceLabelingConfig):
            from entity_matching.annotation.labeling_decision_policy import validate_decision_batch

            validate_decision_batch(batch, config)
        if (
            batch.data_kind == "business"
            and isinstance(config, OptimizedLabelingConfig)
            and config.execution_id is None
        ):
            raise ValueError("Versioned business runs require an execution ID")
        if len(batch.items) > config.max_pairs or (
            config.provider == "fixture" and batch.data_kind != "fabricated"
        ):
            raise ValueError
        if batch.data_kind == "business":
            if source_workset is None:
                raise ValueError
            _workset_anchor(source_workset, batch.source_workset_manifest_sha256)
            available = set()
            with (Path(source_workset) / "train.jsonl").open("rb") as stream:
                for line in stream:
                    available.add(contract_sha256(PreparedWorkItem.model_validate_json(line)))
            if not {contract_sha256(i) for i in batch.items} <= available:
                raise ValueError
        output = Path(output).resolve()
        partial = output.with_name(output.name + ".partial")
        if output.exists() or partial.exists() or output.name.endswith(".partial"):
            raise ValueError
        if source_workset is not None:
            source = Path(source_workset).resolve()
            if source == output or source in output.parents or output in source.parents:
                raise ValueError
        partial.mkdir(parents=True)
        write_json(partial / "batch.json", batch.model_dump(mode="json"))
        write_json(partial / "config.json", config.model_dump(mode="json"))
        manifest = {
            "schema_version": "candidate_labeling_setup.v1",
            "status": "READY_FOR_USER_LIVE_LAUNCH",
            "batch_sha256": contract_sha256(batch),
            "config_sha256": contract_sha256(config),
            "implementation_sha256": implementation_sha256(),
            "prompt_version": protocol_version(config),
            "source_workset": str(Path(source_workset).resolve())
            if source_workset is not None
            else None,
            "artifacts": artifact_digests(partial),
            "api_calls": 0,
            "requires_explicit_live_launch": True,
        }
        if isinstance(config, OptimizedLabelingConfig):
            manifest["execution_id"] = config.execution_id
        write_json(partial / "manifest.json", manifest)
        os.rename(partial, output)
        return {
            "status": "READY_FOR_USER_LIVE_LAUNCH",
            "pairs": len(batch.items),
            "api_calls": 0,
            "manifest_sha256": digest_file(output / "manifest.json")["sha256"],
        }
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        raise LabelingPipelineError("Labeling setup preparation failed") from None


def prepare_labeling_setup(
    output,
    workset,
    expanded,
    snapshot,
    index_run,
    config,
    *,
    workset_pin,
    guideline_path,
    limit=50,
    offset=0,
):
    try:
        verify_workset(workset, expanded, snapshot, index_run, expected_manifest_sha256=workset_pin)
        if not 1 <= limit <= config.max_pairs or offset < 0:
            raise ValueError
        items = []
        with (Path(workset) / "train.jsonl").open("rb") as stream:
            for position, line in enumerate(stream):
                if offset <= position < offset + limit:
                    items.append(PreparedWorkItem.model_validate_json(line))
        if len(items) != limit:
            raise ValueError
        if isinstance(config, SourceLabelingConfig):
            from entity_matching.annotation.labeling_decision_policy import (
                decision_policy_prompt,
                load_decision_policy,
            )

            decision_policy = load_decision_policy(config.decision_policy_sha256)
            guideline = decision_policy_prompt(decision_policy, config.policy_group)
            policy_version = decision_policy["version"]
        else:
            guideline = Path(guideline_path).read_text(encoding="utf-8")
            policy_version = "material_goods.evidence_guideline.v0"
        policy = ConsistencyPolicy(
            reference=VersionedReference(version=policy_version, sha256=text_sha256(guideline)),
            discriminators=(
                "manufacturer_model",
                "size",
                "length",
                "diameter",
                "mass",
                "volume",
                "pack_count",
                "per_unit_quantity",
            ),
            required_for_match=(),
        )
        batch = LabelingBatch(
            data_kind="business",
            source_workset_manifest_sha256=workset_pin,
            guideline=guideline,
            policy=policy,
            extractor=extractor_reference(),
            attribute_rules_sha256=contract_sha256(load_attribute_rules()),
            items=tuple(items),
        )
        return write_labeling_setup(output, batch, config, source_workset=workset)
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        raise LabelingPipelineError("Train labeling setup preparation failed") from None


def load_labeling_setup(directory, *, expected_manifest_sha256):
    try:
        root = Path(directory).resolve()
        if digest_file(root / "manifest.json")["sha256"] != expected_manifest_sha256:
            raise ValueError
        manifest = json.loads((root / "manifest.json").read_bytes())
        if manifest["schema_version"] != "candidate_labeling_setup.v1" or set(
            manifest["artifacts"]
        ) != {"batch.json", "config.json"}:
            raise ValueError
        for name, expected in manifest["artifacts"].items():
            if digest_file(root / name) != expected:
                raise ValueError
        batch = LabelingBatch.model_validate_json((root / "batch.json").read_bytes())
        config = parse_labeling_config((root / "config.json").read_bytes())
        validate_protocol(config)
        if isinstance(config, SourceLabelingConfig):
            from entity_matching.annotation.labeling_decision_policy import validate_decision_batch

            validate_decision_batch(batch, config)
        if (
            isinstance(config, OptimizedLabelingConfig)
            and manifest.get("execution_id") != config.execution_id
        ):
            raise ValueError("Execution ID binding failed")
        if (
            contract_sha256(batch) != manifest["batch_sha256"]
            or contract_sha256(config) != manifest["config_sha256"]
            or implementation_sha256() != manifest["implementation_sha256"]
            or manifest["prompt_version"] != protocol_version(config)
            or len(batch.items) > config.max_pairs
            or batch.extractor != extractor_reference()
            or batch.attribute_rules_sha256 != contract_sha256(load_attribute_rules())
        ):
            raise ValueError
        if batch.data_kind == "business":
            _workset_anchor(manifest["source_workset"], batch.source_workset_manifest_sha256)
        return batch, config
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        raise LabelingPipelineError("Labeling setup validation failed") from None


@contextmanager
def exclusive_run(directory):
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    handle = (path / "execution.lock").open("a+b")
    locked = False
    try:
        handle.seek(0, 2)
        if not handle.tell():
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise LabelingPipelineError("This labeling batch is already running") from None
        locked = True
        yield
    finally:
        if locked:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def _initialize(db, batch, config):
    db.executescript("""CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS pairs(item_sha256 TEXT PRIMARY KEY,status TEXT,result TEXT);""")
    signature = (
        contract_sha256(batch) + ":" + contract_sha256(config) + ":" + implementation_sha256()
    )
    found = db.execute("SELECT value FROM meta WHERE key='signature'").fetchone()
    if found and found[0] != signature:
        raise LabelingPipelineError("Run checkpoint signature differs from setup")
    if not found:
        with db:
            db.execute("INSERT INTO meta VALUES ('signature',?)", (signature,))
            db.execute("INSERT INTO meta VALUES ('created_at',?)", (datetime.now(UTC).isoformat(),))
            for item in batch.items:
                db.execute("INSERT INTO pairs VALUES (?,'pending',NULL)", (contract_sha256(item),))
    item_index = {contract_sha256(i): i for i in batch.items}
    expected = set(item_index)
    rows = list(db.execute("SELECT item_sha256,status,result FROM pairs"))
    if {r[0] for r in rows} != expected:
        raise LabelingPipelineError("Run checkpoint items differ from setup")
    for sha, status, result in rows:
        allowed_statuses = {"pending", "in_flight", "review_ready", "failed", "interrupted"}
        if compact_config(config) and config.protocol == "compact_profile.minimal_review.v1":
            allowed_statuses.add("excluded")
        if status not in allowed_statuses:
            raise LabelingPipelineError("Invalid run checkpoint state")
        if result is not None:
            parsed = parse_labeling_result(result)
            if parsed.item_sha256 != sha or parsed.status != status:
                raise LabelingPipelineError("Run result binding failed")
            if isinstance(config, SourceLabelingConfig):
                from entity_matching.annotation.labeling_decision_policy import (
                    validate_decision_checkpoint,
                )

                if parsed.schema_version != "candidate_labeling_result.v5":
                    raise LabelingPipelineError("Unexpected result protocol")
                if parsed.reviewer_status != "not_requested":
                    raise LabelingPipelineError("Unexpected reviewer in labeler-only checkpoint")
                validate_decision_checkpoint(parsed, item_index[sha], config.decision_policy_sha256)
                continue
            for analysis in (parsed.initial, parsed.agent):
                if analysis is not None:
                    item = item_index[sha]
                    if (
                        analysis.purpose != "train"
                        or analysis.policy != batch.policy.reference
                        or analysis.extractor != batch.extractor
                        or analysis.left.record != item.pair.left
                        or analysis.right.record != item.pair.right
                    ):
                        raise LabelingPipelineError("Run analysis source binding failed")
                    validate_analysis_sources(analysis, item.evidence)
            if compact_config(config):
                from entity_matching.annotation.labeling_compact_runtime import (
                    validate_compact_sources,
                )

                validate_compact_sources(parsed, item_index[sha], config, batch=batch)
            elif parsed.schema_version != "candidate_labeling_result.v1":
                raise LabelingPipelineError("Unexpected result protocol")
    with db:
        for sha, status, _ in rows:
            if status == "in_flight":
                if isinstance(config, SourceLabelingConfig):
                    from entity_matching.annotation.labeling_decision_contracts import (
                        SourceLabelingResult,
                    )

                    result = SourceLabelingResult(
                        item_sha256=sha,
                        execution_status="interrupted",
                        error_code="ambiguous_dispatch",
                    )
                    db.execute(
                        "UPDATE pairs SET status='interrupted',result=? WHERE item_sha256=?",
                        (result.model_dump_json(), sha),
                    )
                    continue
                result_class = LabelingResult
                if compact_config(config):
                    from entity_matching.annotation.labeling_compact_contracts import (
                        CompactLabelingResult,
                    )

                    result_class = CompactLabelingResult
                    if config.protocol == "compact_profile.no_explanation.v1":
                        from entity_matching.annotation.labeling_compact_contracts import (
                            NoExplanationLabelingResult,
                        )

                        result_class = NoExplanationLabelingResult
                    elif config.protocol == "compact_profile.minimal_review.v1":
                        from entity_matching.annotation.labeling_minimal_contracts import (
                            MinimalLabelingResult,
                        )

                        result_class = MinimalLabelingResult
                result = result_class(
                    item_sha256=sha, status="interrupted", reason="ambiguous_dispatch_not_replayed"
                )
                db.execute(
                    "UPDATE pairs SET status='interrupted',result=? WHERE item_sha256=?",
                    (result.model_dump_json(), sha),
                )


def export_labeling_run(root, batch, config, db, ledger, *, stop_reason=None, workers=None):
    if isinstance(config, SourceLabelingConfig):
        from entity_matching.annotation.labeling_decision_export import export_source_run

        return export_source_run(
            root, batch, config, db, ledger, stop_reason=stop_reason, workers=workers
        )
    root = Path(root)
    rows = {
        sha: (status, value)
        for sha, status, value in db.execute("SELECT item_sha256,status,result FROM pairs")
    }
    results = [parse_labeling_result(value) for _, value in rows.values() if value is not None]
    ready = [
        (i, parse_labeling_result(rows[contract_sha256(i)][1]))
        for i in batch.items
        if rows[contract_sha256(i)][0] == "review_ready"
    ]
    if ready:
        created = datetime.fromisoformat(
            db.execute("SELECT value FROM meta WHERE key='created_at'").fetchone()[0]
        )
        for reviewer in ("reviewer-01", "reviewer-02"):
            packet_class = CompactWorkReviewPacket if compact_config(config) else WorkReviewPacket
            if compact_config(config) and config.protocol == "compact_profile.no_explanation.v1":
                packet_class = NoExplanationWorkReviewPacket
            if compact_config(config) and config.protocol == "compact_profile.minimal_review.v1":
                packet_class = MinimalWorkReviewPacket
            extra = (
                {"execution_id": config.execution_id or "fixture-unscoped"}
                if compact_config(config)
                else {}
            )
            packet = packet_class(
                reviewer_id=reviewer,
                created_at=created,
                batch_sha256=contract_sha256(batch),
                guideline=batch.guideline,
                items=tuple(i for i, _ in ready),
                results=tuple(r for _, r in ready),
                **extra,
            )
            archive = root / "review-packets"
            archive.mkdir(exist_ok=True)
            pin = contract_sha256(packet)
            write_json(archive / (pin + ".json"), packet.model_dump(mode="json"))
            (root / (reviewer + ".html")).write_text(render_work_review(packet), encoding="utf-8")
    report = {
        "schema_version": "candidate_labeling_run_report.v1",
        "input_pairs": len(batch.items),
        "states": dict(Counter(s for s, _ in rows.values())),
        "failure_reasons": dict(Counter(r.reason for r in results if r.status != "review_ready")),
        "final_labels": dict(
            Counter(r.agent.decision.label for r in results if r.status == "review_ready")
        ),
        "agent_label_changes": sum(r.review_action == "revise" for r in results),
        "tool_calls": dict(
            db.execute(
                "SELECT tool_name,COUNT(*) FROM calls WHERE tool_name IS NOT NULL GROUP BY tool_name"
            )
        ),
        "role_usage": ledger.report(),
        "cost_usd": None,
        "billing": "external_meter_only",
        "stop_reason": stop_reason,
        "human_review": human_review_report(db),
        "label_accuracy": "NOT_EVALUATED_NO_INDEPENDENT_REFERENCE",
        "gold_pairs": 0,
        "http_status_counts": {
            str(code): count
            for code, count in db.execute(
                "SELECT http_status,COUNT(*) FROM calls WHERE http_status IS NOT NULL GROUP BY http_status"
            )
        },
    }
    if workers is not None:
        report["workers"] = workers
    if compact_config(config):
        report["schema_version"] = "candidate_labeling_run_report.v2"
        report["protocol"] = config.protocol
        if config.protocol == "compact_profile.no_explanation.v1":
            report["schema_version"] = "candidate_labeling_run_report.v3"
            report["explanation_requested"] = False
        report["execution_id"] = config.execution_id
        report["models"] = {"llm": config.annotator_model, "agent": config.agent_model}
        report["identity_profile_sha256"] = config.profile_config_sha256
        report["timing"] = observation_report(db)
        report["stage_metrics"] = stage_report(db, len(batch.items))
        report["agent_action_counts"] = dict(
            db.execute(
                "SELECT agent_action,COUNT(*) FROM calls WHERE agent_action IS NOT NULL GROUP BY agent_action"
            )
        )
        for role, usage in report["role_usage"].items():
            n, created, read, missing_cache, missing_input = db.execute(
                "SELECT COUNT(*),COALESCE(SUM(cache_creation_input_tokens),0),"
                "COALESCE(SUM(cache_read_input_tokens),0),"
                "SUM(cache_creation_input_tokens IS NULL OR cache_read_input_tokens IS NULL),"
                "SUM(input_tokens IS NULL) FROM calls WHERE role=?",
                (role,),
            ).fetchone()
            usage.update(
                cache_creation_input_tokens=created,
                cache_read_input_tokens=read,
                missing_cache_usage_calls=missing_cache or 0,
                uncached_input_tokens=(usage["input_tokens"] - created - read)
                if n and not missing_cache and not missing_input
                else None,
            )
        report["policy_review_pairs"] = sum(
            r.routing == "policy_review" for r in results if r.status == "review_ready"
        )
        report["profile_resolutions"] = dict(
            Counter(r.agent_profile.resolution for r in results if r.status == "review_ready")
        )
        report["end_to_end"] = {
            "denominator": len(batch.items),
            "review_ready": len(ready),
            "failed": sum(r.status == "failed" for r in results),
            "interrupted": sum(r.status == "interrupted" for r in results),
            "not_completed": len(batch.items) - len(ready),
            "label_accuracy": "NOT_EVALUATED_NO_INDEPENDENT_REFERENCE",
            "policy_review_pairs": report["policy_review_pairs"],
            "review_ready_without_policy_hold": len(ready) - report["policy_review_pairs"],
        }
    if compact_config(config) and config.protocol == "compact_profile.minimal_review.v1":
        from entity_matching.annotation.labeling_minimal_policy import shadow_reference_metrics

        minimal = [r for r in results if r.schema_version == "candidate_labeling_result.v4"]
        report["schema_version"] = "candidate_labeling_run_report.v4"
        report["explanation_requested"] = False
        report["scope_mode"] = config.scope_mode
        report["excluded_pairs"] = sum(r.status == "excluded" for r in minimal)
        report["failure_reasons"] = dict(
            Counter(r.reason for r in minimal if r.status in {"failed", "interrupted"})
        )
        report["scope_eligibility"] = dict(
            Counter(r.scope.eligibility for r in minimal if r.scope is not None)
        )
        report["scope_rule_counts"] = dict(
            Counter(rule for r in minimal if r.scope is not None for rule in r.scope.rule_ids)
        )
        report["eligible_pairs"] = len(batch.items) - report["excluded_pairs"]
        report["controller_gate_passed_labels"] = dict(
            Counter(
                r.agent.decision.label
                for r in minimal
                if r.status == "review_ready"
                and r.agent_gate.accepted
                and r.routing != "policy_review"
            )
        )
        report["patch_block_codes"] = dict(
            Counter(
                code
                for r in minimal
                if r.patch_audit is not None
                for code in r.patch_audit.block_codes
            )
        )
        report["extractor_gap_pairs"] = sum(
            r.patch_audit is not None and r.patch_audit.issue_code == "extractor_gap"
            for r in minimal
        )
        report["shadow_router"] = {
            "mode": "shadow_all_eligible_proposals",
            "would_route": sum(
                r.shadow_route is not None and r.shadow_route.would_route for r in minimal
            ),
            "would_not_route": sum(
                r.shadow_route is not None and not r.shadow_route.would_route for r in minimal
            ),
            "basis": "before_agent_output",
            "selective_calls_enabled": False,
            "human_reference": shadow_reference_metrics(minimal, {}),
        }
        report["end_to_end"].update(
            excluded=report["excluded_pairs"],
            eligible_denominator=report["eligible_pairs"],
            not_completed=len(batch.items) - len(ready) - report["excluded_pairs"],
        )
    write_json(root / "report.json", report)
    write_json(root / "results.json", [r.model_dump(mode="json") for r in results])
    write_json(
        root / "calls.json",
        [
            dict(zip([d[0] for d in cursor.description], row))
            for cursor in [db.execute("SELECT * FROM calls ORDER BY seq")]
            for row in cursor
        ],
    )
    artifacts = [p for p in root.iterdir() if p.is_file() and p.suffix in {".json", ".html"}]
    write_json(
        root / "review_manifest.json",
        {
            "schema_version": "candidate_labeling_review_export.v1",
            "batch_sha256": contract_sha256(batch),
            "artifacts": {
                p.name: digest_file(p) for p in artifacts if p.name != "review_manifest.json"
            },
        },
    )
    return report


def run_labeling_setup(
    directory, *, expected_manifest_sha256, live=False, provider=None, max_new_pairs=None, workers=1
):
    batch, config = load_labeling_setup(
        directory, expected_manifest_sha256=expected_manifest_sha256
    )
    if max_new_pairs is not None and (
        type(max_new_pairs) is not int or not 1 <= max_new_pairs <= config.max_pairs
    ):
        raise LabelingPipelineError("Invalid operator pair limit")
    if type(workers) is not int or not 1 <= workers <= 4:
        raise LabelingPipelineError("Invalid worker count")
    if config.provider == "hhtech":
        if not live or provider is not None:
            raise LabelingPipelineError(
                "Live HH Tech requires explicit launch and built-in provider"
            )
        required_roles = (
            ("annotator",) if isinstance(config, SourceLabelingConfig) else ("annotator", "agent")
        )
        credentials_available = (
            all(HHTechProvider.role_credential_available(r) for r in required_roles)
            if isinstance(config, OptimizedLabelingConfig)
            else all(
                HHTechProvider.credential_available(m)
                for m in (config.annotator_model, config.agent_model)
            )
        )
        if not credentials_available:
            raise LabelingPipelineError(
                "Required model credentials are unavailable before dispatch"
            )
        provider = HHTechProvider()
    elif batch.data_kind != "fabricated" or live or provider is None or provider.name != "fixture":
        raise LabelingPipelineError("Fixture provider is restricted to fabricated offline batches")
    root = Path(directory) / "run"
    with exclusive_run(root), closing(sqlite3.connect(root / "ledger.sqlite3")) as db:
        _initialize(db, batch, config)
        ledger = CallLedger(db, config)
        cache = SharedExtractionCache()
        stop_reason = None
        with execution_phase(db, workers=workers, cache=cache):
            if workers > 1:
                from entity_matching.annotation.labeling_parallel import run_parallel_pairs

                stop_reason = run_parallel_pairs(
                    root,
                    db,
                    batch,
                    config,
                    provider,
                    workers=workers,
                    max_new_pairs=max_new_pairs,
                    cache=cache,
                )
            else:
                failures = processed = 0
                for item in batch.items:
                    sha = contract_sha256(item)
                    if (
                        db.execute(
                            "SELECT status FROM pairs WHERE item_sha256=?", (sha,)
                        ).fetchone()[0]
                        != "pending"
                    ):
                        continue
                    if max_new_pairs is not None and processed >= max_new_pairs:
                        stop_reason = "operator_pair_limit"
                        break
                    queued = time.monotonic()
                    db.execute("UPDATE pairs SET status='in_flight' WHERE item_sha256=?", (sha,))
                    db.commit()
                    processed += 1
                    started = time.monotonic()
                    result, halt = run_labeling_pair(
                        item, batch, config, provider, ledger, cache=cache
                    )
                    with db:
                        db.execute(
                            "UPDATE pairs SET status=?,result=? WHERE item_sha256=?",
                            (result.status, result.model_dump_json(), sha),
                        )
                        observe_pair(db, sha, queued, started, time.monotonic())
                    failures = failures + 1 if result.status in {"failed", "interrupted"} else 0
                    if halt or failures >= config.max_consecutive_failures:
                        stop_reason = result.reason
                        break
        return export_labeling_run(
            root, batch, config, db, ledger, stop_reason=stop_reason, workers=workers
        )


def import_labeling_review(
    directory, submission_path, *, expected_manifest_sha256, timing_path=None
):
    batch, config = load_labeling_setup(
        directory, expected_manifest_sha256=expected_manifest_sha256
    )
    try:
        path = Path(submission_path)
        if path.stat().st_size > 2 * 1024 * 1024:
            raise ValueError
        submission = WorkReviewSubmission.model_validate_json(path.read_bytes())
        root = Path(directory) / "run"
        with exclusive_run(root), closing(sqlite3.connect(root / "ledger.sqlite3")) as db:
            _initialize(db, batch, config)
            packet = parse_work_review_packet(
                (root / "review-packets" / (submission.packet_sha256 + ".json")).read_bytes()
            )
            if packet.batch_sha256 != contract_sha256(batch):
                raise ValueError
            if isinstance(config, SourceLabelingConfig) and (
                packet.schema_version != "candidate_review_packet.v5"
                or packet.origin_sha256 != expected_manifest_sha256
            ):
                raise ValueError("Decision review origin binding failed")
            if (
                compact_config(config) or isinstance(config, SourceLabelingConfig)
            ) and packet.execution_id != (config.execution_id or "fixture-unscoped"):
                raise ValueError("Review execution binding failed")
            for item, result in zip(packet.items, packet.results, strict=True):
                row = db.execute(
                    "SELECT status,result FROM pairs WHERE item_sha256=?", (contract_sha256(item),)
                ).fetchone()
                if (
                    row is None
                    or row[0] != "review_ready"
                    or parse_labeling_result(row[1]) != result
                ):
                    raise ValueError
            if timing_path is not None:
                from entity_matching.annotation.labeling_decision_review import import_review_timing

                # Validate/store timing in a savepoint before committing human labels.
                db.execute("SAVEPOINT review_timing")
                try:
                    import_review_timing(db, packet, timing_path)
                    report = import_work_review(db, packet, submission)
                except BaseException:
                    if db.in_transaction:
                        db.execute("ROLLBACK")
                    raise
            else:
                report = import_work_review(db, packet, submission)
            export_labeling_run(root, batch, config, db, CallLedger(db, config))
            return report
    except (ValueError, TypeError, KeyError, OSError, AttributeError, sqlite3.Error):
        raise LabelingPipelineError("Human review import failed") from None
