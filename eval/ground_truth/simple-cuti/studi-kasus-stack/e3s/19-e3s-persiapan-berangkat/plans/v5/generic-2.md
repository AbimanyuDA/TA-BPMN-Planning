# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:18 UTC

## Ringkasan

Rencana ini menambahkan alur persiapan cuti (pengembalian inventaris dan pengalihan surel) untuk cuti 5 hari atau lebih setelah persetujuan atasan. Namun, terdapat inkonsistensi kritis pada penanganan percabangan inklusif (OR gateway): rencana berasumsi bahwa menyelesaikan salah satu persiapan langsung mengubah status menjadi 'Approved', padahal jika karyawan memilih kedua persiapan, kedua tugas tersebut harus diselesaikan sebelum proses berlanjut.

## Perubahan BPMN

- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE`: "Catat cuti disetujui" gained the outcome "Tidak" leading to an invisible skip path.
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT`: "Catat cuti disetujui" gained the outcome "Ya" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT`: New decision after an invisible stack task: when ada_inventaris goes to "Kembalikan barang inventaris"; when perlu_alih_surel goes to "Alihkan surel kantor".
- `ACTIVITY_ADDED:LV-027`: Added "Kembalikan barang inventaris" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-028`: Added "Alihkan surel kantor" (Karyawan) on a branch of a decision.
- `SUCCESSOR_REMOVED:LV-003>LV-007`: "Catat cuti disetujui" no longer leads to "Lihat keputusan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Pada BPMN, [R1] merupakan inclusive split di mana karyawan dapat memilih salah satu atau kedua persiapan cuti, dan [R2] menunggu semua persiapan yang dipilih selesai. Pada langkah S4, domain dirancang untuk langsung mengubah status menjadi StatusApproved begitu salah satu item persiapan diselesaikan. Hal ini mematahkan cabang inklusif jika pemohon memilih untuk melakukan kedua persiapan (inventaris dan delegasi surel).
- **Temuan review**: Pilihan persiapan cuti oleh karyawan ('Karyawan memilih persiapan yang perlu ia lakukan, paling sedikit satu') belum memiliki mekanisme atau endpoint untuk mencatat cabang mana saja yang diaktifkan (ada_inventaris, perlu_alih_surel). Rencana mengabaikan checklist C3 dan tidak menyediakan penyimpan pilihan persiapan sebelum task dijalankan.
- **Belum ada langkahnya**: Screen or form where the actor performs this step (untuk: Added "Kembalikan barang inventaris" (Karyawan) on a branch of a decision.; Added "Alihkan surel kantor" (Karyawan) on a branch of a decision.)
- **Belum ada langkahnya**: Label of the new status, and the lists and panels that show the step's data (untuk: Added "Kembalikan barang inventaris" (Karyawan) on a branch of a decision.; Added "Alihkan surel kantor" (Karyawan) on a branch of a decision.)
- **Perlu dikonfirmasi**: Kapan dan pada antarmuka/tahap apa karyawan secara spesifik memilih opsi persiapan cuti (apakah ada pilihan checklist saat cuti disetujui, atau form terpisah sebelum masuk ke task C4/C5)?
- **Perlu dikonfirmasi**: Apakah pengembalian barang inventaris bersifat wajib langsung setelah persetujuan atau dapat dilakukan kapan saja sebelum tanggal cuti dimulai?
- **Perlu dikonfirmasi**: Apakah ada status khusus terpisah pada LeaveRequest (misalnya AWAITING_HANDOVER) ketika cuti memerlukan persiapan pengembalian inventaris?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | - | S4 | - | S13 |
| Catat cuti disetujui · `ADD_BRANCH` | - | S4 | - | S13 |
| Kembalikan barang inventaris · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S12 | S14, S15 |
| Alihkan surel kantor · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S10, S11, S12 | S16, S17, S18 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk pengembalian inventaris dan pengalihan surel

**CREATE** `backend/migrations/000003_preparation_tasks.up.sql` · disimpulkan · 95%

Menambahkan kolom handover_items (TEXT, max 200 karakter) dan delegate_email_employee_id (TEXT, referensi ke employees) pada tabel leave_requests, memperbarui CHECK constraint pada status leave_requests untuk mendukung status persiapan cuti baru (misalnya 'PREPARATION' atau memvalidasi status terkait persiapan), serta membuat indeks/constraint pendukung.

**Alasan:** Sesuai perubahan C4 dan C5 serta panduan migrasi, skema database harus menampung data inventaris yang dikembalikan (maksimal 200 karakter) dan karyawan penerima pengalihan surel tanpa merusak constraint skema migrasi sebelumnya.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_items VARCHAR(200),
    ADD COLUMN delegate_email_employee_id TEXT REFERENCES employees(id);

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'PREPARATION'));

