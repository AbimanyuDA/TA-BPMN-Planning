"""Menulis BPMN skenario uji E3-S: 15 dan 16 dibuat setelah revisi aturan dampak m22
(docs/plans/m22-checklist-leaks.md), 17 dan 18 setelah revisi m24
(docs/plans/m24-rantai-frontend.md), 19 dan 20 setelah aturan m25 dibekukan
(docs/plans/m25-konteks-alur.md), 21 sampai 23 untuk uji tambahan perencana yang sama
(docs/plans/m26-uji-tambahan.md). Tidak satu pun dipakai saat merevisi aturan iterasinya.

    python3 buat_uji_baru.py

Semuanya berangkat dari L2 Simple-Cuti asli, sama seperti skenario 12 sampai 14. Drafnya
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
    H,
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

NOTE_MENDADAK = "Cuti mendadak bila tanggal mulai kurang dari 3 hari setelah tanggal pengajuan."
NOTE_ALASAN_MENDADAK = "Alasan mendadak wajib diisi, paling banyak 300 karakter."
NOTE_CADANGAN = "Rekan cadangan adalah karyawan lain, bukan pemohon."
NOTE_KONTAK = "Karyawan mengisi nama dan nomor telepon yang bisa dihubungi selama cuti."
NOTE_TOLAK = "Penolakan selalu dicatat. Atasan boleh mengusulkan tanggal lain."
NOTE_USULAN = (
    "Tanggal usulan tidak boleh sebelum hari ini dan paling lama 30 hari, "
    "kedua ujung dihitung, sama seperti pengajuan."
)

MENDADAK = ("GW-LV-MENDADAK", "GW-LV-MENDADAK-MERGE")
LENGKAP = ("GW-LV-LENGKAP-SPLIT", "GW-LV-LENGKAP-JOIN")
SETUJU = ("GW-LV-SETUJU-SPLIT", "GW-LV-SETUJU-JOIN")
TOLAK = ("GW-LV-TOLAK-SPLIT", "GW-LV-TOLAK-JOIN")

# Ajukan -> XOR(Cuti mendadak?) -> mendadak: AND(Tulis alasan mendadak, Tunjuk rekan cadangan)
# -> XOR merge -> Tinjau permintaan cuti.
CUTI_MENDADAK = plus(
    replace(
        ASLI_MODEL,
        flows=tuple(
            replace(f, target=MENDADAK[0]) if f.id == "FLOW-LV-002" else f
            for f in ASLI_MODEL.flows
        ),
        notes=ASLI_MODEL.notes
        + (
            (MENDADAK[0], NOTE_MENDADAK),
            ("LV-023", NOTE_ALASAN_MENDADAK),
            ("LV-024", NOTE_CADANGAN),
        ),
    ),
    (
        gateway(MENDADAK[0], "exclusiveGateway", S, "Cuti mendadak?"),
        gateway(LENGKAP[0], "parallelGateway", K),
        task("LV-023", "Tulis alasan cuti mendadak", K),
        task("LV-024", "Tunjuk rekan cadangan", K),
        gateway(LENGKAP[1], "parallelGateway", K),
        gateway(MENDADAK[1], "exclusiveGateway", S),
    ),
    (
        Flow(MENDADAK[0], LENGKAP[0], "Mendadak", "mendadak"),
        Flow(MENDADAK[0], MENDADAK[1], "Tidak", default=True),
        Flow(LENGKAP[0], "LV-023"),
        Flow(LENGKAP[0], "LV-024"),
        Flow("LV-023", LENGKAP[1]),
        Flow("LV-024", LENGKAP[1]),
        Flow(LENGKAP[1], MENDADAK[1]),
        Flow(MENDADAK[1], "LV-002"),
    ),
)

# Cuti disetujui? -> Disetujui: AND(Catat cuti disetujui, Konfirmasi kontak darurat);
# Ditolak: OR(Catat penolakan cuti selalu, Usulkan tanggal lain bila ada) -> XOR merge.
TINDAK_LANJUT = plus(
    replace(
        ASLI_MODEL,
        flows=tuple(
            replace(f, target=SETUJU[0])
            if f.id == "FLOW-LV-004"
            else replace(f, target=TOLAK[0])
            if f.id == "FLOW-LV-005"
            else f
            for f in _tanpa_flow("FLOW-LV-006", "FLOW-LV-007")
        ),
        notes=ASLI_MODEL.notes
        + (("LV-025", NOTE_KONTAK), (TOLAK[0], NOTE_TOLAK), ("LV-026", NOTE_USULAN)),
    ),
    (
        gateway(SETUJU[0], "parallelGateway", S),
        task("LV-025", "Konfirmasi kontak darurat", K),
        gateway(SETUJU[1], "parallelGateway", S),
        gateway(TOLAK[0], "inclusiveGateway", A),
        task("LV-026", "Usulkan tanggal lain", A),
        gateway(TOLAK[1], "inclusiveGateway", S),
    ),
    (
        Flow(SETUJU[0], "LV-003"),
        Flow(SETUJU[0], "LV-025"),
        Flow("LV-003", SETUJU[1]),
        Flow("LV-025", SETUJU[1]),
        Flow(SETUJU[1], "GW-LV-MERGE"),
        Flow(TOLAK[0], "LV-004", condition="selalu"),
        Flow(TOLAK[0], "LV-026", condition="ada_usulan_tanggal"),
        Flow("LV-004", TOLAK[1]),
        Flow("LV-026", TOLAK[1]),
        Flow(TOLAK[1], "GW-LV-MERGE"),
    ),
)

NOTE_PANJANG = "Lama cuti dihitung dengan kedua ujung, sama seperti pengajuan."
NOTE_PERSIAPAN = "Karyawan memilih persiapan yang perlu ia lakukan, paling sedikit satu."
NOTE_INVENTARIS = "Karyawan menulis barang yang dikembalikan, paling banyak 200 karakter."
NOTE_SUREL = "Surel dialihkan ke satu karyawan lain, bukan pemohon."
NOTE_BICARA = "Tanggal pembicaraan paling lambat 7 hari setelah penolakan."
NOTE_TANGGAPAN = (
    "Karyawan menulis tanggapan atas alasan penolakan, paling banyak 500 karakter."
)

BERANGKAT = ("GW-LV-BERANGKAT", "GW-LV-BERANGKAT-MERGE")
PERSIAPAN = ("GW-LV-PERSIAPAN-SPLIT", "GW-LV-PERSIAPAN-JOIN")
LANJUTAN = ("GW-LV-LANJUTAN-SPLIT", "GW-LV-LANJUTAN-JOIN")

# Catat cuti disetujui -> XOR(Cuti 5 hari atau lebih?) -> ya: OR(Kembalikan barang inventaris,
# Alihkan surel kantor) -> XOR merge -> merge keputusan.
PERSIAPAN_BERANGKAT = plus(
    replace(
        ASLI_MODEL,
        flows=tuple(
            replace(f, target=BERANGKAT[0]) if f.id == "FLOW-LV-006" else f
            for f in ASLI_MODEL.flows
        ),
        notes=ASLI_MODEL.notes
        + (
            (BERANGKAT[0], NOTE_PANJANG),
            (PERSIAPAN[0], NOTE_PERSIAPAN),
            ("LV-027", NOTE_INVENTARIS),
            ("LV-028", NOTE_SUREL),
        ),
    ),
    (
        gateway(BERANGKAT[0], "exclusiveGateway", S, "Cuti 5 hari atau lebih?"),
        gateway(PERSIAPAN[0], "inclusiveGateway", K),
        task("LV-027", "Kembalikan barang inventaris", K),
        task("LV-028", "Alihkan surel kantor", K),
        gateway(PERSIAPAN[1], "inclusiveGateway", K),
        gateway(BERANGKAT[1], "exclusiveGateway", S),
    ),
    (
        Flow(BERANGKAT[0], PERSIAPAN[0], "Ya", "lama_cuti >= 5"),
        Flow(BERANGKAT[0], BERANGKAT[1], "Tidak", default=True),
        Flow(PERSIAPAN[0], "LV-027", condition="ada_inventaris"),
        Flow(PERSIAPAN[0], "LV-028", condition="perlu_alih_surel"),
        Flow("LV-027", PERSIAPAN[1]),
        Flow("LV-028", PERSIAPAN[1]),
        Flow(PERSIAPAN[1], BERANGKAT[1]),
        Flow(BERANGKAT[1], "GW-LV-MERGE"),
    ),
)

# Ditolak -> AND(Catat penolakan cuti, Jadwalkan pembicaraan, Tanggapi penolakan) -> XOR merge.
TINDAK_PENOLAKAN = plus(
    replace(
        ASLI_MODEL,
        flows=tuple(
            replace(f, target=LANJUTAN[0]) if f.id == "FLOW-LV-005" else f
            for f in _tanpa_flow("FLOW-LV-007")
        ),
        notes=ASLI_MODEL.notes + (("LV-029", NOTE_BICARA), ("LV-031", NOTE_TANGGAPAN)),
    ),
    (
        gateway(LANJUTAN[0], "parallelGateway", S),
        task("LV-029", "Jadwalkan pembicaraan", A),
        task("LV-031", "Tanggapi penolakan", K),
        gateway(LANJUTAN[1], "parallelGateway", S),
    ),
    (
        Flow(LANJUTAN[0], "LV-004"),
        Flow(LANJUTAN[0], "LV-029"),
        Flow(LANJUTAN[0], "LV-031"),
        Flow("LV-004", LANJUTAN[1]),
        Flow("LV-029", LANJUTAN[1]),
        Flow("LV-031", LANJUTAN[1]),
        Flow(LANJUTAN[1], "GW-LV-MERGE"),
    ),
)

NOTE_HALANGAN = "Karyawan menandai saat mengajukan bila atasannya sedang berhalangan."
NOTE_WAKIL = (
    "Karyawan memilih peninjau pengganti: atasan pengganti, HRD, atau keduanya. Paling sedikit satu."
)
NOTE_ATASAN_PENGGANTI = "Atasan pengganti adalah atasan yang dipilih karyawan saat mengajukan."
NOTE_HRD = "Dilakukan oleh pengguna berperan HRD."  # sama dengan buat.py
NOTE_SEMUA_SETUJU = (
    "Bila ditinjau peninjau pengganti, cuti disetujui hanya jika semua peninjau yang dipilih "
    "menyetujui. Satu penolakan cukup untuk menolak."
)
NOTE_PEMOHON = "Atasan juga boleh mengajukan cuti. Permintaan karyawan langsung ditinjau."
NOTE_TUNJUK = "Atasan yang mengajukan cuti menunjuk atasan lain sebagai pengganti, bukan dirinya."
NOTE_VERIFIKASI = (
    "Dilakukan oleh pengguna berperan HRD. HRD boleh menulis catatan, paling banyak 300 karakter."
)
NOTE_KEMBALI = (
    "Lama cuti dihitung dengan kedua ujung. Cuti yang disetujui baru selesai setelah kepulangan "
    "karyawan tercatat."
)
NOTE_LAPORAN = (
    "Laporan berisi ringkasan, paling banyak 500 karakter, dan baru bisa dikirim mulai hari setelah "
    "tanggal selesai cuti."
)
NOTE_HADIR = "Dilakukan oleh pengguna berperan HRD. HRD mengisi tanggal masuk kembali."
NOTE_KONFIRMASI = (
    "Saat menyetujui cuti 5 hari atau kurang, atasan memilih siapa yang mengonfirmasi kepulangan: "
    "karyawan, atasan, atau keduanya. Paling sedikit satu."
)

HALANGAN = ("GW-LV-HALANGAN", "GW-LV-HALANGAN-MERGE")
WAKIL = ("GW-LV-WAKIL-SPLIT", "GW-LV-WAKIL-JOIN")
PEMOHON = ("GW-LV-PEMOHON", "GW-LV-PEMOHON-MERGE")
SIAP = ("GW-LV-SIAP-SPLIT", "GW-LV-SIAP-JOIN")
KEMBALI = ("GW-LV-KEMBALI", "GW-LV-KEMBALI-MERGE")
WAJIB = ("GW-LV-WAJIB-SPLIT", "GW-LV-WAJIB-JOIN")
KONFIRMASI = ("GW-LV-KONFIRMASI-SPLIT", "GW-LV-KONFIRMASI-JOIN")


def _arah(*ubah: tuple[str, str]) -> tuple[Flow, ...]:
    """Flow L2 asli dengan target sebagian flow diganti: (id flow, target baru)."""
    target = dict(ubah)
    return tuple(replace(f, target=target.get(f.id, f.target)) for f in ASLI_MODEL.flows)


# Ajukan -> XOR(Atasan berhalangan?) -> tidak: Tinjau permintaan cuti; ya: OR(Tinjau sebagai
# atasan pengganti, Tinjau oleh HRD) -> XOR merge -> Cuti disetujui?
PENINJAU_PENGGANTI = plus(
    replace(
        ASLI_MODEL,
        flows=_arah(("FLOW-LV-002", HALANGAN[0]), ("FLOW-LV-003", HALANGAN[1])),
        notes=ASLI_MODEL.notes
        + (
            (HALANGAN[0], NOTE_HALANGAN),
            (WAKIL[0], NOTE_WAKIL),
            ("LV-032", NOTE_ATASAN_PENGGANTI),
            ("LV-033", NOTE_HRD),
            ("GW-LV-DECISION", NOTE_SEMUA_SETUJU),
        ),
    ),
    (
        gateway(HALANGAN[0], "exclusiveGateway", K, "Atasan berhalangan?"),
        gateway(WAKIL[0], "inclusiveGateway", K),
        task("LV-032", "Tinjau sebagai atasan pengganti", A),
        task("LV-033", "Tinjau oleh HRD", H),
        gateway(WAKIL[1], "inclusiveGateway", A),
        gateway(HALANGAN[1], "exclusiveGateway", A),
    ),
    (
        Flow(HALANGAN[0], "LV-002", "Tidak", default=True),
        Flow(HALANGAN[0], WAKIL[0], "Ya", "atasan_berhalangan"),
        Flow(WAKIL[0], "LV-032", condition="pilih_atasan_pengganti"),
        Flow(WAKIL[0], "LV-033", condition="pilih_hrd"),
        Flow("LV-032", WAKIL[1]),
        Flow("LV-033", WAKIL[1]),
        Flow(WAKIL[1], HALANGAN[1]),
        Flow(HALANGAN[1], "GW-LV-DECISION"),
    ),
)

# Ajukan -> XOR(Pemohon seorang atasan?) -> ya: AND(Tunjuk atasan pengganti, Verifikasi cuti
# atasan) -> XOR merge -> Tinjau permintaan cuti.
CUTI_ATASAN = plus(
    replace(
        ASLI_MODEL,
        flows=_arah(("FLOW-LV-002", PEMOHON[0])),
        notes=ASLI_MODEL.notes
        + ((PEMOHON[0], NOTE_PEMOHON), ("LV-034", NOTE_TUNJUK), ("LV-035", NOTE_VERIFIKASI)),
    ),
    (
        gateway(PEMOHON[0], "exclusiveGateway", S, "Pemohon seorang atasan?"),
        gateway(SIAP[0], "parallelGateway", S),
        task("LV-034", "Tunjuk atasan pengganti", A),
        task("LV-035", "Verifikasi cuti atasan", H),
        gateway(SIAP[1], "parallelGateway", S),
        gateway(PEMOHON[1], "exclusiveGateway", S),
    ),
    (
        Flow(PEMOHON[0], SIAP[0], "Ya", 'peran_pemohon == "atasan"'),
        Flow(PEMOHON[0], PEMOHON[1], "Tidak", default=True),
        Flow(SIAP[0], "LV-034"),
        Flow(SIAP[0], "LV-035"),
        Flow("LV-034", SIAP[1]),
        Flow("LV-035", SIAP[1]),
        Flow(SIAP[1], PEMOHON[1]),
        Flow(PEMOHON[1], "LV-002"),
    ),
)

# Catat cuti disetujui -> XOR(Lebih dari 5 hari?) -> ya: AND(Serahkan laporan kembali kerja,
# Catat kehadiran kembali); tidak: OR(Konfirmasi kembali bekerja, Konfirmasi kehadiran karyawan)
# -> XOR merge -> merge keputusan.
KEMBALI_KERJA = plus(
    replace(
        ASLI_MODEL,
        flows=_arah(("FLOW-LV-006", KEMBALI[0])),
        notes=ASLI_MODEL.notes
        + (
            (KEMBALI[0], NOTE_KEMBALI),
            ("LV-036", NOTE_LAPORAN),
            ("LV-037", NOTE_HADIR),
            (KONFIRMASI[0], NOTE_KONFIRMASI),
        ),
    ),
    (
        gateway(KEMBALI[0], "exclusiveGateway", S, "Lebih dari 5 hari?"),
        gateway(WAJIB[0], "parallelGateway", S),
        task("LV-036", "Serahkan laporan kembali kerja", K),
        task("LV-037", "Catat kehadiran kembali", H),
        gateway(WAJIB[1], "parallelGateway", S),
        gateway(KONFIRMASI[0], "inclusiveGateway", A),
        task("LV-038", "Konfirmasi kembali bekerja", K),
        task("LV-039", "Konfirmasi kehadiran karyawan", A),
        gateway(KONFIRMASI[1], "inclusiveGateway", A),
        gateway(KEMBALI[1], "exclusiveGateway", S),
    ),
    (
        Flow(KEMBALI[0], WAJIB[0], "Ya", "lama_cuti > 5"),
        Flow(KEMBALI[0], KONFIRMASI[0], "Tidak", default=True),
        Flow(WAJIB[0], "LV-036"),
        Flow(WAJIB[0], "LV-037"),
        Flow("LV-036", WAJIB[1]),
        Flow("LV-037", WAJIB[1]),
        Flow(WAJIB[1], KEMBALI[1]),
        Flow(KONFIRMASI[0], "LV-038", condition="konfirmasi_karyawan"),
        Flow(KONFIRMASI[0], "LV-039", condition="konfirmasi_atasan"),
        Flow("LV-038", KONFIRMASI[1]),
        Flow("LV-039", KONFIRMASI[1]),
        Flow(KONFIRMASI[1], KEMBALI[1]),
        Flow(KEMBALI[1], "GW-LV-MERGE"),
    ),
)

SKENARIO = {
    "15-e3s-serah-terima": SERAH_TERIMA,
    "16-e3s-pengganti-atau-catatan": PENGGANTI_ATAU_CATATAN,
    "17-e3s-cuti-mendadak": CUTI_MENDADAK,
    "18-e3s-tindak-lanjut-keputusan": TINDAK_LANJUT,
    "19-e3s-persiapan-berangkat": PERSIAPAN_BERANGKAT,
    "20-e3s-tindak-penolakan": TINDAK_PENOLAKAN,
    "21-e3s-peninjau-pengganti": PENINJAU_PENGGANTI,
    "22-e3s-cuti-atasan": CUTI_ATASAN,
    "23-e3s-kembali-kerja": KEMBALI_KERJA,
}


def main() -> None:
    for folder, model in SKENARIO.items():
        (HERE / folder).mkdir(exist_ok=True)
        (HERE / folder / DRAFT).write_text(bpmn(model), encoding="utf-8")
    print(f"{len(SKENARIO)} BPMN ditulis di {HERE}")


if __name__ == "__main__":
    main()
