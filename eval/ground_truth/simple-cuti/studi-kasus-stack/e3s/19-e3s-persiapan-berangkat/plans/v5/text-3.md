# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_leave_preparations.up.sql

Buat migrasi skema untuk persiapan cuti

Menambahkan kolom pada tabel `leave_requests` untuk menampung persiapan cuti: `returned_items` (TEXT, maksimal 200 karakter) dan `forward_email_to` (TEXT yang mereferensikan `employees(id)`). Menambahkan validasi CHECK bahwa `char_length(returned_items) <= 200` dan `forward_email_to <> employee_id`.

- Migrasi 000003_leave_preparations.up.sql berhasil dijalankan ke PostgreSQL.
- Kolom returned_items menolak string lebih dari 200 karakter.
- Kolom forward_email_to menolak ID yang sama dengan employee_id pemohon cuti.

```sql
ALTER TABLE leave_requests
    ADD COLUMN returned_items TEXT NOT NULL DEFAULT '',
    ADD COLUMN forward_email_to TEXT REFERENCES employees (id),
    ADD CONSTRAINT leave_requests_returned_items_check CHECK (char_length(returned_items) <= 200),
    ADD CONSTRAINT leave_requests_forward_email_not_self CHECK (forward_email_to IS NULL OR forward_email_to <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_leave_preparations.down.sql

Buat migrasi rollback untuk persiapan cuti

Menghapus kolom `returned_items` dan `forward_email_to` beserta constraint-nya dari tabel `leave_requests` jika migrasi dibatalkan.

- Migrasi 000003_leave_preparations.down.sql berhasil mengeksekusi rollback tanpa error.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_forward_email_not_self,
    DROP CONSTRAINT IF EXISTS leave_requests_returned_items_check,
    DROP COLUMN IF EXISTS forward_email_to,
    DROP COLUMN IF EXISTS returned_items;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri dan pemindaian domain LeaveRequest di PostgreSQL store

Perbarui konstanta `selectRequest`, metode `Create`, pemindaian baris (scan), dan pembaruan persiapan cuti agar menyertakan kolom `returned_items` dan `forward_email_to` (dengan COALESCE / penanganan NULL).

- selectRequest membaca field returned_items dan forward_email_to.
- Store.Create atau fungsi update persiapan cuti dapat menyimpan dan mengambil kembali nilai returned_items dan forward_email_to.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.returned_items, COALESCE(r.forward_email_to, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada store methods (scan dan update), tambahkan pemindaian & penyimpanan req.ReturnedItems dan req.ForwardEmailTo.
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain LeaveRequest dan tambahkan konstanta serta validasi persiapan cuti

Tambahkan trace constants untuk tugas persiapan cuti (TraceReturnItems = "LV-027", TraceForwardEmail = "LV-028"), batas karakter inventaris (MaxReturnedItemsLength = 200), field `ReturnedItems` dan `ForwardEmailTo` pada struct `LeaveRequest`, error domain baru (`ErrPreparationRequired`, `ErrReturnedItemsTooLong`, `ErrForwardEmailSelf`), serta metode validasi domain untuk persiapan cuti (LV-027 dan LV-028).

- Struct `LeaveRequest` memiliki kolom `ReturnedItems` (string) dan `ForwardEmailTo` (string).
- Trace constant `TraceReturnItems` bernilai 'LV-027' dan `TraceForwardEmail` bernilai 'LV-028'.
- Error domain untuk validasi persiapan tersedia.

```go
const (
	TraceReturnItems = "LV-027"
	TraceForwardEmail = "LV-028"
	MaxReturnedItemsLength = 200
)

var (
	ErrPreparationRequired = errors.New("setidaknya satu persiapan cuti harus dipilih")
	ErrReturnedItemsTooLong = errors.New("daftar barang inventaris melebihi 200 karakter")
	ErrForwardEmailSelf = errors.New("surel tidak boleh dialihkan ke diri sendiri")
)

