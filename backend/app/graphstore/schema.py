from typing import LiteralString

# Idempotent: Neo4j skips a constraint that already exists.
SCHEMA_STATEMENTS: tuple[LiteralString, ...] = (
    "CREATE CONSTRAINT project_id IF NOT EXISTS FOR (p:Project) REQUIRE p.id IS UNIQUE",
    "CREATE CONSTRAINT project_root IF NOT EXISTS FOR (p:Project) REQUIRE p.root_path IS UNIQUE",
)
