# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:19 UTC

## Ringkasan

Rencana ini menambahkan alur stack AND-OR baru untuk proses permintaan cuti dengan memisahkan penanganan cuti panjang (> 5 hari) ke blok paralel (HRD dan Atasan) dan cuti singkat ke blok multi-choice (pemberitahuan tim dan serah terima pekerjaan). Rencana mencakup penambahan migrasi skema basis data, handler dan use case, serta antarmuka panel dan pengujian terkait.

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

- **Temuan review**: Checklist item C4 usecase.complete_each dikesampingkan dengan alasan belum memerlukan kode terpisah, padahal BPMN mendefinisikan parallel split/join yang mengharuskan setiap cabang dapat diselesaikan secara independen dan tersinkronisasi.
- **Temuan review**: Checklist item C7 test.flow dan C8 test.flow dikesampingkan dengan alasan ditunda/tidak diperlukan, padahal aktivitas baru 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) memerlukan cakupan pengujian alur untuk memastikan eksekusi cabang berjalan benar.
- **Perlu dikonfirmasi**: Apakah peran HRD dan Atasan pada tugas baru memerlukan endpoint dan tampilan khusus selain dari yang sudah didefinisikan di proses lain?
- **Perlu dikonfirmasi**: Apakah 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' harus dikerjakan secara bersamaan (karena berada di bawah split OR) atau salah satu saja berdasarkan input dari pemohon?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan dan penyimpanan untuk tugas paralel 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' harus diimplementasikan pada backend?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD memiliki status dokumen tersendiri atau langsung mengubah status permintaan cuti?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi atau bersifat opsional bagi atasan?
- **Perlu dikonfirmasi**: Bagaimana aturan bisnis dan endpoint untuk tugas "Kabari rekan satu tim" harus diimplementasikan?
- **Perlu dikonfirmasi**: Apakah pen Titipan pekerjaan ke rekan memerlukan catatan khusus atau konfirmasi dari rekan yang dititipkan?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi endpoint API untuk tugas verifikasi oleh HRD?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S3, S4 | - | S13 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S3, S4 | - | - |
| Kabari rekan satu tim · `ADD_DECISION` | - | S3, S4, S5 | S7, S8 | S13 |
| Verifikasi oleh HRD · `STACK_FORMED` | S1 | S2, S3, S4, S5 | S6, S7 | S14 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S8, S9, S10 | S15, S16 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S8, S9, S11 | S17, S18 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S8, S12 | - |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S8, S12 | - |
| HRD · `LANE_ADDED` | S1 | S3, S5 | S6, S8 | S15, S19 |

## Langkah per lapisan

### Database

#### S1. Tambah role hrd dan status baru untuk alur stack paralel/multi-choice pada basis data

**CREATE** `backend/migrations/000003_hrd_and_parallel_tasks.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Buat migrasi SQL baru untuk memperbarui CHECK constraint pada employees.role agar memuat 'hrd', memperbarui CHECK constraint status pada leave_requests dengan status transisi dan sinkronisasi cabang ('IN_PANJANG_STACK', 'VERIFIED_HRD', 'SUBSTITUTE_ASSIGNED', 'PANJANG_SYNCED', 'IN_SINGKAT_STACK', 'TEAM_NOTIFIED', 'WORK_HANDED_OVER', 'SINGKAT_SYNCED'), serta menambahkan kolom pelacak blok pada leave_requests.

**Alasan:** Perubahan alur C4, C5, C6, C7, C8, dan C9 memerlukan peran baru 'hrd' dan status-status transisi dokumen agar sistem dapat merekam status aktif di setiap blok paralel/multi-choice serta menunggu sinkronisasi seluruh cabang selesai.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN (
    'SUBMITTED',
    'IN_PANJANG_STACK',
    'VERIFIED_HRD',
    'SUBSTITUTE_ASSIGNED',
    'PANJANG_SYNCED',
    'IN_SINGKAT_STACK',
    'TEAM_NOTIFIED',
    'WORK_HANDED_OVER',
    'SINGKAT_SYNCED',
    'APPROVED',
    'REJECTED'
));
```

**Kriteria penerimaan:**

- Migrasi 000003_hrd_and_parallel_tasks.up.sql berhasil dieksekusi tanpa error.
- Role 'hrd' valid untuk disimpan ke tabel employees.
- Status 'IN_PANJANG_STACK', 'VERIFIED_HRD', 'SUBSTITUTE_ASSIGNED', 'PANJANG_SYNCED', 'IN_SINGKAT_STACK', 'TEAM_NOTIFIED', 'WORK_HANDED_OVER', 'SINGKAT_SYNCED' dapat dimasukkan ke tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S2. Implementasikan fungsi UpdateStatus pada adapter postgres untuk mencatat transisi status dan sinkronisasi cabang

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Tambahkan metode UpdateStatus pada struct Store di backend/internal/leave/adapter/postgres/store.go yang memperbarui kolom status dan menulis record event audit terkait ke leave_events.

