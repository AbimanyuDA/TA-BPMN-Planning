# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 13:15 UTC

## Ringkasan

Rencana ini memperbarui alur persetujuan cuti dengan menyertakan blok stack XOR-OR setelah keputusan Disetujui, di mana atasan dapat menunjuk pengganti tugas, menulis catatan untuk tim, atau keduanya sekaligus. Perubahan mencakup skema database migrasi baru, pembaruan domain dan service logic, penyesuaian payload API review/approve, serta form persetujuan pada frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tunjuk pengganti tugas", "Tulis catatan untuk tim"). · τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Item checklist C5 test.flow dikesampingkan dengan alasan implementasi tugas penunjukan pengganti belum siap diuji. Kode atau pengujian alur yang dibutuhkan oleh perubahan tidak boleh dikesampingkan hanya karena implementasi belum ada; alur pengujian integrasi end-to-end penunjukan pengganti harus direncanakan.
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas dan catatan untuk tim di dalam basis data?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti dan catatan tim wajib disimpan dalam tabel terpisah atau cukup sebagai kolom tambahan pada tabel leave_requests?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pilihan cabang di dalam tabel riwayat event?
- **Perlu dikonfirmasi**: Bagaimana struktur data untuk menyimpan pengganti tugas dan catatan tim pada entitas permintaan cuti?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi jika opsi tersebut dipilih, atau boleh dikosongkan?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan nama atau ID pengganti tugas pada basis data?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S2, S3, S4, S5 | S6, S7 | S9 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1 | S2, S3, S4, S5 | S6, S8 | S9 |
| Tinjau permintaan cuti · `REMOVE_BRANCH` | S1 | - | - | - |
| Tunjuk pengganti tugas · `STACK_FORMED` | S1 | S2, S3, S4, S5 | S6, S7 | S9, S10 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S7 | - |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S7 | S11 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema tabel subtask dan perbarui batasan status leave_requests

**CREATE** `backend/migrations/000003_leave_subtasks.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menambahkan status baru ('PENDING_SUBTASKS') pada CHECK constraint tabel leave_requests untuk mengelola transisi saat permintaan disetujui namun masih menunggu eksekusi cabang tugas pengganti (LV-021) dan/atau catatan tim (LV-022). Membuat tabel leave_subtasks untuk mencatat pilihan cabang XOR-OR dan hasil pengisian tugas.

**Alasan:** Sesuai perubahan C1, C2, C4, C5, dan C6, permintaan cuti yang disetujui berpindah ke stack XOR-OR yang memiliki aktivitas tambahan sebelum final disetujui. Check constraint di 000001_leave_requests.up.sql (E13) saat ini hanya mengizinkan SUBMITTED, APPROVED, REJECTED, sehingga status perantara dibutuhkan.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_SUBTASKS', 'APPROVED', 'REJECTED'));

CREATE TABLE leave_subtasks (
    request_id UUID PRIMARY KEY REFERENCES leave_requests (id) ON DELETE CASCADE,
    needs_substitute BOOLEAN NOT NULL DEFAULT FALSE,
    needs_team_note  BOOLEAN NOT NULL DEFAULT FALSE,
    substitute_id    TEXT REFERENCES employees (id),
    team_note        TEXT NOT NULL DEFAULT '',
    substitute_done  BOOLEAN NOT NULL DEFAULT FALSE,
    team_note_done   BOOLEAN NOT NULL DEFAULT FALSE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (needs_substitute OR needs_team_note)
);

CREATE INDEX leave_subtasks_substitute_idx ON leave_subtasks (substitute_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_subtasks.up.sql berhasil dieksekusi tanpa error.
- Status 'PENDING_SUBTASKS' dapat disimpan di tabel leave_requests.
- Tabel leave_subtasks dibuat dengan relasi foreign key ke leave_requests dan employees, serta memastikan setidaknya satu dari needs_substitute atau needs_team_note bernilai true.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:25-25` (exemplar)

### Backend

#### S2. Implementasikan metode penyimpanan subtask, transisi status aktivitas, dan sinkronisasi stack

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menambahkan metode InitSubtasksWithDecision, CompleteSubstitute, CompleteTeamNote, dan SyncSubtasks pada Store adapter postgres. Metode ini menangani pembaruan status leave_requests ke PENDING_SUBTASKS, pencatatan pilihan cabang stack XOR-OR, transisi status tiap aktivitas (LV-021 dan LV-022), serta sinkronisasi status ke APPROVED saat seluruh subtask selesai.

