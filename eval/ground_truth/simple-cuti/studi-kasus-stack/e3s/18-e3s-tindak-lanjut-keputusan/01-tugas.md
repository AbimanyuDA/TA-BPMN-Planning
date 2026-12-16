# Tugas untuk implementor: tindak lanjut keputusan (AND-OR)

Teks yang diberikan ke implementor, ditulis dari BPMN baru saja (tanpa plan), ditambah bagian umum
di `../README-tugas-umum.md`.

---

Perubahan di L2 "Permintaan cuti", di kedua cabang keputusan "Cuti disetujui?":

- Cabang **Disetujui** masuk ke blok paralel (AND). Dua task wajib selesai sebelum proses lanjut
  ke "Lihat keputusan cuti":
  - "Catat cuti disetujui" (Sistem, sudah ada);
  - task baru **"Konfirmasi kontak darurat"** (Karyawan, user task). Note: *Karyawan mengisi nama
    dan nomor telepon yang bisa dihubungi selama cuti.*
- Cabang **Ditolak** masuk ke blok inklusif (OR) di lane Atasan. Note: *Penolakan selalu dicatat.
  Atasan boleh mengusulkan tanggal lain.*
  - "Catat penolakan cuti" (Sistem, sudah ada), kondisi `selalu`;
  - task baru **"Usulkan tanggal lain"** (Atasan, user task), kondisi `ada_usulan_tanggal`. Note:
    *Tanggal usulan tidak boleh sebelum hari ini dan paling lama 30 hari, kedua ujung dihitung,
    sama seperti pengajuan.*
- Setelah blok masing-masing selesai, kedua cabang bertemu lagi di "Lihat keputusan cuti".
