# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:26 UTC

## Ringkasan

Rencana menambahkan dua langkah persiapan cuti bagi pengajuan dengan durasi 5 hari atau lebih: pengembalian barang inventaris dan pengalihan surel kantor. Implementasi mencakup migrasi database, penambahan method di PostgreSQL store, endpoint API, komponen formulir React, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE`: "Catat cuti disetujui" gained the outcome "Tidak" leading to an invisible skip path.
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT`: "Catat cuti disetujui" gained the outcome "Ya" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT`: New decision after an invisible stack task: when ada_inventaris goes to "Kembalikan barang inventaris"; when perlu_alih_surel goes to "Alihkan surel kantor".
- `ACTIVITY_ADDED:LV-027`: Added "Kembalikan barang inventaris" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-028`: Added "Alihkan surel kantor" (Karyawan) on a branch of a decision.
- `SUCCESSOR_REMOVED:LV-003>LV-007`: "Catat cuti disetujui" no longer leads to "Lihat keputusan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Pada diagram BPMN, percabangan persiapan cuti adalah inclusive gateway (OR) di mana 'Karyawan memilih persiapan yang perlu ia lakukan, paling sedikit satu' (bisa inventaris saja, alih surel saja, atau keduanya). Rencana di langkah S11 dan S14 berasumsi kedua form muncul atau harus diisi jika belum terisi, tanpa adanya mekanisme penyimpanan dan evaluasi pilihan karyawan atas persiapan yang dipilih (ada_inventaris, perlu_alih_surel). Lapisan usecase dan UI harus menyediakan fungsionalitas bagi karyawan untuk memilih persiapan yang relevan sebelum atau saat menyelesaikan persiapan.
- **Perlu dikonfirmasi**: Kapan dan pada form mana karyawan memilih persiapan cuti (apakah langsung saat cuti disetujui atau melalui layar persiapan khusus tersendiri)?
- **Perlu dikonfirmasi**: Apakah tugas pengembalian barang inventaris memerlukan konfirmasi/verifikasi penerimaan oleh pihak GA/manajer, atau cukup dicatat sendiri oleh karyawan pemohon?
- **Perlu dikonfirmasi**: Apakah pengalihan surel kantor memerlukan konfirmasi persetujuan dari karyawan penerima alihan sebelum cuti dimulai?
- **Perlu dikonfirmasi**: Apakah ada status dokumen tersendiri saat menunggu alih surel, atau tetap berstatus APPROVED dengan sub-status/flag persiapan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | - | S6 | - | S16 |
| Catat cuti disetujui · `ADD_BRANCH` | - | S1, S6 | - | S16 |
| Kembalikan barang inventaris · `ADD_DECISION` | - | S6, S7 | - | - |
| Kembalikan barang inventaris · `ACTIVITY_ADDED` | S2, S3 | S1, S4, S6, S7, S8 | S9, S10, S11, S12, S15 | S17, S18, S19 |
| Alihkan surel kantor · `ACTIVITY_ADDED` | S2, S3 | S1, S5, S6, S7, S8 | S9, S11, S12, S13, S14, S15 | S20, S21, S22 |

## Langkah per lapisan

### Database

#### S2. Buat migrasi database untuk kolom pengembalian inventaris dan pendelegasian surel

**CREATE** `backend/migrations/000003_handover_preparation.up.sql` · disimpulkan · 100%

Menambahkan kolom `inventory_returned_items` (TEXT dengan validasi CHECK maksimal 200 karakter) dan `email_delegatee_id` (TEXT dengan FOREIGN KEY ke tabel `employees(id)`) pada tabel `leave_requests`. Kolom-kolom ini bersifat nullable untuk mendukung permohonan dengan durasi di bawah 5 hari atau permohonan yang belum melewati tahap persiapan.

**Alasan:** Sesuai checklist db.schema untuk perubahan C4 dan C5 serta konvensi penamaan migrasi terbaru setelah 000002_demo_employees. Data inventaris LV-027 dan delegasi surel LV-028 perlu disimpan ke tabel leave_requests.

```sql
ALTER TABLE leave_requests
    ADD COLUMN inventory_returned_items TEXT CHECK (inventory_returned_items IS NULL OR char_length(inventory_returned_items) <= 200),
    ADD COLUMN email_delegatee_id TEXT REFERENCES employees (id);
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_preparation.up.sql dapat dieksekusi tanpa error pada PostgreSQL.
- Kolom inventory_returned_items menolak input teks dengan panjang melebihi 200 karakter.
- Kolom email_delegatee_id memvalidasi relasi foreign key ke tabel employees.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S3. Buat skrip rollback migrasi untuk kolom persiapan cuti

**CREATE** `backend/migrations/000003_handover_preparation.down.sql` · disimpulkan · 100%

Menghapus kolom `inventory_returned_items` dan `email_delegatee_id` dari tabel `leave_requests` saat dilakukan rollback migrasi.

**Alasan:** Sesuai konvensi folder migrasi database yang selalu menyediakan file pasangan .down.sql untuk setiap migration up.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS email_delegatee_id,
    DROP COLUMN IF EXISTS inventory_returned_items;
```

**Kriteria penerimaan:**

- Skrip rollback 000003_handover_preparation.down.sql berhasil dijalankan dan mengembalikan skema leave_requests ke kondisi sebelumnya.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S1. Perbarui pemindaian SELECT query untuk membaca kolom persiapan cuti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `scan` · baseline terkonfirmasi · 95%

Perbarui string query SQL pemindaian (`selectRequest`) dan fungsi helper `scan(row pgx.CollectableRow)` di `store.go` untuk membaca kolom baru `inventory_returned_items` dan `email_delegatee_id` ke dalam struct `domain.LeaveRequest` dengan penanganan nilai NULL.

**Alasan:** Memastikan data yang disimpan pada tahap persiapan cuti dapat dibaca kembali saat query `Requests` dan `Request` dijalankan, serta mendukung evaluasi status data persiapan.

```go
// Pada store.go:
// perbarui query selectRequest dan fungsi scan:
var invItems, delegateeID *string
err := row.Scan(&req.ID, &req.EmployeeID, &req.StartDate, &req.EndDate,
    &req.Days, &req.Reason, &req.Status, &req.ReviewerID, &req.ReviewNote,
    &req.CreatedAt, &req.DecidedAt, &invItems, &delegateeID)
if invItems != nil {
    req.InventoryReturnedItems = *invItems
}
if delegateeID != nil {
    req.EmailDelegateeID = *delegateeID
}
```

