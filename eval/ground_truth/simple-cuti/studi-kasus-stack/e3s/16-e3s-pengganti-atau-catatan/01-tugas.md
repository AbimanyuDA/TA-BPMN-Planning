# Tugas untuk implementor: pengganti atau catatan untuk tim (XOR-OR)

Teks yang diberikan ke implementor, ditulis dari BPMN baru saja (tanpa plan), ditambah bagian umum
di `../README-tugas-umum.md`.

---

Perubahan di L2 "Permintaan cuti":

- Setelah keputusan "Cuti disetujui?" bercabang **Disetujui**, proses masuk ke blok inklusif (OR)
  di lane Atasan. Note: *Saat menyetujui, atasan menunjuk pengganti, menulis catatan untuk tim,
  atau keduanya. Paling tidak salah satu.* Dua task baru (Atasan, user task), masing-masing
  dengan kondisinya:
  - **"Tunjuk pengganti tugas"** (`ada_pengganti`). Note: *Pengganti adalah karyawan lain, bukan
    pemohon.*
  - **"Tulis catatan untuk tim"** (`ada_catatan_tim`).
- Setelah blok inklusif selesai, proses lanjut ke "Catat cuti disetujui" (Sistem, sudah ada), lalu
  ke "Lihat keputusan cuti" seperti sebelumnya.
- Cabang **Ditolak** tidak berubah: "Catat penolakan cuti".
