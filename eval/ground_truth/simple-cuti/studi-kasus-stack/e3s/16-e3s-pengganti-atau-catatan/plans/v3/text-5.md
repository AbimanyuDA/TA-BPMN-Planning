# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_substitute_and_team_note.up.sql

Buat migrasi skema untuk menambahkan pengganti dan catatan tim pada leave_requests

Menambahkan kolom `substitute_id` (merujuk ke tabel `employees`) dan `team_note` pada tabel `leave_requests`. Menambahkan CHECK constraint yang memastikan bahwa jika status disetujui ('APPROVED'), minimal salah satu dari `substitute_id` (tidak null) atau `team_note` (tidak kosong) harus terisi, serta memastikan `substitute_id` tidak sama dengan `employee_id`.

- Kolom substitute_id dan team_note berhasil ditambahkan ke tabel leave_requests.
- Percobaan menyimpan permintaan berstatus APPROVED tanpa substitute_id dan tanpa team_note akan memicu pelanggaran check constraint.
- Percobaan memasukkan substitute_id yang sama dengan employee_id akan memicu pelanggaran check_substitute_not_self.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_substitute_not_self
        CHECK (substitute_id IS NULL OR substitute_id <> employee_id),
    ADD CONSTRAINT check_approval_details
        CHECK (status <> 'APPROVED' OR (substitute_id IS NOT NULL OR team_note <> ''));
```

## S2 [db] CREATE backend/migrations/000003_add_substitute_and_team_note.down.sql

Buat migrasi rollback untuk menghapus kolom pengganti dan catatan tim

Menghapus kolom `substitute_id` dan `team_note` beserta constraint yang dibuat pada migrasi skema `000003`.

- Migrasi rollback dapat dijalankan dan mengembalikan struktur tabel leave_requests seperti semula tanpa kolom substitute_id dan team_note.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_approval_details,
    DROP CONSTRAINT IF EXISTS check_substitute_not_self,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS substitute_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.Update

Perbarui pemetaan kolom substitute_id dan team_note pada query PostgreSQL Store

Perbarui operasi query database pada store (seperti SELECT dan UPDATE saat peninjauan/persetujuan cuti) agar menyertakan dan memetakan field `substitute_id` dan `team_note` dari struct domain.

- Nilai substitute_id dan team_note tersimpan dan terambil dengan benar dari database saat meninjau dan membaca data permohonan cuti.

```go
// In store update/query methods:
`UPDATE leave_requests
SET status = $1, reviewer_id = $2, review_note = $3, substitute_id = $4, team_note = $5, decided_at = $6
WHERE id = $7`,
req.Status, req.ReviewerID, req.ReviewNote, req.SubstituteID, req.TeamNote, req.DecidedAt, req.ID
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · Approve

Perbarui domain model dan validasi persetujuan cuti dengan penunjukan pengganti dan catatan tim

Tambahkan error sentinel untuk validasi kondisi split/join (misalnya ErrApprovalIncomplete saat tidak memilih pengganti maupun catatan tim, dan ErrInvalidSubstitute jika pengganti adalah pemohon). Perbarui struct LeaveRequest dan signature/logika Approve untuk menerima delegateID (LV-021) dan teamNotes (LV-022), serta memastikan paling sedikit salah satu diisi dan pengganti bukan pemohon.

- Persetujuan ditolak jika substituteID kosong dan notes kosong
- Persetujuan ditolak jika substituteID sama dengan r.EmployeeID
- Persetujuan berhasil jika salah satu atau keduanya diisi dengan benar

```go
var (
	ErrApprovalIncomplete = errors.New("approval requires a substitute or team notes")
	ErrInvalidSubstitute  = errors.New("substitute cannot be the requester")
)

func (r LeaveRequest) Approve(manager Employee, substituteID, notes string) (LeaveRequest, error) {
	if manager.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if manager.ID == r.EmployeeID {
		return LeaveRequest{}, ErrSelfReview
	}
	substituteID = strings.TrimSpace(substituteID)
	notes = strings.TrimSpace(notes)
	if substituteID == "" && notes == "" {
		return LeaveRequest{}, ErrApprovalIncomplete
	}
	if substituteID != "" && substituteID == r.EmployeeID {
		return LeaveRequest{}, ErrInvalidSubstitute
	}
	r.Status = StatusApproved
	r.SubstituteID = substituteID
	r.TeamNotes = notes
	return r, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Review

Sesuaikan application service Review untuk mendukung payload persetujuan baru

Perbarui ApproveInput / ReviewInput pada application layer untuk menyertakan SubstituteID dan TeamNotes, lalu validasi keberadaan substitute employee (jika diisi) sebelum memanggil domain logic Approve.

- Service.Approve menerima actorID, requestID, dan ApproveInput berisi SubstituteID serta TeamNotes
- Mengembalikan error jika validasi domain pada Approve gagal

```go
type ApproveInput struct {
	SubstituteID string `json:"substitute_id"`
	TeamNotes    string `json:"team_notes"`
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
	updated, err := req.Approve(actor, in.SubstituteID, in.TeamNotes)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, updated, domain.TraceApprove)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · approve

