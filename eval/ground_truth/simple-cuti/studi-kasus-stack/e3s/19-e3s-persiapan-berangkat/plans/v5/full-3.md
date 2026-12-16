# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:06 UTC

## Ringkasan

Rencana perubahan ini menambahkan percabangan durasi cuti 5 hari atau lebih setelah persetujuan atasan, yang mengarah ke stack persiapan inklusif (XOR-OR stack) berisi tugas pengembalian inventaris dan pengalihan surel. Implementasi mencakup migrasi skema database, pembaruan layer domain dan usecase, penambahan endpoint API beserta handler, komponen antarmuka pengguna frontend, dan pengujian menyeluruh.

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

- **Perlu dikonfirmasi**: Apakah status penyimpanan `LeaveRequest` untuk cabang >= 5 hari tetap 'APPROVED' atau memerlukan status perantara baru (misalnya 'APPROVED_PENDING_PREPARATION') saat menunggu penyelesaian tugas persiapan oleh karyawan?
- **Perlu dikonfirmasi**: Kapan persisnya karyawan memilih persiapan cuti (ada_inventaris / perlu_alih_surel): apakah saat pengajuan awal atau dalam form/langkah terpisah setelah persetujuan manajer?
- **Perlu dikonfirmasi**: Bagaimana mekanisme penentuan apakah cuti membutuhkan persiapan 'Kembalikan barang inventaris' (ada_inventaris) dan/atau 'Alihkan surel kantor' (perlu_alih_surel): apakah dipilih oleh karyawan saat pengajuan awal atau ditentukan saat langkah persiapan dimulai?
- **Perlu dikonfirmasi**: Bagaimana mekanisme pemilihan cabang persiapan (ada_inventaris vs perlu_alih_surel) dilakukan oleh karyawan—apakah disimpan saat pengajuan cuti awal atau setelah persetujuan atasan?
- **Perlu dikonfirmasi**: Apakah pengalihan surel kantor memerlukan konfirmasi atau persetujuan penerimaan dari karyawan yang ditunjuk sebagai penerima alihan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | - | S5 | - | S15 |
| Catat cuti disetujui · `ADD_BRANCH` | - | S5 | - | S15 |
| Kembalikan barang inventaris · `ADD_DECISION` | - | S5, S6, S7 | S8, S9 | S15 |
| Kembalikan barang inventaris · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S10 | S15, S16, S17 |
| Kembalikan barang inventaris · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S9, S11, S12, S14 | S16, S18, S19 |
| Alihkan surel kantor · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S9, S12, S13, S14 | S16, S18, S20 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema tabel leave_preparations untuk XOR-OR stack persiapan cuti

**CREATE** `backend/migrations/000003_prep_stack.up.sql` · disimpulkan · 98%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Buat migrasi skema 000003_prep_stack.up.sql yang mendefinisikan tabel leave_preparations. Tabel ini menyimpan pilihan cabang persiapan pemohon (needs_inventory, needs_email_delegate) dengan batasan minimal memilih satu cabang (state.record_chosen). Untuk LV-027, sediakan kolom returned_inventory (maksimal 200 karakter) dan inventory_done_at. Untuk LV-028, sediakan email_delegatee_id (merujuk ke employees) dan email_done_at. Sediakan pula kolom status sinkronisasi XOR-OR stack stack_status ('PENDING', 'COMPLETED') untuk menampung status tunggu hingga semua cabang yang dipilih selesai sebelum bergerak ke tahap berikutnya (state.sync_chosen).

**Alasan:** Sesuai perubahan C4 (STACK_FORMED), C5 (LV-027), dan C6 (LV-028), cabang persiapan cuti membutuhkan persistensi cabang terpilih, batasan data karakter dan relasi karyawan, serta status penyelesaian XOR-OR stack yang memastikan alur sinkronisasi sebelum merger.

```sql
CREATE TABLE leave_preparations (
    request_id           UUID PRIMARY KEY REFERENCES leave_requests (id) ON DELETE CASCADE,
    needs_inventory      BOOLEAN NOT NULL DEFAULT FALSE,
    needs_email_delegate BOOLEAN NOT NULL DEFAULT FALSE,
    returned_inventory   TEXT CHECK (returned_inventory IS NULL OR char_length(returned_inventory) <= 200),
    inventory_done_at    TIMESTAMPTZ,
    email_delegatee_id   TEXT REFERENCES employees (id),
    email_done_at        TIMESTAMPTZ,
    stack_status         TEXT NOT NULL DEFAULT 'PENDING' CHECK (stack_status IN ('PENDING', 'COMPLETED')),
    CHECK (needs_inventory OR needs_email_delegate)
);
```

**Kriteria penerimaan:**

- Migrasi 000003_prep_stack.up.sql berhasil dieksekusi tanpa error di atas migrasi 000002_demo_employees.up.sql.
- Foreign key ke leave_requests(id) dan employees(id) tervalidasi dengan benar.
- Check constraint menolak baris jika kedua needs_inventory dan needs_email_delegate bernilai FALSE.
- Check constraint memastikan returned_inventory tidak melebihi 200 karakter dan stack_status hanya bernilai PENDING atau COMPLETED.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Buat file rollback migrasi untuk tabel leave_preparations

**CREATE** `backend/migrations/000003_prep_stack.down.sql` · disimpulkan · 99%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Buat file migrasi 000003_prep_stack.down.sql untuk membatalkan pembuatan tabel leave_preparations bila proses rollback dijalankan.

**Alasan:** Menjaga konsistensi alat migrasi basis data proyek dengan menyediakan script rollback yang simetris.

```sql
DROP TABLE IF EXISTS leave_preparations;
```

**Kriteria penerimaan:**

