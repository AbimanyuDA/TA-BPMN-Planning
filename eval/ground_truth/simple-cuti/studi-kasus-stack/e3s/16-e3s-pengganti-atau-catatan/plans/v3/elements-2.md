# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_handover_and_team_note.up.sql

Tambah kolom pengganti tugas dan catatan tim pada leave_requests

Buat migrasi SQL baru untuk menambahkan kolom `handover_id` (foreign key ke `employees.id`) dan `team_note` (tipe `TEXT`) pada tabel `leave_requests`. Tambahkan constraint agar jika status 'APPROVED', setidaknya salah satu dari handover_id atau team_note harus terisi, serta handover_id tidak boleh sama dengan employee_id.

- Migrasi 000003_handover_and_team_note.up.sql dapat dijalankan tanpa error pada postgres
- Constraint check_handover_not_requester mencegah handover_id sama dengan employee_id
- Constraint check_approval_details memastikan status APPROVED memiliki handover_id terisi atau team_note tidak kosong

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_handover_not_requester CHECK (handover_id IS NULL OR handover_id <> employee_id),
    ADD CONSTRAINT check_approval_details CHECK (
        status <> 'APPROVED' OR (handover_id IS NOT NULL OR team_note <> '')
    );
```

## S2 [db] CREATE backend/migrations/000003_handover_and_team_note.down.sql

Buat migrasi down untuk kolom pengganti tugas dan catatan tim

Buat berkas migrasi down untuk mencabut constraint dan menghapus kolom `handover_id` serta `team_note` dari `leave_requests`.

- Migrasi down berhasil dieksekusi dan mengembalikan skema tabel leave_requests ke kondisi sebelumnya

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_approval_details,
    DROP CONSTRAINT IF EXISTS check_handover_not_requester,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS handover_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui pemetaan query persistensi untuk handover_id dan team_note

Perbarui metode yang memuat atau menyimpan pembaruan permintaan cuti pada `Store` agar mengikutsertakan kolom `handover_id` dan `team_note` ketika cuti disetujui.

- Query penyimpanan memperbarui kolom handover_id dan team_note di PostgreSQL
- Tidak terjadi error saat menyimpan pengajuan dengan handover_id atau team_note yang valid

```go
// In update/approval query execution:
_, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $1, reviewer_id = $2, review_note = $3, handover_id = $4, team_note = $5, decided_at = $6
WHERE id = $7::uuid`,
	req.Status, req.ReviewerID, req.ReviewNote, req.HandoverID, req.TeamNote, req.DecidedAt, req.ID,
)
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · Approve

Perbarui validasi dan state domain saat persetujuan cuti

Tambahkan trace id LV-021 dan LV-022 serta field catatan tim dan pengganti pada domain LeaveRequest. Buat method atau validasi persetujuan yang memastikan setidaknya salah satu dari pengganti (bukan pemohon) atau catatan tim terisi sesuai percabangan inklusif GW-LV-PILIH-SPLIT.

- Menyetujui tanpa pengganti dan tanpa catatan tim mengembalikan error ErrApprovalDetailsRequired.
- Menunjuk pemohon sebagai pengganti mengembalikan error ErrSubstituteSelf.
- Menyediakan pengganti saja, catatan saja, atau keduanya berhasil mengubah status menjadi StatusApproved.

```go
var (
	ErrApprovalDetailsRequired = errors.New("approval requires substitute, team note, or both")
	ErrSubstituteSelf         = errors.New("substitute cannot be the requester")
)

const (
	TraceAssignSubstitute = "LV-021"
	TraceTeamNote         = "LV-022"
)

