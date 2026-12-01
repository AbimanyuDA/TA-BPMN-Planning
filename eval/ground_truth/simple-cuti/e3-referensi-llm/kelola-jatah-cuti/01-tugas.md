# Tugas untuk LLM implementor (Jalur B)

Teks ini yang diberikan ke LLM yang mengimplementasikan fitur. Isinya hanya perubahan BPMN dari
draft planner (ringkasan diff planner dan note pada diagram), tanpa apa pun dari plan. BPMN baru
ada di repo yang sama, commit `bpmn-baru`.

---

Repo ini adalah aplikasi Simple Cuti (Go + PostgreSQL, Next.js). Proses bisnisnya digambar ulang;
BPMN baru ada di `docs/bpmn/`. Implementasikan perubahan kode yang dibutuhkan supaya aplikasi
mengikuti BPMN baru. Ikuti struktur kode yang sudah ada (domain → application → adapter), tambahkan
migrasi untuk perubahan database, dan tes untuk setiap aturan baru. Semua tes harus lulus.

Perubahan prosesnya:

1. **Subproses baru "Kelola jatah cuti"** (L0 mendapat pilihan baru "Tetapkan jatah", L1, L2).
   Jatah cuti tahunan: satu jatah per karyawan per tahun. Menetapkan ulang mengganti jatah lama;
   riwayatnya tetap disimpan. Mengumumkan jatah ke karyawan dilakukan di luar aplikasi.

2. **L3 "Tetapkan jatah tahunan"** (lane HRD dan Sistem, proses baru):
   HRD membuka pengaturan jatah → HRD mengisi jatah tiap karyawan untuk tahun ini → Sistem memeriksa
   peran dan jumlah jatah (hanya pengguna berperan HRD; jatah 0 sampai 30 hari per karyawan per
   tahun) → keputusan "Jatah boleh disimpan?":
   - bukan HRD → "Tolak: hanya HRD yang boleh menetapkan jatah";
   - jumlah salah → "Minta HRD memperbaiki jumlah";
   - ya → "Simpan jatah tahun ini" (menyimpan ulang mengganti jatah lama untuk tahun yang sama;
     perubahan dicatat di riwayat) → "Catat riwayat perubahan jatah" → HRD melihat hasil
     penyimpanan → jatah tersimpan.

3. **L3 "Lihat sisa cuti"** (lane Karyawan dan Sistem, proses baru):
   Karyawan membuka halaman cuti → Sistem menghitung sisa cuti tahun ini (sisa = jatah tahun ini
   dikurangi cuti yang sudah disetujui dan yang masih menunggu; karyawan tanpa jatah: sisa 0) →
   karyawan melihat sisa cuti.

4. **L2 "Permintaan cuti"** (proses yang sudah ada):
   - Task baru "Periksa sisa cuti" (Sistem) di antara "Ajukan permintaan cuti" dan "Tinjau
     permintaan cuti". Sisa cuti = jatah cuti tahun tanggal mulai dikurangi cuti yang sudah
     disetujui dan yang masih menunggu di tahun itu. Karyawan tanpa jatah dianggap sisa 0.
   - Keputusan baru "Sisa cuti cukup?": "Cukup" (jumlah hari <= sisa cuti) lanjut ke "Tinjau
     permintaan cuti"; selain itu "Tidak cukup" ke task baru "Tolak pengajuan otomatis" (Sistem):
     pengajuan tetap tersimpan, lalu langsung berstatus Ditolak dengan catatan "Sisa cuti tidak
     cukup". Atasan tidak perlu meninjaunya; karyawan melihatnya di daftar "Permintaan saya".
   - Note "Ajukan permintaan cuti" bertambah: formulir menampilkan sisa cuti tahun ini sebelum
     karyawan mengajukan.
   - "Pengajuan cuti selesai" pindah dari lane Karyawan ke Sistem.
