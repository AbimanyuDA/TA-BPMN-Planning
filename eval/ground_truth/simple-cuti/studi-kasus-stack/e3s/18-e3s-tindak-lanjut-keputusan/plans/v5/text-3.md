# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_emergency_contact_and_proposed_dates.up.sql

Buat migrasi skema untuk kontak darurat dan tanggal usulan alternatif

Menambahkan kolom emergency_contact_name dan emergency_contact_phone untuk mendukung tugas konfirmasi kontak darurat (LV-025), serta kolom proposed_start_date dan proposed_end_date untuk mendukung usulan tanggal lain dari atasan saat penolakan (LV-026). Menambahkan constraint CHECK pada proposed_end_date >= proposed_start_date.

- Migrasi 000003_add_emergency_contact_and_proposed_dates.up.sql berhasil dieksekusi tanpa error pada basis data PostgreSQL.
- Kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date tersedia di tabel leave_requests.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT NOT NULL DEFAULT '',
    ADD COLUMN emergency_contact_phone TEXT NOT NULL DEFAULT '',
    ADD COLUMN proposed_start_date DATE,
    ADD COLUMN proposed_end_date DATE,
    ADD CONSTRAINT check_proposed_dates CHECK (
        (proposed_start_date IS NULL AND proposed_end_date IS NULL) OR
        (proposed_start_date IS NOT NULL AND proposed_end_date IS NOT NULL AND proposed_end_date >= proposed_start_date)
    );
