import { API_BASE_URL } from "@/lib/config";
import { request } from "./client";
import type { Job, Plan, PlanListItem, PlanRequest } from "./types";

const enc = encodeURIComponent;

export function createPlan(processId: string, body: PlanRequest): Promise<Job> {
  return request<Job>(`/processes/${enc(processId)}/plans`, { method: "POST", json: body });
}

export function listPlans(processId: string): Promise<{ items: PlanListItem[]; job: Job | null }> {
  return request(`/processes/${enc(processId)}/plans`);
}

export function getPlan(planId: string): Promise<Plan> {
  return request<Plan>(`/plans/${enc(planId)}`);
}

/** The rendered Markdown, fetched as text for download. */
export async function getPlanMarkdown(planId: string): Promise<string> {
  const response = await fetch(new URL(`${API_BASE_URL}/plans/${enc(planId)}/markdown`, window.location.origin));
  if (!response.ok) throw new Error(`The backend answered with status ${response.status}.`);
  return response.text();
}
