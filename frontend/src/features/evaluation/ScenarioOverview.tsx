import { Card } from "@/components/ui/Card";
import type { LayerRecall, Recall, ReportScenario } from "@/lib/api/evaluation";
import { evalText, formatPercent } from "./text";

const text = evalText.overview;

/** Covered, partly covered and missed points as one bar; the counts are in its label. */
export function SpreadBar({ coverage }: { coverage: Recall }) {
  const { points, covered, partial, missed } = coverage;
  const width = (n: number) => `${points ? (100 * n) / points : 0}%`;
  return (
    <div
      role="img"
      aria-label={text.spreadLabel(covered, partial, missed)}
      className="flex h-2.5 w-full min-w-24 overflow-hidden rounded-pill bg-gray-50"
    >
      <span className="bg-success" style={{ width: width(covered) }} />
      <span className="bg-token" style={{ width: width(partial) }} />
      <span className="bg-error/70" style={{ width: width(missed) }} />
    </div>
  );
}

const cell = "px-3 py-4 text-right tabular-nums";

export function ScenarioOverview({ scenarios }: { scenarios: ReportScenario[] }) {
  return (
    <Card title={text.title} bodyClassName="p-0">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[720px] text-left text-body">
          <thead>
            <tr className="border-b border-line text-label text-ink-2">
              <th scope="col" className="px-6 py-3 font-semibold">{text.scenario}</th>
              <th scope="col" className="w-[22%] px-3 py-3 font-semibold">{text.spread}</th>
              <th scope="col" className="px-3 py-3 text-right font-semibold">{text.recall}</th>
              <th scope="col" className="px-3 py-3 text-right font-semibold">{text.recallStrict}</th>
              <th scope="col" className="px-3 py-3 text-right font-semibold">{text.precision}</th>
              <th scope="col" className="px-3 py-3 text-right font-semibold">{text.f1}</th>
              <th scope="col" className="px-6 py-3 text-right font-semibold">{text.core}</th>
            </tr>
          </thead>
          <tbody>
            {scenarios.map((s) => (
              <tr key={s.id} className="border-b border-line last:border-0">
                <th scope="row" className="px-6 py-4 font-normal">
                  <a href={`#skenario-${s.id}`} className="font-semibold text-link hover:underline">
                    {s.id} · {s.process}
                  </a>
                  <span className="block text-small text-ink-3">{text.points(s.scores.points)}</span>
                </th>
                <td className="px-3 py-4">
                  <SpreadBar coverage={s.scores} />
                  <span className="mt-1.5 block text-small text-ink-3">
                    {s.scores.covered} · {s.scores.partial} · {s.scores.missed}
                  </span>
                </td>
                <td className={`${cell} font-semibold text-ink`}>{formatPercent(s.scores.recall_lenient)}</td>
                <td className={`${cell} text-ink-2`}>{formatPercent(s.scores.recall_strict)}</td>
                <td className={`${cell} text-ink-2`}>
                  {formatPercent(s.scores.precision)}
                  <span className="block text-small text-ink-3">
                    {s.scores.correct_steps}/{s.scores.steps}
                  </span>
                </td>
                <td className={`${cell} font-semibold text-ink`}>{formatPercent(s.scores.f1_lenient)}</td>
                <td className="px-6 py-4 text-right tabular-nums text-ink-2">{formatPercent(s.core.recall_lenient)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

/** One row per layer, weakest visible at a glance. */
export function LayerRecallCard({ layers }: { layers: LayerRecall[] }) {
  const t = evalText.layers;
  return (
    <Card title={t.title}>
      <p className="mb-4 text-small text-ink-2">{t.hint}</p>
      <ul className="flex flex-col gap-3">
        {layers.map((l) => (
          <li key={l.layer} className="grid grid-cols-[72px_minmax(0,1fr)_64px] items-center gap-3 sm:grid-cols-[88px_minmax(0,1fr)_120px]">
            <span className="font-mono text-code font-semibold text-ink">{l.layer}</span>
            <SpreadBar coverage={l} />
            <span className="text-right text-small tabular-nums">
              <span className="font-semibold text-ink">{formatPercent(l.recall_lenient)}</span>
              <span className="hidden text-ink-3 sm:inline"> · {t.points(l.points)}</span>
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}
