# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_add_substitute_and_team_note.up.sql

Tambah kolom substitute_id dan team_note pada tabel leave_requests

Buat migrasi skema database baru untuk menambahkan kolom `substitute_id` (TEXT opsional berelasi ke `employees(id)`) dan `team_note` (TEXT NOT NULL DEFAULT '') pada tabel `leave_requests`. Tambahkan constraint CHECK agar `substitute_id` tidak sama dengan `employee_id` jika diisi, serta pastikan jika status 'APPROVED' maka minimal salah satu dari `substitute_id IS NOT NULL` atau `team_note <> ''` terpenuhi sesuai aturan BPMN (GW-LV-PILIH-SPLIT dan GW-LV-PILIH-JOIN).

- Migrasi 000003_add_substitute_and_team_note.up.sql berhasil dijalankan tanpa galat.
- Kolom `substitute_id` dan `team_note` tersedia pada tabel `leave_requests`.
- Penyimpanan baris dengan status APPROVED gagal jika `substitute_id` bernilai NULL dan `team_note` kosong.
- Penyimpanan baris gagal jika `substitute_id` sama dengan `employee_id`.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT chk_substitute_not_requester CHECK (substitute_id IS NULL OR substitute_id <> employee_id),
    ADD CONSTRAINT chk_approved_substitute_or_note CHECK (
        status <> 'APPROVED' OR substitute_id IS NOT NULL OR team_note <> ''
    );
```

## S2 [db] CREATE backend/migrations/000003_add_substitute_and_team_note.down.sql

Buat migrasi rollback untuk substitute_id dan team_note

Buat script rollback migrasi untuk menghapus constraint dan kolom `substitute_id` serta `team_note` dari tabel `leave_requests`.

- Migrasi 000003_add_substitute_and_team_note.down.sql berhasil dijalankan dan mengembalikan struktur tabel `leave_requests` seperti semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_approved_substitute_or_note,
    DROP CONSTRAINT IF EXISTS chk_substitute_not_requester,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS substitute_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui pemetaan query database untuk field pengganti dan catatan tim

Perbarui query pemuatan dan penyimpanan data pada postgres `Store` (seperti saat scan leave request dan operasi approve/update) untuk mencakup `substitute_id` dan `team_note` ke domain entitas `LeaveRequest`.

- Metode query dan scan di `Store` membaca nilai `substitute_id` dan `team_note` ke dalam entitas domain.
- Operasi penyimpanan/pembaruan persetujuan cuti berhasil menyimpan nilai `substitute_id` dan `team_note`.

```go
// Saat membaca atau memperbarui data leave_requests:
// SELECT id, employee_id, start_date, end_date, days, reason, status, reviewer_id, review_note, substitute_id, team_note, created_at, decided_at
// FROM leave_requests WHERE id = $1
err := row.Scan(
    &req.ID, &req.EmployeeID, &req.StartDate, &req.EndDate, &req.Days,
    &req.Reason, &req.Status, &req.ReviewerID, &req.ReviewNote,
    &req.SubstituteID, &req.TeamNote, &req.CreatedAt, &req.DecidedAt,
)
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model LeaveRequest, tambahkan error baru dan validasi persetujuan

Tambahkan field `SubstituteID *string` dan `TeamNote string` ke struct `LeaveRequest`. Definisikan error domain baru: `ErrSubstituteRequiredOrNote` (saat persetujuan tidak memiliki pengganti maupun catatan tim) dan `ErrSubstituteIsRequester` (saat pengganti adalah pemohon cuti itu sendiri). Perbarui method `Approve` atau fungsi transisi persetujuan pada entitas domain agar memvalidasi bahwa saat manajer menyetujui, jika `substituteID` diisi tidak boleh sama dengan `EmployeeID`, serta minimal salah satu dari `substituteID != nil` atau `strings.TrimSpace(teamNote) != ""` harus terpenuhi sesuai aturan GW-LV-PILIH-SPLIT, LV-021, LV-022, dan GW-LV-PILIH-JOIN.

