# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_add_substitute_and_team_note.up.sql

Buat migrasi untuk menambahkan kolom substitute_id dan team_note

Tambahkan file migrasi up baru `000003_add_substitute_and_team_note.up.sql` yang menambahkan kolom `substitute_id` (foreign key ke employees) dan `team_note` ke tabel `leave_requests`. Tambahkan constraint bahwa substitute_id tidak boleh sama dengan employee_id, serta saat status APPROVED, minimal salah satu dari substitute_id atau team_note harus terisi sesuai aturan gateway inklusif.

- Migrasi 000003_add_substitute_and_team_note.up.sql berhasil dieksekusi pada database PostgreSQL.
- Kolom substitute_id dan team_note ada pada tabel leave_requests.
- Percobaan menyimpan permintaan cuti berstatus APPROVED tanpa substitute_id dan tanpa team_note menghasilkan pelanggaran constraint chk_leave_requests_approval_details.
- Percobaan menetapkan substitute_id yang sama dengan employee_id ditolak oleh chk_leave_requests_substitute.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT chk_leave_requests_substitute CHECK (substitute_id IS NULL OR substitute_id <> employee_id),
    ADD CONSTRAINT chk_leave_requests_approval_details CHECK (
        status <> 'APPROVED' OR (substitute_id IS NOT NULL OR team_note <> '')
    );
```

## S2 [db] CREATE backend/migrations/000003_add_substitute_and_team_note.down.sql

Buat migrasi rollback untuk kolom substitute_id dan team_note

Tambahkan file migrasi down `000003_add_substitute_and_team_note.down.sql` untuk menghapus constraint dan kolom yang telah ditambahkan pada tabel `leave_requests`.

- Migrasi rollback 000003_add_substitute_and_team_note.down.sql berhasil dijalankan dan mengembalikan skema tabel leave_requests ke kondisi sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_leave_requests_approval_details,
    DROP CONSTRAINT IF EXISTS chk_leave_requests_substitute,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS substitute_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui pemetaan query PostgreSQL untuk menyertakan substitute_id dan team_note

Perbarui query dan pemindaian data di backend/internal/leave/adapter/postgres/store.go pada operasi persistensi atau pembaruan status persetujuan cuti agar menyertakan kolom `substitute_id` dan `team_note`.

- Query update cuti menyimpan nilai substitute_id dan team_note ke PostgreSQL.
- Pemanggilan fungsi Create atau query fetch membaca dan menulis substitute_id serta team_note dengan benar tanpa error scan PostgreSQL.

```go
// In postgres store update/approval query:
_, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $1, reviewer_id = $2, review_note = $3, decided_at = $4, substitute_id = $5, team_note = $6
WHERE id = $7::uuid`,
    req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt, req.SubstituteID, req.TeamNote, req.ID,
)
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui entitas domain LeaveRequest dan tambahkan validasi persetujuan

Tambahkan trace constants untuk LV-021 dan LV-022, error sentinel terkait validasi persetujuan (ErrDelegateOrNoteRequired, ErrCannotDelegateToSelf), field DelegateID dan TeamNote pada struct LeaveRequest, serta method ApproveRequest/Approve dengan aturan validasi BPMN.

- LeaveRequest.Approve gagal jika delegateID dan teamNote keduanya kosong/nil.
- LeaveRequest.Approve gagal dengan ErrCannotDelegateToSelf jika delegateID sama dengan EmployeeID pemohon.
- LeaveRequest.Approve berhasil jika salah satu atau kedua parameter diisi valid.

```go
const (
	TraceDelegate = "LV-021"
	TraceTeamNote = "LV-022"
)

var (
	ErrDelegateOrNoteRequired = errors.New("delegate or team note is required")
	ErrCannotDelegateToSelf   = errors.New("cannot delegate to applicant")
)

type ApproveParams struct {
	DelegateID *string
	TeamNote   *string
}

