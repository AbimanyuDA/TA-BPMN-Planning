# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:21 UTC

## Ringkasan

Rencana perubahan mengimplementasikan tumpukan XOR-OR pada persetujuan cuti. Alur persetujuan diperbarui agar mewajibkan atasan memilih minimal salah satu atau kedua cabang inklusif: menunjuk karyawan pengganti tugas (bukan pemohon) dan/atau menulis catatan untuk tim. Perubahan mencakup penambahan kolom dan constraint pada database, validasi domain serta use case, pembaruan API handler dan antarmuka frontend, beserta pengujian menyeluruh di backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tunjuk pengganti tugas", "Tulis catatan untuk tim"). · τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah ada batas karakter maksimal untuk catatan tim yang ditulis oleh atasan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S1, S4, S5, S6 | S7, S8 | S12, S13, S14 |
| Tunjuk pengganti tugas · `ADD_DECISION` | - | S1, S4, S5, S6 | S7, S8 | S12, S14, S15 |
| Tinjau permintaan cuti · `REMOVE_BRANCH` | - | S1, S4 | - | S13, S14 |
| Tunjuk pengganti tugas · `STACK_FORMED` | S2, S3 | S1, S4, S5, S6 | S7, S8 | S12, S13, S14, S15 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S2, S3 | S1, S4, S5, S6 | S7, S8, S9, S10, S11 | S12, S13, S14, S15 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S2, S3 | S1, S4, S5, S6 | S7, S8, S9, S10, S11 | S13, S14, S15 |

## Langkah per lapisan

### Database

#### S2. Tambah kolom substitute_id dan team_note serta constraint pendukung pada leave_requests

**CREATE** `backend/migrations/000003_add_review_branches.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Buat file migrasi SQL baru 000003_add_review_branches.up.sql untuk menambahkan kolom substitute_id (TEXT REFERENCES employees(id)) dan team_note (TEXT NOT NULL DEFAULT '') ke tabel leave_requests. Tambahkan CHECK constraint bahwa jika status 'APPROVED', minimal salah satu dari substitute_id IS NOT NULL atau team_note <> '' harus terpenuhi (mencerminkan inclusive OR split pada stack C4/C5/C6), serta substitute_id tidak boleh sama dengan employee_id.

**Alasan:** Sesuai alur BPMN baru dan checklist db.schema/state.record_chosen, saat atasan menyetujui permintaan cuti, atasan wajib memilih setidaknya satu: menunjuk pengganti tugas (C5) atau menulis catatan untuk tim (C6). Migrasi skema menambahkan kolom substitute_id dan team_note untuk merekam keputusan cabang ini.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_substitute_not_self CHECK (substitute_id IS NULL OR substitute_id <> employee_id),
    ADD CONSTRAINT check_approval_branches CHECK (
        status <> 'APPROVED' OR (substitute_id IS NOT NULL OR team_note <> '')
    );
```

**Kriteria penerimaan:**

- Migrasi 000003_add_review_branches.up.sql dapat dijalankan tanpa error pada PostgreSQL.
- Kolom substitute_id terpasang sebagai foreign key ke tabel employees(id) dan bernilai nullable.
- Kolom team_note terpasang dengan tipe TEXT NOT NULL DEFAULT ''.
- Constraint check_substitute_not_self menolak nilai substitute_id yang sama dengan employee_id.
- Constraint check_approval_branches menolak baris dengan status APPROVED jika substitute_id NULL dan team_note kosong.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S3. Rollback kolom substitute_id dan team_note dari tabel leave_requests

**CREATE** `backend/migrations/000003_add_review_branches.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Buat file migrasi rollback SQL 000003_add_review_branches.down.sql untuk mencabut kolom substitute_id dan team_note beserta constraint yang dibuat pada file up migration.

**Alasan:** Setiap file migrasi up wajib memiliki padanan down migration yang dapat membatalkan perubahan struktur skema secara bersih.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_approval_branches,
    DROP CONSTRAINT IF EXISTS check_substitute_not_self,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS substitute_id;
```

