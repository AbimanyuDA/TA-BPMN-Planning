# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_emergency_contact_and_proposed_dates.up.sql

Buat migrasi skema untuk kontak darurat dan usulan tanggal lain

Menambahkan kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date ke tabel leave_requests sesuai kebutuhan LV-025 dan LV-026. Menambahkan CHECK constraint bahwa jika proposed_end_date dan proposed_start_date diisi, maka proposed_end_date >= proposed_start_date.

- Migrasi 000003_add_emergency_contact_and_proposed_dates.up.sql berhasil dieksekusi tanpa galat pada database.
- Kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date tersedia di tabel leave_requests.
- Constraint check_proposed_dates menolak jika proposed_end_date < proposed_start_date.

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

Buat migrasi rollback untuk kontak darurat dan usulan tanggal lain

Menghapus constraint check_proposed_dates dan kolom-kolom baru (emergency_contact_name, emergency_contact_phone, proposed_start_date, proposed_end_date) dari tabel leave_requests.

- Migrasi 000003_add_emergency_contact_and_proposed_dates.down.sql dapat dieksekusi dengan sukses dan mengembalikan skema leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_proposed_dates,
    DROP COLUMN IF EXISTS proposed_end_date,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS emergency_contact_name;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SELECT dan simpan data keputusan beserta kontak darurat

Perbarui konstanta selectRequest untuk mengambil kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date. Perbarui SaveDecision agar dapat memperbarui proposed_start_date dan proposed_end_date saat manajer menolak permintaan (LV-026). Tambahkan method SaveEmergencyContact (atau perbarui record) untuk menyimpan nama dan nomor telepon kontak darurat (LV-025) beserta pencatatan event auditnya.

