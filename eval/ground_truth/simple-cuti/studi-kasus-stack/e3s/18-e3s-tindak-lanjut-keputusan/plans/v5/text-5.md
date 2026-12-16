# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_emergency_contact_and_proposed_dates.up.sql

Buat migrasi skema untuk kontak darurat dan usulan tanggal alternatif

Menambahkan kolom emergency_contact_name dan emergency_contact_phone (LV-025) serta proposed_start_date dan proposed_end_date (LV-026) pada tabel leave_requests beserta constraint validasinya (rentang usulan tanggal tidak melebihi 30 hari dan tidak sebelum tanggal pengajuan).

- Migrasi 000003_add_emergency_contact_and_proposed_dates.up.sql dapat dijalankan tanpa error pada skema PostgreSQL yang sudah ada.
- Kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date terbentuk pada tabel leave_requests.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT NOT NULL DEFAULT '',
    ADD COLUMN emergency_contact_phone TEXT NOT NULL DEFAULT '',
    ADD COLUMN proposed_start_date DATE,
    ADD COLUMN proposed_end_date DATE;

ALTER TABLE leave_requests
    ADD CONSTRAINT chk_leave_requests_proposed_dates
    CHECK (
        (proposed_start_date IS NULL AND proposed_end_date IS NULL) OR
        (proposed_start_date IS NOT NULL AND proposed_end_date IS NOT NULL AND proposed_end_date >= proposed_start_date AND (proposed_end_date - proposed_start_date + 1) BETWEEN 1 AND 30)
    );
