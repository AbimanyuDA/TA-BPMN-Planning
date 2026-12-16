# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:39 UTC

## Ringkasan

Rencana perubahan mengimplementasikan percabangan inklusif persetujuan cuti dengan penunjukan pengganti tugas, penulisan catatan untuk tim, atau keduanya sekaligus saat atasan menyetujui permintaan. Rencana ini mencakup migrasi database untuk kolom replacement_id dan team_note, validasi domain serta service layer, pembaruan handler HTTP dan API client, pembaruan antarmuka pada formulir review dan riwayat cuti, serta rangkaian unit test terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible stack task: when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Belum ada langkahnya**: Status the document enters, and the transitions into and out of it (untuk: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.; Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.)
- **Perlu dikonfirmasi**: Apakah ada batas panjang karakter minimum atau maksimum untuk catatan tim?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tunjuk pengganti tugas · `ADD_DECISION` | - | S4, S5, S6 | S7, S8 | S12, S13 |
| Tinjau permintaan cuti · `REMOVE_BRANCH` | - | S4 | - | S13, S14 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11 | S13, S14, S15 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11 | S13, S14, S15 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom replacement_id dan team_note pada tabel leave_requests

**CREATE** `backend/migrations/000003_add_replacement_and_team_note.up.sql` · disimpulkan · 100%

Buat migrasi SQL up 000003_add_replacement_and_team_note.up.sql yang menambahkan kolom replacement_id (TEXT, REFERENCES employees(id)) dan kolom team_note (TEXT NOT NULL DEFAULT '') ke tabel leave_requests, serta membuat indeks leave_requests_replacement_idx.

**Alasan:** Sesuai perubahan C4 dan C5 untuk mendukung penunjukan pengganti tugas dan penulisan catatan tim oleh atasan saat menyetujui pengajuan cuti.

```sql
ALTER TABLE leave_requests
    ADD COLUMN replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';

CREATE INDEX leave_requests_replacement_idx ON leave_requests (replacement_id);
```

**Kriteria penerimaan:**

- Kolom replacement_id dan team_note berhasil ditambahkan ke tabel leave_requests
- Constraint foreign key replacement_id ke employees(id) aktif
- Indeks leave_requests_replacement_idx terbuat tanpa error saat migrasi dijalankan

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:25-25` (exemplar)

#### S2. Rollback penambahan kolom replacement_id dan team_note

**CREATE** `backend/migrations/000003_add_replacement_and_team_note.down.sql` · disimpulkan · 100%

Buat migrasi SQL down 000003_add_replacement_and_team_note.down.sql untuk menghapus indeks leave_requests_replacement_idx serta menghapus kolom replacement_id dan team_note dari tabel leave_requests.

**Alasan:** Menyediakan rollback yang aman dan bersih untuk migrasi 000003 sesuai konvensi migrasi proyek.

```sql
DROP INDEX IF EXISTS leave_requests_replacement_idx;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS replacement_id,
    DROP COLUMN IF EXISTS team_note;
```

**Kriteria penerimaan:**

- Eksekusi down migration menghapus indeks leave_requests_replacement_idx
- Eksekusi down migration menghapus kolom replacement_id dan team_note dari tabel leave_requests

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

### Backend

#### S3. Perbarui SaveDecision dan kueri select pada PostgreSQL Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 100%

Perbarui fungsi SaveDecision pada backend/internal/leave/adapter/postgres/store.go untuk menyimpan req.ReplacementID dan req.TeamNote dalam kueri UPDATE leave_requests dengan guard status 'SUBMITTED'. Perbarui juga konstanta/kueri selectRequest dan helper scan agar kolom replacement_id dan team_note dibaca dan dipetakan ke field domain LeaveRequest.

**Alasan:** Menyimpan data hasil aktivitas tunjuk pengganti tugas (C4) dan tulis catatan tim (C5) saat atasan menyetujui permohonan cuti, serta memastikan data tersebut terbaca kembali saat pengambilan data pengajuan.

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

- SaveDecision memperbarui kolom replacement_id dan team_note saat status cuti SUBMITTED
- SaveDecision mengembalikan domain.ErrConflict jika status bukan SUBMITTED
- Fungsi Request membaca kembali replacement_id dan team_note dengan benar

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui LeaveRequest struct, domain errors, dan logika domain Decide

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan field ReplacementID (*string atau string) dan TeamNote (string) pada struct LeaveRequest. Definisikan domain error baru: ErrApprovalRequiresFollowup ("saat menyetujui, atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya") dan ErrReplacementSelf ("pengganti tidak boleh pemohon cuti"). Pada fungsi Decide, ubah penanganan DecisionApprove: periksa bahwa minimal salah satu dari replacementID (setelah di-trim tidak kosong) atau teamNote (setelah di-trim tidak kosong) terisi, jika tidak kembalikan ErrApprovalRequiresFollowup. Jika replacementID diisi, pastikan replacementID != req.EmployeeID, jika sama kembalikan ErrReplacementSelf. Atur next.ReplacementID = replacementID dan next.TeamNote = teamNote serta next.Status = StatusApproved saat valid.

**Alasan:** Sesuai BPMN dan catatan diagram: saat manajer menyetujui, atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya (C2). Pengganti tidak boleh pemohon sendiri (C4). Catatan tim dicatat pada permintaan (C5). Cabang langsung tanpa pengganti/catatan dihapus (C3).

```go
var (
	ErrApprovalRequiresFollowup = errors.New("approval requires replacement or team note")
	ErrReplacementSelf          = errors.New("replacement cannot be requester")
)

