# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:26 UTC

## Ringkasan

Rencana ini menambahkan alur percabangan inklusif (XOR-OR stack) pada persetujuan cuti di mana atasan dapat menunjuk pengganti tugas, menulis catatan tim, atau keduanya saat menyetujui permohonan. Perubahan mencakup skema database baru untuk menyimpan substitute_id dan team_note, pembaruan domain model, use case, HTTP API handler, komponen UI peninjauan dan daftar cuti, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tunjuk pengganti tugas", "Tulis catatan untuk tim"). · τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah penunjukan pengganti dan penulisan catatan tim dilakukan sekaligus di formulir persetujuan yang sama pada LV-002, ataukah memerlukan endpoint dan status antrean tersendiri setelah persetujuan awal diberikan?
- **Perlu dikonfirmasi**: Apakah peran atau kualifikasi tertentu (misalnya departemen yang sama) dipersyaratkan bagi karyawan pengganti, selain aturan bahwa pengganti bukan pemohon cuti itu sendiri?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S2, S4, S5, S6 | - | S12, S13, S14 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1 | S2, S4, S5, S6 | S8 | S12, S13, S14 |
| Tinjau permintaan cuti · `REMOVE_BRANCH` | - | S4, S6 | S8 | S13, S14, S15, S16 |
| Tunjuk pengganti tugas · `STACK_FORMED` | S1, S3 | S2, S4, S5, S6 | S7, S8 | S12, S15, S16 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S3 | S2, S4, S5, S6 | S7, S8, S9, S10, S11 | S12, S13, S14, S15, S16 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S3 | S2, S4, S5, S6 | S7, S8, S9, S10, S11 | S13, S14, S15, S16 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom substitute_id dan team_note serta constraint pendukung alur persetujuan pada leave_requests

**CREATE** `backend/migrations/000003_add_review_branches.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menjalankan migrasi DDL untuk tabel leave_requests:
1. Menambahkan kolom nullable `substitute_id TEXT REFERENCES employees (id)` untuk tugas 'Tunjuk pengganti tugas' (LV-021).
2. Menambahkan kolom `team_note TEXT NOT NULL DEFAULT ''` untuk tugas 'Tulis catatan untuk tim' (LV-022).
3. Menambahkan CHECK constraint `check_substitute_not_requester` yang memastikan `substitute_id` tidak sama dengan `employee_id`.
4. Menambahkan CHECK constraint `check_approval_branch` untuk merefleksikan guard stack XOR-OR dan transisi status langsung ke `APPROVED`: ketika status adalah `APPROVED`, minimal salah satu dari `substitute_id` tidak NULL atau `team_note <> ''` harus terpenuhi.
Dokumen bertransisi langsung dari `SUBMITTED` ke status akhir `APPROVED` (atau `REJECTED`) dalam satu aksi persetujuan tanpa status antara terpisah.

**Alasan:** Sesuai keputusan arsitektur BPMN untuk XOR-OR stack persetujuan cuti dan aktivitas LV-021 serta LV-022, aksi pemilihan pengganti dan/atau catatan tim diselesaikan secara atomik oleh atasan bersamaan dengan persetujuan dokumen, sehingga status dokumen bertransisi dari SUBMITTED langsung ke APPROVED dengan memverifikasi pilihan cabang yang tersimpan.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_substitute_not_requester CHECK (substitute_id IS NULL OR substitute_id <> employee_id),
    ADD CONSTRAINT check_approval_branch CHECK (
        status <> 'APPROVED' OR (substitute_id IS NOT NULL OR team_note <> '')
    );
```

**Kriteria penerimaan:**

- Migrasi 000003_add_review_branches.up.sql berhasil dieksekusi tanpa error pada database PostgreSQL.
- Kolom substitute_id dan team_note terbentuk pada tabel leave_requests.
- Percobaan INSERT atau UPDATE data dengan status APPROVED tanpa substitute_id dan tanpa team_note ditolak oleh constraint check_approval_branch.
- Percobaan INSERT atau UPDATE data dengan substitute_id sama dengan employee_id ditolak oleh constraint check_substitute_not_requester.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S3. Rollback skema kolom substitute_id dan team_note beserta constraint pada leave_requests

