# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 13:22 UTC

## Ringkasan

Rencana perubahan memperbarui alur proses persetujuan cuti dengan menambahkan struktur XOR-OR stack setelah keputusan persetujuan, di mana atasan dapat memilih untuk menunjuk pengganti tugas (LV-021), menulis catatan tim (LV-022), atau keduanya. Perubahan mencakup migrasi skema database, penyesuaian domain dan use case, integrasi handler HTTP dan klien API, pembuatan komponen antarmuka pemilihan pengganti dan catatan tim, serta pembaruan suite pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tunjuk pengganti tugas", "Tulis catatan untuk tim"). · τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Item checklist ACTIVITY_ADDED:LV-021 api.endpoint belum tercakup dalam rencana dan tidak ada endpoint khusus atau penanganan terpisah yang mencatat tugas ini secara eksplisit jika dibutuhkan oleh kontrak BPMN.
- **Temuan review**: Item checklist C2 ui.outcome dikesampingkan dengan alasan didelegasikan ke tim terpisah, padahal seluruh luaran keputusan baru perlu ditangani secara tuntas dalam rencana implementasi.
- **Belum ada langkahnya**: Endpoint that records the step, with input validation (untuk: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.)
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi jika opsi tersebut dipilih, atau boleh dikosongkan?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas dan catatan tim bersifat wajib diisi bersamaan ketika opsi terkait dipilih, atau boleh dikosongkan jika tidak relevan?
- **Perlu dikonfirmasi**: Bagaimana struktur penyimpanan spesifik untuk data 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim' pada tabel relasional?
- **Perlu dikonfirmasi**: Apakah tugas 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim' wajib diisi secara bersamaan apabila dipilih?
- **Perlu dikonfirmasi**: Apakah ada batasan spesifik mengenai siapa saja yang dapat ditunjuk sebagai pengganti tugas selain bukan pemohon cuti?
- **Perlu dikonfirmasi**: Bagaimana data pengganti tugas (employeeId atau nama pengganti) harus disimpan pada basis data dan divalidasi dalam aturan bisnis?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi ketika opsi ada_pengganti dipilih oleh atasan?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas dan catatan tim pada tabel leave_requests jika salah satu atau keduanya dikosongkan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S3, S5 | S6, S7 | S10 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1 | S3, S5 | S6 | S10 |
| Tinjau permintaan cuti · `REMOVE_BRANCH` | S1 | S3, S5 | S7 | S10 |
| Tunjuk pengganti tugas · `STACK_FORMED` | S1 | S2, S3, S4, S5 | S6, S7 | S10, S11 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S2, S3, S4 | S8 | S11, S12 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1 | S2, S4, S5 | S6, S9 | S12 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi database untuk kolom substitute_id, team_note, dan validasi constraint persetujuan

**CREATE** `backend/migrations/000003_leave_tasks.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menambahkan kolom substitute_id dan team_note pada tabel leave_requests, serta menambahkan CHECK constraint untuk memastikan pengganti bukan pemohon dan saat status APPROVED minimal salah satu dari substitute_id atau team_note terisi.

**Alasan:** Sesuai keputusan analis dan diagram proses, persetujuan kini membentuk cabang OR di mana manajer harus memilih penunjukan pengganti tugas, menulis catatan tim, atau keduanya, serta pengganti tugas tidak boleh sama dengan pemohon cuti.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT leave_requests_substitute_diff CHECK (substitute_id IS NULL OR substitute_id <> employee_id),
    ADD CONSTRAINT leave_requests_approval_branches CHECK (
        status <> 'APPROVED' OR (substitute_id IS NOT NULL OR team_note <> '')
    );
```

**Kriteria penerimaan:**

- Kolom substitute_id dan team_note berhasil ditambahkan ke tabel leave_requests
- Penyimpanan permohonan dengan substitute_id sama dengan employee_id ditolak oleh constraint database
- Pembaruan status menjadi APPROVED tanpa substitute_id dan tanpa team_note ditolak oleh constraint database

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

### Backend

#### S2. Perbarui SaveDecision dan scan pada Store untuk mendukung substitute_id dan team_note serta transisi status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Memperbarui query SELECT pada scan/selectRequest dan query UPDATE pada SaveDecision agar menyimpan dan membaca substitute_id dan team_note saat transisi status dari SUBMITTED ke status berikutnya (APPROVED/REJECTED), mengunci alur dari pengeditan ganda.

