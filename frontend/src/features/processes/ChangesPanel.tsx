import { Loader2, Scale } from "lucide-react";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import type { AmbiguousPair, Change, DiffResult } from "@/lib/api/types";
import { tauText } from "@/features/tau/tauText";
import { t } from "@/messages/en";
import { ChangeCard } from "./ChangeCard";
import { topLevel } from "./markers";

interface ChangesPanelProps {
  diff: DiffResult | undefined;
  comparing: boolean;
  error: string | null;
  onDecide: (pair: AmbiguousPair, same: boolean) => void;
  onShow: (elementId: string) => void;
  /** Opens the same diff without τ handling. */
  onCompare?: () => void;
}

const isStack = (change: Change) => change.type.startsWith("STACK_");

export function ChangesPanel({ diff, comparing, error, onDecide, onShow, onCompare }: ChangesPanelProps) {
  const changes = diff ? topLevel(diff.changes) : [];
  // τ changes are what this planner is about, so they come first, under their own heading.
  const stackChanges = changes.filter(isStack);
  const otherChanges = changes.filter((c) => !isStack(c));
  const byId = new Map((diff?.changes ?? []).map((c) => [c.id, c]));
  const reviews = diff?.relations.filter((r) => r.needs_human_review) ?? [];
  const partsOf = (change: Change) =>
    change.parts.map((id) => byId.get(id)).filter((c): c is Change => c !== undefined);

  return (
    <section aria-labelledby="changes-title" className="flex min-h-0 flex-col">
      <header className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
        <div className="flex items-baseline gap-2">
          <h2 id="changes-title" className="text-h4 text-heading">
            {t.changes.title}
          </h2>
          {diff && <span className="text-small text-ink-3">{changes.length}</span>}
        </div>
        <p aria-live="polite" className="flex items-center gap-1.5 text-small text-ink-3">
          {comparing && (
            <>
              <Icon icon={Loader2} size={16} className="animate-spin" />
              {t.changes.comparing}
            </>
          )}
        </p>
      </header>

      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-4">
        {error && <Alert tone="error" title={t.changes.failed}>{error}</Alert>}

        {diff?.matching.ambiguous.map((pair) => (
          <Alert
            key={`${pair.old_key}-${pair.new_key}`}
            tone="warning"
            title={t.changes.ambiguousTitle}
            action={
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="secondary" onClick={() => onDecide(pair, true)}>
                  {t.changes.sameTask}
                </Button>
                <Button size="sm" variant="secondary" onClick={() => onDecide(pair, false)}>
                  {t.changes.differentTask}
                </Button>
              </div>
            }
          >
            <span className="block text-small">
              "{pair.old_name}" → "{pair.new_name}".{" "}
              {pair.basis === "place" ? t.changes.ambiguousPlace : t.changes.ambiguousBody(pair.score.toFixed(2))}
            </span>
          </Alert>
        ))}

        {reviews.map((rule) => (
          <Alert key={rule.element_id} tone="error" title={t.changes.reviewTitle}>
            <span className="block text-small">{rule.rationale}</span>
            <button
              type="button"
              onClick={() => onShow(rule.element_id)}
              className="mt-1 text-small font-semibold text-link hover:underline"
            >
              {t.changes.showOnDiagram}
            </button>
          </Alert>
        ))}

        {diff && changes.length === 0 && !error && (
          <p className="rounded-card border border-dashed border-line-strong bg-gray-25 p-4 text-small text-ink-2">
            {t.changes.none}
          </p>
        )}

        {stackChanges.length > 0 && (
          <section aria-labelledby="tau-changes-title" className="flex flex-col gap-2">
            <h3 id="tau-changes-title" className="text-label font-semibold text-tau">
              {tauText.changes.heading} · {stackChanges.length}
            </h3>
            <ul className="flex flex-col gap-2">
              {stackChanges.map((change) => (
                <ChangeCard key={change.id} change={change} parts={partsOf(change)} onShow={onShow} />
              ))}
            </ul>
          </section>
        )}

        {otherChanges.length > 0 && (
          <section aria-labelledby="other-changes-title" className="flex flex-col gap-2">
            {stackChanges.length > 0 && (
              <h3 id="other-changes-title" className="mt-1 text-label font-semibold text-ink-2">
                {tauText.changes.others} · {otherChanges.length}
              </h3>
            )}
            <ul className="flex flex-col gap-2" aria-labelledby={stackChanges.length > 0 ? "other-changes-title" : undefined}>
              {otherChanges.map((change) => (
                <ChangeCard key={change.id} change={change} parts={partsOf(change)} onShow={onShow} />
              ))}
            </ul>
          </section>
        )}

        {onCompare && changes.length > 0 && (
          <Button size="sm" variant="secondary" icon={Scale} onClick={onCompare} className="self-start">
            {tauText.changes.compare}
          </Button>
        )}

        {diff && diff.warnings.length > 0 && (
          <details className="text-small text-ink-2">
            <summary className="cursor-pointer font-semibold">{t.changes.warnings}</summary>
            <ul className="mt-2 list-disc pl-5">
              {diff.warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </section>
  );
}
