# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 13:06 UTC

## Ringkasan

Rencana ini menambahkan alur pengisian rencana serah terima tugas (handover) oleh karyawan dan menyesuaikan percabangan persetujuan cuti. Perubahan mencakup migrasi skema database baru, pembaruan model domain serta transisi status cuti, usecase service, endpoint HTTP API, komponen form UI serah terima, dan pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah tugas baru 'Isi rencana serah terima' memerlukan penyimpanan data tambahan di database atau cukup ditangani di sisi antarmuka pengguna?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan detail pengganti dan pekerjaan yang diserahkan di database? Apakah berupa kolom terpisah atau teks JSON?
- **Perlu dikonfirmasi**: Apakah pengisian rencana serah terima dapat dilakukan sebelum permohonan disetujui atasan atau wajib menunggu hingga disetujui?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S4 | - | S9 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S10 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi database untuk kolom handover dan status baru

**CREATE** `backend/migrations/000003_handover.up.sql` · disimpulkan · 100%

Menambahkan kolom handover_employee_id dan handover_tasks ke tabel leave_requests, serta memperluas CHECK constraint status agar mengizinkan status HANDOVER_PENDING (dan/atau AWAITING_HANDOVER sesuai konvensi status baru).

**Alasan:** Sesuai review dan temuan bahwa status baru memerlukan pelebaran CHECK constraint status pada leave_requests (sebelumnya hanya SUBMITTED, APPROVED, REJECTED).

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_employee_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT NOT NULL DEFAULT '';

ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'HANDOVER_PENDING', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover.up.sql berhasil dieksekusi tanpa error syntax pada PostgreSQL.
- leave_requests mengizinkan status 'HANDOVER_PENDING' serta kolom handover_employee_id dan handover_tasks.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat migrasi down untuk kolom handover dan status baru

**CREATE** `backend/migrations/000003_handover.down.sql` · disimpulkan · 100%

Menghapus kolom handover_employee_id dan handover_tasks, serta mengembalikan CHECK constraint status ke daftar nilai semula.

**Alasan:** Setiap file migrasi up memerlukan pasangan down migrasi untuk mendukung rollback schema.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_tasks,
    DROP COLUMN IF EXISTS handover_employee_id;
```

**Kriteria penerimaan:**

- Migrasi 000003_handover.down.sql berhasil di-rollback tanpa error.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S3. Perbarui model domain LeaveRequest dan transisi status serah terima

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S1, S2

Menambahkan status StatusHandoverPending, field handover pada struct LeaveRequest, serta method validasi transisi SubmitHandover sebelum status menjadi APPROVED.

**Alasan:** Mengimplementasikan aturan bisnis C3 bahwa cuti baru final (APPROVED) setelah rencana serah terima diisi oleh karyawan.

```go
const (
	StatusSubmitted       Status = "SUBMITTED"
	StatusHandoverPending Status = "HANDOVER_PENDING"
	StatusApproved        Status = "APPROVED"
	StatusRejected        Status = "REJECTED"
)

type LeaveRequest struct {
	// existing fields...
	HandoverEmployeeID *string
	HandoverTasks      string
}

func (r LeaveRequest) SubmitHandover(delegateID, tasks string) (LeaveRequest, error) {
	if r.Status != StatusHandoverPending {
		return LeaveRequest{}, ErrInvalidState
	}
	if delegateID == "" || strings.TrimSpace(tasks) == "" {
		return LeaveRequest{}, ErrInvalidHandover
	}
	r.HandoverEmployeeID = &delegateID
	r.HandoverTasks = tasks
	r.Status = StatusApproved
	return r, nil
}
```

**Kriteria penerimaan:**

- Domain LeaveRequest memiliki status StatusHandoverPending.
- SubmitHandover hanya dapat dieksekusi jika status saat ini HANDOVER_PENDING dan parameter serah terima tidak kosong.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S4. Perbarui status cuti, model data serah terima, dan aturan transisi keputusan serta serah terima

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3

Tambahkan status baru (misalnya StatusHandoverPending atau status terkait serah terima jika cuti baru final setelah serah terima diisi, atau sesuaikan transisi Decide agar mengarah ke pengisian rencana serah terima). Tambahkan field HandoverTo dan HandoverTasks pada LeaveRequest serta fungsi domain SubmitHandover untuk memvalidasi bahwa rencana serah terima diisi oleh pemohon cuti dan menetapkan status final cuti.

**Alasan:** Sesuai keputusan analis dan catatan BPMN pada C1 dan C3, 'Cuti baru final setelah rencana ini diisi'. Oleh karena itu, persetujuan manajer mengarahkan status ke tahap serah terima, dan pengisian serah terima menyelesaikan cuti.

```go
const (
	StatusSubmitted       Status = "SUBMITTED"
	StatusHandoverPending Status = "HANDOVER_PENDING"
	StatusApproved        Status = "APPROVED"
	StatusRejected        Status = "REJECTED"
)

