# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_handover_and_team_note.up.sql

Tambah kolom handover_employee_id dan team_note serta validasi constraint cuti disetujui

Membuat migration up untuk menambahkan kolom `handover_employee_id` (TEXT opsional berelasi ke tabel `employees`) dan `team_note` (TEXT NOT NULL DEFAULT '') pada tabel `leave_requests`. Menambahkan constraint validasi pada saat status 'APPROVED': (1) handover_employee_id tidak boleh sama dengan employee_id, dan (2) salah satu atau kedua nilai dari handover_employee_id atau team_note harus diisi (tidak boleh dua-duanya kosong saat status disetujui, sesuai gateway inklusif dan note GW-LV-PILIH-SPLIT).

- Migration up berjalan sukses pada PostgreSQL database schema.
- Pengajuan cuti berstatus 'APPROVED' tanpa `handover_employee_id` dan dengan `team_note` kosong ditolak oleh constraint `check_approved_handover_or_team_note`.
- Pengajuan cuti dengan `handover_employee_id` yang sama dengan `employee_id` ditolak oleh constraint `check_handover_not_requester`.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_employee_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_handover_not_requester
        CHECK (handover_employee_id IS NULL OR handover_employee_id <> employee_id),
    ADD CONSTRAINT check_approved_handover_or_team_note
        CHECK (
            status <> 'APPROVED' OR (
                handover_employee_id IS NOT NULL OR team_note <> ''
            )
        );
```

## S2 [db] CREATE backend/migrations/000003_handover_and_team_note.down.sql

Rollback kolom handover_employee_id dan team_note

Membuat migration down untuk membatalkan penambahan constraint dan kolom `handover_employee_id` serta `team_note` pada tabel `leave_requests`.

- Migration down berhasil dijalankan dan mengembalikan skema tabel `leave_requests` ke versi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_approved_handover_or_team_note,
    DROP CONSTRAINT IF EXISTS check_handover_not_requester,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS handover_employee_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui mapping query dan scan data leave_requests dengan kolom handover_employee_id dan team_note

Perbarui fungsi update/review/persetujuan dan query SELECT pada `Store` agar mengikutsertakan kolom `handover_employee_id` dan `team_note` pada saat cuti disetujui dan saat mengambil data permintaan cuti.

- Query penyimpanan data persetujuan cuti berhasil menyimpan `handover_employee_id` dan `team_note`.
- Query pembacaan list/detail permohonan memetakan kedua kolom baru tersebut ke entity domain LeaveRequest tanpa error.

```go
// Pada query update review / persetujuan dan select di store.go:
// UPDATE leave_requests SET status = $1, reviewer_id = $2, review_note = $3, decided_at = $4,
//   handover_employee_id = $5, team_note = $6 WHERE id = $7
_, err := tx.Exec(ctx, `
	UPDATE leave_requests
	SET status = $1, reviewer_id = $2, review_note = $3, decided_at = $4,
	    handover_employee_id = $5, team_note = $6
	WHERE id = $7`,
	req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
	req.HandoverEmployeeID, req.TeamNote, req.ID,
)
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui struct LeaveRequest, error domain, dan fungsi validasi review dengan aturan handover dan team note

Tambahkan kolom HandoverEmployeeID (*string) dan TeamNote (string) ke struct LeaveRequest. Tambahkan konstanta trace baru jika relevan atau error baru ErrReviewSelectionRequired (jika persetujuan tidak memiliki penunjukan pengganti atau catatan tim) dan ErrSelfHandover (jika pengganti adalah pemohon sendiri sesuai note NOTE-LV-021). Perbarui metode Review pada LeaveRequest (atau buat struct ApprovalInput / ReviewInput baru yang menyertakan HandoverEmployeeID dan TeamNote) agar memverifikasi: bila Decision == DecisionApprove, pengganti tidak boleh sama dengan EmployeeID, dan minimal salah satu dari HandoverEmployeeID atau TeamNote terisi (sesuai GW-LV-PILIH-SPLIT & NOTE-GW-LV-PILIH-SPLIT).

- LeaveRequest memiliki field HandoverEmployeeID dan TeamNote
- Menyetujui cuti tanpa HandoverEmployeeID dan tanpa TeamNote menghasilkan error ErrReviewSelectionRequired
- Menyetujui cuti dengan HandoverEmployeeID sama dengan EmployeeID menghasilkan error ErrSelfHandover
- Menyetujui cuti dengan salah satu atau kedua field terisi mengubah status menjadi StatusApproved

