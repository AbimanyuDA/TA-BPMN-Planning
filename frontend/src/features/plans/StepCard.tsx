import { Check, Copy } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Tag, type TagTone } from "@/components/ui/Tag";
import type { PlanAction, PlanChange, PlanStep } from "@/lib/api/types";
import { t } from "@/messages/en";

const ACTION_TONE: Record<PlanAction, TagTone> = { CREATE: "success", MODIFY: "info", DELETE: "error" };

/** One implementation step: where, what, why, the code, how to tell it is done, and the proof. */
export function StepCard({ step, sources = [] }: { step: PlanStep; sources?: PlanChange[] }) {
  return (
    <article id={`step-${step.id}`} aria-labelledby={`step-${step.id}-title`} className="scroll-mt-24 rounded-card border border-line bg-white">
      <header className="flex flex-wrap items-start gap-x-3 gap-y-2 border-b border-line px-5 py-4">
        <span className="font-mono text-small font-semibold text-ink-3">{step.id}</span>
        <h3 id={`step-${step.id}-title`} className="min-w-0 flex-1 text-h4 text-heading">
          {step.title}
        </h3>
        <Tag tone={ACTION_TONE[step.action]}>{t.plans.actions[step.action]}</Tag>
      </header>
      <div className="flex flex-col gap-4 px-5 py-4">
        <dl className="grid gap-x-4 gap-y-1 text-small sm:grid-cols-[96px_minmax(0,1fr)]">
          <dt className="text-ink-3">{t.plans.step.target}</dt>
          <dd className="break-all font-mono text-ink">
            {step.target.path}
            {step.target.symbol && <span className="text-ink-2"> · {step.target.symbol}</span>}
          </dd>
          {sources.length > 0 && (
            <>
              <dt className="text-ink-3">{t.services.from}</dt>
              <dd className="flex flex-col gap-1">
                {sources.map((change) => (
                  <span key={change.id} className="text-ink">
                    <span className="mr-1.5 font-semibold text-ink-2">{t.changeTypes[change.type] ?? change.type}</span>
                    {change.summary}
                  </span>
                ))}
              </dd>
            </>
          )}
          {step.depends_on.length > 0 && (
            <>
              <dt className="text-ink-3">{t.plans.step.dependsOn}</dt>
              <dd className="flex flex-wrap gap-2">
                {step.depends_on.map((id) => (
                  <a key={id} href={`#step-${id}`} className="rounded-control font-mono text-link hover:underline">
                    {id}
                  </a>
                ))}
              </dd>
            </>
          )}
          <dt className="sr-only">{t.plans.step.trust}</dt>
          <dd className="text-ink-3 sm:col-start-2">
            {t.plans.trust[step.trust]} · {t.plans.step.confidence(step.confidence)}
          </dd>
        </dl>

        <p className="whitespace-pre-line text-body text-ink">{step.description}</p>
        <p className="whitespace-pre-line text-small text-ink-2">
          <span className="font-semibold text-ink">{t.plans.step.why}: </span>
          {step.rationale}
        </p>

        {step.code_sketch && <Sketch language={step.code_sketch.language} content={step.code_sketch.content} />}

        {step.acceptance_criteria.length > 0 && (
          <div>
            <h4 className="text-label text-ink-2">{t.plans.step.criteria}</h4>
            <ul className="mt-1.5 flex list-disc flex-col gap-1 pl-5 text-small text-ink">
              {step.acceptance_criteria.map((criterion, index) => (
                <li key={index}>{criterion}</li>
              ))}
            </ul>
          </div>
        )}

        {step.evidence.length > 0 && (
          <details className="rounded-card border border-line bg-gray-25">
            <summary className="cursor-pointer rounded-card px-4 py-2.5 text-small font-semibold text-ink-2 hover:text-ink">
              {t.plans.step.evidence(step.evidence.length)}
            </summary>
            <div className="flex flex-col gap-3 border-t border-line px-4 py-3">
              {step.evidence.map((e) => (
                <figure key={e.id}>
                  <figcaption className="break-all font-mono text-label text-ink-3">
                    {e.path}:{e.start_line}–{e.end_line} · {t.plans.evidenceKinds[e.kind] ?? e.kind}
                  </figcaption>
                  <pre className="mt-1 max-h-56 overflow-auto rounded-control border border-line bg-white px-3 py-2 font-mono text-code text-ink">
                    <code>{e.quote}</code>
                  </pre>
                </figure>
              ))}
            </div>
          </details>
        )}
      </div>
    </article>
  );
}

export function Sketch({ language, content }: { language: string; content: string }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  }

  return (
    <figure className="overflow-hidden rounded-card border border-brand-deep">
      <figcaption className="flex items-center justify-between bg-brand px-4 py-1.5 text-label text-white">
        <span>
          {t.plans.step.sketch} · {language}
        </span>
        <Button size="sm" variant="tertiary" icon={copied ? Check : Copy} onClick={() => void copy()} className="h-7 text-white hover:bg-brand-deep hover:text-white">
          {copied ? t.plans.step.copied : t.plans.step.copy}
        </Button>
      </figcaption>
      <pre className="max-h-[420px] overflow-auto bg-brand-deep px-4 py-3 font-mono text-code text-on-brand-muted">
        <code>{content}</code>
      </pre>
    </figure>
  );
}