```

## S2 [db] CREATE backend/migrations/000003_add_emergency_contact_and_proposed_dates.down.sql

Buat migrasi rollback untuk kontak darurat dan usulan tanggal

Menghapus kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date dari tabel leave_requests.

- Migrasi 000003_add_emergency_contact_and_proposed_dates.down.sql berhasil mengeksekusi rollback perubahan skema.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_leave_requests_proposed_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS proposed_end_date;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui query selectRequest, SaveDecision, dan tambahkan query UpdateEmergencyContact

Perbarui konstanta selectRequest agar memuat kolom emergency contact dan proposed dates. Sesuaikan SaveDecision untuk menyimpan usulan tanggal alternatif (proposed_start_date dan proposed_end_date) dari atasan saat menolak (LV-026). Tambahkan fungsi UpdateEmergencyContact untuk menyimpan kontak darurat (nama dan telepon) karyawan setelah persetujuan (LV-025).

- selectRequest menyertakan field kontak darurat dan tanggal usulan baru.
- UpdateEmergencyContact berhasil memperbarui field kontak darurat dan mencatat audit event.
- SaveDecision mampu menyimpan tanggal usulan (jika diisi) saat penolakan permohonan.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone, r.proposed_start_date, r.proposed_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) UpdateEmergencyContact(ctx context.Context, id, name, phone, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1 AND status = 'APPROVED'`, id, name, phone)
		if err != nil { return fmt.Errorf("update emergency contact: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, "system", trace, "APPROVED", map[string]string{"contact": name, "phone": phone})
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain LeaveRequest dan tambahkan trace ID serta konstanta error terkait LV-025 dan LV-026

Tambahkan konstanta TraceConfirmContact = "LV-025" dan TraceProposeDates = "LV-026". Tambahkan field EmergencyContactName, EmergencyContactPhone, ProposedStartDate (*time.Time), dan ProposedEndDate (*time.Time) pada struct LeaveRequest. Tambahkan error domain baru seperti ErrContactRequired dan ErrInvalidProposedDates jika validasi kontak atau rentang tanggal usulan tidak terpenuhi.

- Struct LeaveRequest memuat field kontak darurat dan tanggal usulan alternatif.
- Konstanta TraceConfirmContact bernilai 'LV-025' dan TraceProposeDates bernilai 'LV-026'.

```go
const (
	TraceSubmit         = "LV-001"
	TraceApprove        = "LV-003"
	TraceReject         = "LV-004"
	TraceConfirmContact = "LV-025"
	TraceProposeDates   = "LV-026"
)

var (
	ErrContactRequired      = errors.New("nama dan nomor telepon darurat wajib diisi")
	ErrInvalidProposedDates = errors.New("usulan tanggal tidak valid")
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
	EmergencyContactName  string     `json:"emergency_contact_name,omitempty"`
	EmergencyContactPhone string     `json:"emergency_contact_phone,omitempty"`
	ProposedStartDate     *time.Time `json:"proposed_start_date,omitempty"`
	ProposedEndDate       *time.Time `json:"proposed_end_date,omitempty"`
	CreatedAt             time.Time  `json:"created_at"`
	DecidedAt             *time.Time `json:"decided_at,omitempty"`
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method ConfirmEmergencyContact dan perbarui Review/Reject input pada Service

Perbarui interface Store pada application layer agar menyertakan UpdateEmergencyContact dan perbarui SaveDecision (atau method terkait review) untuk menerima usulan tanggal. Buat struct ConfirmContactInput dan RejectInput (atau sesuaikan ReviewInput dengan ProposedStartDate & ProposedEndDate). Implementasikan Service.ConfirmEmergencyContact untuk memvalidasi bahwa hanya pemilik pengajuan yang dapat mengisi kontak darurat, status harus APPROVED, nama dan nomor telepon tidak kosong, lalu panggil Store.UpdateEmergencyContact dengan TraceConfirmContact. Validasi usulan tanggal pada review penolakan agar tidak sebelum hari ini dan durasi 1..30 hari.

- Karyawan lain selain pemohon tidak dapat mengonfirmasi kontak darurat (mengembalikan ErrForbidden).
- Pengajuan cuti yang belum disetujui (status bukan APPROVED) tidak dapat dikonfirmasi kontak daruratnya (mengembalikan ErrConflict).
- Nama dan nomor kontak darurat wajib diisi, tidak boleh kosong.
- Store.UpdateEmergencyContact berhasil dipanggil saat validasi lolos.

```go
type ConfirmContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, requestID string, in ConfirmContactInput) error {
	if strings.TrimSpace(in.Name) == "" || strings.TrimSpace(in.Phone) == "" {
		return domain.ErrContactRequired
	}
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return err
	}
	if req.EmployeeID != actorID {
		return domain.ErrForbidden
	}
	if req.Status != domain.StatusApproved {
		return domain.ErrConflict
	}
	return s.Store.UpdateEmergencyContact(ctx, requestID, in.Name, in.Phone, domain.TraceConfirmContact)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambahkan endpoint POST /api/v1/leave-requests/{id}/emergency-contact dan sesuaikan handler reject

Daftarkan rute 'POST /api/v1/leave-requests/{id}/emergency-contact' pada method Register. Implementasikan method Handler.confirmContact untuk mendekode payload ConfirmContactInput, memanggil Service.ConfirmEmergencyContact, dan mengembalikan HTTP 200/204 atau pesan kesalahan yang sesuai. Sesuaikan handler reject untuk menerima proposed_start_date dan proposed_end_date opsional (LV-026).

- Request POST ke /api/v1/leave-requests/{id}/emergency-contact memanggil Service.ConfirmEmergencyContact dengan parameter yang benar.
- Mengembalikan status 200 OK saat kontak darurat berhasil disimpan.
- Mengembalikan format error standard (fail) saat terjadi kesalahan validasi atau otorisasi.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)               // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve) // LV-002 -> LV-003
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)   // LV-002 -> LV-004 (+ LV-026)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmContact) // LV-025
}

