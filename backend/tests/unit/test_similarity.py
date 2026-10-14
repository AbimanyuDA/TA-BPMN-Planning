import pytest

from app.diff.similarity import ExactScorer, JaroWinklerScorer, jaro_winkler


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        # Reference values from Winkler (1990) and the usual textbook examples.
        ("martha", "marhta", 0.961),
        ("dwayne", "duane", 0.84),
        ("dixon", "dicksonx", 0.813),
        ("same", "same", 1.0),
        ("abc", "", 0.0),
    ],
)
def test_jaro_winkler_matches_the_reference_values(a: str, b: str, expected: float) -> None:
    assert jaro_winkler(a, b) == pytest.approx(expected, abs=0.001)


def test_scorers_return_a_matrix_old_by_new() -> None:
    old = ["Submit purchase request", "Review purchase request"]
    new = ["submit  purchase request", "Approve request", "Pay"]

    exact = ExactScorer().scores(old, new)
    jw = JaroWinklerScorer().scores(old, new)

    assert exact.shape == jw.shape == (2, 3)
    assert exact[0, 0] == 1.0 and exact.sum() == 1.0
    assert jw[0, 0] == 1.0 and 0 < jw[1, 1] < 1
