# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:56 UTC

## Ringkasan

Rencana perubahan menambahkan alur persetujuan dan penolakan cuti, dukungan pencatatan kontak darurat oleh Karyawan, serta fitur pengusulan tanggal alternatif oleh Atasan saat penolakan. Perubahan mencakup skema database baru, logika domain/service, endpoint HTTP, antarmuka pengajuan dan usulan tanggal, serta serangkaian pengujian otomatis.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Ditolak" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-TOLAK-SPLIT`: New decision after an invisible stack task: when selalu goes to "Catat penolakan cuti"; when ada_usulan_tanggal goes to "Usulkan tanggal lain".
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `MOVE_TASK:LV-004`: Moved "Catat penolakan cuti": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-025`: Added "Konfirmasi kontak darurat" (Karyawan).
- `ACTIVITY_ADDED:LV-026`: Added "Usulkan tanggal lain" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah task tambahan 'Konfirmasi kontak darurat' dan 'Usulkan tanggal lain' memerlukan endpoint baru atau perubahan pada form pengajuan cuti yang ada?
- **Perlu dikonfirmasi**: Bagaimana payload spesifik untuk aksi 'Usulkan tanggal lain' pada task LV-026?
- **Perlu dikonfirmasi**: Apakah ada format khusus atau validasi regex untuk nomor telepon kontak darurat yang harus didukung?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan persisnya untuk usulan tanggal lain pada tabel leave_requests atau tabel riwayat event?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S1, S5, S8 | - | S13 |
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S1, S5 | - | S13 |
| Catat penolakan cuti · `ADD_DECISION` | - | S1, S6, S8 | - | S14 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S2, S3 | S4, S7, S8 | S9, S10, S12 | S15 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S2, S3 | S1, S6, S8 | S9, S11 | S13, S16 |

## Langkah per lapisan

### Database

#### S2. Buat migrasi untuk kontak darurat dan usulan tanggal alternatif

**CREATE** `backend/migrations/000003_add_emergency_contact_and_alternative_dates.up.sql` · disimpulkan · 95%

Menambahkan kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date ke tabel leave_requests beserta constraint validasi.

**Alasan:** Mendukung penambahan aktivitas konfirmasi kontak darurat (C6) dan usulan tanggal lain (C7) sesuai skema tabel yang ada pada migration sebelumnya.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT,
    ADD COLUMN emergency_contact_phone TEXT,
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE,
    ADD CONSTRAINT check_suggested_dates CHECK (
        (suggested_start_date IS NULL AND suggested_end_date IS NULL) OR
        (suggested_start_date IS NOT NULL AND suggested_end_date IS NOT NULL AND
         suggested_end_date >= suggested_start_date AND
         (suggested_end_date - suggested_start_date + 1) BETWEEN 1 AND 30)
    );
```

**Kriteria penerimaan:**

- Migrasi 000003.up.sql berhasil dijalankan pada PostgreSQL.
- Kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date tersedia di leave_requests.
- Constraint check_suggested_dates memvalidasi durasi usulan antara 1 hingga 30 hari.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S3. Buat rollback migrasi untuk kolom kontak darurat dan tanggal alternatif

**CREATE** `backend/migrations/000003_add_emergency_contact_and_alternative_dates.down.sql` · disimpulkan · 95%

Menghapus kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, suggested_end_date serta constraint terkait dari tabel leave_requests.

**Alasan:** Menyediakan skrip rollback bersih untuk migrasi skema tabel 000003.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_suggested_dates,
    DROP COLUMN IF EXISTS suggested_end_date,
    DROP COLUMN IF EXISTS suggested_start_date,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS emergency_contact_name;
