# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_substitute_and_team_note.up.sql

Buat migrasi skema untuk menambahkan substitute_id dan team_note serta validasi persetujuan

Tambahkan kolom baru `substitute_id TEXT REFERENCES employees(id)` dan `team_note TEXT NOT NULL DEFAULT ''` pada tabel `leave_requests`. Tambahkan constraint CHECK bahwa pemohon tidak boleh menjadi pengganti (`substitute_id IS NULL OR substitute_id <> employee_id`). Tambahkan constraint CHECK bahwa ketika `status = 'APPROVED'`, maka setidaknya salah satu dari `substitute_id IS NOT NULL` atau `team_note <> ''` harus terpenuhi sesuai aturan inclusive gateway.

- Migrasi 000003 up dapat dieksekusi tanpa error.
- Kolom substitute_id dan team_note berhasil ditambahkan ke tabel leave_requests.
- Penyimpanan baris dengan status APPROVED gagal jika substitute_id NULL dan team_note kosong.
- Penyimpanan baris dengan status APPROVED berhasil jika salah satu atau kedua substitute_id / team_note terisi.
- Penyimpanan baris gagal jika substitute_id sama dengan employee_id.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests
    ADD CONSTRAINT chk_leave_requests_substitute_not_employee
        CHECK (substitute_id IS NULL OR substitute_id <> employee_id),
    ADD CONSTRAINT chk_leave_requests_approval_requirements
        CHECK (status <> 'APPROVED' OR (substitute_id IS NOT NULL OR team_note <> ''));
```

## S2 [db] CREATE backend/migrations/000003_add_substitute_and_team_note.down.sql

Buat rollback migrasi untuk menghapus kolom substitute_id dan team_note

Hapus constraint dan kolom yang ditambahkan pada migrasi up (`substitute_id` dan `team_note`) dari tabel `leave_requests`.

- Migrasi 000003 down dapat dieksekusi tanpa error dan mengembalikan skema leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_leave_requests_approval_requirements,
    DROP CONSTRAINT IF EXISTS chk_leave_requests_substitute_not_employee,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS substitute_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui pemetaan kolom query pada Store untuk mendukung substitute_id dan team_note

Perbarui query SELECT, scanning, dan pembaruan approval pada Store agar membaca dan menyimpan `substitute_id` serta `team_note` ke/dari entitas domain LeaveRequest.

- Pemanggilan query approval berhasil menyimpan substitute_id dan team_note ke database.
- Pemanggilan query pengambilan data (find/list) menyertakan substitute_id dan team_note pada model domain.

```go
// In queries reading leave_requests:
// SELECT id, employee_id, start_date, end_date, days, reason, status,
// reviewer_id, review_note, substitute_id, team_note, created_at, decided_at

// When approving / updating:
const approveQuery = `
UPDATE leave_requests
SET status = $1, reviewer_id = $2, review_note = $3, substitute_id = $4, team_note = $5, decided_at = $6
WHERE id = $7
`;
// tx.Exec(ctx, approveQuery, req.Status, req.ReviewerID, req.ReviewNote, req.SubstituteID, req.TeamNote, req.DecidedAt, req.ID)
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model LeaveRequest dan logika Review domain untuk mendukung penunjukan pengganti dan catatan tim

Perbarui entitas domain `LeaveRequest` dengan field baru `SubstituteID *string` dan `TeamNote string`. Tambahkan konstanta trace BPMN `TraceSubstitute = "LV-021"` dan `TraceTeamNote = "LV-022"`. Tambahkan error domain baru seperti `ErrApprovalRequirement` (jika tidak ada pengganti maupun catatan tim saat disetujui) dan `ErrSubstituteSelf` (jika pengganti adalah pemohon). Perbarui metode `Review(reviewer Employee, decision Decision, note string, substituteID *string, teamNote string, now time.Time)` untuk memastikan bahwa bila disetujui (DecisionApprove), pemohon tidak boleh menjadi pengganti, dan minimal salah satu dari `substituteID` atau `teamNote` harus diisi.

- Metode Review mengembalikan ErrApprovalRequirement jika disetujui tanpa pengganti dan tanpa catatan tim
- Metode Review mengembalikan ErrSubstituteSelf jika ID pengganti sama dengan ID pemohon
- Metode Review berhasil jika disetujui dengan pengganti saja, catatan tim saja, atau keduanya

