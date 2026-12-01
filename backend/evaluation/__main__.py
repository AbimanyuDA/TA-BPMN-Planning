"""Runs the thesis experiments and writes their results to eval/results/.

uv run python -m evaluation e1            # diff and matcher (no network)
uv run python -m evaluation e2 --project <id> --process <id>
uv run python -m evaluation e3 ...
uv run python -m evaluation e1s           # stack labels on the case study, full vs ablation
uv run python -m evaluation e2s           # stack changes on the case study, full vs ablation
uv run python -m evaluation e3s --process <id>   # plans per stack scenario, full vs ablation
uv run python -m evaluation e3s-judge     # judge every new E3-S plan (calls the reviewer model)
uv run python -m evaluation e3s-score     # E3-S scores from the stored judgements (no network)
"""

import argparse
import asyncio
from pathlib import Path

from app.core.config import REPO_ROOT, get_settings
from app.diff.matcher import MatchSettings
from app.diff.similarity import EmbeddingScorer, ExactScorer, JaroWinklerScorer, NameScorer
from app.embedding.fastembed_embedder import FastEmbedEmbedder
from app.graphstore.driver import Neo4jGraphStore
from app.llm.registry import LLMRegistry
from evaluation import e1, e2, e3, e3s, e3s_judge, stacks, wiring
from evaluation.report import markdown_table, save


def run_e1() -> None:
    settings = get_settings()
    sbert = FastEmbedEmbedder(settings.embedding_model, cache_dir=settings.model_cache_dir)
    scorers: dict[str, NameScorer | None] = {
        "exact": ExactScorer(),
        "jaro-winkler": JaroWinklerScorer(),
        "sbert": EmbeddingScorer(sbert),
    }
    result = e1.run(
        scorers,
        MatchSettings(
            settings.match_threshold, settings.match_ambiguous_from, settings.stack_handling
        ),
    )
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


E3_TRUTH = REPO_ROOT / "eval" / "ground_truth" / "e3-scenarios.json"


async def run_e3(process_id: str, variants: list[str], repeats: int) -> None:
    settings = get_settings()
    graph = Neo4jGraphStore.from_settings(settings)
    try:
        result = await e3.run(
            wiring.build(settings, graph),
            process_id,
            e3.load_truth(E3_TRUTH),
            [v for v in e3.VARIANTS if v in variants],
            repeats,
        )
    finally:
        await graph.close()
    if not result["runs"]:
        print(f"No scenario in {E3_TRUTH} has expected files yet; record them with e3-truth.")
        return

    def cell(s: dict[str, float | None]) -> str:
        return "-" if s["mean"] is None else f"{s['mean']:.3f} ± {s['sd']:.3f}"

    table = markdown_table(
        [
            "Variant",
            "Runs",
            "File P",
            "File R",
            "File F1",
            "Hallucination",
            "Missing items",
            "Tokens",
            "Seconds",
        ],
        [
            [
                r["variant"],
                r["runs"],
                cell(r["file_precision"]),
                cell(r["file_recall"]),
                cell(r["file_f1"]),
                cell(r["hallucination_rate"]),
                cell(r["missing_items"]),
                cell(r["tokens"]),
                cell(r["seconds"]),
            ]
            for r in result["summary"]
        ],
    )
    path = save("e3", result, table)
    print(table)
    print(f"\nWritten to {path}")


def _prf(s: dict[str, float | int | None]) -> list[object]:
    return [s["precision"], s["recall"], s["f1"]]


def run_e1s() -> None:
    result = stacks.run_e1s(stacks.load())
    levels = {"tau": "τ found", "label": "Kind and side", "partner": "Partner"}
    table = markdown_table(
        ["Mode", "Level", "Precision", "Recall", "F1"],
        [
            [mode, name, *_prf(result["summary"][mode][level])]
            for mode in stacks.MODES
            for level, name in levels.items()
        ],
    )
    table += f"\n\n{result['models']} models. Kind and side, per stack:\n\n" + markdown_table(
        ["Mode", "Stack", "Precision", "Recall", "F1"],
        [
            [mode, kind, *_prf(result["per_stack"][mode][kind])]
            for mode in stacks.MODES
            for kind in stacks.KINDS
        ],
    )
    path = save("e1s", result, table)
    print(table)
    print(f"\nWritten to {path}")


def run_e2s() -> None:
    result = stacks.run_e2s(stacks.load())
    table = markdown_table(
        ["Mode", "Precision", "Recall", "F1"],
        [[mode, *_prf(result["summary"][mode])] for mode in stacks.MODES],
    )
    for group, name in (("per_type", "change type"), ("per_stack", "stack")):
        table += f"\n\nPer {name}:\n\n" + markdown_table(
            ["Mode", name.capitalize(), "Precision", "Recall", "F1"],
            [
                [mode, key, *_prf(score)]
                for mode in stacks.MODES
                for key, score in result[group][mode].items()
            ],
        )
    table += "\n\nWhat the ablation reports instead, per scenario:\n\n" + markdown_table(
        ["Scenario", "Expected", "Full found", "Generic reports"],
        [
            [
                s["id"],
                len(s["expected"]),
                len(s["full"]["found"]),
                ", ".join(f"{t} ({n})" for t, n in sorted(s["generic_reports"].items())) or "-",
            ]
            for s in result["scenarios"]
        ],
    )
    path = save("e2s", result, table)
    print(table)
    print(f"\nWritten to {path}")