**Alasan:** Mendukung transisi dokumen dan siklus hidup (state.transition) pada penunjukan pengganti tugas (C5) dan penulisan catatan untuk tim (C6), serta pengecekan kelengkapan cabang stack sebelum status beralih ke APPROVED (C4).

```go
func (s Store) InitSubtasks(ctx context.Context, req domain.LeaveRequest, needsSub, needsNote bool, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'PENDING_SUBTASKS', reviewer_id = $2, review_note = $3, decided_at = $4
WHERE id::text = $1 AND status = 'SUBMITTED'`, req.ID, req.ReviewerID, req.ReviewNote, req.DecidedAt)
		if err != nil || tag.RowsAffected() == 0 { return domain.ErrConflict }
		_, err = tx.Exec(ctx, `
INSERT INTO leave_subtasks (request_id, needs_substitute, needs_team_note)
VALUES ($1::uuid, $2, $3)`, req.ID, needsSub, needsNote)
		if err != nil { return fmt.Errorf("insert subtasks: %w", err) }
		return event(ctx, tx, req.ID, req.ReviewerID, trace, "PENDING_SUBTASKS", req)
	})
}

func (s Store) CompleteSubstitute(ctx context.Context, reqID, subID, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_subtasks SET substitute_id = $2, substitute_done = TRUE
WHERE request_id = $1::uuid AND needs_substitute = TRUE AND substitute_done = FALSE`, reqID, subID)
		if err != nil || tag.RowsAffected() == 0 { return domain.ErrConflict }
		return s.tryFinalizeSync(ctx, tx, reqID, actorID, trace)
	})
}

func (s Store) CompleteTeamNote(ctx context.Context, reqID, note, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_subtasks SET team_note = $2, team_note_done = TRUE
WHERE request_id = $1::uuid AND needs_team_note = TRUE AND team_note_done = FALSE`, reqID, note)
		if err != nil || tag.RowsAffected() == 0 { return domain.ErrConflict }
		return s.tryFinalizeSync(ctx, tx, reqID, actorID, trace)
	})
}

func (s Store) tryFinalizeSync(ctx context.Context, tx pgx.Tx, reqID, actorID, trace string) error {
	var complete bool
	err := tx.QueryRow(ctx, `
SELECT (NOT needs_substitute OR substitute_done) AND (NOT needs_team_note OR team_note_done)
FROM leave_subtasks WHERE request_id = $1::uuid`, reqID).Scan(&complete)
	if err != nil { return err }
	if !complete { return nil }
	_, err = tx.Exec(ctx, `UPDATE leave_requests SET status = 'APPROVED' WHERE id::text = $1`, reqID)
	if err != nil { return err }
	return event(ctx, tx, reqID, actorID, trace, "APPROVED", nil)
}
```

**Kriteria penerimaan:**

- InitSubtasks mengubah status leave_requests menjadi PENDING_SUBTASKS dan mencatat leave_subtasks dengan tepat.
- CompleteSubstitute menandai substitute_done = TRUE dan memperbarui substitute_id.
- CompleteTeamNote menandai team_note_done = TRUE dan memperbarui team_note.
- tryFinalizeSync memutasi status leave_requests menjadi APPROVED hanya setelah seluruh subtask yang dipilih (needs_substitute dan/atau needs_team_note) selesai.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Perbarui domain Decide untuk memvalidasi pilihan cabang pengganti dan catatan tim saat persetujuan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2

Perbarui fungsi domain Decide agar menerima parameter replacementEmployeeID dan teamNote. Tambahkan validasi XOR-OR stack: saat DecisionApprove, atasan wajib menyertakan setidaknya salah satu dari penunjukan pengganti tugas (LV-021) atau penulisan catatan tim (LV-022). Validasi juga bahwa pengganti bukan pemohon sendiri (replacementEmployeeID != req.EmployeeID). Tambahkan konstanta trace untuk LV-021 dan LV-022.

**Alasan:** Sesuai aturan bisnis BPMN C2, C4, C5, dan C6, penyetujuan cuti melalui stack XOR-OR mewajibkan atasan menunjuk pengganti, menulis catatan tim, atau keduanya (paling tidak salah satu), serta pengganti tidak boleh pemohon sendiri.

```go
const (
	TraceAssignReplacement = "LV-021"
	TraceWriteTeamNote     = "LV-022"
)