```go
var (
	ErrSelfHandover            = errors.New("pengganti tidak boleh diri sendiri")
	ErrReviewSelectionRequired = errors.New("pengganti atau catatan tim wajib diisi saat menyetujui")
)

type LeaveRequest struct {
	ID                 string
	EmployeeID         string
	EmployeeName       string
	StartDate          time.Time
	EndDate            time.Time
	Days               int
	Reason             string
	Status             Status
	ReviewerID         *string
	ReviewNote         string
	HandoverEmployeeID *string
	TeamNote           string
	DecidedAt          *time.Time
	CreatedAt          time.Time
}

func (r *LeaveRequest) Approve(reviewer Employee, handoverID *string, teamNote string, note string, now time.Time) error {
	if reviewer.Role != RoleManager || reviewer.ID == r.EmployeeID {
		return ErrForbidden
	}
	teamNote = strings.TrimSpace(teamNote)
	if (handoverID == nil || *handoverID == "") && teamNote == "" {
		return ErrReviewSelectionRequired
	}
	if handoverID != nil && *handoverID == r.EmployeeID {
		return ErrSelfHandover
	}
	r.Status = StatusApproved
	r.ReviewerID = &reviewer.ID
	r.ReviewNote = strings.TrimSpace(note)
	r.HandoverEmployeeID = handoverID
	r.TeamNote = teamNote
	r.DecidedAt = &now
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · ReviewInput

Perbarui ReviewInput dan fungsi Review pada Service untuk memproses penunjukan pengganti dan catatan tim

Perbarui definisi `ReviewInput` di layer application agar menerima `HandoverEmployeeID *string` dan `TeamNote string` selain `Decision` dan `Note`. Jika `Decision == domain.DecisionApprove`, validasi pengganti jika ada bahwa karyawan pengganti eksis di sistem melalui pemanggilan store/employee check, kemudian jalankan validasi domain approve. Panggil `Store.Update` untuk menyimpan perubahan permintaan cuti beserta event audit / trace.

- Service.Review memproses HandoverEmployeeID dan TeamNote untuk keputusan persetujuan
- Jika pengganti tidak ditemukan di store, Service.Review mengembalikan error
- Jika validasi domain persetujuan gagal, error dikembalikan tanpa memanggil Store.Update
- Data permintaan yang disetujui tersimpan dengan status dan trace LV-003

```go
type ReviewInput struct {
	Decision           domain.Decision `json:"decision"`
	Note               string          `json:"note"`
	HandoverEmployeeID *string         `json:"handover_employee_id"`
	TeamNote           string          `json:"team_note"`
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
	if in.Decision == domain.DecisionApprove {
		if in.HandoverEmployeeID != nil && *in.HandoverEmployeeID != "" {
			if _, err := s.actor(ctx, *in.HandoverEmployeeID); err != nil {
				return domain.LeaveRequest{}, err
			}
		}
		if err := req.Approve(actor, in.HandoverEmployeeID, in.TeamNote, in.Note, s.Now()); err != nil {
			return domain.LeaveRequest{}, err
		}
	} else {
		if err := req.Reject(actor, in.Note, s.Now()); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	return s.Store.Update(ctx, req, in.Decision.Trace())
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · approve

Perbarui handler approve dan pemetaan failure untuk menerima payload pengganti dan catatan tim

Perbarui struct request payload atau deserialisasi pada handler `approve` (atau helper review) di `handler.go` agar membaca `handover_employee_id` dan `team_note` dari request body JSON. Daftarkan error baru dari domain (`ErrSelfHandover` dengan kode `SELF_HANDOVER` / StatusBadRequest 400 dan `ErrReviewSelectionRequired` dengan kode `SELECTION_REQUIRED` / StatusBadRequest 400) ke dalam mapping `failures` agar dikembalikan dengan respons problem yang rapi.

- Endpoint POST /api/v1/leave-requests/{id}/approve menerima payload JSON dengan handover_employee_id dan team_note
- Jika kedua field kosong pada request approve, mengembalikan status 400 dengan code SELECTION_REQUIRED
- Jika handover_employee_id sama dengan id pemohon, mengembalikan status 400 dengan code SELF_HANDOVER
- Respons sukses 200 OK mengembalikan data leave request yang sudah memuat status APPROVED beserta handover_employee_id dan team_note

```go
type approveRequest struct {
	Note               string  `json:"note"`
	HandoverEmployeeID *string `json:"handover_employee_id"`
	TeamNote           string  `json:"team_note"`
}

func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	var body approveRequest
	if !decode(w, r, &body) {
		return
	}
	id := r.PathValue("id")
	in := application.ReviewInput{
		Decision:           domain.DecisionApprove,
		Note:               body.Note,
		HandoverEmployeeID: body.HandoverEmployeeID,
		TeamNote:           body.TeamNote,
	}
	updated, err := h.Service.Review(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · approveLeaveRequest

Perbarui fungsi API client frontend untuk mengirim handover_employee_id dan team_note saat approve

Perbarui antarmuka `ApproveLeaveInput` dan fungsi `approveLeaveRequest` (atau fungsi sejenis di `frontend/lib/api.ts`) agar menyertakan parameter `handover_employee_id?: string | null` dan `team_note?: string` serta memperbarui interface `LeaveRequest` pada TypeScript frontend agar menyertakan kedua atribut baru tersebut.

- Type ApproveLeaveInput dan LeaveRequest memuat field handover_employee_id dan team_note
- Fungsi approveLeaveRequest mengirim payload JSON yang mencakup handover_employee_id dan team_note ke backend

```ts
export interface ApproveLeaveInput {
  note?: string;
  handover_employee_id?: string | null;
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
  handover_employee_id?: string | null;
  team_note?: string;
  decided_at?: string | null;
  created_at: string;
}

export async function approveLeaveRequest(actorId: string, id: string, input: ApproveLeaveInput): Promise<LeaveRequest> {
  return request<LeaveRequest>(`/api/v1/leave-requests/${id}/approve`, {
    method: 'POST',
    headers: { 'X-Actor-Id': actorId },
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Kirim daftar karyawan ke LeaveReviewPanel

Perbarui pemanggilan komponen `LeaveReviewPanel` di dalam `LeaveWorkspace` agar meneruskan prop `employees={employees}`. Hal ini diperlukan agar panel review atasan dapat menampilkan daftar opsi karyawan pengganti yang valid saat atasan menunjuk pengganti tugas (LV-021).

- LeaveReviewPanel menerima prop employees berupa daftar Employee[]
- Komponen LeaveWorkspace dapat dikompilasi tanpa error TypeScript

```tsx
// frontend/features/leave/leave-workspace.tsx
// ... di dalam return LeaveWorkspace render LeaveReviewPanel:
{manager && (
  <LeaveReviewPanel
    actorId={actorId}
    requests={requests}
    employees={employees}
    onDecided={reload}
  />
)}
```

## S9 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui LeaveReviewPanel dan ReviewItem untuk input penunjukan pengganti tugas dan catatan tim

Perbarui props `LeaveReviewPanelProps` dan `ReviewItemProps` untuk menerima `employees: Employee[]`. Pada `ReviewItem`, tambahkan state `handoverEmployeeId` (string) dan `teamNote` (string). Tambahkan input dropdown (select) pengganti tugas (memfilter karyawan selain pemohon sesuai NOTE-LV-021) dan textarea untuk catatan tim (LV-022). Sebelum memanggil `approveLeaveRequest`, lakukan validasi client-side: salah satu atau kedua dari pengganti tugas atau catatan tim harus diisi sesuai aturan gateway inklusif GW-LV-PILIH-SPLIT / NOTE-GW-LV-PILIH-SPLIT. Jika keduanya kosong saat tombol Setujui ditekan, tampilkan pesan validasi error 'Tunjuk pengganti, tulis catatan untuk tim, atau keduanya.'

- Form review menampilkan pilihan karyawan pengganti yang mengecualikan pemohon cuti
- Form review menampilkan field teks untuk catatan tim
- Menekan tombol Setujui saat pengganti dan catatan tim keduanya kosong memunculkan pesan validasi error
- Menyetujui cuti dengan pengganti, catatan tim, atau keduanya berhasil memanggil approveLeaveRequest dengan payload yang sesuai

```tsx
interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onDecided: (decided: LeaveRequest) => void;
}

// di dalam ReviewItem:
const [handoverEmployeeId, setHandoverEmployeeId] = useState("");
const [teamNote, setTeamNote] = useState("");

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (decision === "approve" && !handoverEmployeeId && !teamNote.trim()) {
    setError("Tunjuk pengganti, tulis catatan untuk tim, atau keduanya.");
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

Tampilkan informasi pengganti dan catatan tim pada daftar permintaan cuti

Perbarui `LeaveList` untuk menampilkan kolom atau rincian pengganti tugas dan catatan tim pada baris tabel atau di samping catatan review, sehingga pemohon maupun manajer dapat melihat pengganti yang ditunjuk dan pesan untuk tim pada permintaan yang telah disetujui.

- Permintaan yang disetujui menampilkan catatan tim dan pengganti tugas jika tersedia
- Jika tidak ada catatan atau pengganti, tanda dash '—' tetap ditampilkan dengan rapi

```tsx
// frontend/features/leave/leave-list.tsx
// ... di dalam tbody tr pemetaan r:
<td className="leave-muted">
  {r.reviewNote && <div>{r.reviewNote}</div>}
  {r.handover_employee_id && (
    <div className="leave-handover-info">Pengganti: {r.handover_employee_id}</div>
  )}
  {r.team_note && (
    <div className="leave-team-note">Catatan tim: {r.team_note}</div>
  )}
  {!r.reviewNote && !r.handover_employee_id && !r.team_note && "—"}
</td>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya tampilan form penunjukan pengganti dan catatan tim pada panel review

Tambahkan aturan CSS baru pada `frontend/features/leave/leave.css` untuk elemen form review tambahan (`.leave-review__fields`, `.leave-review__field`, `.leave-handover-info`, `.leave-team-note`) agar tata letak dropdown pengganti dan input catatan tim konsisten dengan desain sistem yang ada.

- Dropdown pengganti tugas dan textarea catatan tim memiliki jarak margin dan padding yang proporsional sesuai variabel styling yang ada
- Tampilan responsif dan tidak merusak layout list review yang sudah ada

```css
.leave-review__fields {
  display: grid;
  gap: 12px;
  margin-top: 8px;
}

.leave-review__field label {
  display: block;
  font-size: 0.875rem;
  font-weight: 500;
  margin-bottom: 4px;
  color: var(--color-ink);
}

.leave-handover-info,
.leave-team-note {
  font-size: 0.8125rem;
  margin-top: 2px;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestApproveValidation

Perbarui unit test domain untuk aturan persetujuan cuti dengan penunjukan pengganti dan catatan tim

Perbarui dan tambahkan pengujian unit pada domain `LeaveRequest` untuk mencakup logika persetujuan (`Approve`): (1) berhasil menyetujui jika hanya menunjuk pengganti tugas, (2) berhasil menyetujui jika hanya menulis catatan untuk tim, (3) berhasil menyetujui jika menunjuk pengganti tugas dan catatan tim sekaligus, (4) menolak persetujuan jika keduanya kosong dengan error `ErrReviewSelectionRequired`, dan (5) menolak persetujuan jika menunjuk pemohon sendiri sebagai pengganti dengan error `ErrSelfHandover`.

- `go test ./backend/internal/leave/domain/...` lolos.
- Error `ErrReviewSelectionRequired` dikembalikan ketika `handoverID == nil` dan `teamNote == ""`.
- Error `ErrSelfHandover` dikembalikan ketika `handoverID == req.EmployeeID`.
- Persetujuan berhasil saat minimal salah satu dari pengganti atau catatan tim diisi.

```go
func TestApproveRequiresHandoverOrTeamNote(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(19), "Acara keluarga", now)
	dimasID := "e-dimas"
	rinaID := "e-rina"

	// Keduanya kosong harus gagal
	if err := req.Approve(budi, nil, "", "", now); !errors.Is(err, ErrReviewSelectionRequired) {
		t.Fatalf("want ErrReviewSelectionRequired, got %v", err)
	}
	// Menunjuk diri sendiri harus gagal
	if err := req.Approve(budi, &rinaID, "", "", now); !errors.Is(err, ErrSelfHandover) {
		t.Fatalf("want ErrSelfHandover, got %v", err)
	}
	// Salah satu terisi (handover saja) harus sukses
	if err := req.Approve(budi, &dimasID, "", "OK", now); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if req.Status != StatusApproved || req.HandoverEmployeeID == nil || *req.HandoverEmployeeID != dimasID {
		t.Fatalf("unexpected request after approve: %+v", req)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestReviewRecordsTheBranchTask

Perbarui unit test service untuk review persetujuan dengan input pengganti dan catatan tim

Perbarui skenario pengujian `Service.Review` pada `service_test.go` agar input `ReviewInput` menyertakan `HandoverEmployeeID` dan `TeamNote` pada skenario persetujuan (`DecisionApprove`). Uji kasus sukses saat menyetujui dengan pengganti valid, dan kasus gagal saat pengganti bukan karyawan terdaftar di sistem.

- `go test ./backend/internal/leave/application/...` lolos.
- `Service.Review` berhasil menyimpan status `StatusApproved`, `handover_employee_id`, dan `team_note`.
- Persetujuan dengan `HandoverEmployeeID` karyawan fiktif/tidak ditemukan mengembalikan error `domain.ErrNotFound`.

```go
func TestReviewApprovalWithHandoverAndTeamNote(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	hID := "e-dimas"
	in := ReviewInput{
		Decision:           domain.DecisionApprove,
		Note:               "Disetujui",
		HandoverEmployeeID: &hID,
		TeamNote:           "Tolong bantu cover tugas",
	}
	got, err := svc.Review(context.Background(), "e-budi", created.ID, in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusApproved || got.TeamNote != "Tolong bantu cover tugas" {
		t.Fatalf("unexpected approved request: %+v", got)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui pengujian HTTP handler approve untuk menerima payload handover_employee_id dan team_note

Perbarui pemanggilan endpoint POST `/api/v1/leave-requests/{id}/approve` pada `handler_test.go` agar mengirim JSON body yang valid dengan salah satu atau kedua field `handover_employee_id` dan `team_note`. Tambahkan pengujian bahwa respons mengembalikan status 400 Bad Request jika kedua field kosong (`SELECTION_REQUIRED`) atau jika menunjuk pemohon sendiri (`SELF_HANDOVER`).

- `go test ./backend/internal/leave/adapter/http/...` lolos.
- POST approve tanpa pengganti maupun catatan tim mengembalikan HTTP status 400 Bad Request.
- POST approve dengan payload lengkap mengembalikan HTTP status 200 OK dengan field `handover_employee_id` dan/atau `team_note` pada data respons.

```go
func TestApproveValidations(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Payload kosong harus ditolak karena tidak ada pengganti atau catatan tim
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400 when selection missing, got %d", code)
	}

	// Sukses jika menyertakan catatan tim
	validApprove := `{"team_note":"Dimas backup rina","note":"ok"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", validApprove)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

## S15 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanelTests

Perbarui unit test LeaveReviewPanel untuk pemilihan pengganti tugas dan catatan tim

Perbarui mock data dan pengetesan pada `leave-review-panel.test.tsx` dengan meneruskan prop `employees`. Tambahkan skenario pengujian: (1) tombol 'Setujui' menampilkan pesan error jika pengganti belum dipilih dan catatan tim belum diisi, (2) opsi pemohon cuti tidak muncul di dropdown pengganti (hanya menampilkan karyawan lain), (3) berhasil menyetujui jika pengganti dipilih atau catatan tim diisi, dengan payload `approveLeaveRequest` yang sesuai.

- `pnpm test frontend/features/leave/leave-review-panel.test.tsx` lolos.
- Pesan validasi muncul ketika tombol Setujui diklik tanpa memilih pengganti dan tanpa catatan tim.
- Dropdown pengganti tugas tidak menyertakan pemohon permintaan cuti.
- `approveLeaveRequest` dipanggil dengan objek input yang mencakup `handover_employee_id` dan `team_note`.

```tsx
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
  { id: "e-budi", name: "Budi", role: "MANAGER" },
];

it("validates that handover or team note is required before approving", async () => {
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={vi.fn()} />);
  const user = userEvent.setup();

  await user.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Tunjuk pengganti, tulis catatan untuk tim, atau keduanya.");
});

it("approves when handover or team note is provided", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} employees={employees} onDecided={onDecided} />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("Catatan untuk tim"), "Dimas tolong handle ya");
  await user.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
    note: "",
    handover_employee_id: null,
    team_note: "Dimas tolong handle ya",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

## Risiko

- Apakah ada batasan panjang karakter maksimum untuk team_note sebagaimana halnya kolom reason (1-500 karakter)? BPMN tidak menyatakan batasan khusus untuk team_note.
- Apakah ada batas panjang karakter maksimal untuk team_note sebagaimana halnya reason / review_note di BPMN? Saat ini batas panjang teks tidak ditentukan di BPMN.
- Apakah karyawan pengganti tugas (handover employee) harus berstatus aktif atau berada di departemen/tim yang sama dengan pemohon? BPMN hanya menyebutkan 'karyawan lain, bukan pemohon'.
- Apakah nama karyawan pengganti (handover_employee_name) perlu di-join dan ditampilkan langsung di frontend jika API hanya mengembalikan handover_employee_id?
- Apakah penunjukan pengganti tugas (handover_employee_id) memerlukan konfirmasi/persetujuan dari karyawan yang ditunjuk sebelum cuti resmi aktif, ataukah langsung berlaku saat disetujui atasan?
