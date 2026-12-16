# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_and_team_notes.up.sql

Tambah kolom handover_employee_id dan team_note pada tabel leave_requests

Membuat migration up baru untuk menambahkan kolom `handover_employee_id` yang mereferensikan tabel `employees(id)` dan `team_note` bertipe TEXT ke tabel `leave_requests`. Menambahkan constraint CHECK untuk memastikan pengganti bukan pemohon (`handover_employee_id <> employee_id`), serta constraint bahwa ketika status adalah 'APPROVED', setidaknya salah satu dari `handover_employee_id IS NOT NULL` atau `team_note <> ''` harus terpenuhi sesuai aturan gerbang inklusif BPMN.

- Migrasi 000003_handover_and_team_notes.up.sql berhasil dijalankan pada database postgres.
- Kolom `handover_employee_id` dan `team_note` ada pada tabel `leave_requests`.
- Percobaan menyimpan leave_request berstatus APPROVED tanpa handover_employee_id dan tanpa team_note ditolak oleh constraint.
- Percobaan menyimpan leave_request dengan handover_employee_id yang sama dengan employee_id ditolak oleh constraint.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_employee_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT chk_leave_requests_handover_not_self
        CHECK (handover_employee_id IS NULL OR handover_employee_id <> employee_id),
    ADD CONSTRAINT chk_leave_requests_approval_requirements
        CHECK (status <> 'APPROVED' OR handover_employee_id IS NOT NULL OR team_note <> '');
```

## S2 [db] CREATE backend/migrations/000003_handover_and_team_notes.down.sql

Rollback kolom handover_employee_id dan team_note

Membuat migration down untuk menghapus constraint `chk_leave_requests_approval_requirements`, `chk_leave_requests_handover_not_self`, serta kolom `handover_employee_id` dan `team_note` dari tabel `leave_requests`.

- Migrasi down berhasil dieksekusi tanpa error.
- Kolom `handover_employee_id` dan `team_note` terhapus dari tabel `leave_requests`.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_leave_requests_approval_requirements,
    DROP CONSTRAINT IF EXISTS chk_leave_requests_handover_not_self,
    DROP COLUMN IF EXISTS handover_employee_id,
    DROP COLUMN IF EXISTS team_note;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui mapping query baca dan update untuk handover_employee_id dan team_note

Perbarui method penyimpanan persisten (seperti fungsi query scan dan method update review/approval) pada `Store` agar membaca dan menulis `HandoverEmployeeID` (*string) dan `TeamNote` (string). Pastikan query UPDATE atau penyelesaian persetujuan menyertakan kolom baru tersebut ke tabel `leave_requests`.

- Store membaca nilai `handover_employee_id` dan `team_note` tanpa error saat fetch data cuti.
- Store berhasil memperbarui `handover_employee_id` dan `team_note` saat request disetujui.

```go
// In queries and scan functions within store.go:
// Example scan target inclusion:
// &req.HandoverEmployeeID, &req.TeamNote

// Update/Approve query statement adjustment:
const approveQuery = `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4,
    handover_employee_id = $5, team_note = $6, decided_at = $7
WHERE id = $1::uuid`;
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui entitas domain LeaveRequest dan tambahkan validasi persetujuan dengan handover dan catatan tim

Tambahkan konstanta trace BPMN baru (TraceHandover = "LV-021", TraceTeamNote = "LV-022"), error domain (ErrHandoverSelf, ErrApprovalRequirementNotMet), field `HandoverEmployeeID *string` dan `TeamNote string` pada struct `LeaveRequest`, serta fungsi validasi approval atau perbarui method review/approval domain untuk memeriksa aturan inklusif (saat APPROVED: pengganti bukan pemohon sendiri, dan minimal salah satu dari tunjuk pengganti atau catatan tim terisi).

- LeaveRequest memiliki field HandoverEmployeeID (*string) dan TeamNote (string).
- Validasi mengembalikan ErrHandoverSelf jika handoverID sama dengan EmployeeID pemohon.
- Validasi mengembalikan ErrApprovalRequirementNotMet jika handoverID kosong/nil dan teamNote kosong saat disetujui.

