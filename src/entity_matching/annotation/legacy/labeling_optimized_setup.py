"""Pin independent optimized runs to one historical comparison selection; no API."""

import json
import os
import re
import sqlite3
import uuid
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from entity_matching.annotation.contracts import VersionedReference, contract_sha256
from entity_matching.annotation.evidence_contracts import text_sha256
from entity_matching.annotation.labeling_contracts import (
    LabelingBatch,
    OptimizedLabelingConfig,
    parse_labeling_config,
)
from entity_matching.annotation.labeling_pipeline import (
    LabelingPipelineError,
    load_labeling_setup,
    write_labeling_setup,
)

SELECTION_PIN = "f5796053f0b4be2e1170b63fd69054ea3210629a8851186c41fbcc7e0f730821"
DEFAULT_SELECTION = Path("data/annotation/comparison-40-2026-10-30")
DEFAULT_OUTPUT = Path("data/annotation/optimized-comparison-40-v1")
DEFAULT_INDEX = Path("configs/annotation/legacy/optimized40_launches.v1.json")
RECIPES = {
    "sonnet-opus": Path("configs/annotation/legacy/optimized_sonnet_opus.v2.json"),
    "haiku-sonnet": Path("configs/annotation/legacy/optimized_haiku_sonnet.v2.json"),
}
NO_EXPLANATION_RECIPES = {
    "sonnet-opus": Path("configs/annotation/legacy/optimized_sonnet_opus_no_explanation.v3.json"),
    "haiku-sonnet": Path("configs/annotation/legacy/optimized_haiku_sonnet_no_explanation.v3.json"),
}
MINIMAL_RECIPES = {
    "sonnet-opus": Path("configs/annotation/legacy/optimized_sonnet_opus_minimal.v4.json"),
    "haiku-sonnet": Path("configs/annotation/legacy/optimized_haiku_sonnet_minimal.v4.json"),
}
SONNET_DEFAULT_RECIPES = {
    "sonnet-sonnet": Path("configs/annotation/legacy/optimized_sonnet_sonnet_minimal.v4.json"),
}
SONNET_DEFAULT_JOBS = tuple(f"sonnet-sonnet-{suffix}" for suffix in ("r1", "r2", "smoke"))
JOBS = tuple(f"{name}-{suffix}" for name in RECIPES for suffix in ("r1", "r2", "smoke"))


def effective_batch(batch, profile_pin, *, no_explanations=False, minimal_review=False):
    from entity_matching.annotation.labeling_profiles import load_profiles
    from entity_matching.annotation.legacy.labeling_compact_runtime import (
        POLICY,
        POLICY_NO_EXPLANATION,
    )

    profiles = load_profiles(profile_pin)
    appendix = [
        "\n\nPOLICY BỔ SUNG V1 — 30/10/2026: thuộc tính bắt buộc để match.",
        "Missing không phải conflict. Quote đúng nguồn chưa xác nhận nhãn SKU đúng.",
        "Match chưa đủ coverage phải kiểm policy; không tự phê duyệt gold.",
        "Các nhóm ngoài profile giữ guideline chung và human/policy review.",
        POLICY_NO_EXPLANATION if no_explanations else POLICY,
        "Common required: " + ", ".join(profiles["common_required"]),
        "Industrial identity policy: "
        + json.dumps(profiles["generic_industrial_identity"], ensure_ascii=False),
    ]
    for profile in profiles["profiles"]:
        appendix.append(profile["id"] + ": " + ", ".join(profile["required"]))
        appendix.extend(c["when"] + " → " + ", ".join(c["require"]) for c in profile["conditional"])
    if minimal_review:
        appendix.append(
            "Minimal review v1: Agent patches decisions only; no new facts or match upgrades. Controller requires role-compatible discriminator proof, common fallback floor and shadow scope/router; no automatic gold."
        )
    guideline = batch.guideline + "\n".join(appendix)
    reference = VersionedReference(
        version="material_goods.minimal_review.v1"
        if minimal_review
        else "material_goods.compact_policy.no_explanation.v1"
        if no_explanations
        else "material_goods.compact_policy.v1",
        sha256=text_sha256(guideline),
    )
    return LabelingBatch.model_validate_json(
        batch.model_copy(
            update={
                "guideline": guideline,
                "policy": batch.policy.model_copy(update={"reference": reference}),
            }
        ).model_dump_json()
    )


def pin(path):
    return text_sha256(Path(path).read_bytes().decode("utf-8"))


