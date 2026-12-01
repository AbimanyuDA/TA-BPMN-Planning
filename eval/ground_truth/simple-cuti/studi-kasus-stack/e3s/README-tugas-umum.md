Bagian ini sama untuk ketiga tugas E3-S dan ikut diberikan ke implementor.

---

Repo ini adalah aplikasi Simple Cuti (Go + PostgreSQL, Next.js). L2 "Permintaan cuti" digambar
ulang; BPMN barunya ada di `docs/bpmn/pengajuan-cuti/level-2/l2-permintaan-cuti.bpmn`.
Implementasikan perubahan kode yang dibutuhkan supaya aplikasi mengikuti BPMN baru. Ikuti struktur
kode yang sudah ada (domain → application → adapter), tambahkan migrasi untuk perubahan database,
dan tes untuk setiap aturan baru. Semua tes harus lulus.
