# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:33 UTC

## Ringkasan

Rencana ini menambahkan alur XOR-OR stack saat persetujuan cuti, di mana atasan wajib memilih pengganti tugas, menulis catatan untuk tim, atau keduanya sebelum cuti disetujui. Perubahan mencakup migrasi database untuk kolom substitute_id dan team_note beserta constraint-nya, pembaruan logika domain/usecase/handler persetujuan, penyesuaian UI pada panel review dan daftar cuti, serta cakupan pengujian backend dan frontend yang komprehensif.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tunjuk pengganti tugas", "Tulis catatan untuk tim"). · τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah catatan untuk tim wajib diisi jika atasan tidak memilih opsi menunjuk pengganti tugas, atau ada batas minimal karakter?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S4, S5, S6 | S8 | S12 |
| Tunjuk pengganti tugas · `ADD_DECISION` | - | S4, S5, S6 | S7, S8 | S13, S14, S15 |
| Tunjuk pengganti tugas · `STACK_FORMED` | S1, S2 | S4, S5, S6 | S7, S8 | S13, S14, S15 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11 | S12, S15 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S10, S11 | S12, S14, S15 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom substitute_id dan team_note serta constraint pendukung pada leave_requests

**CREATE** `backend/migrations/000003_add_or_branch_tracking.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menambahkan kolom `substitute_id` (merujuk ke `employees.id`) dan `team_note` (tipe `TEXT NOT NULL DEFAULT ''`) pada tabel `leave_requests`. Menambahkan constraint pemeriksaan bahwa jika status bernilai 'APPROVED', setidaknya salah satu dari `substitute_id` tidak null atau `team_note` tidak kosong, serta `substitute_id` tidak boleh sama dengan `employee_id`.

**Alasan:** Sesuai perubahan C4, C5, dan C6, cabang OR mensyaratkan saat disetujui atasan menunjuk pengganti, menulis catatan tim, atau keduanya (paling tidak salah satu). Pengganti juga tidak boleh pemohon sendiri.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests
    ADD CONSTRAINT check_substitute_not_requester
        CHECK (substitute_id IS NULL OR substitute_id <> employee_id),
    ADD CONSTRAINT check_approval_or_branches
        CHECK (
            status <> 'APPROVED' OR (
                substitute_id IS NOT NULL OR char_length(team_note) > 0
            )
        );
```

**Kriteria penerimaan:**

- Migrasi 000003_add_or_branch_tracking.up.sql berhasil dieksekusi tanpa error.
- Kolom substitute_id dan team_note terbentuk pada tabel leave_requests.
- Constraint check_substitute_not_requester menolak jika substitute_id sama dengan employee_id.
- Constraint check_approval_or_branches menolak status APPROVED jika substitute_id NULL dan team_note kosong.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Rollback perubahan kolom substitute_id dan team_note pada leave_requests

**CREATE** `backend/migrations/000003_add_or_branch_tracking.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menghapus constraint `check_approval_or_branches` dan `check_substitute_not_requester`, lalu menghapus kolom `substitute_id` dan `team_note` dari tabel `leave_requests`.

**Alasan:** Memastikan integritas skema database dapat dikembalikan (down migration) sesuai konvensi migrations yang ada.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_approval_or_branches,
    DROP CONSTRAINT IF EXISTS check_substitute_not_requester,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS substitute_id;
```

**Kriteria penerimaan:**

- Migrasi rollback 000003_add_or_branch_tracking.down.sql berhasil dieksekusi dan menghapus kolom yang ditambahkan.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui SaveDecision untuk menyimpan substitute_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 100%

Mengubah query UPDATE pada fungsi `SaveDecision` di `Store` agar mengikutsertakan kolom `substitute_id` dan `team_note` saat status pengajuan cuti diperbarui.

**Alasan:** Data keputusan persetujuan yang melibatkan penunjukan pengganti tugas dan catatan untuk tim harus disimpan ke database bersamaan dengan pembaruan status.

```go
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
```

**Kriteria penerimaan:**

