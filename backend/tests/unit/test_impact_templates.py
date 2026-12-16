from typing import get_args

import pytest

from app.diff.changes import ChangeType, Layer
from app.rules.impact_templates import TEMPLATES

FILLER = ("comprehensive", "robust", "seamless", "leverage", "delve", "ensure that", "utilize")


@pytest.mark.parametrize("change_type", get_args(ChangeType))
def test_every_change_type_has_a_fallback_checklist(change_type: str) -> None:
    assert TEMPLATES.get(change_type), f"no template for {change_type}"


def test_items_use_known_layers_and_plain_wording() -> None:
    layers = set(get_args(Layer))
    for key, items in TEMPLATES.items():
        for layer, item_id, text in items:
            assert layer in layers, key
            assert item_id and item_id == item_id.lower(), key
            assert text[0].isupper() and not text.endswith("."), (key, text)
            assert not any(word in text.lower() for word in FILLER), (key, text)


def _removed(change_type: str, activity_type: str) -> list[str]:
    from app.diff.changes import Change
    from app.rules.templates import checklist_for

    change = Change(
        id=f"{change_type}:X",
        type=change_type,  # type: ignore[arg-type]
        category="composite" if change_type == "REMOVE_TASK_WITH_REWIRE" else "node",
        summary="Removed X",
        old_key="X",
        details={"activity_type": activity_type},
    )
    return [item.id for item in checklist_for(change)]


@pytest.mark.parametrize("change_type", ["REMOVE_TASK_WITH_REWIRE", "ACTIVITY_REMOVED"])
def test_a_removed_outcome_event_asks_only_about_what_recorded_it(change_type: str) -> None:
    items = _removed(change_type, "intermediateThrowEvent")

    assert items == ["state.outcome", "usecase.handler", "test.flow"]


@pytest.mark.parametrize("change_type", ["REMOVE_TASK_WITH_REWIRE", "ACTIVITY_REMOVED"])
def test_a_removed_service_task_asks_about_its_automation_not_its_screens(change_type: str) -> None:
    items = _removed(change_type, "serviceTask")

    assert "usecase.remove" in items and "api.trigger" in items and "ui.status" in items
    assert "ui.remove" not in items and "style.cleanup" not in items


def test_a_removed_user_task_keeps_the_full_removal_checklist() -> None:
    assert _removed("REMOVE_TASK_WITH_REWIRE", "userTask") == [
        "ui.remove",
        "style.cleanup",
        "api.remove",
        "usecase.remove",
        "state.transition",
        "db.migration",
        "test.update",
    ]


@pytest.mark.parametrize(
    "change_type",
    [
        "ACTIVITY_ADDED",
        "INSERT_TASK",
        "ACTIVITY_REMOVED",
        "REMOVE_TASK_WITH_REWIRE",
        "ACTOR_CHANGED",
        "ACTIVITY_RENAMED",
    ],
)
def test_a_call_activity_has_no_checklist_of_its_own(change_type: str) -> None:
    # Its code is in the process it calls; that process's plan covers it.
    assert _removed(change_type, "callActivity") == []


@pytest.mark.parametrize("change_type", ["ACTIVITY_ADDED", "INSERT_TASK", "ACTIVITY_REMOVED"])
def test_a_manual_task_has_no_checklist(change_type: str) -> None:
    assert _removed(change_type, "manualTask") == []


def test_an_event_moving_to_another_lane_has_no_checklist() -> None:
    assert _removed("ACTOR_CHANGED", "startEvent") == []


def _ids(key: str) -> set[str]:
    return {f"{layer}.{item_id}" for layer, item_id, _ in TEMPLATES[key]}


def test_a_user_step_reaches_the_screen_through_client_errors_labels_and_component_tests() -> None:
    assert {"api.client", "api.errors", "ui.status_label", "test.ui"} <= _ids("INSERT_TASK.user")
    assert _ids("ACTIVITY_ADDED.user") == _ids("INSERT_TASK.user")


def test_a_service_step_says_how_screens_read_its_result() -> None:
    assert {"api.read", "api.client", "test.ui"} <= _ids("INSERT_TASK.service")


@pytest.mark.parametrize("kind", ["XOR-AND", "XOR-OR", "AND-OR"])
def test_a_stack_people_work_in_asks_for_the_client_and_component_tests(kind: str) -> None:
    assert {"api.client", "test.ui"} <= _ids(f"STACK_FORMED.{kind}")


@pytest.mark.parametrize("kind", ["XOR-AND", "XOR-OR", "AND-OR"])
def test_a_system_stack_asks_where_people_read_what_it_stored(kind: str) -> None:
    assert {"api.read", "ui.result", "test.ui"} <= _ids(f"STACK_FORMED.{kind}.system")


def test_a_service_step_asks_where_its_result_is_stored() -> None:
    assert ("db", "result") in {
        (layer, item) for layer, item, _ in TEMPLATES["INSERT_TASK.service"]
    }
