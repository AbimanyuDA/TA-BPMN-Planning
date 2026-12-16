# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_handover_and_team_note.up.sql

Tambah kolom handover_employee_id dan team_note serta constraint pendukung

Buat file migrasi up baru untuk menambahkan kolom `handover_employee_id` (merujuk ke tabel `employees`, opsional) dan `team_note` (tipe `TEXT`, default string kosong) pada tabel `leave_requests`. Tambahkan constraint CHECK agar jika status 'APPROVED', atasan harus menunjuk pengganti tugas (`handover_employee_id IS NOT NULL`), menulis catatan tim (`team_note <> ''`), atau keduanya (setidaknya salah satu terisi). Tambahkan juga constraint bahwa `handover_employee_id` tidak boleh sama dengan `employee_id` (pemohon).

- Migrasi 000003_add_handover_and_team_note.up.sql berhasil dieksekusi tanpa error.
- Kolom handover_employee_id dan team_note terbentuk pada tabel leave_requests.
- Insert atau update dengan status 'APPROVED' yang tidak memiliki handover_employee_id dan tidak memiliki team_note ditolak oleh CHECK constraint.
- Insert atau update dengan status 'APPROVED' yang memiliki handover_employee_id sama dengan employee_id ditolak oleh CHECK constraint.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_employee_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests
    ADD CONSTRAINT check_handover_not_requester
        CHECK (handover_employee_id IS NULL OR handover_employee_id <> employee_id),
    ADD CONSTRAINT check_approved_handover_or_team_note
        CHECK (status <> 'APPROVED' OR handover_employee_id IS NOT NULL OR team_note <> '');
```

## S2 [db] CREATE backend/migrations/000003_add_handover_and_team_note.down.sql

Buat rollback untuk kolom handover_employee_id dan team_note

Buat file migrasi down untuk menghapus constraint `check_approved_handover_or_team_note` dan `check_handover_not_requester`, serta menghapus kolom `handover_employee_id` dan `team_note` dari tabel `leave_requests`.

- Migrasi 000003_add_handover_and_team_note.down.sql dapat dieksekusi dan mengembalikan struktur tabel leave_requests ke kondisi sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_approved_handover_or_team_note,
    DROP CONSTRAINT IF EXISTS check_handover_not_requester,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS handover_employee_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui fungsi query pada adapter Store untuk membaca dan menyimpan kolom baru

Perbarui mapping query SELECT (seperti FindByID, List) dan UPDATE (khususnya saat approval/review permohonan cuti) pada Store agar menyertakan kolom `handover_employee_id` dan `team_note` dari/ke struct `domain.LeaveRequest`.

- Store berhasil membaca field handover_employee_id dan team_note pada query permohonan cuti.
- Store berhasil menyimpan field handover_employee_id dan team_note saat atasan menyetujui permohonan.

```go
// Pada query update review/persetujuan cuti:
_, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $1, reviewer_id = $2, review_note = $3,
    handover_employee_id = $4, team_note = $5, decided_at = $6
