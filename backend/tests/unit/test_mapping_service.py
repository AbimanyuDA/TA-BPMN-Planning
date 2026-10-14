from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from itertools import count

import pytest
from pydantic import ValidationError

from app.core.errors import Conflict, InvalidInput, NotFound
from app.core.keyed_locks import KeyedLocks
from app.core.layers import Layer
from app.mapping.models import (
    Exemption,
    ExemptionCreate,
    LinkCreate,
    LinkUpdate,
    Target,
    TraceLink,
)
from app.mapping.service import MappingService
from app.mapping.transfer import ExportedLink, MappingFile
from tests.bpmn_builder import bpmn
from tests.memory_repos import FakeCodeLookup, InMemoryMappingRepository, StubProcesses

P2P = bpmn(
    [
        ("start", "startEvent", "Need"),
        ("PUR-PR-001", "userTask", "Create purchase request"),
        ("PUR-PR-002", "userTask", "Submit purchase request"),
        ("end", "endEvent", "Done"),
    ],
    [("start", "PUR-PR-001"), ("PUR-PR-001", "PUR-PR-002"), ("PUR-PR-002", "end")],
    lanes={"Operator": ["PUR-PR-001", "PUR-PR-002"]},
)
HANDLER = Target(kind="route", ref="POST /purchase-requests")
SERVICE = Target(kind="symbol", ref="backend/app/service.go::CreatePurchaseRequest")
TABLE = Target(kind="table", ref="purchase_requests")


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 10, 14, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.now += timedelta(seconds=1)
        return self.now


@pytest.fixture
def repo() -> InMemoryMappingRepository:
    return InMemoryMappingRepository()


@pytest.fixture
def code() -> FakeCodeLookup:
    return FakeCodeLookup({HANDLER.key: "api", SERVICE.key: "usecase", TABLE.key: "db"})


@pytest.fixture
def service(repo: InMemoryMappingRepository, code: FakeCodeLookup) -> MappingService:
    ids: Iterator[int] = count(1)
    return MappingService(
        StubProcesses(P2P),
        repo,
        code,
        KeyedLocks(),
        clock=Clock(),
        new_id=lambda: f"id-{next(ids)}",
    )


def suggestion(target: Target, layer: Layer, *, activity: str = "PUR-PR-001") -> TraceLink:
    now = datetime(2026, 10, 14, tzinfo=UTC)
    return TraceLink(
        id=f"s-{target.ref}",
        process_id="proc-1",
        activity_id=activity,
        layer=layer,
        target=target,
        status="suggested",
        source="agent",
        confidence=0.8,
        reason="calls the insert",
        created_at=now,
        updated_at=now,
    )


async def test_view_lists_tasks_only_with_every_layer_missing(service: MappingService) -> None:
    view = await service.view("proc-1")

    assert [a.id for a in view.activities] == ["PUR-PR-001", "PUR-PR-002"]
    first = view.activities[0]
    assert first.lane == "Operator" and first.decided == 0
    assert {lv.state for lv in first.layers} == {"missing"}
    assert view.summary.total == 14 and view.snapshot_id == "snap-1"


async def test_manual_link_is_confirmed_and_counts_as_decided(service: MappingService) -> None:
    link = await service.add_link(
        "proc-1", LinkCreate(activity_id="PUR-PR-001", layer=Layer.API, target=HANDLER)
    )

    assert link.status == "confirmed" and link.source == "manual" and not link.stale
    view = await service.view("proc-1")
    api = next(lv for lv in view.activities[0].layers if lv.layer == "api")
    assert api.state == "confirmed" and view.summary.decided == 1


async def test_route_references_are_normalised() -> None:
    target = Target(kind="route", ref="post /api/v1/purchase-requests/{id}/submit")

    assert target.ref == "POST /purchase-requests/{}/submit"


@pytest.mark.parametrize(
    ("kind", "ref"),
    [("symbol", "no-separator"), ("route", "/no-method"), ("file", "../outside.go")],
)
def test_malformed_targets_are_refused(kind: str, ref: str) -> None:
    with pytest.raises(ValidationError):
        Target(kind=kind, ref=ref)  # type: ignore[arg-type]


