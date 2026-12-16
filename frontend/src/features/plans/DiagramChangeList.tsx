import type { PlanChange } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { ChangeTag } from "./DiagramInspector";
import { diagramText as text } from "./diagramText";
import { diagramSide, elementsOf, type DiagramIds, type Side } from "./planDiagram";

export interface ChangeTarget {
  side: Side;
  id: string;
}

/** Where a change is drawn: its first element on the side it belongs to, or on Before when the
 * plan has no After. Null when none of its elements is on either diagram. */
export function targetOf(change: PlanChange, ids: DiagramIds, hasAfter: boolean): ChangeTarget | null {
  const side: Side = diagramSide(change) === "before" || !hasAfter ? "before" : "after";
  const id = elementsOf(change).find((element) => ids[side].has(element));
  return id ? { side, id } : null;
}

interface DiagramChangeListProps {
  changes: PlanChange[];
  ids: DiagramIds;
  names: Record<Side, Map<string, string>>;
  hasAfter: boolean;
  selected: ChangeTarget | null;
  onShow: (target: ChangeTarget) => void;
}

const GRID = "grid gap-x-4 gap-y-1 md:grid-cols-[132px_minmax(0,180px)_minmax(0,1fr)]";

/** Every change of the plan as a row: its kind, the element it is about, and what changed. A row
 * selects its element on the canvas above. */
export function DiagramChangeList({ changes, ids, names, hasAfter, selected, onShow }: DiagramChangeListProps) {
  return (
    <section aria-labelledby="plan-diagram-all">
      <h3 id="plan-diagram-all" className="flex items-baseline gap-2 text-h4 text-heading">
        {text.all}
        <span className="text-small font-normal text-ink-3">{changes.length}</span>
      </h3>
      <div className="mt-3 overflow-hidden rounded-card border border-line">
        <div aria-hidden className={cn(GRID, "hidden border-b border-line bg-gray-25 px-4 py-2 text-label text-ink-2 md:grid")}>
          <span>{text.columns.kind}</span>
          <span>{text.columns.element}</span>
          <span>{text.columns.what}</span>
        </div>
        <ul aria-label={text.all} className="divide-y divide-line">
          {changes.map((change) => {
            const target = targetOf(change, ids, hasAfter);
            const active = target !== null && selected?.id === target.id && selected.side === target.side;
            const name = target ? names[target.side].get(target.id) : undefined;
            return (
              <li key={change.id}>
                <button
                  type="button"
                  onClick={() => target && onShow(target)}
                  disabled={!target}
                  aria-pressed={active}
                  className={cn(
                    GRID,
                    "w-full border-l-[3px] px-4 py-3 text-left text-small transition-colors focus-visible:-outline-offset-2",
                    active ? "border-brand bg-selected" : "border-transparent hover:bg-gray-25",
                    !target && "cursor-default hover:bg-transparent",
                  )}
                >
                  <span>
                    <ChangeTag change={change} />
                  </span>
                  <span className="min-w-0">
                    {target ? (
                      <>
                        <span className="block truncate font-semibold text-ink">{name || target.id}</span>
                        {name && <span className="block truncate font-mono text-label font-normal text-ink-3">{target.id}</span>}
                      </>
                    ) : (
                      <span className="text-ink-3">{text.noElement}</span>
                    )}
                  </span>
                  <span className="text-ink">{change.summary}</span>
                </button>
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}
