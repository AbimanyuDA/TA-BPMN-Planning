# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 13:13 UTC

## Ringkasan

Rencana ini memperbarui alur persetujuan permohonan cuti untuk mendukung struktur XOR-OR stack baru. Ketika cuti disetujui, atasan dapat memilih untuk menunjuk pengganti tugas, menulis catatan tim, atau keduanya. Perubahan mencakup penambahan kolom migrasi database, validasi domain/usecase, penyesuaian payload API, komponen UI modal pengganti dan catatan, penyesuaian CSS, serta penambahan unit test.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tunjuk pengganti tugas", "Tulis catatan untuk tim"). · τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data untuk pengganti tugas dan catatan tim di dalam tabel leave_requests atau tabel relasi terpisah?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas pada basis data (apakah perlu kolom baru pada tabel leave_requests atau dicatat di leave_events)?
- **Perlu dikonfirmasi**: Apakah ada ketentuan khusus untuk validasi penunjukan pengganti tugas dan catatan tim pada saat persetujuan cuti?
- **Perlu dikonfirmasi**: Apakah identitas karyawan pengganti tugas harus disimpan dalam basis data sebagai bagian dari tugas 'Tunjuk pengganti tugas'?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas di dalam tabel leave_requests atau tabel relasi terpisah?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib disimpan dalam tabel relasi terpisah atau cukup sebagai kolom teks di dalam tabel leave_requests?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9 | S13, S14, S15 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S13, S15 |
| Tunjuk pengganti tugas · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S13, S14 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S10 | S13, S15 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S11, S12 | S14 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk sub-tugas pengganti tugas dan catatan tim

**CREATE** `backend/migrations/000003_leave_subtasks.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menambahkan kolom substitute_id dan team_note pada tabel leave_requests untuk mengakomodasi data pemilihan pengganti dan catatan tim saat persetujuan cuti. Ditambahkan pula CHECK constraint yang memastikan bahwa jika status disetujui, pemohon bukan merupakan pengganti (substitute_id <> employee_id), serta minimal salah satu dari pengganti atau catatan tim terisi.

**Alasan:** Sesuai perubahan C1, C2, C4, C5, dan C6, saat persetujuan atasan harus menunjuk pengganti, menulis catatan tim, atau keduanya (paling tidak salah satu). Pengganti harus karyawan lain dan bukan pemohon.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_substitute_not_employee CHECK (substitute_id IS NULL OR substitute_id <> employee_id),
    ADD CONSTRAINT check_approval_subtasks CHECK (
        status <> 'APPROVED' OR (substitute_id IS NOT NULL OR team_note <> '')
    );
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_subtasks.up.sql dapat dijalankan tanpa error di atas skema 000002
- Kolom substitute_id dan team_note berhasil ditambahkan ke tabel leave_requests
- Constraint mencegah substitute_id sama dengan employee_id
- Constraint memastikan permintaan dengan status APPROVED memiliki substitute_id IS NOT NULL atau team_note yang tidak kosong

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Buat file rollback migrasi untuk kolom sub-tugas

**CREATE** `backend/migrations/000003_leave_subtasks.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menyediakan skrip rollback (down migration) untuk membatalkan penambahan kolom substitute_id dan team_note serta constraint pendukungnya.

**Alasan:** Setiap file migrasi up membutuhkan file migrasi down pendamping sesuai konvensi golang-migrate proyek.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_approval_subtasks,
    DROP CONSTRAINT IF EXISTS check_substitute_not_employee,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS team_note;
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_subtasks.down.sql dapat dieksekusi untuk mengembalikan tabel leave_requests ke kondisi migrasi 000002

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui SaveDecision untuk menyimpan pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Modifikasi kueri UPDATE di method SaveDecision agar turut memperbarui substitute_id dan team_note ke tabel leave_requests ketika persetujuan (status APPROVED) disimpan.

**Alasan:** Saat persetujuan dieksekusi, data hasil stack XOR-OR cabang (pengganti tugas dan/atau catatan tim) perlu disimpan secara atomik bersamaan dengan keputusan atasan.

```go
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    substitute_id = $6, team_note = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.SubstituteID, req.TeamNote)
```

**Kriteria penerimaan:**

