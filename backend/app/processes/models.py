from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

VersionKind = Literal["baseline", "draft"]


class BpmnProcessInfo(BaseModel):
    id: str
    name: str


class BpmnFile(BaseModel):
    """A .bpmn file found inside a project folder, with the processes it defines."""

    path: str  # relative to the project root, with forward slashes
    processes: list[BpmnProcessInfo]
    error: str | None = None


class ProcessCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_path: str | None = None
    xml: Annotated[str, StringConstraints(max_length=5 * 1024 * 1024)] | None = None
    file_name: str | None = None
    bpmn_process_id: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        if (self.source_path is None) == (self.xml is None):
            raise ValueError("send either source_path (a file in the project) or xml (an upload)")
        return self


class DraftUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    xml: Annotated[str, StringConstraints(min_length=1, max_length=5 * 1024 * 1024)]


class ProcessVersion(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    kind: VersionKind
    xml_hash: str
    created_at: datetime
    updated_at: datetime


class Process(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    project_id: str
    bpmn_process_id: str
    name: str
    source_path: str | None
    created_at: datetime
    baseline: ProcessVersion
    draft: ProcessVersion | None = None


class DiffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to_xml: Annotated[str, StringConstraints(min_length=1, max_length=5 * 1024 * 1024)]
    confirmed: dict[str, str] = Field(default_factory=dict)
    rejected: list[tuple[str, str]] = Field(default_factory=list)
