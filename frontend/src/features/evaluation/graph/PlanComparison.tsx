import { Card } from "@/components/ui/Card";
import { Tag, type TagTone } from "@/components/ui/Tag";
import { COMPARE_MODES, type ComparedPlans, type ComparedScenario, type CompareMode, type ModeMetric, type PlanCost } from "@/lib/api/graphCompare";
import { cn } from "@/lib/cn";
import { formatP, formatRatio, formatStat, METRIC_LABEL } from "../stack/stackText";
import { formatCount, graphText, MODE, outcome, OUTCOME_LABEL, type Outcome } from "./graphText";

const text = graphText.plans;
const head = "px-4 py-3 text-label font-semibold text-ink-2";
const TONE: Record<Outcome, TagTone> = { better: "success", worse: "warning", same: "neutral" };

function Cell({ metric, mode }: { metric: ModeMetric; mode: CompareMode }) {
  const stat = metric.modes[mode];
  const p = mode === "full" ? null : metric.p[mode];
  const result = outcome(metric.modes.full.mean, stat.mean, p);
  return (
    <td className="px-4 py-3 text-right align-top tabular-nums">
      <span className={cn("block whitespace-nowrap", mode === "full" ? "font-semibold text-heading" : "text-ink")}>{formatStat(stat)}</span>
      {result && (
        <>
          <span className="block text-ink-3">{text.p(formatP(p))}</span>
          <Tag tone={TONE[result]} className="mt-1 whitespace-nowrap">{OUTCOME_LABEL[result]}</Tag>
        </>
      )}
    </td>
  );
}

function ScenarioF1({ scenario, iteration }: { scenario: ComparedScenario; iteration: string }) {
  const f1 = scenario.metrics.find((m) => m.metric === "f1");
  if (!f1) return null;
  const id = `graf-${iteration}-${scenario.id}`;
  return (
    <article className="rounded-card border border-line p-4" aria-labelledby={id}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h4 id={id} className="text-small font-semibold text-heading">{scenario.title}</h4>
        {scenario.held_out && <Tag tone="info">{text.heldOut}</Tag>}
      </div>
      <dl className="flex flex-col gap-1.5">
        {COMPARE_MODES.map((mode) => {
          const mean = f1.modes[mode].mean;
          return (
            <div key={mode} className="grid grid-cols-[104px_minmax(0,1fr)_40px] items-center gap-2 text-small">
              <dt className={mode === "full" ? "font-semibold text-heading" : "text-ink-2"}>{MODE[mode].label}</dt>
              <dd className="contents">
                <span className="h-2.5 overflow-hidden rounded-pill bg-gray-50" aria-hidden>
                  <span
                    className={cn("block h-full rounded-pill", mode === "full" ? "bg-brand" : MODE[mode].graph ? "bg-brand-line" : "bg-line-strong")}
                    style={{ width: `${(mean ?? 0) * 100}%` }}
                  />
                </span>
                <span className={cn("text-right tabular-nums", mode === "full" ? "font-semibold text-ink" : "text-ink-2")}>{formatRatio(mean)}</span>
              </dd>
            </div>
          );
        })}
      </dl>
    </article>
  );
}

function CostRow({ label, cost, value }: { label: string; cost: ComparedPlans["cost"]; value: (cost: PlanCost) => string }) {
  return (
    <tr className="border-b border-line bg-gray-25 last:border-0">
      <th scope="row" className="px-4 py-3 font-semibold text-ink">{label}</th>
      {COMPARE_MODES.map((mode) => {
        const own = cost[mode];
        return (
          <td key={mode} className="whitespace-nowrap px-4 py-3 text-right tabular-nums text-ink">
            {own ? value(own) : "–"}
          </td>
        );
      })}
    </tr>
  );
}

/** One iteration: every metric for the four modes, then F1 per scenario. */
export function PlanComparison({ group }: { group: ComparedPlans }) {
  return (
    <Card title={text.title(group.iteration, group.part)} bodyClassName="flex flex-col gap-5">
      <p className="text-body text-ink-2">{text.how(group.plans_per_mode.full, group.scenarios.length, group.judge)}</p>
      {group.part === "development" && <p className="text-body text-ink-2">{text.development}</p>}
      <div className="overflow-x-auto rounded-card border border-line">
        <table className="w-full min-w-[820px] text-left text-small" aria-label={text.table(group.iteration, group.part)}>
          <thead className="bg-gray-25">
            <tr className="border-b border-line">
              <th scope="col" className={head}>{text.metric}</th>
              {COMPARE_MODES.map((mode) => (
                <th key={mode} scope="col" className={cn(head, "text-right")}>
                  {MODE[mode].label}
                  <span className="block font-normal text-ink-3">{MODE[mode].graph ? graphText.withGraph : graphText.withoutGraph}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {group.metrics.map((metric) => (
              <tr key={metric.metric} className="border-b border-line last:border-0">
                <th scope="row" className="px-4 py-3 align-top font-semibold text-ink">{METRIC_LABEL[metric.metric] ?? metric.metric}</th>
                {COMPARE_MODES.map((mode) => (
                  <Cell key={mode} metric={metric} mode={mode} />
                ))}
              </tr>
            ))}
            <CostRow label={text.tokens} cost={group.cost} value={(c) => formatCount(c.tokens)} />
            <CostRow label={text.seconds} cost={group.cost} value={(c) => text.inSeconds(formatCount(Math.round(c.seconds)))} />
          </tbody>
        </table>
      </div>
      <p className="text-small text-ink-3">{text.hint}</p>
      <section className="flex flex-col gap-3" aria-label={`${text.scenarios}, ${text.table(group.iteration, group.part)}`}>
        <h3 className="text-body font-semibold text-heading">{text.scenarios}</h3>
        <div className="grid gap-4 lg:grid-cols-2">
          {group.scenarios.map((s) => (
            <ScenarioF1 key={s.id} scenario={s} iteration={group.iteration} />
          ))}
        </div>
        {group.scenarios.some((s) => s.held_out) && <p className="text-small text-ink-3">{text.heldOutHint}</p>}
      </section>
    </Card>
  );
}
