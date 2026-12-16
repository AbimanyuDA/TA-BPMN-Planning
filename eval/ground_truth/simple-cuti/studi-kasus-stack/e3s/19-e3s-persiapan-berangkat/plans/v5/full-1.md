# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:00 UTC

## Ringkasan

Rencana ini menambahkan alur persiapan cuti jika cuti yang disetujui berdurasi 5 hari atau lebih. Perubahan mencakup skema database untuk status dan field persiapan cuti, percabangan inklusif (pengembalian inventaris dan pengalihan surel), API endpoint baru beserta validasi bisnis, pembaruan antarmuka pengguna (UI), serta rangkaian pengujian backend dan frontend.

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

- **Perlu dikonfirmasi**: Kapan persisnya pilihan ada_inventaris dan perlu_alih_surel diisi oleh karyawan: apakah bersamaan saat pengajuan cuti awal (LV-001) atau ada formulir pengisian persiapan terpisah setelah disetujui?
- **Perlu dikonfirmasi**: Kapan persisnya karyawan memilih cabang persiapan: apakah langsung saat pengajuan diajukan atau setelah permintaan cuti berstatus disetujui?
- **Perlu dikonfirmasi**: Apakah ada status khusus yang harus disandang permintaan cuti selama proses persiapan sebelum mencapai 'Lihat keputusan cuti', atau tetap dalam status APPROVED dengan tanda sub-task belum selesai?
- **Perlu dikonfirmasi**: Apakah pengalihan surel kantor dilakukan secara otomatis melalui integrasi sistem surel kantor atau hanya sebatas pencatatan karyawan tujuan di aplikasi cuti?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S3, S6 | - | S16 |
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S3, S6 | - | S16, S17 |
| Kembalikan barang inventaris · `ADD_DECISION` | - | S3, S6, S8 | S10 | S16 |
| Kembalikan barang inventaris · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S7, S8 | S9, S10 | S16, S18, S19, S20, S21 |
| Kembalikan barang inventaris · `ACTIVITY_ADDED` | S1, S2 | S4, S6, S7, S8 | S9, S10, S11, S12, S13, S15 | S17, S19, S20 |
| Alihkan surel kantor · `ACTIVITY_ADDED` | S1, S2 | S5, S6, S7, S8 | S9, S10, S11, S13, S14, S15 | S17, S19, S21 |

## Langkah per lapisan

### Database

#### S1. Perluas status leave_requests dan tambahkan kolom persiapan cuti

**CREATE** `backend/migrations/000003_add_preparation_tasks.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Menambahkan migrasi skema untuk memperbarui CHECK constraint pada status tabel leave_requests agar mencakup 'AWAITING_PREPARATIONS', serta menambahkan kolom needs_inventory_return, needs_email_forwarding, inventory_returned_items VARCHAR(200), dan forwarded_to_employee_id TEXT yang merujuk ke employees(id). Menambahkan CHECK constraint check_inventory_len untuk membatasi panjang teks barang inventaris maksimal 200 karakter.

**Alasan:** Saat pengajuan disetujui dan durasi cuti >= 5 hari, permintaan berpindah ke status 'AWAITING_PREPARATIONS' (C2, C4) dan menangkap input persiapan inventaris (C5, LV-027) serta pengalihan surel (C6, LV-028). Skema baseline pada migrations/000001_leave_requests.up.sql membatasi status hanya SUBMITTED, APPROVED, REJECTED sehingga constraint harus diperluas.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'AWAITING_PREPARATIONS')),
    ADD COLUMN needs_inventory_return BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN needs_email_forwarding BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN inventory_returned_items VARCHAR(200),
    ADD COLUMN forwarded_to_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_inventory_len CHECK (inventory_returned_items IS NULL OR char_length(inventory_returned_items) <= 200);
```

**Kriteria penerimaan:**

- Migrasi 000003_add_preparation_tasks.up.sql berhasil dieksekusi tanpa error
- Baris dengan status 'AWAITING_PREPARATIONS' dapat disimpan ke dalam tabel leave_requests
- Kolom needs_inventory_return, needs_email_forwarding, inventory_returned_items, dan forwarded_to_employee_id tersedia di tabel leave_requests
- Teks inventory_returned_items yang lebih dari 200 karakter ditolak oleh CHECK constraint check_inventory_len

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Rollback skema status dan kolom persiapan cuti

**CREATE** `backend/migrations/000003_add_preparation_tasks.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Menyediakan skrip migrasi down untuk mengembalikan kolom-kolom persiapan (check_inventory_len, forwarded_to_employee_id, inventory_returned_items, needs_email_forwarding, needs_inventory_return) dan mengembalikan batasan status tabel leave_requests ke nilai aslinya ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Sesuai konvensi migrasi proyek (misal 000001_leave_requests.down.sql dan 000002_demo_employees.down.sql), setiap migrasi .up.sql wajib disertai .down.sql yang simetris.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_inventory_len,
    DROP COLUMN IF EXISTS forwarded_to_employee_id,
    DROP COLUMN IF EXISTS inventory_returned_items,
    DROP COLUMN IF EXISTS needs_email_forwarding,
    DROP COLUMN IF EXISTS needs_inventory_return,
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_add_preparation_tasks.down.sql berhasil dijalankan dan mengembalikan struktur leave_requests ke versi 000002

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasikan SavePreparationsSelection dan perbarui query scan pada Postgres store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Menambahkan method SavePreparationsSelection(ctx context.Context, req domain.LeaveRequest) error pada Store untuk memperbarui pilihan cabang persiapan (needs_inventory_return, needs_email_forwarding) pada pengajuan yang berstatus 'AWAITING_PREPARATIONS'. Memastikan guard status dan kepemilikan oleh employee_id pemohon. Memperbarui klausa SELECT pada konstanta selectRequest serta fungsi helper scan() untuk memetakan kolom baru (needs_inventory_return, needs_email_forwarding, inventory_returned_items, forwarded_to_employee_id).

**Alasan:** Mendukung C3 dan C4 (GW-LV-PERSIAPAN-SPLIT) untuk menyimpan cabang inklusif yang dipilih karyawan serta memastikan data terbaca saat get/list request.

```go
func (s Store) SavePreparationsSelection(ctx context.Context, req domain.LeaveRequest) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET needs_inventory_return = $2, needs_email_forwarding = $3
WHERE id::text = $1 AND employee_id = $4 AND status = 'AWAITING_PREPARATIONS'`,
			req.ID, req.NeedsInventoryReturn, req.NeedsEmailForwarding, req.EmployeeID)
		if err != nil {
			return fmt.Errorf("save preparations selection: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return nil
	})
}
```

