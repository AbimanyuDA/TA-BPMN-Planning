# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_handover_and_team_note.up.sql

Tambah kolom handover_id dan team_note serta constraint pendukung

Buat migrasi baru untuk menambahkan kolom `handover_id` (merujuk ke tabel `employees(id)`) dan `team_note` (tipe `TEXT NOT NULL DEFAULT ''`) pada tabel `leave_requests`. Tambahkan constraint CHECK agar jika status bernilai 'APPROVED', setidaknya salah satu dari `handover_id IS NOT NULL` atau `team_note <> ''` harus terpenuhi (sesuai aturan GW-LV-PILIH-SPLIT). Tambahkan pula constraint bahwa pengganti tugas (`handover_id`) tidak boleh sama dengan pemohon (`employee_id`) sesuai catatan NOTE-LV-021.

- Kolom handover_id dan team_note berhasil ditambahkan ke tabel leave_requests.
- Menyetujui cuti tanpa handover_id dan tanpa team_note menghasilkan error pelanggaran check_approval_details.
- Mengisi handover_id sama dengan employee_id menghasilkan error pelanggaran check_handover_not_requester.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests
    ADD CONSTRAINT check_handover_not_requester CHECK (handover_id IS NULL OR handover_id <> employee_id),
    ADD CONSTRAINT check_approval_details CHECK (
        status <> 'APPROVED' OR (handover_id IS NOT NULL OR team_note <> '')
    );
```

## S2 [db] CREATE backend/migrations/000003_handover_and_team_note.down.sql

Hapus constraint dan kolom handover_id serta team_note pada rollback

Buat file migrasi down untuk mencabut constraint `check_approval_details` dan `check_handover_not_requester`, lalu menghapus kolom `handover_id` dan `team_note` dari tabel `leave_requests`.

- Migrasi down berhasil dieksekusi tanpa error.
- Kolom handover_id, team_note, dan constraint terkait terhapus dari leave_requests.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_approval_details,
    DROP CONSTRAINT IF EXISTS check_handover_not_requester,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS handover_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui kueri SQL dan mapping data permintaan cuti untuk handover_id dan team_note

Perbarui pemetaan kolom pada operasi baca (misalnya FindByID, ListByEmployeeID, dsb.) dan operasi pembaruan status persetujuan (Approve / Update) pada `Store` agar membaca dan menyimpan `handover_id` (sebagai pointer string/nullable) dan `team_note`. Pastikan struct domain yang dikembalikan atau disimpan menyertakan nilai kedua kolom baru tersebut.

- Operasi penyimpanan persetujuan cuti berhasil mengupdate handover_id dan team_note ke database.
- Operasi pembacaan cuti mengembalikan data handover_id dan team_note secara akurat.

```go
// Pada kueri pembaruan persetujuan/update status:
const approveQuery = `
UPDATE leave_requests
SET status = $1, reviewer_id = $2, review_note = $3, handover_id = $4, team_note = $5, decided_at = $6
WHERE id = $7
RETURNING id, employee_id, start_date, end_date, days, reason, status, reviewer_id, review_note, handover_id, team_note, created_at, decided_at;`
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui domain LeaveRequest, konstanta error, dan validasi persetujuan cuti

Tambahkan field HandoverID (*string) dan TeamNote (string) pada struct LeaveRequest. Definisikan error domain baru: ErrHandoverOrNoteRequired (jika saat menyetujui, pengganti dan catatan tim sama-sama kosong) dan ErrHandoverSelf (jika pengganti sama dengan pemohon cuti). Perbarui method review/approval atau buat method Approve(manager Employee, note string, handoverID *string, teamNote string, now time.Time) untuk memastikan aturan validasi: manager tidak boleh meninjau cuti sendiri (NOTE-LV-002), pemohon cuti tidak boleh menjadi pengganti bagi dirinya sendiri (NOTE-LV-021), serta minimal satu antara handoverID atau teamNote harus diisi (NOTE-GW-LV-PILIH-SPLIT).

