"""Route linking cases from the M3 review: nested routers, wildcard routes, server files that look
like callers, method hints, and handlers registered in another file."""

from pathlib import Path

from app.indexing.chunker import parse_file
from app.indexing.indexed import IndexedFile
from app.indexing.layers import classify
from app.indexing.links import CodeLinks, extract_links
from app.indexing.routes import registrations, route_matches
from app.indexing.scanner import scan

MAIN = """package main

import (
\t"github.com/go-chi/chi/v5"
\tmasterhttp "example.com/shop/internal/master/http"
\t"example.com/shop/internal/orders/http"
)

func main() {
\tapi := chi.NewRouter()
\tmaster := masterhttp.Handler{}
\torders := http.NewHandler()
\tapi.Mount("/master-data", auth(master.Routes()))
\tapi.Mount("/orders", orders.Routes())
}
"""
MASTER = """package http

import "github.com/go-chi/chi/v5"

type Handler struct{}

func (h Handler) Routes() http.Handler {
\tr := chi.NewRouter()
\tr.Get("/{kind}", h.list)
\tr.Route("/{kind}/{id}", func(r chi.Router) {
\t\tr.Patch("/status", h.status)
\t})
\treturn r
}
"""
MASTER_HANDLERS = """package http

func (h Handler) list(w http.ResponseWriter, r *http.Request) {}

func (h Handler) status(w http.ResponseWriter, r *http.Request) {}
"""
ORDERS = """package http

type Handler struct{}

func NewHandler() Handler { return Handler{} }

func (h Handler) Routes() http.Handler {
\tr := chi.NewRouter()
\tr.With(audit).Post("/{id}/cancel", h.cancel)
\treturn r
}

func (h Handler) cancel(w http.ResponseWriter, r *http.Request) {}
"""
PANEL = """export function MasterPanel() {
  const page = params.get("page");
  load(`/master-data/products`);
  fetch("/finance");
  api(`/orders/${id}/cancel`, { method: "POST" });
  api(`/orders/${id}/cancel`, { method: "DELETE" });
  return <img src="/logo.png" />;
}
"""
EXPRESS = """import express from "express";

const router = express.Router();
router.get("/orders", list);
"""
FASTAPI = """from fastapi import APIRouter

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/{name}")
async def report(name: str) -> dict:
    return {}
"""


def build(tmp_path: Path) -> CodeLinks:
    files = {
        "backend/go.mod": "module example.com/shop\n",
        "backend/cmd/api/main.go": MAIN,
        "backend/internal/master/http/routes.go": MASTER,
        "backend/internal/master/http/handlers.go": MASTER_HANDLERS,
        "backend/internal/orders/http/handler.go": ORDERS,
        "frontend/features/master-panel.tsx": PANEL,
        "server/src/routes/orders.ts": EXPRESS,
        "api/app/reports.py": FASTAPI,
    }
    for path, text in files.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)
    indexed = [IndexedFile(f, classify(f.path), parse_file(f)) for f in scan(tmp_path).files]
    return extract_links(indexed)


def test_mounted_and_nested_routes_get_their_prefix(tmp_path: Path) -> None:
    routes = {(r.method, r.normalised) for r in build(tmp_path).routes if r.source == "code"}

    assert ("GET", "/master-data/{}") in routes
    assert ("PATCH", "/master-data/{}/{}/status") in routes
    assert ("POST", "/orders/{}/cancel") in routes  # mounted through a constructor, after With()
    assert ("GET", "/reports/{}") in routes
    assert ("GET", "/{}") not in routes


def test_handlers_registered_in_another_file_are_found(tmp_path: Path) -> None:
    routes = {r.normalised: r for r in build(tmp_path).routes if r.source == "code"}

    handler = routes["/master-data/{}"].handler_id
    assert handler and handler.startswith("backend/internal/master/http/handlers.go::list")


def test_frontend_literals_link_only_to_routes_they_really_match(tmp_path: Path) -> None:
    requests = {(r.method, r.normalised, r.confidence) for r in build(tmp_path).requests}

    assert ("GET", "/master-data/{}", 0.9) in requests
    assert ("POST", "/orders/{}/cancel", 0.9) in requests
    # DELETE has no route; /finance and /logo.png match nothing once /{} is a real prefix.
    assert all(method != "DELETE" for method, _, _ in requests)
    assert all(path.startswith(("/master-data", "/orders")) for _, path, _ in requests)


def test_server_files_do_not_request_their_own_routes(tmp_path: Path) -> None:
    requests = build(tmp_path).requests

    assert not any(r.path.startswith("server/") for r in requests)


def test_all_parameter_routes_match_nothing() -> None:
    assert not route_matches("/finance", "/{}")
    assert not route_matches("/{}", "/{}")
    assert route_matches("/orders/{}", "/orders/{}")
    assert route_matches("/orders/12", "/orders/{}")


def test_map_get_is_not_an_http_method_hint() -> None:
    regs = registrations("go", 'r.With(mw).Post("/items", h.create)')

    assert [(r.method, r.path) for r in regs] == [("POST", "/items")]
