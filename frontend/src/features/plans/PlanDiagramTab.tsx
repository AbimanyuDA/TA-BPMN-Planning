import { Maximize2, Minimize2, ZoomIn, ZoomOut, type LucideIcon } from "lucide-react";
import { type RefObject, useEffect, useMemo, useRef, useState } from "react";
import { Alert } from "@/components/ui/Alert";
import { Icon } from "@/components/ui/Icon";
import { SegmentedTabs } from "@/components/ui/SegmentedTabs";
import { BpmnCanvas, type BpmnCanvasHandle } from "@/features/processes/BpmnCanvas";
import { mergeMarkers, tauMarkers } from "@/features/tau/tauMarkers";
import { useStacks } from "@/features/tau/useStacks";
import { errorMessage } from "@/lib/api/errors";
import { usePlanBpmn } from "@/lib/api/planQueries";
import type { Plan } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { formatDateTime } from "@/lib/format";
import { DiagramChangeList, type ChangeTarget } from "./DiagramChangeList";
import { DiagramInspector } from "./DiagramInspector";
import { diagramText as text } from "./diagramText";
import { bpmnNames, legendCounts, planMarkers, type Side } from "./planDiagram";

const SWATCH = {
  added: "border-success bg-success-bg",
  changed: "border-warning bg-warning-bg",
  removed: "border-error bg-error-bg",
  tau: "border-tau bg-tau-bg",
} as const;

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

function ToolButton({ icon, label, onClick }: { icon: LucideIcon; label: string; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      className="grid size-8 place-items-center rounded-control text-ink-2 transition-colors hover:bg-gray-50 hover:text-ink active:bg-line"
    >
      <Icon icon={icon} size={18} />
    </button>
  );
}

/** Tracks whether `element` is the browser's full-screen element; fullscreenchange fires on exit
 * by Esc too, so the button label stays true. */
function useFullScreen(element: RefObject<HTMLElement | null>, onChange: () => void) {
  const [active, setActive] = useState(false);
  const onChangeRef = useRef(onChange);
  useEffect(() => {
    onChangeRef.current = onChange;
  });
  useEffect(() => {
    const sync = () => {
      setActive(document.fullscreenElement === element.current);
      // The canvas has its new size only after layout.
      requestAnimationFrame(() => onChangeRef.current());
    };
    document.addEventListener("fullscreenchange", sync);
    return () => document.removeEventListener("fullscreenchange", sync);
  }, [element]);
  const supported = typeof document !== "undefined" && document.fullscreenEnabled === true;
  function toggle() {
    if (document.fullscreenElement) void document.exitFullscreen();
    else void element.current?.requestFullscreen();
  }
  return { active, supported, toggle };
}

function Diagram({ plan, before, after }: { plan: Plan; before: string | null; after: string | null }) {
  const [side, setSide] = useState<Side>(after ? "after" : "before");
  const [selected, setSelected] = useState<string | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [zoom, setZoom] = useState<number | null>(null);
  const canvas = useRef<BpmnCanvasHandle>(null);
  const frame = useRef<HTMLElement>(null);
  const full = useFullScreen(frame, () => canvas.current?.fit());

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

  function show(target: ChangeTarget) {
    setSelected(target.id);
    if (target.side === side) canvas.current?.focus(target.id);
    else {
      setSide(target.side);
      setPending(target.id); // focused once the other diagram is drawn
    }
  }

  const legend = [
    side === "after" && { key: "added", label: text.legend.added, count: counts.added },
    { key: "changed", label: text.legend.changed, count: counts.changed },
    side === "before" && { key: "removed", label: text.legend.removed, count: counts.removed },
    stackCount > 0 && { key: "tau", label: text.legend.tau, count: stackCount },
  ].filter((item): item is { key: keyof typeof SWATCH; label: string; count: number } => Boolean(item));

  // The selected element as a change target, so its row in the list below is marked too.
  const current: ChangeTarget | null = selected ? { side, id: selected } : null;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-3">
        <p className="max-w-prose text-small text-ink-2">{text.saved(formatDateTime(plan.created_at))}</p>
        {!after && <Alert tone="info" title={text.afterMissing} />}

        <section
          ref={frame}
          aria-label={text.viewer}
          className={cn(
            "flex flex-col overflow-hidden border border-line-strong bg-white",
            full.active ? "h-screen rounded-none" : "rounded-card",
          )}
        >
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-line px-3 py-2">
            {after && before && (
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
            )}
            <ul aria-label={text.legendLabel} className="flex flex-wrap items-center gap-x-4 gap-y-1 text-small text-ink-2">
              {legend.map((item) => (
                <li key={item.key} className="flex items-center gap-1.5">
                  <span aria-hidden className={cn("size-3 rounded-[3px] border-2", SWATCH[item.key])} />
                  {`${item.label} · ${item.count}`}
                </li>
              ))}
              {side === "after" && removed > 0 && <li className="text-ink-3">{text.removedOnBefore(removed)}</li>}
            </ul>
            <div role="group" aria-label={text.tools.label} className="ml-auto flex items-center gap-0.5">
              <ToolButton icon={ZoomOut} label={text.tools.zoomOut} onClick={() => canvas.current?.zoomOut()} />
              <output aria-label={text.tools.level} className="w-12 text-center text-small tabular-nums text-ink-2">
                {zoom === null ? "–" : `${Math.round(zoom * 100)}%`}
              </output>
              <ToolButton icon={ZoomIn} label={text.tools.zoomIn} onClick={() => canvas.current?.zoomIn()} />
              <button
                type="button"
                onClick={() => canvas.current?.fit()}
                aria-label={text.tools.fit}
                title={text.tools.fit}
                className="ml-1 h-8 rounded-control px-2.5 text-small font-semibold text-link transition-colors hover:bg-gray-50 hover:text-link-hover"
              >
                {text.tools.fitShort}
              </button>
              {full.supported && (
                <>
                  <span aria-hidden className="mx-1 h-5 w-px bg-line" />
                  <ToolButton
                    icon={full.active ? Minimize2 : Maximize2}
                    label={full.active ? text.tools.exitFullScreen : text.tools.fullScreen}
                    onClick={full.toggle}
                  />
                </>
              )}
            </div>
          </div>

          <div className={cn("relative bg-gray-25", full.active ? "min-h-0 flex-1" : "h-[clamp(420px,62vh,640px)]")}>
            {xml && (
              <BpmnCanvas
                key={side}
                ref={canvas}
                xml={xml}
                mode="view"
                fit="whole"
                onZoom={setZoom}
                markers={markers}
                badges={tau.badges}
                onElementClick={setSelected}
                onReady={() => {
                  if (pending) canvas.current?.focus(pending);
                  setPending(null);
                }}
                label={text.canvas[side]}
                className="min-h-0 bg-transparent"
              />
            )}
          </div>

          <DiagramInspector
            plan={plan}
            side={side}
            id={selected}
            name={selected ? names[side].get(selected) : undefined}
            ids={ids}
            onClear={() => setSelected(null)}
          />
        </section>
      </div>

      <DiagramChangeList
        changes={plan.changes}
        ids={ids}
        names={names}
        hasAfter={Boolean(after)}
        selected={current}
        onShow={show}
      />
    </div>
  );
}
