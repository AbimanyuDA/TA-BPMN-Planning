import json
import subprocess
from pathlib import Path

from evaluation.e3 import plan_metrics, record_truth, summarise
from tests.unit.test_plan_markdown import plan


def test_files_are_compared_and_hallucinations_counted() -> None:
    made = plan()
    expected = frozenset({"backend/migrations/000010_budget.up.sql", "backend/store.go"})

    metrics = plan_metrics(made, expected, seconds=12.34)

    assert metrics["files"]["recall"] == 0.5 and metrics["files"]["precision"] == 1.0
    assert metrics["dropped"] == {"step": 1} and metrics["hallucination_rate"] == 0.5
    assert metrics["seconds"] == 12.3


def test_summary_reports_mean_and_spread_per_variant() -> None:
    runs = [
        {
            "variant": "full",
            "files": {"precision": p, "recall": 0.5, "f1": 0.5},
            "hallucination_rate": 0.0,
            "coverage": {"missing": 1},
            "tokens": 100,
            "seconds": 10.0,
        }
        for p in (0.4, 0.6)
    ]

    (row,) = summarise(runs)

    assert row["file_precision"] == {"mean": 0.5, "sd": 0.1414}
    assert row["runs"] == 2


def test_truth_is_recorded_from_a_branch(tmp_path: Path) -> None:
    repo = tmp_path / "erp"
    repo.mkdir()

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)

    git("init", "-b", "main")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    (repo / "a.go").write_text("package a\n")
    git("add", ".")
    git("commit", "-m", "base")
    git("checkout", "-b", "scenario")
    (repo / "a.go").write_text("package a\n// changed\n")
    (repo / "b.sql").write_text("select 1;\n")
    git("add", ".")
    git("commit", "-m", "scenario")
    truth = tmp_path / "truth.json"

    files = record_truth(truth, "insert-user-task", repo, "scenario", "main")

    assert files == ["a.go", "b.sql"]
    assert json.loads(truth.read_text())["scenarios"][0]["expected_files"] == files
