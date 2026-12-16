# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_emergency_contact_and_proposed_dates.up.sql

Tambah kolom kontak darurat dan usulan tanggal alternatif pada tabel leave_requests

Buat migrasi database baru untuk menambahkan kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date ke tabel leave_requests. Tambahkan CHECK constraint bahwa proposed_end_date >= proposed_start_date dan durasi usulan maksimal 30 hari jika diisi.

- Migrasi 000003 up dapat dieksekusi tanpa error pada database yang sudah menjalankan migrasi 000002.
- Kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date tersedia di tabel leave_requests.
- CHECK constraint memvalidasi rentang proposed_end_date dan proposed_start_date antara 1 sampai 30 hari.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT NOT NULL DEFAULT '',
    ADD COLUMN emergency_contact_phone TEXT NOT NULL DEFAULT '',
    ADD COLUMN proposed_start_date DATE,
    ADD COLUMN proposed_end_date DATE,
    ADD CONSTRAINT chk_proposed_dates CHECK (
        (proposed_start_date IS NULL AND proposed_end_date IS NULL) OR
        (proposed_start_date IS NOT NULL AND proposed_end_date IS NOT NULL AND
         proposed_end_date >= proposed_start_date AND
         (proposed_end_date - proposed_start_date + 1) BETWEEN 1 AND 30)
    );
```

## S2 [db] CREATE backend/migrations/000003_emergency_contact_and_proposed_dates.down.sql

Rollback kolom kontak darurat dan usulan tanggal alternatif pada tabel leave_requests

Buat migrasi rollback untuk menghapus constraint dan kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date dari tabel leave_requests.

- Migrasi 000003 down berhasil dieksekusi dan mengembalikan skema leave_requests ke kondisi migrasi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_proposed_dates,
    DROP COLUMN IF EXISTS proposed_end_date,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS emergency_contact_name;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui query selectRequest dan metode penyimpanan di Store PostgreSQL

Perbarui konstanta selectRequest dan fungsi scan terkait untuk menyertakan kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date. Tambahkan penanganan update untuk kontak darurat (LV-025) serta usulan tanggal penolakan (LV-026) pada SaveDecision atau method terpisah sesuai kebutuhan repository.

- selectRequest menyertakan 4 kolom baru dan dapat di-scan ke entitas domain LeaveRequest.
- Method penyimpanan kontak darurat berhasil memperbarui baris data sesuai ID permintaan cuti.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone, r.proposed_start_date, r.proposed_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

// SaveEmergencyContact updates LV-025 emergency contact details
func (s Store) SaveEmergencyContact(ctx context.Context, id, name, phone string) error {
	_, err := s.Pool.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1`, id, name, phone)
	return err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain LeaveRequest dan tambahkan trace ID serta validasi LV-025 dan LV-026

Perbarui struct LeaveRequest dengan field EmergencyContactName, EmergencyContactPhone, ProposedStartDate (*time.Time), dan ProposedEndDate (*time.Time). Tambahkan konstanta TraceConfirmEmergencyContact = "LV-025" dan TraceProposeAlternativeDates = "LV-026". Definisikan error domain terkait: ErrEmergencyContactRequired, ErrProposedDatePast, ErrInvalidProposedDates, ErrProposedDurationTooLong. Tambahkan metode validasi pada entitas untuk kontak darurat (LV-025: nama dan telepon tidak boleh kosong) dan untuk usulan tanggal penolakan (LV-026: tanggal usulan tidak boleh sebelum hari ini, end_date >= start_date, dan durasi maksimal 30 hari kedua ujung dihitung).

- Struct LeaveRequest memuat EmergencyContactName, EmergencyContactPhone, ProposedStartDate, dan ProposedEndDate.
- Konstanta trace TraceConfirmEmergencyContact ("LV-025") dan TraceProposeAlternativeDates ("LV-026") dideklarasikan.
- Error domain untuk validasi kontak darurat dan rentang tanggal usulan tersedia.