```go
const (
	TraceHandover = "LV-021"
	TraceTeamNote = "LV-022"
)

var (
	ErrHandoverSelf = errors.New("handover employee cannot be requester")
	ErrApprovalRequirementNotMet = errors.New("at least handover employee or team note must be provided")
)

type LeaveRequest struct {
	// existing fields...
	HandoverEmployeeID *string
	TeamNote           string
}

func (r LeaveRequest) ValidateApproval(handoverID *string, teamNote string) error {
	if handoverID != nil && *handoverID == r.EmployeeID {
		return ErrHandoverSelf
	}
	trimmedNote := strings.TrimSpace(teamNote)
	if (handoverID == nil || *handoverID == "") && trimmedNote == "" {
		return ErrApprovalRequirementNotMet
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui DTO ReviewInput dan method Service Approve/Review untuk memvalidasi handover dan team_note

Perbarui struct input review/approval (misalnya `ReviewInput` atau `ApproveInput`) agar menerima `HandoverEmployeeID *string` dan `TeamNote string`. Di dalam method approval pada `Service`, ambil permintaan cuti yang sedang diproses, jalankan validasi domain (pengganti bukan pemohon dan minimal satu dari pengganti/catatan diisi), lalu teruskan ke `Store.Update` atau fungsi approval terkait pada `Store`.

- ReviewInput memuat field HandoverEmployeeID (*string) dan TeamNote (string).
- Pemanggilan service approve dengan input yang melanggar aturan me-return domain error terkait.
- Service memanggil Store dengan menyertakan handover_employee_id dan team_note.

```go
type ReviewInput struct {
	Note               string  `json:"note"`
	HandoverEmployeeID *string `json:"handover_employee_id"`
	TeamNote           string  `json:"team_note"`
}

func (s Service) Approve(ctx context.Context, actorID string, requestID string, in ReviewInput) (domain.LeaveRequest, error) {
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.ValidateApproval(in.HandoverEmployeeID, in.TeamNote); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Approve(ctx, actorID, requestID, in.Note, in.HandoverEmployeeID, strings.TrimSpace(in.TeamNote), s.Now())
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Perbarui HTTP handler approve dan pemetaan error HTTP

Modifikasi handler `approve` atau decoding body pada rute `POST /api/v1/leave-requests/{id}/approve` agar men-decode payload yang berisi `handover_employee_id` dan `team_note`. Tambahkan mapping error domain `ErrHandoverSelf` dan `ErrApprovalRequirementNotMet` pada slice `failures` ke kode HTTP 422 Unprocessable Entity atau 400 Bad Request dengan pesan deskriptif bahasa Indonesia.

- Endpoint POST /api/v1/leave-requests/{id}/approve menerima JSON dengan handover_employee_id dan team_note.
- Mengembalikan status HTTP 422 dengan kode error APPROVAL_REQUIREMENT_NOT_MET jika keduanya kosong.
- Mengembalikan status HTTP 422 dengan kode error HANDOVER_SELF jika handover_employee_id adalah pemohon cuti itu sendiri.
- Mengembalikan status HTTP 200 dengan data leave request yang telah diperbarui jika valid.

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	// existing mappings...
	{domain.ErrHandoverSelf, http.StatusUnprocessableEntity, problem{"HANDOVER_SELF", "Pengganti tugas harus karyawan lain, bukan pemohon cuti."}},
	{domain.ErrApprovalRequirementNotMet, http.StatusUnprocessableEntity, problem{"APPROVAL_REQUIREMENT_NOT_MET", "Saat menyetujui, atasan harus menunjuk pengganti, menulis catatan untuk tim, atau keduanya."}},
}

func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	var in application.ReviewInput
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

Perbarui pemanggilan API approve di frontend client

Perbarui fungsi API frontend untuk approve leave request (misalnya `approveLeaveRequest` atau parameter payload review) agar menerima parameter opsional `handover_employee_id` dan `team_note`, dan mengirimkannya pada request body ke endpoint POST `/api/v1/leave-requests/{id}/approve`.

- Fungsi approve API client mengirimkan handover_employee_id dan team_note pada request body.
- Tipe payload approve mencakup kedua field baru tersebut.

```typescript
export interface ApproveLeaveRequestPayload {
  note?: string;
  handover_employee_id?: string | null;
  team_note?: string;
}

export async function approveLeaveRequest(
  id: string,
  payload: ApproveLeaveRequestPayload,
  actorId: string
): Promise<LeaveRequest> {
  const res = await fetch(`/api/v1/leave-requests/${id}/approve`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Actor-Id': actorId,
    },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json();
    throw new Error(err.message || 'Gagal menyetujui permintaan cuti');
  }
  const data = await res.json();
  return data.data;
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke LeaveReviewPanel

Perbarui komponen `LeaveWorkspace` agar meneruskan prop daftar karyawan (`employees`) ke komponen `LeaveReviewPanel`. Daftar ini diperlukan pada formulir peninjauan untuk memilih karyawan pengganti tugas (LV-021) selain pemohon cuti.

- LeaveReviewPanel menerima daftar employees dari state LeaveWorkspace
- Komponen LeaveWorkspace dapat di-render tanpa type error pada prop employees

```tsx
      {manager && (
        <LeaveReviewPanel
          actorId={actorId}
          employees={employees}
          requests={requests}
          onDecided={reload}
        />
      )}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Tambahkan input tunjuk pengganti dan catatan tim pada item review approval

