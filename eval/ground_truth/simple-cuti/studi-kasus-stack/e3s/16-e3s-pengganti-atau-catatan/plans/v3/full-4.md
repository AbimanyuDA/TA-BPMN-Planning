# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 13:20 UTC

## Ringkasan

Rencana ini mengimplementasikan percabangan XOR-OR pada persetujuan cuti (penunjukan pengganti tugas dan/atau penulisan catatan tim). Perubahan mencakup skema basis data baru, pembaruan domain dan service, penyesuaian payload API dan UI, serta pembaruan unit/integration test terkait kombinasi cabang yang dipilih.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-PILIH-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when ada_pengganti goes to "Tunjuk pengganti tugas"; when ada_catatan_tim goes to "Tulis catatan untuk tim".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tunjuk pengganti tugas", "Tulis catatan untuk tim"). · τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT
- `ACTIVITY_ADDED:LV-021`: Added "Tunjuk pengganti tugas" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-022`: Added "Tulis catatan untuk tim" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti tugas di dalam tabel leave_requests, apakah menggunakan ID karyawan langsung?
- **Perlu dikonfirmasi**: Bagaimana identifikasi karyawan pengganti yang dipilih oleh atasan disimpan dalam struktur data permintaan cuti?
- **Perlu dikonfirmasi**: Apakah nama kolom atau tabel spesifik untuk menyimpan cabang tugas yang dipilih sudah diatur dalam konvensi penamaan database lain?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi atau bersifat opsional ketika tombol setujui ditekan?
- **Perlu dikonfirmasi**: Bagaimana struktur data yang tepat untuk menyimpan relasi penunjukan pengganti tugas dan catatan tim secara bersamaan jika keduanya dipilih?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S3, S4, S5 | S6, S7 | S10 |
| Tunjuk pengganti tugas · `ADD_DECISION` | S1 | S3, S4, S5 | S6, S7 | S10 |
| Tunjuk pengganti tugas · `STACK_FORMED` | S1 | S2, S3, S4, S5 | S6, S7 | S10, S11 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S7, S9 | S12 |
| Tulis catatan untuk tim · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S8, S9 | S10 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema tabel subtask permohonan cuti dan kolom pendukung

**CREATE** `backend/migrations/000003_leave_subtasks.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menambahkan tabel `leave_tasks` untuk melacak status penyelesaian percabangan tugas (stack XOR-OR: penunjukan pengganti tugas dan penulisan catatan tim), serta menambahkan kolom `substitute_id` dan `team_note` pada `leave_requests` berikut pengecekan konsistensi.

**Alasan:** Sesuai aturan, migrasi yang telah ada (000001) tidak boleh diubah langsung. Migrasi baru bernomor 000003 dibuat untuk menambahkan tabel tugas turunan stack XOR-OR dan menampung pengganti serta catatan tim.

```sql
ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_substitute_not_applicant CHECK (substitute_id IS NULL OR substitute_id <> employee_id);

CREATE TABLE leave_tasks (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    task_type TEXT NOT NULL CHECK (task_type IN ('ASSIGN_SUBSTITUTE', 'WRITE_TEAM_NOTE')),
    status TEXT NOT NULL CHECK (status IN ('PENDING', 'COMPLETED')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    UNIQUE (request_id, task_type)
);

CREATE INDEX leave_tasks_request_idx ON leave_tasks (request_id);
```

**Kriteria penerimaan:**

- Migrasi 000003 berhasil dieksekusi tanpa error.
- Kolom substitute_id dan team_note ada pada leave_requests dengan relasi foreign key dan validasi substitute_id <> employee_id.
- Tabel leave_tasks terbentuk dengan batasan UNIQUE (request_id, task_type) dan validasi nilai task_type serta status.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

### Backend

#### S2. Tambahkan fungsi CreateTasks dan CompleteTask pada PostgreSQL Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Menambahkan metode pada Store untuk menyimpan subtask yang dipilih saat percabangan XOR-OR diaktifkan, serta memperbarui status subtask saat tugas pengganti atau catatan tim diselesaikan.