**Kriteria penerimaan:**

- Migrasi down dapat dijalankan dan mengembalikan struktur leave_requests ke kondisi migrasi 000002 tanpa error.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S1. Perbarui SaveDecision untuk menyimpan substitute_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Modifikasi fungsi SaveDecision pada Store PostgreSQL agar menyertakan pembaruan kolom substitute_id dan team_note saat memperbarui status keputusan cuti (UPDATE leave_requests SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5, substitute_id = $6, team_note = $7 WHERE id::text = $1 AND status = 'SUBMITTED'). Guard status = 'SUBMITTED' tetap dipertahankan untuk mencegah kondisi balapan antar-peninjau.

**Alasan:** Saat keputusan 'APPROVED' dicatat (Catat cuti disetujui), data penunjukan pengganti tugas (C5) dan/atau catatan untuk tim (C6) yang dipilih dalam XOR-OR stack disimpan bersamaan dalam transaksi yang sama ke tabel leave_requests.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5, substitute_id = $6, team_note = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt, req.SubstituteID, req.TeamNote)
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

- Pemanggilan SaveDecision dengan status APPROVED berhasil menyimpan nilai SubstituteID dan TeamNote ke basis data.
- Pemanggilan SaveDecision saat status bukan SUBMITTED mengembalikan domain.ErrConflict.
- Nilai payload event yang dicatat oleh helper event() memuat field SubstituteID dan TeamNote terbaru.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui entitas domain LeaveRequest dan method Decide untuk mendukung penunjukan pengganti dan catatan tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui struct LeaveRequest dengan menambahkan field SubstituteID (*string) dan TeamNote (string). Tambahkan error sentinel baru: ErrSelfSubstitute (pengganti tidak boleh diri sendiri) dan ErrBranchRequired (persetujuan membutuhkan minimal salah satu cabang: pengganti atau catatan tim). Perbarui fungsi Decide untuk menerima parameter substituteID (*string) dan teamNote (string). Ketika decision == DecisionApprove, validasi bahwa minimal salah satu cabang dipilih: substituteID tidak nil/kosong atau teamNote tidak kosong setelah di-trim. Jika substituteID diisi, pastikan nilainya tidak sama dengan req.EmployeeID. Pada persetujuan, tetapkan status menjadi StatusApproved, simpan SubstituteID dan TeamNote. Cabang DecisionReject tetap mewajibkan note (review_note) dan status menjadi StatusRejected.

**Alasan:** Sesuai aturan BPMN pada stack XOR-OR persetujuan cuti, atasan harus memilih setidaknya satu opsi (menunjuk pengganti, menulis catatan tim, atau keduanya) saat menyetujui, dan pengganti bukan pemohon.

