from collections.abc import Awaitable, Callable

from starlette.requests import Request
from starlette.responses import Response

from app.core.errors import error_response

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
# A BPMN may be 5 MB; JSON escaping can grow it, so the body limit leaves room for that.
MAX_BODY_BYTES = 8 * 1024 * 1024
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def _hostname(host_header: str) -> str:
    # "[::1]:8100" -> "::1", "localhost:8100" -> "localhost". Starlette's TrustedHostMiddleware
    # splits on the first ":" and would mangle IPv6 literals.
    if host_header.startswith("["):
        return host_header[1 : host_header.find("]")]
    return host_header.rsplit(":", 1)[0] if host_header.count(":") == 1 else host_header


def make_request_guard(
    allowed_origins: list[str],
) -> Callable[[Request, Callable[[Request], Awaitable[Response]]], Awaitable[Response]]:
    """Blocks DNS rebinding and cross-site writes against an API meant only for this machine.

    A loopback peer address alone proves nothing: a page on evil.example whose DNS was re-pointed to
    127.0.0.1 also connects from loopback. Its requests still carry `Host: evil.example`, and its
    writes carry a foreign `Origin`, so both are checked here.
    """
    origins = frozenset(allowed_origins)

    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if _hostname(request.headers.get("host", "")).lower() not in LOOPBACK_HOSTS:
            return error_response(
                403,
                "HOST_NOT_ALLOWED",
                "This API only answers requests addressed to 127.0.0.1 or localhost.",
            )

        length = request.headers.get("content-length", "")
        if length.isdigit() and int(length) > MAX_BODY_BYTES:
            return error_response(
                413,
                "REQUEST_TOO_LARGE",
                f"The request is larger than {MAX_BODY_BYTES // (1024 * 1024)} MB.",
            )

        origin = request.headers.get("origin")
        reads_filesystem = request.url.path.startswith("/api/v1/fs/")
        if (
            origin
            and origin not in origins
            and (request.method not in SAFE_METHODS or reads_filesystem)
        ):
            return error_response(
                403,
                "ORIGIN_NOT_ALLOWED",
                f"Requests from {origin} are not allowed. Open the app at one of: "
                f"{', '.join(sorted(origins))}.",
            )
        return await call_next(request)

    return guard