- File migrasi rollback menghapus tabel leave_preparations jika ada.
- Rollback berjalan sukses dan mengembalikan skema basis data ke kondisi versi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasikan metode SaveInventoryReturn pada PostgreSQL store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Tambahkan method SaveInventoryReturn pada Store untuk memperbarui returned_inventory dan inventory_done_at pada leave_preparations dalam satu transaksi database. Periksa penyelesaian XOR-OR stack: jika needs_email_delegate bernilai false atau email_done_at sudah terisi, perbarui stack_status menjadi 'COMPLETED' (state.sync_chosen). Catat entri event ke tabel leave_events dengan trace domain.TraceReturnInventory (LV-027). Kembalikan domain.ErrConflict jika baris tidak ditemukan atau inventory sudah pernah diselesaikan sebelumnya.

**Alasan:** Memenuhi checklist db.schema, state.transition, dan state.sync_chosen untuk user task LV-027 ('Kembalikan barang inventaris') dan sinkronisasi penyelesaian XOR-OR stack.

```go
func (s Store) SaveInventoryReturn(ctx context.Context, requestID, employeeID, items string, doneAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_preparations
SET returned_inventory = $2,
    inventory_done_at = $3,
    stack_status = CASE WHEN (NOT needs_email_delegate OR email_done_at IS NOT NULL) THEN 'COMPLETED' ELSE stack_status END
WHERE request_id::text = $1 AND needs_inventory = TRUE AND inventory_done_at IS NULL`,
			requestID, items, doneAt)
		if err != nil {
			return fmt.Errorf("save inventory return: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, requestID, employeeID, trace, "INVENTORY_RETURNED", items)
	})
}
```

**Kriteria penerimaan:**

- Record leave_preparations diperbarui dengan items dan inventory_done_at yang sesuai.
- Jika delegasi surel tidak diperlukan atau sudah selesai, stack_status berubah menjadi 'COMPLETED'.
- Event INVENTORY_RETURNED dengan trace LV-027 tersimpan pada tabel leave_events.
- Mengembalikan domain.ErrConflict jika inventory sudah diisi sebelumnya atau request_id tidak sesuai.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasikan metode SaveEmailDelegation pada PostgreSQL store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Tambahkan method SaveEmailDelegation pada Store untuk menyimpan email_delegatee_id dan email_done_at pada tabel leave_preparations. Evaluasi sinkronisasi XOR-OR stack: jika needs_inventory bernilai false atau inventory_done_at sudah terisi, perbarui stack_status menjadi 'COMPLETED' (state.sync_chosen). Simpan log audit ke tabel leave_events dengan trace domain.TraceDelegateEmail (LV-028). Kembalikan domain.ErrConflict jika tugas delegasi sudah pernah diselesaikan atau data tidak ditemukan.

**Alasan:** Memenuhi checklist db.schema, state.transition, dan state.sync_chosen untuk user task LV-028 ('Alihkan surel kantor') serta mengelola status sinkronisasi stack R2.

```go
func (s Store) SaveEmailDelegation(ctx context.Context, requestID, employeeID, delegateeID string, doneAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_preparations
SET email_delegatee_id = $2,
    email_done_at = $3,
    stack_status = CASE WHEN (NOT needs_inventory OR inventory_done_at IS NOT NULL) THEN 'COMPLETED' ELSE stack_status END
WHERE request_id::text = $1 AND needs_email_delegate = TRUE AND email_done_at IS NULL`,
			requestID, delegateeID, doneAt)
		if err != nil {
			return fmt.Errorf("save email delegation: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, requestID, employeeID, trace, "EMAIL_DELEGATED", delegateeID)
	})
}
```

**Kriteria penerimaan:**

- Kolom email_delegatee_id dan email_done_at tersimpan pada baris yang sesuai di leave_preparations.
- stack_status diubah menjadi 'COMPLETED' jika seluruh cabang persiapan yang dipilih telah selesai (inventory_done_at sudah ada atau tidak diperlukan).
- Event EMAIL_DELEGATED dengan trace LV-028 tersimpan dalam leave_events.
- Mengembalikan domain.ErrConflict jika delegasi surel sudah selesai sebelumnya atau ID tidak valid.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:43-51` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui model domain cuti dengan konstanta trace, error persiapan, dan fungsi validasi persiapan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S1, S2, S3, S4

Menambahkan konstanta trace untuk LV-027 (TraceReturnInventory) dan LV-028 (TraceDelegateEmail). Menambahkan error baru untuk validasi bisnis persiapan cuti: ErrInvalidPreparation (ketika karyawan tidak memilih opsi saat durasi >= 5 hari), ErrSelfDelegation (ketika pemohon memilih dirinya sendiri), ErrPreparationDone (jika persiapan sudah diselesaikan), dan ErrInventoryTooLong (panjang inventaris melebihi 200 karakter). Menambahkan fungsi ValidateInventoryReturn untuk memastikan panjang string tidak lebih dari 200 karakter, fungsi ValidateEmailDelegation untuk memastikan pendelegasian bukan ke diri sendiri dan tidak kosong, serta fungsi ValidatePreparations untuk memverifikasi minimal satu persiapan dipilih.

**Alasan:** Sesuai aturan BPMN untuk LV-027 dan LV-028, karyawan harus memilih minimal satu persiapan cuti bila cuti >= 5 hari. Pengembalian inventaris dibatasi maksimal 200 karakter, dan pengalihan surel wajib kepada karyawan lain dan bukan diri sendiri.

```go
const (
	TraceReturnInventory = "LV-027"
	TraceDelegateEmail    = "LV-028"
)

var (
	ErrInvalidPreparation = errors.New("at least one preparation must be chosen")
	ErrSelfDelegation     = errors.New("cannot delegate email to yourself")
	ErrPreparationDone    = errors.New("preparation already completed")
	ErrInventoryTooLong   = errors.New("inventory return note exceeds 200 characters")
)

func ValidatePreparations(needsInventory, needsEmail bool) error {
	if !needsInventory && !needsEmail {
		return ErrInvalidPreparation
	}
	return nil
}

func ValidateInventoryReturn(items string) error {
	if len([]rune(strings.TrimSpace(items))) > 200 {
		return ErrInventoryTooLong
	}
	return nil
}

func ValidateEmailDelegation(requesterID, delegateeID string) error {
	if strings.TrimSpace(delegateeID) == "" || requesterID == delegateeID {
		return ErrSelfDelegation
	}
	return nil
}
```

**Kriteria penerimaan:**

- ValidatePreparations menghasilkan error ErrInvalidPreparation jika kedua flag bernilai false
- ValidateInventoryReturn menghasilkan error ErrInventoryTooLong jika panjang teks lebih dari 200 karakter
- ValidateEmailDelegation menolak input kosong atau pendelegasian ke requesterID sendiri dengan ErrSelfDelegation

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S6. Perbarui interface Store dan tambahkan method usecase ChoosePreparations, ReturnInventory, dan DelegateEmail

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S1, S2, S3, S4

Menambahkan SavePreparations, SaveInventoryReturn, dan SaveEmailDelegation pada interface Store. Menambahkan method ChoosePreparations pada Service untuk memvalidasi bahwa hanya pemohon yang berhak mengatur persiapan, pengajuan berstatus APPROVED dengan days >= 5, dan minimal satu cabang dipilih. Menambahkan method ReturnInventory dan DelegateEmail untuk memvalidasi aktor pemohon, menjalankan aturan bisnis domain, dan mencatat event melalui Store.

**Alasan:** Memastikan alur usecase memvalidasi aktor pemohon sebelum mencatat pemilihan cabang persiapan atau menyelesaikan masing-masing cabang XOR-OR stack sesuai spesifikasi proses bisnis.

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SavePreparations(ctx context.Context, requestID string, needsInventory, needsEmail bool) error
	SaveInventoryReturn(ctx context.Context, requestID, employeeID, items string, doneAt time.Time, trace string) error
	SaveEmailDelegation(ctx context.Context, requestID, employeeID, delegateeID string, doneAt time.Time, trace string) error
}

func (s Service) ChoosePreparations(ctx context.Context, actorID, requestID string, needsInventory, needsEmail bool) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	if req.Status != domain.StatusApproved || req.Days < 5 { return domain.ErrConflict }
	if err := domain.ValidatePreparations(needsInventory, needsEmail); err != nil { return err }
	return s.Store.SavePreparations(ctx, requestID, needsInventory, needsEmail)
}

func (s Service) ReturnInventory(ctx context.Context, actorID, requestID, items string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	if err := domain.ValidateInventoryReturn(items); err != nil { return err }
	return s.Store.SaveInventoryReturn(ctx, requestID, actorID, items, s.Now(), domain.TraceReturnInventory)
}

func (s Service) DelegateEmail(ctx context.Context, actorID, requestID, delegateeID string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	if err := domain.ValidateEmailDelegation(req.EmployeeID, delegateeID); err != nil { return err }
	return s.Store.SaveEmailDelegation(ctx, requestID, actorID, delegateeID, s.Now(), domain.TraceDelegateEmail)
}
```

**Kriteria penerimaan:**

- ChoosePreparations mengembalikan ErrForbidden jika aktor bukan pemohon
- ChoosePreparations mengembalikan error jika durasi cuti kurang dari 5 hari atau tidak ada cabang yang dipilih
- ReturnInventory memvalidasi kepemilikan dan panjang teks catatan pengembalian
- DelegateEmail memvalidasi kepemilikan dan menolak pendelegasian ke diri sendiri

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Daftarkan route HTTP dan handler untuk choose-preparations, return-inventory, dan delegate-email

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S5, S6

Menambahkan route POST /api/v1/leave-requests/{id}/preparations, POST /api/v1/leave-requests/{id}/return-inventory, dan POST /api/v1/leave-requests/{id}/delegate-email pada Register. Menambahkan handler choosePreparations, returnInventory, delegateEmail beserta struct decoding input masing-masing, serta mendaftarkan error domain baru pada slice failures dengan status HTTP yang tepat (400 untuk ErrInvalidPreparation, ErrInventoryTooLong, ErrSelfDelegation, dan 409 untuk ErrPreparationDone).

**Alasan:** Menyediakan endpoint RESTful backend untuk mengomunikasikan pemilihan cabang persiapan dan penyelesaian user task LV-027 dan LV-028 dari antarmuka frontend.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/preparations", h.choosePreparations)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-inventory", h.returnInventory)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate-email", h.delegateEmail)
}

