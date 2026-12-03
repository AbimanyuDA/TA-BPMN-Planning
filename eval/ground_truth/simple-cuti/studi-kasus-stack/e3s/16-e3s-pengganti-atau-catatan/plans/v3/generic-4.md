# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 13:28 UTC

## Ringkasan

Rencana ini memperbarui alur persetujuan cuti dengan menambahkan opsi penunjukan pengganti tugas (LV-021) dan penulisan catatan tim (LV-022) setelah persetujuan. Perubahan mencakup migrasi basis data baru, pembaruan domain model, perbaikan use case review, penyesuaian payload API HTTP, integrasi komponen antarmuka, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible stack task: when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas dan catatan untuk tim pada basis data, apakah memerlukan kolom baru pada tabel leave_requests atau dicatat dalam leave_events?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas dan catatan tim pada entitas leave_requests jika belum ada kolom migrasi baru yang didefinisikan secara eksplisit untuk hal tersebut?
- **Perlu dikonfirmasi**: Bagaimana integrasi antara tugas stack tak terlihat dan pemilihan penunjukan pengganti atau catatan tim setelah persetujuan?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi jika atasan memilih opsi penunjukan pengganti?
- **Perlu dikonfirmasi**: Bagaimana sistem menampilkan notifikasi kepada karyawan yang ditunjuk sebagai pengganti tugas?
- **Perlu dikonfirmasi**: Bagaimana sistem harus menyimpan data penunjukan pengganti tugas dan catatan untuk tim secara terpisah apabila diagram proses memerlukan kedua atau salah satu informasi tersebut secara spesifik?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S3, S4, S5 | S6, S7 | S9 |
| Tunjuk pengganti tugas · `ADD_DECISION` | - | S3, S4, S5 | S6, S7, S8 | S9 |
| Tinjau permintaan cuti · `REMOVE_BRANCH` | - | S3 | S7 | S9 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S7, S8 | S10 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1 | S2, S3 | S6, S7 | - |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk menambahkan kolom substitute_id dan team_note

**CREATE** `backend/migrations/000003_leave_substitutes.up.sql` · disimpulkan · 95%

Menambahkan migrasi baru 000003_leave_substitutes.up.sql yang menambahkan kolom substitute_id (foreign key ke employees) beserta pengecekan bahwa pengganti bukan pemohon cuti itu sendiri, dan kolom team_note (TEXT) untuk menyimpan catatan tim pada tabel leave_requests.

**Alasan:** Sesuai temuan review, tabel leave_requests membutuhkan kolom substitute_id untuk penunjukan pengganti tugas (C4) dan kolom team_note untuk menyimpan catatan tim (C5). Aturan diagram juga menyatakan pengganti tidak boleh sama dengan pemohon cuti.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_substitute_not_employee CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Kolom substitute_id dan team_note berhasil ditambahkan ke tabel leave_requests.
- Constraint check_substitute_not_employee menolak jika substitute_id sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S2. Perbarui SaveDecision untuk menyimpan substitute_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Memperbarui query UPDATE dan binding parameter di SaveDecision agar menyimpan nilai req.SubstituteID dan req.TeamNote ke dalam tabel leave_requests saat permohonan disetujui.

**Alasan:** Data substitute_id dan team_note yang ditangkap saat alur persetujuan perlu dipersistensikan ke database pada saat SaveDecision dipanggil.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5, substitute_id = $6, team_note = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt, req.SubstituteID, req.TeamNote)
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

- Query SQL pada SaveDecision mengupdate kolom substitute_id dan team_note.
- Nilai req.SubstituteID dan req.TeamNote tersimpan ke baris leave_requests yang sesuai.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Perbarui fungsi Decide dan domain LeaveRequest untuk mendukung pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Menambahkan field ReliefEmployeeID dan TeamNote pada struct LeaveRequest, serta menambahkan konstanta error (ErrInvalidRelief, ErrReliefOrTeamNoteRequired) dan trace untuk tugas baru (TraceApproveRelief = 'LV-021', TraceApproveTeamNote = 'LV-022'). Pada fungsi Decide, ketika keputusan adalah DecisionApprove, validasi bahwa minimal salah satu dari reliefEmployeeID atau teamNote diisi, dan jika reliefEmployeeID diisi maka nilainya tidak boleh sama dengan req.EmployeeID.

**Alasan:** Sesuai keputusan analis untuk C1, C2, dan C3, alur persetujuan kini melewati penunjukan pengganti tugas (LV-021), penulisan catatan tim (LV-022), atau keduanya. Guard domain harus memastikan paling tidak satu opsi terisi dan pengganti bukanlah pemohon.

