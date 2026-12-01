import { ExternalLink } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { SegmentedTabs } from "@/components/ui/SegmentedTabs";
import { Tag, type TagTone } from "@/components/ui/Tag";
import type { PointScore, ReportPoint, ReportScenario, ReportStep, StepJudgement } from "@/lib/api/evaluation";
import { cn } from "@/lib/cn";
import { SpreadBar } from "./ScenarioOverview";
import { evalText, formatPercent, JUDGEMENT_LABEL, KIND_LABEL, SCORE_LABEL } from "./text";

const text = evalText.scenario;

type Filter = "all" | "covered" | "partial" | "missed";
const FILTER_SCORE: Record<Exclude<Filter, "all">, PointScore> = { covered: 1, partial: 0.5, missed: 0 };
const SCORE_TONE: Record<PointScore, TagTone> = { 1: "success", 0.5: "warning", 0: "error" };
const SCORE_RAIL: Record<PointScore, string> = { 1: "before:bg-success", 0.5: "before:bg-token", 0: "before:bg-error" };
const JUDGEMENT_TONE: Record<StepJudgement, TagTone> = { sesuai: "success", wajar: "info", tidak_perlu: "warning", keliru: "error" };

export function ScenarioSection({ scenario }: { scenario: ReportScenario }) {
  const [filter, setFilter] = useState<Filter>("all");
  const { scores } = scenario;
  const counts: Record<Filter, number> = { all: scores.points, covered: scores.covered, partial: scores.partial, missed: scores.missed };
  const shown = filter === "all" ? scenario.points : scenario.points.filter((p) => p.score === FILTER_SCORE[filter]);
  const idPrefix = `skenario-${scenario.id}-filter`;

  return (
    <Card
      // The browser scrolls to the id itself once the page has loaded; the margin keeps the
      // heading clear of the sticky app header.
      title={
        <span id={`skenario-${scenario.id}`} className="inline-block scroll-mt-28">
          {text.heading(scenario.id, scenario.process)}
        </span>
      }
      actions={
        <Button size="sm" variant="secondary" icon={ExternalLink} to={`/plans/${scenario.plan.id}`}>
          {text.openPlan(scenario.plan.version)}
        </Button>
      }
      bodyClassName="flex flex-col gap-5"
    >
      <div className="flex flex-col gap-2">
        <p className="text-small text-ink-2">
          {text.summary(
            formatPercent(scores.recall_lenient),
            formatPercent(scores.precision),
            formatPercent(scores.f1_lenient),
            scenario.plan.steps,
            scenario.commit,
          )}
        </p>
        <SpreadBar coverage={scores} />
      </div>
      <div className="-mx-1 overflow-x-auto px-1 pb-1">
        <SegmentedTabs
          tabs={(Object.keys(text.filters) as Filter[]).map((value) => ({ value, label: `${text.filters[value]} (${counts[value]})` }))}
          value={filter}
          onChange={setFilter}
          label={text.filterLabel}
          idPrefix={idPrefix}
        />
      </div>

      <div role="tabpanel" id={`${idPrefix}-panel-${filter}`} aria-labelledby={`${idPrefix}-tab-${filter}`}>
        {shown.length === 0 ? (
          <p className="rounded-card border border-dashed border-line p-4 text-small text-ink-3">{text.empty}</p>
        ) : (
          <ol className="flex flex-col gap-2">
            {shown.map((p) => (
              <PointRow key={p.id} point={p} />
            ))}
          </ol>
        )}
      </div>

      <StepsTable steps={scenario.steps} />
    </Card>
  );
}

function PointRow({ point }: { point: ReportPoint }) {
  return (
    <li
      className={cn(
        "relative grid gap-x-4 gap-y-2 overflow-hidden rounded-card border border-line bg-white py-3 pl-5 pr-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]",
        "before:absolute before:inset-y-0 before:left-0 before:w-1",
        SCORE_RAIL[point.score],
      )}
    >
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-code font-semibold text-ink">{point.id}</span>
          <Tag tone={SCORE_TONE[point.score]}>{SCORE_LABEL[point.score]}</Tag>
          <Tag>{point.layer}</Tag>
          {point.kind === "pendukung" && <Tag className="border-dashed">{KIND_LABEL[point.kind]}</Tag>}
        </div>
        <p className="mt-2 text-body text-ink">{point.text}</p>
        <p className="mt-1 break-words font-mono text-code text-ink-3">
          {text.evidence}: {point.evidence}
        </p>
      </div>
      <div className="min-w-0 border-line md:border-l md:pl-4">
        <p className="text-label text-ink-2">
          {text.planSteps}: <span className="font-mono text-ink">{point.plan_steps.join(", ") || text.noSteps}</span>
        </p>
        <p className="mt-1 text-small text-ink-2">{point.note}</p>
      </div>
    </li>
  );
}

function StepsTable({ steps }: { steps: ReportStep[] }) {
  return (
    <details className="group rounded-card border border-line bg-gray-25">
      <summary className="cursor-pointer list-none px-4 py-3 text-body font-semibold text-heading marker:hidden">
        <span className="mr-2 inline-block transition-transform group-open:rotate-90" aria-hidden>
          ›
        </span>
        {text.stepsTitle} ({steps.length})
      </summary>
      <div className="border-t border-line px-4 pb-4 pt-3">
        <p className="mb-3 text-small text-ink-2">{text.stepsHint}</p>
        <ul className="flex flex-col gap-2">
          {steps.map((s) => (
            <li key={s.step} className="flex flex-wrap items-start gap-x-3 gap-y-1 text-small">
              <span className="w-8 shrink-0 font-mono font-semibold text-ink">{s.step}</span>
              <Tag tone={JUDGEMENT_TONE[s.judgement]} className="shrink-0">
                {JUDGEMENT_LABEL[s.judgement]}
              </Tag>
              <span className="font-mono text-ink-2">{s.points.join(", ") || "–"}</span>
              {s.note && <span className="basis-full pl-11 text-ink-2">{s.note}</span>}
            </li>
          ))}
        </ul>
      </div>
    </details>
  );
}