def write_json(path, data):
    with Path(path).open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def selection_batch(directory, expected_pin):
    directory = Path(directory).resolve()
    if pin(directory / "selection-manifest.json") != expected_pin:
        raise ValueError("Comparison selection pin mismatch")
    manifest = json.loads((directory / "selection-manifest.json").read_bytes())
    if (
        manifest["schema_version"] != "historical_comparison_selection.v1"
        or manifest["count"] != 40
    ):
        raise ValueError("Expected the frozen 40-pair selection")
    for filename, expected in manifest["artifacts"].items():
        candidate = (directory / filename).resolve()
        if not candidate.is_relative_to(directory) or pin(candidate) != expected["sha256"]:
            raise ValueError("Frozen comparison artifact drift")
        if candidate.stat().st_size != expected["bytes"]:
            raise ValueError("Frozen comparison artifact size drift")
    # Only dereference the known input artifact; never paths supplied as instructions.
    batch_path = directory / "batch.json"
    if pin(batch_path) != manifest["artifacts"]["batch.json"]["sha256"]:
        raise ValueError("Frozen comparison batch drift")
    batch = LabelingBatch.model_validate_json(batch_path.read_bytes())
    hashes = [contract_sha256(i) for i in batch.items]
    if len(hashes) != 40 or len(set(hashes)) != 40 or hashes != manifest["ordered_item_sha256"]:
        raise ValueError("Frozen comparison identities/order drift")
    if contract_sha256(batch) != manifest["selected_batch_sha256"]:
        raise ValueError("Frozen comparison contract drift")
    return batch, manifest


