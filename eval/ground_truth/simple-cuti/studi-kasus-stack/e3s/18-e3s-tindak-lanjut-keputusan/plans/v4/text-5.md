# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_emergency_contact_and_proposed_dates.up.sql

Tambah kolom kontak darurat dan tanggal usulan pada leave_requests

Buat file migrasi SQL up baru untuk menambahkan kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date ke tabel leave_requests, beserta batasan validasi rentang tanggal usulan.

- Migrasi 000003_add_emergency_contact_and_proposed_dates.up.sql berhasil dijalankan pada PostgreSQL.
- Kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date terbentuk pada tabel leave_requests.
- Constraint check_proposed_dates menolak data ketika proposed_end_date < proposed_start_date atau salah satu tanggal usulan null sementara yang lain diisi.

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

Buat migrasi rollback untuk kolom kontak darurat dan tanggal usulan

Buat file migrasi SQL down baru untuk menghapus kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date beserta batasan check_proposed_dates.

- Migrasi down berhasil dieksekusi tanpa error.
- Kolom dan constraint yang baru ditambahkan dihapus dengan bersih dari skema database.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_proposed_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS proposed_end_date;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL dan fungsi Store untuk kontak darurat dan usulan tanggal

Perbarui konstanta selectRequest serta fungsi Scan dan SaveDecision (atau buat method pembaruan kontak darurat) agar membaca dan menulis kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date.

- selectRequest menyertakan field kontak darurat dan usulan tanggal.
- SaveDecision memperbarui proposed_start_date dan proposed_end_date saat manajer memberikan penolakan dengan usulan tanggal.
- SaveEmergencyContact berhasil memperbarui kontak darurat pada database.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone, r.proposed_start_date, r.proposed_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// Pada SaveDecision:
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    proposed_start_date = $6, proposed_end_date = $7
WHERE id::text = $1 AND status = 'SUBMITTED'

// Method baru untuk konfirmasi kontak darurat (LV-025):
func (s Store) SaveEmergencyContact(ctx context.Context, id, name, phone string) error {
	_, err := s.Pool.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1`,
		id, name, phone)
	return err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Tambahkan konstanta trace, error validasi, dan fungsi validasi untuk kontak darurat serta usulan tanggal penolakan

Menambahkan trace konstan untuk LV-025 ('LV-025') dan LV-026 ('LV-026'). Menambahkan field pada LeaveRequest (EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, SuggestedEndDate). Menambahkan error baru (ErrEmergencyContactRequired, ErrSuggestedDatesInvalid, ErrSuggestedDatesInPast, ErrSuggestedDatesTooLong). Membuat fungsi domain untuk memvalidasi kontak darurat (LV-025) serta validasi usulan tanggal baru saat penolakan (LV-026: tidak boleh sebelum hari ini dan paling lama 30 hari).

- Fungsi ValidateEmergencyContact menolak nama atau nomor telepon kosong dengan ErrEmergencyContactRequired.
- Fungsi ValidateSuggestedDates menolak tanggal mulai sebelum hari ini dengan ErrSuggestedDatesInPast.
- Fungsi ValidateSuggestedDates menolak durasi lebih dari 30 hari atau rentang tanggal terbalik.

```go
const (
	TraceConfirmEmergencyContact = "LV-025"
	TraceSuggestAlternativeDates = "LV-026"
)

var (
	ErrEmergencyContactRequired = errors.New("nama dan nomor kontak darurat wajib diisi")
	ErrSuggestedDatesInPast     = errors.New("tanggal usulan tidak boleh sebelum hari ini")
	ErrSuggestedDatesInvalid    = errors.New("tanggal akhir usulan tidak boleh sebelum tanggal mulai usulan")
	ErrSuggestedDatesTooLong    = errors.New("rentang usulan tanggal tidak boleh melebihi 30 hari")
)

func ValidateEmergencyContact(name, phone string) error {
	if strings.TrimSpace(name) == "" || strings.TrimSpace(phone) == "" {
		return ErrEmergencyContactRequired
	}
	return nil
}

func ValidateSuggestedDates(start, end, today time.Time) error {
	if start.Before(today) {
		return ErrSuggestedDatesInPast
	}
	if end.Before(start) {
		return ErrSuggestedDatesInvalid
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return ErrSuggestedDatesTooLong
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui Application Service untuk menangani konfirmasi kontak darurat dan usulan tanggal penolakan

Menambahkan DTO ConfirmEmergencyContactInput dan RejectInput (dengan usulan tanggal opsional). Tambahkan method ConfirmEmergencyContact untuk task LV-025 yang memvalidasi bahwa pengaju adalah pemilik cuti berstatus APPROVED dan menyimpan kontak darurat. Perbarui method Review/Reject untuk menerima usulan tanggal opsional (LV-026), memvalidasinya dengan domain.ValidateSuggestedDates, dan menyimpannya bersamaan dengan penolakan cuti.

- ConfirmEmergencyContact memvalidasi data kontak darurat sebelum memperbarui request.
- Reject dapat menerima tanggal usulan alternatif (LV-026) jika dikirimkan oleh atasan dan memvalidasi tanggal tersebut.

```go
type ConfirmEmergencyContactInput struct {
	ContactName  string `json:"contact_name"`
	ContactPhone string `json:"contact_phone"`
}

type RejectInput struct {
	Note               string  `json:"note"`
	SuggestedStartDate *string `json:"suggested_start_date"`
	SuggestedEndDate   *string `json:"suggested_end_date"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, requestID string, in ConfirmEmergencyContactInput) error {
	if err := domain.ValidateEmergencyContact(in.ContactName, in.ContactPhone); err != nil {
		return err
	}
	// Simpan kontak darurat dan rekam trace domain.TraceConfirmEmergencyContact
	return nil
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambahkan endpoint HTTP untuk konfirmasi kontak darurat dan perbarui penanganan penolakan

Daftarkan route 'POST /api/v1/leave-requests/{id}/emergency-contact' ke handler baru emergencyContact untuk LV-025. Perbarui handler reject pada route 'POST /api/v1/leave-requests/{id}/reject' agar membaca RejectInput yang dapat memuat tanggal usulan alternatif jika tersedia.

- Endpoint POST /api/v1/leave-requests/{id}/emergency-contact merespons 200 OK saat kontak darurat berhasil divalidasi dan disimpan.
- Endpoint POST /api/v1/leave-requests/{id}/reject menerima usulan tanggal jika disertakan.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)               // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve) // LV-002 -> LV-003
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)   // LV-002 -> LV-004 & LV-026
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.emergencyContact) // LV-025
}

