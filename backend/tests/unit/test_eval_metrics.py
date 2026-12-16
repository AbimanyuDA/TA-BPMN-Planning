import pytest

from evaluation.metrics import holm


def test_holm_multiplies_the_smallest_p_by_the_number_of_tests() -> None:
    adjusted = holm({"text": 0.04, "elements": 0.001, "generic": 0.03})
    assert adjusted["elements"] == pytest.approx(0.003)
    assert adjusted["generic"] == pytest.approx(0.06)
    # 0.04 x 1 is below the step before it, so it keeps that step's value.
    assert adjusted["text"] == pytest.approx(0.06)


def test_holm_never_goes_above_one() -> None:
    assert holm({"a": 0.6, "b": 0.9}) == {"a": 1.0, "b": 1.0}


def test_holm_leaves_a_test_that_could_not_run_out_of_the_count() -> None:
    assert holm({"a": 0.02, "b": None}) == {"a": 0.02, "b": None}
