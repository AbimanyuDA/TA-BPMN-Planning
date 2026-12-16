# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:48 UTC

## Ringkasan

Rencana ini memperbarui alur persetujuan cuti dengan menambahkan pilihan penunjukan pengganti tugas dan/atau penulisan catatan tim sebelum cuti disetujui, mencakup migrasi basis data, domain logic, handler API, penyesuaian UI panel peninjauan, serta pengujian di backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible stack task: when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data penunjuk pengganti tugas dan catatan tim pada database jika keduanya diisi sekaligus?
- **Perlu dikonfirmasi**: Apakah penunjukkan pengganti tugas bersifat wajib jika opsi ada_pengganti dipilih, atau boleh dikosongkan?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi validasi input teks untuk pengganti tugas dan catatan tim pada saat proses persetujuan cuti dilakukan?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi jika opsi ada_pengganti dipilih, atau dibiarkan opsional?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas pada basis data (apakah ID karyawan pengganti disimpan sebagai kolom terpisah)?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas memerlukan penyimpanan ID pengganti ke dalam kolom terpisah pada tabel leave_requests?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S8 | S11 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1, S2 | S3, S4, S5, S6 | S8 | S11 |
| Tinjau permintaan cuti · `REMOVE_BRANCH` | S1, S2 | S3, S4, S6 | S8 | S12 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10 | S11, S12, S13 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10 | S11, S12, S13 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk pengganti tugas dan catatan tim

**CREATE** `backend/migrations/000003_add_substitute_and_team_notes.up.sql` · disimpulkan · 95%

Menambahkan kolom substitute_id dan team_note pada tabel leave_requests, membuat foreign key ke tabel employees untuk substitute_id, serta menambahkan constraint check_substitute_not_requester untuk memastikan pengganti bukan pemohon. Selain itu menambahkan constraint check_approval_branch_requirements guna memvalidasi bahwa saat status APPROVED setidaknya salah satu dari substitute_id atau team_note terisi.

**Alasan:** Sesuai keputusan BPMN pada aktivitas LV-021 dan LV-022 serta gateway keputusan C2, persetujuan membutuhkan setidaknya pengganti tugas, catatan tim, atau keduanya, dan pengganti harus karyawan lain.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests
    ADD CONSTRAINT check_substitute_not_requester
    CHECK (substitute_id IS NULL OR substitute_id <> employee_id);

ALTER TABLE leave_requests
    ADD CONSTRAINT check_approval_branch_requirements
    CHECK (status <> 'APPROVED' OR (substitute_id IS NOT NULL OR team_note <> ''));
```

**Kriteria penerimaan:**

- Kolom substitute_id dan team_note berhasil ditambahkan ke leave_requests.
- Constraint check_substitute_not_requester menolak jika substitute_id sama dengan employee_id.
- Constraint check_approval_branch_requirements memastikan baris dengan status APPROVED memiliki substitute_id IS NOT NULL atau team_note <> ''.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Buat migrasi rollback untuk kolom substitute dan team_note

**CREATE** `backend/migrations/000003_add_substitute_and_team_notes.down.sql` · disimpulkan · 95%

Menghapus constraint check_approval_branch_requirements, check_substitute_not_requester, serta kolom substitute_id dan team_note dari tabel leave_requests jika migrasi dibatalkan.

**Alasan:** Menyediakan rollback yang bersih untuk membatalkan perubahan migrasi skema 000003.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_approval_branch_requirements,
    DROP CONSTRAINT IF EXISTS check_substitute_not_requester;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS team_note;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error.
- Kolom substitute_id, team_note, dan constraint terkait terhapus dari tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui SaveDecision untuk menyimpan substitute_id dan team_note serta menjaga status transisi

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Memperbarui query SQL UPDATE pada fungsi SaveDecision di Store postgres untuk memasukkan nilai req.SubstituteID dan req.TeamNote ke dalam kolom substitute_id dan team_note pada tabel leave_requests, serta memvalidasi guard status = 'SUBMITTED' saat transisi status dokumen menjadi APPROVED atau REJECTED.

**Alasan:** Sesuai perubahan C1, C3, C4, dan C5, saat atasan menyetujui permintaan cuti dan menunjuk pengganti (LV-021) atau menulis catatan tim (LV-022), data tersebut harus disimpan secara atomik pada database bersama transisi status dan pencatatan event.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    substitute_id = $6, team_note = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.SubstituteID, req.TeamNote)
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

- Fungsi SaveDecision menyimpan substitute_id dan team_note ke database.
- UPDATE gagal dan mengembalikan domain.ErrConflict jika status permintaan bukan 'SUBMITTED'.
- Pencatatan event pada leave_events memuat status dan trace yang tepat.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui logika Decide pada domain cuti untuk menangani penunjukan pengganti dan catatan tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan parameter pengganti (replacementID) dan catatan tim (teamNote), serta memvalidasi aturan: saat menyetujui, atasan harus menunjuk pengganti, menulis catatan tim, atau keduanya (minimal salah satu). Pengganti tidak boleh merupakan pemohon cuti itu sendiri. Trace ID untuk tugas tunjuk pengganti (LV-021) dan tulis catatan tim (LV-022) ditambahkan.

**Alasan:** Sesuai keputusan C1, C2, C3, C4, dan C5 serta diagram alir baru, persetujuan cuti tidak lagi langsung ke pencatatan cuti disetujui tanpa tugas percabangan baru. Diperlukan penunjukan pengganti tugas (LV-021) dan/atau catatan tim (LV-022), dengan guard pengganti bukan pemohon.

```go
const (
	TraceAssignReplacement = "LV-021"
	TraceWriteTeamNote      = "LV-022"
)