type LeaveRequest struct {
	// existing fields...
	ReplacementID *string
	TeamNote      string
}

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, replacementID *string, teamNote string, now time.Time) (LeaveRequest, error) {
	// validations...
	switch decision {
	case DecisionApprove:
		hasRep := replacementID != nil && strings.TrimSpace(*replacementID) != ""
		teamNote = strings.TrimSpace(teamNote)
		if !hasRep && teamNote == "" {
			return LeaveRequest{}, ErrApprovalRequiresFollowup
		}
		if hasRep && *replacementID == req.EmployeeID {
			return LeaveRequest{}, ErrReplacementSelf
		}
		next.ReplacementID = replacementID
		next.TeamNote = teamNote
		next.Status = StatusApproved
	case DecisionReject:
		// existing reject logic
	}
```

**Kriteria penerimaan:**

- Fungsi Decide menolak DecisionApprove dengan ErrApprovalRequiresFollowup jika replacementID nil/kosong dan teamNote kosong.
- Fungsi Decide menolak DecisionApprove dengan ErrReplacementSelf jika replacementID sama dengan req.EmployeeID.
- Fungsi Decide berhasil dan mengisi ReplacementID serta TeamNote pada status StatusApproved jika minimal satu valid.
- Keputusan penolakan (DecisionReject) tetap memerlukan note dan tidak mewajibkan replacementID atau teamNote.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui Service.Review untuk memvalidasi pengganti dan meneruskan opsi persetujuan

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui tanda tangan method Review pada application.Service (atau struct ReviewInput jika digunakan) untuk menerima replacementID (*string atau string) dan teamNote (string). Jika replacementID diisi, panggil s.Store.Employee(ctx, *replacementID) untuk memastikan karyawan pengganti ada di database; jika tidak ditemukan, teruskan error dari Store. Panggil domain.Decide dengan parameter replacementID dan teamNote baru. Simpan hasilnya dengan s.Store.SaveDecision.

**Alasan:** Sesuai alur C2, C4, dan C5, Service mengorkestrasikan review LV-002 serta validasi referensi data pengganti sebelum memanggil domain logic dan persistensi store.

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

- Review mengembalikan error jika replacementID tidak terdaftar pada Store.
- Review berhasil memanggil Decide dengan replacementID dan teamNote, lalu memanggil SaveDecision.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui HTTP handler review, reviewInput, dan failure mapping

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Perbarui struct reviewInput pada adapter/http untuk menyertakan field ReplacementID *string `json:"replacementId"` dan TeamNote string `json:"teamNote"`. Pada method review(w, r, decision), teruskan in.ReplacementID dan in.TeamNote ke h.Service.Review. Daftarkan mapping error baru pada tabel failures: domain.ErrApprovalRequiresFollowup dipetakan ke 422 Unprocessable Entity dengan code "FOLLOWUP_REQUIRED", dan domain.ErrReplacementSelf dipetakan ke 422 Unprocessable Entity dengan code "INVALID_REPLACEMENT".

**Alasan:** Menerima payload permintaan persetujuan dengan opsi penunjukan pengganti tugas dan catatan tim dari frontend, memvalidasi dan mengembalikan status HTTP yang sesuai bila aturan bisnis dilanggar.

```go
type reviewInput struct {
	Note          string  `json:"note"`
	ReplacementID *string `json:"replacementId"`
	TeamNote      string  `json:"teamNote"`
}

// di failures list:
{domain.ErrApprovalRequiresFollowup, http.StatusUnprocessableEntity, problem{"FOLLOWUP_REQUIRED", "Persetujuan harus menyertakan pengganti tugas atau catatan untuk tim."}},
{domain.ErrReplacementSelf, http.StatusUnprocessableEntity, problem{"INVALID_REPLACEMENT", "Pengganti tugas tidak boleh pemohon cuti sendiri."}},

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

- Request POST ke /leave-requests/{id}/approve dengan body JSON { replacementId, teamNote } diterima dan diteruskan ke use case.
- Error ErrApprovalRequiresFollowup mengembalikan respons 422 dengan problem code FOLLOWUP_REQUIRED.
- Error ErrReplacementSelf mengembalikan respons 422 dengan problem code INVALID_REPLACEMENT.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui LeaveRequest interface dan fungsi API approveLeaveRequest

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4, S5

Perbarui tipe LeaveRequest untuk memuat replacementId?: string | null dan teamNote?: string. Tambahkan interface ApproveLeaveInput { replacementId?: string; teamNote?: string }. Ubah fungsi approveLeaveRequest(actorId: string, id: string, input?: ApproveLeaveInput): Promise<LeaveRequest> agar mengirim payload JSON yang mencakup replacementId dan teamNote ke endpoint POST /leave-requests/{id}/approve.

**Alasan:** Menyediakan client-side helper dan tipe data TypeScript bagi komponen UI untuk memilih pengganti dan/atau menyertakan catatan tim saat menyetujui permintaan cuti.

```tsx
export interface LeaveRequest {
  // existing fields...
  replacementId?: string | null;
  teamNote?: string;
}

export interface ApproveLeaveInput {
  replacementId?: string;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch with replacement or team note */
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

- approveLeaveRequest mengirimkan JSON body dengan replacementId dan teamNote jika diberikan.
- Tipe LeaveRequest di frontend menyertakan replacementId dan teamNote.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Perbarui form review atasan untuk memilih pengganti tugas dan/atau menulis catatan tim saat menyetujui

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Modifikasi komponen LeaveReviewPanel dan ReviewItem untuk menerima properti `employees: Employee[]` (atau membaca daftar karyawan yang valid untuk ditunjuk). Pada `ReviewItem`, tambahkan state untuk `replacementId` dan `teamNote`. Ketika atasan menekan 'Setujui', validasi di sisi client bahwa minimal salah satu dari `replacementId` (bukan string kosong) atau `teamNote` (setelah di-trim tidak kosong) terisi; jika keduanya kosong, tampilkan pesan error 'Saat menyetujui, tunjuk pengganti, tulis catatan untuk tim, atau keduanya.'. Pastikan opsi pilihan pengganti menyaring karyawan pemohon (`request.employeeId`) agar pemohon tidak dapat dipilih. Panggil `approveLeaveRequest(actorId, request.id, { replacementId: replacementId || undefined, teamNote: teamNote.trim() || undefined })` saat validasi lolos.

**Alasan:** Sesuai perubahan C2, C4, dan C5 pada BPMN, saat menyetujui permohonan cuti, atasan harus menunjuk pengganti tugas, menulis catatan untuk tim, atau keduanya (minimal satu). Catatan diagram menegaskan bahwa pengganti adalah karyawan lain, bukan pemohon.

```tsx
interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onDecided: (req: LeaveRequest) => void;
}

