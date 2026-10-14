"""Static links between the layers of a project: route <-> handler, frontend call -> route, code ->
table, component -> CSS rule, code -> BPMN trace id, file -> file, function -> function.

All of it is best effort and pattern based; every link the planner uses still has to be backed by
the code excerpt it points to.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from app.core.layers import Layer
from app.indexing.calls import CallResolver, go_receiver
from app.indexing.chunker import CodeSymbol
from app.indexing.imports import ImportResolver
from app.indexing.indexed import IndexedFile
from app.indexing.mounts import Mounts, go_mounts
from app.indexing.routes import (
    Source,
    handler_name,
    normalise_route,
    path_literals,
    registrations,
    route_matches,
)

_GENERIC_TRACE = re.compile(r"\b[A-Z]{2,6}-[A-Z]{2,6}-\d{3}\b")
# A table name, optionally schema-qualified and quoted: orders, "orders", public.orders.
_TABLE = r"\"?(?:[A-Za-z_]\w*\"?\.\"?)?([A-Za-z_]\w*)"
_WRITE = re.compile(
    rf"\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM|MERGE\s+INTO)\s+{_TABLE}", re.IGNORECASE
)
_READ = re.compile(rf"\b(?:FROM|JOIN)\s+{_TABLE}", re.IGNORECASE)
# String literals of any of the usual languages; SQL in application code lives in them.
_STRING = re.compile(
    r'"""([\s\S]{0,20000}?)"""'
    r"|`([^`]{0,20000})`"
    r'|"((?:[^"\\\n]|\\.){0,5000})"'
    r"|'((?:[^'\\\n]|\\.){0,5000})'"
)
_ENTRY_STEMS = frozenset({"layout", "_app", "app", "main", "index", "root", "_document"})
MAX_RULES_PER_CLASS = 5
_SQL_START = re.compile(r"^\s*(SELECT|INSERT|UPDATE|DELETE|WITH|MERGE)\b", re.IGNORECASE)
_CLASS_ATTR = re.compile(
    r"""\bclass(?:Name)?\s*=\s*(\{[^}]{0,2000}\}|"[^"]{0,2000}"|'[^']{0,2000}')"""
)
_QUOTED = re.compile(r"""["'`]([^"'`]+)["'`]""")
FRONTEND_LAYERS = frozenset({Layer.UI, Layer.API, Layer.STATE})
FRONTEND_LANGUAGES = frozenset({"tsx", "typescript", "javascript", "vue", "svelte", "html"})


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
    resolver = ImportResolver(set(texts), texts)
    routes = _routes(files, texts, lookup, go_mounts(texts, resolver))
    imports = _imports(files, resolver)
    links = CodeLinks(
        routes=tuple(routes),
        requests=tuple(_requests(files, texts, lookup, routes)),
        table_definitions=tuple(
            (s.id, t) for f in files for s in f.parsed.symbols for t in s.tables_defined
        ),
        table_uses=tuple(_table_uses(files, texts, lookup)),
        style_uses=tuple(_style_uses(files, texts, lookup, imports)),
        trace_mentions=tuple(_trace_mentions(files, texts, lookup, known_trace_ids)),
        imports=tuple(imports),
        calls=tuple(_calls(files, texts, resolver, imports)),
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


def _routes(
    files: list[IndexedFile], texts: dict[str, str], lookup: _SymbolLookup, mounts: Mounts
) -> list[Route]:
    routes = []
    for f in files:
        if f.layer == Layer.TEST:
            continue
        for reg in registrations(f.file.language, texts[f.file.path]):
            where = lookup.at(f.file.path, reg.line)
            if not where:
                continue
            path = reg.path
            if f.file.language == "go":
                receiver = go_receiver(where)
                path = mounts.go_prefix(f.file.path, receiver[1] if receiver else None, where.name)
                path += reg.path
            handler = _handler(lookup, f.file.path, reg.handler) if reg.handler else None
            routes.append(
                Route(
                    reg.method,
                    path,
                    normalise_route(path),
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


def _handler(lookup: _SymbolLookup, path: str, expression: str) -> CodeSymbol | None:
    """The handler in the registering file, or else the only one of that name in its Go
    package (routes are often registered in a router file apart from the handlers)."""
    name = handler_name(expression)
    found = lookup.in_file(path, name)
    if found or not path.endswith(".go"):
        return found
    directory = str(PurePosixPath(path).parent)
    same_package = [
        s
        for s in lookup.by_name.get(name, [])
        if str(PurePosixPath(s.path).parent) == directory and not s.path.endswith("_test.go")
    ]
    return same_package[0] if len(same_package) == 1 else None


def _requests(
    files: list[IndexedFile], texts: dict[str, str], lookup: _SymbolLookup, routes: list[Route]
) -> list[RouteRequest]:
    served = [r for r in routes if r.source == "code"]
    # A file that registers routes is server code; its path literals are not requests.
    registering = {r.symbol_id.split("::", 1)[0] for r in served}
    best: dict[tuple[str, str, str], RouteRequest] = {}
    for f in files:
        if (
            f.file.language not in FRONTEND_LANGUAGES
            or f.layer not in FRONTEND_LAYERS
            or f.file.path in registering
        ):
            continue
        for literal in path_literals(texts[f.file.path]):
            matches = [r for r in served if route_matches(literal.normalised, r.normalised)]
            if literal.method:
                matches = [r for r in matches if r.method in (literal.method, "ANY")]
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
    """Reads and writes found in SQL string literals. Comments, imports and prose never count:
    `// update orders` or `import x from "users"` is not a query."""
    tables = {t for f in files for s in f.parsed.symbols for t in s.tables_defined}
    uses: set[tuple[str, str, str]] = set()
    for f in files:
        if f.file.language == "sql" or f.layer in (Layer.DOCS, Layer.TEST):
            continue
        text = texts[f.file.path]
        for literal in _STRING.finditer(text):
            sql = next(group for group in literal.groups() if group is not None)
            sql = sql.replace('\\"', '"').replace("\\'", "'")
            if not _SQL_START.match(sql):
                continue
            symbol = lookup.at(f.file.path, text.count("\n", 0, literal.start()) + 1)
            if symbol is None:
                continue
            for pattern, kind in ((_WRITE, "WRITES"), (_READ, "READS")):
                for match in pattern.finditer(sql):
                    table = match.group(1)
                    if table in tables and not (
                        kind == "READS" and _preceded_by_delete(sql, match.start())
                    ):
                        uses.add((symbol.id, table, kind))
    return sorted(uses)


def _preceded_by_delete(text: str, offset: int) -> bool:
    return text[max(0, offset - 8) : offset].upper().rstrip().endswith("DELETE")


def _style_uses(
    files: list[IndexedFile],
    texts: dict[str, str],
    lookup: _SymbolLookup,
    imports: list[tuple[str, str]],
) -> list[tuple[str, str, str]]:
    """Component -> CSS rule for each class it uses, limited to stylesheets the component can
    see: ones it imports, ones next to it, and global ones (imported by an entry file such as a
    layout, or by nobody, i.e. linked from HTML). A class defined in more than a few visible
    rules is too generic to say anything and is left out."""
    css_files = {f.file.path for f in files if f.layer == Layer.STYLE}
    imported_by: dict[str, set[str]] = defaultdict(set)
    imported: dict[str, set[str]] = defaultdict(set)
    for source, target in imports:
        if target in css_files:
            imported_by[target].add(source)
            imported[source].add(target)
    global_css = {
        css
        for css in css_files
        if not imported_by[css]
        or any(PurePosixPath(i).stem.lower() in _ENTRY_STEMS for i in imported_by[css])
    }
    rules: dict[str, list[CodeSymbol]] = defaultdict(list)
    for f in files:
        for symbol in f.parsed.symbols:
            for cls in symbol.css_classes:
                rules[cls].append(symbol)
    uses: set[tuple[str, str, str]] = set()
    for f in files:
        if f.file.language not in FRONTEND_LANGUAGES:
            continue
        here = str(PurePosixPath(f.file.path).parent)
        visible = (
            global_css
            | imported[f.file.path]
            | {c for c in css_files if str(PurePosixPath(c).parent) == here}
        )
        text = texts[f.file.path]
        for match in _CLASS_ATTR.finditer(text):
            owner = lookup.at(f.file.path, text.count("\n", 0, match.start()) + 1)
            if owner is None:
                continue
            value = match.group(1)
            strings = _QUOTED.findall(value) if value.startswith("{") else [value[1:-1]]
            for cls in {c for s in strings for c in s.split()}:
                found = [r for r in rules.get(cls, []) if r.path in visible]
                if len(found) <= MAX_RULES_PER_CLASS:
                    uses.update((owner.id, rule.id, cls) for rule in found)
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
    resolver: ImportResolver,
    imports: list[tuple[str, str]],
) -> list[tuple[str, str, float]]:
    calls = CallResolver(files, texts, resolver, imports)
    found: set[tuple[str, str, float]] = set()
    for f in files:
        found |= calls.calls(f, texts[f.file.path])
    return sorted(found)
