# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 08:59 UTC

## Ringkasan

Rencana implementasi menambahkan percabangan inklusif (OR stack) setelah persetujuan cuti oleh atasan. Saat menyetujui, atasan dapat memilih untuk menunjuk pengganti tugas, menulis catatan tim, atau keduanya (minimal satu). Perubahan ini mencakup penambahan kolom dan constraint pada skema database, pembaruan domain model dan usecase service, perluasan payload API HTTP handler, serta penyesuaian form peninjauan pada UI frontend dan pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tunjuk pengganti tugas", "Tulis catatan untuk tim"). · τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

Tidak ada catatan.

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tunjuk pengganti tugas · `ADD_DECISION` | - | S4, S5, S6 | S8, S9 | S12 |
| Tinjau permintaan cuti · `REMOVE_BRANCH` | - | S4 | - | S13 |
| Tunjuk pengganti tugas · `STACK_FORMED` | S1, S2 | S4, S5, S6 | S7, S8, S9 | S13, S14, S15 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11 | S13, S14, S15 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S10, S11 | S13, S14, S15 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk substitute_id, team_note, dan constraint OR stack

**CREATE** `backend/migrations/000003_add_approval_details_and_stack.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menambahkan kolom `substitute_id TEXT REFERENCES employees (id)` dan `team_note TEXT NOT NULL DEFAULT ''` pada tabel `leave_requests`. Menambahkan CHECK constraint `check_substitute_not_requester` yang memastikan pengganti bukan pemohon (`substitute_id IS NULL OR substitute_id <> employee_id`), serta CHECK constraint `check_approval_branches` yang memastikan bahwa ketika status adalah 'APPROVED', minimal salah satu dari `substitute_id` terisi atau `team_note` tidak kosong (`status <> 'APPROVED' OR (substitute_id IS NOT NULL OR team_note <> '')`).

**Alasan:** Sesuai perubahan C4, C5, dan C6, tabel leave_requests perlu menyimpan hasil cabang inklusif persetujuan. Sesuai kontrak domain dan BPMN, pemohon tidak boleh menjadi pengganti dirinya sendiri dan persetujuan wajib memilih minimal satu cabang inklusif (tunjuk pengganti, tulis catatan tim, atau keduanya).

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests
    ADD CONSTRAINT check_substitute_not_requester
    CHECK (substitute_id IS NULL OR substitute_id <> employee_id);

ALTER TABLE leave_requests
    ADD CONSTRAINT check_approval_branches
    CHECK (status <> 'APPROVED' OR (substitute_id IS NOT NULL OR team_note <> ''));
```

**Kriteria penerimaan:**

- Migrasi 000003_add_approval_details_and_stack.up.sql berhasil dieksekusi tanpa error.
- Kolom substitute_id dan team_note terbentuk pada tabel leave_requests dengan foreign key dan default value yang sesuai.
- Mencoba menyimpan baris dengan status APPROVED tanpa substitute_id dan tanpa team_note memicu pelanggaran check_approval_branches.
- Mencoba mengisi substitute_id yang sama dengan employee_id memicu pelanggaran check_substitute_not_requester.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat file rollback migrasi untuk kolom dan constraint persetujuan

**CREATE** `backend/migrations/000003_add_approval_details_and_stack.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menghapus constraint `check_approval_branches` dan `check_substitute_not_requester`, serta mencabut kolom `substitute_id` dan `team_note` dari tabel `leave_requests`.

**Alasan:** Setiap skrip migrasi up wajib disertai skrip down yang bersesuaian guna mendukung mekanisme rollback skema basis data.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_approval_branches,
    DROP CONSTRAINT IF EXISTS check_substitute_not_requester,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS team_note;
```

**Kriteria penerimaan:**

- Migrasi 000003_add_approval_details_and_stack.down.sql berhasil dieksekusi dan mengembalikan skema tabel leave_requests ke versi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

### Backend

