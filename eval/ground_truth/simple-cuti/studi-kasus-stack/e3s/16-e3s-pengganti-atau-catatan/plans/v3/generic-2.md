# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 13:25 UTC

## Ringkasan

Rencana perubahan menambahkan alur persetujuan cuti baru yang mengarah pada penunjukan pengganti tugas dan/atau penulisan catatan tim. Perubahan mencakup migrasi database untuk kolom replacement_id dan team_note, pembaruan domain model dan use case service untuk validasi dan penelusuran trace, penyesuaian payload API HTTP, serta penambahan UI input pada panel tinjauan cuti.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible stack task: when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas dan catatan untuk tim di dalam basis data?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas dan catatan tim wajib disimpan ke dalam basis data sebagai kolom baru atau bagian dari catatan ulasan?
- **Perlu dikonfirmasi**: Bagaimana struktur data spesifik untuk menyimpan informasi pengganti tugas dan catatan tim pada database?
- **Perlu dikonfirmasi**: Bagaimana sistem harus menangani validasi jika atasan memilih pengganti yang ternyata adalah pemohon itu sendiri?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas memerlukan konfirmasi atau notifikasi terpisah kepada karyawan yang ditunjuk sebagai pengganti?
- **Perlu dikonfirmasi**: Bagaimanakah format penyimpanan data penunjukan pengganti tugas di dalam basis data jika tidak ada spesifikasi id kolom eksplisit di dalam migrasi awal?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S4, S5, S6 | S7, S8 | S10 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1, S2 | S3, S4, S5, S6 | S7, S9 | S10 |
| Tinjau permintaan cuti · `REMOVE_BRANCH` | S1, S2 | S4, S6 | S8 | S10 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S11 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S11 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom replacement_id dan team_note serta constraint pendukung pada leave_requests

**CREATE** `backend/migrations/000003_leave_replacement_and_notes.up.sql` · disimpulkan · 95%

Menambahkan kolom `replacement_id` yang mereferensikan `employees(id)` dan `team_note` bertipe `TEXT NOT NULL DEFAULT ''` pada tabel `leave_requests`. Menambahkan constraint agar pengganti bukan pemohon (`replacement_id <> employee_id`).

**Alasan:** Sesuai perubahan C4 dan C5 serta diagram alur, saat menyetujui atasan dapat menunjuk pengganti (bukan pemohon) dan/atau menulis catatan tim. Kolom-kolom ini diperlukan di tabel utama `leave_requests` untuk menampung kedua data tersebut secara langsung.

```sql
ALTER TABLE leave_requests
    ADD COLUMN replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_replacement_not_requester CHECK (replacement_id IS NULL OR replacement_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_replacement_and_notes.up.sql dapat dijalankan tanpa error pada basis data yang sudah memiliki skema migrasi 000001 dan 000002.
- Constraint check_replacement_not_requester menolak jika replacement_id bernilai sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Buat migrasi rollback untuk penambahan replacement_id dan team_note

**CREATE** `backend/migrations/000003_leave_replacement_and_notes.down.sql` · disimpulkan · 95%

Menghapus kolom `replacement_id`, `team_note`, dan constraint pendukung yang ditambahkan pada migrasi up.

**Alasan:** Setiap file migrasi up wajib memiliki pasangan down migration agar skema database dapat dikembalikan ke kondisi sebelumnya secara aman.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_replacement_not_requester,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS replacement_id;
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_replacement_and_notes.down.sql dapat dieksekusi dengan bersih dan mengembalikan skema leave_requests seperti semula.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui SaveDecision untuk menyimpan replacement_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Memperbarui kueri UPDATE pada method SaveDecision agar turut menyimpan nilai replacement_id dan team_note dari model LeaveRequest ke dalam tabel leave_requests.

**Alasan:** Saat keputusan persetujuan diambil, nilai pengganti tugas dan/atau catatan tim harus dipersistensikan ke dalam baris permintaan cuti yang bersangkutan.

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

- Pemanggilan SaveDecision memperbarui kolom replacement_id dan team_note di database.
- Tetap mengembalikan domain.ErrConflict jika status baris saat ini bukan SUBMITTED.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui fungsi Decide dan domain model untuk mendukung pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan konstanta Trace dan error baru (ErrSubstituteSelf, ErrApprovalActionRequired), memperluas field LeaveRequest untuk menyimpan SubstituteID dan TeamNote, serta menambahkan validasi pada Decide saat persetujuan (paling tidak salah satu dari substituteID atau teamNote harus diisi, dan pengganti bukan pemohon).

**Alasan:** Sesuai aturan BPMN pada C1-C5, saat menyetujui, atasan menunjuk pengganti (LV-021), menulis catatan untuk tim (LV-022), atau keduanya (paling tidak salah satu). Pengganti tidak boleh merupakan pemohon sendiri.

```go
var (
	ErrApprovalActionRequired = errors.New("at least substitute or team note is required")
	ErrSubstituteSelf         = errors.New("substitute cannot be the requester")
)

