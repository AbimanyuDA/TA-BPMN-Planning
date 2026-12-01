import type { ReactNode } from "react";
import { Link } from "react-router";
import { Tag, type TagTone } from "@/components/ui/Tag";
import type { CoverageStatus, Plan, PlanChange, Severity } from "@/lib/api/types";
import { DecisionBranches } from "@/features/processes/DecisionBranches";
import { decisionOf } from "@/features/processes/decision";
import { NoteChange, NotesQuote } from "@/features/processes/NoteChange";
import { notesIn } from "@/features/processes/notes";
import { t } from "@/messages/en";
import { ServicesSummary } from "./ServicesSummary";

const COVERAGE_TONE: Record<CoverageStatus, TagTone> = { addressed: "success", not_applicable: "neutral", missing: "error" };
const SEVERITY_TONE: Record<Severity, TagTone> = { high: "error", medium: "warning", low: "neutral" };
// Changes that explain several atomic ones, tagged like on the changes panel.
const COMPOSITES = new Set([
  "INSERT_TASK",
  "REMOVE_TASK_WITH_REWIRE",
  "MOVE_TASK",
  "ADD_BRANCH",
  "REMOVE_BRANCH",
  "ADD_DECISION",
  "REMOVE_DECISION",
  "PARALLELIZE",
  "SERIALIZE",
]);

