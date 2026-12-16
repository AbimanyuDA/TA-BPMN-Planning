# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:37 UTC

## Ringkasan

Rencana ini menambahkan pilihan penunjukan pengganti tugas dan/atau catatan tim pada alur persetujuan cuti melalui migrasi kolom baru di database, validasi domain untuk gateway inklusif (minimal salah satu terisi dan pengganti bukan pemohon), penyesuaian handler HTTP dan UI panel review, serta pengujian end-to-end yang relevan.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible stack task: when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Belum ada langkahnya**: Status the document enters, and the transitions into and out of it (untuk: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.; Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.)
- **Perlu dikonfirmasi**: Apakah ada batas karakter minimum atau maksimum untuk catatan tim yang ditulis oleh atasan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tunjuk pengganti tugas · `ADD_DECISION` | - | S4, S5, S6 | S8, S9 | S12 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11 | S13, S14, S15 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S8, S9, S10, S11 | S13, S14, S15 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom replacement_employee_id dan team_note serta constraint pendukung pada tabel leave_requests

**CREATE** `backend/migrations/000003_add_replacement_and_team_note.up.sql` · disimpulkan · 100%

Menambahkan kolom `replacement_employee_id` bertipe TEXT yang mereferensikan `employees (id)` (nullable) dan kolom `team_note` bertipe TEXT NOT NULL DEFAULT '' pada tabel `leave_requests`. Kolom ini menyimpan data yang dikumpulkan pada aktivitas LV-021 ('Tunjuk pengganti tugas') dan LV-022 ('Tulis catatan untuk tim') saat persetujuan cuti. Tambahkan juga CHECK constraint jika diperlukan untuk memastikan konsistensi data status APPROVED.

**Alasan:** Sesuai perubahan C4 dan C5 serta instruksi BPMN, atasan dapat menunjuk pengganti tugas, menulis catatan tim, atau keduanya ketika menyetujui permintaan cuti.

```sql
ALTER TABLE leave_requests
    ADD COLUMN replacement_employee_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';
```

**Kriteria penerimaan:**

- Kolom replacement_employee_id dan team_note berhasil ditambahkan ke tabel leave_requests pada database migrasi up.
- Foreign key constraint ke tabel employees pada replacement_employee_id berfungsi dengan benar.
- Nilai default team_note adalah string kosong ('').

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Hapus kolom replacement_employee_id dan team_note dari tabel leave_requests

**CREATE** `backend/migrations/000003_add_replacement_and_team_note.down.sql` · disimpulkan · 100%

Membuat script migrasi down untuk menghapus kolom `replacement_employee_id` dan `team_note` dari tabel `leave_requests` saat migrasi dibatalkan.

**Alasan:** Setiap perubahan skema database harus menyediakan langkah rollback / down migration yang simetris.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS replacement_employee_id,
    DROP COLUMN IF EXISTS team_note;