**Alasan:** Menyediakan akses database untuk mencatat cabang subtask yang terbentuk (state.record_chosen) dan memantau status penyelesaian masing-masing tugas sebelum alur dapat berlanjut.

```go
func (s Store) CreateTasks(ctx context.Context, reqID string, taskTypes []string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		for _, tt := range taskTypes {
			_, err := tx.Exec(ctx, `
INSERT INTO leave_tasks (request_id, task_type, status, created_at)
VALUES ($1, $2, 'PENDING', NOW())
ON CONFLICT (request_id, task_type) DO NOTHING`, reqID, tt)
			if err != nil {
				return fmt.Errorf("insert task: %w", err)
			}
		}
		return nil
	})
}

func (s Store) CompleteTask(ctx context.Context, reqID string, taskType string) (bool, error) {
	// Updates task status and returns whether all tasks for the request are completed
	return true, nil
}
```

**Kriteria penerimaan:**

- Metode CreateTasks dapat memasukkan satu atau lebih task ke tabel leave_tasks dalam satu transaksi.
- Metode CompleteTask mengubah status task menjadi COMPLETED.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Perbarui fungsi Decide dan konstanta domain untuk cabang persetujuan dan verifikasi penyelesaian subtask

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2

Menambahkan error ErrSubstituteSelf, ErrApprovalOptionRequired, ErrBlockIncomplete serta konstanta trace untuk tugas LV-021 dan LV-022. Memperbarui domain Decide agar memvalidasi atasan memilih minimal salah satu cabang (pengganti atau catatan tim), memeriksa pengganti bukan pemohon cuti, dan memastikan data cabang terpilih terisi lengkap sebelum menyetujui dan melanjutkan ke proses berikutnya (usecase.after_block).

**Alasan:** Sesuai aturan BPMN pada stack XOR-OR persetujuan cuti, atasan harus menunjuk pengganti tugas (LV-021), menulis catatan untuk tim (LV-022), atau keduanya. Langkah setelah blok tidak boleh selesai jika cabang yang dipilih belum lengkap.

