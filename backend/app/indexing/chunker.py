"""Turns a file into symbols (named units of code) and chunks (the text that gets searched).

Code goes through tree-sitter's `process()`; its top-level named items become symbols and the
lines no item covers (types, constants, route tables) become one `module` symbol, so nothing is
lost. CSS, SQL, Markdown and OpenAPI have their own splitters; anything else is cut into windows.
"""

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal

import tree_sitter_language_pack as tslp
import yaml
from tree_sitter_language_pack.options import ProcessConfig

from app.indexing.scanner import ScannedFile

ParseMode = Literal["AST", "TEXT"]

CODE_LANGUAGES = frozenset(
    {
        "go",
        "typescript",
        "tsx",
        "javascript",
        "python",
        "java",
        "kotlin",
        "php",
        "ruby",
        "csharp",
        "rust",
    }
)
# Everything parsed with a tree-sitter grammar: code plus stylesheets.
AST_LANGUAGES = CODE_LANGUAGES | {"css", "scss"}
SPLIT_LINES = 150  # symbols longer than this are searched as several chunks
WINDOW_LINES = 120
WINDOW_OVERLAP = 20
TEXT_WINDOW = 60
CSS_GROUP_LINES = 60
EMBED_CHARS = 2000
_COMMENT_PREFIXES = ("//", "#", "*", "/*", "--", '"""', "'''")
_HTTP_METHODS = ("get", "post", "put", "patch", "delete", "head", "options")


@dataclass(frozen=True)
class CodeSymbol:
    id: str
    path: str
    name: str
    kind: str
    start_line: int  # 1-based, inclusive
    end_line: int
    signature: str | None = None
    doc: str | None = None
    css_classes: tuple[str, ...] = ()
    tables_defined: tuple[str, ...] = ()


@dataclass(frozen=True)
class Chunk:
    id: str
    symbol_id: str
    path: str
    start_line: int
    end_line: int
    text: str
    text_hash: str
    embed_text: str


@dataclass(frozen=True)
class ParsedFile:
    parse_mode: ParseMode
    symbols: tuple[CodeSymbol, ...]
    chunks: tuple[Chunk, ...]
    imports: tuple[str, ...] = field(default=())
    error: str | None = None


def parse_file(file: ScannedFile) -> ParsedFile:
    text = file.read_text()
    lines = text.splitlines()
    try:
        if file.language in CODE_LANGUAGES:
            found = _code_symbols(file, text, lines)
            if found is not None:
                symbols, imports = found
                return _with_chunks(file, lines, symbols, "AST", imports)
        if file.language in ("css", "scss"):
            return _with_chunks(file, lines, _css_symbols(file, text), "AST")
        if file.language == "sql":
            return _with_chunks(file, lines, _sql_symbols(file, lines), "AST")
        if file.language == "markdown":
            return _with_chunks(file, lines, _markdown_symbols(file, lines), "AST")
        if file.language in ("yaml", "json") and _looks_like_openapi(text):
            operations = _openapi_symbols(file, text, lines)
            if operations:
                return _with_chunks(file, lines, operations, "AST")
    except Exception as exc:  # one bad file must not stop the index; it falls back to text
        return _text_windows(file, lines, error=f"{type(exc).__name__}: {exc}")
    return _text_windows(file, lines)


# --- code -------------------------------------------------------------------------------------


def _code_symbols(
    file: ScannedFile, text: str, lines: list[str]
) -> tuple[list[CodeSymbol], tuple[str, ...]] | None:
    config = ProcessConfig(
        language=file.language,
        structure=True,
        imports=True,
        max_source_bytes=2 * 1024 * 1024,
        parse_timeout_ms=3000,
    )
    result = tslp.process(text, config)
    items = [(item, False) for item in result.structure if item.name and item.span]
    # Methods of classes are worth finding on their own.
    for item, _ in list(items):
        if _kind(item) in ("class", "struct", "impl", "interface"):
            items += [(child, True) for child in item.children if child.name and child.span]
    if not items:
        return None

    symbols = [_code_symbol(file, item, lines, nested) for item, nested in items]
    symbols += _module_symbols(file, lines, symbols)
    symbols.sort(key=lambda s: (s.start_line, s.end_line))
    imports = tuple(i.source.strip() for i in result.imports if i.source)
    return symbols, imports