```

**Kriteria penerimaan:**

- Kolom replacement_employee_id dan team_note berhasil dihapus saat rollback migrasi.
- Struktur tabel leave_requests kembali ke skema versi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui SaveDecision dan query select/scan untuk membaca dan menyimpan replacement_employee_id dan team_note

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 100%

Memperbarui fungsi `SaveDecision` di `backend/internal/leave/adapter/postgres/store.go` untuk menyertakan update kolom `replacement_employee_id = $6` dan `team_note = $7` dengan status guard `WHERE id::text = $1 AND status = 'SUBMITTED'`. Perbarui pula konstanta query `selectRequest` dan fungsi `scan` (bila membaca baris `leave_requests`) agar kolom `replacement_employee_id` dan `team_note` dibaca kembali ke domain `LeaveRequest`.

**Alasan:** Menjamin penyimpanan atomik dalam transaksi Postgres untuk perubahan status SUBMITTED -> APPROVED beserta data penunjukan pengganti tugas (LV-021) dan catatan tim (LV-022) serta audit trail event.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    replacement_employee_id = $6, team_note = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.ReplacementEmployeeID, req.TeamNote)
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

- Method SaveDecision berhasil memperbarui replacement_employee_id dan team_note saat menyimpan persetujuan.
- Status guard tetap menolak pembaruan jika status bukan 'SUBMITTED' (mengembalikan domain.ErrConflict).
- Pencatatan leave_events menyertakan state terkini dari LeaveRequest.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui domain.LeaveRequest dan validasi Decide untuk pengganti dan catatan tim

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3

Tambahkan field `ReplacementEmployeeID *string` dan `TeamNote string` pada struct `LeaveRequest`. Definisikan error domain baru: `ErrBranchOptionRequired = errors.New("at least one of replacement or team note is required")` dan `ErrReplacementSelf = errors.New("replacement cannot be the requester")`. Pada fungsi `Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, replacementID *string, teamNote string, now time.Time) (LeaveRequest, error)`, tambahkan guard: saat decision bernilai `DecisionApprove`, periksa minimal salah satu dari `replacementID != nil && strings.TrimSpace(*replacementID) != ""` atau `strings.TrimSpace(teamNote) != ""` harus terpenuhi (jika tidak, return `ErrBranchOptionRequired`). Jika `replacementID` diisi, validasi bahwa `*replacementID != req.EmployeeID` (jika sama, return `ErrReplacementSelf`). Simpan `next.ReplacementEmployeeID` dan `next.TeamNote = strings.TrimSpace(teamNote)`.

**Alasan:** Sesuai aturan gateway inklusif pada diagram: 'Saat menyetujui, atasan menunjuk pengganti, menulis catatan untuk tim, atau keduanya. Paling tidak salah satu.' dan catatan tugas penunjukan pengganti: 'Pengganti adalah karyawan lain, bukan pemohon.'

```go
var (
	ErrBranchOptionRequired = errors.New("at least one of replacement or team note is required")
	ErrReplacementSelf      = errors.New("replacement cannot be the requester")
)

// Pada struct LeaveRequest tambahkan:
// ReplacementEmployeeID *string `json:"replacementEmployeeId,omitempty"`
// TeamNote              string  `json:"teamNote"`

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, replacementID *string, teamNote string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == reviewer.ID { return LeaveRequest{}, ErrSelfReview }
	if req.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	note = strings.TrimSpace(note)
	teamNote = strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		hasRep := replacementID != nil && strings.TrimSpace(*replacementID) != ""
		hasNote := teamNote != ""
		if !hasRep && !hasNote { return LeaveRequest{}, ErrBranchOptionRequired }
		if hasRep && strings.TrimSpace(*replacementID) == req.EmployeeID {
			return LeaveRequest{}, ErrReplacementSelf
		}
		if hasRep { rep := strings.TrimSpace(*replacementID); next.ReplacementEmployeeID = &rep }
		next.TeamNote = teamNote
		next.Status = StatusApproved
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

- Memanggil Decide dengan DecisionApprove tanpa replacementID dan tanpa teamNote menghasilkan domain.ErrBranchOptionRequired.
- Memanggil Decide dengan DecisionApprove dan replacementID sama dengan req.EmployeeID menghasilkan domain.ErrReplacementSelf.
- Memanggil Decide dengan DecisionApprove serta minimal salah satu dari replacementID atau teamNote berhasil mengubah status menjadi StatusApproved dan menyimpan nilai replacementEmployeeID serta teamNote.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui application.Review untuk memvalidasi keberadaan pengganti dan memanggil Decide dengan opsi cabang

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui definisi input atau parameter method `Review`. Tambahkan tipe input `ReviewInput` atau parameter tambahan pada `Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string, replacementID *string, teamNote string) (domain.LeaveRequest, error)`. Jika `replacementID != nil && strings.TrimSpace(*replacementID) != ""`, periksa keberadaan karyawan pengganti melalui `s.Store.Employee(ctx, *replacementID)` (jika tidak ditemukan return error). Panggil `domain.Decide(req, reviewer, decision, note, replacementID, teamNote, s.Now())`, lalu panggil `s.Store.SaveDecision(ctx, decided, decision.Trace())`.

**Alasan:** Memastikan data penunjukan pengganti tugas dan catatan tim dari atasan divalidasi keberadaannya di database sebelum disimpan pada saat persetujuan cuti.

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

