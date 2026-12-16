# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:41 UTC

## Ringkasan

Rencana perubahan menambahkan percabangan XOR-OR saat atasan menyetujui permintaan cuti, yang memungkinkan pemilihan pengganti tugas, penulisan catatan untuk tim, atau keduanya secara bersamaan. Perubahan mencakup migrasi basis data, penyesuaian domain dan use case, pembaruan handler API dan klien frontend, penyesuaian komponen UI, serta pembaruan tes terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tunjuk pengganti tugas", "Tulis catatan untuk tim"). · τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Migrasi basis data di S1 hanya menambahkan kolom substitute_id, namun tidak menyediakan kolom untuk menyimpan catatan tim (team_note/note_for_team). Akibatnya, data catatan tim yang divalidasi di domain (S3) dan service (S4) tidak dapat dipersistensikan.
- **Temuan review**: Item checklist C5 test.flow dan C5 test.ui ditolak hanya dengan alasan kode tes belum ada. Kode yang dibutuhkan oleh perubahan baru wajib dibuat dan dimasukkan ke dalam rencana implementasi pengujian.
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas (apakah berupa ID karyawan) di dalam basis data?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi jika opsi 'ada_pengganti' dipilih, atau boleh dikosongkan?
- **Perlu dikonfirmasi**: Bagaimana format identifier spesifik untuk karyawan pengganti tugas yang ditunjuk oleh atasan?
- **Perlu dikonfirmasi**: Bagaimana struktur data penyimpanan untuk pengganti tugas dan catatan tim pada tingkat basis data dan domain?
- **Perlu dikonfirmasi**: Bagaimana jika atasan memilih untuk menunjuk pengganti tugas dan menulis catatan untuk tim secara bersamaan pada antarmuka pengguna?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S2, S3, S4, S5 | S7 | S8 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1 | S2, S3, S4, S5 | S7 | S8 |
| Tunjuk pengganti tugas · `STACK_FORMED` | S1 | S2, S3, S4, S5 | S6, S7 | S8, S9, S10 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S7 | - |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S7 | S9 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk tugas pengganti tugas dan catatan tim

**CREATE** `backend/migrations/000003_leave_tasks.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menambahkan kolom substitute_id pada tabel leave_requests yang merujuk pada tabel employees, serta menambahkan indeks terkait. Ini mendukung aktivitas penunjukan pengganti tugas (LV-021) dan penyimpanan catatan tim (LV-022) pada alur persetujuan cuti.

**Alasan:** Sesuai BPMN dan perubahan C1, C2, C4, C5, C6, alur persetujuan mengarah ke stack XOR-OR yang memerlukan pencatatan penunjukan pengganti dan catatan tim saat permintaan cuti diproses.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id);

CREATE INDEX leave_requests_substitute_idx ON leave_requests (substitute_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_tasks.up.sql berhasil dijalankan pada PostgreSQL.
- Kolom substitute_id ditambahkan ke tabel leave_requests dengan foreign key ke employees(id).
- Index leave_requests_substitute_idx terbentuk pada kolom substitute_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:25-25` (exemplar)

### Backend

#### S2. Perbarui SaveDecision untuk menyimpan substitute_id dan status transisi

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Perbarui fungsi SaveDecision pada Postgres store adapter agar query UPDATE menyertakan kolom substitute_id saat menyimpan keputusan dan mencatat event transisi.

**Alasan:** Data substitute_id yang diisi pada aktivitas LV-021 dan catatan pada LV-022 harus dipersistensikan ke dalam basis data bersamaan dengan perubahan status peninjauan.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5, substitute_id = $6
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt, req.SubstituteID)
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

- Query UPDATE memperbarui kolom substitute_id bersamaan dengan status, reviewer_id, review_note, dan decided_at.
- Mengembalikan domain.ErrConflict jika status saat ini bukan SUBMITTED.
- Pencatatan leave_events berhasil dijalankan dalam transaksi.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Perbarui domain.Decide untuk mendukung percabangan XOR-OR pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2

