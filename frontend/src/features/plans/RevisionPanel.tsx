import { useQueryClient } from "@tanstack/react-query";
import { Send } from "lucide-react";
import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { useJobProgress } from "@/hooks/useJobProgress";
import { ApiError, errorMessage } from "@/lib/api/errors";
import { planKeys, usePostMessage, useThread } from "@/lib/api/planQueries";
import type { Plan, PlanMessage } from "@/lib/api/types";
import { isRunning } from "@/lib/jobs/jobState";
import { t } from "@/messages/en";

const MAX_LENGTH = 2000;
const SHOWN = 20;

/** The process's revision thread: questions answered from the plan, changes made into versions. */
export function RevisionPanel({ plan }: { plan: Plan }) {
  const client = useQueryClient();
  const thread = useThread(plan.process_id, plan.id);
  const post = usePostMessage(plan.process_id, plan.id);
  const [draft, setDraft] = useState("");
  const [showAll, setShowAll] = useState(false);
  const list = useRef<HTMLOListElement>(null);
  const job = useJobProgress(thread.data?.job ?? null, () => {
    void client.invalidateQueries({ queryKey: planKeys.thread(plan.process_id) });
    void client.invalidateQueries({ queryKey: planKeys.list(plan.process_id) });
  });
  const running = isRunning(job);
  const items = thread.data?.items ?? [];
  const hidden = showAll ? 0 : Math.max(0, items.length - SHOWN);

  // Keep the newest message in view as the thread grows.
  useEffect(() => {
    const element = list.current;
    if (element) element.scrollTop = element.scrollHeight;
  }, [items.length, running]);

  function send(event?: FormEvent) {
    event?.preventDefault();
    const content = draft.trim();
    if (!content || running || post.isPending) return;
    post.mutate(content, { onSuccess: () => setDraft("") });
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) send();
  }

  const failure =
    post.error instanceof ApiError && post.error.code === "JOB_ALREADY_RUNNING" ? t.plans.thread.busy : errorMessage(post.error);

  return (
    <section aria-labelledby="revise-title" className="flex flex-col rounded-card border border-line bg-white lg:max-h-[calc(100vh-7rem)]">
      <header className="border-b border-line px-5 py-4">
        <h2 id="revise-title" className="text-h4 text-heading">
          {t.plans.thread.title}
        </h2>
        <p className="mt-1 text-small text-ink-2">{t.plans.thread.intro}</p>
      </header>

      <ol ref={list} aria-live="polite" className="flex min-h-24 flex-1 flex-col gap-4 overflow-y-auto px-5 py-4">
        {thread.isPending && <li className="h-16 animate-pulse rounded-card bg-gray-25" aria-label={t.common.loading} />}
        {thread.isError && (
          <li>
            <Alert tone="error" title={t.common.loadFailed}>
              {errorMessage(thread.error)}
            </Alert>
          </li>
        )}
        {thread.isSuccess && items.length === 0 && <li className="text-small text-ink-3">{t.plans.thread.empty}</li>}
        {hidden > 0 && (
          <li>
            <Button size="sm" variant="tertiary" onClick={() => setShowAll(true)}>
              {t.plans.thread.older(hidden)}
            </Button>
          </li>
        )}
        {items.slice(hidden).map((message) => (
          <li key={message.id}>
            <Entry message={message} current={plan} />
          </li>
        ))}
        {running && job && (
          <li className="flex items-center gap-3">
            <div
              role="progressbar"
              aria-label={t.plans.thread.working}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={Math.round(job.progress * 100)}
              className="h-1.5 w-20 shrink-0 overflow-hidden rounded-pill bg-gray-50"
            >
              <div className="h-full origin-left rounded-pill bg-brand transition-transform duration-300" style={{ transform: `scaleX(${Math.max(job.progress, 0.04)})` }} />
            </div>
            <p className="min-w-0 truncate text-small text-ink-2">
              <span className="font-semibold text-ink">{t.plans.thread.working}</span> · {t.plans.stages[job.stage] ?? job.message}
            </p>
          </li>
        )}
      </ol>

      <form onSubmit={send} className="flex flex-col gap-2 border-t border-line px-5 py-4">
        <label htmlFor="revise-message" className="sr-only">
          {t.plans.thread.label}
        </label>
        <textarea
          id="revise-message"
          rows={3}
          maxLength={MAX_LENGTH}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={onKeyDown}
          placeholder={t.plans.thread.placeholder}
          aria-describedby="revise-hint"
          className="w-full resize-y rounded-control border border-line-strong bg-white px-3 py-2 text-small text-ink placeholder:text-ink-3 focus-visible:border-link"
        />
        <div className="flex items-center justify-between gap-3">
          <p id="revise-hint" className="text-label font-normal text-ink-3">
            {draft.length > MAX_LENGTH - 200 ? `${draft.length} / ${MAX_LENGTH}` : t.plans.thread.sendHint}
          </p>
          <Button type="submit" size="sm" icon={Send} disabled={!draft.trim() || running || post.isPending}>
            {t.plans.thread.send}
          </Button>
        </div>
        {post.isError && <Alert tone="error" title={failure} />}
      </form>
    </section>
  );
}

