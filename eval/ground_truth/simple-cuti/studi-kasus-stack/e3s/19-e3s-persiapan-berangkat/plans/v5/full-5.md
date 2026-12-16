# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:12 UTC

## Ringkasan

Rencana ini mengimplementasikan alur persiapan cuti panjang (>= 5 hari) setelah persetujuan cuti. Alur mencakup penambahan blok OR inklusif di mana karyawan memilih persiapan yang diperlukan (pengembalian inventaris maks 200 karakter dan/atau pengalihan surel ke karyawan lain), serta pembaruan antarmuka dan backend dari migrasi basis data hingga pengujian menyeluruh.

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

- **Perlu dikonfirmasi**: Kapan tepatnya karyawan memilih persiapan yang perlu dilakukan: apakah formulir pemilihan muncul langsung setelah atasan menyetujui cuti, atau dipilih sejak awal saat pengajuan cuti?
- **Perlu dikonfirmasi**: Apakah pemilihan persiapan cuti dapat dilakukan di awal saat pengajuan cuti, ataukah harus menunggu persetujuan dari atasan terlebih dahulu?
- **Perlu dikonfirmasi**: Apakah ada status khusus pada pengajuan cuti selama tahap persiapan inventaris dan pengalihan surel berlangsung sebelum dokumen dianggap selesai sepenuhnya?
- **Perlu dikonfirmasi**: Apakah pengalihan surel kantor dapat diperbarui/diedit kembali oleh karyawan sebelum cuti dimulai?
- **Perlu dikonfirmasi**: Apakah ada kondisi spesifik kapan tugas persiapan ini kedaluwarsa jika karyawan tidak kunjung menyelesaikannya?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | - | S5 | - | S16 |
| Catat cuti disetujui · `ADD_BRANCH` | - | S5 | - | S16 |
| Kembalikan barang inventaris · `ADD_DECISION` | - | S5, S6, S7 | S9 | S17 |
| Kembalikan barang inventaris · `STACK_FORMED` | S1, S2 | S5, S6, S7 | S8, S10 | S17, S18, S19, S20 |
| Kembalikan barang inventaris · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S9, S11, S12, S13, S15 | S21, S22, S23 |
| Alihkan surel kantor · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S9, S11, S12, S14, S15 | S24, S25, S26 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk tugas persiapan inventaris dan pengalihan surel

**CREATE** `backend/migrations/000003_prep_tasks.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Menambahkan kolom dan batasan pada tabel `leave_requests` untuk mendukung alur persiapan cuti panjang (>= 5 hari). Menambahkan kolom `inventory_returned` (TEXT dengan CHECK length <= 200), `email_delegatee_id` (TEXT REFERENCES employees(id)), status penantian persiapan baru (misalnya 'AWAITING_PREPARATION' atau memperbarui check constraint status yang ada), dan flag/kolom untuk mencatat kebutuhan cabang persiapan `ada_inventaris` dan `perlu_alih_surel`. Memastikan bahwa pemohon tidak dapat mendelegasikan surel ke dirinya sendiri melalui CHECK constraint `(email_delegatee_id IS NULL OR email_delegatee_id <> employee_id)`.

**Alasan:** Sesuai perubahan C4, C5, C6 dan catatan tugas BPMN: cuti >= 5 hari memerlukan persiapan pengembalian inventaris (maks 200 karakter) dan pengalihan surel ke karyawan lain (bukan pemohon). Migrasi baru melanjutkan 000002_demo_employees.up.sql.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'AWAITING_PREPARATION', 'APPROVED', 'REJECTED')),
    ADD COLUMN needs_inventory BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN needs_email_delegation BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN returned_inventory TEXT CHECK (returned_inventory IS NULL OR char_length(returned_inventory) <= 200),
    ADD COLUMN email_delegatee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT chk_delegatee_not_self CHECK (email_delegatee_id IS NULL OR email_delegatee_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_prep_tasks.up.sql berhasil dijalankan pada PostgreSQL.
- Kolom returned_inventory menolak input dengan panjang lebih dari 200 karakter.
- Kolom email_delegatee_id menolak ID karyawan yang sama dengan employee_id pemohon cuti.
- Tabel leave_requests mengizinkan status baru yang diperlukan untuk alur persiapan.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Buat migrasi rollback untuk tugas persiapan

**CREATE** `backend/migrations/000003_prep_tasks.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Menghapus kolom tambahan (`returned_inventory`, `email_delegatee_id`, `needs_inventory`, `needs_email_delegation`) dan mengembalikan constraint status pada tabel `leave_requests` ke versi sebelumnya.

**Alasan:** Setiap file migrasi .up.sql memerlukan pasangan .down.sql yang simetris sesuai konvensi repositori.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_delegatee_not_self,
    DROP COLUMN IF EXISTS returned_inventory,
    DROP COLUMN IF EXISTS email_delegatee_id,
    DROP COLUMN IF EXISTS needs_inventory,
    DROP COLUMN IF EXISTS needs_email_delegation,
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_prep_tasks.down.sql berhasil mengeksekusi rollback tanpa error.
- Struktur tabel leave_requests kembali ke kondisi awal 000001_leave_requests.up.sql.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasikan SaveInventoryReturn pada adapter Postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan metode `SaveInventoryReturn(ctx context.Context, requestID, employeeID, items string, nextStatus string, trace string) error` untuk menyimpan daftar barang inventaris yang dikembalikan, memperbarui status permintaan cuti jika seluruh persiapan selesai, serta mencatat entri jejak trace `LV-027` ke tabel `leave_events` dalam satu transaksi PostgreSQL.

**Alasan:** Perubahan C5 memerlukan penyimpanan data pengembalian inventaris oleh pemohon serta pencatatan audit log `leave_events` dengan trace `LV-027`.

