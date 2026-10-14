"""HTTP routes the backend registers, and the frontend code that calls them.

Registrations are read with patterns for chi and net/http (Go), FastAPI (Python) and Express-style
routers (TS/JS). Frontend path literals are linked only when they match a registered route after
normalisation, so a path that only looks like an API call creates no link.
"""

import re
from dataclasses import dataclass
from typing import Literal

HTTP_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")

_CHI = re.compile(
    r"\b\w+\.(Get|Post|Put|Patch|Delete|Head|Options)\(\s*\"(/[^\"]*)\"\s*,\s*([\w.]+)"
)
_CHI_METHOD = re.compile(r"\b\w+\.Method(?:Func)?\(\s*\"(\w+)\"\s*,\s*\"(/[^\"]*)\"\s*,\s*([\w.]+)")
_NET_HTTP = re.compile(
    r"\.(?:HandleFunc|Handle)\(\s*\"(?:(GET|POST|PUT|PATCH|DELETE)\s+)?(/[^\"]*)\"\s*,\s*([\w.]+)"
)
_DECORATOR = re.compile(r"@\w+\.(get|post|put|patch|delete)\(\s*[\"'](/[^\"']*)[\"']")
_EXPRESS = re.compile(
    r"\b(?:app|router|server|r)\.(get|post|put|patch|delete)\(\s*[\"'`](/[^\"'`]*)[\"'`]"
)
_SERVER_FRAMEWORKS = re.compile(
    r"""from\s+["'](express|fastify|koa|hono|@koa/router)["']|require\(["']express["']\)"""
)

_PATH_LITERAL = re.compile(r"""(["'`])(/[^"'`\s]*)\1""")
_METHOD_HINT = re.compile(
    r"""method\s*:\s*["'](GET|POST|PUT|PATCH|DELETE)["']|\.(get|post|put|patch|delete)\s*\(""",
    re.IGNORECASE,
)
_PARAM = re.compile(r"\$\{[^}]*\}|\{[^}/]*\}|:[A-Za-z_]\w*|<[^>/]*>")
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
    elif language == "python":
        for match in _DECORATOR.finditer(text):
            found.append(
                _registration(
                    text,
                    match.start(),
                    match.group(1),
                    match.group(2),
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
    """Segment-wise equality where {} on either side matches any one segment."""
    left, right = literal.split("/"), route.split("/")
    return len(left) == len(right) and all(
        a == b or "{}" in (a, b) for a, b in zip(left, right, strict=True)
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
    """An HTTP method written next to the path (`method: "POST"` or `.post(`), if any."""
    for number in range(line, min(line + 3, len(lines) + 1)):
        match = _METHOD_HINT.search(lines[number - 1])
        if match:
            return (match.group(1) or match.group(2)).upper()
    return None
