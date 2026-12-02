"""Menulis BPMN studi kasus τ dan kunci jawabannya (docs/plans/m17-tau-case-study.md).

    python3 buat.py

Baseline-nya L2 "Permintaan cuti" Simple-Cuti apa adanya, tanpa τ. Keempat draft menambah task
yang sama, "Tandai di kalender tim", di cabang Disetujui. Yang berbeda hanya cara task itu
digabung dengan "Catat cuti disetujui": blok AND, blok OR, blok AND ditambah blok OR di cabang
Ditolak, atau berurutan tanpa gateway. Kunci ditulis tangan dari makna BPMN
(docs/metode-invisible-non-prime.md bagian 4.1, 5 dan 6), bukan dari keluaran planner.

Model dan tata letak diagram dipinjam dari studi kasus stack, jadi baseline keduanya sama persis.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from dataclasses import dataclass, replace
from pathlib import Path

HERE = Path(__file__).parent
_spec = importlib.util.spec_from_file_location("studi_kasus_stack", HERE.parent / "studi-kasus-stack" / "buat.py")
assert _spec and _spec.loader
sk = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = sk  # dataclass membaca modulnya dari sini
_spec.loader.exec_module(sk)

A, S = sk.A, sk.S
Flow, Model = sk.Flow, sk.Model
ASLI_MODEL = sk.ASLI_MODEL

BASELINE = "baseline/l2-permintaan-cuti.bpmn"
DRAFT = "l2-permintaan-cuti.bpmn"
SETUJU = ("GW-LV-SETUJU-SPLIT", "GW-LV-SETUJU-JOIN")
TOLAK = ("GW-LV-TOLAK-SPLIT", "GW-LV-TOLAK-JOIN")

KALENDER = sk.task("LV-019", "Tandai di kalender tim", S, "serviceTask")
SARAN = sk.task("LV-020", "Kirim saran tanggal lain", A)
NOTE_KALENDER = sk.NOTE_KALENDER
NOTE_KALENDER_PILIHAN = (
    "Hanya kalau karyawan mengizinkan cutinya tampil di kalender tim. Pilihan ini diisi saat "
    "mengajukan cuti."
)
NOTE_SARAN = "Opsional. Atasan boleh menyarankan tanggal lain yang lebih longgar untuk tim."


# --- draft ------------------------------------------------------------------------------------


def blok_setuju(kind: str, labels: dict[str, tuple[str, str]], note: str) -> Model:
    """Cabang Disetujui menjadi blok `kind` berisi "Catat cuti disetujui" dan "Tandai di kalender
    tim", langsung di belakang "Cuti disetujui?" dan langsung sebelum merge."""
    flows = tuple(
        replace(f, target=SETUJU[0]) if f.id == "FLOW-LV-004" else f
        for f in ASLI_MODEL.flows
        if f.id != "FLOW-LV-006"
    )
    model = replace(ASLI_MODEL, flows=flows, notes=ASLI_MODEL.notes + (("LV-019", note),))
    return sk.plus(
        model,
        (sk.gateway(SETUJU[0], kind, S), KALENDER, sk.gateway(SETUJU[1], kind, S)),
        (
            Flow(SETUJU[0], "LV-003", *labels.get("LV-003", ("", ""))),
            Flow(SETUJU[0], "LV-019", *labels.get("LV-019", ("", ""))),
            Flow("LV-003", SETUJU[1]),
            Flow("LV-019", SETUJU[1]),
            Flow(SETUJU[1], "GW-LV-MERGE"),
        ),
    )


def blok_tolak(model: Model) -> Model:
    """Cabang Ditolak menjadi blok OR: penolakan selalu dicatat, saran tanggal hanya kalau ada."""
    flows = tuple(
        replace(f, target=TOLAK[0]) if f.id == "FLOW-LV-005" else f
        for f in model.flows
        if f.id != "FLOW-LV-007"
    )
    model = replace(model, flows=flows, notes=model.notes + (("LV-020", NOTE_SARAN),))
    return sk.plus(
        model,
        (sk.gateway(TOLAK[0], "inclusiveGateway", S), SARAN, sk.gateway(TOLAK[1], "inclusiveGateway", S)),
        (
            Flow(TOLAK[0], "LV-004", "Selalu", "true"),
            Flow(TOLAK[0], "LV-020", "Ada tanggal lain", "ada_saran_tanggal"),
            Flow("LV-004", TOLAK[1]),
            Flow("LV-020", TOLAK[1]),
            Flow(TOLAK[1], "GW-LV-MERGE"),
        ),
    )


XOR_AND = blok_setuju("parallelGateway", {}, NOTE_KALENDER)
XOR_OR = blok_setuju(
    "inclusiveGateway",
    {"LV-003": ("Selalu", "true"), "LV-019": ("Karyawan mengizinkan", "tampil_di_kalender")},
    NOTE_KALENDER_PILIHAN,
)
AND_OR = blok_tolak(XOR_AND)
KONTROL = replace(
    sk.inserted(ASLI_MODEL, "LV-003", "GW-LV-MERGE", KALENDER),
    notes=ASLI_MODEL.notes + (("LV-019", NOTE_KALENDER),),
)


# --- kunci ------------------------------------------------------------------------------------