def prepare_optimized_comparison(
    output=DEFAULT_OUTPUT,
    index=DEFAULT_INDEX,
    *,
    selection=DEFAULT_SELECTION,
    selection_pin=SELECTION_PIN,
    fixture=False,
    no_explanations=False,
    minimal_review=False,
    sonnet_default=False,
):
    """Publish fresh run roots/index; refuse overwrite, never contact provider or read env."""
    try:
        minimal_review = minimal_review or sonnet_default
        no_explanations = no_explanations or minimal_review
        batch, source = selection_batch(selection, selection_pin)
        if batch.data_kind == "business" and selection_pin != SELECTION_PIN:
            raise ValueError("Business comparison must use the authorized frozen40")
        if fixture and batch.data_kind != "fabricated":
            raise ValueError("Fixture preparation requires fabricated records")
        output, index = Path(output).resolve(), Path(index).resolve()
        source_directory = Path(selection).resolve()
        partial = output.with_name(output.name + ".partial")
        if (
            output.exists()
            or partial.exists()
            or index.exists()
            or output.name.endswith(".partial")
        ):
            raise ValueError("Comparison publication requires fresh targets")
        if (
            source_directory == output
            or source_directory in output.parents
            or source_directory in index.parents
        ):
            raise ValueError("Publication must not mutate the frozen selection")
        source_workset = source.get("source_workset") if batch.data_kind == "business" else None
        if source_workset is not None and Path(source_workset).resolve() in index.parents:
            raise ValueError("Publication must not mutate source workset")
        recipes = (
            SONNET_DEFAULT_RECIPES
            if sonnet_default
            else MINIMAL_RECIPES
            if minimal_review
            else NO_EXPLANATION_RECIPES
            if no_explanations
            else RECIPES
        )
        templates = {
            name: parse_labeling_config(path.read_bytes()) for name, path in recipes.items()
        }
        normalized = [
            c.model_dump(exclude={"annotator_model", "agent_model"}) for c in templates.values()
        ]
        if any(value != normalized[0] for value in normalized[1:]) or any(
            not isinstance(c, OptimizedLabelingConfig) for c in templates.values()
        ):
            raise ValueError("Comparison recipes differ beyond the model pair")
        source_batch_sha = contract_sha256(batch)
        batch = effective_batch(
            batch,
            next(iter(templates.values())).profile_config_sha256,
            no_explanations=no_explanations,
            minimal_review=minimal_review,
        )
        partial.mkdir(parents=True)
        experiment = "cmp-" + uuid.uuid4().hex[:12]
        jobs = {}
        for pipeline, template in templates.items():
            for suffix in ("r1", "r2", "smoke"):
                job = f"{pipeline}-{suffix}"
                smoke = suffix == "smoke"
                changes = {"execution_id": experiment + "-" + job}
                if fixture:
                    changes["provider"] = "fixture"
                if smoke:
                    changes |= {"max_pairs": 2, "max_calls": 6, "max_total_tokens": 60000}
                config = parse_labeling_config(
                    template.model_copy(update=changes).model_dump_json()
                )
                selected = batch.model_copy(update={"items": batch.items[:2]}) if smoke else batch
                setup = write_labeling_setup(
                    partial / job, selected, config, source_workset=source_workset
                )
                launch_file = f"launch-{job}.json"
                write_json(
                    partial / launch_file,
                    {
                        "schema_version": "candidate_labeling_launch.v1",
                        "setup_directory": str(output / job),
                        "setup_manifest_sha256": setup["manifest_sha256"],
                    },
                )
                jobs[job] = {
                    "pairs": len(selected.items),
                    "pipeline": pipeline,
                    "launch_file": launch_file,
                    "launch_sha256": pin(partial / launch_file),
                    "setup_manifest_sha256": setup["manifest_sha256"],
                    "models": {"llm": config.annotator_model, "agent": config.agent_model},
                }
        manifest = {
            "schema_version": "optimized_comparison_setup.v4"
            if sonnet_default
            else "optimized_comparison_setup.v3"
            if minimal_review
            else "optimized_comparison_setup.v2"
            if no_explanations
            else "optimized_comparison_setup.v1",
            "experiment_id": experiment,
            "prepared_at_utc": datetime.now(UTC).isoformat(),
            "status_at_preparation": "OFFLINE_PREPARED_NO_API_CALLS",
            "api_calls_during_preparation": 0,
            "selection_directory": str(Path(selection).resolve()),
            "selection_manifest_sha256": selection_pin,
            "ordered_item_sha256": source["ordered_item_sha256"],
            "source_selected_batch_sha256": source_batch_sha,
            "effective_batch_sha256": contract_sha256(batch),
            "effective_policy_version": batch.policy.reference.version,
            "effective_guideline_sha256": batch.policy.reference.sha256,
            "jobs": jobs,
            "paid_smoke_at_preparation": "NOT_RUN",
            "credentials_and_model_entitlements_at_preparation": "NOT_TESTED",
            "comparison": "same_model_two_roles_baseline"
            if sonnet_default
            else "two_pipelines_not_isolated_labeler_effect",
        }
        write_json(partial / "comparison-manifest.json", manifest)
        manifest_pin = pin(partial / "comparison-manifest.json")
        os.rename(partial, output)
        index.parent.mkdir(parents=True, exist_ok=True)
        write_json(
            index,
            {
                "schema_version": "optimized_comparison_index.v4"
                if sonnet_default
                else "optimized_comparison_index.v3"
                if minimal_review
                else "optimized_comparison_index.v2"
                if no_explanations
                else "optimized_comparison_index.v1",
                "comparison_directory": str(output),
                "comparison_manifest_sha256": manifest_pin,
            },
        )
        return {
            "status": "OFFLINE_PREPARED_NO_API_CALLS",
            "jobs": len(jobs),
            "pairs_per_full_run": 40,
            "smoke_pairs": 2,
            "api_calls": 0,
            "index": str(index),
            "comparison_manifest_sha256": manifest_pin,
        }
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        raise LabelingPipelineError("Optimized comparison preparation validation failed") from None