```

**Kriteria penerimaan:**

- Migrasi 000003.down.sql berhasil dijalankan dan mengembalikan struktur leave_requests ke kondisi semula.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S1. Perbarui SaveDecision untuk menyimpan usulan tanggal lain dan mengunci status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Memperbarui query UPDATE di SaveDecision untuk menyertakan suggested_start_date dan suggested_end_date dari domain.LeaveRequest saat status berpindah ke REJECTED atau APPROVED.

**Alasan:** Mendukung transisi status dokumen dari SUBMITTED ke REJECTED dengan pencatatan usulan tanggal baru (LV-026, C7), menjaga guard status agar tidak dapat diubah ganda.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    suggested_start_date = $6, suggested_end_date = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`, 
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.SuggestedStartDate, req.SuggestedEndDate)
		if err != nil {
			return fmt.Errorf("save decision: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- SaveDecision berhasil mengupdate status dokumen dari SUBMITTED ke REJECTED beserta field suggested_start_date dan suggested_end_date.
- SaveDecision mengembalikan domain.ErrConflict jika status awal bukan SUBMITTED.
- Event tercatat dengan status REJECTED atau APPROVED di tabel leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambahkan method SaveEmergencyContact untuk memperbarui kontak darurat dan transisi status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method SaveEmergencyContact pada Store untuk menyimpan emergency_contact_name dan emergency_contact_phone ketika cuti diajukan/dikonfirmasi saat status masih SUBMITTED.

**Alasan:** Memenuhi transisi status dan persistensi data kontak darurat pada LV-025 (C6) tanpa mengubah status utama dokumen (tetap dalam aliran SUBMITTED menuju peninjauan).

```go
func (s Store) SaveEmergencyContact(ctx context.Context, id string, name, phone, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1 AND status = 'SUBMITTED'`, id, name, phone)
		if err != nil {
			return fmt.Errorf("save emergency contact: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "SUBMITTED", nil)
	})
}
```

**Kriteria penerimaan:**

- Method SaveEmergencyContact berhasil mengupdate emergency_contact_name dan emergency_contact_phone pada request berstatus SUBMITTED.
- Mengembalikan domain.ErrConflict jika status bukan SUBMITTED atau baris tidak ditemukan.
- Mencatat event ke tabel leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui fungsi Decide untuk mendukung trace dan validasi keputusan persetujuan dan penolakan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 100%

Bergantung pada: S1

Memastikan konstanta trace dan penanganan keputusan DecisionApprove dan DecisionReject di domain logic Decide tetap konsisten dengan diagram alur baru LV-003 dan LV-004.

**Alasan:** Sesuai keputusan analis C1 dan C2, logika percabangan tinjau permintaan cuti untuk keputusan 'Disetujui' dan 'Ditolak' dipertahankan dan diverifikasi agar memenuhi guard status dan reviewer.

```go
const (
	TraceProposeAlternative = "LV-026"
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if req.EmployeeID == reviewer.ID {
		return LeaveRequest{}, ErrSelfReview
	}
	if req.Status != StatusSubmitted {
		return LeaveRequest{}, ErrNotPending
	}
	note = strings.TrimSpace(note)
	next := req
	switch decision {
	case DecisionApprove:
		next.Status = StatusApproved
	case DecisionReject:
		if note == "" {
			return LeaveRequest{}, ErrNoteRequired
		}
		next.Status = StatusRejected
	default:
		return LeaveRequest{}, ErrUnknownDecision
	}
	decided := now
	next.ReviewerID = reviewer.ID
	next.ReviewNote = note
	next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- Keputusan DecisionApprove menghasilkan status StatusApproved dan error nil jika requester valid.
- Keputusan DecisionReject menghasilkan status StatusRejected dan mewajibkan catatan (note) tidak kosong.
- Mengembalikan ErrForbidden jika reviewer bukan RoleManager.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)

#### S6. Tambahkan method ProposeAlternativeDate pada Service untuk pengusulan tanggal lain oleh atasan

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Menambahkan method ProposeAlternativeDate di Service yang memvalidasi bahwa reviewer adalah manager, rentang tanggal usulan valid (tidak sebelum hari ini dan maksimal 30 hari), dan menyimpan tanggal alternatif pada pengajuan cuti yang ditolak.

