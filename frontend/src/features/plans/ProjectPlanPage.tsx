import { useQueries } from "@tanstack/react-query";
import { Download, FolderArchive } from "lucide-react";
import { Link, useParams } from "react-router";
import { PageHeader } from "@/components/layout/PageHeader";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Tag, type TagTone } from "@/components/ui/Tag";
import { errorMessage } from "@/lib/api/errors";
import { planKeys, useProjectPlan } from "@/lib/api/planQueries";
import { getPlan } from "@/lib/api/plans";
import { useProject } from "@/lib/api/queries";
import type { ProjectPlan, ProjectPlanItem, ProjectPlanOutcome } from "@/lib/api/types";
import { API_BASE_URL } from "@/lib/config";
import { formatDateTime } from "@/lib/format";
import { t } from "@/messages/en";
import { ProjectPlanEvaluation } from "@/features/evaluation/PlanEvaluation";
import { ImplementerNotes } from "./ImplementerNotes";
import { type ImplementerNote, notesOf, sortNotes } from "./planNotes";
import { CodeExplorer } from "@/features/code/CodeExplorer";
import { changesFromPlans } from "@/features/code/planChanges";

const OUTCOME_TONE: Record<ProjectPlanOutcome, TagTone> = {
  planned: "success",
  reused: "success",
  no_draft: "neutral",
  no_changes: "neutral",
  blocked: "neutral",
  failed: "error",
};

export function ProjectPlanPage() {
  const { planId = "" } = useParams();
  const plan = useProjectPlan(planId);
  if (plan.isPending) {
    return <div className="h-[480px] animate-pulse rounded-card bg-gray-25" aria-busy="true" aria-label={t.common.loading} />;
  }
  if (plan.isError) return <Alert tone="error" title={t.common.loadFailed}>{errorMessage(plan.error)}</Alert>;
  return <ProjectPlanView plan={plan.data} />;
}

function ProjectPlanView({ plan }: { plan: ProjectPlan }) {
  const project = useProject(plan.project_id);
  const withPlans = plan.items.filter((i) => i.plan_id);
  const answers = useQueries({
    queries: withPlans.map((i) => ({
      queryKey: planKeys.plan(i.plan_id ?? ""),
      queryFn: () => getPlan(i.plan_id ?? ""),
      staleTime: Infinity,
    })),
  });
  const plans = answers.flatMap((a) => (a.data ? [a.data] : []));
  const names = new Map(plan.items.map((i) => [i.process_id, i.process_name]));
  const groups = plans.map((p) => ({
    processId: p.process_id,
    name: names.get(p.process_id) ?? "",
    notes: notesOf(p),
  }));
  const projectName = project.data?.name ?? "…";

  return (
    <>
      <PageHeader
        crumbs={[
          { label: t.projects.title, to: "/" },
          { label: projectName, to: `/projects/${plan.project_id}` },
          { label: t.projectPlans.version(plan.version) },
        ]}
        title={t.projectPlans.pageTitle(plan.version)}
        actions={
          <>
            <Button variant="secondary" icon={Download} href={`${API_BASE_URL}/project-plans/${encodeURIComponent(plan.id)}/markdown`}>
              {t.projectPlans.exportMarkdown}
            </Button>
            <Button icon={FolderArchive} href={`${API_BASE_URL}/project-plans/${encodeURIComponent(plan.id)}/export.zip`}>
              {t.projectPlans.exportServices}
            </Button>
          </>
        }
      />
      <div className="mb-5 flex flex-wrap items-center gap-x-6 gap-y-2 text-small">
        <span className="text-ink">
          {t.projectPlans.counts(
            count(plan, "planned"),
            count(plan, "reused"),
            plan.items.length - count(plan, "planned") - count(plan, "reused"),
          )}
        </span>
        <span className="text-ink-3">{formatDateTime(plan.created_at)}</span>
      </div>
      <p className="mb-2 max-w-[760px] text-small text-ink-2">{t.projectPlans.pageBody}</p>
      <p className="mb-5 max-w-[760px] text-small text-ink-2">{t.projectPlans.exportHint}</p>

      <div className="flex flex-col gap-6">
        <ProjectPlanEvaluation projectId={plan.project_id} items={plan.items} />
        <ImplementerNotes notes={projectNotes(plan)} groups={groups} />
        <ProcessList items={plan.items} />
        {answers.some((a) => a.isPending) && <div className="h-24 animate-pulse rounded-card bg-gray-25" aria-busy="true" />}
        {plans.length > 0 && (
          <section aria-labelledby="project-plan-files" className="rounded-card border border-line bg-white p-5">
            <h2 id="project-plan-files" className="text-h4 text-heading">{t.projectPlans.files}</h2>
            <p className="mb-4 mt-1 text-small text-ink-2">{t.projectPlans.filesBody}</p>
            <CodeExplorer
              projectId={plan.project_id}
              changes={changesFromPlans(plans.map((p) => ({ process: names.get(p.process_id) ?? "", steps: p.steps })))}
            />
          </section>
        )}
      </div>
    </>
  );
}

function count(plan: ProjectPlan, outcome: ProjectPlanOutcome): number {
  return plan.items.filter((i) => i.outcome === outcome).length;
}

/** What concerns the whole project: conflicts between plans, call links across levels. */
function projectNotes(plan: ProjectPlan): ImplementerNote[] {
  return sortNotes(plan.notices.map((n) => ({ kind: n.kind, text: n.message, processId: n.process_id })));
}

function ProcessList({ items }: { items: ProjectPlanItem[] }) {
  return (
    <section aria-labelledby="project-plan-processes" className="rounded-card border border-line bg-white">
      <h2 id="project-plan-processes" className="px-5 pt-5 text-h4 text-heading">{t.projectPlans.processes}</h2>
      <ul className="mt-3 divide-y divide-line border-t border-line">
        {items.map((item) => (
          <li key={item.process_id} className="flex flex-col gap-2 px-5 py-3 sm:flex-row sm:items-center sm:gap-4">
            <span className="flex min-w-0 flex-1 items-center gap-3">
              {item.level !== null && <Tag tone="info">{`L${item.level}`}</Tag>}
              <Link to={`/processes/${item.process_id}`} className="truncate text-body font-semibold text-link hover:underline">
                {item.process_name}
              </Link>
            </span>
            <Tag tone={OUTCOME_TONE[item.outcome]} className="self-start sm:self-auto">
              {t.projectPlans.outcome[item.outcome]}
            </Tag>
            <span className="text-small text-ink-2 sm:w-[260px]">
              {item.plan_id && item.version !== null ? (
                <Link to={`/plans/${item.plan_id}`} className="font-semibold text-link hover:underline">
                  {t.projectPlans.openPlan(item.version, item.steps)}
                </Link>
              ) : (
                (item.message ?? t.projectPlans.outcomeHint[item.outcome])
              )}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
