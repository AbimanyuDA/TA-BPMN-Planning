import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { isRunning } from "@/lib/jobs/jobState";
import {
  addLink,
  checkLlm,
  clearNotApplicable,
  deleteLink,
  getLlmStatus,
  getMapping,
  importMapping,
  markNotApplicable,
  searchTargets,
  suggestLinks,
  updateLink,
} from "./mapping";
import type { LinkCreate, LinkUpdate, MappedLayer, Mapping } from "./types";

export const mappingKeys = {
  mapping: (processId: string) => ["processes", processId, "mapping"] as const,
  targets: (projectId: string, query: string, layer: MappedLayer | null) =>
    ["projects", projectId, "targets", query, layer] as const,
  llm: ["llm", "status"] as const,
};

export function useMapping(processId: string) {
  return useQuery({
    queryKey: mappingKeys.mapping(processId),
    queryFn: () => getMapping(processId),
    refetchInterval: (query) => (isRunning(query.state.data?.job) ? 4000 : false),
  });
}

/** Every mapping edit refetches the whole view: coverage and states are computed server-side. */
function useMappingMutation<T>(processId: string, fn: (input: T) => Promise<unknown>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSettled: () => client.invalidateQueries({ queryKey: mappingKeys.mapping(processId) }),
  });
}

export function useAddLink(processId: string) {
  return useMappingMutation(processId, (data: LinkCreate) => addLink(processId, data));
}

export function useUpdateLink(processId: string) {
  return useMappingMutation(processId, ({ id, data }: { id: string; data: LinkUpdate }) =>
    updateLink(processId, id, data),
  );
}

export function useDeleteLink(processId: string) {
  return useMappingMutation(processId, (id: string) => deleteLink(processId, id));
}

export function useMarkNotApplicable(processId: string) {
  return useMappingMutation(processId, (data: { activity_id: string; layer: MappedLayer; reason: string }) =>
    markNotApplicable(processId, data),
  );
}

export function useClearNotApplicable(processId: string) {
  return useMappingMutation(processId, ({ activityId, layer }: { activityId: string; layer: MappedLayer }) =>
    clearNotApplicable(processId, activityId, layer),
  );
}

export function useImportMapping(processId: string) {
  return useMappingMutation(processId, (file: unknown) => importMapping(processId, file));
}

export function useSuggest(processId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (activityIds: string[] | null) => suggestLinks(processId, activityIds),
    onSuccess: (job) => {
      client.setQueryData<Mapping>(mappingKeys.mapping(processId), (old) => (old ? { ...old, job } : old));
      return client.invalidateQueries({ queryKey: mappingKeys.mapping(processId) });
    },
  });
}

export function useTargetSearch(projectId: string, query: string, layer: MappedLayer | null) {
  return useQuery({
    queryKey: mappingKeys.targets(projectId, query, layer),
    queryFn: ({ signal }) => searchTargets(projectId, query, layer, signal),
    enabled: query.trim().length > 0,
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
}

export function useLlmStatus() {
  return useQuery({ queryKey: mappingKeys.llm, queryFn: getLlmStatus, staleTime: 60_000 });
}

export function useLlmCheck() {
  return useMutation({ mutationFn: checkLlm });
}
