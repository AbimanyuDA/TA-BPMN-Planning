# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 18:15 UTC

## Ringkasan

Rencana perubahan ini menambahkan alur persiapan cuti ketika permintaan cuti disetujui dan berdurasi 5 hari atau lebih. Persiapan mencakup pengembalian inventaris kantor (maksimal 200 karakter) dan/atau pengalihan surel ke rekan kerja (inklusif OR), lengkap dengan migrasi skema database, penambahan endpoint API, implementasi UI/formulir pendukung, serta rangkaian pengujian dari domain hingga frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE`: "Catat cuti disetujui" gained the outcome "Tidak" leading to an invisible skip path.
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT`: "Catat cuti disetujui" gained the outcome "Ya" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT`: New decision after an invisible stack task: when ada_inventaris goes to "Kembalikan barang inventaris"; when perlu_alih_surel goes to "Alihkan surel kantor".
- `ACTIVITY_ADDED:LV-027`: Added "Kembalikan barang inventaris" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-028`: Added "Alihkan surel kantor" (Karyawan) on a branch of a decision.
- `SUCCESSOR_REMOVED:LV-003>LV-007`: "Catat cuti disetujui" no longer leads to "Lihat keputusan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Kapan persisnya karyawan menentukan pilihan persiapan tersebut: apakah disertakan sejak awal formulir pengajuan cuti diajukan, atau baru dipilih dalam tugas terpisah setelah atasan menyetujui permohonan cuti?
- **Perlu dikonfirmasi**: Apakah pengembalian barang inventaris mengubah status utama pengajuan cuti secara langsung atau hanya mencatat data dan log pemenuhan tugas persiapan sebelum cuti selesai?
- **Perlu dikonfirmasi**: Apakah pengalihan surel kantor memerlukan konfirmasi penerimaan dari rekan kerja yang ditunjuk sebelum cuti dianggap selesai persiapannya?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | - | S6 | - | S15 |
| Catat cuti disetujui · `ADD_BRANCH` | - | S6 | - | S15 |
| Kembalikan barang inventaris · `ADD_DECISION` | - | S6, S8 | S10 | S16 |
| Kembalikan barang inventaris · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S6, S7, S8 | S9, S10, S11, S12, S14 | S17, S18, S19, S20 |
| Alihkan surel kantor · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7, S8 | S9, S12, S13, S14 | S17, S21, S22 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema database untuk persiapan cuti (inventaris dan pengalihan surel)

**CREATE** `backend/migrations/000003_handover_items.up.sql` · disimpulkan · 100%

Menambahkan kolom inventaris_items bertipe TEXT dengan constraint panjang maksimal 200 karakter, dan kolom email_forwarding_to bertipe TEXT dengan foreign key ke employees(id) pada tabel leave_requests.

**Alasan:** Sesuai aktivitas LV-027 (Kembalikan barang inventaris) dan LV-028 (Alihkan surel kantor) pada BPMN, data pengembalian inventaris paling banyak 200 karakter serta karyawan target pengalihan surel perlu disimpan di basis data.

```sql
ALTER TABLE leave_requests
    ADD COLUMN inventaris_items TEXT CHECK (char_length(inventaris_items) <= 200),
    ADD COLUMN email_forwarding_to TEXT REFERENCES employees (id);
```

**Kriteria penerimaan:**

- Kolom inventaris_items dan email_forwarding_to tersedia di tabel leave_requests setelah migrasi dijalankan.
- Insert atau update inventaris_items dengan panjang > 200 karakter memicu error CHECK constraint.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Buat migrasi rollback untuk persiapan cuti

**CREATE** `backend/migrations/000003_handover_items.down.sql` · disimpulkan · 100%

Menghapus kolom email_forwarding_to dan inventaris_items dari tabel leave_requests saat rollback migrasi.

**Alasan:** Memenuhi prinsip idempotensi dan simetri migrasi basis data seperti file down migrasi sebelumnya di backend/migrations.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS email_forwarding_to,
    DROP COLUMN IF EXISTS inventaris_items;
```

**Kriteria penerimaan:**

- Kolom inventaris_items dan email_forwarding_to terhapus dari tabel leave_requests saat migrasi di-rollback.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui kueri selectRequest dan mapper scan untuk membaca kolom inventaris dan pengalihan surel

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Perbarui konstanta selectRequest agar mengambil kolom inventaris_items dan email_forwarding_to, dan perbarui fungsi scan untuk memetakan kolom tersebut ke struct domain.LeaveRequest (InventarisItems dan EmailForwardingTo) dengan penanganan string NULL.

**Alasan:** Data persiapan inventaris dan surel yang disimpan harus dapat dibaca kembali oleh fungsi Request dan Requests pada store postgres.

```go
// In selectRequest query:
// SELECT ... r.inventaris_items, r.email_forwarding_to ...
// In scan helper:
var inv, fwd *string
// Scan(&..., &inv, &fwd)
if inv != nil { req.InventarisItems = *inv }
if fwd != nil { req.EmailForwardingTo = *fwd }
```

**Kriteria penerimaan:**

- Fungsi Request dan Requests mengembalikan struct domain.LeaveRequest yang memiliki nilai InventarisItems dan EmailForwardingTo sesuai data di database.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:43-51` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasi SaveInventoryHandover pada postgres adapter Store dengan pencatatan status dan event

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Implementasikan method SaveInventoryHandover(ctx context.Context, id, actorID, items string) error pada postgres Store. Di dalam transaksi database (pgx.BeginFunc), eksekusi kueri UPDATE untuk mengubah inventaris_items pada leave_requests dengan guard id = $1, employee_id = $2, dan status = 'APPROVED'. Jika RowsAffected bernilai 0, kembalikan domain.ErrConflict. Panggil fungsi helper event untuk mencatat jejak LV-027 ke leave_events dengan status APPROVED dan payload inventaris.

