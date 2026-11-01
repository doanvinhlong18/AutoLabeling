"""Offline train audit planning, not reference assignment or semantic validation."""

import hashlib
import json
import os
import random
from collections import Counter, defaultdict
from pathlib import Path
from typing import Literal

from pydantic import Field

from entity_matching.annotation.contracts import AnnotationContract, contract_sha256
from entity_matching.annotation.labeling_contracts import LabelingBatch
from entity_matching.annotation.labeling_profiles import PROFILE_PIN, load_profiles, pair_profile
from entity_matching.annotation.legacy.labeling_minimal_policy import (
    MINIMAL_POLICY_PIN,
    assess_scope,
    load_minimal_policy,
)
from entity_matching.annotation.reserved_sampling import ReservedPlan
from entity_matching.annotation.sampling import SamplingError, _quotas
from entity_matching.annotation.workset import PreparedWorkItem
from entity_matching.catalog.source import digest_file
from entity_matching.lexical.contracts import Sha256

SCOPES = ("in_scope", "out_of_scope", "scope_review")
ERROR = "Train audit planning or verification failed"


class TrainAuditConfig(AnnotationContract):
    schema_version: Literal["train_audit_config.v1"] = "train_audit_config.v1"
    version: str = Field(min_length=1)
    seed: int = Field(ge=0)
    exposure_handling: Literal["annotate_only", "exclude_registered_groups"]
    scope_quotas: dict[Literal["in_scope", "out_of_scope", "scope_review"], int]


class ExposureSource(AnnotationContract):
    path: str = Field(min_length=1, repr=False)
    sha256: Sha256


class AuditExposureRegistry(AnnotationContract):
    schema_version: Literal["train_audit_exposures.v1"] = "train_audit_exposures.v1"
    version: str = Field(min_length=1)
    batches: tuple[ExposureSource, ...] = Field(min_length=1, repr=False)


def _read(path, limit=128 * 1024 * 1024):
    with Path(path).open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError
    return raw


