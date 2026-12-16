# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_emergency_contact_and_proposed_dates.up.sql

Buat migrasi skema untuk kontak darurat dan usulan tanggal alternatif

Tambahkan kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date ke tabel leave_requests beserta constraint validasi tanggal usulan.

- Migrasi 000003_emergency_contact_and_proposed_dates.up.sql berhasil dieksekusi
- Kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, proposed_end_date berhasil ditambahkan pada tabel leave_requests
- Constraint check_proposed_dates memvalidasi pasangan tanggal usulan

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

## S2 [db] CREATE backend/migrations/000003_emergency_contact_and_proposed_dates.down.sql

Buat rollback migrasi untuk kontak darurat dan usulan tanggal alternatif

Hapus kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date dari tabel leave_requests jika migrasi di-rollback.

- Migrasi 000003_emergency_contact_and_proposed_dates.down.sql dapat dieksekusi tanpa error
- Kolom dan constraint yang ditambahkan pada migrasi up terhapus bersih

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_proposed_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS proposed_end_date;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui query SQL dan pemetaan kolom pada Store PostgreSQL

Perbarui konstanta selectRequest dan pemindaian baris di Store untuk mencakup kolom baru: emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date. Tambahkan penanganan update untuk usulan tanggal pada penolakan serta konfirmasi kontak darurat.

- Query selectRequest membaca seluruh 15 kolom sesuai pembaruan skema
- Metode pemindaian (Scan) memetakan field kontak darurat dan tanggal usulan ke domain.LeaveRequest tanpa error

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone,
       r.proposed_start_date, r.proposed_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Update SaveDecision to persist proposed dates if present
// and add ConfirmEmergencyContact method if needed by domain.
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · Review

Perbarui domain model untuk mendukung kontak darurat (LV-025) dan usulan tanggal alternatif (LV-026)

Tambahkan konstanta trace `TraceEmergencyContact = "LV-025"` dan `TraceSuggestAlternative = "LV-026"`. Tambahkan error domain untuk validasi kontak darurat (`ErrEmergencyContactRequired`, `ErrEmergencyPhoneRequired`) dan validasi usulan tanggal (`ErrSuggestedDateInPast`, `ErrSuggestedDateInvalid`, `ErrSuggestedDateTooLong`). Perbarui struct `LeaveRequest` dengan field kontak darurat (`EmergencyContactName`, `EmergencyContactPhone`) dan usulan tanggal (`SuggestedStartDate`, `SuggestedEndDate`). Tambahkan method domain untuk mengonfirmasi kontak darurat serta mengusulkan tanggal alternatif sesuai aturan BPMN (usulan tanggal tidak boleh sebelum hari ini dan maksimal 30 hari).

- LV-025: Error dikembalikan jika nama atau telepon kontak darurat kosong atau jika aktor bukan pemilik pengajuan cuti.
- LV-026: Error dikembalikan jika usulan tanggal sebelum hari ini, tanggal akhir sebelum tanggal mulai, atau durasi lebih dari 30 hari.
- Trace constant untuk LV-025 dan LV-026 tersedia untuk pencatatan riwayat.

```go
const (
	TraceEmergencyContact   = "LV-025"
	TraceSuggestAlternative = "LV-026"
)

var (
	ErrEmergencyContactRequired = errors.New("nama dan nomor kontak darurat wajib diisi")
	ErrSuggestedDateInPast      = errors.New("tanggal usulan tidak boleh sebelum hari ini")
)

func (r *LeaveRequest) ConfirmEmergencyContact(actor Employee, name, phone string) error {
	if actor.Role != RoleEmployee || actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	if strings.TrimSpace(name) == "" || strings.TrimSpace(phone) == "" {
		return ErrEmergencyContactRequired
	}
	r.EmergencyContactName = strings.TrimSpace(name)
	r.EmergencyContactPhone = strings.TrimSpace(phone)
	return nil
}

func (r *LeaveRequest) SuggestAlternative(manager Employee, start, end, now time.Time) error {
	if manager.Role != RoleManager || manager.ID == r.EmployeeID {
		return ErrForbidden
	}
	if start.Before(now.Truncate(24 * time.Hour)) || end.Before(start) {
		return ErrSuggestedDateInPast
	}
	if int(end.Sub(start).Hours()/24)+1 > MaxDays {
		return ErrTooLong
	}
	r.SuggestedStartDate = &start
	r.SuggestedEndDate = &end
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan usecase application service untuk LV-025 dan LV-026

Tambahkan DTO input untuk kontak darurat (`EmergencyContactInput`) dan usulan tanggal (`SuggestAlternativeInput`), atau modifikasi `ReviewInput` bila penolakan mencakup usulan tanggal alternatif sesuai percabangan inklusif GW-LV-TOLAK-SPLIT. Tambahkan method `ConfirmEmergencyContact` dan dukung `SuggestedStartDate`/`SuggestedEndDate` pada usecase penolakan/review atau method tersendiri untuk LV-026.

- Karyawan dapat memperbarui informasi kontak darurat pada pengajuan cuti miliknya.
- Event tersimpan dengan trace tag `LV-025`.
- Usulan tanggal cuti divalidasi dan disimpan saat atasan mengusulkan tanggal alternatif.

```go
type EmergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

