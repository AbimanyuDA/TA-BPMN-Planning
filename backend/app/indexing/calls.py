"""Which function calls which, from the text of each function body.

A call is either bare (`respond(...)`) or a selector call (`h.svc.Create(...)`). The two resolve
differently:

- a bare call goes to the function of that name visible to the caller (its file, its Go package,
  the files it imports);
- a selector call goes to a function or method of that name elsewhere. A method of the caller's own
  file only counts when the receiver itself is the qualifier (`h.helper()` inside a `Handler`
  method), so `h.svc.Create()` inside `Handler.Create` reaches the use case, not itself;
- a selector call that reaches nothing visible may be a call through a Go interface. It then goes
  to the methods of that name whose type has every method of the interface (confidence 0.5).

A call becomes a link only when exactly one target remains; anything ambiguous is left out.
"""

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import PurePosixPath

from app.indexing.chunker import CodeSymbol
from app.indexing.imports import ImportResolver
from app.indexing.indexed import IndexedFile

DIRECT = 0.8
VIA_INTERFACE = 0.5
MAX_IMPLEMENTATIONS = 3
MAX_LINE = 2000  # longer lines (minified code, data) are not searched for calls

_CALL = re.compile(r"\b([A-Za-z_]\w*)\s*\(")
_QUALIFIER = re.compile(r"((?:[A-Za-z_]\w*\??\.)*[A-Za-z_]\w*)\??\.$")
_GO_RECEIVER = re.compile(r"^func\s*\(\s*(\w+)?\s*\*?\s*(\w+)")
_GO_INTERFACE = re.compile(r"\btype\s+(\w+)\s+interface\s*\{([^{}]{0,4000})\}")
_GO_INTERFACE_METHOD = re.compile(r"^\s*([A-Z]\w*)\s*\(", re.MULTILINE)
_NOT_CALLS = frozenset(
    {
        "if", "for", "switch", "return", "func", "function", "while", "catch", "new", "typeof",
        "super", "await", "async", "def", "class", "print", "len", "make", "append", "string",
        "int", "error", "elif", "with", "assert", "lambda", "not", "and", "or", "in", "is",
        "sizeof", "go", "defer", "select", "case", "range", "map", "chan", "var", "let", "const",
    }
)  # fmt: skip
NOT_CALLERS = frozenset(
    {
        "module",
        "text_window",
        "doc_section",
        "css_rule",
        "migration",
        "class",
        "struct",
        "interface",
        "impl",
        "type",
    }
)
NON_CODE = frozenset({"css", "scss", "sql", "markdown", "yaml", "json", "text", "dotenv"})


@dataclass(frozen=True)
class CallSite:
    name: str
    qualifier: str | None  # "h.svc" for h.svc.Create(); None for a bare call


@dataclass(frozen=True)
class _Interface:
    path: str
    name: str
    methods: frozenset[str]


def call_sites(body: str) -> list[CallSite]:
    sites: list[CallSite] = []
    for line in body.splitlines():
        if len(line) > MAX_LINE:
            continue
        for match in _CALL.finditer(line):
            name = match.group(1)
            if name in _NOT_CALLS:
                continue
            before = line[max(0, match.start() - 200) : match.start()]
            if before.endswith("."):
                qualifier = _QUALIFIER.search(before)
                sites.append(CallSite(name, qualifier.group(1) if qualifier else "?"))
            else:
                sites.append(CallSite(name, None))
    return sites


def function_body(symbol: CodeSymbol, lines: list[str], language: str) -> str:
    """The symbol's text without its declaration, so `def cancel(` or `func (h Handler) Create(`
    does not read as a call."""
    text = "\n".join(lines[symbol.start_line - 1 : symbol.end_line])
    if language == "python":
        kept = text.splitlines()
        while kept and (kept[0].lstrip().startswith("@") or not kept[0].rstrip().endswith(":")):
            kept.pop(0)
        return "\n".join(kept[1:])
    brace = text.find("{")
    return text[brace + 1 :] if brace >= 0 else ""


