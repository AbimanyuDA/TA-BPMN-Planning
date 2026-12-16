# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_emergency_contact_and_suggested_dates.up.sql

Buat migrasi skema untuk kontak darurat dan usulan tanggal alternatif

Menambahkan kolom emergency_contact_name dan emergency_contact_phone (keduanya teks opsional secara default, diisi saat konfirmasi LV-025), serta kolom suggested_start_date dan suggested_end_date (opsional, untuk usulan atasan pada LV-026) pada tabel leave_requests. Menambahkan constraint pemeriksaan batas rentang usulan tanggal jika keduanya diisi: rentang usulan valid (suggested_end_date >= suggested_start_date) dan durasi maksimal 30 hari.

- Migrasi 000003_emergency_contact_and_suggested_dates.up.sql dapat dijalankan tanpa error pada basis data PostgreSQL.
- Kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date tersedia di tabel leave_requests.
- Constraint check_suggested_dates menolak rentang tanggal di mana suggested_end_date < suggested_start_date atau durasi melebihi 30 hari.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT NOT NULL DEFAULT '',
    ADD COLUMN emergency_contact_phone TEXT NOT NULL DEFAULT '',
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE,
    ADD CONSTRAINT check_suggested_dates CHECK (
        (suggested_start_date IS NULL AND suggested_end_date IS NULL) OR
        (suggested_start_date IS NOT NULL AND suggested_end_date IS NOT NULL AND
         suggested_end_date >= suggested_start_date AND
         (suggested_end_date - suggested_start_date + 1) BETWEEN 1 AND 30)
    );
```

## S2 [db] CREATE backend/migrations/000003_emergency_contact_and_suggested_dates.down.sql

Buat migrasi rollback untuk kontak darurat dan usulan tanggal alternatif

Menghapus constraint check_suggested_dates serta kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date dari tabel leave_requests.

- Migrasi 000003_emergency_contact_and_suggested_dates.down.sql dapat dieksekusi tanpa error dan mengembalikan skema ke versi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_suggested_dates,
    DROP COLUMN IF EXISTS suggested_end_date,
    DROP COLUMN IF EXISTS suggested_start_date,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS emergency_contact_name;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui selectRequest dan pemindaian baris di Store untuk menyertakan kolom kontak darurat dan tanggal usulan

Perbarui query konstan `selectRequest` dan fungsi scanner baris terkait (misalnya saat membaca rincian permohonan atau daftar permohonan) agar menyertakan emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date.

- Query selectRequest membaca kolom kontak darurat dan usulan tanggal alternatif tanpa error sintaks.
- Pemindaian field baru ke struct domain.LeaveRequest berhasil dilakukan.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone,
       r.suggested_start_date, r.suggested_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`
