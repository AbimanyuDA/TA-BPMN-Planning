import { ArrowRight, BarChart3 } from "lucide-react";
import { Link } from "react-router";
import { Icon } from "@/components/ui/Icon";
import { Tag, type TagTone } from "@/components/ui/Tag";
import { TauStages } from "@/features/tau/TauStages";
import { tauText } from "@/features/tau/tauText";
import type { StackKind } from "@/lib/api/stacks";
import type { Plan, PlanStep } from "@/lib/api/types";
import { t } from "@/messages/en";
import { tauTrace, type TauTraceEntry } from "./tauTrace";

const text = tauText.trace;
const STATUS_TONE: Record<string, TagTone> = { addressed: "success", not_applicable: "neutral", missing: "error" };
const isKind = (value: string | null): value is StackKind => value === "XOR-AND" || value === "XOR-OR" || value === "AND-OR";

function StepLink({ step }: { step: PlanStep }) {
  return (
    <li className="text-small">
      <Link to={`?tab=steps#step-${step.id}`} className="font-mono font-semibold text-link hover:underline">
        {step.id}
      </Link>{" "}
      <span className="text-ink">{step.title}</span>
      <span className="block break-all font-mono text-code text-ink-3">{step.target.path}</span>
    </li>
  );
}

function Entry({ entry }: { entry: TauTraceEntry }) {
  const kind = isKind(entry.kind) ? tauText.kind[entry.kind] : null;
  return (
    <article aria-labelledby={`tau-${entry.change.id}`} className="overflow-hidden rounded-card border border-tau-border bg-white">
      <header className="border-b border-tau-border bg-tau-bg/60 px-5 py-4">
        <div className="flex flex-wrap items-center gap-2">
          <Tag tone="tau">{t.changeTypes[entry.change.type] ?? entry.change.type}</Tag>
          {entry.from && entry.from !== entry.kind && (
            <span className="flex items-center gap-1 text-small text-ink-2">
              τ {entry.from} <Icon icon={ArrowRight} size={14} /> τ {entry.kind}
            </span>
          )}
        </div>
        <h3 id={`tau-${entry.change.id}`} className="mt-2 text-body font-semibold text-heading">
          {entry.change.summary}
        </h3>
      </header>

      <div>
        <section className="grid gap-4 border-b border-line p-5 md:grid-cols-2">
          <div className="flex flex-col gap-3">
            <div>
              <h4 className="text-label font-semibold text-ink-2">{text.source}</h4>
              <p className="mt-1 break-words font-mono text-code text-tau">{entry.source ?? "–"}</p>
            </div>
            {(entry.parallel.length > 0 || entry.chosen.length > 0) && (
              <ul className="flex flex-col gap-1 text-small text-ink-2">
                {entry.parallel.length > 0 && <li>{text.branches(tauText.block.parallel, entry.parallel)}</li>}
                {entry.chosen.length > 0 && <li>{text.branches(tauText.block.chosen, entry.chosen)}</li>}
              </ul>
            )}
          </div>
          {kind && (
            <div>
              <h4 className="text-label font-semibold text-ink-2">{text.meaning}</h4>
              <p className="mt-1 text-small text-ink">{kind.rule}</p>
              <p className="mt-1 text-small text-ink-2">{kind.meaning}</p>
            </div>
          )}
        </section>

        <section className="overflow-x-auto p-5" aria-label={text.obligation}>
          <table className="w-full min-w-[560px] table-fixed text-left text-small">
            <colgroup>
              <col className="w-[38%]" />
              <col className="w-[24%]" />
              <col />
            </colgroup>
            <thead>
              <tr className="border-b border-line text-label text-ink-2">
                <th scope="col" className="pb-2 pr-3 font-semibold">{text.obligation}</th>
                <th scope="col" className="pb-2 pr-3 font-semibold">{text.status}</th>
                <th scope="col" className="pb-2 font-semibold">{text.steps}</th>
              </tr>
            </thead>
            <tbody>
              {entry.items.map(({ coverage, steps }) => (
                <tr key={coverage.item_id} className="border-b border-line align-top last:border-0">
                  <th scope="row" className="py-2.5 pr-3 font-normal">
                    <span className="block text-label font-semibold text-ink-2">{t.layers[coverage.layer]}</span>
                    <span className="text-ink">{coverage.text}</span>
                  </th>
                  <td className="py-2.5 pr-3">
                    <Tag tone={STATUS_TONE[coverage.status] ?? "neutral"}>{t.plans.coverageStatus[coverage.status] ?? coverage.status}</Tag>
                    {coverage.reason && <span className="mt-1 block text-small text-ink-3">{coverage.reason}</span>}
                  </td>
                  <td className="py-2.5">
                    {steps.length === 0 ? (
                      <span className="text-ink-3">{text.noStep}</span>
                    ) : (
                      <ul className="flex flex-col gap-1.5">
                        {steps.map((step) => (
                          <StepLink key={step.id} step={step} />
                        ))}
                      </ul>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {entry.otherSteps.length > 0 && (
            <div className="mt-4">
              <h4 className="text-label font-semibold text-ink-2">{text.otherSteps}</h4>
              <ul className="mt-1.5 flex flex-col gap-1.5">
                {entry.otherSteps.map((step) => (
                  <StepLink key={step.id} step={step} />
                ))}
              </ul>
            </div>
          )}
        </section>
      </div>
    </article>
  );
}

/** Each τ change of the plan, from the BPMN to the steps that keep its rule in the code. */
export function TauTrace({ plan, projectId }: { plan: Plan; projectId?: string }) {
  const entries = tauTrace(plan);
  return (
    <div className="flex flex-col gap-6">
      <section className="grid gap-4 rounded-card border border-line bg-white p-5 md:grid-cols-[minmax(0,1fr)_auto]">
        <div>
          <h2 className="text-h4 text-heading">{text.title}</h2>
          <p className="mt-1 text-small text-ink-2">{text.intro}</p>
          {projectId && (
            <Link to={`/projects/${projectId}/eval-stack`} className="mt-3 inline-flex items-center gap-1.5 text-small font-semibold text-link hover:underline">
              <Icon icon={BarChart3} size={16} />
              {text.evaluation}
            </Link>
          )}
        </div>
        <TauStages current={2} />
      </section>
      {entries.length === 0 ? <p className="text-body text-ink-2">{text.none}</p> : entries.map((entry) => <Entry key={entry.change.id} entry={entry} />)}
    </div>
  );
}
