import { describe, expect, it } from "vitest";
import { fingerprint } from "./hash";

describe("fingerprint", () => {
  it("is stable and differs for different text", () => {
    expect(fingerprint("<bpmn/>")).toBe(fingerprint("<bpmn/>"));
    expect(fingerprint("<bpmn/>")).not.toBe(fingerprint("<bpmn />"));
    expect(fingerprint("")).toMatch(/^0-[0-9a-f]{16}$/);
  });
});
