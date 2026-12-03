# Metode graf untuk invisible non-prime task

Spesifikasi metode untuk judul TA *"Pengembangan Metode Graf untuk Perencanaan Perubahan Perangkat
Lunak Berdasarkan Model Proses yang Mengandung Invisible Non-Prime Task"*. Dokumen ini menjadi
acuan implementasi, dan isinya disusun agar bisa dipindahkan ke Bab 2 (dasar teori) dan Bab 3
(metodologi).

Setiap bagian ditandai sumbernya:

- **[Sumber]**: diambil dari paper, dengan rujukan.
- **[Usulan]**: kontribusi TA ini, yaitu adaptasi dari penemuan dan penggabungan model
  (*discovery/merging*) ke perencanaan perubahan perangkat lunak.
- **[Perlu diputuskan]**: pilihan lingkup yang perlu disepakati dengan pembimbing.

## 0. Pembagian kerja

Topik invisible task dibagi dua TA:

| Kasus | Jenis | PIC |
|---|---|---|
| Redo, switch, skip | Invisible **prime** task | Haqi |
| Non free choice (NFC) | Konstruksi pilihan yang bergantung pada pilihan sebelumnya | Haqi |
| **XOR–OR stack, AND–OR stack, XOR–AND stack** | Invisible **non-prime** task | **Bima (TA ini)** |

Akibatnya bagi dokumen ini:

- **Sistem** boleh tetap menangani prime task dan NFC bila prosesnya mengandung keduanya. Skip dan
  redo sudah ada di kode dan dipertahankan, supaya planner tetap benar untuk BPMN apa pun.
- **TA ini** (kontribusi, evaluasi, dan klaim di buku) **hanya** untuk tiga stack non-prime.
- Prime task dan NFC disebut hanya sejauh bersinggungan: cara membedakannya dari non-prime, dan
  apa yang terjadi bila keduanya muncul bersamaan.
- Haqi mengerjakan TA-nya di aplikasi sendiri, jadi label τ (bagian 4.2) ditentukan oleh TA ini.
  Yang perlu dijaga hanya **istilahnya**: *prime* (skip, redo, switch), *non-prime*, dan *NFC*
  dipakai dengan arti yang sama di kedua buku, mengikuti paper Bu Kelly (Sungkono dkk.).

## 1. Posisi riset

Penelitian Sungkono dkk. membentuk invisible non-prime task saat **menemukan** model dari event
log (GAITN, 2023) dan saat **menggabungkan** varian model (JUTI, 2026). TA ini memakai bentuk yang
sama pada **model rancangan**, yaitu BPMN yang digambar pengguna, lalu menanyakan apa yang harus
berubah di kode ketika struktur tersebut berubah. Pada graf yang sudah ada, kontribusinya ada
di tiga hal:

1. **Pengenalan dan pelabelan** invisible non-prime task beserta jenis stack-nya pada graf
   aktivitas dari BPMN (bagian 4).
2. **Taksonomi perubahan** yang terjadi pada struktur stack antara baseline dan draft (bagian 5).
3. **Aturan dampak** yang menurunkan kebutuhan perubahan kode dari setiap perubahan stack secara
   deterministik, sebelum LLM menulis plan (bagian 6).

### Draft rumusan masalah

1. Bagaimana merepresentasikan invisible non-prime task untuk stacked branching XOR–AND, XOR–OR,
   dan AND–OR dalam graf aktivitas, sehingga perubahan pada struktur tersebut dapat dideteksi
   dengan tepat?
2. Bagaimana menurunkan kebutuhan perubahan perangkat lunak dari perubahan struktur tersebut
   secara deterministik?
3. Seberapa besar pengaruh penanganan invisible non-prime task terhadap ketepatan deteksi
   perubahan dan kelengkapan rencana perubahan, dibandingkan tanpa penanganan tersebut?

## 2. Istilah [Sumber]

