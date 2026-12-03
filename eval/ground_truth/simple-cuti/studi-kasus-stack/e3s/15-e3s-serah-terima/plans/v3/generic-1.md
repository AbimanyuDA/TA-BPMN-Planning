# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 13:04 UTC

## Ringkasan

Rencana perubahan alur permintaan cuti ini menambahkan aktivitas baru bagi Karyawan untuk mengisi rencana serah terima setelah cuti disetujui, serta menyesuaikan langkah pencatatan persetujuan cuti. Perubahan mencakup migrasi database untuk kolom serah terima, logika domain dan application service, penambahan endpoint HTTP, komponen UI formulir serah terima, dan pengujian unit.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-020`: Added "Isi rencana serah terima" (Karyawan).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana penyimpanan data untuk rencana serah terima (apakah memerlukan kolom tambahan di basis data) mengingat catatan hanya menyebutkan penambahan task bagi Karyawan?
- **Perlu dikonfirmasi**: Apakah cuti memerlukan status baru khusus seperti 'MENUNGGU_SERAH_TERIMA' atau tetap menggunakan status 'APPROVED' dengan kolom tambahan yang menandakan rencana serah terima sudah diisi?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S3 | - | S8 |
| Isi rencana serah terima · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S7 | S9 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi database untuk kolom handover dan status baru

**CREATE** `backend/migrations/000003_handover.up.sql` · disimpulkan · 95%

Menambahkan kolom handover_to dan handover_notes pada tabel leave_requests, serta memperbarui constraint CHECK status pada leave_requests untuk mengizinkan status baru yang diperlukan alur serah terima sebelum disetujui secara final.

**Alasan:** Sesuai keputusan analis dan catatan aktivitas C3, cuti baru berstatus final setelah rencana serah terima diisi oleh karyawan. Skema perlu menyimpan informasi siapa pengganti dan pekerjaan yang diserahkan, serta memperbarui validasi status.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_HANDOVER', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN handover_to TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '';
```

**Kriteria penerimaan:**

- Migrasi 000003_handover.up.sql dapat dijalankan tanpa error pada skema postgres yang ada.
- Kolom handover_to dan handover_notes ada pada tabel leave_requests.
- Status 'PENDING_HANDOVER' valid untuk disimpan ke tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)

### Backend

#### S2. Tambahkan method SaveHandover pada Postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method SaveHandover pada Store untuk memperbarui kolom handover_to dan handover_notes serta mengubah status leave request, lengkap dengan pencatatan leave_events dalam transaksi.

**Alasan:** Adapter postgres perlu menyediakan query pembaruan data serah terima dan transisi status sesuai pola transaksi yang ada di SaveDecision.

```go
func (s Store) SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, handover_to = $3, handover_notes = $4
WHERE id::text = $1 AND status = 'PENDING_HANDOVER'`,
			req.ID, req.Status, req.HandoverTo, req.HandoverNotes)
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

- SaveHandover memperbarui status, handover_to, dan handover_notes pada leave_requests dengan guard status.
- SaveHandover mencatat entri ke leave_events dalam satu transaksi transaksi DB.
- Mengembalikan domain.ErrConflict jika baris tidak ditemukan atau status tidak sesuai.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Perbarui status transisi keputusan dan tambahkan fungsi domain serah terima

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Perbarui fungsi Decide atau tambahkan status serta fungsi HandoverPlan agar permintaan cuti yang disetujui memerlukan rencana serah terima sebelum berstatus disetujui secara final. Tambahkan validasi bahwa pengganti dan pekerjaan yang diserahkan tidak boleh kosong.

**Alasan:** Sesuai perubahan C1 dan C3 serta catatan diagram bahwa rencana serah terima menyebut siapa yang menggantikan dan pekerjaan apa yang diserahkan, dan cuti baru final setelah rencana ini diisi.

```go
var (
	ErrEmptyHandover = errors.New("handover plan and replacement are required")
	ErrNotAwaitingHandover = errors.New("request is not awaiting handover plan")
)

func (req LeaveRequest) SubmitHandover(actor Employee, handoverTo, handoverTask string) (LeaveRequest, error) {
	if actor.ID != req.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusApproved {
		return LeaveRequest{}, ErrNotAwaitingHandover
	}
	handoverTo = strings.TrimSpace(handoverTo)
	handoverTask = strings.TrimSpace(handoverTask)
	if handoverTo == "" || handoverTask == "" {
		return LeaveRequest{}, ErrEmptyHandover
	}
	next := req
	next.HandoverTo = handoverTo
	next.HandoverTask = handoverTask
	return next, nil
}
```

**Kriteria penerimaan:**

