# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_add_substitute_and_team_note.up.sql

Tambah kolom substitute_id dan team_note pada tabel leave_requests

Buat file migrasi up baru 000003_add_substitute_and_team_note.up.sql untuk menambahkan kolom substitute_id (TEXT, referensi ke employees) dan team_note (TEXT, default '') ke tabel leave_requests, serta menambahkan constraint bahwa substitute_id tidak boleh sama dengan employee_id.

- Migrasi 000003_add_substitute_and_team_note.up.sql berhasil dieksekusi tanpa error.
- Kolom substitute_id terhubung dengan foreign key ke employees(id).
- Constraint check_substitute_not_requester menolak baris jika substitute_id sama dengan employee_id.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_substitute_not_requester CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_add_substitute_and_team_note.down.sql

Rollback kolom substitute_id dan team_note pada tabel leave_requests

Buat file migrasi down baru 000003_add_substitute_and_team_note.down.sql untuk menghapus kolom substitute_id, team_note, dan constraint terkait dari tabel leave_requests.

- Migrasi rollback 000003_add_substitute_and_team_note.down.sql berhasil mengembalikan skema tabel leave_requests ke kondisi sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_substitute_not_requester,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS team_note;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui pemetaan query database untuk field substitute_id dan team_note

Sesuaikan operasi query SELECT dan UPDATE (misalnya pada fungsi Update atau Decide) di Store agar menyertakan kolom substitute_id dan team_note yang disimpan dan dibaca ke/dari domain.LeaveRequest.

- Nilai substitute_id dan team_note berhasil disimpan ke database saat persetujuan cuti.
- Query pembacaan entitas leave_requests membaca nilai substitute_id dan team_note ke struct domain.

```go
// Saat update/decide permohonan cuti:
_, err = tx.Exec(ctx, `
UPDATE leave_requests
SET status = $1, reviewer_id = $2, review_note = $3, substitute_id = $4, team_note = $5, decided_at = $6
WHERE id = $7::uuid`,
    req.Status, req.ReviewerID, req.ReviewNote, req.SubstituteID, req.TeamNote, req.DecidedAt, req.ID,
)
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model LeaveRequest, konstanta trace, dan method validasi persetujuan

Tambahkan konstanta trace LV-021 dan LV-022, definisikan error baru untuk validasi pengganti dan catatan tim, perbarui struct LeaveRequest dengan field ReplacementID dan TeamNotes, serta tambahkan/sesuaikan fungsi domain untuk menyetujui permintaan dengan aturan inclusive gateway GW-LV-PILIH-SPLIT: pengganti atau catatan tim (atau keduanya) harus diisi, dan pengganti tidak boleh merupakan pemohon itu sendiri.

- Fungsi Approve mengembalikan ErrInvalidApprovalInput jika ReplacementID dan TeamNotes keduanya kosong.
- Fungsi Approve mengembalikan ErrSelfReplacement jika ReplacementID sama dengan EmployeeID pemohon.
- Fungsi Approve berhasil memperbarui status menjadi StatusApproved jika salah satu atau keduanya diisi dan valid.

```go
const (
	TraceAssignReplacement = "LV-021"
	TraceWriteTeamNotes    = "LV-022"
)

var (
	ErrInvalidApprovalInput = errors.New("approval requires replacement, team notes, or both")
	ErrSelfReplacement     = errors.New("replacement cannot be the requester")
)

type LeaveRequest struct {
	// existing fields...
	ReplacementID *string
	TeamNotes     *string
}