- Fungsi SaveDecision menyimpan substitute_id dan team_note saat status cuti diubah menjadi APPROVED.
- Jika status bukan SUBMITTED atau baris tidak ditemukan, domain.ErrConflict tetap dikembalikan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui LeaveRequest domain dan fungsi Decide untuk penunjukan pengganti dan catatan tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan field SubstituteID (*string) dan TeamNote (string) pada struct LeaveRequest, serta perkenalkan konstanta trace LV-021 (Tunjuk pengganti tugas) dan LV-022 (Tulis catatan untuk tim) serta error domain ErrSelfSubstitute, ErrSubstituteRequired, ErrApprovalBranchRequired. Pada fungsi Decide, tambahkan parameter substituteID *string dan teamNote string. Jika decision == DecisionApprove, validasi bahwa minimal salah satu cabang terisi: substituteID != nil atau teamNote != "". Jika substituteID diberikan, validasi bahwa substituteID bukan ID pemohon (req.EmployeeID); bila sama, kembalikan ErrSelfSubstitute. Simpan nilai substituteID dan teamNote ke entitas LeaveRequest.

**Alasan:** Sesuai aturan BPMN pada gateway GW-LV-PILIH-SPLIT dan task LV-021 & LV-022, persetujuan atasan harus memilih salah satu atau kedua cabang (pengganti atau catatan tim) dan pengganti tidak boleh merupakan pemohon cuti itu sendiri.

```go
var (
	ErrSelfSubstitute         = errors.New("pengganti tidak boleh pemohon cuti")
	ErrApprovalBranchRequired = errors.New("wajib menunjuk pengganti atau menulis catatan untuk tim")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, substituteID *string, teamNote string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == reviewer.ID { return LeaveRequest{}, ErrSelfReview }
	if req.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	note = strings.TrimSpace(note)
	teamNote = strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		if (substituteID == nil || *substituteID == "") && teamNote == "" {
			return LeaveRequest{}, ErrApprovalBranchRequired
		}
		if substituteID != nil && *substituteID != "" && *substituteID == req.EmployeeID {
			return LeaveRequest{}, ErrSelfSubstitute
		}
		next.Status = StatusApproved
		next.SubstituteID = substituteID
		next.TeamNote = teamNote
	case DecisionReject:
		if note == "" { return LeaveRequest{}, ErrNoteRequired }
		next.Status = StatusRejected
	default:
		return LeaveRequest{}, ErrUnknownDecision
	}
	next.ReviewerID = reviewer.ID; next.ReviewNote = note; decided := now; next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- Decide menolak persetujuan jika substituteID kosong dan teamNote kosong dengan ErrApprovalBranchRequired
- Decide menolak persetujuan jika substituteID sama dengan employee_id pemohon dengan ErrSelfSubstitute
- Decide menetapkan status StatusApproved, SubstituteID, dan TeamNote ketika validasi lolos
- Decide untuk DecisionReject tetap berfungsi dan mewajibkan catatan penolakan

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui Service.Review untuk menerima input opsi pengganti dan catatan tim

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Perbarui method Review pada Service agar menerima struct ReviewInput (atau parameter substituteID *string dan teamNote string). Sebelum memanggil domain.Decide, jika substituteID diisi, verifikasi keberadaan karyawan pengganti melalui s.Store.Employee(ctx, *substituteID). Teruskan data ke domain.Decide, lalu simpan keputusan dengan memanggil s.Store.SaveDecision(ctx, decided, decision.Trace()).

**Alasan:** Use case Service mengoordinasikan verifikasi keberadaan pegawai pengganti dan persistensi status pengajuan cuti beserta cabang inklusif yang dipilih.

```go
type ReviewOptions struct {
	SubstituteID *string `json:"substituteId"`
	TeamNote     string  `json:"teamNote"`
}

