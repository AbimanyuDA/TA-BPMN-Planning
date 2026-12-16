# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:19 UTC

## Ringkasan

Rencana ini mengimplementasikan percabangan inklusif (XOR-OR stack) pada persetujuan cuti di mana atasan dapat menunjuk pengganti tugas, menulis catatan untuk tim, atau keduanya (minimal salah satu). Perubahan mencakup penambahan kolom dan constraint pada skema database, penyesuaian domain model, validasi usecase, handler HTTP, komponen UI peninjauan dan daftar cuti, serta rangkaian unit/integration test.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tunjuk pengganti tugas", "Tulis catatan untuk tim"). · τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

Tidak ada catatan.

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S2, S5, S6 | - | S13, S14 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1 | S2, S5, S6, S7 | S9 | S13 |
| Tinjau permintaan cuti · `REMOVE_BRANCH` | - | S5, S7 | - | S14, S15 |
| Tunjuk pengganti tugas · `STACK_FORMED` | S1, S3 | S2, S5, S6, S7 | S8, S9 | S13, S15, S16 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S3 | S2, S4, S5, S6, S7 | S8, S9, S10, S11, S12 | S14, S15, S16 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S3 | S2, S4, S5, S6, S7 | S8, S9, S10, S11, S12 | S14, S15, S16 |

## Langkah per lapisan

### Database

#### S1. Tambahkan kolom replacement_id dan team_note serta constraint pendukung pada leave_requests

**CREATE** `backend/migrations/000003_add_review_branches.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Buat migrasi SQL up baru 000003_add_review_branches.up.sql yang menambahkan kolom replacement_id (TEXT, nullable, referensi ke employees.id) dan team_note (TEXT, NOT NULL DEFAULT '') pada tabel leave_requests. Tambahkan batasan CHECK leave_requests_replacement_not_self agar replacement_id tidak sama dengan employee_id, serta batasan CHECK leave_requests_approval_branches bahwa ketika status = 'APPROVED', minimal salah satu dari replacement_id IS NOT NULL atau team_note <> '' harus terpenuhi (sesuai aturan blok inklusif XOR-OR saat menyetujui, mencakup transisi status ke APPROVED saat menunjuk pengganti atau mengisi catatan tim).

**Alasan:** Sesuai alur BPMN baru C1, C2, C4, C5 (LV-021), dan C6 (LV-022), saat persetujuan cuti atasan dapat memilih cabang penunjukan pengganti tugas, penulisan catatan untuk tim, atau keduanya. Data cabang persetujuan ini dan transisi status APPROVED perlu ditegakkan konsistensinya di tingkat skema basis data PostgreSQL.

```sql
ALTER TABLE leave_requests
    ADD COLUMN replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_replacement_not_self
    CHECK (replacement_id IS NULL OR replacement_id <> employee_id);

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_approval_branches
    CHECK (status <> 'APPROVED' OR (replacement_id IS NOT NULL OR team_note <> ''));
```

**Kriteria penerimaan:**

- Kolom replacement_id dan team_note berhasil ditambahkan ke tabel leave_requests pada migrasi 000003_add_review_branches.up.sql.
- Foreign key constraint replacement_id mereferensikan tabel employees(id).
- Constraint leave_requests_replacement_not_self menolak data jika replacement_id sama dengan employee_id.
- Constraint leave_requests_approval_branches menolak baris dengan status 'APPROVED' jika replacement_id bernilai NULL dan team_note bernilai string kosong ('').

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S3. Buat migrasi rollback untuk penambahan kolom cabang review

**CREATE** `backend/migrations/000003_add_review_branches.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Buat file rollback migrasi 000003_add_review_branches.down.sql untuk mencabut constraint leave_requests_approval_branches dan leave_requests_replacement_not_self serta menghapus kolom team_note dan replacement_id dari tabel leave_requests.

**Alasan:** Menyediakan skrip rollback yang simetris dan bersih untuk migrasi 000003_add_review_branches.up.sql sesuai konvensi project.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_approval_branches,
    DROP CONSTRAINT IF EXISTS leave_requests_replacement_not_self;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS replacement_id;