```

## S4 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · SaveDecision

Perbarui SaveDecision dan tambahkan metode untuk konfirmasi kontak darurat

Modifikasi Store.SaveDecision untuk menyimpan suggested_start_date dan suggested_end_date ketika atasan menolak permohonan dan menyertakan usulan tanggal lain (LV-026). Tambahkan metode `SaveEmergencyContact(ctx context.Context, reqID string, name string, phone string, actorID string, trace string) error` untuk memperbarui emergency_contact_name dan emergency_contact_phone pada request bersangkutan serta mencatat event ke leave_events (LV-025).

- SaveEmergencyContact berhasil memperbarui kontak darurat pada leave_requests dan menambahkan entri di leave_events.
- SaveDecision memperbarui suggested_start_date dan suggested_end_date jika disediakan oleh atasan saat penolakan.
- Transaksi di-rollback jika terjadi kegagalan pada update maupun penulisan event.

```go
func (s Store) SaveEmergencyContact(ctx context.Context, id, name, phone, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1`,
			id, name, phone)
		if err != nil {
			return fmt.Errorf("save emergency contact: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrNotFound
		}
		return event(ctx, tx, id, actorID, trace, "CONTACT_CONFIRMED", map[string]string{"name": name, "phone": phone})
	})
}
```

## S5 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain LeaveRequest dan konstanta trace BPMN

Tambahkan trace element BPMN TraceEmergencyContact = "LV-025" dan TraceSuggestDates = "LV-026". Tambahkan field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, dan SuggestedEndDate pada struct domain LeaveRequest. Tambahkan error domain ErrEmergencyContactRequired, ErrSuggestedDatesInvalid, dan ErrSuggestedDatesBeforeToday jika tanggal usulan sebelum hari ini atau durasinya melanggar batas (maksimal 30 hari). Tambahkan validasi tanggal usulan pada domain.

- Struct LeaveRequest memuat field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, dan SuggestedEndDate
- TraceEmergencyContact ("LV-025") dan TraceSuggestDates ("LV-026") didefinisikan
- Error domain untuk validasi kontak darurat dan tanggal usulan tersedia

```go
const (
	TraceSubmit           = "LV-001"
	TraceApprove          = "LV-003"
	TraceReject           = "LV-004"
	TraceEmergencyContact = "LV-025"
	TraceSuggestDates     = "LV-026"
)

var (
	ErrEmergencyContactRequired = errors.New("nama dan nomor telepon kontak darurat wajib diisi")
	ErrSuggestedDatesBeforeToday = errors.New("tanggal usulan tidak boleh sebelum hari ini")
	ErrSuggestedDatesInvalid = errors.New("rentang tanggal usulan tidak valid")
)

type LeaveRequest struct {
	ID                    string
	EmployeeID            string
	EmployeeName          string
	StartDate             time.Time
	EndDate               time.Time
	Days                  int
	Reason                string
	Status                Status
	ReviewerID            string
	ReviewNote            string
	EmergencyContactName  string
	EmergencyContactPhone string
	SuggestedStartDate    *time.Time
	SuggestedEndDate      *time.Time
	CreatedAt             time.Time
	DecidedAt             *time.Time
}
```

## S6 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui Service Store interface, Review logic, dan tambahkan ConfirmEmergencyContact

Perbarui interface Store di package application untuk menyertakan SaveEmergencyContact(ctx, reqID, name, phone, actorID, trace) dan memperbarui SaveDecision untuk menerima parameter usulan tanggal opsional (*time.Time). Tambahkan struct EmergencyContactInput { Name string; Phone string } dan RejectInput { Note string; SuggestedStartDate string; SuggestedEndDate string }. Tambahkan metode Service.ConfirmEmergencyContact(ctx, actorID, reqID, in) yang memvalidasi bahwa hanya pemilik cuti berstatus APPROVED yang dapat mengonfirmasi kontak darurat. Perbarui Review/Reject agar dapat memvalidasi tanggal usulan (tidak boleh sebelum hari ini, durasi 1..30 hari) jika diisi saat penolakan (LV-026).

- Karyawan hanya dapat mengisi kontak darurat jika request miliknya dan berstatus APPROVED
- Nama dan nomor telepon kontak darurat tidak boleh kosong setelah di-trim
- Atasan dapat menyertakan tanggal usulan saat menolak pengajuan; validasi memastikan tanggal usulan >= hari ini dan durasi <= 30 hari
- Event tersimpan dengan trace LV-025 untuk kontak darurat dan LV-026 / LV-004 untuk penolakan dan usulan tanggal

```go
type EmergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

type RejectInput struct {
	Note               string `json:"note"`
	SuggestedStartDate string `json:"suggested_start_date"`
	SuggestedEndDate   string `json:"suggested_end_date"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, reqID string, in EmergencyContactInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	name := strings.TrimSpace(in.Name)
	phone := strings.TrimSpace(in.Phone)
	if name == "" || phone == "" {
		return domain.ErrEmergencyContactRequired
	}
	req, err := s.Store.FindByID(ctx, reqID)
	if err != nil { return err }
	if req.EmployeeID != actor.ID { return domain.ErrForbidden }
	if req.Status != domain.StatusApproved { return domain.ErrInvalidState }
	return s.Store.SaveEmergencyContact(ctx, reqID, name, phone, actor.ID, domain.TraceEmergencyContact)
}
```

## S7 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint konfirmasi kontak darurat dan sesuaikan handler reject

Tambahkan route `POST /api/v1/leave-requests/{id}/emergency-contact` di `Handler.Register` untuk memproses LV-025. Implementasikan method `h.confirmEmergencyContact` untuk men-decode body `application.EmergencyContactInput` dan memanggil `h.Service.ConfirmEmergencyContact`. Perbarui `h.reject` untuk membaca `application.RejectInput` (yang menyertakan `suggested_start_date` dan `suggested_end_date`) dan memanggil service penolakan yang sesuai.

- Endpoint POST /api/v1/leave-requests/{id}/emergency-contact menerima JSON body { name, phone } dan mengembalikan 200 OK jika sukses
- Request tanpa header X-Actor-Id atau actor tidak sah mengembalikan error yang tepat
- Endpoint POST /api/v1/leave-requests/{id}/reject menerima usulan tanggal opsional

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergencyContact) // LV-025

func (h Handler) confirmEmergencyContact(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.EmergencyContactInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Kontak darurat berhasil disimpan"})
}
```