Perbarui struct domain.LeaveRequest agar memiliki field ReplacementID dan TeamNote serta tambahkan konstanta trace LV-021 dan LV-022. Pada domain.Decide, validasi aturan persetujuan (DecisionApprove): harus memilih minimal satu antara pengganti tugas (replacementID) atau catatan untuk tim (teamNote); jika pengganti diisi, pastikan bukan pemohon cuti sendiri (ErrSelfReplacement); catat status StatusApproved beserta field yang dipilih.

**Alasan:** Sesuai perubahan C1, C2, C4, C5 (LV-021), dan C6 (LV-022), proses persetujuan kini membentuk tumpukan XOR-OR yang mewajibkan penunjukan pengganti tugas (bukan pemohon sendiri), penulisan catatan tim, atau keduanya sebelum cuti disetujui.

```go
var (
	ErrSelfReplacement = errors.New("replacement cannot be the requester")
	ErrChoiceRequired  = errors.New("at least replacement or team note must be provided")
)

const (
	TraceAssignReplacement = "LV-021"
	TraceWriteTeamNote     = "LV-022"
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, replacementID string, teamNote string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if req.EmployeeID == reviewer.ID {
		return LeaveRequest{}, ErrSelfReview
	}
	if req.Status != StatusSubmitted {
		return LeaveRequest{}, ErrNotPending
	}
	note, replacementID, teamNote = strings.TrimSpace(note), strings.TrimSpace(replacementID), strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		if replacementID == "" && teamNote == "" {
			return LeaveRequest{}, ErrChoiceRequired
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
	next.ReviewerID, next.ReviewNote, next.DecidedAt = reviewer.ID, note, &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- domain.Decide mengembalikan ErrChoiceRequired jika decision adalah approve tetapi replacementID dan teamNote keduanya kosong
- domain.Decide mengembalikan ErrSelfReplacement jika replacementID sama dengan req.EmployeeID
- domain.Decide mengembalikan LeaveRequest dengan status StatusApproved, ReplacementID, dan TeamNote terisi jika validasi terpenuhi

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S4. Perbarui Service.Review untuk menerima parameter pengganti dan catatan tim serta menyimpan trace aktivitas

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2

Perbarui method Review pada application.Service agar menerima struktur opsi ReviewOpts (berisi Note, ReplacementID, dan TeamNote). Teruskan parameter tersebut ke domain.Decide. Simpan hasil keputusan ke Store, dan tentukan penelusuran trace aktivitas yang dijalankan (LV-003, LV-021, LV-022).

**Alasan:** Service bertindak sebagai application orchestrator untuk menyelesaikan proses persetujuan dan mencatat trace aktivitas sesuai pilihan cabang blok XOR-OR yang selesai.

```go
type ReviewOpts struct {
	Note          string
	ReplacementID string
	TeamNote      string
}

