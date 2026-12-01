# Skenario 03: aturan sisa cuti di note (L2)

Sama seperti skenario 02, tapi mengikuti aturan dosen: tidak ada lingkaran kosong, dan aturannya
ditulis sebagai **note** di task yang bersangkutan, bukan di kontrak JSON. Baseline-nya
`Simple-Cuti/docs/bpmn/pengajuan-cuti/level-2/l2-permintaan-cuti.bpmn`; file di folder ini adalah draft-nya.

```
[LV-001 Ajukan] → [LV-005 Periksa sisa cuti] → <Sisa cuti cukup?>
   ├ Cukup → [Tinjau] → <Cuti disetujui?> → [Catat disetujui | Catat penolakan] → <join>
   │                                         → [LV-007 Lihat keputusan cuti] ┐   (sudah ada di baseline)
   └ Tidak cukup → [LV-006 Tolak pengajuan otomatis] ───────────────────────┴→ <join> → selesai
```

Note yang ditambahkan atau diubah:

- LV-001 (diubah): "… Formulir menampilkan sisa cuti tahun ini sebelum karyawan mengajukan."
- LV-005: "Sisa cuti = jatah cuti tahun tanggal mulai dikurangi cuti yang sudah disetujui dan yang
  masih menunggu di tahun itu. Karyawan tanpa jatah dianggap sisa 0."
- LV-006: "Pengajuan tetap tersimpan, lalu langsung berstatus Ditolak dengan catatan 'Sisa cuti
  tidak cukup'. Atasan tidak perlu meninjaunya; karyawan melihatnya di daftar 'Permintaan saya'."

Versi pertama skenario ini menyisipkan task pengisi "Kirim respons keputusan ke atasan" di antara
dua gateway dan menempel note tampilan sisa cuti di task akhir. Plan-nya lalu menganggap keduanya
fitur baru (delapan pertanyaan terbuka tentang task pengisi itu). Pelajarannya: planner mengikuti
diagram dengan setia, jadi setiap task harus punya padanan nyata, dan note harus menempel di task
yang benar. Sekarang "Lihat keputusan cuti", yang memang sudah ada di kode, berada di antara kedua
gateway.

## Plan yang benar

Sama dengan skenario 02 (`../skenario-02-aturan-sisa-cuti-digambar/README.md`), ditambah:

- sisa cuti dihitung dari cuti APPROVED **dan** SUBMITTED, dan karyawan tanpa baris jatah = sisa 0
  (keduanya tertulis di note LV-005, jadi tidak boleh muncul sebagai pertanyaan terbuka);
- note di LV-001 berarti route + tampilan sisa cuti di formulir;
- LV-007 tidak berubah perilakunya, hanya letaknya di diagram.