func (r LeaveRequest) Approve(reviewer Employee, p ApproveParams, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusSubmitted {
		return LeaveRequest{}, ErrStatusConflict
	}
	hasDelegate := p.DelegateID != nil && strings.TrimSpace(*p.DelegateID) != ""
	hasNote := p.TeamNote != nil && strings.TrimSpace(*p.TeamNote) != ""
	if !hasDelegate && !hasNote {
		return LeaveRequest{}, ErrDelegateOrNoteRequired
	}
	if hasDelegate && *p.DelegateID == r.EmployeeID {
		return LeaveRequest{}, ErrCannotDelegateToSelf
	}
	updated := r
	updated.Status = StatusApproved
	if hasDelegate {
		updated.DelegateID = p.DelegateID
	}
	if hasNote {
		note := strings.TrimSpace(*p.TeamNote)
		updated.TeamNote = &note
	}
	return updated, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui application Service untuk memproses input delegate dan team note pada persetujuan

Definisikan ApproveInput pada application layer dan sesuaikan fungsi Service.Review/Approve agar menerima parameter DelegateID dan TeamNote, memvalidasi pengganti via s.actor / s.Store, lalu menyimpan perubahan dan trace event yang sesuai.

- Service.Approve memanggil domain logic Approve dengan ApproveParams yang sesuai.
- Service.Approve mengembalikan error jika reviewer bukan manager atau validasi domain gagal.

```go
type ApproveInput struct {
	DelegateID *string `json:"delegate_id"`
	TeamNote   *string `json:"team_note"`
}

func (s Service) Approve(ctx context.Context, actorID, requestID string, in ApproveInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Get(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	params := domain.ApproveParams{DelegateID: in.DelegateID, TeamNote: in.TeamNote}
	approved, err := req.Approve(actor, params, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, approved, domain.TraceApprove)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.approve

Decode payload persetujuan pada HTTP handler approve

Ubah handler.approve untuk men-decode body JSON ke application.ApproveInput dan memanggil Service.Approve (atau meneruskannya melalui review). Petakan error domain baru ke HTTP status yang sesuai di map failures.

- POST /api/v1/leave-requests/{id}/approve menerima JSON dengan delegate_id dan/atau team_note.
- Jika kedua field kosong atau tidak valid, handler mengembalikan HTTP 422 dengan pesan problem yang sesuai.

```go
var failures = []struct {
	err    error
	status int
	problem problem
}{
	// existing failures...
	{domain.ErrDelegateOrNoteRequired, http.StatusUnprocessableEntity, problem{"VALIDATION_FAILED", "Wajib memilih pengganti atau menulis catatan untuk tim."}},
	{domain.ErrCannotDelegateToSelf, http.StatusUnprocessableEntity, problem{"INVALID_DELEGATE", "Pengganti tidak boleh pemohon cuti itu sendiri."}},
}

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

Perbarui fungsi API client frontend untuk menyertakan delegate_id dan team_note

Perbarui tipe parameter dan payload pemanggilan fetch pada endpoint approve agar menyertakan opsi delegate_id dan team_note.

- Fungsi approveLeaveRequest mengirim payload JSON berisi delegate_id dan/atau team_note.
- Header X-Actor-Id tetap disertakan pada request.

```ts
export interface ApprovePayload {
  delegate_id?: string;
  team_note?: string;
}

export async function approveLeaveRequest(id: string, payload: ApprovePayload, actorId: string): Promise<LeaveRequest> {
  const res = await fetch(`/api/v1/leave-requests/${id}/approve`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Actor-Id': actorId,
    },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw await res.json();
  }
  const json = await res.json();
  return json.data;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Teruskan daftar karyawan ke item peninjauan cuti

Perbarui komponen LeaveReviewPanel agar menerima daftar karyawan (employees) sebagai prop dan meneruskannya ke ReviewItem untuk pemilihan pengganti tugas.

- LeaveReviewPanel menerima prop employees bertipe Employee[]
- Setiap ReviewItem menerima prop employees dari LeaveReviewPanel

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

Sediakan prop employees ke LeaveReviewPanel

Kirimkan state employees yang sudah dimuat di LeaveWorkspace ke komponen LeaveReviewPanel.

- Komponen LeaveReviewPanel dipanggil dengan menyertakan employees={employees}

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

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambahkan formulir penunjukan pengganti tugas dan catatan tim pada persetujuan

Perbarui ReviewItem dengan input pilihan karyawan pengganti tugas (LV-021, tidak boleh pemohon cuti) serta input catatan untuk tim (LV-022). Validasi aturan inclusive gateway GW-LV-PILIH-SPLIT di mana saat menyetujui, atasan harus mengisi minimal salah satu antara pengganti tugas atau catatan tim.

- Daftar pengganti tugas tidak menampilkan pemohon cuti
- Persetujuan ditolak di UI jika atasan tidak memilih pengganti tugas dan tidak mengisi catatan tim
- Persetujuan dapat dikirim jika salah satu atau kedua kolom diisi
- Penolakan tetap mewajibkan pengisian catatan penolakan

```tsx
const [substituteId, setSubstituteId] = useState("");
const [teamNote, setTeamNote] = useState("");

const eligibleSubstitutes = employees.filter((e) => e.id !== request.employeeId);

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (decision === "approve" && !substituteId && teamNote.trim() === "") {
    setError("Pilih pengganti tugas, tulis catatan tim, atau keduanya sebelum menyetujui.");
    return;
  }
  setBusy(true);
  try {
    const decided =
      decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, { substituteId: substituteId || undefined, teamNote: teamNote.trim() || undefined })
        : await rejectLeaveRequest(actorId, request.id, note);
    onDecided(decided);
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
  } finally {
    setBusy(false);
  }
}
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya tata letak untuk bidang persetujuan di kartu review