```

**Kriteria penerimaan:**

- Migrasi down berhasil mencabut constraint leave_requests_approval_branches dan leave_requests_replacement_not_self.
- Migrasi down berhasil menghapus kolom team_note dan replacement_id tanpa merusak struktur baseline tabel.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S2. Perbarui SaveDecision untuk menyimpan replacement_id dan team_note serta menjaga guard status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Perbarui method SaveDecision pada Store di backend/internal/leave/adapter/postgres/store.go. Ubah query UPDATE leave_requests untuk menetapkan replacement_id = $6 dan team_note = $7 saat transisi status dari SUBMITTED ke status baru (APPROVED atau REJECTED) terjadi, meneruskan req.ReplacementID dan req.TeamNote ke argumen Exec. Guard status 'WHERE status = \'SUBMITTED\'' dipertahankan untuk mencegah konflik persetujuan ganda, dan event trace dicatat bersamaan dalam transaksi.

**Alasan:** Sesuai alur BPMN, saat atasan menyetujui dengan memilih cabang penunjukan pengganti tugas (C5/LV-021) atau catatan tim (C6/LV-022) atau keduanya (C4), data keputusan serta transisi status dari SUBMITTED menuju APPROVED harus disimpan secara atomik ke basis data dan dicatat ke leave_events.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5, replacement_id = $6, team_note = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt, req.ReplacementID, req.TeamNote)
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

- Method SaveDecision memperbarui kolom replacement_id dan team_note sesuai nilai dari domain.LeaveRequest.
- Method SaveDecision mempertahankan guard WHERE status = 'SUBMITTED' dan mengembalikan domain.ErrConflict jika baris tidak terpengaruh.
- Method SaveDecision mencatat leave_events dalam transaksi yang sama.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui query selectRequest dan fungsi helper scan untuk membaca replacement_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `scan` · baseline terkonfirmasi · 100%

Perbarui konstanta selectRequest atau query SELECT pada backend/internal/leave/adapter/postgres/store.go untuk menyertakan kolom replacement_id dan team_note. Perbarui fungsi pembaca row/scan agar memetakan nilai kolom replacement_id (*string) dan team_note (string) ke struct domain.LeaveRequest.

**Alasan:** Saat permintaan cuti dibaca kembali melalui Request (E8) atau query daftar cuti, data penunjukan pengganti tugas (LV-021) dan catatan tim (LV-022) harus terbaca secara lengkap sesuai status persetujuan yang tersimpan.

```go
// Pada query selectRequest dan fungsi scan di store.go:
const selectRequest = `
SELECT r.id::text, r.employee_id, r.start_date, r.end_date, r.days, r.reason, r.status,
       r.reviewer_id, r.review_note, r.created_at, r.decided_at, r.replacement_id, r.team_note
FROM leave_requests r`

