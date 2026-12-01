import { addProcess } from "@/lib/api/processes";
import { errorMessage } from "@/lib/api/errors";
import type { BpmnChoice } from "./bpmnChoices";

export interface ProcessImportFailure {
  label: string;
  where: string;
  message: string;
}

/** Adds the chosen processes to a project that was just created, one after another, and returns
 * the ones that failed. One bad BPMN does not stop the rest. */
export async function registerProcesses(
  projectId: string,
  choices: readonly BpmnChoice[],
  onProgress: (done: number) => void,
): Promise<ProcessImportFailure[]> {
  const failures: ProcessImportFailure[] = [];
  for (const [index, choice] of choices.entries()) {
    try {
      await addProcess(projectId, choice.request);
    } catch (error) {
      failures.push({ label: choice.label, where: choice.where, message: errorMessage(error) });
    }
    onProgress(index + 1);
  }
  return failures;
}