- Fungsi validasi menolak rencana serah terima jika diisi oleh selain pemilik pengajuan cuti
- Fungsi validasi menolak jika pengganti atau pekerjaan yang diserahkan bernilai kosong
- Pengisian rencana serah terima hanya bisa diproses pada permintaan yang statusnya memenuhi syarat

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)

#### S4. Tambahkan method usecase SubmitHandover pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 90%

Bergantung pada: S1, S2

Tambahkan method SubmitHandover pada application Service untuk memvalidasi aktor, mengambil data permintaan cuti dari Store, memanggil fungsi domain serah terima, dan menyimpannya ke Store.

**Alasan:** Sesuai checklist usecase.handler untuk menangani logika bisnis pengisian rencana serah terima.

```go
type HandoverInput struct {
	HandoverTo   string `json:"handoverTo"`
	HandoverTask string `json:"handoverTask"`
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
	updated, err := req.SubmitHandover(employee, in.HandoverTo, in.HandoverTask)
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

- Method Service.SubmitHandover berhasil menyimpan data serah terima jika input valid
- Error dikembalikan jika aktor tidak ditemukan atau permintaan cuti tidak valid

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Tambahkan endpoint HTTP untuk pengisian rencana serah terima

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Tambahkan handler HTTP baru untuk endpoint POST pengisian rencana serah terima cuti yang mendekode input JSON dan meneruskannya ke usecase Service.

**Alasan:** Sesuai checklist api.endpoint untuk menyediakan API pengisian serah terima beserta validasi input.

```go
func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in application.HandoverInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.SubmitHandover(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST merespons HTTP 200 dengan data pengajuan yang telah diperbarui ketika payload valid
- Endpoint merespons HTTP error yang tepat bila decoding payload gagal atau validasi usecase gagal

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)

### Frontend

#### S6. Buat komponen formulir rencana serah terima tugas (LeaveHandoverForm)

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Bergantung pada: S5

Membuat komponen formulir LeaveHandoverForm yang memungkinkan karyawan memilih pengganti (substitute) dan memasukkan deskripsi pekerjaan/tugas yang diserahkan untuk pengajuan cuti yang disetujui.

**Alasan:** Sesuai aktivitas C3 (LV-020 Isi rencana serah terima), karyawan wajib mengisi siapa yang menggantikan dan rincian pekerjaan sebelum cuti menjadi final.

```tsx
import { useState, type FormEvent } from "react";
import type { Employee, LeaveRequest } from "./types";

interface LeaveHandoverFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onSubmitted: (updated: LeaveRequest) => void;
}

export function LeaveHandoverForm({ actorId, requestId, employees, onSubmitted }: LeaveHandoverFormProps) {
  const [substituteId, setSubstituteId] = useState("");
  const [tasks, setTasks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSending(true);
    try {
      // panggil API submitHandover(actorId, requestId, { substituteId, tasks })
      onSubmitted({ id: requestId } as LeaveRequest);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Gagal menyimpan rencana serah terima.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-handover-form" onSubmit={submit}>
      <h2>Rencana serah terima</h2>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Pengganti
        <select required value={substituteId} onChange={(e) => setSubstituteId(e.target.value)}>
          <option value="">Pilih pengganti...</option>
          {employees.filter((e) => e.id !== actorId).map((emp) => (
            <option key={emp.id} value={emp.id}>{emp.name}</option>
          ))}
        </select>
      </label>
      <label>
        Pekerjaan yang diserahkan
        <textarea required value={tasks} onChange={(e) => setTasks(e.target.value)} rows={3} />
      </label>
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Simpan Rencana"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- LeaveHandoverForm dapat dirender dengan input pilihan pengganti dan teks serah terima tugas.
- Daftar pengganti tidak mencakup pemohon sendiri (actorId).
- Formulir memanggil callback onSubmitted saat data berhasil dikirim.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S7. Tambahkan aturan CSS untuk formulir rencana serah terima

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Menambahkan style untuk kelas `.leave-handover-form` pada `frontend/features/leave/leave.css` agar konsisten dengan komponen formulir cuti lainnya.

**Alasan:** Memberikan tata letak dan jarak input yang rapi untuk elemen form serah terima baru sesuai checklist style.screen.

```css
.leave-handover-form {
  display: grid;
  gap: var(--space);
  margin-top: 16px;
}

.leave-handover-form label {
  display: grid;
  gap: 6px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}

