# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_handover_and_team_note.up.sql

Tambah kolom handover_id dan team_note ke tabel leave_requests

Buat migrasi SQL baru (000003_handover_and_team_note.up.sql) untuk menambahkan kolom `handover_id` (TEXT REFERENCES employees(id)) dan `team_note` (TEXT NOT NULL DEFAULT '') pada tabel `leave_requests`. Tambahkan CHECK constraint pada tabel `leave_requests` untuk memastikan bahwa saat `status = 'APPROVED'`, setidaknya salah satu dari `handover_id IS NOT NULL` atau `team_note <> ''` terpenuhi (sesuai aturan GW-LV-PILIH-SPLIT), serta jika `handover_id` diisi maka tidak boleh sama dengan `employee_id` (sesuai aturan NOTE-LV-021).

- Migrasi 000003_handover_and_team_note.up.sql dapat dieksekusi tanpa error.
- Kolom handover_id dan team_note berhasil ditambahkan ke tabel leave_requests.
- Persetujuan cuti (status = 'APPROVED') ditolak oleh basis data jika handover_id bernilai NULL dan team_note kosong.
- Persetujuan cuti ditolak oleh basis data jika handover_id sama dengan employee_id.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests
    ADD CONSTRAINT chk_leave_requests_handover_or_team_note
    CHECK (
        status <> 'APPROVED' OR (
            (handover_id IS NOT NULL OR team_note <> '') AND
            (handover_id IS NULL OR handover_id <> employee_id)
        )
    );
```

## S2 [db] CREATE backend/migrations/000003_handover_and_team_note.down.sql

Rollback kolom handover_id dan team_note dari leave_requests

Buat file migrasi down untuk mencabut constraint dan kolom handover_id serta team_note dari tabel leave_requests jika dilakukan rollback.

- Migrasi 000003_handover_and_team_note.down.sql berhasil mengeksekusi rollback dan mengembalikan skema leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_leave_requests_handover_or_team_note;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS handover_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui pemetaan query Store untuk handover_id dan team_note

Perbarui pemetaan pembacaan dan pembaruan data pada Store Postgres: tambahkan kolom `handover_id` dan `team_note` pada query SELECT (seperti FindByID atau List/Permintaan Saya) serta method pembaruan status persetujuan saat manajer menyetujui permintaan cuti.

- Store mampu menyimpan nilai handover_id dan team_note saat persetujuan cuti dijalankan.
- Store mampu membaca kolom handover_id dan team_note ke dalam struct domain LeaveRequest saat query data cuti.

```go
// Modifikasi query update/approval atau query scan leave_requests:
// Contoh pada method approval / update:
const updateApprovalQuery = `
UPDATE leave_requests
SET status = $1, reviewer_id = $2, review_note = $3, handover_id = $4, team_note = $5, decided_at = $6
WHERE id = $7
RETURNING id, employee_id, start_date, end_date, days, reason, status, reviewer_id, review_note, handover_id, team_note, created_at, decided_at
`
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui domain model LeaveRequest dan validasi persetujuan

Tambahkan field `HandoverID *string` dan `TeamNote string` pada struct `LeaveRequest`. Definisikan error domain baru `ErrHandoverOrTeamNoteRequired` dan `ErrCannotHandoverToSelf`. Tambahkan method atau sesuaikan fungsi review/approval domain untuk memvalidasi syarat GW-LV-PILIH-SPLIT (harus ada salah satu atau keduanya: `handover_id` tidak kosong atau `team_note` tidak kosong) serta NOTE-LV-021 (`handover_id` tidak boleh sama dengan `employee_id`). Tambahkan konstanta trace `TraceHandover = "LV-021"` dan `TraceTeamNote = "LV-022"` jika diperlukan.

- LeaveRequest memiliki field HandoverID (*string) dan TeamNote (string).
- ValidateApproval mengembalikan ErrHandoverOrTeamNoteRequired jika tidak ada handoverID dan teamNote kosong.
- ValidateApproval mengembalikan ErrCannotHandoverToSelf jika handoverID sama dengan EmployeeID pemohon cuti.
- ValidateApproval tidak mengembalikan error jika handoverID valid bukan pemohon, atau jika teamNote terisi, atau keduanya.

