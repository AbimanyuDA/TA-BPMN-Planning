import { useRef, type KeyboardEvent } from "react";
import { cn } from "@/lib/cn";
import { nextTabIndex } from "./tabKeys";

interface Tab<T extends string> {
  value: T;
  label: string;
}

interface SegmentedTabsProps<T extends string> {
  tabs: Tab<T>[];
  value: T;
  onChange: (value: T) => void;
  label: string;
  /** Prefix for the ids that link each tab to its panel: `${idPrefix}-tab-${value}` / `-panel-`. */
  idPrefix: string;
}

/** Pill-shaped tabs with the ARIA tabs pattern: roving tabindex, arrow keys, Home and End. */
export function SegmentedTabs<T extends string>({ tabs, value, onChange, label, idPrefix }: SegmentedTabsProps<T>) {
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);

  function onKeyDown(event: KeyboardEvent, index: number) {
    const next = nextTabIndex(event.key, index, tabs.length);
    const tab = next === null ? undefined : tabs[next];
    if (next === null || !tab) return;
    event.preventDefault();
    onChange(tab.value);
    buttons.current[next]?.focus();
  }

  return (
    <div role="tablist" aria-label={label} className="inline-flex rounded-pill border border-line-strong p-0.5">
      {tabs.map((tab, index) => {
        const selected = tab.value === value;
        return (
          <button
            key={tab.value}
            ref={(node) => {
              buttons.current[index] = node;
            }}
            type="button"
            role="tab"
            id={`${idPrefix}-tab-${tab.value}`}
            aria-selected={selected}
            aria-controls={`${idPrefix}-panel-${tab.value}`}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(tab.value)}
            onKeyDown={(event) => onKeyDown(event, index)}
            className={cn(
              "h-8 whitespace-nowrap rounded-pill px-4 text-small font-semibold",
              selected ? "bg-brand text-white" : "text-ink-2 hover:bg-gray-50",
            )}
          >
            {tab.label}
          </button>
        );
      })}
    </div>
  );
}