- Review mengembalikan error jika pengganti yang ditunjuk tidak ada di database.
- Review meneruskan replacementID dan teamNote ke domain.Decide.
- Review menyimpan data keputusan ke Store.SaveDecision dengan trace yang sesuai.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui payload request review dan mapping error pada HTTP handler

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Perbarui struct `reviewInput` di handler HTTP agar memiliki field `ReplacementEmployeeID *string `json:"replacementEmployeeId"`` dan `TeamNote string `json:"teamNote"``. Tambahkan entri mapping `failures` untuk error domain baru: `domain.ErrBranchOptionRequired` memetakan status `http.StatusBadRequest` dengan kode `"BRANCH_OPTION_REQUIRED"` ("Pilih pengganti, tulis catatan tim, atau keduanya."), dan `domain.ErrReplacementSelf` memetakan status `http.StatusBadRequest` dengan kode `"REPLACEMENT_SELF"` ("Pengganti tidak boleh diri sendiri."). Perbarui pemanggilan `h.Service.Review` di method `review` dengan argumen tambahan `in.ReplacementEmployeeID` dan `in.TeamNote`.

**Alasan:** Menyediakan endpoint HTTP yang menerima atribut penunjukan pengganti tugas dan catatan tim dari atasan serta memberikan respons kesalahan terstruktur sesuai kontrak REST API.

```go
type reviewInput struct {
	Note                  string  `json:"note"`
	ReplacementEmployeeID *string `json:"replacementEmployeeId"`
	TeamNote              string  `json:"teamNote"`
}

// Tambahkan pada slice failures:
// {domain.ErrBranchOptionRequired, http.StatusBadRequest, problem{"BRANCH_OPTION_REQUIRED", "Pilih pengganti, tulis catatan tim, atau keduanya."}},
// {domain.ErrReplacementSelf, http.StatusBadRequest, problem{"REPLACEMENT_SELF", "Pengganti tidak boleh diri sendiri."}},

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

- Request POST ke /leave-requests/{id}/approve tanpa replacementEmployeeId dan teamNote menghasilkan status HTTP 400 dengan error code BRANCH_OPTION_REQUIRED.
- Request POST ke /leave-requests/{id}/approve dengan replacementEmployeeId sama dengan employeeId pemohon menghasilkan HTTP 400 dengan error code REPLACEMENT_SELF.
- Request POST yang valid mengembalikan data LeaveRequest terbaru dengan status HTTP 200.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui client approveLeaveRequest dan tipe model LeaveRequest pada frontend

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 100%

Bergantung pada: S4, S5

Perbarui interface `LeaveRequest` pada `frontend/lib/api.ts` agar menyertakan field opsional `replacementEmployeeId?: string | null` dan `teamNote?: string`. Buat interface `ApproveInput` yang berisi `{ replacementEmployeeId?: string; teamNote?: string }`. Ubah signature `approveLeaveRequest(actorId: string, id: string, input?: ApproveInput): Promise<LeaveRequest>` agar mengirimkan payload JSON `input` pada body request POST ke `/leave-requests/${id}/approve`.

**Alasan:** Klien frontend memerlukan antarmuka pemanggilan API persetujuan cuti yang mendukung penunjukan pengganti tugas dan/atau penulisan catatan tim.

```ts
export interface ApproveLeaveInput {
  replacementEmployeeId?: string;
  teamNote?: string;
}

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "APPROVED" | "REJECTED";
  createdAt: string;
  replacementEmployeeId?: string | null;
  teamNote?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch */
export function approveLeaveRequest(actorId: string, id: string, input: ApproveLeaveInput = {}): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi approveLeaveRequest mengirimkan HTTP method POST ke endpoint /leave-requests/:id/approve dengan body berisi replacementEmployeeId dan teamNote jika diberikan.
- Tipe TypeScript LeaveRequest mencakup field replacementEmployeeId dan teamNote.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Tambah input pengganti tugas dan catatan tim pada panel review cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Perbarui komponen `LeaveReviewPanel` dan `ReviewItem` pada `frontend/features/leave/leave-review-panel.tsx`. Tambahkan props `employees: Employee[]` (atau oper dari workspace) ke `LeaveReviewPanel` dan `ReviewItem`. Di dalam `ReviewItem`, tambahkan state `replacementEmployeeId` (string) dan `teamNote` (string). Tambahkan dropdown/select untuk memilih karyawan pengganti (mengecualikan pemohon cuti `request.employeeId`) serta textarea/input untuk catatan tim. Pada fungsi handler persetujuan (`decide("approve")`), lakukan validasi sisi klien bahwa minimal salah satu dari pengganti atau catatan tim diisi. Panggil `approveLeaveRequest(actorId, request.id, { replacementEmployeeId: replacementEmployeeId || undefined, teamNote: teamNote.trim() })`.

