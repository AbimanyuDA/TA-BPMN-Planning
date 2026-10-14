import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { isRunning } from "@/lib/jobs/jobState";
import { createPlan, getPlan, listPlans } from "./plans";
import type { PlanRequest } from "./types";

export const planKeys = {
  list: (processId: string) => ["processes", processId, "plans"] as const,
  plan: (planId: string) => ["plans", planId] as const,
};

export function usePlans(processId: string) {
  return useQuery({
    queryKey: planKeys.list(processId),
    queryFn: () => listPlans(processId),
    refetchInterval: (query) => (isRunning(query.state.data?.job) ? 4000 : false),
  });
}

export function usePlan(planId: string) {
  // Plans never change once stored.
  return useQuery({ queryKey: planKeys.plan(planId), queryFn: () => getPlan(planId), staleTime: Infinity });
}

export function useCreatePlan(processId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: PlanRequest) => createPlan(processId, body),
    onSuccess: (job) => {
      client.setQueryData(planKeys.list(processId), (old: { items: unknown[] } | undefined) =>
        old ? { ...old, job } : old,
      );
      return client.invalidateQueries({ queryKey: planKeys.list(processId) });
    },
  });
}
