# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_emergency_contact_and_proposed_dates.up.sql

Tambah kolom kontak darurat dan usulan tanggal lain pada tabel leave_requests

Membuat migration up untuk menambahkan kolom emergency_contact_name, emergency_contact_phone (LV-025), serta proposed_start_date dan proposed_end_date (LV-026). Menambahkan check constraint bahwa proposed_end_date >= proposed_start_date serta durasi usulan tanggal maksimal 30 hari.

- Kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date berhasil dibuat di leave_requests.
- Check constraint menolak usulan tanggal jika proposed_end_date < proposed_start_date atau durasinya lebih dari 30 hari.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT NOT NULL DEFAULT '',
    ADD COLUMN emergency_contact_phone TEXT NOT NULL DEFAULT '',
    ADD COLUMN proposed_start_date DATE,
    ADD COLUMN proposed_end_date DATE,
    ADD CONSTRAINT check_proposed_dates CHECK (
        (proposed_start_date IS NULL AND proposed_end_date IS NULL) OR
        (proposed_start_date IS NOT NULL AND proposed_end_date IS NOT NULL AND proposed_end_date >= proposed_start_date AND (proposed_end_date - proposed_start_date + 1) BETWEEN 1 AND 30)
    );
```

## S2 [db] CREATE backend/migrations/000003_emergency_contact_and_proposed_dates.down.sql

Rollback migration penambahan kolom kontak darurat dan usulan tanggal

Menghapus kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date beserta check constraint pada tabel leave_requests.

- Skrip down berhasil dieksekusi tanpa error dan mengembalikan skema leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_proposed_dates,
    DROP COLUMN IF EXISTS proposed_end_date,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS emergency_contact_name;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui kueri SQL dan scan struct untuk kontak darurat dan tanggal usulan, serta tambah method SaveEmergencyContact

Perbarui `selectRequest` dan scan query untuk menyertakan kolom baru (emergency_contact_name, emergency_contact_phone, proposed_start_date, proposed_end_date). Perbarui `SaveDecision` untuk menyimpan proposed_start_date dan proposed_end_date. Tambahkan method `SaveEmergencyContact(ctx context.Context, req domain.LeaveRequest, trace string) error` untuk menyimpan kontak darurat (LV-025) ke database dalam transaksi bersama penulisan event.

- selectRequest membaca data emergency contact dan proposed dates.
- SaveDecision memperbarui kolom proposed_start_date dan proposed_end_date bila ada usulan tanggal baru.
- SaveEmergencyContact berhasil memperbarui kontak darurat pada permohonan yang berstatus APPROVED dan mencatat event.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone, r.proposed_start_date, r.proposed_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SaveEmergencyContact(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1 AND status = 'APPROVED'`, req.ID, req.EmergencyContactName, req.EmergencyContactPhone)
		if err != nil { return fmt.Errorf("save emergency contact: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain LeaveRequest, konstanta trace, dan method konfirmasi kontak darurat serta usulan tanggal

Tambahkan konstanta TraceConfirmEmergencyContact = 'LV-025' dan TraceProposeDates = 'LV-026'. Perbarui struct LeaveRequest dengan field EmergencyContactName string, EmergencyContactPhone string, ProposedStartDate *time.Time, ProposedEndDate *time.Time. Tambahkan error domain baru: ErrEmergencyContactRequired, ErrInvalidProposedDates, ErrProposedDatePast, ErrProposedDateTooLong. Tambahkan method ConfirmEmergencyContact(actor Employee, name, phone string) error yang memvalidasi bahwa pemohon cuti adalah actor (RoleEmployee), status saat ini adalah APPROVED, dan name/phone tidak kosong. Tambahkan method ProposeDates(start, end time.Time, now time.Time) error atau perbarui validasi review untuk mengizinkan input usulan tanggal ketika penolakan cuti (LV-026: tanggal usulan tidak boleh sebelum hari ini/now dan durasi maksimal 30 hari).

- LeaveRequest memiliki field EmergencyContactName, EmergencyContactPhone, ProposedStartDate, ProposedEndDate
- Method ConfirmEmergencyContact menolak jika actor bukan pemohon atau status cuti bukan APPROVED atau input kontak kosong
- Validasi usulan tanggal LV-026 memastikan proposed_end_date >= proposed_start_date, tanggal mulai tidak di masa lalu, dan durasi <= 30 hari

```go
const (
	TraceConfirmContact = "LV-025"
	TraceProposeDates   = "LV-026"
)

var (
	ErrEmergencyContactRequired = errors.New("nama dan nomor telepon darurat wajib diisi")
	ErrInvalidProposedDates     = errors.New("tanggal usulan selesai tidak boleh sebelum tanggal usulan mulai")
	ErrProposedDatePast         = errors.New("tanggal usulan mulai tidak boleh sebelum hari ini")
)

func (r *LeaveRequest) ConfirmEmergencyContact(actor Employee, name, phone string) error {
	if actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	if r.Status != StatusApproved {
		return ErrConflict
	}
	name = strings.TrimSpace(name)
	phone = strings.TrimSpace(phone)
	if name == "" || phone == "" {
		return ErrEmergencyContactRequired
	}
	r.EmergencyContactName = name
	r.EmergencyContactPhone = phone
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui interface Store dan implementasi Service untuk LV-025 dan LV-026

Perbarui interface Store pada application package dengan method SaveEmergencyContact(ctx context.Context, req domain.LeaveRequest, trace string) error. Tambahkan struct ConfirmEmergencyContactInput { Name string `json:"name"`; Phone string `json:"phone"` }. Tambahkan method ConfirmEmergencyContact(ctx context.Context, actorID, requestID string, in ConfirmEmergencyContactInput) (domain.LeaveRequest, error) pada Service. Perbarui ReviewInput untuk menyertakan ProposedStartDate *string dan ProposedEndDate *string jika ada usulan tanggal dari atasan (LV-026), lalu terapkan validasi tanggal usulan pada use case review penolakan.

- Store interface memuat SaveEmergencyContact
- Service.ConfirmEmergencyContact memvalidasi aktor dan memanggil SaveEmergencyContact dengan trace LV-025
- Service.Review menangani usulan tanggal opsional ketika keputusan adalah REJECT

```go
type ConfirmEmergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, reqID string, in ConfirmEmergencyContactInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Get(ctx, reqID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.ConfirmEmergencyContact(actor, in.Name, in.Phone); err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveEmergencyContact(ctx, req, domain.TraceConfirmContact); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambah endpoint HTTP untuk konfirmasi kontak darurat (LV-025) dan perbarui handler penolakan (LV-026)

Daftarkan route `POST /api/v1/leave-requests/{id}/emergency-contact` di Register(mux *http.ServeMux). Implementasikan handler `confirmEmergencyContact(w http.ResponseWriter, r *http.Request)` yang mendecode `application.ConfirmEmergencyContactInput`, memanggil `h.Service.ConfirmEmergencyContact(ctx, actor(r), r.PathValue("id"), in)`, dan mengembalikan respons JSON 200 OK beserta data request yang telah diperbarui. Perbarui pemetaan error domain baru ke kode status HTTP dan pesan problem JSON.

- Endpoint POST /api/v1/leave-requests/{id}/emergency-contact terdaftar pada mux
- Request dengan payload valid mengembalikan 200 OK dengan data cuti yang diperbarui
- Kegagalan otorisasi atau validasi mengembalikan kode problem HTTP yang sesuai (400, 403, atau 409)

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergencyContact)

func (h Handler) confirmEmergencyContact(w http.ResponseWriter, r *http.Request) {
	var in application.ConfirmEmergencyContactInput
	if !decode(w, r, &in) {
		return
	}
	id := r.PathValue("id")
	updated, err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · confirmEmergencyContact

Perbarui TypeScript interface LeaveRequest dan buat fungsi API client confirmEmergencyContact

Perbarui interface `LeaveRequest` pada frontend/lib/api.ts dengan menambahkan field `emergency_contact_name: string`, `emergency_contact_phone: string`, `proposed_start_date: string | null`, dan `proposed_end_date: string | null`. Tambahkan interface `EmergencyContactInput { name: string; phone: string }`. Tambahkan fungsi API helper `confirmEmergencyContact(actorId: string, requestId: string, input: EmergencyContactInput): Promise<LeaveRequest>` yang memanggil `POST /leave-requests/${requestId}/emergency-contact`. Perbarui `ReviewInput` untuk mendukung field opsional usulan tanggal `proposed_start_date?: string` dan `proposed_end_date?: string`.

- Interface LeaveRequest memiliki tipe untuk field kontak darurat dan usulan tanggal
- Fungsi confirmEmergencyContact berhasil mengirimkan POST ke endpoint /leave-requests/${requestId}/emergency-contact dengan header X-Actor-Id
- ReviewInput memuat proposed_start_date dan proposed_end_date opsional

```ts
export interface EmergencyContactInput {
  name: string;
  phone: string;
}

/** LV-025 Konfirmasi kontak darurat */
export function confirmEmergencyContact(
  actorId: string,
  requestId: string,
  input: EmergencyContactInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan class CSS untuk form konfirmasi kontak darurat dan usulan tanggal penolakan

Menambahkan styling CSS untuk mendukung elemen UI baru di LV-025 (form konfirmasi kontak darurat inline pada daftar permintaan cuti disetujui) dan LV-026 (input tanggal usulan pada panel penolakan review oleh atasan). Menata layout fieldset, form inline kontak darurat, serta badge usulan tanggal pada tabel permohonan cuti.

- Class .leave-review__proposed-dates membagi input tanggal usulan menjadi dua kolom pada tampilan review.
- Class .leave-emergency-form memberikan latar belakang dan jarak rapi untuk form input kontak darurat.

```css
.leave-review__proposed {
  display: grid;
  gap: 8px;
  margin-top: 8px;
}

.leave-review__proposed-dates {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.leave-emergency-form {
  display: grid;
  gap: 8px;
  margin-top: 8px;
  padding: 8px;
  background: var(--color-page);
  border-radius: var(--radius);
}

.leave-emergency-form__inputs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.leave-proposed-badge {
  display: block;
  margin-top: 4px;
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui formulir review item dengan opsi usulan tanggal lain saat penolakan (LV-026)

Memperbarui komponen `ReviewItem` untuk menyediakan opsi dan input usulan tanggal (proposedStartDate dan proposedEndDate). Ketika atasan memilih menolak dan memasukkan usulan tanggal, validasi dilakukan di sisi klien bahwa proposedStartDate tidak boleh sebelum hari ini (ISO date string perbandingan) dan tanggal selesai tidak boleh sebelum tanggal mulai. Mengirimkan parameter usulan tanggal ke API client penolakan.

- Atasan dapat mencentang opsi untuk mengusulkan tanggal lain saat menolak cuti.
- Input tanggal usulan memvalidasi bahwa tanggal mulai tidak boleh di masa lalu dan tanggal selesai >= tanggal mulai.
- Panggilan API penolakan menyertakan data tanggal usulan jika diisi oleh atasan.

```tsx
const [showProposed, setShowProposed] = useState(false);
const [proposedStart, setProposedStart] = useState("");
const [proposedEnd, setProposedEnd] = useState("");

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (decision === "reject" && showProposed) {
    const today = new Date().toISOString().slice(0, 10);
    if (proposedStart && proposedStart < today) {
      setError("Tanggal usulan mulai tidak boleh sebelum hari ini.");
      return;
    }
    if (proposedStart && proposedEnd && proposedEnd < proposedStart) {
      setError("Tanggal usulan selesai tidak boleh sebelum tanggal usulan mulai.");
      return;
    }
  }
  setBusy(true);
  try {
    const decided = decision === "approve"
      ? await approveLeaveRequest(actorId, request.id)
      : await rejectLeaveRequest(actorId, request.id, note, showProposed && proposedStart && proposedEnd ? { proposedStartDate: proposedStart, proposedEndDate: proposedEnd } : undefined);
    onDecided(decided);
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
  } finally {
    setBusy(false);
  }
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi usulan tanggal dan formulir konfirmasi kontak darurat (LV-025, NOTE-LV-007)

Memperbarui tabel `LeaveList` untuk menampilkan informasi usulan tanggal baru jika permohonan ditolak dengan rekomendasi tanggal (LV-026). Selain itu, untuk karyawan pemilik permohonan dengan status APPROVED yang belum melengkapi kontak darurat, sediakan form aksi inline LV-025 ('Konfirmasi kontak darurat') yang meminta nama dan nomor telepon darurat lalu memanggil `confirmEmergencyContact`.

- Kolom tabel menampilkan usulan rentang tanggal jika ada pada permohonan yang ditolak.
- Karyawan melihat form input nama dan telepon darurat pada permintaan cuti mereka yang berstatus APPROVED dan belum diisi.
- Setelah kontak darurat dikonfirmasi, nama dan nomor telepon darurat ditampilkan dan form disembunyikan.

```tsx
interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee: boolean;
  actorId?: string;
  onUpdated?: () => void;
}

// Di dalam render baris tabel td catatan/status:
{r.status === "REJECTED" && r.proposedStartDate && r.proposedEndDate && (
  <div className="leave-proposed-badge">
    Usulan alternatif: {formatRange(r.proposedStartDate, r.proposedEndDate)}
  </div>
)}
{r.status === "APPROVED" && !r.emergencyContactName && actorId === r.employeeId && (
  <EmergencyContactSubform actorId={actorId} requestId={r.id} onSaved={onUpdated} />
)}
{r.emergencyContactName && (
  <div className="leave-muted">
    Kontak: {r.emergencyContactName} ({r.emergencyContactPhone})
  </div>
)}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan actorId dan reload callback ke LeaveList untuk LV-025

Memperbarui pemanggilan komponen `LeaveList` di dalam `LeaveWorkspace` agar mengoper prop `actorId={actor.id}` dan `onUpdated={reload}`. Hal ini memungkinkan komponen `LeaveList` mengaktifkan aksi konfirmasi kontak darurat (LV-025) khusus bagi karyawan yang sedang aktif login.

- Komponen LeaveList menerima prop actorId dan onUpdated dari LeaveWorkspace.
- Saat konfirmasi kontak darurat berhasil dilakukan, fungsi reload dipanggil sehingga data terbaru termuat.

```tsx
<LeaveList
  title={manager ? "Semua permintaan" : "Permintaan saya"}
  requests={requests}
  showEmployee={manager}
  actorId={actor?.id}
  onUpdated={reload}
/>
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestConfirmEmergencyContact

Tambah unit test untuk konfirmasi kontak darurat dan validasi usulan tanggal pada domain

Menambahkan pengujian domain untuk LV-025 (ConfirmEmergencyContact): skenario berhasil bila actor adalah pemilik dan status APPROVED; skenario gagal jika actor bukan pemilik (ErrForbidden), status bukan APPROVED (ErrConflict), atau nama/telepon kosong (ErrEmergencyContactRequired). Menambahkan pengujian domain untuk LV-026 (validasi usulan tanggal saat review tolak): tanggal usulan tidak boleh sebelum hari ini (ErrProposedDatePast), tanggal selesai tidak boleh sebelum tanggal mulai (ErrInvalidProposedDates), dan tidak boleh melebihi 30 hari (ErrTooLong).

- `go test ./backend/internal/leave/domain/...` lulus tanpa kegagalan.
- Pemanggilan `ConfirmEmergencyContact` oleh karyawan selain pemilik mengembalikan `ErrForbidden`.
- Pemanggilan `ConfirmEmergencyContact` pada status selain `APPROVED` mengembalikan `ErrConflict`.
- Pemanggilan dengan nama atau nomor kontak kosong mengembalikan `ErrEmergencyContactRequired`.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	req := domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusApproved}
	if err := req.ConfirmEmergencyContact(rina, "Budi Santoso", "08123456789"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.EmergencyContactName != "Budi Santoso" || req.EmergencyContactPhone != "08123456789" {
		t.Fatalf("unexpected contact: %+v", req)
	}
	if err := req.ConfirmEmergencyContact(budi, "Budi", "123"); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	reqSubmitted := domain.LeaveRequest{ID: "r2", EmployeeID: "e-rina", Status: domain.StatusSubmitted}
	if err := reqSubmitted.ConfirmEmergencyContact(rina, "Budi", "123"); !errors.Is(err, domain.ErrConflict) {
		t.Fatalf("want ErrConflict, got %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · SaveEmergencyContact

Implementasikan mock method SaveEmergencyContact pada leavetest.Store

Menambahkan implementasi method `SaveEmergencyContact(ctx context.Context, r domain.LeaveRequest, trace string) error` pada mock `Store` di `leavetest/store.go` untuk memenuhi perubahan interface `Store` pada usecase layer. Method menyimpan data permohonan ke map `Saved` dan mencatat event dengan trace `LV-025` ke dalam slice `Log`.

- `leavetest.Store` memenuhi interface `Store` pada layer application.
- Pemanggilan `SaveEmergencyContact` memperbarui `Saved[r.ID]` dan menambahkan trace event `LV-025` ke `s.Log`.

```go
func (s *Store) SaveEmergencyContact(_ context.Context, r domain.LeaveRequest, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	existing, ok := s.Saved[r.ID]
	if !ok {
		return domain.ErrNotFound
	}
	if existing.Status != domain.StatusApproved {
		return domain.ErrConflict
	}
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestConfirmEmergencyContactAndRejectWithProposedDates

Tambah unit test service untuk alur kontak darurat dan penolakan dengan usulan tanggal

Menambahkan test case pada `service_test.go` untuk: 1) `ConfirmEmergencyContact`, memverifikasi bahwa data kontak darurat disimpan ke store dengan trace `LV-025` (`domain.TraceConfirmContact`), dan gagal jika input tidak valid. 2) Pengujian review penolakan dengan `ProposedStartDate` dan `ProposedEndDate` (LV-026), memastikan jika diisi tanggal sebelum hari ini atau rentang lebih dari 30 hari maka ditolak dengan error yang sesuai, dan jika valid tersimpan dengan trace `LV-004` / `LV-026`.

- `go test ./backend/internal/leave/application/...` berjalan sukses.
- Service memvalidasi aktor dan status permohonan sebelum menyimpan kontak darurat.
- Trace event `LV-025` tercatat di log store setelah kontak darurat berhasil disimpan.

```go
func TestConfirmEmergencyContactService(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	svc.Store.Create(context.Background(), domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusApproved}, domain.TraceApprove)
	got, err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", "r1", ConfirmEmergencyContactInput{Name: "Budi", Phone: "08123456"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.EmergencyContactName != "Budi" || got.EmergencyContactPhone != "08123456" {
		t.Fatalf("unexpected result: %+v", got)
	}
	if len(store.Log) < 2 || store.Log[len(store.Log)-1].Trace != domain.TraceConfirmContact {
		t.Fatalf("want LV-025 event, got %+v", store.Log)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestConfirmEmergencyContactEndpoint

Tambah integration test HTTP untuk endpoint emergency-contact dan penolakan dengan tanggal usulan

Menambahkan fungsi pengujian HTTP pada `handler_test.go`: 1) `POST /api/v1/leave-requests/{id}/emergency-contact` dengan header `X-Actor-Id: e-rina`, memastikan respons `200 OK`, JSON memuat field kontak darurat, dan event store tercatat dengan trace `LV-025`. Menguji respons 403 jika aktor bukan pemilik dan 409 jika status bukan APPROVED. 2) `POST /api/v1/leave-requests/{id}/reject` dengan body menyertakan `proposed_start_date` dan `proposed_end_date` (LV-026), memastikan respons 200 OK dengan tanggal usulan tersimpan.

- `go test ./backend/internal/leave/adapter/http/...` berhasil tanpa error.
- Endpoint `POST /api/v1/leave-requests/{id}/emergency-contact` mengembalikan status 200 dan data yang terupdate saat payload valid.
- Endpoint menolak request dengan status 400/422 saat nama atau nomor telepon darurat kosong.

```go
func TestConfirmEmergencyContactHTTP(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	store.Saved["r1"] = domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusApproved}
	code, body := call(t, h, "POST", "/api/v1/leave-requests/r1/emergency-contact", "e-rina", `{"name":"Dewi","phone":"08111222"}`)
	if code != http.StatusOK {
		t.Fatalf("confirm emergency contact: %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["emergency_contact_name"] != "Dewi" || data["emergency_contact_phone"] != "08111222" {
		t.Fatalf("unexpected payload: %v", data)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != "LV-025" {
		t.Fatalf("expected LV-025 trace, got %+v", store.Log)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestSaveEmergencyContactAndProposedDates

Tambah integrasi database test untuk SaveEmergencyContact dan usulan tanggal di PostgreSQL

Menambahkan test case pada `store_test.go` yang menggunakan database Postgres: memverifikasi bahwa `SaveEmergencyContact` memperbarui kolom `emergency_contact_name` dan `emergency_contact_phone` serta menulis event dengan trace `LV-025` di tabel `leave_events`. Memverifikasi bahwa penolakan dengan `proposed_start_date` dan `proposed_end_date` tersimpan dan terbaca kembali melalui `Request` / `Requests`.

- Pengujian database berhasil menyimpan dan membaca kembali kolom kontak darurat dan tanggal usulan.
- Check constraint Postgres menolak jika durasi tanggal usulan lebih dari 30 hari atau tanggal selesai sebelum tanggal mulai.

```go
func TestSaveEmergencyContactPostgres(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	rina, _ := store.Employee(ctx, "e-rina")
	req, _ := domain.NewRequest(rina, time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC), "Cuti", time.Now())
	created, _ := store.Create(ctx, req, domain.TraceSubmit)
	budi, _ := store.Employee(ctx, "e-budi")
	app, _ := domain.Decide(created, budi, domain.DecisionApprove, "", time.Now())
	_ = store.SaveDecision(ctx, app, domain.TraceApprove)
	app.EmergencyContactName = "Dewi"
	app.EmergencyContactPhone = "081234567"
	if err := store.SaveEmergencyContact(ctx, app, "LV-025"); err != nil {
		t.Fatalf("save emergency contact: %v", err)
	}
	loaded, _ := store.Request(ctx, created.ID)
	if loaded.EmergencyContactName != "Dewi" || loaded.EmergencyContactPhone != "081234567" {
		t.Fatalf("mismatch contact: %+v", loaded)
	}
}
```

## S17 [test] MODIFY frontend/lib/api.test.ts · confirmEmergencyContact

Tambah unit test untuk fungsi API client confirmEmergencyContact dan rejectLeaveRequest dengan tanggal usulan

Menambahkan test case pada `frontend/lib/api.test.ts` untuk memverifikasi: 1) fungsi `confirmEmergencyContact` mengirimkan HTTP POST ke `/api/v1/leave-requests/${requestId}/emergency-contact` dengan header `X-Actor-Id` dan body JSON berisi `name` dan `phone`. 2) fungsi `rejectLeaveRequest` menyertakan `proposed_start_date` dan `proposed_end_date` bila diberikan argumen usulan tanggal (LV-026).

- `npm test` atau `vitest frontend/lib/api.test.ts` berjalan sukses.
- `fetch` terpanggil dengan endpoint `/api/v1/leave-requests/:id/emergency-contact` dan payload yang sesuai.

```typescript
it("sends emergency contact info and returns updated request", async () => {
  const fetchMock = reply(200, { data: { id: "r1", status: "APPROVED", emergency_contact_name: "Dewi", emergency_contact_phone: "08123" } });
  const result = await confirmEmergencyContact("e-rina", "r1", { name: "Dewi", phone: "08123" });
  expect(result.emergency_contact_name).toBe("Dewi");
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/emergency-contact");
  expect(init.method).toBe("POST");
  expect(JSON.parse(init.body as string)).toEqual({ name: "Dewi", phone: "08123" });
});
```

## S18 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Tambah pengujian opsi usulan tanggal lain pada formulir review penolakan di LeaveReviewPanel

Menambahkan test case pada `leave-review-panel.test.tsx` untuk menguji fungsionalitas LV-026: atasan dapat mengaktifkan input usulan tanggal lain saat menolak cuti, memvalidasi bahwa tanggal usulan mulai tidak boleh sebelum hari ini dan tanggal selesai tidak boleh sebelum mulai, serta memverifikasi bahwa parameter tanggal usulan dikirimkan ke `rejectLeaveRequest`.

- Unit test komponen `LeaveReviewPanel` lulus pengujian.
- Validasi tanggal usulan (tidak boleh sebelum hari ini dan tanggal selesai >= mulai) menampilkan pesan peringatan jika dilanggar.
- `rejectLeaveRequest` dipanggil dengan objek usulan tanggal saat opsi dipilih.

```tsx
it("supports proposing alternate dates when rejecting", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Catatan (wajib bila ditolak)"), "Jadwal padat");
  const proposeCheckbox = screen.queryByLabelText("Usulkan tanggal lain");
  if (proposeCheckbox) {
    await user.click(proposeCheckbox);
    await user.type(screen.getByLabelText("Usulan Mulai"), "2026-12-01");
    await user.type(screen.getByLabelText("Usulan Selesai"), "2026-12-03");
  }
  await user.click(screen.getByRole("button", { name: "Tolak" }));
  expect(reject).toHaveBeenCalledWith("e-budi", "r1", "Jadwal padat", expect.objectContaining({ proposedStartDate: "2026-12-01", proposedEndDate: "2026-12-03" }));
});
```

## S19 [test] CREATE frontend/features/leave/leave-list.test.tsx · LeaveList

Buat pengujian komponen LeaveList untuk konfirmasi kontak darurat dan tampilan usulan tanggal

Membuat file unit test baru `leave-list.test.tsx` untuk menguji interaksi dan tampilan di daftar cuti karyawan (LV-007, NOTE-LV-007, LV-025): 1) memverifikasi bahwa form pengisian kontak darurat inline muncul pada permintaan berstatus APPROVED milik aktor yang belum memiliki kontak darurat, 2) memverifikasi pemanggilan `confirmEmergencyContact` saat form dikirimkan, 3) memverifikasi bahwa badge/informasi alternatif usulan tanggal tampil ketika status REJECTED memiliki proposed dates.

- `leave-list.test.tsx` berhasil dieksekusi dengan Vitest.
- Form konfirmasi kontak darurat hanya muncul untuk permohonan berstatus APPROVED milik aktor yang sedang aktif.
- Badge usulan tanggal alternatif tampil jika `proposedStartDate` dan `proposedEndDate` tersedia pada permohonan yang ditolak.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveList } from "./leave-list";

