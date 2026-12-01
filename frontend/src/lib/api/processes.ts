import { request } from "./client";
import type { BpmnFile, DiffRequest, DiffResult, Process, ProcessCreate, ProcessMap, VersionKind } from "./types";

const enc = encodeURIComponent;

export async function listBpmnFiles(projectId: string): Promise<BpmnFile[]> {
  return (await request<{ items: BpmnFile[] }>(`/projects/${enc(projectId)}/bpmn-files`)).items;
}

export async function listProcesses(projectId: string): Promise<Process[]> {
  return (await request<{ items: Process[] }>(`/projects/${enc(projectId)}/processes`)).items;
}

/** "draft": each process as it is being redesigned (its draft where there is one). */
export function getProcessMap(projectId: string, version: VersionKind = "baseline"): Promise<ProcessMap> {
  return request<ProcessMap>(`/projects/${enc(projectId)}/process-map?version=${version}`);
}

export function addProcess(projectId: string, data: ProcessCreate): Promise<Process> {
  return request<Process>(`/projects/${enc(projectId)}/processes`, { method: "POST", json: data });
}

export function getProcess(id: string): Promise<Process> {
  return request<Process>(`/processes/${enc(id)}`);
}

export function setProcessLevel(id: string, level: number | null): Promise<Process> {
  return request<Process>(`/processes/${enc(id)}`, { method: "PATCH", json: { level } });
}

export function deleteProcess(id: string): Promise<void> {
  return request<void>(`/processes/${enc(id)}`, { method: "DELETE" });
}

export async function getProcessXml(id: string, version: VersionKind): Promise<string> {
  return (await request<{ xml: string }>(`/processes/${enc(id)}/xml?version=${version}`)).xml;
}

export function saveDraft(id: string, xml: string): Promise<Process> {
  return request<Process>(`/processes/${enc(id)}/draft`, { method: "PUT", json: { xml } });
}

export function discardDraft(id: string): Promise<Process> {
  return request<Process>(`/processes/${enc(id)}/draft`, { method: "DELETE" });
}

export function diffProcess(id: string, body: DiffRequest, signal?: AbortSignal): Promise<DiffResult> {
  return request<DiffResult>(`/processes/${enc(id)}/diff`, { method: "POST", json: body, signal });
}
