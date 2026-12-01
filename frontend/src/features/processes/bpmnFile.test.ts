import { describe, expect, it } from "vitest";
import { bpmnFileProblem } from "./bpmnFile";

const bpmn = (id: string) =>
  `<?xml version="1.0"?><bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL"><bpmn:process id="${id}"/></bpmn:definitions>`;

describe("bpmnFileProblem", () => {
  it("accepts a file holding the process being edited", () => {
    expect(bpmnFileProblem(bpmn("CUTI-L2-PERMINTAAN"), "CUTI-L2-PERMINTAAN")).toBeNull();
  });

  it("refuses another process", () => {
    expect(bpmnFileProblem(bpmn("OTHER"), "CUTI-L2-PERMINTAAN")).toMatch(/no process with the id CUTI-L2-PERMINTAAN/);
  });

  it("refuses a file that is not BPMN", () => {
    expect(bpmnFileProblem("not xml <", "X")).toBe("The file is not valid XML.");
    expect(bpmnFileProblem("<a/>", "X")).toBe("The file has no BPMN process.");
  });
});
