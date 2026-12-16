# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:43 UTC

## Ringkasan

Rencana ini mengimplementasikan restrukturisasi alur persetujuan cuti dengan stack XOR-OR baru yang memungkinkan Atasan memilih satu atau kedua aktivitas turunan: penunjukan pengganti tugas dan/atau penulisan catatan tim. Perubahan mencakup pembuatan migrasi tabel dan kolom pendukung, pembaruan domain model, penyesuaian handler HTTP dan klien API, serta pembaruan komponen UI dan rangkaian tes.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tunjuk pengganti tugas", "Tulis catatan untuk tim"). · τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimanakah format penyimpanan data penunjukan pengganti tugas dan catatan untuk tim di dalam basis data?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas pada basis data jika belum ada kolom khusus untuk pengganti di tabel leave_requests?
- **Perlu dikonfirmasi**: Apakah tugas 'Tunjuk pengganti tugas' (LV-021) dan 'Tulis catatan untuk tim' (LV-022) harus diimplementasikan sebagai bagian dari endpoint persetujuan yang ada atau memerlukan endpoint terpisah?
- **Perlu dikonfirmasi**: Bagaimana sistem harus memvalidasi ID karyawan pengganti jika opsi 'Tunjuk pengganti tugas' dipilih?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi setiap kali cuti disetujui, atau hanya ketika opsi 'ada_pengganti' dipilih oleh atasan?
- **Perlu dikonfirmasi**: Apakah catatan untuk tim wajib diisi ketika cabang 'Tulis catatan untuk tim' dipilih, atau bersifat opsional?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S6 | S8 | S9 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1, S2 | S3, S4, S5, S6 | S8 | S9 |
| Tunjuk pengganti tugas · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S9, S10, S11 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S9, S11 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S9 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk tugas penunjukan pengganti dan catatan tim serta penanda stack OR

