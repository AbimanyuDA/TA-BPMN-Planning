import json
from pathlib import Path

from evaluation.e2 import Truth, score, wrong_picks


def truth(tmp_path: Path) -> Truth:
    path = tmp_path / "gt.json"
    path.write_text(
        json.dumps(
            {
                "links": [
                    {
                        "activity_id": "T1",
                        "layer": "api",
                        "target": {"kind": "route", "ref": "POST /a"},
                    },
                    {
                        "activity_id": "T1",
                        "layer": "api",
                        "target": {"kind": "symbol", "ref": "h.go::a"},
                    },
                    {
                        "activity_id": "T1",
                        "layer": "db",
                        "target": {"kind": "symbol", "ref": "s.go::A"},
                    },
                    {
                        "activity_id": "T2",
                        "layer": "api",
                        "target": {"kind": "route", "ref": "POST /b"},
                    },
                ]
            }
        )
    )
    return Truth.load(path)


def test_recall_counts_slots_and_precision_counts_predictions(tmp_path: Path) -> None:
    gt = truth(tmp_path)
    predictions = {
        ("T1", "api"): ["route:POST /a", "symbol:h.go::a", "symbol:api/openapi.yaml::POST /a"],
        ("T1", "db"): ["table:a"],
        ("T2", "api"): [],
    }

    result = score(gt, predictions)

    assert result["api"]["recall"] == 0.5  # T1 found (either answer counts), T2 missed
    assert result["api"]["precision"] == 2 / 3
    assert result["db"]["recall"] == 0.0 and result["db"]["precision"] == 0.0
    assert wrong_picks(gt, predictions) == {"OpenAPI operation": 1, "database table": 1}
