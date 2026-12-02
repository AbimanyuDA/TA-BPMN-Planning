from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

VersionKind = Literal["baseline", "draft"]
# L0 landscape, L1 business process, L2 lifecycle, L3 action (app.processes.levels).
Level = Annotated[int, Field(ge=0, le=3)]


class BpmnProcessInfo(BaseModel):
    id: str
    name: str
    level: Level | None = None  # the level the process gets when registered (app.processes.levels)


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
    level: Level | None = None  # left out: read from the folder, file name or process id
    # A process that exists only as a design: the BPMN becomes the draft, and the baseline is its
    # start and end alone (app.processes.skeleton), so every task in it is planned as new.
    new: bool = False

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
    level: Level | None = None


class ProcessUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: Level | None  # null: not on any level


class DiffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to_xml: Annotated[str, StringConstraints(min_length=1, max_length=5 * 1024 * 1024)]
    confirmed: dict[str, str] = Field(default_factory=dict)
    rejected: list[tuple[str, str]] = Field(default_factory=list)
    # Overrides the STACK_HANDLING setting for this diff only, so the ablation can be shown next
    # to the full method without a restart.
    stack_handling: Literal["full", "generic"] | None = None


class StacksRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    xml: Annotated[str, StringConstraints(min_length=1, max_length=5 * 1024 * 1024)]
