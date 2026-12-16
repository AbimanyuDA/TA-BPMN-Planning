import { X } from "lucide-react";
import { Icon } from "@/components/ui/Icon";
import { Tag, type TagTone } from "@/components/ui/Tag";
import type { Plan, PlanChange } from "@/lib/api/types";
import { t } from "@/messages/en";
import { diagramText as text } from "./diagramText";
import { changesAt, diagramSide, stepsServing, type DiagramIds, type Side } from "./planDiagram";
import { StepLink } from "./StepLink";

const ADDING = new Set(["ACTIVITY_ADDED", "INSERT_TASK", "ADD_DECISION", "ADD_BRANCH"]);

export function toneOf(change: PlanChange): TagTone {
  if (change.type.startsWith("STACK_")) return "tau";
  if (diagramSide(change) === "before") return "error";
  return ADDING.has(change.type) ? "success" : "warning";
}

export function ChangeTag({ change }: { change: PlanChange }) {
  return (
    <Tag tone={toneOf(change)} className="shrink-0 whitespace-nowrap">
      {t.changeTypes[change.type] ?? change.type}
    </Tag>
  );
}

interface DiagramInspectorProps {
  plan: Plan;
  side: Side;
  id: string | null;
  name: string | undefined;
  ids: DiagramIds;
  onClear: () => void;
}

/** The strip under the canvas: what the selected element is, what changed there and which steps
 * handle it. Part of the viewer frame, so it reads as a property of the diagram. */
export function DiagramInspector({ plan, side, id, name, ids, onClear }: DiagramInspectorProps) {
  if (!id) return <p className="border-t border-line px-4 py-3 text-small text-ink-2">{text.pick}</p>;

  const changes = changesAt(plan.changes, side, id, ids);
  const steps = stepsServing(
    plan.steps,
    changes.map((c) => c.id),
  );
  const title = name || text.unnamed;
  return (
    <section aria-label={title} className="max-h-72 overflow-y-auto border-t border-line px-4 py-4">
      <header className="flex items-start justify-between gap-3">
        <h3 className="text-h4 text-heading">
          {title} <span className="ml-1 font-mono text-code font-normal text-ink-3">{id}</span>
        </h3>
        <button
          type="button"
          onClick={onClear}
          aria-label={text.clear}
          title={text.clear}
          className="grid size-8 shrink-0 place-items-center rounded-control text-ink-2 hover:bg-gray-50 hover:text-ink"
        >
          <Icon icon={X} size={18} />
        </button>
      </header>
      {changes.length === 0 ? (
        <p className="mt-1 text-small text-ink-2">{text.nothingHere}</p>
      ) : (
        <div className="mt-3 grid gap-x-8 gap-y-4 md:grid-cols-2">
          <div>
            <h4 className="text-label text-ink-2">{text.changesHere}</h4>
            <ul className="mt-2 flex flex-col gap-2 text-small">
              {changes.map((change) => (
                <li key={change.id} className="flex items-start gap-2">
                  <ChangeTag change={change} />
                  <span className="text-ink">{change.summary}</span>
                </li>
              ))}
            </ul>
          </div>
          <div>
            <h4 className="text-label text-ink-2">{text.steps}</h4>
            {steps.length === 0 ? (
              <p className="mt-2 text-small text-ink-2">{text.noSteps}</p>
            ) : (
              <ul className="mt-2 flex flex-col gap-2">
                {steps.map((step) => (
                  <StepLink key={step.id} step={step} />
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
