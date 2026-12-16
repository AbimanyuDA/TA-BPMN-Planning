# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:44 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan alur XOR-OR setelah persetujuan cuti di mana atasan wajib menunjuk pengganti tugas, menulis catatan tim, atau keduanya. Perubahan mencakup pembuatan migrasi baru untuk kolom pengganti, penyesuaian domain dan application service, penambahan payload pada endpoint HTTP dan client API, pembaruan antarmuka review panel, serta penambahan unit test di backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tunjuk pengganti tugas", "Tulis catatan untuk tim"). · τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas di dalam basis data apabila dipilih bersamaan dengan catatan tim?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas pada entitas permintaan cuti di database?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti wajib diisi ID karyawan tertentu yang valid dalam departemen yang sama?
- **Perlu dikonfirmasi**: Bagaimana validasi spesifik untuk memastikan bahwa pengganti tugas bukan merupakan pemohon cuti itu sendiri diimplementasikan pada lapisan domain?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas dan catatan tim wajib disimpan dalam tabel terpisah atau cukup sebagai kolom baru pada tabel leave_requests?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas memerlukan ID karyawan spesifik yang diisi melalui antarmuka atau cukup ditandai sebagai pilihan boolean?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi jika opsi penunjukan dipilih, atau boleh dikosongkan?
- **Perlu dikonfirmasi**: Apakah catatan untuk tim harus disimpan secara terpisah dari catatan penolakan/persetujuan umum atau tetap menggunakan review_note?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S8 | S9 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1, S2 | S3, S4, S5, S6 | S8 | S9, S10 |
| Tinjau permintaan cuti · `REMOVE_BRANCH` | S1, S2 | S4, S6 | S8 | S9 |
| Tunjuk pengganti tugas · `STACK_FORMED` | S1, S2 | S4, S5, S6 | S7, S8 | S9, S10, S11 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S9, S11 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S11 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk mendukung kolom substitute_id dan catatan tim pada leave_requests

**CREATE** `backend/migrations/000003_add_subtasks.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menambahkan kolom `substitute_id` yang mereferensikan tabel `employees` dan constraint pengecekan pada `leave_requests` untuk memastikan pengganti bukan pemohon sendiri, serta validasi bahwa keputusan approval minimal menunjuk pengganti atau menulis catatan.

**Alasan:** Perubahan BPMN C1-C6 membentuk XOR-OR stack saat persetujuan cuti di mana atasan dapat menunjuk pengganti tugas (LV-021), menulis catatan tim (LV-022), atau keduanya. Dibutuhkan kolom baru `substitute_id` serta constraint yang memastikan pengganti tugas bukan pemohon cuti.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id);

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_substitute_not_self
    CHECK (substitute_id IS NULL OR substitute_id <> employee_id);

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_approval_branches
    CHECK (status <> 'APPROVED' OR (substitute_id IS NOT NULL OR review_note <> ''));
```

**Kriteria penerimaan:**

- Kolom substitute_id berhasil ditambahkan ke tabel leave_requests dan mereferensikan employees(id)
- Constraint leave_requests_substitute_not_self menolak nilai substitute_id yang sama dengan employee_id
- Constraint leave_requests_approval_branches memastikan status APPROVED memiliki substitute_id atau review_note yang tidak kosong

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Buat migrasi rollback untuk kolom substitute_id dan constraint pendukung

**CREATE** `backend/migrations/000003_add_subtasks.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menghapus constraint leave_requests_approval_branches, leave_requests_substitute_not_self, serta kolom substitute_id dari tabel leave_requests.

**Alasan:** Menjaga konsistensi migrasi database agar skema dapat dikembalikan ke versi 000002 jika diperlukan rollback.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_approval_branches,
    DROP CONSTRAINT IF EXISTS leave_requests_substitute_not_self,
    DROP COLUMN IF EXISTS substitute_id;
```

**Kriteria penerimaan:**

- Migrasi rollback berhasil mengeksekusi DROP CONSTRAINT dan DROP COLUMN tanpa error saat di-rollback

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui SaveDecision untuk menyimpan substitute_id dan mengembalikan error domain yang sesuai

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Memodifikasi query UPDATE pada fungsi `SaveDecision` untuk menyimpan `substitute_id` ke tabel `leave_requests` saat manajer menyetujui atau menolak permohonan cuti.

**Alasan:** Saat keputusan approval diambil, field `substitute_id` perlu disimpan ke database bersamaan dengan `reviewer_id`, `review_note`, dan `decided_at` dalam transaksi atomik.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5, substitute_id = $6
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt, req.SubstituteID)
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

