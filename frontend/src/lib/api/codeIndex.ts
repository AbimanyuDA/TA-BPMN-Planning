import { API_BASE_URL } from "@/lib/config";
import { request } from "./client";
import type { FileText, FileTree, IndexStatus, Job, Layer, SearchResponse } from "./types";

const enc = encodeURIComponent;

export function startIndex(projectId: string): Promise<Job> {
  return request<Job>(`/projects/${enc(projectId)}/index`, { method: "POST" });
}

export function getIndexStatus(projectId: string): Promise<IndexStatus> {
  return request<IndexStatus>(`/projects/${enc(projectId)}/index`);
}

export function searchCode(projectId: string, query: string, layer: Layer | null, signal?: AbortSignal): Promise<SearchResponse> {
  const params = new URLSearchParams({ q: query, k: "20" });
  if (layer) params.set("layer", layer);
  return request<SearchResponse>(`/projects/${enc(projectId)}/search?${params}`, { signal });
}

export function cancelJob(jobId: string): Promise<void> {
  return request<void>(`/jobs/${enc(jobId)}/cancel`, { method: "POST" });
}

/**
 * Live job updates over Server-Sent Events; returns a function that stops listening. EventSource
 * reconnects by itself after a dropped connection, so only a stream the browser gave up on
 * (readyState CLOSED, e.g. the job is gone after a backend restart) is reported as an error.
 */
export function watchJob(jobId: string, onUpdate: (job: Job) => void, onError: () => void): () => void {
  const source = new EventSource(`${API_BASE_URL}/jobs/${enc(jobId)}/events`);
  source.onmessage = (event: MessageEvent<string>) => {
    const job = JSON.parse(event.data) as Job;
    onUpdate(job);
    if (job.status === "done" || job.status === "failed" || job.status === "cancelled") source.close();
  };
  source.onerror = () => {
    if (source.readyState === EventSource.CLOSED) onError();
  };
  return () => source.close();
}

export function getFileTree(projectId: string): Promise<FileTree> {
  return request<FileTree>(`/projects/${encodeURIComponent(projectId)}/files`);
}

export function getFileText(projectId: string, path: string): Promise<FileText> {
  const query = new URLSearchParams({ path });
  return request<FileText>(`/projects/${encodeURIComponent(projectId)}/files/content?${query}`);
}
