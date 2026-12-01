import { useQuery } from "@tanstack/react-query";
import { FlaskConical } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { Icon } from "@/components/ui/Icon";
import { type EvalReference, listEvalReferences } from "@/lib/api/evaluation";
import type { ProjectPlanItem } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { evalText, formatPercent } from "./text";

const text = evalText.onPlan;

function useReferences(projectId: string | undefined) {
  return useQuery({
    queryKey: ["projects", projectId, "eval-references"],
    queryFn: () => listEvalReferences(projectId ?? ""),
    enabled: Boolean(projectId),
  });
}

function reportPath(projectId: string, ref: EvalReference): string {
  return `/projects/${projectId}/eval/${ref.report_id}#skenario-${ref.scenario_id}`;
}

function Metrics({ reference }: { reference: EvalReference }) {
  const s = reference.scores;
  return (
    <span className="tabular-nums">{text.metrics(formatPercent(s.recall_lenient), formatPercent(s.precision), formatPercent(s.f1_lenient))}</span>
  );
}

/** Research scores next to the plan they judged; separate from the plan and never exported. */
function Frame({ children, muted }: { children: ReactNode; muted?: boolean }) {
  return (
    <section
      aria-label={text.title}
      className={cn("rounded-card border px-5 py-4", muted ? "border-line bg-gray-25" : "border-brand-line bg-info-bg")}
    >
      <div className="flex items-start gap-3">
        <Icon icon={FlaskConical} size={20} className="mt-0.5 shrink-0 text-link" />
        <div className="min-w-0 flex-1">
          <p className="flex flex-wrap items-baseline gap-x-3">
            <span className="text-body font-semibold text-heading">{text.title}</span>
            <span className="text-small text-ink-3">{text.hint}</span>
          </p>
          <div className="mt-2 flex flex-col gap-2 text-small text-ink">{children}</div>
        </div>
      </div>
    </section>
  );
}

interface PlanEvaluationProps {
  projectId: string | undefined;
  planId: string;
  processId: string;
  version: number;
}

/** On a plan page: this version's scores, or that another version of the process was judged. */
export function PlanEvaluation({ projectId, planId, processId, version }: PlanEvaluationProps) {
  const refs = useReferences(projectId);
  if (!projectId || !refs.data) return null;
  const exact = refs.data.filter((r) => r.plan_id === planId);
  const other = refs.data.filter((r) => r.plan_id !== planId && r.process_id === processId);
  if (exact.length === 0 && other.length === 0) return null;

  return (
    <Frame muted={exact.length === 0}>
      {exact.map((r) => (
        <p key={`${r.report_id}-${r.scenario_id}`}>
          {text.evaluated(r.report_title, r.scenario_id)} <strong className="font-semibold"><Metrics reference={r} /></strong>{" "}
          <Link to={reportPath(projectId, r)} className="font-semibold text-link hover:underline">
            {text.open}
          </Link>
        </p>
      ))}
      {exact.length === 0 &&
        other.map((r) => (
          <p key={`${r.report_id}-${r.scenario_id}`} className="text-ink-2">
            {text.otherVersion(r.report_title, r.scenario_id, r.plan_version, version)}{" "}
            <Link to={reportPath(projectId, r)} className="font-semibold text-link hover:underline">
              {text.openVersion(r.plan_version)}
            </Link>
          </p>
        ))}
    </Frame>
  );
}

/** On a project plan page: which of its processes were evaluated, and whether in the version used. */
export function ProjectPlanEvaluation({ projectId, items }: { projectId: string; items: ProjectPlanItem[] }) {
  const refs = useReferences(projectId);
  if (!refs.data) return null;
  const byProcess = new Map(items.map((i) => [i.process_id, i]));
  const relevant = refs.data.filter((r) => r.process_id !== null && byProcess.has(r.process_id));
  if (relevant.length === 0) return null;

  return (
    <Frame>
      <p className="text-ink-2">{text.projectIntro}</p>
      <ul className="flex flex-col gap-1.5">
        {relevant.map((r) => {
          const item = byProcess.get(r.process_id ?? "");
          const same = item?.plan_id === r.plan_id;
          return (
            <li key={`${r.report_id}-${r.scenario_id}`} className="flex flex-wrap items-baseline gap-x-2">
              <span className="font-semibold">{item?.process_name ?? r.scenario_process}</span>
              <span className="text-ink-3">·</span>
              {same ? (
                <>
                  <span className="text-ink-2">{text.projectSame(r.plan_version)}:</span>
                  <Metrics reference={r} />
                </>
              ) : (
                <span className="text-ink-2">{text.projectOther(r.plan_version, versionOf(item))}</span>
              )}
              <Link to={reportPath(projectId, r)} className="font-semibold text-link hover:underline">
                {text.open}
              </Link>
            </li>
          );
        })}
      </ul>
    </Frame>
  );
}

function versionOf(item: ProjectPlanItem | undefined): number | null {
  return item?.plan_id ? item.version : null;
}
