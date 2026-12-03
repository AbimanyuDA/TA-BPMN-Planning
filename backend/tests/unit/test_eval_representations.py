"""Why a graph: the same fifteen stack scenarios read as text, as elements by id, as a graph
without τ labels, and as the graph with them."""

from evaluation import representations, stacks

_XML = (
    '<process id="P"><task id="T1" name="A"><outgoing>F1</outgoing></task>'
    '<sequenceFlow id="F1" sourceRef="T1" targetRef="T2"/></process>'
)


def test_regenerated_ids_replace_every_reference_but_keep_names() -> None:
    renamed, mapping = representations.regenerate_ids(_XML, keep={"P"})

    assert set(mapping) == {"T1", "F1"}
    assert 'id="T1"' not in renamed and ">F1<" not in renamed
    assert f'sourceRef="{mapping["T1"]}"' in renamed and 'name="A"' in renamed
    assert 'id="P"' in renamed


def test_only_the_labelled_graph_names_the_stack_changes() -> None:
    result = representations.run(stacks.load())
    summary = result["summary"]

    assert summary["graph_tau"]["recall"] == 1.0
    for name in ("text", "elements", "graph_generic"):
        assert summary[name]["recall"] == 0.0
    assert len(result["scenarios"]) == 15


def test_with_regenerated_ids_the_graph_still_finds_the_changes_and_elements_do_not() -> None:
    robust = representations.run(stacks.load())["regenerated"]

    assert robust["graph_tau"]["tp"] == 16 and robust["graph_tau"]["fn"] == 0
    assert robust["graph_generic"]["recall"] == 0.0
    assert robust["elements_reported"] > 10 * robust["elements_reported_original"]


def test_a_renamed_and_redrawn_task_is_offered_and_once_confirmed_is_exact() -> None:
    robust = representations.run(stacks.load())["regenerated"]
    renamed = next(s for s in robust["scenarios"] if s["id"].startswith("11"))

    # Scenario 11 renames a task; with a new id as well nothing pairs it automatically, so it reads
    # as one branch removed and one added. The system offers the pair to a person instead.
    assert renamed["graph_tau"]["fp"] == 2 and renamed["offers"] == 1
    assert robust["graph_tau_confirmed"]["precision"] == 1.0
    assert robust["graph_tau_confirmed"]["recall"] == 1.0
