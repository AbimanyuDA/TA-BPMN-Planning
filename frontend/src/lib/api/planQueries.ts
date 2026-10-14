import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { isRunning } from "@/lib/jobs/jobState";
import { comparePlans, createPlan, getPlan, getPlanThread, listPlans, postPlanMessage } from "./plans";
import type { PlanRequest, PlanThread } from "./types";

export const planKeys = {
  list: (processId: string) => ["processes", processId, "plans"] as const,
  plan: (planId: string) => ["plans", planId] as const,
  // One thread per process; keyed by process so every version's page shares it.
  thread: (processId: string) => ["processes", processId, "plan-thread"] as const,
  compare: (planId: string, otherId: string) => ["plans", planId, "compare", otherId] as const,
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

export function useThread(processId: string, planId: string) {
  return useQuery({
    queryKey: planKeys.thread(processId),
    queryFn: () => getPlanThread(planId),
    refetchInterval: (query) => (isRunning(query.state.data?.job) ? 4000 : false),
  });
}

export function usePostMessage(processId: string, planId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (content: string) => postPlanMessage(planId, content),
    onSuccess: ({ message, job }) => {
      client.setQueryData(planKeys.thread(processId), (old: PlanThread | undefined) =>
        old ? { items: [...old.items, message], job } : old,
      );
      // The plan list carries the same job, so the workspace sees the run too.
      return client.invalidateQueries({ queryKey: planKeys.list(processId) });
    },
  });
}

export function useComparison(planId: string, otherId: string | null) {
  // Both plans are immutable, so neither is their comparison.
  return useQuery({
    queryKey: planKeys.compare(planId, otherId ?? ""),
    queryFn: () => comparePlans(planId, otherId ?? ""),
    enabled: Boolean(otherId),
    staleTime: Infinity,
  });
}
