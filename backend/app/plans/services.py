"""Which service a file belongs to: database, backend, frontend or tests. The web pages use the same
rule (frontend/src/features/plans/services.ts); keep the two in step."""

import re
from typing import Literal

Service = Literal["database", "backend", "frontend", "tests"]
BUILD_ORDER: tuple[Service, ...] = ("database", "backend", "frontend", "tests")

_TEST_FILE = re.compile(r"(^|/)(e2e|tests?|__tests__)/|[._-](test|spec)\.[a-z]+$|_test\.go$", re.I)
_SCHEMA_FILE = re.compile(r"(^|/)migrations?/|\.sql$", re.I)
_FRONTEND_ROOT = re.compile(r"^(frontend|web|client|ui)/", re.I)
_BACKEND_ROOT = re.compile(r"^(backend|server|api|services?)/", re.I)


def service_of(path: str, layer: str) -> Service:
    """The same rule as the web pages (frontend/src/features/plans/services.ts)."""
    if layer == "test" or _TEST_FILE.search(path):
        return "tests"
    if _SCHEMA_FILE.search(path):
        return "database"
    if _FRONTEND_ROOT.search(path):
        return "frontend"
    if _BACKEND_ROOT.search(path):
        return "backend"
    return "frontend" if layer in ("ui", "style") else "backend"
