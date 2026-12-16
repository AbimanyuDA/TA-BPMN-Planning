import type { BackLink } from "@/components/layout/PageHeader";
import { useProcessMap } from "@/lib/api/queries";
import type { Process } from "@/lib/api/types";
import { callerOf } from "./processTree";

/** "Back" from a process: the process whose call activity starts it, else the project. */
export function useCallerBack(process: Process, projectName: string | undefined): BackLink {
  const map = useProcessMap(process.project_id, "draft");
  const caller = map.data ? callerOf(map.data.processes, map.data.links, process.id) : null;
  return caller
    ? { label: caller.name, to: `/processes/${caller.id}` }
    : { label: projectName ?? "…", to: `/projects/${process.project_id}` };
}