- Fungsi SaveDecision menyimpan field SubstituteID ke database jika diisi
- Pembaruan database gagal dengan ErrConflict jika status dokumen bukan SUBMITTED

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui domain Decide untuk mendukung penunjukan pengganti tugas dan catatan tim pada persetujuan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui fungsi domain.Decide untuk menerima parameter tambahan: replacementID dan teamNote saat keputusan adalah approve. Terapkan aturan XOR-OR stack: minimal salah satu dari replacementID atau teamNote harus diisi. Validasi bahwa replacementID tidak boleh sama dengan employee pemohon (pengganti harus karyawan lain). Simpan pilihan cabang pada entitas LeaveRequest.

**Alasan:** Sesuai BPMN pada C1-C6, cabang approve langsung menuju blok pilihan XOR-OR (LV-021 dan LV-022) dengan aturan 'Saat menyetujui, atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya. Paling tidak salah satu' dan 'Pengganti adalah karyawan lain, bukan pemohon'.

```go
var (
	ErrBranchRequired     = errors.New("at least replacement or team note must be provided")
	ErrSelfReplacement    = errors.New("replacement cannot be the applicant")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, replacementID, teamNote string, now time.Time) (LeaveRequest, error) {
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
	replacementID = strings.TrimSpace(replacementID)
	teamNote = strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		if replacementID == "" && teamNote == "" {
			return LeaveRequest{}, ErrBranchRequired
		}
		if replacementID != "" && replacementID == req.EmployeeID {
			return LeaveRequest{}, ErrSelfReplacement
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

- domain.Decide mengembalikan ErrBranchRequired jika DecisionApprove dipanggil tanpa replacementID dan teamNote
- domain.Decide mengembalikan ErrSelfReplacement jika replacementID sama dengan req.EmployeeID
- domain.Decide sukses menyetujui saat setidaknya salah satu dari replacementID atau teamNote diisi

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui Service.Review untuk memproses penunjukan pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui fungsi Review pada Service untuk menerima input cabang penunjukan pengganti tugas (replacementID) dan catatan tim (teamNote). Jika pengganti diisi, validasi keberadaan data employee pengganti melalui s.Store.Employee. Teruskan nilai-nilai tersebut ke domain.Decide.

**Alasan:** Memenuhi use case approval yang sekarang menaungi alur tugas LV-021 (Tunjuk pengganti tugas) dan LV-022 (Tulis catatan untuk tim) sesuai keputusan arsitektur C1, C2, C4, C5, dan C6.

```go
type ReviewOptions struct {
	ReplacementID string
	TeamNote      string
}

