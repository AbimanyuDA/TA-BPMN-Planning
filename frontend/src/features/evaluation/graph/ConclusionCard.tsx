import type { ReactNode } from "react";
import { Card } from "@/components/ui/Card";
import { Tag, type TagTone } from "@/components/ui/Tag";
import type { GraphComparison } from "@/lib/api/graphCompare";
import { formatP, formatRatio } from "../stack/stackText";
import { conclude, type PlanResult, type Verdict } from "./conclusion";
import { formatCount, formatTimes, graphText } from "./graphText";

const text = graphText.conclusion;
const TONE: Record<Verdict, TagTone> = { better: "success", higher: "info", equal: "neutral", lower: "warning", worse: "error" };

function Finding({ title, tag, tone, children }: { title: string; tag: string; tone: TagTone; children: ReactNode }) {
  return (
    <li className="grid gap-x-6 gap-y-2 py-4 first:pt-0 last:pb-0 md:grid-cols-[220px_minmax(0,1fr)]">
      <div className="flex flex-col items-start gap-2">
        <h4 className="text-body font-semibold text-heading">{title}</h4>
        <Tag tone={tone}>{tag}</Tag>
      </div>
      <div className="flex flex-col gap-1 text-body text-ink">{children}</div>
    </li>
  );
}

const f1Line = (r: PlanResult) => text.f1(formatRatio(r.full), formatRatio(r.text), formatP(r.p));

/** The answer first, for a reader who will not go through the tables. */
export function ConclusionCard({ comparison }: { comparison: GraphComparison }) {
  const { reading, main, earlier } = conclude(comparison);
  const readsBetter = reading !== null && reading.graphFound > reading.textFound;
  return (
    <Card title={text.title} bodyClassName="flex flex-col gap-5">
      {readsBetter && <p className="text-h4 text-heading">{main ? text.summary[main.verdict] : text.noPlans}</p>}
      <ul className="flex flex-col divide-y divide-line border-t border-line pt-4">
        {reading && (
          <Finding title={text.reading} tag={readsBetter ? text.readsBetter : text.readsSame} tone={readsBetter ? "success" : "neutral"}>
            <p>{text.found(reading.graphFound, reading.textFound, reading.changes)}</p>
            <p className="text-ink-2">{text.items(formatCount(reading.graphItems), formatCount(reading.textItems))}</p>
          </Finding>
        )}
        {main && (
          <Finding title={text.quality} tag={text.verdict[main.verdict]} tone={TONE[main.verdict]}>
            <p>{f1Line(main)}</p>
            <p className="text-ink-2">{text.basis(main.iteration, main.plans)}</p>
            {earlier.map((r) => (
              <p key={`${r.iteration}-${r.part}`} className="text-ink-2">
                {text.earlier(r.iteration, r.part, f1Line(r), text.verdict[r.verdict])}
              </p>
            ))}
          </Finding>
        )}
        {main && main.tokenRatio !== null && main.timeRatio !== null && (
          <Finding title={text.cost} tag={main.tokenRatio > 1 ? text.dearer : text.cheaper} tone={main.tokenRatio > 1 ? "warning" : "success"}>
            <p>{text.ratio(formatTimes(main.tokenRatio), formatTimes(main.timeRatio))}</p>
          </Finding>
        )}
      </ul>
      <p className="text-small text-ink-3">{text.rule}</p>
    </Card>
  );
}
