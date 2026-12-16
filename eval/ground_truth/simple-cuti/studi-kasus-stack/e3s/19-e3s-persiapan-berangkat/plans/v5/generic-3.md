# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:20 UTC

## Ringkasan

Rencana ini menambahkan alur persiapan cuti untuk pengajuan cuti yang berdurasi 5 hari atau lebih setelah disetujui, mencakup tugas pengembalian inventaris dan/atau pengalihan surel kantor. Implementasi mencakup migrasi basis data, domain logic, use case service, endpoint API, antarmuka pengguna, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE`: "Catat cuti disetujui" gained the outcome "Tidak" leading to an invisible skip path.
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT`: "Catat cuti disetujui" gained the outcome "Ya" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT`: New decision after an invisible stack task: when ada_inventaris goes to "Kembalikan barang inventaris"; when perlu_alih_surel goes to "Alihkan surel kantor".
- `ACTIVITY_ADDED:LV-027`: Added "Kembalikan barang inventaris" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-028`: Added "Alihkan surel kantor" (Karyawan) on a branch of a decision.
- `SUCCESSOR_REMOVED:LV-003>LV-007`: "Catat cuti disetujui" no longer leads to "Lihat keputusan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Gateway inklusif mengharuskan 'Karyawan memilih persiapan yang perlu ia lakukan, paling sedikit satu', namun rencana mengabaikan checklist C3 (usecase.branch / ui.outcome / test.branches) dan tidak menyediakan mekanisme bagi karyawan untuk memilih persiapan yang relevan atau melacak penyelesaian persiapan (join gateway R2) sebelum cuti dianggap selesai menuju status akhir.
- **Perlu dikonfirmasi**: Kapan dan pada antarmuka mana persisnya karyawan memilih persiapan cuti (apakah segera setelah persetujuan manajer keluar, atau saat membuka detail permintaan cuti)?
- **Perlu dikonfirmasi**: Apakah pengembalian barang inventaris memiliki status tersendiri dalam database (misal: INVENTORY_RETURNED) atau sekadar menyimpan data inventaris yang dikembalikan?
- **Perlu dikonfirmasi**: Apakah pengembalian barang inventaris harus diverifikasi oleh atasan atau staf logistik setelah diserahkan oleh karyawan?
- **Perlu dikonfirmasi**: Apakah pengalihan surel kantor langsung aktif di sistem mail server pihak ketiga atau hanya sekadar pencatatan administratif di sistem cuti?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | - | S5, S6 | - | S15 |
| Catat cuti disetujui · `ADD_BRANCH` | - | S4, S5, S6 | - | S15 |
| Kembalikan barang inventaris · `ADD_DECISION` | - | S6 | - | - |
| Kembalikan barang inventaris · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S9, S10, S11, S14 | S16, S17, S18 |
| Alihkan surel kantor · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S10, S12, S13, S14 | S19, S20 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk persiapan cuti (inventaris dan delegasi surel)

**CREATE** `backend/migrations/000003_preparation_tasks.up.sql` · disimpulkan · 95%

Menambahkan kolom inventory_returned_items (TEXT dengan batas panjang <= 200) dan email_delegate_id (TEXT nullable dengan foreign key ke employees) pada tabel leave_requests untuk mengakomodasi kebutuhan persiapan cuti.

**Alasan:** Sesuai perubahan C4 dan C5 serta diagram BPMN, karyawan yang cuti 5 hari atau lebih dapat mengembalikan inventaris (maks 200 karakter) dan/atau mengalihkan surel ke karyawan lain. Perubahan skema harus berada pada file migrasi baru setelah migrasi 000002.

```sql
ALTER TABLE leave_requests
    ADD COLUMN inventory_returned_items TEXT CHECK (inventory_returned_items IS NULL OR char_length(inventory_returned_items) <= 200),
    ADD COLUMN email_delegate_id TEXT REFERENCES employees (id);
```

**Kriteria penerimaan:**

- Migrasi 000003_preparation_tasks.up.sql berhasil dieksekusi tanpa error.
- Kolom inventory_returned_items menolak input teks dengan panjang karakter lebih dari 200.
- Kolom email_delegate_id merujuk pada id karyawan yang valid di tabel employees.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Buat migrasi rollback untuk persiapan cuti

**CREATE** `backend/migrations/000003_preparation_tasks.down.sql` · disimpulkan · 95%

Menghapus kolom inventory_returned_items dan email_delegate_id dari tabel leave_requests saat migrasi di-rollback.

**Alasan:** Setiap up migration wajib memiliki down migration padanannya sesuai konvensi migrations yang ada di proyek.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS email_delegate_id,
    DROP COLUMN IF EXISTS inventory_returned_items;