```go
var (
	ErrSelfSubstitute = errors.New("substitute cannot be requester")
	ErrBranchRequired = errors.New("at least one branch is required for approval")
)

type LeaveRequest struct {
	// existing fields...
	SubstituteID *string
	TeamNote     string
}

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, substituteID *string, teamNote string, now time.Time) (LeaveRequest, error) {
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
	teamNote = strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		hasSubstitute := substituteID != nil && strings.TrimSpace(*substituteID) != ""
		hasTeamNote := teamNote != ""
		if !hasSubstitute && !hasTeamNote {
			return LeaveRequest{}, ErrBranchRequired
		}
		if hasSubstitute && *substituteID == req.EmployeeID {
			return LeaveRequest{}, ErrSelfSubstitute
		}
		if hasSubstitute {
			cleanSub := strings.TrimSpace(*substituteID)
			next.SubstituteID = &cleanSub
		}
		next.TeamNote = teamNote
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

- Decide mengembalikan ErrBranchRequired jika DecisionApprove dipanggil tanpa substituteID dan tanpa teamNote
- Decide mengembalikan ErrSelfSubstitute jika substituteID sama dengan employee_id pemohon
- Decide berhasil mengubah status ke StatusApproved jika salah satu atau kedua opsi diisi valid
- Decide tetap menolak jika reviewer bukan manager atau mereview pengajuannya sendiri

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S5. Perbarui Service.Review untuk menerima parameter substituteId dan teamNote serta memvalidasi penerima pengganti

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui signature method Review pada Service untuk menerima input cabang persetujuan: substituteID *string dan teamNote string. Jika substituteID diberikan, panggil s.Store.Employee untuk memastikan pegawai pengganti ada di database. Teruskan substituteID dan teamNote ke domain.Decide, lalu simpan melalui s.Store.SaveDecision.

**Alasan:** Application service mengoordinasikan eksekusi use case Tinjau permintaan cuti (LV-002) dan mempersiapkan data lengkap untuk disimpan oleh Store.SaveDecision.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string, substituteID *string, teamNote string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if substituteID != nil && *substituteID != "" {
		if _, err := s.Store.Employee(ctx, *substituteID); err != nil {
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

- Review memvalidasi keberadaan pegawai pengganti jika substituteID diisi
- Review memanggil domain.Decide dengan substituteID dan teamNote yang diteruskan
- Review memanggil s.Store.SaveDecision dengan request hasil domain.Decide

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui payload reviewInput, mapping error, dan method review pada HTTP handler

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Perbarui struct reviewInput pada handler HTTP agar memuat field `SubstituteID *string `json:"substituteId"`` dan `TeamNote string `json:"teamNote"``. Tambahkan entri pemetaan error pada tabel failures untuk domain.ErrBranchRequired (HTTP 422, code: INVALID_BRANCHES, message: "Persetujuan wajib menunjuk pengganti atau mengisi catatan tim.") dan domain.ErrSelfSubstitute (HTTP 422, code: SELF_SUBSTITUTE, message: "Pengganti tidak boleh pemohon cuti."). Perbarui pemanggilan s.Service.Review di fungsi review agar menyertakan in.SubstituteID dan in.TeamNote.

**Alasan:** Endpoint HTTP POST /leave-requests/{id}/approve harus dapat menerima pilihan cabang persetujuan (pengganti dan/atau catatan tim) dan mengembalikan respons kesalahan yang sesuai dengan validasi domain.

```go
type reviewInput struct {
	Note         string  `json:"note"`
	SubstituteID *string `json:"substituteId"`
	TeamNote     string  `json:"teamNote"`
}

// di dalam deklarasi failures:
// {domain.ErrBranchRequired, http.StatusUnprocessableEntity, problem{"INVALID_BRANCHES", "Persetujuan wajib menunjuk pengganti atau mengisi catatan tim."}},
// {domain.ErrSelfSubstitute, http.StatusUnprocessableEntity, problem{"SELF_SUBSTITUTE", "Pengganti tidak boleh pemohon cuti."}},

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

- Request POST ke /leave-requests/{id}/approve dapat mengirimkan JSON body dengan `substituteId` dan/atau `teamNote`
- Mengembalikan status HTTP 422 INVALID_BRANCHES jika menyetujui tanpa kedua cabang
- Mengembalikan status HTTP 422 SELF_SUBSTITUTE jika substituteId sama dengan requester ID

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui antarmuka LeaveRequest dan fungsi approveLeaveRequest untuk mendukung substituteId dan teamNote

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Perbarui antarmuka TypeScript `LeaveRequest` dengan properti opsional `substituteId?: string | null` dan `teamNote?: string`. Tambahkan antarmuka `ApproveLeaveInput` yang berisi `{ substituteId?: string; teamNote?: string }`. Perbarui fungsi `approveLeaveRequest(actorId: string, id: string, input?: ApproveLeaveInput)` agar mengirim payload JSON yang memuat substituteId dan/atau teamNote.

