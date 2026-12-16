# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_substitute_and_team_note.up.sql

Tambah kolom substitute_id dan team_note serta constraint pendukung pada tabel leave_requests

Buat migrasi up untuk menambahkan kolom `substitute_id` (merujuk ke employees) dan `team_note` (tipe TEXT DEFAULT '') pada tabel `leave_requests`. Tambahkan CHECK constraint bahwa jika status 'APPROVED', maka harus memiliki pengganti (`substitute_id IS NOT NULL`), atau memiliki catatan tim (`char_length(team_note) > 0`), atau keduanya, serta memastikan `substitute_id <> employee_id`.

- Kolom substitute_id dan team_note berhasil ditambahkan ke tabel leave_requests
- Penyimpanan baris dengan status 'APPROVED' tanpa substitute_id dan tanpa team_note akan memicu pelanggaran CHECK constraint
- Penyimpanan baris dengan status 'APPROVED' di mana substitute_id sama dengan employee_id akan ditolak oleh constraint

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_substitute_not_self
        CHECK (substitute_id IS NULL OR substitute_id <> employee_id),
    ADD CONSTRAINT leave_requests_approved_split_requirement
        CHECK (
            status <> 'APPROVED' OR (
                substitute_id IS NOT NULL OR char_length(team_note) > 0
            )
        );
```

## S2 [db] CREATE backend/migrations/000003_add_substitute_and_team_note.down.sql

Hapus kolom substitute_id dan team_note beserta constraint pada rollback migrasi

Buat migrasi down untuk mencabut constraint dan kolom `substitute_id` serta `team_note` dari tabel `leave_requests`.

- Migrasi down dapat dijalankan tanpa error dan mengembalikan skema tabel leave_requests ke kondisi sebelumnya

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_approved_split_requirement,
    DROP CONSTRAINT IF EXISTS leave_requests_substitute_not_self,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS substitute_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui pemetaan query PostgreSQL untuk menyertakan substitute_id dan team_note

Perbarui query SELECT, INSERT, atau UPDATE yang relevan pada adapter postgres `Store` agar mengikutsertakan kolom `substitute_id` dan `team_note` saat membaca dan menyimpan entitas LeaveRequest.

- Store dapat membaca dan menulis nilai substitute_id dan team_note ke tabel leave_requests tanpa error scan sql

```go
// In queries reading or updating leave_requests:
// e.g. scanning substitute_id and team_note
var substituteID *string
var teamNote string
// ... in scan list:
// &substituteID, &teamNote ...
// and assign to domain object:
// req.SubstituteID = substituteID
// req.TeamNote = teamNote
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · Approve

Tambahkan aturan penunjukan pengganti tugas dan catatan tim pada entitas cuti

Perbarui model LeaveRequest dan domain logic persetujuan cuti untuk mendukung pemilihan pengganti tugas (LV-021) dan/atau catatan tim (LV-022) sesuai gateway GW-LV-PILIH-SPLIT. Validasi bahwa saat menyetujui, atasan harus mengisi minimal salah satu antara pengganti tugas atau catatan tim, dan pengganti tugas tidak boleh pemohon sendiri.

- Persetujuan cuti tanpa menunjuk pengganti dan tanpa catatan tim mengembalikan ErrApprovalOptionsRequired
- Persetujuan cuti dengan penunjukan pengganti yang sama dengan pemohon cuti mengembalikan ErrSelfReplacement
- Persetujuan cuti berhasil jika diisi pengganti tugas saja, catatan tim saja, atau keduanya

```go
var (
	ErrApprovalOptionsRequired = errors.New("approval requires a replacement or a team note")
	ErrSelfReplacement         = errors.New("replacement cannot be the requester")
)

type ApprovalOptions struct {
	ReplacementEmployeeID string
	TeamNote              string
}

func (r LeaveRequest) Approve(reviewer Employee, opts ApprovalOptions) (LeaveRequest, error) {
	if reviewer.Role != RoleManager || reviewer.ID == r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	opts.ReplacementEmployeeID = strings.TrimSpace(opts.ReplacementEmployeeID)
	opts.TeamNote = strings.TrimSpace(opts.TeamNote)
	if opts.ReplacementEmployeeID == "" && opts.TeamNote == "" {
		return LeaveRequest{}, ErrApprovalOptionsRequired
	}
	if opts.ReplacementEmployeeID != "" && opts.ReplacementEmployeeID == r.EmployeeID {
		return LeaveRequest{}, ErrSelfReplacement
	}
	r.Status = StatusApproved
	r.ReplacementEmployeeID = opts.ReplacementEmployeeID
	r.TeamNote = opts.TeamNote
	return r, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Approve

Perbarui input service untuk persetujuan cuti dengan opsi pengganti dan catatan tim

Ubah struktur ApproveInput (atau ReviewInput) pada application service agar menerima ReplacementEmployeeID dan TeamNote, serta validasi bahwa karyawan pengganti benar-benar terdaftar di sistem jika diisi.

- Service.Approve memanggil domain.Approve dengan ApprovalOptions yang sesuai
- Service.Approve gagal jika actor bukan manajer atau pengganti tidak valid
- Service.Approve berhasil menyimpan status cuti yang telah disetujui beserta data pengganti dan catatan tim

```go
type ApproveInput struct {
	ReplacementEmployeeID string `json:"replacement_employee_id"`
	TeamNote              string `json:"team_note"`
}