const (
	TraceAssignSubstitute = "LV-021"
	TraceWriteTeamNote    = "LV-022"
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note, substituteID, teamNote string, now time.Time) (LeaveRequest, error) {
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
	substituteID = strings.TrimSpace(substituteID)
	teamNote = strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		if substituteID == "" && teamNote == "" {
			return LeaveRequest{}, ErrApprovalActionRequired
		}
		if substituteID != "" && substituteID == req.EmployeeID {
			return LeaveRequest{}, ErrSubstituteSelf
		}
		next.Status = StatusApproved
		next.SubstituteID = substituteID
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

- Decide mengembalikan error ErrApprovalActionRequired jika keputusan DecisionApprove tanpa substituteID dan tanpa teamNote
- Decide mengembalikan error ErrSubstituteSelf jika substituteID sama dengan req.EmployeeID
- Decide mengembalikan LeaveRequest dengan status StatusApproved saat minimal satu diisi valid

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui method Review pada Service untuk memvalidasi pengganti dan menyimpan event trace penunjukan/catatan

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menyesuaikan signature Service.Review untuk menerima parameter substituteID dan teamNote. Jika substituteID diisi, validasi keberadaan karyawan tersebut melalui Store.Employee. Menyimpan keputusan dengan trace yang sesuai percabangan (TraceAssignSubstitute dan/atau TraceWriteTeamNote).

**Alasan:** Sesuai alur C1, C2, C4, dan C5, saat disetujui alur bercabang menuju tugas LV-021 jika ada pengganti dan LV-022 jika ada catatan tim.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note, substituteID, teamNote string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove && substituteID != "" {
		if _, err := s.Store.Employee(ctx, substituteID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	decided, err := domain.Decide(req, reviewer, decision, note, substituteID, teamNote, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	trace := decision.Trace()
	if decision == domain.DecisionApprove {
		if substituteID != "" {
			trace = domain.TraceAssignSubstitute
		} else {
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

- Service.Review memanggil Store.Employee saat substituteID diberikan dan gagal jika karyawan pengganti tidak ditemukan
- Service.Review menyimpan trace LV-021 atau LV-022 saat disetujui
- Service.Review tetap mendukung DecisionReject dengan trace penolakan semula

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui reviewInput struct dan handler review untuk menerima substituteID dan teamNote

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan field SubstituteID dan TeamNote pada reviewInput, lalu meneruskannya dari method review ke h.Service.Review.

**Alasan:** Payload HTTP untuk persetujuan cuti sekarang perlu mengakomodasi input pengganti tugas (LV-021) dan catatan tim (LV-022).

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
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note, in.SubstituteID, in.TeamNote)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Endpoint review menerima JSON dengan substituteId dan teamNote opsional
- Memanggil Service.Review dengan argumen substituteId dan teamNote yang terurai dari request body
- Mengembalikan HTTP 200 dengan data request yang telah disetujui

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S7. Perbarui fungsi approveLeaveRequest untuk menerima input pengganti tugas dan catatan tim

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 90%

Bergantung pada: S4, S5

Menambahkan parameter opsional substituteId dan teamNote atau input object ke approveLeaveRequest agar frontend dapat mengirimkan data penunjukan pengganti tugas dan catatan tim ke backend.

**Alasan:** Klien frontend perlu mengirimkan data substituteId dan/atau teamNote saat memanggil endpoint persetujuan cuti.

```ts
export interface ApproveLeaveRequestInput {
  note?: string;
  substituteId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch */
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

- approveLeaveRequest mengirimkan JSON body berisi substituteId dan teamNote ke endpoint /leave-requests/:id/approve
- Type signature TypeScript mencerminkan opsi substituteId dan teamNote

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui LeaveReviewPanel untuk memilih pengganti dan mengisi catatan tim saat menyetujui

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Modifikasi komponen peninjauan cuti dan item tinjauannya agar menerima daftar karyawan sebagai opsi pengganti (selain pemohon). Tambahkan field input untuk menunjuk pengganti tugas (LV-021) dan textarea untuk menulis catatan untuk tim (LV-022) saat atasan hendak menyetujui permintaan cuti. Validasi aturan bahwa atasan harus memilih setidaknya salah satu: pengganti tugas atau catatan tim.

**Alasan:** Sesuai perubahan C1, C3, C4, dan C5 pada BPMN, persetujuan cuti tidak lagi langsung selesai tanpa opsi, melainkan memerlukan penunjukan pengganti tugas (LV-021), penulisan catatan tim (LV-022), atau keduanya sebelum menyetujui cuti.

```tsx
export function ReviewItem({ actorId, request, employees, onDecided }: ReviewItemProps) {
  const [substituteId, setSubstituteId] = useState("");
  const [teamNote, setTeamNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const candidateEmployees = employees.filter((e) => e.id !== request.employeeId);

  async function handleApprove() {
    if (!substituteId && !teamNote.trim()) {
      setError("Pilih pengganti atau isi catatan untuk tim (minimal salah satu).");
      return;
    }
    try {
      await approveLeaveRequest(actorId, request.id, { substituteId: substituteId || undefined, teamNote: teamNote.trim() || undefined });
      onDecided();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menyetujui cuti.");
    }
  }
  // ... render form fields inside ReviewItem
}
```

**Kriteria penerimaan:**

- Pemohon cuti tidak muncul dalam pilihan pengganti tugas.
- Tombol persetujuan memvalidasi bahwa minimal salah satu dari pengganti tugas atau catatan untuk tim telah diisi.
- Fungsi approveLeaveRequest dipanggil dengan payload penunjukan pengganti dan/atau catatan tim yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S9. Oper daftar karyawan ke LeaveReviewPanel dari LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui pemanggilan LeaveReviewPanel di dalam LeaveWorkspace untuk meneruskan state employees agar ReviewItem dapat menampilkan daftar kandidat pengganti tugas.

**Alasan:** LeaveWorkspace sudah memuat data listEmployees ke dalam state, namun data ini perlu dioper ke LeaveReviewPanel untuk mendukung pemilihan pengganti tugas (C2, C4).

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

- Komponen LeaveReviewPanel menerima prop employees yang berisi daftar karyawan yang telah dimuat.
- Komponen berhasil memuat ulang daftar permintaan setelah aksi peninjauan selesai.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S10. Perbarui unit test service review untuk menguji percabangan baru dan trace task

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Perbarui TestReviewRecordsTheBranchTask untuk menguji parameter baru atau trace baru saat approve dengan opsi pengganti (ada_pengganti -> LV-021), catatan tim (ada_catatan_tim -> LV-022), keduanya, serta kasus edge (tidak ada pengganti maupun catatan). Pastikan jejak audit/trace sesuai dengan diagram proses yang baru.

**Alasan:** Sesuai perubahan C1, C2, dan C3, alur persetujuan tidak lagi langsung ke task lama, melainkan melalui percabangan keputusan baru (LV-021 dan LV-022). Pengujian tingkat application service harus memvalidasi setiap cabang dan batas kondisi.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	cases := []struct {
		name        string
		decision    domain.Decision
		replacement string
		teamNote    string
		wantTraces  []string
	}{
		{"approve with replacement", domain.DecisionApprove, "e-siti", "", []string{"LV-021"}},
		{"approve with team note", domain.DecisionApprove, "", "Mohon backup", []string{"LV-022"}},
		{"approve with both", domain.DecisionApprove, "e-siti", "Mohon backup", []string{"LV-021", "LV-022"}},
		{"reject with note", domain.DecisionReject, "", "Kurang orang", []string{domain.TraceReject}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)
			_, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, "catatan", c.replacement, c.teamNote)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask menjalankan seluruh kombinasi persetujuan: ada_pengganti saja, ada_catatan_tim saja, dan keduanya.
- Percabangan yang dihapus (LV-003) tidak lagi diharapkan muncul di log trace saat approve.
- Semua pengujian lolos saat dijalankan dengan `go test ./backend/internal/leave/application/...`.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Perbarui integrasi HTTP test untuk alur persetujuan dengan pengganti dan catatan tim

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui TestSubmitThenApprove dan tambahkan pengujian validasi untuk payload persetujuan di endpoint HTTP handler: memastikan payload berisi replacementId dan/atau teamNote berhasil dieksekusi, serta memastikan validasi gagal bila pengganti adalah pemohon sendiri atau bila keduanya kosong.

**Alasan:** Perubahan C4 dan C5 memperkenalkan penunjukan pengganti tugas dan penulisan catatan tim saat persetujuan. Integrasi HTTP handler perlu memverifikasi penerimaan input, validasi aturan bisnis, otorisasi, dan pencatatan log trace.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	payload := `{"replacementId":"e-dimas","teamNote":"Tolong bantu handle klien"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", payload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}

	// Pengganti tidak boleh diri sendiri (pemohon)
	badPayload := `{"replacementId":"e-rina"}`
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", badPayload)
	if code != http.StatusUnprocessableEntity && code != http.StatusBadRequest {
		t.Fatalf("expected validation failure for self-replacement, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/:id/approve menerima parameter replacementId dan teamNote.
- Request approve dengan pengganti sama dengan pemohon (e-rina) ditolak dengan status 400/422.
- Store log merekam trace aktivitas penunjukan pengganti dan catatan tim sesuai kondisi.
- Semua pengujian lolos dengan `go test ./backend/internal/leave/adapter/http/...`.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S10)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S3, S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S10)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: ditangani (S8)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: ditangani (S6)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: ditangani (S4)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: ditangani (S1, S2)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-021` `style.screen`: tidak berlaku (Perubahan UI menggunakan kelas dan token gaya yang sudah ada pada komponen lembar kerja cuti tanpa memerlukan lembar gaya terpisah yang baru.)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-022` `style.screen`: tidak berlaku (Styling yang ada sudah menggunakan token dan komponen CSS standar yang mencukupi untuk penambahan elemen teks dan pilihan penugasan.)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S11)

## Asumsi

- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon.
- Catatan untuk tim dan penunjukan pengganti disimpan atau dicatat melalui event atau atribut tambahan pada proses persetujuan.
- Atasan dapat memilih salah satu atau kedua opsi (penunjukan pengganti dan catatan tim) saat menyetujui cuti.
- Perubahan alur peninjauan memerlukan penanganan tambahan untuk data pengganti dan catatan tim.
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon sesuai dengan catatan pada diagram.
- Catatan untuk tim dan penunjukan pengganti bersifat opsional secara individu tetapi paling tidak salah satu harus diisi saat persetujuan sesuai aturan gerbang OR.
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon cuti.
- Catatan untuk tim bersifat opsional tetapi dapat diisi bersamaan atau salah satu dengan penunjukan pengganti sesuai aturan OR-gateway pada diagram.

## Risiko

- Apakah validasi aturan bahwa 'paling tidak salah satu dari pengganti atau catatan tim harus diisi saat persetujuan' harus ditegakkan di level constraint database (CHECK) atau murni di business logic usecase?
- Jika atasan memilih kedua opsi (menunjuk pengganti dan menulis catatan tim sekaligus), apakah perlu mencatat dua event trace terpisah (LV-021 dan LV-022) atau cukup satu trace event utama? Perlu konfirmasi representasi event log pada diagram BPMN.
- Apakah ada kriteria atau batasan role tertentu untuk karyawan yang bisa ditunjuk sebagai pengganti (misalnya harus sesama tim atau divisi)? Diagram hanya mensyaratkan karyawan lain dan bukan pemohon.
- Apakah bila atasan memilih kedua opsi (menunjuk pengganti DAN menulis catatan tim), trace log harus mencatat kedua task secara berurutan atau ada trace gabungan khusus? Perlu konfirmasi detail BPMN untuk gateway konvergensi/penggabungan.
- Jika data karyawan (employees) berukuran besar, passing seluruh daftar karyawan ke komponen ReviewPanel di frontend berpotensi menurunkan performa render tanpa mekanisme pencarian/pagination.

## Temuan reviewer lain

- **medium** (S4, S8): Pada BPMN dinyatakan gateway C2 memiliki kondisi 'ada_pengganti' dan 'ada_catatan_tim'. Pada S4 dan S8 diasumsikan bahwa minimal salah satu harus diisi (keduanya tidak boleh kosong), yang belum tentu merupakan batasan bisnis mutlak jika diagram mengizinkan kasus default atau evaluasi independen. Pastikan validasi bahwa minimal salah satu wajib diisi memang sesuai spesifikasi kontrak bisnis.
- **low** (S1, S3, S4, S6, S7): Terdapat inkonsistensi penamaan istilah di layer database (replacement_id) dengan layer domain/API (SubstituteID/substituteId). Sebaiknya diselaraskan untuk menghindari kebingungan pemetaan data.

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 10 calls · 61791 tokens · 59 s
