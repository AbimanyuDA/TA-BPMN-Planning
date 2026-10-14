import { useState } from "react";
import { Select } from "@/components/ui/Select";
import type { LayerState, MappedActivity } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { t } from "@/messages/en";
import { coverageOf } from "./coverage";

const SEGMENT: Record<LayerState, string> = {
  confirmed: "bg-success",
  not_applicable: "bg-brand-line",
  suggested: "bg-token",
  missing: "bg-line",
};

type Filter = "all" | "open";

interface TaskListProps {
  activities: MappedActivity[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

/** Tasks in process order, each with a seven-segment strip: one segment per layer. */
export function TaskList({ activities, selectedId, onSelect }: TaskListProps) {
  const [filter, setFilter] = useState<Filter>("all");
  const shown = filter === "all" ? activities : activities.filter((a) => coverageOf(a) !== "complete");

  return (
    <nav aria-label={t.mapping.tasks} className="flex min-h-0 flex-col">
      <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-3">
        <h2 className="text-label text-ink-2">{t.mapping.tasks}</h2>
        <Select
          aria-label={t.mapping.taskFilter}
          value={filter}
          onChange={(event) => setFilter(event.target.value as Filter)}
          className="w-40"
        >
          <option value="all">{t.mapping.filterAll}</option>
          <option value="open">{t.mapping.filterOpen}</option>
        </Select>
      </div>
      <ul className="min-h-0 flex-1 overflow-y-auto">
        {shown.map((activity) => {
          const selected = activity.id === selectedId;
          return (
            <li key={activity.id}>
              <button
                type="button"
                onClick={() => onSelect(activity.id)}
                aria-current={selected ? "true" : undefined}
                className={cn(
                  "flex w-full flex-col gap-1.5 border-b border-line px-4 py-3 text-left transition-colors hover:bg-gray-25",
                  "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand",
                  selected && "bg-selected hover:bg-selected",
                )}
              >
                <span className="text-small font-semibold text-ink">{activity.name}</span>
                <span className="flex items-center justify-between gap-3">
                  <span className="font-mono text-label text-ink-3">{activity.id}</span>
                  <span
                    className="flex gap-0.5"
                    role="img"
                    aria-label={t.mapping.taskCoverage(activity.decided, activity.layers.length)}
                  >
                    {activity.layers.map((layer) => (
                      <span
                        key={layer.layer}
                        className={cn("h-2 w-3 rounded-sm", SEGMENT[layer.state])}
                        title={`${t.layers[layer.layer]}: ${t.mapping.layerStates[layer.state]}`}
                      />
                    ))}
                  </span>
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