```

**Kriteria penerimaan:**

- Migrasi down berhasil menghapus kolom email_delegate_id dan inventory_returned_items dari leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasikan fungsi simpan persiapan cuti pada adapter store postgres

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method SavePreparation pada Store untuk menyimpan pengembalian barang inventaris (inventory_returned_items) dan/atau delegasi surel (email_delegate_id), memastikan status saat ini APPROVED, dan mencatat event dengan trace LV-027 atau LV-028.

**Alasan:** Diperlukan persistensi data untuk mencatat penyelesaian langkah 'Kembalikan barang inventaris' dan 'Alihkan surel kantor' beserta audit trail pada tabel leave_events.

```go
func (s Store) SavePreparation(ctx context.Context, req domain.LeaveRequest, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET inventory_returned_items = COALESCE($2, inventory_returned_items),
    email_delegate_id = COALESCE($3, email_delegate_id)
WHERE id::text = $1 AND status = 'APPROVED'`, req.ID, req.InventoryReturnedItems, req.EmailDelegateID)
		if err != nil {
			return fmt.Errorf("save preparation: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, actorID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Query berhasil memperbarui inventory_returned_items dan/atau email_delegate_id pada record leave_requests berstatus APPROVED.
- Mengembalikan domain.ErrConflict jika id tidak ditemukan atau status bukan APPROVED.
- Event baru tersimpan pada leave_events dengan trace LV-027 atau LV-028.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambah guard evaluasi kebutuhan persiapan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Menambahkan trace constant untuk LV-027 dan LV-028, serta menambahkan fungsi guard NeedsPreparation pada LeaveRequest untuk mengevaluasi apakah lama cuti 5 hari atau lebih (lama_cuti >= 5).

**Alasan:** Sesuai keputusan analis untuk C2 state.guard, evaluasi apakah cuti membutuhkan persiapan (5 hari atau lebih) ditempatkan pada domain model pengajuan cuti.

```go
const (
	TraceSubmit    = "LV-001"
	TraceApprove   = "LV-003"
	TraceReject    = "LV-004"
	TraceInventory = "LV-027"
	TraceEmail     = "LV-028"
)

func (r LeaveRequest) NeedsPreparation() bool {
	return r.Days >= 5
}
```

**Kriteria penerimaan:**

- Fungsi NeedsPreparation mengembalikan true jika Days >= 5, dan false jika Days < 5.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui model domain LeaveRequest dan validasi persiapan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Bergantung pada: S4

Menambahkan field InventoryReturnedItems (*string) dan EmailDelegateID (*string) pada struct LeaveRequest. Menambahkan method ReturnInventory(actor Employee, items string) (LeaveRequest, error) dan DelegateEmail(actor Employee, delegateID string) (LeaveRequest, error). ReturnInventory memastikan hanya pemohon (actor.ID == r.EmployeeID) yang berhak, status saat ini adalah APPROVED, deskripsi barang tidak kosong dan panjang tidak lebih dari 200 karakter. DelegateEmail memastikan hanya pemohon yang berhak, status saat ini APPROVED, delegateID tidak kosong, dan delegateID bukan merupakan ID pemohon itu sendiri (menghasilkan ErrSelfDelegate).

**Alasan:** Sesuai catatan diagram BPMN LV-027 ('Karyawan menulis barang yang dikembalikan, paling banyak 200 karakter') dan LV-028 ('Surel dialihkan ke satu karyawan lain, bukan pemohon').

```go
var (
	ErrItemRequired = errors.New("returned items description required")
	ErrItemTooLong  = errors.New("returned items description exceeds 200 characters")
	ErrSelfDelegate = errors.New("cannot delegate email to yourself")
	ErrNotApproved  = errors.New("leave request is not approved")
)

func (r LeaveRequest) ReturnInventory(actor Employee, items string) (LeaveRequest, error) {
	if r.EmployeeID != actor.ID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusApproved {
		return LeaveRequest{}, ErrNotApproved
	}
	items = strings.TrimSpace(items)
	if items == "" {
		return LeaveRequest{}, ErrItemRequired
	}
	if len([]rune(items)) > 200 {
		return LeaveRequest{}, ErrItemTooLong
	}
	next := r
	next.InventoryReturnedItems = &items
	return next, nil
}

func (r LeaveRequest) DelegateEmail(actor Employee, delegateID string) (LeaveRequest, error) {
	if r.EmployeeID != actor.ID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusApproved {
		return LeaveRequest{}, ErrNotApproved
	}
	delegateID = strings.TrimSpace(delegateID)
	if delegateID == "" {
		return LeaveRequest{}, errors.New("delegate employee is required")
	}
	if delegateID == actor.ID {
		return LeaveRequest{}, ErrSelfDelegate
	}
	next := r
	next.EmailDelegateID = &delegateID
	return next, nil
}
```

**Kriteria penerimaan:**

- ReturnInventory mengembalikan ErrForbidden jika actor.ID != r.EmployeeID
- ReturnInventory mengembalikan ErrNotApproved jika status bukan APPROVED
- ReturnInventory mengembalikan ErrItemRequired jika items kosong, dan ErrItemTooLong jika panjang > 200 karakter
- DelegateEmail mengembalikan ErrSelfDelegate jika delegateID == actor.ID
- DelegateEmail dan ReturnInventory menghasilkan struct LeaveRequest dengan field terkait terisi saat valid

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S6. Perbarui interface Store dan implementasikan ReturnInventory serta DelegateEmail pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Bergantung pada: S4

Menambahkan method SavePreparation(ctx context.Context, req domain.LeaveRequest, actorID string, trace string) error pada interface Store di application/service.go. Menambahkan struct ReturnInventoryInput dan DelegateEmailInput. Mengimplementasikan method Service.ReturnInventory dan Service.DelegateEmail yang memvalidasi actor pemohon, mengambil LeaveRequest dari Store, mengeksekusi validasi domain, dan menyimpannya menggunakan Store.SavePreparation dengan trace berturut-turut domain.TraceInventory (LV-027) dan domain.TraceEmail (LV-028).

**Alasan:** Mengintegrasikan use case aplikasi untuk alur persiapan cuti (C4 dan C5) sesuai kontrak Store dan trace audit.

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SavePreparation(ctx context.Context, req domain.LeaveRequest, actorID string, trace string) error
}

type ReturnInventoryInput struct {
	Items string `json:"items"`
}

type DelegateEmailInput struct {
	DelegateID string `json:"delegateEmployeeId"`
}

func (s Service) ReturnInventory(ctx context.Context, actorID, id string, in ReturnInventoryInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	req, err := s.Store.Request(ctx, id)
	if err != nil {
		return err
	}
	updated, err := req.ReturnInventory(actor, in.Items)
	if err != nil {
		return err
	}
	return s.Store.SavePreparation(ctx, updated, actor.ID, domain.TraceInventory)
}

func (s Service) DelegateEmail(ctx context.Context, actorID, id string, in DelegateEmailInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	req, err := s.Store.Request(ctx, id)
	if err != nil {
		return err
	}
	updated, err := req.DelegateEmail(actor, in.DelegateID)
	if err != nil {
		return err
	}
	return s.Store.SavePreparation(ctx, updated, actor.ID, domain.TraceEmail)
}
```

**Kriteria penerimaan:**

- Interface Store mencakup signature SavePreparation
- ReturnInventory memanggil domain method ReturnInventory lalu Store.SavePreparation dengan trace LV-027
- DelegateEmail memanggil domain method DelegateEmail lalu Store.SavePreparation dengan trace LV-028

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:56-71` (baseline)

#### S7. Daftarkan rute HTTP dan mapping kegagalan untuk tugas persiapan cuti

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Bergantung pada: S5, S6

Mendaftarkan rute POST /api/v1/leave-requests/{id}/inventory-return dan POST /api/v1/leave-requests/{id}/delegate-email pada Handler.Register. Membuat method handler returnInventory dan delegateEmail yang mengurai actor dari header X-Actor-Id, mendecode body JSON, memanggil Service, dan mengirim respons JSON {"ok": true}. Menambahkan entri pada slice failures untuk pemetaan error domain (ErrItemRequired, ErrItemTooLong, ErrSelfDelegate) ke HTTP 400 Bad Request, dan ErrNotApproved ke HTTP 409 Conflict.

**Alasan:** Menyediakan endpoint HTTP dan kode status REST yang tepat untuk mencatat eksekusi tugas persiapan cuti karyawan.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/inventory-return", h.returnInventory) // LV-027
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate-email", h.delegateEmail)       // LV-028
}

func (h Handler) returnInventory(w http.ResponseWriter, r *http.Request) {
	var in application.ReturnInventoryInput
	if !decode(w, r, &in) {
		return
	}
	id := r.PathValue("id")
	if err := h.Service.ReturnInventory(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}

func (h Handler) delegateEmail(w http.ResponseWriter, r *http.Request) {
	var in application.DelegateEmailInput
	if !decode(w, r, &in) {
		return
	}
	id := r.PathValue("id")
	if err := h.Service.DelegateEmail(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/inventory-return memproses permintaan dan mengembalikan 200 OK dengan {ok: true}
- POST /api/v1/leave-requests/{id}/delegate-email memproses permintaan dan mengembalikan 200 OK dengan {ok: true}
- Kesalahan validasi domain seperti teks kosong atau delegasi diri sendiri menghasilkan status HTTP 400 Bad Request

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S8. Tambahkan tipe input dan fungsi klien API untuk persiapan cuti

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Bergantung pada: S5, S6

Mengekspor antarmuka ReturnInventoryInput ({ items: string }) dan DelegateEmailInput ({ delegateEmployeeId: string }). Mengimplementasikan fungsi returnInventory(actorId: string, id: string, input: ReturnInventoryInput): Promise<{ ok: boolean }> dan delegateEmail(actorId: string, id: string, input: DelegateEmailInput): Promise<{ ok: boolean }> yang memanggil helper api() dengan metode HTTP POST ke endpoint backend terkait.

**Alasan:** Menghubungkan komponen UI formulir persiapan cuti di frontend dengan API backend.

```tsx
export interface ReturnInventoryInput {
  items: string;
}

export interface DelegateEmailInput {
  delegateEmployeeId: string;
}

/** LV-027 Kembalikan barang inventaris */
export function returnInventory(actorId: string, id: string, input: ReturnInventoryInput): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/inventory-return`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-028 Alihkan surel kantor */
export function delegateEmail(actorId: string, id: string, input: DelegateEmailInput): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/delegate-email`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- returnInventory melakukan request POST ke /leave-requests/{id}/inventory-return dengan header X-Actor-Id dan payload { items }
- delegateEmail melakukan request POST ke /leave-requests/{id}/delegate-email dengan header X-Actor-Id dan payload { delegateEmployeeId }

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)