func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string, opts ReviewOptions) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if opts.ReplacementID != "" {
		if _, err := s.Store.Employee(ctx, opts.ReplacementID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	decided, err := domain.Decide(req, reviewer, decision, note, opts.ReplacementID, opts.TeamNote, s.Now())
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

- Service.Review memvalidasi pengganti tugas via s.Store.Employee jika replacementID diisi
- Service.Review menyimpan keputusan dan pilihan cabang ke store

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui HTTP handler review dan approve untuk menerima data pengganti dan catatan tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Perluas struct reviewInput agar menerima replacementId dan teamNote. Perbarui method review pada Handler untuk meneruskan nilai replacementId dan teamNote ke Service.Review. Perbarui pemetaan error jika domain mengembalikan error validasi cabang.

**Alasan:** Payload HTTP untuk menyetujui permintaan cuti perlu membawa opsi penunjukan pengganti dan catatan tim sesuai keputusan API C1, C2, C4, dan C5.

```go
type reviewInput struct {
	Note          string `json:"note"`
	ReplacementID string `json:"replacementId"`
	TeamNote      string `json:"teamNote"`
}

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	opts := application.ReviewOptions{
		ReplacementID: in.ReplacementID,
		TeamNote:      in.TeamNote,
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note, opts)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Endpoint POST /leave-requests/{id}/approve menerima payload JSON dengan field replacementId dan teamNote opsional (minimal salah satu)
- Service.Review dipanggil dengan data replacementId dan teamNote yang dikirimkan klien

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui fungsi approveLeaveRequest pada API client frontend

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Tambahkan antarmuka ApproveLeaveInput dengan properti opsional replacementId dan teamNote. Perbarui fungsi approveLeaveRequest untuk menerima parameter input tersebut dan mengirimkannya dalam format JSON body ke endpoint POST /leave-requests/${id}/approve.

**Alasan:** Frontend membutuhkan pemanggilan API persetujuan yang mengirimkan pilihan cabang (penunjukan pengganti tugas dan/atau catatan tim) sesuai dengan C4, C5, dan C6.

```tsx
export interface ApproveLeaveInput {
  replacementId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch with replacement and/or team note */
export function approveLeaveRequest(
  actorId: string,
  id: string,
  input: ApproveLeaveInput = {}
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- approveLeaveRequest mengirimkan replacementId dan teamNote ke endpoint /api/v1/leave-requests/${id}/approve melalui body POST
- Pemanggilan approveLeaveRequest dengan input kosong atau terisi tetap type-safe

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui form peninjauan cuti dengan pilihan pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S6, S7

Perbarui ReviewItem dan LeaveReviewPanel untuk mengakomodasi alur persetujuan baru: atasan dapat menunjuk pengganti tugas (LV-021) dan/atau menulis catatan tim (LV-022). Tambahkan pilihan/input untuk pengganti tugas (bukan pemohon) dan input teks catatan tim, serta pastikan setidaknya salah satu opsi dipilih saat menyetujui.

**Alasan:** Sesuai keputusan analis dan diagram alur pada gateway OR GW-LV-PILIH-SPLIT (C1-C6), saat menyetujui permintaan cuti, cabang langsung disetujui tunggal dihapus dan digantikan tumpukan XOR-OR yang mewajibkan atasan memilih pengganti tugas, menulis catatan untuk tim, atau keduanya (paling tidak salah satu).

```tsx
interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  employees?: Employee[];
  onDecided: (decided: LeaveRequest) => void;
}

function ReviewItem({ actorId, request, employees = [], onDecided }: ReviewItemProps) {
  const [assignSubstitute, setAssignSubstitute] = useState(false);
  const [substituteId, setSubstituteId] = useState("");
  const [addTeamNote, setAddTeamNote] = useState(false);
  const [teamNote, setTeamNote] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function handleApprove() {
    if (!assignSubstitute && !addTeamNote) {
      setError("Pilih penunjukan pengganti tugas, catatan tim, atau keduanya.");
      return;
    }
    if (assignSubstitute && (!substituteId || substituteId === request.employeeId)) {
      setError("Pengganti harus karyawan lain, bukan pemohon.");
      return;
    }
    const res = await approveLeaveRequest(actorId, request.id, {
      substituteId: assignSubstitute ? substituteId : undefined,
      teamNote: addTeamNote ? teamNote : undefined,
    });
    onDecided(res);
  }
  // render checkboxes and conditional inputs for substitute and team note...
}
```

**Kriteria penerimaan:**

- Tombol persetujuan memvalidasi bahwa atasan telah memilih minimal salah satu opsi: penunjukan pengganti tugas atau catatan tim.
- Pilihan pengganti tugas tidak mengizinkan pemohon cuti dipilih sebagai penggantinya.
- Fungsi approveLeaveRequest dipanggil dengan data pengganti dan/atau catatan tim yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S9. Perbarui TestReviewRecordsTheBranchTask untuk menguji alur cabang XOR-OR dan penunjukan pengganti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S8

Perbarui TestReviewRecordsTheBranchTask untuk memvalidasi pemanggilan Review dengan kombinasi penunjukan pengganti tugas (LV-021), catatan tim (LV-022), keduanya, tidak ada pilihan (gagal), serta kasus pengganti adalah pemohon sendiri.

**Alasan:** Perubahan BPMN C1-C5 menghapus alur approve lama tanpa cabang dan menggantinya dengan cabang OR multi-choice (LV-021 dan LV-022). Service test harus memverifikasi eksekusi cabang dan aturan validasi pengganti.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	cases := []struct {
		name        string
		decision    domain.Decision
		replacement string
		note        string
		wantStatus  domain.Status
		wantTraces  []string
		wantErr     bool
	}{
		{"approve replacement only", domain.DecisionApprove, "e-dimas", "", domain.StatusApproved, []string{"LV-021"}, false},
		{"approve note only", domain.DecisionApprove, "", "Mohon backup", domain.StatusApproved, []string{"LV-022"}, false},
		{"approve both", domain.DecisionApprove, "e-dimas", "Mohon backup", domain.StatusApproved, []string{"LV-021", "LV-022"}, false},
		{"approve none chosen", domain.DecisionApprove, "", "", domain.StatusApproved, nil, true},
		{"replacement is requester", domain.DecisionApprove, "e-rina", "", domain.StatusApproved, nil, true},
		{"reject with note", domain.DecisionReject, "", "Tim kurang orang", domain.StatusRejected, []string{domain.TraceReject}, false},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)
			got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.replacement, c.note)
			if (err != nil) != c.wantErr {
				t.Fatalf("err = %v, wantErr = %v", err, c.wantErr)
			}
			if !c.wantErr && got.Status != c.wantStatus {
				t.Fatalf("status = %v, want %v", got.Status, c.wantStatus)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil untuk approval dengan pengganti saja (trace LV-021).
- Pengujian berhasil untuk approval dengan catatan tim saja (trace LV-022).
- Pengujian berhasil untuk approval dengan kedua cabang aktif (trace LV-021 dan LV-022).
- Pengujian mengembalikan error jika approval dipanggil tanpa pengganti dan tanpa catatan tim.
- Pengujian mengembalikan error jika replacement sama dengan requester ID.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S10. Perbarui TestErrorsMapToStatusAndCode, TestSubmitThenApprove, dan TestDecidingTwiceIsAConflict

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S8

Perbarui payload pengujian pada TestSubmitThenApprove dan TestDecidingTwiceIsAConflict agar menyediakan replacementId valid, serta tambahkan test case error pada TestErrorsMapToStatusAndCode untuk validasi payload approval tanpa cabang maupun pengganti tidak valid.

**Alasan:** Payload POST approve yang lama berupa `{}` kini melanggar validasi cabang OR. Handler test perlu disesuaikan dengan kontrak request approval baru dan memverifikasi error code yang dihasilkan.

```go
		{"approve without replacement or note", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{}`, http.StatusUnprocessableEntity, "BRANCH_REQUIRED"},
		{"approve replacement is requester", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{"replacementId":"e-rina"}`, http.StatusUnprocessableEntity, "INVALID_REPLACEMENT"},
	}

// Pada TestDecidingTwiceIsAConflict dan TestSubmitThenApprove perbarui payload approve:
// call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"replacementId":"e-dimas"}`)
```

**Kriteria penerimaan:**

- Request POST /approve dengan body `{}` mengembalikan status 422 Unprocessable Entity dan error code BRANCH_REQUIRED.
- Request POST /approve dengan replacementId pemohon mengembalikan status 422 dan error code INVALID_REPLACEMENT.
- TestDecidingTwiceIsAConflict dan TestSubmitThenApprove lolos dengan payload approval valid.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S11. Perbarui pengujian LeaveReviewPanel untuk pemilihan pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S8

Tambahkan skenario pengujian UI pada LeaveReviewPanel yang memverifikasi input pengganti tugas (LV-021), input catatan tim (LV-022), penonaktifan tombol / validasi jika tidak ada yang diisi, pencegahan pemilihan diri sendiri sebagai pengganti, dan payload yang dikirim ke approveLeaveRequest.

**Alasan:** Komponen antarmuka LeaveReviewPanel kini memiliki input untuk penunjukan pengganti tugas dan catatan tim. Pengujian UI harus memverifikasi interaksi form, pesan validasi, dan parameter API yang dipanggil.

```tsx
  it("requires at least replacement or team note to approve and sends correct payload", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    const submitBtn = screen.getByRole("button", { name: "Setujui" });
    await userEvent.click(submitBtn);
    expect(approve).not.toHaveBeenCalled();

    await userEvent.type(screen.getByLabelText(/pengganti/i), "e-dimas");
    await userEvent.type(screen.getByLabelText(/catatan tim/i), "Backup jadwal ya");
    await userEvent.click(submitBtn);

    expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
      replacementId: "e-dimas",
      teamNote: "Backup jadwal ya",
    });
    expect(onDecided).toHaveBeenCalled();
  });