```go
func (s Store) SaveInventoryReturn(ctx context.Context, reqID, actorID, items, nextStatus, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET returned_inventory = $2, status = CASE WHEN $3 <> '' THEN $3 ELSE status END
WHERE id::text = $1 AND employee_id = $4`,
			reqID, items, nextStatus, actorID)
		if err != nil {
			return fmt.Errorf("save inventory return: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, nextStatus, map[string]string{"returned_inventory": items})
	})
}
```

**Kriteria penerimaan:**

- Metode SaveInventoryReturn mengupdate kolom returned_inventory pada baris leave_requests yang sesuai.
- Jika employee_id tidak cocok atau id tidak ditemukan, mengembalikan domain.ErrConflict.
- Mencatat entri pada tabel leave_events dengan trace LV-027 dan actor_id yang sesuai.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasikan SaveEmailDelegation pada adapter Postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan metode `SaveEmailDelegation(ctx context.Context, requestID, employeeID, delegateeID string, nextStatus string, trace string) error` untuk menyimpan karyawan delegasi surel, memvalidasi bahwa delegasi bukan ke pemohon sendiri, memperbarui status bila seluruh persiapan terpenuhi, dan mencatat event trace `LV-028` ke tabel `leave_events` dalam satu transaksi PostgreSQL.

**Alasan:** Perubahan C6 mengharuskan pencatatan delegasi surel kantor kepada satu karyawan lain (bukan pemohon) dan pencatatan riwayat audit event `LV-028`.

```go
func (s Store) SaveEmailDelegation(ctx context.Context, reqID, actorID, delegateeID, nextStatus, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET email_delegatee_id = $2, status = CASE WHEN $3 <> '' THEN $3 ELSE status END
WHERE id::text = $1 AND employee_id = $4 AND $2 <> $4`,
			reqID, delegateeID, nextStatus, actorID)
		if err != nil {
			return fmt.Errorf("save email delegation: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, nextStatus, map[string]string{"email_delegatee_id": delegateeID})
	})
}
```

**Kriteria penerimaan:**

- Metode SaveEmailDelegation menyimpan ID delegasi surel pada leave_requests.
- Penugasan pengalihan ke diri sendiri ditolak dengan domain.ErrConflict atau error constraint.
- Mencatat entri pada leave_events dengan trace LV-028.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui model domain cuti, status, error, dan logika evaluasi persiapan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S1, S2, S3, S4

Menambahkan status baru `StatusAwaitingPreparation = "AWAITING_PREPARATION"` serta konstanta trace `TraceReturnInventory = "LV-027"` dan `TraceDelegateEmail = "LV-028"`. Menambahkan error domain baru: `ErrPrepChoiceRequired`, `ErrInventoryTooLong`, `ErrSelfDelegation`, dan `ErrPrepNotPending`. Menambahkan field pada `LeaveRequest`: `NeedsInventory bool`, `NeedsEmailDelegation bool`, `ReturnedInventory string`, dan `EmailDelegateeID string`. Memperbarui fungsi `Decide`: jika keputusan disetujui (`DecisionApprove`), periksa lama cuti (`req.Days`). Jika `req.Days >= 5`, status beralih ke `StatusAwaitingPreparation`, bukan langsung `StatusApproved`. Menambahkan helper domain `ChoosePreparation(req LeaveRequest, actor Employee, needsInventory, needsEmail bool) (LeaveRequest, error)` yang memastikan minimal satu opsi dipilih, `ValidateReturnInventory(req LeaveRequest, actor Employee, items string) error` yang memastikan panjang `items <= 200` dan hanya oleh pemohon, serta `ValidateDelegateEmail(req LeaveRequest, actor Employee, delegateeID string) error` yang memastikan delegasi bukan ke pemohon sendiri.

**Alasan:** Sesuai BPMN dan keputusan analis untuk C1, C2, C3, C4, C5, dan C6, cuti 5 hari atau lebih membutuhkan alur persiapan cuti (LV-027 dan/atau LV-028). Status penantian 'AWAITING_PREPARATION' menampung pengajuan hingga seluruh persiapan yang dipilih terpenuhi.

```go
const (
	StatusSubmitted           Status = "SUBMITTED"
	StatusAwaitingPreparation Status = "AWAITING_PREPARATION"
	StatusApproved            Status = "APPROVED"
	StatusRejected            Status = "REJECTED"

	TraceReturnInventory = "LV-027"
	TraceDelegateEmail   = "LV-028"
)

var (
	ErrPrepChoiceRequired = errors.New("at least one preparation task must be chosen")
	ErrInventoryTooLong   = errors.New("returned inventory description cannot exceed 200 characters")
	ErrSelfDelegation     = errors.New("cannot delegate email to yourself")
	ErrPrepNotPending     = errors.New("request is not awaiting preparation")
)

func (r LeaveRequest) IsPreparationComplete() bool {
	if r.NeedsInventory && strings.TrimSpace(r.ReturnedInventory) == "" { return false }
	if r.NeedsEmailDelegation && strings.TrimSpace(r.EmailDelegateeID) == "" { return false }
	return true
}

// Pada Decide ketika DecisionApprove:
if req.Days >= 5 {
	next.Status = StatusAwaitingPreparation
} else {
	next.Status = StatusApproved
}
```

**Kriteria penerimaan:**

- Pengajuan dengan Days < 5 saat disetujui berpindah ke status APPROVED.
- Pengajuan dengan Days >= 5 saat disetujui berpindah ke status AWAITING_PREPARATION.
- Pemilihan opsi persiapan menolak jika kedua flag false dengan ErrPrepChoiceRequired.
- Deskripsi inventaris lebih dari 200 karakter mengembalikan ErrInventoryTooLong.
- Pendelegasian surel ke diri sendiri mengembalikan ErrSelfDelegation.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S6. Perbarui interface Store dan tambahkan use case persiapan cuti pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S1, S2, S3, S4

Perbarui interface `Store` dengan menambahkan `SavePreparationChoice(ctx context.Context, req domain.LeaveRequest) error`, `SaveInventoryReturn(ctx context.Context, reqID, actorID, items, nextStatus, trace string) error`, dan `SaveEmailDelegation(ctx context.Context, reqID, actorID, delegateeID, nextStatus, trace string) error`. Implementasikan metode baru pada `Service`: `ChoosePreparation(ctx context.Context, actorID, requestID string, needsInventory, needsEmail bool) (domain.LeaveRequest, error)`, `ReturnInventory(ctx context.Context, actorID, requestID, items string) (domain.LeaveRequest, error)`, dan `DelegateEmail(ctx context.Context, actorID, requestID, delegateeID string) (domain.LeaveRequest, error)`. Jika setelah eksekusi pengembalian barang atau delegasi surel seluruh persiapan terpenuhi (`IsPreparationComplete() == true`), ubah status menjadi `domain.StatusApproved` dan teruskan `nextStatus` ke store.

**Alasan:** Use case service mengorkestrasi validasi aturan bisnis domain dan persistensi transaksi melalui Store serta memastikan status bergerak ke APPROVED saat blok multi-choice persiapan selesai.

```go
type ChoosePreparationInput struct {
	NeedsInventory       bool `json:"needsInventory"`
	NeedsEmailDelegation bool `json:"needsEmailDelegation"`
}

func (s Service) ReturnInventory(ctx context.Context, actorID, reqID, items string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return domain.LeaveRequest{}, err }
	if req.EmployeeID != actor.ID { return domain.LeaveRequest{}, domain.ErrForbidden }
	if req.Status != domain.StatusAwaitingPreparation { return domain.LeaveRequest{}, domain.ErrPrepNotPending }
	if len([]rune(strings.TrimSpace(items))) > 200 { return domain.LeaveRequest{}, domain.ErrInventoryTooLong }
	nextStatus := ""
	req.ReturnedInventory = strings.TrimSpace(items)
	if req.IsPreparationComplete() { nextStatus = string(domain.StatusApproved) }
	err = s.Store.SaveInventoryReturn(ctx, reqID, actorID, req.ReturnedInventory, nextStatus, domain.TraceReturnInventory)
	if err != nil { return domain.LeaveRequest{}, err }
	return s.Store.Request(ctx, reqID)
}
```

**Kriteria penerimaan:**

- Aktor bukan pemilik pengajuan cuti ditolak dengan ErrForbidden.
- Permintaan yang bukan berstatus AWAITING_PREPARATION ditolak dengan ErrPrepNotPending.
- Status berubah menjadi APPROVED jika semua cabang persiapan yang dipilih telah selesai diisi.
- Event jejak disimpan dengan trace LV-027 untuk inventaris dan LV-028 untuk delegasi surel.

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Daftarkan route HTTP dan handler persiapan cuti pada REST API backend

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S5, S6

Menambahkan pendaftaran rute pada `Handler.Register`: `POST /api/v1/leave-requests/{id}/preparation` (memilih persiapan), `POST /api/v1/leave-requests/{id}/inventory-return` (pengembalian barang inventaris), dan `POST /api/v1/leave-requests/{id}/delegate-email` (alihkan surel kantor). Mengimplementasikan method handler `choosePreparation`, `returnInventory`, dan `delegateEmail` yang mem-parsing JSON body, memanggil service use case terkait dengan actor dari header `X-Actor-Id`, dan memetakan error domain (`ErrPrepChoiceRequired`, `ErrInventoryTooLong`, `ErrSelfDelegation`, `ErrPrepNotPending`) ke HTTP status 400 Bad Request / 409 Conflict pada tabel `failures`.

**Alasan:** Menyediakan endpoint RESTful bagi antarmuka pengguna untuk menjalankan langkah-langkah persiapan sesuai diagram alur LV-027 dan LV-028.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/preparation", h.choosePreparation)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/inventory-return", h.returnInventory)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate-email", h.delegateEmail)