function Entry({ message, current }: { message: PlanMessage; current: Plan }) {
  const who = message.role === "user" ? t.plans.thread.you : t.plans.thread.planner;
  const header = (
    <p className="text-label text-ink-3">
      {who} <span className="font-normal">· {t.plans.thread.about(message.plan_version)}</span>
    </p>
  );

  if (message.role === "user") {
    return (
      <div className="flex flex-col gap-1">
        {header}
        <p className="whitespace-pre-line rounded-card bg-selected px-3 py-2 text-small text-ink">{message.content}</p>
      </div>
    );
  }
  if (message.status === "failed") {
    return (
      <div className="flex flex-col gap-1">
        {header}
        <div className="rounded-card border border-error-border bg-error-bg px-3 py-2 text-small">
          <p className="font-semibold text-error">{t.plans.thread.failed}</p>
          <p className="mt-0.5 text-ink">{message.content}</p>
        </div>
      </div>
    );
  }
  if (message.intent === "revise" && message.created_plan_id && message.created_version) {
    const delta = message.delta;
    return (
      <div className="flex flex-col gap-1">
        {header}
        <div className="flex flex-col gap-2 border-l-2 border-brand pl-3">
          <p className="text-small text-ink">
            <span className="font-semibold">{t.plans.thread.madeVersion(message.created_version)}</span>
            {delta && <span className="text-ink-2"> · {t.plans.thread.delta(delta.added, delta.changed, delta.removed)}</span>}
          </p>
          <p className="text-small text-ink-2">
            {t.plans.thread.rule} <q className="text-ink">{message.content}</q>
          </p>
          <div className="flex flex-wrap gap-2">
            {message.created_plan_id !== current.id && (
              <Button size="sm" variant="secondary" to={`/plans/${message.created_plan_id}`}>
                {t.plans.thread.open(message.created_version)}
              </Button>
            )}
            <Button size="sm" variant="tertiary" to={`/plans/${message.created_plan_id}?tab=compare&with=${message.plan_id}`}>
              {t.plans.thread.compare}
            </Button>
          </div>
        </div>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-1">
      {header}
      <div className="border-l-2 border-line-strong pl-3">
        <p className="whitespace-pre-line text-small text-ink">{message.content}</p>
        {message.step_ids.length > 0 && (
          <p className="mt-1.5 flex flex-wrap items-center gap-x-2 text-label font-normal text-ink-3">
            {t.plans.thread.citing}
            {message.step_ids.map((id) => (
              <StepRef key={id} id={id} message={message} current={current} />
            ))}
          </p>
        )}
      </div>
    </div>
  );
}

/** A step of the version the answer was about: in this page when that is the open version. */
function StepRef({ id, message, current }: { id: string; message: PlanMessage; current: Plan }) {
  const here = message.plan_id === current.id;
  return (
    <Link
      to={here ? { search: "?tab=steps", hash: `#step-${id}` } : `/plans/${message.plan_id}?tab=steps#step-${id}`}
      className="rounded-control font-mono font-semibold text-link hover:underline"
    >
      {here ? id : `v${message.plan_version} ${id}`}
    </Link>
  );
}
