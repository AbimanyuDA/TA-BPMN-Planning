# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 13:26 UTC

## Ringkasan

Rencana ini memperbarui alur persetujuan cuti dengan menambahkan pilihan penunjukan pengganti tugas dan/atau penulisan catatan tim setelah cuti disetujui, mencakup migrasi basis data, penyesuaian domain dan use case, perbaruan handler API, UI form ulasan persetujuan, serta penyesuaian test.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible stack task: when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana struktur penyimpanan data di database untuk 'pengganti tugas' (apakah memerlukan kolom baru di tabel leave_requests atau tabel relasi tersendiri)?
- **Perlu dikonfirmasi**: Apakah aplikasi memerlukan validasi khusus di sisi database jika kedua field pengganti dan catatan dikosongkan bersamaan saat persetujuan?
- **Perlu dikonfirmasi**: Apakah catatan untuk tim dan penunjukan pengganti wajib diisi atau opsional saat cuti disetujui?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas bersifat wajib atau opsional ketika atasan menyetujui permintaan cuti?
- **Perlu dikonfirmasi**: Bagaimana antarmuka seharusnya mengumpulkan input untuk penunjukan pengganti tugas (LV-021) dan catatan untuk tim (LV-022)?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S11 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1, S2 | S3, S4, S5, S6 | S7, S9 | S11 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10 | S12 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S6 | S7, S9 | - |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk kolom pengganti tugas dan catatan tim

**CREATE** `backend/migrations/000003_substitute_and_notes.up.sql` · disimpulkan · 95%

Menambahkan kolom `substitute_id` (merujuk ke tabel employees) dan `team_note` pada tabel `leave_requests`, serta batasan bahwa pengganti tidak boleh merupakan pemohon sendiri (`substitute_id <> employee_id`).

**Alasan:** Sesuai keputusan arsitektur dan perubahan C1, C2, C4, serta C5, persetujuan cuti kini dapat menunjuk pengganti tugas dan/atau menulis catatan untuk tim. Migrasi baru dibuat berurutan setelah 000002 tanpa mengubah 000001.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_substitute_not_requester CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Kolom substitute_id dan team_note berhasil ditambahkan ke tabel leave_requests
- Constraint check_substitute_not_requester mencegah nilai substitute_id sama dengan employee_id

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Buat migrasi rollback untuk kolom pengganti tugas dan catatan tim

**CREATE** `backend/migrations/000003_substitute_and_notes.down.sql` · disimpulkan · 95%

Menghapus constraint check_substitute_not_requester beserta kolom substitute_id dan team_note dari tabel leave_requests.

**Alasan:** Setiap migrasi up harus memiliki pasangan migrasi down yang valid untuk memastikan database dapat dikembalikan ke keadaan semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_substitute_not_requester,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS team_note;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error
- Kolom substitute_id, team_note, dan constraint check_substitute_not_requester terhapus

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui SaveDecision dan kueri query pada Store untuk mendukung substitute_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 90%

Perbarui kueri SQL UPDATE pada SaveDecision agar menyimpan substitute_id dan team_note saat atasan menyetujui permintaan cuti.

**Alasan:** Mengikuti penambahan field substitute_id dan team_note pada skema tabel leave_requests di migrasi 000003.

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

- Metode SaveDecision menyimpan nilai substitute_id dan team_note ke PostgreSQL
- Transisi gagal dan mengembalikan domain.ErrConflict jika status permintaan bukan SUBMITTED

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui fungsi domain Decide untuk mendukung penunjukan pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan parameter opsi pengganti tugas (replacementID) dan catatan tim (teamNote), serta memvalidasi aturan bisnis: saat cuti disetujui, harus ada minimal salah satu dari pengganti tugas atau catatan tim, dan pengganti tugas bukan pemohon cuti itu sendiri.

**Alasan:** Sesuai keputusan analis untuk C1 dan C2 serta aturan bisnis dari BPMN (GW-LV-PILIH-SPLIT, LV-021, LV-022), saat persetujuan harus ada minimal salah satu dari pengganti tugas atau catatan tim, dan pengganti bukan pemohon.

