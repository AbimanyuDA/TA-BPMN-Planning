# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_add_emergency_contact_and_proposed_dates.up.sql

Tambah kolom kontak darurat dan tanggal usulan pada tabel leave_requests

Menambahkan kolom emergency_contact_name, emergency_contact_phone untuk tugas LV-025, serta kolom proposed_start_date, proposed_end_date untuk tugas LV-026 pada tabel leave_requests, beserta batasan CHECK terkait validitas tanggal usulan.

- Migrasi 000003 berhasil dijalankan tanpa error pada skema yang sudah ada.
- Kolom emergency_contact_name dan emergency_contact_phone dapat menyimpan string kontak darurat.
- Kolom proposed_start_date dan proposed_end_date dapat bernilai NULL atau pasangan tanggal yang valid.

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

Rollback kolom kontak darurat dan tanggal usulan pada tabel leave_requests

Menghapus kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date jika migrasi di-rollback.

- Migrasi down berhasil dieksekusi dan mengembalikan struktur tabel leave_requests ke versi migrasi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_proposed_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS proposed_end_date;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL dan operasi simpan untuk mengakomodasi kontak darurat dan tanggal usulan

Memperbarui konstanta selectRequest dan fungsi SaveDecision atau pemindaian data agar mencakup kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date saat membaca atau menyimpan keputusan usulan tanggal dan konfirmasi kontak.

- selectRequest menyertakan kolom baru emergency_contact_* dan proposed_*.
- Store.SaveDecision berhasil menyimpan proposed_start_date dan proposed_end_date pada baris leave_requests.
- Tidak terjadi error pemindaian (scan) pada fungsi-fungsi pembacaan data permintaan cuti.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone,
       r.proposed_start_date, r.proposed_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui entitas domain, konstanta trace, dan method konfirmasi kontak darurat serta usulan tanggal

Tambahkan konstanta TraceConfirmEmergencyContact = "LV-025" dan TraceProposeDates = "LV-026". Perbarui struct LeaveRequest dengan field EmergencyContactName, EmergencyContactPhone, ProposedStartDate, ProposedEndDate (*time.Time). Tambahkan error sentinel ErrPastDate jika belum ada. Tambahkan method ConfirmEmergencyContact pada LeaveRequest (hanya pemilik/karyawan, nama dan telepon tidak boleh kosong) dan ProposeDates pada LeaveRequest (hanya atasan/manager, tanggal usulan tidak boleh sebelum hari ini (now), start <= end, durasi maksimal 30 hari).

- LeaveRequest memiliki field EmergencyContactName, EmergencyContactPhone, ProposedStartDate, ProposedEndDate.
- Method ConfirmEmergencyContact menolak jika bukan karyawan bersangkutan atau jika nama/telepon kosong.
- Method ProposeDates menolak jika bukan manager, tanggal usulan sebelum hari ini, end < start, atau durasi > 30 hari.

```go
const (
	TraceConfirmEmergencyContact = "LV-025"
	TraceProposeDates             = "LV-026"
)

var (
	ErrContactRequired = errors.New("nama dan nomor kontak darurat wajib diisi")
	ErrPastDate        = errors.New("tanggal usulan tidak boleh sebelum hari ini")
)

func (r *LeaveRequest) ConfirmEmergencyContact(actor Employee, name, phone string) error {
	if actor.Role != RoleEmployee || actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	name, phone = strings.TrimSpace(name), strings.TrimSpace(phone)
	if name == "" || phone == "" {
		return ErrContactRequired
	}
	r.EmergencyContactName = name
	r.EmergencyContactPhone = phone
	return nil
}

func (r *LeaveRequest) ProposeDates(actor Employee, start, end time.Time, now time.Time) error {
	if actor.Role != RoleManager {
		return ErrForbidden
	}
	today := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())
	if start.Before(today) {
		return ErrPastDate
	}
	if end.Before(start) {
		return ErrInvalidDates
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return ErrTooLong
	}
	r.ProposedStartDate = &start
	r.ProposedEndDate = &end
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method ConfirmEmergencyContact dan ProposeDates pada application Service

Definisikan DTO input ConfirmEmergencyContactInput (Name, Phone string) dan ProposeDatesInput (StartDate, EndDate string). Implementasikan fungsi ConfirmEmergencyContact(ctx, actorID, requestID, input) dan ProposeDates(ctx, actorID, requestID, input) pada Service yang memuat request, memanggil domain logic terkait, dan menyimpannya melalui Store beserta trace LV-025 atau LV-026.

- Service.ConfirmEmergencyContact berhasil memvalidasi aktor dan menyimpan perubahan kontak darurat dengan trace LV-025.
- Service.ProposeDates memvalidasi format tanggal usulan dan menyimpan tanggal usulan dengan trace LV-026.

```go
type ConfirmEmergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

