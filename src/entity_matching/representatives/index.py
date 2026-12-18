import json
from pathlib import Path

from entity_matching.catalog.source import digest_file
from entity_matching.representatives.contracts import (
    RepresentativeError,
    RepresentativeIndexConfig,
    RepresentativeIndexLock,
)
from entity_matching.representatives.model import verify_semantic_model

MODEL_DIRECTORY = "semantic_model"
INDEX_SCHEMA = "catalog_hybrid_index_artifact.v1"


def verify_representative_index(directory: Path):
    root = Path(directory).resolve()
    try:
        manifest = json.loads((root / "manifest.json").read_bytes())
        if manifest.get("schema_version") != INDEX_SCHEMA or manifest.get("status") != "complete":
            raise RepresentativeError("Directory is not a complete representative index")
        config = RepresentativeIndexConfig.model_validate(manifest.get("config"))
        lock = RepresentativeIndexLock.model_validate(manifest.get("lock"))
        artifacts = manifest.get("artifacts")
        if not isinstance(artifacts, dict):
            raise RepresentativeError("Representative index artifact list is invalid")
        for name, expected in artifacts.items():
            path = (root / name).resolve()
            if root not in path.parents or not path.is_file() or digest_file(path) != expected:
                raise RepresentativeError("Representative index artifact integrity mismatch")
        verify_semantic_model(root / MODEL_DIRECTORY, config.model)
        if config.lexical.get("matching_scope") != "cross_company":
            raise RepresentativeError("Representative index scope is invalid")
        return manifest, lock, config
    except RepresentativeError:
        raise
    except (OSError, ValueError, KeyError, TypeError):
        raise RepresentativeError("Cannot verify representative index") from None


# Compatibility names used by the representative pipeline and its tests.
verify_hybrid_index = verify_representative_index