def _code_symbol(file: ScannedFile, item: Any, lines: list[str], nested: bool) -> CodeSymbol:
    start, end = item.span.start_line + 1, item.span.end_line + 1
    kind = _kind(item)
    if kind == "function" and file.language in ("tsx", "javascript") and item.name[:1].isupper():
        kind = "component"
    if nested and kind == "function":
        kind = "method"
    return CodeSymbol(
        id=_symbol_id(file.path, item.name, start),
        path=file.path,
        name=item.name,
        kind=kind,
        start_line=start,
        end_line=max(start, end),
        signature=(item.signature or "").strip() or None,
        doc=_leading_comment(lines, start),
    )


def _kind(item: Any) -> str:
    raw = repr(item.kind).lower()
    for kind in (
        "method",
        "function",
        "class",
        "struct",
        "interface",
        "enum",
        "impl",
        "index",
        "trait",
    ):
        if kind in raw:
            return kind
    return "symbol"


def _leading_comment(lines: list[str], start_line: int) -> str | None:
    """Comment lines directly above a symbol, which is where Go, TS and Java put documentation."""
    collected: list[str] = []
    index = start_line - 2
    while index >= 0:
        stripped = lines[index].strip()
        if not stripped.startswith(_COMMENT_PREFIXES):
            break
        collected.append(stripped.lstrip("/#*- ").strip())
        index -= 1
    return " ".join(reversed([c for c in collected if c])) or None


def _module_symbols(
    file: ScannedFile, lines: list[str], symbols: list[CodeSymbol]
) -> list[CodeSymbol]:
    covered: set[int] = set()
    for symbol in symbols:
        # A symbol's doc comment belongs to it, not to the module.
        first = symbol.start_line - _comment_span(lines, symbol.start_line)
        covered.update(range(first, symbol.end_line + 1))
    rest = [n for n in range(1, len(lines) + 1) if n not in covered and lines[n - 1].strip()]
    if len(rest) < 3:
        return []
    start, end = rest[0], rest[-1]
    return [
        CodeSymbol(
            id=_symbol_id(file.path, "module", start),
            path=file.path,
            name="(module)",
            kind="module",
            start_line=start,
            end_line=end,
        )
    ]


def _comment_span(lines: list[str], start_line: int) -> int:
    count, index = 0, start_line - 2
    while index >= 0 and lines[index].strip().startswith(_COMMENT_PREFIXES):
        count += 1
        index -= 1
    return count


# --- CSS --------------------------------------------------------------------------------------

_CLASS_SELECTOR = re.compile(r"\.(-?[_a-zA-Z][\w-]*)")


def _css_symbols(file: ScannedFile, text: str) -> list[CodeSymbol]:
    parser = tslp.get_parser(file.language)
    tree = parser.parse(text.encode("utf-8"))
    blocks = [n for n in tree.root_node.children if n.type != "comment"]
    groups: list[list[Any]] = []
    for node in blocks:
        if groups and node.end_point[0] - groups[-1][0].start_point[0] < CSS_GROUP_LINES:
            groups[-1].append(node)
        else:
            groups.append([node])

    symbols = []
    for group in groups:
        start, end = group[0].start_point[0] + 1, group[-1].end_point[0] + 1
        selectors = [_selector_text(n) for n in group]
        classes = tuple(dict.fromkeys(c for s in selectors for c in _CLASS_SELECTOR.findall(s)))
        name = ", ".join(s for s in selectors if s)[:120] or "(styles)"
        symbols.append(
            CodeSymbol(
                id=_symbol_id(file.path, "css", start),
                path=file.path,
                name=name,
                kind="css_rule",
                start_line=start,
                end_line=end,
                css_classes=classes,
            )
        )
    return symbols