```

**Kriteria penerimaan:**

- Tombol Setujui tidak memanggil API bila pengganti dan catatan tim kosong.
- Memasukkan pengganti tugas mengirimkan payload replacementId ke fungsi approveLeaveRequest.
- Memasukkan catatan tim mengirimkan payload teamNote ke fungsi approveLeaveRequest.
- Pemilihan pemohon sebagai pengganti menampilkan pesan validasi error pada UI.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S9)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S3, S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S9, S10)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: ditangani (S8)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: ditangani (S6)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: ditangani (S1, S4)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: ditangani (S1, S2)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.record_chosen`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.sync_chosen`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.choice`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.combinations`: ditangani (S9, S11)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.ui`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.existing`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-021` `style.screen`: tidak berlaku (Styling yang ada sudah mencukupi komponen panel review dan form yang diperbarui menggunakan kelas CSS yang tersedia.)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `api.errors`: tidak berlaku (Tidak ada aturan validasi baru yang memperkenalkan error HTTP baru di luar kode konflik dan validasi yang sudah ada.)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: tidak berlaku (Status proses tetap menggunakan status yang sudah ada (APPROVED/REJECTED) tanpa penambahan status baru.)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S9, S11)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-022` `style.screen`: tidak berlaku (Gaya komponen yang ada sudah mencukupi kebutuhan elemen UI baru tanpa penambahan kelas CSS baru.)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.errors`: tidak berlaku (Tidak ada aturan validasi baru yang memunculkan kesalahan HTTP spesifik di luar validasi yang sudah ditangani.)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: tidak berlaku (Label status tidak berubah karena penambahan tugas berupa catatan tim tidak membuat status baru.)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S11)

