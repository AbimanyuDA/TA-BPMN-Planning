import { describe, expect, it } from "vitest";
import { shortenHome } from "./format";

describe("shortenHome", () => {
  it("replaces a macOS or Linux home prefix with ~", () => {
    expect(shortenHome("/Users/abi/Project/erp")).toBe("~/Project/erp");
    expect(shortenHome("/home/abi/erp")).toBe("~/erp");
  });

  it("leaves other paths alone", () => {
    expect(shortenHome("/srv/erp")).toBe("/srv/erp");
  });
});