type preparationsInput struct {
	NeedsInventory bool `json:"needsInventory"`
	NeedsEmail     bool `json:"needsEmail"`
}
type returnInventoryInput struct { Items string `json:"items"` }
type delegateEmailInput struct { DelegateeID string `json:"delegateeId"` }

func (h Handler) choosePreparations(w http.ResponseWriter, r *http.Request) {
	var in preparationsInput
	if !decode(w, r, &in) { return }
	id := r.PathValue("id")
	if err := h.Service.ChoosePreparations(r.Context(), actor(r), id, in.NeedsInventory, in.NeedsEmail); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "OK"})
}

func (h Handler) returnInventory(w http.ResponseWriter, r *http.Request) {
	var in returnInventoryInput
	if !decode(w, r, &in) { return }
	id := r.PathValue("id")
	if err := h.Service.ReturnInventory(r.Context(), actor(r), id, in.Items); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "OK"})
}

func (h Handler) delegateEmail(w http.ResponseWriter, r *http.Request) {
	var in delegateEmailInput
	if !decode(w, r, &in) { return }
	id := r.PathValue("id")
	if err := h.Service.DelegateEmail(r.Context(), actor(r), id, in.DelegateeID); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "OK"})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/preparations menerima needsInventory dan needsEmail serta mengembalikan 200 OK saat berhasil
