"""Changes to stacked branching between a baseline and a draft (docs/metode-invisible-non-prime.md
§5): a stack formed, dissolved, turned into another kind, given or stripped of a branch, or two
stacks combined under one XOR into AND-OR."""

from app.diff.changes import Change
from app.diff.differ import DiffResult
from tests.bpmn_builder import bpmn
from tests.unit.test_differ import diff_xml

STACK_TYPES = (
    "STACK_FORMED",
    "STACK_DISSOLVED",
    "STACK_TYPE_CHANGED",
    "STACK_BRANCH_ADDED",
    "STACK_BRANCH_REMOVED",
    "STACK_COMBINED",
)

START = [("S", "startEvent", "Mulai"), ("x1", "exclusiveGateway", "Lebih dari 5 hari?")]
END = [
    ("SH", "task", "Setujui atasan saja"),
    ("x2", "exclusiveGateway", ""),
    ("E", "endEvent", "Selesai"),
]


def long_leave(inner: str | None, extra: list | None = None) -> bytes:  # type: ignore[type-arg]
    """Long leave goes to a block of HR and manager approval (inner gateway type), or, with no
    inner gateway, to the manager alone; short leave to the manager alone."""
    extra = extra or []
    if inner is None:
        nodes = [*START, ("MG", "task", "Setujui atasan"), *END]
        flows = [("S", "x1"), ("x1", "MG"), ("x1", "SH"), ("MG", "x2"), ("SH", "x2"), ("x2", "E")]
        return bpmn(nodes, flows)
    block = [("HR", "task", "Verifikasi HRD"), ("MG", "task", "Setujui atasan"), *extra]
    nodes = [*START, ("g1", inner, ""), *block, ("g2", inner, ""), *END]
    flows = [("S", "x1"), ("x1", "g1"), ("x1", "SH")]
    flows += [("g1", key) for key, _, _ in block] + [(key, "g2") for key, _, _ in block]
    flows += [("g2", "x2"), ("SH", "x2"), ("x2", "E")]
    return bpmn(nodes, flows)


def stack_changes(result: DiffResult) -> list[Change]:
    return [c for c in result.changes if c.type in STACK_TYPES]


def test_a_block_put_behind_a_choice_forms_a_stack() -> None:
    (change,) = stack_changes(diff_xml(long_leave(None), long_leave("parallelGateway")))

    assert change.type == "STACK_FORMED"
    assert change.details["stack"] == "XOR-AND"
    assert change.details["outer"] == "x1" and change.details["inner"] == "g1"
    assert sorted(change.details["branches"]) == ["Setujui atasan", "Verifikasi HRD"]
    assert "XOR-AND" in change.summary and "parallel" in change.summary


def test_a_block_taken_away_dissolves_the_stack() -> None:
    (change,) = stack_changes(diff_xml(long_leave("parallelGateway"), long_leave(None)))

    assert change.type == "STACK_DISSOLVED"
    assert change.details["stack"] == "XOR-AND"
    assert change.old_key == "tau:x1>g1" and change.new_key is None


def test_a_task_put_between_the_choice_and_the_block_dissolves_the_stack() -> None:
    nodes = [
        *START,
        ("NOTE", "task", "Catat alasan cuti panjang"),
        ("g1", "parallelGateway", ""),
        ("HR", "task", "Verifikasi HRD"),
        ("MG", "task", "Setujui atasan"),
        ("g2", "parallelGateway", ""),
        *END,
    ]
    flows = [
        ("S", "x1"),
        ("x1", "NOTE"),
        ("NOTE", "g1"),
        ("x1", "SH"),
        ("g1", "HR"),
        ("g1", "MG"),
        ("HR", "g2"),
        ("MG", "g2"),
        ("g2", "x2"),
        ("SH", "x2"),
        ("x2", "E"),
    ]

    types = [
        c.type for c in stack_changes(diff_xml(long_leave("parallelGateway"), bpmn(nodes, flows)))
    ]
    assert types == ["STACK_DISSOLVED"]


def test_an_and_block_made_inclusive_changes_the_stack_type() -> None:
    (change,) = stack_changes(
        diff_xml(long_leave("parallelGateway"), long_leave("inclusiveGateway"))
    )

    assert change.type == "STACK_TYPE_CHANGED"
    assert (change.details["from"], change.details["to"]) == ("XOR-AND", "XOR-OR")
    assert change.old_key == change.new_key == "tau:x1>g1"


