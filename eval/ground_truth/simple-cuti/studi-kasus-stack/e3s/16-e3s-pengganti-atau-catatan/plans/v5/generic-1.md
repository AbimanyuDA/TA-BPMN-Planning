# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:35 UTC

## Ringkasan

Rencana perubahan menambahkan penunjukan pengganti tugas dan/atau penulisan catatan tim saat atasan menyetujui permohonan cuti. Perubahan mencakup migrasi database untuk kolom replacement_id dan team_note, pembaruan domain model, logika service/handler, antarmuka review atasan, dan pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible stack task: when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Item checklist state.transition untuk aktivitas baru LV-021 ('Tunjuk pengganti tugas') dan LV-022 ('Tulis catatan untuk tim') belum ditangani oleh langkah mana pun dalam rencana. Perlu ditegaskan atau didefinisikan apakah aktivitas ini mengubah status dokumen atau status transisi tetap langsung beralih ke Approved.
- **Belum ada langkahnya**: Status the document enters, and the transitions into and out of it (untuk: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.; Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.)
- **Perlu dikonfirmasi**: Apakah catatan untuk tim wajib diisi jika atasan tidak memilih untuk menunjuk pengganti tugas, sesuai ketentuan 'Paling tidak salah satu' pada gateway?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tunjuk pengganti tugas · `ADD_DECISION` | - | S4, S5, S6 | S8 | S12 |
| Tinjau permintaan cuti · `REMOVE_BRANCH` | - | S4 | - | S13, S14 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11 | S13, S14, S15 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S10, S11 | S13, S14, S15 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom replacement_id dan team_note pada tabel leave_requests

**CREATE** `backend/migrations/000003_approval_details.up.sql` · disimpulkan · 100%

Menambahkan kolom replacement_id yang mereferensikan employees(id) dan team_note TEXT NOT NULL DEFAULT '' pada tabel leave_requests untuk menyimpan data hasil keputusan atasan saat menyetujui cuti.

**Alasan:** Sesuai keputusan arsitektur dan analis untuk C4 dan C5, tabel leave_requests memerlukan kolom penyimpanan untuk penunjukan pengganti tugas (LV-021) dan catatan untuk tim (LV-022) saat alur persetujuan cuti diselesaikan.

```sql
ALTER TABLE leave_requests
    ADD COLUMN replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';
```

**Kriteria penerimaan:**

- Migrasi 000003_approval_details.up.sql berhasil dijalankan pada PostgreSQL.
- Kolom replacement_id memiliki foreign key constraint ke tabel employees(id).
- Kolom team_note memiliki tipe TEXT NOT NULL dengan default string kosong.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Hapus kolom replacement_id dan team_note pada tabel leave_requests untuk rollback migrasi

**CREATE** `backend/migrations/000003_approval_details.down.sql` · disimpulkan · 100%

Menyediakan skrip rollback untuk menghapus kolom replacement_id dan team_note yang ditambahkan pada migrasi 000003_approval_details.up.sql.

**Alasan:** Menjaga konsistensi siklus hidup migrasi basis data proyek dengan menyediakan script down untuk membatalkan penambahan kolom pada C4 dan C5.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS replacement_id,
    DROP COLUMN IF EXISTS team_note;
```

**Kriteria penerimaan:**

- Migrasi 000003_approval_details.down.sql dapat dieksekusi tanpa error dan mengembalikan skema tabel leave_requests seperti semula.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

### Backend

#### S3. Perbarui SaveDecision untuk menyimpan replacement_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 100%

Memperbarui kueri SQL UPDATE pada method SaveDecision di Store PostgreSQL agar menyimpan nilai req.ReplacementID dan req.TeamNote ke dalam baris leave_requests bersama dengan field status, reviewer_id, review_note, dan decided_at.

**Alasan:** Ketika atasan menyetujui permohonan cuti, pengganti tugas (C4) dan/atau catatan tim (C5) yang sudah divalidasi harus disimpan secara atomik ke dalam basis data saat status bertransisi dari SUBMITTED ke APPROVED.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    replacement_id = $6, team_note = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`, 
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.ReplacementID, req.TeamNote)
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