```go
const (
	TraceConfirmEmergencyContact = "LV-025"
	TraceProposeAlternativeDates = "LV-026"
)

var (
	ErrEmergencyContactRequired = errors.New("nama dan nomor telepon kontak darurat wajib diisi")
	ErrProposedDatePast         = errors.New("tanggal usulan tidak boleh sebelum hari ini")
	ErrInvalidProposedDates     = errors.New("tanggal selesai usulan tidak boleh sebelum tanggal mulai usulan")
	ErrProposedDurationTooLong  = errors.New("durasi usulan cuti maksimal 30 hari")
)

type LeaveRequest struct {
	ID                    string     `json:"id"`
	EmployeeID            string     `json:"employee_id"`
	EmployeeName          string     `json:"employee_name"`
	StartDate             time.Time  `json:"start_date"`
	EndDate               time.Time  `json:"end_date"`
	Days                  int        `json:"days"`
	Reason                string     `json:"reason"`
	Status                Status     `json:"status"`
	ReviewerID            string     `json:"reviewer_id,omitempty"`
	ReviewNote            string     `json:"review_note,omitempty"`
	CreatedAt             time.Time  `json:"created_at"`
	DecidedAt             *time.Time `json:"decided_at,omitempty"`
	EmergencyContactName  string     `json:"emergency_contact_name"`
	EmergencyContactPhone string     `json:"emergency_contact_phone"`
	ProposedStartDate     *time.Time `json:"proposed_start_date,omitempty"`
	ProposedEndDate       *time.Time `json:"proposed_end_date,omitempty"`
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Implementasikan usecase ConfirmEmergencyContact dan dukung usulan tanggal pada review penolakan

Tambahkan DTO ConfirmEmergencyContactInput (Name, Phone string) dan method ConfirmEmergencyContact(ctx context.Context, actorID string, requestID string, in ConfirmEmergencyContactInput) (domain.LeaveRequest, error) pada Service. Lakukan validasi bahwa aktor adalah pemilik permintaan cuti atau karyawan yang bersangkutan, validasi kontak darurat tidak kosong, simpan perubahan melalui repository, dan catat event audit/trace dengan domain.TraceConfirmEmergencyContact (LV-025). Perbarui ReviewInput agar mencakup ProposedStartDate (*string) dan ProposedEndDate (*string). Jika diisi saat review penolakan (Reject), lakukan validasi tanggal usulan (tidak boleh di masa lalu sebelum waktu hari ini s.Now(), rentang valid, durasi <= 30 hari) dan simpan bersamaan dengan keputusan penolakan.

- Karyawan lain selain pemohon tidak diizinkan mengisi kontak darurat (mengembalikan ErrForbidden).
- Field nama atau nomor telepon yang kosong saat ConfirmEmergencyContact menghasilkan domain.ErrEmergencyContactRequired.
- ProposedStartDate dan ProposedEndDate yang diisi pada penolakan divalidasi tidak boleh sebelum hari ini dan maksimal 30 hari.
- Pencatatan trace mencakup LV-025 untuk emergency contact dan LV-026 jika tanggal alternatif disertakan pada penolakan.

```go
type ConfirmEmergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

