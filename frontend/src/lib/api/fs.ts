import { request } from "./client";
import type { BpmnFile, DirectoryListing } from "./types";

/** Child folders of `path`; no path means the user's home folder. */
export function listDirectories(path?: string): Promise<DirectoryListing> {
  const query = path ? `?path=${encodeURIComponent(path)}` : "";
  return request<DirectoryListing>(`/fs/directories${query}`);
}

/** BPMN files in a folder that is not a project yet, checked the way creating the project would. */
export async function listFolderBpmnFiles(path: string): Promise<BpmnFile[]> {
  return (await request<{ items: BpmnFile[] }>(`/fs/bpmn-files?path=${encodeURIComponent(path)}`)).items;
}
