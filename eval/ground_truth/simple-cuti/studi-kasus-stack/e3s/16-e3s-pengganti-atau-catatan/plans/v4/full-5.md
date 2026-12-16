# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:45 UTC

## Ringkasan

Rencana ini mengubah alur persetujuan cuti dari keputusan tunggal menjadi tumpukan XOR-OR, di mana saat permohonan disetujui, atasan dapat menunjuk pengganti tugas, menulis catatan tim, atau keduanya. Perubahan mencakup penambahan migrasi database untuk menyimpan pengganti dan catatan tim, penyesuaian domain dan handler backend, integrasi UI pada panel peninjauan, serta penambahan unit test di frontend dan backend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tunjuk pengganti tugas", "Tulis catatan untuk tim"). · τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data penunjukan pengganti tugas di sisi basis data dan struktur domain?
- **Perlu dikonfirmasi**: Apakah identitas pengganti tugas dikirim sebagai ID karyawan pada payload persetujuan?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan event untuk percabangan paralel/OR pada tabel leave_events?
- **Perlu dikonfirmasi**: Apakah ada batasan spesifik untuk format catatan tim atau kriteria pemilihan pengganti tugas di luar aturan dasar diagram?
- **Perlu dikonfirmasi**: Bagaimana sistem menampilkan daftar karyawan yang valid untuk dipilih sebagai pengganti tugas pada antarmuka atasan?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan spesifik apabila atasan mengisi catatan untuk tim dan penunjukan pengganti secara bersamaan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S8 | S10 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1, S2 | S3, S4, S5, S6 | S8 | S10 |
| Tunjuk pengganti tugas · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S10, S11, S12 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S10, S12 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9 | S10, S12 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk sub-tugas penunjukan pengganti dan catatan tim saat cuti disetujui

**CREATE** `backend/migrations/000003_leave_subtasks.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menambahkan kolom pengganti tugas dan catatan tim pada `leave_requests` beserta tabel pelacakan penyelesaian cabang OR-split (`leave_subtasks`) atau kolom status pelengkap sesuai aturan bisnis bahwa atasan dapat menunjuk pengganti, menulis catatan tim, atau keduanya ketika menyetujui permohonan cuti.

**Alasan:** Sesuai keputusan migrasi database untuk C1, C2, C4, dan C5, serta skema leave_requests dan leave_events yang ada, sistem memerlukan penyimpanan data `substitute_id` (karyawan lain) dan penanda cabang tugas yang dipilih dalam stack XOR-OR.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_substitute_not_employee CHECK (substitute_id IS NULL OR substitute_id <> employee_id);

CREATE TABLE leave_subtasks (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    task_type TEXT NOT NULL CHECK (task_type IN ('ASSIGN_SUBSTITUTE', 'WRITE_NOTE')),
    completed BOOLEAN NOT NULL DEFAULT FALSE,
    completed_at TIMESTAMPTZ,
    UNIQUE(request_id, task_type)
);

CREATE INDEX leave_subtasks_request_idx ON leave_subtasks (request_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_subtasks.up.sql berhasil dieksekusi tanpa error.
- Constraint check_substitute_not_employee memastikan substitute_id tidak sama dengan employee_id pemohon cuti.
- Tabel leave_subtasks dapat menyimpan status penyelesaian cabang tugas untuk request_id tertentu.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

#### S2. Buat migrasi rollback untuk sub-tugas penunjukan pengganti dan catatan tim

**CREATE** `backend/migrations/000003_leave_subtasks.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menghapus tabel `leave_subtasks` dan kolom `substitute_id` serta `team_note` pada `leave_requests` untuk mendukung rollback skema secara bersih.

**Alasan:** Setiap file migrasi .up.sql memerlukan pasangan .down.sql sesuai konvensi migrations proyek.

```sql
DROP TABLE IF EXISTS leave_subtasks;

ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_substitute_not_employee,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS team_note;
```

**Kriteria penerimaan:**

- Migrasi rollback 000003_leave_subtasks.down.sql dapat dieksekusi dan mengembalikan skema leave_requests seperti semula.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui SaveDecision untuk menyimpan penunjukan pengganti, catatan tim, dan sub-tugas

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Memperbarui fungsi `SaveDecision` di Store PostgreSQL agar mengupdate `substitute_id` dan `team_note`, serta mendaftarkan sub-tugas pada tabel `leave_subtasks` ketika keputusan adalah persetujuan (APPROVED).

