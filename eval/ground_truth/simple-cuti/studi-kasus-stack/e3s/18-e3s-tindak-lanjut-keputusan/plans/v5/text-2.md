# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_emergency_contact_and_proposed_dates.up.sql

Buat migrasi skema untuk kontak darurat dan usulan tanggal lain

Menambahkan kolom emergency_contact_name, emergency_contact_phone (LV-025) serta proposed_start_date dan proposed_end_date (LV-026) pada tabel leave_requests, lengkap dengan constraint tanggal usulan (end_date >= start_date dan rentang hari 1-30).

- Migrasi 000003_add_emergency_contact_and_proposed_dates.up.sql berhasil dieksekusi tanpa error.
- Kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date tersedia di tabel leave_requests.
- Penyimpanan usulan tanggal dengan durasi lebih dari 30 hari atau proposed_end_date < proposed_start_date gagal karena melanggar constraint check.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT NOT NULL DEFAULT '',
    ADD COLUMN emergency_contact_phone TEXT NOT NULL DEFAULT '',
    ADD COLUMN proposed_start_date DATE,
    ADD COLUMN proposed_end_date DATE;

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_proposed_dates_check
    CHECK (
        (proposed_start_date IS NULL AND proposed_end_date IS NULL) OR
        (proposed_start_date IS NOT NULL AND proposed_end_date IS NOT NULL AND
         proposed_end_date >= proposed_start_date AND
         (proposed_end_date - proposed_start_date + 1) BETWEEN 1 AND 30)
    );
