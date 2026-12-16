# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_emergency_contact_and_proposed_dates.up.sql

Buat migrasi untuk kontak darurat dan tanggal usulan pengganti

Tambahkan kolom `emergency_contact_name`, `emergency_contact_phone`, `proposed_start_date`, dan `proposed_end_date` ke tabel `leave_requests`. Tambahkan constraint pengecekan pada tanggal usulan bahwa proposed_end_date >= proposed_start_date.

- Migrasi 000003_emergency_contact_and_proposed_dates.up.sql berhasil dieksekusi tanpa error.
- Kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date tersedia di tabel leave_requests.
- Constraint check_proposed_dates memastikan kedua kolom tanggal usulan sama-sama diisi atau bernilai NULL dan proposed_end_date >= proposed_start_date.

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

Buat rollback skrip migrasi 000003

Menghapus kolom dan constraint yang ditambahkan pada migrasi 000003.

- Rollback migrasi 000003 berjalan sukses dan menghapus kolom serta constraint terkait.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_proposed_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS proposed_end_date;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui select query dan store adapter untuk mendukung kontak darurat dan usulan tanggal

Perbarui query SELECT konstanta `selectRequest` dan tambahkan method atau query update pada store untuk menyimpan konfirmasi kontak darurat (LV-025) serta usulan tanggal saat penolakan (LV-026).

- selectRequest memuat kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date.
- Store menyediakan fungsi untuk memperbarui kontak darurat cuti berdasarkan ID permintaan.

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

Tambah konstanta trace, error, dan field domain untuk kontak darurat dan usulan tanggal alternatif

Tambahkan konstanta trace TraceConfirmEmergency = "LV-025" dan TraceProposeAlternative = "LV-026". Definisikan error domain ErrContactRequired, ErrInvalidProposedDates, serta field EmergencyContactName, EmergencyContactPhone, ProposedStartDate, ProposedEndDate pada struct LeaveRequest. Buat method validasi domain untuk konfirmasi kontak darurat dan pengusulan tanggal lain (tidak boleh sebelum hari ini dan maksimal 30 hari).

- Konstanta trace TraceConfirmEmergency dan TraceProposeAlternative terdefinisi.
- Method validasi mengembalikan ErrContactRequired jika nama atau nomor telepon darurat kosong.
- Validasi tanggal usulan menolak tanggal sebelum hari ini atau durasi melebihi MaxDays (30 hari).

```go
const (
	TraceConfirmEmergency   = "LV-025"
	TraceProposeAlternative = "LV-026"
)

var (
	ErrContactRequired      = errors.New("emergency contact name and phone are required")
	ErrInvalidProposedDates = errors.New("proposed dates cannot be in the past or exceed max days")
)

func (r *LeaveRequest) ConfirmEmergencyContact(name, phone string) error {
	name, phone = strings.TrimSpace(name), strings.TrimSpace(phone)
	if name == "" || phone == "" {
		return ErrContactRequired
	}
	r.EmergencyContactName = name
	r.EmergencyContactPhone = phone
	return nil
}

func ValidateProposedDates(start, end, today time.Time) error {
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

Tambah use case ConfirmEmergencyContact dan ProposeAlternative pada application Service

Definisikan DTO ConfirmEmergencyInput dan ProposeAlternativeInput. Tambahkan method ConfirmEmergencyContact (LV-025) dan ProposeAlternative (LV-026) pada Service yang memvalidasi otorisasi peran, status pengajuan, serta menyimpan event trace terkait.

- Service memiliki method ConfirmEmergency yang menyimpan TraceConfirmEmergency.
- Service memiliki method ProposeAlternative yang memvalidasi format dan batasan tanggal usulan lalu mencatat TraceProposeAlternative.

```go
type ConfirmEmergencyInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

type ProposeAlternativeInput struct {
	StartDate string `json:"startDate"`
	EndDate   string `json:"endDate"`
}

func (s Service) ConfirmEmergency(ctx context.Context, actorID, requestID string, in ConfirmEmergencyInput) error {
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return err
	}
	if err := req.ConfirmEmergencyContact(in.Name, in.Phone); err != nil {
		return err
	}
	return s.Store.Update(ctx, req, domain.TraceConfirmEmergency)
}