def _selector_text(node: Any) -> str:
    for child in node.children:
        if child.type == "selectors":
            return str(child.text.decode("utf-8", errors="replace")).strip()
    header = node.text.decode("utf-8", errors="replace").split("{", 1)[0]
    return str(header).strip()


# --- SQL --------------------------------------------------------------------------------------

_STATEMENT_NAME = re.compile(
    r"^\s*((?:CREATE|ALTER|DROP)\s+(?:UNIQUE\s+)?(?:TABLE|INDEX|VIEW|TYPE|FUNCTION|TRIGGER|SEQUENCE)"
    r"(?:\s+IF\s+(?:NOT\s+)?EXISTS)?)\s+([\w.\"]+)",
    re.IGNORECASE,
)
_CREATE_TABLE = re.compile(
    r"^\s*CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+([\w.\"]+)", re.IGNORECASE
)


def _sql_symbols(file: ScannedFile, lines: list[str]) -> list[CodeSymbol]:
    symbols, start = [], None
    for number, line in enumerate(lines, start=1):
        if start is None and line.strip() and not line.strip().startswith("--"):
            start = number
        if start is not None and line.rstrip().endswith(";"):
            symbols.append(_sql_statement(file, lines, start, number))
            start = None
    if start is not None:
        symbols.append(_sql_statement(file, lines, start, len(lines)))
    return symbols


def _sql_statement(file: ScannedFile, lines: list[str], start: int, end: int) -> CodeSymbol:
    statement = " ".join(lines[start - 1 : end])
    match = _STATEMENT_NAME.match(statement)
    name = (
        f"{' '.join(match.group(1).upper().split()[:2])} {match.group(2).strip(chr(34))}"
        if match
        else statement[:60].strip()
    )
    table = _CREATE_TABLE.match(statement)
    return CodeSymbol(
        id=_symbol_id(file.path, "sql", start),
        path=file.path,
        name=name,
        kind="migration",
        start_line=start,
        end_line=end,
        tables_defined=(table.group(1).strip('"').split(".")[-1],) if table else (),
    )


# --- Markdown ---------------------------------------------------------------------------------


def _heading(line: str) -> str | None:
    """The title of an ATX heading (`## Title ##`), without regex backtracking on long lines."""
    if not line.startswith("#"):
        return None
    hashes = len(line) - len(line.lstrip("#"))
    rest = line[hashes:]
    if hashes > 6 or not rest[:1].isspace():
        return None
    title = rest.strip().rstrip("#").strip()
    return title or None


def _markdown_symbols(file: ScannedFile, lines: list[str]) -> list[CodeSymbol]:
    starts = [(n, title) for n, line in enumerate(lines, start=1) if (title := _heading(line))]
    if not starts:
        return []
    symbols = []
    for index, (start, title) in enumerate(starts):
        end = starts[index + 1][0] - 1 if index + 1 < len(starts) else len(lines)
        symbols.append(
            CodeSymbol(
                id=_symbol_id(file.path, title, start),
                path=file.path,
                name=title,
                kind="doc_section",
                start_line=start,
                end_line=max(start, end),
            )
        )
    return symbols


# --- OpenAPI ----------------------------------------------------------------------------------


def _looks_like_openapi(text: str) -> bool:
    head = text[:2000]
    return bool(re.search(r'^\s*"?(openapi|swagger)"?\s*:', head, re.MULTILINE))