```go
var (
	ErrApprovalRequirement = errors.New("approval requires substitute or team note")
	ErrSubstituteSelf       = errors.New("substitute cannot be requester")
)

func (r *LeaveRequest) Review(reviewer Employee, d Decision, note string, subID *string, teamNote string, now time.Time) error {
	if reviewer.Role != RoleManager || reviewer.ID == r.EmployeeID {
		return ErrForbidden
	}
	if r.Status != StatusSubmitted {
		return ErrConflict
	}
	teamNote = strings.TrimSpace(teamNote)
	if d == DecisionApprove {
		if (subID == nil || *subID == "") && teamNote == "" {
			return ErrApprovalRequirement
		}
		if subID != nil && *subID == r.EmployeeID {
			return ErrSubstituteSelf
		}
	}
	r.Status = StatusApproved
	if d == DecisionReject {
		r.Status = StatusRejected
	}
	r.ReviewerID = &reviewer.ID
	r.ReviewNote = strings.TrimSpace(note)
	r.SubstituteID = subID
	r.TeamNote = teamNote
	r.DecidedAt = &now
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · ReviewInput

Perbarui ReviewInput dan Service.Review untuk memproses substitute_id dan team_note

Perbarui `ReviewInput` pada package `application` agar memuat field `SubstituteID *string` dan `TeamNote string`. Perbarui implementasi `Service.Review` (atau pemanggil `Approve`) untuk memvalidasi keberadaan karyawan pengganti jika `SubstituteID` diberikan (memastikan karyawan aktif/ada di store), lalu meneruskan nilai-nilai ini ke domain `Review` dan menyimpannya bersama trace event yang sesuai.

- ReviewInput menerima SubstituteID opsional dan TeamNote opsional
- Service.Review memeriksa eksistensi substitute_id melalui store bila diisi
- Service.Review memperbarui data permohonan di store dengan substitute_id dan team_note

```go
type ReviewInput struct {
	Decision     domain.Decision `json:"decision"`
	Note         string          `json:"note"`
	SubstituteID *string         `json:"substitute_id,omitempty"`
	TeamNote     string          `json:"team_note,omitempty"`
}