func (h Handler) confirmContact(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.ConfirmContactInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Kontak darurat berhasil disimpan"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · confirmEmergencyContact

Perbarui type LeaveRequest dan tambahkan client API untuk konfirmasi kontak darurat

Perbarui interface LeaveRequest di TypeScript dengan properti opsional emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date. Tambahkan fungsi API confirmEmergencyContact(actorId: string, id: string, input: { name: string; phone: string }) yang mengirim POST ke endpoint /leave-requests/${id}/emergency-contact. Perbarui juga fungsi penolakan rejectLeaveRequest agar mendukung usulan tanggal alternatif opsional.

- confirmEmergencyContact memanggil path `/leave-requests/${id}/emergency-contact` dengan metode POST.
- Tipe LeaveRequest mencakup atribut kontak darurat dan tanggal usulan baru.

```ts
export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "APPROVED" | "REJECTED";
  reviewer_id?: string;
  review_note?: string;
  emergency_contact_name?: string;
  emergency_contact_phone?: string;
  proposed_start_date?: string;
  proposed_end_date?: string;
  created_at: string;
  decided_at?: string;
}

/** LV-025 Konfirmasi kontak darurat */
export function confirmEmergencyContact(
  actorId: string,
  id: string,
  input: { name: string; phone: string }
): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambahkan opsi pengusulan tanggal alternatif saat penolakan cuti di ReviewItem

Perbarui ReviewItem agar saat meninjau permintaan, atasan dapat memilih untuk mengusulkan rentang tanggal alternatif (LV-026, NOTE-LV-026: tidak boleh sebelum hari ini dan maksimal 30 hari). Tambahkan field input proposedStartDate dan proposedEndDate opsional yang dikirimkan ke rejectLeaveRequest ketika atasan memilih menolak dan mengisi usulan tanggal.

- Form review penolakan memiliki opsi/input untuk mengisi rentang tanggal usulan alternatif (proposedStartDate dan proposedEndDate).
- Validasi input memastikan bahwa jika tanggal usulan diaktifkan, tanggal selesai usulan tidak boleh sebelum tanggal mulai usulan.
- Pemanggilan rejectLeaveRequest menyertakan parameter usulan tanggal ketika diisi.

```tsx
  const [proposeDates, setProposeDates] = useState(false);
  const [proposedStart, setProposedStart] = useState("");
  const [proposedEnd, setProposedEnd] = useState("");

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "reject" && proposeDates) {
      if (!proposedStart || !proposedEnd || proposedEnd < proposedStart) {
        setError("Rentang tanggal usulan tidak valid.");
        return;
      }
    }
    setBusy(true);
    try {
      const decided =
        decision === "approve"
          ? await approveLeaveRequest(actorId, request.id)
          : await rejectLeaveRequest(actorId, request.id, note, proposeDates ? { proposedStartDate: proposedStart, proposedEndDate: proposedEnd } : undefined);
      onDecided(decided);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
    } finally {
      setBusy(false);
    }
  }