func (s Service) ProposeAlternative(ctx context.Context, actorID, requestID string, in ProposeAlternativeInput) error {
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil {
		return ErrBadDate
	}
	today := s.Now().Truncate(24 * time.Hour)
	if err := domain.ValidateProposedDates(start, end, today); err != nil {
		return err
	}
	return s.Store.UpdateAlternativeDates(ctx, requestID, start, end, domain.TraceProposeAlternative)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP untuk konfirmasi kontak darurat dan usulan tanggal alternatif

Tambahkan route 'POST /api/v1/leave-requests/{id}/emergency-contact' dan 'POST /api/v1/leave-requests/{id}/propose-dates' di Register(), beserta method handler confirmEmergency dan proposeAlternative.

- Route POST /api/v1/leave-requests/{id}/emergency-contact menerima payload nama dan telepon serta mengembalikan status 200.
- Route POST /api/v1/leave-requests/{id}/propose-dates menerima tanggal alternatif dan memanggil service terkait.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergency) // LV-025
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/propose-dates", h.proposeAlternative)    // LV-026
}

func (h Handler) confirmEmergency(w http.ResponseWriter, r *http.Request) {
	var in application.ConfirmEmergencyInput
	if !decode(w, r, &in) {
		return
	}
	err := h.Service.ConfirmEmergency(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}

func (h Handler) proposeAlternative(w http.ResponseWriter, r *http.Request) {
	var in application.ProposeAlternativeInput
	if !decode(w, r, &in) {
		return
	}
	err := h.Service.ProposeAlternative(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · confirmEmergencyContact

Tambah fungsi client API frontend untuk konfirmasi kontak darurat dan usulan tanggal

Definisikan tipe input EmergencyContactInput dan ProposeAlternativeInput, serta ekspor fungsi confirmEmergencyContact dan proposeAlternativeDates yang memanggil endpoint API backend baru.

- Fungsi confirmEmergencyContact memanggil POST /leave-requests/${id}/emergency-contact dengan payload kontak.
- Fungsi proposeAlternativeDates memanggil POST /leave-requests/${id}/propose-dates dengan payload tanggal.

```ts
export interface EmergencyContactInput {
  name: string;
  phone: string;
}

export interface ProposeAlternativeInput {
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
export function proposeAlternativeDates(actorId: string, id: string, input: ProposeAlternativeInput): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/propose-dates`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] CREATE frontend/features/leave/leave-emergency-contact-modal.tsx · LeaveEmergencyContactModal

Buat komponen modal konfirmasi kontak darurat (LV-025)

Menambahkan komponen form modal untuk Karyawan mengonfirmasi nama dan nomor telepon kontak darurat selama masa cuti yang disetujui.

- Form konfirmasi kontak darurat menampilkan input nama dan nomor telepon berstatus required.
- Submit form memanggil handler konfirmasi dan menutup form setelah berhasil.

```tsx
interface Props {
  requestId: string;
  actorId: string;
  onConfirmed: () => void;
}

export function LeaveEmergencyContactModal({ requestId, actorId, onConfirmed }: Props) {
  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await confirmEmergencyContact(actorId, requestId, { name, phone });
      onConfirmed();
    } catch (err) {
      setError('Gagal menyimpan kontak darurat.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="leave-modal">
      <form onSubmit={handleSubmit} className="leave-card leave-form">
        <h3>Konfirmasi Kontak Darurat</h3>
        <label>Nama Kontak<input required value={name} onChange={e => setName(e.target.value)} /></label>
        <label>Nomor Telepon<input type="tel" required value={phone} onChange={e => setPhone(e.target.value)} /></label>
        {error && <p className="leave-error">{error}</p>}
        <button type="submit" disabled={busy} className="leave-button">Simpan Kontak</button>
      </form>
    </div>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui panel review atasan untuk opsi usulan tanggal lain (LV-026)

Menambahkan opsi tanggal usulan alternatif pada form penolakan di ReviewItem dengan validasi tanggal tidak boleh sebelum hari ini dan rentang maksimal 30 hari.

- Checkbox 'Usulkan tanggal lain' menampilkan input tanggal mulai dan selesai usulan.
- Validasi menolak tanggal sebelum hari ini dan durasi lebih dari 30 hari.

```tsx
const [suggestAltDate, setSuggestAltDate] = useState(false);
const [suggestedStart, setSuggestedStart] = useState('');
const [suggestedEnd, setSuggestedEnd] = useState('');

function validateSuggestedDates(start: string, end: string): string | null {
  const today = new Date().toISOString().slice(0, 10);
  if (start < today) return 'Tanggal usulan tidak boleh sebelum hari ini.';
  if (end < start) return 'Tanggal selesai usulan tidak boleh sebelum tanggal mulai.';
  const diffDays = Math.round((new Date(end).getTime() - new Date(start).getTime()) / 86400000) + 1;
  if (diffDays > 30) return 'Durasi usulan maksimal 30 hari.';
  return null;
}

// Pada JSX penolakan:
<label className="leave-checkbox">
  <input type="checkbox" checked={suggestAltDate} onChange={e => setSuggestAltDate(e.target.checked)} />
  Usulkan tanggal lain
</label>
{suggestAltDate && (
  <div className="leave-form__dates">
    <label>Mulai Usulan<input type="date" value={suggestedStart} onChange={e => setSuggestedStart(e.target.value)} /></label>
    <label>Selesai Usulan<input type="date" value={suggestedEnd} onChange={e => setSuggestedEnd(e.target.value)} /></label>
  </div>
)}
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya modal dan form usulan tanggal

Menambahkan class CSS untuk overlay modal kontak darurat (`.leave-modal`) dan styling input checkbox untuk usul tanggal.

- Modal kontak darurat tampil terpusat dengan latar belakang overlay.
- Label checkbox 'Usulkan tanggal lain' sejajar secara vertikal dengan input kotaknya.

```css
.leave-modal {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space);
  z-index: 100;
}

.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestEmergencyContactAndSuggestAlternativeDates

Tambah unit test domain untuk kontak darurat dan usulan tanggal alternatif

Menambahkan pengujian validasi kontak darurat (nama dan nomor telepon) serta validasi usulan tanggal lain (tidak boleh sebelum hari ini dan maksimal 30 hari inklusif) sesuai aturan tugas LV-025 dan LV-026.

- TestConfirmEmergencyContact memvalidasi nama dan nomor telepon kontak darurat tidak boleh kosong.
- TestSuggestDatesValidation memastikan tanggal usulan alternatif tidak sebelum hari ini dan tidak melebihi 30 hari.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	if err := req.ConfirmEmergencyContact("", "081234"); !errors.Is(err, ErrEmergencyContactRequired) {
		t.Fatalf("want ErrEmergencyContactRequired, got %v", err)
	}
	if err := req.ConfirmEmergencyContact("Budi", "0812345678"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}

func TestSuggestDatesValidation(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	if err := req.SuggestDates(day(-1), day(5), now); !errors.Is(err, ErrInvalidDates) {
		t.Fatalf("want ErrInvalidDates for past date, got %v", err)
	}
	if err := req.SuggestDates(day(1), day(32), now); !errors.Is(err, ErrTooLong) {
		t.Fatalf("want ErrTooLong for >30 days, got %v", err)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestConfirmEmergencyContactAndSuggestDatesService

Tambah unit test usecase service untuk alur kontak darurat dan usulan tanggal lain

Menambahkan test case pada application service untuk pengisian kontak darurat (LV-025) dan pengusulan tanggal alternatif oleh atasan saat penolakan (LV-026 / GW-LV-TOLAK-SPLIT).

- Konfirmasi kontak darurat berhasil dan menyimpan log dengan trace LV-025.
- Penolakan dengan usulan tanggal lain berhasil tervalidasi dan tercatat dalam store.

```go
func TestConfirmEmergencyContactStoresLog(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)
	err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", req.ID, EmergencyContactInput{Name: "Budi", Phone: "081234"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != "LV-025" {
		t.Fatalf("want trace LV-025, got %s", store.Log[len(store.Log)-1].Trace)
	}
}

