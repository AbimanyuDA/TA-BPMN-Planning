import type { PlanStep } from "@/lib/api/types";

export type Service = "frontend" | "backend" | "database" | "tests";
export const SERVICE_ORDER: Service[] = ["frontend", "backend", "database", "tests"];

const TEST_FILE = /(^|\/)(e2e|tests?|__tests__)\/|[._-](test|spec)\.[a-z]+$|_test\.go$/i;
const SCHEMA_FILE = /(^|\/)migrations?\/|\.sql$/i;
const FRONTEND_ROOT = /^(frontend|web|client|ui)\//i;
const BACKEND_ROOT = /^(backend|server|api|services?)\//i;

/**
 * Which part of the system a step changes, from its file path first and its layer second:
 * schema files are the database, test files are tests, and the top folder separates the
 * frontend from the backend (a backend store that runs queries is backend code).
 */
export function serviceOf(step: PlanStep): Service {
  return serviceOfPath(step.target.path, step.layer);
}

/** The same rule for any file, from its path and the layer the index gave it. */
export function serviceOfPath(path: string, layer: string): Service {
  if (layer === "test" || TEST_FILE.test(path)) return "tests";
  if (SCHEMA_FILE.test(path)) return "database";
  if (FRONTEND_ROOT.test(path)) return "frontend";
  if (BACKEND_ROOT.test(path)) return "backend";
  return layer === "ui" || layer === "style" ? "frontend" : "backend";
}

export interface ServiceGroup {
  service: Service;
  steps: PlanStep[];
  created: number; // files, not steps: two steps on one file count once
  changed: number;
  removed: number;
}

export function groupByService(steps: PlanStep[]): ServiceGroup[] {
  return SERVICE_ORDER.flatMap((service) => {
    const own = steps.filter((s) => serviceOf(s) === service);
    if (own.length === 0) return [];
    const files = (action: PlanStep["action"]) => new Set(own.filter((s) => s.action === action).map((s) => s.target.path)).size;
    return [{ service, steps: own, created: files("CREATE"), changed: files("MODIFY"), removed: files("DELETE") }];
  });
}