**Kriteria penerimaan:**

- SavePreparationsSelection berhasil mengupdate flag needs_inventory_return dan needs_email_forwarding pada baris bersangkutan jika status AWAITING_PREPARATIONS
- SavePreparationsSelection mengembalikan domain.ErrConflict jika id salah, bukan milik employee, atau status bukan AWAITING_PREPARATIONS
- Fungsi scan() dan query Requests() memuat kolom baru ke dalam domain.LeaveRequest

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:43-51` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasikan SaveInventoryReturn dengan transisi status pada Postgres store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Menambahkan method SaveInventoryReturn(ctx context.Context, req domain.LeaveRequest, trace string) error pada Store. Menjalankan UPDATE pada leave_requests dalam satu transaksi: menyimpan inventory_returned_items, memperbarui status (menjadi APPROVED jika semua persiapan selesai atau tetap AWAITING_PREPARATIONS), serta mencatat audit trace LV-027 ke leave_events.

**Alasan:** Mendukung transisi status dan pencatatan task pengembalian barang inventaris (LV-027, C5) dan pengecekan sinkronisasi penyelesaian cabang persiapan (C4).

```go
func (s Store) SaveInventoryReturn(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET inventory_returned_items = $2, status = $3
WHERE id::text = $1 AND employee_id = $4 AND status = 'AWAITING_PREPARATIONS'`,
			req.ID, req.InventoryReturnedItems, req.Status, req.EmployeeID)
		if err != nil {
			return fmt.Errorf("save inventory return: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- SaveInventoryReturn memperbarui inventory_returned_items dan status pada database
- Mencatat record ke leave_events dengan trace LV-027 dan actor_id pemohon
- Mengembalikan domain.ErrConflict jika status saat ini bukan AWAITING_PREPARATIONS atau actor bukan pemilik request

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Implementasikan SaveEmailForwarding dengan transisi status pada Postgres store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Menambahkan method SaveEmailForwarding(ctx context.Context, req domain.LeaveRequest, trace string) error pada Store. Menjalankan UPDATE dalam transaksi: mengisi forwarded_to_employee_id, memperbarui status (menjadi APPROVED jika semua persiapan selesai), dengan guard status = 'AWAITING_PREPARATIONS' dan $2 <> employee_id, serta menulis event trace LV-028 ke leave_events.

**Alasan:** Mendukung transisi status dan pencatatan task alihkan surel kantor (LV-028, C6) serta sinkronisasi multi-branch completion (C4).

```go
func (s Store) SaveEmailForwarding(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET forwarded_to_employee_id = $2, status = $3
WHERE id::text = $1 AND employee_id = $4 AND $2 <> employee_id AND status = 'AWAITING_PREPARATIONS'`,
			req.ID, req.ForwardedToEmployeeID, req.Status, req.EmployeeID)
		if err != nil {
			return fmt.Errorf("save email forwarding: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- SaveEmailForwarding menyimpan forwarded_to_employee_id dan mengupdate status request
- Mencatat record ke leave_events dengan trace LV-028 dan actor_id pemohon
- Menolak eksekusi dan mengembalikan domain.ErrConflict bila forwarded_to_employee_id sama dengan employee_id pemohon atau status bukan AWAITING_PREPARATIONS

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S6. Perbarui model LeaveRequest, konstanta status, error domain, dan fungsi validasi persiapan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

Menambahkan trace constants untuk LV-027 (TraceReturnInventory = "LV-027") dan LV-028 (TraceForwardEmail = "LV-028"), status StatusAwaitingPreparations jika pengajuan memerlukan persiapan, serta field baru pada struct LeaveRequest: NeedsInventoryReturn, NeedsEmailForwarding, InventoryReturnedItems, ForwardedToEmployeeID. Modifikasi fungsi Decide: jika keputusan approve dan req.Days >= 5, alur memerlukan persiapan (masuk ke StatusAwaitingPreparations atau menunggu persiapan). Menambahkan fungsi domain SelectPreparations(req LeaveRequest, employee Employee, needsInventory, needsEmail bool) untuk validasi minimal 1 persiapan bila Days >= 5, fungsi ReturnInventory(req LeaveRequest, employee Employee, items string) dengan limit 200 karakter, dan fungsi ForwardEmail(req LeaveRequest, employee Employee, forwardToID string) yang menolak pengalihan ke diri sendiri.

**Alasan:** Sesuai perubahan C1-C6 dan keputusan analis pada domain logic, durasi cuti >= 5 hari memerlukan persiapan inklusif (inventaris dan/atau alih surel), di mana setiap tugas persiapan memiliki aturan bisnisnya masing-masing.

```go
const (
	StatusAwaitingPreparations Status = "AWAITING_PREPARATIONS"
	TraceReturnInventory             = "LV-027"
	TraceForwardEmail               = "LV-028"
	MaxInventoryLength              = 200
)

var (
	ErrPreparationRequired   = errors.New("paling sedikit satu persiapan harus dipilih")
	ErrInventoryTooLong      = errors.New("nama barang maksimal 200 karakter")
	ErrSelfDelegation        = errors.New("surel tidak boleh dialihkan ke diri sendiri")
	ErrNotAwaitingPrep       = errors.New("permintaan tidak dalam status menunggu persiapan")
)

func (r LeaveRequest) HasPendingPreparations() bool {
	if r.NeedsInventoryReturn && r.InventoryReturnedItems == nil { return true }
	if r.NeedsEmailForwarding && r.ForwardedToEmployeeID == nil { return true }
	return false
}
```

**Kriteria penerimaan:**

- Decide dengan Days >= 5 dan status approve mengarahkan request ke status StatusAwaitingPreparations
- SelectPreparations mengembalikan ErrPreparationRequired jika kedua pilihan bernilai false
- ReturnInventory menolak items lebih dari 200 karakter atau jika bukan pemohon
- ForwardEmail menolak jika forwardToID sama dengan employee.ID atau jika bukan pemohon

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S7. Tambahkan method SelectPreparations, ReturnInventory, dan ForwardEmail pada use case Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

Menambahkan signature pada interface Store: SavePreparationsSelection, SaveInventoryReturn, dan SaveEmailForwarding. Mengimplementasikan method pada Service: SelectPreparations(ctx, actorID, requestID, needsInventory, needsEmail), ReturnInventory(ctx, actorID, requestID, items), dan ForwardEmail(ctx, actorID, requestID, forwardToID). Setiap method mengambil actor dan leave request, memanggil fungsi domain terkait untuk validasi aturan bisnis, lalu menyimpan mutasi dan log trace (LV-027 untuk pengembalian barang, LV-028 untuk pengalihan surel) melalui store.

**Alasan:** Sesuai keputusan use case C4, C5, dan C6, aplikasi harus mengeksekusi use case pemilihan persiapan serta pelaksanaan masing-masing tugas persiapan yang dipilih karyawan.

```go
type Store interface {
	// existing methods...
	SavePreparationsSelection(ctx context.Context, req domain.LeaveRequest) error
	SaveInventoryReturn(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveEmailForwarding(ctx context.Context, req domain.LeaveRequest, trace string) error
}

func (s Service) ReturnInventory(ctx context.Context, actorID, reqID, items string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return domain.LeaveRequest{}, err }
	next, err := domain.ReturnInventory(req, actor, items)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveInventoryReturn(ctx, next, domain.TraceReturnInventory); err != nil { return domain.LeaveRequest{}, err }
	return next, nil
}
```

**Kriteria penerimaan:**

- ReturnInventory memvalidasi pemohon dan memanggil Store.SaveInventoryReturn dengan trace LV-027
- ForwardEmail memvalidasi bukan delegasi diri sendiri dan memanggil Store.SaveEmailForwarding dengan trace LV-028
- SelectPreparations memperbarui flag cabang persiapan terpilih

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:56-71` (baseline)

#### S8. Tambahkan endpoint HTTP POST untuk persiapan cuti, pengembalian inventaris, dan pengalihan surel

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S6, S7

Menambahkan routing pada Handler.Register: POST /api/v1/leave-requests/{id}/preparations, POST /api/v1/leave-requests/{id}/inventory-return, dan POST /api/v1/leave-requests/{id}/forward-email. Mengimplementasikan handler selectPreparations, returnInventory, dan forwardEmail dengan pembacaan payload JSON, pemanggilan service terkait, pemetaan domain errors ke failures list (misal: ErrInventoryTooLong -> 422, ErrSelfDelegation -> 422, ErrPreparationRequired -> 422), dan pengembalian respons JSON.

**Alasan:** Sesuai keputusan analis untuk C3, C4, C5, dan C6, endpoint API diperlukan agar frontend karyawan dapat mengirimkan pilihan persiapan dan menyelesaikan tugas LV-027 dan LV-028.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/preparations", h.selectPreparations)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/inventory-return", h.returnInventory) // LV-027
mux.HandleFunc("POST /api/v1/leave-requests/{id}/forward-email", h.forwardEmail)       // LV-028

type returnInventoryInput struct { Items string `json:"items"` }

func (h Handler) returnInventory(w http.ResponseWriter, r *http.Request) {
	var in returnInventoryInput
	if !decode(w, r, &in) { return }
	id := r.PathValue("id")
	res, err := h.Service.ReturnInventory(r.Context(), actor(r), id, in.Items)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Rute POST /api/v1/leave-requests/{id}/inventory-return terdaftar dan mengembalikan status 200 dengan data terbaru
- Rute POST /api/v1/leave-requests/{id}/forward-email terdaftar dan menolak pengalihan ke diri sendiri dengan status 422
- Rute POST /api/v1/leave-requests/{id}/preparations menerima status boolean ada_inventaris dan perlu_alih_surel

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S9. Tambahkan tipe payload dan fungsi client API untuk persiapan cuti di frontend

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S6, S7

Menambahkan tipe data SelectPreparationsInput, ReturnInventoryInput, ForwardEmailInput serta memperbarui interface LeaveRequest dengan field needsInventoryReturn, needsEmailForwarding, inventoryReturnedItems, dan forwardedToEmployeeId. Menambahkan fungsi-fungsi client: selectPreparations(actorId, id, input), returnInventory(actorId, id, input), dan forwardLeaveEmail(actorId, id, input).

**Alasan:** Sesuai checklist api.client pada C4, C5, dan C6 agar antarmuka UI dapat memanggil endpoint persiapan cuti, pengembalian inventaris, dan pengalihan surel kantor.

```tsx
export interface ReturnInventoryInput {
  items: string;
}

export interface ForwardEmailInput {
  forwardToEmployeeId: string;
}

/** LV-027 Kembalikan barang inventaris */
export function returnInventory(actorId: string, id: string, input: ReturnInventoryInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/inventory-return`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-028 Alihkan surel kantor */
export function forwardLeaveEmail(actorId: string, id: string, input: ForwardEmailInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/forward-email`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi returnInventory mengirimkan request POST ke /leave-requests/:id/inventory-return
- Fungsi forwardLeaveEmail mengirimkan request POST ke /leave-requests/:id/forward-email
- Tipe LeaveRequest mencakup atribut persiapan cuti

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S10. Integrasikan pemilihan persiapan dan form tugas persiapan cuti pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S8, S9

Menambahkan tampilan panel persiapan cuti jika permintaan cuti milik pemohon berstatus AWAITING_PREPARATIONS atau memiliki durasi >= 5 hari. Karyawan dapat memilih persiapan yang perlu dilakukan (minimal 1 pilihan antara pengembalian inventaris atau pengalihan surel) via selectPreparations, dan setelah dipilih, menampilkan ReturnInventoryForm dan/atau LeaveForwardEmailForm sesuai cabang yang aktif hingga selesai.

**Alasan:** Mewadahi alur gateway XOR-OR persiapan (GW-LV-PERSIAPAN-SPLIT) dan user task LV-027 serta LV-028 pada halaman kerja pemohon.

```tsx
import { ReturnInventoryForm } from "./return-inventory-form";
import { LeaveForwardEmailForm } from "./leave-forward-email-form";
import { selectPreparations } from "@/lib/api";

// Di dalam LeaveWorkspace, temukan permintaan aktif yang membutuhkan persiapan:
const myPendingPrepRequests = requests.filter(
  (r) => r.employeeId === actorId && (r.status === "AWAITING_PREPARATIONS" || (r.status === "APPROVED" && (r.days ?? 0) >= 5))
);

// Render section persiapan cuti jika ada request yang butuh diselesaikan:
{myPendingPrepRequests.map((req) => (
  <div key={req.id} className="leave-card leave-prep-card">
    <h2>Persiapan Cuti ({req.days} hari)</h2>
    {!req.needsInventoryReturn && !req.needsEmailForwarding ? (
      <div className="leave-prep-choices">
        <p>Pilih persiapan yang perlu Anda lakukan (minimal 1):</p>
        {/* Form pilihan checkbox needsInventory & needsEmail -> panggil selectPreparations */}
      </div>
    ) : (
      <div className="leave-prep-forms">
        {req.needsInventoryReturn && !req.inventoryReturnedItems && (
          <ReturnInventoryForm actorId={actorId} request={req} onSubmitted={reload} />
        )}
        {req.needsEmailForwarding && !req.forwardedToEmployeeId && (
          <LeaveForwardEmailForm actorId={actorId} request={req} employees={employees} onSubmitted={reload} />
        )}
      </div>
    )}
  </div>
))}
```

**Kriteria penerimaan:**

- Menampilkan kontrol multi-choice untuk memilih jenis persiapan jika cuti disetujui >= 5 hari
- Menampilkan ReturnInventoryForm jika cabang inventaris dipilih dan belum diisi
- Menampilkan LeaveForwardEmailForm jika cabang pengalihan surel dipilih dan belum diisi
- Memanggil reload() setelah penyimpanan persiapan berhasil dilakukan

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Perbarui pemetaan label status permintaan cuti untuk status persiapan

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S8, S9

Menambahkan label untuk status AWAITING_PREPARATIONS ke dalam pemetaan STATUS_LABEL agar status baru 'Menunggu Persiapan' dapat ditampilkan dengan benar di tabel daftar cuti.

**Alasan:** Sesuai perubahan pada layer use case dan state, permintaan cuti berdurasi >= 5 hari yang disetujui bertransisi ke status AWAITING_PREPARATIONS sebelum persiapan selesai dilakukan.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  AWAITING_PREPARATIONS: "Menunggu Persiapan",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_PREPARATIONS'] bernilai 'Menunggu Persiapan'
- TypeScript tidak melaporkan type error pada RECORD LeaveStatus

**Bukti:**

- `frontend/features/leave/status.ts:1-9` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S12. Buat komponen form pengembalian barang inventaris

**CREATE** `frontend/features/leave/return-inventory-form.tsx` · `ReturnInventoryForm` · disimpulkan · 100%

Bergantung pada: S8, S9

Membuat komponen form React ReturnInventoryForm yang memungkinkan pemohon cuti mengisi daftar barang inventaris yang dikembalikan (maksimal 200 karakter) dan mengirimkannya ke endpoint returnInventory.

**Alasan:** Sesuai aktivitas LV-027 pada diagram BPMN, karyawan harus menulis barang yang dikembalikan dengan batas maksimal 200 karakter sebelum proses cuti selesai.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { returnInventory, type LeaveRequest, APIError } from "@/lib/api";

interface ReturnInventoryFormProps {
  actorId: string;
  request: LeaveRequest;
  onSubmitted: (updated: LeaveRequest) => void;
}

export function ReturnInventoryForm({ actorId, request, onSubmitted }: ReturnInventoryFormProps) {
  const [items, setItems] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!items.trim()) {
      setError("Daftar barang inventaris wajib diisi.");
      return;
    }
    if (items.length > 200) {
      setError("Nama barang maksimal 200 karakter.");
      return;
    }
    setSubmitting(true);
    try {
      const updated = await returnInventory(actorId, request.id, { items });
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan pengembalian inventaris.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h3>Kembalikan Barang Inventaris</h3>
      <label>
        Daftar Barang (maks. 200 karakter)
        <textarea
          value={items}
          onChange={(e) => setItems(e.target.value)}
          maxLength={200}
          rows={3}
          required
        />
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={submitting}>
        {submitting ? "Menyimpan..." : "Simpan Pengembalian"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Input textarea memiliki batas maksimal 200 karakter
- Form menolak pengiriman kosong dan menampilkan pesan error
- Setelah pemanggilan returnInventory berhasil, onSubmitted dipanggil dengan data permintaan terbaru

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S13. Tampilkan rincian status persiapan cuti pada LeaveList

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S8, S9

Menambahkan kolom atau indikator rincian persiapan pada tabel daftar cuti, menampilkan keterangan barang inventaris yang dikembalikan serta karyawan penerima pengalihan surel jika ada.

**Alasan:** Sesuai checklist ui.status_label dan kebutuhan karyawan/atasan untuk melihat keputusan serta status pemenuhan persiapan cuti yang telah dicatat.

```tsx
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
        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
          {STATUS_LABEL[r.status] ?? r.status}
        </span>
      </td>
      <td className="leave-muted">
        {r.inventoryReturnedItems && <div>Inventaris: {r.inventoryReturnedItems}</div>}
        {r.forwardedToEmployeeId && <div>Surel dialihkan</div>}
        {!r.inventoryReturnedItems && !r.forwardedToEmployeeId && "—"}
      </td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Tabel riwayat menampilkan rincian barang inventaris dan pengalihan surel yang telah tercatat
- Badge status menampilkan label status yang tepat termasuk AWAITING_PREPARATIONS

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S14. Buat komponen form pengalihan surel kantor

**CREATE** `frontend/features/leave/leave-forward-email-form.tsx` · `LeaveForwardEmailForm` · disimpulkan · 100%

Bergantung pada: S8, S9

Membuat komponen form React LeaveForwardEmailForm yang menampilkan dropdown daftar karyawan lain (selain pemohon) untuk dialihkan surel kantornya (LV-028).

**Alasan:** Sesuai aktivitas LV-028 pada diagram BPMN, surel dialihkan ke satu karyawan lain dan tidak boleh dialihkan ke pemohon sendiri.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { forwardLeaveEmail, type LeaveRequest, type Employee, APIError } from "@/lib/api";

interface LeaveForwardEmailFormProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onSubmitted: (updated: LeaveRequest) => void;
}

export function LeaveForwardEmailForm({ actorId, request, employees, onSubmitted }: LeaveForwardEmailFormProps) {
  const [targetId, setTargetId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const eligibleEmployees = employees.filter((e) => e.id !== actorId);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!targetId) {
      setError("Pilih karyawan penerima pengalihan surel.");
      return;
    }
    setSubmitting(true);
    try {
      const updated = await forwardLeaveEmail(actorId, request.id, { forwardToEmployeeId: targetId });
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengalihkan surel.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h3>Alihkan Surel Kantor</h3>
      <label>
        Karyawan Pengganti
        <select value={targetId} onChange={(e) => setTargetId(e.target.value)} required>
          <option value="">-- Pilih Karyawan --</option>
          {eligibleEmployees.map((e) => (
            <option key={e.id} value={e.id}>{e.name} ({e.email})</option>
          ))}
        </select>
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={submitting}>
        {submitting ? "Mengalihkan..." : "Simpan Pengalihan Surel"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Dropdown karyawan tidak mencantumkan karyawan pemohon (actorId)
- Validasi memastikan satu karyawan dipilih sebelum submit
- Memanggil forwardLeaveEmail dan memicu callback onSubmitted saat berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S15. Tambahkan aturan style untuk form persiapan dan badge status baru

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S10, S11, S12, S13, S14

Menambahkan kelas CSS .leave-prep-card, .leave-prep-choices, .leave-prep-forms, dan styling status .leave-status--awaiting_preparations dengan memanfaatkan token warna yang tersedia.

**Alasan:** Mendukung estetika dan keterbacaan komponen form persiapan dan label status baru sesuai checklist style.screen.

```css
.leave-prep-card {
  margin-bottom: 24px;
  border: 1px solid var(--color-line);
}

.leave-prep-choices {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 12px;
}

.leave-prep-forms {
  display: grid;
  gap: 16px;
  margin-top: 16px;
}

.leave-status--awaiting_preparations {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}
```

**Kriteria penerimaan:**

- Status badge .leave-status--awaiting_preparations menggunakan warna pending token (--color-pending)
- Form dan panel persiapan tertata dengan margin dan border yang konsisten

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S16. Uji logika percabangan durasi cuti dan pemilihan persiapan di domain model

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S10

Perbarui TestApproveRecordsTheDecision dan tambahkan sub-test untuk menguji: (1) cuti < 5 hari (misal 3 hari) yang disetujui langsung beralih ke StatusApproved tanpa memerlukan persiapan; (2) cuti >= 5 hari (misal 5 hari) yang disetujui beralih ke StatusAwaitingPreparations; (3) fungsi SelectPreparations yang menguji kombinasi cabang inclusive OR (hanya inventaris, hanya surel, keduanya, dan penolakan jika tidak memilih satupun dengan ErrPreparationRequired).

**Alasan:** Sesuai keputusan analis untuk C1, C2, C3, dan C4, logika gateway keputusan cuti 5 hari atau lebih dan OR-split persiapan harus diverifikasi pada tingkat domain sebelum integrasi database/service.

```go
func TestApproveBranchDurationAndPreparations(t *testing.T) {
	// Cuti < 5 hari (3 hari): langsung APPROVED
	reqShort, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	gotShort, err := Decide(reqShort, budi, DecisionApprove, "", now)
	if err != nil || gotShort.Status != StatusApproved {
		t.Fatalf("cuti < 5 hari harus langsung disetujui: %v", err)
	}

	// Cuti >= 5 hari (5 hari): masuk StatusAwaitingPreparations
	reqLong, _ := NewRequest(rina, day(17), day(21), "Liburan panjang", now)
	gotLong, err := Decide(reqLong, budi, DecisionApprove, "", now)
	if err != nil || gotLong.Status != StatusAwaitingPreparations {
		t.Fatalf("cuti >= 5 hari harus masuk persiapan: %v", err)
	}

	// Pemilihan persiapan: kosong harus error
	_, err = SelectPreparations(gotLong, rina, false, false)
	if !errors.Is(err, ErrPreparationRequired) {
		t.Fatalf("want ErrPreparationRequired, got %v", err)
	}
	// Pemilihan valid (kombinasi 1 atau keduanya)
	sel, err := SelectPreparations(gotLong, rina, true, false)
	if err != nil || !sel.NeedsInventoryReturn || sel.NeedsEmailForwarding {
		t.Fatalf("validasi seleksi inventaris gagal: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memastikan cuti < 5 hari menghasilkan status StatusApproved
- Pengujian berhasil memastikan cuti >= 5 hari menghasilkan status StatusAwaitingPreparations
- SelectPreparations dengan false/false mengembalikan ErrPreparationRequired
- SelectPreparations dengan true/false atau true/true berhasil menetapkan flag persiapan terkait

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S17. Uji use case Service untuk percabangan peninjauan, pengembalian inventaris, dan pengalihan surel

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Perbarui TestReviewRecordsTheBranchTask untuk mengevaluasi durasi cuti dan trace log. Tambahkan fungsi pengujian TestReturnInventory dan TestForwardEmail pada service_test.go untuk menguji: eksekusi ReturnInventory dengan trace LV-027 dan validasi batas 200 karakter; eksekusi ForwardEmail dengan trace LV-028 dan pencegahan pengalihan surel ke diri sendiri (ErrSelfDelegation).

**Alasan:** Sesuai keputusan analis C2, C5, dan C6, lapisan application service harus memvalidasi transisi state, audit event trace untuk task baru (LV-027, LV-028), serta pembatasan aktor/parameter.

```go
func TestReturnInventoryAndForwardEmailFlow(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Submit cuti 5 hari (17 s.d 21)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-21", Reason: "Liburan"})
	reviewed, _ := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if reviewed.Status != domain.StatusAwaitingPreparations {
		t.Fatalf("want StatusAwaitingPreparations, got %v", reviewed.Status)
	}

	// LV-027: Return inventory gagal jika > 200 karakter
	tooLong := string(make([]byte, 201))
	_, err := svc.ReturnInventory(context.Background(), "e-rina", created.ID, tooLong)
	if !errors.Is(err, domain.ErrInventoryTooLong) {
		t.Fatalf("want ErrInventoryTooLong, got %v", err)
	}

	// LV-028: Forward email gagal jika ke diri sendiri
	_, err = svc.ForwardEmail(context.Background(), "e-rina", created.ID, "e-rina")
	if !errors.Is(err, domain.ErrSelfDelegation) {
		t.Fatalf("want ErrSelfDelegation, got %v", err)
	}

	// Berhasil alihkan surel ke Dimas
	_, err = svc.ForwardEmail(context.Background(), "e-rina", created.ID, "e-dimas")
	if err != nil || store.Log[len(store.Log)-1].Trace != domain.TraceForwardEmail {
		t.Fatalf("gagal alihkan surel atau trace bukan LV-028: %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi status persiapan untuk pengajuan 5 hari atau lebih
- TestReturnInventory memverifikasi penolakan inventaris > 200 karakter dan pencatatan trace LV-027 jika sukses
- TestForwardEmail menolak pengalihan jika forwardToID sama dengan actor pemohon dan mencatat trace LV-028 jika berhasil

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S18. Perbarui integrasi Store Postgres untuk alur keputusan cuti dan penambahan persiapan

**MODIFY** `backend/internal/leave/adapter/postgres/store_test.go` · `TestCreateDecideAndTrace` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S10

Sesuaikan TestCreateDecideAndTrace untuk menguji siklus hidup lengkap cuti yang memiliki durasi >= 5 hari di PostgreSQL: pembuatan request, persetujuan atasan dengan status AWAITING_PREPARATIONS, pemanggilan SaveInventoryReturn dan SaveEmailForwarding, serta verifikasi event trace audit log di tabel leave_events (LV-001, LV-003, LV-027, LV-028).

**Alasan:** Memastikan store_test.go yang sebelumnya hanya menguji cuti 3 hari disesuaikan agar tidak pecah dan menguji fungsi baru SaveInventoryReturn dan SaveEmailForwarding pada database PostgreSQL.

```go
func TestStorePreparationsAndTrace(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	budi, _ := store.Employee(ctx, "e-budi")
	dimas, _ := store.Employee(ctx, "e-dimas")

	req, _ := domain.NewRequest(rina, time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 21, 0, 0, 0, 0, time.UTC), "Cuti panjang", now)
	created, _ := store.Create(ctx, req, domain.TraceSubmit)
	approved, _ := domain.Decide(created, budi, domain.DecisionApprove, "", now.Add(time.Hour))
	_ = store.SaveDecision(ctx, approved, domain.TraceApprove)

	approved.InventoryReturnedItems = ptr("Laptop kantor")
	if err := store.SaveInventoryReturn(ctx, approved, domain.TraceReturnInventory); err != nil {
		t.Fatalf("save inventory return: %v", err)
	}
	approved.ForwardedToEmployeeID = ptr(dimas.ID)
	if err := store.SaveEmailForwarding(ctx, approved, domain.TraceForwardEmail); err != nil {
		t.Fatalf("save email forwarding: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Store berhasil menyimpan data inventory_returned_items dan forwarded_to_employee_id
- Constraint check_inventory_len dan pencegahan pengalihan surel ke diri sendiri berjalan di Postgres
- Event LV-027 dan LV-028 tersimpan secara berurutan di tabel leave_events

**Bukti:**

- `backend/internal/leave/adapter/postgres/store_test.go:38-77` (baseline)

#### S19. Perbarui dan tambahkan pengujian HTTP handler untuk persiapan cuti, pengembalian inventaris, dan alih surel

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S15

Sesuaikan TestSubmitThenApprove agar mengakomodasi status AWAITING_PREPARATIONS jika durasi cuti >= 5 hari atau tetap APPROVED jika < 5 hari. Tambahkan pengujian TestReturnInventoryEndpoint dan TestForwardEmailEndpoint untuk memastikan endpoint POST /api/v1/leave-requests/{id}/inventory-return dan POST /api/v1/leave-requests/{id}/forward-email mengembalikan status HTTP 200 saat payload valid, HTTP 422 saat payload melebihi batas / diri sendiri, dan HTTP 403/404 saat otorisasi salah.

**Alasan:** Sesuai keputusan analis untuk C4, C5, dan C6, seluruh endpoint baru yang ditambahkan pada HTTP adapter handler harus diuji kinerjanya beserta status respons HTTP yang dihasilkan.

```go
func TestReturnInventoryAndForwardEmailEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Return inventory: valid payload
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/inventory-return", "e-rina", `{"items":"Monitor dan Mouse"}`)
	if code != http.StatusOK {
		t.Fatalf("return inventory want 200, got %d", code)
	}

	// Forward email: tidak boleh dialihkan ke pemohon sendiri
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/forward-email", "e-rina", `{"forwardToEmployeeId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("self forward want 422, got %d", code)
	}

	// Forward email: valid target
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/forward-email", "e-rina", `{"forwardToEmployeeId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("valid forward want 200, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/inventory-return mengembalikan 200 OK saat data valid
- POST /api/v1/leave-requests/{id}/forward-email mengembalikan 422 saat forwardToEmployeeId adalah pemohon
- POST /api/v1/leave-requests/{id}/forward-email mengembalikan 200 OK saat forwardToEmployeeId karyawan lain

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S20. Buat unit test komponen ReturnInventoryForm

**CREATE** `frontend/features/leave/return-inventory-form.test.tsx` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S15

Buat pengujian komponen ReturnInventoryForm menggunakan vitest dan react-testing-library untuk memverifikasi: (1) validasi klien ketika teks input kosong atau melebihi 200 karakter; (2) pemanggilan fungsi API returnInventory dengan parameter actorId, requestId, dan items yang sesuai; (3) pemanggilan callback onSubmitted setelah submit berhasil; (4) penanganan error jika API mengembalikan kegagalan.

**Alasan:** Sesuai keputusan analis untuk C5 [test.ui], komponen UI pengembalian barang inventaris harus diuji perilakunya terhadap batasan 200 karakter serta komunikasi API.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { ReturnInventoryForm } from "./return-inventory-form";

afterEach(() => vi.restoreAllMocks());

describe("ReturnInventoryForm", () => {
  const req = { id: "r1", employeeId: "e-rina" } as api.LeaveRequest;

  it("submits inventory items within 200 characters limit", async () => {
    const user = userEvent.setup();
    const spy = vi.spyOn(api, "returnInventory").mockResolvedValue({ ...req, inventoryReturnedItems: "Laptop & Charger" });
    const onSubmitted = vi.fn();
    render(<ReturnInventoryForm actorId="e-rina" request={req} onSubmitted={onSubmitted} />);

    await user.type(screen.getByRole("textbox"), "Laptop & Charger");
    await user.click(screen.getByRole("button", { name: "Simpan Pengembalian" }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { items: "Laptop & Charger" });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Form menampilkan textarea dengan atribut maxLength=200
- API returnInventory dipanggil dengan argumen yang benar saat formulir disubmit
- Pesan error ditampilkan di antarmuka jika API mengalami kegagalan

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S21. Buat unit test komponen LeaveForwardEmailForm

**CREATE** `frontend/features/leave/leave-forward-email-form.test.tsx` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S15

Buat pengujian komponen LeaveForwardEmailForm untuk memverifikasi: (1) dropdown hanya menampilkan karyawan selain pemohon sendiri; (2) validasi ketika belum ada karyawan yang dipilih; (3) pemanggilan fungsi API forwardLeaveEmail dengan forwardToEmployeeId terpilih; (4) penanganan respons error dari server.

**Alasan:** Sesuai keputusan analis untuk C6 [test.ui], komponen UI pengalihan surel harus diuji guna memastikan aktor pemohon tidak dapat memilih dirinya sendiri dan alur submit berjalan benar.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveForwardEmailForm } from "./leave-forward-email-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveForwardEmailForm", () => {
  const req = { id: "r1", employeeId: "e-rina" } as api.LeaveRequest;
  const employees: api.Employee[] = [
    { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
    { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  ];

  it("excludes the current actor from dropdown and submits selected employee", async () => {
    const user = userEvent.setup();
    const spy = vi.spyOn(api, "forwardLeaveEmail").mockResolvedValue({ ...req, forwardedToEmployeeId: "e-dimas" });
    const onSubmitted = vi.fn();
    render(<LeaveForwardEmailForm actorId="e-rina" request={req} employees={employees} onSubmitted={onSubmitted} />);

    expect(screen.queryByText(/Rina/)).not.toBeInTheDocument();
    expect(screen.getByText(/Dimas/)).toBeInTheDocument();

    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.click(screen.getByRole("button", { name: /Simpan|Mengalihkan/ }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { forwardToEmployeeId: "e-dimas" });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Pemohon sendiri tidak muncul dalam pilihan dropdown karyawan pengganti
- API forwardLeaveEmail dipanggil dengan ID target karyawan yang dipilih
- Pesan error tampil saat pengalihan gagal atau belum ada karyawan yang dipilih

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `ui.decision`: tidak berlaku (Cabang 'Tidak' pada keputusan 'Cuti 5 hari atau lebih?' dievaluasi otomatis oleh sistem berdasarkan data durasi cuti, bukan opsi yang dipilih oleh pengguna di layar UI.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `api.decision`: tidak berlaku (Keputusan 'Cuti 5 hari atau lebih?' merupakan percabangan otomatis sistem berdasarkan lama_cuti, bukan nilai keputusan yang dikirim melalui request API.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `usecase.branch`: ditangani (S6)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `test.branches`: ditangani (S16)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `ui.decision`: tidak berlaku (Pilihan cabang 'Cuti 5 hari atau lebih?' dievaluasi otomatis oleh sistem berdasarkan data lama cuti yang tersimpan, bukan dipilih manual oleh pengguna pada antarmuka.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.decision`: tidak berlaku (Keputusan atasan melalui API tetap berupa persetujuan ('approve'); penentuan cabang >= 5 hari dihitung oleh sistem di backend tanpa penambahan enum keputusan baru pada endpoint API.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.branches`: ditangani (S16, S17)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `state.guard`: ditangani (S3)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `ui.outcome`: ditangani (S10)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `api.decision`: ditangani (S8)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `test.branches`: ditangani (S16)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.record_chosen`: ditangani (S1, S3, S6)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.sync_chosen`: ditangani (S4, S5, S6)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.choose`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.after_block`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `ui.choice`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.client`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.combinations`: ditangani (S16)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.ui`: ditangani (S20, S21)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.existing`: ditangani (S18, S19)
- `ACTIVITY_ADDED:LV-027` `ui.screen`: ditangani (S10, S12)
- `ACTIVITY_ADDED:LV-027` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-027` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-027` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-027` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-027` `usecase.handler`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-027` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-027` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-027` `ui.status_label`: ditangani (S11, S13)
- `ACTIVITY_ADDED:LV-027` `test.flow`: ditangani (S17, S19)
- `ACTIVITY_ADDED:LV-027` `test.ui`: ditangani (S20)
- `ACTIVITY_ADDED:LV-028` `ui.screen`: ditangani (S10, S14)
- `ACTIVITY_ADDED:LV-028` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-028` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-028` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-028` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-028` `usecase.handler`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-028` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-028` `db.schema`: ditangani (S1, S2, S5)
- `ACTIVITY_ADDED:LV-028` `ui.status_label`: ditangani (S11, S13)
- `ACTIVITY_ADDED:LV-028` `test.flow`: ditangani (S17, S19)
- `ACTIVITY_ADDED:LV-028` `test.ui`: ditangani (S21)

## Asumsi

- Perhitungan lama_cuti pada cabang menggunakan field Days yang sudah dihitung saat pengajuan (keduanya inklusif).
- Atribut 'days' pada leave_requests sudah mencakup penghitungan kedua ujung tanggal secara inklusif sebagaimana divalidasi saat pengajuan.
- Pilihan persiapan (ada_inventaris dan perlu_alih_surel) ditentukan oleh pemohon cuti ketika mengajukan atau saat memasuki tahapan persiapan cuti panjang.
- Jika lama_cuti >= 5 hari, minimal satu pilihan persiapan harus bernilai true sesuai catatan BPMN.
- Diasumsikan pemilihan cabang persiapan dilakukan oleh pemohon cuti setelah pengajuan disetujui oleh atasan jika lama cuti 5 hari atau lebih.
- Pengembalian barang inventaris hanya dapat dilakukan oleh karyawan pemilik pengajuan cuti (pemohon).
- Pilihan cabang apakah ada_inventaris bernilai benar ditentukan saat tahap persiapan cuti setelah persetujuan manajer untuk cuti 5 hari atau lebih.
- Daftar karyawan untuk pilihan tujuan pengalihan surel diambil dari endpoint yang sudah ada GET /api/v1/employees.
- Langkah persiapan cuti dilakukan oleh pemohon setelah pengajuan dinyatakan disetujui (APPROVED) dan lama cuti >= 5 hari.

## Risiko

- Apakah transisi status pengajuan cuti perlu beralih ke status baru (misal 'PREPARATION' atau 'IN_PREPARATION') saat disetujui untuk cuti >= 5 hari sebelum akhirnya selesai, atau tetap menggunakan status 'APPROVED' dengan pengecekan kelengkapan tugas persiapan?
- Kapan persisnya karyawan memilih cabang persiapan (apakah saat atasan menyetujui, atau segera setelah status pengajuan berubah menjadi disetujui dengan >= 5 hari) belum ditentukan secara eksplisit pada diagram BPMN.
- Jika backend menolak pengalihan surel karena ID karyawan tidak valid, UI harus menangani dan menampilkan pesan error secara ramah kepada pengguna tanpa kehilangan isian form.
- Apakah terdapat batas waktu (deadline/SLA) bagi karyawan untuk menyelesaikan persiapan sebelum hari cuti dimulai?
- Apakah status permintaan cuti otomatis menjadi 'Disetujui Final' atau tetap berstatus 'Disetujui' setelah kedua persiapan (jika keduanya dipilih) telah selesai dilakukan?
- Apakah pengajuan cuti yang memerlukan persiapan dapat dibatalkan oleh pemohon sebelum menyelesaikan persiapan inventaris dan surel?
- Apakah ada batas waktu (timeout/deadline) bagi karyawan untuk menyelesaikan persiapan sebelum persetujuan cuti kedaluwarsa atau otomatis dibatalkan?
- Sinkronisasi penyelesaian tugas persiapan saat kedua cabang (inventaris dan surel) dipilih bersamaan perlu dipastikan selesai sepenuhnya sebelum status cuti beralih ke disetujui akhir.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SavePreparationsSelection`)
- item: a db step cannot address this checklist item (`db.schema`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveInventoryReturn`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveEmailForwarding`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 144369 tokens · 149 s
