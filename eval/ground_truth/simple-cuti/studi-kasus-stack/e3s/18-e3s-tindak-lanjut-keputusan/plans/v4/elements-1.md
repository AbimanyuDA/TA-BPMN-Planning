# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_add_emergency_contact_and_proposed_dates.up.sql

Tambah kolom kontak darurat dan usulan tanggal cuti pada tabel leave_requests

Buat migrasi SQL baru (000003) untuk menambahkan kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date ke tabel leave_requests beserta constraint validasi tanggal usulan.

- Migrasi 000003_add_emergency_contact_and_proposed_dates.up.sql dapat dieksekusi tanpa error di atas migrasi 000002.
- Kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date berhasil ditambahkan ke tabel leave_requests.
- Constraint check_proposed_dates mencegah proposed_end_date lebih kecil dari proposed_start_date.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name  TEXT NOT NULL DEFAULT '',
    ADD COLUMN emergency_contact_phone TEXT NOT NULL DEFAULT '',
    ADD COLUMN proposed_start_date     DATE,
    ADD COLUMN proposed_end_date       DATE,
    ADD CONSTRAINT check_proposed_dates CHECK (
        (proposed_start_date IS NULL AND proposed_end_date IS NULL) OR
        (proposed_start_date IS NOT NULL AND proposed_end_date IS NOT NULL AND proposed_end_date >= proposed_start_date)
    );
```

## S2 [db] CREATE backend/migrations/000003_add_emergency_contact_and_proposed_dates.down.sql

Buat migrasi down untuk menghapus kolom kontak darurat dan usulan tanggal

Buat script rollback migrasi 000003 untuk menghapus kolom dan constraint yang ditambahkan pada skema tabel leave_requests.

- Migrasi 000003_add_emergency_contact_and_proposed_dates.down.sql dapat dieksekusi untuk mengembalikan struktur skema tabel leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_proposed_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS proposed_end_date;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui select query dan query insert/update pada Store postgres

Perbarui konstanta selectRequest serta metode query terkait (seperti SaveDecision dan penambahan metode simpan kontak darurat/usulan tanggal) untuk membaca dan menyimpan kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date.

- Query selectRequest berhasil memuat kolom kontak darurat dan tanggal usulan tanpa runtime scan error.
- Store dapat menyimpan data kontak darurat (LV-025) dan tanggal usulan penolakan (LV-026).

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone, r.proposed_start_date, r.proposed_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada SaveDecision atau method pembaruan keputusan penolakan dengan usulan tanggal:
// SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5, proposed_start_date = $6, proposed_end_date = $7
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Tambah konstanta trace, error, dan method validasi usulan tanggal serta kontak darurat di domain

Menambahkan trace LV-025 dan LV-026, tipe data atau field terkait kontak darurat (nama, nomor telepon) dan tanggal usulan alternatif (suggested start/end date). Tambahkan fungsi validasi untuk usulan tanggal alternatif (tidak boleh sebelum hari ini dan paling lama 30 hari kedua ujung dihitung) serta validasi kontak darurat.

- Konstanta TraceConfirmEmergency dan TraceSuggestDates didefinisikan sesuai BPMN id LV-025 dan LV-026.
- ValidateProposedDates menolak tanggal usulan jika sebelum hari ini atau melebihi 30 hari.

```go
const (
	TraceConfirmEmergency = "LV-025"
	TraceSuggestDates     = "LV-026"
)

var (
	ErrEmergencyContactRequired = errors.New("nama dan nomor telepon darurat wajib diisi")
	ErrSuggestedDateBeforeToday  = errors.New("tanggal usulan tidak boleh sebelum hari ini")
)

type EmergencyContact struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

type ProposedDates struct {
	StartDate time.Time `json:"startDate"`
	EndDate   time.Time `json:"endDate"`
}

