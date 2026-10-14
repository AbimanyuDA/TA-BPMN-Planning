from pathlib import Path

import pytest

from app.indexing.chunker import parse_file
from app.indexing.indexed import IndexedFile
from app.indexing.layers import classify
from app.indexing.links import CodeLinks, extract_links, normalise_route
from app.indexing.scanner import scan
from tests.repo_factory import make_repo

HANDLER = "backend/internal/purchasing/adapter/http/handler.go"
SERVICE = "backend/internal/purchasing/application/service.go"
STORE = "backend/internal/purchasing/adapter/postgres/store.go"
PANEL = "frontend/features/purchasing/purchase-request-panel.tsx"


@pytest.fixture
def links(tmp_path: Path) -> CodeLinks:
    files = [
        IndexedFile(f, classify(f.path), parse_file(f)) for f in scan(make_repo(tmp_path)).files
    ]
    return extract_links(files, known_trace_ids=frozenset({"PUR-PR-003"}))


def sym(path: str, name: str) -> str:
    return f"{path}::{name}"


def starts(symbol_id: str, path: str, name: str) -> bool:
    return symbol_id.startswith(sym(path, name) + "::")


@pytest.mark.parametrize(
    ("raw", "normal"),
    [
        ("/api/v1/purchase-requests/${id}/submit", "/purchase-requests/{}/submit"),
        ("/purchase-requests/{id}/{action}", "/purchase-requests/{}/{}"),
        ("/orders/:id/", "/orders/{}"),
        ("/items?page=2", "/items"),
    ],
)
def test_route_paths_are_normalised(raw: str, normal: str) -> None:
    assert normalise_route(raw) == normal


def test_go_routes_are_linked_to_their_handler_methods(links: CodeLinks) -> None:
    routes = {(r.method, r.path): r for r in links.routes if r.source == "code"}

    assert set(routes) == {
        ("GET", "/purchase-requests"),
        ("POST", "/purchase-requests"),
        ("POST", "/purchase-requests/{id}/{action}"),
    }
    assert starts(
        routes[("POST", "/purchase-requests/{id}/{action}")].handler_id or "", HANDLER, "prAction"
    )


def test_openapi_operations_document_the_same_routes(links: CodeLinks) -> None:
    documented = {(r.method, r.normalised) for r in links.routes if r.source == "openapi"}

    assert ("POST", "/purchase-requests/{}/{}") in documented


def test_frontend_calls_are_linked_to_backend_routes(links: CodeLinks) -> None:
    calls = {(r.method, r.normalised) for r in links.requests if r.path == PANEL}

    assert ("POST", "/purchase-requests") in calls
    assert ("POST", "/purchase-requests/{}/{}") in calls
    # The client wrapper's `/api/v1${path}` is fully dynamic and must not match anything.
    assert not [r for r in links.requests if r.path == "frontend/lib/api.ts"]


def test_tables_are_defined_by_migrations_and_used_by_queries(links: CodeLinks) -> None:
    assert {t for _, t in links.table_definitions} == {"purchase_requests", "audit_entries"}
    uses = {(s.split("::")[1], table, kind) for s, table, kind in links.table_uses}
    assert ("Insert", "purchase_requests", "WRITES") in uses
    assert ("SetStatus", "purchase_requests", "WRITES") in uses
    assert ("List", "purchase_requests", "READS") in uses


def test_components_are_linked_to_the_css_classes_they_use(links: CodeLinks) -> None:
    used = {
        cls
        for source, _, cls in links.style_uses
        if source.startswith(sym(PANEL, "PurchaseRequestPanel"))
    }

    assert used == {"operation-card", "row-actions"}


def test_trace_ids_in_code_comments_tests_and_specs_are_found(links: CodeLinks) -> None:
    mentions = {(s.split("::")[0], trace) for s, trace in links.trace_mentions}

    assert (HANDLER, "PUR-PR-001") in mentions
    assert (HANDLER, "PUR-PR-003") in mentions
    assert ("backend/internal/purchasing/application/service_test.go", "PUR-PR-002") in mentions
    assert ("api/openapi.yaml", "PUR-PR-002") in mentions


def test_imports_resolve_to_files_in_the_repo(links: CodeLinks) -> None:
    imports = set(links.imports)

    assert ("frontend/app/purchasing/page.tsx", PANEL) in imports
    assert (PANEL, "frontend/lib/api.ts") in imports
    assert (HANDLER, SERVICE) in imports


def test_calls_are_linked_only_when_the_name_is_unambiguous_in_scope(links: CodeLinks) -> None:
    calls = {(a.split("::")[1], b.split("::")[1]) for a, b, _ in links.calls}

    assert ("prAction", "SubmitPurchaseRequest") in calls
    assert ("prAction", "ApprovePurchaseRequest") in calls
    assert ("SubmitPurchaseRequest", "CanTransition") in calls
    assert ("create", "respond") in calls


def test_calls_through_a_go_interface_reach_the_implementation(links: CodeLinks) -> None:
    calls = {(a.split("::")[1], b.split("::")[0], b.split("::")[1], c) for a, b, c in links.calls}

    assert ("SubmitPurchaseRequest", STORE, "SetStatus", 0.5) in calls
    assert ("CreatePurchaseRequest", STORE, "Insert", 0.5) in calls
