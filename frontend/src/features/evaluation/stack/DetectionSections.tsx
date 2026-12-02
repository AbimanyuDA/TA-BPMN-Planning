import type { ReactNode } from "react";
import { Card } from "@/components/ui/Card";
import { E1S_LEVELS, type E1s, type E2s, type Prf } from "@/lib/api/stackEval";
import { cn } from "@/lib/cn";
import { CHANGE_LABEL, formatHits, formatRatio, MODE_LABEL, stackText } from "./stackText";

const head = "px-4 py-3 text-label font-semibold text-ink-2";
const num = "px-4 py-3 text-right tabular-nums";
const NONE: Prf = { tp: 0, fp: 0, fn: 0, precision: null, recall: null, f1: null };

/** Full and ablation side by side for every key the full method reports. */
function paired(full: Record<string, Prf>, generic: Record<string, Prf>): [string, Prf, Prf][] {
  return Object.entries(full).map(([key, score]) => [key, score, generic[key] ?? NONE]);
}

/** Found out of expected, with the recall under it; the full method in brand colour. */
function Hits({ score, full }: { score: Prf; full?: boolean }) {
  return (
    <td className={num}>
      <span className={cn("block", full ? "font-semibold text-heading" : "text-ink-2")}>{formatHits(score)}</span>
      <span className="block text-small text-ink-3">{formatRatio(score.recall)}</span>
    </td>
  );
}

function CompareTable({ label, first, rows }: { label: string; first: string; rows: [string, ReactNode, Prf, Prf][] }) {
  return (
    <div className="overflow-x-auto rounded-card border border-line">
      <table className="w-full min-w-[420px] text-left text-small" aria-label={label}>
        <thead className="bg-gray-25">
          <tr className="border-b border-line">
            <th scope="col" className={head}>{first}</th>
            <th scope="col" className={cn(head, "text-right")}>{MODE_LABEL.full}</th>
            <th scope="col" className={cn(head, "text-right")}>{MODE_LABEL.generic}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([key, name, full, generic]) => (
            <tr key={key} className="border-b border-line last:border-0">
              <th scope="row" className="px-4 py-3 font-normal text-ink">{name}</th>
              <Hits score={full} full />
              <Hits score={generic} />
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Reading({ children }: { children: ReactNode }) {
  return <p className="rounded-card border border-info-border bg-info-bg px-4 py-3 text-small text-ink-2">{children}</p>;
}

export function E1sSection({ e1s }: { e1s: E1s }) {
  const text = stackText.e1s;
  return (
    <Card title={<span id="e1s">{text.title}</span>} bodyClassName="flex flex-col gap-5">
      <p className="text-body text-ink-2">{text.how(e1s.models, e1s.taus)}</p>
      <div className="grid gap-5 lg:grid-cols-2">
        <CompareTable
          label={text.perStack}
          first={stackText.case.stack}
          rows={paired(e1s.per_stack.full, e1s.per_stack.generic).map(([k, full, generic]) => [k, <span className="font-mono font-semibold">{k}</span>, full, generic])}
        />
        <CompareTable
          label={text.perLevel}
          first={text.level}
          rows={E1S_LEVELS.map((level) => [level, text.levels[level] ?? level, e1s.levels.full[level], e1s.levels.generic[level]])}
        />
      </div>
      <Reading>{text.reading}</Reading>
    </Card>
  );
}

export function E2sSection({ e2s }: { e2s: E2s }) {
  const text = stackText.e2s;
  const changes = e2s.summary.full.tp + e2s.summary.full.fn;
  return (
    <Card title={<span id="e2s">{text.title}</span>} bodyClassName="flex flex-col gap-5">
      <p className="text-body text-ink-2">{text.how(e2s.scenarios.length, changes)}</p>
      <CompareTable
        label={text.perType}
        first={text.type}
        rows={paired(e2s.per_type.full, e2s.per_type.generic).map(([type, full, generic]) => [type, CHANGE_LABEL[type] ?? type, full, generic])}
      />
      <div className="overflow-x-auto rounded-card border border-line">
        <table className="w-full min-w-[640px] text-left text-small" aria-label={text.perScenario}>
          <thead className="bg-gray-25">
            <tr className="border-b border-line">
              <th scope="col" className={head}>{stackText.case.scenario}</th>
              <th scope="col" className={cn(head, "text-right")}>{text.expected}</th>
              <th scope="col" className={cn(head, "text-right")}>{text.fullFound}</th>
              <th scope="col" className={head}>{text.instead}</th>
            </tr>
          </thead>
          <tbody>
            {e2s.scenarios.map((s) => (
              <tr key={s.id} className="border-b border-line align-top last:border-0">
                <th scope="row" className="px-4 py-3 font-mono text-code font-normal text-ink">{s.id}</th>
                <td className={num}>{s.expected}</td>
                <td className={cn(num, "font-semibold", s.full_correct === s.expected && s.full_found === s.expected ? "text-success" : "text-error")}>
                  {s.full_correct}
                </td>
                <td className="px-4 py-3 text-ink-2">
                  {Object.entries(s.generic_reports)
                    .sort(([a], [b]) => a.localeCompare(b))
                    .map(([type, n]) => `${type} (${n})`)
                    .join(", ") || "–"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Reading>{text.reading}</Reading>
    </Card>
  );
}