- LeaveRequest memiliki field HandoverID dan TeamNote
- Menyetujui cuti tanpa handoverID dan tanpa teamNote menghasilkan error ErrHandoverOrNoteRequired
- Menyetujui cuti dengan handoverID yang sama dengan employee_id menghasilkan error ErrHandoverSelf
- Status berubah menjadi StatusApproved jika salah satu atau kedua data pengganti/catatan tim terpenuhi

```go
var (
	ErrHandoverOrNoteRequired = errors.New("handover or team note required")
	ErrHandoverSelf           = errors.New("cannot handover to requester")
)

type LeaveRequest struct {
	// ... field yang sudah ada
	HandoverID *string   `json:"handover_id,omitempty"`
	TeamNote   string    `json:"team_note,omitempty"`
}

func (r *LeaveRequest) Approve(manager Employee, note string, handoverID *string, teamNote string, now time.Time) error {
	if manager.Role != RoleManager || r.EmployeeID == manager.ID {
		return ErrForbidden
	}
	teamNote = strings.TrimSpace(teamNote)
	if (handoverID == nil || *handoverID == "") && teamNote == "" {
		return ErrHandoverOrNoteRequired
	}
	if handoverID != nil && *handoverID == r.EmployeeID {
		return ErrHandoverSelf
	}
	r.Status = StatusApproved
	r.ReviewerID = &manager.ID
	r.ReviewNote = strings.TrimSpace(note)
	r.HandoverID = handoverID
	r.TeamNote = teamNote
	r.DecidedAt = &now
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · ReviewInput

Perbarui input persetujuan dan metode Approve pada application service

Perbarui struct input untuk persetujuan (misalnya ReviewInput atau ApproveInput) dengan menambahkan field HandoverID (*string) dan TeamNote (string). Perbarui metode review/Approve pada Service agar memanggil validasi domain yang menyertakan data handover_id dan team_note, memverifikasi bahwa pengganti yang ditunjuk ada di database jika handoverID diisi, dan meneruskan data tersebut ke Store untuk disimpan.

- Service.Approve menerima input yang berisi handover_id dan team_note
- Error dari validasi domain diteruskan dengan benar ke pemanggil
- Data permintaan cuti yang diperbarui tersimpan melalui Store dengan trace LV-003

```go
type ReviewInput struct {
	Note       string  `json:"note"`
	HandoverID *string `json:"handover_id"`
	TeamNote   string  `json:"team_note"`
}

func (s Service) Approve(ctx context.Context, actorID, requestID string, in ReviewInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.Approve(actor, in.Note, in.HandoverID, in.TeamNote, s.Now()); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, req, domain.TraceApprove)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tangani payload handover_id dan team_note pada endpoint approve serta petakan error domain

Ubah method `approve` pada `Handler` agar mendecode request body ke `application.ReviewInput` yang memuat field `handover_id` dan `team_note`. Tambahkan pemetaan failure untuk error `ErrHandoverOrNoteRequired` (HTTP 422 atau 400 dengan code `HANDOVER_OR_NOTE_REQUIRED`) dan `ErrHandoverSelf` (HTTP 422 atau 400 dengan code `HANDOVER_SELF`) ke slice `failures` pada handler agar klien menerima response JSON yang tepat.

- Endpoint POST /api/v1/leave-requests/{id}/approve membaca handover_id dan team_note dari body request
- Mengembalikan status 422 Unprocessable Entity dengan problem HANDOVER_OR_NOTE_REQUIRED jika keduanya kosong
- Mengembalikan status 422 Unprocessable Entity dengan problem HANDOVER_SELF jika handover_id sama dengan employee_id
- Mengembalikan data cuti terupdate dengan status 200 OK jika data valid

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	// ... existing failures
	{domain.ErrHandoverOrNoteRequired, http.StatusUnprocessableEntity, problem{"HANDOVER_OR_NOTE_REQUIRED", "Pilih pengganti atau tulis catatan untuk tim."}},
	{domain.ErrHandoverSelf, http.StatusUnprocessableEntity, problem{"HANDOVER_SELF", "Pengganti tidak boleh diri sendiri."}},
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

Perbarui kontrak TypeScript API client untuk persetujuan permintaan cuti

