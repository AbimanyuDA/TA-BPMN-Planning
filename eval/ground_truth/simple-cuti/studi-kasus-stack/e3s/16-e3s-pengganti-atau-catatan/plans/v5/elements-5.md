# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_and_team_notes.up.sql

Tambah kolom pengganti (handover) dan catatan tim pada tabel leave_requests

Buat migrasi SQL baru untuk menambahkan kolom `handover_id` (merujuk ke `employees(id)`) dan `team_note` (tipe `TEXT NOT NULL DEFAULT ''`) pada tabel `leave_requests`. Tambahkan constraint CHECK agar jika `handover_id` diisi, nilainya tidak boleh sama dengan `employee_id` (sesuai aturan LV-021: pengganti bukan pemohon). Tambahkan pula constraint bahwa untuk status APPROVED, minimal salah satu dari `handover_id IS NOT NULL` atau `team_note <> ''` harus terpenuhi (sesuai aturan inclusive gateway GW-LV-PILIH-SPLIT).

- Migrasi 000003_handover_and_team_notes.up.sql dapat dijalankan tanpa error pada database PostgreSQL.
- Permintaan cuti dengan status APPROVED akan ditolak jika `handover_id` bernilai NULL dan `team_note` kosong.
- Permintaan cuti ditolak jika `handover_id` sama dengan `employee_id`.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT chk_handover_not_requester CHECK (handover_id IS NULL OR handover_id <> employee_id),
    ADD CONSTRAINT chk_approved_handover_or_team_note CHECK (
        status <> 'APPROVED' OR (handover_id IS NOT NULL OR team_note <> '')
    );
```

## S2 [db] CREATE backend/migrations/000003_handover_and_team_notes.down.sql

Rollback perubahan kolom pengganti dan catatan tim

Buat script rollback migrasi untuk menghapus constraint `chk_approved_handover_or_team_note`, constraint `chk_handover_not_requester`, serta kolom `team_note` dan `handover_id` dari tabel `leave_requests`.

- Migrasi 000003_handover_and_team_notes.down.sql dapat dieksekusi secara bersih dan mengembalikan skema tabel `leave_requests` seperti semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_approved_handover_or_team_note,
    DROP CONSTRAINT IF EXISTS chk_handover_not_requester,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS handover_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store.Create

Perbarui pemetaan kolom baru pada query SQL di Store

Sesuaikan operasi query SELECT, INSERT, atau UPDATE pada `store.go` (khususnya pembacaan entitas `LeaveRequest` dan mutasi status persetujuan yang menyimpan `handover_id` dan `team_note`) agar menyertakan kolom `handover_id` dan `team_note`.

- `handover_id` dan `team_note` tersimpan dan terbaca dengan benar saat transaksi persetujuan cuti diproses oleh adapter database.

```go
// Saat melakukan query atau update permintaan cuti yang disetujui:
// tx.Exec(ctx, `UPDATE leave_requests SET status = $1, reviewer_id = $2, review_note = $3, handover_id = $4, team_note = $5, decided_at = $6 WHERE id = $7`,
//     req.Status, req.ReviewerID, req.ReviewNote, req.HandoverID, req.TeamNote, req.DecidedAt, req.ID)

```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui entitas LeaveRequest, error domain, dan trace task baru

Tambahkan trace constants untuk task baru: `TraceAssignHandover = "LV-021"` dan `TraceWriteTeamNote = "LV-022"`. Tambahkan kolom `HandoverID *string` dan `TeamNote string` pada struct `LeaveRequest`. Definisikan error domain baru: `ErrHandoverCannotBeRequester` (ketika `handover_id` sama dengan `employee_id`), dan `ErrApprovalHandoverOrTeamNoteRequired` (ketika saat approval tidak ada `handover_id` maupun `team_note`). Tambahkan atau perbarui method domain untuk validasi aturan inclusive gateway GW-LV-PILIH-SPLIT dan task LV-021 / LV-022 saat approval.

- Struct `LeaveRequest` memiliki field `HandoverID *string` dan `TeamNote string`.
- Konstanta trace `TraceAssignHandover` bernilai "LV-021" dan `TraceWriteTeamNote` bernilai "LV-022" tersedia.
- Error `ErrHandoverCannotBeRequester` dan `ErrApprovalHandoverOrTeamNoteRequired` didefinisikan di package domain.

```go
const (
	TraceAssignHandover = "LV-021"
	TraceWriteTeamNote  = "LV-022"
)