**CREATE** `backend/migrations/000003_add_review_branches.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menghapus constraint check_approval_branch dan check_substitute_not_requester, serta menghapus kolom team_note dan substitute_id dari tabel leave_requests.

**Alasan:** Menyediakan skrip rollback migrasi yang simetris dengan file migrasi up sesuai konvensi migration tool repositori.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_approval_branch,
    DROP CONSTRAINT IF EXISTS check_substitute_not_requester,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS substitute_id;
```

**Kriteria penerimaan:**

- Migrasi 000003_add_review_branches.down.sql berhasil dieksekusi dan mengembalikan skema leave_requests ke kondisi migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

### Backend

#### S2. Perbarui SaveDecision dan pemindaian query untuk persistensi substitute_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Memperbarui query SELECT (selectRequest dan method scan) serta method SaveDecision pada postgres.Store:
1. Pada SaveDecision, perbarui query UPDATE tabel leave_requests agar menyimpan substitute_id dan team_note dari domain.LeaveRequest bersama reviewer_id, review_note, status, dan decided_at. Tetap jaga concurrency guard `status = 'SUBMITTED'`.
2. Pastikan mapping/pemindaian scan query SELECT permintaan cuti turut membaca kolom substitute_id dan team_note ke struct domain.LeaveRequest.
3. Perubahan ini mengeksekusi transisi status dokumen (state.transition) secara atomik dari SUBMITTED menjadi APPROVED/REJECTED saat cabang aktivitas LV-021 / LV-022 selesai.

**Alasan:** Sesuai kontrak fungsi Store.SaveDecision yang dipanggil oleh usecase Service.Review untuk mencatat status keputusan dan seluruh atribut cabang inclusive yang dipilih atasan dalam transaksi tunggal.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, substitute_id = $5, team_note = $6, decided_at = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`, 
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.SubstituteID, req.TeamNote, req.DecidedAt)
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

- Pemanggilan SaveDecision dengan data APPROVED menyimpan nilai substitute_id dan team_note ke database.
- Pemanggilan Request mengembalikan domain.LeaveRequest dengan field SubstituteID dan TeamNote yang telah terisi.
- Jika permintaan tidak lagi berstatus 'SUBMITTED', eksekusi SaveDecision mengembalikan domain.ErrConflict.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui domain.Decide dan definisikan struct persetujuan beserta guard XOR-OR stack

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan struct ApprovalOptions (berisi SubstituteID dan TeamNote) dan error baru ErrInvalidApprovalBranch, ErrSubstituteIsRequester. Memperbarui fungsi Decide agar menerima ApprovalOptions. Jika keputusan adalah DecisionApprove, validasi guard stack XOR-OR bahwa minimal salah satu cabang harus dipilih (SubstituteID terisi atau TeamNote tidak kosong). Jika SubstituteID diisi, validasi bahwa pengganti bukan merupakan pemohon (SubstituteID != req.EmployeeID). Jika lolos validasi, perbarui status req menjadi StatusApproved dengan menyimpan SubstituteID dan TeamNote.

**Alasan:** Sesuai BPMN dan catatan diagram: 'Saat menyetujui, atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya. Paling tidak salah satu' dan 'Pengganti adalah karyawan lain, bukan pemohon.' Menghapus alur persetujuan langsung tanpa cabang.

```go
var (
	ErrInvalidApprovalBranch = errors.New("at least substitute or team note must be provided")
	ErrSubstituteIsRequester = errors.New("substitute cannot be the requester")
)