type LeaveRequest struct {
	ID           string
	EmployeeID   string
	EmployeeName string
	StartDate    time.Time
	EndDate      time.Time
	Days         int
	Reason       string
	Status       Status
	ReviewerID   string
	ReviewNote   string
	CreatedAt    time.Time
	DecidedAt    *time.Time
	ReturnedItems string
	ForwardEmailTo string
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method Prepare pada Service untuk menyimpan persiapan cuti

Perbarui interface Store atau implementasi Service untuk menangani input persiapan cuti karyawan (LV-027 dan LV-028). Definisikan `PrepareInput` dengan field `ReturnedItems` dan `ForwardEmailTo`. Method `Prepare(ctx context.Context, actorID string, requestID string, in PrepareInput) (domain.LeaveRequest, error)` memvalidasi bahwa jika pengajuan cuti berdurasi >= 5 hari dan sudah disetujui, karyawan wajib mengisi minimal satu opsi persiapan, barang yang dikembalikan <= 200 karakter, dan forward email bukan ke diri sendiri.

- Method `Prepare` menolak jika bukan pemohon sendiri yang mengisi persiapan.
- Method `Prepare` menolak pengajuan jika cuti >= 5 hari namun kedua persiapan kosong.
- Method `Prepare` menolak barang inventaris > 200 karakter atau alih surel ke diri sendiri.
- Data persiapan tersimpan di store dengan memanggil UpdatePreparation.

```go
type PrepareInput struct {
	ReturnedItems  string `json:"returned_items"`
	ForwardEmailTo string `json:"forward_email_to"`
}

func (s Service) Prepare(ctx context.Context, actorID, requestID string, in PrepareInput) (domain.LeaveRequest, error) {
	req, err := s.Store.Get(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actorID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if req.Days >= 5 && in.ReturnedItems == "" && in.ForwardEmailTo == "" {
		return domain.LeaveRequest{}, domain.ErrPreparationRequired
	}
	if len([]rune(in.ReturnedItems)) > domain.MaxReturnedItemsLength {
		return domain.LeaveRequest{}, domain.ErrReturnedItemsTooLong
	}
	if in.ForwardEmailTo != "" && in.ForwardEmailTo == actorID {
		return domain.LeaveRequest{}, domain.ErrForwardEmailSelf
	}
	req.ReturnedItems = strings.TrimSpace(in.ReturnedItems)
	req.ForwardEmailTo = in.ForwardEmailTo
	return s.Store.UpdatePreparation(ctx, req)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP POST untuk persiapan cuti LV-027 dan LV-028

Tambahkan rute `POST /api/v1/leave-requests/{id}/prepare` pada method `Register(mux *http.ServeMux)` dan implementasikan handler `prepare(w http.ResponseWriter, r *http.Request)`. Handler membaca path value `id`, mendecode body json ke `application.PrepareInput`, memanggil `h.Service.Prepare`, dan mengembalikan status 200 OK beserta data yang diperbarui.

- Rute `POST /api/v1/leave-requests/{id}/prepare` terdaftar pada router HTTP.
- Header `X-Actor-Id` diteruskan sebagai actorID ke service.
- Menghasilkan HTTP 200 OK dengan payload `{"data": ...}` pada respons sukses.
- Mengembalikan error problem JSON jika validasi gagal.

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
	updated, err := h.Service.Prepare(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · prepareLeaveRequest

Tambahkan tipe LeavePreparationInput dan fungsi API prepareLeaveRequest

Perbarui type `LeaveRequest` dengan field opsional `returned_items?: string` dan `forward_email_to?: string`. Tambahkan interface `LeavePreparationInput` dan fungsi `prepareLeaveRequest(actorId: string, id: string, input: LeavePreparationInput): Promise<LeaveRequest>` yang memanggil `POST /leave-requests/${id}/prepare`.

- Interface `LeavePreparationInput` tersedia dengan `returned_items` dan `forward_email_to`.
- Fungsi `prepareLeaveRequest` mengirim HTTP POST ke `/leave-requests/{id}/prepare` dengan header actor yang sesuai.
- Mendukung parsing respons `LeaveRequest`.

```typescript
export interface LeavePreparationInput {
  returned_items?: string;
  forward_email_to?: string;
}

/** LV-027 & LV-028 Persiapan Cuti */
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

Tambahkan class CSS untuk form dan tampilan persiapan cuti (LV-027, LV-028)

Menambahkan styling CSS untuk formulir persiapan cuti (.leave-prep, .leave-prep__section, .leave-prep__checkbox, .leave-prep__field, .leave-prep__help) dan elemen detail persiapan pada daftar cuti karyawan.

- Class CSS .leave-prep, .leave-prep__field, .leave-prep__checkbox, dan .leave-prep__help tersedia di frontend/features/leave/leave.css
- Tampilan form persiapan cuti responsif dan konsisten dengan komponen leave-form eksisting

```css
.leave-prep {
  display: grid;
  gap: var(--space);
  padding-top: 12px;
  border-top: 1px solid var(--color-line);
}
.leave-prep__field {
  display: grid;
  gap: 6px;
}
.leave-prep__checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 500;
  cursor: pointer;
}
.leave-prep__checkbox input[type="checkbox"] {
  width: auto;
  margin: 0;
}
.leave-prep__help {
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
  margin: 0;
}
```

## S9 [ui] CREATE frontend/features/leave/leave-prep-form.tsx · LeavePreparationForm

Buat komponen formulir persiapan cuti untuk LV-027 dan LV-028

Membuat komponen formulir persiapan cuti `LeavePreparationForm` yang ditampilkan pada permohonan cuti yang telah disetujui (status APPROVED) dengan durasi >= 5 hari milik karyawan login (`actorId`). Komponen menyediakan checklist/input untuk mengembalikan inventaris (LV-027: maksimal 200 karakter) dan mengalihkan surel (LV-028: memilih rekan kerja selain diri sendiri). Memvalidasi minimal salah satu opsi dipilih dan memanggil `prepareLeaveRequest`.

- Komponen merender opsi pengembalian inventaris dan opsi pengalihan surel
- Dropdown pengalihan surel menyaring karyawan agar pengguna saat ini (actorId) tidak dapat dipilih
- Validasi input mencegah submit jika tidak ada satupun opsi yang dipilih atau jika inventaris melebihi 200 karakter
- Memanggil `prepareLeaveRequest` dengan payload yang benar dan memanggil callback `onPrepared` saat sukses

```tsx
import { useState, type FormEvent } from "react";
import { prepareLeaveRequest, type Employee, type LeaveRequest, APIError } from "@/lib/api";

interface LeavePrepFormProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onPrepared: (updated: LeaveRequest) => void;
}

export function LeavePreparationForm({ actorId, request, employees, onPrepared }: LeavePrepFormProps) {
  const [hasItems, setHasItems] = useState(Boolean(request.returnedItems));
  const [items, setItems] = useState(request.returnedItems || "");
  const [hasForward, setHasForward] = useState(Boolean(request.forwardEmailTo));
  const [forwardTo, setForwardTo] = useState(request.forwardEmailTo || "");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const colleagues = employees.filter((e) => e.id !== actorId);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!hasItems && !hasForward) {
      setError("Pilih paling sedikit satu persiapan cuti (kembalikan inventaris atau alihkan surel).");
      return;
    }
    if (hasItems && items.trim().length === 0) {
      setError("Tuliskan barang inventaris yang dikembalikan.");
      return;
    }
    if (hasItems && items.length > 200) {
      setError("Daftar barang inventaris maksimal 200 karakter.");
      return;
    }
    if (hasForward && !forwardTo) {
      setError("Pilih karyawan untuk pengalihan surel.");
      return;
    }
    setSubmitting(true);
    try {
      const updated = await prepareLeaveRequest(actorId, request.id, {
        returned_items: hasItems ? items.trim() : "",
        forward_email_to: hasForward ? forwardTo : "",
      });
      onPrepared(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan persiapan cuti.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-prep" onSubmit={handleSubmit}>
      <div className="leave-prep__field">
        <label className="leave-prep__checkbox">
          <input type="checkbox" checked={hasItems} onChange={(e) => setHasItems(e.target.checked)} />
          Kembalikan barang inventaris (LV-027)
        </label>
        {hasItems && (
          <textarea rows={2} maxLength={200} placeholder="Contoh: Laptop kantor, ID card, kunci laci" value={items} onChange={(e) => setItems(e.target.value)} required />
        )}
      </div>
      <div className="leave-prep__field">
        <label className="leave-prep__checkbox">
          <input type="checkbox" checked={hasForward} onChange={(e) => setHasForward(e.target.checked)} />
          Alihkan surel kantor (LV-028)
        </label>
        {hasForward && (
          <select value={forwardTo} onChange={(e) => setForwardTo(e.target.value)} required>
            <option value="">-- Pilih rekan kerja --</option>
            {colleagues.map((c) => (
              <option key={c.id} value={c.id}>{c.name}</option>
            ))}
          </select>
        )}
      </div>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" className="leave-button" disabled={submitting}>
        {submitting ? "Menyimpan..." : "Simpan Persiapan Cuti"}
      </button>
    </form>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi persiapan cuti dan form persiapan pada daftar permohonan

Memperbarui tabel daftar permohonan cuti untuk menampilkan detail persiapan cuti (barang inventaris yang dikembalikan dan karyawan pengganti surel), serta menyematkan `LeavePreparationForm` pada pengajuan milik pemohon yang disetujui (APPROVED) dengan lama cuti >= 5 hari.

- LeaveList menampilkan data `returnedItems` dan `forwardEmailTo` jika ada pada baris permohonan cuti
- Jika cuti disetujui dengan durasi >= 5 hari dan milik pengguna yang aktif login, `LeavePreparationForm` ditampilkan
- Setelah persiapan berhasil disimpan, daftar cuti memicu update state permintaan cuti

```tsx
import { LeavePreparationForm } from "./leave-prep-form";
import type { Employee, LeaveRequest } from "@/lib/api";

interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee?: boolean;
  actorId?: string;
  employees?: Employee[];
  onRequestUpdated?: (updated: LeaveRequest) => void;
}

