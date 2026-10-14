import { request } from "./client";
import type { DirectoryListing } from "./types";

/** Child folders of `path`; no path means the user's home folder. */
export function listDirectories(path?: string): Promise<DirectoryListing> {
  const query = path ? `?path=${encodeURIComponent(path)}` : "";
  return request<DirectoryListing>(`/fs/directories${query}`);
}
