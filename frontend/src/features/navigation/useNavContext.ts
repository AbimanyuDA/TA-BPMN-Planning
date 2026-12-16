import { useMatches } from "react-router";
import { usePlan, useProjectPlan } from "@/lib/api/planQueries";
import { useProcess } from "@/lib/api/queries";

export interface NavContext {
  projectId: string | null;
  processId: string | null;
  planId: string | null;
  projectPlanId: string | null;
}

/** The project, process and plan the current page belongs to, so the sidebar can show that project.
 * Pages below a project carry its id in the URL; a process or plan page names only itself, so its
 * project is looked up through the same queries the page already runs (served from the cache). */
export function useNavContext(): NavContext {
  const matches = useMatches();
  const match = matches[matches.length - 1];
  const params = match?.params ?? {};
  const path = match?.pathname ?? "";
  const planId = path.startsWith("/plans/") ? (params.planId ?? null) : null;
  const projectPlanId = path.startsWith("/project-plans/") ? (params.planId ?? null) : null;

  const plan = usePlan(planId ?? "", planId !== null);
  const processId = params.processId ?? plan.data?.process_id ?? null;
  const process = useProcess(processId ?? "", processId !== null);
  const projectPlan = useProjectPlan(projectPlanId ?? "", projectPlanId !== null);

  const projectId = params.projectId ?? process.data?.project_id ?? projectPlan.data?.project_id ?? null;
  return { projectId, processId, planId, projectPlanId };
}
