"""The baseline mapping: which code implements each BPMN task, per layer.

A link points at code by a reference that survives re-indexing (a symbol's file and name, a route,
a table, a file), never by a snapshot id. An exemption records that a layer does not apply to a
task, so "not mapped yet" and "nothing to map" can be told apart.
"""

import re
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
    field_validator,
    model_validator,
)

from app.core.layers import Layer
from app.indexing.routes import normalise_route

MAPPED_LAYERS: tuple[Layer, ...] = (
    Layer.UI,
    Layer.STYLE,
    Layer.API,
    Layer.USECASE,
    Layer.DB,
    Layer.STATE,
    Layer.TEST,
)
TargetKind = Literal["symbol", "route", "table", "file"]
LinkStatus = Literal["suggested", "confirmed", "rejected"]
LinkSource = Literal["manual", "agent", "trace", "import"]
ExemptionStatus = Literal["suggested", "confirmed"]
LayerState = Literal["confirmed", "not_applicable", "suggested", "missing"]

_ROUTE = re.compile(r"^(GET|POST|PUT|PATCH|DELETE) /\S*$")
Reason = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]


class Target(BaseModel):
    """`symbol`: `path::name`; `route`: `METHOD /path` as the index normalises it (parameters
    become `{}`); `table`: the table name; `file`: the path from the project root."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: TargetKind
    ref: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]

    @field_validator("ref")
    @classmethod
    def _normalise_route(cls, ref: str, info: ValidationInfo) -> str:
        """`post /orders/{id}/submit` and `POST /orders/:id/submit` name the same route."""
        if info.data.get("kind") != "route":
            return ref
        method, _, path = ref.partition(" ")
        path = path.strip()
        if not path.startswith("/"):
            return ref
        return f"{method.upper()} {normalise_route(path)}"

    @model_validator(mode="after")
    def _check_ref(self) -> Self:
        if self.kind == "symbol" and "::" not in self.ref:
            raise ValueError("a symbol reference looks like path/to/file.go::FunctionName")
        if self.kind == "route" and not _ROUTE.match(self.ref):
            raise ValueError("a route reference looks like POST /purchase-requests/{}/submit")
        if self.kind in ("symbol", "file") and (self.ref.startswith("/") or ".." in self.ref):
            raise ValueError("paths are relative to the project root")
        return self

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.ref}"


class Location(BaseModel):
    model_config = ConfigDict(frozen=True)

    path: str
    start_line: int
    end_line: int
    symbol: str | None = None
    layer: str | None = None


class TraceLink(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    process_id: str
    activity_id: str
    layer: Layer
    target: Target
    status: LinkStatus
    source: LinkSource
    confidence: float | None = None
    reason: str = ""
    created_at: datetime
    updated_at: datetime

    @property
    def identity(self) -> str:
        return link_identity(self.process_id, self.activity_id, self.layer, self.target)

    @property
    def human_decided(self) -> bool:
        return self.status != "suggested" or self.source == "manual"


class Exemption(BaseModel):
    model_config = ConfigDict(frozen=True)

    process_id: str
    activity_id: str
    layer: Layer
    status: ExemptionStatus
    source: LinkSource
    reason: str
    created_at: datetime
    updated_at: datetime

    @property
    def identity(self) -> str:
        return exemption_identity(self.process_id, self.activity_id, self.layer)


def link_identity(process_id: str, activity_id: str, layer: str, target: Target) -> str:
    return f"{process_id}|{activity_id}|{layer}|{target.key}"


def exemption_identity(process_id: str, activity_id: str, layer: str) -> str:
    return f"{process_id}|{activity_id}|{layer}"


# --- requests ---------------------------------------------------------------------------------

ActivityId = Annotated[str, StringConstraints(min_length=1, max_length=200)]


def _mapped(layer: Layer) -> Layer:
    if layer not in MAPPED_LAYERS:
        raise ValueError(f"{layer} is not mapped per task; use one of {', '.join(MAPPED_LAYERS)}")
    return layer


class LinkCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activity_id: ActivityId
    layer: Layer
    target: Target
    reason: Reason = ""

    @model_validator(mode="after")
    def _layer(self) -> Self:
        _mapped(self.layer)
        return self


class LinkUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: LinkStatus | None = None
    target: Target | None = None
    reason: Reason | None = None


class ExemptionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activity_id: ActivityId
    layer: Layer
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]

    @model_validator(mode="after")
    def _layer(self) -> Self:
        _mapped(self.layer)
        return self


class SuggestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activity_ids: list[ActivityId] | None = Field(default=None, max_length=500)


# --- views ------------------------------------------------------------------------------------


class LinkView(BaseModel):
    id: str
    activity_id: str
    layer: Layer
    target: Target
    status: LinkStatus
    source: LinkSource
    confidence: float | None
    reason: str
    location: Location | None
    stale: bool
    updated_at: datetime


class ExemptionView(BaseModel):
    status: ExemptionStatus
    source: LinkSource
    reason: str
    updated_at: datetime


class LayerView(BaseModel):
    layer: Layer
    state: LayerState
    links: list[LinkView]
    exemption: ExemptionView | None


class ActivityView(BaseModel):
    id: str
    name: str
    type: str
    lane: str | None
    layers: list[LayerView]
    decided: int


class MappingSummary(BaseModel):
    activities: int
    decided: int
    total: int
    suggested: int
    stale: int


class MappingView(BaseModel):
    process_id: str
    snapshot_id: str | None
    indexed_at: datetime | None
    activities: list[ActivityView]
    orphans: list[LinkView]
    summary: MappingSummary


class TargetOption(BaseModel):
    target: Target
    layer: str
    location: Location
