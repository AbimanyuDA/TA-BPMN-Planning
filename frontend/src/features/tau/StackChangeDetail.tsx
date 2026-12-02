import { ArrowRight } from "lucide-react";
import { Icon } from "@/components/ui/Icon";
import { Tag } from "@/components/ui/Tag";
import type { StackKind } from "@/lib/api/stacks";
import { tauText } from "./tauText";

const text = tauText.changes;
const isKind = (value: unknown): value is StackKind => value === "XOR-AND" || value === "XOR-OR" || value === "AND-OR";
const names = (value: unknown): string[] => (Array.isArray(value) ? value.map(String) : []);

/** What a τ change does to its stack: the kind before and after, the branches, and the rule that now holds. */
export function StackChangeDetail({ type, details }: { type: string; details: Record<string, unknown> }) {
  const stack = isKind(details.stack) ? details.stack : null;
  const before = type === "STACK_FORMED" ? null : isKind(details.from) ? details.from : stack;
  const after = type === "STACK_DISSOLVED" ? null : isKind(details.to) ? details.to : stack;
  const rows: [string, string[]][] = [
    [tauText.block.parallel, names(details.parallel_branches)],
    [tauText.block.chosen, names(details.chosen_branches)],
    [text.added, names(details.branches_added)],
    [text.removed, names(details.branches_removed)],
  ];
  return (
    <div className="rounded-card border border-tau-border bg-tau-bg/50 p-2.5 text-small">
      <p className="flex flex-wrap items-center gap-1.5">
        <span className="text-ink-3">{text.before}</span>
        {before ? <Tag tone="tau">τ {before}</Tag> : <span className="text-ink-3">–</span>}
        <Icon icon={ArrowRight} size={14} className="text-ink-3" />
        <span className="text-ink-3">{text.now}</span>
        {after ? <Tag tone="tau">τ {after}</Tag> : <span className="text-ink-3">–</span>}
      </p>
      {after && <p className="mt-1.5 text-ink-2">{tauText.kind[after].meaning}</p>}
      <dl className="mt-1.5 grid gap-1">
        {rows
          .filter(([, list]) => list.length > 0)
          .map(([label, list]) => (
            <div key={label} className="grid grid-cols-[104px_1fr] gap-2">
              <dt className="text-ink-3">{label}</dt>
              <dd className="text-ink">{list.join(", ")}</dd>
            </div>
          ))}
      </dl>
    </div>
  );
}
