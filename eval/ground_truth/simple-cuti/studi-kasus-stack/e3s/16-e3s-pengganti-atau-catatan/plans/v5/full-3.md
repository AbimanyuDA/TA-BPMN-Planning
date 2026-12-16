# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:29 UTC

## Ringkasan

Rencana ini mengimplementasikan percabangan inclusive OR stack setelah keputusan persetujuan cuti oleh atasan. Saat menyetujui, atasan dapat menunjuk pengganti tugas, menulis catatan untuk tim, atau keduanya (minimal salah satu), dengan aturan pengganti bukan pemohon sendiri. Perubahan mencakup migrasi database untuk kolom dan constraint baru, logika domain dan application service, endpoint HTTP beserta pemetaan error, komponen antarmuka review dan list cuti, serta rangkaian pengujian unit dan integrasi.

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
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S4, S5, S6 | S8 | S12 |
| Tunjuk pengganti tugas · `ADD_DECISION` | - | S4, S5, S6 | S7, S8 | S13, S14 |
| Tunjuk pengganti tugas · `STACK_FORMED` | S1, S2 | S4, S5, S6 | S7, S8 | S13, S14, S15 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11 | S14, S15 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S10, S11 | S12, S14, S15 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom penunjukan pengganti dan catatan tim pada leave_requests

**CREATE** `backend/migrations/000003_add_or_stack_branches.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Membuat migrasi 000003_add_or_stack_branches.up.sql yang menambahkan kolom replacement_employee_id (merujuk ke tabel employees) dan team_note (TEXT) ke dalam tabel leave_requests, serta menambahkan constraint bahwa saat status disetujui (APPROVED), minimal salah satu dari replacement_employee_id atau team_note terisi dan replacement_employee_id tidak boleh sama dengan employee_id pemohon.

**Alasan:** Sesuai perubahan C4, C5, dan C6 serta aturan diagram BPMN: saat menyetujui, atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya (paling tidak salah satu), dan pengganti adalah karyawan lain bukan pemohon.

```sql
ALTER TABLE leave_requests
    ADD COLUMN replacement_employee_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_approval_or_stack_check CHECK (
        status <> 'APPROVED' OR (
            (replacement_employee_id IS NOT NULL OR team_note <> '')
            AND (replacement_employee_id IS NULL OR replacement_employee_id <> employee_id)
        )
    );
```

**Kriteria penerimaan:**

- Migrasi 000003_add_or_stack_branches.up.sql berhasil dijalankan pada PostgreSQL.
- Kolom replacement_employee_id dan team_note tersedia di tabel leave_requests.
- Constraint mencegah status 'APPROVED' tanpa replacement_employee_id atau team_note, serta menolak jika replacement_employee_id sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Rollback kolom penunjukan pengganti dan catatan tim pada leave_requests

**CREATE** `backend/migrations/000003_add_or_stack_branches.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Membuat migrasi pembatalan (down script) untuk 000003_add_or_stack_branches yang menghapus constraint leave_requests_approval_or_stack_check serta kolom replacement_employee_id dan team_note dari tabel leave_requests.

**Alasan:** Setiap file migrasi PostgreSQL up wajib memiliki file pembatalan (.down.sql) yang simetris sesuai konvensi repositori.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_approval_or_stack_check;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS replacement_employee_id,
    DROP COLUMN IF EXISTS team_note;
```

**Kriteria penerimaan:**

- Migrasi 000003_add_or_stack_branches.down.sql berhasil dijalankan.
- Tabel leave_requests kembali ke struktur sebelum migrasi 000003 tanpa kolom replacement_employee_id dan team_note.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui SaveDecision dan selectRequest untuk replacement_employee_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 100%

Memperbarui konstanta query selectRequest dan fungsi scan agar membaca replacement_employee_id serta team_note. Memperbarui query UPDATE pada SaveDecision agar menyimpan nilai replacement_employee_id dan team_note saat keputusan persetujuan dieksekusi secara atomik dalam satu transaksi.

**Alasan:** Sesuai keputusan analis untuk C5 dan C6, adapter Store PostgreSQL harus memperbarui dan membaca data pengganti dan catatan tim dari/ke database.

```go
tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    replacement_employee_id = $6, team_note = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
	req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
	req.ReplacementEmployeeID, req.TeamNote)