func ValidateProposedDates(start, end, today time.Time) error {
	if start.Before(today) {
		return ErrSuggestedDateBeforeToday
	}
	if end.Before(start) {
		return ErrInvalidDates
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return ErrTooLong
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Implementasikan usecase ConfirmEmergencyContact dan SuggestAlternativeDates

Menambahkan struct input ConfirmEmergencyInput dan SuggestDatesInput serta method Service ConfirmEmergencyContact (LV-025) dan SuggestAlternativeDates (LV-026) yang memeriksa hak akses aktor, memvalidasi input, dan memanggil penyimpanan/event audit.

- Method ConfirmEmergencyContact memverifikasi nama dan nomor telepon darurat tidak kosong dan mencatat trace LV-025.
- Method SuggestAlternativeDates memastikan tanggal tidak sebelum hari ini, durasi <= 30 hari, dan mencatat trace LV-026.

```go
type ConfirmEmergencyInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

type SuggestDatesInput struct {
	StartDate string `json:"startDate"`
	EndDate   string `json:"endDate"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, requestID string, in ConfirmEmergencyInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if actor.Role != domain.RoleEmployee {
		return domain.ErrForbidden
	}
	if strings.TrimSpace(in.Name) == "" || strings.TrimSpace(in.Phone) == "" {
		return domain.ErrEmergencyContactRequired
	}
	return s.Store.SaveEmergencyContact(ctx, requestID, domain.EmergencyContact{Name: in.Name, Phone: in.Phone}, domain.TraceConfirmEmergency)
}

func (s Service) SuggestAlternativeDates(ctx context.Context, actorID, requestID string, in SuggestDatesInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	if actor.Role != domain.RoleManager {
		return domain.ErrForbidden
	}
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil {
		return domain.ErrBadDate
	}
	today := s.Now().Truncate(24 * time.Hour)
	if err := domain.ValidateProposedDates(start, end, today); err != nil {
		return err
	}
	return s.Store.SaveSuggestedDates(ctx, requestID, start, end, domain.TraceSuggestDates)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP untuk kontak darurat dan usulan tanggal alternatif

Menambahkan route POST /api/v1/leave-requests/{id}/emergency-contact dan POST /api/v1/leave-requests/{id}/suggest-dates pada Register mux, beserta handler konfirmasi kontak darurat dan handler usulan tanggal.

- Request POST ke /api/v1/leave-requests/{id}/emergency-contact memanggil Service.ConfirmEmergencyContact.
- Request POST ke /api/v1/leave-requests/{id}/suggest-dates memanggil Service.SuggestAlternativeDates.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)               // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve) // LV-002 -> LV-003
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)   // LV-002 -> LV-004
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergency) // LV-025
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/suggest-dates", h.suggestDates)         // LV-026
}

func (h Handler) confirmEmergency(w http.ResponseWriter, r *http.Request) {
	var in application.ConfirmEmergencyInput
	if !decode(w, r, &in) {
		return
	}
	err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}

