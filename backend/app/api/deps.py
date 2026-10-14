from ipaddress import ip_address
from typing import cast

from fastapi import Request

from app.core.config import Settings
from app.core.errors import Forbidden
from app.graphstore.driver import GraphStore


def get_graph(request: Request) -> GraphStore:
    return cast(GraphStore, request.app.state.graph)


def get_app_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def require_local_client(request: Request) -> None:
    """Endpoints that expose the local filesystem answer only to this machine."""
    host = request.client.host if request.client else ""
    try:
        is_local = ip_address(host).is_loopback
    except ValueError:
        is_local = False
    if not is_local:
        raise Forbidden(
            "The folder browser only answers requests from this machine.",
            code="LOCAL_ONLY",
        )