def resolve_optimized_job(index, job, *, validate_setup=True):
    try:
        if job not in set(JOBS) | set(SONNET_DEFAULT_JOBS):
            raise ValueError("Unknown optimized job")
        index = json.loads(Path(index).read_bytes())
        if index["schema_version"] not in {
            "optimized_comparison_index.v1",
            "optimized_comparison_index.v2",
            "optimized_comparison_index.v3",
            "optimized_comparison_index.v4",
        }:
            raise ValueError
        sonnet_default = index["schema_version"] == "optimized_comparison_index.v4"
        minimal_review = (
            sonnet_default or index["schema_version"] == "optimized_comparison_index.v3"
        )
        no_explanations = (
            minimal_review or index["schema_version"] == "optimized_comparison_index.v2"
        )
        recipes = (
            SONNET_DEFAULT_RECIPES
            if sonnet_default
            else MINIMAL_RECIPES
            if minimal_review
            else NO_EXPLANATION_RECIPES
            if no_explanations
            else RECIPES
        )
        expected_schema = (
            "optimized_comparison_setup.v4"
            if sonnet_default
            else "optimized_comparison_setup.v3"
            if minimal_review
            else "optimized_comparison_setup.v2"
            if no_explanations
            else "optimized_comparison_setup.v1"
        )
        root = Path(index["comparison_directory"]).resolve()
        if pin(root / "comparison-manifest.json") != index["comparison_manifest_sha256"]:
            raise ValueError
        manifest = json.loads((root / "comparison-manifest.json").read_bytes())
        expected_jobs = {f"{name}-{suffix}" for name in recipes for suffix in ("r1", "r2", "smoke")}
        if manifest["schema_version"] != expected_schema or set(manifest["jobs"]) != expected_jobs:
            raise ValueError
        if re.fullmatch(r"cmp-[0-9a-f]{12}", manifest["experiment_id"]) is None:
            raise ValueError
        source_batch, source = selection_batch(
            manifest["selection_directory"], manifest["selection_manifest_sha256"]
        )
        if (
            source_batch.data_kind == "business"
            and manifest["selection_manifest_sha256"] != SELECTION_PIN
        ):
            raise ValueError("Business comparison selection changed")
        if source["ordered_item_sha256"] != manifest["ordered_item_sha256"]:
            raise ValueError
        entry = manifest["jobs"][job]
        launch = root / f"launch-{job}.json"
        if entry["launch_file"] != launch.name or pin(launch) != entry["launch_sha256"]:
            raise ValueError
        data = json.loads(launch.read_bytes())
        directory, setup_pin = root / job, entry["setup_manifest_sha256"]
        if (
            data
            != {
                "schema_version": "candidate_labeling_launch.v1",
                "setup_directory": str(directory),
                "setup_manifest_sha256": setup_pin,
            }
            or pin(directory / "manifest.json") != setup_pin
        ):
            raise ValueError
        # Even the launch-only path verifies the pinned batch/config and execution ID.
        setup_meta = json.loads((directory / "manifest.json").read_bytes())
        for filename in ("batch.json", "config.json"):
            if pin(directory / filename) != setup_meta["artifacts"][filename]["sha256"]:
                raise ValueError
        batch = LabelingBatch.model_validate_json((directory / "batch.json").read_bytes())
        config = parse_labeling_config((directory / "config.json").read_bytes())
        if (
            not isinstance(config, OptimizedLabelingConfig)
            or config.execution_id != manifest["experiment_id"] + "-" + job
        ):
            raise ValueError
        count = 2 if job.endswith("-smoke") else 40
        if [contract_sha256(i) for i in batch.items] != source["ordered_item_sha256"][:count]:
            raise ValueError
        pipeline = next(name for name in recipes if job.startswith(name + "-"))
        if entry["pipeline"] != pipeline or entry["pairs"] != count:
            raise ValueError
        template = parse_labeling_config(recipes[pipeline].read_bytes())
        expected_changes = {"execution_id": config.execution_id}
        if count == 2:
            expected_changes |= {"max_pairs": 2, "max_calls": 6, "max_total_tokens": 60000}
        if config.provider == "fixture" and batch.data_kind == "fabricated":
            expected_changes["provider"] = "fixture"
        expected = parse_labeling_config(
            template.model_copy(update=expected_changes).model_dump_json()
        )
        expected_batch = effective_batch(
            source_batch,
            config.profile_config_sha256,
            no_explanations=no_explanations,
            minimal_review=minimal_review,
        )
        if (
            manifest["source_selected_batch_sha256"] != contract_sha256(source_batch)
            or manifest["effective_batch_sha256"] != contract_sha256(expected_batch)
            or manifest["effective_guideline_sha256"] != expected_batch.policy.reference.sha256
        ):
            raise ValueError("Comparison policy lineage mismatch")
        if count == 2:
            expected_batch = expected_batch.model_copy(update={"items": expected_batch.items[:2]})
        if contract_sha256(batch) != contract_sha256(expected_batch):
            raise ValueError("Effective comparison policy/batch drift")
        if config != expected or entry["models"] != {
            "llm": config.annotator_model,
            "agent": config.agent_model,
        }:
            raise ValueError
        if validate_setup:
            load_labeling_setup(directory, expected_manifest_sha256=setup_pin)
        checkpoint = directory / "run/ledger.sqlite3"
        if checkpoint.is_file():
            with closing(sqlite3.connect(checkpoint.as_uri() + "?mode=ro", uri=True)) as db:
                row = db.execute("SELECT value FROM meta WHERE key='signature'").fetchone()
            signature = ":".join(
                setup_meta[k] for k in ("batch_sha256", "config_sha256", "implementation_sha256")
            )
            if row is None or row[0] != signature:
                raise ValueError("Comparison checkpoint execution mismatch")
        return directory, setup_pin, config, count
    except (ValueError, TypeError, KeyError, OSError, AttributeError, sqlite3.Error):
        raise LabelingPipelineError("Optimized comparison index/setup validation failed") from None
