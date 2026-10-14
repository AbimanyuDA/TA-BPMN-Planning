"""Static links between the layers of a project: route <-> handler, frontend call -> route, code ->
table, component -> CSS rule, code -> BPMN trace id, file -> file, function -> function.

All of it is best effort and pattern based; every link the planner uses still has to be backed by
the code excerpt it points to.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field

from app.core.layers import Layer
from app.indexing.chunker import CodeSymbol, ParsedFile
from app.indexing.imports import ImportResolver, called_names
from app.indexing.routes import (
    Source,
    handler_name,
    normalise_route,
    path_literals,
    registrations,
    route_matches,
)
from app.indexing.scanner import ScannedFile

_GENERIC_TRACE = re.compile(r"\b[A-Z]{2,6}-[A-Z]{2,6}-\d{3}\b")
_WRITE = re.compile(
    r"\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM|MERGE\s+INTO)\s+\"?([A-Za-z_]\w*)", re.IGNORECASE
)
_READ = re.compile(r"\b(?:FROM|JOIN)\s+\"?([A-Za-z_]\w*)", re.IGNORECASE)
_CLASS_ATTR = re.compile(r"""\bclass(?:Name)?\s*=\s*(\{[^}]*\}|"[^"]*"|'[^']*')""")
_QUOTED = re.compile(r"""["'`]([^"'`]+)["'`]""")
FRONTEND_LAYERS = frozenset({Layer.UI, Layer.API, Layer.STATE})
FRONTEND_LANGUAGES = frozenset({"tsx", "typescript", "javascript", "vue", "svelte", "html"})


@dataclass(frozen=True)
class IndexedFile:
    file: ScannedFile
    layer: Layer
    parsed: ParsedFile


@dataclass(frozen=True)
class Route:
    method: str
    path: str
    normalised: str
    source: Source
    symbol_id: str  # where it is registered or documented
    handler_id: str | None = None


@dataclass(frozen=True)
class RouteRequest:
    symbol_id: str
    path: str  # file making the call
    method: str
    normalised: str
    line: int
    confidence: float


@dataclass(frozen=True)
class CodeLinks:
    routes: tuple[Route, ...] = ()
    requests: tuple[RouteRequest, ...] = ()
    table_definitions: tuple[tuple[str, str], ...] = ()  # (symbol, table)
    table_uses: tuple[tuple[str, str, str], ...] = ()  # (symbol, table, READS|WRITES)
    style_uses: tuple[tuple[str, str, str], ...] = ()  # (symbol, css symbol, class)
    trace_mentions: tuple[tuple[str, str], ...] = ()  # (symbol, trace id)
    imports: tuple[tuple[str, str], ...] = ()  # (file, file)
    calls: tuple[tuple[str, str, float], ...] = ()  # (symbol, symbol, confidence)
    stats: dict[str, int] = field(default_factory=dict, compare=False)


def extract_links(
    files: list[IndexedFile], known_trace_ids: frozenset[str] = frozenset()
) -> CodeLinks:
    texts = {f.file.path: f.file.read_text() for f in files}
    lookup = _SymbolLookup(files)
    routes = _routes(files, texts, lookup)
    resolver = ImportResolver(set(texts), texts)
    imports = _imports(files, resolver)
    links = CodeLinks(
        routes=tuple(routes),
        requests=tuple(_requests(files, texts, lookup, routes)),
        table_definitions=tuple(
            (s.id, t) for f in files for s in f.parsed.symbols for t in s.tables_defined
        ),
        table_uses=tuple(_table_uses(files, texts, lookup)),
        style_uses=tuple(_style_uses(files, texts, lookup)),
        trace_mentions=tuple(_trace_mentions(files, texts, lookup, known_trace_ids)),
        imports=tuple(imports),
        calls=tuple(_calls(files, texts, lookup, resolver, imports)),
    )
    stats = {
        "routes": len({(r.method, r.normalised) for r in links.routes}),
        "requests": len(links.requests),
        "tables": len({t for _, t in links.table_definitions}),
        "table_uses": len(links.table_uses),
        "style_uses": len(links.style_uses),
        "trace_mentions": len(links.trace_mentions),
        "imports": len(links.imports),
        "calls": len(links.calls),
    }
    return CodeLinks(**{**links.__dict__, "stats": stats})