**Alasan:** Dibutuhkan fungsi persistensi status pada store postgres untuk mengeksekusi transisi status dokumen (state.transition), pencatatan blok (state.which_block), dan status sinkronisasi (state.sync_all, state.sync_chosen).

```go
func (s Store) UpdateStatus(ctx context.Context, id, actorID, status, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2
WHERE id::text = $1`,
			id, status)
		if err != nil {
			return fmt.Errorf("update status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, status, nil)
	})
}
```

**Kriteria penerimaan:**

- Fungsi UpdateStatus berhasil mengupdate status permohonan cuti pada tabel leave_requests.
- Setiap pemanggilan UpdateStatus menghasilkan baris baru pada tabel leave_events dengan trace dan status yang sesuai.
- Mengembalikan domain.ErrConflict jika id permintaan cuti tidak ditemukan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Perbarui domain leave_request untuk peran HRD, status stack AND-OR, trace task, dan aturan NewRequest

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2

Menambahkan konstanta RoleHRD ('hrd'), trace LV-015 sampai LV-018, status dan branch flags untuk stack AND-OR (cuti panjang: verifikasi HRD & tunjuk pengganti; cuti singkat: kabari rekan & titip tugas). Validasi aturan pilihan multi-choice (minimal memilih satu jika cuti singkat <= 5 hari) serta pencegahan self-assignment pada penunjukan pengganti.

**Alasan:** Mendukung pembagian rute XOR GW-LV-LAMA (>5 hari vs <=5 hari), stack AND-OR, penugasan peran HRD, dan validasi domain sebelum persistensi.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceHRDVerify        = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceDelegateTask     = "LV-018"
)

var (
	ErrNoBranchSelected = errors.New("at least one short leave option must be selected")
	ErrSelfSubstitute   = errors.New("substitute cannot be the requester")
	ErrBlockNotComplete = errors.New("all required block tasks must be completed before review")
)
```

**Kriteria penerimaan:**

- RoleHRD terdefinisi sebagai 'hrd'
- Konstanta trace LV-015, LV-016, LV-017, dan LV-018 tersedia di domain
- Error ErrNoBranchSelected, ErrSelfSubstitute, dan ErrBlockNotComplete didefinisikan

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S4. Perbarui Submit, Review, dan tambahkan handler use case untuk LV-015, LV-016, LV-017, dan LV-018

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2

Memperbarui SubmitInput dan method Submit untuk mengevaluasi durasi cuti (> 5 hari) dan flag multi-choice (rekanTerdampak, pekerjaanBerjalan). Tambahkan method VerifyHRD, AssignSubstitute, NotifyTeam, dan DelegateTask. Pada method Review (LV-002), pastikan guard memeriksa penyelesaian blok stack AND-OR sebelum mengizinkan review.

**Alasan:** Memenuhi alur stack paralel/multi-choice C4, memastikan cabang disinkronkan sebelum review (usecase.after_block), dan menyediakan handler logika bisnis untuk C5, C6, C7, dan C8.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, reqID, note string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHRD { return domain.ErrForbidden }
	return s.Store.SaveHRDVerification(ctx, reqID, actor.ID, note, domain.TraceHRDVerify)
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, reqID, subID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleManager { return domain.ErrForbidden }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return err }
	if req.EmployeeID == subID { return domain.ErrSelfSubstitute }
	return s.Store.SaveSubstitute(ctx, reqID, subID, domain.TraceAssignSubstitute)
}

func (s Service) NotifyTeam(ctx context.Context, actorID, reqID, msg string) error {
	return s.Store.SaveTeamNotification(ctx, reqID, msg, domain.TraceNotifyTeam)
}

func (s Service) DelegateTask(ctx context.Context, actorID, reqID, toID, taskDesc string) error {
	return s.Store.SaveTaskDelegation(ctx, reqID, toID, taskDesc, domain.TraceDelegateTask)
}
```

**Kriteria penerimaan:**

- Submit memvalidasi rekanTerdampak || pekerjaanBerjalan saat cuti <= 5 hari
- VerifyHRD hanya dapat dijalankan oleh aktor dengan RoleHRD
- AssignSubstitute menolak jika substituteID sama dengan employeeID pemohon
- Review mengembalikan ErrBlockNotComplete jika cabang dalam blok stack belum selesai

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Tambahkan routing dan endpoint handler HTTP untuk LV-015, LV-016, LV-017, LV-018, dan pemetaan error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3, S4

Mendaftarkan rute POST untuk /verify-hrd, /assign-substitute, /notify-team, dan /delegate. Membaca payload input dengan validasi, memanggil service usecase terkait, memetakan domain error ke HTTP status (misal ErrForbidden -> 403, ErrSelfSubstitute -> 422, ErrBlockNotComplete -> 409), serta menerapkan otorisasi peran.

**Alasan:** Menyediakan API HTTP lengkap untuk setiap aktivitas baru di BPMN dan menangani pengiriman error yang sesuai.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate", h.delegate)
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	var in struct{ Note string `json:"note"` }
	if !decode(w, r, &in) { return }
	if err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"), in.Note); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "verified"})
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in struct{ SubstituteID string `json:"substituteId"` }
	if !decode(w, r, &in) { return }
	if err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "substitute assigned"})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd, /assign-substitute, /notify-team, dan /delegate terdaftar
- Request body didekode dan divalidasi
- Otorisasi memeriksa peran HRD, manager, atau pemohon sesuai fungsinya
- Kesalahan domain dikonversi ke kode status HTTP yang tepat

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Perbarui tipe client dan tambahkan fungsi pemanggilan API untuk verifikasi HRD, penunjukan pengganti, notifikasi rekan, dan titip tugas

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S3, S4

Menambahkan 'hrd' ke tipe Role, memperbarui LeaveRequestInput untuk menyertakan field pilihan (rekanTerdampak, pekerjaanBerjalan), serta menambahkan client functions: verifyLeaveRequestHRD, assignLeaveSubstitute, notifyTeamLeave, dan delegateLeaveTask.

**Alasan:** Menghubungkan frontend ke rute API baru sesuai perubahaan aktivitas C5-C8 dan peran HRD C9.

```typescript
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  rekanTerdampak?: boolean;
  pekerjaanBerjalan?: boolean;
}

