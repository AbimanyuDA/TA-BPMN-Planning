import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

// Start every run from an empty test database, so a run that failed half-way
// cannot leave a registered folder behind and cause a 409 next time.
export default function globalSetup(): void {
  const backend = fileURLToPath(new URL("../../backend", import.meta.url));
  const script = [
    "from neo4j import GraphDatabase",
    "d = GraphDatabase.driver('bolt://127.0.0.1:7688', auth=('neo4j', 'test-password'))",
    "d.execute_query('MATCH (n) DETACH DELETE n')",
    "d.close()",
  ].join("\n");
  execFileSync("uv", ["run", "python", "-c", script], { cwd: backend, stdio: "inherit" });
}
