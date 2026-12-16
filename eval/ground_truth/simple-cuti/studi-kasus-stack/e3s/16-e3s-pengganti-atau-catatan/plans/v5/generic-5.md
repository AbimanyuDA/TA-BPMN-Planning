# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:43 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan percabangan inklusif setelah persetujuan cuti di mana atasan dapat memilih pengganti tugas, menulis catatan tim, atau keduanya sekaligus. Perubahan mencakup penambahan migrasi skema database untuk kolom `replacement_employee_id` dan `team_note`, pembaruan aturan domain dan usecase service, perluasan payload API approval, penyesuaian UI panel peninjauan atasan serta daftar cuti, beserta cakupan pengujian unit terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible stack task: when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah ada batas panjang karakter minimum atau maksimum untuk catatan tim yang ditulis oleh atasan?
- **Perlu dikonfirmasi**: Apakah catatan tim ini dapat dilihat oleh seluruh anggota tim atau hanya karyawan yang mengajukan cuti dan atasan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tunjuk pengganti tugas · `ADD_DECISION` | - | S6, S7, S8 | S10 | S14 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S6, S7, S8 | S9, S10, S11, S12, S13 | S15, S16, S17 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S4, S5 | S3, S6, S7, S8 | S9, S10, S12, S13 | S15, S16, S17 |

## Langkah per lapisan

### Database

#### S1. Tambahkan kolom replacement_employee_id pada tabel leave_requests

**CREATE** `backend/migrations/000003_add_replacement_employee.up.sql` · disimpulkan · 100%

Buat migrasi SQL up baru 000003_add_replacement_employee.up.sql untuk menambahkan kolom replacement_employee_id bertipe TEXT dengan referensi foreign key ke tabel employees(id) pada tabel leave_requests. Kolom bersifat opsional (nullable) karena hanya terisi ketika permintaan disetujui dengan penunjukan pengganti tugas.

**Alasan:** Sesuai perubahan C4 (LV-021 'Tunjuk pengganti tugas'), atasan dapat menunjuk karyawan lain sebagai pengganti tugas saat menyetujui cuti sehingga ID karyawan pengganti perlu disimpan dan terikat ke tabel employees.

```sql
ALTER TABLE leave_requests
    ADD COLUMN replacement_employee_id TEXT REFERENCES employees (id);
```

**Kriteria penerimaan:**

- Migrasi 000003_add_replacement_employee.up.sql berjalan tanpa error pada PostgreSQL
- Kolom replacement_employee_id ada di tabel leave_requests bertipe TEXT dengan constraint foreign key ke employees(id)
- Nilai NULL diperbolehkan pada kolom replacement_employee_id

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Hapus kolom replacement_employee_id pada rollback

**CREATE** `backend/migrations/000003_add_replacement_employee.down.sql` · disimpulkan · 100%

Buat migrasi SQL down 000003_add_replacement_employee.down.sql untuk menghapus kolom replacement_employee_id dari tabel leave_requests jika migrasi di-rollback.

**Alasan:** Menjaga konsistensi rollback migrasi skema basis data PostgreSQL mengikuti konvensi migration tool repositori.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS replacement_employee_id;
```

**Kriteria penerimaan:**

- Migrasi 000003_add_replacement_employee.down.sql berhasil mengeksekusi DROP COLUMN tanpa error

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

#### S4. Tambahkan kolom team_note pada tabel leave_requests

**CREATE** `backend/migrations/000004_team_notes.up.sql` · disimpulkan · 100%

Buat migrasi SQL up baru 000004_team_notes.up.sql untuk menambahkan kolom team_note bertipe TEXT NOT NULL DEFAULT '' pada tabel leave_requests guna menyimpan catatan untuk tim saat cuti disetujui.

**Alasan:** Sesuai perubahan C5 (LV-022 'Tulis catatan untuk tim'), atasan dapat menulis catatan koordinasi bagi tim saat menyetujui cuti sehingga teks catatan perlu disimpan di tabel leave_requests.

```sql
ALTER TABLE leave_requests
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';
```

**Kriteria penerimaan:**

- Migrasi 000004_team_notes.up.sql berjalan lancar pada database PostgreSQL
- Kolom team_note bertipe TEXT NOT NULL DEFAULT '' tersedia pada tabel leave_requests

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S5. Hapus kolom team_note pada rollback

**CREATE** `backend/migrations/000004_team_notes.down.sql` · disimpulkan · 100%

Buat migrasi SQL down 000004_team_notes.down.sql untuk menghapus kolom team_note dari tabel leave_requests ketika migrasi di-rollback.

**Alasan:** Menjaga idempotensi dan kemampuan rollback migrasi skema basis data.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS team_note;
```