- selectRequest memetakan kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date.
- SaveDecision menyimpan proposed_start_date dan proposed_end_date bila ada ke tabel leave_requests.
- SaveEmergencyContact berhasil memperbarui kontak darurat pada leave_requests dan mencatat leave_events.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone, r.proposed_start_date, r.proposed_end_date
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SaveEmergencyContact(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1`,
			req.ID, req.EmergencyContactName, req.EmergencyContactPhone)
		if err != nil {
			return fmt.Errorf("save emergency contact: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrNotFound
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain LeaveRequest dan tambahkan validasi untuk kontak darurat serta usulan tanggal penolakan

Tambahkan konstanta TraceConfirmEmergency = "LV-025". Tambahkan field EmergencyContactName, EmergencyContactPhone, ProposedStartDate, ProposedEndDate ke struct LeaveRequest. Buat method ConfirmEmergencyContact(employee Employee, name, phone string) error yang memastikan employee adalah pemilik permintaan (EmployeeID == employee.ID dan employee.Role == RoleEmployee), status permintaan adalah StatusApproved, serta name dan phone tidak kosong setelah di-trim. Buat juga method atau validasi penolakan dengan usulan tanggal: usulan tanggal opsional, namun jika diisi kedua tanggal (mulai & selesai) harus valid, tidak boleh sebelum hari ini (now), tanggal selesai tidak boleh sebelum tanggal mulai, dan selisih hari maksimal 30 hari.

- LeaveRequest memiliki field EmergencyContactName, EmergencyContactPhone, ProposedStartDate, dan ProposedEndDate.
- SetEmergencyContact menolak jika role bukan employee atau bukan pemilik pengajuan dengan ErrForbidden.
- SetEmergencyContact menolak jika status bukan APPROVED.
- SetEmergencyContact menolak jika nama atau nomor telepon kosong.

```go
const TraceConfirmEmergency = "LV-025"

type LeaveRequest struct {
	// existing fields...
	EmergencyContactName  string
	EmergencyContactPhone string
	ProposedStartDate     *time.Time
	ProposedEndDate       *time.Time
}

func (r *LeaveRequest) SetEmergencyContact(emp Employee, name, phone string) error {
	if emp.Role != RoleEmployee || r.EmployeeID != emp.ID {
		return ErrForbidden
	}
	if r.Status != StatusApproved {
		return ErrInvalidStatus
	}
	name, phone = strings.TrimSpace(name), strings.TrimSpace(phone)
	if name == "" || phone == "" {
		return errors.New("emergency contact name and phone are required")
	}
	r.EmergencyContactName = name
	r.EmergencyContactPhone = phone
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui interface Store dan implementasikan logika use case untuk konfirmasi kontak darurat dan penolakan dengan usulan tanggal

Perbarui Store interface di application layer dengan method SaveEmergencyContact(ctx context.Context, req domain.LeaveRequest, trace string) error. Perbarui method Review atau RejectInput untuk menerima ProposedStartDate dan ProposedEndDate opsional (dalam format string YYYY-MM-DD), lalu memvalidasinya jika ada sesuai NOTE-LV-026. Tambahkan method ConfirmEmergencyContact(ctx context.Context, actorID, requestID, name, phone string) (domain.LeaveRequest, error) pada Service yang mengambil request, memanggil LeaveRequest.SetEmergencyContact, dan menyimpannya lewat Store.SaveEmergencyContact dengan trace domain.TraceConfirmEmergency.

- Store interface memiliki method SaveEmergencyContact.
- ConfirmEmergencyContact memvalidasi aktor dan memanggil SetEmergencyContact.
- Penolakan cuti (Reject) memproses tanggal usulan jika disediakan dan menolak bila di masa lalu atau > 30 hari.

```go
type EmergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, id string, in EmergencyContactInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Get(ctx, id)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.SetEmergencyContact(actor, in.Name, in.Phone); err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveEmergencyContact(ctx, req, domain.TraceConfirmEmergency); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambahkan endpoint HTTP POST /api/v1/leave-requests/{id}/emergency-contact dan perbarui penanganan penolakan

Daftarkan rute 'POST /api/v1/leave-requests/{id}/emergency-contact' pada method Register (LV-025). Tambahkan method confirmEmergencyContact pada Handler untuk mendecode EmergencyContactInput dari request body, memanggil Service.ConfirmEmergencyContact dengan X-Actor-Id, dan mengembalikan status 200 OK beserta data request yang telah diperbarui. Perbarui Handler.reject agar dapat menerima payload usulan tanggal mulai dan selesai baru.

- POST /api/v1/leave-requests/{id}/emergency-contact terdaftar pada mux.
- Request dengan payload valid mengembalikan status 200 OK dengan data request terbaharui.
- Request dengan authorization atau payload tidak valid mengembalikan status error sesuai ketentuan.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergencyContact)

func (h Handler) confirmEmergencyContact(w http.ResponseWriter, r *http.Request) {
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

Tambahkan fungsi client API confirmEmergencyContact dan perbarui tipe data LeaveRequest

Perbarui type LeaveRequest di frontend/lib/api.ts untuk menyertakan emergencyContactName, emergencyContactPhone, proposedStartDate, dan proposedEndDate. Tambahkan fungsi confirmEmergencyContact(actorId: string, id: string, input: { name: string; phone: string }): Promise<LeaveRequest> yang memanggil POST /leave-requests/${id}/emergency-contact. Perbarui fungsi rejectLeaveRequest agar dapat mengirimkan proposedStartDate dan proposedEndDate opsional.

- Tipe LeaveRequest di TypeScript memiliki field kontak darurat dan usulan tanggal.
- confirmEmergencyContact memanggil path /leave-requests/:id/emergency-contact dengan method POST dan header X-Actor-Id.

```ts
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

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambahkan input usulan tanggal alternatif saat menolak pengajuan cuti

Perbarui ReviewItem di leave-review-panel.tsx untuk menambahkan form opsional pengusulan tanggal mulai dan tanggal selesai baru (LV-026) saat atasan menolak cuti. Lakukan validasi sisi klien: jika salah satu tanggal diisi, kedua tanggal harus terisi; tanggal usulan tidak boleh sebelum hari ini (today); tanggal selesai tidak boleh sebelum tanggal mulai; dan rentang tanggal maksimal 30 hari (dihitung inklusif). Teruskan proposedStartDate dan proposedEndDate ke rejectLeaveRequest.

- Form penolakan menyediakan field input tanggal untuk usulan tanggal mulai dan selesai alternatif.
- Validasi menolak jika tanggal usulan sebelum hari ini atau durasinya melebihi 30 hari inklusif.
- Saat dikirim, fungsi rejectLeaveRequest dipanggil menyertakan tanggal usulan jika diisi.

```tsx
const [proposedStart, setProposedStart] = useState("");
const [proposedEnd, setProposedEnd] = useState("");

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject") {
    if (note.trim() === "") { setError("Tuliskan alasan penolakan."); return; }
    if (proposedStart || proposedEnd) {
      if (!proposedStart || !proposedEnd) { setError("Kedua tanggal usulan harus diisi."); return; }
      const today = new Date().toISOString().slice(0, 10);
      if (proposedStart < today) { setError("Tanggal usulan tidak boleh sebelum hari ini."); return; }
      if (proposedEnd < proposedStart) { setError("Tanggal selesai usulan tidak boleh sebelum tanggal mulai."); return; }
      const diffDays = Math.round((new Date(proposedEnd).getTime() - new Date(proposedStart).getTime()) / 86400000) + 1;
      if (diffDays > 30) { setError("Usulan tanggal cuti paling lama 30 hari."); return; }
    }
  }
  setBusy(true);
  try {
    const decided = decision === "approve"
      ? await approveLeaveRequest(actorId, request.id)
      : await rejectLeaveRequest(actorId, request.id, note, proposedStart || undefined, proposedEnd || undefined);
    onDecided(decided);
  } catch (e) { setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan."); }
  finally { setBusy(false); }
}
```

## S9 [ui] CREATE frontend/features/leave/emergency-contact-dialog.tsx · EmergencyContactDialog

Buat komponen modal atau form konfirmasi kontak darurat untuk cuti yang telah disetujui

Buat komponen EmergencyContactDialog untuk memenuhi user task LV-025 ('Konfirmasi kontak darurat'). Komponen ini menerima props requestId, actorId, onClose, dan onConfirmed. Form mewajibkan input nama kontak (name) dan nomor telepon (phone). Ketika disubmit, panggil confirmEmergencyContact(actorId, requestId, { name, phone }), tangani error tampilan, dan panggil onConfirmed setelah sukses.

- Modal menampilkan input nama dan nomor telepon darurat.
- Menolak submit jika salah satu kolom kosong atau hanya spasi.
- Memanggil confirmEmergencyContact dan menutup dialog setelah berhasil.

```tsx
"use client";
import { useState, type FormEvent } from "react";
import { confirmEmergencyContact, type LeaveRequest, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  onClose: () => void;
  onConfirmed: (req: LeaveRequest) => void;
}

export function EmergencyContactDialog({ actorId, request, onClose, onConfirmed }: Props) {
  const [name, setName] = useState(request.emergencyContactName || "");
  const [phone, setPhone] = useState(request.emergencyContactPhone || "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim() || !phone.trim()) { setError("Nama dan nomor telepon wajib diisi."); return; }
    setBusy(true);
    try {
      const updated = await confirmEmergencyContact(actorId, request.id, { name: name.trim(), phone: phone.trim() });
      onConfirmed(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan kontak darurat.");
    } finally { setBusy(false); }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-modal="true">
      <form className="leave-card leave-modal" onSubmit={submit}>
        <h3>Konfirmasi Kontak Darurat</h3>
        {error && <p role="alert" className="leave-error">{error}</p>}
        <label>Nama Kontak<input type="text" required value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label>Nomor Telepon<input type="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} /></label>
        <div className="leave-modal__actions">
          <button type="button" className="leave-button leave-button--ghost" onClick={onClose}>Batal</button>
          <button type="submit" className="leave-button" disabled={busy}>{busy ? "Menyimpan..." : "Simpan Kontak"}</button>
        </div>
      </form>
    </div>
  );
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan kolom kontak darurat, usulan tanggal penolakan, dan tombol konfirmasi kontak darurat

Perbarui LeaveList di frontend/features/leave/leave-list.tsx untuk menampilkan kolom kontak darurat (emergencyContactName & emergencyContactPhone jika ada) dan usulan tanggal penolakan (proposedStartDate & proposedEndDate jika ada) sesuai LV-007, NOTE-LV-007, LV-025, dan LV-026. Untuk baris dengan status APPROVED milik karyawan yang belum mengisi kontak darurat, sediakan tombol aksi untuk membuka dialog konfirmasi kontak darurat.

- Kolom kontak darurat menampilkan nama dan nomor telepon jika sudah terisi.
- Usulan tanggal dari atasan ditampilkan pada baris cuti yang ditolak jika ada usulan.
- Tombol 'Isi Kontak' muncul untuk pengajuan yang berstatus APPROVED yang belum memiliki kontak darurat.

```tsx
// In table header:
<th scope="col">Status</th>
<th scope="col">Catatan & Usulan</th>
<th scope="col">Kontak Darurat</th>
{onOpenEmergencyContact && <th scope="col">Aksi</th>}

// In table row:
<td className="leave-muted">
  {r.reviewNote || "—"}
  {r.proposedStartDate && r.proposedEndDate && (
    <div className="leave-proposed-dates">Usulan: {formatRange(r.proposedStartDate, r.proposedEndDate)}</div>
  )}
</td>
<td>
  {r.emergencyContactName ? `${r.emergencyContactName} (${r.emergencyContactPhone})` : "—"}
</td>
{onOpenEmergencyContact && (
  <td>
    {r.status === "APPROVED" && !r.emergencyContactName && (
      <button type="button" className="leave-button leave-button--small" onClick={() => onOpenEmergencyContact(r)}>
        Isi Kontak
      </button>
    )}
  </td>
)}
```

## S11 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan EmergencyContactDialog ke dalam alur kerja LeaveWorkspace

Tambahkan state selectedRequestForContact di LeaveWorkspace. Teruskan handler onOpenEmergencyContact ke LeaveList untuk karyawan. Ketika tombol diklik, tampilkan EmergencyContactDialog, dan saat konfirmasi selesai, panggil reload() untuk memperbarui daftar data.

- Mengklik tombol 'Isi Kontak' memunculkan EmergencyContactDialog.
- Menyelesaikan konfirmasi kontak darurat menutup dialog dan memicu pembaruan daftar cuti.

```tsx
const [contactTarget, setContactTarget] = useState<LeaveRequest | null>(null);

// inside JSX before </main>:
<LeaveList
  title={manager ? "Semua permintaan" : "Permintaan saya"}
  requests={requests}
  showEmployee={manager}
  onOpenEmergencyContact={!manager ? setContactTarget : undefined}
/>

{contactTarget && (
  <EmergencyContactDialog
    actorId={actor.id}
    request={contactTarget}
    onClose={() => setContactTarget(null)}
    onConfirmed={() => {
      setContactTarget(null);
      reload();
    }}
  />
)}
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan style CSS untuk modal kontak darurat, usulan tanggal penolakan, dan form tanggal alternatif

Tambahkan kelas-kelas styling di leave.css untuk dialog modal (.leave-modal-backdrop, .leave-modal, .leave-modal__actions), styling tampilan tanggal usulan (.leave-proposed-dates), dan varian tombol (.leave-button--small, .leave-button--ghost).

- Modal kontak darurat tampil tepat di tengah layar dengan latar semi-transparan.
- Teks usulan tanggal alternatif tampil rapi di dalam sel tabel riwayat cuti.
- Tombol aksi kecil dan tombol batal tampil sesuai tema visual sistem.

```css
.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 50;
}

.leave-modal {
  width: 100%;
  max-width: 440px;
  background: var(--color-surface);
  border-radius: var(--radius);
  padding: 24px;
  display: grid;
  gap: var(--space);
}

.leave-modal__actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.leave-button--small {
  padding: 4px 12px;
  font-size: 0.8125rem;
}

.leave-button--ghost {
  background: transparent;
  color: var(--color-ink-muted);
}

.leave-proposed-dates {
  margin-top: 4px;
  font-size: 0.8125rem;
  color: var(--color-accent);
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestConfirmEmergencyContact

Uji logika domain untuk konfirmasi kontak darurat dan validasi usulan tanggal penolakan

Tambahkan unit test di domain layer untuk memvalidasi: 1) SetEmergencyContact hanya boleh dipanggil oleh pemilik cuti dengan role employee saat status cuti APPROVED (LV-025), serta menolak nama atau nomor telepon kosong; 2) Pengusulan tanggal penolakan (LV-026, NOTE-LV-026) yang memastikan usulan tanggal opsional, namun jika diisi tidak boleh sebelum hari ini (now), tanggal selesai tidak boleh sebelum tanggal mulai, dan rentang tidak lebih dari 30 hari inklusif.

- Panggilan SetEmergencyContact dengan nama dan nomor telepon valid pada cuti berstatus APPROVED oleh pemiliknya berhasil disimpan.
- Panggilan SetEmergencyContact oleh user lain atau dengan role manajer menghasilkan ErrForbidden.
- Panggilan SetEmergencyContact pada cuti yang belum disetujui menghasilkan ErrInvalidStatus.
- Panggilan SetEmergencyContact dengan nama atau nomor kosong ditolak.

```go
func TestSetEmergencyContact(t *testing.T) {
	req := LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: StatusApproved}
	if err := req.SetEmergencyContact(rina, "Budi Darurat", "08123456789"); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.EmergencyContactName != "Budi Darurat" || req.EmergencyContactPhone != "08123456789" {
		t.Fatalf("unexpected contact fields: %+v", req)
	}
	if err := req.SetEmergencyContact(budi, "X", "0812"); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden for manager, got %v", err)
	}
	unapproved := LeaveRequest{ID: "r2", EmployeeID: "e-rina", Status: StatusSubmitted}
	if err := unapproved.SetEmergencyContact(rina, "X", "0812"); !errors.Is(err, ErrInvalidStatus) {
		t.Fatalf("want ErrInvalidStatus for submitted, got %v", err)
	}
	if err := req.SetEmergencyContact(rina, "  ", " "); err == nil {
		t.Fatal("want error for blank contact, got nil")
	}
}
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · SaveEmergencyContact

