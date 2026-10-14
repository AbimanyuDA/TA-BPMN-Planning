import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/api/errors";
import { toProjectFormErrors } from "./projectFormErrors";

describe("toProjectFormErrors", () => {
  it("puts folder problems on the folder field", () => {
    const error = new ApiError(422, "FOLDER_NOT_FOUND", "No folder exists at /nope.");

    expect(toProjectFormErrors(error)).toEqual({ rootPath: "No folder exists at /nope." });
  });

  it("keeps the existing project id for a duplicate folder", () => {
    const error = new ApiError(409, "PROJECT_EXISTS", "Already registered.", { project_id: "p7" });

    expect(toProjectFormErrors(error)).toEqual({ form: "Already registered.", existingProjectId: "p7" });
  });

  it("maps validation field paths to form fields", () => {
    const error = new ApiError(422, "INVALID_INPUT", "Some fields are invalid.", {
      fields: [{ field: "body.name", message: "String should have at least 1 character" }],
    });

    expect(toProjectFormErrors(error)).toEqual({
      name: "String should have at least 1 character",
      rootPath: undefined,
      rules: undefined,
    });
  });

  it("puts a rule error on the editor row it came from, skipping rows that were not sent", () => {
    const error = new ApiError(422, "INVALID_INPUT", "Some fields are invalid.", {
      fields: [{ field: "body.layer_rules.1.glob", message: "must not contain '..'" }],
    });

    // Rows 0 and 2 were sent; row 1 was empty and dropped.
    expect(toProjectFormErrors(error, [0, 2]).rules).toEqual({ 2: "must not contain '..'" });
  });

  it("falls back to a form-level message", () => {
    expect(toProjectFormErrors(new ApiError(503, "NEO4J_UNAVAILABLE", "Neo4j is down."))).toEqual({
      form: "Neo4j is down.",
    });
    expect(toProjectFormErrors(new Error("boom"))).toEqual({
      form: "The project could not be created. Try again.",
    });
  });
});
