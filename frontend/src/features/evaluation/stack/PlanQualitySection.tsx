import { useState } from "react";
import { Alert } from "@/components/ui/Alert";
import { Card } from "@/components/ui/Card";
import { Tag } from "@/components/ui/Tag";
import type { IterationQuality, MetricCompare, ScenarioQuality } from "@/lib/api/stackEval";
import { cn } from "@/lib/cn";
import { CompareBars } from "./CompareBars";
import { RunList } from "./RunList";
import { formatP, formatRatio, formatStat, METRIC_LABEL, MODE_LABEL, stackText } from "./stackText";

const text = stackText.e3s;
const head = "px-4 py-3 text-label font-semibold text-ink-2";
const num = "whitespace-nowrap px-4 py-3 text-right tabular-nums";
const SIGNIFICANCE = 0.05;

function diff(m: MetricCompare): string {
  if (m.full.mean === null || m.generic.mean === null) return "–";
  const d = m.full.mean - m.generic.mean;
  return `${d >= 0 ? "+" : "−"}${formatRatio(Math.abs(d))}`;
}

function MetricsTable({ metrics }: { metrics: MetricCompare[] }) {
  return (
    <div className="overflow-x-auto rounded-card border border-line">
      <table className="w-full min-w-[680px] text-left text-small" aria-label={text.metricsTitle}>
        <thead className="bg-gray-25">
          <tr className="border-b border-line">
            <th scope="col" className={head}>{text.metric}</th>
            <th scope="col" className={cn(head, "w-[34%]")}>{`${MODE_LABEL.full} / ${MODE_LABEL.generic}`}</th>
            <th scope="col" className={cn(head, "text-right")}>{MODE_LABEL.full}</th>
            <th scope="col" className={cn(head, "text-right")}>{MODE_LABEL.generic}</th>
            <th scope="col" className={cn(head, "text-right")}>{text.diff}</th>
            <th scope="col" className={cn(head, "text-right")}>{text.p}</th>
          </tr>
        </thead>
        <tbody>
          {metrics.map((m, i) => {
            const significant = m.p !== null && m.p < SIGNIFICANCE;
            return (
              <tr key={m.metric} className={cn("border-b border-line last:border-0", i === 0 && "bg-info-bg")}>
                <th scope="row" className={cn("px-4 py-3", i === 0 ? "font-semibold text-heading" : "font-normal text-ink")}>
                  {METRIC_LABEL[m.metric] ?? m.metric}
                </th>
                <td className="px-4 py-3">
                  <CompareBars full={m.full.mean} generic={m.generic.mean} />
                </td>
                <td className={cn(num, "font-semibold text-ink")}>{formatStat(m.full)}</td>
                <td className={cn(num, "text-ink-2")}>{formatStat(m.generic)}</td>
                <td className={cn(num, "text-ink")}>{diff(m)}</td>
                <td className={num}>
                  <span className="block text-ink">{formatP(m.p)}</span>
                  {m.p !== null && (
                    <Tag tone={significant ? "success" : "neutral"} className="mt-1">
                      {significant ? text.significant : text.notDifferent}
                    </Tag>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function ScenarioBlock({ projectId, iteration, scenario }: { projectId: string; iteration: IterationQuality; scenario: ScenarioQuality }) {
  const pick = (name: string) => scenario.metrics.find((m) => m.metric === name);
  const f1 = pick("f1");
  const stack = pick("recall_stack");
  return (
    <article className="rounded-card border border-line p-5" aria-labelledby={`e3s-${scenario.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        {scenario.stack && <Tag tone="info">{scenario.stack}</Tag>}
        <h4 id={`e3s-${scenario.id}`} className="text-body font-semibold text-heading">
          {scenario.title}
        </h4>
      </div>
      <p className="mt-1 font-mono text-code text-ink-3">{scenario.id}</p>
      <p className="mt-2 text-small text-ink-2">{text.keyPoints(scenario.points, scenario.stack_points, scenario.core_points)}</p>
      <div className="mt-4 grid gap-4 md:grid-cols-2">
        {f1 && <CompareBars label={`F1 · p ${formatP(f1.p)}`} full={f1.full.mean} generic={f1.generic.mean} />}
        {stack && <CompareBars label={`${METRIC_LABEL.recall_stack} · p ${formatP(stack.p)}`} full={stack.full.mean} generic={stack.generic.mean} />}
      </div>
      {scenario.task && (
        <details className="group mt-4 rounded-card border border-line bg-gray-25">
          <summary className="cursor-pointer list-none px-4 py-2.5 text-small font-semibold text-heading marker:hidden">
            <span className="mr-2 inline-block transition-transform group-open:rotate-90" aria-hidden>
              ›
            </span>
            {text.task}
          </summary>
          <p className="whitespace-pre-line border-t border-line px-4 py-3 text-small text-ink-2">{scenario.task}</p>
        </details>
      )}
      <h5 className="mt-5 text-label font-semibold text-ink-2">{text.runs}</h5>
      <p className="mb-3 text-small text-ink-3">{text.runsHint}</p>
      <RunList projectId={projectId} iteration={iteration.id} scenario={scenario.id} runs={scenario.runs} />
    </article>
  );
}

const keyOf = (iteration: IterationQuality) => `${iteration.id}-${iteration.part}`;

function IterationPicker({ iterations, selected, onSelect }: { iterations: IterationQuality[]; selected: string; onSelect: (key: string) => void }) {
  return (
    <div role="group" aria-label={text.pickTitle} className="flex flex-wrap gap-2">
      {iterations.map((it) => {
        const key = keyOf(it);
        const active = key === selected;
        return (
          <button
            key={key}
            type="button"
            aria-pressed={active}
            onClick={() => onSelect(key)}
            className={cn(
              "rounded-full border px-3 py-1.5 text-small transition-colors",
              active ? "border-brand bg-selected font-semibold text-heading" : "border-line bg-white text-ink-2 hover:border-line-strong hover:text-ink",
            )}
          >
            {text.iterationLabel(it)}
          </button>
        );
      })}
    </div>
  );
}

function IterationsTable({ iterations, selected }: { iterations: IterationQuality[]; selected: string }) {
  const pick = (it: IterationQuality, name: string) => it.metrics.find((m) => m.metric === name);
  return (
    <div className="overflow-x-auto rounded-card border border-line">
      <table className="w-full min-w-[720px] text-left text-small" aria-label={text.iterationsTitle}>
        <thead className="bg-gray-25">
          <tr className="border-b border-line">
            <th scope="col" className={head}>{text.iteration}</th>
            <th scope="col" className={head}>{text.scenarioIds}</th>
            <th scope="col" className={cn(head, "text-right")}>{`F1 ${MODE_LABEL.full}`}</th>
            <th scope="col" className={cn(head, "text-right")}>{`F1 ${MODE_LABEL.generic}`}</th>
            <th scope="col" className={cn(head, "text-right")}>{text.pF1}</th>
            <th scope="col" className={cn(head, "text-right")}>{`${METRIC_LABEL.recall_stack} ${MODE_LABEL.full}`}</th>
            <th scope="col" className={cn(head, "text-right")}>{`${METRIC_LABEL.recall_stack} ${MODE_LABEL.generic}`}</th>
          </tr>
        </thead>
        <tbody>
          {iterations.map((it, i) => {
            const f1 = pick(it, "f1");
            const stack = pick(it, "recall_stack");
            return (
              <tr key={keyOf(it)} className={cn("border-b border-line last:border-0", keyOf(it) === selected && "bg-info-bg")}>
                <th scope="row" className={cn("px-4 py-3", i === 0 ? "font-semibold text-heading" : "font-normal text-ink")}>
                  {text.iterationLabel(it)}
                  {i === 0 && (
                    <Tag tone="info" className="ml-2">
                      {text.finalTag}
                    </Tag>
                  )}
                </th>
                <td className="px-4 py-3 tabular-nums text-ink-2">{it.scenarios.map((s) => s.id.slice(0, 2)).join(", ")}</td>
                <td className={cn(num, "font-semibold text-ink")}>{formatRatio(f1?.full.mean)}</td>
                <td className={cn(num, "text-ink-2")}>{formatRatio(f1?.generic.mean)}</td>
                <td className={cn(num, "text-ink")}>{formatP(f1?.p)}</td>
                <td className={cn(num, "font-semibold text-ink")}>{formatRatio(stack?.full.mean)}</td>
                <td className={cn(num, "text-ink-2")}>{formatRatio(stack?.generic.mean)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function PlanQualitySection({ projectId, iterations }: { projectId: string; iterations: IterationQuality[] }) {
  const [selected, setSelected] = useState<string | null>(null);
  const shown = iterations.find((it) => keyOf(it) === selected) ?? iterations[0];
  if (!shown) return null;
  const shownKey = keyOf(shown);
  return (
    <Card title={<span id="e3s">{text.title}</span>} bodyClassName="flex flex-col gap-6">
      <ol className="flex list-decimal flex-col gap-1.5 pl-5 text-body text-ink-2">
        {text.how.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ol>

      <section className="flex flex-col gap-3" aria-label={text.iterationsTitle}>
        <h4 className="text-body font-semibold text-heading">{text.iterationsTitle}</h4>
        <p className="text-small text-ink-2">{text.iterationsHint}</p>
        <IterationsTable iterations={iterations} selected={shownKey} />
      </section>

      <section className="flex flex-col gap-3" aria-label={text.metricsTitle}>
        <h4 className="text-label font-semibold text-ink-2">{text.pickTitle}</h4>
        <IterationPicker iterations={iterations} selected={shownKey} onSelect={setSelected} />
        <div className="mt-2 flex flex-wrap items-baseline justify-between gap-2">
          <h4 className="text-body font-semibold text-heading">{text.metricsTitle}</h4>
          <span className="text-small text-ink-3">
            {text.plans(shown.plans_per_mode.full ?? 0, shown.plans_per_mode.generic ?? 0)} · {text.judge(shown.judge)}
          </span>
        </div>
        <MetricsTable metrics={shown.metrics} />
        <p className="text-small text-ink-3">{text.pHint}</p>
      </section>

      <section className="flex flex-col gap-3">
        <h4 className="text-body font-semibold text-heading">{text.scenariosTitle}</h4>
        {shown.scenarios.map((s) => (
          <ScenarioBlock key={`${shownKey}-${s.id}`} projectId={projectId} iteration={shown} scenario={s} />
        ))}
      </section>

      {shown.layers.length > 0 && (
        <section className="min-w-0">
          <h4 className="text-body font-semibold text-heading">{text.layersTitle}</h4>
          <p className="mb-3 mt-1 text-small text-ink-2">{text.layersHint}</p>
          <ul className="grid gap-4 md:grid-cols-2">
            {shown.layers.map((l) => (
              <li key={l.layer}>
                <CompareBars label={`${l.layer} · ${text.points(l.points)}`} full={l.full.mean} generic={l.generic.mean} />
              </li>
            ))}
          </ul>
        </section>
      )}

      <Alert tone="warning" title={text.threatsTitle}>
        <ul className="mt-1 flex list-disc flex-col gap-1.5 pl-5">
          {text.threats.map((t) => (
            <li key={t}>{t}</li>
          ))}
        </ul>
      </Alert>
    </Card>
  );
}
