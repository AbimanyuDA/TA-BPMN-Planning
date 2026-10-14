"""Which files import which, and which functions call which.

Imports are resolved for relative and `@/` TypeScript paths and for Go packages under the module
in go.mod. A call becomes a link only when the called name is defined exactly once among the files
the caller can see (its own file, its Go package, the files it imports); anything ambiguous is
left out rather than guessed.
"""

import re
from collections import defaultdict
from pathlib import PurePosixPath

_TS_EXTENSIONS = (".ts", ".tsx", ".js", ".jsx", "/index.ts", "/index.tsx", "/index.js")
_GO_MODULE = re.compile(r"^module\s+(\S+)", re.MULTILINE)
_CALL = re.compile(r"\b([A-Za-z_]\w*)\s*\(")
_KEYWORDS = frozenset(
    {
        "if",
        "for",
        "switch",
        "return",
        "func",
        "function",
        "while",
        "catch",
        "new",
        "typeof",
        "super",
        "await",
        "async",
        "def",
        "class",
        "print",
        "len",
        "make",
        "append",
        "string",
        "int",
        "error",
    }
)


class ImportResolver:
    def __init__(self, paths: set[str], read: "dict[str, str]") -> None:
        self._paths = paths
        self._go_modules = {
            str(PurePosixPath(p).parent): m.group(1)
            for p in paths
            if p.endswith("go.mod") and (m := _GO_MODULE.search(read.get(p, "")))
        }
        self._package_roots = sorted(
            (str(PurePosixPath(p).parent) for p in paths if p.endswith("package.json")),
            key=len,
            reverse=True,
        )
        self._go_dirs: dict[str, list[str]] = defaultdict(list)
        for p in paths:
            if p.endswith(".go") and not p.endswith("_test.go"):
                self._go_dirs[str(PurePosixPath(p).parent)].append(p)

    def resolve(self, importer: str, language: str, source: str) -> list[str]:
        if language == "go":
            return self._go(source)
        if language in ("typescript", "tsx", "javascript"):
            target = self._ts(importer, _module_specifier(source))
            return [target] if target else []
        return []

    def go_package(self, path: str) -> list[str]:
        return self._go_dirs.get(str(PurePosixPath(path).parent), [])

    def _go(self, source: str) -> list[str]:
        spec = source.split()[-1].strip('"')
        for root, module in self._go_modules.items():
            if spec == module or spec.startswith(module + "/"):
                relative = spec[len(module) :].lstrip("/")
                directory = str(PurePosixPath(root) / relative) if root != "." else relative
                return self._go_dirs.get(directory, [])
        return []

    def _ts(self, importer: str, spec: str) -> str | None:
        if spec.startswith("."):
            base = PurePosixPath(importer).parent / spec
        elif spec.startswith("@/"):
            root = next((r for r in self._package_roots if importer.startswith(r + "/")), "")
            base = PurePosixPath(root) / spec[2:] if root else PurePosixPath(spec[2:])
        else:
            return None
        normal = _normpath(str(base))
        if normal in self._paths:
            return normal
        return next((normal + ext for ext in _TS_EXTENSIONS if normal + ext in self._paths), None)


def called_names(text: str) -> set[str]:
    return {name for name in _CALL.findall(text) if name not in _KEYWORDS}


def _module_specifier(source: str) -> str:
    """`import { a } from "@/lib/api";` -> `@/lib/api`."""
    match = re.search(
        r"""from\s+["']([^"']+)["']|^["']([^"']+)["']$|require\(["']([^"']+)["']\)""",
        source.strip(),
    )
    if not match:
        return source.strip().strip("\"'")
    return next(group for group in match.groups() if group)


def _normpath(path: str) -> str:
    parts: list[str] = []
    for part in path.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if parts:
                parts.pop()
        else:
            parts.append(part)
    return "/".join(parts)
