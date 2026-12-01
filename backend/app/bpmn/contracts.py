"""Typed interchange envelope for the bounded TA-BPMN pilot (not an executable DSL)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

CONTRACT_NS = "urn:ta:bpmn:profile:0.1"


NonEmptyString = Annotated[str, Field(min_length=1)]


class ActionContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    elementId: str = Field(min_length=1)
    actionId: str = Field(min_length=1)
    roles: list[NonEmptyString] = Field(min_length=1)
    inputs: dict[str, JsonValue] = Field(min_length=1)
    outputs: dict[str, JsonValue] = Field(min_length=1)
    preconditions: list[dict[str, JsonValue]]
    postconditions: list[dict[str, JsonValue]]
    effects: list[NonEmptyString]
    errors: list[dict[str, JsonValue]]
    transaction: dict[str, JsonValue] = Field(min_length=1)
    ui: dict[str, JsonValue] = Field(min_length=1)
    acceptanceCriteria: list[NonEmptyString] = Field(min_length=1)


class SemanticContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    profile: Literal["TA-BPMN-0.1"]
    modelId: str = Field(min_length=1)
    processId: str = Field(min_length=1)
    actions: list[ActionContract] = Field(min_length=1)
    implementationTrace: dict[str, JsonValue] = Field(default_factory=dict)
    provenance: dict[str, JsonValue] = Field(default_factory=dict)

    @model_validator(mode="after")
    def unique_actions(self) -> "SemanticContract":
        for field in ("elementId", "actionId"):
            values = [getattr(action, field) for action in self.actions]
            if len(values) != len(set(values)):
                raise ValueError(f"Duplicate {field} in semantic contract")
        return self