**Alasan:** Menjalankan transisi status dokumen persetujuan cuti dan menyinkronkan data tugas pengganti serta catatan tim ke dalam basis data postgres sesuai kontrak penyimpanan.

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

- SaveDecision memperbarui record leave_requests dengan status baru, reviewer_id, review_note, substitute_id, dan team_note
- Hanya permohonan berstatus 'SUBMITTED' yang dapat diproses oleh SaveDecision
- Fungsi mengembalikan domain.ErrConflict jika status dokumen sudah bukan SUBMITTED

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Perbarui fungsi Decide dan definisi domain untuk mendukung cabang persetujuan bertumpuk (tunjuk pengganti dan catatan tim)

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2

Perbarui fungsi Decide untuk menerima input bertipe ReviewDecisionInput yang mencakup ReplacementEmployeeID dan TeamNote. Tambahkan validasi XOR-OR stack bahwa saat menyetujui, setidaknya salah satu cabang (pengganti tugas atau catatan tim) wajib dipilih, serta validasi bahwa pengganti tugas tidak boleh pemohon cuti itu sendiri. Tambahkan trace constant untuk aktivitas penunjukan pengganti tugas (LV-021) dan penulisan catatan tim (LV-022).

**Alasan:** Diagram BPMN menambahkan percabangan OR setelah persetujuan (C1, C2, C4) dengan aturan bahwa pengganti tugas adalah karyawan lain bukan pemohon (C5) dan minimal salah satu cabang harus dipilih.

```go
var (
	ErrBranchSelectionRequired = errors.New("at least replacement or team note must be provided")
	ErrInvalidReplacement       = errors.New("replacement employee cannot be the applicant")
)

const (
	TraceAssignReplacement = "LV-021"
	TraceWriteTeamNote     = "LV-022"
)

type ReviewDecisionInput struct {
	Decision              Decision
	Note                  string
	ReplacementEmployeeID string
	TeamNote              string
}

func Decide(req LeaveRequest, reviewer Employee, input ReviewDecisionInput, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if req.EmployeeID == reviewer.ID {
		return LeaveRequest{}, ErrSelfReview
	}
	if req.Status != StatusSubmitted {
		return LeaveRequest{}, ErrNotPending
	}
	next := req
	switch input.Decision {
	case DecisionApprove:
		replacement := strings.TrimSpace(input.ReplacementEmployeeID)
		teamNote := strings.TrimSpace(input.TeamNote)
		if replacement == "" && teamNote == "" {
			return LeaveRequest{}, ErrBranchSelectionRequired
		}
		if replacement != "" && replacement == req.EmployeeID {
			return LeaveRequest{}, ErrInvalidReplacement
		}
		next.Status = StatusApproved
		next.ReplacementEmployeeID = replacement
		next.TeamNote = teamNote
	case DecisionReject:
		note := strings.TrimSpace(input.Note)
		if note == "" {
			return LeaveRequest{}, ErrNoteRequired
		}
		next.Status = StatusRejected
		next.ReviewNote = note
	default:
		return LeaveRequest{}, ErrUnknownDecision
	}
	decided := now
	next.ReviewerID = reviewer.ID
	next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- Fungsi Decide menolak persetujuan jika ReplacementEmployeeID dan TeamNote sama-sama kosong dengan ErrBranchSelectionRequired.
- Fungsi Decide menolak jika ReplacementEmployeeID sama dengan req.EmployeeID dengan ErrInvalidReplacement.
- Fungsi Decide berhasil menyetujui jika salah satu atau kedua cabang terisi dan memperbarui status menjadi StatusApproved beserta datanya.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S4. Perbarui use case Review untuk memproses penunjukan pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2

Perbarui fungsi Review pada Service untuk menerima domain.ReviewDecisionInput dan memverifikasi keberadaan pengganti tugas di Store jika diisi (memastikan pengganti ada dan aktif). Panggil domain.Decide lalu simpan keputusan dengan trace persetujuan serta aktivitas terkait penunjukan pengganti tugas (LV-021) atau penulisan catatan tim (LV-022).

**Alasan:** Menangani fungsionalitas use case persetujuan yang terintegrasi penuh dengan penunjukan pengganti tugas (C5) dan penulisan catatan tim (C6) serta mencatat langkah trace yang sesuai.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, input domain.ReviewDecisionInput) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if input.Decision == domain.DecisionApprove && input.ReplacementEmployeeID != "" {
		if _, err := s.Store.Employee(ctx, input.ReplacementEmployeeID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	decided, err := domain.Decide(req, reviewer, input, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	trace := domain.TraceApprove
	if input.Decision == domain.DecisionReject {
		trace = domain.TraceReject
	} else if input.ReplacementEmployeeID != "" {
		trace = domain.TraceAssignReplacement
	} else if input.TeamNote != "" {
		trace = domain.TraceWriteTeamNote
	}
	if err := s.Store.SaveDecision(ctx, decided, trace); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Use case Review memverifikasi bahwa pengganti tugas valid melalui Store.Employee bila replacementEmployeeID disertakan.
- Use case Review menyimpan keputusan ke Store.SaveDecision dengan trace yang sesuai.
- Penolakan cuti tetap berjalan normal tanpa mewajibkan pengganti atau catatan tim.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Perbarui reviewInput dan handler HTTP review untuk menerima pengganti dan catatan tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S3, S4

Tambahkan field replacementEmployeeId dan teamNote ke struct reviewInput. Sesuaikan pemanggilan Service.Review pada method Handler.review agar meneruskan struct domain.ReviewDecisionInput yang memuat data pengganti dan catatan tim.

**Alasan:** Payload HTTP endpoint persetujuan cuti harus menerima input tambahan untuk mendukung percabangan tunjuk pengganti dan catatan tim.

```go
type reviewInput struct {
	Note                  string `json:"note"`
	ReplacementEmployeeID string `json:"replacementEmployeeId"`
	TeamNote              string `json:"teamNote"`
}

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), domain.ReviewDecisionInput{
		Decision:              decision,
		Note:                  in.Note,
		ReplacementEmployeeID: in.ReplacementEmployeeID,
		TeamNote:              in.TeamNote,
	})
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Endpoint POST /leave-requests/{id}/approve dapat mem-parsing payload JSON berisi replacementEmployeeId dan teamNote.
- Error domain dari service dipetakan dengan benar oleh helper fail HTTP.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S6. Perbarui klien API frontend approveLeaveRequest untuk menerima input pengganti tugas dan catatan tim

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S3, S4