**CREATE** `backend/migrations/000003_leave_tasks.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menambahkan tabel leave_substitutes dan leave_team_notes, serta kolom flags/tasks pada leave_requests untuk mencatat cabang mana yang dipilih saat split OR dan status penyelesaiannya.

**Alasan:** Sesuai dengan C1, C2, C4, C5, C6 dan keputusan analis, saat permintaan cuti disetujui, alur masuk ke stack XOR-OR yang memerlukan pencatatan penunjukan pengganti (karyawan lain, bukan pemohon) dan/atau catatan tim, dengan ketentuan minimal salah satu dipilih.

```sql
CREATE TABLE leave_substitutes (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    substitute_id TEXT NOT NULL REFERENCES employees (id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE leave_team_notes (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    note TEXT NOT NULL CHECK (char_length(note) > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE leave_requests
    ADD COLUMN has_substitute BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN has_team_note BOOLEAN NOT NULL DEFAULT FALSE;

CREATE INDEX leave_substitutes_request_idx ON leave_substitutes (request_id);
CREATE INDEX leave_team_notes_request_idx ON leave_team_notes (request_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_tasks.up.sql berhasil dieksekusi tanpa error
- Tabel leave_substitutes dan leave_team_notes terbuat dengan relasi foreign key yang benar
- Kolom has_substitute dan has_team_note tersedia di tabel leave_requests

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/migrations/000001_leave_requests.up.sql:25-25` (exemplar)

#### S2. Buat script rollback migrasi untuk tabel tugas pengganti dan catatan tim

**CREATE** `backend/migrations/000003_leave_tasks.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menghapus tabel leave_substitutes, leave_team_notes, dan menghapus kolom has_substitute serta has_team_note dari leave_requests.

**Alasan:** Mengikuti konvensi migrasi proyek di backend/migrations di mana setiap up migration memiliki down migration yang sesuai.

```sql
DROP TABLE IF EXISTS leave_team_notes;
DROP TABLE IF EXISTS leave_substitutes;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS has_team_note;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS has_substitute;
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_tasks.down.sql berhasil dieksekusi untuk membalikkan perubahan 000003_leave_tasks.up.sql

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui SaveDecision untuk mendukung penyimpanan pengganti dan catatan tim dalam transaksi

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Perbarui query dan operasi transaksi dalam SaveDecision untuk menyimpan penunjukan pengganti tugas dan/atau catatan tim sesuai cabang yang dipilih, serta memverifikasi bahwa pengganti tugas bukan merupakan pemohon cuti.

**Alasan:** Mendukung C1, C2, C4, C5, dan C6 di mana persetujuan dapat menyertakan penunjukan pengganti, catatan untuk tim, atau keduanya, serta memastikan status guard dan invariant terpenuhi dalam satu transaksi PostgreSQL.

```go
func (s Store) SaveDecisionWithTasks(ctx context.Context, req domain.LeaveRequest, substituteID, teamNote, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if substituteID != "" && substituteID == req.EmployeeID {
			return errors.New("pengganti tidak boleh pemohon cuti")
		}
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    has_substitute = $6, has_team_note = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`, 
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			substituteID != "", teamNote != "")
		if err != nil { return fmt.Errorf("save decision: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		if substituteID != "" {
			if _, err := tx.Exec(ctx, `INSERT INTO leave_substitutes (request_id, substitute_id) VALUES ($1::uuid, $2)`, req.ID, substituteID); err != nil {
				return fmt.Errorf("insert substitute: %w", err)
			}
		}
		if teamNote != "" {
			if _, err := tx.Exec(ctx, `INSERT INTO leave_team_notes (request_id, note) VALUES ($1::uuid, $2)`, req.ID, teamNote); err != nil {
				return fmt.Errorf("insert team note: %w", err)
			}
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Metode menyimpan data pengganti tugas ke leave_substitutes jika substituteID diisi
- Metode menyimpan catatan tim ke leave_team_notes jika teamNote diisi
- Mengembalikan error jika pengganti yang ditunjuk sama dengan employee_id pemohon cuti
- Data leave_requests dan event berhasil diperbarui dalam satu transaksi atomik

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui fungsi Decide dan domain model untuk mendukung cabang pengganti dan catatan tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Perluas struct LeaveRequest dan signature fungsi Decide dengan parameter ApproveDetails (atau pengganti dan catatan tim). Tambahkan validasi: jika keputusan disetujui, atasan harus memilih setidaknya satu (pengganti tugas atau catatan tim). Jika pengganti tugas dipilih, pastikan bukan pemohon sendiri.

**Alasan:** Diagram mensyaratkan keputusan persetujuan bercabang ke XOR-OR stack task di mana atasan wajib menunjuk pengganti, menulis catatan tim, atau keduanya (minimal satu). Selain itu ada aturan 'Pengganti adalah karyawan lain, bukan pemohon'.

```go
var (
	ErrBranchRequired     = errors.New("at least one branch must be selected")
	ErrReplacementSelf     = errors.New("replacement cannot be the applicant")
)

type ReviewDecisionDetails struct {
	ReplacementID string
	TeamNote      string
}

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, details ReviewDecisionDetails, now time.Time) (LeaveRequest, error) {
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
		replacementID := strings.TrimSpace(details.ReplacementID)
		teamNote := strings.TrimSpace(details.TeamNote)
		if replacementID == "" && teamNote == "" {
			return LeaveRequest{}, ErrBranchRequired
		}
		if replacementID != "" && replacementID == req.EmployeeID {
			return LeaveRequest{}, ErrReplacementSelf
		}
		next.ReplacementID = replacementID
		next.TeamNote = teamNote
		next.Status = StatusApproved
	case DecisionReject:
		if strings.TrimSpace(note) == "" {
			return LeaveRequest{}, ErrNoteRequired
		}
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

- Fungsi Decide menolak persetujuan jika replacementID dan teamNote keduanya kosong dengan error ErrBranchRequired
- Fungsi Decide menolak persetujuan jika replacementID sama dengan req.EmployeeID dengan error ErrReplacementSelf
- Field ReplacementID dan TeamNote tersimpan pada domain LeaveRequest yang disetujui

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui method Review pada Service untuk meneruskan rincian persetujuan ke domain

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui signature method Review untuk menerima parameter tambahan rincian cabang persetujuan (pengganti tugas dan catatan tim) lalu panggil domain.Decide dengan rincian tersebut.

**Alasan:** Service bertindak sebagai application layer use case yang memvalidasi reviewer, memuat permintaan cuti, memanggil logika bisnis persetujuan cuti dengan cabang yang dipilih, dan menyimpannya.

```go
type ReviewInput struct {
	Decision      domain.Decision
	Note          string
	ReplacementID string
	TeamNote      string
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
	details := domain.ReviewDecisionDetails{
		ReplacementID: in.ReplacementID,
		TeamNote:      in.TeamNote,
	}
	decided, err := domain.Decide(req, reviewer, in.Decision, in.Note, details, s.Now())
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

- Method Service.Review berhasil memvalidasi dan memproses rincian ReplacementID dan TeamNote melalui domain.Decide
- Mengembalikan error yang sesuai dari domain jika aturan cabang dilanggar

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui HTTP handler review dan approve untuk memproses payload pengganti dan catatan tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Ubah struct reviewInput agar memiliki field replacementId dan teamNote. Perbarui pemetaan error domain baru (ErrBranchRequired, ErrReplacementSelf) ke HTTP status dan problem response.

**Alasan:** Endpoint persetujuan cuti memerlukan input pengganti tugas dan catatan tim dari atasan saat menyetujui permintaan cuti.

```go
type reviewInput struct {
	Note          string `json:"note"`
	ReplacementID string `json:"replacementId"`
	TeamNote      string `json:"teamNote"`
}

// Pada failure mapping:
// {domain.ErrBranchRequired, http.StatusBadRequest, problem{"BRANCH_REQUIRED", "Paling tidak salah satu dari penunjukan pengganti atau catatan tim harus diisi."}},
// {domain.ErrReplacementSelf, http.StatusBadRequest, problem{"INVALID_REPLACEMENT", "Pengganti adalah karyawan lain, bukan pemohon."}},

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	appIn := application.ReviewInput{
		Decision:      decision,
		Note:          in.Note,
		ReplacementID: in.ReplacementID,
		TeamNote:      in.TeamNote,
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), appIn)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Request POST ke /leave-requests/{id}/approve dapat menerima JSON dengan field replacementId dan teamNote
- Mengembalikan HTTP 400 dengan error code BRANCH_REQUIRED jika kedua field kosong saat approve
- Mengembalikan HTTP 400 dengan error code INVALID_REPLACEMENT jika replacementId sama dengan ID pemohon

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui fungsi klien approveLeaveRequest untuk menerima opsi pengganti tugas dan catatan tim

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Perluas fungsi approveLeaveRequest dengan tipe ApproveInput opsional yang mencakup replacementId dan teamNote, lalu kirimkan dalam body JSON permintaan POST.

**Alasan:** Klien frontend perlu mengirimkan parameter pilihan cabang XOR-OR stack (pengganti tugas dan/atau catatan tim) saat atasan menyetujui cuti.

```tsx
export interface ApproveLeaveRequestInput {
  replacementId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch dengan tunjuk pengganti dan/atau catatan tim */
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

- Fungsi approveLeaveRequest menerima input berisi replacementId dan teamNote opsional
- Fungsi mengirimkan request POST dengan payload JSON yang sesuai ke /leave-requests/{id}/approve

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui form persetujuan cuti untuk mendukung penunjukan pengganti dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S6, S7

Modifikasi form tindakan persetujuan di dalam ReviewItem pada LeaveReviewPanel agar atasan dapat memilih untuk menunjuk pengganti tugas (LV-021), menulis catatan untuk tim (LV-022), atau keduanya (minimal salah satu terpenuhi) sebelum menyetujui permintaan cuti.

**Alasan:** Sesuai perubahan C1, C2, C4, C5, dan C6, alur persetujuan membentuk struktur XOR-OR stack di mana saat menyetujui, atasan menunjuk pengganti tugas, menulis catatan untuk tim, atau keduanya (paling tidak salah satu). Form persetujuan membutuhkan kontrol input untuk kedua cabang ini.

```tsx
const [withSubstitute, setWithSubstitute] = useState(false);
const [substituteId, setSubstituteId] = useState("");
const [withNote, setWithNote] = useState(false);
const [teamNote, setTeamNote] = useState("");

const canApprove = (withSubstitute && substituteId.trim() !== "") || (withNote && teamNote.trim() !== "");

async function handleApprove() {
  if (!canApprove) return;
  await approveLeaveRequest(actorId, request.id, {
    substituteId: withSubstitute ? substituteId : undefined,
    teamNote: withNote ? teamNote : undefined,
  });
  onDecided();
}

// Pada render elemen persetujuan:
<div className="leave-review__approval-branches">
  <label>
    <input type="checkbox" checked={withSubstitute} onChange={(e) => setWithSubstitute(e.target.checked)} />
    Tunjuk pengganti tugas
  </label>
  {withSubstitute && (
    <input type="text" placeholder="ID Pengganti (bukan pemohon)" value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} required />
  )}
  <label>
    <input type="checkbox" checked={withNote} onChange={(e) => setWithNote(e.target.checked)} />
    Tulis catatan untuk tim
  </label>
  {withNote && (
    <textarea placeholder="Catatan untuk tim" value={teamNote} onChange={(e) => setTeamNote(e.target.value)} required />
  )}
  <button type="button" disabled={!canApprove} onClick={handleApprove}>Setujui</button>
</div>
```

**Kriteria penerimaan:**

- Tombol persetujuan tidak aktif atau memvalidasi jika atasan belum memilih salah satu atau kedua opsi (penunjukan pengganti atau catatan untuk tim).
- Jika opsi 'Tunjuk pengganti tugas' dicentang, input pengganti wajib diisi dan tidak boleh sama dengan ID pemohon.
- Jika opsi 'Tulis catatan untuk tim' dicentang, input catatan tim wajib diisi.
- Pemanggilan fungsi approveLeaveRequest menyertakan parameter substituteId dan/atau teamNote yang diisi.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

### Tests

#### S9. Perbarui TestReviewRecordsTheBranchTask untuk menguji kombinasi cabang pengganti dan catatan tim serta penolakan pilihan kosong

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S8

Perbarui test table pada TestReviewRecordsTheBranchTask di backend/internal/leave/application/service_test.go untuk mencakup skenario kombinasi OR-stack saat persetujuan: menunjuk pengganti saja, menulis catatan untuk tim saja, keduanya, serta kegagalan validasi jika tidak ada pilihan (empty choice) atau jika pengganti adalah pemohon sendiri.

**Alasan:** Sesuai perubahan C1, C2, C4, C5, dan C6, cabang persetujuan kini membentuk stack XOR-OR yang mewajibkan atasan memilih minimal salah satu cabang (pengganti atau catatan tim), dan pengganti tidak boleh pemohon.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	cases := []struct {
		name         string
		replacement  string
		teamNote     string
		wantErr      bool
		expectEvents []string
	}{
		{"only replacement", "e-dimas", "", false, []string{"LV-021"}},
		{"only team note", "", "Harap handle tugas", false, []string{"LV-022"}},
		{"both replacement and note", "e-dimas", "Harap handle tugas", false, []string{"LV-021", "LV-022"}},
		{"empty selection fails", "", "", true, nil},
		{"replacement is requester fails", "e-rina", "", true, nil},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)
			_, err := svc.Approve(context.Background(), "e-budi", created.ID, tc.replacement, tc.teamNote)
			if (err != nil) != tc.wantErr {
				t.Fatalf("err = %v, wantErr = %v", err, tc.wantErr)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Tes memvalidasi persetujuan dengan hanya pengganti berhasil tercatat dengan event LV-021.
- Tes memvalidasi persetujuan dengan hanya catatan tim berhasil tercatat dengan event LV-022.
- Tes memvalidasi persetujuan dengan keduanya berhasil tercatat dengan event LV-021 dan LV-022.
- Tes memvalidasi bahwa pilihan kosong (tanpa pengganti dan tanpa catatan) menghasilkan error.
- Tes memvalidasi bahwa menunjuk pemohon sendiri sebagai pengganti menghasilkan error.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S10. Perbarui payload persetujuan pada TestDecidingTwiceIsAConflict dan TestSubmitThenApprove

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestDecidingTwiceIsAConflict` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S8

Perbarui payload JSON pada panggilan endpoint approve di TestDecidingTwiceIsAConflict (dan TestSubmitThenApprove jika terdampak) agar menyertakan payload yang valid untuk stack XOR-OR yang baru (misalnya payload dengan replacement atau teamNote valid).

**Alasan:** Karena endpoint approval kini memerlukan minimal satu opsi (pengganti atau catatan tim), body `{}` kosong akan memicu validasi error alih-alih sukses menyetujui request.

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

- Pengujian TestDecidingTwiceIsAConflict berhasil menjalankan approve dengan payload valid sebelum memicu conflict pada reject kedua.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S11. Perbarui pengujian LeaveReviewPanel untuk opsi pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S8

Perbarui pengujian LeaveReviewPanel di frontend/features/leave/leave-review-panel.test.tsx agar menguji form/input penunjukan pengganti tugas dan catatan tim saat atasan melakukan persetujuan, memverifikasi payload yang dikirim ke approveLeaveRequest, serta memverifikasi bahwa tombol persetujuan dinonaktifkan atau memvalidasi jika keduanya kosong.

**Alasan:** Alur UI kini membutuhkan input pengganti dan/atau catatan tim sebelum menyetujui, sehingga pengujian lama yang menyetujui tanpa input perlu diganti/disesuaikan.

```tsx
it("approves with replacement and team note", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.type(screen.getByLabelText("Pengganti tugas"), "e-dimas");
  await userEvent.type(screen.getByLabelText("Catatan untuk tim"), "Handle tiket klien");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
    replacement: "e-dimas",
    teamNote: "Handle tiket klien",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Pengujian memastikan komponen merender input untuk pengganti tugas dan catatan tim.
- Pengujian memastikan fungsi approveLeaveRequest dipanggil dengan data pengganti dan catatan tim yang sesuai.
- Pengujian memverifikasi penanganan ketika kedua input kosong sesuai aturan bisnis.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S9)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S3, S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S9)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Cabang 'Disetujui' dihapus dari keputusan tunggal dan diganti dengan struktur XOR-OR stack baru (C1 dan C4) yang ditangani oleh tugas lain pada perubahan terpisah.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' tetap valid untuk keputusan tingkat atas pada gateway evaluasi ulasan cuti.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Tidak ada perubahan penjaga status dasar karena transisi persetujuan standar tetap ada melalui mekanisme stack XOR-OR baru.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Skema basis data tidak memerlukan migrasi untuk penghapusan cabang ini karena struktur tabel leave_requests dan status utama tidak berubah.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan ini digantikan oleh pengujian integrasi stack XOR-OR dan tugas baru pada perubahan lain.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.record_chosen`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.sync_chosen`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.choice`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.combinations`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.ui`: ditangani (S11)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.existing`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-021` `style.screen`: tidak berlaku (Styling yang ada sudah menggunakan kelas dan token CSS standar yang mencukupi untuk komponen panel review.)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: tidak berlaku (Tidak ada status baru yang ditambahkan, status tetap menggunakan siklus SUBMITTED, APPROVED, dan REJECTED.)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S9)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-022` `style.screen`: tidak berlaku (Gaya dan komponen CSS yang ada sudah mencukupi untuk menampung elemen input catatan tambahan tanpa memerlukan file style baru.)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: tidak berlaku (Tidak ada status baru yang diperkenalkan, hanya penambahan task pada cabang proses.)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S9)
- `ACTIVITY_ADDED:LV-022` `test.ui`: tidak berlaku (Pengujian komponen UI yang ada sudah memadai untuk panel tinjau dan akan diperbarui seiring perubahan pada panel.)

## Asumsi

- Atasan dapat memilih salah satu atau kedua tindakan tambahan (pengganti dan catatan) saat menyetujui cuti.
- Validasi bahwa pengganti tugas bukan pemohon dikelola pada level domain.
- Pengganti tugas adalah karyawan lain selain pemohon seperti yang dinyatakan dalam catatan diagram.
- Atasan dapat memilih salah satu atau keduanya (pengganti tugas dan catatan untuk tim) saat menyetujui cuti.
- Penghapusan cabang 'Disetujui' yang mengarah langsung ke 'Catat cuti disetujui' ditangani sepenuhnya oleh alur stack XOR-OR baru (C1, C4, C5, C6).
- Pengganti tugas adalah karyawan lain selain pemohon cuti.
- Atasan wajib memilih minimal satu dari dua opsi yang tersedia saat menyetujui.
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon.
- Penunjukan pengganti tugas dilakukan secara opsional atau wajib berdasarkan aturan bisnis yang menyertai aksi setuju.
- Atasan dapat mengisi catatan untuk tim secara opsional atau wajib berdasarkan aturan cabang OR yang dipilih.
- Struktur basis data untuk catatan tim dapat disimpan di dalam tabel leave_requests atau tabel terkait.

## Risiko

- Bagaimana aturan sinkronisasi lanjutan pada join stack OR jika penunjukan pengganti tugas atau catatan untuk tim dijalankan sebagai aktivitas terpisah secara asinkron pasca-approval?
- Apakah pengganti tugas yang ditunjuk harus divalidasi keberadaannya di database karyawan aktif sebelum permohonan disetujui?
- Apakah tugas 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim' memerlukan notifikasi terpisah ke pengganti dan anggota tim?
- Daftar karyawan pengganti idealnya dipilih melalui dropdown daftar karyawan aktif, namun LeaveReviewPanel saat ini hanya menerima request dan actorId; perlu dipastikan apakah data employees perlu diteruskan dari LeaveWorkspace.
- Apakah ada batas karakter maksimal untuk catatan tim atau validasi daftar pegawai yang valid untuk pengganti di level backend?
- Penggabungan dua cabang baru ke dalam satu form submit pada langkah S8 dapat memicu kompleksitas validasi di sisi UI jika data salah satu cabang diisi sebagian.

## Temuan reviewer lain

- **low** (S11): Pada checklist C6 test.ui dikesampingkan dengan alasan pengujian sudah memadai, namun penambahan tugas baru 'Tulis catatan untuk tim' sebaiknya memiliki cakupan pengujian frontend tersendiri untuk verifikasi rendering dan input catatan tim.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.Review`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.review`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 11 calls · 78755 tokens · 38 s