- POST /api/v1/leave-requests/{id}/return-inventory menerima items dan mengembalikan 200 OK saat valid
- POST /api/v1/leave-requests/{id}/delegate-email menerima delegateeId dan mengembalikan 200 OK saat valid
- Input tidak valid mengembalikan HTTP 400 Bad Request

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S8. Tambahkan fungsi client API frontend untuk pemilihan persiapan, pengembalian inventaris, dan pengalihan surel

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S5, S6

Menambahkan tipe data PreparationsInput, ReturnInventoryInput, DelegateEmailInput, serta fungsi helper API: selectLeavePreparations, returnInventory, dan delegateEmail untuk memanggil endpoint backend yang sesuai.

**Alasan:** Menyediakan antarmuka komunikasi frontend dengan backend untuk menangani alur persiapan cuti yang dipilih karyawan.

```ts
export interface PreparationsInput {
  needsInventory: boolean;
  needsEmail: boolean;
}

export interface ReturnInventoryInput {
  items: string;
}

export interface DelegateEmailInput {
  delegateeId: string;
}

/** GW-LV-PERSIAPAN-SPLIT Pilih persiapan cuti */
export function selectLeavePreparations(actorId: string, id: string, input: PreparationsInput): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/preparations`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-027 Kembalikan barang inventaris */
export function returnInventory(actorId: string, id: string, input: ReturnInventoryInput): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/return-inventory`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-028 Alihkan surel kantor */
export function delegateEmail(actorId: string, id: string, input: DelegateEmailInput): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/delegate-email`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi selectLeavePreparations mengirim payload { needsInventory, needsEmail } ke endpoint /leave-requests/{id}/preparations
- Fungsi returnInventory mengirim payload { items } ke endpoint /leave-requests/{id}/return-inventory
- Fungsi delegateEmail mengirim payload { delegateeId } ke endpoint /leave-requests/{id}/delegate-email

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S9. Tampilkan alur persiapan cuti di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S7, S8

Perbarui LeaveWorkspace untuk memeriksa pengajuan cuti berstatus APPROVED dengan durasi hari (days) >= 5 milik pemohon. Tampilkan LeavePrepForm jika persiapan belum dipilih, atau tampilkan InventoryReturnForm dan DelegateEmailForm jika cabang tersebut dipilih dan belum selesai.

**Alasan:** Sesuai alur BPMN, cuti disetujui dengan lama cuti >= 5 hari memerlukan tindakan persiapan pemohon sebelum proses selesai.

```tsx
import { LeavePrepForm } from "./leave-prep-form";
import { InventoryReturnForm } from "./inventory-return-form";
import { DelegateEmailForm } from "./delegate-email-form";

// Di dalam return LeaveWorkspace untuk pemohon:
{requests
  .filter((r) => r.employeeId === actorId && r.status === "APPROVED" && r.days >= 5)
  .map((req) => {
    const prep = (req as unknown as { preparation?: { needsInventory: boolean; inventoryDoneAt: string | null; needsEmail: boolean; emailDoneAt: string | null; stackStatus: string } }).preparation;
    if (prep && prep.stackStatus === "COMPLETED") return null;
    return (
      <section key={`prep-${req.id}`} className="leave-prep-section">
        {!prep && <LeavePrepForm actorId={actorId} requestId={req.id} onSuccess={reload} />}
        {prep?.needsInventory && !prep.inventoryDoneAt && (
          <InventoryReturnForm actorId={actorId} requestId={req.id} onSuccess={reload} />
        )}
        {prep?.needsEmail && !prep.emailDoneAt && (
          <DelegateEmailForm actorId={actorId} requestId={req.id} employees={employees} onSuccess={reload} />
        )}
      </section>
    );
  })}
```

**Kriteria penerimaan:**

- Formulir persiapan tampil untuk cuti berstatus APPROVED dengan days >= 5 milik pemohon
- Formulir tidak ditampilkan jika pengajuan berstatus bukan APPROVED atau days < 5 atau stackStatus COMPLETED
- Tampilan memuat ulang data (reload) setelah setiap formulir persiapan berhasil disimpan

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Buat komponen LeavePrepForm untuk pemilihan persiapan cuti

**CREATE** `frontend/features/leave/leave-prep-form.tsx` · `LeavePrepForm` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S7, S8

Buat komponen LeavePrepForm yang menampilkan form dengan dua opsi centang (checkbox): 'Kembalikan barang inventaris kantor' dan 'Alihkan surel kantor ke rekan kerja'. Komponen memastikan pemohon memilih setidaknya satu opsi sesuai diagram BPMN sebelum memanggil fungsi API selectLeavePreparations dari frontend/lib/api.ts dan memanggil callback onSuccess saat berhasil disimpan.

**Alasan:** Sesuai perubahan C4 (checklist ui.choice), XOR-OR stack mewajibkan pemohon memilih persiapan yang perlu dilakukan, minimal satu cabang.