## S8 [api] MODIFY frontend/lib/api.ts · confirmEmergencyContact

Perbarui type LeaveRequest dan tambahkan fungsi API confirmEmergencyContact serta usulan tanggal

Perbarui interface LeaveRequest di `frontend/lib/api.ts` dengan field `emergency_contact_name`, `emergency_contact_phone`, `suggested_start_date`, dan `suggested_end_date`. Perbarui payload fungsi `rejectLeaveRequest` untuk menerima usulan tanggal opsional. Tambahkan fungsi `confirmEmergencyContact(actorId: string, id: string, input: { name: string; phone: string }): Promise<void>` yang melakukan POST ke endpoint `/leave-requests/${id}/emergency-contact`.

- Fungsi confirmEmergencyContact memanggil POST /leave-requests/${id}/emergency-contact dengan payload { name, phone }
- Interface LeaveRequest mencakup field kontak darurat dan tanggal usulan alternatif

```typescript
export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: 'SUBMITTED' | 'APPROVED' | 'REJECTED';
  reviewer_id?: string;
  review_note?: string;
  emergency_contact_name?: string;
  emergency_contact_phone?: string;
  suggested_start_date?: string;
  suggested_end_date?: string;
  created_at: string;
  decided_at?: string;
}

/** LV-025 Konfirmasi kontak darurat */
export function confirmEmergencyContact(actorId: string, id: string, input: { name: string; phone: string }): Promise<void> {
  return api<void>(`/leave-requests/${id}/emergency-contact`, actorId, { method: 'POST', body: JSON.stringify(input) });
}
```

## S9 [style] MODIFY frontend/features/leave/leave.css · .leave-review__suggest

Tambahkan gaya visual untuk usulan tanggal alternatif dan form kontak darurat

Tambahkan kelas gaya `.leave-review__suggest`, `.leave-contact-form`, dan elemen pembantu terkait ke `leave.css`. Form kontak darurat diletakkan di dalam item permohonan atau card permohonan yang disetujui, dan input tanggal usulan penolakan diletakkan di dalam `.leave-review__item` dengan grid 2 kolom yang rapi saat atasan ingin memberikan alternatif.

- Kelas `.leave-review__suggest` menampilkan tata letak grid dengan pemisah garis putus-putus
- Kelas `.leave-contact-form` menampilkan kotak isian berlatar `var(--color-page)` dengan radius konsisten

```css
.leave-review__suggest {
  display: grid;
  gap: 8px;
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px dashed var(--color-line);
}

.leave-contact-form {
  display: grid;
  gap: 8px;
  margin-top: 8px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
}

.leave-suggested-date {
  display: block;
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
  margin-top: 2px;
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui ReviewItem untuk mendukung input usulan tanggal alternatif saat menolak

Perbarui komponen `ReviewItem` untuk menyertakan input opsional tanggal usulan mulai (`suggestedStartDate`) dan selesai (`suggestedEndDate`) sesuai LV-026 'Usulkan tanggal lain'. Validasi di UI memastikan jika salah satu tanggal diisi, tanggal tidak boleh sebelum hari ini (format YYYY-MM-DD), tanggal selesai >= tanggal mulai, dan rentang tidak lebih dari 30 hari. Sertakan field usulan tanggal ke panggilan `rejectLeaveRequest(actorId, request.id, { note, suggestedStartDate, suggestedEndDate })`.

- Tersedia input tanggal usulan mulai dan selesai pada kartu review atasan
- Validasi menolak pengajuan penolakan jika tanggal usulan sebelum hari ini atau durasi usulan terbalik
- Parameter `suggestedStartDate` dan `suggestedEndDate` terkirim ke `rejectLeaveRequest` saat diisi

```tsx
const [suggestedStart, setSuggestedStart] = useState("");
const [suggestedEnd, setSuggestedEnd] = useState("");