**Alasan:** Sesuai keputusan analis pada C2, C4, dan C5 serta diagram alur baru (inclusive split setelah persetujuan), atasan yang menyetujui wajib menunjuk pengganti tugas, menulis catatan tim, atau keduanya sebelum permohonan dicatat sebagai disetujui.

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
  const eligibleReplacements = employees.filter((e) => e.id !== request.employeeId);

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "approve" && !replacementId && !teamNote.trim()) {
      setError("Pilih pengganti, tulis catatan tim, atau keduanya.");
      return;
    }
    setBusy(true);
    try {
      const decided = decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, { replacementEmployeeId: replacementId || undefined, teamNote: teamNote.trim() })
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

- Dropdown pengganti tugas menampilkan seluruh karyawan kecuali karyawan pemohon cuti.
- Validasi menolak persetujuan jika pengganti belum dipilih dan catatan tim kosong.
- Fungsi approveLeaveRequest dipanggil dengan replacementEmployeeId dan/atau teamNote yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S9. Teruskan daftar employees ke LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui pemanggilan `<LeaveReviewPanel ... />` di dalam `LeaveWorkspace` (`frontend/features/leave/leave-workspace.tsx`) dengan menambahkan prop `employees={employees}` sehingga komponen review dapat menampilkan opsi pilihan karyawan pengganti tugas.

**Alasan:** LeaveWorkspace sudah memuat data `employees: Employee[]` dari API saat inisialisasi, sehingga data tersebut dapat diteruskan ke LeaveReviewPanel tanpa request tambahan.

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

- LeaveReviewPanel menerima array employees dari LeaveWorkspace dan tidak menyebabkan error kompilasi TypeScript.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)

#### S10. Tampilkan pengganti tugas dan catatan tim pada LeaveList

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui komponen `LeaveList` di `frontend/features/leave/leave-list.tsx` untuk menampilkan informasi pengganti tugas (replacementEmployeeId atau nama bila tersedia) dan catatan tim (`team_note`) pada tabel riwayat dan status permintaan cuti.

**Alasan:** Sesuai keputusan analis pada C4 dan C5 serta diagram alur user task 'Lihat keputusan cuti', pemohon maupun atasan perlu melihat rincian hasil persetujuan yang mencakup pengganti tugas yang ditunjuk dan catatan untuk tim.

```tsx
              <table className="leave-table">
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
                      <td>{r.replacementEmployeeId || "—"}</td>
                      <td className="leave-muted">
                        {r.reviewNote || r.teamNote || "—"}
                        {r.teamNote && r.reviewNote && <span className="leave-team-note"> (Tim: {r.teamNote})</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
```

**Kriteria penerimaan:**

- Kolom pengganti menampilkan ID/nama pengganti jika ada, atau tanda hubung '—' jika kosong.
- Catatan penolakan atau catatan tim ditampilkan secara informatif di tabel permintaan cuti.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Tambahkan aturan styling untuk input approval dan rincian catatan tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10

Perbarui `frontend/features/leave/leave.css` dengan menambahkan style untuk input penunjukan pengganti (`.leave-review__approval-fields`), dropdown pilihan, serta gaya badge/teks catatan tim (`.leave-team-note`) agar konsisten dengan desain form dan tema kartu yang ada.

**Alasan:** Form review membutuhkan penataan elemen masukan baru (select pengganti dan textarea catatan tim) serta tampilan teks keterangan tim pada tabel.

```css
.leave-review__approval-fields {
  display: grid;
  gap: 8px;
  margin-top: 8px;
}

.leave-review__approval-fields label {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}

.leave-team-note {
  display: block;
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
}
```

**Kriteria penerimaan:**