**Kriteria penerimaan:**

- Migrasi 000004_team_notes.down.sql menghapus kolom team_note tanpa error

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

### Backend

#### S3. Perbarui SaveDecision dan kueri pembacaan untuk replacement_employee_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 100%

Modifikasi kueri UPDATE pada method SaveDecision untuk memperbarui replacement_employee_id = $5 dan team_note = $6 bersamaan dengan decided_at = $7 serta guard WHERE status = 'SUBMITTED'. Perbarui juga query string selectRequest dan method scan di store.go agar menyertakan replacement_employee_id dan team_note saat membaca baris permintaan dari database.

**Alasan:** Menghubungkan domain LeaveRequest dengan database PostgreSQL agar data penunjukan pengganti tugas (C4) dan catatan tim (C5) tersimpan secara permanen dan terbaca kembali oleh Request serta List.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, replacement_employee_id = $5, team_note = $6, decided_at = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.ReplacementEmployeeID, req.TeamNote, req.DecidedAt)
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

- Method SaveDecision berhasil memperbarui kolom replacement_employee_id dan team_note di PostgreSQL
- Guard status = 'SUBMITTED' tetap mencegah pembaruan ganda (mengembalikan ErrConflict jika baris tidak terpengaruh)
- Kueri Request dan List memetakan replacement_employee_id dan team_note ke struct domain.LeaveRequest dengan benar

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S6. Perbarui model LeaveRequest, konstanta error, dan aturan Decide untuk pengganti serta catatan tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4, S5

Tambahkan field ReplacementEmployeeID (*string) dan TeamNote (string) ke struct LeaveRequest. Deklarasikan error baru ErrApprovalOptionRequired, ErrInvalidReplacement, dan ErrTeamNoteRequired. Modifikasi fungsi Decide agar menerima parameter replacementEmployeeID *string dan teamNote string. Pada saat persetujuan (DecisionApprove), terapkan validasi: 1) minimal salah satu dari pengganti tugas atau catatan tim harus ada (tidak boleh keduanya kosong/nil); 2) jika ada pengganti, ID pengganti tidak boleh sama dengan ID pemohon (ErrInvalidReplacement); 3) set nilai ReplacementEmployeeID dan TeamNote pada struct hasil keputusan.

**Alasan:** Sesuai aturan gateway inklusif C2 dan user task C4/C5, saat menyetujui permintaan cuti, atasan harus menunjuk pengganti tugas, menulis catatan untuk tim, atau keduanya, serta pengganti tugas tidak boleh pemohon itu sendiri.

