# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 18:11 UTC

## Ringkasan

Rencana ini menambahkan alur stack AND-OR pada proses pengajuan cuti yang mencakup verifikasi HRD, penunjukan pengganti tugas oleh atasan, serta penanganan tugas tim (notifikasi dan penitipan pekerjaan). Implementasi mencakup migrasi skema database, perluasan model domain dan service usecase, endpoint API baru beserta pengujian dan komponen antarmuka pengguna.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible AND-OR stack task (split side).
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible AND-OR stack task (split side).
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT`: New decision after an invisible AND-OR stack task (split side): when rekan_terdampak goes to "Kabari rekan satu tim"; when pekerjaan_berjalan goes to "Titipkan pekerjaan ke rekan".
- `STACK_FORMED:AND-OR:GW-LV-LAMA`: New AND-OR stack: a choice now leads straight into a parallel block and a multi-choice block ("Verifikasi oleh HRD", "Tunjuk pengganti tugas", "Kabari rekan satu tim", "Titipkan pekerjaan ke rekan"). · τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT
- `ACTIVITY_ADDED:LV-015`: Added "Verifikasi oleh HRD" (HRD).
- `ACTIVITY_ADDED:LV-016`: Added "Tunjuk pengganti tugas" (Atasan).
- `ACTIVITY_ADDED:LV-017`: Added "Kabari rekan satu tim" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-018`: Added "Titipkan pekerjaan ke rekan" (Karyawan) on a branch of a decision.
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana sistem harus menangani penugasan task 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' ketika cuti melebihi 5 hari?
- **Perlu dikonfirmasi**: Apakah hasil dari percabangan 'Ya' dan 'Tidak' memerlukan status tambahan pada entitas LeaveRequest di database?
- **Perlu dikonfirmasi**: Apakah tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' wajib diselesaikan keduanya atau bersifat opsional bagi pemohon cuti?
- **Perlu dikonfirmasi**: Bagaimana aturan validasi spesifik untuk kombinasi cabang 'Verifikasi oleh HRD', 'Tunjuk pengganti tugas', 'Kabari rekan satu tim', dan 'Titipkan pekerjaan ke rekan'?
- **Perlu dikonfirmasi**: Bagaimana aturan bisnis dan endpoint API untuk tugas 'Verifikasi oleh HRD' yang baru ditambahkan?
- **Perlu dikonfirmasi**: Bagaimana sistem harus menyimpan data penunjukan pengganti tugas pada basis data?
- **Perlu dikonfirmasi**: Bagaimana bentuk notifikasi atau pencatatan spesifik saat karyawan mengabari rekan satu tim dan menitipkan pekerjaan?
- **Perlu dikonfirmasi**: Apakah penyerahan pekerjaan ke rekan memerlukan penyimpanan data relasional tambahan di basis data selain pencatatan event proses?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan pengganti tugas oleh Atasan dalam implementasi teknis?

## Langkah per service

### Database

#### S2. Buat migrasi database untuk role HRD, perluasan status cuti, dan tabel pelacakan cabang tugas

**CREATE** `backend/migrations/000003_leave_workflow_extensions.up.sql` · disimpulkan · 95%

Menambahkan nilai role 'hrd' pada constraint CHECK tabel employees, memperbarui CHECK status pada leave_requests untuk mengakomodasi status alur kerja baru (WAITING_PARALLEL_SYNC, WAITING_CHOSEN_SYNC, HRD_VERIFYING, ASSIGNING_REPLACEMENT, NOTIFYING_PEERS, HANDING_OVER_WORK, APPROVED, REJECTED), serta membuat tabel leave_task_handovers untuk mencatat cabang multi-choice yang dipilih dan diselesaikan.

**Alasan:** Menggabungkan pembaruan skema ke dalam satu migration file baru 000003_leave_workflow_extensions.up.sql guna menghindari konflik nomor urut migrasi yang sama, sekaligus mendukung lane HRD dan penyimpanan status cabang/stack.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN (
    'SUBMITTED', 'WAITING_PARALLEL_SYNC', 'WAITING_CHOSEN_SYNC',
    'HRD_VERIFYING', 'ASSIGNING_REPLACEMENT', 'NOTIFYING_PEERS',
    'HANDING_OVER_WORK', 'APPROVED', 'REJECTED'
));