func (r LeaveRequest) Approve(actor Employee, replacementID *string, notes *string) (LeaveRequest, error) {
	if actor.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	hasReplacement := replacementID != nil && strings.TrimSpace(*replacementID) != ""
	hasNotes := notes != nil && strings.TrimSpace(*notes) != ""
	if !hasReplacement && !hasNotes {
		return LeaveRequest{}, ErrInvalidApprovalInput
	}
	if hasReplacement && *replacementID == r.EmployeeID {
		return LeaveRequest{}, ErrSelfReplacement
	}
	r.Status = StatusApproved
	r.ReplacementID = replacementID
	r.TeamNotes = notes
	return r, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · ApproveInput

Perbarui input dan pemanggilan service Approve untuk menerima pengganti dan catatan tim

Ubah atau tambahkan struct ApproveInput di package application agar memuat ReplacementID (*string) dan TeamNotes (*string), lalu sesuaikan metode Service.Approve untuk memvalidasi keberadaan karyawan pengganti (jika diisi) serta memanggil domain LeaveRequest.Approve.

- Service.Approve menerima DTO ApproveInput dengan replacement_id dan team_notes opsional.
- Jika replacement_id diberikan dan karyawan tidak ditemukan, Service.Approve mengembalikan error yang sesuai.
- Service.Approve berhasil menyimpan perubahan status persetujuan ke store.

```go
type ApproveInput struct {
	ReplacementID *string `json:"replacement_id,omitempty"`
	TeamNotes     *string `json:"team_notes,omitempty"`
}

func (s Service) Approve(ctx context.Context, actorID string, requestID string, in ApproveInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Get(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if in.ReplacementID != nil && strings.TrimSpace(*in.ReplacementID) != "" {
		if _, err := s.actor(ctx, *in.ReplacementID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	approved, err := req.Approve(actor, in.ReplacementID, in.TeamNotes)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, approved, domain.TraceApprove)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.approve

Ubah handler approve HTTP untuk menerima payload JSON pengganti dan catatan tim

Perbarui handler HTTP `approve` untuk men-decode body JSON ke dalam application.ApproveInput menggunakan helper decode(), mendaftarkan pemetaan error baru (ErrInvalidApprovalInput, ErrSelfReplacement) ke status HTTP 400 Bad Request / 422 Unprocessable Entity di daftar failures, dan memanggil Service.Approve.

- Endpoint POST /api/v1/leave-requests/{id}/approve men-decode request body JSON ke application.ApproveInput.
- Jika kedua field kosong atau pengganti adalah pemohon, handler merespons dengan format error problem dan status HTTP 400.
- Jika valid, handler merespons dengan HTTP status 200 dan data request yang telah disetujui.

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

Perbarui fungsi API client frontend untuk mengirim pengganti dan catatan tim saat persetujuan

Perbarui signature fungsi client API persetujuan cuti agar menerima parameter objek { replacement_id?: string; team_notes?: string } dan mengirimkannya sebagai request body pada method POST ke endpoint /api/v1/leave-requests/{id}/approve.

- Fungsi approveLeaveRequest menerima payload replacement_id dan team_notes opsional.
- Request POST dikirim dengan payload JSON ke endpoint /api/v1/leave-requests/:id/approve.

```ts
export interface ApproveLeaveRequestPayload {
  replacement_id?: string;
  team_notes?: string;
}

export async function approveLeaveRequest(id: string, payload: ApproveLeaveRequestPayload): Promise<LeaveRequest> {
  return request<LeaveRequest>(`/api/v1/leave-requests/${id}/approve`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambah pemilihan pengganti dan catatan tim pada persetujuan cuti

Perbarui komponen ReviewItem dan LeaveReviewPanel untuk menerima prop employees (daftar karyawan). Saat menyetujui, atasan dapat memilih pengganti tugas (LV-021, karyawan lain bukan pemohon), mengisi catatan untuk tim (LV-022), atau keduanya. Tambahkan validasi sebelum approve bahwa minimal salah satu dari pengganti atau catatan tim wajib diisi sesuai aturan gateway GW-LV-PILIH-SPLIT.

- Tombol setuju gagal memproses dan memunculkan pesan validasi jika atasan tidak memilih pengganti dan tidak mengisi catatan tim.
- Pemohon cuti tidak muncul di opsi dropdown pengganti tugas.
- Atasan dapat menyetujui jika hanya mengisi pengganti, hanya mengisi catatan tim, atau mengisi keduanya.

```tsx
export function LeaveReviewPanel({ actorId, requests, employees, onDecided }: LeaveReviewPanelProps) {
  // pass employees down to ReviewItem
  // ...
}

function ReviewItem({ actorId, request, employees, onDecided }: ReviewItemProps) {
  const [substituteId, setSubstituteId] = useState("");
  const [teamNote, setTeamNote] = useState("");
  // ...
  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "approve") {
      if (!substituteId && teamNote.trim() === "") {
        setError("Pilih pengganti tugas atau tulis catatan untuk tim (minimal salah satu).");
        return;
      }
    }
    // ... panggil approve dengan payload pengganti / catatan tim
  }
  const candidateSubstitutes = employees.filter((e) => e.id !== request.employeeId);
  // render select substitute & team note textarea
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Kirimkan daftar karyawan ke LeaveReviewPanel

Modifikasi rendering LeaveReviewPanel di dalam LeaveWorkspace untuk meneruskan state `employees` agar dapat digunakan untuk dropdown penunjukan pengganti tugas (LV-021).

- Prop `employees` diteruskan secara lengkap ke komponen LeaveReviewPanel.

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

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya tata letak untuk field pengganti tugas dan catatan persetujuan

Tambahkan aturan CSS untuk tata letak kontrol input persetujuan di dalam `.leave-review__item`, termasuk `.leave-review__approval-fields` atau pembungkus input pengganti dan catatan tim.

- Bidang input pengganti tugas dan catatan tim tertata rapi dan responsif di dalam kartu peninjauan.

```css
.leave-review__approval-fields {
  display: grid;
  gap: 12px;
  margin-top: 12px;
}

.leave-review__approval-fields label {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
  font-weight: 500;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestDecideApproval

Perbarui unit test domain untuk aturan persetujuan dengan pengganti dan/atau catatan tim

Tambahkan pengujian fungsi persetujuan (Approve/Decide) yang memvalidasi gateway inklusif: setidaknya salah satu dari pengganti tugas atau catatan tim harus diisi, pengganti tidak boleh pemohon sendiri, dan jika keduanya diisi persetujuan tetap valid.

- Test gagal jika atasan menyetujui tanpa pengganti dan tanpa catatan tim.
- Test gagal jika atasan menunjuk pemohon sendiri sebagai pengganti.
- Test berhasil jika salah satu atau kedua kolom diisi.

```go
func TestApproveValidation(t *testing.T) {
	cases := []struct {
		name        string
		replacement string
		note        string
		wantErr     error
	}{
		{"both empty", "", "", ErrReplacementOrNoteRequired},
		{"replacement is requester", pending.EmployeeID, "", ErrReplacementCannotBeRequester},
		{"only replacement", "e-siti", "", nil},
		{"only note", "", "Handled by team", nil},
		{"both filled", "e-siti", "Handled by team", nil},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := DecideApprove(pending, budi, c.replacement, c.note, now)
			if !errors.Is(err, c.wantErr) {
				t.Fatalf("want %v, got %v", c.wantErr, err)
			}
		})
	}
}
```

## S12 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui handler test untuk endpoint persetujuan dengan payload pengganti dan catatan

Perbarui pemanggilan endpoint POST /api/v1/leave-requests/{id}/approve agar mengirimkan JSON payload berisi replacementEmployeeId dan/atau teamNote sesuai aturan gateway inklusif, serta verifikasi bahwa data respons dan trace terekam dengan benar.

- Request POST approve dengan replacementEmployeeId dan teamNote mengembalikan HTTP 200.
- Request POST approve tanpa keduanya mengembalikan HTTP 400 Bad Request.

```go
code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"replacementEmployeeId":"e-siti","teamNote":"Tolong cover ya"}`)
if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
	t.Fatalf("approve: %d %v", code, body)
}
if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
	t.Fatalf("unexpected events: %+v", store.Log)
}
```

## S13 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui unit test komponen LeaveReviewPanel untuk pengisian pengganti dan catatan tim

Perbarui test case persetujuan di frontend agar mengisi input tunjuk pengganti atau catatan untuk tim sebelum menekan tombol Setujui, serta menguji validasi error saat keduanya kosong atau saat pengganti adalah pemohon.

- Test memverifikasi pesan validasi muncul jika user klik Setujui tanpa memilih pengganti maupun menulis catatan.
- Test memverifikasi approveLeaveRequest dipanggil dengan data pengganti dan/atau catatan yang diinputkan.

```tsx
it("approves with a replacement or team note", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.type(screen.getByLabelText(/Catatan untuk tim/i), "Tolong di-cover ya");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", expect.objectContaining({
    teamNote: "Tolong di-cover ya",
  }));
  expect(onDecided).toHaveBeenCalled();
});
```

## Risiko

- Apakah aturan 'paling tidak salah satu dari penunjukan pengganti atau catatan tim' harus ditegakkan pada tingkat basis data (CHECK constraint) atau hanya pada tingkat validasi usecase saat status disetujui (APPROVED)?
- BPMN tidak mendefinisikan batas panjang maksimal karakter untuk catatan tim (LV-022); saat ini tidak ada validasi panjang spesifik selain kelayakan string tidak kosong.
- BPMN tidak menjelaskan apakah penunjukan pengganti (LV-021) memerlukan konfirmasi/persetujuan dari karyawan pengganti sebelum cuti dianggap disetujui.
- Apakah API approveLeaveRequest sudah mendukung payload penunjukan pengganti tugas dan catatan tim pada layer API/backend, atau endpoint perlu diperbarui secara terpisah?
- BPMN tidak mendefinisikan batasan panjang teks untuk 'Catatan untuk tim' atau apakah penunjukan pengganti membutuhkan persetujuan dari pengganti itu sendiri.