function ReviewItem({ actorId, request, employees, onDecided }: ReviewItemProps) {
  const [note, setNote] = useState("");
  const [replacementId, setReplacementId] = useState("");
  const [teamNote, setTeamNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const validReplacements = employees.filter((e) => e.id !== request.employeeId);

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "approve" && !replacementId && teamNote.trim() === "") {
      setError("Saat menyetujui, tunjuk pengganti, tulis catatan untuk tim, atau keduanya.");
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
  // JSX dropdown replacementId dan textarea teamNote...
```

**Kriteria penerimaan:**

- Tombol Setujui memvalidasi bahwa minimal salah satu dari pengganti atau catatan tim diisi.
- Dropdown pengganti tugas tidak menampilkan karyawan yang mengajukan cuti.
- Fungsi approveLeaveRequest dipanggil dengan parameter replacementId dan teamNote yang sesuai saat disetujui.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S9. Teruskan daftar karyawan ke LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui pemanggilan komponen `LeaveReviewPanel` di dalam `LeaveWorkspace` agar meneruskan prop `employees={employees}` yang sudah dimuat oleh workspace dari `listEmployees()`.

**Alasan:** Komponen `LeaveReviewPanel` dan `ReviewItem` membutuhkan daftar karyawan untuk mengisi dropdown pilihan penunjukan pengganti tugas (C4) dan menyaring pemohon cuti.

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

- LeaveReviewPanel menerima daftar karyawan dari state LeaveWorkspace tanpa error kompilasi TypeScript.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)

#### S10. Tampilkan kolom atau detail Pengganti dan Catatan Tim pada tabel riwayat cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Modifikasi tabel pada komponen `LeaveList` untuk menampilkan informasi pengganti tugas (kolom 'Pengganti') dan catatan untuk tim (kolom 'Catatan Tim'). Ambil nama pengganti dari field `replacementId` / data karyawan terkait atau tampilkan nilai yang ada di request, serta tampilkan teks `r.teamNote` jika terisi atau tanda strip '—' jika kosong.

**Alasan:** Sesuai user task 'Lihat keputusan cuti' dan checklist ui.status_label untuk C4 dan C5, riwayat daftar permohonan cuti harus menampilkan data pengganti dan catatan untuk tim yang telah ditetapkan atasan.

```tsx
                <thead>
                  <tr>
                    {showEmployee && <th scope="col">Karyawan</th>}
                    <th scope="col">Tanggal</th>
                    <th scope="col">Hari</th>
                    <th scope="col">Status</th>
                    <th scope="col">Pengganti</th>
                    <th scope="col">Catatan Tim</th>
                    <th scope="col">Catatan Review</th>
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
                      <td>{r.replacementId || "—"}</td>
                      <td className="leave-muted">{r.teamNote || "—"}</td>
                      <td className="leave-muted">{r.reviewNote || "—"}</td>
                    </tr>
                  ))}
                </tbody>
