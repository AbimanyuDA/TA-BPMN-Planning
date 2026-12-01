"""Keeping the plans of one project run consistent with each other, without a model.

Each process is planned on its own, so two of them can plan the same role, or two migrations with
the same number. The run tells each process what the earlier ones planned (`elsewhere_lines`), and
checks the result afterwards (`conflict_notices`)."""

import re
from collections import defaultdict
from collections.abc import Sequence

from app.plans.models import Notice, Plan

_MIGRATION = re.compile(r"(?:^|/)migrations?/(\d+)_([^/]+?)(?:\.(?:up|down))?\.sql$")
_MAX_LINES = 60

_TEXT = {
    "id": {
        "number": (
            "Nomor migration {number} dipakai lebih dari satu plan: {uses}. Satukan yang isinya "
            "sama, atau beri nomor berurutan sebelum dikerjakan."
        ),
        "twice": "File {path} dibuat oleh lebih dari satu plan: {names}. Cukup dibuat sekali.",
    },
    "en": {
        "number": (
            "Migration number {number} is used by more than one plan: {uses}. Merge the ones that "
            "do the same thing, or number them in order before doing the work."
        ),
        "twice": "{path} is created by more than one plan: {names}. It only needs creating once.",
    },
}


def elsewhere_lines(process_name: str, plan: Plan) -> list[str]:
    """What a later process in the run should know: the files this plan creates or changes."""
    verbs = {"CREATE": "new", "MODIFY": "changes", "DELETE": "removes"}
    return [
        f"{process_name}: {verbs[s.action]} {s.target.path} ({s.title})"
        for s in plan.steps
        if s.action in verbs
    ][:_MAX_LINES]


def conflict_notices(plans: Sequence[tuple[str, Plan]], language: str) -> list[Notice]:
    text = _TEXT.get(language, _TEXT["en"])
    created: dict[str, list[str]] = defaultdict(list)
    for name, plan in plans:
        for step in plan.steps:
            if step.action == "CREATE" and name not in created[step.target.path]:
                created[step.target.path].append(name)
    notices = [
        Notice(kind="conflict", message=text["twice"].format(path=path, names=", ".join(names)))
        for path, names in sorted(created.items())
        if len(names) > 1
    ]
    by_number: dict[str, dict[str, list[str]]] = defaultdict(dict)
    for path, names in created.items():
        match = _MIGRATION.search(path)
        if match:
            by_number[match.group(1)].setdefault(match.group(2), [])
            for name in names:
                if name not in by_number[match.group(1)][match.group(2)]:
                    by_number[match.group(1)][match.group(2)].append(name)
    for number, uses in sorted(by_number.items()):
        if len(uses) > 1:
            listed = "; ".join(
                f"{number}_{what} ({', '.join(n)})" for what, n in sorted(uses.items())
            )
            notices.append(
                Notice(kind="conflict", message=text["number"].format(number=number, uses=listed))
            )
    return notices
