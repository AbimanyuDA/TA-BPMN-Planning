# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_emergency_contact_and_proposed_dates.up.sql

Buat migrasi skema untuk kontak darurat dan tanggal usulan

Menambahkan kolom emergency_contact_name dan emergency_contact_phone (LV-025) serta proposed_start_date dan proposed_end_date (LV-026) pada tabel leave_requests, lengkap dengan batasan CHECK validasi tanggal usulan.

- Migrasi 000003 up berhasil dijalankan di PostgreSQL tanpa error.
- Kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date tersedia di tabel leave_requests.
- Constraint check_proposed_dates menolak baris jika hanya salah satu tanggal usulan yang diisi atau proposed_end_date < proposed_start_date.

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

Buat migrasi rollback untuk kontak darurat dan tanggal usulan

Menghapus constraint check_proposed_dates dan kolom-kolom baru yang ditambahkan di 000003 up.

- Migrasi 000003 down berhasil dijalankan dan mengembalikan struktur tabel leave_requests ke kondisi sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_proposed_dates,
    DROP COLUMN IF EXISTS proposed_end_date,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS emergency_contact_name;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL dan operasi simpan pada Postgres Store

Perbarui selectRequest, Scan/mapping, serta method SaveDecision (atau method khusus konfirmasi kontak darurat dan usulan tanggal) agar membaca dan menyimpan emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date ke tabel leave_requests.

- Fungsi pembacaan data permintaan cuti (Get/List) berhasil memetakan nilai emergency_contact_* dan proposed_*_date.
- Penyimpanan keputusan penolakan dengan usulan tanggal atau persetujuan dengan kontak darurat tersimpan dengan benar di basis data.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone, r.proposed_start_date, r.proposed_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada SaveDecision atau method update terkait:
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    emergency_contact_name = $6, emergency_contact_phone = $7,
    proposed_start_date = $8, proposed_end_date = $9
WHERE id::text = $1
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui domain LeaveRequest dengan dukungan kontak darurat dan usulan tanggal alternatif

Tambahkan konstanta trace BPMN TraceConfirmContact (LV-025) dan TraceSuggestDates (LV-026). Perbarui struct LeaveRequest dengan field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, dan SuggestedEndDate. Tambahkan method ConfirmEmergencyContact untuk validasi nama dan nomor kontak darurat sesuai LV-025 (NOTE-LV-025), serta method SuggestAlternativeDates untuk validasi tanggal usulan (tidak boleh sebelum hari ini, end tidak boleh sebelum start, maksimal 30 hari) sesuai LV-026 (NOTE-LV-026). Tambahkan error domain yang relevan.

- LeaveRequest memiliki field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, SuggestedEndDate
- ConfirmEmergencyContact mengembalikan error jika nama atau telepon kosong
- SuggestDates menolak tanggal jika start sebelum hari ini atau end sebelum start atau durasi lebih dari 30 hari

```go
const (
	TraceSubmit          = "LV-001"
	TraceApprove         = "LV-003"
	TraceReject          = "LV-004"
	TraceConfirmContact  = "LV-025"
	TraceSuggestDates    = "LV-026"
)

var (
	ErrContactRequired      = errors.New("emergency contact name and phone are required")
	ErrSuggestedDateInPast  = errors.New("suggested date cannot be in the past")
)

type LeaveRequest struct {
	// existing fields...
	EmergencyContactName  string
	EmergencyContactPhone string
	SuggestedStartDate    *time.Time
	SuggestedEndDate      *time.Time
}

func (r *LeaveRequest) ConfirmEmergencyContact(name, phone string) error {
	name, phone = strings.TrimSpace(name), strings.TrimSpace(phone)
	if name == "" || phone == "" {
		return ErrContactRequired
	}
	r.EmergencyContactName = name
	r.EmergencyContactPhone = phone
	return nil
}

func (r *LeaveRequest) SuggestDates(start, end, today time.Time) error {
	if start.Before(today) || end.Before(start) {
		return ErrInvalidDates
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

Tambahkan method ConfirmContact dan perbarui Review/Reject di service application

Definisikan input DTO EmergencyContactInput dan SuggestDatesInput (atau perluas ReviewInput). Implementasikan method ConfirmContact(ctx, actorID, requestID, EmergencyContactInput) untuk mengeksekusi konfirmasi kontak darurat oleh karyawan dengan trace LV-025. Perbarui Review/Reject agar dapat menerima usulan tanggal dari atasan jika diberikan (ada_usulan_tanggal) dan mencatat trace LV-026.

- Method ConfirmContact memvalidasi bahwa hanya pemohon cuti yang dapat mengisi kontak darurat
- Review mencatat usulan tanggal baru dan menyimpan event LV-026 saat ada usulan tanggal dari atasan

```go
type EmergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