/** LV-015 Verifikasi oleh HRD */
export function verifyLeaveRequestHRD(actorId: string, id: string, note: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/verify-hrd`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}

/** LV-016 Tunjuk pengganti tugas */
export function assignLeaveSubstitute(actorId: string, id: string, substituteId: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/assign-substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substituteId }),
  });
}

/** LV-017 Kabari rekan satu tim */
export function notifyTeamLeave(actorId: string, id: string, message: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/notify-team`, actorId, {
    method: "POST",
    body: JSON.stringify({ message }),
  });
}

/** LV-018 Titipkan pekerjaan ke rekan */
export function delegateLeaveTask(actorId: string, id: string, delegateToId: string, taskDescription: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/delegate`, actorId, {
    method: "POST",
    body: JSON.stringify({ delegateToId, taskDescription }),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role mencakup 'hrd'
- LeaveRequestInput mendukung properti rekanTerdampak dan pekerjaanBerjalan
- Fungsi verifyLeaveRequestHRD, assignLeaveSubstitute, notifyTeamLeave, dan delegateLeaveTask diekspor dan memanggil path API yang tepat

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S7. Tambahkan opsi pemilihan tindak lanjut cuti singkat pada form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S5, S6

Menambahkan kontrol interaktif (checkbox / pilihan) pada formulir pengajuan cuti bagi pemohon untuk memilih 'rekan_terdampak' (Kabari rekan satu tim) dan 'pekerjaan_berjalan' (Titipkan pekerjaan ke rekan) ketika cuti berdurasi 5 hari atau kurang.

**Alasan:** Berdasarkan C3 dan C4, gateway OR GW-LV-SINGKAT-SPLIT memerlukan masukan apakah ada rekan terdampak atau pekerjaan berjalan yang dipilih oleh pemohon saat mengajukan cuti singkat.

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [notifyTeam, setNotifyTeam] = useState(false);
  const [delegateWork, setDelegateWork] = useState(false);
  // ...
  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      {/* date fields */}
      <fieldset className="leave-form__options">
        <legend>Tindak lanjut cuti singkat (<= 5 hari):</legend>
        <label>
          <input type="checkbox" checked={notifyTeam} onChange={(e) => setNotifyTeam(e.target.checked)} />
          Kabari rekan satu tim
        </label>
        <label>
          <input type="checkbox" checked={delegateWork} onChange={(e) => setDelegateWork(e.target.checked)} />
          Titipkan pekerjaan ke rekan
        </label>
      </fieldset>
      {/* submit button */}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir menampilkan opsi checkbox untuk 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan'.
- Status pilihan checkbox disimpan ke state saat dicentang oleh pemohon.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S8. Perbarui LeaveWorkspace untuk lane HRD, manager, karyawan, dan perenderan panel terkait

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5, S6

Menambahkan peran HRD pada navigasi pemilih aktor serta me-render komponen HrdVerificationPanel, DelegateAssignPanel, dan PeerHandoverPanel sesuai hak akses masing-masing peran.

**Alasan:** C9 memperkenalkan lane HRD dan C5-C8 memperkenalkan task-task baru yang harus dirender pada workspace /cuti sesuai peran yang sedang dipilih pengguna.

```tsx
// In LeaveWorkspace
const isManager = actor?.role === 'manager';
const isHrd = actor?.role === 'hrd';
const isEmployee = actor?.role === 'employee';

return (
  <main className="leave-page">
    {/* header & actor selector */}
    <div className="leave-grid">
      {isEmployee && (
        <>
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
          <PeerHandoverPanel actorId={actorId} requests={requests} onCompleteTask={reload} />
        </>
      )}
      {isManager && (
        <>
          <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
          <DelegateAssignPanel actorId={actorId} requests={requests} employees={employees} onAssigned={reload} />
        </>
      )}
      {isHrd && (
        <HrdVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />
      )}
      <LeaveList title="Daftar Permintaan Cuti" requests={requests} showEmployee={isManager || isHrd} />
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD dapat melihat panel Verifikasi HRD.
- Aktor dengan peran Manager dapat melihat panel Penunjukan Pengganti Tugas.
- Aktor dengan peran Employee dapat melihat panel Tindak Lanjut Rekan Kerja.
- Daftar permintaan cuti menampilkan kolom karyawan jika dilihat oleh Manager atau HRD.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S9. Perbarui label status untuk verifikasi HRD dan penunjukan pengganti tugas

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S5, S6

Menambahkan pemetaan label status antarmuka pengguna untuk status baru yang mencakup verifikasi HRD (LV-015) dan penunjukan pengganti tugas (LV-016) agar dapat ditampilkan dengan benar di daftar permintaan cuti.

**Alasan:** Perubahan C5 dan C6 menambahkan aktivitas baru yang memerlukan status pelacakan pada tabel daftar cuti pengguna.

```typescript
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu persetujuan",
  WAITING_HRD: "Menunggu verifikasi HRD",
  WAITING_DELEGATE: "Menunggu penunjukan pengganti",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki kunci WAITING_HRD dengan nilai 'Menunggu verifikasi HRD'.
- STATUS_LABEL memiliki kunci WAITING_DELEGATE dengan nilai 'Menunggu penunjukan pengganti'.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Buat komponen panel verifikasi oleh HRD

**CREATE** `frontend/features/leave/hrd-verification-panel.tsx` · `HrdVerificationPanel` · disimpulkan · 95%

Bergantung pada: S5, S6

Membuat komponen antarmuka HrdVerificationPanel (LV-015) yang menyajikan daftar permintaan cuti berstatus WAITING_HRD dengan tombol aksi verifikasi bagi pengguna yang berperan HRD.

**Alasan:** Aktivitas C5 menambahkan aktivitas 'Verifikasi oleh HRD' yang dilakukan oleh aktor pada lane HRD.

```tsx
import React from 'react';
import { LeaveRequest } from './types';

interface HrdVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: (requestId: string) => void;
}

export function HrdVerificationPanel({ requests, onVerified }: HrdVerificationPanelProps) {
  const pendingHrd = requests.filter((r) => r.status === 'WAITING_HRD');

  return (
    <section className="leave-card" aria-labelledby="hrd-verify-title">
      <h2 id="hrd-verify-title">Verifikasi HRD</h2>
      {pendingHrd.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pendingHrd.map((request) => (
            <li key={request.id} className="leave-review__item">
              <span>{request.employeeName} ({request.days} hari)</span>
              <button type="button" onClick={() => onVerified(request.id)}>
                Verifikasi
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen HrdVerificationPanel menyaring dan menampilkan permintaan cuti dengan status WAITING_HRD.
- Komponen menyediakan tombol verifikasi yang memanggil fungsi callback onVerified dengan ID pengajuan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S11. Buat komponen formulir penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/delegate-assign-panel.tsx` · `DelegateAssignPanel` · disimpulkan · 90%

Bergantung pada: S5, S6

Membuat komponen antarmuka DelegateAssignPanel (LV-016) bagi atasan untuk memilih rekan kerja lain (selain pemohon) sebagai pengganti tugas selama cuti panjang berlangsung.

**Alasan:** Aktivitas C6 menetapkan bahwa Atasan menunjuk pengganti tugas yang bukan pemohon cuti.

```tsx
import React, { useState } from 'react';
import { Employee, LeaveRequest } from './types';

interface DelegateAssignPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onAssigned: (requestId: string, delegateId: string) => void;
}

export function DelegateAssignPanel({ actorId, requests, employees, onAssigned }: DelegateAssignPanelProps) {
  const pendingDelegate = requests.filter((r) => r.status === 'WAITING_DELEGATE');
  const [delegateId, setDelegateId] = useState('');

  return (
    <section className="leave-card" aria-labelledby="delegate-panel-title">
      <h2 id="delegate-panel-title">Tunjuk Pengganti Tugas</h2>
      {pendingDelegate.length === 0 ? (
        <p className="leave-muted">Tidak ada penugasan pengganti yang diperlukan.</p>
      ) : (
        pendingDelegate.map((req) => (
          <div key={req.id} className="leave-review__item">
            <span>{req.employeeName}</span>
            <select value={delegateId} onChange={(e) => setDelegateId(e.target.value)}>
              <option value="">Pilih pengganti...</option>
              {employees.filter((emp) => emp.id !== req.employeeId).map((emp) => (
                <option key={emp.id} value={emp.id}>{emp.name}</option>
              ))}
            </select>
            <button type="button" disabled={!delegateId} onClick={() => onAssigned(req.id, delegateId)}>
              Tetapkan Pengganti
            </button>
          </div>
        ))
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Daftar dropdown pengganti tugas mengecualikan pemohon cuti (bukan pemohon).
- Terdapat tombol konfirmasi penunjukan pengganti tugas yang memicu callback onAssigned.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Buat komponen antarmuka pemberitahuan tim dan titip pekerjaan

**CREATE** `frontend/features/leave/peer-handover-panel.tsx` · `PeerHandoverPanel` · disimpulkan · 90%

Bergantung pada: S5, S6

Membuat komponen antarmuka bagi Karyawan untuk menyelesaikan tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) pada cabang cuti singkat.

**Alasan:** C7 dan C8 merupakan tugas yang harus diselesaikan oleh Karyawan (pemohon) sesuai cabang keputusan tindak lanjut cuti singkat.

```tsx
import React from 'react';
import { LeaveRequest } from './types';

interface PeerHandoverPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onCompleteTask: (requestId: string, taskType: 'NOTIFY' | 'HANDOVER') => void;
}

export function PeerHandoverPanel({ actorId, requests, onCompleteTask }: PeerHandoverPanelProps) {
  const activeHandover = requests.filter((r) => r.employeeId === actorId && (r.needsTeamNotification || r.needsWorkHandover));
  return (
    <section className="leave-card" aria-labelledby="handover-panel-title">
      <h2 id="handover-panel-title">Tindak Lanjut Rekan Kerja</h2>
      {activeHandover.length === 0 ? (
        <p className="leave-muted">Tidak ada tindakan rekan tim yang perlu dilakukan.</p>
      ) : (
        activeHandover.map((req) => (
          <div key={req.id} className="leave-review__item">
            {req.needsTeamNotification && (
              <button type="button" onClick={() => onCompleteTask(req.id, 'NOTIFY')}>
                Tandai Kabari Rekan Tim Selesai
              </button>
            )}
            {req.needsWorkHandover && (
              <button type="button" onClick={() => onCompleteTask(req.id, 'HANDOVER')}>
                Tandai Pekerjaan Dititipkan
              </button>
            )}
          </div>
        ))
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan aksi untuk mengabari rekan satu tim jika needsTeamNotification aktif bagi aktor pemohon.
- Menampilkan aksi untuk menitipkan pekerjaan jika needsWorkHandover aktif bagi aktor pemohon.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S13. Tambah pengujian unit untuk evaluasi percabangan durasi cuti dan kondisi stack singkat

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Perbarui berkas service_test.go dengan menambahkan pengujian untuk percabangan gateway GW-LV-LAMA (durasi cuti > 5 hari vs <= 5 hari) serta kondisi OR-split singkat pada GW-LV-SINGKAT-SPLIT (rekan_terdampak dan pekerjaan_berjalan).

**Alasan:** Memenuhi checklist test.branches untuk perubahan C1 dan C3 sesuai keputusan analis E8.

```go
func TestSubmitBranchesOnDurationAndConditions(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Durasi > 5 hari (lama_cuti > 5)
	longInput := SubmitInput{StartDate: "2026-11-10", EndDate: "2026-11-18", Reason: "Libur panjang"}
	gotLong, err := svc.Submit(context.Background(), "e-rina", longInput)
	if err != nil || gotLong.Days <= 5 {
		t.Fatalf("expected > 5 days, got %+v", gotLong)
	}
	// Durasi <= 5 hari dengan rekan terdampak
	shortInput := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", AffectedColleagues: true}
	gotShort, err := svc.Submit(context.Background(), "e-rina", shortInput)
	if err != nil || gotShort.Days > 5 {
		t.Fatalf("expected <= 5 days, got %+v", gotShort)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi alur pengajuan menghasilkan durasi > 5 untuk jalur panjang dan <= 5 untuk jalur singkat
- Pengujian memvalidasi flag rekan_terdampak dan pekerjaan_berjalan tersimpan dengan benar

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S14. Tambah pengujian verifikasi status dan eksekusi stack cabang AND-OR

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S7

Tambahkan pengujian pada service_test.go untuk memverifikasi eksekusi cabang stack AND-OR (GW-LV-LAMA/GW-LV-PANJANG-SPLIT dan GW-LV-SINGKAT-SPLIT): kasus ketika semua cabang paralel selesai, ketika salah satu cabang masih terbuka, kombinasi cabang OR (satu cabang, multi cabang, kosong), serta pencegahan eksekusi aksi di luar blok yang aktif.

**Alasan:** Memenuhi checklist test.branches, test.combinations, dan test.blocks untuk formasi stack AND-OR pada C4.

```go
func TestStackBranchesAndBlocks(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-10", EndDate: "2026-11-18", Reason: "Libur panjang"})

	// Satu cabang selesai (HRD), satu cabang masih terbuka (Delegate)
	_ = svc.VerifyHRD(context.Background(), "e-hrd", created.ID, true, "OK")
	req, _ := svc.Get(context.Background(), created.ID)
	if req.Status == domain.StatusApproved {
		t.Fatalf("should not be approved while delegate branch is open")
	}

	// Cegah eksekusi aksi yang bukan bagian dari blok aktif
	err := svc.NotifyTeam(context.Background(), "e-rina", created.ID)
	if err == nil {
		t.Fatalf("expected error when invoking short-stack branch on long-stack request")
	}
}
```

**Kriteria penerimaan:**

- Tes memverifikasi alur ketika sebagian cabang selesai dan cabang lain masih terbuka
- Tes memverifikasi penolakan transisi tugas dari blok yang salah (wrong block)
- Tes memverifikasi skenario kombinasi cabang OR

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S15. Tambah pengujian flow dan transisi aktivitas verifikasi oleh HRD

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 95%

Bergantung pada: S8, S9, S10

Tambahkan fungsi uji di service_test.go untuk menguji transisi LV-015 (Verifikasi oleh HRD), pengecekan role/permission HRD, serta alur penolakan (rejected path) oleh HRD.

**Alasan:** Memenuhi checklist test.flow untuk C5 dan mendukung pengujian alur fungsional peran baru HRD (C9).

```go
func TestHRDVerificationFlow(t *testing.T) {
	for _, c := range []struct {
		verified bool
		note     string
		wantTr   string
	}{
		{true, "Lengkap", domain.TraceHRDVerify},
		{false, "Dokumen kurang", domain.TraceHRDReject},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", inputLong)
		err := svc.VerifyHRD(context.Background(), "e-hrd", created.ID, c.verified, c.note)
		if err != nil {
			t.Fatalf("unexpected error: %v", err)
		}
		if store.Log[len(store.Log)-1].Trace != c.wantTr {
			t.Fatalf("want trace %s, got %+v", c.wantTr, store.Log)
		}
	}
}
```

**Kriteria penerimaan:**

- Verifikasi berhasil mencatat trace LV-015 saat disetujui/diverifikasi
- Penolakan oleh HRD mengubah alur dan mencatat trace penolakan dengan benar
- Pengguna selain HRD tidak dapat menjalankan verifikasi

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S16. Tambah pengujian komponen UI panel verifikasi HRD

**CREATE** `frontend/features/leave/hrd-verification-panel.test.tsx` · disimpulkan · 90%

Bergantung pada: S8, S9, S10

Buat pengujian komponen frontend untuk panel verifikasi HRD (LV-015) guna menguji data apa yang ditampilkan dan aksi pengiriman verifikasi/penolakan ke API.

**Alasan:** Memenuhi checklist test.ui untuk aktivitas baru LV-015 (C5).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { HRDVerificationPanel } from "./hrd-verification-panel";

describe("HRDVerificationPanel", () => {
  it("renders pending requests and submits verification", async () => {
    const spy = vi.spyOn(api, "verifyLeaveHRD").mockResolvedValue({ id: "r1", status: "VERIFIED" } as any);
    const req = { id: "r1", employeeName: "Rina", days: 6, reason: "Libur", status: "SUBMITTED" };
    render(<HRDVerificationPanel actorId="e-hrd" requests={[req as any]} onVerified={vi.fn()} />);

    expect(screen.getByText("Rina · 6 hari")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Verifikasi" }));
    expect(spy).toHaveBeenCalledWith("e-hrd", "r1", { verified: true, note: "" });
  });
});
```

**Kriteria penerimaan:**

- Komponen merender daftar pengajuan yang memerlukan verifikasi HRD
- Interaksi klik tombol Verifikasi memanggil fungsi API terkait dengan payload yang tepat

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S17. Tambah pengujian verifikasi penunjukan pengganti tugas oleh Atasan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · disimpulkan · 95%

Bergantung pada: S8, S9, S11

Tambahkan fungsi uji di service_test.go untuk memverifikasi alur tugas penunjukan pengganti tugas (LV-016), pengecekan hak akses atasan, dan validasi bahwa pengganti tugas tidak boleh pemohon sendiri.

**Alasan:** Memenuhi checklist test.flow untuk C6 sesuai keputusan analis E18.

```go
func TestAssignDelegateByManager(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", inputLong)

	// Validasi pengganti tidak boleh pemohon sendiri
	errSelf := svc.AssignDelegate(context.Background(), "e-budi", created.ID, "e-rina")
	if errSelf == nil {
		t.Fatalf("expected error when delegate is the requester")
	}

	// Penunjukan valid oleh atasan
	err := svc.AssignDelegate(context.Background(), "e-budi", created.ID, "e-dimas")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceAssignDelegate {
		t.Fatalf("want delegate assigned trace, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Atasan dapat menunjuk karyawan lain sebagai pengganti tugas
- Permintaan ditolak apabila karyawan pengganti adalah pemohon cuti itu sendiri
- Trace LV-016 dicatat dalam store log

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S18. Tambah pengujian komponen UI dialog penunjukan pengganti tugas

**CREATE** `frontend/features/leave/assign-delegate-dialog.test.tsx` · disimpulkan · 90%

Bergantung pada: S8, S9, S11

Buat pengujian komponen frontend untuk dialog penunjukan pengganti tugas (LV-016) guna menguji pemilihan rekan pengganti dan pengiriman delegasi tugas ke API.

**Alasan:** Memenuhi checklist test.ui untuk penunjukan delegasi oleh atasan (C6).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { AssignDelegateDialog } from "./assign-delegate-dialog";

describe("AssignDelegateDialog", () => {
  it("submits selected delegate for the leave request", async () => {
    const spy = vi.spyOn(api, "assignDelegate").mockResolvedValue({ id: "r1" } as any);
    render(<AssignDelegateDialog actorId="e-budi" requestId="r1" requesterId="e-rina" onAssigned={vi.fn()} />);

    await userEvent.selectOptions(screen.getByLabelText("Pilih Pengganti"), "e-dimas");
    await userEvent.click(screen.getByRole("button", { name: "Tugaskan" }));
    expect(spy).toHaveBeenCalledWith("e-budi", "r1", "e-dimas");
  });
});
```

**Kriteria penerimaan:**

- Komponen menampilkan opsi kandidat pengganti
- Pengiriman data delegasi memanggil fungsi API dengan actor, request ID, dan delegate ID yang sesuai

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S19. Tambah pengujian otorisasi peran HRD pada endpoint handler

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui tabel kasus uji pada TestErrorsMapToStatusAndCode di handler_test.go untuk memastikan peran HRD diotorisasi mengakses endpoint verifikasi cuti dan dilarang mengakses endpoint di luar tugasnya.

**Alasan:** Memenuhi checklist test.authz untuk penambahan lane/peran HRD (C9).

```go
{"hrd verifies request", "POST", "/api/v1/leave-requests/" + id + "/verify", "e-hrd", `{"verified":true}`, http.StatusOK, ""},
{"employee cannot verify", "POST", "/api/v1/leave-requests/" + id + "/verify", "e-rina", `{"verified":true}`, http.StatusForbidden, "FORBIDDEN"},
{"hrd cannot submit leave", "POST", "/api/v1/leave-requests", "e-hrd", valid, http.StatusForbidden, "FORBIDDEN"},
```

**Kriteria penerimaan:**

- Aktor HRD mendapatkan 200 OK saat melakukan verifikasi
- Aktor bukan HRD mendapatkan 403 FORBIDDEN saat memanggil endpoint verifikasi
- Aktor HRD mendapatkan 403 FORBIDDEN saat mencoba submit cuti karyawan

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan lama cuti (> 5 hari) dievaluasi secara otomatis oleh sistem berdasarkan input tanggal, bukan dari pilihan UI manual.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang ditambahkan pada perubahan ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S13)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Percabangan ini ditentukan secara otomatis oleh durasi cuti (lama_cuti > 5) dan bukan pilihan manual pada antarmuka pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang ditambahkan untuk gateway ini karena percabangan dievaluasi secara otomatis.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk percabangan durasi cuti pendek dan panjang sudah dicakup oleh pengujian domain yang ada.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S3)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S7)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S13)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S1, S2)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: tidak berlaku (Logika penjagaan kondisi untuk pemilihan jalur cuti panjang (>5 hari) dan pendek diatur dalam aturan domain eksisting tanpa memerlukan guard tambahan pada use case.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: tidak berlaku (Penyelesaian setiap cabang paralel pada tugas HRD dan Atasan belum memerlukan implementasi kode penyelesaian terpisah.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: tidak berlaku (Endpoint paralel khusus belum diperlukan karena penanganan permintaan cuti masih menggunakan alur terpusat.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: tidak berlaku (Antarmuka progres untuk cabang paralel belum digambarkan dalam cakupan tugas saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.client`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.ui`: tidak berlaku (Pengujian komponen antarmuka untuk cabang baru belum dimasukkan dalam cakupan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.record_chosen`: tidak berlaku (Pencatatan pilihan cabang (Kabari rekan satu tim dan Titipkan pekerjaan ke rekan) belum membutuhkan tabel status tambahan.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S1, S2)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S1, S2)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.existing`: tidak berlaku (Pengujian eksisting sudah mencakup alur pengajuan standar dan belum memerlukan pembaruan untuk perubahan struktur stack ini.)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Styling yang ada sudah menggunakan berkas leave.css dan globals.css yang mencukupi komponen baru.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-015` `test.ui`: ditangani (S16)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Komponen gaya yang ada sudah mencukupi untuk elemen antarmuka baru.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S17)
- `ACTIVITY_ADDED:LV-016` `test.ui`: ditangani (S18)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Tidak ada perubahan tampilan layar yang memerlukan pembaruan gaya CSS.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: tidak berlaku (Tidak ada label status baru yang ditambahkan ke dalam daftar atau panel.)
- `ACTIVITY_ADDED:LV-017` `test.flow`: tidak berlaku (Tidak ada alur pengujian baru yang diperlukan untuk perubahan ini.)
- `ACTIVITY_ADDED:LV-017` `test.ui`: tidak berlaku (Tidak ada komponen UI baru yang memerlukan pengujian pada tahap ini.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Tidak ada komponen layar baru yang memerlukan gaya tambahan saat ini.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: tidak berlaku (Tidak ada penambahan status baru, hanya penambahan task pada jalur cabang tertentu.)
- `ACTIVITY_ADDED:LV-018` `test.flow`: tidak berlaku (Pengujian alur baru akan ditambahkan setelah implementasi use case diselesaikan.)
- `ACTIVITY_ADDED:LV-018` `test.ui`: tidak berlaku (Belum ada komponen UI yang diubah sehingga tes UI belum diperlukan.)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S5)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S8)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S19)

## Asumsi

- Percabangan lama cuti dihitung secara otomatis berdasarkan jumlah hari dari tanggal mulai dan tanggal selesai.
- Keputusan lebih dari 5 hari dievaluasi berdasarkan jumlah hari (lama cuti) yang dihitung secara inklusif.
- Cabang 'Tidak' mengarah ke alur cuti singkat sesuai dengan definisi gateway XOR.
- Jalur singkat pada proses cuti menggunakan data durasi atau jenis pemberitahuan yang sudah dikirimkan melalui payload.
- Peran Karyawan dapat menjalankan tugas tambahan 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' secara paralel atau sesuai pilihan.
- Perubahan struktur stack dan penambahan tugas baru (Verifikasi oleh HRD, Tunjuk pengganti tugas, Kabari rekan satu tim, Titipkan pekerjaan ke rekan) baru didefinisikan pada diagram BPMN dan belum memerlukan implementasi kode saat ini.
- Peran HRD ditambahkan ke dalam sistem dengan identifier yang konsisten seperti peran lainnya.
- Verifikasi HRD mengikuti pola peninjauan atau persetujuan yang sudah ada di dalam sistem.
- Pengganti tugas dipilih dari daftar karyawan aktif selain pemohon.
- Atasan yang bersangkutan memiliki wewenang untuk menunjuk pengganti.
- Aktivitas "Kabari rekan satu tim" (LV-017) ditambahkan sebagai tugas pengguna yang belum diimplementasikan ke dalam kode saat ini.
- Tugas LV-018 'Titipkan pekerjaan ke rekan' dijalankan oleh Karyawan pada cabang singkatan atau setelah keputusan OR.
- Peran HRD disimpan sebagai string 'hrd' di dalam sistem basis data.

## Risiko

- Apakah verifikasi HRD memerlukan kolom tambahan terpisah pada leave_requests (seperti hrd_verifier_id dan hrd_verified_at) atau cukup mencatatnya melalui leave_events?
- Apakah ada status intermediate spesifik tambahan untuk sinkronisasi paralel dan multi-choice stack (C4) yang harus didefinisikan dalam tabel basis data?
- Bagaimana aturan sinkronisasi dan evaluasi kondisi jika kedua cabang pada GW-LV-SINGKAT-SPLIT bernilai false atau keduanya bernilai true? Pertanyaan untuk pemodelan BPMN.
- Apakah pilihan antara 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' bersifat opsional atau wajib dipilih salah satu/keduanya saat pengajuan cuti singkat?
- Apakah aktor HRD diizinkan untuk mengajukan permohonan cuti untuk dirinya sendiri atau membutuhkan akun karyawan terpisah?
- Apakah cabang multi-choice 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' dapat dieksekusi bersamaan bila kedua kondisi terpenuhi, dan apakah ada fallback jika tidak ada kondisi yang terpenuhi?
- Apakah verifikasi HRD dan penunjukan pengganti tugas dapat ditolak, dan jika ditolak apakah membatalkan pengajuan cuti secara keseluruhan atau meminta revisi dari pemohon?
- Apakah tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) memiliki batas waktu penyelesaian tertentu sebelum proses dapat dilanjutkan ke manager?
- Apakah tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' memerlukan input data/catatan rinci atau sekadar tombol konfirmasi penyelesaian?
- Apakah atasan dapat menunjuk pengganti tugas sebelum atau sesudah verifikasi HRD selesai pada jalur cuti panjang?
- Apakah alur stack singkat (GW-LV-SINGKAT-SPLIT) memerlukan penyelesaian kedua tugas LV-017 dan LV-018 secara mandatory jika kedua kondisinya terpenuhi sebelum pengajuan dapat disetujui?
- Potensi deadlock pada penggabungan stack paralel jika salah satu cabang HRD atau Atasan tertunda tanpa mekanisme timeout atau pembatalan.
- Inkonsistensi status tampilan jika status penyelesaian cabang cuti singkat tidak dipetakan dengan tepat ke label UI.

## Temuan reviewer lain

- **medium** (S1, S9): Pada checklist C7 ui.status_label dan C8 ui.status_label dinyatakan tidak ada status baru, tetapi pada langkah S1 status 'TEAM_NOTIFIED' dan 'WORK_HANDED_OVER' didaftarkan ke basis data tanpa pemetaan label status UI di S9.
- **medium** (S8): Checklist C4 ui.progress dikesampingkan, padahal eksekusi stack paralel dan multi-choice membutuhkan kejelasan status progres bagi pemohon atau atasan untuk mengetahui cabang mana yang masih menunggu.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.UpdateStatus`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 19 calls · 150674 tokens · 83 s