func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var req domain.LeaveRequest
	err := row.Scan(&req.ID, &req.EmployeeID, &req.StartDate, &req.EndDate, &req.Days,
		&req.Reason, &req.Status, &req.ReviewerID, &req.ReviewNote, &req.CreatedAt,
		&req.DecidedAt, &req.ReplacementID, &req.TeamNote)
	return req, err
}
```

**Kriteria penerimaan:**

- Query selectRequest menyertakan replacement_id dan team_note.
- Fungsi scan memetakan replacement_id dan team_note ke struct domain.LeaveRequest tanpa error pemindaian pgx.
- Pemanggilan Store.Request mengembalikan data dengan field ReplacementID dan TeamNote yang akurat.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)

#### S5. Perbarui domain model dan fungsi Decide untuk mendukung percabangan persetujuan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3, S4

Perbarui struct LeaveRequest dengan field ReplacementID (*string) dan TeamNote (string). Tambahkan error sentinel domain ErrReplacementSelf, ErrApprovalBranchRequired, dan ErrReplacementRequired. Pada fungsi Decide, terima parameter tambahan replacementID (*string) dan teamNote (string). Validasi bahwa ketika keputusan adalah DecisionApprove: (1) jika replacementID diberikan dan bernilai sama dengan req.EmployeeID, kembalikan ErrReplacementSelf; (2) minimal salah satu dari replacementID (tidak nil dan tidak kosong) atau teamNote (tidak kosong setelah di-trim) harus disediakan, jika keduanya kosong kembalikan ErrApprovalBranchRequired. Tetapkan next.ReplacementID dan next.TeamNote sebelum mengembalikan leave request.

**Alasan:** Sesuai perubahan BPMN pada XOR-OR stack (C1, C2, C3, C4, C5, C6) dan catatan 'Saat menyetujui, atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya. Paling tidak salah satu' serta 'Pengganti adalah karyawan lain, bukan pemohon.'

```go
var (
	ErrReplacementSelf          = errors.New("replacement cannot be the applicant")
	ErrApprovalBranchRequired   = errors.New("must specify replacement, team note, or both")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, replacementID *string, teamNote string, now time.Time) (LeaveRequest, error) {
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
		hasRep := replacementID != nil && strings.TrimSpace(*replacementID) != ""
		hasNote := teamNote != ""
		if !hasRep && !hasNote {
			return LeaveRequest{}, ErrApprovalBranchRequired
		}
		if hasRep && strings.TrimSpace(*replacementID) == req.EmployeeID {
			return LeaveRequest{}, ErrReplacementSelf
		}
		next.Status = StatusApproved
		if hasRep {
			clean := strings.TrimSpace(*replacementID)
			next.ReplacementID = &clean
		}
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

- Persetujuan cuti ditolak dengan ErrReplacementSelf jika replacementID sama dengan pemohon cuti
- Persetujuan cuti ditolak dengan ErrApprovalBranchRequired jika replacementID kosong dan teamNote kosong
- Persetujuan cuti berhasil jika memiliki replacementID valid, teamNote valid, atau keduanya
- Penolakan cuti tetap berjalan normal tanpa mewajibkan replacementID atau teamNote

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S6. Perbarui use case Service.Review untuk menerima replacementID dan teamNote

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3, S4

Perbarui signature method Review pada Service agar menerima replacementID (*string) dan teamNote (string). Teruskan argumen tersebut ke pemanggilan domain.Decide. Jika validasi domain berhasil, simpan keputusan melalui s.Store.SaveDecision(ctx, decided, decision.Trace()).

**Alasan:** Mengimplementasikan alur usecase baru yang mengintegrasikan penunjukan pengganti tugas dan/atau penulisan catatan tim saat persetujuan pengajuan cuti.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string, replacementID *string, teamNote string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	decided, err := domain.Decide(req, reviewer, decision, note, replacementID, teamNote, s.Now())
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

- Service.Review meneruskan replacementID dan teamNote ke domain.Decide
- Menyimpan data pengajuan yang telah diputuskan ke Store beserta kolom replacement_id dan team_note
- Mengembalikan domain.LeaveRequest yang telah diperbarui atau error jika validasi gagal

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Perbarui HTTP handler reviewInput, review, dan pemetaan error untuk cabang persetujuan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S5, S6

Tambahkan field ReplacementID (*string `json:"replacementId"`) dan TeamNote (string `json:"teamNote"`) ke struct reviewInput. Perbarui fungsi review untuk meneruskan in.ReplacementID dan in.TeamNote ke h.Service.Review. Daftarkan error mapping baru pada failures slice: domain.ErrReplacementSelf dipetakan ke http.StatusUnprocessableEntity dengan problem code 'INVALID_REPLACEMENT', dan domain.ErrApprovalBranchRequired dipetakan ke http.StatusUnprocessableEntity dengan problem code 'BRANCH_REQUIRED'.

**Alasan:** Memungkinkan API endpoint persetujuan menerima input cabang inklusif baru serta merespons dengan HTTP status dan format error yang sesuai standar handler.

```go
type reviewInput struct {
	Note          string  `json:"note"`
	ReplacementID *string `json:"replacementId"`
	TeamNote      string  `json:"teamNote"`
}

// Pada slice failures:
	{domain.ErrReplacementSelf, http.StatusUnprocessableEntity, problem{"INVALID_REPLACEMENT", "Pengganti tidak boleh diri sendiri."}},
	{domain.ErrApprovalBranchRequired, http.StatusUnprocessableEntity, problem{"BRANCH_REQUIRED", "Pilih pengganti atau isi catatan tim."}},

// Pada method review:
func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note, in.ReplacementID, in.TeamNote)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/approve menerima payload berisi replacementId dan/atau teamNote
- Mengembalikan status HTTP 422 dengan code 'INVALID_REPLACEMENT' jika replacementId sama dengan id pemohon
- Mengembalikan status HTTP 422 dengan code 'BRANCH_REQUIRED' jika tidak ada replacementId dan teamNote yang diisi saat persetujuan
- Endpoint reject tetap berfungsi normal dengan payload note

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S8. Perbarui type LeaveRequest dan fungsi approveLeaveRequest untuk mendukung pengganti dan catatan tim

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S5, S6

Perbarui tipe LeaveRequest pada frontend/lib/api.ts dengan menambahkan field opsional `replacementId?: string | null` dan `teamNote?: string`. Buat interface `ApproveLeaveRequestInput` yang berisi `replacementId?: string` dan `teamNote?: string`. Perbarui signature `approveLeaveRequest(actorId: string, id: string, input: ApproveLeaveRequestInput)` agar mengirimkan JSON payload berisi input tersebut ke endpoint POST `/leave-requests/${id}/approve`.

**Alasan:** Menyelaraskan kontrak frontend API client dengan endpoint persetujuan backend baru yang menuntut pemilihan cabang penunjukan pengganti tugas dan/atau catatan untuk tim.

```ts
export interface ApproveLeaveRequestInput {
  replacementId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch dengan penunjukan pengganti dan/atau catatan tim */
export function approveLeaveRequest(
  actorId: string,
  id: string,
  input: ApproveLeaveRequestInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi approveLeaveRequest menerima objek input berisi replacementId dan teamNote opsional
- Payload dikirimkan dalam format JSON ke endpoint /leave-requests/${id}/approve dengan header Content-Type dan X-Actor-Id
- Tipe LeaveRequest menyertakan field replacementId dan teamNote

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S9. Perbarui LeaveReviewPanel untuk memilih penunjukan pengganti tugas dan catatan tim saat menyetujui

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S7, S8

Modifikasi komponen LeaveReviewPanel dan ReviewItem pada frontend/features/leave/leave-review-panel.tsx agar menerima prop employees (atau daftar karyawan selain pemohon). Tambahkan state boolean untuk penunjukan pengganti (withReplacement) dan catatan tim (withTeamNote), state replacementId, dan state teamNote. Saat atasan mengklik tombol Setujui, validasi bahwa minimal salah satu cabang dipilih, jika pengganti dipilih maka karyawan pengganti harus dipilih dan bukan pemohon, dan jika catatan tim dipilih teks tidak boleh kosong. Teruskan { replacementId, teamNote } ke pemanggilan approveLeaveRequest(actorId, request.id, input).

**Alasan:** Mengimplementasikan alur XOR-OR branch pada peninjauan cuti (C2, C4, C5, C6) di mana saat menyetujui, atasan menunjuk pengganti (bukan pemohon), menulis catatan tim, atau keduanya (minimal salah satu).

```tsx
interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  employees?: Employee[];
  onDecided: (req: LeaveRequest) => void;
}
// Di dalam ReviewItem:
const [withReplacement, setWithReplacement] = useState(false);
const [replacementId, setReplacementId] = useState("");
const [withTeamNote, setWithTeamNote] = useState(false);
const [teamNote, setTeamNote] = useState("");

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "approve") {
    if (!withReplacement && !withTeamNote) {
      setError("Pilih pengganti tugas, tulis catatan untuk tim, atau keduanya.");
      return;
    }
    if (withReplacement && !replacementId) {
      setError("Pilih karyawan pengganti tugas.");
      return;
    }
    if (withTeamNote && teamNote.trim() === "") {
      setError("Tulis catatan untuk tim.");
      return;
    }
  }
  // Panggil approveLeaveRequest(actorId, request.id, { replacementId: withReplacement ? replacementId : undefined, teamNote: withTeamNote ? teamNote : undefined })
}
```

**Kriteria penerimaan:**

- Tersedia checkbox/opsi untuk 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim'
- Dropdown pilihan pengganti menyaring karyawan selain pemohon
- Menyetujui tanpa memilih minimal satu cabang menampilkan pesan validasi error
- approveLeaveRequest dipanggil dengan payload replacementId dan/atau teamNote yang sesuai

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S10. Teruskan daftar karyawan ke LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S7, S8

Perbarui frontend/features/leave/leave-workspace.tsx pada pemanggilan komponen LeaveReviewPanel untuk meneruskan prop employees={employees} sehingga LeaveReviewPanel dapat menampilkan daftar kandidat pengganti tugas.

**Alasan:** LeaveReviewPanel memerlukan daftar seluruh karyawan dari LeaveWorkspace untuk mengisi dropdown pengganti tugas tanpa perlu melakukan fetch duplikat.

```tsx
<LeaveReviewPanel
  actorId={actorId}
  requests={requests}
  employees={employees}
  onDecided={reload}
/>
```

**Kriteria penerimaan:**

- LeaveReviewPanel menerima prop employees dari state LeaveWorkspace
- Dropdown pengganti tugas pada panel review dapat menampilkan daftar nama karyawan

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)

#### S11. Tampilkan pengganti tugas dan catatan tim pada tabel daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 90%

Bergantung pada: S7, S8

Modifikasi frontend/features/leave/leave-list.tsx untuk menambahkan kolom atau keterangan 'Pengganti' dan 'Catatan Tim' (atau menampilkan teamNote dan replacementId jika ada) pada tabel rincian cuti yang telah diputuskan.

**Alasan:** Sesuai checklist C5 dan C6 (ui.status_label), karyawan dan tim perlu melihat informasi penunjukan pengganti tugas dan catatan tim yang dimasukkan oleh atasan.

```tsx
<th scope="col">Pengganti</th>
<th scope="col">Catatan Tim</th>
// dan pada baris tabel:
<td className="leave-muted">{r.replacementId || "—"}</td>
<td className="leave-muted">{r.teamNote || "—"}</td>
```

**Kriteria penerimaan:**

- Tabel daftar permintaan cuti menampilkan kolom atau nilai untuk pengganti tugas dan catatan tim
- Jika data kosong, menampilkan fallback tanda hubung '—'

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S12. Tambahkan gaya CSS untuk form pemilihan pengganti tugas dan catatan tim pada panel review

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10, S11

Tambahkan aturan CSS baru pada frontend/features/leave/leave.css untuk menata elemen kontrol persetujuan: .leave-review__branches, .leave-review__branch, dan .leave-review__subfield. Pastikan penataan mengikuti CSS variables dan layout yang telah ada.

**Alasan:** Sesuai keputusan analis untuk C5 dan C6 (style.screen), antarmuka persetujuan atasan memerlukan styling visual yang rapi dan konsisten dengan sistem desain untuk kontrol checkbox cabang, dropdown pilihan pengganti, dan textarea catatan tim.

```css
.leave-review__branches {
  display: grid;
  gap: 8px;
  margin-top: 8px;
}
.leave-review__branch {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  font-weight: 500;
}
.leave-review__subfield {
  display: grid;
  gap: 4px;
  margin-left: 24px;
  margin-bottom: 8px;
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Class CSS .leave-review__branches, .leave-review__branch, dan .leave-review__subfield terdefinisi di leave.css
- Layout kontrol cabang persetujuan rapi dan konsisten dengan padding serta font token aplikasi

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

### Tests

#### S13. Uji domain Decide untuk seluruh kombinasi cabang persetujuan inklusif

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestTraceFollowsTheBranch` · disimpulkan · 98%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S9

Perbarui pemanggilan Decide pada backend/internal/leave/domain/leave_request_test.go dan tambahkan pengujian unit TestDecideApproveBranches untuk memverifikasi kombinasi cabang persetujuan: (1) hanya tunjuk pengganti, (2) hanya catatan tim, (3) keduanya dipilih, (4) penolakan jika tidak ada satupun yang dipilih (ErrApprovalBranchRequired), dan (5) penolakan jika pengganti adalah pemohon itu sendiri (ErrReplacementSelf).

**Alasan:** Sesuai checklist test.combinations dan test.branches untuk C2 dan C4, aturan blok inklusif XOR-OR saat menyetujui mensyaratkan atasan menunjuk pengganti, menulis catatan tim, atau keduanya, serta melarang pemohon menjadi pengganti.

```go
func TestDecideApproveBranches(t *testing.T) {
	req := LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: StatusSubmitted}
	rep := "e-dimas"
	self := "e-rina"
	now := time.Now()

	// Hanya pengganti
	if got, err := Decide(req, budi, DecisionApprove, "", &rep, "", now); err != nil || *got.ReplacementID != rep {
		t.Fatalf("only replacement: %v", err)
	}
	// Hanya catatan tim
	if got, err := Decide(req, budi, DecisionApprove, "", nil, "Tolong backup", now); err != nil || got.TeamNote != "Tolong backup" {
		t.Fatalf("only team note: %v", err)
	}
	// Keduanya
	if got, err := Decide(req, budi, DecisionApprove, "", &rep, "Tolong backup", now); err != nil || *got.ReplacementID != rep || got.TeamNote != "Tolong backup" {
		t.Fatalf("both: %v", err)
	}
	// Kosong keduanya
	if _, err := Decide(req, budi, DecisionApprove, "", nil, "", now); !errors.Is(err, ErrApprovalBranchRequired) {
		t.Fatalf("want ErrApprovalBranchRequired, got %v", err)
	}
	// Pengganti diri sendiri
	if _, err := Decide(req, budi, DecisionApprove, "", &self, "", now); !errors.Is(err, ErrReplacementSelf) {
		t.Fatalf("want ErrReplacementSelf, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Decide berhasil dan mengembalikan StatusApproved saat replacementID valid atau teamNote terisi atau keduanya terisi
- Decide mengembalikan ErrApprovalBranchRequired jika replacementID nil/kosong dan teamNote kosong
- Decide mengembalikan ErrReplacementSelf jika replacementID sama dengan req.EmployeeID

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S14. Perbarui pengujian Review pada application service dengan payload cabang persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 97%

Bergantung pada: S12

Perbarui TestReviewRecordsTheBranchTask di backend/internal/leave/application/service_test.go agar memanggil svc.Review dengan parameter replacementID dan teamNote baru. Uji kasus persetujuan dengan penunjukan pengganti tugas ('e-dimas') dan catatan tim, serta verifikasi bahwa percobaan penunjukan diri sendiri mengembalikan ErrReplacementSelf dan persetujuan tanpa cabang mengembalikan ErrApprovalBranchRequired.

**Alasan:** Signature svc.Review berubah untuk mendukung cabang persetujuan baru C1/C3/C5/C6. Pengujian lama yang memanggil Review tanpa replacementID dan teamNote akan gagal dikompilasi.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	rep := "e-dimas"
	for _, c := range []struct {
		decision domain.Decision
		note     string
		repID    *string
		teamNote string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", &rep, "Mohon backup", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, "Tim sedang kurang orang", nil, "", domain.StatusRejected, domain.TraceReject},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)

		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note, c.repID, c.teamNote)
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

- TestReviewRecordsTheBranchTask lulus dengan parameter pemanggilan Review yang baru
- Status dan trace dari keputusan persetujuan dan penolakan tersimpan di store

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S15. Perbarui pengujian UI LeaveReviewPanel untuk pemilihan cabang pengganti dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 97%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S12

Perbarui unit test LeaveReviewPanel pada frontend/features/leave/leave-review-panel.test.tsx: (1) Perbarui tes yang memanggil approveLeaveRequest agar menyertakan interaksi pemilihan checkbox pengganti / input catatan tim; (2) Hapus ekspektasi persetujuan instan langsung tanpa data cabang; (3) Tambahkan pengujian yang memverifikasi bahwa tombol persetujuan dicegah/memunculkan validasi saat tidak ada cabang yang dipilih; (4) Tambahkan pengujian bahwa atasan dapat memilih pengganti karyawan lain dan memasukkan catatan tim yang diteruskan ke approveLeaveRequest.

**Alasan:** Sesuai checklist test.ui, test.branches, dan test.combinations untuk C3, C4, C5, dan C6, panel review sekarang memiliki kontrol cabang inklusif dan memanggil approveLeaveRequest(actorId, id, input) dengan payload ApproveLeaveRequestInput.

```tsx
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  { id: "e-budi", name: "Budi", role: "MANAGER" },
];

it("validates branch selection before approving", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest");
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={vi.fn()} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih pengganti tugas, tulis catatan untuk tim, atau keduanya.");
  expect(approve).not.toHaveBeenCalled();
});