```go
var (
	ErrApprovalOptionRequired = errors.New("setidaknya tentukan pengganti tugas atau catatan tim")
	ErrInvalidReplacement     = errors.New("pengganti tidak boleh diri sendiri")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, replacementID *string, teamNote string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == reviewer.ID { return LeaveRequest{}, ErrSelfReview }
	if req.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	note = strings.TrimSpace(note)
	teamNote = strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		hasReplacement := replacementID != nil && strings.TrimSpace(*replacementID) != ""
		hasTeamNote := teamNote != ""
		if !hasReplacement && !hasTeamNote {
			return LeaveRequest{}, ErrApprovalOptionRequired
		}
		if hasReplacement && *replacementID == req.EmployeeID {
			return LeaveRequest{}, ErrInvalidReplacement
		}
		next.Status = StatusApproved
		if hasReplacement { clean := strings.TrimSpace(*replacementID); next.ReplacementEmployeeID = &clean }
		next.TeamNote = teamNote
	case DecisionReject:
		if note == "" { return LeaveRequest{}, ErrNoteRequired }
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

- Persetujuan tanpa replacementEmployeeID dan tanpa teamNote mengembalikan ErrApprovalOptionRequired.
- Persetujuan dengan replacementEmployeeID yang sama dengan employee_id pemohon mengembalikan ErrInvalidReplacement.
- Persetujuan dengan pengganti valid atau catatan tim valid berhasil mengubah status ke StatusApproved dan mengisi field terkait.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S7. Perbarui method Service.Review untuk memvalidasi keberadaan pengganti dan meneruskan opsi persetujuan

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4, S5

Perbarui method Review pada Service agar menerima parameter tambahan replacementEmployeeID *string dan teamNote string. Jika replacementEmployeeID diberikan, lakukan pengecekan ke Store.Employee untuk memastikan karyawan pengganti benar-benar terdaftar di database (jika tidak ditemukan, kembalikan domain.ErrNotFound / error yang sesuai). Teruskan parameter ke domain.Decide, lalu simpan melalui s.Store.SaveDecision.

**Alasan:** Service bertanggung jawab mengorkestrasikan pemanggilan store untuk memverifikasi karyawan pengganti dan memanggil aturan domain yang telah diperbarui.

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
	if replacementID != nil && strings.TrimSpace(*replacementID) != "" {
		if _, err := s.Store.Employee(ctx, strings.TrimSpace(*replacementID)); err != nil {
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

- Jika replacementID diisi tetapi tidak ada dalam store, Review mengembalikan error pencarian employee.
- Opsi replacementID dan teamNote diteruskan ke domain.Decide dan Store.SaveDecision dengan benar.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S8. Perbarui reviewInput, mapping error HTTP, dan pemanggilan Service.Review pada handler HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Perluas struct reviewInput agar memiliki field opsional ReplacementEmployeeID *string (`json:"replacementEmployeeId"`) dan TeamNote string (`json:"teamNote"`). Perbarui tabel pemetaan error failures pada handler.go untuk memetakan domain.ErrApprovalOptionRequired dan domain.ErrInvalidReplacement ke HTTP 422 Unprocessable Entity dengan problem code masing-masing 'APPROVAL_OPTION_REQUIRED' dan 'INVALID_REPLACEMENT'. Perbarui method review untuk meneruskan in.ReplacementEmployeeID dan in.TeamNote ke h.Service.Review.

**Alasan:** Mengekspos input persetujuan tugas pengganti dan catatan tim melalui API HTTP serta memetakan pesan error bisnis ke format JSON problem standar.

```go
type reviewInput struct {
	Note                  string  `json:"note"`
	ReplacementEmployeeID *string `json:"replacementEmployeeId"`
	TeamNote              string  `json:"teamNote"`
}

// Pada slice failures tambahkan:
// {domain.ErrApprovalOptionRequired, http.StatusUnprocessableEntity, problem{"APPROVAL_OPTION_REQUIRED", "Pilih setidaknya pengganti tugas atau catatan tim."}},
// {domain.ErrInvalidReplacement, http.StatusUnprocessableEntity, problem{"INVALID_REPLACEMENT", "Pengganti tugas tidak boleh pemohon cuti."}},

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note, in.ReplacementEmployeeID, in.TeamNote)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Request POST ke /leave-requests/{id}/approve dengan JSON payload yang memuat replacementEmployeeId dan teamNote berhasil diproses.
- Error domain.ErrApprovalOptionRequired menghasilkan HTTP 422 dengan code APPROVAL_OPTION_REQUIRED.
- Error domain.ErrInvalidReplacement menghasilkan HTTP 422 dengan code INVALID_REPLACEMENT.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S9. Perbarui tipe LeaveRequest dan fungsi approveLeaveRequest pada API client frontend

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui interface LeaveRequest dengan menambahkan properti opsional `replacementEmployeeId?: string | null` dan `teamNote?: string`. Buat interface `ApproveLeaveInput` yang berisi `{ replacementEmployeeId?: string; teamNote?: string; note?: string }`. Ubah signature `approveLeaveRequest(actorId: string, id: string, input?: ApproveLeaveInput)` agar mengirimkan body JSON saat melakukan POST ke `/leave-requests/${id}/approve`.

**Alasan:** Memungkinkan komponen frontend seperti LeaveReviewPanel untuk mengirimkan pilihan penunjukan pengganti tugas dan catatan tim ke backend.