var (
	ErrInvalidReplacement = errors.New("replacement cannot be the requester")
	ErrApprovalActionRequired = errors.New("replacement or team note is required")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, replacementID, teamNote string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == reviewer.ID { return LeaveRequest{}, ErrSelfReview }
	if req.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	note = strings.TrimSpace(note)
	replacementID = strings.TrimSpace(replacementID)
	teamNote = strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		if replacementID == "" && teamNote == "" { return LeaveRequest{}, ErrApprovalActionRequired }
		if replacementID != "" && replacementID == req.EmployeeID { return LeaveRequest{}, ErrInvalidReplacement }
		next.Status = StatusApproved
	case DecisionReject:
		if note == "" { return LeaveRequest{}, ErrNoteRequired }
		next.Status = StatusRejected
	default: return LeaveRequest{}, ErrUnknownDecision
	}
	decided := now
	next.ReviewerID = reviewer.ID
	next.ReviewNote = note
	next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- Fungsi Decide mengembalikan error ErrApprovalActionRequired jika keputusan DecisionApprove tanpa pengganti dan tanpa catatan tim.
- Fungsi Decide mengembalikan error ErrInvalidReplacement jika replacementID sama dengan pemohon (req.EmployeeID).
- Fungsi Decide mengizinkan persetujuan jika minimal ada salah satu dari replacementID atau teamNote.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui Service.Review untuk mencatat jejak tugas pengganti dan catatan tim

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menyesuaikan method Review pada Service agar menerima parameter pengganti tugas (replacementID) dan catatan tim (teamNote), serta memvalidasi dan menyimpan jejak trace yang sesuai ke store.