it("approves with replacement and team note", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={onDecided} />);

  await userEvent.click(screen.getByLabelText("Tunjuk pengganti tugas"));
  await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
  await userEvent.click(screen.getByLabelText("Tulis catatan untuk tim"));
  await userEvent.type(screen.getByPlaceholderText("Catatan untuk tim..."), "Mohon backup tugas sprint");

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
    replacementId: "e-dimas",
    teamNote: "Mohon backup tugas sprint",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- LeaveReviewPanel memvalidasi bahwa minimal satu cabang dipilih sebelum menyetujui
- Pengujian memverifikasi pemanggilan api.approveLeaveRequest dengan input pengganti dan catatan tim yang tepat
- Pengujian lama yang menyetujui tanpa cabang diperbarui atau dihapus

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S16. Perbarui HTTP handler test untuk persetujuan dengan replacementId, teamNote, dan pemetaan error

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 98%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S12

Perbarui pemanggilan endpoint POST /api/v1/leave-requests/:id/approve pada TestSubmitThenApprove dan TestDecidingTwiceIsAConflict di backend/internal/leave/adapter/http/handler_test.go agar mengirim payload JSON valid yang berisi `replacementId` atau `teamNote`. Tambahkan subtest di TestErrorsMapToStatusAndCode untuk memverifikasi penolakan HTTP 422 dengan kode 'BRANCH_REQUIRED' saat payload approve kosong (`{}`) dan 'INVALID_REPLACEMENT' saat replacementId adalah pemohon.