```ts
export interface ApproveLeaveInput {
  replacementEmployeeId?: string;
  teamNote?: string;
  note?: string;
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

- approveLeaveRequest mengirim method POST ke `/leave-requests/${id}/approve` dengan body JSON berisi replacementEmployeeId dan teamNote jika diberikan.
- Interface LeaveRequest mengenali field replacementEmployeeId dan teamNote dari response API.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S10. Perbarui form peninjauan cuti atasan dengan pilihan pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Perbarui komponen ReviewItem dan antarmuka LeaveReviewPanelProps di leave-review-panel.tsx untuk menerima prop employees: Employee[]. Tambahkan state pada ReviewItem untuk pemilihan pengganti (replacementEmployeeId) dan catatan tim (teamNote). Saat atasan memilih tombol 'Setujui', validasi bahwa setidaknya salah satu opsi diisi (pengganti dipilih atau catatan tim tidak kosong) serta pengganti bukan pemohon sendiri (request.employeeId). Tampilkan pesan validasi lokal jika ketentuan tersebut belum terpenuhi sebelum memanggil approveLeaveRequest(actorId, request.id, { replacementEmployeeId, teamNote, note }). Filter daftar pilihan pengganti agar mengecualikan pemohon cuti.

**Alasan:** Sesuai keputusan BPMN pada gateway GW-LV-PILIH-SPLIT (C2, C4, C5) dan catatan analis, saat menyetujui permohonan cuti, atasan harus menunjuk pengganti tugas, menulis catatan tim, atau keduanya (paling tidak salah satu). Form harus membatasi pilihan pengganti tugas agar bukan pemohon cuti dan meneruskan payload keputusan ke API client.

```tsx
interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onDecided: (req: LeaveRequest) => void;
}

