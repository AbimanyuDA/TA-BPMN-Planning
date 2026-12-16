# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_emergency_contact_and_suggested_dates.up.sql

Tambah kolom kontak darurat dan tanggal usulan pada leave_requests

Buat file migrasi baru untuk menambahkan kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date pada tabel leave_requests beserta constraint validasi tanggal usulan.

- Migrasi 000003_emergency_contact_and_suggested_dates.up.sql dapat dijalankan tanpa error pada PostgreSQL.
- Kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date tersedia di tabel leave_requests.
- Constraint check_suggested_dates memvalidasi bahwa jika salah satu tanggal usulan diisi, keduanya harus terisi dan suggested_end_date >= suggested_start_date.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT NOT NULL DEFAULT '',
    ADD COLUMN emergency_contact_phone TEXT NOT NULL DEFAULT '',
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE;

ALTER TABLE leave_requests
    ADD CONSTRAINT check_suggested_dates CHECK (
        (suggested_start_date IS NULL AND suggested_end_date IS NULL) OR
        (suggested_start_date IS NOT NULL AND suggested_end_date IS NOT NULL AND suggested_end_date >= suggested_start_date)
    );
```

## S2 [db] CREATE backend/migrations/000003_emergency_contact_and_suggested_dates.down.sql

Buat migrasi rollback untuk kolom kontak darurat dan usulan tanggal

Buat file migrasi down untuk menghapus constraint dan kolom yang ditambahkan pada migrasi up 000003.

- Migrasi 000003_emergency_contact_and_suggested_dates.down.sql dapat dieksekusi tanpa error dan mengembalikan skema leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_suggested_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS suggested_start_date,
    DROP COLUMN IF EXISTS suggested_end_date;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri selectRequest dan pemetaan persistensi PostgreSQL

Perbarui konstanta selectRequest serta fungsi Update/SaveDecision/SaveEmergencyContact untuk mendukung kolom baru emergency contact dan suggested dates.

- Query selectRequest memuat field emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date.
- Method SaveEmergencyContact berhasil memperbarui kontak darurat pada basis data.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone,
       r.suggested_start_date, r.suggested_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SaveEmergencyContact(ctx context.Context, id string, name, phone string) error {
	_, err := s.Pool.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1`,
		id, name, phone)
	return err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Tambah konstanta trace, error validasi, dan fungsi validasi untuk LV-025 serta LV-026 di domain

Tambahkan konstanta TraceConfirmEmergency = "LV-025" dan TraceSuggestDates = "LV-026". Definisikan error domain baru: ErrEmergencyContactRequired, ErrEmergencyPhoneRequired, ErrSuggestedDatePast, ErrSuggestedDateInvalid, ErrSuggestedDateTooLong. Tambahkan field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, SuggestedEndDate pada struct LeaveRequest bila diperlukan, serta fungsi validasi ConfirmEmergencyContact dan ValidateSuggestedDates yang mematuhi batas maksimal 30 hari (kedua ujung dihitung) dan tidak boleh sebelum hari ini (now).

- Konstanta TraceConfirmEmergency ("LV-025") dan TraceSuggestDates ("LV-026") tersedia.
- Fungsi ValidateSuggestedDates mengembalikan error jika tanggal mulai sebelum hari ini atau rentang lebih dari 30 hari.