WHERE id = $7`,
    req.Status, req.ReviewerID, req.ReviewNote,
    req.HandoverEmployeeID, req.TeamNote, req.DecidedAt,
    req.ID,
)
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui entitas LeaveRequest, error domain, konstanta trace, dan method Review

Tambahkan field `HandoverEmployeeID *string` dan `TeamNote string` pada struct `LeaveRequest`. Definisikan error domain baru `ErrHandoverOrTeamNoteRequired` dan `ErrHandoverIsRequester`. Tambahkan konstanta trace `TraceHandover = "LV-021"` dan `TraceTeamNote = "LV-022"`. Ubah signature method `Review` (atau sesuaikan validasi status `DecisionApprove`) untuk menerima parameter `handoverID *string` dan `teamNote string`. Pada saat `decision == DecisionApprove`, validasi aturan BPMN: (1) setidaknya salah satu dari handover atau catatan tim harus terisi (jika keduanya kosong, kembalikan `ErrHandoverOrTeamNoteRequired`); (2) pengganti tidak boleh merupakan pemohon cuti itu sendiri (jika `handoverID != nil && *handoverID == r.EmployeeID`, kembalikan `ErrHandoverIsRequester`).

- Review persetujuan gagal dengan ErrHandoverOrTeamNoteRequired jika handoverID nil/kosong dan teamNote kosong.
- Review persetujuan gagal dengan ErrHandoverIsRequester jika handoverID sama dengan EmployeeID dari permohonan cuti.
- Review persetujuan berhasil jika handover diisi dan/atau teamNote diisi, dan status berubah menjadi StatusApproved.

```go
var (
	ErrHandoverOrTeamNoteRequired = errors.New("handover or team note is required when approving")
	ErrHandoverIsRequester        = errors.New("handover cannot be the requester")
)

const (
	TraceHandover = "LV-021"
	TraceTeamNote = "LV-022"
)

type LeaveRequest struct {
	// ... existing fields ...
	HandoverEmployeeID *string   `json:"handover_employee_id,omitempty"`
	TeamNote           string    `json:"team_note"`
}