async def test_unknown_task_and_unknown_code_are_refused(service: MappingService) -> None:
    with pytest.raises(NotFound, match="no task"):
        await service.add_link(
            "proc-1", LinkCreate(activity_id="end", layer=Layer.API, target=HANDLER)
        )
    with pytest.raises(InvalidInput, match="no table"):
        await service.add_link(
            "proc-1",
            LinkCreate(
                activity_id="PUR-PR-001",
                layer=Layer.DB,
                target=Target(kind="table", ref="ghosts"),
            ),
        )


async def test_links_need_an_index(repo: InMemoryMappingRepository) -> None:
    service = MappingService(StubProcesses(P2P), repo, FakeCodeLookup(snapshot=None), KeyedLocks())

    with pytest.raises(Conflict, match="not been indexed"):
        await service.add_link(
            "proc-1", LinkCreate(activity_id="PUR-PR-001", layer=Layer.API, target=HANDLER)
        )


def test_config_and_docs_are_not_mapped_per_task() -> None:
    with pytest.raises(ValidationError, match="not mapped per task"):
        LinkCreate(activity_id="PUR-PR-001", layer=Layer.CONFIG, target=HANDLER)


async def test_suggestion_can_be_confirmed_or_rejected(
    service: MappingService, repo: InMemoryMappingRepository
) -> None:
    await service.apply_suggestions(
        "proc-1",
        "PUR-PR-001",
        [suggestion(HANDLER, Layer.API), suggestion(TABLE, Layer.DB)],
        [],
    )

    await service.update_link("proc-1", f"s-{HANDLER.ref}", LinkUpdate(status="confirmed"))
    await service.update_link("proc-1", f"s-{TABLE.ref}", LinkUpdate(status="rejected"))

    view = await service.view("proc-1")
    states = {lv.layer: lv.state for lv in view.activities[0].layers}
    assert states["api"] == "confirmed" and states["db"] == "missing"
    confirmed = repo.links_by_id[f"s-{HANDLER.ref}"]
    assert confirmed.source == "agent", "confirming keeps who proposed it, for evaluation"


async def test_retargeting_a_link_makes_it_a_manual_decision(service: MappingService) -> None:
    await service.apply_suggestions("proc-1", "PUR-PR-001", [suggestion(TABLE, Layer.USECASE)], [])

    updated = await service.update_link("proc-1", f"s-{TABLE.ref}", LinkUpdate(target=SERVICE))

    assert updated.target == SERVICE
    assert (updated.status, updated.source, updated.confidence) == ("confirmed", "manual", None)


async def test_retargeting_onto_an_existing_link_is_a_conflict(service: MappingService) -> None:
    await service.add_link(
        "proc-1", LinkCreate(activity_id="PUR-PR-001", layer=Layer.USECASE, target=SERVICE)
    )
    await service.apply_suggestions("proc-1", "PUR-PR-001", [suggestion(TABLE, Layer.USECASE)], [])

    with pytest.raises(Conflict, match="already has a link"):
        await service.update_link("proc-1", f"s-{TABLE.ref}", LinkUpdate(target=SERVICE))


async def test_removed_code_shows_as_stale(service: MappingService, code: FakeCodeLookup) -> None:
    await service.add_link(
        "proc-1", LinkCreate(activity_id="PUR-PR-001", layer=Layer.USECASE, target=SERVICE)
    )
    del code.targets[SERVICE.key]  # the next index no longer has the function

    view = await service.view("proc-1")

    link = next(lv for lv in view.activities[0].layers if lv.layer == "usecase").links[0]
    assert link.stale and link.location is None and view.summary.stale == 1


async def test_not_applicable_is_a_decision_and_can_be_undone(service: MappingService) -> None:
    await service.add_exemption(
        "proc-1",
        ExemptionCreate(activity_id="PUR-PR-002", layer=Layer.STYLE, reason="No new screen"),
    )
    view = await service.view("proc-1")
    style = next(lv for lv in view.activities[1].layers if lv.layer == "style")
    assert style.state == "not_applicable" and style.exemption
    assert style.exemption.reason == "No new screen"

    await service.delete_exemption("proc-1", "PUR-PR-002", Layer.STYLE)

    view = await service.view("proc-1")
    assert next(lv for lv in view.activities[1].layers if lv.layer == "style").state == "missing"
    with pytest.raises(NotFound):
        await service.delete_exemption("proc-1", "PUR-PR-002", Layer.STYLE)


