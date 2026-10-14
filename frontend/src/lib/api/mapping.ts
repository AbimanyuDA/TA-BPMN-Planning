import { request } from "./client";
import type {
  ImportResult,
  Job,
  LinkCreate,
  LinkUpdate,
  LlmCheck,
  LlmRole,
  MappedLayer,
  Mapping,
  TargetOption,
  TraceLink,
} from "./types";

const enc = encodeURIComponent;
const base = (processId: string) => `/processes/${enc(processId)}/mapping`;

export function getMapping(processId: string): Promise<Mapping> {
  return request<Mapping>(base(processId));
}

export function addLink(processId: string, data: LinkCreate): Promise<TraceLink> {
  return request<TraceLink>(`${base(processId)}/links`, { method: "POST", json: data });
}

export function updateLink(processId: string, linkId: string, data: LinkUpdate): Promise<TraceLink> {
  return request<TraceLink>(`${base(processId)}/links/${enc(linkId)}`, { method: "PATCH", json: data });
}

export function deleteLink(processId: string, linkId: string): Promise<void> {
  return request<void>(`${base(processId)}/links/${enc(linkId)}`, { method: "DELETE" });
}

export function markNotApplicable(
  processId: string,
  data: { activity_id: string; layer: MappedLayer; reason: string },
): Promise<unknown> {
  return request(`${base(processId)}/not-applicable`, { method: "POST", json: data });
}

export function clearNotApplicable(processId: string, activityId: string, layer: MappedLayer): Promise<void> {
  return request<void>(`${base(processId)}/not-applicable/${enc(activityId)}/${enc(layer)}`, { method: "DELETE" });
}

export function suggestLinks(processId: string, activityIds: string[] | null): Promise<Job> {
  return request<Job>(`${base(processId)}/suggest`, { method: "POST", json: { activity_ids: activityIds } });
}

export function exportMapping(processId: string): Promise<unknown> {
  return request<unknown>(`${base(processId)}/export`);
}

export function importMapping(processId: string, file: unknown): Promise<ImportResult> {
  return request<ImportResult>(`${base(processId)}/import`, { method: "POST", json: file });
}

export function searchTargets(
  projectId: string,
  query: string,
  layer: MappedLayer | null,
  signal?: AbortSignal,
): Promise<{ items: TargetOption[] }> {
  const params = new URLSearchParams({ q: query, limit: "20" });
  if (layer) params.set("layer", layer);
  return request(`/projects/${enc(projectId)}/targets?${params}`, { signal });
}

export function getLlmStatus(): Promise<{ roles: LlmRole[] }> {
  return request(`/llm/status`);
}

export function checkLlm(): Promise<LlmCheck> {
  return request(`/llm/check`, { method: "POST" });
}