async def run_e3s(process_id: str, scenarios: list[str], modes: list[str], repeats: int) -> None:
    settings = get_settings()
    graph = Neo4jGraphStore.from_settings(settings)
    try:
        rows = await e3s.run(settings, graph, process_id, scenarios, modes, repeats)  # type: ignore[arg-type]
    finally:
        await graph.close()
    print(f"{len(rows)} plans written under {e3s.ROOT}")


async def run_e3s_judge() -> None:
    written = await e3s_judge.judge(LLMRegistry(get_settings()).get("reviewer"))
    print(f"{len(written)} plans judged")


def _mean_sd(s: dict[str, float | None]) -> str:
    return "-" if s["mean"] is None else f"{s['mean']:.3f} ± {s['sd']:.3f}"


def run_e3s_score() -> None:
    result = e3s_judge.score()
    names = {
        "recall": "Recall",
        "recall_strict": "Recall (strict)",
        "precision": "Precision",
        "f1": "F1",
        "f1_strict": "F1 (strict)",
        "recall_stack": "Recall, stack points",
        "recall_core": "Recall, core points",
    }
    modes = list(result["per_mode"])
    table = markdown_table(
        ["Metric", *modes],
        [
            [name, *(_mean_sd(result["per_mode"][m][key]) for m in modes)]
            for key, name in names.items()
        ],
    )
    table += "\n\nRecall per layer:\n\n" + markdown_table(
        ["Layer", *modes],
        [
            [layer, *(_mean_sd(result["per_mode"][m]["recall_layer"][layer]) for m in modes)]
            for layer in e3s_judge.LAYERS
        ],
    )
    table += "\n\nPer scenario (F1, recall of stack points):\n\n" + markdown_table(
        ["Scenario", *(f"{m} F1" for m in modes), *(f"{m} stack R" for m in modes)],
        [
            [
                s,
                *(_mean_sd(by_mode[m]["f1"]) for m in modes),
                *(_mean_sd(by_mode[m]["recall_stack"]) for m in modes),
            ]
            for s, by_mode in result["per_scenario"].items()
        ],
    )
    path = save("e3s", result, table)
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
    e3_args = sub.add_parser("e3", help="plan quality against real implementations")
    e3_args.add_argument("--process", required=True, help="process id of Simple-ERP's P2P")
    e3_args.add_argument("--variants", nargs="+", default=list(e3.VARIANTS), choices=e3.VARIANTS)
    e3_args.add_argument("--repeats", type=int, default=3)
    sub.add_parser("e1s", help="stack labels on the case study, full vs ablation")
    sub.add_parser("e2s", help="stack changes on the case study, full vs ablation")
    e3s_args = sub.add_parser(
        "e3s", help="plans per stack scenario, full vs ablation (calls the model)"
    )
    e3s_args.add_argument(
        "--process", required=True, help="L2 process id in the stack evaluation project"
    )
    e3s_args.add_argument(
        "--scenarios", nargs="+", default=list(e3s.SCENARIOS), choices=e3s.SCENARIOS
    )
    e3s_args.add_argument("--modes", nargs="+", default=list(stacks.MODES), choices=stacks.MODES)
    e3s_args.add_argument("--repeats", type=int, default=3)
    sub.add_parser("e3s-judge", help="judge every new E3-S plan (calls the reviewer model)")
    sub.add_parser("e3s-score", help="E3-S scores from the stored judgements")
    truth_args = sub.add_parser("e3-truth", help="record a scenario's files from a git branch")
    truth_args.add_argument("--scenario", required=True)
    truth_args.add_argument("--repo", required=True, type=Path)
    truth_args.add_argument("--branch", required=True)
    truth_args.add_argument("--base", default="main")
    args = parser.parse_args()
    if args.experiment == "e3":
        asyncio.run(run_e3(args.process, args.variants, args.repeats))
    elif args.experiment == "e3-truth":
        files = e3.record_truth(E3_TRUTH, args.scenario, args.repo, args.branch, args.base)
        print(f"{args.scenario}: {len(files)} files recorded in {E3_TRUTH}")
    elif args.experiment == "e1":
        run_e1()
    elif args.experiment == "e3s":
        asyncio.run(run_e3s(args.process, args.scenarios, args.modes, args.repeats))
    elif args.experiment == "e3s-judge":
        asyncio.run(run_e3s_judge())
    elif args.experiment == "e3s-score":
        run_e3s_score()
    elif args.experiment == "e1s":
        run_e1s()
    elif args.experiment == "e2s":
        run_e2s()
    elif args.experiment == "e2":
        asyncio.run(run_e2(args.project, args.process, args.with_model))


if __name__ == "__main__":
    main()
