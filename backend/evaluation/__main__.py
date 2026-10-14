"""Runs the thesis experiments and writes their results to eval/results/.

uv run python -m evaluation e1            # diff and matcher (no network)
uv run python -m evaluation e2 --project <id> --process <id>
uv run python -m evaluation e3 ...
"""

import argparse
import asyncio

from app.core.config import REPO_ROOT, get_settings
from app.diff.matcher import MatchSettings
from app.diff.similarity import EmbeddingScorer, ExactScorer, JaroWinklerScorer, NameScorer
from app.embedding.fastembed_embedder import FastEmbedEmbedder
from app.graphstore.driver import Neo4jGraphStore
from app.llm.registry import LLMRegistry
from evaluation import e1, e2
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


async def run_e2(project_id: str, process_id: str, with_model: bool) -> None:
    settings = get_settings()
    graph = Neo4jGraphStore.from_settings(settings)
    embedder = FastEmbedEmbedder(settings.code_embedding_model, cache_dir=settings.model_cache_dir)
    llm = LLMRegistry(settings).get("fast") if with_model else None
    truth = e2.Truth.load(REPO_ROOT / "eval" / "ground_truth" / "simple-erp-p2p.json")
    try:
        result = await e2.run(graph, embedder, llm, project_id, process_id, truth)
    finally:
        await graph.close()
    rows = [
        [condition, layer, s["precision"], s["recall"], s["f1"]]
        for condition, layers in result["scores"].items()
        for layer, s in layers.items()
    ]
    table = markdown_table(["Condition", "Layer", "Precision", "Recall", "F1"], rows)
    kinds = sorted({k for counts in result["wrong_picks"].values() for k in counts})
    table += "\n\nPredictions outside the ground truth, by kind:\n\n" + markdown_table(
        ["Condition", *kinds],
        [[c, *(counts.get(k, 0) for k in kinds)] for c, counts in result["wrong_picks"].items()],
    )
    path = save("e2", result, table)
    print(table)
    print(f"\nWritten to {path}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m evaluation")
    sub = parser.add_subparsers(dest="experiment", required=True)
    sub.add_parser("e1", help="change detection and activity matching")
    e2_args = sub.add_parser("e2", help="Agent Mapper accuracy against the ground truth")
    e2_args.add_argument("--project", required=True, help="project id in the app")
    e2_args.add_argument("--process", required=True, help="process id of Simple-ERP's P2P")
    e2_args.add_argument(
        "--with-model", action="store_true", help="also run the full agent (calls the model)"
    )
    args = parser.parse_args()
    if args.experiment == "e1":
        run_e1()
    elif args.experiment == "e2":
        asyncio.run(run_e2(args.project, args.process, args.with_model))


if __name__ == "__main__":
    main()