var (
	ErrHandoverRequired = errors.New("handover details are required")
	ErrNotHandoverStage = errors.New("request is not pending handover")
)

func (r LeaveRequest) SubmitHandover(actor Employee, handoverTo string, tasks string) (LeaveRequest, error) {
	if r.EmployeeID != actor.ID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusHandoverPending {
		return LeaveRequest{}, ErrNotHandoverStage
	}
	handoverTo = strings.TrimSpace(handoverTo)
	tasks = strings.TrimSpace(tasks)
	if handoverTo == "" || tasks == "" {
		return LeaveRequest{}, ErrHandoverRequired
	}
	next := r
	next.HandoverTo = handoverTo
	next.HandoverTasks = tasks
	next.Status = StatusApproved
	return next, nil
}
```

**Kriteria penerimaan:**

- Fungsi Decide mengubah status menjadi StatusHandoverPending saat keputusan disetujui (DecisionApprove).
- Fungsi SubmitHandover mengembalikan error jika pemohon cuti bukan pemilik permintaan cuti.
- Fungsi SubmitHandover memvalidasi bahwa pihak pengganti dan daftar pekerjaan tidak boleh kosong.
- Fungsi SubmitHandover memperbarui status menjadi StatusApproved setelah serah terima valid.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Tambahkan metode use case SubmitHandover pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S3

Tambahkan DTO HandoverInput dan metode SubmitHandover pada Service untuk mengambil data request cuti, memanggil logika domain SubmitHandover, dan menyimpan perubahan melalui Store.

**Alasan:** Sesuai keputusan analis pada C3 (usecase.handler), usecase service perlu mengorkestrasi pemuatan data aktor dan leave request, menjalankan validasi serah terima di domain, lalu menyimpan hasilnya.

```go
type HandoverInput struct {
	HandoverTo string `json:"handoverTo"`
	Tasks      string `json:"tasks"`
}

func (s Service) SubmitHandover(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	employee, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := req.SubmitHandover(employee, in.HandoverTo, in.Tasks)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, updated, "LV-HANDOVER"); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Metode SubmitHandover memverifikasi actor dan request dari store.
- Menolak eksekusi dan mengembalikan error jika aturan domain pada SubmitHandover gagal.
- Menyimpan pembaruan status dan data serah terima ke store.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Tambahkan HTTP endpoint handler untuk mengisi rencana serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Tambahkan metode submitHandover pada Handler HTTP untuk membaca ID request dari r.PathValue("id"), melakukan decoding payload HandoverInput, memanggil Service.SubmitHandover, dan mengembalikan respons JSON.

**Alasan:** Sesuai checklist api.endpoint pada C3 dan keputusan analis, HTTP handler diperlukan agar karyawan dapat mengirim data rencana serah terima.

```go
func (h Handler) submitHandover(w http.ResponseWriter, r *http.Request) {
	var in application.HandoverInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.SubmitHandover(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

**Kriteria penerimaan:**

- Menerima request POST atau PUT pada route serah terima dan memvalidasi JSON payload.
- Mengembalikan status 200 OK beserta payload LeaveRequest yang telah diperbarui jika sukses.
- Mengembalikan status error yang sesuai (melalui fail helper) jika validasi atau operasi usecase gagal.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S7. Buat komponen form rencana serah terima tugas cuti

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Bergantung pada: S6

Membuat komponen LeaveHandoverForm untuk karyawan mengisi siapa pengganti (substitute) dan rincian pekerjaan yang diserahkan (handover tasks) untuk permintaan cuti tertentu.

**Alasan:** Sesuai aktivitas C3 'Isi rencana serah terima' (Karyawan), karyawan perlu mengisi rencana serah terima (siapa yang menggantikan dan pekerjaan apa yang diserahkan) agar pengajuan cuti final.

```tsx
import { useState, type FormEvent } from "react";