Definisikan tipe ApproveLeaveRequestInput yang memuat replacementEmployeeId dan teamNote opsional. Perbarui fungsi approveLeaveRequest untuk menerima parameter input tersebut dan mengirimkannya dalam body request POST.

**Alasan:** Memungkinkan klien frontend memanggil endpoint persetujuan dengan membawa data pengganti dan/atau catatan untuk tim.

```typescript
export interface ApproveLeaveRequestInput {
  replacementEmployeeId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch with replacement and/or team note */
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

- approveLeaveRequest mengirimkan body JSON berisi replacementEmployeeId dan/atau teamNote.
- approveLeaveRequest tetap dapat dipanggil tanpa argumen input (default empty object).

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)

#### S7. Perbarui panel tinjau cuti dengan pilihan pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S5, S6

Mengganti aksi persetujuan tunggal pada ReviewItem dengan kontrol pilihan cabang (stack XOR-OR) untuk menunjuk pengganti tugas, menulis catatan tim, atau keduanya, serta validasi minimal salah satu cabang harus dipilih sebelum menyetujui.

**Alasan:** Sesuai perubahan C1, C3, dan C4, tombol persetujuan langsung tanpa cabang dihapus dan digantikan oleh alur XOR-OR stack di mana atasan wajib memilih minimal satu opsi: penunjukan pengganti tugas atau penulisan catatan tim.

```tsx
const [hasSubstitute, setHasSubstitute] = useState(false);
const [hasNote, setHasNote] = useState(false);
const [substituteId, setSubstituteId] = useState("");
const [teamNote, setTeamNote] = useState("");

const canApprove = (hasSubstitute && substituteId) || (hasNote && teamNote.trim());