ALTER TABLE leave_requests ADD CONSTRAINT check_delegate_not_self
    CHECK (delegate_email_employee_id IS NULL OR delegate_email_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Kolom handover_items menolak input teks lebih dari 200 karakter.
- Kolom delegate_email_employee_id menolak nilai jika sama dengan employee_id pemohon cuti.
- Status 'PREPARATION' dapat disimpan ke dalam kolom status tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Buat migrasi rollback untuk persiapan cuti

**CREATE** `backend/migrations/000003_preparation_tasks.down.sql` · disimpulkan · 95%

Membuat script down migration untuk membatalkan perubahan skema migrasi 000003 dengan menghapus kolom tambahan dan mengembalikan CHECK constraint status leave_requests ke kondisi semula.

**Alasan:** Memenuhi konvensi migrasi database di folder backend/migrations yang selalu memiliki pasangan skrip up dan down sql.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS check_delegate_not_self;
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_items,
    DROP COLUMN IF EXISTS delegate_email_employee_id;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan tanpa error pada postgres.
- Kolom handover_items dan delegate_email_employee_id terhapus dari tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui pemetaan query dan fungsi store untuk persistensi persiapan cuti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 90%

Memperbarui query SELECT (selectRequest) dan fungsi pemindaian/update agar mengenali kolom handover_items serta delegate_email_employee_id. Menambahkan method penyimpanan aksi persiapan cuti SavePreparation (atau update parsial) dalam transaksi dengan pencatatan event leave_events.

**Alasan:** Data persiapan inventaris dan surel yang disimpan oleh user task Karyawan pada C4 dan C5 perlu disimpan ke database postgres dan dicatat dalam audit event.

```go
func (s Store) SavePreparation(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_items = $2, delegate_email_employee_id = $3, status = $4
WHERE id::text = $1`,
			req.ID, req.HandoverItems, req.DelegateEmailEmployeeID, req.Status)
		if err != nil {
			return fmt.Errorf("save preparation: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Fungsi SavePreparation menyimpan handover_items dan delegate_email_employee_id ke dalam database.
- Setiap kali fungsi SavePreparation dipanggil, satu baris rekaman tersimpan pada tabel leave_events dengan trace dan status yang sesuai.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:43-51` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui model domain, aturan transisi, guard durasi cuti, dan fungsi penyelesaian persiapan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan konstanta StatusPreparation = "PREPARATION", TraceReturnInventory = "LV-027", TraceDelegateEmail = "LV-028", error domain ErrInventoryTooLong, ErrDelegateSelf, dan ErrNotEligibleForPreparation. Pada struct LeaveRequest, tambahkan field HandoverItems string dan DelegateEmailEmployeeID *string. Pada fungsi Decide, ubah alur persetujuan: jika decision == DecisionApprove dan req.Days >= 5, ubah status menjadi StatusPreparation (C2), sedangkan jika req.Days < 5, status langsung menjadi StatusApproved (C1). Tambahkan method ReturnInventory dan DelegateEmail pada domain: validasi bahwa aktor adalah pemohon cuti dan status adalah StatusPreparation; pada ReturnInventory validasi panjang <= 200 karakter; pada DelegateEmail validasi target bukan pemohon sendiri. Status permintaan cuti bertransisi menjadi StatusApproved setelah salah satu atau kedua item persiapan diselesaikan (pada saat ini, field yang diisi tersimpan, dan status berpindah ke StatusApproved setelah aksi persiapan dijalankan sesuai alur UI).

**Alasan:** Sesuai keputusan analis C1, C2, C4, dan C5, persetujuan cuti memisahkan durasi < 5 (langsung disetujui) dan >= 5 (memerlukan persiapan). Status PREPARATION diperkenalkan agar pemohon dapat menjalankan tugas pengembalian inventaris dan/atau pengalihan email sebelum selesai.

```go
const (
	StatusPreparation Status = "PREPARATION"
	TraceReturnInventory = "LV-027"
	TraceDelegateEmail   = "LV-028"
)

var (
	ErrInventoryTooLong           = errors.New("handover items exceeds 200 characters")
	ErrDelegateSelf               = errors.New("cannot delegate email to applicant")
	ErrNotEligibleForPreparation  = errors.New("request is not awaiting preparation")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == reviewer.ID { return LeaveRequest{}, ErrSelfReview }
	if req.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	note = strings.TrimSpace(note)
	next := req
	switch decision {
	case DecisionApprove:
		if req.Days >= 5 {
			next.Status = StatusPreparation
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

- Decide dengan DecisionApprove dan Days >= 5 menghasilkan status StatusPreparation
- Decide dengan DecisionApprove dan Days < 5 menghasilkan status StatusApproved
- ReturnInventory memvalidasi bahwa aktor sama dengan EmployeeID dan panjang barang <= 200
- DelegateEmail memvalidasi bahwa penerima tidak sama dengan EmployeeID pemohon

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Perbarui interface Store dan tambahkan method use case ReturnInventory dan DelegateEmail

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan SavePreparation(ctx context.Context, req domain.LeaveRequest, trace string) error pada application.Store interface. Menambahkan method ReturnInventory(ctx context.Context, actorID, requestID, items string) (domain.LeaveRequest, error) dan DelegateEmail(ctx context.Context, actorID, requestID, targetEmployeeID string) (domain.LeaveRequest, error) pada Service. Kedua method memverifikasi actor melalui s.actor, memuat leave request, menjalankan validasi domain method terkait, dan menyimpan perubahan melalui Store.SavePreparation dengan trace masing-masing (TraceReturnInventory LV-027 dan TraceDelegateEmail LV-028).

**Alasan:** Menerapkan business logic usecase untuk aktivitas persiapan cuti karyawan sebelum pengajuan masuk ke status disetujui penuh.

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SavePreparation(ctx context.Context, req domain.LeaveRequest, trace string) error
}

func (s Service) ReturnInventory(ctx context.Context, actorID, requestID, items string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := req.ReturnInventory(actor, items)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SavePreparation(ctx, updated, domain.TraceReturnInventory); err != nil { return domain.LeaveRequest{}, err }
	return updated, nil
}

func (s Service) DelegateEmail(ctx context.Context, actorID, requestID, targetID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := req.DelegateEmail(actor, targetID)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SavePreparation(ctx, updated, domain.TraceDelegateEmail); err != nil { return domain.LeaveRequest{}, err }
	return updated, nil
}
```

**Kriteria penerimaan:**

- Store interface memiliki method SavePreparation
- Service.ReturnInventory memanggil req.ReturnInventory dan Store.SavePreparation dengan trace LV-027
- Service.DelegateEmail memanggil req.DelegateEmail dan Store.SavePreparation dengan trace LV-028

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:56-71` (baseline)

#### S6. Daftarkan endpoint API pengembalian inventaris dan pengalihan surel beserta mapping error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Mendaftarkan route POST /api/v1/leave-requests/{id}/return-inventory dan POST /api/v1/leave-requests/{id}/delegate-email pada Handler.Register. Membuat fungsi returnInventory untuk mengekstrak request ID dan memproses payload items (maks 200 karakter) serta fungsi delegateEmail untuk payload targetEmployeeId. Mendaftarkan error domain ErrInventoryTooLong dan ErrDelegateSelf ke dalam slice failures dengan status 400 Bad Request.

**Alasan:** Menyediakan endpoint HTTP RESTful untuk menyelesaikan tugas persiapan cuti (LV-027 dan LV-028) dan mengembalikan respons yang tepat kepada pengguna.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-inventory", h.returnInventory) // LV-027
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate-email", h.delegateEmail)       // LV-028
}

// Pada slice failures:
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	// existing failures...
	{err: domain.ErrInventoryTooLong, status: http.StatusBadRequest, problem: problem{"INVENTORY_TOO_LONG", "Barang yang dikembalikan maksimal 200 karakter."}},
	{err: domain.ErrDelegateSelf, status: http.StatusBadRequest, problem: problem{"DELEGATE_SELF", "Surel tidak boleh dialihkan ke diri sendiri."}},
	{err: domain.ErrNotEligibleForPreparation, status: http.StatusBadRequest, problem: problem{"NOT_IN_PREPARATION", "Permintaan tidak dalam status persiapan cuti."}},
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/return-inventory mengembalikan 200 saat berhasil
- Endpoint POST /api/v1/leave-requests/{id}/delegate-email mengembalikan 200 saat berhasil
- ErrInventoryTooLong menghasilkan kode status HTTP 400 dengan code INVENTORY_TOO_LONG
- ErrDelegateSelf menghasilkan kode status HTTP 400 dengan code DELEGATE_SELF

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S7. Perbarui interface LeaveRequest dan tambahkan fungsi client returnInventory serta delegateEmail

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Menambahkan handoverItems?: string dan delegateEmailEmployeeId?: string ke interface LeaveRequest. Menambahkan fungsi client returnInventory(actorId: string, requestId: string, items: string): Promise<LeaveRequest> yang memanggil POST /api/v1/leave-requests/{id}/return-inventory dengan body JSON { items } dan delegateEmail(actorId: string, requestId: string, targetEmployeeId: string): Promise<LeaveRequest> yang memanggil POST /api/v1/leave-requests/{id}/delegate-email dengan body JSON { targetEmployeeId }.

**Alasan:** Menghubungkan form UI persiapan cuti dengan endpoint REST backend.

```tsx
export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: LeaveStatus;
  reviewerId?: string;
  reviewNote?: string;
  handoverItems?: string;
  delegateEmailEmployeeId?: string;
  createdAt: string;
  decidedAt?: string;
}

/** LV-027 Kembalikan barang inventaris */
export function returnInventory(actorId: string, requestId: string, items: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/return-inventory`, actorId, {
    method: "POST",
    body: JSON.stringify({ items }),
  });
}

/** LV-028 Alihkan surel kantor */
export function delegateEmail(actorId: string, requestId: string, targetEmployeeId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/delegate-email`, actorId, {
    method: "POST",
    body: JSON.stringify({ targetEmployeeId }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi returnInventory mengirim request POST ke path /leave-requests/{id}/return-inventory dengan payload items
- Fungsi delegateEmail mengirim request POST ke path /leave-requests/{id}/delegate-email dengan payload targetEmployeeId
- Interface LeaveRequest memuat field handoverItems dan delegateEmailEmployeeId

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui label status dan helper tampilan data persiapan cuti

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Menambahkan entri status PREPARATION ke dalam dictionary STATUS_LABEL dan mengekspor fungsi pembantu untuk mendeskripsikan data persiapan cuti (handoverItems dan delegateEmailEmployeeId) agar tabel daftar dan panel status dapat menampilkan ringkasan persiapan.

**Alasan:** Sesuai keputusan arsitektur dan persyaratan C4/C5, antarmuka daftar permintaan cuti dan panel pemohon perlu menampilkan label status PREPARATION ('Persiapan Cuti') serta memfasilitasi pelabelan data pengalihan surel dan inventaris yang sudah dilakukan.

```ts
import type { LeaveStatus, LeaveRequest } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  PREPARATION: "Persiapan Cuti",
};

export function formatPreparationDetails(r: LeaveRequest, employeeMap: Record<string, string>): string {
  const parts: string[] = [];
  if (r.handoverItems) parts.push(`Inventaris: ${r.handoverItems}`);
  if (r.delegateEmailEmployeeId) {
    const target = employeeMap[r.delegateEmailEmployeeId] || r.delegateEmailEmployeeId;
    parts.push(`Surel dialihkan ke: ${target}`);
  }
  return parts.join(" | ");
}
```

**Kriteria penerimaan:**

- STATUS_LABEL['PREPARATION'] mengembalikan string 'Persiapan Cuti'.
- Komponen daftar yang mengimpor STATUS_LABEL dapat memetakan status PREPARATION tanpa kesalahan tipe TypeScript.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-9` (exemplar)

#### S9. Buat komponen formulir pengembalian barang inventaris

**CREATE** `frontend/features/leave/inventory-return-form.tsx` · `InventoryReturnForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen form bagi pemohon cuti untuk mengisi daftar barang inventaris yang dikembalikan dengan batas maksimal 200 karakter. Formulir memanggil client API returnInventory saat di-submit.

**Alasan:** Mewadahi task baru Karyawan 'Kembalikan barang inventaris' (LV-027) pada cabang persiapan cuti 5 hari atau lebih.

```tsx
import { useState, type FormEvent } from "react";
import { returnInventory, APIError, type LeaveRequest } from "@/lib/api";

interface InventoryReturnFormProps {
  actorId: string;
  requestId: string;
  onSubmitted: (updated: LeaveRequest) => void;
}

export function InventoryReturnForm({ actorId, requestId, onSubmitted }: InventoryReturnFormProps) {
  const [items, setItems] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    if (items.trim().length === 0) {
      setError("Daftar barang inventaris wajib diisi.");
      return;
    }
    if (items.trim().length > 200) {
      setError("Barang yang dikembalikan maksimal 200 karakter.");
      return;
    }
    setBusy(true);
    try {
      const updated = await returnInventory(actorId, requestId, items.trim());
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan pengembalian inventaris.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-prep-form" onSubmit={submit}>
      <label htmlFor={`inv-${requestId}`}>Daftar Barang Inventaris (maks. 200 karakter)</label>
      <textarea
        id={`inv-${requestId}`}
        rows={3}
        maxLength={200}
        value={items}
        onChange={(e) => setItems(e.target.value)}
        placeholder="Contoh: Laptop kantor, kunci loker"
        required
      />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" className="button button--primary" disabled={busy}>
        {busy ? "Menyimpan..." : "Simpan Pengembalian"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form menolak submit dan menampilkan error jika teks kosong atau melebihi 200 karakter.
- Submit berhasil memanggil API returnInventory dengan payload items dan memicu callback onSubmitted.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S10. Tampilkan panel persiapan cuti di workspace utama

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Menampilkan panel khusus 'Persiapan Cuti Anda' pada LeaveWorkspace untuk permintaan cuti pemohon yang berstatus PREPARATION, merender InventoryReturnForm jika barang belum dikembalikan, dan merender LeaveEmailDelegationForm jika surel belum dialihkan.

**Alasan:** Menghubungkan alur UI pengguna ke layar kerja pemohon cuti untuk menyelesaikan persiapan cuti setelah disetujui atasan.

```tsx
import { InventoryReturnForm } from "./inventory-return-form";
import { LeaveEmailDelegationForm } from "./leave-email-delegation-form";

// Di dalam fungsi LeaveWorkspace:
const myPreparations = requests.filter(
  (r) => r.status === "PREPARATION" && r.employeeId === actorId
);

{myPreparations.length > 0 && (
  <section className="leave-card leave-prep-panel" aria-labelledby="prep-title">
    <h2 id="prep-title">Persiapan Cuti Anda</h2>
    <p className="leave-muted">Lengkapi persiapan cuti sebelum permohonan selesai.</p>
    <div className="leave-prep-list">
      {myPreparations.map((req) => (
        <div key={req.id} className="leave-prep-item">
          <p className="leave-review__who">Permintaan Cuti: {req.days} hari</p>
          {!req.handoverItems && (
            <InventoryReturnForm actorId={actorId} requestId={req.id} onSubmitted={reload} />
          )}
          {!req.delegateEmailEmployeeId && (
            <LeaveEmailDelegationForm actorId={actorId} requestId={req.id} employees={employees} onSubmitted={reload} />
          )}
        </div>
      ))}
    </div>
  </section>
)}
```

**Kriteria penerimaan:**

- Panel 'Persiapan Cuti Anda' muncul hanya bila pemohon memiliki pengajuan dengan status PREPARATION.
- Form persiapan otomatis tersembunyi setelah data terkait (handoverItems atau delegateEmailEmployeeId) berhasil disimpan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Buat komponen formulir pendelegasian surel kantor

**CREATE** `frontend/features/leave/leave-email-delegation-form.tsx` · `LeaveEmailDelegationForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen form pemohon untuk mengalihkan surel kantor kepada salah satu rekan kerja. Daftar pilihan mengecualikan akun pemohon (actorId) agar tidak bisa memilih dirinya sendiri.

**Alasan:** Mewadahi task baru Karyawan 'Alihkan surel kantor' (LV-028) pada cabang persiapan cuti.

```tsx
import { useState, type FormEvent } from "react";
import { delegateEmail, APIError, type LeaveRequest, type Employee } from "@/lib/api";

interface LeaveEmailDelegationFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onSubmitted: (updated: LeaveRequest) => void;
}

export function LeaveEmailDelegationForm({ actorId, requestId, employees, onSubmitted }: LeaveEmailDelegationFormProps) {
  const [delegateId, setDelegateId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const options = employees.filter((e) => e.id !== actorId);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    if (!delegateId) {
      setError("Pilih karyawan penerima delegasi surel.");
      return;
    }
    setBusy(true);
    try {
      const updated = await delegateEmail(actorId, requestId, delegateId);
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengalihkan surel kantor.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-prep-form" onSubmit={submit}>
      <label htmlFor={`delegate-${requestId}`}>Alihkan Surel Ke Karyawan</label>
      <select
        id={`delegate-${requestId}`}
        value={delegateId}
        onChange={(e) => setDelegateId(e.target.value)}
        required
      >
        <option value="">-- Pilih Karyawan --</option>
        {options.map((e) => (
          <option key={e.id} value={e.id}>
            {e.name} ({e.email})
          </option>
        ))}
      </select>
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" className="button button--primary" disabled={busy}>
        {busy ? "Menyimpan..." : "Simpan Pengalihan Surel"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Daftar dropdown karyawan tidak memuat nama pemohon saat ini.
- Submit memanggil delegateEmail dengan targetEmployeeId yang dipilih dan memicu callback onSubmitted.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S12. Tambahkan class CSS untuk form dan panel persiapan cuti serta badge status PREPARATION

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10, S11

Menambahkan styling CSS untuk kontainer panel persiapan (.leave-prep-panel, .leave-prep-list, .leave-prep-item), form pengembalian dan pengalihan surel (.leave-prep-form), serta badge status .leave-status--preparation.

**Alasan:** Memastikan elemen form persiapan baru dan penanda status baru berkesesuaian dengan design token dan CSS variables pada globals.css.

```css
.leave-status--preparation {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-prep-panel {
  margin-top: 24px;
}

.leave-prep-list {
  display: flex;
  flex-direction: column;
  gap: var(--space);
  margin-top: 16px;
}

.leave-prep-item {
  padding: var(--space);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.leave-prep-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 8px;
}
```

**Kriteria penerimaan:**

- Status badge .leave-status--preparation tampil dengan latar belakang dan warna teks bertema peringatan/pending.
- Formulir persiapan tampil dengan tata letak vertikal yang konsisten dengan form lainnya.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Uji cabang persetujuan berdasarkan durasi cuti di domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 98%

Bergantung pada: S4

Perbarui TestApproveRecordsTheDecision untuk menguji kedua cabang hasil persetujuan (XOR gateway GW-LV-BERANGKAT): ketika Days < 5 (cabang 'Tidak'), status langsung menjadi StatusApproved; ketika Days >= 5 (cabang 'Ya'), status berubah menjadi StatusPreparation.

**Alasan:** Sesuai keputusan analis untuk C1 dan C2 serta checklist test.branches, fungsi Decide harus diverifikasi pada nilai batas durasi cuti 5 hari (edge condition dan cabang Ya/Tidak).

```go
func TestApproveRecordsTheDecision(t *testing.T) {
	// < 5 hari (cabang Tidak: langsung approved)
	shortReq := pending
	shortReq.Days = 4
	gotShort, err := Decide(shortReq, budi, DecisionApprove, "", now)
	if err != nil || gotShort.Status != StatusApproved {
		t.Fatalf("want StatusApproved for <5 days, got status %v err %v", gotShort.Status, err)
	}

	// >= 5 hari (cabang Ya: persiapan)
	longReq := pending
	longReq.Days = 5
	gotLong, err := Decide(longReq, budi, DecisionApprove, "", now)
	if err != nil || gotLong.Status != StatusPreparation {
		t.Fatalf("want StatusPreparation for >=5 days, got status %v err %v", gotLong.Status, err)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan dengan durasi 4 hari menghasilkan StatusApproved saat disetujui
- Pengajuan dengan durasi 5 hari menghasilkan StatusPreparation saat disetujui
- Semua pengujian unit di backend/internal/leave/domain lulus tanpa regresi

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S14. Tambahkan pengujian service untuk alur pengembalian barang inventaris

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan fungsi TestReturnInventory pada service_test.go untuk menguji pemanggilan Service.ReturnInventory: memvalidasi bahwa hanya pemohon yang berhak, teks inventaris melebihi 200 karakter ditolak dengan ErrInventoryTooLong, input valid berhasil disimpan dengan trace LV-027, dan status diperbarui menjadi StatusApproved.

**Alasan:** Memenuhi checklist test.flow untuk C4 (LV-027) pada layer service, memastikan pengecekan izin pemohon, penolakan validasi karakter, dan pencatatan event ke store.

```go
func TestReturnInventory(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Setup request persiapan milik rina
	req, _ := domain.NewRequest(rina, day(10), day(15), "Liburan", now)
	req.Status = domain.StatusPreparation
	created, _ := store.Create(context.Background(), req, domain.TraceSubmit)

	// Bukan pemohon ditolak
	_, err := svc.ReturnInventory(context.Background(), "e-dimas", created.ID, "Laptop")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Melebihi 200 karakter ditolak
	tooLong := strings.Repeat("a", 201)
	_, err = svc.ReturnInventory(context.Background(), "e-rina", created.ID, tooLong)
	if !errors.Is(err, domain.ErrInventoryTooLong) {
		t.Fatalf("want ErrInventoryTooLong, got %v", err)
	}

	// Berhasil
	updated, err := svc.ReturnInventory(context.Background(), "e-rina", created.ID, "Laptop kantor")
	if err != nil || updated.HandoverItems != "Laptop kantor" || updated.Status != domain.StatusApproved {
		t.Fatalf("unexpected result: %+v, err: %v", updated, err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceReturnInventory {
		t.Fatalf("want trace LV-027, got %v", store.Log[len(store.Log)-1].Trace)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan pemohon mengembalikan ErrForbidden
- Input barang lebih dari 200 karakter mengembalikan ErrInventoryTooLong
- Input valid menyimpan handoverItems, mengeset status StatusApproved, dan mencatat trace LV-027

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S15. Buat unit test komponen InventoryReturnForm

**CREATE** `frontend/features/leave/inventory-return-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S12

Membuat tes UI komponen InventoryReturnForm menggunakan React Testing Library dan Vitest untuk menguji rendering form, validasi panjang input barang (maks. 200 karakter), validasi input wajib, dan pemanggilan API returnInventory dengan payload yang sesuai.

**Alasan:** Memenuhi checklist test.ui untuk C4, memastikan komponen formulir pengembalian barang memvalidasi masukan pengguna dan mengirimkan data dengan tepat.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { InventoryReturnForm } from "./inventory-return-form";

afterEach(() => vi.restoreAllMocks());

describe("InventoryReturnForm", () => {
  it("submits items and calls onSubmitted", async () => {
    const updated = { id: "r1", handoverItems: "Laptop" } as api.LeaveRequest;
    const spy = vi.spyOn(api, "returnInventory").mockResolvedValue(updated);
    const onSubmitted = vi.fn();
    const user = userEvent.setup();

    render(<InventoryReturnForm actorId="e-rina" requestId="r1" onSubmitted={onSubmitted} />);
    await user.type(screen.getByLabelText(/Daftar Barang Inventaris/), "Laptop");
    await user.click(screen.getByRole("button", { name: "Simpan Pengembalian" }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "Laptop");
    expect(onSubmitted).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Komponen merender textarea dengan batasan maxLength 200
- Form menolak pengiriman jika teks kosong dan menampilkan pesan error
- Pemanggilan API returnInventory dilakukan dengan parameter yang tepat dan memicu callback onSubmitted

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S16. Tambahkan pengujian service untuk alur pengalihan surel kantor

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan TestDelegateEmail pada service_test.go untuk menguji method Service.DelegateEmail: memastikan aturan bisnis bahwa target delegasi bukan pemohon sendiri (ErrDelegateSelf), aktor bukan pemohon ditolak (ErrForbidden), dan pendelegasian yang sukses mencatat trace LV-028 serta memperbarui status cuti.

**Alasan:** Memenuhi checklist test.flow untuk C5 (LV-028) guna menjamin validasi aturan bahwa surel dialihkan ke karyawan lain bukan pemohon dan tersimpan dengan benar.

```go
func TestDelegateEmail(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := domain.NewRequest(rina, day(10), day(15), "Liburan", now)
	req.Status = domain.StatusPreparation
	created, _ := store.Create(context.Background(), req, domain.TraceSubmit)

	// Delegasi ke diri sendiri ditolak
	_, err := svc.DelegateEmail(context.Background(), "e-rina", created.ID, "e-rina")
	if !errors.Is(err, domain.ErrDelegateSelf) {
		t.Fatalf("want ErrDelegateSelf, got %v", err)
	}

	// Delegasi ke karyawan lain berhasil
	updated, err := svc.DelegateEmail(context.Background(), "e-rina", created.ID, "e-dimas")
	if err != nil || updated.DelegateEmailEmployeeID != "e-dimas" {
		t.Fatalf("unexpected result: %+v, err: %v", updated, err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceDelegateEmail {
		t.Fatalf("want trace LV-028, got %v", store.Log[len(store.Log)-1].Trace)
	}
}
```

**Kriteria penerimaan:**

- Pendelegasian email ke ID pemohon sendiri ditolak dengan ErrDelegateSelf
- Pendelegasian email ke karyawan lain berhasil dan mencatat trace LV-028

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S17. Tambahkan pengujian HTTP handler untuk endpoint delegate-email

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan fungsi TestDelegateEmailEndpoint di handler_test.go untuk memverifikasi pemanggilan POST /api/v1/leave-requests/{id}/delegate-email: menguji respons HTTP 200 saat payload valid dan HTTP 400 Bad Request dengan kode DELEGATE_SELF saat pemohon menunjuk dirinya sendiri.

**Alasan:** Sesuai keputusan analis untuk C5 dan checklist test.flow pada lapisan adapter HTTP/API.

```go
func TestDelegateEmailEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Delegate to self should fail with 400
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate-email", "e-rina", `{"targetEmployeeId":"e-rina"}`)
	if code != http.StatusBadRequest || body["code"] != "DELEGATE_SELF" {
		t.Fatalf("want 400 DELEGATE_SELF, got %d %v", code, body)
	}

	// Delegate to Dimas should succeed
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate-email", "e-rina", `{"targetEmployeeId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST delegate-email dengan targetEmployeeId sama dengan actorId menghasilkan HTTP 400 dengan error code DELEGATE_SELF
- POST delegate-email dengan targetEmployeeId sah menghasilkan HTTP 200

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S18. Buat unit test komponen LeaveEmailDelegationForm

**CREATE** `frontend/features/leave/leave-email-delegation-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S12

Membuat unit test komponen LeaveEmailDelegationForm untuk memverifikasi bahwa daftar opsi dropdown memfilter pemohon agar tidak bisa memilih dirinya sendiri, menampilkan error jika belum ada pilihan, dan memanggil fungsi delegateEmail saat form disubmit.

**Alasan:** Memenuhi checklist test.ui untuk C5, memastikan batas antarmuka pengguna tidak menampilkan opsi pemohon sendiri untuk delegasi surel sesuai catatan proses BPMN.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveEmailDelegationForm } from "./leave-email-delegation-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveEmailDelegationForm", () => {
  const employees: api.Employee[] = [
    { id: "e-rina", name: "Rina", email: "rina@example.com", role: "EMPLOYEE" },
    { id: "e-dimas", name: "Dimas", email: "dimas@example.com", role: "EMPLOYEE" },
  ];

  it("does not list the applicant in dropdown options", () => {
    render(<LeaveEmailDelegationForm actorId="e-rina" requestId="r1" employees={employees} onSubmitted={vi.fn()} />);
    expect(screen.queryByText(/Rina/)).not.toBeInTheDocument();
    expect(screen.getByText(/Dimas/)).toBeInTheDocument();
  });

  it("delegates email when a valid employee is selected", async () => {
    const updated = { id: "r1", delegateEmailEmployeeId: "e-dimas" } as api.LeaveRequest;
    const spy = vi.spyOn(api, "delegateEmail").mockResolvedValue(updated);
    const onSubmitted = vi.fn();
    const user = userEvent.setup();

    render(<LeaveEmailDelegationForm actorId="e-rina" requestId="r1" employees={employees} onSubmitted={onSubmitted} />);
    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.click(screen.getByRole("button", { name: /Simpan/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "e-dimas");
    expect(onSubmitted).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Dropdown pilihan karyawan penerima alih surel tidak memuat pemohon (actorId)
- Submit form memanggil delegateEmail dengan targetEmployeeId yang dipilih dan menjalankan onSubmitted

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `ui.decision`: tidak berlaku (Keputusan apakah cuti 5 hari atau lebih dievaluasi secara otomatis oleh sistem dari data lama_cuti pengajuan, sehingga atasan atau pengguna tidak memilih opsi ini di UI.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `api.decision`: tidak berlaku (Tidak ada penambahan nilai keputusan baru pada payload API karena penentuan cabang 'Tidak' dihitung dari atribut hari cuti yang sudah ada pada permintaan cuti.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `test.branches`: ditangani (S13)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Cuti 5 hari atau lebih?' merupakan percabangan otomatis sistem berdasarkan lama_cuti yang tersimpan, bukan pilihan manual pengguna di antarmuka.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.decision`: tidak berlaku (Cabang ini dievaluasi secara internal oleh sistem dari data durasi pengajuan cuti, tidak menambah parameter atau nilai keputusan baru pada API persetujuan atasan.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.branches`: ditangani (S13)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `state.guard`: tidak berlaku (Perubahan C3 adalah penambahan gateway inklusif (inclusive split GW-LV-PERSIAPAN-SPLIT) untuk persiapan cuti yang dipilih secara manual oleh karyawan ('Karyawan memilih persiapan yang perlu ia lakukan, paling sedikit satu'). Guard/kondisi ini dievaluasi berdasarkan pilihan input dari pengguna saat alur persiapan diaktifkan pada task terkait (C4 dan C5), bukan aturan otomatis dari data tersimpan proses pada perubahan ini.)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: tidak berlaku (Percabangan inklusif ini ditangani pada saat eksekusi aktivitas user task turunan ('Kembalikan barang inventaris' dan/atau 'Alihkan surel kantor') yang diimplementasikan pada perubahan tersendiri (C4 dan C5).)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `ui.outcome`: tidak berlaku (Antarmuka untuk memilih persiapan cuti (apakah ada inventaris atau perlu alih surel) menjadi bagian dari implementasi task persiapan karyawan pada C4/C5, bukan pada deklarasi gateway C3.)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `api.decision`: tidak berlaku (Payload dan endpoint API untuk pengiriman status/input cabang persiapan berada pada penanganan task persiapan karyawan (C4 dan C5).)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `test.branches`: tidak berlaku (Pengujian skenario pemilihan cabang persiapan (ada inventaris, alih surel, atau keduanya) diuji pada level skenario tugas persiapan yang ditambahkan pada C4 dan C5.)
- `ACTIVITY_ADDED:LV-027` `ui.screen`: belum ditangani
- `ACTIVITY_ADDED:LV-027` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-027` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-027` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-027` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-027` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-027` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-027` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-027` `ui.status_label`: belum ditangani
- `ACTIVITY_ADDED:LV-027` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-027` `test.ui`: ditangani (S15)
- `ACTIVITY_ADDED:LV-028` `ui.screen`: belum ditangani
- `ACTIVITY_ADDED:LV-028` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-028` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-028` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-028` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-028` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-028` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-028` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-028` `ui.status_label`: belum ditangani
- `ACTIVITY_ADDED:LV-028` `test.flow`: ditangani (S16, S17)
- `ACTIVITY_ADDED:LV-028` `test.ui`: ditangani (S18)

## Asumsi

- Cabang 'Tidak' pada gateway 'Cuti 5 hari atau lebih?' langsung mengarah ke merge tanpa mengubah status akhir pengajuan selain persetujuan cuti yang sudah ada.
- Perhitungan durasi cuti (lama_cuti) mengacu pada field days yang telah dihitung secara inklusif saat pengajuan cuti dibuat.
- Gateway inklusif GW-LV-PERSIAPAN-SPLIT berfungsi sebagai percabangan alur yang mengarahkan ke tugas 'Kembalikan barang inventaris' (LV-027 / C4) dan/atau 'Alihkan surel kantor' (LV-028 / C5) berdasarkan pilihan persiapan yang dilakukan oleh karyawan.
- Pengembalian barang inventaris dilakukan oleh karyawan pemilik pengajuan cuti setelah cuti berdurasi 5 hari atau lebih disetujui atasan dan opsi inventaris dipilih.
- Formulir pengembalian inventaris ditampilkan pada halaman detail atau daftar permintaan cuti karyawan yang bersangkutan saat berada dalam status persiapan.
- Daftar karyawan pengganti dapat diambil dari endpoint GET /api/v1/employees yang sudah tersedia.
- Aktivitas alihkan surel dijalankan oleh pemohon cuti setelah pengajuan disetujui dan memenuhi cabang persiapan alih surel.

## Risiko

- Jika kedua opsi persiapan (inventaris dan delegasi surel) dipilih secara bersamaan (inclusive split), apakah karyawan menyelesaikan keduanya dalam satu transaksi formulir atau dua transaksi terpisah saat status menunggu persetujuan persiapan?
- Apakah karyawan wajib menyelesaikan KEDUA tugas persiapan atau hanya salah satu jika kedua kondisi (ada_inventaris dan perlu_alih_surel) berlaku secara inklusif sebelum status permintaan cuti resmi menjadi APPROVED?
- Apakah ada batas waktu (SLA) bagi pemohon untuk menyelesaikan persiapan cuti setelah atasan menyetujui permintaan?
- Apakah tugas persiapan cuti (pengembalian inventaris dan pengalihan surel) harus dilakukan secara sekuensial atau boleh salah satu saja untuk menyelesaikan permohonan, mengingat inclusive split memerlukan paling sedikit satu persiapan dipilih oleh pemohon?
- Apakah terdapat batasan waktu (deadline) penyelesaian persiapan cuti sebelum status berubah otomatis atau kedaluwarsa jika karyawan tidak kunjung menyelesaikan pengembalian inventaris atau pengalihan surel?
- Pada inclusive gateway GW-LV-PERSIAPAN-SPLIT, jika karyawan memilih kedua persiapan, urutan penyelesaian tugas dan penggabungan status (join merge R2) memerlukan sinkronisasi apakah status baru berubah menjadi APPROVED saat kedua tugas selesai atau cukup saat salah satu telah disimpan.
- Karyawan berpotensi tidak dapat menyelesaikan pengalihan surel jika pengembalian inventaris diserahkan lebih dulu dan langsung menutup status persiapan menjadi Approved.
- Tidak adanya validasi bahwa minimal satu persiapan wajib dipilih dapat menyebabkan pengajuan cuti >= 5 hari menggantung tanpa alur keluar yang jelas.

## Temuan reviewer lain

- **medium** (S8, S9, S10, S11): Checklist items untuk LV-027 dan LV-028 (ui.screen dan ui.status_label) terdaftar sebagai belum tertangani ('no step addresses'), padahal langkah S8, S9, S10, dan S11 sebenarnya mengimplementasikan komponen dan label status tersebut. Metadata checklist perlu disinkronkan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::returnInventory`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- item: a ui step cannot address this checklist item (`C4:ui.status_label`)
- item: a ui step cannot address this checklist item (`C5:ui.status_label`)
- item: a ui step cannot address this checklist item (`C4:ui.screen`)
- item: a ui step cannot address this checklist item (`C5:ui.screen`)
- item: a ui step cannot address this checklist item (`C4:ui.screen`)
- item: a ui step cannot address this checklist item (`C5:ui.screen`)
- item: a style step cannot address this checklist item (`C4:style.screen`)
- item: a style step cannot address this checklist item (`C5:style.screen`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestReturnInventory`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestDelegateEmail`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestDelegateEmailEndpoint`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 148793 tokens · 163 s
