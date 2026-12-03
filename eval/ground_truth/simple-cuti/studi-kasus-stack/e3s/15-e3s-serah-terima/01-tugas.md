# Tugas untuk implementor: rencana serah terima (XOR-AND)

Teks yang diberikan ke implementor, ditulis dari BPMN baru saja (tanpa plan), ditambah bagian umum
di `../README-tugas-umum.md`.

---

Perubahan di L2 "Permintaan cuti":

- Setelah keputusan "Cuti disetujui?" bercabang **Disetujui**, proses masuk ke blok paralel
  (AND). Dua task di dalamnya wajib selesai sebelum proses lanjut ke "Lihat keputusan cuti":
  - "Catat cuti disetujui" (Sistem, sudah ada);
  - task baru **"Isi rencana serah terima"** (Karyawan, user task). Note: *Rencana serah terima
    menyebut siapa yang menggantikan dan pekerjaan apa yang diserahkan. Cuti baru final setelah
    rencana ini diisi.*
- Cabang **Ditolak** tidak berubah: "Catat penolakan cuti".
