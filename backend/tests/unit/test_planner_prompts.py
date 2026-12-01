from app.agents.planner.prompts import ANALYST, PLANNER, PROMPT_VERSION, REVIEWER


def _flat(text: str) -> str:
    return " ".join(text.split())


def test_every_agent_is_told_that_existing_migrations_are_never_edited() -> None:
    for prompt in (ANALYST, PLANNER, REVIEWER):
        assert "existing migration" in _flat(prompt)


def test_an_event_that_only_marks_an_outcome_is_not_treated_as_code() -> None:
    assert "only marks an outcome has no code of its own" in _flat(ANALYST)
    assert "removed event is not a removed status" in _flat(REVIEWER)


def test_the_prompt_version_moved_with_the_rules() -> None:
    assert PROMPT_VERSION == "planner/12"


def test_agents_take_rules_only_from_the_bpmn_and_contracts() -> None:
    assert "come only from the BPMN and the business contracts" in _flat(ANALYST)
    assert "a decision already drawn is not a question" in _flat(ANALYST)
    assert "a rule you would have to invent" in _flat(PLANNER)
    assert "neither the BPMN nor a business contract states" in _flat(REVIEWER)


def test_a_decision_reaches_the_analyst_as_readable_branches() -> None:
    from app.agents.planner.prompts import change_lines
    from app.diff.changes import Change

    change = Change(
        id="ADD_DECISION:G",
        type="ADD_DECISION",
        category="composite",
        summary='New decision "Sisa cuti cukup?" after "Periksa sisa cuti": ...',
        new_key="C",
        details={
            "gateway": "G",
            "name": "Sisa cuti cukup?",
            "type": "XOR",
            "after": "C",
            "branches": [
                {
                    "to": "B",
                    "label": "Cukup",
                    "condition": "days <= remainingDays",
                    "default": False,
                },
                {"to": "R", "label": "Tidak cukup", "condition": None, "default": True},
            ],
        },
    )

    text = "\n".join(change_lines("C1", change))

    assert 'Decision "Sisa cuti cukup?" (XOR, gateway G) after C:' in text
    assert '- "Cukup": when days <= remainingDays -> B' in text
    assert '- "Tidak cukup": otherwise (default) -> R' in text
    assert "branches=" not in text


def test_the_analyst_sees_the_other_changes_of_the_same_edit() -> None:
    from app.agents.planner.prompts import analyst_messages
    from app.diff.changes import Change

    insert = Change(
        id="INSERT_TASK:C", type="INSERT_TASK", category="composite", summary="Inserted check."
    )
    decision = Change(
        id="ADD_DECISION:G",
        type="ADD_DECISION",
        category="composite",
        summary="New decision after check.",
        details={"name": "Enough?", "type": "XOR", "gateway": "G", "after": "C", "branches": []},
    )

    messages = analyst_messages(
        language="id",
        process="Leave",
        alias="C1",
        change=insert,
        related=[("C2", decision)],
        tasks=[],
        gateway_notes={},
        folders={},
        evidence=[],
    )
    text = messages[-1].content

    assert "Other changes in the same edit" in text
    assert "C2 (ADD_DECISION): New decision after check." in text
    assert 'Decision "Enough?"' in text


def test_an_added_outcome_event_does_not_ask_for_code_to_raise_it() -> None:
    from app.diff.changes import Change
    from app.rules.templates import checklist_for

    for change_type in ("INSERT_TASK", "ACTIVITY_ADDED"):
        change = Change(
            id=f"{change_type}:EV",
            type=change_type,  # type: ignore[arg-type]
            category="composite",
            summary="Added event",
            new_key="EV",
            details={"activity_type": "intermediateThrowEvent"},
        )
        assert [i.id for i in checklist_for(change)] == [
            "state.outcome",
            "usecase.handler",
            "test.flow",
        ]


def test_notes_reach_the_agents_as_the_business_words() -> None:
    from app.agents.planner.prompts import analyst_messages, planner_messages
    from app.diff.changes import Change
    from app.plans.context import TaskRef

    rule = "Tolak otomatis kalau jumlah hari melebihi sisa cuti."
    noted = Change(
        id="NOTE_CHANGED:C",
        type="NOTE_CHANGED",
        category="node",
        summary=f'New note on "Periksa sisa cuti": "{rule}"',
        new_key="C",
        details={"element": "C", "from": [], "to": [rule]},
    )
    analyst = analyst_messages(
        language="id",
        process="Pengajuan cuti",
        alias="C1",
        change=noted,
        tasks=[TaskRef("C", "Periksa sisa cuti", "changed", True, notes=(rule,))],
        gateway_notes={},
        folders={},
        evidence=[],
        process_notes=("Cuti bersama tidak memotong jatah.",),
    )[-1].content
    planner = planner_messages(
        language="id",
        process="Pengajuan cuti",
        layers=("api", "usecase"),
        changes={"C1": noted},
        analyses={},
        folders={},
        evidence=[],
        process_notes=("Cuti bersama tidak memotong jatah.",),
    )[-1].content

    assert f'Note now: "{rule}"' in analyst and "Note before: (none)" in analyst
    assert f'  Note: "{rule}"' in analyst  # under the task it belongs to
    assert '- "Cuti bersama tidak memotong jatah."' in analyst
    assert f'Note now: "{rule}"' in planner and "Cuti bersama tidak memotong jatah." in planner
    assert "Notes are the business's own words" in _flat(ANALYST)


def test_code_sketches_are_kept_short() -> None:
    assert "in at most about 30 lines" in _flat(PLANNER)
    assert "show it once and name the others" in _flat(PLANNER)


def test_what_other_processes_already_planned_reaches_analyst_and_planner() -> None:
    from app.agents.planner.prompts import analyst_messages, planner_messages
    from tests.unit.test_plan_assemble import INSERT

    elsewhere = ["Tetapkan jatah tahunan: new backend/migrations/000003_add_hrd_role.up.sql"]
    analyst = analyst_messages(
        language="id",
        process="P",
        alias="C1",
        change=INSERT,
        tasks=[],
        gateway_notes={},
        folders={},
        evidence=[],
        elsewhere=elsewhere,
    )
    planner = planner_messages(
        language="id",
        process="P",
        layers=["db"],
        changes={"C1": INSERT},
        analyses={},
        folders={},
        evidence=[],
        elsewhere=elsewhere,
    )

    for messages in (analyst, planner):
        text = messages[-1].content
        assert "000003_add_hrd_role" in text and "do not plan them again" in text


def test_a_change_whose_branches_are_names_reaches_the_analyst_as_details() -> None:
    # A stack change and PARALLELIZE list their branches as plain names or keys, not as the
    # branch records of a decision; the prompt must not read them as a decision.
    from app.agents.planner.prompts import change_lines
    from tests.unit.test_differ import diff_xml
    from tests.unit.test_stack_changes import long_leave

    result = diff_xml(long_leave(None), long_leave("parallelGateway"))
    for change in result.changes:
        if change.covered_by is None:
            text = "\n".join(change_lines("C1", change))
            assert text.startswith(f"Change C1 ({change.type})")
    (stack,) = [c for c in result.changes if c.type == "STACK_FORMED"]
    text = "\n".join(change_lines("C2", stack))
    details = next(line for line in text.splitlines() if line.startswith("Details: "))
    assert "branches=" in details and "Verifikasi HRD" in details and "stack=XOR-AND" in details
    assert "Decision" not in text
