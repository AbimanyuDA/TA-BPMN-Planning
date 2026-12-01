"""Collecting what a Markdown export needs: the plans, their processes and the project's name."""

import re
from typing import Protocol

from app.plans.handoff import Origin, Source
from app.plans.models import Plan, ProjectPlan
from app.processes.models import Process
from app.projects.models import Project

_TITLE = {
    "id": {
        "plan": "Rencana perubahan v{version}: {process}",
        "project": "Rencana proyek v{version}",
    },
    "en": {"plan": "Change plan v{version}: {process}", "project": "Project plan v{version}"},
}


class Plans(Protocol):
    async def get(self, plan_id: str) -> Plan: ...


class Processes(Protocol):
    async def get(self, process_id: str) -> Process: ...


class Projects(Protocol):
    async def get(self, project_id: str) -> Project: ...


async def plan_export(
    plan: Plan, processes: Processes, projects: Projects
) -> tuple[list[Source], Origin]:
    process = await processes.get(plan.process_id)
    project = await projects.get(process.project_id)
    title = _TITLE.get(plan.language, _TITLE["en"])["plan"]
    origin = Origin(
        project=project.name,
        title=title.format(version=plan.version, process=process.name),
        created_at=plan.created_at,
        language=plan.language,
    )
    return [_source(process, plan)], origin


async def project_export(
    project_plan: ProjectPlan,
    plans: Plans,
    processes: Processes,
    projects: Projects,
    language: str,
) -> tuple[list[Source], Origin]:
    project = await projects.get(project_plan.project_id)
    # L0 first in the export: it reads from the landscape down, whatever order planning took.
    items = sorted(
        (i for i in project_plan.items if i.plan_id),
        key=lambda i: (i.level is None, i.level or 0, i.process_name.lower()),
    )
    sources = [
        _source(await processes.get(i.process_id), await plans.get(i.plan_id or "")) for i in items
    ]
    origin = Origin(
        project=project.name,
        title=_TITLE.get(language, _TITLE["en"])["project"].format(version=project_plan.version),
        created_at=project_plan.created_at,
        language=language,
        notices=project_plan.notices,
    )
    return sources, origin


def file_stem(*parts: str) -> str:
    """A safe file name: lowercase words joined by hyphens."""
    joined = "-".join(parts).lower()
    return re.sub(r"[^a-z0-9]+", "-", joined).strip("-")[:120] or "plan"


def _source(process: Process, plan: Plan) -> Source:
    return Source(process.name, process.bpmn_process_id, process.level, plan)