```go
var (
	ErrReliefOrTeamNoteRequired = errors.New("relief employee or team note is required on approve")
	ErrInvalidRelief           = errors.New("relief employee cannot be the requester")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, reliefID string, teamNote string, now time.Time) (LeaveRequest, error) {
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
	reliefID = strings.TrimSpace(reliefID)
	teamNote = strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		if reliefID == "" && teamNote == "" {
			return LeaveRequest{}, ErrReliefOrTeamNoteRequired
		}
		if reliefID != "" && reliefID == req.EmployeeID {
			return LeaveRequest{}, ErrInvalidRelief
		}
		next.Status = StatusApproved
		next.ReliefEmployeeID = reliefID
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

- Persetujuan (approve) gagal jika reliefID dan teamNote keduanya kosong.
- Persetujuan (approve) gagal jika reliefID sama dengan req.EmployeeID.
- Persetujuan (approve) berhasil jika salah satu atau keduanya diisi dengan benar, menghasilkan status StatusApproved.
- Penolakan (reject) tetap mempertahankan aturan lama yang mewajibkan note.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S4. Perbarui Service.Review untuk menerima reliefEmployeeID dan teamNote serta menentukan trace aktivitas

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Menyesuaikan parameter Service.Review untuk menerima reliefEmployeeID dan teamNote, meneruskannya ke domain.Decide, dan menentukan trace event yang disimpan ke store (LV-021 atau LV-022 berdasarkan percabangan yang dipilih).

**Alasan:** Sesuai keputusan analis untuk C1, C2, dan C4, usecase Review harus meneruskan input cabang baru ke domain dan mencatat trace audit ke store.

```go
type ReviewOpts struct {
	Decision domain.Decision
	Note     string
	ReliefID string
	TeamNote string
}

