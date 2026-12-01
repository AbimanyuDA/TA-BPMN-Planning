# Studi kasus: stack di L2 "Permintaan cuti"

Simple-Cuti tidak punya invisible task sama sekali. Karena itu, folder ini menyediakan satu model
L2 yang berisi ketiga stack (XOR-OR, AND-OR, XOR-AND), lima belas skenario perubahan, dan kunci
jawabannya untuk E1-S dan E2-S (`docs/metode-invisible-non-prime.md` bagian 7 dan 8).

Id prosesnya sama dengan Simple-Cuti (`CUTI-L2-PERMINTAAN`), jadi setiap file bisa dibuka sebagai
draft dari proses yang sudah ada di planner.

## Model

`model/l2-permintaan-cuti-stack.bpmn`, dengan lane Karyawan, Atasan, HRD, dan Sistem.

| Stack | XOR luar | Blok | Maknanya |
|---|---|---|---|
| XOR-OR | "Jenis cuti?" `GW-LV-JENIS` | `GW-LV-DOK-SPLIT/JOIN` (OR): surat dokter, surat keterangan, undangan acara | Cuti khusus melampirkan satu atau lebih dokumen. Cuti tahunan cukup diperiksa sisa cutinya |
| AND-OR | "Lebih dari 5 hari?" `GW-LV-LAMA` | `GW-LV-PANJANG-SPLIT/JOIN` (AND): verifikasi HRD dan penunjukan pengganti<br>`GW-LV-SINGKAT-SPLIT/JOIN` (OR): kabari rekan dan/atau titipkan pekerjaan | Cuti panjang wajib keduanya. Cuti singkat cukup salah satu atau keduanya |
| XOR-AND | "Cuti disetujui?" `GW-LV-DECISION` | `GW-LV-SETUJU-SPLIT/JOIN` (AND): catat cuti disetujui dan tandai di kalender tim | Cuti yang disetujui dicatat dan ditandai di kalender, keduanya wajib. Penolakan cukup dicatat |

Setiap stack hanya satu tingkat. Model ini juga tidak berisi skip maupun τ penghubung, jadi yang
diukur hanya stack. Stack bersarang sudah dites terpisah di
`backend/tests/unit/test_stack_labels.py`.

Model ini punya 8 τ non-prime. XOR-OR dan XOR-AND masing-masing punya satu τ di sisi SPLIT dan
satu di sisi JOIN. AND-OR punya dua di setiap sisi, satu per blok.

`model/l2-permintaan-cuti-asli.bpmn` adalah L2 Simple-Cuti apa adanya, tanpa stack, sebagai
baseline skenario 00.

## Skenario

Baseline skenario 00 adalah model asli. Baseline skenario lain adalah model studi kasus. Draft
setiap skenario ada di folder skenario itu.

| Skenario | Perubahan BPMN | Perubahan stack yang benar |
|---|---|---|
| 00 | L2 Simple-Cuti diganti model studi kasus | `STACK_FORMED` di ketiga XOR |
| 01 | Blok dokumen OR menjadi AND: semua dokumen wajib | `STACK_TYPE_CHANGED` XOR-OR → XOR-AND |
| 02 | "Unggah undangan acara" dihapus | `STACK_BRANCH_REMOVED` |
| 03 | Blok dokumen diganti satu task "Unggah dokumen pendukung" | `STACK_DISSOLVED` |
| 04 | Pilihan baru "Melahirkan" dengan blok AND di samping blok dokumen | `STACK_COMBINED` XOR-OR → AND-OR |
| 05 | Blok cuti panjang mendapat "Serahkan rencana serah terima" | `STACK_BRANCH_ADDED` |
| 06 | Cuti singkat cukup "Kabari rekan satu tim"; blok OR hilang | `STACK_COMBINED` AND-OR → XOR-AND |
| 07 | Blok cuti singkat mendapat "Catat di jadwal tim" | `STACK_BRANCH_ADDED` |
| 08 | Blok AND setelah disetujui menjadi OR: tanda kalender jadi pilihan | `STACK_TYPE_CHANGED` XOR-AND → XOR-OR |
| 09 | Blok setelah disetujui mendapat "Potong sisa cuti" | `STACK_BRANCH_ADDED` |
| 10 | "Konfirmasi tanggal cuti" disisipkan antara keputusan dan blok AND | `STACK_DISSOLVED` |
| 11 | "Verifikasi oleh HRD" hanya diganti nama | tidak ada (kontrol untuk precision) |
| 12 | L2 asli + blok AND setelah disetujui (catat dan tandai kalender tim) | `STACK_FORMED` XOR-AND |
| 13 | L2 asli + "Jenis cuti?" dengan blok dokumen OR untuk cuti khusus | `STACK_FORMED` XOR-OR |
| 14 | L2 asli + "Lebih dari 5 hari?" dengan blok AND (HRD, pengganti) dan blok OR (kabari, titipkan) | `STACK_FORMED` AND-OR |

Skenario 12 sampai 14 juga dipakai untuk E3-S (kualitas plan), di folder `e3s/`. Baseline-nya L2
asli, jadi plannya dibandingkan dengan implementasi referensi pada kode Simple-Cuti yang ada
sekarang.

Skenario 10 perlu diperhatikan. Sisi SPLIT stack-nya hilang. Sisi JOIN tetap berupa AND join yang
langsung tersambung ke XOR join, jadi menurut aturan per pasangan gateway (bagian 4.1) τ itu tetap
τ XOR-AND sisi JOIN, hanya tanpa pasangan. Kunci mencatatnya begitu.

## Kunci jawaban

`kunci.json` ditulis tangan dari makna BPMN, bukan dari keluaran planner:

- `model.<file>.tau` dan `skenario[].tau_draft`, untuk E1-S: setiap τ non-prime ditulis sebagai
  pasangan gateway (`dari`, `ke`), dengan `jenis`, `sisi`, dan `pasangan` (pasangan gateway τ di
  sisi seberang, atau `null`);
- `skenario[].perubahan`, untuk E2-S: perubahan stack ditulis sebagai (`jenis`, `gateway` XOR
  luar), ditambah `dari` dan `ke` untuk perubahan jenis dan penggabungan.

Saat folder ini dibuat, diff planner menghasilkan τ dan perubahan stack yang sama persis dengan
kunci di semua model dan skenario. Kunci dan kodenya ditulis oleh orang yang sama, jadi
kecocokan ini baru menunjukkan bahwa model dan kunci konsisten. Nilai metodenya baru terlihat di
eksperimen langkah 5, yaitu perbandingan dengan ablation dan kualitas plan (E3-S).

## Cara memakai

Mencoba di planner:

- **Skenario 00**: buka proyek Simple Cuti, proses "Permintaan cuti". Di tab Edit, klik
  **Open BPMN file** dan pilih `model/l2-permintaan-cuti-stack.bpmn`, lalu Save draft dan Generate plan.
- **Skenario 01 sampai 11**: baseline-nya harus model studi kasus. Planner menjadikan versi
  pertama sebuah proses sebagai baseline saat proses itu didaftarkan. Jadi buat proyek baru untuk
  kode Simple-Cuti, lalu daftarkan `model/l2-permintaan-cuti-stack.bpmn` lewat upload. Setelah
  itu buka draft skenario lewat **Open BPMN file**, lalu Save draft dan Generate plan.

Menulis ulang semua file setelah model atau skenario diubah:

    python3 buat.py

`buat.py` hanya memakai pustaka standar. Model dan setiap edit didefinisikan di satu tempat, dan
tata letak diagramnya dihitung otomatis, jadi setiap file tetap bisa dibuka di editor.