| Istilah | Arti | Rujukan |
|---|---|---|
| Graf aktivitas | G := (Y, S), dengan Y himpunan aktivitas dan S ⊆ Y × Y × Z, Z = {SEQUENCE, XOR, AND, OR}. Gateway tidak menjadi node, melainkan label pada edge dengan peran SPLIT atau JOIN. | JUTI 2026 §2.2–2.3 |
| Invisible task | Aktivitas semu (τ) tanpa nama yang disisipkan agar model menggambarkan kondisi yang tidak bisa dinyatakan dengan sequence dan branching saja | JUTI 2026 §1 |
| Invisible **prime** task | τ untuk kondisi *skip*, *redo*, dan *switch* | GAITN 2023 §1; JUTI 2026 §1 |
| Invisible **non-prime** task | τ untuk **stacked branching**, yaitu percabangan yang langsung bertumpuk pada percabangan lain. Kondisi ini tidak bisa digambarkan dengan invisible prime task. | JUTI 2026 §1 dan §2.3 |
| Stacked branching (IT-SBR) | Relasi XOR yang langsung diikuti relasi AND atau OR. τ disisipkan untuk memperjelas posisi percabangan yang bertumpuk. | GAITN 2023 §1 dan §2.3 |
| IT-SBR-NFC | IT-SBR yang bertemu konstruksi *non-free choice* (pilihan yang bergantung pada pilihan sebelumnya) | GAITN 2023 §2.3 |

Rujukan lengkap:

- Sungkono, Sarno, Onggo & Haykal (2023), *Enhancing model quality and scalability for mining
  business processes with invisible tasks in non-free choice*, JKSU-CIS 35, 101741 (**GAITN**).
- Sungkono, Sarno, Dewi & Hitam (2026), *Enhancing the Quality of Merged Process Models by
  Addressing Invisible Task*, JUTI 24(1), 119–131 (**JUTI**).
- Sungkono, Sarno, Amadea & Irbah (2021), *Graph-Based Process Model Discovery for Mining
  Invisible Non-Prime Tasks in Hybrid Choice-Parallel Relationships*, IJIES 14(3), 425–434.
  Dirujuk oleh JUTI untuk definisi non-prime; **belum ada di folder Docs**, sebaiknya dicari dan
  dibaca.

## 3. Tiga jenis stack [Sumber]

Bentuk berikut mengikuti Algorithm 1 JUTI (baris 10–32) dan Algorithm 2 GAITN. Sisi JOIN adalah
cerminan sisi SPLIT ("with the reverse relationship", Algorithm 1 baris 33–37).

### 3.1 XOR–AND

Sebuah pilihan, yang salah satu cabangnya adalah sekumpulan aktivitas paralel yang semuanya wajib.

```
SPLIT:  (a, τ, XOR-SPLIT), (τ, {b1..bn}, AND-SPLIT), (a, c, XOR-SPLIT)
JOIN:   ({b1..bn}, τ', AND-JOIN), (τ', d, XOR-JOIN), (c, d, XOR-JOIN)
```

Jejak yang sah: `a → c → d` atau `a → b1 → b2 → d` (urutan b bebas). Tanpa τ, model tidak bisa
membedakan "pilih salah satu" dari "kerjakan semua". GAITN menunjukkan α# membuat R bisa paralel
dengan A dan O, padahal itu tidak boleh (GAITN Fig. 1).

### 3.2 XOR–OR

Sebuah pilihan, yang salah satu cabangnya adalah *multi-choice*: satu atau lebih aktivitas boleh
dikerjakan.

```
SPLIT:  (a, τ, XOR-SPLIT), (τ, {b1..bn}, OR-SPLIT), (a, c, XOR-SPLIT)
JOIN:   ({b1..bn}, τ', OR-JOIN), (τ', d, XOR-JOIN), (c, d, XOR-JOIN)
```

Contoh dari sumber: penanganan limbah medis padat, yaitu pilih jenis limbah (XOR), dan untuk
limbah patologis-infeksius, masukkan ke satu atau dua tempat (OR) (GAITN §2.3; JUTI Fig. 9).

### 3.3 AND–OR

Sebuah pilihan antara **blok paralel** dan **blok multi-choice**. Bentuk ini menyisipkan **dua** τ
di bawah satu XOR (JUTI Algorithm 1 baris 24–32):

