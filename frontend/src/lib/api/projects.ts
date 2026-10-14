import { request } from "./client";
import type { Project, ProjectCreate, ProjectUpdate } from "./types";

export async function listProjects(): Promise<Project[]> {
  const body = await request<{ items: Project[] }>("/projects");
  return body.items;
}

export function getProject(id: string): Promise<Project> {
  return request<Project>(`/projects/${encodeURIComponent(id)}`);
}

export function createProject(data: ProjectCreate): Promise<Project> {
  return request<Project>("/projects", { method: "POST", json: data });
}

export function updateProject(id: string, data: ProjectUpdate): Promise<Project> {
  return request<Project>(`/projects/${encodeURIComponent(id)}`, { method: "PATCH", json: data });
}

export function deleteProject(id: string): Promise<void> {
  return request<void>(`/projects/${encodeURIComponent(id)}`, { method: "DELETE" });
}