```

## S2 [db] CREATE backend/migrations/000003_add_emergency_contact_and_proposed_dates.down.sql

Buat migrasi rollback untuk kontak darurat dan usulan tanggal alternatif

Menghapus constraint check_proposed_dates dan kolom-kolom baru (emergency_contact_name, emergency_contact_phone, proposed_start_date, proposed_end_date) dari tabel leave_requests.

- Migrasi rollback 000003_add_emergency_contact_and_proposed_dates.down.sql dapat dieksekusi dengan bersih mengembalikan skema leave_requests ke versi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_proposed_dates,
    DROP COLUMN IF EXISTS proposed_end_date,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS emergency_contact_name;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui selectRequest, SaveDecision, dan buat fungsi ConfirmEmergencyContact di Store

Perbarui konstanta selectRequest dan pemindaian (Scan) row agar membaca emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date. Perbarui SaveDecision untuk menyimpan proposed_start_date dan proposed_end_date saat keputusan dibuat. Tambahkan method ConfirmEmergencyContact untuk memperbarui kontak darurat pada pengajuan yang berstatus disetujui (LV-025) serta mencatat riwayat event.

- selectRequest memuat 4 kolom baru dan dapat dipindai oleh fungsi query tanpa runtime scan mismatch.
- SaveDecision menyimpan proposed_start_date dan proposed_end_date ke basis data jika disertakan.
- ConfirmEmergencyContact berhasil mengupdate emergency_contact_name dan emergency_contact_phone serta menulis record audit ke leave_events.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone, r.proposed_start_date, r.proposed_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) ConfirmEmergencyContact(ctx context.Context, id, actorID, name, phone, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1 AND employee_id = $4`,
			id, name, phone, actorID)
		if err != nil {
			return fmt.Errorf("confirm emergency contact: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "EMERGENCY_CONFIRMED", map[string]string{"name": name, "phone": phone})
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui entitas LeaveRequest, trace constant, error, dan validasi domain untuk usulan tanggal dan kontak darurat

Tambahkan konstanta TraceConfirmEmergency = "LV-025" dan TraceProposeDates = "LV-026". Tambahkan field EmergencyContactName, EmergencyContactPhone, ProposedStartDate, ProposedEndDate ke struct LeaveRequest. Tambahkan error domain baru (ErrInvalidProposedDates, ErrEmergencyContactRequired). Tambahkan fungsi validasi untuk kontak darurat (karyawan mengisi nama dan telepon yang tidak boleh kosong) dan validasi usulan tanggal penolakan (LV-026: tidak boleh sebelum hari ini dan rentang maksimal 30 hari).

- LeaveRequest memiliki field EmergencyContactName, EmergencyContactPhone, ProposedStartDate, dan ProposedEndDate.
- Konstanta TraceConfirmEmergency bernilai 'LV-025' dan TraceProposeDates bernilai 'LV-026'.
- ValidateProposedDates menolak tanggal usulan sebelum hari ini atau rentang lebih dari 30 hari.

```go
const (
	TraceConfirmEmergency = "LV-025"
	TraceProposeDates     = "LV-026"
)

var (
	ErrEmergencyContactRequired = errors.New("nama dan nomor telepon kontak darurat wajib diisi")
	ErrInvalidProposedDates     = errors.New("tanggal usulan tidak valid")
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

func ValidateProposedDates(start, end, now time.Time) error {
	today := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())
	if start.Before(today) || end.Before(start) {
		return ErrInvalidProposedDates
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return ErrTooLong
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui interface Store, ReviewInput, dan tambahkan method ConfirmEmergencyContact di Service

Perbarui struct ReviewInput agar memuat ProposedStartDate (*string) dan ProposedEndDate (*string). Perbarui interface Store dalam package application untuk menyertakan method ConfirmEmergencyContact(ctx context.Context, id, actorID, name, phone, trace string) error dan memperbarui SaveDecision untuk menerima usulan tanggal. Pada Service.Review, tambahkan validasi bahwa jika keputusan adalah reject dan ada usulan tanggal (LV-026), tanggal divalidasi dengan domain.ValidateProposedDates. Buat method baru Service.ConfirmEmergencyContact(ctx, actorID, id, input) untuk mengeksekusi LV-025.

- Service.Review memvalidasi ProposedStartDate dan ProposedEndDate menggunakan domain.ValidateProposedDates saat diajukan.
- Service.ConfirmEmergencyContact menolak input nama atau telepon kosong dengan ErrEmergencyContactRequired.
- Service.ConfirmEmergencyContact memanggil s.Store.ConfirmEmergencyContact dengan trace 'LV-025'.

```go
type ReviewInput struct {
	Note              string  `json:"note"`
	ProposedStartDate *string `json:"proposed_start_date,omitempty"`
	ProposedEndDate   *string `json:"proposed_end_date,omitempty"`
}

type ConfirmEmergencyInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, id string, in ConfirmEmergencyInput) error {
	name := strings.TrimSpace(in.Name)
	phone := strings.TrimSpace(in.Phone)
	if name == "" || phone == "" {
		return domain.ErrEmergencyContactRequired
	}
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if actor.Role != domain.RoleEmployee {
		return domain.ErrForbidden
	}
	return s.Store.ConfirmEmergencyContact(ctx, id, actorID, name, phone, domain.TraceConfirmEmergency)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan rute POST /api/v1/leave-requests/{id}/confirm-emergency dan tangani error domain baru

Di method Register, tambahkan handler mux untuk `POST /api/v1/leave-requests/{id}/confirm-emergency`. Implementasikan method `confirmEmergency(w http.ResponseWriter, r *http.Request)` yang mendecode `application.ConfirmEmergencyInput`, memanggil `h.Service.ConfirmEmergencyContact`, dan mengembalikan status 200 OK jika berhasil. Perbarui fungsi `fail(w, r, err)` untuk memetakan `domain.ErrEmergencyContactRequired` dan `domain.ErrInvalidProposedDates` ke HTTP 400 Bad Request.

- Endpoint POST /api/v1/leave-requests/{id}/confirm-emergency terdaftar di router.
- Pemanggilan POST confirm-emergency dengan payload valid mengembalikan status 200 OK.
- Kesalahan validasi kontak darurat atau usulan tanggal mengembalikan status 400 Bad Request.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-emergency", h.confirmEmergency) // LV-025
}

func (h Handler) confirmEmergency(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.ConfirmEmergencyInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]string{"status": "ok"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · confirmEmergencyContact

Perbarui tipe LeaveRequest, ReviewInput dan buat fungsi confirmEmergencyContact pada client API frontend

Perbarui interface TypeScript `LeaveRequest` untuk menyertakan `emergency_contact_name?: string`, `emergency_contact_phone?: string`, `proposed_start_date?: string`, dan `proposed_end_date?: string`. Tambahkan properti opsional `proposed_start_date` dan `proposed_end_date` pada tipe `ReviewInput`. Tambahkan fungsi ekspor `confirmEmergencyContact(actorId: string, id: string, input: { name: string; phone: string }): Promise<void>` yang memanggil endpoint `POST /leave-requests/${id}/confirm-emergency`.

- Interface LeaveRequest memiliki properti emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date.
- Fungsi confirmEmergencyContact berhasil mengirim permintaan HTTP POST ke /leave-requests/${id}/confirm-emergency dengan header X-Actor-Id.

```ts
export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "APPROVED" | "REJECTED";
  reviewer_id?: string;
  review_note?: string;
  created_at: string;
  decided_at?: string;
  emergency_contact_name?: string;
  emergency_contact_phone?: string;
  proposed_start_date?: string;
  proposed_end_date?: string;
}

export interface ReviewInput {
  note?: string;
  proposed_start_date?: string;
  proposed_end_date?: string;
}

/** LV-025 Konfirmasi kontak darurat */
export function confirmEmergencyContact(
  actorId: string,
  id: string,
  input: { name: string; phone: string }
): Promise<void> {
  return api<void>(`/leave-requests/${id}/confirm-emergency`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya visual untuk formulir konfirmasi kontak darurat dan usulan tanggal alternatif

Menambahkan styling CSS untuk mendukung elemen form konfirmasi kontak darurat (LV-025) pada daftar permintaan karyawan serta input usulan tanggal (LV-026) pada panel peninjauan atasan. Mengatur tata letak input inline, pesan catatan informasi/usulan alternatif, dan tombol aksi konfirmasi.

- Class CSS leave-review__proposal, leave-proposal-dates, leave-emergency-form, dan leave-emergency-inputs terdefinisi di frontend/features/leave/leave.css
- Form konfirmasi kontak darurat dan usulan tanggal ter-render rapi dan responsif pada layar desktop maupun mobile

```css
.leave-review__proposal {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed var(--color-line);
}

.leave-proposal-dates {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  margin-top: 6px;
}

.leave-emergency-form {
  margin-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.leave-emergency-inputs {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.leave-emergency-inputs input {
  flex: 1 1 140px;
  padding: 4px 8px;
  font-size: 0.875rem;
}

.leave-button--sm {
  padding: 4px 12px;
  font-size: 0.8125rem;
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui ReviewItem untuk mendukung input usulan tanggal alternatif saat menolak (LV-026)

Menambahkan state proposedStartDate dan proposedEndDate pada komponen ReviewItem. Saat atasan mengklik tolak ('reject'), kirimkan opsi usulan tanggal (LV-026) jika diisi. Lakukan validasi sisi klien bahwa tanggal usulan tidak boleh sebelum hari ini (today) dan rentang maksimal 30 hari. Perbarui pemanggilan fungsi API rejectLeaveRequest untuk mengirimkan note beserta proposedStartDate dan proposedEndDate.

- Tersedia field input opsional tanggal usulan mulai dan selesai saat atasan mengisi ulasan penolakan
- Validasi tanggal usulan memeriksa tanggal usulan tidak sebelum hari ini dan tanggal selesai tidak sebelum mulai
- Panggilan API saat reject menyertakan payload proposed_start_date dan proposed_end_date jika diisi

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
        setError("Kedua tanggal usulan (mulai dan selesai) wajib diisi jika mengusulkan tanggal lain.");
        return;
      }
      const today = new Date().toISOString().slice(0, 10);
      if (proposedStart < today || proposedEnd < proposedStart) {
        setError("Tanggal usulan tidak boleh sebelum hari ini atau tanggal selesai sebelum mulai.");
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

Perbarui LeaveList untuk menampilkan form konfirmasi kontak darurat (LV-025) dan usulan tanggal alternatif (LV-026)

Perbarui komponen LeaveList agar menerima prop opsional actorId dan onUpdated callback. Jika permintaan disetujui (APPROVED) dan karyawan yang login adalah pemohon dan kontak darurat belum diisi (emergency_contact_name kosong), tampilkan form mini untuk mengisi nama dan telepon kontak darurat (LV-025) yang memanggil confirmEmergencyContact. Jika permintaan ditolak (REJECTED) dan terdapat proposed_start_date & proposed_end_date, tampilkan informasi usulan tanggal alternatif dari atasan di kolom catatan/status.

- Pada permintaan berstatus APPROVED yang belum memiliki kontak darurat, karyawan melihat form pengisian nama dan nomor telepon darurat
- Setelah kontak darurat dikonfirmasi, panggilan API confirmEmergencyContact dipanggil dan data dimuat ulang
- Pada permintaan berstatus REJECTED dengan usulan tanggal, rentang tanggal usulan ditampilkan kepada pengguna

```tsx
export function LeaveList({ title, requests, showEmployee, actorId, onUpdated }: LeaveListProps) {
  const [emergencyName, setEmergencyName] = useState<Record<string, string>>({});
  const [emergencyPhone, setEmergencyPhone] = useState<Record<string, string>>({});
  const [submitting, setSubmitting] = useState<string | null>(null);

  async function handleConfirmEmergency(id: string) {
    const name = (emergencyName[id] || "").trim();
    const phone = (emergencyPhone[id] || "").trim();
    if (!name || !phone || !actorId) return;
    setSubmitting(id);
    try {
      await confirmEmergencyContact(actorId, id, { name, phone });
      onUpdated?.();
    } finally {
      setSubmitting(null);
    }
  }
  // Di dalam rendering baris tabel:
  // 1. Tampilkan usulan tanggal alternatif jika status === 'REJECTED' dan proposed_start_date tersedia
  // 2. Tampilkan form input kontak darurat jika status === 'APPROVED' dan belum ada emergency_contact_name
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan actorId dan reload callback ke LeaveList di LeaveWorkspace

Perbarui pemanggilan LeaveList di komponen LeaveWorkspace dengan menyertakan prop actorId={actor.id} dan onUpdated={reload} sehingga interaksi konfirmasi kontak darurat dapat memicu pembaruan state workspace.

- LeaveList menerima actorId dan onUpdated dari LeaveWorkspace
- Daftar pengajuan cuti otomatis reload saat karyawan mengonfirmasi kontak darurat

```tsx
              <LeaveList
                title={manager ? "Semua permintaan" : "Permintaan saya"}
                requests={requests}
                showEmployee={manager}
                actorId={actor.id}
                onUpdated={reload}
              />
```

## S12 [test] MODIFY backend/internal/leave/leavetest/store.go · ConfirmEmergencyContact

Implementasikan ConfirmEmergencyContact pada in-memory mock Store

Perbarui mock Store di package leavetest dengan menambahkan implementasi method ConfirmEmergencyContact(ctx context.Context, id, actorID, name, phone, trace string) error sesuai kontrak interface application.Store yang baru. Method ini memperbarui field EmergencyContactName dan EmergencyContactPhone pada permintaan yang sesuai di s.Saved, serta mencatat Event ke s.Log.

- Store leavetest memenuhi interface application.Store
- ConfirmEmergencyContact berhasil mengupdate EmergencyContactName dan EmergencyContactPhone serta menambahkan event ke Log
- Mengembalikan domain.ErrConflict jika FailWithConflict aktif atau employeeID tidak cocok

```go
func (s *Store) ConfirmEmergencyContact(_ context.Context, id, actorID, name, phone, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	if r.EmployeeID != actorID {
		return domain.ErrConflict
	}
	r.EmergencyContactName = name
	r.EmergencyContactPhone = phone
	s.Saved[id] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestValidateProposedDates

Tambahkan unit test untuk ValidateProposedDates di domain

Tambahkan fungsi pengujian TestValidateProposedDates di backend/internal/leave/domain/leave_request_test.go untuk memvalidasi aturan usulan tanggal penolakan (LV-026): menolak tanggal sebelum hari ini, menolak tanggal selesai sebelum tanggal mulai, menolak durasi lebih dari 30 hari, dan menerima tanggal yang valid.

- go test ./backend/internal/leave/domain lulus
- Kasus usulan tanggal sebelum hari ini mengembalikan domain.ErrInvalidProposedDates
- Kasus durasi usulan melebihi MaxDays mengembalikan domain.ErrTooLong
- Kasus rentang tanggal yang valid tidak menghasilkan error

```go
func TestValidateProposedDates(t *testing.T) {
	cases := []struct {
		name       string
		start, end time.Time
		want       error
	}{
		{"start before today", now.AddDate(0, 0, -1), now.AddDate(0, 0, 2), ErrInvalidProposedDates},
		{"end before start", now.AddDate(0, 0, 5), now.AddDate(0, 0, 3), ErrInvalidProposedDates},
		{"longer than limit", now, now.AddDate(0, 0, MaxDays), ErrTooLong},
		{"valid dates", now, now.AddDate(0, 0, 4), nil},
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

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestConfirmEmergencyContactAndProposedDates

Tambahkan test service untuk konfirmasi kontak darurat dan penolakan dengan usulan tanggal

Tambahkan pengujian Service.ConfirmEmergencyContact (LV-025) untuk memverifikasi validasi nama/telepon wajib diisi, otorisasi karyawan pemohon, serta pencatatan log dengan TraceConfirmEmergency. Tambahkan juga test pada penolakan cuti (LV-026) dengan usulan tanggal alternatif.

- Service menolak konfirmasi jika nama atau nomor kontak kosong dengan ErrEmergencyContactRequired
- Service mencatat trace LV-025 pada store log saat konfirmasi kontak darurat berhasil
- Service menolak usulan tanggal tidak valid saat penolakan dengan ErrInvalidProposedDates

```go
func TestConfirmEmergencyContact(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)

	err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", req.ID, ConfirmEmergencyInput{Name: "", Phone: ""})
	if !errors.Is(err, domain.ErrEmergencyContactRequired) {
		t.Fatalf("want ErrEmergencyContactRequired, got %v", err)
	}

	err = svc.ConfirmEmergencyContact(context.Background(), "e-rina", req.ID, ConfirmEmergencyInput{Name: "Ayah", Phone: "08123456789"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != domain.TraceConfirmEmergency {
		t.Fatalf("want LV-025 trace, got %+v", store.Log)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestConfirmEmergencyContactHandler

Tambahkan test integrasi handler HTTP untuk POST confirm-emergency

Tambahkan unit test di handler_test.go untuk rute POST /api/v1/leave-requests/{id}/confirm-emergency. Uji pemanggilan yang valid mengembalikan 200 OK dengan payload {"status": "ok"}, serta pengujian validasi mengembalikan 400 Bad Request jika input nama atau telepon kosong.

- POST /api/v1/leave-requests/{id}/confirm-emergency dengan data valid menghasilkan HTTP 200
- POST /api/v1/leave-requests/{id}/confirm-emergency dengan data kosong menghasilkan HTTP 400
- go test ./backend/internal/leave/adapter/http lulus tanpa error

```go
func TestConfirmEmergencyContactEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/confirm-emergency", "e-rina", `{"name":"Budi Darurat","phone":"08111111"}`)
	if code != http.StatusOK {
		t.Fatalf("confirm emergency: want 200, got %d", code)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/confirm-emergency", "e-rina", `{"name":"","phone":""}`)
	if code != http.StatusBadRequest {
		t.Fatalf("validation: want 400, got %d", code)
	}
}
```

## S16 [test] MODIFY frontend/lib/api.test.ts · confirmEmergencyContact

Tambahkan pengujian unit frontend API untuk confirmEmergencyContact dan rejectLeaveRequest dengan opsi usulan tanggal

Perbarui file frontend/lib/api.test.ts untuk menguji pemanggilan fungsi confirmEmergencyContact (memverifikasi endpoint POST /leave-requests/${id}/confirm-emergency, header X-Actor-Id, dan payload JSON) serta memverifikasi rejectLeaveRequest yang menyertakan proposed_start_date dan proposed_end_date.

- npm run test di frontend lulus
- confirmEmergencyContact memanggil URL yang tepat dengan method POST dan header X-Actor-Id
- Body permintaan membawa name dan phone

```ts
import { confirmEmergencyContact } from "./api";

it("sends confirmEmergencyContact payload to correct endpoint", async () => {
  const fetchMock = reply(200, { status: "ok" });
  await confirmEmergencyContact("e-rina", "r1", { name: "Dewi", phone: "0812345" });

  expect(fetchMock).toHaveBeenCalled();
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/confirm-emergency");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-rina");
  expect(JSON.parse(init.body)).toEqual({ name: "Dewi", phone: "0812345" });
});
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui unit test LeaveReviewPanel untuk input usulan tanggal lain

Tambahkan pengujian pada leave-review-panel.test.tsx yang memverifikasi atasan dapat mengisikan usulan tanggal lain saat menolak cuti, serta memvalidasi tanggal usulan tidak boleh sebelum hari ini jika diisi.

- Pengujian memverifikasi parameter usulan tanggal dikirimkan saat reject dijalankan
- Komponen menolak submit jika rentang tanggal usulan invalid
- Test di leave-review-panel.test.tsx berhasil dijalankan oleh vitest

```tsx
it("submits rejection with proposed dates if provided", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Catatan (wajib bila ditolak)"), "Jadwal padat");
  const startInput = screen.queryByLabelText("Usulan Mulai");
  const endInput = screen.queryByLabelText("Usulan Selesai");
  if (startInput && endInput) {
    await user.type(startInput, "2026-11-25");
    await user.type(endInput, "2026-11-27");
  }
  await user.click(screen.getByRole("button", { name: "Tolak" }));
  expect(reject).toHaveBeenCalledWith("e-budi", "r1", "Jadwal padat", expect.objectContaining({
    proposed_start_date: expect.any(String),
    proposed_end_date: expect.any(String),
  }));
});
```

## Risiko

- Apakah usulan tanggal lain (LV-026) akan otomatis membuat pengajuan baru atau hanya dicatat sebagai data usulan pada pengajuan yang ditolak tersebut?
- Apakah konfirmasi kontak darurat (LV-025) harus diselesaikan sebelum status pengajuan dianggap selesai secara menyeluruh di tingkat sistem?
- BPMN tidak mendefinisikan batas waktu bagi karyawan untuk mengonfirmasi kontak darurat (LV-025) setelah cuti disetujui, apakah status cuti tertahan sebelum kontak diisi atau tetap berstatus APPROVED.
- BPMN tidak merinci apakah karyawan dapat mengajukan ulang cuti secara langsung dari usulan tanggal (LV-026) atau harus mengulang alur pengajuan baru (LV-001).
- BPMN mendefinisikan gateway paralel GW-LV-SETUJU-JOIN setelah konfirmasi kontak darurat, namun apakah pengajuan cuti yang disetujui dapat langsung dieksekusi sebelum kontak darurat dilengkapi perlu klarifikasi lebih lanjut dari tim bisnis.
- Format penyimpanan dan input nomor telepon kontak darurat (misalnya pola angka atau prefiks internasional) belum distandarisasi di BPMN.
- BPMN tidak mendefinisikan apakah karyawan diwajibkan menyetujui usulan tanggal penolakan atasan atau membuat pengajuan baru secara manual.