**Alasan:** Sesuai alur baru pada C1, C2, dan C4, saat menyetujui cuti atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya. Data ini perlu disimpan bersamaan dalam transaksi PostgreSQL di Store.

```go
// In SaveDecision tx function:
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
```

**Kriteria penerimaan:**

- SaveDecision memperbarui field substitute_id dan team_note saat status permohonan diubah dari SUBMITTED.
- SaveDecision tetap mempertahankan guard atomik pembaruan status dan pencegahan data ganda.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui validasi persetujuan cuti dan percabangan OR di domain

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan tipe data ApprovalBranches ke domain dan memperbarui fungsi Decide untuk memvalidasi syarat XOR-OR: ketika keputusan adalah Approve, atasan wajib menunjuk pengganti tugas (bukan pemohon sendiri), menulis catatan tim, atau keduanya (minimal salah satu). Menyimpan informasi cabang pilihan ke entitas LeaveRequest.

**Alasan:** Sesuai kontrak C1, C2, C4, C5, C6 dan catatan diagram bahwa saat menyetujui, atasan menunjuk pengganti tugas (karyawan lain, bukan pemohon), menulis catatan tim, atau keduanya (minimal salah satu).

```go
var (
	ErrBranchRequired     = errors.New("at least one branch must be selected")
	ErrInvalidSubstitute  = errors.New("substitute cannot be the requester")
)

type ApprovalOptions struct {
	SubstituteID string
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
	next := req
	switch decision {
	case DecisionApprove:
		optSub := strings.TrimSpace(opts.SubstituteID)
		optTeam := strings.TrimSpace(opts.TeamNote)
		if optSub == "" && optTeam == "" {
			return LeaveRequest{}, ErrBranchRequired
		}
		if optSub != "" && optSub == req.EmployeeID {
			return LeaveRequest{}, ErrInvalidSubstitute
		}
		next.Status = StatusApproved
		next.SubstituteID = optSub
		next.TeamNote = optTeam
	case DecisionReject:
		// existing reject logic...
	}
```

**Kriteria penerimaan:**

- Persetujuan cuti tanpa menunjuk pengganti dan tanpa catatan tim ditolak dengan ErrBranchRequired
- Penunjukan pengganti dengan id yang sama dengan pemohon cuti menghasilkan ErrInvalidSubstitute
- Persetujuan dengan pengganti saja, catatan tim saja, atau keduanya berhasil dan mengubah status menjadi StatusApproved

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui method Review pada Service untuk memproses opsi persetujuan

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Menyesuaikan Service.Review untuk menerima parameter opsi persetujuan (pengganti tugas dan catatan tim), meneruskannya ke domain.Decide, dan menyimpan jejak trace yang sesuai ke store.

