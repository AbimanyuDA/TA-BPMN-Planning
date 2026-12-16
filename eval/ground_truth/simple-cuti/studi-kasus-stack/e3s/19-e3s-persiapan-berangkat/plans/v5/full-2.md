# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:03 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan alur persiapan cuti baru untuk pengajuan berdurasi 5 hari atau lebih. Sistem menambahkan status penundaan persiapan cuti, pilihan persiapan (pengembalian inventaris kantor dan pengalihan surel), serta modal interaktif di antarmuka web beserta validasi aturan bisnis terkait sebelum pengajuan disetujui penuh.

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

- **Belum ada langkahnya**: Screen or form where the actor performs this step (untuk: Added "Kembalikan barang inventaris" (Karyawan) on a branch of a decision.; Added "Alihkan surel kantor" (Karyawan) on a branch of a decision.)
- **Belum ada langkahnya**: Label of the new status, and the lists and panels that show the step's data (untuk: Added "Kembalikan barang inventaris" (Karyawan) on a branch of a decision.; Added "Alihkan surel kantor" (Karyawan) on a branch of a decision.)
- **Perlu dikonfirmasi**: Apakah saat cuti >= 5 hari disetujui status cuti tetap 'APPROVED' dengan status tindak lanjut terpisah untuk persiapan, atau berpindah ke status khusus persiapan cuti?
- **Perlu dikonfirmasi**: Kapan tepatnya karyawan menentukan pilihan persiapan (ada_inventaris dan perlu_alih_surel): apakah saat pengajuan awal formulir cuti atau setelah atasan menyetujui permohonan cuti?
- **Perlu dikonfirmasi**: Kapan persisnya karyawan memilih persiapan: apakah diisi sejak awal pengajuan cuti, atau baru dipilih setelah atasan menyetujui cuti?
- **Perlu dikonfirmasi**: Apakah pengembalian barang inventaris bersifat wajib diselesaikan sebelum karyawan dapat melihat status akhir keputusan atau mengambil cuti, atau dapat dilakukan secara paralel tanpa memblokir alur lainnya?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S4 | - | S15 |
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S4 | - | S15 |
| Kembalikan barang inventaris · `ADD_DECISION` | - | S4, S5, S6 | S8 | S15 |
| Kembalikan barang inventaris · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S9 | S15, S16, S17, S18 |
| Kembalikan barang inventaris · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S11, S12, S14 | S17, S19 |
| Alihkan surel kantor · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S10, S12, S13, S14 | S17, S20, S21 |

## Langkah per lapisan

### Database

#### S1. Perluas batasan status leave_requests dan buat skema persiapan serta delegasi

**CREATE** `backend/migrations/000003_preparation_and_delegate.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Perbarui batasan CHECK status pada tabel leave_requests untuk mengizinkan nilai 'PENDING_PREPARATION' di samping 'SUBMITTED', 'APPROVED', dan 'REJECTED'. Tambahkan kolom return_inventory_items (TEXT, maks 200 karakter) dan delegate_employee_id (TEXT FK ke employees). Buat tabel baru leave_preparation_tasks untuk menyimpan cabang persiapan yang dipilih (RETURN_INVENTORY, DELEGATE_EMAIL) dan status penyelesaian masing-masing tugas per permohonan cuti.

**Alasan:** Sesuai tinjauan perbaikan, status 'PENDING_PREPARATION' ditolak oleh CHECK constraint tabel leave_requests pada migrasi 000001 (E9). Migrasi baru ini memperluas CHECK status tersebut, menambahkan kolom penampung hasil tugas LV-027 dan LV-028, serta membuat tabel sinkronisasi cabang XOR-OR multi-choice (C4, C5, C6).

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_PREPARATION', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN return_inventory_items TEXT CHECK (return_inventory_items IS NULL OR char_length(return_inventory_items) <= 200),
    ADD COLUMN delegate_employee_id TEXT REFERENCES employees (id);

CREATE TABLE leave_preparation_tasks (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    task_type TEXT NOT NULL CHECK (task_type IN ('RETURN_INVENTORY', 'DELEGATE_EMAIL')),
    completed BOOLEAN NOT NULL DEFAULT FALSE,
    completed_at TIMESTAMPTZ,
    UNIQUE (request_id, task_type)
);
```

**Kriteria penerimaan:**

- Migrasi 000003 up dapat dieksekusi tanpa error.
- Status 'PENDING_PREPARATION' dapat diinput ke tabel leave_requests.
- Kolom return_inventory_items menolak string dengan panjang lebih dari 200 karakter.
- Tabel leave_preparation_tasks memiliki constraint foreign key ke leave_requests dan batasan unik (request_id, task_type).

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk tabel persiapan dan kolom pengembalian inventaris serta delegasi

**CREATE** `backend/migrations/000003_preparation_and_delegate.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Hapus tabel leave_preparation_tasks, drop kolom return_inventory_items dan delegate_employee_id dari leave_requests, lalu kembalikan CHECK constraint status pada leave_requests ke kondisi semula ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Menyediakan skrip rollback bersih untuk migrasi 000003_preparation_and_delegate.up.sql sesuai konvensi migrasi proyek.

```sql
DROP TABLE IF EXISTS leave_preparation_tasks;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS return_inventory_items,
    DROP COLUMN IF EXISTS delegate_employee_id;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003 down dapat dijalankan dan membatalkan seluruh perubahan struktur skema 000003 up secara bersih.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

### Backend

#### S3. Perbarui pemindaian kolom permohonan dan implementasikan penyimpanan persiapan cuti pada Postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Perbarui fungsi scan() dan kueri selectRequest untuk memetakan kolom baru return_inventory_items dan delegate_employee_id ke entitas domain.LeaveRequest. Implementasikan method CreatePreparationTasks, CompleteInventoryReturn, CompleteEmailDelegation, dan SyncPreparationStatus pada Store. CompleteInventoryReturn memvalidasi status, mengupdate return_inventory_items, menandai task RETURN_INVENTORY selesai, dan mencatat event audit LV-027. CompleteEmailDelegation memvalidasi delegate_employee_id bukan pemohon, mengupdate delegate_employee_id, menandai task DELEGATE_EMAIL selesai, dan mencatat event audit LV-028. SyncPreparationStatus memeriksa apakah seluruh tugas persiapan untuk request terkait telah selesai; jika ya, status permohonan cuti diupdate menjadi StatusApproved dalam satu transaksi.