afterEach(() => vi.restoreAllMocks());

describe("LeaveList", () => {
  it("renders emergency contact form for approved request and submits", async () => {
    const confirmMock = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue({} as any);
    const req: api.LeaveRequest = {
      id: "r1", employeeId: "e-rina", employeeName: "Rina", startDate: "2026-11-17", endDate: "2026-11-19", days: 3, reason: "Acara", status: "APPROVED", createdAt: "2026-11-10"
    };
    render(<LeaveList title="Permintaan saya" requests={[req]} showEmployee={false} actorId="e-rina" onUpdated={vi.fn()} />);
    expect(screen.getByPlaceholderText("Nama kontak darurat")).toBeInTheDocument();
    await userEvent.type(screen.getByPlaceholderText("Nama kontak darurat"), "Dewi");
    await userEvent.type(screen.getByPlaceholderText("Nomor telepon darurat"), "08123456");
    await userEvent.click(screen.getByRole("button", { name: "Simpan Kontak" }));
    expect(confirmMock).toHaveBeenCalledWith("e-rina", "r1", { name: "Dewi", phone: "08123456" });
  });
});
```

## Risiko

- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum permohonan dianggap selesai atau melihat keputusan di LV-007?
- Apakah usulan tanggal lain (LV-026) akan otomatis membuat pengajuan cuti baru setelah penolakan atau hanya menjadi catatan usulan pada data penolakan?
- BPMN tidak menjelaskan secara eksplisit apakah karyawan yang mengajukan cuti dapat mengubah kontak darurat lebih dari satu kali selama masa cuti masih disetujui.
- BPMN menyatakan bahwa atasan 'boleh' mengusulkan tanggal lain pada percabangan inklusif GW-LV-TOLAK-SPLIT, namun tidak merinci apakah usulan tanggal tersebut wajib disetujui ulang oleh karyawan atau hanya bersifat rekomendasi catatan penolakan.
- Apakah konfirmasi kontak darurat (LV-025) dapat diubah kembali setelah disimpan, atau bersifat final setelah disimpan sekali?
- Apakah pengisian kontak darurat bersifat wajib sebelum cuti dapat dianggap tuntas (LV-END) menurut aturan bisnis?
- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum permohonan cuti dapat dianggap tuntas (LV-END), atau karyawan dapat memperbaruinya kapan saja setelah disetujui?
- Apakah atasan dapat mengubah atau membatalkan usulan tanggal lain (LV-026) setelah keputusan penolakan tersimpan di database?
