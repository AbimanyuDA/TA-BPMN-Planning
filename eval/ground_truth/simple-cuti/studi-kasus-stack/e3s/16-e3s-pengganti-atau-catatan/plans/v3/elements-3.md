# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_and_team_note.up.sql

Buat migrasi database untuk kolom pengganti tugas dan catatan tim

Tambahkan kolom replacement_id (merujuk ke tabel employees) dan team_note pada tabel leave_requests. Berikan constraint agar jika status APPROVED, setidaknya replacement_id terisi atau team_note tidak kosong (bisa keduanya), serta replacement_id tidak boleh sama dengan employee_id.

- Migrasi 000003_handover_and_team_note.up.sql dapat dijalankan tanpa galat pada database postgres
- Kolom replacement_id dan team_note berhasil ditambahkan ke tabel leave_requests
- Penyimpanan leave_requests berstatus APPROVED gagal jika replacement_id null dan team_note kosong
- Penyimpanan leave_requests gagal jika replacement_id sama dengan employee_id

```sql
ALTER TABLE leave_requests
    ADD COLUMN replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_replacement_not_requester CHECK (replacement_id IS NULL OR replacement_id <> employee_id),
    ADD CONSTRAINT check_approval_handover_or_note CHECK (
        status <> 'APPROVED' OR (replacement_id IS NOT NULL OR team_note <> '')
    );
```

## S2 [db] CREATE backend/migrations/000003_handover_and_team_note.down.sql

Buat migrasi rollback untuk kolom pengganti tugas dan catatan tim

Tuliskan perintah SQL pembalikan untuk menghapus kolom replacement_id dan team_note beserta constraint yang terkait dari tabel leave_requests.

- Migrasi 000003_handover_and_team_note.down.sql dapat dieksekusi tanpa galat dan mengembalikan struktur tabel ke skema migrasi 000002

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_approval_handover_or_note,
    DROP CONSTRAINT IF EXISTS check_replacement_not_requester,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS replacement_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui pemetaan query postgres untuk menyertakan replacement_id dan team_note

Perbarui query query/metode persistence di adapter Store (seperti saat pembacaan dan pembaruan/persetujuan pengajuan cuti) agar mengakomodasi field ReplacementID dan TeamNote ke dan dari tabel leave_requests.

- Query persetujuan cuti berhasil menyimpan nilai replacement_id dan team_note ke database
- Scan data leave_requests memuat nilai replacement_id dan team_note dengan benar

```go
// Saat melakukan query scan atau update persetujuan pengajuan cuti
// Sesuaikan query UPDATE/SELECT dengan kolom replacement_id dan team_note:
`UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, replacement_id = $5, team_note = $6, decided_at = $7
WHERE id = $1`
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Tambah field pengganti dan catatan tim serta validasi persetujuan di domain

Perbarui struct LeaveRequest dan fungsi/metode persetujuan untuk mendukung penunjukan pengganti tugas (LV-021) dan penulisan catatan tim (LV-022). Validasi aturan inclusive gateway GW-LV-PILIH-SPLIT: saat persetujuan, minimal salah satu dari pengganti atau catatan tim harus diisi, dan pengganti harus karyawan lain bukan pemohon.

- LeaveRequest memiliki field SubstituteID, SubstituteName, dan TeamNotes.
- Mengembalikan ErrApprovalChoiceRequired jika SubstituteID dan TeamNotes keduanya kosong saat persetujuan.
- Mengembalikan ErrSubstituteSelf jika SubstituteID sama dengan EmployeeID pemohon.
- Persetujuan berhasil jika salah satu atau keduanya diisi dan SubstituteID bukan pemohon.

```go
var (
	ErrApprovalChoiceRequired = errors.New("paling tidak salah satu dari pengganti atau catatan tim harus diisi")
	ErrSubstituteSelf         = errors.New("pengganti harus karyawan lain bukan pemohon")
)

type LeaveRequest struct {
	// existing fields...
	SubstituteID   string
	SubstituteName string
	TeamNotes      string
}