func (h Handler) suggestDates(w http.ResponseWriter, r *http.Request) {
	var in application.SuggestDatesInput
	if !decode(w, r, &in) {
		return
	}
	err := h.Service.SuggestAlternativeDates(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Tambahkan method API client frontend untuk emergency contact dan suggest dates

Menambahkan tipe data EmergencyContactInput dan SuggestDatesInput serta fungsi client confirmEmergencyContact dan suggestAlternativeDates pada frontend/lib/api.ts.

- Fungsi confirmEmergencyContact memanggil POST /leave-requests/${id}/emergency-contact.
- Fungsi suggestAlternativeDates memanggil POST /leave-requests/${id}/suggest-dates.

```ts
export interface EmergencyContactInput {
  name: string;
  phone: string;
}

export interface SuggestDatesInput {
  startDate: string;
  endDate: string;
}

/** LV-025 Konfirmasi kontak darurat */
export function confirmEmergencyContact(actorId: string, id: string, input: EmergencyContactInput): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-026 Usulkan tanggal lain */
export function suggestAlternativeDates(actorId: string, id: string, input: SuggestDatesInput): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/suggest-dates`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] CREATE frontend/features/leave/emergency-contact-dialog.tsx · EmergencyContactDialog

Buat komponen dialog konfirmasi kontak darurat

Implementasikan form dialog/modal konfirmasi kontak darurat (nama dan nomor telepon yang bisa dihubungi selama cuti) sesuai task LV-025.

- Komponen merender input untuk nama dan nomor telepon darurat.
- Validasi input mencegah pengiriman formulir jika nama atau telepon kosong.
- Memanggil API kontak darurat dan memicu callback `onSubmitted` saat berhasil.

```tsx
export function EmergencyContactDialog({ requestId, actorId, onSubmitted }: EmergencyContactDialogProps) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim() || !phone.trim()) {
      setError("Nama dan nomor telepon wajib diisi.");
      return;
    }
    setSaving(true);
    try {
      await confirmEmergencyContact(actorId, requestId, { name, phone });
      onSubmitted();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan kontak darurat.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h3>Konfirmasi Kontak Darurat</h3>
      <label>Nama Kontak<input type="text" required value={name} onChange={(e) => setName(e.target.value)} /></label>
      <label>Nomor Telepon<input type="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} /></label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" className="leave-button" disabled={saving}>Simpan Kontak</button>
    </form>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambahkan opsi usulan tanggal alternatif pada panel review atasan

Perbarui komponen ReviewItem untuk mendukung userTask LV-026 'Usulkan tanggal lain' saat atasan menolak atau mempertimbangkan pengajuan, dengan batas rentang tanggal tidak sebelum hari ini dan maksimal 30 hari.

- Tersedia pilihan checkbox atau toggle untuk mengusulkan tanggal alternatif saat menolak permintaan cuti.
- Input tanggal usulan divalidasi agar tidak sebelum hari ini dan durasi maksimal 30 hari (inklusif).
- Pesan error ditampilkan dengan tepat jika tanggal yang diusulkan melanggar aturan.

```tsx
  const [proposeDates, setProposeDates] = useState(false);
  const [altStartDate, setAltStartDate] = useState("");
  const [altEndDate, setAltEndDate] = useState("");

  // Di dalam fungsi decide atau penanganan tolak:
  if (decision === "reject" && proposeDates) {
    const today = new Date().toISOString().split("T")[0];
    if (altStartDate < today) {
      setError("Tanggal usulan tidak boleh sebelum hari ini.");
      return;
    }
    const diffDays = (new Date(altEndDate).getTime() - new Date(altStartDate).getTime()) / (1000 * 60 * 60 * 24) + 1;
    if (diffDays < 1 || diffDays > 30) {
      setError("Usulan tanggal paling lama 30 hari.");
      return;
    }
  }
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan styling untuk form kontak darurat dan tanggal usulan

Tambahkan kelas styling pendukung dialog kontak darurat dan grup input usulan tanggal alternatif pada review card.

- Kelas `.leave-review__proposed-dates` menata input tanggal alternatif secara sejajar responsif.
- Label checkbox tersusun rapi dengan spasi yang proporsional.

```css
.leave-review__proposed-dates {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 8px;
}

.leave-checkbox-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestConfirmEmergencyContact

Tambah unit test validasi konfirmasi kontak darurat dan usulan tanggal alternatif pada domain

Menambahkan pengujian domain untuk tugas LV-025 (konfirmasi kontak darurat: nama dan nomor telepon) serta aturan batas tanggal pada LV-026 (usulan tanggal lain: tidak boleh sebelum hari ini dan maksimal 30 hari).

- TestConfirmEmergencyContact lolos saat nama atau nomor kontak kosong menghasilkan error ErrEmergencyContactRequired
- TestSuggestAlternativeDates memastikan tanggal usulan sebelum hari ini atau melebihi 30 hari ditolak

```go
func TestConfirmEmergencyContact(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara", now)
	err := req.ConfirmEmergencyContact(rina, "", "08123456789")
	if !errors.Is(err, ErrEmergencyContactRequired) {
		t.Fatalf("want ErrEmergencyContactRequired, got %v", err)
	}
	err = req.ConfirmEmergencyContact(rina, "Budi", "08123456789")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}

func TestSuggestAlternativeDates(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara", now)
	err := req.SuggestDates(budi, day(9), day(12)) // before now (day 10)
	if !errors.Is(err, ErrDateBeforeToday) {
		t.Fatalf("want ErrDateBeforeToday, got %v", err)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestEmergencyContactAndSuggestDatesService

Tambah unit test service untuk konfirmasi kontak darurat dan penolakan berusulan

Menambahkan pengujian usecase application service untuk memastikan trace event dan pembaruan state tersimpan dengan benar saat LV-025 dieksekusi oleh karyawan dan LV-026 oleh atasan.

- Service berhasil memvalidasi dan mencatat trace LV-025 pada store log saat kontak darurat dikonfirmasi
- Service menolak konfirmasi jika aktor bukan pemilik pengajuan cuti

```go
func TestConfirmEmergencyContactService(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)

	err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", req.ID, EmergencyContactInput{
		Name:  "Andi",
		Phone: "081234567890",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) < 2 || store.Log[1].Trace != "LV-025" {
		t.Fatalf("want LV-025 event, got %+v", store.Log)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestEmergencyContactAndRejectWithSuggestionHandler

Tambah integration test HTTP handler untuk LV-025 dan usulan tanggal penolakan

Menambahkan test case HTTP endpoint POST /api/v1/leave-requests/:id/emergency-contact dan penanganan penolakan dengan usulan tanggal lain.

- Endpoint POST /api/v1/leave-requests/:id/emergency-contact mengembalikan HTTP 200 OK jika payload valid
- Endpoint mengembalikan HTTP 422 Unprocessable Entity bila field kontak kosong

```go
func TestConfirmEmergencyContactEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	payload := `{"name":"Dewi","phone":"081299998888"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", payload)
	if code != http.StatusOK {
		t.Fatalf("emergency contact: %d %v", code, body)
	}
}
```

## S14 [test] MODIFY frontend/lib/api.test.ts · testEmergencyContactAndSuggestAPI

Tambah unit test klien API frontend untuk emergency contact dan usulan tanggal

Menguji pemanggilan fungsi klien API confirmEmergencyContact dan rejectLeaveRequestWithSuggestion apakah menyertakan headers dan format payload yang sesuai.

- confirmEmergencyContact memanggil URL yang tepat dengan method POST dan header X-Actor-Id
- APIError diteruskan dengan benar saat server membalas dengan status 4xx

```ts
it("sends emergency contact info to the server", async () => {
  const fetchMock = reply(200, { data: { id: "r1", emergencyContactName: "Budi" } });
  const res = await confirmEmergencyContact("e-rina", "r1", { name: "Budi", phone: "081234567890" });

  expect(res).toEqual({ id: "r1", emergencyContactName: "Budi" });
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/emergency-contact");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-rina");
});
```

## Risiko

- BPMN menyatakan bahwa LV-025 (Konfirmasi kontak darurat) berada setelah persetujuan, namun apakah pengajuan cuti berstatus tetap APPROVED atau memerlukan sub-status tersendiri belum didefinisikan secara eksplisit dalam BPMN.
- BPMN menyatakan batas usulan tanggal paling lama 30 hari dan tidak boleh sebelum hari ini pada LV-026, yang memerlukan validasi dinamis (CURRENT_DATE) di level usecase/aplikasi daripada static check constraint di database.
- Apakah konfirmasi kontak darurat (LV-025) harus diselesaikan sebelum status cuti berubah menjadi disetujui (APPROVED), atau apakah persetujuan dan kontak darurat berjalan paralel secara independen?
- Apakah usulan tanggal lain (LV-026) mengubah status permohonan cuti menjadi status baru atau tetap berstatus ditolak (REJECTED) dengan catatan rekomendasi tanggal?
- Apakah konfirmasi kontak darurat (LV-025) harus diselesaikan sebelum status cuti resmi berubah menjadi APPROVED, atau dapat diisi kapan saja setelah split paralel?
- Apakah pengusulan tanggal alternatif (LV-026) akan otomatis membuat draf/pengajuan cuti baru untuk karyawan atau hanya dicatat sebagai lampiran penolakan?
- Apakah usulan tanggal lain (LV-026) bersifat opsional bagi Atasan saat melakukan penolakan (karena inclusiveGateway GW-LV-TOLAK-SPLIT), ataukah ada kondisi prasyarat tertentu yang menentukan kapan LV-026 harus dijalankan?
- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum permohonan berstatus APPROVED secara penuh (GW-LV-SETUJU-JOIN), atau dapat dilakukan bersamaan secara asinkron?