func (s Service) Approve(ctx context.Context, actorID string, leaveID string, in ApproveInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if in.ReplacementEmployeeID != "" {
		if _, err := s.Store.FindEmployee(ctx, in.ReplacementEmployeeID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	req, err := s.Store.Find(ctx, leaveID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := req.Approve(actor, domain.ApprovalOptions{
		ReplacementEmployeeID: in.ReplacementEmployeeID,
		TeamNote:              in.TeamNote,
	})
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, updated, domain.TraceApprove)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · approve

Perbarui HTTP handler POST /api/v1/leave-requests/{id}/approve untuk membaca data pengganti dan catatan tim

Ubah handler approve agar mendecode payload JSON ke application.ApproveInput dan meneruskannya ke Service.Approve. Daftarkan error mapping domain baru ke HTTP status yang sesuai (400 Bad Request).

- Endpoint POST /api/v1/leave-requests/{id}/approve menerima body JSON dengan replacement_employee_id dan team_note
- Jika kedua field kosong, endpoint merespons dengan HTTP 400 Bad Request
- Jika pengganti sama dengan pemohon, endpoint merespons dengan HTTP 400 Bad Request
- Jika validasi berhasil, mengembalikan HTTP 200 OK beserta data cuti yang diperbarui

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

Perbarui pemanggilan API client approveLeaveRequest dengan parameter penunjukan pengganti dan catatan tim

Perbarui fungsi approveLeaveRequest pada library frontend api.ts agar menerima parameter replacementEmployeeID dan teamNote dalam payload POST request ke /api/v1/leave-requests/{id}/approve.

- Fungsi approveLeaveRequest mengirimkan payload JSON berisi replacement_employee_id dan team_note
- Tipe ApproveLeaveInput diekspor dan dapat digunakan oleh layer UI

```ts
export interface ApproveLeaveInput {
  replacement_employee_id?: string;
  team_note?: string;
}

export async function approveLeaveRequest(id: string, input: ApproveLeaveInput): Promise<LeaveRequest> {
  return request<LeaveRequest>(`/api/v1/leave-requests/${id}/approve`, {
    method: 'POST',
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Kirim daftar karyawan ke komponen panel peninjauan cuti

Perbarui pemanggilan LeaveReviewPanel di frontend/features/leave/leave-workspace.tsx dengan menyertakan prop employees agar daftar pengganti tugas dapat dipilih dari karyawan lain.

- LeaveReviewPanel menerima prop employees yang berisi daftar karyawan
- Komponen LeaveWorkspace dapat di-render tanpa galat TypeScript

```tsx
<LeaveReviewPanel
  actorId={actorId}
  requests={requests}
  employees={employees}
  onDecided={reload}
/>
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui formulir peninjauan cuti dengan pilihan penunjukan pengganti dan catatan untuk tim

Perbarui LeaveReviewPanel dan ReviewItem untuk menerima daftar karyawan serta menambahkan kontrol form: pilihan pengganti (substituteId) dan catatan tim (teamNote). Saat atasan memilih 'setujui', validasi aturan NOTE-GW-LV-PILIH-SPLIT bahwa minimal salah satu (pengganti atau catatan tim) harus diisi. Pilihan pengganti tidak boleh mencakup pemohon cuti sesuai NOTE-LV-021.

- Pemohon cuti tidak muncul dalam dropdown daftar pengganti
- Menampilkan pesan error jika menyetujui cuti tanpa memilih pengganti dan tanpa mengisi catatan tim
- Menyetujui cuti berhasil jika minimal salah satu (pengganti atau catatan tim) terisi
- Menolak cuti tetap memvalidasi catatan penolakan wajib diisi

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
    setError("Pilih karyawan pengganti atau tulis catatan untuk tim saat menyetujui.");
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

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi pengganti dan catatan tim pada tabel daftar cuti

Perbarui LeaveList untuk menampilkan kolom atau info tambahan berupa pengganti tugas dan catatan untuk tim yang diberikan atasan pada permintaan yang disetujui sesuai konteks BPMN NOTE-LV-007.

- Kolom pengganti atau catatan tim muncul di tabel daftar permintaan cuti
- Jika permintaan disetujui memiliki pengganti dan/atau catatan tim, informasi tersebut ter-render dengan benar

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Status</th>
    <th scope="col">Pengganti / Catatan Tim</th>
    <th scope="col">Catatan</th>
  </tr>
</thead>
// ...
<td>
  {r.substituteName && <div>Pengganti: {r.substituteName}</div>}
  {r.teamNote && <div className="leave-muted">Tim: {r.teamNote}</div>}
  {!r.substituteName && !r.teamNote && "—"}
</td>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya CSS untuk form persetujuan (pengganti dan catatan tim)

Tambahkan selector class pembantu di frontend/features/leave/leave.css untuk tata letak input pengganti dan catatan tim di dalam ReviewItem.

- Field pengganti dan catatan tim diatur secara rapi dalam review item
- Layout tidak merusak tampilan form peninjauan yang sudah ada

```css
.leave-review__approval-fields {
  display: grid;
  gap: 12px;
  margin-top: 4px;
}

.leave-review__approval-fields label {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestApproveConditions

Perbarui unit test domain untuk validasi persetujuan cuti (pengganti dan catatan tim)

Tambahkan skenario pengujian pada domain model untuk persetujuan (Decide/Approve). Uji bahwa persetujuan mewajibkan setidaknya salah satu dari penunjukan pengganti tugas atau catatan untuk tim (NOTE-GW-LV-PILIH-SPLIT). Uji pula bahwa pengganti tidak boleh merupakan pemohon cuti itu sendiri (NOTE-LV-021), serta pastikan persetujuan valid berhasil memperbarui entitas dan mencatat audit trace jika diperlukan.

- `go test ./backend/internal/leave/domain/...` lolos saat memverifikasi penolakan pemohon sebagai pengganti dan ketiadaan pengganti/catatan tim.

```go
func TestApproveRequiresDelegateOrTeamNote(t *testing.T) {
	// Pengganti tidak boleh pemohon sendiri
	if _, err := DecideApprove(pending, budi, rina.ID, "", now); !errors.Is(err, ErrInvalidDelegate) {
		t.Fatalf("want ErrInvalidDelegate, got %v", err)
	}
	// Minimal salah satu: pengganti atau catatan tim
	if _, err := DecideApprove(pending, budi, "", "   ", now); !errors.Is(err, ErrApprovalOptionRequired) {
		t.Fatalf("want ErrApprovalOptionRequired, got %v", err)
	}
	got, err := DecideApprove(pending, budi, "e-siti", "Tolong backup", now)
	if err != nil || got.Status != StatusApproved || got.DelegateID != "e-siti" || got.TeamNote != "Tolong backup" {
		t.Fatalf("unexpected result: %+v, %v", got, err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestReviewRecordsTheBranchTask

Perbarui service test untuk alur persetujuan cuti dengan task pengganti dan catatan tim

Sesuaikan `TestReviewRecordsTheBranchTask` atau buat pengujian baru di `service_test.go` yang menguji approval dengan payload pengganti dan/atau catatan tim, serta memvalidasi event trace yang dihasilkan untuk cabang inclusive gateway (LV-021 dan LV-022) hingga LV-003.

- `go test ./backend/internal/leave/application/...` lolos dan membuktikan bahwa trace untuk LV-021, LV-022, dan LV-003 tercatat sesuai input.

```go
func TestApproveRecordsInclusiveBranchTraces(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Approve(context.Background(), "e-budi", created.ID, ApproveInput{
		DelegateID: "e-siti",
		TeamNote:   "Catatan operasional",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("want APPROVED, got %s", got.Status)
	}
	// Memastikan trace memuat LV-021, LV-022, dan LV-003
	traces := store.TracesFor(created.ID)
	if !containsTrace(traces, "LV-021") || !containsTrace(traces, "LV-022") || !containsTrace(traces, "LV-003") {
		t.Fatalf("expected branch traces not found in: %+v", traces)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui HTTP handler test endpoint approve dengan payload baru

Perbarui `TestSubmitThenApprove` pada `handler_test.go` untuk mengirimkan request body valid berisi `delegateId` atau `teamNote` (karena request kosong `{}` kini tidak lagi valid akibat syarat inclusive gateway) dan verifikasi respon 200 OK beserta status APPROVED.

- `go test ./backend/internal/leave/adapter/http/...` lolos untuk endpoint POST /api/v1/leave-requests/:id/approve.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	payload := `{"delegateId":"e-siti","teamNote":"Handover task A"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", payload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

## Risiko

- Apakah catatan tim (team_note) memiliki batas panjang maksimum seperti halnya reason (1-500 karakter), karena BPMN tidak menspesifikasikan batas panjang catatan tim?
- Apakah karyawan pengganti harus berada di departemen atau tim yang sama dengan pemohon, atau boleh siapa saja asalkan bukan pemohon?
- Apakah ada batasan panjang maksimum karakter untuk catatan tim (team_note)?
- Apakah fungsi API approveLeaveRequest di frontend/lib/api.ts sudah disesuaikan untuk menerima payload { substituteId?: string, teamNote?: string } oleh layer API?
- Apakah atasan boleh memilih pengganti di luar tim/departemen pemohon? BPMN hanya mensyaratkan karyawan lain dan bukan pemohon.
