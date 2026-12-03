# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 13:30 UTC

## Ringkasan

Rencana ini memperbarui alur persetujuan cuti dengan menambahkan pilihan penunjukan pengganti tugas dan/atau catatan untuk tim saat cuti disetujui, menggantikan cabang pencatatan langsung sebelumnya. Perubahan mencakup penambahan kolom database, pembaruan domain model, layer usecase dan HTTP handler, serta komponen antarmuka pengguna.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible stack task: when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimanakah penyimpanan data pengganti tugas direpresentasikan di dalam tabel basis data leave_requests?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas pada tabel leave_requests atau leave_events di database jika belum didefinisikan dalam migrasi baru?
- **Perlu dikonfirmasi**: Apakah tugas pengganti tugas dan catatan untuk tim diwajibkan secara paralel atau alternatif ketika persetujuan dilakukan?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi ketika atasan memilih opsi ada_pengganti pada gateway or?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas pada tabel leave_requests?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas di dalam tabel leave_requests apakah memerlukan kolom terpisah?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi jika opsi pengganti dipilih pada gerbang OR?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S10 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1, S2 | S4, S5, S6 | S7, S8 | S10 |
| Tinjau permintaan cuti · `REMOVE_BRANCH` | S1, S2 | S4, S6 | S8 | S11 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S11 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9 | S10 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom substitute_id dan team_note serta constraint pendukung pada tabel leave_requests

**CREATE** `backend/migrations/000003_substitute_and_notes.up.sql` · disimpulkan · 100%

Membuat file migrasi up 000003_substitute_and_notes.up.sql untuk menambahkan kolom substitute_id (merujuk ke employees.id) dan team_note pada tabel leave_requests, serta menambahkan foreign key dan constraint yang memastikan substitute_id bukan pemohon cuti.

**Alasan:** Sesuai aturan bahwa file migrasi lama yang sudah dijalankan tidak boleh diubah (000001), maka perubahan skema untuk C1, C4, dan C5 ditampung dalam migrasi baru bernomor 000003.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_substitute_not_employee CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_substitute_and_notes.up.sql berhasil dieksekusi tanpa error.
- Kolom substitute_id dan team_note muncul pada tabel leave_requests.
- Constraint check_substitute_not_employee mencegah substitute_id sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Hapus kolom substitute_id dan team_note serta constraint dari tabel leave_requests

**CREATE** `backend/migrations/000003_substitute_and_notes.down.sql` · disimpulkan · 100%

Membuat file migrasi down 000003_substitute_and_notes.down.sql untuk mengembalikan perubahan skema tabel leave_requests bila terjadi rollback.

**Alasan:** Setiap file migrasi up memerlukan pasangan down.sql agar dapat di-rollback dengan bersih.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_substitute_not_employee,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS team_note;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error.
- Kolom substitute_id, team_note, dan constraint check_substitute_not_employee terhapus dari tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui SaveDecision untuk menyimpan substitute_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Ubah query UPDATE dan pemanggilan parameter di method SaveDecision pada Store postgres agar menyimpan nilai substitute_id dan team_note ke database saat keputusan cuti disetujui.

**Alasan:** Ketika permintaan cuti disetujui, data penunjukan pengganti tugas dan/atau catatan tim harus disimpan bersama keputusan atasan.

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

- Fungsi SaveDecision menyimpan field substitute_id dan team_note ke baris tabel leave_requests.
- Operasi tetap menjaga status guard status = 'SUBMITTED' untuk mencegah double decision.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui fungsi Decide dan domain rules untuk pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui tipe domain dan fungsi Decide untuk menerima opsi penunjukan pengganti tugas (replacementID) dan catatan tim (teamNote). Tambahkan validasi sesuai aturan gateway GW-LV-PILIH-SPLIT: saat disetujui (DecisionApprove), minimal salah satu dari pengganti tugas atau catatan tim harus diisi, dan pengganti tugas tidak boleh pemohon cuti itu sendiri. Perbarui trace task dan error terkait.

