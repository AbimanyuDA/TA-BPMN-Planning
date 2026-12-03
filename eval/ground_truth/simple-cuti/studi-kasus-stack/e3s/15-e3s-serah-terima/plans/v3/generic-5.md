# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 13:11 UTC

## Ringkasan

Rencana ini menambahkan alur pengisian rencana serah terima oleh karyawan setelah persetujuan cuti (perubahan C1, C2, dan C3). Perubahan mencakup pembuatan migrasi baru untuk kolom serah terima dan status baru, pembaruan domain serta use case pengajuan handover, penyediaan endpoint API dan komponen antarmuka, serta pembaruan berkas pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Item checklist C1 state.guard dikesampingkan dengan alasan tidak ada perubahan status baru yang membutuhkan guard, padahal langkah S1, S3, dan S4 memperkenalkan status baru HANDOVER_PENDING serta transisi intermediate yang memerlukan guard validasi state.
- **Perlu dikonfirmasi**: Apakah tugas stack 'Isi rencana serah terima' memerlukan penyimpanan data tambahan di database?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data rencana serah terima (kolom terpisah atau teks terstruktur) di dalam basis data?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S4 | - | S9 |
| Catat cuti disetujui · `MOVE_TASK` | - | S3 | - | - |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S10 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi up untuk kolom rencana serah terima dan pembaruan check constraint status

**CREATE** `backend/migrations/000003_handover_plan.up.sql` · disimpulkan · 100%

Menambahkan kolom handover_replacement_id dan handover_tasks ke tabel leave_requests, serta memperbarui CHECK constraint status pada tabel leave_requests agar mencakup status HANDOVER_PENDING.

**Alasan:** Cuti memerlukan pengisian rencana serah terima sebelum disetujui secara final. Status perantara HANDOVER_PENDING perlu didukung oleh skema basis data sesuai temuan review yang mengharuskan pelebaran CHECK constraint status.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'HANDOVER_PENDING', 'APPROVED', 'REJECTED')),
    ADD COLUMN handover_replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_tasks TEXT NOT NULL DEFAULT '';
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.up.sql berhasil dieksekusi.
- Kolom handover_replacement_id dan handover_tasks terbentuk pada tabel leave_requests.
- Status 'HANDOVER_PENDING' dapat disimpan ke dalam kolom status tabel leave_requests tanpa memicu pelanggaran CHECK constraint.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Buat migrasi down untuk mengembalikan perubahan kolom dan check constraint status

**CREATE** `backend/migrations/000003_handover_plan.down.sql` · disimpulkan · 100%

Mengembalikan CHECK constraint status ke daftar nilai semula ('SUBMITTED', 'APPROVED', 'REJECTED') dan menghapus kolom handover_tasks serta handover_replacement_id dari tabel leave_requests.

**Alasan:** Setiap file migrasi up memerlukan pasangan down migrasi untuk mendukung rollback skema secara bersih.