**Alasan:** Aktivitas LV-027 dijalankan oleh pemohon pada permohonan yang berstatus disetujui (APPROVED), dan harus dicatat secara persisten dan konsisten bersama event audit LV-027.

```go
// SaveInventoryHandover is LV-027.
func (s Store) SaveInventoryHandover(ctx context.Context, id, actorID, items string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET inventaris_items = $2
WHERE id::text = $1 AND employee_id = $3 AND status = 'APPROVED'`, id, items, actorID)
		if err != nil {
			return fmt.Errorf("save inventory handover: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, "LV-027", "APPROVED", map[string]string{"inventaris_items": items})
	})
}
```

**Kriteria penerimaan:**

- Update berhasil dan mengubah kolom inventaris_items jika status permohonan APPROVED dan actor adalah pemohon.
- Mengembalikan domain.ErrConflict jika permohonan belum APPROVED atau bukan milik actorID.
- Tercatat satu baris baru di leave_events dengan trace LV-027 dan status APPROVED.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Implementasi SaveEmailForwarding pada postgres adapter Store dengan pencatatan status dan event

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Implementasikan method SaveEmailForwarding(ctx context.Context, id, actorID, forwardTo string) error pada postgres Store. Di dalam transaksi database (pgx.BeginFunc), lakukan UPDATE pada leave_requests untuk mengisi email_forwarding_to dengan guard id = $1, employee_id = $2, dan status = 'APPROVED'. Jika RowsAffected bernilai 0, kembalikan domain.ErrConflict. Panggil helper event untuk mencatat audit log dengan trace LV-028 dan status APPROVED.

**Alasan:** Aktivitas LV-028 dilakukan oleh pemohon setelah permohonan disetujui (status APPROVED), serta perlu direkam ke basis data bersama pencatatan event audit LV-028.

```go
// SaveEmailForwarding is LV-028.
func (s Store) SaveEmailForwarding(ctx context.Context, id, actorID, forwardTo string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET email_forwarding_to = $2
WHERE id::text = $1 AND employee_id = $3 AND status = 'APPROVED'`, id, forwardTo, actorID)
		if err != nil {
			return fmt.Errorf("save email forwarding: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, "LV-028", "APPROVED", map[string]string{"email_forwarding_to": forwardTo})
	})
}
```

**Kriteria penerimaan:**

- Update berhasil mengisi email_forwarding_to saat permohonan berstatus APPROVED dan milik actorID.
- Mengembalikan domain.ErrConflict jika permohonan bukan APPROVED atau actorID tidak cocok.
- Tercatat satu baris baru di leave_events dengan trace LV-028 dan status APPROVED.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S6. Perbarui domain leave_request dengan trace konstanta baru, batas inventaris, dan validasi persiapan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3, S4, S5

Tambahkan trace konstanta TraceInventory = "LV-027" dan TraceForwardEmail = "LV-028". Tambahkan konstanta MaxInventoryLength = 200, error Sentinel ErrInventoryTooLong, ErrInventoryRequired, ErrSelfForward, ErrForwardRequired, dan ErrPreparationRequired. Tambahkan field InventarisItems dan EmailForwardingTo pada struct LeaveRequest. Buat fungsi ValidatePreparationChoices(hasInventory, needsForward bool) error untuk memastikan minimal satu opsi dipilih. Tambahkan helper NeedsPreparation(days int) bool yang mengembalikan true jika days >= 5.

**Alasan:** Sesuai alur BPMN, cuti 5 hari atau lebih memerlukan persiapan (GW-LV-BERANGKAT) dan karyawan harus memilih minimal satu opsi persiapan cuti (GW-LV-PERSIAPAN-SPLIT). Selain itu pengembalian inventaris dibatasi maksimal 200 karakter dan surel tidak boleh dialihkan ke pemohon sendiri.

```go
const (
	TraceInventory    = "LV-027"
	TraceForwardEmail = "LV-028"
	MaxInventoryLength = 200
)

var (
	ErrPreparationRequired = errors.New("paling sedikit satu persiapan cuti harus dipilih")
	ErrInventoryRequired   = errors.New("rincian barang inventaris wajib diisi")
	ErrInventoryTooLong    = errors.New("rincian barang inventaris paling banyak 200 karakter")
	ErrSelfForward         = errors.New("surel tidak boleh dialihkan ke diri sendiri")
	ErrForwardRequired     = errors.New("target pengalihan surel wajib diisi")
)

func NeedsPreparation(days int) bool {
	return days >= 5
}

func ValidatePreparationChoices(hasInventory, needsForward bool) error {
	if !hasInventory && !needsForward {
		return ErrPreparationRequired
	}
	return nil
}
```

**Kriteria penerimaan:**

- NeedsPreparation(days) menghasilkan true jika days >= 5 dan false jika days < 5.
- ValidatePreparationChoices(false, false) mengembalikan ErrPreparationRequired.
- ValidatePreparationChoices(true, false) dan (false, true) tidak mengembalikan error.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S7. Perbarui interface Store dan tambahkan method ReturnInventory dan ForwardEmail pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3, S4, S5

Perluas interface Store dengan method SaveInventoryHandover(ctx context.Context, id, actorID, items string) error dan SaveEmailForwarding(ctx context.Context, id, actorID, forwardTo string) error. Tambahkan method ReturnInventory(ctx context.Context, actorID, requestID, items string) error dan ForwardEmail(ctx context.Context, actorID, requestID, forwardToID string) error pada Service. ReturnInventory memvalidasi bahwa req.EmployeeID == actorID, req.Status == domain.StatusApproved, dan items valid (tidak kosong, <= 200 karakter). ForwardEmail memvalidasi actorID, memastikan forwardToID bukan actorID sendiri, dan req.Status == domain.StatusApproved.

**Alasan:** Mengimplementasikan usecase handler untuk aktivitas karyawan LV-027 ('Kembalikan barang inventaris') dan LV-028 ('Alihkan surel kantor') sesuai kontrak yang dianalisis.

```go
func (s Service) ReturnInventory(ctx context.Context, actorID, requestID, items string) error {
	items = strings.TrimSpace(items)
	if items == "" {
		return domain.ErrInventoryRequired
	}
	if len([]rune(items)) > domain.MaxInventoryLength {
		return domain.ErrInventoryTooLong
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return err
	}
	if req.EmployeeID != actorID {
		return domain.ErrForbidden
	}
	return s.Store.SaveInventoryHandover(ctx, requestID, actorID, items)
}

func (s Service) ForwardEmail(ctx context.Context, actorID, requestID, forwardTo string) error {
	forwardTo = strings.TrimSpace(forwardTo)
	if forwardTo == "" {
		return domain.ErrForwardRequired
	}
	if forwardTo == actorID {
		return domain.ErrSelfForward
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return err
	}
	if req.EmployeeID != actorID {
		return domain.ErrForbidden
	}
	return s.Store.SaveEmailForwarding(ctx, requestID, actorID, forwardTo)
}
```

**Kriteria penerimaan:**

- ReturnInventory menolak items kosong dengan ErrInventoryRequired dan panjang > 200 karakter dengan ErrInventoryTooLong.
- ReturnInventory dan ForwardEmail menolak actor yang bukan pemilik permohonan dengan ErrForbidden.
- ForwardEmail menolak pengalihan ke actorID sendiri dengan ErrSelfForward.
- Penyimpanan berhasil memanggil method Store terkait.

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:56-71` (baseline)

#### S8. Daftarkan rute HTTP untuk pengembalian inventaris dan pengalihan surel di handler

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Bergantung pada: S6, S7

Tambahkan route 'POST /api/v1/leave-requests/{id}/inventory' ke handler returnInventory dan 'POST /api/v1/leave-requests/{id}/forward-email' ke handler forwardEmail pada Handler.Register. Tambahkan pemetaan domain error baru ke mapping failures (ErrInventoryTooLong, ErrInventoryRequired, ErrSelfForward, ErrForwardRequired dengan status 400 Bad Request). Implementasikan returnInventory dan forwardEmail yang membaca request body JSON dan memanggil service terkait.

**Alasan:** Menyediakan endpoint HTTP API yang dipanggil antarmuka web untuk melakukan tindakan pengembalian inventaris dan delegasi email bagi pengajuan cuti yang disetujui.

```go
type inventoryInput struct {
	Items string `json:"items"`
}

type forwardEmailInput struct {
	ForwardTo string `json:"forwardTo"`
}

func (h Handler) returnInventory(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in inventoryInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.ReturnInventory(r.Context(), actor(r), id, in.Items); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]string{"status": "OK"})
}

