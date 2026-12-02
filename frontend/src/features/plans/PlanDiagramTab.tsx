import { MousePointerClick } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { Alert } from "@/components/ui/Alert";
import { Icon } from "@/components/ui/Icon";
import { SegmentedTabs } from "@/components/ui/SegmentedTabs";
import { Tag, type TagTone } from "@/components/ui/Tag";
import { BpmnCanvas, type BpmnCanvasHandle } from "@/features/processes/BpmnCanvas";
import { mergeMarkers, tauMarkers } from "@/features/tau/tauMarkers";
import { useStacks } from "@/features/tau/useStacks";
import { errorMessage } from "@/lib/api/errors";
import { usePlanBpmn } from "@/lib/api/planQueries";
import type { Plan, PlanChange } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { t } from "@/messages/en";
import { diagramText as text } from "./diagramText";
import { bpmnNames, changesAt, diagramSide, elementsOf, legendCounts, planMarkers, stepsServing, type Side } from "./planDiagram";
import { StepLink } from "./StepLink";

const ADDING = new Set(["ACTIVITY_ADDED", "INSERT_TASK", "ADD_DECISION", "ADD_BRANCH"]);

function toneOf(change: PlanChange): TagTone {
  if (change.type.startsWith("STACK_")) return "tau";
  if (diagramSide(change) === "before") return "error";
  return ADDING.has(change.type) ? "success" : "warning";
}

const SWATCH = {
  added: "border-success bg-success-bg",
  changed: "border-warning bg-warning-bg",
  removed: "border-error bg-error-bg",
  tau: "border-tau bg-tau-bg",
} as const;

function ChangeLine({ change }: { change: PlanChange }) {
  return (
    <>
      <Tag tone={toneOf(change)}>{t.changeTypes[change.type] ?? change.type}</Tag>{" "}
      <span className="text-ink">{change.summary}</span>
    </>
  );
}

export function PlanDiagramTab({ plan }: { plan: Plan }) {
  const bpmn = usePlanBpmn(plan.id);
  if (bpmn.isPending) return <p className="text-small text-ink-2">{text.loading}</p>;
  if (bpmn.isError) {
    return (
      <Alert tone="error" title={text.failed}>
        {errorMessage(bpmn.error)}
      </Alert>
    );
  }
  const { before, after } = bpmn.data;
  if (!before && !after) return <Alert tone="info" title={text.notKept} />;
  return <Diagram plan={plan} before={before} after={after} />;
}

