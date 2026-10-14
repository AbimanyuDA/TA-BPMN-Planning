import { Alert } from "@/components/ui/Alert";
import { Select } from "@/components/ui/Select";
import { Tag, type TagTone } from "@/components/ui/Tag";
import { errorMessage } from "@/lib/api/errors";
import { useComparison } from "@/lib/api/planQueries";
import { type ChangedStep, PLAN_LAYER_ORDER, type Plan, type PlanListItem, type PlanStep } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { lineDiff } from "@/lib/lineDiff";
import { t } from "@/messages/en";

interface PlanCompareProps {
  plan: Plan;
  versions: PlanListItem[];
  /** The other version's plan id, from the URL; the parent (or nearest) version when absent. */
  otherId: string | null;
  onPick: (otherId: string) => void;
}

type Entry =
  | { kind: "added"; step: PlanStep }
  | { kind: "removed"; step: PlanStep }
  | { kind: "changed"; change: ChangedStep };

const TONE: Record<Entry["kind"], TagTone> = { added: "success", removed: "error", changed: "info" };

/** Steps added, removed and changed between this version and another, always older to newer. */
export function PlanCompare({ plan, versions, otherId, onPick }: PlanCompareProps) {
  const others = versions.filter((v) => v.id !== plan.id);
  const other =
    others.find((v) => v.id === otherId) ??
    others.find((v) => v.version === plan.parent_version) ??
    others.find((v) => v.version < plan.version) ??
    others[others.length - 1];
  const older = other && other.version < plan.version;
  const comparison = useComparison(older ? other.id : plan.id, other ? (older ? plan.id : other.id) : null);

  if (!other) return <p className="text-body text-ink-2">{t.plans.compare.none}</p>;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
        <label className="flex flex-col gap-1.5 text-small font-semibold text-ink">
          {t.plans.compare.with}
          <Select value={other.id} onChange={(event) => onPick(event.target.value)} className="w-56">
            {others.map((v) => (
              <option key={v.id} value={v.id}>
                {t.plans.compare.option(v.version, plan.version)}
              </option>
            ))}
          </Select>
        </label>
        {comparison.data && (
          <p className="pb-2 text-small text-ink-2">
            <span className="font-semibold text-ink">
              {t.plans.compare.direction(comparison.data.from_version, comparison.data.to_version)}
            </span>
            {" · "}
            {t.plans.compare.summary(
              comparison.data.added.length,
              comparison.data.changed.length,
              comparison.data.removed.length,
              comparison.data.unchanged,
            )}
          </p>
        )}
      </div>

      {comparison.isPending && <div className="h-40 animate-pulse rounded-card bg-gray-25" aria-busy="true" aria-label={t.common.loading} />}
      {comparison.isError && <Alert tone="error" title={t.common.loadFailed}>{errorMessage(comparison.error)}</Alert>}
      {comparison.data && (
        <>
          {comparison.data.constraints_added.length > 0 && (
            <section aria-labelledby="compare-rules" className="rounded-card border border-info-border bg-info-bg px-5 py-4">
              <h2 id="compare-rules" className="text-label text-ink-2">
                {t.plans.compare.rules}
              </h2>
              <ul className="mt-1.5 flex list-disc flex-col gap-1 pl-5 text-small text-ink">
                {comparison.data.constraints_added.map((rule) => (
                  <li key={rule}>{rule}</li>
                ))}
              </ul>
            </section>
          )}
          <ByLayer
            entries={[
              ...comparison.data.changed.map((change): Entry => ({ kind: "changed", change })),
              ...comparison.data.added.map((step): Entry => ({ kind: "added", step })),
              ...comparison.data.removed.map((step): Entry => ({ kind: "removed", step })),
            ]}
          />
        </>
      )}
    </div>
  );
}

