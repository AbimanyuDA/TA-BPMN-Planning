from app.diff.changes import Change, ChecklistItem
from app.plans.actors import with_known_actors

ROLE = (ChecklistItem("db.roles", "db", "Role for the actor"),)


def _lane(name: str) -> Change:
    return Change(
        id=f"LANE_ADDED:{name}",
        type="LANE_ADDED",
        category="actor",
        summary=f'New lane "{name}".',
        details={"lane": name},
        checklist=ROLE,
    )


def test_a_lane_for_an_actor_the_project_already_has_is_not_a_new_role() -> None:
    karyawan, hrd = with_known_actors((_lane("Karyawan"), _lane("HRD")), {"karyawan", "atasan"})

    assert karyawan.checklist == () and karyawan.details["known_actor"] is True
    assert hrd.checklist == ROLE


def test_the_system_lane_is_the_app_itself() -> None:
    (system,) = with_known_actors((_lane("Sistem"),), set())

    assert system.checklist == ()