Perbarui mock in-memory store untuk mendukung penyimpanan kontak darurat

Implementasikan method SaveEmergencyContact(ctx context.Context, req domain.LeaveRequest, trace string) error pada mock Store di package leavetest. Simpan state LeaveRequest yang diperbarui ke map Saved dan catat event log dengan trace yang diberikan (misalnya LV-025), agar dapat digunakan oleh test service dan handler.

- SaveEmergencyContact pada leavetest.Store menyimpan field kontak darurat ke r.Saved[r.ID].
- Event baru tercatat pada s.Log dengan trace yang sesuai (domain.TraceConfirmEmergency).

```go
func (s *Store) SaveEmergencyContact(_ context.Context, r domain.LeaveRequest, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestConfirmEmergencyContactAndRejectWithProposal

Uji service application layer untuk konfirmasi kontak darurat dan penolakan dengan usulan tanggal

Tambahkan unit test di service_test.go untuk menguji: 1) ConfirmEmergencyContact yang memastikan request diperbarui, log audit mencatat trace domain.TraceConfirmEmergency ('LV-025'), dan menolak actor yang tidak berwenang; 2) Review dengan keputusan Reject beserta usulan tanggal (proposed_start_date dan proposed_end_date), memvalidasi jika rentang melebihi 30 hari atau sebelum hari ini akan mengembalikan error.

- Panggilan ConfirmEmergencyContact oleh karyawan pemohon berhasil menyimpan data dan mencatatkan trace LV-025 di audit log.
- Penolakan dengan tanggal usulan yang tidak valid (misal: sebelum fixedNow atau >30 hari) ditolak dengan pesan/error yang sesuai.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	decided, err := svc.Review(context.Background(), "e-budi", created.ID, ReviewInput{Decision: "approve"})
	if err != nil {
		t.Fatalf("approve: %v", err)
	}
	updated, err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", decided.ID, EmergencyContactInput{
		Name:  "Andi Pratama",
		Phone: "081234567890",
	})
	if err != nil {
		t.Fatalf("confirm emergency: %v", err)
	}
	if updated.EmergencyContactName != "Andi Pratama" || updated.EmergencyContactPhone != "081234567890" {
		t.Fatalf("unexpected contact: %+v", updated)
	}
	if len(store.Log) < 3 || store.Log[len(store.Log)-1].Trace != domain.TraceConfirmEmergency {
		t.Fatalf("want LV-025 trace, got %+v", store.Log)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestEmergencyContactEndpointAndRejectWithProposal

Uji endpoint HTTP konfirmasi kontak darurat dan penolakan berusulan tanggal

Tambahkan test pada handler_test.go untuk endpoint 'POST /api/v1/leave-requests/{id}/emergency-contact'. Uji skenario sukses (200 OK dengan payload terupdate) dan skenario gagal jika actor bukan pemilik (403 Forbidden). Tambahkan juga uji bahwa endpoint penolakan menerima usulan tanggal valid dan mengembalikannya pada respons.

- POST ke /api/v1/leave-requests/{id}/emergency-contact dengan header X-Actor-Id pemilik menghasilkan status 200 OK dan data kontak terisi.
- POST ke rute emergency-contact oleh aktor lain menghasilkan status 403 Forbidden.

```go
func TestEmergencyContactEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	contactPayload := `{"name":"Dewi","phone":"0811223344"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", contactPayload)
	if code != http.StatusOK {
		t.Fatalf("emergency contact: %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["emergency_contact_name"] != "Dewi" || data["emergency_contact_phone"] != "0811223344" {
		t.Fatalf("unexpected response: %v", data)
	}
}
```