class _SymbolLookup:
    def __init__(self, files: list[IndexedFile]) -> None:
        # A symbol's chunks start at its doc comment, so a trace id written there counts too.
        self._first_line: dict[str, int] = {}
        for f in files:
            for chunk in f.parsed.chunks:
                current = self._first_line.get(chunk.symbol_id, chunk.start_line)
                self._first_line[chunk.symbol_id] = min(current, chunk.start_line)
        self.by_file: dict[str, list[CodeSymbol]] = {
            f.file.path: list(f.parsed.symbols) for f in files
        }
        self.by_name: dict[str, list[CodeSymbol]] = defaultdict(list)
        for symbols in self.by_file.values():
            for symbol in symbols:
                if symbol.kind not in (
                    "module",
                    "text_window",
                    "doc_section",
                    "css_rule",
                    "migration",
                ):
                    self.by_name[symbol.name].append(symbol)

    def at(self, path: str, line: int) -> CodeSymbol | None:
        """The narrowest symbol covering a line; `module` only when nothing else does."""
        covering = [
            s
            for s in self.by_file.get(path, [])
            if self._first_line.get(s.id, s.start_line) <= line <= s.end_line
        ]
        named = [s for s in covering if s.kind != "module"] or covering
        return min(named, key=lambda s: s.end_line - s.start_line, default=None)

    def in_file(self, path: str, name: str) -> CodeSymbol | None:
        return next((s for s in self.by_file.get(path, []) if s.name == name), None)


def _routes(files: list[IndexedFile], texts: dict[str, str], lookup: _SymbolLookup) -> list[Route]:
    routes = []
    for f in files:
        if f.layer == Layer.TEST:
            continue
        for reg in registrations(f.file.language, texts[f.file.path]):
            where = lookup.at(f.file.path, reg.line)
            handler = (
                lookup.in_file(f.file.path, handler_name(reg.handler)) if reg.handler else None
            )
            if where:
                routes.append(
                    Route(
                        reg.method,
                        reg.path,
                        normalise_route(reg.path),
                        "code",
                        where.id,
                        handler.id if handler else None,
                    )
                )
        for symbol in f.parsed.symbols:
            if symbol.kind == "api_operation":
                method, _, path = symbol.name.partition(" ")
                routes.append(Route(method, path, normalise_route(path), "openapi", symbol.id))
    return routes


def _requests(
    files: list[IndexedFile], texts: dict[str, str], lookup: _SymbolLookup, routes: list[Route]
) -> list[RouteRequest]:
    served = [r for r in routes if r.source == "code"]
    best: dict[tuple[str, str, str], RouteRequest] = {}
    for f in files:
        if f.file.language not in FRONTEND_LANGUAGES or f.layer not in FRONTEND_LAYERS:
            continue
        for literal in path_literals(texts[f.file.path]):
            matches = [r for r in served if route_matches(literal.normalised, r.normalised)]
            if literal.method:
                matches = [r for r in matches if r.method in (literal.method, "ANY")] or matches
            symbol = lookup.at(f.file.path, literal.line)
            if not symbol:
                continue
            for method, path in {(r.method, r.normalised) for r in matches}:
                confidence = 0.9 if literal.method or len(matches) == 1 else 0.6
                key = (symbol.id, method, path)
                # Several literals in one function can hit the same route: keep the surest one.
                if key not in best or best[key].confidence < confidence:
                    best[key] = RouteRequest(
                        symbol.id, f.file.path, method, path, literal.line, confidence
                    )
    return list(best.values())


def _table_uses(
    files: list[IndexedFile], texts: dict[str, str], lookup: _SymbolLookup
) -> list[tuple[str, str, str]]:
    tables = {t for f in files for s in f.parsed.symbols for t in s.tables_defined}
    uses: set[tuple[str, str, str]] = set()
    for f in files:
        if f.file.language == "sql" or f.layer in (Layer.DOCS, Layer.TEST):
            continue
        text = texts[f.file.path]
        for pattern, kind in ((_WRITE, "WRITES"), (_READ, "READS")):
            for match in pattern.finditer(text):
                table = match.group(1)
                symbol = lookup.at(f.file.path, text.count("\n", 0, match.start()) + 1)
                if (
                    table in tables
                    and symbol
                    and not (kind == "READS" and _preceded_by_delete(text, match.start()))
                ):
                    uses.add((symbol.id, table, kind))
    return sorted(uses)


def _preceded_by_delete(text: str, offset: int) -> bool:
    return text[max(0, offset - 8) : offset].upper().rstrip().endswith("DELETE")