**Kriteria penerimaan:**

- Query Request dan Requests mengembalikan field InventoryReturnedItems dan EmailDelegateeID dengan benar saat data tersedia di tabel.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:43-51` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasikan SaveInventoryReturn pada PostgreSQL store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan method `SaveInventoryReturn(ctx context.Context, id string, items string, actorID string, trace string) error` pada adapter `Store`. Method ini menjalankan query `UPDATE leave_requests SET inventory_returned_items = $2 WHERE id::text = $1 AND employee_id = $3 AND status = 'APPROVED'` dalam transaksi pgx dan mencatat event di tabel `leave_events` dengan trace `LV-027` dan event status `INVENTORY_RETURNED`. Jika tidak ada baris yang terpengaruh, kembalikan `domain.ErrConflict`.

**Alasan:** Sesuai checklist db.schema dan state.transition: menyimpan data pengembalian inventaris LV-027, menjaga konsistensi state bahwa dokumen harus dalam status APPROVED dan dimiliki oleh aktor yang bersangkutan, serta mencatat riwayat event.

```go
func (s Store) SaveInventoryReturn(ctx context.Context, id string, items string, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET inventory_returned_items = $2
WHERE id::text = $1 AND employee_id = $3 AND status = 'APPROVED'`,
			id, items, actorID)
		if err != nil {
			return fmt.Errorf("save inventory return: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "INVENTORY_RETURNED", items)
	})
}
```

**Kriteria penerimaan:**

- Method SaveInventoryReturn berhasil memperbarui kolom inventory_returned_items jika permohonan berstatus APPROVED dan milik actorID.
- Menghasilkan domain.ErrConflict jika permohonan tidak ditemukan, bukan milik actorID, atau status bukan APPROVED.
- Mencatat satu baris baru di tabel leave_events dengan trace 'LV-027'.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Implementasikan SaveEmailDelegation pada PostgreSQL store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan method `SaveEmailDelegation(ctx context.Context, id string, delegateeID string, actorID string, trace string) error` pada adapter `Store`. Method ini menjalankan query `UPDATE leave_requests SET email_delegatee_id = $2 WHERE id::text = $1 AND employee_id = $3 AND status = 'APPROVED'` dalam transaksi pgx dan mencatat event di tabel `leave_events` dengan trace `LV-028` dan status `EMAIL_DELEGATED`. Jika tidak ada baris yang cocok, kembalikan `domain.ErrConflict`.

**Alasan:** Sesuai checklist db.schema dan state.transition: menyimpan delegasi surel LV-028, memverifikasi guard status APPROVED serta kepemilikan oleh actorID dalam database, dan mencatat riwayat event.

```go
func (s Store) SaveEmailDelegation(ctx context.Context, id string, delegateeID string, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET email_delegatee_id = $2
WHERE id::text = $1 AND employee_id = $3 AND status = 'APPROVED'`,
			id, delegateeID, actorID)
		if err != nil {
			return fmt.Errorf("save email delegation: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "EMAIL_DELEGATED", delegateeID)
	})
}
```

**Kriteria penerimaan:**

- Method SaveEmailDelegation berhasil memperbarui kolom email_delegatee_id jika permohonan berstatus APPROVED dan milik actorID.
- Menghasilkan domain.ErrConflict jika permohonan tidak ditemukan, bukan milik actorID, atau status bukan APPROVED.
- Mencatat satu baris baru di tabel leave_events dengan trace 'LV-028'.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S6. Perbarui model LeaveRequest, konstanta trace, dan tambahkan helper validasi domain untuk persiapan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 98%

Bergantung pada: S1, S2, S3, S4, S5

Menambahkan field InventoryReturnedItems dan EmailDelegateeID ke struct LeaveRequest. Menambahkan trace elemen BPMN baru TraceReturnInventory = "LV-027" dan TraceDelegateEmail = "LV-028". Menambahkan konstanta batas teks MaxInventoryItemsLength = 200 dan MinLeaveDaysForPreparation = 5. Menambahkan daftar error domain: ErrItemsRequired, ErrItemsTooLong, ErrSelfDelegation, ErrDelegateeRequired, ErrInvalidLeaveStatus, dan ErrPreparationRequired. Menambahkan method NeedsPreparation() bool pada LeaveRequest (mengembalikan true jika Days >= 5) untuk mendukung evaluasi percabangan C1/C2/C3.

**Alasan:** Sesuai diagram alur dan catatan BPMN, jika permohonan disetujui dan lama_cuti >= 5, alur masuk ke persiapan; sedangkan < 5 langsung selesai. Selain itu, karyawan yang cuti >= 5 harus menyelesaikan user task 'Kembalikan barang inventaris' (LV-027, maks 200 karakter) dan/atau 'Alihkan surel kantor' (LV-028, rekan kerja selain pemohon).

```go
const (
	TraceReturnInventory = "LV-027"
	TraceDelegateEmail   = "LV-028"
	MaxInventoryItemsLength = 200
	MinLeaveDaysForPreparation = 5
)

var (
	ErrItemsRequired       = errors.New("items must not be empty")
	ErrItemsTooLong        = errors.New("items exceed 200 characters")
	ErrSelfDelegation      = errors.New("cannot delegate email to yourself")
	ErrDelegateeRequired   = errors.New("delegatee is required")
	ErrInvalidLeaveStatus  = errors.New("leave request is not approved")
	ErrPreparationRequired = errors.New("at least one preparation task must be selected")
)

type LeaveRequest struct {
	// existing fields...
	InventoryReturnedItems string `json:"inventoryReturnedItems,omitempty"`
	EmailDelegateeID       string `json:"emailDelegateeId,omitempty"`
}