```
SPLIT:  (a, τ1, XOR-SPLIT), (a, τ2, XOR-SPLIT), (τ1, {b1..bn}, AND-SPLIT), (τ2, {c1..cm}, OR-SPLIT)
JOIN:   ({b..}, τ1', AND-JOIN), ({c..}, τ2', OR-JOIN), (τ1', d, XOR-JOIN), (τ2', d, XOR-JOIN)
```

> **Catatan penting.** AND–OR **bukan** "AND yang langsung disambung OR". Menurut JUTI, AND–OR
> adalah XOR yang cabang-cabangnya berupa blok AND dan blok OR. Di GAITN, semua stacked branching
> berawal dari XOR ("a XOR relationship is followed by AND/OR relationships"). Definisi ini perlu
> dikutip persis di Bab 2 karena mudah tertukar.

## 4. Pengenalan stack pada graf dari BPMN [Usulan]

GAITN dan JUTI membentuk τ dari event log atau dari dua varian model. Di TA ini, masukannya BPMN,
sehingga stacked branching terlihat langsung sebagai **gateway yang tersambung ke gateway lain
tanpa aktivitas di antaranya**.

### 4.1 Aturan pengenalan

Untuk setiap flow g1 → g2 antara dua gateway:

| g1 (peran) | g2 (peran) | Hasil |
|---|---|---|
| XOR (SPLIT) | AND (SPLIT) | τ non-prime, stack **XOR–AND**, sisi SPLIT |
| XOR (SPLIT) | OR (SPLIT) | τ non-prime, stack **XOR–OR**, sisi SPLIT |
| AND (JOIN) | XOR (JOIN) | τ non-prime, stack **XOR–AND**, sisi JOIN |
| OR (JOIN) | XOR (JOIN) | τ non-prime, stack **XOR–OR**, sisi JOIN |
| XOR SPLIT yang punya τ XOR–AND **dan** τ XOR–OR | | Kedua τ ditandai sebagai satu stack **AND–OR** (pasangan τ1/τ2) |
| SPLIT dan JOIN dengan tipe sama, flow langsung | | τ **prime** *skip* (lingkup Haqi; sudah ada di kode) |
| flow balik (loop) | | τ **prime** *redo* (lingkup Haqi; sudah ada di kode) |
| pasangan lain (AND→XOR, OR→AND, XOR→XOR, …) | | τ **penghubung**, diberi nama sesuai pasangannya (misalnya *penghubung AND–XOR*); bukan non-prime, tanpa aturan dampak |

Gateway yang sekaligus JOIN dan SPLIT ("mixed gateway") dipecah menjadi JOIN, τ, dan SPLIT. Ini
**normalisasi struktur**, bukan stacked branching, jadi diberi jenis tersendiri (`mixed`) agar
tidak tercampur dengan non-prime.

**Kenapa ada τ penghubung.** Dalam G := (Y, S), gateway hanya label pada edge, sehingga dua gateway
yang tersambung langsung tetap butuh satu node di antaranya. Namun menurut paper Bu Kelly, yang
disebut invisible non-prime task hanyalah stacked branching yang **berawal dari XOR** (XOR lalu
AND/OR, dan cerminannya di sisi JOIN). GAITN bahkan mencatat bahwa AND yang diikuti XOR bisa
ditemukan tanpa invisible task. Jadi τ untuk pasangan lain dinamai sesuai pasangannya, dengan
gaya penamaan yang sama dengan ketiga stack, tetapi tidak dihitung sebagai non-prime dan tidak
diberi aturan dampak. Di buku cukup disebut sebagai batasan.

### 4.2 Label τ

Setiap τ non-prime membawa:

