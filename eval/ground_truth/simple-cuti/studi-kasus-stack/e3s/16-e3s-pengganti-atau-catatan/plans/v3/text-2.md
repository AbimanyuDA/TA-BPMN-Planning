# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_substitute_and_team_note.up.sql

Buat migrasi skema untuk menambahkan substitute_id dan team_note

Menambahkan kolom substitute_id yang mereferensikan tabel employees dan kolom team_note (TEXT default '') pada tabel leave_requests, serta menambahkan CHECK constraint untuk memastikan pengganti bukan pemohon sendiri dan jika disetujui, minimal salah satu dari substitute_id atau team_note terisi.

- Kolom substitute_id dan team_note berhasil ditambahkan ke tabel leave_requests
- Data dengan status APPROVED gagal disimpan jika substitute_id bernilai NULL dan team_note kosong
- Data gagal disimpan jika substitute_id sama dengan employee_id

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests
    ADD CONSTRAINT chk_substitute_not_employee
        CHECK (substitute_id IS NULL OR substitute_id <> employee_id),
    ADD CONSTRAINT chk_approved_substitute_or_team_note
        CHECK (status <> 'APPROVED' OR (substitute_id IS NOT NULL OR team_note <> ''));
```

## S2 [db] CREATE backend/migrations/000003_add_substitute_and_team_note.down.sql

Buat migrasi rollback untuk substitute_id dan team_note

Menghapus kolom substitute_id dan team_note beserta constraint yang terkait dari tabel leave_requests.

- Menjalankan migrasi down berhasil menghapus constraint dan kolom substitute_id serta team_note tanpa error

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_approved_substitute_or_team_note,
    DROP CONSTRAINT IF EXISTS chk_substitute_not_employee,
    DROP COLUMN IF EXISTS team_note,
    DROP COLUMN IF EXISTS substitute_id;
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui pemetaan query database dengan kolom substitute_id dan team_note

Sesuaikan query UPDATE (saat review/approval) dan SELECT pada store PostgreSQL agar membaca dan menulis nilai substitute_id dan team_note ke domain LeaveRequest.

- Field SubstituteID dan TeamNote tersimpan dengan benar di basis data saat permohonan disetujui
- Field SubstituteID dan TeamNote terisi dengan benar saat entitas LeaveRequest dimuat dari basis data

```go
// In queries reading leave_requests:
// SELECT id, employee_id, start_date, end_date, days, reason, status, reviewer_id, review_note, substitute_id, team_note, created_at, decided_at
// In queries updating approval:
// UPDATE leave_requests SET status = $1, reviewer_id = $2, review_note = $3, substitute_id = $4, team_note = $5, decided_at = $6 WHERE id = $7
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui struktur LeaveRequest dan tambahkan validasi persetujuan dengan pengganti dan catatan tim

Tambahkan field HandoverEmployeeID dan TeamNote pada struct LeaveRequest. Buat fungsi atau modifikasi validasi ApproveRequest untuk memastikan bahwa saat menyetujui (LV-002 -> GW-LV-PILIH-SPLIT), manajer menunjuk pengganti tugas (LV-021), menulis catatan untuk tim (LV-022), atau keduanya (paling tidak salah satu harus diisi sesuai NOTE-GW-LV-PILIH-SPLIT). Jika pengganti diisi, pastikan bukan pemohon (NOTE-LV-021).

- Persetujuan ditolak jika handoverID dan teamNote keduanya kosong
- Persetujuan ditolak jika handoverID sama dengan EmployeeID pemohon
- Persetujuan diterima jika salah satu atau keduanya diisi dengan benar

```go
var (
	ErrApprovalDetailsRequired = errors.New("setidaknya tentukan pengganti atau catatan tim")
	ErrInvalidHandover         = errors.New("pengganti tidak boleh pemohon sendiri")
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
	HandoverEmployeeID string
	TeamNote           string
	ManagerNote        string
	CreatedAt          time.Time
}

func ValidateApproval(req LeaveRequest, handoverID, teamNote string) error {
	handoverID = strings.TrimSpace(handoverID)
	teamNote = strings.TrimSpace(teamNote)
	if handoverID == "" && teamNote == "" {
		return ErrApprovalDetailsRequired
	}
	if handoverID != "" && handoverID == req.EmployeeID {
		return ErrInvalidHandover
	}
	return nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · ApproveInput

Perbarui ApproveInput dan metode persetujuan di application service

Tambahkan field HandoverEmployeeID dan TeamNote pada ApproveInput (atau ReviewInput). Di dalam metode Approve / Review, panggil validasi domain untuk memastikan pemenuhan syarat inclusive gateway LV-021 dan LV-022 sebelum menyimpan persetujuan ke store.

- Service.Approve mengembalikan error validasi jika tidak ada pengganti dan tidak ada catatan tim yang diberikan
- Service.Approve berhasil menyimpan HandoverEmployeeID dan TeamNote saat validasi lolos

```go
type ApproveInput struct {
	Note               string `json:"note"`
	HandoverEmployeeID string `json:"handover_employee_id"`
	TeamNote           string `json:"team_note"`
}