- Kueri UPDATE mengeksekusi parameter replacement_id dan team_note sesuai nilai yang ada pada req.
- SaveDecision mempertahankan guard atomic status = 'SUBMITTED' dan mengembalikan domain.ErrConflict jika baris sudah dimodifikasi.
- Event audit tercatat dengan benar bersama status baru permintaan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui LeaveRequest struct, domain errors, dan fungsi Decide untuk penunjukan pengganti dan catatan tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3

Menambahkan field `ReplacementID *string` dan `TeamNote string` pada struct `LeaveRequest`. Mendefinisikan error bisnis baru `ErrInvalidReplacement` dan `ErrApprovalDetailsRequired`. Pada fungsi `Decide`, menambahkan parameter `replacementID *string` dan `teamNote string`. Jika keputusan adalah `DecisionApprove`, implementasikan aturan percabangan inklusif GW-LV-PILIH-SPLIT: pastikan salah satu atau kedua pilihan diisi (yaitu `replacementID != nil` atau `teamNote != ""`), jika tidak ada satupun kembalikan `ErrApprovalDetailsRequired`. Jika `replacementID != nil`, validasi bahwa pengganti bukan merupakan pemohon cuti sendiri (`*replacementID != req.EmployeeID`), jika sama kembalikan `ErrInvalidReplacement`. Simpan `ReplacementID` dan `TeamNote` pada objek `next` sebelum mengembalikan status `StatusApproved`.

**Alasan:** Sesuai keputusan analis untuk C2 (state.guard), C3 (state.guard), C4 (usecase.handler), dan C5, persetujuan cuti memerlukan pemenuhan gateway inklusif (penunjukan pengganti atau catatan tim, atau keduanya) serta validasi bahwa pengganti bukan pemohon.

```go
var (
	ErrInvalidReplacement     = errors.New("replacement cannot be the requester")
	ErrApprovalDetailsRequired = errors.New("must specify replacement, team note, or both")
)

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
		if replacementID == nil && teamNote == "" {
			return LeaveRequest{}, ErrApprovalDetailsRequired
		}
		if replacementID != nil && *replacementID == req.EmployeeID {
			return LeaveRequest{}, ErrInvalidReplacement
		}
		next.ReplacementID = replacementID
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

- Decide mengembalikan ErrApprovalDetailsRequired jika decision approve tetapi replacementID nil dan teamNote kosong
- Decide mengembalikan ErrInvalidReplacement jika replacementID sama dengan req.EmployeeID
- Decide berhasil dan mengisi ReplacementID serta TeamNote jika salah satu atau keduanya diisi dan valid

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui Service.Review untuk memvalidasi pengganti karyawan dan memproses rincian persetujuan

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3

Menambahkan parameter `replacementID *string` dan `teamNote string` pada method `Service.Review`. Jika `replacementID != nil` dan nilainya tidak kosong, panggil `s.Store.Employee(ctx, *replacementID)` untuk memastikan karyawan pengganti ada di database, jika tidak ditemukan kembalikan error. Teruskan `replacementID` dan `teamNote` ke `domain.Decide(...)`.

**Alasan:** Sesuai keputusan C2 (usecase.branch), C4 (usecase.handler), dan C5 (usecase.handler), usecase service bertanggung jawab mengevaluasi percabangan inklusif dan memverifikasi keberadaan entitas pengganti sebelum menyimpan keputusan persetujuan.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string, replacementID *string, teamNote string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if replacementID != nil && *replacementID != "" {
		if _, err := s.Store.Employee(ctx, *replacementID); err != nil {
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

- Service.Review memeriksa keberadaan replacementID di Store saat tidak nil
- Service.Review memanggil domain.Decide dengan replacementID dan teamNote
- Service.Review menyimpan keputusan dan mengembalikan req yang telah diperbarui

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui reviewInput, handler HTTP review/approve, dan pemetaan failure

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 100%

Bergantung pada: S4, S5

Perbarui struct `reviewInput` dengan menambahkan field `ReplacementID *string `json:"replacementId"`` dan `TeamNote string `json:"teamNote"``. Pada fungsi `h.review`, teruskan `in.ReplacementID` dan `in.TeamNote` ke `h.Service.Review(...)`. Tambahkan pemetaan error di daftar `failures`: mapping `domain.ErrInvalidReplacement` ke status 422 Unprocessable Entity dengan kode problem `INVALID_REPLACEMENT`, dan `domain.ErrApprovalDetailsRequired` ke status 422 Unprocessable Entity dengan kode problem `APPROVAL_DETAILS_REQUIRED`.

**Alasan:** Sesuai keputusan analis untuk C2 (api.decision), C4 (api.endpoint, api.errors), dan C5 (api.endpoint), endpoint peninjauan/persetujuan harus menerima replacementId dan teamNote serta memetakan error domain ke HTTP problem response standar.

```go
type reviewInput struct {
	Note          string  `json:"note"`
	ReplacementID *string `json:"replacementId"`
	TeamNote      string  `json:"teamNote"`
}

