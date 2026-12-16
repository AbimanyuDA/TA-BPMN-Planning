# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_add_emergency_contact_and_proposed_dates.up.sql

Buat migrasi skema untuk kontak darurat dan usulan tanggal alternatif

Menambahkan kolom emergency_contact_name dan emergency_contact_phone (LV-025) serta proposed_start_date dan proposed_end_date (LV-026) pada tabel leave_requests beserta constraint validasi tanggal usulan (end_date >= start_date).

- Migrasi 000003_add_emergency_contact_and_proposed_dates.up.sql berhasil dieksekusi tanpa error terhadap schema migrasi 000002.
- Kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date tersedia pada tabel leave_requests.
- Constraint check_proposed_dates menolak baris jika hanya salah satu dari proposed_start_date atau proposed_end_date yang bernilai NOT NULL, atau jika proposed_end_date < proposed_start_date.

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

Menghapus kolom dan constraint yang ditambahkan oleh migrasi 000003.

- Migrasi down berhasil dieksekusi dan mengembalikan struktur tabel leave_requests ke kondisi migrasi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_proposed_dates,
    DROP COLUMN IF EXISTS proposed_end_date,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS emergency_contact_name;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri selectRequest dan mapper pembacaan leave_requests

Memperbarui konstanta query selectRequest dan fungsi scan di Store agar memetakan field emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date ke domain.LeaveRequest.

- Semua kueri pencarian (Get, List) membaca kolom baru tanpa error pemindaian (Scan) nil pointer atau missing column.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone, r.proposed_start_date, r.proposed_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`
```

## S4 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · SaveDecision

Perbarui SaveDecision dan tambahkan SaveEmergencyContact

Perbarui Store.SaveDecision untuk menyimpan proposed_start_date dan proposed_end_date saat status REJECTED dengan usulan tanggal lain (LV-026). Tambahkan method Store.SaveEmergencyContact untuk memperbarui emergency_contact_name dan emergency_contact_phone beserta pencatatan event audit/trace (LV-025).

- SaveEmergencyContact memperbarui data kontak darurat dan mencatat entri pada leave_events dalam satu transaksi.
- SaveEmergencyContact mengembalikan domain.ErrConflict jika status permohonan cuti bukan APPROVED atau id tidak ditemukan.
- SaveDecision dapat menyimpan proposed_start_date dan proposed_end_date saat permohonan ditolak dengan usulan alternatif.

```go
func (s Store) SaveEmergencyContact(ctx context.Context, id, name, phone, trace, actorID string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1 AND status = 'APPROVED'`, id, name, phone)
		if err != nil {
			return fmt.Errorf("save emergency contact: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "APPROVED", nil)
	})
}
```

## S5 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perluas struct LeaveRequest, konstan trace, dan validasi domain untuk kontak darurat dan tanggal usulan

Tambahkan konstanta TraceEmergencyContact ("LV-025") dan TraceProposeDates ("LV-026"). Tambahkan field EmergencyContactName, EmergencyContactPhone, ProposedStartDate (*time.Time), ProposedEndDate (*time.Time) ke domain.LeaveRequest. Buat fungsi helper/validasi domain ValidateEmergencyContact(name, phone string) error dan ValidateProposedDates(start, end time.Time, now time.Time) error yang memastikan nama dan no telepon tidak kosong, serta rentang tanggal usulan tidak sebelum hari ini, end >= start, dan durasi <= MaxDays (30 hari).

- LeaveRequest struct memuat EmergencyContactName, EmergencyContactPhone, ProposedStartDate, ProposedEndDate
- ValidateProposedDates menolak tanggal start sebelum hari ini atau durasi melebihi 30 hari
- TraceEmergencyContact bernilai LV-025 dan TraceProposeDates bernilai LV-026

```go
const (
	TraceSubmit           = "LV-001"
	TraceApprove          = "LV-003"
	TraceReject           = "LV-004"
	TraceEmergencyContact = "LV-025"
	TraceProposeDates     = "LV-026"
)

