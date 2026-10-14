import { Status } from "@/components/ui/Status";
import type { MappingSummary } from "@/lib/api/types";
import { t } from "@/messages/en";

/**
 * Decided layer slots across all tasks as one bar: decided, waiting for review, open. Three parts
 * of one whole, labelled in text, so the bar reads without its colours.
 */
export function CoverageSummary({ summary, model }: { summary: MappingSummary; model: string | null }) {
  const total = Math.max(summary.total, 1);
  const open = Math.max(summary.total - summary.decided - summary.suggested, 0);
  return (
    <div className="flex flex-col gap-4 rounded-card border border-line bg-white p-5 md:flex-row md:items-center md:gap-8">
      <div className="min-w-48">
        <p className="text-label text-ink-2">{t.mapping.coverageLabel}</p>
        <p className="mt-1 text-h2 text-heading tabular-nums">{t.mapping.coverage(summary.decided, summary.total)}</p>
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex h-3 gap-0.5 overflow-hidden rounded-pill" aria-hidden="true">
          <span className="bg-success" style={{ width: `${(summary.decided / total) * 100}%` }} />
          <span className="bg-token" style={{ width: `${(summary.suggested / total) * 100}%` }} />
          <span className="bg-line" style={{ width: `${(open / total) * 100}%` }} />
        </div>
        <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1">
          <Status tone="success">{t.mapping.decidedCount(summary.decided)}</Status>
          <Status tone="warning">{t.mapping.suggestedCount(summary.suggested)}</Status>
          <Status tone="neutral">{t.mapping.openCount(open)}</Status>
          {summary.stale > 0 && <Status tone="error">{t.mapping.staleCount(summary.stale)}</Status>}
        </div>
      </div>
      {model && <p className="text-small text-ink-3 md:max-w-56">{t.mapping.checkedBy(model)}</p>}
    </div>
  );
}
