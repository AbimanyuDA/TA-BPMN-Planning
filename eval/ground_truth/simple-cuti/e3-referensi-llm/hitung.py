"""Menghitung skor tiap evaluasi di folder ini, lalu menulis hasil.json dan 03-pencocokan.md.

    python3 hitung.py                      # semua evaluasi (setiap subfolder yang punya kunci.json)
    python3 hitung.py kelola-jatah-cuti    # satu evaluasi

Rumusnya sama dengan backend (app/reports/llm_reference.py), yang dipakai halaman evaluasi.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
CORRECT = {"sesuai", "wajar"}
LAYERS = ("db", "state", "usecase", "api", "ui", "style", "test")


def pct(part: float, whole: float) -> float:
    return round(100 * part / whole, 1) if whole else 0.0


def f1(precision: float, recall: float) -> float:
    """From the unrounded ratios (0 to 1), so rounding happens once, at the end."""
    return round(100 * 2 * precision * recall / (precision + recall), 1) if precision + recall else 0.0


def recall(points: list[dict], scores: dict[str, float]) -> dict:
    n = len(points)
    lenient = sum(scores[p["id"]] for p in points)
    covered = sum(1 for p in points if scores[p["id"]] == 1)
    return {
        "poin": n,
        "tercakup": covered,
        "sebagian": sum(1 for p in points if scores[p["id"]] == 0.5),
        "terlewat": sum(1 for p in points if scores[p["id"]] == 0),
        "recall_longgar": pct(lenient, n),
        "recall_ketat": pct(covered, n),
    }


def precision(steps: list[dict]) -> dict:
    good = sum(1 for s in steps if s["kelas"] in CORRECT)
    return {"langkah": len(steps), "benar": good, "fp": len(steps) - good, "precision": pct(good, len(steps))}


def scores_of(r: dict, p: dict) -> dict:
    prec = p["benar"] / p["langkah"] if p["langkah"] else 0.0
    lenient = (r["tercakup"] + r["sebagian"] / 2) / r["poin"] if r["poin"] else 0.0
    strict = r["tercakup"] / r["poin"] if r["poin"] else 0.0
    return {**r, **p, "f1_longgar": f1(prec, lenient), "f1_ketat": f1(prec, strict)}


def evaluate(folder: Path) -> dict:
    key = json.loads((folder / "kunci.json").read_text())
    match = json.loads((folder / "pencocokan.json").read_text())
    scores = {m["poin"]: m["nilai"] for m in match["cakupan"]}
    ids = [p["id"] for s in key["skenario"] for p in s["poin"]]
    missing = sorted(set(ids) - set(scores))
    if missing:
        raise SystemExit(f"{folder.name}: pencocokan.json belum menilai {missing}")

    result: dict = {"per_skenario": {}}
    every = [p for s in key["skenario"] for p in s["poin"]]
    for s in key["skenario"]:
        steps = [st for st in match["ketepatan"] if st["plan"] == s["id"]]
        result["per_skenario"][s["id"]] = {
            "proses": s["proses"],
            "semua": scores_of(recall(s["poin"], scores), precision(steps)),
            "inti": recall([p for p in s["poin"] if p["jenis"] == "inti"], scores),
        }
    result["total"] = {
        "semua": scores_of(recall(every, scores), precision(match["ketepatan"])),
        "inti": recall([p for p in every if p["jenis"] == "inti"], scores),
    }
    result["per_layer"] = {
        layer: recall([p for p in every if p["layer"] == layer], scores)
        for layer in LAYERS
        if any(p["layer"] == layer for p in every)
    }
    (folder / "hasil.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    write_markdown(folder, key, match, scores, result)
    return result


def write_markdown(folder: Path, key: dict, match: dict, scores: dict[str, float], result: dict) -> None:
    notes = {m["poin"]: m for m in match["cakupan"]}
    mark = {1: "✅ 1", 0.5: "◐ 0,5", 0: "❌ 0"}
    total = result["total"]["semua"]
    out = [
        "# Pencocokan plan dengan kunci jawaban",
        "",
        f"Penilai: {match['penilai']}.",
        "",
        "Nilai: 1 = tercakup (maksud sama walau nama/file/cara beda), 0,5 = sebagian (bagian penting",
        "terlewat), 0 = terlewat. Recall longgar menghitung 0,5; recall ketat hanya yang bernilai 1.",
        "Precision = langkah plan yang sesuai atau wajar ÷ semua langkah. F1 = 2·P·R / (P + R).",
        "",
        f"**Total:** recall {total['recall_longgar']}% (longgar) / {total['recall_ketat']}% (ketat), "
        f"precision {total['precision']}%, F1 {total['f1_longgar']}% / {total['f1_ketat']}%.",
        "",
    ]
    for s in key["skenario"]:
        sid = s["id"]
        plan = match["plan"][sid]
        r = result["per_skenario"][sid]["semua"]
        out += [
            f"## Skenario {sid}: {s['proses']}",
            "",
            f"Plan `{plan['id']}` versi {plan['versi']}, {plan['langkah']} langkah. "
            f"Recall {r['recall_longgar']}% / {r['recall_ketat']}%, precision {r['precision']}%, "
            f"F1 {r['f1_longgar']}% / {r['f1_ketat']}%.",
            "",
            "| # | Layer | Jenis | Poin kunci | Nilai | Langkah plan | Catatan |",
            "|---|---|---|---|---|---|---|",
        ]
        for p in s["poin"]:
            m = notes[p["id"]]
            steps = ", ".join(m["langkah"]) or "–"
            out.append(
                f"| {p['id']} | {p['layer']} | {p['jenis']} | {p['poin']} | {mark[scores[p['id']]]} | {steps} | {m['catatan']} |"
            )
        out.append("")
    out += ["## Recall per layer", "", "| Layer | Poin | Tercakup | Sebagian | Terlewat | Recall longgar | Recall ketat |", "|---|---|---|---|---|---|---|"]
    for layer, r in result["per_layer"].items():
        out.append(
            f"| {layer} | {r['poin']} | {r['tercakup']} | {r['sebagian']} | {r['terlewat']} | {r['recall_longgar']}% | {r['recall_ketat']}% |"
        )
    out += ["", "## Precision: penilaian langkah plan", "", "| Plan | Langkah | Kelas | Poin kunci | Catatan |", "|---|---|---|---|---|"]
    for st in match["ketepatan"]:
        out.append(f"| {st['plan']} | {st['langkah']} | {st['kelas']} | {', '.join(st['poin']) or '–'} | {st.get('catatan', '')} |")
    (folder / "03-pencocokan.md").write_text("\n".join(out) + "\n")


def main() -> None:
    names = sys.argv[1:] or sorted(p.name for p in HERE.iterdir() if (p / "kunci.json").is_file())
    for name in names:
        total = evaluate(HERE / name)["total"]["semua"]
        print(
            f"{name}: recall {total['recall_longgar']}% / {total['recall_ketat']}%, "
            f"precision {total['precision']}%, F1 {total['f1_longgar']}% / {total['f1_ketat']}%"
        )


if __name__ == "__main__":
    main()
