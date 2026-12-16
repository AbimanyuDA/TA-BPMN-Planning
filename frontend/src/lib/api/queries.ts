import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { cancelJob, getFileText, getFileTree, getIndexStatus, searchCode, startIndex } from "./codeIndex";
import { listDirectories, listFolderBpmnFiles } from "./fs";
import { getHealth } from "./health";
import {
  addProcess,
  deleteProcess,
  diffProcess,
  discardDraft,
  getProcess,
  getProcessXml,
  listBpmnFiles,
  listProcesses,
  saveDraft,
  getProcessMap,
  setProcessLevel,
} from "./processes";
import { createProject, deleteProject, getProject, listProjects, updateProject } from "./projects";
import { isRunning } from "@/lib/jobs/jobState";
import type { DiffRequest, IndexStatus, Layer, ProcessCreate, ProjectUpdate, VersionKind } from "./types";

export const queryKeys = {
  health: ["health"] as const,
  projects: ["projects"] as const,
  project: (id: string) => ["projects", id] as const,
  directories: (path: string | undefined) => ["directories", path ?? "~"] as const,
  bpmnFiles: (projectId: string) => ["projects", projectId, "bpmn-files"] as const,
  folderBpmnFiles: (path: string) => ["folder-bpmn-files", path] as const,
  processes: (projectId: string) => ["projects", projectId, "processes"] as const,
  process: (id: string) => ["processes", id] as const,
  processXml: (id: string, version: VersionKind) => ["processes", id, "xml", version] as const,
  index: (projectId: string) => ["projects", projectId, "index"] as const,
  search: (projectId: string, snapshotId: string | null, query: string, layer: Layer | null) =>
    ["projects", projectId, "search", snapshotId, query, layer] as const,
};

export function useHealth() {
  return useQuery({ queryKey: queryKeys.health, queryFn: getHealth, refetchInterval: 15_000 });
}

export function useProjects() {
  return useQuery({ queryKey: queryKeys.projects, queryFn: listProjects });
}

export function useProject(id: string, enabled = true) {
  return useQuery({ queryKey: queryKeys.project(id), queryFn: () => getProject(id), enabled });
}

export function useDirectories(path: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.directories(path),
    queryFn: () => listDirectories(path),
    enabled,
    staleTime: 10_000,
    // Keep showing the folder being left while the next one loads, so the dialog doesn't jump.
    placeholderData: keepPreviousData,
  });
}

export function useCreateProject() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: createProject,
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.projects }),
  });
}

export function useUpdateProject(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (data: ProjectUpdate) => updateProject(id, data),
    onSuccess: (project) => {
      client.setQueryData(queryKeys.project(id), project);
      return client.invalidateQueries({ queryKey: queryKeys.projects });
    },
  });
}

export function useDeleteProject() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: deleteProject,
    onSuccess: (_, id) => {
      client.removeQueries({ queryKey: queryKeys.project(id) });
      return client.invalidateQueries({ queryKey: queryKeys.projects });
    },
  });
}

export function useFolderBpmnFiles(path: string, enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.folderBpmnFiles(path),
    queryFn: () => listFolderBpmnFiles(path),
    enabled,
    // A file added to the folder shows up when the user comes back to the tab.
    staleTime: 5_000,
  });
}

export function useBpmnFiles(projectId: string, enabled: boolean) {
  return useQuery({ queryKey: queryKeys.bpmnFiles(projectId), queryFn: () => listBpmnFiles(projectId), enabled });
}

export function useProcesses(projectId: string) {
  return useQuery({ queryKey: queryKeys.processes(projectId), queryFn: () => listProcesses(projectId) });
}

export function useProcessMap(projectId: string, version: VersionKind = "baseline") {
  return useQuery({
    queryKey: [...queryKeys.processes(projectId), "map", version],
    queryFn: () => getProcessMap(projectId, version),
  });
}

