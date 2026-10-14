import { useMemo, useState } from "react";
import { useDebounced } from "@/hooks/useDebounced";
import { errorMessage } from "@/lib/api/errors";
import { useDiff } from "@/lib/api/queries";
import { fingerprint } from "@/lib/hash";
import type { AmbiguousPair, DiffResult } from "@/lib/api/types";

const DEBOUNCE_MS = 500;

interface LiveDiff {
  diff: DiffResult | undefined;
  /** The match decisions so far, sent along when a plan is made. */
  decisions: { confirmed: Record<string, string>; rejected: [string, string][] };
  comparing: boolean;
  error: string | null;
  decide: (pair: AmbiguousPair, same: boolean) => void;
  reset: () => void;
}

/** Diffs the editor's XML against the baseline once the user pauses, remembering match decisions. */
export function useLiveDiff(processId: string, xml: string | null): LiveDiff {
  const settled = useDebounced(xml, DEBOUNCE_MS);
  const [confirmed, setConfirmed] = useState<Record<string, string>>({});
  const [rejected, setRejected] = useState<[string, string][]>([]);
  const xmlKey = useMemo(() => (settled ? fingerprint(settled) : null), [settled]);
  const query = useDiff(processId, settled ? { to_xml: settled, confirmed, rejected } : null, xmlKey);

  function decide(pair: AmbiguousPair, same: boolean) {
    if (same) setConfirmed((current) => ({ ...current, [pair.old_key]: pair.new_key }));
    else setRejected((current) => [...current, [pair.old_key, pair.new_key]]);
  }

  function reset() {
    setConfirmed({});
    setRejected([]);
  }

  return {
    reset,
    diff: query.data,
    decisions: { confirmed, rejected },
    comparing: query.isFetching || settled !== xml,
    error: query.error ? errorMessage(query.error) : null,
    decide,
  };
}
