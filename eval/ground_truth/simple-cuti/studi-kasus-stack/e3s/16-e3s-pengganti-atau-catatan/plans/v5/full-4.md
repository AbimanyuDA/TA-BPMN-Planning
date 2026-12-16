# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:31 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan percabangan inklusif (XOR-OR stack) pada alur persetujuan cuti, di mana atasan yang menyetujui wajib memilih minimal salah satu cabang: menunjuk pengganti tugas, menulis catatan untuk tim, atau keduanya. Implementasi mencakup migrasi basis data untuk menyimpan pengganti tugas dan catatan tim, validasi domain serta service agar pemohon tidak ditunjuk sebagai pengganti dan minimal satu opsi dipilih, pembaruan handler HTTP dan antarmuka web, serta penambahan unit dan integration test di backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tunjuk pengganti tugas", "Tulis catatan untuk tim"). · τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah catatan untuk tim wajib diisi jika atasan memilih cabang 'Tulis catatan untuk tim' tanpa memilih 'Tunjuk pengganti tugas', ataukah ada batas minimal karakter?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S1, S4, S5, S6 | S8, S9 | S12, S13, S14 |
| Tunjuk pengganti tugas · `ADD_DECISION` | - | S1, S4, S5, S6 | S8, S9 | S12, S13 |
| Tunjuk pengganti tugas · `STACK_FORMED` | S2, S3 | S1, S4, S5, S6 | S7, S8, S9 | S12, S13, S14, S15 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S2, S3 | S1, S4, S5, S6 | S7, S8, S9, S10, S11 | S12, S13, S14, S15 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S2, S3 | S1, S4, S5, S6 | S7, S8, S9, S10, S11 | S12, S13, S14, S15 |

## Langkah per lapisan

### Database

#### S2. Tambah kolom replacement_employee_id dan team_note serta constraint pendukung

**CREATE** `backend/migrations/000003_add_approval_stack_branches.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Buat migrasi skema SQL baru 000003_add_approval_stack_branches.up.sql yang menambahkan kolom replacement_employee_id (TEXT, nullable, foreign key ke employees) dan team_note (TEXT NOT NULL DEFAULT '') pada tabel leave_requests. Tambahkan pula constraint bahwa jika status 'APPROVED', setidaknya salah satu dari replacement_employee_id IS NOT NULL atau team_note <> '' harus terpenuhi sesuai aturan XOR-OR approval stack, serta replacement_employee_id tidak boleh sama dengan employee_id pemohon.

**Alasan:** Sesuai alur BPMN baru dan rekomendasi analis, Atasan saat menyetujui memilih satu atau kedua branch: menunjuk pengganti tugas dan/atau menulis catatan tim ('Saat menyetujui, atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya. Paling tidak salah satu.'). Kolom dan constraint ini memastikan integritas data stack XOR-OR tersimpan langsung pada leave_requests.

```sql
ALTER TABLE leave_requests
    ADD COLUMN replacement_employee_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests
    ADD CONSTRAINT check_replacement_not_self
        CHECK (replacement_employee_id IS NULL OR replacement_employee_id <> employee_id),
    ADD CONSTRAINT check_approved_stack_branch
        CHECK (status <> 'APPROVED' OR (replacement_employee_id IS NOT NULL OR team_note <> ''));
```

**Kriteria penerimaan:**

- Migrasi 000003_add_approval_stack_branches.up.sql berhasil dieksekusi tanpa error.
- Constraint menolak status APPROVED jika replacement_employee_id bernilai NULL dan team_note kosong.
- Constraint menolak replacement_employee_id yang sama dengan employee_id pemohon.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S3. Buat migrasi rollback untuk kolom replacement_employee_id dan team_note

**CREATE** `backend/migrations/000003_add_approval_stack_branches.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Buat file migrasi down 000003_add_approval_stack_branches.down.sql untuk mencabut constraint dan menghapus kolom replacement_employee_id dan team_note dari tabel leave_requests.

