"""Which layer a file belongs to, from its path and type. Project rules (set by the user) win.

Checked in order, first match wins: test, style, db, api, state, usecase, ui, docs, config. The
order matters: `purchasing/application/service_test.go` is a test before it is a use case.
"""

import re
from pathlib import PurePosixPath

import pathspec

from app.core.layers import Layer
from app.projects.models import LayerRule

_TEST = re.compile(
    r"(^|/)(tests?|__tests__|e2e|spec|specs)/|_test\.\w+$|\.(test|spec)\.\w+$|(^|/)test_[^/]+\.py$"
)
_DB_DIRS = re.compile(
    r"(^|/)(migrations?|repositor(y|ies)|postgres|mysql|sqlite|persistence|database|db|store|stores|models?|schema)/"
)
_API_DIRS = re.compile(
    r"(^|/)(http|handlers?|controllers?|routes?|routers?|api|endpoints?|rest|graphql)(/|\.\w+$)"
)
_STATE = re.compile(
    r"(^|/)(state|states|workflow|workflows|status)(/|\.\w+$)|(status|state|transition|workflow|machine)[^/]*\.\w+$"
)
_USECASE_DIRS = re.compile(r"(^|/)(application|usecases?|use-cases?|services?|domain|core|logic)/")
_UI_DIRS = re.compile(r"(^|/)(app|pages|components|features|views|ui|layouts|screens)/")
_OPENAPI = re.compile(r"(^|/)(openapi|swagger)[^/]*\.(ya?ml|json)$")
_CONFIG_NAMES = re.compile(
    r"(^|/)(package\.json|go\.mod|tsconfig[^/]*\.json|pyproject\.toml|Dockerfile|Makefile|"
    r"[^/]*compose[^/]*\.ya?ml|[^/]*\.config\.\w+|\.env\.example)$"
)

UI_EXTENSIONS = {".tsx", ".jsx", ".vue", ".svelte", ".html"}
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
    if suffix == ".sql" or suffix == ".prisma" or _DB_DIRS.search(path):
        return Layer.DB
    if _OPENAPI.search(path):
        return Layer.API
    if _CONFIG_NAMES.search(path):
        return Layer.CONFIG
    if suffix == ".md" or path.startswith("docs/"):
        return Layer.DOCS
    if _API_DIRS.search(path) and suffix not in UI_EXTENSIONS:
        return Layer.API
    if _STATE.search(path):
        return Layer.STATE
    if _USECASE_DIRS.search(path):
        return Layer.USECASE
    if suffix in UI_EXTENSIONS or _UI_DIRS.search(path):
        return Layer.UI
    if suffix in DATA_EXTENSIONS:
        return Layer.CONFIG
    return Layer.USECASE