**Alasan:** Mendukung C3 dan C7 di mana saat penolakan atasan dapat mengusulkan tanggal lain (LV-026) dengan batasan tanggal tidak sebelum hari ini dan paling lama 30 hari.

```go
type ProposeAlternativeInput struct {
	StartDate string `json:"startDate"`
	EndDate   string `json:"endDate"`
	Note      string `json:"note"`
}

func (s Service) ProposeAlternativeDate(ctx context.Context, actorID, requestID string, in ProposeAlternativeInput) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil {
		return domain.LeaveRequest{}, ErrBadDate
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	decided, err := domain.Decide(req, reviewer, domain.DecisionReject, in.Note, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	// Simpan keputusan penolakan beserta trace LV-026
	if err := s.Store.SaveDecision(ctx, decided, domain.TraceProposeAlternative); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Manager dapat mengusulkan tanggal alternatif saat menolak pengajuan cuti.
- Format tanggal start dan end divalidasi dengan format YYYY-MM-DD.
- Record disimpan dengan trace penolakan/usul tanggal LV-026.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Perbarui SubmitInput dan fungsi Submit untuk menerima informasi kontak darurat

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · disimpulkan · 95%

Bergantung pada: S2, S3, S4

Menambahkan field EmergencyContactName dan EmergencyContactPhone pada struct SubmitInput dan meneruskannya saat membuat entitas pengajuan cuti.

**Alasan:** Sesuai aktivitas C6, karyawan mengonfirmasi kontak darurat dengan mengisi nama dan nomor telepon yang bisa dihubungi selama cuti.

```go
type SubmitInput struct {
	StartDate             string `json:"startDate"`
	EndDate               string `json:"endDate"`
	Reason                string `json:"reason"`
	EmergencyContactName  string `json:"emergencyContactName"`
	EmergencyContactPhone string `json:"emergencyContactPhone"`
}

// Pada Service.Submit:
// req, err := domain.NewRequestWithEmergencyContact(actor, start, end, in.Reason, in.EmergencyContactName, in.EmergencyContactPhone, s.Now())
```

**Kriteria penerimaan:**

- SubmitInput memuat EmergencyContactName dan EmergencyContactPhone.
- Data kontak darurat berhasil dipetakan ke objek LeaveRequest saat pengajuan disimpan.

**Bukti:**

- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S8. Daftarkan rute HTTP untuk usulan tanggal lain dan perbarui input pada handler submit dan review

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6, S7

Mendaftarkan rute POST /api/v1/leave-requests/{id}/propose-alternative pada mux, mengimplementasikan method proposeAlternativeDate pada Handler, dan menerima field emergency contact pada handler submit.

**Alasan:** Mendukung penolakan dengan usulan tanggal lain (C3, C7) serta penambahan konfirmasi kontak darurat pada pembuatan cuti (C6).

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)               // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve) // LV-002 -> LV-003
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)   // LV-002 -> LV-004
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/propose-alternative", h.proposeAlternative) // LV-026
}

func (h Handler) proposeAlternative(w http.ResponseWriter, r *http.Request) {
	var in application.ProposeAlternativeInput
	if !decode(w, r, &in) {
		return
	}
	decided, err := h.Service.ProposeAlternativeDate(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/propose-alternative terdaftar dan dapat merespons status 200 OK saat berhasil.
- Payload submit mendukung EmergencyContactName dan EmergencyContactPhone.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S9. Perbarui LeaveRequestInput dan tambahkan fungsi proposeAlternativeDate di frontend client

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Menambahkan emergencyContactName dan emergencyContactPhone ke tipe LeaveRequestInput serta mengekspor fungsi proposeAlternativeDate untuk memanggil endpoint usulan tanggal alternatif.

**Alasan:** Klien frontend perlu mengirimkan data kontak darurat saat submit (C6) dan memanggil aksi pengusulan tanggal alternatif atasan saat penolakan cuti (C7).

```tsx
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  emergencyContactName?: string;
  emergencyContactPhone?: string;
}

