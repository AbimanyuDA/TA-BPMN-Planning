import { useQueryClient } from "@tanstack/react-query";
import { FileText } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { useJobProgress } from "@/hooks/useJobProgress";
import { ApiError, errorMessage } from "@/lib/api/errors";
import { planKeys, useCreatePlan, usePlans } from "@/lib/api/planQueries";
import { useCancelJob } from "@/lib/api/queries";
import { isRunning } from "@/lib/jobs/jobState";
import { t } from "@/messages/en";
import { PlanProgress } from "./PlanProgress";

interface PlanBarProps {
  processId: string;
  draftSaved: boolean;
  undecided: number;
  decisions: { confirmed: Record<string, string>; rejected: [string, string][] };
}

/** "Generate plan", the run's progress, and the way to the latest plan. Only an unsaved draft
 * holds it back: undecided pairs are planned as separate tasks and noted for the implementer. */
export function PlanBar({ processId, draftSaved, undecided, decisions }: PlanBarProps) {
  const client = useQueryClient();
  const plans = usePlans(processId);
  const create = useCreatePlan(processId);
  const [dismissed, setDismissed] = useState<string | null>(null);
  // Results are announced only for a run this page saw, not on every later visit.
  const [watched, setWatched] = useState<string | null>(null);
  const job = useJobProgress(plans.data?.job ?? null, () => {
    void client.invalidateQueries({ queryKey: planKeys.list(processId) });
  });
  const running = isRunning(job);
  if (running && job && watched !== job.id) setWatched(job.id);
  const cancel = useCancelJob();
  const stopping = running && (cancel.isPending || (cancel.isSuccess && cancel.variables === job?.id));
  const latest = plans.data?.items[0];
  const reason = !draftSaved ? t.plans.saveFirst : null;
  const hint = draftSaved && undecided > 0 ? t.plans.undecidedNote(undecided) : null;

  function generate(force = false) {
    create.mutate({ ...decisions, ...(force ? { force: true } : {}) });
  }

  const unchanged =
    create.error instanceof ApiError && create.error.code === "PLAN_UNCHANGED"
      ? (create.error.details as { plan_id?: string; version?: number })
      : null;
  const failed =
    create.isError &&
    !(create.error instanceof ApiError && create.error.code === "PLAN_UNCHANGED");
  const failure =
    create.error instanceof ApiError && create.error.code === "JOB_ALREADY_RUNNING"
      ? t.plans.alreadyRunning
      : errorMessage(create.error);
  const result = job?.status === "done" ? (job.result as { plan_id?: string; version?: number }) : null;

  return (
    <div className="mb-3 flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-end gap-3">
        {(reason ?? hint) && !running && <p className="mr-auto text-small text-ink-3">{reason ?? hint}</p>}
        {latest && (
          <Link to={`/plans/${latest.id}`} className="rounded-control text-small font-semibold text-link hover:underline">
            {t.plans.latest(latest.version)}
          </Link>
        )}
        <Button icon={FileText} onClick={() => generate()} disabled={Boolean(reason) || running || create.isPending}>
          {t.plans.generate}
        </Button>
      </div>

      {running && job && <PlanProgress job={job} stopping={stopping} onStop={() => cancel.mutate(job.id)} />}
      {cancel.isError && (
        <Alert tone="error" title={t.plans.stopFailed}>
          {errorMessage(cancel.error)}
        </Alert>
      )}
      {job && job.id === watched && job.id !== dismissed && job.status === "cancelled" && (
        <Alert tone="warning" title={t.plans.cancelled} action={<Dismiss onClick={() => setDismissed(job.id)} />} />
      )}
      {failed && <Alert tone="error" title={failure} />}
      {unchanged?.plan_id && (
        <Alert
          tone="info"
          title={t.plans.unchanged(unchanged.version ?? 0)}
          action={
            <div className="flex flex-wrap gap-2">
              <Button size="sm" to={`/plans/${unchanged.plan_id}`}>
                {t.plans.openUnchanged(unchanged.version ?? 0)}
              </Button>
              <Button size="sm" variant="tertiary" onClick={() => generate(true)} disabled={create.isPending}>
                {t.plans.makeAgain}
              </Button>
            </div>
          }
        />
      )}
      {job && job.id === watched && job.id !== dismissed && !running && job.status === "failed" && (
        <Alert tone="error" title={t.plans.failed} action={<Dismiss onClick={() => setDismissed(job.id)} />}>
          {job.error}
        </Alert>
      )}
      {result?.plan_id && job && job.id === watched && job.id !== dismissed && (
        <Alert
          tone="success"
          title={t.plans.ready(result.version ?? 0)}
          action={
            <div className="flex gap-2">
              <Button size="sm" to={`/plans/${result.plan_id}`}>
                {t.plans.open}
              </Button>
              <Dismiss onClick={() => setDismissed(job.id)} />
            </div>
          }
        />
      )}
    </div>
  );
}

function Dismiss({ onClick }: { onClick: () => void }) {
  return (
    <Button size="sm" variant="tertiary" onClick={onClick}>
      {t.common.dismiss}
    </Button>
  );
}