**Alasan:** Mendukung operasi penyimpanan usecase dan pemenuhan antarmuka Store pada layer aplikasi untuk mencatat hasil pelaksanaan tugas persiapan karyawan dan menyinkronkan status pengajuan cuti.

```go
func (s Store) CreatePreparationTasks(ctx context.Context, reqID string, tasks []string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		for _, t := range tasks {
			_, err := tx.Exec(ctx, `
INSERT INTO leave_preparation_tasks (request_id, task_type)
VALUES ($1::uuid, $2)
ON CONFLICT (request_id, task_type) DO NOTHING`, reqID, t)
			if err != nil { return fmt.Errorf("insert prep task: %w", err) }
		}
		return nil
	})
}

func (s Store) CompleteInventoryReturn(ctx context.Context, reqID string, items string, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `UPDATE leave_requests SET return_inventory_items = $2 WHERE id::text = $1`, reqID, items)
		if err != nil || tag.RowsAffected() == 0 { return fmt.Errorf("update inventory items: %w", err) }
		_, err = tx.Exec(ctx, `UPDATE leave_preparation_tasks SET completed = TRUE, completed_at = NOW() WHERE request_id::text = $1 AND task_type = 'RETURN_INVENTORY'`, reqID)
		if err != nil { return fmt.Errorf("mark inventory completed: %w", err) }
		return event(ctx, tx, reqID, actorID, trace, "RETURN_INVENTORY", items)
	})
}

func (s Store) CompleteEmailDelegation(ctx context.Context, reqID string, delegateID, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `UPDATE leave_requests SET delegate_employee_id = $2 WHERE id::text = $1 AND employee_id <> $2`, reqID, delegateID)
		if err != nil || tag.RowsAffected() == 0 { return domain.ErrDelegateSelf }
		_, err = tx.Exec(ctx, `UPDATE leave_preparation_tasks SET completed = TRUE, completed_at = NOW() WHERE request_id::text = $1 AND task_type = 'DELEGATE_EMAIL'`, reqID)
		if err != nil { return fmt.Errorf("mark delegate completed: %w", err) }
		return event(ctx, tx, reqID, actorID, trace, "DELEGATE_EMAIL", delegateID)
	})
}

func (s Store) SyncPreparationStatus(ctx context.Context, reqID string) (bool, error) {
	var pendingCount int
	err := s.Pool.QueryRow(ctx, `SELECT COUNT(*) FROM leave_preparation_tasks WHERE request_id::text = $1 AND completed = FALSE`, reqID).Scan(&pendingCount)
	if err != nil { return false, err }
	if pendingCount == 0 {
		_, err = s.Pool.Exec(ctx, `UPDATE leave_requests SET status = 'APPROVED' WHERE id::text = $1 AND status = 'PENDING_PREPARATION'`, reqID)
		return true, err
	}
	return false, nil
}
```

**Kriteria penerimaan:**

- scan() berhasil membaca return_inventory_items dan delegate_employee_id tanpa error pemindaian kolom.
- CreatePreparationTasks berhasil menyimpan daftar tugas persiapan untuk permohonan yang diberikan.
- CompleteInventoryReturn mencatat teks barang inventaris, memperbarui status task menjadi completed, dan mencatat event audit trace LV-027.
- CompleteEmailDelegation menolak delegasi ke diri sendiri dan mencatat event audit trace LV-028 saat berhasil.
- SyncPreparationStatus memperbarui status permohonan menjadi 'APPROVED' jika semua tugas persiapan telah completed = TRUE.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:43-51` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui entitas domain cuti, status, konstanta trace, dan aturan validasi persiapan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan status baru StatusPendingPreparation, konstanta TaskType (RETURN_INVENTORY, DELEGATE_EMAIL), konstanta Trace (TraceReturnInventory = 'LV-027', TraceDelegateEmail = 'LV-028'), error sentinel untuk persiapan (ErrInventoryTooLong, ErrDelegateSelf, ErrNoPreparationChosen, ErrPreparationPending, ErrPreparationNotRequired), serta method validasi Decide (menentukan transisi ke StatusApproved jika days < 5 atau StatusPendingPreparation jika days >= 5), ChoosePreparations, ReturnInventory, dan DelegateEmail.

**Alasan:** Sesuai spesifikasi BPMN, cuti yang disetujui dengan durasi >= 5 hari masuk ke blok persiapan inklusif (XOR-OR stack) dengan minimal satu tugas dipilih, sedangkan < 5 hari langsung disetujui. Pengembalian inventaris dibatasi maksimal 200 karakter dan delegasi surel tidak boleh ke diri sendiri.

```go
const (
	StatusPendingPreparation Status = "PENDING_PREPARATION"
	TraceReturnInventory             = "LV-027"
	TraceDelegateEmail               = "LV-028"
)

var (
	ErrInventoryTooLong      = errors.New("inventaris maksimal 200 karakter")
	ErrDelegateSelf          = errors.New("tidak boleh mengalihkan surel ke diri sendiri")
	ErrNoPreparationChosen   = errors.New("paling sedikit satu persiapan harus dipilih")
	ErrPreparationPending    = errors.New("persiapan cuti belum selesai")
	ErrPreparationNotRequired = errors.New("persiapan tidak dibutuhkan")
)

func (r LeaveRequest) NeedsPreparation() bool { return r.Days >= 5 }

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == reviewer.ID { return LeaveRequest{}, ErrSelfReview }
	if req.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	note = strings.TrimSpace(note)
	next := req
	switch decision {
	case DecisionApprove:
		if next.NeedsPreparation() {
			next.Status = StatusPendingPreparation
		} else {
			next.Status = StatusApproved
		}
	case DecisionReject:
		if note == "" { return LeaveRequest{}, ErrNoteRequired }
		next.Status = StatusRejected
	default:
		return LeaveRequest{}, ErrUnknownDecision
	}
	decided := now
	next.ReviewerID = reviewer.ID
	next.ReviewNote = note
	next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- Decide menghasilkan StatusPendingPreparation jika pengajuan disetujui dan Days >= 5