type LeaveRequest struct {
	// existing fields...
	EmergencyContactName  string     `json:"emergency_contact_name"`
	EmergencyContactPhone string     `json:"emergency_contact_phone"`
	ProposedStartDate     *time.Time `json:"proposed_start_date,omitempty"`
	ProposedEndDate       *time.Time `json:"proposed_end_date,omitempty"`
}

func ValidateProposedDates(start, end, now time.Time) error {
	today := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())
	if start.Before(today) || end.Before(start) {
		return ErrInvalidDates
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return ErrTooLong
	}
	return nil
}
```

## S6 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui interface Store dan tambahkan method usecase ConfirmEmergencyContact serta review dengan usulan tanggal

Perbarui interface Store di application agar memiliki method SaveEmergencyContact(ctx, id, name, phone, trace, actorID) dan perbarui SaveDecision untuk menerima parameter usulan tanggal opsional (proposedStart, proposedEnd *time.Time). Tambahkan method Service.ConfirmEmergencyContact(ctx, actorID, requestID, name, phone) untuk mengecek hak akses karyawan pemohon dan status APPROVED sebelum memanggil Store.SaveEmergencyContact. Perbarui Service.Review atau tambahkan penanganan proposed dates pada ReviewInput saat rejection.

- ConfirmEmergencyContact menolak jika aktor bukan pemilik pengajuan cuti
- ConfirmEmergencyContact menolak jika status pengajuan bukan APPROVED
- Data kontak darurat tersimpan dengan trace event LV-025

```go
type EmergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, id string, in EmergencyContactInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	in.Name = strings.TrimSpace(in.Name)
	in.Phone = strings.TrimSpace(in.Phone)
	if in.Name == "" || in.Phone == "" {
		return domain.ErrReasonRequired // atau bad request validation
	}
	req, err := s.Store.Find(ctx, id)
	if err != nil {
		return err
	}
	if req.EmployeeID != actor.ID {
		return domain.ErrForbidden
	}
	if req.Status != domain.StatusApproved {
		return domain.ErrConflict
	}
	return s.Store.SaveEmergencyContact(ctx, id, in.Name, in.Phone, domain.TraceEmergencyContact, actor.ID)
}
```

## S7 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP kontak darurat dan dukung proposed_dates pada penolakan

Daftarkan rute 'POST /api/v1/leave-requests/{id}/emergency-contact' pada mux di Handler.Register. Tambahkan method handler emergencyContact yang mendecode request body EmergencyContactInput, memanggil Service.ConfirmEmergencyContact, dan mengembalikan HTTP 200/204. Perbarui handler reject untuk membaca proposed_start_date dan proposed_end_date opsional dari body request jika atasan mengusulkan tanggal alternatif (LV-026).

- POST /api/v1/leave-requests/{id}/emergency-contact terdaftar pada routing
- Permintaan valid mengembalikan status 200 OK
- Body reject menerima field proposed_start_date dan proposed_end_date secara opsional

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.emergencyContact) // LV-025
}

func (h Handler) emergencyContact(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.EmergencyContactInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), id, in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]string{"status": "ok"})
}
```

## S8 [api] MODIFY frontend/lib/api.ts · confirmEmergencyContact

Perbarui tipe data dan tambahkan client fungsi API untuk kontak darurat dan tanggal usulan

Perbarui type LeaveRequest dengan menambahkan emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date. Perbarui RejectInput untuk memuat proposed_start_date?: string dan proposed_end_date?: string. Tambahkan fungsi confirmEmergencyContact(actorId: string, id: string, input: { name: string, phone: string }): Promise<{ status: string }> yang memanggil POST /leave-requests/${id}/emergency-contact.

- confirmEmergencyContact memanggil POST /leave-requests/${id}/emergency-contact dengan payload yang sesuai
- RejectInput mendukung field proposed_start_date dan proposed_end_date opsional
- LeaveRequest interface mendefinisikan field kontak darurat dan usulan tanggal