interface LeaveHandoverFormProps {
  requestId: string;
  actorId: string;
  onSubmitHandover: (requestId: string, handover: { substituteEmployeeId: string; tasks: string }) => Promise<void>;
  onCompleted?: () => void;
}

/** LV-020 Isi rencana serah terima */
export function LeaveHandoverForm({ requestId, actorId, onSubmitHandover, onCompleted }: LeaveHandoverFormProps) {
  const [substituteEmployeeId, setSubstituteEmployeeId] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSending(true);
    try {
      await onSubmitHandover(requestId, { substituteEmployeeId, tasks });
      setSubstituteEmployeeId("");
      setTasks("");
      onCompleted?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form leave-handover-form" onSubmit={submit}>
      <h2>Rencana Serah Terima</h2>
      {error && <div className="leave-error">{error}</div>}
      <label>
        Karyawan Pengganti
        <input
          type="text"
          required
          value={substituteEmployeeId}
          onChange={(e) => setSubstituteEmployeeId(e.target.value)}
        />
      </label>
      <label>
        Pekerjaan yang Diserahkan
        <textarea
          required
          rows={3}
          value={tasks}
          onChange={(e) => setTasks(e.target.value)}
        />
      </label>
      <button type="submit" disabled={sending}>
        {sending ? "Menyimpan..." : "Kirim Serah Terima"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveHandoverForm merender input pengganti dan textarea deskripsi pekerjaan.
- Form memanggil onSubmitHandover saat disubmit dan mengosongkan state saat sukses.
- Error ditampilkan bila aksi penyimpanan gagal.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S8. Tambahkan selector styling untuk form serah terima tugas

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Menambahkan aturan style untuk form rencana serah terima (.leave-handover-form) dan textarea di dalam stylesheet leave.css dengan memanfaatkan token CSS yang sudah ada.

**Alasan:** Dibutuhkan style yang konsisten dengan form dan kartu cuti lainnya berdasarkan variabel warna serta layout yang ada di leave.css dan globals.css.

```css
.leave-handover-form {
  display: flex;
  flex-direction: column;
  gap: var(--space);
  margin-top: var(--space);
}

.leave-handover-form textarea {
  resize: vertical;
  font-family: inherit;
  font-size: 1rem;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: 8px var(--space);
}

.leave-handover-form textarea:focus {
  outline: 2px solid var(--color-accent);
}
```

**Kriteria penerimaan:**

- Class .leave-handover-form dan textarea memiliki margin, layout, dan padding sesuai token desain.
- Focus state pada textarea konsisten menggunakan --color-accent.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S9. Perbarui unit test TestReviewRecordsTheBranchTask untuk memvalidasi trace dan status percabangan baru

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Bergantung pada: S4

Perbarui pengujian TestReviewRecordsTheBranchTask pada layer application service agar memverifikasi status dan jejak trace percabangan review 'Disetujui' dan 'Ditolak' sesuai alur baru.

**Alasan:** Sesuai keputusan analis untuk C1 [test.branches], pengujian unit service harus memastikan percabangan review permintaan cuti mencatat event trace dan status yang tepat.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, "Tim sedang kurang orang", domain.StatusRejected, domain.TraceReject},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)

		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", c.decision, err)
		}
		if got.Status != c.status || store.Log[1].Trace != c.trace {
			t.Fatalf("%s: got %s with events %+v", c.decision, got.Status, store.Log)
		}
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil dieksekusi tanpa kegagalan (pass).
- Status dan jejak trace pada log sesuai dengan hasil tinjauan permintaan cuti.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S10. Perbarui TestErrorsMapToStatusAndCode dan tambahkan kasus pengujian HTTP untuk rencana serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui kasus pengujian TestErrorsMapToStatusAndCode di handler_test.go untuk mencakup skenario validasi, permission check (misal: bukan pemilik atau format tidak valid), dan transisi alur pengisian rencana serah terima.