```

**Kriteria penerimaan:**

- Metode SaveDecision menyimpan ReplacementEmployeeID dan TeamNote ke kolom yang sesuai di database.
- Pemanggilan Request/scan mengembalikan field ReplacementEmployeeID dan TeamNote dengan benar.
- Guard status 'SUBMITTED' tetap mencegah atasan lain memutuskan permohonan yang sama.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui domain LeaveRequest dan fungsi Decide untuk penunjukan pengganti dan catatan tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 98%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan field ReplacementEmployeeID (*string) dan TeamNote (string) pada struct LeaveRequest. Menambahkan konstanta error ErrNoApprovalBranch ('at least one of replacement or team note must be provided') dan ErrInvalidReplacement ('replacement cannot be the requester'). Menambahkan struct DecisionDetails (atau parameter pengganti dan catatan tim) dan memperbarui fungsi Decide: jika decision == DecisionApprove, validasi bahwa minimal salah satu dari replacementEmployeeID atau teamNote terisi. Jika replacementEmployeeID ada dan sama dengan req.EmployeeID, tolak dengan ErrInvalidReplacement. Simpan nilai replacementEmployeeID dan teamNote ke field LeaveRequest.

**Alasan:** Sesuai aturan alur baru C1, C2, C4, C5, C6: saat menyetujui, atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya (minimal salah satu), dan pengganti adalah karyawan lain bukan pemohon.

```go
var (
	ErrNoApprovalBranch  = errors.New("approval requires replacement employee, team note, or both")
	ErrInvalidReplacement = errors.New("replacement employee cannot be the requester")
)

type ApprovalOptions struct {
	ReplacementEmployeeID *string
	TeamNote              string
}

// Pada Decide:
if decision == DecisionApprove {
	replacement := opts.ReplacementEmployeeID
	teamNote := strings.TrimSpace(opts.TeamNote)
	if (replacement == nil || *replacement == "") && teamNote == "" {
		return LeaveRequest{}, ErrNoApprovalBranch
	}
	if replacement != nil && *replacement == req.EmployeeID {
		return LeaveRequest{}, ErrInvalidReplacement
	}
	next.ReplacementEmployeeID = replacement
	next.TeamNote = teamNote
	next.Status = StatusApproved
}
```

**Kriteria penerimaan:**

- Decide mengembalikan ErrNoApprovalBranch jika saat approve kedua pilihan kosong (tidak ada replacement dan teamNote kosong)
- Decide mengembalikan ErrInvalidReplacement jika replacementEmployeeID sama dengan req.EmployeeID
- Decide berhasil mengubah status menjadi StatusApproved dan menyimpan replacementEmployeeID serta teamNote saat salah satu atau keduanya valid

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S5. Perbarui Review service untuk menerima parameter approval options

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan tipe struct ReviewInput atau parameter ApprovalOptions pada method Review di Service. Memvalidasi bahwa jika ada replacement employee ID, employee tersebut benar-benar ada di sistem melalui s.Store.Employee(ctx, *replacementID). Meneruskan opsi persetujuan (replacementEmployeeID dan teamNote) ke domain.Decide, lalu memanggil s.Store.SaveDecision untuk menyimpan keputusan dan payload baru.

**Alasan:** Sesuai C1, C2, C4, C5, C6: use case perlu mengorkestrasi validasi keberadaan pengganti dan meneruskan data cabang yang dipilih ke domain logic dan store.

```go
type ReviewOptions struct {
	ReplacementEmployeeID *string
	TeamNote              string
}

