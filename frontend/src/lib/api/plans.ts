import { API_BASE_URL } from "@/lib/config";
import { request } from "./client";
import type {
  Job,
  Plan,
  PlanBpmn,
  PlanComparison,
  PlanHistoryItem,
  PlanListItem,
  PlanMessage,
  PlanRequest,
  PlanThread,
  ProjectPlan,
  ProjectPlanListItem,
} from "./types";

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

/** The baseline and draft XML the plan was made from; null where it was not kept. */
export function getPlanBpmn(planId: string): Promise<PlanBpmn> {
  return request<PlanBpmn>(`/plans/${enc(planId)}/bpmn`);
}

/** The rendered Markdown, fetched as text for download. */
export async function getPlanMarkdown(planId: string): Promise<string> {
  const response = await fetch(new URL(`${API_BASE_URL}/plans/${enc(planId)}/markdown`, window.location.origin));
  if (!response.ok) throw new Error(`The backend answered with status ${response.status}.`);
  return response.text();
}

export function postPlanMessage(planId: string, content: string): Promise<{ message: PlanMessage; job: Job }> {
  return request(`/plans/${enc(planId)}/messages`, { method: "POST", json: { content } });
}

export function getPlanThread(planId: string): Promise<PlanThread> {
  return request<PlanThread>(`/plans/${enc(planId)}/messages`);
}

export function comparePlans(planId: string, otherId: string): Promise<PlanComparison> {
  return request<PlanComparison>(`/plans/${enc(planId)}/compare/${enc(otherId)}`);
}

export function createProjectPlan(projectId: string): Promise<Job> {
  return request<Job>(`/projects/${enc(projectId)}/project-plans`, { method: "POST" });
}

export function listProjectPlans(projectId: string): Promise<{ items: ProjectPlanListItem[]; job: Job | null }> {
  return request(`/projects/${enc(projectId)}/project-plans`);
}

export function getProjectPlan(planId: string): Promise<ProjectPlan> {
  return request<ProjectPlan>(`/project-plans/${enc(planId)}`);
}

export function getPlanHistory(projectId: string): Promise<{ items: PlanHistoryItem[] }> {
  return request(`/projects/${enc(projectId)}/plans`);
}
