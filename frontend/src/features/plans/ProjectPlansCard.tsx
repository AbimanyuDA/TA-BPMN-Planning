import { useQueryClient } from "@tanstack/react-query";
import { Layers, Square } from "lucide-react";
import { Link } from "react-router";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Tag } from "@/components/ui/Tag";
import { useJobProgress } from "@/hooks/useJobProgress";
import { ApiError, errorMessage } from "@/lib/api/errors";
import { planKeys, useCreateProjectPlan, usePlanHistory, useProjectPlans } from "@/lib/api/planQueries";
import { useCancelJob } from "@/lib/api/queries";
import type { Job } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";
import { isRunning } from "@/lib/jobs/jobState";
import { t } from "@/messages/en";

/** Planning every changed process at once, the project plans made so far, and every plan of every
 * process, newest first. */
export function ProjectPlansCard({ projectId }: { projectId: string }) {
  const client = useQueryClient();
  const projectPlans = useProjectPlans(projectId);
  const history = usePlanHistory(projectId);
  const create = useCreateProjectPlan(projectId);
  const cancel = useCancelJob();
  const job = useJobProgress(projectPlans.data?.job ?? null, () => {
    void client.invalidateQueries({ queryKey: planKeys.projectPlans(projectId) });
    void client.invalidateQueries({ queryKey: planKeys.history(projectId) });
  });
  const running = isRunning(job);
  const plans = projectPlans.data?.items ?? [];
  const entries = history.data?.items ?? [];
  const failure =
    create.error instanceof ApiError && create.error.code === "JOB_ALREADY_RUNNING"
      ? t.projectPlans.alreadyRunning
      : errorMessage(create.error);

  return (
    <Card
      title={t.projectPlans.title}
      className="max-w-[880px]"
      actions={
        <Button size="sm" icon={Layers} onClick={() => create.mutate()} disabled={running || create.isPending}>
          {t.projectPlans.planAll}
        </Button>
      }
    >
      <p className="max-w-[640px] text-small text-ink-2">{t.projectPlans.body}</p>
      <div className="mt-4 flex flex-col gap-3 empty:hidden">
        {running && job && <RunningBar job={job} stopping={cancel.isPending} onStop={() => cancel.mutate(job.id)} />}
        {create.isError && <Alert tone="error" title={failure} />}
        {job && !running && job.status === "failed" && <Alert tone="error" title={t.projectPlans.failed}>{job.error}</Alert>}
      </div>

      {(projectPlans.isPending || history.isPending) && (
        <div className="mt-5 h-16 animate-pulse rounded-card bg-gray-25" aria-busy="true" />
      )}
      {plans.length > 0 && (
        <section aria-labelledby="project-plans-title" className="mt-6">
          <h3 id="project-plans-title" className="text-label text-ink-2">{t.projectPlans.runs}</h3>
          <ul className="mt-2 divide-y divide-line rounded-card border border-line">
            {plans.map((plan) => (
              <li key={plan.id}>
                <Link
                  to={`/project-plans/${plan.id}`}
                  className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 hover:bg-gray-25"
                >
                  <span className="text-body font-semibold text-link">{t.projectPlans.version(plan.version)}</span>
                  <span className="text-small text-ink">{t.projectPlans.counts(plan.planned, plan.reused, plan.skipped)}</span>
                  <span className="ml-auto text-small text-ink-3">{formatDateTime(plan.created_at)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      {history.data && (
        <section aria-labelledby="plan-history-title" className="mt-6">
          <h3 id="plan-history-title" className="text-label text-ink-2">{t.projectPlans.history}</h3>
          {entries.length === 0 ? (
            <p className="mt-2 text-small text-ink-3">{t.projectPlans.noPlans}</p>
          ) : (
            <ul className="mt-2 divide-y divide-line rounded-card border border-line">
              {entries.map((entry) => (
                <li key={entry.id}>
                  <Link
                    to={`/plans/${entry.id}`}
                    className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 hover:bg-gray-25"
                  >
                    {entry.level !== null && <Tag tone="info">{`L${entry.level}`}</Tag>}
                    <span className="min-w-0 flex-1 truncate text-body font-semibold text-link">{entry.process_name}</span>
                    <span className="text-small text-ink">
                      {t.plans.versionOption(entry.version, formatDateTime(entry.created_at), entry.parent_version)}
                    </span>
                    <span className="text-small text-ink-2">{t.projectPlans.steps(entry.steps)}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </Card>
  );
}

function RunningBar({ job, stopping, onStop }: { job: Job; stopping: boolean; onStop: () => void }) {
  const percent = Math.round(job.progress * 100);
  return (
    <section aria-label={t.projectPlans.running} className="rounded-card border border-line bg-gray-25 px-5 py-4">
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-body font-semibold text-ink">{t.projectPlans.running}</p>
        <Button size="sm" variant="tertiary" icon={Square} onClick={onStop} disabled={stopping} className="ml-auto">
          {stopping ? t.plans.stopping : t.plans.stop}
        </Button>
      </div>
      <div
        role="progressbar"
        aria-label={t.projectPlans.running}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        className="mt-3 h-2 overflow-hidden rounded-full bg-gray-50"
      >
        <div className="h-full origin-left rounded-full bg-brand transition-transform" style={{ transform: `scaleX(${job.progress})` }} />
      </div>
      <p className="mt-2 text-small text-ink-2" aria-live="polite">{job.message}</p>
    </section>
  );
}
