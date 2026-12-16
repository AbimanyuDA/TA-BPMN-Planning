# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:23 UTC

## Ringkasan

Rencana menambahkan alur persiapan cuti jika durasi cuti 5 hari atau lebih setelah disetujui, mencakup tugas pengembalian inventaris kantor (LV-027) dan pengalihan surel (LV-028). Rencana menyediakan migrasi skema database, pembaruan domain model, use case service, API handler, antarmuka pengguna, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE`: "Catat cuti disetujui" gained the outcome "Tidak" leading to an invisible skip path.
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT`: "Catat cuti disetujui" gained the outcome "Ya" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT`: New decision after an invisible stack task: when ada_inventaris goes to "Kembalikan barang inventaris"; when perlu_alih_surel goes to "Alihkan surel kantor".
- `ACTIVITY_ADDED:LV-027`: Added "Kembalikan barang inventaris" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-028`: Added "Alihkan surel kantor" (Karyawan) on a branch of a decision.
- `SUCCESSOR_REMOVED:LV-003>LV-007`: "Catat cuti disetujui" no longer leads to "Lihat keputusan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Item checklist style.screen untuk aktivitas LV-027 ('Kembalikan barang inventaris') belum ditangani oleh langkah mana pun dan tercatat di 'Checklist items no step addresses'. Komponen styling untuk layar/komponen LV-027 harus diakomodasi secara eksplisit dalam langkah rencana.
- **Temuan review**: Gateway inklusif [R1] (C3) mewajibkan karyawan memilih paling sedikit satu opsi persiapan ('ada_inventaris' dan/atau 'perlu_alih_surel'), dan gateway [R2] harus menunggu semua persiapan yang dipilih selesai sebelum berlanjut ke 'Lihat keputusan cuti'. Rencana implementasi saat ini belum memiliki mekanisme atau state di domain/usecase untuk melacak opsi persiapan apa saja yang dipilih karyawan dan memvalidasi bahwa minimal satu persiapan dipilih serta semua pilihan telah diselesaikan.
- **Belum ada langkahnya**: Styles for that screen, reusing existing components and tokens (untuk: Added "Kembalikan barang inventaris" (Karyawan) on a branch of a decision.)
- **Perlu dikonfirmasi**: Kapan dan di mana karyawan memilih persiapan cuti (apakah saat pengajuan awal, atau setelah cuti disetujui jika lama_cuti >= 5)?
- **Perlu dikonfirmasi**: Apakah pengembalian barang inventaris boleh diserahkan/dikosongkan jika karyawan ternyata tidak membawa barang kantor apa pun, ataukah teks pengembalian wajib bernilai minimal 1 karakter?
- **Perlu dikonfirmasi**: Apakah pengalihan surel memerlukan sistem notifikasi surel terintegrasi ke karyawan yang ditunjuk, atau hanya sekadar pencatatan di dalam sistem Simple Cuti?
- **Perlu dikonfirmasi**: Bagaimana mekanisme pemilihan antara 'Kembalikan barang inventaris' dan 'Alihkan surel kantor' (gateway OR) direpresentasikan dalam UI pemohon sebelum tugas LV-028 aktif?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S4 | - | S13 |
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S4 | - | S13 |
| Kembalikan barang inventaris · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10 | S14, S15, S16, S17 |
| Alihkan surel kantor · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11, S12 | S14, S15, S16, S18 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom persiapan dan sesuaikan check constraint status cuti

**CREATE** `backend/migrations/000003_handover_preparation.up.sql` · disimpulkan · 95%

Buat migrasi SQL baru untuk memperbarui constraint status pada tabel `leave_requests` agar mendukung status persiapan cuti jika diperlukan, menambahkan kolom `inventory_returned` bertipe TEXT dengan batasan maksimal 200 karakter, dan menambahkan kolom `delegate_employee_id` bertipe TEXT sebagai foreign key ke tabel `employees`.

**Alasan:** Perubahan C4 membutuhkan penyimpanan data pengembalian inventaris (maks 200 karakter), C5 membutuhkan referensi karyawan delegasi penerima pengalihan surel, dan C1/C2 menentukan alur persiapan cuti ketika durasi cuti 5 hari atau lebih.

