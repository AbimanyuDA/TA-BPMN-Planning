# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_replacement_and_team_note.up.sql

Buat migrasi skema untuk mencatat pengganti tugas dan catatan tim

Tambahkan kolom replacement_employee_id (merujuk ke tabel employees) dan team_note (teks default kosong) ke tabel leave_requests. Berikan constraint CHECK untuk memastikan ketika cuti disetujui (status = 'APPROVED'), atasan harus menunjuk pengganti atau menulis catatan tim (atau keduanya), serta memastikan pengganti bukan pemohon cuti itu sendiri.

- Kolom replacement_employee_id dan team_note berhasil ditambahkan ke tabel leave_requests.
- Permintaan cuti dengan status 'APPROVED' gagal disimpan jika replacement_employee_id bernilai NULL dan team_note kosong.
- Permintaan cuti gagal disimpan jika replacement_employee_id sama dengan employee_id.

```sql
ALTER TABLE leave_requests
    ADD COLUMN replacement_employee_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests
    ADD CONSTRAINT check_replacement_not_self
        CHECK (replacement_employee_id IS NULL OR replacement_employee_id <> employee_id),
    ADD CONSTRAINT check_approved_requires_replacement_or_team_note
        CHECK (
            status <> 'APPROVED' OR
            replacement_employee_id IS NOT NULL OR
            team_note <> ''
        );
```

## S2 [db] CREATE backend/migrations/000003_add_replacement_and_team_note.down.sql

Buat migrasi rollback untuk kolom pengganti tugas dan catatan tim

Hapus constraint dan kolom replacement_employee_id serta team_note dari tabel leave_requests.

- Migrasi rollback berhasil dijalankan tanpa error.
- Kolom replacement_employee_id dan team_note terhapus dari leave_requests.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_approved_requires_replacement_or_team_note,
    DROP CONSTRAINT IF EXISTS check_replacement_not_self,
    DROP COLUMN IF EXISTS replacement_employee_id,
    DROP COLUMN IF EXISTS team_note;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui kueri SQL di Store untuk membaca dan memperbarui kolom pengganti dan catatan tim

Perbarui operasi database (misalnya query SELECT saat get/list dan UPDATE saat review/approval) untuk membaca dan memperbarui replacement_employee_id serta team_note pada entitas leave_requests.

- Metode Store dapat menyimpan replacement_employee_id dan team_note saat persetujuan cuti.
- Metode pembacaan (Get/Find) memetakan replacement_employee_id dan team_note ke struct domain.

```go
// Pada query update review/persetujuan:
_, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $1, reviewer_id = $2, review_note = $3,
    replacement_employee_id = $4, team_note = $5, decided_at = $6
WHERE id = $7
`, req.Status, req.ReviewerID, req.ReviewNote, req.ReplacementEmployeeID, req.TeamNote, req.DecidedAt, req.ID)
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · ApproveInput

Tambahkan entitas validasi persetujuan cuti dan aturan pengganti serta catatan tim

Perbarui domain leave_request untuk memodelkan percabangan inklusif GW-LV-PILIH-SPLIT, LV-021, dan LV-022. Buat struct ApproveInput (atau parameter pada fungsi approval/ApplyDecision) yang menampung ReplacementID dan TeamNotes. Tambahkan validasi sesuai catatan BPMN: saat menyetujui, atasan harus menunjuk pengganti (bukan pemohon sendiri), menulis catatan tim, atau keduanya (paling tidak salah satu). Tambahkan konstanta trace LV-021 dan LV-022 atau simpan data tersebut ke entitas LeaveRequest.

- Pengesahan cuti (approve) gagal jika pengganti dan catatan tim sama-sama kosong.
- Pengesahan cuti (approve) gagal jika ReplacementID sama dengan EmployeeID pemohon.
- Pengesahan cuti berhasil jika setidaknya salah satu dari ReplacementID atau TeamNotes diisi dengan benar.