```

**Kriteria penerimaan:**

- Tabel daftar permohonan cuti memuat kolom Pengganti dan Catatan Tim.
- Jika permohonan cuti disetujui dengan pengganti atau catatan tim, data tersebut ditampilkan pada baris terkait.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Tambahkan aturan CSS untuk field penunjukan pengganti tugas dan catatan tim pada panel review

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10

Tambahkan selector kelas CSS di `frontend/features/leave/leave.css` untuk tata letak input review (`.leave-review__approval-fields`, `.leave-review__field`, `.leave-review__select`, `.leave-review__team-note`). Terapkan margin, gap, dan styling font/border yang konsisten dengan tema desain.

**Alasan:** Memenuhi checklist style.screen untuk C4 dan C5 agar elemen input dropdown pengganti dan textarea catatan tim tersusun rapi di dalam card peninjauan cuti atasan.

```css
.leave-review__approval-fields {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed var(--color-line);
}

.leave-review__field label {
  display: block;
  font-size: 0.8125rem;
  font-weight: 500;
  margin-bottom: 4px;
  color: var(--color-ink-muted);
}

.leave-review__select,
.leave-review__team-note {
  width: 100%;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: 8px 12px;
  background: var(--color-surface);
  color: var(--color-ink);
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Styling input penunjukan pengganti tugas dan catatan tim terpasang rapi dan selaras dengan design tokens di globals.css.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Tambah unit test untuk pengujian cabang inklusif persetujuan cuti pada domain Decide

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui berkas pengujian domain untuk memverifikasi logika baru pada fungsi Decide. Tambahkan kasus uji untuk setiap cabang persetujuan: hanya menunjuk pengganti (replacementID valid), hanya mengisi catatan tim (teamNote valid), dan mengisi keduanya. Tambahkan juga kasus uji untuk kondisi batas (edge cases): penolakan dengan ErrApprovalRequiresFollowup ketika keduanya kosong/whitespace, serta penolakan dengan ErrReplacementSelf ketika replacementID sama dengan EmployeeID pemohon.

**Alasan:** Sesuai keputusan analis pada C2 [test.branches], pengujian unit harus mencakup setiap kemungkinan cabang inklusif persetujuan serta batasan jika keduanya tidak dipilih, sesuai aturan diagram baru.

```go
func TestDecideApprovalBranches(t *testing.T) {
	req := LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: StatusSubmitted}
	rep := "e-dimas"
	self := "e-rina"

	cases := []struct {
		name        string
		replacement *string
		teamNote    string
		wantErr     error
	}{
		{"only replacement", &rep, "", nil},
		{"only team note", nil, "Catatan koordinasi tim", nil},
		{"both replacement and note", &rep, "Catatan tim", nil},
		{"neither provided", nil, "   ", ErrApprovalRequiresFollowup},
		{"replacement is requester", &self, "Catatan tim", ErrReplacementSelf},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			got, err := Decide(req, budi, DecisionApprove, "", c.replacement, c.teamNote, now)
			if !errors.Is(err, c.wantErr) {
				t.Fatalf("want err %v, got %v", c.wantErr, err)
			}
			if c.wantErr == nil && got.Status != StatusApproved {
				t.Fatalf("want status %s, got %s", StatusApproved, got.Status)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil (pass) saat Decide dipanggil dengan hanya pengganti (bukan pemohon).
- Pengujian berhasil (pass) saat Decide dipanggil dengan hanya catatan tim.
- Pengujian berhasil (pass) saat Decide dipanggil dengan pengganti dan catatan tim sekaligus.
- Decide mengembalikan ErrApprovalRequiresFollowup saat pengganti nil/kosong dan catatan tim kosong.
- Decide mengembalikan ErrReplacementSelf saat pengganti adalah pemohon itu sendiri.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S13. Perbarui unit test LeaveReviewPanel untuk validasi pilihan pengganti dan pengisian catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Perbarui berkas pengujian komponen `leave-review-panel.test.tsx`: hapus test kasus 'approves without a note' lama yang menyetujui tanpa input pengganti/catatan. Tambahkan mock data daftar karyawan (`employees`). Tambahkan pengujian interaksi UI baru: (1) validasi error client saat tombol 'Setujui' diklik tanpa memilih pengganti dan tanpa catatan tim; (2) pemilihan pengganti tugas dari dropdown dan verifikasi bahwa nama pemohon tidak muncul dalam daftar opsi; (3) pengisian catatan tim; (4) pemanggilan `approveLeaveRequest` dengan payload `{ replacementId, teamNote }` yang sesuai saat tombol 'Setujui' ditekan.

**Alasan:** Sesuai keputusan analis C2, C3, C4, C5 [test.branches, test.ui], pengujian lama yang menyetujui tanpa pengganti/catatan harus diubah, dan pengujian komponen baru harus memastikan form review memvalidasi serta mengirim replacementId dan teamNote ke API.

```tsx
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  { id: "e-budi", name: "Budi", role: "MANAGER" },
];

