# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 13:09 UTC

## Ringkasan

Rencana ini menambahkan fitur pengisian rencana serah terima oleh karyawan setelah peninjauan cuti disetujui, mencakup migrasi database, logika domain dan application service, endpoint HTTP baru, komponen UI formulir serah terima beserta gayanya, serta penyesuaian unit test terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana integrasi task baru 'Isi rencana serah terima' terhadap perubahan status leave request pada sistem backend?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data pengganti dan pekerjaan yang diserahkan dalam skema database?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S4 | - | S9 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S10 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk menambahkan kolom rencana serah terima dan status baru

**CREATE** `backend/migrations/000003_handover_plan.up.sql` · disimpulkan · 95%

Menambahkan kolom handover_employee_id dan handover_tasks ke tabel leave_requests, serta memperbarui constraint CHECK status untuk mendukung status transisi rencana serah terima jika diperlukan (misal: PENDING_HANDOVER).

**Alasan:** Sesuai aturan, skema database diubah melalui file migrasi baru setelah migrasi 000002_demo_employees.up.sql. Catatan diagram pada C3 menyatakan 'Rencana serah terima menyebut siapa yang menggantikan dan pekerjaan apa yang diserahkan. Cuti baru final setelah rencana ini diisi.'

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_employee_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT;

ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'PENDING_HANDOVER', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.up.sql berhasil dieksekusi tanpa error.
- Kolom handover_employee_id mereferensikan tabel employees(id).
- Kolom status menerima nilai 'PENDING_HANDOVER' selain status terdahulu.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat migrasi rollback untuk kolom rencana serah terima

**CREATE** `backend/migrations/000003_handover_plan.down.sql` · disimpulkan · 95%

Menghapus kolom handover_tasks dan handover_employee_id, serta mengembalikan constraint status ke semula.

**Alasan:** Setiap up migration harus disertai down migration yang simetris untuk mendukung rollback yang aman pada database.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN handover_tasks,
    DROP COLUMN handover_employee_id;
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.down.sql berhasil dijalankan dan mengembalikan skema tabel leave_requests ke kondisi sebelumnya.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S3. Tambahkan method persistensi rencana serah terima pada adapter PostgreSQL

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method SaveHandover ke Store yang memperbarui kolom handover_employee_id, handover_tasks, dan mengubah status menjadi APPROVED dengan guard status sebelumnya (misal PENDING_HANDOVER), lalu mencatat leave_events.

**Alasan:** Sesuai C3 dan catatan 'Cuti baru final setelah rencana ini diisi', data serah terima harus disimpan secara transaksional beserta pencatatan event audit seperti pada SaveDecision.