- LeaveRequest memiliki field SubstituteID (*string) dan TeamNote (string).
- Pemanggilan Approve tanpa substituteID dan dengan teamNote kosong mengembalikan ErrSubstituteRequiredOrNote.
- Pemanggilan Approve dengan substituteID yang sama dengan EmployeeID mengembalikan ErrSubstituteIsRequester.
- Pemanggilan Approve yang valid mengubah status menjadi StatusApproved dan menyimpan substituteID serta teamNote.

```go
var (
	ErrSubstituteRequiredOrNote = errors.New("paling tidak tunjuk pengganti atau tulis catatan tim")
	ErrSubstituteIsRequester    = errors.New("pengganti tidak boleh pemohon sendiri")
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
	ReviewNote   *string
	SubstituteID *string
	TeamNote     string
	CreatedAt    time.Time
	DecidedAt    *time.Time
}

func (r LeaveRequest) Approve(reviewer Employee, substituteID *string, teamNote string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusSubmitted {
		return LeaveRequest{}, ErrNotSubmitted
	}
	cleanNote := strings.TrimSpace(teamNote)
	if substituteID == nil && cleanNote == "" {
		return LeaveRequest{}, ErrSubstituteRequiredOrNote
	}
	if substituteID != nil && *substituteID == r.EmployeeID {
		return LeaveRequest{}, ErrSubstituteIsRequester
	}
	r.Status = StatusApproved
	r.ReviewerID = &reviewer.ID
	r.SubstituteID = substituteID
	r.TeamNote = cleanNote
	r.DecidedAt = &now
	return r, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui ApproveInput dan Service.Approve untuk memproses penunjukan pengganti dan catatan tim

Tambahkan `SubstituteID *string` dan `TeamNote string` pada struct `ApproveInput` (atau perbarui `ReviewInput`). Pada implementasi `Service.Approve`, lakukan verifikasi keberadaan karyawan pengganti melalui `Store.Employee` jika `SubstituteID` diberikan (harus karyawan yang valid), panggil method persetujuan domain dengan data pengganti dan catatan tim, lalu simpan melalui `Store.Update` atau method review yang bersesuaian dengan trace event.

- Service.Approve menerima ApproveInput dengan opsi substitute_id dan team_note.
- Jika substitute_id merujuk pada karyawan yang tidak ada, fungsi mengembalikan error yang sesuai.
- Data approved berhasil disimpan dengan substitute_id dan team_note.

```go
type ApproveInput struct {
	ReviewNote   *string `json:"review_note"`
	SubstituteID *string `json:"substitute_id"`
	TeamNote     string  `json:"team_note"`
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
	if in.SubstituteID != nil {
		if _, err := s.Store.Employee(ctx, *in.SubstituteID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	approved, err := req.Approve(actor, in.SubstituteID, in.TeamNote, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	approved.ReviewNote = in.ReviewNote
	return s.Store.SaveDecision(ctx, approved, domain.TraceApprove)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Perbarui handler approve dan pemetaan kegagalan error domain baru

Perbarui method `approve` pada `Handler` untuk mendecode payload body `application.ApproveInput` (mengizinkan field `substitute_id`, `team_note`, dan `review_note`) dan meneruskannya ke `h.Service.Approve`. Daftarkan error `domain.ErrSubstituteRequiredOrNote` dan `domain.ErrSubstituteIsRequester` pada slice `failures` dengan HTTP status 400 (Bad Request) dan error code yang relevan.

- POST /api/v1/leave-requests/{id}/approve mem-parsing substitute_id dan team_note dari body JSON.
- Respons 400 BAD_REQUEST dengan kode SUBSTITUTE_OR_NOTE_REQUIRED dikembalikan jika substitute_id kosong dan team_note kosong.
- Respons 400 BAD_REQUEST dengan kode SUBSTITUTE_IS_REQUESTER dikembalikan jika substitute_id sama dengan pemohon.
- Respons 200 OK dengan data permintaan cuti ter-update dikembalikan jika input valid.

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	// existing mappings...
	{domain.ErrSubstituteRequiredOrNote, http.StatusBadRequest, problem{"SUBSTITUTE_OR_NOTE_REQUIRED", "Pilih pengganti, tulis catatan untuk tim, atau keduanya."}},
	{domain.ErrSubstituteIsRequester, http.StatusBadRequest, problem{"SUBSTITUTE_IS_REQUESTER", "Pengganti tidak boleh pemohon sendiri."}},
}

func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.ApproveInput
	if r.Body != nil && r.ContentLength > 0 {
		if !decode(w, r, &in) {
			return
		}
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

Perbarui fungsi API client frontend untuk menyertakan substituteId dan teamNote pada approve

Perbarui interface request approval dan fungsi `approveLeaveRequest` (atau sejenisnya di `frontend/lib/api.ts`) agar menyertakan parameter opsional `substituteId?: string | null` dan `teamNote?: string` yang dikirim ke endpoint POST `/api/v1/leave-requests/${id}/approve`.

- Fungsi approveLeaveRequest mengirimkan substitute_id dan team_note dalam body request JSON.
- Tipe ApproveLeaveRequestInput terdefinisi dengan tepat di TypeScript.

```typescript
export interface ApproveLeaveRequestInput {
  reviewNote?: string;
  substituteId?: string | null;
  teamNote?: string;
}

export async function approveLeaveRequest(
  id: string,
  input: ApproveLeaveRequestInput,
  actorId: string
): Promise<LeaveRequest> {
  const res = await fetch(`/api/v1/leave-requests/${id}/approve`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Actor-Id': actorId,
    },
    body: JSON.stringify({
      review_note: input.reviewNote ?? null,
      substitute_id: input.substituteId ?? null,
      team_note: input.teamNote ?? '',
    }),
  });
  return handleResponse<LeaveRequest>(res);
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Kirim daftar karyawan ke LeaveReviewPanel dan LeaveList

Perbarui komponen `LeaveWorkspace` agar meneruskan prop `employees` ke `LeaveReviewPanel` (agar manager dapat memilih pengganti tugas yang bukan pemohon cuti) dan ke `LeaveList` (agar dapat menampilkan nama pengganti tugas).

- LeaveReviewPanel menerima array employees sebagai prop.
- LeaveList menerima array employees sebagai prop.

```tsx
          {manager && (
            <LeaveReviewPanel
              actorId={actorId}
              requests={requests}
              employees={employees}
              onDecided={reload}
            />
          )}
          <LeaveList
            title={manager ? "Semua permintaan" : "Permintaan saya"}
            requests={requests}
            employees={employees}
            showEmployee={manager}
          />
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui ReviewItem dan LeaveReviewPanel dengan pemilihan pengganti tugas dan catatan tim

Perbarui interface `LeaveReviewPanelProps` dan `ReviewItemProps` untuk menerima `employees: Employee[]`. Pada `ReviewItem`, tambahkan state `substituteId` (string) dan `teamNote` (string). Tambahkan dropdown select untuk memilih pengganti dari `employees` (dengan memfilter agar pemohon `request.employeeId` tidak muncul sebagai opsi). Saat tombol 'Setujui' diklik, validasi di sisi UI bahwa minimal salah satu dari `substituteId` terisi atau `teamNote.trim() !== ''` (sesuai GW-LV-PILIH-SPLIT & GW-LV-PILIH-JOIN). Panggil `approveLeaveRequest(request.id, { reviewNote: note || undefined, substituteId: substituteId || null, teamNote: teamNote.trim() }, actorId)`.

- Form review menampilkan pilihan pengganti tugas (dropdown berisi karyawan kecuali pemohon).
- Form review menampilkan field input catatan untuk tim.
- Saat menyetujui, jika atasan belum memilih pengganti dan belum mengisi catatan tim, muncul pesan validasi error dan request tidak dikirim.
- Pemohon cuti tidak dapat dipilih sebagai pengganti tugas dirinya sendiri.
- Saat lolos validasi, approveLeaveRequest dipanggil dengan payload substituteId dan teamNote.

```tsx
interface LeaveReviewPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onDecided: (decided: LeaveRequest) => void;
}

// Di dalam ReviewItem:
const [substituteId, setSubstituteId] = useState("");
const [teamNote, setTeamNote] = useState("");

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (decision === "approve" && !substituteId && teamNote.trim() === "") {
    setError("Paling tidak tunjuk pengganti atau tulis catatan untuk tim saat menyetujui.");
    return;
  }
  setBusy(true);
  try {
    const decided = decision === "approve"
      ? await approveLeaveRequest(request.id, {
          reviewNote: note || undefined,
          substituteId: substituteId || null,
          teamNote: teamNote.trim(),
        }, actorId)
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

Perbarui `LeaveListProps` untuk menerima `employees?: Employee[]`. Tambahkan header kolom 'Pengganti' dan 'Catatan Tim' pada tabel cuti (`leave-table`). Tampilkan nama pengganti tugas (dicari dari `employees` berdasarkan `r.substituteId`) atau tanda strip '—' jika kosong, serta tampilkan teks `r.teamNote` atau tanda strip '—'.

- Tabel cuti menampilkan kolom 'Pengganti' dan 'Catatan Tim'.
- Jika request memiliki substituteId, nama karyawan yang bersangkutan dirender dengan benar.
- Jika request memiliki teamNote, isi catatan tim ditampilkan.

```tsx
export interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  employees?: Employee[];
  showEmployee?: boolean;
}

// Di tabel:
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
// Di tbody:
<td>{employees?.find(e => e.id === r.substituteId)?.name ?? r.substituteId ?? "—"}</td>
<td className="leave-muted">{r.teamNote || "—"}</td>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan tata letak CSS untuk form approval pengganti tugas dan catatan tim

Tambahkan class CSS `.leave-review__approval-fields` dan styling pendukung pada `frontend/features/leave/leave.css` untuk mengatur tata letak input pemilihan pengganti dan catatan tim di dalam panel review item.

- Class .leave-review__approval-fields mendefinisikan layout grid yang rapi untuk elemen penunjukan pengganti dan catatan tim.
- Label di dalam approval fields memiliki typography dan warna yang selaras dengan var(--color-ink-muted).

```css
.leave-review__approval-fields {
  display: grid;
  gap: 12px;
  margin-top: 10px;
  margin-bottom: 12px;
}

.leave-review__approval-fields label {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--color-ink-muted);
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestApproveSubstituteAndNoteValidation

Tambah unit test validasi pengganti dan catatan tim saat persetujuan cuti

Perbarui unit test pada `leave_request_test.go` untuk memverifikasi logika baru persetujuan cuti (`Approve`):
1. Menolak persetujuan jika `substituteID` kosong dan `teamNote` kosong/whitespace (`ErrSubstituteRequiredOrNote`).
2. Menolak persetujuan jika `substituteID` sama dengan `EmployeeID` pemohon (`ErrSubstituteIsRequester`).
3. Menerima persetujuan hanya dengan `substituteID`.
4. Menerima persetujuan hanya dengan `teamNote`.
5. Menerima persetujuan dengan kedua field terisi (`substituteID` dan `teamNote`).

- Test gagal saat `Approve` dipanggil tanpa pengganti dan tanpa catatan tim.
- Test gagal saat `Approve` dipanggil dengan pengganti yang sama dengan ID pemohon.
- Test berhasil saat `Approve` dipanggil hanya dengan pengganti, hanya dengan catatan tim, atau keduanya.

```go
func TestApproveSubstituteAndNoteValidation(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	dimasID := "e-dimas"
	rinaID := "e-rina"

	// Keduanya kosong
	if _, err := req.Approve(budi, nil, "   ", now); !errors.Is(err, ErrSubstituteRequiredOrNote) {
		t.Fatalf("want ErrSubstituteRequiredOrNote, got %v", err)
	}
	// Pengganti adalah pemohon sendiri
	if _, err := req.Approve(budi, &rinaID, "Catatan", now); !errors.Is(err, ErrSubstituteIsRequester) {
		t.Fatalf("want ErrSubstituteIsRequester, got %v", err)
	}
	// Hanya pengganti
	got, err := req.Approve(budi, &dimasID, "", now)
	if err != nil || got.Status != StatusApproved || *got.SubstituteID != dimasID || got.TeamNote != "" {
		t.Fatalf("valid substitute only failed: %v, %+v", err, got)
	}
	// Hanya catatan tim
	got, err = req.Approve(budi, nil, "Handle tim ya", now)
	if err != nil || got.Status != StatusApproved || got.SubstituteID != nil || got.TeamNote != "Handle tim ya" {
		t.Fatalf("valid note only failed: %v, %+v", err, got)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveValidatesSubstituteAndSaves

Tambah unit test Service.Approve untuk penunjukan pengganti dan catatan tim

Perbarui `service_test.go` untuk menguji alur usecase `Service.Approve`:
1. Memastikan error dikembalikan jika `SubstituteID` yang diberikan tidak ada di store.
2. Memastikan pemanggilan `Approve` yang valid dengan `SubstituteID` karyawan lain dan/atau `TeamNote` berhasil memperbarui request dengan status `StatusApproved`, menyimpan `substitute_id`, `team_note`, serta mencatat trace `domain.TraceApprove`.

- `Service.Approve` mengembalikan error jika ID pengganti tidak terdaftar di `store.Employee`.
- `Service.Approve` sukses memperbarui request dan field `SubstituteID` dan `TeamNote` tersimpan.

```go
func TestApproveWithSubstituteAndTeamNote(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	unknownID := "e-unknown"
	_, err := svc.Approve(context.Background(), "e-budi", created.ID, ApproveInput{
		SubstituteID: &unknownID,
	})
	if !errors.Is(err, domain.ErrNotFound) {
		t.Fatalf("want ErrNotFound for unknown substitute, got %v", err)
	}

	substituteID := "e-dimas"
	approved, err := svc.Approve(context.Background(), "e-budi", created.ID, ApproveInput{
		SubstituteID: &substituteID,
		TeamNote:     "Tolong back-up Dimas",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if approved.Status != domain.StatusApproved || *approved.SubstituteID != substituteID || approved.TeamNote != "Tolong back-up Dimas" {
		t.Fatalf("unexpected approved request: %+v", approved)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui integrasi HTTP test Handler approve dengan pengganti tugas dan catatan tim

Perbarui `TestSubmitThenApprove` pada `handler_test.go` agar memanggil endpoint `POST /api/v1/leave-requests/{id}/approve` dengan body JSON berisi `substitute_id` dan `team_note`. Tambahkan pengujian kasus gagal ketika body JSON kosong `{}` yang menghasilkan HTTP status 400 Bad Request dengan error code `SUBSTITUTE_OR_NOTE_REQUIRED`.

- Memanggil approve dengan `{}` menghasilkan status code 400 dan code `SUBSTITUTE_OR_NOTE_REQUIRED`.
- Memanggil approve dengan `substitute_id` dan `team_note` berhasil dengan status 200 dan request berstatus `APPROVED`.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Tanpa pengganti dan tanpa catatan tim harus gagal 400 Bad Request
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusBadRequest || body["code"] != "SUBSTITUTE_OR_NOTE_REQUIRED" {
		t.Fatalf("approve without note/substitute: want 400, got %d %v", code, body)
	}

	// Dengan pengganti yang valid
	approvePayload := `{"substitute_id":"e-dimas","team_note":"Dimas back-up rina"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approvePayload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

## S15 [test] MODIFY frontend/lib/api.test.ts · approveLeaveRequest

Perbarui unit test API client approveLeaveRequest

Perbarui `frontend/lib/api.test.ts` untuk menguji fungsi `approveLeaveRequest` yang mengirimkan parameter `substituteId`, `teamNote`, dan `reviewNote` di body JSON ke endpoint POST `/api/v1/leave-requests/${id}/approve`.

- `approveLeaveRequest` memanggil endpoint `/api/v1/leave-requests/r1/approve` dengan method POST.
- Payload JSON body memuat `substitute_id`, `team_note`, dan `review_note` yang sesuai.

```ts
it("sends substitute_id and team_note in approve request", async () => {
  const fetchMock = reply(200, { data: { id: "r1", status: "APPROVED" } });

  await approveLeaveRequest(
    "r1",
    { reviewNote: "OK", substituteId: "e-dimas", teamNote: "Back-up oleh Dimas" },
    "e-budi"
  );

  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/approve");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-budi");
  expect(JSON.parse(init.body)).toEqual({
    review_note: "OK",
    substitute_id: "e-dimas",
    team_note: "Back-up oleh Dimas",
  });
});
```

## S16 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui test LeaveReviewPanel untuk pemilihan pengganti tugas dan catatan tim

Perbarui test `LeaveReviewPanel` pada `leave-review-panel.test.tsx`:
1. Meneruskan prop `employees` ke `LeaveReviewPanel`.
2. Menguji validasi UI yang menampilkan error jika manajer menekan 'Setujui' tanpa memilih pengganti dan tanpa mengisi catatan tim.
3. Menguji keberhasilan persetujuan ketika pengganti dipilih dari dropdown atau catatan tim diisi.

- Pesan error validasi muncul di UI dan API tidak dipanggil saat tombol 'Setujui' ditekan tanpa memilih pengganti maupun mengisi catatan tim.
- Dropdown pengganti tugas tidak menampilkan opsi pemohon cuti itu sendiri.
- Pemanggilan `approveLeaveRequest` meneruskan `substituteId` dan `teamNote` yang dipilih/diinput pengguna.

```tsx
const sampleEmployees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  { id: "e-budi", name: "Budi", role: "MANAGER" },
];

it("validates that substitute or team note is required before approving", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest");
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={sampleEmployees} onDecided={vi.fn()} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(screen.getByText(/Paling tidak tunjuk pengganti atau tulis catatan untuk tim/i)).toBeInTheDocument();
  expect(approve).not.toHaveBeenCalled();
});

it("approves when a substitute is selected", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={sampleEmployees} onDecided={onDecided} />);

  await userEvent.selectOptions(screen.getByLabelText(/Pengganti tugas/i), "e-dimas");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("r1", {
    reviewNote: undefined,
    substituteId: "e-dimas",
    teamNote: "",
  }, "e-budi");
  expect(onDecided).toHaveBeenCalled();
});
```

## Risiko

- Apakah ada batasan peran tertentu untuk karyawan pengganti (misalnya apakah pengganti harus memiliki peran 'employee' atau boleh 'manager')? BPMN hanya menyebutkan 'karyawan lain, bukan pemohon'.
- Apakah ada batasan panjang karakter maksimum untuk team_note sebagaimana halnya reason (MaxReasonLength)? BPMN tidak menyebutkan batasan panjang teks catatan tim.
- Apakah karyawan yang sedang cuti pada periode yang sama boleh dipilih sebagai pengganti tugas? Saat ini BPMN hanya mensyaratkan pengganti adalah karyawan lain dan bukan pemohon.
- Apakah catatan tim (team_note) dan pengganti (substitute_id) dapat dilihat oleh pemohon lain atau hanya oleh anggota tim/atasan tertentu? Saat ini UI menampilkan kolom tersebut pada LeaveList untuk semua baris yang dimuat.
