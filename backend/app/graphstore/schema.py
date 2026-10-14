from typing import LiteralString

# Idempotent: Neo4j skips a constraint that already exists.
SCHEMA_STATEMENTS: tuple[LiteralString, ...] = (
    "CREATE CONSTRAINT project_id IF NOT EXISTS FOR (p:Project) REQUIRE p.id IS UNIQUE",
    "CREATE CONSTRAINT project_root IF NOT EXISTS FOR (p:Project) REQUIRE p.root_path IS UNIQUE",
    "CREATE CONSTRAINT process_id IF NOT EXISTS FOR (p:Process) REQUIRE p.id IS UNIQUE",
    "CREATE CONSTRAINT process_identity IF NOT EXISTS FOR (p:Process) REQUIRE p.identity IS UNIQUE",
    "CREATE CONSTRAINT version_id IF NOT EXISTS FOR (v:ProcessVersion) REQUIRE v.id IS UNIQUE",
    "CREATE INDEX activity_key IF NOT EXISTS FOR (a:Activity) ON (a.version_id, a.key)",
    "CREATE CONSTRAINT trace_link_id IF NOT EXISTS FOR (l:TraceLink) REQUIRE l.id IS UNIQUE",
    "CREATE CONSTRAINT trace_link_identity IF NOT EXISTS "
    "FOR (l:TraceLink) REQUIRE l.identity IS UNIQUE",
    "CREATE CONSTRAINT plan_id IF NOT EXISTS FOR (p:Plan) REQUIRE p.id IS UNIQUE",
    "CREATE CONSTRAINT plan_version IF NOT EXISTS "
    "FOR (p:Plan) REQUIRE (p.process_id, p.version) IS UNIQUE",
    "CREATE CONSTRAINT plan_message_id IF NOT EXISTS FOR (m:PlanMessage) REQUIRE m.id IS UNIQUE",
    "CREATE CONSTRAINT exemption_identity IF NOT EXISTS "
    "FOR (e:LayerExemption) REQUIRE e.identity IS UNIQUE",
)