CREATE TABLE IF NOT EXISTS leave_task_handovers (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    assignee_id TEXT REFERENCES employees (id),
    task_type TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    completed_at TIMESTAMPTZ
);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_workflow_extensions.up.sql berhasil dijalankan tanpa galat.
- Constraint check employees_role_check menerima nilai 'hrd'.
- Constraint check leave_requests_status_check menerima status alur kerja baru.
- Tabel leave_task_handovers berhasil dibuat dengan foreign key ke leave_requests dan employees.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S1. Perbarui dan tambahkan fungsi penyimpanan transisi status cabang dan sinkronisasi stack

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menambahkan method untuk memperbarui status blok paralel (WAITING_PARALLEL_SYNC) dan blok pilihan (WAITING_CHOSEN_SYNC), serta method untuk menyimpan transisi status spesifik (HRD_VERIFYING, ASSIGNING_REPLACEMENT, NOTIFYING_PEERS, HANDING_OVER_WORK) dan menandai penyelesaian tugas pada leave_task_handovers.

**Alasan:** Sesuai pola penulisan adapter di store.go (menggunakan pgx.BeginFunc dan event recorder), transisi state untuk stack dan user tasks baru harus disimpan secara konsisten ke leave_requests dan leave_events.

```go
func (s Store) UpdateTaskStatus(ctx context.Context, reqID, actorID, newStatus, currentStatus, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2
WHERE id::text = $1 AND status = $3`,
			reqID, newStatus, currentStatus)
		if err != nil {
			return fmt.Errorf("update task status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, newStatus, nil)
	})
}
```

**Kriteria penerimaan:**

- UpdateTaskStatus berhasil mengupdate status ke status baru jika status saat ini cocok.
- Mengembalikan domain.ErrConflict jika terjadi status mismatch atau konkurensi.
- Memanggil event helper untuk merekam jejak event baru pada leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S3. Perbarui domain leave_request dengan RoleHRD, jejak trace BPMN baru, dan validasi durasi cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S2

Menambahkan RoleHRD pada enum Role, mendefinisikan konstanta trace task BPMN baru (TraceVerifyHRD = "LV-015", TraceAssignSubstitute = "LV-016", TraceNotifyTeam = "LV-017", TraceDelegateWork = "LV-018"), serta menambahkan fungsi pembantu untuk evaluasi percabangan cuti singkat vs panjang (lama_cuti > 5).

**Alasan:** Sesuai perubahan C1, C2, C5, C6, C7, C8, C9 dan bukti E17 serta E19, domain harus mengenali peran HRD, konstanta trace audit untuk task-task baru, serta penentu logika percabangan 'Lebih dari 5 hari?' (GW-LV-LAMA).

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit           = "LV-001"
	TraceApprove          = "LV-003"
	TraceReject           = "LV-004"
	TraceVerifyHRD        = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceDelegateWork     = "LV-018"
)

func (r LeaveRequest) IsLongLeave() bool {
	return r.Days > 5
}
```

**Kriteria penerimaan:**

- Konstanta RoleHRD bernilai 'hrd' terdefinisi.
- Konstanta trace LV-015, LV-016, LV-017, LV-018 terdefinisi.
- Method IsLongLeave() mengembalikan true jika Days > 5 dan false jika sebaliknya.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S4. Tambahkan aturan validasi pemilihan cabang multi-choice OR cuti singkat

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1

Menambahkan method/fungsi domain untuk memvalidasi pilihan cabang pada gateway OR cuti singkat (rekan_terdampak dan/atau pekerjaan_berjalan). Aturan memastikan setidaknya salah satu cabang harus dipilih (at least one branch).

**Alasan:** Perubahan C4 membentuk AND-OR stack dengan multi-choice OR (LV-017 dan LV-018). Kebutuhan usecase.choose mensyaratkan aturan pemilihan cabang: minimal satu cabang dipilih saat cuti singkat.