async def test_new_suggestions_never_override_people(
    service: MappingService, repo: InMemoryMappingRepository
) -> None:
    await service.apply_suggestions(
        "proc-1", "PUR-PR-001", [suggestion(HANDLER, Layer.API), suggestion(TABLE, Layer.DB)], []
    )
    await service.update_link("proc-1", f"s-{TABLE.ref}", LinkUpdate(status="rejected"))
    await service.add_exemption(
        "proc-1", ExemptionCreate(activity_id="PUR-PR-001", layer=Layer.UI, reason="System task")
    )

    rerun = [
        suggestion(TABLE, Layer.DB),  # rejected before: must not come back
        suggestion(Target(kind="file", ref="frontend/form.tsx"), Layer.UI),  # layer closed
    ]
    await service.apply_suggestions("proc-1", "PUR-PR-001", rerun, [])

    links = {x.target.key: x for x in await repo.links("proc-1")}
    assert links[TABLE.key].status == "rejected"
    assert HANDLER.key not in links, "a suggestion the new run dropped is removed"
    assert "file:frontend/form.tsx" not in links


async def test_suggested_exemption_only_where_no_link_exists(service: MappingService) -> None:
    now = datetime(2026, 10, 14, tzinfo=UTC)

    def exempt(layer: Layer) -> Exemption:
        return Exemption(
            process_id="proc-1",
            activity_id="PUR-PR-001",
            layer=layer,
            status="suggested",
            source="agent",
            reason="nothing to change here",
            created_at=now,
            updated_at=now,
        )

    await service.apply_suggestions(
        "proc-1",
        "PUR-PR-001",
        [suggestion(HANDLER, Layer.API)],
        [exempt(Layer.API), exempt(Layer.STATE)],
    )

    view = await service.view("proc-1")
    layers = {lv.layer: lv for lv in view.activities[0].layers}
    assert layers[Layer.API].exemption is None
    assert layers[Layer.STATE].exemption and layers[Layer.STATE].state == "suggested"


async def test_export_then_import_round_trips(
    service: MappingService, repo: InMemoryMappingRepository
) -> None:
    await service.add_link(
        "proc-1", LinkCreate(activity_id="PUR-PR-001", layer=Layer.API, target=HANDLER)
    )
    await service.add_exemption(
        "proc-1", ExemptionCreate(activity_id="PUR-PR-002", layer=Layer.STYLE, reason="none")
    )
    exported = await service.export("proc-1")
    repo.links_by_id.clear()
    repo.exemptions_by_identity.clear()

    result = await service.import_file(
        "proc-1", MappingFile.model_validate_json(exported.model_dump_json())
    )

    assert (result.links, result.exemptions, result.skipped_activities) == (1, 1, [])
    again = await service.export("proc-1")
    assert again.links == exported.links and again.exemptions == exported.exemptions


async def test_import_skips_tasks_the_baseline_does_not_have(service: MappingService) -> None:
    data = MappingFile(
        links=[
            ExportedLink(activity_id="PUR-PR-001", layer=Layer.API, target=HANDLER),
            ExportedLink(activity_id="OLD-001", layer=Layer.API, target=HANDLER),
        ]
    )

    result = await service.import_file("proc-1", data)

    assert result.links == 1 and result.skipped_activities == ["OLD-001"]


async def test_import_refuses_layers_that_are_not_mapped(service: MappingService) -> None:
    data = MappingFile(
        links=[ExportedLink(activity_id="PUR-PR-001", layer=Layer.DOCS, target=HANDLER)]
    )

    with pytest.raises(InvalidInput, match="not mapped"):
        await service.import_file("proc-1", data)


async def test_links_for_removed_tasks_are_listed_as_orphans(
    service: MappingService, repo: InMemoryMappingRepository
) -> None:
    await service.apply_suggestions(
        "proc-1", "GONE-001", [suggestion(HANDLER, Layer.API, activity="GONE-001")], []
    )

    view = await service.view("proc-1")

    assert [o.activity_id for o in view.orphans] == ["GONE-001"]


async def test_targets_search_the_current_index(service: MappingService) -> None:
    options = await service.targets("proj-1", "purchase", layer="db", limit=10)

    assert [o.target for o in options] == [TABLE]