```

## S2 [db] CREATE backend/migrations/000003_add_emergency_contact_and_proposed_dates.down.sql

Buat migrasi rollback untuk kontak darurat dan usulan tanggal lain

Menghapus constraint leave_requests_proposed_dates_check dan menghapus kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, proposed_end_date dari tabel leave_requests.

- Migrasi 000003_add_emergency_contact_and_proposed_dates.down.sql dapat dieksekusi dengan sukses untuk mengembalikan skema ke versi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_proposed_dates_check;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS proposed_end_date,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS emergency_contact_name;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui selectRequest, Scan, SaveDecision, dan tambahkan SaveEmergencyContact pada Postgres adapter

Perbarui konstanta query selectRequest dan pemindaian (Scan) data permohonan cuti agar mencakup kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, proposed_end_date. Perbarui SaveDecision untuk menyimpan usulan tanggal (LV-026) jika ada saat penolakan/keputusan. Tambahkan metode SaveEmergencyContact untuk menyimpan kontak darurat (LV-025) setelah cuti disetujui.

- Metode query pembacaan leave request mengembalikan emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date.
- SaveDecision dapat memperbarui proposed_start_date dan proposed_end_date ke database saat penolakan disertai usulan tanggal.
- SaveEmergencyContact berhasil memperbarui kontak darurat pada permohonan yang berstatus APPROVED dan membuat baris baru di leave_events.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone, r.proposed_start_date, r.proposed_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SaveEmergencyContact(ctx context.Context, id, actorID, name, phone, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1 AND status = 'APPROVED'`, id, name, phone)
		if err != nil {
			return fmt.Errorf("save emergency contact: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "EMERGENCY_CONTACT_CONFIRMED", map[string]string{"name": name, "phone": phone})
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain LeaveRequest, error domain, dan konstanta trace BPMN

Tambahkan konstanta TraceConfirmEmergencyContact = "LV-025" dan TraceProposeDates = "LV-026". Tambahkan field EmergencyContactName, EmergencyContactPhone, ProposedStartDate, ProposedEndDate (pointer ke time.Time) pada struct LeaveRequest. Tambahkan error domain ErrEmergencyContactRequired, ErrProposedDatePast, ErrProposedDateInvalid, dan metode pembantu untuk validasi usulan tanggal serta konfirmasi kontak darurat.

- Struct LeaveRequest memuat field kontak darurat dan usulan tanggal
- TraceConfirmEmergencyContact bernilai LV-025 dan TraceProposeDates bernilai LV-026
- Error domain ErrEmergencyContactRequired, ErrProposedDatePast, dan ErrProposedDateInvalid tersedia

```go
const (
	TraceSubmit                  = "LV-001"
	TraceApprove                 = "LV-003"
	TraceReject                  = "LV-004"
	TraceConfirmEmergencyContact = "LV-025"
	TraceProposeDates            = "LV-026"
)

var (
	ErrEmergencyContactRequired = errors.New("nama dan nomor kontak darurat wajib diisi")
	ErrProposedDatePast         = errors.New("tanggal usulan tidak boleh sebelum hari ini")
	ErrProposedDateInvalid      = errors.New("rentang tanggal usulan tidak valid")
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
	CreatedAt             time.Time
	DecidedAt             *time.Time
	EmergencyContactName  string
	EmergencyContactPhone string
	ProposedStartDate     *time.Time
	ProposedEndDate       *time.Time
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui interface Store, DTO input, dan usecase Review serta tambahkan usecase ConfirmEmergencyContact

Perbarui ReviewInput untuk menampung field opsional ProposedStartDate dan ProposedEndDate (string YYYY-MM-DD). Pada method Review, jika ada usulan tanggal lain (LV-026), lakukan validasi (tidak boleh sebelum hari ini, end >= start, rentang 1-30 hari) sesuai NOTE-LV-026 dan operasikan ke Store.SaveDecision. Tambahkan DTO ConfirmEmergencyContactInput dan usecase method ConfirmEmergencyContact(ctx, actorID, id, in) yang memvalidasi bahwa hanya pemohon cuti yang dapat mengisi, status harus APPROVED, nama dan telepon tidak kosong, lalu memanggil Store.SaveEmergencyContact dengan TraceConfirmEmergencyContact.

- Reviewer dapat menyertakan usulan tanggal baru saat menolak, dan divalidasi sesuai NOTE-LV-026
- ConfirmEmergencyContact memvalidasi kepemilikan cuti (actorID == req.EmployeeID) dan status APPROVED
- ConfirmEmergencyContact menolak input nama atau telepon kosong dengan ErrEmergencyContactRequired

```go
type ReviewInput struct {
	Note              string  `json:"note"`
	ProposedStartDate *string `json:"proposed_start_date"`
	ProposedEndDate   *string `json:"proposed_end_date"`
}

type ConfirmEmergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, id string, in ConfirmEmergencyContactInput) (domain.LeaveRequest, error) {
	if strings.TrimSpace(in.Name) == "" || strings.TrimSpace(in.Phone) == "" {
		return domain.LeaveRequest{}, domain.ErrEmergencyContactRequired
	}
	req, err := s.Store.FindByID(ctx, id)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actorID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if req.Status != domain.StatusApproved {
		return domain.LeaveRequest{}, domain.ErrConflict
	}
	if err := s.Store.SaveEmergencyContact(ctx, id, actorID, strings.TrimSpace(in.Name), strings.TrimSpace(in.Phone), domain.TraceConfirmEmergencyContact); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.FindByID(ctx, id)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP POST emergency-contact dan sesuaikan handler reject/approve

Tambahkan rute POST /api/v1/leave-requests/{id}/emergency-contact ke Register mux untuk LV-025. Implementasikan method confirmEmergencyContact yang mendecode ConfirmEmergencyContactInput dan memanggil Service.ConfirmEmergencyContact. Perbarui pemetaan error HTTP di helper fail() untuk menangani ErrEmergencyContactRequired, ErrProposedDatePast, dan ErrProposedDateInvalid menjadi status HTTP 400 Bad Request.

- POST /api/v1/leave-requests/{id}/emergency-contact terdaftar dan merespons 200 OK dengan data permohonan terbaru
- Error ErrEmergencyContactRequired, ErrProposedDatePast, dan ErrProposedDateInvalid mengembalikan status 400 Bad Request
- Request tanpa header X-Actor-Id atau bukan milik pemohon cuti menghasilkan status 403 Forbidden

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)               // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve) // LV-002 -> LV-003
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)   // LV-002 -> LV-004
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergencyContact) // LV-025
}