## S17 [test] MODIFY frontend/lib/api.test.ts · confirmEmergencyContact

Uji client API confirmEmergencyContact dan rejectLeaveRequest dengan parameter usulan tanggal

Tambahkan test di frontend/lib/api.test.ts untuk fungsi confirmEmergencyContact dan rejectLeaveRequest. Pastikan confirmEmergencyContact memanggil endpoint 'POST /leave-requests/{id}/emergency-contact' dengan payload { name, phone } dan header 'X-Actor-Id'. Pastikan rejectLeaveRequest menyertakan proposedStartDate dan proposedEndDate jika disediakan.

- confirmEmergencyContact mengirim request POST ke /api/v1/leave-requests/{id}/emergency-contact dengan payload JSON name dan phone.
- rejectLeaveRequest menyertakan proposedStartDate dan proposedEndDate dalam body request bila diisi.

```tsx
it("calls confirmEmergencyContact with actor and body", async () => {
  const fetchMock = reply(200, { data: { id: "r1", status: "APPROVED", emergencyContactName: "Andi", emergencyContactPhone: "08123" } });
  const res = await confirmEmergencyContact("e-rina", "r1", { name: "Andi", phone: "08123" });

  expect(res.emergencyContactName).toBe("Andi");
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/emergency-contact");
  expect(init.method).toBe("POST");
  expect(JSON.parse(init.body as string)).toEqual({ name: "Andi", phone: "08123" });
});
```

