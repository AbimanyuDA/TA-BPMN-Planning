import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { useDebounced } from "@/hooks/useDebounced";
import { errorMessage } from "@/lib/api/errors";
import { getStacks, type StackOverview } from "@/lib/api/stacks";
import { fingerprint } from "@/lib/hash";

const DEBOUNCE_MS = 500;

export interface Stacks {
  overview: StackOverview | undefined;
  loading: boolean;
  error: string | null;
}

/** The τ of the diagram as it is being edited, read again once the user pauses. */
export function useStacks(processId: string, xml: string | null): Stacks {
  const settled = useDebounced(xml, DEBOUNCE_MS);
  const key = useMemo(() => (settled ? fingerprint(settled) : null), [settled]);
  const query = useQuery({
    queryKey: ["stacks", processId, key],
    queryFn: ({ signal }) => getStacks(processId, settled as string, signal),
    enabled: settled !== null,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
    retry: false,
  });
  return {
    overview: query.data,
    loading: query.isPending && settled !== null,
    error: query.error ? errorMessage(query.error) : null,
  };
}