def test_a_branch_added_to_or_removed_from_the_block() -> None:
    director = [("DIR", "task", "Setujui direksi")]
    added = stack_changes(
        diff_xml(long_leave("parallelGateway"), long_leave("parallelGateway", director))
    )
    removed = stack_changes(
        diff_xml(long_leave("parallelGateway", director), long_leave("parallelGateway"))
    )

    assert [(c.type, c.details["branches_added"]) for c in added] == [
        ("STACK_BRANCH_ADDED", ["Setujui direksi"])
    ]
    assert [(c.type, c.details["branches_removed"]) for c in removed] == [
        ("STACK_BRANCH_REMOVED", ["Setujui direksi"])
    ]


def test_an_or_block_added_beside_the_and_block_combines_them_into_and_or() -> None:
    nodes = [
        *START,
        ("g1", "parallelGateway", ""),
        ("HR", "task", "Verifikasi HRD"),
        ("MG", "task", "Setujui atasan"),
        ("g2", "parallelGateway", ""),
        ("o1", "inclusiveGateway", ""),
        ("DOC", "task", "Unggah surat dokter"),
        ("LET", "task", "Unggah surat keterangan"),
        ("o2", "inclusiveGateway", ""),
        *END,
    ]
    flows = [
        ("S", "x1"),
        ("x1", "g1"),
        ("x1", "o1"),
        ("x1", "SH"),
        ("g1", "HR"),
        ("g1", "MG"),
        ("HR", "g2"),
        ("MG", "g2"),
        ("o1", "DOC"),
        ("o1", "LET"),
        ("DOC", "o2"),
        ("LET", "o2"),
        ("g2", "x2"),
        ("o2", "x2"),
        ("SH", "x2"),
        ("x2", "E"),
    ]

    (change,) = stack_changes(diff_xml(long_leave("parallelGateway"), bpmn(nodes, flows)))

    assert change.type == "STACK_COMBINED"
    assert (change.details["from"], change.details["to"]) == ("XOR-AND", "AND-OR")
    assert sorted(change.details["branches_added"]) == [
        "Unggah surat dokter",
        "Unggah surat keterangan",
    ]


def test_no_stack_change_without_a_structural_one() -> None:
    same = long_leave("parallelGateway")
    renamed = same.replace(b"Verifikasi HRD", b"Periksa oleh HRD")

    assert stack_changes(diff_xml(same, same)) == []
    assert stack_changes(diff_xml(same, renamed)) == []


def test_stack_changes_stand_beside_the_other_changes_without_taking_their_parts() -> None:
    result = diff_xml(long_leave(None), long_leave("parallelGateway"))
    (change,) = stack_changes(result)

    assert change.category == "composite" and change.parts == () and change.covered_by is None
    assert [
        c for c in result.changes if c.type == "ACTIVITY_ADDED"
    ]  # "Verifikasi HRD" is still there


def checklist_ids(result: DiffResult) -> dict[str, list[str]]:
    return {c.type: [i.id for i in c.checklist] for c in stack_changes(result)}


def test_each_stack_kind_gets_the_checklist_of_its_synchronisation() -> None:
    xor_and = checklist_ids(diff_xml(long_leave(None), long_leave("parallelGateway")))
    xor_or = checklist_ids(diff_xml(long_leave(None), long_leave("inclusiveGateway")))

    assert xor_and["STACK_FORMED"] == [
        "state.sync_all",
        "usecase.guard",
        "usecase.complete_each",
        "api.parallel",
        "ui.progress",
        "usecase.after_block",
        "api.client",
        "test.branches",
        "test.ui",
        "test.existing",
    ]
    assert xor_or["STACK_FORMED"] == [
        "state.record_chosen",
        "state.sync_chosen",
        "usecase.choose",
        "usecase.after_block",
        "api.choice",
        "ui.choice",
        "api.client",
        "test.combinations",
        "test.ui",
        "test.existing",
    ]