```

## S9 [ui] CREATE frontend/features/leave/emergency-contact-dialog.tsx · EmergencyContactDialog

Buat komponen modal atau dialog konfirmasi kontak darurat untuk cuti yang disetujui

Buat komponen EmergencyContactDialog untuk menjalankan tugas LV-025 'Konfirmasi kontak darurat'. Dialog ini menerima request, actorId, dan callback onUpdated. Karyawan wajib mengisi nama dan nomor telepon darurat (NOTE-LV-025) sebelum mengirim form ke confirmEmergencyContact API.

- Dialog menampilkan input nama dan nomor telepon darurat yang wajib diisi.
- Menampilkan pesan error bila nama atau telepon kosong atau API gagal.
- Memanggil confirmEmergencyContact dan mentrigger reload data saat berhasil.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { confirmEmergencyContact, type LeaveRequest, APIError } from "@/lib/api";

interface EmergencyContactDialogProps {
  actorId: string;
  request: LeaveRequest;
  onUpdated: () => void;
  onClose: () => void;
}

export function EmergencyContactDialog({ actorId, request, onUpdated, onClose }: EmergencyContactDialogProps) {
  const [name, setName] = useState(request.emergency_contact_name || "");
  const [phone, setPhone] = useState(request.emergency_contact_phone || "");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim() || !phone.trim()) {
      setError("Nama dan nomor telepon darurat wajib diisi.");
      return;
    }
    setSubmitting(true);
    try {
      await confirmEmergencyContact(actorId, request.id, { name, phone });
      onUpdated();
      onClose();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan kontak darurat.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-modal="true">
      <div className="leave-card leave-modal">
        <h3>Konfirmasi Kontak Darurat</h3>
        <p className="leave-muted">Isi kontak yang dapat dihubungi selama cuti.</p>
        <form onSubmit={submit} className="leave-form">
          <label>
            Nama Kontak Darurat
            <input required value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label>
            Nomor Telepon
            <input required type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} />
          </label>
          {error && <p className="leave-error">{error}</p>}
          <div className="leave-modal__actions">
            <button type="button" className="leave-button leave-button--secondary" onClick={onClose}>Batal</button>
            <button type="submit" disabled={submitting} className="leave-button">Simpan Kontak</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi kontak darurat, usulan tanggal alternatif, serta tombol konfirmasi kontak darurat pada tabel permintaan cuti

Perbarui komponen LeaveList (dan baris tabelnya) untuk menampilkan informasi kontak darurat (emergency_contact_name, emergency_contact_phone) pada cuti yang disetujui dan usulan tanggal alternatif (proposed_start_date, proposed_end_date) pada cuti yang ditolak (LV-007, NOTE-LV-007). Jika cuti berstatus APPROVED dan kontak darurat belum diisi oleh karyawan yang sedang aktif, sediakan tombol/aksi untuk membuka dialog konfirmasi kontak darurat.

- Menampilkan usulan tanggal alternatif (proposed_start_date & proposed_end_date) pada status penolakan jika tersedia.
- Menampilkan detail kontak darurat jika telah terisi.
- Menampilkan tombol untuk mengisi kontak darurat jika status APPROVED dan kontak belum diisi.

```tsx
interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee?: boolean;
  actorId?: string;
  onConfirmContact?: (request: LeaveRequest) => void;
}

// Di dalam <td> Catatan atau kolom baru:
<td className="leave-muted">
  <div>{r.reviewNote || "—"}</div>
  {r.proposed_start_date && r.proposed_end_date && (
    <div className="leave-proposed-dates">
      Usulan tanggal lain: {formatRange(r.proposed_start_date, r.proposed_end_date)}
    </div>
  )}
  {r.status === "APPROVED" && !r.emergency_contact_name && onConfirmContact && (
    <button type="button" className="leave-link-button" onClick={() => onConfirmContact(r)}>
      Isi Kontak Darurat
    </button>
  )}
  {r.emergency_contact_name && (
    <div className="leave-contact-info">
      Kontak: {r.emergency_contact_name} ({r.emergency_contact_phone})
    </div>
  )}
</td>
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan dialog konfirmasi kontak darurat ke dalam LeaveWorkspace

Hubungkan state dialog konfirmasi kontak darurat di LeaveWorkspace. Teruskan callback onConfirmContact ke LeaveList dan tampilkan EmergencyContactDialog saat ada permintaan cuti yang dipilih untuk diisi kontak daruratnya, kemudian reload data setelah berhasil disimpan.

- State contactRequest menyimpan item cuti yang akan dikonfirmasi kontak daruratnya.
- EmergencyContactDialog muncul saat tombol isi kontak darurat diklik dari daftar.
- Memanggil reload data list setelah kontak darurat berhasil diperbarui.

```tsx
  const [contactRequest, setContactRequest] = useState<LeaveRequest | null>(null);

  // ... di dalam return
  <LeaveList
    title={manager ? "Semua permintaan" : "Permintaan saya"}
    requests={requests}
    showEmployee={manager}
    actorId={actor?.id}
    onConfirmContact={(req) => setContactRequest(req)}
  />
  {contactRequest && actor && (
    <EmergencyContactDialog
      actorId={actor.id}
      request={contactRequest}
      onUpdated={reload}
      onClose={() => setContactRequest(null)}
    />
  )}
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan styling untuk modal dialog kontak darurat dan informasi usulan tanggal

Tambahkan kelas styling CSS di frontend/features/leave/leave.css untuk modal backdrop (.leave-modal-backdrop), box modal (.leave-modal), aksi modal (.leave-modal__actions), tombol sekunder (.leave-button--secondary, .leave-link-button), serta penanda tanggal usulan (.leave-proposed-dates) dan info kontak (.leave-contact-info).

- Modal backdrop tampil fullscreen dengan background overlay transparan.
- Komponen modal dan tombol sekunder memiliki styling yang serasi dengan desain tema Simple Cuti.
- Link button dan informasi usulan tanggal tampil rapi di dalam tabel.

```css
.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: grid;
  place-items: center;
  padding: var(--space);
  z-index: 50;
}