export function PlanOverview({ plan }: { plan: Plan }) {
  const findings = [...plan.review.findings].sort((a, b) => order(a.severity) - order(b.severity));
  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <Section title={t.plans.summary} className="lg:col-span-2">
        <p className="max-w-[860px] whitespace-pre-line text-body text-ink">{plan.summary}</p>
      </Section>

      <Section title={t.services.title} className="lg:col-span-2">
        <ServicesSummary steps={plan.steps} />
      </Section>

      <Section title={t.plans.changes}>
        <ul className="flex flex-col gap-2">
          {plan.changes.map((change) => (
            <PlanChangeItem key={change.id} change={change} />
          ))}
        </ul>
        {plan.user_constraints.length > 0 && (
          <>
            <h3 className="mt-4 text-label text-ink-2">{t.plans.constraints}</h3>
            <List items={plan.user_constraints} />
          </>
        )}
      </Section>

      <Section title={t.plans.findings}>
        {findings.length === 0 ? (
          <p className="text-small text-ink-2">{t.plans.noFindings}</p>
        ) : (
          <ul className="flex flex-col gap-3">
            {findings.map((finding, index) => (
              <li key={`${index}-${finding.severity}`} className="flex items-start gap-3 text-small">
                <Tag tone={SEVERITY_TONE[finding.severity]} className="shrink-0">
                  {t.plans.severity[finding.severity]}
                </Tag>
                <p className="text-ink">
                  {finding.message}
                  {finding.step_ids.map((id) => (
                    <StepLink key={id} id={id} className="ml-1.5" />
                  ))}
                </p>
              </li>
            ))}
          </ul>
        )}
      </Section>

      <Section title={t.plans.coverage} className="lg:col-span-2">
        <table className="w-full text-left text-small">
          <thead>
            <tr className="border-b border-line text-label text-ink-2">
              {plan.changes.length > 1 && <th className="py-2 pr-4 font-semibold">{t.plans.coverageColumns.change}</th>}
              <th className="py-2 pr-4 font-semibold">{t.plans.coverageColumns.item}</th>
              <th className="py-2 pr-4 font-semibold">{t.plans.coverageColumns.status}</th>
              <th className="py-2 font-semibold">{t.plans.coverageColumns.how}</th>
            </tr>
          </thead>
          <tbody>
            {plan.checklist_coverage.map((item) => (
              <tr key={`${item.change_id}-${item.item_id}`} className="border-b border-line align-top last:border-b-0">
                {plan.changes.length > 1 && (
                  <td className="py-2 pr-4 font-mono text-label text-ink-3">{item.change_id}</td>
                )}
                <td className="py-2 pr-4">
                  <span className="font-mono text-ink-3">{item.item_id}</span>
                  <p className="text-ink">{item.text}</p>
                </td>
                <td className="py-2 pr-4">
                  <Tag tone={COVERAGE_TONE[item.status]} className="whitespace-nowrap">
                    {t.plans.coverageStatus[item.status]}
                  </Tag>
                </td>
                <td className="py-2 text-ink-2">
                  {item.step_ids.length > 0
                    ? item.step_ids.map((id) => <StepLink key={id} id={id} className="mr-2" />)
                    : item.reason}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Section>

      {plan.risks.length > 0 && (
        <Section title={t.plans.risks}>
          <List items={plan.risks} />
        </Section>
      )}
      {plan.assumptions.length > 0 && (
        <Section title={t.plans.assumptions}>
          <List items={plan.assumptions} />
        </Section>
      )}
      {(plan.validation.dropped.length > 0 || plan.validation.notes.length > 0) && (
        <Section title={t.plans.dropped}>
          <p className="mb-2 text-small text-ink-3">{t.plans.droppedBody}</p>
          <ul className="flex flex-col gap-1.5 text-small">
            {plan.validation.dropped.map((d, index) => (
              <li key={`${index}-${d.what}`}>
                <span className="text-ink">{d.reason}</span>{" "}
                <span className="break-all font-mono text-ink-3">{d.detail}</span>
              </li>
            ))}
          </ul>
          {plan.validation.notes.length > 0 && (
            <>
              <h3 className="mt-4 text-label text-ink-2">{t.plans.notes}</h3>
              <List items={plan.validation.notes} />
            </>
          )}
        </Section>
      )}
    </div>
  );
}

function Section({ title, className, children }: { title: string; className?: string; children: ReactNode }) {
  return (
    <section className={`rounded-card border border-line bg-white p-5 ${className ?? ""}`}>
      <h2 className="mb-3 text-h4 text-heading">{title}</h2>
      {children}
    </section>
  );
}

function List({ items }: { items: string[] }) {
  return (
    <ul className="flex list-disc flex-col gap-1.5 pl-5 text-small text-ink">
      {items.map((item, index) => (
        <li key={index}>{item}</li>
      ))}
    </ul>
  );
}

/** A link to a step on the Steps tab, within the page (no reload, keeps the loaded plan). */
function StepLink({ id, className }: { id: string; className?: string }) {
  return (
    <Link
      to={{ search: "?tab=steps", hash: `#step-${id}` }}
      className={`rounded-control font-mono text-link hover:underline ${className ?? ""}`}
    >
      {id}
    </Link>
  );
}

function order(severity: Severity): number {
  return { high: 0, medium: 1, low: 2 }[severity];
}

function PlanChangeItem({ change }: { change: PlanChange }) {
  const decision = decisionOf(change);
  const whole = change.type === "ADD_DECISION" || change.type === "REMOVE_DECISION";
  return (
    <li className="text-small">
      <Tag tone={COMPOSITES.has(change.type) ? "info" : "neutral"}>
        {t.changeTypes[change.type] ?? change.type}
      </Tag>
      {whole && decision ? <span className="sr-only">{change.summary}</span> : <p className="mt-1 text-ink">{change.summary}</p>}
      {decision && (
        <DecisionBranches
          decision={decision}
          removed={change.type === "REMOVE_DECISION"}
          branchChange={change.type === "ADD_BRANCH" ? "added" : change.type === "REMOVE_BRANCH" ? "removed" : undefined}
        />
      )}
      {change.type === "NOTE_CHANGED" ? (
        <NoteChange before={notesIn(change.details, "from")} after={notesIn(change.details, "to")} />
      ) : (
        <NotesQuote notes={notesIn(change.details, "notes")} />
      )}
      {change.needs_human && <p className="mt-1 text-ink-3">{t.plans.needsHuman}</p>}
    </li>
  );
}
