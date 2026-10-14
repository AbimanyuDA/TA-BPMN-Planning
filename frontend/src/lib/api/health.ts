import { request } from "./client";
import type { Health } from "./types";

export function getHealth(): Promise<Health> {
  return request<Health>("/health");
}