func (r LeaveRequest) NeedsPreparation() bool {
	return r.Days >= MinLeaveDaysForPreparation
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki field InventoryReturnedItems dan EmailDelegateeID yang dapat menampung hasil eksekusi LV-027 dan LV-028.
- Method NeedsPreparation() mengembalikan true jika Days >= 5 dan false jika Days < 5.
- Error domain baru tersedia untuk penanganan kegagalan validasi.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S7. Perbarui interface Store dan tambahkan method use case ReturnInventory dan DelegateEmail

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 98%

Bergantung pada: S1, S2, S3, S4, S5

Menambahkan method SaveInventoryReturn dan SaveEmailDelegation pada interface Store. Menambahkan struct ReturnInventoryInput { Items string } dan DelegateEmailInput { DelegateeID string }. Menambahkan method use case ReturnInventory dan DelegateEmail pada Service. Pada kedua method, verifikasi aktor pemohon (req.EmployeeID == actor.ID), status permohonan disetujui (req.Status == domain.StatusApproved), dan batasan bisnis masing-masing (panjang teks <= 200 dan tidak kosong untuk inventaris; delegatee terisi dan bukan pemohon sendiri untuk delegasi surel).

**Alasan:** Implementasi user task karyawan 'Kembalikan barang inventaris' (LV-027) dan 'Alihkan surel kantor' (LV-028). Mengaitkan eksekusi dengan catatan trace event masing-masing pada database melalui Store.

```go
type ReturnInventoryInput struct {
	Items string `json:"items"`
}

type DelegateEmailInput struct {
	DelegateeID string `json:"delegateeId"`
}

func (s Service) ReturnInventory(ctx context.Context, actorID, id string, in ReturnInventoryInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	items := strings.TrimSpace(in.Items)
	if items == "" { return domain.ErrItemsRequired }
	if len([]rune(items)) > domain.MaxInventoryItemsLength { return domain.ErrItemsTooLong }
	req, err := s.Store.Request(ctx, id)
	if err != nil { return err }
	if req.EmployeeID != actor.ID { return domain.ErrForbidden }
	if req.Status != domain.StatusApproved { return domain.ErrInvalidLeaveStatus }
	return s.Store.SaveInventoryReturn(ctx, id, items, actor.ID, domain.TraceReturnInventory)
}

func (s Service) DelegateEmail(ctx context.Context, actorID, id string, in DelegateEmailInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if in.DelegateeID == "" { return domain.ErrDelegateeRequired }
	if in.DelegateeID == actor.ID { return domain.ErrSelfDelegation }
	req, err := s.Store.Request(ctx, id)
	if err != nil { return err }
	if req.EmployeeID != actor.ID { return domain.ErrForbidden }
	if req.Status != domain.StatusApproved { return domain.ErrInvalidLeaveStatus }
	return s.Store.SaveEmailDelegation(ctx, id, in.DelegateeID, actor.ID, domain.TraceDelegateEmail)
}
```

**Kriteria penerimaan:**

- ReturnInventory memvalidasi bahwa req.EmployeeID == actorID, req.Status == StatusApproved, dan items tidak kosong serta <= 200 karakter.
- DelegateEmail memvalidasi bahwa req.EmployeeID == actorID, req.Status == StatusApproved, delegateeID tidak kosong dan bukan actorID.
- Penyimpanan memanggil SaveInventoryReturn atau SaveEmailDelegation pada Store dengan trace LV-027 atau LV-028.

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S8. Daftarkan route HTTP, handler endpoint persiapan cuti, dan pemetaan kode error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · disimpulkan · 98%

Bergantung pada: S6, S7

Di method Register, tambahkan pendaftaran route POST /api/v1/leave-requests/{id}/return-inventory dan POST /api/v1/leave-requests/{id}/delegate-email. Implementasikan method handler returnInventory dan delegateEmail. Tambahkan pemetaan domain error pada slice failures: ErrItemsRequired dan ErrItemsTooLong (400, BARANG_WAJIB / BARANG_TERLALU_PANJANG), ErrSelfDelegation dan ErrDelegateeRequired (400, DELEGASI_DIRI_SENDIRI / PENDELEGASI_WAJIB), ErrInvalidLeaveStatus (409, STATUS_TIDAK_VALID), dan ErrPreparationRequired (400, PERSIAPAN_WAJIB).

**Alasan:** Menyediakan endpoint REST API bagi klien untuk mengeksekusi user task persiapan cuti dengan penanganan kode status dan error response yang konsisten.

```go
func (h Handler) Register(mux *http.ServeMux) {
	// existing registrations...
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-inventory", h.returnInventory) // LV-027
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate-email", h.delegateEmail)       // LV-028
}

func (h Handler) returnInventory(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.ReturnInventoryInput
	if !decode(w, r, &in) { return }
	if err := h.Service.ReturnInventory(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": map[string]bool{"ok": true}})
}

func (h Handler) delegateEmail(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.DelegateEmailInput
	if !decode(w, r, &in) { return }
	if err := h.Service.DelegateEmail(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": map[string]bool{"ok": true}})
}
```

**Kriteria penerimaan:**

- Route POST /api/v1/leave-requests/{id}/return-inventory dan POST /api/v1/leave-requests/{id}/delegate-email terdaftar pada mux.
- Request dengan payload valid mengembalikan HTTP 200 OK dengan payload {"data": {"ok": true}}.
- Pelanggaran aturan validasi mengembalikan kode error dan HTTP status yang sesuai (400 Bad Request atau 409 Conflict).

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S9. Tambahkan method API client untuk pengembalian inventaris dan delegasi surel

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 98%

Bergantung pada: S6, S7

Menambahkan interface ReturnInventoryInput { items: string } dan DelegateEmailInput { delegateeId: string }. Menambahkan fungsi client returnInventory(actorId: string, requestId: string, input: ReturnInventoryInput): Promise<{ ok: boolean }> dan delegateEmail(actorId: string, requestId: string, input: DelegateEmailInput): Promise<{ ok: boolean }>, serta memperbarui interface LeaveRequest agar menyertakan field inventoryReturnedItems?: string dan emailDelegateeId?: string.

**Alasan:** Memberikan kontrak tipe dan fungsi wrapper HTTP client bagi komponen UI form persiapan cuti untuk memanggil backend endpoint LV-027 dan LV-028.

```ts
export interface ReturnInventoryInput {
  items: string;
}

export interface DelegateEmailInput {
  delegateeId: string;
}

export interface LeaveRequest {
  // existing fields...
  inventoryReturnedItems?: string;
  emailDelegateeId?: string;
}

/** LV-027 Kembalikan barang inventaris */
export function returnInventory(actorId: string, requestId: string, input: ReturnInventoryInput): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${requestId}/return-inventory`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-028 Alihkan surel kantor */
export function delegateEmail(actorId: string, requestId: string, input: DelegateEmailInput): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${requestId}/delegate-email`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi returnInventory mengirimkan HTTP POST ke /api/v1/leave-requests/${requestId}/return-inventory dengan header X-Actor-Id.
- Fungsi delegateEmail mengirimkan HTTP POST ke /api/v1/leave-requests/${requestId}/delegate-email dengan header X-Actor-Id.
- Interface LeaveRequest mendukung properti opsional inventoryReturnedItems dan emailDelegateeId.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)

#### S10. Buat komponen form pengembalian barang inventaris

**CREATE** `frontend/features/leave/return-inventory-form.tsx` · `ReturnInventoryForm` · disimpulkan · 95%

Bergantung pada: S8, S9

Membuat komponen form React ReturnInventoryForm untuk user task 'Kembalikan barang inventaris' (LV-027). Komponen ini menerima props actorId, requestId, dan onSuccess. Menyediakan input textarea daftar barang yang dikembalikan dengan batas maksimal 200 karakter (maxLength={200}) dan validasi wajib diisi. Form memanggil method returnInventory dari @/lib/api, mengelola status pemuatan tombol (busy), menampilkan pesan kesalahan (error), dan memanggil callback onSuccess setelah permintaan berhasil.

**Alasan:** Sesuai aktivitas baru LV-027 pada BPMN, karyawan yang mengambil cuti 5 hari atau lebih dan memiliki barang inventaris perlu mencatat barang yang dikembalikan dengan batasan maksimal 200 karakter sebelum proses cuti selesai.

```tsx
import { useState, type FormEvent } from "react";
import { returnInventory, APIError } from "@/lib/api";

interface ReturnInventoryFormProps {
  actorId: string;
  requestId: string;
  onSuccess: () => void;
}

export function ReturnInventoryForm({ actorId, requestId, onSuccess }: ReturnInventoryFormProps) {
  const [items, setItems] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    const trimmed = items.trim();
    if (!trimmed) {
      setError("Daftar barang inventaris wajib diisi.");
      return;
    }
    setBusy(true);
    try {
      await returnInventory(actorId, requestId, { items: trimmed });
      onSuccess();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan pengembalian inventaris.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card return-inventory-form" onSubmit={submit}>
      <h3>Kembalikan barang inventaris</h3>
      <label htmlFor={`inv-${requestId}`}>Daftar barang (maksimal 200 karakter)</label>
      <textarea
        id={`inv-${requestId}`}
        rows={3}
        maxLength={200}
        required
        value={items}
        onChange={(e) => setItems(e.target.value)}
      />
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy} className="leave-button">
        {busy ? "Menyimpan..." : "Simpan Inventaris"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen ReturnInventoryForm merender textarea dengan batas maxLength 200.
- Pemanggilan fungsi returnInventory dijalankan dengan parameter actorId, requestId, dan items saat formulir disubmit.
- Callback onSuccess dipanggil setelah respons API berhasil.
- Pesan kesalahan ditampilkan saat API mengembalikan galat atau validasi lokal gagal.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S11. Tampilkan bagian form persiapan cuti di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S8, S9

Memodifikasi LeaveWorkspace agar menampilkan bagian persiapan cuti bagi karyawan yang permintaannya telah disetujui (status === 'APPROVED') dengan durasi 5 hari atau lebih (days >= 5) dan masih memerlukan persiapan (inventoryReturnedItems atau emailDelegateeId belum terisi). Bagian ini merender ReturnInventoryForm dan LeaveDelegateEmailForm sesuai kebutuhan tugas persiapan yang belum terselesaikan.

**Alasan:** Sesuai alur setelah gateway evaluasi 'Cuti 5 hari atau lebih?', permintaan yang disetujui dengan durasi >= 5 hari memerlukan tindakan persiapan (LV-027 dan/atau LV-028) sebelum pengajuan selesai.

```tsx
import { ReturnInventoryForm } from "./return-inventory-form";
import { LeaveDelegateEmailForm } from "./leave-delegate-email-form";

// Di dalam LeaveWorkspace:
const pendingPreparation = requests.filter(
  (r) => r.employeeId === actorId && r.status === "APPROVED" && r.days >= 5 && (!r.inventoryReturnedItems || !r.emailDelegateeId)
);

// Di bagian render sebelum atau sesudah daftar permintaan:
{pendingPreparation.length > 0 && (
  <section className="leave-card leave-preparation-section" aria-labelledby="prep-title">
    <h2 id="prep-title">Persiapan Cuti (5 Hari atau Lebih)</h2>
    {pendingPreparation.map((req) => (
      <div key={req.id} className="leave-prep-item">
        <p className="leave-muted">Permintaan ID: {req.id} ({req.days} hari)</p>
        <div className="leave-prep-forms">
          {!req.inventoryReturnedItems && (
            <ReturnInventoryForm actorId={actorId} requestId={req.id} onSuccess={reload} />
          )}
          {!req.emailDelegateeId && (
            <LeaveDelegateEmailForm actorId={actorId} requestId={req.id} employees={employees} onSuccess={reload} />
          )}
        </div>
      </div>
    ))}
  </section>
)}
```

**Kriteria penerimaan:**

- Permintaan cuti berstatus APPROVED dengan durasi >= 5 hari yang belum melengkapi persiapan memicu tampilnya formulir persiapan.
- Formulir inventaris disembunyikan jika inventoryReturnedItems sudah terisi.
- Formulir delegasi surel disembunyikan jika emailDelegateeId sudah terisi.
- Fungsi reload dipanggil setelah salah satu formulir berhasil disimpan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Tampilkan data dan status persiapan inventaris serta delegasi surel di tabel daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S8, S9

Memodifikasi LeaveList untuk menampilkan rincian data persiapan pada setiap baris permintaan cuti: status atau teks barang inventaris yang telah dikembalikan (inventoryReturnedItems) dan status pendelegasian surel (emailDelegateeId) jika durasi cuti 5 hari atau lebih. Hal ini memungkinkan karyawan dan atasan melihat langsung status persiapan cuti pada daftar 'Permintaan saya' sesuai ketentuan task 'Lihat keputusan cuti'.

**Alasan:** Memenuhi checklist ui.status_label untuk C4 dan C5 dengan menampilkan data hasil pengembalian inventaris (LV-027) dan delegasi surel (LV-028) pada tabel daftar permintaan cuti.

```tsx
// Pada LeaveList, tambahkan kolom header dan data persiapan jika relevan:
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
        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
      </td>
      <td>
        {r.days >= 5 && r.status === "APPROVED" ? (
          <div className="leave-prep-badges">
            <span className={r.inventoryReturnedItems ? "badge-done" : "badge-pending"}>
              Inventaris: {r.inventoryReturnedItems ? "Selesai" : "Belum"}
            </span>
            <span className={r.emailDelegateeId ? "badge-done" : "badge-pending"}>
              Surel: {r.emailDelegateeId ? "Dialihkan" : "Belum"}
            </span>
          </div>
        ) : (
          <span className="leave-muted">—</span>
        )}
      </td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Kolom Persiapan menampilkan status penyelesaian inventaris dan delegasi surel untuk cuti >= 5 hari yang disetujui.
- Untuk cuti < 5 hari atau permohonan yang belum disetujui, kolom persiapan menampilkan tanda strip dash (—).
- Label status utama tetap menggunakan STATUS_LABEL yang ada.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S13. Buat komponen form pendelegasian surel kantor

**CREATE** `frontend/features/leave/leave-delegate-email-form.tsx` · `LeaveDelegateEmailForm` · disimpulkan · 95%

Bergantung pada: S8, S9

Membuat komponen form React LeaveDelegateEmailForm untuk user task 'Alihkan surel kantor' (LV-028). Form menerima properti actorId, requestId, employees, dan onSuccess. Menyediakan elemen select untuk memilih satu rekan kerja pengganti dengan memfilter daftar sehingga pemohon cuti (actorId) tidak muncul sebagai pilihan. Form memanggil delegateEmail dari @/lib/api, menangani status submitting, menampilkan error jika terjadi kegagalan, dan mengeksekusi callback onSuccess saat berhasil.

**Alasan:** Sesuai aktivitas baru LV-028 pada diagram BPMN, karyawan yang mengajukan cuti 5 hari atau lebih perlu mendelegasikan surel kantor ke satu karyawan lain (bukan pemohon sendiri).

```tsx
import { useState, type FormEvent } from "react";
import { delegateEmail, APIError, type Employee } from "@/lib/api";

interface LeaveDelegateEmailFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onSuccess: () => void;
}

export function LeaveDelegateEmailForm({ actorId, requestId, employees, onSuccess }: LeaveDelegateEmailFormProps) {
  const [delegateeId, setDelegateeId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const available = employees.filter((e) => e.id !== actorId);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    if (!delegateeId) {
      setError("Pilih karyawan untuk pengalihan surel.");
      return;
    }
    setBusy(true);
    try {
      await delegateEmail(actorId, requestId, { delegateeId });
      onSuccess();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan pengalihan surel.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card leave-delegate-email-form" onSubmit={submit}>
      <h3>Alihkan surel kantor</h3>
      <label htmlFor={`delegatee-${requestId}`}>Pilih rekan kerja</label>
      <select
        id={`delegatee-${requestId}`}
        required
        value={delegateeId}
        onChange={(e) => setDelegateeId(e.target.value)}
      >
        <option value="">-- Pilih rekan kerja --</option>
        {available.map((e) => (
          <option key={e.id} value={e.id}>{e.name}</option>
        ))}
      </select>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={busy} className="leave-button">
        {busy ? "Menyimpan..." : "Alihkan Surel"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Pilihan rekan kerja tidak menampilkan akun karyawan yang sedang aktif (actorId).
- Form menolak pengiriman jika belum ada rekan kerja yang dipilih.
- Fungsi delegateEmail dipanggil dengan delegateeId terpilih.
- Callback onSuccess dipanggil setelah delegasi surel berhasil tersimpan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Verifikasi konstanta STATUS_LABEL dan tambahkan helper teks status persiapan

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S8, S9

Memastikan STATUS_LABEL tetap konsisten untuk tipe LeaveStatus ('SUBMITTED', 'APPROVED', 'REJECTED') dan menambahkan fungsi pembantu getPreparationStatus(req: { days: number; status: string; inventoryReturnedItems?: string; emailDelegateeId?: string }): string untuk mendeskripsikan ringkasan status persiapan cuti secara konsisten di UI.

**Alasan:** Menjaga konsistensi penamaan status pada UI serta menyediakan representasi teks seragam untuk status tahapan persiapan cuti.

```ts
import type { LeaveStatus, LeaveRequest } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};

export function getPreparationStatus(req: Pick<LeaveRequest, "days" | "status" | "inventoryReturnedItems" | "emailDelegateeId">): string {
  if (req.status !== "APPROVED" || req.days < 5) return "—";
  const invDone = Boolean(req.inventoryReturnedItems);
  const emailDone = Boolean(req.emailDelegateeId);
  if (invDone && emailDone) return "Persiapan Lengkap";
  if (invDone) return "Menunggu Alih Surel";
  if (emailDone) return "Menunggu Inventaris";
  return "Menunggu Persiapan";
}
```

**Kriteria penerimaan:**

- STATUS_LABEL mengekspor representasi teks untuk SUBMITTED, APPROVED, dan REJECTED.
- getPreparationStatus mengembalikan teks status persiapan yang akurat berdasarkan kelengkapan field inventoryReturnedItems dan emailDelegateeId.

**Bukti:**

- `frontend/features/leave/status.ts:1-9` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S15. Tambahkan aturan CSS untuk panel formulir dan badge status persiapan cuti

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10, S11, S12, S13, S14

Menambahkan kelas styling CSS di frontend/features/leave/leave.css untuk .leave-preparation-section, .leave-prep-item, .leave-prep-forms, .return-inventory-form, .leave-delegate-email-form, .leave-prep-badges, .badge-done, dan .badge-pending dengan memanfaatkan token warna dan layout yang tersedia di globals.css (--space, --color-surface, --color-line, --color-approved, dll).

**Alasan:** Menjamin tampilan UI responsif, rapi, dan konsisten dengan antarmuka yang sudah ada saat karyawan melakukan pengembalian inventaris maupun delegasi surel.

```css
.leave-preparation-section {
  margin-bottom: 24px;
  display: grid;
  gap: var(--space);
}

.leave-prep-item {
  display: grid;
  gap: 12px;
  padding-bottom: var(--space);
  border-bottom: 1px solid var(--color-line);
}

.leave-prep-item:last-child {
  border-bottom: none;
}

.leave-prep-forms {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: var(--space);
}

.return-inventory-form,
.leave-delegate-email-form {
  display: grid;
  gap: 8px;
  background: var(--color-surface);
}

.leave-prep-badges {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 0.75rem;
}

.badge-done {
  color: var(--color-approved);
}

.badge-pending {
  color: var(--color-pending);
}

.leave-error {
  color: var(--color-rejected);
  font-size: 0.875rem;
  margin: 0;
}
```

**Kriteria penerimaan:**

- Styling terpasang dengan baik pada form persiapan dan tabel cuti.
- Menggunakan token variabel CSS yang valid dari globals.css (--color-surface, --color-line, dsb).
- Form persiapan tertata rapi dalam layout responsif.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S16. Uji cabang persetujuan durasi cuti di domain model

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 100%

Bergantung pada: S6

Perbarui TestApproveRecordsTheDecision untuk menguji cabang durasi cuti: (1) cuti kurang dari 5 hari (lama_cuti < 5) dan (2) cuti 5 hari atau lebih (lama_cuti >= 5). Pastikan field durasi terhitung benar dan status permohonan menjadi StatusApproved.

**Alasan:** Sesuai keputusan analis pada C1 dan C2 serta checklist test.branches, perlu diuji keputusan 'Cuti 5 hari atau lebih?' pada kondisi cuti pendek (< 5 hari) dan cuti panjang (>= 5 hari).

```go
func TestApproveRecordsTheDecision(t *testing.T) {
	// durasi 3 hari (< 5 hari)
	shortReq, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	gotShort, err := Decide(shortReq, budi, DecisionApprove, "", now)
	if err != nil || gotShort.Status != StatusApproved || gotShort.Days >= 5 {
		t.Fatalf("short request: got %+v, err %v", gotShort, err)
	}

	// durasi 5 hari (>= 5 hari)
	longReq, _ := NewRequest(rina, day(17), day(21), "Liburan panjang", now)
	gotLong, err := Decide(longReq, budi, DecisionApprove, "", now)
	if err != nil || gotLong.Status != StatusApproved || gotLong.Days < 5 {
		t.Fatalf("long request: got %+v, err %v", gotLong, err)
	}
}
```

**Kriteria penerimaan:**

- TestApproveRecordsTheDecision memvalidasi permohonan cuti < 5 hari dan >= 5 hari menghasilkan status StatusApproved.
- Pengujian memastikan perhitungan hari kedua ujung dihitung inklusif sesuai aturan NewRequest.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S17. Uji service pengembalian barang inventaris

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S15

Tambahkan method uji TestReturnInventory pada service_test.go untuk menguji: (1) alur sukses pengembalian barang dan pencatatan event LV-027, (2) penolakan jika input barang kosong (ErrItemsRequired), (3) penolakan jika melebihi 200 karakter (ErrItemsTooLong), (4) penolakan jika aktor bukan pemilik permintaan (ErrForbidden), dan (5) penolakan jika status bukan StatusApproved (ErrInvalidLeaveStatus).

**Alasan:** Memenuhi checklist test.flow untuk user task 'Kembalikan barang inventaris' (LV-027) pada usecase layer.

```go
func TestReturnInventory(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	err := svc.ReturnInventory(context.Background(), "e-rina", created.ID, ReturnInventoryInput{Items: "Laptop & Charger"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) < 3 || store.Log[2].Trace != domain.TraceReturnInventory {
		t.Fatalf("expected trace %s, got %+v", domain.TraceReturnInventory, store.Log)
	}

	// Validasi batas maksimal 200 karakter
	longItems := strings.Repeat("a", 201)
	err = svc.ReturnInventory(context.Background(), "e-rina", created.ID, ReturnInventoryInput{Items: longItems})
	if !errors.Is(err, domain.ErrItemsTooLong) {
		t.Fatalf("want ErrItemsTooLong, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi alur sukses dan event log mencatat trace LV-027.
- Pengujian memvalidasi kegagalan pada input kosong, >200 karakter, non-owner, dan status bukan StatusApproved.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S18. Uji endpoint HTTP POST /api/v1/leave-requests/{id}/return-inventory

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S15

Tambahkan method uji TestReturnInventoryHandler pada handler_test.go untuk menguji endpoint return inventory: respon HTTP 200 dengan payload valid, dan respon HTTP 400 Bad Request ketika input melebihi 200 karakter atau kosong.

**Alasan:** Sesuai checklist test.flow pada lapisan adapter HTTP untuk memverifikasi penanganan request HTTP dan mapping error domain.

```go
func TestReturnInventoryHandler(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/return-inventory", "e-rina", `{"items":"Laptop Lenovo"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d", code)
	}

	tooLong := fmt.Sprintf(`{"items":"%s"}`, strings.Repeat("x", 205))
	code, errBody := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/return-inventory", "e-rina", tooLong)
	if code != http.StatusBadRequest || errBody["code"] != "BARANG_TERLALU_PANJANG" {
		t.Fatalf("want 400 BARANG_TERLALU_PANJANG, got %d %v", code, errBody)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/return-inventory mengembalikan 200 OK untuk payload valid.
- Endpoint mengembalikan 400 Bad Request dengan kode BARANG_TERLALU_PANJANG saat teks melebihi 200 karakter.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S19. Uji komponen ReturnInventoryForm

**CREATE** `frontend/features/leave/return-inventory-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S15

Buat file test frontend/features/leave/return-inventory-form.test.tsx menggunakan Vitest dan React Testing Library untuk menguji tampilan ReturnInventoryForm, pembatasan panjang karakter, pemanggilan API returnInventory, dan penanganan error.

**Alasan:** Memenuhi checklist test.ui untuk komponen form pengembalian barang inventaris.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { ReturnInventoryForm } from "./return-inventory-form";

afterEach(() => vi.restoreAllMocks());

describe("ReturnInventoryForm", () => {
  it("mengirimkan data barang inventaris yang valid", async () => {
    const spy = vi.spyOn(api, "returnInventory").mockResolvedValue({ ok: true });
    const onSuccess = vi.fn();
    const user = userEvent.setup();
    render(<ReturnInventoryForm actorId="e-rina" requestId="r1" onSuccess={onSuccess} />);

    await user.type(screen.getByLabelText(/Daftar barang/i), "Laptop dan Monitor");
    await user.click(screen.getByRole("button", { name: /Simpan Inventaris/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { items: "Laptop dan Monitor" });
    expect(onSuccess).toHaveBeenCalled();
  });

  it("menolak pengiriman jika daftar barang kosong", async () => {
    const spy = vi.spyOn(api, "returnInventory");
    const user = userEvent.setup();
    render(<ReturnInventoryForm actorId="e-rina" requestId="r1" onSuccess={vi.fn()} />);

    await user.click(screen.getByRole("button", { name: /Simpan Inventaris/i }));
    expect(spy).not.toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Tes memverifikasi pengiriman payload { items } yang tepat ke API.
- Form tidak memanggil API bila isian kosong dan menampilkan pesan kesalahan.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S20. Uji service pengalihan surel kantor

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S15

Tambahkan method uji TestDelegateEmail pada service_test.go untuk menguji: (1) pendelegasian surel berhasil ke rekan kerja lain dan pencatatan event LV-028, (2) penolakan pendelegasian ke diri sendiri (ErrSelfDelegation), (3) penolakan jika delegatee kosong (ErrDelegateeRequired), (4) penolakan jika aktor bukan pemohon (ErrForbidden), dan (5) penolakan jika status bukan StatusApproved.

**Alasan:** Memenuhi checklist test.flow untuk alur user task 'Alihkan surel kantor' (LV-028).

```go
func TestDelegateEmail(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	// Berhasil delegasi ke rekan kerja Dimas
	err := svc.DelegateEmail(context.Background(), "e-rina", created.ID, DelegateEmailInput{DelegateeID: "e-dimas"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) < 3 || store.Log[2].Trace != domain.TraceDelegateEmail {
		t.Fatalf("expected trace %s, got %+v", domain.TraceDelegateEmail, store.Log)
	}

	// Tolak jika dialihkan ke diri sendiri
	err = svc.DelegateEmail(context.Background(), "e-rina", created.ID, DelegateEmailInput{DelegateeID: "e-rina"})
	if !errors.Is(err, domain.ErrSelfDelegation) {
		t.Fatalf("want ErrSelfDelegation, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi sukses delegasi ke rekan kerja lain beserta pencatatan trace LV-028.
- Pengujian memastikan delegasi ke diri sendiri ditolak dengan ErrSelfDelegation.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S21. Uji endpoint HTTP POST /api/v1/leave-requests/{id}/delegate-email

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S15

Tambahkan method uji TestDelegateEmailEndpoint pada handler_test.go untuk menguji endpoint delegate-email: respon HTTP 200 OK saat delegasi ke rekan kerja valid, dan respon HTTP 400 Bad Request dengan kode DELEGASI_DIRI_SENDIRI saat mendelegasikan ke akun sendiri.

**Alasan:** Sesuai checklist test.flow untuk adapter HTTP dalam penanganan status dan mapping error pengalihan surel.

```go
func TestDelegateEmailEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate-email", "e-rina", `{"delegateeId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d", code)
	}

	code, errBody := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate-email", "e-rina", `{"delegateeId":"e-rina"}`)
	if code != http.StatusBadRequest || errBody["code"] != "DELEGASI_DIRI_SENDIRI" {
		t.Fatalf("want 400 DELEGASI_DIRI_SENDIRI, got %d %v", code, errBody)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/delegate-email mengembalikan 200 OK untuk delegatee yang sah.
- Endpoint mengembalikan 400 Bad Request dengan error code DELEGASI_DIRI_SENDIRI saat delegatee sama dengan aktor pemohon.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S22. Uji komponen LeaveDelegateEmailForm

**CREATE** `frontend/features/leave/leave-delegate-email-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S15

Buat file test frontend/features/leave/leave-delegate-email-form.test.tsx menggunakan Vitest dan React Testing Library untuk memverifikasi bahwa daftar opsi pilihan rekan kerja tidak menampilkan pemohon sendiri, form memanggil delegateEmail API dengan parameter yang benar, dan menampilkan penanganan error saat validasi gagal.

**Alasan:** Memenuhi checklist test.ui untuk komponen antarmuka pengalihan surel.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveDelegateEmailForm } from "./leave-delegate-email-form";

const mockEmployees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveDelegateEmailForm", () => {
  it("tidak menyertakan aktor pemohon dalam opsi rekan kerja", () => {
    render(<LeaveDelegateEmailForm actorId="e-rina" requestId="r1" employees={mockEmployees} onSuccess={vi.fn()} />);
    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();
  });

  it("mengirimkan pendelegasian surel saat rekan kerja dipilih", async () => {
    const spy = vi.spyOn(api, "delegateEmail").mockResolvedValue({ ok: true });
    const onSuccess = vi.fn();
    const user = userEvent.setup();
    render(<LeaveDelegateEmailForm actorId="e-rina" requestId="r1" employees={mockEmployees} onSuccess={onSuccess} />);

    await user.selectOptions(screen.getByLabelText(/Pilih rekan kerja/i), "e-dimas");
    await user.click(screen.getByRole("button", { name: /Alihkan Surel/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { delegateeId: "e-dimas" });
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen tidak menampilkan pemohon sendiri di dropdown pilihan delegatee.
- Komponen memanggil API delegateEmail dengan delegateeId yang dipilih dan menjalankan callback onSuccess.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `state.guard`: ditangani (S6)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Cuti 5 hari atau lebih?' dievaluasi otomatis oleh sistem berdasarkan data pengajuan yang tersimpan (lama_cuti / days) setelah persetujuan, sehingga tidak memerlukan opsi keputusan atau masukan UI dari pengguna.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `api.decision`: tidak berlaku (Keputusan cabang 'Tidak' dihitung otomatis oleh sistem dari data durasi cuti yang tersimpan, bukan nilai masukan baru yang dikirimkan oleh pemanggil API.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `usecase.branch`: ditangani (S6)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `test.branches`: ditangani (S16)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.guard`: ditangani (S1, S6)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Cuti 5 hari atau lebih?' dievaluasi otomatis oleh sistem berdasarkan data lama_cuti pengajuan, bukan pilihan manual di antarmuka pengguna.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.decision`: tidak berlaku (Percabangan 'Ya' (lama_cuti >= 5) dievaluasi di backend berdasarkan data durasi cuti yang ada, sehingga endpoint API keputusan review tidak menambahkan nilai keputusan baru dari klien.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.branches`: ditangani (S16)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `state.guard`: ditangani (S6)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `ui.outcome`: tidak berlaku (Antarmuka pilihan opsi persiapan (apakah ada inventaris atau perlu alih surel) dan tampilan tugas baru akan ditangani pada perencanaan tugas terkait (C4 dan C5).)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `api.decision`: tidak berlaku (Penetapan endpoint atau parameter API untuk pemilihan persiapan cuti direncanakan bersamaan dengan implementasi tugas persiapan terkait (C4 dan C5).)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `test.branches`: tidak berlaku (Pengujian jalur percabangan persiapan akan diuji bersamaan dengan implementasi usecase dan endpoint tugas persiapan (C4 dan C5).)
- `ACTIVITY_ADDED:LV-027` `ui.screen`: ditangani (S10, S11)
- `ACTIVITY_ADDED:LV-027` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-027` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-027` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-027` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-027` `usecase.handler`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-027` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-027` `db.schema`: ditangani (S1, S2, S3, S4)
- `ACTIVITY_ADDED:LV-027` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-027` `test.flow`: ditangani (S17, S18)
- `ACTIVITY_ADDED:LV-027` `test.ui`: ditangani (S19)
- `ACTIVITY_ADDED:LV-028` `ui.screen`: ditangani (S11, S13)
- `ACTIVITY_ADDED:LV-028` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-028` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-028` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-028` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-028` `usecase.handler`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-028` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-028` `db.schema`: ditangani (S1, S2, S3, S5)
- `ACTIVITY_ADDED:LV-028` `ui.status_label`: ditangani (S12, S14)
- `ACTIVITY_ADDED:LV-028` `test.flow`: ditangani (S20, S21)
- `ACTIVITY_ADDED:LV-028` `test.ui`: ditangani (S22)

## Asumsi

- Cabang 'Tidak' pada gateway 'Cuti 5 hari atau lebih?' dilewati jika lama_cuti < 5 hari, di mana lama_cuti dihitung inklusif sejak pengajuan (req.Days).
- Lama cuti (lama_cuti) dihitung dari field Days yang sudah tersimpan saat pengajuan cuti dibuat.
- Pemilihan cabang persiapan cuti (ada_inventaris dan/atau perlu_alih_surel) dilakukan oleh karyawan saat mengajukan atau mempersiapkan cuti setelah disetujui, dan implementasinya dicakup oleh tugas C4 dan C5.
- Pengembalian barang inventaris dilakukan oleh karyawan pemilik pengajuan cuti setelah pengajuan disetujui dan masuk dalam cabang persiapan inventaris.
- Batas karakter 200 dihitung secara ketat (char_length <= 200) dan wajib diisi sebelum tugas dianggap selesai.
- Daftar karyawan yang dapat dipilih untuk pengalihan surel diambil dari endpoint GET /api/v1/employees yang sudah ada dengan mengecualikan ID pemohon.
- Tugas 'Alihkan surel kantor' dapat dilakukan segera setelah cuti disetujui jika opsi pengalihan surel diaktifkan pada persiapan.

## Risiko

- Perlu konfirmasi spesifikasi BPMN mengenai apakah status leave_requests tetap 'APPROVED' atau beralih ke status persiapan baru (misalnya 'IN_PREPARATION') saat permohonan membutuhkan persiapan inventaris/surel.
- Bila kedua tugas persiapan dipilih secara paralel oleh karyawan, mekanisme penanda penyelesaian masing-masing tugas sebelum alur bergabung di R2 dan R4 perlu dipastikan apakah memerlukan kolom flag status tambahan atau cukup mengandalkan isi kolom data dan event log.
- Karyawan memilih opsi persiapan (ada_inventaris atau perlu_alih_surel) pada diagram BPMN namun diagram belum menentukan apakah pilihan tersebut disimpan terlebih dahulu sebagai checklist sebelum user task dijalankan ataukah pengerjaan salah satu task langsung menandai selesainya persiapan.
- Apakah karyawan dapat memilih untuk hanya melakukan salah satu dari pengembalian inventaris atau pengalihan surel melalui antarmuka sebelum tugas tersebut diselesaikan, ataukah kedua form persiapan wajib diselesaikan jika kedua kondisi berlaku?
- Apakah tugas persiapan inventaris dan pengalihan surel wajib diselesaikan keduanya jika karyawan mencentang kedua persiapan, atau apakah penyelesaian salah satu sudah mengizinkan alur berlanjut ke 'Lihat keputusan cuti'?
- Apakah batas waktu pengembalian inventaris atau pengalihan surel ditentukan sebelum tanggal mulai cuti atau ada konsekuensi jika tugas tersebut tidak pernah dikerjakan?
- BPMN mendefinisikan gateway inklusif (OR GW-LV-PERSIAPAN-SPLIT) di mana karyawan memilih persiapan yang perlu dilakukan (kembalikan inventaris, alihkan surel, atau keduanya). Apakah sistem memerlukan field penanda eksplisit bahwa karyawan menyatakan tidak memerlukan inventaris/delegasi bila hanya memilih salah satu opsi, ataukah pengisian salah satunya sudah dianggap memenuhi syarat join GW-LV-PERSIAPAN-MERGE?
- Gateway inklusif C3 pada diagram menentukan bahwa karyawan memilih minimal satu persiapan (inventaris dan/atau surel). Saat ini skema database menyimpan kedua kolom secara independen tanpa tabel flag checklist terpisah; jika ada aturan bisnis tambahan mengenai penutupan proses persiapan ketika hanya salah satu tugas yang dipilih dan diselesaikan, perlu klarifikasi BPMN apakah tugas yang tidak dipilih memerlukan pembatalan eksplisit atau cukup dibiarkan null.
- Jika data karyawan lain (employees) gagal dimuat saat membuka LeaveWorkspace, dropdown penerima delegasi surel pada LeaveDelegateEmailForm tidak memiliki pilihan rekan kerja.
- BPMN menyebutkan bahwa karyawan memilih persiapan yang perlu ia lakukan (paling sedikit satu), sehingga perlu dipastikan apakah backend mengizinkan hanya salah satu form yang diisi jika karyawan memang tidak memiliki inventaris kantor atau tidak perlu mengalihkan surel.
- Jika pengguna hanya membutuhkan salah satu persiapan (misalnya hanya perlu_alih_surel tanpa ada_inventaris), antarmuka atau status UI di S11 dan S14 berpotensi terus menganggap persiapan belum selesai (pending) karena inventoryReturnedItems tetap bernilai NULL.

## Temuan reviewer lain

- **medium** (S6, S7): Aturan bisnis menyatakan bahwa jika lama cuti >= 5 hari, karyawan memilih persiapan paling sedikit satu. Rencana belum mendefinisikan validasi atau penjaga kondisi (guard condition) di backend yang memastikan bahwa pengajuan cuti >= 5 hari tidak dianggap selesai jika tidak ada satu pun persiapan yang dipilih/diselesaikan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveInventoryReturn`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveEmailDelegation`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::returnInventory`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestReturnInventory`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestReturnInventoryHandler`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestDelegateEmail`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestDelegateEmailEndpoint`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 14 calls · 174831 tokens · 189 s