#### S3. Perbarui SaveDecision, query selectRequest, dan scan pada postgres store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Perbarui konstanta query `selectRequest` agar memilih kolom `r.substitute_id` dan `r.team_note`. Sesuaikan fungsi pembantu `scan` agar memetakan kedua kolom tersebut ke field `SubstituteID` (*string) dan `TeamNote` (string) pada `domain.LeaveRequest`. Perbarui query SQL UPDATE di method `SaveDecision` agar menyimpan `substitute_id = $5` dan `team_note = $6` dengan status guard `status = 'SUBMITTED'`, serta memastikan status bertransisi menjadi `APPROVED` secara atomik bersama event audit LV-003.

**Alasan:** Kolom substitute_id dan team_note yang telah ditambahkan pada skema basis data harus disimpan dan dibaca kembali oleh adapter Postgres saat atasan menyetujui pengajuan cuti.

```go
const selectRequest = `
SELECT r.id, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason,
       r.status, r.reviewer_id, r.review_note, r.substitute_id, r.team_note, r.created_at, r.decided_at
FROM leave_requests r
JOIN employees e ON e.id = r.employee_id`

// Pada SaveDecision:
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, substitute_id = $5, team_note = $6, decided_at = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.SubstituteID, req.TeamNote, req.DecidedAt)
		if err != nil {
			return fmt.Errorf("save decision: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
```

**Kriteria penerimaan:**

- Fungsi Request dan Select membaca substitute_id dan team_note dengan benar.
- SaveDecision mengupdate kolom substitute_id dan team_note pada database saat persetujuan disimpan.
- SaveDecision tetap menolak update (mengembalikan domain.ErrConflict) jika status record bukan lagi SUBMITTED.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui domain.LeaveRequest dan logika domain.Decide untuk persetujuan inklusif

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan field `SubstituteID *string` dan `TeamNote string` pada struct `LeaveRequest`. Definisikan error domain `ErrApprovalBranchRequired`, `ErrInvalidSubstitute`, dan `ErrTeamNoteRequired`. Perbarui fungsi `Decide` agar menerima parameter `substituteID *string` dan `teamNote string`. Jika `decision == DecisionApprove`, validasi aturan inklusif (OR stack): minimal salah satu dari penunjukan pengganti (`substituteID != nil`) atau pengisian catatan tim (`teamNote != ""`) harus ada. Pastikan jika `substituteID` diisi, nilainya tidak boleh sama dengan `req.EmployeeID`. Jika lolos, set status `next.Status = StatusApproved`, `next.SubstituteID = substituteID`, dan `next.TeamNote = teamNote`.

**Alasan:** Sesuai perubahan C1, C2, C3, C4, C5, dan C6, saat atasan menyetujui cuti, alur memasuki blok inklusif yang mewajibkan memilih minimal salah satu cabang: menunjuk pengganti (bukan pemohon) atau menulis catatan untuk tim, atau keduanya.