Perbarui antarmuka `ApproveLeaveInput` dan tipe `LeaveRequest` pada `frontend/lib/api.ts` agar menyertakan `handover_id?: string | null` dan `team_note?: string`. Sesuaikan fungsi `approveLeaveRequest(id: string, input: ApproveLeaveInput)` agar mengirimkan field `handover_id` dan `team_note` dalam body JSON ke backend.

- Interface ApproveLeaveInput memuat handover_id dan team_note
- Interface LeaveRequest memuat field handover_id dan team_note
- Fungsi approveLeaveRequest mengirimkan payload baru dalam format JSON

```tsx
export interface ApproveLeaveInput {
  note?: string;
  handover_id?: string | null;
  team_note?: string;
}

export interface LeaveRequest {
  id: string;
  employee_id: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: 'SUBMITTED' | 'APPROVED' | 'REJECTED';
  reviewer_id?: string | null;
  review_note?: string;
  handover_id?: string | null;
  team_note?: string;
  created_at: string;
  decided_at?: string | null;
}

export async function approveLeaveRequest(id: string, input: ApproveLeaveInput): Promise<LeaveRequest> {
  return fetchApi<LeaveRequest>(`/leave-requests/${id}/approve`, {
    method: 'POST',
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui form persetujuan di LeaveReviewPanel dengan pilihan pengganti tugas dan catatan tim

Perbarui komponen `LeaveReviewPanel` dan `ReviewItem` untuk menerima daftar `employees: Employee[]`. Pada `ReviewItem`, tambahkan state `handoverId` (string) dan `teamNote` (string). Tambahkan input dropdown (select) untuk memilih karyawan pengganti (`handoverId`) dengan filter yang mengecualikan pemohon cuti (`request.employeeId` sesuai NOTE-LV-021) serta input textarea untuk catatan tim (`teamNote` sesuai LV-022). Perbarui fungsi `decide('approve')` untuk memvalidasi di sisi klien bahwa minimal salah satu antara `handoverId` atau `teamNote` terisi (sesuai aturan GW-LV-PILIH-SPLIT). Kirim payload `{ note, handover_id: handoverId || null, team_note: teamNote }` ke fungsi `approveLeaveRequest` yang telah diperbarui.

- Dropdown pengganti tugas menampilkan daftar karyawan selain pemohon cuti.
- Menekan tombol Setujui saat pengganti kosong dan catatan tim kosong memicu pesan error 'Pilih pengganti atau tulis catatan untuk tim.' tanpa mengirim request.
- Menyetujui dengan memilih pengganti, mengisi catatan tim, atau keduanya berhasil memanggil approveLeaveRequest dengan payload yang sesuai.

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

  const handoverCandidates = employees.filter((e) => e.id !== request.employeeId);

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "approve" && !handoverId && teamNote.trim() === "") {
      setError("Pilih pengganti atau tulis catatan untuk tim.");
      return;
    }
    setBusy(true);
    try {
      const decided = decision === "approve"
        ? await approveLeaveRequest(request.id, {
            note: note.trim() || undefined,
            handover_id: handoverId || null,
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

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar employees ke komponen LeaveReviewPanel dan LeaveList di LeaveWorkspace

Perbarui pemanggilan `LeaveReviewPanel` di dalam `LeaveWorkspace` agar meneruskan prop `employees={employees}` yang sudah dimuat dari state. Teruskan pula prop `employees={employees}` ke `LeaveList` agar dapat memetakan ID pengganti (`handover_id`) menjadi nama karyawan pengganti saat ditampilkan.

- Komponen LeaveReviewPanel menerima array employees tanpa error type checking.
- Komponen LeaveList menerima array employees untuk resolusi nama pengganti.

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
            title={manager ? "Semua permintaan cuti" : "Permintaan saya"}
            requests={requests}
            employees={employees}
            showEmployee={manager}
          />
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan kolom informasi pengganti tugas dan catatan tim pada LeaveList

Perbarui `LeaveListProps` untuk menerima opsi `employees?: Employee[]`. Tambahkan kolom atau informasi ringkasan 'Pengganti & Catatan Tim' pada tabel permintaan cuti untuk menampilkan nama karyawan pengganti (dicari berdasarkan `r.handover_id` di list `employees`) dan isi catatan tim (`r.team_note`) bila ada, khususnya pada permintaan yang telah disetujui (NOTE-LV-007 / NOTE-LV-021).

- Baris cuti yang disetujui menampilkan nama pengganti tugas jika handover_id terisi.
- Baris cuti yang memiliki catatan tim menampilkan isi catatan tim.
- Jika handover_id dan team_note tidak diisi (misalnya saat ditolak atau menunggu), kolom menampilkan tanda strip (—).

```tsx
interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  employees?: Employee[];
  showEmployee?: boolean;
}

