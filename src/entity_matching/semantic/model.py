import os
import shutil
from pathlib import Path

from entity_matching.catalog.source import digest_file, encoded
from entity_matching.semantic.contracts import SemanticModelConfig, SemanticModelManifest


class SemanticModelError(ValueError):
    pass


def _tree_digests(root: Path) -> dict[str, dict]:
    return {
        path.relative_to(root).as_posix(): digest_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.name != "manifest.json"
    }


def _write_json(path: Path, value) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(encoded(value) + b"\n")
    os.replace(temporary, path)


def _remove_tree(root: Path, target: Path) -> None:
    root, target = root.resolve(), target.resolve()
    if target.parent != root:
        raise SemanticModelError("Temporary model directory escapes its workspace")
    shutil.rmtree(target)


def prepare_semantic_model(output: Path, config: SemanticModelConfig) -> dict:
    final = Path(output).resolve()
    partial = final.with_name(final.name + ".partial")
    if final.exists() or partial.exists():
        raise SemanticModelError("Model output must be fresh")
    partial.mkdir(parents=True)
    source = partial / "source"
    model_root = partial / "model"
    try:
        try:
            from huggingface_hub import snapshot_download
            from sentence_transformers import SentenceTransformer
            from sentence_transformers.backend import export_dynamic_quantized_onnx_model
        except ImportError:
            raise SemanticModelError("Semantic dependency group is not installed") from None

        snapshot_download(
            repo_id=config.model_id,
            revision=config.revision,
            local_dir=source,
            allow_patterns=["*.json", "*.model", "onnx/model.onnx"],
        )
        encoder = SentenceTransformer(
            str(source),
            backend="onnx",
            device="cpu",
            local_files_only=True,
            model_kwargs={"file_name": "onnx/model.onnx"},
        )
        encoder.max_seq_length = config.max_sequence_length
        shutil.copytree(source, model_root, ignore=shutil.ignore_patterns(".cache"))
        export_dynamic_quantized_onnx_model(
            encoder,
            config.quantization,
            str(model_root),
            file_suffix="qint8_avx2",
        )
        candidates = sorted(model_root.rglob("*qint8_avx2*.onnx"))
        if len(candidates) != 1:
            raise SemanticModelError("Quantized ONNX export did not produce one model")
        onnx_file = candidates[0].relative_to(model_root).as_posix()
        prepared = SentenceTransformer(
            str(model_root),
            backend="onnx",
            device="cpu",
            local_files_only=True,
            model_kwargs={"file_name": onnx_file},
        )
        prepared.max_seq_length = config.max_sequence_length
        probe = prepared.encode(
            [config.query_prefix + "fabricated validation text"],
            batch_size=1,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        if tuple(probe.shape) != (1, config.dimension):
            raise SemanticModelError("Prepared model dimension differs from configuration")
        (model_root / "onnx" / "model.onnx").unlink(missing_ok=True)
        _remove_tree(partial, source)
        manifest = SemanticModelManifest(
            model_id=config.model_id,
            revision=config.revision,
            backend=config.backend,
            quantization=config.quantization,
            dimension=config.dimension,
            max_sequence_length=config.max_sequence_length,
            onnx_file=onnx_file,
            artifacts=_tree_digests(model_root),
        )
        _write_json(partial / "manifest.json", manifest.model_dump(mode="json"))
        os.rename(partial, final)
        return {
            "status": "complete",
            "model_id": config.model_id,
            "revision": config.revision,
            "dimension": config.dimension,
            "files": len(manifest.artifacts),
        }
    except Exception as error:
        if isinstance(error, SemanticModelError):
            raise
        raise SemanticModelError("Semantic model preparation failed") from None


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
        if actual != expected or not manifest.artifacts:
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
    except (OSError, ValueError, KeyError):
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

    def encode_queries(self, texts: list[str]):
        return self._encode(texts, self.config.query_prefix)