func (r LeaveRequest) Review(reviewer Employee, decision Decision, note string, handoverID *string, teamNote string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if reviewer.ID == r.EmployeeID {
		return LeaveRequest{}, ErrSelfReview
	}
	if r.Status != StatusSubmitted {
		return LeaveRequest{}, ErrNotPending
	}
	teamNote = strings.TrimSpace(teamNote)
	if decision == DecisionApprove {
		if (handoverID == nil || *handoverID == "") && teamNote == "" {
			return LeaveRequest{}, ErrHandoverOrTeamNoteRequired
		}
		if handoverID != nil && *handoverID == r.EmployeeID {
			return LeaveRequest{}, ErrHandoverIsRequester
		}
		r.HandoverEmployeeID = handoverID
		r.TeamNote = teamNote
		r.Status = StatusApproved
	} else {
		r.Status = StatusRejected
	}
	r.ReviewerID = &reviewer.ID
	r.ReviewNote = strings.TrimSpace(note)
	r.DecidedAt = &now
	return r, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · ReviewInput

Perbarui ReviewInput dan fungsi Review pada application Service

Tambahkan field `HandoverEmployeeID *string` dan `TeamNote string` pada struct `ReviewInput`. Pada method `Service.Review`, kirim parameter baru ini ke pemanggilan `req.Review(...)`. Jika `decision == domain.DecisionApprove`, jika `HandoverEmployeeID` terisi, verifikasi bahwa karyawan pengganti ada di database melalui store. Simpan perubahan cuti beserta jejak trace audit yang relevan sesuai BPMN (`TraceApprove`, serta `TraceHandover` dan/atau `TraceTeamNote` jika masing-masing dipilih/dieksekusi).

- ReviewInput menerima properti handover_employee_id dan team_note.
- Service memanggil domain.Review dengan data pengganti dan catatan tim, serta menyimpan data review yang valid ke store.
- Jika handover_employee_id tidak ditemukan di database, Service mengembalikan error.

```go
type ReviewInput struct {
	Note               string  `json:"note"`
	HandoverEmployeeID *string `json:"handover_employee_id"`
	TeamNote           string  `json:"team_note"`
}

func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, in ReviewInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if in.HandoverEmployeeID != nil && *in.HandoverEmployeeID != "" {
		if _, err := s.Store.FindEmployeeByID(ctx, *in.HandoverEmployeeID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	updated, err := req.Review(actor, decision, in.Note, in.HandoverEmployeeID, in.TeamNote, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.UpdateReview(ctx, updated, decision.Trace())
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Perbarui handler HTTP review/approve dan mapping failure error

Perbarui method `h.review` dan pemanggilan `h.approve` pada handler HTTP agar men-decode payload request ke `application.ReviewInput` yang memuat `handover_employee_id` dan `team_note`. Daftarkan error baru `domain.ErrHandoverOrTeamNoteRequired` (400 Bad Request / code: `HANDOVER_OR_TEAM_NOTE_REQUIRED`) dan `domain.ErrHandoverIsRequester` (422 Unprocessable Entity atau 400 Bad Request / code: `INVALID_HANDOVER`) pada daftar `failures` agar dikembalikan dengan respon problem JSON yang sesuai.

- Endpoint POST /api/v1/leave-requests/{id}/approve menerima body JSON dengan handover_employee_id dan team_note.
- Respon 400 Bad Request dengan kode HANDOVER_OR_NOTE_REQUIRED dikembalikan jika kedua kolom kosong.
- Respon 400 Bad Request dengan kode HANDOVER_IS_REQUESTER dikembalikan jika pengganti adalah pemohon cuti.
- Respon 200 OK dengan data cuti yang diperbarui dikembalikan saat validasi terpenuhi.

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	// ... existing failures ...
	{
		err:     domain.ErrHandoverOrTeamNoteRequired,
		status:  http.StatusBadRequest,
		problem: problem{"HANDOVER_OR_NOTE_REQUIRED", "Persetujuan cuti mewajibkan penunjukan pengganti tugas atau catatan tim."},
	},
	{
		err:     domain.ErrHandoverIsRequester,
		status:  http.StatusBadRequest,
		problem: problem{"HANDOVER_IS_REQUESTER", "Pengganti tugas tidak boleh pemohon cuti."},
	},
}

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	id := r.PathValue("id")
	var in application.ReviewInput
	if r.Body != nil && r.ContentLength != 0 {
		if !decode(w, r, &in) {
			return
		}
	}
	updated, err := h.Service.Review(r.Context(), actor(r), id, decision, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · approveLeaveRequest

Perbarui interface payload dan fungsi approveLeaveRequest pada client frontend API

Perbarui type request untuk approve cuti dan signature fungsi `approveLeaveRequest` di `frontend/lib/api.ts` agar menyertakan parameter opsional `handover_employee_id?: string | null` dan `team_note?: string` serta mengirimkannya dalam body request POST ke `/api/v1/leave-requests/${id}/approve`.

- Fungsi approveLeaveRequest mengirimkan JSON body berisi note, handover_employee_id, dan team_note ke backend API.
- Tipe TypeScript ApproveLeaveInput diekspor dan dapat digunakan oleh layar UI.

```ts
export interface ApproveLeaveInput {
  note?: string;
  handover_employee_id?: string | null;
  team_note?: string;
}

export async function approveLeaveRequest(
  actorId: string,
  id: string,
  input: ApproveLeaveInput
): Promise<LeaveRequest> {
  return apiFetch<LeaveRequest>(`/api/v1/leave-requests/${id}/approve`, {
    method: 'POST',
    actorId,
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar seluruh karyawan ke LeaveReviewPanel

Modifikasi komponen LeaveWorkspace agar meneruskan properti `employees` ke `LeaveReviewPanel`. Hal ini diperlukan agar panel peninjauan cuti atasan dapat menampilkan pilihan karyawan pengganti tugas (LV-021) dengan mengecualikan pemohon cuti itu sendiri.

- LeaveReviewPanel menerima prop employees berupa array Employee[] dari state LeaveWorkspace.
- Komponen LeaveWorkspace tetap melakukan render tanpa error tipe TypeScript.

```tsx
<LeaveReviewPanel
  actorId={actorId}
  requests={requests}
  employees={employees}
  onDecided={reload}
/>
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui form persetujuan atasan dengan input pengganti tugas dan catatan tim

Perbarui props `LeaveReviewPanelProps` dan `ReviewItemProps` untuk menerima `employees: Employee[]`. Pada `ReviewItem`, tambahkan state `handoverEmployeeId` (string) dan `teamNote` (string). Pada fungsi `decide("approve")`, validasi bahwa setidaknya salah satu dari `handoverEmployeeId` atau `teamNote.trim()` terisi sesuai aturan GW-LV-PILIH-SPLIT. Jika keduanya kosong, tampilkan pesan error 'Tunjuk pengganti tugas, tulis catatan untuk tim, atau keduanya saat menyetujui.'. Pastikan opsi pengganti (LV-021) menyaring daftar karyawan agar tidak menampilkan pemohon cuti (`request.employeeId`). Panggil `approveLeaveRequest(actorId, request.id, { note, handover_employee_id: handoverEmployeeId || null, team_note: teamNote.trim() })`.

- Tombol setujui memvalidasi bahwa minimal salah satu dari pengganti tugas atau catatan tim terisi.
- Dropdown pengganti tugas tidak mencantumkan pemohon cuti.
- Input teks catatan tim (LV-022) dan dropdown pengganti tugas (LV-021) muncul pada item peninjauan cuti.
- Payload yang dikirim ke approveLeaveRequest memuat handover_employee_id dan team_note.

```tsx
const [handoverEmployeeId, setHandoverEmployeeId] = useState("");
const [teamNote, setTeamNote] = useState("");

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (decision === "approve" && !handoverEmployeeId && teamNote.trim() === "") {
    setError("Tunjuk pengganti tugas, tulis catatan untuk tim, atau keduanya saat menyetujui.");
    return;
  }
  setBusy(true);
  try {
    const decided =
      decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, {
            note: note.trim(),
            handover_employee_id: handoverEmployeeId || null,
            team_note: teamNote.trim(),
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

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan pengganti tugas dan catatan tim pada tabel daftar cuti

Perbarui kolom tabel pada komponen LeaveList untuk menampilkan informasi pengganti tugas (LV-021) dan catatan tim (LV-022) untuk permohonan yang telah disetujui, di samping status dan catatan peninjauan yang sudah ada (NOTE-LV-007).

- Tabel cuti menampilkan kolom atau detail pengganti tugas jika tersedia.
- Tabel cuti menampilkan catatan tim jika tersedia.
- Nilai fallback '—' ditampilkan jika kolom kosong atau status belum disetujui.

```tsx
<th scope="col">Pengganti</th>
<th scope="col">Catatan Tim</th>
// ... di dalam mapping <tr>:
<td>{r.handoverEmployeeName || r.handoverEmployeeId || "—"}</td>
<td className="leave-muted">{r.teamNote || "—"}</td>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan class CSS untuk form persetujuan (pengganti tugas dan catatan tim)

Tambahkan selector styling pendukung untuk field input peninjauan atasan seperti `.leave-review__fields`, label pendukung, dan styling grup approval agar tampilan dropdown pengganti dan textarea catatan tim tersusun rapi.

- Field pengganti tugas dan catatan tim memiliki jarak margin dan padding yang selaras dengan field lainnya.
- Tampilan form review tidak meluap keluar batas kartu kontainer di layar desktop maupun mobile.

```css
.leave-review__fields {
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

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestReviewRules

Perbarui unit test domain untuk aturan persetujuan cuti dengan penunjukan pengganti tugas dan catatan tim

Perbarui dan tambahkan skenario unit test method Review (atau Decide) pada domain LeaveRequest: (1) Menyetujui cuti dengan pengganti tugas saja berhasil; (2) Menyetujui cuti dengan catatan tim saja berhasil; (3) Menyetujui cuti dengan pengganti tugas dan catatan tim berhasil; (4) Menolak persetujuan jika keduanya tidak diisi (mengembalikan ErrHandoverOrTeamNoteRequired); (5) Menolak persetujuan jika pengganti tugas adalah pemohon cuti itu sendiri (mengembalikan ErrHandoverIsRequester).

- Test gagal jika method Review dipanggil dengan decision Approve saat HandoverEmployeeID nil/kosong dan TeamNote kosong.
- Test gagal jika HandoverEmployeeID bernilai sama dengan ID pemohon cuti.
- Test berhasil memverifikasi status StatusApproved, HandoverEmployeeID, dan TeamNote tersimpan pada entitas LeaveRequest.

```go
func TestApproveRequiresHandoverOrTeamNote(t *testing.T) {
	dimasID := "e-dimas"
	rinaID := "e-rina"
	// Keduanya kosong -> error
	if _, err := pending.Review(budi, DecisionApprove, "", nil, "", now); !errors.Is(err, ErrHandoverOrTeamNoteRequired) {
		t.Fatalf("want ErrHandoverOrTeamNoteRequired, got %v", err)
	}
	// Pengganti adalah pemohon -> error
	if _, err := pending.Review(budi, DecisionApprove, "", &rinaID, "", now); !errors.Is(err, ErrHandoverIsRequester) {
		t.Fatalf("want ErrHandoverIsRequester, got %v", err)
	}
	// Berhasil jika salah satu atau keduanya terisi
	got, err := pending.Review(budi, DecisionApprove, "OK", &dimasID, "Tolong backup Dimas", now)
	if err != nil || got.Status != StatusApproved || *got.HandoverEmployeeID != dimasID || got.TeamNote != "Tolong backup Dimas" {
		t.Fatalf("unexpected approve result: %+v, %v", got, err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestReviewRecordsTheBranchTask

Perbarui unit test application service untuk mencatat review persetujuan beserta input pengganti dan catatan tim

Perbarui TestReviewRecordsTheBranchTask dan helper pemanggilan Review pada service_test.go agar mengirimkan struct ReviewInput dengan field HandoverEmployeeID dan TeamNote. Tambahkan pengujian bahwa ReviewInput dengan pengganti valid dan/atau catatan tim berhasil dieksekusi dan dicatat jejaknya.

- Panggilan svc.Review dengan ReviewInput yang valid mengembalikan data cuti yang telah disetujui dengan data HandoverEmployeeID dan TeamNote yang tepat.
- Semua pemanggilan Review pada test case yang sudah ada (approve dan reject) diperbarui agar kompatibel dengan signature baru.

```go
func TestReviewWithHandoverAndTeamNote(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	dimas := "e-dimas"
	in := ReviewInput{
		Note:               "Disetujui",
		HandoverEmployeeID: &dimas,
		TeamNote:           "Dimas menggantikan tugas",
	}
	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, in)
	if err != nil {
		t.Fatalf("unexpected review error: %v", err)
	}
	if got.Status != domain.StatusApproved || *got.HandoverEmployeeID != dimas || got.TeamNote != in.TeamNote {
		t.Fatalf("unexpected reviewed request: %+v", got)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Perbarui pengujian integrasi database Store untuk persistensi handover_employee_id dan team_note

Perbarui pemanggilan persetujuan cuti pada TestCreateDecideAndTrace agar menyertakan HandoverEmployeeID dan TeamNote. Lakukan verifikasi bahwa field handover_employee_id dan team_note tersimpan dan terbaca kembali dari database Postgres, serta constraint CHECK check_approved_handover_or_team_note dan check_handover_not_requester bekerja sebagaimana mestinya.

- Kolom handover_employee_id dan team_note berhasil tersimpan saat query SaveDecision/UpdateReview dijalankan.
- Query FindByID/Request mengembalikan HandoverEmployeeID dan TeamNote sesuai data yang disimpan.
- Penyimpanan persetujuan mematuhi constraint database migrasi 000003.

```go
dimasID := "e-dimas"
approved, _ := loaded.Review(budi, domain.DecisionApprove, "OK", &dimasID, "Catatan tim dari atasan", now.Add(time.Hour))
if err := store.SaveDecision(ctx, approved, domain.TraceApprove); err != nil {
	t.Fatalf("approve: %v", err)
}
reloaded, err := store.Request(ctx, created.ID)
if err != nil || reloaded.HandoverEmployeeID == nil || *reloaded.HandoverEmployeeID != dimasID || reloaded.TeamNote != "Catatan tim dari atasan" {
	t.Fatalf("reloaded mismatch: %+v", reloaded)
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui HTTP handler test untuk persetujuan cuti dengan payload pengganti tugas dan catatan tim

Perbarui TestSubmitThenApprove pada handler_test.go agar mengirimkan JSON body yang memuat `handover_employee_id` dan/atau `team_note`. Tambahkan skenario pengujian HTTP failure ketika endpoint approve dipanggil tanpa menyertakan pengganti maupun catatan tim (memastikan response 400 Bad Request dengan code HANDOVER_OR_NOTE_REQUIRED).

- Request POST ke /api/v1/leave-requests/{id}/approve dengan body valid mengembalikan status 200 OK dan status data APPROVED.
- Request POST ke /api/v1/leave-requests/{id}/approve tanpa handover_employee_id dan team_note mengembalikan status 400 Bad Request.

```go
// Uji approve sukses dengan payload baru
bodyJSON := `{"handover_employee_id":"e-dimas","team_note":"Koordinasi dengan Dimas"}`
code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", bodyJSON)
if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
	t.Fatalf("approve: %d %v", code, body)
}

// Uji approve gagal jika keduanya kosong
code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
if code != http.StatusBadRequest {
	t.Fatalf("want 400 for empty handover and team note, got %d", code)
}
```

## S16 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx

Perbarui pengujian komponen LeaveReviewPanel untuk validasi dan pengiriman input pengganti tugas serta catatan tim

Perbarui pengujian pada leave-review-panel.test.tsx: (1) Teruskan prop `employees` ke `LeaveReviewPanel`; (2) Pastikan tombol 'Setujui' menampilkan pesan error validasi ketika atasan belum memilih pengganti maupun mengisi catatan tim; (3) Pastikan pemohon cuti tidak muncul dalam pilihan dropdown pengganti tugas; (4) Pastikan saat atasan memilih pengganti tugas dan/atau mengisi catatan tim, `approveLeaveRequest` dipanggil dengan objek input yang sesuai.

- Uji memverifikasi bahwa pengajuan persetujuan tanpa pengganti dan tanpa catatan tim memunculkan pesan error alert.
- Uji memverifikasi opsi pengganti tugas tidak mencakup nama pemohon cuti.
- Uji memverifikasi approveLeaveRequest menerima payload yang memuat handover_employee_id atau team_note ketika disetujui.

```tsx
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  { id: "e-budi", name: "Budi", role: "MANAGER" },
];

it("requires handover or team note when approving", async () => {
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={vi.fn()} />);
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Tunjuk pengganti tugas, tulis catatan untuk tim, atau keduanya saat menyetujui.");
});

it("approves with handover selected", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={onDecided} />);
  await userEvent.selectOptions(screen.getByLabelText(/Pengganti Tugas/i), "e-dimas");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("e-budi", "r1", expect.objectContaining({ handover_employee_id: "e-dimas" }));
  expect(onDecided).toHaveBeenCalled();
});
```

## Risiko

- Apakah penunjukan pengganti tugas (handover_employee_id) memerlukan validasi tambahan di database selain memastikan bukan pemohon itu sendiri (misalnya harus berstatus aktif atau berada di departemen/tim yang sama)?
- BPMN tidak menjelaskan apakah penolakan cuti (LV-004) diizinkan menyertakan catatan tim atau pengganti tugas; implementasi saat ini membatasi aturan pengganti/catatan tim hanya pada keputusan persetujuan (LV-003).
- Jika test double leavetest.Store belum mengimplementasikan UpdateReview/SaveDecision dengan field baru, unit test pada application service dan HTTP handler dapat gagal sebelum mock disesuaikan.
