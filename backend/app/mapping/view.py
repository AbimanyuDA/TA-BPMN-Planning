from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from app.bpmn.activity_graph import ActivityGraph
from app.core.layers import Layer
from app.mapping.models import (
    MAPPED_LAYERS,
    ActivityView,
    Exemption,
    ExemptionView,
    LayerState,
    LayerView,
    LinkView,
    Location,
    MappingSummary,
    MappingView,
    TraceLink,
)


@dataclass(frozen=True)
class MappableActivity:
    id: str
    name: str
    type: str
    lane: str | None


@dataclass(frozen=True)
class SnapshotRef:
    id: str
    indexed_at: datetime | None


def mappable_activities(graph: ActivityGraph) -> list[MappableActivity]:
    """Tasks (subprocesses included) are what code implements; events and the invisible tasks of
    the activity graph are not mapped."""
    return [
        MappableActivity(a.bpmn_id, a.name or a.bpmn_id, a.type, a.lane)
        for a in graph.activities
        if a.kind == "task" and a.bpmn_id
    ]


def link_view(link: TraceLink, locations: Mapping[str, Location], indexed: bool) -> LinkView:
    location = locations.get(link.target.key)
    return LinkView(
        id=link.id,
        activity_id=link.activity_id,
        layer=link.layer,
        target=link.target,
        status=link.status,
        source=link.source,
        confidence=link.confidence,
        reason=link.reason,
        location=location,
        stale=indexed and location is None,
        updated_at=link.updated_at,
    )


def build_view(
    process_id: str,
    activities: Sequence[MappableActivity],
    links: Sequence[TraceLink],
    exemptions: Sequence[Exemption],
    locations: Mapping[str, Location],
    snapshot: SnapshotRef | None,
) -> MappingView:
    indexed = snapshot is not None
    known = {a.id for a in activities}
    views = [link_view(link, locations, indexed) for link in links]
    by_slot: dict[tuple[str, Layer], list[LinkView]] = {}
    for view in views:
        by_slot.setdefault((view.activity_id, view.layer), []).append(view)
    exempt = {(e.activity_id, e.layer): e for e in exemptions}

    activity_views = []
    for activity in activities:
        layers = [
            _layer(layer, by_slot.get((activity.id, layer), []), exempt.get((activity.id, layer)))
            for layer in MAPPED_LAYERS
        ]
        activity_views.append(
            ActivityView(
                id=activity.id,
                name=activity.name,
                type=activity.type,
                lane=activity.lane,
                layers=layers,
                decided=sum(lv.state in ("confirmed", "not_applicable") for lv in layers),
            )
        )
    slots = [lv for a in activity_views for lv in a.layers]
    live = [v for v in views if v.activity_id in known]
    return MappingView(
        process_id=process_id,
        snapshot_id=snapshot.id if snapshot else None,
        indexed_at=snapshot.indexed_at if snapshot else None,
        activities=activity_views,
        orphans=[v for v in views if v.activity_id not in known],
        summary=MappingSummary(
            activities=len(activity_views),
            decided=sum(a.decided for a in activity_views),
            total=len(slots),
            suggested=sum(lv.state == "suggested" for lv in slots),
            stale=sum(v.stale and v.status != "rejected" for v in live),
        ),
    )


def _layer(layer: Layer, links: list[LinkView], exemption: Exemption | None) -> LayerView:
    links = sorted(links, key=_link_order)
    return LayerView(
        layer=layer,
        state=_state(links, exemption),
        links=links,
        exemption=ExemptionView(
            status=exemption.status,
            source=exemption.source,
            reason=exemption.reason,
            updated_at=exemption.updated_at,
        )
        if exemption
        else None,
    )


def _state(links: list[LinkView], exemption: Exemption | None) -> LayerState:
    if any(link.status == "confirmed" for link in links):
        return "confirmed"
    if exemption is not None and exemption.status == "confirmed":
        return "not_applicable"
    if exemption is not None or any(link.status == "suggested" for link in links):
        return "suggested"
    return "missing"


_STATUS_ORDER = {"confirmed": 0, "suggested": 1, "rejected": 2}


def _link_order(link: LinkView) -> tuple[int, float, str]:
    return (_STATUS_ORDER[link.status], -(link.confidence or 0.0), link.target.ref)