// di dalam fungsi decide(decision):
if (decision === "reject") {
  if (note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (suggestedStart || suggestedEnd) {
    const today = new Date().toISOString().slice(0, 10);
    if (suggestedStart < today) {
      setError("Tanggal usulan tidak boleh sebelum hari ini.");
      return;
    }
    if (suggestedEnd < suggestedStart) {
      setError("Tanggal usulan selesai tidak boleh sebelum tanggal usulan mulai.");
      return;
    }
  }
}
const decided = decision === "approve"
  ? await approveLeaveRequest(actorId, request.id)
  : await rejectLeaveRequest(actorId, request.id, {
      note,
      suggestedStartDate: suggestedStart || undefined,
      suggestedEndDate: suggestedEnd || undefined,
    });
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan tanggal usulan dan form konfirmasi kontak darurat pada LeaveList

Modifikasi `LeaveList` agar menampilkan usulan tanggal alternatif (jika ada pada status REJECTED) pada kolom catatan/status. Tambahkan form konfirmasi kontak darurat inline bagi karyawan jika permohonan berstatus APPROVED dan kontak darurat belum diisi (`emergency_contact_name` kosong), mengimplementasikan LV-025 'Konfirmasi kontak darurat'. Form memanggil `confirmEmergencyContact(actorId, request.id, { name, phone })` dan memicu refresh data setelah berhasil.

- Usulan tanggal dari atasan tampil di daftar cuti karyawan ketika status REJECTED
- Karyawan melihat form input nama dan nomor telepon darurat pada item cuti yang APPROVED
- Setelah kontak darurat dikirim, form menghilang dan menampilkan nama serta nomor telepon darurat tersimpan

```tsx
export function LeaveList({ title, requests, showEmployee, actorId, onAction }: LeaveListProps) {
  // di dalam pemetaan baris tr/td tabel:
  <td>
    <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
    {r.status === "REJECTED" && r.suggested_start_date && r.suggested_end_date && (
      <span className="leave-suggested-date">
        Usulan: {formatRange(r.suggested_start_date, r.suggested_end_date)}
      </span>
    )}
    {!showEmployee && r.status === "APPROVED" && !r.emergency_contact_phone && (
      <EmergencyContactForm actorId={actorId} requestId={r.id} onSubmitted={onAction} />
    )}
    {r.emergency_contact_phone && (
      <span className="leave-suggested-date">Kontak: {r.emergency_contact_name} ({r.emergency_contact_phone})</span>
    )}
  </td>
```

## S12 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Hubungkan prop actorId dan handler reload ke LeaveList pada LeaveWorkspace

Perbarui pemanggilan `<LeaveList />` di dalam `LeaveWorkspace` agar meneruskan `actorId={actor.id}` dan `onAction={reload}` sehingga aksi konfirmasi kontak darurat pada baris cuti karyawan dapat menyegarkan daftar permintaan secara otomatis.

- Prop `actorId` dan `onAction` diteruskan ke `LeaveList` tanpa error type TypeScript
- Setelah konfirmasi kontak darurat berhasil, data daftar cuti dimuat ulang melalui `reload`

```tsx
<LeaveList
  title={manager ? "Semua permintaan" : "Permintaan saya"}
  requests={requests}
  showEmployee={manager}
  actorId={actor.id}
  onAction={reload}
/>
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · SaveEmergencyContact

Perbarui test double Store leavetest dengan SaveEmergencyContact dan dukungan tanggal usulan

Perbarui implementasi `leavetest.Store` agar memenuhi interface `application.Store` yang baru. Tambahkan metode `SaveEmergencyContact(ctx context.Context, id, name, phone, actorID, trace string) error` yang memperbarui `EmergencyContactName` dan `EmergencyContactPhone` pada request di memori dan mencatat `Event{RequestID: id, Trace: trace}` ke slice `Log`. Pastikan `SaveDecision` juga menyimpan field `SuggestedStartDate` dan `SuggestedEndDate` jika ada.

- Store mengimplementasikan SaveEmergencyContact dengan benar.
- Pencatatan event dengan trace 'LV-025' tersimpan di Log test store.
- Semua pengujian yang menggunakan leavetest.NewStore() dapat mengompilasi dan mengeksekusi metode SaveEmergencyContact.

```go
func (s *Store) SaveEmergencyContact(_ context.Context, id, name, phone, actorID, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.EmergencyContactName = name
	r.EmergencyContactPhone = phone
	s.Saved[id] = r
	s.Log = append(s.Log, Event{RequestID: id, Trace: trace})
	return nil
}
```

## S14 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestSuggestedDatesValidation

Tambahkan unit test domain untuk validasi usulan tanggal lain

Tambahkan pengujian unit di `leave_request_test.go` untuk memvalidasi tanggal alternatif pada LV-026 'Usulkan tanggal lain'. Uji skenario: usulan tanggal valid (durasi <= 30 hari dan tidak sebelum hari ini), usulan tanggal selesai sebelum tanggal mulai (mengembalikan `ErrSuggestedDatesInvalid`), tanggal usulan sebelum hari ini (mengembalikan `ErrSuggestedDatesBeforeToday`), dan durasi rentang usulan melebihi 30 hari (mengembalikan `ErrSuggestedDatesInvalid`).

- Pengujian memverifikasi penolakan usulan tanggal sebelum hari ini dengan ErrSuggestedDatesBeforeToday.
- Pengujian memverifikasi penolakan usulan tanggal selesai sebelum mulai atau lebih dari 30 hari dengan ErrSuggestedDatesInvalid.
- Semua pengujian domain lolos (go test ./backend/internal/leave/domain/...).

```go
func TestSuggestedDatesValidation(t *testing.T) {
	today := time.Date(2026, 11, 10, 0, 0, 0, 0, time.UTC)
	start := today.AddDate(0, 0, 1)
	end := start.AddDate(0, 0, 2)

	// Kasus tanggal selesai sebelum mulai
	if err := domain.ValidateSuggestedDates(&end, &start, today); !errors.Is(err, domain.ErrSuggestedDatesInvalid) {
		t.Fatalf("want ErrSuggestedDatesInvalid, got %v", err)
	}
	// Kasus tanggal sebelum hari ini
	past := today.AddDate(0, 0, -1)
	if err := domain.ValidateSuggestedDates(&past, &end, today); !errors.Is(err, domain.ErrSuggestedDatesBeforeToday) {
		t.Fatalf("want ErrSuggestedDatesBeforeToday, got %v", err)
	}
	// Kasus durasi lebih dari 30 hari
	tooLong := start.AddDate(0, 0, 31)
	if err := domain.ValidateSuggestedDates(&start, &tooLong, today); !errors.Is(err, domain.ErrSuggestedDatesInvalid) {
		t.Fatalf("want ErrSuggestedDatesInvalid, got %v", err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestConfirmEmergencyContactAndRejectWithSuggestedDates

Tambahkan unit test application service untuk ConfirmEmergencyContact dan penolakan dengan usulan tanggal

Tambahkan pengujian di `service_test.go`: 1) `TestConfirmEmergencyContact` yang memvalidasi bahwa hanya karyawan pemilik yang bisa mengisi kontak darurat saat status permohonan APPROVED, nama dan nomor telepon wajib diisi (ErrEmergencyContactRequired), serta trace domain.TraceEmergencyContact (LV-025) dicatat di store log; 2) `TestRejectWithSuggestedDates` yang memvalidasi atasan menolak permohonan dengan menyertakan usulan tanggal alternatif valid yang memicu event domain.TraceReject dan domain.TraceSuggestDates (LV-026).

- Pengujian memastikan ConfirmEmergencyContact menolak jika permohonan belum APPROVED.
- Pengujian memastikan actor selain pemilik permohonan mendapat ErrForbidden.
- Pengujian memastikan trace event 'LV-025' tersimpan saat konfirmasi kontak darurat berhasil.
- Pengujian penolakan dengan tanggal usulan yang valid menyimpan tanggal usulan ke permohonan.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)
	// Cuti belum APPROVED
	err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", req.ID, EmergencyContactInput{Name: "Bapak", Phone: "08123"})
	if !errors.Is(err, domain.ErrInvalidState) {
		t.Fatalf("want ErrInvalidState, got %v", err)
	}
	// Setujui cuti dahulu
	_ = svc.Approve(context.Background(), "e-budi", req.ID)
	// Coba isi oleh orang lain (forbidden)
	err = svc.ConfirmEmergencyContact(context.Background(), "e-dimas", req.ID, EmergencyContactInput{Name: "Bapak", Phone: "08123"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	// Isi kontak darurat dengan benar
	err = svc.ConfirmEmergencyContact(context.Background(), "e-rina", req.ID, EmergencyContactInput{Name: "Bapak", Phone: "08123"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceEmergencyContact {
		t.Fatalf("want trace %s, got %s", domain.TraceEmergencyContact, store.Log[len(store.Log)-1].Trace)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestEmergencyContactEndpointAndRejectWithSuggestedDates

Tambahkan pengujian HTTP handler untuk konfirmasi kontak darurat dan penolakan dengan usulan tanggal

Tambahkan pengujian di `handler_test.go` untuk menguji endpoint HTTP: 1) `POST /api/v1/leave-requests/{id}/emergency-contact` dengan payload JSON `{name, phone}` mengembalikan status 200 OK ketika diajukan oleh pemohon pada request berstatus APPROVED; 2) Pengujian penolakan `POST /api/v1/leave-requests/{id}/reject` dengan body `RejectInput` yang memiliki `suggested_start_date` dan `suggested_end_date` mengembalikan status 200 OK dan menyimpan data usulan.

- Endpoint POST /api/v1/leave-requests/{id}/emergency-contact mengembalikan 200 OK saat input valid.
- Trace 'LV-025' tersimpan saat handler emergency contact dipanggil.
- Endpoint POST /api/v1/leave-requests/{id}/reject mendukung payload usulan tanggal alternatif.
- Semua pengujian handler berhasil dijalankan (go test ./backend/internal/leave/adapter/http/...).

```go
func TestEmergencyContactEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	contactBody := `{"name":"Dewi","phone":"08123456789"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", contactBody)
	if code != http.StatusOK {
		t.Fatalf("emergency contact: %d %v", code, body)
	}
	lastEvent := store.Log[len(store.Log)-1]
	if lastEvent.Trace != "LV-025" {
		t.Fatalf("want trace LV-025, got %s", lastEvent.Trace)
	}
}
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui pengujian LeaveReviewPanel untuk input tanggal usulan alternatif saat menolak

Modifikasi dan tambahkan test case di `leave-review-panel.test.tsx`: 1) Sesuaikan test case penolakan yang ada agar sesuai dengan pemanggilan `rejectLeaveRequest(actorId, id, { note, suggestedStartDate, suggestedEndDate })`; 2) Tambahkan test case validasi batas tanggal usulan: menampilkan pesan kesalahan jika tanggal usulan sebelum hari ini, atau tanggal selesai sebelum tanggal mulai; 3) Tambahkan test case pengiriman penolakan yang menyertakan tanggal usulan alternatif valid dan memastikan payload diteruskan ke fungsi API.

- Pengujian yang ada disesuaikan dengan parameter pemanggilan rejectLeaveRequest yang baru.
- Pengujian memverifikasi pesan kesalahan muncul jika tanggal usulan sebelum hari ini atau tanggal selesai sebelum tanggal mulai.
- Pengujian memverifikasi payload tanggal usulan terkirim saat form penolakan disubmit.

```tsx
it("sends suggested dates when provided on reject", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Catatan (wajib bila ditolak)"), "Jadwal padat");
  const startInput = screen.getByLabelText(/Usulan mulai/i);
  const endInput = screen.getByLabelText(/Usulan selesai/i);
  await user.type(startInput, "2026-12-01");
  await user.type(endInput, "2026-12-03");
  await user.click(screen.getByRole("button", { name: "Tolak" }));

  expect(reject).toHaveBeenCalledWith("e-budi", "r1", {
    note: "Jadwal padat",
    suggestedStartDate: "2026-12-01",
    suggestedEndDate: "2026-12-03",
  });
});
```

## S18 [test] CREATE frontend/features/leave/leave-list.test.tsx

Buat unit test frontend untuk LeaveList dan EmergencyContactForm

Buat file test `frontend/features/leave/leave-list.test.tsx` untuk menguji: 1) Tampilan tanggal usulan alternatif pada permohonan berstatus REJECTED jika field `suggested_start_date` dan `suggested_end_date` ada; 2) Kemunculan form kontak darurat untuk permohonan APPROVED milik karyawan yang belum memiliki kontak darurat; 3) Interaksi pengisian form kontak darurat memanggil API `confirmEmergencyContact(actorId, reqId, { name, phone })` dan memicu callback `onAction` setelah sukses.