```tsx
import { useState, type FormEvent } from "react";
import { selectLeavePreparations } from "@/lib/api";

interface LeavePrepFormProps {
  actorId: string;
  requestId: string;
  onSuccess: () => void;
}

export function LeavePrepForm({ actorId, requestId, onSuccess }: LeavePrepFormProps) {
  const [inventory, setInventory] = useState(false);
  const [email, setEmail] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!inventory && !email) {
      setError("Pilih setidaknya satu persiapan cuti.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await selectLeavePreparations(actorId, requestId, { needsInventory: inventory, needsEmail: email });
      onSuccess();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal menyimpan persiapan.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card leave-prep-form" onSubmit={handleSubmit}>
      <h3>Pilih Persiapan Cuti</h3>
      <p className="leave-muted">Cuti 5 hari atau lebih memerlukan persiapan berikut:</p>
      <label className="leave-checkbox">
        <input type="checkbox" checked={inventory} onChange={(e) => setInventory(e.target.checked)} />
        Kembalikan barang inventaris kantor
      </label>
      <label className="leave-checkbox">
        <input type="checkbox" checked={email} onChange={(e) => setEmail(e.target.checked)} />
        Alihkan surel kantor ke rekan kerja
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy} className="leave-btn">Lanjutkan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form menampilkan pilihan checkbox untuk inventaris dan pengalihan surel
- Menampilkan pesan error jika kedua pilihan tidak dicentang saat submit
- Memanggil API selectLeavePreparations dan memicu onSuccess saat minimal satu pilihan dicentang

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Buat komponen InventoryReturnForm untuk pengembalian barang inventaris

**CREATE** `frontend/features/leave/inventory-return-form.tsx` · `InventoryReturnForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen InventoryReturnForm untuk menangani user task LV-027 ('Kembalikan barang inventaris'). Formulir menyediakan textarea untuk rincian barang inventaris dengan batasan maksimal 200 karakter. Validasi bahwa isian tidak boleh kosong dan tidak melebihi 200 karakter, lalu panggil fungsi API returnInventory dari frontend/lib/api.ts dan picu onSuccess setelah selesai.

**Alasan:** Sesuai perubahan C5 (checklist ui.screen), pemohon mengisi barang yang dikembalikan dengan batas maksimal 200 karakter.

```tsx
import { useState, type FormEvent } from "react";
import { returnInventory } from "@/lib/api";

interface InventoryReturnFormProps {
  actorId: string;
  requestId: string;
  onSuccess: () => void;
}

export function InventoryReturnForm({ actorId, requestId, onSuccess }: InventoryReturnFormProps) {
  const [items, setItems] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (items.trim() === "") {
      setError("Rincian barang inventaris wajib diisi.");
      return;
    }
    if (items.length > 200) {
      setError("Barang yang dikembalikan maksimal 200 karakter.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await returnInventory(actorId, requestId, { items });
      onSuccess();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal menyimpan inventaris.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card" onSubmit={handleSubmit}>
      <h3>Kembalikan Barang Inventaris</h3>
      <label htmlFor={`inv-${requestId}`}>Rincian barang (maks. 200 karakter):</label>
      <textarea id={`inv-${requestId}`} rows={3} maxLength={200} value={items} onChange={(e) => setItems(e.target.value)} required />
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy} className="leave-btn">Simpan Pengembalian</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen menampilkan form textarea dengan atribut maxLength 200
- Menolak pengiriman jika kosong atau melebihi 200 karakter dengan menampilkan pesan error
- Memanggil client API returnInventory dan mengeksekusi onSuccess saat submit berhasil

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Tampilkan data persiapan cuti (inventaris dan delegasi surel) di tabel LeaveList

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S7, S8

Perbarui LeaveList untuk menambahkan kolom 'Persiapan' pada tabel daftar pengajuan cuti. Kolom ini menampilkan informasi status atau rincian barang inventaris yang dikembalikan (returned_inventory) dan rekan kerja penerima pengalihan surel bila ada.

**Alasan:** Sesuai checklist C5 ui.status_label dan C6 ui.status_label, rincian data persiapan yang dilakukan pemohon (inventaris dan pengalihan surel) perlu ditampilkan pada daftar dan tabel riwayat cuti karyawan.

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Status</th>
    <th scope="col">Catatan</th>
    <th scope="col">Persiapan</th>
  </tr>
</thead>
<tbody>
  {requests.map((r) => {
    const p = (r as unknown as { returnedInventory?: string; delegateeName?: string });
    const prepNotes = [p.returnedInventory && `Inventaris: ${p.returnedInventory}`, p.delegateeName && `Surel: ${p.delegateeName}`].filter(Boolean).join(" | ");
    return (
      <tr key={r.id}>
        {/* kolom sebelumnya */}
        <td className="leave-muted">{prepNotes || "—"}</td>
      </tr>
    );
  })}
</tbody>
```

**Kriteria penerimaan:**

- Tabel memiliki kolom header 'Persiapan'
- Menampilkan rincian barang inventaris dan penerima delegasi surel jika ada
- Menampilkan tanda hubung '—' bila tidak ada persiapan yang dilakukan

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-9` (exemplar)

#### S13. Buat komponen DelegateEmailForm untuk pengalihan surel kantor

**CREATE** `frontend/features/leave/delegate-email-form.tsx` · `DelegateEmailForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen DelegateEmailForm untuk menangani user task LV-028 ('Alihkan surel kantor'). Menampilkan dropdown daftar rekan kerja lain dengan menyaring agar aktor pemohon (actorId) tidak muncul sebagai pilihan. Memanggil fungsi API delegateEmail dari frontend/lib/api.ts dan memicu callback onSuccess.

**Alasan:** Sesuai perubahan C6 (checklist ui.screen), surel dialihkan ke satu karyawan lain bukan pemohon.