| Atribut | Isi | Contoh |
|---|---|---|
| `invisible_kind` | `non_prime` (TA ini); `connector` (penghubung pasangan lain); `mixed` (normalisasi); `skip`, `redo`, `switch` (prime) | `non_prime` |
| `stack` | `XOR-AND`, `XOR-OR`, `AND-OR` (hanya untuk `non_prime`) | `XOR-AND` |
| `pair` | pasangan gateway asal, untuk semua τ antar-gateway | `XOR-AND`, `AND-XOR` |
| `side` | `SPLIT` atau `JOIN` | `SPLIT` |
| `outer` / `inner` | id gateway luar (XOR) dan dalam (AND/OR) di BPMN | `GW-PANJANG`, `GW-PARALEL` |
| `partner` | τ pasangan di sisi seberang (SPLIT ↔ JOIN), bila ditemukan | `tau:GW-PARALEL-J>GW-PANJANG-J` |
| `parent` | τ stack yang membungkusnya, bila stack ini bersarang (bagian 4.4) | `tau:GW-PANJANG>GW-PARALEL` |

Dengan label ini, setiap τ dapat ditelusuri kembali ke dua gateway BPMN yang membentuknya, dan
perubahan pada jenis stack dapat dibandingkan secara langsung.

### 4.3 Pseudo-code

```
untuk setiap flow (g1 → g2) dengan g1, g2 gateway:
    τ ← invisible baru antara g1 dan g2
    jika flow adalah loop               → τ.kind ← redo
    lain jika g1 split, g2 join, tipe sama → τ.kind ← skip
    lain jika (g1, g2) ∈ {(XOR-SPLIT, AND-SPLIT), (AND-JOIN, XOR-JOIN)}
                                        → τ.kind ← non_prime, τ.stack ← XOR-AND
    lain jika (g1, g2) ∈ {(XOR-SPLIT, OR-SPLIT), (OR-JOIN, XOR-JOIN)}
                                        → τ.kind ← non_prime, τ.stack ← XOR-OR
    lain                                → τ.kind ← connector, τ.pair ← "<g1>-<g2>"
untuk setiap XOR split x:
    jika x punya τ XOR-AND dan τ XOR-OR sebagai anak → tandai keduanya stack ← AND-OR
pasangkan τ sisi SPLIT dengan τ sisi JOIN yang menutup blok yang sama → partner
```

### 4.4 Stack bersarang

Stack bersarang adalah stack yang berada **di dalam** blok stack lain. Contohnya:

```
"Cuti lebih dari 5 hari?" (XOR)
 ├─ tidak → Setujui oleh atasan
 └─ ya → τ1 → paralel (AND)                  ← stack XOR–AND
          ├─ Verifikasi oleh HRD
          └─ "Perlu dokumen?" (XOR)
               ├─ tidak → (lewat)
               └─ ya → τ2 → satu atau lebih (OR)   ← stack XOR–OR di dalam blok AND
                        ├─ Unggah surat dokter
                        └─ Unggah surat keterangan
```

Paper Bu Kelly **tidak membahas** kasus bersarang; semua contohnya satu tingkat. Namun aturannya
bekerja per pasangan gateway, sehingga τ2 tetap dikenali sebagai XOR–OR tanpa aturan tambahan.
Yang perlu ditambahkan hanyalah atribut `parent` (τ stack yang membungkusnya), supaya aturan dampak
tahu bahwa status sinkronisasi XOR–OR berada di dalam cabang paralel XOR–AND.

## 5. Taksonomi perubahan stack [Usulan]

Perubahan dideteksi dengan membandingkan himpunan τ non-prime baseline dan draft. τ dipasangkan
lewat gateway BPMN-nya, atau lewat tetangga bila id gateway berubah karena diagram digambar ulang.
Tetangga dicocokkan persis lebih dulu. Bila tidak ada yang cocok persis (cabang ditambah atau dihapus
pada diagram yang digambar ulang), τ dengan jenis, stack, dan sisi yang sama dipasangkan lewat indeks
Jaccard tetangganya, asal pendahulu dan penerusnya sama-sama beririsan dan pasangannya saling
terbaik. Mekanisme pemasangan ini ada di `diff/matcher.py`.