func (h Handler) confirmEmergencyContact(w http.ResponseWriter, r *http.Request) {
	var in application.ConfirmEmergencyContactInput
	if !decode(w, r, &in) {
		return
	}
	id := r.PathValue("id")
	res, err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Perbarui type LeaveRequest dan tambahkan fungsi API confirmEmergencyContact serta perbarui rejectLeaveRequest

Perbarui type LeaveRequest pada frontend/lib/api.ts untuk menyertakan emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date. Perbarui RejectInput untuk mendukung proposed_start_date dan proposed_end_date opsional. Buat fungsi confirmEmergencyContact(actorId: string, id: string, input: { name: string; phone: string }): Promise<LeaveRequest>.

- Type LeaveRequest di TypeScript memiliki field kontak darurat dan tanggal usulan
- Fungsi confirmEmergencyContact memanggil endpoint POST /leave-requests/${id}/emergency-contact dengan header dan payload yang sesuai
- Fungsi penolakan dapat mengirim proposed_start_date dan proposed_end_date

```tsx
export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: 'SUBMITTED' | 'APPROVED' | 'REJECTED';
  reviewer_id: string;
  review_note: string;
  created_at: string;
  decided_at: string | null;
  emergency_contact_name: string;
  emergency_contact_phone: string;
  proposed_start_date: string | null;
  proposed_end_date: string | null;
}

/** LV-025 Konfirmasi kontak darurat */
export function confirmEmergencyContact(
  actorId: string,
  id: string,
  input: { name: string; phone: string }
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/emergency-contact`, actorId, {
    method: 'POST',
    body: JSON.stringify(input),
  });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan class CSS untuk form kontak darurat dan input usulan tanggal

Tambahkan selector styling di frontend/features/leave/leave.css untuk form konfirmasi kontak darurat (.leave-emergency-form) dan kontrol usulan tanggal alternatif pada review item (.leave-review__proposed). Gunakan variabel CSS yang sudah ada untuk border, spacing, dan font size.

- Class CSS .leave-emergency-form, .leave-emergency-form__inputs, dan .leave-review__proposed tersedia di bundle frontend
- Form konfirmasi kontak darurat dan tanggal usulan tampil responsif dan selaras dengan tema Simple Cuti

```css
.leave-emergency-form {
  display: grid;
  gap: 8px;
  margin-top: 10px;
  padding: 10px;
  background: var(--color-page);
  border-radius: var(--radius);
}

.leave-emergency-form__inputs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.leave-review__proposed {
  display: grid;
  gap: 8px;
  margin-top: 8px;
}

.leave-proposed-dates {
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
  margin-top: 4px;
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui ReviewItem untuk mendukung input opsional usulan tanggal lain

Perbarui komponen ReviewItem di frontend/features/leave/leave-review-panel.tsx untuk menambahkan opsi dan input tanggal mulai serta selesai usulan (LV-026). Saat atasan menolak permohonan, jika checkbox atau input tanggal usulan diisi, kirim proposed_start_date dan proposed_end_date ke rejectLeaveRequest. Lakukan validasi sisi klien bahwa tanggal usulan tidak boleh sebelum hari ini dan tanggal selesai usulan tidak sebelum tanggal mulai usulan sesuai NOTE-LV-026.

- Panel review menyediakan form tanggal mulai dan tanggal selesai usulan opsional untuk atasan
- Jika tanggal usulan diisi secara tidak lengkap atau tanggal selesai sebelum tanggal mulai, muncul pesan error validasi
- Panggilan rejectLeaveRequest menyertakan parameter proposed_start_date dan proposed_end_date jika diisi

```tsx
  const [proposedStart, setProposedStart] = useState("");
  const [proposedEnd, setProposedEnd] = useState("");

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "reject" && (proposedStart || proposedEnd)) {
      if (!proposedStart || !proposedEnd) {
        setError("Kedua tanggal usulan harus diisi.");
        return;
      }
      if (proposedEnd < proposedStart) {
        setError("Tanggal selesai usulan tidak boleh sebelum tanggal mulai usulan.");
        return;
      }
    }
    setBusy(true);
    try {
      const decided =
        decision === "approve"
          ? await approveLeaveRequest(actorId, request.id)
          : await rejectLeaveRequest(actorId, request.id, note, {
              proposed_start_date: proposedStart || undefined,
              proposed_end_date: proposedEnd || undefined,
            });
      onDecided(decided);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
    } finally {
      setBusy(false);
    }
  }
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan usulan tanggal dan sediakan form konfirmasi kontak darurat pada daftar cuti