**Alasan:** Client TypeScript perlu merefleksikan perubahan skema data cuti dan mengirim payload persetujuan baru ke backend sesuai perubahan alur BPMN.

```ts
export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "APPROVED" | "REJECTED";
  reviewerId?: string | null;
  reviewNote?: string;
  substituteId?: string | null;
  teamNote?: string;
  createdAt: string;
  decidedAt?: string | null;
}

export interface ApproveLeaveInput {
  substituteId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch with substitute/teamNote */
export function approveLeaveRequest(actorId: string, id: string, input: ApproveLeaveInput = {}): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Interface LeaveRequest memiliki substituteId dan teamNote
- approveLeaveRequest menerima parameter input opsional dan mengirimkannya dalam format JSON ke endpoint approve
- Typecheck TypeScript lolos tanpa error

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui LeaveReviewPanel dan ReviewItem untuk input cabang persetujuan (pengganti tugas dan catatan tim)

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S6, S7

Perbarui komponen `LeaveReviewPanel` dan `ReviewItem` untuk menerima daftar karyawan (`employees: Employee[]`). Pada `ReviewItem`, tambahkan state untuk `substituteId` dan `teamNote`. Saat menyetujui, pastikan minimal salah satu dari `substituteId` atau `teamNote` diisi. Buat dropdown/pilihan pengganti yang mengecualikan pemohon cuti (`request.employeeId`). Validasi input sebelum memanggil `approveLeaveRequest(actorId, request.id, { substituteId, teamNote })`. Jika validasi gagal (kedua cabang kosong), tampilkan pesan error 'Pilih pengganti atau isi catatan tim untuk menyetujui.'

**Alasan:** Sesuai BPMN stack C4/C5/C6 dan keputusan analis [ui.decision, ui.outcome, ui.choice, ui.screen], atasan yang menyetujui cuti harus menunjuk pengganti tugas, menulis catatan untuk tim, atau keduanya sebelum persetujuan disimpan.

```tsx
interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onDecided: (req: LeaveRequest) => void;
}

function ReviewItem({ actorId, request, employees, onDecided }: ReviewItemProps) {
  const [note, setNote] = useState("");
  const [substituteId, setSubstituteId] = useState("");
  const [teamNote, setTeamNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const eligibleSubstitutes = employees.filter((e) => e.id !== request.employeeId);

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "approve" && !substituteId && teamNote.trim() === "") {
      setError("Pilih pengganti atau isi catatan tim untuk menyetujui.");
      return;
    }
    setBusy(true);
    try {
      const decided = decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, { substituteId: substituteId || undefined, teamNote: teamNote.trim() || undefined })
        : await rejectLeaveRequest(actorId, request.id, note);
      onDecided(decided);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
    } finally {
      setBusy(false);
    }
  }
```

**Kriteria penerimaan:**

- Tombol 'Setujui' memvalidasi bahwa minimal salah satu dari pilihan pengganti tugas atau catatan tim terisi.
- Dropdown pengganti tugas tidak menampilkan pemohon cuti (karyawan pemohon tidak dapat dipilih sebagai pengganti).
- Pemanggilan `approveLeaveRequest` meneruskan parameter substituteId dan/atau teamNote yang telah diisi.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S9. Teruskan data karyawan dan properti pendukung ke LeaveReviewPanel dan LeaveList

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Modifikasi `LeaveWorkspace` agar meneruskan prop `employees` ke `LeaveReviewPanel` dan menyediakan pemetaan nama pengganti untuk `LeaveList`. Pastikan state `employees` yang telah dimuat dari API diteruskan sehingga peninjau dapat memilih karyawan pengganti tugas.

**Alasan:** Komponen `LeaveReviewPanel` membutuhkan daftar karyawan untuk memilih pengganti selain pemohon, dan `LeaveList` memerlukan informasi karyawan untuk menampilkan rincian delegasi tugas dan catatan tim.

```tsx
          {manager && (
            <LeaveReviewPanel
              actorId={actorId}
              requests={requests}
              employees={employees}
              onDecided={reload}
            />
          )}
          <LeaveList
            title={manager ? "Semua permintaan cuti" : "Permintaan saya"}
            requests={requests}
            employees={employees}
            showEmployee={manager}
          />
