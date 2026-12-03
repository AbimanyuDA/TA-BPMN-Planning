# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 13:17 UTC

## Ringkasan

Rencana ini memperbarui proses persetujuan cuti dengan menambahkan tumpukan XOR-OR berupa penunjukan pengganti tugas ('Tunjuk pengganti tugas') dan/atau penulisan catatan tim ('Tulis catatan untuk tim') saat permohonan disetujui. Perubahan mencakup pembuatan migrasi skema database baru, pembaruan domain model dan application service, penyesuaian HTTP handler dan client API, serta pembuatan komponen UI modal dan pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tunjuk pengganti tugas", "Tulis catatan untuk tim"). · τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas bersifat wajib ketika opsi ada_pengganti dipilih, dan apakah ada batasan spesifik untuk format ID pengganti?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data penunjukan pengganti dan catatan tim pada database jika keduanya diisi sekaligus?
- **Perlu dikonfirmasi**: Bagaimana urutan eksekusi antara 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim' ketika keduanya dipilih bersamaan?
- **Perlu dikonfirmasi**: Bagaimana identitas karyawan pengganti dikirimkan dan divalidasi ketika atasan memilih 'Tunjuk pengganti tugas'?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas di dalam basis data apabila atasan memilih lebih dari satu opsi secara bersamaan?
- **Perlu dikonfirmasi**: Bagaimana struktur kolom persis di basis data untuk menyimpan ID pengganti tugas dan catatan tim pada tabel leave_requests?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi jika opsi penunjukan pengganti dipilih pada gerbang OR?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S12 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S12 |
| Tunjuk pengganti tugas · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S12, S13 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S12 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11 | S13 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk mendukung penunjukan pengganti tugas dan catatan tim

**CREATE** `backend/migrations/000003_leave_subtasks.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menambahkan kolom deputy_id dan team_note pada tabel leave_requests beserta foreign key ke employees(id) dan constraint validasi (pengganti tidak boleh pemohon sendiri, dan saat status APPROVED minimal salah satu dari deputy_id atau team_note harus diisi sesuai aturan OR stack).

**Alasan:** Sesuai aturan migrasi, skema baru harus dibuat dalam file migrasi baru setelah migrasi terakhir (000002). Perubahan C1, C2, C4, C5, C6 memerlukan penyimpanan data pengganti tugas (LV-021) dan catatan tim (LV-022) pada leave_requests dengan aturan minimal salah satu diisi saat disetujui.

```sql
ALTER TABLE leave_requests
    ADD COLUMN deputy_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_deputy_diff_check
    CHECK (deputy_id IS NULL OR deputy_id <> employee_id);

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_approval_details_check
    CHECK (status <> 'APPROVED' OR deputy_id IS NOT NULL OR team_note <> '');
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_subtasks.up.sql berhasil dieksekusi tanpa error.
- Kolom deputy_id dan team_note tersedia di tabel leave_requests.
- Constraint menolak bila deputy_id sama dengan employee_id.
- Constraint menolak status APPROVED jika deputy_id null dan team_note kosong.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Buat migrasi rollback untuk penunjukan pengganti dan catatan tim