**Alasan:** Sesuai perubahan C1, C2, C3, C4, dan C5, cabang persetujuan lama digantikan oleh alur penunjukan pengganti (LV-021) dan/atau catatan tim (LV-022) dengan guard minimal salah satu terpenuhi serta pengganti bukan pemohon.

```go
var (
	ErrSelfReplacement = errors.New("replacement cannot be requester")
	ErrApprovalDetailsRequired = errors.New("replacement or team note is required")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note, replacementID, teamNote string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if req.EmployeeID == reviewer.ID {
		return LeaveRequest{}, ErrSelfReview
	}
	if req.Status != StatusSubmitted {
		return LeaveRequest{}, ErrNotPending
	}
	replacementID = strings.TrimSpace(replacementID)
	teamNote = strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		if replacementID == "" && teamNote == "" {
			return LeaveRequest{}, ErrApprovalDetailsRequired
		}
		if replacementID != "" && replacementID == req.EmployeeID {
			return LeaveRequest{}, ErrSelfReplacement
		}
		next.Status = StatusApproved
		next.ReplacementID = replacementID
		next.TeamNote = teamNote
	case DecisionReject:
		note = strings.TrimSpace(note)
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

- Decide mengembalikan ErrApprovalDetailsRequired jika DecisionApprove dipanggil tanpa replacementID dan teamNote.
- Decide mengembalikan ErrSelfReplacement jika replacementID sama dengan EmployeeID pemohon.
- Decide berhasil dan menyetel StatusApproved beserta ReplacementID dan/atau TeamNote jika validasi terpenuhi.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui signature Service.Review untuk menyertakan input penunjukan pengganti dan catatan tim

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Sesuaikan metode Service.Review agar menerima parameter replacementID dan teamNote, lalu validasi keberadaan replacement employee jika replacementID diberikan sebelum memanggil domain.Decide.

**Alasan:** Service bertindak sebagai penghubung usecase yang memuat entitas dan memanggil domain logic sesuai trace task proses baru.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note, replacementID, teamNote string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if replacementID != "" {
		if _, err := s.Store.Employee(ctx, replacementID); err != nil {
			return domain.LeaveRequest{}, err
		}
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

- Service.Review memeriksa keberadaan pengganti tugas via s.Store.Employee bila replacementID tidak kosong.
- Service.Review memanggil domain.Decide dengan argumen tambahan replacementID dan teamNote dan menyimpan hasil keputusannya.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Sesuaikan handler HTTP review dan approve untuk memproses pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Perbarui struct reviewInput pada HTTP adapter untuk menyertakan ReplacementID dan TeamNote. Sesuaikan fungsi review() agar meneruskan nilai-nilai ini ke h.Service.Review().

**Alasan:** API HTTP harus menerima payload persetujuan baru dari client yang mencakup data pengganti tugas dan/atau catatan tim.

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
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note, in.ReplacementID, in.TeamNote)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Endpoint POST persetujuan / review berhasil mengurai replacementId dan teamNote dari request body JSON.
- Error domain seperti ErrApprovalDetailsRequired atau ErrSelfReplacement menghasilkan HTTP response error yang sesuai via fail().

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S7. Perbarui fungsi API client approveLeaveRequest untuk mengirim opsi pengganti tugas dan catatan tim

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 90%

Bergantung pada: S4, S5

Perbarui interface input persetujuan dan perbarui pemanggilan HTTP request di approveLeaveRequest agar dapat mengirim parameter replacementId dan teamNote ke endpoint /leave-requests/${id}/approve.

**Alasan:** Frontend client API perlu mengirim field penunjukan pengganti tugas dan catatan tim sesuai perubahan endpoint persetujuan.

```typescript
export interface ApproveLeaveInput {
  note?: string;
  replacementId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch */
export function approveLeaveRequest(actorId: string, id: string, input: ApproveLeaveInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- approveLeaveRequest mengirim method POST ke `/leave-requests/${id}/approve` dengan body memuat replacementId dan teamNote.
- Tipe ApproveLeaveInput memungkinkan pengisian note, replacementId, dan teamNote secara opsional di tingkat TypeScript.

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui form persetujuan cuti dengan pemilihan pengganti dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Menyesuaikan komponen review cuti agar menerima daftar karyawan (employees) untuk memilih pengganti (bukan pemohon), menyediakan input catatan untuk tim, serta memvalidasi aturan bisnis bahwa saat menyetujui, atasan harus menunjuk pengganti, menulis catatan untuk tim, atau keduanya (minimal salah satu).

**Alasan:** Sesuai perubahan C1, C2, C3, dan C4, aksi persetujuan lama digantikan alur persetujuan baru yang memerlukan penunjukan pengganti tugas (LV-021) dan/atau catatan untuk tim (LV-022) dengan validasi minimal salah satu terisi dan pengganti bukan pemohon.

```tsx
interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onDecided: (updated: LeaveRequest) => void;
}

function ReviewItem({ actorId, request, employees, onDecided }: ReviewItemProps) {
  const [substituteId, setSubstituteId] = useState('');
  const [teamNote, setTeamNote] = useState('');
  const [error, setError] = useState<string | null>(null);
  const candidateSubstitutes = employees.filter((e) => e.id !== request.employeeId);

  async function handleApprove() {
    if (!substituteId && !teamNote.trim()) {
      setError('Pilih pengganti, tulis catatan tim, atau keduanya.');
      return;
    }
    try {
      const updated = await approveLeaveRequest(actorId, request.id, {
        substituteId: substituteId || undefined,
        teamNote: teamNote.trim() || undefined,
      });
      onDecided(updated);
    } catch (e) {
      setError('Gagal memproses persetujuan cuti.');
    }
  }
  // render substitute select, teamNote textarea, and approve/reject actions
}
```

**Kriteria penerimaan:**

- Tombol persetujuan memvalidasi bahwa minimal salah satu dari 'substituteId' atau 'teamNote' terisi.
- Dropdown pengganti tugas tidak menampilkan pemohon cuti.
- Pemanggilan fungsi approveLeaveRequest menyertakan parameter substituteId dan/atau teamNote sesuai input atasan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S9. Teruskan daftar karyawan ke LeaveReviewPanel di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Memperbarui pemanggilan LeaveReviewPanel di dalam LeaveWorkspace dengan mengoper properti employees agar panel peninjauan memiliki data karyawan lain untuk dipilih sebagai pengganti tugas.

**Alasan:** LeaveWorkspace telah memuat data seluruh karyawan melalui listEmployees(), sehingga data ini perlu diteruskan ke LeaveReviewPanel untuk memfasilitasi penunjukan pengganti tugas dan catatan tim.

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

- Komponen LeaveReviewPanel menerima prop employees dari state employees di LeaveWorkspace.
- Setelah keputusan persetujuan selesai dibuat, fungsi reload dipanggil untuk menyegarkan daftar permintaan cuti.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S10. Perbarui unit test review untuk mencakup cabang baru dan trace gateway persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Sesuaikan TestReviewRecordsTheBranchTask untuk memvalidasi cabang persetujuan baru dengan opsi penunjukan pengganti tugas (LV-021), penulisan catatan tim (LV-022), atau keduanya, serta pastikan validasi aturan minimal salah satu terpenuhi.

**Alasan:** Perubahan alur C1, C2, dan C5 menggantikan cabang approval lama dan menambahkan gateway OR yang memerlukan trace tugas baru (LV-021 dan LV-022) saat permintaan cuti disetujui.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	cases := []struct {
		decision domain.Decision
		note     string
		delegate string
		teamNote string
		wantTraces []string
	}{
		{domain.DecisionApprove, "", "e-dimas", "", []string{"LV-021"}},
		{domain.DecisionApprove, "", "", "Harap backup tiket", []string{"LV-022"}},
		{domain.DecisionApprove, "", "e-dimas", "Harap backup tiket", []string{"LV-021", "LV-022"}},
		{domain.DecisionReject, "Kurang personil", "", "", []string{domain.TraceReject}},
	}
	for _, c := range cases {
		// eksekusi svc.Review dan verifikasi store.Log sesuai wantTraces
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask mencakup skenario approval hanya pengganti tugas (LV-021)
- TestReviewRecordsTheBranchTask mencakup skenario approval hanya catatan tim (LV-022)
- TestReviewRecordsTheBranchTask mencakup skenario approval dengan kedua opsi (LV-021 dan LV-022)
- Skenario approval tanpa pengganti maupun catatan tim menghasilkan error validasi

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Perbarui integrasi handler test untuk payload approval baru dan penghapusan cabang lama

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui TestSubmitThenApprove dan panggilan approve di handler_test.go agar mengirimkan payload persetujuan baru (misalnya delegate atau teamNote) dan memverifikasi trace task baru alih-alih trace LV-003 yang telah dihapus.

**Alasan:** Perubahan C3 menghapus cabang LV-003 dan C4 mewajibkan penunjukan pengganti atau catatan tim pada endpoint approve.

```go
code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"replacementId":"e-dimas","teamNote":"Tolong backup sprint"}`)
if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
	t.Fatalf("approve: %d %v", code, body)
}
if len(store.Log) < 2 || store.Log[1].Trace != "LV-021" {
	t.Fatalf("unexpected events: %+v", store.Log)
}
```

**Kriteria penerimaan:**

- Panggilan endpoint POST /api/v1/leave-requests/:id/approve menyertakan pengganti atau catatan tim valid dan mengembalikan status 200 OK
- Pemberian approval tidak lagi memicu trace LV-003 pada store.Log
- TestDecidingTwiceIsAConflict tetap berjalan dengan format request baru untuk langkah approval

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S10)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S10)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: ditangani (S8)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: ditangani (S6)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: ditangani (S4)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: ditangani (S1, S2)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: ditangani (S11)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-021` `style.screen`: tidak berlaku (Styling yang ada sudah menggunakan kelas CSS yang memadai dan konsisten dengan komponen form dan panel yang ada.)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-022` `style.screen`: tidak berlaku (Komponen dan token CSS yang ada sudah mencukupi untuk mendukung elemen antarmuka baru tanpa memerlukan modifikasi berkas gaya tambahan.)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S10)

## Asumsi

- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon.
- Catatan untuk tim dapat diisi bersamaan atau terpisah dengan penunjukan pengganti saat cuti disetujui.
- Pengganti tugas dipilih dari daftar karyawan aktif yang bukan merupakan pemohon cuti.
- Atasan dapat memilih salah satu atau kedua opsi (penunjukan pengganti dan catatan tim) saat menyetujui cuti.
- Perubahan alur proses bisnis mengikuti spesifikasi dari catatan diagram dan tidak mengubah peran dasar atasan dan karyawan.
- Catatan untuk tim bersifat opsional tetapi harus diisi jika jalur tersebut dipilih.
- Pengganti tugas dipilih dari daftar karyawan yang bukan pemohon cuti.

## Risiko

- Apakah keputusan 'APPROVED' harus mewajibkan setidaknya salah satu dari substitute_id atau team_note terisi pada level CHECK constraint database, ataukah cukup divalidasi di layer usecase / domain service?
- Apakah ada validasi kualifikasi atau status aktif tertentu untuk karyawan yang dipilih sebagai pengganti tugas selain bukan pemohon cuti itu sendiri?
- Perlu kepastian apakah aturan pengganti tugas yang tidak boleh sama dengan pemohon (e-rina) divalidasi dengan kode HTTP 422 atau 400.
- Jika data karyawan (employees) berukuran sangat besar, pengiriman seluruh daftar karyawan langsung ke UI tanpa pagination atau pencarian dapat mempengaruhi performa.

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 10 calls · 60292 tokens · 102 s