- Decide menghasilkan StatusApproved jika pengajuan disetujui dan Days < 5
- Validasi menolak jika teks inventaris > 200 karakter atau target delegasi sama dengan employee_id

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S5. Perbarui interface Store dan implementasikan use case persiapan cuti di Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan definisi method pada interface Store: CreatePreparationTasks, CompleteInventoryReturn, CompleteEmailDelegation, dan CheckPreparationCompleted. Menambahkan method pada Service: ChoosePreparations (memvalidasi minimal satu persiapan jika status StatusPendingPreparation), ReturnInventory (memvalidasi hak akses aktor dan panjang inventaris <= 200 karakter, mencatat LV-027), dan DelegateEmail (memvalidasi aktor adalah pemohon dan target delegasi bukan diri sendiri, mencatat LV-028). Jika seluruh persiapan telah selesai, status pengajuan diperbarui menjadi StatusApproved.

**Alasan:** Service mengorkestrasi transaksi domain dan store untuk blok XOR-OR persiapan cuti serta memastikan transisi status ke persetujuan penuh hanya terjadi setelah seluruh tugas persiapan yang dipilih tuntas.

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	CreatePreparationTasks(ctx context.Context, reqID string, tasks []string) error
	CompleteInventoryReturn(ctx context.Context, reqID string, items string, actorID, trace string) error
	CompleteEmailDelegation(ctx context.Context, reqID string, delegateID, actorID, trace string) error
	SyncPreparationStatus(ctx context.Context, reqID string) (bool, error)
}

func (s Service) ReturnInventory(ctx context.Context, actorID, reqID, items string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return err }
	if req.EmployeeID != actor.ID { return domain.ErrForbidden }
	if len([]rune(items)) > 200 { return domain.ErrInventoryTooLong }
	return s.Store.CompleteInventoryReturn(ctx, reqID, items, actor.ID, domain.TraceReturnInventory)
}
```

**Kriteria penerimaan:**

- Karyawan lain selain pemohon tidak dapat menyelesaikan tugas pengembalian inventaris atau delegasi surel
- Pengembalian inventaris dengan teks lebih dari 200 karakter ditolak dengan ErrInventoryTooLong
- Delegasi surel ke ID karyawan pemohon ditolak dengan ErrDelegateSelf

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:56-71` (baseline)

#### S6. Daftarkan route dan handler HTTP untuk pemilihan persiapan, inventaris, dan delegasi surel

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S4, S5

Menambahkan route POST /api/v1/leave-requests/{id}/preparations, POST /api/v1/leave-requests/{id}/return-inventory, dan POST /api/v1/leave-requests/{id}/delegate-email pada Register(). Mengimplementasikan method handler terkait dengan decoding JSON payload dan penanganan error domain baru ke mapping status HTTP yang sesuai pada tabel failures.

**Alasan:** Menyediakan API endpoint REST bagi antarmuka pengguna untuk menjalankan aktivitas persiapan cuti karyawan baru sesuai BPMN LV-027 dan LV-028.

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

type inventoryInput struct { Items string `json:"items"` }
type delegateInput struct { DelegateEmployeeID string `json:"delegateEmployeeId"` }

func (h Handler) returnInventory(w http.ResponseWriter, r *http.Request) {
	var in inventoryInput
	if !decode(w, r, &in) { return }
	err := h.Service.ReturnInventory(r.Context(), actor(r), r.PathValue("id"), in.Items)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]string{"status": "ok"})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/return-inventory merespons 200 OK saat payload valid
- Endpoint POST /api/v1/leave-requests/{id}/delegate-email merespons 200 OK saat delegateEmployeeId valid
- Error domain seperti ErrInventoryTooLong atau ErrDelegateSelf menghasilkan status HTTP 400 Bad Request

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Tambahkan fungsi client API frontend untuk memilih persiapan, mengembalikan inventaris, dan mengalihkan surel

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S4, S5

Menambahkan antarmuka TypeScript PreparationInput, InventoryInput, DelegateEmailInput dan fungsi helper choosePreparations, returnInventory, serta delegateEmail pada frontend/lib/api.ts.

**Alasan:** Menghubungkan layar frontend dengan endpoint persiapan cuti yang baru dibuat di backend.

```tsx
export interface PreparationInput {
  hasInventory: boolean;
  needsEmailDelegation: boolean;
}

export interface InventoryInput {
  items: string;
}

export interface DelegateEmailInput {
  delegateEmployeeId: string;
}

export function choosePreparations(actorId: string, id: string, input: PreparationInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/preparations`, actorId, { method: "POST", body: JSON.stringify(input) });
}