```

**Kriteria penerimaan:**

- LeaveReviewPanel menerima properti `employees` dari state LeaveWorkspace.
- Data permintaan cuti yang diperbarui dimuat ulang (`reload`) setelah atasan membuat keputusan persetujuan cuti.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Tampilkan pengganti tugas dan catatan tim pada tabel daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 90%

Bergantung pada: S6, S7

Perbarui `LeaveList` untuk menampilkan kolom atau keterangan pengganti tugas (`substituteId`) dan catatan tim (`teamNote`) pada baris permintaan cuti yang telah disetujui. Gunakan daftar karyawan atau fungsi helper untuk mencari nama pengganti berdasarkan `substituteId`.

**Alasan:** Sesuai spesifikasi analis [ui.status_label], karyawan dan tim perlu melihat informasi penunjukan pengganti tugas dan catatan tim yang dimasukkan oleh atasan.

```tsx
interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  employees?: Employee[];
  showEmployee?: boolean;
}

// di dalam render <tbody>:
{requests.map((r) => {
  const substitute = employees?.find((e) => e.id === r.substituteId);
  return (
    <tr key={r.id}>
      {showEmployee && <td>{r.employeeName}</td>}
      <td>{formatRange(r.startDate, r.endDate)}</td>
      <td>{r.days}</td>
      <td>
        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
      </td>
      <td>
        <div>{r.reviewNote || "—"}</div>
        {r.substituteId && <div className="leave-substitute">Pengganti: {substitute ? substitute.name : r.substituteId}</div>}
        {r.teamNote && <div className="leave-team-note">Catatan tim: {r.teamNote}</div>}
      </td>
    </tr>
  );
})}
```

**Kriteria penerimaan:**

- Kolom detail/catatan menampilkan informasi nama karyawan pengganti jika `substituteId` ada.
- Kolom detail/catatan menampilkan `teamNote` jika ada pada baris permintaan cuti.
- Jika `substituteId` dan `teamNote` kosong atau permintaan ditolak/menunggu, tampilan tetap rapi tanpa merusak tata letak tabel.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Tambahkan gaya CSS untuk form persetujuan (pengganti & catatan tim) dan rincian tabel

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10

Tambahkan class CSS untuk form input cabang persetujuan pada panel review (`.leave-review__branches`, `.leave-review__branch-field`, `.leave-review__actions`) serta kelas pelengkap di tabel daftar cuti (`.leave-substitute`, `.leave-team-note`). Gunakan token CSS yang telah didefinisikan seperti `var(--space)`, `var(--radius)`, `var(--color-ink-muted)`, dan `var(--color-line)`.

**Alasan:** Sesuai checklist [style.screen], komponen baru untuk input penunjukan pengganti tugas dan catatan tim memerlukan styling yang konsisten dengan desain sistem yang ada.

```css
.leave-review__branches {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px solid var(--color-line);
}

.leave-review__branch-field label {
  display: block;
  font-size: 0.8125rem;
  font-weight: 500;
  margin-bottom: 4px;
  color: var(--color-ink);
}

