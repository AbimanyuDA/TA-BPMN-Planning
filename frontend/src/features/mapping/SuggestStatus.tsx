import { Square } from "lucide-react";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import type { Job, MapperResult } from "@/lib/api/types";
import { isRunning } from "@/lib/jobs/jobState";
import { t } from "@/messages/en";

interface SuggestStatusProps {
  job: Job | null;
  stopping: boolean;
  onStop: () => void;
  onDismiss: () => void;
}

/** Progress of the Agent Mapper while it runs, and what it did once it is done. */
export function SuggestStatus({ job, stopping, onStop, onDismiss }: SuggestStatusProps) {
  if (!job) return null;
  if (isRunning(job)) {
    const percent = Math.round(job.progress * 100);
    return (
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-card border border-info-border bg-info-bg px-4 py-3">
        <div className="min-w-0 flex-1">
          <p className="text-small font-semibold text-ink">
            {t.mapping.job.running} · <span className="tabular-nums">{percent}%</span>
          </p>
          <p className="truncate text-small text-ink-2">{job.message}</p>
        </div>
        <div
          role="progressbar"
          aria-label={t.mapping.job.running}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percent}
          className="h-2 w-40 overflow-hidden rounded-pill bg-white"
        >
          <div className="h-full origin-left rounded-pill bg-brand transition-transform duration-300" style={{ transform: `scaleX(${job.progress})` }} />
        </div>
        <Button size="sm" variant="secondary" icon={Square} onClick={onStop} disabled={stopping}>
          {stopping ? t.codeIndex.stopping : t.codeIndex.cancel}
        </Button>
      </div>
    );
  }
  if (job.status === "failed") {
    return <Alert tone="error" title={t.mapping.job.failed} action={<Dismiss onClick={onDismiss} />}>{job.error}</Alert>;
  }
  if (job.status === "cancelled") {
    return <Alert tone="warning" title={t.mapping.job.cancelled} action={<Dismiss onClick={onDismiss} />} />;
  }
  const result = job.result as unknown as MapperResult;
  const tokens = result.usage.input_tokens + result.usage.output_tokens;
  return (
    <Alert
      tone={result.failures.length > 0 ? "warning" : "success"}
      title={t.mapping.job.done(result.suggested_links, result.mapped)}
      action={<Dismiss onClick={onDismiss} />}
    >
      <ul className="flex flex-col gap-0.5">
        {!result.checked_by_model && <li>{t.mapping.job.noModel}</li>}
        {result.invalid_picks > 0 && <li>{t.mapping.job.invalid(result.invalid_picks)}</li>}
        {result.usage.calls > 0 && <li>{t.mapping.job.usage(result.usage.calls, tokens)}</li>}
        {result.failures.length > 0 && (
          <li>
            {t.mapping.job.failures(result.failures.length)}
            <ul className="mt-1 list-disc pl-5">
              {result.failures.map((failure) => (
                <li key={failure.activity_id}>
                  <span className="font-mono">{failure.activity_id}</span>: {failure.error}
                </li>
              ))}
            </ul>
          </li>
        )}
      </ul>
    </Alert>
  );
}

function Dismiss({ onClick }: { onClick: () => void }) {
  return (
    <Button size="sm" variant="tertiary" onClick={onClick}>
      {t.common.dismiss}
    </Button>
  );
}