.leave-modal {
  max-width: 480px;
  width: 100%;
}

.leave-modal__actions {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
  margin-top: 12px;
}

.leave-button--secondary {
  background: transparent;
  color: var(--color-ink-muted);
  border: 1px solid var(--color-line);
}

.leave-link-button {
  background: none;
  border: none;
  padding: 0;
  color: var(--color-accent);
  font-size: 0.8125rem;
  text-decoration: underline;
  cursor: pointer;
  margin-top: 4px;
  display: inline-block;
}

.leave-proposed-dates,
.leave-contact-info {
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
  margin-top: 4px;
}
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock Store leavetest untuk mendukung UpdateEmergencyContact dan usulan tanggal

Perbarui implementasi in-memory Store pada leavetest agar mengimplementasikan method UpdateEmergencyContact(ctx context.Context, id, name, phone, trace string) error. Method ini mencatat event ke Log dengan trace yang diberikan, memutakhirkan properti EmergencyContactName dan EmergencyContactPhone pada record saved id terkait jika statusnya APPROVED, atau mengembalikan domain.ErrConflict jika id tidak ditemukan / bukan APPROVED. Perbarui juga SaveDecision untuk menyimpan ProposedStartDate dan ProposedEndDate.

- leavetest.Store memenuhi interface Store yang dibutuhkan oleh application.Service
- Pemanggilan UpdateEmergencyContact menambahkan entri ke store.Log dengan trace yang sesuai dan memutakhirkan data kontak darurat
- Mengembalikan domain.ErrConflict jika status pengajuan bukan APPROVED atau FailWithConflict bernilai true

