# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_emergency_contact_and_proposed_dates.up.sql

Buat migrasi skema untuk kontak darurat dan usulan tanggal alternatif

Menambahkan kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date ke tabel leave_requests, beserta constraint validasi tanggal usulan.

- Migrasi 000003_emergency_contact_and_proposed_dates.up.sql berhasil dijalankan tanpa error
- Kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date tersedia di tabel leave_requests
- Constraint check_proposed_dates menolak rentang tanggal usulan yang tidak valid (>30 hari atau end < start)

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT NOT NULL DEFAULT '',
    ADD COLUMN emergency_contact_phone TEXT NOT NULL DEFAULT '',
    ADD COLUMN proposed_start_date DATE,
    ADD COLUMN proposed_end_date DATE,
    ADD CONSTRAINT check_proposed_dates CHECK (
        (proposed_start_date IS NULL AND proposed_end_date IS NULL) OR
        (proposed_start_date IS NOT NULL AND proposed_end_date IS NOT NULL AND
         proposed_end_date >= proposed_start_date AND
         (proposed_end_date - proposed_start_date + 1) BETWEEN 1 AND 30)
    );
```

## S2 [db] CREATE backend/migrations/000003_emergency_contact_and_proposed_dates.down.sql

Buat skrip rollback migrasi untuk kontak darurat dan usulan tanggal alternatif

Menghapus constraint check_proposed_dates dan kolom yang ditambahkan pada migrasi up.

- Migrasi 000003_emergency_contact_and_proposed_dates.down.sql berhasil di-rollback dan mengembalikan skema leave_requests ke kondisi sebelumnya

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_proposed_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS proposed_end_date;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui query dan pemindaian data leave_requests di adapter postgres

Memperbarui query konstanta selectRequest, fungsi scan, SaveDecision, dan menambahkan metode untuk memperbarui kontak darurat (LV-025) serta menyimpan usulan tanggal penolakan (LV-026).

- Fungsi query di Store membaca kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date
- UpdateEmergencyContact berhasil memperbarui kontak darurat untuk cuti yang disetujui
- SaveDecision memperbarui proposed_start_date dan proposed_end_date saat penolakan dengan usulan tanggal

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone,
       r.proposed_start_date, r.proposed_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) UpdateEmergencyContact(ctx context.Context, id, name, phone string) error {
	_, err := s.Pool.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1 AND status = 'APPROVED'`, id, name, phone)
	return err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Tambah konstanta trace, error, dan validasi domain untuk kontak darurat (LV-025) serta usulan tanggal alternatif (LV-026)

Menambahkan konstanta TraceConfirmEmergency = "LV-025" dan TraceSuggestDates = "LV-026". Menambahkan field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, SuggestedEndDate pada struct LeaveRequest. Menambahkan method validasi domain untuk konfirmasi kontak darurat dan pengusulan tanggal alternatif sesuai aturan BPMN (kontak darurat wajib diisi, tanggal usulan tidak boleh sebelum hari ini dan maksimal 30 hari kedua ujung dihitung).

- Konstanta TraceConfirmEmergency dan TraceSuggestDates tersedia di domain leave_request.
- ValidateSuggestedDates mengembalikan error jika tanggal sebelum hari ini, tanggal akhir sebelum tanggal mulai, atau durasi lebih dari 30 hari.
- Validasi kontak darurat memastikan nama dan nomor telepon tidak kosong.