class CallResolver:
    def __init__(
        self,
        files: list[IndexedFile],
        texts: dict[str, str],
        resolver: ImportResolver,
        imports: Iterable[tuple[str, str]],
    ) -> None:
        self._resolver = resolver
        self._imported: dict[str, set[str]] = defaultdict(set)
        for source, target in imports:
            self._imported[source].add(target)
        self._by_name: dict[str, list[CodeSymbol]] = defaultdict(list)
        for f in files:
            for symbol in f.parsed.symbols:
                if symbol.kind not in NOT_CALLERS:
                    self._by_name[symbol.name].append(symbol)
        self._interfaces = [
            _Interface(f.file.path, name, frozenset(_GO_INTERFACE_METHOD.findall(body)))
            for f in files
            if f.file.language == "go"
            for name, body in _GO_INTERFACE.findall(texts[f.file.path])
        ]
        # Go method sets: (package directory, receiver type) -> method names.
        self._method_sets: dict[tuple[str, str], set[str]] = defaultdict(set)
        for symbols in self._by_name.values():
            for symbol in symbols:
                receiver = go_receiver(symbol)
                if receiver:
                    self._method_sets[(_directory(symbol.path), receiver[1])].add(symbol.name)

    def calls(self, f: IndexedFile, text: str) -> set[tuple[str, str, float]]:
        if f.parsed.parse_mode != "AST" or f.file.language in NON_CODE:
            return set()
        visible = {f.file.path} | self._imported[f.file.path]
        if f.file.language == "go":
            visible |= set(self._resolver.go_package(f.file.path))
        lines = text.splitlines()
        found: set[tuple[str, str, float]] = set()
        for symbol in f.parsed.symbols:
            if symbol.kind in NOT_CALLERS:
                continue
            body = function_body(symbol, lines, f.file.language)
            for site in call_sites(body):
                found |= {
                    (symbol.id, target.id, confidence)
                    for target, confidence in self._resolve(symbol, site, visible)
                }
        return found

    def _resolve(
        self, caller: CodeSymbol, site: CallSite, visible: set[str]
    ) -> list[tuple[CodeSymbol, float]]:
        named = [s for s in self._by_name.get(site.name, []) if s.id != caller.id]
        if site.qualifier is None:
            targets = [s for s in named if s.path in visible]
            return [(targets[0], DIRECT)] if len(targets) == 1 else []
        own_receiver = go_receiver(caller)
        on_self = site.qualifier in ("this", "self") or (
            own_receiver is not None and site.qualifier == own_receiver[0]
        )
        targets = [s for s in named if s.path in visible and (on_self or s.path != caller.path)]
        if len(targets) == 1:
            return [(targets[0], DIRECT)]
        if targets or on_self:
            return []
        return [(impl, VIA_INTERFACE) for impl in self._implementations(site.name, visible, caller)]

    def _implementations(
        self, name: str, visible: set[str], caller: CodeSymbol
    ) -> list[CodeSymbol]:
        interfaces = [i for i in self._interfaces if i.path in visible and name in i.methods]
        if not interfaces:
            return []
        found = []
        for symbol in self._by_name.get(name, []):
            receiver = go_receiver(symbol)
            if receiver is None or symbol.path == caller.path or symbol.path.endswith("_test.go"):
                continue
            methods = self._method_sets[(_directory(symbol.path), receiver[1])]
            if any(i.methods <= methods for i in interfaces):
                found.append(symbol)
        return found if len(found) <= MAX_IMPLEMENTATIONS else []


def go_receiver(symbol: CodeSymbol) -> tuple[str, str] | None:
    """(variable, type) of a Go method's receiver."""
    if symbol.kind != "method" or not symbol.path.endswith(".go") or not symbol.signature:
        return None
    match = _GO_RECEIVER.match(symbol.signature)
    if not match:
        return None
    return match.group(1) or "", match.group(2)


def _directory(path: str) -> str:
    return str(PurePosixPath(path).parent)
