"""The Agent Mapper's prompt. The version is stored with every run's result, so evaluation numbers
can always be traced back to the exact wording that produced them."""

from collections.abc import Sequence

from pydantic import BaseModel, Field

from app.agents.mapper.candidates import Candidate, TaskContext, by_layer
from app.core.layers import Layer
from app.indexing.secrets import redact
from app.llm.base import Message

PROMPT_VERSION = "mapper/1"

SYSTEM = """\
You link one step of a business process (a BPMN task) to the code that implements it.

You get the step, its neighbours in the process, and candidate code found by citing the step's \
id, by search, and by following calls in the code graph. Candidates are grouped by layer: \
ui (screens), style (CSS), api (routes and handlers), usecase (application logic), db (tables \
and data access), state (status rules and transitions), test.

Pick the candidates that implement THIS step. Rules:
- Only use candidate ids from the list (c1, c2, ...). Never invent code.
- Code shared by several steps (a list endpoint, a page that hosts many actions, a generic \
store) counts only when this step clearly runs through it; say so in the reason.
- Code that belongs to a neighbouring step is not a match, even if it looks similar.
- Code that cites this step's id is strong evidence, but check that it really does the work.
- Confidence: 0.9 or more when the code cites the id or does exactly what the step names; \
0.6 to 0.85 when it clearly takes part; leave it out below 0.5.
- Give one short reason per pick that names the evidence (the call, route, comment or table).
- Use not_applicable only when the step by its nature needs nothing in that layer (for \
example an automatic system step has no screen). If code may exist but is not among the \
candidates, leave the layer out instead.
"""


class Pick(BaseModel):
    candidate: str = Field(description="A candidate id from the list, such as c3.")
    confidence: float = Field(description="0 to 1, as described in the instructions.")
    reason: str = Field(description="One sentence naming the evidence.")


class NotApplicable(BaseModel):
    layer: Layer = Field(description="ui, style, api, usecase, db, state or test.")
    reason: str = Field(description="Why this step needs nothing in this layer.")


class MapperAnswer(BaseModel):
    picks: list[Pick] = Field(default_factory=list)
    not_applicable: list[NotApplicable] = Field(default_factory=list)


def messages(task: TaskContext, candidates: Sequence[Candidate]) -> list[Message]:
    # The index is already redacted; this second pass covers an index built by an older version.
    text, _ = redact(user_prompt(task, candidates), "prompt")
    return [Message("system", SYSTEM), Message("user", text)]


def user_prompt(task: TaskContext, candidates: Sequence[Candidate]) -> str:
    lines = [
        f"Process: {task.process}",
        f'Step: {task.id} "{task.name}" ({task.type}'
        + (f", lane {task.lane})" if task.lane else ")"),
    ]
    if task.before:
        lines.append("Comes after: " + "; ".join(task.before))
    if task.after:
        lines.append("Leads to: " + "; ".join(task.after))
    if task.semantic_contract is not None:
        lines.append("Business semantic contract: " + task.semantic_contract.model_dump_json())
    if task.data_inputs:
        lines.append("Reads data: " + ", ".join(task.data_inputs))
    if task.data_outputs:
        lines.append("Writes data: " + ", ".join(task.data_outputs))
    lines += ["", "Candidates"]
    shown: dict[str, str] = {}  # excerpt -> the candidate that showed it first
    for layer, items in by_layer(candidates).items():
        lines.append(f"\n## {layer}")
        for c in items:
            where = f"{c.location.path}:{c.location.start_line}-{c.location.end_line}"
            lines.append(f"[{c.key}] {c.target.kind} {_short(c.target.ref)} ({where})")
            lines.append("    found because: " + "; ".join(c.signals))
            if c.excerpt in shown:
                lines.append(f"    (same code as {shown[c.excerpt]})")
            elif c.excerpt:
                shown[c.excerpt] = c.key
                lines.append("    ```")
                lines += [f"    {line}" for line in c.excerpt.splitlines()]
                lines.append("    ```")
    return "\n".join(lines)


def _short(ref: str, limit: int = 120) -> str:
    """CSS symbols are named by their selector list, which can run for a whole file."""
    return ref if len(ref) <= limit else ref[: limit - 1] + "…"
