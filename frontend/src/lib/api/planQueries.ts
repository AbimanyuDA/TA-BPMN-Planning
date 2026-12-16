import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { isRunning } from "@/lib/jobs/jobState";
import {
  comparePlans,
  createPlan,
  createProjectPlan,
  getPlan,
  getPlanBpmn,
  getPlanHistory,
  getPlanThread,
  getProjectPlan,
  listPlans,
  listProjectPlans,
  postPlanMessage,
} from "./plans";
import type { PlanRequest, PlanThread } from "./types";

export const planKeys = {
  list: (processId: string) => ["processes", processId, "plans"] as const,
  plan: (planId: string) => ["plans", planId] as const,
  bpmn: (planId: string) => ["plans", planId, "bpmn"] as const,
  // One thread per process; keyed by process so every version's page shares it.
  thread: (processId: string) => ["processes", processId, "plan-thread"] as const,
  compare: (planId: string, otherId: string) => ["plans", planId, "compare", otherId] as const,
  projectPlans: (projectId: string) => ["projects", projectId, "project-plans"] as const,
  projectPlan: (planId: string) => ["project-plans", planId] as const,
  history: (projectId: string) => ["projects", projectId, "plan-history"] as const,
};

export function usePlans(processId: string) {
  return useQuery({
    queryKey: planKeys.list(processId),
    queryFn: () => listPlans(processId),
    refetchInterval: (query) => (isRunning(query.state.data?.job) ? 4000 : false),
  });
}

/** A plan's BPMN never changes once kept, so it is fetched once. */
export function usePlanBpmn(planId: string) {
  return useQuery({ queryKey: planKeys.bpmn(planId), queryFn: () => getPlanBpmn(planId), staleTime: Infinity });
}

export function usePlan(planId: string, enabled = true) {
  // Plans never change once stored.
  return useQuery({ queryKey: planKeys.plan(planId), queryFn: () => getPlan(planId), staleTime: Infinity, enabled });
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

export function useProjectPlans(projectId: string) {
  return useQuery({
    queryKey: planKeys.projectPlans(projectId),
    queryFn: () => listProjectPlans(projectId),
    refetchInterval: (query) => (isRunning(query.state.data?.job) ? 4000 : false),
  });
}

export function useProjectPlan(planId: string, enabled = true) {
  // Stored once, never changed.
  return useQuery({
    queryKey: planKeys.projectPlan(planId),
    queryFn: () => getProjectPlan(planId),
    staleTime: Infinity,
    enabled,
  });
}

export function usePlanHistory(projectId: string) {
  return useQuery({ queryKey: planKeys.history(projectId), queryFn: () => getPlanHistory(projectId) });
}

export function useCreateProjectPlan(projectId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => createProjectPlan(projectId),
    onSuccess: (job) => {
      client.setQueryData(planKeys.projectPlans(projectId), (old: { items: unknown[] } | undefined) =>
        old ? { ...old, job } : old,
      );
      return client.invalidateQueries({ queryKey: planKeys.projectPlans(projectId) });
    },
  });
}