type ApprovalOptions struct {
	SubstituteID *string
	TeamNote     string
}

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, opts ApprovalOptions, now time.Time) (LeaveRequest, error) {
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
		opts.TeamNote = strings.TrimSpace(opts.TeamNote)
		hasSub := opts.SubstituteID != nil && strings.TrimSpace(*opts.SubstituteID) != ""
		hasNote := opts.TeamNote != ""
		if !hasSub && !hasNote {
			return LeaveRequest{}, ErrInvalidApprovalBranch
		}
		if hasSub && *opts.SubstituteID == req.EmployeeID {
			return LeaveRequest{}, ErrSubstituteIsRequester
		}
		next.Status = StatusApproved
		next.SubstituteID = opts.SubstituteID
		next.TeamNote = opts.TeamNote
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

- Decide menolak persetujuan (DecisionApprove) tanpa substituteID dan tanpa teamNote dengan ErrInvalidApprovalBranch
- Decide menolak persetujuan jika substituteID sama dengan req.EmployeeID dengan ErrSubstituteIsRequester
- Decide menerima persetujuan jika salah satu atau kedua substituteID dan teamNote valid terisi
- Decide untuk DecisionReject tetap mempertahankan validasi kewajiban note

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui application.Review untuk memvalidasi pengganti dan meneruskan ApprovalOptions

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Memperbarui method Review pada Service agar menerima argumen tambahan opts domain.ApprovalOptions. Jika opts.SubstituteID diberikan, memverifikasi eksistensi karyawan pengganti melalui s.Store.Employee(ctx, *opts.SubstituteID). Meneruskan reviewer, decision, note, dan opts ke domain.Decide, lalu memanggil s.Store.SaveDecision(ctx, decided, decision.Trace()).

**Alasan:** Memastikan usecase memeriksa validitas karyawan pengganti tugas (bukan pemohon dan terdaftar di database) serta meneruskan pilihan cabang ke domain.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string, opts domain.ApprovalOptions) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if opts.SubstituteID != nil && *opts.SubstituteID != "" {
		if _, err := s.Store.Employee(ctx, *opts.SubstituteID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	decided, err := domain.Decide(req, reviewer, decision, note, opts, s.Now())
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

- Service.Review gagal jika substituteID yang dikirim tidak ditemukan di s.Store.Employee
- Service.Review berhasil memproses domain.Decide dengan domain.ApprovalOptions dan menyimpan ke Store.SaveDecision

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui HTTP handler review, DTO reviewInput, dan pemetaan error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Menambahkan field SubstituteID *string `json:"substituteId"` dan TeamNote string `json:"teamNote"` pada struct reviewInput. Mengubah method review agar memetakan input tersebut ke domain.ApprovalOptions dan meneruskannya ke Service.Review. Menambahkan pemetaan error ErrInvalidApprovalBranch dan ErrSubstituteIsRequester pada slice failures ke HTTP 422 Unprocessable Entity (INVALID_BRANCH dan INVALID_SUBSTITUTE).

**Alasan:** Menyesuaikan API contract agar endpoint POST /leave-requests/{id}/approve menerima parameter cabang (substituteId dan teamNote) dan mengembalikan status serta kode error yang sesuai jika melanggar validasi bisnis.

```go
type reviewInput struct {
	Note         string  `json:"note"`
	SubstituteID *string `json:"substituteId"`
	TeamNote     string  `json:"teamNote"`
}

// Pada slice failures di handler.go:
// {domain.ErrInvalidApprovalBranch, http.StatusUnprocessableEntity, problem{"INVALID_BRANCH", "Pilih setidaknya penunjukan pengganti atau catatan tim."}},
// {domain.ErrSubstituteIsRequester, http.StatusUnprocessableEntity, problem{"INVALID_SUBSTITUTE", "Pengganti tidak boleh pemohon cuti."}},

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	opts := domain.ApprovalOptions{
		SubstituteID: in.SubstituteID,
		TeamNote:     in.TeamNote,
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

- Request POST /api/v1/leave-requests/{id}/approve dengan payload substituteId dan teamNote kosong mengembalikan HTTP 422 dengan code INVALID_BRANCH
- Request POST /api/v1/leave-requests/{id}/approve dengan substituteId sama dengan employeeId pemohon mengembalikan HTTP 422 dengan code INVALID_SUBSTITUTE
- Request POST /api/v1/leave-requests/{id}/approve dengan substituteId atau teamNote valid mengembalikan HTTP 200 dan data request terbaru

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui API client frontend approveLeaveRequest untuk menerima payload pilihan cabang

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Menambahkan interface ApproveLeaveRequestInput yang memuat field opsional `substituteId?: string` dan `teamNote?: string`. Memperbarui signature `approveLeaveRequest(actorId: string, id: string, input: ApproveLeaveRequestInput)` agar mengirimkan JSON payload ke endpoint `/leave-requests/${id}/approve`.

**Alasan:** Sesuai perubahan endpoint backend agar frontend dapat mengirimkan pengganti tugas yang ditunjuk dan/atau catatan tim yang dibuat oleh atasan.

```ts
export interface ApproveLeaveRequestInput {
  substituteId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch with inclusive options (recorded by LV-003) */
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

- approveLeaveRequest mengirimkan HTTP POST dengan body JSON berisikan substituteId dan/atau teamNote ke endpoint /api/v1/leave-requests/{id}/approve
- Respon berupa Promise<LeaveRequest> mengembalikan objek LeaveRequest yang sudah diperbarui

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui form peninjauan cuti dengan kontrol cabang persetujuan inclusive (pengganti & catatan tim)

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S6, S7

Menerima daftar employees di LeaveReviewPanelProps dan menyalurkannya ke ReviewItem. Pada ReviewItem, hapus tombol aksi persetujuan langsung tanpa cabang. Tambahkan state untuk kontrol cabang inclusive: tunjuk pengganti tugas (checkbox dan dropdown daftar karyawan selain pemohon) dan/atau tulis catatan tim (checkbox dan textarea). Validasi bahwa saat menyetujui, atasan harus memilih minimal salah satu cabang. Meneruskan substituteId dan teamNote ke approveLeaveRequest.

**Alasan:** Sesuai alur BPMN baru dan checklist C2, C3, C4, C5, C6 (ui.outcome, ui.decision, ui.choice, ui.screen), saat menyetujui permintaan cuti (DecisionApprove), proses memasuki inclusive choice XOR-OR stack di mana atasan wajib menunjuk pengganti tugas (bukan pemohon), menulis catatan tim, atau keduanya sebelum persetujuan disimpan.

```tsx
export interface LeaveReviewPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees?: Employee[];
  onDecided: (request: LeaveRequest) => void;
}

// Di dalam ReviewItem:
const [enableSub, setEnableSub] = useState(false);
const [substituteId, setSubstituteId] = useState("");
const [enableTeamNote, setEnableTeamNote] = useState(false);
const [teamNote, setTeamNote] = useState("");

const eligibleEmployees = (employees || []).filter((e) => e.id !== request.employeeId);

async function handleApprove() {
  setError(null);
  if (!enableSub && !enableTeamNote) {
    setError("Pilih setidaknya penunjukan pengganti tugas atau catatan untuk tim.");
    return;
  }
  if (enableSub && !substituteId) {
    setError("Pilih karyawan pengganti tugas.");
    return;
  }
  if (enableTeamNote && teamNote.trim() === "") {
    setError("Tuliskan catatan untuk tim.");
    return;
  }
  setBusy(true);
  try {
    const decided = await approveLeaveRequest(actorId, request.id, {
      substituteId: enableSub ? substituteId : undefined,
      teamNote: enableTeamNote ? teamNote.trim() : undefined,
    });
    onDecided(decided);
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
  } finally {
    setBusy(false);
  }
}
```

**Kriteria penerimaan:**

- Dropdown pengganti tugas tidak menampilkan pemohon cuti.
- Menyetujui tanpa memilih pengganti atau catatan tim menampilkan pesan validasi error dan tidak memanggil API.
- Memilih pengganti dan/atau catatan tim memanggil approveLeaveRequest dengan payload yang sesuai.
- Penolakan tetap memerlukan catatan penolakan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S9. Teruskan daftar karyawan ke komponen LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Mengubah pemanggilan LeaveReviewPanel di frontend/features/leave/leave-workspace.tsx untuk meneruskan prop employees={employees} sehingga ReviewItem dapat menampilkan daftar rekan kerja pengganti tugas.

**Alasan:** ReviewItem memerlukan daftar karyawan yang tersedia untuk mengisi dropdown penunjukan pengganti tugas (bukan pemohon).

```tsx
<LeaveReviewPanel
  actorId={actorId}
  requests={requests}
  employees={employees}
  onDecided={reload}
/>
```

**Kriteria penerimaan:**

- LeaveReviewPanel menerima prop employees dari state LeaveWorkspace.
- Pilihan pengganti tugas pada panel review dapat menampilkan nama-nama karyawan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Tampilkan informasi pengganti tugas dan catatan tim pada daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Memperbarui tabel LeaveList untuk menampilkan kolom atau rincian tambahan ketika permintaan cuti disetujui, mencakup nama/ID pengganti tugas yang ditunjuk (jika ada) dan catatan untuk tim (jika ada).

**Alasan:** Sesuai checklist ui.status_label pada C5 dan C6 serta tugas BPMN 'Lihat keputusan cuti', pemohon dan anggota tim perlu melihat informasi pengganti tugas dan catatan tim yang diberikan oleh atasan saat permintaan disetujui.

```tsx
<td>
  <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
    {STATUS_LABEL[r.status]}
  </span>
  {r.substituteId && (
    <span className="leave-substitute-badge">
      Pengganti: {r.substituteName || r.substituteId}
    </span>
  )}
</td>
<td className="leave-muted">
  {r.reviewNote || "—"}
  {r.teamNote && (
    <div className="leave-team-note">
      <strong>Catatan tim:</strong> {r.teamNote}
    </div>
  )}
</td>
```

**Kriteria penerimaan:**

- Daftar cuti menampilkan informasi pengganti tugas jika substituteId tersedia pada permintaan cuti.
- Daftar cuti menampilkan teamNote jika diisi oleh atasan.
- Baris cuti yang tidak memiliki pengganti/catatan tim tetap ditampilkan dengan benar tanpa error rendering.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Tambahkan gaya styling untuk form percabangan persetujuan cuti

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10

Menambahkan kelas styling CSS di frontend/features/leave/leave.css untuk kontainer opsi persetujuan (.leave-review__branches), input pilihan pengganti (.leave-review__substitute), catatan tim (.leave-review__team-note), dan badge informasi pengganti/catatan pada tabel daftar cuti.

**Alasan:** Sesuai keputusan style.screen pada C5 dan C6, form ulasan pada antarmuka peninjauan memerlukan penyesuaian gaya visual untuk pilihan pengganti tugas dan catatan tim agar selaras dengan desain token di globals.css dan struktur leave.css.

```css
.leave-review__branches {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  padding: 12px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-review__branch-option {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.leave-review__checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 500;
  cursor: pointer;
}

.leave-substitute-badge {
  display: block;
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
  margin-top: 2px;
}
```

**Kriteria penerimaan:**

- Kelas .leave-review__branches, .leave-review__branch-option, dan .leave-substitute-badge didefinisikan di frontend/features/leave/leave.css.
- Komponen form persetujuan dan baris daftar tabel menggunakan token CSS yang konsisten dengan globals.css.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Uji aturan kombinasi cabang persetujuan inclusive dan batasan pengganti pada domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Menambahkan dan memperbarui pengujian unit untuk fungsi Decide di leave_request_test.go untuk menguji skenario XOR-OR stack: (1) hanya substituteID diisi, (2) hanya teamNote diisi, (3) keduanya diisi, (4) tidak ada yang diisi menghasilkan ErrInvalidApprovalBranch, dan (5) substituteID sama dengan employee pemohon menghasilkan ErrSubstituteIsRequester. Memperbarui panggilan Decide yang ada agar menggunakan parameter baru opts domain.ApprovalOptions.

**Alasan:** Sesuai dengan perubahan C2 dan C4, ketika atasan menyetujui, harus memilih cabang inclusive (pengganti, catatan tim, atau keduanya). Domain memvalidasi bahwa minimal satu dipilih dan pengganti bukan pemohon.

```go
func TestDecideCombinations(t *testing.T) {
	req := LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: StatusSubmitted}
	sub := "e-dimas"
	sameSub := "e-rina"
	cases := []struct {
		name string
		opts ApprovalOptions
		want error
	}{
		{"only substitute", ApprovalOptions{SubstituteID: &sub}, nil},
		{"only team note", ApprovalOptions{TeamNote: "Tolong backup"}, nil},
		{"both branches", ApprovalOptions{SubstituteID: &sub, TeamNote: "Catatan"}, nil},
		{"neither branch", ApprovalOptions{}, ErrInvalidApprovalBranch},
		{"substitute is requester", ApprovalOptions{SubstituteID: &sameSub}, ErrSubstituteIsRequester},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			got, err := Decide(req, budi, DecisionApprove, "", c.opts, now)
			if !errors.Is(err, c.want) {
				t.Fatalf("want %v, got %v", c.want, err)
			}
			if c.want == nil && got.Status != StatusApproved {
				t.Fatalf("expected status APPROVED, got %v", got.Status)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- TestDecideCombinations memverifikasi persetujuan berhasil saat substituteID diisi dengan karyawan lain
- TestDecideCombinations memverifikasi persetujuan berhasil saat teamNote terisi
- TestDecideCombinations memverifikasi persetujuan berhasil saat substituteID dan teamNote terisi
- TestDecideCombinations memverifikasi pengembalian ErrInvalidApprovalBranch jika kedua opsi kosong
- TestDecideCombinations memverifikasi pengembalian ErrSubstituteIsRequester jika substituteID sama dengan EmployeeID pemohon

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S13. Uji usecase Review dengan ApprovalOptions dan verifikasi penyimpanan riwayat trace

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Memperbarui pengujian TestReviewRecordsTheBranchTask di service_test.go agar memanggil svc.Review dengan parameter opts domain.ApprovalOptions. Menguji skenario persetujuan dengan kombinasi opsi (substitute saja, teamNote saja, dan keduanya) yang berhasil mencatat status StatusApproved dan event trace TraceApprove (LV-003). Menambahkan pengujian bahwa penunjukan pengganti yang tidak valid (karyawan tidak ditemukan di store) mengembalikan error.

**Alasan:** Signature method Review pada Service diperbarui menerima domain.ApprovalOptions dan memverifikasi keberadaan pengganti ke store.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	sub := "e-dimas"
	for _, c := range []struct {
		name     string
		decision domain.Decision
		note     string
		opts     domain.ApprovalOptions
		status   domain.Status
		trace    string
	}{
		{"approve with substitute", domain.DecisionApprove, "", domain.ApprovalOptions{SubstituteID: &sub}, domain.StatusApproved, domain.TraceApprove},
		{"approve with team note", domain.DecisionApprove, "", domain.ApprovalOptions{TeamNote: "Handle clients"}, domain.StatusApproved, domain.TraceApprove},
		{"approve with both", domain.DecisionApprove, "", domain.ApprovalOptions{SubstituteID: &sub, TeamNote: "Handle clients"}, domain.StatusApproved, domain.TraceApprove},
		{"reject with note", domain.DecisionReject, "Tim sedang kurang orang", domain.ApprovalOptions{}, domain.StatusRejected, domain.TraceReject},
	} {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)

			got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note, c.opts)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != c.status || store.Log[1].Trace != c.trace {
				t.Fatalf("got %s with events %+v", got.Status, store.Log)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian TestReviewRecordsTheBranchTask lulus untuk kombinasi penunjukan pengganti dan catatan tim
- Pencatatan trace LV-003 dipastikan terjadi pada store.Log setelah persetujuan dengan opsi cabang
- Penolakan tetap mencatat trace LV-004 dengan catatan penolakan

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S14. Perbarui integrasi database test untuk menyimpan substitute_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store_test.go` · `TestCreateDecideAndTrace` · disimpulkan · 95%

Bergantung pada: S11

Memperbarui pengujian integrasi database TestCreateDecideAndTrace di store_test.go agar saat melakukan domain.Decide untuk persetujuan, menyertakan domain.ApprovalOptions (substitute_id menunjuk ke e-dimas dan team_note terisi). Memverifikasi bahwa data tersimpan dengan benar di tabel leave_requests dan event log LV-003 tercatat.

**Alasan:** Migrasi database 000003_add_review_branches menambahkan constraint dan kolom substitute_id serta team_note yang diisi saat status APPROVED.

```go
sub := "e-dimas"
opts := domain.ApprovalOptions{
	SubstituteID: &sub,
	TeamNote:     "Backup operasional",
}
approved, err := domain.Decide(loaded, budi, domain.DecisionApprove, "", opts, now.Add(time.Hour))
if err != nil {
	t.Fatalf("decide: %v", err)
}
if err := store.SaveDecision(ctx, approved, domain.TraceApprove); err != nil {
	t.Fatalf("approve: %v", err)
}

reqAfter, _ := store.Request(ctx, created.ID)
if reqAfter.SubstituteID == nil || *reqAfter.SubstituteID != "e-dimas" || reqAfter.TeamNote != "Backup operasional" {
	t.Fatalf("unexpected saved options: %+v", reqAfter)
}
```

**Kriteria penerimaan:**

- Persetujuan tersimpan ke PostgreSQL tanpa melanggar check constraint check_approval_branch dan check_substitute_not_requester
- Nilai substitute_id dan team_note terverifikasi terbaca kembali melalui store.Request
- Event trace LV-003 tetap tercatat di leave_events

**Bukti:**

- `backend/internal/leave/adapter/postgres/store_test.go:1-80` (exemplar)

#### S15. Perbarui handler test untuk endpoint POST /approve dengan payload cabang dan uji pemetaan error cabang

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Memperbarui TestSubmitThenApprove, TestDecidingTwiceIsAConflict, dan TestErrorsMapToStatusAndCode di handler_test.go. Payload pada pemanggilan POST /approve diubah dari body kosong `{}` menjadi JSON yang menyertakan substitueId atau teamNote (misal `{"substituteId":"e-dimas"}` atau `{"teamNote":"Handle klien"}`). Menambahkan kasus uji pada TestErrorsMapToStatusAndCode untuk memastikan HTTP 422 INVALID_BRANCH dikembalikan jika tidak ada cabang yang dipilih (`{}`), dan HTTP 422 INVALID_SUBSTITUTE jika pengganti adalah pemohon (`{"substituteId":"e-rina"}`).

**Alasan:** Handler review sekarang mendecode substituteId dan teamNote serta memvalidasi aturan XOR-OR stack, sehingga request approve tanpa opsi cabang ditolak dengan HTTP 422.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	approveBody := `{"substituteId":"e-dimas","teamNote":"Handle rapat"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approveBody)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}

// Pada TestErrorsMapToStatusAndCode:
// {"missing branch options", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{}`, http.StatusUnprocessableEntity, "INVALID_BRANCH"},
// {"substitute is requester", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{"substituteId":"e-rina"}`, http.StatusUnprocessableEntity, "INVALID_SUBSTITUTE"},
```

**Kriteria penerimaan:**

- TestSubmitThenApprove berhasil menjalankan alur persetujuan dengan payload substituteId dan teamNote
- TestDecidingTwiceIsAConflict mengirim payload persetujuan yang valid sebelum menguji konflik penolakan
- TestErrorsMapToStatusAndCode memverifikasi body `{}` menghasilkan HTTP 422 INVALID_BRANCH
- TestErrorsMapToStatusAndCode memverifikasi pemohon sebagai pengganti menghasilkan HTTP 422 INVALID_SUBSTITUTE

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S16. Perbarui unit test LeaveReviewPanel untuk kontrol cabang persetujuan inclusive

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Memperbarui leave-review-panel.test.tsx: Hapus pengujian 'approves without a note' yang mengklik Setujui tanpa opsi. Tambahkan data mock employees (Rina e-rina, Dimas e-dimas) dan teruskan ke komponen LeaveReviewPanel. Tambahkan skenario test: (1) validasi error di layar ketika atasan menekan 'Setujui' tanpa mencentang pengganti atau catatan tim, (2) menyetujui dengan memilih pengganti tugas (memastikan pemohon e-rina tidak muncul di dropdown pengganti, memilih e-dimas, dan memverifikasi panggilan approveLeaveRequest dengan { substituteId: 'e-dimas' }), (3) menyetujui dengan mengisi catatan tim (memverifikasi panggilan dengan { teamNote: '...' }), dan (4) menyetujui dengan kedua opsi dipilih.

**Alasan:** Sesuai alur baru, atasan tidak bisa menyetujui secara langsung tanpa menentukan minimal salah satu cabang (tunjuk pengganti tugas atau tulis catatan tim).

```tsx
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

it("validates at least one branch is selected on approve", async () => {
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={vi.fn()} />);
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih setidaknya penunjukan pengganti tugas atau catatan untuk tim.");
});

it("approves with substitute and team note", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={onDecided} />);

  await userEvent.click(screen.getByLabelText(/Tunjuk pengganti tugas/i));
  await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
  await userEvent.click(screen.getByLabelText(/Tulis catatan untuk tim/i));
  await userEvent.type(screen.getByPlaceholderText(/Catatan untuk tim/i), "Handle klien selama cuti");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
    substituteId: "e-dimas",
    teamNote: "Handle klien selama cuti",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Pengujian memverifikasi pesan kesalahan muncul jika klik Setujui dilakukan tanpa memilih cabang
- Dropdown pengganti tugas tidak menyertakan pemohon cuti (e-rina)
- approveLeaveRequest dipanggil dengan payload substituteId dan/atau teamNote yang sesuai pilihan user
- onDecided dipanggil setelah persetujuan berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S2, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: tidak berlaku (Opsi UI untuk memilih keputusan 'Setujui' sudah tersedia pada LeaveReviewPanel (E1, E15); perubahan C1 hanya mengalihkan tujuan percabangan backend/proses dari keputusan tersebut ke stack XOR-OR.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S12, S13)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S2, S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S12, S13)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: ditangani (S8)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: ditangani (S6)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: ditangani (S4)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Penghapusan cabang alur ini tidak memerlukan migrasi data historis yang sudah berstatus APPROVED karena status outcome akhir tetap ada.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: ditangani (S13, S15, S16)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.record_chosen`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.sync_chosen`: ditangani (S1, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.after_block`: ditangani (S4, S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.choice`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.combinations`: ditangani (S12, S16)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.ui`: ditangani (S16)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.existing`: ditangani (S15)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-021` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S13, S14, S15, S16)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S16)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-022` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S13, S14, S15, S16)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S16)

## Asumsi

- Keputusan 'setujui' pada LV-002 tetap dipicu oleh aksi persetujuan manajer yang sudah ada, namun status akhir permintaan akan menunggu penyelesaian cabang inklusif (pengganti dan/atau catatan tim) sebelum beralih ke APPROVED.
- Karena atasan yang sama langsung menunjuk pengganti dan/atau menulis catatan tim pada saat persetujuan, input kedua cabang user task tersebut dapat dikumpulkan pada aksi persetujuan yang sama atau divalidasi langsung dalam satu permintaan keputusan.
- Persetujuan cuti sekarang mengharuskan atasan melalui cabang XOR-OR stack (menunjuk pengganti, menulis catatan tim, atau keduanya) sebelum mencapai tahap pencatatan persetujuan.
- Opsi pemilihan cabang inklusif (ada_pengganti dan ada_catatan_tim) dikirimkan pada saat atasan menekan aksi setujui di tahap peninjauan permintaan cuti.
- Daftar karyawan yang dapat dipilih sebagai pengganti diambil dari endpoint data master karyawan yang telah tersedia di sistem.
- Penunjukan pengganti dilakukan bersamaan saat atasan memilih cabang 'Disetujui' dengan opsi penunjukan pengganti tugas.
- Pengisian catatan tim dilakukan oleh atasan dalam form peninjauan yang sama saat memutuskan untuk menyetujui cuti.
- Bila atasan tidak menunjuk pengganti, maka atasan wajib mengisi catatan tim sesuai ketentuan 'paling tidak salah satu'.

## Risiko

- Apakah tugas 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim' dapat dikerjakan secara asinkron atau harus langsung diselesaikan bersamaan dalam satu form persetujuan Atasan?
- Apakah penunjukan pengganti tugas (substitute) memerlukan konfirmasi/persetujuan dari karyawan yang ditunjuk sebelum cuti resmi aktif, ataukah penunjukan dari atasan langsung berlaku final?
- Apakah nama karyawan pengganti (substituteName) perlu di-join oleh backend pada response API list permintaan cuti, atau frontend cukup memetakan dari daftar employees yang dimuat di workspace?
- Jika test integrasi database postgres (store_test.go) dijalankan pada lingkungan tanpa migrasi 000003_add_review_branches.up.sql, pengujian akan gagal karena kolom substitute_id belum tersedia.
- Bagaimana jika seluruh karyawan lain dalam tim sedang cuti atau tidak tersedia sebagai pengganti tugas? Apakah proses bisnis memperbolehkan atasan hanya memilih cabang catatan tim (tanpa penunjukan pengganti)? (Saat ini diizinkan karena aturan XOR-OR menetapkan 'paling tidak salah satu').
- Perubahan payload pada endpoint /approve memerlukan rilis frontend dan backend yang terkoordinasi agar klien tidak mengirim payload kosong yang kini memicu 422 INVALID_BRANCH.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestDecideCombinations`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- item: a test step cannot address this checklist item (`test.existing`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 130639 tokens · 130 s