Perbarui `LeaveReviewPanel` dan `ReviewItem` untuk mendukung tugas pengguna LV-021 (tunjuk pengganti) dan LV-022 (tulis catatan tim) di bawah inclusive gateway GW-LV-PILIH-SPLIT. Tambahkan state `handoverEmployeeId` dan `teamNote`. Tampilkan dropdown pemilihan karyawan pengganti tugas (memfilter pemohon cuti sehingga karyawan pengganti tidak bisa sama dengan pemohon) dan textarea catatan untuk tim. Saat atasan mengklik tombol 'Setujui', validasi di sisi UI bahwa minimal salah satu dari pengganti atau catatan tim diisi, lalu teruskan payload `{ note, handover_employee_id: handoverEmployeeId || null, team_note: teamNote }` ke fungsi `approveLeaveRequest`.

- Dropdown pengganti tugas hanya menampilkan karyawan selain pemohon cuti
- Persetujuan ditolak di UI jika pengganti belum dipilih dan catatan tim kosong
- Persetujuan berhasil dikirim jika salah satu atau keduanya (pengganti tugas dan catatan tim) terisi
- Payload yang dikirimkan ke endpoint approve menyertakan handover_employee_id dan team_note

```tsx
interface ReviewItemProps {
  actorId: string;
  employees: Employee[];
  request: LeaveRequest;
  onDecided: (decided: LeaveRequest) => void;
}

// di dalam ReviewItem:
const [handoverEmployeeId, setHandoverEmployeeId] = useState("");
const [teamNote, setTeamNote] = useState("");

const eligibleHandovers = employees.filter((e) => e.id !== request.employeeId);

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (decision === "approve" && !handoverEmployeeId && teamNote.trim() === "") {
    setError("Pilih karyawan pengganti, tulis catatan tim, atau keduanya untuk menyetujui.");
    return;
  }
  setBusy(true);
  try {
    const decided =
      decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, {
            note,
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

Tampilkan kolom pengganti tugas dan catatan tim pada daftar cuti

Perbarui tabel `LeaveList` untuk menampilkan informasi pengganti tugas (handover) dan catatan untuk tim (team note) pada baris permintaan cuti yang telah disetujui.

- Tabel permintaan cuti menampilkan kolom 'Pengganti' dan 'Catatan Tim'
- Baris yang disetujui dengan data pengganti dan catatan tim menampilkan nilai masing-masing atau tanda dash jika kosong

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
                <td>{r.handoverEmployeeName || r.handoverEmployeeId || "—"}</td>
                <td>{r.teamNote || "—"}</td>
                <td className="leave-muted">{r.reviewNote || "—"}</td>
              </tr>
            ))}
          </tbody>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan gaya CSS untuk form pemilihan pengganti dan catatan tim

Tambahkan kelas styling pendukung di `leave.css` untuk elemen form input approval baru seperti group field pengganti tugas dan catatan tim agar tampil rapi dan proporsional dalam kartu review.

- Elemen form approval fields memiliki tata letak teratur dengan pemisah visual yang konsisten
- Label dan kontrol input memiliki ukuran teks dan jarak yang sesuai dengan theme CSS

```css
.leave-review__approval-fields {
  display: grid;
  gap: 10px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed var(--color-line);
}

.leave-review__approval-fields label {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}

