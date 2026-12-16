# Tugas untuk implementor: peninjau pengganti (XOR-OR)

Teks yang diberikan ke implementor, ditulis dari BPMN baru saja (tanpa plan), ditambah bagian umum
di `../README-tugas-umum.md`.

---

Perubahan di L2 "Permintaan cuti":

- Setelah "Ajukan permintaan cuti", proses melewati keputusan baru **"Atasan berhalangan?"** (lane
  Karyawan). Note: *Karyawan menandai saat mengajukan bila atasannya sedang berhalangan.*
  - Cabang **Tidak** (default) ke "Tinjau permintaan cuti" (Atasan) seperti sebelumnya.
  - Cabang **Ya** (`atasan_berhalangan`) masuk ke blok inklusif (OR, lane Karyawan). Note:
    *Karyawan memilih peninjau pengganti: atasan pengganti, HRD, atau keduanya. Paling sedikit
    satu.* Setiap task yang dipilih wajib selesai sebelum blok ditutup:
    - **"Tinjau sebagai atasan pengganti"** (Atasan, user task, bila `pilih_atasan_pengganti`).
      Note: *Atasan pengganti adalah atasan yang dipilih karyawan saat mengajukan.*
    - **"Tinjau oleh HRD"** (HRD, user task, bila `pilih_hrd`). Note: *Dilakukan oleh pengguna
      berperan HRD.*
- Kedua cabang bertemu lagi sebelum "Cuti disetujui?". Note baru pada keputusan itu: *Bila ditinjau
  peninjau pengganti, cuti disetujui hanya jika semua peninjau yang dipilih menyetujui. Satu
  penolakan cukup untuk menolak.*
- "Catat cuti disetujui", "Catat penolakan cuti", dan "Lihat keputusan cuti" tidak berubah.