```typescript
export interface LeaveRequest {
  // existing fields...
  emergency_contact_name?: string;
  emergency_contact_phone?: string;
  proposed_start_date?: string | null;
  proposed_end_date?: string | null;
}

export interface RejectInput {
  note?: string;
  proposed_start_date?: string;
  proposed_end_date?: string;
}

/** LV-025 Konfirmasi kontak darurat */
export function confirmEmergencyContact(
  actorId: string,
  id: string,
  input: { name: string; phone: string }
): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

## S9 [ui] CREATE frontend/features/leave/leave-emergency-contact-modal.tsx · LeaveEmergencyContactModal

Buat komponen modal atau form konfirmasi kontak darurat (LV-025)

Buat komponen `LeaveEmergencyContactModal` untuk user task LV-025 ('Konfirmasi kontak darurat') di lane Karyawan. Komponen ini menampilkan form input untuk `name` (nama kontak) dan `phone` (nomor telepon). Saat disubmit, komponen memvalidasi bahwa kedua input terisi tidak kosong, lalu memanggil fungsi `confirmEmergencyContact(actorId, request.id, { name, phone })`. Setelah sukses, panggil callback `onSuccess()` dan tutup form/modal.

- Komponen merender field nama dan nomor telepon.
- Menolak submit jika salah satu field kosong dan menampilkan pesan error validasi.
- Memanggil confirmEmergencyContact dengan actorId dan request.id ketika form valid.
- Memanggil callback onSuccess setelah permintaan berhasil.

```tsx
"use client";

import { useState, FormEvent } from "react";
import { confirmEmergencyContact, type LeaveRequest, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  onSuccess: () => void;
  onCancel: () => void;
}