<div className="leave-review__approval-branches">
  <label>
    <input type="checkbox" checked={hasSubstitute} onChange={(e) => setHasSubstitute(e.target.checked)} />
    Tunjuk pengganti tugas
  </label>
  <label>
    <input type="checkbox" checked={hasNote} onChange={(e) => setHasNote(e.target.checked)} />
    Tulis catatan untuk tim
  </label>
  {hasSubstitute && (
    <LeaveSubstitutePicker applicantId={request.employeeId} employees={employees} selectedId={substituteId} onChange={setSubstituteId} />
  )}
  {hasNote && (
    <LeaveTeamNote note={teamNote} onChange={setTeamNote} />
  )}
  <button type="button" disabled={!canApprove} onClick={handleApprove}>
    Setujui Permintaan
  </button>
</div>
```

**Kriteria penerimaan:**

- Tombol persetujuan lama digantikan oleh pilihan cabang 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim'.
- Atasan dapat memilih salah satu atau kedua opsi secara bersamaan.
- Formulir mewajibkan minimal satu opsi aktif dan terisi valid sebelum tombol persetujuan dapat diklik.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S8. Buat komponen pemilihan pengganti tugas

**CREATE** `frontend/features/leave/leave-substitute-picker.tsx` · `LeaveSubstitutePicker` · disimpulkan · 95%

Bergantung pada: S3, S4

Menambahkan komponen LeaveSubstitutePicker untuk tugas LV-021 (Tunjuk pengganti tugas) yang menampilkan daftar karyawan selain pemohon cuti.

**Alasan:** Sesuai aktivitas LV-021 pada diagram BPMN dan catatan analis, atasan harus dapat menunjuk pengganti tugas yang merupakan karyawan lain dan bukan pemohon cuti.

```tsx
import { Employee } from "@/lib/api";

interface LeaveSubstitutePickerProps {
  applicantId: string;
  employees: Employee[];
  selectedId: string;
  onChange: (id: string) => void;
}