**Alasan:** Mengikuti konvensi migrasi proyek di backend/migrations yang selalu memiliki pasangan .up.sql dan .down.sql.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_approved_stack_branch,
    DROP CONSTRAINT IF EXISTS check_replacement_not_self,
    DROP COLUMN IF EXISTS replacement_employee_id,
    DROP COLUMN IF EXISTS team_note;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan dan mengembalikan struktur tabel leave_requests ke versi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S1. Perbarui SaveDecision dan select query untuk menyertakan replacement_employee_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Perbarui query UPDATE di SaveDecision agar menyimpan req.ReplacementEmployeeID dan req.TeamNote ke kolom replacement_employee_id dan team_note. Perbarui juga konstanta/variabel selectRequest dan fungsi helper scan pada store.go agar membaca kedua field tersebut ke struct domain.LeaveRequest.

**Alasan:** Keputusan persetujuan Atasan kini membawa data penunjukan pengganti tugas dan/atau catatan untuk tim. Data tersebut harus disimpan dalam transaksi SaveDecision sekaligus dibaca kembali saat mengambil rincian permohonan cuti.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    replacement_employee_id = $6, team_note = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.ReplacementEmployeeID, req.TeamNote)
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

- SaveDecision memperbarui replacement_employee_id dan team_note pada database.
- Store.Request membaca replacement_employee_id dan team_note dengan benar.
- Operasi tetap mengembalikan domain.ErrConflict jika status permohonan cuti bukan SUBMITTED (menjaga status guard).

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui LeaveRequest dan fungsi Decide untuk mendukung stack persetujuan inklusif

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan field ReplacementEmployeeID (*string) dan TeamNote (string) pada struct LeaveRequest. Definisikan error domain ErrStackChoiceRequired (ketika kedua cabang kosong saat approve) dan ErrInvalidReplacement (ketika pengganti tugas adalah diri pemohon sendiri). Perbarui fungsi Decide untuk menerima ReplacementEmployeeID dan TeamNote; jika decision == DecisionApprove, pastikan salah satu atau keduanya terisi, validasi bahwa pengganti tugas bukan pemohon, dan set status ke StatusApproved. Jika decision == DecisionReject, validasi catatan penolakan seperti sebelumnya.

**Alasan:** Sesuai keputusan BPMN untuk stack XOR-OR, persetujuan atasan kini mewajibkan pemilihan cabang: tunjuk pengganti tugas (karyawan lain, bukan pemohon), tulis catatan untuk tim, atau keduanya.

```go
var (
	ErrStackChoiceRequired = errors.New("replacement employee or team note is required on approval")
	ErrInvalidReplacement  = errors.New("replacement employee cannot be the applicant")
)

type LeaveRequest struct {
	// existing fields...
	ReplacementEmployeeID *string
	TeamNote              string
}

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
		if (replacementID == nil || *replacementID == "") && teamNote == "" {
			return LeaveRequest{}, ErrStackChoiceRequired
		}
		if replacementID != nil && *replacementID == req.EmployeeID {
			return LeaveRequest{}, ErrInvalidReplacement
		}
		next.ReplacementEmployeeID = replacementID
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

- Decide menolak persetujuan dengan ErrStackChoiceRequired jika replacementID kosong/nil dan teamNote kosong
- Decide menolak dengan ErrInvalidReplacement jika replacementID sama dengan req.EmployeeID
- Decide berhasil menetapkan status StatusApproved, ReplacementEmployeeID, dan TeamNote saat minimal salah satu cabang diisi

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S5. Perbarui Service.Review untuk meneruskan opsi cabang stack persetujuan

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui tanda tangan ReviewInput atau argumen fungsi Service.Review agar menerima replacementEmployeeID (*string) dan teamNote (string). Validasi bila pengganti ditunjuk bahwa pengganti tersebut ada di Store.Employee. Panggil domain.Decide dengan parameter baru tersebut, dan simpan hasilnya melalui Store.SaveDecision.

**Alasan:** Menghubungkan adapter API dengan domain layer untuk memproses data cabang penunjukan pengganti dan catatan tim saat keputusan dibuat.

```go
type ReviewParams struct {
	Decision              domain.Decision
	Note                  string
	ReplacementEmployeeID *string
	TeamNote              string
}