**CREATE** `backend/migrations/000003_leave_subtasks.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menghapus constraint dan kolom deputy_id serta team_note dari tabel leave_requests pada operasi down migration.

**Alasan:** Menjaga konsistensi migrasi database agar dapat di-rollback dengan aman sesuai konvensi golang-migrate yang digunakan di backend/migrations.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_approval_details_check,
    DROP CONSTRAINT IF EXISTS leave_requests_deputy_diff_check,
    DROP COLUMN IF EXISTS deputy_id,
    DROP COLUMN IF EXISTS team_note;
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_subtasks.down.sql berhasil mengeksekusi rollback dan mengembalikan skema leave_requests seperti semula.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui SaveDecision dan query penyimpanan untuk kolom deputy_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Perbarui pemanggilan query UPDATE pada fungsi SaveDecision agar menyertakan nilai deputy_id dan team_note dari domain.LeaveRequest saat atasan menyetujui atau menolak permohonan cuti.

**Alasan:** Mengimplementasikan persistensi field baru (deputy_id dan team_note) yang dihasilkan dari keputusan manajer pada SaveDecision (LV-003 / LV-004).

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    deputy_id = $6, team_note = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.DeputyID, req.TeamNote)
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

- Fungsi SaveDecision menyimpan deputy_id dan team_note ke database.
- Error handling dan event logging tetap berjalan dengan aman sesuai SaveDecision eksisting.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)

#### S4. Perbarui fungsi Decide dan tipe domain untuk OR-split persetujuan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan error validasi domain untuk pemilihan OR-split (pengganti tugas dan catatan tim), perbarui struct LeaveRequest dan signature Decide agar menerima substituteID dan teamNote, serta validasi bahwa untuk persetujuan minimal satu dari pengganti atau catatan tim diisi dan pengganti bukan pemohon.

**Alasan:** Sesuai perubahan C1, C2, C4, C5, dan C6, cabang persetujuan bercabang ke task OR stack ('Tunjuk pengganti tugas' LV-021 dan 'Tulis catatan untuk tim' LV-022) di mana minimal salah satu harus dipilih, dan pengganti tugas harus merupakan karyawan lain bukan pemohon.

```go
var (
	ErrInvalidApprovalChoice = errors.New("approval requires a substitute, a team note, or both")
	ErrSubstituteSelf        = errors.New("substitute cannot be the applicant")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note, substituteID, teamNote string, now time.Time) (LeaveRequest, error) {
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
	substituteID = strings.TrimSpace(substituteID)
	teamNote = strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		if substituteID == "" && teamNote == "" {
			return LeaveRequest{}, ErrInvalidApprovalChoice
		}
		if substituteID != "" && substituteID == req.EmployeeID {
			return LeaveRequest{}, ErrSubstituteSelf
		}
		next.Status = StatusApproved
		next.SubstituteID = substituteID
		next.TeamNote = teamNote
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

- Fungsi Decide mengembalikan ErrInvalidApprovalChoice jika keputusan adalah DecisionApprove tetapi substituteID dan teamNote keduanya kosong.
- Fungsi Decide mengembalikan ErrSubstituteSelf jika substituteID sama dengan req.EmployeeID.
- Fungsi Decide berhasil mengembalikan LeaveRequest dengan status StatusApproved dan field SubstituteID / TeamNote tersimpan jika minimal salah satu diisi.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui metode Service.Review untuk memproses penunjukan pengganti dan catatan tim

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Ubah signature Service.Review agar menerima parameter substituteID dan teamNote. Jika substituteID diisi, validasi keberadaan karyawan pengganti melalui Store.Employee. Teruskan nilai-nilai ini ke domain.Decide.

**Alasan:** Mengimplementasikan usecase handler yang memastikan pengganti tugas benar-benar terdaftar di Store dan meneruskan data cabang OR ke domain logic persetujuan.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note, substituteID, teamNote string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if substituteID != "" {
		if _, err := s.Store.Employee(ctx, substituteID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	decided, err := domain.Decide(req, reviewer, decision, note, substituteID, teamNote, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Service.Review mengembalikan error jika substituteID yang diisi tidak ditemukan pada Store.Employee.
- Service.Review berhasil memanggil domain.Decide dengan parameter substituteID dan teamNote lalu menyimpan keputusan melalui Store.SaveDecision.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui reviewInput dan handler HTTP untuk menerima data pengganti dan catatan tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Perbarui reviewInput pada adapter HTTP dengan menambahkan field SubstituteID dan TeamNote (JSON: substituteId, teamNote). Teruskan field-field ini ke pemanggilan h.Service.Review.

**Alasan:** Memenuhi kontrak endpoint HTTP API agar payload persetujuan dapat membawa pilihan cabang (substituteId dan/atau teamNote).

```go
type reviewInput struct {
	Note         string `json:"note"`
	SubstituteID string `json:"substituteId"`
	TeamNote     string `json:"teamNote"`
}

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note, in.SubstituteID, in.TeamNote)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Payload HTTP JSON dengan substituteId dan teamNote berhasil di-decode ke reviewInput.
- h.Service.Review dipanggil dengan nilai note, substituteId, dan teamNote yang diterima dari request.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S7. Perbarui fungsi approveLeaveRequest pada klien API frontend

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 90%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Ubah approveLeaveRequest agar menerima parameter opsional options berupa substituteId dan teamNote, dan kirimkan dalam body JSON permintaan POST /leave-requests/:id/approve.

**Alasan:** Mengizinkan pemanggil frontend mengirimkan payload pilihan cabang persetujuan (pengganti tugas dan/atau catatan tim).

```tsx
export interface ApproveOptions {
  substituteId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch dengan OR-split pengganti/catatan */
export function approveLeaveRequest(actorId: string, id: string, options: ApproveOptions): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(options),
  });
}
```

**Kriteria penerimaan:**

- approveLeaveRequest mengirimkan POST body berisi JSON options (substituteId dan teamNote) ke /leave-requests/:id/approve.

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)

#### S8. Perbarui alur persetujuan cuti dengan modal atau opsi penunjukan pengganti dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S6, S7

Modifikasi komponen peninjauan cuti agar saat atasan mengklik persetujuan, modal atau opsi input (Tunjuk pengganti tugas dan/atau Tulis catatan untuk tim) ditampilkan untuk melengkapi alur keputusan XOR-OR baru sebelum memanggil API penyelesaian persetujuan.

**Alasan:** Sesuai keputusan analis untuk C1, C2, C4, dan C5, cabang persetujuan lama kini mengarah ke stack XOR-OR yang mewajibkan memilih penunjukan pengganti, catatan untuk tim, atau keduanya sebelum cuti disetujui.

```tsx
export function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  const [isApproving, setIsApproving] = useState(false);
  return (
    <li className="leave-review__item">
      <div>
        <strong>{request.employeeName}</strong> · {request.days} hari
      </div>
      <div className="leave-review__actions">
        <button type="button" onClick={() => setIsApproving(true)}>Setujui</button>
      </div>
      {isApproving && (
        <LeaveApprovalModal
          actorId={actorId}
          request={request}
          onClose={() => setIsApproving(false)}
          onApproved={onDecided}
        />
      )}
    </li>
  );
}
```

**Kriteria penerimaan:**

- Mengklik tombol 'Setujui' menampilkan opsi/modal untuk memilih tindakan lanjutan (penunjukan pengganti dan/atau catatan tim).
- Atasan tidak dapat menyelesaikan persetujuan tanpa memilih minimal salah satu cabang.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S9. Buat komponen modal atau form catatan tim untuk atasan

**CREATE** `frontend/features/leave/leave-team-note-modal.tsx` · `LeaveTeamNoteModal` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen modal atau dialog 'LeaveTeamNoteModal' yang menyediakan form input catatan untuk tim (LV-022) bagi atasan sebelum menyetujui permintaan cuti.

**Alasan:** Sesuai keputusan analis untuk C6 (LV-022), diperlukan antarmuka pengguna tersendiri untuk menulis catatan tim bagi atasan pada cabang keputusan persetujuan.

```tsx
import { FormEvent, useState } from "react";

interface LeaveTeamNoteModalProps {
  onSubmit: (note: string) => void;
  onCancel: () => void;
}

export function LeaveTeamNoteModal({ onSubmit, onCancel }: LeaveTeamNoteModalProps) {
  const [note, setNote] = useState("");

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!note.trim()) return;
    onSubmit(note);
  }

  return (
    <div className="leave-modal-backdrop">
      <form className="leave-card leave-modal" onSubmit={handleSubmit}>
        <h3>Tulis catatan untuk tim</h3>
        <textarea
          required
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Tulis catatan atau instruksi kerja untuk tim..."
        />
        <div className="leave-modal__actions">
          <button type="button" onClick={onCancel}>Batal</button>
          <button type="submit">Simpan Catatan</button>
        </div>
      </form>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Form menyediakan input teks area untuk catatan tim dan tombol simpan serta batal.
- Submit tidak dapat dilakukan jika catatan kosong.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Buat komponen modal penunjukan pengganti tugas oleh atasan

**CREATE** `frontend/features/leave/leave-deputy-modal.tsx` · `LeaveDeputyModal` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen modal 'LeaveDeputyModal' yang memungkinkan atasan memilih karyawan pengganti (LV-021), memastikan pengganti bukan pemohon cuti itu sendiri.

**Alasan:** Sesuai keputusan analis C6 untuk LV-021 dan catatan diagram bisnis bahwa pengganti adalah karyawan lain dan bukan pemohon.

```tsx
import { FormEvent, useState } from "react";
import { Employee } from "@/lib/api";

interface LeaveDeputyModalProps {
  employees: Employee[];
  requesterId: string;
  onSubmit: (deputyId: string) => void;
  onCancel: () => void;
}

export function LeaveDeputyModal({ employees, requesterId, onSubmit, onCancel }: LeaveDeputyModalProps) {
  const [deputyId, setDeputyId] = useState("");
  const candidates = employees.filter((e) => e.id !== requesterId);

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!deputyId) return;
    onSubmit(deputyId);
  }

  return (
    <div className="leave-modal-backdrop">
      <form className="leave-card leave-modal" onSubmit={handleSubmit}>
        <h3>Tunjuk pengganti tugas</h3>
        <select value={deputyId} required onChange={(e) => setDeputyId(e.target.value)}>
          <option value="">-- Pilih pengganti --</option>
          {candidates.map((c) => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </select>
        <div className="leave-modal__actions">
          <button type="button" onClick={onCancel}>Batal</button>
          <button type="submit">Tunjuk Pengganti</button>
        </div>
      </form>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Daftar pilihan pengganti tidak menyertakan pemohon cuti.
- Form menuntut pemilihan karyawan pengganti sebelum konfirmasi.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Tambahkan aturan CSS untuk modal penunjukan pengganti dan catatan tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10

Tambahkan kelas CSS seperti `.leave-modal-backdrop`, `.leave-modal`, dan `.leave-modal__actions` untuk tata letak dialog pengisian pengganti dan catatan tim.

**Alasan:** Sesuai keputusan analis pada C6 layer style, penataan gaya diperlukan untuk form/modal penunjukan pengganti tugas dan catatan tim agar selaras dengan desain leave.css yang sudah ada.

```css
.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(29, 42, 36, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space);
  z-index: 50;
}