type ReviewInput struct {
	Note              string  `json:"note"`
	ProposedStartDate *string `json:"proposed_start_date"`
	ProposedEndDate   *string `json:"proposed_end_date"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, id string, in ConfirmEmergencyContactInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Get(ctx, id)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actor.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	name := strings.TrimSpace(in.Name)
	phone := strings.TrimSpace(in.Phone)
	if name == "" || phone == "" {
		return domain.LeaveRequest{}, domain.ErrEmergencyContactRequired
	}
	return s.Store.SaveEmergencyContact(ctx, id, name, phone, domain.TraceConfirmEmergencyContact)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP untuk konfirmasi kontak darurat dan teruskan payload usulan tanggal pada review

Tambahkan route 'POST /api/v1/leave-requests/{id}/emergency-contact' pada method Register mux yang mengarah ke method handler baru confirmEmergencyContact. Pada method confirmEmergencyContact, decode body ke application.ConfirmEmergencyContactInput, ambil actor dari header, panggil Service.ConfirmEmergencyContact, lalu kirimkan response StatusOK dengan payload data yang diperbarui. Perbarui pemetaan error domain (ErrEmergencyContactRequired, ErrProposedDatePast, ErrInvalidProposedDates, ErrProposedDurationTooLong) pada fungsi fail() menjadi HTTP 400 Bad Request atau 422 Unprocessable Entity sesuai konvensi error.

- Route POST /api/v1/leave-requests/{id}/emergency-contact terdaftar pada HTTP handler mux.
- Request dengan JSON valid memicu Service.ConfirmEmergencyContact dan mengembalikan HTTP 200 dengan objek permintaan cuti terbaru.
- Error validasi kontak darurat atau tanggal usulan ditranslasikan dengan benar oleh fail() menghasilkan respon status 400.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergencyContact) // LV-025
}

func (h Handler) confirmEmergencyContact(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.ConfirmEmergencyContactInput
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

Tambahkan fungsi client API confirmEmergencyContact dan perbarui tipe data LeaveRequest serta ReviewInput

Perbarui type TypeScript LeaveRequest di frontend/lib/api.ts untuk menyertakan field emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date. Perbarui RejectInput/ReviewInput agar dapat menyertakan proposed_start_date dan proposed_end_date opsional (LV-026). Tambahkan fungsi ekspor baru confirmEmergencyContact(actorId: string, id: string, input: { name: string; phone: string }): Promise<LeaveRequest> yang melakukan request HTTP POST ke endpoint /leave-requests/${id}/emergency-contact.

- Interface LeaveRequest di TypeScript mencakup kolom kontak darurat dan tanggal alternatif yang diusulkan.
- Fungsi confirmEmergencyContact tersedia dan memanggil endpoint POST /leave-requests/{id}/emergency-contact dengan body JSON dan header X-Actor-Id.
- Input rejectLeaveRequest mengakomodasi opsi usulan proposed_start_date dan proposed_end_date.

```ts
export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: 'SUBMITTED' | 'APPROVED' | 'REJECTED';
  reviewer_id?: string;
  review_note?: string;
  created_at: string;
  decided_at?: string;
  emergency_contact_name: string;
  emergency_contact_phone: string;
  proposed_start_date?: string | null;
  proposed_end_date?: string | null;
}

export interface RejectLeaveRequestInput {
  note?: string;
  proposed_start_date?: string;
  proposed_end_date?: string;
}