| Kode | Terjadi bila | Contoh di Simple-Cuti |
|---|---|---|
| `STACK_FORMED` | Di draft ada τ non-prime yang tidak ada di baseline: gateway baru langsung menempel gateway lain, atau task di antara dua gateway dihapus | Cabang "cuti panjang" yang tadinya satu task diganti blok paralel |
| `STACK_DISSOLVED` | τ non-prime baseline hilang di draft: task disisipkan di antara dua gateway, atau blok dalamnya dihapus | Ditambah "Catat alasan cuti panjang" sebelum blok paralel |
| `STACK_TYPE_CHANGED` | τ berpasangan, tetapi jenis stack berubah (XOR–AND ↔ XOR–OR) karena tipe gateway dalam diganti | Persetujuan atasan **dan** HRD (AND) diubah menjadi atasan **dan/atau** HRD (OR) |
| `STACK_BRANCH_ADDED` / `_REMOVED` | Stack tetap, tetapi blok dalamnya mendapat atau kehilangan cabang | Ditambah verifikasi direksi di blok paralel |
| `STACK_COMBINED` | XOR yang tadinya punya satu blok (XOR–AND atau XOR–OR) kini punya keduanya, sehingga menjadi AND–OR, atau sebaliknya | Ditambah pilihan "cuti khusus" dengan lampiran opsional di samping blok paralel |

Perubahan biasa di dalam blok (misalnya mengganti nama task di cabang AND) tetap dideteksi oleh
aturan atomik yang sudah ada. Taksonomi di atas hanya menambahkan **makna struktur** di atasnya.

## 6. Aturan dampak per stack [Usulan]

Setiap perubahan stack menambahkan butir checklist yang **wajib dijawab plan**: ditangani oleh
sebuah langkah, atau dinyatakan tidak berlaku dengan alasan. Formatnya sama dengan checklist yang
sudah ada (`rules/impact_templates.py`). Aturan ini deterministik dan tidak ditebak model.

| Stack | Makna bagi perangkat lunak | Butir checklist |
|---|---|---|
| **XOR–AND** | Setelah keputusan, beberapa pekerjaan wajib berjalan paralel, dan proses baru boleh lanjut setelah **semuanya** selesai | `state.sync_all`: status yang menunggu semua cabang paralel selesai<br>`usecase.guard`: syarat masuk cabang paralel (kondisi XOR)<br>`usecase.complete_each`: setiap cabang punya aksi penyelesaian sendiri<br>`api.parallel`: endpoint per cabang, atau satu endpoint dengan peran<br>`ui.progress`: tampilan cabang mana yang sudah dan belum selesai<br>`usecase.after_block`: langkah sesudah blok menolak dijalankan selama ada cabang yang belum selesai<br>`test.branches`: tes cabang XOR lain, tes semua cabang AND selesai, tes satu cabang belum selesai |
| **XOR–OR** | Setelah keputusan, satu atau lebih pekerjaan opsional dipilih, dan proses lanjut setelah **cabang yang dipilih** selesai | `state.record_chosen`: penyimpanan cabang mana yang dipilih<br>`state.sync_chosen`: status yang menunggu sampai semua cabang terpilih selesai<br>`usecase.choose`: aturan pemilihan (minimal satu, kombinasi yang sah)<br>`usecase.after_block`: langkah sesudah blok menolak dijalankan selama ada cabang terpilih yang belum selesai<br>`api.choice`: request membawa pilihan cabang<br>`ui.choice`: pengguna bisa memilih lebih dari satu<br>`test.combinations`: tes satu cabang, beberapa cabang, dan pilihan kosong |
| **AND–OR** | Keputusan memilih antara blok wajib-paralel dan blok opsional; kedua blok bertemu lagi di XOR join | Gabungan butir XOR–AND dan XOR–OR untuk bloknya masing-masing, ditambah:<br>`state.which_block`: status yang mencatat blok mana yang sedang berjalan<br>`test.blocks`: tes untuk tiap blok dan perpindahan antarblok yang tidak sah |

Untuk tiap jenis perubahan:

- **`STACK_FORMED`**: semua butir untuk jenis stack-nya.
- **`STACK_DISSOLVED`**: sinkronisasi yang lama dihapus atau dilonggarkan, dan tesnya ikut
  disesuaikan.