```tsx
import { useState, type FormEvent } from "react";
import { delegateEmail, type Employee } from "@/lib/api";

interface DelegateEmailFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onSuccess: () => void;
}

export function DelegateEmailForm({ actorId, requestId, employees, onSuccess }: DelegateEmailFormProps) {
  const peers = employees.filter((e) => e.id !== actorId);
  const [delegateeId, setDelegateeId] = useState(peers[0]?.id ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!delegateeId || delegateeId === actorId) {
      setError("Pilih karyawan lain untuk pengalihan surel.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await delegateEmail(actorId, requestId, { delegateeId });
      onSuccess();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal mengalihkan surel.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card" onSubmit={handleSubmit}>
      <h3>Alihkan Surel Kantor</h3>
      <label htmlFor={`delegatee-${requestId}`}>Pilih rekan kerja pengganti:</label>
      <select id={`delegatee-${requestId}`} value={delegateeId} onChange={(e) => setDelegateeId(e.target.value)} required>
        {peers.map((e) => (
          <option key={e.id} value={e.id}>{e.name}</option>
        ))}
      </select>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy} className="leave-btn">Simpan Pengalihan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Dropdown karyawan tidak memuat nama pemohon (actorId)
- Memanggil client API delegateEmail dengan payload { delegateeId } yang dipilih
- Menjalankan callback onSuccess saat pendelegasian berhasil disimpan

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Tambahkan aturan CSS untuk tata letak formulir dan kontrol persiapan cuti

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S11, S12, S13

Tambahkan styling untuk kelas .leave-prep-section, .leave-prep-form, .leave-checkbox, dan .leave-error pada file leave.css menggunakan variabel yang sudah tersedia di globals.css.

**Alasan:** Komponen antarmuka baru memerlukan penataan gaya tata letak responsif dan konsisten dengan komponen yang sudah ada.

```css
.leave-prep-section {
  display: grid;
  gap: var(--space);
  margin-top: 16px;
}

.leave-prep-form {
  display: grid;
  gap: 12px;
}

.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.9375rem;
  cursor: pointer;
}