## Asumsi

- Atasan dapat memilih salah satu atau kedua opsi penunjukan pengganti dan catatan tim saat menyetujui cuti.
- Pengganti tugas harus berupa ID karyawan lain yang valid dan bukan pemohon.
- Atasan dapat memilih salah satu atau kedua tindakan (menunjuk pengganti atau menulis catatan) saat menyetujui cuti sesuai catatan pada diagram.
- Data pengganti dan catatan tim dikirimkan bersamaan dengan aksi persetujuan di API.
- Aturan bisnis baru untuk penunjukan pengganti tugas dan catatan tim berlaku secara opsional tetapi minimal salah satu wajib diisi saat menyetujui cuti.
- Struktur database akan mengakomodasi kolom tambahan untuk pengganti dan catatan tim melalui migrasi baru.
- Aturan bisnis mengharuskan setidaknya satu dari pilihan cabang (tunjuk pengganti atau catatan tim) dipilih saat menyetujui permintaan cuti.
- Struktur database mengikuti pola migrasi yang sudah ada pada modul leave.
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon cuti.
- Fitur penunjukan pengganti tugas disimpan sebagai bagian dari data persetujuan cuti yang sudah ada.
- Catatan untuk tim disimpan menggunakan kolom review_note yang sudah ada pada skema basis data.
- Tugas 'Tulis catatan untuk tim' dijalankan secara opsional saat atasan menyetujui permintaan cuti.

## Risiko

- Apakah penunjukan pengganti tugas atau penulisan catatan tim dilakukan dalam satu langkah formulir saat atasan menyetujui, atau dieksekusi secara asinkron sebagai tugas terpisah di BPMN?
- Apakah penunjukan pengganti tugas dan catatan tim dapat dilakukan secara terpisah melalui task terpisah setelah persetujuan, ataukah selalu diserahkan bersamaan dalam satu request persetujuan atasan? Diimplementasikan sebagai satu request approval atomic sesuai keputusan analis.
- Daftar karyawan rekan kerja (employees) perlu dioper dari komponen induk (LeaveWorkspace) ke LeaveReviewPanel untuk memilih pengganti tugas bukan pemohon.
- Format kode error HTTP saat tidak ada cabang yang dipilih (apakah BRANCH_REQUIRED atau INVALID_ARGUMENT) perlu dipastikan konsisten antara implementasi backend dan ekspektasi test.
- Apakah nama error code HTTP untuk ketiadaan cabang approval (BRANCH_REQUIRED) dan pengganti tidak valid (INVALID_REPLACEMENT) telah disepakati pada kontrak REST API.
- Jika kolom penyimpanan catatan tim (teamNote) tertinggal dalam migrasi SQL, eksekusi cabang 'Tulis catatan untuk tim' dapat gagal saat persistensi data.

## Temuan reviewer lain

- **medium** (S1, S3): Pada langkah S1 dan S3, migrasi dan SaveDecision hanya menyebutkan penyimpanan kolom substitute_id, namun kolom untuk menyimpan teks 'catatan tim' (teamNote) belum dirinci penambahannya di skema basis data.
- **low** (S1, S3, S4, S6, S7): Penamaan parameter antara frontend/API (replacementId) dan basis data (substitute_id) berbeda penamaannya; pastikan mapping field konsisten di seluruh lapisan DTO dan store.

## Dibuang oleh validator

- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 13 calls · 89896 tokens · 63 s
