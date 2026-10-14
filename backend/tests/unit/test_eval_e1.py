from app.diff.matcher import MatchSettings
from app.diff.similarity import ExactScorer, JaroWinklerScorer
from evaluation import e1
from evaluation.metrics import Score, compare
from evaluation.scenarios import SCENARIOS


def test_scores_count_hits_misses_and_extras() -> None:
    score = compare({"a", "b", "c"}, {"b", "c", "d"})

    assert (score.tp, score.fp, score.fn) == (2, 1, 1)
    assert score.precision == score.recall == 2 / 3
    assert Score().precision is None and Score().f1 is None


def test_every_scenario_is_found_exactly_when_ids_are_kept() -> None:
    for scenario in SCENARIOS:
        case = e1.run_case(scenario, "ids-kept", "exact", ExactScorer(), MatchSettings())

        assert case.missed == frozenset() and case.extra == (), scenario.id


def test_with_a_person_deciding_redrawn_and_reworded_diagrams_are_exact() -> None:
    for scenario in SCENARIOS:
        case = e1.run_case(
            scenario,
            "ids-regenerated-reworded",
            "jaro-winkler + person",
            JaroWinklerScorer(),
            MatchSettings(),
            person=True,
        )

        assert case.missed == frozenset() and case.extra == (), scenario.id