func (h Handler) emergencyContact(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.ConfirmEmergencyContactInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · confirmEmergencyContact

Tambahkan method API client untuk konfirmasi kontak darurat dan perbarui rejectLeaveRequest

Menambahkan fungsi client confirmEmergencyContact untuk memanggil endpoint LV-025 POST /leave-requests/{id}/emergency-contact serta memperbarui tipe RejectInput untuk mendukung opsional suggestedStartDate dan suggestedEndDate pada fungsi rejectLeaveRequest (LV-026).

- Fungsi confirmEmergencyContact berhasil mengirim payload POST ke /leave-requests/{id}/emergency-contact dengan header aktor.
- Tipe RejectLeaveRequestInput mendukung properti tanggal usulan alternatif.

```ts
export interface EmergencyContactInput {
  contact_name: string;
  contact_phone: string;
}

export interface RejectLeaveRequestInput {
  note?: string;
  suggested_start_date?: string;
  suggested_end_date?: string;
}

/** LV-025 Konfirmasi kontak darurat */
export function confirmEmergencyContact(actorId: string, id: string, input: EmergencyContactInput): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-request-form.tsx · LeaveRequestForm

Tambah validasi durasi dan input kontak darurat pada form cuti

Perbarui form pengajuan cuti untuk mendukung batasan 30 hari dan input informasi kontak darurat (nama dan telepon) sesuai tugas LV-025 dan catatan proses NOTE-LV-001/NOTE-LV-025.

- Pengguna tidak dapat mengirim pengajuan cuti melebihi 30 hari.
- Input nama dan telepon kontak darurat wajib diisi sebelum form dikirimkan.

```tsx
const [emergencyName, setEmergencyName] = useState("");
const [emergencyPhone, setEmergencyPhone] = useState("");

const days = Math.round((new Date(endDate).getTime() - new Date(startDate).getTime()) / (1000 * 60 * 60 * 24)) + 1;
if (days > 30) {
  setError("Durasi cuti paling lama 30 hari.");
  return;
}

// JSX addition inside form:
<div className="leave-form__dates">
  <label>
    Nama Kontak Darurat
    <input type="text" required value={emergencyName} onChange={(e) => setEmergencyName(e.target.value)} />
  </label>
  <label>
    No. Telepon Darurat
    <input type="tel" required value={emergencyPhone} onChange={(e) => setEmergencyPhone(e.target.value)} />
  </label>
</div>
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambah form usulan tanggal alternatif pada panel peninjauan atasan

Perbarui komponen ReviewItem agar atasan dapat mengusulkan rentang tanggal lain (LV-026) ketika menolak pengajuan, dengan validasi tanggal usulan tidak boleh sebelum hari ini dan maksimal 30 hari.

- Atasan dapat mengisi tanggal usulan mulai dan selesai saat meninjau penolakan.
- Pesan error tampil jika tanggal usulan mulai sebelum hari ini atau melebihi batas 30 hari.

```tsx
const [suggestStartDate, setSuggestStartDate] = useState("");
const [suggestEndDate, setSuggestEndDate] = useState("");

if (decision === "reject" && suggestStartDate && suggestEndDate) {
  const today = new Date().toISOString().slice(0, 10);
  if (suggestStartDate < today) {
    setError("Tanggal usulan tidak boleh sebelum hari ini.");
    return;
  }
  if (suggestEndDate < suggestStartDate) {
    setError("Tanggal akhir usulan tidak boleh sebelum tanggal mulai usulan.");
    return;
  }
}

// JSX addition before reject action button:
<div className="leave-form__dates leave-review__dates">
  <label>Usulan Mulai (opsional)
    <input type="date" value={suggestStartDate} onChange={(e) => setSuggestStartDate(e.target.value)} />
  </label>
  <label>Usulan Selesai (opsional)
    <input type="date" value={suggestEndDate} onChange={(e) => setSuggestEndDate(e.target.value)} />
  </label>
</div>
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi usulan tanggal alternatif pada daftar cuti

Perbarui tabel LeaveList untuk menampilkan usulan tanggal dari atasan (bila tersedia) pada pengajuan yang ditolak.

- Kolom tabel menampilkan rentang tanggal alternatif yang diusulkan jika ada pada permintaan cuti.

```tsx
<th scope="col">Catatan / Usulan</th>

// inside table row:
<td className="leave-muted">
  <div>{r.reviewNote || "—"}</div>
  {r.suggestedStartDate && r.suggestedEndDate && (
    <div className="leave-review__suggested">Usulan: {formatRange(r.suggestedStartDate, r.suggestedEndDate)}</div>
  )}
</td>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan styling untuk usulan tanggal dan kontak darurat

Menambahkan kelas CSS bantuan untuk tata letak input tanggal usulan pada panel review dan badge/teks usulan tanggal pada daftar cuti.

- Layout grid tanggal usulan di review panel tersusun rapi sejalan dengan field formulir lainnya.
- Label usulan tanggal pada tabel cuti memiliki ukuran font dan warna yang konsisten dengan desain sistem.

```css
.leave-review__dates {
  margin-top: 8px;
  margin-bottom: 8px;
}

.leave-review__suggested {
  margin-top: 4px;
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestConfirmEmergencyContactAndProposeDates

Tambah unit test domain untuk kontak darurat dan usulan tanggal penolakan

Tambahkan skenario pengujian pada domain leave_request_test.go untuk memvalidasi fungsi konfirmasi kontak darurat (LV-025: nama dan nomor telepon wajib diisi) dan validasi usulan tanggal baru saat penolakan (LV-026: tanggal tidak boleh sebelum hari ini dan maksimal 30 hari).

- `go test ./backend/internal/leave/domain/...` berjalan sukses menguji validasi kontak darurat kosong dan usulan tanggal tidak valid.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Cuti", now)
	req.Status = StatusApproved
	err := req.ConfirmEmergencyContact("Budi Darurat", "08123456789")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.EmergencyContactName != "Budi Darurat" || req.EmergencyContactPhone != "08123456789" {
		t.Fatalf("unexpected emergency contact: %+v", req)
	}
}

func TestRejectWithProposedDatesValidation(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Cuti", now)
	err := req.Reject(budi, "Alasan", &domain.ProposedDates{StartDate: now.AddDate(0, 0, -1), EndDate: day(20)}, now)
	if !errors.Is(err, ErrProposedDateBeforeToday) {
		t.Fatalf("want ErrProposedDateBeforeToday, got %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestServiceEmergencyContactAndProposal

Tambah pengujian service untuk kontak darurat dan usulan tanggal penolakan

Perbarui dan tambahkan skenario pengujian pada service_test.go untuk pemanggilan konfirmasi kontak darurat (LV-025) serta penolakan cuti dengan menyertakan atau tanpa usulan tanggal lain (LV-004 & LV-026) beserta pencatatan trace log yang sesuai.

- `go test ./backend/internal/leave/application/...` berjalan sukses memverifikasi flow service kontak darurat dan penolakan berusulan tanggal.

```go
func TestConfirmEmergencyContactTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, _ := svc.Submit(context.Background(), "e-rina", input)
	_ = svc.Approve(context.Background(), "e-budi", got.ID)

	err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", got.ID, EmergencyContactInput{
		Name: "Keluarga", Phone: "0812345678",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != "LV-025" {
		t.Fatalf("want trace LV-025, got %s", store.Log[len(store.Log)-1].Trace)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestEmergencyContactAndRejectProposalEndpoints

Tambah pengujian endpoint HTTP untuk konfirmasi kontak darurat dan penolakan cuti

Tambahkan pengujian integrasi HTTP handler untuk route konfirmasi kontak darurat (POST /api/v1/leave-requests/{id}/emergency-contact) dan penolakan dengan payload usulan tanggal baru.

- `go test ./backend/internal/leave/adapter/http/...` lulus pengujian status 200 OK untuk konfirmasi kontak darurat.

```go
func TestConfirmEmergencyContactEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	_ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	payload := `{"name":"Keluarga","phone":"0812345678"}`
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", payload)
	if code != http.StatusOK {
		t.Fatalf("emergency-contact: %d %v", code, res)
	}
}
```

## S15 [test] CREATE frontend/features/leave/emergency-contact-form.test.tsx

Buat unit test komponen formulir kontak darurat

Buat pengujian komponen EmergencyContactForm untuk memastikan validasi input nama dan nomor telepon darurat, serta pemanggilan API konfirmasi saat disubmit.

- `pnpm test frontend/features/leave/emergency-contact-form.test.tsx` lulus pengujian rendering dan pemanggilan API.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactForm } from "./emergency-contact-form";

describe("EmergencyContactForm", () => {
  it("submits name and phone to emergency contact API", async () => {
    const spy = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue({} as api.LeaveRequest);
    const onDone = vi.fn();
    render(<EmergencyContactForm actorId="e-rina" requestId="r1" onSubmitted={onDone} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Nama Kontak Darurat"), "Budi Utomo");
    await user.type(screen.getByLabelText("Nomor Telepon"), "08123456789");
    await user.click(screen.getByRole("button", { name: "Simpan Kontak Darurat" }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { name: "Budi Utomo", phone: "08123456789" });
    expect(onDone).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah konfirmasi kontak darurat (LV-025) wajib diisi sebelum status permohonan berpindah menjadi selesai, atau apakah proses dapat diselesaikan secara asinkron tanpa mengubah status utama?
- Apakah tanggal usulan lain (LV-026) diperbolehkan kosong jika atasan menolak tanpa memberikan usulan tanggal?
- BPMN tidak menjelaskan apakah konfirmasi kontak darurat (LV-025) wajib diisi sebelum status cuti dianggap final atau proses selesai ke LV-007, mengingat adanya parallel gateway join GW-LV-SETUJU-JOIN.
- BPMN tidak menjelaskan batas waktu atau status cuti jika atasan mengusulkan tanggal lain (LV-026), apakah karyawan harus merespons usulan tanggal tersebut atau langsung selesai di LV-007.
- BPMN tidak menjelaskan apakah konfirmasi kontak darurat (LV-025) harus berupa langkah terpisah setelah persetujuan manajer atau dapat dikumpulkan di awal pada form pengajuan cuti; implementasi UI mengasumsikan input kontak dimasukkan pada pengajuan awal.
- BPMN tidak memuat aturan apakah karyawan harus memberikan respons formal terhadap usulan tanggal baru (LV-026) atau cukup melihatnya pada daftar keputusan.
- Apakah konfirmasi kontak darurat (LV-025) bersifat memblokir (mandatory) sebelum proses dianggap selesai sepenuhnya ke GW-LV-SETUJU-JOIN, atau pengajuan tetap berstatus APPROVED walau belum mengisi?
- Apakah usulan tanggal pada LV-026 hanya bersifat catatan/rekomendasi dalam penolakan, atau secara otomatis membuat draf/pengajuan cuti baru?