/** LV-025 Konfirmasi kontak darurat */
export function LeaveEmergencyContactModal({ actorId, request, onSuccess, onCancel }: Props) {
  const [name, setName] = useState(request.emergency_contact_name || "");
  const [phone, setPhone] = useState(request.emergency_contact_phone || "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim() || !phone.trim()) {
      setError("Nama dan nomor telepon kontak darurat wajib diisi.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await confirmEmergencyContact(actorId, request.id, { name: name.trim(), phone: phone.trim() });
      onSuccess();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan kontak darurat.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="emergency-title">
      <div className="leave-modal leave-card">
        <h3 id="emergency-title">Konfirmasi Kontak Darurat</h3>
        <p className="leave-muted">Isi nama dan nomor telepon yang bisa dihubungi selama cuti.</p>
        <form onSubmit={handleSubmit} className="leave-form">
          <label>
            Nama Kontak
            <input type="text" required value={name} onChange={(e) => setName(e.target.value)} disabled={busy} />
          </label>
          <label>
            Nomor Telepon
            <input type="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} disabled={busy} />
          </label>
          {error && <p role="alert" className="leave-error">{error}</p>}
          <div className="leave-modal__actions">
            <button type="button" className="leave-button leave-button--secondary" onClick={onCancel} disabled={busy}>Batal</button>
            <button type="submit" className="leave-button" disabled={busy}>{busy ? "Menyimpan..." : "Simpan Kontak"}</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui formulir penolakan di ReviewItem untuk mendukung usulan tanggal lain (LV-026)

Perbarui komponen `ReviewItem` agar saat atasan memutuskan penolakan (LV-004), tersedia opsi/bagian untuk mengusulkan rentang tanggal alternatif (`proposed_start_date` dan `proposed_end_date`) sesuai task LV-026. Lakukan validasi bahwa tanggal usulan tidak boleh sebelum hari ini, tanggal selesai >= tanggal mulai, dan durasi usulan maksimal 30 hari (kedua ujung dihitung). Sertakan parameter usulan tanggal ke pemanggilan `rejectLeaveRequest`.

- Atasan dapat mencentang opsi untuk mengusulkan tanggal alternatif saat menolak pengajuan cuti.
- Jika opsi usulan dicentang, input proposed_start_date dan proposed_end_date wajib diisi.
- Validasi memastikan tanggal usulan tidak sebelum hari ini dan rentang tidak lebih dari 30 hari.
- Pemanggilan rejectLeaveRequest mengirimkan proposed_start_date dan proposed_end_date bila diisi.

```tsx
function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  const [note, setNote] = useState("");
  const [proposeDates, setProposeDates] = useState(false);
  const [propStart, setPropStart] = useState("");
  const [propEnd, setPropEnd] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const noteId = `note-${request.id}`;

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "reject" && proposeDates) {
      if (!propStart || !propEnd) {
        setError("Pilih kedua tanggal usulan atau nonaktifkan usulan tanggal.");
        return;
      }
      const todayStr = new Date().toISOString().slice(0, 10);
      if (propStart < todayStr || propEnd < propStart) {
        setError("Tanggal usulan tidak boleh sebelum hari ini atau berakhir sebelum mulai.");
        return;
      }
      const diffDays = Math.round((new Date(propEnd).getTime() - new Date(propStart).getTime()) / (1000 * 3600 * 24)) + 1;
      if (diffDays > 30) {
        setError("Rentang tanggal usulan tidak boleh melebihi 30 hari.");
        return;
      }
    }
    setBusy(true);
    try {
      const decided =
        decision === "approve"
          ? await approveLeaveRequest(actorId, request.id)
          : await rejectLeaveRequest(actorId, request.id, {
              note: note.trim(),
              proposed_start_date: proposeDates ? propStart : undefined,
              proposed_end_date: proposeDates ? propEnd : undefined,
            });
      onDecided(decided);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
    } finally {
      setBusy(false);
    }
  }

  // ... existing UI with added checkbox and date inputs when proposeDates is checked
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi kontak darurat dan tanggal usulan pada daftar pengajuan cuti

Perbarui tabel `LeaveList` untuk menampilkan informasi kontak darurat (`emergency_contact_name` dan `emergency_contact_phone`) serta usulan tanggal alternatif (`proposed_start_date` dan `proposed_end_date`) jika ada pada permintaan cuti yang berstatus REJECTED. Untuk karyawan, jika pengajuan berstatus APPROVED namun kontak darurat belum terisi, sediakan tombol/indikator aksi untuk memicu pengisian kontak darurat.

- Kolom kontak darurat menampilkan nama dan nomor telepon bila telah terisi.
- Kolom catatan/usulan menampilkan tanggal usulan alternatif jika tersedia pada data pengajuan.
- Jika pengajuan APPROVED belum memiliki kontak darurat dan user adalah karyawan, tombol pengisian kontak darurat ditampilkan.

```tsx
export function LeaveList({ title, requests, showEmployee, onOpenEmergencyContact }: LeaveListProps & { onOpenEmergencyContact?: (req: LeaveRequest) => void }) {
  return (
    <section className="leave-card" aria-labelledby="leave-list-title">
      <h2 id="leave-list-title">{title}</h2>
      {requests.length === 0 ? (
        <p className="leave-muted">Belum ada permintaan cuti.</p>
      ) : (
        <div className="leave-table-wrap">
          <table className="leave-table">
            <thead>
              <tr>
                {showEmployee && <th scope="col">Karyawan</th>}
                <th scope="col">Tanggal</th>
                <th scope="col">Hari</th>
                <th scope="col">Status</th>
                <th scope="col">Catatan / Usulan</th>
                <th scope="col">Kontak Darurat</th>
              </tr>
            </thead>
            <tbody>
              {requests.map((r) => (
                <tr key={r.id}>
                  {showEmployee && <td>{r.employeeName}</td>}
                  <td>{formatRange(r.startDate, r.endDate)}</td>
                  <td>{r.days}</td>
                  <td>
                    <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                  </td>
                  <td>
                    <div>{r.reviewNote || "—"}</div>
                    {r.proposed_start_date && r.proposed_end_date && (
                      <small className="leave-proposed-dates">
                        Usulan: {formatRange(r.proposed_start_date, r.proposed_end_date)}
                      </small>
                    )}
                  </td>
                  <td>
                    {r.emergency_contact_name ? (
                      <span>{r.emergency_contact_name} ({r.emergency_contact_phone})</span>
                    ) : r.status === "APPROVED" && onOpenEmergencyContact ? (
                      <button type="button" className="leave-button leave-button--small" onClick={() => onOpenEmergencyContact(r)}>
                        Isi Kontak
                      </button>
                    ) : (
                      <span className="leave-muted">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
```

## S12 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan modal konfirmasi kontak darurat ke LeaveWorkspace

Perbarui `LeaveWorkspace` untuk mengelola state `selectedRequestForEmergency` saat karyawan perlu mengonfirmasi kontak darurat. Render `LeaveEmergencyContactModal` jika state tersebut aktif dan panggil fungsi reload data permintaan cuti ketika berhasil.

- Modal konfirmasi kontak darurat terbuka ketika tombol 'Isi Kontak' ditekan.
- Setelah kontak darurat disimpan, modal tertutup dan data pengajuan ter-refresh otomatis.

```tsx
export function LeaveWorkspace() {
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [actorId, setActorId] = useState("");
  const [requests, setRequests] = useState<LeaveRequest[]>([]);
  const [emergencyTarget, setEmergencyTarget] = useState<LeaveRequest | null>(null);
  const [error, setError] = useState<string | null>(null);

  // ...

  return (
    <main className="leave-page">
      {/* ... header and error alert */}
      {actor && (
        <div className="leave-grid">
          {manager ? (
            <LeaveReviewPanel actorId={actor.id} requests={requests} onDecided={reload} />
          ) : (
            <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
          )}
          <LeaveList
            title={manager ? "Semua permintaan" : "Permintaan saya"}
            requests={requests}
            showEmployee={manager}
            onOpenEmergencyContact={!manager ? (req) => setEmergencyTarget(req) : undefined}
          />
        </div>
      )}
      {emergencyTarget && (
        <LeaveEmergencyContactModal
          actorId={actorId}
          request={emergencyTarget}
          onSuccess={() => {
            setEmergencyTarget(null);
            reload();
          }}
          onCancel={() => setEmergencyTarget(null)}
        />
      )}
    </main>
  );
}
```

## S13 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya modal, usulan tanggal, dan tombol pendukung pada leave.css

Tambahkan aturan CSS untuk `.leave-modal-backdrop`, `.leave-modal`, `.leave-modal__actions`, `.leave-proposed-dates`, `.leave-button--secondary`, serta `.leave-button--small` untuk mengakomodasi tampilan modal kontak darurat (LV-025) dan info usulan tanggal (LV-026).

- Modal muncul di tengah layar dengan latar semi-transparan.
- Tombol sekunder dan tombol kecil memiliki ukuran dan warna yang sesuai panduan desain.
- Teks usulan tanggal alternatif tampil jelas dengan warna aksen.

```css
.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space);
  z-index: 50;
}

.leave-modal {
  width: 100%;
  max-width: 440px;
}

.leave-modal__actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 8px;
}

.leave-button--secondary {
  background: transparent;
  color: var(--color-ink-muted);
  border: 1px solid var(--color-line);
}

.leave-button--small {
  padding: 4px 12px;
  font-size: 0.75rem;
}

.leave-proposed-dates {
  display: block;
  color: var(--color-accent);
  font-weight: 500;
  margin-top: 4px;
}
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · SaveEmergencyContact

Implementasikan mock method SaveEmergencyContact pada leavetest.Store

Perbarui mock Store di test double leavetest agar mengimplementasikan method SaveEmergencyContact(ctx context.Context, id, name, phone, trace, actorID string) error sesuai kontrak interface application.Store yang baru. Simpan field emergency contact pada map Saved dan catat Event ke slice Log.

- leavetest.Store memenuhi interface application.Store yang baru.
- Pemanggilan SaveEmergencyContact memperbarui data kontak darurat di mock dan mencatat event trace.

```go
func (s *Store) SaveEmergencyContact(_ context.Context, id, name, phone, trace, actorID string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	if r.Status != domain.StatusApproved {
		return domain.ErrConflict
	}
	r.EmergencyContactName = name
	r.EmergencyContactPhone = phone
	s.Saved[id] = r
	s.Log = append(s.Log, Event{RequestID: id, Trace: trace})
	return nil
}
```

## S15 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestValidateProposedDates

Tambahkan unit test untuk validasi usulan tanggal (LV-026)

Tambahkan unit test TestValidateProposedDates pada domain layer untuk memverifikasi domain.ValidateProposedDates: rentang tanggal valid, usulan tanggal sebelum hari ini ditolak dengan ErrInvalidDates, tanggal berakhir sebelum tanggal mulai ditolak dengan ErrInvalidDates, dan rentang lebih dari 30 hari (kedua ujung dihitung) ditolak dengan ErrTooLong.

- TestValidateProposedDates lolos pengujian untuk skenario valid maupun invalid.
- Error yang dikembalikan sesuai dengan domain.ErrInvalidDates dan domain.ErrTooLong.

```go
func TestValidateProposedDates(t *testing.T) {
	cases := []struct {
		name       string
		start, end time.Time
		want       error
	}{
		{"valid 3 days", day(17), day(19), nil},
		{"start before today", day(9), day(12), ErrInvalidDates},
		{"end before start", day(19), day(17), ErrInvalidDates},
		{"longer than 30 days", day(10), day(10).AddDate(0, 0, MaxDays), ErrTooLong},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			if err := ValidateProposedDates(c.start, c.end, now); !errors.Is(err, c.want) {
				t.Fatalf("want %v, got %v", c.want, err)
			}
		})
	}
}
```

## S16 [test] MODIFY backend/internal/leave/application/service_test.go · TestConfirmEmergencyContact

Tambahkan unit test application service untuk konfirmasi kontak darurat (LV-025)

Tambahkan test TestConfirmEmergencyContact pada package application. Uji bahwa karyawan dapat mengonfirmasi kontak darurat setelah disetujui (APPROVED) dan tercatat event dengan TraceEmergencyContact ('LV-025'). Uji juga penolakan jika pemohon bukan pemilik pengajuan (ErrForbidden), status bukan APPROVED (ErrConflict), atau input nama/nomor telepon kosong.

- Karyawan pemilik request berstatus APPROVED berhasil menyimpan kontak darurat dengan trace LV-025.
- Aktor lain mendapatkan ErrForbidden.
- Status selain APPROVED menghasilkan error conflict.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)
	_ = store.SaveDecision(context.Background(), domain.LeaveRequest{ID: req.ID, EmployeeID: "e-rina", Status: domain.StatusApproved}, domain.TraceApprove)

	err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", req.ID, EmergencyContactInput{
		Name: "Budi Santoso", Phone: "08123456789",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) < 3 || store.Log[len(store.Log)-1].Trace != domain.TraceEmergencyContact {
		t.Fatalf("want LV-025 trace, got %+v", store.Log)
	}

	err = svc.ConfirmEmergencyContact(context.Background(), "e-dimas", req.ID, EmergencyContactInput{Name: "X", Phone: "123"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}
```

## S17 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestEmergencyContactEndpoint

Tambahkan HTTP handler test untuk endpoint konfirmasi kontak darurat

Tambahkan fungsi test TestEmergencyContactEndpoint di handler_test.go. Uji pemanggilan POST /api/v1/leave-requests/{id}/emergency-contact dengan payload nama dan telepon oleh aktor karyawan. Pastikan response code HTTP 200 OK dan log trace event mencatat LV-025.

- Endpoint POST /api/v1/leave-requests/{id}/emergency-contact mengembalikan 200 OK ketika request valid.
- Trace LV-025 tersimpan pada event log store.

```go
func TestEmergencyContactEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	bodyJSON := `{"name":"Keluarga","phone":"0811223344"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", bodyJSON)
	if code != http.StatusOK {
		t.Fatalf("emergency contact want 200, got %d: %v", code, body)
	}
	if len(store.Log) != 3 || store.Log[2].Trace != "LV-025" {
		t.Fatalf("expected trace LV-025 in log, got %+v", store.Log)
	}
}
```

## S18 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestSaveEmergencyContactAndProposedDates

Tambahkan integration test postgres store untuk kontak darurat dan usulan tanggal

Perbarui TestCreateDecideAndTrace atau tambahkan fungsi test baru TestSaveEmergencyContactAndProposedDates di store_test.go. Uji penyimpanan SaveDecision dengan proposed_start_date dan proposed_end_date pada penolakan (LV-026) dan SaveEmergencyContact (LV-025). Pastikan nilai terbaca kembali saat query Request() dan trace tercatat di tabel leave_events.

- Data kontak darurat tersimpan dan terbaca kembali dari database.
- Store.SaveEmergencyContact berhasil dan mencatat event trace LV-025 ke tabel leave_events.

```go
func TestSaveEmergencyContactAndProposedDates(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")
	budi, _ := store.Employee(ctx, "e-budi")

	req, _ := domain.NewRequest(rina, day(17), day(19), "Cuti", now)
	created, _ := store.Create(ctx, req, domain.TraceSubmit)
	approved, _ := domain.Decide(created, budi, domain.DecisionApprove, "", now)
	_ = store.SaveDecision(ctx, approved, domain.TraceApprove)

	err := store.SaveEmergencyContact(ctx, created.ID, "Ayah", "0812345", domain.TraceEmergencyContact, "e-rina")
	if err != nil {
		t.Fatalf("save emergency contact: %v", err)
	}
	loaded, _ := store.Request(ctx, created.ID)
	if loaded.EmergencyContactName != "Ayah" || loaded.EmergencyContactPhone != "0812345" {
		t.Fatalf("unexpected emergency contact: %+v", loaded)
	}
}
```

## S19 [test] MODIFY frontend/lib/api.test.ts · confirmEmergencyContact

Tambahkan unit test untuk client API confirmEmergencyContact dan usulan tanggal pada rejectLeaveRequest

Perbarui frontend/lib/api.test.ts untuk menguji pemanggilan fungsi confirmEmergencyContact (memverifikasi HTTP method POST, endpoint /api/v1/leave-requests/:id/emergency-contact, header X-Actor-Id, dan body JSON nama & telepon) serta pemanggilan rejectLeaveRequest dengan parameter proposed_start_date dan proposed_end_date.

- confirmEmergencyContact memanggil URL POST /api/v1/leave-requests/{id}/emergency-contact dengan payload dan header yang tepat.
- Test suite api.test.ts lolos secara menyeluruh.

```typescript
describe("confirmEmergencyContact", () => {
  it("sends POST to emergency contact endpoint with actor header and body", async () => {
    const fetchMock = reply(200, { status: "ok" });
    await confirmEmergencyContact("e-rina", "r1", { name: "Budi", phone: "08123456" });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/emergency-contact");
    expect(init.method).toBe("POST");
    expect(init.headers["X-Actor-Id"]).toBe("e-rina");
    expect(JSON.parse(init.body as string)).toEqual({ name: "Budi", phone: "08123456" });
  });
});
```

## S20 [test] CREATE frontend/features/leave/leave-emergency-contact-modal.test.tsx · LeaveEmergencyContactModal

Buat unit test komponen modal konfirmasi kontak darurat (LV-025)

Buat test suite untuk LeaveEmergencyContactModal. Uji validasi input kosong sebelum submit (menampilkan pesan kesalahan), pemanggilan API confirmEmergencyContact saat nama dan nomor telepon diisi, serta penanganan callback onSuccess dan onCancel.

- Modal menampilkan input nama dan nomor telepon.
- Form menolak submit jika salah satu input kosong.
- Pemanggilan API berhasil memicu callback onSuccess.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveEmergencyContactModal } from "./leave-emergency-contact-modal";

afterEach(() => vi.restoreAllMocks());

describe("LeaveEmergencyContactModal", () => {
  const req = { id: "r1", emergency_contact_name: "", emergency_contact_phone: "" } as api.LeaveRequest;

  it("submits contact details and calls onSuccess", async () => {
    const confirmSpy = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue({ status: "ok" });
    const onSuccess = vi.fn();
    render(<LeaveEmergencyContactModal actorId="e-rina" request={req} onSuccess={onSuccess} onCancel={vi.fn()} />);
    const user = userEvent.setup();

    await user.type(screen.getByLabelText("Nama Kontak"), "Ibu Rina");
    await user.type(screen.getByLabelText("Nomor Telepon"), "08123456789");
    await user.click(screen.getByRole("button", { name: "Simpan" }));

    expect(confirmSpy).toHaveBeenCalledWith("e-rina", "r1", { name: "Ibu Rina", phone: "08123456789" });
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

## S21 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui test ReviewPanel untuk mendukung penolakan dengan usulan tanggal lain (LV-026)

Perbarui skenario pengujian pada leave-review-panel.test.tsx untuk mencakup penolakan dengan mengaktifkan usulan tanggal lain. Uji bahwa tanggal usulan yang valid diteruskan ke rejectLeaveRequest, dan tanggal usulan yang melanggar aturan (misalnya durasi > 30 hari atau tanggal berakhir sebelum mulai) menampilkan pesan peringatan error validasi.

- Test memverifikasi data proposed_start_date dan proposed_end_date terkirim saat opsi usulan tanggal diaktifkan.
- Validasi input tanggal usulan memblokir submit yang salah dan menampilkan alert peringatan.

```tsx
it("submits rejection with proposed dates when enabled", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Catatan (wajib bila ditolak)"), "Jadwal padat");
  const checkbox = screen.queryByLabelText("Usulkan tanggal lain");
  if (checkbox) {
    await user.click(checkbox);
    await user.type(screen.getByLabelText("Usulan Mulai"), "2026-11-20");
    await user.type(screen.getByLabelText("Usulan Selesai"), "2026-11-22");
  }
  await user.click(screen.getByRole("button", { name: "Tolak" }));
  expect(reject).toHaveBeenCalledWith("e-budi", "r1", expect.objectContaining({
    note: "Jadwal padat",
    proposed_start_date: "2026-11-20",
    proposed_end_date: "2026-11-22",
  }));
});
```

## Risiko

- Apakah konfirmasi kontak darurat (LV-025) wajib diisi sebelum status cuti dianggap final, atau apakah permohonan sudah aktif terhitung sejak atasan menyetujui di parallel gateway?
- Apakah usulan tanggal lain pada LV-026 otomatis membuat pengajuan cuti baru dengan status DRAFT/SUBMITTED untuk karyawan, atau sekadar dicatat sebagai rekomendasi dalam permohonan yang ditolak?
- Apakah pengisian kontak darurat (LV-025) bersifat wajib sebelum cuti dapat benar-benar diambil/final, atau dapat diisi kapan saja setelah cuti disetujui?
- Apakah pengajuan cuti yang ditolak dengan tanggal usulan (LV-026) secara otomatis membuat permohonan draf baru untuk karyawan atau hanya menjadi catatan referensi?
- Apakah pengisian kontak darurat (LV-025) menjadi prasyarat mutlak yang memblokir perubahan status akhir atau hanya catatan kontak pelengkap selama cuti berlangsung?
- Apakah usulan tanggal alternatif oleh atasan (LV-026) dapat langsung disetujui oleh karyawan menjadi pengajuan baru secara otomatis, atau harus diajukan ulang manual oleh karyawan?
- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum pengajuan cuti yang disetujui dianggap selesai (final), atau bersifat opsional bagi karyawan setelah izin disetujui?
- Apakah karyawan dapat mengubah kembali kontak darurat yang sudah dikonfirmasi jika ada perubahan nomor darurat di kemudian hari?