type returnInventoryBody struct {
	Items string `json:"items"`
}

func (h Handler) returnInventory(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var body returnInventoryBody
	if !decode(w, r, &body) { return }
	res, err := h.Service.ReturnInventory(r.Context(), actor(r), id, body.Items)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/preparation mengembalikan 200 OK dengan data permohonan terkini.
- Endpoint POST /api/v1/leave-requests/{id}/inventory-return memvalidasi body items dan mengembalikan 200 OK.
- Endpoint POST /api/v1/leave-requests/{id}/delegate-email memvalidasi delegateeId dan mengembalikan 200 OK.
- Gagal jika actor bukan pemilik pengajuan atau status bukan AWAITING_PREPARATION sesuai error status code yang tepat.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S8. Perbarui TypeScript interface LeaveRequest dan fungsi API client untuk persiapan cuti

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S5, S6

Menambahkan atribut pada interface `LeaveRequest`: `needsInventory: boolean`, `needsEmailDelegation: boolean`, `returnedInventory?: string`, `emailDelegateeId?: string`, serta memperbarui union type `LeaveRequestStatus` dengan `'AWAITING_PREPARATION'`. Menambahkan fungsi pemanggilan API: `choosePreparation(actorId: string, id: string, choices: { needsInventory: boolean; needsEmailDelegation: boolean }): Promise<LeaveRequest>`, `returnInventory(actorId: string, id: string, items: string): Promise<LeaveRequest>`, dan `delegateEmail(actorId: string, id: string, delegateeId: string): Promise<LeaveRequest>`.

**Alasan:** Menyediakan kontrak tipe data dan fungsi pemanggil API di sisi frontend untuk integrasi UI persiapan cuti.

```tsx
export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "AWAITING_PREPARATION" | "APPROVED" | "REJECTED";
  reviewerId?: string;
  reviewNote?: string;
  needsInventory: boolean;
  needsEmailDelegation: boolean;
  returnedInventory?: string;
  emailDelegateeId?: string;
}

export function returnInventory(actorId: string, id: string, items: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/inventory-return`, actorId, {
    method: "POST",
    body: JSON.stringify({ items }),
  });
}