export function useAddProcess(projectId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (data: ProcessCreate) => addProcess(projectId, data),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.processes(projectId) }),
  });
}

export function useProcess(id: string, enabled = true) {
  return useQuery({ queryKey: queryKeys.process(id), queryFn: () => getProcess(id), enabled });
}

export function useProcessXml(id: string, version: VersionKind, enabled = true) {
  return useQuery({
    queryKey: queryKeys.processXml(id, version),
    queryFn: () => getProcessXml(id, version),
    enabled,
    staleTime: Infinity,
  });
}

export function useSaveDraft(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (xml: string) => saveDraft(id, xml),
    onSuccess: (process, xml) => {
      client.setQueryData(queryKeys.process(id), process);
      client.setQueryData(queryKeys.processXml(id, "draft"), xml);
      return client.invalidateQueries({ queryKey: queryKeys.processes(process.project_id) });
    },
  });
}

export function useDiscardDraft(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => discardDraft(id),
    onSuccess: (process) => {
      client.setQueryData(queryKeys.process(id), process);
      client.removeQueries({ queryKey: queryKeys.processXml(id, "draft") });
      return client.invalidateQueries({ queryKey: queryKeys.processes(process.project_id) });
    },
  });
}

export function useSetProcessLevel(projectId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, level }: { id: string; level: number | null }) => setProcessLevel(id, level),
    onSuccess: (process) => {
      client.setQueryData(queryKeys.process(process.id), process);
      return client.invalidateQueries({ queryKey: queryKeys.processes(projectId) });
    },
  });
}

export function useDeleteProcess(projectId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: deleteProcess,
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.processes(projectId) }),
  });
}

/**
 * Diff of `body.to_xml` against the baseline. Keyed by `xmlKey` (a fingerprint the caller
 * computes once per XML), so an unchanged diagram is not re-sent.
 */
export function useDiff(processId: string, body: DiffRequest | null, xmlKey: string | null) {
  return useQuery({
    queryKey: ["diff", processId, xmlKey, body?.confirmed ?? {}, body?.rejected ?? []],
    queryFn: ({ signal }) => diffProcess(processId, body as DiffRequest, signal),
    enabled: body !== null,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
    retry: false,
  });
}

export function useIndexStatus(projectId: string) {
  return useQuery({
    queryKey: queryKeys.index(projectId),
    queryFn: () => getIndexStatus(projectId),
    // Progress normally arrives over SSE; polling while a job runs covers a lost stream.
    refetchInterval: (query) => (isRunning(query.state.data?.job) ? 4000 : false),
  });
}

export function useStartIndex(projectId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => startIndex(projectId),
    onSuccess: (job) => {
      // Show the new job at once, so the button cannot be pressed twice before the refetch.
      client.setQueryData<IndexStatus>(queryKeys.index(projectId), (old) =>
        old ? { ...old, job } : { snapshot: null, job },
      );
      return client.invalidateQueries({ queryKey: queryKeys.index(projectId) });
    },
  });
}

export function useCancelJob() {
  return useMutation({ mutationFn: cancelJob });
}

export function useCodeSearch(
  projectId: string,
  snapshotId: string | null,
  query: string,
  layer: Layer | null,
) {
  return useQuery({
    queryKey: queryKeys.search(projectId, snapshotId, query, layer),
    queryFn: ({ signal }) => searchCode(projectId, query, layer, signal),
    enabled: query.trim().length > 0 && snapshotId !== null,
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });
}

export function useFileTree(projectId: string) {
  return useQuery({ queryKey: ["projects", projectId, "files"], queryFn: () => getFileTree(projectId) });
}

export function useFileText(projectId: string, path: string | null) {
  return useQuery({
    queryKey: ["projects", projectId, "files", path],
    queryFn: () => getFileText(projectId, path ?? ""),
    enabled: Boolean(path),
    staleTime: 60_000,
  });
}