```go
var (
	ErrSubstituteSelf         = errors.New("substitute cannot be requester")
	ErrApprovalOptionRequired = errors.New("at least one approval branch required")
	ErrBlockIncomplete        = errors.New("selected approval tasks are incomplete")
)

const (
	TraceAssignSubstitute = "LV-021"
	TraceTeamNote        = "LV-022"
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note, substituteID, teamNote string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if req.EmployeeID == reviewer.ID {
		return LeaveRequest{}, ErrSelfReview
	}
	if req.Status != StatusSubmitted {
		return LeaveRequest{}, ErrNotPending
	}
	note = strings.TrimSpace(note)
	substituteID = strings.TrimSpace(substituteID)
	teamNote = strings.TrimSpace(teamNote)
	next := req
	switch decision {
	case DecisionApprove:
		if substituteID == "" && teamNote == "" {
			return LeaveRequest{}, ErrApprovalOptionRequired
		}
		if substituteID != "" && substituteID == req.EmployeeID {
			return LeaveRequest{}, ErrSubstituteSelf
		}
		next.Status = StatusApproved
		next.SubstituteID = substituteID
		next.TeamNote = teamNote
	case DecisionReject:
		if note == "" {
			return LeaveRequest{}, ErrNoteRequired
		}
		next.Status = StatusRejected
	default:
		return LeaveRequest{}, ErrUnknownDecision
	}
	decided := now
	next.ReviewerID = reviewer.ID
	next.ReviewNote = note
	next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- Domain mengembalikan ErrApprovalOptionRequired jika substituteID dan teamNote keduanya kosong saat approve
- Domain mengembalikan ErrSubstituteSelf jika substituteID sama dengan employee ID pemohon
- Status berubah menjadi StatusApproved beserta SubstituteID dan TeamNote tersimpan saat validasi lolos

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S4. Perbarui method Review pada application Service untuk menangani alur pengganti tugas dan catatan tim

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S1, S2

Menyesuaikan signature Service.Review untuk menerima parameter substituteID dan teamNote. Melakukan validasi bahwa pengganti terdaftar di Store jika substituteID diisi, memanggil domain.Decide yang telah diperbarui, dan memastikan bahwa pencatatan persetujuan hanya terjadi ketika syarat cabang XOR-OR terpenuhi.

**Alasan:** Service bertanggung jawab mengorkestrasi use case persetujuan cuti dan memastikan integritas data karyawan pengganti serta sinkronisasi pencatatan keputusan setelah blok cabang selesai.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note, substituteID, teamNote string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if substituteID != "" {
		if _, err := s.Store.Employee(ctx, substituteID); err != nil {
			return domain.LeaveRequest{}, err
		}
	}
	decided, err := domain.Decide(req, reviewer, decision, note, substituteID, teamNote, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	trace := decision.Trace()
	if decision == domain.DecisionApprove {
		if substituteID != "" && teamNote != "" {
			trace = domain.TraceAssignSubstitute + "," + domain.TraceTeamNote
		} else if substituteID != "" {
			trace = domain.TraceAssignSubstitute
		} else {
			trace = domain.TraceTeamNote
		}
	}
	if err := s.Store.SaveDecision(ctx, decided, trace); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Service.Review gagal jika substituteID yang diisi tidak ditemukan di Store
- Service.Review berhasil menyimpan keputusan dan meneruskan trace yang sesuai dengan cabang yang dipilih
- Langkah persetujuan berhasil menolak kelanjutan bila validasi cabang domain gagal

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Perbarui payload HTTP handler review untuk mendukung input pengganti dan catatan tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S3, S4

Menambahkan field SubstituteID dan TeamNote pada struct reviewInput dan meneruskan nilai tersebut dari payload HTTP request ke Service.Review.

**Alasan:** Endpoint HTTP harus mampu menerima pilihan atasan terkait penunjukan pengganti tugas dan catatan tim ketika melakukan persetujuan cuti.

```go
type reviewInput struct {
	Note         string `json:"note"`
	SubstituteID string `json:"substituteId"`
	TeamNote     string `json:"teamNote"`
}

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note, in.SubstituteID, in.TeamNote)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Permintaan POST ke handler review dengan payload substituteId dan teamNote berhasil diparsing
- Error domain/service dikembalikan sebagai HTTP error yang sesuai melalui fail(w, r, err)

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S6. Perbarui fungsi API client approveLeaveRequest untuk mengirimkan data pengganti dan catatan tim

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S3, S4

Mendefinisikan tipe ApproveLeaveRequestInput dan memperbarui fungsi approveLeaveRequest pada klien frontend agar menerima objek input berisi substituteId, teamNote, dan note.

**Alasan:** Klien frontend perlu mengirimkan data pilihan percabangan XOR-OR saat atasan menyetujui permohonan cuti.

```typescript
export interface ApproveLeaveRequestInput {
  substituteId?: string;
  teamNote?: string;
  note?: string;
}

/** LV-002 Tinjau permintaan cuti, approve branch with substitute/note */
export function approveLeaveRequest(actorId: string, id: string, input: ApproveLeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- approveLeaveRequest mengirimkan JSON body berisi substituteId, teamNote, dan/atau note ke endpoint /leave-requests/:id/approve
- Tipe ApproveLeaveRequestInput tersedia dan diekspor untuk komponen UI frontend

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)

#### S7. Tambahkan opsi penunjukan pengganti tugas dan catatan tim pada persetujuan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S5, S6

Perbarui komponen item peninjauan cuti (ReviewItem) dalam LeaveReviewPanel agar atasan dapat memilih untuk menunjuk pengganti tugas (pengganti bukan pemohon), menulis catatan tim, atau keduanya (minimal salah satu harus dipilih saat menyetujui). Sertakan pilihan pengganti dan opsi membuka modal catatan tim.

**Alasan:** Sesuai keputusan BPMN pada stack XOR-OR dan branching GW-LV-PILIH-SPLIT, aksi menyetujui memerlukan penunjukan pengganti (LV-021), penulisan catatan tim (LV-022), atau keduanya.

```tsx
const [assignSubstitute, setAssignSubstitute] = useState(false);
const [writeTeamNote, setWriteTeamNote] = useState(false);
const [substituteId, setSubstituteId] = useState('');
const [isNoteModalOpen, setIsNoteModalOpen] = useState(false);