func (s Service) Review(ctx context.Context, actorID, requestID string, in ReviewInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Get(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if in.SubstituteID != nil && *in.SubstituteID != "" {
		if _, err := s.Store.GetEmployee(ctx, *in.SubstituteID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	if err := req.Review(actor, in.Decision, in.Note, in.SubstituteID, in.TeamNote, s.Now()); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, req, in.Decision.Trace())
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Perbarui HTTP handler approve dan mapping error untuk validasi pengganti dan catatan tim

Perbarui payload request pada handler approve (`POST /api/v1/leave-requests/{id}/approve`) agar mendecode body JSON yang memuat `substitute_id` dan `team_note` ke dalam `application.ReviewInput`. Tambahkan pemetaan error pada daftar `failures` untuk `ErrApprovalRequirement` (menghasilkan HTTP 422 atau 400 dengan pesan sesuai BPMN) dan `ErrSubstituteSelf` (HTTP 422 atau 400).

- POST /api/v1/leave-requests/{id}/approve menerima substitute_id dan team_note
- Mengembalikan status 422 bila substitute_id dan team_note keduanya kosong saat approve
- Mengembalikan status 422 bila substitute_id sama dengan ID pemohon cuti
- Mengembalikan status 200 beserta data permohonan yang diperbarui saat validasi berhasil

```go
type approvePayload struct {
	Note         string  `json:"note"`
	SubstituteID *string `json:"substitute_id"`
	TeamNote     string  `json:"team_note"`
}

// di dalam failures slice:
{domain.ErrApprovalRequirement, http.StatusUnprocessableEntity, problem{"APPROVAL_REQUIREMENT_MISSING", "Persetujuan wajib menyertakan penunjukan pengganti atau catatan untuk tim."}},
{domain.ErrSubstituteSelf, http.StatusUnprocessableEntity, problem{"SUBSTITUTE_CANNOT_BE_SELF", "Pengganti tugas tidak boleh pemohon cuti sendiri."}},

func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	var body approvePayload
	_ = decode(w, r, &body) // jika body kosong/ada, tangani sesuai decode
	in := application.ReviewInput{
		Decision:     domain.DecisionApprove,
		Note:         body.Note,
		SubstituteID: body.SubstituteID,
		TeamNote:     body.TeamNote,
	}
	updated, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · approveLeaveRequest

Perbarui fungsi API client frontend untuk mengirimkan substitute_id dan team_note

Perbarui definisi tipe input persetujuan dan fungsi `approveLeaveRequest` pada `frontend/lib/api.ts` agar menerima parameter opsional `substitute_id` dan `team_note`, serta menyertakan field `substitute_id` dan `team_note` pada tipe data `LeaveRequest` yang dikembalikan.

- Fungsi approveLeaveRequest menerima payload yang mencakup substitute_id dan team_note
- Interface LeaveRequest mendefinisikan field substitute_id dan team_note

```ts
export interface ApproveLeaveInput {
  note?: string;
  substitute_id?: string | null;
  team_note?: string;
}

export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: 'SUBMITTED' | 'APPROVED' | 'REJECTED';
  reviewer_id?: string | null;
  review_note?: string;
  substitute_id?: string | null;
  team_note?: string;
  created_at: string;
  decided_at?: string | null;
}

export async function approveLeaveRequest(id: string, input: ApproveLeaveInput): Promise<LeaveRequest> {
  return request<LeaveRequest>(`/api/v1/leave-requests/${id}/approve`, {
    method: 'POST',
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Meneruskan daftar karyawan ke LeaveReviewPanel untuk pemilihan pengganti

Perbarui pemanggilan komponen `<LeaveReviewPanel>` di dalam `LeaveWorkspace` dengan menambahkan prop `employees={employees}`. Hal ini diperlukan agar panel review atasan dapat menampilkan daftar karyawan pengganti tugas (LV-021) dengan memfilter karyawan pemohon cuti.

- Komponen LeaveReviewPanel menerima prop employees dari LeaveWorkspace
- Tidak terjadi error kompilasi TypeScript pada interface LeaveReviewPanelProps

```tsx
// In frontend/features/leave/leave-workspace.tsx
// ...
{manager && (
  <LeaveReviewPanel
    actorId={actorId}
    requests={requests}
    employees={employees}
    onDecided={reload}
  />
)}
// ...
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui form persetujuan dengan input penunjukan pengganti dan catatan untuk tim

Perbarui `LeaveReviewPanelProps` dan `ReviewItemProps` untuk menerima `employees: Employee[]`. Pada `ReviewItem`, tambahkan state `substituteId` dan `teamNote`. Tampilkan form input untuk memilih pengganti (dropdown `<select>` yang mengecualikan `request.employeeId`) dan input `<textarea>` untuk catatan tim saat menyetujui. Validasi sisi klien pada fungsi `decide('approve')`: pastikan minimal salah satu dari `substituteId` atau `teamNote.trim()` terisi sesuai aturan GW-LV-PILIH-SPLIT (NOTE-GW-LV-PILIH-SPLIT) sebelum memanggil `approveLeaveRequest(actorId, request.id, { substitute_id: substituteId || null, team_note: teamNote.trim() })`.

- Dropdown pengganti menampilkan karyawan aktif selain pemohon cuti
- Menekan tombol Setujui tanpa memilih pengganti dan tanpa catatan tim menampilkan pesan validasi error
- Menyetujui dengan pengganti, catatan tim, atau keduanya berhasil memanggil approveLeaveRequest dengan payload yang sesuai
- Menolak cuti tetap berfungsi dan hanya memerlukan catatan penolakan

```tsx
interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onDecided: (req: LeaveRequest) => void;
}

// inside ReviewItem:
const [substituteId, setSubstituteId] = useState('');
const [teamNote, setTeamNote] = useState('');

async function decide(decision: 'approve' | 'reject') {
  setError(null);
  if (decision === 'approve' && !substituteId && teamNote.trim() === '') {
    setError('Pilih pengganti atau tulis catatan untuk tim sebelum menyetujui.');
    return;
  }
  if (decision === 'reject' && note.trim() === '') {
    setError('Tuliskan alasan penolakan.');
    return;
  }
  setBusy(true);
  try {
    const decided =
      decision === 'approve'
        ? await approveLeaveRequest(actorId, request.id, {
            substitute_id: substituteId || null,
            team_note: teamNote.trim(),
            note: note.trim() || undefined,
          })
        : await rejectLeaveRequest(actorId, request.id, note);
    onDecided(decided);
  } catch (e) {
    setError(e instanceof APIError ? e.message : 'Keputusan gagal disimpan. Coba lagi.');
  } finally {
    setBusy(false);
  }
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi pengganti dan catatan tim pada tabel daftar cuti

Perbarui kolom atau baris detail pada tabel `LeaveList` untuk menampilkan pengganti tugas (`substitute_id` atau nama pengganti jika tersedia) dan catatan untuk tim (`team_note`) pada pengajuan yang telah disetujui (LV-007).

- Daftar cuti menampilkan catatan untuk tim dan/atau pengganti tugas jika ada pada data request
- Jika tidak ada pengganti atau catatan tim, ditampilkan tanda strip ('—')

```tsx
// In frontend/features/leave/leave-list.tsx thead/tbody:
<th scope="col">Pengganti / Catatan Tim</th>

// inside tbody tr:
<td className="leave-muted">
  {r.substituteName ? <div>Pengganti: {r.substituteName}</div> : null}
  {r.teamNote ? <div>Tim: {r.teamNote}</div> : null}
  {!r.substituteName && !r.teamNote ? '—' : null}
</td>
```

## S11 [style] MODIFY frontend/features/leave/leave.css · .leave-review__item

Tambahkan gaya tata letak untuk input penunjukan pengganti dan catatan tim pada panel review

Tambahkan aturan CSS untuk kelas `.leave-review__approval-fields`, `.leave-review__field`, dan perataan grup kontrol approval di dalam item review cuti.

- Elemen input pengganti dan catatan tim terpisah dengan jarak dan layout grid yang konsisten
- Tampilan form review tetap responsif pada ukuran layar desktop maupun mobile

```css
.leave-review__approval-fields {
  display: grid;
  gap: 12px;
  margin-top: 8px;
  padding-top: 8px;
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

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestReviewRules

Perbarui unit test domain untuk validasi penunjukan pengganti dan catatan tim saat persetujuan

Perbarui suite pengujian domain LeaveRequest untuk menguji aturan baru persetujuan (GW-LV-PILIH-SPLIT, LV-021, LV-022, NOTE-GW-LV-PILIH-SPLIT, NOTE-LV-021). Verifikasi bahwa persetujuan (DecisionApprove) gagal dengan ErrApprovalRequirement jika tidak ada pengganti maupun catatan tim, gagal dengan ErrSubstituteSelf jika pengganti adalah pemohon, dan berhasil jika salah satu atau keduanya disertakan.

- Test gagal jika persetujuan tanpa pengganti dan tanpa catatan tim diizinkan
- Test gagal jika persetujuan dengan pemohon sebagai pengganti diizinkan
- Test berhasil jika pengganti karyawan lain atau catatan tim terisi valid

```go
func TestApproveRequiresSubstituteOrTeamNote(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	dimasID := "e-dimas"
	rinaID := rina.ID

	// Gagal: tidak ada pengganti dan catatan tim kosong
	if err := req.Review(budi, DecisionApprove, "", nil, "", now); !errors.Is(err, ErrApprovalRequirement) {
		t.Fatalf("want ErrApprovalRequirement, got %v", err)
	}

	// Gagal: pengganti adalah pemohon sendiri
	if err := req.Review(budi, DecisionApprove, "", &rinaID, "", now); !errors.Is(err, ErrSubstituteSelf) {
		t.Fatalf("want ErrSubstituteSelf, got %v", err)
	}

	// Berhasil: hanya pengganti
	if err := req.Review(budi, DecisionApprove, "", &dimasID, "", now); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestReviewRecordsTheBranchTask

Perbarui unit test application service untuk mendukung ReviewInput dengan pengganti dan catatan tim

Perbarui pengujian pada backend/internal/leave/application/service_test.go agar memanggil Service.Review menggunakan struct ReviewInput baru yang berisi substitute_id dan team_note. Pastikan skenario persetujuan menyertakan pengganti yang valid dan memverifikasi data permintaan tersimpan dengan benar.

- Service.Review berhasil dieksekusi dengan ReviewInput berisi SubstituteID dan TeamNote
- Objek LeaveRequest yang dikembalikan memiliki SubstituteID dan TeamNote yang sesuai
- Event log tercatat pada store

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	subID := "e-dimas"
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	in := ReviewInput{
		Decision:     domain.DecisionApprove,
		Note:         "OK",
		SubstituteID: &subID,
		TeamNote:     "Tolong bantu cover proyek",
	}
	got, err := svc.Review(context.Background(), "e-budi", created.ID, in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved || *got.SubstituteID != subID || got.TeamNote != "Tolong bantu cover proyek" {
		t.Fatalf("unexpected result: %+v", got)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestCreateDecideAndTrace

Perbarui integration test PostgreSQL store untuk persistensi substitute_id dan team_note

Perbarui pengujian TestCreateDecideAndTrace di backend/internal/leave/adapter/postgres/store_test.go agar memasukkan substitute_id (karyawan lain seperti e-dimas) dan team_note pada saat pemanggilan domain.Review / SaveDecision / Update, lalu memverifikasi bahwa query pembacaan memuat kembali kolom tersebut.

- Penyimpanan status APPROVED dengan substitute_id atau team_note tidak melanggar constraint database
- Field substitute_id dan team_note tersimpan dan terbaca kembali dari PostgreSQL
- Semua trace event tersimpan sebagaimana mestinya

```go
    dimasID := "e-dimas"
    teamNote := "Kordinasikan dengan Dimas"
    approved := loaded
    if err := approved.Review(budi, domain.DecisionApprove, "OK", &dimasID, teamNote, now.Add(time.Hour)); err != nil {
        t.Fatalf("domain review: %v", err)
    }
    if err := store.SaveDecision(ctx, approved, domain.TraceApprove); err != nil {
        t.Fatalf("approve: %v", err)
    }
    reloaded, err := store.Request(ctx, created.ID)
    if err != nil || reloaded.SubstituteID == nil || *reloaded.SubstituteID != dimasID || reloaded.TeamNote != teamNote {
        t.Fatalf("persisted substitute/note mismatch: %+v", reloaded)
    }
```

## S15 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui integration test HTTP handler untuk payload approval dengan pengganti dan catatan tim

Perbarui TestSubmitThenApprove pada backend/internal/leave/adapter/http/handler_test.go agar payload JSON pada POST /api/v1/leave-requests/{id}/approve mengirimkan substitute_id atau team_note, dan tambahkan pengujian untuk penolakan approval jika keduanya kosong (status 422 APPROVAL_REQUIREMENT_MISSING) atau jika pengganti adalah pemohon (status 422 SUBSTITUTE_CANNOT_BE_SELF).

- Request POST approve tanpa substitute_id dan team_note mengembalikan status 422
- Request POST approve dengan data valid mengembalikan status 200 dan data berstatus APPROVED

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Approval tanpa pengganti/catatan harus ditolak
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422, got %d", code)
	}

	// Approval dengan pengganti valid
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"substitute_id":"e-dimas","team_note":"Cover task"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"].(string) != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

## S16 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanelTests

Perbarui unit test LeaveReviewPanel untuk pemilihan pengganti dan catatan tim

Perbarui unit test pada frontend/features/leave/leave-review-panel.test.tsx dengan menyediakan prop employees ke <LeaveReviewPanel>. Perbarui pengujian 'approves without a note' agar mengisi penunjukan pengganti atau catatan tim sebelum tombol persetujuan ditekan, dan tambahkan skenario validasi ketika atasan mencoba menyetujui tanpa memilih pengganti maupun menulis catatan tim.

- Peringatan alert muncul ketika tombol Setujui diklik tanpa memilih pengganti atau mengisi catatan tim
- Pemilihan pengganti tugas meneruskan payload yang tepat ke approveLeaveRequest
- Karyawan pemohon (Rina) tidak muncul sebagai opsi dalam dropdown pengganti

```tsx
  const mockEmployees = [
    { id: "e-rina", name: "Rina", role: "EMPLOYEE" as const },
    { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" as const },
    { id: "e-budi", name: "Budi", role: "MANAGER" as const },
  ];

  it("validates substitute or team note before approving", async () => {
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={mockEmployees} onDecided={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Pilih pengganti atau tulis catatan untuk tim sebelum menyetujui.");
  });

  it("approves with substitute selected", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={mockEmployees} onDecided={vi.fn()} />);
    await userEvent.selectOptions(screen.getByLabelText(/pengganti/i), "e-dimas");
    await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
    expect(approve).toHaveBeenCalledWith("e-budi", "r1", expect.objectContaining({ substitute_id: "e-dimas" }));
  });
```

## Risiko

- Apakah ada batasan panjang karakter atau format untuk catatan tim (team_note) sebagaimana field reason memiliki batas 500 karakter?
- Apakah substitute_id wajib memiliki role tertentu (misalnya sesama employee) atau atasan diperbolehkan menunjuk sesama atasan/manager?
- Apakah ada validasi tambahan terhadap ketersediaan atau status cuti dari karyawan pengganti yang ditunjuk selama rentang tanggal cuti pemohon? BPMN saat ini tidak menentukan batasan tersebut.
- Apakah penolakan cuti (LV-004) diperbolehkan memiliki catatan untuk tim atau pengganti tugas? Berdasarkan BPMN, inclusive gateway hanya berada di jalur persetujuan (LV-003).
- Apakah nama karyawan pengganti (substitute_name) dikembalikan langsung oleh API list/get permintaan cuti atau frontend perlu melakukan lookup pemetaan ID ke daftar karyawan?
- Apakah catatan untuk tim (team_note) bersifat rahasia untuk tim internal saja atau boleh dilihat oleh pemohon cuti pada daftar pengajuan mereka?