- **`STACK_TYPE_CHANGED`**: butir jenis stack yang baru, ditambah `state.migrate` untuk data yang
  sedang berjalan di bawah aturan lama. Contohnya, permintaan yang masih menunggu persetujuan
  kedua pihak ketika aturannya diubah menjadi salah satu pihak.
- **`STACK_BRANCH_*`**: sinkronisasi dan tes diperbarui untuk cabang yang bertambah atau
  berkurang.
- **`STACK_COMBINED`**: `state.which_block` dan `test.blocks`.

**Revisi setelah E3-S pertama (1 Des 2026).** Ada tiga aturan tambahan, semuanya turunan dari
makna stack:

- **Butir sinkronisasi wajib.** Plan tidak boleh menjawab "tidak berlaku" untuk butir yang menjadi
  inti stack-nya:
  - XOR-AND: `state.sync_all` dan `test.branches`;
  - XOR-OR: `state.sync_chosen`, `usecase.choose`, dan `test.combinations`;
  - AND-OR: gabungan keduanya, ditambah `state.which_block` dan `test.blocks`.

  Untuk perubahan lain: `state.sync_remove` (stack hilang), `state.sync_update` (cabang
  bertambah atau berkurang), dan `state.which_block` (stack digabung). Planner harus menulis
  langkahnya; kalau tidak, butir itu tercatat belum ditangani.
- **Blok tugas sistem.** Kalau semua cabang di blok adalah tugas sistem (service task, script
  task, call activity, dan sejenisnya), tidak ada orang yang menyelesaikan cabang. Karena itu
  butir progres, aksi, dan endpoint per cabang tidak dipakai. Sebagai gantinya, semua hasil cabang
  disimpan bersama dalam satu transaksi (varian `<stack>.system`).
- **Nama cabang di butir.** Butir state dan test menyebut cabang yang dimaksud. Di AND-OR, setiap
  butir menyebut cabang bloknya sendiri.

**Revisi setelah E3-S kedua (3 Des 2026, `docs/plans/m22-checklist-leaks.md`).** Rencana iterasi 2
dibaca satu per satu. Ada enam kebocoran, dan perbaikannya tidak menyebut domain mana pun:

- **"Tidak berlaku" karena kodenya belum ada.** 45 dari 223 jawaban "tidak berlaku" memakai alasan
  bahwa layar, field, atau tes itu belum ada. Prompt analis sekarang menyatakan bahwa kode yang
  dibutuhkan tetapi belum ada adalah kode yang harus dibuat. Reviewer juga diberi daftar butir
  yang dinyatakan tidak berlaku beserta alasannya.
- **Butir XOR-OR dipecah dua.** `state.record_chosen` menyimpan pilihan (*multi-choice*), dan
  `state.sync_chosen` adalah status yang menunggu cabang terpilih (*synchronizing merge*).
  Sebelumnya satu butir berbunyi "record", dan rencana menjawabnya dengan tabel tanpa status.
- **`usecase.after_block`.** Langkah sesudah blok menolak dijalankan selama blok belum selesai.
  Butir ini wajib untuk blok yang dikerjakan orang. Varian tugas sistem sudah meminta satu
  transaksi.
- **Butir state untuk perencana usecase.** Proyek tanpa folder state menyimpan aturan status di
  kode domain, jadi perencana usecase juga menerima butir state.
- **Semua butir stack menyebut cabangnya.** Untuk blok yang dikerjakan orang, `ui.choice` dan
  `api.choice` wajib.
- **`test.existing`** pada stack yang terbentuk: tes lama di jalur yang sekarang melewati blok.

Plan menyebut τ sumbernya. Misalnya: *"S4 · Status MENUNGGU_SEMUA_PERSETUJUAN (dari τ
XOR–AND GW-PANJANG→GW-PARALEL)"*. Dengan begitu, dosen penguji bisa menelusuri langkah plan
kembali ke invisible non-prime task yang melahirkannya.

## 7. Studi kasus

Simple-Cuti belum mengandung stack. Karena itu dibuat satu model L2 "Permintaan cuti" dengan id
proses yang sama (`CUTI-L2-PERMINTAAN`), di `eval/ground_truth/simple-cuti/studi-kasus-stack/`:

| Stack | XOR luar | Blok |
|---|---|---|
| XOR–OR | "Jenis cuti?" | Tahunan → *Periksa sisa cuti tahunan*. Khusus → satu atau lebih: *Unggah surat dokter*, *Unggah surat keterangan*, *Unggah undangan acara* |
| AND–OR | "Lebih dari 5 hari?" | Ya → paralel wajib: *Verifikasi oleh HRD* dan *Tunjuk pengganti tugas*. Tidak → satu atau keduanya: *Kabari rekan satu tim*, *Titipkan pekerjaan ke rekan* |
| XOR–AND | "Cuti disetujui?" | Disetujui → paralel wajib: *Catat cuti disetujui* dan *Tandai di kalender tim*. Ditolak → *Catat penolakan cuti* |

Rancangan ini berbeda dari usulan awal dalam dua hal:

- **Tidak ada cabang kosong.** Cabang "langsung tinjau" pada usulan awal adalah skip, yaitu
  invisible prime task yang menjadi lingkup Haqi. Setiap cabang XOR sekarang berisi task.
- **Tidak ada task kembar.** Usulan awal punya *Setujui oleh atasan* di dua cabang.

Dengan begitu, model hanya berisi 8 τ non-prime, tanpa skip dan tanpa τ penghubung. Dua belas
skenario perubahan dibuat dari model ini, ditambah satu skenario dari L2 Simple-Cuti asli ke model
ini. Daftarnya ada di README folder tersebut.

## 8. Evaluasi [Usulan]

Evaluasi ini menunjukkan nilai metode melalui **ablation**: sistem lengkap dibandingkan dengan
sistem yang memperlakukan semua τ sebagai `stack` generik tanpa jenis dan tanpa aturan dampak
stack. Kondisi kedua ini sama dengan keadaan kode sekarang (lihat bagian 9).

Pada kedua versi, penanganan prime task dan NFC (lingkup Haqi) **dibiarkan sama**, sehingga
selisih hasil hanya berasal dari penanganan non-prime. Skenario evaluasi sebaiknya hanya berisi
stack. Kombinasi stack dengan skip atau NFC cukup disebut sebagai batasan, atau diuji bersama Haqi
bila kedua TA memakai graf yang sama.

| Eksperimen | Mengukur | Kebenaran acuan | Metrik |
|---|---|---|---|
| **E1-S** Pembentukan graf | Jumlah, jenis stack, sisi, dan pasangan τ per model | Anotasi manual per BPMN | Precision/recall/F1 per jenis stack |
| **E2-S** Deteksi perubahan | Kode perubahan stack (bagian 5) antara baseline dan draft | Daftar perubahan yang diharapkan per skenario | Precision/recall/F1 per jenis perubahan dan per stack |
| **E3-S** Kualitas plan | Butir kunci dari implementasi referensi, dengan metode yang sama seperti `eval/ground_truth/simple-cuti/e3-referensi-llm` | Kunci jawaban dari diff implementasi | Recall/precision/F1, recall per layer (terutama state dan test), **sistem lengkap vs ablation** |

Jumlah skenario minimal: 3 stack × 3–4 jenis perubahan ≈ 10–12 skenario untuk E1-S dan E2-S, dan
satu skenario per stack untuk E3-S, masing-masing dengan beberapa kali run planner.

## 9. Kondisi implementasi sekarang