```go
var (
	ErrApprovalBranchRequired = errors.New("at least one approval branch required")
	ErrInvalidSubstitute      = errors.New("substitute cannot be requester")
	ErrTeamNoteRequired       = errors.New("team note cannot be empty when selected")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, substituteID *string, teamNote string, now time.Time) (LeaveRequest, error) {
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
		if substituteID == nil && teamNote == "" {
			return LeaveRequest{}, ErrApprovalBranchRequired
		}
		if substituteID != nil && *substituteID == req.EmployeeID {
			return LeaveRequest{}, ErrInvalidSubstitute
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

- domain.Decide mengembalikan ErrApprovalBranchRequired jika saat DecisionApprove kedua pilihan (substituteID dan teamNote) bernilai kosong/nil.
- domain.Decide mengembalikan ErrInvalidSubstitute jika substituteID bernilai sama dengan req.EmployeeID.
- domain.Decide berhasil mengembalikan LeaveRequest dengan status StatusApproved, SubstituteID, dan TeamNote terisi jika minimal satu cabang valid dipenuhi.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui Service.Review untuk memvalidasi keberadaan pengganti dan meneruskan cabang persetujuan

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui tanda tangan method `Review` pada `Service` untuk menerima `substituteID *string` dan `teamNote string`. Tambahkan validasi: jika `substituteID != nil`, periksa apakah karyawan pengganti valid dan ada menggunakan `s.Store.Employee(ctx, *substituteID)`. Jika tidak ditemukan, kembalikan domain.ErrNotFound. Kemudian teruskan `substituteID` dan `teamNote` ke fungsi `domain.Decide`.

**Alasan:** Langkah LV-021 ('Tunjuk pengganti tugas') mensyaratkan pengganti adalah karyawan yang valid dan bukan pemohon cuti. Service bertugas memverifikasi eksistensi data pengganti sebelum mendelegasikan mutasi ke domain dan store.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string, substituteID *string, teamNote string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if substituteID != nil {
		if _, err := s.Store.Employee(ctx, *substituteID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	decided, err := domain.Decide(req, reviewer, decision, note, substituteID, teamNote, s.Now())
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

- Service.Review gagal dan mengembalikan error jika substituteID tidak ditemukan di Store.
- Service.Review berhasil meneruskan parameter pengganti dan catatan tim ke domain.Decide dan menyimpannya lewat Store.SaveDecision.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui reviewInput, mapping error, dan handler review pada HTTP adapter

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Perluas struct `reviewInput` dengan field `SubstituteID *string `json:"substituteId"`` dan `TeamNote string `json:"teamNote"``. Tambahkan entri pemetaan error baru pada slice `failures`: `domain.ErrApprovalBranchRequired` ke 422 `BRANCH_REQUIRED`, dan `domain.ErrInvalidSubstitute` ke 422 `INVALID_SUBSTITUTE`. Perbarui method `review` agar memanggil `h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note, in.SubstituteID, in.TeamNote)`.

**Alasan:** Endpoint persetujuan cuti memerlukan masukan cabang inklusif (pengganti tugas dan/atau catatan tim) dan harus memetakan pelanggaran aturan bisnis ke response HTTP problem JSON yang sesuai.

```go
type reviewInput struct {
	Note         string  `json:"note"`
	SubstituteID *string `json:"substituteId"`
	TeamNote     string  `json:"teamNote"`
}

// Pada tabel failures:
// {domain.ErrApprovalBranchRequired, http.StatusUnprocessableEntity, problem{"BRANCH_REQUIRED", "Pilih minimal satu: tunjuk pengganti atau tulis catatan tim."}},
// {domain.ErrInvalidSubstitute, http.StatusUnprocessableEntity, problem{"INVALID_SUBSTITUTE", "Pengganti tugas harus karyawan lain, bukan pemohon cuti."}},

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

- Request POST /api/v1/leave-requests/{id}/approve menerima substituteId dan teamNote dalam JSON body.
- Mengembalikan status 422 dengan code BRANCH_REQUIRED jika kedua pilihan cabang tidak diisi saat persetujuan.
- Mengembalikan status 422 dengan code INVALID_SUBSTITUTE jika substituteId sama dengan employeeId pemohon.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui interface LeaveRequest dan fungsi client approveLeaveRequest di frontend

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Perbarui type `LeaveRequest` agar mencakup `substituteId?: string | null` dan `teamNote?: string`. Tambahkan interface `ApproveLeaveInput` dengan properti opsional `substituteId?: string` dan `teamNote?: string`. Perbarui fungsi `approveLeaveRequest` agar menerima parameter `input: ApproveLeaveInput` dan mengirimkannya sebagai payload JSON body pada request POST ke `/leave-requests/${id}/approve`.

**Alasan:** Frontend API client perlu mendukung pengiriman data cabang inklusif yang dipilih atasan (menunjuk pengganti atau mengisi catatan untuk tim) saat menyetujui pengajuan cuti.