.leave-substitute,
.leave-team-note {
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
  margin-top: 2px;
}
```

**Kriteria penerimaan:**

- Input cabang penunjukan pengganti dan catatan tim ditampilkan rapi dalam container berbatas garis dengan token warna yang sesuai.
- Teks pengganti dan catatan tim pada baris tabel cuti memiliki ukuran font sekunder dan kontras yang proporsional.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Tambah unit test domain LeaveRequest untuk validasi kombinasi cabang OR-split persetujuan

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Menambahkan test fungsi domain `Decide` untuk cabang persetujuan (DecisionApprove) dengan berbagai skenario cabang: (1) gagal dengan `ErrBranchRequired` jika substituteID dan teamNote keduanya kosong/nil, (2) berhasil jika hanya substituteID yang diisi (dengan verifikasi nilai substituteID tersimpan), (3) berhasil jika hanya teamNote yang diisi (dengan verifikasi teamNote tersimpan), (4) berhasil jika keduanya diisi, dan (5) gagal dengan `ErrSelfSubstitute` jika substituteID sama dengan employee pemohon cuti.

**Alasan:** Sesuai keputusan arsitektur C2, C4, dan C5 serta aturan bisnis BPMN bahwa atasan harus memilih setidaknya salah satu cabang (pengganti atau catatan tim) dan pengganti tidak boleh merupakan pemohon itu sendiri.

```go
func TestDecideBranches(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	sub := "e-dimas"
	self := "e-rina"

	cases := []struct {
		name       string
		substitute *string
		teamNote   string
		wantErr    error
	}{
		{"empty branches", nil, "", ErrBranchRequired},
		{"self substitute", &self, "", ErrSelfSubstitute},
		{"only substitute", &sub, "", nil},
		{"only team note", nil, "Tolong bantu", nil},
		{"both branches", &sub, "Tolong bantu", nil},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			got, err := Decide(req, budi, DecisionApprove, "", c.substitute, c.teamNote, now)
			if !errors.Is(err, c.wantErr) {
				t.Fatalf("want %v, got %v", c.wantErr, err)
			}
			if c.wantErr == nil && got.Status != StatusApproved {
				t.Fatalf("want APPROVED, got %v", got.Status)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Decide mengembalikan ErrBranchRequired jika substituteID nil/kosong dan teamNote kosong
- Decide mengembalikan ErrSelfSubstitute jika substituteID sama dengan req.EmployeeID
- Decide berhasil dan mengembalikan StatusApproved saat hanya substituteID, hanya teamNote, atau keduanya diisi

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S13. Perbarui TestReviewRecordsTheBranchTask untuk menguji pemanggilan Review dengan kombinasi cabang

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Perbarui fungsi test `TestReviewRecordsTheBranchTask` agar memanggil method `svc.Review` dengan parameter baru `substituteID *string` dan `teamNote string`. Tambahkan skenario untuk menguji persetujuan dengan penunjukan pengganti tugas, persetujuan dengan catatan tim, penolakan jika pengganti tidak terdaftar di store, dan penolakan jika tidak ada cabang yang dipilih.

**Alasan:** Signature `Service.Review` diubah untuk menerima parameter cabang (`substituteID` dan `teamNote`). Test unit usecase harus memverifikasi delegasi ke domain dan store serta memastikan trace event yang dicatat sesuai.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	sub := "e-dimas"
	for _, c := range []struct {
		name       string
		decision   domain.Decision
		note       string
		substitute *string
		teamNote   string
		wantStatus domain.Status
		wantTrace  string
	}{
		{"approve with substitute", domain.DecisionApprove, "", &sub, "", domain.StatusApproved, domain.TraceApprove},
		{"approve with team note", domain.DecisionApprove, "", nil, "Pekerjaan dibagi", domain.StatusApproved, domain.TraceApprove},
		{"reject with note", domain.DecisionReject, "Tim kurang orang", nil, "", domain.StatusRejected, domain.TraceReject},
	} {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)

			got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note, c.substitute, c.teamNote)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != c.wantStatus || store.Log[1].Trace != c.wantTrace {
				t.Fatalf("got %s with events %+v", got.Status, store.Log)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- svc.Review dapat dipanggil dengan parameter substituteID dan teamNote
- Persetujuan dengan penunjukan pengganti berhasil dan menghasilkan status StatusApproved serta log trace yang sesuai
- Persetujuan dengan catatan tim berhasil dan menghasilkan status StatusApproved
- Penolakan dengan review note tetap berfungsi dan menghasilkan StatusRejected

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S14. Perbarui unit test LeaveReviewPanel untuk input cabang pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Perbarui file `leave-review-panel.test.tsx` untuk menyertakan mock data `employees: Employee[]` pada render `LeaveReviewPanel`. Hapus skenario lama 'approves without a note' yang mengirim persetujuan tanpa parameter cabang. Tambahkan pengujian baru: (1) validasi error saat tombol 'Setujui' diklik tanpa memilih pengganti dan tanpa mengisi catatan tim, (2) daftar dropdown pengganti tidak menyertakan pemohon cuti itu sendiri, (3) pemanggilan `approveLeaveRequest` dengan payload `{ substituteId }` saat pengganti dipilih, (4) pemanggilan dengan payload `{ teamNote }` saat catatan tim diisi, dan (5) pemanggilan dengan kedua cabang terisi.

**Alasan:** Sesuai perubahan C1-C6 pada UI LeaveReviewPanel, komponen sekarang membutuhkan prop `employees`, menyediakan interaksi form cabang persetujuan, dan memanggil `approveLeaveRequest` dengan opsi `substituteId` dan/atau `teamNote`.

```tsx
const employees = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" as const },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" as const },
  { id: "e-budi", name: "Budi", role: "MANAGER" as const },
];

it("validates at least one branch is selected on approve", async () => {
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={vi.fn()} />);
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByText("Pilih pengganti atau isi catatan tim untuk menyetujui.")).toBeInTheDocument();
});

it("approves with substitute selected", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED", substituteId: "e-dimas" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={onDecided} />);
  await userEvent.selectOptions(screen.getByRole("combobox", { name: /pengganti/i }), "e-dimas");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("e-budi", "r1", { substituteId: "e-dimas", teamNote: undefined });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- LeaveReviewPanel menampilkan pesan validasi 'Pilih pengganti atau isi catatan tim untuk menyetujui.' ketika klik Setujui tanpa memilih cabang
- Opsi pemohon cuti ('Rina') tidak muncul dalam pilihan pengganti tugas
- approveLeaveRequest dipanggil dengan payload substituteId dan/atau teamNote yang sesuai saat form cabang diisi dan disetujui

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S15. Perbarui TestSubmitThenApprove dan TestErrorsMapToStatusAndCode pada HTTP handler test

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Perbarui payload panggilan POST ke endpoint `/approve` pada `TestSubmitThenApprove` dan `TestDecidingTwiceIsAConflict` agar mengirimkan cabang persetujuan yang valid (`{"substituteId":"e-dimas"}`). Tambahkan kasus uji baru pada `TestErrorsMapToStatusAndCode` untuk memverifikasi pemetaan HTTP 422 untuk error `INVALID_BRANCHES` (payload kosong `{}`) dan `SELF_SUBSTITUTE` (memilih pengganti diri sendiri). Tambahkan pula tes `TestApproveInclusiveBranches` yang menguji kombinasi payload cabang persetujuan yang sah via HTTP.

**Alasan:** Handler review input sekarang memerlukan cabang OR-split yang valid saat keputusan persetujuan dikirim. Mengirim payload `{}` pada endpoint `/approve` kini memicu HTTP 422 INVALID_BRANCHES, sehingga pengujian yang ada harus disesuaikan dan pengujian baru untuk error tersebut harus ditambahkan.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	payload := `{"substituteId":"e-dimas","teamNote":"Tolong backup ticket"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", payload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- POST ke /approve dengan payload kosong {} mengembalikan HTTP 422 dengan code 'INVALID_BRANCHES'
- POST ke /approve dengan substituteId pemohon cuti mengembalikan HTTP 422 dengan code 'SELF_SUBSTITUTE'
- POST ke /approve dengan substituteId atau teamNote yang valid berhasil dengan HTTP 200 dan status APPROVED

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S12, S13, S14)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S12, S14, S15)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Opsi keputusan 'Setujui' tidak dihapus dari UI peninjauan melainkan dialihkan menuju percabangan berikutnya (XOR-OR stack/pilihan penunjukan pengganti atau catatan tim) yang ditangani oleh perubahan terkait C1/C2.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan persetujuan tidak ditolak atau dihilangkan dari API, melainkan diteruskan ke langkah lanjutan dalam proses alur kerja baru.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: ditangani (S1, S4)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada data riwayat atau status pada cabang lama yang perlu dimigrasikan secara retroaktif karena status SUBMITTED tetap menunggu dan APPROVED tetap valid untuk rekaman historis.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: ditangani (S13, S14)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.record_chosen`: ditangani (S1, S2, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.sync_chosen`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.after_block`: ditangani (S4, S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.choice`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.combinations`: ditangani (S12, S13, S14, S15)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.ui`: ditangani (S14)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.existing`: ditangani (S13, S14, S15)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-021` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S13, S14, S15)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S14)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-022` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S13, S14, S15)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S14)

## Asumsi

- Perubahan C1 berfokus pada percabangan keluar 'Disetujui' dari LV-002 yang kini mengarah ke stack XOR-OR, sedangkan implementasi detail tugas 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim' ditangani dalam task perubahan terpisah (C2, C5, C6).
- Pilihan cabang OR-split (penunjukan pengganti dan penulisan catatan tim) dilakukan oleh atasan bersamaan pada saat aksi peninjauan/persetujuan di antarmuka LV-002.
- Persetujuan permintaan cuti kini tidak langsung menyelesaikan status ke APPROVED saat review selesai, melainkan melanjutkan ke langkah penunjukan pengganti atau catatan tim.
- Jika atasan menyetujui permintaan, penunjukan pengganti tugas dan/atau penulisan catatan tim dipicu berdasarkan pilihan inklusif pada antarmuka peninjauan.
- Data pemilihan cabang disimpan pada entitas permintaan cuti atau tabel relasi event.
- Daftar karyawan untuk pilihan pengganti tugas diambil dari data karyawan yang sudah tersedia pada sistem.
- Langkah penunjukan pengganti tugas dan/atau penulisan catatan tim dilakukan oleh atasan saat tindakan menyetujui pengajuan cuti pada panel peninjauan yang sama.
- Karena 'Tulis catatan untuk tim' dan 'Tunjuk pengganti tugas' berada dalam blok XOR-OR yang dilakukan langsung oleh atasan saat persetujuan, input catatan untuk tim diintegrasikan langsung pada dialog/panel persetujuan atasan sebelum status menjadi APPROVED.

## Risiko

- Apakah atasan dapat menugaskan pengganti dari departemen yang berbeda atau harus ada validasi atasan bersama untuk pengganti? Karena BPMN hanya menyatakan 'karyawan lain, bukan pemohon', sistem hanya memvalidasi bahwa substitute_id bukan pemohon.
- Jika UI yang memanggil approveLeaveRequest belum diperbarui untuk mengirimkan minimal satu dari substituteId atau teamNote, persetujuan akan ditolak dengan error INVALID_BRANCHES.
- Perlu dipastikan penanganan ketika substituteId yang dikirim tidak terdaftar di tabel employees, backend akan mengembalikan error pegawai tidak ditemukan (not found/foreign key failure).
- Apakah penunjukan pengganti harus diverifikasi ketersediaan jadwalnya (tidak sedang cuti pada periode yang sama) atau hanya sekadar bukan pemohon sendiri sebagaimana dicatat pada diagram?
- Apakah store PostgreSQL integration test (store_test.go) memerlukan penyesuaian untuk memverifikasi kolom substitute_id dan team_note saat dipanggil dengan Decide yang baru?
- Daftar karyawan yang dimuat di sisi frontend untuk pilihan pengganti harus selalu sinkron dengan database agar terhindar dari kegagalan validasi pegawai saat eksekusi approval.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::reviewInput`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestDecideBranches`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 11 calls · 115078 tokens · 102 s