```go
const (
	TraceConfirmEmergency = "LV-025"
	TraceSuggestDates      = "LV-026"
)

var (
	ErrEmergencyContactRequired = errors.New("kontak darurat wajib diisi")
	ErrSuggestedDatesPast       = errors.New("tanggal usulan tidak boleh sebelum hari ini")
)

func ValidateSuggestedDates(start, end, today time.Time) error {
	if start.Before(today) {
		return ErrSuggestedDatesPast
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

Perbarui Application Service untuk menangani input penolakan dengan usulan tanggal (LV-026) dan konfirmasi kontak darurat (LV-025)

Memperbarui ReviewInput atau menambahkan struct RejectInput/EmergencyInput untuk mengakomodasi data LV-025 (EmergencyContactName, EmergencyContactPhone) dan LV-026 (SuggestedStartDate, SuggestedEndDate). Menambahkan method pada Service untuk memproses konfirmasi kontak darurat oleh karyawan serta memproses penolakan manajer dengan tanggal usulan opsional.

- Service menyediakan fungsi untuk menyimpan konfirmasi kontak darurat dengan trace LV-025.
- Service dapat memproses penolakan dengan atau tanpa usulan tanggal lain (LV-026) dan memvalidasi tanggal usulan terhadap aturan domain.

```go
type RejectInput struct {
	Note               string  `json:"note"`
	SuggestedStartDate *string `json:"suggested_start_date"`
	SuggestedEndDate   *string `json:"suggested_end_date"`
}

type EmergencyContactInput struct {
	Name  string `json:"emergency_contact_name"`
	Phone string `json:"emergency_contact_phone"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, requestID string, in EmergencyContactInput) (domain.LeaveRequest, error) {
	// Validasi aktor adalah pemohon cuti, periksa status cuti, lalu perbarui data kontak darurat dengan trace LV-025
	return s.Store.UpdateEmergencyContact(ctx, requestID, in.Name, in.Phone, domain.TraceConfirmEmergency)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.Register

Daftarkan endpoint HTTP untuk kontak darurat (LV-025) dan modifikasi endpoint reject untuk usulan tanggal (LV-026)

Menambahkan route POST /api/v1/leave-requests/{id}/emergency-contact untuk menangani task LV-025. Memperbarui handler reject untuk menguraikan opsi usulan tanggal baru (LV-026) pada payload penolakan.

- POST /api/v1/leave-requests/{id}/emergency-contact menerima payload kontak darurat dan mengembalikan respons HTTP 200 dengan data terbaru.
- POST /api/v1/leave-requests/{id}/reject dapat menerima body opsional usulan tanggal mulai dan akhir.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergency) // LV-025
}

func (h Handler) confirmEmergency(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.EmergencyContactInput
	if !decode(w, r, &in) {
		return
	}
	req, err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": req})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · confirmEmergencyContact

Perbarui API client frontend untuk mendukung kontak darurat dan penolakan dengan usulan tanggal

Menambahkan tipe data terkait kontak darurat dan usulan tanggal penolakan pada LeaveRequest, serta menambahkan fungsi client confirmEmergencyContact dan memperbarui parameter rejectLeaveRequest.

- Fungsi confirmEmergencyContact tersedia dan memanggil POST /leave-requests/{id}/emergency-contact.
- Fungsi rejectLeaveRequest mendukung pengiriman data usulan tanggal alternatif.

```ts
export interface RejectLeaveRequestInput {
  note?: string;
  suggestedStartDate?: string;
  suggestedEndDate?: string;
}

export interface EmergencyContactInput {
  name: string;
  phone: string;
}

/** LV-025 Konfirmasi kontak darurat */
export function confirmEmergencyContact(actorId: string, id: string, input: EmergencyContactInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambahkan form usulan tanggal alternatif pada panel peninjauan atasan

Menyesuaikan form ReviewItem saat menolak cuti agar atasan dapat memberikan tanggal usulan alternatif (LV-026: Usulkan tanggal lain). Menambahkan input tanggal mulai usulan dan tanggal selesai usulan beserta validasi client-side (tidak boleh sebelum hari ini dan maksimal 30 hari). Memanggil fungsi rejectLeaveRequest dengan menyertakan usulan tanggal.

- Atasan dapat mengisi tanggal mulai dan selesai usulan alternatif saat menolak cuti.
- Validasi error muncul jika tanggal usulan mulai sebelum hari ini atau tanggal selesai mendahului tanggal mulai usulan.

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
    const today = new Date().toISOString().slice(0, 10);
    if (proposedStart < today) {
      setError("Tanggal usulan tidak boleh sebelum hari ini.");
      return;
    }
    if (proposedEnd < proposedStart) {
      setError("Tanggal akhir usulan tidak boleh sebelum tanggal mulai usulan.");
      return;
    }
  }
  setBusy(true);
  try {
    const decided = decision === "approve"
      ? await approveLeaveRequest(actorId, request.id)
      : await rejectLeaveRequest(actorId, request.id, note, proposedStart && proposedEnd ? { startDate: proposedStart, endDate: proposedEnd } : undefined);
    onDecided(decided);
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
  } finally {
    setBusy(false);
  }
}
```

## S9 [ui] CREATE frontend/features/leave/emergency-contact-dialog.tsx · EmergencyContactDialog

Buat komponen dialog atau form konfirmasi kontak darurat

Membuat komponen form atau modal konfirmasi kontak darurat (LV-025 Konfirmasi kontak darurat) bagi karyawan yang cutinya telah disetujui, meminta nama kontak dan nomor telepon yang bisa dihubungi selama masa cuti.

- Menampilkan input nama kontak dan nomor telepon wajib.
- Komponen dapat disubmit dan memanggil handler onConfirmed.

```tsx
"use client";
import { useState, type FormEvent } from "react";