**Alasan:** Sesuai pembaruan handler.go dan checklist test.existing serta test.flow, request approve tanpa data cabang akan ditolak 422 BRANCH_REQUIRED sehingga pengujian existing harus disesuaikan, dan penanganan error baru harus divalidasi.

```go
// Pada TestSubmitThenApprove:
	approveBody := `{"replacementId":"e-dimas","teamNote":"Tolong backup sprint ini"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approveBody)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}

// Pada TestDecidingTwiceIsAConflict:
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"replacementId":"e-dimas"}`)

// Kasus baru di TestErrorsMapToStatusAndCode:
	{"approve no branch", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{}`, http.StatusUnprocessableEntity, "BRANCH_REQUIRED"},
	{"approve self replacement", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{"replacementId":"e-rina"}`, http.StatusUnprocessableEntity, "INVALID_REPLACEMENT"},
```

**Kriteria penerimaan:**

- TestSubmitThenApprove dan TestDecidingTwiceIsAConflict lulus dengan status 200 saat approve
- Approve tanpa replacementId dan teamNote menghasilkan status 422 dan code 'BRANCH_REQUIRED'
- Approve dengan replacementId pemohon menghasilkan status 422 dan code 'INVALID_REPLACEMENT'

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S2, S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: tidak berlaku (Opsi tombol untuk keputusan 'Setujui' sudah tersedia di antarmuka review (LeaveReviewPanel); perubahan cabang ini adalah perubahan perutean proses setelah keputusan tersebut diambil.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan yang diterima API untuk persetujuan tetap sama (DecisionApprove / 'approve'), hanya target alur lanjutan di backend yang berubah menuju XOR-OR stack.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S13, S14)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S2, S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S7)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S13)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Opsi keputusan 'Setujui' tetap dipertahankan bagi atasan, yang berubah hanyalah alur lanjutannya (tidak lagi langsung menuju 'Catat cuti disetujui', melainkan ke blok pemilihan XOR-OR yang ditangani oleh perubahan terkait C1, C2, dan C4).)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: ditangani (S7)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: ditangani (S5)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Penghapusan transisi alur langsung ini tidak memerlukan migrasi data masa lalu karena data yang sudah disetujui (APPROVED) tetap valid dan tidak ada kolom atau nilai status lama pada basis data yang dihapus.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: ditangani (S14, S15)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.record_chosen`: ditangani (S1, S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.sync_chosen`: ditangani (S1, S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.after_block`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.choice`: ditangani (S7, S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.choice`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.combinations`: ditangani (S13, S15)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.ui`: ditangani (S15)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.existing`: ditangani (S16)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-021` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-021` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2, S3, S4)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S14, S16)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S15)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-022` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-022` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2, S3, S4)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S14, S16)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S15)