**Alasan:** Sesuai alur C1, C2, C4, dan C5, usecase application bertindak sebagai orkestrator yang mengeksekusi domain.Decide dan menyimpan keputusan beserta trace event yang relevan ke database.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note, replacementID, teamNote string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	decided, err := domain.Decide(req, reviewer, decision, note, replacementID, teamNote, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	trace := decision.Trace()
	if decision == domain.DecisionApprove {
		if replacementID != "" {
			trace = domain.TraceAssignReplacement
		} else if teamNote != "" {
			trace = domain.TraceWriteTeamNote
		}
	}
	if err := s.Store.SaveDecision(ctx, decided, trace); err != nil { return domain.LeaveRequest{}, err }
	return decided, nil
}
```

**Kriteria penerimaan:**

- Method Service.Review berhasil menerima parameter replacementID dan teamNote.
- Method memanggil domain.Decide dengan argumen yang diperbarui dan menyimpan trace persetujuan/percabangan baru.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui handler HTTP review dan reviewInput untuk menerima pengganti dan catatan tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan field ReplacementID dan TeamNote pada struct reviewInput, serta meneruskannya dari method review ke Service.Review.

**Alasan:** Mendukung penerimaan payload keputusan persetujuan dari klien dengan opsi penunjukan pengganti tugas dan/atau catatan untuk tim sesuai perubahan kontrak endpoint C1, C2, C3, C4, dan C5.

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

- Handler membaca input JSON replacementId dan teamNote.
- Pemanggilan Service.Review menyertakan replacementId dan teamNote.
- Endpoint POST persetujuan cuti merespons 200 OK dengan data cuti yang disetujui ketika payload valid.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui klien approveLeaveRequest untuk mengirimkan pengganti tugas dan catatan tim

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4, S5

Menambahkan opsi ApproveLeaveRequestInput yang memuat replacementId dan teamNote opsional ke fungsi approveLeaveRequest pada klien frontend.

**Alasan:** Sesuai keputusan analis untuk C4 dan C5, frontend perlu mengirimkan parameter pengganti tugas dan catatan tim saat memanggil endpoint persetujuan cuti.

```tsx
export interface ApproveLeaveRequestInput {
  note?: string;
  replacementId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch (LV-021 / LV-022) */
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

- Fungsi approveLeaveRequest menerima payload opsional ApproveLeaveRequestInput.
- Request POST ke `/leave-requests/${id}/approve` menyertakan JSON body dengan replacementId dan/atau teamNote jika disediakan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Perbarui form peninjauan cuti dengan menghapus persetujuan langsung dan menambahkan input pengganti tugas serta catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Modifikasi komponen LeaveReviewPanel dan ReviewItem untuk menghapus alur persetujuan langsung (C3) dan menggantikannya dengan input penunjukan pengganti tugas (LV-021) dan/atau penulisan catatan untuk tim (LV-022) saat menyetujui. Atasan wajib mengisi setidaknya salah satu opsi (pengganti atau catatan tim), dan pengganti tidak boleh merupakan pemohon cuti itu sendiri.

**Alasan:** Sesuai BPMN, opsi persetujuan langsung tanpa pengganti/catatan dihapus (C3) dan dialihkan ke percabangan penunjukan pengganti tugas atau catatan untuk tim (C1, C2, C4, C5).

```tsx
export function ReviewItem({ actorId, request, employees = [], onDecided }: ReviewItemProps) {
  const [replacementId, setReplacementId] = useState('');
  const [teamNote, setTeamNote] = useState('');
  const [error, setError] = useState<string | null>(null);

  const eligibleEmployees = employees.filter((e) => e.id !== request.employeeId);

  async function handleApprove() {
    if (!replacementId && !teamNote.trim()) {
      setError('Pilih pengganti, tulis catatan tim, atau keduanya.');
      return;
    }
    try {
      await approveLeaveRequest(actorId, request.id, {
        replacementId: replacementId || undefined,
        teamNote: teamNote.trim() || undefined,
      });
      onDecided();
    } catch (err) {
      setError('Gagal menyetujui permintaan cuti.');
    }
  }
  // JSX: render select eligibleEmployees, textarea teamNote, reject button, and approve button
}
```

**Kriteria penerimaan:**

- Tombol persetujuan langsung tanpa payload pengganti/catatan dihapus.
- Dropdown pengganti tugas tidak menampilkan nama pemohon cuti.
- Menampilkan pesan validasi jika atasan mencoba menyetujui tanpa memilih pengganti dan tanpa menulis catatan tim.
- Pemanggilan API approveLeaveRequest mengirimkan replacementId dan/atau teamNote saat berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Salurkan daftar karyawan ke LeaveReviewPanel di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Teruskan prop daftar karyawan (employees) dari state yang ada pada komponen LeaveWorkspace ke LeaveReviewPanel agar daftar karyawan dapat digunakan dalam dropdown pemilihan pengganti tugas.

**Alasan:** LeaveReviewPanel memerlukan daftar karyawan yang tersedia untuk memfilter karyawan yang berhak menjadi pengganti tugas (bukan pemohon).

```tsx
{
  manager && (
    <LeaveReviewPanel
      actorId={actorId}
      requests={requests}
      employees={employees}
      onDecided={reload}
    />
  )
}
```

**Kriteria penerimaan:**

- LeaveReviewPanel menerima prop employees dari LeaveWorkspace.
- Data karyawan yang dimuat dari listEmployees() diteruskan tanpa error.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S10. Tambahkan aturan CSS untuk kontrol persetujuan pengganti dan catatan tim pada panel peninjauan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Menambahkan kelas CSS leave-review__approval-fields, leave-review__error, serta pengaturan tata letak select dan textarea pada kartu peninjauan cuti dengan memanfaatkan variabel desain dari globals.css.

**Alasan:** Dibutuhkan styling untuk field input pengganti tugas dan catatan tim agar tampil rapi dan konsisten dengan antarmuka yang ada.

```css
.leave-review__approval-fields {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--color-line);
}

.leave-review__approval-fields label {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}

.leave-review__error {
  color: var(--color-rejected);
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Elemen input pengganti dan textarea catatan tim tersusun dengan rapi dan berjarak sesuai token --space dan --color-line.
- Pesan error validasi menggunakan token warna --color-rejected.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S11. Perbarui TestReviewRecordsTheBranchTask untuk menguji percabangan pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Ubah skenario test table pada TestReviewRecordsTheBranchTask untuk memvalidasi pemanggilan Review dengan opsi penunjukan pengganti tugas (LV-021), catatan tim (LV-022), maupun keduanya, serta memverifikasi penolakan saat kedua opsi kosong atau saat pengganti adalah pemohon sendiri.

**Alasan:** Sesuai perubahan C1, C2, C4, dan C5, persetujuan cuti kini melalui split gateway menuju LV-021 dan/atau LV-022, dengan minimal salah satu dipilih dan pengganti bukan pemohon.

```go
for _, c := range []struct {
	decision domain.Decision
	note     string
	replacement string
	teamNote    string
	wantErr     bool
	status   domain.Status
	traces   []string
}{
	{domain.DecisionApprove, "", "e-dimas", "", false, domain.StatusApproved, []string{"LV-021"}},
	{domain.DecisionApprove, "", "", "Tolong cover sprint", false, domain.StatusApproved, []string{"LV-022"}},
	{domain.DecisionApprove, "", "e-dimas", "Catatan tim", false, domain.StatusApproved, []string{"LV-021", "LV-022"}},
	{domain.DecisionApprove, "", "", "", true, "", nil}, // edge: minimal salah satu
	{domain.DecisionApprove, "", "e-rina", "", true, "", nil}, // pengganti adalah pemohon
	{domain.DecisionReject, "Kurang orang", "", "", false, domain.StatusRejected, []string{domain.TraceReject}},
} {
	// jalankan svc.Review dan verifikasi status & event trace log
}
```

**Kriteria penerimaan:**

- Test berhasil memverifikasi trace task pengganti (LV-021) jika ada_pengganti bernilai true.
- Test berhasil memverifikasi trace task catatan tim (LV-022) jika ada_catatan_tim bernilai true.
- Test menghasilkan error saat persetujuan tidak menyertakan pengganti maupun catatan tim, atau saat pengganti sama dengan pemohon.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S12. Perbarui handler_test.go untuk pengujian payload baru pada endpoint approve

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Sesuaikan pengujian TestSubmitThenApprove dan TestErrorsMapToStatusAndCode pada handler_test.go agar menyertakan payload approval baru (replacementId dan/atau teamNote) dan memvalidasi respons penolakan validasi payload.

**Alasan:** Perubahan C3 menghapus branch approve lama tanpa payload, sedangkan C4 dan C5 mewajibkan data penunjukan pengganti tugas atau catatan tim.

```go
	cases := []struct {
		name, method, path, actor, body string
		status                          int
		code                            string
	}{
		{"approve without replacement and note", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{}`, http.StatusUnprocessableEntity, "VALIDATION_ERROR"},
		{"approve with self replacement", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{"replacementId":"e-rina"}`, http.StatusUnprocessableEntity, "INVALID_REPLACEMENT"},
		// existing test cases...
	}
```

**Kriteria penerimaan:**

- Handler mengembalikan error 422 Unprocessable Entity saat persetujuan dikirim tanpa replacementId dan teamNote.
- Handler mengembalikan error 422 Unprocessable Entity saat replacementId sama dengan pemohon cuti.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S13. Perbarui pengujian UI LeaveReviewPanel untuk input pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Modifikasi dan tambahkan test case pada LeaveReviewPanel untuk memverifikasi penampilan field input penunjukan pengganti dan catatan tim, validasi saat keduanya kosong, serta parameter yang dikirim ke approveLeaveRequest saat disetujui.

**Alasan:** Sesuai perubahan C4 dan C5, atasan kini wajib memilih penunjukan pengganti tugas, mengisi catatan tim, atau keduanya ketika menyetujui permintaan cuti.

```tsx
  it("approves with replacement and team note", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    await userEvent.type(screen.getByLabelText("Pengganti Tugas"), "e-dimas");
    await userEvent.type(screen.getByLabelText("Catatan Tim"), "Mohon backup tiket dukungan");
    await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

    expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
      replacementId: "e-dimas",
      teamNote: "Mohon backup tiket dukungan",
    });
    expect(onDecided).toHaveBeenCalled();
  });

  it("validates that at least replacement or team note is provided", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest");
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);

    await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
    expect(screen.getByText("Pilih pengganti atau isi catatan untuk tim.")).toBeInTheDocument();
    expect(approve).not.toHaveBeenCalled();
  });
