"""What the planning models answer, as pydantic schemas for structured output.

Models name code by evidence id (E1, E2, ...) and checklist items by id; everything they return
is checked by `app.plans.assemble` before it can become part of a plan.
"""

from typing import Literal

from pydantic import BaseModel, Field

LayerName = Literal["ui", "style", "api", "usecase", "db", "state", "test"]
ActionName = Literal["CREATE", "MODIFY", "DELETE"]


class ImpactItem(BaseModel):
    checklist_item: str | None = Field(
        default=None, description="The checklist item id this addresses, such as ui.screen."
    )
    layer: LayerName
    action: ActionName
    path: str = Field(
        description="File to change, from an evidence entry, or a new file to create."
    )
    symbol: str | None = Field(default=None, description="Function, type or rule inside the file.")
    reason: str
    evidence: list[str] = Field(default_factory=list, description="Evidence ids such as E3.")


class NotNeeded(BaseModel):
    checklist_item: str
    reason: str


class AnalystAnswer(BaseModel):
    items: list[ImpactItem] = Field(default_factory=list)
    not_applicable: list[NotNeeded] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)


class DraftStep(BaseModel):
    change_ids: list[str] = Field(description="Ids of the changes this step serves, such as C2.")
    layer: LayerName
    action: ActionName
    path: str
    symbol: str | None = None
    title: str = Field(description="Imperative, specific: what this step does.")
    description: str = Field(description="What to do, precisely enough to implement.")
    rationale: str = Field(description="Why, tied to the BPMN change and the evidence.")
    evidence: list[str] = Field(default_factory=list)
    code_language: str = Field(description="Language of the sketch, such as go, tsx, sql, css.")
    code_sketch: str = Field(description="The code to add or the change to make, as code.")
    acceptance_criteria: list[str] = Field(default_factory=list)
    checklist_items: list[str] = Field(default_factory=list)
    confidence: float = Field(description="0 to 1.")


class PlannerAnswer(BaseModel):
    steps: list[DraftStep] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)


class ReviewFinding(BaseModel):
    severity: Literal["high", "medium", "low"]
    message: str
    step_ids: list[str] = Field(default_factory=list)
    layer: LayerName | None = Field(default=None, description="The layer that has to fix it.")


class ReviewAnswer(BaseModel):
    summary: str = Field(description="A short summary of the plan for a developer.")
    findings: list[ReviewFinding] = Field(default_factory=list)
    passed_checks: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