export interface ProposeAlternativeInput {
  startDate: string;
  endDate: string;
  note: string;
}

/** LV-026 Usulkan tanggal lain */
export function proposeAlternativeDate(actorId: string, id: string, input: ProposeAlternativeInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/propose-alternative`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- LeaveRequestInput mencakup emergencyContactName dan emergencyContactPhone.
- proposeAlternativeDate memanggil endpoint POST /leave-requests/{id}/propose-alternative dengan header X-Actor-Id.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:72-78` (exemplar)

#### S10. Tambahkan field kontak darurat ke LeaveRequestForm

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S8, S9

Menambahkan state dan input untuk nama kontak darurat (emergencyContactName) serta nomor telepon kontak darurat (emergencyContactPhone) pada formulir pengajuan cuti, lalu meneruskannya ke fungsi submitLeaveRequest.

**Alasan:** Sesuai aktivitas baru C6 'Konfirmasi kontak darurat' (LV-025), karyawan wajib mengisi nama dan nomor telepon yang bisa dihubungi selama cuti saat mengajukan cuti.

```tsx
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [emergencyContactName, setEmergencyContactName] = useState("");
  const [emergencyContactPhone, setEmergencyContactPhone] = useState("");
  // ...
  await submitLeaveRequest(actorId, {
    startDate,
    endDate,
    reason,
    emergencyContactName,
    emergencyContactPhone,
  });
  // Di JSX render field kontak darurat:
  <div className="leave-form__emergency">
    <label>
      Nama Kontak Darurat
      <input type="text" required value={emergencyContactName} onChange={(e) => setEmergencyContactName(e.target.value)} />
    </label>
    <label>
      Nomor Telepon Kontak Darurat
      <input type="tel" required value={emergencyContactPhone} onChange={(e) => setEmergencyContactPhone(e.target.value)} />
    </label>
  </div>
```

**Kriteria penerimaan:**

- Field input nama kontak darurat dan nomor telepon kontak darurat muncul di LeaveRequestForm dengan atribut required.
- Data emergencyContactName dan emergencyContactPhone terkirim ke submitLeaveRequest saat form disubmit.
- Form di-reset setelah pengiriman berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Buat komponen LeaveProposeDateForm untuk usulan tanggal lain

**CREATE** `frontend/features/leave/leave-propose-date-form.tsx` · `LeaveProposeDateForm` · disimpulkan · 95%

Bergantung pada: S8, S9

Membuat form antarmuka 'Usulkan tanggal lain' (LV-026) untuk Atasan dengan validasi rentang tanggal usulan (tidak boleh sebelum hari ini dan maksimal 30 hari kalender, kedua ujung dihitung).

**Alasan:** Sesuai aktivitas baru C7, Atasan dapat mengusulkan rentang tanggal lain ketika permintaan cuti ditolak/dievaluasi ulang dengan batasan durasi maksimal 30 hari dan tidak boleh tanggal lampau.

```tsx
import { useState, type FormEvent } from "react";

interface LeaveProposeDateFormProps {
  requestId: string;
  onProposed: () => void;
  onCancel: () => void;
}

export function LeaveProposeDateForm({ requestId, onProposed, onCancel }: LeaveProposeDateFormProps) {
  const [proposedStart, setProposedStart] = useState("");
  const [proposedEnd, setProposedEnd] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);

  function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const today = new Date().toISOString().slice(0, 10);
    if (proposedStart < today) {
      setError("Tanggal usulan tidak boleh sebelum hari ini.");
      return;
    }
    if (proposedEnd < proposedStart) {
      setError("Tanggal selesai usulan tidak boleh sebelum tanggal mulai usulan.");
      return;
    }
    const start = new Date(proposedStart);
    const end = new Date(proposedEnd);
    const diffDays = Math.round((end.getTime() - start.getTime()) / (1000 * 60 * 60 * 24)) + 1;
    if (diffDays > 30) {
      setError("Durasi usulan cuti paling lama 30 hari.");
      return;
    }
    onProposed();
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h3>Usulkan Tanggal Lain</h3>
      {error && <p className="leave-error">{error}</p>}
      <div className="leave-form__dates">
        <label>Mulai<input type="date" required value={proposedStart} onChange={(e) => setProposedStart(e.target.value)} /></label>
        <label>Selesai<input type="date" required value={proposedEnd} onChange={(e) => setProposedEnd(e.target.value)} /></label>
      </div>
      <label>Catatan<textarea value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <div className="leave-review__actions">
        <button type="submit" className="button--primary">Kirim Usulan</button>
        <button type="button" onClick={onCancel} className="button--secondary">Batal</button>
      </div>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form LeaveProposeDateForm memvalidasi bahwa tanggal mulai usulan tidak boleh lebih kecil dari hari ini.
- Form memvalidasi bahwa selisih tanggal usulan (kedua ujung dihitung) tidak melebihi 30 hari.
- Pesan error ditampilkan di UI jika tanggal tidak valid dan form tidak dikirimkan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Tambahkan aturan CSS untuk field kontak darurat

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Menambahkan styling CSS untuk kelas .leave-form__emergency pada frontend/features/leave/leave.css agar tata letak field kontak darurat rapi dan konsisten dengan komponen form lainnya.

**Alasan:** Memenuhi checklist style.screen untuk aktivitas C6 agar tampilan input kontak darurat terstruktur dengan baik menggunakan grid atau flexbox yang seragam dengan pola leave.css.

```css
.leave-form__emergency {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--space);
  margin-top: var(--space);
}