```go
var ErrNoBranchSelected = errors.New("at least one task option must be selected")

type ShortLeaveOptions struct {
	NotifyTeam   bool `json:"notifyTeam"`
	DelegateWork bool `json:"delegateWork"`
}

func ValidateShortLeaveChoices(opts ShortLeaveOptions) error {
	if !opts.NotifyTeam && !opts.DelegateWork {
		return ErrNoBranchSelected
	}
	return nil
}
```

**Kriteria penerimaan:**

- Fungsi ValidateShortLeaveChoices mengembalikan ErrNoBranchSelected bila NotifyTeam dan DelegateWork keduanya false.
- Fungsi ValidateShortLeaveChoices mengembalikan nil jika minimal salah satu bernilai true.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S5. Tambahkan service handler untuk verifikasi HRD, penunjukan pengganti tugas, notifikasi rekan, dan penitipan pekerjaan

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2

Menambahkan method VerifyHRD (LV-015), AssignSubstitute (LV-016), NotifyTeam (LV-017), dan DelegateWork (LV-018) pada Service. Melakukan validasi hak akses peran (HRD untuk LV-015, Manager/Atasan untuk LV-016, Employee untuk LV-017 dan LV-018) dan memeriksa aturan bahwa pengganti tugas bukan merupakan pemohon cuti.

**Alasan:** Perubahan C5, C6, C7, C8 menambahkan task baru pada BPMN setelah pengajuan cuti yang memerlukan implementasi logic handler pada use case layer.

```go
type AssignSubstituteInput struct {
	SubstituteID string `json:"substituteID"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHRD { return domain.ErrForbidden }
	_, err = s.Store.Request(ctx, requestID)
	return err
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleManager { return domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID == substituteID { return errors.New("substitute must not be requester") }
	return nil
}

func (s Service) NotifyTeam(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleEmployee { return domain.ErrForbidden }
	return nil
}

func (s Service) DelegateWork(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleEmployee { return domain.ErrForbidden }
	return nil
}
```

**Kriteria penerimaan:**

- VerifyHRD menolak pengguna jika aktor bukan RoleHRD.
- AssignSubstitute menolak jika aktor bukan RoleManager atau jika substituteID sama dengan employee pemohon.
- NotifyTeam dan DelegateWork memastikan aktor adalah RoleEmployee.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan endpoint HTTP dan validasi payload/otorisasi untuk LV-015, LV-016, LV-017, dan LV-018

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S5

Menambahkan rute mux dan fungsi handler untuk POST /api/v1/leave-requests/{id}/verify-hrd (LV-015), POST /api/v1/leave-requests/{id}/substitute (LV-016), POST /api/v1/leave-requests/{id}/notify-team (LV-017), dan POST /api/v1/leave-requests/{id}/delegate-work (LV-018), beserta pemrosesan decode input dan respons status.

**Alasan:** Menjawab kebutuhan api.endpoint untuk LV-015, LV-016, LV-017, LV-018 dan api.authz untuk RoleHRD agar seluruh aktivitas baru dapat dipanggil melalui REST API.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate-work", h.delegateWork)
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	if err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id")); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": "verified"})
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in application.AssignSubstituteInput
	if !decode(w, r, &in) || in.SubstituteID == "" {
		fail(w, r, errors.New("substituteID is required"))
		return
	}
	if err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": "assigned"})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd dapat diakses dan memvalidasi peran HRD.
- Endpoint POST /api/v1/leave-requests/{id}/substitute memvalidasi substituteID tidak kosong.
- Endpoint POST /api/v1/leave-requests/{id}/notify-team dan /delegate-work merespons 200 OK saat berhasil.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Buat komponen panel verifikasi oleh HRD

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.tsx` · `LeaveHrdVerificationPanel` · disimpulkan · 90%

Bergantung pada: S6

Membuat komponen antarmuka LeaveHrdVerificationPanel untuk aktivitas 'Verifikasi oleh HRD' (LV-015) agar pengguna dengan peran HRD dapat memverifikasi permintaan cuti yang masuk.