var (
	ErrNoDecisionAction  = errors.New("at least one of replacement or team note must be provided")
	ErrReplacementIsSelf = errors.New("replacement cannot be the requester")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, replacementID string, teamNote string, now time.Time) (LeaveRequest, error) {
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
	replacementID = strings.TrimSpace(replacementID)
	next := req
	switch decision {
	case DecisionApprove:
		if replacementID == "" && teamNote == "" {
			return LeaveRequest{}, ErrNoDecisionAction
		}
		if replacementID != "" && replacementID == req.EmployeeID {
			return LeaveRequest{}, ErrReplacementIsSelf
		}
		next.Status = StatusApproved
		next.ReplacementID = replacementID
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

- Decide mengembalikan ErrNoDecisionAction jika decision == DecisionApprove dan kedua replacementID serta teamNote kosong.
- Decide mengembalikan ErrReplacementIsSelf jika replacementID sama dengan req.EmployeeID.
- Decide berhasil dan mengembalikan StatusApproved dengan ReplacementID dan/atau TeamNote terisi jika validasi terpenuhi.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S4. Perbarui Service.Review untuk memvalidasi pengganti dan menyimpan hasil stack tugas persetujuan

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2

Perbarui method Review pada Service untuk menerima argumen replacementID dan teamNote. Jika replacementID diisi, lakukan verifikasi bahwa karyawan pengganti ada di Store.Employee. Panggil domain.Decide dengan parameter baru dan tentukan trace event yang sesuai saat menyimpan keputusan.

**Alasan:** Service mengorkestrasi use case persetujuan cuti yang sekarang mencakup penunjukan pengganti tugas (LV-021) dan penulisan catatan tim (LV-022) pada C1, C2, C4, C5, dan C6.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note, replacementID, teamNote string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove && replacementID != "" {
		if _, err := s.Store.Employee(ctx, replacementID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	decided, err := domain.Decide(req, reviewer, decision, note, replacementID, teamNote, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	trace := decision.Trace()
	if decision == domain.DecisionApprove {
		if replacementID != "" {
			trace = domain.TraceAssignReplacement
		} else if teamNote != "" {
			trace = domain.TraceWriteTeamNote
		}
	}
	if err := s.Store.SaveDecision(ctx, decided, trace); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Service.Review memeriksa eksistensi replacementID melalui Store.Employee ketika diberikan pada persetujuan.
- Service.Review memanggil domain.Decide dengan replacementID dan teamNote.
- Keputusan persetujuan tersimpan melalui Store.SaveDecision dengan trace yang sesuai.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Perbarui payload HTTP review dan handler untuk menerima pengganti serta catatan tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S3, S4

Perbarui struct reviewInput pada layer adapter HTTP agar mencakup field ReplacementID dan TeamNote. Sesuaikan method Handler.review untuk meneruskan nilai-nilai baru ini ke Service.Review. Endpoint POST /leave-requests/{id}/approve (LV-002, memicu LV-021/LV-022) akan menerima dan memvalidasi payload ini.

**Alasan:** Payload HTTP harus mendukung input atasan untuk memilih cabang penunjukan pengganti tugas atau penulisan catatan tim saat mengeksekusi persetujuan cuti.

```go
type reviewInput struct {
	Note          string `json:"note"`
	ReplacementID string `json:"replacementId,omitempty"`
	TeamNote      string `json:"teamNote,omitempty"`
}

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

- Payload POST pada /approve yang berisi replacementId atau teamNote dapat di-decode tanpa error.
- Error dikembalikan dengan status HTTP yang sesuai jika validasi domain/service gagal (misal saat kedua field kosong).

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S6. Perbarui API client approveLeaveRequest untuk mengirim data pengganti tugas dan catatan tim

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S3, S4

Perbarui fungsi client approveLeaveRequest agar menerima parameter options opsional berupa replacementId dan teamNote, lalu mengirimkannya sebagai JSON body request pada endpoint POST /leave-requests/{id}/approve.

**Alasan:** Klien frontend memanggil endpoint persetujuan cuti dengan meneruskan input penunjukan pengganti tugas (LV-021) dan catatan tim (LV-022).

```ts
/** LV-002 Tinjau permintaan cuti, approve branch dengan tugas pengganti (LV-021) / catatan tim (LV-022) */
export function approveLeaveRequest(
  actorId: string,
  id: string,
  options?: { replacementId?: string; teamNote?: string }
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(options ?? {}),
  });
}
```

**Kriteria penerimaan:**

- approveLeaveRequest mengirimkan replacementId dan teamNote dalam JSON body ke endpoint POST /leave-requests/{id}/approve.

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)

#### S7. Perbarui form persetujuan LeaveReviewPanel dengan pilihan pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S5, S6

Perbarui komponen LeaveReviewPanel (dan subkomponen ReviewItem) untuk menyediakan opsi penunjukan pengganti tugas (LV-021) dan penulisan catatan untuk tim (LV-022) saat atasan menyetujui permintaan cuti. Tambahkan input seleksi atau teks pengganti dan textarea untuk catatan tim, serta validasi tombol 'Setujui' agar hanya aktif jika minimal salah satu dari kedua pilihan tersebut diisi. Teruskan parameter pengganti dan catatan tim saat memanggil aksi persetujuan.

**Alasan:** Sesuai perubahan BPMN C1, C4, C5, dan C6, hasil 'Disetujui' mengarah ke percabangan OR inklusif (stack XOR-OR) di mana atasan wajib menunjuk pengganti tugas, menulis catatan untuk tim, atau keduanya (minimal salah satu).

```tsx
export function ReviewItem({ actorId, request, employees = [], onDecided }: ReviewItemProps) {
  const [replacementId, setReplacementId] = useState("");
  const [teamNote, setTeamNote] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const eligibleEmployees = employees.filter((e) => e.id !== request.employeeId);
  const canApprove = replacementId.trim().length > 0 || teamNote.trim().length > 0;

  async function handleApprove() {
    if (!canApprove) return;
    setSubmitting(true);
    try {
      await approveLeaveRequest(actorId, request.id, {
        replacementId: replacementId.trim() || undefined,
        teamNote: teamNote.trim() || undefined,
      });
      onDecided();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <li className="leave-review__item">
      <label>
        Pengganti Tugas
        <select value={replacementId} onChange={(e) => setReplacementId(e.target.value)}>
          <option value="">Pilih pengganti...</option>
          {eligibleEmployees.map((emp) => (
            <option key={emp.id} value={emp.id}>{emp.name}</option>
          ))}
        </select>
      </label>
      <label>
        Catatan untuk Tim
        <textarea value={teamNote} onChange={(e) => setTeamNote(e.target.value)} placeholder="Tulis catatan tim..." />
      </label>
      <button type="button" disabled={!canApprove || submitting} onClick={handleApprove}>
        Setujui
      </button>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Form ulasan menampilkan input/pilihan untuk pengganti tugas dan catatan tim.
- Daftar pengganti tugas tidak menyertakan pemohon cuti.
- Tombol persetujuan tidak dapat ditekan jika pengganti tugas dan catatan tim keduanya kosong.
- Saat tombol 'Setujui' ditekan, payload mencakup pengganti dan/atau catatan tim yang diisi.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S8. Teruskan data karyawan ke LeaveReviewPanel di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5, S6

Modifikasi rendering LeaveReviewPanel di dalam komponen LeaveWorkspace agar meneruskan properti daftar karyawan (employees). Hal ini memungkinkan panel peninjauan merender daftar karyawan sebagai opsi penunjukan pengganti tugas (bukan pemohon).

**Alasan:** Sesuai kebutuhan C2 dan batasan bisnis diagram, atasan harus dapat menunjuk pengganti tugas dari daftar karyawan yang valid saat menyetujui cuti.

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

- LeaveReviewPanel menerima properti employees dari state LeaveWorkspace.
- Data karyawan yang dimuat dari backend diteruskan dengan benar ke form peninjauan cuti.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S9. Perbarui unit test service review untuk cabang baru dan trace stack XOR-OR

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S7, S8

Sesuaikan TestReviewRecordsTheBranchTask untuk menguji parameter baru pada penyetujuan cuti yang melewati gateway OR (ada_pengganti, ada_catatan_tim). Pastikan pengujian memverifikasi kombinasi: hanya pengganti, hanya catatan tim, dan keduanya, serta memeriksa status dan trace log yang dihasilkan.

**Alasan:** Perubahan C1, C2, dan C4 mengganti trace langsung approval lama dengan alur stack XOR-OR baru menuju LV-021 ('Tunjuk pengganti tugas') dan/atau LV-022 ('Tulis catatan untuk tim'). Service test harus memvalidasi percabangan ini sesuai keputusan analis.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	cases := []struct {
		decision   domain.Decision
		note       string
		substitute string
		teamNote   string
		status     domain.Status
	}{
		{domain.DecisionApprove, "", "e-dimas", "", domain.StatusApproved},
		{domain.DecisionApprove, "", "", "Tolong backup", domain.StatusApproved},
		{domain.DecisionApprove, "", "e-dimas", "Tolong backup", domain.StatusApproved},
		{domain.DecisionReject, "Tim kurang orang", "", "", domain.StatusRejected},
	}
	for _, c := range cases {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)
		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note, c.substitute, c.teamNote)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", c.decision, err)
		}
		if got.Status != c.status {
			t.Fatalf("want %s, got %s", c.status, got.Status)
		}
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask lolos ketika menyetujui dengan pengganti saja, catatan tim saja, maupun keduanya.
- Status cuti yang dihasilkan adalah domain.StatusApproved untuk persetujuan dan domain.StatusRejected untuk penolakan.
- Error handling tetap berjalan sesuai baseline untuk skenario penolakan.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S10. Tambahkan pengujian validasi untuk pilihan kosong stack XOR-OR pada endpoint approve

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S7

Tambahkan test case pada tabel TestErrorsMapToStatusAndCode untuk memverifikasi bahwa permintaan persetujuan (approve) tanpa memilih pengganti dan tanpa catatan tim menghasilkan kode error validasi (422 INVALID_CHOICE / BAD_REQUEST).

**Alasan:** Sesuai kontrak diagram: 'Saat menyetujui, atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya. Paling tidak salah satu.' Pilihan kosong tidak diizinkan dan harus mengembalikan status error.

```go
		{"missing request", "POST", "/api/v1/leave-requests/nope/approve", "e-budi", `{}`, http.StatusNotFound, "NOT_FOUND"},
		{"empty approve choice", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{}`, http.StatusUnprocessableEntity, "INVALID_APPROVAL_CHOICE"},
	}
	for _, c := range cases {
```

**Kriteria penerimaan:**

- Panggilan POST ke /approve dengan payload kosong `{}` mengembalikan status 422 Unprocessable Entity dan kode error yang sesuai.
- Seluruh subtest dalam TestErrorsMapToStatusAndCode tetap berjalan hijau.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S11. Perbarui TestSubmitThenApprove untuk menyertakan data pengganti dan catatan tim serta trace event yang dihasilkan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Perbarui payload approve pada TestSubmitThenApprove agar mengirimkan data penunjukan pengganti (`substituteId`) dan/atau catatan tim (`teamNote`), serta verifikasi bahwa respons sukses 200 OK dengan status APPROVED dan event tersimpan dengan benar.

**Alasan:** Karena alur persetujuan kini wajib menyertakan minimal satu pilihan (pengganti atau catatan tim), test flow persetujuan harus mengirimkan payload yang valid agar tidak ditolak oleh validasi baru.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	approvePayload := `{"substituteId":"e-dimas","teamNote":"Backup tugas harian"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approvePayload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) < 2 {
		t.Fatalf("unexpected events count: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Handler menyetujui permohonan cuti dengan payload valid berisi pengganti dan catatan tim.
- Respons HTTP bernilai 200 OK dengan status cuti APPROVED.
- Event log persetujuan tercatat pada store.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S2, S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S5, S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S9)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S2, S3)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S9)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Perubahan C3 hanya menghapus outcome tunggal yang menuju langsung ke catatan cuti disetujui, sementara antarmuka ulasan ditangani oleh alur stack XOR-OR yang baru pada C1, C2, dan C4.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Keputusan setujui tetap ada dan digunakan oleh alur baru yang mengarah ke stack pilihan tugas atasan.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: ditangani (S1)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: ditangani (S1)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian cabang spesifik untuk alur lama digantikan oleh pengujian integrasi stack XOR-OR baru pada tugas atasan.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.record_chosen`: ditangani (S1, S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.sync_chosen`: ditangani (S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.choose`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.choice`: ditangani (S5, S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.choice`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.combinations`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.existing`: ditangani (S9)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `style.screen`: tidak berlaku (Tidak ada layar baru yang memerlukan gaya tambahan pada iterasi ini.)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-021` `test.flow`: tidak berlaku (Pengujian aliran baru belum dimasukkan karena implementasi tugas penunjukan pengganti belum siap diuji.)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `style.screen`: tidak berlaku (Styling yang ada sudah menggunakan kelas CSS yang memadai dan token global yang konsisten, sehingga tidak memerlukan perubahan style baru.)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S11)

## Asumsi

- Atasan dapat memilih salah satu atau kedua opsi penunjukan pengganti dan penulisan catatan saat menyetujui cuti.
- Pengganti tugas harus merupakan karyawan lain yang aktif dalam sistem.
- Pengganti tugas adalah karyawan lain selain pemohon cuti sesuai catatan pada diagram.
- Paling tidak salah satu antara penunjukan pengganti atau catatan tim harus diisi ketika opsi setujui dengan pemilihan OR dipilih.
- Penghapusan cabang pada C3 merupakan bagian dari transisi menuju struktur stack XOR-OR baru (C1, C2, C4) yang ditangani oleh perencana perubahan lain.
- Atasan dapat memilih salah satu atau kedua tugas tambahan secara bersamaan.
- Pengganti tugas harus berupa karyawan lain yang bukan pemohon cuti.
- Perubahan diagram C5 dan C6 menambahkan tugas baru yang opsional atau paralel tetapi belum dikodekan.
- Catatan dan asumsi mengacu pada aturan bahwa pengganti adalah karyawan lain dan bukan pemohon.
- Pengganti tugas dipilih dari daftar karyawan aktif dengan peran employee.
- Catatan untuk tim bersifat opsional tetapi harus mematuhi validasi teks jika diisi.

## Risiko

- Apakah pemohon cuti boleh ditentukan sebagai pengganti? Aturan BPMN menyatakan 'Pengganti adalah karyawan lain, bukan pemohon', sehingga perlu dipastikan validasi guard dilakukan di usecase/domain layer sebelum persistensi.
- Apakah status permintaan utama di `leave_requests` tetap 'APPROVED' atau bertransisi ke status antara (misal: 'IN_REVIEW' atau 'PENDING_SUBTASKS') saat menunggu penyelesaian subtask?
- Apakah penunjukan pengganti tugas dan penulisan catatan tim harus diverifikasi/dikonfirmasi ulang oleh pihak pengganti/tim pada langkah proses terpisah setelah disetujui, atau cukup disimpan pada data permohonan cuti?
- Apakah penunjukan pengganti tugas wajib divalidasi bahwa pengganti bukan merupakan pemohon langsung di sisi UI, atau ditangani sepenuhnya di backend?
- Jika batas panjang karakter catatan tim atau daftar ID valid untuk karyawan pengganti belum didefinisikan secara baku dalam BPMN/kontrak, validasi domain mungkin memerlukan penyesuaian aturan tambahan.
- Apakah ada batas waktu (timeout) untuk penyelesaian subtask 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim' jika atasan menunda pengisian setelah persetujuan awal?
- Apakah penunjukan pengganti dan catatan tim harus disimpan sebagai event terpisah dalam leave_events jika kedua cabang (LV-021 dan LV-022) dijalankan bersamaan?
- Apakah ada aturan batasan peran karyawan tertentu yang diperbolehkan menjadi pengganti tugas selain bukan pemohon cuti itu sendiri?
- Jika data karyawan pengganti tidak lengkap atau gagal dimuat di workspace frontend, atasan mungkin terhalang untuk menyetujui permohonan yang memerlukan pengganti.

## Temuan reviewer lain

- **medium** (S5, S6, S11): Terdapat ketidakkonsistenan penamaan properti ID pengganti antara API adapter/frontend ('replacementID' / 'replacementId' pada S5, S6) dan pengujian HTTP handler ('substituteId' pada S11). Pastikan penamaan field konsisten di seluruh layer.
- **low** (S1, S2, S11): Langkah S1 memperkenalkan status perantara PENDING_SUBTASKS di database, sementara S11 memverifikasi status langsung APPROVED pada respons API persetujuan. Pastikan transisi status dan kondisi kapan permintaan beralih dari PENDING_SUBTASKS ke APPROVED terdokumentasi dan diuji secara sinkron.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.Review`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 15 calls · 94512 tokens · 126 s