.leave-review__approval-fields select,
.leave-review__approval-fields textarea {
  font-size: 0.9375rem;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestApprovalRequirements

Uji aturan inklusif persetujuan cuti pada unit test domain

Tambahkan unit test baru `TestApprovalRequirements` pada `leave_request_test.go` untuk menguji metode validasi persetujuan (`ValidateApproval`). Uji kasus: (1) gagal jika pengganti dan catatan tim keduanya kosong (menghasilkan `ErrApprovalRequirementNotMet`), (2) gagal jika pengganti tugas sama dengan pemohon cuti (menghasilkan `ErrHandoverSelf`), (3) berhasil jika hanya menunjuk pengganti tugas yang valid (LV-021), (4) berhasil jika hanya menulis catatan untuk tim (LV-022), dan (5) berhasil jika mengisi keduanya sekaligus.

- Test `TestApprovalRequirements` lulus.
- Error `ErrApprovalRequirementNotMet` dikembalikan saat pengganti kosong dan team_note kosong.
- Error `ErrHandoverSelf` dikembalikan saat ID pengganti sama dengan ID pemohon.
- Validasi berhasil jika salah satu atau kedua input diisi dengan benar.

```go
func TestApprovalRequirements(t *testing.T) {
	req := LeaveRequest{EmployeeID: "e-rina"}
	dimas := "e-dimas"
	rina := "e-rina"

	if err := req.ValidateApproval(nil, ""); !errors.Is(err, ErrApprovalRequirementNotMet) {
		t.Fatalf("want ErrApprovalRequirementNotMet, got %v", err)
	}
	if err := req.ValidateApproval(&rina, "Semangat tim"); !errors.Is(err, ErrHandoverSelf) {
		t.Fatalf("want ErrHandoverSelf, got %v", err)
	}
	if err := req.ValidateApproval(&dimas, ""); err != nil {
		t.Fatalf("unexpected error with handover only: %v", err)
	}
	if err := req.ValidateApproval(nil, "Tolong handle deploy"); err != nil {
		t.Fatalf("unexpected error with team note only: %v", err)
	}
	if err := req.ValidateApproval(&dimas, "Tolong handle deploy"); err != nil {
		t.Fatalf("unexpected error with both: %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveWithHandoverAndTeamNote

Uji approval pada Service dengan validasi handover dan team note

Perbarui atau tambahkan pengujian pada `service_test.go` untuk menguji method `Approve`. Uji bahwa memanggil `Approve` tanpa pengganti dan tanpa catatan tim mengembalikan `ErrApprovalRequirementNotMet`, penunjukan pemohon sendiri mengembalikan `ErrHandoverSelf`, dan penunjukan pengganti tugas atau penulisan catatan tim yang valid berhasil memperbarui permintaan cuti.

- Test pada `service_test.go` berhasil dijalankan.
- `svc.Approve` menolak payload tanpa handover dan tanpa team note.
- `svc.Approve` menolak penunjukan diri sendiri sebagai pengganti.
- `svc.Approve` berhasil menyetujui saat ketentuan terpenuhi.

```go
func TestApproveRequirements(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	// Gagal jika keduanya kosong
	_, err := svc.Approve(context.Background(), "e-budi", created.ID, ReviewInput{})
	if !errors.Is(err, domain.ErrApprovalRequirementNotMet) {
		t.Fatalf("want ErrApprovalRequirementNotMet, got %v", err)
	}

	// Gagal jika menunjuk diri sendiri
	rina := "e-rina"
	_, err = svc.Approve(context.Background(), "e-budi", created.ID, ReviewInput{HandoverEmployeeID: &rina})
	if !errors.Is(err, domain.ErrHandoverSelf) {
		t.Fatalf("want ErrHandoverSelf, got %v", err)
	}

	// Berhasil jika memberikan catatan tim
	approved, err := svc.Approve(context.Background(), "e-budi", created.ID, ReviewInput{TeamNote: "Handle operasional"})
	if err != nil || approved.Status != domain.StatusApproved {
		t.Fatalf("unexpected result: %+v, %v", approved, err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui pengujian HTTP handler approve untuk menyertakan handover dan team note

Perbarui fungsi `TestSubmitThenApprove` pada `handler_test.go` agar payload POST ke endpoint `/api/v1/leave-requests/{id}/approve` mengirimkan JSON valid yang memuat `handover_employee_id` dan `team_note` (misalnya `{"handover_employee_id": "e-dimas", "team_note": "Tolong backup selama cuti"}`). Tambahkan pula uji kasus error status HTTP 422 untuk kasus tidak ada handover maupun team note (`APPROVAL_REQUIREMENT_NOT_MET`) dan penunjukan diri sendiri (`HANDOVER_SELF`).

- Request POST approve tanpa pengganti dan team note mengembalikan status 422.
- Request POST approve dengan `handover_employee_id` atau `team_note` valid mengembalikan status 200 dan status request 'APPROVED'.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Approval tanpa pengganti dan catatan tim harus ditolak (422)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422 when empty, got %d", code)
	}

	// Approval dengan pengganti valid
	approvePayload := `{"handover_employee_id":"e-dimas","team_note":"Tolong backup sprint"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approvePayload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Perbarui pengujian Store Postgres untuk menyimpan handover_employee_id dan team_note

Perbarui `TestCreateDecideAndTrace` pada `store_test.go` agar saat memanggil `SaveDecision` untuk persetujuan (Approve), objek permintaan cuti memiliki `HandoverEmployeeID` dan `TeamNote` yang valid. Verifikasi bahwa kolom baru tersebut tersimpan dan dapat dimuat kembali melalui `store.Request` atau `store.Requests`.

- `SaveDecision` berhasil menyimpan data `handover_employee_id` dan `team_note`.
- `store.Request` mengembalikan nilai `HandoverEmployeeID` dan `TeamNote` sesuai yang disimpan.
- Test integrasi `TestCreateDecideAndTrace` lulus tanpa pelanggaran constraint DB.

```go
	dimasID := "e-dimas"
	approved, _ := domain.Decide(loaded, budi, domain.DecisionApprove, "Disetujui", now.Add(time.Hour))
	approved.HandoverEmployeeID = &dimasID
	approved.TeamNote = "Catatan untuk tim terkait handover"
	if err := store.SaveDecision(ctx, approved, domain.TraceApprove); err != nil {
		t.Fatalf("approve: %v", err)
	}

	check, err := store.Request(ctx, created.ID)
	if err != nil || check.HandoverEmployeeID == nil || *check.HandoverEmployeeID != dimasID || check.TeamNote != "Catatan untuk tim terkait handover" {
		t.Fatalf("handover or team_note not saved properly: %+v", check)
	}
```

## S16 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Uji interaksi pemilihan pengganti dan catatan tim pada LeaveReviewPanel

Perbarui `leave-review-panel.test.tsx` agar meneruskan prop `employees` ke `LeaveReviewPanel`. Perbarui skenario pengujian tombol 'Setujui': (1) verifikasi tombol setujui gagal / memunculkan pesan validasi jika pengganti belum dipilih dan catatan tim kosong, (2) verifikasi saat atasan memilih pengganti tugas atau mengisi catatan tim, `approveLeaveRequest` dipanggil dengan payload yang sesuai (`handover_employee_id` dan `team_note`).

- Menampilkan pesan kesalahan jika mencoba menyetujui tanpa memilih pengganti dan tanpa mengisi catatan tim.
- Pemohon cuti tidak muncul dalam opsi pemilihan pengganti.
- `approveLeaveRequest` terpanggil dengan parameter yang benar saat catatan tim atau pengganti diisi.

```tsx
const sampleEmployees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  { id: "e-budi", name: "Budi", role: "MANAGER" },
];

it("validates handover or team note before approving", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest");
  render(<LeaveReviewPanel actorId="e-budi" employees={sampleEmployees} requests={[base]} onDecided={vi.fn()} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih karyawan pengganti, tulis catatan tim, atau keduanya untuk menyetujui.");
  expect(approve).not.toHaveBeenCalled();

  await userEvent.type(screen.getByLabelText(/catatan untuk tim/i), "Tolong backup ticket");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("e-budi", "r1", expect.objectContaining({
    team_note: "Tolong backup ticket"
  }));
});
```

## Risiko

- Apakah ada batasan panjang karakter tertentu untuk team_note (misalnya batas 500 karakter seperti reason) yang belum dispesifikasikan di catatan BPMN?
- Apakah karyawan pengganti (handover employee) harus memiliki peran tertentu (misalnya sesama RoleEmployee) atau memiliki departemen/tim yang sama dengan pemohon? BPMN hanya menyebutkan 'karyawan lain, bukan pemohon'.
- Apakah batas panjang karakter untuk team_note perlu dibatasi (seperti halnya reason cuti)? BPMN saat ini tidak menentukan batas panjang karakter catatan tim.
- Apakah nama karyawan pengganti (handoverEmployeeName) sudah diekspos oleh API backend atau hanya handover_employee_id yang tersedia pada respons/daftar cuti?
- Apakah penolakan cuti (REJECTED) juga diperbolehkan mengisi catatan untuk tim, atau hanya berlaku eksklusif pada jalur persetujuan (APPROVED)?
- Jika data karyawan pengganti tidak tersedia atau kosong di sistem saat proses review berlangsung, atasan wajib menulis catatan tim agar proses approval tidak terblokir.
- BPMN tidak mensyaratkan konfirmasi/persetujuan eksplisit dari karyawan yang ditunjuk sebagai pengganti tugas (LV-021) sebelum pengajuan cuti resmi disetujui.