func (s Service) Approve(ctx context.Context, actorID, requestID string, in ApproveInput) (domain.LeaveRequest, error) {
	req, err := s.Store.FindByID(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := domain.ValidateApproval(req, in.HandoverEmployeeID, in.TeamNote); err != nil {
		return domain.LeaveRequest{}, err
	}
	// update request fields and save with domain.TraceApprove
	req.Status = domain.StatusApproved
	req.ManagerNote = in.Note
	req.HandoverEmployeeID = in.HandoverEmployeeID
	req.TeamNote = in.TeamNote
	return s.Store.Update(ctx, req, domain.TraceApprove)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.approve

Modifikasi handler persetujuan untuk menerima input pengganti dan catatan tim serta penanganan error terkait

Perbarui handler fungsi approve untuk membaca payload JSON ApproveInput (berisi handover_employee_id dan team_note), meneruskannya ke Service.Approve, serta memetakan domain.ErrApprovalDetailsRequired dan domain.ErrInvalidHandover ke HTTP 400 Bad Request pada daftar failures.

- Request POST ke /api/v1/leave-requests/{id}/approve dengan JSON berisi handover_employee_id dan/atau team_note berhasil diproses
- Request tanpa handover_employee_id maupun team_note merespons dengan HTTP 400 dan pesan kesalahan yang sesuai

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

Perbarui fungsi API client approveLeaveRequest pada frontend

Perbarui fungsi client frontend untuk persetujuan cuti agar menerima parameter baru handover_employee_id dan team_note di samping catatan persetujuan yang sudah ada.

- approveLeaveRequest mengirimkan body JSON berisi handover_employee_id dan team_note ke backend

```ts
export interface ApproveLeaveInput {
  note?: string;
  handover_employee_id?: string;
  team_note?: string;
}

export async function approveLeaveRequest(id: string, input: ApproveLeaveInput): Promise<LeaveRequest> {
  return fetchApi<LeaveRequest>(`/leave-requests/${id}/approve`, {
    method: 'POST',
    body: JSON.stringify(input),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · LeaveReviewPanel

Mendukung pemilihan pengganti dan catatan tim pada panel persetujuan cuti

Perbarui `LeaveReviewPanel` dan `ReviewItem` agar menerima daftar karyawan (`employees`). Tambahkan input dropdown pemilihan karyawan pengganti tugas (`LV-021`, catatan: bukan pemohon sendiri) serta input catatan untuk tim (`LV-022`). Terapkan validasi gateway inklusif `GW-LV-PILIH-SPLIT`: saat menyetujui, atasan wajib menunjuk pengganti, mengisi catatan tim, atau keduanya (minimal salah satu).

- Dropdown pengganti tugas hanya menampilkan karyawan selain pemohon cuti.
- Persetujuan ditolak oleh validasi UI jika baik pengganti maupun catatan tim sama-sama tidak diisi.
- Persetujuan berhasil diproses jika pengganti diisi saja, catatan tim diisi saja, atau keduanya diisi.

```tsx
export function LeaveReviewPanel({ actorId, requests, employees, onDecided }: LeaveReviewPanelProps) {
  // ...
  const [substituteId, setSubstituteId] = useState("");
  const [teamNote, setTeamNote] = useState("");

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "approve" && !substituteId && teamNote.trim() === "") {
      setError("Saat menyetujui, tunjuk pengganti atau tulis catatan untuk tim (minimal salah satu).");
      return;
    }
    setBusy(true);
    try {
      const decided = decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, { substituteId: substituteId || undefined, teamNote: teamNote.trim() || undefined })
        : await rejectLeaveRequest(actorId, request.id, note);
      onDecided(decided);
    } catch (e) { /* handle error */ } finally { setBusy(false); }
  }
}
```

## S9 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Meneruskan data karyawan ke LeaveReviewPanel

Kirimkan daftar `employees` yang telah dimuat di `LeaveWorkspace` sebagai prop ke komponen `LeaveReviewPanel` sehingga dapat digunakan untuk memilih karyawan pengganti.

- Komponen `LeaveReviewPanel` menerima prop `employees` dengan benar dari state `LeaveWorkspace`.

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

Menampilkan pengganti tugas dan catatan tim pada daftar cuti

Perbarui tabel `LeaveList` untuk menampilkan informasi pengganti tugas (`substituteName`) dan catatan tim (`teamNote`) pada baris permintaan cuti yang telah disetujui.


```tsx
                  <tr>
                    {showEmployee && <th scope=
```

## S11 [style] MODIFY frontend/features/leave/leave.css

Menambahkan styling untuk form pemilihan pengganti dan catatan tim di panel review

Tambahkan selector styling untuk input seleksi pengganti dan catatan tim pada `.leave-review__item` agar seragam dengan input form pengajuan cuti.

- Input dropdown pengganti dan textarea catatan tim di dalam panel review tersusun rapi dengan jarak yang proporsional.

```css
.leave-review__fields {
  display: grid;
  gap: 10px;
  margin-top: 4px;
}

.leave-review__field label {
  display: block;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
  margin-bottom: 4px;
}
```

## S12 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestApproveConditions

Perbarui unit test domain untuk persetujuan dengan pengganti dan/atau catatan tim

Tambahkan skenario pengujian pada domain untuk validasi persetujuan cuti: atasan harus menunjuk pengganti tugas (bukan pemohon), memberikan catatan untuk tim, atau keduanya (minimal salah satu terpenuhi). Pastikan error dikembalikan jika keduanya kosong atau jika pemohon ditunjuk sebagai pengganti tugasnya sendiri.

- Test domain memverifikasi bahwa persetujuan tanpa pengganti dan tanpa catatan tim ditolak dengan error yang sesuai
- Test domain memverifikasi bahwa penunjukan pengganti yang identik dengan ID pemohon ditolak
- Test domain memverifikasi persetujuan berhasil jika menyertakan pengganti, catatan tim, atau keduanya

```go
func TestApproveRequirements(t *testing.T) {
	// Gagal jika tidak ada pengganti maupun catatan tim
	if _, err := Decide(pending, budi, DecisionApprove, "", "", "", now); !errors.Is(err, ErrApprovalRequirementRequired) {
		t.Fatalf("want ErrApprovalRequirementRequired, got %v", err)
	}
	// Gagal jika pengganti adalah pemohon sendiri
	if _, err := Decide(pending, budi, DecisionApprove, "", pending.EmployeeID, "", now); !errors.Is(err, ErrSubstituteCannotBeApplicant) {
		t.Fatalf("want ErrSubstituteCannotBeApplicant, got %v", err)
	}
	// Sukses jika ada pengganti saja
	got, err := Decide(pending, budi, DecisionApprove, "", "e-siti", "", now)
	if err != nil || got.SubstituteID != "e-siti" {
		t.Fatalf("unexpected approve substitute: %+v, %v", got, err)
	}
}
```

## S13 [test] MODIFY backend/internal/leave/application/service_test.go · TestReviewRecordsTheBranchTask

Perbarui application service test untuk mencatat trace LV-021 dan LV-022

Perbarui pengujian TestReviewRecordsTheBranchTask dan alur review di service_test.go untuk mendukung argumen persetujuan baru (substituteID dan teamNote) serta memastikan jejak audit / log event LV-021 dicatat saat ada pengganti dan LV-022 dicatat saat ada catatan tim sebelum LV-003.

- Service test berhasil memanggil Review dengan data pengganti dan catatan tim untuk keputusan setujui
- Store event mencatat trace LV-021 jika substitute_id diisi
- Store event mencatat trace LV-022 jika team_note diisi
- Persetujuan tetap mencatat status APPROVED dan trace LV-003

```go
func TestReviewApproveWithSubstituteAndTeamNote(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "Catatan atasan", "e-siti", "Tolong backup tugas rina")
	if err != nil {
		t.Fatalf("unexpected review error: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("want status APPROVED, got %v", got.Status)
	}
	// Verifikasi jejak trace LV-021, LV-022, dan LV-003 tercatat di store
	traces := make([]string, 0)
	for _, entry := range store.Log[1:] {
		traces = append(traces, entry.Trace)
	}
	wantTraces := []string{"LV-021", "LV-022", "LV-003"}
	// pastikan traces berisi task LV-021 dan LV-022
}
```

## S14 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Sesuaikan HTTP handler test pada endpoint approve untuk payload baru

Perbarui pemanggilan endpoint POST /api/v1/leave-requests/{id}/approve di handler_test.go agar mengirim payload yang valid (misalnya substitute_id atau team_note) agar sesuai dengan aturan inklusif baru, dan tambahkan pengujian kasus payload kosong yang mengembalikan status 400 Bad Request.

- Request POST ke endpoint /approve tanpa substitute_id dan team_note menghasilkan kode status 400
- Request POST ke endpoint /approve dengan payload valid menghasilkan kode status 200 dan data berstatus APPROVED

```go
	// Gagal jika payload kosong
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusBadRequest {
		t.Fatalf("want 400 for empty approve payload, got %d", code)
	}

	// Berhasil jika mengisi substitute_id dan/atau team_note
	bodyJSON := `{"substitute_id":"e-siti","team_note":"Catatan tim koordinasi"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", bodyJSON)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
```

## Risiko

- Perlu dipastikan apakah catatan untuk tim (team_note) juga diizinkan untuk diisi saat atasan menolak cuti, atau hanya eksklusif untuk persetujuan (APPROVED).
- Apakah karyawan yang ditunjuk sebagai pengganti tugas (LV-021) harus diverifikasi status aktifnya atau ketersediaannya (tidak sedang cuti pada rentang tanggal yang sama)? BPMN hanya menyatakan bahwa pengganti adalah karyawan lain dan bukan pemohon.
- Apakah catatan tim (team note) dapat dilihat oleh seluruh karyawan atau hanya oleh karyawan satu tim/pemohon dan pengganti?
- Apakah pengganti tugas (substitute_id) harus divalidasi keberadaannya di database/sistem karyawan aktif saat persetujuan cuti diproses?