- Elemen input pengganti dan catatan tim tersusun rapi dengan spasi standar tanpa overflow.
- Tampilan selaras dengan variabel warna dan tipografi global.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Tambah unit test domain untuk validasi percabangan inklusif persetujuan cuti

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestTraceFollowsTheBranch` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9

Perbarui backend/internal/leave/domain/leave_request_test.go dengan menambahkan unit test (misal TestDecideInclusiveBranches) untuk memvalidasi fungsi Decide saat approval: gagal dengan ErrBranchOptionRequired jika replacementID nil/kosong dan teamNote kosong, gagal dengan ErrReplacementSelf jika replacementID sama dengan pemohon, berhasil jika hanya replacementID diisi, berhasil jika hanya teamNote diisi, dan berhasil jika keduanya diisi.

**Alasan:** Sesuai keputusan analis untuk C2 (test.branches) dan catatan diagram BPMN bahwa atasan wajib memilih pengganti, catatan tim, atau keduanya (minimal salah satu).

```go
func TestDecideInclusiveBranches(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	repID := dimas.ID
	selfID := rina.ID

	// Tanpa pengganti dan tanpa catatan tim -> ErrBranchOptionRequired
	if _, err := Decide(req, budi, DecisionApprove, "", nil, "", now); !errors.Is(err, ErrBranchOptionRequired) {
		t.Fatalf("want ErrBranchOptionRequired, got %v", err)
	}
	// Pengganti diri sendiri -> ErrReplacementSelf
	if _, err := Decide(req, budi, DecisionApprove, "", &selfID, "", now); !errors.Is(err, ErrReplacementSelf) {
		t.Fatalf("want ErrReplacementSelf, got %v", err)
	}
	// Valid pengganti saja
	if got, err := Decide(req, budi, DecisionApprove, "", &repID, "", now); err != nil || *got.ReplacementEmployeeID != repID {
		t.Fatalf("want replacement %s, got %v (err: %v)", repID, got.ReplacementEmployeeID, err)
	}
	// Valid catatan tim saja
	if got, err := Decide(req, budi, DecisionApprove, "", nil, "Tolong backup", now); err != nil || got.TeamNote != "Tolong backup" {
		t.Fatalf("want team note, got %v (err: %v)", got.TeamNote, err)
	}
	// Valid keduanya
	if got, err := Decide(req, budi, DecisionApprove, "", &repID, "Tolong backup", now); err != nil || *got.ReplacementEmployeeID != repID || got.TeamNote != "Tolong backup" {
		t.Fatalf("want both replacement and team note, got err: %v", err)
	}
}
```

**Kriteria penerimaan:**

- `go test ./backend/internal/leave/domain/...` lolos dan memverifikasi seluruh variasi percabangan inklusif approval serta pencegahan replacement pemohon sendiri.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S13. Perbarui unit test service Review untuk penunjukan pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Perbarui fungsi TestReviewRecordsTheBranchTask dan/atau tambahkan subtest baru di backend/internal/leave/application/service_test.go untuk memverifikasi pemanggilan Review dengan argumen pengganti (replacementID) dan catatan tim (teamNote). Pastikan pengujian mencakup verifikasi error ketika replacementID adalah pemohon sendiri atau karyawan tidak ditemukan di store, serta verifikasi bahwa status APPROVED tersimpan dengan event trace yang sesuai.

**Alasan:** Memenuhi checklist test.flow untuk C4 dan C5 sesuai keputusan analis; memastikan alur application service memvalidasi pengganti dan menyimpan catatan tim dengan benar.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	repID := "e-dimas"
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	// Approve dengan pengganti dan catatan tim
	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "", &repID, "Handle sprint")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved || got.ReplacementEmployeeID == nil || *got.ReplacementEmployeeID != repID || got.TeamNote != "Handle sprint" {
		t.Fatalf("unexpected approved request: %+v", got)
	}

	// Verifikasi penolakan jika pengganti adalah diri sendiri
	selfID := "e-rina"
	created2, _ := svc.Submit(context.Background(), "e-rina", input)
	if _, err := svc.Review(context.Background(), "e-budi", created2.ID, domain.DecisionApprove, "", &selfID, ""); !errors.Is(err, domain.ErrReplacementSelf) {
		t.Fatalf("want ErrReplacementSelf, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- `go test ./backend/internal/leave/application/...` lolos dan memverifikasi transisi review dengan opsi penunjukan pengganti serta catatan tim.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S14. Perbarui pengujian handler HTTP saat submit lalu approve dengan opsi pengganti dan catatan tim

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Perbarui TestSubmitThenApprove di backend/internal/leave/adapter/http/handler_test.go agar payload request approval menyertakan replacementEmployeeId atau teamNote. Tambahkan kasus uji di TestErrorsMapToStatusAndCode untuk memverifikasi penolakan BRANCH_OPTION_REQUIRED (saat payload `{}`) dan REPLACEMENT_SELF (saat replacementEmployeeId sama dengan pemohon cuti). Perbarui juga TestDecidingTwiceIsAConflict agar request approve valid dengan opsi cabang.

**Alasan:** Sesuai checklist test.flow dan keputusan analis untuk C4 dan C5 guna memvalidasi response status 200 OK dan 400 Bad Request HTTP handler.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Payload approve wajib menyertakan replacementEmployeeId atau teamNote
	approvePayload := `{"replacementEmployeeId":"e-dimas","teamNote":"Catatan koordinasi tim"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approvePayload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- `go test ./backend/internal/leave/adapter/http/...` lolos dan memverifikasi endpoint approve dengan payload baru serta kode error BRANCH_OPTION_REQUIRED dan REPLACEMENT_SELF.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S15. Perbarui pengujian komponen LeaveReviewPanel untuk pemilihan pengganti tugas dan catatan tim

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Perbarui frontend/features/leave/leave-review-panel.test.tsx. Berikan props `employees` (Rina, Dimas, Budi) ke `<LeaveReviewPanel />`. Tambahkan test case untuk memverifikasi bahwa: 1) dropdown pengganti tidak menyertakan pemohon cuti (Rina), 2) jika atasan menekan 'Setujui' tanpa memilih pengganti maupun catatan tim, muncul pesan validasi error dan API tidak dipanggil, 3) jika atasan memilih pengganti 'Dimas' dan mengisi catatan tim, `approveLeaveRequest` dipanggil dengan payload `{ replacementEmployeeId: 'e-dimas', teamNote: '...' }`.

