# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:09 UTC

## Ringkasan

Rencana ini menambahkan alur persiapan cuti jika permohonan disetujui selama 5 hari atau lebih, mencakup tugas pengembalian inventaris kantor dan/atau pengalihan surel oleh karyawan pemohon. Skema database diperluas dengan tabel persiapan cuti baru, use case dan handler backend ditambahkan untuk menyelesaikan masing-masing tugas persiapan, serta antarmuka formulir baru disediakan di frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE`: "Catat cuti disetujui" gained the outcome "Tidak" leading to an invisible skip path.
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT`: "Catat cuti disetujui" gained the outcome "Ya" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when ada_inventaris goes to "Kembalikan barang inventaris"; when perlu_alih_surel goes to "Alihkan surel kantor".
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Kembalikan barang inventaris", "Alihkan surel kantor"). · τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT
- `ACTIVITY_ADDED:LV-027`: Added "Kembalikan barang inventaris" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-028`: Added "Alihkan surel kantor" (Karyawan) on a branch of a decision.
- `SUCCESSOR_REMOVED:LV-003>LV-007`: "Catat cuti disetujui" no longer leads to "Lihat keputusan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Kapan dan pada form mana karyawan menginput pilihan persiapan (ada_inventaris, perlu_alih_surel): apakah saat awal pengajuan atau setelah cuti disetujui oleh atasan?
- **Perlu dikonfirmasi**: Apakah pemilihan persiapan dilakukan oleh karyawan saat pengajuan awal atau setelah cuti berdurasi >= 5 hari disetujui oleh atasan?
- **Perlu dikonfirmasi**: Bagaimana dan di langkah mana karyawan memilih opsi percabangan 'ada_inventaris' dan 'perlu_alih_surel' setelah cuti disetujui pada gateway GW-LV-PERSIAPAN-SPLIT?
- **Perlu dikonfirmasi**: Kapan tepatnya karyawan memilih apakah perlu alih surel dan/atau inventaris: apakah saat pengajuan awal atau setelah cuti disetujui atasan?
- **Perlu dikonfirmasi**: Apakah status permintaan cuti selama proses persiapan berlangsung tetap APPROVED atau memiliki status khusus seperti PENDING_PREPARATION?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | - | S6 | - | S17 |
| Catat cuti disetujui · `ADD_BRANCH` | - | S6 | - | S17 |
| Kembalikan barang inventaris · `ADD_DECISION` | - | S6, S7, S8 | S9, S10 | S17 |
| Kembalikan barang inventaris · `STACK_FORMED` | S1, S2 | S3, S6, S7, S8 | S9, S11 | S17, S18, S19, S20 |
| Kembalikan barang inventaris · `ACTIVITY_ADDED` | S1, S2 | S4, S6, S7, S8 | S9, S10, S12, S13, S14, S16 | S18, S19, S21, S22 |
| Alihkan surel kantor · `ACTIVITY_ADDED` | S1, S2 | S5, S6, S7, S8 | S9, S10, S12, S15, S16 | S18, S21, S23 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema tabel leave_preparations untuk tugas persiapan cuti

**CREATE** `backend/migrations/000003_prep_tasks.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Membuat tabel baru `leave_preparations` untuk menyimpan cabang persiapan yang dipilih (kembalikan inventaris atau alihkan surel) beserta status dan data keluarannya (barang yang dikembalikan maks 200 karakter, target pengalihan surel yang bukan pemohon). Tabel ini mereferensikan `leave_requests(id)` dan `employees(id)` serta memuat constraint validasi panjang teks barang dan status persiapan.

**Alasan:** Sesuai perubahan C4, C5, dan C6, cuti 5 hari atau lebih memerlukan stack persiapan dengan satu atau lebih cabang pilihan: pengembalian inventaris (LV-027, max 200 karakter) dan pengalihan surel (LV-028, dialihkan ke karyawan lain). Tabel ini melacak cabang persiapan mana saja yang aktif dan status penyelesaiannya.

```sql
CREATE TABLE leave_preparations (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests(id) ON DELETE CASCADE,
    task_type TEXT NOT NULL CHECK (task_type IN ('INVENTORY', 'EMAIL')),
    returned_items TEXT NOT NULL DEFAULT '' CHECK (char_length(returned_items) <= 200),
    forward_to_id TEXT REFERENCES employees(id),
    completed BOOLEAN NOT NULL DEFAULT FALSE,
    completed_at TIMESTAMPTZ,
    UNIQUE(request_id, task_type)
);
```

**Kriteria penerimaan:**

- Tabel leave_preparations berhasil dibuat melalui migrasi up 000003
- Kolom task_type hanya menerima nilai 'INVENTORY' atau 'EMAIL'
- Panjang teks returned_items dibatasi maksimal 200 karakter
- Kombinasi request_id dan task_type bersifat unik

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Buat script rollback migrasi leave_preparations

**CREATE** `backend/migrations/000003_prep_tasks.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Menyediakan script rollback migrasi untuk menghapus tabel `leave_preparations` jika migrasi dibatalkan.

**Alasan:** Menjaga konsistensi migrasi database dengan menyediakan rollback file sesuai pola migrasi sebelumnya di backend/migrations.

```sql
DROP TABLE IF EXISTS leave_preparations;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi dan menghapus tabel leave_preparations tanpa error

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui SaveDecision untuk menginisialisasi leave_preparations saat cuti disetujui

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Mengubah fungsi `SaveDecision` pada postgres Store agar saat permintaan disetujui (`req.Status == domain.StatusApproved`), fungsi juga menyisipkan baris tugas persiapan ke `leave_preparations` dalam transaksi database yang sama jika lama hari cuti >= 5 sesuai pilihan cabang persiapan yang ditentukan pemohon.

**Alasan:** Memenuhi checklist C4 state.record_chosen untuk mencatat cabang persiapan yang dipilih pada case yang disetujui dengan lama cuti 5 hari atau lebih dalam satu transaksi atomik.

```go
if req.Status == "APPROVED" && req.Days >= 5 {
	for _, task := range req.PreparationTasks {
		_, err := tx.Exec(ctx, `
INSERT INTO leave_preparations (request_id, task_type)
VALUES ($1::uuid, $2)
ON CONFLICT DO NOTHING`, req.ID, task)
		if err != nil {
			return fmt.Errorf("save prep task: %w", err)
		}
	}
}
```

**Kriteria penerimaan:**

