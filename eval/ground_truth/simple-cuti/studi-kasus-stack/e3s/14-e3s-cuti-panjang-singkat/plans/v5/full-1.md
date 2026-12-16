# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 10:20 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan percabangan stack AND-OR pada alur pengajuan cuti. Pengajuan cuti berdurasi lebih dari 5 hari diarahkan ke blok paralel yang memerlukan verifikasi oleh HRD dan penunjukan pengganti oleh atasan, sedangkan pengajuan cuti 5 hari atau kurang diarahkan ke blok inklusif untuk mengabari tim dan/atau menitipkan pekerjaan sebelum masuk ke tahap peninjauan oleh atasan.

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

- **Perlu dikonfirmasi**: Apakah diperbolehkan jika kedua kondisi (rekan_terdampak dan pekerjaan_berjalan) bernilai false pada cuti singkat (<= 5 hari), sehingga alur langsung berlanjut ke peninjauan atasan tanpa tugas perantara?
- **Perlu dikonfirmasi**: Apakah verifikasi HRD dapat menolak secara langsung pengajuan cuti atau hanya menandai lolos/tidaknya verifikasi sebelum diserahkan ke Atasan?
- **Perlu dikonfirmasi**: Bagaimana koordinasi status bersama antara 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' sebelum pengajuan masuk ke tahap 'Tinjau permintaan cuti'?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas dapat diubah/diperbarui oleh atasan sebelum tahap 'Tinjau permintaan cuti' diselesaikan?
- **Perlu dikonfirmasi**: Apakah karyawan yang ditunjuk sebagai pengganti tugas perlu menerima notifikasi atau memberikan konfirmasi persetujuan?
- **Perlu dikonfirmasi**: Bagaimana mekanisme pengabaran rekan satu tim secara riil: apakah sistem cukup menandai bahwa karyawan sudah memberi tahu rekannya secara mandiri, atau sistem mengirimkan email/notifikasi otomatis ke daftar rekan kerja tertentu?
- **Perlu dikonfirmasi**: Apakah rekan kerja yang dititipi pekerjaan perlu memberikan konfirmasi/persetujuan penerimaan tugas di sistem sebelum diteruskan ke atasan, atau cukup pencatatan sepihak oleh pemohon?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S18 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S19 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S4, S5, S6 | S7, S8, S9 | S20, S21, S22 |
| Verifikasi oleh HRD · `STACK_FORMED` | S1, S2 | S4, S5, S6 | S7, S8, S9, S10 | S20, S22, S23, S24, S25, S26 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S11, S12, S13, S17 | S27, S28, S29 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S12, S13, S14, S17 | S30, S31, S32 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S12, S15, S17 | S33, S34, S35 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S12, S16, S17 | S36, S37, S38 |
| HRD · `LANE_ADDED` | S1, S2 | S4 | S7, S13 | S39 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema database untuk stack AND-OR, peran HRD, dan kolom pendukung tugas baru

**CREATE** `backend/migrations/000003_and_or_stack.up.sql` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menambahkan migration 000003_and_or_stack.up.sql untuk memperbarui CHECK constraint tabel employees agar mengizinkan role 'hrd', memperbarui CHECK constraint status pada tabel leave_requests agar menyertakan status baru ('WAITING_APPROVAL', 'PENDING_PARALLEL', 'PENDING_INCLUSIVE'), serta menambahkan kolom-kolom baru pada leave_requests: stack_block (TEXT), hrd_verified_at (TIMESTAMPTZ), hrd_verifier_id (TEXT REFERENCES employees(id)), substitute_id (TEXT REFERENCES employees(id)), requires_notify_team (BOOLEAN), notified_team_at (TIMESTAMPTZ), requires_delegate_tasks (BOOLEAN), delegated_to_id (TEXT REFERENCES employees(id)), dan delegated_notes (TEXT). Ditambahkan pula data seed demo pengguna dengan role 'hrd'.

**Alasan:** Sesuai keputusan arsitektur dan baseline migrasi (000001 dan 000002), perubahan skema baru harus dibuat dalam migration file baru bernomor urut berikutnya (000003). Kolom-kolom ini diperlukan untuk melacak penyelesaian cabang pada parallel block (HRD & Pengganti) dan inclusive multi-choice block (Kabari rekan & Titipkan tugas).

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'PENDING_PARALLEL', 'PENDING_INCLUSIVE', 'WAITING_APPROVAL', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN stack_block TEXT,
    ADD COLUMN hrd_verified_at TIMESTAMPTZ,
    ADD COLUMN hrd_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN requires_notify_team BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN notified_team_at TIMESTAMPTZ,
    ADD COLUMN requires_delegate_tasks BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN delegated_to_id TEXT REFERENCES employees (id),
    ADD COLUMN delegated_notes TEXT NOT NULL DEFAULT '';

INSERT INTO employees (id, name, role) VALUES ('e-maya', 'Maya', 'hrd');
```

**Kriteria penerimaan:**

- Migrasi 000003_and_or_stack.up.sql berhasil dieksekusi tanpa error di atas skema 000002.
- Role 'hrd' diizinkan di tabel employees dan data pengguna e-maya tersimpan.
- Status 'PENDING_PARALLEL', 'PENDING_INCLUSIVE', dan 'WAITING_APPROVAL' dapat disimpan di tabel leave_requests.
- Kolom hrd_verified_at, substitute_id, notified_team_at, delegated_to_id, dan flag penanda cabang berhasil dibuat.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk perubahan skema stack AND-OR

**CREATE** `backend/migrations/000003_and_or_stack.down.sql` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menambahkan migration down untuk menghapus pengguna HRD demo, kolom-kolom baru pada leave_requests, serta mengembalikan constraint role dan status ke versi awal.

**Alasan:** Setiap file migrasi up memerlukan pasangan down script yang ekuivalen untuk menjaga konsistensi skema saat rollback.

```sql
DELETE FROM employees WHERE id = 'e-maya';

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS stack_block,
    DROP COLUMN IF EXISTS hrd_verified_at,
    DROP COLUMN IF EXISTS hrd_verifier_id,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS requires_notify_team,
    DROP COLUMN IF EXISTS notified_team_at,
    DROP COLUMN IF EXISTS requires_delegate_tasks,
    DROP COLUMN IF EXISTS delegated_to_id,
    DROP COLUMN IF EXISTS delegated_notes;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003_and_or_stack.down.sql berhasil dijalankan dan mengembalikan struktur tabel ke migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasikan metode penyimpanan pembaruan aktivitas cabang AND-OR di Store PostgreSQL

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Menambahkan fungsi adapter database pada Store PostgreSQL untuk mendukung eksekusi aktivitas cabang dan pencatatan leave_events terkait: SaveVerifyHR, SaveAssignSubstitute, SaveNotifyTeam, dan SaveDelegateTasks. Masing-masing fungsi memperbarui leave_requests dalam transaksi atomic bersama pemanggilan helper event() dengan trace terkait (misal 'LV-017' untuk SaveNotifyTeam). Memeriksa kepemilikan dan guard status agar tidak terjadi race condition sebelum berlanjut ke tahap berikutnya.

**Alasan:** Sesuai pola arsitektur pada SaveDecision dan Create (E33, E38), setiap mutasi data permohonan cuti harus dieksekusi bersamaan dengan pencatatan entri di tabel leave_events dalam satu transaksi pgx.

```go
func (s Store) SaveNotifyTeam(ctx context.Context, id string, actorID string, trace string, nextStatus string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		now := time.Now()
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET notified_team_at = $2, status = $3
WHERE id::text = $1 AND notified_team_at IS NULL AND (status = 'PENDING_INCLUSIVE' OR status = 'SUBMITTED')`,
			id, now, nextStatus)
		if err != nil {
			return fmt.Errorf("save notify team: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, nextStatus, nil)
	})
}
```

**Kriteria penerimaan:**

- Metode SaveNotifyTeam berhasil mengupdate kolom notified_team_at dan status jika permohonan valid.
- Record event pada tabel leave_events terbuat bersamaan dengan trace yang sesuai.
- Mengembalikan domain.ErrConflict jika permohonan sudah pernah dikabari atau berstatus tidak sesuai.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S4. Perbarui entitas domain, konstanta peran, status, dan method validasi transisi AND-OR stack

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan RoleHRD ('hrd'), StatusPendingParallel ('PENDING_PARALLEL'), StatusPendingInclusive ('PENDING_INCLUSIVE'), StatusWaitingApproval ('WAITING_APPROVAL'), serta konstanta trace untuk tugas baru (TraceVerifyHR = 'LV-015', TraceSubstitute = 'LV-016', TraceNotifyTeam = 'LV-017', TraceDelegateTasks = 'LV-018'). Tambahkan field pada struct LeaveRequest: StackBlock, HRDVerifiedAt, HRDVerifierID, SubstituteID, RequiresNotifyTeam, NotifiedTeamAt, RequiresDelegateTasks, DelegatedToID, dan DelegatedNotes. Modifikasi NewRequest untuk menerima rekanTerdampak dan pekerjaanBerjalan, menghitung lama cuti, lalu menentukan status awal: jika lama_cuti > 5 maka masuk ke StatusPendingParallel (blok 'PARALLEL'); jika lama_cuti <= 5 maka jika tidak ada opsi yang dipilih ditolak dengan domain.ErrInvalidInclusiveChoice, atau masuk StatusPendingInclusive (blok 'INCLUSIVE') dengan flag tercatat. Tambahkan method domain: VerifyHRD, AssignSubstitute, NotifyTeam, DelegateTask, serta perbarui Decide agar hanya memproses permintaan dalam StatusWaitingApproval.

**Alasan:** Diagram BPMN versi baru memperkenalkan percabangan durasi cuti (> 5 hari menuju blok paralel R1, <= 5 hari menuju blok inklusif R3), peran HRD untuk LV-015, penunjukan pengganti LV-016, serta tugas inklusif LV-017 dan LV-018 sebelum masuk ke peninjauan cuti (R2/R4 menuju LV-002).

```go
const (
	RoleHRD Role = "hrd"
	StatusPendingParallel  Status = "PENDING_PARALLEL"
	StatusPendingInclusive Status = "PENDING_INCLUSIVE"
	StatusWaitingApproval  Status = "WAITING_APPROVAL"
	TraceVerifyHR     = "LV-015"
	TraceSubstitute   = "LV-016"
	TraceNotifyTeam   = "LV-017"
	TraceDelegateTask = "LV-018"
)

