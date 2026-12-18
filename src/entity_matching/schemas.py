from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict


def nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("A nonblank string is required")
    return value


Nonblank = Annotated[str, AfterValidator(nonblank)]


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class DomainPolicy(StrictModel):
    policy_version: Nonblank
    domain: Nonblank
    task_type: Literal["identity_matching", "business_mapping"]
    identity_level: Nonblank
    provisional: bool