export function LeaveList({ title, requests, employees = [], showEmployee }: LeaveListProps) {
  const employeeMap = new Map(employees.map((e) => [e.id, e.name]));
  // ...
  // Di dalam thead tr:
  // <th scope="col">Pengganti / Tim</th>
  // <th scope="col">Catatan</th>
  // Di dalam tbody tr:
  // <td>{r.handover_id ? employeeMap.get(r.handover_id) ?? r.handover_id : "—"}{r.team_note ? ` (Tim: ${r.team_note})` : ""}</td>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan aturan styling untuk input pengganti tugas dan catatan tim pada form review

Tambahkan class CSS pendukung pada `frontend/features/leave/leave.css` untuk elemen form persetujuan atasan: `.leave-review__approval-fields` untuk mengatur tata letak select pengganti tugas dan textarea catatan tim dalam grid vertikal dengan jarak rapat, serta label pembantu `.leave-review__field-label` agar konsisten dengan desain sistem yang ada.

- Input select pengganti dan textarea catatan tim tertata rapi di dalam card item review tanpa meluap (overflow).
- Label dan deskripsi pembantu memiliki ukuran font dan warna yang seragam dengan elemen review note yang ada.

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
  color: var(--color-ink-muted);
}

.leave-review__help {
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestApproveValidation

Perbarui unit test domain untuk aturan persetujuan cuti dengan handover_id dan team_note

Perbarui pengujian pada layer domain untuk method Approve pada LeaveRequest. Tambahkan skenario penolakan jika handoverID dan teamNote keduanya kosong (ErrHandoverOrNoteRequired sesuai NOTE-GW-LV-PILIH-SPLIT), penolakan jika handoverID sama dengan employeeID pemohon (ErrHandoverSelf sesuai NOTE-LV-021), serta pengujian sukses jika hanya memilih handoverID, hanya mengisi teamNote, atau mengisi keduanya.

- Test gagal jika req.Approve dipanggil tanpa handoverID dan tanpa teamNote
- Test gagal jika req.Approve dipanggil dengan handoverID sama dengan pemohon cuti
- Test lulus jika req.Approve dipanggil dengan handoverID valid, teamNote valid, atau keduanya

```go
func TestApproveRequiresHandoverOrTeamNote(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	if err := req.Approve(budi, "", nil, "", now); !errors.Is(err, ErrHandoverOrNoteRequired) {
		t.Fatalf("want ErrHandoverOrNoteRequired, got %v", err)
	}
	selfID := rina.ID
	if err := req.Approve(budi, "", &selfID, "", now); !errors.Is(err, ErrHandoverSelf) {
		t.Fatalf("want ErrHandoverSelf, got %v", err)
	}
	dimasID := "e-dimas"
	if err := req.Approve(budi, "Oke", &dimasID, "Catatan tim", now); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.Status != StatusApproved || *req.HandoverID != dimasID || req.TeamNote != "Catatan tim" {
		t.Fatalf("unexpected approved req: %+v", req)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveWithHandoverAndTeamNote

Perbarui unit test application service untuk menyertakan input ReviewInput pada persetujuan cuti

Perbarui pemanggilan metode service.Approve pada unit test application service agar meneruskan struct ReviewInput yang memuat HandoverID dan TeamNote. Tambahkan assertion bahwa trace yang dicatat tetap domain.TraceApprove (LV-003) serta field HandoverID dan TeamNote tersimpan pada domain model hasil persetujuan.

- Skenario pengujian Approve berhasil menyimpan handover_id dan team_note
- Event log di store tetap mencatat trace persetujuan LV-003

```go
func TestApproveStoresHandoverAndTeamNote(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("submit failed: %v", err)
	}
	handover := "e-dimas"
	approved, err := svc.Approve(context.Background(), "e-budi", created.ID, ReviewInput{
		Note: "Disetujui",
		HandoverID: &handover,
		TeamNote: "Mohon koordinasi pekerjaan",
	})
	if err != nil {
		t.Fatalf("approve failed: %v", err)
	}
	if approved.Status != domain.StatusApproved || *approved.HandoverID != handover || approved.TeamNote != "Mohon koordinasi pekerjaan" {
		t.Fatalf("unexpected approved: %+v", approved)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != domain.TraceApprove {
		t.Fatalf("unexpected log events: %+v", store.Log)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui HTTP handler test untuk endpoint persetujuan cuti dengan payload baru dan penanganan error validasi

Sesuaikan pemanggilan POST `/api/v1/leave-requests/{id}/approve` di `TestSubmitThenApprove` dengan mengirim body JSON yang memuat `handover_id` dan/atau `team_note`. Tambahkan test case untuk memverifikasi respons error 422 Unprocessable Entity saat payload kosong (`{}`) atau saat `handover_id` sama dengan pemohon cuti.

- Panggilan approve tanpa handover_id dan tanpa team_note menghasilkan kode status HTTP 422
- Panggilan approve dengan handover_id atau team_note yang valid menghasilkan kode status HTTP 200 dan status APPROVED

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Test validation failure when both handover and team note are missing
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422 for empty handover/note, got %d", code)
	}

	// Test successful approval
	approvePayload := `{"handover_id": "e-dimas", "team_note": "Handle task ya"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approvePayload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

## S15 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui unit test LeaveReviewPanel untuk pengujian pemilihan pengganti tugas dan catatan tim

Perbarui mock data dan prop pada pengujian komponen `LeaveReviewPanel` agar menerima `employees`. Tambahkan test case yang memastikan: tombol 'Setujui' menampilkan alert error jika pengganti belum dipilih dan catatan tim kosong; dropdown pengganti tidak menyertakan pemohon cuti itu sendiri; dan pemanggilan `approveLeaveRequest` meneruskan `handover_id` serta `team_note` yang diinputkan atasan.

- Tombol persetujuan gagal dieksekusi dan menampilkan pesan error jika pengganti dan catatan tim tidak diisi
- Daftar opsi pengganti tidak menampilkan nama pemohon cuti
- Pemanggilan fungsi approveLeaveRequest membawa data handover_id dan team_note saat input diisi

```tsx
const employeesList = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-dimas", name: "Dimas", role: "employee" },
  { id: "e-budi", name: "Budi", role: "manager" },
];

it("requires handover or team note before approving", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest");
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employeesList} onDecided={vi.fn()} />);
  const user = userEvent.setup();

  await user.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih pengganti atau tulis catatan untuk tim.");
  expect(approve).not.toHaveBeenCalled();

  await user.type(screen.getByLabelText(/catatan untuk tim/i), "Handle operasional ya");
  await user.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("r1", expect.objectContaining({ team_note: "Handle operasional ya" }));
});
```

## Risiko

- Apakah catatan untuk tim (team_note) memiliki batas panjang karakter tertentu sebagaimana halnya reason (1-500)?
- Apakah karyawan yang ditunjuk sebagai pengganti tugas (handover_id) harus memiliki status aktif atau dari divisi yang sama dengan pemohon cuti? Saat ini BPMN hanya mensyaratkan karyawan lain dan bukan pemohon itu sendiri.
- Apakah pemohon cuti boleh melihat identitas pengganti dan catatan tim saat status masih menunggu (SUBMITTED) atau hanya setelah disetujui (APPROVED)?
- Bagaimana perilaku sistem jika atasan menunjuk pengganti tugas yang juga sedang cuti pada rentang tanggal yang sama? BPMN saat ini tidak mendefinisikan validasi ketersediaan pengganti.