Perbarui LeaveList di frontend/features/leave/leave-list.tsx untuk: 1) menampilkan informasi tanggal usulan atasan jika permohonan berstatus REJECTED dan memiliki proposed_start_date/proposed_end_date; 2) menampilkan informasi kontak darurat jika sudah terisi; 3) menampilkan formulir inline untuk LV-025 jika pengguna saat ini adalah pemohon (employee), status cuti APPROVED, dan emergency_contact_name belum diisi, yang memanggil confirmEmergencyContact(actorId, request.id, { name, phone }) serta memicu callback reload/onUpdated.

- Karyawan melihat usulan tanggal lain dari atasan pada permohonan yang ditolak jika atasan menyertakannya
- Form konfirmasi kontak darurat muncul bagi karyawan pada permohonan dengan status APPROVED yang belum mengisi kontak darurat
- Setelah konfirmasi kontak darurat berhasil dikirim, nama dan nomor telepon darurat tampil pada permohonan cuti

```tsx
interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee?: boolean;
  actorId?: string;
  onUpdated?: () => void;
}

// Di dalam render baris atau kolom aksi/catatan:
{r.status === "REJECTED" && r.proposed_start_date && r.proposed_end_date && (
  <div className="leave-proposed-dates">
    Usulan atasan: {formatRange(r.proposed_start_date, r.proposed_end_date)}
  </div>
)}
{r.status === "APPROVED" && !r.emergency_contact_name && actorId === r.employee_id && (
  <EmergencyContactForm
    actorId={actorId}
    requestId={r.id}
    onSuccess={onUpdated}
  />
)}
{r.emergency_contact_name && (
  <div className="leave-proposed-dates">
    Kontak darurat: {r.emergency_contact_name} ({r.emergency_contact_phone})
  </div>
)}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan actorId dan onUpdated reload ke komponen LeaveList

Perbarui pemanggilan LeaveList di frontend/features/leave/leave-workspace.tsx agar menerima prop actorId={actor.id} dan onUpdated={reload}. Hal ini memungkinkan LeaveList melakukan konfirmasi kontak darurat (LV-025) secara interaktif dan memperbarui data daftar cuti.

- LeaveList menerima actorId dan callback onUpdated dari LeaveWorkspace
- Setelah kontak darurat dikonfirmasi, daftar permohonan cuti langsung memuat ulang (reload) status terbaru

```tsx
              <LeaveList
                title={manager ? "Semua permintaan" : "Permintaan saya"}
                requests={requests}
                showEmployee={manager}
                actorId={actor.id}
                onUpdated={reload}
              />
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · SaveEmergencyContact

Tambahkan method SaveEmergencyContact pada fake Store leavetest

Implementasikan method SaveEmergencyContact(ctx context.Context, id, actorID, name, phone, trace string) error pada struct leavetest.Store agar memenuhi interface Store usecase application. Simpan nilai emergency_contact_name dan emergency_contact_phone ke domain.LeaveRequest yang ada di memory map s.Saved jika statusnya APPROVED, serta tambahkan event trace LV-025 ke s.Log.

