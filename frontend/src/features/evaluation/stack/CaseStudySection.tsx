import { Card } from "@/components/ui/Card";
import { Tag } from "@/components/ui/Tag";
import type { CaseStudy, StackChange } from "@/lib/api/stackEval";
import { CASE_STACKS, CHANGE_LABEL, stackText } from "./stackText";

const text = stackText.case;
const head = "px-4 py-3 text-label font-semibold text-ink-2";

function ChangeText({ change }: { change: StackChange }) {
  const kinds = change.from_kind && change.to_kind ? `${change.from_kind} → ${change.to_kind}` : change.stack;
  return (
    <span className="block">
      <span className="font-semibold text-ink">{CHANGE_LABEL[change.type] ?? change.type}</span>
      {kinds && <span className="text-ink-2"> · {kinds}</span>}
      <span className="block font-mono text-code text-ink-3">{change.gateway}</span>
    </span>
  );
}

export function CaseStudySection({ study }: { study: CaseStudy }) {
  return (
    <Card title={text.title} bodyClassName="flex flex-col gap-6">
      <div>
        <h4 className="mb-3 text-body font-semibold text-heading">{text.stacksTitle}</h4>
        <ul className="grid gap-3 lg:grid-cols-3">
          {CASE_STACKS.map((s) => (
            <li key={s.kind} className="rounded-card border border-line bg-gray-25 p-4">
              <div className="flex items-baseline justify-between gap-3">
                <span className="font-mono text-body font-semibold text-heading">{s.kind}</span>
                <span className="text-small tabular-nums text-ink-3">
                  {study.taus_by_kind[s.kind] ?? 0} {text.taus}
                </span>
              </div>
              <p className="mt-1 text-small font-semibold text-ink-2">{s.where}</p>
              <p className="mt-2 text-small text-ink-2">{s.meaning}</p>
            </li>
          ))}
        </ul>
      </div>

      <div>
        <h4 className="text-body font-semibold text-heading">{text.scenariosTitle}</h4>
        <p className="mt-1 text-small text-ink-2">{text.scenariosHint}</p>
        <div className="mt-3 overflow-x-auto rounded-card border border-line">
          <table className="w-full min-w-[640px] text-left text-small" aria-label={text.scenariosTitle}>
            <thead className="bg-gray-25">
              <tr className="border-b border-line">
                <th scope="col" className={head}>{text.scenario}</th>
                <th scope="col" className={head}>{text.expected}</th>
                <th scope="col" className={head}>{text.used}</th>
              </tr>
            </thead>
            <tbody>
              {study.scenarios.map((s) => (
                <tr key={s.id} className="border-b border-line align-top last:border-0">
                  <th scope="row" className="px-4 py-3 font-normal">
                    <span className="block font-mono text-code text-ink-3">{s.id}</span>
                    <span className="text-ink">{s.title}</span>
                  </th>
                  <td className="px-4 py-3">
                    {s.changes.length === 0 ? (
                      <span className="text-ink-2">{text.control}</span>
                    ) : (
                      s.changes.map((c) => <ChangeText key={`${c.type}-${c.gateway}`} change={c} />)
                    )}
                  </td>
                  <td className="px-4 py-3">
                    <span className="flex flex-wrap gap-1.5">
                      <Tag>E1-S</Tag>
                      <Tag>E2-S</Tag>
                      {s.in_e3s && <Tag tone="info">E3-S</Tag>}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </Card>
  );
}
