import { Loader2 } from "lucide-react";
import { Alert } from "@/components/ui/Alert";
import { Icon } from "@/components/ui/Icon";
import { Tag } from "@/components/ui/Tag";
import type { StackInfo, StackKind } from "@/lib/api/stacks";
import { TauStackCard } from "./TauStackCard";
import { TauStages } from "./TauStages";
import { tauText } from "./tauText";
import type { Stacks } from "./useStacks";

const text = tauText.panel;
const KINDS: StackKind[] = ["XOR-AND", "XOR-OR", "AND-OR"];

interface TauPanelProps {
  stacks: Stacks;
  focused: string | null;
  onFocus: (stack: StackInfo) => void;
}

/** Every invisible non-prime task in the diagram being edited, with its meaning for the code. */
export function TauPanel({ stacks, focused, onFocus }: TauPanelProps) {
  const { overview, loading, error } = stacks;
  return (
    <section aria-labelledby="tau-title" className="flex min-h-0 flex-col">
      <header className="flex items-baseline justify-between gap-3 border-b border-line px-4 py-3">
        <h2 id="tau-title" className="text-h4 text-heading">
          {text.title}
        </h2>
        {overview && overview.handling === "full" && <span className="shrink-0 text-small text-ink-3">{text.counts(overview.stacks.length, overview.taus)}</span>}
      </header>

      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-4">
        <p className="text-small text-ink-2">{text.intro}</p>
        <TauStages current={0} className="rounded-card border border-tau-border bg-tau-bg/60 p-3" />

        {loading && (
          <p className="flex items-center gap-1.5 text-small text-ink-3" aria-live="polite">
            <Icon icon={Loader2} size={16} className="animate-spin" />
            {text.loading}
          </p>
        )}
        {error && <Alert tone="error" title={text.failed}>{error}</Alert>}
        {overview?.handling === "generic" && <Alert tone="warning" title={text.off} />}

        {overview && overview.handling === "full" && overview.stacks.length === 0 && (
          <p className="rounded-card border border-dashed border-line-strong bg-white p-4 text-small text-ink-2">{text.none}</p>
        )}

        {overview && overview.stacks.length > 0 && (
          <>
            <p className="flex flex-wrap gap-1.5">
              {KINDS.filter((k) => overview.counts[k]).map((kind) => (
                <Tag key={kind} tone="tau">
                  {kind} × {overview.counts[kind]}
                </Tag>
              ))}
            </p>
            <ul className="flex flex-col gap-2">
              {overview.stacks.map((stack) => (
                <TauStackCard key={stack.id} stack={stack} focused={stack.id === focused} onFocus={onFocus} />
              ))}
            </ul>
          </>
        )}
      </div>
    </section>
  );
}
