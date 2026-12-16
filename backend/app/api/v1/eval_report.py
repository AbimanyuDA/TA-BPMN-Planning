from typing import Annotated

from anyio import to_thread
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import get_app_settings
from app.api.v1.plans import get_plan_service
from app.api.v1.projects import get_project_service
from app.core.config import Settings
from app.core.errors import NotFound
from app.plans.service import PlanService
from app.projects.service import ProjectService
from app.reports import graph_compare, stack_eval
from app.reports.llm_reference import (
    EvalReference,
    LlmReferenceReport,
    ReportSummary,
    list_reports,
    load_reports,
    report_for_project,
)

router = APIRouter(tags=["evaluation"])

AppSettings = Annotated[Settings, Depends(get_app_settings)]
Projects = Annotated[ProjectService, Depends(get_project_service)]


Plans = Annotated[PlanService, Depends(get_plan_service)]


class ReportList(BaseModel):
    items: list[ReportSummary]


class ReferenceList(BaseModel):
    items: list[EvalReference]


@router.get(
    "/projects/{project_id}/eval-reports",
    summary="E3 evaluations against LLM-written reference implementations for this project",
)
async def project_reports(project_id: str, projects: Projects, settings: AppSettings) -> ReportList:
    project = await projects.get(project_id)
    items = await to_thread.run_sync(list_reports, settings.eval_root, project.root_path)
    return ReportList(items=items)


@router.get(
    "/projects/{project_id}/eval-reports/{report_id}",
    summary="One evaluation, scored now from its answer key and matches",
)
async def project_report(
    project_id: str, report_id: str, projects: Projects, settings: AppSettings
) -> LlmReferenceReport:
    project = await projects.get(project_id)
    return await to_thread.run_sync(
        report_for_project, settings.eval_root, project.root_path, report_id
    )


@router.get(
    "/projects/{project_id}/eval-references",
    summary="Which plan versions of this project an evaluation judged, with their scores",
)
async def project_eval_references(
    project_id: str, projects: Projects, plans: Plans, settings: AppSettings
) -> ReferenceList:
    project = await projects.get(project_id)
    reports = await to_thread.run_sync(load_reports, settings.eval_root, project.root_path)
    items = []
    for report in reports:
        for scenario in report.scenarios:
            try:
                process_id: str | None = (await plans.get(scenario.plan.id)).process_id
            except NotFound:
                process_id = None
            items.append(
                EvalReference(
                    report_id=report.id,
                    report_title=report.title,
                    scenario_id=scenario.id,
                    scenario_process=scenario.process,
                    plan_id=scenario.plan.id,
                    plan_version=scenario.plan.version,
                    process_id=process_id,
                    scores=scenario.scores,
                )
            )
    return ReferenceList(items=items)


@router.get(
    "/projects/{project_id}/stack-eval",
    summary="E1-S, E2-S and E3-S: the stack case study, full mode against generic mode",
)
async def project_stack_eval(
    project_id: str, projects: Projects, settings: AppSettings
) -> stack_eval.StackReport:
    project = await projects.get(project_id)
    return await to_thread.run_sync(
        stack_eval.report_for_project, settings.eval_root, project.root_path
    )


@router.get(
    "/projects/{project_id}/graph-comparison",
    summary="With the graph against without it: stack changes found, and the plans that follow",
)
async def project_graph_comparison(
    project_id: str, projects: Projects, settings: AppSettings
) -> graph_compare.GraphComparison:
    project = await projects.get(project_id)
    return await to_thread.run_sync(
        graph_compare.comparison_for_project, settings.eval_root, project.root_path
    )


@router.get(
    "/projects/{project_id}/stack-eval/runs/{iteration}/{scenario}/{run}",
    summary="One judged E3-S plan: key points and steps with the judge's reasons",
)
async def project_stack_eval_run(
    project_id: str,
    iteration: str,
    scenario: str,
    run: str,
    projects: Projects,
    settings: AppSettings,
) -> stack_eval.RunDetail:
    project = await projects.get(project_id)
    return await to_thread.run_sync(
        stack_eval.run_for_project, settings.eval_root, project.root_path, iteration, scenario, run
    )
