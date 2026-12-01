# Tugas untuk implementor: cuti panjang dan singkat (AND-OR)

Teks yang diberikan ke implementor, ditulis dari BPMN baru saja (tanpa plan), ditambah bagian umum
di `../README-tugas-umum.md`.

---

Perubahan di L2 "Permintaan cuti":

- Lane baru **HRD**.
- Setelah "Ajukan permintaan cuti" ada keputusan baru **"Lebih dari 5 hari?"** (lane Sistem):
  - **Ya** (`lama_cuti > 5`) → blok paralel (AND), keduanya wajib:
    - **"Verifikasi oleh HRD"** (lane HRD). Note: *Dilakukan oleh pengguna berperan HRD.*
    - **"Tunjuk pengganti tugas"** (lane Atasan). Note: *Pengganti adalah karyawan lain, bukan
      pemohon.*
  - **Tidak** (default) → blok inklusif (OR), satu atau keduanya (lane Karyawan):
    - **"Kabari rekan satu tim"** (`rekan_terdampak`);
    - **"Titipkan pekerjaan ke rekan"** (`pekerjaan_berjalan`).
- Kedua cabang bertemu lagi sebelum "Tinjau permintaan cuti". Langkah setelahnya tidak berubah.