interface EmergencyContactDialogProps {
  requestId: string;
  onConfirmed: () => void;
}

export function EmergencyContactDialog({ requestId, onConfirmed }: EmergencyContactDialogProps) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    // submit emergency contact
    onConfirmed();
    setBusy(false);
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h3>Konfirmasi Kontak Darurat</h3>
      <label>Nama Kontak<input type="text" required value={name} onChange={e => setName(e.target.value)} /></label>
      <label>Nomor Telepon<input type="tel" required value={phone} onChange={e => setPhone(e.target.value)} /></label>
      <button type="submit" className="leave-button" disabled={busy}>Simpan Kontak</button>
    </form>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi usulan tanggal alternatif pada daftar permintaan

Menampilkan usulan tanggal alternatif (jika tersedia dari penolakan atasan LV-026) dan status konfirmasi kontak darurat pada tabel riwayat cuti (LV-007 Lihat keputusan cuti).

- Tabel permintaan menampilkan rentang tanggal alternatif yang diusulkan oleh atasan jika permintaan berstatus ditolak dengan usulan.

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

Tambahkan gaya styling untuk usulan tanggal dan kontak darurat

Menambahkan kelas CSS `.leave-proposed-dates` dan styling terkait elemen form usulan tanggal penolakan serta kontak darurat.

- Tampilan form usulan tanggal dan teks catatan alternatif tersaji rapi dan tidak merusak layout grid leave-form.

