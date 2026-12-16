# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_handover_and_team_notes.up.sql

Tambah kolom delegate_id dan team_note serta constraint pendukung pada leave_requests

Buat migrasi baru untuk menambahkan kolom delegate_id (merujuk ke tabel employees) dan team_note pada tabel leave_requests, serta tambahkan constraint agar saat status 'APPROVED', minimal salah satu dari delegate_id atau team_note harus terisi, dan delegate_id tidak boleh sama dengan employee_id pemohon.

- Kolom delegate_id dan team_note berhasil ditambahkan ke leave_requests.
- Percobaan menyimpan permintaan dengan status 'APPROVED' tanpa delegate_id dan tanpa team_note menghasilkan error check constraint violation.
- Percobaan menyimpan permintaan dengan status 'APPROVED' di mana delegate_id sama dengan employee_id menghasilkan error check constraint violation.
- Permintaan dengan status 'APPROVED' dengan salah satu atau kedua kolom terisi berhasil disimpan.

```sql
ALTER TABLE leave_requests
    ADD COLUMN delegate_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_delegate_not_requester CHECK (delegate_id IS NULL OR delegate_id <> employee_id),
    ADD CONSTRAINT check_approved_handover CHECK (
        status <> 'APPROVED' OR (delegate_id IS NOT NULL OR team_note <> '')
    );
```

## S2 [db] CREATE backend/migrations/000003_handover_and_team_notes.down.sql

Hapus kolom delegate_id dan team_note dari leave_requests

Buat migrasi down untuk menghapus kolom delegate_id, team_note beserta constraint yang dibuat pada migrasi up.

- Migrasi rollback 000003_handover_and_team_notes.down.sql berjalan tanpa error dan mengembalikan skema leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_approved_handover,
    DROP CONSTRAINT IF EXISTS check_delegate_not_requester,
    DROP COLUMN IF EXISTS delegate_id,
    DROP COLUMN IF EXISTS team_note;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui pemindaian dan penyimpanan data leave request dengan field delegate_id dan team_note

Sesuaikan query select, update (review/approval), dan scan pada store postgres agar menyertakan kolom delegate_id dan team_note ke dalam struct domain LeaveRequest.

- Fungsi update approval di Store dapat menyimpan delegate_id dan team_note.
- Query pembacaan leave request memetakan delegate_id dan team_note ke struct domain.

```go
// In review/approval query or scan helpers in store.go:
// UPDATE leave_requests SET status = $1, reviewer_id = $2, review_note = $3, delegate_id = $4, team_note = $5, decided_at = $6 WHERE id = $7
_, err := tx.Exec(ctx, `
	UPDATE leave_requests
	SET status = $1, reviewer_id = $2, review_note = $3, delegate_id = $4, team_note = $5, decided_at = $6
	WHERE id = $7`,
	req.Status, req.ReviewerID, req.ReviewNote, req.DelegateID, req.TeamNote, req.DecidedAt, req.ID,
)
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · Approve

Tambah validasi penunjukan pengganti dan catatan tim pada domain review

Perbarui model dan aturan domain saat atasan menyetujui pengajuan cuti sesuai inclusive gateway GW-LV-PILIH-SPLIT dan tugas LV-021/LV-022: atasan wajib menunjuk pengganti tugas, menulis catatan untuk tim, atau keduanya (minimal salah satu). Pengganti tugas tidak boleh sama dengan pemohon cuti (NOTE-LV-021).

- Menyetujui cuti tanpa pengganti tugas dan tanpa catatan tim menghasilkan ErrApprovalChoiceRequired.
- Menunjuk pemohon sendiri sebagai pengganti menghasilkan ErrReplacementSelf.
- Menyetujui cuti dengan pengganti valid, catatan tim, atau keduanya berhasil divalidasi.

```go
var (
	ErrApprovalChoiceRequired = errors.New("pengganti tugas atau catatan tim wajib diisi")
	ErrReplacementSelf        = errors.New("pengganti tidak boleh pemohon")
)

type ApprovalDetails struct {
	ReplacementID string
	TeamNotes     string
}