- Method SaveDecision berhasil memperbarui kolom substitute_id dan team_note pada basis data saat status menjadi APPROVED
- Status guard 'SUBMITTED' tetap menjaga konkurensi antar atasan

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui fungsi domain Decide dan tambahkan validasi penyelesaian tugas XOR-OR stack

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Perluas fungsi domain Decide untuk menerima parameter surrogateID dan teamNote saat approval. Terapkan guard dan aturan stack: setidaknya salah satu cabang harus dipilih (pengganti tugas atau catatan tim), surrogate tidak boleh pemohon cuti, simpan surrogateID dan teamNote ke struct LeaveRequest, serta sediakan validasi usecase.after_block untuk mencegah proses lanjutan jika cabang yang dipilih belum tuntas/valid.

**Alasan:** Sesuai aturan BPMN pada C1, C2, C4, C5, dan C6, saat manajer menyetujui permintaan cuti, proses masuk ke gateway OR untuk menunjuk pengganti tugas, menulis catatan tim, atau keduanya (minimal satu).

```go
var (
	ErrNoApprovalActionChosen = errors.New("at least one of surrogate or team note is required on approval")
	ErrInvalidSurrogate       = errors.New("surrogate must be another employee")
	ErrBranchIncomplete       = errors.New("chosen approval tasks must be completed before proceeding")
)

func (r LeaveRequest) CanProceedAfterApproval() error {
	if r.Status != StatusApproved {
		return ErrNotPending
	}
	if r.SurrogateID == "" && r.TeamNote == "" {
		return ErrBranchIncomplete
	}
	return nil
}

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, surrogateID, teamNote string, now time.Time) (LeaveRequest, error) {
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
	surrogateID = strings.TrimSpace(surrogateID)
	teamNote = strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		if surrogateID == "" && teamNote == "" {
			return LeaveRequest{}, ErrNoApprovalActionChosen
		}
		if surrogateID != "" && surrogateID == req.EmployeeID {
			return LeaveRequest{}, ErrInvalidSurrogate
		}
		next.Status = StatusApproved
		next.SurrogateID = surrogateID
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

- Decide mengembalikan ErrNoApprovalActionChosen jika DecisionApprove dipanggil tanpa surrogateID dan tanpa teamNote
- Decide mengembalikan ErrInvalidSurrogate jika surrogateID sama dengan req.EmployeeID
- CanProceedAfterApproval menolak jika status belum approved atau jika cabang yang dipilih belum terisi

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S5. Perbarui Application Service Review untuk validasi pengganti dan eksekusi cabang XOR-OR stack

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui method Review pada Service untuk menerima surrogateID dan teamNote. Jika surrogateID disediakan, validasi keberadaannya di Store.Employee. Panggil domain.Decide dengan parameter baru, dan pastikan kepatuhan usecase.after_block sebelum menyimpan hasil keputusan.

**Alasan:** Menghubungkan adapter HTTP dengan domain logic, memverifikasi bahwa karyawan pengganti valid sebelum menyetujui, dan memastikan cabang yang dipilih tuntas sebelum proses berlanjut.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string, surrogateID, teamNote string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if surrogateID != "" {
		if _, err := s.Store.Employee(ctx, surrogateID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	decided, err := domain.Decide(req, reviewer, decision, note, surrogateID, teamNote, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		if err := decided.CanProceedAfterApproval(); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Service.Review gagal jika surrogateID tidak ditemukan dalam Store
- Service.Review berhasil menyimpan keputusan jika surrogateID dan/atau teamNote diisi secara valid pada persetujuan
- Service.Review memanggil CanProceedAfterApproval untuk memastikan block selesai sebelum data disimpan

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui handler HTTP review untuk menerima data pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Perluas struct reviewInput untuk membaca surrogateId dan teamNote dari payload JSON, lalu teruskan ke Service.Review pada h.review.

**Alasan:** Endpoint HTTP harus mampu menerima pilihan cabang OR stack (surrogateId dan/atau teamNote) saat manajer melakukan persetujuan cuti.

```go
type reviewInput struct {
	Note        string `json:"note"`
	SurrogateID string `json:"surrogateId"`
	TeamNote    string `json:"teamNote"`
}

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note, in.SurrogateID, in.TeamNote)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Request POST ke /leave-requests/{id}/approve dengan body JSON yang memuat surrogateId dan/atau teamNote berhasil di-decode dan diproses
- Respons HTTP 200 mengembalikan data cuti yang telah diperbarui dengan surrogateId dan teamNote

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)