def _style_uses(
    files: list[IndexedFile], texts: dict[str, str], lookup: _SymbolLookup
) -> list[tuple[str, str, str]]:
    rules: dict[str, list[str]] = defaultdict(list)
    for f in files:
        for symbol in f.parsed.symbols:
            for cls in symbol.css_classes:
                rules[cls].append(symbol.id)
    uses: set[tuple[str, str, str]] = set()
    for f in files:
        if f.file.language not in FRONTEND_LANGUAGES:
            continue
        text = texts[f.file.path]
        for match in _CLASS_ATTR.finditer(text):
            owner = lookup.at(f.file.path, text.count("\n", 0, match.start()) + 1)
            if owner is None:
                continue
            value = match.group(1)
            strings = _QUOTED.findall(value) if value.startswith("{") else [value[1:-1]]
            for cls in {c for s in strings for c in s.split()}:
                uses.update((owner.id, rule, cls) for rule in rules.get(cls, []))
    return sorted(uses)


def _trace_mentions(
    files: list[IndexedFile], texts: dict[str, str], lookup: _SymbolLookup, known: frozenset[str]
) -> list[tuple[str, str]]:
    known_pattern = (
        re.compile(
            r"\b(" + "|".join(re.escape(k) for k in sorted(known, key=len, reverse=True)) + r")\b"
        )
        if known
        else None
    )
    mentions: set[tuple[str, str]] = set()
    for f in files:
        text = texts[f.file.path]
        for pattern in filter(None, (_GENERIC_TRACE, known_pattern)):
            for match in pattern.finditer(text):
                symbol = lookup.at(f.file.path, text.count("\n", 0, match.start()) + 1)
                if symbol:
                    mentions.add((symbol.id, match.group(0)))
    return sorted(mentions)


def _imports(files: list[IndexedFile], resolver: ImportResolver) -> list[tuple[str, str]]:
    edges: set[tuple[str, str]] = set()
    for f in files:
        for source in f.parsed.imports:
            for target in resolver.resolve(f.file.path, f.file.language, source):
                if target != f.file.path:
                    edges.add((f.file.path, target))
    return sorted(edges)


def _calls(
    files: list[IndexedFile],
    texts: dict[str, str],
    lookup: _SymbolLookup,
    resolver: ImportResolver,
    imports: list[tuple[str, str]],
) -> list[tuple[str, str, float]]:
    imported: dict[str, set[str]] = defaultdict(set)
    for source, target in imports:
        imported[source].add(target)
    interface_methods = _go_interface_methods(files, texts)
    calls: set[tuple[str, str, float]] = set()
    for f in files:
        if f.parsed.parse_mode != "AST" or f.file.language in (
            "css",
            "scss",
            "sql",
            "markdown",
            "yaml",
            "json",
        ):
            continue
        visible = {f.file.path} | imported[f.file.path]
        if f.file.language == "go":
            visible |= set(resolver.go_package(f.file.path))
        lines = texts[f.file.path].splitlines()
        for symbol in f.parsed.symbols:
            if symbol.kind in ("module", "text_window"):
                continue
            body = "\n".join(lines[symbol.start_line - 1 : symbol.end_line])
            for name in called_names(body) - {symbol.name}:
                targets = [
                    s
                    for s in lookup.by_name.get(name, [])
                    if s.path in visible and s.id != symbol.id
                ]
                if len(targets) == 1:
                    calls.add((symbol.id, targets[0].id, 0.8))
                elif not targets and any(name in interface_methods.get(v, ()) for v in visible):
                    calls.update(
                        (symbol.id, impl.id, 0.5) for impl in _implementations(lookup, name, f)
                    )
    return sorted(calls)


_GO_INTERFACE = re.compile(r"type\s+\w+\s+interface\s*\{([^}]*)\}", re.DOTALL)
_GO_INTERFACE_METHOD = re.compile(r"^\s*([A-Z]\w*)\s*\(", re.MULTILINE)
MAX_IMPLEMENTATIONS = 3


def _go_interface_methods(files: list[IndexedFile], texts: dict[str, str]) -> dict[str, set[str]]:
    """Method names declared in Go interfaces, per file. Clean architecture calls repositories
    through such interfaces, so a plain name lookup would stop at the use case."""
    methods: dict[str, set[str]] = {}
    for f in files:
        if f.file.language == "go":
            found = {
                m
                for body in _GO_INTERFACE.findall(texts[f.file.path])
                for m in _GO_INTERFACE_METHOD.findall(body)
            }
            if found:
                methods[f.file.path] = found
    return methods


def _implementations(lookup: _SymbolLookup, name: str, caller: IndexedFile) -> list[CodeSymbol]:
    """Go methods with that name outside the caller's file; skipped when there are too many to
    be a meaningful guess."""
    candidates = [
        s
        for s in lookup.by_name.get(name, [])
        if s.kind == "method"
        and s.path.endswith(".go")
        and not s.path.endswith("_test.go")
        and s.path != caller.file.path
    ]
    return candidates if len(candidates) <= MAX_IMPLEMENTATIONS else []