type ProposeDatesInput struct {
	StartDate string `json:"start_date"`
	EndDate   string `json:"end_date"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, requestID string, in ConfirmEmergencyContactInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.ConfirmEmergencyContact(actor, in.Name, in.Phone); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.SaveEmergencyContact(ctx, req, domain.TraceConfirmEmergencyContact)
}

func (s Service) ProposeDates(ctx context.Context, actorID, requestID string, in ProposeDatesInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil {
		return domain.LeaveRequest{}, ErrBadDate
	}
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.ProposeDates(actor, start, end, s.Now()); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.SaveProposedDates(ctx, req, domain.TraceProposeDates)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan route endpoint dan tambahkan handler untuk konfirmasi kontak darurat dan usulan tanggal

Di method Register(mux *http.ServeMux), daftarkan 'POST /api/v1/leave-requests/{id}/emergency-contact' ke h.confirmEmergencyContact dan 'POST /api/v1/leave-requests/{id}/propose-dates' ke h.proposeDates. Implementasikan kedua method handler tersebut untuk membaca actor, mendecode body request, memanggil service use case, dan mengembalikan response JSON.

- POST /api/v1/leave-requests/{id}/emergency-contact memanggil Service.ConfirmEmergencyContact dan mengembalikan status 200 OK beserta data yang diperbarui.
- POST /api/v1/leave-requests/{id}/propose-dates memanggil Service.ProposeDates dan mengembalikan status 200 OK beserta data yang diperbarui.
- Mengembalikan format error RFC 7807/problem JSON jika validasi atau aktor tidak sesuai.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergencyContact) // LV-025
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/propose-dates", h.proposeDates)             // LV-026
}

func (h Handler) confirmEmergencyContact(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.ConfirmEmergencyContactInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) proposeDates(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.ProposeDatesInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.ProposeDates(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Perbarui type LeaveRequest dan tambahkan client API untuk kontak darurat serta usulan tanggal

Perbarui interface LeaveRequest dengan field emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date. Tambahkan fungsi confirmEmergencyContact(actorId, requestId, input) dan proposeDates(actorId, requestId, input) yang memanggil endpoint backend yang sesuai.

- Interface LeaveRequest mencakup emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date.
- Fungsi confirmEmergencyContact memanggil POST /leave-requests/${requestId}/emergency-contact dengan header aktor dan payload yang sesuai.
- Fungsi proposeDates memanggil POST /leave-requests/${requestId}/propose-dates dengan header aktor dan payload yang sesuai.

```tsx
export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: string;
  reviewer_id?: string;
  review_note?: string;
  created_at: string;
  decided_at?: string;
  emergency_contact_name: string;
  emergency_contact_phone: string;
  proposed_start_date?: string | null;
  proposed_end_date?: string | null;
}