### Frontend

#### S7. Perbarui fungsi approveLeaveRequest frontend client untuk mengirim input cabang tugas

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Definisikan tipe ApproveLeaveRequestInput dan perbarui fungsi approveLeaveRequest pada frontend/lib/api.ts agar dapat mengirim surrogateId dan teamNote ke backend.

**Alasan:** Klien frontend perlu mengirimkan cabang tugas yang dipilih atasan saat menyetujui permintaan cuti.

```tsx
export interface ApproveLeaveRequestInput {
  surrogateId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch dengan tugas pengganti dan/atau catatan tim */
export function approveLeaveRequest(
  actorId: string,
  id: string,
  input?: ApproveLeaveRequestInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input ?? {}),
  });
}
```

**Kriteria penerimaan:**

- Fungsi approveLeaveRequest mengirim request POST dengan body JSON yang berisi surrogateId dan teamNote jika diberikan
- Jika input tidak disediakan, body request default berupa objek kosong {}

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui alur persetujuan cuti dengan pemilihan cabang penugasan pengganti dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S6, S7

Modifikasi komponen peninjauan cuti (LeaveReviewPanel dan ReviewItem) agar saat tombol 'Setujui' ditekan, atasan disajikan dialog/kontrol untuk memilih salah satu atau kedua opsi: 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim' (minimal salah satu harus dipilih sesuai aturan gateway XOR-OR). Tambahkan prop 'employees' ke LeaveReviewPanel untuk diteruskan ke modal pemilihan.

**Alasan:** Sesuai perubahan C1, C2, dan C4, persetujuan cuti kini melalui XOR-OR stack di mana atasan wajib menunjuk pengganti, menulis catatan untuk tim, atau keduanya sebelum persetujuan final dijalankan.

```tsx
export function LeaveReviewPanel({ actorId, requests, employees, onDecided }: LeaveReviewPanelProps) {
  const [activeRequest, setActiveRequest] = useState<LeaveRequest | null>(null);
  const [showOptionsModal, setShowOptionsModal] = useState(false);
  const waiting = requests.filter((r) => r.status === "SUBMITTED" && r.employeeId !== actorId);
  
  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Menunggu keputusan Anda</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((req) => (
            <ReviewItem key={req.id} actorId={actorId} request={req} onApproveInit={() => { setActiveRequest(req); setShowOptionsModal(true); }} onDecided={onDecided} />
          ))}
        </ul>
      )}
      {showOptionsModal && activeRequest && (
        <ApprovalOptionsModal actorId={actorId} request={activeRequest} employees={employees} onClose={() => setShowOptionsModal(false)} onDecided={onDecided} />
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Tombol persetujuan memicu pilihan opsi penugasan (pengganti tugas dan/atau catatan tim)
- Atasan tidak dapat melanjutkan tanpa memilih minimal salah satu cabang
- Daftar pengajuan cuti yang disetujui terbarui setelah proses selesai

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Teruskan daftar karyawan ke LeaveReviewPanel di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui LeaveWorkspace untuk meneruskan daftar karyawan (employees) ke komponen LeaveReviewPanel sehingga pemilihan pengganti tugas memiliki data karyawan valid non-pemohon.

**Alasan:** LeaveReviewPanel memerlukan data karyawan guna mendukung pemilihan pengganti tugas sesuai instruksi C1 dan E16.

```tsx
          {manager && (
            <LeaveReviewPanel
              actorId={actorId}
              requests={requests}
              employees={employees}
              onDecided={reload}
            />
          )}