// di dalam daftar failures:
var failures = []failure{
	// ... existing failures ...
	{domain.ErrInvalidReplacement, http.StatusUnprocessableEntity, problem{"INVALID_REPLACEMENT", "Pengganti harus karyawan lain."}},
	{domain.ErrApprovalDetailsRequired, http.StatusUnprocessableEntity, problem{"APPROVAL_DETAILS_REQUIRED", "Pilih pengganti, tulis catatan tim, atau keduanya."}},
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

- Payload POST /api/v1/leave-requests/{id}/approve dapat menerima replacementId dan teamNote
- Pengembalian error domain.ErrInvalidReplacement menghasilkan status HTTP 422 dan code INVALID_REPLACEMENT
- Pengembalian error domain.ErrApprovalDetailsRequired menghasilkan status HTTP 422 dan code APPROVAL_DETAILS_REQUIRED

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui type LeaveRequest dan fungsi approveLeaveRequest untuk replacementId dan teamNote

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 100%

Bergantung pada: S4, S5

Perbarui interface `LeaveRequest` pada frontend client untuk menyertakan `replacementId?: string | null` dan `teamNote?: string`. Tambahkan interface `ApproveLeaveInput` yang berisi `replacementId?: string` dan `teamNote?: string`. Ubah signature `approveLeaveRequest` agar menerima parameter `input?: ApproveLeaveInput`, dan kirimkan `body: JSON.stringify(input ?? {})` pada pemanggilan `api(...)`.

**Alasan:** Sesuai keputusan analis untuk C4 (api.client) dan C5 (api.client), pemanggil frontend perlu meneruskan replacementId dan teamNote saat atasan menyetujui permintaan cuti.

```tsx
export interface ApproveLeaveInput {
  replacementId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch (recorded by LV-003) */
export function approveLeaveRequest(
  actorId: string,
  id: string,
  input?: ApproveLeaveInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input ?? {}),
  });
}
```

**Kriteria penerimaan:**

- Fungsi approveLeaveRequest menerima objek ApproveLeaveInput opsional
- Payload yang dikirimkan pada body HTTP POST /leave-requests/{id}/approve memuat replacementId dan teamNote jika diberikan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Perbarui form review untuk input pengganti tugas dan catatan tim saat menyetujui

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 100%

Bergantung pada: S6, S7

Perbarui LeaveReviewPanelProps dan ReviewItem agar menerima parameter `employees?: Employee[]`. Di dalam `ReviewItem`, sediakan state untuk `replacementId` dan `teamNote`. Tampilkan form persetujuan yang menyertakan pilihan dropdown karyawan pengganti (disaring sehingga pemohon tidak muncul dalam opsi) dan input catatan untuk tim. Saat atasan menekan 'Setujui', validasi aturan keputusan inklusif: minimal salah satu antara `replacementId` atau `teamNote` harus diisi. Jika keduanya kosong, batalkan proses dan tampilkan error 'Pilih pengganti tugas, tulis catatan tim, atau keduanya sebelum menyetujui.'. Panggil `approveLeaveRequest(actorId, request.id, { replacementId: replacementId || undefined, teamNote: teamNote.trim() || undefined })` jika validasi terpenuhi.

**Alasan:** Sesuai perubahan C2, C4, dan C5 pada BPMN serta keputusan analis untuk ui.outcome dan ui.screen, atasan harus dapat menunjuk pengganti tugas (bukan pemohon) dan/atau menulis catatan tim sebelum persetujuan cuti disimpan.

```tsx
export interface LeaveReviewPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees?: Employee[];
  onDecided: (decided: LeaveRequest) => void;
}

// Di dalam ReviewItem:
const [replacementId, setReplacementId] = useState("");
const [teamNote, setTeamNote] = useState("");

const eligibleReplacements = (employees ?? []).filter((e) => e.id !== request.employeeId);

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "approve" && !replacementId && !teamNote.trim()) {
    setError("Pilih pengganti tugas, tulis catatan tim, atau keduanya sebelum menyetujui.");
    return;
  }
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  setBusy(true);
  try {
    const decided =
      decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, {
            replacementId: replacementId || undefined,
            teamNote: teamNote.trim() || undefined,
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

- Dropdown pengganti tugas menampilkan daftar karyawan tanpa pemohon cuti
- Menyetujui cuti tanpa memilih pengganti dan tanpa mengisi catatan tim menampilkan pesan error validasi
- Menyetujui cuti dengan pengganti, catatan tim, atau keduanya berhasil memanggil approveLeaveRequest dengan payload yang sesuai

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S9. Teruskan daftar karyawan ke LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui pemanggilan komponen `LeaveReviewPanel` pada `LeaveWorkspace` dengan menyertakan prop `employees={employees}` agar panel review memiliki daftar karyawan untuk pilihan pengganti tugas.

**Alasan:** LeaveWorkspace sudah memuat data `employees` via `listEmployees()`. Prop ini perlu diteruskan ke LeaveReviewPanel untuk memilih karyawan pengganti tugas (C4).

```tsx
<LeaveReviewPanel
  actorId={actorId}
  requests={requests}
  employees={employees}
  onDecided={reload}
/>
```

**Kriteria penerimaan:**

- LeaveReviewPanel menerima daftar employees yang lengkap dari LeaveWorkspace

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Tampilkan pengganti tugas dan catatan tim pada daftar permintaan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui komponen `LeaveList` untuk menampilkan kolom 'Pengganti' dan 'Catatan Tim' pada tabel permintaan cuti. Tampilkan nilai `r.replacementId` (atau strip jika kosong) dan `r.teamNote` (atau strip jika kosong) pada setiap baris data.

**Alasan:** Sesuai keputusan analis untuk C4 dan C5 checklist ui.status_label serta BPMN 'Lihat keputusan cuti', pemohon dan atasan perlu melihat hasil penunjukan pengganti tugas dan catatan tim pada daftar riwayat permintaan.

```tsx
<th scope="col">Pengganti</th>
<th scope="col">Catatan Tim</th>
{/* di dalam tr data: */}
<td className="leave-muted">{r.replacementId || "—"}</td>
<td className="leave-muted">{r.teamNote || "—"}</td>
```

**Kriteria penerimaan:**

- Kolom header Pengganti dan Catatan Tim muncul pada LeaveList
- Jika request memiliki replacementId atau teamNote, data ditampilkan pada tabel
- Jika kosong/null, ditampilkan tanda dash (—)

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Tambah styling form input pengganti tugas dan catatan tim pada review panel

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9, S10

Menambahkan styling CSS pada `frontend/features/leave/leave.css` untuk elemen form input persetujuan: container `.leave-review__approval-details`, label seleksi pengganti `.leave-review__replacement`, serta textarea catatan tim `.leave-review__team-note`. Memanfaatkan variabel CSS yang sudah didefinisikan seperti `--color-page`, `--color-line`, `--color-ink-muted`, dan `--radius`.

**Alasan:** Memenuhi checklist style.screen untuk C4 (penunjukan pengganti tugas) dan C5 (catatan tim), memastikan form persetujuan memiliki tampilan rapi dan selaras dengan tema aplikasi.

```css
.leave-review__approval-details {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px solid var(--color-line);
}

.leave-review__approval-details label {
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--color-ink-muted);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.leave-review__replacement,
.leave-review__team-note {
  width: 100%;
}
```

**Kriteria penerimaan:**

- Styling terpasang pada kontainer approval details, dropdown pengganti, dan input catatan tim
- Menggunakan token warna dan border-radius dari globals.css

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Uji percabangan inklusif persetujuan cuti dan aturan validasi domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestTraceFollowsTheBranch` · baseline terkonfirmasi · 98%

Bergantung pada: S8

Menambahkan unit test TestDecideApprovalInclusiveChoice pada domain/leave_request_test.go untuk menguji keempat kemungkinan evaluasi percabangan inklusif persetujuan (C2): (1) hanya memilih pengganti (ada_pengganti=true), (2) hanya menulis catatan tim (ada_catatan_tim=true), (3) memilih pengganti sekaligus menulis catatan tim (keduanya true), serta (4) kondisi batas di mana tidak ada pengganti maupun catatan tim (keduanya kosong/nil) yang harus ditolak dengan domain.ErrApprovalDetailsRequired. Selain itu, menguji bahwa penunjukan pengganti yang merupakan pemohon cuti sendiri ditolak dengan domain.ErrInvalidReplacement.

**Alasan:** Sesuai keputusan analis pada C2 [test.branches] dan note gateway inklusif GW-LV-PILIH-SPLIT ('Saat menyetujui, atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya. Paling tidak salah satu.'), fungsi domain.Decide kini memerlukan rincian persetujuan dan aturan validasi batas.

```go
func TestDecideApprovalInclusiveChoice(t *testing.T) {
	dimasID := "e-dimas"
	cases := []struct {
		name          string
		replacementID *string
		teamNote      string
		wantErr       error
	}{
		{"only replacement", &dimasID, "", nil},
		{"only team note", nil, "Tolong cover standup", nil},
		{"both replacement and note", &dimasID, "Tolong cover", nil},
		{"neither replacement nor note", nil, "", domain.ErrApprovalDetailsRequired},
		{"self replacement", &rina.ID, "", domain.ErrInvalidReplacement},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			req, _ := domain.NewRequest(rina, day(17), day(19), "Acara", now)
			got, err := domain.Decide(req, budi, domain.DecisionApprove, "", c.replacementID, c.teamNote, now)
			if !errors.Is(err, c.wantErr) {
				t.Fatalf("want %v, got %v", c.wantErr, err)
			}
			if c.wantErr == nil && got.Status != domain.StatusApproved {
				t.Fatalf("expected status approved, got %v", got.Status)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- TestDecideApprovalInclusiveChoice berhasil dijalankan dengan go test ./internal/leave/domain/...
- Pengujian memverifikasi lolosnya persetujuan bila ada pengganti saja, ada catatan tim saja, atau ada keduanya.
- Pengujian memverifikasi penolakan dengan ErrApprovalDetailsRequired bila pengganti nil dan catatan tim kosong.
- Pengujian memverifikasi penolakan dengan ErrInvalidReplacement bila pengganti sama dengan pemohon cuti.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S13. Perbarui TestReviewRecordsTheBranchTask dan tambah pengujian rincian persetujuan pada Service.Review

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 98%

Bergantung pada: S11

Memperbarui signature pemanggilan svc.Review pada TestReviewRecordsTheBranchTask dengan menambahkan parameter replacementID (*string) dan teamNote (string). Menguji bahwa persetujuan yang valid (dengan pengganti yang ada di store, atau catatan tim) sukses menghasilkan status domain.StatusApproved dan trace domain.TraceApprove. Menambahkan test case untuk kegagalan ketika replacement ID yang dikirimkan tidak terdaftar di sistem (mengembalikan domain.ErrNotFound).

**Alasan:** Sesuai keputusan analis pada C3, C4, dan C5 untuk usecase service layer: persetujuan tidak lagi menerima parameter kosong tanpa detail penunjukan pengganti/catatan tim, dan Service.Review memvalidasi keberadaan karyawan pengganti sebelum memutuskan.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	repl := "e-dimas"
	for _, c := range []struct {
		decision      domain.Decision
		note          string
		replacementID *string
		teamNote      string
		status        domain.Status
		trace         string
	}{
		{domain.DecisionApprove, "", &repl, "Tolong cover sprint", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, "Tim sedang kurang orang", nil, "", domain.StatusRejected, domain.TraceReject},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)

		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note, c.replacementID, c.teamNote)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", c.decision, err)
		}
		if got.Status != c.status || store.Log[1].Trace != c.trace {
			t.Fatalf("%s: got %s with events %+v", c.decision, got.Status, store.Log)
		}
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask lulus kompilasi dan pengujian dengan argumen tambahan replacementID dan teamNote.
- Pemanggilan Review untuk approve dengan replacement ID dan/atau teamNote mengembalikan status StatusApproved dan mencatat TraceApprove.
- Pemanggilan Review untuk approve dengan replacement ID yang tidak ditemukan mengembalikan error ErrNotFound.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S14. Perbarui unit test LeaveReviewPanel untuk pemilihan pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 98%

Bergantung pada: S11

Memperbarui pengujian pada LeaveReviewPanel: (1) Menyesuaikan pengujian lama bahwa tombol Setujui sekarang memerlukan penunjukan pengganti tugas atau catatan tim sebelum disetujui (menampilkan pesan error jika keduanya kosong). (2) Menambahkan test case saat atasan memilih pengganti dari dropdown (memastikan pemohon cuti tidak masuk dalam opsi eligible replacements) lalu klik Setujui, memverifikasi approveLeaveRequest terpanggil dengan replacementId. (3) Menambahkan test case saat atasan mengisi catatan tim dan klik Setujui, memverifikasi approveLeaveRequest terpanggil dengan teamNote. (4) Menambahkan test case saat atasan mengisi keduanya sekaligus.

**Alasan:** Sesuai keputusan analis pada C3, C4, dan C5: aksi peninjauan persetujuan tidak lagi mengizinkan approve kosong, melainkan mengharuskan atasan menunjuk pengganti atau menulis catatan tim melalui form sebelum memanggil API approve.

```tsx
it("validates approval details and submits replacement or team note", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  const employees = [
    { id: "e-rina", name: "Rina", role: "employee" as const },
    { id: "e-dimas", name: "Dimas", role: "employee" as const },
  ];
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={onDecided} />);

  // Attempt to approve without filling replacement or team note
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih pengganti tugas, tulis catatan tim, atau keduanya");
  expect(approve).not.toHaveBeenCalled();

  // Select eligible replacement (Rina excluded, only Dimas selectable)
  const select = screen.getByLabelText(/Pengganti/i);
  expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
  await userEvent.selectOptions(select, "e-dimas");
  await userEvent.type(screen.getByLabelText(/Catatan Tim/i), "Handle tasks");

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("e-budi", "r1", { replacementId: "e-dimas", teamNote: "Handle tasks" });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Pengujian menampilkan error validasi jika atasan mengklik 'Setujui' tanpa memilih pengganti atau mengisi catatan tim.
- Dropdown pengganti tugas tidak menampilkan opsi pemohon cuti (Rina).
- Pemanggilan api.approveLeaveRequest menerima parameter input { replacementId, teamNote } sesuai input form.
- Seluruh test suite vitest frontend/features/leave/leave-review-panel.test.tsx lulus tanpa error.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S15. Perbarui TestSubmitThenApprove dan TestErrorsMapToStatusAndCode untuk endpoint HTTP approve

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 97%

Bergantung pada: S11

Menyesuaikan payload request POST ke /api/v1/leave-requests/:id/approve pada handler_test.go agar menyertakan replacementId dan/atau teamNote JSON fields. Pada TestSubmitThenApprove, kirimkan `{"replacementId":"e-dimas","teamNote":"Catatan tim"}` dan verifikasi bahwa response status 200 OK serta status pembaruan adalah APPROVED. Pada TestErrorsMapToStatusAndCode dan TestDecidingTwiceIsAConflict, perbarui payload approval agar tidak melanggar validasi. Tambahkan kasus uji HTTP untuk memverifikasi pemetaan kegagalan: APPROVAL_DETAILS_REQUIRED (422) saat body `{}` kosong tanpa pengganti dan catatan, serta INVALID_REPLACEMENT (422) saat replacementId adalah ID pemohon ("e-rina").

**Alasan:** Sesuai keputusan analis pada C4 dan C5 serta endpoint HTTP handler yang baru diubah: approve memerlukan salah satu atau kedua rincian, dan menolak penunjukan diri sendiri atau detail kosong dengan kode 422.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"replacementId":"e-dimas","teamNote":"Koordinasi dengan Dimas"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove berhasil lolos dengan HTTP 200 OK saat mengirimkan replacementId dan teamNote valid.
- TestErrorsMapToStatusAndCode berhasil memverifikasi respons HTTP 422 dengan code APPROVAL_DETAILS_REQUIRED dan INVALID_REPLACEMENT.
- TestDecidingTwiceIsAConflict menggunakan payload approve yang valid dan tetap memverifikasi conflict saat diputuskan ulang.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: tidak berlaku (Perubahan C1 hanya menambahkan cabang perutean XOR 'Disetujui' dari LV-002 ('Tinjau permintaan cuti') menuju gateway lanjutan GW-LV-PILIH-SPLIT. Guard dan validasi status untuk peninjauan cuti saat ini ('SUBMITTED', bukan peninjauan sendiri, dan berstatus manajer) sudah ada pada domain.Decide dan tidak berubah.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: tidak berlaku (Pilihan 'Setujui' (keputusan == 'setujui') sudah tersedia pada antarmuka peninjauan (LeaveReviewPanel) di frontend/features/leave/leave-review-panel.tsx.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'approve' sudah didukung oleh API handler dan domain model (DecisionApprove) pada backend/internal/leave/adapter/http/handler.go dan domain/leave_request.go.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: tidak berlaku (Logika percabangan persetujuan telah ditangani oleh service dan domain (DecisionApprove). Perubahan C1 hanya merutekan transisi alur proses bisnis ke gateway pemilihan tugas berikutnya (GW-LV-PILIH-SPLIT), yang mana implementasi tugas-tugas baru tersebut dicakup secara terpisah dalam C2, C4, dan C5.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan (approve) sudah ada pada unit test frontend maupun backend (LeaveReviewPanel test, service_test.go, handler_test.go). Pengujian untuk aktivitas baru turunan dari percabangan ini diuji pada perubahan terkait (C2/C4/C5).)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S12)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Pilihan 'Disetujui' tidak dihapus dari pilihan keputusan atasan, hanya alur tujuannya yang dialihkan ke percabangan baru (C1/C2).)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' tetap valid dalam proses bisnis dan tidak ditolak oleh API; penanganan cabang baru dilakukan pada perubahan terkait C1/C2.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: ditangani (S4)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Data pengajuan cuti yang sudah ada sebelumnya dan berstatus APPROVED merupakan data historis yang sudah selesai; penghapusan cabang langsung ini tidak memerlukan migrasi schema atau perubahan data historis.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: ditangani (S13, S14)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-021` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S13, S14, S15)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S14)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-022` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S13, S14, S15)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S14)

## Asumsi

- Cabang 'Disetujui' merepresentasikan keputusan persetujuan yang sudah ada pada baseline sistem (keputusan == 'setujui').
- Pemisahan alur ke tugas baru ('Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim') ditangani dalam perubahan C2, C4, dan C5.
- Evaluasi kondisi inklusif (ada_pengganti dan ada_catatan_tim) ditentukan langsung oleh input atasan saat aksi persetujuan pada panel peninjauan cuti.
- Pilihan keputusan 'Setujui' tetap tersedia bagi Atasan di antarmuka LV-002, namun transisinya diarahkan menuju gateway inklusif percabangan pengganti/catatan sesuai perubahan C1 dan C2.
- Daftar karyawan lain yang dapat dipilih sebagai pengganti diambil dari daftar karyawan yang sudah tersedia pada sistem.
- Langkah 'Tunjuk pengganti tugas' dilakukan oleh Atasan pada panel review saat memberikan persetujuan, sebelum data cuti dicatat sebagai disetujui (LV-003).
- Langkah 'Tulis catatan untuk tim' dieksekusi oleh atasan secara bersamaan dalam alur aksi persetujuan (approval form/dialog) sebelum sistem mencatat cuti disetujui.

## Risiko

- Apakah replacement_id diperbolehkan NULL ketika atasan hanya memilih cabang 'Tulis catatan untuk tim', dan sebaliknya apakah team_note diperbolehkan kosong jika atasan hanya memilih cabang 'Tunjuk pengganti tugas'?
- Apakah catatan penolakan cuti (reject) juga perlu divalidasi panjang karakternya sama seperti alasan pengajuan cuti, atau tetap hanya divalidasi tidak boleh kosong?
- Jika data pengganti tugas pada LeaveRequest hanya berupa ID karyawan (replacementId), tabel LeaveList hanya menampilkan ID kecuali jika daftar karyawan dipass ke LeaveList untuk resolusi nama pengganti.
- Ketersediaan data daftar karyawan (employees) di frontend: jika komponen LeaveReviewPanel dirender tanpa prop employees (misal bernilai undefined), dropdown pengganti harus tetap aman dan tidak melempar runtime exception.
- Pada diagram BPMN, 'Tunjuk pengganti tugas' (LV-021) dan 'Tulis catatan untuk tim' (LV-022) digambarkan berurutan langsung dalam keputusan persetujuan atasan sebelum 'Catat cuti disetujui'. Sesuai kontrak domain dan implementasi usecase yang sudah ada, keduanya diselesaikan dalam satu transaksi tindakan review (SUBMITTED -> APPROVED) tanpa status transisi antara baru di database; jika ke depannya dibutuhkan status terpisah (misal: AWAITING_REPLACEMENT), state enum dan skema migrasi perlu disesuaikan kembali.
- Jika status intermediate untuk penunjukan pengganti atau penulisan catatan tidak direfleksikan di state machine permohonan cuti, proses approval dianggap atomik di satu form.
- Komponen UI LeaveReviewPanel mengandalkan daftar seluruh karyawan yang diteruskan dari LeaveWorkspace; potensi penurunan performa jika daftar karyawan sangat besar tanpa paginasi/pencarian remote.

## Dibuang oleh validator

- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 129428 tokens · 136 s