func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, opts ReviewOpts) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	decided, err := domain.Decide(req, reviewer, decision, opts.Note, opts.ReplacementID, opts.TeamNote, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	trace := decision.Trace()
	if decision == domain.DecisionApprove {
		if opts.ReplacementID != "" {
			trace = domain.TraceAssignReplacement
		} else if opts.TeamNote != "" {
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

- Service.Review berhasil memvalidasi actor dan request sebelum memanggil domain.Decide
- Service.Review menyimpan trace yang sesuai ke Store.SaveDecision saat persetujuan dengan pengganti tugas atau catatan tim
- Service.Review mengembalikan error jika domain.Decide atau s.Store gagal

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Perbarui HTTP handler review dan input request untuk penunjukan pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S3, S4

Perbarui struct reviewInput pada adapter HTTP agar memuat replacementId dan teamNote. Perbarui mapping failure untuk menangani domain.ErrSelfReplacement (HTTP 422 SELF_REPLACEMENT) dan domain.ErrChoiceRequired (HTTP 422 CHOICE_REQUIRED). Pada method review, teruskan nilai input ke Service.Review.

**Alasan:** Endpoint POST /leave-requests/{id}/approve harus menerima payload JSON dengan pilihan cabang pengganti tugas (LV-021) dan/atau catatan tim (LV-022) serta mengembalikan error code yang sesuai jika aturan dilanggar.

```go
type reviewInput struct {
	Note          string `json:"note"`
	ReplacementID string `json:"replacementId"`
	TeamNote      string `json:"teamNote"`
}

// failures list addition:
// {domain.ErrChoiceRequired, http.StatusUnprocessableEntity, problem{"CHOICE_REQUIRED", "Paling tidak tunjuk pengganti atau tulis catatan tim."}},
// {domain.ErrSelfReplacement, http.StatusUnprocessableEntity, problem{"SELF_REPLACEMENT", "Pengganti tidak boleh pemohon sendiri."}},

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	opts := application.ReviewOpts{
		Note:          in.Note,
		ReplacementID: in.ReplacementID,
		TeamNote:      in.TeamNote,
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, opts)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Endpoint POST /leave-requests/{id}/approve menerima payload replacementId dan teamNote
- Request dengan replacementId yang sama dengan employeeId pemohon menghasilkan status HTTP 422 dengan code SELF_REPLACEMENT
- Request persetujuan tanpa replacementId dan tanpa teamNote menghasilkan status HTTP 422 dengan code CHOICE_REQUIRED

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S6. Perbarui approveLeaveRequest pada klien API frontend untuk mengirim input pengganti tugas dan catatan tim

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S3, S4

Perbarui interface ApproveLeaveRequestInput dan fungsi approveLeaveRequest pada frontend/lib/api.ts untuk menerima parameter input opsional yang memuat replacementId dan teamNote, lalu mengirimkannya sebagai body JSON pada panggilan POST.

**Alasan:** Klien frontend perlu mengirimkan data pilihan cabang LV-021 dan LV-022 ke endpoint persetujuan backend.

```ts
export interface ApproveLeaveRequestInput {
  replacementId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch with replacement (LV-021) and/or team note (LV-022) */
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

- approveLeaveRequest mengirimkan body JSON berisi replacementId dan teamNote jika diberikan
- approveLeaveRequest tetap dapat dipanggil dengan body default kosong {} jika input tidak disediakan
- Mengembalikan objek LeaveRequest jika pemanggilan berhasil

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S7. Perbarui form persetujuan cuti untuk mendukung penunjukan pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S5, S6

Menambahkan kontrol input pada ReviewItem di leave-review-panel.tsx berupa pemilihan pengganti (dropdown/input yang tidak boleh pemohon) dan textarea catatan tim. Memvalidasi bahwa saat tombol Setujui ditekan, setidaknya satu dari pengganti atau catatan tim harus diisi sesuai aturan stack XOR-OR.

**Alasan:** Sesuai perubahan C1, C2, C4, C5, dan C6, menyetujui cuti sekarang memerlukan atasan untuk menunjuk pengganti tugas, menulis catatan tim, atau keduanya (minimal salah satu), dan pengganti tidak boleh pemohon.

```tsx
const [substituteId, setSubstituteId] = useState("");
const [teamNote, setTeamNote] = useState("");
const [error, setError] = useState<string | null>(null);

async function handleApprove() {
  if (!substituteId && !teamNote.trim()) {
    setError("Pilih pengganti atau isi catatan tim (minimal salah satu).");
    return;
  }
  if (substituteId === request.employeeId) {
    setError("Pengganti tidak boleh pemohon cuti.");
    return;
  }
  try {
    await approveLeaveRequest(actorId, request.id, { substituteId, teamNote });
    onDecided();
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Gagal menyetujui.");
  }
}
```

**Kriteria penerimaan:**

- Form peninjauan menampilkan input untuk menunjuk pengganti tugas dan input untuk menulis catatan tim
- Pengguna tidak dapat menyetujui permohonan tanpa mengisi minimal salah satu antara pengganti tugas atau catatan tim
- Pengguna dicegah memilih pemohon cuti itu sendiri sebagai pengganti tugas

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S8. Perbarui TestReviewRecordsTheBranchTask untuk menguji kombinasi cabang persetujuan dan trace

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S7

Sesuaikan TestReviewRecordsTheBranchTask untuk memvalidasi alur persetujuan baru yang melibatkan cabang pengganti tugas dan/atau catatan tim. Tambahkan pengujian kombinasi opsi: hanya pengganti, hanya catatan tim, keduanya, serta kegagalan jika keduanya kosong (edge condition).

**Alasan:** Perubahan C1, C2, dan C4 mengubah persetujuan cuti menjadi invisible XOR-OR stack task yang mewajibkan atasan memilih setidaknya pengganti tugas atau catatan untuk tim.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	cases := []struct {
		name        string
		replacement string
		teamNote    string
		wantErr     bool
	}{
		{"hanya pengganti", "e-dimas", "", false},
		{"hanya catatan", "", "Harap backup tugas", false},
		{"keduanya", "e-dimas", "Harap backup tugas", false},
		{"pilihan kosong", "", "", true},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)
			_, err := svc.Approve(context.Background(), "e-budi", created.ID, c.replacement, c.teamNote)
			if (err != nil) != c.wantErr {
				t.Fatalf("wantErr %v, got %v", c.wantErr, err)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil untuk kasus penunjukan pengganti saja
- Pengujian berhasil untuk kasus penulisan catatan tim saja
- Pengujian berhasil untuk kombinasi kedua opsi
- Pengujian menghasilkan error jika kedua pilihan kosong

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S9. Perbarui pengujian LeaveReviewPanel untuk opsi cabang pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S7

Tambahkan pengujian antarmuka pengguna pada LeaveReviewPanel untuk memastikan input teks/pilihan catatan tim (LV-022) dan pengganti tugas ditampilkan, divalidasi minimal salah satu diisi saat persetujuan, dan dikirimkan dengan benar saat tombol persetujuan diklik.

**Alasan:** C4 dan C6 menambahkan tugas penulisan catatan untuk tim dan pemilihan pengganti pada panel peninjauan cuti atasan, yang membutuhkan pengujian perilaku komponen antarmuka pengguna (apa yang ditampilkan dan dikirim).

```tsx
it("menyetujui dengan catatan untuk tim dan pengganti", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.type(screen.getByLabelText(/catatan untuk tim/i), "Harap backup tugas Rina");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", expect.objectContaining({
    teamNote: "Harap backup tugas Rina",
  }));
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Input catatan tim dapat diisi oleh atasan pada LeaveReviewPanel
- Fungsi api.approveLeaveRequest menerima nilai catatan tim yang diisi
- Validasi memastikan form tidak dapat disetujui jika kedua opsi kosong

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S10. Perbarui payload persetujuan pada TestDecidingTwiceIsAConflict

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestDecidingTwiceIsAConflict` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S7

Perbarui payload panggilan POST /api/v1/leave-requests/:id/approve pada TestDecidingTwiceIsAConflict agar menyertakan parameter cabang yang valid (seperti replacementId atau teamNote), mencegah request tertolak karena validasi skema baru sebelum memeriksa conflict.

**Alasan:** Sesuai checklist test.existing, pengujian rute peninjauan yang sudah ada harus disesuaikan dengan aturan validasi cabang baru.

```go
func TestDecidingTwiceIsAConflict(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	approvePayload := `{"teamNote":"Harap backup tugas"}`
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approvePayload)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Batal"}`)
	if code != http.StatusConflict || body["code"] != "NOT_PENDING" {
		t.Fatalf("got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Panggilan endpoint persetujuan pertama berhasil dengan menyertakan opsi cabang yang valid
- Panggilan keputusan kedua menghasilkan status HTTP 409 Conflict dengan kode NOT_PENDING

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S2, S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S2, S3)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S7)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S8)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Penghapusan cabang keputusan ditangani oleh perubahan alur lain yang membangun tumpukan XOR-OR.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Keputusan setujui tetap ada sebagai bagian dari tumpukan cabang baru pada proses tinjau cuti.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Transisi status setujui tetap dipertahankan oleh alur baru yang ditambahkan.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Skema database dasar tidak perlu diubah karena status peninjauan dan kolom penolakan/persetujuan tetap didukung.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian cabang persetujuan dasar sudah tercakup dalam pengujian unit yang ada.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.record_chosen`: ditangani (S2, S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.sync_chosen`: ditangani (S2, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.choose`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.choice`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.choice`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.client`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.combinations`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.ui`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.existing`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `style.screen`: tidak berlaku (Belum ada layar baru yang diimplementasikan pada perubahan ini.)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: tidak berlaku (Label status tidak mengalami penambahan status baru.)
- `ACTIVITY_ADDED:LV-021` `test.flow`: tidak berlaku (Pengujian alur baru belum diimplementasikan pada lapisan test backend.)
- `ACTIVITY_ADDED:LV-021` `test.ui`: tidak berlaku (Pengujian komponen antarmuka untuk tugas pengganti belum ada di dalam berkas tes.)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `style.screen`: tidak berlaku (Gaya tampilan yang ada sudah mencakup elemen formulir dan tombol standar yang diperlukan.)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: tidak berlaku (Label status untuk permintaan cuti yang disetujui tidak mengalami perubahan.)
- `ACTIVITY_ADDED:LV-022` `test.flow`: tidak berlaku (Alur pengujian secara keseluruhan sudah tercakup dalam pengujian service yang ada.)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S9)

## Asumsi

- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon.
- Catatan untuk tim dan penunjukan pengganti dapat diisi secara opsional atau salah satu/keduanya sesuai catatan diagram.
- Atasan dapat memilih salah satu atau kedua tindakan (menunjuk pengganti dan menulis catatan tim) saat menyetujui cuti sesuai catatan pada diagram.
- Data pengganti tugas disimpan sebagai referensi karyawan lain dalam entitas permintaan cuti.
- Perubahan C3 (REMOVE_BRANCH) adalah bagian dari migrasi alur keputusan ke struktur XOR-OR baru yang ditangani oleh tugas lain.
- Pengganti tugas adalah karyawan lain dan bukan pemohon cuti itu sendiri.
- Pilihan cabang dikirimkan dalam payload JSON saat melakukan persetujuan.
- Penunjukan pengganti tugas (LV-021) dan penulisan catatan untuk tim (LV-022) dijalankan sebagai bagian dari proses persetujuan oleh atasan.
- Catatan untuk tim disimpan menggunakan kolom catatan tinjauan yang sudah ada pada skema basis data.

## Risiko

- Apakah pemohon dan pengganti tugas dilarang merupakan karyawan yang sama di level constraint database (CHECK constraint) atau hanya di validasi usecase?
- Apakah pengganti tugas yang ditunjuk harus memiliki status aktif atau departemen yang sama dengan pemohon? Saat ini validasi hanya memastikan pengganti bukan pemohon sendiri.
- Apakah daftar karyawan yang valid untuk dipilih sebagai pengganti tugas perlu difilter berdasarkan departemen/divisi pemohon cuti atau seluruh karyawan aktif selain pemohon?
- Apakah nama field JSON dan tipe parameter untuk pengganti dan catatan tim pada endpoint approve sudah disepakati antara frontend dan backend (misalnya `replacementId` vs `replacement_id`)?
- Apakah ada aturan tambahan mengenai validasi pengganti jika bukan karyawan aktif, yang belum tercantum dalam diagram BPMN?
- Apakah ada status transisi khusus dokumen (misal: 'IN_REVIEW' atau 'SUBSTITUTE_ASSIGNED') selain 'APPROVED' dan 'REJECTED' untuk aktivitas LV-021 dan LV-022, ataukah seluruh tugas tersebut diselesaikan sekaligus dalam satu transaksi keputusan persetujuan?
- Apakah pengganti tugas harus diverifikasi status aktifnya sebagai karyawan sebelum persetujuan dapat diselesaikan?
- Hilangnya data catatan tim saat penyimpanan jika skema database dan fungsi SaveDecision tidak diperbarui untuk menampung field catatan tim.
- Potensi regresi pada alur penunjukan pengganti tugas jika pengujian integrasi alur kerja (C5 test.flow) tidak dibuat secara menyeluruh.

## Temuan reviewer lain

- **medium** (S1, S2, S3, S5, S6): Nama field tidak konsisten antara database (substitute_id) dengan domain dan API (replacementId / ReplacementID). Disarankan untuk menyelaraskan konvensi penamaan field agar konsisten di seluruh lapisan.

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`db.migration`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.Review`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 15 calls · 103049 tokens · 66 s
