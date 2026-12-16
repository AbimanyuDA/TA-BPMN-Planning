# Tugas untuk implementor: tindak lanjut penolakan (XOR-AND)

Teks yang diberikan ke implementor, ditulis dari BPMN baru saja (tanpa plan), ditambah bagian umum
di `../README-tugas-umum.md`.

---

Perubahan di L2 "Permintaan cuti":

- Setelah keputusan "Cuti disetujui?" bercabang **Ditolak**, proses masuk ke blok paralel (AND).
  Tiga task di dalamnya wajib selesai sebelum proses lanjut ke "Lihat keputusan cuti":
  - "Catat penolakan cuti" (Sistem, sudah ada);
  - task baru **"Jadwalkan pembicaraan"** (Atasan, user task). Note: *Tanggal pembicaraan paling
    lambat 7 hari setelah penolakan.*
  - task baru **"Tanggapi penolakan"** (Karyawan, user task). Note: *Karyawan menulis tanggapan atas
    alasan penolakan, paling banyak 500 karakter.*
- Cabang **Disetujui** tidak berubah: "Catat cuti disetujui".
