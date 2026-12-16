# Tugas untuk implementor: cuti atasan (XOR-AND)

Teks yang diberikan ke implementor, ditulis dari BPMN baru saja (tanpa plan), ditambah bagian umum
di `../README-tugas-umum.md`.

---

Perubahan di L2 "Permintaan cuti":

- Setelah "Ajukan permintaan cuti", proses melewati keputusan baru **"Pemohon seorang atasan?"**
  (lane Sistem). Note: *Atasan juga boleh mengajukan cuti. Permintaan karyawan langsung ditinjau.*
  - Cabang **Ya** (`peran_pemohon == "atasan"`) masuk ke blok paralel (AND, lane Sistem). Kedua
    task di dalamnya wajib selesai sebelum permintaan ditinjau:
    - **"Tunjuk atasan pengganti"** (Atasan, user task). Note: *Atasan yang mengajukan cuti
      menunjuk atasan lain sebagai pengganti, bukan dirinya.*
    - **"Verifikasi cuti atasan"** (HRD, user task). Note: *Dilakukan oleh pengguna berperan HRD.
      HRD boleh menulis catatan, paling banyak 300 karakter.*
  - Cabang **Tidak** (default) langsung lanjut.
- Kedua cabang bertemu lagi, lalu proses lanjut ke "Tinjau permintaan cuti" seperti sebelumnya
  (note lama tetap: *Atasan tidak boleh meninjau permintaannya sendiri.*).
- Keputusan, pencatatan, dan "Lihat keputusan cuti" tidak berubah.