- Saat pengajuan disetujui dan days >= 5, baris di leave_preparations terbuat untuk setiap task_type yang dipilih
- Operasi penyimpanan keputusan dan inisialisasi persiapan dieksekusi dalam satu transaksi atomik
- Jika transaksi gagal, perubahan status dan persiapan di-rollback bersamaan

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambahkan method SaveInventoryReturn pada postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan method `SaveInventoryReturn(ctx context.Context, reqID string, actorID string, items string, trace string) error` untuk memperbarui tabel `leave_preparations` (mengisi `returned_items`, `completed = TRUE`, `completed_at = now()`) untuk task_type 'INVENTORY', sekaligus mencatat entri riwayat ke tabel `leave_events` dengan trace 'LV-027'.

**Alasan:** Sesuai C5 dan catatan analis, menyimpan barang inventaris yang dikembalikan (maksimal 200 karakter) serta mencatat event LV-027 ke leave_events dalam transaksi database.

```go
func (s Store) SaveInventoryReturn(ctx context.Context, reqID string, actorID string, items string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_preparations
SET returned_items = $2, completed = TRUE, completed_at = NOW()
WHERE request_id = $1::uuid AND task_type = 'INVENTORY' AND completed = FALSE`,
			reqID, items)
		if err != nil {
			return fmt.Errorf("save inventory return: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, "INVENTORY_RETURNED", nil)
	})
}
```

**Kriteria penerimaan:**

- Update pada leave_preparations berhasil jika task_type adalah INVENTORY dan belum selesai
- Menghasilkan error domain.ErrConflict jika persiapan sudah selesai atau tidak ditemukan
- Entri baru tercatat di leave_events dengan trace yang diberikan

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Tambahkan method SaveEmailForwarding pada postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan method `SaveEmailForwarding(ctx context.Context, reqID string, actorID string, forwardToID string, trace string) error` untuk memperbarui tabel `leave_preparations` (mengisi `forward_to_id`, `completed = TRUE`, `completed_at = now()`) untuk task_type 'EMAIL', memastikan forwardToID bukan pemohon, serta mencatat entri riwayat ke `leave_events` dengan trace 'LV-028'.

**Alasan:** Sesuai C6 dan catatan analis, menyimpan data tujuan pengalihan surel karyawan serta mencatat event pengalihan surel dalam satu transaksi database.

```go
func (s Store) SaveEmailForwarding(ctx context.Context, reqID string, actorID string, forwardToID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_preparations
SET forward_to_id = $2, completed = TRUE, completed_at = NOW()
WHERE request_id = $1::uuid AND task_type = 'EMAIL' AND completed = FALSE`,
			reqID, forwardToID)
		if err != nil {
			return fmt.Errorf("save email forwarding: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, "EMAIL_FORWARDED", nil)
	})
}
```

**Kriteria penerimaan:**

- Update pada leave_preparations berhasil jika task_type adalah EMAIL dan belum selesai
- Menghasilkan error domain.ErrConflict jika baris persiapan tidak ditemukan atau sudah selesai
- Entri baru tercatat di tabel leave_events dengan trace yang sesuai

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S6. Perbarui domain leave_request dengan trace konstanta, evaluasi durasi cuti, dan validasi tugas persiapan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

Menambahkan konstanta trace BPMN baru TraceReturnInventory ('LV-027') dan TraceForwardEmail ('LV-028') serta TaskInventory ('INVENTORY') dan TaskEmail ('EMAIL'). Memperbarui struct LeaveRequest dengan field PreparationTasks ([]string). Menambahkan error baru ErrPrepTasksRequired, ErrItemsTooLong, ErrItemsRequired, dan ErrInvalidForwardUser. Menambahkan method ValidatePreparationSelection(actorID string, tasks []string) error pada LeaveRequest yang memastikan jika req.Days >= 5 maka minimal satu opsi persiapan valid dipilih ('INVENTORY' atau 'EMAIL'), dan hanya pemohon (req.EmployeeID == actorID) yang berhak memilih. Menambahkan method ValidateInventory(actorID, items string) error yang memastikan actorID == req.EmployeeID, items tidak kosong, dan panjang karakter <= 200. Menambahkan method ValidateForward(actorID, forwardToID string) error yang memastikan actorID == req.EmployeeID dan forwardToID tidak kosong serta bukan actorID sendiri.

**Alasan:** Sesuai BPMN, setelah cuti disetujui, jika lama cuti >= 5 hari alur masuk ke blok inklusif persiapan cuti di mana pemohon (karyawan) memilih minimal satu tugas persiapan. Pemohon kemudian dapat mengembalikan barang inventaris (maks 200 karakter) atau mengalihkan surel ke karyawan lain (bukan pemohon).

```go
const (
	TraceReturnInventory = "LV-027"
	TraceForwardEmail    = "LV-028"
	TaskInventory        = "INVENTORY"
	TaskEmail            = "EMAIL"
)

var (
	ErrPrepTasksRequired  = errors.New("persiapan cuti wajib dipilih minimal satu untuk cuti 5 hari atau lebih")
	ErrItemsRequired      = errors.New("barang inventaris wajib diisi")
	ErrItemsTooLong       = errors.New("barang inventaris maksimal 200 karakter")
	ErrInvalidForwardUser = errors.New("surel harus dialihkan ke satu karyawan lain bukan pemohon")
)

func (r LeaveRequest) ValidatePreparationSelection(actorID string, tasks []string) error {
	if actorID != r.EmployeeID { return ErrForbidden }
	if r.Status != StatusApproved { return ErrConflict }
	if r.Days >= 5 && len(tasks) == 0 { return ErrPrepTasksRequired }
	for _, t := range tasks {
		if t != TaskInventory && t != TaskEmail { return ErrBadRequest }
	}
	return nil
}

func (r LeaveRequest) ValidateInventory(actorID, items string) error {
	if actorID != r.EmployeeID { return ErrForbidden }
	trimmed := strings.TrimSpace(items)
	if trimmed == "" { return ErrItemsRequired }
	if len([]rune(items)) > 200 { return ErrItemsTooLong }
	return nil
}

func (r LeaveRequest) ValidateForward(actorID, forwardToID string) error {
	if actorID != r.EmployeeID { return ErrForbidden }
	if forwardToID == "" || forwardToID == r.EmployeeID { return ErrInvalidForwardUser }
	return nil
}
```

**Kriteria penerimaan:**

- ValidatePreparationSelection mengembalikan ErrForbidden jika aktor bukan pemohon
- ValidatePreparationSelection mengembalikan ErrPrepTasksRequired jika Days >= 5 dan tasks kosong
- ValidateInventory menolak string kosong dan string lebih dari 200 karakter Unicode
- ValidateForward menolak forwardToID yang kosong atau sama dengan pemohon

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S7. Perbarui interface Store dan implementasikan use case SelectPreparations, ReturnInventory, serta ForwardEmail

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

Menambahkan method SavePreparations(ctx context.Context, reqID string, tasks []string) error, SaveInventoryReturn(ctx context.Context, reqID string, actorID string, items string, trace string) error, dan SaveEmailForwarding(ctx context.Context, reqID string, actorID string, forwardToID string, trace string) error pada interface Store di layer application. Menambahkan implementasi method Service.SelectPreparations(ctx context.Context, actorID string, reqID string, tasks []string) error untuk memvalidasi dan mencatat tugas persiapan yang dipilih pemohon. Menambahkan method Service.ReturnInventory(ctx context.Context, actorID string, reqID string, items string) error dan Service.ForwardEmail(ctx context.Context, actorID string, reqID string, forwardToID string) error yang memvalidasi permohonan melalui s.Store.Request, mengecek otorisasi pemohon dan validitas input, serta memanggil SaveInventoryReturn dan SaveEmailForwarding dengan trace 'LV-027' dan 'LV-028'.

**Alasan:** Memisahkan pemilihan persiapan ke use case tersendiri yang dipanggil oleh karyawan setelah permohonan disetujui, dan mengimplementasikan aksi penyelesaian tugas persiapan inventaris dan surel sesuai BPMN.

```go
type Store interface {
	// ... existing methods
	SavePreparations(ctx context.Context, reqID string, tasks []string) error
	SaveInventoryReturn(ctx context.Context, reqID string, actorID string, items string, trace string) error
	SaveEmailForwarding(ctx context.Context, reqID string, actorID string, forwardToID string, trace string) error
}

func (s Service) SelectPreparations(ctx context.Context, actorID, reqID string, tasks []string) error {
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return err }
	if err := req.ValidatePreparationSelection(actorID, tasks); err != nil { return err }
	return s.Store.SavePreparations(ctx, reqID, tasks)
}

func (s Service) ReturnInventory(ctx context.Context, actorID, reqID, items string) error {
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return err }
	if err := req.ValidateInventory(actorID, items); err != nil { return err }
	return s.Store.SaveInventoryReturn(ctx, reqID, actorID, items, domain.TraceReturnInventory)
}

func (s Service) ForwardEmail(ctx context.Context, actorID, reqID, toID string) error {
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return err }
	if _, err := s.Store.Employee(ctx, toID); err != nil { return err }
	if err := req.ValidateForward(actorID, toID); err != nil { return err }
	return s.Store.SaveEmailForwarding(ctx, reqID, actorID, toID, domain.TraceForwardEmail)
}
```

**Kriteria penerimaan:**

- SelectPreparations memvalidasi pilihan tugas pemohon dan memanggil Store.SavePreparations
- ReturnInventory memvalidasi actorID dan panjang items <= 200, lalu memanggil Store.SaveInventoryReturn dengan trace LV-027
- ForwardEmail memverifikasi toID ada di sistem dan bukan pemohon, lalu memanggil Store.SaveEmailForwarding dengan trace LV-028

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S8. Daftarkan rute HTTP dan handler untuk select-preparations, inventory, dan forward-email

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S6, S7

Menambahkan rute baru pada Handler.Register: POST /api/v1/leave-requests/{id}/preparations, POST /api/v1/leave-requests/{id}/inventory, dan POST /api/v1/leave-requests/{id}/forward-email. Mengimplementasikan handler selectPreparations, returnInventory, dan forwardEmail yang membaca actor dari ActorHeader, mendecode payload json yang sesuai, memanggil service usecase terkait, dan memetakan error domain (ErrPrepTasksRequired, ErrItemsRequired, ErrItemsTooLong, ErrInvalidForwardUser) ke status kode HTTP yang sesuai (400 Bad Request / 403 Forbidden / 409 Conflict / 422 Unprocessable Entity) di slice failures.

**Alasan:** Mengekspos endpoint REST API untuk karyawan memilih tugas persiapan cuti (LV-003 branching) dan menyelesaikan masing-masing tugas persiapan LV-027 dan LV-028.

```go
func (h Handler) Register(mux *http.ServeMux) {
	// ... existing routes
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/preparations", h.selectPreparations)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/inventory", h.returnInventory) // LV-027
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/forward-email", h.forwardEmail) // LV-028
}

func (h Handler) selectPreparations(w http.ResponseWriter, r *http.Request) {
	var in struct{ Tasks []string `json:"tasks"` }
	if !decode(w, r, &in) { return }
	if err := h.Service.SelectPreparations(r.Context(), actor(r), r.PathValue("id"), in.Tasks); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "preparations selected"})
}

func (h Handler) returnInventory(w http.ResponseWriter, r *http.Request) {
	var in struct{ Items string `json:"items"` }
	if !decode(w, r, &in) { return }
	if err := h.Service.ReturnInventory(r.Context(), actor(r), r.PathValue("id"), in.Items); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "inventory returned"})
}

func (h Handler) forwardEmail(w http.ResponseWriter, r *http.Request) {
	var in struct{ ForwardToID string `json:"forwardToId"` }
	if !decode(w, r, &in) { return }
	if err := h.Service.ForwardEmail(r.Context(), actor(r), r.PathValue("id"), in.ForwardToID); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "email forwarded"})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/preparations menerima tasks array dan memanggil SelectPreparations
- POST /api/v1/leave-requests/{id}/inventory menerima items string dan memanggil ReturnInventory
- POST /api/v1/leave-requests/{id}/forward-email menerima forwardToId string dan memanggil ForwardEmail
- Error domain baru dipetakan ke status HTTP 400 atau 403 atau 422 melalui fail()

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S9. Perbarui client API frontend untuk mendukung pemilihan persiapan, pengembalian inventaris, dan pengalihan surel

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S6, S7

Menambahkan interface SelectPreparationsInput { tasks: string[] }, ReturnInventoryInput { items: string }, dan ForwardEmailInput { forwardToId: string }. Menambahkan fungsi selectLeavePreparations(actorId: string, id: string, input: SelectPreparationsInput): Promise<void>, returnInventory(actorId: string, id: string, input: ReturnInventoryInput): Promise<void>, dan forwardEmail(actorId: string, id: string, input: ForwardEmailInput): Promise<void> yang memanggil HTTP API backend.

**Alasan:** Menyediakan fungsi klien HTTP yang dipanggil oleh antarmuka formulir frontend pada langkah persiapan cuti, pengembalian inventaris, dan pengalihan surel.

```ts
export interface SelectPreparationsInput {
  tasks: string[];
}

export interface ReturnInventoryInput {
  items: string;
}

export interface ForwardEmailInput {
  forwardToId: string;
}

/** Pemilihan tugas persiapan cuti oleh pemohon */
export function selectLeavePreparations(actorId: string, id: string, input: SelectPreparationsInput): Promise<void> {
  return api<void>(`/leave-requests/${id}/preparations`, actorId, { method: "POST", body: JSON.stringify(input) });
}

/** LV-027 Kembalikan barang inventaris */
export function returnInventory(actorId: string, id: string, input: ReturnInventoryInput): Promise<void> {
  return api<void>(`/leave-requests/${id}/inventory`, actorId, { method: "POST", body: JSON.stringify(input) });
}

/** LV-028 Alihkan surel kantor */
export function forwardEmail(actorId: string, id: string, input: ForwardEmailInput): Promise<void> {
  return api<void>(`/leave-requests/${id}/forward-email`, actorId, { method: "POST", body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- Fungsi selectLeavePreparations mengirim request POST ke /api/v1/leave-requests/{id}/preparations
- Fungsi returnInventory mengirim request POST ke /api/v1/leave-requests/{id}/inventory
- Fungsi forwardEmail mengirim request POST ke /api/v1/leave-requests/{id}/forward-email

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S10. Integrasikan alur tugas persiapan cuti ke dalam LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S8, S9

Menampilkan form tugas persiapan cuti (InventoryReturnForm dan LeaveForwardEmailForm) pada panel pemohon ketika permohonan disetujui dan memiliki tugas persiapan yang belum rampung.

**Alasan:** Memenuhi checklist ui.outcome dan ui.screen untuk menghubungkan antarmuka pemohon dengan tugas persiapan cuti sesuai alur BPMN.

```tsx
import { InventoryReturnForm } from "./inventory-return-form";
import { LeaveForwardEmailForm } from "./leave-forward-email-form";

// Pada render LeaveWorkspace saat bukan manager atau untuk permintaan pemohon:
{requests
  .filter((r) => r.employeeId === actorId && r.status === "APPROVED" && (r.preparations?.some((p: any) => !p.completed)))
  .map((req) => (
    <section key={req.id} className="leave-prep-section">
      {req.preparations?.map((p: any) => (
        !p.completed && p.taskType === "INVENTORY" ? (
          <InventoryReturnForm key={p.id} actorId={actorId} requestId={req.id} onSuccess={reload} />
        ) : !p.completed && p.taskType === "EMAIL" ? (
          <LeaveForwardEmailForm key={p.id} actorId={actorId} requestId={req.id} employees={employees} onSuccess={reload} />
        ) : null
      ))}
    </section>
  ))}
```

**Kriteria penerimaan:**

- Tugas persiapan kembalikan inventaris tampil jika permohonan memiliki task INVENTORY yang belum selesai
- Tugas alihkan surel tampil jika permohonan memiliki task EMAIL yang belum selesai
- Form persiapan otomatis hilang atau diperbarui setelah onSuccess memanggil reload

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S11. Buat komponen formulir pemilihan tugas persiapan cuti

**CREATE** `frontend/features/leave/leave-prep-form.tsx` · `LeavePrepForm` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S8, S9

Membuat form atau kendali pemilihan cabang persiapan cuti (checkbox untuk inventaris dan alihkan surel) yang memvalidasi minimal satu opsi dipilih jika cuti 5 hari atau lebih.

**Alasan:** Menjalankan persyaratan BPMN pada gateway inclusive OR (C3/C4) di mana karyawan memilih persiapan yang perlu dilakukan, paling sedikit satu.

```tsx
"use client";

import { useState } from "react";

interface LeavePrepFormProps {
  days: number;
  onSelected: (tasks: string[]) => void;
}

export function LeavePrepForm({ days, onSelected }: LeavePrepFormProps) {
  const [inventory, setInventory] = useState(false);
  const [email, setEmail] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const selected: string[] = [];
    if (inventory) selected.push("INVENTORY");
    if (email) selected.push("EMAIL");
    if (days >= 5 && selected.length === 0) {
      setError("Pilih minimal satu persiapan untuk cuti 5 hari atau lebih.");
      return;
    }
    setError(null);
    onSelected(selected);
  }

  return (
    <form onSubmit={handleSubmit} className="leave-prep-form">
      <label><input type="checkbox" checked={inventory} onChange={(e) => setInventory(e.target.checked)} /> Kembalikan barang inventaris</label>
      <label><input type="checkbox" checked={email} onChange={(e) => setEmail(e.target.checked)} /> Alihkan surel kantor</label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit">Lanjutkan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form menampilkan checkbox untuk barang inventaris dan alih surel
- Jika hari >= 5 dan tidak ada opsi yang dicentang, form menampilkan pesan validasi error
- Memanggil callback onSelected dengan array task yang dipilih saat validasi berhasil

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Perbarui label status dan kamus status cuti

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S8, S9

Menambahkan label status terkait persiapan cuti jika diperlukan dan memastikan konstanta STATUS_LABEL mendukung pemetaan status cuti sesuai perubahan alur.

**Alasan:** Sesuai keputusan analis C6 checklist ui.status_label untuk melengkapi representasi teks status pengajuan pada tabel 'Permintaan saya'.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki pemetaan string untuk seluruh status LeaveStatus yang valid
- Komponen yang mengimpor STATUS_LABEL tidak mengalami error kompilasi TypeScript

**Bukti:**

- `frontend/features/leave/status.ts:1-9` (exemplar)

#### S13. Buat komponen formulir pengembalian barang inventaris

**CREATE** `frontend/features/leave/inventory-return-form.tsx` · `InventoryReturnForm` · disimpulkan · 95%

Bergantung pada: S8, S9

Membuat komponen form untuk tugas LV-027 bagi pemohon cuti untuk mengisi rincian barang inventaris yang dikembalikan dengan batasan maksimal 200 karakter.

**Alasan:** Sesuai tugas BPMN 'Kembalikan barang inventaris' (LV-027) dan checklist ui.screen.

```tsx
"use client";

import { useState, FormEvent } from "react";
import { returnInventory } from "@/lib/api";

interface InventoryReturnFormProps {
  actorId: string;
  requestId: string;
  onSuccess: () => void;
}

export function InventoryReturnForm({ actorId, requestId, onSuccess }: InventoryReturnFormProps) {
  const [items, setItems] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (items.trim().length === 0) {
      setError("Barang inventaris wajib diisi.");
      return;
    }
    if (items.length > 200) {
      setError("Barang inventaris maksimal 200 karakter.");
      return;
    }
    setSubmitting(true);
    try {
      await returnInventory(actorId, requestId, { items });
      onSuccess();
    } catch (err: any) {
      setError(err?.message || "Gagal menyimpan pengembalian inventaris.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h3>Kembalikan barang inventaris</h3>
      <textarea maxLength={200} value={items} onChange={(e) => setItems(e.target.value)} required rows={3} placeholder="Tulis barang yang dikembalikan..." />
      <small>{items.length}/200 karakter</small>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={submitting}>Simpan Pengembalian</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Textarea memiliki batasan input maksimal 200 karakter
- Form menolak pengiriman kosong dengan memunculkan pesan error
- Memanggil API returnInventory dengan payload items dan memicu callback onSuccess jika berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S14. Tampilkan status persiapan cuti pada daftar permintaan

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 90%

Bergantung pada: S8, S9

Menambahkan kolom atau indikator status penyelesaian tugas persiapan cuti pada tabel daftar permintaan agar pemohon dapat melihat ringkasan tugas persiapannya.

**Alasan:** Sesuai keputusan analis C5 checklist ui.status_label untuk menampilkan rincian kesiapan cuti.

```tsx
                  <tr>
                    {showEmployee && <th scope="col">Karyawan</th>}
                    <th scope="col">Tanggal</th>
                    <th scope="col">Hari</th>
                    <th scope="col">Status</th>
                    <th scope="col">Persiapan</th>
                    <th scope="col">Catatan</th>
                  </tr>
// Dalam rows:
                  <td>
                    {r.preparations && r.preparations.length > 0 ? (
                      r.preparations.every((p: any) => p.completed) ? "Selesai" : "Perlu Persiapan"
                    ) : "—"}
                  </td>
```

**Kriteria penerimaan:**

- Kolom persiapan menampilkan tanda jika pengajuan memerlukan persiapan cuti
- Menampilkan status 'Selesai' jika seluruh tugas persiapan terpenuhi

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S15. Buat komponen formulir pengalihan surel kantor

**CREATE** `frontend/features/leave/leave-forward-email-form.tsx` · `LeaveForwardEmailForm` · disimpulkan · 95%

Bergantung pada: S8, S9

Membuat komponen form untuk tugas LV-028 bagi pemohon cuti untuk memilih satu karyawan pengganti (bukan pemohon) sebagai tujuan pengalihan surel.

**Alasan:** Sesuai tugas BPMN 'Alihkan surel kantor' (LV-028) dan checklist ui.screen.

```tsx
"use client";

import { useState, FormEvent } from "react";
import { forwardEmail, Employee } from "@/lib/api";

interface LeaveForwardEmailFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onSuccess: () => void;
}

export function LeaveForwardEmailForm({ actorId, requestId, employees, onSuccess }: LeaveForwardEmailFormProps) {
  const [forwardToId, setForwardToId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const candidates = employees.filter((e) => e.id !== actorId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!forwardToId) {
      setError("Pilih karyawan penerima pengalihan surel.");
      return;
    }
    setSubmitting(true);
    try {
      await forwardEmail(actorId, requestId, { forwardToId });
      onSuccess();
    } catch (err: any) {
      setError(err?.message || "Gagal mengalihkan surel.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h3>Alihkan surel kantor</h3>
      <select value={forwardToId} onChange={(e) => setForwardToId(e.target.value)} required>
        <option value="">-- Pilih karyawan --</option>
        {candidates.map((c) => (
          <option key={c.id} value={c.id}>{c.name}</option>
        ))}
      </select>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={submitting}>Simpan Pengalihan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Dropdown karyawan tidak menampilkan nama pemohon cuti (actorId)
- Form memvalidasi bahwa pilihan karyawan penerima wajib dipilih
- Memanggil API forwardEmail dan mengeksekusi callback onSuccess saat berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S16. Tambahkan gaya styling untuk komponen persiapan cuti

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10, S12, S13, S14, S15

Menambahkan class styling CSS untuk `.leave-prep-form` dan `.leave-prep-section` dengan memanfaatkan token desain dan layout yang konsisten.

**Alasan:** Memenuhi checklist style.screen untuk tugas baru C5 dan C6 agar serasi dengan antarmuka formulir yang ada.

```css
.leave-prep-section {
  display: grid;
  gap: 16px;
  margin-top: 16px;
}

.leave-prep-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 8px;
}

.leave-prep-form label {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}
```

**Kriteria penerimaan:**

- Formulir dan kontrol persiapan tertata rapi sesuai layout grid kartu permohonan
- Elemen checkbox dan pesan validasi memiliki jarak visual yang proporsional

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S17. Uji aturan cabang persetujuan cuti dan kombinasi tugas persiapan pada domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S10, S11

Perbarui TestApproveRecordsTheDecision dan tambahkan sub-test untuk memvalidasi: (1) Cuti disetujui < 5 hari tidak memerlukan tugas persiapan (prepTasks kosong) dan berhasil disetujui (C1), (2) Cuti disetujui >= 5 hari wajib memilih minimal satu persiapan (gagal ErrPrepTasksRequired jika kosong) (C2, C4), (3) Berbagai kombinasi persiapan valid: ['INVENTORY'], ['EMAIL'], atau keduanya ['INVENTORY', 'EMAIL'] (C3, C4), dan (4) Validasi ValidateInventory (maks 200 karakter, hanya aktor pemohon) dan ValidateForward (bukan pemohon).

**Alasan:** Sesuai keputusan analis dan aturan bisnis BPMN: 'Catat cuti disetujui' memiliki percabangan XOR 'Cuti 5 hari atau lebih?'. Jika Ya, masuk ke XOR-OR stack persiapan (paling sedikit satu: inventaris, alihkan surel).

```go
func TestApproveDecisionWithPreparations(t *testing.T) {
	reqShort, _ := NewRequest(rina, day(17), day(19), "Singkat", now) // 3 hari
	// Cuti < 5 hari sukses tanpa prepTasks
	if _, err := Decide(reqShort, budi, DecisionApprove, "", nil, now); err != nil {
		t.Fatalf("cuti < 5 hari gagal disetujui: %v", err)
	}

	reqLong, _ := NewRequest(rina, day(10), day(15), "Panjang", now) // 6 hari
	// Cuti >= 5 hari tanpa prepTasks harus gagal
	if _, err := Decide(reqLong, budi, DecisionApprove, "", nil, now); !errors.Is(err, ErrPrepTasksRequired) {
		t.Fatalf("want ErrPrepTasksRequired, got %v", err)
	}

	// Kombinasi valid: INVENTORY, EMAIL, atau keduanya
	for _, tasks := range [][]string{{"INVENTORY"}, {"EMAIL"}, {"INVENTORY", "EMAIL"}} {
		got, err := Decide(reqLong, budi, DecisionApprove, "", tasks, now)
		if err != nil || len(got.PreparationTasks) != len(tasks) {
			t.Fatalf("gagal untuk tasks %v: %v", tasks, err)
		}
	}
}
```

**Kriteria penerimaan:**

- Decide dengan durasi < 5 hari berhasil tanpa tugas persiapan.
- Decide dengan durasi >= 5 hari dan daftar persiapan kosong mengembalikan ErrPrepTasksRequired.
- Decide dengan durasi >= 5 hari berhasil saat diberikan ['INVENTORY'], ['EMAIL'], atau keduanya.
- ValidateInventory menolak jika bukan pemohon atau teks > 200 karakter.
- ValidateForward menolak jika dialihkan ke diri pemohon sendiri.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S18. Perbarui pengujian HTTP handler untuk persetujuan cuti dan tambahkan rute inventory serta forward-email

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S16

Sesuaikan TestSubmitThenApprove agar mendukung pengiriman payload opsional `preparationTasks` pada endpoint POST /api/v1/leave-requests/{id}/approve. Tambahkan pengujian TestReturnInventoryHandler dan TestForwardEmailHandler untuk memastikan HTTP endpoint POST /api/v1/leave-requests/{id}/inventory dan POST /api/v1/leave-requests/{id}/forward-email mengembalikan status 200 OK saat payload valid, serta 400/403/422 saat payload tidak sesuai.

**Alasan:** Memastikan perubahan kontrak HTTP API handler terverifikasi pada level integrasi HTTP adapter.

```go
func TestReturnInventoryAndForwardEmailHandlers(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Inventory HTTP POST test
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/inventory", "e-rina", `{"items":"Monitor & Laptop"}`)
	if code != http.StatusOK {
		t.Fatalf("inventory return: want 200, got %d", code)
	}

	// Forward Email HTTP POST test
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/forward-email", "e-rina", `{"forwardToId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("forward email: want 200, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/inventory mengembalikan HTTP 200 OK untuk payload valid.
- Endpoint POST /api/v1/leave-requests/{id}/forward-email mengembalikan HTTP 200 OK untuk payload valid.
- TestSubmitThenApprove tetap lulus dengan penyesuaian payload approve.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S19. Perbarui pengujian PostgreSQL Store untuk penyimpanan tugas persiapan dan event trace LV-027

**MODIFY** `backend/internal/leave/adapter/postgres/store_test.go` · `TestCreateDecideAndTrace` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S16

Perbarui TestCreateDecideAndTrace pada store_test.go untuk memverifikasi penyimpanan baris tabel `leave_preparations` saat cuti disetujui (>= 5 hari), pemanggilan `SaveInventoryReturn` yang memperbarui baris leave_preparations menjadi completed=TRUE, dan pencatatan event 'LV-027' ke tabel `leave_events`.

**Alasan:** Memverifikasi integrasi PostgreSQL database store terkait transaksi penyimpanan keputusan cuti dengan tugas persiapan dan eksekusi tugas pengembalian inventaris.

```go
func TestSaveInventoryReturnAndPrepTasks(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	budi, _ := store.Employee(ctx, "e-budi")
	req, _ := domain.NewRequest(rina, day(10), day(16), "Cuti panjang", now) // 7 hari
	created, _ := store.Create(ctx, req, domain.TraceSubmit)

	approved, _ := domain.Decide(created, budi, domain.DecisionApprove, "", []string{"INVENTORY"}, now.Add(time.Hour))
	if err := store.SaveDecision(ctx, approved, domain.TraceApprove); err != nil {
		t.Fatalf("save decision: %v", err)
	}

	if err := store.SaveInventoryReturn(ctx, created.ID, "e-rina", "Laptop Lenovo", domain.TraceReturnInventory); err != nil {
		t.Fatalf("save inventory return: %v", err)
	}
}
```

**Kriteria penerimaan:**

- SaveDecision menyisipkan data ke `leave_preparations` saat permintaan disetujui dengan durasi >= 5 hari.
- SaveInventoryReturn berhasil mengupdate kolom returned_items dan completed=TRUE pada tabel `leave_preparations`.
- Event dengan trace 'LV-027' tercatat pada tabel `leave_events`.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store_test.go:38-77` (baseline)

#### S20. Buat unit test komponen LeavePrepForm

**CREATE** `frontend/features/leave/leave-prep-form.test.tsx` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S11

Buat file test leave-prep-form.test.tsx untuk memverifikasi komponen `LeavePrepForm`. Tes mencakup: (1) Menampilkan opsi checkbox inventaris dan surel, (2) Memvalidasi bahwa jika durasi cuti >= 5 hari dan tidak ada opsi yang dicentang saat disubmit, pesan kesalahan ditampilkan dan callback `onSelected` tidak dipanggil, (3) Memanggil `onSelected` dengan daftar tugas yang sesuai saat satu atau kedua checkbox dipilih.

**Alasan:** Memastikan antarmuka pemilihan cabang XOR-OR stack divalidasi dengan tepat di sisi klien sesuai catatan diagram BPMN: 'Karyawan memilih persiapan yang perlu ia lakukan, paling sedikit satu.'

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { LeavePrepForm } from "./leave-prep-form";

describe("LeavePrepForm", () => {
  it("validates at least one option selected when days >= 5", async () => {
    const onSelected = vi.fn();
    const user = userEvent.setup();
    render(<LeavePrepForm days={5} onSelected={onSelected} />);

    await user.click(screen.getByRole("button", { name: "Lanjutkan" }));
    expect(screen.getByText("Pilih minimal satu persiapan untuk cuti 5 hari atau lebih.")).toBeInTheDocument();
    expect(onSelected).not.toHaveBeenCalled();
  });

  it("submits selected tasks when checkboxes are checked", async () => {
    const onSelected = vi.fn();
    const user = userEvent.setup();
    render(<LeavePrepForm days={5} onSelected={onSelected} />);

    await user.click(screen.getByLabelText(/Kembalikan barang inventaris/i));
    await user.click(screen.getByRole("button", { name: "Lanjutkan" }));
    expect(onSelected).toHaveBeenCalledWith(["INVENTORY"]);
  });
});
```

**Kriteria penerimaan:**

- Pesan error tampil bila submit dilakukan tanpa memilih persiapan untuk cuti >= 5 hari.
- Callback onSelected dipanggil dengan array tugas yang dipilih jika validasi berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S21. Uji use case pengembalian inventaris dan pengalihan surel di Service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S16

Tambahkan pengujian fungsi ReturnInventory dan ForwardEmail pada service_test.go. Pastikan ReturnInventory berhasil memanggil SaveInventoryReturn dengan trace domain.TraceReturnInventory ('LV-027'), menolak jika pemanggil bukan pemohon atau teks lebih dari 200 karakter. Pastikan ForwardEmail memanggil SaveEmailForwarding dengan trace domain.TraceForwardEmail ('LV-028'), dan menolak jika penerima surel adalah pemohon itu sendiri atau tidak terdaftar.

**Alasan:** Menguji alur transisi aktivitas baru 'Kembalikan barang inventaris' (LV-027) dan 'Alihkan surel kantor' (LV-028), termasuk permission check (hanya karyawan pemohon) dan validasi target.

```go
func TestPreparationUseCases(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	// Uji ReturnInventory pemohon (sukses)
	err := svc.ReturnInventory(context.Background(), "e-rina", created.ID, "Laptop Dell XPS")
	if err != nil {
		t.Fatalf("ReturnInventory unexpected error: %v", err)
	}

	// Uji ReturnInventory bukan pemohon (gagal)
	if err := svc.ReturnInventory(context.Background(), "e-dimas", created.ID, "Laptop"); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Uji ForwardEmail pemohon ke Dimas (sukses)
	err = svc.ForwardEmail(context.Background(), "e-rina", created.ID, "e-dimas")
	if err != nil {
		t.Fatalf("ForwardEmail unexpected error: %v", err)
	}

	// Uji ForwardEmail ke diri sendiri (gagal)
	if err := svc.ForwardEmail(context.Background(), "e-rina", created.ID, "e-rina"); !errors.Is(err, domain.ErrInvalidForwardUser) {
		t.Fatalf("want ErrInvalidForwardUser, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- ReturnInventory berhasil jika dipanggil oleh pemilik permohonan dengan teks <= 200 karakter.
- ReturnInventory menghasilkan ErrForbidden jika dipanggil oleh karyawan lain.
- ForwardEmail berhasil jika dipanggil oleh pemohon dengan karyawan pengganti yang sah.
- ForwardEmail menghasilkan ErrInvalidForwardUser jika dialihkan ke diri pemohon sendiri.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S22. Buat unit test komponen InventoryReturnForm

**CREATE** `frontend/features/leave/inventory-return-form.test.tsx` · `InventoryReturnFormTest` · disimpulkan · 95%

Bergantung pada: S16

Buat file test inventory-return-form.test.tsx untuk memverifikasi komponen `InventoryReturnForm`. Tes mencakup: (1) Memvalidasi input wajib diisi, (2) Memvalidasi batas maksimal 200 karakter, (3) Memanggil fungsi API `returnInventory` dengan parameter actorId, requestId, dan items yang sesuai, lalu memanggil `onSuccess`.

**Alasan:** Sesuai catatan tugas user task LV-027: 'Karyawan menulis barang yang dikembalikan, paling banyak 200 karakter.'

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { InventoryReturnForm } from "./inventory-return-form";

afterEach(() => vi.restoreAllMocks());

describe("InventoryReturnForm", () => {
  it("submits inventory items and calls onSuccess", async () => {
    const returnSpy = vi.spyOn(api, "returnInventory").mockResolvedValue();
    const onSuccess = vi.fn();
    const user = userEvent.setup();
    render(<InventoryReturnForm actorId="e-rina" requestId="r1" onSuccess={onSuccess} />);

    await user.type(screen.getByPlaceholderText(/Tulis barang yang dikembalikan/i), "Laptop Dell XPS 15");
    await user.click(screen.getByRole("button", { name: "Simpan Pengembalian" }));

    expect(returnSpy).toHaveBeenCalledWith("e-rina", "r1", { items: "Laptop Dell XPS 15" });
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Form menolak pengiriman string kosong.
- Komponen memanggil API returnInventory dengan payload yang sesuai.
- onSuccess terpanggil setelah API returnInventory selesai.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S23. Buat unit test komponen LeaveForwardEmailForm

**CREATE** `frontend/features/leave/leave-forward-email-form.test.tsx` · `LeaveForwardEmailFormTest` · disimpulkan · 95%

Bergantung pada: S16

Buat file test leave-forward-email-form.test.tsx untuk memverifikasi form alihkan surel kantor `LeaveForwardEmailForm`. Pastikan kandidat karyawan dalam dropdown tidak menyertakan diri pemohon sendiri (actorId), memvalidasi keharusan memilih penerima, memanggil API `forwardEmail`, dan memanggil callback `onSuccess`.

**Alasan:** Sesuai catatan tugas user task LV-028: 'Surel dialihkan ke satu karyawan lain, bukan pemohon.'

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveForwardEmailForm } from "./leave-forward-email-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveForwardEmailForm", () => {
  const employees = [
    { id: "e-rina", name: "Rina", role: "EMPLOYEE" as const },
    { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" as const },
  ];

  it("filters out applicant and forwards email to chosen candidate", async () => {
    const forwardSpy = vi.spyOn(api, "forwardEmail").mockResolvedValue();
    const onSuccess = vi.fn();
    const user = userEvent.setup();
    render(<LeaveForwardEmailForm actorId="e-rina" requestId="r1" employees={employees} onSuccess={onSuccess} />);

    expect(screen.queryByText("Rina")).not.toBeInTheDocument();
    expect(screen.getByText("Dimas")).toBeInTheDocument();

    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.click(screen.getByRole("button", { name: "Simpan Pengalihan" }));

    expect(forwardSpy).toHaveBeenCalledWith("e-rina", "r1", { forwardToId: "e-dimas" });
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Dropdown pilihan tidak menampilkan pemohon (actorId).
- Komponen memanggil API forwardEmail dengan forwardToId yang dipilih.
- onSuccess dipanggil setelah API berhasil dieksekusi.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `state.guard`: ditangani (S6)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Cuti 5 hari atau lebih?' dievaluasi secara otomatis oleh sistem berdasarkan data pengajuan (lama hari), bukan input manual pengguna pada antarmuka.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `api.decision`: tidak berlaku (Tidak ada nilai input parameter baru pada API karena percabangan 'Tidak' dievaluasi oleh sistem berdasarkan durasi hari cuti yang tersimpan.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `usecase.branch`: ditangani (S6)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `test.branches`: ditangani (S17)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.guard`: ditangani (S6)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Cuti 5 hari atau lebih?' dievaluasi otomatis oleh sistem berdasarkan data pengajuan yang tersimpan (lama_cuti), bukan dipilih secara manual oleh pengguna di UI.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.decision`: tidak berlaku (Tidak ada penambahan input parameter pada API karena percabangan 'Ya' ditentukan secara internal oleh sistem dari atribut cuti yang sudah ada.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.branches`: ditangani (S17)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `state.guard`: ditangani (S6)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `ui.outcome`: ditangani (S10)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `api.decision`: ditangani (S8)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `test.branches`: ditangani (S17)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.record_chosen`: ditangani (S1, S3)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.sync_chosen`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.choose`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.after_block`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `ui.choice`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.client`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.combinations`: ditangani (S17)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.ui`: ditangani (S20)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.existing`: ditangani (S18, S19)
- `ACTIVITY_ADDED:LV-027` `ui.screen`: ditangani (S10, S13)
- `ACTIVITY_ADDED:LV-027` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-027` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-027` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-027` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-027` `usecase.handler`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-027` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-027` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-027` `ui.status_label`: ditangani (S12, S14)
- `ACTIVITY_ADDED:LV-027` `test.flow`: ditangani (S18, S19, S21)
- `ACTIVITY_ADDED:LV-027` `test.ui`: ditangani (S22)
- `ACTIVITY_ADDED:LV-028` `ui.screen`: ditangani (S10, S15)
- `ACTIVITY_ADDED:LV-028` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-028` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-028` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-028` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-028` `usecase.handler`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-028` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-028` `db.schema`: ditangani (S1, S2, S5)
- `ACTIVITY_ADDED:LV-028` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-028` `test.flow`: ditangani (S18, S21)
- `ACTIVITY_ADDED:LV-028` `test.ui`: ditangani (S23)

## Asumsi

- Perhitungan lama_cuti tetap menggunakan selisih hari inklusif (kedua ujung dihitung) sesuai data hari yang tersimpan pada pengajuan cuti.
- Nilai `lama_cuti` diambil langsung dari atribut `days` pada model `LeaveRequest` yang telah dihitung sejak pengajuan.
- Pemilihan persiapan cuti (ada_inventaris dan/atau perlu_alih_surel) dapat ditentukan oleh karyawan sebelum atau sesudah persetujuan, namun dievaluasi saat memasuki percabangan inklusif setelah disetujui jika cuti >= 5 hari.
- Pilihan persiapan (ada_inventaris, perlu_alih_surel) ditentukan atau divalidasi saat pengajuan cuti berdurasi >= 5 hari disetujui.
- Formulir pengembalian barang inventaris ditampilkan kepada karyawan pemohon cuti ketika permintaan cuti disetujui untuk cuti 5 hari atau lebih dan cabang 'ada_inventaris' dipilih.
- Daftar karyawan yang dapat dipilih untuk pengalihan surel diambil dari endpoint GET /api/v1/employees yang sudah ada.
- Tugas ini hanya muncul untuk pemohon yang permintaan cutinya berdurasi >= 5 hari dan memilih opsi perlu_alih_surel.

## Risiko

- Kapan dan oleh siapa opsi cabang persiapan (ada_inventaris, perlu_alih_surel) dipilih: apakah disimpan saat pengajuan cuti awal (Ajukan permintaan cuti) atau saat atasan menyetujui permintaan cuti?
- Apakah penentuan cabang persiapan cuti (ada_inventaris vs perlu_alih_surel) dilakukan oleh karyawan saat mengajukan cuti awal atau dipilih oleh karyawan setelah cuti disetujui, karena catatan proses menyatakan 'Karyawan memilih persiapan yang perlu ia lakukan' sementara XOR-OR stack dipicu setelah persetujuan atasan.
- Jika backend belum menyertakan data leave_preparations di dalam respons listLeaveRequests, frontend tidak dapat mendeteksi apakah suatu permohonan disetujui masih memiliki tugas persiapan yang tertunda.
- Apakah tugas persiapan cuti (pengembalian inventaris dan pengalihan surel) harus diselesaikan sebelum tanggal mulai cuti tiba, atau apakah ada batas waktu penyelesaian tersendiri yang perlu divalidasi sistem?
- Jika cuti >= 5 hari sudah disetujui, perlu dipastikan di level UI dan endpoint apakah pemohon dapat mengubah pilihan persiapan setelah disimpan atau apakah pilihan tersebut bersifat final.
- Perlu dipastikan alur transisi status akhir cuti ('Lihat keputusan cuti') tidak dapat dianggap tuntas sebelum seluruh cabang persiapan yang dipilih (inklusif/OR) selesai dijalankan oleh pemohon.

## Temuan reviewer lain

- **medium** (S3, S18): Pada langkah S3 dan S18, inisialisasi tugas persiapan (`leave_preparations`) dikaitkan dengan proses persetujuan oleh atasan (`SaveDecision` / `POST /approve`), padahal diagram BPMN dan catatan C3 menegaskan bahwa pemilihan persiapan dilakukan oleh karyawan pemohon ('Karyawan memilih persiapan yang perlu ia lakukan, paling sedikit satu'). Mengirimkan `preparationTasks` pada aksi persetujuan atasan mencampurkan wewenang aktor.
- **low** (S3, S7): Penamaan method pada interface Store di langkah S7 (`SavePreparations`) perlu dipastikan konsisten dengan implementasi postgres store pada langkah S3 (`SaveDecision`) untuk menghindari duplikasi mekanisme pencatatan persiapan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveInventoryReturn`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveEmailForwarding`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 150700 tokens · 164 s