```sql
ALTER TABLE leave_requests
    DROP COLUMN handover_tasks,
    DROP COLUMN handover_replacement_id,
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_handover_plan.down.sql dapat dieksekusi secara terbalik tanpa error saat tidak ada data yang melanggar constraint awal.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S3. Tambahkan method SaveHandoverPlan pada PostgreSQL Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan method SaveHandoverPlan untuk memperbarui handover_replacement_id, handover_tasks, dan mengubah status menjadi APPROVED (atau status berikutnya) dengan guard status HANDOVER_PENDING serta mencatat riwayat event ke leave_events.

**Alasan:** Sesuai aktivitas 'Isi rencana serah terima' dan perpindahan 'Catat cuti disetujui', data serah terima harus tersimpan dan request diselesaikan setelah status HANDOVER_PENDING terpenuhi.

```go
func (s Store) SaveHandoverPlan(ctx context.Context, id, replacementID, tasks, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_replacement_id = $2, handover_tasks = $3, status = 'APPROVED'
WHERE id::text = $1 AND status = 'HANDOVER_PENDING'`,
			id, replacementID, tasks)
		if err != nil {
			return fmt.Errorf("save handover plan: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "APPROVED", nil)
	})
}
```

**Kriteria penerimaan:**

- Method SaveHandoverPlan berhasil memperbarui kolom serah terima dan status cuti dari HANDOVER_PENDING.
- Mengembalikan domain.ErrConflict jika status cuti bukan HANDOVER_PENDING atau baris tidak ditemukan.
- Event audit baru tercatat ke tabel leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S4. Perbarui transisi status persetujuan dan tambahkan fungsi rencana serah terima

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui status pada domain.Decide ketika disetujui agar bertransisi ke status persiapan serah terima (misal StatusHandoverPending atau status intermediate sebelum final APPROVED sesuai catatan BPMN bahwa cuti baru final setelah rencana diisi), serta sediakan fungsi domain SubmitHandover/HandoverPlan untuk memvalidasi dan menyelesaikan serah terima oleh Karyawan pemilik cuti.

**Alasan:** Sesuai keputusan analis pada C1 dan C3 serta aturan BPMN: cuti yang disetujui manajer memerlukan pengisian rencana serah terima oleh Karyawan (menyebutkan pengganti dan pekerjaan yang diserahkan) sebelum status cuti menjadi final APPROVED.

```go
const (
	StatusSubmitted       Status = "SUBMITTED"
	StatusHandoverPending Status = "HANDOVER_PENDING"
	StatusApproved        Status = "APPROVED"
	StatusRejected        Status = "REJECTED"
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, now time.Time) (LeaveRequest, error) {
	// validations unchanged...
	switch decision {
	case DecisionApprove:
		next.Status = StatusHandoverPending
	case DecisionReject:
		if note == "" { return LeaveRequest{}, ErrNoteRequired }
		next.Status = StatusRejected
	default:
		return LeaveRequest{}, ErrUnknownDecision
	}
	// record reviewer and return next
}

func (req LeaveRequest) SubmitHandover(actor Employee, substituteID, workPlan string) (LeaveRequest, error) {
	if req.EmployeeID != actor.ID { return LeaveRequest{}, ErrForbidden }
	if req.Status != StatusHandoverPending { return LeaveRequest{}, ErrConflict }
	if strings.TrimSpace(substituteID) == "" || strings.TrimSpace(workPlan) == "" {
		return LeaveRequest{}, ErrHandoverRequired
	}
	next := req
	next.Status = StatusApproved
	next.SubstituteID = substituteID
	next.HandoverPlan = workPlan
	return next, nil
}
```

**Kriteria penerimaan:**

- Keputusan DecisionApprove mengubah status permintaan cuti ke StatusHandoverPending alih-alih langsung final APPROVED
- SubmitHandover hanya dapat dijalankan oleh karyawan pemilik permohonan ketika statusnya StatusHandoverPending
- SubmitHandover menghasilkan status StatusApproved dan menyimpan data substituteID serta handoverPlan

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Tambahkan method use case untuk mengisi rencana serah terima

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 92%

Bergantung pada: S1, S2, S3

Tambahkan method HandoverPlan pada struct Service yang mengambil data aktor dan permohonan dari Store, menjalankan domain method untuk melengkapi rencana serah terima, dan menyimpannya melalui Store.

**Alasan:** Sesuai checklist usecase.handler untuk C3, logika bisnis aplikasi diperlukan untuk mencatat rencana serah terima dan memfinalisasi cuti.

```go
type HandoverInput struct {
	SubstituteID string `json:"substituteId"`
	WorkPlan     string `json:"workPlan"`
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
	updated, err := req.SubmitHandover(employee, in.SubstituteID, in.WorkPlan)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, updated, domain.TraceApprove); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Method Service.SubmitHandover memanggil Store.Request dan memvalidasi aktor
- Menyimpan pembaruan status final setelah rencana serah terima valid ke Store
- Mengembalikan domain.LeaveRequest dengan status final StatusApproved

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Tambahkan HTTP handler endpoint untuk mengisi rencana serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 90%

Bergantung pada: S4, S5

Tambahkan route dan handler submitHandover di HTTP adapter untuk menerima input rencana serah terima (substituteId dan workPlan) dari Karyawan lalu memanggil use case Service.

**Alasan:** Sesuai checklist api.endpoint untuk C3, dibutuhkan endpoint API yang memvalidasi payload dan meneruskannya ke use case service.

```go
type handoverInput struct {
	SubstituteID string `json:"substituteId"`
	WorkPlan     string `json:"workPlan"`
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in handoverInput
	if !decode(w, r, &in) {
		return
	}
	if strings.TrimSpace(in.SubstituteID) == "" || strings.TrimSpace(in.WorkPlan) == "" {
		fail(w, r, domain.ErrHandoverRequired)
		return
	}
	updated, err := h.Service.SubmitHandover(r.Context(), actor(r), r.PathValue("id"), application.HandoverInput{
		SubstituteID: in.SubstituteID,
		WorkPlan:     in.WorkPlan,
	})
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

**Kriteria penerimaan:**

- Endpoint HTTP membaca request body yang berisi substituteId dan workPlan
- Menolak input yang kosong dengan respons error yang sesuai
- Memanggil Service.SubmitHandover dengan ID aktor dan ID permohonan yang tepat dan mengembalikan HTTP 200 saat berhasil

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)

### Frontend

#### S7. Buat komponen formulir rencana serah terima cuti

**CREATE** `frontend/features/leave/handover-plan-form.tsx` · `HandoverPlanForm` · disimpulkan · 95%

Bergantung pada: S6

Membuat komponen HandoverPlanForm yang memungkinkan karyawan mengisi rencana serah terima (siapa pengganti dan tugas yang diserahkan) untuk pengajuan cuti yang telah disetujui, sesuai pola pada formulir cuti yang sudah ada.

**Alasan:** Sesuai aktivitas C3 (LV-020 'Isi rencana serah terima'), karyawan harus dapat menyebutkan pihak pengganti dan rincian pekerjaan serah terima sebelum cuti menjadi final.

```tsx
import { useState, type FormEvent } from "react";
import { submitHandoverPlan } from "./leave-api";

interface HandoverPlanFormProps {
  requestId: string;
  actorId: string;
  onSubmitted: () => void;
}

/** LV-020 Isi rencana serah terima */
export function HandoverPlanForm({ requestId, actorId, onSubmitted }: HandoverPlanFormProps) {
  const [substituteId, setSubstituteId] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSending(true);
    try {
      await submitHandoverPlan(actorId, requestId, { substituteId, tasks });
      onSubmitted();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Rencana Serah Terima</h2>
      {error && <p className="leave-error">{error}</p>}
      <label>Pengganti
        <input required value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} />
      </label>
      <label>Pekerjaan yang Diserahkan
        <textarea required value={tasks} onChange={(e) => setTasks(e.target.value)} />
      </label>
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Simpan Rencana"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen HandoverPlanForm terdefinisi dan dapat di-render dengan input nama/id pengganti dan rincian tugas.
- Formulir memicu pengiriman data rencana serah terima dan memanggil callback onSubmitted saat berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S8. Tambahkan aturan penataan gaya untuk formulir rencana serah terima

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Menambahkan styling pelengkap di berkas leave.css untuk textarea dan elemen fieldserah terima agar serasi dengan kartu dan input formulir lainnya.

**Alasan:** Memenuhi checklist style.screen untuk aktivitas C3 agar tampilan formulir serah terima konsisten dengan desain form dan card cuti yang sudah ada.

```css
.leave-form textarea {
  width: 100%;
  min-height: 96px;
  padding: 8px 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
  color: var(--color-ink);
  font: inherit;
  resize: vertical;
}

.leave-form textarea:focus-visible {
  outline: 2px solid var(--color-accent);
  outline-offset: 1px;
}
```

**Kriteria penerimaan:**

- Textarea formulir di dalam .leave-form memiliki border, padding, warna, dan fokus visual yang sesuai dengan token desain pada globals.css dan leave.css.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S9. Perbarui pengujian TestReviewRecordsTheBranchTask untuk memverifikasi pencatatan branch review

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Menyesuaikan unit test TestReviewRecordsTheBranchTask di application service agar memverifikasi branch hasil review 'Disetujui' dan penolakan sesuai dengan perubahan C1 serta pencatatan trace event yang relevan.

**Alasan:** Analyst menetapkan penyesuaian TestReviewRecordsTheBranchTask untuk menguji percabangan keputusan review secara tepat berdasarkan kontrak domain dan store log.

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

- TestReviewRecordsTheBranchTask berhasil dijalankan tanpa kegagalan untuk keputusan approve dan reject
- Trace log pada store mencatat event branch review yang sesuai

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S10. Tambahkan skenario pengujian alur handover plan, pemeriksaan hak akses, dan penolakan pada TestErrorsMapToStatusAndCode

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan test case pada TestErrorsMapToStatusAndCode di handler HTTP untuk memeriksa validasi input rencana serah terima, otorisasi peran (karyawan pemilik vs manajer/aktor lain), dan jalur penolakan/kesalahan yang sesuai.

**Alasan:** Analyst menginstruksikan penambahan pengujian alur pengisian rencana serah terima, pemeriksaan izin aktor, serta penanganan error response sesuai kontrak HTTP.

```go
		{"manager submits handover", "POST", "/api/v1/leave-requests/" + id + "/handover", "e-budi", `{"replacementId":"e-dimas","notes":"Tasks handover"}`, http.StatusForbidden, "FORBIDDEN"},
		{"invalid handover payload", "POST", "/api/v1/leave-requests/" + id + "/handover", "e-rina", `{"notes":""}`, http.StatusBadRequest, "BAD_REQUEST"},
		{"unauthorized handover actor", "POST", "/api/v1/leave-requests/" + id + "/handover", "e-dimas", `{"replacementId":"e-budi","notes":"Tasks handover"}`, http.StatusForbidden, "FORBIDDEN"},
```

**Kriteria penerimaan:**

- Skenario pengisian serah terima oleh aktor tanpa izin menghasilkan HTTP 403 FORBIDDEN
- Payload rencana serah terima yang tidak lengkap menghasilkan HTTP 400 BAD_REQUEST
- Semua test case dalam TestErrorsMapToStatusAndCode lulus dengan assertion status code dan error code yang tepat

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan status baru yang memerlukan guard tambahan selain status yang sudah ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Pilihan keputusan UI sudah tersedia dan tidak memerlukan opsi baru untuk hasil yang sudah ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Endpoint API dan nilai keputusan (approve/reject) sudah mencakup kebutuhan ini.)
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

- Keputusan 'setujui' memetakan ke keputusan approve yang sudah ada di domain.
- Pengisian rencana serah terima dilakukan oleh karyawan yang mengajukan cuti setelah permohonan disetujui atasan.
- Rencana serah terima memerlukan informasi nama pengganti dan rincian pekerjaan.

## Risiko

- Apakah pengisian rencana serah terima memerlukan status transisi khusus (misalnya AWAITING_HANDOVER) sebelum APPROVED, atau cuti langsung beralih status saat disimpan?
- Apakah Karyawan pengganti (substitute) perlu melakukan konfirmasi persetujuan serah terima di BPMN sebelum status cuti menjadi final?
- Apakah ada batas waktu (SLA/expiry) untuk pengisian rencana serah terima oleh Karyawan setelah cuti disetujui oleh manajer?
- Apakah pilihan pegawai pengganti harus berupa select dropdown dari daftar karyawan atau teks bebas (perlu konfirmasi alur BPMN/spesifikasi).
- Format struktur payload rencana serah terima (nama field pengganti dan deskripsi pekerjaan) perlu dipastikan sinkron dengan kontrak API backend.
- Apakah pengisian rencana serah terima langsung mengubah status menjadi APPROVED atau membutuhkan verifikasi terpisah oleh pengganti sebelum status cuti final disetujui?
- Jika guard state tidak diperbarui dengan cermat, pengajuan cuti yang disetujui dapat langsung berpindah ke APPROVED tanpa melewati tahap pengisian rencana serah terima.

## Temuan reviewer lain

- **medium** (S7): Komponen formulir UI baru HandoverPlanForm pada S7 dibuat tetapi belum dijelaskan titik integrasi atau pemanggilannya (misalnya rute halaman atau integrasi pada daftar pengajuan cuti karyawan).

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandoverPlan`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 9 calls · 40285 tokens · 135 s
