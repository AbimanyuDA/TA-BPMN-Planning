# Tugas untuk implementor: persiapan berangkat (XOR-OR)

Teks yang diberikan ke implementor, ditulis dari BPMN baru saja (tanpa plan), ditambah bagian umum
di `../README-tugas-umum.md`.

---

Perubahan di L2 "Permintaan cuti":

- Setelah "Catat cuti disetujui", proses melewati keputusan baru **"Cuti 5 hari atau lebih?"** (lane
  Sistem). Note: *Lama cuti dihitung dengan kedua ujung, sama seperti pengajuan.*
  - Cabang **Ya** (`lama_cuti >= 5`) masuk ke blok inklusif (OR, lane Karyawan). Note: *Karyawan
    memilih persiapan yang perlu ia lakukan, paling sedikit satu.* Setiap task yang dipilih wajib
    selesai sebelum blok ditutup:
    - **"Kembalikan barang inventaris"** (Karyawan, user task, bila `ada_inventaris`). Note:
      *Karyawan menulis barang yang dikembalikan, paling banyak 200 karakter.*
    - **"Alihkan surel kantor"** (Karyawan, user task, bila `perlu_alih_surel`). Note: *Surel
      dialihkan ke satu karyawan lain, bukan pemohon.*
  - Cabang **Tidak** (default) langsung lanjut.
- Kedua cabang bertemu lagi, lalu proses lanjut ke "Lihat keputusan cuti" seperti sebelumnya.
- Cabang **Ditolak** tidak berubah.
