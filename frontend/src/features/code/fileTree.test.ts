import { describe, expect, it } from "vitest";
import { buildTree, countChanges, onlyChanges, serviceOfPath } from "./fileTree";

const TODAY = [
  { path: "backend/internal/leave/application/service.go", layer: "usecase" },
  { path: "backend/migrations/000001_leave_requests.up.sql", layer: "db" },
  { path: "frontend/features/leave/leave-list.tsx", layer: "ui" },
  { path: "README.md", layer: "docs" },
];

describe("buildTree", () => {
  it("nests files under folders, folders first, by name", () => {
    const root = buildTree(TODAY, []);

    expect(root.children.map((c) => c.name)).toEqual(["backend", "frontend", "README.md"]);
    const backend = root.children[0];
    expect(backend?.children.map((c) => c.name)).toEqual(["internal", "migrations"]);
  });

  it("adds new files from the plan and marks changed and removed ones", () => {
    const root = buildTree(TODAY, [
      { path: "backend/migrations/000003_leave_allowances.up.sql", action: "CREATE", layer: "db" },
      { path: "backend/internal/leave/application/service.go", action: "MODIFY", layer: "usecase" },
      { path: "README.md", action: "DELETE", layer: "docs" },
    ]);

    const migrations = root.children[0]?.children[1];
    expect(migrations?.children.map((c) => [c.name, c.status])).toEqual([
      ["000001_leave_requests.up.sql", "same"],
      ["000003_leave_allowances.up.sql", "new"],
    ]);
    expect(root.children[2]?.status).toBe("removed");
    expect(countChanges(root)).toEqual({ new: 1, changed: 1, removed: 1 });
    const frontend = root.children[1];
    expect(frontend && countChanges(frontend)).toEqual({ new: 0, changed: 0, removed: 0 });
  });

  it("keeps only one service's files when asked", () => {
    const root = buildTree(TODAY, [], "database");

    expect(root.children.map((c) => c.name)).toEqual(["backend"]);
    expect(root.children[0]?.children.map((c) => c.name)).toEqual(["migrations"]);
  });

  it("can drop everything that does not change", () => {
    const root = onlyChanges(
      buildTree(TODAY, [{ path: "frontend/features/leave/leave-list.tsx", action: "MODIFY", layer: "ui" }]),
    );

    expect(root?.children.map((c) => c.name)).toEqual(["frontend"]);
  });
});

describe("serviceOfPath", () => {
  it.each([
    ["frontend/lib/api.ts", "api", "frontend"],
    ["backend/migrations/000001_x.up.sql", "db", "database"],
    ["backend/internal/leave/adapter/http/handler_test.go", "test", "tests"],
    ["backend/internal/leave/application/service.go", "usecase", "backend"],
  ] as const)("%s → %s", (path, layer, service) => {
    expect(serviceOfPath(path, layer)).toBe(service);
  });
});