## Asumsi

- Perubahan cabang C1 hanya mengatur pengalihan alur hasil 'Disetujui' dari LV-002 menuju percabangan XOR-OR stack (GW-LV-PILIH-SPLIT), sedangkan logika pemilihan cabang inklusif di dalamnya ditangani oleh perubahan terkait C2/C4/C5/C6.
- Pilihan cabang inklusif (ada_pengganti dan/atau ada_catatan_tim) ditentukan langsung oleh atasan saat mengambil tindakan persetujuan pada langkah Tinjau permintaan cuti.
- Perubahan implementasi untuk alur baru setelah 'Setujui' (menunjuk pengganti atau catatan tim) direncanakan dan dikerjakan dalam perubahan terkait C1, C2, C4, C5, dan C6.
- Pilihan cabang 'ada_pengganti' dan 'ada_catatan_tim' ditentukan langsung oleh atasan saat mengambil keputusan persetujuan pada tugas 'Tinjau permintaan cuti'.
- Permintaan cuti tetap berada dalam status menunggu/dalam proses cabang inklusif sebelum 'Catat cuti disetujui' menetapkan status akhir menjadi APPROVED.
- Daftar karyawan yang dapat dipilih sebagai pengganti tugas diambil dari daftar karyawan aktif di sistem yang bukan merupakan pemohon cuti.
- Karena penunjukan pengganti dan penulisan catatan tim berada dalam blok percabangan inklusif langsung saat persetujuan oleh aktor yang sama (Atasan), aksi penunjukan pengganti dilakukan pada saat pengiriman formulir persetujuan cuti.
- Tugas 'Tulis catatan untuk tim' dilakukan oleh Atasan bersamaan dengan proses persetujuan (approve) pada panel peninjauan cuti.