// di dalam ReviewItem:
const [replacementId, setReplacementId] = useState("");
const [teamNote, setTeamNote] = useState("");

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (decision === "approve" && !replacementId && !teamNote.trim()) {
    setError("Pilih pengganti tugas, isi catatan tim, atau keduanya.");
    return;
  }
  setBusy(true);
  try {
    const decided =
      decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, {
            replacementEmployeeId: replacementId || undefined,
            teamNote: teamNote.trim() || undefined,
            note: note.trim() || undefined,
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

- Tombol 'Setujui' menampilkan pesan error validasi jika kedua opsi (pengganti dan catatan tim) kosong saat hendak disetujui.
- Dropdown karyawan pengganti tidak menyertakan pemohon cuti.
- Saat disetujui dengan input yang valid, approveLeaveRequest dipanggil dengan replacementEmployeeId dan/atau teamNote yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S11. Teruskan data daftar karyawan ke komponen LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S8, S9

Perbarui pemanggilan LeaveReviewPanel di dalam komponen LeaveWorkspace pada leave-workspace.tsx agar meneruskan prop employees={employees} yang telah dimuat dari listEmployees(). Hal ini diperlukan agar LeaveReviewPanel memiliki daftar karyawan yang dapat dipilih sebagai pengganti tugas.

**Alasan:** LeaveReviewPanel memerlukan daftar seluruh karyawan untuk mengisi pilihan pengganti tugas, mengecualikan pemohon cuti, dan memastikan integritas data penunjukan pengganti tugas.

```tsx
// Di dalam leave-workspace.tsx saat me-render LeaveReviewPanel:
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

- LeaveReviewPanel menerima prop employees yang berisi daftar karyawan terdaftar.
- Daftar karyawan tidak kosong ketika backend berhasil memuat listEmployees.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Tampilkan informasi karyawan pengganti dan catatan tim pada tabel daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S8, S9

Perbarui tabel LeaveList pada leave-list.tsx untuk menambahkan kolom atau penanda info 'Pengganti' dan 'Catatan Tim'. Pada baris permintaan yang berstatus disetujui (APPROVED), tampilkan nama pengganti tugas jika replacementEmployeeId terisi, serta tampilkan catatan tim (teamNote) jika ada.

**Alasan:** Sesuai aktivitas baru C4 & C5 serta note task 'Lihat keputusan cuti', pemohon dan anggota tim perlu melihat hasil keputusan termasuk siapa yang ditunjuk sebagai pengganti tugas dan catatan untuk tim yang diberikan atasan.

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Status</th>
    <th scope="col">Pengganti &amp; Tim</th>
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
      <td className="leave-muted">
        {r.replacementEmployeeId ? `Pengganti: ${r.replacementEmployeeId}` : ""}
        {r.teamNote ? `${r.replacementEmployeeId ? " | " : ""}Tim: ${r.teamNote}` : (!r.replacementEmployeeId ? "—" : "")}
      </td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Kolom pengganti dan catatan tim muncul di tabel LeaveList.
- Menampilkan pengganti tugas dan catatan tim apabila data tersedia pada LeaveRequest.
- Menampilkan tanda strip ('—') bila tidak ada pengganti maupun catatan tim.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S13. Tambahkan aturan styling untuk input pengganti dan catatan tim pada panel review

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10, S11, S12

Tambahkan kelas styling CSS seperti .leave-review__approval-options, .leave-review__field, .leave-review__select, dan .leave-review__team-note di dalam frontend/features/leave/leave.css untuk menata dropdown pengganti tugas dan textarea catatan tim agar konsisten dengan desain form dan elemen kartu yang sudah ada.

**Alasan:** Input tambahan untuk penunjukan pengganti dan penulisan catatan tim membutuhkan tata letak grid/flex dan jarak yang rapi sesuai gaya antarmuka Simple Cuti.

```css
.leave-review__approval-options {
  display: grid;
  gap: var(--space);
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed var(--color-line);
}

.leave-review__field {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
  font-weight: 500;
}

.leave-review__field select,
.leave-review__field textarea {
  width: 100%;
}
```

**Kriteria penerimaan:**

- Dropdown pengganti tugas dan textarea catatan tim memiliki padding, border, font, dan margin yang selaras dengan kontrol form lain.
- Komponen responsif dan tidak merusak layout leave-card.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Tambah unit test domain untuk cabang keputusan inklusif dan validasi batas

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S10

Perbarui pemanggilan domain.Decide pada leave_request_test.go untuk mendukung parameter tambahan replacementID (*string) dan teamNote (string). Tambahkan pengujian komprehensif untuk cabang keputusan persetujuan: 1) Hanya menentukan pengganti tugas, 2) Hanya mengisi catatan untuk tim, 3) Memilih keduanya (pengganti tugas dan catatan tim), 4) Edge case kondisi gagal ketika keduanya tidak diisi (mengharapkan ErrApprovalOptionRequired), 5) Kondisi gagal ketika pengganti tugas sama dengan pemohon cuti (mengharapkan ErrInvalidReplacement).

**Alasan:** Sesuai keputusan analis untuk C2 (test.branches), seluruh cabang gateway inklusif dan batas kondisinya harus diuji secara ketat di unit test domain.

```go
func TestDecideInclusiveBranches(t *testing.T) {
	req := LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: StatusSubmitted}
	dimas := "e-dimas"
	rina := "e-rina"
	
	// Hanya pengganti
	app1, err := Decide(req, budi, DecisionApprove, "", &dimas, "", now)
	if err != nil || *app1.ReplacementEmployeeID != "e-dimas" || app1.TeamNote != "" {
		t.Fatalf("only replacement failed: %v, %+v", err, app1)
	}
	// Hanya catatan tim
	app2, err := Decide(req, budi, DecisionApprove, "", nil, "Tolong handle sprint", now)
	if err != nil || app2.ReplacementEmployeeID != nil || app2.TeamNote != "Tolong handle sprint" {
		t.Fatalf("only team note failed: %v, %+v", err, app2)
	}
	// Keduanya
	app3, err := Decide(req, budi, DecisionApprove, "", &dimas, "Tolong handle sprint", now)
	if err != nil || *app3.ReplacementEmployeeID != "e-dimas" || app3.TeamNote != "Tolong handle sprint" {
		t.Fatalf("both failed: %v, %+v", err, app3)
	}
	// Edge cases
	if _, err := Decide(req, budi, DecisionApprove, "", nil, "", now); !errors.Is(err, ErrApprovalOptionRequired) {
		t.Fatalf("want ErrApprovalOptionRequired, got %v", err)
	}
	if _, err := Decide(req, budi, DecisionApprove, "", &rina, "", now); !errors.Is(err, ErrInvalidReplacement) {
		t.Fatalf("want ErrInvalidReplacement, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Semua pengujian Decide baseline diperbarui agar menyertakan parameter replacementID dan teamNote tanpa error kompilasi.
- Kasus persetujuan hanya pengganti mengembalikan status Approved dan field ReplacementEmployeeID terisi.
- Kasus persetujuan hanya catatan tim mengembalikan status Approved dan field TeamNote terisi.
- Kasus persetujuan keduanya mengembalikan status Approved dan kedua field terisi.
- Decide mengembalikan ErrApprovalOptionRequired jika pengganti nil/kosong dan catatan tim kosong.
- Decide mengembalikan ErrInvalidReplacement jika pengganti sama dengan pemohon cuti.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S15. Perbarui unit test service untuk alur penunjukan pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Bergantung pada: S13

Perbarui pemanggilan svc.Review pada service_test.go untuk menyertakan argumen replacementID (*string) dan teamNote (string). Tambahkan skenario pengujian pada TestReviewRecordsTheBranchTask atau fungsi terpisah untuk memvalidasi: 1) Approval dengan pengganti tugas yang valid dan catatan tim berhasil disimpan ke store, 2) Validasi error jika pengganti tugas adalah pemohon cuti itu sendiri (domain.ErrInvalidReplacement), 3) Validasi error jika ID pengganti tidak terdaftar pada store (domain.ErrNotFound).

**Alasan:** Sesuai keputusan analis untuk C4 dan C5 (test.flow), alur service review harus memverifikasi transisi, permission/validasi pengganti tugas, serta penyimpanan catatan tim.

```go
func TestReviewApprovalOptions(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	dimas := "e-dimas"
	rina := "e-rina"
	nonexistent := "e-nobody"

	// Pengganti pemohon sendiri ditolak
	_, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "", &rina, "")
	if !errors.Is(err, domain.ErrInvalidReplacement) {
		t.Fatalf("want ErrInvalidReplacement, got %v", err)
	}

	// Pengganti tidak ditemukan di store
	_, err = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "", &nonexistent, "")
	if !errors.Is(err, domain.ErrNotFound) {
		t.Fatalf("want ErrNotFound, got %v", err)
	}

	// Sukses dengan pengganti dan catatan tim
	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "ok", &dimas, "Catatan koordinasi")
	if err != nil || got.Status != domain.StatusApproved || *got.ReplacementEmployeeID != dimas || got.TeamNote != "Catatan koordinasi" {
		t.Fatalf("unexpected result: %v, %+v", err, got)
	}
}
```

**Kriteria penerimaan:**

- Uji pemanggilan svc.Review yang sudah ada (baseline) disesuaikan agar menyertakan parameter pengganti dan catatan tim yang valid.
- Pemanggilan svc.Review dengan pengganti yang sama dengan pemohon mengembalikan domain.ErrInvalidReplacement.
- Pemanggilan svc.Review dengan pengganti yang tidak ada di store mengembalikan domain.ErrNotFound.
- Pemanggilan svc.Review yang valid menyimpan data pengganti dan catatan tim ke struct hasil dan store.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S16. Perbarui HTTP handler test untuk validasi error dan payload approval baru

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 100%

Bergantung pada: S13

Perbarui pemanggilan endpoint approve pada TestSubmitThenApprove dan TestDecidingTwiceIsAConflict dengan JSON body yang valid (misalnya menyertakan teamNote). Pada TestErrorsMapToStatusAndCode, tambahkan kasus uji untuk kode HTTP 422 APPROVAL_OPTION_REQUIRED (saat body approve `{}`) dan kode HTTP 422 INVALID_REPLACEMENT (saat replacementEmployeeId sama dengan pemohon cuti). Pada TestSubmitThenApprove, verifikasi bahwa field replacementEmployeeId dan teamNote yang dikirimkan dalam request berhasil tersimpan dan termuat di respons JSON data.

**Alasan:** Sesuai keputusan analis untuk C4 dan C5 (test.flow), handler HTTP harus memverifikasi mapping error HTTP 422 untuk kasus invalid replacement / option required, serta memverifikasi alur sukses POST approve yang menyertakan payload teamNote dan replacementEmployeeId.

```go
// Pada TestErrorsMapToStatusAndCode tambahkan kasus:
{"approve without option", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{}`, http.StatusUnprocessableEntity, "APPROVAL_OPTION_REQUIRED"},
{"approve self replacement", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{"replacementEmployeeId":"e-rina"}`, http.StatusUnprocessableEntity, "INVALID_REPLACEMENT"},

// Pada TestSubmitThenApprove perbarui request POST approve:
code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"replacementEmployeeId":"e-dimas","teamNote":"Pesan tim"}`)
if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
	t.Fatalf("approve: %d %v", code, body)
}
if body["data"].(map[string]any)["teamNote"] != "Pesan tim" {
	t.Fatalf("expected teamNote, got %v", body["data"])
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove berhasil lolos dengan payload persetujuan baru dan memvalidasi field teamNote atau replacementEmployeeId.
- TestDecidingTwiceIsAConflict menyertakan body approve yang valid sehingga tidak gagal sebelum konflik.
- Request POST ke endpoint approve tanpa pengganti maupun catatan tim menghasilkan status HTTP 422 dan error code APPROVAL_OPTION_REQUIRED.
- Request POST ke endpoint approve dengan replacementEmployeeId pemohon menghasilkan status HTTP 422 dan error code INVALID_REPLACEMENT.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S17. Perbarui unit test komponen LeaveReviewPanel untuk opsi pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S13

Perbarui test suite LeaveReviewPanel di leave-review-panel.test.tsx dengan meneruskan prop `employees` ke komponen LeaveReviewPanel. Tambahkan pengujian komponen: 1) Memverifikasi dropdown pengganti tugas mengecualikan pemohon cuti, 2) Menampilkan error lokal jika tombol 'Setujui' diklik tanpa memilih pengganti dan tanpa mengisi catatan tim, 3) Memastikan fungsi approveLeaveRequest dipanggil dengan payload `{ replacementEmployeeId, teamNote, note }` yang sesuai saat atasan memilih pengganti dan/atau mengisi catatan tim.

