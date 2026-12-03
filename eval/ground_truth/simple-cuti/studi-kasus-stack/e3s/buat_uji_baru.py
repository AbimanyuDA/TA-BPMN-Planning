"""Menulis BPMN dua skenario E3-S yang tidak dipakai saat merevisi aturan dampak
(docs/plans/m22-checklist-leaks.md).

    python3 buat_uji_baru.py

Keduanya berangkat dari L2 Simple-Cuti asli, sama seperti skenario 12 sampai 14. Drafnya
disimpan di folder skenarionya sendiri, bukan di kunci studi kasus stack, supaya E1-S dan E2-S
tetap memakai 16 model yang sama.
"""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))

from buat import (  # noqa: E402
    ASLI_MODEL,
    DRAFT,
    A,
    Flow,
    K,
    S,
    bpmn,
    gateway,
    plus,
    task,
)

NOTE_SERAH_TERIMA = (
    "Rencana serah terima menyebut siapa yang menggantikan dan pekerjaan apa yang diserahkan. "
    "Cuti baru final setelah rencana ini diisi."
)
NOTE_PENGGANTI_ATAU_CATATAN = (
    "Saat menyetujui, atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya. "
    "Paling tidak salah satu."
)
NOTE_PENGGANTI = "Pengganti adalah karyawan lain, bukan pemohon."

SERAH = ("GW-LV-SERAH-SPLIT", "GW-LV-SERAH-JOIN")
PILIH = ("GW-LV-PILIH-SPLIT", "GW-LV-PILIH-JOIN")


def _tanpa_flow(*ids: str) -> tuple[Flow, ...]:
    return tuple(f for f in ASLI_MODEL.flows if f.id not in ids)


# Disetujui -> AND(Catat cuti disetujui, Isi rencana serah terima) -> XOR merge.
SERAH_TERIMA = plus(
    replace(
        ASLI_MODEL,
        flows=tuple(
            replace(f, target=SERAH[0]) if f.id == "FLOW-LV-004" else f
            for f in _tanpa_flow("FLOW-LV-006")
        ),
        notes=ASLI_MODEL.notes + (("LV-020", NOTE_SERAH_TERIMA),),
    ),
    (
        gateway(SERAH[0], "parallelGateway", S),
        task("LV-020", "Isi rencana serah terima", K),
        gateway(SERAH[1], "parallelGateway", S),
    ),
    (
        Flow(SERAH[0], "LV-003"),
        Flow(SERAH[0], "LV-020"),
        Flow("LV-003", SERAH[1]),
        Flow("LV-020", SERAH[1]),
        Flow(SERAH[1], "GW-LV-MERGE"),
    ),
)

# Disetujui -> OR(Tunjuk pengganti tugas, Tulis catatan untuk tim) -> Catat cuti disetujui.
PENGGANTI_ATAU_CATATAN = plus(
    replace(
        ASLI_MODEL,
        flows=tuple(
            replace(f, target=PILIH[0]) if f.id == "FLOW-LV-004" else f for f in ASLI_MODEL.flows
        ),
        notes=ASLI_MODEL.notes
        + (("LV-021", NOTE_PENGGANTI), (PILIH[0], NOTE_PENGGANTI_ATAU_CATATAN)),
    ),
    (
        gateway(PILIH[0], "inclusiveGateway", A),
        task("LV-021", "Tunjuk pengganti tugas", A),
        task("LV-022", "Tulis catatan untuk tim", A),
        gateway(PILIH[1], "inclusiveGateway", A),
    ),
    (
        Flow(PILIH[0], "LV-021", condition="ada_pengganti"),
        Flow(PILIH[0], "LV-022", condition="ada_catatan_tim"),
        Flow("LV-021", PILIH[1]),
        Flow("LV-022", PILIH[1]),
        Flow(PILIH[1], "LV-003"),
    ),
)

SKENARIO = {
    "15-e3s-serah-terima": SERAH_TERIMA,
    "16-e3s-pengganti-atau-catatan": PENGGANTI_ATAU_CATATAN,
}


def main() -> None:
    for folder, model in SKENARIO.items():
        (HERE / folder).mkdir(exist_ok=True)
        (HERE / folder / DRAFT).write_text(bpmn(model), encoding="utf-8")
    print(f"{len(SKENARIO)} BPMN ditulis di {HERE}")


if __name__ == "__main__":
    main()