/** LV-025 Konfirmasi kontak darurat */
export function confirmEmergencyContact(
  actorId: string,
  id: string,
  input: { name: string; phone: string }
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-review__proposal

Tambah style CSS untuk modal/dialog konfirmasi kontak darurat dan form usulan tanggal alternatif

Tambahkan class CSS untuk form input kontak darurat (.leave-emergency-form, .leave-emergency-card, dialog/modal pendukung), usulan tanggal alternatif pada kartu review penolakan atasan (.leave-review__proposal, .leave-review__dates), serta tampilan informasi kontak darurat dan tanggal usulan pada tabel daftar cuti (.leave-proposed-dates, .leave-contact-info).

- Elemen formulir proposal tanggal alternatif tersusun rapi dengan label dan input tanggal di dalam kartu review.
- Komponen kontak darurat dan badge tanggal alternatif tampil sesuai palet warna sistem tanpa merusak tampilan responsive.

```css
.leave-review__proposal {
  display: grid;
  gap: 8px;
  margin-top: 10px;
  padding: 10px;
  background: var(--color-page);
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
}

.leave-review__proposal-title {
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--color-ink);
  margin: 0;
}

.leave-emergency-box {
  margin-top: 10px;
  padding: 12px;
  background: #fdfaf3;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  display: grid;
  gap: 8px;
}

.leave-proposed-badge {
  display: block;
  font-size: 0.8125rem;
  color: var(--color-pending);
  margin-top: 4px;
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui form review penolakan untuk mendukung usulan tanggal lain (LV-026)

Tambahkan state proposedStartDate dan proposedEndDate pada komponen ReviewItem di frontend/features/leave/leave-review-panel.tsx. Ketika atasan menolak (decision === 'reject'), izinkan atasan mengisikan tanggal alternatif opsional. Lakukan validasi di sisi UI: tanggal usulan tidak boleh sebelum hari ini (format YYYY-MM-DD), tanggal selesai >= tanggal mulai, dan durasi maksimal 30 hari kedua ujung dihitung. Kirimkan proposed_start_date dan proposed_end_date ke rejectLeaveRequest.

- Atasan dapat menolak cuti dengan mengisi alasan dan mengusulkan rentang tanggal alternatif.
- Error ditampilkan bila tanggal mulai usulan berada di masa lampau sebelum hari ini atau durasi usulan melebihi 30 hari.
- Jika form valid, payload usulan tanggal terkirim ke backend dan status permintaan cuti terbarui.

```tsx
const [propStart, setPropStart] = useState("");
const [propEnd, setPropEnd] = useState("");

// Pada fungsi decide(decision: "approve" | "reject"):
if (decision === "reject") {
  if (note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (propStart || propEnd) {
    if (!propStart || !propEnd) {
      setError("Kedua tanggal usulan harus diisi bila mengajukan alternatif.");
      return;
    }
    const today = new Date().toISOString().slice(0, 10);
    if (propStart < today) {
      setError("Tanggal usulan tidak boleh sebelum hari ini.");
      return;
    }
    if (propEnd < propStart) {
      setError("Tanggal selesai usulan tidak boleh sebelum tanggal mulai usulan.");
      return;
    }
    const diffDays = Math.round((new Date(propEnd).getTime() - new Date(propStart).getTime()) / 86400000) + 1;
    if (diffDays > 30) {
      setError("Durasi usulan cuti maksimal 30 hari.");
      return;
    }
  }
}
// Panggil rejectLeaveRequest dengan proposal opsional
const decided = decision === "approve"
  ? await approveLeaveRequest(actorId, request.id)
  : await rejectLeaveRequest(actorId, request.id, note, propStart || undefined, propEnd || undefined);
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Perbarui tabel daftar permintaan cuti dengan kolom/badge kontak darurat dan usulan tanggal alternatif

Perbarui tampilan LeaveList di frontend/features/leave/leave-list.tsx untuk menampilkan data kontak darurat (emergency_contact_name dan emergency_contact_phone) serta tanggal alternatif yang diusulkan oleh atasan (proposed_start_date dan proposed_end_date) jika tersedia pada objek LeaveRequest. Berikan penanda format rentang tanggal usulan yang jelas saat permintaan berstatus REJECTED.

- Kolom catatan pada baris cuti menampilkan usulan rentang tanggal jika proposed_start_date dan proposed_end_date terisi.
- Daftar cuti menampilkan rincian kontak darurat jika emergency_contact_name telah terisi.

```tsx
<td className="leave-muted">
  {r.reviewNote || "—"}
  {r.proposedStartDate && r.proposedEndDate && (
    <span className="leave-proposed-badge">
      Usulan: {formatRange(r.proposedStartDate, r.proposedEndDate)}
    </span>
  )}
  {r.emergencyContactName && (
    <div className="leave-contact-info">
      <small>Kontak darurat: {r.emergencyContactName} ({r.emergencyContactPhone})</small>
    </div>
  )}
</td>
```

## S11 [ui] CREATE frontend/features/leave/emergency-contact-dialog.tsx · EmergencyContactDialog

Buat komponen modal konfirmasi kontak darurat untuk karyawan (LV-025)

Buat komponen EmergencyContactDialog yang menerima props: actorId (string), requestId (string), isOpen (boolean), onClose () => void, dan onConfirmed (updated: LeaveRequest) => void. Komponen menyediakan form input nama (name) dan nomor telepon (phone) yang bisa dihubungi selama cuti. Saat di-submit, form memanggil confirmEmergencyContact(actorId, requestId, { name, phone }) dari frontend/lib/api.ts, menangani loading state dan tampilan error.

- Komponen menyediakan input nama dan nomor telepon kontak darurat dengan validasi wajib diisi.
- Memanggil client API confirmEmergencyContact saat tombol submit ditekan dan memicu callback onConfirmed dengan data hasil pembaruan.
- Menampilkan pesan error jika server mengembalikan kegagalan validasi.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { confirmEmergencyContact, type LeaveRequest, APIError } from "@/lib/api";

interface EmergencyContactDialogProps {
  actorId: string;
  requestId: string;
  onConfirmed: (updated: LeaveRequest) => void;
  onClose: () => void;
}

export function EmergencyContactDialog({ actorId, requestId, onConfirmed, onClose }: EmergencyContactDialogProps) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim() || !phone.trim()) {
      setError("Nama dan nomor telepon kontak darurat wajib diisi.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const updated = await confirmEmergencyContact(actorId, requestId, { name: name.trim(), phone: phone.trim() });
      onConfirmed(updated);
      onClose();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan kontak darurat.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-labelledby="emergency-title" aria-modal="true">
      <form className="leave-card leave-form" onSubmit={handleSubmit}>
        <h2 id="emergency-title">Konfirmasi Kontak Darurat</h2>
        <p className="leave-muted">Isi nama dan nomor telepon yang bisa dihubungi selama cuti.</p>
        <label>
          Nama Kontak
          <input type="text" required value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label>
          Nomor Telepon
          <input type="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} />
        </label>
        {error && <p className="leave-error">{error}</p>}
        <div style={{ display: "flex", gap: "8px", justifyContent: "flex-end" }}>
          <button type="button" className="leave-button leave-button--secondary" onClick={onClose} disabled={loading}>
            Batal
          </button>
          <button type="submit" className="leave-button" disabled={loading}>
            {loading ? "Menyimpan..." : "Simpan Kontak"}
          </button>
        </div>
      </form>
    </div>
  );
}
```

## S12 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan dialog konfirmasi kontak darurat pada workspace cuti karyawan

Modifikasi frontend/features/leave/leave-workspace.tsx untuk menyematkan interaksi konfirmasi kontak darurat bagi karyawan. Tampilkan tombol/aksi 'Isi Kontak Darurat' pada permintaan cuti karyawan yang berstatus APPROVED yang belum memiliki emergency_contact_name atau emergency_contact_phone, dan buka komponen EmergencyContactDialog saat tombol tersebut dipilih.

- Pengguna karyawan dapat membuka EmergencyContactDialog untuk pengajuan cuti miliknya.
- Setelah kontak darurat disimpan, daftar cuti direfresh secara otomatis dan dialog tertutup.

```tsx
import { EmergencyContactDialog } from "./emergency-contact-dialog";

// Di dalam komponen LeaveWorkspace:
const [selectedRequestIdForEmergency, setSelectedRequestIdForEmergency] = useState<string | null>(null);

// Sebelum penutup <main className="leave-page">:
{selectedRequestIdForEmergency && (
  <EmergencyContactDialog
    actorId={actorId}
    requestId={selectedRequestIdForEmergency}
    onConfirmed={() => {
      setSelectedRequestIdForEmergency(null);
      reload();
    }}
    onClose={() => setSelectedRequestIdForEmergency(null)}
  />
)}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestConfirmEmergencyContactAndProposeDates

Tambah unit test validasi domain untuk kontak darurat (LV-025) dan usulan tanggal (LV-026)

Menambahkan test case untuk memastikan validasi domain LV-025 (nama dan nomor telepon kontak darurat tidak boleh kosong) dan LV-026 (tanggal usulan tidak boleh sebelum hari ini, tanggal selesai usulan tidak boleh sebelum tanggal mulai usulan, serta durasi usulan tidak melebihi 30 hari).

- Test gagal jika kontak darurat kosong atau hanya spasi.
- Test gagal jika tanggal usulan sebelum hari ini, tanggal akhir lebih awal dari tanggal awal, atau durasi lebih dari 30 hari.
- Test lolos untuk kontak darurat dan tanggal usulan yang valid.

```go
func TestEmergencyContactAndProposedDates(t *testing.T) {
	// LV-025: validasi kontak darurat
	if err := domain.ValidateEmergencyContact("", "081234"); !errors.Is(err, domain.ErrEmergencyContactRequired) {
		t.Fatalf("want ErrEmergencyContactRequired, got %v", err)
	}
	if err := domain.ValidateEmergencyContact("Budi", ""); !errors.Is(err, domain.ErrEmergencyContactRequired) {
		t.Fatalf("want ErrEmergencyContactRequired, got %v", err)
	}

	// LV-026: validasi usulan tanggal penolakan
	past := now.AddDate(0, 0, -1)
	future := now.AddDate(0, 0, 5)
	if err := domain.ValidateProposedDates(past, future, now); !errors.Is(err, domain.ErrProposedDatePast) {
		t.Fatalf("want ErrProposedDatePast, got %v", err)
	}
	if err := domain.ValidateProposedDates(future, future.AddDate(0, 0, -2), now); !errors.Is(err, domain.ErrInvalidProposedDates) {
		t.Fatalf("want ErrInvalidProposedDates, got %v", err)
	}
	if err := domain.ValidateProposedDates(future, future.AddDate(0, 0, 31), now); !errors.Is(err, domain.ErrProposedDurationTooLong) {
		t.Fatalf("want ErrProposedDurationTooLong, got %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · Store.SaveEmergencyContact

Implementasikan mock method SaveEmergencyContact pada leavetest.Store

Menambahkan implementasi method `SaveEmergencyContact(ctx context.Context, id, name, phone, trace string) (domain.LeaveRequest, error)` pada struct `leavetest.Store` untuk mendukung pengujian layer usecase/application dan HTTP adapter.

- leavetest.Store mengimplementasikan SaveEmergencyContact.
- Menyimpan data nama dan telepon kontak darurat pada memori dan menambahkan trace LV-025 ke s.Log.

```go
func (s *Store) SaveEmergencyContact(_ context.Context, id, name, phone, trace string) (domain.LeaveRequest, error) {
	r, ok := s.Saved[id]
	if !ok {
		return domain.LeaveRequest{}, domain.ErrNotFound
	}
	r.EmergencyContactName = name
	r.EmergencyContactPhone = phone
	s.Saved[id] = r
	s.Log = append(s.Log, Event{RequestID: id, Trace: trace})
	return r, nil
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestConfirmEmergencyContactAndRejectWithProposal

Tambah unit test service untuk konfirmasi kontak darurat dan penolakan dengan usulan tanggal

Menambahkan test case pada application service: (1) `ConfirmEmergencyContact` berhasil memperbarui kontak darurat dan mencatat trace `LV-025` serta menolak bila aktor bukan pemilik permintaan; (2) `Reject` menyimpan usulan tanggal `proposed_start_date` dan `proposed_end_date` bila disertakan (LV-026) dan memvalidasi batasannya.

- ConfirmEmergencyContact berhasil dan mencatat event trace domain.TraceConfirmEmergencyContact (LV-025).
- ConfirmEmergencyContact menolak aktor yang bukan pemilik pengajuan cuti dengan domain.ErrForbidden.
- Penolakan cuti (Reject) menerima proposed_start_date dan proposed_end_date valid serta menolak jika tanggal melanggar aturan LV-026.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("submit: %v", err)
	}

	// LV-025: Gagal jika bukan pemilik
	_, err = svc.ConfirmEmergencyContact(context.Background(), "e-dimas", req.ID, ConfirmEmergencyContactInput{Name: "Ayah", Phone: "08111"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// LV-025: Berhasil jika oleh pemilik
	updated, err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", req.ID, ConfirmEmergencyContactInput{Name: "Ayah", Phone: "08111"})
	if err != nil {
		t.Fatalf("confirm emergency: %v", err)
	}
	if updated.EmergencyContactName != "Ayah" || updated.EmergencyContactPhone != "08111" {
		t.Fatalf("unexpected updated contact: %+v", updated)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceConfirmEmergencyContact {
		t.Fatalf("want LV-025 trace, got %+v", store.Log)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestEmergencyContactAndRejectProposalEndpoints

Tambah endpoint HTTP test untuk konfirmasi kontak darurat dan penolakan dengan usulan tanggal

Menambahkan integration/handler test untuk endpoint `POST /api/v1/leave-requests/{id}/emergency-contact` (LV-025) dan `POST /api/v1/leave-requests/{id}/reject` yang menyertakan data tanggal usulan (LV-026).

- Endpoint POST /api/v1/leave-requests/{id}/emergency-contact mengembalikan status 200 OK dan data kontak darurat yang diperbarui.
- Endpoint POST /api/v1/leave-requests/{id}/reject menerima field proposed_start_date dan proposed_end_date dan mengembalikan status 200 OK.

```go
func TestEmergencyContactEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	contactPayload := `{"name":"Keluarga","phone":"08123456789"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", contactPayload)
	if code != http.StatusOK {
		t.Fatalf("emergency contact: %d %v", code, body)
	}
	if body["data"].(map[string]any)["emergency_contact_name"] != "Keluarga" {
		t.Fatalf("unexpected body: %v", body)
	}
}
```

## S17 [test] MODIFY frontend/lib/api.test.ts · describe("confirmEmergencyContact")

Tambah unit test frontend API client untuk confirmEmergencyContact

Menambahkan unit test untuk fungsi `confirmEmergencyContact` pada `frontend/lib/api.test.ts` untuk memastikan HTTP method POST, path endpoint `/api/v1/leave-requests/{id}/emergency-contact`, header `X-Actor-Id`, dan body dikirim secara tepat.

- Test memverifikasi pemanggilan fetch ke URL '/api/v1/leave-requests/r1/emergency-contact' dengan method POST.
- Payload name dan phone diserialisasi ke body request dan X-Actor-Id terpasang.

```ts
describe("confirmEmergencyContact", () => {
  it("posts emergency contact details with the actor header", async () => {
    const fetchMock = reply(200, { data: { id: "r1", emergency_contact_name: "Kakak", emergency_contact_phone: "08123" } });

    const result = await confirmEmergencyContact("e-rina", "r1", { name: "Kakak", phone: "08123" });

    expect(result.emergency_contact_name).toBe("Kakak");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/emergency-contact");
    expect(init.method).toBe("POST");
    expect(init.headers["X-Actor-Id"]).toBe("e-rina");
    expect(JSON.parse(init.body as string)).toEqual({ name: "Kakak", phone: "08123" });
  });
});
```

## S18 [test] CREATE frontend/features/leave/emergency-contact-dialog.test.tsx

Buat unit test komponen EmergencyContactDialog

Membuat file test baru untuk komponen `EmergencyContactDialog`. Menguji skenario validasi lokal (nama dan telepon wajib diisi), pemanggilan API `confirmEmergencyContact`, callback `onConfirmed`, penanganan error, serta penutupan dialog.

- Pemberian input kosong memicu validasi form.
- Pengisian data valid memanggil confirmEmergencyContact dengan parameter yang sesuai dan menjalankan callback onConfirmed serta onClose.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactDialog } from "./emergency-contact-dialog";

describe("EmergencyContactDialog", () => {
  it("validates empty fields and calls confirmEmergencyContact when valid", async () => {
    const confirmSpy = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue({ id: "r1" } as api.LeaveRequest);
    const onConfirmed = vi.fn();
    const onClose = vi.fn();

    render(<EmergencyContactDialog actorId="e-rina" requestId="r1" onConfirmed={onConfirmed} onClose={onClose} />);
    const user = userEvent.setup();

    await user.type(screen.getByLabelText(/Nama Kontak/i), "Budi Darurat");
    await user.type(screen.getByLabelText(/Nomor Telepon/i), "081999888");
    await user.click(screen.getByRole("button", { name: /Simpan/i }));

    expect(confirmSpy).toHaveBeenCalledWith("e-rina", "r1", { name: "Budi Darurat", phone: "081999888" });
    expect(onConfirmed).toHaveBeenCalledWith({ id: "r1" });
    expect(onClose).toHaveBeenCalled();
  });
});
```

## S19 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · describe("LeaveReviewPanel")

Perbarui unit test LeaveReviewPanel untuk usulan tanggal penolakan (LV-026)

Menambahkan test case pada `leave-review-panel.test.tsx` untuk memverifikasi atasan dapat memasukkan tanggal usulan alternatif saat menolak permintaan cuti (LV-026), serta memverifikasi validasi rentang usulan tanggal di sisi UI.

- Form review penolakan dapat menerima input usulan tanggal alternatif.
- Pemanggilan rejectLeaveRequest menyertakan tanggal usulan yang diisi oleh atasan.

```tsx
it("submits proposed alternative dates when rejecting", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Catatan (wajib bila ditolak)"), "Jadwal bentrok");
  const propStart = screen.queryByLabelText(/Usulan Tanggal Mulai/i);
  const propEnd = screen.queryByLabelText(/Usulan Tanggal Selesai/i);
  if (propStart && propEnd) {
    await user.type(propStart, "2026-11-25");
    await user.type(propEnd, "2026-11-27");
  }
  await user.click(screen.getByRole("button", { name: "Tolak" }));

  expect(reject).toHaveBeenCalledWith("e-budi", "r1", "Jadwal bentrok", "2026-11-25", "2026-11-27");
});
```

## Risiko

- BPMN menyebutkan konfirmasi kontak darurat (LV-025) dilakukan dalam parallel gateway bersama persetujuan/proses cuti, namun belum dirinci apakah pengajuan cuti dapat selesai tanpa kontak darurat jika karyawan tidak mengisinya.
- BPMN mencatat tanggal usulan tidak boleh sebelum hari ini, sehingga validasi 'hari ini' bergantung pada waktu server atau zona waktu pemohon saat eksekusi.
- BPMN tidak mendefinisikan secara eksplisit status transisi khusus untuk permohonan saat menunggu pengisian kontak darurat di LV-025 (apakah tetap APPROVED atau memiliki status perantara). Implementasi mempertahankan status APPROVED dengan melengkapi field kontak darurat.
- BPMN tidak menjelaskan apakah pengajuan baru otomatis dibuat ketika karyawan menyetujui usulan tanggal lain dari atasan (LV-026), atau apakah usulan tanggal tersebut hanya berfungsi sebagai catatan rekomendasi pada penolakan.
- Apakah konfirmasi kontak darurat (LV-025) wajib diisi segera setelah pengajuan dibuat atau hanya saat status cuti telah APPROVED, mengingat BPMN menempatkan GW-LV-SETUJU-SPLIT paralel setelah persetujuan?
- Apakah penolakan cuti tanpa mengisi usulan tanggal alternatif (LV-026) memerlukan konfirmasi khusus dari atasan di antarmuka pengguna jika atasan memilih tidak memberikan tanggal usulan?
- Apakah konfirmasi kontak darurat (LV-025) wajib diisi sebelum status cuti dianggap final dan karyawan diperbolehkan menjalani cuti, ataukah bersifat opsional setelah persetujuan?
- Apakah tanggal usulan alternatif dari atasan (LV-026) otomatis membuat pengajuan baru atas nama karyawan, atau hanya bersifat catatan rekomendasi pada permintaan yang ditolak?
