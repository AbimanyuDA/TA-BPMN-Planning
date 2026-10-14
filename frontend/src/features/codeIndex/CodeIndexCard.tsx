import { RefreshCw, ScanSearch, Square } from "lucide-react";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Status } from "@/components/ui/Status";
import { Tag } from "@/components/ui/Tag";
import { errorMessage } from "@/lib/api/errors";
import { useCancelJob, useIndexStatus, useStartIndex } from "@/lib/api/queries";
import type { Job, Snapshot } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";
import { t } from "@/messages/en";
import { LayerBars } from "./LayerBars";
import { useJobProgress } from "./useJobProgress";

const LINK_ORDER = ["routes", "requests", "tables", "table_uses", "style_uses", "trace_mentions", "calls"];

export function CodeIndexCard({ projectId }: { projectId: string }) {
  const status = useIndexStatus(projectId);
  const start = useStartIndex(projectId);
  const cancel = useCancelJob();
  const job = useJobProgress(projectId, status.data?.job ?? null);
  const running = job?.status === "queued" || job?.status === "running";
  const snapshot = status.data?.snapshot ?? null;

  const action = running ? (
    <Button size="sm" variant="secondary" icon={Square} onClick={() => job && cancel.mutate(job.id)}>
      {t.codeIndex.cancel}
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

  return (
    <Card title={t.codeIndex.title} actions={action} className="max-w-[880px]">
      {status.isError && <Alert tone="error" title={t.common.loadFailed}>{errorMessage(status.error)}</Alert>}
      {start.isError && <Alert tone="error" title={errorMessage(start.error)} className="mb-4" />}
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
  return (
    <div className="mb-5">
      <div className="flex items-baseline justify-between gap-3">
        <p className="text-small font-semibold text-ink">{t.codeIndex.stages[job.stage] ?? job.stage}</p>
        <p className="text-small tabular-nums text-ink-2">{percent}%</p>
      </div>
      <div
        role="progressbar"
        aria-label={t.codeIndex.progressLabel}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        aria-valuetext={`${percent}%: ${job.message}`}
        className="mt-2 h-2 overflow-hidden rounded-pill bg-gray-50"
      >
        <div
          className="h-full origin-left rounded-pill bg-brand transition-transform duration-300"
          style={{ transform: `scaleX(${job.progress})` }}
        />
      </div>
      <p aria-live="polite" className="mt-2 text-small text-ink-3">
        {job.message}
      </p>
    </div>
  );
}

function Summary({ snapshot }: { snapshot: Snapshot }) {
  const stats = snapshot.stats;
  const skipped = Object.values(stats.skipped ?? {}).reduce((a, b) => a + b, 0);
  return (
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
        {skipped > 0 && (
          <p className="mt-4 text-small text-ink-3" title={Object.entries(stats.skipped).map(([r, n]) => `${r}: ${n}`).join(", ")}>
            {t.codeIndex.skipped(skipped)}
          </p>
        )}
      </div>
      <LayerBars counts={stats.by_layer} />
    </div>
  );
}