```go
const (
	TraceConfirmEmergency = "LV-025"
	TraceSuggestDates      = "LV-026"
)

var (
	ErrEmergencyContactRequired = errors.New("nama kontak darurat wajib diisi")
	ErrEmergencyPhoneRequired   = errors.New("nomor telepon kontak darurat wajib diisi")
	ErrSuggestedDatePast        = errors.New("tanggal usulan tidak boleh sebelum hari ini")
	ErrSuggestedDateInvalid     = errors.New("rentang tanggal usulan tidak valid")
	ErrSuggestedDateTooLong     = errors.New("rentang tanggal usulan melebihi batas maksimum")
)

func ValidateSuggestedDates(start, end, today time.Time) (int, error) {
	if start.Before(today) {
		return 0, ErrSuggestedDatePast
	}
	if end.Before(start) {
		return 0, ErrSuggestedDateInvalid
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return 0, ErrSuggestedDateTooLong
	}
	return days, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan metode use case untuk konfirmasi kontak darurat dan usulan tanggal alternatif

Definisikan DTO ConfirmEmergencyInput (ContactName, ContactPhone) dan SuggestDatesInput (SuggestedStartDate, SuggestedEndDate). Tambahkan metode ConfirmEmergencyContact(ctx, actorID, requestID, in) dan SuggestAlternativeDates(ctx, actorID, requestID, in) pada struct Service. Validasi peran aktor (karyawan untuk konfirmasi darurat, atasan/manager untuk usulan tanggal), validasi input dengan domain logic, simpan ke Store, dan catat event trace dengan TraceConfirmEmergency atau TraceSuggestDates.

- Service memiliki metode ConfirmEmergencyContact dan SuggestAlternativeDates.
- Input tanggal usulan divalidasi tidak boleh sebelum s.Now() dan tidak melebihi 30 hari.
- Perubahan status/data mencatat trace yang bersesuaian ke store.

```go
type ConfirmEmergencyInput struct {
	ContactName  string `json:"contact_name"`
	ContactPhone string `json:"contact_phone"`
}