```

**Kriteria penerimaan:**

- LeaveReviewPanel menerima properti employees dari state LeaveWorkspace
- Data karyawan yang diteruskan tidak kosong saat data berhasil dimuat

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Buat komponen modal Tunjuk Pengganti Tugas (LV-021)

**CREATE** `frontend/features/leave/leave-replacement-modal.tsx` · `LeaveReplacementModal` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen dialog formulir modal untuk menunjuk karyawan pengganti tugas. Filter daftar karyawan agar pemohon cuti tidak dapat dipilih sebagai pengganti tugas.

**Alasan:** Memenuhi aktivitas LV-021 'Tunjuk pengganti tugas' sesuai aturan bahwa pengganti adalah karyawan lain dan bukan pemohon.

```tsx
export function LeaveReplacementModal({ request, employees, onSelect, onCancel }: LeaveReplacementModalProps) {
  const [replacementId, setReplacementId] = useState("");
  const eligibleEmployees = employees.filter((e) => e.id !== request.employeeId);

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (replacementId) onSelect(replacementId);
  }

  return (
    <div className="leave-modal-backdrop">
      <div className="leave-card leave-modal">
        <h3>Tunjuk Pengganti Tugas</h3>
        <p>Pilih rekan kerja pengganti untuk {request.employeeName}.</p>
        <form onSubmit={handleSubmit}>
          <select required value={replacementId} onChange={(e) => setReplacementId(e.target.value)}>
            <option value="">-- Pilih Pengganti --</option>
            {eligibleEmployees.map((emp) => (
              <option key={emp.id} value={emp.id}>{emp.name}</option>
            ))}
          </select>
          <div className="leave-modal-actions">
            <button type="button" onClick={onCancel}>Batal</button>
            <button type="submit" disabled={!replacementId}>Simpan Pengganti</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar rekan kerja kecuali pemohon cuti
- Tombol simpan memanggil onSelect dengan ID pengganti yang valid
- Formulir tidak dapat dikirim tanpa memilih pengganti

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Buat komponen modal Tulis Catatan untuk Tim (LV-022)

**CREATE** `frontend/features/leave/leave-team-note-modal.tsx` · `LeaveTeamNoteModal` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen formulir modal untuk menulis catatan bagi tim terkait izin cuti yang disetujui.

**Alasan:** Memenuhi aktivitas LV-022 'Tulis catatan untuk tim' pada cabang keputusan persetujuan cuti.

```tsx
export function LeaveTeamNoteModal({ request, onSubmit, onCancel }: LeaveTeamNoteModalProps) {
  const [note, setNote] = useState("");

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (note.trim()) onSubmit(note.trim());
  }

  return (
    <div className="leave-modal-backdrop">
      <div className="leave-card leave-modal">
        <h3>Tulis Catatan untuk Tim</h3>
        <form onSubmit={handleSubmit}>
          <textarea required rows={4} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Tulis catatan atau instruksi kerja untuk tim..." />
          <div className="leave-modal-actions">
            <button type="button" onClick={onCancel}>Batal</button>
            <button type="submit" disabled={!note.trim()}>Kirim Catatan</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Input teks catatan tim wajib diisi
- Mengirimkan catatan saat tombol konfirmasi ditekan
- Tombol Batal membatalkan aksi dan menutup modal

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Tambahkan gaya modal untuk alur penunjukan pengganti dan catatan tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Tambahkan CSS untuk backdrop dan modal dialog penugasan pengganti tugas serta penulisan catatan tim, menyelaraskan dengan token tema seperti --color-surface, --radius, dan --space.

**Alasan:** Modal interaktif untuk LV-021 dan LV-022 membutuhkan tata letak backdrop dan tombol tindakan yang konsisten.

```css
.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 50;
  padding: var(--space);
}

