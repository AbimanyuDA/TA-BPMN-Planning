import { Check, LoaderCircle, Minus, Square } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import type { Job } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { t } from "@/messages/en";
import { formatElapsed, type PlanStep, planSteps } from "./planSteps";

interface PlanProgressProps {
  job: Job;
  stopping: boolean;
  onStop: () => void;
}

/** A running plan job: which step it is on, what that step is waiting for, and for how long. */
export function PlanProgress({ job, stopping, onStop }: PlanProgressProps) {
  const elapsed = useSecondsSince(job.created_at);
  const sawFixing = useSawFixing(job);
  const steps = planSteps(job.stage, job.progress, sawFixing);
  const percent = Math.round(job.progress * 100);
  const stage = t.plans.stages[job.stage] ?? job.stage;
  const waitingOnModel = job.stage === "planning" || job.stage === "fixing";

  return (
    <section aria-label={t.plans.running} className="rounded-card border border-line bg-gray-25 px-5 py-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <p className="text-body font-semibold text-ink">{t.plans.running}</p>
        <p className="text-small tabular-nums text-ink-2">{t.plans.elapsed(formatElapsed(elapsed))}</p>
        <Button size="sm" variant="tertiary" icon={Square} onClick={onStop} disabled={stopping} className="ml-auto">
          {stopping ? t.plans.stopping : t.plans.stop}
        </Button>
      </div>

      <div
        role="progressbar"
        aria-label={t.plans.running}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        aria-valuetext={`${percent}%, ${stage}`}
        className="relative mt-3 h-2 overflow-hidden rounded-pill bg-gray-50"
      >
        <div
          className="h-full origin-left rounded-pill bg-brand transition-transform duration-500"
          style={{ transform: `scaleX(${job.progress})` }}
        />
        <div aria-hidden className="plan-progress-sheen" />
      </div>

      {steps && <StepList steps={steps} />}

      <p aria-live="polite" className="mt-3 text-small text-ink">
        <span className="font-semibold">{stage}</span>
        {job.message && job.message !== stage && <span className="text-ink-2"> · {job.message}</span>}
      </p>
      {waitingOnModel && <p className="mt-1 text-small text-ink-3">{t.plans.slowHint}</p>}
    </section>
  );
}

function StepList({ steps }: { steps: PlanStep[] }) {
  return (
    <ol aria-label={t.plans.stepsLabel} className="mt-4 flex flex-wrap items-center gap-x-2 gap-y-2">
      {steps.map((step, index) => (
        <li key={step.key} className="flex items-center gap-2">
          {index > 0 && <span aria-hidden className={cn("hidden h-px w-5 sm:block", step.state === "pending" ? "bg-line" : "bg-brand-line")} />}
          <StepMarker state={step.state} />
          <span
            className={cn(
              "text-small",
              step.state === "current" && "font-semibold text-ink",
              step.state === "done" && "text-ink-2",
              (step.state === "pending" || step.state === "skipped") && "text-ink-3",
            )}
          >
            {t.plans.steps[step.key]}
            <span className="sr-only">, {t.plans.stepStates[step.state]}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}

function StepMarker({ state }: { state: PlanStep["state"] }) {
  const box = "flex size-5 shrink-0 items-center justify-center rounded-full";
  if (state === "done")
    return (
      <span aria-hidden className={cn(box, "bg-brand text-white")}>
        <Check size={12} strokeWidth={3} />
      </span>
    );
  if (state === "current") return <LoaderCircle aria-hidden size={20} className="shrink-0 animate-spin text-brand" />;
  if (state === "skipped")
    return (
      <span aria-hidden className={cn(box, "border border-line text-ink-3")}>
        <Minus size={12} />
      </span>
    );
  return <span aria-hidden className={cn(box, "border border-line-strong bg-white")} />;
}

function useSecondsSince(iso: string): number {
  const started = Date.parse(iso);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  return Number.isNaN(started) ? 0 : (now - started) / 1000;
}

/** Remembers, per job, that a second round ran, so "Fix findings" still reads done once saving starts. */
function useSawFixing(job: Job): boolean {
  const [fixedJob, setFixedJob] = useState<string | null>(null);
  if (job.stage === "fixing" && fixedJob !== job.id) setFixedJob(job.id);
  return fixedJob === job.id || job.stage === "fixing";
}