```css
.leave-proposed-dates {
  margin-top: 4px;
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
}

.leave-review__proposal {
  margin-top: 8px;
  display: grid;
  gap: 8px;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestConfirmEmergencyContactAndProposeDates

Tambah unit test domain untuk kontak darurat (LV-025) dan usulan tanggal (LV-026)

Menambahkan pengujian domain untuk fungsi konfirmasi kontak darurat (validasi nama dan nomor telepon) pada task LV-025, serta validasi usulan tanggal baru (tidak boleh sebelum hari ini, maks 30 hari) pada penolakan cuti / usulan tanggal LV-026.

- Test `TestConfirmEmergencyContact` memverifikasi nama dan nomor telepon darurat berhasil tersimpan di entity LeaveRequest.
- Test memvalidasi bahwa usulan tanggal sebelum hari ini atau melebihi 30 hari menghasilkan error domain yang sesuai.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara", now)
	err := req.SetEmergencyContact("Budi Santoso", "08123456789")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.EmergencyName != "Budi Santoso" || req.EmergencyPhone != "08123456789" {
		t.Fatalf("unexpected contact info: %+v", req)
	}
}

func TestProposeDatesValidation(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara", now)
	// usulan sebelum hari ini harus gagal
	err := req.ProposeDates(now.AddDate(0, 0, -1), now.AddDate(0, 0, 5), now)
	if !errors.Is(err, ErrProposedDateInPast) {
		t.Fatalf("want ErrProposedDateInPast, got %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestServiceEmergencyContactAndProposal

Tambah unit test use case service untuk alur kontak darurat dan usulan tanggal

Menambahkan unit test service untuk memverifikasi eksekusi use case konfirmasi kontak darurat (LV-025) setelah disetujui, dan penolakan cuti dengan menyertakan usulan tanggal alternatif (LV-026).

- Test mengonfirmasi bahwa event trace LV-025 tercatat ketika kontak darurat disimpan.
- Test mengonfirmasi bahwa penolakan dengan usulan tanggal mencatat trace LV-026 dan LV-004.

```go
func TestConfirmEmergencyContactService(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, _ := svc.Submit(context.Background(), "e-rina", input)
	_ = svc.Approve(context.Background(), "e-budi", got.ID)
	err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", got.ID, EmergencyContactInput{
		Name: "Dewi", Phone: "0811223344",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) < 3 || store.Log[len(store.Log)-1].Trace != "LV-025" {
		t.Fatalf("want LV-025 trace, got %+v", store.Log)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestEmergencyContactAndRejectWithProposalEndpoints

Tambah HTTP handler test untuk endpoint konfirmasi kontak darurat dan penolakan dengan proposal

Menguji endpoint API HTTP untuk konfirmasi kontak darurat karyawan (/api/v1/leave-requests/:id/emergency-contact) serta endpoint penolakan dengan parameter usulan tanggal alternatif.

- Endpoint POST /api/v1/leave-requests/:id/emergency-contact mengembalikan status HTTP 200 OK saat data valid.
- Endpoint penolakan dengan usulan tanggal alternatif memvalidasi payload dan mengembalikan data yang sesuai.

```go
func TestConfirmEmergencyContactEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	contactPayload := `{"name":"Dewi","phone":"08123456789"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", contactPayload)
	if code != http.StatusOK {
		t.Fatalf("emergency contact failed: %d %v", code, body)
	}
}
```

## S15 [test] CREATE frontend/features/leave/emergency-contact-form.test.tsx · EmergencyContactFormTest

Tambah komponen unit test untuk form kontak darurat (LV-025)

Membuat file pengujian frontend untuk komponen EmergencyContactForm guna memverifikasi pengisian nama kontak, nomor telepon darurat, dan pemanggilan API saat disubmit.

- Form merender field input untuk nama dan nomor telepon darurat.
- Submit form memanggil fungsi API `confirmEmergencyContact` dengan parameter yang benar.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactForm } from "./emergency-contact-form";

afterEach(() => vi.restoreAllMocks());

describe("EmergencyContactForm", () => {
  it("submits name and phone", async () => {
    const spy = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue({} as any);
    const onDone = vi.fn();
    render(<EmergencyContactForm requestId="r1" actorId="e-rina" onSubmitted={onDone} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Nama Kontak Darurat"), "Dewi");
    await user.type(screen.getByLabelText("Nomor Telepon"), "08123456789");
    await user.click(screen.getByRole("button", { name: "Simpan Kontak" }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { name: "Dewi", phone: "08123456789" });
    expect(onDone).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah usulan tanggal alternatif (LV-026) diperbolehkan jika pengajuan cuti berstatus disetujui, atau hanya saat ditolak?
- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum status pengajuan dianggap selesai (LV-END)?
- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum status permohonan cuti menjadi disetujui sepenuhnya, atau apakah permohonan sudah tercatat disetujui (LV-003) secara independen sambil menunggu input kontak darurat?
- Apakah ada format khusus atau validasi tambahan untuk nomor telepon pada konfirmasi kontak darurat (LV-025) selain sekadar tidak kosong?
- Apakah pengisian kontak darurat (LV-025) bersifat memblokir (blocking) sebelum cuti benar-benar tercatat tuntas di sistem atau dapat dilakukan secara asinkron setelah notifikasi persetujuan diterima karyawan?
- Apakah konfirmasi kontak darurat (LV-025) bersifat memblokir penyelesaian proses pengajuan cuti secara menyeluruh sebelum menuju LV-007 jika karyawan terlambat mengisinya?