- Store leavetest mengimplementasikan SaveEmergencyContact sesuai kontrak interface Store application.
- Pemanggilan SaveEmergencyContact menyimpan nama/telepon ke record cuti dan mencatat Event trace LV-025.
- Mengembalikan ErrConflict jika permohonan belum disetujui (bukan APPROVED) atau jika FailWithConflict diatur true.

```go
func (s *Store) SaveEmergencyContact(_ context.Context, id, actorID, name, phone, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	if r.Status != domain.StatusApproved {
		return domain.ErrConflict
	}
	r.EmergencyContactName = name
	r.EmergencyContactPhone = phone
	s.Saved[id] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestProposeDatesValidation

Tambahkan unit test domain untuk validasi usulan tanggal lain

Tambahkan test unit TestProposeDatesValidation untuk menguji aturan usulan tanggal (NOTE-LV-026): tanggal mulai usulan tidak boleh sebelum hari ini (ErrProposedDatePast), tanggal selesai usulan tidak boleh sebelum tanggal mulai usulan, dan rentang usulan maksimal 30 hari (ErrProposedDateInvalid).

- Test menolak tanggal usulan di masa lalu dengan ErrProposedDatePast.
- Test menolak rentang tanggal usulan terbalik atau lebih dari 30 hari dengan ErrProposedDateInvalid.
- Semua test case dalam TestProposeDatesValidation lolos tanpa error.

```go
func TestProposeDatesValidation(t *testing.T) {
	cases := []struct {
		name       string
		start, end time.Time
		want       error
	}{
		{"proposed before today", now.AddDate(0, 0, -1), now.AddDate(0, 0, 2), ErrProposedDatePast},
		{"end before start", now.AddDate(0, 0, 5), now.AddDate(0, 0, 3), ErrProposedDateInvalid},
		{"longer than 30 days", now.AddDate(0, 0, 1), now.AddDate(0, 0, 31), ErrProposedDateInvalid},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			if err := ValidateProposedDates(c.start, c.end, now); !errors.Is(err, c.want) {
				t.Fatalf("want %v, got %v", c.want, err)
			}
		})
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestConfirmEmergencyContactAndRejectWithProposedDates

Tambahkan pengujian usecase untuk konfirmasi kontak darurat dan penolakan dengan usulan tanggal

Tambahkan pengujian usecase pada service_test.go: 1) TestConfirmEmergencyContact memvalidasi bahwa hanya pemohon cuti yang bisa mengisi kontak darurat setelah cuti APPROVED dan event LV-025 tercatat; 2) TestRejectWithProposedDates memastikan review penolakan dengan usulan tanggal lain (LV-026) tersimpan ke Store bersama catatan review.