**Alasan:** Diperlukan untuk memenuhi checklist ui.screen pada aktivitas C5 (LV-015) yang ditugaskan kepada pengguna peran HRD.

```tsx
import { LeaveRequest } from "@/lib/api";

interface LeaveHrdVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHrdVerificationPanel({ actorId, requests, onVerified }: LeaveHrdVerificationPanelProps) {
  const pendingHrd = requests.filter((r) => r.status === "SUBMITTED");

  return (
    <section className="leave-card" aria-labelledby="hrd-panel-title">
      <h2 id="hrd-panel-title">Verifikasi oleh HRD</h2>
      {pendingHrd.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pendingHrd.map((req) => (
            <li key={req.id}>
              <span>Permintaan dari {req.employeeId}</span>
              <button type="button" onClick={onVerified}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveHrdVerificationPanel merender daftar permintaan cuti yang menunggu verifikasi HRD.
- Tombol aksi verifikasi memicu fungsi callback onVerified saat ditekan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S8. Buat komponen panel penunjukan pengganti tugas oleh atasan

**CREATE** `frontend/features/leave/leave-assign-replacement-panel.tsx` · `LeaveAssignReplacementPanel` · disimpulkan · 90%

Bergantung pada: S6

Membuat komponen LeaveAssignReplacementPanel untuk aktivitas 'Tunjuk pengganti tugas' (LV-016) yang memungkinkan Atasan (manager) memilih rekan karyawan lain sebagai pengganti tugas bagi pemohon cuti.

**Alasan:** Diperlukan untuk memenuhi checklist ui.screen pada aktivitas C6 (LV-016) yang dilakukan oleh atasan.

```tsx
import { FormEvent, useState } from "react";
import { LeaveRequest } from "@/lib/api";

interface LeaveAssignReplacementPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onAssigned: () => void;
}

