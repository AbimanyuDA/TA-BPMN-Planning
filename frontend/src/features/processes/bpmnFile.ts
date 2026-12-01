/** Why a BPMN file picked in the editor cannot replace the diagram, or null when it can. The file
 * must be XML and hold the process being edited (same id), since the draft is compared with that
 * process's baseline. */
export function bpmnFileProblem(text: string, bpmnProcessId: string): string | null {
  const doc = new DOMParser().parseFromString(text, "application/xml");
  if (doc.getElementsByTagName("parsererror").length > 0) return "The file is not valid XML.";
  const processes = Array.from(doc.getElementsByTagNameNS("*", "process"));
  if (processes.length === 0) return "The file has no BPMN process.";
  if (!processes.some((p) => p.getAttribute("id") === bpmnProcessId)) {
    return `The file has no process with the id ${bpmnProcessId}, so it is not a version of this process.`;
  }
  return null;
}
