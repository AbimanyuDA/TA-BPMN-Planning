# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_add_approval_delegate_and_team_note.up.sql

Tambahkan kolom delegate_id dan team_note serta constraint terkait pada tabel leave_requests

Buat migrasi baru untuk menambahkan kolom delegate_id (TEXT, nullable, foreign key ke employees(id)) dan team_note (TEXT, default '', not null) pada tabel leave_requests. Tambahkan constraint CHECK agar jika status = 'APPROVED', setidaknya salah satu dari delegate_id (NOT NULL) atau team_note (berisi teks bukan string kosong) harus terisi, serta constraint CHECK bahwa delegate_id tidak boleh sama dengan employee_id.

- Migrasi 000003_add_approval_delegate_and_team_note.up.sql dapat dijalankan tanpa error pada database PostgreSQL.
- Percobaan INSERT atau UPDATE data dengan status 'APPROVED' namun delegate_id bernilai NULL dan team_note kosong ('') ditolak oleh constraint database.
- Percobaan INSERT atau UPDATE data dengan delegate_id sama dengan employee_id ditolak oleh constraint check_delegate_not_applicant.

```sql
ALTER TABLE leave_requests
    ADD COLUMN delegate_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_delegate_not_applicant CHECK (delegate_id IS NULL OR delegate_id <> employee_id),
    ADD CONSTRAINT check_approval_details CHECK (
        status <> 'APPROVED' OR (delegate_id IS NOT NULL OR team_note <> '')
    );
```

## S2 [db] CREATE backend/migrations/000003_add_approval_delegate_and_team_note.down.sql

Rollback kolom delegate_id dan team_note beserta constraint-nya

Buat file rollback untuk migrasi 000003 guna menghapus constraint check_approval_details, check_delegate_not_applicant, serta menghapus kolom delegate_id dan team_note dari tabel leave_requests.

- Migrasi rollback 000003_add_approval_delegate_and_team_note.down.sql dapat dieksekusi dengan sukses mengembalikan skema tabel leave_requests ke kondisi sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_approval_details,
    DROP CONSTRAINT IF EXISTS check_delegate_not_applicant,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS delegate_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui pemetaan kolom delegate_id dan team_note pada query simpan dan baca di Store

Perbarui query SELECT dan UPDATE (khususnya saat Approve/Decide atau GetByID/List) di Store agar menyertakan kolom delegate_id dan team_note. Pastikan nilai delegate_id (bisa bernilai nil/NULL) dan team_note terpetakan secara tepat ke domain model LeaveRequest.

- Fungsi Store yang menangani pembaruan data persetujuan cuti menyimpan delegate_id dan team_note ke PostgreSQL.
- Fungsi pembacaan data cuti memetakan kolom delegate_id dan team_note ke struct domain tanpa error.

```go
// Contoh penyesuaian pada scan atau update persetujuan cuti:
_, err := tx.Exec(ctx, `
	UPDATE leave_requests
	SET status = $1, reviewer_id = $2, review_note = $3, delegate_id = $4, team_note = $5, decided_at = $6
	WHERE id = $7::uuid`,
	req.Status, req.ReviewerID, req.ReviewNote, req.DelegateID, req.TeamNote, req.DecidedAt, req.ID,
)
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui domain model LeaveRequest dan validasi persetujuan cuti

Tambahkan field `DelegateID *string` dan `TeamNote string` pada struct `LeaveRequest`. Definisikan error domain baru `ErrApprovalDetailsRequired` dan `ErrDelegateSelf`. Perbarui method atau fungsi validasi persetujuan (`Approve` atau fungsi terkait) agar memastikan bahwa ketika status disetujui, setidaknya salah satu dari `DelegateID` (tidak bernilai nil atau kosong) atau `TeamNote` (string tidak kosong setelah di-trim) harus diisi. Selain itu, jika `DelegateID` diisi, nilainya tidak boleh sama dengan `EmployeeID` pemohon cuti.

- Fungsi approval mengembalikan error `ErrApprovalDetailsRequired` jika delegateID nil/kosong dan teamNote kosong.
- Fungsi approval mengembalikan error `ErrDelegateSelf` jika delegateID sama dengan EmployeeID pemohon.
- Fungsi approval berhasil jika salah satu atau kedua delegateID dan teamNote diisi valid.

```go
var (
	ErrApprovalDetailsRequired = errors.New("approval details required: delegate or team note")
	ErrDelegateSelf            = errors.New("delegate cannot be the applicant")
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
	DelegateID   *string
	TeamNote     string
	CreatedAt    time.Time
	DecidedAt    *time.Time
}