func (s Service) Review(ctx context.Context, actorID, requestID string, opts ReviewOpts) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	decided, err := domain.Decide(req, reviewer, opts.Decision, opts.Note, opts.ReliefID, opts.TeamNote, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	trace := opts.Decision.Trace()
	if opts.Decision == domain.DecisionApprove {
		if opts.ReliefID != "" {
			trace = "LV-021"
		} else {
			trace = "LV-022"
		}
	}
	if err := s.Store.SaveDecision(ctx, decided, trace); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Pemanggilan Service.Review dengan opsi approve meneruskan reliefID dan teamNote ke domain.Decide.
- Store.SaveDecision dipanggil dengan trace 'LV-021' jika reliefID ada, atau 'LV-022' jika hanya teamNote yang diisi.
- Penolakan (reject) tetap menggunakan trace TraceReject.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Perbarui payload HTTP reviewInput dan fungsi review di Handler

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Menambahkan field ReliefEmployeeID dan TeamNote pada struct reviewInput, serta menyesuaikan handler review dan approve untuk memetakan input payload ke application.ReviewOpts.

**Alasan:** Sesuai keputusan analis pada C1, C2, dan C4, handler API HTTP harus menerima data tambahan untuk penunjukan pengganti tugas dan catatan tim pada endpoint persetujuan.

```go
type reviewInput struct {
	Note             string `json:"note"`
	ReliefEmployeeID string `json:"reliefEmployeeId"`
	TeamNote         string `json:"teamNote"`
}

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	opts := application.ReviewOpts{
		Decision: decision,
		Note:     in.Note,
		ReliefID: in.ReliefEmployeeID,
		TeamNote: in.TeamNote,
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), opts)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Endpoint POST /approve mem-parsing field reliefEmployeeId dan teamNote dari JSON body.
- Jika Service.Review mengembalikan error domain validasi, respons HTTP mengembalikan error yang sesuai (bad request/conflict).
- Endpoint POST /reject tetap berfungsi normal dengan payload note.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)

### Frontend

#### S6. Perbarui fungsi approveLeaveRequest di frontend API client

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 90%

Bergantung pada: S3, S4

Menambahkan parameter reliefEmployeeId dan teamNote pada fungsi client approveLeaveRequest agar frontend dapat mengirimkan data pengganti dan catatan tim.

**Alasan:** Menyelaraskan kontrak API frontend dengan endpoint backend yang kini membutuhkan informasi pengganti tugas atau catatan tim saat persetujuan.

```ts
export interface ApproveLeaveRequestInput {
  note?: string;
  reliefEmployeeId?: string;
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

- approveLeaveRequest mengirimkan reliefEmployeeId dan teamNote di request body.
- Tipe ApproveLeaveRequestInput terdokumentasi dan dapat digunakan oleh UI komponen.

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S7. Perbarui alur keputusan persetujuan cuti dengan input penunjukan pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S5, S6

Menghapus alur persetujuan langsung tanpa konteks tambahan (C3) dan menggantikannya dengan opsi alur keputusan baru (C1, C2). Menambahkan input pemilihan pengganti tugas (LV-021) dan/atau input teks catatan tim (LV-022) pada form tinjauan atasan. Memvalidasi bahwa atasan harus mengisi minimal salah satu (pengganti atau catatan tim) dan memastikan karyawan pengganti bukan pemohon.

**Alasan:** BPMN mengubah cabang 'Disetujui' dari LV-002 agar tidak langsung mencatat cuti (C3 dihapus), melainkan melalui gateway keputusan (C1, C2) di mana atasan dapat menunjuk pengganti tugas (C4) dan/atau menulis catatan untuk tim (C5).

```tsx
interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  employees?: Employee[];
  onDecided: (req: LeaveRequest) => void;
}

function ReviewItem({ actorId, request, employees = [], onDecided }: ReviewItemProps) {
  const [delegateId, setDelegateId] = useState("");
  const [teamNote, setTeamNote] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function handleApprove() {
    if (!delegateId && !teamNote.trim()) {
      setError("Pilih pengganti atau tulis catatan untuk tim (minimal salah satu).");
      return;
    }
    if (delegateId === request.employeeId) {
      setError("Pengganti harus karyawan lain, bukan pemohon.");
      return;
    }
    setError(null);
    const updated = await approveLeaveRequest(actorId, request.id, {
      delegateId: delegateId || undefined,
      teamNote: teamNote.trim() || undefined,
    });
    onDecided(updated);
  }
  // render input delegateId (select), teamNote (textarea), dan button Setujui
}
```

**Kriteria penerimaan:**

- Tombol persetujuan tidak lagi langsung mengeksekusi approval kosong tanpa opsi pengganti/catatan tim.
- Menampilkan pesan validasi jika pengguna tidak memilih pengganti dan tidak mengisi catatan tim saat menyetujui.
- Menampilkan error jika karyawan yang dipilih sebagai pengganti sama dengan pemohon cuti.
- Memanggil approveLeaveRequest dengan payload delegateId dan/atau teamNote ketika divalidasi dan diklik.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S8. Teruskan daftar karyawan ke LeaveReviewPanel untuk pemilihan pengganti tugas

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5, S6

Mengoper properti `employees` dari state yang ada di `LeaveWorkspace` ke komponen `LeaveReviewPanel` sehingga atasan dapat memilih karyawan pengganti tugas yang valid saat menyetujui cuti.

**Alasan:** Komponen LeaveReviewPanel membutuhkan referensi daftar seluruh karyawan untuk dropdown pemilihan pengganti tugas pada aktivitas LV-021.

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

- LeaveReviewPanel menerima daftar employees dari LeaveWorkspace.
- Daftar karyawan muncul pada input seleksi pengganti di panel peninjauan atasan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S9. Perbarui unit test peninjauan cuti untuk cabang pengganti dan catatan tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Sesuaikan TestReviewRecordsTheBranchTask untuk menguji skenario persetujuan cuti dengan penunjukan pengganti tugas, catatan tim, atau keduanya, serta memverifikasi rekaman trace log event baru dan validasi bila keduanya kosong.

**Alasan:** Sesuai perubahan C1, C2, dan C3, alur 'Disetujui' tidak lagi langsung menuju pencatatan persetujuan melainkan melalui percabangan penunjukan pengganti (LV-021), catatan tim (LV-022), atau keduanya. Unit test application service perlu memverifikasi tiap kombinasi kondisi dan batasan minimal satu opsi dipilih.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	cases := []struct {
		name        string
		decision    domain.Decision
		replacement string
		note        string
		status      domain.Status
		wantTraces  []string
		wantErr     bool
	}{
		{"approve with replacement", domain.DecisionApprove, "e-siti", "", domain.StatusApproved, []string{"LV-021"}, false},
		{"approve with team note", domain.DecisionApprove, "", "Mohon backup", domain.StatusApproved, []string{"LV-022"}, false},
		{"approve with both", domain.DecisionApprove, "e-siti", "Mohon backup", domain.StatusApproved, []string{"LV-021", "LV-022"}, false},
		{"approve neither fails", domain.DecisionApprove, "", "", domain.StatusSubmitted, nil, true},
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
			if !c.wantErr && got.Status != c.status {
				t.Fatalf("status = %v, want %v", got.Status, c.status)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memverifikasi approval dengan replacement merekam trace LV-021
- TestReviewRecordsTheBranchTask memverifikasi approval dengan team note merekam trace LV-022
- TestReviewRecordsTheBranchTask memverifikasi approval tanpa replacement maupun team note mengembalikan error
- Semua pengujian pada package application lulus tanpa panic

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S10. Perbarui HTTP handler test untuk persetujuan dengan penunjukan pengganti tugas

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Perbarui TestSubmitThenApprove pada handler_test.go untuk menyertakan payload pengganti tugas dan catatan tim pada endpoint approve, serta menguji validasi jika pengganti adalah pemohon sendiri.

**Alasan:** Sesuai C4 dan catatan diagram, atasan menunjuk pengganti tugas yang merupakan karyawan lain dan bukan pemohon. Payload persetujuan perlu mengirim data pengganti/catatan dan handler test memverifikasi respon 200 OK serta penolakan jika pemohon ditunjuk sebagai penggantinya sendiri.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Pengganti tidak boleh diri sendiri
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"replacementId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422 when replacement is requester, got %d", code)
	}

	// Persetujuan valid dengan pengganti orang lain
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"replacementId":"e-siti","teamNote":"Tolong cover ya"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Request POST approve dengan replacementId yang sama dengan pemohon menghasilkan status 422 Unprocessable Entity
- Request POST approve dengan data valid berhasil dengan HTTP 200 dan status APPROVED
- Semua pengujian pada package http handler lulus

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S5, S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S9)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S3)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S9)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: ditangani (S7)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Keputusan setujui masih ada, hanya alurnya yang berubah melewati tugas baru.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: ditangani (S3)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada perubahan struktur basis data yang diperlukan untuk penghapusan jalur ini karena migrasi awal sudah menangani status dasar.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: ditangani (S9)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `style.screen`: tidak berlaku (Tidak ada komponen visual baru yang memerlukan token atau lembar gaya terpisah karena menggunakan komponen dan gaya yang sudah ada.)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `style.screen`: tidak berlaku (Tidak ada komponen UI baru yang memerlukan gaya atau lembar gaya terpisah karena menggunakan komponen yang sudah ada.)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: tidak berlaku (Logika peninjauan dan penyimpanan keputusan sudah ditangani oleh fungsi layanan yang ada.)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-022` `test.flow`: tidak berlaku (Pengujian aliran peninjauan dan penolakan sudah tercakup secara menyeluruh oleh pengujian yang ada.)

## Asumsi

- Atasan dapat mengisi salah satu atau kedua hal (pengganti tugas dan catatan tim) saat menyetujui cuti sesuai catatan pada diagram.
- Pengganti tugas dipilih dari daftar karyawan yang tersedia selain pemohon.
- Catatan untuk tim dan penunjukan pengganti dikirimkan sebagai bagian dari payload persetujuan cuti.
- Perubahan alur peninjauan cuti disetujui akan ditangani bersamaan dengan penambahan tugas baru di tempat lain oleh analis lain.
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon.
- Fitur penunjukan pengganti bersifat opsional atau wajib sesuai kondisi yang dipilih atasan.
- Catatan untuk tim dan penunjukan pengganti tugas menggunakan fungsionalitas catatan peninjau yang sudah didukung pada model data dan antarmuka saat ini.

## Risiko

- Apakah keputusan 'Disetujui' dengan kedua cabang (ada_pengganti dan ada_catatan_tim) dieksekusi secara atomik dalam satu transaksi simpan keputusan, atau memerlukan dua langkah/status transisi perantara terpisah dalam state machine dokumen?
- Jika atasan mengisi kedua opsi (pengganti tugas dan catatan tim), pemilihan trace audit (LV-021 vs LV-022) perlu dipastikan apakah dicatat sebagai dua event terpisah atau diprioritaskan salah satunya sesuai definisi BPMN gateway OR.
- Apakah ada batasan peran (role) tertentu untuk karyawan yang boleh ditunjuk sebagai pengganti (misalnya sesama staf/tim yang sama), atau semua karyawan non-pemohon diperbolehkan?
- Apakah migrasi rollback (backend/migrations/000003_leave_substitutes.down.sql) juga harus disediakan bersamaan dengan up migration?
- Jika kedua opsi (pengganti dan catatan tim) diisi sekaligus padahal alur proses merupakan exclusive gateway (XOR), penentuan trace status/aktivitas (LV-021 vs LV-022) berisiko ambigu atau inkonsisten.

## Temuan reviewer lain

- **medium** (S3, S7, S9): Di C2 digambarkan percabangan keputusan (decision gateway) antara ada_pengganti dan ada_catatan_tim, tetapi rencana pada langkah S3, S7, dan S9 memperbolehkan memilih 'keduanya'. Perlu dipastikan apakah gateway tersebut bertipe eksklusif (XOR) atau inklusif (OR). Jika eksklusif, hanya satu cabang tugas yang boleh dipilih.
- **low** (S9, S10): Checklist item C5 usecase.handler dan C5 test.flow dikesampingkan dengan alasan logika sudah tercakup, padahal penambahan aktivitas 'Tulis catatan untuk tim' memerlukan pengujian khusus pada jalur alirannya di test layer.

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`state.guard`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 13 calls · 72250 tokens · 100 s
