"""Menulis BPMN studi kasus stack dan kunci jawabannya (docs/plans/m13-stack-case-study.md).

    python3 buat.py

Satu model L2 "Permintaan cuti" yang berisi ketiga stack, dua belas skenario perubahan, dan
kunci.json. Kunci ditulis tangan dari makna BPMN, mengikuti bagian 4.1 dan 5
docs/metode-invisible-non-prime.md, bukan dari keluaran planner. Setiap BPMN ditulis lengkap
dengan tata letak diagram, jadi bisa dibuka di editor planner.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

HERE = Path(__file__).parent
PROCESS = "CUTI-L2-PERMINTAAN"
ASLI = "model/l2-permintaan-cuti-asli.bpmn"  # Simple-Cuti apa adanya, tanpa stack
MODEL = "model/l2-permintaan-cuti-stack.bpmn"
DRAFT = "l2-permintaan-cuti.bpmn"

K, A, H, S = "LANE-LV-EMPLOYEE", "LANE-LV-MANAGER", "LANE-LV-HR", "LANE-LV-SYSTEM"
LANES = ((K, "Karyawan"), (A, "Atasan"), (H, "HRD"), (S, "Sistem"))


# --- model ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Node:
    id: str
    kind: str
    name: str
    lane: str
    called: str = ""
    row: int | None = None  # baris di lane; kosong = baris kosong berikutnya di kolomnya


@dataclass(frozen=True)
class Flow:
    source: str
    target: str
    name: str = ""
    condition: str = ""
    id: str = ""
    default: bool = False

    @property
    def key(self) -> str:
        return self.id or f"FLOW-{self.source}-{self.target}"


@dataclass(frozen=True)
class Model:
    nodes: tuple[Node, ...]
    flows: tuple[Flow, ...]
    notes: tuple[tuple[str, str], ...]  # (id node, teks)


def task(node_id: str, name: str, lane: str, kind: str = "userTask") -> Node:
    return Node(node_id, kind, name, lane)


def gateway(node_id: str, kind: str, lane: str, name: str = "", row: int | None = None) -> Node:
    return Node(node_id, kind, name, lane, row=row)


def without(model: Model, *ids: str) -> Model:
    gone = set(ids)
    return Model(
        tuple(n for n in model.nodes if n.id not in gone),
        tuple(f for f in model.flows if f.source not in gone and f.target not in gone),
        tuple(n for n in model.notes if n[0] not in gone),
    )


def plus(model: Model, nodes: tuple[Node, ...], flows: tuple[Flow, ...]) -> Model:
    return replace(model, nodes=model.nodes + nodes, flows=model.flows + flows)


def retyped(model: Model, kind: str, ids: tuple[str, ...], labels: dict[str, tuple[str, str]]) -> Model:
    """Mengganti tipe gateway. `labels` memberi nama dan kondisi baru untuk flow keluar dari
    gateway itu, per target; flow paralel tidak berkondisi."""
    nodes = tuple(replace(n, kind=kind) if n.id in ids else n for n in model.nodes)
    flows = tuple(
        replace(f, name=labels.get(f.target, ("", ""))[0], condition=labels.get(f.target, ("", ""))[1])
        if f.source in ids
        else f
        for f in model.flows
    )
    return replace(model, nodes=nodes, flows=flows)


def renamed(model: Model, node_id: str, name: str) -> Model:
    return replace(model, nodes=tuple(replace(n, name=name) if n.id == node_id else n for n in model.nodes))


def inserted(model: Model, source: str, target: str, node: Node) -> Model:
    """Menyisipkan `node` di flow source -> target; nama, kondisi dan default flow itu tetap di
    potongan pertama."""
    flows: list[Flow] = []
    for f in model.flows:
        if (f.source, f.target) == (source, target):
            flows += [replace(f, target=node.id), Flow(node.id, target)]
        else:
            flows.append(f)
    return Model(model.nodes + (node,), tuple(flows), model.notes)


# --- model studi kasus ------------------------------------------------------------------------

NOTES_ASLI = (
    ("LV-001", "Tanggal selesai tidak boleh sebelum tanggal mulai. Paling lama 30 hari dalam satu "
     "pengajuan, kedua ujung dihitung. Alasan wajib diisi."),
    ("LV-002", "Atasan tidak boleh meninjau permintaannya sendiri."),
    ("LV-003", "Keputusan hanya tersimpan kalau permintaan masih Menunggu; kalau atasan lain sudah "
     "memutuskan, ditolak."),
    ("LV-004", "Penolakan wajib disertai catatan untuk karyawan."),
    ("LV-007", "Daftar 'Permintaan saya' menampilkan status dan catatan atasan."),
)

ASLI_MODEL = Model(
    nodes=(
        Node("LV-START", "startEvent", "Kebutuhan cuti muncul", K),
        Node("LV-001", "callActivity", "Ajukan permintaan cuti", K, "CUTI-L3-AJUKAN"),
        Node("LV-002", "userTask", "Tinjau permintaan cuti", A),
        gateway("GW-LV-DECISION", "exclusiveGateway", A, "Cuti disetujui?"),
        Node("LV-003", "callActivity", "Catat cuti disetujui", S, "CUTI-L3-SETUJUI"),
        Node("LV-004", "callActivity", "Catat penolakan cuti", S, "CUTI-L3-TOLAK"),
        gateway("GW-LV-MERGE", "exclusiveGateway", S),
        Node("LV-007", "userTask", "Lihat keputusan cuti", K),
        Node("LV-END", "endEvent", "Pengajuan cuti selesai", K),
    ),
    flows=(
        Flow("LV-START", "LV-001", id="FLOW-LV-001"),
        Flow("LV-001", "LV-002", id="FLOW-LV-002"),
        Flow("LV-002", "GW-LV-DECISION", id="FLOW-LV-003"),
        Flow("GW-LV-DECISION", "LV-003", "Disetujui", 'keputusan == "setujui"', "FLOW-LV-004"),
        Flow("GW-LV-DECISION", "LV-004", "Ditolak", id="FLOW-LV-005", default=True),
        Flow("LV-003", "GW-LV-MERGE", id="FLOW-LV-006"),
        Flow("LV-004", "GW-LV-MERGE", id="FLOW-LV-007"),
        Flow("GW-LV-MERGE", "LV-007", id="FLOW-LV-008"),
        Flow("LV-007", "LV-END", id="FLOW-LV-012"),
    ),
    notes=NOTES_ASLI,
)

NOTE_KALENDER = "Kalender tim menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan."
NOTE_JADWAL = "Menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama. Tidak menolak pengajuan."
NOTE_HRD = "Dilakukan oleh pengguna berperan HRD."
NOTE_PENGGANTI = "Pengganti adalah karyawan lain, bukan pemohon."

STUDI_KASUS = Model(
    nodes=(
        Node("LV-START", "startEvent", "Kebutuhan cuti muncul", K),
        Node("LV-001", "callActivity", "Ajukan permintaan cuti", K, "CUTI-L3-AJUKAN"),
        # XOR-OR: cuti khusus butuh satu atau lebih dokumen.
        gateway("GW-LV-JENIS", "exclusiveGateway", K, "Jenis cuti?"),
        task("LV-010", "Periksa sisa cuti tahunan", S, "serviceTask"),
        gateway("GW-LV-DOK-SPLIT", "inclusiveGateway", K),
        task("LV-011", "Unggah surat dokter", K),
        task("LV-012", "Unggah surat keterangan", K),
        task("LV-013", "Unggah undangan acara", K),
        gateway("GW-LV-DOK-JOIN", "inclusiveGateway", K),
        gateway("GW-LV-JENIS-MERGE", "exclusiveGateway", K),
        task("LV-014", "Hitung lama cuti", S, "serviceTask"),
        # AND-OR: cuti panjang wajib dua-duanya, cuti singkat salah satu atau keduanya.
        gateway("GW-LV-LAMA", "exclusiveGateway", S, "Lebih dari 5 hari?"),
        gateway("GW-LV-PANJANG-SPLIT", "parallelGateway", H),
        task("LV-015", "Verifikasi oleh HRD", H),
        task("LV-016", "Tunjuk pengganti tugas", A),
        gateway("GW-LV-PANJANG-JOIN", "parallelGateway", H),
        gateway("GW-LV-SINGKAT-SPLIT", "inclusiveGateway", K),
        task("LV-017", "Kabari rekan satu tim", K),
        task("LV-018", "Titipkan pekerjaan ke rekan", K),
        gateway("GW-LV-SINGKAT-JOIN", "inclusiveGateway", K),
        gateway("GW-LV-LAMA-MERGE", "exclusiveGateway", S),
        Node("LV-002", "userTask", "Tinjau permintaan cuti", A),
        # XOR-AND: cuti yang disetujui dicatat dan ditandai di kalender tim, keduanya wajib.
        gateway("GW-LV-DECISION", "exclusiveGateway", A, "Cuti disetujui?"),
        gateway("GW-LV-SETUJU-SPLIT", "parallelGateway", S),
        Node("LV-003", "callActivity", "Catat cuti disetujui", S, "CUTI-L3-SETUJUI"),
        task("LV-019", "Tandai di kalender tim", S, "serviceTask"),
        gateway("GW-LV-SETUJU-JOIN", "parallelGateway", S),
        Node("LV-004", "callActivity", "Catat penolakan cuti", S, "CUTI-L3-TOLAK"),
        gateway("GW-LV-MERGE", "exclusiveGateway", S),
        Node("LV-007", "userTask", "Lihat keputusan cuti", K),
        Node("LV-END", "endEvent", "Pengajuan cuti selesai", K),
    ),
    flows=(
        Flow("LV-START", "LV-001", id="FLOW-LV-001"),
        Flow("LV-001", "GW-LV-JENIS", id="FLOW-LV-002"),
        Flow("GW-LV-JENIS", "LV-010", "Tahunan", default=True),
        Flow("GW-LV-JENIS", "GW-LV-DOK-SPLIT", "Khusus", 'jenis == "khusus"'),
        Flow("GW-LV-DOK-SPLIT", "LV-011", condition="lampiran_sakit"),
        Flow("GW-LV-DOK-SPLIT", "LV-012", condition="lampiran_urusan_resmi"),
        Flow("GW-LV-DOK-SPLIT", "LV-013", condition="lampiran_acara_keluarga"),
        Flow("LV-011", "GW-LV-DOK-JOIN"),
        Flow("LV-012", "GW-LV-DOK-JOIN"),
        Flow("LV-013", "GW-LV-DOK-JOIN"),
        Flow("LV-010", "GW-LV-JENIS-MERGE"),
        Flow("GW-LV-DOK-JOIN", "GW-LV-JENIS-MERGE"),
        Flow("GW-LV-JENIS-MERGE", "LV-014"),
        Flow("LV-014", "GW-LV-LAMA"),
        Flow("GW-LV-LAMA", "GW-LV-PANJANG-SPLIT", "Ya", "lama_cuti > 5"),
        Flow("GW-LV-LAMA", "GW-LV-SINGKAT-SPLIT", "Tidak", default=True),
        Flow("GW-LV-PANJANG-SPLIT", "LV-015"),
        Flow("GW-LV-PANJANG-SPLIT", "LV-016"),
        Flow("LV-015", "GW-LV-PANJANG-JOIN"),
        Flow("LV-016", "GW-LV-PANJANG-JOIN"),
        Flow("GW-LV-SINGKAT-SPLIT", "LV-017", condition="rekan_terdampak"),
        Flow("GW-LV-SINGKAT-SPLIT", "LV-018", condition="pekerjaan_berjalan"),
        Flow("LV-017", "GW-LV-SINGKAT-JOIN"),
        Flow("LV-018", "GW-LV-SINGKAT-JOIN"),
        Flow("GW-LV-PANJANG-JOIN", "GW-LV-LAMA-MERGE"),
        Flow("GW-LV-SINGKAT-JOIN", "GW-LV-LAMA-MERGE"),
        Flow("GW-LV-LAMA-MERGE", "LV-002"),
        Flow("LV-002", "GW-LV-DECISION", id="FLOW-LV-003"),
        Flow("GW-LV-DECISION", "GW-LV-SETUJU-SPLIT", "Disetujui", 'keputusan == "setujui"', "FLOW-LV-004"),
        Flow("GW-LV-DECISION", "LV-004", "Ditolak", id="FLOW-LV-005", default=True),
        Flow("GW-LV-SETUJU-SPLIT", "LV-003"),
        Flow("GW-LV-SETUJU-SPLIT", "LV-019"),
        Flow("LV-003", "GW-LV-SETUJU-JOIN"),
        Flow("LV-019", "GW-LV-SETUJU-JOIN"),
        Flow("GW-LV-SETUJU-JOIN", "GW-LV-MERGE"),
        Flow("LV-004", "GW-LV-MERGE", id="FLOW-LV-007"),
        Flow("GW-LV-MERGE", "LV-007", id="FLOW-LV-008"),
        Flow("LV-007", "LV-END", id="FLOW-LV-012"),
    ),
    notes=NOTES_ASLI
    + (
        ("LV-010", "Sisa cuti = jatah tahun tanggal mulai dikurangi cuti yang sudah disetujui dan "
         "yang masih menunggu di tahun itu. Hasilnya ditampilkan ke atasan saat meninjau."),
        ("LV-014", "Lama cuti dihitung dalam hari kerja, kedua ujung dihitung."),
    ),
)


# --- kunci: τ per model (bagian 4.1) ----------------------------------------------------------


def tau(dari: str, ke: str, jenis: str, sisi: str, pasangan: tuple[str, str] | None) -> dict:
    return {"dari": dari, "ke": ke, "jenis": jenis, "sisi": sisi,
            "pasangan": list(pasangan) if pasangan else None}


def stack(jenis: str, xor_split: str, xor_join: str, *blok: tuple[str, str]) -> list[dict]:
    """τ sebuah stack lengkap: per blok, satu τ sisi SPLIT (XOR ke gateway blok) dan satu τ sisi
    JOIN (penutup blok ke XOR join), saling berpasangan."""
    found: list[dict] = []
    for split, join in blok:
        found.append(tau(xor_split, split, jenis, "SPLIT", (join, xor_join)))
        found.append(tau(join, xor_join, jenis, "JOIN", (xor_split, split)))
    return found


DOK = ("GW-LV-DOK-SPLIT", "GW-LV-DOK-JOIN")
LAHIR = ("GW-LV-LAHIR-SPLIT", "GW-LV-LAHIR-JOIN")
PANJANG = ("GW-LV-PANJANG-SPLIT", "GW-LV-PANJANG-JOIN")
SINGKAT = ("GW-LV-SINGKAT-SPLIT", "GW-LV-SINGKAT-JOIN")
SETUJU = ("GW-LV-SETUJU-SPLIT", "GW-LV-SETUJU-JOIN")

JENIS_OR = stack("XOR-OR", "GW-LV-JENIS", "GW-LV-JENIS-MERGE", DOK)
LAMA_AND_OR = stack("AND-OR", "GW-LV-LAMA", "GW-LV-LAMA-MERGE", PANJANG, SINGKAT)
SETUJU_AND = stack("XOR-AND", "GW-LV-DECISION", "GW-LV-MERGE", SETUJU)
TAU_STUDI_KASUS = JENIS_OR + LAMA_AND_OR + SETUJU_AND


# --- skenario ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Skenario:
    id: str
    judul: str
    draft: Model
    tau: list[dict]
    perubahan: tuple[dict, ...]
    baseline: str = MODEL


def ubah(jenis: str, gateway_id: str, dari: str = "", ke: str = "") -> dict:
    found = {"jenis": jenis, "gateway": gateway_id}
    return {**found, "dari": dari, "ke": ke} if dari else found


B = STUDI_KASUS
SKENARIO = (
    Skenario(
        "00-simple-cuti-jadi-studi-kasus",
        "L2 Simple-Cuti diganti model studi kasus: ketiga stack terbentuk",
        B,
        TAU_STUDI_KASUS,
        (ubah("STACK_FORMED", "GW-LV-JENIS"), ubah("STACK_FORMED", "GW-LV-LAMA"),
         ubah("STACK_FORMED", "GW-LV-DECISION")),
        baseline=ASLI,
    ),
    Skenario(
        "01-dokumen-wajib-semua",
        "Cuti khusus wajib melampirkan ketiga dokumen (blok OR jadi AND)",
        retyped(B, "parallelGateway", DOK, {}),
        stack("XOR-AND", "GW-LV-JENIS", "GW-LV-JENIS-MERGE", DOK) + LAMA_AND_OR + SETUJU_AND,
        (ubah("STACK_TYPE_CHANGED", "GW-LV-JENIS", "XOR-OR", "XOR-AND"),),
    ),
    Skenario(
        "02-hapus-undangan-acara",
        'Cabang "Unggah undangan acara" dihapus dari blok dokumen',
        without(B, "LV-013"),
        TAU_STUDI_KASUS,
        (ubah("STACK_BRANCH_REMOVED", "GW-LV-JENIS"),),
    ),
    Skenario(
        "03-dokumen-jadi-satu-task",
        'Blok dokumen diganti satu task "Unggah dokumen pendukung"',
        plus(
            without(B, *DOK, "LV-011", "LV-012", "LV-013"),
            (task("LV-020", "Unggah dokumen pendukung", K),),
            (Flow("GW-LV-JENIS", "LV-020", "Khusus", 'jenis == "khusus"'),
             Flow("LV-020", "GW-LV-JENIS-MERGE")),
        ),
        LAMA_AND_OR + SETUJU_AND,
        (ubah("STACK_DISSOLVED", "GW-LV-JENIS"),),
    ),
    Skenario(
        "04-tambah-cuti-melahirkan",
        'Pilihan baru "Melahirkan" dengan blok paralel di samping blok dokumen (XOR-OR jadi AND-OR)',
        plus(
            B,
            # Sejajar dengan task-nya sendiri, di bawah blok dokumen.
            (gateway(LAHIR[0], "parallelGateway", K, row=3),
             task("LV-021", "Unggah surat dokter kandungan", K),
             task("LV-022", "Tentukan tanggal kembali kerja", K),
             gateway(LAHIR[1], "parallelGateway", K, row=3)),
            (Flow("GW-LV-JENIS", LAHIR[0], "Melahirkan", 'jenis == "melahirkan"'),
             Flow(LAHIR[0], "LV-021"), Flow(LAHIR[0], "LV-022"),
             Flow("LV-021", LAHIR[1]), Flow("LV-022", LAHIR[1]),
             Flow(LAHIR[1], "GW-LV-JENIS-MERGE")),
        ),
        stack("AND-OR", "GW-LV-JENIS", "GW-LV-JENIS-MERGE", DOK, LAHIR) + LAMA_AND_OR + SETUJU_AND,
        (ubah("STACK_COMBINED", "GW-LV-JENIS", "XOR-OR", "AND-OR"),),
    ),
    Skenario(
        "05-tambah-serah-terima",
        'Cuti panjang juga wajib "Serahkan rencana serah terima" (cabang baru di blok AND)',
        plus(
            B,
            (task("LV-023", "Serahkan rencana serah terima", K),),
            (Flow(PANJANG[0], "LV-023"), Flow("LV-023", PANJANG[1])),
        ),
        TAU_STUDI_KASUS,
        (ubah("STACK_BRANCH_ADDED", "GW-LV-LAMA"),),
    ),
    Skenario(
        "06-cuti-singkat-cukup-kabari",
        'Cuti singkat cukup "Kabari rekan satu tim" (blok OR hilang, AND-OR jadi XOR-AND)',
        plus(
            without(B, *SINGKAT, "LV-018"),
            (),
            (Flow("GW-LV-LAMA", "LV-017", "Tidak", default=True), Flow("LV-017", "GW-LV-LAMA-MERGE")),
        ),
        JENIS_OR + stack("XOR-AND", "GW-LV-LAMA", "GW-LV-LAMA-MERGE", PANJANG) + SETUJU_AND,
        (ubah("STACK_COMBINED", "GW-LV-LAMA", "AND-OR", "XOR-AND"),),
    ),
    Skenario(
        "07-tambah-catat-jadwal",
        'Cuti singkat bisa juga "Catat di jadwal tim" (cabang baru di blok OR)',
        plus(
            B,
            (task("LV-024", "Catat di jadwal tim", K),),
            (Flow(SINGKAT[0], "LV-024", condition="jadwal_bersama"),
             Flow("LV-024", SINGKAT[1])),
        ),
        TAU_STUDI_KASUS,
        (ubah("STACK_BRANCH_ADDED", "GW-LV-LAMA"),),
    ),
    Skenario(
        "08-kalender-jadi-pilihan",
        "Tanda di kalender tim jadi pilihan karyawan (blok AND jadi OR)",
        retyped(
            B, "inclusiveGateway", SETUJU,
            {"LV-003": ("", "true"), "LV-019": ("", "tampil_di_kalender")},
        ),
        JENIS_OR + LAMA_AND_OR + stack("XOR-OR", "GW-LV-DECISION", "GW-LV-MERGE", SETUJU),
        (ubah("STACK_TYPE_CHANGED", "GW-LV-DECISION", "XOR-AND", "XOR-OR"),),
    ),
    Skenario(
        "09-tambah-potong-sisa-cuti",
        'Cuti yang disetujui juga "Potong sisa cuti" (cabang baru di blok AND)',
        plus(
            B,
            (task("LV-025", "Potong sisa cuti", S, "serviceTask"),),
            (Flow(SETUJU[0], "LV-025"), Flow("LV-025", SETUJU[1])),
        ),
        TAU_STUDI_KASUS,
        (ubah("STACK_BRANCH_ADDED", "GW-LV-DECISION"),),
    ),
    Skenario(
        "10-konfirmasi-sebelum-dicatat",
        '"Konfirmasi tanggal cuti" disisipkan antara keputusan dan blok AND',
        inserted(B, "GW-LV-DECISION", SETUJU[0], task("LV-026", "Konfirmasi tanggal cuti", K)),
        # Sisi SPLIT hilang. Sisi JOIN tetap dua gateway yang bersambung langsung (AND join ke
        # XOR join), jadi menurut aturan per pasangan gateway tetap τ XOR-AND sisi JOIN, tanpa
        # pasangan.
        JENIS_OR + LAMA_AND_OR + [tau(SETUJU[1], "GW-LV-MERGE", "XOR-AND", "JOIN", None)],
        (ubah("STACK_DISSOLVED", "GW-LV-DECISION"),),
    ),
    Skenario(
        "11-ganti-nama-saja",
        '"Verifikasi oleh HRD" diganti nama "Periksa kelengkapan oleh HRD" (bukan perubahan stack)',
        renamed(B, "LV-015", "Periksa kelengkapan oleh HRD"),
        TAU_STUDI_KASUS,
        (),
    ),
    # Skenario E3-S: L2 Simple-Cuti asli ditambah satu stack, supaya plan per stack bisa
    # dibandingkan dengan implementasi referensinya pada kode Simple-Cuti yang ada sekarang.
    Skenario(
        "12-e3s-kalender-tim",
        "E3-S XOR-AND: cuti yang disetujui dicatat dan ditandai di kalender tim, keduanya wajib",
        plus(
            replace(
                ASLI_MODEL,
                flows=tuple(
                    replace(f, target=SETUJU[0]) if f.id == "FLOW-LV-004" else f
                    for f in ASLI_MODEL.flows
                    if f.id != "FLOW-LV-006"
                ),
                notes=ASLI_MODEL.notes + (("LV-019", NOTE_KALENDER),),
            ),
            (gateway(SETUJU[0], "parallelGateway", S),
             task("LV-019", "Tandai di kalender tim", S, "serviceTask"),
             gateway(SETUJU[1], "parallelGateway", S)),
            (Flow(SETUJU[0], "LV-003"), Flow(SETUJU[0], "LV-019"), Flow("LV-003", SETUJU[1]),
             Flow("LV-019", SETUJU[1]), Flow(SETUJU[1], "GW-LV-MERGE")),
        ),
        SETUJU_AND,
        (ubah("STACK_FORMED", "GW-LV-DECISION"),),
        baseline=ASLI,
    ),
    Skenario(
        "13-e3s-dokumen-cuti-khusus",
        "E3-S XOR-OR: cuti khusus melampirkan satu atau lebih dokumen",
        plus(
            replace(
                ASLI_MODEL,
                flows=tuple(f for f in ASLI_MODEL.flows if f.id != "FLOW-LV-002"),
                notes=ASLI_MODEL.notes + (("LV-030", NOTE_JADWAL),),
            ),
            (gateway("GW-LV-JENIS", "exclusiveGateway", K, "Jenis cuti?"),
             task("LV-030", "Periksa jadwal tim", S, "serviceTask"),
             gateway(DOK[0], "inclusiveGateway", K),
             task("LV-011", "Unggah surat dokter", K),
             task("LV-012", "Unggah surat keterangan", K),
             task("LV-013", "Unggah undangan acara", K),
             gateway(DOK[1], "inclusiveGateway", K),
             gateway("GW-LV-JENIS-MERGE", "exclusiveGateway", K)),
            (Flow("LV-001", "GW-LV-JENIS", id="FLOW-LV-002"),
             Flow("GW-LV-JENIS", "LV-030", "Tahunan", default=True),
             Flow("GW-LV-JENIS", DOK[0], "Khusus", 'jenis == "khusus"'),
             Flow(DOK[0], "LV-011", condition="lampiran_sakit"),
             Flow(DOK[0], "LV-012", condition="lampiran_urusan_resmi"),
             Flow(DOK[0], "LV-013", condition="lampiran_acara_keluarga"),
             Flow("LV-011", DOK[1]), Flow("LV-012", DOK[1]), Flow("LV-013", DOK[1]),
             Flow("LV-030", "GW-LV-JENIS-MERGE"), Flow(DOK[1], "GW-LV-JENIS-MERGE"),
             Flow("GW-LV-JENIS-MERGE", "LV-002")),
        ),
        JENIS_OR,
        (ubah("STACK_FORMED", "GW-LV-JENIS"),),
        baseline=ASLI,
    ),
    Skenario(
        "14-e3s-cuti-panjang-singkat",
        "E3-S AND-OR: cuti panjang wajib verifikasi HRD dan pengganti, cuti singkat salah satu "
        "atau keduanya dari kabari rekan dan titipkan pekerjaan",
        plus(
            replace(
                ASLI_MODEL,
                flows=tuple(f for f in ASLI_MODEL.flows if f.id != "FLOW-LV-002"),
                notes=ASLI_MODEL.notes + (("LV-015", NOTE_HRD), ("LV-016", NOTE_PENGGANTI)),
            ),
            (gateway("GW-LV-LAMA", "exclusiveGateway", S, "Lebih dari 5 hari?"),
             gateway(PANJANG[0], "parallelGateway", H),
             task("LV-015", "Verifikasi oleh HRD", H),
             task("LV-016", "Tunjuk pengganti tugas", A),
             gateway(PANJANG[1], "parallelGateway", H),
             gateway(SINGKAT[0], "inclusiveGateway", K),
             task("LV-017", "Kabari rekan satu tim", K),
             task("LV-018", "Titipkan pekerjaan ke rekan", K),
             gateway(SINGKAT[1], "inclusiveGateway", K),
             gateway("GW-LV-LAMA-MERGE", "exclusiveGateway", S)),
            (Flow("LV-001", "GW-LV-LAMA", id="FLOW-LV-002"),
             Flow("GW-LV-LAMA", PANJANG[0], "Ya", "lama_cuti > 5"),
             Flow("GW-LV-LAMA", SINGKAT[0], "Tidak", default=True),
             Flow(PANJANG[0], "LV-015"), Flow(PANJANG[0], "LV-016"),
             Flow("LV-015", PANJANG[1]), Flow("LV-016", PANJANG[1]),
             Flow(SINGKAT[0], "LV-017", condition="rekan_terdampak"),
             Flow(SINGKAT[0], "LV-018", condition="pekerjaan_berjalan"),
             Flow("LV-017", SINGKAT[1]), Flow("LV-018", SINGKAT[1]),
             Flow(PANJANG[1], "GW-LV-LAMA-MERGE"), Flow(SINGKAT[1], "GW-LV-LAMA-MERGE"),
             Flow("GW-LV-LAMA-MERGE", "LV-002")),
        ),
        LAMA_AND_OR,
        (ubah("STACK_FORMED", "GW-LV-LAMA"),),
        baseline=ASLI,
    ),
)


# --- tata letak diagram -----------------------------------------------------------------------

COL, X0, ROW, NOTE_BAND = 170, 260, 110, 110
SIZE = {"task": (120, 80), "gateway": (50, 50), "event": (36, 36)}


def shape(kind: str) -> str:
    if kind.endswith("Gateway"):
        return "gateway"
    return "event" if kind.endswith("Event") else "task"


@dataclass(frozen=True)
class Box:
    cx: float
    cy: float
    w: float
    h: float
    layer: int

    @property
    def left(self) -> float:
        return self.cx - self.w / 2

    @property
    def right(self) -> float:
        return self.cx + self.w / 2


def layers(model: Model) -> dict[str, int]:
    preds: dict[str, list[str]] = {n.id: [] for n in model.nodes}
    for f in model.flows:
        preds[f.target].append(f.source)
    found: dict[str, int] = {}

    def depth(node_id: str) -> int:
        if node_id not in found:
            found[node_id] = 1 + max((depth(p) for p in preds[node_id]), default=-1)
        return found[node_id]

    for node in model.nodes:
        depth(node.id)
    return found


def layout(model: Model) -> tuple[dict[str, Box], list[tuple[str, str, float, float]]]:
    layer = layers(model)
    noted = {node_id for node_id, _ in model.notes}
    slot: dict[str, int] = {}
    count: dict[tuple[str, int], int] = {}
    for node in model.nodes:
        group = (node.lane, layer[node.id])
        slot[node.id] = count.get(group, 0) if node.row is None else node.row
        count[group] = max(count.get(group, 0), slot[node.id] + 1)
    lanes, top = [], 80.0
    lane_top: dict[str, tuple[float, float]] = {}
    for lane_id, name in LANES:
        members = [n for n in model.nodes if n.lane == lane_id]
        if not members:
            continue
        band = NOTE_BAND if any(n.id in noted for n in members) else 0
        rows = max(count[(lane_id, layer[n.id])] for n in members)
        height = band + rows * ROW + 30
        lanes.append((lane_id, name, top, height))
        lane_top[lane_id] = (top, band)
        top += height
    boxes = {}
    for node in model.nodes:
        w, h = SIZE[shape(node.kind)]
        lt, band = lane_top[node.lane]
        cy = lt + band + 15 + ROW / 2 + slot[node.id] * ROW
        boxes[node.id] = Box(X0 + layer[node.id] * COL, cy, w, h, layer[node.id])
    return boxes, lanes


def blocked(boxes: dict[str, Box], s: Box, t: Box, y: float, skip: set[str]) -> bool:
    return any(
        s.layer < b.layer < t.layer and abs(b.cy - y) < b.h / 2 + 5
        for key, b in boxes.items()
        if key not in skip
    )


def waypoints(flow: Flow, boxes: dict[str, Box]) -> list[tuple[float, float]]:
    """Garis siku dengan ruas tegak di celah antarkolom, tempat tidak ada elemen."""
    s, t = boxes[flow.source], boxes[flow.target]
    if abs(s.cy - t.cy) < 1:
        return [(s.right, s.cy), (t.left, t.cy)]
    skip = {flow.source, flow.target}
    if blocked(boxes, s, t, s.cy, skip) and not blocked(boxes, s, t, t.cy, skip):
        x = s.right + (COL - s.w) / 2 - 10
    else:
        x = t.left - 25
    return [(s.right, s.cy), (x, s.cy), (x, t.cy), (t.left, t.cy)]


# --- penulisan BPMN ---------------------------------------------------------------------------


def attr(**values: str) -> str:
    return "".join(f" {k}={quoteattr(v)}" for k, v in values.items() if v)


def bpmn(model: Model, spread_notes: bool = False) -> str:
    """`spread_notes`: lihat note_columns. Mati untuk berkas studi kasus ini, yang sudah dipakai E3-S."""
    boxes, lanes = layout(model)
    outgoing: dict[str, list[Flow]] = {n.id: [] for n in model.nodes}
    incoming: dict[str, list[Flow]] = {n.id: [] for n in model.nodes}
    for f in model.flows:
        outgoing[f.source].append(f)
        incoming[f.target].append(f)
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" '
        'xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" '
        'xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" '
        'xmlns:di="http://www.omg.org/spec/DD/20100524/DI" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        f'id="DEF-{PROCESS}" targetNamespace="https://simple-cuti.local/bpmn">',
        f'  <bpmn:collaboration id="COLLAB-{PROCESS}">',
        f'    <bpmn:participant id="PART-{PROCESS}" name="Permintaan cuti" processRef="{PROCESS}"/>',
        "  </bpmn:collaboration>",
        f'  <bpmn:process id="{PROCESS}" name="Permintaan cuti" isExecutable="false">',
        f'    <bpmn:laneSet id="LANESET-{PROCESS}">',
    ]
    for lane_id, name, _, _ in lanes:
        out.append(f"      <bpmn:lane{attr(id=lane_id, name=name)}>")
        out += [f"        <bpmn:flowNodeRef>{n.id}</bpmn:flowNodeRef>" for n in model.nodes if n.lane == lane_id]
        out.append("      </bpmn:lane>")
    out.append("    </bpmn:laneSet>")
    for node in model.nodes:
        default = next((f.key for f in outgoing[node.id] if f.default), "")
        out.append(f"    <bpmn:{node.kind}{attr(id=node.id, name=node.name, calledElement=node.called, default=default)}>")
        out += [f"      <bpmn:incoming>{f.key}</bpmn:incoming>" for f in incoming[node.id]]
        out += [f"      <bpmn:outgoing>{f.key}</bpmn:outgoing>" for f in outgoing[node.id]]
        out.append(f"    </bpmn:{node.kind}>")
    for f in model.flows:
        head = f"    <bpmn:sequenceFlow{attr(id=f.key, name=f.name, sourceRef=f.source, targetRef=f.target)}"
        if f.condition:
            out += [head + ">",
                    f'      <bpmn:conditionExpression xsi:type="bpmn:tFormalExpression">{escape(f.condition)}</bpmn:conditionExpression>',
                    "    </bpmn:sequenceFlow>"]
        else:
            out.append(head + "/>")
    for node_id, text in model.notes:
        out.append(f'    <bpmn:textAnnotation id="NOTE-{node_id}"><bpmn:text>{escape(text)}</bpmn:text></bpmn:textAnnotation>')
        out.append(f'    <bpmn:association id="NOTE-{node_id}-LINK" sourceRef="{node_id}" targetRef="NOTE-{node_id}"/>')
    out.append("  </bpmn:process>")
    out += diagram(model, boxes, lanes, spread_notes)
    out.append("</bpmn:definitions>")
    return "\n".join(out) + "\n"


def bounds(x: float, y: float, w: float, h: float) -> str:
    return f'<dc:Bounds x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}"/>'


def note_columns(model: Model, boxes: dict[str, Box]) -> dict[str, float]:
    """Catatan duduk di atas elemennya. Kalau kolom itu di lane yang sama sudah dipakai catatan
    lain, catatan bergeser ke kolom kosong berikutnya supaya tidak bertumpuk."""
    lane_of = {n.id: n.lane for n in model.nodes}
    taken: set[tuple[str, int]] = set()
    found: dict[str, float] = {}
    for node_id, _ in model.notes:
        b = boxes[node_id]
        layer = b.layer
        while (lane_of[node_id], layer) in taken:
            layer += 1
        taken.add((lane_of[node_id], layer))
        found[node_id] = b.cx + (layer - b.layer) * COL
    return found


def diagram(model: Model, boxes: dict[str, Box], lanes: list, spread_notes: bool = False) -> list[str]:
    width = max(b.right for b in boxes.values()) + 80 - 160
    height = sum(h for _, _, _, h in lanes)
    out = [
        f'  <bpmndi:BPMNDiagram id="DIAGRAM-{PROCESS}">',
        f'    <bpmndi:BPMNPlane id="PLANE-{PROCESS}" bpmnElement="COLLAB-{PROCESS}">',
        f'      <bpmndi:BPMNShape id="PART-{PROCESS}_di" bpmnElement="PART-{PROCESS}" isHorizontal="true">',
        f"        {bounds(160, 80, width, height)}",
        "      </bpmndi:BPMNShape>",
    ]
    for lane_id, _, top, h in lanes:
        out += [f'      <bpmndi:BPMNShape id="{lane_id}_di" bpmnElement="{lane_id}" isHorizontal="true">',
                f"        {bounds(190, top, width - 30, h)}",
                "      </bpmndi:BPMNShape>"]
    for node in model.nodes:
        b = boxes[node.id]
        extra = ' isMarkerVisible="true"' if node.kind == "exclusiveGateway" else ""
        extra += ' isExpanded="false"' if node.kind == "callActivity" else ""
        out.append(f'      <bpmndi:BPMNShape id="{node.id}_di" bpmnElement="{node.id}"{extra}>')
        out.append(f"        {bounds(b.left, b.cy - b.h / 2, b.w, b.h)}")
        if node.name and shape(node.kind) == "gateway":
            out.append(f"        <bpmndi:BPMNLabel>{bounds(b.cx - 65, b.cy - b.h / 2 - 32, 130, 27)}</bpmndi:BPMNLabel>")
        elif node.name and shape(node.kind) == "event":
            out.append(f"        <bpmndi:BPMNLabel>{bounds(b.cx - 60, b.cy + b.h / 2 + 6, 120, 27)}</bpmndi:BPMNLabel>")
        out.append("      </bpmndi:BPMNShape>")
    for f in model.flows:
        out.append(f'      <bpmndi:BPMNEdge id="{f.key}_di" bpmnElement="{f.key}">')
        points = waypoints(f, boxes)
        out += [f'        <di:waypoint x="{x:.0f}" y="{y:.0f}"/>' for x, y in points]
        if f.name:
            if len(points) == 2:  # flow lurus: label di atas garis, sebelum target
                x, y = points[1][0] - 15, points[1][1]
            else:  # flow siku: label di kiri ruas tegak, sejajar target
                x, y = points[-2]
            out.append(f"        <bpmndi:BPMNLabel>{bounds(x - 70, y - 18, 64, 14)}</bpmndi:BPMNLabel>")
        out.append("      </bpmndi:BPMNEdge>")
    lane_of = {n.id: n.lane for n in model.nodes}
    tops = {lane_id: top for lane_id, _, top, _ in lanes}
    note_x = note_columns(model, boxes) if spread_notes else {i: boxes[i].cx for i, _ in model.notes}
    for node_id, _ in model.notes:
        b, top, x = boxes[node_id], tops[lane_of[node_id]], note_x[node_id]
        out += [f'      <bpmndi:BPMNShape id="NOTE-{node_id}_di" bpmnElement="NOTE-{node_id}">',
                f"        {bounds(x - 78, top + 10, 156, NOTE_BAND - 20)}",
                "      </bpmndi:BPMNShape>",
                f'      <bpmndi:BPMNEdge id="NOTE-{node_id}-LINK_di" bpmnElement="NOTE-{node_id}-LINK">',
                f'        <di:waypoint x="{b.cx:.0f}" y="{b.cy - b.h / 2:.0f}"/>',
                f'        <di:waypoint x="{x:.0f}" y="{top + NOTE_BAND - 10:.0f}"/>',
                "      </bpmndi:BPMNEdge>"]
    out += ["    </bpmndi:BPMNPlane>", "  </bpmndi:BPMNDiagram>"]
    return out


# --- keluaran ---------------------------------------------------------------------------------


def main() -> None:
    (HERE / MODEL).write_text(bpmn(STUDI_KASUS), encoding="utf-8")
    skenario = []
    for s in SKENARIO:
        draft = MODEL if s.draft == STUDI_KASUS else f"{s.id}/{DRAFT}"
        if draft != MODEL:
            (HERE / s.id).mkdir(exist_ok=True)
            (HERE / draft).write_text(bpmn(s.draft), encoding="utf-8")
        skenario.append({"id": s.id, "judul": s.judul, "baseline": s.baseline, "draft": draft,
                         "tau_draft": s.tau, "perubahan": list(s.perubahan)})
    kunci = {
        "proses": PROCESS,
        "catatan": "Ditulis tangan dari makna BPMN (docs/metode-invisible-non-prime.md bagian 4.1 "
        "dan 5), bukan dari keluaran planner. τ ditulis sebagai pasangan gateway; perubahan "
        "sebagai (jenis, gateway XOR luar).",
        "model": {ASLI: {"tau": []}, MODEL: {"tau": TAU_STUDI_KASUS}},
        "skenario": skenario,
    }
    (HERE / "kunci.json").write_text(json.dumps(kunci, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(SKENARIO)} BPMN dan kunci.json ditulis di {HERE}")


if __name__ == "__main__":
    main()
