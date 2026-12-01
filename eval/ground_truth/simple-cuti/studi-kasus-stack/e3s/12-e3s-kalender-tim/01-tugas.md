# Tugas untuk implementor: kalender tim (XOR-AND)

Teks yang diberikan ke implementor, ditulis dari BPMN baru saja (tanpa plan), ditambah bagian umum
di `../README-tugas-umum.md`.

---

Perubahan di L2 "Permintaan cuti":

- Setelah keputusan "Cuti disetujui?" bercabang **Disetujui**, proses masuk ke blok paralel
  (AND). Dua task di dalamnya wajib selesai sebelum proses lanjut ke "Lihat keputusan cuti":
  - "Catat cuti disetujui" (Sistem, sudah ada);
  - task baru **"Tandai di kalender tim"** (Sistem, service task). Note: *Kalender tim
    menampilkan cuti yang sudah disetujui per tanggal, untuk semua karyawan.*
- Cabang **Ditolak** tidak berubah: "Catat penolakan cuti".