func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string, opts ReviewOptions) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if opts.SubstituteID != nil && *opts.SubstituteID != "" {
		if _, err := s.Store.Employee(ctx, *opts.SubstituteID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	decided, err := domain.Decide(req, reviewer, decision, note, opts.SubstituteID, opts.TeamNote, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Review mengembalikan error jika substituteId diberikan tetapi karyawan tidak ditemukan di store
- Review meneruskan substituteId dan teamNote ke domain.Decide
- Review menyimpan record pengajuan yang disetujui bersama substitute_id dan team_note melalui Store.SaveDecision

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui HTTP handler review dan reviewInput untuk menerima payload substituteId dan teamNote

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Perluas struct reviewInput dengan menambahkan field `SubstituteID *string json:"substituteId"` dan `TeamNote string json:"teamNote"`. Daftarkan pemetaan domain error baru (ErrApprovalBranchRequired ke 422 Unprocessable Entity dengan kode INVALID_APPROVAL_BRANCH, ErrSelfSubstitute ke 422 dengan kode SELF_SUBSTITUTE). Sesuaikan pemanggilan h.Service.Review di method review agar meneruskan ReviewOptions.

**Alasan:** Endpoint HTTP approve perlu menerima pilihan cabang pengganti dan catatan tim serta merespons dengan kode error yang tepat jika aturan bisnis dilanggar.

```go
type reviewInput struct {
	Note         string  `json:"note"`
	SubstituteID *string `json:"substituteId"`
	TeamNote     string  `json:"teamNote"`
}

// Pada failure mapping:
// {domain.ErrApprovalBranchRequired, http.StatusUnprocessableEntity, problem{"INVALID_APPROVAL_BRANCH", "Wajib menunjuk pengganti atau mengisi catatan tim."}},
// {domain.ErrSelfSubstitute, http.StatusUnprocessableEntity, problem{"SELF_SUBSTITUTE", "Pengganti tidak boleh pemohon cuti."}},

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) { return }
	opts := application.ReviewOptions{SubstituteID: in.SubstituteID, TeamNote: in.TeamNote}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note, opts)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- POST /leave-requests/{id}/approve menerima body JSON dengan substituteId dan/atau teamNote
- POST /leave-requests/{id}/approve menghasilkan HTTP 422 bila tidak ada pengganti maupun catatan tim
- POST /leave-requests/{id}/approve menghasilkan HTTP 422 bila substituteId sama dengan employeeId pemohon
- POST /leave-requests/{id}/reject tetap berfungsi normal dengan body note

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui klien approveLeaveRequest untuk mengirimkan substituteId dan teamNote

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Tambahkan tipe ApproveLeaveInput dengan field opsional substituteId?: string dan teamNote?: string. Modifikasi fungsi approveLeaveRequest(actorId: string, id: string, input?: ApproveLeaveInput): Promise<LeaveRequest> agar mengirimkan payload JSON yang berisi substituteId dan teamNote ke endpoint /leave-requests/${id}/approve.

**Alasan:** Frontend memerlukan antarmuka API yang mendukung pengiriman pilihan cabang atasan saat menyetujui pengajuan cuti.

```tsx
export interface ApproveLeaveInput {
  substituteId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch with substitute/team note */
export function approveLeaveRequest(
  actorId: string,
  id: string,
  input: ApproveLeaveInput = {}
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- approveLeaveRequest mengirimkan JSON body yang memuat substituteId dan teamNote jika diberikan
- approveLeaveRequest tetap kompatibel jika dipanggil dengan parameter default kosong
- Mengembalikan Promise<LeaveRequest> sesuai respon API

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui form review untuk mendukung penunjukan pengganti tugas dan catatan tim saat menyetujui cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S6, S7

Perluas properti komponen `LeaveReviewPanel` dan `ReviewItem` dengan menerima daftar karyawan (`employees: Employee[]`). Pada `ReviewItem`, tambahkan state `substituteId` dan `teamNote`. Ketika tombol 'Setujui' ditekan, lakukan validasi sisi klien bahwa minimal salah satu cabang XOR-OR dipilih (baik pengganti dipilih atau catatan tim diisi). Jika pengganti dipilih, pastikan bukan ID pemohon cuti (`request.employeeId`). Panggil fungsi `approveLeaveRequest(actorId, request.id, { substituteId: substituteId || undefined, teamNote })` dengan payload tersebut. Tampilkan dropdown pemilihan karyawan pengganti (yang mengecualikan pemohon) dan textarea catatan untuk tim di bawah rincian permintaan.

**Alasan:** Sesuai alur BPMN baru dan analitis (C1, C2, C4, C5, C6), saat menyetujui cuti atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya (minimal salah satu). UI panel peninjauan atasan perlu menyediakan kontrol pemilihan pengganti (bukan pemohon) dan input catatan tim.

```tsx
interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onDecided: (decided: LeaveRequest) => void;
}

function ReviewItem({ actorId, request, employees, onDecided }: ReviewItemProps) {
  const [note, setNote] = useState("");
  const [substituteId, setSubstituteId] = useState("");
  const [teamNote, setTeamNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const eligibleSubstitutes = employees.filter((e) => e.id !== request.employeeId);

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "approve" && !substituteId && teamNote.trim() === "") {
      setError("Wajib menunjuk pengganti atau menulis catatan untuk tim.");
      return;
    }
    setBusy(true);
    try {
      const decided = decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, { substituteId: substituteId || undefined, teamNote: teamNote.trim() })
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

- Dropdown pengganti tugas tidak menampilkan pemohon cuti sebagai pilihan pengganti.
- Menekan 'Setujui' tanpa memilih pengganti dan tanpa mengisi catatan tim memunculkan pesan error validasi.
- Menekan 'Setujui' dengan setidaknya salah satu terisi berhasil memanggil approveLeaveRequest dengan payload yang sesuai.
- Menolak permohonan tetap memerlukan input catatan penolakan tanpa mewajibkan pengganti atau catatan tim.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S9. Teruskan daftar karyawan ke komponen LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 98%

Bergantung pada: S6, S7

Perbarui pemanggilan `LeaveReviewPanel` di dalam `LeaveWorkspace` dengan memberikan prop `employees={employees}` yang sudah dimuat oleh workspace.

**Alasan:** `LeaveReviewPanel` dan `ReviewItem` membutuhkan daftar karyawan untuk menampilkan pilihan pengganti tugas yang valid (bukan pemohon).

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

- Prop employees berhasil diteruskan ke LeaveReviewPanel tanpa error tipe TypeScript.
- Daftar karyawan yang dimuat dari listEmployees tersedia untuk pemilihan pengganti cuti.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)

#### S10. Tampilkan informasi pengganti dan catatan tim pada daftar permohonan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui tabel `LeaveList` untuk menambahkan kolom atau baris informasi pengganti tugas dan catatan untuk tim bagi permohonan yang disetujui. Tampilkan nilai `teamNote` dan `substituteName` / `substituteId` jika ada.

**Alasan:** Sesuai analitis C6 [ui.status_label] dan BPMN 'Lihat keputusan cuti', karyawan dan tim perlu melihat catatan tim serta pengganti tugas yang ditunjuk saat cuti disetujui.

```tsx
                <thead>
                  <tr>
                    {showEmployee && <th scope="col">Karyawan</th>}
                    <th scope="col">Tanggal</th>
                    <th scope="col">Hari</th>
                    <th scope="col">Status</th>
                    <th scope="col">Pengganti</th>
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
                      <td className="leave-muted">{r.teamNote || r.reviewNote || "—"}</td>
                    </tr>
                  ))}
```

**Kriteria penerimaan:**

- Kolom pengganti menampilkan ID atau nama pengganti bila ada, atau tanda hubung em-dash ('—') jika kosong.
- Kolom catatan menampilkan catatan tim atau catatan tinjauan yang relevan.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Tambahkan gaya tampilan kontrol percabangan persetujuan cuti pada panel review

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10

Tambahkan aturan CSS untuk tata letak input grup persetujuan di dalam `.leave-review__item`, mencakup field dropdown penunjukan pengganti tugas dan textarea catatan tim agar konsisten dengan desain form yang ada.

**Alasan:** Menjamin tampilan UI penunjukan pengganti dan catatan tim rapi, responsif, dan selaras dengan design token sistem yang ditentukan di globals.css.

```css
.leave-review__branches {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px solid var(--color-line);
}

.leave-review__branch-label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 0.875rem;
  color: var(--color-ink);
  font-weight: 500;
}

.leave-review__hint {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  font-weight: normal;
}
```

**Kriteria penerimaan:**

- Field input penunjukan pengganti dan catatan tim terbungkus rapi di dalam kartu item review.
- Jarak dan warna selaras dengan design token var(--color-line), var(--radius), dan var(--color-page).

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Perbarui unit test usecase Service.Review untuk percabangan persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Perbarui fungsi `TestReviewRecordsTheBranchTask` dan pemanggilan `svc.Review` di backend/internal/leave/application/service_test.go agar menerima parameter ReviewOptions{SubstituteID, TeamNote}. Tambahkan kasus uji di mana persetujuan menyertakan penunjukan pengganti tugas (memastikan karyawan pengganti diperiksa keberadaannya di store) dan catatan tim tersimpan dengan benar. Tambahkan juga kasus uji penolakan saat opsi pengganti tidak valid atau saat kedua opsi kosong.

**Alasan:** Sesuai keputusan analis pada C1, C5, dan C6, method Review pada use case layer kini menerima struct ReviewOptions. Pengujian unit use case perlu memvalidasi alur eksekusi persetujuan beserta pencatatan trace dan validasi reviewer/substitute.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	dimasID := "e-dimas"
	cases := []struct {
		name     string
		decision domain.Decision
		note     string
		opts     ReviewOptions
		status   domain.Status
		trace    string
	}{
		{"approve with substitute", domain.DecisionApprove, "", ReviewOptions{SubstituteID: &dimasID}, domain.StatusApproved, domain.TraceApprove},
		{"approve with team note", domain.DecisionApprove, "", ReviewOptions{TeamNote: "Koordinasi dengan Dimas"}, domain.StatusApproved, domain.TraceApprove},
		{"reject with note", domain.DecisionReject, "Tim sedang kurang orang", ReviewOptions{}, domain.StatusRejected, domain.TraceReject},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)

			got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note, c.opts)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != c.status || store.Log[1].Trace != c.trace {
				t.Fatalf("got status %s trace %s", got.Status, store.Log[1].Trace)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memanggil svc.Review dengan ReviewOptions yang valid.
- Pengujian mencakup skenario persetujuan dengan pengganti saja, dengan catatan tim saja, dan penolakan dengan catatan.
- Memverifikasi bahwa status permohonan dan trace event tersimpan di store sesuai ekspektasi.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S13. Perbarui unit test domain untuk pengujian kombinasi cabang persetujuan inklusif

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S8

Perbarui pemanggilan Decide pada backend/internal/leave/domain/leave_request_test.go untuk mencakup parameter baru `substituteID *string` dan `teamNote string`. Tambahkan pengujian kombinasi cabang XOR-OR: (1) hanya pengganti tugas, (2) hanya catatan tim, (3) keduanya terisi, (4) penolakan jika kedua cabang kosong (ErrApprovalBranchRequired), dan (5) penolakan jika pengganti adalah pemohon cuti sendiri (ErrSelfSubstitute). Pastikan juga pemanggilan Decide pada pengujian eksisting lainnya disesuaikan dengan parameter baru tersebut.

**Alasan:** Sesuai keputusan analis untuk C2 dan C4 serta perubahan domain LeaveRequest.Decide, pengujian unit domain harus memverifikasi bahwa aturan OR gateway (LV-021 dan LV-022) terpenuhi: minimal salah satu cabang harus dipilih dan pengganti bukan pemohon.

```go
func TestDecideInclusiveChoices(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	dimasID := dimas.ID
	selfID := rina.ID

	// Hanya pengganti
	app1, err := Decide(req, budi, DecisionApprove, "", &dimasID, "", now)
	if err != nil || app1.SubstituteID == nil || *app1.SubstituteID != dimasID {
		t.Fatalf("substitute only failed: %v", err)
	}

	// Hanya catatan tim
	app2, err := Decide(req, budi, DecisionApprove, "", nil, "Tolong cover proyek A", now)
	if err != nil || app2.TeamNote != "Tolong cover proyek A" {
		t.Fatalf("team note only failed: %v", err)
	}

	// Keduanya dipilih
	app3, err := Decide(req, budi, DecisionApprove, "", &dimasID, "Catatan tim", now)
	if err != nil || *app3.SubstituteID != dimasID || app3.TeamNote != "Catatan tim" {
		t.Fatalf("both failed: %v", err)
	}

	// Kosong keduanya
	if _, err := Decide(req, budi, DecisionApprove, "", nil, "", now); !errors.Is(err, ErrApprovalBranchRequired) {
		t.Fatalf("want ErrApprovalBranchRequired, got %v", err)
	}

	// Pengganti adalah pemohon
	if _, err := Decide(req, budi, DecisionApprove, "", &selfID, "", now); !errors.Is(err, ErrSelfSubstitute) {
		t.Fatalf("want ErrSelfSubstitute, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memvalidasi kelulusan domain.Decide ketika hanya substituteID diisi.
- Pengujian berhasil memvalidasi kelulusan domain.Decide ketika hanya teamNote diisi.
- Pengujian berhasil memvalidasi kelulusan domain.Decide ketika keduanya diisi.
- Pengujian memastikan domain.Decide mengembalikan ErrApprovalBranchRequired ketika kedua cabang kosong.
- Pengujian memastikan domain.Decide mengembalikan ErrSelfSubstitute ketika substituteID sama dengan EmployeeID pemohon.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S14. Perbarui pengujian HTTP handler untuk payload persetujuan baru dan error mapping cabang

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Perbarui pengujian HTTP handler pada backend/internal/leave/adapter/http/handler_test.go: (1) Perbarui payload endpoint approve pada `TestSubmitThenApprove` dan `TestDecidingTwiceIsAConflict` agar menyertakan payload JSON valid seperti `{"substituteId":"e-dimas"}` atau `{"teamNote":"Catatan"}` agar tidak ditolak dengan status 422. (2) Tambahkan skenario pengujian pada `TestErrorsMapToStatusAndCode` atau test case baru `TestReviewEndpoints` untuk memastikan respons HTTP 422 saat payload approve tidak menyertakan pengganti maupun catatan tim (`INVALID_APPROVAL_BRANCH`), serta saat substituteId sama dengan ID pemohon (`SELF_SUBSTITUTE`).

**Alasan:** Karena handler approve sekarang memvalidasi reviewInput (substituteId dan teamNote) dan memetakan domain error ErrApprovalBranchRequired & ErrSelfSubstitute ke HTTP 422, pengujian lama yang mengirimkan `{}` akan gagal jika tidak diperbarui, dan skenario penolakan baru harus diuji.

```go
// Pada TestSubmitThenApprove:
code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"substituteId":"e-dimas","teamNote":"Bantu backup"}`)
if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
	t.Fatalf("approve: %d %v", code, body)
}

// Pada TestDecidingTwiceIsAConflict:
call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"substituteId":"e-dimas"}`)

// Pada TestErrorsMapToStatusAndCode (tambahkan baris):
{"approve without branch", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{}`, http.StatusUnprocessableEntity, "INVALID_APPROVAL_BRANCH"},
{"approve self substitute", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{"substituteId":"e-rina"}`, http.StatusUnprocessableEntity, "SELF_SUBSTITUTE"},
```

**Kriteria penerimaan:**

- TestSubmitThenApprove berhasil lolos dengan payload persetujuan yang berisi substituteId dan teamNote.
- TestDecidingTwiceIsAConflict menggunakan payload persetujuan yang valid sebelum menguji konflik keputusan kedua.
- Pemanggilan endpoint approve dengan payload `{}` mengembalikan status 422 Unprocessable Entity dengan kode INVALID_APPROVAL_BRANCH.
- Pemanggilan endpoint approve dengan substituteId pemohon mengembalikan status 422 dengan kode SELF_SUBSTITUTE.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S15. Perbarui unit test komponen LeaveReviewPanel untuk pengujian cabang persetujuan inklusif dan pemilihan pengganti

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Perbarui file frontend/features/leave/leave-review-panel.test.tsx untuk menyesuaikan komponen `LeaveReviewPanel` yang kini menerima prop `employees: Employee[]`. Perbarui pengujian lama 'approves without a note' menjadi pengujian yang memilih salah satu cabang (misalnya memilih pengganti dari dropdown atau mengisi catatan tim). Tambahkan kasus uji baru: (1) memvalidasi bahwa dropdown pengganti hanya menampilkan karyawan yang memenuhi syarat (tidak menampilkan pemohon cuti), (2) tombol setujui menampilkan pesan error validasi ketika atasan mencoba menyetujui tanpa memilih pengganti dan tanpa mengisi catatan tim, (3) memverifikasi bahwa `approveLeaveRequest` dipanggil dengan payload `{ substituteId, teamNote }` yang sesuai ketika salah satu atau kedua opsi diisi.

**Alasan:** Komponen LeaveReviewPanel telah dimodifikasi agar atasan wajib menunjuk pengganti tugas, menulis catatan tim, atau keduanya saat menyetujui. Pengujian komponen perlu memvalidasi rendering opsi, pembatasan pemohon pada dropdown, validasi form sisi klien, dan pemanggilan API dengan payload yang benar.

```tsx
const sampleEmployees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  { id: "e-budi", name: "Budi", role: "MANAGER" },
];

it("validates that at least substitute or team note is provided on approve", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest");
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={sampleEmployees} onDecided={vi.fn()} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByText("Wajib menunjuk pengganti atau menulis catatan untuk tim.")).toBeInTheDocument();
  expect(approve).not.toHaveBeenCalled();
});

it("approves with substitute and team note and excludes requester from substitute list", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={sampleEmployees} onDecided={onDecided} />);

  const select = screen.getByRole("combobox", { name: /pengganti/i });
  expect(screen.queryByRole("option", { name: "Rina" })).not.toBeInTheDocument();
  expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

  await userEvent.selectOptions(select, "e-dimas");
  await userEvent.type(screen.getByRole("textbox", { name: /catatan tim/i }), "Handle client X");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
    substituteId: "e-dimas",
    teamNote: "Handle client X",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- LeaveReviewPanel dirender dengan prop employees pada seluruh pengujian.
- Dropdown pengganti tugas tidak menampilkan opsi pemohon cuti (Rina).
- Pesan error 'Wajib menunjuk pengganti atau menulis catatan untuk tim.' muncul jika tombol Setujui ditekan tanpa input cabang.
- Fungsi approveLeaveRequest dipanggil dengan payload substituteId dan teamNote yang sesuai saat form diisi dengan benar.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S12)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S13, S14, S15)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Opsi 'Setujui' tidak dihapus dari UI keputusan, melainkan alurnya dialihkan ke langkah berikutnya (XOR-OR stack: penunjukan pengganti atau catatan tim) yang direncanakan pada perubahan terkait (C1, C2, C4).)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' tetap diterima oleh sistem dan tidak ditolak; hanya saja transisi langsung menuju 'Catat cuti disetujui' (LV-003) digantikan oleh percabangan stack baru.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Guard keputusan 'setujui' pada LV-002 tetap valid, namun target transisinya dialihkan ke gateway percabangan baru dan ditangani oleh perencanaan stack C1/C4.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada data rekaman pada branch lama yang perlu dimigrasi karena perubahan ini hanya memindahkan target alur transisi penyetujuan dalam diagram proses, bukan menghapus status atau kolom data yang ada.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian untuk transisi langsung dari tinjau cuti ke persetujuan tanpa langkah antara akan disesuaikan pada perubahan terkait (C1, C4, C5, C6) yang mengimplementasikan alur baru.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.record_chosen`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.sync_chosen`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.choice`: ditangani (S6, S7)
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
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S15)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-022` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S12, S14)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S15)

## Asumsi

- Perubahan C1 hanya berfokus pada percabangan keputusan 'Disetujui' dari LV-002 menuju pintu masuk stack XOR-OR; detail isi form penunjukan pengganti dan catatan tim ditangani oleh perubahan terkait lainnya (C2, C4, C5, C6).
- Karena 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim' dilakukan oleh Atasan yang sama tepat saat menyetujui, input data keduanya dapat digabungkan dalam aksi persetujuan di panel tinjauan atasan.
- Penghapusan branch langsung ke LV-003 digantikan secara penuh oleh branch baru C1 menuju XOR-OR stack, sehingga aksi 'Setujui' pada tingkat bisnis tetap ada.
- Pemilihan cabang inklusif dilakukan oleh atasan bersamaan saat memilih persetujuan cuti pada langkah 'Tinjau permintaan cuti'.
- Karena 'Tunjuk pengganti tugas' berada pada blok inclusive choice yang dilakukan oleh Atasan saat menyetujui, input pengganti tugas dapat digabungkan langsung ke dalam aksi persetujuan (approve) di UI peninjauan permintaan cuti.
- Pengisian catatan tim dapat dilakukan bersamaan dalam panel/aksi persetujuan permohonan cuti oleh atasan.
- Panjang dan format teks catatan untuk tim mengikuti standar field teks/alasan yang ada di sistem.

## Risiko

- Apakah pemohon dan anggota tim lain dapat melihat team_note sebelum permohonan resmi disetujui jika proses penunjukan pengganti dan catatan tim dilakukan secara bertahap?
- Apakah atasan pengganti (substitute) harus aktif bekerja pada rentang tanggal cuti pemohon? Saat ini sistem hanya memeriksa bahwa pengganti terdaftar dan bukan pemohon itu sendiri.
- Jika data nama lengkap karyawan pengganti tidak dikembalikan oleh API leave_requests (hanya substituteId), UI daftar cuti hanya akan menampilkan ID pengganti kecuali tipe API diperluas untuk menyertakan substituteName.
- Pengguna lama mungkin terbiasa langsung menyetujui tanpa memilih opsi tambahan, sehingga validasi baru pada antarmuka pengguna perlu memberikan pesan kesalahan yang jelas.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestDecideInclusiveChoices`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 11 calls · 111463 tokens · 94 s