**Alasan:** Sesuai keputusan analis untuk C4 dan C5 (test.ui), uji komponen LeaveReviewPanel harus menguji apa yang ditampilkan (dropdown pengganti yang telah difilter, textarea catatan tim) dan apa yang dikirimkan ke approveLeaveRequest.

```tsx
const sampleEmployees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  { id: "e-budi", name: "Budi", role: "MANAGER" },
];

it("validates at least replacement or team note is required before approve", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest");
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={sampleEmployees} onDecided={vi.fn()} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByText(/pilih pengganti tugas, isi catatan tim, atau keduanya/i)).toBeInTheDocument();
  expect(approve).not.toHaveBeenCalled();
});

it("submits replacement and team note on approve", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={sampleEmployees} onDecided={vi.fn()} />);

  await userEvent.selectOptions(screen.getByRole("combobox", { name: /pengganti/i }), "e-dimas");
  await userEvent.type(screen.getByRole("textbox", { name: /catatan tim/i }), "Catatan koordinasi");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
    replacementEmployeeId: "e-dimas",
    teamNote: "Catatan koordinasi",
    note: undefined,
  });
});
```

**Kriteria penerimaan:**

- Seluruh pemanggilan LeaveReviewPanel pada test suite yang ada telah ditambahkan prop employees={sampleEmployees}.
- Pengujian memverifikasi pesan error ditampilkan jika menyetujui tanpa memilih pengganti atau catatan tim.
- Pengujian memverifikasi approveLeaveRequest dipanggil dengan objek input yang memuat replacementEmployeeId dan teamNote yang dipilih/diinput.
- Dropdown pilihan pengganti tidak menampilkan nama pemohon cuti (Rina).

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: tidak berlaku (Perubahan C1 hanya menambahkan cabang luaran 'Disetujui' (keputusan == 'setujui') dari task tinjauan ke invisible stack task / gateway percabangan lanjutan. Guard status permintaan saat peninjauan (req.Status == StatusSubmitted dan req.EmployeeID != reviewer.ID) sudah ada dan tetap berlaku.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: tidak berlaku (Opsi keputusan 'Setujui' sudah tersedia di antarmuka peninjauan (LeaveReviewPanel) pada baseline dan tidak mengalami perubahan nama maupun opsi keputusan baru.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'approve' (domain.DecisionApprove) sudah didukung oleh endpoint API handler (/approve) pada baseline, sehingga tidak memerlukan perubahan nilai keputusan API baru.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: tidak berlaku (Logika evaluasi keputusan 'setujui' sudah ada di domain.Decide. Perubahan rute keluaran dari keputusan ini ke langkah-langkah baru (Tunjuk pengganti tugas / Tulis catatan untuk tim) direncanakan dalam perubahan C2, C4, dan C5 oleh analis lain.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang keputusan 'setujui' sudah dicakup oleh unit test service dan handler pada baseline (TestReviewRecordsTheBranchTask dan TestDecidingTwiceIsAConflict). Skenario cabang baru downstream ditangani pada perubahan C2, C4, dan C5.)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S10)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S14)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Opsi 'Setujui' tidak dihapus dari antarmuka peninjauan (LV-002), melainkan alirannya dialihkan ke percabangan baru (C1/C2) untuk menunjuk pengganti atau menulis catatan tim.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' tetap valid dan didukung oleh sistem; perubahan hanya menghapus sambungan langsung dari keputusan peninjauan ke pencatatan persetujuan akhir (LV-003).)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Branch langsung LV-002 ke LV-003 dihapus tanpa mengubah guard transisi mendasar, karena jalur persetujuan digantikan oleh percabangan lanjutan C1/C2.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Penghapusan transisi alur langsung ini tidak memerlukan migrasi skema atau manipulasi data pada tabel permintaan cuti yang sudah ada.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian terkait penanganan alur baru direncanakan pada perubahan yang bersangkutan (C1, C2, C4, C5), tidak ada tes penghapusan khusus yang berdiri sendiri untuk perubahan C3.)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S10, S11)
- `ACTIVITY_ADDED:LV-021` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-021` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S15, S16)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S17)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-022` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S9)
- `ACTIVITY_ADDED:LV-022` `api.errors`: ditangani (S8)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S3, S4, S5)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S15, S16)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S17)