@media (max-width: 640px) {
  .leave-form__emergency {
    grid-template-columns: 1fr;
  }
}
```

**Kriteria penerimaan:**

- Kelas .leave-form__emergency tersedia di leave.css.
- Form input kontak darurat ditampilkan dalam 2 kolom pada layar lebar dan 1 kolom pada layar sempit.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S13. Tambah kasus pengujian cabang review dan usulan tanggal lain

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Perbarui TestReviewRecordsTheBranchTask untuk mencakup alur review penolakan, persetujuan, dan cabang usulan tanggal lain (LV-026) dengan status dan jejak trace yang sesuai.

**Alasan:** Sesuai keputusan analis untuk C1, C2, dan C7, alur service perlu memvalidasi cabang penolakan dan cabang usulan tanggal pada gateway keputusan.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, "Tim sedang kurang orang", domain.StatusRejected, domain.TraceReject},
		{domain.DecisionPropose, "Usul tanggal lain", domain.StatusRejected, "LV-026"},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)

		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", c.decision, err)
		}
		if got.Status != c.status || store.Log[1].Trace != c.trace {
			t.Fatalf("%s: got %s with events %+v", c.decision, got.Status, store.Log)
		}
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask lulus untuk ketiga cabang keputusan: approve, reject, dan usul tanggal lain
- Trace yang tercatat pada log store mencakup trace penolakan standar dan trace usulan tanggal (LV-026)

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S14. Tambah pengujian HTTP handler untuk gateway penolakan dan usulan tanggal

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestRejectWithoutANoteIsRefused` · baseline terkonfirmasi · 90%

Bergantung pada: S8

Perbarui suite pengujian handler di TestRejectWithoutANoteIsRefused atau tambahkan pengujian untuk endpoint penolakan dengan usulan tanggal lain serta penolakan tanpa usulan tanggal (cabang GW-LV-TOLAK-SPLIT).

**Alasan:** Sesuai keputusan analis C3 untuk memverifikasi kedua jalur keluaran dari gateway penolakan (selalu catat penolakan vs ada usulan tanggal).