export function delegateEmail(actorId: string, id: string, delegateeId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/delegate-email`, actorId, {
    method: "POST",
    body: JSON.stringify({ delegateeId }),
  });
}
```

**Kriteria penerimaan:**

- Type definition LeaveRequest menyertakan status AWAITING_PREPARATION dan field persiapan.
- Fungsi choosePreparation, returnInventory, dan delegateEmail mengirimkan payload JSON sesuai format endpoint backend.
- Permintaan menyertakan header actorId sesuai format utilitas `api<T>`.

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S9. Integrasikan komponen persiapan cuti (LeavePrepForm, InventoryReturnForm, DelegateEmailForm) pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S7, S8

Memodifikasi LeaveWorkspace agar saat pemohon melihat permintaannya yang berstatus 'AWAITING_PREPARATION', sistem menampilkan seksi tugas persiapan cuti. Jika pemohon belum menentukan pilihan persiapan (`!req.needsInventory && !req.needsEmailDelegation`), tampilkan `LeavePrepForm`. Jika pilihan persiapan sudah dibuat, tampilkan formulir persiapan terkait yang belum diselesaikan (`InventoryReturnForm` jika `req.needsInventory && !req.returnedInventory`, dan `DelegateEmailForm` jika `req.needsEmailDelegation && !req.emailDelegateeId`). Sambungkan event callback reload setelah penyimpanan berhasil.

**Alasan:** Sesuai alur setelah keputusan disetujui untuk cuti >= 5 hari: pemohon harus memilih persiapan yang dibutuhkan dan menyelesaikan tiap tugas yang dipilih sebelum cuti berstatus disetujui penuh.

```tsx
import { LeavePrepForm } from "./leave-prep-form";
import { InventoryReturnForm } from "./inventory-return-form";
import { DelegateEmailForm } from "./delegate-email-form";

// Di dalam komponen LeaveWorkspace saat me-render tampilan untuk aktor karyawan:
const myAwaitingPrep = requests.filter(
  (r) => r.employeeId === actorId && r.status === "AWAITING_PREPARATION"
);

// Pada JSX render:
{myAwaitingPrep.length > 0 && (
  <section className="leave-card leave-prep-section" aria-label="Tugas Persiapan Cuti">
    <h2>Tugas Persiapan Cuti</h2>
    {myAwaitingPrep.map((req) => (
      <div key={req.id} className="leave-prep-item">
        {!req.needsInventory && !req.needsEmailDelegation ? (
          <LeavePrepForm actorId={actorId} request={req} onUpdated={reload} />
        ) : (
          <div className="leave-prep-tasks-grid">
            {req.needsInventory && !req.returnedInventory && (
              <InventoryReturnForm actorId={actorId} request={req} onUpdated={reload} />
            )}
            {req.needsEmailDelegation && !req.emailDelegateeId && (
              <DelegateEmailForm actorId={actorId} request={req} employees={employees} onUpdated={reload} />
            )}
          </div>
        )}
      </div>
    ))}
  </section>
)}
```

**Kriteria penerimaan:**

- Seksi 'Tugas Persiapan Cuti' hanya muncul bila ada pengajuan pemohon berstatus AWAITING_PREPARATION.
- LeavePrepForm ditampilkan bila needsInventory dan needsEmailDelegation masih false.
- InventoryReturnForm ditampilkan jika needsInventory bernilai true dan returnedInventory belum diisi.
- DelegateEmailForm ditampilkan jika needsEmailDelegation bernilai true dan emailDelegateeId belum diisi.
- Memanggil reload() ketika submit salah satu form persiapan berhasil.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S10. Buat komponen LeavePrepForm untuk memilih opsi persiapan cuti

**CREATE** `frontend/features/leave/leave-prep-form.tsx` · `LeavePrepForm` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S7, S8

Membuat komponen form React baru LeavePrepForm yang memungkinkan karyawan memilih opsi persiapan yang akan dilakukan ('ada_inventaris' melalui checkbox inventaris dan/atau 'perlu_alih_surel' melalui checkbox delegasi surel). Memvalidasi di sisi klien bahwa minimal satu opsi wajib dicentang sebelum form disubmit, kemudian memanggil fungsi API `choosePreparation(actorId, request.id, { needsInventory, needsEmailDelegation })` dan memicu callback `onUpdated`.

**Alasan:** Sesuai aturan diagram BPMN pada XOR-OR stack (C3/C4): 'Karyawan memilih persiapan yang perlu ia lakukan, paling sedikit satu.'

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { choosePreparation, type LeaveRequest, APIError } from "@/lib/api";

interface LeavePrepFormProps {
  actorId: string;
  request: LeaveRequest;
  onUpdated: (updated: LeaveRequest) => void;
}

export function LeavePrepForm({ actorId, request, onUpdated }: LeavePrepFormProps) {
  const [needsInventory, setNeedsInventory] = useState(request.needsInventory || false);
  const [needsEmail, setNeedsEmail] = useState(request.needsEmailDelegation || false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!needsInventory && !needsEmail) {
      setError("Pilih paling sedikit satu persiapan.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await choosePreparation(actorId, request.id, {
        needsInventory,
        needsEmailDelegation: needsEmail,
      });
      onUpdated(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan pilihan persiapan.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-prep-box" onSubmit={handleSubmit}>
      <h3>Pilih Persiapan Cuti ({request.days} hari)</h3>
      <p className="leave-muted">Cuti 5 hari atau lebih memerlukan persiapan sebelum keberangkatan.</p>
      <label className="leave-checkbox">
        <input
          type="checkbox"
          checked={needsInventory}
          onChange={(e) => setNeedsInventory(e.target.checked)}
        />
        Kembalikan barang inventaris kantor
      </label>
      <label className="leave-checkbox">
        <input
          type="checkbox"
          checked={needsEmail}
          onChange={(e) => setNeedsEmail(e.target.checked)}
        />
        Alihkan surel kantor
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={submitting}>
        {submitting ? "Menyimpan..." : "Lanjutkan Persiapan"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan pesan error 'Pilih paling sedikit satu persiapan.' bila disubmit tanpa memilih satupun checkbox.
- Memanggil choosePreparation dengan nilai boolean yang tepat saat minimal satu opsi dipilih.
- Memanggil callback onUpdated dengan objek LeaveRequest hasil respons API.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Perbarui pemetaan label status permintaan cuti untuk status penantian persiapan

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S7, S8

Menambahkan label status 'AWAITING_PREPARATION' ke dalam objek `STATUS_LABEL` di frontend/features/leave/status.ts dengan nilai teks 'Menunggu Persiapan'. Perubahan ini memastikan bahwa label status baru dapat ditampilkan secara konsisten pada komponen daftar pengajuan cuti dan panel ulasan untuk alur pengembalian barang inventaris (LV-027) dan pengalihan surel (LV-028).

**Alasan:** Sesuai perubahan skema dan use case, cuti 5 hari atau lebih yang disetujui berpindah ke status 'AWAITING_PREPARATION'. File status.ts memetakan status API ke label teks UI bahasa Indonesia.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_PREPARATION: "Menunggu Persiapan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL["AWAITING_PREPARATION"] bernilai "Menunggu Persiapan".
- Komponen yang menggunakan STATUS_LABEL tidak mengalami error kompilasi TypeScript.

**Bukti:**

- `frontend/features/leave/status.ts:1-9` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S12. Tampilkan informasi status dan catatan persiapan cuti pada LeaveList

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S7, S8

Memodifikasi kolom catatan/keterangan tabel dalam komponen LeaveList untuk merender informasi persiapan cuti yang telah dilakukan oleh pemohon: menampilkan teks barang inventaris yang dikembalikan jika `r.returnedInventory` terisi, dan teks penanda delegasi surel jika `r.emailDelegateeId` terisi, selain catatan ulasan atasan (`r.reviewNote`).

**Alasan:** Memenuhi checklist ui.status_label untuk aktivitas LV-027 dan LV-028 agar pemohon maupun atasan dapat melihat data status pengembalian inventaris dan pendelegasian surel kantor pada daftar permintaan cuti.

```tsx
<td className="leave-muted">
  {r.reviewNote ? <div>{r.reviewNote}</div> : null}
  {r.returnedInventory ? (
    <div className="leave-subtext">Inventaris: {r.returnedInventory}</div>
  ) : null}
  {r.emailDelegateeId ? (
    <div className="leave-subtext">Surel dialihkan</div>
  ) : null}
  {!r.reviewNote && !r.returnedInventory && !r.emailDelegateeId ? "—" : null}
</td>
```

**Kriteria penerimaan:**

- Jika returnedInventory memiliki isi, tampil teks 'Inventaris: <isi>' pada kolom catatan tabel.
- Jika emailDelegateeId memiliki isi, tampil teks 'Surel dialihkan' pada kolom catatan tabel.
- Badge status menampilkan label 'Menunggu Persiapan' dengan kelas gaya leave-status--awaiting_preparation ketika status bernilai AWAITING_PREPARATION.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S13. Buat komponen InventoryReturnForm untuk pencatatan inventaris yang dikembalikan

**CREATE** `frontend/features/leave/inventory-return-form.tsx` · `InventoryReturnForm` · disimpulkan · 100%

Bergantung pada: S7, S8

Membuat komponen form React baru InventoryReturnForm untuk karyawan pemohon. Komponen menyediakan input textarea untuk menuliskan barang inventaris yang dikembalikan, counter karakter/indikator batas maksimal 200 karakter, validasi wajib diisi, serta memanggil endpoint fungsi API `returnInventory(actorId, request.id, items)` dan callback `onUpdated` saat berhasil.

**Alasan:** Sesuai catatan diagram BPMN LV-027: 'Karyawan menulis barang yang dikembalikan, paling banyak 200 karakter.'

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { returnInventory, type LeaveRequest, APIError } from "@/lib/api";

interface InventoryReturnFormProps {
  actorId: string;
  request: LeaveRequest;
  onUpdated: (updated: LeaveRequest) => void;
}

export function InventoryReturnForm({ actorId, request, onUpdated }: InventoryReturnFormProps) {
  const [items, setItems] = useState(request.returnedInventory || "");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const trimmed = items.trim();
    if (!trimmed) {
      setError("Daftar barang inventaris wajib diisi.");
      return;
    }
    if (trimmed.length > 200) {
      setError("Deskripsi barang maksimal 200 karakter.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await returnInventory(actorId, request.id, trimmed);
      onUpdated(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan pengembalian inventaris.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-prep-task" onSubmit={handleSubmit}>
      <h3>Kembalikan Barang Inventaris</h3>
      <label htmlFor={`inv-${request.id}`}>
        Daftar barang yang dikembalikan (maksimal 200 karakter):
      </label>
      <textarea
        id={`inv-${request.id}`}
        rows={3}
        maxLength={200}
        value={items}
        onChange={(e) => setItems(e.target.value)}
        placeholder="Contoh: Laptop ThinkPad X1, Adaptor charger, Badge akses"
        required
      />
      <span className="leave-muted">{items.length}/200 karakter</span>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={submitting}>
        {submitting ? "Menyimpan..." : "Simpan Pengembalian Inventaris"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Textarea memiliki atribut maxLength={200} dan indikator panjang karakter.
- Menolak pengiriman jika teks kosong atau hanya berisi spasi dengan pesan 'Daftar barang inventaris wajib diisi.'.
- Memanggil returnInventory dengan id permintaan cuti dan teks barang yang sudah di-trim.
- Memanggil callback onUpdated dengan objek LeaveRequest hasil respons API.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S14. Buat komponen DelegateEmailForm untuk pengalihan surel kantor

**CREATE** `frontend/features/leave/delegate-email-form.tsx` · `DelegateEmailForm` · disimpulkan · 100%

Bergantung pada: S7, S8

Membuat komponen form React baru DelegateEmailForm bagi karyawan pemohon untuk memilih satu karyawan lain sebagai penerima delegasi surel. Komponen menerima daftar employees, menyaring agar pemohon (`request.employeeId`) tidak muncul dalam daftar pilihan, melakukan validasi pilihan karyawan, serta memanggil `delegateEmail(actorId, request.id, delegateeId)` dan callback `onUpdated` saat berhasil.

**Alasan:** Sesuai catatan diagram BPMN LV-028: 'Surel dialihkan ke satu karyawan lain, bukan pemohon.'

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { delegateEmail, type Employee, type LeaveRequest, APIError } from "@/lib/api";

interface DelegateEmailFormProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onUpdated: (updated: LeaveRequest) => void;
}

export function DelegateEmailForm({ actorId, request, employees, onUpdated }: DelegateEmailFormProps) {
  const [delegateeId, setDelegateeId] = useState(request.emailDelegateeId || "");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const eligibleEmployees = employees.filter((e) => e.id !== request.employeeId);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!delegateeId) {
      setError("Pilih karyawan penerima pengalihan surel.");
      return;
    }
    if (delegateeId === request.employeeId) {
      setError("Tidak dapat mengalihkan surel ke diri sendiri.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await delegateEmail(actorId, request.id, delegateeId);
      onUpdated(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan pengalihan surel.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-prep-task" onSubmit={handleSubmit}>
      <h3>Alihkan Surel Kantor</h3>
      <label htmlFor={`delegate-${request.id}`}>
        Pilih rekan kerja pengganti penerima surel:
      </label>
      <select
        id={`delegate-${request.id}`}
        value={delegateeId}
        onChange={(e) => setDelegateeId(e.target.value)}
        required
      >
        <option value="">-- Pilih Rekan Karyawan --</option>
        {eligibleEmployees.map((emp) => (
          <option key={emp.id} value={emp.id}>
            {emp.name} ({emp.role})
          </option>
        ))}
      </select>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={submitting}>
        {submitting ? "Menyimpan..." : "Simpan Pengalihan Surel"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Karyawan pemohon (request.employeeId) tidak muncul dalam daftar pilihan select.
- Menampilkan pesan error 'Pilih karyawan penerima pengalihan surel.' jika form disubmit tanpa memilih karyawan.
- Memanggil delegateEmail dengan delegateeId yang dipilih ketika formulir valid.
- Memanggil callback onUpdated dengan objek LeaveRequest hasil respons API.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Tambahkan aturan CSS untuk status badge AWAITING_PREPARATION dan form persiapan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S11, S12, S13, S14

Menambahkan aturan style CSS pada frontend/features/leave/leave.css untuk badge status `.leave-status--awaiting_preparation` dengan warna status pending token yang sudah ada (`--color-pending`, `--color-pending-bg`), serta tata letak untuk `.leave-prep-section`, `.leave-prep-tasks-grid`, `.leave-prep-task`, `.leave-prep-box`, `.leave-checkbox`, dan `.leave-subtext`.

**Alasan:** Menjaga konsistensi visual aplikasi sesuai token warna dan tata letak yang sudah ditentukan di globals.css dan leave.css untuk komponen-komponen persiapan cuti yang baru.

```css
.leave-status--awaiting_preparation {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-prep-section {
  margin-bottom: 24px;
  display: grid;
  gap: var(--space);
}

.leave-prep-tasks-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: var(--space);
}

.leave-prep-task, .leave-prep-box {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: var(--space);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.9375rem;
  cursor: pointer;
}

.leave-subtext {
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
  margin-top: 2px;
}
```

**Kriteria penerimaan:**

- Badge status dengan kelas leave-status--awaiting_preparation menampilkan warna teks dan latar belakang penantian yang sesuai.
- Tata letak grid responsif diaplikasikan pada kotak persiapan cuti.
- Komponen checkbox dan subtext teks tambahan dirender rapi sesuai variabel token global.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S16. Uji transisi persetujuan cuti untuk cabang < 5 hari dan >= 5 hari

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 100%

Bergantung pada: S5

Perbarui TestApproveRecordsTheDecision untuk menguji kedua percabangan keputusan setujui: ketika lama cuti kurang dari 5 hari (misal 3 hari) status langsung menjadi StatusApproved, sedangkan ketika lama cuti 5 hari atau lebih (misal 5 hari atau 6 hari) status berpindah ke StatusAwaitingPreparation.

**Alasan:** Sesuai keputusan diagram keputusan Cuti 5 hari atau lebih? (GW-LV-BERANGKAT), jika lama_cuti >= 5 kasus berpindah ke persiapan cuti (AWAITING_PREPARATION), sedangkan < 5 langsung disetujui (APPROVED).

```go
func TestApproveRecordsTheDecision(t *testing.T) {
	// pending has 3 days -> StatusApproved
	got, err := Decide(pending, budi, DecisionApprove, "", now)
	if err != nil || got.Status != StatusApproved {
		t.Fatalf("want StatusApproved for 3 days, got %v err=%v", got.Status, err)
	}

	// long leave (>= 5 days) -> StatusAwaitingPreparation
	longPending, _ := NewRequest(rina, day(17), day(21), "Cuti panjang", now) // 5 days inclusive
	gotLong, err := Decide(longPending, budi, DecisionApprove, "", now)
	if err != nil || gotLong.Status != StatusAwaitingPreparation {
		t.Fatalf("want StatusAwaitingPreparation for 5 days, got %v err=%v", gotLong.Status, err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil jika cuti 3 hari menghasilkan status StatusApproved
- Pengujian berhasil jika cuti 5 hari menghasilkan status StatusAwaitingPreparation
- Record request asal tidak termutasi

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)

#### S17. Uji domain helper ChoosePreparation untuk kombinasi cabang persiapan

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S9, S10

Tambahkan unit test domain TestPreparationBranches dan TestChoosePreparationCombinations yang menguji fungsi domain ChoosePreparation dan IsPreparationComplete: validasi gagal jika kedua pilihan false (ErrPrepChoiceRequired), berhasil memilih ada_inventaris saja, berhasil memilih perlu_alih_surel saja, atau keduanya.

**Alasan:** Sesuai aturan diagram pada gateway inklusif GW-LV-PERSIAPAN-SPLIT, karyawan memilih persiapan paling sedikit satu.

```go
func TestChoosePreparationCombinations(t *testing.T) {
	req := LeaveRequest{ID: "r1", EmployeeID: rina.ID, Status: StatusAwaitingPreparation}

	// Empty selection must fail
	_, err := ChoosePreparation(req, rina, false, false)
	if !errors.Is(err, ErrPrepChoiceRequired) {
		t.Fatalf("want ErrPrepChoiceRequired, got %v", err)
	}

	// Valid single and multi-choices
	c1, err := ChoosePreparation(req, rina, true, false)
	if err != nil || !c1.NeedsInventory || c1.NeedsEmailDelegation {
		t.Fatalf("unexpected c1: %+v", c1)
	}
	c2, err := ChoosePreparation(req, rina, true, true)
	if err != nil || !c2.NeedsInventory || !c2.NeedsEmailDelegation {
		t.Fatalf("unexpected c2: %+v", c2)
	}
}
```

**Kriteria penerimaan:**

- Memanggil ChoosePreparation dengan false, false menghasilkan ErrPrepChoiceRequired
- Memanggil dengan salah satu atau kedua bernilai true mengembalikan LeaveRequest dengan flag yang sesuai

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S18. Buat unit test komponen LeavePrepForm

**CREATE** `frontend/features/leave/leave-prep-form.test.tsx` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S10

Buat pengujian komponen antarmuka LeavePrepForm menggunakan React Testing Library dan Vitest untuk memastikan bahwa jika form dikirim tanpa memilih opsi persiapan akan menampilkan pesan error validasi 'Pilih paling sedikit satu persiapan.', dan jika minimal satu opsi dipilih, fungsi choosePreparation terpanggil dengan payload yang sesuai.

**Alasan:** Memenuhi checklist pengujian UI komponen persiapan cuti panjang.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeavePrepForm } from "./leave-prep-form";

afterEach(() => vi.restoreAllMocks());

describe("LeavePrepForm", () => {
  const baseReq = { id: "r1", employeeId: "e-rina", days: 5, status: "AWAITING_PREPARATION", needsInventory: false, needsEmailDelegation: false } as api.LeaveRequest;

  it("validates at least one option selected", async () => {
    const spy = vi.spyOn(api, "choosePreparation");
    render(<LeavePrepForm actorId="e-rina" request={baseReq} onUpdated={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: /simpan pilihan persiapan/i }));
    expect(screen.getByText("Pilih paling sedikit satu persiapan.")).toBeInTheDocument();
    expect(spy).not.toHaveBeenCalled();
  });

  it("submits when at least one option is checked", async () => {
    const updated = { ...baseReq, needsInventory: true };
    const spy = vi.spyOn(api, "choosePreparation").mockResolvedValue(updated);
    const onUpdated = vi.fn();
    render(<LeavePrepForm actorId="e-rina" request={baseReq} onUpdated={onUpdated} />);
    await userEvent.click(screen.getByLabelText(/Kembalikan barang inventaris/i));
    await userEvent.click(screen.getByRole("button", { name: /simpan pilihan persiapan/i }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { needsInventory: true, needsEmailDelegation: false });
    expect(onUpdated).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Menampilkan pesan error saat submit dengan kedua checkbox tidak dicentang
- Memanggil api.choosePreparation dengan data yang valid saat checkbox dipilih

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S19. Perbarui TestSubmitThenApprove pada HTTP handler test

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S10

Perbarui pengujian TestSubmitThenApprove untuk membedakan antara pengajuan cuti < 5 hari (menghasilkan status APPROVED langsung) dan menambahkan kasus pengajuan >= 5 hari yang menghasilkan status AWAITING_PREPARATION.

**Alasan:** Handler test yang ada berasumsi persetujuan selalu menghasilkan status APPROVED. Dengan adanya gateway cuti 5 hari, pengujian alur persetujuan harus disesuaikan.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// 3 days leave (valid default is 2026-11-17 to 2026-11-19: 3 days)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated { t.Fatalf("submit: %d %v", code, body) }
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve short: %d %v", code, body)
	}

	// 5 days leave
	longPayload := `{"startDate":"2026-11-17","endDate":"2026-11-21","reason":"Cuti panjang"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests", "e-rina", longPayload)
	idLong := body["data"].(map[string]any)["id"].(string)
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+idLong+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "AWAITING_PREPARATION" {
		t.Fatalf("approve long: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Persetujuan cuti berdurasi 3 hari menghasilkan status APPROVED
- Persetujuan cuti berdurasi 5 hari menghasilkan status AWAITING_PREPARATION

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S20. Perbarui TestCreateDecideAndTrace pada PostgreSQL store test

**MODIFY** `backend/internal/leave/adapter/postgres/store_test.go` · `TestCreateDecideAndTrace` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-BERANGKAT → GW-LV-PERSIAPAN-SPLIT

Bergantung pada: S10

Perbarui TestCreateDecideAndTrace untuk memverifikasi penyimpanan pengembalian inventaris dan pendelegasian surel dengan event jejak LV-027 dan LV-028 pada database Postgres nyata.

**Alasan:** Menyesuaikan pengujian integrasi database dengan penambahan fungsionalitas persiapan cuti dan trace terkait.

```go
func TestCreateDecideAndTrace(t *testing.T) {
	// ... [existing assertions for submit, approve, and reject] ...
	err := store.SaveInventoryReturn(ctx, created.ID, "e-rina", "Laptop, badge", "", "LV-027")
	if err != nil {
		t.Fatalf("save inventory return: %v", err)
	}
	err = store.SaveEmailDelegation(ctx, created.ID, "e-rina", "e-dimas", string(domain.StatusApproved), "LV-028")
	if err != nil {
		t.Fatalf("save email delegation: %v", err)
	}
	updated, _ := store.Request(ctx, created.ID)
	if updated.ReturnedInventory != "Laptop, badge" || updated.EmailDelegateeID != "e-dimas" || updated.Status != domain.StatusApproved {
		t.Fatalf("unexpected state: %+v", updated)
	}
}
```

**Kriteria penerimaan:**

- SaveInventoryReturn berhasil menyimpan teks barang inventaris
- SaveEmailDelegation berhasil menyimpan ID delegasi rekan kerja dan memperbarui status
- Mencegah delegasi surel ke pemohon sendiri

**Bukti:**

- `backend/internal/leave/adapter/postgres/store_test.go:38-77` (baseline)

#### S21. Tambahkan unit test TestReturnInventory pada service test

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S15

Tambahkan pengujian unit usecase Service.ReturnInventory untuk menguji validasi panjang karakter barang <= 200 karakter, penolakan jika melebihi 200 karakter (ErrInventoryTooLong), verifikasi bahwa hanya pemohon yang dapat mengembalikan barang (ErrForbidden bila bukan pemohon), serta pencatatan log trace LV-027.

**Alasan:** Sesuai catatan diagram pada task Kembalikan barang inventaris (LV-027): Karyawan menulis barang yang dikembalikan, paling banyak 200 karakter.

```go
func TestReturnInventory(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_ = store.UpdateStatus(context.Background(), created.ID, domain.StatusAwaitingPreparation)

	// Reject when not the owner
	_, err := svc.ReturnInventory(context.Background(), "e-dimas", created.ID, "Laptop")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Reject when > 200 chars
	longText := strings.Repeat("a", 201)
	_, err = svc.ReturnInventory(context.Background(), "e-rina", created.ID, longText)
	if !errors.Is(err, domain.ErrInventoryTooLong) {
		t.Fatalf("want ErrInventoryTooLong, got %v", err)
	}

	// Success
	got, err := svc.ReturnInventory(context.Background(), "e-rina", created.ID, "Laptop Dell XPS, badge akses")
	if err != nil || got.ReturnedInventory != "Laptop Dell XPS, badge akses" {
		t.Fatalf("unexpected result: %+v err=%v", got, err)
	}
}
```

**Kriteria penerimaan:**

- Mengembalikan ErrForbidden jika aktor bukan pemohon pengajuan cuti
- Mengembalikan ErrInventoryTooLong jika panjang deskripsi barang melebihi 200 karakter
- Berhasil menyimpan teks barang jika <= 200 karakter dan mencatat trace LV-027

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)

#### S22. Tambahkan endpoint test untuk pengembalian barang inventaris

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S15

Tambahkan pengujian HTTP handler POST /api/v1/leave-requests/{id}/inventory-return untuk memverifikasi respons HTTP 200 OK saat input valid dan HTTP 400 Bad Request saat deskripsi barang melebihi 200 karakter.

**Alasan:** Menguji kontrak API HTTP endpoint inventaris yang baru ditambahkan.

```go
func TestReturnInventoryEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	_ = store.UpdateStatus(context.Background(), id, domain.StatusAwaitingPreparation)

	// Too long (>200)
	tooLongPayload := fmt.Sprintf(`{"items":"%s"}`, strings.Repeat("x", 201))
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/inventory-return", "e-rina", tooLongPayload)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400 for too long, got %d", code)
	}

	// Valid
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/inventory-return", "e-rina", `{"items":"Laptop & Charger"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint merespons 400 Bad Request jika input melebihi 200 karakter
- Endpoint merespons 200 OK jika input valid

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S23. Buat unit test komponen InventoryReturnForm

**CREATE** `frontend/features/leave/inventory-return-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S15

Buat pengujian komponen InventoryReturnForm dengan React Testing Library untuk memastikan textarea memiliki batasan karakter 200, menolak submit jika kosong atau lebih dari 200 karakter, dan memanggil api.returnInventory ketika formulir diisi secara valid.

**Alasan:** Memenuhi checklist test.ui untuk user task Kembalikan barang inventaris.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { InventoryReturnForm } from "./inventory-return-form";

afterEach(() => vi.restoreAllMocks());

describe("InventoryReturnForm", () => {
  const baseReq = { id: "r1", employeeId: "e-rina", status: "AWAITING_PREPARATION" } as api.LeaveRequest;

  it("validates required items input", async () => {
    const spy = vi.spyOn(api, "returnInventory");
    render(<InventoryReturnForm actorId="e-rina" request={baseReq} onUpdated={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: /simpan pengembalian inventaris/i }));
    expect(screen.getByText("Daftar barang inventaris wajib diisi.")).toBeInTheDocument();
    expect(spy).not.toHaveBeenCalled();
  });

  it("submits items and triggers onUpdated", async () => {
    const updated = { ...baseReq, returnedInventory: "Laptop Thinkpad" };
    const spy = vi.spyOn(api, "returnInventory").mockResolvedValue(updated);
    const onUpdated = vi.fn();
    render(<InventoryReturnForm actorId="e-rina" request={baseReq} onUpdated={onUpdated} />);
    await userEvent.type(screen.getByRole("textbox"), "Laptop Thinkpad");
    await userEvent.click(screen.getByRole("button", { name: /simpan pengembalian inventaris/i }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "Laptop Thinkpad");
    expect(onUpdated).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Pesan error tampil jika pengguna mengosongkan input deskripsi barang
- Pemanggilan api.returnInventory berhasil saat input diisi dengan benar

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S24. Tambahkan unit test TestDelegateEmail pada service test

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S15

Tambahkan pengujian use case Service.DelegateEmail untuk memverifikasi penolakan delegasi surel jika target delegasi adalah diri pemohon sendiri (ErrSelfDelegation), penolakan jika aktor bukan pemohon (ErrForbidden), dan keberhasilan delegasi ke karyawan lain yang mencatat trace event LV-028.

**Alasan:** Sesuai catatan diagram pada task Alihkan surel kantor: Surel dialihkan ke satu karyawan lain, bukan pemohon.

```go
func TestDelegateEmail(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_ = store.UpdateStatus(context.Background(), created.ID, domain.StatusAwaitingPreparation)

	// Rejects delegating to oneself
	_, err := svc.DelegateEmail(context.Background(), "e-rina", created.ID, "e-rina")
	if !errors.Is(err, domain.ErrSelfDelegation) {
		t.Fatalf("want ErrSelfDelegation, got %v", err)
	}

	// Success delegating to another employee
	got, err := svc.DelegateEmail(context.Background(), "e-rina", created.ID, "e-dimas")
	if err != nil || got.EmailDelegateeID != "e-dimas" {
		t.Fatalf("unexpected delegation: %+v err=%v", got, err)
	}
}
```

**Kriteria penerimaan:**

- Mengembalikan ErrSelfDelegation saat delegateeID sama dengan employeeID pemohon
- Berhasil menyimpan emailDelegateeID jika didelegasikan ke rekan kerja lain

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)

#### S25. Tambahkan HTTP handler test untuk delegasi surel kantor

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S15

Tambahkan pengujian endpoint POST /api/v1/leave-requests/{id}/delegate-email pada handler_test.go untuk memastikan endpoint mengembalikan HTTP 400 Bad Request jika mencoba mendelegasikan surel ke diri sendiri dan HTTP 200 OK jika delegasi ke rekan kerja berhasil.

**Alasan:** Memastikan kontrak API endpoint HTTP delegasi surel teruji dengan benar.

```go
func TestDelegateEmailHandler(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	_ = store.UpdateStatus(context.Background(), id, domain.StatusAwaitingPreparation)

	// Self delegation -> 400 Bad Request
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate-email", "e-rina", `{"delegateeId":"e-rina"}`)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400 for self delegation, got %d", code)
	}

	// Valid delegation -> 200 OK
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate-email", "e-rina", `{"delegateeId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Merespons HTTP 400 ketika body berisi ID pemohon sendiri
- Merespons HTTP 200 ketika delegasi dialihkan ke karyawan lain

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S26. Buat unit test komponen DelegateEmailForm

**CREATE** `frontend/features/leave/delegate-email-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S15

Buat pengujian komponen DelegateEmailForm menggunakan React Testing Library untuk memastikan bahwa pemohon tidak dapat memilih dirinya sendiri dalam daftar pilihan, validasi mencegah submit jika belum ada karyawan yang dipilih, dan memanggil api.delegateEmail saat pilihan valid dikirimkan.

**Alasan:** Memenuhi checklist test.ui untuk user task Alihkan surel kantor.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { DelegateEmailForm } from "./delegate-email-form";

afterEach(() => vi.restoreAllMocks());

describe("DelegateEmailForm", () => {
  const baseReq = { id: "r1", employeeId: "e-rina", status: "AWAITING_PREPARATION" } as api.LeaveRequest;
  const employees = [
    { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
    { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  ] as api.Employee[];

  it("excludes self from options list and validates selection", async () => {
    const spy = vi.spyOn(api, "delegateEmail");
    render(<DelegateEmailForm actorId="e-rina" request={baseReq} employees={employees} onUpdated={vi.fn()} />);
    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /simpan pengalihan surel/i }));
    expect(screen.getByText("Pilih karyawan penerima pengalihan surel.")).toBeInTheDocument();
    expect(spy).not.toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Nama pemohon tidak muncul dalam daftar pilihan karyawan penerima
- Pesan error tampil jika mencoba submit tanpa memilih karyawan pengganti
- api.delegateEmail dipanggil dengan argumen yang benar ketika opsi yang valid dipilih

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `ui.decision`: tidak berlaku (Pilihan cabang 'Cuti 5 hari atau lebih?' dievaluasi otomatis oleh sistem berdasarkan tanggal/lama cuti yang tersimpan, bukan dipilih manual oleh pengguna di antarmuka.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `api.decision`: tidak berlaku (Keputusan 'Cuti 5 hari atau lebih?' tidak dikirim melalui request API oleh pengguna melainkan dihitung oleh backend dari field data cuti yang sudah ada.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `test.branches`: ditangani (S16)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Cuti 5 hari atau lebih?' dievaluasi otomatis oleh sistem berdasarkan data pengajuan (lama_cuti / req.Days), bukan pilihan input manual oleh pengguna di antarmuka.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint atau payload API baru untuk keputusan ini karena penentuan cabang dilakukan secara otomatis oleh sistem dari data lama cuti yang sudah tersimpan.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.branches`: ditangani (S16)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `state.guard`: ditangani (S5)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `api.decision`: ditangani (S7)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `test.branches`: ditangani (S17)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.record_chosen`: ditangani (S1, S5)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.sync_chosen`: ditangani (S1, S5)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.choose`: ditangani (S5, S6)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.after_block`: ditangani (S5, S6)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.choice`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `ui.choice`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.combinations`: ditangani (S17, S18)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.ui`: ditangani (S18)
- `STACK_FORMED:tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.existing`: ditangani (S19, S20)
- `ACTIVITY_ADDED:LV-027` `ui.screen`: ditangani (S9, S13)
- `ACTIVITY_ADDED:LV-027` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-027` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-027` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-027` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-027` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-027` `state.transition`: ditangani (S3, S5)
- `ACTIVITY_ADDED:LV-027` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-027` `ui.status_label`: ditangani (S11, S12)
- `ACTIVITY_ADDED:LV-027` `test.flow`: ditangani (S21, S22)
- `ACTIVITY_ADDED:LV-027` `test.ui`: ditangani (S23)
- `ACTIVITY_ADDED:LV-028` `ui.screen`: ditangani (S9, S14)
- `ACTIVITY_ADDED:LV-028` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-028` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-028` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-028` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-028` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-028` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-028` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-028` `ui.status_label`: ditangani (S11, S12)
- `ACTIVITY_ADDED:LV-028` `test.flow`: ditangani (S24, S25)
- `ACTIVITY_ADDED:LV-028` `test.ui`: ditangani (S26)

## Asumsi

- Untuk cuti dengan durasi kurang dari 5 hari ('Tidak'), status pengajuan langsung disetujui (APPROVED) dan karyawan langsung dapat melihat keputusan cuti tanpa langkah persiapan inventaris atau pengalihan surel.
- Perhitungan lama_cuti sudah disimpan pada field Days saat pengajuan cuti dibuat dengan memperhitungkan kedua ujung tanggal.
- Karyawan menentukan pilihan persiapan (ada_inventaris, perlu_alih_surel) setelah cuti disetujui atau saat pengajuan telah diverifikasi memenuhi durasi >= 5 hari.
- Pemilihan cabang persiapan (ada_inventaris dan/atau perlu_alih_surel) dilakukan oleh pemohon cuti segera setelah cuti dengan durasi 5 hari atau lebih disetujui.
- Jika cuti kurang dari 5 hari, proses melewati blok persiapan dan langsung menuju status selesai/lihat keputusan.
- Pengembalian barang inventaris dicatat sebagai atribut/kolom pada entitas permintaan cuti yang bersangkutan serta log event dengan trace 'LV-027'.
- Komponen form hanya aktif untuk pengajuan cuti berdurasi 5 hari atau lebih yang telah disetujui dan belum menyelesaikan tahap inventaris.
- Daftar karyawan yang dapat dipilih untuk pengalihan surel kantor diambil dari endpoint GET /api/v1/employees yang sudah ada.
- Tugas pengalihan surel ini hanya dapat dijalankan oleh karyawan pemilik permohonan cuti yang bersangkutan.

## Risiko

- Kapan pilihan persiapan (ada_inventaris, perlu_alih_surel) pertama kali ditentukan oleh karyawan? Apakah diisi saat pengajuan awal atau saat status AWAITING_PREPARATION setelah atasan menyetujui?
- Apakah tugas pengembalian inventaris dan delegasi surel dapat diselesaikan secara parsial dalam urutan bebas jika karyawan memilih kedua cabang tersebut?
- Bagaimana urutan pengerjaan jika karyawan memilih kedua cabang persiapan (inventaris dan pengalihan surel): apakah dapat dilakukan secara bersamaan tanpa urutan tertentu sebelum status APPROVED tercapai?
- Apakah karyawan dapat mengubah pilihan persiapan jika opsi yang dipilih sebelumnya keliru saat permohonan berstatus AWAITING_PREPARATION?
- Apakah batas maksimal 200 karakter untuk pengembalian barang inventaris dihitung berdasarkan jumlah karakter unicode/rune atau bytes? Implementasi form menggunakan batas 200 karakter string.
- Bila karyawan tidak lagi memiliki rekan kerja lain yang aktif dalam daftar karyawan untuk dipilih sebagai delegasi surel, bagaimana alur fallback pada antarmuka?
- Jika kedua tugas persiapan dipilih, urutan penyelesaian tugas oleh karyawan (inventaris dulu atau surel dulu) fleksibel dan berstatus APPROVED hanya setelah kedua persiapan lengkap. Diperlukan pengujian menyeluruh pada use case saat satu tugas selesai mendahului tugas lainnya.
- Apakah karyawan pemohon yang sedang cuti dapat mengubah kembali delegasi surel atau daftar inventaris setelah form persiapan pertama kali disubmit, atau perubahan terkunci permanen sampai masa cuti berakhir?
- Jika kedua opsi persiapan dipilih, pastikan status akhir 'StatusApproved' hanya diterapkan secara atomik saat tugas persiapan terakhir selesai untuk menghindari race condition.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveInventoryReturn`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveEmailDelegation`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::choosePreparation`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestPreparationBranches`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestReturnInventory`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestReturnInventoryEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestDelegateEmail`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestDelegateEmailHandler`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 158919 tokens · 200 s
