# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:24 UTC

## Ringkasan

Rencana ini menambahkan alur percabangan inklusif (XOR-OR stack) pada persetujuan cuti, di mana atasan yang menyetujui wajib menunjuk pengganti tugas, menulis catatan tim, atau keduanya. Perubahan mencakup migrasi database untuk menyimpan pengganti dan catatan tim, modifikasi domain logic beserta validasinya, pembaruan API handler, antarmuka peninjauan cuti (UI), dan pengujian otomatis di seluruh layer.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tunjuk pengganti tugas", "Tulis catatan untuk tim"). · τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah ada batas karakter minimum atau maksimum untuk catatan tim yang ditulis oleh atasan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4 | - | S11, S12 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S11, S13, S14 |
| Tinjau permintaan cuti · `REMOVE_BRANCH` | - | S4 | - | S12 |
| Tunjuk pengganti tugas · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S11, S12, S13, S14 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10 | S11, S12, S13, S14 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10 | S12, S14 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk cabang persetujuan inklusif, penunjukan pengganti, dan catatan tim

**CREATE** `backend/migrations/000003_leave_request_approval_branches.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menambahkan kolom replacement_id, team_note, has_replacement, dan has_team_note ke tabel leave_requests. Menambahkan foreign key untuk replacement_id ke employees(id) beserta batasan CHECK bahwa replacement_id tidak boleh sama dengan employee_id. Mengubah batasan CHECK status untuk mendukung status transisi stack inklusif jika diperlukan, serta validasi bahwa setidaknya salah satu cabang dipilih jika disetujui.

**Alasan:** Sesuai perubahan C4, C5, dan C6 serta keputusan analis, data penunjukan pengganti (replacement_id) dan catatan tim (team_note) serta pemilihan cabang inklusif harus disimpan di basis data relasional.

```sql
ALTER TABLE leave_requests
    ADD COLUMN replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN has_replacement BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN has_team_note BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_check_replacement
    CHECK (replacement_id IS NULL OR replacement_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_request_approval_branches.up.sql dapat dijalankan tanpa galat pada PostgreSQL.
- Kolom replacement_id mereferensikan employees(id) dan menolak nilai yang sama dengan employee_id.
- Kolom team_note, has_replacement, dan has_team_note tersedia pada skema tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Buat migrasi rollback untuk cabang persetujuan inklusif

**CREATE** `backend/migrations/000003_leave_request_approval_branches.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menghapus batasan check dan kolom-kolom baru (replacement_id, team_note, has_replacement, has_team_note) dari tabel leave_requests pada skrip rollback migrasi 000003.

**Alasan:** Setiap file migrasi .up.sql wajib disertai dengan file .down.sql yang simetris agar proses rollback skema dapat dieksekusi dengan bersih.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_check_replacement,
    DROP COLUMN IF EXISTS replacement_id,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS has_replacement,
    DROP COLUMN IF EXISTS has_team_note;
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_request_approval_branches.down.sql berhasil mengeksekusi rollback dan mengembalikan skema leave_requests seperti semula.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui SaveDecision dan query scan untuk mendukung replacement_id, team_note, dan branch flags

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Perbarui fungsi scan dan query selectRequest pada store.go agar membaca replacement_id, team_note, has_replacement, dan has_team_note. Perbarui Store.SaveDecision untuk mengupdate kolom-kolom baru tersebut dalam satu transaksi atomik bersamaan dengan pencatatan event audit.

**Alasan:** Saat atasan menyetujui permintaan cuti dengan memilih pengganti dan/atau catatan tim, nilai-nilai ini harus disimpan ke tabel leave_requests dan dicatat ke leave_events sesuai alur C4, C5, dan C6.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    replacement_id = $6, team_note = $7, has_replacement = $8, has_team_note = $9
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.ReplacementID, req.TeamNote, req.HasReplacement, req.HasTeamNote)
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

- Fungsi SaveDecision menyimpan replacement_id, team_note, has_replacement, dan has_team_note ke tabel leave_requests.
- Jika status bukan 'SUBMITTED' saat update dijalankan, fungsi mengembalikan domain.ErrConflict.
- Event audit baru tercatat pada tabel leave_events saat keputusan disimpan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui model domain LeaveRequest dan fungsi Decide untuk percabangan persetujuan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan konstanta Trace baru jika diperlukan (TraceAssignReplacement = 'LV-021', TraceTeamNote = 'LV-022'), error baru ErrBranchRequired dan ErrInvalidReplacement. Perbarui struct LeaveRequest dengan field ReplacementID (*string), TeamNote (string), HasReplacement (bool), dan HasTeamNote (bool). Perbarui fungsi domain Decide agar menerima parameter opsi percabangan (hasReplacement bool, replacementID *string, hasTeamNote bool, teamNote string). Pada cabang DecisionApprove: validasi bahwa minimal satu cabang dipilih (hasReplacement || hasTeamNote); jika hasReplacement bernilai true, pastikan replacementID tidak nil/kosong dan tidak sama dengan req.EmployeeID; jika hasTeamNote bernilai true, pastikan teamNote tidak kosong; set field replacement dan team note pada model sebelum mengubah status menjadi StatusApproved.

**Alasan:** Sesuai dengan perubahan C1, C2, C3, C4, C5, dan C6, cabang langsung approve dihapus dan digantikan oleh XOR-OR stack di mana atasan wajib memilih menunjuk pengganti tugas, menulis catatan tim, atau keduanya saat menyetujui pengajuan cuti.

```go
var (
	ErrBranchRequired     = errors.New("at least one approval branch is required")
	ErrInvalidReplacement = errors.New("replacement cannot be the applicant")
)

type ApprovalOptions struct {
	HasReplacement bool
	ReplacementID  *string
	HasTeamNote    bool
	TeamNote       string
}

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, opts ApprovalOptions, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == reviewer.ID { return LeaveRequest{}, ErrSelfReview }
	if req.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	next := req
	switch decision {
	case DecisionApprove:
		if !opts.HasReplacement && !opts.HasTeamNote {
			return LeaveRequest{}, ErrBranchRequired
		}
		if opts.HasReplacement {
			if opts.ReplacementID == nil || *opts.ReplacementID == "" || *opts.ReplacementID == req.EmployeeID {
				return LeaveRequest{}, ErrInvalidReplacement
			}
			next.HasReplacement = true
			next.ReplacementID = opts.ReplacementID
		}
		if opts.HasTeamNote {
			next.HasTeamNote = true
			next.TeamNote = strings.TrimSpace(opts.TeamNote)
		}
		next.Status = StatusApproved
	case DecisionReject:
		if strings.TrimSpace(note) == "" { return LeaveRequest{}, ErrNoteRequired }
		next.Status = StatusRejected
	default:
		return LeaveRequest{}, ErrUnknownDecision
	}
	decided := now
	next.ReviewerID = reviewer.ID
	next.ReviewNote = strings.TrimSpace(note)
	next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- Fungsi Decide menolak persetujuan jika HasReplacement dan HasTeamNote keduanya false dengan ErrBranchRequired
- Fungsi Decide menolak jika HasReplacement bernilai true tetapi ReplacementID nil, kosong, atau bernilai sama dengan req.EmployeeID dengan ErrInvalidReplacement
- Fungsi Decide berhasil mengembalikan LeaveRequest berstatus StatusApproved dengan nilai replacement dan team note yang terpasang

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui Service.Review untuk menerima opsi percabangan approval

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui signature method Review pada struct Service untuk menerima ApprovalOptions (atau ReviewOptions yang membawa note, hasReplacement, replacementId, hasTeamNote, teamNote). Teruskan opsi-opsi tersebut ke pemanggilan domain.Decide. Simpan hasil keputusan menggunakan s.Store.SaveDecision seperti sebelumnya.

**Alasan:** Service bertindak sebagai application layer use case yang menghubungkan adapter HTTP ke domain layer dan persistence layer, memproses pemilihan cabang tugas pengganti dan catatan tim.

```go
type ReviewInput struct {
	Decision       domain.Decision
	Note           string
	HasReplacement bool
	ReplacementID  *string
	HasTeamNote    bool
	TeamNote       string
}

func (s Service) Review(ctx context.Context, actorID, requestID string, in ReviewInput) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	opts := domain.ApprovalOptions{
		HasReplacement: in.HasReplacement,
		ReplacementID:  in.ReplacementID,
		HasTeamNote:    in.HasTeamNote,
		TeamNote:       in.TeamNote,
	}
	decided, err := domain.Decide(req, reviewer, in.Decision, in.Note, opts, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, decided, in.Decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Method Service.Review berhasil memanggil domain.Decide dengan parameter ReviewInput/ApprovalOptions yang diberikan
- Penyimpanan perubahan ke Store.SaveDecision membawa data replacement dan catatan tim
- Error domain dari Decide diteruskan ke pemanggil tanpa diabaikan

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui reviewInput, handler approve/review, dan mapping error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `approve` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Perbarui struct reviewInput pada adapter HTTP agar mendecode replacementId (*string), hasReplacement (*bool), hasTeamNote (*bool), dan teamNote (string). Pada handler approve, set hasReplacement dan hasTeamNote berdasarkan input boolean atau inferensi keberadaan replacementId dan non-empty teamNote jika flag eksplisit tidak disediakan. Tambahkan pemetaan domain.ErrBranchRequired ke HTTP 422 (UNPROCESSABLE_ENTITY / BRANCH_REQUIRED) dan domain.ErrInvalidReplacement ke HTTP 422 (UNPROCESSABLE_ENTITY / INVALID_REPLACEMENT) pada tabel failures di fail().

**Alasan:** Handler HTTP perlu memvalidasi dan menerima payload penunjukan pengganti serta catatan tim dari atasan, meneruskannya ke use case, dan memetakan error domain terkait cabang tugas ke response JSON standar.

```go
type reviewInput struct {
	Note           string  `json:"note"`
	HasReplacement *bool   `json:"hasReplacement"`
	ReplacementID  *string `json:"replacementId"`
	HasTeamNote    *bool   `json:"hasTeamNote"`
	TeamNote       string  `json:"teamNote"`
}

// Pada failure mapping:
// {domain.ErrBranchRequired, http.StatusUnprocessableEntity, problem{"BRANCH_REQUIRED", "Pilih minimal satu cabang persetujuan."}},
// {domain.ErrInvalidReplacement, http.StatusUnprocessableEntity, problem{"INVALID_REPLACEMENT", "Pengganti tidak valid."}},

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) { return }
	hasRep := (in.HasReplacement != nil && *in.HasReplacement) || (in.ReplacementID != nil && *in.ReplacementID != "")
	hasNote := (in.HasTeamNote != nil && *in.HasTeamNote) || strings.TrimSpace(in.TeamNote) != ""
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), application.ReviewInput{
		Decision:       decision,
		Note:           in.Note,
		HasReplacement: hasRep,
		ReplacementID:  in.ReplacementID,
		HasTeamNote:    hasNote,
		TeamNote:       in.TeamNote,
	})
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/approve menerima payload JSON dengan field replacementId dan teamNote
- Request approve tanpa salah satu dari penunjukan pengganti atau catatan tim mengembalikan HTTP 422 dengan kode BRANCH_REQUIRED
- Request approve dengan replacementId yang sama dengan employee pemohon mengembalikan HTTP 422 dengan kode INVALID_REPLACEMENT

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui type LeaveRequest dan client method approveLeaveRequest di frontend/lib/api.ts

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Perbarui tipe LeaveRequest dengan menambahkan field replacementId?: string | null, teamNote?: string, hasReplacement?: boolean, dan hasTeamNote?: boolean. Definisikan tipe ApproveLeaveRequestInput { replacementId?: string; teamNote?: string; hasReplacement?: boolean; hasTeamNote?: boolean }. Perbarui fungsi approveLeaveRequest(actorId: string, id: string, input?: ApproveLeaveRequestInput) agar mengirimkan body JSON input ke endpoint POST /leave-requests/{id}/approve.