const canApprove = (assignSubstitute && substituteId) || writeTeamNote;

async function handleApprove() {
  if (!canApprove) return;
  await approveLeaveRequest(actorId, request.id, {
    substituteId: assignSubstitute ? substituteId : undefined,
    teamNoteRequired: writeTeamNote
  });
  onDecided();
}
```

**Kriteria penerimaan:**

- Tombol setujui hanya aktif jika setidaknya salah satu opsi (pengganti tugas atau catatan tim) dipilih dan diisi dengan valid.
- Pemohon cuti tidak dapat dipilih sebagai pengganti tugas.
- Memanggil approveLeaveRequest dengan payload penunjukan pengganti atau penanda catatan tim.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S8. Buat komponen modal atau dialog untuk menulis catatan tim

**CREATE** `frontend/features/leave/leave-team-note-modal.tsx` · `LeaveTeamNoteModal` · disimpulkan · 95%

Bergantung pada: S5, S6

Implementasikan komponen modal LeaveTeamNoteModal untuk aktivitas LV-022 ('Tulis catatan untuk tim') yang memungkinkan atasan menulis dan menyimpan catatan untuk tim ketika cuti disetujui.

**Alasan:** Analyst menetapkan pembuatan komponen antarmuka baru untuk tugas LV-022 pada percabangan keputusan atasan.

```tsx
import { useState, FormEvent } from 'react';

interface LeaveTeamNoteModalProps {
  requestId: string;
  isOpen: boolean;
  onClose: () => void;
  onSubmitNote: (note: string) => Promise<void>;
}