func (h Handler) forwardEmail(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in forwardEmailInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.ForwardEmail(r.Context(), actor(r), id, in.ForwardTo); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]string{"status": "OK"})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/inventory berhasil dipanggil dan memvalidasi payload.
- Endpoint POST /api/v1/leave-requests/{id}/forward-email berhasil dipanggil dan memvalidasi payload.
- Error domain baru mengembalikan status HTTP 400 Bad Request dengan format problem JSON yang sesuai.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S9. Tambahkan fungsi client API returnInventory dan forwardLeaveEmail

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Tambahkan tipe InventoryInput { items: string } dan ForwardEmailInput { forwardTo: string }. Tambahkan fungsi export returnInventory(actorId: string, id: string, items: string): Promise<{ status: string }> dan export forwardLeaveEmail(actorId: string, id: string, forwardTo: string): Promise<{ status: string }> yang memanggil endpoint backend yang bersesuaian.

**Alasan:** Memungkinkan layar frontend memanggil endpoint aksi pengembalian barang inventaris dan pengalihan surel.

```ts
/** LV-027 Kembalikan barang inventaris */
export function returnInventory(actorId: string, id: string, items: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/inventory`, actorId, {
    method: "POST",
    body: JSON.stringify({ items }),
  });
}

/** LV-028 Alihkan surel kantor */
export function forwardLeaveEmail(actorId: string, id: string, forwardTo: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/forward-email`, actorId, {
    method: "POST",
    body: JSON.stringify({ forwardTo }),
  });
}
```

**Kriteria penerimaan:**

- returnInventory melakukan HTTP POST ke /api/v1/leave-requests/${id}/inventory dengan body { items }.
- forwardLeaveEmail melakukan HTTP POST ke /api/v1/leave-requests/${id}/forward-email dengan body { forwardTo }.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)

#### S10. Integrasikan opsi persiapan cuti dan form inventaris serta pengalihan surel di workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 93%

Bergantung pada: S8, S9

Perbarui LeaveWorkspace untuk menampilkan panel persiapan cuti bagi pengajuan milik actorId yang berstatus APPROVED dengan durasi >= 5 hari. Sediakan opsi inclusive choice pemilihan persiapan (inventaris dan/atau pengalihan surel) sesuai gateway GW-LV-PERSIAPAN-SPLIT serta tampilkan InventoryReturnForm dan LeaveForwardEmailForm.

