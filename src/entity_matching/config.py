from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from entity_matching.schemas import DomainPolicy, SourceConfig

ModelType = TypeVar("ModelType", bound=BaseModel)


class ConfigurationError(ValueError):
    pass


def read_config(path: Path, schema: type[ModelType]) -> ModelType:
    try:
        return schema.model_validate_json(path.read_bytes())
    except OSError as error:
        raise ConfigurationError("Cannot read configuration file") from error
    except ValidationError as error:
        raise ConfigurationError("Configuration does not match the required schema") from error


def load_source_config(path: Path) -> SourceConfig:
    return read_config(path, SourceConfig)


def load_domain_policy(path: Path) -> DomainPolicy:
    return read_config(path, DomainPolicy)