**Alasan:** Sesuai keputusan analis untuk C3 [test.flow], pengujian HTTP handler harus memastikan endpoint pengisian rencana serah terima memvalidasi hak akses karyawan dan mengembalikan status code/error code yang sesuai.

```go
		{"manager submits", "POST", "/api/v1/leave-requests", "e-budi", valid, http.StatusForbidden, "FORBIDDEN"},
		{"employee approves", "POST", "/api/v1/leave-requests/" + id + "/approve", "e-dimas", `{}`, http.StatusForbidden, "FORBIDDEN"},
		{"missing request", "POST", "/api/v1/leave-requests/nope/approve", "e-budi", `{}`, http.StatusNotFound, "NOT_FOUND"},
		{"unauthorized handover", "POST", "/api/v1/leave-requests/" + id + "/handover", "e-dimas", `{"delegateId":"e-dimas","notes":"Tugas"}`, http.StatusForbidden, "FORBIDDEN"},
		{"invalid handover body", "POST", "/api/v1/leave-requests/" + id + "/handover", "e-rina", `{"delegateId":""}`, http.StatusBadRequest, "BAD_REQUEST"},
```

**Kriteria penerimaan:**

- Pengujian handler untuk request handover dengan aktor tidak berwenang mengembalikan 403 FORBIDDEN.
- Pengujian handler untuk payload handover tidak valid mengembalikan 400 BAD_REQUEST atau kode validasi yang sesuai.
- Semua subtest pada TestErrorsMapToStatusAndCode berhasil dijalankan tanpa error.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan status baru yang memerlukan state guard tambahan; sistem tetap menggunakan status yang sudah ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Tombol keputusan setujui sudah ada pada antarmuka peninjauan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan setujui sudah tersedia.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S9)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S10)

## Asumsi

- Keputusan 'setujui' menggunakan endpoint dan aksi yang sama seperti sebelumnya, tetapi mengarahkan ke alur penyerahan tugas baru dalam BPMN.
- Pengisian rencana serah terima dilakukan oleh karyawan yang mengajukan cuti setelah atau bersamaan dengan proses persetujuan atasan.
- Data pengganti dan pekerjaan yang diserahkan disimpan dalam kolom baru pada tabel leave_requests atau tabel terkait.

## Risiko

- Apakah tinjauan atasan langsung mengubah status menjadi AWAITING_HANDOVER atau karyawan dapat mengisi serah terima saat masih SUBMITTED perlu dipastikan kembali pada alur BPMN.
- Apakah nama konstanta status transisi serah terima (seperti HANDOVER_PENDING) dan trace event BPMN-nya sudah distandarisasi di seluruh layer diagram dan database?
- Apakah orang yang menggantikan (HandoverTo) harus berupa ID karyawan valid yang terdaftar di sistem atau berupa teks nama bebas?
- Apakah karyawan pengganti dipilih melalui dropdown daftar karyawan atau diinput secara teks bebas perlu dikonfirmasi sesuai spesifikasi BPMN.
- Apakah manajer yang menyetujui langsung memindahkan status dari SUBMITTED ke HANDOVER_PENDING atau ada pembagian tugas otomatis lain sebelum serah terima diisi?
- Jika penamaan status baru tidak sinkron antara constraint DB (S1), domain Go (S3/S4), dan respons API/UI, permintaan cuti dapat gagal tersimpan saat transisi status serah terima.

## Temuan reviewer lain

- **medium** (S1, S3, S4): Inkonsistensi konvensi penamaan status di S1 (HANDOVER_PENDING vs AWAITING_HANDOVER) dan S4; nama status harus dibakukan di seluruh layer agar tidak memicu bug ketidaksesuaian nilai status.
- **medium** (S6, S7): Komponen UI LeaveHandoverForm dibuat di S7 namun tidak ada langkah integrasi/pemanggilan API klien frontend untuk memicu endpoint submitHandover yang dibuat di S6.
- **low** (S3, S4): S3 dan S4 keduanya menargetkan modifikasi pada file backend/internal/leave/domain/leave_request.go untuk logika yang tumpang tindih; sebaiknya langkah ini dikonsolidasikan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-handover-form`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 9 calls · 40840 tokens · 100 s