**Alasan:** Sesuai checklist test.ui untuk C4 dan C5 serta keputusan analis dalam memastikan UI menampilkan opsi pengganti dan mengirimkan payload yang sesuai saat di-approve.

```tsx
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  { id: "e-budi", name: "Budi", role: "MANAGER" },
];

it("validates branch options before approving and sends replacement/note", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={onDecided} />);

  // Klik setujui tanpa input pengganti/catatan -> error muncul
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByText("Pilih pengganti, tulis catatan tim, atau keduanya.")).toBeInTheDocument();
  expect(approve).not.toHaveBeenCalled();

  // Pilih pengganti dan tulis catatan tim
  await userEvent.selectOptions(screen.getByLabelText(/pengganti/i), "e-dimas");
  await userEvent.type(screen.getByLabelText(/catatan tim/i), "Backup task Rina");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
    replacementEmployeeId: "e-dimas",
    teamNote: "Backup task Rina",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- `npm test leave-review-panel.test.tsx` lolos tanpa error dan memastikan validasi input serta payload approval terkirim dengan benar.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: tidak berlaku (Perubahan C1 hanya menambahkan cabang luaran 'Disetujui' dari tugas 'Tinjau permintaan cuti' ke gateway pemecah/intermediate routing. Guard untuk status permintaan tetap memeriksa status SUBMITTED dan peran peninjau yang sudah ditangani pada implementasi Decide saat ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: tidak berlaku (Opsi tombol dan alur persetujuan 'Setujui' sudah ada di antarmuka review (LeaveReviewPanel) dan tidak berubah pada C1; penanganan form lanjutan seperti menunjuk pengganti atau catatan tim ditangani pada perencanaan perubahan aktivitas terkait (C2, C4, C5).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan yang diizinkan untuk menyetujui permintaan sudah ada di API (endpoint approve dan domain.DecisionApprove) dan tetap bernilai 'setujui' (approve).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: tidak berlaku (Logika evaluasi branch untuk keputusan 'setujui' sudah ada pada domain.Decide dan alur Review di service; routing lanjutan ke cabang inklusif dikelola dalam perubahan terkait (C2, C4, C5).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan (approve) sudah dicakup dalam handler_test.go dan service_test.go; verifikasi alur baru setelah persetujuan menjadi tanggung jawab perubahan C2, C4, dan C5.)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S12)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Opsi keputusan 'Setujui' tidak dihapus dari UI peninjauan; alur persetujuan tetap ada namun diarahkan ke percabangan penunjukan pengganti/catatan tim (C1/C2) bukan langsung ke pencatatan cuti disetujui.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' tidak ditolak atau dihilangkan dari API; perubahan C3 hanya memindahkan tujuan transisi persetujuan melalui alur perantara baru.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Proyek belum memiliki layer state terpisah, dan pembaruan guard transisi langsung ditangani pada perubahan pasangan C1/C2 yang menambahkan percabangan baru.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada data riwayat atau status yang perlu dimigrasi karena penghapusan cabang langsung ini digantikan oleh cabang baru dalam edisi proses yang sama.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian cabang baru dan pengalihan alur persetujuan direncanakan bersama implementasi perubahan terkait C1, C2, C4, dan C5.)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-021` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-021` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-021` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S13, S14)