```

**Kriteria penerimaan:**

- Uji coba memverifikasi form gagal submit jika pengganti dan catatan tim sama-sama tidak diisi.
- Uji coba memverifikasi data pengganti dan catatan tim dikirim dengan benar ke fungsi API saat disetujui.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S11)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S3, S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S11)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: ditangani (S8)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: ditangani (S6)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: ditangani (S1, S3, S4)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: ditangani (S1, S2)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: ditangani (S12)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-021` `style.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `api.errors`: tidak berlaku (Validasi error yang ada sudah mencakup kondisi konflik dan penolakan pada level service/handler tanpa perlu error code baru.)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: tidak berlaku (Label status pada daftar cuti tidak mengalami penambahan status baru, hanya penambahan detail atribut penugasan.)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S11, S12, S13)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S13)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-022` `style.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.errors`: tidak berlaku (Validasi error yang diperlukan sudah ditangani oleh penanganan error yang ada di handler dan domain.)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: tidak berlaku (Tidak ada penambahan status baru karena perubahan hanya berupa penambahan tugas dalam bentuk catatan dan penunjukan pengganti pada status disetujui.)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S11, S12, S13)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S13)

## Asumsi

- Pengganti tugas disimpan sebagai ID karyawan atau string referensi pada data permintaan cuti.
- Catatan tim disimpan sebagai string teks pada data permintaan cuti.
- Pengganti tugas disimpan sebagai ID karyawan lain pada data leave_request.
- Catatan untuk tim disimpan sebagai string teks pada data leave_request.
- Perubahan alur proses mengikuti aturan bahwa atasan harus menunjuk pengganti tugas, menulis catatan untuk tim, atau keduanya saat menyetujui cuti.
- Struktur basis data untuk riwayat kejadian (leave_events) dan tabel utama disesuaikan melalui migrasi baru.
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon.
- Catatan untuk tim dan penunjukan pengganti dapat diisi secara opsional atau salah satu sesuai aturan OR gateway.
- Pengganti tugas dipilih dari daftar karyawan yang bukan pemohon cuti sesuai catatan pada diagram.
- Atasan dapat mengisi salah satu atau kedua opsi (catatan tim dan pengganti tugas) sesuai aturan OR gateway.