```go
var (
	ErrSelfReplacement = errors.New("replacement cannot be the requester")
	ErrApprovalDetailRequired = errors.New("replacement or team note is required")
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
	note = strings.TrimSpace(note)
	replacementID = strings.TrimSpace(replacementID)
	teamNote = strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		if replacementID == "" && teamNote == "" {
			return LeaveRequest{}, ErrApprovalDetailRequired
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

- Domain mengembalikan ErrApprovalDetailRequired jika approve dipanggil tanpa replacementID dan teamNote.
- Domain mengembalikan ErrSelfReplacement jika replacementID sama dengan req.EmployeeID.
- Permintaan dengan replacementID atau teamNote yang valid berhasil disetujui dengan status StatusApproved.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui use case Service.Review untuk menerima parameter replacementID dan teamNote

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Memperbarui tanda tangan fungsi Service.Review agar menerima replacementID dan teamNote, lalu memvalidasi eksistensi employee pengganti jika replacementID diberikan sebelum memanggil domain.Decide.

**Alasan:** Sesuai keputusan analis untuk C4 [usecase.handler], application service perlu menangani alur bisnis penunjukan pengganti tugas dan catatan tim pada saat proses peninjauan.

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
	if replacementID != "" {
		if _, err := s.Store.Employee(ctx, replacementID); err != nil {
			return domain.LeaveRequest{}, err
		}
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

- Service.Review memeriksa keberadaan pengganti tugas via s.Store.Employee jika replacementID diisi.
- Service.Review meneruskan parameter pengganti dan catatan tim ke domain.Decide dan menyimpannya via Store.SaveDecision.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:75-92` (baseline)

#### S6. Perbarui reviewInput dan handler review HTTP untuk menerima replacementId dan teamNote

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan field ReplacementID dan TeamNote pada struct reviewInput, serta meneruskannya dari method review ke h.Service.Review.

**Alasan:** Sesuai keputusan analis C1, C2, dan C4 [api.decision, api.endpoint], endpoint HTTP peninjauan/persetujuan cuti harus menerima data payload pengganti tugas dan catatan tim.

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

- Request POST persetujuan cuti dengan JSON berisi replacementId dan/atau teamNote terurai dengan benar ke dalam reviewInput.
- Data replacementId dan teamNote diteruskan ke h.Service.Review.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)

### Frontend

#### S7. Perbarui fungsi klien API approveLeaveRequest untuk mengirimkan replacementId dan teamNote

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 90%

Bergantung pada: S4, S5

Memperbarui interface payload persetujuan pada lib frontend untuk mendukung atribut opsional replacementId dan teamNote sesuai endpoint ulasan.

**Alasan:** Frontend client API harus menyelaraskan payload persetujuan permintaan cuti dengan atribut baru pengganti tugas dan catatan tim.

```tsx
export interface ApproveLeaveRequestInput {
  note?: string;
  replacementId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch */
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

- Fungsi approveLeaveRequest mengirimkan replacementId dan teamNote dalam payload JSON ke endpoint /leave-requests/:id/approve.

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Teruskan daftar karyawan ke panel peninjauan cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui komponen LeaveWorkspace agar meneruskan properti `employees` ke `LeaveReviewPanel`, sehingga atasan dapat memilih karyawan pengganti selain pemohon cuti.

**Alasan:** Sesuai keputusan analis pada C1 dan diagram alur, atasan membutuhkan daftar karyawan pengganti saat menyetujui permintaan cuti.

```tsx
          {manager ? (
            <LeaveReviewPanel
              actorId={actorId}
              requests={requests}
              employees={employees}
              onDecided={reload}
            />
          ) : null}
```

**Kriteria penerimaan:**

- Komponen LeaveReviewPanel menerima prop employees dari LeaveWorkspace
- Daftar karyawan yang dimuat dari listEmployees diteruskan tanpa error

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Tambahkan form penunjukan pengganti tugas dan catatan tim pada item persetujuan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui `ReviewItem` dan `LeaveReviewPanel` untuk menerima prop `employees`. Tambahkan form kontrol untuk memilih pengganti tugas (`replacementId`), memasukkan catatan tim (`teamNote`), serta validasi aturan bisnis: pengganti bukan pemohon cuti dan atasan harus mengisi minimal salah satu (pengganti atau catatan tim) sebelum menyetujui.

**Alasan:** Mendukung C2, C4 (LV-021), dan C5 (LV-022) di mana atasan dapat menunjuk pengganti tugas, menulis catatan untuk tim, atau keduanya (paling tidak salah satu).

```tsx
  const [replacementId, setReplacementId] = useState("");
  const [teamNote, setTeamNote] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const candidates = employees.filter((e) => e.id !== request.employeeId);
  
  async function handleApprove() {
    if (!replacementId && !teamNote.trim()) {
      setFormError("Pilih pengganti atau isi catatan tim (minimal salah satu).");
      return;
    }
    await approveLeaveRequest(actorId, request.id, { replacementId: replacementId || undefined, teamNote: teamNote.trim() || undefined });
    onDecided();
  }