```ts
export interface ApproveLeaveInput {
  substituteId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch (recorded by LV-003) */
export function approveLeaveRequest(actorId: string, id: string, input: ApproveLeaveInput = {}): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi approveLeaveRequest mengirimkan JSON body berisi substituteId dan teamNote jika diberikan.
- Type LeaveRequest di frontend merefleksikan field substituteId dan teamNote yang dikembalikan API.

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Tambahkan opsi penunjukan pengganti tugas dan catatan tim pada form peninjauan cuti atasan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S6, S7

Perbarui komponen `LeaveReviewPanel` dan sub-komponen `ReviewItem` agar menerima prop daftar karyawan `employees: Employee[]` (didapat dari `LeaveWorkspace`). Tambahkan checkbox opsi inklusif 'Tunjuk pengganti tugas' (`hasSubstitute`) dan 'Tulis catatan tim' (`hasTeamNote`). Sediakan dropdown select karyawan untuk pengganti tugas (memfilter agar pemohon cuti `request.employeeId` dan atasan saat ini tidak bisa dipilih) dan input textarea untuk `teamNote`. Validasi saat atasan menekan tombol 'Setujui' bahwa minimal salah satu cabang dipilih, karyawan pengganti valid dipilih jika opsi pengganti aktif, dan catatan tim tidak kosong jika opsi catatan tim aktif. Panggil `approveLeaveRequest(actorId, request.id, { substituteId: hasSubstitute ? substituteId : undefined, teamNote: hasTeamNote ? teamNote.trim() : undefined })`.

**Alasan:** Sesuai aturan diagram BPMN untuk percabangan inklusif (XOR-OR stack): 'Saat menyetujui, atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya. Paling tidak salah satu.' dan 'Pengganti adalah karyawan lain, bukan pemohon.'

```tsx
interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onDecided: (req: LeaveRequest) => void;
}

function ReviewItem({ actorId, request, employees, onDecided }: ReviewItemProps) {
  const [note, setNote] = useState("");
  const [hasSubstitute, setHasSubstitute] = useState(false);
  const [substituteId, setSubstituteId] = useState("");
  const [hasTeamNote, setHasTeamNote] = useState(false);
  const [teamNote, setTeamNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const substituteCandidates = employees.filter((e) => e.id !== request.employeeId);

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "approve") {
      if (!hasSubstitute && !hasTeamNote) {
        setError("Pilih minimal satu: tunjuk pengganti tugas atau tulis catatan tim.");
        return;
      }
      if (hasSubstitute && !substituteId) {
        setError("Pilih karyawan pengganti tugas.");
        return;
      }
      if (hasTeamNote && teamNote.trim() === "") {
        setError("Tuliskan catatan untuk tim.");
        return;
      }
    }
    setBusy(true);
    try {
      const decided = decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, {
            substituteId: hasSubstitute ? substituteId : undefined,
            teamNote: hasTeamNote ? teamNote.trim() : undefined,
          })
        : await rejectLeaveRequest(actorId, request.id, note);
      onDecided(decided);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
    } finally {
      setBusy(false);
    }
  }
  // ... render JSX branch controls and inputs
}
```

**Kriteria penerimaan:**

- Tombol 'Setujui' memvalidasi bahwa minimal salah satu checkbox ('Tunjuk pengganti tugas' atau 'Tulis catatan tim') tercentang.
- Dropdown pengganti tugas tidak menampilkan karyawan yang sedang mengajukan cuti (request.employeeId).
- Payload `approveLeaveRequest` mengirimkan `substituteId` dan `teamNote` yang sesuai dengan input atasan.
- Pesan error ditampilkan di UI jika validasi lokal atau validasi backend gagal.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S9. Teruskan data daftar karyawan (employees) ke LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 98%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S6, S7

Perbarui pemanggilan `LeaveReviewPanel` di dalam komponen `LeaveWorkspace` agar meneruskan prop `employees={employees}` yang sudah dimuat dari API `listEmployees()`. Hal ini diperlukan agar panel peninjau cuti dapat mengisi pilihan dropdown pengganti tugas.

**Alasan:** Komponen `LeaveReviewPanel` membutuhkan daftar karyawan yang tersedia untuk memilih pengganti tugas bukan pemohon cuti.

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

- Prop `employees` diteruskan secara lengkap ke `LeaveReviewPanel`.
- Komponen `LeaveWorkspace` tetap merender workspace dengan benar tanpa type error pada TypeScript.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S10. Tampilkan kolom Pengganti dan Catatan Tim pada tabel daftar permintaan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui tabel pada `LeaveList` untuk menampilkan informasi hasil keputusan inklusif: tambahkan kolom 'Pengganti' (menampilkan `r.substituteId` atau nama pengganti jika tersedia) dan 'Catatan Tim' (menampilkan `r.teamNote` atau tanda '—' jika kosong). Pastikan elemen rincian ditampilkan dengan rapi di daftar.

**Alasan:** Sesuai kebutuhan pengajuan cuti dan checklist ui.status_label: menampilkan data langkah baru penunjukan pengganti tugas dan catatan tim pada daftar keputusan cuti yang dapat dilihat karyawan maupun atasan.

```tsx
                <thead>
                  <tr>
                    {showEmployee && <th scope="col">Karyawan</th>}
                    <th scope="col">Tanggal</th>
                    <th scope="col">Hari</th>
                    <th scope="col">Status</th>
                    <th scope="col">Pengganti</th>
                    <th scope="col">Catatan Tim</th>
                    <th scope="col">Catatan</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employeeName}</td>}
                      <td>{formatRange(r.startDate, r.endDate)}</td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                      </td>
                      <td className="leave-muted">{r.substituteId || "—"}</td>
                      <td className="leave-muted">{r.teamNote || "—"}</td>
                      <td className="leave-muted">{r.reviewNote || "—"}</td>
                    </tr>
                  ))}
                </tbody>
