"""Which files import which.

Imports are resolved for relative and `@/` TypeScript paths and for Go packages under the module
in go.mod. Calls are resolved in `calls.py`, using these imports for what a caller can see.
"""

import re
from collections import defaultdict
from pathlib import PurePosixPath

_TS_EXTENSIONS = (".ts", ".tsx", ".js", ".jsx", "/index.ts", "/index.tsx", "/index.js")
_GO_MODULE = re.compile(r"^module\s+(\S+)", re.MULTILINE)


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

    def go_import(self, spec: str) -> list[str]:
        """The files of the package an import path names, if it is part of this repository."""
        return self._go(f'"{spec}"') if spec else []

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


def _module_specifier(source: str) -> str:
    """`import { a } from "@/lib/api";` -> `@/lib/api`; also `import "./panel.css";`."""
    match = re.search(
        r"""from\s+["']([^"']+)["']|^import\s+["']([^"']+)["']|^["']([^"']+)["']$"""
        r"""|require\(["']([^"']+)["']\)""",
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
