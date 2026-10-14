"""Call resolution cases from the M3 review: delegation to a same-named method, declarations read
as calls, classes calling their own methods, and interface dispatch picking the wrong type."""

from pathlib import Path

from app.indexing.calls import call_sites
from app.indexing.chunker import parse_file
from app.indexing.imports import ImportResolver
from app.indexing.indexed import IndexedFile
from app.indexing.layers import classify
from app.indexing.links import extract_links
from app.indexing.scanner import scan

GO_MOD = "module example.com/shop\n\ngo 1.23\n"
APP = """package application

type Store interface {
\tCreate(name string) string
\tLogout(id string) error
\tFind(id string) string
}

type Service struct{ store Store }

func (s Service) Create(name string) string { return s.store.Create(name) }

func (s Service) Logout(id string) error { return s.store.Logout(id) }
"""
HANDLER = """package http

import "example.com/shop/application"

type Handler struct{ svc application.Service }

func (h Handler) Create(name string) string { return h.svc.Create(name) }

func (h Handler) Update(name string) string { return h.svc.Create(name) }

func (h Handler) Logout(id string) error {
\th.audit(id)
\treturn h.svc.Logout(id)
}

func (h Handler) audit(id string) {}
"""
STORE = """package postgres

type Store struct{}

func (s Store) Create(name string) string { return name }

func (s Store) Logout(id string) error { return nil }

func (s Store) Find(id string) string { return id }
"""
PYTHON = """class OrderService:
    def create(self, order):
        return self.helper(order)

    def cancel(self, order):
        return None

    def helper(self, order):
        return order
"""


def links_for(tmp_path: Path) -> set[tuple[str, str, float]]:
    files = {
        "go.mod": GO_MOD,
        "application/service.go": APP,
        "http/handler.go": HANDLER,
        "postgres/store.go": STORE,
        "orders/service.py": PYTHON,
    }
    for path, text in files.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)
    indexed = [IndexedFile(f, classify(f.path), parse_file(f)) for f in scan(tmp_path).files]
    calls = extract_links(indexed).calls
    return {(_short(a), _short(b), c) for a, b, c in calls}


def _short(symbol_id: str) -> str:
    path, name, _ = symbol_id.split("::")
    return f"{path.split('/')[0]}.{name}"


def test_handler_delegates_to_the_same_named_use_case(tmp_path: Path) -> None:
    calls = links_for(tmp_path)

    assert ("http.Create", "application.Create", 0.8) in calls
    assert ("http.Logout", "application.Logout", 0.8) in calls
    assert ("http.Update", "application.Create", 0.8) in calls
    assert not any(a == "http.Update" and b == "http.Create" for a, b, _ in calls)


def test_receiver_calls_stay_in_the_type(tmp_path: Path) -> None:
    assert ("http.Logout", "http.audit", 0.8) in links_for(tmp_path)


def test_interface_dispatch_reaches_only_types_that_implement_it(tmp_path: Path) -> None:
    calls = links_for(tmp_path)

    assert ("application.Create", "postgres.Create", 0.5) in calls
    assert ("application.Logout", "postgres.Logout", 0.5) in calls
    # Handler has Create and Logout too, but no Find, so it is not a Store.
    assert not any(a.startswith("application.") and b.startswith("http.") for a, b, _ in calls)


def test_declarations_and_classes_are_not_callers(tmp_path: Path) -> None:
    calls = links_for(tmp_path)

    python = {(a, b) for a, b, _ in calls if a.startswith("orders.")}
    assert python == {("orders.create", "orders.helper")}


def test_call_sites_tell_bare_from_selector_calls() -> None:
    sites = call_sites("x := h.svc.Create(a)\nrespond(w, 1)\nfoo().bar(1)\n" + "y(" * 3000)

    assert [(s.name, s.qualifier) for s in sites] == [
        ("Create", "h.svc"),
        ("respond", None),
        ("foo", None),
        ("bar", "?"),
    ]


def test_import_resolver_is_still_usable_alone() -> None:
    resolver = ImportResolver({"go.mod", "a/x.go"}, {"go.mod": GO_MOD})

    assert resolver.resolve("b/y.go", "go", '"example.com/shop/a"') == ["a/x.go"]
