"""Files next to the ones a change touches, shown to the planner even when nothing cites them."""

from app.graphstore.code import ChunkHit
from app.plans.evidence import EvidenceBook, Inventory, nearby
from app.plans.models import Evidence

FILES = {
    "web/orders/panel.tsx": "ui",
    "web/orders/labels.ts": "ui",
    "web/admin/users.tsx": "ui",
    "server/orders/service.go": "usecase",
    "server/orders/fake/store.go": "test",
    "server/billing/billing_test.go": "test",
    "README.md": "docs",
}


class Reader:
    async def lines(
        self, snapshot_id: str, path: str, start: int, end: int
    ) -> list[tuple[int, str]]:
        return [(1, f"// {path}"), (2, "x")]

    async def search(self, snapshot_id: str, query: str, layer: str, limit: int) -> list[ChunkHit]:
        return []

    async def tables(self, snapshot_id: str, places: list[tuple[str, int]]) -> list[ChunkHit]:
        return []


def seen(*paths: str) -> EvidenceBook:
    book = EvidenceBook()
    for path in paths:
        book.add(
            Evidence(
                id="",
                path=path,
                start_line=1,
                end_line=2,
                quote="x",
                kind="baseline",
                layer=FILES[path],
            )
        )
    return book


async def test_the_closest_unseen_files_of_each_layer_are_added() -> None:
    book = seen("web/orders/panel.tsx", "server/orders/service.go")

    found = await nearby(Inventory(FILES, frozenset()), Reader(), "s", book, per_layer=1)

    assert [e.path for e in found] == ["web/orders/labels.ts", "server/orders/fake/store.go"]
    assert all(e.id in book.items and e.kind == "exemplar" for e in found)


async def test_seen_files_and_files_of_no_plan_layer_are_left_out() -> None:
    book = seen("web/orders/panel.tsx")

    found = await nearby(Inventory(FILES, frozenset()), Reader(), "s", book, per_layer=9)

    assert "README.md" not in {e.path for e in found}
    assert "web/orders/panel.tsx" not in {e.path for e in found}