def _digest(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def _implementation():
    directory = Path(__file__).parent
    names = (
        "train_audit.py",
        "sampling.py",
        "contracts.py",
        "workset.py",
        "labeling_profiles.py",
        "legacy/labeling_minimal_policy.py",
        "legacy/labeling_minimal_contracts.py",
        "evidence_contracts.py",
    )
    # Code checkout line endings may differ; source data/config pins stay byte-exact.
    return {name: _digest(_read(directory / name).replace(b"\r\n", b"\n")) for name in names}


def _inputs(workset, manifest_pin, config_path, registry_path):
    root = Path(workset).resolve()
    manifest_raw = _read(root / "manifest.json", 1024 * 1024)
    if _digest(manifest_raw)["sha256"] != manifest_pin:
        raise ValueError
    manifest = json.loads(manifest_raw)
    if manifest["schema_version"] != "gold_candidate_workset.v1":
        raise ValueError
    blobs = {name: _read(root / name) for name in ("train.jsonl", "plan.json")}
    if any(_digest(raw) != manifest["artifacts"][name] for name, raw in blobs.items()):
        raise ValueError
    config_raw, registry_raw = _read(config_path), _read(registry_path)
    config = TrainAuditConfig.model_validate_json(config_raw)
    if set(config.scope_quotas) != set(SCOPES) or any(
        type(n) is not int or n < 1 for n in config.scope_quotas.values()
    ):
        raise ValueError
    registry = AuditExposureRegistry.model_validate_json(registry_raw)
    items = tuple(
        PreparedWorkItem.model_validate_json(row) for row in blobs["train.jsonl"].splitlines()
    )
    parent = ReservedPlan.model_validate_json(blobs["plan.json"])
    assignments = {
        a.pair.pair.pair_id: a for a in parent.assignments if a.purpose == "train" and a.selected
    }
    records, evidence, pair_ids, pair_keys = {}, {}, set(), set()
    for item in items:
        pair = item.pair
        key = pair.left.entity_id, pair.right.entity_id
        if (
            item.purpose != "train"
            or pair.pair_id in pair_ids
            or key in pair_keys
            or assignments[pair.pair_id].pair.pair != pair
        ):
            raise ValueError
        pair_ids.add(pair.pair_id)
        pair_keys.add(key)
        for ref in (pair.left, pair.right):
            if records.setdefault(ref.entity_id, ref) != ref:
                raise ValueError
        for source in item.evidence:
            value = source.status, source.text, source.text_sha256
            if evidence.setdefault((source.record.entity_id, source.field), value) != value:
                raise ValueError
    if not items or pair_ids != set(assignments):
        raise ValueError
    hashes = {contract_sha256(item) for item in items}
    exposed, sources = set(), {}
    for index, source in enumerate(registry.batches):
        path = Path(source.path)
        if not path.is_absolute():
            path = Path(registry_path).resolve().parent / path
        raw = _read(path)
        if _digest(raw)["sha256"] != source.sha256:
            raise ValueError
        batch = LabelingBatch.model_validate_json(raw)
        if (
            batch.source_workset_manifest_sha256 != manifest_pin
            or not {contract_sha256(item) for item in batch.items} <= hashes
        ):
            raise ValueError
        exposed.update(
            ref.entity_id for item in batch.items for ref in (item.pair.left, item.pair.right)
        )
        sources[f"exposure_batch_{index}"] = _digest(raw)
    group_by_record = {}
    for item in items:
        group = assignments[item.pair.pair_id].group_sha256
        for ref in (item.pair.left, item.pair.right):
            if group_by_record.setdefault(ref.entity_id, group) != group:
                raise ValueError
    excluded = {group_by_record[ref] for ref in exposed}
    sources.update({name: _digest(raw) for name, raw in blobs.items()})
    sources.update(
        manifest=_digest(manifest_raw), config=_digest(config_raw), exposures=_digest(registry_raw)
    )
    return items, assignments, group_by_record, excluded, config, sources


def _plan(inputs):
    items, assignments, groups, excluded, config, sources = inputs
    policy, profiles = load_minimal_policy(), load_profiles(PROFILE_PIN)
    strata, scope_counts, profile_counts, record_statuses = (
        defaultdict(list),
        Counter(),
        Counter(),
        Counter(),
    )
    record_units, excluded_pairs, exposure_pairs = {}, 0, 0
    fresh_scope_counts = Counter()
    for item in sorted(items, key=lambda x: x.pair.pair_id):
        scope = assess_scope(item, policy, MINIMAL_POLICY_PIN).eligibility
        status, profile, _, _ = pair_profile(item, profiles)
        profile_key = profile if status == "identified" else status
        scope_counts[scope] += 1
        profile_counts[profile_key] += 1
        units = tuple(sorted(e.status for e in item.evidence if e.field == "trusted_unit_name"))
        for source in item.evidence:
            if source.field == "trusted_unit_name":
                record_units[source.record.entity_id] = source.status
        group = assignments[item.pair.pair_id].group_sha256
        exposed = group in excluded
        remove = exposed and config.exposure_handling == "exclude_registered_groups"
        exposure_pairs += exposed
        if not exposed:
            fresh_scope_counts[scope] += 1
        row = {
            "item_sha256": contract_sha256(item),
            "pair": item.pair.model_dump(mode="json"),
            "parent_group_sha256": group,
            "stratum": f"{scope}|{profile_key}|{'_'.join(units)}|{'registered_group' if exposed else 'unregistered_group'}",
            "scope_signal": scope,
            "registered_exposure_group": exposed,
        }
        if remove:
            excluded_pairs += 1
        else:
            strata[row["stratum"]].append(row)
    selected, stratum_report = [], []
    for scope in SCOPES:
        populations = {
            h: len(rows) for h, rows in strata.items() if rows[0]["scope_signal"] == scope
        }
        target = config.scope_quotas[scope]
        if not populations or sum(populations.values()) < target or target < len(populations):
            raise ValueError
        rest = target - len(populations)
        quotas = (
            _quotas({h: n - 1 for h, n in populations.items()}, rest)
            if rest
            else dict.fromkeys(populations, 0)
        )
        for stratum in sorted(populations):
            n, population = 1 + quotas[stratum], populations[stratum]
            seed = hashlib.sha256(f"train-audit.v1|{config.seed}|{stratum}".encode()).hexdigest()
            rows = random.Random(int(seed, 16)).sample(strata[stratum], n)
            selected.extend(
                {**row, "N_h": population, "n_h": n, "inclusion_probability": n / population}
                for row in rows
            )
            stratum_report.append({"stratum": stratum, "N_h": population, "n_h": n})
    record_statuses.update(record_units.values())
    components = Counter(groups[item.pair.left.entity_id] for item in items)
    report = {
        "schema_version": "train_audit_report.v1",
        "status": "PLANNED_NOT_HUMAN_AUDITED",
        "population": "selected_train_workset_only",
        "pairs": len(items),
        "unique_records": len(groups),
        "parent_groups": len(components),
        "largest_group_pairs": max(components.values()),
        "component_pair_histogram": {
            str(size): count for size, count in sorted(Counter(components.values()).items())
        },
        "scope_rule_counts": dict(sorted(scope_counts.items())),
        "profile_resolver_counts": dict(sorted(profile_counts.items())),
        "unique_record_unit_statuses": dict(sorted(record_statuses.items())),
        "excluded_pairs": excluded_pairs,
        "excluded_groups": len(excluded) if excluded_pairs else 0,
        "registered_exposure_groups": len(excluded),
        "registered_exposure_group_pairs": exposure_pairs,
        "unregistered_group_scope_capacity": {scope: fresh_scope_counts[scope] for scope in SCOPES},
        "exposure_handling": config.exposure_handling,
        "eligible_pairs": len(items) - excluded_pairs,
        "selected_pairs": len(selected),
        "selected_unique_records": len(
            {
                r["entity_id"]
                for row in selected
                for r in (row["pair"]["left"], row["pair"]["right"])
            }
        ),
        "selected_groups": len({row["parent_group_sha256"] for row in selected}),
        "scope_sample_counts": dict(
            sorted(Counter(row["scope_signal"] for row in selected).items())
        ),
        "strata": stratum_report,
        "probability_scope": (
            "conditional_on_train_and_registered_exposure_group_exclusions"
            if config.exposure_handling == "exclude_registered_groups"
            else "conditional_on_selected_train_workset"
        ),
        "graph_scope": "parent_candidate_graph_and_source_links_not_true_identity",
        "exposure_limit": "unregistered_and_person_specific_exposure_not_verified",
        "semantic_quality": "NOT_MEASURED",
        "human_judgments": 0,
        "gold_pairs": 0,
        "api_calls": 0,
        "purpose_changed": False,
    }
    plan = {
        "schema_version": "train_audit_plan.v1",
        "status": report["status"],
        "config": config.model_dump(mode="json"),
        "source_digests": sources,
        "implementation": _implementation(),
        "implementation_hash_format": "utf8_source_with_lf_line_endings.v1",
        "scope_policy_sha256": MINIMAL_POLICY_PIN,
        "profile_sha256": PROFILE_PIN,
        "selection": sorted(selected, key=lambda row: row["item_sha256"]),
    }
    return {"plan.json": plan, "report.json": report}


def prepare_train_audit(
    workset, manifest_pin, config_path, registry_path, output, *, verify_pin=None
):
    """Replay pinned inputs; only metadata leaves the immutable train source."""
    try:
        root, output = Path(workset).resolve(), Path(output).resolve()
        if output == root or root in output.parents:
            raise ValueError
        args = workset, manifest_pin, config_path, registry_path
        inputs = _inputs(*args)
        artifacts = _plan(inputs)
        if verify_pin is not None:
            manifest_raw = _read(output / "manifest.json")
            manifest = json.loads(manifest_raw)
            if (
                _digest(manifest_raw)["sha256"] != verify_pin
                or manifest["source_digests"] != inputs[-1]
                or manifest["schema_version"] != "train_audit_bundle.v1"
            ):
                raise ValueError
            if set(manifest["artifacts"]) != set(artifacts):
                raise ValueError
            for name, expected in artifacts.items():
                raw = _read(output / name)
                if _digest(raw) != manifest["artifacts"][name] or json.loads(raw) != expected:
                    raise ValueError
            pin = verify_pin
        else:
            partial = output.with_name(output.name + ".partial")
            if output.exists() or partial.exists() or output.name.endswith(".partial"):
                raise ValueError
            partial.mkdir(parents=True)
            for name, payload in artifacts.items():
                (partial / name).write_text(
                    json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8",
                    newline="\n",
                )
            manifest = {
                "schema_version": "train_audit_bundle.v1",
                "source_digests": inputs[-1],
                "artifacts": {name: digest_file(partial / name) for name in artifacts},
            }
            (partial / "manifest.json").write_text(
                json.dumps(manifest, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
            )
            pin = digest_file(partial / "manifest.json")["sha256"]
            if _inputs(*args)[-1] != inputs[-1]:
                raise ValueError
            os.rename(partial, output)
        return {**artifacts["report.json"], "manifest_sha256": pin}
    except (ValueError, OSError, TypeError, KeyError, AttributeError, SamplingError):
        raise SamplingError(ERROR) from None
