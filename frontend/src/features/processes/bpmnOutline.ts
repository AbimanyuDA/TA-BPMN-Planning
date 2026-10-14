/** Process ids and names in an uploaded BPMN file, read in the browser before sending it. */
export function processesInXml(xml: string): { id: string; name: string }[] {
  const doc = new DOMParser().parseFromString(xml, "application/xml");
  if (doc.getElementsByTagName("parsererror").length > 0) return [];
  const BPMN = "http://www.omg.org/spec/BPMN/20100524/MODEL";
  const participants = new Map<string, string>();
  for (const participant of Array.from(doc.getElementsByTagNameNS(BPMN, "participant"))) {
    const ref = participant.getAttribute("processRef");
    if (ref) participants.set(ref, participant.getAttribute("name") ?? "");
  }
  return Array.from(doc.getElementsByTagNameNS(BPMN, "process")).map((process) => {
    const id = process.getAttribute("id") ?? "";
    return { id, name: participants.get(id) || process.getAttribute("name") || id };
  });
}
