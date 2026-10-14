"""The change plan: what to do, file by file, for a set of BPMN changes, with the evidence for it.

Immutable once stored. It is built to be read by people and, later, by a code generation step, so
every step names an exact target and every claim cites an excerpt of the indexed code.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

PlanLayer = Literal["ui", "style", "api", "usecase", "db", "state", "test"]
Action = Literal["CREATE", "MODIFY", "DELETE"]
EvidenceKind = Literal["baseline", "suggested", "graph", "search", "exemplar"]
Trust = Literal["confirmed_baseline", "suggested", "inferred"]
CoverageStatus = Literal["addressed", "not_applicable", "missing"]
Severity = Literal["high", "medium", "low"]

# Order in which a developer would build the change: data first, screens and tests last.
LAYER_ORDER: tuple[PlanLayer, ...] = ("db", "state", "usecase", "api", "ui", "style", "test")


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class Evidence(Frozen):
    id: str  # E1, E2, ... as shown to the model
    path: str
    start_line: int
    end_line: int
    quote: str
    kind: EvidenceKind
    symbol: str | None = None
    layer: str | None = None


class StepTarget(Frozen):
    path: str
    symbol: str | None = None


class CodeSketch(Frozen):
    language: str
    content: str


class Step(Frozen):
    id: str
    change_ids: tuple[str, ...]
    layer: PlanLayer
    action: Action
    target: StepTarget
    title: str
    description: str
    rationale: str
    evidence: tuple[Evidence, ...]
    code_sketch: CodeSketch | None
    depends_on: tuple[str, ...]
    acceptance_criteria: tuple[str, ...]
    confidence: float
    trust: Trust
    checklist_items: tuple[str, ...] = ()  # checklist item ids this step addresses


class ChangeRef(Frozen):
    id: str
    type: str
    summary: str
    needs_human: bool


class ChecklistCoverage(Frozen):
    change_id: str
    item_id: str
    layer: PlanLayer
    text: str
    status: CoverageStatus
    step_ids: tuple[str, ...] = ()
    reason: str | None = None


class Finding(Frozen):
    severity: Severity
    message: str
    step_ids: tuple[str, ...] = ()
    layer: PlanLayer | None = None  # the layer that has to fix it, when known


class Review(Frozen):
    findings: tuple[Finding, ...] = ()
    passed_checks: tuple[str, ...] = ()


class Dropped(Frozen):
    """Something the validator removed, kept so hallucinations can be counted and shown."""

    what: Literal["step", "symbol", "evidence", "item"]
    reason: str
    detail: str


class Validation(Frozen):
    dropped: tuple[Dropped, ...] = ()
    notes: tuple[str, ...] = ()


class TraceEntry(Frozen):
    node: str
    summary: str
    duration_ms: int
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0


class RunInfo(Frozen):
    models: dict[str, str]
    prompt_version: str
    input_tokens: int
    output_tokens: int
    calls: int
    latency_ms: int
    trace: tuple[TraceEntry, ...] = ()


class Plan(Frozen):
    id: str
    process_id: str
    version: int
    parent_version: int | None = None
    status: Literal["complete", "partial"]
    snapshot_id: str
    bpmn_from_hash: str
    bpmn_to_hash: str
    language: str
    summary: str
    changes: tuple[ChangeRef, ...]
    assumptions: tuple[str, ...] = ()
    open_questions: tuple[str, ...] = ()
    risks: tuple[str, ...] = ()
    user_constraints: tuple[str, ...] = ()
    steps: tuple[Step, ...]
    checklist_coverage: tuple[ChecklistCoverage, ...]
    review: Review
    validation: Validation
    run: RunInfo
    created_at: datetime


class PlanListItem(Frozen):
    id: str
    version: int
    status: Literal["complete", "partial"]
    created_at: datetime
    steps: int
    changes: int
    missing: int


Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
GatewayId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][\w.:-]{0,199}$")]


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: dict[str, str] = Field(default_factory=dict)
    rejected: list[tuple[str, str]] = Field(default_factory=list)
    # Non-free-choice gateways: how the process should behave there, in the user's words.
    gateway_notes: dict[GatewayId, Note] = Field(default_factory=dict, max_length=50)
