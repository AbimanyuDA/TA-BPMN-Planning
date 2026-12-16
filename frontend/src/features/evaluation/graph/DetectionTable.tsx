import { Card } from "@/components/ui/Card";
import { Tag } from "@/components/ui/Tag";
import type { GraphComparison } from "@/lib/api/graphCompare";
import { cn } from "@/lib/cn";
import { formatHits } from "../stack/stackText";
import { formatCount, graphText, REPRESENTATION_LABEL } from "./graphText";

const text = graphText.detection;
const head = "px-4 py-3 text-label font-semibold text-ink-2";
const num = "px-4 py-3 text-right tabular-nums";

/** The stack changes each way of reading the BPMN states, before and after the ids change. */
export function DetectionTable({ detection }: { detection: GraphComparison["detection"] }) {
  return (
    <Card title={text.title} bodyClassName="flex flex-col gap-4">
      <p className="text-body text-ink-2">{text.how(detection.scenarios, detection.changes)}</p>
      <div className="overflow-x-auto rounded-card border border-line">
        <table className="w-full min-w-[760px] text-left text-small" aria-label={text.table}>
          <thead className="bg-gray-25">
            <tr className="border-b border-line">
              <th scope="col" className={head}>{text.representation}</th>
              <th scope="col" className={cn(head, "text-right")}>{text.found}</th>
              <th scope="col" className={cn(head, "text-right")}>{text.items}</th>
              <th scope="col" className={cn(head, "text-right")}>{text.newIds}</th>
              <th scope="col" className={cn(head, "text-right")}>{text.itemsNewIds}</th>
            </tr>
          </thead>
          <tbody>
            {detection.representations.map((r) => (
              <tr key={r.name} className={cn("border-b border-line last:border-0", r.score.tp > 0 && "bg-info-bg")}>
                <th scope="row" className="px-4 py-3 font-semibold text-ink">
                  <span className="flex flex-wrap items-center gap-2">
                    {REPRESENTATION_LABEL[r.name] ?? r.name}
                    <Tag tone={r.graph ? "info" : "neutral"}>{r.graph ? graphText.withGraph : graphText.withoutGraph}</Tag>
                  </span>
                </th>
                <td className={cn(num, "font-semibold text-ink")}>{formatHits(r.score)}</td>
                <td className={cn(num, "text-ink-2")}>{formatCount(r.items)}</td>
                <td className={cn(num, "font-semibold text-ink")}>
                  {formatHits(r.score_new_ids)}
                  {r.score_new_ids.fp > 0 && <span className="block font-normal text-ink-3">{text.falseFinds(r.score_new_ids.fp)}</span>}
                </td>
                <td className={cn(num, "text-ink-2")}>{formatCount(r.items_new_ids)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-small text-ink-3">{text.note}</p>
    </Card>
  );
}