## S18 [test] CREATE frontend/features/leave/emergency-contact-dialog.test.tsx

Buat unit test komponen EmergencyContactDialog

Buat test unit untuk komponen EmergencyContactDialog menggunakan React Testing Library dan Vitest. Uji skenario: 1) Menolak submit jika nama atau nomor telepon kosong dan menampilkan pesan error; 2) Memanggil api.confirmEmergencyContact saat disubmit dengan nilai valid; 3) Memanggil onConfirmed setelah sukses; 4) Menutup dialog saat tombol Batal diklik.

- Dialog memvalidasi input wajib dan menampilkan pesan kesalahan jika kosong.
- Panggilan API confirmEmergencyContact terjadi dengan parameter yang tepat saat form disubmit.
- Callback onConfirmed dieksekusi setelah penyimpanan berhasil.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactDialog } from "./emergency-contact-dialog";

afterEach(() => vi.restoreAllMocks());

describe("EmergencyContactDialog", () => {
  const req = { id: "r1", employeeId: "e-rina", status: "APPROVED" } as api.LeaveRequest;

  it("submits name and phone and invokes onConfirmed", async () => {
    const updated = { ...req, emergencyContactName: "Budi", emergencyContactPhone: "081234" };
    const confirmMock = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue(updated);
    const onConfirmed = vi.fn();
    const onClose = vi.fn();

    render(<EmergencyContactDialog actorId="e-rina" request={req} onClose={onClose} onConfirmed={onConfirmed} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Nama Kontak"), "Budi");
    await user.type(screen.getByLabelText("Nomor Telepon"), "081234");
    await user.click(screen.getByRole("button", { name: "Simpan" }));

    expect(confirmMock).toHaveBeenCalledWith("e-rina", "r1", { name: "Budi", phone: "081234" });
    expect(onConfirmed).toHaveBeenCalledWith(updated);
  });
});
```

## S19 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui pengujian LeaveReviewPanel untuk usulan tanggal saat penolakan

Perbarui LeaveReviewPanel tests di leave-review-panel.test.tsx untuk memverifikasi fungsionalitas penolakan dengan usulan tanggal: 1) Penolakan tanpa usulan tanggal tetap berfungsi seperti biasa jika catatan diisi; 2) Jika tanggal usulan diisi secara tidak lengkap atau tidak valid (misal: selesai sebelum mulai, atau >30 hari), form menolak submit dan menampilkan pesan kesalahan; 3) Jika usulan tanggal valid diisi, rejectLeaveRequest dipanggil beserta parameter proposedStartDate dan proposedEndDate.

- Pengujian memverifikasi bahwa penolakan dengan usulan tanggal memanggil rejectLeaveRequest dengan rentang tanggal yang dimasukkan.
- Pengujian memverifikasi validasi form jika tanggal selesai usulan lebih awal dari tanggal mulai usulan.

```tsx
it("rejects with proposed dates when valid dates are provided", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Catatan (wajib bila ditolak)"), "Jadwal bentrok");
  const startInput = screen.queryByLabelText(/Usulan Tanggal Mulai/i);
  const endInput = screen.queryByLabelText(/Usulan Tanggal Selesai/i);
  if (startInput && endInput) {
    await user.type(startInput, "2026-11-20");
    await user.type(endInput, "2026-11-22");
  }
  await user.click(screen.getByRole("button", { name: "Tolak" }));
  expect(reject).toHaveBeenCalledWith("e-budi", "r1", "Jadwal bentrok", "2026-11-20", "2026-11-22");
});
```

## Risiko

- BPMN tidak mendefinisikan apakah LV-025 (Konfirmasi kontak darurat) mengubah status leave request menjadi status terpisah atau tetap mempertahankan status APPROVED sembari menunggu join gateway.
- BPMN tidak menjelaskan apakah LV-026 (Usulkan tanggal lain) bersifat opsional atau wajib jika gateway GW-LV-TOLAK-SPLIT memilih cabang 'ada_usulan_tanggal', serta validasi apakah tanggal usulan harus di masa depan relatif terhadap timezone server.
- BPMN tidak menjelaskan apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum pengajuan berstatus selesai (LV-END) atau karyawan dapat melihat keputusan (LV-007) secara bersamaan.
- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum proses pengajuan dianggap selesai secara final (LV-END), atau hanya opsional jika karyawan ingin memperbarui kontak daruratnya?
- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum cuti benar-benar dapat dianggap selesai (LV-END), atau hanya opsional jika karyawan ingin memperbarui?
- Apakah penolakan cuti dengan usulan tanggal baru (LV-026) secara otomatis membuat draft pengajuan cuti baru untuk karyawan, atau sekadar saran teks bagi karyawan untuk mengajukan ulang sendiri?