```go
var (
	ErrHandoverOrTeamNoteRequired = errors.New("handover or team note is required")
	ErrCannotHandoverToSelf         = errors.New("cannot handover to self")
)

type LeaveRequest struct {
	ID           string     `json:"id"`
	EmployeeID   string     `json:"employee_id"`
	EmployeeName string     `json:"employee_name"`
	StartDate    time.Time  `json:"start_date"`
	EndDate      time.Time  `json:"end_date"`
	Days         int        `json:"days"`
	Reason       string     `json:"reason"`
	Status       Status     `json:"status"`
	ReviewerID   *string    `json:"reviewer_id,omitempty"`
	ReviewNote   string     `json:"review_note,omitempty"`
	HandoverID   *string    `json:"handover_id,omitempty"`
	TeamNote     string     `json:"team_note,omitempty"`
	CreatedAt    time.Time  `json:"created_at"`
	DecidedAt    *time.Time `json:"decided_at,omitempty"`
}

func (r LeaveRequest) ValidateApproval(handoverID *string, teamNote string) error {
	trimmedNote := strings.TrimSpace(teamNote)
	hasHandover := handoverID != nil && strings.TrimSpace(*handoverID) != ""
	if !hasHandover && trimmedNote == "" {
		return ErrHandoverOrTeamNoteRequired
	}
	if hasHandover && *handoverID == r.EmployeeID {
		return ErrCannotHandoverToSelf
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Approve

Perbarui application Service Review/Approve untuk handover dan team note

Perbarui struct input review/approval (misalnya `ReviewInput` atau `ApproveInput`) agar menerima `HandoverID *string` dan `TeamNote string`. Pada method approval di Service, validasi bahwa aktor adalah manajer dan bukan pemohon, muat data permintaan cuti dari Store, panggil validasi domain `ValidateApproval(in.HandoverID, in.TeamNote)`. Jika valid, delegasikan pembaruan status cuti beserta handover_id dan team_note ke Store.

- Method persetujuan menolak jika aktor bukan manajer atau merupakan pemohon sendiri.
- Method persetujuan memvalidasi input handover_id dan team_note melalui domain logic.
- Store.Approve dipanggil dengan parameter handover_id dan team_note saat input valid.

```go
type ApproveInput struct {
	Note       string  `json:"note"`
	HandoverID *string `json:"handover_id"`
	TeamNote   string  `json:"team_note"`
}