export function returnInventory(actorId: string, id: string, input: InventoryInput): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/return-inventory`, actorId, { method: "POST", body: JSON.stringify(input) });
}

export function delegateEmail(actorId: string, id: string, input: DelegateEmailInput): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/delegate-email`, actorId, { method: "POST", body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- choosePreparations mengirimkan request POST ke /api/v1/leave-requests/{id}/preparations dengan payload JSON
- returnInventory mengirimkan request POST ke /api/v1/leave-requests/{id}/return-inventory dengan items string
- delegateEmail mengirimkan request POST ke /api/v1/leave-requests/{id}/delegate-email dengan delegateEmployeeId

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Integrasikan dialog pemilihan persiapan dan modal tugas pada workspace karyawan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui komponen LeaveWorkspace untuk mendeteksi permohonan cuti aktif milik karyawan yang berstatus 'PENDING_PREPARATION'. Tambahkan panel bagian 'Tugas Persiapan Cuti' yang menampilkan tombol aksi untuk membuka LeavePreparationDialog, ReturnInventoryModal, dan LeaveEmailDelegationForm. Ketika salah satu modal selesai (onSuccess), muat ulang daftar cuti melalui fungsi reload() dan tutup modal.

**Alasan:** Sesuai perubahan C3 dan C6 serta checklist ui.outcome dan ui.screen, workspace karyawan harus menampilkan alur pemilihan persiapan dan layar eksekusi masing-masing tugas persiapan.

```tsx
      {/* Di dalam render LeaveWorkspace karyawan */}
      {actor?.role === "employee" && requests.some((r) => r.status === "PENDING_PREPARATION") && (
        <section className="leave-card leave-preparation-panel" aria-labelledby="prep-title">
          <h2 id="prep-title">Tugas Persiapan Cuti</h2>
          <p className="leave-muted">Permintaan cuti Anda disetujui bersyarat dan membutuhkan penyelesaian persiapan sebelum cuti:</p>
          <div className="leave-preparation-actions">
            <button type="button" onClick={() => setModalType("CHOOSE")} className="leave-btn-action">Pilih Persiapan</button>
            <button type="button" onClick={() => setModalType("INVENTORY")} className="leave-btn-action">Kembalikan Inventaris</button>
            <button type="button" onClick={() => setModalType("DELEGATE")} className="leave-btn-action">Alihkan Surel</button>
          </div>
        </section>
      )}

      {modalType === "CHOOSE" && activePreparationReq && (
        <LeavePreparationDialog actorId={actorId} requestId={activePreparationReq.id} onSuccess={() => { setModalType(null); reload(); }} onCancel={() => setModalType(null)} />
      )}
      {modalType === "INVENTORY" && activePreparationReq && (
        <ReturnInventoryModal actorId={actorId} requestId={activePreparationReq.id} onSuccess={() => { setModalType(null); reload(); }} onCancel={() => setModalType(null)} />
      )}
      {modalType === "DELEGATE" && activePreparationReq && (
        <LeaveEmailDelegationForm actorId={actorId} requestId={activePreparationReq.id} employees={employees} onSuccess={() => { setModalType(null); reload(); }} onCancel={() => setModalType(null)} />
      )}
```

**Kriteria penerimaan:**

- Panel tugas persiapan hanya tampil jika pemohon memiliki permohonan berstatus PENDING_PREPARATION.
- Tombol aksi membuka masing-masing modal persiapan yang sesuai.
- Menutup modal dan memicu reload data setelah tugas persiapan berhasil disimpan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Buat komponen dialog pemilihan tugas persiapan cuti (XOR-OR stack split)

**CREATE** `frontend/features/leave/leave-preparation-dialog.tsx` · `LeavePreparationDialog` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S6, S7

Buat komponen LeavePreparationDialog yang menampilkan dialog modal bagi pemohon untuk menentukan persiapan yang perlu dilakukan: opsi checkbox 'Kembalikan barang inventaris' dan 'Alihkan surel kantor'. Komponen memvalidasi di sisi klien bahwa minimal salah satu opsi harus dicentang sebelum form dapat dikirimkan. Ketika disubmit, fungsi API choosePreparations dipanggil dengan payload { hasInventory, needsEmailDelegation }.

**Alasan:** Sesuai perubahan C4 dan checklist ui.choice, pemohon pada antarmuka harus memilih satu atau lebih cabang persiapan cuti ketika durasi cuti 5 hari atau lebih.

```tsx
"use client";

import { useState } from "react";
import { choosePreparations } from "@/lib/api";

interface Props {
  actorId: string;
  requestId: string;
  onSuccess: () => void;
  onCancel: () => void;
}

export function LeavePreparationDialog({ actorId, requestId, onSuccess, onCancel }: Props) {
  const [hasInventory, setHasInventory] = useState(false);
  const [needsEmailDelegation, setNeedsEmailDelegation] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!hasInventory && !needsEmailDelegation) {
      setError("Paling sedikit satu persiapan harus dipilih.");
      return;
    }
    setSubmitting(true);
    try {
      await choosePreparations(actorId, requestId, { hasInventory, needsEmailDelegation });
      onSuccess();
    } catch (err: any) {
      setError(err?.message || "Gagal menyimpan pilihan persiapan.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="leave-dialog-backdrop">
      <div className="leave-dialog">
        <h3>Pilih Persiapan Cuti</h3>
        <p className="leave-muted">Cuti 5 hari atau lebih memerlukan persiapan sebelum keberangkatan.</p>
        {error && <p className="leave-error">{error}</p>}
        <form onSubmit={handleSubmit}>
          <div className="leave-checkbox-group">
            <label className="leave-checkbox-label">
              <input type="checkbox" checked={hasInventory} onChange={(e) => setHasInventory(e.target.checked)} />
              {" "}Kembalikan barang inventaris
            </label>
            <label className="leave-checkbox-label">
              <input type="checkbox" checked={needsEmailDelegation} onChange={(e) => setNeedsEmailDelegation(e.target.checked)} />
              {" "}Alihkan surel kantor
            </label>
          </div>
          <div className="leave-dialog__actions">
            <button type="button" onClick={onCancel} className="leave-btn-secondary">Batal</button>
            <button type="submit" disabled={submitting} className="leave-btn-primary">Simpan Pilihan</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan dua checkbox: 'Kembalikan barang inventaris' dan 'Alihkan surel kantor'.
- Menampilkan pesan error 'Paling sedikit satu persiapan harus dipilih.' jika form disubmit tanpa mencentang salah satu opsi.
- Memanggil api.choosePreparations dengan nilai boolean yang sesuai dan memanggil callback onSuccess.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Perbarui pemetaan label status cuti untuk menyertakan status PENDING_PREPARATION

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui kamus STATUS_LABEL pada frontend/features/leave/status.ts dengan menambahkan pemetaan status PENDING_PREPARATION ke label bahasa Indonesia 'Menunggu Persiapan'. Label ini digunakan oleh komponen daftar pengajuan cuti dan panel peninjauan untuk menampilkan status terbaru permohonan yang membutuhkan persiapan cuti (LV-027 dan LV-028).

**Alasan:** Sesuai perubahan C5 dan C6 serta aturan checklist ui.status_label, penambahan alur persiapan cuti memerlukan label yang jelas bagi status PENDING_PREPARATION pada antarmuka.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  PENDING_PREPARATION: "Menunggu Persiapan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki kunci 'PENDING_PREPARATION' dengan nilai 'Menunggu Persiapan'.
- Komponen yang menggunakan STATUS_LABEL merender teks status yang benar tanpa galat tipe TypeScript.

**Bukti:**

- `frontend/features/leave/status.ts:1-9` (exemplar)

#### S11. Buat formulir modal pengembalian barang inventaris kantor

**CREATE** `frontend/features/leave/return-inventory-modal.tsx` · `ReturnInventoryModal` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen ReturnInventoryModal yang menyediakan form penginputan daftar barang inventaris yang dikembalikan oleh pemohon. Formulir membatasi input textarea maksimal 200 karakter dan tidak boleh kosong. Setelah validasi lolos, panggil fungsi API returnInventory(actorId, requestId, { items }) dan jalankan onSuccess.

**Alasan:** Sesuai aktivitas baru LV-027 (C5) dan checklist ui.screen, pemohon memerlukan layar/dialog untuk mencatat pengembalian barang inventaris kantor paling banyak 200 karakter.

```tsx
"use client";

import { useState } from "react";
import { returnInventory } from "@/lib/api";

interface Props {
  actorId: string;
  requestId: string;
  onSuccess: () => void;
  onCancel: () => void;
}

export function ReturnInventoryModal({ actorId, requestId, onSuccess, onCancel }: Props) {
  const [items, setItems] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = items.trim();
    if (trimmed.length === 0) {
      setError("Daftar barang inventaris wajib diisi.");
      return;
    }
    if (trimmed.length > 200) {
      setError("Inventaris maksimal 200 karakter.");
      return;
    }
    setSaving(true);
    try {
      await returnInventory(actorId, requestId, { items: trimmed });
      onSuccess();
    } catch (err: any) {
      setError(err?.message || "Gagal mencatat pengembalian inventaris.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="leave-dialog-backdrop">
      <div className="leave-dialog leave-dialog--inventory">
        <h3>Kembalikan Barang Inventaris</h3>
        {error && <p className="leave-error">{error}</p>}
        <form onSubmit={handleSubmit}>
          <label className="leave-form-field">
            Daftar Barang (maks 200 karakter)
            <textarea rows={3} maxLength={200} value={items} onChange={(e) => setItems(e.target.value)} required />
          </label>
          <div className="leave-dialog__actions">
            <button type="button" onClick={onCancel} className="leave-btn-secondary">Batal</button>
            <button type="submit" disabled={saving} className="leave-btn-primary">Kirim</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Textarea memiliki batas atribut maxLength={200} dan validasi teks tidak boleh kosong.
- Menampilkan pesan error jika input melebihi 200 karakter atau kosong.
- Memanggil api.returnInventory dengan payload { items } yang telah di-trim.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Tampilkan kolom persiapan (inventaris dan delegasi surel) pada tabel daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui LeaveList untuk menampilkan status rincian persiapan pada tabel daftar pengajuan cuti. Tambahkan kolom tabel 'Persiapan' yang menampilkan informasi barang inventaris yang telah dikembalikan (r.returnInventoryItems) serta nama/id rekan kerja yang didelegasikan surel (r.delegateEmployeeName atau r.delegateEmployeeId). Jika tidak ada data persiapan atau cuti pendek, tampilkan tanda '—'.

**Alasan:** Sesuai checklist ui.status_label untuk C5 dan C6, daftar permintaan cuti karyawan harus menampilkan rincian hasil data pengembalian barang inventaris dan pengalihan surel.

```tsx
              <table className="leave-table">
                <thead>
                  <tr>
                    {showEmployee && <th scope="col">Karyawan</th>}
                    <th scope="col">Tanggal</th>
                    <th scope="col">Hari</th>
                    <th scope="col">Status</th>
                    <th scope="col">Persiapan</th>
                    <th scope="col">Catatan</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employeeName}</td>}
                      <td>{formatRange(r.startDate, r.endDate)}</td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status] ?? r.status}</span>
                      </td>
                      <td className="leave-muted">
                        {r.returnInventoryItems ? `Inventaris: ${r.returnInventoryItems}` : null}
                        {r.returnInventoryItems && (r.delegateEmployeeName || r.delegateEmployeeId) ? ", " : null}
                        {r.delegateEmployeeName ? `Surel: ${r.delegateEmployeeName}` : (r.delegateEmployeeId ? `Surel: ${r.delegateEmployeeId}` : null)}
                        {!r.returnInventoryItems && !r.delegateEmployeeName && !r.delegateEmployeeId ? "—" : null}
                      </td>
                      <td className="leave-muted">{r.reviewNote || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
```

**Kriteria penerimaan:**

- Kolom 'Persiapan' muncul pada tabel permohonan cuti.
- Menampilkan rincian inventaris yang dikembalikan jika returnInventoryItems terisi.
- Menampilkan rincian penerima delegasi surel jika delegateEmployeeName/delegateEmployeeId terisi.
- Menampilkan tanda '—' bila tidak ada data persiapan yang terkait.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-9` (exemplar)

#### S13. Buat formulir modal delegasi pengalihan surel kantor

**CREATE** `frontend/features/leave/leave-email-delegation-form.tsx` · `LeaveEmailDelegationForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen LeaveEmailDelegationForm yang menyediakan formulir untuk mengalihkan surel kantor selama cuti ke satu karyawan lain. Komponen menerima daftar employees dan memfilter pemohon (actorId) dari opsi dropdown agar tidak dapat memilih dirinya sendiri. Saat disubmit, validasi memastikan karyawan telah dipilih lalu memanggil fungsi API delegateEmail(actorId, requestId, { delegateEmployeeId }).

**Alasan:** Sesuai aktivitas baru LV-028 (C6) dan checklist ui.screen, pemohon memerlukan form untuk mengalihkan surel ke rekan kerja selain dirinya sendiri.

```tsx
"use client";

import { useState } from "react";
import type { Employee } from "@/lib/api";
import { delegateEmail } from "@/lib/api";

interface Props {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onSuccess: () => void;
  onCancel: () => void;
}

export function LeaveEmailDelegationForm({ actorId, requestId, employees, onSuccess, onCancel }: Props) {
  const [delegateId, setDelegateId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const available = employees.filter((e) => e.id !== actorId);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!delegateId) {
      setError("Pilih karyawan penerima delegasi surel.");
      return;
    }
    if (delegateId === actorId) {
      setError("Tidak boleh mengalihkan surel ke diri sendiri.");
      return;
    }
    setSaving(true);
    try {
      await delegateEmail(actorId, requestId, { delegateEmployeeId: delegateId });
      onSuccess();
    } catch (err: any) {
      setError(err?.message || "Gagal mendelegasikan surel.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="leave-dialog-backdrop">
      <div className="leave-dialog leave-dialog--delegation">
        <h3>Alihkan Surel Kantor</h3>
        {error && <p className="leave-error">{error}</p>}
        <form onSubmit={handleSubmit}>
          <label className="leave-form-field">
            Penerima Pengalihan Surel
            <select value={delegateId} onChange={(e) => setDelegateId(e.target.value)} required>
              <option value="">-- Pilih Karyawan --</option>
              {available.map((e) => (
                <option key={e.id} value={e.id}>{e.name} ({e.email})</option>
              ))}
            </select>
          </label>
          <div className="leave-dialog__actions">
            <button type="button" onClick={onCancel} className="leave-btn-secondary">Batal</button>
            <button type="submit" disabled={saving} className="leave-btn-primary">Simpan Pengalihan</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Dropdown karyawan tidak memuat nama/id pemohon (actorId).
- Menampilkan pesan error jika form disubmit tanpa memilih karyawan pengganti.
- Memanggil api.delegateEmail dengan payload { delegateEmployeeId }.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S14. Tambahkan aturan styling untuk status persiapan, modal dialog, formulir inventaris, dan delegasi surel

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S10, S11, S12, S13

Perbarui berkas gaya frontend/features/leave/leave.css untuk mendukung seluruh komponen UI persiapan cuti baru. Tambahkan styling status badge .leave-status--pending_preparation menggunakan token warna peringatan (--color-pending, --color-pending-bg). Tambahkan aturan gaya untuk backdrop modal (.leave-dialog-backdrop), wadah dialog (.leave-dialog), kotak centang pilihan persiapan (.leave-checkbox-group, .leave-checkbox-label), field form inventaris dan delegasi (.leave-form-field, .leave-dialog--inventory, .leave-dialog--delegation), tombol aksi modal (.leave-dialog__actions, .leave-btn-primary, .leave-btn-secondary), serta panel persiapan pada workspace (.leave-preparation-panel, .leave-preparation-actions).

**Alasan:** Sesuai checklist style.screen untuk aktivitas C5 dan C6, form dan dialog pengembalian inventaris serta delegasi surel membutuhkan tata letak dan kelas CSS yang konsisten dengan token desain global.

```css
.leave-status--pending_preparation {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-dialog-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 50;
  padding: var(--space);
}

.leave-dialog {
  background: var(--color-surface);
  border-radius: var(--radius);
  padding: 24px;
  max-width: 480px;
  width: 100%;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.12);
}

.leave-checkbox-group {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin: 16px 0;
}

.leave-checkbox-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.95rem;
  cursor: pointer;
}

.leave-form-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 16px 0;
}

.leave-dialog__actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 20px;
}