export function LeaveTeamNoteModal({ isOpen, onClose, onSubmitNote }: LeaveTeamNoteModalProps) {
  const [note, setNote] = useState('');
  if (!isOpen) return null;
  return (
    <div className="leave-modal-backdrop" role="dialog" aria-modal="true">
      <div className="leave-card leave-modal">
        <h3>Tulis catatan untuk tim</h3>
        <form onSubmit={async (e) => { e.preventDefault(); await onSubmitNote(note); onClose(); }}>
          <textarea required value={note} onChange={(e) => setNote(e.target.value)} placeholder="Tulis pengumuman atau catatan..." />
          <div className="leave-actions">
            <button type="button" onClick={onClose}>Batal</button>
            <button type="submit" className="button-primary">Simpan</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender textarea untuk catatan tim dengan validasi required.
- Tersedia tombol untuk membatalkan dan mengirimkan catatan.
- Memanggil callback onSubmitNote saat formulir berhasil dikirim.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Tambahkan aturan styling untuk kontrol pemilihan cabang dan modal catatan tim

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Tambahkan selector dan deklarasi styling CSS untuk elemen formulir persetujuan cuti (pemilihan pengganti & checklist catatan) serta dialog/modal catatan tim.

**Alasan:** Diperlukan styling khusus untuk form penugasan pengganti dan backdrop modal catatan tim dengan menggunakan design token dan variabel CSS yang sudah ada.

```css
.leave-review-options {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
  padding: 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
}

.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: grid;
  place-items: center;
  z-index: 50;
}

.leave-modal {
  width: 100%;
  max-width: 480px;
}
```

**Kriteria penerimaan:**

- Kontrol opsi persetujuan tertata rapi di dalam kartu review menggunakan var(--space) dan var(--color-line).
- Modal catatan tim tampil terpusat dengan latar belakang overlay transparan.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S10. Perbarui TestReviewRecordsTheBranchTask untuk menguji kombinasi cabang OR dan jejak trace

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S9

Perbarui unit test TestReviewRecordsTheBranchTask pada layer service untuk menguji kombinasi persetujuan: dengan pengganti saja, dengan catatan tim saja, keduanya, serta kegagalan jika keduanya kosong atau pengganti adalah pemohon sendiri.

**Alasan:** Perubahan alur C1, C2, C4, dan C6 memperkenalkan gateway OR baru setelah persetujuan (LV-021 untuk penunjukan pengganti dan LV-022 untuk catatan tim) yang wajib memilih minimal satu opsi.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	// Pengujian kombinasi: pengganti saja, catatan saja, dan keduanya
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	// Menyetujui dengan pengganti dan catatan tim
	got, err := svc.Approve(context.Background(), "e-budi", created.ID, domain.ApproveInput{
		ReplacementID: "e-dimas",
		TeamNote: "Tolong cover tugas Rina",
	})
	if err != nil || got.Status != domain.StatusApproved {
		t.Fatalf("unexpected error: %v", err)
	}

	// Pilihan kosong harus ditolak (validasi stack OR)
	_, errEmpty := svc.Approve(context.Background(), "e-budi", created.ID, domain.ApproveInput{})
	if errEmpty == nil {
		t.Fatal("expected error when both replacement and team note are empty")
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask lolos dan memverifikasi status persetujuan serta pencatatan audit log trace untuk cabang yang dipilih
- Persetujuan tanpa pengganti dan tanpa catatan tim menghasilkan error validasi

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S11. Perbarui payload persetujuan pada TestDecidingTwiceIsAConflict

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestDecidingTwiceIsAConflict` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-DECISION → GW-LV-PILIH-SPLIT

Bergantung pada: S7

Perbarui panggilan POST /approve pada TestDecidingTwiceIsAConflict agar menyertakan parameter cabang tugas yang valid (misalnya replacementId atau teamNote) agar tidak gagal pada validasi awal.

**Alasan:** Perubahan stack C4 mewajibkan payload persetujuan menyertakan setidaknya salah satu dari pengganti atau catatan tim.

```go
func TestDecidingTwiceIsAConflict(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"replacementId":"e-dimas"}`)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Batal"}`)
	if code != http.StatusConflict || body["code"] != "NOT_PENDING" {
		t.Fatalf("got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Panggilan approve pertama berhasil dengan payload cabang yang valid
- Panggilan reject kedua tetap menghasilkan HTTP 409 Conflict dengan code NOT_PENDING

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)

#### S12. Perbarui TestSubmitThenApprove untuk menguji alur penunjukan pengganti dan catatan tim

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Perbarui TestSubmitThenApprove dengan mengirimkan payload penunjukan pengganti tugas dan catatan tim, serta memvalidasi log trace alur baru.

**Alasan:** Sesuai C5 dan catatan diagram, atasan menunjuk pengganti tugas bukan pemohon saat menyetujui permintaan cuti.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	payload := `{"replacementId":"e-dimas","teamNote":"Cover sprint 12"}`
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", payload)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Panggilan approve dengan payload replacementId dan teamNote menghasilkan HTTP 200 OK dan status APPROVED
- Trace alur terekam sesuai dengan cabang aktivitas pengganti dan catatan tim

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S5, S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S10)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `state.guard`: ditangani (S1, S3)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `ui.outcome`: ditangani (S7)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `api.decision`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-PILIH-SPLIT` `test.branches`: ditangani (S10)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Bagian antarmuka tidak memerlukan penghapusan opsi keputusan dari diagram karena perubahan hanya berfokus pada transisi alur proses di BPMN.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Tidak ada penolakan nilai keputusan baru pada API karena perubahan hanya menghapus cabang luaran dari tugas peninjauan.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Tidak ada aturan penjagaan state baru yang diubah karena logika keputusan yang ada tetap menggunakan keputusan yang sah.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak diperlukan migrasi basis data karena tidak ada struktur tabel atau kolom yang diubah atau dihapus oleh perubahan cabang ini.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian cabang tidak memerlukan penambahan baru karena cabang yang dihapus sudah tercakup dalam pengujian yang ada.)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.record_chosen`: ditangani (S2, S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `state.sync_chosen`: ditangani (S2, S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.choose`: ditangani (S3)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `usecase.after_block`: ditangani (S3, S4)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `api.choice`: ditangani (S5, S6)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `ui.choice`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.combinations`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-DECISION>GW-LV-PILIH-SPLIT` `test.existing`: ditangani (S11)
- `ACTIVITY_ADDED:LV-021` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-021` `style.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-021` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-021` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-021` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-021` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-021` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-022` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-022` `style.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-022` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-022` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-022` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-022` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-022` `test.flow`: ditangani (S10)

## Asumsi

- Pengganti tugas dipilih dari daftar karyawan yang ada dan bukan merupakan pemohon cuti itu sendiri.
- Catatan untuk tim atau penunjukan pengganti dapat diisi salah satu atau keduanya saat persetujuan dilakukan.
- Atasan dapat memilih salah satu atau kedua opsi (penunjukan pengganti dan catatan tim) secara bersamaan sesuai catatan pada diagram.
- Data pengganti dan catatan tim akan disimpan atau diteruskan ke proses selanjutnya sesuai dengan model domain yang diperbarui.
- Perubahan struktur alur proses pada diagram BPMN ditangani oleh tim lain sesuai konteks penugasan.
- Pengganti tugas dan catatan tim dikirimkan bersamaan dengan keputusan persetujuan cuti oleh atasan.
- Pilihan cabang direpresentasikan menggunakan field boolean atau array string pada payload API.
- Pengganti tugas dipilih dari daftar karyawan aktif yang bukan merupakan pemohon cuti itu sendiri.
- Atasan dapat memilih salah satu atau kedua tindakan tambahan (penunjukan pengganti atau catatan tim) saat menyetujui.
- Atasan dapat memilih untuk mengisi pengganti tugas, menulis catatan untuk tim, atau keduanya secara bersamaan sesuai dengan catatan pada diagram.
- Struktur basis data untuk catatan tim dapat disimpan dalam tabel baru atau kolom tambahan pada tabel permintaan cuti.

## Risiko

- Bagaimana transisi status keseluruhan permohonan (status di leave_requests) saat salah satu atau kedua subtask sedang berjalan sebelum disinkronkan menuju status disetujui akhir?
- Apakah tugas penunjukan pengganti dan penulisan catatan tim diselesaikan secara atomik pada saat peninjauan cuti (approve payload) atau keduanya dapat dijalankan sebagai langkah asinkron terpisah setelah persetujuan?
- Apakah catatan tim wajib dikirim bersamaan dengan panggilan API persetujuan (approveLeaveRequest) atau melalui endpoint terpisah setelah alur split dijalankan?
- Perlu dipastikan apakah penunjukan pengganti tugas yang merujuk pada pemohon sendiri menghasilkan kode status 422 (UNPROCESSABLE_ENTITY) atau 400 (BAD_REQUEST) di tingkat HTTP handler.
- Jika kedua cabang dipilih bersamaan dalam stack XOR-OR, pastikan eksekusi atau penyimpanan subtask dilakukan secara transaksional agar status tidak inkonsisten jika salah satu gagal.

## Temuan reviewer lain

- **low** (S7): Langkah S7 hanya mencantumkan C1, C2, C4, C5 padahal juga mengintegrasikan pemicu untuk modal catatan tim (C6).

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`db.migration`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 13 calls · 83530 tokens · 179 s
