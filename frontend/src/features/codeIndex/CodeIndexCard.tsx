import { useQueryClient } from "@tanstack/react-query";
import { FolderTree, RefreshCw, ScanSearch, Square } from "lucide-react";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Status } from "@/components/ui/Status";
import { Tag } from "@/components/ui/Tag";
import { useJobProgress } from "@/hooks/useJobProgress";
import { errorMessage } from "@/lib/api/errors";
import { queryKeys, useCancelJob, useIndexStatus, useStartIndex } from "@/lib/api/queries";
import type { Job, Snapshot } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";
import { isRunning } from "@/lib/jobs/jobState";
import { t } from "@/messages/en";
import { LayerBars } from "./LayerBars";

const LINK_ORDER = ["routes", "requests", "tables", "table_uses", "style_uses", "trace_mentions", "calls"];

export function CodeIndexCard({ projectId }: { projectId: string }) {
  const client = useQueryClient();
  const status = useIndexStatus(projectId);
  const start = useStartIndex(projectId);
  const cancel = useCancelJob();
  const job = useJobProgress(status.data?.job ?? null, () => {
    void client.invalidateQueries({ queryKey: queryKeys.index(projectId) });
  });
  const running = isRunning(job);
  const stopping = running && (cancel.isPending || (cancel.isSuccess && cancel.variables === job?.id));
  const snapshot = status.data?.snapshot ?? null;
  // Between a finished run and the refetch that brings its snapshot, show neither state.
  const awaitingSnapshot = job?.status === "done" && !snapshot;

  const action = running ? (
    <Button
      size="sm"
      variant="secondary"
      icon={Square}
      onClick={() => job && cancel.mutate(job.id)}
      disabled={stopping}
    >
      {stopping ? t.codeIndex.stopping : t.codeIndex.cancel}
    </Button>
  ) : (
    <Button
      size="sm"
      variant={snapshot ? "secondary" : "primary"}
      icon={snapshot ? RefreshCw : ScanSearch}
      onClick={() => start.mutate()}
      disabled={start.isPending || status.isPending}
    >
      {snapshot ? t.codeIndex.reindex : t.codeIndex.start}
    </Button>
  );

  const actions = (
    <div className="flex flex-wrap items-center gap-2">
      {snapshot && (
        <Button size="sm" variant="tertiary" icon={FolderTree} to={`/projects/${projectId}/code`}>
          {t.code.browse}
        </Button>
      )}
      {action}
    </div>
  );

  return (
    <Card title={t.codeIndex.title} actions={actions} className="max-w-[880px]">
      {/* Exists before anything changes, so screen readers announce stage changes reliably. */}
      <p aria-live="polite" className="sr-only">
        {running && job ? (t.codeIndex.stages[job.stage] ?? job.stage) : ""}
      </p>
      {status.isError && <Alert tone="error" title={t.common.loadFailed}>{errorMessage(status.error)}</Alert>}
      {start.isError && <Alert tone="error" title={errorMessage(start.error)} className="mb-4" />}
      {cancel.isError && (
        <Alert tone="error" title={t.codeIndex.cancelFailed} className="mb-4">
          {errorMessage(cancel.error)}
        </Alert>
      )}
      {running && job && <Progress job={job} />}
      {!running && job?.status === "failed" && (
        <Alert tone="error" title={t.codeIndex.failed} className="mb-4">
          {job.error}
        </Alert>
      )}
      {!running && job?.status === "cancelled" && (
        <Alert tone="warning" title={t.codeIndex.cancelled} className="mb-4" />
      )}
      {snapshot ? (
        <Summary snapshot={snapshot} />
      ) : (
        !running &&
        !awaitingSnapshot &&
        status.isSuccess && (
          <div>
            <p className="text-body font-semibold text-heading">{t.codeIndex.notIndexed}</p>
            <p className="mt-1 max-w-[620px] text-small text-ink-2">{t.codeIndex.notIndexedBody}</p>
          </div>
        )
      )}
    </Card>
  );
}

function Progress({ job }: { job: Job }) {
  const percent = Math.round(job.progress * 100);
  const stage = t.codeIndex.stages[job.stage] ?? job.stage;
  return (
    <div className="mb-5">
      <div className="flex items-baseline justify-between gap-3">
        <p className="text-small font-semibold text-ink">{stage}</p>
        <p className="text-small tabular-nums text-ink-2">{percent}%</p>
      </div>
      <div
        role="progressbar"
        aria-label={t.codeIndex.progressLabel}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        aria-valuetext={`${percent}%, ${stage}`}
        className="mt-2 h-2 overflow-hidden rounded-pill bg-gray-50"
      >
        <div
          className="h-full origin-left rounded-pill bg-brand transition-transform duration-300"
          style={{ transform: `scaleX(${job.progress})` }}
        />
      </div>
      <p className="mt-2 text-small text-ink-3">{job.message}</p>
    </div>
  );
}

function Summary({ snapshot }: { snapshot: Snapshot }) {
  const stats = snapshot.stats;
  const skipped = Object.entries(stats.skipped ?? {}).sort((a, b) => b[1] - a[1]);
  const skippedTotal = skipped.reduce((sum, [, n]) => sum + n, 0);
  const warnings = stats.warnings ?? [];
  return (
    <div>
      {warnings.length > 0 && (
        <Alert tone="warning" title={t.codeIndex.warningsTitle} className="mb-5">
          <ul className="list-disc pl-5">
            {warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </Alert>
      )}
      <div className="grid gap-8 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div>
          <Status tone="success">{t.codeIndex.indexedAt(formatDateTime(snapshot.finished_at ?? snapshot.created_at))}</Status>
          <p className="mt-3 text-h3 text-heading">
            {stats.files} <span className="text-body font-normal text-ink-2">{t.codeIndex.files}</span>
            <span className="mx-2 text-ink-3">·</span>
            {stats.symbols} <span className="text-body font-normal text-ink-2">{t.codeIndex.symbols}</span>
          </p>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {Object.entries(stats.by_language)
              .sort((a, b) => b[1] - a[1])
              .slice(0, 8)
              .map(([language, count]) => (
                <Tag key={language} className="font-mono font-normal">
                  {language} {count}
                </Tag>
              ))}
          </div>
          <p className="mt-6 text-label text-ink-2">{t.codeIndex.links}</p>
          <dl className="mt-2 grid grid-cols-2 gap-x-6 gap-y-1">
            {LINK_ORDER.filter((key) => key in stats.links).map((key) => (
              <div key={key} className="flex justify-between gap-3 border-b border-line py-1">
                <dt className="text-small text-ink-2">{t.codeIndex.linkLabels[key]}</dt>
                <dd className="text-small tabular-nums text-ink">{stats.links[key]}</dd>
              </div>
            ))}
          </dl>
          {skippedTotal > 0 && (
            <details className="mt-4 text-small text-ink-3">
              <summary className="cursor-pointer rounded-control hover:text-ink-2 focus-visible:outline-2 focus-visible:outline-brand">
                {t.codeIndex.skipped(skippedTotal)}
              </summary>
              <ul className="mt-2 flex flex-col gap-0.5 pl-4">
                {skipped.map(([reason, n]) => (
                  <li key={reason}>{t.codeIndex.skippedReason(reason, n)}</li>
                ))}
              </ul>
            </details>
          )}
          {(stats.redacted_secrets ?? 0) > 0 && (
            <p className="mt-2 text-small text-ink-3">{t.codeIndex.redacted(stats.redacted_secrets ?? 0)}</p>
          )}
        </div>
        <LayerBars counts={stats.by_layer} />
      </div>
    </div>
  );
}
