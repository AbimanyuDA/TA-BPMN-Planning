"""Path prefixes that routers add to the routes registered under them.

- chi, across files: `api.Mount("/users", usersHandler.Routes())` in main.go, where
  `usersHandler := authhttp.UsersHandler{...}`, prefixes every route that the `Routes` method of
  `UsersHandler` (in the imported package) registers.
- chi, inline: `r.Route("/orders", func(r chi.Router) { r.Get("/{id}", ...) })`.
- FastAPI: `router = APIRouter(prefix="/orders")` prefixes `@router.get(...)`.

Without these, nested routes look like `/{id}` and would match any frontend path.
"""

import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from app.indexing.imports import ImportResolver

_GO_IMPORT_BLOCK = re.compile(r"\bimport\s*\(([^)]{0,20000})\)")
_GO_IMPORT_LINE = re.compile(r"^\s*(?:(\w+)\s+)?\"([^\"]+)\"\s*$", re.MULTILINE)
_GO_SINGLE_IMPORT = re.compile(r"^import\s+(?:(\w+)\s+)?\"([^\"]+)\"", re.MULTILINE)
_GO_CONSTRUCT = re.compile(r"\b(\w+)\s*:?=\s*&?(\w+)\.(\w+)\s*[{(]")
_GO_MOUNT = re.compile(r"\.Mount\(\s*\"(/[^\"]{0,500})\"\s*,([^\n]{0,400})")
_GO_CALL_ON = re.compile(r"\b(\w+)\.(\w+)\(\s*\)")
_CHI_ROUTE = re.compile(r"\.Route\(\s*\"(/[^\"]{0,500})\"\s*,\s*func\s*\([^)]{0,200}\)\s*\{")
_FASTAPI_ROUTER = re.compile(
    r"\b(\w+)\s*=\s*APIRouter\([^)]{0,500}?\bprefix\s*=\s*[\"']([^\"']{0,500})[\"']"
)


@dataclass(frozen=True)
class GoMount:
    directory: str  # package directory of the handler
    type: str | None  # receiver type, None when built by a constructor function
    method: str  # the method that returns the router
    prefix: str


@dataclass
class Mounts:
    go: list[GoMount] = field(default_factory=list)

    def go_prefix(self, path: str, receiver_type: str | None, method: str) -> str:
        directory = str(PurePosixPath(path).parent)
        for mount in self.go:
            if (
                mount.directory == directory
                and mount.method == method
                and mount.type in (None, receiver_type)
            ):
                return mount.prefix
        return ""


def go_mounts(texts: dict[str, str], resolver: ImportResolver) -> Mounts:
    mounts = Mounts()
    for path, text in texts.items():
        if not path.endswith(".go") or ".Mount(" not in text:
            continue
        packages = _go_imports(text)
        built = {var: (alias, name) for var, alias, name in _GO_CONSTRUCT.findall(text)}
        for prefix, rest in _GO_MOUNT.findall(text):
            for var, method in _GO_CALL_ON.findall(rest):
                if var not in built:
                    continue
                alias, name = built[var]
                files = resolver.go_import(packages.get(alias, ""))
                if files:
                    mounts.go.append(
                        GoMount(
                            str(PurePosixPath(files[0]).parent),
                            None if name.startswith("New") else name,
                            method,
                            prefix.rstrip("/"),
                        )
                    )
    return mounts


@dataclass(frozen=True)
class RouteBlocks:
    blocks: tuple[tuple[int, int, str], ...]  # (first line, last line, prefix), outermost first

    def prefix(self, line: int) -> str:
        return "".join(p for start, end, p in self.blocks if start <= line <= end)


def chi_route_blocks(text: str) -> RouteBlocks:
    """The inline `r.Route("/prefix", func(r chi.Router) {...})` blocks of a file."""
    blocks = []
    for match in _CHI_ROUTE.finditer(text):
        end = _block_end(text, match.end() - 1)
        blocks.append(
            (
                text.count("\n", 0, match.start()) + 1,
                text.count("\n", 0, end) + 1,
                match.group(1).rstrip("/"),
            )
        )
    return RouteBlocks(tuple(blocks))


def fastapi_prefixes(text: str) -> dict[str, str]:
    return {var: prefix.rstrip("/") for var, prefix in _FASTAPI_ROUTER.findall(text)}


def _go_imports(text: str) -> dict[str, str]:
    """Alias -> import path; an import without alias uses the last path element."""
    lines = [m for block in _GO_IMPORT_BLOCK.findall(text) for m in _GO_IMPORT_LINE.findall(block)]
    lines += _GO_SINGLE_IMPORT.findall(text)
    return {(alias or spec.rsplit("/", 1)[-1]): spec for alias, spec in lines}


def _block_end(text: str, open_brace: int) -> int:
    depth = 0
    for index in range(open_brace, len(text)):
        char = text[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
    return len(text)