def test_a_changed_stack_type_asks_about_cases_waiting_under_the_old_rule() -> None:
    (change,) = stack_changes(
        diff_xml(long_leave("parallelGateway"), long_leave("inclusiveGateway"))
    )

    ids = [i.id for i in change.checklist]
    assert change.details["variant"] == "XOR-OR"
    assert "state.sync_chosen" in ids and ids[-1] == "state.migrate"


def test_dissolved_and_branch_changes_have_their_own_checklists() -> None:
    director = [("DIR", "task", "Setujui direksi")]
    dissolved = checklist_ids(diff_xml(long_leave("parallelGateway"), long_leave(None)))
    added = checklist_ids(
        diff_xml(long_leave("parallelGateway"), long_leave("parallelGateway", director))
    )

    assert dissolved["STACK_DISSOLVED"][0] == "state.sync_remove"
    assert "db.migration" in dissolved["STACK_DISSOLVED"]
    assert added["STACK_BRANCH_ADDED"][0] == "state.sync_update"


def system_block(inner: str) -> bytes:
    """Like long_leave, but both branches of the block are done by the system."""
    xml = long_leave(inner)
    for key, name in ((b"HR", b"Verifikasi HRD"), (b"MG", b"Setujui atasan")):
        task = b'<bpmn:task id="' + key + b'" name="' + name + b'"></bpmn:task>'
        assert task in xml
        xml = xml.replace(task, task.replace(b"bpmn:task", b"bpmn:serviceTask"))
    return xml


def test_a_block_of_system_tasks_gets_a_checklist_without_per_branch_progress() -> None:
    before = long_leave(None)
    after = system_block("parallelGateway")
    assert b"serviceTask" in after
    (change,) = stack_changes(diff_xml(before, after))

    ids = [i.id for i in change.checklist]
    assert change.details["system_block"] is True
    assert change.details["variant"] == "XOR-AND.system"
    assert "state.sync_all" in ids and "test.branches" in ids
    assert not {"ui.progress", "usecase.complete_each", "api.parallel"} & set(ids)


def test_a_block_people_work_on_keeps_the_full_checklist() -> None:
    (change,) = stack_changes(diff_xml(long_leave(None), long_leave("parallelGateway")))

    assert change.details["system_block"] is False
    assert "ui.progress" in [i.id for i in change.checklist]


def test_stack_items_name_the_branches_they_are_about() -> None:
    (change,) = stack_changes(diff_xml(long_leave(None), long_leave("parallelGateway")))
    sync = next(i for i in change.checklist if i.id == "state.sync_all")

    assert "Verifikasi HRD" in sync.text and "Setujui atasan" in sync.text


def test_the_synchronisation_of_a_stack_cannot_be_ruled_out() -> None:
    from app.plans.assemble import required_items

    and_block = stack_changes(diff_xml(long_leave(None), long_leave("parallelGateway")))[0]
    or_block = stack_changes(diff_xml(long_leave(None), long_leave("inclusiveGateway")))[0]
    dissolved = stack_changes(diff_xml(long_leave("parallelGateway"), long_leave(None)))[0]

    assert {"state.sync_all", "usecase.after_block", "test.branches"} <= required_items(and_block)
    assert {
        "state.sync_chosen",
        "usecase.choose",
        "usecase.after_block",
        "api.choice",
        "ui.choice",
        "test.combinations",
    } <= required_items(or_block)
    assert "state.sync_remove" in required_items(dissolved)
    for change in (and_block, or_block, dissolved):
        assert required_items(change) <= {i.id for i in change.checklist}


def test_an_or_block_keeps_the_choice_and_waits_for_it_as_two_items() -> None:
    # Multi-choice and synchronising merge are two patterns: keeping which branches were chosen
    # is not yet a status that holds the case until they are done.
    (change,) = stack_changes(diff_xml(long_leave(None), long_leave("inclusiveGateway")))
    text = {i.id: i.text for i in change.checklist}

    assert text["state.record_chosen"].startswith("Record of which branches")
    assert text["state.sync_chosen"].startswith("Status that waits until every chosen branch")


def test_the_step_after_a_block_people_work_in_must_wait_for_it() -> None:
    and_block = stack_changes(diff_xml(long_leave(None), long_leave("parallelGateway")))[0]
    system = stack_changes(diff_xml(long_leave(None), system_block("parallelGateway")))[0]

    after = next(i for i in and_block.checklist if i.id == "usecase.after_block")
    assert "refuses to start" in after.text
    # The system runs its block in one transaction; there is nothing for a next step to wait on.
    assert "usecase.after_block" not in {i.id for i in system.checklist}