```go
func (s *Store) UpdateEmergencyContact(_ context.Context, id, name, phone, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok || r.Status != domain.StatusApproved {
		return domain.ErrConflict
	}
	r.EmergencyContactName = name
	r.EmergencyContactPhone = phone
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestConfirmEmergencyContact

Tambahkan pengujian unit Service.ConfirmEmergencyContact dan validasi usulan tanggal penolakan

Tambahkan unit test untuk method ConfirmEmergencyContact: menguji keberhasilan simpan kontak darurat oleh karyawan pemilik (LV-025) dengan trace LV-025, penolakan jika nama atau nomor telepon kosong (ErrContactRequired), penolakan jika aktor bukan pemilik pengajuan (ErrForbidden), dan penolakan jika status bukan APPROVED (ErrConflict). Tambahkan juga pengujian unit pada penolakan cuti yang menyertakan rentang proposed dates valid (LV-026) dan penolakan usulan tanggal tidak valid (melebihi 30 hari atau sebelum hari ini).

- TestConfirmEmergencyContact memvalidasi bahwa trace event LV-025 tercatat saat kontak darurat dikonfirmasi
- ConfirmEmergencyContact menolak aktor non-pemilik dengan domain.ErrForbidden
- ConfirmEmergencyContact menolak input kosong dengan domain.ErrContactRequired
- Pengujian penolakan dengan usulan tanggal di luar batas 30 hari atau sebelum hari ini mengembalikan domain.ErrInvalidProposedDates

```go
func TestConfirmEmergencyContact(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, _ := svc.Submit(context.Background(), "e-rina", input)
	_ = svc.Approve(context.Background(), "e-budi", got.ID)

	err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", got.ID, ConfirmContactInput{Name: "Bapak", Phone: "0812345678"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) != 3 || store.Log[2].Trace != domain.TraceConfirmContact {
		t.Fatalf("want TraceConfirmContact LV-025, got %+v", store.Log)
	}

	err = svc.ConfirmEmergencyContact(context.Background(), "e-dimas", got.ID, ConfirmContactInput{Name: "Ibu", Phone: "0812"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestEmergencyContactEndpoint

Tambahkan pengujian HTTP handler untuk konfirmasi kontak darurat dan penolakan dengan usulan tanggal

Tambahkan fungsi uji di handler_test.go untuk endpoint 'POST /api/v1/leave-requests/{id}/emergency-contact'. Uji skenario sukses (HTTP 200) saat karyawan pemilik mengirim nama dan nomor telepon darurat setelah cuti disetujui, dan verifikasi bahwa aktor yang tidak berhak menerima HTTP 403. Tambahkan juga pengujian endpoint penolakan 'POST /api/v1/leave-requests/{id}/reject' yang menyertakan proposed_start_date dan proposed_end_date.

- Endpoint POST /api/v1/leave-requests/{id}/emergency-contact mengembalikan HTTP 200 jika input valid dan aktor adalah pemilik pengajuan
- Endpoint POST /api/v1/leave-requests/{id}/emergency-contact mengembalikan HTTP 403 jika aktor bukan pemilik pengajuan
- TestSubmitThenApprove yang sudah ada tetap lolos tanpa regresi

```go
func TestConfirmEmergencyContactEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	payload := `{"name":"Keluarga","phone":"08123456789"}`
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", payload)
	if code != http.StatusOK {
		t.Fatalf("emergency contact: want 200, got %d", code)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-dimas", payload)
	if code != http.StatusForbidden {
		t.Fatalf("emergency contact forbidden: want 403, got %d", code)
	}
}
```

## S16 [test] MODIFY frontend/lib/api.test.ts · api

Tambahkan pengujian client API untuk confirmEmergencyContact dan rejectLeaveRequest dengan opsi tanggal usulan

Tambahkan test case pada api.test.ts untuk fungsi client confirmEmergencyContact(actorId, id, { name, phone }) guna memastikan method POST, path /leave-requests/${id}/emergency-contact, header X-Actor-Id, dan payload JSON terkirim dengan benar. Tambahkan pengujian pada rejectLeaveRequest yang memverifikasi bahwa opsional proposed dates disertakan dalam request body penolakan.

- confirmEmergencyContact memanggil URL '/api/v1/leave-requests/{id}/emergency-contact' dengan method POST, header X-Actor-Id, dan payload JSON yang sesuai
- rejectLeaveRequest mendukung parameter proposed dates opsional dan mengirimkannya ke body penolakan
- Semua pengujian unit di api.test.ts berjalan sukses

```ts
it("sends emergency contact confirmation", async () => {
  const fetchMock = reply(200, { message: "Kontak darurat berhasil disimpan" });

  const res = await confirmEmergencyContact("e-rina", "r1", { name: "Budi Santoso", phone: "0812345678" });

  expect(res).toEqual({ message: "Kontak darurat berhasil disimpan" });
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/emergency-contact");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-rina");
  expect(JSON.parse(init.body)).toEqual({ name: "Budi Santoso", phone: "0812345678" });
});
```

## S17 [test] CREATE frontend/features/leave/emergency-contact-dialog.test.tsx

Buat pengujian komponen EmergencyContactDialog

Buat unit test komponen EmergencyContactDialog menggunakan @testing-library/react dan vitest. Uji perenderan form input nama dan telepon darurat, penolakan submit jika salah satu kolom kosong dengan menampilkan pesan error validasi (NOTE-LV-025), pemanggilan fungsi API confirmEmergencyContact saat form diisi lengkap, dan pemanggilan callback onUpdated serta onClose saat berhasil disimpan.

- Komponen merender field Nama Kontak Darurat dan Nomor Telepon
- Form tidak memanggil API jika field nama atau nomor telepon kosong dan memunculkan pesan validasi
- Pemanggilan API berhasil memicu pemanggilan props onUpdated dan onClose

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactDialog } from "./emergency-contact-dialog";

afterEach(() => vi.restoreAllMocks());

describe("EmergencyContactDialog", () => {
  const req = { id: "r1", status: "APPROVED" } as api.LeaveRequest;

  it("submits contact details and calls onUpdated", async () => {
    const confirmSpy = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue({ message: "ok" });
    const onUpdated = vi.fn();
    const onClose = vi.fn();
    render(<EmergencyContactDialog actorId="e-rina" request={req} onUpdated={onUpdated} onClose={onClose} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Nama Kontak Darurat"), "Ayah");
    await user.type(screen.getByLabelText("Nomor Telepon"), "0811223344");
    await user.click(screen.getByRole("button", { name: "Simpan Kontak" }));

    expect(confirmSpy).toHaveBeenCalledWith("e-rina", "r1", { name: "Ayah", phone: "0811223344" });
    expect(onUpdated).toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });
});
```

## S18 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui pengujian LeaveReviewPanel untuk opsi pengusulan tanggal alternatif saat penolakan

Perbarui leave-review-panel.test.tsx dengan menambahkan skenario pengujian di mana atasan memilih untuk mengusulkan tanggal alternatif saat menolak pengajuan cuti (LV-026). Pastikan jika opsi pengusulan dipilih tetapi rentang tanggal kosong atau tidak valid (end date sebelum start date), validasi kesalahan dimunculkan dan penolakan tidak dikirimkan. Pastikan jika diisi dengan benar, rejectLeaveRequest dipanggil beserta parameter proposedStartDate dan proposedEndDate.

- Pengujian memverifikasi bahwa usulan tanggal opsional terkirim ke rejectLeaveRequest jika diaktifkan
- Pengujian memverifikasi bahwa penolakan tanpa usulan tanggal alternatif tetap bekerja seperti sebelumnya
- Semua pengujian pada leave-review-panel.test.tsx lulus tanpa error

```tsx
it("allows proposing alternative dates when rejecting", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Catatan (wajib bila ditolak)"), "Jadwal padat");
  const checkbox = screen.queryByLabelText(/Usulkan tanggal lain/i);
  if (checkbox) {
    await user.click(checkbox);
    await user.type(screen.getByLabelText(/Tanggal Mulai Usulan/i), "2026-12-01");
    await user.type(screen.getByLabelText(/Tanggal Selesai Usulan/i), "2026-12-03");
  }
  await user.click(screen.getByRole("button", { name: "Tolak" }));

  expect(reject).toHaveBeenCalledWith("e-budi", "r1", "Jadwal padat", expect.objectContaining({
    proposedStartDate: "2026-12-01",
    proposedEndDate: "2026-12-03"
  }));
});
```

## Risiko

- BPMN menyebutkan bahwa tanggal usulan pada LV-026 tidak boleh sebelum hari ini ('today'), namun validasi perbandingan dengan waktu saat ini (CURRENT_DATE) di level constraint CHECK basis data PostgreSQL dapat menyulitkan reproduktibilitas pengujian basis data tanpa kontrol mock waktu.
- BPMN tidak menspesifikasikan batas waktu pengisian kontak darurat setelah cuti disetujui, sehingga pengajuan yang disetujui dapat tetap berada tanpa kontak darurat jika karyawan tidak melengkapinya.
- BPMN tidak mengatur alur konfirmasi atau persetujuan lebih lanjut dari karyawan atas usulan tanggal alternatif dari atasan (LV-026).
- Apakah konfirmasi kontak darurat wajib diselesaikan sebelum cuti dianggap benar-benar final/selesai (LV-END), atau karyawan dapat menyusulnya kapan saja selama cuti berstatus APPROVED?
- Apakah karyawan dapat mengubah kontak darurat yang sudah tersimpan lebih dari satu kali jika terjadi pergantian nomor kontak?
- BPMN tidak mendefinisikan secara spesifik apakah pengajuan cuti berstatus APPROVED dapat dibatalkan jika karyawan tidak pernah mengisi kontak darurat (LV-025).
- BPMN tidak menjelaskan apakah karyawan harus memberikan persetujuan eksplisit terhadap usulan tanggal alternatif (LV-026) dari atasan atau harus mengajukan permohonan cuti baru secara manual.
