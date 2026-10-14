"""What the revision models answer, as schemas for structured output."""

from typing import Literal

from pydantic import BaseModel, Field

from app.agents.planner.answers import LayerName


class Classification(BaseModel):
    intent: Literal["question", "revise"] = Field(
        description="question: the user wants to know something; revise: the plan must change."
    )
    constraint: str = Field(
        default="",
        description="For a revise: one precise instruction the next version must follow, "
        "complete on its own.",
    )
    layers: list[LayerName] = Field(
        default_factory=list, description="For a revise: the layers whose steps have to change."
    )


class PlanAnswer(BaseModel):
    answer: str = Field(description="The answer, from the plan only.")
    step_ids: list[str] = Field(
        default_factory=list, description="The steps the answer relies on, such as S3."
    )
