# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_leave_handover_preparation.up.sql

Buat migrasi skema untuk persiapan cuti panjang (inventaris dan delegasi surel)

Menambahkan kolom dan batasan baru pada tabel `leave_requests` untuk mendukung alur persiapan sebelum cuti (LV-027 dan LV-028) ketika cuti >= 5 hari: `returned_items` (TEXT default '', maksimal 200 karakter sesuai NOTE-LV-027), `email_delegatee_id` (TEXT opsional, foreign key ke `employees(id)`), serta memastikan delegasi surel tidak boleh diarahkan ke pemohon sendiri (`CHECK (email_delegatee_id IS NULL OR email_delegatee_id <> employee_id)` sesuai NOTE-LV-028).

- Migrasi 000003_leave_handover_preparation.up.sql berhasil dieksekusi tanpa error.
- Kolom returned_items dan email_delegatee_id tersedia di tabel leave_requests.
- Percobaan menyimpan returned_items lebih dari 200 karakter ditolak oleh constraint database.
- Percobaan mengisi email_delegatee_id sama dengan employee_id ditolak oleh constraint chk_email_delegatee_not_self.

```sql
ALTER TABLE leave_requests
    ADD COLUMN returned_items TEXT NOT NULL DEFAULT '',
    ADD COLUMN email_delegatee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT chk_returned_items_len CHECK (char_length(returned_items) <= 200),
    ADD CONSTRAINT chk_email_delegatee_not_self CHECK (email_delegatee_id IS NULL OR email_delegatee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_leave_handover_preparation.down.sql

Buat migrasi rollback skema persiapan cuti panjang

Menghapus kolom `returned_items` dan `email_delegatee_id` serta batasan terkait dari tabel `leave_requests`.

- Migrasi 000003_leave_handover_preparation.down.sql berhasil dijalankan dan mengembalikan skema tabel leave_requests ke kondisi sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_email_delegatee_not_self,
    DROP CONSTRAINT IF EXISTS chk_returned_items_len,
    DROP COLUMN IF EXISTS email_delegatee_id,
    DROP COLUMN IF EXISTS returned_items;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL dan pemindaian data cuti untuk mendukung informasi persiapan cuti

Perbarui konstanta `selectRequest` dan query scanner pada `store.go` untuk membaca kolom `returned_items` dan `email_delegatee_id` (COALESCE atau scan nullable string), serta perbarui fungsi pembaruan data atau simpan persiapan cuti (LV-027 dan LV-028). Catat perubahan pada tabel `leave_events` saat persiapan diselesaikan pemohon.

- Pemanggilan fungsi pembacaan leave request memetakan `returned_items` dan `email_delegatee_id` ke struct domain.
- Fungsi update persiapan cuti memperbarui kolom `returned_items` dan `email_delegatee_id` dalam satu transaksi serta mencatat audit event di `leave_events`.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.returned_items, COALESCE(r.email_delegatee_id, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) UpdatePreparation(ctx context.Context, id, actorID string, returnedItems string, delegateeID *string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
UPDATE leave_requests
SET returned_items = $1, email_delegatee_id = $2
WHERE id = $3::uuid`, returnedItems, delegateeID, id)
		if err != nil {
			return err
		}
		return event(ctx, tx, id, actorID, trace, "PREPARED", nil)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain LeaveRequest dan tambahkan aturan validasi persiapan cuti

Perbarui struct LeaveRequest untuk menambahkan field ReturnedItems dan EmailDelegateeID. Tambahkan konstanta trace `TraceHandoverInventory = "LV-027"` dan `TraceForwardEmail = "LV-028"`, serta trace gabungan/persiapan jika relevan. Definisikan error domain baru: ErrNotApproved, ErrDelegateeSelf, ErrPreparationRequired, ErrPreparationNotNeeded, ErrItemsTooLong (maksimal 200 karakter sesuai NOTE-LV-027), dan ErrDelegateeRequired. Tambahkan method validasi pada struct LeaveRequest untuk memvalidasi persiapan cuti: hanya boleh dilakukan pada permohonan yang berstatus APPROVED, durasi (Days) >= 5 hari, pemohon harus karyawan pemilik cuti, setidaknya salah satu persiapan (kembalikan inventaris atau alihkan surel) harus dipilih/diisi (NOTE-GW-LV-PERSIAPAN-SPLIT), jika inventaris diisi tidak boleh melebihi 200 karakter, dan jika surel dialihkan tidak boleh menunjuk ke pemohon sendiri (NOTE-LV-028).

