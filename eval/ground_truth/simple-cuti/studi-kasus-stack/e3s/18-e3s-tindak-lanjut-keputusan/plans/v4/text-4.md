# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_emergency_contact_and_proposed_dates.up.sql

Tambah kolom kontak darurat dan tanggal usulan pada tabel leave_requests

Buat migrasi SQL baru untuk menambahkan kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date ke tabel leave_requests, beserta konstrain validasi tanggal usulan.

- Migrasi 000003_add_emergency_contact_and_proposed_dates.up.sql dapat dijalankan dengan sukses pada PostgreSQL.
- Kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date tersedia pada tabel leave_requests.
- Gagal menyimpan data apabila proposed_start_date diisi namun proposed_end_date bernilai NULL (atau sebaliknya), atau jika proposed_end_date lebih awal dari proposed_start_date.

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

Buat migrasi rollback untuk penambahan kontak darurat dan tanggal usulan

Buat file migrasi down untuk menghapus kolom dan batasan yang ditambahkan pada migrasi 000003.

- Migrasi 000003_add_emergency_contact_and_proposed_dates.down.sql berhasil di-rollback tanpa error.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_proposed_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS proposed_end_date;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui selectRequest, query scan, dan penyimpanan keputusan serta kontak darurat

Perbarui query selectRequest dan pemindaian (scan) baris untuk memetakan kolom baru (emergency_contact_name, emergency_contact_phone, proposed_start_date, proposed_end_date), sesuaikan SaveDecision untuk menyimpan usulan tanggal atasan, dan tambahkan fungsi penyimpanan kontak darurat.

