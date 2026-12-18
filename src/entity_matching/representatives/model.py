from pathlib import Path

from pydantic import BaseModel, ConfigDict

from entity_matching.catalog.source import digest_file
from entity_matching.representatives.contracts import (
    RepresentativeError,
    SemanticModelConfig,
)


class SemanticModelError(RepresentativeError):
    pass


class SemanticModelManifest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    schema_version: str
    status: str
    model_id: str
    revision: str
    backend: str
    quantization: str
    dimension: int
    max_sequence_length: int
    onnx_file: str
    artifacts: dict[str, dict]


def verify_semantic_model(directory: Path, config: SemanticModelConfig) -> SemanticModelManifest:
    root = Path(directory).resolve()
    try:
        manifest = SemanticModelManifest.model_validate_json((root / "manifest.json").read_bytes())
        expected = {
            "model_id": config.model_id,
            "revision": config.revision,
            "backend": config.backend,
            "quantization": config.quantization,
            "dimension": config.dimension,
            "max_sequence_length": config.max_sequence_length,
        }
        actual = {key: getattr(manifest, key) for key in expected}
        if (manifest.schema_version != "semantic_model_artifact.v1"
                or manifest.status != "complete"
                or actual != expected or not manifest.artifacts):
            raise SemanticModelError("Model artifact differs from configuration")
        model_root = root / "model"
        for name, digest in manifest.artifacts.items():
            path = (model_root / name).resolve()
            if model_root not in path.parents or not path.is_file() or digest_file(path) != digest:
                raise SemanticModelError("Model artifact integrity mismatch")
        onnx_path = (model_root / manifest.onnx_file).resolve()
        if model_root not in onnx_path.parents or not onnx_path.is_file():
            raise SemanticModelError("Configured ONNX model is missing")
        return manifest
    except SemanticModelError:
        raise
    except (OSError, ValueError, KeyError, TypeError):
        raise SemanticModelError("Cannot verify semantic model artifact") from None


class SentenceEncoder:
    def __init__(self, model_directory: Path, config: SemanticModelConfig):
        manifest = verify_semantic_model(model_directory, config)
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError:
            raise SemanticModelError("Semantic dependency group is not installed") from None
        self.config = config
        self.model = SentenceTransformer(
            str(Path(model_directory).resolve() / "model"),
            backend="onnx",
            device="cpu",
            local_files_only=True,
            model_kwargs={"file_name": manifest.onnx_file},
        )
        self.model.max_seq_length = config.max_sequence_length

    def _encode(self, texts: list[str], prefix: str):
        vectors = self.model.encode(
            [prefix + text for text in texts],
            batch_size=self.config.batch_size,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        if vectors.ndim != 2 or vectors.shape[1] != self.config.dimension:
            raise SemanticModelError("Encoder returned an unexpected vector shape")
        return vectors.astype("float32", copy=False)

    def encode_passages(self, texts: list[str]):
        return self._encode(texts, self.config.passage_prefix)