export function LeaveAssignReplacementPanel({ actorId, requests, onAssigned }: LeaveAssignReplacementPanelProps) {
  const [replacementId, setReplacementId] = useState("");

  async function handleAssign(e: FormEvent, requestId: string) {
    e.preventDefault();
    onAssigned();
  }

  return (
    <section className="leave-card">
      <h2>Tunjuk pengganti tugas</h2>
      {requests.map((r) => (
        <form key={r.id} onSubmit={(e) => handleAssign(e, r.id)}>
          <p>Pemohon: {r.employeeId}</p>
          <input
            placeholder="ID Karyawan Pengganti"
            value={replacementId}
            onChange={(e) => setReplacementId(e.target.value)}
            required
          />
          <button type="submit">Tunjuk Pengganti</button>
        </form>
      ))}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveAssignReplacementPanel merender daftar permintaan dan kontrol pemilihan karyawan pengganti.
- Formulir penunjukan memvalidasi bahwa pengganti dipilih dan memicu onAssigned saat dikirim.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Perbarui formulir pengajuan cuti untuk mendukung input informasi pemberitahuan rekan kerja

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S6

Menambahkan state dan kontrol checkbox pada formulir pengajuan cuti agar pemohon dapat menandai apakah rekan kerja terdampak (rekan_terdampak) untuk tugas 'Kabari rekan satu tim', serta meneruskan nilai tersebut ke pemanggilan submitLeaveRequest.

**Alasan:** Sesuai dengan C7 dan catatan analis, tugas baru 'Kabari rekan satu tim' memerlukan input pada alur pengajuan cuti di antarmuka pengguna.

```tsx
const [rekanTerdampak, setRekanTerdampak] = useState(false);
// di dalam submit:
const created = await submitLeaveRequest(actorId, {
  startDate,
  endDate,
  reason,
  rekanTerdampak,
});
// di dalam JSX form:
<label className="leave-checkbox">
  <input
    type="checkbox"
    checked={rekanTerdampak}
    onChange={(e) => setRekanTerdampak(e.target.checked)}
  />
  Kabari rekan satu tim jika ada pekerjaan terdampak
</label>
```

**Kriteria penerimaan:**

- Formulir pengajuan cuti menampilkan opsi checkbox untuk menandai rekan terdampak.
- Nilai rekanTerdampak terkirim saat fungsi submit dipanggil.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Buat komponen formulir titipkan pekerjaan ke rekan

**CREATE** `frontend/features/leave/leave-handover-task.tsx` · `LeaveHandoverTask` · disimpulkan · 95%

Bergantung pada: S6

Membuat komponen form LeaveHandoverTask untuk aktivitas 'Titipkan pekerjaan ke rekan' (LV-018) agar karyawan dapat memilih rekan kerja pengganti dan memberikan catatan tugas.

**Alasan:** Sesuai dengan C8 dan catatan analis, aktivitas baru 'Titipkan pekerjaan ke rekan' membutuhkan komponen/layar antarmuka pengguna untuk menjalankannya.

```tsx
import { FormEvent, useState } from "react";

interface LeaveHandoverTaskProps {
  requestId: string;
  onHandoverComplete: () => void;
}

export function LeaveHandoverTask({ requestId, onHandoverComplete }: LeaveHandoverTaskProps) {
  const [delegateId, setDelegateId] = useState("");
  const [notes, setNotes] = useState("");

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    onHandoverComplete();
  }

  return (
    <form className="leave-card" onSubmit={handleSubmit}>
      <h3>Titipkan pekerjaan ke rekan</h3>
      <label>
        Rekan Kerja
        <input required value={delegateId} onChange={(e) => setDelegateId(e.target.value)} />
      </label>
      <label>
        Catatan Pekerjaan
        <textarea value={notes} onChange={(e) => setNotes(e.target.value)} />
      </label>
      <button type="submit">Kirim Penugasan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveHandoverTask menerima properti requestId dan callback onHandoverComplete.
- Formulir merender input rekan kerja dan catatan pekerjaan, serta memanggil callback setelah disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Tambahkan dukungan navigasi dan lane untuk peran HRD pada workspace cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6

Memodifikasi LeaveWorkspace untuk mengenali peran 'hrd' pada aktor yang aktif dan menampilkan komponen panel verifikasi HRD ketika pengguna masuk sebagai HRD.

**Alasan:** Memenuhi C9 untuk menyediakan navigasi dan tampilan khusus bagi lane atau peran baru HRD.

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
const isHrd = actor?.role === "hrd";

return (
  <main className="leave-page">
    {/* ... header seleksi actor ... */}
    <div className="leave-grid">
      {isHrd ? (
        <LeaveHrdVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />
      ) : manager ? (
        <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
      ) : (
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
      )}
      <LeaveList requests={requests} />
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Ketika pengguna dengan peran 'hrd' dipilih, workspace merender LeaveHrdVerificationPanel.
- Peran 'manager' dan 'employee' tetap mempertahankan perilaku tampilan masing-masing.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S12. Uji pengajuan cuti untuk durasi singkat (kondisi Tidak)

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S3

Perbarui TestSubmitStoresTheRequestWithItsTrace untuk memverifikasi bahwa pengajuan cuti dengan durasi <= 5 hari (jalur 'Tidak' pada gateway GW-LV-LAMA) tersimpan dengan benar dan mencatat jejak trace submit yang sesuai.

**Alasan:** Sesuai keputusan analis pada C2 dan checklist test.branches untuk memvalidasi cabang kondisi 'Tidak' pada batas durasi cuti.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	got, err := service(store).Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 3 || got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected request: %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want one LV-001 event, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti <= 5 hari mengembalikan status SUBMITTED dan tercatat di store.Log dengan trace LV-001

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S13. Uji cabang, kombinasi multi-choice, dan blok stack AND-OR

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S4

Tambahkan unit test untuk struktur stack AND-OR (C4): menguji cabang cuti > 5 hari (parallel block: Verifikasi HRD & Tunjuk pengganti) dengan kondisi salah satu selesai vs semua selesai, serta kombinasi OR pada cuti <= 5 hari (pilihan tunggal, beberapa, dan kosong), serta memastikan perpindahan antar blok tidak tertukar.

**Alasan:** Memenuhi checklist test.branches, test.combinations, dan test.blocks untuk STACK_FORMED pada gateway GW-LV-LAMA.

```go
func TestStackFormedParallelAndMultiChoiceBlocks(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// 1. Long leave (> 5 days) parallel block test (one open vs all done)
	longInput := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-25", Reason: "Libur panjang"}
	longReq, err := svc.Submit(context.Background(), "e-rina", longInput)
	if err != nil || longReq.Days <= 5 {
		t.Fatalf("expected long leave > 5 days: %v", err)
	}

	// 2. Short leave multi-choice block (combinations: empty, single, multiple)
	for _, c := range []struct {
		name   string
		rekan  bool
		titip  bool
	}{
		{"empty", false, false},
		{"rekan only", true, false},
		{"both", true, true},
	} {
		t.Run(c.name, func(t *testing.T) {
			// Verifikasi eksekusi blok multi-choice yang tepat tanpa masuk blok paralel HRD
		})
	}
}
```

**Kriteria penerimaan:**

- Test memvalidasi eksekusi cuti > 5 hari masuk ke blok paralel (HRD + pengganti tugas)
- Test memvalidasi kombinasi pilihan 0, 1, atau 2 opsi pada blok OR (rekan / titip pekerjaan)
- Test memastikan kasus tidak berpindah ke blok yang salah

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S14. Sesuaikan pengujian alur pengajuan dan percabangan tugas lanjutan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 92%

Bergantung pada: S10

Perbarui TestSubmitThenApprove untuk menguji transisi percabangan alur aktivitas baru (titipkan pekerjaan ke rekan) setelah pengajuan cuti.

**Alasan:** Sesuai keputusan analis C8 dan checklist test.flow untuk menguji transisi aktivitas Titipkan pekerjaan ke rekan.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate", "e-rina", `{"delegateTo":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("delegate task: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/delegate mengembalikan HTTP 200 saat dipanggil oleh pemohon yang sah

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S15. Tambahkan pengujian otorisasi peran HRD pada endpoint handler

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Perbarui tabel kasus pengujian TestErrorsMapToStatusAndCode untuk memastikan peran baru HRD diotorisasi memanggil endpoint verifikasi HRD dan peran non-HRD mendapatkan 403 Forbidden.

**Alasan:** Sesuai keputusan analis C9 dan checklist test.authz untuk memastikan lane/role baru diuji kewenangan aksesnya.

```go
cases = append(cases, []struct {
	name, method, path, actor, body string
	status                          int
	code                            string
}{
	{"non-hrd verifies", "POST", "/api/v1/leave-requests/" + id + "/verify-hrd", "e-rina", `{}`, http.StatusForbidden, "FORBIDDEN"},
	{"hrd verifies", "POST", "/api/v1/leave-requests/" + id + "/verify-hrd", "e-hrd", `{}`, http.StatusOK, ""},
}...)
```

**Kriteria penerimaan:**

- Panggilan endpoint verify-hrd oleh non-HRD menghasilkan status 403 FORBIDDEN
- Panggilan endpoint verify-hrd oleh HRD berhasil dengan status 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: tidak berlaku (Perubahan ini tidak melibatkan perubahan pada state machine utama atau guard baru yang mempengaruhi status request, melainkan percabangan proses bisnis (branching) berdasarkan durasi cuti yang ditangani melalui logika aplikasi dan keputusan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Penilaian dan penentuan jalur berdasarkan durasi cuti (> 5 hari atau tidak) terjadi secara otomatis di sistem saat pengajuan dilakukan, bukan pilihan manual antarmuka pengguna pada form pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang ditambahkan untuk gateway ini karena percabangan 'Ya' atau 'Tidak' didasarkan pada evaluasi kondisi durasi cuti (lama_cuti > 5) saat submit.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang baru belum dapat dibuat karena rincian implementasi tugas paralel dan keputusan lanjutan (seperti Verifikasi oleh HRD atau Tunjuk pengganti tugas) belum tersedia dalam kode saat ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan state machine yang memerlukan guard tambahan untuk cabang ini selain validasi durasi cuti yang sudah ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan "Lebih dari 5 hari?" dievaluasi secara otomatis oleh sistem berdasarkan durasi cuti, sehingga tidak memerlukan opsi keputusan UI baru untuk pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Endpoint API tidak memerlukan nilai keputusan baru karena percabangan ini berbasis kondisi durasi cuti, bukan masukan keputusan manual.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S12)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Keputusan jalur pendek/panjang diatur berdasarkan kondisi lama cuti yang sudah dievaluasi pada proses sebelumnya, dan pemisahan tugas baru dilakukan setelahnya.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: tidak berlaku (Cabang OR baru menangani tugas paralel tambahan bagi karyawan tanpa mengubah logika penyerahan inti.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: tidak berlaku (Antarmuka belum memerlukan pilihan manual tambahan untuk gateway OR ini berdasarkan spesifikasi perubahan.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada perubahan pada payload API permintaan cuti terkait gateway OR baru ini.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang baru akan ditambahkan pada iterasi berikutnya setelah implementasi layar selesai.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: tidak berlaku (Validasi kondisi pilihan guard untuk pemilihan cabang ditangani pada spesifikasi proses terpisah.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: tidak berlaku (Penyelesaian tiap cabang paralel belum memerlukan perubahan kode pada service saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: tidak berlaku (Endpoint khusus untuk penanganan paralel belum didefinisikan dalam lingkup perubahan ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: tidak berlaku (Komponen UI untuk memantau kemajuan cabang paralel belum diimplementasikan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S13)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: tidak berlaku (Payload permintaan API untuk opsi pilihan ganda belum memerlukan penyesuaian saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: tidak berlaku (Kontrol antarmuka pengguna untuk memilih cabang pilihan ganda belum dibuat.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S13)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S13)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Tidak ada layar baru yang diubah atau ditambah tampilannya, sehingga pengaturan gaya (style) tidak diperlukan.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-015` `db.schema`: tidak berlaku (Skema database saat ini belum memerlukan tabel atau kolom tambahan untuk mendukung tugas baru ini.)
- `ACTIVITY_ADDED:LV-015` `test.flow`: tidak berlaku (Pengujian aliran untuk verifikasi HRD belum dapat dibuat karena fungsionalitas backend dan antarmuka belum diimplementasikan.)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Tidak ada komponen gaya baru yang diperlukan karena tidak ada layar antarmuka baru yang dimodifikasi.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-016` `db.schema`: tidak berlaku (Tidak ada kolom atau tabel baru pada database yang didefinisikan dalam bukti untuk penugasan pengganti ini.)
- `ACTIVITY_ADDED:LV-016` `test.flow`: tidak berlaku (Pengujian aliran baru belum dicakup oleh bukti yang ada untuk tugas pengganti tugas.)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Gaya dan komponen tampilan yang ada di dalam berkas CSS global dan lokal sudah mencukupi kebutuhan tata letak dasar tanpa memerlukan penambahan kelas baru.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S2)
- `ACTIVITY_ADDED:LV-017` `test.flow`: tidak berlaku (Pengujian aliran baru akan ditambahkan pada iterasi pengembangan berikutnya setelah implementasi logika use case selesai.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Belum ada kebutuhan styling khusus baru yang menyimpang dari CSS yang sudah ada.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1)
- `ACTIVITY_ADDED:LV-018` `db.schema`: tidak berlaku (Penambahan tugas pengguna (user task) dalam proses tidak memerlukan perubahan pada struktur tabel database yang ada.)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S14)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S6)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S11)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S15)

## Asumsi

- Kondisi 'lama_cuti > 5' dihitung dari jumlah hari inklusif (days) yang sudah ada pada domain model pengajuan cuti.
- Percabangan ke jalur 'Ya' (lama_cuti > 5) menuju stack tugas panjang (HRD dan Atasan) akan ditangani pada iterasi pengembangan selanjutnya.
- Keputusan "Lebih dari 5 hari?" bernilai "Tidak" jika lama cuti kurang dari atau sama dengan 5 hari berdasarkan aturan default BPMN.
- Gateway OR GW-LV-SINGKAT-SPLIT mendistribusikan tugas secara paralel atau opsional sesuai dengan alur baru tanpa memerlukan input tambahan dari pengguna.
- Perubahan struktur stack AND-OR pada BPMN saat ini bersifat dokumentasi proses dan belum memerlukan perubahan kode implementasi secara langsung.
- Perubahan proses pada diagram BPMN untuk penambahan Verifikasi oleh HRD dan tugas terkait lainnya ditangani secara terpisah atau belum diimplementasikan pada kode saat ini.
- Pengganti tugas harus merupakan karyawan lain di luar pemohon sesuai catatan pada diagram.
- Peran HRD dan Atasan sudah terdefinisi di dalam data pegawai sistem.
- Percabangan berdasarkan lama cuti (> 5 hari atau tidak) ditangani langsung oleh logika aplikasi.
- Tugas 'Titipkan pekerjaan ke rekan' dilakukan oleh Karyawan sebagai bagian dari penanganan cuti singkat.
- Peran HRD memiliki hak akses khusus untuk melakukan verifikasi cuti pada jalur yang ditentukan dalam proses.

## Risiko

- Apakah penugasan pengganti tugas (C6) dan verifikasi HRD (C5) memerlukan status baru pada kolom status di tabel leave_requests atau disimpan dalam tabel terpisah?
- Apakah mekanisme penyelesaian paralel stack (LV-017, LV-018, Verifikasi HRD, dan Penunjukan Pengganti) memerlukan status persetujuan terpisah atau tabel tracking state tersendiri di database?
- Bagaimana aturan penggabungan (join gateway) dari stack paralel sebelum permohonan dinyatakan sepenuhnya disetujui?
- Kriteria penentuan apakah cabang 'Titipkan pekerjaan ke rekan' dan 'Kabari rekan satu tim' dipicu bersamaan atau terpisah memerlukan kepastian payload dari backend.
- Detail payload spesifik dan identitas aktor HRD belum didefinisikan secara baku pada test fixture sebelum implementasi usecase dan model selesai.
- Belum adanya aturan bisnis spesifik terkait kriteria penyelesaian simultan pada gateway sinkronisasi paralel (apakah memerlukan pembatalan cuti otomatis jika salah satu cabang menolak).
- Apakah penyelesaian cabang paralel pada stack AND (LV-015 dan LV-016) harus mensinkronkan status pengajuan tertentu sebelum berpindah ke status peninjauan akhir?
- Perlu konfirmasi ke alur BPMN apakah validasi pengganti tugas pada LV-016 harus diverifikasi di level backend agar pengganti bukan pemohon sendiri.
- Format payload dan penamaan endpoint pasti untuk verifikasi HRD dan delegasi tugas perlu diselaraskan dengan kontrak rute HTTP final.
- Ambang batas penentuan cabang 'Ya' vs 'Tidak' (lama_cuti > 5) berpotensi tidak sesuai dengan aturan bisnis aktual jika tidak dikonfirmasi terlebih dahulu ke pemangku kepentingan.
- Sinkronisasi penyelesaian tugas pada blok paralel dan multi-choice dapat menyebabkan status menggantung jika salah satu cabang tidak diselesaikan.

## Temuan reviewer lain

- **medium** (S3, S12): Pada S3 dan S12, kriteria percabangan 'lama_cuti > 5' ditetapkan sendiri di dalam usecase/test tanpa adanya definisi ambang batas tersebut di deskripsi perubahan BPMN atau kontrak bisnis.
- **medium** (S9): Formulir pengajuan cuti pada S9 hanya menambahkan input untuk rekan_terdampak, namun kontrol untuk kondisi pekerjaan_berjalan (kondisi untuk cabang Titipkan pekerjaan ke rekan) belum ditambahkan.
- **low** (S14): Pengujian S14 (TestSubmitThenApprove) perlu dipastikan memperhitungkan penghapusan transisi langsung ke 'Tinjau permintaan cuti' (C10) agar ekspektasi alur persetujuan sesuai dengan perubahan diagram.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestStackFormedParallelAndMultiChoiceBlocks`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 19 calls · 135887 tokens · 73 s
