import "bpmn-js/dist/assets/diagram-js.css";
import "bpmn-js/dist/assets/bpmn-js.css";
import "bpmn-js/dist/assets/bpmn-font/css/bpmn-embedded.css";
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import type BaseViewer from "bpmn-js/lib/BaseViewer";
import { cn } from "@/lib/cn";

export type MarkerKind = "added" | "changed" | "removed" | "review" | "mapped" | "partial" | "unmapped" | "selected" | "tau";

export interface BpmnCanvasHandle {
  focus: (elementId: string) => void;
  zoomIn: () => void;
  zoomOut: () => void;
  /** Fits the diagram again, as on load; also after the canvas itself changed size. */
  fit: () => void;
}

/** How a diagram is placed after import: "readable" keeps labels legible and lets wide processes
 * scroll (the editor); "whole" shows the full process, for a viewer with zoom buttons. */
export type CanvasFit = "readable" | "whole";

interface BpmnCanvasProps {
  xml: string;
  mode: "edit" | "view";
  markers?: Record<string, MarkerKind[]>;
  /** Short labels drawn next to elements, keyed by element id: the τ on their flows. */
  badges?: Record<string, string>;
  onChange?: (xml: string) => void;
  /** Called after a successful import with bpmn-js's own export, the reference for "unchanged". */
  onReady?: (xml: string) => void;
  onError?: (message: string | null) => void;
  /** View mode: called with the BPMN id of a clicked shape. */
  onElementClick?: (elementId: string) => void;
  fit?: CanvasFit;
  /** Called with the zoom level (1 = 100 %) whenever the view moves or zooms. */
  onZoom?: (scale: number) => void;
  label: string;
  className?: string;
}

interface Box {
  x: number;
  y: number;
  width: number;
  height: number;
}
interface Viewbox extends Box {
  scale: number;
  inner: Box;
  outer: Box;
}
interface Canvas {
  zoom: (level?: string | number) => number;
  viewbox: (box?: Box) => Viewbox;
  addMarker: (element: unknown, marker: string) => void;
  removeMarker: (element: unknown, marker: string) => void;
  scrollToElement: (element: unknown) => void;
  resized: () => void;
}
interface ElementRegistry {
  get: (id: string) => unknown;
}
interface Overlays {
  add: (
    element: unknown,
    type: string,
    overlay: { position: { top?: number; left?: number }; html: HTMLElement; scale?: { min?: number; max?: number } },
  ) => string;
  remove: (filter: { type: string }) => void;
}

const BADGE_OVERLAY = "cp-badge";
const NO_BADGES: Record<string, string> = {};

function badgeElement(text: string): HTMLElement {
  const badge = document.createElement("span");
  badge.className = "cp-tau-badge";
  badge.textContent = text;
  return badge;
}

// Below this scale task labels become unreadable; wide processes are scrolled instead.
const MIN_READABLE_SCALE = 0.6;
// Width of the modeler's palette, kept clear so no shape starts underneath it.
const PALETTE_CLEARANCE = 120;

function fitReadable(canvas: Canvas, editing: boolean) {
  canvas.zoom("fit-viewport");
  const view = canvas.viewbox();
  const scale = Math.max(Math.min(view.scale, 1), MIN_READABLE_SCALE);
  const left = editing ? PALETTE_CLEARANCE / scale : 24 / scale;
  canvas.viewbox({
    x: view.inner.x - left,
    y: view.inner.y - 24 / scale,
    width: view.outer.width / scale,
    height: view.outer.height / scale,
  });
}

// Margin around the whole diagram, in screen pixels.
const WHOLE_PADDING = 32;
const ZOOM_STEP = 1.2;
const ZOOM_LIMITS = { min: 0.2, max: 4 };

function fitWhole(canvas: Canvas) {
  canvas.resized();
  const { inner, outer } = canvas.viewbox();
  if (inner.width === 0 || inner.height === 0 || outer.width === 0) return;
  // outer is the container in screen pixels, inner the diagram in diagram units.
  const scale = Math.min(
    (outer.width - 2 * WHOLE_PADDING) / inner.width,
    (outer.height - 2 * WHOLE_PADDING) / inner.height,
    1,
  );
  const width = outer.width / scale;
  const height = outer.height / scale;
  canvas.viewbox({
    x: inner.x - (width - inner.width) / 2,
    y: inner.y - (height - inner.height) / 2,
    width,
    height,
  });
}

function zoomBy(canvas: Canvas, factor: number) {
  const level = canvas.zoom() * factor;
  canvas.zoom(Math.min(Math.max(level, ZOOM_LIMITS.min), ZOOM_LIMITS.max));
}

const MARKER_CLASS: Record<MarkerKind, string> = {
  added: "cp-added",
  changed: "cp-changed",
  removed: "cp-removed",
  review: "cp-review",
  mapped: "cp-mapped",
  partial: "cp-partial",
  unmapped: "cp-unmapped",
  selected: "cp-selected",
  tau: "cp-tau",
};

/**
 * The only component that touches bpmn-js. The diagram is imported once per `xml` value; edits flow
 * out through `onChange` with the exported XML.
 */