- Query selectRequest mengambil field emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date.
- Store.SaveEmergencyContact berhasil memperbarui kolom emergency_contact_name dan emergency_contact_phone untuk ID permohonan cuti tertentu.
- SaveDecision mampu menyimpan proposed_start_date dan proposed_end_date saat status cuti ditolak dengan usulan tanggal.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone, r.proposed_start_date, r.proposed_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SaveEmergencyContact(ctx context.Context, id, name, phone string) error {
	_, err := s.Pool.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1`, id, name, phone)
	return err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Tambah konstanta trace, error, dan validasi domain untuk kontak darurat (LV-025) dan usulan tanggal (LV-026)

Tambahkan trace constants TraceEmergencyContact (LV-025) dan TraceSuggestDates (LV-026), definisi error ErrEmergencyContactRequired, ErrEmergencyPhoneRequired, ErrSuggestedDatePast, ErrSuggestedDateInvalid, ErrSuggestedDateTooLong, perbarui tipe LeaveRequest untuk menampung EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, SuggestedEndDate, serta fungsi domain SetEmergencyContact dan SetSuggestedDates sesuai aturan teks BPMN.

- LeaveRequest memiliki field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, dan SuggestedEndDate.
- ConfirmEmergencyContact mengembalikan error jika nama atau nomor telepon kosong.
- SuggestDates memvalidasi tanggal mulai tidak sebelum hari ini dan durasi tidak melebihi MaxDays (30 hari).

```go
const (
	TraceEmergencyContact = "LV-025"
	TraceSuggestDates     = "LV-026"
)

var (
	ErrEmergencyContactRequired = errors.New("nama dan nomor kontak darurat wajib diisi")
	ErrEmergencyPhoneRequired   = errors.New("nomor telepon darurat wajib diisi")
	ErrSuggestedDatePast        = errors.New("tanggal usulan tidak boleh sebelum hari ini")
	ErrSuggestedDateInvalid     = errors.New("tanggal selesai usulan tidak boleh sebelum tanggal mulai usulan")
	ErrSuggestedDateTooLong     = errors.New("rentang usulan tanggal paling lama 30 hari")
)

func (r LeaveRequest) ConfirmEmergencyContact(name, phone string) (LeaveRequest, error) {
	name, phone = strings.TrimSpace(name), strings.TrimSpace(phone)
	if name == "" || phone == "" {
		return LeaveRequest{}, ErrEmergencyContactRequired
	}
	r.EmergencyContactName = name
	r.EmergencyContactPhone = phone
	return r, nil
}

func (r LeaveRequest) SuggestDates(start, end time.Time, today time.Time) (LeaveRequest, error) {
	if start.Before(today) {
		return LeaveRequest{}, ErrSuggestedDatePast
	}
	if end.Before(start) {
		return LeaveRequest{}, ErrSuggestedDateInvalid
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return LeaveRequest{}, ErrSuggestedDateTooLong
	}
	r.SuggestedStartDate = &start
	r.SuggestedEndDate = &end
	return r, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui service application untuk mendukung konfirmasi kontak darurat dan usulan tanggal penolakan

Perbarui ReviewInput atau sediakan input structs untuk kontak darurat (LV-025) dan usulan tanggal penolakan (LV-026). Perbarui Review dan sediakan method ConfirmEmergencyContact pada Service untuk mencatat kontak darurat dengan trace LV-025, serta saat Review dengan penolakan mengizinkan pengisian usulan tanggal lain (LV-026).

- Method ConfirmEmergencyContact berhasil memvalidasi actor pemilik cuti dan menyimpan data kontak darurat dengan trace LV-025.
- Method penolakan cuti mendukung penerimaan usulan tanggal baru dan menyimpannya bila disediakan.

```go
type EmergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

type RejectInput struct {
	Note               string  `json:"note"`
	SuggestedStartDate *string `json:"suggested_start_date,omitempty"`
	SuggestedEndDate   *string `json:"suggested_end_date,omitempty"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, requestID string, in EmergencyContactInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Get(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actor.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req, err = req.ConfirmEmergencyContact(in.Name, in.Phone)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, req, domain.TraceEmergencyContact)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambah endpoint HTTP untuk konfirmasi kontak darurat (LV-025) dan modifikasi payload penolakan (LV-026)

Daftarkan route 'POST /api/v1/leave-requests/{id}/emergency-contact' pada Register() di handler. Implementasikan handler method emergencyContact untuk mendecode EmergencyContactInput dan memanggil Service.ConfirmEmergencyContact. Perbarui reject handler untuk membaca input penolakan yang mencakup catatan dan usulan tanggal alternatif jika ada.

- Endpoint POST /api/v1/leave-requests/{id}/emergency-contact terdaftar pada mux.
- Request ke endpoint tersebut memproses input kontak darurat dan mengembalikan status 200 OK beserta data yang diperbarui.

```go
func (h Handler) Register(mux *http.ServeMux) {
	// Existing routes...
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.emergencyContact) // LV-025
}

func (h Handler) emergencyContact(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.EmergencyContactInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · confirmEmergencyContact

Tambah fungsi client API untuk konfirmasi kontak darurat dan usulan tanggal penolakan

Tambahkan tipe EmergencyContactInput dan RejectedWithSuggestionInput pada client TypeScript, lalu implementasikan fungsi confirmEmergencyContact(actorId, requestId, input) yang memanggil POST /api/v1/leave-requests/{id}/emergency-contact, serta perbarui rejectLeaveRequest agar mendukung pengiriman usulan tanggal alternatif.

- confirmEmergencyContact memanggil path `/leave-requests/${requestId}/emergency-contact` dengan metode POST.
- Tipe input dan response terdefinisi dengan tepat di frontend/lib/api.ts.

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

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambah kolom kontak darurat pada form pengajuan cuti

Menambahkan input untuk nama kontak darurat (emergencyContactName) dan nomor telepon darurat (emergencyContactPhone) sesuai tugas LV-025, serta meneruskannya ke fungsi submitLeaveRequest.

- Formulir pengajuan cuti menampilkan input nama dan nomor telepon kontak darurat.
- Input kontak darurat bersifat wajib (required).
- Data kontak darurat dikirimkan saat pengajuan cuti berhasil.

```tsx
const [contactName, setContactName] = useState("");
const [contactPhone, setContactPhone] = useState("");

// saat submit:
await submitLeaveRequest(actorId, {
  startDate,
  endDate,
  reason,
  emergencyContactName: contactName,
  emergencyContactPhone: contactPhone
});

// di dalam JSX return:
<label>
  Nama kontak darurat
  <input type="text" required value={contactName} onChange={(e) => setContactName(e.target.value)} />
</label>
<label>
  Nomor telepon darurat
  <input type="tel" required value={contactPhone} onChange={(e) => setContactPhone(e.target.value)} />
</label>
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambah opsi usulan tanggal alternatif pada panel peninjauan atasan

Menambahkan input tanggal mulai dan tanggal selesai usulan alternatif (LV-026) jika atasan menolak permohonan cuti, serta memvalidasi bahwa tanggal usulan tidak sebelum hari ini dan maksimal 30 hari.

- Atasan dapat memasukkan tanggal usulan mulai dan selesai saat menolak cuti.
- Validasi memastikan tanggal selesai usulan tidak mendahului tanggal mulai usulan.
- Data usulan dikirim bersama penolakan ke API rejectLeaveRequest.

```tsx
const [altStartDate, setAltStartDate] = useState("");
const [altEndDate, setAltEndDate] = useState("");

// saat decide("reject"):
if (altStartDate || altEndDate) {
  if (!altStartDate || !altEndDate || altEndDate < altStartDate) {
    setError("Tanggal usulan tidak valid.");
    return;
  }
}
await rejectLeaveRequest(actorId, request.id, note, altStartDate && altEndDate ? { startDate: altStartDate, endDate: altEndDate } : undefined);

// di dalam JSX:
<div className="leave-form__dates">
  <label>Usulan mulai <input type="date" value={altStartDate} onChange={(e) => setAltStartDate(e.target.value)} /></label>
  <label>Usulan selesai <input type="date" value={altEndDate} onChange={(e) => setAltEndDate(e.target.value)} /></label>
</div>
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi kontak darurat dan tanggal usulan pada daftar permohonan

Menampilkan tanggal usulan alternatif jika ada pada catatan penolakan serta menampilkan rincian kontak darurat bila diperlukan pada baris daftar permohonan cuti.

- Kolom catatan pada daftar cuti menampilkan rentang tanggal usulan alternatif jika tersedia.
- Jika tidak ada usulan tanggal, tampilan catatan tetap berjalan seperti semula.

```tsx
<td className="leave-muted">
  {r.reviewNote || "—"}
  {r.suggestedStartDate && r.suggestedEndDate && (
    <div className="leave-suggested-dates">
      Usulan: {formatRange(r.suggestedStartDate, r.suggestedEndDate)}
    </div>
  )}
</td>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambah styling untuk komponen kontak darurat dan tanggal usulan

Menambahkan rule CSS untuk .leave-suggested-dates dan penyesuaian layout form peninjauan usulan tanggal baru.

- Teks usulan tanggal alternatif memiliki ukuran dan warna yang selaras dengan var(--color-accent).
- Layout input peninjauan usulan tanggal tertata rapi di dalam kartu peninjauan.

```css
.leave-suggested-dates {
  margin-top: 4px;
  font-size: 0.8125rem;
  color: var(--color-accent);
  font-weight: 500;
}

.leave-review__suggested {
  display: grid;
  gap: 8px;
  margin-top: 8px;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestConfirmEmergencyContactAndProposeDates

Tambah unit test domain untuk konfirmasi kontak darurat dan usulan tanggal alternatif

Menambahkan pengujian untuk method domain baru pada LeaveRequest: pengujian konfirmasi kontak darurat (LV-025) yang memvalidasi nama kontak dan nomor telepon, serta pengujian penolakan dengan usulan tanggal baru (LV-026) yang memastikan validitas tanggal (tidak sebelum hari ini dan maksimal 30 hari).

- TestConfirmEmergencyContact berhasil jika kontak valid dan gagal jika nama atau no hp kosong
- TestRejectWithProposedDates memvalidasi usulan tanggal tidak sebelum hari ini dan paling lama 30 hari
- go test ./backend/internal/leave/domain/... lolos tanpa kegagalan

```go
func TestConfirmEmergencyContact(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	_ = req.Approve(budi, now)
	err := req.ConfirmEmergencyContact(rina, "Budi Santoso", "08123456789", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.EmergencyContactName != "Budi Santoso" || req.EmergencyContactPhone != "08123456789" {
		t.Fatalf("emergency contact not recorded: %+v", req)
	}
}

func TestRejectWithProposedDates(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	err := req.Reject(budi, "Jadwal bentrok", day(20), day(22), now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.Status != StatusRejected || req.ProposedStartDate.IsZero() {
		t.Fatalf("expected proposed dates recorded: %+v", req)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestEmergencyContactAndProposedDatesService

Tambah unit test layer application untuk konfirmasi kontak darurat dan penolakan dengan usulan tanggal

Menambahkan pengujian di application service untuk pemanggilan ConfirmEmergencyContact dan penolakan dengan usulan tanggal, memverifikasi pencatatan event trace LV-025 dan LV-026 serta penyimpanan data ke store.

- Trace LV-025 tercatat pada store event log saat kontak darurat dikonfirmasi
- Trace LV-026 tercatat pada store event log saat tanggal lain diusulkan oleh atasan
- go test ./backend/internal/leave/application/... lolos tanpa kegagalan

```go
func TestConfirmEmergencyContactService(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Approve(context.Background(), "e-budi", req.ID)

	updated, err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", req.ID, ConfirmEmergencyContactInput{
		Name: "Andi", Phone: "08123456789",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if updated.EmergencyContactName != "Andi" {
		t.Fatalf("expected emergency contact saved: %+v", updated)
	}
	if store.Log[len(store.Log)-1].Trace != "LV-025" {
		t.Fatalf("expected trace LV-025, got %+v", store.Log)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestEmergencyContactAndProposedDatesEndpoints

Tambah pengujian HTTP handler untuk endpoint konfirmasi kontak darurat dan penolakan dengan usulan

Menambahkan pengujian endpoint POST /api/v1/leave-requests/:id/confirm-emergency-contact dan POST /api/v1/leave-requests/:id/reject dengan payload usulan tanggal.

- Endpoint POST /api/v1/leave-requests/:id/confirm-emergency-contact menghasilkan HTTP 200
- Endpoint POST /api/v1/leave-requests/:id/reject menerima usulan tanggal opsional dan merespons HTTP 200
- go test ./backend/internal/leave/adapter/http/... berhasil

```go
func TestConfirmEmergencyContactEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	payload := `{"name":"Dewi","phone":"08123456789"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/confirm-emergency-contact", "e-rina", payload)
	if code != http.StatusOK {
		t.Fatalf("confirm emergency contact status: %d %v", code, body)
	}
	if body["data"].(map[string]any)["emergency_contact_name"] != "Dewi" {
		t.Fatalf("unexpected response: %v", body)
	}
}
```

## S15 [test] CREATE frontend/features/leave/emergency-contact-form.test.tsx

Tambah unit test untuk komponen form konfirmasi kontak darurat

Menguji interaksi pengguna pada komponen EmergencyContactForm (LV-025), memastikan nama dan nomor telepon divalidasi dan API dipanggil dengan benar.

- Form memanggil API confirmEmergencyContact dengan payload kontak darurat yang benar
- Form menampilkan pesan error bila kolom nama atau nomor telepon kosong
- npm test frontend/features/leave/emergency-contact-form.test.tsx lolos pengujian

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactForm } from "./emergency-contact-form";

afterEach(() => vi.restoreAllMocks());

describe("EmergencyContactForm", () => {
  it("submits contact name and phone number", async () => {
    const mockFn = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue({ id: "r1" } as api.LeaveRequest);
    const onSubmitted = vi.fn();
    render(<EmergencyContactForm requestId="r1" actorId="e-rina" onSubmitted={onSubmitted} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Nama Kontak"), "Siti");
    await user.type(screen.getByLabelText("Nomor Telepon"), "08123456789");
    await user.click(screen.getByRole("button", { name: "Simpan Kontak" }));
    expect(mockFn).toHaveBeenCalledWith("e-rina", "r1", { name: "Siti", phone: "08123456789" });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum status cuti beralih ke selesai sepenuhnya, atau apakah permohonan dianggap tetap disetujui meskipun kontak darurat belum diisi?
- Apakah batas validasi 'paling lama 30 hari dan tidak boleh sebelum hari ini' untuk tanggal usulan (LV-026) harus ditegakkan secara ketat melalui CHECK constraint di database atau di level validasi usecase/domain?
- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum pengajuan cuti berstatus selesai atau berpindah ke LV-007, mengingat gateway paralel LV-SETUJU-JOIN menggabungkan keduanya?
- Apakah usulan tanggal alternatif pada penolakan cuti (LV-026) otomatis membuat pengajuan cuti baru atau hanya berupa catatan rekomendasi bagi karyawan?
- BPMN tidak menjelaskan apakah tugas LV-025 (Konfirmasi kontak darurat) harus dilakukan sebagai langkah terpisah setelah persetujuan atau diintegrasikan di awal formulir permohonan cuti.
- Format nomor telepon darurat belum dispesifikasikan dalam BPMN apakah membutuhkan regex tertentu atau hanya non-empty string.
- BPMN tidak menjelaskan apakah penolakan cuti tetap sah jika atasan memilih tidak memberikan usulan tanggal alternatif (kondisi inclusive gateway GW-LV-TOLAK-SPLIT).