type ReviewInput struct {
	Decision domain.Decision `json:"decision"`
	Note     string          `json:"note"`
	SuggestedStartDate *string `json:"suggested_start_date,omitempty"`
	SuggestedEndDate   *string `json:"suggested_end_date,omitempty"`
}

func (s Service) ConfirmContact(ctx context.Context, actorID string, reqID string, in EmergencyContactInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Get(ctx, reqID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actor.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if err := req.ConfirmEmergencyContact(in.Name, in.Phone); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, req, domain.TraceConfirmContact)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP untuk kontak darurat dan sesuaikan handler review

Tambahkan rute 'POST /api/v1/leave-requests/{id}/emergency-contact' ke ServeMux pada Handler.Register. Tambahkan method confirmEmergencyContact pada Handler untuk mem-parse JSON body EmergencyContactInput dan memanggil Service.ConfirmContact. Sesuaikan reject/review handler untuk membaca usulan tanggal jika disertakan dalam request.

- POST /api/v1/leave-requests/{id}/emergency-contact merespons 200 OK dengan data cuti yang telah diperbarui ketika payload valid
- POST /api/v1/leave-requests/{id}/emergency-contact merespons 400 Bad Request jika input data tidak valid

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
	id := r.PathValue("id")
	var in application.EmergencyContactInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.ConfirmContact(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · confirmEmergencyContact

Perbarui client API TypeScript untuk LV-025 dan LV-026

Perbarui interface LeaveRequest dan ReviewInput di frontend/lib/api.ts untuk menyertakan field kontak darurat dan tanggal usulan alternatif. Buat fungsi confirmEmergencyContact(actorId, leaveRequestId, input) untuk memanggil POST /leave-requests/{id}/emergency-contact.

- Fungsi confirmEmergencyContact tersedia dan memanggil path /leave-requests/{requestId}/emergency-contact dengan method POST
- Tipe LeaveRequest dan ReviewInput/RejectLeaveRequestInput memuat field baru

```ts
export interface EmergencyContactInput {
  name: string;
  phone: string;
}

export interface RejectLeaveRequestInput {
  note?: string;
  suggestedStartDate?: string;
  suggestedEndDate?: string;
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

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambahkan input tanggal usulan alternatif pada form penolakan cuti

Perbarui ReviewItem di LeaveReviewPanel agar atasan dapat mengisikan usulan tanggal lain (suggestedStartDate dan suggestedEndDate) ketika menolak permintaan cuti (LV-026). Validasi bahwa tanggal usulan tidak boleh sebelum hari ini dan paling lama 30 hari. Lewatkan nilai tanggal usulan ini ke panggilan fungsi rejectLeaveRequest.

- Form review penolakan menampilkan input opsional tanggal mulai dan selesai usulan.
- Validasi tanggal usulan muncul jika format salah atau tanggal akhir sebelum tanggal mulai.
- Data usulan tanggal dikirim saat atasan menolak pengajuan cuti.

```tsx
const [suggestedStart, setSuggestedStart] = useState("");
const [suggestedEnd, setSuggestedEnd] = useState("");

// di dalam fungsi decide("reject"):
if (decision === "reject" && note.trim() === "") {
  setError("Tuliskan alasan penolakan.");
  return;
}
if (suggestedStart && suggestedEnd && suggestedEnd < suggestedStart) {
  setError("Tanggal usulan selesai tidak boleh sebelum tanggal mulai.");
  return;
}
// panggil reject dengan optional usulan tanggal
await rejectLeaveRequest(actorId, request.id, note, suggestedStart, suggestedEnd);
```

## S9 [ui] CREATE frontend/features/leave/emergency-contact-dialog.tsx · EmergencyContactDialog

Buat komponen konfirmasi kontak darurat setelah cuti disetujui

Buat komponen modal atau dialog untuk user task LV-025 ('Konfirmasi kontak darurat') yang meminta nama dan nomor telepon kontak darurat yang dapat dihubungi selama cuti disetujui.

- Komponen menyediakan input wajib untuk nama dan nomor telepon darurat.
- Form men-trigger callback onConfirm dengan data kontak darurat.
- Komponen dapat ditutup atau dibatalkan dengan aman.

```tsx
import { useState, FormEvent } from "react";

interface EmergencyContactDialogProps {
  requestId: string;
  onConfirm: (name: string, phone: string) => Promise<void>;
  onClose: () => void;
}

export function EmergencyContactDialog({ onConfirm, onClose }: EmergencyContactDialogProps) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setLoading(true);
    try {
      await onConfirm(name, phone);
      onClose();
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-modal="true">
      <form className="leave-card leave-form" onSubmit={handleSubmit}>
        <h3>Konfirmasi Kontak Darurat</h3>
        <label>Nama Kontak<input type="text" required value={name} onChange={e => setName(e.target.value)} /></label>
        <label>Nomor Telepon<input type="tel" required value={phone} onChange={e => setPhone(e.target.value)} /></label>
        <div className="leave-review__actions">
          <button type="submit" className="leave-button" disabled={loading}>Simpan</button>
          <button type="button" className="leave-button leave-button--ghost" onClick={onClose}>Batal</button>
        </div>
      </form>
    </div>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi usulan tanggal alternatif pada daftar permintaan cuti

Perbarui komponen tabel daftar cuti (LV-007) agar menampilkan kolom atau catatan usulan tanggal lain dari atasan jika permintaan cuti ditolak dan memiliki usulan tanggal.

- Tabel permintaan cuti menampilkan tanggal usulan alternatif pada baris permintaan yang ditolak dengan usulan.
- Jika tidak ada usulan tanggal lain, tampilan baris tetap konsisten seperti sebelumnya.

```tsx
/* di dalam render baris tabel LeaveList */
<td className="leave-muted">
  {r.reviewNote || "—"}
  {r.suggestedStartDate && r.suggestedEndDate && (
    <div className="leave-suggested-dates">
      <small>Usulan tanggal: {formatRange(r.suggestedStartDate, r.suggestedEndDate)}</small>
    </div>
  )}
</td>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan style untuk modal kontak darurat dan info usulan tanggal

Tambahkan class CSS untuk overlay modal kontak darurat (.leave-modal-backdrop) serta tipografi untuk informasi usulan tanggal alternatif (.leave-suggested-dates).

- Dialog kontak darurat berada di tengah layar dengan latar semi-transparan.
- Tampilan usulan tanggal terlihat jelas dan selaras dengan tema desain yang ada.

```css
.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 50;
  padding: var(--space);
}

.leave-suggested-dates {
  margin-top: 4px;
  color: var(--color-ink);
  font-weight: 500;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestConfirmEmergencyContactAndSuggestDates

Tambah unit test domain untuk kontak darurat dan usulan tanggal alternatif

Menambahkan pengujian domain untuk fungsi konfirmasi kontak darurat (nama dan nomor telepon tidak boleh kosong) dan validasi usulan tanggal penolakan (tidak boleh sebelum hari ini, maksimal 30 hari inklusif, format valid).

- TestConfirmEmergencyContact memvalidasi bahwa nama dan nomor telepon wajib diisi dan tersimpan pada entitas
- TestRejectWithSuggestedDatesValidation memvalidasi bahwa usulan tanggal tidak boleh sebelum hari ini dan tidak melebihi 30 hari

```go
func TestConfirmEmergencyContact(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	err := req.ConfirmEmergencyContact("Budi Contact", "08123456789")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.EmergencyContactName != "Budi Contact" || req.EmergencyContactPhone != "08123456789" {
		t.Fatalf("emergency contact not set properly: %+v", req)
	}
	if err := req.ConfirmEmergencyContact("", ""); !errors.Is(err, ErrEmergencyContactRequired) {
		t.Fatalf("want ErrEmergencyContactRequired, got %v", err)
	}
}

func TestRejectWithSuggestedDatesValidation(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara", now)
	// Past date rejected
	err := req.SuggestDates(now.AddDate(0, 0, -1), now.AddDate(0, 0, 2), now)
	if !errors.Is(err, ErrSuggestedDateInPast) {
		t.Fatalf("want ErrSuggestedDateInPast, got %v", err)
	}
	// Longer than 30 days rejected
	err = req.SuggestDates(day(1), day(1).AddDate(0, 0, MaxDays), now)
	if !errors.Is(err, ErrTooLong) {
		t.Fatalf("want ErrTooLong, got %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestEmergencyContactAndSuggestDatesService

Tambah service test untuk konfirmasi kontak darurat dan penolakan dengan usulan tanggal

Menambahkan skenario pengujian di service_test.go untuk pemanggilan konfirmasi kontak darurat (LV-025) setelah disetujui, serta skenario penolakan (LV-004) dengan dan tanpa usulan tanggal alternatif (LV-026) beserta pencatatan trace log-nya.

- Skenario konfirmasi kontak darurat berhasil mencatat trace LV-025 pada store log
- Skenario penolakan dengan usulan tanggal mencatat trace LV-004 dan LV-026

```go
func TestConfirmEmergencyContactService(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)
	_, err := svc.Approve(context.Background(), "e-budi", req.ID)
	if err != nil {
		t.Fatalf("approve failed: %v", err)
	}
	err = svc.ConfirmEmergencyContact(context.Background(), "e-rina", req.ID, "Budi Contact", "08123456789")
	if err != nil {
		t.Fatalf("confirm contact failed: %v", err)
	}
	if len(store.Log) < 3 || store.Log[2].Trace != "LV-025" {
		t.Fatalf("want LV-025 trace, got %+v", store.Log)
	}
}

func TestRejectWithAlternativeDatesService(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)
	alt := &SuggestDatesInput{StartDate: "2026-11-20", EndDate: "2026-11-22"}
	_, err := svc.Reject(context.Background(), "e-budi", req.ID, "Tidak bisa", alt)
	if err != nil {
		t.Fatalf("reject failed: %v", err)
	}
	hasTrace026 := false
	for _, l := range store.Log {
		if l.Trace == "LV-026" { hasTrace026 = true }
	}
	if !hasTrace026 {
		t.Fatalf("expected LV-026 trace in store log")
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestEmergencyContactAndRejectWithSuggestionsEndpoints

Tambah HTTP handler test untuk endpoint kontak darurat dan penolakan berusulan

Menambahkan pengujian endpoint HTTP untuk POST /api/v1/leave-requests/{id}/emergency-contact dan memverifikasi payload penolakan dengan field usulan tanggal pada POST /api/v1/leave-requests/{id}/reject.

- POST /api/v1/leave-requests/{id}/emergency-contact mengembalikan status 200 OK saat diisi oleh karyawan
- POST /api/v1/leave-requests/{id}/reject menerima field suggestedStartDate dan suggestedEndDate dan mengembalikan status 200 OK

```go
func TestConfirmEmergencyContactEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	contactPayload := `{"name":"Contact Budi","phone":"08123456789"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", contactPayload)
	if code != http.StatusOK {
		t.Fatalf("emergency contact endpoint failed: %d %v", code, body)
	}
}

func TestRejectWithSuggestedDatesEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	rejectPayload := `{"reason":"Bentrokan","suggestedStartDate":"2026-11-25","suggestedEndDate":"2026-11-27"}`
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", rejectPayload)
	if code != http.StatusOK {
		t.Fatalf("reject endpoint failed: %d %v", code, res)
	}
}
```

## S15 [test] MODIFY frontend/lib/api.test.ts · confirmEmergencyContact

Tambah unit test klien API untuk kontak darurat dan penolakan berusulan

Menambahkan test case pada frontend/lib/api.test.ts untuk fungsi confirmEmergencyContact dan pembaruan rejectLeaveRequest dengan opsi suggestedDates.

- confirmEmergencyContact mengirimkan data kontak dengan header X-Actor-Id
- rejectLeaveRequest menyertakan tanggal usulan jika disediakan

```ts
it("calls confirmEmergencyContact with actor and contact info", async () => {
  const fetchMock = reply(200, { data: { id: "r1", emergencyContactName: "Budi", emergencyContactPhone: "08123" } });
  const res = await confirmEmergencyContact("e-rina", "r1", { name: "Budi", phone: "08123" });
  expect(res.emergencyContactName).toBe("Budi");
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/emergency-contact");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-rina");
});

it("calls rejectLeaveRequest with optional suggested dates", async () => {
  const fetchMock = reply(200, { data: { id: "r1", status: "REJECTED" } });
  await rejectLeaveRequest("e-budi", "r1", "Bentrokan", { startDate: "2026-11-20", endDate: "2026-11-22" });
  const [, init] = fetchMock.mock.calls[0];
  const body = JSON.parse(init.body as string);
  expect(body.suggestedStartDate).toBe("2026-11-20");
});
```

## S16 [test] CREATE frontend/features/leave/emergency-contact-dialog.test.tsx · EmergencyContactDialog

Buat unit test komponen UI EmergencyContactDialog

Menambahkan pengujian untuk form/dialog konfirmasi kontak darurat (LV-025) guna memvalidasi input nama dan nomor telepon darurat sebelum pengiriman.

- Dialog me-render input nama dan nomor telepon kontak darurat
- Tombol simpan memanggil API confirmEmergencyContact dengan parameter yang sesuai

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactDialog } from "./emergency-contact-dialog";

afterEach(() => vi.restoreAllMocks());

describe("EmergencyContactDialog", () => {
  it("validates and submits emergency contact details", async () => {
    const spy = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue({ id: "r1" } as any);
    const onDone = vi.fn();
    render(<EmergencyContactDialog requestId="r1" actorId="e-rina" onDone={onDone} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Nama Kontak"), "Budi Contact");
    await user.type(screen.getByLabelText("Nomor Telepon"), "08123456789");
    await user.click(screen.getByRole("button", { name: "Simpan" }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { name: "Budi Contact", phone: "08123456789" });
    expect(onDone).toHaveBeenCalled();
  });
});
```

## Risiko

- Pada BPMN, LV-025 (Konfirmasi kontak darurat) berjalan paralel dengan LV-003 setelah persetujuan manajer. Perlu dipastikan apakah kontak darurat diisi oleh karyawan setelah disetujui atau diajukan sejak awal, serta status transisi apa yang berlaku jika kontak darurat belum dikonfirmasi.
- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum permohonan cuti dapat dianggap selesai atau dilihat keputusannya di LV-007?
- Apakah usulan tanggal lain (LV-026) secara otomatis membuat draf pengajuan baru bagi karyawan atau hanya berupa saran catatan tanggal di dalam respons penolakan?
- Apakah konfirmasi kontak darurat (LV-025) wajib diisi oleh karyawan sebelum permintaan cuti yang disetujui dianggap selesai, atau pengajuan tetap dianggap selesai jika dialog diabaikan?
- Apakah usulan tanggal lain (LV-026) memungkinkan karyawan langsung membuat pengajuan ulang secara otomatis dari tanggal yang diusulkan atau hanya sebagai catatan informatif?
- Apakah konfirmasi kontak darurat (LV-025) memblokir penyelesaian akhir proses (GW-LV-SETUJU-JOIN) sampai karyawan mengisi form, atau apakah ada tenggat waktu otomatis jika karyawan tidak mengisinya?
- Apakah karyawan harus menerima atau menolak usulan tanggal alternatif (LV-026) dari atasan dalam alur terpisah, atau usulan tersebut murni catatan rekomendasi di halaman penolakan?