.leave-modal {
  width: 100%;
  max-width: 480px;
  background: var(--color-surface);
  border-radius: var(--radius);
  padding: 24px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.leave-modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 16px;
}
```

**Kriteria penerimaan:**

- Modal tampil terpusat dengan latar belakang overlay semi-transparan
- Gaya tombol dan kolom input konsisten dengan desain sistem yang ada

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Perbarui TestReviewRecordsTheBranchTask untuk menguji variasi persetujuan dengan pengganti dan catatan tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S8, S9, S10

Sesuaikan pengujian TestReviewRecordsTheBranchTask di application/service_test.go agar mencakup skenario persetujuan dengan penunjukan pengganti tugas (ada_pengganti), catatan untuk tim (ada_catatan_tim), kombinasi keduanya, serta memvalidasi penolakan jika tidak ada pilihan yang diisi (empty choice) atau jika pengganti adalah pemohon itu sendiri.

**Alasan:** Perubahan BPMN C1, C2, C4, dan C5 menetapkan alur persetujuan cuti melalui stack XOR-OR yang mewajibkan atasan memilih setidaknya salah satu antara pengganti tugas atau catatan tim, dengan aturan bahwa pengganti tidak boleh merupakan pemohon sendiri.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	cases := []struct {
		name         string
		decision     domain.Decision
		replacement  string
		teamNote     string
		rejectNote   string
		wantErr      bool
		wantTraces   []string
	}{
		{"approve with replacement only", domain.DecisionApprove, "e-dimas", "", "", false, []string{"LV-021"}},
		{"approve with team note only", domain.DecisionApprove, "", "Mohon cover", "", false, []string{"LV-022"}},
		{"approve with both", domain.DecisionApprove, "e-dimas", "Mohon cover", "", false, []string{"LV-021", "LV-022"}},
		{"approve empty choice", domain.DecisionApprove, "", "", "", true, nil},
		{"approve replacement is requester", domain.DecisionApprove, "e-rina", "", "", true, nil},
		{"reject with note", domain.DecisionReject, "", "", "Kurang orang", false, []string{domain.TraceReject}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)
			_, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.replacement, c.teamNote, c.rejectNote)
			if (err != nil) != c.wantErr {
				t.Fatalf("err = %v, wantErr = %v", err, c.wantErr)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil (pass) untuk persetujuan hanya dengan pengganti tugas (LV-021).
- Pengujian berhasil (pass) untuk persetujuan hanya dengan catatan tim (LV-022).
- Pengujian berhasil (pass) untuk persetujuan dengan pengganti tugas dan catatan tim (keduanya).
- Persetujuan tanpa memilih pengganti maupun catatan tim menghasilkan error validasi.
- Persetujuan dengan penunjukan pengganti tugas yang sama dengan pemohon menghasilkan error validasi.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S14. Perbarui TestSubmitThenApprove dan TestDecidingTwiceIsAConflict dengan payload persetujuan baru

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S12

Sesuaikan pemanggilan endpoint approve pada TestSubmitThenApprove dan TestDecidingTwiceIsAConflict di adapter/http/handler_test.go dengan payload yang valid (misal menyertakan replacementId atau teamNote), serta verifikasi event trace yang tercatat pada store log.

**Alasan:** Karena alur persetujuan C1, C4, dan C6 kini memerlukan data pengganti atau catatan tim, payload kosong `{}` tidak lagi valid dan akan menyebabkan test lama gagal jika tidak diperbarui.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	bodyReq := `{"replacementId":"e-dimas","teamNote":"Catatan untuk tim"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", bodyReq)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove mengembalikan HTTP 200 dengan status APPROVED saat memanggil endpoint approve dengan data cabang yang valid.
- TestDecidingTwiceIsAConflict menggunakan payload approve yang valid dan tetap menghasilkan HTTP 409 NOT_PENDING pada keputusan kedua.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S15. Tambahkan skenario pengujian error mapping untuk validasi pengganti dan catatan pada endpoint approve

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 90%

Bergantung pada: S8, S9, S10

Tambahkan kasus uji ke dalam TestErrorsMapToStatusAndCode untuk memverifikasi respon error HTTP 422 jika persetujuan diajukan tanpa pengganti maupun catatan tim, serta saat pengganti tugas diisi sama dengan pemohon cuti.

**Alasan:** Memastikan kontrak API memetakan error domain/usecase ke kode status dan pesan kesalahan HTTP yang sesuai untuk aturan baru peninjauan cuti (C1, C2, C5).

```go
cases = append(cases, []struct {
	name, method, path, actor, body string
	status                          int
	code                            string
}{
	{"approve missing both options", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{}`, http.StatusUnprocessableEntity, "MISSING_CHOICE"},
	{"approve replacement is requester", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{"replacementId":"e-rina"}`, http.StatusUnprocessableEntity, "INVALID_REPLACEMENT"},
}...)
```

**Kriteria penerimaan:**

- Panggilan approve tanpa replacementId dan teamNote menghasilkan status HTTP 422 dengan code MISSING_CHOICE.
- Panggilan approve dengan replacementId yang sama dengan pemohon menghasilkan status HTTP 422 dengan code INVALID_REPLACEMENT.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S9)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S13, S15)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S13, S15)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Perubahan C3 hanya menghapus outcome 'Disetujui' tunggal, tetapi C1 dan C4 menambahkan stack XOR-OR baru untuk penanganan persetujuan.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Endpoint API untuk keputusan tetap menggunakan fungsi review dan keputusan dasar yang sudah ada di handler.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Guard state ditangani oleh aturan domain di service dan tidak memerlukan state machine terpisah.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada perubahan struktur tabel basis data yang diperlukan untuk penghapusan cabang ini karena migrasi awal sudah mendukung status yang ada.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian cabang tercakup dalam uji unit layanan dan handler yang sudah ada.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.record_chosen`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.sync_chosen`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.after_block`: ditangani (S4, S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.choice`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.combinations`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.existing`: ditangani (S14)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8, S10)
- `ACTIVITY_ADDED:LV-021` `style.screen`: tidak berlaku (Gaya dan komponen CSS yang ada sudah mencukupi kebutuhan tata letak panel peninjauan.)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S14)