.leave-error {
  color: var(--color-rejected);
  font-size: 0.875rem;
  margin: 4px 0;
}
```

**Kriteria penerimaan:**

- Kelas .leave-prep-section, .leave-prep-form, dan .leave-checkbox tersedia di leave.css
- Warna teks .leave-error mengacu pada var(--color-rejected)

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S15. Uji logika percabangan durasi cuti dan validasi pilihan persiapan di domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S9, S10

Menambahkan test case untuk mengecek apakah durasi cuti >= 5 hari memerlukan persiapan, durasi < 5 hari tidak memerlukan persiapan (skip path), serta fungsi validasi persiapan cuti (ValidateInventoryReturn dan ValidateEmailDelegation) menolak input kosong, terlalu panjang, atau mendelegasikan ke diri sendiri.

**Alasan:** Sesuai keputusan C1, C2, C3, dan C4, domain model harus memverifikasi percabangan XOR durasi >= 5 hari serta percabangan OR persiapan cuti termasuk penolakan kombinasi yang tidak valid.

```go
func TestPreparationBranchesAndValidation(t *testing.T) {
	reqShort, _ := NewRequest(rina, day(17), day(19), "Singkat", now) // 3 hari
	if reqShort.Days >= 5 {
		t.Fatalf("want short duration < 5, got %d", reqShort.Days)
	}
	reqLong, _ := NewRequest(rina, day(17), day(21), "Panjang", now) // 5 hari
	if reqLong.Days < 5 {
		t.Fatalf("want long duration >= 5, got %d", reqLong.Days)
	}
	if err := ValidateInventoryReturn(string(make([]byte, 201))); !errors.Is(err, ErrInventoryTooLong) {
		t.Fatalf("want ErrInventoryTooLong, got %v", err)
	}
	if err := ValidateEmailDelegation(rina.ID, rina.ID); !errors.Is(err, ErrSelfDelegation) {
		t.Fatalf("want ErrSelfDelegation, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi perhitungan durasi < 5 hari dan >= 5 hari sesuai batas kondisi.
- ValidateInventoryReturn menolak string melebihi 200 karakter dengan ErrInventoryTooLong.
- ValidateEmailDelegation menolak pemohon yang mendelegasikan ke id miliknya sendiri dengan ErrSelfDelegation.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S16. Uji HTTP endpoint untuk return-inventory dan delegate-email

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S14

Menambahkan unit test pada handler HTTP untuk memanggil POST /api/v1/leave-requests/{id}/return-inventory dan POST /api/v1/leave-requests/{id}/delegate-email. Memverifikasi status HTTP 200 OK saat berhasil, status 403 saat aktor tidak berhak, serta status 400 saat input melanggar batasan validasi.

**Alasan:** Memastikan integrasi handler HTTP berjalan semestinya dan mengonversi kesalahan domain menjadi respons status kode HTTP yang benar sesuai standar.

```go
func TestPreparationEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/return-inventory", "e-rina", `{"items":"Monitor LG"}`)
	if code != http.StatusOK {
		t.Fatalf("return-inventory: want 200, got %d", code)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate-email", "e-rina", `{"delegateeId":"e-rina"}`)
	if code != http.StatusBadRequest {
		t.Fatalf("delegate-email self: want 400, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/return-inventory menghasilkan 200 OK untuk payload valid dari pemilik permintaan.
- Endpoint POST /api/v1/leave-requests/{id}/delegate-email menghasilkan 400 Bad Request jika memilih diri sendiri.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S17. Buat unit test komponen LeavePrepForm

**CREATE** `frontend/features/leave/leave-prep-form.test.tsx` · `LeavePrepFormTest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S10

Membuat pengujian komponen UI untuk LeavePrepForm guna memastikan formulir menampilkan checkbox pilihan persiapan, menampilkan pesan error saat tidak ada satupun opsi dicentang, dan memanggil callback onSelect saat setidaknya satu checkbox dipilih.

**Alasan:** Sesuai aturan gateway OR pada BPMN, pemohon harus memilih minimal satu opsi persiapan saat cuti >= 5 hari.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { LeavePrepForm } from "./leave-prep-form";

describe("LeavePrepForm", () => {
  it("validates that at least one preparation is selected", async () => {
    const onSelect = vi.fn();
    render(<LeavePrepForm requestId="r1" onSelect={onSelect} />);
    await userEvent.click(screen.getByRole("button", { name: /Lanjutkan/i }));
    expect(screen.getByText("Pilih setidaknya satu persiapan cuti.")).toBeInTheDocument();
    expect(onSelect).not.toHaveBeenCalled();
  });

  it("calls onSelect when an option is checked", async () => {
    const onSelect = vi.fn();
    render(<LeavePrepForm requestId="r1" onSelect={onSelect} />);
    await userEvent.click(screen.getByLabelText(/Kembalikan barang/i));
    await userEvent.click(screen.getByRole("button", { name: /Lanjutkan/i }));
    expect(onSelect).toHaveBeenCalledWith(true, false);
  });
});
```

**Kriteria penerimaan:**

- Form menampilkan pesan kesalahan validasi saat dikirim tanpa memilih opsi.
- onSelect terpanggil dengan nilai boolean yang sesuai ketika opsi persiapan dipilih dan form disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S18. Uji service usecase ReturnInventory dan DelegateEmail beserta hak akses dan pencatatan trace

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Menambahkan unit test pada Service untuk menguji eksekusi ReturnInventory dan DelegateEmail: memverifikasi hanya pemohon (actorID == req.EmployeeID) yang berhak melakukan persiapan, menolak aktor lain dengan domain.ErrForbidden, menolak delegasi ke diri sendiri, serta memverifikasi rekaman trace LV-027 dan LV-028 pada store.

**Alasan:** Sesuai aktivitas baru C5 dan C6, penyelesaian persiapan cuti harus memiliki pengujian alur bisnis, pengecekan otorisasi pemohon, dan pencatatan event audit trace.

```go
func TestReturnInventoryAndDelegateEmail(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	err := svc.ReturnInventory(context.Background(), "e-budi", created.ID, "Laptop Dell")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("other employee return inventory: want ErrForbidden, got %v", err)
	}
	if err := svc.ReturnInventory(context.Background(), "e-rina", created.ID, "Laptop Dell"); err != nil {
		t.Fatalf("return inventory failed: %v", err)
	}
	err = svc.DelegateEmail(context.Background(), "e-rina", created.ID, "e-rina")
	if !errors.Is(err, domain.ErrSelfDelegation) {
		t.Fatalf("self delegation: want ErrSelfDelegation, got %v", err)
	}
	if err := svc.DelegateEmail(context.Background(), "e-rina", created.ID, "e-dimas"); err != nil {
		t.Fatalf("delegate email failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- ReturnInventory mengembalikan domain.ErrForbidden jika actor bukan pemohon pengajuan cuti.
- DelegateEmail mengembalikan domain.ErrSelfDelegation jika delegateeID sama dengan pemohon.
- Penyelesaian persiapan yang sukses memicu store untuk mencatat event LV-027 dan LV-028.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S19. Buat unit test komponen InventoryReturnForm

**CREATE** `frontend/features/leave/inventory-return-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S14

Membuat pengujian komponen UI untuk InventoryReturnForm guna memastikan input textarea inventaris divalidasi tidak boleh kosong, membatasi karakter maksimal 200, memanggil client API returnInventory, dan mengeksekusi callback onSuccess.

**Alasan:** Mendukung pengetesan aktivitas baru C5 (LV-027 Kembalikan barang inventaris) pada sisi komponen antarmuka pengguna.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { InventoryReturnForm } from "./inventory-return-form";

afterEach(() => vi.restoreAllMocks());

describe("InventoryReturnForm", () => {
  it("submits inventory item list successfully", async () => {
    const spy = vi.spyOn(api, "returnInventory").mockResolvedValue({ status: "OK" });
    const onSuccess = vi.fn();
    render(<InventoryReturnForm actorId="e-rina" requestId="r1" onSuccess={onSuccess} />);

    await userEvent.type(screen.getByLabelText(/Rincian barang/i), "Laptop ThinkPad T14");
    await userEvent.click(screen.getByRole("button", { name: /Simpan Pengembalian/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { items: "Laptop ThinkPad T14" });
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender textarea dengan batasan maxLength 200.
- Komponen memanggil returnInventory dengan actorId, requestId, dan payload barang yang diisi.
- Callback onSuccess dipanggil setelah API berhasil merespons.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S20. Buat unit test komponen DelegateEmailForm

**CREATE** `frontend/features/leave/delegate-email-form.test.tsx` · `DelegateEmailFormTest` · disimpulkan · 95%

Bergantung pada: S14

Membuat pengujian komponen UI untuk DelegateEmailForm guna memastikan daftar pilihan rekan kerja tidak menyertakan pemohon sendiri, memanggil client API delegateEmail saat form dikirim, dan memicu callback onSuccess.

**Alasan:** Mendukung pengetesan user task LV-028 (Alihkan surel kantor) pada antarmuka frontend, memverifikasi aturan bisnis bahwa surel tidak boleh dialihkan ke pemohon sendiri.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { DelegateEmailForm } from "./delegate-email-form";

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

afterEach(() => vi.restoreAllMocks());

describe("DelegateEmailForm", () => {
  it("excludes the actor from delegate options and delegates to selected peer", async () => {
    const spy = vi.spyOn(api, "delegateEmail").mockResolvedValue({ status: "OK" });
    const onSuccess = vi.fn();
    render(<DelegateEmailForm actorId="e-rina" requestId="r1" employees={employees} onSuccess={onSuccess} />);

    expect(screen.queryByRole("option", { name: "Rina" })).not.toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /Simpan Pengalihan/i }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { delegateeId: "e-dimas" });
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Dropdown tidak menampilkan nama pemohon yang sedang login (actorId).
- Komponen memanggil API delegateEmail dengan delegateeId dari rekan kerja yang dipilih.
- Callback onSuccess dipanggil setelah pengalihan berhasil dieksekusi.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `ui.decision`: tidak berlaku (Pilihan cabang 'Tidak' dievaluasi secara otomatis oleh sistem berdasarkan data lama_cuti (< 5 hari) dari data pengajuan cuti yang sudah tersimpan, sehingga bukan merupakan opsi input/tombol di UI atasan.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `api.decision`: tidak berlaku (Keputusan atasan melalui API tetap 'approve' atau 'reject'; cabang 'Tidak' dievaluasi oleh sistem internal berdasarkan atribut hari dan bukan parameter request API baru.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `test.branches`: ditangani (S15)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Cuti 5 hari atau lebih?' adalah evaluasi otomatis oleh sistem berdasarkan data lama cuti (lama_cuti >= 5), bukan pilihan manual yang diinput oleh pengguna di layar UI.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.decision`: tidak berlaku (Kondisi 'lama_cuti >= 5' dievaluasi oleh sistem secara internal dari data pengajuan cuti yang sudah ada, sehingga tidak memerlukan payload nilai baru pada API keputusan manajer.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.branches`: ditangani (S15)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `state.guard`: ditangani (S5)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `test.branches`: ditangani (S15)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.record_chosen`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.sync_chosen`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.choose`: ditangani (S5, S6)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.after_block`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.choice`: ditangani (S7, S8)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `ui.choice`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.combinations`: ditangani (S15, S17)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.ui`: ditangani (S17)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.existing`: ditangani (S16)
- `ACTIVITY_ADDED:LV-027` `ui.screen`: ditangani (S9, S11)
- `ACTIVITY_ADDED:LV-027` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-027` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-027` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-027` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-027` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-027` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-027` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-027` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-027` `test.flow`: ditangani (S16, S18)
- `ACTIVITY_ADDED:LV-027` `test.ui`: ditangani (S19)
- `ACTIVITY_ADDED:LV-028` `ui.screen`: ditangani (S9, S13)
- `ACTIVITY_ADDED:LV-028` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-028` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-028` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-028` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-028` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-028` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-028` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-028` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-028` `test.flow`: ditangani (S16, S18)
- `ACTIVITY_ADDED:LV-028` `test.ui`: ditangani (S20)

## Asumsi

- Perhitungan lama_cuti mengikuti field days yang telah dihitung saat pengajuan cuti dibuat (inklusif kedua ujung tanggal).
- Nilai `days` pada `LeaveRequest` sudah mencerminkan lama cuti yang dihitung inklusif di kedua ujungnya sesuai catatan diagram.
- Pilihan persiapan cuti (ada_inventaris dan perlu_alih_surel) ditentukan atau dipilih oleh pemohon saat cuti memerlukan persiapan (>= 5 hari) sesuai catatan pada diagram BPMN.
- Jika lama cuti >= 5 hari dan disetujui, permintaan cuti berpindah ke status menunggu persiapan karyawan sebelum dianggap selesai.
- Karyawan memilih opsi persiapan setelah atasan menyetujui permintaan cuti.
- Aksi 'Kembalikan barang inventaris' dilakukan oleh karyawan pemilik pengajuan setelah pengajuan cuti berstatus disetujui dan terindikasi memerlukan pengembalian inventaris.
- Data inventaris disimpan langsung pada tabel atau kolom terkait pengajuan cuti beserta pencatatan jejak peristiwanya di leave_events.
- Daftar karyawan aktif yang tersedia untuk delegasi surel dapat diambil dari endpoint GET /api/v1/employees yang sudah ada.
- Tugas persiapan cuti LV-028 hanya muncul pada permintaan cuti yang disetujui jika cuti 5 hari atau lebih dan cabang perlu_alih_surel dipilih.

## Risiko

- Apakah penentuan pilihan persiapan (ada_inventaris, perlu_alih_surel) dilakukan saat pengajuan awal atau setelah cuti disetujui oleh atasan? Perlu dipastikan pada BPMN dan usecase layer.
- Kapan inisialisasi baris tabel leave_preparations dilakukan (apakah otomatis dibuat saat persetujuan cuti jika durasi >= 5 hari atau melalui endpoint pemilihan persiapan terpisah sebelum persiapan dikerjakan) perlu dipastikan dengan BPMN.
- Apakah persiapan cuti dapat diubah atau dibatalkan oleh karyawan setelah disubmit sebelum tanggal mulai cuti?
- Apakah pengajuan cuti yang memerlukan persiapan dapat diselesaikan secara otomatis jika salah satu cabang persiapan tidak selesai hingga tanggal mulai cuti?
- Apakah baris data tabel leave_preparations dibuat secara otomatis oleh sistem saat persetujuan cuti berdurasi >= 5 hari atau dibuat saat karyawan pertama kali memilih cabang persiapan di formulir?
- Apakah pembatalan atau perubahan durasi cuti setelah tahap persetujuan diizinkan dan bagaimana dampaknya terhadap status leave_preparations yang sudah selesai?
- Apakah persiapan cuti dapat diubah kembali (re-select) oleh pemohon sebelum salah satu cabang diselesaikan, atau pemilihan awal bersifat final?
- Penanganan race condition saat penyelesaian bersamaan pada cabang inventaris dan surel perlu dipastikan atomik dalam transaksi database agar sinkronisasi stack_status tetap akurat.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveInventoryReturn`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveEmailDelegation`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::selectLeavePreparations`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestReturnInventoryAndDelegateEmail`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestPreparationEndpoints`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 15 calls · 181758 tokens · 204 s