- Model LeaveRequest memiliki field ReturnedItems dan EmailDelegateeID
- Validasi menolak pemohon yang bukan pemilik cuti dengan ErrForbidden
- Validasi menolak jika Days < 5 atau status bukan APPROVED
- Validasi menolak jika kedua persiapan kosong (harus memilih/mengisi minimal satu)
- Validasi menolak jika teks inventaris lebih dari 200 karakter atau email dialihkan ke pemohon sendiri

```go
const (
	TraceHandoverInventory = "LV-027"
	TraceForwardEmail      = "LV-028"
	TracePrepare           = "LV-027+LV-028"
)

var (
	ErrPreparationNotNeeded = errors.New("preparation not needed for leave under 5 days")
	ErrItemsTooLong        = errors.New("returned items exceed 200 characters")
	ErrDelegateeSelf       = errors.New("cannot delegate email to yourself")
	ErrPreparationRequired = errors.New("at least one preparation task must be completed")
)

type LeaveRequest struct {
	// existing fields...
	ReturnedItems    string     `json:"returned_items"`
	EmailDelegateeID *string    `json:"email_delegatee_id,omitempty"`
}

func (r LeaveRequest) ValidatePreparation(actor Employee, items string, delegateeID *string) error {
	if actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	if r.Status != StatusApproved {
		return ErrNotApproved
	}
	if r.Days < 5 {
		return ErrPreparationNotNeeded
	}
	items = strings.TrimSpace(items)
	if items == "" && (delegateeID == nil || *delegateeID == "") {
		return ErrPreparationRequired
	}
	if len([]rune(items)) > 200 {
		return ErrItemsTooLong
	}
	if delegateeID != nil && *delegateeID == r.EmployeeID {
		return ErrDelegateeSelf
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · PrepareLeave

Tambahkan method PrepareLeave pada application.Service untuk alur LV-027 dan LV-028

Definisikan `PrepareInput struct { ReturnedItems string; EmailDelegateeID *string }` dan perbarui interface Store (atau gunakan `UpdatePreparation` yang telah dibuat di layer db). Tambahkan method `PrepareLeave(ctx context.Context, actorID string, leaveID string, in PrepareInput) (domain.LeaveRequest, error)` pada `application.Service`. Method ini memverifikasi aktor, mengambil data permintaan cuti dari Store berdasarkan leaveID, memvalidasi aturan persiapan lewat domain `req.ValidatePreparation`, kemudian memanggil `Store.UpdatePreparation(ctx, leaveID, actorID, in.ReturnedItems, in.EmailDelegateeID, trace)` dan mengembalikan permintaan cuti yang telah diperbarui.

- Method Service.PrepareLeave berhasil memanggil validasi domain dan memperbarui data melalui Store.UpdatePreparation
- Audit trace tersimpan sesuai tugas yang diisi: LV-027, LV-028, atau LV-027+LV-028
- Mengembalikan error yang sesuai jika validasi gagal atau record cuti tidak ditemukan

```go
type PrepareInput struct {
	ReturnedItems    string  `json:"returned_items"`
	EmailDelegateeID *string `json:"email_delegatee_id"`
}

func (s Service) PrepareLeave(ctx context.Context, actorID string, leaveID string, in PrepareInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.FindByID(ctx, leaveID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.ValidatePreparation(actor, in.ReturnedItems, in.EmailDelegateeID); err != nil {
		return domain.LeaveRequest{}, err
	}
	trace := domain.TracePrepare
	if in.ReturnedItems != "" && (in.EmailDelegateeID == nil || *in.EmailDelegateeID == "") {
		trace = domain.TraceHandoverInventory
	} else if in.ReturnedItems == "" && (in.EmailDelegateeID != nil && *in.EmailDelegateeID != "") {
		trace = domain.TraceForwardEmail
	}
	if err := s.Store.UpdatePreparation(ctx, leaveID, actorID, in.ReturnedItems, in.EmailDelegateeID, trace); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.FindByID(ctx, leaveID)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · prepare

Daftarkan endpoint HTTP POST /api/v1/leave-requests/{id}/prepare untuk LV-027 dan LV-028

Tambahkan route `POST /api/v1/leave-requests/{id}/prepare` pada method `Handler.Register`. Buat method handler `prepare(w http.ResponseWriter, r *http.Request)` yang membaca path parameter `{id}`, melakukan decode JSON ke `application.PrepareInput` menggunakan helper `decode`, memanggil `h.Service.PrepareLeave`, memetakan error domain (ErrItemsTooLong, ErrDelegateeSelf, ErrPreparationRequired, ErrPreparationNotNeeded) ke respon HTTP 400 Bad Request atau 403 Forbidden pada `fail()`, dan mengembalikan HTTP 200 OK dengan payload JSON `{"data": updated}` jika berhasil.

- Endpoint POST /api/v1/leave-requests/{id}/prepare terdaftar dan dapat dipanggil dengan header X-Actor-Id
- Request body yang tidak valid menghasilkan HTTP 400 Bad Request
- Request yang berhasil mengembalikan HTTP 200 OK dengan objek LeaveRequest yang telah diperbarui

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)               // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve) // LV-002 -> LV-003
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)   // LV-002 -> LV-004
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/prepare", h.prepare) // LV-027, LV-028
}

