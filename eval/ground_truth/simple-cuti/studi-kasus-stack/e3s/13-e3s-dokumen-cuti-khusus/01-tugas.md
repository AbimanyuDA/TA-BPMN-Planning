# Tugas untuk implementor: dokumen cuti khusus (XOR-OR)

Teks yang diberikan ke implementor, ditulis dari BPMN baru saja (tanpa plan), ditambah bagian umum
di `../README-tugas-umum.md`.

---

Perubahan di L2 "Permintaan cuti":

- Setelah "Ajukan permintaan cuti" ada keputusan baru **"Jenis cuti?"** (lane Karyawan):
  - **Tahunan** (default) → task baru **"Periksa jadwal tim"** (Sistem, service task). Note:
    *Menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama. Tidak menolak
    pengajuan.*
  - **Khusus** (`jenis == "khusus"`) → blok inklusif (OR): satu atau lebih dari tiga task baru
    (lane Karyawan), masing-masing dengan kondisinya:
    - **"Unggah surat dokter"** (`lampiran_sakit`);
    - **"Unggah surat keterangan"** (`lampiran_urusan_resmi`);
    - **"Unggah undangan acara"** (`lampiran_acara_keluarga`).
- Kedua cabang bertemu lagi sebelum "Tinjau permintaan cuti". Langkah setelahnya tidak berubah.