export const BpmnCanvas = forwardRef<BpmnCanvasHandle, BpmnCanvasProps>(function BpmnCanvas(
  { xml, mode, markers = {}, badges = NO_BADGES, onChange, onReady, onError, onElementClick, fit = "readable", onZoom, label, className },
  ref,
) {
  const container = useRef<HTMLDivElement>(null);
  const instance = useRef<BaseViewer | null>(null);
  const applied = useRef<Record<string, MarkerKind[]>>({});
  const [ready, setReady] = useState(0);
  const onChangeRef = useRef(onChange);
  const onErrorRef = useRef(onError);
  const onReadyRef = useRef(onReady);
  const onClickRef = useRef(onElementClick);
  const onZoomRef = useRef(onZoom);
  useEffect(() => {
    onZoomRef.current = onZoom;
    onChangeRef.current = onChange;
    onErrorRef.current = onError;
    onReadyRef.current = onReady;
    onClickRef.current = onElementClick;
  });

  useEffect(() => {
    let cancelled = false;
    let viewer: BaseViewer | null = null;

    async function load() {
      const Viewer =
        mode === "edit"
          ? (await import("bpmn-js/lib/Modeler")).default
          : (await import("bpmn-js/lib/NavigatedViewer")).default;
      if (cancelled || !container.current) return;
      viewer = new Viewer({ container: container.current });
      instance.current = viewer;
      viewer.on("canvas.viewbox.changed", (event: { viewbox: Viewbox }) => onZoomRef.current?.(event.viewbox.scale));
      try {
        await viewer.importXML(xml);
        if (cancelled) return;
        const canvas = viewer.get<Canvas>("canvas");
        if (fit === "whole") fitWhole(canvas);
        else fitReadable(canvas, mode === "edit");
        applied.current = {};
        setReady((n) => n + 1);
        onErrorRef.current?.(null);
        const exported = await viewer.saveXML({ format: true });
        if (!cancelled && exported.xml) onReadyRef.current?.(exported.xml);
      } catch (error) {
        // A viewer destroyed mid-import (tab switch, unmount) is not an import failure.
        if (!cancelled) onErrorRef.current?.(error instanceof Error ? error.message : String(error));
        return;
      }
      viewer.on("element.click", (event: { element?: { id?: string } }) => {
        const id = event.element?.id;
        if (id) onClickRef.current?.(id);
      });
      if (mode === "edit") {
        viewer.on("commandStack.changed", async () => {
          try {
            const result = await viewer?.saveXML({ format: true });
            if (!cancelled && result?.xml) onChangeRef.current?.(result.xml);
          } catch (error) {
            if (!cancelled) onErrorRef.current?.(error instanceof Error ? error.message : String(error));
          }
        });
      }
    }

    void load();
    return () => {
      cancelled = true;
      viewer?.destroy();
      instance.current = null;
    };
    // The fit only applies to the first placement; changing it later must not re-import.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [xml, mode]);

  useEffect(() => {
    const viewer = instance.current;
    if (!viewer) return;
    const canvas = viewer.get<Canvas>("canvas");
    const registry = viewer.get<ElementRegistry>("elementRegistry");
    const toggle = (set: Record<string, MarkerKind[]>, add: boolean) => {
      for (const [id, kinds] of Object.entries(set)) {
        const element = registry.get(id);
        if (!element) continue;
        for (const kind of kinds) {
          if (add) canvas.addMarker(element, MARKER_CLASS[kind]);
          else canvas.removeMarker(element, MARKER_CLASS[kind]);
        }
      }
    };
    toggle(applied.current, false);
    toggle(markers, true);
    applied.current = markers;
  }, [markers, ready]);

  useEffect(() => {
    const viewer = instance.current;
    if (!viewer) return;
    const overlays = viewer.get<Overlays>("overlays");
    const registry = viewer.get<ElementRegistry>("elementRegistry");
    overlays.remove({ type: BADGE_OVERLAY });
    for (const [id, text] of Object.entries(badges)) {
      const element = registry.get(id);
      if (element) overlays.add(element, BADGE_OVERLAY, { position: { top: -22, left: 4 }, html: badgeElement(text), scale: { min: 0.8 } });
    }
  }, [badges, ready]);

  useImperativeHandle(ref, () => ({
    focus(elementId: string) {
      const viewer = instance.current;
      const element = viewer?.get<ElementRegistry>("elementRegistry").get(elementId);
      if (!viewer || !element) return;
      const canvas = viewer.get<Canvas>("canvas");
      canvas.scrollToElement(element);
      canvas.addMarker(element, "cp-focus");
      window.setTimeout(() => canvas.removeMarker(element, "cp-focus"), 1600);
    },
    zoomIn() {
      const viewer = instance.current;
      if (viewer) zoomBy(viewer.get<Canvas>("canvas"), ZOOM_STEP);
    },
    zoomOut() {
      const viewer = instance.current;
      if (viewer) zoomBy(viewer.get<Canvas>("canvas"), 1 / ZOOM_STEP);
    },
    fit() {
      const viewer = instance.current;
      if (!viewer) return;
      const canvas = viewer.get<Canvas>("canvas");
      if (fit === "whole") fitWhole(canvas);
      else fitReadable(canvas, mode === "edit");
    },
  }));

  return (
    <div
      ref={container}
      role="region"
      aria-label={label}
      className={cn("bpmn-canvas h-full min-h-[480px] w-full bg-white", className)}
    />
  );
});