func (s Service) Approve(ctx context.Context, actorID, requestID string, in ApproveInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if actor.Role != domain.RoleManager {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID == actor.ID {
		return domain.LeaveRequest{}, domain.ErrCannotReviewOwnRequest
	}
	if err := req.ValidateApproval(in.HandoverID, in.TeamNote); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Approve(ctx, requestID, actor.ID, in.Note, in.HandoverID, strings.TrimSpace(in.TeamNote), s.Now())
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · approve

Perbarui HTTP handler approve dan pemetaan error

Perbarui payload decode pada handler `approve` untuk membaca `handover_id` dan `team_note`. Tambahkan pemetaan domain error `ErrHandoverOrTeamNoteRequired` dan `ErrCannotHandoverToSelf` ke dalam tabel failure/problem response (HTTP 422 Unprocessable Entity atau HTTP 400 Bad Request) dengan kode dan pesan kesalahan yang sesuai.

- Handler membaca `handover_id` dan `team_note` dari payload JSON request.
- Mengembalikan HTTP 422 dengan kode 'HANDOVER_OR_TEAM_NOTE_REQUIRED' jika keduanya tidak diisi.
- Mengembalikan HTTP 422 dengan kode 'CANNOT_HANDOVER_TO_SELF' jika handover_id merujuk pada pemohon cuti.
- Mengembalikan HTTP 200 dan data yang diperbarui saat request valid.

```go
type approveRequest struct {
	Note       string  `json:"note"`
	HandoverID *string `json:"handover_id"`
	TeamNote   string  `json:"team_note"`
}

// Tambahkan ke mapping failures:
// {domain.ErrHandoverOrTeamNoteRequired, http.StatusUnprocessableEntity, problem{"HANDOVER_OR_TEAM_NOTE_REQUIRED", "Pilih pengganti tugas, tulis catatan untuk tim, atau keduanya."}},
// {domain.ErrCannotHandoverToSelf, http.StatusUnprocessableEntity, problem{"CANNOT_HANDOVER_TO_SELF", "Pengganti tugas harus karyawan lain, bukan pemohon."}},

func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	var in approveRequest
	if !decode(w, r, &in) {
		return
	}
	id := r.PathValue("id")
	res, err := h.Service.Approve(r.Context(), actor(r), id, application.ApproveInput{
		Note:       in.Note,
		HandoverID: in.HandoverID,
		TeamNote:   in.TeamNote,
	})
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · approveLeaveRequest

Perbarui API client frontend untuk fungsi approve

Perbarui type request persetujuan cuti (`ApproveLeaveInput`) dan fungsi client `approveLeaveRequest` di frontend agar menyertakan parameter opsional `handover_id?: string | null` dan `team_note?: string` saat melakukan POST ke endpoint `/api/v1/leave-requests/${id}/approve`.

- Type ApproveLeaveInput memiliki properti handover_id dan team_note.
- approveLeaveRequest mengirimkan handover_id dan team_note dalam body JSON.

```ts
export interface ApproveLeaveInput {
  note?: string;
  handover_id?: string | null;
  team_note?: string;
}

export async function approveLeaveRequest(
  actorId: string,
  requestId: string,
  input: ApproveLeaveInput
): Promise<LeaveRequest> {
  return request<LeaveRequest>(`/api/v1/leave-requests/${requestId}/approve`, {
    method: 'POST',
    headers: { 'X-Actor-Id': actorId },
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui form persetujuan manajer untuk input pengganti tugas dan catatan tim

Perbarui komponen `LeaveReviewPanel` dan `ReviewItem` agar menerima daftar karyawan (`employees: Employee[]`). Pada `ReviewItem`, tambahkan state untuk `handoverId` (string) dan `teamNote` (string). Tambahkan elemen UI untuk memilih pengganti (dropdown `<select>` yang mengecualikan pemohon cuti, sesuai aturan NOTE-LV-021) serta input textarea untuk catatan tim (LV-022). Saat tombol setujui ditekan, lakukan validasi di sisi klien sesuai aturan GW-LV-PILIH-SPLIT: manajer harus memilih pengganti, mengisi catatan tim, atau keduanya (jika keduanya kosong, tampilkan pesan error "Pilih pengganti tugas, tulis catatan untuk tim, atau keduanya"). Panggil `approveLeaveRequest(actorId, request.id, { note, handover_id: handoverId || null, team_note: teamNote })`.

- Dropdown pengganti tugas hanya menampilkan karyawan selain pemohon cuti.
- Menekan tombol 'Setujui' tanpa memilih pengganti dan tanpa mengisi catatan tim menampilkan error validasi.
- Menyetujui dengan pengganti saja, catatan tim saja, atau keduanya berhasil memanggil approveLeaveRequest dengan payload yang sesuai.
- Menolak permintaan tetap memvalidasi catatan penolakan tanpa mewajibkan pengganti atau catatan tim.

```tsx
interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onDecided: (request: LeaveRequest) => void;
}

function ReviewItem({ actorId, request, employees, onDecided }: ReviewItemProps) {
  const [note, setNote] = useState("");
  const [handoverId, setHandoverId] = useState("");
  const [teamNote, setTeamNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const candidates = employees.filter((e) => e.id !== request.employeeId);

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "approve" && !handoverId && teamNote.trim() === "") {
      setError("Pilih pengganti tugas, tulis catatan untuk tim, atau keduanya.");
      return;
    }
    setBusy(true);
    try {
      const decided = decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, { note, handover_id: handoverId || null, team_note: teamNote })
        : await rejectLeaveRequest(actorId, request.id, note);
      onDecided(decided);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
    } finally {
      setBusy(false);
    }
  }
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan prop employees ke komponen LeaveReviewPanel

Perbarui pemanggilan `<LeaveReviewPanel ... />` di dalam `LeaveWorkspace` dengan menyertakan prop `employees={employees}` sehingga daftar kandidat pengganti tugas dapat digunakan oleh form review.

- `LeaveReviewPanel` menerima prop `employees` yang diambil dari daftar karyawan yang sudah dimuat.
- Komponen ter-render tanpa error TypeScript atau runtime.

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

Tampilkan kolom atau informasi pengganti tugas dan catatan tim pada daftar permintaan cuti

Perbarui komponen `LeaveList` untuk menampilkan informasi penunjukan pengganti tugas (`handoverName` atau nama pengganti jika tersedia) serta `teamNote` pada baris tabel atau rincian permintaan cuti, terutama untuk permintaan yang sudah berstatus 'Disetujui' (NOTE-LV-007).


```tsx
                  <tr>
                    {showEmployee && <th scope=
```

## S11 [style] MODIFY frontend/features/leave/leave.css · .leave-review__fields

Tambahkan aturan CSS untuk tata letak input pengganti tugas dan catatan tim di panel review

Tambahkan class CSS `.leave-review__fields` dan perbarui selector terkait pada `frontend/features/leave/leave.css` untuk menata input pemilihan pengganti tugas dan textarea catatan tim dalam kartu peninjauan manajer.

- Elemen input pengganti dan catatan tim tertata rapi vertikal/grid dengan jarak antar elemen yang konsisten.
- Label dan catatan petunjuk field menggunakan kontras dan ukuran font yang sesuai dengan variabel styling aplikasi.

```css
.leave-review__fields {
  display: grid;
  gap: 12px;
  margin-top: 8px;
}

.leave-review__fields label {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
  font-weight: 600;
}

.leave-review__hint {
  font-size: 0.8125rem;
  font-weight: normal;
  color: var(--color-ink-muted);
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestValidateApproval

Tambah unit test untuk validasi persetujuan cuti (handover dan team note)

Perbarui suite test domain pada `leave_request_test.go` untuk menguji fungsi `ValidateApproval` pada struct `LeaveRequest`. Uji skenario valid ketika hanya handover_id yang diisi, hanya team_note yang diisi, dan keduanya diisi. Uji skenario kegagalan: ketika keduanya kosong (`ErrHandoverOrTeamNoteRequired`) serta ketika handover_id sama dengan ID pemohon (`ErrCannotHandoverToSelf`) sesuai aturan GW-LV-PILIH-SPLIT dan NOTE-LV-021.

- `go test ./backend/internal/leave/domain/...` lolos tanpa error.
- Kasus keduanya kosong mengembalikan `ErrHandoverOrTeamNoteRequired`.
- Kasus `handover_id == req.EmployeeID` mengembalikan `ErrCannotHandoverToSelf`.

```go
func TestValidateApproval(t *testing.T) {
	req := LeaveRequest{EmployeeID: "e-rina"}
	dimas := "e-dimas"
	rina := "e-rina"

	cases := []struct {
		name     string
		handover *string
		note     string
		want     error
	}{
		{"handover only", &dimas, "", nil},
		{"team note only", nil, "Tolong cover sprint", nil},
		{"both filled", &dimas, "Tolong cover sprint", nil},
		{"both empty", nil, "   ", ErrHandoverOrTeamNoteRequired},
		{"self handover", &rina, "Catatan", ErrCannotHandoverToSelf},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			if err := req.ValidateApproval(c.handover, c.note); !errors.Is(err, c.want) {
				t.Fatalf("want %v, got %v", c.want, err)
			}
		})
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveWithHandoverAndTeamNote

Perbarui unit test application Service untuk persetujuan dengan handover dan team note

Perbarui test di `service_test.go` untuk menguji method `Approve` dengan struct `ApproveInput` yang menyertakan `HandoverID` dan `TeamNote`. Verifikasi bahwa pemanggilan yang valid menyimpan data persetujuan ke store dengan status approved, serta pemanggilan tanpa handover maupun team note mengembalikan `ErrHandoverOrTeamNoteRequired`.

- `go test ./backend/internal/leave/application/...` lolos pengujian.
- Field `HandoverID` dan `TeamNote` tersimpan dan terverifikasi pada model pengembalian.
- Error validasi dikembalikan saat input persetujuan tidak memenuhi syarat.

```go
func TestApproveWithHandoverAndTeamNote(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	hid := "e-dimas"
	got, err := svc.Approve(context.Background(), "e-budi", created.ID, ApproveInput{
		Note:       "OK",
		HandoverID: &hid,
		TeamNote:   "Dimas pegang tiket Rina",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved || *got.HandoverID != "e-dimas" || got.TeamNote != "Dimas pegang tiket Rina" {
		t.Fatalf("unexpected approval: %+v", got)
	}

	// Uji penolakan jika keduanya kosong
	_, err = svc.Approve(context.Background(), "e-budi", created.ID, ApproveInput{})
	if !errors.Is(err, domain.ErrHandoverOrTeamNoteRequired) {
		t.Fatalf("want ErrHandoverOrTeamNoteRequired, got %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui integration test HTTP handler untuk endpoint approve dengan payload handover_id dan team_note

Sesuaikan `TestSubmitThenApprove` pada `handler_test.go` agar payload POST ke `/api/v1/leave-requests/{id}/approve` menyertakan `handover_id` dan `team_note`. Tambahkan test case yang memverifikasi bahwa HTTP request tanpa keduanya menghasilkan status HTTP 422 Unprocessable Entity dengan kode error `HANDOVER_OR_TEAM_NOTE_REQUIRED`.

- `go test ./backend/internal/leave/adapter/http/...` lolos pengujian.
- Panggilan approve dengan payload kosong menghasilkan HTTP 422.
- Panggilan approve dengan `handover_id` atau `team_note` valid menghasilkan HTTP 200 dan status APPROVED.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Payload tanpa handover_id atau team_note harus ditolak 422
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422, got %d", code)
	}

	// Approve dengan handover_id dan team_note valid
	payload := `{"handover_id":"e-dimas","team_note":"Dimas gantikan tugas"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", payload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

## S15 [test] MODIFY frontend/lib/api.test.ts · approveLeaveRequest

Perbarui unit test API client frontend untuk approveLeaveRequest dengan opsi handover_id dan team_note

Perbarui file `frontend/lib/api.test.ts` untuk menguji pemanggilan fungsi `approveLeaveRequest` dengan menyertakan objek `ApproveLeaveInput` (`note`, `handover_id`, `team_note`). Pastikan URL, HTTP method, header `X-Actor-Id`, dan isi request body yang dikirim ke fetch sesuai.

- `pnpm test frontend/lib/api.test.ts` (atau `vitest run`) berhasil lulus.
- Request body persetujuan memuat `handover_id` dan `team_note` yang diserialisasi ke JSON.

```ts
it("sends handover_id and team_note in approveLeaveRequest", async () => {
  const fetchMock = reply(200, { data: { id: "r1", status: "APPROVED" } });

  const res = await approveLeaveRequest("e-budi", "r1", {
    note: "OK",
    handover_id: "e-dimas",
    team_note: "Dimas tangani tim",
  });

  expect(res).toEqual({ id: "r1", status: "APPROVED" });
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/approve");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-budi");
  expect(JSON.parse(init.body)).toEqual({
    note: "OK",
    handover_id: "e-dimas",
    team_note: "Dimas tangani tim",
  });
});
```

## S16 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui unit test komponen LeaveReviewPanel untuk pemilihan pengganti tugas dan catatan tim

Sesuaikan pengujian pada `frontend/features/leave/leave-review-panel.test.tsx` untuk menyediakan prop `employees: Employee[]`. Perbarui skenario approval agar menguji validasi form klien: jika manajer tidak memilih pengganti tugas dan tidak menulis catatan tim, tampilkan pesan peringatan 'Pilih pengganti tugas, tulis catatan untuk tim, atau keduanya' dan cegah pemanggilan API. Uji pula bahwa saat pengganti atau catatan tim diisi, fungsi `approveLeaveRequest` dipanggil dengan parameter yang benar.

- `pnpm test frontend/features/leave/leave-review-panel.test.tsx` lulus tanpa error.
- Alert peringatan muncul saat menyetujui tanpa pengganti maupun catatan tim.
- Pemohon sendiri (`e-rina`) tidak dapat dipilih sebagai pengganti tugas (opsi select tidak menyertakan pemohon).
- API `approveLeaveRequest` dipanggil dengan payload yang valid saat salah satu atau keduanya diisi.

```tsx
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  { id: "e-budi", name: "Budi", role: "MANAGER" },
];

it("requires handover or team note before approving", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest");
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={vi.fn()} />);
  const user = userEvent.setup();

  await user.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih pengganti tugas, tulis catatan untuk tim, atau keduanya.");
  expect(approve).not.toHaveBeenCalled();

  await user.selectOptions(screen.getByLabelText(/Tunjuk pengganti/i), "e-dimas");
  await user.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("e-budi", "r1", expect.objectContaining({ handover_id: "e-dimas" }));
});
```

## Risiko

- Apakah atasan wajib mengisi catatan tim jika pengganti tugas sudah dipilih, atau sebaliknya? Catatan BPMN menyatakan 'paling tidak salah satu', sehingga implementasi mengizinkan salah satu atau keduanya terisi.
- Apakah ada validasi bahwa karyawan yang ditunjuk sebagai pengganti (handover_id) harus aktif atau tidak sedang cuti pada rentang tanggal yang sama? BPMN saat ini hanya mensyaratkan karyawan lain dan bukan pemohon.
- Apakah pengganti tugas (handover_id) harus memiliki departemen atau peran yang sama dengan pemohon, atau boleh karyawan aktif manapun?
- Apakah pengganti tugas perlu memberikan konfirmasi persetujuan penerimaan tugas pengganti sebelum cuti berstatus approved, atau penunjukan sepihak oleh atasan sudah cukup?
- Apakah nama pengganti tugas perlu ditampilkan di daftar 'Permintaan saya' dengan me-resolve ID karyawan ke nama karyawan di backend atau frontend?
- Apakah karyawan pengganti tugas (LV-021) perlu memberikan konfirmasi/persetujuan kesediaan menggantikan tugas sebelum cuti resmi berstatus disetujui? Model BPMN saat ini tidak mendefinisikan alur konfirmasi oleh pengganti.
