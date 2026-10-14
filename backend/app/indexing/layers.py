"""Which layer a file belongs to, from its path and type. Project rules (set by the user) win.

Checked in order, first match wins: tests, styles, SQL, OpenAPI, config, docs, framework file-name
suffixes (`.controller.ts`, `.entity.ts`, ...), then folders for db, api, state, use case and ui.
The order matters: `purchasing/application/service_test.go` is a test before it is a use case.
"""

import re
from pathlib import PurePosixPath

import pathspec

from app.core.layers import Layer
from app.projects.models import LayerRule

_TEST = re.compile(
    r"(^|/)(tests?|__tests__|e2e|spec|specs)/|_test\.\w+$|\.(test|spec)\.\w+$|(^|/)test_[^/]+\.py$",
    re.IGNORECASE,
)
# Framework file-name conventions (Nest, Angular, Laravel and friends) say more than folders.
_SUFFIX_RULES: tuple[tuple[re.Pattern[str], Layer], ...] = (
    (re.compile(r"[._-](controller|router|routes|resolver|gateway)\.\w+$", re.I), Layer.API),
    (re.compile(r"[._-](entity|repository|model|migration)\.\w+$", re.I), Layer.DB),
    (re.compile(r"[._-](service|usecase|use-case|interactor)\.\w+$", re.I), Layer.USECASE),
    (re.compile(r"[._-](slice|reducer|machine)\.\w+$", re.I), Layer.STATE),
    # `cart.store.ts` is client state; `order_store.go` is data access.
    (re.compile(r"[._-]store\.(ts|js|mjs|tsx|jsx)$", re.I), Layer.STATE),
    (re.compile(r"[._-]stores?\.\w+$", re.I), Layer.DB),
)
_DB_DIRS = re.compile(
    r"(^|/)(migrations?|repositor(y|ies)|postgres|mysql|sqlite|persistence|database|db|models?)/",
    re.IGNORECASE,
)
# In other languages a store or schema folder is data access; in a frontend it is client state
# (redux, zustand) or validation (zod), so these only count outside JS/TS.
_DB_DIRS_SERVER_ONLY = re.compile(r"(^|/)(store|stores|schema)/", re.IGNORECASE)
_API_DIRS = re.compile(
    r"(^|/)(http|handlers?|controllers?|routes?|routers?|api|endpoints?|rest|graphql)(/|\.\w+$)",
    re.IGNORECASE,
)
_STATE_DIRS = re.compile(
    r"(^|/)(state|states|store|stores|workflow|workflows|status)(/|\.\w+$)", re.I
)
_STATE_NAMES = re.compile(r"(^|/)[^/]*(status|state|transition|workflow|machine)[^/]*\.\w+$", re.I)
_USECASE_DIRS = re.compile(
    r"(^|/)(application|usecases?|use-cases?|services?|domain|core|logic)/", re.IGNORECASE
)
_UI_DIRS = re.compile(r"(^|/)(app|pages|components|features|views|ui|layouts|screens)/", re.I)
_OPENAPI = re.compile(r"(^|/)(openapi|swagger)[^/]*\.(ya?ml|json)$", re.IGNORECASE)
_CONFIG_NAMES = re.compile(
    r"(^|/)(package\.json|go\.mod|tsconfig[^/]*\.json|pyproject\.toml|Dockerfile|Makefile|"
    r"[^/]*compose[^/]*\.ya?ml|[^/]*\.config\.\w+|\.env\.example)$"
)

UI_EXTENSIONS = {".tsx", ".jsx", ".vue", ".svelte", ".html"}
SCRIPT_EXTENSIONS = {".ts", ".js", ".mjs", ".cjs"}
STYLE_EXTENSIONS = {".css", ".scss", ".sass", ".less"}
DATA_EXTENSIONS = {".json", ".yaml", ".yml", ".toml"}


def classify(path: str, rules: list[LayerRule] | None = None) -> Layer:
    for rule in rules or []:
        if pathspec.GitIgnoreSpec.from_lines([rule.glob]).match_file(path):
            return rule.layer
    suffix = PurePosixPath(path).suffix.lower()

    if _TEST.search(path):
        return Layer.TEST
    if suffix in STYLE_EXTENSIONS:
        return Layer.STYLE
    if suffix in (".sql", ".prisma"):
        return Layer.DB
    if _OPENAPI.search(path):
        return Layer.API
    if _CONFIG_NAMES.search(path):
        return Layer.CONFIG
    if suffix == ".md" or path.startswith("docs/"):
        return Layer.DOCS
    for pattern, layer in _SUFFIX_RULES:
        if pattern.search(path):
            return layer
    script = suffix in SCRIPT_EXTENSIONS or suffix in UI_EXTENSIONS
    if _DB_DIRS.search(path) or (not script and _DB_DIRS_SERVER_ONLY.search(path)):
        return Layer.DB
    if _API_DIRS.search(path) and suffix not in UI_EXTENSIONS:
        return Layer.API
    if _STATE_DIRS.search(path) or (suffix not in UI_EXTENSIONS and _STATE_NAMES.search(path)):
        return Layer.STATE
    if _USECASE_DIRS.search(path):
        return Layer.USECASE
    # `app/` holds screens in Next.js but code in Python, Rails or Laravel.
    if suffix in UI_EXTENSIONS or (suffix in SCRIPT_EXTENSIONS and _UI_DIRS.search(path)):
        return Layer.UI
    if suffix in DATA_EXTENSIONS:
        return Layer.CONFIG
    return Layer.USECASE