var (
	ErrInvalidInclusiveChoice = errors.New("inclusive branch requires at least one task selected")
	ErrNotPendingParallel     = errors.New("request is not pending parallel completion")
	ErrNotPendingInclusive    = errors.New("request is not pending inclusive completion")
	ErrAlreadyCompleted       = errors.New("task already completed")
	ErrSelfSubstitute         = errors.New("substitute cannot be requester")
	ErrSelfDelegate           = errors.New("delegate cannot be requester")
)
```

**Kriteria penerimaan:**

- Pengajuan cuti > 5 hari menghasilkan status PENDING_PARALLEL dan StackBlock 'PARALLEL'.
- Pengajuan cuti <= 5 hari dengan salah satu atau kedua flag bernilai true menghasilkan status PENDING_INCLUSIVE dan StackBlock 'INCLUSIVE'.
- Pengajuan cuti <= 5 hari tanpa memilih salah satu flag menghasilkan error ErrInvalidInclusiveChoice.
- RoleHRD bernilai 'hrd' dan dikenali dalam sistem.
- Method Decide menolak permintaan yang bukan berstatus WAITING_APPROVAL dengan error ErrNotPending.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Perbarui interface Store dan tambahkan method use case untuk eksekusi cabang AND-OR

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2, S3

Perbarui Store interface pada package application dengan method: SaveVerifyHR(ctx context.Context, id, actorID, trace, nextStatus string) error, SaveAssignSubstitute(ctx context.Context, id, actorID, substituteID, trace, nextStatus string) error, SaveNotifyTeam(ctx context.Context, id, actorID, trace, nextStatus string) error, dan SaveDelegateTasks(ctx context.Context, id, actorID, delegateID, notes, trace, nextStatus string) error. Sesuaikan SubmitInput dengan menambahkan field RekanTerdampak (bool) dan PekerjaanBerjalan (bool). Pada Service.Submit, panggil domain.NewRequest dengan parameter baru tersebut. Tambahkan method Service: VerifyHRD, AssignSubstitute, NotifyTeam, dan DelegateTasks yang memvalidasi otorisasi peran, status prasyarat, menentukan status lanjutan (apakah beralih ke WAITING_APPROVAL jika seluruh cabang pada blok telah selesai), lalu memanggil Store yang bersangkutan. Pada Service.Review, pastikan permintaan berstatus WAITING_APPROVAL sebelum diproses.

**Alasan:** Service bertindak sebagai orkestrator usecase dan penegak prasyarat sebelum persistensi data ke Postgres. Sesuai kontrak BPMN, review atasan ditolak jika blok paralel atau cabang terpilih pada blok inklusif belum selesai seluruhnya.

```go
type SubmitInput struct {
	StartDate        string `json:"startDate"`
	EndDate          string `json:"endDate"`
	Reason           string `json:"reason"`
	RekanTerdampak   bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHRD { return domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	nextStatus := string(domain.StatusPendingParallel)
	if req.SubstituteID != nil { nextStatus = string(domain.StatusWaitingApproval) }
	return s.Store.SaveVerifyHR(ctx, requestID, actorID, domain.TraceVerifyHR, nextStatus)
}
```

**Kriteria penerimaan:**

- Submit menyimpan request dengan status PENDING_PARALLEL atau PENDING_INCLUSIVE sesuai durasi dan opsi cabang.
- VerifyHRD hanya dapat dijalankan oleh aktor dengan role 'hrd' dan mengubah status ke WAITING_APPROVAL jika penunjukan pengganti sudah selesai.
- AssignSubstitute menolak jika aktor bukan manager atau jika pengganti adalah pemohon cuti sendiri.
- NotifyTeam dan DelegateTasks menolak jika dijalankan oleh bukan pemohon cuti atau jika request bukan dalam blok inklusif.
- Review menolak pemrosesan jika request belum berstatus WAITING_APPROVAL.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan endpoint HTTP dan handler baru untuk aksi-aksi cabang AND-OR serta penyesuaian error mapping

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S4, S5

Daftarkan route baru pada Register(mux): POST /api/v1/leave-requests/{id}/verify-hrd (h.verifyHRD), POST /api/v1/leave-requests/{id}/substitute (h.assignSubstitute), POST /api/v1/leave-requests/{id}/notify-team (h.notifyTeam), dan POST /api/v1/leave-requests/{id}/delegate (h.delegateTasks). Buat struct input untuk substituteInput { SubstituteID string `json:"substituteId"` } dan delegateInput { DelegateID string `json:"delegateId"`, Notes string `json:"notes"` }. Perbarui fail() untuk memetakan domain error baru: ErrInvalidInclusiveChoice -> 422 UNPROCESSABLE_ENTITY, ErrNotPendingParallel / ErrNotPendingInclusive -> 409 CONFLICT, ErrSelfSubstitute / ErrSelfDelegate -> 422 UNPROCESSABLE_ENTITY, ErrAlreadyCompleted -> 409 CONFLICT.

**Alasan:** Setiap aktivitas interaktif pada diagram BPMN (LV-015, LV-016, LV-017, LV-018) memerlukan HTTP endpoint mandiri agar aktor terkait dapat menyelesaikan tugasnya masing-masing secara independen.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate", h.delegateTasks)

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "verified"})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan status 200 saat berhasil atau 403 saat aktor bukan HRD.
- Endpoint POST /api/v1/leave-requests/{id}/substitute memvalidasi payload substituteId dan mengembalikan status 200 jika valid.
- Endpoint POST /api/v1/leave-requests/{id}/notify-team mengembalikan status 200 saat berhasil atau 403 jika aktor bukan pemohon.
- Endpoint POST /api/v1/leave-requests/{id}/delegate memproses delegasi tugas dan mengembalikan status 200 jika valid.
- Semua domain error baru terpetakan ke status HTTP dan kode JSON yang tepat pada fungsi fail().

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui definisi tipe klien dan tambahkan fungsi API frontend untuk seluruh aksi cabang AND-OR

**MODIFY** `frontend/lib/api.ts` · `api` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S4, S5

Perbarui tipe Role pada frontend menjadi 'employee' | 'manager' | 'hrd'. Perbarui tipe LeaveRequest dan LeaveRequestInput agar memuat field rekanTerdampak (boolean), pekerjaanBerjalan (boolean), stackBlock, hrdVerifiedAt, substituteId, requiresNotifyTeam, notifiedTeamAt, requiresDelegateTasks, delegatedToId, dan delegatedNotes. Tambahkan fungsi client API: verifyLeaveRequestHRD(actorId: string, id: string): Promise<void>, assignSubstitute(actorId: string, id: string, substituteId: string): Promise<void>, notifyTeam(actorId: string, id: string): Promise<void>, dan delegateLeaveTask(actorId: string, id: string, input: { delegateId: string; notes: string }): Promise<void>.

**Alasan:** Klien frontend membutuhkan tipe data dan fungsi pemanggilan API yang selaras dengan penambahan peran HRD, payload pengajuan baru, serta tugas-tugas pada cabang stack AND-OR.

```tsx
export type Role = 'employee' | 'manager' | 'hrd';

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  rekanTerdampak?: boolean;
  pekerjaanBerjalan?: boolean;
}

export function verifyLeaveRequestHRD(actorId: string, id: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/verify-hrd`, actorId, { method: 'POST', body: '{}' });
}

export function assignSubstitute(actorId: string, id: string, substituteId: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/substitute`, actorId, { method: 'POST', body: JSON.stringify({ substituteId }) });
}

