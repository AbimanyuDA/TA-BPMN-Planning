# BPMN Change Planner — Design Spec

**Tanggal:** 2026-10-14 · **Status:** disetujui per bagian dalam sesi brainstorming, menunggu review spec tertulis
**Lokasi kode:** `Final-Banget/BPMN-Mapping-Application/` (`backend/` FastAPI, `frontend/` Vite + React)
**Proyek uji:** `/Users/abimanyudans/Project/Simple-ERP` (Next.js + Go + PostgreSQL, 6 BPMN, `docs/PROCESS-MAPPING.md`)

---

## 1. Tujuan

Membangun tool yang, diberi (a) folder proyek website dan (b) BPMN yang fiturnya sudah dipetakan 1:1 ke
proyek itu, menghasilkan **rencana perubahan perangkat lunak yang detail per layer** (UI, style/CSS, API,
use case, DB, state, test) ketika BPMN diubah. Visi jangka panjang: CEO mengubah proses di BPMN → kode
ikut menyesuaikan. **Tahap ini berhenti di planning**; plan dibuat terstruktur supaya tahap code
generation berikutnya dapat memakainya langsung.

### 1.1 Kriteria berhasil

1. Proyek Simple-ERP dapat di-index (Next.js, Go, CSS, SQL, Markdown) dan dicari secara hybrid.
2. Baseline mapping 1:1 BPMN v1 ↔ kode dapat diisi manual dan/atau lewat usulan agent, lalu dikonfirmasi.
3. Mengedit BPMN di editor langsung menampilkan daftar perubahan yang dideteksi secara deterministik.
4. "Generate plan" menghasilkan plan per file + sketsa kode, setiap klaim didukung bukti dari kode, tidak
   ada path/symbol lama yang dikarang (dijaga validator).
5. Plan dapat direvisi lewat chat; setiap versi tersimpan dan dapat dibandingkan.
6. Harness evaluasi menghasilkan angka E1–E3 (§9) untuk Buku TA.

### 1.2 Di luar scope

Generate/apply kode ke repo target, login/multi-user, deployment, menjalankan repo target, menulis apa
pun ke folder repo target.

### 1.3 Keputusan yang sudah diambil

| Keputusan | Pilihan | Alasan singkat |
|---|---|---|
| Hubungan dengan `bta/` dan `BPMN-Impact-mapper/` | Mulai dari nol | Permintaan user; desain mengikuti paper di `Final-Banget/Docs/` |
| Pendekatan inti | Pipeline deterministik + agent spesialis (LangGraph) | Sesuai arahan dosen (D9): struktur dikunci aturan, LLM hanya untuk bagian bahasa alami; tiap tahap dapat dievaluasi |
| Baseline 1:1 | Manual **atau** usulan agent, keduanya dapat diedit, user mengonfirmasi | Pilihan user |
| LLM | Provider dapat diganti lewat `.env` | Fleksibel untuk eksperimen pembanding |
| Graph store | Neo4j 2026.x community (graph + full-text + vector index) | Sejalan dengan metode lab (Sungkono/Sarno memakai Neo4j + Cypher) |
| Detail plan | Langkah per file + sketsa kode, JSON terstruktur + Markdown | Siap untuk tahap code generation |
| Revisi plan | Chat revisi dengan versi | Pilihan user |
| Frontend | Vite + React + TS + Tailwind v4 (token Petrol) | Aplikasi tool tanpa kebutuhan SSR; Next.js berlebihan |
| Bahasa | UI bahasa Inggris; isi plan default bahasa Indonesia (dapat diganti) | Konsisten dengan platform lab |
| Auth | Tidak ada (tool lokal, bind localhost) | YAGNI tahap ini |
| Git | Repo sendiri di `BPMN-Mapping-Application/` | Pilihan user |

---

## 2. Landasan literatur yang dipakai langsung

| Sumber (di `Final-Banget/Docs/`) | Dipakai untuk |
|---|---|
| Sungkono, Sarno, Dewi, Hitam (2026), *Enhancing the Quality of Merged Process Models by Addressing Invisible Task*, JUTI 24(1) | Formalisme `G := (Y, S)`, `S ⊆ Y × Y × Z`, Z = {SEQUENCE, XOR, AND, OR}, gateway sebagai label edge SPLIT/JOIN; Algorithm 1 (pencocokan common activities lalu perbandingan tipe relasi) **diadaptasi dari merging menjadi change detection**; invisible task untuk skip/redo/switch dan stacked branching |
| Sungkono, Sarno, Onggo, Haykal (2023), *GAITN*, JKSU-CIS 35 | Definisi invisible **prime** task (skip, redo, switch) dan **non-prime** task (stacked branching XOR–AND, XOR–OR, AND–OR) |
| Sungkono, Sarno, Salsabila, Dewi (2023), *A Graph-based Method for Merging Business Process Models by Considering Semantic Similarity*, IJIES 16(2) | Pencocokan aktivitas dengan SBERT; pembanding Jaro-Winkler dan node similarity (dipakai di E1) |
| `bta/docs/RELATION-RULES.md` (D9, karya sebelumnya — hanya sebagai referensi konsep) | Rule R1–R10 (Workflow Patterns), deteksi stack, prinsip "non-free-choice → tanya manusia, jangan ditebak" |

