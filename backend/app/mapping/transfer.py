"""The mapping as a portable JSON file: to back it up, review it in a pull request, or use a
hand-checked mapping as ground truth when measuring the Agent Mapper."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.layers import Layer
from app.mapping.models import ExemptionStatus, LinkStatus, Reason, Target

FORMAT: Literal["bpmn-change-planner/mapping"] = "bpmn-change-planner/mapping"


class ExportedProcess(BaseModel):
    bpmn_process_id: str
    name: str


class ExportedLink(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activity_id: str = Field(min_length=1, max_length=200)
    layer: Layer
    target: Target
    status: LinkStatus = "confirmed"
    reason: Reason = ""


class ExportedExemption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activity_id: str = Field(min_length=1, max_length=200)
    layer: Layer
    status: ExemptionStatus = "confirmed"
    reason: Reason


class MappingFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["bpmn-change-planner/mapping"] = FORMAT
    version: Literal[1] = 1
    process: ExportedProcess | None = None
    exported_at: datetime | None = None
    links: list[ExportedLink] = Field(default_factory=list, max_length=5000)
    exemptions: list[ExportedExemption] = Field(default_factory=list, max_length=5000)


class ImportResult(BaseModel):
    links: int
    exemptions: int
    skipped_activities: list[str]