def _openapi_symbols(file: ScannedFile, text: str, lines: list[str]) -> list[CodeSymbol]:
    document = json.loads(text) if file.language == "json" else yaml.safe_load(text)
    paths = document.get("paths") if isinstance(document, dict) else None
    if not isinstance(paths, dict):
        return []
    symbols = []
    for path, operations in paths.items():
        if not isinstance(operations, dict):
            continue
        path_line = _line_of(lines, path)
        for method, operation in operations.items():
            if method.lower() not in _HTTP_METHODS:
                continue
            line = _line_of(lines, f"{method}:", after=path_line) or path_line or 1
            summary = operation.get("summary") if isinstance(operation, dict) else None
            symbols.append(
                CodeSymbol(
                    id=_symbol_id(file.path, f"{method} {path}", line),
                    path=file.path,
                    name=f"{method.upper()} {path}",
                    kind="api_operation",
                    start_line=line,
                    end_line=_block_end(lines, line),
                    doc=summary,
                )
            )
    return symbols


def _line_of(lines: list[str], needle: str, after: int = 0) -> int:
    for number in range(after + 1, len(lines) + 1):
        stripped = lines[number - 1].strip().strip("\"'")
        if (
            stripped.startswith(needle)
            or stripped.startswith(f"{needle}:")
            or f'"{needle}"' in lines[number - 1]
        ):
            return number
    return 0


def _block_end(lines: list[str], start: int) -> int:
    indent = len(lines[start - 1]) - len(lines[start - 1].lstrip())
    end = start
    for number in range(start + 1, len(lines) + 1):
        line = lines[number - 1]
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            break
        end = number
    return end


# --- chunks -----------------------------------------------------------------------------------


def _with_chunks(
    file: ScannedFile,
    lines: list[str],
    symbols: list[CodeSymbol],
    mode: ParseMode,
    imports: tuple[str, ...] = (),
) -> ParsedFile:
    if not symbols:
        return _text_windows(file, lines)
    chunks = [chunk for symbol in symbols for chunk in _chunks_of(file, lines, symbol)]
    return ParsedFile(mode, tuple(symbols), tuple(chunks), imports)


def _chunks_of(file: ScannedFile, lines: list[str], symbol: CodeSymbol) -> list[Chunk]:
    start = symbol.start_line
    if symbol.doc and symbol.kind not in ("api_operation", "module"):
        start -= _comment_span(lines, symbol.start_line)
    spans = (
        [(start, symbol.end_line)]
        if symbol.end_line - start + 1 <= SPLIT_LINES
        else _windows(start, symbol.end_line, WINDOW_LINES, WINDOW_OVERLAP)
    )
    chunks = []
    for part, (first, last) in enumerate(spans):
        text = "\n".join(lines[first - 1 : last])
        header = f"{file.path}\n{symbol.kind} {symbol.name}" + (
            f"\n{symbol.doc}" if symbol.doc else ""
        )
        chunks.append(
            Chunk(
                id=f"{symbol.id}#{part}",
                symbol_id=symbol.id,
                path=file.path,
                start_line=first,
                end_line=last,
                text=text,
                text_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
                embed_text=f"{header}\n{text}"[:EMBED_CHARS],
            )
        )
    return chunks


def _text_windows(file: ScannedFile, lines: list[str], error: str | None = None) -> ParsedFile:
    if not any(line.strip() for line in lines):
        return ParsedFile("TEXT", (), (), error=error)
    symbols = [
        CodeSymbol(
            id=_symbol_id(file.path, "text", first),
            path=file.path,
            name=f"lines {first}-{last}",
            kind="text_window",
            start_line=first,
            end_line=last,
        )
        for first, last in _windows(1, len(lines), TEXT_WINDOW, 10)
    ]
    chunks = [chunk for symbol in symbols for chunk in _chunks_of(file, lines, symbol)]
    return ParsedFile("TEXT", tuple(symbols), tuple(chunks), error=error)


def _windows(start: int, end: int, size: int, overlap: int) -> list[tuple[int, int]]:
    spans, first = [], start
    while True:
        last = min(end, first + size - 1)
        spans.append((first, last))
        if last >= end:
            return spans
        first = last - overlap + 1


def _symbol_id(path: str, name: str, start_line: int) -> str:
    return f"{path}::{name}::{start_line}"