```sql
ALTER TABLE leave_requests
    ADD COLUMN inventory_returned TEXT CHECK (inventory_returned IS NULL OR char_length(inventory_returned) <= 200),
    ADD COLUMN delegate_employee_id TEXT REFERENCES employees (id);

ALTER TABLE leave_requests
    ADD CONSTRAINT check_delegate_not_applicant CHECK (delegate_employee_id IS NULL OR delegate_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_preparation.up.sql berhasil dieksekusi tanpa error.
- Kolom `inventory_returned` menolak teks dengan panjang lebih dari 200 karakter.
- Kolom `delegate_employee_id` memiliki foreign key constraint ke tabel `employees` dan menolak jika nilainya sama dengan `employee_id`.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Hapus kolom persiapan dan constraint terkait dari tabel leave_requests

**CREATE** `backend/migrations/000003_handover_preparation.down.sql` · disimpulkan · 95%

Buat migrasi rollback SQL untuk menghapus constraint check_delegate_not_applicant, kolom `delegate_employee_id`, dan kolom `inventory_returned` dari tabel `leave_requests`.

**Alasan:** Setiap migrasi up harus memiliki padanan down yang ekuivalen untuk menjaga konsistensi pengelolaan skema basis data.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_delegate_not_applicant,
    DROP COLUMN IF EXISTS delegate_employee_id,
    DROP COLUMN IF EXISTS inventory_returned;
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_preparation.down.sql berhasil mengeksekusi rollback dan mengembalikan skema leave_requests ke versi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui pemindaian kueri dan tambahkan method penyimpan persiapan cuti pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Modifikasi kueri scan SELECT pada Store untuk membaca field baru `inventory_returned` dan `delegate_employee_id`. Tambahkan method transaksi baru (misal `SavePreparation`) yang mengupdate kolom `inventory_returned` dan/atau `delegate_employee_id` serta mencatat audit trail ke tabel `leave_events`.

**Alasan:** Data pengembalian inventaris dan delegasi surel yang disimpan oleh user task LV-027 dan LV-028 harus dapat dipersistensikan ke basis data dan dicatat event-nya sesuai konvensi Store.

```go
func (s Store) SavePreparation(ctx context.Context, id string, inventory string, delegateID string, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET inventory_returned = COALESCE(NULLIF($2, ''), inventory_returned),
    delegate_employee_id = COALESCE(NULLIF($3, ''), delegate_employee_id)
WHERE id::text = $1`, id, inventory, delegateID)
		if err != nil {
			return fmt.Errorf("save preparation: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "PREPARATION_RECORDED", map[string]any{"inventory": inventory, "delegate": delegateID})
	})
}
```

**Kriteria penerimaan:**

- Method SavePreparation mengupdate `inventory_returned` dan `delegate_employee_id` untuk ID permintaan cuti terkait.
- Insert event ke `leave_events` berhasil dilakukan dalam satu transaksi bersama update `leave_requests`.
- Fungsi query pemindaian request berhasil membaca nilai `inventory_returned` dan `delegate_employee_id` yang tersimpan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:43-51` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui entitas domain LeaveRequest dengan konstanta trace, error validasi, dan method persiapan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 98%

Bergantung pada: S1, S2, S3

Tambahkan konstanta trace `TraceInventory = "LV-027"` dan `TraceDelegateEmail = "LV-028"`, serta batas `MaxInventoryLength = 200`. Definisikan error domain `ErrInventoryTooLong`, `ErrSelfDelegation`, dan `ErrDelegateRequired`. Tambahkan field `InventoryReturned string` dan `DelegateEmployeeID string` pada struct `LeaveRequest`. Buat helper method `RequiresPreparation() bool` untuk memeriksa kondisi `Days >= 5`. Tambahkan method domain `ReturnInventory(actor Employee, inventory string) error` untuk memvalidasi bahwa hanya pemohon yang dapat mengembalikan barang inventaris dan panjang catatan tidak boleh kosong serta maksimal 200 karakter. Tambahkan juga method `DelegateEmail(actor Employee, delegate Employee) error` yang memastikan delegasi hanya dapat dilakukan oleh pemohon, delegate ID tidak kosong, dan tidak didelegasikan ke diri sendiri.

**Alasan:** Sesuai keputusan BPMN untuk LV-027 dan LV-028 serta aturan perutean C1, C2, C4, C5, persiapan keberangkatan hanya relevan bila cuti >= 5 hari. Domain harus memvalidasi kepemilikan oleh aktor, batas 200 karakter untuk pengembalian barang, dan larangan alih surel ke diri sendiri.

```go
const (
	TraceInventory     = "LV-027"
	TraceDelegateEmail = "LV-028"
	MaxInventoryLength = 200
)

var (
	ErrInventoryTooLong = errors.New("catatan inventaris maksimal 200 karakter")
	ErrSelfDelegation   = errors.New("surel tidak boleh dialihkan ke pemohon sendiri")
	ErrDelegateRequired = errors.New("karyawan pengganti wajib dipilih")
)

func (r LeaveRequest) RequiresPreparation() bool {
	return r.Days >= 5
}

func (r LeaveRequest) ReturnInventory(actor Employee, text string) error {
	if actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	trimmed := strings.TrimSpace(text)
	if len([]rune(trimmed)) > MaxInventoryLength {
		return ErrInventoryTooLong
	}
	return nil
}

func (r LeaveRequest) DelegateEmail(actor Employee, delegate Employee) error {
	if actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	if delegate.ID == "" {
		return ErrDelegateRequired
	}
	if delegate.ID == actor.ID {
		return ErrSelfDelegation
	}
	return nil
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki field InventoryReturned dan DelegateEmployeeID
- RequiresPreparation() menghasilkan true jika Days >= 5 dan false jika Days < 5
- ReturnInventory mengembalikan ErrForbidden jika actor.ID != EmployeeID
- ReturnInventory mengembalikan ErrInventoryTooLong jika panjang teks > 200 karakter
- DelegateEmail mengembalikan ErrSelfDelegation jika delegate.ID == actor.ID

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Perbarui interface Store dan implementasikan use case ReturnInventory serta DelegateEmail di Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 98%

Bergantung pada: S1, S2, S3

Perbarui interface `Store` dengan menambahkan `SavePreparation(ctx context.Context, id string, inventory string, delegateID string, actorID string, trace string) error`. Implementasikan method `ReturnInventory(ctx context.Context, actorID, reqID, inventory string) error` dan `DelegateEmail(ctx context.Context, actorID, reqID, delegateID string) error` pada `Service`. Masing-masing method memverifikasi aktor melalui `s.actor(ctx, actorID)`, mengambil data permintaan melalui `s.Store.Request(ctx, reqID)`, mengeksekusi validasi domain (`ReturnInventory` atau `DelegateEmail`), dan meneruskan penyimpanan ke `s.Store.SavePreparation` dengan menyertakan kode trace audit yang sesuai (`domain.TraceInventory` untuk LV-027 atau `domain.TraceDelegateEmail` untuk LV-028).

**Alasan:** Menghubungkan adapter HTTP dan penyimpanan database untuk menyelesaikan aktivitas LV-027 (Kembalikan barang inventaris) dan LV-028 (Alihkan surel kantor) sesuai dengan kontrak Store.

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SavePreparation(ctx context.Context, id string, inventory string, delegateID string, actorID string, trace string) error
}

func (s Service) ReturnInventory(ctx context.Context, actorID, reqID, inventory string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	req, err := s.Store.Request(ctx, reqID)
	if err != nil {
		return err
	}
	if err := req.ReturnInventory(actor, inventory); err != nil {
		return err
	}
	return s.Store.SavePreparation(ctx, reqID, strings.TrimSpace(inventory), "", actor.ID, domain.TraceInventory)
}

func (s Service) DelegateEmail(ctx context.Context, actorID, reqID, delegateID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	delegate, err := s.Store.Employee(ctx, delegateID)
	if err != nil {
		return err
	}
	req, err := s.Store.Request(ctx, reqID)
	if err != nil {
		return err
	}
	if err := req.DelegateEmail(actor, delegate); err != nil {
		return err
	}
	return s.Store.SavePreparation(ctx, reqID, "", delegate.ID, actor.ID, domain.TraceDelegateEmail)
}
```

**Kriteria penerimaan:**

- Interface Store memuat deklarasi SavePreparation yang cocok dengan postgres.Store
- ReturnInventory memvalidasi actor dan memanggil Store.SavePreparation dengan TraceInventory (LV-027)
- DelegateEmail memvalidasi actor dan delegate, lalu memanggil Store.SavePreparation dengan TraceDelegateEmail (LV-028)
- Mengembalikan error jika aktor atau delegasi tidak ditemukan

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:56-71` (baseline)

#### S6. Daftarkan rute endpoint HTTP persiapan cuti dan pemetaan error domain

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 97%

Bergantung pada: S4, S5

Di dalam method `Register(mux *http.ServeMux)`, daftarkan rute baru `POST /api/v1/leave-requests/{id}/inventory` ke handler `returnInventory` (LV-027) dan `POST /api/v1/leave-requests/{id}/delegate-email` ke handler `delegateEmail` (LV-028). Tambahkan entri baru ke slice `failures` untuk memetakan `domain.ErrInventoryTooLong`, `domain.ErrSelfDelegation`, dan `domain.ErrDelegateRequired` ke HTTP 400 Bad Request. Buat handler method `returnInventory` untuk mendekode body JSON `{ "inventory": string }` dan handler method `delegateEmail` untuk mendekode `{ "delegateEmployeeId": string }`. Kedua handler memanggil method service terkait dan merespons dengan HTTP 200 `{ "ok": true }` bila berhasil.

**Alasan:** Menyediakan endpoint RESTful bagi antarmuka pengguna untuk menyelesaikan persiapan inventaris dan alih surel dengan validasi status HTTP yang tepat.

```go
// Register mux routes:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/inventory", h.returnInventory)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate-email", h.delegateEmail)

// Pada slice failures:
// {domain.ErrInventoryTooLong, http.StatusBadRequest, problem{"INVENTORY_TOO_LONG", "Barang yang dikembalikan maksimal 200 karakter."}},
// {domain.ErrSelfDelegation, http.StatusBadRequest, problem{"SELF_DELEGATION", "Surel tidak boleh dialihkan ke pemohon sendiri."}},
// {domain.ErrDelegateRequired, http.StatusBadRequest, problem{"DELEGATE_REQUIRED", "Karyawan pengganti wajib dipilih."}},

func (h Handler) returnInventory(w http.ResponseWriter, r *http.Request) {
	var in struct{ Inventory string `json:"inventory"` }
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.ReturnInventory(r.Context(), actor(r), r.PathValue("id"), in.Inventory); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}

func (h Handler) delegateEmail(w http.ResponseWriter, r *http.Request) {
	var in struct{ DelegateEmployeeID string `json:"delegateEmployeeId"` }
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.DelegateEmail(r.Context(), actor(r), r.PathValue("id"), in.DelegateEmployeeID); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/inventory mengembalikan HTTP 200 jika input valid
- POST /api/v1/leave-requests/{id}/inventory mengembalikan HTTP 400 jika teks inventaris lebih dari 200 karakter
- POST /api/v1/leave-requests/{id}/delegate-email mengembalikan HTTP 400 jika delegateEmployeeId sama dengan actor
- Kedua endpoint mengembalikan HTTP 403 Forbidden jika dipanggil oleh user yang bukan pemohon cuti

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S7. Tambahkan fungsi client API returnInventory dan delegateEmail serta perbarui tipe LeaveRequest

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 99%

Bergantung pada: S4, S5

Perbarui type/interface `LeaveRequest` di `frontend/lib/api.ts` dengan field opsional `inventoryReturned?: string | null` dan `delegateEmployeeId?: string | null`. Tambahkan fungsi API helper `returnInventory(actorId: string, requestId: string, inventory: string): Promise<{ ok: boolean }>` dan `delegateEmail(actorId: string, requestId: string, delegateEmployeeId: string): Promise<{ ok: boolean }>` yang memanggil backend melalui helper `api<T>` dengan metode POST.

**Alasan:** Dibutuhkan oleh komponen UI form persiapan (InventoryReturnForm dan LeaveEmailDelegationModal) untuk melakukan pengiriman data pengembalian inventaris dan alih surel ke backend.

```ts
/** LV-027 Kembalikan barang inventaris */
export function returnInventory(actorId: string, requestId: string, inventory: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${requestId}/inventory`, actorId, {
    method: "POST",
    body: JSON.stringify({ inventory }),
  });
}

/** LV-028 Alihkan surel kantor */
export function delegateEmail(actorId: string, requestId: string, delegateEmployeeId: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${requestId}/delegate-email`, actorId, {
    method: "POST",
    body: JSON.stringify({ delegateEmployeeId }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi returnInventory mengirimkan POST ke /leave-requests/${requestId}/inventory dengan payload { inventory }
- Fungsi delegateEmail mengirimkan POST ke /leave-requests/${requestId}/delegate-email dengan payload { delegateEmployeeId }
- Tipe LeaveRequest menyertakan field inventoryReturned dan delegateEmployeeId

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Buat komponen InventoryReturnForm untuk pengembalian barang inventaris

**CREATE** `frontend/features/leave/inventory-return-form.tsx` · `InventoryReturnForm` · disimpulkan · 98%

Bergantung pada: S6, S7

Implementasikan komponen formulir LV-027 bagi pemohon untuk mencatat pengembalian barang inventaris. Formulir ini membatasi input teks maksimal 200 karakter, menampilkan hitungan karakter, memvalidasi input tidak kosong atau melebihi batas, dan mengirim payload ke backend melalui fungsi returnInventory(actorId, request.id, inventory). Saat berhasil, panggil callback onSubmitted.

**Alasan:** Sesuai aktivitas baru LV-027 ('Kembalikan barang inventaris'), karyawan yang cutinya >= 5 hari dan memiliki inventaris wajib menuliskan rincian pengembalian inventaris dengan batas maksimal 200 karakter.

```tsx
import { useState, type FormEvent } from "react";
import { returnInventory, APIError, type LeaveRequest } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  onSubmitted: () => void;
}

export function InventoryReturnForm({ actorId, request, onSubmitted }: Props) {
  const [inventory, setInventory] = useState(request.inventoryReturned ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (inventory.trim().length > 200) {
      setError("Barang yang dikembalikan maksimal 200 karakter.");
      return;
    }
    setBusy(true);
    try {
      await returnInventory(actorId, request.id, inventory);
      onSubmitted();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan pengembalian inventaris.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card leave-preparation-card" onSubmit={submit}>
      <h3>Kembalikan barang inventaris</h3>
      <p className="leave-muted">Cuti: {request.days} hari. Tuliskan barang yang diserahkan (maks 200 karakter).</p>
      <label htmlFor={`inventory-${request.id}`}>Daftar barang</label>
      <textarea
        id={`inventory-${request.id}`}
        rows={2}
        maxLength={200}
        value={inventory}
        onChange={(e) => setInventory(e.target.value)}
        placeholder="Contoh: Laptop kantor seri X dan kartu akses"
        required
      />
      <div className="leave-form__footer">
        <small className="leave-muted">{inventory.length}/200 karakter</small>
        <button type="submit" disabled={busy} className="leave-btn-primary">
          {busy ? "Menyimpan..." : "Simpan Pengembalian"}
        </button>
      </div>
      {error && <p className="leave-error" role="alert">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender textarea dengan batas maxLength 200 dan indikator panjang karakter.
- Mengirim data inventaris menggunakan fungsi client returnInventory saat disubmit.
- Menampilkan pesan error jika terjadi kegagalan atau validasi panjang karakter terlanggar.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Tampilkan bagian persiapan cuti di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 96%

Bergantung pada: S6, S7

Perbarui LeaveWorkspace untuk menyertakan bagian persiapan cuti bagi karyawan jika ada pengajuan cuti berstatus 'APPROVED' dengan durasi >= 5 hari. Hubungkan komponen InventoryReturnForm dan modal LeaveEmailDelegationModal ke data permintaan cuti tersebut, serta lakukan reload() data setelah pengisian selesai.

**Alasan:** Setelah cuti 5 hari atau lebih disetujui, alur BPMN mengarahkan pemohon untuk melakukan persiapan cuti (pengembalian inventaris dan/atau pengalihan surel kantor).

```tsx
import { InventoryReturnForm } from "./inventory-return-form";
import { LeaveEmailDelegationModal } from "./leave-email-delegation-modal";

// di dalam LeaveWorkspace:
  const [delegatingRequest, setDelegatingRequest] = useState<LeaveRequest | null>(null);
  const preparations = requests.filter(
    (r) => r.employeeId === actorId && r.status === "APPROVED" && r.days >= 5
  );

  // Pada render JSX:
  {!manager && preparations.length > 0 && (
    <section className="leave-preparations" aria-label="Persiapan Cuti">
      <h2>Persiapan Cuti (≥ 5 hari)</h2>
      {preparations.map((req) => (
        <div key={req.id} className="leave-prep-item">
          <InventoryReturnForm actorId={actorId} request={req} onSubmitted={reload} />
          <div className="leave-card leave-prep-action">
            <h4>Pengalihan Surel</h4>
            <p className="leave-muted">
              {req.delegateEmployeeId ? `Surel dialihkan ke karyawan ID: ${req.delegateEmployeeId}` : "Belum dialihkan"}
            </p>
            <button type="button" className="leave-btn-secondary" onClick={() => setDelegatingRequest(req)}>
              {req.delegateEmployeeId ? "Ubah Penerima Surel" : "Alihkan Surel Kantor"}
            </button>
          </div>
        </div>
      ))}
    </section>
  )}
  {delegatingRequest && (
    <LeaveEmailDelegationModal
      actorId={actorId}
      request={delegatingRequest}
      employees={employees}
      onClose={() => setDelegatingRequest(null)}
      onSubmitted={() => {
        setDelegatingRequest(null);
        reload();
      }}
    />
  )}
```

**Kriteria penerimaan:**

- Bagian persiapan cuti hanya muncul untuk pemohon ketika pengajuan disetujui (APPROVED) dan durasi cuti >= 5 hari.
- Tombol delegasi membuka modal LeaveEmailDelegationModal dan memicu pembaruan state.
- Penyelesaian salah satu form persiapan memanggil reload() untuk memuat status terbaru.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Tampilkan kolom persiapan (inventaris dan delegasi) pada daftar pengajuan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui LeaveList untuk menampilkan ringkasan data inventaris yang dikembalikan serta keterangan pengalihan surel pada baris pengajuan cuti yang telah berstatus disetujui dan berdurasi >= 5 hari. Tambahkan kolom atau baris catatan persiapan di bawah kolom catatan/status agar karyawan pemohon dan atasan dapat melihat data persiapan cuti tersebut secara langsung.

**Alasan:** Memenuhi checklist ui.status_label untuk LV-027 dan LV-028 agar daftar 'Permintaan saya' (user task 'Lihat keputusan cuti') menampilkan status serta ringkasan data inventaris dan penerima pengalihan surel.

```tsx
// Modifikasi di tabel LeaveList (E18):
<th scope="col">Persiapan</th>

// Pada perulangan baris tbody:
<td>
  {r.days >= 5 ? (
    <div className="leave-prep-summary">
      <div><strong>Inventaris:</strong> {r.inventoryReturned || "Belum dikembalikan"}</div>
      <div><strong>Surel:</strong> {r.delegateEmployeeId ? `Dialihkan (${r.delegateEmployeeId})` : "Belum dialihkan"}</div>
    </div>
  ) : (
    <span className="leave-muted">—</span>
  )}
</td>
```

**Kriteria penerimaan:**

- Kolom persiapan menampilkan rincian barang inventaris jika r.inventoryReturned ada, atau teks 'Belum dikembalikan' jika kosong.
- Kolom persiapan menampilkan id karyawan penerima delegasi surel jika r.delegateEmployeeId ada, atau 'Belum dialihkan' jika kosong.
- Pengajuan cuti di bawah 5 hari menampilkan tanda strip ('—').

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Buat dialog modal delegasi surel kantor

**CREATE** `frontend/features/leave/leave-email-delegation-modal.tsx` · `LeaveEmailDelegationModal` · disimpulkan · 98%

Bergantung pada: S6, S7

Implementasikan komponen dialog LeaveEmailDelegationModal untuk aktivitas LV-028 ('Alihkan surel kantor'). Menampilkan daftar dropdown rekan kerja tanpa mengikutsertakan pemohon sendiri (actorId). Memvalidasi bahwa karyawan pengganti telah dipilih dan mengirimkan permintaan ke API melalui delegateEmail(actorId, request.id, delegateId). Memanggil onSubmitted saat berhasil.

**Alasan:** Sesuai aktivitas baru LV-028, karyawan pemohon harus mengalihkan surel kantor kepada satu karyawan lain selain dirinya.

```tsx
import { useState, type FormEvent } from "react";
import { delegateEmail, APIError, type Employee, type LeaveRequest } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onClose: () => void;
  onSubmitted: () => void;
}

export function LeaveEmailDelegationModal({ actorId, request, employees, onClose, onSubmitted }: Props) {
  const [delegateId, setDelegateId] = useState(request.delegateEmployeeId ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const candidates = employees.filter((e) => e.id !== actorId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!delegateId) {
      setError("Pilih karyawan penerima delegasi surel.");
      return;
    }
    setBusy(true);
    try {
      await delegateEmail(actorId, request.id, delegateId);
      onSubmitted();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengalihkan surel kantor.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="modal-title">
      <div className="leave-modal-box">
        <h3 id="modal-title">Alihkan surel kantor</h3>
        <p className="leave-muted">Pilih satu rekan kerja yang akan menerima pengalihan surel selama cuti.</p>
        <form onSubmit={submit}>
          <label htmlFor="delegate-select">Karyawan Pengganti</label>
          <select
            id="delegate-select"
            value={delegateId}
            onChange={(e) => setDelegateId(e.target.value)}
            required
          >
            <option value="">-- Pilih Karyawan --</option>
            {candidates.map((emp) => (
              <option key={emp.id} value={emp.id}>
                {emp.name} ({emp.role})
              </option>
            ))}
          </select>
          {error && <p className="leave-error" role="alert">{error}</p>}
          <div className="leave-modal-actions">
            <button type="button" className="leave-btn-secondary" onClick={onClose} disabled={busy}>
              Batal
            </button>
            <button type="submit" className="leave-btn-primary" disabled={busy}>
              {busy ? "Menyimpan..." : "Simpan Pengalihan"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Pilihan karyawan di dropdown tidak memuat ID pemohon (actorId).
- Mengirim delegateEmployeeId ke endpoint API melalui delegateEmail saat formulir disubmit.
- Menampilkan status loading dan menutup dialog saat proses selesai.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Tambahkan styling CSS untuk form persiapan, daftar ringkasan, dan dialog modal delegasi

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 98%

Bergantung pada: S9, S10, S11

Tambahkan aturan styling di file leave.css untuk kelas .leave-preparations, .leave-prep-item, .leave-prep-action, .leave-prep-summary, .leave-modal-backdrop, .leave-modal-box, .leave-modal-actions, .leave-btn-primary, dan .leave-btn-secondary menggunakan CSS variables dari globals.css.

**Alasan:** Mendukung tampilan antarmuka persiapan cuti dan modal dialog yang serasi dengan desain tema yang ada.

```css
.leave-preparations {
  display: grid;
  gap: var(--space);
  margin-bottom: var(--space);
}
.leave-prep-item {
  display: grid;
  gap: 12px;
}
.leave-prep-action {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.leave-prep-summary {
  font-size: 0.8125rem;
  line-height: 1.4;
}
.leave-btn-primary,
.leave-btn-secondary {
  padding: 8px 16px;
  border-radius: var(--radius);
  font-weight: 600;
  cursor: pointer;
  border: 1px solid transparent;
}
.leave-btn-primary {
  background: var(--color-accent);
  color: #fff;
}
.leave-btn-primary:hover {
  background: var(--color-accent-hover);
}
.leave-btn-secondary {
  background: transparent;
  border-color: var(--color-line);
  color: var(--color-ink);
}
.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 50;
}
.leave-modal-box {
  background: var(--color-surface);
  padding: 24px;
  border-radius: var(--radius);
  max-width: 440px;
  width: 90%;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
}
.leave-modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 16px;
}
```

**Kriteria penerimaan:**

- Modal backdrop menutupi layar dengan z-index yang sesuai dan latar transparan gelap.
- Semua variabel CSS memakai token desain yang ada (--radius, --space, --color-surface, --color-accent).
- Tampilan form persiapan dan ringkasan di tabel tersusun rapi.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Uji pengujian durasi cuti untuk cabang luaran persetujuan (5 hari atau lebih vs kurang dari 5 hari)

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Memperbarui atau menambahkan subtest pada domain leave_request_test.go untuk memvalidasi evaluasi kondisi 'Cuti 5 hari atau lebih?'. Memastikan pengajuan dengan durasi < 5 hari (misal 3 hari) dan >= 5 hari (misal 5 hari batas tepi) dihitung dengan benar menggunakan kedua ujung hari dan siap diteruskan ke cabang persiapan jika disetujui.

**Alasan:** Sesuai keputusan analis untuk C1 dan C2, gateway GW-LV-BERANGKAT mengevaluasi apakah lama cuti >= 5 hari atau tidak dengan batas inklusif. Pengujian domain memverifikasi bahwa perhitungan durasi cuti tepat pada batas 5 hari dan < 5 hari.

```go
func TestApproveBranchDurationCheck(t *testing.T) {
	reqUnder5, _ := NewRequest(rina, day(17), day(19), "3 hari", now)
	if reqUnder5.Days >= 5 {
		t.Fatalf("want < 5 days, got %d", reqUnder5.Days)
	}
	req5Days, _ := NewRequest(rina, day(17), day(21), "5 hari pas", now)
	if req5Days.Days < 5 {
		t.Fatalf("want >= 5 days, got %d", req5Days.Days)
	}
}
```

**Kriteria penerimaan:**

- Perhitungan durasi cuti untuk hari 17 sampai 19 menghasilkan 3 hari (< 5)
- Perhitungan durasi cuti untuk hari 17 sampai 21 menghasilkan 5 hari (>= 5, batas cabang Ya)

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S14. Implementasikan mock method SavePreparation pada leavetest.Store

**MODIFY** `backend/internal/leave/leavetest/store.go` · disimpulkan · 100%

Bergantung pada: S12

Menambahkan method SavePreparation(ctx context.Context, id string, inventory string, delegateID string, actorID string, trace string) error pada mock struct Store di leavetest agar mengimplementasikan interface application.Store yang telah diperbarui. Method ini mengupdate field InventoryReturned dan DelegateEmployeeID pada map Saved serta mencatat riwayat event ke Log.

**Alasan:** Interface application.Store diperbarui dengan method SavePreparation. Agar unit test use case dan handler HTTP yang menggunakan leavetest.NewStore() dapat berjalan dan memverifikasi log event atau perubahan data persiapan cuti, mock store perlu mengimplementasikan method tersebut.

```go
func (s *Store) SavePreparation(_ context.Context, id string, inventory string, delegateID string, _ string, trace string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	if inventory != "" {
		r.InventoryReturned = inventory
	}
	if delegateID != "" {
		r.DelegateEmployeeID = delegateID
	}
	s.Saved[id] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

**Kriteria penerimaan:**

- Store di leavetest mengimplementasikan interface application.Store secara lengkap
- Pemanggilan SavePreparation memperbarui Saved[id] dan menambahkan record Event ke slice Log

**Bukti:**

- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S15. Uji usecase ReturnInventory dan DelegateEmail pada Service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan test suite TestReturnInventory dan TestDelegateEmail di service_test.go. Menguji kasus sukses pencatatan inventaris (maks 200 karakter) dan event trace LV-027, penolakan jika aktor bukan pemohon (ErrForbidden), validasi batas maksimal karakter (> 200 karakter menghasilkan ErrInventoryTooLong). Untuk delegasi surel, menguji kasus sukses dengan trace LV-028, penolakan jika didelegasikan ke diri sendiri (ErrSelfDelegation), dan penolakan jika didelegasikan oleh bukan pemohon (ErrForbidden).

**Alasan:** Memenuhi checklist test.flow untuk C4 dan C5 pada layer usecase/application sesuai catatan BPMN bahwa pengembalian barang inventaris maksimal 200 karakter, hanya oleh karyawan pemohon, serta delegasi surel tidak boleh ke pemohon sendiri.

```go
func TestReturnInventoryAndDelegateEmail(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	err := svc.ReturnInventory(context.Background(), "e-dimas", created.ID, "Laptop")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	err = svc.ReturnInventory(context.Background(), "e-rina", created.ID, strings.Repeat("a", 201))
	if !errors.Is(err, domain.ErrInventoryTooLong) {
		t.Fatalf("want ErrInventoryTooLong, got %v", err)
	}
	if err := svc.ReturnInventory(context.Background(), "e-rina", created.ID, "Laptop & ID Card"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}

	err = svc.DelegateEmail(context.Background(), "e-rina", created.ID, "e-rina")
	if !errors.Is(err, domain.ErrSelfDelegation) {
		t.Fatalf("want ErrSelfDelegation, got %v", err)
	}
	if err := svc.DelegateEmail(context.Background(), "e-rina", created.ID, "e-dimas"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- ReturnInventory berhasil jika dipanggil oleh pemohon dengan panjang catatan <= 200 karakter dan mencatat trace LV-027
- ReturnInventory gagal dengan ErrForbidden jika dipanggil pengguna lain
- ReturnInventory gagal dengan ErrInventoryTooLong jika panjang catatan > 200 karakter
- DelegateEmail berhasil jika penerima adalah karyawan lain dan mencatat trace LV-028
- DelegateEmail gagal dengan ErrSelfDelegation jika delegateID sama dengan ID pemohon

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)

#### S16. Uji endpoint HTTP pengembalian inventaris dan delegasi surel

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan unit test handler HTTP di handler_test.go untuk menguji rute POST /api/v1/leave-requests/{id}/inventory dan POST /api/v1/leave-requests/{id}/delegate-email. Memverifikasi status HTTP 200 OK saat payload valid, HTTP 400 Bad Request saat payload melanggar validasi domain (misal inventaris > 200 karakter atau delegasi ke diri sendiri), dan HTTP 403 Forbidden saat aktor bukan pemilik pengajuan cuti.

**Alasan:** Memenuhi checklist test.flow untuk adapter HTTP sesuai spesifikasi handler baru di C4 dan C5.

```go
func TestPreparationEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/inventory", "e-dimas", `{"inventory":"Laptop"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden, got %d", code)
	}
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/inventory", "e-rina", `{"inventory":"Laptop seri 1"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d", code)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate-email", "e-rina", `{"delegateEmployeeId":"e-rina"}`)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400 Bad Request for self delegation, got %d", code)
	}
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate-email", "e-rina", `{"delegateEmployeeId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK for valid delegation, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- POST /inventory mengembalikan 200 saat aktor adalah pemohon dan input valid
- POST /inventory mengembalikan 403 jika aktor bukan pemohon
- POST /delegate-email mengembalikan 400 saat mencoba delegasi ke pemohon sendiri
- POST /delegate-email mengembalikan 200 saat mendelegasikan ke rekan kerja lain

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S17. Buat unit test komponen UI InventoryReturnForm

**CREATE** `frontend/features/leave/inventory-return-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S8, S9, S10

Menulis pengujian React Testing Library untuk komponen InventoryReturnForm. Menguji rendering elemen form (input textarea, label, batas counter karakter), pemanggilan returnInventory API dengan argumen yang tepat saat formulir dikirimkan, serta penanganan error validasi atau server.

**Alasan:** Memenuhi checklist test.ui untuk C4 dengan memverifikasi komponen input pengembalian inventaris menampilkan batas teks dan mengirimkan data secara akurat.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { InventoryReturnForm } from "./inventory-return-form";

afterEach(() => vi.restoreAllMocks());

describe("InventoryReturnForm", () => {
  const req = { id: "r1", employeeId: "e-rina", days: 5 } as api.LeaveRequest;

  it("submits inventory text and calls callback on success", async () => {
    const spy = vi.spyOn(api, "returnInventory").mockResolvedValue({ ok: true });
    const onSubmitted = vi.fn();
    render(<InventoryReturnForm actorId="e-rina" request={req} onSubmitted={onSubmitted} />);

    const input = screen.getByLabelText("Daftar barang");
    await userEvent.type(input, "Laptop ThinkPad");
    await userEvent.click(screen.getByRole("button", { name: /simpan/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "Laptop ThinkPad");
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender textarea dengan batas maxLength 200
- Fungsi API returnInventory dipanggil dengan actorId, requestId, dan isi teks inventaris saat disubmit
- Callback onSubmitted dieksekusi setelah API returnInventory berhasil diselesaikan

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S18. Buat unit test komponen UI LeaveEmailDelegationModal

**CREATE** `frontend/features/leave/leave-email-delegation-modal.test.tsx` · disimpulkan · 95%

Bergantung pada: S12

Menulis pengujian React Testing Library untuk LeaveEmailDelegationModal. Memastikan daftar pilihan opsi karyawan tidak menyertakan pemohon sendiri (actorId), memilih karyawan rekan kerja memanggil delegateEmail API dengan parameter yang benar saat disubmit, dan callback onSubmitted dipanggil.

**Alasan:** Memenuhi checklist test.ui untuk C5 dengan memastikan antarmuka modal pengalihan surel membatasi pilihan delegasi hanya kepada karyawan selain pemohon.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveEmailDelegationModal } from "./leave-email-delegation-modal";

afterEach(() => vi.restoreAllMocks());

describe("LeaveEmailDelegationModal", () => {
  const employees: api.Employee[] = [
    { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
    { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  ];
  const req = { id: "r1", employeeId: "e-rina", days: 5 } as api.LeaveRequest;

  it("excludes the actor from delegate options and calls delegateEmail on submit", async () => {
    const spy = vi.spyOn(api, "delegateEmail").mockResolvedValue({ ok: true });
    const onSubmitted = vi.fn();
    render(
      <LeaveEmailDelegationModal
        actorId="e-rina"
        request={req}
        employees={employees}
        onClose={vi.fn()}
        onSubmitted={onSubmitted}
      />
    );

    const select = screen.getByLabelText("Karyawan Pengganti");
    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

    await userEvent.selectOptions(select, "e-dimas");
    await userEvent.click(screen.getByRole("button", { name: /simpan|alihkan/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "e-dimas");
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Dropdown pilihan karyawan tidak menyertakan karyawan yang sedang login/pemohon cuti
- Pemanggilan delegateEmail mengirimkan actorId, requestId, dan delegateEmployeeId yang dipilih
- Callback onSubmitted dipanggil ketika pengalihan surel berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Cuti 5 hari atau lebih?' dievaluasi otomatis oleh sistem dari data durasi cuti yang tersimpan, bukan dipilih manual oleh pengguna di antarmuka.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `api.decision`: tidak berlaku (Cabang ini dievaluasi secara internal oleh sistem dari lama hari cuti pada pengajuan, bukan input enum/parameter baru pada API keputusan manajer.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `test.branches`: ditangani (S13)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Cuti 5 hari atau lebih?' dievaluasi otomatis oleh sistem berdasarkan data lama_cuti yang tersimpan, bukan pilihan manual di antarmuka pengguna.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.decision`: tidak berlaku (Perubahan cabang ini dievaluasi oleh sistem dari lama_cuti pengajuan, sehingga tidak menambahkan nilai baru pada parameter keputusan API (hanya approve/reject).)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.branches`: ditangani (S13)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `state.guard`: tidak berlaku (Perubahan C3 adalah gateway inklusif (OR) persiapan keberangkatan yang pemilihannya ditentukan oleh karyawan (bukan evaluasi otomatis oleh sistem dari data yang sudah ada). Selain itu, implementasi detail tugas dan field persiapan dicakup dalam perubahan tugas C4 dan C5.)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: tidak berlaku (Pencabangan inklusif persiapan (ada_inventaris, perlu_alih_surel) ditangani saat pembuatan/eksekusi tugas terkait di use case C4 dan C5, gateway ini sendiri merupakan perutean tanpa logika use case tersendiri.)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `ui.outcome`: tidak berlaku (Tampilan UI pemilihan persiapan atau formulir penyelesaian tugas kembalikan inventaris / alihkan surel ditangani dalam perubahan C4 dan C5.)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `api.decision`: tidak berlaku (Payload endpoint untuk memilih persiapan atau menyelesaikan masing-masing tugas dicakup pada perencanaan aktivitas C4 dan C5.)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang kembalikan inventaris dan alihkan surel tercakup dalam pengujian tugas masing-masing di C4 dan C5.)
- `ACTIVITY_ADDED:LV-027` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-027` `style.screen`: belum ditangani
- `ACTIVITY_ADDED:LV-027` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-027` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-027` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-027` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-027` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-027` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-027` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-027` `test.flow`: ditangani (S14, S15, S16)
- `ACTIVITY_ADDED:LV-027` `test.ui`: ditangani (S17)
- `ACTIVITY_ADDED:LV-028` `ui.screen`: ditangani (S9, S11)
- `ACTIVITY_ADDED:LV-028` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-028` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-028` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-028` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-028` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-028` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-028` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-028` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-028` `test.flow`: ditangani (S14, S15, S16)
- `ACTIVITY_ADDED:LV-028` `test.ui`: ditangani (S18)

## Asumsi

- Pengajuan cuti dengan lama_cuti kurang dari 5 hari langsung mempertahankan status StatusApproved dan tidak memicu pembuatan tugas persiapan inventaris maupun surel.
- Evaluasi lama_cuti >= 5 hari menggunakan kolom 'days' yang sudah dihitung saat pengajuan (karena kedua ujung dihitung sama seperti pengajuan).
- Gateway GW-LV-PERSIAPAN-SPLIT merupakan routing gateway OR untuk mengarahkan alur ke tugas C4 (Kembalikan barang inventaris) dan C5 (Alihkan surel kantor), dan perubahannya diimplementasikan bersamaan dengan tugas-tugas baru tersebut.
- Pengembalian barang inventaris dilakukan setelah cuti disetujui dan pengajuan cuti berdurasi 5 hari atau lebih ketika pemohon memilih persiapan inventaris.
- Daftar karyawan yang dapat dipilih untuk pengalihan surel diperoleh dari endpoint `GET /api/v1/employees` yang sudah ada, dengan memfilter pemohon (actor) dari daftar pilihan.
- Pelaksanaan tugas pengalihan surel kantor (LV-028) dilakukan setelah persetujuan manajer dicatat (LV-003) untuk cuti 5 hari atau lebih ketika opsi pengalihan surel dipilih.

## Risiko

- Apakah persiapan keberangkatan (pengembalian inventaris dan alih surel) memerlukan status siklus hidup tersendiri pada kolom status di `leave_requests` (misalnya 'PREPARING') sebelum status akhir 'APPROVED' dicapai, atau tetap berstatus 'APPROVED' dengan kelengkapan atribut persiapan?
- BPMN tidak menspesifikasikan apakah pengembalian inventaris dan delegasi surel wajib dilakukan bersamaan ketika kedua persiapan dipilih, atau apakah cuti dapat langsung diselesaikan jika karyawan tidak melakukan persiapan tersebut sebelum cuti dimulai.
- Apakah persiapan pengembalian inventaris dan delegasi surel bersifat opsional atau wajib diselesaikan sebelum cuti dapat dianggap selesai jika durasi cuti >= 5 hari? Saat ini kedua tindakan dapat dilakukan secara independen oleh pemohon cuti yang disetujui.
- Diagram BPMN menyebutkan 'Karyawan memilih persiapan yang perlu ia lakukan, paling sedikit satu' dan alur menunggu hingga semua persiapan yang dipilih selesai sebelum berlanjut ke 'Lihat keputusan cuti'. Namun, sistem saat ini belum menyediakan status penampung khusus (misalnya PREPARATION_PENDING) atau penanda submission akhir persiapan untuk memvalidasi bahwa minimal satu persiapan telah terselesaikan sebelum cuti dapat ditutup sepenuhnya.
- Jika status/progres penyelesaian multi-persiapan (OR-join [R2]) tidak dilacak dengan jelas, pengguna dapat langsung melihat status persetujuan akhir atau alur selesai sebelum semua persiapan yang dipilih terselesaikan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::returnInventory`)
- symbol: symbol not found in that file (`backend/internal/leave/leavetest/store.go::SavePreparation`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestReturnInventory`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestReturnInventoryEndpoint`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 153750 tokens · 171 s