- `ACTIVITY_ADDED:LV-021` `test.ui`: ditangani (S15)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-022` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-022` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-022` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-022` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S13, S14)
- `ACTIVITY_ADDED:LV-022` `test.ui`: ditangani (S15)

## Asumsi

- Perubahan C1 merepresentasikan penyambungan kembali edge 'Disetujui' dari tugas peninjauan ke gateway pemisah perantara (GW-LV-PILIH-SPLIT) tanpa mengubah nilai payload dasar keputusan approve pada API.
- Evaluasi kondisi percabangan inklusif (ada_pengganti dan ada_catatan_tim) ditentukan langsung oleh atasan saat mengambil tindakan persetujuan pada tahap peninjauan cuti.
- Penghapusan transisi langsung dari 'Tinjau permintaan cuti' ke 'Catat cuti disetujui' merupakan refactoring alur yang digantikan secara bersamaan oleh penambahan cabang C1 dan gateway C2.
- Daftar karyawan untuk dipilih sebagai pengganti tugas dapat diambil melalui fungsi/endpoint karyawan yang sudah ada di sistem.
- Tugas penunjukan pengganti tugas dilakukan langsung bersamaan saat formulir persetujuan diproses oleh atasan.
- Tugas 'Tulis catatan untuk tim' dapat diselesaikan bersamaan dalam form persetujuan (approve) di LeaveReviewPanel oleh Atasan yang sama saat memilih persetujuan.
- Catatan untuk tim disimpan pada kolom baru team_note di tabel leave_requests.

## Risiko

- Apakah penunjukan pengganti tugas (replacement_employee_id) memerlukan konfirmasi/persetujuan eksplisit dari karyawan pengganti tersebut sebelum cuti disahkan, atau cukup dicatat oleh atasan?
- Apakah validasi 'paling tidak salah satu' antara pengganti tugas atau catatan tim diperiksa pada tingkat database constraint CHECK atau hanya divalidasi pada business usecase layer?
- Apakah karyawan pengganti yang dipilih wajib berada dalam departemen atau tim yang sama dengan pemohon, atau boleh dari departemen manapun selama bukan pemohon itu sendiri?
- Apakah terdapat batas karakter maksimum untuk team_note (catatan untuk tim) seperti halnya batas karakter pada reason pengajuan cuti?
- Aktivitas LV-021 ('Tunjuk pengganti tugas') dan LV-022 ('Tulis catatan untuk tim') dieksekusi oleh Atasan yang sama secara inline pada form persetujuan (tidak memiliki status perantara tersendiri dalam database), sehingga dokumen langsung bertransisi dari 'SUBMITTED' menuju 'APPROVED'. Jika di masa depan kedua aktivitas ini didelegasikan ke aktor berbeda atau dijalankan secara asinkron terpisah, skema status dokumen perlu diperluas dengan status tunggu (misal: 'PENDING_HANDOVER' atau 'PENDING_NOTES').
- Jika data karyawan pengganti tidak lengkap atau dihapus dari sistem, validasi foreign key atau pengecekan ID di database/service dapat menggagalkan proses persetujuan cuti.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::reviewInput`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 115386 tokens · 114 s