#### S9. Buat komponen form pengembalian inventaris

**CREATE** `frontend/features/leave/inventory-return-form.tsx` · `InventoryReturnForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen InventoryReturnForm agar karyawan dapat memasukkan daftar barang inventaris yang dikembalikan untuk permintaan cuti yang disetujui dan berdurasi >= 5 hari. Sediakan input textarea dengan batasan maksimal 200 karakter, indikator sisa karakter, penanganan validasi input kosong/terlalu panjang, dan panggil API returnInventory.

**Alasan:** Sesuai BPMN tugas karyawan 'Kembalikan barang inventaris' (C4, LV-027) dengan batasan 'Karyawan menulis barang yang dikembalikan, paling banyak 200 karakter'. Komponen dibuat mengikuti struktur form standar di frontend/features/leave/leave-request-form.tsx.

```tsx
import { FormEvent, useState } from "react";
import { returnInventory, APIError } from "@/lib/api";

interface InventoryReturnFormProps {
  actorId: string;
  requestId: string;
  onSubmitted: () => void;
}

export function InventoryReturnForm({ actorId, requestId, onSubmitted }: InventoryReturnFormProps) {
  const [items, setItems] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    const trimmed = items.trim();
    if (!trimmed) {
      setError("Deskripsi barang wajib diisi.");
      return;
    }
    if (trimmed.length > 200) {
      setError("Deskripsi barang maksimal 200 karakter.");
      return;
    }
    setBusy(true);
    try {
      await returnInventory(actorId, requestId, { items: trimmed });
      onSubmitted();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menyimpan pengembalian inventaris.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h3>Kembalikan barang inventaris</h3>
      <label htmlFor={`inv-${requestId}`}>
        Daftar barang inventaris (maks. 200 karakter)
      </label>
      <textarea
        id={`inv-${requestId}`}
        rows={3}
        maxLength={200}
        value={items}
        onChange={(e) => setItems(e.target.value)}
        placeholder="Contoh: Laptop kantor, adaptor charger"
        required
      />
      <div className="leave-form__hint">{items.length}/200 karakter</div>
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={busy} className="leave-btn">
        {busy ? "Menyimpan..." : "Simpan Inventaris"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender textarea dengan batasan maxLength 200 karakter dan indikator panjang karakter.
- Submit dicegah dan menampilkan pesan error jika teks kosong atau melebihi 200 karakter.
- Memanggil returnInventory dengan actorId, requestId, dan payload items yang benar saat form dikirimkan.
- Memanggil callback onSubmitted setelah permintaan sukses.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave.css:1-40` (baseline)

#### S10. Tampilkan bagian persiapan cuti pada workspace karyawan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S7, S8

Perbarui LeaveWorkspace untuk memeriksa permintaan cuti milik pemohon yang berstatus APPROVED dan berdurasi >= 5 hari (lama_cuti >= 5). Render form InventoryReturnForm dan LeaveEmailDelegateForm untuk pengajuan yang belum melengkapi persiapan cuti tersebut, lalu panggil fungsi reload data setelah formulir disubmit.

**Alasan:** Sesuai BPMN, setelah cuti disetujui (LV-003) dan jika cuti >= 5 hari, pemohon harus menyelesaikan persiapan pengembalian inventaris (LV-027) dan/atau alih surel (LV-028) sebelum pengajuan selesai.

```tsx
import { InventoryReturnForm } from "./inventory-return-form";
import { LeaveEmailDelegateForm } from "./leave-email-delegate-form";

// Di dalam fungsi LeaveWorkspace:
  const pendingPreparations = requests.filter(
    (r) => r.employeeId === actorId && r.status === "APPROVED" && r.days >= 5 && (!r.inventoryReturnedItems || !r.emailDelegateId)
  );

  return (
    <main className="leave-page">
      {/* ... header & actor switch ... */}
      <div className="leave-grid">
        <div>
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
          {pendingPreparations.length > 0 && (
            <section className="leave-preparation-section" aria-label="Tugas Persiapan Cuti">
              <h2>Persiapan Cuti</h2>
              {pendingPreparations.map((req) => (
                <div key={req.id} className="leave-card">
                  <p><strong>Cuti {req.days} hari ({req.startDate} s.d. {req.endDate})</strong></p>
                  {!req.inventoryReturnedItems && (
                    <InventoryReturnForm actorId={actorId} requestId={req.id} onSubmitted={reload} />
                  )}
                  {!req.emailDelegateId && (
                    <LeaveEmailDelegateForm actorId={actorId} requestId={req.id} employees={employees} onSubmitted={reload} />
                  )}
                </div>
              ))}
            </section>
          )}
        </div>
        <div>
          {/* Review panel for managers and request list */}
        </div>
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- Bagian persiapan cuti hanya muncul jika actor memiliki permintaan berstatus APPROVED dengan days >= 5.
- Form pengembalian inventaris tidak ditampilkan lagi apabila req.inventoryReturnedItems sudah terisi.
- Form delegasi surel tidak ditampilkan lagi apabila req.emailDelegateId sudah terisi.
- Memanggil reload() untuk memperbarui tampilan saat form persiapan selesai dikirimkan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Tampilkan informasi persiapan inventaris dan surel pada tabel permintaan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S7, S8

Perbarui komponen LeaveList untuk menampilkan indikator atau keterangan persiapan pada baris tabel (misalnya inventaris yang dikembalikan dan nama/ID delegasi surel) jika permintaan telah disetujui dan berdurasi >= 5 hari.

**Alasan:** Sesuai tugas 'Lihat keputusan cuti' dan checklist ui.status_label, karyawan dapat melihat ringkasan status dan data persiapan pengajuan mereka di daftar 'Permintaan saya'.

```tsx
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employeeName}</td>}
                      <td>{formatRange(r.startDate, r.endDate)}</td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
                          {STATUS_LABEL[r.status]}
                        </span>
                        {r.days >= 5 && r.status === "APPROVED" && (
                          <div className="leave-muted" style={{ fontSize: "0.75rem", marginTop: 4 }}>
                            {r.inventoryReturnedItems ? "✓ Inventaris" : "- Belum kembalikan barang"} | {" "}
                            {r.emailDelegateId ? "✓ Surel dialihkan" : "- Belum alih surel"}
                          </div>
                        )}
                      </td>
                      <td className="leave-muted">{r.reviewNote || "—"}</td>
                    </tr>
                  ))}
```

**Kriteria penerimaan:**

- Jika r.days >= 5 dan r.status === 'APPROVED', tabel menampilkan ringkasan kelengkapan inventaris dan delegasi surel di kolom status.
- Jika r.days < 5 atau status bukan APPROVED, ringkasan persiapan tidak ditampilkan.
- Format teks dan tampilan kolom lainnya tidak rusak.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-9` (exemplar)

#### S12. Buat komponen form pengalihan surel kantor

**CREATE** `frontend/features/leave/leave-email-delegate-form.tsx` · `LeaveEmailDelegateForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen LeaveEmailDelegateForm agar karyawan dapat memilih rekan kerja lain (bukan diri sendiri) sebagai penerima pengalihan surel kantor selama cuti berlangsung. Form memfilter daftar karyawan yang tersedia agar pemohon (actorId) tidak dapat dipilih, memvalidasi pilihan, dan memanggil fungsi delegateEmail.

**Alasan:** Sesuai BPMN tugas karyawan 'Alihkan surel kantor' (C5, LV-028) dengan aturan 'Surel dialihkan ke satu karyawan lain, bukan pemohon'. Komponen form dibuat selaras dengan pola antarmuka yang ada pada sistem cuti.

```tsx
import { FormEvent, useState } from "react";
import { delegateEmail, APIError, Employee } from "@/lib/api";

interface LeaveEmailDelegateFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onSubmitted: () => void;
}

export function LeaveEmailDelegateForm({ actorId, requestId, employees, onSubmitted }: LeaveEmailDelegateFormProps) {
  const [delegateId, setDelegateId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const candidates = employees.filter((e) => e.id !== actorId);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (!delegateId) {
      setError("Pilih karyawan penerima delegasi surel.");
      return;
    }
    if (delegateId === actorId) {
      setError("Surel tidak boleh dialihkan ke diri sendiri.");
      return;
    }
    setBusy(true);
    try {
      await delegateEmail(actorId, requestId, { delegateEmployeeId: delegateId });
      onSubmitted();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal mengalihkan surel.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card leave-form leave-delegate-form" onSubmit={submit}>
      <h3>Alihkan surel kantor</h3>
      <label htmlFor={`delegate-${requestId}`}>Karyawan pengganti</label>
      <select
        id={`delegate-${requestId}`}
        value={delegateId}
        onChange={(e) => setDelegateId(e.target.value)}
        required
      >
        <option value="">-- Pilih karyawan --</option>
        {candidates.map((emp) => (
          <option key={emp.id} value={emp.id}>
            {emp.name} ({emp.email})
          </option>
        ))}
      </select>
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={busy} className="leave-btn">
        {busy ? "Menyimpan..." : "Alihkan Surel"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Pilihan dropdown karyawan mengecualikan pemohon (actorId).
- Form menolak submit jika tidak ada karyawan pengganti yang dipilih.
- Memanggil delegateEmail dengan delegateEmployeeId yang dipilih saat disubmit.
- Memanggil callback onSubmitted setelah berhasil disimpan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Periksa konsistensi pelabelan status pada status.ts

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S7, S8

Pastikan objek STATUS_LABEL tetap memetakan SUBMITTED, APPROVED, dan REJECTED secara tepat dan sediakan helper bila diperlukan untuk status tampilan persiapan cuti.

**Alasan:** Memenuhi checklist ui.status_label untuk kejelasan status pada daftar cuti.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};

export function formatPreparationStatus(days: number, hasInventory: boolean, hasEmail: boolean): string {
  if (days < 5) return "";
  if (hasInventory && hasEmail) return "Persiapan Selesai";
  return "Menunggu Persiapan";
}
```

**Kriteria penerimaan:**

- STATUS_LABEL tetap mempertahankan definisi status SUBMITTED, APPROVED, dan REJECTED.
- Helper formatPreparationStatus mengembalikan label persiapan sesuai kelengkapan data jika lama cuti >= 5 hari.

**Bukti:**

- `frontend/features/leave/status.ts:1-9` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S14. Tambahkan class CSS untuk form pengembalian inventaris dan delegasi surel

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10, S11, S12, S13

Tambahkan selector styling untuk komponen persiapan cuti seperti .leave-form__hint, .leave-delegate-form, .leave-preparation-section, dan perataan tata letak form persiapan sesuai gaya visual tema.

**Alasan:** Menjaga konsistensi visual komponen form pengembalian inventaris dan pengalihan surel dengan antarmuka yang ada serta menyediakan teks pembantu batas karakter.

```css
.leave-form__hint {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
  margin-top: -8px;
  margin-bottom: 8px;
}

.leave-delegate-form select {
  width: 100%;
  padding: 8px 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
  color: var(--color-ink);
  font: inherit;
}

.leave-preparation-section {
  display: grid;
  gap: 16px;
  margin-top: 16px;
}

.leave-preparation-badge {
  display: inline-block;
  font-size: 0.75rem;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--color-approved-bg);
  color: var(--color-approved);
}
```

**Kriteria penerimaan:**

- Class .leave-form__hint merender teks kecil di sebelah kanan form.
- Class .leave-delegate-form select menggunakan variabel token warna dan radius aplikasi.
- Class .leave-preparation-section dan .leave-preparation-badge tersusun rapi tanpa visual glitch.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S15. Uji guard NeedsPreparation untuk evaluasi cabang persiapan cuti

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 100%

Bergantung pada: S5, S6

Perbarui TestApproveRecordsTheDecision atau tambahkan pengujian unit pada domain/leave_request_test.go untuk menguji metode r.NeedsPreparation() sesuai batas kondisi: durasi cuti 4 hari (mengembalikan false) dan durasi cuti 5 hari serta lebih (mengembalikan true).

**Alasan:** Sesuai keputusan analis pada C1 dan C2, pengujian cabang XOR 'Cuti 5 hari atau lebih?' (GW-LV-BERANGKAT) harus memverifikasi kedua hasil (Ya dan Tidak) serta titik batas (boundary value 5 hari).

```go
func TestNeedsPreparationBranch(t *testing.T) {
	reqUnder5 := LeaveRequest{Days: 4, Status: StatusApproved}
	if reqUnder5.NeedsPreparation() {
		t.Errorf("expected NeedsPreparation() to be false for 4 days, got true")
	}

	req5 := LeaveRequest{Days: 5, Status: StatusApproved}
	if !req5.NeedsPreparation() {
		t.Errorf("expected NeedsPreparation() to be true for 5 days, got false")
	}

	reqOver5 := LeaveRequest{Days: 6, Status: StatusApproved}
	if !reqOver5.NeedsPreparation() {
		t.Errorf("expected NeedsPreparation() to be true for 6 days, got false")
	}
}
```

**Kriteria penerimaan:**

- NeedsPreparation() mengembalikan false ketika Days < 5
- NeedsPreparation() mengembalikan true ketika Days >= 5 (tepat pada 5 dan di atas 5)

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S16. Uji alur service ReturnInventory untuk pengembalian inventaris

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S14

Tambahkan unit test TestReturnInventory di backend/internal/leave/application/service_test.go untuk memverifikasi alur ReturnInventory: sukses menyimpan barang inventaris dengan trace domain.TraceInventory (LV-027), penolakan jika pemohon bukan pemilik pengajuan (ErrForbidden), penolakan jika status belum disetujui (ErrNotApproved), dan penolakan jika deskripsi kosong atau melebihi 200 karakter.

**Alasan:** Memenuhi checklist test.flow untuk C4 dengan memastikan transisi, otorisasi aktor, dan kasus kegagalan teruji di lapisan usecase/service.

```go
func TestReturnInventory(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	err := svc.ReturnInventory(context.Background(), "e-rina", created.ID, ReturnInventoryInput{Items: "Laptop Lenovo"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	lastEvent := store.Log[len(store.Log)-1]
	if lastEvent.Trace != domain.TraceInventory {
		t.Fatalf("expected trace %s, got %s", domain.TraceInventory, lastEvent.Trace)
	}

	errForbidden := svc.ReturnInventory(context.Background(), "e-dimas", created.ID, ReturnInventoryInput{Items: "Laptop"})
	if !errors.Is(errForbidden, domain.ErrForbidden) {
		t.Fatalf("expected ErrForbidden, got %v", errForbidden)
	}
}
```

**Kriteria penerimaan:**

- Aktor pemilik request yang approved berhasil melakukan ReturnInventory dan menghasilkan log trace domain.TraceInventory (LV-027)
- Aktor lain yang bukan pemohon ditolak dengan domain.ErrForbidden
- Input barang kosong atau lebih dari 200 karakter menghasilkan error validasi yang sesuai

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S17. Uji endpoint HTTP pengembalian barang inventaris

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S14

Tambahkan fungsi pengujian TestReturnInventoryEndpoint di backend/internal/leave/adapter/http/handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/inventory-return, memastikan respons 200 OK jika valid, dan penolakan Bad Request jika payload kosong atau tidak valid.

**Alasan:** Memenuhi checklist test.flow pada lapisan adapter HTTP untuk memastikan request, header otorisasi X-Actor-Id, body JSON, dan error HTTP mapping ditangani dengan benar.

```go
func TestReturnInventoryEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/inventory-return", "e-rina", `{"items":"Laptop ThinkPad"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["ok"] != true {
		t.Fatalf("return inventory failed: code %d, body %v", code, body)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/inventory-return", "e-rina", `{"items":""}`)
	if code != http.StatusBadRequest {
		t.Fatalf("expected 400 for empty items, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/inventory-return mengembalikan 200 OK beserta { ok: true } saat input valid
- POST /api/v1/leave-requests/{id}/inventory-return mengembalikan 400 Bad Request saat payload items kosong

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S18. Uji komponen antarmuka InventoryReturnForm

**CREATE** `frontend/features/leave/inventory-return-form.test.tsx` · `InventoryReturnFormTest` · disimpulkan · 100%

Bergantung pada: S14

Buat file pengujian baru frontend/features/leave/inventory-return-form.test.tsx untuk memvalidasi interaksi formulir pengembalian barang: menampilkan input textarea dan tombol simpan, validasi deskripsi kosong atau melebihi 200 karakter di sisi klien, pemanggilan fungsi API returnInventory, dan trigger callback onSubmitted.

**Alasan:** Memenuhi checklist test.ui untuk aktivitas baru LV-027 (Kembalikan barang inventaris) sesuai panduan komponen test.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { InventoryReturnForm } from "./inventory-return-form";

afterEach(() => vi.restoreAllMocks());

describe("InventoryReturnForm", () => {
  it("submits returned items and calls onSubmitted", async () => {
    const spy = vi.spyOn(api, "returnInventory").mockResolvedValue({ ok: true });
    const onSubmitted = vi.fn();
    render(<InventoryReturnForm actorId="e-rina" requestId="r1" onSubmitted={onSubmitted} />);

    const input = screen.getByLabelText(/Daftar barang inventaris/i);
    await userEvent.type(input, "Laptop kantor dan monitor");
    await userEvent.click(screen.getByRole("button", { name: /Simpan/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { items: "Laptop kantor dan monitor" });
    expect(onSubmitted).toHaveBeenCalled();
  });

  it("prevents submission if items text exceeds 200 characters", async () => {
    const spy = vi.spyOn(api, "returnInventory");
    render(<InventoryReturnForm actorId="e-rina" requestId="r1" onSubmitted={vi.fn()} />);

    const input = screen.getByLabelText(/Daftar barang inventaris/i);
    await userEvent.type(input, "a".repeat(201));
    await userEvent.click(screen.getByRole("button", { name: /Simpan/i }));

    expect(spy).not.toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Form merender elemen textarea dan tombol simpan dengan label yang sesuai
- Form memanggil api.returnInventory dengan actorId, requestId, dan items yang benar saat disubmit
- Callback onSubmitted dipanggil setelah pengiriman berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S19. Uji alur service DelegateEmail untuk pengalihan surel

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S14

Tambahkan unit test TestDelegateEmail di backend/internal/leave/application/service_test.go untuk memvalidasi pendelegasian surel kantor: sukses pendelegasian ke karyawan lain dengan trace domain.TraceEmail (LV-028), penolakan jika delegasi ditujukan ke diri sendiri (ErrSelfDelegate), penolakan jika dilakukan bukan oleh pemohon (ErrForbidden), dan penolakan jika request belum berstatus disetujui.

**Alasan:** Memenuhi checklist test.flow untuk C5 sesuai aturan BPMN bahwa surel dialihkan ke satu karyawan lain dan bukan pemohon itu sendiri.

```go
func TestDelegateEmail(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	errSelf := svc.DelegateEmail(context.Background(), "e-rina", created.ID, DelegateEmailInput{DelegateID: "e-rina"})
	if !errors.Is(errSelf, domain.ErrSelfDelegate) {
		t.Fatalf("expected ErrSelfDelegate, got %v", errSelf)
	}

	err := svc.DelegateEmail(context.Background(), "e-rina", created.ID, DelegateEmailInput{DelegateID: "e-dimas"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	lastEvent := store.Log[len(store.Log)-1]
	if lastEvent.Trace != domain.TraceEmail {
		t.Fatalf("expected trace %s, got %s", domain.TraceEmail, lastEvent.Trace)
	}
}
```

**Kriteria penerimaan:**

- Pendelegasian surel ke diri sendiri mengembalikan domain.ErrSelfDelegate
- Pendelegasian surel ke karyawan lain berhasil dan mencatat event trace domain.TraceEmail (LV-028)
- Aktor bukan pemohon ditolak dengan domain.ErrForbidden

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S20. Uji komponen antarmuka LeaveEmailDelegateForm

**CREATE** `frontend/features/leave/leave-email-delegate-form.test.tsx` · `LeaveEmailDelegateFormTest` · disimpulkan · 100%

Bergantung pada: S14

Buat file pengujian frontend/features/leave/leave-email-delegate-form.test.tsx untuk memvalidasi komponen LeaveEmailDelegateForm: memfilter daftar karyawan sehingga pemohon (actorId) tidak tersedia sebagai opsi target delegasi, melakukan submit dengan memanggil api.delegateEmail, serta memanggil callback onSubmitted.

**Alasan:** Memenuhi checklist test.ui untuk aktivitas baru LV-028 (Alihkan surel kantor) dengan memastikan aturan bisnis 'surel dialihkan ke satu karyawan lain, bukan pemohon' terlindungi di UI.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveEmailDelegateForm } from "./leave-email-delegate-form";

const mockEmployees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  { id: "e-budi", name: "Budi", role: "MANAGER" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveEmailDelegateForm", () => {
  it("does not list the actor themselves in the select options", () => {
    render(
      <LeaveEmailDelegateForm actorId="e-rina" requestId="r1" employees={mockEmployees} onSubmitted={vi.fn()} />
    );
    expect(screen.queryByText(/Rina/i)).not.toBeInTheDocument();
    expect(screen.getByText(/Dimas/i)).toBeInTheDocument();
  });

  it("submits the chosen delegate to the API", async () => {
    const spy = vi.spyOn(api, "delegateEmail").mockResolvedValue({ ok: true });
    const onSubmitted = vi.fn();
    render(
      <LeaveEmailDelegateForm actorId="e-rina" requestId="r1" employees={mockEmployees} onSubmitted={onSubmitted} />
    );

    await userEvent.selectOptions(screen.getByLabelText(/Karyawan pengganti/i), "e-dimas");
    await userEvent.click(screen.getByRole("button", { name: /Simpan|Alihkan/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { delegateEmployeeId: "e-dimas" });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Pilihan dropdown tidak memuat pemohon (actorId)
- Memanggil api.delegateEmail dengan actorId, requestId, dan delegateEmployeeId yang dipilih
- Callback onSubmitted dieksekusi setelah pengalihan berhasil disimpan

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `state.guard`: tidak berlaku (Proyek belum memiliki layer state terpisah (state folder belum ada), dan transisi alur ditangani langsung di domain logic.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `ui.decision`: tidak berlaku (Cabang 'Cuti 5 hari atau lebih?' dievaluasi otomatis oleh sistem berdasarkan data pengajuan yang tersimpan (lama_cuti), bukan dipilih secara manual oleh pengguna di UI.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `api.decision`: tidak berlaku (Keputusan 'Cuti 5 hari atau lebih?' merupakan kondisi berbasis data (lama_cuti >= 5) yang ditentukan oleh sistem, bukan parameter keputusan dari request API manajer.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `test.branches`: ditangani (S15)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `ui.decision`: tidak berlaku (Keputusan percabangan 'Cuti 5 hari atau lebih?' dievaluasi secara otomatis oleh sistem berdasarkan data lama cuti (lama_cuti >= 5) yang tersimpan pada pengajuan, bukan dipilih secara manual oleh pengguna melalui UI.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.decision`: tidak berlaku (Percabangan ini dihitung secara internal oleh sistem dari data durasi cuti yang sudah ada, sehingga tidak memerlukan penambahan nilai parameter keputusan baru pada endpoint API peninjauan cuti.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.branches`: ditangani (S15)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `state.guard`: tidak berlaku (Perubahan C3 adalah gateway inklusif (OR) 'Karyawan memilih persiapan yang perlu ia lakukan, paling sedikit satu' yang pemilihannya dilakukan secara manual oleh karyawan (bukan evaluasi data otomatis oleh sistem dari data yang sudah ada). Penanganan guard/validasi input pilihan karyawan berada pada usecase aktivitas terkait C4 dan C5.)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: tidak berlaku (Percabangan inklusif persiapan cuti (LV-027 dan LV-028) ditangani langsung pada usecase aktivitas C4 ('Kembalikan barang inventaris') dan C5 ('Alihkan surel kantor'), bukan pada gateway pemisah tanpa aksi mandiri.)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `ui.outcome`: tidak berlaku (Pemilihan opsi persiapan cuti oleh karyawan (kembalikan barang inventaris dan/atau alihkan surel kantor) ditampilkan pada form atau UI tugas persiapan terkait C4 dan C5, bukan pada langkah gateway ini sendiri.)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `api.decision`: tidak berlaku (Opsi persiapan cuti dikirimkan melalui payload permintaan API pada aktivitas persiapan terkait (C4 dan C5), tidak ada endpoint mandiri untuk gateway perantara ini.)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `test.branches`: tidak berlaku (Pengujian skenario pemilihan cabang persiapan (ada inventaris, perlu alih surel, atau keduanya) diuji pada pengujian tugas C4 dan C5.)
- `ACTIVITY_ADDED:LV-027` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-027` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-027` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-027` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-027` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-027` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-027` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-027` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-027` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-027` `test.flow`: ditangani (S16, S17)
- `ACTIVITY_ADDED:LV-027` `test.ui`: ditangani (S18)
- `ACTIVITY_ADDED:LV-028` `ui.screen`: ditangani (S10, S12)
- `ACTIVITY_ADDED:LV-028` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-028` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-028` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-028` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-028` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-028` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-028` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-028` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-028` `test.flow`: ditangani (S19)
- `ACTIVITY_ADDED:LV-028` `test.ui`: ditangani (S20)

## Asumsi

- Untuk cuti dengan durasi kurang dari 5 hari (cabang 'Tidak'), pengajuan langsung berstatus APPROVED dan dapat dilihat oleh pemohon pada daftar pengajuan tanpa melalui tugas persiapan.
- Perhitungan lama_cuti menggunakan nilai field days yang sudah tersimpan pada entitas LeaveRequest saat pengajuan.
- Pilihan persiapan cuti dilakukan oleh pemohon setelah cuti berdurasi 5 hari atau lebih disetujui, dan divalidasi minimal memilih salah satu dari opsi yang tersedia sesuai catatan diagram.
- Pengembalian barang inventaris dilakukan setelah cuti disetujui (>= 5 hari) dan karyawan memilih cabang pengembalian inventaris.
- Data teks inventaris disimpan langsung pada relasi leave_requests atau tabel terkait dalam batas 200 karakter.
- Karyawan target pengalihan surel dipilih dari daftar karyawan aktif yang disediakan oleh endpoint GET /api/v1/employees.
- Tugas ini hanya dapat dilakukan oleh pemohon cuti yang bersangkutan setelah cuti disetujui dan memenuhi percabangan persiapan.

## Risiko

- Apakah persiapan cuti ('Kembalikan barang inventaris' dan 'Alihkan surel kantor') harus mengubah status pengajuan cuti menjadi status tersendiri (misalnya 'PREPARING'), atau tetap 'APPROVED' hingga persiapan selesai?
- Apakah penyelesaian persiapan cuti harus membatasi akses melihat keputusan akhir pada 'Lihat keputusan cuti' sebelum seluruh persiapan yang dipilih karyawan selesai?
- BPMN menyebutkan karyawan memilih minimal satu persiapan ketika cuti >= 5 hari, namun tidak ada status terpisah (misalnya PENDING_PREPARATION) pada baseline sehingga status tetap APPROVED saat persiapan berlangsung.
- Apakah karyawan diwajibkan menyelesaikan kedua persiapan (inventaris dan delegasi surel) atau cukup salah satu sebelum cuti dianggap tuntas belum secara eksplisit memblokir status akhir di backend; saat ini UI menampilkan form keduanya secara inklusif jika belum diisi.
- Jika test double leavetest.Store belum mengimplementasikan method SavePreparation dari interface Store, kompilasi unit test di application/service_test.go dan adapter/http/handler_test.go akan gagal hingga implementasi dummy SavePreparation ditambahkan pada leavetest/store.go.
- BPMN menyebutkan bahwa karyawan memilih persiapan yang perlu dilakukan paling sedikit satu saat cuti >= 5 hari. Saat ini sistem memfasilitasi pelaksanaan tugas persiapan inventaris dan surel secara inklusif langsung pada permintaan yang disetujui, namun jika diperlukan gerbang pilihan (choice step) eksplisit sebelum tugas persiapan dapat diisi, hal tersebut perlu dikonfirmasi pada spesifikasi BPMN.
- Jika tidak ada mekanisme pelacakan status bahwa semua persiapan yang dipilih telah selesai, antarmuka pengguna tidak dapat menentukan kapan alur persiapan selesai dan kapan pengajuan dapat melanjutkan ke tahap berikutnya (R2 -> R4).

## Temuan reviewer lain

- **medium** (S10): Pada komponen LeaveWorkspace (S10), kedua form (InventoryReturnForm dan LeaveEmailDelegateForm) ditampilkan sekaligus tanpa opsi pemilihan persiapan terlebih dahulu, yang berpotensi memaksa karyawan mengisi keduanya meskipun BPMN menyatakan gateway inklusif di mana karyawan memilih persiapan yang perlu dilakukan (bisa salah satu atau keduanya).

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::NeedsPreparation`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SavePreparation`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::returnInventory`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestReturnInventory`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestDelegateEmail`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestReturnInventoryEndpoint`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 135123 tokens · 154 s
