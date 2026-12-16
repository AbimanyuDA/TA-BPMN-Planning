# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_and_team_note.up.sql

Buat migrasi skema untuk pengganti tugas dan catatan tim

Menambahkan kolom handover_employee_id (merujuk ke tabel employees) dan team_note (teks catatan tim) pada tabel leave_requests, serta menambahkan constraint bahwa pengganti tugas tidak boleh sama dengan pemohon cuti.

- Kolom handover_employee_id dan team_note berhasil ditambahkan ke tabel leave_requests.
- Foreign key ke tabel employees terpasang pada handover_employee_id.
- Constraint check_handover_not_requester menolak jika handover_employee_id sama dengan employee_id.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_employee_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_handover_not_requester CHECK (handover_employee_id IS NULL OR handover_employee_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_handover_and_team_note.down.sql

Buat migrasi rollback untuk kolom pengganti tugas dan catatan tim

Menghapus constraint check_handover_not_requester, kolom handover_employee_id, dan team_note dari tabel leave_requests.

- Migrasi down berhasil dijalankan dan mengembalikan struktur tabel leave_requests seperti semula.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_handover_not_requester,
    DROP COLUMN IF EXISTS handover_employee_id,
    DROP COLUMN IF EXISTS team_note;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui pemetaan kolom query PostgreSQL pada Store

Memperbarui query SELECT/UPDATE/INSERT (khususnya query persistensi atau scan leave_requests) agar menyertakan kolom handover_employee_id dan team_note pada struktur domain.

- Fungsi persistensi dan pengambilan di store.go mendukung pembacaan dan penulisan handover_employee_id serta team_note.

```go
// Saat melakukan query scan atau update status persetujuan:
// Pastikan handover_employee_id dan team_note dipetakan ke field domain
`UPDATE leave_requests
SET status = $1, reviewer_id = $2, review_note = $3, decided_at = $4, handover_employee_id = $5, team_note = $6
WHERE id = $7::uuid`
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Tambahkan error baru dan perbarui entitas serta method approval pada domain LeaveRequest

Tambahkan error ErrReplacementOrNoteRequired dan ErrInvalidSubstitute. Perbarui struct LeaveRequest dengan field SubstituteID string dan TeamNote string. Perbarui atau tambahkan method penanganan keputusan approve yang memvalidasi bahwa minimal salah satu dari pengganti tugas atau catatan untuk tim diisi, serta memastikan pengganti tugas bukan pemohon sendiri.

- LeaveRequest.Approve mengembalikan ErrForbidden jika aktor bukan RoleManager.
- LeaveRequest.Approve mengembalikan ErrReplacementOrNoteRequired jika substituteID dan teamNote keduanya kosong.
- LeaveRequest.Approve mengembalikan ErrInvalidSubstitute jika substituteID sama dengan EmployeeID pemohon.
- LeaveRequest.Approve berhasil dan memperbarui Status, SubstituteID, serta TeamNote jika validasi terpenuhi.

```go
var (
	ErrReplacementOrNoteRequired = errors.New("pengganti atau catatan tim harus diisi")
	ErrInvalidSubstitute         = errors.New("pengganti tidak boleh diri sendiri")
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
	SubstituteID string
	TeamNote     string
	CreatedAt    time.Time
}

func (r LeaveRequest) Approve(manager Employee, substituteID, teamNote string) (LeaveRequest, error) {
	if manager.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	substituteID = strings.TrimSpace(substituteID)
	teamNote = strings.TrimSpace(teamNote)
	if substituteID == "" && teamNote == "" {
		return LeaveRequest{}, ErrReplacementOrNoteRequired
	}
	if substituteID != "" && substituteID == r.EmployeeID {
		return LeaveRequest{}, ErrInvalidSubstitute
	}
	r.Status = StatusApproved
	r.SubstituteID = substituteID
	r.TeamNote = teamNote
	return r, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · ApproveInput

Perbarui application Service untuk menerima input persetujuan cuti

Definisikan ApproveInput berisi SubstituteID dan TeamNote. Sesuaikan method approval pada Service untuk memvalidasi input persetujuan dan meneruskan perubahan ke store.

- Service.Approve membaca data permohonan cuti dan memanggil method Approve pada entitas domain.
- Service.Approve mengembalikan error jika validasi domain gagal.
- Service.Approve menyimpan perubahan ke Store dengan trace domain.TraceApprove.

```go
type ApproveInput struct {
	SubstituteID string `json:"substitute_id"`
	TeamNote     string `json:"team_note"`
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
	updated, err := req.Approve(actor, in.SubstituteID, in.TeamNote)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Update(ctx, updated, domain.TraceApprove)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · approve

Perbarui HTTP handler approve untuk membaca payload persetujuan dan mapping error baru

Ubah method approve pada Handler untuk mendecode request body ke application.ApproveInput menggunakan helper decode. Tambahkan pemetaan ErrReplacementOrNoteRequired dan ErrInvalidSubstitute ke tabel failures dengan kode status 400 Bad Request.

- Endpoint POST /api/v1/leave-requests/{id}/approve memparsing payload JSON ApproveInput.
- Jika body JSON tidak valid atau terdapat field tak dikenal, handler mengembalikan HTTP 400 BAD_REQUEST.
- Jika domain mengembalikan ErrReplacementOrNoteRequired atau ErrInvalidSubstitute, handler mengembalikan HTTP 400 dengan pesan problem yang sesuai.

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.ApproveInput
	if !decode(w, r, &in) {
		return
	}
	approved, err := h.Service.Approve(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": approved})
}

// Pada slice failures:
// {err: domain.ErrReplacementOrNoteRequired, status: http.StatusBadRequest, problem: problem{"BAD_REQUEST", "Pengganti atau catatan tim wajib diisi."}},
// {err: domain.ErrInvalidSubstitute, status: http.StatusBadRequest, problem: problem{"BAD_REQUEST", "Pengganti tidak boleh diri sendiri."}},
```

## S7 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Perbarui form persetujuan cuti untuk penunjukan pengganti dan catatan tim

Modifikasi komponen ReviewItem dan LeaveReviewPanel untuk menerima prop daftar `employees`. Tambahkan input pilihan pengganti tugas (dropdown karyawan lain selain pemohon) dan textarea catatan tim. Validasi aturan bahwa saat menyetujui, atasan harus mengisi penunjukan pengganti, catatan tim, atau keduanya (minimal salah satu). Kirim payload yang diperbarui saat memanggil fungsi persetujuan.

- Daftar karyawan pengganti tidak menampilkan karyawan yang sedang mengajukan cuti.
- Pemberian approval gagal dan menampilkan pesan error jika atasan tidak memilih pengganti dan tidak mengisi catatan tim.
- Pemberian approval berhasil jika salah satu atau kedua pilihan (pengganti tugas dan catatan tim) terisi.

```tsx
const eligibleCoverEmployees = employees.filter((e) => e.id !== request.employeeId);
const [coverEmployeeId, setCoverEmployeeId] = useState('');
const [teamNote, setTeamNote] = useState('');

async function decide(decision: 'approve' | 'reject') {
  setError(null);
  if (decision === 'reject' && note.trim() === '') {
    setError('Tuliskan alasan penolakan.');
    return;
  }
  if (decision === 'approve' && !coverEmployeeId && teamNote.trim() === '') {
    setError('Tunjuk pengganti tugas, tulis catatan tim, atau keduanya.');
    return;
  }
  setBusy(true);
  try {
    const decided = decision === 'approve'
      ? await approveLeaveRequest(actorId, request.id, { coverEmployeeId: coverEmployeeId || undefined, teamNote: teamNote.trim() || undefined })
      : await rejectLeaveRequest(actorId, request.id, note);
    onDecided(decided);
  } catch (e) {
    setError(e instanceof APIError ? e.message : 'Keputusan gagal disimpan. Coba lagi.');
  } finally {
    setBusy(false);
  }
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Teruskan prop daftar karyawan ke komponen LeaveReviewPanel

Perbarui pemanggilan LeaveReviewPanel di dalam LeaveWorkspace dengan menambahkan prop `employees={employees}` sehingga ReviewItem dapat merender daftar calon pengganti.

- Komponen LeaveReviewPanel menerima array karyawan dari state LeaveWorkspace.
- Dropdown pengganti tugas terisi dengan data karyawan yang tersedia.

```tsx
<LeaveReviewPanel
  actorId={actorId}
  requests={requests}
  employees={employees}
  onDecided={reload}
/>
```

## S9 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan informasi pengganti dan catatan tim pada daftar cuti

Perbarui tabel riwayat permintaan cuti pada komponen LeaveList untuk menampilkan kolom baru berupa 'Pengganti' dan/atau 'Catatan Tim' jika data tersebut ada pada objek LeaveRequest.

- Tabel cuti menampilkan nama pengganti tugas dan catatan tim jika telah disetujui.
- Menampilkan tanda strip ('—') jika data pengganti atau catatan tim kosong.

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
{/* di tbody */}
<td>{r.coverEmployeeName || "—"}</td>
<td>{r.teamNote || "—"}</td>
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya tata letak untuk input persetujuan cuti

Tambahkan kelas utilitas/layout di leave.css untuk membungkus opsi penunjukan pengganti dan catatan tim pada panel review.

- Elemen input review tersusun rapi secara vertikal dengan jarak antar elemen konsisten.

```css
.leave-review__approval-options {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  margin-bottom: 12px;
}

.leave-review__field {
  display: grid;
  gap: 6px;
  font-size: 0.875rem;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestApproveConditions

Tambah unit test domain untuk validasi persetujuan dengan pengganti dan/atau catatan tim

Menambahkan pengujian untuk aturan persetujuan baru: atasan harus menyertakan pengganti (bukan pemohon), catatan tim, atau keduanya (inclusive gateway GW-LV-PILIH-SPLIT). Jika keduanya kosong atau pengganti adalah pemohon sendiri, kembalikan error.

- Test gagal jika approve dipanggil tanpa pengganti tugas dan tanpa catatan tim.
- Test gagal jika pengganti tugas sama dengan ID pemohon cuti.
- Test berhasil jika approve menyertakan pengganti yang valid, catatan tim, atau keduanya.

```go
func TestApproveRequirements(t *testing.T) {
	// Pengganti dan catatan kosong harus gagal
	if _, err := Decide(pending, budi, DecisionApprove, "", "", "", now); !errors.Is(err, ErrReplacementOrNoteRequired) {
		t.Fatalf("want ErrReplacementOrNoteRequired, got %v", err)
	}
	// Pengganti tidak boleh pemohon sendiri
	if _, err := Decide(pending, budi, DecisionApprove, "", rina.ID, "", now); !errors.Is(err, ErrInvalidReplacement) {
		t.Fatalf("want ErrInvalidReplacement, got %v", err)
	}
	// Berhasil dengan pengganti saja, catatan saja, atau keduanya
	got, err := Decide(pending, budi, DecisionApprove, "", "e-siti", "Catatan tim", now)
	if err != nil || got.Status != StatusApproved || got.ReplacementID != "e-siti" || got.TeamNote != "Catatan tim" {
		t.Fatalf("unexpected approval result: %+v, %v", got, err)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveLeaveRequest

Perbarui unit test usecase persetujuan cuti untuk mendukung pengganti dan catatan tim

Memperbarui pemanggilan service Approve dalam test agar menyertakan payload approval (replacementID dan/atau teamNote) serta memverifikasi log event atau trace yang dihasilkan untuk LV-021 dan LV-022.

- Usecase Approve dapat dipanggil dengan ApproveInput yang memiliki ReplacementID dan TeamNote.
- Data persetujuan tersimpan dengan benar di store leavetest.

```go
func TestApproveStoresReplacementAndTeamNote(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", input)

	appInput := ApproveInput{ReplacementID: "e-siti", TeamNote: "Harap backup tugas Rina"}
	got, err := svc.Approve(context.Background(), "e-budi", req.ID, appInput)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.ReplacementID != "e-siti" || got.TeamNote != "Harap backup tugas Rina" {
		t.Fatalf("unexpected approval data: %+v", got)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui endpoint test handler untuk payload persetujuan cuti baru

Memperbarui pengujian POST /api/v1/leave-requests/:id/approve agar mengirim payload JSON yang memuat pengganti tugas atau catatan tim, serta menguji penolakan jika payload tidak memenuhi syarat salah satu.

- Request POST approve dengan replacementId dan teamNote menghasilkan status 200 OK dan status APPROVED.
- Response mengembalikan data replacementId dan teamNote yang sesuai.

```go
	// Call approve dengan payload pengganti dan catatan
	approvePayload := `{"replacementId":"e-siti","teamNote":"Tolong cover tiket support"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approvePayload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["replacementId"] != "e-siti" || data["teamNote"] != "Tolong cover tiket support" {
		t.Fatalf("unexpected body: %v", body)
	}
```

## S14 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · describe LeaveReviewPanel

Perbarui komponen test LeaveReviewPanel untuk input pengganti dan catatan tim

Menyesuaikan unit test panel review atasan agar memverifikasi form input penunjukan pengganti tugas dan/atau catatan untuk tim sebelum tombol Setujui dapat dikirim, serta memvalidasi bahwa minimal salah satu terisi.

- Tombol Setujui memvalidasi bahwa minimal salah satu dari pengganti atau catatan tim diisi.
- Fungsi api.approveLeaveRequest menerima data replacementId dan/atau teamNote saat dipanggil.

```tsx
  it("requires either a replacement or team note before approving", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    const approveBtn = screen.getByRole("button", { name: "Setujui" });
    await userEvent.click(approveBtn);
    expect(approve).not.toHaveBeenCalled();

    await userEvent.type(screen.getByLabelText("Catatan untuk Tim"), "Koordinasi dengan tim dev");
    await userEvent.click(approveBtn);

    expect(approve).toHaveBeenCalledWith("e-budi", "r1", expect.objectContaining({
      teamNote: "Koordinasi dengan tim dev",
    }));
    expect(onDecided).toHaveBeenCalled();
  });
```

## Risiko

- Apakah aturan inclusive gateway (minimal salah satu antara tunjuk pengganti atau catatan tim wajib diisi saat persetujuan) perlu ditegakkan melalui CHECK constraint di level basis data, atau hanya divalidasi di layer usecase/domain?
- Apakah karyawan pengganti (substitute_id) harus divalidasi keberadaannya di daftar master karyawan aktif dan memiliki peran employee sebelum permohonan disetujui?
- Apakah ada batasan panjang karakter maksimum untuk team_note (catatan untuk tim) seperti halnya alasan cuti?
- Apakah penunjukan pengganti tugas memerlukan persetujuan/konfirmasi dari karyawan yang ditunjuk sebelum cuti resmi disetujui?
- BPMN tidak mendefinisikan apakah pengganti harus menyetujui delegasi tugas tersebut terlebih dahulu atau penunjukan bersifat langsung.
- BPMN tidak mendefinisikan daftar karyawan yang valid untuk ditunjuk sebagai pengganti selain aturan 'bukan pemohon'.