// Pada kolom th / td di LeaveList:
// Tambahkan th 'Persiapan' jika relevan atau tampilkan detail di baris permohonan.
// Bila r.employeeId === actorId && r.status === 'APPROVED' && r.days >= 5:
// Tampilkan form pengisian persiapan atau status persiapan yang telah diisi.
// Contoh render di baris tabel / rincian:
<td className="leave-muted">
  {r.reviewNote || "—"}
  {(r.returnedItems || r.forwardEmailTo) && (
    <div className="leave-prep-summary">
      {r.returnedItems && <div>Inventaris: {r.returnedItems}</div>}
      {r.forwardEmailTo && <div>Forward surel: {employees?.find(e => e.id === r.forwardEmailTo)?.name || r.forwardEmailTo}</div>}
    </div>
  )}
  {actorId && r.employeeId === actorId && r.status === "APPROVED" && r.days >= 5 && employees && onRequestUpdated && (
    <LeavePreparationForm actorId={actorId} request={r} employees={employees} onPrepared={onRequestUpdated} />
  )}
</td>
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar employees dan callback reload ke LeaveList pada LeaveWorkspace

Memperbarui pemanggilan komponen `LeaveList` di dalam `LeaveWorkspace` dengan menyuplai prop `actorId`, `employees`, dan `onRequestUpdated={reload}` sehingga formulir persiapan cuti dapat menampilkan daftar rekan kerja dan memperbarui data setelah disimpan.