/** LV-025 Konfirmasi kontak darurat */
export function confirmEmergencyContact(actorId: string, requestId: string, input: { name: string; phone: string }): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-026 Usulkan tanggal lain */
export function proposeDates(actorId: string, requestId: string, input: { start_date: string; end_date: string }): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/propose-dates`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] CREATE frontend/features/leave/leave-emergency-contact-modal.tsx · LeaveEmergencyContactModal

Buat komponen modal konfirmasi kontak darurat (LV-025)

Buat komponen modal atau dialog bagi karyawan untuk mengisi nama dan nomor telepon kontak darurat saat permintaan cuti telah disetujui (GW-LV-SETUJU-SPLIT / LV-025) namun belum memiliki kontak darurat. Form memanggil confirmEmergencyContact(actorId, requestId, { name, phone }).

- Menampilkan form input nama dan nomor telepon kontak darurat.
- Memanggil fungsi confirmEmergencyContact dari lib/api.ts dengan payload name dan phone.
- Menampilkan pesan error jika request gagal.
- Memanggil callback onConfirmed saat submit berhasil.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { confirmEmergencyContact, type LeaveRequest, APIError } from "@/lib/api";

interface EmergencyModalProps {
  actorId: string;
  request: LeaveRequest;
  onConfirmed: (updated: LeaveRequest) => void;
  onClose: () => void;
}

export function LeaveEmergencyContactModal({ actorId, request, onConfirmed, onClose }: EmergencyModalProps) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await confirmEmergencyContact(actorId, request.id, { name, phone });
      onConfirmed(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan kontak darurat.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-labelledby="modal-title" aria-modal="true">
      <div className="leave-card leave-modal">
        <h2 id="modal-title">Konfirmasi kontak darurat</h2>
        <p className="leave-muted">Isi nama dan nomor telepon yang bisa dihubungi selama cuti.</p>
        {error && <p className="leave-error" role="alert">{error}</p>}
        <form onSubmit={submit} className="leave-form">
          <label>
            Nama kontak
            <input required value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label>
            Nomor telepon
            <input required type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} />
          </label>
          <div className="leave-modal__actions">
            <button type="button" className="leave-button leave-button--secondary" onClick={onClose} disabled={submitting}>Batal</button>
            <button type="submit" className="leave-button" disabled={submitting}>{submitting ? "Menyimpan..." : "Simpan"}</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui panel review dengan opsi usulkan tanggal lain saat menolak cuti (LV-026)

Tambahkan opsi/checkbox bagi Atasan 'Usulkan tanggal lain' saat melakukan review penolakan cuti (GW-LV-TOLAK-SPLIT / LV-026). Jika dipilih, sediakan input tanggal mulai usulan dan tanggal selesai usulan. Validasi tanggal tidak boleh sebelum hari ini dan maksimal 30 hari. Saat penolakan dikirim, simpan usulan tanggal menggunakan fungsi proposeDates.

- Atasan dapat mencentang opsi untuk mengusulkan tanggal lain saat menolak permohonan cuti.
- Field tanggal mulai dan selesai usulan ditampilkan jika opsi dipilih.
- Validasi input tanggal usulan tidak boleh sebelum hari ini dan tanggal selesai tidak boleh sebelum mulai.
- Memanggil rejectLeaveRequest dan proposeDates saat form disubmit.

```tsx
const [proposeDate, setProposeDate] = useState(false);
const [propStart, setPropStart] = useState("");
const [propEnd, setPropEnd] = useState("");

