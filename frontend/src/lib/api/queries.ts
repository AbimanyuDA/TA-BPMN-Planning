import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { listDirectories } from "./fs";
import { getHealth } from "./health";
import { createProject, deleteProject, getProject, listProjects, updateProject } from "./projects";
import type { ProjectUpdate } from "./types";

export const queryKeys = {
  health: ["health"] as const,
  projects: ["projects"] as const,
  project: (id: string) => ["projects", id] as const,
  directories: (path: string | undefined) => ["directories", path ?? "~"] as const,
};

export function useHealth() {
  return useQuery({ queryKey: queryKeys.health, queryFn: getHealth, refetchInterval: 15_000 });
}

export function useProjects() {
  return useQuery({ queryKey: queryKeys.projects, queryFn: listProjects });
}

export function useProject(id: string) {
  return useQuery({ queryKey: queryKeys.project(id), queryFn: () => getProject(id) });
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
