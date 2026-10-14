// Shapes from docs/api-contract.md. Keep both in sync.

export const LAYERS = [
  "ui",
  "style",
  "api",
  "usecase",
  "db",
  "state",
  "test",
  "docs",
  "config",
] as const;
export type Layer = (typeof LAYERS)[number];

export interface LayerRule {
  glob: string;
  layer: Layer;
}

export interface Project {
  id: string;
  name: string;
  root_path: string;
  layer_rules: LayerRule[];
  created_at: string;
  updated_at: string;
}

export interface ProjectCreate {
  name: string;
  root_path: string;
  layer_rules?: LayerRule[];
}

export interface ProjectUpdate {
  name?: string;
  layer_rules?: LayerRule[];
}

export interface DirectoryEntry {
  name: string;
  path: string;
  markers: string[];
}

export interface DirectoryListing {
  path: string;
  parent: string | null;
  entries: DirectoryEntry[];
  shortcuts: { name: string; path: string }[];
  truncated: boolean;
}

export interface Health {
  status: "ok" | "degraded";
  neo4j: "up" | "down" | "auth_failed";
}
