import { Alert } from "@/components/ui/Alert";
import { errorMessage } from "@/lib/api/errors";
import { useDeleteLink, useUpdateLink } from "@/lib/api/mappingQueries";
import type { TraceLink } from "@/lib/api/types";
import { t } from "@/messages/en";
import { LinkItem } from "./LinkItem";

/** Links whose task is gone from the baseline: shown until someone removes them. */
export function OrphanLinks({ processId, links }: { processId: string; links: TraceLink[] }) {
  const update = useUpdateLink(processId);
  const remove = useDeleteLink(processId);
  const busy = update.isPending ? update.variables?.id : remove.isPending ? remove.variables : null;
  const failed = update.error ?? remove.error;

  return (
    <section aria-labelledby="orphans-heading" className="rounded-card border border-warning-border bg-white p-5">
      <h2 id="orphans-heading" className="text-h4 text-heading">
        {t.mapping.orphansTitle}
      </h2>
      <p className="mt-1 text-small text-ink-2">{t.mapping.orphansBody}</p>
      {failed && <Alert tone="error" title={errorMessage(failed)} className="mt-3" />}
      <ul className="mt-4 grid gap-2 md:grid-cols-2">
        {links.map((link) => (
          <li key={link.id}>
            <p className="mb-1 font-mono text-label text-ink-3">
              {link.activity_id} · {t.layers[link.layer]}
            </p>
            <LinkItem
              link={link}
              busy={busy === link.id}
              onStatus={(status) => update.mutate({ id: link.id, data: { status } })}
              onRemove={() => remove.mutate(link.id)}
            />
          </li>
        ))}
      </ul>
    </section>
  );
}