func (r LeaveRequest) ValidateApproval(actor Employee, details ApprovalDetails) error {
	replacement := strings.TrimSpace(details.ReplacementID)
	notes := strings.TrimSpace(details.TeamNotes)
	if replacement == "" && notes == "" {
		return ErrApprovalChoiceRequired
	}
	if replacement != "" && replacement == r.EmployeeID {
		return ErrReplacementSelf
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Approve

Perbarui application service untuk menangani persetujuan dengan rincian approval

Perbarui DTO ReviewInput / ApproveInput dan method pada application.Service untuk menerima ReplacementID dan TeamNotes, memanggil validasi domain, dan menyimpannya ke persistence store.

- Service.Approve mengembalikan error jika validasi domain ApprovalDetails gagal.
- Data pengganti dan catatan tim diteruskan ke Store untuk disimpan bersama trace BPMN LV-003.

```go
type ApproveInput struct {
	Note          string `json:"note"`
	ReplacementID string `json:"replacement_id"`
	TeamNotes     string `json:"team_notes"`
}

func (s Service) Approve(ctx context.Context, actorID, requestID string, in ApproveInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.ValidateApproval(actor, domain.ApprovalDetails{
		ReplacementID: in.ReplacementID,
		TeamNotes:     in.TeamNotes,
	}); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Approve(ctx, requestID, actor, in.Note, in.ReplacementID, in.TeamNotes, domain.TraceApprove)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · approve

Perbarui endpoint POST /api/v1/leave-requests/{id}/approve untuk membaca rincian approval

Sesuaikan handler `approve` untuk mendekode body JSON yang memuat `replacement_id` dan `team_notes`, meneruskannya ke application service, serta mendaftarkan pemetaan error baru pada fungsi fail/failures.

- Permintaan approve dengan body JSON valid berhasil didekode dan diproses.
- Error validasi pengganti atau catatan tim menghasilkan respons HTTP 400 dengan pesan problem yang sesuai.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.ApproveInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.Approve(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · approveLeaveRequest

Perbarui fungsi API client frontend untuk menyertakan replacementId dan teamNotes

Perbarui interface payload fungsi approval cuti di API client agar mengirimkan `replacement_id` dan `team_notes` ke endpoint approve.

- Fungsi approveLeaveRequest mengirimkan replacement_id dan team_notes di dalam body HTTP POST.
- TypeScript build pada API client frontend berhasil tanpa error tipe.

```ts
export interface ApproveLeaveRequestPayload {
  note?: string;
  replacement_id?: string;
  team_notes?: string;
}

export async function approveLeaveRequest(id: string, payload: ApproveLeaveRequestPayload): Promise<LeaveRequest> {
  return request(`/api/v1/leave-requests/${id}/approve`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui form peninjauan cuti untuk mendukung penunjukan pengganti tugas dan catatan tim

Sesuaikan `LeaveReviewPanel` dan `ReviewItem` agar menerima daftar `employees`. Pada saat atasan ingin menyetujui permintaan, sediakan input untuk memilih karyawan pengganti (tidak boleh pemohon) dan/atau textarea catatan untuk tim. Berikan validasi sisi klien bahwa saat menyetujui, atasan harus mengisi minimal salah satu: pengganti tugas atau catatan tim.

- Dropdown pengganti tugas hanya menampilkan karyawan selain pemohon cuti.
- Menekan tombol setujui tanpa memilih pengganti dan tanpa mengisi catatan tim menampilkan pesan validasi error.
- Atasan dapat menyetujui jika memilih pengganti saja, mengisi catatan tim saja, atau keduanya.

```tsx
export function LeaveReviewPanel({ actorId, requests, employees = [], onDecided }: LeaveReviewPanelProps & { employees?: Employee[] }) {
  // pass employees to ReviewItem
}

function ReviewItem({ actorId, request, employees, onDecided }: ReviewItemProps) {
  const [substituteId, setSubstituteId] = useState("");
  const [teamNote, setTeamNote] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const eligibleEmployees = employees.filter((e) => e.id !== request.employeeId);

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "approve" && !substituteId && teamNote.trim() === "") {
      setError("Pilih pengganti tugas atau tulis catatan tim (minimal salah satu).");
      return;
    }
    setBusy(true);
    try {
      const decided = decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, { substituteId: substituteId || undefined, teamNote: teamNote.trim() || undefined })
        : await rejectLeaveRequest(actorId, request.id, note);
      onDecided(decided);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
    } finally { setBusy(false); }
  }
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan data daftar karyawan ke LeaveReviewPanel

Modifikasi `LeaveWorkspace` untuk mengoper prop `employees` ke komponen `LeaveReviewPanel` sehingga atasan dapat memilih pengganti cuti dari daftar karyawan.

- `LeaveReviewPanel` menerima prop `employees` yang diambil dari state `LeaveWorkspace`.
- Komponen tidak memicu crash atau re-render loop saat memuat daftar karyawan.

```tsx
<LeaveReviewPanel
  actorId={actorId}
  requests={requests}
  employees={employees}
  onDecided={reload}
/>
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi pengganti dan catatan tim pada daftar permintaan cuti

Tambahkan kolom atau rincian keterangan pada tabel `LeaveList` untuk menampilkan informasi pengganti tugas (`substituteName`) dan catatan untuk tim (`teamNote`) jika pengajuan telah disetujui.

- Kolom pengganti menampilkan nama karyawan pengganti bila ada, atau tanda hubung em dash bila kosong.
- Catatan peninjauan atau catatan tim ditampilkan secara informatif di kolom catatan.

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
      <td className="leave-muted">{r.substituteName || "—"}</td>
      <td className="leave-muted">{r.teamNote || r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

## S11 [style] MODIFY frontend/features/leave/leave.css · .leave-review__approval-fields

Tambahkan styling untuk input penunjukan pengganti dan catatan tim

Tambahkan kelas styling pendukung di `leave.css` untuk field penunjukan pengganti (`select`) dan catatan tim (`textarea`) dalam kontainer persetujuan review agar konsisten dengan gaya elemen form lainnya.

- Form input persetujuan memiliki jarak dan padding yang proporsional sesuai design token.
- Label dan kontrol input di dalamnya tampil serasi dengan form lainnya.

```css
.leave-review__approval-fields {
  display: grid;
  gap: 12px;
  margin-top: 8px;
  padding: 12px;
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: 6px;
}

.leave-review__approval-fields label {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestDecideApprovalRequirements

Perbarui unit test domain untuk validasi persetujuan cuti dengan pengganti dan catatan tim

Sesuaikan pengujian fungsi Decide saat atasan memberikan persetujuan (DecisionApprove). Tambahkan skenario pengujian: (1) gagal jika tidak ada pengganti maupun catatan tim (NOTE-GW-LV-PILIH-SPLIT), (2) gagal jika pengganti yang ditunjuk adalah pemohon sendiri (NOTE-LV-021), (3) berhasil jika hanya menunjuk pengganti, (4) berhasil jika hanya menulis catatan tim, dan (5) berhasil jika menunjuk pengganti sekaligus menulis catatan tim.

- Unit test domain memverifikasi penolakan persetujuan cuti jika tidak ada handoverID maupun teamNote.
- Unit test domain memverifikasi penolakan jika handoverID sama dengan EmployeeID pemohon.
- Unit test domain berhasil memverifikasi persetujuan jika handoverID atau teamNote (atau keduanya) diisi.

```go
func TestApproveRequirements(t *testing.T) {
	// minimal salah satu: pengganti atau catatan tim
	_, err := Decide(pending, budi, DecisionApprove, "", "", "", now)
	if !errors.Is(err, ErrApprovalDetailRequired) {
		t.Fatalf("want ErrApprovalDetailRequired, got %v", err)
	}
	// pengganti tidak boleh pemohon sendiri
	_, err = Decide(pending, budi, DecisionApprove, "", pending.EmployeeID, "", now)
	if !errors.Is(err, ErrSelfHandoverForbidden) {
		t.Fatalf("want ErrSelfHandoverForbidden, got %v", err)
	}
	// valid dengan pengganti saja
	got, err := Decide(pending, budi, DecisionApprove, "", "e-siti", "", now)
	if err != nil || got.Status != StatusApproved || got.HandoverID != "e-siti" {
		t.Fatalf("unexpected approve with handover: %+v, %v", got, err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestReviewRecordsTheBranchTask

Perbarui unit test service aplikasi untuk alur approve dan pencatatan audit log trace

Perbarui pengujian Review pada application service untuk menyesuaikan parameter persetujuan yang baru (handoverID dan teamNote). Pastikan pengujian memverifikasi bahwa ketika persetujuan menyertakan pengganti dan/atau catatan tim, log audit mencatat trace event LV-021, LV-022, atau LV-003 sesuai alur yang dieksekusi.

- `go test ./backend/internal/leave/application/...` berjalan sukses tanpa error.
- Service Review berhasil memproses persetujuan dengan input handoverID dan teamNote.
- Trace log di store memuat event persetujuan yang sesuai.

```go
func TestReviewApprovalRecordsTraces(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, ReviewInput{
		Decision:   domain.DecisionApprove,
		HandoverID: "e-siti",
		TeamNote:   "Mohon bantu backup",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("want APPROVED, got %v", got.Status)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui pengujian HTTP handler endpoint persetujuan cuti

Perbarui request payload pada pengujian TestSubmitThenApprove di handler_test.go agar menyertakan data pengganti (`handover_id`) atau catatan untuk tim (`team_note`), serta tambahkan pengujian untuk validasi 400 Bad Request jika persetujuan tidak menyertakan keduanya.

- `go test ./backend/internal/leave/adapter/http/...` lulus pengujian.
- Endpoint approve mengembalikan status HTTP 200 saat payload memuat handover_id/team_note yang valid.
- Endpoint approve menolak dengan HTTP 400 saat payload kosong tanpa handover_id maupun team_note.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	payload := `{"handover_id":"e-siti","team_note":"Catatan tim"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", payload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

## Risiko

- Apakah ada batasan panjang karakter maksimum untuk team_note seperti halnya review_note atau reason?
- Apakah pengganti (delegate) harus memiliki peran tertentu (misalnya sesama 'employee') atau karyawan aktif mana pun selain pemohon?
- Apakah karyawan yang ditunjuk sebagai pengganti tugas (LV-021) harus diverifikasi ketersediaannya (misal sedang tidak cuti atau aktif) selain aturan bahwa ia bukan pemohon?
- Apakah catatan penolakan dan catatan tim disimpan dalam atribut terpisah pada model backend, atau disatukan ke dalam reviewNote?
- Apakah nama pengganti tugas (substituteName) langsung dikembalikan oleh API atau UI perlu melakukan lookup dari daftar karyawan (employees) berdasarkan substituteId?
- Format payload HTTP (nama atribut JSON: misalnya camelCase vs snake_case untuk handoverId dan teamNote) harus dipastikan konsisten antara layer HTTP handler dan client frontend.