type SuggestDatesInput struct {
	StartDate string `json:"start_date"`
	EndDate   string `json:"end_date"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, reqID string, in ConfirmEmergencyInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleEmployee { return domain.ErrForbidden }
	if strings.TrimSpace(in.ContactName) == "" { return domain.ErrEmergencyContactRequired }
	if strings.TrimSpace(in.ContactPhone) == "" { return domain.ErrEmergencyPhoneRequired }
	return s.Store.UpdateEmergencyContact(ctx, reqID, in.ContactName, in.ContactPhone, domain.TraceConfirmEmergency)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP untuk konfirmasi kontak darurat dan usul tanggal lain

Di method Register, tambahkan rute `POST /api/v1/leave-requests/{id}/confirm-emergency` ke handler `h.confirmEmergency` (LV-025) dan `POST /api/v1/leave-requests/{id}/suggest-dates` ke handler `h.suggestDates` (LV-026). Implementasikan kedua fungsi handler dengan pola decode request body, memanggil service use case terkait, dan mengembalikan respons JSON sesuai konvensi yang ada.

- Endpoint POST /api/v1/leave-requests/{id}/confirm-emergency dan POST /api/v1/leave-requests/{id}/suggest-dates terdaftar di mux.
- Request dengan payload tidak valid ditolak dengan HTTP 400 atau error yang sesuai.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)               // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve) // LV-002 -> LV-003
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)   // LV-002 -> LV-004
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-emergency", h.confirmEmergency) // LV-025
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/suggest-dates", h.suggestDates)         // LV-026
}

func (h Handler) confirmEmergency(w http.ResponseWriter, r *http.Request) {
	var in application.ConfirmEmergencyInput
	if !decode(w, r, &in) { return }
	id := r.PathValue("id")
	if err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Tambahkan fungsi client API frontend untuk LV-025 dan LV-026

Ekspor interface EmergencyContactInput dan SuggestDatesInput. Tambahkan fungsi `confirmEmergencyContact(actorId: string, id: string, input: EmergencyContactInput): Promise<void>` dan `suggestAlternativeDates(actorId: string, id: string, input: SuggestDatesInput): Promise<void>` yang memanggil endpoint backend yang bersangkutan.

- Fungsi confirmEmergencyContact dan suggestAlternativeDates tersedia dan diekspor dari frontend/lib/api.ts.
- Request dikirim dengan path, method POST, dan payload JSON yang sesuai.

```ts
export interface EmergencyContactInput {
  contact_name: string;
  contact_phone: string;
}

export interface SuggestDatesInput {
  start_date: string;
  end_date: string;
}

/** LV-025 Konfirmasi kontak darurat */
export function confirmEmergencyContact(actorId: string, id: string, input: EmergencyContactInput): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/confirm-emergency`, actorId, {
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

Buat komponen dialog atau form konfirmasi kontak darurat

Menambahkan komponen antarmuka untuk tugas LV-025 ('Konfirmasi kontak darurat') yang meminta karyawan mengisi nama dan nomor telepon yang bisa dihubungi selama cuti ketika pengajuan disetujui.

- Komponen merender input nama dan nomor telepon kontak darurat.
- Form melakukan validasi required pada kedua field dan memanggil callback penyimpanan saat disubmit.

```tsx
import { useState, type FormEvent } from "react";

interface EmergencyContactDialogProps {
  requestId: string;
  onSubmitContact: (contact: { name: string; phone: string }) => Promise<void>;
  onCancel?: () => void;
}

export function EmergencyContactDialog({ requestId, onSubmitContact, onCancel }: EmergencyContactDialogProps) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    try {
      await onSubmitContact({ name, phone });
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h3>Konfirmasi Kontak Darurat</h3>
      <label>
        Nama Kontak
        <input type="text" required value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label>
        Nomor Telepon
        <input type="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} />
      </label>
      <button type="submit" className="leave-button" disabled={submitting}>Simpan Kontak</button>
    </form>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambahkan opsi pengusulan tanggal alternatif pada form review penolakan

Menyesuaikan form ReviewItem agar ketika atasan menolak pengajuan, atasan memiliki opsi untuk mengusulkan rentang tanggal baru (userTask LV-026 'Usulkan tanggal lain') dengan validasi tanggal tidak boleh sebelum hari ini dan rentang maksimal 30 hari.

- Tersedia input toggle/checkbox dan date picker untuk usulan tanggal alternatif saat penolakan.
- Tanggal usulan divalidasi tidak boleh mendahului hari ini dan tidak melebihi rentang 30 hari (inklusif).

```tsx
const [proposeAlternate, setProposeAlternate] = useState(false);
const [suggestedStart, setSuggestedStart] = useState("");
const [suggestedEnd, setSuggestedEnd] = useState("");

function validateProposedDates(start: string, end: string): string | null {
  const today = new Date().toISOString().split("T")[0];
  if (start < today) return "Tanggal usulan tidak boleh sebelum hari ini.";
  if (end < start) return "Tanggal selesai usulan tidak boleh sebelum tanggal mulai.";
  const diffDays = Math.round((new Date(end).getTime() - new Date(start).getTime()) / 86400000) + 1;
  if (diffDays > 30) return "Rentang usulan paling lama 30 hari.";
  return null;
}
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan styling untuk field usulan tanggal dan formulir kontak darurat

Menambahkan styling CSS untuk mendukung elemen form kontak darurat dan opsi usulan tanggal alternatif pada komponen review cuti.

- Style .leave-review__proposal dan .leave-review__proposal-dates diterapkan secara rapi dan selaras dengan variabel tema global.

```css
.leave-review__proposal {
  margin-top: 12px;
  padding: 12px;
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
}

.leave-review__proposal-dates {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 8px;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestEmergencyContactAndProposedDates

Tambah unit test domain untuk kontak darurat dan tanggal usulan baru

Menambahkan pengujian domain untuk fungsi/metode baru pada leave request terkait pengisian kontak darurat (LV-025) dan validasi pengusulan tanggal alternatif oleh atasan (LV-026: tanggal usulan tidak boleh sebelum hari ini dan paling lama 30 hari).

- Test memastikan bahwa tanggal usulan yang sebelum hari ini ditolak.
- Test memastikan durasi tanggal usulan yang melebihi batas 30 hari ditolak.
- Test memastikan validasi kontak darurat (nama dan nomor telepon) berjalan dengan benar.

```go
func TestProposeAlternativeDatesValidation(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	cases := []struct {
		name       string
		start, end time.Time
		want       error
	}{
		{"start before today", now.AddDate(0, 0, -1), now.AddDate(0, 0, 2), ErrBadDate},
		{"longer than limit", now.AddDate(0, 0, 1), now.AddDate(0, 0, MaxDays+2), ErrTooLong},
		{"end before start", now.AddDate(0, 0, 5), now.AddDate(0, 0, 2), ErrInvalidDates},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			if err := req.ProposeDates(budi, c.start, c.end, now); !errors.Is(err, c.want) {
				t.Fatalf("want %v, got %v", c.want, err)
			}
		})
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestConfirmEmergencyContactAndProposeDates

Tambah unit test use case service untuk alur kontak darurat dan usulan tanggal alternatif

Menambahkan skenario pengetesan service layer untuk mengonfirmasi kontak darurat (LV-025) dan atasan yang menolak sambil mengusulkan tanggal baru (LV-026) dengan pencatatan trace audit log yang sesuai.

- Skenario konfirmasi kontak darurat berhasil menyimpan data dan mencatat trace LV-025.
- Skenario penolakan dengan usulan tanggal lain memvalidasi input tanggal dan mencatat trace LV-026.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)

	err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", req.ID, EmergencyContactInput{
		Name:  "Budi Darurat",
		Phone: "08123456789",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) < 2 || store.Log[len(store.Log)-1].Trace != "LV-025" {
		t.Fatalf("expected LV-025 trace in audit log, got %+v", store.Log)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestEmergencyContactAndProposeDatesEndpoints

Tambah test HTTP endpoint untuk kontak darurat dan usulan tanggal penolakan

Menambahkan test API handler untuk endpoint konfirmasi kontak darurat (POST /api/v1/leave-requests/:id/emergency-contact) dan penolakan berusulan (POST /api/v1/leave-requests/:id/reject dengan usulan tanggal).

- Endpoint konfirmasi kontak darurat mengembalikan 200 OK saat payload valid.
- Endpoint penolakan dengan tanggal usulan menghasilkan 200 OK dan memperbarui status permintaan.

```go
func TestConfirmEmergencyContactEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	payload := `{"name":"Dewi","phone":"0812345678"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", payload)
	if code != http.StatusOK {
		t.Fatalf("emergency contact: %d %v", code, body)
	}
}
```

## S14 [test] MODIFY frontend/lib/api.test.ts · apiTestEmergencyAndAlternativeDates

Tambah test frontend API client untuk fungsi kontak darurat dan penolakan berusulan

Menambahkan unit test pada fungsi client frontend api.ts untuk memanggil API konfirmasi kontak darurat dan menolak dengan tanggal alternatif usulan.

- Test memverifikasi URL, method POST, header actor ID, dan body JSON yang dikirimkan untuk LV-025.
- Test memverifikasi parameter opsional tanggal usulan pada fungsi reject.

```ts
it("submits emergency contact information", async () => {
  const fetchMock = reply(200, { data: { id: "r1", status: "APPROVED" } });
  await confirmEmergencyContact("e-rina", "r1", { name: "Dewi", phone: "0812345678" });

  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/emergency-contact");
  expect(init.method).toBe("POST");
  expect(JSON.parse(init.body)).toEqual({ name: "Dewi", phone: "0812345678" });
});
```

## Risiko

- Apakah konfirmasi kontak darurat (LV-025) wajib diisi sebelum status menjadi APPROVED sepenuhnya atau dapat diisi secara terpisah setelah persetujuan manajer?
- Apakah tanggal usulan (LV-026) harus divalidasi tidak boleh sebelum hari ini langsung pada level constraint database atau cukup pada validasi usecase/domain?
- BPMN tidak mendefinisikan secara spesifik apakah pengusulan tanggal alternatif (LV-026) langsung mengubah pengajuan cuti yang ditolak menjadi pengajuan baru atau hanya dicatat sebagai catatan/rekomendasi saran.
- BPMN tidak menjelaskan status akhir atau tahapan berikutnya bagi karyawan setelah atasan mengusulkan tanggal lain pada percabangan penolakan.
- Bagaimana format payload API persisnya ketika penolakan disertai usulan tanggal baru, apakah dikirimkan ke endpoint terpisah atau bagian dari payload reject?
- Apakah konfirmasi kontak darurat menghalangi perubahan status cuti menjadi final, atau disimpan secara independen dalam paralel flow?
- Apakah konfirmasi kontak darurat (LV-025) wajib diisi sebelum status cuti menjadi fully approved atau berjalan paralel tanpa memblokir finalisasi?
- Apakah karyawan harus memberikan persetujuan atau konfirmasi terpisah atas tanggal usulan baru dari atasan (LV-026)?