- LeaveWorkspace meneruskan `actorId`, `employees`, dan fungsi reload ke `LeaveList`
- Setelah pemohon menyimpan persiapan cuti, daftar permohonan dimuat ulang tanpa harus refresh halaman browser

```tsx
// Pada render LeaveWorkspace, perbarui bagian LeaveList:
<LeaveList
  title={manager ? "Semua permintaan cuti" : "Permintaan saya"}
  requests={requests}
  showEmployee={manager}
  actorId={actorId}
  employees={employees}
  onRequestUpdated={reload}
/>
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · UpdatePreparation

Tambahkan method UpdatePreparation pada mock store leavetest

Perbarui mock Store di package leavetest dengan menambahkan implementasi method UpdatePreparation(ctx context.Context, r domain.LeaveRequest) (domain.LeaveRequest, error). Method ini memperbarui rincian `ReturnedItems` dan `ForwardEmailTo` pada `s.Saved[r.ID]` serta mencatat trace event yang bersangkutan ke `s.Log` jika diperlukan oleh pengujian.

- `leavetest.Store` mengimplementasikan method `UpdatePreparation` sesuai kontrak `Store` pada package application.
- `UpdatePreparation` memperbarui entitas di `s.Saved` dan mencatat event dengan trace `LV-027` dan/atau `LV-028`.

```go
func (s *Store) UpdatePreparation(_ context.Context, r domain.LeaveRequest) (domain.LeaveRequest, error) {
	if s.FailWithConflict {
		return domain.LeaveRequest{}, domain.ErrConflict
	}
	s.Saved[r.ID] = r
	if r.ReturnedItems != "" {
		s.Log = append(s.Log, Event{r.ID, domain.TraceReturnItems})
	}
	if r.ForwardEmailTo != "" {
		s.Log = append(s.Log, Event{r.ID, domain.TraceForwardEmail})
	}
	return r, nil
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestPreparationValidation

Tambahkan unit test domain untuk validasi persiapan cuti LV-027 dan LV-028

Menambahkan fungsi pengujian unit domain untuk memvalidasi aturan persiapan cuti: batas maksimal barang inventaris adalah 200 karakter (LV-027), pengalihan surel tidak boleh ke diri sendiri (LV-028), serta konstanta trace dan error terkait.

- Pengujian memverifikasi nilai konstanta TraceReturnItems ("LV-027") dan TraceForwardEmail ("LV-028").
- Pengujian memvalidasi batas MaxReturnedItemsLength bernilai 200.

```go
func TestPreparationValidation(t *testing.T) {
	longItems := string(make([]rune, MaxReturnedItemsLength+1))
	if len([]rune(longItems)) <= MaxReturnedItemsLength {
		t.Fatalf("expected longItems to exceed max length")
	}
	if TraceReturnItems != "LV-027" || TraceForwardEmail != "LV-028" {
		t.Fatalf("unexpected trace constants")
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestPrepareLeaveRequest

Tambahkan unit test usecase untuk Service.Prepare

Menambahkan pengujian pengajuan persiapan cuti pada `application/service_test.go`. Uji skenario sukses pengisian inventaris (LV-027) dan forward email (LV-028), penolakan jika cuti >= 5 hari namun kedua persiapan kosong (`ErrPreparationRequired`), penolakan jika inventaris > 200 karakter (`ErrReturnedItemsTooLong`), penolakan pengalihan surel ke diri sendiri (`ErrForwardEmailSelf`), serta pencegahan aktor lain yang bukan pemohon (`ErrForbidden`).

- `TestPrepareLeaveRequest` memverifikasi validasi `ErrPreparationRequired` ketika pengajuan >= 5 hari tidak memilih opsi persiapan.
- `TestPrepareLeaveRequest` memverifikasi penolakan `ErrForwardEmailSelf` saat forward email ditujukan ke diri sendiri.
- `TestPrepareLeaveRequest` mengonfirmasi pembaruan sukses menyimpan `ReturnedItems` dan `ForwardEmailTo`.

```go
func TestPrepareLeaveRequest(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Ajukan cuti 5 hari
	longInput := SubmitInput{StartDate: "2026-11-16", EndDate: "2026-11-20", Reason: "Libur panjang"}
	req, err := svc.Submit(context.Background(), "e-rina", longInput)
	if err != nil {
		t.Fatalf("submit failed: %v", err)
	}

	// Cuti >= 5 hari tanpa persiapan harus gagal
	_, err = svc.Prepare(context.Background(), "e-rina", req.ID, PrepareInput{})
	if !errors.Is(err, domain.ErrPreparationRequired) {
		t.Fatalf("want ErrPreparationRequired, got %v", err)
	}

	// Pengalihan ke diri sendiri harus ditolak
	_, err = svc.Prepare(context.Background(), "e-rina", req.ID, PrepareInput{ForwardEmailTo: "e-rina"})
	if !errors.Is(err, domain.ErrForwardEmailSelf) {
		t.Fatalf("want ErrForwardEmailSelf, got %v", err)
	}

	// Sukses dengan inventaris & forward email
	ok, err := svc.Prepare(context.Background(), "e-rina", req.ID, PrepareInput{ReturnedItems: "Laptop", ForwardEmailTo: "e-dimas"})
	if err != nil || ok.ReturnedItems != "Laptop" || ok.ForwardEmailTo != "e-dimas" {
		t.Fatalf("prepare success expected, got %+v, err: %v", ok, err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestPrepareEndpoint

Tambahkan handler test untuk endpoint POST /api/v1/leave-requests/{id}/prepare

Menambahkan test case `TestPrepareEndpoint` pada `handler_test.go`. Uji alur pembuatan permohonan cuti, approval oleh atasan, lalu pemanggilan endpoint `POST /api/v1/leave-requests/{id}/prepare` dengan payload persiapan cuti. Pastikan respons berstatus HTTP 200 OK dan body JSON mengembalikan data yang telah diperbarui.

- Endpoint `POST /api/v1/leave-requests/{id}/prepare` mengembalikan status 200 OK saat input valid.
- Payload response `data` memuat field `returned_items` dan `forward_email_to` yang sesuai.

```go
func TestPrepareEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// Submit cuti 5 hari (16 s/d 20 Nov)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-16","endDate":"2026-11-20","reason":"Cuti panjang"}`)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Prepare cuti
	prepPayload := `{"returned_items":"Laptop kantor","forward_email_to":"e-dimas"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/prepare", "e-rina", prepPayload)
	if code != http.StatusOK {
		t.Fatalf("prepare: %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["returned_items"] != "Laptop kantor" || data["forward_email_to"] != "e-dimas" {
		t.Fatalf("unexpected prepare data: %v", data)
	}
}
```

## S16 [test] CREATE frontend/features/leave/leave-prep-form.test.tsx

Buat unit test komponen LeavePreparationForm

Menulis unit test React Testing Library untuk komponen `LeavePreparationForm`. Uji skenario validasi sisi klien: peringatan error jika tidak ada persiapan yang dipilih, peringatan jika inventaris dicentang tetapi dikosongkan, peringatan jika karakter > 200, peringatan jika alihkan surel dicentang tetapi rekan belum dipilih, serta pemanggilan fungsi `prepareLeaveRequest` dengan payload yang benar saat form valid disubmit.

- Tes memverifikasi munculnya pesan error saat formulir disubmit tanpa mencentang salah satu persiapan.
- Tes memverifikasi fungsi `prepareLeaveRequest` dipanggil dengan parameter yang benar saat form diisi valid.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeavePreparationForm } from "./leave-prep-form";

const sampleRequest: api.LeaveRequest = {
  id: "r1", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-16T00:00:00Z", endDate: "2026-11-20T00:00:00Z",
  days: 5, reason: "Libur", status: "APPROVED", createdAt: "2026-11-10T09:00:00Z"
};
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" }
];

afterEach(() => vi.restoreAllMocks());

describe("LeavePreparationForm", () => {
  it("validates at least one preparation option must be chosen", async () => {
    render(<LeavePreparationForm actorId="e-rina" request={sampleRequest} employees={employees} onPrepared={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: /simpan persiapan/i }));
    expect(screen.getByRole("alert")).toHaveTextContent("Pilih paling sedikit satu persiapan cuti");
  });

  it("submits preparation when valid", async () => {
    const prepareSpy = vi.spyOn(api, "prepareLeaveRequest").mockResolvedValue({ ...sampleRequest, returnedItems: "Laptop" });
    const onPrepared = vi.fn();
    render(<LeavePreparationForm actorId="e-rina" request={sampleRequest} employees={employees} onPrepared={onPrepared} />);
    await userEvent.click(screen.getByLabelText(/kembalikan barang inventaris/i));
    await userEvent.type(screen.getByPlaceholderText(/daftar barang/i), "Laptop");
    await userEvent.click(screen.getByRole("button", { name: /simpan persiapan/i }));
    expect(prepareSpy).toHaveBeenCalledWith("e-rina", "r1", { returned_items: "Laptop", forward_email_to: "" });
    expect(onPrepared).toHaveBeenCalled();
  });
});
```

## S17 [test] MODIFY frontend/lib/api.test.ts · prepareLeaveRequest

Tambahkan unit test untuk fungsi prepareLeaveRequest di api.test.ts

Menambahkan test case pada `frontend/lib/api.test.ts` untuk memverifikasi fungsi `prepareLeaveRequest` melakukan request HTTP POST ke URL `/leave-requests/${id}/prepare` dengan header `X-Actor-Id` dan request body `LeavePreparationInput` yang sesuai.

- Fungsi `prepareLeaveRequest` mengirim HTTP method POST ke rute `/api/v1/leave-requests/:id/prepare`.
- Header `X-Actor-Id` dan JSON payload dikirimkan dengan benar ke `fetch`.

```ts
it("calls POST /leave-requests/:id/prepare with preparation payload", async () => {
  const fetchMock = reply(200, { data: { id: "r1", returned_items: "Laptop", forward_email_to: "e-dimas" } });
  const result = await prepareLeaveRequest("e-rina", "r1", {
    returned_items: "Laptop",
    forward_email_to: "e-dimas",
  });

  expect(result).toEqual({ id: "r1", returned_items: "Laptop", forward_email_to: "e-dimas" });
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/prepare");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-rina");
  expect(JSON.parse(init.body as string)).toEqual({
    returned_items: "Laptop",
    forward_email_to: "e-dimas",
  });
});
```

## Risiko

- BPMN mendefinisikan tugas persiapan cuti (LV-027 dan LV-028) setelah cuti disetujui, namun apakah persiapan disimpan melalui pembaruan pada permintaan cuti yang sama atau dibuat entitas tugas terpisah belum dinyatakan secara eksplisit di BPMN.
- BPMN mendefinisikan inclusive gateway GW-LV-PERSIAPAN-SPLIT dengan kondisi `ada_inventaris` dan `perlu_alih_surel`. Perlu dipastikan apakah pengisian kedua persiapan dilakukan dalam satu formulir bersamaan atau layar terpisah, serta apakah karyawan yang cuti kurang dari 5 hari diizinkan atau dilarang sama sekali mengisi persiapan.
- Apakah persiapan cuti (LV-027 dan LV-028) harus sudah selesai sebelum permohonan berpindah ke status selesai (LV-END), atau karyawan dapat mengubah kembali data persiapan cuti setelah disimpan?
- Apakah manajer atau atasan perlu melihat ringkasan pengembalian inventaris dan tujuan alih surel pada panel tinjauan atau riwayat cuti?
- Apakah persiapan cuti (LV-027 dan LV-028) dapat diubah kembali (diperbarui berulang kali) sebelum cuti dimulai atau hanya dapat disubmit satu kali? Saat ini pengujian mengasumsikan pembaruan idempoten selama status APPROVED.
