import { useQuery } from "@tanstack/react-query";
import { Alert } from "@/components/ui/Alert";
import { Dialog } from "@/components/ui/Dialog";
import { Tag } from "@/components/ui/Tag";
import { errorMessage } from "@/lib/api/errors";
import { diffProcess } from "@/lib/api/processes";
import type { Change, DiffResult } from "@/lib/api/types";
import { fingerprint } from "@/lib/hash";
import { t } from "@/messages/en";
import { compareAblation } from "./ablation";
import { tauText } from "./tauText";

const text = tauText.ablation;

interface AblationDialogProps {
  processId: string;
  xml: string;
  decisions: { confirmed: Record<string, string>; rejected: [string, string][] };
  full: DiffResult;
  onClose: () => void;
}

function ChangeList({ changes }: { changes: Change[] }) {
  if (changes.length === 0) return <p className="text-small text-ink-3">{text.nothing}</p>;
  return (
    <ul className="flex flex-col gap-2">
      {changes.map((change) => (
        <li key={change.id} className="text-small">
          <Tag tone={change.type.startsWith("STACK_") ? "tau" : "neutral"}>{t.changeTypes[change.type] ?? change.type}</Tag>
          <span className="mt-1 block text-ink">{change.summary}</span>
        </li>
      ))}
    </ul>
  );
}

/** The same edit diffed without τ handling, the ablation of the evaluation, next to the full method. */
export function AblationDialog({ processId, xml, decisions, full, onClose }: AblationDialogProps) {
  const generic = useQuery({
    queryKey: ["diff", processId, fingerprint(xml), decisions.confirmed, decisions.rejected, "generic"],
    queryFn: ({ signal }) => diffProcess(processId, { to_xml: xml, ...decisions, stack_handling: "generic" }, signal),
    staleTime: Infinity,
    retry: false,
  });
  const result = generic.data ? compareAblation(full, generic.data) : null;

  return (
    <Dialog open onClose={onClose} title={text.title} className="max-w-3xl">
      <p className="text-body text-ink-2">{text.intro}</p>
      {generic.isPending && <div className="mt-4 h-40 animate-pulse rounded-card bg-gray-25" aria-busy="true" aria-label={text.loading} />}
      {generic.isError && (
        <Alert tone="error" title={text.failed} className="mt-4">
          {errorMessage(generic.error)}
        </Alert>
      )}
      {result && (
        <div className="mt-4 flex flex-col gap-4">
          {result.onlyFull.length === 0 && result.onlyGeneric.length === 0 ? (
            <Alert tone="info" title={text.noDifference} />
          ) : (
            <div className="grid gap-4 md:grid-cols-2">
              <section aria-labelledby="ablation-full" className="rounded-card border border-tau-border bg-tau-bg/40 p-4">
                <h3 id="ablation-full" className="text-label font-semibold text-tau">{text.full}</h3>
                <p className="mb-2 mt-0.5 text-small text-ink-3">{text.onlyFull}</p>
                <ChangeList changes={result.onlyFull} />
              </section>
              <section aria-labelledby="ablation-generic" className="rounded-card border border-line bg-gray-25 p-4">
                <h3 id="ablation-generic" className="text-label font-semibold text-ink-2">{text.generic}</h3>
                <p className="mb-2 mt-0.5 text-small text-ink-3">{text.onlyGeneric}</p>
                <ChangeList changes={result.onlyGeneric} />
              </section>
            </div>
          )}
          {result.lost.length > 0 && (
            <section aria-labelledby="ablation-lost">
              <h3 id="ablation-lost" className="text-label font-semibold text-heading">
                {text.lost} ({result.lost.length})
              </h3>
              <ul className="mt-2 flex flex-col gap-1.5">
                {result.lost.map(({ change, item }) => (
                  <li key={`${change.id}-${item.id}`} className="grid grid-cols-[88px_1fr] gap-2 text-small">
                    <span className="font-semibold text-ink-2">{t.layers[item.layer]}</span>
                    <span className="text-ink">{item.text}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          <p className="text-small text-ink-3">
            {text.shared(result.shared)} {text.evaluation}
          </p>
        </div>
      )}
    </Dialog>
  );
}
