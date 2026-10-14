"""HTTP routes the backend registers, and the frontend code that calls them.

Registrations are read with patterns for chi and net/http (Go), FastAPI (Python) and Express-style
routers (TS/JS). Frontend path literals are linked only when they match a registered route after
normalisation, so a path that only looks like an API call creates no link.
"""

import re
from dataclasses import dataclass, replace
from typing import Literal

from app.indexing.mounts import chi_route_blocks, fastapi_prefixes

HTTP_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")

# `r.Post("/x", h.create)`, also after middleware: `r.With(auth).Post(...)`.
_CHI = re.compile(
    r"(?:\b\w+|\))\.(Get|Post|Put|Patch|Delete|Head|Options)"
    r"\(\s*\"(/[^\"]{0,500})\"\s*,\s*([\w.]+)"
)
_CHI_METHOD = re.compile(
    r"\b\w+\.Method(?:Func)?\(\s*\"(\w+)\"\s*,\s*\"(/[^\"]{0,500})\"\s*,\s*([\w.]+)"
)
_NET_HTTP = re.compile(
    r"\.(?:HandleFunc|Handle)\(\s*\"(?:(GET|POST|PUT|PATCH|DELETE)\s+)?(/[^\"]{0,500})\"\s*,\s*([\w.]+)"
)
_DECORATOR = re.compile(r"@(\w+)\.(get|post|put|patch|delete)\(\s*[\"'](/[^\"']{0,500})[\"']")
_EXPRESS = re.compile(
    r"\b(?:app|router|server|r)\.(get|post|put|patch|delete)\(\s*[\"'`](/[^\"'`]{0,500})[\"'`]"
)
_SERVER_FRAMEWORKS = re.compile(
    r"""from\s+["'](express|fastify|koa|hono|@koa/router)["']|require\(["']express["']\)"""
)

_PATH_LITERAL = re.compile(r"""(["'`])(/[^"'`\s]{0,500})\1""")
# `method: "POST"`, or a call on an HTTP client (`api.post(`, `axios.get(`); a bare `.get(` is
# far more often a map or a URLSearchParams.
_METHOD_HINT = re.compile(
    r"""method\s*:\s*["'](GET|POST|PUT|PATCH|DELETE)["']"""
    r"""|\b(?:api|axios|http|client|fetcher|request|ky|instance|\$http)\.(get|post|put|patch|delete)\s*[<(]""",
    re.IGNORECASE,
)
_PARAM = re.compile(r"\$\{[^}]{0,200}\}|\{[^}/]{0,200}\}|:[A-Za-z_]\w*|<[^>/]{0,200}>")
_PREFIX = re.compile(r"^/api(?:/v\d+)?(?=/|$)")


@dataclass(frozen=True)
class RouteRegistration:
    method: str
    path: str
    line: int
    handler: str  # the handler expression as written, e.g. "h.create"


@dataclass(frozen=True)
class PathLiteral:
    raw: str
    normalised: str
    line: int
    method: str | None


def normalise_route(path: str) -> str:
    """`/api/v1/orders/${id}/submit` -> `/orders/{}/submit`; parameters of any syntax become {}."""
    path = path.split("?", 1)[0].split("#", 1)[0]
    path = _PARAM.sub("{}", path)
    path = _PREFIX.sub("", path)
    path = re.sub(r"/{2,}", "/", path).rstrip("/")
    return path or "/"


def registrations(language: str, text: str) -> list[RouteRegistration]:
    found: list[RouteRegistration] = []
    if language == "go":
        for match in _CHI.finditer(text):
            found.append(
                _registration(text, match.start(), match.group(1), match.group(2), match.group(3))
            )
        for match in _CHI_METHOD.finditer(text):
            found.append(
                _registration(text, match.start(), match.group(1), match.group(2), match.group(3))
            )
        for match in _NET_HTTP.finditer(text):
            found.append(
                _registration(
                    text, match.start(), match.group(1) or "ANY", match.group(2), match.group(3)
                )
            )
        blocks = chi_route_blocks(text)
        found = [replace(reg, path=blocks.prefix(reg.line) + reg.path) for reg in found]
    elif language == "python":
        prefixes = fastapi_prefixes(text)
        for match in _DECORATOR.finditer(text):
            found.append(
                _registration(
                    text,
                    match.start(),
                    match.group(2),
                    prefixes.get(match.group(1), "") + match.group(3),
                    _next_def(text, match.end()),
                )
            )
    elif language in ("typescript", "javascript") and _SERVER_FRAMEWORKS.search(text):
        for match in _EXPRESS.finditer(text):
            found.append(_registration(text, match.start(), match.group(1), match.group(2), ""))
    return found


def path_literals(text: str) -> list[PathLiteral]:
    """Literals that could be API paths. Fully dynamic ones (`/api/v1${path}`) are dropped: they
    would match every route."""
    lines = text.splitlines()
    found = []
    for match in _PATH_LITERAL.finditer(text):
        raw = match.group(2)
        normalised = normalise_route(raw)
        if not any(segment and segment != "{}" for segment in normalised.split("/")):
            continue
        line = text.count("\n", 0, match.start()) + 1
        found.append(PathLiteral(raw, normalised, line, _method_near(lines, line)))
    return found


def route_matches(literal: str, route: str) -> bool:
    """Segment-wise equality where {} on either side matches any one segment, as long as at least
    one real segment is equal: a route that is all parameters (`/{}`) matches nothing."""
    left, right = literal.split("/"), route.split("/")
    if len(left) != len(right):
        return False
    pairs = list(zip(left, right, strict=True))
    return all(a == b or "{}" in (a, b) for a, b in pairs) and any(
        a == b and a not in ("", "{}") for a, b in pairs
    )


def handler_name(expression: str) -> str:
    return expression.rsplit(".", 1)[-1]


Source = Literal["code", "openapi"]


def _registration(
    text: str, offset: int, method: str, path: str, handler: str
) -> RouteRegistration:
    return RouteRegistration(method.upper(), path, text.count("\n", 0, offset) + 1, handler)


def _next_def(text: str, offset: int) -> str:
    match = re.compile(r"(?:async\s+)?def\s+(\w+)").search(text, offset)
    return match.group(1) if match else ""


def _method_near(lines: list[str], line: int) -> str | None:
    """An HTTP method written in the same statement as the path (`method: "POST"` or `.post(`):
    on its line, or on the next two while the statement has not ended."""
    for number in range(line, min(line + 3, len(lines) + 1)):
        text = lines[number - 1]
        match = _METHOD_HINT.search(text)
        if match:
            return (match.group(1) or match.group(2)).upper()
        if text.rstrip().endswith((";", "}", ")")):
            return None
    return None