func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string, opts ReviewOptions) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove && opts.ReplacementEmployeeID != nil && *opts.ReplacementEmployeeID != "" {
		if _, err := s.Store.Employee(ctx, *opts.ReplacementEmployeeID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	decided, err := domain.Decide(req, reviewer, decision, note, domain.ApprovalOptions{ReplacementEmployeeID: opts.ReplacementEmployeeID, TeamNote: opts.TeamNote}, s.Now())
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

- Service.Review menolak approval jika replacement employee ID yang diberikan tidak ditemukan pada s.Store.Employee
- Service.Review berhasil menyimpan keputusan persetujuan beserta data replacement employee ID dan catatan tim ke s.Store.SaveDecision

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui HTTP handler review dan pemetaan error untuk pengganti serta catatan tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Menambahkan field replacementEmployeeId (*string) dan teamNote (string) pada struct reviewInput. Memperbarui method review untuk meneruskan nilai tersebut ke Service.Review. Menambahkan mapping error pada slice failures untuk domain.ErrNoApprovalBranch (status 422, code NO_APPROVAL_BRANCH) dan domain.ErrInvalidReplacement (status 422, code INVALID_REPLACEMENT).

**Alasan:** Sesuai C1, C2, C4, C5, C6: handler HTTP harus menerima payload persetujuan yang berisi pilihan cabang inklusif (pengganti dan/atau catatan tim) dan memetakan pelanggaran aturan bisnis ke HTTP response 422.

```go
type reviewInput struct {
	Note                  string  `json:"note"`
	ReplacementEmployeeID *string `json:"replacementEmployeeId"`
	TeamNote              string  `json:"teamNote"`
}

// Pada failures slice di handler.go:
{domain.ErrNoApprovalBranch, http.StatusUnprocessableEntity, problem{"NO_APPROVAL_BRANCH", "Pilih minimal penunjukan pengganti atau catatan tim."}},
{domain.ErrInvalidReplacement, http.StatusUnprocessableEntity, problem{"INVALID_REPLACEMENT", "Pengganti tidak boleh pemohon cuti itu sendiri."}},

// Pada review method:
decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note, application.ReviewOptions{
	ReplacementEmployeeID: in.ReplacementEmployeeID,
	TeamNote:              in.TeamNote,
})
```

**Kriteria penerimaan:**

- POST /leave-requests/{id}/approve dengan body kosong menghasilkan response 422 NO_APPROVAL_BRANCH
- POST /leave-requests/{id}/approve dengan replacementEmployeeId sama dengan pemohon cuti menghasilkan response 422 INVALID_REPLACEMENT
- POST /leave-requests/{id}/approve dengan replacementEmployeeId atau teamNote yang valid berhasil mengembalikan status 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui LeaveRequest interface dan fungsi approveLeaveRequest pada API client

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 96%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S4, S5

Menambahkan field replacementEmployeeId?: string | null dan teamNote?: string pada interface LeaveRequest. Menambahkan tipe ApproveLeaveRequestInput { replacementEmployeeId?: string; teamNote?: string; note?: string }. Memperbarui signature fungsi approveLeaveRequest(actorId: string, id: string, input: ApproveLeaveRequestInput): Promise<LeaveRequest> agar mengirimkan payload JSON yang berisi replacementEmployeeId dan teamNote ke endpoint /leave-requests/${id}/approve.

**Alasan:** Frontend perlu mengirimkan pilihan cabang atasan (pengganti dan/atau catatan tim) ke backend dan dapat membaca kembali nilai tersebut dari data LeaveRequest.

```tsx
export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: LeaveStatus;
  reviewerId?: string | null;
  reviewNote?: string;
  replacementEmployeeId?: string | null;
  teamNote?: string;
  createdAt: string;
  decidedAt?: string | null;
}

export interface ApproveLeaveRequestInput {
  replacementEmployeeId?: string;
  teamNote?: string;
  note?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch dengan cabang OR stack */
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

- Interface LeaveRequest memiliki properti replacementEmployeeId dan teamNote
- Fungsi approveLeaveRequest mengirim payload JSON input ke /leave-requests/${id}/approve dengan header dan method POST yang benar

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui LeaveReviewPanel dan ReviewItem untuk pemilihan pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S6, S7

Menyesuaikan interface props `LeaveReviewPanelProps` dan `ReviewItemProps` agar menerima daftar karyawan (`employees: Employee[]`). Pada komponen `ReviewItem`, tambahkan state kontrol cabang OR stack berupa: checkbox atau toggle untuk `hasReplacement` dan `hasTeamNote`, state `replacementEmployeeId` (string), serta state `teamNote` (string). Tambahkan elemen dropdown `<select>` untuk memilih pengganti tugas yang mengecualikan pemohon (`e.id !== request.employeeId`), serta textarea untuk catatan tim. Pada fungsi `decide('approve')`, lakukan validasi sisi klien bahwa minimal salah satu opsi terpilih (`hasReplacement` dengan id valid atau `hasTeamNote` dengan teks tidak kosong). Kirimkan payload `{ note, replacementEmployeeId: hasReplacement ? replacementEmployeeId : undefined, teamNote: hasTeamNote ? teamNote : undefined }` saat memanggil `approveLeaveRequest`.

**Alasan:** Sesuai keputusan BPMN pada stack XOR-OR persetujuan cuti (C1, C2, C4, C5, C6) dan kontrak API baru, saat menyetujui cuti atasan harus memilih pengganti tugas, menulis catatan tim, atau keduanya, dan pengganti tidak boleh pemohon.

```tsx
export interface LeaveReviewPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onDecided: (decided: LeaveRequest) => void;
}

// Di dalam ReviewItem:
const [hasReplacement, setHasReplacement] = useState(false);
const [replacementId, setReplacementId] = useState("");
const [hasTeamNote, setHasTeamNote] = useState(false);
const [teamNote, setTeamNote] = useState("");

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (decision === "approve") {
    const validRep = hasReplacement && replacementId.trim() !== "";
    const validNote = hasTeamNote && teamNote.trim() !== "";
    if (!validRep && !validNote) {
      setError("Pilih minimal penunjukan pengganti tugas atau catatan untuk tim.");
      return;
    }
    if (hasReplacement && replacementId === request.employeeId) {
      setError("Pengganti tidak boleh pemohon cuti itu sendiri.");
      return;
    }
  }
  setBusy(true);
  try {
    const decided = decision === "approve"
      ? await approveLeaveRequest(actorId, request.id, {
          note: note.trim() || undefined,
          replacementEmployeeId: hasReplacement && replacementId ? replacementId : undefined,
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
```

**Kriteria penerimaan:**

- Atasan tidak dapat menyetujui jika kedua cabang (pengganti dan catatan tim) tidak dicentang atau kosong.
- Dropdown pengganti tugas tidak menampilkan pemohon cuti itu sendiri.
- Pemanggilan approveLeaveRequest mengirimkan replacementEmployeeId dan/atau teamNote sesuai input.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S9. Teruskan daftar employees ke LeaveReviewPanel di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Memperbarui pemanggilan komponen `<LeaveReviewPanel>` di dalam `LeaveWorkspace` dengan menyertakan prop `employees={employees}` yang sudah dimuat dari `listEmployees()`, sehingga panel peninjauan dapat merender daftar karyawan pengganti tugas.

**Alasan:** LeaveReviewPanel memerlukan daftar seluruh karyawan untuk mengisi pilihan pengganti tugas, yang sudah diambil oleh LeaveWorkspace pada initial load.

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

- Komponen LeaveReviewPanel menerima daftar employees dari LeaveWorkspace tanpa runtime error.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)

#### S10. Tampilkan pengganti tugas dan catatan tim pada LeaveList

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 90%

Bergantung pada: S6, S7

Menambahkan kolom atau teks penjelas pada tabel `LeaveList` untuk menampilkan informasi pengganti tugas (`replacementEmployeeId`) dan catatan tim (`teamNote`) pada baris permohonan yang disetujui. Jika ada prop `employees: Employee[]` atau informasi pengganti di LeaveRequest, tampilkan nama pengganti atau teks pengganti dan catatan tim pada kolom detail/catatan.

**Alasan:** Sesuai aktivitas 'Lihat keputusan cuti', daftar menampilkan status dan keputusan atasan termasuk penunjukan pengganti tugas dan catatan tim yang diberikan saat cuti disetujui.

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Status</th>
    <th scope="col">Pengganti / Tim</th>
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
        {r.replacementEmployeeId && r.teamNote ? " · " : ""}
        {r.teamNote ? `Tim: ${r.teamNote}` : "—"}
      </td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Kolom pengganti dan catatan tim tampil pada tabel permintaan cuti.
- Permintaan yang disetujui dengan pengganti atau catatan tim menampilkan informasi tersebut sesuai data respons API.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Tambahkan class CSS untuk kontrol pemilihan cabang pengganti dan catatan tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10

Menambahkan styling CSS untuk container pilihan cabang OR stack pada review item (`.leave-review__branches`, `.leave-review__branch-option`, `.leave-review__field`) agar elemen checkbox, select dropdown pengganti, dan textarea catatan tim tersusun rapi dengan spasi dan border sesuai token desain yang ada.

**Alasan:** Mendukung styling yang konsisten untuk kontrol input penunjukan pengganti tugas dan catatan untuk tim di panel review.

```css
.leave-review__branches {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px solid var(--color-line);
}

.leave-review__branch-option {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.leave-review__branch-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  font-weight: 500;
  cursor: pointer;
}
```

**Kriteria penerimaan:**

- Kontrol cabang pemilihan tampil terstruktur dan rapi di dalam kartu peninjauan cuti.
- Form control mematuhi variabel CSS `--color-page`, `--color-line`, dan `--radius`.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Perbarui TestReviewRecordsTheBranchTask untuk parameter ReviewOptions cabang persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Menyesuaikan pemanggilan svc.Review pada TestReviewRecordsTheBranchTask agar menyertakan parameter ReviewOptions. Menguji bahwa review dengan keputusan DecisionApprove berhasil merekam status StatusApproved dengan event TraceApprove saat cabang OR stack (pengganti dan catatan tim) diberikan, serta menguji bahwa cabang penolakan (DecisionReject) tetap berjalan dengan benar.

**Alasan:** Sesuai keputusan C1 dan C6 pada usecase layer, method Service.Review kini menerima parameter ReviewOptions{ReplacementEmployeeID, TeamNote}. Pengujian ini menguji alur usecase persetujuan cabang baru 'Disetujui' dan pencatatan catatan tim saat transisi disetujui.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	rep := "e-dimas"
	for _, c := range []struct {
		decision domain.Decision
		note     string
		opts     ReviewOptions
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", ReviewOptions{ReplacementEmployeeID: &rep, TeamNote: "Dimas handle task"}, domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, "Tim sedang kurang orang", ReviewOptions{}, domain.StatusRejected, domain.TraceReject},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)

		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note, c.opts)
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

- TestReviewRecordsTheBranchTask lolos tanpa error kompilasi dan runtime.
- Status permintaan berubah menjadi domain.StatusApproved dan trace tercatat domain.TraceApprove.
- Skenario domain.DecisionReject tetap berfungsi dan mencatat domain.TraceReject.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S13. Tambah unit test domain TestReviewChoices untuk kombinasi cabang stack OR

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S8

Menambahkan fungsi uji TestReviewChoices pada leave_request_test.go untuk menguji fungsi Decide saat menyetujui (DecisionApprove) dengan seluruh kombinasi cabang inclusive OR stack: (1) hanya ada_pengganti (ReplacementEmployeeID diisi), (2) hanya ada_catatan_tim (TeamNote diisi), (3) kedua cabang dipilih bersamaan (ada_pengganti dan ada_catatan_tim), (4) edge condition saat tidak ada cabang yang dipilih menghasilkan ErrNoApprovalBranch, serta (5) validasi aturan bahwa pengganti tidak boleh pemohon cuti itu sendiri (ErrInvalidReplacement).

**Alasan:** Memenuhi checklist test.branches untuk gateway GW-LV-PILIH-SPLIT (satu tes per outcome dan pada edge condition ketiadaan cabang) dan test.combinations untuk stack XOR-OR (satu cabang, beberapa cabang, pilihan kosong).

```go
func TestReviewChoices(t *testing.T) {
	rep := "e-dimas"
	cases := []struct {
		name    string
		opts    ApprovalOptions
		wantErr error
	}{
		{"only replacement", ApprovalOptions{ReplacementEmployeeID: &rep}, nil},
		{"only team note", ApprovalOptions{TeamNote: "Tolong bantu tim"}, nil},
		{"both replacement and team note", ApprovalOptions{ReplacementEmployeeID: &rep, TeamNote: "Catatan"}, nil},
		{"neither chosen", ApprovalOptions{}, ErrNoApprovalBranch},
		{"self replacement", ApprovalOptions{ReplacementEmployeeID: &rina.ID}, ErrInvalidReplacement},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			req, _ := NewRequest(rina, day(17), day(19), "Acara", now)
			got, err := Decide(req, budi, DecisionApprove, "", c.opts, now)
			if !errors.Is(err, c.wantErr) {
				t.Fatalf("want err %v, got %v", c.wantErr, err)
			}
			if c.wantErr == nil {
				if got.Status != StatusApproved {
					t.Fatalf("expected APPROVED, got %s", got.Status)
				}
				if c.opts.ReplacementEmployeeID != nil && got.ReplacementEmployeeID != c.opts.ReplacementEmployeeID {
					t.Fatalf("replacement mismatch")
				}
				if c.opts.TeamNote != "" && got.TeamNote != c.opts.TeamNote {
					t.Fatalf("team note mismatch")
				}
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Kombinasi hanya pengganti menghasilkan status APPROVED tanpa error.
- Kombinasi hanya catatan tim menghasilkan status APPROVED tanpa error.
- Kombinasi pengganti dan catatan tim bersamaan menghasilkan status APPROVED tanpa error.
- Kombinasi tanpa pengganti dan tanpa catatan tim mengembalikan ErrNoApprovalBranch.
- Penunjukan pemohon sebagai pengganti mengembalikan ErrInvalidReplacement.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S14. Perbarui dan tambah pengujian komponen LeaveReviewPanel untuk kontrol cabang OR stack

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Menambahkan pengujian komponen React pada leave-review-panel.test.tsx: (1) Memastikan antarmuka menampilkan kontrol opsi penunjukan pengganti tugas dan catatan untuk tim, serta daftar karyawan sebagai pilihan pengganti. (2) Memvalidasi pencegahan submit dan penampilan pesan kesalahan jika tidak ada cabang yang dipilih saat menekan Setujui. (3) Memverifikasi pengiriman data payload ke approveLeaveRequest saat hanya pengganti dipilih, saat hanya catatan tim dipilih, dan saat keduanya dipilih secara bersamaan. (4) Memverifikasi pemohon tidak dapat dipilih sebagai pengganti tugas.

**Alasan:** Memenuhi checklist test.ui dan test.branches untuk antarmuka formulir peninjauan cuti yang berubah akibat pembentukan XOR-OR stack, aktivitas Tunjuk pengganti tugas (LV-021), dan Tulis catatan untuk tim (LV-022).

```tsx
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  { id: "e-budi", name: "Budi", role: "MANAGER" },
];

it("validates at least one branch option is chosen when approving", async () => {
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={vi.fn()} />);
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal penunjukan pengganti tugas atau catatan untuk tim.");
});

it("approves with replacement employee and team note combinations", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={onDecided} />);
  await userEvent.click(screen.getByLabelText(/Tunjuk pengganti/i));
  await userEvent.selectOptions(screen.getByRole("combobox", { name: /Pilih pengganti/i }), "e-dimas");
  await userEvent.click(screen.getByLabelText(/Tulis catatan untuk tim/i));
  await userEvent.type(screen.getByRole("textbox", { name: /Catatan untuk tim/i }), "Dimas handle task Rina");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
    replacementEmployeeId: "e-dimas",
    teamNote: "Dimas handle task Rina",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Komponen menolak persetujuan jika tidak ada cabang yang dipilih dan menampilkan pesan error peringatan.
- Formulir mengizinkan persetujuan dengan pengganti saja, catatan tim saja, atau keduanya.
- Dropdown pengganti tugas tidak menampilkan atau mencegah pemilihan pemohon cuti (e-rina).
- Fungsi approveLeaveRequest dipanggil dengan parameter replacementEmployeeId dan teamNote yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S15. Perbarui handler_test.go untuk payload persetujuan baru dan pemetaan error cabang

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S11

Memperbarui TestSubmitThenApprove agar mengirimkan body JSON persetujuan yang valid sesuai cabang stack OR (misalnya `{"replacementEmployeeId":"e-dimas","teamNote":"Catatan"}`). Memperbarui TestDecidingTwiceIsAConflict agar menggunakan body approve valid. Menambahkan skenario uji pada TestErrorsMapToStatusAndCode untuk: (1) approve tanpa cabang mengembalikan 422 NO_APPROVAL_BRANCH, (2) approve dengan replacement pemohon sendiri mengembalikan 422 INVALID_REPLACEMENT, dan (3) memverifikasi izin bahwa karyawan non-manajer ditolak (FORBIDDEN).

**Alasan:** Memenuhi checklist test.existing untuk endpoint persetujuan yang terpengaruh perubahan stack OR, serta checklist test.flow untuk transisi penunjukan pengganti (LV-021) dan penulisan catatan tim (LV-022) beserta validasi penolakan dan pemeriksaan hak akses.

```go
// Pada TestSubmitThenApprove:
validApprove := `{"replacementEmployeeId":"e-dimas","teamNote":"Catatan tim"}`
code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", validApprove)
if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
	t.Fatalf("approve: %d %v", code, body)
}

// Pada TestDecidingTwiceIsAConflict:
call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", validApprove)

// Tambahan cases pada TestErrorsMapToStatusAndCode:
{"approve empty branches", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{}`, http.StatusUnprocessableEntity, "NO_APPROVAL_BRANCH"},
{"approve self replacement", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-budi", `{"replacementEmployeeId":"e-rina"}`, http.StatusUnprocessableEntity, "INVALID_REPLACEMENT"},
```

**Kriteria penerimaan:**

- TestSubmitThenApprove berhasil dengan payload validApprove dan status respons 200 OK APPROVED.
- TestDecidingTwiceIsAConflict tetap mengembalikan 409 NOT_PENDING.
- TestErrorsMapToStatusAndCode memverifikasi NO_APPROVAL_BRANCH (422) dan INVALID_REPLACEMENT (422).
- Pemeriksaan otorisasi FORBIDDEN untuk karyawan non-manajer tetap teruji.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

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
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S13, S14)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Opsi 'Setujui' tidak dihapus dari antarmuka keputusan LV-002; branch persetujuan tetap ada pada keputusan, namun alurnya dialihkan ke stack multi-pilihan (C1/C4) dan bukan langsung ke LV-003.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' tidak ditolak oleh API karena keputusan setuju tetap valid dalam proses; perubahan hanya memindahkan target branch dari LV-003 ke stack multi-pilihan.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Guard keputusan 'setujui' tidak dihapus dari sistem karena logika persetujuan tetap berjalan dan diarahkan ke transisi langkah berikutnya sesuai diagram baru.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada rekaman data yang tertinggal dalam status usang karena perubahan ini murni pengalihan transisi kontrol flow BPMN dan tidak menghapus status atau skema data yang ada.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Branch persetujuan langsung lama ke LV-003 digantikan dalam konteks C1/C4/C5/C6, sehingga pengujian untuk alur baru ditangani pada perencanaan perubahan terkait.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.record_chosen`: ditangani (S1)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.sync_chosen`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.choose`: ditangani (S4, S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.choice`: ditangani (S6, S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.combinations`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.ui`: ditangani (S14)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.existing`: ditangani (S15)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-021` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S14)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-022` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S12, S15)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S14)

## Asumsi

- Cabang persetujuan cuti kini bertransisi ke percabangan inklusif (stack XOR-OR) alih-alih langsung menyelesaikan ke LV-003 Catat cuti disetujui.
- Keputusan percabangan OR diambil langsung oleh atasan saat melakukan aksi persetujuan pada langkah tinjau cuti.
- Penghapusan branch langsung dari 'Tinjau permintaan cuti' ke 'Catat cuti disetujui' (C3) terjadi bersamaan dengan penambahan branch pengganti menuju stack XOR-OR (C1), sehingga endpoint dan opsi persetujuan dasar tetap tersedia.
- Pilihan cabang inklusif (ada_pengganti dan ada_catatan_tim) ditentukan langsung oleh atasan saat mengambil keputusan persetujuan pada task 'Tinjau permintaan cuti'.
- Daftar karyawan yang dapat ditunjuk sebagai pengganti tugas diambil dari endpoint/daftar karyawan yang sudah tersedia pada sistem.
- Karena 'Tunjuk pengganti tugas' berada dalam blok cabang persetujuan Atasan, input penunjukan dilakukan bersamaan pada aksi persetujuan di antarmuka tinjauan.
- Aktivitas 'Tulis catatan untuk tim' (LV-022) dan/atau penunjukan pengganti (LV-021) dilakukan langsung oleh Atasan pada form peninjauan yang sama saat memutuskan untuk menyetujui permohonan.

## Risiko

- Apakah nama karyawan pengganti (bukan sekadar ID) perlu di-resolve di frontend melalui lookup ke list employees atau langsung disediakan oleh DTO API LeaveRequest?
- Jika data karyawan (employees) belum dimuat dengan lengkap di frontend saat membuka panel review, dropdown pengganti bisa kosong.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestReviewChoices`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 135380 tokens · 139 s