```

**Kriteria penerimaan:**

- Tabel permintaan cuti menampilkan kolom 'Pengganti' dan 'Catatan Tim'.
- Nilai yang kosong dirender sebagai tanda strip ('—').
- Nilai `substituteId` dan `teamNote` dari data `r` ditampilkan dengan benar.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Tambahkan aturan CSS untuk opsi percabangan persetujuan pada leave review panel

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10

Tambahkan class CSS `.leave-review__branches`, `.leave-review__branch-option`, dan input field pendukung di `leave.css` untuk mengatur tata letak checkbox, dropdown penunjukan pengganti, serta textarea catatan tim agar konsisten dengan desain form dan tema kartu yang sudah ada.

**Alasan:** Memastikan elemen form baru (checkbox percabangan, dropdown pengganti, textarea catatan tim) tersusun rapi dengan spasi dan token warna yang konsisten sesuai standar desain aplikasi.

```css
.leave-review__branches {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin: 12px 0;
  padding: 12px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-review__branch-option {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.leave-review__branch-option label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 500;
  cursor: pointer;
}
```

**Kriteria penerimaan:**

- Bagian pemilihan cabang memiliki batas dan latar belakang yang selaras dengan variabel `--color-page` dan `--color-line`.
- Kontrol checkbox dan form input penunjukan pengganti serta catatan tim tertata rapi secara vertikal.
- Tampilan responsif dan tidak merusak layout kartu review yang ada.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Tambah unit test domain.Decide untuk semua variasi cabang persetujuan inklusif

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Menambahkan pengujian untuk fungsi `Decide` dengan skenario cabang OR persetujuan: (1) hanya tunjuk pengganti (`substituteID`), (2) hanya tulis catatan tim (`teamNote`), (3) tunjuk pengganti sekaligus tulis catatan tim, (4) kondisi batas gagal saat tidak ada cabang yang dipilih (`ErrApprovalBranchRequired`), dan (5) kondisi gagal saat pengganti adalah pemohon cuti itu sendiri (`ErrInvalidSubstitute`).

**Alasan:** Sesuai keputusan C2 dan aturan BPMN pada XOR-OR stack persetujuan, atasan harus memilih minimal satu opsi (pengganti atau catatan tim) dan pengganti tidak boleh merupakan pemohon cuti.

```go
func TestDecideInclusiveApprovalBranches(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara", now)
	sub := "e-dimas"
	sameSub := rina.ID

	// Sukses: hanya pengganti
	if got, err := Decide(req, budi, DecisionApprove, "", &sub, "", now); err != nil || *got.SubstituteID != sub || got.TeamNote != "" {
		t.Fatalf("only substitute failed: %v, %+v", err, got)
	}
	// Sukses: hanya catatan tim
	if got, err := Decide(req, budi, DecisionApprove, "", nil, "Untuk tim", now); err != nil || got.TeamNote != "Untuk tim" || got.SubstituteID != nil {
		t.Fatalf("only team note failed: %v, %+v", err, got)
	}
	// Sukses: keduanya
	if got, err := Decide(req, budi, DecisionApprove, "", &sub, "Untuk tim", now); err != nil || *got.SubstituteID != sub || got.TeamNote != "Untuk tim" {
		t.Fatalf("both failed: %v, %+v", err, got)
	}
	// Gagal: tidak memilih satupun cabang
	if _, err := Decide(req, budi, DecisionApprove, "", nil, "", now); !errors.Is(err, ErrApprovalBranchRequired) {
		t.Fatalf("want ErrApprovalBranchRequired, got %v", err)
	}
	// Gagal: pengganti adalah pemohon sendiri
	if _, err := Decide(req, budi, DecisionApprove, "", &sameSub, "", now); !errors.Is(err, ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Semua kombinasi valid dari `substituteID` dan `teamNote` menghasilkan request berstatus `StatusApproved` dengan field tersimpan sesuai.
- Pemanggilan `Decide` tanpa `substituteID` dan tanpa `teamNote` mengembalikan error `domain.ErrApprovalBranchRequired`.
- Pemanggilan `Decide` dengan `substituteID == req.EmployeeID` mengembalikan error `domain.ErrInvalidSubstitute`.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S13. Perbarui TestReviewRecordsTheBranchTask di application service untuk mencakup cabang inklusif dan validasi pengganti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Memperbarui pemanggilan `svc.Review` dalam `TestReviewRecordsTheBranchTask` agar menyediakan argumen `substituteID` dan `teamNote`. Menguji kombinasi: persetujuan dengan hanya pengganti (validasi eksistensi pengganti lewat store), hanya catatan tim, dan keduanya. Memverifikasi trace tetap tercatat sesuai keputusan serta memvalidasi penolakan saat pengganti tidak terdaftar di sistem.

**Alasan:** Method `Service.Review` kini menerima parameter tambahan `substituteID *string` dan `teamNote string` sesuai perubahan C3, C4, C5, dan C6, sehingga test baseline lama yang memanggil fungsi dengan 5 argumen perlu disesuaikan agar tidak compile error dan menguji alur baru.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	sub := "e-dimas"
	for _, c := range []struct {
		decision domain.Decision
		note     string
		subID    *string
		teamNote string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", &sub, "", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionApprove, "", nil, "Catatan tim", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionApprove, "", &sub, "Catatan tim", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, "Tim sedang kurang orang", nil, "", domain.StatusRejected, domain.TraceReject},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)

		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note, c.subID, c.teamNote)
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

- Pengujian penyetujuan dengan kombinasi `subID` dan `teamNote` berjalan sukses dan menghasilkan event trace `TraceApprove`.
- Pengujian penolakan dengan catatan penolakan tetap menghasilkan event trace `TraceReject`.
- Pemanggilan `svc.Review` dengan substitute ID yang tidak ada pada `store.People` mengembalikan `domain.ErrNotFound`.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S14. Perbarui pengujian HTTP handler untuk endpoint approve dan penanganan konflik

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Memperbarui `TestSubmitThenApprove` dan `TestDecidingTwiceIsAConflict` pada `handler_test.go` agar payload POST `/approve` menyertakan JSON yang valid (`{"substituteId":"e-dimas","teamNote":"Tolong backup"}`). Menambahkan kasus uji pada `TestErrorsMapToStatusAndCode` untuk memvalidasi error 422 `BRANCH_REQUIRED` (jika body `{}`) dan error 422 `INVALID_SUBSTITUTE` (jika substituteId adalah pemohon `e-rina`).

**Alasan:** Handler endpoint `/approve` sekarang mengharapkan payload `substituteId` dan/atau `teamNote`. Request approval tanpa payload tersebut akan ditolak dengan status 422 `BRANCH_REQUIRED`.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	approvePayload := `{"substituteId":"e-dimas","teamNote":"Tolong backup rina"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approvePayload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["substituteId"] != "e-dimas" || data["teamNote"] != "Tolong backup rina" {
		t.Fatalf("unexpected approval fields: %+v", data)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- `TestSubmitThenApprove` berhasil mengeksekusi POST `/approve` dengan status 200 dan mengembalikan field `substituteId` dan `teamNote` yang sesuai.
- `TestDecidingTwiceIsAConflict` mengirimkan payload approval yang valid pada approve pertama sebelum memicu konflik 409 pada reject berikutnya.
- Error `BRANCH_REQUIRED` dan `INVALID_SUBSTITUTE` terpetakan ke HTTP 422 dengan pesan JSON yang sesuai.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S15. Perbarui unit test LeaveReviewPanel untuk interaksi pemilihan pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Menyesuaikan unit test `LeaveReviewPanel` agar mengoper prop `employees` ke komponen. Menambahkan skenario uji UI: (1) Menampilkan pesan error validasi ketika tombol 'Setujui' diklik tanpa memilih salah satu cabang (pengganti atau catatan tim), (2) Memilih opsi 'Tunjuk pengganti tugas', memilih karyawan dari dropdown, dan memverifikasi `api.approveLeaveRequest` dipanggil dengan `{ substituteId: '...' }`, (3) Memilih opsi 'Tulis catatan tim', mengisi textarea, dan memverifikasi payload `{ teamNote: '...' }` terkirim, serta (4) Memilih kedua cabang sekaligus dan memastikan kedua nilai terkirim.

**Alasan:** Komponen `LeaveReviewPanel` kini menerima prop `employees` dan mengharuskan interaksi pemilihan cabang XOR-OR sebelum tombol approval dikirim ke backend.

```tsx
const sampleEmployees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-dimas", name: "Dimas", role: "employee" },
  { id: "e-budi", name: "Budi", role: "manager" },
];

it("requires at least one branch before approving", async () => {
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={sampleEmployees} onDecided={vi.fn()} />);
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu: tunjuk pengganti tugas atau tulis catatan tim.");
});

it("approves with substitute and team note when selected", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED", substituteId: "e-dimas", teamNote: "Catatan tim" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={sampleEmployees} onDecided={onDecided} />);

  await userEvent.click(screen.getByLabelText("Tunjuk pengganti tugas"));
  await userEvent.selectOptions(screen.getByLabelText("Karyawan pengganti"), "e-dimas");
  await userEvent.click(screen.getByLabelText("Tulis catatan tim"));
  await userEvent.type(screen.getByLabelText("Catatan untuk tim"), "Catatan tim");

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("e-budi", "r1", { substituteId: "e-dimas", teamNote: "Catatan tim" });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Komponen menampilkan pesan error jika atasan menekan 'Setujui' tanpa mencentang salah satu cabang.
- Dropdown karyawan pengganti tidak memuat nama pemohon cuti (`request.employeeId`).
- `api.approveLeaveRequest` dipanggil dengan parameter `substituteId` dan `teamNote` sesuai isian form ketika persetujuan berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: tidak berlaku (Opsi keputusan Disetujui (keputusan == 'setujui') sudah ada di domain logic (DecisionApprove) dengan guard yang memeriksa reviewer bukan pemohon dan status masih SUBMITTED (E11); perubahan C1 hanya mengalirkan hasil setuju ke blok inkusif XOR-OR baru tanpa mengubah guard status baseline.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: tidak berlaku (Pilihan keputusan 'Setujui' sudah tersedia pada LeaveReviewPanel (E1, E15); perubahan C1 hanya merestrukturisasi alur proses bisnis berikutnya ke blok XOR-OR tanpa mengubah opsi keputusan atasan pada form review.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'approve' dan endpoint terkait sudah ada di API handler dan domain (E3, E11, E17); C1 tidak menambahkan nilai keputusan baru pada API.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: tidak berlaku (Logika domain untuk cabang keputusan 'setujui' sudah ditangani oleh domain.Decide dan Service.Review (E9, E11); penanganan cabang spesifik di dalam blok XOR-OR ('Tunjuk pengganti tugas' / 'Tulis catatan untuk tim') ditangani oleh perubahan terkait C2, C4, C5, dan C6.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan sudah tercakup pada test baseline (E1, E10); skenario baru terkait pilihan cabang tugas lanjutan di dalam blok XOR-OR merupakan cakupan perubahan C2, C5, dan C6.)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S12)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Opsi keputusan 'Disetujui' tetap ada pada antarmuka peninjauan (C1 menggantikannya dengan percabangan baru ke tugas penunjukan pengganti/catatan), sehingga tombol keputusan tidak dihapus dari UI.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' tidak ditolak atau dihilangkan dari sistem, melainkan diarahkan ke alur XOR-OR stack baru (C1).)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: ditangani (S4)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Penghapusan cabang transisi langsung tidak memerlukan migrasi basis data karena status APPROVED dan data rekaman sebelumnya tetap valid untuk riwayat yang ada.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.record_chosen`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.sync_chosen`: ditangani (S1, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.choice`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.combinations`: ditangani (S13, S15)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.ui`: ditangani (S15)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.existing`: ditangani (S14)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-021` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S13, S14, S15)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S15)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-022` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S13, S14, S15)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S15)

## Asumsi

- Cabang persetujuan pada LV-002 tetap menghasilkan keputusan 'approve' yang sama, sedangkan pembentukan task baru serta kondisi pilihan inclusive OR ditangani pada perubahan C2 hingga C6.
- Pilihan cabang OR (ada_pengganti dan/atau ada_catatan_tim) ditentukan oleh atasan pada saat menyetujui permintaan cuti.
- Persetujuan permintaan cuti kini tidak langsung mengubah status menjadi APPROVED melainkan melalui tugas pengganti/catatan tim terlebih dahulu sesuai perubahan C1-C6.
- Atasan langsung menentukan pilihan cabang inklusif pada saat menekan tombol persetujuan di form/panel review.
- Daftar karyawan aktif dapat diperoleh melalui API yang ada untuk mengisi pilihan pengganti tugas pada antarmuka atasan.
- Karena 'Tunjuk pengganti tugas' berada dalam blok cabang persetujuan (XOR-OR stack) yang langsung dilakukan oleh atasan saat menyetujui, input pengganti digabungkan ke dalam formulir persetujuan pada LeaveReviewPanel.
- Karena 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim' berada dalam inclusive split langsung setelah keputusan setujui oleh atasan yang sama tanpa ada pihak lain di antaranya, kedua input dapat diselesaikan dalam formulir persetujuan pada user task peninjauan yang sama.

## Risiko

- Apakah cabang inklusif (ada_pengganti dan ada_catatan_tim) diselesaikan sekaligus dalam satu form persetujuan atau menjadi antrean tugas terpisah di BPMN untuk diselesaikan sebelum status berubah menjadi APPROVED.
- Apakah penunjukan pengganti tugas (LV-021) dan penulisan catatan tim (LV-022) harus selalu diputuskan bersamaan pada modal/layar persetujuan atasan, ataukah BPMN mengharuskan adanya tugas/layar terpisah setelah tombol setuju ditekan?
- Jika data karyawan pada frontend gagal dimuat atau kosong, dropdown penunjukan pengganti tugas tidak dapat dipilih oleh atasan.

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`state.sync_chosen`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestDecide`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 128618 tokens · 119 s