## Risiko

- Apakah ada kondisi di mana data cuti yang sudah berstatus APPROVED sebelum migrasi memerlukan nilai default khusus untuk substitute_id atau team_note?
- Apakah validasi 'paling tidak salah satu antara ada_pengganti atau ada_catatan_tim' harus ditegakkan melalui CHECK constraint di level basis data PostgreSQL atau cukup diatur pada level domain/usecase?
- Apakah jika kedua opsi (pengganti dan catatan tim) diisi bersamaan, event trace di leave_events perlu mencatat kedua event LV-021 dan LV-022 sekaligus atau cukup salah satu sebagai representasi utama?
- Apakah catatan untuk tim (LV-022) dan informasi pengganti (LV-021) nantinya perlu ditampilkan pada tabel riwayat cuti (LeaveList) untuk semua rekan tim atau hanya atasan/pemohon?
- Apakah ada kondisi di mana data permintaan cuti lama yang berstatus APPROVED tanpa substitute_id dan team_note perlu dimigrasikan sebelum constraint CHECK diberlakukan?
- Apakah ada batasan karakter maksimal untuk catatan tim yang diisi oleh atasan?
- Apakah karyawan pengganti tugas harus berada di dalam tim atau departemen yang sama dengan pemohon?
- Adanya constraint basis data baru (check_approval_branch_requirements) berpotensi memengaruhi data historis atau operasi pengujian lama jika tidak menyertakan substitute_id atau team_note saat status APPROVED.

## Dibuang oleh validator

- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 13 calls · 83140 tokens · 60 s