it("validates that replacement or team note must be filled before approving", async () => {
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={vi.fn()} />);
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Saat menyetujui, tunjuk pengganti, tulis catatan untuk tim, atau keduanya.");
});

it("approves with replacement and team note excluding the requester", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={onDecided} />);

  expect(screen.queryByRole("option", { name: "Rina" })).not.toBeInTheDocument();
  await userEvent.selectOptions(screen.getByLabelText(/pengganti/i), "e-dimas");
  await userEvent.type(screen.getByLabelText(/catatan tim/i), "Handle tiket support");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", { replacementId: "e-dimas", teamNote: "Handle tiket support" });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Test lama yang memanggil approveLeaveRequest tanpa parameter catatan/pengganti telah diganti.
- Komponen menampilkan pesan validasi jika pengguna mengklik 'Setujui' saat replacement dan teamNote kosong.
- Dropdown pengganti tugas tidak menyertakan pemohon cuti (Rina).
- Pemanggilan approveLeaveRequest menyertakan parameter replacementId dan teamNote yang diisi pada form.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S14. Perbarui pengujian Review pada application service untuk mendukung opsi pengganti dan catatan tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Perbarui fungsi `TestReviewRecordsTheBranchTask` dan tambahkan kasus uji baru pada `service_test.go`. Ubah pemanggilan `svc.Review` yang lama agar menggunakan tanda tangan baru dengan parameter `replacementID` dan `teamNote`. Buat kasus uji persetujuan dengan penunjukan pengganti tugas (memastikan pengganti divalidasi keberadaannya di Store), persetujuan dengan catatan tim, serta verifikasi bahwa pemohon yang ditunjuk sebagai pengganti menghasilkan error ErrReplacementSelf.