| Bagian spesifikasi | Kondisi kode (`backend/app`) |
|---|---|
| τ disisipkan untuk gateway bertumpuk | **Ada** (`bpmn/activity_graph.py::_separate_adjacent_gateways`) |
| Jenis stack, sisi, gateway luar/dalam, pasangan, induk (4.2) | **Ada** (30 Nov 2026). `Activity.stack` dan `Activity.pair` di `bpmn/activity_graph.py`; τ mixed dan τ penghubung punya jenis sendiri. Tes: `tests/unit/test_stack_labels.py`. |
| Pengenalan AND–OR sebagai pasangan τ di bawah satu XOR | **Ada** (`_mark_and_or`) |
| Signature stack di aturan gateway | **Sebagian**. `bpmn/relations.py` menghasilkan teks seperti `"XOR>OR"` (tidak membedakan sisi dan tidak mengenal AND–OR), dan tidak dipakai tahap berikutnya. |
| Pemasangan τ antarversi | **Ada** (`diff/matcher.py`, lewat gateway atau tetangga) |
| Taksonomi perubahan stack (5) | **Ada** (30 Nov 2026). `diff/stack_changes.py`: enam jenis perubahan `STACK_*`, dilaporkan di samping perubahan lain tanpa mengambil bagian komposit. Ringkasannya menyebut jenis stack dan nama cabangnya. |
| Aturan dampak stack (6) | **Sebagian** (30 Nov 2026). Checklist per jenis stack di `rules/impact_templates.py`, varian dipilih dari stack hasil akhirnya (`rules/templates.py::variant_of`). Perubahan stack sampai ke plan dengan task cabangnya sebagai konteks. Plan menyebut τ sumbernya di daftar perubahan dan di setiap langkahnya (`plans/stack_source.py`). |
| Tes | Label: XOR–AND, XOR–OR, AND–OR, bersarang, penghubung, mixed (`test_stack_labels.py`). Perubahan stack dan checklist-nya: terbentuk, hilang, hilang karena task disisipkan, AND→OR, cabang ditambah/dikurangi, digabung jadi AND–OR, tidak ada perubahan saat hanya ganti nama (`test_stack_changes.py`). |
| Skenario evaluasi berisi stack | **Ada** (30 Nov 2026). `eval/ground_truth/simple-cuti/studi-kasus-stack/`: satu model L2 dengan ketiga stack, 12 skenario, dan kunci untuk E1-S dan E2-S. Diff planner cocok dengan kunci di semua model dan skenario. |

## 10. Langkah implementasi

1. ~~Label τ (bagian 4.2) beserta tes untuk ketiga stack, sisi SPLIT dan JOIN, AND–OR, stack
   bersarang, `mixed`, dan `connector`.~~ Selesai 30 Nov 2026. Label tidak mengubah hasil E1: run dengan pencocokan τ yang tidak membedakan jenis memberi hasil identik di ke-180 baris.
2. ~~Taksonomi perubahan stack (bagian 5) di diff, beserta deskripsi yang menyebut jenis stack.~~
   Selesai 30 Nov 2026. E1 tetap identik dengan run sebelumnya.
3. ~~Aturan dampak stack (bagian 6) di checklist, dan τ sumber disebut di plan.~~ Selesai 30 Nov
   2026.
4. ~~BPMN studi kasus (bagian 7) di repo evaluasi, ditambah anotasi kebenaran untuk E1-S dan E2-S.~~
   Selesai 30 Nov 2026 (`docs/plans/m13-stack-case-study.md`).
5. ~~Mode ablation dan eksperimen E1-S, E2-S, E3-S.~~ Selesai 1 Des 2026
   (`docs/plans/m14-stack-experiments.md`). Hasil E3-S:
   `eval/ground_truth/simple-cuti/studi-kasus-stack/e3s/hasil.md`.

## 11. Keputusan lingkup

1. **NFC** adalah lingkup Haqi. TA ini menyebutnya sebagai batasan.
2. **Label τ** ditentukan sendiri, karena Haqi memakai aplikasi terpisah. Istilah prime,
   non-prime, dan NFC dijaga sama di kedua buku.
3. **Pasangan gateway lain** diberi τ *penghubung* yang dinamai sesuai pasangannya (bagian 4.1),
   tanpa aturan dampak.
4. **Definisi ketiga stack, termasuk AND–OR,** mengikuti paper Bu Kelly: JUTI 2026 Algorithm 1 dan
   GAITN 2023 Algorithm 2, dikutip persis.
5. **Stack bersarang** (bagian 4.4) dikenali otomatis. Evaluasi utama satu tingkat, ditambah satu
   tes bersarang sebagai bukti bahwa aturannya tetap berlaku.