// di dalam fungsi decide:
if (decision === "reject" && proposeDate) {
  const today = new Date().toISOString().slice(0, 10);
  if (propStart < today) {
    setError("Tanggal usulan tidak boleh sebelum hari ini.");
    return;
  }
  if (propEnd < propStart) {
    setError("Tanggal usulan selesai tidak boleh sebelum tanggal mulai.");
    return;
  }
}
// jika valid dan proposeDate aktif setelah rejectLeaveRequest:
const decided = await rejectLeaveRequest(actorId, request.id, note);
if (proposeDate && propStart && propEnd) {
  await proposeDates(actorId, request.id, { start_date: propStart, end_date: propEnd });
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi kontak darurat, usulan tanggal lain, dan tombol konfirmasi kontak darurat

Perbarui tabel LeaveList untuk menampilkan kolom atau info kontak darurat (nama dan telepon) dan usulan tanggal lain jika ada (proposed_start_date & proposed_end_date). Tambahkan tombol 'Isi Kontak Darurat' pada permintaan milik karyawan yang statusnya APPROVED tetapi belum mengisi emergency_contact_phone.

- Usulan tanggal ditampilkan pada baris tabel jika ada proposed_start_date dan proposed_end_date.
- Nama dan telepon kontak darurat ditampilkan jika sudah diisi.
- Tombol 'Isi Kontak Darurat' muncul untuk permohonan APPROVED yang belum memiliki kontak darurat.

```tsx
interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee: boolean;
  onConfirmContact?: (request: LeaveRequest) => void;
}

// di dalam row rendering:
<td className="leave-muted">
  {r.reviewNote || "—"}
  {r.proposed_start_date && r.proposed_end_date && (
    <div className="leave-proposed-dates">
      Usulan: {formatRange(r.proposed_start_date, r.proposed_end_date)}
    </div>
  )}
  {r.emergency_contact_name && (
    <div className="leave-contact-info">
      Kontak: {r.emergency_contact_name} ({r.emergency_contact_phone})
    </div>
  )}
  {r.status === "APPROVED" && !r.emergency_contact_phone && onConfirmContact && (
    <button type="button" className="leave-button leave-button--small" onClick={() => onConfirmContact(r)}>
      Isi Kontak Darurat
    </button>
  )}
</td>
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveEmergencyContactModal ke dalam LeaveWorkspace

Tambahkan state selectedRequestForContact pada LeaveWorkspace untuk menampilkan LeaveEmergencyContactModal ketika karyawan mengklik tombol konfirmasi kontak darurat. Panggil reload setelah konfirmasi berhasil.

- Modal konfirmasi kontak darurat muncul saat request dipilih untuk diisi kontaknya.
- Daftar permintaan cuti di-reload setelah pengisian kontak darurat berhasil.

```tsx
const [contactModalRequest, setContactModalRequest] = useState<LeaveRequest | null>(null);

// saat render:
<LeaveList
  title={manager ? "Semua permintaan" : "Permintaan saya"}
  requests={requests}
  showEmployee={manager}
  onConfirmContact={!manager ? (req) => setContactModalRequest(req) : undefined}
/>

{contactModalRequest && (
  <LeaveEmergencyContactModal
    actorId={actor.id}
    request={contactModalRequest}
    onConfirmed={() => {
      setContactModalRequest(null);
      reload();
    }}
    onClose={() => setContactModalRequest(null)}
  />
)}
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan style CSS untuk modal kontak darurat dan tanggal usulan

Tambahkan class CSS untuk backdrop modal (.leave-modal-backdrop), kontainer modal (.leave-modal), tombol sekunder dan tombol kecil (.leave-button--secondary, .leave-button--small), teks kontak darurat (.leave-contact-info), dan teks tanggal usulan (.leave-proposed-dates).

- Modal dialog tampil di tengah layar dengan latar semi-transparan.
- Tombol kecil dan tombol aksi modal memiliki gaya visual yang sesuai dengan palet aplikasi.
- Teks tanggal usulan dan info kontak darurat tampil rapi di dalam tabel permintaan cuti.

```css
.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space);
  z-index: 100;
}

.leave-modal {
  width: 100%;
  max-width: 440px;
  background: var(--color-surface);
  border-radius: var(--radius);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.15);
}

.leave-modal__actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 8px;
}

.leave-button--secondary {
  background: transparent;
  color: var(--color-ink);
  border: 1px solid var(--color-line);
}

.leave-button--small {
  padding: 4px 12px;
  font-size: 0.8125rem;
  margin-top: 6px;
}

.leave-proposed-dates,
.leave-contact-info {
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
  margin-top: 4px;
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestLeaveRequest_ConfirmEmergencyContact

Tambah unit test untuk ConfirmEmergencyContact dan ProposeDates pada domain

Menambahkan pengujian domain untuk fungsi ConfirmEmergencyContact (LV-025) dan ProposeDates (LV-026). Uji skenario sukses pengisian kontak darurat oleh pemilik cuti, penolakan jika dilakukan bukan oleh pemilik atau aktor bukan karyawan (ErrForbidden), dan jika nama/nomor telepon kosong (ErrContactRequired). Uji skenario sukses usulan tanggal lain oleh manager, penolakan jika dilakukan bukan oleh manager (ErrForbidden), usulan tanggal lampau/sebelum hari ini (ErrPastDate), tanggal selesai sebelum tanggal mulai (ErrInvalidDates), serta rentang melebihi batas maksimal 30 hari (ErrTooLong).

- TestConfirmEmergencyContact memvalidasi bahwa hanya pemilik berstatus RoleEmployee yang dapat mengisi kontak darurat, string kosong ditolak dengan ErrContactRequired, dan kontak valid tersimpan pada entitas.
- TestProposeDates memvalidasi bahwa hanya RoleManager yang dapat mengusulkan tanggal, tanggal sebelum now ditolak dengan ErrPastDate, tanggal terbalik ditolak dengan ErrInvalidDates, tanggal melebihi 30 hari ditolak dengan ErrTooLong, dan tanggal valid tersimpan.
- `go test ./backend/internal/leave/domain/...` lolos tanpa error.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara", now)
	if err := req.ConfirmEmergencyContact(budi, "Darurat", "08123"); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	if err := req.ConfirmEmergencyContact(rina, "", "08123"); !errors.Is(err, ErrContactRequired) {
		t.Fatalf("want ErrContactRequired, got %v", err)
	}
	if err := req.ConfirmEmergencyContact(rina, "Darurat", "08123"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.EmergencyContactName != "Darurat" || req.EmergencyContactPhone != "08123" {
		t.Fatalf("unexpected contact: %+v", req)
	}
}

func TestProposeDates(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara", now)
	if err := req.ProposeDates(rina, day(18), day(20), now); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	if err := req.ProposeDates(budi, day(5), day(7), now); !errors.Is(err, ErrPastDate) {
		t.Fatalf("want ErrPastDate, got %v", err)
	}
	if err := req.ProposeDates(budi, day(20), day(18), now); !errors.Is(err, ErrInvalidDates) {
		t.Fatalf("want ErrInvalidDates, got %v", err)
	}
	if err := req.ProposeDates(budi, day(18), day(18).AddDate(0, 0, MaxDays), now); !errors.Is(err, ErrTooLong) {
		t.Fatalf("want ErrTooLong, got %v", err)
	}
	if err := req.ProposeDates(budi, day(20), day(22), now); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Tambahkan method test double SaveEmergencyContact dan SaveProposedDates pada in-memory store

Menambahkan implementasi SaveEmergencyContact(ctx, req, trace) dan SaveProposedDates(ctx, req, trace) pada leavetest.Store agar sesuai dengan antarmuka yang dipanggil oleh application Service. Method menyimpan instance LeaveRequest yang diperbarui ke dalam map Saved dan menambahkan catatan Event ke dalam Log.

- leavetest.Store mengimplementasikan SaveEmergencyContact dan SaveProposedDates.
- Event dengan trace LV-025 dan LV-026 tercatat di store.Log saat method tersebut dipanggil.

```go
func (s *Store) SaveEmergencyContact(_ context.Context, r domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	if s.FailWithConflict {
		return domain.LeaveRequest{}, domain.ErrConflict
	}
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return r, nil
}

func (s *Store) SaveProposedDates(_ context.Context, r domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	if s.FailWithConflict {
		return domain.LeaveRequest{}, domain.ErrConflict
	}
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return r, nil
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestService_ConfirmEmergencyContact_And_ProposeDates

Tambah unit test service untuk ConfirmEmergencyContact dan ProposeDates

Menambahkan pengujian di application service untuk method ConfirmEmergencyContact dan ProposeDates. Verifikasi parsing format tanggal YYYY-MM-DD (menghasilkan ErrBadDate jika format salah), pencatatan trace event 'LV-025' dan 'LV-026', serta verifikasi pemanggilan aktor dan penyimpanan data ke store.

- ConfirmEmergencyContact berhasil menyimpan nama & nomor darurat dan mencatat trace domain.TraceConfirmEmergencyContact (LV-025).
- ProposeDates menghasilkan ErrBadDate jika format tanggal salah, dan jika valid mencatat trace domain.TraceProposeDates (LV-026).
- `go test ./backend/internal/leave/application/...` berjalan sukses.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	store := leavetest.NewStore()
	s := service(store)
	req, _ := s.Submit(context.Background(), "e-rina", input)

	updated, err := s.ConfirmEmergencyContact(context.Background(), "e-rina", req.ID, ConfirmEmergencyContactInput{Name: "Ayah", Phone: "08111"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if updated.EmergencyContactName != "Ayah" || len(store.Log) != 2 || store.Log[1].Trace != domain.TraceConfirmEmergencyContact {
		t.Fatalf("unexpected log or result: %+v %+v", updated, store.Log)
	}
}

func TestProposeDates(t *testing.T) {
	store := leavetest.NewStore()
	s := service(store)
	req, _ := s.Submit(context.Background(), "e-rina", input)

	_, err := s.ProposeDates(context.Background(), "e-budi", req.ID, ProposeDatesInput{StartDate: "invalid", EndDate: "2026-11-25"})
	if !errors.Is(err, ErrBadDate) {
		t.Fatalf("want ErrBadDate, got %v", err)
	}

	updated, err := s.ProposeDates(context.Background(), "e-budi", req.ID, ProposeDatesInput{StartDate: "2026-11-20", EndDate: "2026-11-22"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if updated.ProposedStartDate == nil || store.Log[1].Trace != domain.TraceProposeDates {
		t.Fatalf("want LV-026 event, got %+v", store.Log)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestEmergencyContactAndProposeDatesEndpoints

Tambah endpoint HTTP integration test untuk konfirmasi kontak darurat dan usulan tanggal

Menambahkan pengujian endpoint HTTP POST /api/v1/leave-requests/{id}/emergency-contact dan POST /api/v1/leave-requests/{id}/propose-dates pada Handler. Verifikasi status HTTP 200 OK saat input valid, penerusan header X-Actor-Id, struktur response JSON body data, serta pencatatan audit trace event di store.

- Endpoint POST /api/v1/leave-requests/{id}/emergency-contact merespons 200 OK dengan data emergency_contact_name dan phone yang diperbarui.
- Endpoint POST /api/v1/leave-requests/{id}/propose-dates merespons 200 OK dengan data proposed_start_date dan proposed_end_date.
- `go test ./backend/internal/leave/adapter/http/...` lolos pengujian.

```go
func TestEmergencyContactAndProposeDatesEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated { t.Fatalf("submit: %d", code) }
	id := body["data"].(map[string]any)["id"].(string)

	contactPayload := `{"name":"Keluarga","phone":"0812345"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", contactPayload)
	if code != http.StatusOK || body["data"].(map[string]any)["emergency_contact_name"] != "Keluarga" {
		t.Fatalf("confirm emergency: %d %v", code, body)
	}

	proposePayload := `{"start_date":"2026-11-20","end_date":"2026-11-22"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/propose-dates", "e-budi", proposePayload)
	if code != http.StatusOK || body["data"].(map[string]any)["proposed_start_date"] == nil {
		t.Fatalf("propose dates: %d %v", code, body)
	}
}
```

## S17 [test] MODIFY frontend/lib/api.test.ts · api

Tambah unit test API client untuk confirmEmergencyContact dan proposeDates

Menambahkan unit test pada frontend/lib/api.test.ts untuk fungsi client confirmEmergencyContact dan proposeDates. Memastikan endpoint url yang dipanggil sesuai, metode request adalah POST, header X-Actor-Id terkirim, payload body JSON dikirim dengan benar, dan data hasil balasan dikembalikan.

- confirmEmergencyContact memanggil POST /api/v1/leave-requests/{id}/emergency-contact dengan header X-Actor-Id dan body JSON { name, phone }.
- proposeDates memanggil POST /api/v1/leave-requests/{id}/propose-dates dengan header X-Actor-Id dan body JSON { start_date, end_date }.
- Semua pengujian pada `frontend/lib/api.test.ts` berhasil lolos vitest.

```ts
it("calls confirmEmergencyContact with actor and payload", async () => {
  const fetchMock = reply(200, { data: { id: "r1", emergency_contact_name: "Budi", emergency_contact_phone: "0812" } });
  const res = await confirmEmergencyContact("e-rina", "r1", { name: "Budi", phone: "0812" });
  expect(res.emergency_contact_name).toBe("Budi");
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/emergency-contact");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-rina");
});

it("calls proposeDates with actor and proposed date range", async () => {
  const fetchMock = reply(200, { data: { id: "r1", proposed_start_date: "2026-11-20", proposed_end_date: "2026-11-22" } });
  const res = await proposeDates("e-budi", "r1", { start_date: "2026-11-20", end_date: "2026-11-22" });
  expect(res.proposed_start_date).toBe("2026-11-20");
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/propose-dates");
  expect(init.method).toBe("POST");
});
```

## S18 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui pengujian LeaveReviewPanel untuk mengakomodasi opsi usul tanggal lain

Menambahkan test case pada frontend/features/leave/leave-review-panel.test.tsx saat atasan memilih opsi 'Usulkan tanggal lain' saat menolak cuti. Uji bahwa tanggal usulan yang sebelum hari ini dicegah dan menampilkan pesan error, serta ketika tanggal valid diisi, memanggil rejectLeaveRequest dan proposeDates.

- Test memastikan bahwa input usulan tanggal ditampilkan saat checkbox usul tanggal dicentang.
- Saat formulir penolakan dikirim bersama usulan tanggal, fungsi rejectLeaveRequest dan proposeDates dipanggil dengan parameter yang tepat.
- Semua test pada `frontend/features/leave/leave-review-panel.test.tsx` lulus pengujian.

```tsx
it("proposes alternate dates when rejecting if option is checked", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
  const propose = vi.spyOn(api, "proposeDates").mockResolvedValue({ ...base, status: "REJECTED", proposed_start_date: "2026-11-25", proposed_end_date: "2026-11-27" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Catatan (wajib bila ditolak)"), "Jadwal bentrok");
  const proposeCheckbox = screen.getByRole("checkbox", { name: /usulkan tanggal lain/i });
  await user.click(proposeCheckbox);

  await user.type(screen.getByLabelText(/tanggal usulan mulai/i), "2026-11-25");
  await user.type(screen.getByLabelText(/tanggal usulan selesai/i), "2026-11-27");
  await user.click(screen.getByRole("button", { name: "Tolak" }));

  expect(reject).toHaveBeenCalledWith("e-budi", "r1", "Jadwal bentrok");
  expect(propose).toHaveBeenCalledWith("e-budi", "r1", { start_date: "2026-11-25", end_date: "2026-11-27" });
  expect(onDecided).toHaveBeenCalled();
});
```

## S19 [test] CREATE frontend/features/leave/leave-emergency-contact-modal.test.tsx

Buat unit test komponen LeaveEmergencyContactModal

Membuat pengujian komponen baru LeaveEmergencyContactModal (LV-025) menggunakan testing-library/react dan vitest. Uji rendering modal dengan judul 'Konfirmasi kontak darurat', validasi input nama dan nomor telepon, pemanggilan confirmEmergencyContact saat submit, dan callback onConfirmed dipanggil setelah request berhasil.

- File test baru frontend/features/leave/leave-emergency-contact-modal.test.tsx dibuat.
- Test memvalidasi input nama dan nomor telepon dikirim ke api.confirmEmergencyContact.
- onConfirmed dipanggil dengan data yang dikembalikan dari API.
- `npm test` atau `vitest run` berjalan sukses.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveEmergencyContactModal } from "./leave-emergency-contact-modal";

const baseReq: api.LeaveRequest = {
  id: "r1", employee_id: "e-rina", employee_name: "Rina",
  start_date: "2026-11-17", end_date: "2026-11-19", days: 3,
  reason: "Acara", status: "APPROVED", created_at: "2026-11-10",
  emergency_contact_name: "", emergency_contact_phone: ""
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveEmergencyContactModal", () => {
  it("submits name and phone to confirmEmergencyContact", async () => {
    const updated = { ...baseReq, emergency_contact_name: "Ibu", emergency_contact_phone: "081234" };
    const confirmSpy = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue(updated);
    const onConfirmed = vi.fn();
    const user = userEvent.setup();

    render(<LeaveEmergencyContactModal actorId="e-rina" request={baseReq} onConfirmed={onConfirmed} onClose={vi.fn()} />);
    await user.type(screen.getByLabelText(/nama kontak/i), "Ibu");
    await user.type(screen.getByLabelText(/nomor telepon/i), "081234");
    await user.click(screen.getByRole("button", { name: /simpan/i }));

    expect(confirmSpy).toHaveBeenCalledWith("e-rina", "r1", { name: "Ibu", phone: "081234" });
    expect(onConfirmed).toHaveBeenCalledWith(updated);
  });
});
```

## Risiko

- BPMN menyebutkan konfirmasi kontak darurat (LV-025) berjalan paralel setelah persetujuan, namun belum merinci apakah pengajuan tetap berstatus APPROVED atau membutuhkan sub-status/langkah penutupan khusus sebelum cuti berlaku.
- BPMN menyatakan tanggal usulan tidak boleh sebelum hari ini dan maksimal 30 hari; validasi 'hari ini' (CURRENT_DATE) dinamis idealnya ditangani di usecase/domain agar tidak mengganggu idempotensi atau pengujian tanggal di level DB.
- BPMN tidak menspesifikasikan apakah pengusulan tanggal lain (LV-026) dapat dikirim bersamaan dalam satu payload penolakan (LV-004/reject) atau dipanggil sebagai endpoint tersendiri setelah keputusan penolakan dicatat.
- BPMN tidak menjelaskan status cuti setelah kontak darurat dikonfirmasi (apakah tetap APPROVED atau beralih ke status lain).
- BPMN tidak menjelaskan apakah konfirmasi kontak darurat (LV-025) wajib diisi sebelum status cuti final, atau apakah cuti tetap sah walau karyawan belum sempat mengonfirmasi kontak darurat.
- BPMN tidak menjelaskan apakah atasan dapat mengusulkan tanggal lain secara independen tanpa menolak pengajuan atau apakah usulan tanggal tersebut wajib diberikan saat menolak.
- BPMN tidak menspesifikasikan apakah karyawan wajib mengisi kontak darurat sebelum status APPROVED dianggap aktif sepenuhnya atau apakah cuti tetap disetujui paralel sambil menunggu pengisian kontak darurat.
