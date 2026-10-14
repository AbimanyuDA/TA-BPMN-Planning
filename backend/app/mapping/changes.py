from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from app.mapping.models import Exemption, TraceLink


@dataclass(frozen=True)
class MappingChanges:
    """One atomic edit of a process's mapping. Links and exemptions are upserted by identity."""

    upsert_links: tuple[TraceLink, ...] = ()
    delete_links: tuple[str, ...] = ()  # link ids
    upsert_exemptions: tuple[Exemption, ...] = ()
    delete_exemptions: tuple[str, ...] = ()  # exemption identities

    @property
    def empty(self) -> bool:
        return not (
            self.upsert_links
            or self.delete_links
            or self.upsert_exemptions
            or self.delete_exemptions
        )


def merge_suggestions(
    activity_id: str,
    existing_links: Sequence[TraceLink],
    existing_exemptions: Sequence[Exemption],
    proposed_links: Sequence[TraceLink],
    proposed_exemptions: Sequence[Exemption],
    now: datetime,
) -> MappingChanges:
    """Replace one task's machine suggestions with a fresh set, leaving every human decision alone.

    - A confirmed, rejected or hand-made link is never touched, and a proposal for the same target
      is dropped: rejecting a suggestion means it does not come back.
    - A layer marked "does not apply" by a person gets no new suggestions.
    - Old suggestions that the new run did not propose again are removed.
    - A suggested exemption is only kept for a layer that ends up with no links at all.
    """
    links = [link for link in existing_links if link.activity_id == activity_id]
    exemptions = [e for e in existing_exemptions if e.activity_id == activity_id]
    by_identity = {link.identity: link for link in links}
    closed_layers = {e.layer for e in exemptions if e.status == "confirmed"}

    upserts: list[TraceLink] = []
    for proposal in proposed_links:
        current = by_identity.get(proposal.identity)
        if proposal.layer in closed_layers or (current is not None and current.human_decided):
            continue
        if current is None:
            upserts.append(proposal)
        else:
            upserts.append(
                current.model_copy(
                    update={
                        "confidence": proposal.confidence,
                        "reason": proposal.reason,
                        "source": proposal.source,
                        "updated_at": now,
                    }
                )
            )
    kept = {link.identity for link in upserts}
    deletes = tuple(
        link.id for link in links if not link.human_decided and link.identity not in kept
    )

    layers_with_links = {link.layer for link in upserts} | {
        link.layer for link in links if link.human_decided and link.status != "rejected"
    }
    exemption_upserts = tuple(
        e
        for e in proposed_exemptions
        if e.layer not in closed_layers and e.layer not in layers_with_links
    )
    proposed_layers = {e.layer for e in exemption_upserts}
    exemption_deletes = tuple(
        e.identity for e in exemptions if e.status == "suggested" and e.layer not in proposed_layers
    )
    return MappingChanges(tuple(upserts), deletes, exemption_upserts, exemption_deletes)