var (
	ErrHandoverCannotBeRequester          = errors.New("pengganti tidak boleh pemohon cuti")
	ErrApprovalHandoverOrTeamNoteRequired = errors.New("wajib menunjuk pengganti atau menulis catatan untuk tim")
)

type LeaveRequest struct {
	ID           string
	EmployeeID   string
	EmployeeName string
	StartDate    time.Time
	EndDate      time.Time
	Days         int
	Reason       string
	Status       Status
	ReviewerID   *string
	ReviewNote   string
	HandoverID   *string
	TeamNote     string
	CreatedAt    time.Time
	DecidedAt    *time.Time
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · ReviewInput

Perbarui ReviewInput dan logika Service.Review untuk validasi pengganti dan catatan tim

Tambahkan field `HandoverID *string` dan `TeamNote string` pada struct `ReviewInput` di layer application. Pada method `Service.Review` (atau `Service.Approve`), apabila keputusan adalah approve (`DecisionApprove`), validasikan bahwa: (1) `HandoverID` jika ada tidak sama dengan `req.EmployeeID`, mengembalikan `domain.ErrHandoverCannotBeRequester`; (2) Minimal salah satu dari `HandoverID` (tidak nil dan tidak kosong) atau `strings.TrimSpace(TeamNote) != ""` harus ada, jika keduanya kosong kembalikan `domain.ErrApprovalHandoverOrTeamNoteRequired`. Set nilai `HandoverID` dan `TeamNote` pada objek `LeaveRequest` sebelum disimpan oleh `Store`.

- ReviewInput memuat `HandoverID` dan `TeamNote`.
- Approval tanpa pengganti dan tanpa catatan tim ditolak dengan `ErrApprovalHandoverOrTeamNoteRequired`.
- Approval dengan `HandoverID` yang sama dengan `EmployeeID` pemohon ditolak dengan `ErrHandoverCannotBeRequester`.
- Approval dengan salah satu atau kedua field terisi diteruskan ke Store.

```go
type ReviewInput struct {
	Note       string  `json:"note"`
	HandoverID *string `json:"handover_id"`
	TeamNote   string  `json:"team_note"`
}

// Pada validasi approval:
if decision == domain.DecisionApprove {
	teamNote := strings.TrimSpace(in.TeamNote)
	if (in.HandoverID == nil || *in.HandoverID == "") && teamNote == "" {
		return domain.LeaveRequest{}, domain.ErrApprovalHandoverOrTeamNoteRequired
	}
	if in.HandoverID != nil && *in.HandoverID == req.EmployeeID {
		return domain.LeaveRequest{}, domain.ErrHandoverCannotBeRequester
	}
	req.HandoverID = in.HandoverID
	req.TeamNote = teamNote
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · failures

Perbarui pemetaan error HTTP dan decoding payload pada approve handler

Daftarkan error baru `domain.ErrHandoverCannotBeRequester` dan `domain.ErrApprovalHandoverOrTeamNoteRequired` ke dalam slice `failures` dengan HTTP status 422 (Unprocessable Entity) atau 400 (Bad Request) serta pesan kesalahan yang sesuai. Pastikan handler `approve` membaca request body berupa JSON `application.ReviewInput` yang memuat `handover_id` dan `team_note`, lalu meneruskannya ke usecase review.

- Endpoint `POST /api/v1/leave-requests/{id}/approve` menerima JSON body dengan field opsional `handover_id` dan `team_note`.
- Mengembalikan status 422 dengan code `HANDOVER_CANNOT_BE_REQUESTER` bila handover_id sama dengan pemohon.
- Mengembalikan status 422 dengan code `HANDOVER_OR_TEAM_NOTE_REQUIRED` bila keduanya kosong saat approve.

```go
// Tambahkan pemetaan failure di slice failures:
{domain.ErrHandoverCannotBeRequester, http.StatusUnprocessableEntity, problem{
	Code: "HANDOVER_CANNOT_BE_REQUESTER",
	Message: "Pengganti tugas tidak boleh pemohon cuti.",
}},
{domain.ErrApprovalHandoverOrTeamNoteRequired, http.StatusUnprocessableEntity, problem{
	Code: "HANDOVER_OR_TEAM_NOTE_REQUIRED",
	Message: "Saat menyetujui, atasan wajib menunjuk pengganti atau menulis catatan tim.",
}},
```

## S7 [api] MODIFY frontend/lib/api.ts · approveLeaveRequest

Perbarui tipe data dan fungsi approveLeaveRequest pada klien API frontend

Perbarui tipe payload persetujuan pada `frontend/lib/api.ts` agar menyertakan `handover_id?: string | null` dan `team_note?: string`. Sesuaikan fungsi pemanggil API `approveLeaveRequest` agar mengirimkan payload tersebut dalam POST request ke endpoint `/api/v1/leave-requests/{id}/approve`.

- Tipe `ApproveLeaveInput` memuat `handover_id` dan `team_note`.
- Fungsi `approveLeaveRequest` mengirimkan `handover_id` dan `team_note` ke endpoint approve.

```tsx
export interface ApproveLeaveInput {
  note?: string;
  handover_id?: string | null;
  team_note?: string;
}

export async function approveLeaveRequest(id: string, input: ApproveLeaveInput): Promise<LeaveRequest> {
  return fetchApi(`/api/v1/leave-requests/${id}/approve`, {
    method: 'POST',
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui form persetujuan cuti dengan pilihan penunjukan pengganti tugas dan catatan tim

Sesuaikan `LeaveReviewPanel` dan `ReviewItem` agar menerima daftar `employees` dari `LeaveWorkspace`. Pada komponen `ReviewItem`, tambahkan input untuk memilih karyawan pengganti (`handoverId`) dan textarea catatan untuk tim (`teamNote`). Berdasarkan aturan gateway GW-LV-PILIH-SPLIT, LV-021, dan LV-022, daftar opsi pengganti tidak boleh menyertakan pemohon cuti (`request.employeeId`). Validasi di sisi klien sebelum memanggil `approveLeaveRequest`: jika keputusan adalah approve, pastikan salah satu atau keduanya (pengganti terpilih atau catatan tim tidak kosong) telah diisi; jika keduanya kosong, tampilkan pesan error "Pilih pengganti atau tulis catatan untuk tim sebelum menyetujui.". Kirimkan `{ note, handover_id: handoverId || null, team_note: teamNote }` ke fungsi `approveLeaveRequest`.

- Dropdown pengganti tugas (handover) merender karyawan lain selain pemohon cuti.
- Input catatan tim (teamNote) tersedia di panel peninjauan saat atasan ingin menyetujui permintaan cuti.
- Validasi menolak persetujuan jika atasan tidak memilih pengganti dan tidak mengisi catatan tim.
- Payload handover_id dan team_note berhasil dikirimkan ke fungsi approveLeaveRequest.

```tsx
export function LeaveReviewPanel({ actorId, requests, employees, onDecided }: LeaveReviewPanelProps) {
  // ...
  return (
    // ...
    <ReviewItem key={request.id} actorId={actorId} request={request} employees={employees} onDecided={onDecided} />
  );
}

function ReviewItem({ actorId, request, employees, onDecided }: ReviewItemProps) {
  const [note, setNote] = useState("");
  const [handoverId, setHandoverId] = useState("");
  const [teamNote, setTeamNote] = useState("");
  // ...
  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "approve" && !handoverId && teamNote.trim() === "") {
      setError("Pilih pengganti atau tulis catatan untuk tim sebelum menyetujui.");
      return;
    }
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    setBusy(true);
    try {
      const decided = decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, { note, handover_id: handoverId || null, team_note: teamNote })
        : await rejectLeaveRequest(actorId, request.id, note);
      onDecided(decided);
    } catch (e) { setError(e instanceof APIError ? e.message : "Gagal"); } finally { setBusy(false); }
  }
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke komponen LeaveReviewPanel

Perbarui instansiasi `<LeaveReviewPanel ... />` di dalam `LeaveWorkspace` dengan memberikan prop `employees={employees}` agar panel review dapat menampilkan daftar karyawan pengganti tugas (LV-021) tanpa pemohon.

- Prop employees berhasil di-pass ke LeaveReviewPanel dari state employees di LeaveWorkspace.
- Panel review dapat mengakses daftar lengkap karyawan tanpa melakukan fetching ulang terpisah.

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

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi pengganti tugas dan catatan tim pada tabel daftar cuti

Perbarui tabel riwayat permintaan cuti pada `LeaveList` untuk menampilkan kolom informasi pengganti tugas dan catatan tim yang telah diinput oleh atasan. Tambahkan kolom header 'Pengganti' dan 'Catatan Tim' atau gabungkan dalam detail catatan jika kolom terbatas. Berikan nilai fallback dash ('—') jika kolom `handoverId` atau `teamNote` kosong.

- Tabel permintaan cuti menampilkan kolom untuk pengganti tugas dan catatan tim.
- Permintaan yang disetujui menampilkan data pengganti dan catatan tim yang tersimpan.
- Permintaan yang belum disetujui atau tanpa pengganti/catatan tim menampilkan fallback strip ('—').

```tsx
                <thead>
                  <tr>
                    {showEmployee && <th scope="col">Karyawan</th>}
                    <th scope="col">Tanggal</th>
                    <th scope="col">Hari</th>
                    <th scope="col">Status</th>
                    <th scope="col">Pengganti</th>
                    <th scope="col">Catatan Tim</th>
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
                      <td className="leave-muted">{r.handoverName || r.handoverId || "—"}</td>
                      <td className="leave-muted">{r.teamNote || "—"}</td>
                    </tr>
                  ))}
                </tbody>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan styling untuk form field persetujuan (pengganti tugas dan catatan tim)

Tambahkan class CSS pendukung pada `frontend/features/leave/leave.css` untuk elemen form persetujuan di dalam `.leave-review__item`, seperti `.leave-review__approval-fields`, `.leave-review__field`, dan styling grid/gap antara dropdown pengganti dan textarea catatan tim.

- Field input pengganti tugas dan catatan tim tertata rapi dan responsif di dalam kartu peninjauan cuti.
- Styling konsisten dengan token warna dan spasi CSS yang ada (--color-line, --color-ink-muted, gap).

```css
.leave-review__approval-fields {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed var(--color-line);
}

.leave-review__field {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
}

.leave-review__field label {
  font-weight: 600;
  color: var(--color-ink-muted);
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestApproveHandoverAndTeamNoteValidation

Tambah unit test validasi handover dan catatan tim saat approval

Perbarui unit test domain untuk memverifikasi aturan inclusive gateway GW-LV-PILIH-SPLIT dan task LV-021/LV-022 pada fungsi domain saat persetujuan cuti. Uji skenario berikut: (1) Approval gagal dengan `ErrApprovalHandoverOrTeamNoteRequired` jika handover nil/kosong dan catatan tim kosong; (2) Approval gagal dengan `ErrHandoverCannotBeRequester` jika pengganti yang ditunjuk sama dengan pemohon (`req.EmployeeID`); (3) Approval berhasil jika hanya menunjuk pengganti valid; (4) Approval berhasil jika hanya mengisi catatan tim; (5) Approval berhasil jika menunjuk pengganti valid dan mengisi catatan tim sekaligus.

- `go test ./backend/internal/leave/domain` berhasil tanpa error.
- Percobaan approval tanpa pengganti dan tanpa catatan tim mengembalikan `ErrApprovalHandoverOrTeamNoteRequired`.
- Percobaan approval dengan handoverID sama dengan ID pemohon mengembalikan `ErrHandoverCannotBeRequester`.
- Approval dengan salah satu opsi atau keduanya terisi berhasil mengubah status dan data entitas dengan benar.

```go
func TestApproveHandoverAndTeamNoteValidation(t *testing.T) {
	dimasID := "e-dimas"
	rinaID := pending.EmployeeID

	// Gagal: tidak ada pengganti maupun catatan tim
	_, err := DecideApprove(pending, budi, nil, "  ", now)
	if !errors.Is(err, ErrApprovalHandoverOrTeamNoteRequired) {
		t.Fatalf("want ErrApprovalHandoverOrTeamNoteRequired, got %v", err)
	}

	// Gagal: pengganti adalah pemohon sendiri
	_, err = DecideApprove(pending, budi, &rinaID, "Catatan", now)
	if !errors.Is(err, ErrHandoverCannotBeRequester) {
		t.Fatalf("want ErrHandoverCannotBeRequester, got %v", err)
	}

	// Sukses: hanya pengganti
	got, err := DecideApprove(pending, budi, &dimasID, "", now)
	if err != nil || got.HandoverID == nil || *got.HandoverID != dimasID {
		t.Fatalf("expected success with handover only, got %+v, %v", got, err)
	}

	// Sukses: hanya catatan tim
	got, err = DecideApprove(pending, budi, nil, "Handle via tickets", now)
	if err != nil || got.TeamNote != "Handle via tickets" {
		t.Fatalf("expected success with team note only, got %+v, %v", got, err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestReviewApproveValidationAndTraces

Perbarui dan tambah unit test service approval untuk pengganti dan catatan tim

Perbarui pengujian pada usecase review/approval di `service_test.go`. Pastikan pemanggilan review dengan keputusan approve memverifikasi `ReviewInput.HandoverID` dan `ReviewInput.TeamNote`: menolak jika keduanya kosong (`domain.ErrApprovalHandoverOrTeamNoteRequired`), menolak jika handover sama dengan pemohon (`domain.ErrHandoverCannotBeRequester`), serta sukses menyimpan nilai handover dan team_note jika valid.

- `go test ./backend/internal/leave/application` lulus.
- Method service approval menolak payload kosong untuk pengganti dan catatan tim.
- Method service approval menolak pemohon sebagai pengganti tugas.
- Nilai `HandoverID` dan `TeamNote` tersimpan dengan benar pada model domain yang dikembalikan.

```go
func TestReviewApproveRequiresHandoverOrTeamNote(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)

	// Coba approve tanpa handover dan tanpa team_note
	_, err := svc.Approve(context.Background(), "e-budi", req.ID, ReviewInput{})
	if !errors.Is(err, domain.ErrApprovalHandoverOrTeamNoteRequired) {
		t.Fatalf("want ErrApprovalHandoverOrTeamNoteRequired, got %v", err)
	}

	// Coba approve dengan handover sama dengan requester (e-rina)
	reqID := "e-rina"
	_, err = svc.Approve(context.Background(), "e-budi", req.ID, ReviewInput{HandoverID: &reqID})
	if !errors.Is(err, domain.ErrHandoverCannotBeRequester) {
		t.Fatalf("want ErrHandoverCannotBeRequester, got %v", err)
	}

	// Sukses approve dengan handover e-dimas
	dimasID := "e-dimas"
	approved, err := svc.Approve(context.Background(), "e-budi", req.ID, ReviewInput{
		HandoverID: &dimasID,
		TeamNote:   "Tolong backup project alpha",
	})
	if err != nil || approved.HandoverID == nil || *approved.HandoverID != dimasID || approved.TeamNote != "Tolong backup project alpha" {
		t.Fatalf("approve failed: %+v, %v", approved, err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui handler HTTP test untuk menyertakan handover_id dan team_note saat approve

Sesuaikan pemanggilan endpoint `POST /api/v1/leave-requests/{id}/approve` pada `TestSubmitThenApprove` yang sebelumnya mengirimkan body `{}` agar mengirimkan payload valid berisi minimal salah satu dari `handover_id` atau `team_note`. Tambahkan test case baru untuk memverifikasi penolakan HTTP 422 jika body approve kosong atau jika `handover_id` sama dengan ID pemohon.

- `go test ./backend/internal/leave/adapter/http` lulus.
- POST approve tanpa payload mengembalikan HTTP status 422.
- POST approve dengan `handover_id` atau `team_note` valid mengembalikan HTTP status 200 dan data `status: APPROVED`.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Request approval tanpa handover atau team_note harus ditolak (422)
	badCode, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if badCode != http.StatusUnprocessableEntity {
		t.Fatalf("want 422 for empty handover/note, got %d", badCode)
	}

	// Request approval valid dengan pengganti dan catatan tim
	validApprove := `{"handover_id":"e-dimas","team_note":"Backup standby"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", validApprove)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Perbarui store integration test dengan persistensi handover_id dan team_note

Perbarui `TestCreateDecideAndTrace` pada `store_test.go` untuk menyertakan `handover_id` dan `team_note` saat melakukan keputusan approve dan menyimpannya melalui `store.SaveDecision`. Pastikan verifikasi query atau reload `store.Request` memeriksa bahwa kolom `handover_id` dan `team_note` tersimpan dan terbaca dengan benar dari database Postgres.

- `go test ./backend/internal/leave/adapter/postgres` berjalan sukses ketika `TEST_DATABASE_URL` tersedia.
- Data `handover_id` dan `team_note` tersimpan dan berhasil dibaca kembali dari Postgres.
- Constraint database `chk_approved_handover_or_team_note` dan `chk_handover_not_requester` tidak terlanggar.

```go
	handoverID := "e-dimas"
	approved, _ := domain.DecideApprove(loaded, budi, &handoverID, "Dimas covers alpha project", now.Add(time.Hour))
	if err := store.SaveDecision(ctx, approved, domain.TraceApprove); err != nil {
		t.Fatalf("approve: %v", err)
	}

	reloaded, err := store.Request(ctx, created.ID)
	if err != nil || reloaded.HandoverID == nil || *reloaded.HandoverID != "e-dimas" || reloaded.TeamNote != "Dimas covers alpha project" {
		t.Fatalf("reloaded mismatch: %+v, %v", reloaded, err)
	}
```

## S16 [test] MODIFY frontend/lib/api.test.ts · api

Tambah unit test api client untuk approveLeaveRequest dengan payload handover_id dan team_note

Tambahkan unit test di `frontend/lib/api.test.ts` untuk memverifikasi fungsi `approveLeaveRequest`. Pastikan fungsi mengirimkan request `POST` ke `/api/v1/leave-requests/{id}/approve` dengan header `X-Actor-Id` dan JSON body yang memuat `handover_id`, `team_note`, dan `note` opsional.

- `npm run test` pada `frontend/lib/api.test.ts` berhasil lulus.
- `fetch` terpanggil dengan endpoint `/api/v1/leave-requests/{id}/approve`, header `X-Actor-Id`, dan body JSON sesuai `ApproveLeaveInput`.

```ts
it("sends handover_id and team_note when approving a leave request", async () => {
  const fetchMock = reply(200, { data: { id: "r1", status: "APPROVED", handoverId: "e-dimas", teamNote: "Catatan" } });

  const result = await approveLeaveRequest("e-budi", "r1", {
    note: "OK",
    handover_id: "e-dimas",
    team_note: "Catatan",
  });

  expect(result).toMatchObject({ id: "r1", status: "APPROVED" });
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/approve");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-budi");
  expect(JSON.parse(init.body)).toEqual({ note: "OK", handover_id: "e-dimas", team_note: "Catatan" });
});
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui unit test LeaveReviewPanel untuk validasi input pengganti dan catatan tim

Perbarui test suite `LeaveReviewPanel`: berikan mock props `employees` (termasuk karyawan lain dan pemohon), uji bahwa pemohon tidak muncul dalam pilihan dropdown pengganti tugas (LV-021), uji bahwa tombol 'Setujui' menampilkan pesan error jika atasan belum memilih pengganti dan tidak mengisi catatan tim (GW-LV-PILIH-SPLIT), serta verifikasi bahwa pemanggilan `approveLeaveRequest` mengirimkan `handover_id` atau `team_note` yang diinput.

- `npm run test` pada `leave-review-panel.test.tsx` berhasil.
- Komponen menampilkan peringatan jika atasan mencoba menyetujui tanpa memilih pengganti atau mengisi catatan tim.
- Opsi pilihan pengganti tidak memuat karyawan yang sedang mengajukan cuti (`e-rina`).
- Setelah salah satu diisi, `approveLeaveRequest` dipanggil dengan parameter yang sesuai.

```tsx
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  { id: "e-budi", name: "Budi", role: "MANAGER" },
];

it("blocks approval if neither handover nor team note is filled", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest");
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={vi.fn()} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(screen.getByRole("alert")).toHaveTextContent("Pilih pengganti atau tulis catatan untuk tim sebelum menyetujui.");
  expect(approve).not.toHaveBeenCalled();
});

it("approves when handover or team note is provided, excluding requester from options", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={onDecided} />);

  // Pemohon cuti (Rina) tidak boleh ada di select options pengganti
  const select = screen.getByLabelText(/Tunjuk pengganti/i);
  expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
  expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

  await userEvent.selectOptions(select, "e-dimas");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", expect.objectContaining({ handover_id: "e-dimas" }));
  expect(onDecided).toHaveBeenCalled();
});
```

## Risiko

- Apakah catatan untuk tim (team_note) memiliki batas panjang karakter minimum atau maksimum tertentu? Saat ini hanya dibatasi tidak kosong ketika dipilih tanpa handover_id.
- Apakah catatan untuk tim (LV-022) memiliki batasan panjang karakter tertentu (seperti MaxReasonLength)? Saat ini domain hanya memastikan string tidak kosong jika handover_id tidak disediakan.
- Apakah nama karyawan pengganti tugas (handoverName) sudah disertakan langsung dalam entitas LeaveRequest dari backend atau frontend harus memetakan handoverId ke list employees secara manual pada LeaveList?
- Apakah atasan memerlukan konfirmasi penerimaan tugas terlebih dahulu dari karyawan pengganti yang ditunjuk sebelum cuti resmi berstatus disetujui, atau penunjukan berlaku langsung saat approval?
- Apakah catatan untuk tim (team_note) memiliki batas panjang karakter tertentu selain validasi tidak boleh kosong?