Tambahkan styling CSS untuk mengelompokkan input penunjukan pengganti tugas dan catatan tim agar rapi dan serasi dengan elemen form lainnya.

- Class .leave-review__approval-fields diterapkan dan memberikan layout grid dengan jarak konsisten
- Field input select dan textarea di dalam kartu review terisi penuh dan rapi

```css
.leave-review__approval-fields {
  display: grid;
  gap: 12px;
  margin-top: 8px;
  padding: 12px;
  background: var(--color-background-subtle, #f9fafb);
  border-radius: 6px;
}

.leave-review__approval-fields label {
  display: grid;
  gap: 6px;
  font-size: 0.875rem;
  font-weight: 500;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestApprove

Perbarui unit test persetujuan di domain untuk mendukung penunjukan pengganti dan catatan tim

Perbarui dan tambahkan skenario unit test untuk domain Decide/Approve yang memvalidasi aturan GW-LV-PILIH-SPLIT: atasan harus menunjuk pengganti (LV-021), menulis catatan untuk tim (LV-022), atau keduanya (minimal salah satu). Tambahkan pengujian validasi bahwa pengganti tidak boleh merupakan pemohon cuti itu sendiri.

- Test gagal jika atasan tidak mengisi pengganti dan tidak mengisi catatan tim
- Test gagal jika id pengganti sama dengan id pemohon cuti
- Test lulus jika salah satu atau kedua data disediakan dengan benar

```go
func TestApproveValidation(t *testing.T) {
	// Harus ada salah satu: pengganti atau catatan tim
	_, err := DecideApprove(pending, budi, "", "", now)
	if !errors.Is(err, ErrReplacementOrTeamNoteRequired) {
		t.Fatalf("want ErrReplacementOrTeamNoteRequired, got %v", err)
	}
	// Pengganti tidak boleh diri pemohon sendiri
	_, err = DecideApprove(pending, budi, pending.EmployeeID, "", now)
	if !errors.Is(err, ErrInvalidReplacement) {
		t.Fatalf("want ErrInvalidReplacement, got %v", err)
	}
	// Berhasil jika pengganti valid atau catatan tim diisi
	got, err := DecideApprove(pending, budi, "e-siti", "Catatan tim", now)
	if err != nil || got.Status != StatusApproved || got.ReplacementID != "e-siti" {
		t.Fatalf("unexpected approval: %+v, %v", got, err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveService

Perbarui unit test service persetujuan cuti dengan parameter pengganti dan catatan tim

Perbarui pemanggilan Approve pada Application Service di test suite agar menyertakan input pengganti tugas dan catatan tim, serta memverifikasi log event atau trace yang dihasilkan untuk tugas-tugas terkait (LV-021, LV-022).

- Service memproses input pengganti dan catatan tim tanpa error
- Objek cuti yang dihasilkan dan disimpan di store memiliki ReplacementID dan TeamNote yang sesuai

```go
func TestApproveStoresReplacementAndTeamNote(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Asumsikan submit awal dibuat
	appInput := ApproveInput{ReplacementID: "e-siti", TeamNote: "Handle operasional"}
	got, err := svc.Approve(context.Background(), "e-budi", "req-1", appInput)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.ReplacementID != "e-siti" || got.TeamNote != "Handle operasional" {
		t.Fatalf("unexpected approval data: %+v", got)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui HTTP handler test persetujuan cuti dengan payload baru

Perbarui `TestSubmitThenApprove` pada handler_test.go agar payload POST `/approve` menyertakan `replacementId` dan/atau `teamNote`, dan tambahkan test case untuk memverifikasi penolakan (HTTP 400) bila keduanya kosong atau pengganti adalah pemohon.

- Endpoint POST /approve menerima payload JSON dengan replacementId dan teamNote dan mengembalikan HTTP 200 OK
- Endpoint POST /approve mengembalikan error HTTP 400 jika kedua field kosong

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Payload approve kini memerlukan replacementId atau teamNote
	approvePayload := `{"replacementId":"e-siti","teamNote":"Tolong cover ya"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approvePayload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

## S15 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui unit test komponen LeaveReviewPanel untuk input pengganti dan catatan tim

Sesuaikan pengujian pada leave-review-panel.test.tsx agar interaksi persetujuan mengisi pilihan pengganti tugas (LV-021) atau catatan tim (LV-022) sebelum klik 'Setujui', serta memverifikasi validasi bahwa minimal satu harus terisi dan pengganti bukan pemohon.

- Test memverifikasi pemanggilan approveLeaveRequest dengan parameter penunjukan pengganti atau catatan tim
- Test memvalidasi bahwa tombol persetujuan tidak dapat disubmit jika pengganti dan catatan tim sama-sama kosong

```tsx
it("approves with replacement or team note", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.type(screen.getByLabelText(/Catatan untuk tim/i), "Tolong bantu cover");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", expect.objectContaining({
    teamNote: "Tolong bantu cover"
  }));
  expect(onDecided).toHaveBeenCalled();
});
```

## Risiko

- Apakah ada batasan panjang karakter tertentu untuk team_note sebagaimana halnya kolom reason (1-500 karakter)? BPMN tidak menyebutkan batasan karakter untuk catatan tim.
- Apakah pengganti tugas (substitute_id) harus memiliki role atau divisi tertentu di tabel employees selain ketentuan bukan pemohon cuti itu sendiri?
- BPMN tidak menspesifikasikan batasan panjang maksimal untuk catatan tim (LV-022) atau apakah pengganti (LV-021) harus dari departemen yang sama dengan pemohon cuti.
- BPMN tidak menjelaskan apakah kedua event LV-021 dan LV-022 harus dicatat terpisah dalam leave_events atau cukup diwakili oleh trace persetujuan LV-003.
- Apakah catatan untuk tim (LV-022) dan info pengganti tugas (LV-021) harus ditampilkan di LeaveList atau dilihat oleh seluruh anggota tim? BPMN tidak merinci tampilan daftar riwayat untuk anggota tim.
- Apakah daftar karyawan yang dapat dipilih sebagai pengganti memiliki kriteria khusus (misal: divisi/tim yang sama) selain aturan bahwa bukan pemohon cuti itu sendiri?