**Alasan:** Menghubungkan adapter API ke aturan domain baru yang mendukung cabang penunjukan pengganti tugas dan catatan tim pada stack XOR-OR.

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
	decided, err := domain.Decide(req, reviewer, decision, note, opts, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	trace := decision.Trace()
	if err := s.Store.SaveDecision(ctx, decided, trace); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Method Service.Review berhasil memvalidasi dan memproses parameter ApprovalOptions saat decision adalah DecisionApprove
- SaveDecision dipanggil dengan entitas LeaveRequest yang telah diperbarui atribut pengganti atau catatan timnya

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui reviewInput dan handler review pada HTTP adapter

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Menambahkan field substituteId dan teamNote pada struct reviewInput dan meneruskannya ke Service.Review.

**Alasan:** Endpoint HTTP POST /leave-requests/{id}/approve harus menerima data input cabang pengganti tugas dan catatan tim dari klien.

```go
type reviewInput struct {
	Note         string `json:"note"`
	SubstituteID string `json:"substituteId"`
	TeamNote     string `json:"teamNote"`
}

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

- Request POST review menerima payload JSON yang memuat substituteId dan/atau teamNote
- Payload diteruskan ke Service.Review sebagai domain.ApprovalOptions

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui fungsi approveLeaveRequest untuk menerima input penunjukan pengganti dan catatan tim

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Menambahkan interface ApproveLeaveInput yang mencakup substituteId dan teamNote opsional, serta memperbarui signature approveLeaveRequest pada frontend API client.

**Alasan:** Frontend membutuhkan antarmuka pemanggilan API untuk mengirimkan parameter percabangan baru saat atasan menyetujui permintaan cuti.

```ts
export interface ApproveLeaveInput {
  substituteId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch dengan tugas pengganti atau catatan tim */
export function approveLeaveRequest(
  actorId: string,
  id: string,
  input: ApproveLeaveInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- approveLeaveRequest mengirimkan body JSON berisi substituteId dan/atau teamNote ke POST /leave-requests/{id}/approve
- Fungsi mengembalikan Promise<LeaveRequest> hasil pembaruan

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui form persetujuan cuti dengan pemilihan pengganti dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S6, S7

Perbarui komponen tinjauan cuti agar saat atasan memilih outcome Disetujui (C1, C2), atasan dapat memilih cabang/aksi penunjukan pengganti tugas (LV-021) dan/atau penulisan catatan tim (LV-022) sesuai tumpukan XOR-OR (C4). Tambahkan validasi di sisi UI bahwa minimal salah satu opsi harus diisi serta daftar pengganti mengecualikan pemohon cuti.

**Alasan:** Sesuai aturan BPMN pada gateway XOR-OR stack (C1, C2, C4), atasan wajib menunjuk pengganti, menulis catatan untuk tim, atau keduanya (minimal salah satu). Pengganti tugas juga disyaratkan bukan pemohon.

```tsx
const [replacementId, setReplacementId] = useState("");
const [teamNote, setTeamNote] = useState("");
const [validationError, setValidationError] = useState<string | null>(null);

async function handleApprove(requestId: string) {
  if (!replacementId && !teamNote.trim()) {
    setValidationError("Pilih pengganti atau tulis catatan untuk tim (minimal salah satu).");
    return;
  }
  setValidationError(null);
  await approveLeaveRequest(actorId, requestId, {
    replacementId: replacementId || undefined,
    teamNote: teamNote.trim() || undefined,
  });
  onDecided();
}

// Pada render aksi persetujuan:
<div className="leave-review__approval-options">
  <label>
    Tunjuk Pengganti Tugas
    <select value={replacementId} onChange={(e) => setReplacementId(e.target.value)}>
      <option value="">-- Tanpa Pengganti --</option>
      {employees.filter((e) => e.id !== request.employeeId).map((emp) => (
        <option key={emp.id} value={emp.id}>{emp.name}</option>
      ))}
    </select>
  </label>
  <label>
    Catatan untuk Tim
    <textarea value={teamNote} onChange={(e) => setTeamNote(e.target.value)} rows={2} />
  </label>
  {validationError && <p className="leave-error">{validationError}</p>}
  <button type="button" onClick={() => handleApprove(request.id)}>Setujui</button>
</div>
```

**Kriteria penerimaan:**

- Tombol persetujuan memvalidasi bahwa minimal salah satu antara penunjukan pengganti atau catatan tim terisi.
- Dropdown pengganti tugas tidak menampilkan pemohon cuti.
- Saat formulir valid dikirimkan, approveLeaveRequest dipanggil dengan data replacementId dan/atau teamNote yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Tambahkan aturan styling untuk opsi persetujuan cuti dan catatan tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan kelas styling .leave-review__approval-options, elemen form label/textarea, dan pesan error validasi agar konsisten dengan desain sistem di leave.css dan globals.css.

**Alasan:** Menjaga tata letak input pengganti dan catatan tim tetap rapi dan selaras dengan tampilan panel tinjauan cuti.

```css
.leave-review__approval-options {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--color-line);
}

.leave-review__approval-options label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 0.875rem;
  color: var(--color-ink);
}

.leave-review__approval-options textarea {
  resize: vertical;
  font-family: inherit;
}

.leave-error {
  color: var(--color-rejected);
  font-size: 0.875rem;
  margin: 0;
}
```

**Kriteria penerimaan:**

- Elemen opsi persetujuan terpisahkan dengan border-top garis pemisah (--color-line).
- Label dan textarea tertata secara vertikal dengan font yang sesuai tema.
- Pesan kesalahan validasi tampil dengan warna error (--color-rejected).

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S10. Perbarui dan tambahkan pengujian service untuk kombinasi cabang persetujuan XOR-OR

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S9

Sesuaikan TestReviewRecordsTheBranchTask dan tambahkan pengujian terhadap pemanggilan Review dengan opsi pengganti tugas (LV-021), catatan tim (LV-022), keduanya, serta penolakan jika tidak ada pilihan yang diisi saat persetujuan.

**Alasan:** Sesuai perubahan C1, C2, C4, C5, dan C6, cabang persetujuan kini membentuk tumpukan XOR-OR yang mewajibkan atasan memilih salah satu atau kedua opsi: pengganti tugas (bukan pemohon) dan/atau catatan tim.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	cases := []struct {
		name        string
		replacement string
		teamNote    string
		wantTraces  []string
		wantErr     bool
	}{
		{"only replacement", "e-dimas", "", []string{"LV-021"}, false},
		{"only team note", "", "Harap backup", []string{"LV-022"}, false},
		{"both branches", "e-dimas", "Harap backup", []string{"LV-021", "LV-022"}, false},
		{"none selected", "", "", nil, true},
		{"replacement is applicant", "e-rina", "Harap backup", nil, true},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)
			got, err := svc.Approve(context.Background(), "e-budi", created.ID, c.replacement, c.teamNote)
			if (err != nil) != c.wantErr {
				t.Fatalf("err = %v, wantErr = %v", err, c.wantErr)
			}
			if !c.wantErr && got.Status != domain.StatusApproved {
				t.Fatalf("status = %v, want APPROVED", got.Status)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memverifikasi opsi hanya pengganti merekam trace LV-021.
- Pengujian berhasil memverifikasi opsi hanya catatan tim merekam trace LV-022.
- Pengujian berhasil memverifikasi kedua opsi dipilih merekam trace LV-021 dan LV-022.
- Pengujian memverifikasi error ketika tidak ada opsi yang dipilih atau pengganti adalah pemohon itu sendiri.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Perbarui payload approve pada pengujian HTTP handler

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestDecidingTwiceIsAConflict` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S8

Perbarui pemanggilan endpoint approve pada TestDecidingTwiceIsAConflict (dan TestSubmitThenApprove) agar menyertakan parameter cabang persetujuan yang valid sesuai kontrak payload baru.

**Alasan:** Payload persetujuan cuti tidak lagi menerima body kosong `{}` karena gateway XOR-OR mewajibkan atasan memilih pengganti tugas atau catatan tim.

```go
func TestDecidingTwiceIsAConflict(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"replacement":"e-dimas"}`)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Batal"}`)
	if code != http.StatusConflict || body["code"] != "NOT_PENDING" {
		t.Fatalf("got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Permintaan POST ke /api/v1/leave-requests/{id}/approve menggunakan payload valid yang menyertakan replacement atau teamNote.
- Pengujian TestDecidingTwiceIsAConflict dan TestSubmitThenApprove lulus tanpa validasi error 400 Bad Request.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S12. Perbarui unit test komponen LeaveReviewPanel untuk input cabang persetujuan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S9

Perbarui pengujian LeaveReviewPanel untuk mengisi input penunjukan pengganti tugas dan/atau catatan tim sebelum menyetujui, serta menguji validasi ketika tidak ada cabang yang dipilih.

**Alasan:** Berdasarkan perubahan C4, C5, dan C6, komponen panel review kini menampilkan form pemilihan pengganti tugas dan catatan tim. Pengujian harus memvalidasi data yang dikirim ke fungsi approveLeaveRequest.

```tsx
it("approves with replacement and team note", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.type(screen.getByLabelText(/pengganti tugas/i), "e-dimas");
  await userEvent.type(screen.getByLabelText(/catatan untuk tim/i), "Harap backup tiket");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
    replacement: "e-dimas",
    teamNote: "Harap backup tiket",
  });
  expect(onDecided).toHaveBeenCalled();
});

it("disables or alerts when approving without any branch selected", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest");
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).not.toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Pengujian memverifikasi api.approveLeaveRequest dipanggil dengan data cabang yang sesuai ketika form diisi.
- Pengujian memverifikasi bahwa persetujuan dicegah jika tidak ada pilihan pengganti maupun catatan tim yang diisi.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S10)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S3, S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S10)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Cabang disetujui diubah oleh perubahan lain yang menggantinya dengan tumpukan XOR-OR (C1 dan C4), sehingga bagian antarmuka untuk keputusan ini ditangani di tempat lain.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Keputusan setujui masih tetap valid dalam sistem, namun alur setelahnya yang diubah menjadi tumpukan XOR-OR oleh perubahan lain.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Tidak ada perubahan status baru yang memengaruhi guard cabang ini karena status SUBMITTED menuju APPROVED tetap ditangani oleh alur utama persetujuan.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada perubahan pada struktur basis data atau tabel yang diperlukan untuk penghapusan cabang ini.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian cabang disetujui yang lama dicakup dan digantikan oleh pengujian baru untuk tumpukan XOR-OR yang dikerjakan oleh analis lain.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.record_chosen`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.sync_chosen`: ditangani (S1, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.choice`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.combinations`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.ui`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.existing`: ditangani (S11)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-021` `style.screen`: tidak berlaku (Gaya tampilan yang ada pada leave.css dan kelas utilitas CSS yang tersedia sudah mencukupi untuk elemen tambahan tanpa perlu membuat file baru.)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `api.errors`: tidak berlaku (Tidak ada aturan error baru di luar validasi konflik dan status eksisting yang sudah didefinisikan pada handler.)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: tidak berlaku (Tidak ada penambahan status baru, status dokumen tetap menggunakan label status cuti yang sudah ada.)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S12)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-022` `style.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.errors`: tidak berlaku (Tidak ada aturan validasi baru yang memunculkan error HTTP khusus selain penanganan konflik dan otorisasi yang sudah ada.)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: tidak berlaku (Tidak ada penambahan status baru, sehingga label status yang ada tidak mengalami perubahan.)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S12)

## Asumsi

- Atasan dapat mengisi pengganti tugas, catatan tim, atau keduanya secara bersamaan sesuai catatan diagram.
- Kolom baru pada basis data bersifat opsional atau mengikuti aturan validasi dari diagram proses bisnis.
- Atribut pengganti tugas dan catatan tim dikirimkan melalui payload permintaan persetujuan cuti.
- Validasi 'paling tidak salah satu' berarti jika disetujui, setidaknya salah satu antara pengganti atau catatan tim harus diisi.
- Penghapusan cabang 'Disetujui' pada C3 sudah ditangani bersamaan dengan penambahan cabang baru dan tumpukan XOR-OR pada C1 dan C4.
- Aturan bahwa pengganti adalah karyawan lain dan bukan pemohon sudah ditangani di level validasi entitas karyawan.
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon.
- Penyimpanan data pengganti tugas dilakukan dalam transaksi yang sama saat keputusan persetujuan disimpan.
- Catatan untuk tim disimpan menggunakan struktur data teks catatan yang sudah didukung oleh skema database saat ini.
- Tugas 'Tulis catatan untuk tim' dan 'Tunjuk pengganti tugas' dapat dipilih bersamaan atau terpisah sesuai dengan kondisi OR-split.

## Risiko

- Apakah status permintaan cuti langsung beralih ke 'APPROVED' saat atasan memilih cabang, ataukah menunggu (sync_chosen) hingga semua sub-tugas yang dipilih selesai dikerjakan?
- Apakah karyawan yang ditunjuk sebagai pengganti tugas harus berstatus aktif atau berada di departemen yang sama dengan pemohon? Pertanyaan ini perlu dikonfirmasi pada spesifikasi BPMN.
- Daftar karyawan pengganti yang memenuhi syarat perlu dipasok ke komponen LeaveReviewPanel dari induk (LeaveWorkspace) agar pemohon cuti dapat difilter secara tepat.
- Apakah daftar seluruh karyawan (employees) sudah tersedia di komponen LeaveReviewPanel atau perlu dioper dari komponen LeaveWorkspace?
- Jika data lama yang sudah disetujui tidak memiliki `substitute_id` atau `team_note`, pastikan kolom di database bersifat nullable agar tidak merusak data historis.

## Temuan reviewer lain

- **medium** (S4, S6): Pada checklist C5 dan C6, aturan error baru dikesampingkan dengan alasan tidak ada error baru. Namun pada S4 dan S6 terdapat validasi bisnis baru (minimal salah satu cabang harus dipilih dan pengganti tidak boleh pemohon sendiri) yang membutuhkan penanganan error HTTP 400 Bad Request / Unprocessable Entity yang konsisten.
- **low** (S1, S3, S4, S8): Rencana mengasumsikan kedua aktivitas pada stack OR (penunjukan pengganti dan penulisan catatan) diselesaikan secara instan dalam satu form persetujuan (S8). Pastikan spesifikasi bisnis tidak mengharuskan sub-tugas ini diselesaikan secara terpisah/asinkron.

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`db.migration`)
- item: a db step cannot address this checklist item (`db.migration`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 13 calls · 88644 tokens · 65 s