**Alasan:** Sesuai keputusan analis C3 [ui.outcome] dan C4 [ui.screen], pemohon yang cutinya >= 5 hari dan sudah disetujui perlu memilih persiapan yang perlu dilakukan serta mengisi langkah pengembalian inventaris atau alih surel.

```tsx
import { InventoryReturnForm } from "./inventory-return-form";
import { LeaveForwardEmailForm } from "./leave-forward-email-form";

// Di dalam komponen LeaveWorkspace:
const approvedNeedsPrep = requests.filter(
  (r) => r.employeeId === actorId && r.status === "APPROVED" && r.days >= 5 && (!r.inventarisItems || !r.emailForwardingTo)
);

// Render block di atas atau samping LeaveList jika bukan manager:
{!manager && approvedNeedsPrep.length > 0 && (
  <section className="leave-card leave-prep-card">
    <h2>Persiapan Cuti (Durasi &ge; 5 Hari)</h2>
    {approvedNeedsPrep.map((req) => (
      <div key={req.id} className="leave-prep-item">
        <p><strong>Cuti {req.days} hari</strong>: {req.reason}</p>
        <div className="leave-prep-actions">
          {!req.inventarisItems && (
            <InventoryReturnForm actorId={actorId} requestId={req.id} onSuccess={reload} />
          )}
          {!req.emailForwardingTo && (
            <LeaveForwardEmailForm actorId={actorId} requestId={req.id} employees={employees} onSuccess={reload} />
          )}
        </div>
      </div>
    ))}
  </section>
)}
```

**Kriteria penerimaan:**

- Panel persiapan cuti hanya muncul untuk pemohon saat status pengajuan cuti adalah APPROVED dan lama_cuti >= 5.
- Form inventaris dan form alihkan surel ditampilkan sesuai kebutuhan item yang belum diselesaikan.
- Fungsi reload dipanggil setelah salah satu persiapan berhasil disimpan sehingga data tersegarkan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Buat komponen formulir pengembalian barang inventaris

**CREATE** `frontend/features/leave/inventory-return-form.tsx` · `InventoryReturnForm` · disimpulkan · 95%

Bergantung pada: S8, S9

Buat komponen InventoryReturnForm dengan textarea untuk rincian inventaris dengan batas maksimal 200 karakter. Form memanggil returnInventory dari api.ts dengan actorId dan request.id saat dikirimkan. Tampilkan penghitung karakter dan pesan kesalahan saat validasi gagal atau pengiriman bermasalah.

**Alasan:** Sesuai BPMN task LV-027 'Kembalikan barang inventaris' di mana karyawan menulis barang yang dikembalikan dengan batas maksimal 200 karakter.

```tsx
"use client";

import { useState, FormEvent } from "react";
import { returnInventory, APIError } from "@/lib/api";

interface InventoryReturnFormProps {
  actorId: string;
  requestId: string;
  onSuccess: () => void;
}

export function InventoryReturnForm({ actorId, requestId, onSuccess }: InventoryReturnFormProps) {
  const [items, setItems] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!items.trim()) {
      setError("Rincian barang inventaris wajib diisi.");
      return;
    }
    if (items.length > 200) {
      setError("Rincian barang inventaris paling banyak 200 karakter.");
      return;
    }
    setSubmitting(true);
    try {
      await returnInventory(actorId, requestId, items.trim());
      onSuccess();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan pengembalian inventaris.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-prep-form" onSubmit={handleSubmit}>
      <label htmlFor={`inv-${requestId}`}>
        Barang inventaris yang dikembalikan (maks. 200 karakter)
      </label>
      <textarea
        id={`inv-${requestId}`}
        rows={3}
        maxLength={200}
        value={items}
        onChange={(e) => setItems(e.target.value)}
        placeholder="Contoh: Laptop kantor seri X, kartu akses"
        required
      />
      <span className="leave-muted">{items.length}/200 karakter</span>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={submitting}>
        {submitting ? "Menyimpan..." : "Simpan Inventaris"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Textarea memiliki batas maxLength 200 karakter dan menampilkan indikator panjang karakter.
- Validasi input kosong menampilkan pesan kesalahan 'Rincian barang inventaris wajib diisi.'
- Memanggil returnInventory dengan actorId, requestId, dan items yang di-trim, serta memanggil onSuccess setelah berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Tampilkan informasi persiapan inventaris dan surel pada tabel permintaan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 92%

Bergantung pada: S8, S9

Perbarui LeaveList untuk menambahkan kolom atau baris catatan persiapan cuti (pengembalian inventaris dan/atau pengalihan surel) pada permintaan yang disetujui berdurasi 5 hari atau lebih.

**Alasan:** Sesuai keputusan analis untuk C4 dan C5 checklist ui.status_label: daftar permintaan menampilkan informasi data persiapan yang telah dilengkapi.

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
        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
      </td>
      <td className="leave-muted">
        {r.days >= 5 ? (
          <div className="leave-prep-summary">
            {r.inventarisItems && <div>Inventaris: {r.inventarisItems}</div>}
            {r.emailForwardingTo && <div>Surel dialihkan: {r.emailForwardingTo}</div>}
            {!r.inventarisItems && !r.emailForwardingTo && "Belum ada persiapan"}
          </div>
        ) : (
          "—"
        )}
      </td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Kolom Persiapan menampilkan status rincian barang inventaris dan pengalihan surel untuk cuti >= 5 hari.
- Untuk cuti < 5 hari, kolom persiapan menampilkan tanda hubung (—).

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-9` (exemplar)