**Alasan:** C3 menghapus cabang persetujuan langsung tanpa tindak lanjut (tanpa note/pengganti). C4 dan C5 menambahkan penunjukan pengganti dan catatan tim pada service Review, sehingga pemanggilan dan ekspektasi test harus disesuaikan.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	rep := "e-dimas"
	for _, c := range []struct {
		decision    domain.Decision
		note        string
		replacement *string
		teamNote    string
		status      domain.Status
		trace       string
	}{
		{domain.DecisionApprove, "", &rep, "Tolong backup tugas harian", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, "Tim sedang kurang orang", nil, "", domain.StatusRejected, domain.TraceReject},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)

		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note, c.replacement, c.teamNote)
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

- TestReviewRecordsTheBranchTask tidak lagi memanggil svc.Review tanpa argumen replacementID dan teamNote.
- Pengujian persetujuan dengan replacementID valid menyimpan status StatusApproved dan event trace TraceApprove.
- Pengujian persetujuan dengan teamNote menyimpan nilai teamNote dengan benar.
- Pengujian persetujuan dengan replacementID sama dengan pemohon mengembalikan error ErrReplacementSelf.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S15. Perbarui pengujian HTTP handler untuk endpoint approve dengan payload pengganti dan catatan tim

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Perbarui pemanggilan `POST .../approve` pada `TestSubmitThenApprove` dan `TestDecidingTwiceIsAConflict` agar mengirimkan payload JSON yang valid (misalnya `{"replacementId":"e-dimas"}`). Tambahkan kasus uji pada `TestErrorsMapToStatusAndCode` untuk memverifikasi pemetaan domain error baru ke HTTP response: payload tanpa pengganti & catatan tim menghasilkan status 422 dan code 'FOLLOWUP_REQUIRED', serta pengganti diri sendiri menghasilkan status 422 dan code 'INVALID_REPLACEMENT'.

**Alasan:** Sesuai keputusan analis untuk C4 dan C5 pada layer HTTP handler, handler test harus menguji validasi payload endpoint approve serta pemetaan error baru.

```go
func TestApproveBranchValidations(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, created := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := created["data"].(map[string]any)["id"].(string)

	// Missing both replacement and teamNote
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "FOLLOWUP_REQUIRED" {
		t.Fatalf("want FOLLOWUP_REQUIRED, got %d %v", code, body)
	}

	// Replacement cannot be requester
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"replacementId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "INVALID_REPLACEMENT" {
		t.Fatalf("want INVALID_REPLACEMENT, got %d %v", code, body)
	}

	// Valid with replacement and teamNote
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"replacementId":"e-dimas","teamNote":"Handover task"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("want 200 APPROVED, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Pengujian POST /approve tanpa replacementId atau teamNote mengembalikan 422 dengan code FOLLOWUP_REQUIRED.
- Pengujian POST /approve dengan replacementId pemohon sendiri mengembalikan 422 dengan code INVALID_REPLACEMENT.
- Pengujian POST /approve dengan data valid (pengganti Dimas dan teamNote) mengembalikan 200 OK dengan status APPROVED.
- TestDecidingTwiceIsAConflict dan TestSubmitThenApprove diperbarui payload-nya agar pengujian tetap lulus.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: tidak berlaku (Perubahan C1 hanya menambahkan cabang luaran XOR 'Disetujui' dari LV-002 yang mengarah ke gateway perantara, di mana guard status pengajuan SUBMITTED dan aturan reviewer bukan pemohon sudah ada di backend.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: tidak berlaku (Opsi tombol dan alur keputusan 'Setujui' sudah tersedia di antarmuka LV-002 (LeaveReviewPanel) sehingga tidak memerlukan penambahan opsi baru untuk C1.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' (DecisionApprove / 'approve') telah didukung oleh endpoint API review/approve yang sudah ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: tidak berlaku (Logika evaluasi keputusan 'setujui' sudah ada di domain.Decide; penanganan tugas turunan setelah persetujuan (LV-021 dan LV-022) ditangani secara terpisah pada perubahan C2, C4, dan C5.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang keputusan setujui pada LV-002 sudah dicakup dalam unit test dan handler test yang ada.)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S12, S13)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Pilihan 'Disetujui' itu sendiri tidak dihapus dari keputusan atasan di UI, melainkan diarahkan ke langkah intermediate/percabangan baru (C1, C2) oleh analis perubahan terkait, bukan dihilangkan sama sekali.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' tetap valid dalam proses dan tidak ditolak, hanya saja target alur langsungnya ke 'Catat cuti disetujui' yang digantikan.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: ditangani (S4)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada data riwayat yang perlu dimigrasikan atau dihapus karena penghapusan cabang transisi proses ini tidak mengubah struktur tabel atau skema basis data.)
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
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S13)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-022` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S13, S14, S15)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S13)