## Asumsi

- Perubahan C1 semata-mata mengalihkan target aliran cabang 'Disetujui' dari langsung ke 'Catat cuti disetujui' (LV-003) menuju gateway perantara GW-LV-PILIH-SPLIT yang implementasi detailnya ditangani di perubahan terkait (C2, C4, C5).
- Evaluasi keputusan gateway inklusif GW-LV-PILIH-SPLIT ditentukan dari input atasan pada saat meninjau dan menyetujui permintaan cuti.
- Persyaratan 'paling tidak salah satu' diterapkan sebagai validasi guard saat aksi persetujuan diajukan.
- Perubahan alur persetujuan dari 'Tinjau permintaan cuti' langsung ke 'Catat cuti disetujui' digantikan sepenuhnya oleh alur baru pada C1 dan C2 tanpa menghapus opsi persetujuan pada backend/frontend.
- Daftar karyawan pengganti yang dapat dipilih diambil dari endpoint/data karyawan yang sudah tersedia pada sistem.
- Langkah 'Tunjuk pengganti tugas' disatukan dalam formulir persetujuan atasan di panel tinjauan cuti sesuai branching 'Disetujui'.
- Karena 'Tulis catatan untuk tim' berada langsung setelah keputusan setuju oleh orang yang sama (Atasan) tanpa penundaan pihak lain, pengisian catatan tim digabungkan ke dalam formulir persetujuan di UI dan endpoint approve.
- Catatan tim bersifat opsional secara global, tetapi wajib jika atasan memilih jalur ada_catatan_tim tanpa menunjuk pengganti tugas.

## Risiko

- Apakah replacement_employee_id wajib diisi atau boleh bernilai NULL jika atasan hanya memilih cabang 'Tulis catatan untuk tim'? Pada skema database kolom dibiarkan nullable untuk mengakomodasi kasus di mana atasan hanya mengisi catatan tim tanpa pengganti.
- Apakah atasan boleh memilih pengganti tugas yang sedang memiliki jadwal cuti yang bertabrakan pada rentang tanggal pengajuan tersebut?
- Apakah catatan tim (team_note) boleh diakses atau dilihat oleh semua karyawan atau hanya karyawan satu departemen?
- Jika data karyawan sangat besar, memuat seluruh daftar karyawan (`employees`) secara langsung ke dropdown panel peninjauan tanpa paginasi atau autocomplete berpotensi memengaruhi performa frontend.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestDecide`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 115946 tokens · 125 s