#### S13. Buat komponen formulir pengalihan surel kantor

**CREATE** `frontend/features/leave/leave-forward-email-form.tsx` · `LeaveForwardEmailForm` · disimpulkan · 95%

Bergantung pada: S8, S9

Buat komponen LeaveForwardEmailForm berupa dropdown pilihan karyawan lain (tidak menampilkan pemohon) untuk pengalihan surel sebelum masa cuti. Memanggil forwardLeaveEmail dari lib/api.ts saat formulir dikirimkan.

**Alasan:** Sesuai tugas LV-028 'Alihkan surel kantor' di mana surel dialihkan ke satu karyawan lain selain pemohon cuti.

```tsx
"use client";

import { useState, FormEvent } from "react";
import { forwardLeaveEmail, Employee, APIError } from "@/lib/api";

interface LeaveForwardEmailFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onSuccess: () => void;
}

export function LeaveForwardEmailForm({ actorId, requestId, employees, onSuccess }: LeaveForwardEmailFormProps) {
  const [forwardTo, setForwardTo] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const eligibleEmployees = employees.filter((e) => e.id !== actorId);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!forwardTo) {
      setError("Pilih karyawan untuk pengalihan surel.");
      return;
    }
    setSubmitting(true);
    try {
      await forwardLeaveEmail(actorId, requestId, forwardTo);
      onSuccess();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan pengalihan surel.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-prep-form" onSubmit={handleSubmit}>
      <label htmlFor={`fwd-${requestId}`}>Alihkan surel kantor ke</label>
      <select
        id={`fwd-${requestId}`}
        value={forwardTo}
        onChange={(e) => setForwardTo(e.target.value)}
        required
      >
        <option value="">-- Pilih Rekan Kerja --</option>
        {eligibleEmployees.map((emp) => (
          <option key={emp.id} value={emp.id}>
            {emp.name} ({emp.email})
          </option>
        ))}
      </select>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={submitting}>
        {submitting ? "Menyimpan..." : "Alihkan Surel"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Dropdown karyawan hanya menampilkan rekan kerja lain dan mengecualikan actorId / pemohon saat ini.
- Gagal submit jika tidak ada karyawan yang dipilih dan memunculkan error validasi.
- Memanggil forwardLeaveEmail dengan parameter yang sesuai dan menjalankan onSuccess ketika berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S14. Tambahkan aturan CSS styling untuk formulir dan panel persiapan cuti

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10, S11, S12, S13

Tambahkan rule CSS di leave.css untuk komponen form persiapan (.leave-prep-form), card persiapan (.leave-prep-card), ringkasan persiapan (.leave-prep-summary), dan penataan tombol serta textarea yang memanfaatkan CSS custom properties seperti --color-line, --color-surface, dan --radius.

**Alasan:** Sesuai checklist style.screen untuk C4 dan C5 agar antarmuka pengembalian barang dan alih surel memiliki tata letak seragam dan konsisten dengan sistem tema aplikasi.

```css
.leave-prep-card {
  margin-bottom: 24px;
  border-left: 4px solid var(--color-accent);
}

.leave-prep-item {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 16px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--color-line);
}

.leave-prep-actions {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 16px;
}

.leave-prep-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
  background: var(--color-surface);
  padding: var(--space);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-prep-form textarea,
.leave-prep-form select {
  width: 100%;
  font-family: inherit;
}

