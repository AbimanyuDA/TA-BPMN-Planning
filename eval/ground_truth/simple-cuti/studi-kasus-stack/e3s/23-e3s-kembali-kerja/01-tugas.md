# Tugas untuk implementor: kembali kerja (AND-OR)

Teks yang diberikan ke implementor, ditulis dari BPMN baru saja (tanpa plan), ditambah bagian umum
di `../README-tugas-umum.md`.

---

Perubahan di L2 "Permintaan cuti":

- Setelah "Catat cuti disetujui", proses melewati keputusan baru **"Lebih dari 5 hari?"** (lane
  Sistem). Note: *Lama cuti dihitung dengan kedua ujung. Cuti yang disetujui baru selesai setelah
  kepulangan karyawan tercatat.*
  - Cabang **Ya** (`lama_cuti > 5`) masuk ke blok paralel (AND, lane Sistem). Kedua task wajib
    selesai:
    - **"Serahkan laporan kembali kerja"** (Karyawan, user task). Note: *Laporan berisi ringkasan,
      paling banyak 500 karakter, dan baru bisa dikirim mulai hari setelah tanggal selesai cuti.*
    - **"Catat kehadiran kembali"** (HRD, user task). Note: *Dilakukan oleh pengguna berperan HRD.
      HRD mengisi tanggal masuk kembali.*
  - Cabang **Tidak** (default) masuk ke blok inklusif (OR, lane Atasan). Note: *Saat menyetujui
    cuti 5 hari atau kurang, atasan memilih siapa yang mengonfirmasi kepulangan: karyawan, atasan,
    atau keduanya. Paling sedikit satu.* Setiap task yang dipilih wajib selesai:
    - **"Konfirmasi kembali bekerja"** (Karyawan, user task, bila `konfirmasi_karyawan`).
    - **"Konfirmasi kehadiran karyawan"** (Atasan, user task, bila `konfirmasi_atasan`).
- Kedua cabang bertemu lagi, lalu proses lanjut ke "Lihat keputusan cuti" seperti sebelumnya.
- Cabang **Ditolak** tidak berubah.
