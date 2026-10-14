import pytest

from app.indexing.layers import classify
from app.projects.models import LayerRule


@pytest.mark.parametrize(
    ("path", "layer"),
    [
        ("backend/internal/purchasing/adapter/http/handler.go", "api"),
        ("backend/internal/purchasing/domain/status.go", "state"),
        ("backend/internal/purchasing/application/service.go", "usecase"),
        ("backend/internal/purchasing/adapter/postgres/store.go", "db"),
        ("backend/internal/purchasing/application/service_test.go", "test"),
        ("backend/migrations/000001_purchasing.up.sql", "db"),
        ("api/openapi.yaml", "api"),
        ("frontend/features/purchasing/purchase-request-panel.tsx", "ui"),
        ("frontend/app/purchasing/page.tsx", "ui"),
        ("frontend/lib/api.ts", "api"),
        ("frontend/app/operations.css", "style"),
        ("frontend/e2e/purchasing.spec.ts", "test"),
        ("docs/PROCESS-MAPPING.md", "docs"),
        ("frontend/package.json", "config"),
        ("compose.yaml", "config"),
    ],
)
def test_layers_follow_paths_and_file_types(path: str, layer: str) -> None:
    assert classify(path) == layer


def test_project_rules_win() -> None:
    rules = [LayerRule(glob="backend/internal/*/adapter/http/**", layer="usecase")]

    assert classify("backend/internal/purchasing/adapter/http/handler.go", rules) == "usecase"