> **Catatan untuk Buku TA:** pertanyaan terbuka di `RELATION-RULES.md` §7 nomor 1 ("istilah invisible
> prime/non-prime task merujuk paper mana?") terjawab: Sungkono et al. 2023 (GAITN) dan 2026 (JUTI).
> Paper aslinya memakai aturan ini untuk **merging**; spec ini memakainya untuk **mendeteksi perubahan**
> antara dua versi. Adaptasi ini harus dinyatakan eksplisit.

---

## 3. Arsitektur

```
┌──────────── Frontend (Vite + React + TS, design Petrol) ────────────┐
│ Projects · Index · Baseline mapping · Change workspace · Plan + chat │
└──────────────────────────────┬───────────────────────────────────────┘
                     REST (/api/v1) + SSE (progres job & agent trace)
┌──────────────────────────────┴──── Backend FastAPI ─────────────────┐
│ api/         router tipis per resource                               │
│ bpmn/        parser → element graph → activity graph (Sungkono)      │
│ diff/        matcher aktivitas + perbandingan relasi + pola komposit │
│ rules/       klasifikasi relasi (R1–R10, stack) + impact template    │
│ indexing/    scanner, chunker tree-sitter, layer, relasi, embedding  │
│ retrieval/   hybrid search (full-text + vector, RRF) + ekspansi graph│
│ agents/      LangGraph: mapper, impact analyst, planner, reviewer    │
│ llm/         provider abstrak + embedding abstrak                    │
│ jobs/        job background, progres, pembatalan                     │
│ graphstore/  repository Neo4j — SATU-SATUNYA tempat berisi Cypher    │
└──────────────────────────────┬───────────────────────────────────────┘
          Neo4j · SQLite (checkpoint LangGraph + status job) · folder repo target (read-only)
```

**Prinsip:**
- Folder repo target hanya dibaca. Tidak ada kode yang menulis ke sana.
- Semua Cypher ada di `graphstore/`; modul lain memakai fungsi repository bertipe.
- Endpoint tipis: validasi + panggil service. Logika di service/modul domain.
- Proses panjang (indexing, mapping agent, generate plan, revisi) adalah **job** dengan progres SSE dan
  dapat dibatalkan.
- File kecil dan fokus (≤ 400 baris biasanya, maks 800). Data immutable (Pydantic frozen / dataclass frozen).

---

## 4. Model data (Neo4j)

### 4.1 Pulau proyek & kode

```
(:Project {id, name, root_path, layer_rules, created_at})
  -[:HAS_SNAPSHOT]->(:Snapshot {id, git_commit?, content_hash, created_at, stats})
(:Snapshot)-[:HAS_FILE]->(:File {path, language, layer, size, hash, parse_mode: AST|TEXT})
(:File)-[:CONTAINS]->(:Symbol {id, name, kind, layer, start_line, end_line, hash})
(:Symbol)-[:HAS_CHUNK]->(:Chunk {id, text, embedding, token_count})
(:Symbol)-[:CALLS|IMPORTS {confidence}]->(:Symbol)
(:Symbol)-[:REGISTERS]->(:ApiRoute {method, path_pattern})
(:Symbol)-[:REQUESTS {confidence}]->(:ApiRoute)          // jembatan FE→BE
(:Symbol)-[:READS|WRITES {confidence}]->(:DbTable {name})// jembatan BE→DB
(:Symbol)-[:USES_STYLE]->(:Symbol {kind: css_rule})      // jembatan UI→CSS
(:Symbol)-[:MENTIONS_TRACE {literal}]->(:TraceId {value})// literal ID BPMN di kode
```

`Symbol.kind` ∈ `component, page, function, method, handler, usecase, repository, query, migration,
css_rule, test, doc_section, api_operation, text_window`.

Index: full-text index pada `Chunk.text` + `Symbol.name` + `File.path`; vector index pada
`Chunk.embedding` (dimensi mengikuti model embedding yang dikonfigurasi; ganti model ⇒ re-embed).

### 4.2 Pulau BPMN

```
(:Process {id, project_id, name, source_path?})-[:HAS_VERSION]->(:ProcessVersion {id, label, xml_hash, xml, created_at, kind: baseline|draft})
(:ProcessVersion)-[:HAS]->(:Element {bpmn_id, type, name, lane?, task_type?, attrs})
(:Element)-[:FLOW {bpmn_id, condition?}]->(:Element)                  // element graph (setia ke XML)
(:ProcessVersion)-[:HAS]->(:Activity {key, bpmn_id?, name, kind: task|event|invisible, invisible_kind?: skip|redo|switch|stack, lane?, task_type?})
(:Activity)-[:REL {type: SEQUENCE|XOR|AND|OR, role: SPLIT|JOIN|NONE, gateway_bpmn_id?}]->(:Activity)   // activity graph (paper)
```

### 4.3 Jembatan trace (baseline 1:1)

```
(:Activity)-[:IMPLEMENTED_BY {id, layer, status: suggested|confirmed|rejected|stale,
                              source: manual|agent|import, evidence[], confidence, updated_at}]->(:Symbol|:File|:ApiRoute|:DbTable)
(:Activity)-[:EXEMPT]->(:LayerExemption {layer, reason, updated_at})   // layer ini sengaja "tidak berlaku"
```

Layer baseline: `ui, style, api, usecase, db, state, test`.

### 4.4 Hasil

```
(:ChangeSet {id, from_version, to_version, created_at})-[:CONTAINS]->(:Change {id, type, payload, needs_human})
(:Change)-[:IMPACTS {via}]->(:Activity)
(:Plan {id, change_set_id, version, json, created_at, parent_version?})
(:Plan)-[:CONSTRAINED_BY]->(:UserConstraint {text, created_at})
```

Checkpoint percakapan LangGraph dan status job disimpan di SQLite (`data/runtime.sqlite`).

---

## 5. BPMN → graph → diff (deterministik)

### 5.1 Parse
- XML dibaca dengan parser aman (`defusedxml`/lxml tanpa entity resolution), batas ukuran file.
- Dihasilkan element graph: task (user/service/script/manual/send/receive/business rule/call activity),
  gateway (exclusive/parallel/inclusive/event-based/complex), event (start/end/intermediate/boundary),
  sequence flow + `conditionExpression`, lane → aktor, data object/store + association, message flow,
  subprocess (diratakan dengan awalan ID; subprocess bertingkat diperlakukan sebagai blok).
- File collaboration dengan banyak pool: user memilih satu proses; message flow disimpan sebagai atribut.
- Elemen tak dikenal → `warning` dengan ID elemen, tidak crash.

### 5.2 Reduksi ke activity graph (Sungkono 2026 §2.2–2.3)
- Node `Y` = aktivitas + start/end event + intermediate event.
- Gateway dihapus dari node; relasinya menjadi label edge. Untuk split gateway `g` bertipe T dengan
  pendahulu `a` dan penerus `b1..bn`: edge `(a, bi, T, SPLIT)`. Untuk join: `(bi, c, T, JOIN)`.
  Flow langsung antar aktivitas: `(a, b, SEQUENCE, NONE)`.
- Event-based gateway diperlakukan sebagai XOR (deferred choice, R9).
- **Invisible prime task** (GAITN): disisipkan bila cabang XOR langsung menuju join tanpa aktivitas
  (*skip*), atau flow kembali ke pendahulu (*redo*). *Switch* tidak dideteksi otomatis (butuh penilaian
  semantik; konsisten dengan keputusan D9).
- **Invisible non-prime task**: disisipkan bila gateway langsung menyambung gateway lain tanpa aktivitas
  di antaranya (stack XOR–AND, XOR–OR, AND–OR, dan kombinasi lain).
- Setiap invisible task punya `key` deterministik yang diturunkan dari ID gateway pengapitnya, sehingga
  stabil antar versi.

### 5.3 Klasifikasi relasi & validasi struktur
- Setiap gateway diklasifikasi ke R1–R10 (sequence, exclusive choice, simple merge, parallel split,
  synchronization, multi-choice, synchronizing merge, arbitrary cycle, deferred choice, boundary event)
  atau ke signature stack yang dikenal.
- XOR split tidak mensyaratkan join eksplisit (R3 implisit).
- Pencarian join pasangan: join bertipe sama yang terjangkau dari **semua** cabang split **dan** setiap
  incoming-nya terjangkau dari salah satu cabang split (mencegah non-free-choice lolos sebagai R5).
- Non-free-choice / pola tak dikenal → `needs_human_review = true`. **Tidak ditebak, tidak dikirim ke LLM.**
- Lint dasar: ada start & end, tidak ada flow menggantung, tidak ada node tak terjangkau.

### 5.4 Pencocokan common activities v1 ↔ v2 (langkah 1 Algorithm 1)
Berlapis, berhenti di lapis pertama yang cocok:
1. `bpmn_id` sama.
2. Nama ternormalisasi sama (lowercase, trim, spasi tunggal, tanda baca dibuang).
3. SBERT cosine pada nama + lane + tipe task; assignment satu-ke-satu dengan Hungarian.
   `skor ≥ θ` (default 0.85) → cocok; `θ_low ≤ skor < θ` (default 0.65) → **ambigu**, wajib dikonfirmasi
   user; `< θ_low` → tidak cocok. θ dapat diatur di Settings.

Sisa v1 → `ACTIVITY_REMOVED`; sisa v2 → `ACTIVITY_ADDED`.

### 5.5 Perbandingan relasi (adaptasi Algorithm 1 baris 4–37)
Untuk setiap pasangan cocok `(g, h)`: bandingkan himpunan `(penerus-cocok, type, role)` keluar
(perspektif split) dan masuk (perspektif join).

| Kelompok | Tipe perubahan atomik |
|---|---|
| Node | `ACTIVITY_ADDED`, `ACTIVITY_REMOVED`, `ACTIVITY_RENAMED`, `TASK_TYPE_CHANGED`, `ACTOR_CHANGED` |
| Relasi | `RELATION_TYPE_CHANGED {from, to, role}`, `SUCCESSOR_ADDED`, `SUCCESSOR_REMOVED`, `CONDITION_CHANGED` |
| Data & event | `DATA_IO_CHANGED`, `EXCEPTION_PATH_ADDED`, `EXCEPTION_PATH_REMOVED`, `MESSAGE_FLOW_CHANGED` |
| Aktor | `LANE_ADDED`, `LANE_REMOVED` |

Pola komposit (dideteksi di atas atomik, atomik tetap kanonik):
`INSERT_TASK`, `REMOVE_TASK_WITH_REWIRE`, `MOVE_TASK`, `ADD_BRANCH`, `REMOVE_BRANCH`, `PARALLELIZE`,
`SERIALIZE`, `ADD_DECISION`, `REMOVE_DECISION`.

`ADD_DECISION` / `REMOVE_DECISION` (M7) menutup celah relasi: relasi hanya dibandingkan antar
aktivitas yang ada di kedua versi, jadi keputusan di belakang task baru tidak meninggalkan perubahan
relasi apa pun. Split XOR/OR dibandingkan per ID gateway; gateway dianggap sama bila ID-nya sama,
pertanyaannya sama, atau task sebelum/sesudahnya berpasangan (diagram yang digambar ulang). Bila task
sebelum keputusan ada di kedua versi, `ADD_BRANCH` / `REMOVE_BRANCH` tetap dipakai dan hanya
menerima isi keputusan lengkap di `details.decision`. Lihat `docs/plans/m7-decisions-and-rules.md`.

`NOTE_CHANGED` (M8): note BPMN (text annotation) berisi aturan khusus dengan kata-kata biasa,
sesuai ketentuan dosen. Note yang ditempel ke task/gateway menjadi milik elemen itu; note di flow,
lane, atau yang lepas menjadi milik proses. Perubahan note dibandingkan per teks, jadi memindah
note bukan perubahan. Proses juga punya level L0–L3 (dibaca dari folder `level-N`, nama `lN-`,
atau ID `-LN-`), dan plan dikelompokkan per service. Lihat `docs/plans/m8-levels-notes-services.md`.

Setiap `Change` membawa: id deterministik, tipe, elemen v1/v2, konteks (pendahulu, penerus, lane, tipe
task, kondisi), dan `needs_human` bila terkait pasangan ambigu atau struktur non-free-choice.

### 5.6 Impact template (rule base)
Tabel deterministik `change_type (+ atribut) → daftar item checklist per layer`. Contoh:

| Perubahan | Item yang wajib dibahas |
|---|---|
| `ACTOR_CHANGED`, `LANE_ADDED` | role/permission (db, api), guard otorisasi endpoint (api), visibilitas menu/tombol (ui), test permission (test) |
| `INSERT_TASK` dengan userTask | halaman/form (ui), style (style), endpoint (api), use case (usecase), status/transisi baru (state, db migration), test per transisi (test) |
| `INSERT_TASK` dengan serviceTask | handler/job otomatis (usecase), transisi (state), test (test) |
| `RELATION_TYPE_CHANGED` SEQUENCE→XOR | guard + transisi alternatif (state), aksi keputusan (ui, api), test tiap cabang (test) |
| `RELATION_TYPE_CHANGED` SEQUENCE→AND | eksekusi paralel/independen + sinkronisasi (usecase, state), test (test) |
| `TASK_TYPE_CHANGED` user→service | hapus/nonaktifkan form (ui), proses otomatis (usecase), test (test) |
| `ACTIVITY_REMOVED` | hapus/nonaktifkan UI, endpoint, use case, transisi; migrasi data status lama (db); hapus/ubah test |
| `CONDITION_CHANGED` | ekspresi guard (usecase/state), validasi input (ui, api), test batas kondisi (test) |
| `ACTIVITY_RENAMED` | label UI (ui), dokumentasi/OpenAPI (api) — default `VERIFY`, rename label tidak membuktikan perubahan perilaku |

Template adalah **hipotesis**: agent wajib menutup tiap item dengan langkah berbukti atau `not_applicable`
beserta alasan. Tabel disimpan sebagai data (YAML) dengan tes, bukan di prompt.

---

## 6. Indexing & retrieval

### 6.1 Scanner
- Root dipilih lewat folder browser (`GET /api/v1/fs/directories`, hanya melayani localhost).
- Abaikan `.gitignore` + default (`node_modules`, `.next`, `dist`, `build`, `vendor`, `.git`, `coverage`,
  `test-results`, biner). Batas ukuran per file dan total.
- **Tidak pernah index secret:** `.env*` (kecuali `.env.example`), `*.pem`, `*.key`, `id_*`, file yang
  cocok pola secret (token, private key). File yang dilewati dicatat di laporan.
- Symlink keluar root tidak diikuti.

### 6.2 Chunker (tree-sitter, via `tree-sitter-language-pack`)

| Bahasa | Unit |
|---|---|
| Go, Python, TS/JS | function, method, handler, registrasi route |
| TSX/JSX | komponen, page (Next.js `app/**/page.tsx`) |
| CSS/SCSS | blok rule per selector (digabung bila kecil) |
| SQL | statement migrasi |
| Test | satu fungsi/blok test |
| Markdown | section per heading |
| OpenAPI YAML/JSON | satu operation |
| Lainnya | jendela baris dengan overlap (fallback; `parse_mode = TEXT`) |

Gagal parse → fallback TEXT, dicatat.

### 6.3 Layer
Heuristik path + isi (mis. `*.css` → style, `*_test.go`/`*.spec.ts`/`e2e/` → test, `migrations/*.sql` → db,
file yang meregistrasi route → api, `usecase`/`service` → usecase, `app/**/page.tsx`/`components/` → ui,
`state`/`status`/enum transisi → state). Aturan glob per proyek mengalahkan heuristik.

### 6.4 Relasi statis (best effort, berlabel `confidence`)
- `IMPORTS`/`CALLS` di dalam repo (resolusi nama sederhana).
- Route BE: Go `net/http` ServeMux pattern (`"POST /path/{id}"`), chi/gorilla, FastAPI decorator, Express.
- Request FE: literal string di `fetch`, client wrapper, template string → dinormalisasi
  (`/purchase-requests/${id}/submit` → `/purchase-requests/{}/submit`) lalu dicocokkan ke `ApiRoute`.
- Tabel: `CREATE/ALTER TABLE` di migrasi; nama tabel di string SQL query.
- Style: `className`/`class` ↔ selector CSS; CSS Modules import.
- Literal trace ID: regex ID BPMN yang ada di proses yang dimuat proyek → `MENTIONS_TRACE`.

### 6.5 Embedding & pencarian
- Teks embedding chunk = `path + symbol + layer + komentar/docstring + potongan kode` (dipotong ke batas
  token model).
- Model embedding default lokal (kode tidak keluar mesin); dapat diganti lewat `.env`.
- `hybrid_search(query, layer?, k)`: full-text (Lucene/BM25) + vector, digabung **RRF k=60**, tie-break
  deterministik (path, baris).
- Ekspansi graph: dari hasil teratas, telusuri `REGISTERS/REQUESTS/CALLS/READS/WRITES/USES_STYLE` sampai
  kedalaman yang dibatasi.

### 6.6 Re-index
Inkremental berdasarkan hash file. Setiap index membuat `Snapshot` (commit git bila ada). Link baseline yang
target symbol-nya hilang/berubah hash → `stale`.

### 6.7 Tool agent (semua read-only)
`search_code(query, layer?, k)`, `graph_neighbors(node_id, rel_types?, depth≤3)`,
`read_file(path, start, end)` (maks N baris, path dinormalisasi & dijaga di dalam root),
`get_trace_links(activity_key)`, `list_files(glob)`, `get_change(change_id)`.

---

## 7. Baseline mapping 1:1

- Tabel per proses: baris = aktivitas (+ gateway berkondisi), kolom = 7 layer, sel = daftar link.
- **Manual:** autocomplete dari index (file/symbol/route/tabel) atau tempel path.
- **Agent Mapper** (per baris atau semua, berjalan sebagai job):
  1. Kandidat: literal trace ID → baseline tetangga → hybrid search (query dari nama, lane, tipe task,
     tetangga, data object) → ekspansi graph.
  2. LLM (`MODEL_FAST`) memverifikasi kandidat per layer dengan tool, mengembalikan link + kutipan bukti +
     confidence. Output divalidasi skema; path wajib ada di snapshot.
  3. Hasil berstatus `suggested`.
- User: terima / tolak / edit / tandai layer `not applicable`. `confirmed` = baseline.
- **Import/export JSON** untuk mapping.
- Coverage per aktivitas = jumlah layer `confirmed` + `not applicable` / 7.
- Generate plan diizinkan dengan coverage belum penuh, disertai peringatan; link `suggested` dipakai
  dengan `trust = suggested` dan ditandai di plan.

---

## 8. Agent (LangGraph)

### 8.1 Graph "generate plan"

```
gate_human (pasangan ambigu & flag non-free-choice wajib selesai; kalau belum → tolak start)
  → load_context (deterministik)
  → impact_analyst ×N (fan-out per Change, paralel, budget tool call per agent)
  → layer_planner ×4 (fan-out: ui+style, api+usecase, db+state, test)
  → integrate (deterministik)
  → validate (deterministik) → review (LLM)
      └─ temuan → kembali ke planner terkait (maks 2 putaran)
  → finalize (simpan Plan JSON, render Markdown dari template)
```

- **load_context:** ChangeSet, impact template, link baseline untuk aktivitas terdampak **dan tetangga
  langsungnya**, ringkasan struktur repo (layer → folder utama).
- **impact_analyst:** mulai dari link baseline, ekspansi graph, lalu `search_code` untuk yang belum
  ter-link. Output `ImpactItem {change_id, layer, target (ada | usulan path baru), action
  MODIFY|CREATE|DELETE|VERIFY, reason, evidence[]}`.
- **layer_planner:** wajib mencari **exemplar** (file serupa yang sudah ada) dan mengikuti konvensinya.
  Output `Step[]` dengan sketsa kode.
- **integrate:** urutan default `db → state → usecase → api → fe api client → ui → style → test`,
  ditambah `depends_on` eksplisit; cek kontrak: endpoint baru di BE harus punya konsumen di FE (atau
  alasan), nama field konsisten.
- **validate (deterministik):** (1) path/symbol lama ada di snapshot; (2) kutipan bukti cocok dengan isi
  file pada baris tersebut; (3) setiap Change punya ≥1 Step atau justifikasi; (4) setiap item template
  `addressed` atau `not_applicable` + alasan; (5) target `CREATE` tidak bentrok dan mengikuti struktur
  folder; (6) `depends_on` asiklik.
- **review (LLM, `MODEL_REVIEWER`):** kesetiaan ke semantik BPMN (mis. XOR = tepat satu cabang), konsistensi
  lintas layer, edge case, RBAC untuk aktor baru, keamanan. Temuan tersisa → `open_issues`.

### 8.2 Skema Plan (Pydantic, frozen)

```
Plan {
  id, version, parent_version?, snapshot_id, process_id,
  bpmn_from_hash, bpmn_to_hash, language,
  summary, changes[]: ChangeRef, assumptions[], open_questions[], risks[], user_constraints[],
  steps[]: Step {
    id, change_ids[], layer, action: CREATE|MODIFY|DELETE,
    target { path, symbol?, line_range? },
    title, description, rationale,
    evidence[] { path, start_line, end_line, quote, kind: trace_id|baseline|graph|search },
    code_sketch { language, content },
    depends_on[], acceptance_criteria[],
    confidence: 0..1, trust: confirmed_baseline|suggested|inferred
  },
  checklist_coverage[] { change_id, item, status: addressed|not_applicable|missing, step_ids[], reason? },
  review { findings[] {severity, message, step_ids[]}, passed_checks[] },
  run { models{role: id}, prompt_version, tokens_in, tokens_out, cost_usd, latency_ms }
}
```

Markdown dirender dari JSON lewat template Jinja2 (deterministik).

### 8.3 Chat revisi
- Pesan user terhadap plan versi tertentu → node `classify_intent`:
  - `question` → jawab dengan kutipan bukti dari plan/repo; tidak ada versi baru.
  - `revise` → ekstrak constraint → simpan `UserConstraint` (berlaku untuk revisi berikutnya) → jalankan
    ulang planner pada layer/step terdampak → validate → review → `Plan v(n+1)`.
- UI menampilkan diff antar versi (step ditambah/dihapus/diubah).
- Thread disimpan via checkpointer SQLite LangGraph.

### 8.4 Provider LLM
- `.env`: `MODEL_FAST`, `MODEL_PLANNER`, `MODEL_REVIEWER` dengan format `provider:model`
  (mis. `anthropic:…`, `openai:…`, `google_genai:…`, `ollama:…`), `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL`,
  dan API key per provider.
- Satu modul `llm/` membungkus pembuatan chat model; agent tidak tahu provider mana yang dipakai.
- Structured output divalidasi Pydantic; gagal → retry maks 2× dengan pesan error validasi.
- Temperature 0; versi prompt disimpan di kode (`agents/prompts/` dengan konstanta versi).
- Budget per run: maks token & biaya (`.env`); terlampaui → hentikan rapi, plan ditandai `partial`.
- Model ID diverifikasi terhadap dokumentasi provider saat implementasi; tidak di-hardcode di logika.

### 8.5 Transparansi
Setiap node/tool call menghasilkan event trace `{run_id, node, tool?, input_summary, output_summary,
tokens, cost, duration}` yang di-stream via SSE ke panel **Agent trace** dan disimpan bersama plan.

---

## 9. Evaluasi (harness CLI, hasil JSON di `eval/results/`)

| ID | Pertanyaan | Ground truth | Metrik | Pembanding / ablation |
|---|---|---|---|---|
| E1 | Apakah diff mendeteksi perubahan dengan benar? | Skenario perubahan pada BPMN Simple-ERP (sisip, hapus, pindah, tambah/hapus cabang, paralelisasi, ganti aktor, ganti tipe task, ganti kondisi, rename) — label manual | precision/recall per tipe | matcher: exact vs Jaro-Winkler vs SBERT (meniru perbandingan paper GSS 2023) |
| E2 | Seberapa akurat Agent Mapper? | `Simple-ERP/docs/PROCESS-MAPPING.md` | precision/recall/F1 per layer | hybrid search saja vs search + graph vs agent penuh |
| E3 | Seberapa baik plan? | Tiap skenario diimplementasikan sungguhan di branch Simple-ERP; `git diff` = kunci jawaban file | recall/precision file, hallucination rate (ditangkap validator sebelum perbaikan), checklist coverage, biaya, latensi | RAG sekali jalan vs pipeline penuh vs tanpa reviewer |

Untuk E2, link pada matriks yang tidak ada di kode (dicatat di Simple-ERP sendiri sebagai bukan bukti
implementasi) dikeluarkan dari ground truth.

---

## 10. Error handling & keamanan

- Format error tunggal: `{ "error": { "code", "message", "details" } }`; pesan menjelaskan apa, di mana,
  dan langkah berikutnya.
- Validasi semua input di batas sistem (Pydantic); path selalu dinormalisasi dan dicek berada di dalam root.
- Server bind `127.0.0.1`; CORS hanya origin frontend lokal.
- Isi repo diperlakukan sebagai **data**: excerpt dibungkus delimiter dan prompt sistem menegaskan
  instruksi di dalam kode diabaikan; semua tool read-only sehingga injeksi tidak dapat memicu aksi.
- Secret tidak di-index dan tidak pernah dikirim ke LLM; API key hanya dari `.env`, tidak tampil di UI/log.
- Neo4j tidak tersedia → `/health` melaporkan, UI menampilkan banner.
- Job gagal menyimpan hasil parsial + error; dapat dibatalkan.

---

## 11. UI (bahasa Inggris, design Petrol)

Mengikuti `Tim_FE_BE/fe-main_agentic_ai-main/design/DESIGN.md` — template *App page* (header petrol 60 px,
sidebar gray-25 264 px, breadcrumb + H2) dan *Tool workspace* (diagram kiri, panel 360 px kanan). Hanya
nilai dari `tokens-petrol.css`; font Plus Jakarta Sans / Public Sans / Source Code Pro; tombol pill, kartu
8 px, status = titik + teks; tanpa gradient, emoji, statistik karangan; sentence case; teks UI lewat file
messages.

| Halaman | Isi |
|---|---|
| Projects | Tabel proyek (nama, path, snapshot terakhir, status index), "New project" |
| New project | Nama, folder browser modal, aturan layer opsional, "Start indexing" |
| Project overview | Progres index live, ringkasan per layer/bahasa/parse mode, re-index, daftar proses (BPMN terdeteksi di repo + upload) |
| Baseline mapping | Viewer bpmn-js v1 ↔ tabel aktivitas × layer (sinkron seleksi), chip status, "Suggest with agent", evidence drawer, coverage |
| Change workspace | Modeler bpmn-js (v2 dari salinan v1 / upload), diff live (debounce) + marker kanvas, konfirmasi pasangan ambigu, flag non-free-choice, simpan draf, "Generate plan" (aktif setelah gerbang selesai) |
| Plan | Ringkasan + versi + compare; tab Overview / By layer / Steps / Agent trace; kartu step (target, aksi, alasan, bukti, sketsa kode ber-highlight, acceptance criteria); panel chat revisi; export MD/JSON |
| Settings | Model per peran (read-only dari backend), θ dan θ_low SBERT, bahasa output plan |

Teknis: Vite + React + TS strict, Tailwind v4, struktur per fitur, hanya `src/lib/api/*` yang memanggil
backend, TanStack Query untuk data server, versi plan & tab aktif di URL, bpmn-js di-import dinamis,
desktop-first (editor ≥ 1024 px; di bawahnya panel bertumpuk), aksesibilitas (elemen semantik, focus ring,
AA, `aria-label` tombol ikon).

---

## 12. API (ringkas, `/api/v1`)

| Method | Path | Fungsi |
|---|---|---|
| GET | `/health` | status app + Neo4j |
| GET | `/fs/directories?path=` | folder browser (localhost saja) |
| GET/POST | `/projects`, GET/PATCH/DELETE `/projects/{id}` | CRUD proyek (hapus = hapus data tool, bukan folder) |
| POST | `/projects/{id}/index` | mulai job indexing |
| GET | `/projects/{id}/search?q=&layer=` | hybrid search (juga untuk autocomplete) |
| GET/POST | `/projects/{id}/processes` | daftar / impor proses (path di repo atau upload) |
| GET/POST | `/processes/{id}/versions` | versi BPMN (baseline, draf) |
| GET | `/processes/{id}/versions/{vid}/graph` | element + activity graph + klasifikasi relasi |
| GET/PUT | `/processes/{id}/mapping` | baseline mapping; PATCH link per id |
| POST | `/processes/{id}/mapping/suggest` | job Agent Mapper (opsional `activity_keys`) |
| POST | `/processes/{id}/diff` | body: `from_version`, `to_xml` → ChangeSet (tanpa simpan; untuk diff live) |
| POST | `/change-sets` | simpan ChangeSet + resolusi pasangan ambigu |
| POST | `/change-sets/{id}/plans` | job generate plan |
| GET | `/plans/{id}?version=` · `/plans/{id}/versions` · `/plans/{id}/compare?a=&b=` | plan & versi |
| GET | `/plans/{id}/export.md` · `/plans/{id}/export.json` | ekspor |
| POST | `/plans/{id}/messages` | chat revisi (job bila `revise`) |
| GET | `/jobs/{id}` · `/jobs/{id}/events` (SSE) · POST `/jobs/{id}/cancel` | status, trace, batal |

Kontrak detail ditulis di `docs/api-contract.md` saat M1 dan diperbarui per milestone.

---

## 13. Pengujian

- **TDD**, coverage ≥ 80%.
- Backend pytest:
  - fixture paper: model PC/BS/CO/PI (Tabel 2 JUTI 2026) dan contoh trace AND/XOR/OR (§2.3) sebagai
    unit test reduksi graph;
  - pasangan BPMN lama/baru untuk tiap tipe perubahan atomik & komposit;
  - matcher (ID, nama, SBERT dengan embedding palsu untuk determinisme), impact template, chunker per
    bahasa, ekstraktor relasi (FE→BE, BE→DB, UI→CSS, trace ID), semua validator;
  - integration test Neo4j sungguhan (Docker, profil test);
  - endpoint: happy path, validasi gagal, error;
  - agent: chat model palsu dengan respons terskrip (deterministik, gratis); smoke test LLM asli opsional
    (`-m live`).
- Repo fixture sintetis kecil (mini Next.js + Go + SQL + CSS) di `backend/tests/fixtures/`; tidak bergantung
  pada path Simple-ERP.
- Frontend: Vitest (`lib/api`, utilitas, hook), Playwright E2E alur kritis dengan backend mode LLM palsu,
  screenshot 1440/1024/768/390.
- Gate selesai: ruff + mypy/pyright + pytest; eslint + typecheck + vitest + build.

---

## 14. Standar kualitas: terasa dibuat manusia, bukan "AI slop"

Permintaan eksplisit user: seluruh hasil (UI, kode, dokumen, dan teks plan yang ditulis agent) harus terasa
natural, profesional, dan seperti dibuat manusia. Aturan konkretnya:

**UI**
- Mengikuti pola halaman referensi Tim FE/BE, bukan template generik. Tidak ada hero gradient, glow,
  glassmorphism, ikon dalam kotak pastel, emoji, atau angka/testimoni karangan.
- Microcopy spesifik dan pendek: sebut objeknya ("3 activities have no API link"), bukan kalimat promosi.
  Kata-kata pengisi dilarang: *seamless, powerful, unlock, effortless, supercharge, revolutionize*.
- Empty state dan pesan error selalu memberi langkah berikutnya yang nyata.
- Hierarki tegas lewat skala tipografi dan ritme spasi dari token, bukan kartu seragam berjejer.

**Kode**
- Komentar hanya menjelaskan *kenapa* (keputusan, batasan, rujukan paper/rule), tidak mengulang *apa* yang
  sudah jelas dari kode. Tidak ada docstring basa-basi atau komentar per baris.
- Tidak ada kode mati, `TODO` menggantung, `print`/`console.log` debug, atau abstraksi spekulatif.
- Nama mengikuti istilah domain (activity, change set, trace link, layer), konsisten di BE dan FE.
- Fungsi kecil, file fokus, mengikuti idiom bahasa masing-masing.

**Dokumen & commit**
- Kalimat langsung dan spesifik, tanpa pembuka/penutup berbunga. Klaim angka hanya dari hasil terukur.
- Commit message conventional dan menyebut perubahan nyata.

**Teks plan yang ditulis agent**
- Prompt menuntut gaya engineer senior: kalimat pendek, merujuk file/symbol konkret, tanpa pengantar
  atau ringkasan berulang.
- Validator deterministik memberi temuan `style` bila teks step memuat frasa pengisi dari daftar terlarang
  (mis. *comprehensive, robust, seamless, leverage, delve, ensure that, it is important to note*) atau
  bila deskripsi tidak menyebut satu pun path/symbol. Daftar disimpan sebagai data dan dites.

---

## 15. Milestone (satu implementation plan per milestone)

| M | Isi | Demo |
|---|---|---|
| M1 | Scaffold repo, Docker Compose (Neo4j), FastAPI skeleton + error format + health, Vite + design token + app shell, CRUD proyek, folder browser | Membuat proyek |
| M2 | Parser BPMN, activity graph + invisible task, klasifikasi relasi, matcher, diff + komposit, impact template; UI proses, viewer, change workspace + diff live | Edit BPMN → daftar perubahan |
| M3 | Scanner, chunker tree-sitter, layer, relasi & jembatan, embedding, full-text + vector index, hybrid search; UI project overview + search | Index Simple-ERP, cari kode |
| M4 | Modul `llm/`, job runner + SSE, Agent Mapper, UI baseline mapping + import/export | Baseline 1:1 terisi |
| M5 | Impact analyst, layer planner, integrator, validator, reviewer, skema Plan, render MD; UI plan + agent trace | Plan lengkap |
| M6 | Chat revisi + versi + compare; harness evaluasi E1–E3 | Angka untuk Buku TA |

---

## 16. Risiko & mitigasi

| Risiko | Mitigasi |
|---|---|
| Ekstraksi relasi statis lintas bahasa tidak lengkap | Label `confidence`, fallback hybrid search, baseline manusia sebagai sumber terkuat |
| Halusinasi path/symbol oleh LLM | Validator deterministik (§8.1) + tool read-only berbasis index |
| Biaya LLM pada repo besar | Excerpt terbatas, budget per run, `MODEL_FAST` untuk tugas ringan, cache embedding |
| Adaptasi Algorithm 1 (merging → diff) dipertanyakan penguji | Dinyatakan eksplisit di §2; E1 mengukur kebenarannya |
| Struktur BPMN ambigu (non-free-choice) | Gerbang manusia, tidak ditebak |
| Ground truth E3 butuh implementasi manual | Batasi ke 6–10 skenario representatif |
| Model embedding lokal lambat di laptop | Embedding batch saat indexing, inkremental per hash |