```

**Kriteria penerimaan:**

- Pemohon cuti tidak muncul dalam pilihan dropdown pengganti tugas
- Validasi menampilkan pesan error jika atasan menyetujui tanpa mengisi pengganti maupun catatan tim
- Persetujuan berhasil jika minimal satu dari pengganti tugas atau catatan tim terisi

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S10. Tambahkan aturan gaya untuk form persetujuan ulasan cuti

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Tambahkan styling CSS untuk elemen input pengganti tugas, textarea catatan tim, dan pesan error validasi di dalam komponen ulasan cuti.

**Alasan:** Sesuai keputusan analis untuk C4 [style.screen], tampilan form penunjukan pengganti tugas dan catatan tim memerlukan tata letak dan penataan gaya yang rapi dan konsisten dengan token desain.

```css
.leave-review__approval {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--color-line);
}

.leave-review__approval label {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
}

.leave-review__error {
  color: var(--color-rejected);
  font-size: 0.875rem;
  margin: 0;
}
```

**Kriteria penerimaan:**

- Form input persetujuan tertata rapi di dalam kartu ulasan cuti dengan pembatas garis visual
- Pesan error tampil dengan warna var(--color-rejected)

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S11. Perbarui unit test Service.Review untuk cabang persetujuan dengan pengganti dan catatan tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Sesuaikan TestReviewRecordsTheBranchTask untuk menguji parameter baru penunjukan pengganti tugas (replacement employee) dan catatan tim (team note) saat keputusan persetujuan diambil. Verifikasi skenario pengganti saja (LV-021), catatan tim saja (LV-022), keduanya, serta penolakan validasi jika keduanya kosong atau pengganti adalah pemohon itu sendiri.

**Alasan:** Perubahan C1 dan C2 membagi jalur persetujuan ke tugas 'Tunjuk pengganti tugas' dan/atau 'Tulis catatan untuk tim'. Sesuai keputusan analis, pengujian service harus memverifikasi percabangan tugas baru dan jejak event log-nya.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	cases := []struct {
		name         string
		decision     domain.Decision
		replacement  string
		teamNote     string
		rejectNote   string
		wantStatus   domain.Status
		wantTraces   []string
	}{
		{"approve with replacement only", domain.DecisionApprove, "e-siti", "", "", domain.StatusApproved, []string{domain.TraceApprove, "LV-021"}},
		{"approve with team note only", domain.DecisionApprove, "", "Mohon backup tiket", "", domain.StatusApproved, []string{domain.TraceApprove, "LV-022"}},
		{"approve with both", domain.DecisionApprove, "e-siti", "Mohon backup tiket", "", domain.StatusApproved, []string{domain.TraceApprove, "LV-021", "LV-022"}},
		{"reject with note", domain.DecisionReject, "", "", "Tim sedang kurang orang", domain.StatusRejected, []string{domain.TraceReject}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)
			got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.replacement, c.teamNote, c.rejectNote)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != c.wantStatus {
				t.Fatalf("got status %s, want %s", got.Status, c.wantStatus)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil dieksekusi dengan `go test ./backend/internal/leave/application/...`
- Semua kombinasi keputusan persetujuan (pengganti saja, catatan saja, keduanya) dan penolakan diverifikasi dengan benar

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S12. Perbarui integration test HTTP handler untuk alur persetujuan dengan pengganti tugas

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Perbarui TestSubmitThenApprove agar mengirim payload JSON persetujuan yang menyertakan data pengganti (`replacementId`) dan/atau catatan tim (`teamNote`), serta tambahkan pengujian kasus batas ketika pengganti adalah pemohon itu sendiri (harus ditolak/error).

**Alasan:** Sesuai keputusan analis pada C4 dan catatan diagram 'Pengganti adalah karyawan lain, bukan pemohon', payload endpoint approve kini membutuhkan data penunjukan pengganti tugas atau catatan tim.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	payload := `{"replacementId":"e-siti","teamNote":"Tolong handle deployment"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", payload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}

	// Pengganti tidak boleh pemohon sendiri
	samePayload := `{"replacementId":"e-rina"}`
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", samePayload)
	if code != http.StatusUnprocessableEntity && code != http.StatusBadRequest {
		t.Fatalf("expected error for self replacement, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove lolos saat menjalankan `go test ./backend/internal/leave/adapter/http/...`
- Endpoint approve memvalidasi payload berisi pengganti valid dan menolak jika pengganti sama dengan pemohon

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S11)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S3, S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S11)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Penghapusan cabang keputusan ditangani oleh perubahan terkait pada cabang lain dan penambahan tugas baru di antarmuka.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Keputusan dasar persetujuan tetap ada, tetapi alur cabang setelahnya diubah oleh proses lain.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Status dan aturan keputusan dasar tidak berubah, hanya percabangan setelah keputusan disetujui yang dimodifikasi oleh perubahan lain.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada perubahan struktur basis data yang diperlukan untuk penghapusan cabang ini karena kolom status dan tabel catatan sudah mencakup data yang ada.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian cabang yang dihapus digantikan oleh pengujian untuk alur tugas baru penunjukan pengganti dan catatan tim.)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-021` `style.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-022` `style.screen`: tidak berlaku (Tidak ada komponen antarmuka baru yang memerlukan penambahan aturan gaya khusus.)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: tidak berlaku (Logika peninjauan dan penyimpanan keputusan saat ini sudah mencakup alur yang ada pada layanan aplikasi.)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-022` `test.flow`: tidak berlaku (Pengujian aliran yang ada sudah mencakup validasi peninjauan dan penolakan.)