**Alasan:** Memungkinkan layar persetujuan cuti mengirimkan pilihan pengganti tugas dan catatan untuk tim ke API backend.

```tsx
export interface ApproveLeaveRequestInput {
  replacementId?: string;
  teamNote?: string;
  hasReplacement?: boolean;
  hasTeamNote?: boolean;
}

/** LV-002 Tinjau permintaan cuti, approve branch dengan tugas pengganti dan/atau catatan tim */
export function approveLeaveRequest(
  actorId: string,
  id: string,
  input: ApproveLeaveRequestInput = {}
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi approveLeaveRequest menerima objek ApproveLeaveRequestInput opsional dan mengirimkannya sebagai payload JSON
- Model tipe LeaveRequest di TypeScript mencakup field pengganti dan catatan tim

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Tambah kontrol penunjukan pengganti tugas dan catatan tim pada form peninjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S6, S7

Perbarui komponen ReviewItem pada frontend/features/leave/leave-review-panel.tsx untuk menambahkan antarmuka pemilihan cabang persetujuan inklusif (stack XOR-OR): atasan dapat memilih checkbox pengganti (hasReplacement) beserta pilihan karyawan pengganti (replacementId) dan/atau checkbox catatan tim (hasTeamNote) beserta input teks catatan tim (teamNote). Komponen memvalidasi di sisi klien bahwa minimal salah satu cabang harus dipilih sebelum menyetujui, pengganti tugas tidak boleh sama dengan pemohon cuti (request.employeeId) dan tidak boleh kosong jika dicentang, serta catatan tim tidak boleh kosong jika dicentang. Nilai-nilai ini dikirimkan ke approveLeaveRequest.

**Alasan:** Sesuai perubahan C2, C4, C5, dan C6 pada BPMN, saat menyetujui permintaan cuti, atasan harus menunjuk pengganti tugas, menulis catatan untuk tim, atau keduanya (minimal salah satu), dengan aturan pengganti adalah karyawan lain bukan pemohon.

```tsx
const [hasReplacement, setHasReplacement] = useState(false);
const [replacementId, setReplacementId] = useState("");
const [hasTeamNote, setHasTeamNote] = useState(false);
const [teamNote, setTeamNote] = useState("");

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (decision === "approve") {
    if (!hasReplacement && !hasTeamNote) {
      setError("Pilih minimal satu: tunjuk pengganti atau tulis catatan tim.");
      return;
    }
    if (hasReplacement && (!replacementId || replacementId === request.employeeId)) {
      setError("Pilih karyawan pengganti yang bukan pemohon.");
      return;
    }
    if (hasTeamNote && teamNote.trim() === "") {
      setError("Tuliskan catatan untuk tim.");
      return;
    }
  }
  setBusy(true);
  try {
    const decided = decision === "approve"
      ? await approveLeaveRequest(actorId, request.id, {
          hasReplacement,
          replacementId: hasReplacement ? replacementId : undefined,
          hasTeamNote,
          teamNote: hasTeamNote ? teamNote.trim() : undefined,
        })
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

- Form review cuti menampilkan checkbox untuk menunjuk pengganti tugas dan checkbox untuk menulis catatan tim
- Menampilkan pesan error jika atasan menekan 'Setujui' tanpa memilih minimal satu cabang
- Menolak pemilihan jika pengganti tugas sama dengan pemohon cuti atau belum dipilih ketika dicentang
- Memanggil approveLeaveRequest dengan payload cabang yang dipilih ketika disetujui

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S9. Tampilkan pengganti tugas dan catatan tim pada daftar permohonan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui LeaveList pada frontend/features/leave/leave-list.tsx untuk menampilkan data pengganti tugas (replacementName / replacementId) dan catatan tim (teamNote) pada tabel riwayat dan daftar permohonan cuti pemohon maupun manajer.

**Alasan:** Sesuai C5 dan C6 (ui.status_label), pengguna perlu melihat pengganti tugas yang ditunjuk dan catatan untuk tim pada daftar permintaan cuti yang telah diputuskan/disetujui.

```tsx
<table className="leave-table">
  <thead>
    <tr>
      {showEmployee && <th scope="col">Karyawan</th>}
      <th scope="col">Tanggal</th>
      <th scope="col">Hari</th>
      <th scope="col">Status</th>
      <th scope="col">Pengganti</th>
      <th scope="col">Catatan</th>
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
        <td>{r.replacementName || (r.replacementId ? `ID: ${r.replacementId}` : "—")}</td>
        <td className="leave-muted">
          {r.teamNote ? <div><strong>Tim:</strong> {r.teamNote}</div> : null}
          {r.reviewNote ? <div><strong>Review:</strong> {r.reviewNote}</div> : null}
          {!r.teamNote && !r.reviewNote ? "—" : null}
        </td>
      </tr>
    ))}
  </tbody>
</table>
```

**Kriteria penerimaan:**

- Kolom pengganti menampilkan ID atau nama pengganti tugas bila ada, atau tanda hubung jika tidak ada
- Kolom catatan menampilkan catatan tim (teamNote) dan catatan review bila tersedia
- Menampilkan data dengan benar untuk status APPROVED

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S10. Tambahkan gaya CSS untuk form pemilihan pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Perbarui berkas frontend/features/leave/leave.css dengan menambahkan class-class styling untuk container cabang approval (.leave-review__branches), opsi cabang individual (.leave-review__branch-option), sub-bidang input (.leave-review__subfield), serta penataan textarea catatan tim agar konsisten dengan token desain di globals.css.

**Alasan:** Menjawab checklist style.screen untuk penunjukan pengganti (C5) dan penulisan catatan tim (C6) dengan memanfaatkan variabel desain (--color-line, --color-surface, --radius).

```css
.leave-review__branches {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 8px;
  padding: 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
}

.leave-review__branch-option {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.leave-review__subfield {
  margin-left: 24px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.leave-review__subfield textarea {
  width: 100%;
  resize: vertical;
}
```

**Kriteria penerimaan:**

- Tersedia class .leave-review__branches, .leave-review__branch-option, dan .leave-review__subfield di leave.css
- Styling menggunakan token css yang sudah ada (--color-line, --color-surface, --radius)
- Tampilan form cabang persetujuan terstruktur rapi dan responsif pada panel review

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S11. Perbarui unit test domain Decide untuk kombinasi cabang persetujuan

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S10

Menambahkan pengujian untuk domain.Decide dengan parameter ApprovalOptions: kasus hanya menunjuk pengganti tugas (replacementId valid), hanya menulis catatan tim (teamNote tidak kosong), memilih kedua cabang bersamaan, penolakan saat tidak memilih satupun cabang (ErrBranchRequired), serta penolakan saat replacementId adalah pemohon cuti itu sendiri (ErrInvalidReplacement).

**Alasan:** Sesuai keputusan analis pada C2 dan C4 serta aturan BPMN [R1], saat atasan menyetujui permohonan cuti, wajib memilih minimal salah satu cabang (pengganti atau catatan tim atau keduanya), dan pengganti tidak boleh pemohon cuti.

```go
func TestDecideApprovalBranches(t *testing.T) {
	repID := "e-dimas"
	sameID := rina.ID
	cases := []struct {
		name string
		opts ApprovalOptions
		wantErr error
	}{
		{"only replacement", ApprovalOptions{HasReplacement: true, ReplacementID: &repID}, nil},
		{"only team note", ApprovalOptions{HasTeamNote: true, TeamNote: "Kerjakan sprint"}, nil},
		{"both branches", ApprovalOptions{HasReplacement: true, ReplacementID: &repID, HasTeamNote: true, TeamNote: "Catatan"}, nil},
		{"neither chosen", ApprovalOptions{}, ErrBranchRequired},
		{"replacement is applicant", ApprovalOptions{HasReplacement: true, ReplacementID: &sameID}, ErrInvalidReplacement},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			req, _ := NewRequest(rina, day(17), day(19), "Acara", now)
			got, err := Decide(req, budi, DecisionApprove, "", c.opts, now)
			if !errors.Is(err, c.wantErr) {
				t.Fatalf("want err %v, got %v", c.wantErr, err)
			}
			if c.wantErr == nil && got.Status != StatusApproved {
				t.Fatalf("want status approved, got %v", got.Status)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- domain.Decide berhasil mengembalikan StatusApproved saat hanya HasReplacement aktif dan replacement valid
- domain.Decide berhasil mengembalikan StatusApproved saat hanya HasTeamNote aktif dan team note terisi
- domain.Decide berhasil mengembalikan StatusApproved saat kedua opsi aktif
- domain.Decide mengembalikan ErrBranchRequired saat kedua cabang tidak dipilih
- domain.Decide mengembalikan ErrInvalidReplacement saat ReplacementID sama dengan EmployeeID pemohon

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S12. Perbarui pengujian service Review untuk penggunaan ReviewInput dan opsi cabang

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S10

Perbarui TestReviewRecordsTheBranchTask di backend/internal/leave/application/service_test.go agar memanggil svc.Review menggunakan parameter struct ReviewInput yang baru, mencakup pengujian branch approval dengan penunjukan pengganti tugas dan catatan tim serta verifikasi log event.

**Alasan:** Perubahan tanda tangan metode Service.Review menerima ReviewInput, dan branch DecisionApprove lama yang tanpa opsi dihilangkan sesuai C1, C3, C4, C5, dan C6.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	repID := "e-dimas"
	for _, c := range []struct {
		name   string
		input  ReviewInput
		status domain.Status
		trace  string
	}{
		{
			"approve with replacement",
			ReviewInput{Decision: domain.DecisionApprove, HasReplacement: true, ReplacementID: &repID},
			domain.StatusApproved,
			domain.TraceApprove,
		},
		{
			"approve with team note",
			ReviewInput{Decision: domain.DecisionApprove, HasTeamNote: true, TeamNote: "Handle urgent tasks"},
			domain.StatusApproved,
			domain.TraceApprove,
		},
		{
			"reject with note",
			ReviewInput{Decision: domain.DecisionReject, Note: "Tim sedang kurang orang"},
			domain.StatusRejected,
			domain.TraceReject,
		},
	} {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)
			got, err := svc.Review(context.Background(), "e-budi", created.ID, c.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != c.status || store.Log[1].Trace != c.trace {
				t.Fatalf("got status %s with events %+v", got.Status, store.Log)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian Service.Review memanggil ReviewInput yang valid tanpa error kompilasi
- Persetujuan dengan penunjukan pengganti tugas atau catatan tim tersimpan dengan status Approved dan trace yang sesuai
- Penolakan cuti tetap berjalan dan menghasilkan status Rejected dengan trace LV-004

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S13. Perbarui dan tambahkan pengujian HTTP review untuk cabang approval dan validasi error

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S10

Perbarui TestSubmitThenApprove dan TestDecidingTwiceIsAConflict dengan payload approval yang valid (memiliki replacementId atau teamNote). Tambahkan test case pada TestErrorsMapToStatusAndCode untuk kegagalan cabang (BRANCH_REQUIRED ketika payload approval kosong '{}', dan INVALID_REPLACEMENT saat pengganti adalah pemohon).

**Alasan:** Adapter HTTP sekarang mengharapkan atribut percabangan approval pada POST /api/v1/leave-requests/{id}/approve dan memetakan error domain ErrBranchRequired serta ErrInvalidReplacement ke status HTTP 422.

```go
func TestReviewBranches(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, created := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := created["data"].(map[string]any)["id"].(string)

	// Empty approval payload triggers BRANCH_REQUIRED (422)
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "BRANCH_REQUIRED" {
		t.Fatalf("want 422 BRANCH_REQUIRED, got %d %v", code, body)
	}

	// Replacement is the applicant triggers INVALID_REPLACEMENT (422)
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"replacementId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "INVALID_REPLACEMENT" {
		t.Fatalf("want 422 INVALID_REPLACEMENT, got %d %v", code, body)
	}

	// Valid approval with replacement
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"replacementId":"e-dimas"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("want 200 APPROVED, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST /approve tanpa cabang mengembalikan HTTP 422 dengan code BRANCH_REQUIRED
- POST /approve dengan replacementId pemohon mengembalikan HTTP 422 dengan code INVALID_REPLACEMENT
- POST /approve dengan opsi cabang yang valid mengembalikan HTTP 200 dan status APPROVED
- TestDecidingTwiceIsAConflict dan TestSubmitThenApprove berjalan sukses dengan payload approval baru

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S14. Perbarui unit test komponen LeaveReviewPanel untuk opsi cabang pengganti dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S10

Perbarui pengujian LeaveReviewPanel untuk memverifikasi interaksi form persetujuan: menampilkan error jika tidak ada cabang yang dipilih saat klik 'Setujui', mengirimkan replacementId saat opsi pengganti dipilih, mengirimkan teamNote saat opsi catatan tim diisi, serta mengirimkan keduanya saat keduanya dipilih.

**Alasan:** Komponen LeaveReviewPanel sekarang memiliki kontrol checkbox/input untuk penunjukan pengganti tugas dan catatan tim sesuai diagram stack XOR-OR.

```tsx
it("shows validation error if no approval branch is selected", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest");
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu: tunjuk pengganti atau tulis catatan tim.");
  expect(approve).not.toHaveBeenCalled();
});

it("submits approval with replacement and team note", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.click(screen.getByRole("checkbox", { name: /pengganti/i }));
  await userEvent.selectOptions(screen.getByRole("combobox", { name: /pilih pengganti/i }), "e-dimas");
  await userEvent.click(screen.getByRole("checkbox", { name: /catatan tim/i }));
  await userEvent.type(screen.getByRole("textbox", { name: /catatan untuk tim/i }), "Backup project A");

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
    hasReplacement: true,
    replacementId: "e-dimas",
    hasTeamNote: true,
    teamNote: "Backup project A",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Menampilkan pesan error validasi ketika tombol 'Setujui' diklik tanpa memilih cabang pengganti atau catatan tim
- Memanggil approveLeaveRequest dengan payload yang sesuai saat cabang pengganti dipilih
- Memanggil approveLeaveRequest dengan payload yang sesuai saat cabang catatan tim diisi
- Memanggil approveLeaveRequest dengan kedua cabang saat keduanya dipilih dan memanggil callback onDecided

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: tidak berlaku (Opsi UI untuk menyetujui permintaan sudah ada di panel tinjauan (tombol Setujui). Perubahan C1 hanya mengubah target keluaran alur persetujuan ke blok inclusive split di backend/proses.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: tidak berlaku (Nilai enum keputusan API tetap 'approve' (DecisionApprove) sesuai kontrak endpoint /approve yang sudah ada; tidak ada penambahan nilai keputusan baru pada gateway.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S11, S12)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S11, S13, S14)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Opsi keputusan 'Disetujui' tetap ada pada antarmuka peninjauan (C1 dan C2 mengarahkan 'Disetujui' ke stack XOR-OR baru untuk memilih pengganti atau catatan tim); yang dihapus hanyalah jalur bypass langsung ke LV-003 tanpa langkah penunjukan/catatan.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' tidak ditolak melainkan dialihkan alurnya ke stack XOR-OR baru (direncanakan dalam C1/C2/C4); tidak ada penolakan payload persetujuan baru dari sisi API.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: ditangani (S4)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Penghapusan transisi alur tidak memerlukan migrasi data historis pada basis data karena catatan yang sudah berstatus APPROVED tetap sah dan skema tabel tidak diubah untuk penghapusan cabang ini.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.record_chosen`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.sync_chosen`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.choice`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.combinations`: ditangani (S11, S12, S13, S14)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.ui`: ditangani (S14)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.existing`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-021` `style.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S12, S14)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S14)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-022` `style.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S12, S14)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S14)

## Asumsi

- Keputusan 'Disetujui' pada LV-002 tetap dipicu melalui endpoint approve yang sudah ada, namun status atau tahapan lanjutannya diteruskan ke blok inclusive stack (GW-LV-PILIH-SPLIT).
- Karena 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim' berada langsung setelah persetujuan oleh atasan yang sama tanpa jeda aktor lain, masukan untuk kedua cabang tersebut dapat dikumpulkan pada antarmuka/request persetujuan yang sama atau diselesaikan dalam aksi persetujuan atasan.
- Perubahan implementasi transisi baru menuju cabang inklusif (stack XOR-OR) ditangani oleh tugas C1/C2/C4.
- Pelaksanaan tugas 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim' itu sendiri dikelola oleh sub-task atau flow tersendiri yang mengacu pada data cabang yang dipilih pada langkah ini.
- Penunjukan pengganti tugas dilakukan oleh Atasan dalam form/tindakan yang sama saat menyetujui permohonan cuti, sesuai cabang keputusan 'Disetujui'.
- Pilihan cabang OR stack (menunjuk pengganti, menulis catatan tim, atau keduanya) digabungkan dalam aksi persetujuan di UI panel atasan sebelum merekam keputusan final ke sistem (LV-003).

## Risiko

- Apakah atasan dapat menugaskan pengganti dan mengisi catatan tim dalam satu modal/permintaan keputusan persetujuan sekaligus, atau apakah sistem memerlukan status transisi terpisah (misalnya 'IN_REVIEW' / status intermediate) sebelum status akhir 'APPROVED' dicapai?
- Apakah penunjukan pengganti tugas memerlukan validasi aktif bahwa karyawan pengganti berstatus aktif atau berada di departemen yang sama di tingkat sistem sebelum disetujui?
- Apakah catatan untuk tim memiliki batasan panjang karakter maksimum pada spesifikasi proses bisnis?
- Daftar karyawan untuk dropdown penunjukan pengganti perlu dioper dari komponen workspace utama (LeaveWorkspace) ke LeaveReviewPanel.
- Jika data karyawan pengganti belum dimuat atau daftar opsi karyawan kosong di UI, atasan tidak dapat menyelesaikan persetujuan dengan opsi penunjukan pengganti.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestDecide`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestReviewBranches`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 133642 tokens · 134 s