Perbarui HTTP handler POST /approve untuk mendekode input penunjukan pengganti dan catatan tim

Ubah method `approve` agar mendekode payload body `application.ApproveInput` menggunakan fungsi `decode`, memanggil `h.Service.Approve`, dan mendaftarkan pemetaan error baru pada `failures` mapping (misalnya pemetaan ErrApprovalIncomplete dan ErrInvalidSubstitute ke status HTTP 400).

- Request POST ke /api/v1/leave-requests/{id}/approve mendekode body json ke ApproveInput
- Jika body kosong atau keduanya kosong, mengembalikan respons status 400 Bad Request
- Jika pengganti sama dengan pemohon, mengembalikan respons status 400 Bad Request

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) { 
	id := r.PathValue("id")
	var in application.ApproveInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.Approve(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · approveLeaveRequest

Perbarui klien API frontend untuk mengirim pengganti dan catatan tim saat persetujuan

Perbarui fungsi `approveLeaveRequest` (atau fungsi approve yang setara di api.ts) agar menerima parameter `substituteId?: string` dan `teamNotes?: string` dan mengirimkannya pada body HTTP POST.

- approveLeaveRequest mengirimkan substitute_id dan team_notes di dalam payload request body POST
- Tipe ApprovePayload terdefinisi dengan baik pada file api.ts

```ts
export interface ApprovePayload {
  substituteId?: string;
  teamNotes?: string;
}

export async function approveLeaveRequest(id: string, payload: ApprovePayload): Promise<LeaveRequest> {
  return request<LeaveRequest>(`/api/v1/leave-requests/${id}/approve`, {
    method: 'POST',
    body: JSON.stringify({
      substitute_id: payload.substituteId,
      team_notes: payload.teamNotes,
    }),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Kirim daftar karyawan ke LeaveReviewPanel

Perbarui pemanggilan `LeaveReviewPanel` di dalam `LeaveWorkspace` agar mengoper daftar `employees` sehingga panel peninjauan dapat menampilkan pilihan pengganti tugas.

- LeaveReviewPanel menerima prop `employees` berisi daftar Employee.
- Komponen LeaveWorkspace berhasil dirender tanpa error tipe TypeScript.

```tsx
<LeaveReviewPanel
  actorId={actorId}
  requests={requests}
  employees={employees}
  onDecided={reload}
/>
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambahkan input pemilihan pengganti tugas dan catatan tim pada persetujuan cuti

Modifikasi `LeaveReviewPanel` dan `ReviewItem` untuk mendukung pemilihan pengganti (LV-021) dan penulisan catatan tim (LV-022) saat menyetujui permohonan. Validasi bahwa saat disetujui, setidaknya salah satu dari pengganti atau catatan tim diisi (NOTE-GW-LV-PILIH-SPLIT), dan pengganti bukan pemohon sendiri (NOTE-LV-021). Hubungkan pengiriman ke fungsi persetujuan cuti.

- Form review menampilkan pilihan dropdown pengganti tugas dari daftar karyawan selain pemohon.
- Form review menampilkan input textarea/field untuk catatan tim.
- Saat tombol Setujui ditekan tanpa memilih pengganti dan tanpa catatan tim, muncul pesan error validasi.
- Saat disetujui dengan setidaknya salah satu input terisi, data dikirim ke endpoint persetujuan.

```tsx
interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onDecided: (request: LeaveRequest) => void;
}

// di dalam ReviewItem:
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
    setError("Tunjuk pengganti tugas atau tulis catatan untuk tim (minimal salah satu).");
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
  } finally {
    setBusy(false);
  }
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan pengganti tugas dan catatan tim pada daftar permintaan cuti

Perbarui tabel pada komponen `LeaveList` untuk menampilkan kolom atau info pengganti tugas (`substituteName`) dan catatan tim (`teamNote`) bila tersedia.

- Tabel daftar cuti memiliki kolom/tampilan untuk pengganti dan catatan tim.
- Menampilkan '—' jika pengganti atau catatan tim tidak diisi.

```tsx
<th scope="col">Pengganti</th>
<th scope="col">Catatan Tim</th>
{/* di dalam tr tbody */}
<td className="leave-muted">{r.substituteName || "—"}</td>
<td className="leave-muted">{r.teamNote || "—"}</td>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan style tata letak untuk form pengganti dan catatan tim pada review card

Tambahkan aturan CSS untuk tata letak input pengganti tugas dan catatan tim di dalam `.leave-review__item`, termasuk grid form kontrol tambahan.

- Field pengganti tugas dan catatan tim tampil rapi dengan margin dan gap yang sesuai panduan desain.
- Tampilan form review responsif dan konsisten dengan elemen `.leave-review__item` lainnya.

```css
.leave-review__approval-fields {
  display: grid;
  gap: 12px;
  margin-top: 8px;
}

.leave-review__field {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestApproveConditions

Perbarui unit test domain untuk aturan persetujuan cuti

Tambahkan pengujian fungsi persetujuan cuti (Decide atau Approve) yang memverifikasi validasi: pengganti tidak boleh pemohon sendiri, harus memilih minimal salah satu antara pengganti atau catatan tim, serta pencatatan atribut pengganti dan catatan tim saat disetujui.

- `go test ./backend/internal/leave/domain/...` lolos dan memverifikasi kegagalan jika delegate == requester atau jika keduanya (pengganti dan catatan tim) kosong.

```go
func TestApproveRequiresDelegateOrTeamNote(t *testing.T) {
	// Pengganti tidak boleh sama dengan pemohon
	_, err := Decide(pending, budi, DecisionApprove, ApprovalDetails{DelegateID: rina.ID}, now)
	if !errors.Is(err, ErrInvalidDelegate) {
		t.Fatalf("want ErrInvalidDelegate, got %v", err)
	}
	// Minimal salah satu: pengganti atau catatan tim
	_, err = Decide(pending, budi, DecisionApprove, ApprovalDetails{}, now)
	if !errors.Is(err, ErrDelegateOrNoteRequired) {
		t.Fatalf("want ErrDelegateOrNoteRequired, got %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestReviewRecordsTheBranchTask

Perbarui service unit test untuk mencatat trace persetujuan dan rincian penunjukan

Sesuaikan input review/approve pada service_test.go untuk menyertakan delegateID atau teamNote pada keputusan disetujui, serta verifikasi bahwa pemanggilan Approve/Review menyimpan data baru.

- `go test ./backend/internal/leave/application/...` berhasil dan memvalidasi alur approval baru di service layer.

```go
func TestApproveWithDelegateAndNote(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Approve(context.Background(), "e-budi", created.ID, ApproveInput{
		DelegateID: "e-siti",
		TeamNote:   "Tolong backup project alpha",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved || got.DelegateID != "e-siti" {
		t.Fatalf("unexpected approval state: %+v", got)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui integration test endpoint POST /approve pada handler

Ubah payload approval pada TestSubmitThenApprove agar mengirim delegate_id dan/atau team_note valid, dan verifikasi status 200 OK serta status APPROVED.

- `go test ./backend/internal/leave/adapter/http/...` lulus dengan payload approval yang diperbarui.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	approvePayload := `{"delegate_id":"e-siti","team_note":"Delegasi tugas operasional"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approvePayload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

## Risiko

- Apakah pengganti (substitute_id) harus memiliki role atau departemen tertentu, ataukah semua employee selain pemohon valid?
- BPMN tidak menjelaskan apakah pengganti tugas harus berada di departemen/tim yang sama dengan pemohon, atau apakah pengganti tugas harus memberikan konfirmasi terlebih dahulu sebelum persetujuan cuti sah.
- Apakah catatan penolakan dan catatan tim menggunakan kolom penyimpanan yang berbeda atau digabung di backend?
- Apakah atasan sendiri boleh menjadi pengganti tugas pemohon jika atasan juga merupakan karyawan?
- Apakah identitas delegate_id harus divalidasi ke daftar karyawan aktif dalam database atau cukup memastikan delegate_id bukan pemohon?
- Apakah trace log untuk task inclusive gateway (LV-021 dan LV-022) harus disimpan terpisah di tabel audit log saat approval dieksekusi?