```go
var (
	ErrApprovalDetailsRequired = errors.New("approval requires replacement, team notes, or both")
	ErrReplacementSelf         = errors.New("replacement cannot be the applicant")
)

type ApprovalDetails struct {
	ReplacementID string
	TeamNotes     string
}

func (d ApprovalDetails) Validate(applicantID string) error {
	replacement := strings.TrimSpace(d.ReplacementID)
	notes := strings.TrimSpace(d.TeamNotes)
	if replacement == "" && notes == "" {
		return ErrApprovalDetailsRequired
	}
	if replacement != "" && replacement == applicantID {
		return ErrReplacementSelf
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Approve

Sesuaikan use case approve pada application Service

Perbarui input struct approval (misal ApproveInput) dan method approve di Service agar menerima replacement_id dan team_notes, lalu memvalidasi aturan domain sebelum memperbarui data pengajuan cuti dan mencatat trace event.

- Method Service.Approve menerima ApproveInput dengan ReplacementID dan TeamNotes.
- Mengembalikan error jika validasi domain pada ApprovalDetails gagal.

```go
type ApproveInput struct {
	Note          string `json:"note"`
	ReplacementID string `json:"replacement_id"`
	TeamNotes     string `json:"team_notes"`
}

func (s Service) Approve(ctx context.Context, actorID, requestID string, in ApproveInput) (domain.LeaveRequest, error) {
	// ambil actor dan request, pastikan otorisasi
	details := domain.ApprovalDetails{
		ReplacementID: in.ReplacementID,
		TeamNotes:     in.TeamNotes,
	}
	// validasi details terhadap pemohon dan update status
	return s.Store.Approve(ctx, requestID, in.Note, details)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · approve

Perbarui HTTP handler approve dan mapping error

Modifikasi fungsi approve atau review handler untuk men-decode payload JSON yang memuat replacement_id dan team_notes ke dalam input struct application. Daftarkan pemetaan error domain baru (ErrApprovalDetailsRequired, ErrReplacementSelf) ke HTTP status bad request pada daftar failures.

- Endpoint POST /api/v1/leave-requests/{id}/approve menerima JSON dengan field replacement_id dan team_notes.
- Endpoint mengembalikan HTTP 400 Bad Request jika replacement_id dan team_notes tidak memenuhi aturan bisnis.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	var in application.ApproveInput
	if !decode(w, r, &in) {
		return
	}
	id := r.PathValue("id")
	res, err := h.Service.Approve(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · approveLeaveRequest

Perbarui fungsi API client approveLeaveRequest

Perbarui fungsi pemanggilan API approve di frontend agar menyertakan parameter opsional replacementId dan teamNotes pada body request pengesahan cuti.

- Fungsi approveLeaveRequest mengirim payload JSON berisi replacement_id dan/atau team_notes ke backend.

```ts
export interface ApproveLeaveRequestPayload {
  note?: string;
  replacement_id?: string;
  team_notes?: string;
}

export async function approveLeaveRequest(id: string, payload: ApproveLeaveRequestPayload): Promise<LeaveRequest> {
  return fetchApi(`/api/v1/leave-requests/${id}/approve`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Terima data daftar karyawan pada LeaveReviewPanel dan teruskan ke ReviewItem

Perbarui interface LeaveReviewPanelProps untuk menerima properti `employees: Employee[]` dan teruskan daftar ini ke setiap komponen `ReviewItem`. Filter kandidat pengganti agar tidak menyertakan pemohon sebelum diteruskan jika diperlukan, atau teruskan seluruh daftar untuk difilter pada item.

- LeaveReviewPanel menerima properti `employees` bertipe `Employee[]`.
- Komponen merender ReviewItem dengan menyertakan prop `employees`.

```tsx
interface LeaveReviewPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onDecided: (decided: LeaveRequest) => void;
}

export function LeaveReviewPanel({ actorId, requests, employees, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => r.status === "SUBMITTED" && r.employeeId !== actorId);
  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Menunggu keputusan Anda</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((request) => (
            <ReviewItem key={request.id} actorId={actorId} request={request} employees={employees} onDecided={onDecided} />
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Kirim daftar karyawan ke LeaveReviewPanel dari workspace

Modifikasi pemanggilan komponen `LeaveReviewPanel` di dalam `LeaveWorkspace` agar meneruskan state `employees` yang sudah dimuat dari `listEmployees()`.

- Properti `employees` diteruskan ke `LeaveReviewPanel` pada render cabang manager di LeaveWorkspace.

```tsx
<LeaveReviewPanel
  actorId={actorId}
  requests={requests}
  employees={employees}
  onDecided={reload}
/>
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambahkan form penunjukan pengganti tugas dan catatan tim pada persetujuan cuti

Tambahkan input dropdown untuk memilih pengganti tugas (`replacementId`) dan input teks untuk catatan tim (`teamNote`). Validasi aturan gateway GW-LV-PILIH-SPLIT dan NOTE-GW-LV-PILIH-SPLIT saat menyetujui: atasan harus menunjuk pengganti tugas, menulis catatan tim, atau keduanya (minimal salah satu). Pastikan pemohon cuti tidak dapat dipilih sebagai pengganti tugas (NOTE-LV-021). Panggil `approveLeaveRequest` dengan payload pengganti tugas dan/atau catatan tim.

- Pemberian persetujuan tanpa pengganti tugas dan tanpa catatan tim menampilkan pesan validasi error.
- Dropdown pengganti tugas tidak menampilkan pemohon cuti.
- Persetujuan berhasil dikirim jika minimal salah satu dari pengganti tugas atau catatan tim terisi.

```tsx
function ReviewItem({ actorId, request, employees, onDecided }: ReviewItemProps) {
  const [note, setNote] = useState("");
  const [replacementId, setReplacementId] = useState("");
  const [teamNote, setTeamNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const candidateReplacements = employees.filter((e) => e.id !== request.employeeId);

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "approve" && !replacementId && teamNote.trim() === "") {
      setError("Pilih pengganti tugas, tulis catatan untuk tim, atau keduanya saat menyetujui.");
      return;
    }
    setBusy(true);
    try {
      const decided = decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, { replacementId: replacementId || undefined, teamNote: teamNote.trim() || undefined })
        : await rejectLeaveRequest(actorId, request.id, note);
      onDecided(decided);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
    } finally {
      setBusy(false);
    }
  }
  // ... JSX render dropdown replacementId dan textarea teamNote dalam form review ...
```

## S11 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan kolom pengganti tugas dan catatan tim pada tabel permintaan cuti

Perbarui tabel riwayat cuti di `LeaveList` untuk menampilkan informasi pengganti tugas (`replacementName`) dan catatan tim (`teamNote`) yang diisi oleh atasan saat menyetujui permohonan cuti.

- Tabel memiliki kolom untuk menampilkan nama pengganti tugas dan catatan tim.
- Jika data kosong, menampilkan strip '—'.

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
      <td className="leave-muted">{r.replacementName || "—"}</td>
      <td className="leave-muted">{r.teamNote || "—"}</td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

## S12 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan styling untuk form penunjukan pengganti tugas dan catatan tim pada panel review

Tambahkan class CSS `.leave-review__approval-fields` atau perluas styling field pada `.leave-review__item` untuk menata input select pengganti dan textarea catatan tim agar rapi dan konsisten dengan komponen form lainnya.

- Class CSS `.leave-review__approval-fields` terdefinisi di `leave.css`.
- Input select dan textarea baru tampil selaras dengan input form yang sudah ada.

```css
.leave-review__approval-fields {
  display: grid;
  gap: 12px;
  margin-top: 4px;
  padding: 12px;
  background: var(--color-surface-subtle, #fafafa);
  border-radius: 8px;
  border: 1px solid var(--color-line);
}

.leave-review__approval-fields label {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
  font-weight: 500;
}
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestApproveConditions

Perbarui unit test domain untuk validasi persetujuan cuti dengan pengganti dan catatan tim

Tambahkan skenario pengujian pada fungsi Decide domain untuk kasus persetujuan (DecisionApprove): memastikan minimal salah satu antara pengganti tugas atau catatan tim terisi (inclusive gateway GW-LV-PILIH-SPLIT), pengganti tidak boleh pemohon sendiri (NOTE-LV-021), dan sukses jika diisi pengganti, catatan tim, atau keduanya.

- `go test ./backend/internal/leave/domain/...` berjalan sukses.
- Error terjadi jika atasan menyetujui tanpa pengganti dan tanpa catatan tim.
- Error terjadi jika ID pengganti sama dengan ID pemohon cuti.

```go
func TestApproveValidation(t *testing.T) {
	// pengganti tidak boleh pemohon sendiri
	if _, err := Decide(pending, budi, DecisionApprove, "", pending.EmployeeID, "catatan", now); !errors.Is(err, ErrReplacementSelf) {
		t.Fatalf("want ErrReplacementSelf, got %v", err)
	}
	// minimal salah satu diisi: jika keduanya kosong harus error
	if _, err := Decide(pending, budi, DecisionApprove, "", "", "", now); !errors.Is(err, ErrApprovalConditionRequired) {
		t.Fatalf("want ErrApprovalConditionRequired, got %v", err)
	}
	// sukses jika diisi pengganti saja, catatan saja, atau keduanya
	got, err := Decide(pending, budi, DecisionApprove, "", "e-siti", "", now)
	if err != nil || got.Status != StatusApproved || got.ReplacementEmployeeID != "e-siti" {
		t.Fatalf("unexpected result: %+v, %v", got, err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/application/service_test.go · TestReviewRecordsTheBranchTask

Perbarui pengujian application service untuk pencatatan event persetujuan

Perbarui TestReviewRecordsTheBranchTask dan kasus uji review cuti di application service agar meneruskan parameter pengganti tugas (replacementID) dan catatan tim (teamNote). Verifikasi bahwa pemanggilan review dengan approval mencatat trace event yang sesuai.

- `go test ./backend/internal/leave/application/...` berjalan sukses.
- Pemanggilan Review dengan approval yang menyertakan data pengganti dan catatan tim tersimpan dengan benar di store.

```go
func TestReviewApprovalWithReplacementAndTeamNote(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "", "e-siti", "Tolong backup ya")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("expected status approved, got %s", got.Status)
	}
	if len(store.Log) < 2 || store.Log[1].Trace != domain.TraceApprove {
		t.Fatalf("unexpected trace log: %+v", store.Log)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui HTTP handler test untuk endpoint persetujuan cuti

Perbarui TestSubmitThenApprove pada handler HTTP agar payload POST ke `/api/v1/leave-requests/{id}/approve` mengirimkan atribut pengganti (`replacement_employee_id`) dan/atau catatan untuk tim (`team_note`), serta pastikan mengembalikan status 200 OK dan status APPROVED.

- `go test ./backend/internal/leave/adapter/http/...` lolos pengujian.
- Request approve dengan payload JSON yang memuat pengganti tugas dan catatan tim menghasilkan status HTTP 200 OK dan status permintaan APPROVED.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	approvePayload := `{"replacement_employee_id":"e-siti","team_note":"Mohon bantuan backup"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approvePayload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

## Risiko

- Apakah catatan untuk tim (team_note) memiliki batas panjang karakter tertentu sebagaimana reason (1-500 karakter) atau review_note?
- Apakah karyawan pengganti (replacement_employee_id) harus memiliki role 'employee' saja atau manajer juga dapat ditunjuk sebagai pengganti?
- Apakah pengganti tugas yang ditunjuk harus berasal dari unit kerja/departemen yang sama dengan pemohon, atau diperbolehkan siapa saja asalkan bukan pemohon?
- Apakah ada batasan panjang karakter maksimum untuk 'catatan untuk tim' (team_notes)?
- Apakah atasan boleh mengubah atau memilih dirinya sendiri sebagai pengganti tugas karyawan pemohon? BPMN hanya menyatakan 'Pengganti adalah karyawan lain, bukan pemohon', namun tidak menjelaskan apakah atasan diperbolehkan menjadi pengganti.
- Apakah daftar karyawan yang valid untuk ditunjuk sebagai pengganti tugas dibatasi pada departemen/tim yang sama, atau semua karyawan aktif dalam organisasi dapat dipilih (BPMN hanya menyatakan bukan pemohon sendiri)?
- Apakah terdapat batasan panjang karakter maksimum untuk teks 'catatan untuk tim' (LV-022) sebagaimana review note pada penolakan cuti?