function ByLayer({ entries }: { entries: Entry[] }) {
  if (entries.length === 0) return <p className="text-body text-ink-2">{t.plans.compare.nothing}</p>;
  return (
    <div className="flex flex-col gap-8">
      {PLAN_LAYER_ORDER.map((layer) => {
        const mine = entries.filter((e) => stepOf(e).layer === layer);
        if (mine.length === 0) return null;
        return (
          <section key={layer} aria-labelledby={`compare-${layer}`}>
            <h2 id={`compare-${layer}`} className="mb-3 text-h3 text-heading">
              {t.layers[layer]}
            </h2>
            <ul className="flex flex-col gap-3">
              {mine.map((entry) => (
                <li key={`${entry.kind}-${stepOf(entry).id}`}>
                  <EntryCard entry={entry} />
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

function EntryCard({ entry }: { entry: Entry }) {
  const step = stepOf(entry);
  const ids = entry.kind === "changed" ? t.plans.compare.stepIds(entry.change.before.id, entry.change.after.id) : step.id;
  return (
    <article className={cn("rounded-card border bg-white", entry.kind === "removed" ? "border-error-border" : "border-line")}>
      <header className="flex flex-wrap items-start gap-x-3 gap-y-2 px-5 py-3">
        <span className="font-mono text-small font-semibold text-ink-3">{ids}</span>
        <div className="min-w-0 flex-1">
          <h3 className={cn("text-h4 text-heading", entry.kind === "removed" && "text-ink-2 line-through decoration-error/60")}>
            {step.title}
          </h3>
          <p className="mt-0.5 break-all font-mono text-label font-normal text-ink-3">
            {t.plans.actions[step.action]} {step.target.path}
            {step.target.symbol && ` · ${step.target.symbol}`}
          </p>
        </div>
        <Tag tone={TONE[entry.kind]}>{t.plans.compare[entry.kind]}</Tag>
      </header>
      {entry.kind === "changed" && <Changes change={entry.change} />}
    </article>
  );
}

function Changes({ change }: { change: ChangedStep }) {
  const { before, after, fields } = change;
  const texts = fields.filter((f) => f !== "code_sketch");
  return (
    <details className="border-t border-line">
      <summary className="cursor-pointer px-5 py-2.5 text-small text-ink-2 hover:text-ink">
        {t.plans.compare.whatChanged(fields.map((f) => t.plans.compare.fields[f] ?? f).join(", "))}
      </summary>
      <div className="flex flex-col gap-4 border-t border-line px-5 py-4">
        {texts.map((field) => (
          <div key={field} className="grid gap-3 md:grid-cols-2">
            <Side label={`${t.plans.compare.before} · ${t.plans.compare.fields[field] ?? field}`} text={fieldText(before, field)} tone="before" />
            <Side label={`${t.plans.compare.after} · ${t.plans.compare.fields[field] ?? field}`} text={fieldText(after, field)} tone="after" />
          </div>
        ))}
        {fields.includes("code_sketch") && (
          <SketchDiff before={before.code_sketch?.content ?? ""} after={after.code_sketch?.content ?? ""} />
        )}
      </div>
    </details>
  );
}

function Side({ label, text, tone }: { label: string; text: string; tone: "before" | "after" }) {
  return (
    <div className={cn("rounded-control border px-3 py-2", tone === "before" ? "border-line bg-gray-25" : "border-info-border bg-info-bg")}>
      <p className="text-label text-ink-3">{label}</p>
      <p className="mt-1 whitespace-pre-line text-small text-ink">{text || "—"}</p>
    </div>
  );
}

function SketchDiff({ before, after }: { before: string; after: string }) {
  const lines = lineDiff(before, after);
  return (
    <figure className="overflow-hidden rounded-card border border-brand-deep">
      <figcaption className="bg-brand px-4 py-1.5 text-label text-white">{t.plans.compare.sketchDiff}</figcaption>
      <pre className="max-h-[420px] overflow-auto bg-brand-deep py-3 font-mono text-code text-on-brand-muted">
        <code>
          {lines.map((line, index) => (
            <span
              key={index}
              className={cn(
                "block px-4",
                line.kind === "added" && "bg-success/25 text-white",
                line.kind === "removed" && "bg-error/25 text-on-deep-muted line-through decoration-white/40",
              )}
            >
              <span aria-hidden="true" className="mr-3 inline-block w-3 select-none text-on-deep-muted">
                {line.kind === "added" ? "+" : line.kind === "removed" ? "−" : " "}
              </span>
              <span className="sr-only">{line.kind === "added" ? "added: " : line.kind === "removed" ? "removed: " : ""}</span>
              {line.text || " "}
            </span>
          ))}
        </code>
      </pre>
    </figure>
  );
}

function stepOf(entry: Entry): PlanStep {
  return entry.kind === "changed" ? entry.change.after : entry.step;
}

function fieldText(step: PlanStep, field: string): string {
  switch (field) {
    case "title":
      return step.title;
    case "description":
      return step.description;
    case "rationale":
      return step.rationale;
    case "acceptance_criteria":
      return step.acceptance_criteria.map((c) => `• ${c}`).join("\n");
    case "change_ids":
      return step.change_ids.join(", ");
    default:
      return "";
  }
}