def test_every_stack_item_names_the_branches_it_is_about() -> None:
    and_block = stack_changes(diff_xml(long_leave(None), long_leave("parallelGateway")))[0]
    or_block = stack_changes(diff_xml(long_leave(None), long_leave("inclusiveGateway")))[0]

    for change in (and_block, or_block):
        for item in change.checklist:
            assert "Verifikasi HRD" in item.text and "Setujui atasan" in item.text, item.id


def test_a_system_block_asks_for_no_screen_to_choose_on() -> None:
    from app.plans.assemble import required_items

    (change,) = stack_changes(diff_xml(long_leave(None), system_block("inclusiveGateway")))

    ids = {i.id for i in change.checklist}
    assert not {"ui.choice", "api.choice", "usecase.after_block"} & ids
    assert required_items(change) <= ids


def test_and_or_items_name_the_branches_of_their_own_block() -> None:
    from tests.unit.test_stack_source import and_or_xml

    empty = bpmn([("S", "startEvent", "Mulai"), ("E", "endEvent", "Selesai")], [("S", "E")])
    (change,) = stack_changes(diff_xml(empty, and_or_xml()))
    text = {i.id: i.text for i in change.checklist}

    assert (
        "Potong sisa cuti" in text["state.sync_all"] and "Kirim email" not in text["state.sync_all"]
    )
    assert "Kirim email" in text["state.sync_chosen"] and "Potong" not in text["state.sync_chosen"]
    assert (
        "Potong sisa cuti" in text["state.which_block"]
        and "Kirim email" in text["state.which_block"]
    )


def redrawn(xml: bytes) -> bytes:
    """The same diagram with every element given a new id, as another editor would export it."""
    from evaluation.representations import regenerate_ids

    text, _ = regenerate_ids(xml.decode(), keep={"P"})
    return text.encode()


def test_a_branch_added_in_a_redrawn_draft_is_still_a_branch_added() -> None:
    director = [("DIR", "task", "Setujui direksi")]
    added = stack_changes(
        diff_xml(long_leave("parallelGateway"), redrawn(long_leave("parallelGateway", director)))
    )
    removed = stack_changes(
        diff_xml(long_leave("parallelGateway", director), redrawn(long_leave("parallelGateway")))
    )

    assert [c.type for c in added] == ["STACK_BRANCH_ADDED"]
    assert [c.type for c in removed] == ["STACK_BRANCH_REMOVED"]


def test_a_redrawn_draft_does_not_pair_a_dissolved_stack_with_an_unrelated_one() -> None:
    nodes = [
        *START,
        ("NOTE", "task", "Catat alasan cuti panjang"),
        ("g1", "parallelGateway", ""),
        ("HR", "task", "Verifikasi HRD"),
        ("MG", "task", "Setujui atasan"),
        ("g2", "parallelGateway", ""),
        *END,
    ]
    flows = [
        ("S", "x1"),
        ("x1", "NOTE"),
        ("NOTE", "g1"),
        ("x1", "SH"),
        ("g1", "HR"),
        ("g1", "MG"),
        ("HR", "g2"),
        ("MG", "g2"),
        ("g2", "x2"),
        ("SH", "x2"),
        ("x2", "E"),
    ]

    types = [
        c.type
        for c in stack_changes(diff_xml(long_leave("parallelGateway"), redrawn(bpmn(nodes, flows))))
    ]
    assert types == ["STACK_DISSOLVED"]


LAYERS = frozenset({"db", "state", "usecase", "api", "ui", "style", "test"})


def test_a_block_people_work_in_needs_an_action_and_progress_per_branch() -> None:
    from app.plans.assemble import required_items

    result = diff_xml(long_leave(None), long_leave("parallelGateway"))
    (change,) = [c for c in result.changes if c.type == "STACK_FORMED"]
    needed = {"usecase.complete_each", "api.parallel", "ui.progress", "test.existing"}

    assert needed <= required_items(change, LAYERS)
    assert "ui.progress" not in required_items(change, LAYERS - {"ui"})
    assert required_items(change, LAYERS) <= {i.id for i in change.checklist}