func (s Service) Review(ctx context.Context, actorID, requestID string, params ReviewParams) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if params.ReplacementEmployeeID != nil && *params.ReplacementEmployeeID != "" {
		if _, err := s.Store.Employee(ctx, *params.ReplacementEmployeeID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	decided, err := domain.Decide(req, reviewer, params.Decision, params.Note, params.ReplacementEmployeeID, params.TeamNote, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, decided, params.Decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Service.Review memeriksa eksistensi pengganti ke Store.Employee jika replacementEmployeeID diberikan
- Service.Review meneruskan seluruh nilai cabang ke domain.Decide dan menyimpannya lewat Store.SaveDecision

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui reviewInput dan HTTP handler review untuk memproses input cabang stack

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Perbarui struct reviewInput pada adapter HTTP dengan menambahkan ReplacementEmployeeID (*string `json:"replacementEmployeeId"`) dan TeamNote (string `json:"teamNote"`). Petakan error domain baru (ErrStackChoiceRequired, ErrInvalidReplacement) pada tabel failure handler ke HTTP status yang sesuai (400 Bad Request). Teruskan data reviewInput ke Service.Review.

**Alasan:** Endpoint HTTP POST /leave-requests/{id}/approve dan /leave-requests/{id}/reject harus menerima parameter cabang stack inklusif dan memvalidasinya.

```go
type reviewInput struct {
	Note                  string  `json:"note"`
	ReplacementEmployeeID *string `json:"replacementEmployeeId"`
	TeamNote              string  `json:"teamNote"`
}

// di dalam mapping failures:
// {domain.ErrStackChoiceRequired, http.StatusBadRequest, problem{"CHOICE_REQUIRED", "Pilih minimal pengganti atau catatan tim."}},
// {domain.ErrInvalidReplacement, http.StatusBadRequest, problem{"INVALID_REPLACEMENT", "Pengganti cuti tidak boleh pemohon sendiri."}},

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	params := application.ReviewParams{
		Decision:              decision,
		Note:                  in.Note,
		ReplacementEmployeeID: in.ReplacementEmployeeID,
		TeamNote:              in.TeamNote,
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), params)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Request POST ke /approve dengan payload JSON replacementEmployeeId dan teamNote berhasil diproses dan dikirim ke service
- Menghasilkan HTTP 400 dengan error code CHOICE_REQUIRED jika kedua opsi persetujuan kosong
- Menghasilkan HTTP 400 dengan error code INVALID_REPLACEMENT jika replacementEmployeeId sama dengan ID pemohon

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui type LeaveRequest dan client approveLeaveRequest untuk stack percabangan persetujuan

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Perbarui tipe TypeScript LeaveRequest dengan field opsional replacementEmployeeId?: string | null dan teamNote?: string. Tambahkan tipe ApproveLeaveInput ({ replacementEmployeeId?: string | null; teamNote?: string; note?: string }) dan ubah signature approveLeaveRequest agar menerima parameter payload tersebut dan mengirimkannya dalam body POST request.

**Alasan:** Klien frontend perlu mengirimkan data pilihan cabang tugas (tunjuk pengganti dan/atau catatan tim) saat memanggil endpoint persetujuan cuti.

```ts
export interface ApproveLeaveInput {
  replacementEmployeeId?: string | null;
  teamNote?: string;
  note?: string;
}

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "APPROVED" | "REJECTED";
  createdAt: string;
  replacementEmployeeId?: string | null;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch dengan stack pilihan pengganti/catatan tim */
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

- approveLeaveRequest mengirim method POST dengan body JSON memuat replacementEmployeeId dan teamNote ke endpoint /api/v1/leave-requests/{id}/approve
- LeaveRequest interface mencakup replacementEmployeeId dan teamNote

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S8. Perbarui form review item untuk mendukung stack persetujuan pengganti dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S6, S7

Perbarui interface LeaveReviewPanelProps dan ReviewItemProps dengan menambahkan props employees: Employee[]. Di dalam komponen ReviewItem, sediakan kontrol interaktif untuk cabang persetujuan (XOR-OR stack): checkbox 'Tunjuk pengganti tugas' beserta dropdown daftar karyawan pengganti (yang memfilter dan mengeluarkan pemohon cuti), serta checkbox 'Tulis catatan untuk tim' beserta textarea catatan tim. Saat atasan mengklik tombol 'Setujui', validasi bahwa minimal satu dari kedua opsi tersebut dicentang/dipilih. Jika penunjukan pengganti dicentang, pastikan ada karyawan yang dipilih. Kirim payload { replacementEmployeeId, teamNote, note } ke approveLeaveRequest.

**Alasan:** Sesuai BPMN alur baru (C1, C2, C4, C5, C6) dan catatan: 'Saat menyetujui, atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya. Paling tidak salah satu.' dan 'Pengganti adalah karyawan lain, bukan pemohon.'

```tsx
interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onDecided: (decided: LeaveRequest) => void;
}

// di dalam ReviewItem:
const [assignReplacement, setAssignReplacement] = useState(false);
const [replacementId, setReplacementId] = useState("");
const [addTeamNote, setAddTeamNote] = useState(false);
const [teamNote, setTeamNote] = useState("");

const eligibleEmployees = employees.filter((e) => e.id !== request.employeeId);

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (decision === "approve") {
    if (!assignReplacement && !addTeamNote) {
      setError("Pilih minimal satu: tunjuk pengganti tugas atau tulis catatan untuk tim.");
      return;
    }
    if (assignReplacement && !replacementId) {
      setError("Pilih karyawan pengganti tugas.");
      return;
    }
  }
  setBusy(true);
  try {
    const decided = decision === "approve"
      ? await approveLeaveRequest(actorId, request.id, {
          replacementEmployeeId: assignReplacement ? replacementId : null,
          teamNote: addTeamNote ? teamNote : "",
          note,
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

- Tombol 'Setujui' memvalidasi bahwa minimal salah satu cabang (pengganti atau catatan tim) telah dipilih.
- Dropdown karyawan pengganti tugas mengecualikan pemohon cuti.
- Payload approval berisi replacementEmployeeId dan/atau teamNote yang sesuai saat memanggil approveLeaveRequest.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S9. Teruskan daftar karyawan ke LeaveReviewPanel dan LeaveList di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S6, S7

Perbarui LeaveWorkspace untuk meneruskan state employees ke prop employees pada <LeaveReviewPanel /> dan <LeaveList />. Dengan demikian LeaveReviewPanel dapat menyediakan pilihan pengganti tugas dan LeaveList dapat meresolusi nama karyawan pengganti tugas.

**Alasan:** LeaveWorkspace memegang state employees dari listEmployees(), dan komponen turunan memerlukan data tersebut untuk interaksi stack approval serta penayangan nama pengganti tugas.

```tsx
<LeaveReviewPanel
  actorId={actorId}
  requests={requests}
  employees={employees}
  onDecided={reload}
/>

<LeaveList
  title="Semua permintaan"
  requests={requests}
  employees={employees}
  showEmployee
/>
```

**Kriteria penerimaan:**

- LeaveReviewPanel menerima array employees dari LeaveWorkspace.
- LeaveList menerima array employees untuk menampilkan rincian keputusan cuti.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Tampilkan pengganti tugas dan catatan tim pada daftar keputusan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui LeaveListProps dan komponen LeaveList untuk menerima props employees?: Employee[]. Pada tabel daftar cuti, tampilkan informasi pengganti tugas (replacementEmployeeId dan/atau nama yang dicocokkan dari employees) pada kolom status/keterangan bila telah disetujui, dan tampilkan teamNote pada kolom catatan jika tersedia.

**Alasan:** Sesuai tugas 'Lihat keputusan cuti': daftar 'Permintaan saya' dan daftar permintaan cuti menampilkan status dan catatan atasan serta hasil langkah-langkah cabang approval stack (pengganti tugas dan catatan untuk tim).

```tsx
interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee?: boolean;
  employees?: Employee[];
}

// di dalam render table LeaveList:
<tr key={r.id}>
  {showEmployee && <td>{r.employeeName}</td>}
  <td>{formatRange(r.startDate, r.endDate)}</td>
  <td>{r.days}</td>
  <td>
    <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
      {STATUS_LABEL[r.status]}
    </span>
    {r.replacementEmployeeId && (
      <div className="leave-subtext">
        Pengganti: {employees?.find((e) => e.id === r.replacementEmployeeId)?.name ?? r.replacementEmployeeId}
      </div>
    )}
  </td>
  <td className="leave-muted">
    {r.reviewNote || "—"}
    {r.teamNote && (
      <div className="leave-team-note">
        <strong>Tim:</strong> {r.teamNote}
      </div>
    )}
  </td>
</tr>
```

**Kriteria penerimaan:**

- Nama/ID pengganti tugas tampil pada baris permintaan cuti yang berstatus disetujui jika ada pengganti.
- Catatan untuk tim (teamNote) tampil pada kolom catatan jika diisi.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Tambahkan gaya visual untuk kontrol penunjukan pengganti tugas dan penulisan catatan tim pada panel review

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10

Tambahkan class CSS di frontend/features/leave/leave.css untuk styling container cabang opsi persetujuan (.leave-review__branches), wrapper opsi cabang (.leave-review__branch-option), label checkbox (.leave-review__checkbox-label), input select pengganti (.leave-review__select), serta textarea dan label catatan tim (.leave-review__team-note, .leave-review__team-textarea) beserta styling subtext/catatan tim di LeaveList (.leave-subtext, .leave-team-note). Gunakan design token yang tersedia seperti --color-line, --radius, --space, --color-page, dan --color-ink-muted.

**Alasan:** Menyediakan tampilan antarmuka yang konsisten dan rapi untuk tugas penunjukan pengganti tugas (LV-021) dan penulisan catatan tim (LV-022) pada panel review atasan serta penayangan rinciannya di daftar permintaan cuti.

```css
.leave-review__branches {
  display: flex;
  flex-direction: column;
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

.leave-review__checkbox-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 500;
  cursor: pointer;
}

.leave-review__field {
  margin-left: 24px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.leave-review__select,
.leave-review__team-textarea {
  width: 100%;
  padding: 8px 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
  color: var(--color-ink);
  font-family: inherit;
  font-size: 0.875rem;
}

.leave-subtext {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  margin-top: 2px;
}

.leave-team-note {
  font-size: 0.8125rem;
  margin-top: 4px;
}
```

**Kriteria penerimaan:**

- Elemen input penunjukan pengganti dan catatan tim tertata rapi di dalam container .leave-review__branches.
- Menggunakan CSS variables (--color-page, --color-line, --radius) yang konsisten dengan styling baseline.
- Tampilan catatan tim dan subtext pengganti tugas pada tabel LeaveList memiliki hierarki visual yang jelas.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Perbarui unit test Decide domain untuk validasi kombinasi cabang stack persetujuan

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 98%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Perbarui fungsi `TestDecide` pada `leave_request_test.go` untuk memverifikasi pemanggilan `domain.Decide` dengan parameter `replacementID` dan `teamNote`. Uji kombinasi cabang stack XOR-OR: penunjukan pengganti saja, pengisian catatan tim saja, kedua cabang dipilih bersamaan, serta kegagalan jika tidak memilih salah satu pun (ErrStackChoiceRequired) atau menunjuk pemohon sendiri sebagai pengganti (ErrInvalidReplacement).

**Alasan:** Sesuai keputusan analis untuk C4, aturan bisnis BPMN menyatakan 'Saat menyetujui, atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya. Paling tidak salah satu.' dan 'Pengganti adalah karyawan lain, bukan pemohon.'

```go
func TestDecideApprovalStackCombinations(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara", now)
	dimasID := dimas.ID
	rinaID := rina.ID

	// Pengganti saja
	got, err := Decide(req, budi, DecisionApprove, "", &dimasID, "", now)
	if err != nil || got.Status != StatusApproved || got.ReplacementEmployeeID == nil || *got.ReplacementEmployeeID != dimasID {
		t.Fatalf("replacement only failed: %v", err)
	}
	// Catatan tim saja
	got, err = Decide(req, budi, DecisionApprove, "", nil, "Tolong cover proyek", now)
	if err != nil || got.Status != StatusApproved || got.TeamNote != "Tolong cover proyek" {
		t.Fatalf("team note only failed: %v", err)
	}
	// Keduanya
	got, err = Decide(req, budi, DecisionApprove, "", &dimasID, "Tolong cover proyek", now)
	if err != nil || got.Status != StatusApproved || got.TeamNote == "" || got.ReplacementEmployeeID == nil {
		t.Fatalf("both branches failed: %v", err)
	}
	// Kosong keduanya ditolak
	if _, err := Decide(req, budi, DecisionApprove, "", nil, "", now); !errors.Is(err, ErrStackChoiceRequired) {
		t.Fatalf("want ErrStackChoiceRequired, got %v", err)
	}
	// Pengganti pemohon sendiri ditolak
	if _, err := Decide(req, budi, DecisionApprove, "", &rinaID, "", now); !errors.Is(err, ErrInvalidReplacement) {
		t.Fatalf("want ErrInvalidReplacement, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestDecideApprovalStackCombinations lolos pengujian untuk skenario pengganti saja, catatan tim saja, dan keduanya.
- Pemanggilan Decide pada DecisionApprove tanpa pengganti dan tanpa catatan tim mengembalikan ErrStackChoiceRequired.
- Pemanggilan Decide pada DecisionApprove dengan replacementID sama dengan pemohon mengembalikan ErrInvalidReplacement.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S13. Perbarui unit test Service.Review untuk parameter cabang persetujuan dan trace

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 96%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Perbarui `TestReviewRecordsTheBranchTask` agar memanggil `Service.Review` menggunakan parameter baru `application.ReviewParams` (berisi Decision, Note, ReplacementEmployeeID, dan TeamNote). Pastikan pengujian memvalidasi bahwa saat persetujuan dengan cabang pengganti atau catatan tim dijalankan, data pengganti/catatan tim tersimpan dan event tercatat. Tambahkan juga kasus uji penolakan jika pengganti tidak ditemukan di Store.Employee.

**Alasan:** Sesuai keputusan analis untuk C1, C2, C4, C5, dan C6, pemanggilan Service.Review telah diubah tanda tangannya menjadi menerima struct `ReviewParams` dan harus menguji cabang inklusif stack.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	replacementID := "e-dimas"
	for _, c := range []struct {
		name   string
		params application.ReviewParams
		status domain.Status
		trace  string
	}{
		{
			name:   "approve with replacement",
			params: application.ReviewParams{Decision: domain.DecisionApprove, ReplacementEmployeeID: &replacementID},
			status: domain.StatusApproved,
			trace:  domain.TraceApprove,
		},
		{
			name:   "approve with team note",
			params: application.ReviewParams{Decision: domain.DecisionApprove, TeamNote: "Perhatikan deadline sprint"},
			status: domain.StatusApproved,
			trace:  domain.TraceApprove,
		},
		{
			name:   "reject with note",
			params: application.ReviewParams{Decision: domain.DecisionReject, Note: "Tim sedang kurang orang"},
			status: domain.StatusRejected,
			trace:  domain.TraceReject,
		},
	} {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)

			got, err := svc.Review(context.Background(), "e-budi", created.ID, c.params)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != c.status || store.Log[1].Trace != c.trace {
				t.Fatalf("got %s with trace %s", got.Status, store.Log[1].Trace)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil memanggil svc.Review menggunakan application.ReviewParams.
- Skenario persetujuan dengan pengganti tugas dan catatan tim berhasil terverifikasi pada status hasil dan store.Log.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S14. Perbarui unit test komponen LeaveReviewPanel untuk interaksi dan validasi stack persetujuan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Perbarui `leave-review-panel.test.tsx` untuk menyertakan prop `employees`. Tambahkan pengujian interaksi UI pada penanganan persetujuan cuti: (1) validasi error saat tombol 'Setujui' diklik tanpa memilih pengganti tugas maupun catatan tim, (2) memilih pengganti tugas dari dropdown dan memastikan `approveLeaveRequest` dipanggil dengan `replacementEmployeeId`, (3) mencentang catatan tim dan mengisi textarea lalu memastikan `teamNote` terkirim, serta (4) mencentang kedua opsi sekaligus. Pastikan opsi dropdown tidak menyertakan karyawan yang mengajukan cuti (Rina).

**Alasan:** Sesuai keputusan analis untuk C1, C4, C5, dan C6, komponen UI telah diperbarui dengan form pilihan stack dan pemanggilan API `approveLeaveRequest` menerima payload `{ replacementEmployeeId, teamNote, note }`.

```tsx
const sampleEmployees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  { id: "e-budi", name: "Budi", role: "MANAGER" },
];

it("validates that at least one branch is chosen on approve", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest");
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={sampleEmployees} onDecided={vi.fn()} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu: tunjuk pengganti tugas atau tulis catatan untuk tim.");
  expect(approve).not.toHaveBeenCalled();
});

it("approves with replacement employee and team note", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={sampleEmployees} onDecided={onDecided} />);

  await userEvent.click(screen.getByRole("checkbox", { name: /tunjuk pengganti/i }));
  await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
  await userEvent.click(screen.getByRole("checkbox", { name: /tulis catatan untuk tim/i }));
  await userEvent.type(screen.getByPlaceholderText(/catatan untuk tim/i), "Cover tugas sprint");

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
    replacementEmployeeId: "e-dimas",
    teamNote: "Cover tugas sprint",
    note: "",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Pengujian menampilkan error alert bila kedua opsi tidak dipilih saat menekan tombol 'Setujui'.
- Pengujian memverifikasi pemanggilan approveLeaveRequest dengan payload replacementEmployeeId dan teamNote yang sesuai saat opsi dipilih.
- Dropdown karyawan pengganti tugas memfilter pemohon sehingga Rina tidak dapat dipilih sebagai penggantinya sendiri.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S15. Perbarui integrasi HTTP handler test untuk persetujuan dengan payload stack dan pemetaan error

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Perbarui skenario `TestSubmitThenApprove`, `TestDecidingTwiceIsAConflict`, dan `TestErrorsMapToStatusAndCode` pada `handler_test.go`. Di `TestSubmitThenApprove`, kirim payload persetujuan yang valid berisi `replacementEmployeeId` atau `teamNote`. Di `TestDecidingTwiceIsAConflict`, ganti payload approve `{}` dengan payload yang valid (misal `{"teamNote":"Siap"}`). Di `TestErrorsMapToStatusAndCode`, tambahkan pengujian untuk penolakan jika kedua opsi stack kosong (`CHOICE_REQUIRED`) dan jika pengganti adalah pemohon sendiri (`INVALID_REPLACEMENT`).

**Alasan:** Sesuai keputusan analis untuk C4, C5, dan C6, endpoint approve kini mewajibkan minimal salah satu cabang stack persetujuan dipilih dan menolak payload kosong dengan 400 Bad Request.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	payload := `{"replacementEmployeeId":"e-dimas","teamNote":"Dimas memegang tiket support"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", payload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
	data := body["data"].(map[string]any)
	if data["teamNote"] != "Dimas memegang tiket support" || data["replacementEmployeeId"] != "e-dimas" {
		t.Fatalf("stack data not returned: %+v", data)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove berhasil memanggil endpoint /approve dengan body JSON stack dan memeriksa data response serta event trace.
- TestDecidingTwiceIsAConflict tetap berjalan dengan payload approve yang valid.
- TestErrorsMapToStatusAndCode memverifikasi status 400 saat payload approve kosong atau pengganti adalah pemohon sendiri.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S8, S9)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S12, S13, S14)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S12, S13)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Opsi 'Setujui' tidak dihapus dari antarmuka pengguna pada tugas 'Tinjau permintaan cuti'. Perubahan ini hanya mengalihkan alur cabang persetujuan menuju stack inklusif baru (C1/C2/C4) dan bukan langsung ke 'Catat cuti disetujui'.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' tetap valid dan tidak ditolak oleh API karena opsi persetujuan tetap ada pada proses baru.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Transisi langsung dari 'Tinjau permintaan cuti' ke 'Catat cuti disetujui' digantikan oleh alur stack inklusif (C1/C4); penyesuaian guard/transisi baru dikelola pada perubahan C1 dan C4.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada data pada branch lama yang memerlukan migrasi khusus karena data pengajuan cuti yang telah disetujui sebelumnya tetap valid dan skema status/tabel tidak perlu diubah untuk penghapusan edge langsung ini.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian untuk transisi langsung baseline akan disesuaikan saat menguji pembentukan stack inklusif baru (C1, C4) dan penambahan aktivitas turunan (C5, C6).)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.record_chosen`: ditangani (S1, S2, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.sync_chosen`: ditangani (S1, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.choose`: ditangani (S4, S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.choice`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.choice`: ditangani (S8, S9)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.combinations`: ditangani (S12, S14)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.ui`: ditangani (S14)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.existing`: ditangani (S13, S15)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-021` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S13, S15)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S14)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-022` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S13, S15)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S14)

## Asumsi

- Cabang persetujuan cuti memicu transisi ke blok XOR-OR di mana atasan dapat memilih untuk menunjuk pengganti tugas, menulis catatan untuk tim, atau keduanya sebelum cuti disetujui secara final.
- Karena 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim' keduanya dilakukan oleh Atasan yang sama langsung saat menyetujui, input pengganti dan/atau catatan tim dapat dikirimkan bersamaan dalam aksi persetujuan.
- Data pengganti dan catatan tim disimpan atau dicatat sebagai event/properti permintaan cuti.
- Penghapusan cabang langsung dari 'Tinjau permintaan cuti' ke 'Catat cuti disetujui' merupakan konsekuensi restrukturisasi alur ke gateway inklusif (C1) sehingga tidak memerlukan penghapusan fitur persetujuan itu sendiri.
- Pilihan cabang ('ada_pengganti' dan 'ada_catatan_tim') ditentukan oleh atasan langsung pada dialog/panel persetujuan di 'Tinjau permintaan cuti' sebelum masuk ke user task masing-masing cabang.
- Data pemilihan cabang disimpan pada tabel leave_requests atau tabel relasi terpisah melalui migrasi baru.
- Daftar karyawan pengganti yang dapat dipilih diambil dari daftar karyawan yang sudah ada di sistem dan mengecualikan pemohon cuti.
- Langkah penunjukan pengganti tugas dilakukan langsung bersamaan saat atasan menyetujui pengajuan di panel review sesuai alur gateway OR.
- Aktivitas 'Tulis catatan untuk tim' dieksekusi bersamaan saat atasan menyetujui pengajuan cuti pada panel review, atau sebagai bagian dari form konfirmasi persetujuan di UI.
- Kolom `team_note` bersifat opsional di level database karena cabang 'Tulis catatan untuk tim' merupakan cabang kondisional dari inclusive gateway.

## Risiko

- Apakah penunjukan pengganti tugas (Tunjuk pengganti tugas) dan penulisan catatan tim (Tulis catatan untuk tim) dilakukan oleh atasan dalam satu formulir/layar persetujuan secara atomik, ataukah ada kemungkinan dilakukan secara terpisah asinkron melalui status intermediate khusus (misalnya 'APPROVED_PENDING_HANDOVER') sebelum status final 'APPROVED' dicatat?
- Jika atasan menunjuk replacementEmployeeId milik karyawan yang sudah tidak aktif atau tidak ditemukan, sistem bergantung pada validasi keberadaan ID di Store.Employee.
- Jika daftar seluruh karyawan belum selesai dimuat saat membuka modal/panel review, dropdown pengganti tugas mungkin kosong sementara; penanganan fallback atau skeleton loading perlu dipastikan.
- Pengajuan cuti yang sudah berstatus APPROVED dari data historis sebelum migrasi mungkin tidak memiliki replacement_employee_id maupun team_note, sehingga constraint database harus memastikan data lama tetap valid jika diterapkan pada tabel yang sudah berisi data.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestDecide`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 136877 tokens · 142 s