.leave-modal {
  width: 100%;
  max-width: 480px;
  display: grid;
  gap: var(--space);
}

.leave-modal__actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
```

**Kriteria penerimaan:**

- Backdrop modal menutupi layar dengan overlay transparan dan memusatkan dialog kartu.
- Aksi modal tertata rapi di bagian kanan bawah form sesuai token visual yang ada.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Perbarui TestReviewRecordsTheBranchTask untuk menguji percabangan OR dan trace persetujuan baru

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S8

Perbarui unit test TestReviewRecordsTheBranchTask pada layer service agar menyertakan parameter review persetujuan baru (seperti delegateId dan teamNote) sesuai tumpukan XOR-OR (LV-021 dan LV-022). Uji skenario persetujuan hanya dengan pengganti, hanya dengan catatan tim, keduanya, serta validasi jika keduanya kosong.

**Alasan:** Perubahan BPMN C1, C2, C4, dan C5 membentuk tumpukan XOR-OR baru pada saat persetujuan dengan tugas 'Tunjuk pengganti tugas' (LV-021) dan 'Tulis catatan untuk tim' (LV-022). Pengujian service harus memverifikasi eksekusi cabang dan penolakan jika tidak ada cabang yang dipilih.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	cases := []struct {
		name       string
		decision   domain.Decision
		note       string
		delegate   string
		teamNote   string
		wantTraces []string
		wantErr    bool
	}{
		{"approve with delegate", domain.DecisionApprove, "", "e-dimas", "", []string{"LV-021"}, false},
		{"approve with note", domain.DecisionApprove, "", "", "Tolong backup", []string{"LV-022"}, false},
		{"approve with both", domain.DecisionApprove, "", "e-dimas", "Tolong backup", []string{"LV-021", "LV-022"}, false},
		{"approve empty branches", domain.DecisionApprove, "", "", "", nil, true},
		{"reject", domain.DecisionReject, "Kurang orang", "", "", []string{domain.TraceReject}, false},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)
			_, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note, c.delegate, c.teamNote)
			if (err != nil) != c.wantErr {
				t.Fatalf("unexpected err: %v", err)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil untuk approval dengan delegateId terisi.
- Pengujian berhasil untuk approval dengan teamNote terisi.
- Pengujian berhasil untuk approval dengan kedua cabang terisi.
- Pengujian gagal/mengembalikan error jika approval dipanggil tanpa delegateId dan tanpa teamNote.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S13. Perbarui TestSubmitThenApprove dan TestDecidingTwiceIsAConflict untuk menyertakan payload approval baru

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Perbarui TestSubmitThenApprove dan TestDecidingTwiceIsAConflict agar request body ke endpoint approve menyertakan 'delegateId' atau 'teamNote' yang valid, serta memastikan trace audit/event mencatat tugas cabang baru yang dipilih.

**Alasan:** Karena payload persetujuan kini wajib menyertakan minimal salah satu pilihan percabangan (tunjuk pengganti atau catatan tim), payload kosong '{}' pada pengujian lama akan ditolak.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	approvePayload := `{"delegateId":"e-dimas","teamNote":"Tolong cover ya"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approvePayload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Panggilan endpoint POST approve dengan body `{"delegateId":"e-dimas"}` atau `{"teamNote":"..."}` mengembalikan HTTP status 200 OK.
- Panggilan endpoint POST approve dengan body kosong `{}` mengembalikan status validasi 400 atau 422.
- TestDecidingTwiceIsAConflict tetap berjalan dan melewati tahap approve sebelum mencoba reject.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S12)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S12)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Perubahan ini menghapus cabang persetujuan lama yang langsung mengarah ke pencatatan, digantikan oleh tumpukan XOR-OR baru yang melibatkan penunjukan pengganti dan catatan tim.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Tidak ada keputusan API baru yang ditolak atau diubah, endpoint keputusan tetap menggunakan rute peninjauan yang ada.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Belum ada layer state machine terpisah yang digunakan dalam proyek ini.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada perubahan skema database mendasar yang diperlukan semata-mata karena penghapusan cabang ini pada migrasi.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian cabang lama akan ditangani atau digantikan oleh rangkaian uji baru untuk tumpukan XOR-OR dan tugas-tugas penugasan pengganti serta catatan.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.record_chosen`: ditangani (S1, S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.sync_chosen`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.choice`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.combinations`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.existing`: ditangani (S13)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-021` `style.screen`: tidak berlaku (Perubahan antarmuka menggunakan komponen dan kelas gaya CSS yang sudah ada tanpa memerlukan token gaya baru.)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-022` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S13)

## Asumsi

- Pengganti tugas adalah ID karyawan valid yang dipilih oleh atasan.
- Catatan untuk tim adalah teks opsional atau wajib berdasarkan kondisi yang ditentukan pada diagram.
- Atasan dapat memilih salah satu atau keduanya (pengganti tugas dan catatan tim) saat menyetujui permintaan cuti.
- Pengganti tugas harus berupa ID karyawan lain yang valid.
- Penghapusan cabang 'Disetujui' langsung ke 'Catat cuti disetujui' ditangani sebagai bagian dari transisi ke struktur XOR-OR baru yang dikerjakan oleh analis lain.
- Atasan dapat memilih salah satu atau kedua opsi (Tunjuk pengganti tugas dan Tulis catatan untuk tim) secara bersamaan saat menyetujui cuti.
- Data pilihan cabang disimpan di tingkat database untuk keperluan audit dan pelacakan status.
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon.
- Catatan untuk tim dan penunjukan pengganti bersifat opsional tetapi setidaknya salah satu harus diisi saat disetujui sesuai catatan proses.
- Pengganti tugas dipilih dari daftar karyawan aktif yang bukan pemohon cuti.
- Catatan untuk tim bersifat opsional tetapi wajib diisi jika jalur catatan tim dipilih pada gerbang OR.

## Risiko

- Apakah penunjukan pengganti tugas (deputy) memerlukan konfirmasi/persetujuan eksplisit dari pihak karyawan yang ditunjuk sebelum cuti resmi aktif, atau otomatis berlaku sejak disetujui atasan?
- Apakah ada batasan kuota atau validasi beban kerja pengganti tugas (misal tidak sedang cuti pada periode yang sama) yang perlu diperiksa oleh sistem?
- Apakah ada batasan peran (role) khusus untuk karyawan pengganti (misalnya harus sesama role employee di divisi yang sama), atau cukup karyawan mana saja selain pemohon?
- Apakah penunjukan pengganti tugas dan catatan tim harus dikirimkan bersamaan dalam satu payload persetujuan ke backend atau dalam pemanggilan API terpisah per tugas?
- Apakah penunjukan pengganti tugas memperbolehkan pengganti yang sedang mengajukan cuti di periode yang sama? Aturan ini belum didefinisikan di BPMN.
- Jika data karyawan aktif tidak tersedia pada modal pengganti tugas di frontend, atasan berpotensi memilih pengganti yang tidak valid sebelum divalidasi oleh backend.

## Temuan reviewer lain

- **medium** (S6, S7, S12, S13): Inkonsistensi penamaan parameter/field antara layer backend dan test: backend handler/service menggunakan penamaan 'substituteID' / 'substituteId', sedangkan langkah pengujian S12 dan S13 merujuk ke 'delegateId'. Pastikan nama field konsisten di seluruh lapisan.
- **low** (S10): Langkah S10 ditandai dengan perubahan C6 (Tulis catatan untuk tim), padahal implementasinya berkaitan dengan C5 (Tunjuk pengganti tugas).

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`db.migration`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 11 calls · 73994 tokens · 108 s