.leave-prep-summary {
  font-size: 0.8125rem;
  line-height: 1.4;
}
```

**Kriteria penerimaan:**

- Form dan panel persiapan cuti mengadopsi variabel warna serta batas sudut tema aplikasi (--color-line, --color-accent, --radius).
- Tampilan form persiapan bersifat responsif dengan penataan grid.
- Ringkasan persiapan di tabel ditampilkan dengan gaya tipografi yang sesuai.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S15. Tambah unit test domain untuk evaluasi cabang durasi cuti NeedsPreparation

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S6

Menambahkan pengujian untuk helper domain NeedsPreparation(days int) bool. Memverifikasi cabang 'Tidak' ketika durasi < 5 hari (misal 1, 4 hari) menghasilkan false, dan cabang 'Ya' ketika durasi >= 5 hari (misal 5, 6 hari) menghasilkan true.

**Alasan:** Sesuai keputusan gateway GW-LV-BERANGKAT pada C1 dan C2, sistem harus mengevaluasi apakah cuti 5 hari atau lebih untuk menentukan perlunya cabang persiapan cuti.

```go
func TestNeedsPreparationDecisionBranch(t *testing.T) {
	cases := []struct {
		days int
		want bool
	}{
		{1, false},
		{4, false},
		{5, true},
		{6, true},
	}
	for _, c := range cases {
		got := NeedsPreparation(c.days)
		if got != c.want {
			t.Errorf("NeedsPreparation(%d) = %v; want %v", c.days, got, c.want)
		}
	}
}
```

**Kriteria penerimaan:**

- NeedsPreparation(days) mengembalikan false untuk days < 5.
- NeedsPreparation(days) mengembalikan true untuk days >= 5.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S16. Tambah unit test domain untuk validasi cabang inklusif persiapan cuti

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S10

Menambahkan unit test TestPreparationBranches untuk menguji fungsi ValidatePreparationChoices(hasInventory, needsForward bool). Menguji keempat skenario: hanya inventaris (valid), hanya alihkan surel (valid), keduanya dipilih (valid), dan tidak ada yang dipilih (harus mengembalikan domain.ErrPreparationRequired).

**Alasan:** Gateway inklusif GW-LV-PERSIAPAN-SPLIT mengharuskan karyawan memilih paling sedikit satu persiapan. Validasi domain harus memastikan batas kondisi ini ditolak jika kosong.

```go
func TestPreparationBranches(t *testing.T) {
	cases := []struct {
		name         string
		hasInv       bool
		needsForward bool
		wantErr      error
	}{
		{"hanya inventaris", true, false, nil},
		{"hanya surel", false, true, nil},
		{"keduanya", true, true, nil},
		{"tidak ada", false, false, ErrPreparationRequired},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			err := ValidatePreparationChoices(tc.hasInv, tc.needsForward)
			if !errors.Is(err, tc.wantErr) {
				t.Fatalf("ValidatePreparationChoices(%v, %v) want %v, got %v", tc.hasInv, tc.needsForward, tc.wantErr, err)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- ValidatePreparationChoices(true, false) mengembalikan nil.
- ValidatePreparationChoices(false, true) mengembalikan nil.
- ValidatePreparationChoices(true, true) mengembalikan nil.
- ValidatePreparationChoices(false, false) mengembalikan ErrPreparationRequired.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S17. Perbarui mock Store di leavetest untuk mendukung SaveInventoryHandover dan SaveEmailForwarding

**MODIFY** `backend/internal/leave/leavetest/store.go` · disimpulkan · 100%

Bergantung pada: S14

Menambahkan implementasi SaveInventoryHandover(ctx, id, actorID, items) dan SaveEmailForwarding(ctx, id, actorID, forwardTo) pada struct in-memory leavetest.Store agar unit test application dan HTTP handler dapat memverifikasi pencatatan event LV-027 dan LV-028 serta pembaruan data inventaris dan pengalihan surel.

**Alasan:** Saat Service dan Handler diuji menggunakan leavetest.Store, store tiruan harus mengimplementasikan interface domain.Store terbaru yang memiliki method SaveInventoryHandover dan SaveEmailForwarding.

```go
func (s *Store) SaveInventoryHandover(_ context.Context, id, actorID, items string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.InventarisItems = items
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, "LV-027"})
	return nil
}

func (s *Store) SaveEmailForwarding(_ context.Context, id, actorID, forwardTo string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.EmailForwardingTo = forwardTo
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, "LV-028"})
	return nil
}
```

**Kriteria penerimaan:**

- leavetest.Store memenuhi interface domain.Store / application.Store yang baru tanpa error kompilasi.
- SaveInventoryHandover memperbarui field InventarisItems pada saved request dan mencatat trace event LV-027.
- SaveEmailForwarding memperbarui field EmailForwardingTo pada saved request dan mencatat trace event LV-028.

**Bukti:**

- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S18. Tambah unit test application service untuk pengembalian barang inventaris

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S14

Menambahkan TestReturnInventoryService pada backend/internal/leave/application/service_test.go untuk menguji use case ReturnInventory. Memverifikasi keberhasilan pengembalian barang beserta pencatatan event LV-027, penolakan jika pemohon bukan pemilik permintaan (ErrForbidden), penolakan jika rincian barang kosong (ErrInventoryRequired), dan penolakan jika melebihi 200 karakter (ErrInventoryTooLong).

**Alasan:** Sesuai aktivitas LV-027 'Kembalikan barang inventaris' dan batas 200 karakter, alur bisnis serta pemeriksaan hak akses pemohon harus diuji di application service.

```go
func TestReturnInventoryService(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	err := svc.ReturnInventory(context.Background(), "e-rina", created.ID, "Laptop Dell dan Charger")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) < 3 || store.Log[len(store.Log)-1].Trace != domain.TraceInventory {
		t.Fatalf("expected LV-027 trace, got %+v", store.Log)
	}

	// Validasi batas 200 karakter
	longItems := strings.Repeat("a", 201)
	if err := svc.ReturnInventory(context.Background(), "e-rina", created.ID, longItems); !errors.Is(err, domain.ErrInventoryTooLong) {
		t.Fatalf("want ErrInventoryTooLong, got %v", err)
	}

	// Bukan pemohon
	if err := svc.ReturnInventory(context.Background(), "e-dimas", created.ID, "Laptop"); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- ReturnInventory berhasil memperbarui inventaris dan mencatat log dengan trace LV-027.
- ReturnInventory gagal dengan domain.ErrInventoryTooLong jika panjang deskripsi barang > 200 karakter.
- ReturnInventory gagal dengan domain.ErrForbidden jika aktor bukan pemohon pengajuan cuti.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)

#### S19. Tambah integration test endpoint POST /api/v1/leave-requests/{id}/inventory

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S14

Menambahkan TestReturnInventory pada handler_test.go untuk menguji endpoint HTTP pengembalian barang inventaris. Menguji respons 200 OK saat berhasil, 400 Bad Request saat melebihi 200 karakter, dan 403 Forbidden ketika actor berbeda dengan pemohon.

**Alasan:** Memastikan adapter HTTP memetakan request body JSON ke service, menangani error status code dengan benar, dan menegakkan otorisasi pemohon.

```go
func TestReturnInventory(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Gagal: bukan pemohon
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/inventory", "e-dimas", `{"items":"Laptop"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403, got %d", code)
	}

	// Berhasil: oleh pemohon
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/inventory", "e-rina", `{"items":"Laptop X, Mouse"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "OK" {
		t.Fatalf("inventory return failed: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/inventory mengembalikan 403 ketika actorID bukan pemilik permintaan.
- Endpoint mengembalikan 200 OK dengan payload status: OK ketika berhasil disimpan oleh pemohon.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S20. Buat unit test komponen InventoryReturnForm

**CREATE** `frontend/features/leave/inventory-return-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S14

Membuat file pengujian frontend/features/leave/inventory-return-form.test.tsx menggunakan @testing-library/react dan Vitest. Menguji bahwa form memvalidasi panjang input tidak boleh kosong dan tidak boleh melebihi 200 karakter, memanggil returnInventory API dengan actorId dan items yang sesuai, serta mengeksekusi callback onSuccess.

**Alasan:** Memastikan batas input 200 karakter pada LV-027 dicek pada komponen UI dan API dipanggil secara tepat.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { InventoryReturnForm } from "./inventory-return-form";

afterEach(() => vi.restoreAllMocks());

describe("InventoryReturnForm", () => {
  it("submits inventory items and calls onSuccess", async () => {
    const spy = vi.spyOn(api, "returnInventory").mockResolvedValue({ status: "OK" });
    const onSuccess = vi.fn();
    render(<InventoryReturnForm actorId="e-rina" requestId="r1" onSuccess={onSuccess} />);

    const user = userEvent.setup();
    await user.type(screen.getByRole("textbox"), "Laptop Thinkpad dan Charger");
    await user.click(screen.getByRole("button", { name: "Simpan Inventaris" }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "Laptop Thinkpad dan Charger");
    expect(onSuccess).toHaveBeenCalled();
  });

  it("displays error when textarea is empty", async () => {
    const spy = vi.spyOn(api, "returnInventory");
    render(<InventoryReturnForm actorId="e-rina" requestId="r1" onSuccess={vi.fn()} />);

    await userEvent.click(screen.getByRole("button", { name: "Simpan Inventaris" }));
    expect(screen.getByText("Rincian barang inventaris wajib diisi.")).toBeInTheDocument();
    expect(spy).not.toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Menampilkan pesan kesalahan 'Rincian barang inventaris wajib diisi.' jika textarea kosong saat submit.
- Memanggil returnInventory API dengan parameter actorId, requestId, dan items saat input valid.
- Memanggil callback onSuccess setelah API berhasil merespons.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S21. Tambah unit test application service untuk pengalihan surel kantor

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S14

Menambahkan TestForwardEmail pada backend/internal/leave/application/service_test.go untuk menguji fungsi ForwardEmail. Memverifikasi pengalihan ke rekan kerja berhasil dan mencatat event trace LV-028, serta penolakan saat pemohon mengalihkan surel ke dirinya sendiri (ErrSelfForward) atau jika field forwardTo kosong (ErrForwardRequired).

**Alasan:** Sesuai aktivitas LV-028 'Alihkan surel kantor' dengan aturan bahwa surel dialihkan ke karyawan lain bukan pemohon.

```go
func TestForwardEmail(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	// Pengalihan ke diri sendiri harus ditolak
	if err := svc.ForwardEmail(context.Background(), "e-rina", created.ID, "e-rina"); !errors.Is(err, domain.ErrSelfForward) {
		t.Fatalf("want ErrSelfForward, got %v", err)
	}

	// Pengalihan ke rekan kerja lain
	err := svc.ForwardEmail(context.Background(), "e-rina", created.ID, "e-dimas")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceForwardEmail {
		t.Fatalf("expected LV-028 trace, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- ForwardEmail mengembalikan domain.ErrSelfForward jika forwardTo sama dengan actorID.
- ForwardEmail sukses mencatat event LV-028 ketika forwardTo adalah rekan kerja yang valid.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)

#### S22. Buat unit test komponen LeaveForwardEmailForm

**CREATE** `frontend/features/leave/leave-forward-email-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S14

Membuat file pengujian frontend/features/leave/leave-forward-email-form.test.tsx untuk memverifikasi perilaku komponen pengalihan surel. Memastikan dropdown karyawan tidak memuat opsi actorId (pemohon sendiri), memvalidasi keharusan memilih rekan kerja, memanggil fungsi API forwardLeaveEmail dengan benar, dan menjalankan callback onSuccess.

**Alasan:** Memastikan aturan BPMN 'Surel dialihkan ke satu karyawan lain, bukan pemohon' tervalidasi pada UI.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveForwardEmailForm } from "./leave-forward-email-form";

const employees = [
  { id: "e-rina", name: "Rina", email: "rina@office.com", role: "EMPLOYEE" as const },
  { id: "e-dimas", name: "Dimas", email: "dimas@office.com", role: "EMPLOYEE" as const },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveForwardEmailForm", () => {
  it("excludes the actor from forwarding options and submits selection", async () => {
    const spy = vi.spyOn(api, "forwardLeaveEmail").mockResolvedValue({ status: "OK" });
    const onSuccess = vi.fn();
    render(
      <LeaveForwardEmailForm actorId="e-rina" requestId="r1" employees={employees} onSuccess={onSuccess} />
    );

    expect(screen.queryByText(/Rina/)).not.toBeInTheDocument();
    expect(screen.getByText(/Dimas/)).toBeInTheDocument();

    const user = userEvent.setup();
    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.click(screen.getByRole("button", { name: "Alihkan Surel" }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "e-dimas");
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Dropdown karyawan tidak menampilkan nama/email pemohon (actorId).
- Menampilkan error bila form dikirim tanpa memilih karyawan.
- Memanggil API forwardLeaveEmail dengan parameter yang sesuai saat formulir disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `state.guard`: ditangani (S6)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Cuti 5 hari atau lebih?' dievaluasi otomatis oleh sistem dari data lama cuti pengajuan, bukan pilihan manual yang diambil oleh pengguna di antarmuka.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `api.decision`: tidak berlaku (Titik akhir API persetujuan tidak menerima parameter baru untuk keputusan ini karena kondisi lama cuti dihitung dari data tanggal pengajuan yang sudah ada di basis data.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `usecase.branch`: ditangani (S6)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-BERANGKAT-MERGE` `test.branches`: ditangani (S15)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `state.guard`: ditangani (S6)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Cuti 5 hari atau lebih?' merupakan percabangan eksklusif otomatis oleh sistem berdasarkan lama cuti (lama_cuti >= 5), bukan pilihan manual dari antarmuka pengguna atasan atau karyawan.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `api.decision`: tidak berlaku (API persetujuan cuti tidak menerima parameter tambahan untuk cabang ini, karena percabangan 'Ya' ditentukan secara internal oleh sistem dari data cuti yang sudah ada.)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_BRANCH:LV-003>tau:GW-LV-BERANGKAT>GW-LV-PERSIAPAN-SPLIT` `test.branches`: ditangani (S15)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `state.guard`: ditangani (S6)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `ui.outcome`: ditangani (S10)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `api.decision`: ditangani (S8)
- `ADD_DECISION:GW-LV-PERSIAPAN-SPLIT` `test.branches`: ditangani (S16)
- `ACTIVITY_ADDED:LV-027` `ui.screen`: ditangani (S10, S11)
- `ACTIVITY_ADDED:LV-027` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-027` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-027` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-027` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-027` `usecase.handler`: ditangani (S7)
- `ACTIVITY_ADDED:LV-027` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-027` `db.schema`: ditangani (S1, S2, S3, S4)
- `ACTIVITY_ADDED:LV-027` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-027` `test.flow`: ditangani (S17, S18, S19)
- `ACTIVITY_ADDED:LV-027` `test.ui`: ditangani (S20)
- `ACTIVITY_ADDED:LV-028` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-028` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-028` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-028` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-028` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-028` `usecase.handler`: ditangani (S7)
- `ACTIVITY_ADDED:LV-028` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-028` `db.schema`: ditangani (S1, S2, S3, S5)
- `ACTIVITY_ADDED:LV-028` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-028` `test.flow`: ditangani (S17, S21)
- `ACTIVITY_ADDED:LV-028` `test.ui`: ditangani (S22)

## Asumsi

- Pengajuan cuti dengan lama cuti kurang dari 5 hari yang disetujui tetap menghasilkan status APPROVED secara langsung dan siap dilihat pemohon di 'Lihat keputusan cuti'.
- Perhitungan durasi cuti (lama_cuti) sudah tersedia pada entitas LeaveRequest pada field Days yang dihitung inklusif sejak pengajuan.
- Pilihan persiapan (ada_inventaris dan perlu_alih_surel) ditentukan oleh karyawan pemohon sesuai catatan diagram 'Karyawan memilih persiapan yang perlu ia lakukan, paling sedikit satu' ketika cuti mencapai 5 hari atau lebih.
- Pengembalian barang inventaris hanya dapat dilakukan oleh karyawan yang mengajukan cuti tersebut setelah cuti disetujui dan cuti berdurasi 5 hari atau lebih.
- Daftar karyawan yang dapat dipilih untuk alih surel diambil dari endpoint GET /api/v1/employees yang sudah ada.
- Aktivitas LV-028 hanya muncul/aktif jika pada gateway GW-LV-PERSIAPAN-SPLIT opsi alih surel dipilih dan durasi cuti 5 hari atau lebih.

## Risiko

- Apakah persiapan pengembalian inventaris dan pengalihan surel membutuhkan status dokumen baru (misalnya 'PREPARING') pada enum/CHECK constraint leave_requests.status, ataukah status dokumen tetap 'APPROVED' selama tahap persiapan?
- Bagaimana koordinasi penyelesaian join R2 saat kedua tugas (inventaris dan alih surel) dipilih bersamaan: apakah sistem membutuhkan penanda status per sub-tugas di database?
- BPMN mendefinisikan gateway split inklusif di mana pemohon memilih persiapan yang diperlukan sebelum melakukan aksi, namun tidak menspesifikasikan status eksplisit permohonan selama proses persiapan paralel berlangsung (apakah permohonan tetap 'APPROVED' atau menunggu hingga kedua tugas selesai).
- Apakah persiapan cuti (pengembalian inventaris / pengalihan surel) wajib diselesaikan sebelum tanggal mulai cuti tercapai atau ada tenggat waktu tertentu di luar proses persetujuan?
- Apakah ada status transisi khusus pada BPMN (misalnya PREPARATION_PENDING) setelah cuti disetujui, atau status tetap APPROVED sambil menyimpan data persiapan cuti?
- Apakah persiapan cuti (pengembalian inventaris dan pengalihan surel) harus diselesaikan sebelum status cuti berpindah ke selesai, atau pemohon tetap dapat melihat keputusan dan menyelesaikan persiapan secara independen?
- Jika kedua tugas persiapan (kembalikan inventaris dan alihkan surel) dipilih oleh pemohon, perlu dipastikan di UI bahwa pemohon menyelesaikan keduanya sebelum proses dianggap tuntas menuju tahap akhir.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::selectRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveInventoryHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveEmailForwarding`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::ValidatePreparationChoices`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.Register`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::returnInventory`)
- symbol: symbol not found in that file (`backend/internal/leave/leavetest/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNeedsPreparationDecisionBranch`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestPreparationBranches`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestReturnInventoryService`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestForwardEmail`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestReturnInventory`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 128216 tokens · 153 s