## Risiko

- Apakah penunjukan pengganti tugas dan penulisan catatan tim dilakukan dalam satu formulir keputusan persetujuan oleh atasan di REST API, ataukah sistem memerlukan status perantara dokumen jika keduanya dieksekusi secara asinkron terpisah?
- Apakah atasan boleh memilih pengganti tugas yang sedang mengajukan cuti atau berstatus cuti pada rentang tanggal yang sama? Saat ini aturan BPMN hanya membatasi 'Pengganti adalah karyawan lain, bukan pemohon'.
- Apakah nama karyawan pengganti (replacementName) perlu di-resolve di frontend berdasarkan list employees atau disediakan langsung melalui penambahan field pada API response LeaveRequest?
- Apakah atasan diizinkan memilih dirinya sendiri sebagai pengganti tugas jika manajer bersedia mem-backup langsung pekerjaan staf yang cuti? Saat ini domain dan DB membatasi replacement_id <> employee_id (pemohon cuti).
- Jika data lama dengan status 'APPROVED' sudah ada di basis data dan memiliki replacement_id NULL serta team_note kosong, constraint CHECK baru leave_requests_approval_branches dapat berisiko gagal saat migrasi up dieksekusi jika tidak dibatasi pada baris baru atau jika data lama belum di-backfill/ditangani.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::reviewInput`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 129924 tokens · 117 s
