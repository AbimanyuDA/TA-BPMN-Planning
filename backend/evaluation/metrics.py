from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Score:
    """Counts of true positives, false positives and false negatives, and the usual rates. A rate
    with nothing to measure is reported as None rather than 0 or 1."""

    tp: int = 0
    fp: int = 0
    fn: int = 0

    def __add__(self, other: "Score") -> "Score":
        return Score(self.tp + other.tp, self.fp + other.fp, self.fn + other.fn)

    @property
    def precision(self) -> float | None:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else None

    @property
    def recall(self) -> float | None:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else None

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        if p is None or r is None or p + r == 0:
            return None if p is None or r is None else 0.0
        return 2 * p * r / (p + r)

    def as_dict(self) -> dict[str, float | int | None]:
        return {
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
            "precision": _round(self.precision),
            "recall": _round(self.recall),
            "f1": _round(self.f1),
        }


def compare[T](expected: Iterable[T], found: Iterable[T]) -> Score:
    expected, found = set(expected), set(found)
    return Score(len(expected & found), len(found - expected), len(expected - found))


def total(scores: Iterable[Score]) -> Score:
    result = Score()
    for score in scores:
        result = result + score
    return result


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def holm(p_values: dict[str, float | None]) -> dict[str, float | None]:
    """Holm's step-down correction. A test without a p-value stays None and is not counted."""
    ranked = sorted((p, name) for name, p in p_values.items() if p is not None)
    adjusted: dict[str, float] = {}
    floor = 0.0
    for i, (p, name) in enumerate(ranked):
        floor = max(floor, min(1.0, p * (len(ranked) - i)))
        adjusted[name] = floor
    return {name: adjusted.get(name) for name in p_values}
