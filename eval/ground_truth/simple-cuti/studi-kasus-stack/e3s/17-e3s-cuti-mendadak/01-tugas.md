# Tugas untuk implementor: cuti mendadak (XOR-AND)

Teks yang diberikan ke implementor, ditulis dari BPMN baru saja (tanpa plan), ditambah bagian umum
di `../README-tugas-umum.md`.

---

Perubahan di L2 "Permintaan cuti":

- Setelah "Ajukan permintaan cuti", proses melewati keputusan baru **"Cuti mendadak?"** (lane
  Sistem). Note: *Cuti mendadak bila tanggal mulai kurang dari 3 hari setelah tanggal pengajuan.*
  - Cabang **Mendadak** (`mendadak`) masuk ke blok paralel (AND). Dua task baru (Karyawan, user
    task) wajib selesai sebelum blok ditutup:
    - **"Tulis alasan cuti mendadak"**. Note: *Alasan mendadak wajib diisi, paling banyak 300
      karakter.*
    - **"Tunjuk rekan cadangan"**. Note: *Rekan cadangan adalah karyawan lain, bukan pemohon.*
  - Cabang **Tidak** (default) langsung lanjut.
- Kedua cabang bertemu lagi, lalu proses lanjut ke "Tinjau permintaan cuti" seperti sebelumnya.
- Keputusan atasan dan cabang Disetujui/Ditolak tidak berubah.
