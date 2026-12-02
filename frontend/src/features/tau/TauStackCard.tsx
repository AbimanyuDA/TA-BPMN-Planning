import { Crosshair } from "lucide-react";
import { Icon } from "@/components/ui/Icon";
import { Tag } from "@/components/ui/Tag";
import type { StackBlock, StackGateway, StackInfo } from "@/lib/api/stacks";
import { cn } from "@/lib/cn";
import { t } from "@/messages/en";
import { tauText } from "./tauText";

const text = tauText.panel;
const BLOCKS: StackBlock[] = ["parallel", "chosen"];

const label = (g: StackGateway) => (g.name ? `${g.name} (${g.id})` : g.id);

interface TauStackCardProps {
  stack: StackInfo;
  focused: boolean;
  onFocus: (stack: StackInfo) => void;
}

/** One stack: what it is, what it means for a case, and what the code has to keep true for it. */
export function TauStackCard({ stack, focused, onFocus }: TauStackCardProps) {
  const kind = tauText.kind[stack.kind];
  return (
    <li className={cn("rounded-card border bg-white transition-colors", focused ? "border-tau shadow-[0_0_0_1px_var(--color-tau)]" : "border-line")}>
      <div className="flex items-start gap-2 p-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <Tag tone="tau">τ {stack.kind}</Tag>
            <span className="min-w-0 truncate text-small font-semibold text-heading">{stack.outer.name || stack.outer.id}</span>
          </div>
          <p className="mt-1.5 text-small text-ink">{kind.rule}</p>
          <p className="mt-1 text-small text-ink-2">{kind.meaning}</p>
        </div>
        <button
          type="button"
          onClick={() => onFocus(stack)}
          aria-label={`${text.showOnDiagram}: τ ${stack.kind} ${stack.outer.id}`}
          aria-pressed={focused}
          title={text.showOnDiagram}
          className={cn(
            "inline-flex size-8 shrink-0 items-center justify-center rounded-pill hover:bg-gray-50 hover:text-tau",
            focused ? "bg-tau-bg text-tau" : "text-ink-2",
          )}
        >
          <Icon icon={Crosshair} size={18} />
        </button>
      </div>

      <dl className="grid gap-1.5 border-t border-line px-3 py-2.5 text-small">
        {BLOCKS.map((block) => {
          const names = stack.branches.filter((b) => b.block === block).map((b) => b.name);
          if (names.length === 0) return null;
          return (
            <div key={block} className="grid grid-cols-[104px_1fr] gap-2">
              <dt className="text-ink-3">{tauText.block[block]}</dt>
              <dd className="text-ink">{names.join(", ")}</dd>
            </div>
          );
        })}
        <div className="grid grid-cols-[104px_1fr] gap-2">
          <dt className="text-ink-3">{text.taus}</dt>
          <dd className="font-mono text-code text-ink-2">
            {stack.taus.map((tau) => (
              <span key={tau.key} className="block">
                {tau.source} → {tau.target} <span className="font-sans text-ink-3">({tau.side === "SPLIT" ? text.split : text.join})</span>
              </span>
            ))}
          </dd>
        </div>
        <div className="grid grid-cols-[104px_1fr] gap-2">
          <dt className="text-ink-3">{text.choice}</dt>
          <dd className="text-ink-2">{label(stack.outer)}</dd>
        </div>
        <div className="grid grid-cols-[104px_1fr] gap-2">
          <dt className="text-ink-3">{text.block}</dt>
          <dd className="text-ink-2">{stack.inner.map((g) => `${g.type} ${label(g)}`).join(", ")}</dd>
        </div>
      </dl>

      {(stack.system_block || stack.parent) && (
        <p className="border-t border-line px-3 py-2 text-small text-ink-2">
          {stack.system_block && <span className="block">{text.system}</span>}
          {stack.parent && <span className="block">{text.inside(stack.parent)}</span>}
        </p>
      )}

      {stack.obligations.length > 0 && (
        <details className="group border-t border-line">
          <summary className="flex cursor-pointer list-none items-center justify-between px-3 py-2 text-label font-semibold text-tau marker:hidden">
            {text.obligations} ({stack.obligations.length})
            <span className="transition-transform group-open:rotate-90" aria-hidden>
              ›
            </span>
          </summary>
          <ul className="flex flex-col gap-1.5 px-3 pb-3">
            {stack.obligations.map((item) => (
              <li key={item.id} className="grid grid-cols-[72px_1fr] gap-2 text-small">
                <span className="font-semibold text-ink-2">{t.layers[item.layer]}</span>
                <span className="text-ink">{item.text}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </li>
  );
}