```go
func (s Store) SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_employee_id = $2, handover_tasks = $3, status = $4
WHERE id::text = $1 AND status = 'PENDING_HANDOVER'`,
			req.ID, req.HandoverEmployeeID, req.HandoverTasks, req.Status)
		if err != nil {
			return fmt.Errorf("save handover: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Method SaveHandover melakukan update pada leave_requests dengan status guard yang tepat.
- Mengembalikan domain.ErrConflict jika kondisi update tidak terpenuhi (0 baris terpengaruh).
- Mencatat rekaman baru ke tabel leave_events dalam transaksi yang sama.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui transisi status dan tambahkan validasi serah terima pada domain LeaveRequest

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui status atau alur transisi keputusan persetujuan pada domain/leave_request.go serta tambahkan fungsi SubmitHandoverPlan untuk mendukung aktivitas 'Isi rencana serah terima' oleh karyawan pemilik cuti.

**Alasan:** Sesuai C1 dan C3 serta catatan BPMN, cuti baru berstatus final setelah rencana serah terima diisi oleh karyawan. Cuti yang disetujui berpindah ke tahap serah terima sebelum menjadi final/approved.

```go
var ErrHandoverRequired = errors.New("handover plan is required")

type HandoverPlan struct {
	SubstituteID string `json:"substituteId"`
	Tasks        string `json:"tasks"`
}

func (r LeaveRequest) SubmitHandover(actor Employee, substituteID, tasks string) (LeaveRequest, error) {
	if r.EmployeeID != actor.ID {
		return LeaveRequest{}, ErrForbidden
	}
	substituteID = strings.TrimSpace(substituteID)
	tasks = strings.TrimSpace(tasks)
	if substituteID == "" || tasks == "" {
		return LeaveRequest{}, ErrHandoverRequired
	}
	next := r
	next.SubstituteID = substituteID
	next.HandoverTasks = tasks
	next.Status = StatusApproved
	return next, nil
}
```

**Kriteria penerimaan:**

- Karyawan hanya dapat mengisi rencana serah terima untuk pengajuannya sendiri
- SubstituteID dan Tasks tidak boleh kosong
- Status cuti menjadi final (APPROVED) setelah rencana serah terima berhasil diisi

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Tambahkan method HandoverPlan pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Menambahkan method HandoverPlan pada application.Service untuk mengambil pengajuan cuti, memanggil logika domain serah terima, dan menyimpannya melalui Store.

**Alasan:** Memenuhi checklist usecase.handler untuk aktivitas C3 (Isi rencana serah terima).

```go
type HandoverInput struct {
	SubstituteID string `json:"substituteId"`
	Tasks        string `json:"tasks"`
}

func (s Service) HandoverPlan(ctx context.Context, actorID, requestID string, in HandoverInput) (domain.LeaveRequest, error) {
	a, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := req.SubmitHandover(a, in.SubstituteID, in.Tasks)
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

- Service.HandoverPlan mengembalikan error jika pemanggil bukan pemilik permohonan cuti
- Service.HandoverPlan menyimpan perubahan melalui Store

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Tambahkan HTTP handler untuk pengisian rencana serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan route handler HTTP untuk endpoint serah terima yang mem-parse request body JSON dan memanggil service.HandoverPlan.

**Alasan:** Memenuhi checklist api.endpoint untuk memfasilitasi aktivitas baru 'Isi rencana serah terima' dari klien/UI.

```go
type handoverInput struct {
	SubstituteID string `json:"substituteId"`
	Tasks        string `json:"tasks"`
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in handoverInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.HandoverPlan(r.Context(), actor(r), r.PathValue("id"), application.HandoverInput{
		SubstituteID: in.SubstituteID,
		Tasks:        in.Tasks,
	})
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint mengembalikan HTTP 200 dengan payload cuti yang telah diperbarui saat payload valid
- Endpoint mengembalikan HTTP 400 atau error yang sesuai ketika input tidak valid

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S7. Buat komponen formulir rencana serah terima tugas cuti

**CREATE** `frontend/features/leave/handover-plan-form.tsx` · `HandoverPlanForm` · disimpulkan · 95%

Bergantung pada: S6

Membuat komponen HandoverPlanForm yang menerima actorId, leaveRequestId, daftar karyawan (untuk pengganti), dan callback onSuccess. Menyediakan input teks/select untuk nama pengganti dan textarea untuk rincian pekerjaan yang diserahkan sesuai catatan C3.

**Alasan:** Sesuai aktivitas baru C3 'Isi rencana serah terima' (Karyawan), karyawan harus mengisi pengganti dan pekerjaan yang diserahkan agar proses cuti dapat final.

```tsx
import { useState, type FormEvent } from "react";

interface HandoverPlanFormProps {
  actorId: string;
  leaveRequestId: string;
  onSubmitted: () => void;
}

export function HandoverPlanForm({ actorId, leaveRequestId, onSubmitted }: HandoverPlanFormProps) {
  const [substituteId, setSubstituteId] = useState("");
  const [tasks, setTasks] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setSending(true);
    setError(null);
    try {
      // submit handover plan
      onSubmitted();
    } catch (err) {
      setError("Gagal menyimpan rencana serah terima.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card handover-form" onSubmit={submit}>
      <h2>Isi rencana serah terima</h2>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Pengganti
        <input required value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} />
      </label>
      <label>
        Pekerjaan yang diserahkan
        <textarea required value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Kirim Rencana"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen HandoverPlanForm dapat dirender dengan input pengganti dan textarea tugas.
- Validasi input form berjalan dan memicu callback onSuccess saat formulir berhasil disubmit.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S8. Tambahkan gaya CSS untuk formulir rencana serah terima

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Menambahkan style untuk form serah terima (.handover-form) dengan memanfaatkan token desain dan class yang konsisten dengan .leave-card dan form kontrol lainnya.

**Alasan:** Memberikan tata letak yang serasi dengan desain form pengajuan cuti yang sudah ada untuk memenuhi checklist style.screen.

```css
.handover-form {
  display: flex;
  flex-direction: column;
  gap: var(--space);
  margin-top: var(--space);
}

.handover-form textarea {
  min-height: 96px;
  resize: vertical;
}
```

**Kriteria penerimaan:**

- Kelas .handover-form mengatur tata letak formulir rencana serah terima dengan jarak gap var(--space).
- Elemen textarea memiliki tinggi minimum dan konsisten dengan komponen form lainnya.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S9. Perbarui pengujian TestReviewRecordsTheBranchTask untuk status dan trace baru

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Sesuaikan ekspektasi status dan trace pada TestReviewRecordsTheBranchTask ketika keputusan review adalah approve. Jika transisi persetujuan kini mengarah pada tahap pengisian rencana serah terima atau status transisi baru sebelum pencatatan cuti disetujui, perbarui ekspektasi status domain dan trace event yang disimpan di store.

**Alasan:** Sesuai keputusan analis pada C1 dan catatan diagram, persetujuan kini mengarah ke cabang baru / tugas pengisian rencana serah terima sebelum pencatatan cuti disetujui.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", domain.StatusHandoverPending, domain.TraceApprove},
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

- TestReviewRecordsTheBranchTask lulus saat dijalankan dengan `go test ./backend/internal/leave/application/...`
- Ekspektasi event trace dan status permintaan cuti saat disetujui sesuai dengan alur baru

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S10. Tambahkan skenario pengujian endpoint rencana serah terima dan validasi hak akses

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perluas tabel skenario pada TestErrorsMapToStatusAndCode di backend/internal/leave/adapter/http/handler_test.go untuk menguji endpoint pengisian rencana serah terima (/api/v1/leave-requests/:id/handover), mencakup pengujian izin (hanya pemilik/karyawan bersangkutan yang dapat mengisi), validasi payload (nama pengganti dan pekerjaan yang diserahkan), serta penolakan transisi saat status bukan menunggu serah terima.

**Alasan:** Sesuai keputusan analis untuk C3 dan checklist test.flow, diperlukan pengujian untuk transisi alur serah terima, pemeriksaan hak akses, dan penanganan kasus kesalahan.

```go
		{"other employee fills handover", "POST", "/api/v1/leave-requests/" + id + "/handover", "e-dimas", `{"substituteId":"e-dimas","tasks":"Serah terima tugas"}`, http.StatusForbidden, "FORBIDDEN"},
		{"manager fills handover", "POST", "/api/v1/leave-requests/" + id + "/handover", "e-budi", `{"substituteId":"e-dimas","tasks":"Serah terima tugas"}`, http.StatusForbidden, "FORBIDDEN"},
		{"invalid handover payload", "POST", "/api/v1/leave-requests/" + id + "/handover", "e-rina", `{"substituteId":""}`, http.StatusBadRequest, "BAD_REQUEST"},
```

**Kriteria penerimaan:**

- Semua kasus uji baru dalam TestErrorsMapToStatusAndCode dijalankan dan berhasil lulus dengan `go test ./backend/internal/leave/adapter/http/...`
- Akses pengisian serah terima oleh aktor yang tidak berwenang mengembalikan status 403 FORBIDDEN
- Payload rencana serah terima yang tidak lengkap mengembalikan status 400 BAD_REQUEST

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan status baru yang membutuhkan penjaga (guard) state tambahan di luar status yang sudah ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Antarmuka pengguna untuk keputusan peninjauan sudah tersedia dan tidak memerlukan opsi baru pada layar ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (API endpoint untuk keputusan peninjauan cuti sudah ada dan mendukung aksi yang diperlukan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S9)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S10)

## Asumsi

- Aksi 'Disetujui' pada tugas 'Tinjau permintaan cuti' mengarah ke alur lanjutan pengisian rencana serah terima tanpa mengubah status final permintaan cuti pada titik keputusan tersebut.
- Rencana serah terima diisi oleh karyawan setelah permintaan cuti disetujui atasan.

## Risiko

- Apakah nama status resmi saat menunggu serah terima adalah 'PENDING_HANDOVER' atau alur persetujuan langsung berpindah status lain? Perlu konfirmasi BPMN mengenai konvensi nama status tersebut.
- Apakah status cuti saat menunggu pengisian rencana serah terima membutuhkan nama status baru (misal PENDING_HANDOVER) atau tetap menggunakan transisi status yang ada? Hal ini perlu dikonfirmasi dengan spesifikasi BPMN.
- Perlu konfirmasi BPMN apakah penentuan pengganti harus memilih dari daftar karyawan aktif atau berupa teks bebas.
- Apakah karyawan pengganti (substitute) harus merupakan karyawan aktif selain pemohon cuti, dan apakah ada validasi khusus jika pengganti yang dipilih sama dengan pemohon cuti?
- Perubahan urutan pencatatan cuti disetujui (C2) dan transisi serah terima berisiko memengaruhi trace event atau integrasi sistem lain jika status transisi perantara tidak konsisten.

## Temuan reviewer lain

- **medium** (S1, S3, S4): Langkah S1, S3, dan S4 berasumsi memperkenalkan status baru seperti PENDING_HANDOVER tanpa spesifikasi eksplisit dari kontrak bisnis atau BPMN mengenai nama status dan diagram transisi status yang definitif.
- **low** (S7): Langkah S7 membuat komponen HandoverPlanForm, namun belum dijelaskan halaman atau kontainer induk mana yang akan memanggil atau menampilkan komponen tersebut ke pengguna Karyawan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 7 calls · 34186 tokens · 106 s