func (r *LeaveRequest) Approve(reviewer Employee, note string, delegateID *string, teamNote string, now time.Time) error {
	if reviewer.Role != RoleManager {
		return ErrForbidden
	}
	teamNote = strings.TrimSpace(teamNote)
	if (delegateID == nil || *delegateID == "") && teamNote == "" {
		return ErrApprovalDetailsRequired
	}
	if delegateID != nil && *delegateID == r.EmployeeID {
		return ErrDelegateSelf
	}
	r.Status = StatusApproved
	r.ReviewerID = &reviewer.ID
	r.ReviewNote = note
	r.DelegateID = delegateID
	r.TeamNote = teamNote
	r.DecidedAt = &now
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · ReviewInput

Perbarui struct input review dan validasi pada Service.Decide / Service.Approve

Perbarui struct input pada application layer (misalnya `ReviewInput` atau parameter pada method `Approve` / `Decide`) dengan menambahkan field `DelegateID *string` dan `TeamNote string`. Jika `DelegateID` diisi, verifikasi bahwa karyawan pengganti tersebut ada di sistem melalui Store. Pastikan data `DelegateID` dan `TeamNote` diteruskan ke domain model serta disimpan saat pemanggilan Store.

- Service memvalidasi keberadaan delegate jika `DelegateID` disertakan.
- Service meneruskan `DelegateID` dan `TeamNote` ke domain method `Approve`.
- Data persetujuan berhasil diperbarui di Store dengan event trace yang sesuai.

```go
type ReviewInput struct {
	Note       string  `json:"note"`
	DelegateID *string `json:"delegate_id"`
	TeamNote   string  `json:"team_note"`
}

func (s Service) Approve(ctx context.Context, actorID, requestID string, in ReviewInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.GetByID(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if in.DelegateID != nil && *in.DelegateID != "" {
		if _, err := s.Store.GetEmployeeByID(ctx, *in.DelegateID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	if err := req.Approve(actor, in.Note, in.DelegateID, in.TeamNote, s.Now()); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, req, domain.TraceApprove)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · approve

Perbarui HTTP handler approve dan mapping error domain baru

Perbarui payload decode pada handler `approve` (atau review handler) untuk membaca `delegate_id` dan `team_note`. Perbarui mapping daftar `failures` agar `domain.ErrApprovalDetailsRequired` dipetakan ke HTTP 422/400 dengan kode error `APPROVAL_DETAILS_REQUIRED` ("Tunjuk pengganti atau tulis catatan tim") dan `domain.ErrDelegateSelf` ke kode error `INVALID_DELEGATE` ("Pengganti tidak boleh diri sendiri").

- Permintaan POST ke `/api/v1/leave-requests/{id}/approve` dapat membaca `delegate_id` dan `team_note` dari request body.
- Jika `ErrApprovalDetailsRequired` terjadi, API mengembalikan status 422 dengan problem code `APPROVAL_DETAILS_REQUIRED`.
- Jika `ErrDelegateSelf` terjadi, API mengembalikan status 422 dengan problem code `INVALID_DELEGATE`.

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	// existing mappings...
	{domain.ErrApprovalDetailsRequired, http.StatusUnprocessableEntity, problem{"APPROVAL_DETAILS_REQUIRED", "Pilih pengganti atau tulis catatan tim."}},
	{domain.ErrDelegateSelf, http.StatusUnprocessableEntity, problem{"INVALID_DELEGATE", "Pengganti tidak boleh pemohon cuti."}},
}

func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.ReviewInput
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

Perbarui fungsi API client frontend untuk menyertakan delegateId dan teamNote saat approve

Perbarui tipe parameter fungsi pemanggilan API approve cuti di `frontend/lib/api.ts` agar menerima `delegate_id?: string | null` dan `team_note?: string` dalam request body saat mengirimkan POST ke `/api/v1/leave-requests/${id}/approve`.

- Fungsi `approveLeaveRequest` mengirimkan `delegate_id` dan `team_note` dalam body JSON ke backend.
- Type definition TypeScript mencakup field opsional `delegate_id` dan `team_note`.

```typescript
export interface ApproveLeaveInput {
  note?: string;
  delegate_id?: string | null;
  team_note?: string;
}

export async function approveLeaveRequest(id: string, input: ApproveLeaveInput): Promise<LeaveRequest> {
  return fetchApi<LeaveRequest>(`/api/v1/leave-requests/${id}/approve`, {
    method: 'POST',
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan (employees) ke komponen LeaveReviewPanel

Perbarui pemanggilan komponen LeaveReviewPanel pada LeaveWorkspace agar meneruskan properti `employees={employees}`. Properti ini dibutuhkan oleh form persetujuan manajer untuk menampilkan pilihan kandidat pengganti tugas (LV-021) tanpa menyertakan pemohon cuti itu sendiri.

- LeaveReviewPanel menerima prop `employees` dari LeaveWorkspace
- Daftar karyawan yang tersedia diteruskan tanpa error kompilasi TypeScript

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

Perbarui LeaveReviewPanel dan ReviewItem untuk input penunjukan pengganti dan catatan tim saat menyetujui

Perbarui antarmuka `LeaveReviewPanelProps` dan `ReviewItemProps` untuk menyertakan `employees: Employee[]`. Pada `ReviewItem`, tambahkan state `delegateId` dan `teamNote`. Sebelum memanggil `approveLeaveRequest(request.id, { note, delegate_id: delegateId || null, team_note: teamNote })`, tambahkan validasi klien: saat menyetujui, atasan wajib memilih pengganti (bukan pemohon), menulis catatan untuk tim, atau keduanya. Tampilkan field pilihan dropdown untuk pengganti tugas (menyaring `employees` agar tidak menampilkan pemohon cuti `request.employeeId`) dan textarea untuk catatan tim.

- Dropdown pengganti tugas tidak menampilkan nama pemohon cuti
- Persetujuan ditolak di klien dengan pesan error jika pengganti tidak dipilih dan catatan tim kosong
- Fungsi `approveLeaveRequest` dipanggil dengan objek input berisikan `delegate_id` dan `team_note`
- Form mengizinkan persetujuan jika hanya pengganti yang diisi, hanya catatan tim yang diisi, atau keduanya diisi

```tsx
  const [delegateId, setDelegateId] = useState("");
  const [teamNote, setTeamNote] = useState("");
  const candidates = employees.filter((e) => e.id !== request.employeeId);

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "approve" && !delegateId && teamNote.trim() === "") {
      setError("Pilih pengganti atau tulis catatan tim untuk menyetujui.");
      return;
    }
    setBusy(true);
    try {
      const decided =
        decision === "approve"
          ? await approveLeaveRequest(request.id, {
              note: note.trim(),
              delegate_id: delegateId || null,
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

Tampilkan kolom Pengganti dan Catatan Tim pada tabel daftar cuti

Perbarui tabel pada `LeaveList` untuk menampilkan kolom baru berupa `Pengganti` (menampilkan nama pengganti atau tanda strip '—' jika tidak ada) dan `Catatan Tim` pada baris data permintaan cuti yang telah disetujui.

- Kolom 'Pengganti' dan 'Catatan Tim' muncul pada tabel
- Menampilkan nilai pengganti dan catatan tim untuk cuti yang disetujui, atau '—' jika kosong

```tsx
              <table className="leave-table">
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
                      <td>{r.delegateName || r.delegateId || "—"}</td>
                      <td>{r.teamNote || "—"}</td>
                      <td className="leave-muted">{r.reviewNote || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan class CSS untuk form penunjukan pengganti dan catatan tim pada panel review

Tambahkan style CSS untuk elemen form tambahan pada review panel, seperti container field approval (`.leave-review__approval-fields`), styling label keterangan, dan spacing antar input.

- Bagian input penunjukan pengganti dan catatan tim memiliki layout terpisah dan berjarak konsisten dengan elemen review lainnya
- Tampilan form responsif dan tidak merusak layout item review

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
}

.leave-review__field label {
  font-size: 0.875rem;
  font-weight: 500;
  color: var(--color-ink);
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestApproveValidation

Perbarui unit test domain untuk aturan penunjukan pengganti dan catatan tim saat persetujuan

Perbarui atau tambahkan unit test di leave_request_test.go untuk memverifikasi pemanggilan method Approve():
1. Menolak persetujuan jika delegateID kosong/nil dan teamNote kosong (menghasilkan domain.ErrApprovalDetailsRequired).
2. Menolak persetujuan jika delegateID sama dengan EmployeeID pemohon (menghasilkan domain.ErrDelegateSelf).
3. Berhasil menyetujui jika hanya delegateID (bukan pemohon) yang diisi dan teamNote kosong.
4. Berhasil menyetujui jika delegateID bernilai nil/kosong namun teamNote diisi.
5. Berhasil menyetujui jika keduanya (delegateID dan teamNote) diisi secara bersamaan.

- `go test ./backend/internal/leave/domain` berhasil tanpa error.
- Kasus tanpa delegate dan tanpa team note menghasilkan `ErrApprovalDetailsRequired`.
- Kasus dengan delegate sama dengan pemohon menghasilkan `ErrDelegateSelf`.
- Kasus dengan salah satu atau kedua field terisi menghasilkan approval berstatus `APPROVED`.

```go
func TestApproveRequiresDelegateOrTeamNote(t *testing.T) {
	dimas := "e-dimas"
	rinaID := rina.ID
	cases := []struct {
		name     string
		delegate *string
		note     string
		want     error
	}{
		{"neither provided", nil, "   ", ErrApprovalDetailsRequired},
		{"delegate is applicant", &rinaID, "Catatan", ErrDelegateSelf},
		{"delegate only", &dimas, "", nil},
		{"team note only", nil, "Catatan tim pengganti", nil},
		{"both provided", &dimas, "Catatan tim pengganti", nil},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			req, _ := NewRequest(rina, day(17), day(19), "Acara", now)
			err := req.Approve(budi, "OK", c.delegate, c.note, now)
			if !errors.Is(err, c.want) {
				t.Fatalf("want %v, got %v", c.want, err)
			}
		})
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveServiceValidation

Perbarui unit test application service untuk validasi delegateId dan teamNote

Perbarui pengujian persetujuan cuti pada application/service_test.go. Tambahkan pengujian yang memverifikasi bahwa `Service.Approve` berhasil mengeksekusi input dengan delegate_id dan team_note valid, menolak jika delegate ID tidak ditemukan di store, serta memanggil update dengan data baru tersebut.

- `go test ./backend/internal/leave/application` berhasil lolos.
- Persetujuan dengan `DelegateID` dan `TeamNote` tersimpan dengan benar di struct domain hasil keluaran service.
- Persetujuan dengan `DelegateID` tidak valid mengembalikan error not found.

```go
func TestApproveWithDelegateAndTeamNote(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)

	dimasID := "e-dimas"
	approved, err := svc.Approve(context.Background(), "e-budi", req.ID, ReviewInput{
		Note:       "Disetujui",
		DelegateID: &dimasID,
		TeamNote:   "Tolong backup pekerjaan Rina",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if approved.Status != domain.StatusApproved || *approved.DelegateID != dimasID || approved.TeamNote != "Tolong backup pekerjaan Rina" {
		t.Fatalf("unexpected approved request: %+v", approved)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui integration test HTTP handler untuk payload approve dan skenario penolakan validasi

Perbarui pengujian `TestSubmitThenApprove` pada `handler_test.go` agar mengirimkan JSON payload yang menyertakan `delegate_id` atau `team_note`. Tambahkan test case untuk memverifikasi respon HTTP 422 `APPROVAL_DETAILS_REQUIRED` jika kedua field kosong, serta respon `INVALID_DELEGATE` jika pemohon dijadikan pengganti.

- `go test ./backend/internal/leave/adapter/http` lulus.
- Payload approve kosong mengembalikan status code 422.
- Payload approve dengan data pengganti dan catatan tim mengembalikan 200 OK dengan status 'APPROVED'.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Empty approve payload should fail validation
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422 for empty approve payload, got %d", code)
	}

	// Valid approve with team_note
	validApprove := `{"team_note": "Dimas meng-cover sprint ini", "delegate_id": "e-dimas"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", validApprove)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Perbarui integrasi Store database Postgres untuk delegate_id dan team_note

Perbarui pengujian `TestCreateDecideAndTrace` pada `store_test.go` untuk menyertakan `delegate_id` (misalnya 'e-dimas') dan `team_note` saat melakukan simpan persetujuan, serta pastikan query baca memuat kembali kedua nilai tersebut.

- `go test ./backend/internal/leave/adapter/postgres` berjalan sukses ketika TEST_DATABASE_URL disediakan.
- Kolom delegate_id dan team_note tersimpan dan terbaca kembali dari database secara konsisten.

```go
    dimasID := "e-dimas"
    approved := loaded
    if err := approved.Approve(budi, "OK", &dimasID, "Catatan tim backup", now.Add(time.Hour)); err != nil {
        t.Fatalf("domain approve: %v", err)
    }
    if err := store.SaveDecision(ctx, approved, domain.TraceApprove); err != nil {
        t.Fatalf("approve: %v", err)
    }
    reloaded, err := store.Request(ctx, created.ID)
    if err != nil || reloaded.DelegateID == nil || *reloaded.DelegateID != dimasID || reloaded.TeamNote != "Catatan tim backup" {
        t.Fatalf("reload check failed: %v %+v", err, reloaded)
    }
```

## S16 [test] MODIFY frontend/lib/api.test.ts

Perbarui unit test api client untuk approveLeaveRequest dengan delegate_id dan team_note

Tambahkan unit test di `frontend/lib/api.test.ts` untuk memverifikasi pemanggilan fungsi `approveLeaveRequest` yang mengirimkan request body berisi `delegate_id` dan `team_note` ke endpoint `/api/v1/leave-requests/:id/approve`.

- `pnpm test frontend/lib/api.test.ts` (atau vitest) berhasil lolos.
- Body request POST terbukti menyertakan `delegate_id` dan `team_note`.

```ts
  it("sends delegate_id and team_note when approving leave request", async () => {
    const fetchMock = reply(200, { data: { id: "r1", status: "APPROVED" } });

    await approveLeaveRequest("r1", {
      note: "Disetujui",
      delegate_id: "e-dimas",
      team_note: "Koordinasi dengan Dimas",
    });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leave-requests/r1/approve");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({
      note: "Disetujui",
      delegate_id: "e-dimas",
      team_note: "Koordinasi dengan Dimas",
    });
  });
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx

Perbarui test LeaveReviewPanel untuk validasi input penunjukan delegasi dan catatan tim

Perbarui test `LeaveReviewPanel` agar meneruskan prop `employees` ke komponen. Tambahkan pengujian:
1. Munculnya pesan error validasi ketika tombol 'Setujui' diklik tanpa memilih delegasi maupun mengisi catatan tim.
2. Berhasil memanggil `approveLeaveRequest` saat pengganti dipilih (LV-021).
3. Berhasil memanggil `approveLeaveRequest` saat hanya catatan tim diisi (LV-022).
4. Dropdown pilihan pengganti tidak memuat nama pemohon cuti itu sendiri.

- `pnpm test frontend/features/leave/leave-review-panel.test.tsx` lulus tanpa kegagalan.
- Error validasi tampil ketika atasan menyetujui tanpa memilih pengganti atau mengisi catatan tim.
- Pemohon ('Rina') tidak muncul dalam opsi pilihan pengganti tugas.

```tsx
  const mockEmployees: api.Employee[] = [
    { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
    { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
    { id: "e-budi", name: "Budi", role: "MANAGER" },
  ];

  it("prevents approval without delegate or team note", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest");
    render(<LeaveReviewPanel actorId="e-budi" employees={mockEmployees} requests={[base]} onDecided={vi.fn()} />);

    await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

    expect(screen.getByText(/Pilih pengganti atau tulis catatan tim/i)).toBeInTheDocument();
    expect(approve).not.toHaveBeenCalled();
  });

  it("approves when delegate is selected", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
    render(<LeaveReviewPanel actorId="e-budi" employees={mockEmployees} requests={[base]} onDecided={vi.fn()} />);

    await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

    expect(approve).toHaveBeenCalledWith("r1", expect.objectContaining({ delegate_id: "e-dimas" }));
  });
```

## Risiko

- Apakah ada batasan panjang karakter tertentu untuk team_note (misalnya seperti reason yang dibatasi 1-500 karakter)? BPMN tidak mencantumkan limit panjang karakter untuk catatan tim.
- Apakah atasan hanya boleh menunjuk karyawan dari departemen/tim yang sama sebagai pengganti, atau bebas memilih karyawan mana saja selain pemohon?
- Jika data pemohon cuti memiliki nama pengganti yang belum ter-resolve menjadi nama lengkap (hanya ID), UI mungkin menampilkan raw ID pengganti kecuali backend menyediakan relasi employee name untuk delegate_id.
- Apakah atasan dapat menunjuk dirinya sendiri sebagai pengganti (delegate) jika atasan adalah satu-satunya anggota tim yang tersedia?
- Apakah ada batas karakter maksimum untuk catatan tim (team_note) yang perlu divalidasi pada domain?
