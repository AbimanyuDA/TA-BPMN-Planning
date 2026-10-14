import { useQueryClient } from "@tanstack/react-query";
import { FileText } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { useJobProgress } from "@/hooks/useJobProgress";
import { ApiError, errorMessage } from "@/lib/api/errors";
import { planKeys, useCreatePlan, usePlans } from "@/lib/api/planQueries";
import type { PlanBlocker } from "@/lib/api/types";
import { isRunning } from "@/lib/jobs/jobState";
import { t } from "@/messages/en";
import { GatewayNotesDialog } from "./GatewayNotesDialog";

interface PlanBarProps {
  processId: string;
  draftSaved: boolean;
  undecided: number;
  decisions: { confirmed: Record<string, string>; rejected: [string, string][] };
}

/** "Generate plan" with what blocks it, the run's progress, and the way to the latest plan. */
export function PlanBar({ processId, draftSaved, undecided, decisions }: PlanBarProps) {
  const client = useQueryClient();
  const plans = usePlans(processId);
  const create = useCreatePlan(processId);
  const [notesFor, setNotesFor] = useState<PlanBlocker[] | null>(null);
  const [blocked, setBlocked] = useState<PlanBlocker[]>([]);
  const [dismissed, setDismissed] = useState<string | null>(null);
  // Results are announced only for a run this page saw, not on every later visit.
  const [watched, setWatched] = useState<string | null>(null);
  const job = useJobProgress(plans.data?.job ?? null, () => {
    void client.invalidateQueries({ queryKey: planKeys.list(processId) });
  });
  const running = isRunning(job);
  if (running && job && watched !== job.id) setWatched(job.id);
  const latest = plans.data?.items[0];
  const reason = !draftSaved ? t.plans.saveFirst : undecided > 0 ? t.plans.decideFirst(undecided) : null;

  function generate(notes: Record<string, string> = {}) {
    setBlocked([]);
    create.mutate(
      { ...decisions, gateway_notes: notes },
      {
        onSuccess: () => setNotesFor(null),
        onError: (error) => {
          if (!(error instanceof ApiError) || error.code !== "PLAN_BLOCKED") return;
          const blockers = (error.details.blockers ?? []) as PlanBlocker[];
          const gateways = blockers.filter((b) => b.kind === "gateway_note");
          if (gateways.length > 0) setNotesFor(gateways);
          setBlocked(blockers.filter((b) => b.kind !== "gateway_note"));
        },
      },
    );
  }

  const failed = create.isError && !(create.error instanceof ApiError && create.error.code === "PLAN_BLOCKED");
  const failure =
    create.error instanceof ApiError && create.error.code === "JOB_ALREADY_RUNNING"
      ? t.plans.alreadyRunning
      : errorMessage(create.error);
  const result = job?.status === "done" ? (job.result as { plan_id?: string; version?: number }) : null;

  return (
    <div className="mb-3 flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-end gap-3">
        {reason && !running && <p className="mr-auto text-small text-ink-3">{reason}</p>}
        <p aria-live="polite" className="sr-only">
          {running && job ? t.plans.stages[job.stage] ?? "" : ""}
        </p>
        {running && job && (
          <div className="mr-auto flex min-w-0 flex-1 items-center gap-3">
            <div
              role="progressbar"
              aria-label={t.plans.running}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={Math.round(job.progress * 100)}
              className="h-2 w-32 shrink-0 overflow-hidden rounded-pill bg-gray-50"
            >
              <div className="h-full origin-left rounded-pill bg-brand transition-transform duration-300" style={{ transform: `scaleX(${job.progress})` }} />
            </div>
            <p className="truncate text-small text-ink-2">
              <span className="font-semibold text-ink">{t.plans.running}</span> · {t.plans.stages[job.stage] ?? job.message}
            </p>
          </div>
        )}
        {latest && (
          <Link to={`/plans/${latest.id}`} className="rounded-control text-small font-semibold text-link hover:underline">
            {t.plans.latest(latest.version)}
          </Link>
        )}
        <Button icon={FileText} onClick={() => generate()} disabled={Boolean(reason) || running || create.isPending}>
          {t.plans.generate}
        </Button>
      </div>

      {failed && !notesFor && <Alert tone="error" title={failure} />}
      {blocked.length > 0 && (
        <Alert tone="warning" title={t.plans.generateHint}>
          <ul className="list-disc pl-5">
            {blocked.map((b) => (
              <li key={b.id}>{b.message}</li>
            ))}
          </ul>
        </Alert>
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

      {notesFor && (
        <GatewayNotesDialog
          blockers={notesFor}
          pending={create.isPending}
          error={failed ? failure : null}
          onSubmit={generate}
          onClose={() => setNotesFor(null)}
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