func (h Handler) prepare(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.PrepareInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.PrepareLeave(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · prepareLeaveRequest

Tambahkan tipe LeavePreparationInput dan fungsi API client prepareLeaveRequest

Perbarui interface `LeaveRequest` di `frontend/lib/api.ts` agar menyertakan `returned_items?: string` dan `email_delegatee_id?: string | null`. Tambahkan type `LeavePreparationInput = { returned_items?: string; email_delegatee_id?: string | null }`. Tambahkan fungsi API client `prepareLeaveRequest(actorId: string, id: string, input: LeavePreparationInput): Promise<LeaveRequest>` yang mengirim request `POST /leave-requests/${id}/prepare` melalui helper `api`.

- Interface LeaveRequest memiliki properti returned_items dan email_delegatee_id
- Fungsi prepareLeaveRequest mengirimkan request POST dengan URL, header actor, dan payload yang tepat
- Fungsi mengembalikan Promise<LeaveRequest>

```ts
export interface LeavePreparationInput {
  returned_items?: string;
  email_delegatee_id?: string | null;
}

/** LV-027 Kembalikan barang inventaris & LV-028 Alihkan surel kantor */
export function prepareLeaveRequest(
  actorId: string,
  id: string,
  input: LeavePreparationInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/prepare`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-prep

Tambahkan gaya visual untuk formulir persiapan cuti panjang

Tambahkan class CSS untuk mendukung tampilan persiapan cuti (LV-027 dan LV-028) pada komponen daftar permohonan atau panel persiapan pemohon: `.leave-prep`, `.leave-prep__section`, `.leave-prep__checkboxes`, `.leave-prep__details`, dan `.leave-prep__note`.

- Class CSS .leave-prep terdefinisi dengan layout grid, background kontras, dan border yang selaras dengan theme CSS
- Elemen checkbox dan field teks pendukung tersusun rapi tanpa merusak tata letak kartu cuti

```css
.leave-prep {
  display: grid;
  gap: 12px;
  margin-top: 10px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px solid var(--color-line);
}

.leave-prep__checkboxes {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.leave-prep__check {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}

.leave-prep__check input[type="checkbox"] {
  width: auto;
}

.leave-prep__field {
  display: grid;
  gap: 4px;
  margin-top: 6px;
}

.leave-prep__hint {
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
}
```

## S9 [ui] CREATE frontend/features/leave/leave-preparation-card.tsx · LeavePreparationCard

Buat komponen formulir persiapan cuti panjang untuk LV-027 dan LV-028

Buat komponen `LeavePreparationCard` yang menerima properti `actorId: string`, `request: LeaveRequest`, `employees: Employee[]`, dan `onPrepared: (updated: LeaveRequest) => void`. Komponen menampilkan form persiapan cuti untuk permohonan berstatus 'APPROVED' dengan durasi `days >= 5`. Karyawan memilih opsi persiapan yang akan dilakukan (paling sedikit satu: NOTE-GW-LV-PERSIAPAN-SPLIT): jika opsi kembalikan barang inventaris dipilih (LV-027), sediakan input teks maksimal 200 karakter (NOTE-LV-027); jika opsi alihkan surel dipilih (LV-028), sediakan dropdown pilihan karyawan lain (NOTE-LV-028 mengecualikan pemohon cuti). Saat form disubmit, panggil fungsi API `prepareLeaveRequest` dan teruskan hasil perbaruan ke `onPrepared`.

- Menolak pengiriman jika tidak ada opsi persiapan yang dipilih (NOTE-GW-LV-PERSIAPAN-SPLIT)
- Memvalidasi panjang teks barang inventaris tidak lebih dari 200 karakter (NOTE-LV-027)
- Memastikan pilihan pengalihan surel tidak menampilkan pemohon cuti itu sendiri (NOTE-LV-028)
- Memanggil `prepareLeaveRequest` dan mengeksekusi callback `onPrepared` saat pengiriman berhasil
- Menampilkan rincian persiapan jika permintaan cuti sudah memiliki data `returned_items` atau `email_delegatee_id`

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { APIError, type Employee, type LeaveRequest, prepareLeaveRequest } from "@/lib/api";

interface LeavePreparationCardProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onPrepared: (updated: LeaveRequest) => void;
}

export function LeavePreparationCard({ actorId, request, employees, onPrepared }: LeavePreparationCardProps) {
  const [hasInventory, setHasInventory] = useState(Boolean(request.returned_items));
  const [inventoryItems, setInventoryItems] = useState(request.returned_items || "");
  const [hasEmailForward, setHasEmailForward] = useState(Boolean(request.email_delegatee_id));
  const [delegateeId, setDelegateeId] = useState(request.email_delegatee_id || "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const isCompleted = Boolean(request.returned_items || request.email_delegatee_id);
  const eligibleColleagues = employees.filter((e) => e.id !== actorId);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!hasInventory && !hasEmailForward) {
      setError("Pilih paling sedikit satu persiapan cuti (inventaris atau alih surel).");
      return;
    }
    if (hasInventory && inventoryItems.trim() === "") {
      setError("Tuliskan barang inventaris yang dikembalikan.");
      return;
    }
    if (hasInventory && inventoryItems.length > 200) {
      setError("Rincian barang inventaris maksimal 200 karakter.");
      return;
    }
    if (hasEmailForward && !delegateeId) {
      setError("Pilih karyawan untuk pengalihan surel.");
      return;
    }
    setBusy(true);
    try {
      const updated = await prepareLeaveRequest(actorId, request.id, {
        returned_items: hasInventory ? inventoryItems.trim() : "",
        email_delegatee_id: hasEmailForward ? delegateeId : null,
      });
      onPrepared(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan persiapan cuti.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="leave-prep">
      <strong>Persiapan Cuti Panjang (≥ 5 hari)</strong>
      {isCompleted ? (
        <div>
          {request.returned_items && <p className="leave-muted">Inventaris: {request.returned_items}</p>}
          {request.email_delegatee_id && (
            <p className="leave-muted">
              Pengalihan surel: {employees.find((e) => e.id === request.email_delegatee_id)?.name || request.email_delegatee_id}
            </p>
          )}
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="leave-prep__checkboxes">
          <label className="leave-prep__check">
            <input type="checkbox" checked={hasInventory} onChange={(e) => setHasInventory(e.target.checked)} />
            Kembalikan barang inventaris (LV-027)
          </label>
          {hasInventory && (
            <div className="leave-prep__field">
              <input
                type="text"
                maxLength={200}
                placeholder="Tulis barang yang dikembalikan (maks. 200 karakter)"
                value={inventoryItems}
                onChange={(e) => setInventoryItems(e.target.value)}
              />
              <span className="leave-prep__hint">{inventoryItems.length}/200 karakter</span>
            </div>
          )}
          <label className="leave-prep__check">
            <input type="checkbox" checked={hasEmailForward} onChange={(e) => setHasEmailForward(e.target.checked)} />
            Alihkan surel kantor (LV-028)
          </label>
          {hasEmailForward && (
            <div className="leave-prep__field">
              <select value={delegateeId} onChange={(e) => setDelegateeId(e.target.value)}>
                <option value="">-- Pilih rekan kerja --</option>
                {eligibleColleagues.map((colleague) => (
                  <option key={colleague.id} value={colleague.id}>
                    {colleague.name} ({colleague.role})
                  </option>
                ))}
              </select>
            </div>
          )}
          {error && <p className="leave-error">{error}</p>}
          <button type="submit" disabled={busy} className="leave-button">
            {busy ? "Menyimpan..." : "Simpan Persiapan"}
          </button>
        </form>
      )}
    </div>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Integrasikan LeavePreparationCard dan kolom info persiapan ke dalam LeaveList

Perbarui `LeaveListProps` agar dapat menerima `actorId?: string`, `employees?: Employee[]`, dan `onPrepared?: (updated: LeaveRequest) => void`. Tambahkan kolom atau baris rincian di bawah item cuti pemohon yang berstatus 'APPROVED' dan `days >= 5` untuk merender `LeavePreparationCard` jika cuti milik `actorId` saat ini. Tampilkan juga ringkasan persiapan pada tabel cuti.

- LeaveList menampilkan formulir LeavePreparationCard bagi pemohon yang cutinya berstatus APPROVED dan memiliki durasi >= 5 hari
- Tabel cuti menampilkan ringkasan barang inventaris yang telah dikembalikan bila telah diisi
- Data permintaan cuti diperbarui di antarmuka setelah callback onPrepared dipanggil

```tsx
interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee?: boolean;
  actorId?: string;
  employees?: Employee[];
  onPrepared?: (updated: LeaveRequest) => void;
}

// Di dalam pemetaan tbody LeaveList:
{requests.map((r) => {
  const isOwner = actorId === r.employeeId;
  const needsPrep = r.status === "APPROVED" && r.days >= 5;
  return (
    <Fragment key={r.id}>
      <tr>
        {showEmployee && <td>{r.employeeName}</td>}
        <td>{formatRange(r.startDate, r.endDate)}</td>
        <td>{r.days}</td>
        <td>
          <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
        </td>
        <td className="leave-muted">
          {r.reviewNote || "—"}
          {r.returned_items && <div>Inventaris: {r.returned_items}</div>}
        </td>
      </tr>
      {isOwner && needsPrep && employees && onPrepared && (
        <tr>
          <td colSpan={showEmployee ? 5 : 4}>
            <LeavePreparationCard actorId={actorId} request={r} employees={employees} onPrepared={onPrepared} />
          </td>
        </tr>
      )}
    </Fragment>
  );
})}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar employees dan callback pembaruan cuti ke LeaveList

Perbarui `LeaveWorkspace` untuk menyuplai properti `actorId`, `employees`, dan handler `onPrepared` ke komponen `LeaveList`. Handler `onPrepared` memperbarui state `requests` lokal dengan objek `LeaveRequest` yang baru atau memicu `reload()` sehingga pemohon dapat langsung melihat data persiapan tersimpan.

- LeaveList menerima props actorId, employees, dan onPrepared
- Setelah pemohon menyimpan persiapan cuti, daftar permohonan segera ter-update tanpa me-refresh seluruh halaman browser

```tsx
  const handlePrepared = useCallback((updated: LeaveRequest) => {
    setRequests((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
  }, []);

  // Pada render LeaveList "Permintaan saya":
  <LeaveList
    title="Permintaan saya"
    requests={myRequests}
    actorId={actorId}
    employees={employees}
    onPrepared={handlePrepared}
  />
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Tambahkan method UpdatePreparation pada in-memory mock store leavetest

Perbarui mock Store pada package leavetest dengan menambahkan implementasi UpdatePreparation(ctx context.Context, id, actorID string, returnedItems string, delegateeID *string, trace string) error. Method ini memperbarui field ReturnedItems dan EmailDelegateeID pada Saved[id], serta mencatat riwayat event ke s.Log dengan RequestID dan trace yang sesuai (misalnya 'LV-027', 'LV-028', atau 'LV-027+LV-028').

- leavetest.Store mengimplementasikan interface store yang dibutuhkan application.Service.PrepareLeave
- Pemanggilan UpdatePreparation memperbarui Saved[id] dan menambahkan entri ke s.Log

```go
func (s *Store) UpdatePreparation(_ context.Context, id, _ string, items string, delegateeID *string, trace string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.ReturnedItems = items
	r.EmailDelegateeID = delegateeID
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestValidatePreparation

Tambahkan pengujian unit untuk validasi persiapan cuti panjang pada domain

Tambahkan fungsi uji TestValidatePreparation pada package domain untuk menguji aturan bisnis LV-027, LV-028, GW-LV-BERANGKAT, dan GW-LV-PERSIAPAN-SPLIT: (1) gagal jika bukan pemohon (ErrForbidden), (2) gagal jika status belum disetujui (ErrNotApproved), (3) gagal jika durasi cuti < 5 hari (ErrPreparationNotNeeded), (4) gagal jika kedua opsi kosong (ErrPreparationRequired), (5) gagal jika inventaris > 200 karakter (ErrItemsTooLong), (6) gagal jika delegasi surel menunjuk diri sendiri (ErrDelegateeSelf), dan (7) sukses jika valid (baik salah satu atau kedua opsi diisi).

- Semua skenario kegagalan domain (actor bukan pemohon, status bukan APPROVED, hari < 5, opsi kosong, inventaris > 200 karakter, delegasi ke diri sendiri) mengembalikan error yang tepat
- Skenario valid mengembalikan nil tanpa error

```go
func TestValidatePreparation(t *testing.T) {
	apprReq := LeaveRequest{ID: "r1", EmployeeID: rina.ID, Days: 5, Status: StatusApproved}
	longItems := strings.Repeat("a", 201)
	dimasID := "e-dimas"

	if err := apprReq.ValidatePreparation(budi, "Laptop", nil); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	if err := (LeaveRequest{ID: "r1", EmployeeID: rina.ID, Days: 3, Status: StatusApproved}).ValidatePreparation(rina, "Laptop", nil); !errors.Is(err, ErrPreparationNotNeeded) {
		t.Fatalf("want ErrPreparationNotNeeded, got %v", err)
	}
	if err := apprReq.ValidatePreparation(rina, "", nil); !errors.Is(err, ErrPreparationRequired) {
		t.Fatalf("want ErrPreparationRequired, got %v", err)
	}
	if err := apprReq.ValidatePreparation(rina, longItems, nil); !errors.Is(err, ErrItemsTooLong) {
		t.Fatalf("want ErrItemsTooLong, got %v", err)
	}
	if err := apprReq.ValidatePreparation(rina, "", &rina.ID); !errors.Is(err, ErrDelegateeSelf) {
		t.Fatalf("want ErrDelegateeSelf, got %v", err)
	}
	if err := apprReq.ValidatePreparation(rina, "Laptop", &dimasID); err != nil {
		t.Fatalf("valid preparation failed: %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestPrepareLeave

Tambahkan pengujian unit service untuk alur PrepareLeave dan penelusuran trace

Tambahkan fungsi uji TestPrepareLeave dan TestPrepareLeaveValidation pada application/service_test.go. Uji bahwa Service.PrepareLeave berhasil menyimpan data persiapan cuti, menghasilkan trace yang benar ('LV-027' jika hanya inventaris, 'LV-028' jika hanya delegasi surel, dan 'LV-027+LV-028' jika keduanya), serta menolak permohonan yang tidak memenuhi syarat domain.

- Service.PrepareLeave berhasil memproses persiapan cuti karyawan
- Trace 'LV-027', 'LV-028', atau 'LV-027+LV-028' tercatat dengan benar di log event store

```go
func TestPrepareLeave(t *testing.T) {
	store := leavetest.NewStore()
	dim := "e-dimas"
	store.Saved["r1"] = domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Days: 6, Status: domain.StatusApproved}
	svc := service(store)

	// Hanya inventaris (LV-027)
	_, err := svc.PrepareLeave(context.Background(), "e-rina", "r1", PrepareInput{ReturnedItems: "Laptop Lenovo"})
	if err != nil || store.Log[0].Trace != domain.TraceHandoverInventory {
		t.Fatalf("LV-027 failed: err=%v, trace=%v", err, store.Log)
	}

	// Kedua persiapan (LV-027+LV-028)
	_, err = svc.PrepareLeave(context.Background(), "e-rina", "r1", PrepareInput{ReturnedItems: "Laptop", EmailDelegateeID: &dim})
	if err != nil || store.Log[1].Trace != domain.TracePrepare {
		t.Fatalf("LV-027+LV-028 failed: err=%v, trace=%v", err, store.Log)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestPrepareLeaveEndpoint

Tambahkan pengujian integrasi HTTP handler untuk rute POST /api/v1/leave-requests/{id}/prepare

Tambahkan fungsi uji TestPrepareLeaveEndpoint pada adapter/http/handler_test.go. Uji panggilan POST /api/v1/leave-requests/{id}/prepare dengan actor header: (1) berhasil dengan status HTTP 200 OK dan mengembalikan data permintaan cuti yang diperbarui, (2) gagal dengan HTTP 400 ketika payload tidak valid atau melanggar aturan persiapan cuti, dan (3) gagal dengan HTTP 403 jika dilakukan oleh karyawan yang bukan pemilik permintaan cuti.

- Panggilan POST ke /api/v1/leave-requests/{id}/prepare mengembalikan HTTP 200 dengan atribut returned_items terisi
- Akses oleh pengguna yang bukan pemilik mengembalikan HTTP 403 Forbidden

```go
func TestPrepareLeaveEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r-long"] = domain.LeaveRequest{ID: "r-long", EmployeeID: "e-rina", Days: 5, Status: domain.StatusApproved}
	h := server(store)

	bodyJSON := `{"returned_items":"Monitor 24 inch","email_delegatee_id":"e-dimas"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests/r-long/prepare", "e-rina", bodyJSON)
	if code != http.StatusOK || body["data"].(map[string]any)["returned_items"] != "Monitor 24 inch" {
		t.Fatalf("prepare leave failed: %d %v", code, body)
	}

	// Bukan pemilik cuti -> Forbidden
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/r-long/prepare", "e-dimas", bodyJSON)
	if code != http.StatusForbidden {
		t.Fatalf("want 403, got %d", code)
	}
}
```

## S16 [test] CREATE frontend/features/leave/leave-preparation-card.test.tsx

Buat unit test komponen LeavePreparationCard untuk interaksi LV-027 dan LV-028

Buat file pengujian React Testing Library frontend/features/leave/leave-preparation-card.test.tsx. Uji skenario berikut: (1) menampilkan form persiapan jika cuti disetujui dan >= 5 hari, (2) menampilkan error validasi jika form dikirim tanpa memilih minimal salah satu persiapan, (3) membatasi panjang teks barang inventaris hingga 200 karakter, (4) opsi pengalihan surel menyaring pemohon dari daftar rekan kerja, dan (5) pemanggilan API prepareLeaveRequest saat form disubmit dengan input yang valid serta memanggil callback onPrepared.

- Pengujian memverifikasi validasi bahwa minimal satu opsi persiapan harus dipilih
- Pengujian memverifikasi pemanggilan prepareLeaveRequest dengan payload yang sesuai saat disubmit
- Callback onPrepared dipanggil setelah submit berhasil

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeavePreparationCard } from "./leave-preparation-card";

const req: api.LeaveRequest = {
  id: "r-long", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-23T00:00:00Z",
  days: 5, reason: "Liburan", status: "APPROVED", createdAt: "2026-11-10T09:00:00Z"
};
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" }
];
afterEach(() => vi.restoreAllMocks());

describe("LeavePreparationCard", () => {
  it("validates at least one preparation is checked", async () => {
    const onPrepared = vi.fn();
    render(<LeavePreparationCard actorId="e-rina" request={req} employees={employees} onPrepared={onPrepared} />);
    await userEvent.click(screen.getByRole("button", { name: /simpan persiapan/i }));
    expect(screen.getByRole("alert")).toHaveTextContent("Pilih paling sedikit satu persiapan cuti");
    expect(onPrepared).not.toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah pengisian persiapan cuti (inventaris dan delegasi surel) dilakukan segera setelah atasan menyetujui (sebelum cuti aktif) atau apakah ada status transisi baru pada leave_requests (misal 'PREPARATION_PENDING'/'APPROVED')? BPMN tidak mendefinisikan status baru secara eksplisit pada leave_requests.
- BPMN memodelkan inclusive gateway (GW-LV-PERSIAPAN-SPLIT) di mana karyawan dapat memilih LV-027, LV-028, atau keduanya. Implementasi saat ini mengizinkan penyelesaian kedua tugas persiapan dalam satu payload transaksi atau bertahap, namun belum ada status granular per task jika penyelesaian dilakukan pada waktu terpisah.
- BPMN tidak menspesifikasikan apakah delegasi surel otomatis diaktifkan di server surel kantor pihak ketiga atau hanya sekadar pencatatan di dalam sistem Simple Cuti.
- Apakah persiapan cuti (LV-027 dan LV-028) dapat diubah kembali setelah disimpan oleh pemohon sebelum masa cuti dimulai? BPMN belum mendefinisikan alur edit/revisi persiapan setelah submit.
- BPMN tidak mendefinisikan secara eksplisit apakah persiapan cuti (LV-027 dan LV-028) bersifat wajib diselesaikan sebelum tanggal cuti dimulai atau sekadar opsional setelah cuti disetujui, sehingga pengujian mengasumsikan aksi dapat disubmit kapan saja setelah status cuti disetujui (APPROVED).