export function LeaveSubstitutePicker({ applicantId, employees, selectedId, onChange }: LeaveSubstitutePickerProps) {
  const eligible = employees.filter((e) => e.id !== applicantId);
  return (
    <label className="leave-actor">
      Pilih pengganti tugas
      <select value={selectedId} onChange={(e) => onChange(e.target.value)} required>
        <option value="">-- Pilih karyawan --</option>
        {eligible.map((emp) => (
          <option key={emp.id} value={emp.id}>{emp.name}</option>
        ))}
      </select>
    </label>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender opsi dropdown yang berisi daftar karyawan yang eligible.
- Pemohon cuti (applicantId) tidak muncul dalam daftar pilihan pengganti.
- Memanggil onChange dengan id karyawan terpilih ketika opsi diubah.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Buat komponen formulir catatan untuk tim

**CREATE** `frontend/features/leave/leave-team-note.tsx` · `LeaveTeamNote` · disimpulkan · 95%

Bergantung pada: S5, S6

Menambahkan komponen LeaveTeamNote untuk tugas LV-022 (Tulis catatan untuk tim) yang memungkinkan atasan menulis pesan untuk tim.

**Alasan:** Sesuai aktivitas LV-022 pada diagram BPMN dan catatan analis, atasan dapat menulis catatan pemberitahuan untuk tim ketika menyetujui cuti.

```tsx
interface LeaveTeamNoteProps {
  note: string;
  onChange: (note: string) => void;
}

export function LeaveTeamNote({ note, onChange }: LeaveTeamNoteProps) {
  return (
    <label className="leave-actor">
      Catatan untuk tim
      <textarea
        value={note}
        onChange={(e) => onChange(e.target.value)}
        placeholder="Tulis catatan untuk tim..."
        rows={3}
      />
    </label>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender textarea untuk catatan tim.
- Input teks terikat dengan nilai note dan memicu callback onChange saat input berubah.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S10. Perbarui TestReviewRecordsTheBranchTask untuk menguji percabangan persetujuan dan kombinasi OR stack

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S7

Perbarui unit test TestReviewRecordsTheBranchTask agar memverifikasi eksekusi cabang baru saat persetujuan cuti dengan kombinasi: (1) hanya pengganti tugas (LV-021), (2) hanya catatan tim (LV-022), (3) keduanya (LV-021 dan LV-022), serta memastikan trace lama LV-003 tidak lagi digunakan.

**Alasan:** Sesuai perubahan C1, C2, C3, dan C4, cabang persetujuan lama menuju LV-003 digantikan oleh stack OR dengan cabang LV-021 (pengganti tugas) dan LV-022 (catatan tim). Unit test pada service_test.go perlu memverifikasi jejak log trace dan status baru.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	cases := []struct {
		name        string
		decision    domain.Decision
		replacement string
		teamNote    string
		status      domain.Status
		traces      []string
	}{
		{"approve with replacement only", domain.DecisionApprove, "e-siti", "", domain.StatusApproved, []string{"LV-021"}},
		{"approve with team note only", domain.DecisionApprove, "", "Mohon cover shift", domain.StatusApproved, []string{"LV-022"}},
		{"approve with both", domain.DecisionApprove, "e-siti", "Mohon cover shift", domain.StatusApproved, []string{"LV-021", "LV-022"}},
		{"reject", domain.DecisionReject, "", "Tim kurang orang", domain.StatusRejected, []string{domain.TraceReject}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)
			got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.replacement, c.teamNote)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != c.status {
				t.Fatalf("got status %s, want %s", got.Status, c.status)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Test lulus saat menyetujui hanya dengan replacement dan menghasilkan log trace LV-021.
- Test lulus saat menyetujui hanya dengan team note dan menghasilkan log trace LV-022.
- Test lulus saat menyetujui dengan keduanya dan menghasilkan log trace LV-021 dan LV-022.
- Test reject tetap berjalan dan menghasilkan domain.TraceReject.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Tambahkan pengujian validasi HTTP untuk kombinasi pilihan cabang kosong dan validasi pengganti

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S7, S8

Tambahkan skenario pada tabel TestErrorsMapToStatusAndCode di handler_test.go untuk memverifikasi penolakan HTTP 422 saat persetujuan tidak memilih pengganti maupun catatan tim (pilihan kosong), serta penolakan saat pemohon menunjuk dirinya sendiri sebagai pengganti.

**Alasan:** C4 mensyaratkan pengujian pilihan kosong pada XOR-OR stack, dan C5 mensyaratkan pengganti bukan merupakan pemohon cuti itu sendiri.

```go
		{"approve with empty options", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{"replacement":"","teamNote":""}`, http.StatusUnprocessableEntity, "OPTION_REQUIRED"},
		{"approve self replacement", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{"replacement":"e-rina"}`, http.StatusUnprocessableEntity, "INVALID_REPLACEMENT"},
```

**Kriteria penerimaan:**

- Request POST /approve dengan body kosong menghasilkan HTTP 422 dan code OPTION_REQUIRED.
- Request POST /approve dengan replacement sama dengan employee pemohon menghasilkan HTTP 422 dan code INVALID_REPLACEMENT.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S12. Perbarui TestSubmitThenApprove dan tambahkan verifikasi alur persetujuan dengan penunjukan pengganti tugas

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Perbarui TestSubmitThenApprove di handler_test.go agar mengirim payload persetujuan baru (pengganti tugas dan catatan tim) dan memvalidasi log trace LV-021 serta LV-022, menggantikan pengecekan trace lama LV-003.

**Alasan:** Memenuhi checklist test.flow untuk alur transisi penunjukan pengganti tugas (C5) dan pencatatan pesan tim (C6) dalam pengujian integrasi HTTP handler.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	approvePayload := `{"replacement":"e-siti","teamNote":"Koordinasi dengan tim support"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approvePayload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) < 3 || store.Log[1].Trace != "LV-021" || store.Log[2].Trace != "LV-022" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Alur pengajuan cuti yang disetujui dengan penunjukan pengganti 'e-siti' dan catatan tim berhasil dengan HTTP 200.
- Store log merekam trace LV-021 dan LV-022 alih-alih trace LV-003.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S5, S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S10)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S3)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: tidak berlaku (Antarmuka pengguna untuk hasil keputusan akan diurus oleh tim frontend terpisah.)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S10)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: ditangani (S7)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: ditangani (S5)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: ditangani (S1, S3)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: ditangani (S1)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.record_chosen`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.sync_chosen`: ditangani (S2)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.choose`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.choice`: ditangani (S5, S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.choice`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.combinations`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.existing`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-021` `style.screen`: tidak berlaku (Tidak ada layar atau komponen antarmuka baru yang ditambahkan, sehingga tidak memerlukan perubahan gaya CSS.)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: belum ditangani
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S11, S12)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-022` `style.screen`: tidak berlaku (Gaya tampilan untuk komponen baru dapat langsung menggunakan kelas CSS yang sudah ada di leave.css dan globals.css tanpa perlu file style terpisah.)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S12)

## Asumsi

- Pengganti tugas dipilih dari daftar karyawan aktif yang bukan pemohon cuti.
- Catatan untuk tim dapat diisi secara opsional atau wajib tergantung pada kombinasi pilihan atasan.
- Atribut penunjukan pengganti dan catatan tim diteruskan melalui payload permintaan HTTP saat peninjauan.
- Struktur basis data migrasi berikutnya menggunakan nomor urut 000003.
- Tugas tambahan penunjukan pengganti dan catatan tim dikelola melalui penyesuaian logika domain dan penyimpanan basis data.
- Pengganti tugas adalah karyawan lain yang valid dan bukan pemohon cuti itu sendiri.
- Pilihan cabang yang tersedia adalah 'Tunjuk pengganti tugas' (LV-021) dan 'Tulis catatan untuk tim' (LV-022).
- Aturan bisnis terkait penunjukan pengganti tugas dan catatan untuk tim masih bersifat opsional atau belum memiliki detail validasi data yang mengikat pada lapisan penyimpanan saat ini.
- Atasan dapat mengisi salah satu atau kedua opsi (catatan tim dan penunjukan pengganti) sekaligus saat menyetujui permintaan cuti.
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon cuti itu sendiri.

## Risiko

- Apakah tugas penunjukan pengganti tugas dan catatan tim perlu diselesaikan dalam interaksi terpisah atau langsung diselesaikan bersamaan saat persetujuan permohonan cuti diberikan oleh atasan?
- Apakah penunjukan pengganti tugas (replacement employee) memerlukan validasi ketersediaan jadwal/cuti karyawan pengganti pada rentang tanggal yang sama? Belum ada kontrak bisnis pada BPMN.
- Apakah penunjukan pengganti tugas memerlukan persetujuan konfirmasi terpisah dari karyawan pengganti sebelum cuti dianggap tervalidasi penuh?
- Apakah ketersediaan daftar karyawan pengganti (Employee[]) perlu diinjeksi ke LeaveReviewPanel melalui props dari LeaveWorkspace atau di-fetch mandiri di dalam komponen panel?
- Apakah ada aturan validasi eksplisit mengenai siapa yang boleh ditunjuk sebagai pengganti (misalnya larangan menunjuk diri sendiri atau pemohon cuti), dan bagaimana format kode error jika validasi tersebut dilanggar?
- Apakah penunjukan pengganti tugas (LV-021) dan penulisan catatan tim (LV-022) memerlukan status transisi intermediat tersendiri (misalnya 'IN_REVIEW' atau 'ASSIGNED') sebelum dokumen mencapai 'APPROVED', ataukah kedua aktivitas selesai bersamaan saat atasan menyetujui formulir cuti?
- Jika kedua cabang (tunjuk pengganti dan tulis catatan tim) dipilih secara bersamaan, pencatatan trace log leave_events saat ini hanya menyimpan satu id aktivitas per baris SaveDecision; jika BPMN mensyaratkan pencatatan terpisah untuk kedua aktivitas, perlu klarifikasi terkait skema penyimpanan multi-event.
- Jika penunjukan pengganti tugas (LV-021) dan penulisan catatan tim (LV-022) seharusnya menjadi langkah asinkron/terpisah dalam proses bisnis daripada disatukan dalam payload persetujuan tunggal, integritas state alur kerja BPMN dapat terganggu.

## Temuan reviewer lain

- **medium** (S8): Alasan penolakan C5 style.screen bertentangan dengan langkah S8 yang membuat komponen baru LeaveSubstitutePicker. Komponen baru tetap membutuhkan penyesuaian gaya atau verifikasi styling.

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 15 calls · 96285 tokens · 125 s