type SuggestAlternativeInput struct {
	StartDate string `json:"startDate"`
	EndDate   string `json:"endDate"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, leaveID string, in EmergencyContactInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Get(ctx, leaveID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.ConfirmEmergencyContact(actor, in.Name, in.Phone); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, req, domain.TraceEmergencyContact)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Register

Daftarkan endpoint HTTP untuk konfirmasi kontak darurat dan usulan tanggal alternatif

Daftarkan rute HTTP baru pada handler `Register`: `POST /api/v1/leave-requests/{id}/emergency-contact` (LV-025) dan perbarui rute penolakan/usulan `POST /api/v1/leave-requests/{id}/suggest` atau payload penolakan (LV-026). Implementasikan fungsi handler terkait dengan mendecode request body dan memanggil Service.

- Endpoint POST `/api/v1/leave-requests/{id}/emergency-contact` merespons 200 OK dengan data permintaan yang diperbarui.
- Endpoint menolak request dengan payload tidak valid dengan status 400 Bad Request.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.emergencyContact) // LV-025
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/suggest", h.suggestAlternative)         // LV-026
}

func (h Handler) emergencyContact(w http.ResponseWriter, r *http.Request) {
	var in application.EmergencyContactInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · confirmEmergencyContact

Tambahkan fungsi client API untuk konfirmasi kontak darurat dan usulan tanggal alternatif

Tambahkan tipe TypeScript untuk input kontak darurat dan usulan tanggal, serta fungsi API wrapper `confirmEmergencyContact` dan `suggestAlternativeDates` yang memanggil endpoint backend yang baru.

- `confirmEmergencyContact` mengirim request POST ke `/leave-requests/:id/emergency-contact` dengan header actor.
- `suggestAlternativeDates` mengirim request POST ke `/leave-requests/:id/suggest` dengan header actor.

```ts
export interface EmergencyContactInput {
  name: string;
  phone: string;
}

export interface SuggestAlternativeInput {
  startDate: string;
  endDate: string;
}

/** LV-025 Konfirmasi kontak darurat */
export function confirmEmergencyContact(actorId: string, id: string, input: EmergencyContactInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-026 Usulkan tanggal lain */
export function suggestAlternativeDates(actorId: string, id: string, input: SuggestAlternativeInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/suggest`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambahkan input usulan tanggal lain pada peninjauan cuti

Perbarui komponen ReviewItem untuk mendukung user task LV-026 ('Usulkan tanggal lain'). Tambahkan state untuk usulan tanggal mulai (proposedStartDate) dan tanggal selesai (proposedEndDate). Sesuai aturan NOTE-LV-026 dan NOTE-GW-LV-TOLAK-SPLIT, atasan dapat menyertakan usulan rentang tanggal saat menolak cuti dengan validasi tanggal tidak boleh sebelum hari ini dan paling lama 30 hari. Sertakan data usulan tersebut ke fungsi API penolakan.

- Form peninjauan menampilkan input opsional untuk tanggal mulai dan selesai usulan.
- Validasi memastikan tanggal selesai usulan tidak sebelum tanggal mulai usulan.
- Payload penolakan menyertakan usulan tanggal baru jika diisi oleh atasan.

```tsx
const [proposedStartDate, setProposedStartDate] = useState("");
const [proposedEndDate, setProposedEndDate] = useState("");

// Pada decide("reject"):
if (proposedStartDate || proposedEndDate) {
  if (!proposedStartDate || !proposedEndDate) {
    setError("Kedua tanggal usulan harus diisi bila mengajukan usulan.");
    return;
  }
  if (proposedEndDate < proposedStartDate) {
    setError("Tanggal selesai usulan tidak boleh sebelum tanggal mulai usulan.");
    return;
  }
}
const decided = decision === "approve"
  ? await approveLeaveRequest(actorId, request.id)
  : await rejectLeaveRequest(actorId, request.id, note, proposedStartDate && proposedEndDate ? { startDate: proposedStartDate, endDate: proposedEndDate } : undefined);
// Di dalam JSX tambahkan input tanggal usulan jika ditolak
```

## S9 [ui] CREATE frontend/features/leave/leave-emergency-contact-form.tsx · LeaveEmergencyContactForm

Buat komponen formulir konfirmasi kontak darurat

Buat komponen formulir baru untuk mendukung User Task LV-025 ('Konfirmasi kontak darurat'). Sesuai NOTE-LV-025, karyawan mengisi nama dan nomor telepon yang bisa dihubungi selama cuti ketika pengajuan cuti disetujui.

- Komponen merender formulir dengan field nama kontak dan nomor telepon wajib diisi.
- Memanggil callback onSubmit saat formulir dikirimkan dengan sukses.

```tsx
import { useState, type FormEvent } from "react";

interface LeaveEmergencyContactFormProps {
  requestId: string;
  onSubmit: (name: string, phone: string) => Promise<void>;
}

export function LeaveEmergencyContactForm({ requestId, onSubmit }: LeaveEmergencyContactFormProps) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setLoading(true);
    try {
      await onSubmit(name, phone);
    } finally {
      setLoading(false);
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
      <button type="submit" className="leave-button" disabled={loading}>Simpan</button>
    </form>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi usulan tanggal alternatif dan kontak darurat di daftar cuti

Perbarui komponen LeaveList pada tabel permintaan cuti untuk menampilkan kolom/catatan tambahan terkait kontak darurat (LV-025) atau usulan tanggal baru dari atasan (LV-026) jika pengajuan cuti ditolak dengan alternatif.

- Tabel permintaan cuti menampilkan tanggal usulan alternatif pada baris permintaan yang memiliki usulan tanggal dari atasan.

```tsx
<td className="leave-muted">
  {r.reviewNote || "—"}
  {r.proposedStartDate && r.proposedEndDate && (
    <div className="leave-proposed-dates">
      Usulan: {formatRange(r.proposedStartDate, r.proposedEndDate)}
    </div>
  )}
</td>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya styling untuk usulan tanggal dan formulir kontak darurat

Tambahkan class CSS pendukung untuk elemen usulan tanggal baru pada tabel/peninjauan cuti (.leave-proposed-dates) dan layout form kontak darurat.

- Class CSS .leave-proposed-dates dan .leave-review__proposal terdefinisi dan diterapkan tanpa merusak tata letak kartu yang ada.

```css
.leave-proposed-dates {
  margin-top: 4px;
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
  font-style: italic;
}

.leave-review__proposal {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 8px;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestConfirmEmergencyContactAndSuggestDates

Tambah unit test domain untuk kontak darurat (LV-025) dan usulan tanggal penolakan (LV-026)

Tambahkan skenario pengujian di domain leave_request_test.go untuk memvalidasi fungsi konfirmasi kontak darurat (nama dan nomor kontak tidak boleh kosong) pada status APPROVED, serta validasi usulan tanggal penolakan (LV-026: tanggal usulan tidak boleh sebelum hari ini dan paling lama 30 hari).

- TestConfirmEmergencyContact berhasil memvalidasi nama dan nomor kontak darurat terisi dan tersimpan pada entity
- TestRejectWithAlternativeDatesValidation memverifikasi tanggal usulan tidak boleh sebelum hari ini dan batas maks 30 hari sesuai NOTE-LV-026
- go test ./backend/internal/leave/domain/... lolos tanpa error

```go
func TestConfirmEmergencyContact(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	_ = req.Approve(budi, now)
	err := req.ConfirmEmergencyContact("Budi Contact", "08123456789")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.EmergencyContactName != "Budi Contact" || req.EmergencyContactPhone != "08123456789" {
		t.Fatalf("unexpected contact: %+v", req)
	}
}

func TestRejectWithAlternativeDatesValidation(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	// Alt start before today (fixed now)
	err := req.RejectWithAlternative(budi, "Bentrok proyek", day(9), day(12), now)
	if !errors.Is(err, ErrInvalidDates) {
		t.Fatalf("want ErrInvalidDates for past dates, got: %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestServiceEmergencyContactAndSuggestDates

Tambah unit test service untuk konfirmasi kontak darurat dan penolakan dengan usulan tanggal

Tambahkan unit test di application/service_test.go yang memverifikasi pemanggilan method service ConfirmEmergencyContact (LV-025) dan RejectLeaveRequest dengan usulan tanggal alternatif (LV-026/GW-LV-TOLAK-SPLIT), termasuk pencatatan audit trace event yang sesuai.

- Service memverifikasi bahwa hanya karyawan terkait yang dapat mengisi kontak darurat LV-025
- Service menyimpan tanggal alternatif usulan atasan saat reject jika diberikan
- go test ./backend/internal/leave/application/... lolos tanpa kegagalan

```go
func TestConfirmEmergencyContactService(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Approve(context.Background(), "e-budi", got.ID)

	err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", got.ID, EmergencyContactInput{
		Name: "Ayah", Phone: "0812345678",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if store.Requests[got.ID].EmergencyContactName != "Ayah" {
		t.Fatalf("emergency contact name not saved")
	}
}

func TestRejectWithAlternativeDatesService(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, _ := svc.Submit(context.Background(), "e-rina", input)
	err := svc.Reject(context.Background(), "e-budi", got.ID, RejectInput{
		Note: "Bentrok agenda",
		SuggestStartDate: "2026-11-20",
		SuggestEndDate: "2026-11-22",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestEmergencyContactAndRejectAlternativeEndpoints

Tambah endpoint HTTP test untuk konfirmasi kontak darurat dan penolakan alternatif

Perbarui handler_test.go untuk menguji endpoint HTTP konfirmasi kontak darurat `POST /api/v1/leave-requests/:id/emergency-contact` dan pengiriman alternatif tanggal pada rejection `POST /api/v1/leave-requests/:id/reject`.

- Endpoint POST /api/v1/leave-requests/:id/emergency-contact mengembalikan HTTP 200 dengan data kontak yang tersimpan
- Endpoint POST /api/v1/leave-requests/:id/reject menerima payload opsional tanggal usulan LV-026 dan mengembalikan status REJECTED
- go test ./backend/internal/leave/adapter/http/... berhasil dijalankan

```go
func TestEmergencyContactEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	payload := `{"name":"Keluarga","phone":"08123456789"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", payload)
	if code != http.StatusOK {
		t.Fatalf("emergency-contact: %d %v", code, body)
	}
	if body["data"].(map[string]any)["emergency_contact_name"] != "Keluarga" {
		t.Fatalf("emergency contact name not matching: %v", body)
	}
}
```

## S15 [test] CREATE frontend/features/leave/emergency-contact-form.test.tsx

Buat unit test komponen EmergencyContactForm

Buat unit test testing-library untuk komponen EmergencyContactForm (LV-025) guna memverifikasi pengisian nama, nomor telepon, dan validasi field wajib.

- Pengujian memverifikasi pemanggilan confirmEmergencyContact dengan parameter actorId, requestId, nama, dan telepon yang benar
- Validasi input menolak field nama atau telepon yang kosong
- npm test atau vitest run frontend/features/leave/emergency-contact-form.test.tsx lulus

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactForm } from "./emergency-contact-form";

afterEach(() => vi.restoreAllMocks());

describe("EmergencyContactForm", () => {
  it("submits contact name and phone number", async () => {
    const saveContact = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue({} as any);
    const onSaved = vi.fn();
    render(<EmergencyContactForm requestId="r1" actorId="e-rina" onSaved={onSaved} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Nama Kontak/i), "Budi Santoso");
    await user.type(screen.getByLabelText(/Nomor Telepon/i), "08123456789");
    await user.click(screen.getByRole("button", { name: /Simpan Kontak/i }));

    expect(saveContact).toHaveBeenCalledWith("e-rina", "r1", {
      name: "Budi Santoso",
      phone: "08123456789",
    });
    expect(onSaved).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah tanggal usulan (proposed_start_date/proposed_end_date) memiliki batas minimal (misal >= hari ini) yang perlu ditegakkan langsung di level constraint database atau cukup di level validasi use case?
- Apakah konfirmasi kontak darurat (LV-025) wajib diisi sebelum status pengajuan benar-benar final menjadi disetujui, atau disimpan melalui endpoint/transaksi terpisah?
- Apakah pengisian kontak darurat (LV-025) bersifat wajib sebelum pengajuan cuti dianggap selesai (LV-END) atau dapat diisi terpisah setelah persetujuan?
- Apakah usulan tanggal alternatif (LV-026) dikirim bersamaan dengan keputusan penolakan (LV-004) atau sebagai aksi terpisah oleh atasan?
- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum permintaan cuti ditandai selesai secara keseluruhan, ataukah dapat diisi kapan saja setelah persetujuan?
- Apakah konfirmasi kontak darurat (LV-025) bersifat memblokir (blocking) sebelum cuti benar-benar final/selesai, mengingat parallel gateway GW-LV-SETUJU-JOIN menunggu LV-025 dan LV-003 sebelum menuju GW-LV-MERGE?
