import type { Plan } from "@/lib/api/types";
import { t } from "@/messages/en";

/** What each node of the run did, so a reader can see where time and tokens went. */
export function PlanTrace({ plan }: { plan: Plan }) {
  const run = plan.run;
  const tokens = run.input_tokens + run.output_tokens;
  return (
    <section className="rounded-card border border-line bg-white p-5">
      <p className="text-small text-ink">{t.plans.trace.total(run.calls, tokens, Math.round(run.latency_ms / 1000))}</p>
      <p className="mt-1 text-small text-ink-2">{t.plans.trace.split(run.input_tokens, run.output_tokens, run.thinking_tokens)}</p>
      <p className="mt-1 text-small text-ink-3">
        {t.plans.trace.models}: {Object.entries(run.models).map(([role, model]) => `${role} ${model}`).join(" · ")} ·{" "}
        {t.plans.trace.prompt(run.prompt_version)}
      </p>
      <div className="mt-4 overflow-x-auto">
        <table className="w-full min-w-[560px] text-left text-small">
          <thead>
            <tr className="border-b border-line text-label text-ink-2">
              <th className="py-2 pr-4 font-semibold">{t.plans.trace.node}</th>
              <th className="py-2 pr-4 font-semibold">{t.plans.trace.summary}</th>
              <th className="py-2 pr-4 text-right font-semibold">{t.plans.trace.time}</th>
              <th className="py-2 text-right font-semibold">{t.plans.trace.tokens}</th>
            </tr>
          </thead>
          <tbody>
            {run.trace.map((entry, index) => (
              <tr key={`${entry.node}-${index}`} className="border-b border-line last:border-b-0">
                <td className="py-2 pr-4 font-mono text-ink">{entry.node}</td>
                <td className="py-2 pr-4 text-ink-2">{entry.summary}</td>
                <td className="py-2 pr-4 text-right tabular-nums text-ink-2">{(entry.duration_ms / 1000).toFixed(1)} s</td>
                <td className="py-2 text-right tabular-nums text-ink-2">
                  {entry.calls > 0 ? (entry.input_tokens + entry.output_tokens).toLocaleString("en") : ""}
                  {entry.thinking_tokens ? <span className="block text-ink-3">{t.plans.trace.thinkingCell(entry.thinking_tokens)}</span> : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
