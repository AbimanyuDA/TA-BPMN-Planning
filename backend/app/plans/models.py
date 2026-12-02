"""The change plan: what to do, file by file, for a set of BPMN changes, with the evidence for it.

Immutable once stored. It is built to be read by people and, later, by a code generation step, so
every step names an exact target and every claim cites an excerpt of the indexed code.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints

from app.diff.changes import Change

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
    # The BPMN ids of the element before and after, to colour the plan's diagram; None for
    # plans made before they were kept.
    old_key: str | None = None
    new_key: str | None = None
    # Only what the plan page needs to draw a decision or a note; empty for old plans.
    details: dict[str, JsonValue] = Field(default_factory=dict)

    @classmethod
    def of(cls, change: "Change") -> "ChangeRef":
        keep = {
            "ADD_DECISION": ("gateway", "name", "type", "after", "after_name", "branches", "notes"),
            "REMOVE_DECISION": ("gateway", "name", "type", "after", "after_name", "branches"),
            "ADD_BRANCH": ("decision", "to"),
            "REMOVE_BRANCH": ("decision", "to_old"),
            "NOTE_CHANGED": ("element", "on", "from", "to"),
        }.get(change.type, ("notes",))
        if change.type.startswith("STACK_"):
            keep = (
                "stack",
                "outer",
                "inner",
                "from",
                "to",
                "parent",
                # The branches of each block, so the τ trace can name them.
                "parallel_branches",
                "chosen_branches",
                "branches_added",
                "branches_removed",
                "system_block",
            )
        return cls(
            id=change.id,
            type=change.type,
            summary=change.summary,
            needs_human=change.needs_human,
            old_key=change.old_key,
            new_key=change.new_key,
            details={k: change.details[k] for k in keep if k in change.details},
        )


class PlanBpmn(BaseModel):
    """The baseline and draft XML a plan was made from; None where it was not kept."""

    before: str | None
    after: str | None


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
    thinking_tokens: int = 0  # part of output_tokens
    calls: int = 0


class RunInfo(Frozen):
    models: dict[str, str]
    prompt_version: str
    input_tokens: int
    output_tokens: int
    calls: int
    latency_ms: int
    trace: tuple[TraceEntry, ...] = ()
    thinking_tokens: int = 0  # part of output_tokens
    # What the plan was made from; the same fingerprint again means nothing changed since.
    fingerprint: str = ""


class RevisionInfo(Frozen):
    """What made a revised version: the user's message and how it was understood."""

    message: str
    constraint: str
    layers: tuple[PlanLayer, ...]


Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
GatewayId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][\w.:-]{0,199}$")]


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: dict[str, str] = Field(default_factory=dict)
    rejected: list[tuple[str, str]] = Field(default_factory=list)
    # Non-free-choice gateways: how the process should behave there, in the user's words.
    gateway_notes: dict[GatewayId, Note] = Field(default_factory=dict, max_length=50)
    # Make it again although nothing changed since the last plan (a new model answer costs tokens).
    force: bool = False


NoticeKind = Literal[
    "unclear_match",
    "unclear_gateway",
    "conflict",
    "early_design",
    "detailed_elsewhere",
    "no_longer_called",
    "not_called",
    "outside_app",
]


class Notice(Frozen):
    """Something the plan states without a model: what a person has not settled (an uncertain
    match, an unclear gateway), where a change is planned instead, or that a part of the BPMN is
    only a design so far. Written into the notes for the implementer."""

    kind: NoticeKind
    message: str
    element: str | None = None  # the BPMN element it is about
    process_id: str | None = None  # the other registered process involved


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
    notices: tuple[Notice, ...] = ()
    risks: tuple[str, ...] = ()
    user_constraints: tuple[str, ...] = ()  # gateway notes and constraints, for reading
    steps: tuple[Step, ...]
    checklist_coverage: tuple[ChecklistCoverage, ...]
    review: Review
    validation: Validation
    run: RunInfo
    created_at: datetime
    # The decisions the plan was made with, so a revision can repeat them. None on plans stored
    # before revisions existed.
    request: PlanRequest | None = None
    constraints: tuple[str, ...] = ()  # the user's revision constraints, carried to later ones
    revision: RevisionInfo | None = None


class PlanListItem(Frozen):
    id: str
    version: int
    parent_version: int | None = None
    status: Literal["complete", "partial"]
    created_at: datetime
    steps: int
    changes: int
    missing: int


# --- revision thread ----------------------------------------------------------------------------

Intent = Literal["question", "revise"]


class MessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class VersionDelta(Frozen):
    added: int
    removed: int
    changed: int


class PlanMessage(Frozen):
    """One message of a process's revision thread. A user message names the plan version it is
    about; the reply names the version it made, if any."""

    id: str
    process_id: str
    plan_id: str
    plan_version: int
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    intent: Intent | None = None
    status: Literal["ok", "failed"] = "ok"
    step_ids: tuple[str, ...] = ()  # steps of `plan_id` an answer relies on
    created_plan_id: str | None = None
    created_version: int | None = None
    delta: VersionDelta | None = None  # steps the new version added, removed and changed


# --- the whole project --------------------------------------------------------------------------

ProjectPlanOutcome = Literal["planned", "reused", "no_draft", "no_changes", "blocked", "failed"]


class ProjectPlanItem(Frozen):
    """What planning the project did for one process."""

    process_id: str
    process_name: str
    bpmn_process_id: str
    level: int | None
    outcome: ProjectPlanOutcome
    plan_id: str | None = None
    version: int | None = None
    steps: int = 0
    message: str | None = None  # why it was not planned


class ProjectPlan(Frozen):
    """One run over every process of a project, L0 first. Each changed process gets its own plan
    the usual way; this records which plan answers which process and what crosses levels. Nothing
    here is written by a model."""

    id: str
    project_id: str
    version: int
    created_at: datetime
    items: tuple[ProjectPlanItem, ...]
    notices: tuple[Notice, ...] = ()
    input_tokens: int = 0
    output_tokens: int = 0


class ProjectPlanListItem(Frozen):
    id: str
    version: int
    created_at: datetime
    planned: int
    reused: int
    skipped: int


class PlanHistoryItem(PlanListItem):
    process_id: str
    process_name: str
    level: int | None = None