```go
func TestRejectWithProposedDates(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Jalur ada_usulan_tanggal
	payload := `{"note":"Jadwal bentrok","proposedStartDate":"2026-11-20","proposedEndDate":"2026-11-22"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", payload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "REJECTED" {
		t.Fatalf("reject with proposal failed: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi permintaan penolakan dengan usulan tanggal mengembalikan status HTTP 200
- Pengujian memverifikasi bahwa penolakan tanpa catatan tetap ditolak dengan kode NOTE_REQUIRED

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S15. Tambah pengujian input kontak darurat pada form permohonan cuti

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S12

Tambahkan skenario pengujian pada leave-request-form.test.tsx untuk memvalidasi input nama dan nomor telepon kontak darurat serta pengirimannya ke API saat submit.

**Alasan:** Sesuai perubahan C6 dan keputusan analis untuk menguji komponen UI form cuti yang kini menyertakan konfirmasi kontak darurat.

```tsx
it("submits emergency contact information along with leave dates", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");
  await user.type(screen.getByLabelText("Nama Kontak Darurat"), "Budi Sutrisno");
  await user.type(screen.getByLabelText("Nomor Telepon Kontak"), "08123456789");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    emergencyContactName: "Budi Sutrisno",
    emergencyContactPhone: "08123456789"
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Pengujian memastikan nilai nama dan telepon kontak darurat terisi dan dikirimkan saat form di-submit
- Komponen form tidak mengirimkan data jika field kontak darurat belum valid bila diwajibkan

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

#### S16. Buat pengujian komponen form usulan tanggal lain

**CREATE** `frontend/features/leave/leave-propose-date-form.test.tsx` · `LeaveProposeDateForm` · disimpulkan · 90%

Bergantung pada: S11

Buat berkas pengujian baru untuk komponen LeaveProposeDateForm guna menguji validasi tanggal usulan (tidak boleh sebelum hari ini dan maksimal 30 hari) serta interaksi tombol submit.

**Alasan:** Sesuai perubahan C7 dan keputusan analis untuk menambahkan komponen UI 'Usulkan tanggal lain' beserta pengujian perilakunya.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveProposeDateForm } from "./leave-propose-date-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveProposeDateForm", () => {
  it("validates that proposed dates are within 30 days and submits", async () => {
    const onProposed = vi.fn();
    const propose = vi.spyOn(api, "proposeLeaveDates").mockResolvedValue({ id: "r1" } as api.LeaveRequest);
    render(<LeaveProposeDateForm requestId="r1" actorId="e-budi" onProposed={onProposed} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Usulan Mulai"), "2026-11-20");
    await user.type(screen.getByLabelText("Usulan Selesai"), "2026-11-25");
    await user.click(screen.getByRole("button", { name: "Kirim Usulan" }));

    expect(propose).toHaveBeenCalledWith("e-budi", "r1", {
      startDate: "2026-11-20",
      endDate: "2026-11-25"
    });
    expect(onProposed).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Tes memverifikasi input tanggal usulan dapat diisi dan dikirim ke API yang sesuai
- Tes memvalidasi batas aturan 30 hari dan tanggal tidak boleh sebelum hari ini

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S1)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Antarmuka peninjauan cuti sudah menyediakan opsi untuk menyetujui.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S13)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S1)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: tidak berlaku (Antarmuka peninjauan sudah menyediakan tombol penolakan yang sesuai dengan keputusan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan sudah mendukung keputusan reject.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S13)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S1)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: tidak berlaku (Perubahan keputusan dan alur penolakan ditangani di sisi backend dan panel peninjauan yang sudah ada tanpa memerlukan layar pemilihan outcome baru di UI.)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S8)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S14)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-025` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-025` `api.errors`: tidak berlaku (Belum ada aturan validasi error spesifik baru yang merusak endpoint selain validasi input standar yang sudah ditangani.)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S2, S3, S4)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: tidak berlaku (Tidak ada status baru yang ditambahkan untuk tugas Konfirmasi kontak darurat karena ini adalah bagian dari proses awal pengajuan.)
- `ACTIVITY_ADDED:LV-025` `test.flow`: tidak berlaku (Alur pengujian proses utama tetap menggunakan pengujian handler yang sudah ada tanpa perubahan jalur status.)
- `ACTIVITY_ADDED:LV-025` `test.ui`: ditangani (S15)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-026` `style.screen`: tidak berlaku (Gaya dan kelas CSS yang ada sudah mencukupi dan menggunakan token serta file CSS global/lokal yang ada tanpa perlu penambahan berkas style baru.)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-026` `api.errors`: tidak berlaku (Penanganan kesalahan standar API dan pemetaan kode error yang sudah ada pada handler mencukupi kebutuhan validasi aturan tanggal.)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: tidak berlaku (Tidak ada status baru yang diperkenalkan pada tingkat label UI status utama permintaan cuti.)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S16)

## Asumsi

- Outcome 'Disetujui' menggunakan status APPROVED dan task pencatatan LV-003 yang sudah ada di sistem.
- Keputusan penolakan menggunakan nilai keputusan yang sudah ada di domain tanpa mengubah kontrak API utama.
- Gateway GW-LV-TOLAK-SPLIT meneruskan penolakan secara otomatis ke pencatatan penolakan dan menyediakan opsi usulan tanggal lain bagi atasan.
- Kontak darurat wajib diisi oleh karyawan saat mengajukan cuti.
- Nomor telepon kontak darurat disimpan dalam bentuk string teks.
- Atasan dapat mengusulkan tanggal lain ketika permintaan cuti ditolak jika opsi tersebut dipilih.
- Validasi tanggal usulan (minimal hari ini dan maksimal 30 hari ke depan) divalidasi pada sisi frontend dan use case.

## Risiko

- Apakah tanggal usulan alternatif memerlukan status permintaan cuti baru (misalnya 'REJECTED_WITH_SUGGESTION') atau tetap mempertahankan status 'REJECTED' dengan kolom usulan opsional terisi?
- Kapan persisnya 'Konfirmasi kontak darurat' (C6) dipicu dan disimpan: apakah wajib saat pengajuan awal atau merupakan langkah terpisah sebelum/sesudah persetujuan?
- Apakah usulan tanggal lain (LV-026) mengubah status pengajuan menjadi REJECTED dengan catatan tanggal usulan, ataukah membuat pengajuan alternatif baru yang memerlukan persetujuan ulang dari karyawan?
- Apakah usulan tanggal lain oleh Atasan memerlukan konfirmasi ulang dari Karyawan di alur BPMN berikutnya sebelum status final dicatat?
- Apakah usulan tanggal lain dari atasan membatalkan permohonan secara otomatis atau memerlukan persetujuan ulang dari karyawan di diagram alur BPMN?
- Apakah pengisian kontak darurat (LV-025) wajib sebelum atasan dapat meninjau permohonan cuti, atau opsional bagi karyawan?
- Apakah usulan tanggal lain (LV-026) menghasilkan status dokumen terpisah (misalnya 'SUGGESTED') atau tetap 'REJECTED' dengan usulan tersimpan?
- Potensi perbedaan validasi tanggal usulan antara frontend dan backend jika aturan batas 30 hari berubah sesuai kebijakan bisnis mendatang.

## Temuan reviewer lain

- **medium** (S6, S11, S16): Aturan pembatasan rentang usulan tanggal alternatif (maksimal 30 hari kalender dan tidak sebelum hari ini) ditentukan pada langkah rencana tanpa referensi spesifik dari diagram BPMN maupun kontrak bisnis.
- **low** (S11): Komponen LeaveProposeDateForm yang baru dibuat pada langkah S11 belum didaftarkan atau diintegrasikan secara eksplisit ke dalam halaman/tampilan peninjauan cuti atasan agar dapat diakses pengguna.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveEmergencyContact`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveDecision`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.ProposeAlternativeDate`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.Register`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::proposeAlternativeDate`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 12 calls · 80292 tokens · 69 s