# Butir checklist yang harus didapat stack baru, per jenis (backend/app/rules/impact_templates.py,
# mengikuti bagian 6). Blok yang semua cabangnya dikerjakan sistem (task sistem atau call activity)
# memakai varian sistem: kode yang menjalankan blok itu sendiri yang menyinkronkannya.
CHECKLIST = {
    "XOR-AND.system": ["state.sync_all", "usecase.guard", "usecase.run_all", "test.branches"],
    "XOR-OR.system": ["state.sync_chosen", "usecase.choose", "test.combinations"],
    "AND-OR": [
        "state.sync_all", "usecase.guard", "usecase.complete_each", "api.parallel", "ui.progress",
        "test.branches", "state.sync_chosen", "usecase.choose", "api.choice", "ui.choice",
        "test.combinations", "state.which_block", "test.blocks",
    ],
}


@dataclass(frozen=True)
class Draft:
    id: str
    judul: str
    model: Model
    tau: list[dict]
    stack: list[dict]  # stack yang ada di draft: jenis, XOR luar, blok, cabang per blok
    perubahan: list[dict]  # perubahan stack terhadap baseline
    arti: str


def stack_baru(jenis: str, varian: str) -> dict:
    return {"jenis": "STACK_FORMED", "gateway": "GW-LV-DECISION", "stack": jenis,
            "checklist": CHECKLIST[varian]}


DRAFTS = (
    Draft(
        "1-xor-and",
        "Cuti disetujui dicatat dan ditandai di kalender tim, selalu keduanya",
        XOR_AND,
        sk.stack("XOR-AND", "GW-LV-DECISION", "GW-LV-MERGE", SETUJU),
        [{"jenis": "XOR-AND", "xor": "GW-LV-DECISION",
          "cabang": {"parallel": ["LV-003", "LV-019"]}}],
        [stack_baru("XOR-AND", "XOR-AND.system")],
        "Cuti yang disetujui baru dianggap selesai kalau sudah dicatat dan sudah ditandai di "
        "kalender. Kode harus menyimpan keduanya bersama, tidak boleh salah satu saja.",
    ),
    Draft(
        "2-xor-or",
        "Cuti disetujui selalu dicatat; ditandai di kalender hanya kalau karyawan mengizinkan",
        XOR_OR,
        sk.stack("XOR-OR", "GW-LV-DECISION", "GW-LV-MERGE", SETUJU),
        [{"jenis": "XOR-OR", "xor": "GW-LV-DECISION",
          "cabang": {"chosen": ["LV-003", "LV-019"]}}],
        [stack_baru("XOR-OR", "XOR-OR.system")],
        "Task dan alurnya sama dengan draft 1, hanya gateway-nya OR. Kode harus mencatat cabang "
        "mana yang dipilih, lalu menunggu cabang itu saja.",
    ),
    Draft(
        "3-and-or",
        "Draft 1, ditambah: penolakan selalu dicatat, atasan boleh menyarankan tanggal lain",
        AND_OR,
        sk.stack("AND-OR", "GW-LV-DECISION", "GW-LV-MERGE", SETUJU, TOLAK),
        [{"jenis": "AND-OR", "xor": "GW-LV-DECISION",
          "cabang": {"parallel": ["LV-003", "LV-019"], "chosen": ["LV-004", "LV-020"]}}],
        [stack_baru("AND-OR", "AND-OR")],
        "Satu keputusan, dua blok: disetujui menunggu semua cabang, ditolak hanya cabang yang "
        "dipilih. Kode juga harus tahu sebuah permintaan sedang di blok yang mana.",
    ),
    Draft(
        "4-kontrol",
        "Kontrol: dicatat lalu ditandai di kalender, berurutan, tanpa gateway",
        KONTROL,
        [],
        [],
        [],
        "Task-nya sama dengan draft 1, tapi tidak ada blok di belakang keputusan, jadi tidak ada "
        "τ. Planner tidak boleh melaporkan perubahan stack.",
    ),
)


def main() -> None:
    (HERE / "baseline").mkdir(exist_ok=True)
    # L2 Simple-Cuti apa adanya, termasuk tata letaknya, supaya sama dengan file di repo-nya.
    (HERE / BASELINE).write_bytes((sk.HERE / sk.ASLI).read_bytes())
    drafts = []
    for d in DRAFTS:
        (HERE / d.id).mkdir(exist_ok=True)
        (HERE / d.id / DRAFT).write_text(sk.bpmn(d.model, spread_notes=True), encoding="utf-8")
        drafts.append({"id": d.id, "judul": d.judul, "draft": f"{d.id}/{DRAFT}", "arti": d.arti,
                       "tau": d.tau, "stack": d.stack, "perubahan": d.perubahan})
    kunci = {
        "proses": sk.PROCESS,
        "baseline": BASELINE,
        "catatan": "Ditulis tangan dari makna BPMN (docs/metode-invisible-non-prime.md bagian 4.1, "
        "5 dan 6), bukan dari keluaran planner. Setiap draft dibandingkan dengan baseline. Tanpa "
        "penanganan τ (ablation) tidak satu pun draft punya perubahan stack.",
        "drafts": drafts,
    }
    (HERE / "kunci.json").write_text(json.dumps(kunci, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"baseline, {len(DRAFTS)} draft dan kunci.json ditulis di {HERE}")


if __name__ == "__main__":
    main()