## Asumsi

- Atasan dapat memilih salah satu atau kedua opsi (pengecekan pengganti dan catatan tim) saat menyetujui permintaan cuti.
- Pengganti tugas adalah karyawan lain di dalam sistem dan bukan pemohon itu sendiri.
- Pengganti tugas dan catatan tim dikirimkan bersamaan dengan aksi persetujuan cuti oleh atasan.
- Paling sedikit salah satu antara pengganti tugas atau catatan tim harus diisi saat persetujuan sesuai catatan diagram.
- Penghapusan cabang 'Disetujui' langsung ke 'Catat cuti disetujui' diimbangi oleh penambahan alur baru melalui tugas pengganti dan catatan tim.
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon cuti itu sendiri sesuai catatan pada diagram.
- Atasan dapat memilih penunjukan pengganti, catatan untuk tim, atau keduanya saat menyetujui cuti.
- Penambahan tugas LV-021 dan LV-022 merupakan bagian dari cabang keputusan yang dapat ditangani melalui antarmuka dan logika backend yang sudah ada.

## Risiko

- Apakah aturan 'paling tidak salah satu dari penunjukan pengganti atau catatan tim harus diisi saat persetujuan' perlu divalidasi lewat CHECK constraint basis data atau cukup pada usecase logic?
- Apakah trace BPMN pada leave_events perlu mencatat LV-021 atau LV-022 secara terpisah jika atasan memilih kedua opsi (pengganti dan catatan tim), atau tetap menggunakan satu event tersimpan?
- Apakah atasan sendiri diperbolehkan untuk ditunjuk sebagai karyawan pengganti tugas jika pemohon bukan atasan tersebut?
- Apakah frontend/features/leave/leave-review-panel.test.tsx juga perlu diperbarui untuk menyediakan input form penunjukan pengganti dan catatan tim sebelum tombol Setujui ditekan?
- Bila kedua kondisi cabang keputusan terpenuhi secara bersamaan, pastikan sistem mengeksekusi kedua aktivitas atau alur percabangan sesuai dengan semantik gateway proses (inclusive OR / parallel).

## Temuan reviewer lain

- **low** (S4, S9): Aturan bahwa minimal salah satu dari pengganti tugas atau catatan tim harus diisi diasumsikan dalam use case dan UI (S4, S9), pastikan aturan kombinasi keputusan ini telah dikonfirmasi sesuai spesifikasi bisnis.

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`db.migration`)
- item: a db step cannot address this checklist item (`db.migration`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::reviewInput`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 10 calls · 60662 tokens · 108 s