func TestRejectWithAlternativeDates(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)
	err := svc.Reject(context.Background(), "e-budi", req.ID, RejectInput{
		Reason: "Jadwal bentrok",
		SuggestStart: "2026-11-20",
		SuggestEnd:   "2026-11-22",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestEmergencyContactAndRejectWithSuggestedDatesEndpoints

Tambah endpoint HTTP integration test untuk LV-025 dan LV-026

Menguji request HTTP POST untuk konfirmasi kontak darurat (/api/v1/leave-requests/:id/emergency-contact) serta penolakan atasan dengan opsi usulan tanggal alternatif.

- Endpoint konfirmasi kontak darurat merespons HTTP 200 dengan payload valid.
- Endpoint penolakan dengan usulan tanggal mengembalikan HTTP 200 dan mencatat tanggal alternatif.

```go
func TestConfirmEmergencyContactEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	bodyJSON := `{"name":"Dewi","phone":"08123456789"}`
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", bodyJSON)
	if code != http.StatusOK {
		t.Fatalf("expected 200, got %d", code)
	}

	rejectJSON := `{"reason":"Kurang personil","suggestStartDate":"2026-11-24","suggestEndDate":"2026-11-26"}`
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", rejectJSON)
	if code != http.StatusOK {
		t.Fatalf("expected 200, got %d", code)
	}
}
```

## S14 [test] CREATE frontend/features/leave/emergency-contact-form.test.tsx

Tambah unit test frontend untuk form kontak darurat (LV-025)

Menulis unit test React Testing Library untuk form input kontak darurat karyawan meliputi validasi field nama, nomor telepon, dan pemanggilan API yang sesuai.

- Form kontak darurat memvalidasi input nama dan nomor telepon.
- Fungsi API confirmEmergencyContact dipanggil dengan payload yang benar saat tombol simpan diklik.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactForm } from "./emergency-contact-form";

describe("EmergencyContactForm", () => {
  it("submits name and phone number", async () => {
    const spy = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue({} as any);
    const onConfirmed = vi.fn();
    render(<EmergencyContactForm requestId="r1" actorId="e-rina" onConfirmed={onConfirmed} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Nama Kontak Darurat"), "Dewi");
    await user.type(screen.getByLabelText("Nomor Telepon"), "08123456789");
    await user.click(screen.getByRole("button", { name: "Simpan Kontak" }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { name: "Dewi", phone: "08123456789" });
    expect(onConfirmed).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah konfirmasi kontak darurat (LV-025) wajib diisi sebelum status menjadi APPROVED atau berjalan paralel asinkron dan boleh kosong?
- Apakah usulan tanggal pada LV-026 wajib mengubah status khusus (misal: REJECTED_WITH_PROPOSAL) atau tetap REJECTED dengan kolom usulan tanggal terisi?
- BPMN tidak menspesifikasikan apakah konfirmasi kontak darurat (LV-025) wajib diisi sebelum status cuti resmi menjadi APPROVED atau apakah dapat diisi kapan saja setelah persetujuan manajer.
- BPMN tidak menjelaskan apakah usulan tanggal lain (LV-026) pada penolakan cuti akan secara otomatis membuat pengajuan cuti baru (SUBMITTED) atau hanya disimpan sebagai catatan/metadata pada pengajuan yang ditolak.
- Apakah tanggal usulan lain wajib diisi oleh atasan bila checkbox usulan dicentang, atau boleh dikosongkan jika atasan berubah pikiran?
- Bagaimana format penyimpanan nomor telepon kontak darurat jika terdapat awalan internasional (+62) vs lokal (08)?
- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum pengajuan cuti resmi berstatus APPROVED pada join gateway GW-LV-SETUJU-JOIN?
- Apakah karyawan dapat menerima atau menolak usulan tanggal alternatif (LV-026) secara langsung dalam sistem atau pengajuan baru harus dibuat kembali?
