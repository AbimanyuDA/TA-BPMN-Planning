"""Runs the thesis experiments and writes their results to eval/results/.

uv run python -m evaluation e1            # diff and matcher (no network)
uv run python -m evaluation e2 --project <id> --process <id>
uv run python -m evaluation e3 ...
"""

import argparse

from app.core.config import get_settings
from app.diff.matcher import MatchSettings
from app.diff.similarity import EmbeddingScorer, ExactScorer, JaroWinklerScorer, NameScorer
from app.embedding.fastembed_embedder import FastEmbedEmbedder
from evaluation import e1
from evaluation.report import markdown_table, save


def run_e1() -> None:
    settings = get_settings()
    sbert = FastEmbedEmbedder(settings.embedding_model, cache_dir=settings.model_cache_dir)
    scorers: dict[str, NameScorer | None] = {
        "exact": ExactScorer(),
        "jaro-winkler": JaroWinklerScorer(),
        "sbert": EmbeddingScorer(sbert),
    }
    result = e1.run(scorers, MatchSettings(settings.match_threshold, settings.match_ambiguous_from))
    rows = [
        [
            r["condition"],
            r["matcher"],
            r["changes"]["precision"],
            r["changes"]["recall"],
            r["changes"]["f1"],
            r["matching"]["precision"],
            r["matching"]["recall"],
            r["ambiguous_pairs"],
        ]
        for r in result["summary"]
    ]
    table = markdown_table(
        [
            "Condition",
            "Matcher",
            "Change P",
            "Change R",
            "Change F1",
            "Match P",
            "Match R",
            "Pairs for a person",
        ],
        rows,
    )
    path = save("e1", {"settings": {"threshold": settings.match_threshold}, **result}, table)
    print(table)
    print(f"\nWritten to {path}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m evaluation")
    parser.add_argument("experiment", choices=["e1"])
    args = parser.parse_args()
    if args.experiment == "e1":
        run_e1()


if __name__ == "__main__":
    main()