.leave-preparation-actions {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 16px;
}
```

**Kriteria penerimaan:**

- Kelas .leave-status--pending_preparation menggunakan token CSS var(--color-pending) dan var(--color-pending-bg).
- Modal dialog pengembalian inventaris (.leave-dialog--inventory) dan delegasi surel (.leave-dialog--delegation) berposisi di tengah dengan backdrop semi-transparan.
- Kontrol formulir textarea dan select ter-render rapi sesuai desain visual aplikasi.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S15. Uji logika percabangan persetujuan cuti dan persiapan di domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S8, S9

Perbarui TestApproveRecordsTheDecision untuk memvalidasi cabang 'Tidak' (cuti < 5 hari langsung ke StatusApproved) dan cabang 'Ya' (cuti >= 5 hari menghasilkan status StatusPendingPreparation). Tambahkan pengujian fungsi NeedsPreparation() serta fungsi domain ChoosePreparations() untuk memvalidasi bahwa minimal satu persiapan harus dipilih (mengembalikan domain.ErrNoPreparationChosen jika tidak ada pilihan) dan memastikan trace LV-027 / LV-028 tersedia.

**Alasan:** Sesuai keputusan C1, C2, C3, dan C4 untuk memvalidasi perubahan gateway keputusan durasi cuti (GW-LV-BERANGKAT) serta gateway persiapan (GW-LV-PERSIAPAN-SPLIT).

```go
func TestApproveBranchingByDays(t *testing.T) {
	reqShort, _ := NewRequest(rina, day(17), day(19), "3 hari", now)
	gotShort, err := Decide(reqShort, budi, DecisionApprove, "", now)
	if err != nil || gotShort.Status != StatusApproved {
		t.Fatalf("cuti < 5 hari harus langsung APPROVED, got: %v", gotShort.Status)
	}
	reqLong, _ := NewRequest(rina, day(17), day(21), "5 hari", now)
	gotLong, err := Decide(reqLong, budi, DecisionApprove, "", now)
	if err != nil || gotLong.Status != StatusPendingPreparation {
		t.Fatalf("cuti >= 5 hari harus PENDING_PREPARATION, got: %v", gotLong.Status)
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil membedakan pengajuan cuti < 5 hari (langsung StatusApproved) dan >= 5 hari (StatusPendingPreparation)
- Pengujian menolak pemilihan persiapan tanpa opsi dengan ErrNoPreparationChosen

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S16. Uji komponen dialog pemilihan persiapan cuti

**CREATE** `frontend/features/leave/leave-preparation-dialog.test.tsx` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S9

Buat pengujian komponen unit React untuk LeavePreparationDialog. Verifikasi bahwa dialog menampilkan checkbox 'Kembalikan barang inventaris' dan 'Alihkan surel kantor'. Uji validasi pesan peringatan ketika tombol submit diklik tanpa memilih salah satu opsi, serta pengiriman payload ke choosePreparations saat opsi dipilih.

**Alasan:** Memenuhi checklist pengujian antarmuka untuk C4 saat karyawan menentukan cabang-cabang persiapan yang perlu diselesaikan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeavePreparationDialog } from "./leave-preparation-dialog";

afterEach(() => vi.restoreAllMocks());

describe("LeavePreparationDialog", () => {
  it("validates at least one preparation is selected", async () => {
    const user = userEvent.setup();
    render(<LeavePreparationDialog actorId="e-rina" requestId="r1" onSuccess={vi.fn()} onCancel={vi.fn()} />);
    await user.click(screen.getByRole("button", { name: /kirim|simpan|pilih/i }));
    expect(screen.getByText(/paling sedikit satu persiapan harus dipilih/i)).toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- Komponen menampilkan peringatan jika form disubmit tanpa mencentang minimal satu persiapan
- Komponen memanggil api.choosePreparations dengan payload yang benar ketika salah satu atau kedua opsi dicentang

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S17. Perbarui pengujian alur persetujuan cuti berdurasi panjang dan handler persiapan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S14

Sesuaikan TestSubmitThenApprove yang ada untuk memastikan status pengajuan berdurasi panjang (atau pengajuan standar 3 hari) sesuai cabang gateway. Tambahkan test case TestReturnInventory dan TestDelegateEmailEndpoint untuk menguji endpoint HTTP POST /api/v1/leave-requests/{id}/return-inventory (termasuk batas karakter 200 dan otorisasi aktor) dan POST /api/v1/leave-requests/{id}/delegate-email (termasuk validasi bukan delegasi ke diri sendiri).

**Alasan:** Sesuai perubahan C4, C5, dan C6 pada HTTP adapter handler.

```go
func TestReturnInventoryEndpoint(t *testing.T) {
	h := server(leavetest.NewStore())
	// Pengembalian inventaris dengan teks > 200 karakter harus ditolak 400/422
	tooLong := string(make([]byte, 201))
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/r1/return-inventory", "e-rina", fmt.Sprintf(`{"items":"%s"}`, tooLong))
	if code != http.StatusBadRequest && code != http.StatusUnprocessableEntity {
		t.Fatalf("want error for >200 chars, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove lulus dengan ekspektasi status pengajuan yang sesuai
- Endpoint return-inventory menolak payload items > 200 karakter dan mencatat trace LV-027 saat sukses
- Endpoint delegate-email menolak delegasi jika ID delegasi sama dengan ID pemohon

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S18. Sesuaikan pengujian store Postgres untuk keputusan cuti dan tugas persiapan

**MODIFY** `backend/internal/leave/adapter/postgres/store_test.go` · `TestCreateDecideAndTrace` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S9

Perbarui TestCreateDecideAndTrace untuk menguji penyimpanan keputusan cuti serta fungsi Store baru: CreatePreparationTasks, CompleteInventoryReturn, dan CompleteEmailDelegation. Verifikasi bahwa trace event LV-027 dan LV-028 tersimpan dalam tabel leave_events saat masing-masing tugas diselesaikan.

**Alasan:** Memastikan integrasi database dan histori audit trace event berjalan sesuai penambahan tabel leave_preparation_tasks.

```go
func TestStorePreparationTasks(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	// Uji CreatePreparationTasks dan CompleteInventoryReturn
	err := store.CreatePreparationTasks(ctx, created.ID, []string{"RETURN_INVENTORY"})
	if err != nil {
		t.Fatalf("create prep tasks: %v", err)
	}
	err = store.CompleteInventoryReturn(ctx, created.ID, "Laptop Dell", "e-rina", domain.TraceReturnInventory)
	if err != nil {
		t.Fatalf("complete inventory: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Fungsi CompleteInventoryReturn menyimpan data return_inventory_items pada leave_requests dan menandai task selesai
- Event leave_events mencatat trace LV-027 atau LV-028

**Bukti:**

- `backend/internal/leave/adapter/postgres/store_test.go:38-77` (baseline)

#### S19. Uji komponen modal pengembalian inventaris

**CREATE** `frontend/features/leave/return-inventory-modal.test.tsx` · disimpulkan · 95%

Bergantung pada: S14

Buat test unit React untuk ReturnInventoryModal. Uji validasi input daftar barang inventaris: tidak boleh kosong, batas maksimal panjang karakter 200 karakter, dan pemanggilan API returnInventory dengan payload yang sesuai.

**Alasan:** Memenuhi checklist test.ui untuk user task 'Kembalikan barang inventaris' (C5).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { ReturnInventoryModal } from "./return-inventory-modal";

afterEach(() => vi.restoreAllMocks());

describe("ReturnInventoryModal", () => {
  it("validates items length and submits", async () => {
    const spy = vi.spyOn(api, "returnInventory").mockResolvedValue({ status: "ok" });
    const onSuccess = vi.fn();
    const user = userEvent.setup();
    render(<ReturnInventoryModal actorId="e-rina" requestId="r1" onSuccess={onSuccess} onCancel={vi.fn()} />);
    await user.type(screen.getByLabelText(/daftar barang/i), "Laptop ThinkPad T480");
    await user.click(screen.getByRole("button", { name: /kirim/i }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { items: "Laptop ThinkPad T480" });
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Menolak pengiriman form jika teks barang kosong
- Memanggil api.returnInventory dengan actorId, requestId, dan payload items yang benar saat submit

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S20. Uji skenario layanan aplikasi untuk pengalihan surel dan tugas persiapan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Tambahkan pengujian unit service layer untuk DelegateEmail dan ReturnInventory. Pastikan DelegateEmail menolak jika aktor bukan pemohon (ErrForbidden) atau jika target delegasi surel sama dengan pemohon (ErrDelegateSelf). Verifikasi pencatatan event log dengan trace LV-028 pada leavetest.Store.

**Alasan:** Sesuai checklist test.flow untuk C6 dan aturan bisnis pengalihan surel kantor.

```go
func TestDelegateEmailRules(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	// Tolak delegasi ke diri sendiri
	err := svc.DelegateEmail(context.Background(), "e-rina", created.ID, "e-rina")
	if !errors.Is(err, domain.ErrDelegateSelf) {
		t.Fatalf("want ErrDelegateSelf, got %v", err)
	}
	// Sukses delegasi ke rekan kerja lain
	err = svc.DelegateEmail(context.Background(), "e-rina", created.ID, "e-dimas")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pendelegasian surel ke diri sendiri mengembalikan domain.ErrDelegateSelf
- Pendelegasian surel oleh pengguna yang bukan pemilik pengajuan mengembalikan domain.ErrForbidden
- Pendelegasian surel yang valid mencatat trace domain.TraceDelegateEmail (LV-028)

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)

#### S21. Uji komponen modal delegasi surel kantor

**CREATE** `frontend/features/leave/leave-email-delegation-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S14

Buat test unit React untuk LeaveEmailDelegationForm. Pastikan dropdown daftar penerima delegasi memfilter dan mengecualikan akun pemohon (actorId), memvalidasi keharusan memilih delegasi sebelum submit, serta memanggil api.delegateEmail.

**Alasan:** Memenuhi checklist test.ui untuk user task 'Alihkan surel kantor' (C6).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveEmailDelegationForm } from "./leave-email-delegation-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveEmailDelegationForm", () => {
  const employees: api.Employee[] = [
    { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
    { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  ];
  it("excludes current actor from dropdown and delegates email", async () => {
    const spy = vi.spyOn(api, "delegateEmail").mockResolvedValue({ status: "ok" });
    const user = userEvent.setup();
    render(<LeaveEmailDelegationForm actorId="e-rina" requestId="r1" employees={employees} onSuccess={vi.fn()} onCancel={vi.fn()} />);
    expect(screen.queryByText(/Rina/)).not.toBeInTheDocument();
    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.click(screen.getByRole("button", { name: /kirim|simpan|alihkan/i }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { delegateEmployeeId: "e-dimas" });
  });
});
```

**Kriteria penerimaan:**

- Dropdown tidak menampilkan nama pemohon sendiri
- Memanggil api.delegateEmail dengan id penerima yang dipilih

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Cuti 5 hari atau lebih?' merupakan gateway sistem otomatis berdasarkan data durasi cuti yang tersimpan, bukan pilihan yang dipilih secara manual oleh pengguna pada antarmuka.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `api.decision`: tidak berlaku (Nilai keputusan pada API persetujuan atasan tetap approve/reject; evaluasi cabang < 5 hari dilakukan di tingkat backend berdasarkan atribut lama hari cuti.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `test.branches`: ditangani (S15)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Cuti 5 hari atau lebih?' merupakan exclusive gateway otomatis oleh sistem berdasarkan lama cuti, bukan pilihan interaktif yang dipilih pengguna di antarmuka.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.decision`: tidak berlaku (Percabangan ini dihitung secara internal oleh sistem dari nilai hari cuti pada record dan tidak menerima masukan nilai baru melalui endpoint API.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.branches`: ditangani (S15)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `test.branches`: ditangani (S15)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.record_chosen`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.sync_chosen`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.choose`: ditangani (S4, S5)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.choice`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `ui.choice`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.combinations`: ditangani (S15, S16)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.ui`: ditangani (S16)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.existing`: ditangani (S17, S18)
- `ACTIVITY_ADDED:LV-027` `ui.screen`: belum ditangani
- `ACTIVITY_ADDED:LV-027` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-027` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-027` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-027` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-027` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-027` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-027` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-027` `ui.status_label`: belum ditangani
- `ACTIVITY_ADDED:LV-027` `test.flow`: ditangani (S17)
- `ACTIVITY_ADDED:LV-027` `test.ui`: ditangani (S19)
- `ACTIVITY_ADDED:LV-028` `ui.screen`: belum ditangani
- `ACTIVITY_ADDED:LV-028` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-028` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-028` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-028` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-028` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-028` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-028` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-028` `ui.status_label`: belum ditangani
- `ACTIVITY_ADDED:LV-028` `test.flow`: ditangani (S17, S20)
- `ACTIVITY_ADDED:LV-028` `test.ui`: ditangani (S21)

## Asumsi

- Jika cuti disetujui berdurasi kurang dari 5 hari (cabang 'Tidak'), permintaan cuti langsung berstatus APPROVED dan dapat dilihat di 'Lihat keputusan cuti' tanpa perlu melalui tugas persiapan inventaris maupun surel.
- Durasi cuti (lama_cuti) mengacu pada kolom/field 'days' yang telah dihitung saat pengajuan diajukan (inklusif kedua ujung tanggal).
- Pemilihan persiapan cuti dilakukan oleh karyawan saat mengajukan atau saat alur persiapan dipicu setelah cuti disetujui (lama_cuti >= 5).
- Pilihan ada_inventaris dan perlu_alih_surel dapat berupa nilai boolean pada model permintaan cuti.
- Jika cuti disetujui dan berdurasi kurang dari 5 hari, sistem langsung melewati blok persiapan menuju 'Lihat keputusan cuti'.
- Karyawan pemohon yang melakukan pemilihan persiapan ketika pengajuan cuti >= 5 hari telah disetujui.
- Pengembalian barang inventaris hanya dapat dilakukan oleh karyawan pemilik pengajuan setelah permintaan cutinya disetujui (lama cuti >= 5 hari dan dipilih ada_inventaris).
- Daftar karyawan yang dapat dipilih untuk pengalihan surel diambil dari endpoint GET /api/v1/employees yang sudah ada dengan menyaring pemohon itu sendiri.

## Risiko

- Apakah transisi pengajuan cuti yang memiliki persiapan (>= 5 hari) memerlukan status penengah di tabel leave_requests (misal 'PREPARATION_PENDING') atau tetap 'APPROVED' dengan penjaga kelengkapan di leave_preparation_tasks?
- Apakah pemilihan opsi persiapan (ada_inventaris / perlu_alih_surel) dilakukan oleh pemohon setelah persetujuan manajer diperoleh atau saat awal pengajuan cuti? Diimplementasikan sebagai langkah setelah persetujuan manajer sesuai alur diagram BPMN.
- Apakah tugas pengembalian inventaris dan alihkan surel dapat diulang atau diedit setelah dikirim oleh pemohon sebelum status berubah menjadi Approved?
- Jika batas waktu penyelesaian persiapan cuti belum diatur dalam spesifikasi proses, pengajuan cuti dapat tertahan pada status PENDING_PREPARATION tanpa batas waktu.
- Apakah durasi cuti 5 hari dihitung berdasarkan hari kerja atau hari kalender perlu sinkron antara kalkulasi frontend dan domain backend agar tidak terjadi perbedaan evaluasi gateway.
- Jika pengguna me-refresh halaman setelah memilih persiapan tetapi belum menyelesaikan tugasnya, sinkronisasi state persiapan di antarmuka harus memastikan tugas yang belum selesai tetap dapat diakses dengan benar.

## Temuan reviewer lain

- **low** (S8, S10, S11, S12, S13): Item checklist UI (ui.screen dan ui.status_label) untuk LV-027 dan LV-028 tercatat belum ditangani di bagian checklist, padahal langkah S8, S10, S11, S12, dan S13 sudah mengimplementasikan form modal dan label status terkait. Verifikasi dan perbarui metadata checklist agar sinkron.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- item: a ui step cannot address this checklist item (`C5:ui.status_label`)
- item: a ui step cannot address this checklist item (`C6:ui.status_label`)
- item: a ui step cannot address this checklist item (`C4:ui.choice`)
- item: a ui step cannot address this checklist item (`C5:ui.screen`)
- item: a ui step cannot address this checklist item (`C6:ui.screen`)
- item: a ui step cannot address this checklist item (`C3:ui.outcome`)
- item: a ui step cannot address this checklist item (`C6:ui.screen`)
- item: a ui step cannot address this checklist item (`C5:ui.status_label`)
- item: a ui step cannot address this checklist item (`C6:ui.status_label`)
- item: a style step cannot address this checklist item (`C5:style.screen`)
- item: a style step cannot address this checklist item (`C6:style.screen`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestDelegateEmail`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 14 calls · 165424 tokens · 201 s