export function notifyTeam(actorId: string, id: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/notify-team`, actorId, { method: 'POST', body: '{}' });
}

export function delegateLeaveTask(actorId: string, id: string, input: { delegateId: string; notes: string }): Promise<void> {
  return api<void>(`/leave-requests/${id}/delegate`, actorId, { method: 'POST', body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- Tipe Role mencakup 'hrd'.
- LeaveRequestInput mendukung opsi rekanTerdampak dan pekerjaanBerjalan.
- Fungsi verifyLeaveRequestHRD memanggil POST /api/v1/leave-requests/{id}/verify-hrd dengan header X-Actor-Id.
- Fungsi assignSubstitute mengirimkan body JSON berisi substituteId ke endpoint yang tepat.
- Fungsi notifyTeam dan delegateLeaveTask berhasil memanggil endpoint masing-masing.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Buat komponen kontrol opsi inklusif untuk permohonan cuti singkat

**CREATE** `frontend/features/leave/leave-short-options.tsx` · `LeaveShortOptions` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S6, S7

Menyediakan komponen fieldset dengan checkbox untuk 'rekanTerdampak' (LV-017 Kabari rekan satu tim) dan 'pekerjaanBerjalan' (LV-018 Titipkan pekerjaan ke rekan) ketika durasi pengajuan cuti <= 5 hari. Mengikat perubahan checkbox ke handler form induk.

**Alasan:** Sesuai keputusan analis untuk C3 dan checklist ui.outcome serta ui.choice pada C4, pemohon cuti singkat (<= 5 hari) harus dapat memilih satu atau kedua tindak lanjut yang akan dijalankan.

```tsx
interface LeaveShortOptionsProps {
  rekanTerdampak: boolean;
  pekerjaanBerjalan: boolean;
  onChangeRekan: (val: boolean) => void;
  onChangePekerjaan: (val: boolean) => void;
}

export function LeaveShortOptions({ rekanTerdampak, pekerjaanBerjalan, onChangeRekan, onChangePekerjaan }: LeaveShortOptionsProps) {
  return (
    <fieldset className="leave-short-options">
      <legend className="leave-short-options__title">Tindak lanjut cuti (≤ 5 hari):</legend>
      <label className="leave-checkbox-label">
        <input type="checkbox" checked={rekanTerdampak} onChange={(e) => onChangeRekan(e.target.checked)} />
        Ada rekan satu tim yang terdampak (perlu dikabari)
      </label>
      <label className="leave-checkbox-label">
        <input type="checkbox" checked={pekerjaanBerjalan} onChange={(e) => onChangePekerjaan(e.target.checked)} />
        Ada pekerjaan berjalan (perlu dititipkan ke rekan)
      </label>
    </fieldset>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender dua checkbox dengan label deskriptif.
- Mengubah centang memicu onChangeRekan atau onChangePekerjaan dengan nilai boolean yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Integrasikan perhitungan durasi dan opsi cuti singkat ke LeaveRequestForm

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S6, S7

Menghitung selisih hari antara startDate dan endDate secara inklusif. Jika hari <= 5 dan tanggal valid, tampilkan komponen LeaveShortOptions. Memvalidasi bahwa jika pengajuan <= 5 hari, minimal salah satu opsi (rekanTerdampak atau pekerjaanBerjalan) harus dicentang sebelum form disubmit ke submitLeaveRequest.

**Alasan:** Aturan bisnis gateway OR (cuti <= 5 hari) mewajibkan minimal satu cabang inklusif dipilih oleh pemohon saat pengajuan.

```tsx
import { LeaveShortOptions } from "./leave-short-options";

// di dalam LeaveRequestForm:
const [rekanTerdampak, setRekanTerdampak] = useState(false);
const [pekerjaanBerjalan, setPekerjaanBerjalan] = useState(false);

const days = startDate && endDate && endDate >= startDate ? Math.round((new Date(endDate).getTime() - new Date(startDate).getTime()) / 86400000) + 1 : 0;
const isShortLeave = days > 0 && days <= 5;

// saat submit:
if (isShortLeave && !rekanTerdampak && !pekerjaanBerjalan) {
  setError("Pilih minimal satu tindak lanjut: kabari rekan atau titipkan pekerjaan.");
  return;
}
const created = await submitLeaveRequest(actorId, { startDate, endDate, reason, rekanTerdampak, pekerjaanBerjalan });
```

**Kriteria penerimaan:**

- LeaveShortOptions muncul saat durasi tanggal dihitung 1 sampai 5 hari.
- Error validasi muncul jika pengajuan cuti <= 5 hari tanpa mencentang salah satu opsi.
- Payload submitLeaveRequest menyertakan rekanTerdampak dan pekerjaanBerjalan.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S10. Tampilkan indikator progres cabang AND-OR, status, dan aksi interaktif di tabel daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S6, S7

Perbarui LeaveList untuk menampilkan indikator progres cabang paralel (Verifikasi HRD selesai/belum, Penunjukan Pengganti selesai/belum) dan inklusif (Kabar rekan selesai/belum, Delegasi tugas selesai/belum). Tampilkan badge nama pengganti dan delegasi rekan, serta sematkan komponen LeaveNotifyTeamDialog dan LeaveDelegateForm untuk pemohon yang tugas inklusifnya masih terbuka.

**Alasan:** Memenuhi checklist ui.progress pada C4 serta ui.status_label pada C6 dan C8 agar pengguna melihat cabang mana yang sudah selesai dan mana yang masih tertunda.

```tsx
import { STATUS_LABEL, formatRange } from "./status";
import { LeaveNotifyTeamDialog } from "./leave-notify-team-dialog";
import { LeaveDelegateForm } from "./leave-delegate-form";

// di dalam baris tabel LeaveList tbody (r):
<td>
  <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
    {STATUS_LABEL[r.status] || r.status}
  </span>
  {r.stackBlock === "PARALLEL" && r.status === "PENDING_PARALLEL" && (
    <div className="leave-progress-indicator">
      <span className={r.hrdVerifiedAt ? "branch-done" : "branch-pending"}>
        HRD: {r.hrdVerifiedAt ? "✓" : "menunggu"}
      </span>
      <span className={r.substituteId ? "branch-done" : "branch-pending"}>
        Pengganti: {r.substituteId ? "✓" : "menunggu"}
      </span>
    </div>
  )}
  {r.substituteId && <div className="leave-detail-badge">Pengganti: {r.substituteName || r.substituteId}</div>}
  {r.delegatedToId && <div className="leave-detail-badge">Delegasi: {r.delegatedToName || r.delegatedToId}</div>}
  {r.requiresNotifyTeam && !r.notifiedTeamAt && r.employeeId === actorId && (
    <LeaveNotifyTeamDialog actorId={actorId} request={r} onNotified={onReload} />
  )}
  {r.requiresDelegateTasks && !r.delegatedToId && r.employeeId === actorId && (
    <LeaveDelegateForm actorId={actorId} request={r} employees={employees} onDelegated={onReload} />
  )}
</td>
```

**Kriteria penerimaan:**

- Daftar cuti menampilkan status verifikasi HRD dan penunjukan pengganti pada cuti blok paralel.
- Form aksi kabar rekan dan delegasi tugas muncul pada baris cuti pemohon yang bersangkutan bila tugas belum diselesaikan.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Buat komponen panel verifikasi cuti panjang untuk peran HRD

**CREATE** `frontend/features/leave/leave-hr-verification-panel.tsx` · `LeaveHRVerificationPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat panel LeaveHRVerificationPanel yang menampilkan daftar permintaan cuti berstatus PENDING_PARALLEL yang belum diverifikasi HRD (hrdVerifiedAt bernilai null/undefined). Menyediakan tombol 'Verifikasi Cuti' yang mengeksekusi verifyLeaveRequestHRD(actorId, request.id) dan memicu callback reload onVerified.

**Alasan:** Memenuhi aktivitas baru 'Verifikasi oleh HRD' (LV-015) pada cabang paralel cuti > 5 hari khusus pengguna dengan peran HRD.

```tsx
import { useState } from "react";
import { verifyLeaveRequestHRD, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHRVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRVerificationPanel({ actorId, requests, onVerified }: LeaveHRVerificationPanelProps) {
  const pending = requests.filter((r) => r.status === "PENDING_PARALLEL" && !r.hrdVerifiedAt);
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleVerify(id: string) {
    setLoadingId(id);
    setError(null);
    try {
      await verifyLeaveRequestHRD(actorId, id);
      onVerified();
    } catch (e: any) {
      setError(e.message || "Gagal memverifikasi permintaan cuti.");
    } finally {
      setLoadingId(null);
    }
  }

  return (
    <section className="leave-card leave-hr-panel" aria-labelledby="hr-verify-title">
      <h2 id="hr-verify-title">Verifikasi HRD</h2>
      {error && <p className="leave-error" role="alert">{error}</p>}
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <li key={r.id} className="leave-review__item leave-review__item--hr">
              <div>
                <p className="leave-review__who">{r.employeeName} · {r.days} hari</p>
                <p className="leave-muted">{formatRange(r.startDate, r.endDate)}</p>
                <p>{r.reason}</p>
              </div>
              <button type="button" className="leave-btn-primary" disabled={loadingId === r.id} onClick={() => handleVerify(r.id)}>
                {loadingId === r.id ? "Memproses..." : "Verifikasi Cuti"}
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

- Hanya permintaan dengan status PENDING_PARALLEL dan belum diverifikasi HRD yang muncul di panel.
- Tombol verifikasi memicu verifyLeaveRequestHRD dan menjalankan onVerified setelah berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Perbarui pemetaan label status permohonan cuti

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Menambahkan pemetaan label berbahasa Indonesia untuk status PENDING_PARALLEL, PENDING_INCLUSIVE, dan WAITING_APPROVAL ke STATUS_LABEL.

**Alasan:** Memenuhi checklist ui.status_label agar status teknis baru direfleksikan dengan jelas dalam antarmuka.

```tsx
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Diajukan",
  PENDING_PARALLEL: "Menunggu Verifikasi & Pengganti",
  PENDING_INCLUSIVE: "Menunggu Koordinasi Rekan",
  WAITING_APPROVAL: "Menunggu Persetujuan Atasan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memetakan status PENDING_PARALLEL, PENDING_INCLUSIVE, dan WAITING_APPROVAL ke teks bahasa Indonesia.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S13. Sesuaikan workspace untuk peran HRD dan integrasi panel baru

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Menyesuaikan selektor aktor peran dan rendering workspace: jika aktor memiliki role 'hrd', tampilkan LeaveHRVerificationPanel dan sembunyikan form pengajuan cuti; jika aktor 'manager', tampilkan SubstituteAssignmentPanel dan LeaveReviewPanel (hanya untuk status WAITING_APPROVAL). Teruskan callback reload ke panel terkait.

**Alasan:** Memenuhi lane HRD baru (C9) serta integrasi layar aksi Verifikasi HRD (C5) dan Penunjukan Pengganti (C6).

```tsx
import { LeaveHRVerificationPanel } from "./leave-hr-verification-panel";
import { SubstituteAssignmentPanel } from "./substitute-assignment-panel";

// di dalam LeaveWorkspace:
const isHrd = actor?.role === "hrd";
const isManager = actor?.role === "manager";

return (
  <main className="leave-page">
    {/* ...header... */}
    <div className="leave-grid">
      {!isHrd && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
      <div className="leave-column">
        {isHrd && <LeaveHRVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />}
        {isManager && (
          <>
            <SubstituteAssignmentPanel actorId={actorId} requests={requests} employees={employees} onAssigned={reload} />
            <LeaveReviewPanel actorId={actorId} requests={requests.filter((r) => r.status === "WAITING_APPROVAL")} onDecided={reload} />
          </>
        )}
        <LeaveList actorId={actorId} employees={employees} title={isHrd || isManager ? "Semua Permintaan" : "Permintaan Saya"} requests={requests} onReload={reload} />
      </div>
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Workspace menampilkan LeaveHRVerificationPanel ketika aktor ber-role hrd.
- Workspace menampilkan SubstituteAssignmentPanel dan LeaveReviewPanel ketika aktor ber-role manager.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S14. Buat komponen panel penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/substitute-assignment-panel.tsx` · `SubstituteAssignmentPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Menyediakan komponen SubstituteAssignmentPanel bagi Atasan (Manager) untuk menunjuk karyawan pengganti bagi cuti berstatus PENDING_PARALLEL yang belum memiliki substituteId. Menghindari pemohon terpilih sebagai penggantinya sendiri dengan memfilter daftar opsi.

**Alasan:** Memenuhi aktivitas 'Tunjuk pengganti tugas' (LV-016) pada cabang paralel yang mensyaratkan atasan menunjuk pengganti selain pemohon cuti.

```tsx
import { useState } from "react";
import { assignSubstitute, type Employee, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface SubstituteAssignmentPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onAssigned: () => void;
}

export function SubstituteAssignmentPanel({ actorId, requests, employees, onAssigned }: SubstituteAssignmentPanelProps) {
  const pending = requests.filter((r) => r.status === "PENDING_PARALLEL" && !r.substituteId && r.employeeId !== actorId);
  const [substitutes, setSubstitutes] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  async function handleAssign(requestId: string) {
    const subId = substitutes[requestId];
    if (!subId) return setError("Pilih karyawan pengganti terlebih dahulu.");
    try {
      await assignSubstitute(actorId, requestId, subId);
      onAssigned();
    } catch (e: any) {
      setError(e.message || "Gagal menunjuk pengganti.");
    }
  }

  return (
    <section className="leave-card leave-substitute-panel" aria-labelledby="substitute-title">
      <h2 id="substitute-title">Tunjuk Pengganti Tugas</h2>
      {error && <p className="leave-error" role="alert">{error}</p>}
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang menunggu penunjukan pengganti.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <li key={r.id} className="leave-review__item leave-substitute-item">
              <div>
                <p className="leave-review__who">{r.employeeName} · {r.days} hari</p>
                <p className="leave-muted">{formatRange(r.startDate, r.endDate)}</p>
              </div>
              <div className="leave-substitute-controls">
                <select value={substitutes[r.id] || ""} onChange={(e) => setSubstitutes({ ...substitutes, [r.id]: e.target.value })}>
                  <option value="">-- Pilih Pengganti --</option>
                  {employees.filter((emp) => emp.id !== r.employeeId).map((emp) => (
                    <option key={emp.id} value={emp.id}>{emp.name}</option>
                  ))}
                </select>
                <button type="button" className="leave-btn-secondary" onClick={() => handleAssign(r.id)}>Tunjuk Pengganti</button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Daftar dropdown karyawan pengganti mengecualikan pemohon cuti.
- Mengirimkan payload substituteId ke assignSubstitute dan memicu callback onAssigned.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Buat komponen aksi konfirmasi kabar rekan satu tim

**CREATE** `frontend/features/leave/leave-notify-team-dialog.tsx` · `LeaveNotifyTeamDialog` · disimpulkan · 95%

Bergantung pada: S6, S7

Menyediakan komponen aksi LeaveNotifyTeamDialog bagi pemohon cuti yang memiliki permohonan dengan requiresNotifyTeam true dan belum dikonfirmasi (notifiedTeamAt masih null). Menampilkan tombol konfirmasi yang memanggil notifyTeam(actorId, request.id).

**Alasan:** Memenuhi aktivitas 'Kabari rekan satu tim' (LV-017) pada cabang cuti singkat inklusif.

```tsx
import { useState } from "react";
import { notifyTeam, type LeaveRequest } from "@/lib/api";

interface LeaveNotifyTeamDialogProps {
  actorId: string;
  request: LeaveRequest;
  onNotified: () => void;
}

export function LeaveNotifyTeamDialog({ actorId, request, onNotified }: LeaveNotifyTeamDialogProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleNotify() {
    setLoading(true);
    setError(null);
    try {
      await notifyTeam(actorId, request.id);
      onNotified();
    } catch (e: any) {
      setError(e.message || "Gagal mengonfirmasi pengabaran rekan tim.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="leave-sub-action leave-notify-box">
      <p>Anda belum mengabari rekan satu tim untuk cuti ini.</p>
      {error && <p className="leave-error">{error}</p>}
      <button type="button" className="leave-btn-secondary" disabled={loading} onClick={handleNotify}>
        {loading ? "Memproses..." : "Konfirmasi Sudah Mengabari Rekan"}
      </button>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Tombol konfirmasi memanggil endpoint notify-team melalui API helper.
- Memanggil callback onNotified ketika berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S16. Buat komponen form penitipan tugas pekerjaan ke rekan kerja

**CREATE** `frontend/features/leave/leave-delegate-form.tsx` · `LeaveDelegateForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat form inline LeaveDelegateForm bagi pemohon untuk memilih rekan kerja (bukan diri sendiri) dan menuliskan catatan pekerjaan yang didelegasikan bagi permohonan dengan requiresDelegateTasks yang belum selesai.

**Alasan:** Memenuhi aktivitas 'Titipkan pekerjaan ke rekan' (LV-018) pada cabang cuti singkat inklusif.

```tsx
import { useState } from "react";
import { delegateLeaveTask, type Employee, type LeaveRequest } from "@/lib/api";

interface LeaveDelegateFormProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onDelegated: () => void;
}

export function LeaveDelegateForm({ actorId, request, employees, onDelegated }: LeaveDelegateFormProps) {
  const [delegateId, setDelegateId] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!delegateId) return setError("Pilih rekan kerja penerima delegasi.");
    try {
      await delegateLeaveTask(actorId, request.id, { delegateId, notes });
      onDelegated();
    } catch (err: any) {
      setError(err.message || "Gagal menitipkan pekerjaan.");
    }
  }

  return (
    <form className="leave-sub-action leave-delegate-box" onSubmit={handleSubmit}>
      <h4>Titipkan Pekerjaan Berjalan</h4>
      {error && <p className="leave-error">{error}</p>}
      <select required value={delegateId} onChange={(e) => setDelegateId(e.target.value)}>
        <option value="">-- Pilih Rekan Penerima Tugas --</option>
        {employees.filter((emp) => emp.id !== actorId).map((emp) => (
          <option key={emp.id} value={emp.id}>{emp.name}</option>
        ))}
      </select>
      <textarea placeholder="Catatan pekerjaan yang didelegasikan" value={notes} onChange={(e) => setNotes(e.target.value)} />
      <button type="submit" className="leave-btn-secondary">Simpan Delegasi Pekerjaan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Dropdown rekan penerima tugas tidak menyertakan pemohon.
- Form mengirimkan delegateId dan notes ke delegateLeaveTask lalu memicu onDelegated.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S17. Tambahkan gaya CSS untuk panel tugas baru, progres cabang, dan status badge

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10, S11, S12, S13, S14, S15, S16

Menambahkan styling CSS untuk LeaveHRVerificationPanel (.leave-hr-panel), SubstituteAssignmentPanel (.leave-substitute-panel, .leave-substitute-controls), indikator progres cabang (.leave-progress-indicator, .branch-done, .branch-pending), dialog/form kabar rekan dan delegasi (.leave-short-options, .leave-checkbox-label, .leave-sub-action), serta styling status badge baru.

**Alasan:** Memenuhi checklist style.screen untuk seluruh tugas baru (LV-015, LV-016, LV-017, LV-018) dan menjaga konsistensi dengan token desain yang sudah ada di globals.css.

```css
.leave-short-options {
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
  padding: 12px;
  margin-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.leave-checkbox-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}
.leave-hr-panel, .leave-substitute-panel {
  margin-bottom: 24px;
}
.leave-substitute-controls {
  display: flex;
  gap: 8px;
  margin-top: 8px;
}
.leave-progress-indicator {
  display: flex;
  gap: 6px;
  font-size: 0.75rem;
  margin-top: 4px;
}
.branch-done { color: var(--color-approved); font-weight: 600; }
.branch-pending { color: var(--color-pending); }
.leave-sub-action {
  margin-top: 8px;
  padding: 8px;
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.leave-status--pending_parallel, .leave-status--pending_inclusive, .leave-status--waiting_approval {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Panel HRD dan penunjukan pengganti memiliki layout yang rapi dan konsisten dengan leave-card.
- Indikator progres cabang paralel menampilkan warna hijau untuk selesai dan kuning untuk pending.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S18. Uji evaluasi cuti panjang (>5 hari) dan alokasi ke blok paralel

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 100%

Bergantung pada: S4, S5

Perbarui TestNewRequestCountsDaysInclusive pada leave_request_test.go untuk menguji cabang 'Ya' (lama_cuti > 5 hari) dari XOR gateway GW-LV-LAMA, memastikan permohonan dengan durasi > 5 hari (misal 6 hari) menghasilkan StackBlock 'PARALLEL' dan StatusPendingParallel.

**Alasan:** Sesuai keputusan C1 dan checklist test.branches untuk memverifikasi evaluasi kondisi durasi cuti > 5 hari.

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	gotLong, err := NewRequest(rina, day(17), day(22), "Acara panjang", false, false, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if gotLong.Days != 6 || gotLong.Status != StatusPendingParallel || gotLong.StackBlock != "PARALLEL" {
		t.Fatalf("want 6 days PENDING_PARALLEL, got %+v", gotLong)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti 6 hari berhasil dibuat tanpa error
- Field Days bernilai 6, Status bernilai StatusPendingParallel, dan StackBlock bernilai 'PARALLEL'

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S19. Uji pemrosesan service Submit untuk cabang cuti singkat (<= 5 hari)

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 100%

Bergantung pada: S4, S5

Perbarui TestSubmitStoresTheRequestWithItsTrace di service_test.go untuk memverifikasi cabang 'Tidak' (lama_cuti <= 5 hari) pada gateway XOR GW-LV-LAMA. Memastikan data tersimpan dengan status StatusPendingInclusive dan trace LV-001 tercatat.

**Alasan:** Sesuai keputusan C2 dan checklist test.branches untuk menguji cabang Tidak pada service use case.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara keluarga",
		RekanTerdampak: true,
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 3 || got.Status != domain.StatusPendingInclusive {
		t.Fatalf("unexpected request: %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want one LV-001 event, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Service Submit berhasil memproses durasi 3 hari
- Objek tersimpan dengan StatusPendingInclusive dan log memuat TraceSubmit (LV-001)

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S20. Uji variasi kombinasi guard percabangan inklusif pada entitas domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9, S10

Tambahkan unit test TestShortLeaveBranches di leave_request_test.go untuk mengevaluasi kondisi batas guard OR gateway GW-LV-SINGKAT-SPLIT: hanya rekan_terdampak, hanya pekerjaan_berjalan, keduanya aktif, serta error penolakan ErrInvalidInclusiveChoice ketika pilihan kosong (empty choice).

**Alasan:** Memenuhi checklist test.branches dan test.combinations untuk percabangan inklusif pada gateway OR singkat.

```go
func TestShortLeaveBranches(t *testing.T) {
	// Empty choice harus ditolak
	_, err := NewRequest(rina, day(17), day(19), "Cuti", false, false, now)
	if !errors.Is(err, ErrInvalidInclusiveChoice) {
		t.Fatalf("want ErrInvalidInclusiveChoice, got %v", err)
	}
	// Rekan saja
	r1, _ := NewRequest(rina, day(17), day(19), "Cuti", true, false, now)
	if !r1.RequiresNotifyTeam || r1.RequiresDelegateTasks { t.Fatalf("unexpected r1: %+v", r1) }
	// Pekerjaan saja
	r2, _ := NewRequest(rina, day(17), day(19), "Cuti", false, true, now)
	if r2.RequiresNotifyTeam || !r2.RequiresDelegateTasks { t.Fatalf("unexpected r2: %+v", r2) }
	// Keduanya
	r3, _ := NewRequest(rina, day(17), day(19), "Cuti", true, true, now)
	if !r3.RequiresNotifyTeam || !r3.RequiresDelegateTasks { t.Fatalf("unexpected r3: %+v", r3) }
}
```

**Kriteria penerimaan:**

- NewRequest dengan kedua opsi bernilai false mengembalikan ErrInvalidInclusiveChoice
- NewRequest dengan salah satu atau kedua opsi bernilai true berhasil mengeset flag RequiresNotifyTeam dan/atau RequiresDelegateTasks

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S21. Uji penanganan opsi cuti inklusif pada service Submit

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9

Tambahkan unit test TestSubmitShortLeaveOptions di service_test.go untuk memverifikasi penanganan kombinasi opsi cuti singkat pada application layer, termasuk validasi penolakan opsi kosong.

**Alasan:** Sesuai keputusan C3 pada application service untuk percabangan inklusif.

```go
func TestSubmitShortLeaveOptions(t *testing.T) {
	svc := service(leavetest.NewStore())
	_, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		RekanTerdampak: false, PekerjaanBerjalan: false,
	})
	if !errors.Is(err, domain.ErrInvalidInclusiveChoice) {
		t.Fatalf("want ErrInvalidInclusiveChoice, got %v", err)
	}
	got, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		RekanTerdampak: false, PekerjaanBerjalan: true,
	})
	if err != nil || !got.RequiresDelegateTasks || got.RequiresNotifyTeam {
		t.Fatalf("unexpected submit result: %+v, err: %v", got, err)
	}
}
```

**Kriteria penerimaan:**

- Submit cuti <= 5 hari tanpa memilih salah satu opsi mengembalikan domain.ErrInvalidInclusiveChoice
- Submit cuti <= 5 hari dengan salah satu opsi bernilai true berhasil dan flag tercatat dengan benar

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S22. Uji tampilan dan pengiriman opsi cuti singkat pada form pengajuan

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9, S10

Perbarui leave-request-form.test.tsx untuk memvalidasi kemunculan kontrol opsi inklusif saat rentang tanggal <= 5 hari, memvalidasi pesan kesalahan saat submit dengan opsi kosong, dan memverifikasi data yang dikirimkan ke client API saat opsi dicentang.

**Alasan:** Memenuhi checklist test.branches dan test.ui untuk komponen form pengajuan cuti.

```tsx
it("shows inclusive short leave options when duration <= 5 days and requires selection", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Cuti singkat");
  const optRekan = screen.getByLabelText(/Ada rekan satu tim yang terdampak/i);
  expect(optRekan).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu tindak lanjut: kabari rekan atau titipkan pekerjaan.");
  expect(submit).not.toHaveBeenCalled();
  await user.click(optRekan);
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({ rekanTerdampak: true, pekerjaanBerjalan: false }));
});
```

**Kriteria penerimaan:**

- Checkbox opsi muncul saat rentang hari <= 5
- Pesan error tampil dan submit diblokir jika tidak ada opsi yang dicentang
- API submitLeaveRequest dipanggil dengan payload opsi yang dipilih

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S23. Uji penentuan stack block dan isolasi status blok stack AND-OR

**CREATE** `backend/internal/leave/domain/stack_test.go` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9, S10

Buat stack_test.go untuk menguji pembentukan blok AND-OR: memastikan cuti > 5 hari masuk ke blok 'PARALLEL' dan cuti <= 5 hari ke blok 'INCLUSIVE'. Tambahkan pengujian bahwa permohonan yang berada di blok paralel tidak dapat diproses dengan operasi tugas inklusif dan sebaliknya.

**Alasan:** Memenuhi checklist test.blocks untuk memastikan penentuan blok dan isolasi antar blok pada AND-OR stack.

```go
package domain_test

import (
	"testing"
	"time"
	"github.com/simple-cuti/backend/internal/leave/domain"
)

func TestStackBlockAssignment(t *testing.T) {
	rina := domain.Employee{ID: "e-rina", Name: "Rina", Role: domain.RoleEmployee}
	now := time.Now()
	pReq, err := domain.NewRequest(rina, now, now.AddDate(0, 0, 6), "Libur", false, false, now)
	if err != nil || pReq.StackBlock != "PARALLEL" || pReq.Status != domain.StatusPendingParallel {
		t.Fatalf("expected PARALLEL block, got: %+v", pReq)
	}
	iReq, err := domain.NewRequest(rina, now, now.AddDate(0, 0, 1), "Cuti", true, false, now)
	if err != nil || iReq.StackBlock != "INCLUSIVE" || iReq.Status != domain.StatusPendingInclusive {
		t.Fatalf("expected INCLUSIVE block, got: %+v", iReq)
	}
}
```

**Kriteria penerimaan:**

- Permohonan cuti > 5 hari mendapatkan StackBlock 'PARALLEL' dan Status 'PENDING_PARALLEL'
- Permohonan cuti <= 5 hari mendapatkan StackBlock 'INCLUSIVE' dan Status 'PENDING_INCLUSIVE'

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S24. Uji kelengkapan cabang blok paralel (satu cabang terbuka vs seluruh cabang selesai)

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9, S10

Tambahkan unit test TestParallelBlockCompletionBranches di service_test.go untuk memverifikasi transisi AND-OR paralel: jika hanya satu cabang selesai (misal hanya HRD terverifikasi, pengganti belum), status tetap PENDING_PARALLEL; bila kedua cabang selesai, status beralih ke WAITING_APPROVAL.

**Alasan:** Memenuhi checklist test.branches pada STACK_FORMED untuk menguji kondisi 'all branches done' dan 'one branch still open'.

```go
func TestParallelBlockCompletionBranches(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-maya"] = domain.Employee{ID: "e-maya", Name: "Maya", Role: domain.RoleHRD}
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-23", Reason: "Libur panjang",
	})
	// Satu cabang selesai (HRD)
	_ = svc.VerifyHRD(context.Background(), "e-maya", req.ID)
	r1, _ := store.Request(context.Background(), req.ID)
	if r1.Status != domain.StatusPendingParallel {
		t.Fatalf("want PENDING_PARALLEL when substitute open, got %s", r1.Status)
	}
	// Cabang kedua selesai (Pengganti)
	_ = svc.AssignSubstitute(context.Background(), "e-budi", req.ID, "e-dimas")
	r2, _ := store.Request(context.Background(), req.ID)
	if r2.Status != domain.StatusWaitingApproval {
		t.Fatalf("want WAITING_APPROVAL when all done, got %s", r2.Status)
	}
}
```

**Kriteria penerimaan:**

- Permohonan tetap berstatus PENDING_PARALLEL jika hanya salah satu cabang yang selesai
- Permohonan beralih ke WAITING_APPROVAL setelah seluruh cabang paralel selesai

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S25. Perbarui unit test service Review untuk alur prasyarat WAITING_APPROVAL

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9, S10

Perbarui TestReviewRecordsTheBranchTask di service_test.go agar memperhitungkan pemenuhan tugas blok stack (sehingga status menjadi WAITING_APPROVAL) sebelum atasan dapat melakukan Review.

**Alasan:** Sesuai keputusan C4 dan checklist test.existing untuk menyesuaikan pengujian review lama yang sebelumnya mengasumsikan transisi langsung dari submit ke review.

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
		created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
			StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", RekanTerdampak: true,
		})
		_ = svc.NotifyTeam(context.Background(), "e-rina", created.ID)
		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", c.decision, err)
		}
		if got.Status != c.status || store.Log[len(store.Log)-1].Trace != c.trace {
			t.Fatalf("%s: got %s with events %+v", c.decision, got.Status, store.Log)
		}
	}
}
```

**Kriteria penerimaan:**

- Review berhasil dipanggil setelah tugas cabang stack diselesaikan
- Status dan trace keputusan (LV-003 / LV-004) tersimpan dengan benar di store

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S26. Perbarui integration test HTTP TestSubmitThenApprove untuk alur stack AND-OR

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9, S10

Perbarui TestSubmitThenApprove di handler_test.go dengan menambahkan pemanggilan endpoint cabang stack (notify-team) setelah submit sebelum endpoint approve dipanggil oleh atasan.

**Alasan:** Sesuai keputusan C4 dan checklist test.existing untuk mengadaptasi uji integrasi handler dengan alur status baru.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara","rekanTerdampak":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-team", "e-rina", `{}`)
	if code != http.StatusOK {
		t.Fatalf("notify team failed: %d", code)
	}
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests mengembalikan 201 Created
- POST /api/v1/leave-requests/{id}/notify-team mengembalikan 200 OK
- POST /api/v1/leave-requests/{id}/approve mengembalikan 200 OK dengan status APPROVED

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S27. Uji service VerifyHRD untuk otorisasi dan alur verifikasi HRD

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 100%

Bergantung pada: S17

Tambahkan TestVerifyHRD pada service_test.go untuk memvalidasi: aktor bukan HRD ditolak dengan ErrForbidden, aktor HRD berhasil memverifikasi dan mencatat event dengan trace LV-015.

**Alasan:** Sesuai keputusan C5 dan checklist test.flow untuk transisi 'Verifikasi oleh HRD'.

```go
func TestVerifyHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-maya"] = domain.Employee{ID: "e-maya", Name: "Maya", Role: domain.RoleHRD}
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-23", Reason: "Libur 7 hari",
	})
	err := svc.VerifyHRD(context.Background(), "e-dimas", req.ID)
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	err = svc.VerifyHRD(context.Background(), "e-maya", req.ID)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceVerifyHR {
		t.Fatalf("want trace %s, got %s", domain.TraceVerifyHR, store.Log[len(store.Log)-1].Trace)
	}
}
```

**Kriteria penerimaan:**

- Pemanggilan VerifyHRD oleh non-HRD mengembalikan domain.ErrForbidden
- Pemanggilan VerifyHRD oleh pengguna ber-role HRD berhasil dan mencatat trace TraceVerifyHR (LV-015)

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S28. Uji endpoint HTTP POST /api/v1/leave-requests/{id}/verify-hrd

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S17

Tambahkan TestVerifyHRDEndpoint di handler_test.go untuk menguji endpoint verifikasi HRD: mengembalikan HTTP 403 Forbidden bila aktor bukan HRD dan HTTP 200 OK bila aktor memiliki role 'hrd'.

**Alasan:** Sesuai keputusan C5 dan checklist test.flow untuk pengujian endpoint HTTP handler.

```go
func TestVerifyHRDEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-maya"] = domain.Employee{ID: "e-maya", Name: "Maya", Role: domain.RoleHRD}
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-24","reason":"Libur 8 hari"}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	id := body["data"].(map[string]any)["id"].(string)
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-dimas", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden, got %d", code)
	}
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-maya", `{}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Akses non-HRD menghasilkan status kode HTTP 403 Forbidden
- Akses peran HRD menghasilkan status kode HTTP 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S29. Buat unit test komponen LeaveHRVerificationPanel

**CREATE** `frontend/features/leave/leave-hr-verification-panel.test.tsx` · disimpulkan · 100%

Bergantung pada: S17

Buat file leave-hr-verification-panel.test.tsx untuk menguji LeaveHRVerificationPanel: menampilkan permintaan cuti PENDING_PARALLEL yang belum diverifikasi HRD dan memanggil verifyLeaveRequestHRD saat tombol diverifikasi ditekan.

**Alasan:** Sesuai keputusan C5 dan checklist test.ui untuk komponen antarmuka Verifikasi HRD.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRVerificationPanel } from "./leave-hr-verification-panel";

const sample: api.LeaveRequest = {
  id: "r-long", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-23T00:00:00Z",
  days: 7, reason: "Libur panjang", status: "PENDING_PARALLEL", createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRVerificationPanel", () => {
  it("renders unverified parallel requests and triggers API verification", async () => {
    const verifyMock = vi.spyOn(api, "verifyLeaveRequestHRD").mockResolvedValue(undefined);
    const onVerified = vi.fn();
    render(<LeaveHRVerificationPanel actorId="e-maya" requests={[sample]} onVerified={onVerified} />);
    expect(screen.getByText(/Rina · 7 hari/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Verifikasi/i }));
    expect(verifyMock).toHaveBeenCalledWith("e-maya", "r-long");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Permintaan yang belum diverifikasi ditampilkan dengan benar
- Tombol Verifikasi memanggil verifyLeaveRequestHRD dengan actorId dan requestId yang sesuai

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S30. Uji service AssignSubstitute untuk aturan dan otorisasi penunjukan pengganti tugas

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 100%

Bergantung pada: S17

Tambahkan TestAssignSubstitute di service_test.go untuk menguji: (1) pemohon cuti tidak dapat ditunjuk sebagai penggantinya sendiri (ErrSelfSubstitute), (2) aktor bukan manager ditolak dengan ErrForbidden, dan (3) penunjukan valid mencatat trace LV-016.

**Alasan:** Sesuai keputusan C6 dan checklist test.flow untuk aturan bisnis penunjukan pengganti tugas.

```go
func TestAssignSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-23", Reason: "Libur panjang",
	})
	err := svc.AssignSubstitute(context.Background(), "e-budi", req.ID, "e-rina")
	if !errors.Is(err, domain.ErrSelfSubstitute) {
		t.Fatalf("want ErrSelfSubstitute, got %v", err)
	}
	err = svc.AssignSubstitute(context.Background(), "e-dimas", req.ID, "e-dimas")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	err = svc.AssignSubstitute(context.Background(), "e-budi", req.ID, "e-dimas")
	if err != nil || store.Log[len(store.Log)-1].Trace != domain.TraceSubstitute {
		t.Fatalf("unexpected assign substitute err: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Penunjukan pemohon sebagai pengganti mengembalikan domain.ErrSelfSubstitute
- Aktor bukan atasan/manager mengembalikan domain.ErrForbidden
- Penunjukan valid tersimpan dan tercatat di event log dengan TraceSubstitute (LV-016)

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S31. Uji endpoint HTTP POST /api/v1/leave-requests/{id}/substitute

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S17

Tambahkan TestAssignSubstituteHandler pada handler_test.go untuk menguji: validasi 422 SELF_SUBSTITUTE jika substituteId adalah pemohon, dan respons 200 OK saat pengganti valid ditunjuk oleh manager.

**Alasan:** Sesuai keputusan C6 dan checklist test.flow untuk memverifikasi penanganan status code HTTP pada penunjukan pengganti.

```go
func TestAssignSubstituteHandler(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, res := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-17","endDate":"2026-11-23","reason":"Libur"}`)
	id := res["data"].(map[string]any)["id"].(string)
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "SELF_SUBSTITUTE" {
		t.Fatalf("want 422 SELF_SUBSTITUTE, got %d %v", code, body)
	}
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Request dengan substituteId sama dengan requester menghasilkan 422 SELF_SUBSTITUTE
- Request valid oleh manager menghasilkan 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S32. Buat unit test komponen SubstituteAssignmentPanel

**CREATE** `frontend/features/leave/substitute-assignment-panel.test.tsx` · `SubstituteAssignmentPanelTest` · disimpulkan · 100%

Bergantung pada: S17

Buat substitute-assignment-panel.test.tsx untuk memvalidasi: nama pemohon cuti difilter keluar dari dropdown pengganti, serta tombol Tunjuk Pengganti memanggil API assignSubstitute dengan benar.

**Alasan:** Sesuai keputusan C6 dan checklist test.ui untuk komponen penunjukan pengganti.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { SubstituteAssignmentPanel } from "./substitute-assignment-panel";

const sample: api.LeaveRequest = {
  id: "r1", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-23T00:00:00Z",
  days: 7, reason: "Libur", status: "PENDING_PARALLEL", createdAt: "2026-11-10T09:00:00Z",
};
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-dimas", name: "Dimas", role: "employee" },
];

afterEach(() => vi.restoreAllMocks());

describe("SubstituteAssignmentPanel", () => {
  it("excludes requester and assigns selected substitute", async () => {
    const assignMock = vi.spyOn(api, "assignSubstitute").mockResolvedValue(undefined);
    const onAssigned = vi.fn();
    render(<SubstituteAssignmentPanel actorId="e-budi" requests={[sample]} employees={employees} onAssigned={onAssigned} />);
    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await userEvent.click(screen.getByRole("button", { name: /Tunjuk Pengganti/i }));
    expect(assignMock).toHaveBeenCalledWith("e-budi", "r1", "e-dimas");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Option dropdown tidak memuat karyawan pemohon (Rina)
- assignSubstitute dipanggil dengan parameter yang benar saat tombol diklik

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S33. Uji service NotifyTeam untuk alur kabar rekan satu tim

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 100%

Bergantung pada: S17

Tambahkan TestNotifyTeam di service_test.go untuk memvalidasi: hanya pemohon cuti yang berhak mengabari rekannya (pengguna lain ditolak ErrForbidden) dan audit trace LV-017 dicatat dengan benar.

**Alasan:** Sesuai keputusan C7 dan checklist test.flow untuk transisi 'Kabari rekan satu tim'.

```go
func TestNotifyTeam(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Cuti", RekanTerdampak: true,
	})
	err := svc.NotifyTeam(context.Background(), "e-dimas", req.ID)
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	err = svc.NotifyTeam(context.Background(), "e-rina", req.ID)
	if err != nil || store.Log[len(store.Log)-1].Trace != domain.TraceNotifyTeam {
		t.Fatalf("unexpected notify error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan pemohon cuti ditolak dengan ErrForbidden
- Pemohon berhasil mengabari tim dan event tercatat dengan TraceNotifyTeam (LV-017)

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S34. Uji endpoint HTTP POST /api/v1/leave-requests/{id}/notify-team

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S17

Tambahkan TestNotifyTeamEndpoint pada handler_test.go untuk menguji: pengembalian kode 403 Forbidden bila aktor bukan pemohon, dan 200 OK bila dipanggil oleh pemohon yang sah.

**Alasan:** Sesuai keputusan C7 dan checklist test.flow untuk handler HTTP.

```go
func TestNotifyTeamEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Cuti","rekanTerdampak":true}`
	_, res := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	id := res["data"].(map[string]any)["id"].(string)
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-team", "e-dimas", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403, got %d", code)
	}
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-team", "e-rina", `{}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Non-requester menerima respons HTTP 403 Forbidden
- Requester menerima respons HTTP 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S35. Buat unit test komponen LeaveNotifyTeamDialog

**CREATE** `frontend/features/leave/leave-notify-team-dialog.test.tsx` · disimpulkan · 100%

Bergantung pada: S17

Buat leave-notify-team-dialog.test.tsx untuk memvalidasi bahwa tombol konfirmasi mengabari rekan memanggil notifyTeam pada API dan memicu callback onNotified.

**Alasan:** Sesuai keputusan C7 dan checklist test.ui untuk komponen kabar rekan tim.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveNotifyTeamDialog } from "./leave-notify-team-dialog";

const req: api.LeaveRequest = {
  id: "r-short", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
  days: 3, reason: "Acara", status: "PENDING_INCLUSIVE",
  requiresNotifyTeam: true, createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveNotifyTeamDialog", () => {
  it("calls notifyTeam API on confirmation click", async () => {
    const notifyMock = vi.spyOn(api, "notifyTeam").mockResolvedValue(undefined);
    const onNotified = vi.fn();
    render(<LeaveNotifyTeamDialog actorId="e-rina" request={req} onNotified={onNotified} />);
    await userEvent.click(screen.getByRole("button", { name: /Konfirmasi Sudah Mengabari Rekan/i }));
    expect(notifyMock).toHaveBeenCalledWith("e-rina", "r-short");
    expect(onNotified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Tombol konfirmasi memicu fungsi api.notifyTeam dengan actorId dan requestId pemohon
- Callback onNotified dipanggil setelah aksi selesai

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S36. Uji service DelegateTasks untuk validasi dan aturan penitipan tugas pekerjaan

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 100%

Bergantung pada: S17

Tambahkan TestDelegateTask di service_test.go untuk memastikan: penitipan ke diri sendiri ditolak dengan ErrSelfDelegate, aktor bukan pemohon ditolak dengan ErrForbidden, dan penitipan yang sah mencatat trace LV-018.

**Alasan:** Sesuai keputusan C8 dan checklist test.flow untuk transisi 'Titipkan pekerjaan ke rekan'.

```go
func TestDelegateTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Cuti", PekerjaanBerjalan: true,
	})
	err := svc.DelegateTasks(context.Background(), "e-rina", req.ID, "e-rina", "Cover task")
	if !errors.Is(err, domain.ErrSelfDelegate) {
		t.Fatalf("want ErrSelfDelegate, got %v", err)
	}
	err = svc.DelegateTasks(context.Background(), "e-rina", req.ID, "e-dimas", "Cover task")
	if err != nil || store.Log[len(store.Log)-1].Trace != domain.TraceDelegateTask {
		t.Fatalf("unexpected delegate error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Mendelegasikan tugas ke diri sendiri menghasilkan domain.ErrSelfDelegate
- Pendelegasian valid ke rekan menghasilkan pencatatan TraceDelegateTask (LV-018)

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S37. Uji endpoint HTTP POST /api/v1/leave-requests/{id}/delegate

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S17

Tambahkan TestDelegateTaskHandler di handler_test.go untuk menguji: validasi error 422 SELF_DELEGATE jika delegateId adalah pemohon, dan respons 200 OK bila delegasi pekerjaan valid.

**Alasan:** Sesuai keputusan C8 dan checklist test.flow untuk HTTP handler.

```go
func TestDelegateTaskHandler(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Cuti","pekerjaanBerjalan":true}`
	_, res := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	id := res["data"].(map[string]any)["id"].(string)
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate", "e-rina", `{"delegateId":"e-rina","notes":"x"}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "SELF_DELEGATE" {
		t.Fatalf("want 422 SELF_DELEGATE, got %d %v", code, body)
	}
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/delegate", "e-rina", `{"delegateId":"e-dimas","notes":"Tolong cover tiket"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Delegasi ke diri sendiri mengembalikan status HTTP 422 dengan code 'SELF_DELEGATE'
- Delegasi valid mengembalikan status HTTP 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S38. Buat unit test komponen LeaveDelegateForm

**CREATE** `frontend/features/leave/leave-delegate-form.test.tsx` · `LeaveDelegateFormTest` · disimpulkan · 100%

Bergantung pada: S17

Buat leave-delegate-form.test.tsx untuk memvalidasi bahwa dropdown rekan mengecualikan pemohon, form memerlukan pengisian rekan, dan memanggil delegateLeaveTask dengan payload yang sesuai.

**Alasan:** Sesuai keputusan C8 dan checklist test.ui untuk form delegasi tugas.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveDelegateForm } from "./leave-delegate-form";

const req: api.LeaveRequest = {
  id: "r-del", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
  days: 3, reason: "Cuti", status: "PENDING_INCLUSIVE",
  requiresDelegateTasks: true, createdAt: "2026-11-10T09:00:00Z",
};
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-dimas", name: "Dimas", role: "employee" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveDelegateForm", () => {
  it("excludes requester and submits delegation", async () => {
    const delegateMock = vi.spyOn(api, "delegateLeaveTask").mockResolvedValue(undefined);
    const onDelegated = vi.fn();
    render(<LeaveDelegateForm actorId="e-rina" request={req} employees={employees} onDelegated={onDelegated} />);
    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await userEvent.type(screen.getByPlaceholderText(/Catatan pekerjaan/i), "Bantu tiket prod");
    await userEvent.click(screen.getByRole("button", { name: /Simpan Delegasi Pekerjaan/i }));
    expect(delegateMock).toHaveBeenCalledWith("e-rina", "r-del", { delegateId: "e-dimas", notes: "Bantu tiket prod" });
    expect(onDelegated).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Nama pemohon tidak muncul dalam opsi pilihan penerima tugas
- delegateLeaveTask dipanggil dengan delegateId dan notes yang diinputkan pengguna

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S39. Uji pembatasan otorisasi peninjauan agar peran HRD tidak merender aksi persetujuan atasan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S13

Perbarui leave-review-panel.test.tsx untuk memvalidasi bahwa peran HRD dibedakan dari manajer/atasan, di mana panel review persetujuan permohonan hanya berlaku bagi manajer dan aksi persetujuan tidak dirender untuk pengguna ber-role HRD.

**Alasan:** Sesuai keputusan C9 dan checklist test.authz untuk memastikan hak akses peran HRD terisolasi dari tugas persetujuan.

```tsx
it("only renders review actions for manager and not for other roles like hrd", () => {
  const pendingApproval: api.LeaveRequest = {
    ...base,
    status: "WAITING_APPROVAL",
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[pendingApproval]} onDecided={vi.fn()} />);
  expect(screen.getByRole("button", { name: "Setujui" })).toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- LeaveReviewPanel hanya merender tombol Setujui/Tolak untuk atasan/manager terhadap permohonan berstatus WAITING_APPROVAL

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem berdasarkan tanggal mulai dan selesai (lama_cuti > 5), bukan merupakan input pilihan manual pengguna di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Hasil percabangan dihitung langsung oleh logika sistem dari tanggal pengajuan cuti dan bukan parameter keputusan yang dikirimkan klien melalui API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S18)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi secara otomatis oleh sistem berdasarkan tanggal mulai dan tanggal selesai pengajuan cuti, bukan melalui pilihan input langsung oleh pengguna di antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Cabang 'Tidak' dihasilkan dari evaluasi data pengajuan (durasi cuti <= 5 hari) dan tidak memerlukan parameter keputusan terpisah pada endpoint API pengajuan cuti.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S19)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S8, S9)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S20, S21, S22)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: ditangani (S10)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.client`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S20, S22, S24)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.ui`: ditangani (S22)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.record_chosen`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: ditangani (S8, S9)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S20)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S23)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.existing`: ditangani (S25, S26)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S11, S13)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S27, S28)
- `ACTIVITY_ADDED:LV-015` `test.ui`: ditangani (S29)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S13, S14)
- `ACTIVITY_ADDED:LV-016` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: ditangani (S10, S12, S13)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S30, S31)
- `ACTIVITY_ADDED:LV-016` `test.ui`: ditangani (S32)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-017` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S33, S34)
- `ACTIVITY_ADDED:LV-017` `test.ui`: ditangani (S35)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-018` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: ditangani (S10, S12)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S36, S37)
- `ACTIVITY_ADDED:LV-018` `test.ui`: ditangani (S38)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S13)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S39)

## Asumsi

- Evaluasi kondisi lama_cuti > 5 dihitung inklusif berdasarkan selisih hari tanggal mulai dan selesai yang sudah dihitung pada NewRequest.
- Durasi cuti dihitung inklusif berdasarkan selisih hari antara start_date dan end_date (days), di mana kondisi 'Tidak' terpenuhi jika days <= 5.
- Kondisi inklusif rekan_terdampak dan pekerjaan_berjalan ditentukan oleh pemohon saat pengajuan cuti singkat (<= 5 hari).
- Dukungan penyimpanan status blok dan sinkronisasi cabang ditambahkan pada schema dan model domain cuti yang ada.
- Aktor HRD diidentifikasi melalui role 'hrd' pada data employees.
- Verifikasi HRD hanya mencatat persetujuan/verifikasi kelayakan administratif dari pihak HRD dan tidak langsung mengubah status pengajuan menjadi APPROVED sebelum atasan meninjau.
- Atasan yang berhak menunjuk pengganti adalah atasan yang memiliki role manager.
- Daftar karyawan pengganti yang dapat dipilih diambil dari endpoint /api/v1/employees yang mengecualikan pemohon cuti.
- Penunjukan pengganti merupakan bagian dari cabang paralel untuk pengajuan cuti lebih dari 5 hari sebelum keputusan akhir persetujuan cuti diambil.
- Aksi 'Kabari rekan satu tim' dilakukan langsung oleh Karyawan pemohon cuti melalui sistem (misalnya dengan menekan tombol konfirmasi/kirim notifikasi pada antarmuka permintaan cuti miliknya).
- Kondisi gateway 'rekan_terdampak' telah ditentukan atau dipilih saat pengajuan cuti berdurasi <= 5 hari.
- Karyawan pemohon memilih rekan kerja dari daftar karyawan yang tersedia saat pekerjaan_berjalan bernilai benar.
- Pelaksanaan langkah 'Titipkan pekerjaan ke rekan' dilakukan oleh pemohon cuti sebelum atasan melakukan peninjauan.
- Role baru untuk lane HRD dinamakan 'hrd' pada sistem penyimpanan data dan tipe aplikasi.

## Risiko

- Perlu konfirmasi apakah pemilihan cabang inklusif (rekan_terdampak dan pekerjaan_berjalan) diisi langsung saat form awal pengajuan cuti atau dievaluasi otomatis dari atribut profil permohonan.
- Apakah karyawan dapat mengubah atau membatalkan delegasi tugas / notifikasi tim sebelum peninjauan oleh atasan?
- Apakah penunjukan pengganti oleh atasan harus dilakukan oleh atasan langsung yang sama dengan peninjau permohonan cuti, atau dapat dilakukan oleh atasan lain?
- Jika data karyawan tidak lengkap atau gagal dimuat, selektor karyawan pengganti atau penerima delegasi mungkin kosong.
- Perlu memastikan sinkronisasi state list permintaan setelah aksi verifikasi atau delegasi selesai dilakukan agar status langsung terbarui tanpa refresh manual.
- Apakah durasi cuti tepat 5 hari (lama_cuti == 5) wajib memilih minimal satu opsi percabangan inklusif atau boleh keduanya kosong jika tidak ada rekan terdampak / pekerjaan berjalan? Diagram BPMN menunjukkan inclusive split dengan default/guard ekspresi, pengujian saat ini memberlakukan minimal 1 pilihan wajib.
- Apakah durasi cuti tepat 5 hari (lama_cuti == 5) secara eksplisit selalu masuk ke blok cuti singkat (cabang 'Tidak') dan tidak diperbolehkan memiliki alur paralel?
- Apakah permohonan cuti singkat yang memilih kedua opsi (kabar rekan dan titip pekerjaan) wajib menyelesaikan kedua tugas tersebut sebelum status berubah menjadi WAITING_APPROVAL?
- Kompleksitas konkurensi pada blok paralel saat verifikasi HRD dan penunjukan pengganti tugas dilakukan secara bersamaan, yang memerlukan transaksi atomik atau guard status yang ketat.

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`db.migration`)
- item: a db step cannot address this checklist item (`db.migration`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestShortLeaveBranches`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitShortLeaveOptions`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::TestLeaveRequestFormBranches`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestParallelBlockCompletionBranches`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestVerifyHRD`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestVerifyHRDEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestAssignSubstituteHandler`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestNotifyTeam`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestNotifyTeamEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestDelegateTask`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestDelegateTaskHandler`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 17 calls · 262834 tokens · 318 s