## Asumsi

- Perubahan cabang C1 mewakili perutean diagram dari keputusan 'Disetujui' menuju gateway split inklusif/tugas berikutnya tanpa mengubah kontrak nilai keputusan keputusan == 'setujui' yang sudah ada di sistem.
- Pilihan cabang inklusif ditentukan langsung oleh atasan saat mengambil tindakan persetujuan di UI tinjau cuti.
- Perubahan cabang masuk dan aktivitas lanjutan berikutnya (C1, C2, C4, C5) ditangani secara terpisah sesuai konteks.
- Daftar karyawan yang dapat dipilih sebagai pengganti diambil dari endpoint data employees yang sudah tersedia di sistem.
- Langkah 'Tunjuk pengganti tugas' dilakukan langsung oleh atasan pada saat formulir persetujuan permohonan cuti (LV-002 / approve) dikirimkan.
- Pengisian catatan tim dan/atau penunjukan pengganti dilakukan bersamaan dalam satu form dialog/panel persetujuan oleh atasan sebelum keputusan disimpan.

## Risiko

- Jika penunjukan pengganti tugas (replacement_id) dan catatan tim (team_note) terjadi dalam langkah/antarmuka terpisah secara inkremental sebelum status final APPROVED ditetapkan, perlu dipastikan apakah status perantara (intermediate status) diperlukan pada basis data, atau keduanya disimpan bersamaan dalam payload keputusan akhir atasan.
- Apakah penolakan cuti (reject) di masa depan diperbolehkan memiliki catatan tim, atau tetap hanya memiliki catatan untuk pemohon (review_note)? Saat ini catatan tim hanya diperbolehkan/diwajibkan untuk alur persetujuan.
- Apakah ada status transisi khusus (misalnya IN_PROGRESS atau ASSIGNING) sebelum Catat Cuti Disetujui jika Atasan menunjuk pengganti dan menulis catatan tim secara bertahap, atau seluruh aksi persetujuan terjadi dalam satu form peninjauan yang sama?
- Jika data karyawan yang dikirim ke dropdown pengganti hanya berupa ID, tampilan nama pengganti pada tabel riwayat cuti membutuhkan mapping nama atau enrichment dari backend agar lebih mudah dibaca oleh pengguna.
- Apakah atasan boleh memilih dirinya sendiri sebagai pengganti tugas jika tidak ada karyawan tim lain yang tersedia? Perlu konfirmasi bisnis/BPMN, saat ini implementasi hanya melarang pemohon memilih dirinya sendiri (replacement != requester).
- Diagram BPMN memodelkan 'Tunjuk pengganti tugas' dan 'Tulis catatan untuk tim' sebagai user task terpisah setelah exclusive choice 'Disetujui', namun flow menggabungkannya dalam satu aksi review persetujuan atasan. Pastikan status dokumen tetap beralih langsung dari SUBMITTED ke APPROVED tanpa status perantara baru.
- Jika data karyawan yang ditunjuk sebagai pengganti dihapus atau dinonaktifkan di masa mendatang, referensi foreign key atau tampilan nama pengganti pada riwayat cuti perlu diperlakukan dengan aman (null-safe).

## Temuan reviewer lain

- **medium** (S4, S5): Checklist untuk status dan transisi aktivitas baru (LV-021 'Tunjuk pengganti tugas' dan LV-022 'Tulis catatan untuk tim') dilewati karena alur menyatukan aksi-aksi tersebut langsung ke dalam payload keputusan persetujuan ('Catat cuti disetujui' / StatusApproved). Pastikan status dokumen tetap konsisten dan tidak memerlukan status antara pada mesin status.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::reviewInput`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestDecideFollowsApprovalBranches`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 115205 tokens · 119 s
