import pytest

from app.plans.change_text import change_text


@pytest.mark.parametrize(
    ("summary", "expected"),
    [
        (
            'Added "Catat kehadiran kembali" (HRD).',
            'Aktivitas baru "Catat kehadiran kembali" (HRD)',
        ),
        (
            'Added "Konfirmasi kembali bekerja" (Karyawan) on a branch of a decision.',
            'Aktivitas baru "Konfirmasi kembali bekerja" (Karyawan) pada cabang sebuah keputusan',
        ),
        (
            'Added "Potong sisa cuti" (Sistem) on the "Ya" branch of "Cuti disetujui?".',
            'Aktivitas baru "Potong sisa cuti" (Sistem) pada cabang "Ya" dari keputusan '
            '"Cuti disetujui?"',
        ),
        ('Removed "Lihat sisa cuti" (Karyawan).', 'Aktivitas "Lihat sisa cuti" (Karyawan) dihapus'),
        (
            'Renamed "Ajukan cuti" to "Ajukan permintaan cuti".',
            '"Ajukan cuti" diganti nama menjadi "Ajukan permintaan cuti"',
        ),
        ('New lane "HRD".', 'Lane baru "HRD"'),
        ('Lane "HRD" was removed.', 'Lane "HRD" dihapus'),
        (
            'Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and '
            '"Tinjau permintaan cuti".',
            '"Periksa jadwal tim" (Sistem) disisipkan di antara "Ajukan permintaan cuti" dan '
            '"Tinjau permintaan cuti"',
        ),
        (
            'Moved "Catat cuti disetujui": it now comes after an invisible XOR-AND stack task '
            "(split side) and before an invisible XOR-AND stack task (join side).",
            '"Catat cuti disetujui" dipindah: kini setelah τ XOR-AND sisi split dan sebelum '
            "τ XOR-AND sisi join",
        ),
        (
            '"Catat cuti disetujui" gained the outcome "Ya" leading to an invisible XOR-OR stack '
            "task (split side).",
            '"Catat cuti disetujui" mendapat cabang baru "Ya" menuju τ XOR-OR sisi split',
        ),
        (
            '"Catat cuti disetujui" gained the outcome "Tidak" leading to an invisible skip path.',
            '"Catat cuti disetujui" mendapat cabang baru "Tidak" menuju τ skip',
        ),
        (
            '"Tinjau permintaan cuti" lost the outcome "Ditolak" leading to '
            '"Catat penolakan cuti".',
            '"Tinjau permintaan cuti" kehilangan cabang "Ditolak" menuju "Catat penolakan cuti"',
        ),
        (
            '"Catat cuti disetujui" no longer leads to "Lihat keputusan cuti".',
            '"Catat cuti disetujui" tidak lagi menuju "Lihat keputusan cuti"',
        ),
        (
            '"Tinjau permintaan cuti" now leads to an invisible step between two gateways through '
            "an exclusive merge (XOR).",
            '"Tinjau permintaan cuti" kini menuju τ penghubung lewat penggabungan eksklusif (XOR)',
        ),
        (
            "New decision after an invisible stack task: when ada_inventaris goes to "
            '"Kembalikan barang inventaris"; when perlu_alih_surel goes to "Alihkan surel kantor".',
            "Keputusan baru setelah τ tumpukan: bila ada_inventaris menuju "
            '"Kembalikan barang inventaris"; bila perlu_alih_surel menuju "Alihkan surel kantor"',
        ),
        (
            'New decision "Cuti disetujui?" after "Tinjau permintaan cuti": "Ya" goes to '
            '"Catat cuti disetujui"; otherwise "Tidak" goes to "Catat penolakan cuti".',
            'Keputusan baru "Cuti disetujui?" setelah "Tinjau permintaan cuti": "Ya" menuju '
            '"Catat cuti disetujui"; selain itu "Tidak" menuju "Catat penolakan cuti"',
        ),
        (
            "New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more "
            'of which run ("Kembalikan barang inventaris", "Alihkan surel kantor").',
            "Tumpukan XOR-OR baru: keputusan kini langsung masuk ke blok pilihan, satu atau lebih "
            'cabangnya dijalankan ("Kembalikan barang inventaris", "Alihkan surel kantor")',
        ),
        (
            "The XOR-AND stack is gone: the choice no longer leads straight into a parallel "
            'block, all of which must finish ("A", "B").',
            "Tumpukan XOR-AND hilang: keputusan tidak lagi langsung masuk ke blok paralel, semua "
            'cabangnya wajib selesai ("A", "B")',
        ),
        (
            "The XOR-OR stack became XOR-AND: its block is now a parallel block, all of which "
            "must finish.",
            "Tumpukan XOR-OR menjadi XOR-AND: bloknya kini blok paralel, semua cabangnya wajib "
            "selesai",
        ),
        (
            "The XOR-OR stack became AND-OR: the choice now leads to a parallel block and a "
            "multi-choice block.",
            "Tumpukan XOR-OR menjadi AND-OR: keputusan kini menuju blok paralel dan blok pilihan",
        ),
        (
            'The XOR-AND stack gained "Potong sisa cuti" in a parallel block, all of which must '
            "finish.",
            'Tumpukan XOR-AND mendapat cabang "Potong sisa cuti" di blok paralel, semua cabangnya '
            "wajib selesai",
        ),
        (
            'New note on the decision "Cuti disetujui?": "Satu penolakan cukup."',
            'Catatan baru pada keputusan "Cuti disetujui?": "Satu penolakan cukup."',
        ),
        (
            '"Tinjau permintaan cuti" moved from Atasan to HRD.',
            '"Tinjau permintaan cuti" pindah dari lane Atasan ke lane HRD',
        ),
        (
            'After "Ajukan", "A", "B" now run in parallel.',
            'Setelah "Ajukan", "A", "B" kini berjalan paralel',
        ),
    ],
)
def test_summaries_read_in_indonesian(summary: str, expected: str) -> None:
    assert change_text(summary, "id") == expected


def test_english_plans_keep_the_summary_without_its_full_stop() -> None:
    assert change_text('New lane "HRD".', "en") == 'New lane "HRD"'


def test_a_summary_no_pattern_matches_stays_whole_in_english() -> None:
    # Half a translation would mislead more than the original sentence.
    summary = 'Message "Invoice" was added.'
    assert change_text(summary, "id") == 'Message "Invoice" was added'
