"""Immutable metadata-only draft bundles; source inputs remain external and pinned."""

import json
import os
from pathlib import Path
from typing import Literal

from entity_matching.annotation.contracts import AnnotationContract
from entity_matching.annotation.reference_planning import (
    AdditionalExposureExclusions,
    ReferenceDraft,
    ReferencePlanningConfig,
    inspect_reference_draft,
    plan_blind_reference,
)
from entity_matching.annotation.reserved_sampling import ReservedFrame, ReservedPlan
from entity_matching.annotation.sampling import GroupingLink, SamplingConfig, SamplingError
from entity_matching.catalog.contracts import FileDigest
from entity_matching.catalog.source import digest_file

REQUIRED_SOURCES = {"frame", "reserved_plan", "sampling_config", "reference_config"}
OPTIONAL_SOURCES = {"grouping_links", "additional_exclusions"}
ARTIFACTS = {"draft.json", "report.json"}
MAX_BYTES = 64 * 1024 * 1024


class ReferenceDraftManifest(AnnotationContract):
    schema_version: Literal["blind_reference_draft_bundle.v1"] = "blind_reference_draft_bundle.v1"
    status: Literal["planning_only_pending_reference_protocol"] = (
        "planning_only_pending_reference_protocol"
    )
    api_calls: Literal[0] = 0
    source_digests: dict[str, FileDigest]
    artifacts: dict[str, FileDigest]


def _read(path):
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError
    return data


def _inputs(sources):
    if not REQUIRED_SOURCES <= set(sources) <= REQUIRED_SOURCES | OPTIONAL_SOURCES:
        raise ValueError
    data = {key: _read(path) for key, path in sources.items()}
    digests = {
        key: FileDigest(sha256=text_sha256_bytes(value), bytes=len(value))
        for key, value in data.items()
    }
    args = (
        ReservedFrame.model_validate_json(data["frame"]),
        ReservedPlan.model_validate_json(data["reserved_plan"]),
        SamplingConfig.model_validate_json(data["sampling_config"]),
        ReferencePlanningConfig.model_validate_json(data["reference_config"]),
    )
    kwargs = {}
    if "grouping_links" in data:
        kwargs["grouping_links"] = tuple(
            GroupingLink.model_validate_json(json.dumps(item))
            for item in json.loads(data["grouping_links"])
        )
    if "additional_exclusions" in data:
        kwargs["additional_exclusions"] = AdditionalExposureExclusions.model_validate_json(
            data["additional_exclusions"]
        )
    return args, kwargs, digests


def text_sha256_bytes(data):
    import hashlib

    return hashlib.sha256(data).hexdigest()


def _unchanged(sources, digests):
    if any(digest_file(Path(path)) != digests[key].model_dump() for key, path in sources.items()):
        raise ValueError


def prepare_reference_draft(output, sources):
    """Fresh directory only; partial runs are not releases and cannot be resumed."""
    try:
        output = Path(output).resolve()
        partial = output.with_name(output.name + ".partial")
        if output.exists() or partial.exists() or output.name.endswith(".partial"):
            raise ValueError
        for path in sources.values():
            parent = Path(path).resolve().parent
            if output == parent or output in parent.parents or parent in output.parents:
                raise ValueError
        args, kwargs, digests = _inputs(sources)
        draft = plan_blind_reference(*args, **kwargs)
        report = inspect_reference_draft(draft, *args, **kwargs)
        output.parent.mkdir(parents=True, exist_ok=True)
        partial.mkdir()
        (partial / "draft.json").write_text(
            draft.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
        (partial / "report.json").write_text(
            json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8"
        )
        manifest = ReferenceDraftManifest(
            source_digests=digests,
            artifacts={
                name: FileDigest(**digest_file(partial / name)) for name in sorted(ARTIFACTS)
            },
        )
        (partial / "manifest.json").write_text(
            manifest.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
        manifest_sha = digest_file(partial / "manifest.json")["sha256"]
        verify_reference_draft(partial, sources, expected_manifest_sha256=manifest_sha)
        _unchanged(sources, digests)
        if output.exists():
            raise ValueError
        os.rename(partial, output)
        return report | {"manifest_sha256": manifest_sha, "api_calls": 0}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        raise SamplingError(
            "Reference draft preparation failed; no complete bundle published"
        ) from None


def verify_reference_draft(directory, sources, *, expected_manifest_sha256):
    """Require caller's manifest pin and replay from source files, not self-declared hashes."""
    try:
        root = Path(directory).resolve()
        manifest_bytes = _read(root / "manifest.json")
        if text_sha256_bytes(manifest_bytes) != expected_manifest_sha256:
            raise ValueError
        manifest = ReferenceDraftManifest.model_validate_json(manifest_bytes)
        if set(manifest.artifacts) != ARTIFACTS:
            raise ValueError
        for name, expected in manifest.artifacts.items():
            path = root / name
            if path.resolve().parent != root or digest_file(path) != expected.model_dump():
                raise ValueError
        args, kwargs, digests = _inputs(sources)
        if digests != manifest.source_digests:
            raise ValueError
        draft = ReferenceDraft.model_validate_json(_read(root / "draft.json"))
        report = inspect_reference_draft(draft, *args, **kwargs)
        if json.loads(_read(root / "report.json")) != report:
            raise ValueError
        _unchanged(sources, digests)
        return report
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        raise SamplingError("Reference draft bundle verification failed") from None
