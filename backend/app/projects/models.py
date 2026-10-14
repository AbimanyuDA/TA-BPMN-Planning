from datetime import datetime
from pathlib import PurePosixPath
from typing import Annotated, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.core.layers import Layer

ProjectName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class LayerRule(BaseModel):
    """Overrides the guessed layer for files matching `glob` (relative to the project root)."""

    model_config = ConfigDict(frozen=True)

    glob: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    layer: Layer

    @field_validator("glob")
    @classmethod
    def _stay_inside_project(cls, value: str) -> str:
        if value.startswith("/") or ".." in PurePosixPath(value).parts:
            raise ValueError("glob must be relative to the project root and must not contain '..'")
        return value


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ProjectName
    root_path: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    layer_rules: list[LayerRule] = Field(default_factory=list, max_length=100)


class ProjectUpdate(BaseModel):
    """root_path is deliberately absent: a different folder is a different project."""

    model_config = ConfigDict(extra="forbid")

    name: ProjectName | None = None
    layer_rules: list[LayerRule] | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        if self.name is None and self.layer_rules is None:
            raise ValueError("send at least one of: name, layer_rules")
        return self


class Project(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    root_path: str
    layer_rules: list[LayerRule]
    created_at: datetime
    updated_at: datetime