- ConfirmEmergencyContact mengembalikan ErrForbidden jika actor bukan pemohon cuti.
- ConfirmEmergencyContact berhasil mengupdate nama dan nomor kontak darurat serta mencatat trace LV-025.
- Review penolakan dengan usulan tanggal memvalidasi format tanggal dan mencatat trace LV-004.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionApprove, ReviewInput{})

	// Non-pemohon dilarang
	_, err := svc.ConfirmEmergencyContact(context.Background(), "e-dimas", req.ID, ConfirmEmergencyContactInput{Name: "Ayah", Phone: "08123"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Pemohon berhasil mengonfirmasi
	got, err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", req.ID, ConfirmEmergencyContactInput{Name: "Ayah", Phone: "08123"})
	if err != nil || got.EmergencyContactName != "Ayah" {
		t.Fatalf("confirm failed: %v %+v", err, got)
	}
	if len(store.Log) != 3 || store.Log[2].Trace != domain.TraceConfirmEmergencyContact {
		t.Fatalf("want LV-025 trace, got %+v", store.Log)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestEmergencyContactEndpointAndRejectWithProposedDatesHTTP

Tambahkan pengujian handler HTTP untuk rute konfirmasi kontak darurat dan penolakan berusulan

Tambahkan skenario pengujian pada handler_test.go untuk endpoint POST /api/v1/leave-requests/{id}/emergency-contact. Verifikasi kode status HTTP 200 OK saat kontak darurat dikirim pemohon pada permohonan APPROVED, HTTP 400 saat nama/nomor kosong, dan HTTP 403 jika diakses bukan pemohon. Uji pula POST /api/v1/leave-requests/{id}/reject yang menyertakan proposed_start_date dan proposed_end_date.

- Endpoint POST /api/v1/leave-requests/{id}/emergency-contact mengembalikan 200 OK dengan data permohonan terbaru.
- Permintaan ditolak dengan HTTP 400 bila payload kontak darurat kosong atau tanggal usulan tidak valid.
- Permintaan ditolak dengan HTTP 403 bila dikirim oleh actor yang bukan pemilik permohonan.

```go
func TestEmergencyContactEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Sukses mengisi kontak darurat
	payload := `{"name":"Budi Darurat","phone":"0812345678"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", payload)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, body)
	}
	res := body["data"].(map[string]any)
	if res["emergency_contact_name"] != "Budi Darurat" {
		t.Fatalf("emergency contact not returned: %v", res)
	}
}
```

## S16 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Tambahkan unit test untuk pengusulan tanggal alternatif pada penolakan di panel review

Perbarui unit test pada frontend/features/leave/leave-review-panel.test.tsx untuk memverifikasi interaksi penolakan dengan usulan tanggal (LV-026). Pastikan jika input tanggal usulan diisi, fungsi rejectLeaveRequest dipanggil bersama parameter proposed_start_date dan proposed_end_date, serta validasi bahwa tanggal selesai tidak boleh sebelum tanggal mulai usulan.

- Tes memverifikasi bahwa rejectLeaveRequest dipanggil dengan payload usulan tanggal jika input tanggal diisi.
- Tes menampilkan pesan kesalahan jika tanggal usulan selesai sebelum tanggal mulai usulan.
- Semua pengujian pada leave-review-panel.test.tsx lolos.

```tsx
it("sends proposed dates when provided on rejection", async () => {
    const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);
    const user = userEvent.setup();

    await user.type(screen.getByLabelText("Catatan (wajib bila ditolak)"), "Tim sibuk minggu ini");
    await user.type(screen.getByLabelText("Usulan Mulai"), "2026-11-24");
    await user.type(screen.getByLabelText("Usulan Selesai"), "2026-11-26");
    await user.click(screen.getByRole("button", { name: "Tolak" }));

    expect(reject).toHaveBeenCalledWith("e-budi", "r1", "Tim sibuk minggu ini", {
      proposed_start_date: "2026-11-24",
      proposed_end_date: "2026-11-26",
    });
  });
```

## Risiko

- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum pemohon dapat melihat keputusan cuti di LV-007, mengingat adanya parallel gateway GW-LV-SETUJU-JOIN sebelum GW-LV-MERGE?
- Apakah ada format khusus (misalnya E.164 atau digit minimum) untuk nomor telepon kontak darurat selain validasi panjang teks?
- BPMN memodelkan pengisian kontak darurat (LV-025) secara paralel setelah persetujuan, namun tidak merinci apakah status akhir pengajuan cuti tertahan sebelum kontak darurat diisi atau tetap APPROVED.
- Apakah konfirmasi kontak darurat (LV-025) bersifat opsional atau wajib sebelum pengajuan cuti berstatus selesai sepenuhnya di sisi bisnis?
- Apakah karyawan dapat mengubah kontak darurat setelah pertama kali dikonfirmasi?
- BPMN tidak mendefinisikan apakah karyawan diwajibkan menyetujui atau menolak usulan tanggal alternatif (LV-026) sebagai pengajuan baru, sehingga saat ini usulan tanggal hanya ditampilkan sebagai informasi catatan penolakan.
- BPMN tidak menetapkan batas waktu maksimal bagi karyawan untuk menyelesaikan konfirmasi kontak darurat (LV-025) setelah cuti disetujui.