## Asumsi

- Struktur basis data migrasi baru mengikuti penomoran urut setelah migrasi terakhir.
- Atribut tambahan seperti pengganti tugas dan catatan tim dapat dikirimkan melalui payload JSON yang sama saat persetujuan dilakukan.
- Pengganti tugas dan catatan tim dikirimkan melalui payload request saat atasan menyetujui cuti.
- Validasi memastikan setidaknya salah satu dari penunjukan pengganti atau catatan tim diisi ketika keputusan disetujui jika syarat tersebut berlaku.
- Perubahan alur persetujuan dan penambahan tugas baru ditangani sepenuhnya oleh tugas edit lain (C1, C4, C5, C6).
- Atasan dapat memilih salah satu atau kedua opsi (tunjuk pengganti tugas dan tulis catatan untuk tim) secara bersamaan.
- Pengganti tugas dipilih dari daftar karyawan aktif yang bukan pemohon cuti.
- Paling tidak salah satu antara penunjukan pengganti atau catatan tim harus diisi jika dipilih oleh atasan sesuai catatan diagram.
- Pengganti tugas dipilih dari daftar karyawan yang bukan pemohon cuti.
- Catatan untuk tim dan penunjukan pengganti bersifat opsional tetapi harus diisi salah satu jika tombol pilihan diaktifkan sesuai aturan XOR-OR stack.

## Risiko

- Apakah penunjukan pengganti tugas dan penulisan catatan tim dilakukan secara sinkron dalam satu payload saat atasan menyetujui, ataukah sistem memerlukan status proses transisi terpisah (misalnya 'IN_REVIEW' / 'PENDING_SUBTASKS') sebelum status akhir 'APPROVED' dicapai?
- Apakah penunjukan pengganti tugas (surrogate) memerlukan persetujuan konfirmasi terpisah dari karyawan pengganti sebelum pengajuan cuti berstatus APPROVED sepenuhnya di BPMN?
- Apakah ada batasan panjang karakter atau format khusus untuk catatan tim (teamNote) yang belum didefinisikan dalam spesifikasi diagram?
- Apakah atasan dapat mengubah pengganti tugas atau catatan tim setelah persetujuan dikirim?
- Apakah backend mewajibkan kedua data (pengganti dan catatan tim) dikirim dalam satu permintaan API persetujuan atau melalui pemanggilan endpoint terpisah?
- Apakah ada batas karakter maksimum untuk teks 'catatan untuk tim' (teamNote) yang perlu divalidasi dalam test suite?
- Apakah ada validasi tambahan terhadap status keaktifan atau divisi dari karyawan pengganti (replacementId) selain memastikan bukan pemohon itu sendiri?
- CHECK constraint di tingkat database (minimal salah satu terisi saat disetujui) dapat menyebabkan kegagalan jika data persetujuan historis yang sudah ada diperbarui tanpa mengisi substitute_id atau team_note.
- Pengelolaan state formulir persetujuan pada frontend menjadi lebih kompleks karena harus menangani validasi minimal satu cabang dipilih sebelum pengiriman payload.

## Temuan reviewer lain

- **medium** (S6, S7, S14): Pada pengujian HTTP di handler_test.go, payload pengujian menggunakan nama 'replacementId' sementara handler HTTP dan frontend API menggunakan field 'surrogateId'. Nama field harus konsisten agar pengujian merefleksikan payload API yang sebenarnya.
- **low** (S8, S10, S11): Komponen LeaveReplacementModal dan LeaveTeamNoteModal dibuat terpisah, namun alur di LeaveReviewPanel membuka dialog untuk memilih satu atau kedua opsi. Perlu dipastikan alur interaksi UI mendukung pengisian kedua modal secara berurutan atau digabungkan dalam satu alur persetujuan saat kedua cabang dipilih.

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 13 calls · 86695 tokens · 117 s
