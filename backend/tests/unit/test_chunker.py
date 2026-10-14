from itertools import pairwise
from pathlib import Path

import pytest

from app.indexing.chunker import ParsedFile, parse_file
from app.indexing.scanner import ScannedFile, scan
from tests.repo_factory import make_repo


@pytest.fixture
def files(tmp_path: Path) -> dict[str, ScannedFile]:
    return {f.path: f for f in scan(make_repo(tmp_path)).files}


def parsed(files: dict[str, ScannedFile], path: str) -> ParsedFile:
    return parse_file(files[path])


def names(result: ParsedFile) -> list[str]:
    return [s.name for s in result.symbols]


def test_go_functions_and_methods_become_symbols_with_their_doc(
    files: dict[str, ScannedFile],
) -> None:
    result = parsed(files, "backend/internal/purchasing/adapter/http/handler.go")

    assert result.parse_mode == "AST"
    assert {"Register", "list", "create", "prAction", "respond"} <= set(names(result))
    create = next(s for s in result.symbols if s.name == "create")
    assert create.kind == "method"
    assert "PUR-PR-001" in (create.doc or "")
    assert create.start_line < create.end_line


def test_code_outside_functions_is_kept_as_a_module_symbol(files: dict[str, ScannedFile]) -> None:
    result = parsed(files, "backend/internal/purchasing/domain/status.go")

    module = next(s for s in result.symbols if s.kind == "module")
    chunk = next(c for c in result.chunks if c.symbol_id == module.id)
    assert "StatusSubmitted" in chunk.text
    assert "CanTransition" in names(result)


def test_react_component_is_one_symbol_without_its_anonymous_callbacks(
    files: dict[str, ScannedFile],
) -> None:
    result = parsed(files, "frontend/features/purchasing/purchase-request-panel.tsx")

    component = next(s for s in result.symbols if s.name == "PurchaseRequestPanel")
    assert component.kind == "component"
    assert None not in names(result) and "" not in names(result)


def test_css_rules_are_grouped_and_remember_their_class_selectors(
    files: dict[str, ScannedFile],
) -> None:
    result = parsed(files, "frontend/app/operations.css")

    assert result.parse_mode == "AST"
    classes = {c for s in result.symbols for c in s.css_classes}
    assert classes == {"operation-card", "row-actions", "unused-banner"}
    assert all(s.kind == "css_rule" for s in result.symbols)


def test_sql_is_split_per_statement_with_the_tables_it_defines(
    files: dict[str, ScannedFile],
) -> None:
    result = parsed(files, "backend/migrations/000001_purchasing.up.sql")

    assert names(result) == [
        "CREATE TABLE purchase_requests",
        "CREATE INDEX purchase_requests_status_idx",
        "CREATE TABLE audit_entries",
    ]
    assert result.symbols[0].tables_defined == ("purchase_requests",)


def test_markdown_is_split_by_heading(files: dict[str, ScannedFile]) -> None:
    result = parsed(files, "docs/PROCESS-MAPPING.md")

    assert names(result) == ["Process mapping", "Purchase requests", "Notes"]


def test_openapi_is_split_per_operation(files: dict[str, ScannedFile]) -> None:
    result = parsed(files, "api/openapi.yaml")

    assert set(names(result)) == {
        "POST /purchase-requests",
        "GET /purchase-requests",
        "POST /purchase-requests/{id}/{action}",
    }
    operation = next(s for s in result.symbols if s.name == "POST /purchase-requests")
    assert operation.kind == "api_operation"
    assert "createPurchaseRequest" in next(
        c.text for c in result.chunks if c.symbol_id == operation.id
    )


def test_long_symbols_are_split_into_overlapping_chunks(tmp_path: Path) -> None:
    body = "\n".join(f"    x{i} := {i}" for i in range(400))
    path = tmp_path / "big.go"
    path.write_text(f"package main\n\nfunc Big() {{\n{body}\n}}\n")
    file = ScannedFile("big.go", path, "go", path.stat().st_size, "h", text=path.read_text())

    result = parse_file(file)

    big = next(s for s in result.symbols if s.name == "Big")
    parts = [c for c in result.chunks if c.symbol_id == big.id]
    assert len(parts) >= 3
    assert all(a.end_line > b.start_line for a, b in pairwise(parts))


def test_unparseable_or_unknown_files_fall_back_to_text_windows(tmp_path: Path) -> None:
    path = tmp_path / "Makefile"
    path.write_text("\n".join(f"target{i}:\n\techo {i}" for i in range(80)))
    file = ScannedFile("Makefile", path, "text", path.stat().st_size, "h", text=path.read_text())

    result = parse_file(file)

    assert result.parse_mode == "TEXT"
    assert len(result.chunks) >= 2


def test_ids_are_stable_and_embedding_text_names_the_place(files: dict[str, ScannedFile]) -> None:
    first = parsed(files, "backend/internal/purchasing/application/service.go")
    second = parsed(files, "backend/internal/purchasing/application/service.go")

    assert [c.id for c in first.chunks] == [c.id for c in second.chunks]
    submit = next(
        c for c in first.chunks if "SubmitPurchaseRequest" in c.embed_text and "func" in c.text
    )
    assert submit.embed_text.startswith("backend/internal/purchasing/application/service.go")