func (r LeaveRequest) Approve(substituteID, substituteName, teamNotes string) (LeaveRequest, error) {
	substituteID = strings.TrimSpace(substituteID)
	teamNotes = strings.TrimSpace(teamNotes)
	if substituteID == "" && teamNotes == "" {
		return LeaveRequest{}, ErrApprovalChoiceRequired
	}
	if substituteID != "" && substituteID == r.EmployeeID {
		return LeaveRequest{}, ErrSubstituteSelf
	}
	r.SubstituteID = substituteID
	r.SubstituteName = substituteName
	r.TeamNotes = teamNotes
	r.Status = StatusApproved
	return r, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui ApproveInput dan Service.Approve di layer application

Ubah input DTO ApproveInput agar memuat SubstituteID dan TeamNotes. Pada Service.Approve, muat data karyawan pengganti jika SubstituteID disediakan untuk mendapatkan nama pengganti dan memastikan validitasnya, lalu teruskan ke domain LeaveRequest.

- ApproveInput menerima substitute_id dan team_notes.
- Memverifikasi karyawan pengganti jika substitute_id dikirimkan.
- Memanggil req.Approve dengan data pengganti dan catatan tim lalu menyimpannya melalui Store.

```go
type ApproveInput struct {
	SubstituteID string `json:"substitute_id"`
	TeamNotes    string `json:"team_notes"`
}

func (s Service) Approve(ctx context.Context, actorID, requestID string, in ApproveInput) (domain.LeaveRequest, error) {
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	var subName string
	if strings.TrimSpace(in.SubstituteID) != "" {
		sub, err := s.actor(ctx, in.SubstituteID)
		if err != nil {
			return domain.LeaveRequest{}, err
		}
		subName = sub.Name
	}
	approved, err := req.Approve(in.SubstituteID, subName, in.TeamNotes)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, approved, domain.TraceApprove)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · approve

Ubah HTTP handler persetujuan cuti untuk membaca payload persetujuan

Perbarui handler `approve` agar membaca payload JSON `application.ApproveInput` menggunakan fungsi `decode` dan meneruskannya ke usecase persetujuan, serta memetakan error baru ke respons HTTP yang sesuai.

- Request ke `POST /api/v1/leave-requests/{id}/approve` mem-parse JSON body berupa `substitute_id` dan `team_notes`.
- Mengembalikan status 400 Bad Request jika JSON body tidak valid atau melanggar aturan validasi pemilihan.
- Mengembalikan respons 200 OK beserta data cuti yang telah disetujui jika sukses.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.ApproveInput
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

Perbarui klien API frontend untuk fungsi approve

Ubah method/fungsi pengiriman API `approveLeaveRequest` (atau padanannya) pada frontend/lib/api.ts agar menerima parameter opsi persetujuan (substituteId dan teamNotes) dan mengirimkannya sebagai request body ke backend.

- Fungsi klien API menerima substitute_id dan team_notes dalam payload.
- Payload dikirim dengan metode POST ke endpoint `/api/v1/leave-requests/{id}/approve` dengan header X-Actor-Id.

```typescript
export interface ApproveLeaveInput {
  substitute_id?: string;
  team_notes?: string;
}

export async function approveLeaveRequest(id: string, input: ApproveLeaveInput, actorId: string) {
  const res = await fetch(`/api/v1/leave-requests/${id}/approve`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Actor-Id': actorId,
    },
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    throw new Error('Gagal menyetujui pengajuan cuti');
  }
  return res.json();
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambah input penunjukan pengganti dan catatan tim saat menyetujui pengajuan

Perbarui komponen ReviewItem dan LeaveReviewPanel untuk menerima prop employees. Saat atasan melakukan approval, tampilkan opsi penunjukan pengganti (LV-021, karyawan selain pemohon) dan/atau catatan tim (LV-022). Validasi aturan inclusive gateway GW-LV-PILIH-SPLIT: atasan harus mengisi pengganti, catatan tim, atau keduanya (minimal salah satu) sebelum menyetujui. Sesuaikan pemanggilan API approveLeaveRequest.

- Dropdown pilihan pengganti tidak menampilkan nama pemohon yang sedang ditinjau.
- Form menolak approval jika pengganti belum dipilih dan catatan tim kosong.
- Approval berhasil jika salah satu atau kedua pilihan diisi.

```tsx
interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onDecided: (decided: LeaveRequest) => void;
}

// di dalam ReviewItem:
const [substituteId, setSubstituteId] = useState("");
const [teamNote, setTeamNote] = useState("");
const candidateEmployees = employees.filter((e) => e.id !== request.employeeId);

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (decision === "approve" && !substituteId && teamNote.trim() === "") {
    setError("Pilih pengganti tugas, tulis catatan tim, atau keduanya.");
    return;
  }
  // jalankan approveLeaveRequest(actorId, request.id, { substituteId, teamNote }) atau reject
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan daftar karyawan ke LeaveReviewPanel

Perbarui pemanggilan LeaveReviewPanel di dalam LeaveWorkspace agar meneruskan daftar karyawan (employees) untuk kebutuhan seleksi pengganti tugas (LV-021).

- LeaveReviewPanel menerima properti employees dari state LeaveWorkspace tanpa error tipe.

```tsx
<LeaveReviewPanel
  actorId={actorId}
  requests={requests}
  employees={employees}
  onDecided={reload}
/>
```

## S10 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi pengganti dan catatan tim pada daftar cuti

Tambahkan kolom atau detail untuk menampilkan pengganti tugas dan catatan tim pada tabel daftar cuti jika data tersebut tersedia pada objek LeaveRequest.

- Kolom pengganti menampilkan nama karyawan pengganti jika ada.
- Catatan tim atau catatan penolakan ditampilkan sesuai data pengajuan.

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Status</th>
    <th scope="col">Pengganti</th>
    <th scope="col">Catatan</th>
  </tr>
</thead>
// ...
<td>{r.substituteName || "—"}</td>
<td className="leave-muted">{r.reviewNote || r.teamNote || "—"}</td>
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya visual untuk kontrol penunjukan pengganti dan catatan persetujuan

Tambahkan selector CSS untuk fieldset atau container pemilihan pengganti dan catatan persetujuan tim pada leave-review.

- Container .leave-review__approval-fields memiliki jarak antar elemen yang konsisten dengan styling form yang sudah ada.

```css
.leave-review__approval-fields {
  display: grid;
  gap: 12px;
  margin-top: 8px;
}

.leave-review__approval-fields label {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestApproveConditions

Uji aturan persetujuan dengan pengganti tugas dan/atau catatan tim

Perbarui dan tambahkan pengujian domain saat persetujuan permohonan cuti (LV-021, LV-022, GW-LV-PILIH-SPLIT). Pastikan validasi bahwa minimal salah satu dari pengganti tugas atau catatan untuk tim diisi, pengganti bukan pemohon sendiri, dan keduanya dapat diisi secara bersamaan.

- Test gagal jika DecideApproval dipanggil tanpa substituteID dan tanpa teamNote
- Test gagal jika substituteID sama dengan employeeID pemohon
- Test berhasil jika salah satu atau kedua data diisi dengan valid dan status menjadi StatusApproved

```go
func TestApproveRequirements(t *testing.T) {
	// Gagal jika keduanya kosong
	if _, err := DecideApproval(pending, budi, "", "", now); !errors.Is(err, ErrApprovalDetailRequired) {
		t.Fatalf("want ErrApprovalDetailRequired, got %v", err)
	}
	// Gagal jika pengganti adalah pemohon sendiri
	if _, err := DecideApproval(pending, budi, pending.EmployeeID, "", now); !errors.Is(err, ErrSubstituteSelf) {
		t.Fatalf("want ErrSubstituteSelf, got %v", err)
	}
	// Berhasil dengan pengganti atau catatan atau keduanya
	got, err := DecideApproval(pending, budi, "e-siti", "Catatan tim", now)
	if err != nil || got.Status != StatusApproved || got.SubstituteID != "e-siti" || got.TeamNote != "Catatan tim" {
		t.Fatalf("unexpected result: %+v, %v", got, err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveService

Uji pemanggilan service approval dengan data pengganti dan catatan tim serta pencatatan jejak proses

Perbarui unit test pada layer application service untuk metode Approve agar menerima parameter pengganti dan catatan tim, serta memverifikasi log audit/trace yang dihasilkan untuk LV-021 dan LV-022.

- `svc.Approve` menerima payload `ApproveInput` dengan substituteID dan teamNote
- Hasil eksekusi memperbarui entitas dan mencatat log trace permohonan dengan benar

```go
func TestApproveStoresSubstituteAndTeamNoteWithTraces(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Approve(context.Background(), "e-budi", req.ID, ApproveInput{
		SubstituteID: "e-siti",
		TeamNote:     "Tolong backup",
	})
	if err != nil || got.Status != domain.StatusApproved {
		t.Fatalf("unexpected error: %v", err)
	}
	// Memastikan jejak aktivitas tercatat
	if len(store.Log) < 2 {
		t.Fatalf("expected trace logs recorded, got %+v", store.Log)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Uji endpoint HTTP POST approve dengan payload pengganti dan catatan tim

Perbarui TestSubmitThenApprove pada handler_test.go agar mengirimkan request body berisi substituteId dan teamNote sesuai validasi baru, serta memvalidasi respon status 200 dan data yang tersimpan.

- Pengujian HTTP POST approve mengirimkan payload JSON berisi substituteId atau teamNote
- Response status mengembalikan 200 OK dengan status permohonan APPROVED
- Pengujian dengan payload kosong `{}` ditolak dengan status HTTP 400 Bad Request

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	payload := `{"substituteId":"e-siti","teamNote":"Handover ke Siti"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", payload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

## S15 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Uji interaksi form approval pada LeaveReviewPanel dengan input pengganti dan catatan tim

Perbarui unit test LeaveReviewPanel untuk memvalidasi interaksi user saat menyetujui: tombol persetujuan dinonaktifkan/ditolak jika kedua field kosong atau pengganti adalah diri pemohon, dan API approveLeaveRequest terpanggil dengan parameter yang sesuai saat diisi.

- Form review panel menyediakan input penunjukan pengganti tugas dan catatan tim
- Fungsi approveLeaveRequest terpanggil dengan data input saat disetujui
- Pemberian peringatan atau tombol disabled jika kedua field kosong

```tsx
it("approves with substitute and team note", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.type(screen.getByLabelText(/pengganti/i), "e-siti");
  await userEvent.type(screen.getByLabelText(/catatan untuk tim/i), "Tolong backup pekerjaan Rina");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
    substituteId: "e-siti",
    teamNote: "Tolong backup pekerjaan Rina",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

## Risiko

- Apakah ada batasan khusus mengenai role pengganti (apakah harus memiliki role 'employee' saja atau boleh role 'manager')?
- Apakah ada panjang karakter maksimum untuk team_note sebagaimana halnya kolom reason (1-500 karakter)?
- Apakah ada batasan panjang maksimum untuk teks catatan tim (LV-022) yang belum ditentukan dalam BPMN?
- Apakah penunjukan pengganti tugas (LV-021) memerlukan konfirmasi persetujuan dari karyawan yang ditunjuk sebagai pengganti sebelum cuti sah disetujui?
- BPMN tidak mendefinisikan apakah karyawan pengganti harus memberikan konfirmasi/persetujuan atas penunjukan tugas tersebut.
- Apakah penunjukan pengganti memerlukan daftar pilihan karyawan valid dari sistem (dropdown) atau sekadar input teks ID karyawan?
- Apakah ada batasan panjang maksimum untuk catatan tim (team note) pada tugas LV-022?