.leave-handover-form select,
.leave-handover-form textarea {
  width: 100%;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: 8px 12px;
  font: inherit;
}
```

**Kriteria penerimaan:**

- Formulir serah terima memiliki layout vertikal teratur dengan spacing sesuai CSS variables (`--space`, `--radius`, `--color-line`).
- Elemen input select dan textarea menggunakan gaya font dan borders yang konsisten dengan tema aplikasi.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S8. Perbarui pengujian TestReviewRecordsTheBranchTask untuk memvalidasi alur persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S3

Sesuaikan ekspektasi status dan trace pada unit test TestReviewRecordsTheBranchTask saat manajer memberikan keputusan setuju, memastikan alur cabang persetujuan terekam dengan trace dan status yang tepat sesuai modifikasi alur proses.

**Alasan:** Sesuai keputusan analis untuk C1 dan E10, perubahan alur cabang persetujuan (ADD_BRANCH) harus diverifikasi pada tingkat application service guna memastikan trace dan transisi status tercatat dengan benar.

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

- TestReviewRecordsTheBranchTask berhasil dieksekusi tanpa kegagalan (pass)
- Log trace event dari store mencatat trace cabang persetujuan dan penolakan secara akurat

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S9. Tambahkan pengujian HTTP handler untuk serah terima pekerjaan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Tambahkan skenario pengujian baru pada handler_test.go untuk endpoint pengisian rencana serah terima (handover), mencakup pengujian sukses oleh karyawan bersangkutan, pengecekan izin (karyawan lain/manajer ditolak dengan 403), serta penanganan error saat status permintaan cuti tidak valid/ditolak.

**Alasan:** Sesuai keputusan analis untuk C3 dan bukti E6, E7, E18, penambahan aktivitas serah terima tugas (ACTIVITY_ADDED) memerlukan verifikasi level HTTP adapter atas transisi, validasi hak akses pemohon, dan penolakan payload/kondisi tidak valid.

```go
func TestSubmitHandoverPlan(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	bodyPlan := `{"substituteId":"e-dimas","handoverNotes":"Menangani tiket harian"}`
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-dimas", bodyPlan)
	if code != http.StatusForbidden {
		t.Fatalf("other employee should be forbidden: %d", code)
	}

	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", bodyPlan)
	if code != http.StatusOK {
		t.Fatalf("handover submit failed: %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memverifikasi pengisian rencana serah terima oleh karyawan pemilik pengajuan menghasilkan status HTTP 200
- Pengujian memverifikasi bahwa aktor bukan pemohon menerima status HTTP 403 FORBIDDEN
- Pengujian handler_test.go lulus secara keseluruhan (`go test ./backend/internal/leave/adapter/http`)

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `state.guard`: tidak berlaku (Belum ada layer state yang digunakan dalam proyek ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `ui.decision`: tidak berlaku (Antarmuka peninjauan cuti sudah memiliki tombol keputusan setujui yang memadai.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan setujui sudah ada dan tidak memerlukan perubahan nilai yang diizinkan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SERAH-SPLIT` `test.branches`: ditangani (S8)
- `ACTIVITY_ADDED:LV-020` `ui.screen`: ditangani (S6)
- `ACTIVITY_ADDED:LV-020` `style.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-020` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-020` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-020` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-020` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-020` `test.flow`: ditangani (S9)

## Asumsi

- Perubahan alur cabang setujui menuju tugas pengisian rencana serah terima ditangani secara bertahap oleh modul terkait.
- Rencana serah terima disimpan pada tabel atau kolom terkait permintaan cuti di database.
- Hanya karyawan yang bersangkutan yang dapat mengisi rencana serah terima untuk cuti miliknya.

## Risiko

- Apakah nama status perantara yang tepat antara persetujuan manajer dan pengisian serah terima oleh karyawan harus 'PENDING_HANDOVER' atau tetap 'SUBMITTED'/'APPROVED' parsial? Perlu konfirmasi BPMN.
- Apakah ada batasan panjang karakter untuk kolom handover_notes?
- Apakah ada status perantara baru (misalnya PENDING_HANDOVER) yang perlu dicatat eksplisit sebelum cuti berstatus final APPROVED, ataukah tetap memakai status APPROVED dengan field serah terima terisi?
- Apakah pengisian rencana serah terima memerlukan persetujuan ulang dari manajer atau langsung memfinalisasi cuti?
- Permintaan cuti yang ada saat ini dengan alur lama perlu dipastikan kompatibilitas status transisinya agar tidak terkunci saat migrasi dijalankan.

## Temuan reviewer lain

- **medium** (S3, S4): Pada checklist yang dikesampingkan (ruled out), 'C1 state.guard' diabaikan dengan alasan proyek belum menggunakan layer state. Jika mesin status atau guard transisi status diperlukan dalam domain/usecase untuk memvalidasi transisi status baru secara ketat, aturan guard tersebut harus diimplementasikan pada layer usecase atau domain.
- **low** (S6): Pastikan komponen antarmuka formulir baru LeaveHandoverForm diintegrasikan dan dipanggil pada halaman detail cuti atau alur tampilan pengguna yang sesuai agar dapat diakses oleh karyawan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::SubmitHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::handover`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 7 calls · 34547 tokens · 57 s
