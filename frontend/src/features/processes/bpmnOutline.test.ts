import { describe, expect, it } from "vitest";
import { processesInXml } from "./bpmnOutline";

const NS = 'xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL"';

describe("processesInXml", () => {
  it("names each process after its pool when there is one", () => {
    const xml = `<bpmn:definitions ${NS}>
      <bpmn:collaboration id="C"><bpmn:participant id="PA" name="Mini ERP" processRef="P1"/></bpmn:collaboration>
      <bpmn:process id="P1" name="Procure to pay"/><bpmn:process id="P2" name="Returns"/>
    </bpmn:definitions>`;

    expect(processesInXml(xml)).toEqual([
      { id: "P1", name: "Mini ERP" },
      { id: "P2", name: "Returns" },
    ]);
  });

  it("returns nothing for text that is not XML", () => {
    expect(processesInXml("not xml <")).toEqual([]);
  });
});
