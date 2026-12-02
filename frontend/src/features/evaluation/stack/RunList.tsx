import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Alert } from "@/components/ui/Alert";
import { Tag, type TagTone } from "@/components/ui/Tag";
import { errorMessage } from "@/lib/api/errors";
import { getStackRun, type RunPoint, type RunScore, type StackIteration } from "@/lib/api/stackEval";
import { cn } from "@/lib/cn";
import { formatRatio, SCORE_LABEL, stackText, VERDICT_LABEL } from "./stackText";

const text = stackText.run;
const SCORE_TONE: Record<string, TagTone> = { "1": "success", "0.5": "warning", "0": "error" };
const VERDICT_TONE: Record<string, TagTone> = { sesuai: "success", wajar: "info", tidak_perlu: "warning", keliru: "error" };

interface RunListProps {
  projectId: string;
  iteration: StackIteration;
  scenario: string;
  runs: RunScore[];
}

/** Every plan of a scenario as a button; the open one shows the judge's reasons below. */
export function RunList({ projectId, iteration, scenario, runs }: RunListProps) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <div className="flex flex-col gap-3">
      <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-5">
        {runs.map((r) => {
          const selected = open === r.run;
          return (
            <li key={r.run}>
              <button
                type="button"
                aria-expanded={selected}
                onClick={() => setOpen(selected ? null : r.run)}
                className={cn(
                  "w-full rounded-control border px-3 py-2 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand",
                  selected ? "border-brand bg-selected" : "border-line bg-white hover:border-brand-line hover:bg-gray-25",
                )}
              >
                <span className={cn("block text-small font-semibold", r.mode === "full" ? "text-heading" : "text-ink-2")}>
                  {stackText.e3s.runLabel(r.mode, r.attempt)}
                </span>
                <span className="block text-small tabular-nums text-ink-3">
                  {stackText.e3s.runSummary(formatRatio(r.f1), formatRatio(r.recall_stack), r.steps)}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
      {open && <RunDetailView projectId={projectId} iteration={iteration} scenario={scenario} run={open} />}
    </div>
  );
}

function PointItem({ point }: { point: RunPoint }) {
  const score = String(point.score);
  return (
    <li className="rounded-card border border-line bg-white p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-code font-semibold text-ink">{point.id}</span>
        <Tag tone={SCORE_TONE[score] ?? "neutral"}>{SCORE_LABEL[score] ?? score}</Tag>
        <span className="font-mono text-code text-ink-3">{point.layer}</span>
        {point.stack && <Tag tone="info">{text.stack}</Tag>}
      </div>
      <p className="mt-1.5 text-small text-ink">{point.text}</p>
      <p className="mt-1 text-small text-ink-2">{point.reason}</p>
      <p className="mt-1 text-small text-ink-3">{text.planSteps(point.steps)}</p>
    </li>
  );
}

function RunDetailView({ projectId, iteration, scenario, run }: { projectId: string; iteration: StackIteration; scenario: string; run: string }) {
  const detail = useQuery({
    queryKey: ["projects", projectId, "stack-eval", iteration, scenario, run],
    queryFn: () => getStackRun(projectId, iteration, scenario, run),
  });
  if (detail.isPending) return <div className="h-40 animate-pulse rounded-card bg-gray-25" aria-busy="true" aria-label={text.loading} />;
  if (detail.isError)
    return (
      <Alert tone="error" title={text.loadFailed}>
        {errorMessage(detail.error)}
      </Alert>
    );
  const { points, steps } = detail.data;
  return (
    <div className="grid gap-4 rounded-card border border-line bg-gray-25 p-4 lg:grid-cols-2">
      <section aria-label={text.points}>
        <h5 className="mb-2 text-label font-semibold text-ink-2">{text.points}</h5>
        <ol className="flex flex-col gap-2">
          {points.map((p) => (
            <PointItem key={p.id} point={p} />
          ))}
        </ol>
      </section>
      <section aria-label={text.steps}>
        <h5 className="mb-2 text-label font-semibold text-ink-2">{text.steps}</h5>
        <ol className="flex flex-col gap-2">
          {steps.map((s) => (
            <li key={s.id} className="rounded-card border border-line bg-white p-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-code font-semibold text-ink">{s.id}</span>
                <Tag tone={VERDICT_TONE[s.verdict] ?? "neutral"}>{VERDICT_LABEL[s.verdict] ?? s.verdict}</Tag>
                <span className="font-mono text-code text-ink-3">{s.layer}</span>
              </div>
              <p className="mt-1.5 text-small text-ink">{s.title}</p>
              <p className="mt-1 text-small text-ink-2">{s.reason}</p>
              <p className="mt-1 text-small text-ink-3">{text.pointsOf(s.points)}</p>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