function Diagram({ plan, before, after }: { plan: Plan; before: string | null; after: string | null }) {
  const [side, setSide] = useState<Side>(after ? "after" : "before");
  const [selected, setSelected] = useState<string | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const canvas = useRef<BpmnCanvasHandle>(null);

  const names = useMemo(
    () => ({ before: bpmnNames(before ?? ""), after: bpmnNames(after ?? "") }),
    [before, after],
  );
  const ids = useMemo(
    () => ({ before: new Set(names.before.keys()), after: new Set(names.after.keys()) }),
    [names],
  );
  const marks = useMemo(() => planMarkers(plan.changes, ids), [plan.changes, ids]);
  const xml = side === "after" ? after : before;
  const stacks = useStacks(plan.process_id, xml);
  const tau = useMemo(() => tauMarkers(stacks.overview, null), [stacks.overview]);
  const markers = useMemo(() => {
    const coloured = mergeMarkers(tau.markers, marks[side]);
    return selected ? mergeMarkers(coloured, { [selected]: ["selected"] }) : coloured;
  }, [tau.markers, marks, side, selected]);

  const counts = legendCounts(marks[side]);
  const removed = legendCounts(marks.before).removed;
  const stackCount = stacks.overview?.stacks.length ?? 0;

  function pickSide(next: Side) {
    setSide(next);
    if (selected && !ids[next].has(selected)) setSelected(null);
  }

  function show(change: PlanChange) {
    const target: Side = diagramSide(change) === "before" || !after ? "before" : "after";
    const id = elementsOf(change).find((element) => ids[target].has(element));
    if (!id) return;
    setSelected(id);
    if (target === side) canvas.current?.focus(id);
    else {
      setSide(target);
      setPending(id); // focused once the other diagram is drawn
    }
  }

  const legend = [
    side === "after" && { key: "added", label: text.legend.added, count: counts.added },
    { key: "changed", label: text.legend.changed, count: counts.changed },
    side === "before" && { key: "removed", label: text.legend.removed, count: counts.removed },
    stackCount > 0 && { key: "tau", label: text.legend.tau, count: stackCount },
  ].filter((item): item is { key: keyof typeof SWATCH; label: string; count: number } => Boolean(item));

  return (
    <div className="flex flex-col gap-4">
      <p className="max-w-prose text-small text-ink-2">{text.intro}</p>
      {!after && <Alert tone="info" title={text.afterMissing} />}

      <div className="flex flex-wrap items-center justify-between gap-3">
        {after && before ? (
          <SegmentedTabs
            tabs={[
              { value: "after", label: text.views.after },
              { value: "before", label: text.views.before },
            ]}
            value={side}
            onChange={pickSide}
            label={text.viewsLabel}
            idPrefix="plan-diagram"
          />
        ) : (
          <span />
        )}
        <ul aria-label={text.legendLabel} className="flex flex-wrap items-center gap-x-4 gap-y-1 text-small text-ink-2">
          {legend.map((item) => (
            <li key={item.key} className="flex items-center gap-1.5">
              <span aria-hidden className={cn("size-3 rounded-[3px] border-2", SWATCH[item.key])} />
              {`${item.label} · ${item.count}`}
            </li>
          ))}
        </ul>
      </div>
      {side === "after" && removed > 0 && <p className="-mt-2 text-small text-ink-2">{text.removedOnBefore(removed)}</p>}

      <div className="relative h-[520px] overflow-hidden rounded-card border border-line bg-white">
        {xml && (
          <BpmnCanvas
            key={side}
            ref={canvas}
            xml={xml}
            mode="view"
            markers={markers}
            badges={tau.badges}
            onElementClick={setSelected}
            onReady={() => {
              if (pending) canvas.current?.focus(pending);
              setPending(null);
            }}
            label={text.canvas[side]}
          />
        )}
      </div>

      <Selected plan={plan} side={side} id={selected} name={selected ? names[side].get(selected) : undefined} ids={ids} />

      <section aria-labelledby="plan-diagram-all" className="rounded-card border border-line bg-white p-5">
        <h3 id="plan-diagram-all" className="text-body font-semibold text-heading">
          {text.all}
        </h3>
        <ul className="mt-3 flex flex-col gap-1">
          {plan.changes.map((change) => {
            const drawn = elementsOf(change).some((id) => ids.before.has(id) || ids.after.has(id));
            return (
              <li key={change.id}>
                <button
                  type="button"
                  onClick={() => show(change)}
                  disabled={!drawn}
                  className="w-full rounded-control px-2 py-1.5 text-left text-small hover:bg-gray-25 focus-visible:outline-2 focus-visible:outline-link disabled:cursor-default disabled:hover:bg-transparent"
                >
                  <ChangeLine change={change} />
                  {!drawn && <span className="text-ink-3"> · {text.noElement}</span>}
                </button>
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
}

interface SelectedProps {
  plan: Plan;
  side: Side;
  id: string | null;
  name: string | undefined;
  ids: { before: Set<string>; after: Set<string> };
}

function Selected({ plan, side, id, name, ids }: SelectedProps) {
  if (!id) {
    return (
      <p className="flex items-center gap-2 rounded-card border border-dashed border-line-strong px-4 py-3 text-small text-ink-2">
        <Icon icon={MousePointerClick} size={16} />
        {text.pick}
      </p>
    );
  }
  const changes = changesAt(plan.changes, side, id, ids);
  const steps = stepsServing(
    plan.steps,
    changes.map((c) => c.id),
  );
  const title = name || text.unnamed;
  return (
    <section aria-label={title} className="rounded-card border border-line bg-white p-5">
      <h3 className="text-body font-semibold text-heading">
        {title} <span className="font-mono text-code font-normal text-ink-3">{id}</span>
      </h3>
      {changes.length === 0 ? (
        <p className="mt-2 text-small text-ink-2">{text.nothingHere}</p>
      ) : (
        <div className="mt-3 grid gap-5 md:grid-cols-2">
          <div>
            <h4 className="text-label font-semibold text-ink-2">{text.changesHere}</h4>
            <ul className="mt-2 flex flex-col gap-2 text-small">
              {changes.map((change) => (
                <li key={change.id}>
                  <ChangeLine change={change} />
                </li>
              ))}
            </ul>
          </div>
          <div>
            <h4 className="text-label font-semibold text-ink-2">{text.steps}</h4>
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
