import { useRef, type KeyboardEvent } from "react";
import { cn } from "@/lib/cn";
import { nextTabIndex } from "./tabKeys";

export interface TabItem<T extends string> {
  value: T;
  label: string;
  /** A count shown after the label in a quieter tone, such as the number of τ changes. */
  count?: number;
}

interface TabsProps<T extends string> {
  tabs: TabItem<T>[];
  value: T;
  onChange: (value: T) => void;
  label: string;
  /** Prefix for the ids that link each tab to its panel: `${idPrefix}-tab-${value}` / `-panel-`. */
  idPrefix: string;
}

/** Page-level tabs from the lab kit: text tabs on a rule, the active one bold with a brand
 * underline. Pills (`SegmentedTabs`) stay for small toggles inside a panel. */
export function Tabs<T extends string>({ tabs, value, onChange, label, idPrefix }: TabsProps<T>) {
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
    <div role="tablist" aria-label={label} className="flex gap-7 border-b border-line">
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
              "-mb-px flex h-11 items-center gap-1.5 whitespace-nowrap border-b-[3px] text-body transition-colors",
              selected ? "border-brand font-semibold text-ink" : "border-transparent text-ink-2 hover:border-line-strong hover:text-ink",
            )}
          >
            {tab.label}
            {tab.count !== undefined && (
              <span className={cn("text-small tabular-nums", selected ? "text-ink-2" : "text-ink-3")}>{tab.count}</span>
            )}
          </button>
        );
      })}
    </div>
  );
}
