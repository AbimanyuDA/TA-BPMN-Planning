from pathlib import Path

import pytest

from app.indexing.scanner import scan
from tests.repo_factory import SECRET, make_repo


def test_indexes_source_and_skips_what_must_never_be_read(tmp_path: Path) -> None:
    root = make_repo(tmp_path)

    report = scan(root)

    paths = {f.path for f in report.files}
    assert "backend/internal/purchasing/adapter/http/handler.go" in paths
    assert "frontend/features/purchasing/purchase-request-panel.tsx" in paths
    assert ".env.example" in paths
    for never in (
        ".env",
        "build/out.js",
        "node_modules/left-pad/index.js",
        "secrets/key.pem",
        "server.log",
        "frontend/logo.png",
    ):
        assert never not in paths, never
    reasons = dict(report.skipped)
    assert reasons[".env"] == "secret"
    assert reasons["secrets/key.pem"] == "secret"
    assert reasons["build/"] == "gitignored"
    assert reasons["node_modules/"] == "dependency or build folder"
    assert reasons["frontend/logo.png"] == "not a source or text file"


def test_secret_values_never_appear_in_the_report(tmp_path: Path) -> None:
    root = make_repo(tmp_path)

    report = scan(root)

    assert SECRET not in repr(report)
    assert all(SECRET not in f.read_text() for f in report.files)
    config = next(f for f in report.files if f.path == "frontend/config.ts")
    assert "sk-live" not in config.read_text() and config.redactions == 1


def test_files_carry_language_size_and_hash(tmp_path: Path) -> None:
    root = make_repo(tmp_path)

    by_path = {f.path: f for f in scan(root).files}

    handler = by_path["backend/internal/purchasing/adapter/http/handler.go"]
    assert handler.language == "go"
    assert handler.size > 0 and len(handler.sha256) == 64
    assert by_path["frontend/features/purchasing/purchase-request-panel.tsx"].language == "tsx"
    assert by_path["frontend/app/operations.css"].language == "css"
    assert by_path["api/openapi.yaml"].language == "yaml"


def test_large_files_and_lockfiles_are_skipped(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    (root / "frontend" / "bundle.js").write_text("x" * (1024 * 1024 + 1))
    (root / "frontend" / "package-lock.json").write_text("{}")

    reasons = dict(scan(root).skipped)

    assert reasons["frontend/bundle.js"] == "too large"
    assert reasons["frontend/package-lock.json"] == "generated"


def test_symlinks_are_not_followed(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    outside = tmp_path / "outside.go"
    outside.write_text("package main\n")
    (root / "link.go").symlink_to(outside)

    assert "link.go" not in {f.path for f in scan(root).files}


def test_missing_grammars_are_reported_not_hidden(monkeypatch: pytest.MonkeyPatch) -> None:
    import tree_sitter_language_pack as tslp

    from app.indexing import grammars

    def fail(names: list[str]) -> int:
        raise OSError("offline")

    monkeypatch.setattr(tslp, "downloaded_languages", lambda: ["go"])
    monkeypatch.setattr(tslp, "download", fail)

    assert grammars.ensure({"go", "python", "markdown"}) == ["python"]