func (r LeaveRequest) Approve(manager Employee, substituteID, teamNote string) (LeaveRequest, error) {
	if manager.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	substituteID = strings.TrimSpace(substituteID)
	teamNote = strings.TrimSpace(teamNote)
	if substituteID == "" && teamNote == "" {
		return LeaveRequest{}, ErrApprovalDetailsRequired
	}
	if substituteID != "" && substituteID == r.EmployeeID {
		return LeaveRequest{}, ErrSubstituteSelf
	}
	r.Status = StatusApproved
	r.SubstituteID = substituteID
	r.TeamNote = teamNote
	return r, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Approve

Perbarui use case Service.Approve untuk menerima pengganti dan catatan tim

Perbarui input struct persetujuan cuti dan implementasi service review/approve agar memvalidasi pengganti dan catatan tim, serta menyimpan riwayat trace yang sesuai ke store.

- Service memanggil verifikasi domain Approve dan meneruskan data pengganti serta catatan tim ke penyimpanan.
- Actor yang bukan manager atau input yang tidak valid menghasilkan error yang sesuai.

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

Perbarui HTTP handler approve untuk mengurai payload persetujuan baru

Ubah method approve pada HTTP handler agar membaca body request (SubstituteID dan TeamNote) menggunakan decode(), memetakan error domain baru ke kode respon HTTP, dan meneruskannya ke usecase.

- POST /api/v1/leave-requests/{id}/approve menerima JSON dengan substitute_id dan team_note.
- Gagal decode JSON mengembalikan HTTP 400 Bad Request.
- Error validasi domain (misal pengganti adalah pemohon) dipetakan ke respon HTTP yang sesuai (400 / 422).

```go
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in application.ApproveInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.Approve(r.Context(), actor(r), id, in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · approveLeaveRequest

Perbarui fungsi API client frontend untuk pengiriman persetujuan cuti

Perbarui signature fungsi approveLeaveRequest untuk menerima parameter opsional substituteId dan teamNote dan mengirimkannya dalam body permintaan POST.

- Fungsi approveLeaveRequest mengirim payload JSON substitute_id dan team_note pada endpoint /api/v1/leave-requests/{id}/approve.
- Mengembalikan data cuti yang telah diperbarui ketika permintaan berhasil.

```ts
export interface ApproveLeaveRequestPayload {
  substituteId?: string;
  teamNote?: string;
}

export async function approveLeaveRequest(id: string, payload: ApproveLeaveRequestPayload): Promise<LeaveRequest> {
  return request<LeaveRequest>(`/api/v1/leave-requests/${id}/approve`, {
    method: 'POST',
    body: JSON.stringify({
      substitute_id: payload.substituteId,
      team_note: payload.teamNote,
    }),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambah input penunjukan pengganti dan catatan tim saat menyetujui cuti

Perbarui komponen ReviewItem untuk menerima daftar karyawan (employees) agar atasan dapat memilih pengganti tugas (LV-021) dan menambahkan input catatan tim (LV-022). Validasi aturan GW-LV-PILIH-SPLIT saat tombol persetujuan diklik: atasan harus mengisi minimal salah satu antara pengganti tugas atau catatan tim, serta pengganti tugas tidak boleh pemohon cuti itu sendiri.

- Form review menampilkan pilihan pengganti (dropdown karyawan) dan input textarea catatan tim saat status permintaan SUBMITTED.
- Dropdown karyawan tidak mengizinkan atau memvalidasi agar pemohon cuti tidak dapat dipilih sebagai pengganti.
- Saat tombol setujui ditekan tanpa memilih pengganti dan tanpa catatan tim, muncul pesan kesalahan bahwa minimal salah satu harus diisi.
- Saat setidaknya salah satu terisi dan disetujui, fungsi persetujuan terpanggil dan berhasil memperbarui status.

```tsx
const [substituteId, setSubstituteId] = useState("");
const [teamNote, setTeamNote] = useState("");

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (decision === "approve") {
    if (!substituteId && teamNote.trim() === "") {
      setError("Pilih pengganti tugas, tulis catatan tim, atau keduanya.");
      return;
    }
    if (substituteId === request.employeeId) {
      setError("Pengganti tidak boleh pemohon cuti.");
      return;
    }
  }
  setBusy(true);
  try {
    const decided =
      decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, { substituteId: substituteId || undefined, teamNote: teamNote.trim() || undefined })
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

Teruskan daftar karyawan ke LeaveReviewPanel

Oper properti `employees` dari state `LeaveWorkspace` ke komponen `LeaveReviewPanel` agar daftar karyawan tersedia untuk penunjukan pengganti tugas (LV-021).

- Komponen LeaveReviewPanel menerima prop `employees` berisi daftar karyawan.
- Dropdown pada review item memuat opsi karyawan dari prop tersebut.

```tsx
<LeaveReviewPanel
  actorId={actorId}
  employees={employees}
  requests={requests}
  onDecided={reload}
/>
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan tata letak form approval untuk pengganti dan catatan tim

Tambahkan class CSS `.leave-review__approval-fields` dan kontrol elemen select/textarea pendukung di dalam kartu item review agar tampilan input penunjukan pengganti dan catatan tim terstruktur rapi dan konsisten dengan komponen form lainnya.

- Elemen form input pengganti tugas dan catatan tim memiliki padding, border pembatas, serta jarak vertikal yang rapi di layar desktop maupun mobile.
- Ukuran dan font label konsisten dengan elemen form pada leave.css lainnya.

```css
.leave-review__approval-fields {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed var(--color-line);
}

.leave-review__approval-fields label {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
  font-weight: 500;
}
```

## S11 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestApproveConditions

Perbarui unit test domain untuk aturan persetujuan dengan pengganti dan catatan tim

Tambahkan skenario pengujian pada fungsi persetujuan (Decide/Approve) di leave_request_test.go yang memverifikasi bahwa atasan harus menunjuk pengganti (bukan pemohon), memberikan catatan untuk tim, atau keduanya, serta menolak jika keduanya kosong atau jika pemohon ditunjuk sebagai pengganti.

- Test gagal jika persetujuan tanpa pengganti dan tanpa catatan tim diizinkan.
- Test gagal jika pengganti yang ditunjuk adalah pemohon cuti itu sendiri.
- Test berhasil jika pengganti karyawan lain dipilih, catatan tim diisi, atau keduanya diisi.

```go
func TestApproveWithDelegateAndNote(t *testing.T) {
	// Rejects if neither delegate nor team note provided
	if _, err := Approve(pending, budi, "", "", now); !errors.Is(err, ErrApprovalOptionRequired) {
		t.Fatalf("want ErrApprovalOptionRequired, got %v", err)
	}
	// Rejects if replacement employee is the requester
	if _, err := Approve(pending, budi, pending.EmployeeID, "", now); !errors.Is(err, ErrDelegateCannotBeRequester) {
		t.Fatalf("want ErrDelegateCannotBeRequester, got %v", err)
	}
	// Accepts if delegate provided
	got, err := Approve(pending, budi, "e-siti", "", now)
	if err != nil || got.ReplacementEmployeeID != "e-siti" {
		t.Fatalf("unexpected result: %+v, %v", got, err)
	}
}
```

## S12 [test] MODIFY backend/internal/leave/application/service_test.go · TestApproveService

Uji service pengesahan cuti dan pencatatan trace aktivitas baru

Perbarui atau tambahkan pengujian di service_test.go untuk pemanggilan Approve yang menyertakan data pengganti dan catatan tim, serta memeriksa log event audit/trace yang dihasilkan untuk LV-021 dan/atau LV-022.

- Panggilan service Approve menyimpan data pengganti tugas dan catatan tim pada entitas cuti.
- Log store mencatat entri untuk tugas LV-021 dan LV-022 sesuai input yang diberikan.

```go
func TestApproveStoresTraces(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// asumsi id dibuat via Submit
	err := svc.Approve(context.Background(), "e-budi", reqID, ApproveInput{
		ReplacementEmployeeID: "e-siti",
		TeamNote:              "Mohon backup tugas rina",
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	// verifikasi trace tercatat
}
```

## S13 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui integrasi HTTP handler test untuk endpoint persetujuan cuti

Perbarui TestSubmitThenApprove di handler_test.go untuk mengirim payload persetujuan baru yang berisi replacementEmployeeId dan/atau teamNote, serta memastikan respons HTTP 200 OK dan validasi payload yang tidak lengkap menghasilkan respons HTTP 400 Bad Request.

- Endpoint approve mengembalikan HTTP 200 saat menerima pengganti atau catatan tim yang valid.
- Endpoint approve mengembalikan HTTP 400 saat payload approval kosong atau tidak valid.

```go
code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"replacementEmployeeId":"e-siti","teamNote":"Handled by Siti"}`)
if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
	t.Fatalf("approve: %d %v", code, body)
}

code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
if code != http.StatusBadRequest {
	t.Fatalf("expected 400 on empty approve payload, got %d", code)
}
```

## S14 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui unit test LeaveReviewPanel untuk pemilihan pengganti dan catatan tim

Perbarui pengujian LeaveReviewPanel agar mencakup interaksi formulir persetujuan baru: input penunjukan pengganti tugas (LV-021) dan input catatan untuk tim (LV-022), serta validasi tombol Setujui dinonaktifkan jika keduanya belum diisi.

- Test memastikan bahwa aksi persetujuan dicegah jika pengganti dan catatan tim tidak diisi.
- Test memverifikasi pemanggilan approveLeaveRequest dengan argumen replacementEmployeeId dan/atau teamNote yang sesuai saat pengguna mengisi form.

```tsx
it("requires a replacement or a team note before approving", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  const approveBtn = screen.getByRole("button", { name: "Setujui" });
  await userEvent.click(approveBtn);
  expect(approve).not.toHaveBeenCalled();

  await userEvent.type(screen.getByLabelText("Catatan untuk Tim"), "Tolong backup operasional");
  await userEvent.click(approveBtn);

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", {
    teamNote: "Tolong backup operasional",
    replacementEmployeeId: undefined,
  });
  expect(onDecided).toHaveBeenCalled();
});
```

## Risiko

- Apakah ada batasan panjang karakter tertentu untuk team_note (misalnya sama seperti reason 1-500 karakter)?
- Apakah role pengganti tugas (handover_id) harus selalu 'employee' atau seorang 'manager' juga boleh ditunjuk sebagai pengganti tugas?
- Apakah ada batas panjang karakter maksimal untuk teks catatan tim (LV-022)? BPMN belum mendefinisikan batas tersebut sehingga saat ini tidak ada batas panjang khusus yang diterapkan.
- Apakah karyawan yang ditunjuk sebagai pengganti tugas (LV-021) harus dipastikan sedang tidak mengajukan cuti pada rentang tanggal yang sama? BPMN hanya mensyaratkan pengganti adalah karyawan lain dan bukan pemohon.
- Apakah catatan untuk tim (LV-022) dan identitas pengganti (LV-021) perlu ditampilkan juga di tabel riwayat permintaan cuti (LeaveList) dan dapat dilihat oleh pemohon atau anggota tim lain?
- Apakah daftar karyawan yang valid untuk ditunjuk sebagai pengganti pada tugas LV-021 memiliki batasan departemen/divisi tertentu di dalam proses bisnis, ataukah seluruh karyawan aktif selain pemohon dapat dipilih?