- Tes memverifikasi form kontak darurat muncul saat request APPROVED dan nomor telepon darurat belum ada.
- Tes memverifikasi fungsi confirmEmergencyContact dipanggil dengan payload yang sesuai saat disubmit.
- Tes memverifikasi tampilan usulan tanggal muncul pada baris permohonan yang ditolak dengan tanggal usulan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveList } from "./leave-list";

afterEach(() => vi.restoreAllMocks());

describe("LeaveList & EmergencyContactForm", () => {
  it("renders emergency contact form for approved request and submits", async () => {
    const confirm = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue();
    const onAction = vi.fn();
    const req: api.LeaveRequest = {
      id: "r1", employee_id: "e-rina", employee_name: "Rina",
      start_date: "2026-11-17", end_date: "2026-11-19", days: 3,
      reason: "Cuti", status: "APPROVED", created_at: "2026-11-10",
    };
    render(<LeaveList title="Permintaan saya" requests={[req]} showEmployee={false} actorId="e-rina" onAction={onAction} />);
    const user = userEvent.setup();
    await user.type(screen.getByPlaceholderText(/Nama kontak darurat/i), "Bapak Joko");
    await user.type(screen.getByPlaceholderText(/Nomor telepon/i), "08123456789");
    await user.click(screen.getByRole("button", { name: "Simpan Kontak" }));
    expect(confirm).toHaveBeenCalledWith("e-rina", "r1", { name: "Bapak Joko", phone: "08123456789" });
  });
});
```

## Risiko

- BPMN tidak mendefinisikan apakah tanggal usulan atasan (LV-026) langsung mengubah tanggal cuti yang diajukan atau hanya sebagai catatan rekomendasi bagi karyawan untuk pengajuan ulang.
- BPMN tidak menjelaskan status spesifik permohonan setelah kontak darurat dikonfirmasi (LV-025) ketika berjalan secara paralel dengan proses lainnya.
- BPMN tidak menentukan apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum cuti berlangsung atau apakah pengajuan dapat diselesaikan tanpa pengisian kontak darurat.
- BPMN tidak menjelaskan alur lanjutan jika karyawan menerima usulan tanggal lain dari atasan (LV-026), apakah otomatis membuat draf pengajuan baru atau hanya berupa catatan informatif pada penolakan.
- BPMN tidak mendefinisikan apakah karyawan wajib mengonfirmasi kontak darurat sebelum tanggal cuti dimulai atau apakah ada tenggat waktu tertentu; saat ini konfirmasi dapat dilakukan kapan saja setelah status APPROVED.
- Apakah karyawan diperbolehkan mengubah atau memperbarui kontak darurat jika terdapat kesalahan pengetikan setelah konfirmasi pertama kali dilakukan?
- Apakah karyawan dapat langsung menerima/mengajukan kembali tanggal cuti yang diusulkan oleh atasan secara otomatis dalam 1 klik dari tampilan daftar permohonan?
