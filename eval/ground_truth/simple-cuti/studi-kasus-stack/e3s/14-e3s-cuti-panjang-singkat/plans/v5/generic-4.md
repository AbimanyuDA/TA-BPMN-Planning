# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 10:57 UTC

## Ringkasan

Rencana ini menambahkan alur perpanjangan pengajuan cuti yang mencakup percabangan durasi cuti (> 5 hari atau <= 5 hari), verifikasi oleh role HRD baru, penunjukan pengganti oleh atasan, serta percabangan inklusif untuk mengabari tim dan serah terima pekerjaan sebelum peninjauan akhir.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible stack task.
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT`: New decision after an invisible stack task: when rekan_terdampak goes to "Kabari rekan satu tim"; when pekerjaan_berjalan goes to "Titipkan pekerjaan ke rekan".
- `ACTIVITY_ADDED:LV-015`: Added "Verifikasi oleh HRD" (HRD).
- `ACTIVITY_ADDED:LV-016`: Added "Tunjuk pengganti tugas" (Atasan).
- `ACTIVITY_ADDED:LV-017`: Added "Kabari rekan satu tim" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-018`: Added "Titipkan pekerjaan ke rekan" (Karyawan) on a branch of a decision.
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apa yang terjadi jika untuk cuti <= 5 hari pemohon tidak memilih keduanya (rekan_terdampak = false dan pekerjaan_berjalan = false)? Apakah alur langsung menuju 'Tinjau permintaan cuti' atau minimal salah satu wajib bernilai true?
- **Perlu dikonfirmasi**: Apakah verifikasi HRD dapat melakukan penolakan langsung (rejection) atau hanya melakukan konfirmasi validasi kelayakan pengajuan cuti?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas harus diselesaikan sebelum atasan dapat menyetujui (approve) cuti, mengingat di BPMN terdapat parallel join [R2] bersama Verifikasi oleh HRD sebelum Tinjau Permintaan Cuti?
- **Perlu dikonfirmasi**: Apakah pengganti tugas yang ditunjuk harus memberikan konfirmasi atau persetujuan kesediaan terlebih dahulu?
- **Perlu dikonfirmasi**: Apakah 'Kabari rekan satu tim' memerlukan pengiriman pesan otomatis (email/notifikasi) ke daftar email rekan tim atau cukup berupa konfirmasi centang/manual dari pemohon?
- **Perlu dikonfirmasi**: Bagaimana kondisi 'rekan_terdampak' dievaluasi oleh sistem atau apakah ditentukan melalui pilihan input karyawan saat mengajukan cuti?
- **Perlu dikonfirmasi**: Apakah penitipan pekerjaan wajib memilih rekan kerja tertentu dan memasukkan daftar tugas secara rinci atau hanya berupa konfirmasi catatan?
- **Perlu dikonfirmasi**: Bagaimana evaluasi kondisi gateway 'pekerjaan_berjalan' ditentukan, apakah dari input saat pengajuan cuti awal atau dievaluasi otomatis oleh sistem?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5, S6 | - | S18 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5, S6 | - | S18 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S5, S6, S7 | S8, S9, S10 | S19, S20, S21 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S11, S12, S17 | S22, S23, S24 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S13, S14, S17 | S25, S26, S27 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S11, S15, S17 | S28, S29 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S11, S16, S17 | S30, S31, S32 |
| HRD · `LANE_ADDED` | S1, S2 | S5 | S8, S10 | S22, S23, S33 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk alur verifikasi HRD, pengganti, pemberitahuan rekan, dan serah terima tugas

**CREATE** `backend/migrations/000003_extended_leave_workflow.up.sql` · disimpulkan · 95%

Menambahkan enum 'hrd' ke tabel employees, memperluas status CHECK pada leave_requests untuk mengakomodasi status alur baru ('SUBMITTED', 'VERIFIED_HRD', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_COMPLETED', 'READY_FOR_REVIEW', 'APPROVED', 'REJECTED'), serta menambahkan kolom: hrd_verifier_id, hrd_verified_at, substitute_id, notified_team_at, handover_to_id, handover_notes, affected_colleagues, ongoing_work. Menambahkan user demo dengan role 'hrd'.

**Alasan:** Sesuai perubahan C4, C5, C6, C7, dan C8, migrasi baru diperlukan untuk mendukung lane HRD, penyimpanan penunjukan pengganti tugas, verifikasi HRD, notifikasi tim, serta serah terima pekerjaan pada branch >5 hari maupun <=5 hari.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD COLUMN hrd_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_verified_at TIMESTAMPTZ,
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN notified_team_at TIMESTAMPTZ,
    ADD COLUMN handover_to_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '',
    ADD COLUMN affected_colleagues BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN ongoing_work BOOLEAN NOT NULL DEFAULT FALSE,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN (
        'SUBMITTED', 'VERIFIED_HRD', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_COMPLETED', 'READY_FOR_REVIEW', 'APPROVED', 'REJECTED'
    )),
    ADD CONSTRAINT leave_requests_substitute_diff CHECK (substitute_id IS NULL OR substitute_id <> employee_id);

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti HRD', 'hrd') ON CONFLICT (id) DO NOTHING;
```

**Kriteria penerimaan:**

- Migrasi 000003_extended_leave_workflow.up.sql berjalan sukses tanpa error sintaks pada PostgreSQL.
- Role 'hrd' valid untuk tabel employees dan user demo 'e-siti' terbuat.
- Kolom hrd_verifier_id, substitute_id, notified_team_at, handover_to_id, handover_notes, affected_colleagues, dan ongoing_work dapat disimpan pada leave_requests.
- Constraint check menolak jika substitute_id bernilai sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback skema alur verifikasi HRD dan serah terima tugas

**CREATE** `backend/migrations/000003_extended_leave_workflow.down.sql` · disimpulkan · 95%

Menghapus kolom tambahan pada tabel leave_requests, mengembalikan check constraint status dan role ke baseline awal, serta menghapus data user demo HRD.

**Alasan:** Setiap file migrasi .up.sql wajib didampingi file .down.sql yang simetris agar rollback skema database dapat dijalankan dengan aman.

```sql
DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_substitute_diff,
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    DROP COLUMN IF EXISTS hrd_verifier_id,
    DROP COLUMN IF EXISTS hrd_verified_at,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS notified_team_at,
    DROP COLUMN IF EXISTS handover_to_id,
    DROP COLUMN IF EXISTS handover_notes,
    DROP COLUMN IF EXISTS affected_colleagues,
    DROP COLUMN IF EXISTS ongoing_work,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003_extended_leave_workflow.down.sql dapat dieksekusi secara bersih setelah up migration.
- Semua kolom baru dihapus dan constraint check kembali ke daftar awal.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Tambahkan method SaveHRDVerification dan SaveSubstitute pada PostgreSQL Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Implementasikan method SaveHRDVerification untuk memperbarui kolom hrd_verifier_id, hrd_verified_at, status permohonan, dan menyimpan audit event LV-015 dalam satu transaksi. Implementasikan juga SaveSubstitute untuk memperbarui substitute_id, status permohonan, dan mencatat audit event LV-016.

**Alasan:** Sesuai C4 dan C5, verifikasi HRD dan penunjukan pengganti tugas oleh Atasan memerlukan operasi persistensi database atomik bersama pencatatan jejak audit (leave_events).

```go
func (s Store) SaveHRDVerification(ctx context.Context, id, verifierID, status, trace string, verifiedAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, hrd_verifier_id = $3, hrd_verified_at = $4
WHERE id::text = $1 AND hrd_verified_at IS NULL`,
			id, status, verifierID, verifiedAt)
		if err != nil {
			return fmt.Errorf("save hrd verification: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, verifierID, trace, status, nil)
	})
}

func (s Store) SaveSubstitute(ctx context.Context, id, managerID, substituteID, status, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, substitute_id = $3
WHERE id::text = $1 AND substitute_id IS NULL AND employee_id <> $3`,
			id, status, substituteID)
		if err != nil {
			return fmt.Errorf("save substitute: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, managerID, trace, status, nil)
	})
}
```

**Kriteria penerimaan:**

- SaveHRDVerification berhasil mengupdate hrd_verifier_id, hrd_verified_at, dan menulis row baru ke leave_events.
- SaveSubstitute menolak pembaruan jika substitute_id sama dengan employee_id atau jika sudah di-assign sebelumnya (mengembalikan domain.ErrConflict).
- Operasi dieksekusi dalam transaksi atomik pgx.BeginFunc.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambahkan method SaveTeamNotification dan SaveHandover pada PostgreSQL Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Implementasikan method SaveTeamNotification untuk mencatat penyelesaian notifikasi ke rekan tim (notified_team_at, update status, dan audit event LV-017). Implementasikan method SaveHandover untuk menyimpan penugasan handover_to_id, handover_notes, update status, dan audit event LV-018.

**Alasan:** Sesuai C6 dan C7, karyawan pemohon menyelesaikan tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' yang status dan datanya harus disimpan ke tabel leave_requests dan leave_events.

```go
func (s Store) SaveTeamNotification(ctx context.Context, id, actorID, status, trace string, notifiedAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, notified_team_at = $3
WHERE id::text = $1 AND employee_id = $4`,
			id, status, notifiedAt, actorID)
		if err != nil {
			return fmt.Errorf("save team notification: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, status, nil)
	})
}

func (s Store) SaveHandover(ctx context.Context, id, actorID, handoverToID, notes, status, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, handover_to_id = $3, handover_notes = $4
WHERE id::text = $1 AND employee_id = $5`,
			id, status, handoverToID, notes, actorID)
		if err != nil {
			return fmt.Errorf("save handover: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, status, nil)
	})
}
```

**Kriteria penerimaan:**

- SaveTeamNotification berhasil memperbarui notified_team_at dan mencatat event pada leave_events.
- SaveHandover berhasil mengupdate handover_to_id, handover_notes, dan mencatat event pada leave_events.
- Keduanya memastikan hanya pemohon (employee_id) yang berhak mengeksekusi operasi tersebut.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui entitas domain, role, status, trace, dan helper percabangan alur cuti baru

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Perbarui definisi Role untuk menambahkan RoleHRD ('hrd'). Tambahkan definisi status baru: StatusVerifiedHRD ('VERIFIED_HRD'), StatusSubstituteAssigned ('SUBSTITUTE_ASSIGNED'), StatusTeamNotified ('TEAM_NOTIFIED'), StatusHandoverCompleted ('HANDOVER_COMPLETED'), dan StatusReadyForReview ('READY_FOR_REVIEW'). Tambahkan trace konstanta baru: TraceVerifyHRD ('LV-015'), TraceAssignSubstitute ('LV-016'), TraceNotifyTeam ('LV-017'), dan TraceHandover ('LV-018'). Tambahkan field baru pada struct LeaveRequest: HRDVerifierID, HRDVerifiedAt, SubstituteID, NotifiedTeamAt, HandoverToID, HandoverNotes, AffectedColleagues, dan OngoingWork. Perbarui NewRequest untuk menerima affectedColleagues dan ongoingWork. Tambahkan helper NeedsHRDAndSubstitute() bool (lama_cuti > 5) serta validasi domain untuk verifikasi HRD, assign substitute, notify team, dan handover.

**Alasan:** Sesuai perubahan C1, C2, C3, C4, C5, C6, C7, C8, alur membutuhkan penanganan peran HRD, pemilihan percabangan cuti panjang (> 5 hari) vs cuti singkat (<= 5 hari dengan flag affectedColleagues dan ongoingWork), serta status tahapan baru.

```go
const (
	RoleHRD Role = "hrd"

	StatusVerifiedHRD        Status = "VERIFIED_HRD"
	StatusSubstituteAssigned Status = "SUBSTITUTE_ASSIGNED"
	StatusTeamNotified       Status = "TEAM_NOTIFIED"
	StatusHandoverCompleted  Status = "HANDOVER_COMPLETED"
	StatusReadyForReview     Status = "READY_FOR_REVIEW"

	TraceVerifyHRD        = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceHandover         = "LV-018"
)

var ErrSubstituteSelf = errors.New("substitute cannot be requester")

func (r LeaveRequest) IsLongLeave() bool { return r.Days > 5 }
```

**Kriteria penerimaan:**

- RoleHRD bernilai 'hrd' terdefinisi.
- Semua trace task baru (LV-015, LV-016, LV-017, LV-018) dan status baru tersedia di package domain.
- Struct LeaveRequest memiliki field affected_colleagues, ongoing_work, substitute_id, hrd_verifier_id, handover_to_id, dan notes.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S6. Perbarui interface Store dan implementasikan use case langkah-langkah alur baru pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Perbarui interface Store pada application/service.go untuk mencakup SaveHRDVerification, SaveSubstitute, SaveTeamNotification, dan SaveHandover sesuai signature layer database. Perbarui SubmitInput agar memuat AffectedColleagues dan OngoingWork. Implementasikan method VerifyHRD (memvalidasi RoleHRD dan memanggil SaveHRDVerification), AssignSubstitute (memvalidasi RoleManager dan substitusi bukan pemohon), NotifyTeam (memvalidasi hanya pemohon yang dapat mengabari tim), dan HandoverTasks (memvalidasi pemohon dan rekan serah terima). Pastikan penentuan status transisi mematuhi penyelesaian cabang sebelum ke READY_FOR_REVIEW atau peninjauan atasan.

**Alasan:** Menghubungkan usecase bisnis aplikasi dengan fungsionalitas persistensi database dan aturan otorisasi tiap langkah proses.

```go
type SubmitInput struct {
	StartDate          string `json:"startDate"`
	EndDate            string `json:"endDate"`
	Reason             string `json:"reason"`
	AffectedColleagues bool   `json:"affectedColleagues"`
	OngoingWork        bool   `json:"ongoingWork"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHRD { return domain.ErrForbidden }
	return s.Store.SaveHRDVerification(ctx, requestID, actor.ID, string(domain.StatusVerifiedHRD), domain.TraceVerifyHRD, s.Now())
}
```

**Kriteria penerimaan:**

- Service memiliki method VerifyHRD, AssignSubstitute, NotifyTeam, dan HandoverTasks.
- SubmitInput menerima affectedColleagues dan ongoingWork.
- Store interface merefleksikan method persistensi baru dari postgres adapter.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Daftarkan endpoint HTTP dan fungsi handler untuk verifikasi HRD, pengganti, notifikasi rekan, dan handover

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6

Daftarkan route baru pada Register: POST /api/v1/leave-requests/{id}/verify-hrd, POST /api/v1/leave-requests/{id}/substitute, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/handover. Implementasikan fungsi handler verifyHRD, assignSubstitute, notifyTeam, dan handoverTasks. Pastikan fail memetakan domain.ErrSubstituteSelf ke HTTP StatusUnprocessableEntity (422) dengan code 'SUBSTITUTE_SELF'.

**Alasan:** Mengekspos operasi use case yang baru ditambahkan melalui REST API dengan format penanganan error yang konsisten.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handoverTasks)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}
```

**Kriteria penerimaan:**

- Endpoint POST untuk verify-hrd, substitute, notify-team, dan handover terdaftar pada mux.
- Error domain.ErrSubstituteSelf menghasilkan HTTP 422 dengan code SUBSTITUTE_SELF.
- Handler mengekstrak parameter id dan aktor secara tepat.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui tipe data TypeScript dan tambahkan fungsi API client untuk langkah-langkah alur cuti baru

**MODIFY** `frontend/lib/api.ts` · `api` · disimpulkan · 95%

Bergantung pada: S5, S6

Perbarui tipe Role untuk menyertakan 'hrd'. Perbarui tipe LeaveRequestInput agar menyertakan affectedColleagues?: boolean dan ongoingWork?: boolean. Perbarui interface LeaveRequest dengan atribut hrdVerifierId, substituteId, notifiedTeamAt, handoverToId, handoverNotes, affectedColleagues, ongoingWork. Tambahkan fungsi API client: verifyHRDLeaveRequest(actorId: string, id: string), assignSubstitute(actorId: string, id: string, substituteId: string), notifyTeam(actorId: string, id: string), dan handoverLeaveTasks(actorId: string, id: string, handoverToId: string, notes: string).

**Alasan:** Menyediakan antarmuka klien API yang lengkap dan bertipe aman bagi komponen UI frontend untuk mengakses endpoint baru.

```tsx
export type Role = 'employee' | 'manager' | 'hrd';

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  affectedColleagues?: boolean;
  ongoingWork?: boolean;
}

export function verifyHRDLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hrd`, actorId, { method: 'POST' });
}

export function assignSubstitute(actorId: string, id: string, substituteId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/substitute`, actorId, { method: 'POST', body: JSON.stringify({ substituteId }) });
}
```

**Kriteria penerimaan:**

- Role mencakup 'hrd'.
- LeaveRequestInput mendukung opsi percabangan cuti singkat.
- Fungsi client verifyHRDLeaveRequest, assignSubstitute, notifyTeam, dan handoverLeaveTasks tersedia dan mengembalikan Promise<LeaveRequest>.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S9. Tambahkan checkbox kondisi rekan terdampak dan pekerjaan berjalan pada form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 98%

Bergantung pada: S7, S8

Perbarui komponen LeaveRequestForm untuk menambahkan dua state boolean: affectedColleagues dan ongoingWork. Tambahkan input checkbox di form dengan label 'Ada rekan satu tim yang terdampak' dan 'Ada pekerjaan berjalan yang perlu diserahterimakan'. Sertakan kedua nilai boolean tersebut ke dalam objek input pada pemanggilan submitLeaveRequest.

**Alasan:** Sesuai keputusan percabangan inklusif C3 (GW-LV-SINGKAT-SPLIT), saat pengajuan cuti dibuat, sistem membutuhkan data apakah ada rekan terdampak dan/atau pekerjaan berjalan untuk menentukan apakah alur 'Kabari rekan satu tim' (LV-017) dan/atau 'Titipkan pekerjaan ke rekan' (LV-018) perlu dijalankan. Pilihan ini diisi oleh pemohon pada form.

```tsx
const [affectedColleagues, setAffectedColleagues] = useState(false);
const [ongoingWork, setOngoingWork] = useState(false);

// di dalam handler submit:
const created = await submitLeaveRequest(actorId, {
  startDate,
  endDate,
  reason,
  affectedColleagues,
  ongoingWork,
});
setAffectedColleagues(false);
setOngoingWork(false);

// di dalam JSX form:
<label className="leave-checkbox">
  <input
    type="checkbox"
    checked={affectedColleagues}
    onChange={(e) => setAffectedColleagues(e.target.checked)}
  />
  Ada rekan satu tim yang terdampak
</label>
<label className="leave-checkbox">
  <input
    type="checkbox"
    checked={ongoingWork}
    onChange={(e) => setOngoingWork(e.target.checked)}
  />
  Ada pekerjaan berjalan yang perlu diserahterimakan
</label>
```

**Kriteria penerimaan:**

- Checkbox untuk rekan terdampak dan pekerjaan berjalan muncul pada form pengajuan cuti.
- submitLeaveRequest mengirimkan nilai affectedColleagues dan ongoingWork sesuai status centang checkbox.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S10. Perbarui LeaveWorkspace untuk navigasi lane HRD dan penanganan aksi cabang karyawan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 96%

Bergantung pada: S7, S8

Perbarui LeaveWorkspace untuk mendeteksi role HRD (actor.role === 'hrd') dan merender LeaveHRDVerificationPanel. Tambahkan tombol aksi dan dialog state untuk pemohon cuti yang memiliki permohonan dengan affectedColleagues true (membuka LeaveNotifyTeamDialog jika belum dinotifikasi) dan/atau ongoingWork true (membuka LeaveHandoverModal jika belum diserahterimakan).

**Alasan:** Memenuhi checklist ui.navigation untuk Lane HRD (C8) dan checklist ui.outcome untuk alur cabang inklusif pemohon cuti (C3).

```tsx
const isHRD = actor?.role === "hrd";
const isManager = actor?.role === "manager";
const [notifyingRequest, setNotifyingRequest] = useState<LeaveRequest | null>(null);
const [handoverRequest, setHandoverRequest] = useState<LeaveRequest | null>(null);

// Di dalam render JSX:
{isHRD && (
  <LeaveHRDVerificationPanel actorId={actorId} requests={requests} onUpdated={reload} />
)}
{isManager && (
  <LeaveReviewPanel actorId={actorId} requests={requests} employees={employees} onDecided={reload} />
)}
{notifyingRequest && (
  <LeaveNotifyTeamDialog actorId={actorId} request={notifyingRequest} onClose={() => setNotifyingRequest(null)} onUpdated={reload} />
)}
{handoverRequest && (
  <LeaveHandoverModal actorId={actorId} request={handoverRequest} colleagues={employees} onClose={() => setHandoverRequest(null)} onUpdated={reload} />
)}
```

**Kriteria penerimaan:**

- Aktor dengan role 'hrd' melihat panel Verifikasi HRD.
- Aktor dengan role 'manager' melihat panel peninjauan dengan dukungan penunjukan pengganti tugas.
- Karyawan pemohon dapat memicu dialog kabari rekan atau titipkan pekerjaan dari daftar cuti miliknya.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S11. Daftarkan pemetaan label status alur cuti baru

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S7, S8

Perbarui objek STATUS_LABEL di frontend/features/leave/status.ts untuk memetakan status-status alur baru ke label Bahasa Indonesia: VERIFIED_HRD ('Diverifikasi HRD'), SUBSTITUTE_ASSIGNED ('Pengganti Ditunjuk'), TEAM_NOTIFIED ('Tim Dikabari'), HANDOVER_COMPLETED ('Pekerjaan Dititipkan'), dan READY_FOR_REVIEW ('Siap Ditinjau').

**Alasan:** Memenuhi checklist ui.status_label untuk C4, C6, dan C7 agar tabel daftar cuti dan badge status menampilkan teks status yang ramah pengguna dalam Bahasa Indonesia.

```typescript
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  VERIFIED_HRD: "Diverifikasi HRD",
  SUBSTITUTE_ASSIGNED: "Pengganti Ditunjuk",
  TEAM_NOTIFIED: "Tim Dikabari",
  HANDOVER_COMPLETED: "Pekerjaan Dititipkan",
  READY_FOR_REVIEW: "Siap Ditinjau",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki entri untuk VERIFIED_HRD, SUBSTITUTE_ASSIGNED, TEAM_NOTIFIED, HANDOVER_COMPLETED, dan READY_FOR_REVIEW.
- Komponen UI yang memanggil STATUS_LABEL menampilkan label teks Bahasa Indonesia yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S12. Buat komponen panel verifikasi cuti untuk HRD

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.tsx` · `LeaveHRDVerificationPanel` · disimpulkan · 98%

Bergantung pada: S7, S8

Buat komponen antarmuka LeaveHRDVerificationPanel khusus lane HRD. Komponen ini menerima props actorId, requests, dan onUpdated. Panel memfilter permintaan cuti dengan durasi > 5 hari yang belum diverifikasi HRD (hrdVerifiedAt null atau status SUBMITTED / SUBSTITUTE_ASSIGNED). Tampilkan tombol 'Verifikasi' yang memanggil API verifyHRDLeaveRequest dan memperbarui tampilan.

**Alasan:** Sesuai tugas BPMN 'Verifikasi oleh HRD' (LV-015, C4) pada lane HRD, pengguna HRD membutuhkan antarmuka untuk melihat pengajuan cuti > 5 hari yang menunggu verifikasi dan mengeksekusi aksi verifikasi.

```tsx
import { useState } from "react";
import { LeaveRequest, verifyHRDLeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onUpdated: (r: LeaveRequest) => void;
}

export function LeaveHRDVerificationPanel({ actorId, requests, onUpdated }: Props) {
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const pending = requests.filter((r) => r.days > 5 && !r.hrdVerifiedAt && (r.status === "SUBMITTED" || r.status === "SUBSTITUTE_ASSIGNED"));

  async function handleVerify(id: string) {
    setLoadingId(id);
    setError(null);
    try {
      const updated = await verifyHRDLeaveRequest(actorId, id);
      onUpdated(updated);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Verifikasi gagal.");
    } finally { setLoadingId(null); }
  }

  return (
    <section className="leave-card">
      <h2>Verifikasi HRD (> 5 Hari)</h2>
      {error && <p className="leave-error">{error}</p>}
      {pending.length === 0 ? <p className="leave-muted">Tidak ada pengajuan perlu diverifikasi.</p> : (
        <ul className="leave-review">
          {pending.map((req) => (
            <li key={req.id} className="leave-review__item">
              <div><strong>{req.employeeName}</strong> · {req.days} hari ({formatRange(req.startDate, req.endDate)})</div>
              <button type="button" disabled={loadingId === req.id} onClick={() => handleVerify(req.id)}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- LeaveHRDVerificationPanel menampilkan daftar pengajuan cuti > 5 hari yang belum diverifikasi HRD.
- Mengklik tombol Verifikasi memanggil verifyHRDLeaveRequest dan memicu callback onUpdated.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S13. Perbarui LeaveReviewPanel untuk penunjukan pengganti tugas oleh atasan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Perbarui LeaveReviewPanel dan ReviewItem agar menerima daftar employees. Jika pengajuan cuti > 5 hari belum memiliki pengganti (substituteId null/kosong), tampilkan formulir pemilihan pengganti tugas berupa dropdown yang mengecualikan pemohon cuti itu sendiri, beserta tombol 'Tunjuk Pengganti' yang memanggil assignSubstitute. Tampilkan tombol persetujuan/penolakan hanya jika permohonan telah memenuhi syarat peninjauan.

**Alasan:** Sesuai tugas BPMN 'Tunjuk pengganti tugas' (LV-016, C5), atasan wajib menunjuk pengganti sebelum meninjau cuti panjang, dan pengganti tidak boleh pemohon cuti itu sendiri.

```tsx
// In ReviewItem:
const [substituteId, setSubstituteId] = useState(request.substituteId || "");
const availableEmployees = employees.filter((e) => e.id !== request.employeeId);
const needsSubstitute = request.days > 5 && !request.substituteId;

async function handleAssignSubstitute() {
  if (!substituteId) return;
  setBusy(true);
  try {
    const updated = await assignSubstitute(actorId, request.id, substituteId);
    onDecided(updated);
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Gagal menunjuk pengganti.");
  } finally { setBusy(false); }
}

// Di dalam JSX ReviewItem:
{needsSubstitute ? (
  <div className="leave-substitute-form">
    <label>Pilih Pengganti Tugas:
      <select value={substituteId} onChange={(e) => setSubstituteId(e.target.value)}>
        <option value="">-- Pilih Rekan --</option>
        {availableEmployees.map((emp) => (
          <option key={emp.id} value={emp.id}>{emp.name}</option>
        ))}
      </select>
    </label>
    <button type="button" disabled={!substituteId || busy} onClick={handleAssignSubstitute}>
      Tunjuk Pengganti
    </button>
  </div>
) : ( /* render approve/reject buttons */ null )}
```

**Kriteria penerimaan:**

- Dropdown pilihan pengganti tugas tidak menampilkan nama karyawan pemohon cuti.
- Mengklik tombol 'Tunjuk Pengganti' memanggil assignSubstitute dengan actorId, request.id, dan substituteId yang dipilih.
- Setelah pengganti ditunjuk, state form diperbarui.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S14. Tampilkan kolom informasi pengganti tugas di tabel LeaveList

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 98%

Bergantung pada: S7, S8

Perbarui komponen LeaveList pada frontend/features/leave/leave-list.tsx dengan menambahkan kolom header 'Pengganti' pada tabel daftar cuti serta menampilkan nama pengganti tugas (substituteName) atau tanda strip ('—') jika tidak ada/belum ditunjuk.

**Alasan:** Memenuhi checklist ui.status_label untuk C5 agar pemohon dan rekan kerja dapat melihat informasi pengganti tugas yang telah ditunjuk Atasan pada daftar cuti.

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Pengganti</th>
    <th scope="col">Status</th>
    <th scope="col">Catatan</th>
  </tr>
</thead>
<tbody>
  {requests.map((r) => (
    <tr key={r.id}>
      {showEmployee && <td>{r.employeeName}</td>}
      <td>{formatRange(r.startDate, r.endDate)}</td>
      <td>{r.days}</td>
      <td>{r.substituteName || "—"}</td>
      <td><span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status] || r.status}</span></td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Tabel pada LeaveList menampilkan kolom 'Pengganti'.
- Nama pengganti ditampilkan dengan tepat atau tanda '—' bila belum ada pengganti.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S15. Buat komponen dialog konfirmasi pengabaran rekan satu tim

**CREATE** `frontend/features/leave/leave-notify-team-dialog.tsx` · `LeaveNotifyTeamDialog` · disimpulkan · 98%

Bergantung pada: S7, S8

Buat komponen dialog modal LeaveNotifyTeamDialog yang menerima props actorId, request, onClose, dan onUpdated. Ketika pemohon mengklik tombol konfirmasi selesai, panggil API notifyTeam(actorId, request.id) untuk menyelesaikan user task LV-017, kemudian panggil onUpdated dan onClose.

**Alasan:** Sesuai aktivitas baru 'Kabari rekan satu tim' (LV-017, C6), pemohon cuti memerlukan layar/dialog konfirmasi untuk menandai bahwa tim telah dikabari.

```tsx
import { useState } from "react";
import { LeaveRequest, notifyTeam, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  onClose: () => void;
  onUpdated: (r: LeaveRequest) => void;
}

export function LeaveNotifyTeamDialog({ actorId, request, onClose, onUpdated }: Props) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleConfirm() {
    setLoading(true);
    setError(null);
    try {
      const updated = await notifyTeam(actorId, request.id);
      onUpdated(updated);
      onClose();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal mengonfirmasi pemberitahuan tim.");
    } finally { setLoading(false); }
  }

  return (
    <div className="leave-dialog-backdrop">
      <div className="leave-dialog-panel leave-notify-card">
        <h3>Kabari Rekan Satu Tim</h3>
        <p>Pastikan Anda telah mengabarkan rekan kerja yang terdampak oleh cuti ini.</p>
        {error && <p className="leave-error">{error}</p>}
        <div className="leave-dialog-actions">
          <button type="button" onClick={onClose} disabled={loading}>Batal</button>
          <button type="button" onClick={handleConfirm} disabled={loading}>Konfirmasi Selesai</button>
        </div>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Dialog menampilkan teks konfirmasi pengabaran tim.
- Mengklik 'Konfirmasi Selesai' memanggil fungsi notifyTeam dengan actorId dan request.id yang tepat.
- Callback onUpdated dan onClose dipanggil saat konfirmasi berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S16. Buat komponen modal penyerahan tugas ke rekan kerja

**CREATE** `frontend/features/leave/leave-handover-modal.tsx` · `LeaveHandoverModal` · disimpulkan · 98%

Bergantung pada: S7, S8

Buat komponen modal LeaveHandoverModal yang menerima props actorId, request, colleagues, onClose, dan onUpdated. Modal menampilkan formulir pilihan rekan (handoverToId) yang mengecualikan pemohon sendiri, textarea catatan tugas (handoverNotes), serta tombol kirim yang memanggil handoverLeaveTasks.

**Alasan:** Sesuai aktivitas baru 'Titipkan pekerjaan ke rekan' (LV-018, C7), pemohon cuti membutuhkan komponen modal formulir untuk memilih rekan dan mengisi catatan tugas yang diserahterimakan.

```tsx
import { useState, FormEvent } from "react";
import { Employee, LeaveRequest, handoverLeaveTasks, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  colleagues: Employee[];
  onClose: () => void;
  onUpdated: (r: LeaveRequest) => void;
}

export function LeaveHandoverModal({ actorId, request, colleagues, onClose, onUpdated }: Props) {
  const [toId, setToId] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const updated = await handoverLeaveTasks(actorId, request.id, toId, notes);
      onUpdated(updated);
      onClose();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyerahkan tugas.");
    } finally { setBusy(false); }
  }

  return (
    <div className="leave-dialog-backdrop">
      <form className="leave-dialog-panel leave-handover-card" onSubmit={handleSubmit}>
        <h3>Titipkan Pekerjaan ke Rekan</h3>
        {error && <p className="leave-error">{error}</p>}
        <label>Pilih Rekan:
          <select required value={toId} onChange={(e) => setToId(e.target.value)}>
            <option value="">-- Pilih Rekan --</option>
            {colleagues.filter((c) => c.id !== actorId).map((c) => (<option key={c.id} value={c.id}>{c.name}</option>))}
          </select>
        </label>
        <label>Catatan Tugas:
          <textarea required rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </label>
        <div className="leave-dialog-actions">
          <button type="button" onClick={onClose} disabled={busy}>Batal</button>
          <button type="submit" disabled={busy}>Kirim Penugasan</button>
        </div>
      </form>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Modal serah terima tidak menampilkan diri sendiri pada daftar pilihan rekan.
- Mengirim form memanggil handoverLeaveTasks dengan parameter actorId, request.id, handoverToId, dan notes.
- Callback onUpdated dan onClose dipanggil setelah sukses.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S17. Tambahkan gaya styling untuk panel verifikasi HRD, form pengganti tugas, modal notifikasi tim, dan serah terima pekerjaan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 98%

Bergantung pada: S11, S12, S13, S14, S15, S16

Perbarui frontend/features/leave/leave.css untuk menambahkan aturan gaya tampilan bagi panel verifikasi HRD (.leave-hrd-panel), form penunjukan pengganti (.leave-substitute-form), dialog/modal (.leave-dialog-backdrop, .leave-dialog-panel, .leave-notify-card, .leave-handover-card, .leave-dialog-actions), serta styling checkbox alur inklusif (.leave-checkbox) dengan menggunakan CSS variables yang ada di globals.css.

**Alasan:** Memenuhi checklist style.screen untuk C4, C5, C6, dan C7 guna menjaga konsistensi tampilan antarmuka panel baru, formulir penunjukan pengganti, dan dialog serah terima tugas dengan token desain aplikasi.

```css
.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  margin-top: 8px;
  cursor: pointer;
}
.leave-substitute-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--color-line);
}
.leave-dialog-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 50;
}
.leave-dialog-panel {
  background: var(--color-surface);
  border-radius: var(--radius);
  padding: 24px;
  max-width: 480px;
  width: 100%;
  box-shadow: 0 10px 25px rgba(0,0,0,0.1);
}
.leave-dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 16px;
}
```

**Kriteria penerimaan:**

- Dialog dan modal terpusat di layar dengan backdrop transparan.
- Komponen form pengganti dan checkbox mematuhi token jarak dan border dari token CSS.
- Semua kelas styling baru terdefinisi dan bebas dari error kompilasi CSS.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S18. Uji evaluasi lama cuti untuk percabangan lebih dari 5 hari pada domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 98%

Bergantung pada: S5, S6

Perbarui unit test TestNewRequestCountsDaysInclusive dan tambahkan sub-test untuk memeriksa pengajuan dengan durasi cuti > 5 hari (memenuhi kondisi r.IsLongLeave() == true) dan durasi cuti <= 5 hari (r.IsLongLeave() == false) sesuai percabangan keputusan GW-LV-LAMA.

**Alasan:** Sesuai keputusan analis untuk C1 dan C2, logika domain NewRequest dan method IsLongLeave() harus diverifikasi pada batas 5 hari dan di atas 5 hari agar rute 'Ya' dan 'Tidak' terpilih secara benar.

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "Acara keluarga", false, false, now)
	if err != nil || got.Days != 3 || got.IsLongLeave() {
		t.Fatalf("durasi 3 hari harus IsLongLeave=false, got: %+v", got)
	}

	longReq, err := NewRequest(rina, day(1), day(7), "Cuti panjang", false, false, now)
	if err != nil || longReq.Days != 7 || !longReq.IsLongLeave() {
		t.Fatalf("durasi 7 hari harus IsLongLeave=true, got: %+v", longReq)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti 3 hari (<= 5 hari) menghasilkan Days == 3 dan IsLongLeave() == false
- Pengajuan cuti 7 hari (> 5 hari) menghasilkan Days == 7 dan IsLongLeave() == true
- Semua pengujian pada leave_request_test.go lulus tanpa error

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S19. Uji kombinasi kondisi percabangan inklusif rekan terdampak dan pekerjaan berjalan

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 98%

Bergantung pada: S9, S10

Tambahkan fungsi uji TestNewRequestInclusiveBranches di leave_request_test.go untuk memverifikasi atribut AffectedColleagues dan OngoingWork tersimpan dengan benar saat NewRequest dipanggil, mencakup kombinasi hanya rekan_terdampak, hanya pekerjaan_berjalan, maupun keduanya.

**Alasan:** Sesuai keputusan analis untuk C3 dan checklist test.branches, setiap kombinasi kondisi inklusif (OR gateway) pada cuti singkat harus diuji perilakunya di domain entity.

```go
func TestNewRequestInclusiveBranches(t *testing.T) {
	cases := []struct {
		name       string
		affected   bool
		ongoing    bool
	}{
		{"hanya rekan", true, false},
		{"hanya pekerjaan", false, true},
		{"keduanya", true, true},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			req, err := NewRequest(rina, day(1), day(3), "Alasan cuti", c.affected, c.ongoing, now)
			if err != nil || req.AffectedColleagues != c.affected || req.OngoingWork != c.ongoing {
				t.Fatalf("want affected=%v ongoing=%v, got %+v", c.affected, c.ongoing, req)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Objek LeaveRequest yang dibuat menyimpan nilai AffectedColleagues dan OngoingWork sesuai input
- Kombinasi hanya affected=true, hanya ongoing=true, dan keduanya true berhasil diverifikasi

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S20. Uji application service Submit dengan input percabangan inklusif

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 96%

Bergantung pada: S9, S10

Perbarui TestSubmitStoresTheRequestWithItsTrace pada service_test.go untuk menyertakan field AffectedColleagues dan OngoingWork pada SubmitInput dan memverifikasi nilainya tersimpan pada request yang dikembalikan serta trace LV-001 tercatat di leavetest.Store.

**Alasan:** Sesuai keputusan C3 pada usecase layer, SubmitInput kini menerima field percabangan inklusif dan memetakannya ke domain entity.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	in := SubmitInput{
		StartDate:          "2026-11-17",
		EndDate:            "2026-11-19",
		Reason:             "Acara keluarga",
		AffectedColleagues: true,
		OngoingWork:        true,
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 3 || !got.AffectedColleagues || !got.OngoingWork || got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected request: %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want one LV-001 event, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Method Submit memetakan AffectedColleagues dan OngoingWork ke domain.LeaveRequest
- Audit event LV-001 tercatat dengan benar pada store log

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S21. Uji checkbox percabangan inklusif pada LeaveRequestForm

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10

Tambahkan unit test di leave-request-form.test.tsx untuk memverifikasi interaksi form ketika memilih checkbox rekan terdampak dan pekerjaan berjalan, serta memastikan submitLeaveRequest dipanggil dengan nilai affectedColleagues dan ongoingWork yang sesuai.

**Alasan:** Sesuai keputusan analis untuk C3, komponen UI form pengajuan memuat opsi kondisi rekan kerja dan pekerjaan berjalan yang diteruskan ke API.

```tsx
it("submits with affected colleagues and ongoing work checkboxes", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");
  await user.click(screen.getByLabelText(/rekan terdampak/i));
  await user.click(screen.getByLabelText(/pekerjaan berjalan/i));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    affectedColleagues: true,
    ongoingWork: true,
  }));
});
```

**Kriteria penerimaan:**

- Checkbox rekan terdampak dan pekerjaan berjalan dapat diklik oleh user
- Fungsi submitLeaveRequest dipanggil dengan affectedColleagues: true dan ongoingWork: true
- Callback onSubmitted dipanggil dengan data respons pengajuan cuti

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S22. Uji alur use case Verifikasi HRD dan pengecekan otorisasi role

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 97%

Bergantung pada: S17

Tambahkan unit test TestVerifyHRD pada service_test.go untuk memverifikasi bahwa actor dengan RoleHRD dapat berhasil memverifikasi pengajuan cuti dan mencatat trace LV-015, sedangkan aktor dengan role non-HRD (misal employee atau manager) ditolak dengan domain.ErrForbidden.

**Alasan:** Memenuhi checklist test.flow dan test.authz untuk memastikan hak akses lane baru HRD ('hrd') dan penolakan aktor yang tidak berwenang pada langkah Verifikasi oleh HRD.

```go
func TestVerifyHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	errNonHRD := svc.VerifyHRD(context.Background(), "e-budi", created.ID)
	if !errors.Is(errNonHRD, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for manager, got %v", errNonHRD)
	}

	err := svc.VerifyHRD(context.Background(), "e-siti", created.ID)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) < 2 || store.Log[len(store.Log)-1].Trace != domain.TraceVerifyHRD {
		t.Fatalf("want trace LV-015, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pemanggilan VerifyHRD oleh role non-HRD mengembalikan domain.ErrForbidden
- Pemanggilan VerifyHRD oleh role HRD ('e-siti') berhasil tanpa error
- Audit event mencatat trace LV-015 (TraceVerifyHRD)

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S23. Uji endpoint HTTP POST /api/v1/leave-requests/{id}/verify-hrd

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 96%

Bergantung pada: S17

Tambahkan test function TestVerifyHRDEndpoint pada handler_test.go untuk menguji endpoint verifikasi HRD: mengembalikan HTTP 200 saat dipanggil oleh user HRD ('e-siti'), HTTP 403 FORBIDDEN saat dipanggil oleh karyawan/atasan, dan HTTP 404 jika ID permohonan tidak ditemukan.

**Alasan:** Sesuai keputusan analis untuk C4, handler endpoint verifikasi HRD harus diuji respons sukses, unauthorized/forbidden, dan event trace-nya.

```go
func TestVerifyHRDEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-budi", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden for manager, got %d", code)
	}

	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-siti", `{}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK for HRD, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan 403 saat actor bukan HRD
- Endpoint mengembalikan 200 OK saat actor adalah HRD ('e-siti')
- Respons payload memuat status yang telah diverifikasi

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S24. Uji komponen antarmuka LeaveHRDVerificationPanel

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.test.tsx` · `LeaveHRDVerificationPanelTest` · disimpulkan · 95%

Bergantung pada: S17

Buat unit test React untuk LeaveHRDVerificationPanel yang memverifikasi: (1) daftar pengajuan cuti > 5 hari yang menunggu verifikasi ditampilkan, (2) tombol verifikasi memanggil API verifyHRDLeaveRequest dengan ID permohonan yang tepat, dan (3) callback onUpdated dipanggil setelah verifikasi sukses.

**Alasan:** Memenuhi checklist test.ui untuk komponen baru verifikasi HRD (LV-015) guna memastikan data yang ditampilkan dan dikirim sesuai kontrak.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRDVerificationPanel } from "./leave-hrd-verification-panel";

const longReq: api.LeaveRequest = {
  id: "r-long",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-01T00:00:00Z",
  endDate: "2026-11-08T00:00:00Z",
  days: 8,
  reason: "Libur panjang",
  status: "SUBMITTED",
  createdAt: "2026-10-25T00:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRDVerificationPanel", () => {
  it("renders pending long leave and calls verifyHRDLeaveRequest", async () => {
    const verified = { ...longReq, status: "VERIFIED_HRD" as const, hrdVerifiedAt: "2026-10-26T00:00:00Z" };
    const verifyMock = vi.spyOn(api, "verifyHRDLeaveRequest").mockResolvedValue(verified);
    const onUpdated = vi.fn();
    render(<LeaveHRDVerificationPanel actorId="e-siti" requests={[longReq]} onUpdated={onUpdated} />);
    expect(screen.getByText(/Rina/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Verifikasi" }));
    expect(verifyMock).toHaveBeenCalledWith("e-siti", "r-long");
    expect(onUpdated).toHaveBeenCalledWith(verified);
  });
});
```

**Kriteria penerimaan:**

- Menampilkan nama pemohon dan durasi cuti untuk permohonan > 5 hari
- Mengklik tombol 'Verifikasi' memicu panggilan API verifyHRDLeaveRequest dengan parameter actorId dan request id
- Memanggil callback onUpdated dengan objek yang diperbarui

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S25. Uji alur use case AssignSubstitute termasuk validasi penunjukan diri sendiri

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 97%

Bergantung pada: S17

Tambahkan unit test TestAssignSubstitute di service_test.go untuk menguji: (1) penunjukan pengganti tugas yang valid oleh atasan berhasil mencatat trace LV-016, (2) penolakan jika pengganti yang ditunjuk adalah pemohon cuti itu sendiri (domain.ErrSubstituteSelf), dan (3) penolakan jika aktor bukan manajer.

**Alasan:** Sesuai catatan diagram 'Pengganti adalah karyawan lain, bukan pemohon' dan checklist test.flow untuk memvalidasi transisi serta jalur penolakan.

```go
func TestAssignSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	errSelf := svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-rina")
	if !errors.Is(errSelf, domain.ErrSubstituteSelf) {
		t.Fatalf("want ErrSubstituteSelf, got %v", errSelf)
	}

	err := svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-dimas")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) < 2 || store.Log[len(store.Log)-1].Trace != domain.TraceAssignSubstitute {
		t.Fatalf("want trace LV-016, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- AssignSubstitute mengembalikan domain.ErrSubstituteSelf saat substituteID sama dengan employeeID pemohon
- AssignSubstitute sukses saat substituteID adalah karyawan lain ('e-dimas')
- Audit event mencatat trace LV-016 (TraceAssignSubstitute)

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S26. Uji endpoint HTTP POST /api/v1/leave-requests/{id}/substitute

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 97%

Bergantung pada: S17

Tambahkan test function TestAssignSubstituteEndpoint pada handler_test.go untuk menguji: (1) respons 200 OK saat atasan menunjuk pengganti tugas karyawan lain, dan (2) respons 422 Unprocessable Entity dengan code 'SUBSTITUTE_SELF' saat pengganti adalah pemohon cuti.

**Alasan:** Sesuai keputusan analis C5 dan checklist test.flow untuk menguji handler HTTP terhadap respons sukses dan penanganan error domain.ErrSubstituteSelf.

```go
func TestAssignSubstituteEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, errBody := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity || errBody["code"] != "SUBSTITUTE_SELF" {
		t.Fatalf("want 422 SUBSTITUTE_SELF, got %d %v", code, errBody)
	}

	code, okBody := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, okBody)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/substitute mengembalikan status 422 dan code 'SUBSTITUTE_SELF' jika menunjuk pemohon
- Endpoint mengembalikan status 200 OK jika menunjuk rekan kerja yang valid

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S27. Uji penunjukan karyawan pengganti tugas pada LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S17

Tambahkan pengujian unit di leave-review-panel.test.tsx untuk memverifikasi bahwa pengajuan cuti > 5 hari yang belum memiliki pengganti menampilkan select dropdown pengganti tugas (tidak memuat nama pemohon), dan memanggil assignSubstitute saat tombol 'Tunjuk Pengganti' diklik.

**Alasan:** Memenuhi checklist test.ui untuk user task 'Tunjuk pengganti tugas' yang dilakukan oleh Atasan pada LeaveReviewPanel.

```tsx
it("allows manager to assign a substitute for long leave requests", async () => {
  const assignMock = vi.spyOn(api, "assignSubstitute").mockResolvedValue({ ...base, substituteId: "e-dimas" });
  const onDecided = vi.fn();
  const longReq = { ...base, days: 8, substituteId: undefined };
  const employees = [
    { id: "e-rina", name: "Rina", role: "employee" as const },
    { id: "e-dimas", name: "Dimas", role: "employee" as const },
  ];
  render(<LeaveReviewPanel actorId="e-budi" requests={[longReq]} employees={employees} onDecided={onDecided} />);
  const select = screen.getByRole("combobox");
  expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
  await userEvent.selectOptions(select, "e-dimas");
  await userEvent.click(screen.getByRole("button", { name: /tunjuk pengganti/i }));
  expect(assignMock).toHaveBeenCalledWith("e-budi", "r1", "e-dimas");
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Dropdown pilihan pengganti tidak memuat opsi karyawan pemohon ('Rina')
- Mengklik 'Tunjuk Pengganti' memanggil assignSubstitute dengan parameter yang benar
- Callback onDecided dipanggil setelah penunjukan pengganti selesai

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S28. Uji endpoint HTTP POST /api/v1/leave-requests/{id}/notify-team

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 96%

Bergantung pada: S17

Tambahkan test function TestNotifyTeamEndpoint pada handler_test.go untuk memverifikasi endpoint notifikasi tim: (1) aktor pemohon berhasil mencatat konfirmasi notifikasi tim (status 200 OK), dan (2) aktor selain pemohon ditolak dengan status 403 atau 409.

**Alasan:** Sesuai keputusan analis untuk C6 dan checklist test.flow, memastikan endpoint langkah 'Kabari rekan satu tim' (LV-017) memverifikasi aktor dan mencatat riwayat event.

```go
func TestNotifyTeamEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-team", "e-dimas", `{}`)
	if code != http.StatusConflict && code != http.StatusForbidden {
		t.Fatalf("want conflict or forbidden for non-owner, got %d", code)
	}

	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-team", "e-rina", `{}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK for owner, got %d %v", code, res)
	}
	if len(store.Log) < 2 || store.Log[len(store.Log)-1].Trace != "LV-017" {
		t.Fatalf("want trace LV-017, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan pemohon ditolak saat memanggil endpoint notify-team
- Aktor pemohon berhasil memanggil endpoint dengan status 200 OK
- Store log mencatat event audit dengan trace 'LV-017'

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S29. Uji komponen dialog konfirmasi LeaveNotifyTeamDialog

**CREATE** `frontend/features/leave/leave-notify-team-dialog.test.tsx` · `LeaveNotifyTeamDialogTest` · disimpulkan · 96%

Bergantung pada: S17

Buat unit test React untuk komponen LeaveNotifyTeamDialog yang menguji: dialog merender teks informasi, tombol 'Konfirmasi Selesai' memanggil notifyTeam API dengan ID pengajuan, serta onClose dan onUpdated dipanggil saat berhasil.

**Alasan:** Memenuhi checklist test.ui untuk user task C6 'Kabari rekan satu tim'.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveNotifyTeamDialog } from "./leave-notify-team-dialog";

const req = { id: "r1", employeeId: "e-rina", status: "SUBMITTED" } as api.LeaveRequest;

afterEach(() => vi.restoreAllMocks());

describe("LeaveNotifyTeamDialog", () => {
  it("calls notifyTeam and invokes onClose and onUpdated", async () => {
    const updated = { ...req, status: "TEAM_NOTIFIED" as const };
    const notifyMock = vi.spyOn(api, "notifyTeam").mockResolvedValue(updated);
    const onClose = vi.fn();
    const onUpdated = vi.fn();
    render(<LeaveNotifyTeamDialog actorId="e-rina" request={req} onClose={onClose} onUpdated={onUpdated} />);
    await userEvent.click(screen.getByRole("button", { name: /konfirmasi selesai/i }));
    expect(notifyMock).toHaveBeenCalledWith("e-rina", "r1");
    expect(onUpdated).toHaveBeenCalledWith(updated);
    expect(onClose).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Dialog menampilkan teks instruksi konfirmasi pemberitahuan tim
- Klik tombol konfirmasi memanggil notifyTeam dengan ID pemohon dan ID cuti
- Memanggil callback onClose dan onUpdated setelah respons sukses

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S30. Uji use case HandoverTasks pada Application Service

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 96%

Bergantung pada: S17

Tambahkan unit test TestHandoverTasks pada service_test.go untuk memvalidasi: (1) pemohon cuti berhasil menitipkan pekerjaan ke rekan kerja lain dan mencatat trace LV-018, dan (2) penolakan jika pengguna lain yang bukan pemohon mencoba melakukan penitipan tugas.

**Alasan:** Sesuai keputusan analis untuk C7 dan checklist test.flow, memastikan use case penitipan pekerjaan ke rekan (LV-018) memverifikasi aktor dan menyimpan riwayat event.

```go
func TestHandoverTasks(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	errOther := svc.HandoverTasks(context.Background(), "e-dimas", created.ID, "e-budi", "Tugas A")
	if !errors.Is(errOther, domain.ErrConflict) && !errors.Is(errOther, domain.ErrForbidden) {
		t.Fatalf("want ErrConflict or ErrForbidden for non-requester, got %v", errOther)
	}

	err := svc.HandoverTasks(context.Background(), "e-rina", created.ID, "e-dimas", "Tugas monitoring")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) < 2 || store.Log[len(store.Log)-1].Trace != domain.TraceHandover {
		t.Fatalf("want trace LV-018, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pemanggilan HandoverTasks oleh selain pemohon cuti ditolak
- Pemanggilan HandoverTasks oleh pemohon berhasil menyimpan penugasan
- Audit event mencatat trace LV-018 (TraceHandover)

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S31. Uji endpoint HTTP POST /api/v1/leave-requests/{id}/handover

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 96%

Bergantung pada: S17

Tambahkan unit test TestHandoverTasksEndpoint pada handler_test.go untuk memverifikasi endpoint serah terima pekerjaan: mengembalikan status 200 OK ketika pemohon mengirimkan rekan penerima dan catatan tugas, serta memvalidasi respons error jika body request tidak valid.

**Alasan:** Memenuhi checklist test.flow untuk menguji implementasi endpoint HTTP langkah penitipan pekerjaan ke rekan (LV-018).

```go
func TestHandoverTasksEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"handoverToId":"e-dimas","notes":"Monitoring proyek"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d", code)
	}
	if len(store.Log) < 2 || store.Log[len(store.Log)-1].Trace != "LV-018" {
		t.Fatalf("want trace LV-018, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/handover mengembalikan status 200 OK dengan payload data valid
- Audit event store mencatat trace 'LV-018'

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S32. Uji komponen modal LeaveHandoverModal

**CREATE** `frontend/features/leave/leave-handover-modal.test.tsx` · disimpulkan · 95%

Bergantung pada: S17

Buat unit test React untuk LeaveHandoverModal yang memverifikasi: (1) dropdown rekan tidak menyertakan pemohon itu sendiri, (2) form menerima input catatan dan pilihan rekan, dan (3) submit form memanggil fungsi handoverLeaveTasks API dengan argumen yang benar.

**Alasan:** Memenuhi checklist test.ui untuk user task C7 'Titipkan pekerjaan ke rekan'.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverModal } from "./leave-handover-modal";

const req = { id: "r1", employeeId: "e-rina" } as api.LeaveRequest;
const colleagues: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-dimas", name: "Dimas", role: "employee" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverModal", () => {
  it("submits handover tasks to selected colleague", async () => {
    const handoverMock = vi.spyOn(api, "handoverLeaveTasks").mockResolvedValue({ ...req, status: "HANDOVER_COMPLETED" as const });
    const onClose = vi.fn();
    const onUpdated = vi.fn();
    render(<LeaveHandoverModal actorId="e-rina" request={req} colleagues={colleagues} onClose={onClose} onUpdated={onUpdated} />);
    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await userEvent.type(screen.getByRole("textbox"), "Selesaikan laporan mingguan");
    await userEvent.click(screen.getByRole("button", { name: /kirim penugasan/i }));
    expect(handoverMock).toHaveBeenCalledWith("e-rina", "r1", "e-dimas", "Selesaikan laporan mingguan");
    expect(onUpdated).toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Dropdown rekan tidak memuat nama pemohon ('Rina')
- Mengirim formulir memanggil handoverLeaveTasks dengan id rekan dan catatan
- Callback onClose dan onUpdated dipanggil setelah pengiriman berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S33. Uji otorisasi peninjauan atasan menolak aksi dari peran selain manajer

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 94%

Bergantung pada: S10

Tambahkan pengujian pada leave-review-panel.test.tsx untuk memverifikasi bahwa peran baru HRD ('hrd') tidak diberikan akses untuk menyetujui atau menolak permohonan cuti pada LeaveReviewPanel (hanya peran manager yang berhak meninjau).

**Alasan:** Memenuhi checklist test.authz untuk membuktikan pemisahan wewenang antara lane baru 'HRD' dan lane 'Atasan'.

```tsx
it("does not allow HRD actor to review or approve leave requests", () => {
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-siti" requests={[base]} onDecided={onDecided} />);
  expect(screen.queryByRole("button", { name: "Setujui" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Tolak" })).toBeNull();
});
```

**Kriteria penerimaan:**

- Komponen LeaveReviewPanel tidak merender tombol persetujuan/penolakan jika aktor bukan berstatus atasan/manager
- Pemisahan otorisasi peran HRD dan Manager terverifikasi pada antarmuka peninjauan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem berdasarkan tanggal mulai dan tanggal selesai yang diinputkan pengguna pada form, bukan merupakan opsi atau input pilihan manual di layar antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Keputusan percabangan dihitung secara otomatis oleh sistem berdasarkan atribut lama_cuti dari tanggal pengajuan, sehingga tidak memerlukan payload nilai keputusan khusus pada API submission.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S18)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Pilihan cabang 'Lebih dari 5 hari?' dihitung otomatis oleh sistem dari tanggal yang dimasukkan pada form pengajuan cuti, sehingga tidak memerlukan komponen pilihan UI manual oleh pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Cabang XOR ini dievaluasi secara internal pada backend berdasarkan data lama_cuti; tidak ada nilai payload API terpisah yang dikirimkan oleh pengguna untuk keputusan ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S18)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S9, S10)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S19, S20, S21)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S22, S23)
- `ACTIVITY_ADDED:LV-015` `test.ui`: ditangani (S24)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-016` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S25, S26)
- `ACTIVITY_ADDED:LV-016` `test.ui`: ditangani (S27)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-017` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S28)
- `ACTIVITY_ADDED:LV-017` `test.ui`: ditangani (S29)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-018` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S30, S31)
- `ACTIVITY_ADDED:LV-018` `test.ui`: ditangani (S32)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S8)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S10)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S22, S23, S33)

## Asumsi

- Evaluasi kondisi percabangan 'lama_cuti > 5' dilakukan secara otomatis dari selisih tanggal (days) yang sudah dihitung pada saat pembuatan pengajuan cuti.
- Durasi cuti dihitung secara inklusif (kedua ujung tanggal dihitung) sebagaimana tercantum dalam catatan proses dan implementasi domain saat ini.
- Kondisi rekan_terdampak dan pekerjaan_berjalan diinput oleh pemohon (Karyawan) pada saat pengajuan cuti berdurasi <= 5 hari.
- Skema penyimpanan data (database) untuk kolom rekan_terdampak dan pekerjaan_berjalan serta transisi statusnya ditangani pada perubahan model/aktivitas terkait.
- Pengguna dengan peran HRD diidentifikasi melalui role 'hrd' pada data tabel employees dan header permintaan X-Actor-Id.
- Penunjukan pengganti tugas untuk cuti lebih dari 5 hari dilakukan oleh Atasan melalui panel peninjauan atasan sebelum atau bersamaan dengan evaluasi akhir.
- Daftar karyawan pengganti yang dapat dipilih diperoleh dari endpoint GET /api/v1/employees.
- Karyawan menandai atau mengonfirmasi pengabaran rekan satu tim secara langsung di dalam aplikasi melalui aksi 'Kabari rekan satu tim'.
- Data rekan kerja yang dipilih untuk titipan pekerjaan diambil dari daftar karyawan yang sudah ada.
- Langkah ini dapat dilakukan oleh karyawan pemohon cuti ketika pengajuan memerlukan penitipan pekerjaan (kondisi pekerjaan_berjalan bernilai benar).
- Peran HRD direpresentasikan dengan string 'hrd' di kolom role tabel employees.
- Autentikasi aplikasi demo masih berbasis pemilihan aktor header X-Actor-Id.

## Risiko

- Pada gateway R2 (penggabungan paralel verifikasi HRD dan penunjukan pengganti tugas), perlu dipastikan apakah status record diperbarui menjadi intermediat (misal VERIFIED_HRD / SUBSTITUTE_ASSIGNED) atau baru masuk READY_FOR_REVIEW setelah kedua langkah tersebut selesai.
- Pada gateway R4 (inclusive merge untuk cuti <= 5 hari), jika kedua kondisi 'rekan_terdampak' dan 'pekerjaan_berjalan' bernilai true, transisi status sebelum keduanya selesai perlu mekanisme koordinasi di usecase layer agar tidak saling menimpa status READY_FOR_REVIEW.
- Jika kedua kondisi percabangan cuti singkat (rekan_terdampak dan pekerjaan_berjalan) bernilai false saat pengajuan, alur pengajuan langsung siap ditinjau oleh Atasan tanpa menunggu tugas perantara.
- Apakah karyawan pemohon dapat mengedit kembali pilihan affected_colleagues atau ongoing_work jika terjadi perubahan setelah formulir diajukan?
- Apakah verifikasi HRD dan penunjukan pengganti tugas oleh Atasan dapat dilakukan secara paralel tanpa urutan baku sebelum status beralih ke READY_FOR_REVIEW?
- Apakah permohonan cuti > 5 hari yang telah diverifikasi HRD dan ditunjuk penggantinya dapat langsung disetujui atasan tanpa menunggu kondisi rekan_terdampak dan pekerjaan_berjalan, ataukah kondisi tersebut hanya berlaku untuk cuti <= 5 hari sesuai BPMN?
- Jika durasi cuti tepat 5 hari, sistem mengevaluasi cabang singkat (<= 5 hari), sehingga penunjukan pengganti tugas dan verifikasi HRD tidak aktif; aturan ini telah diverifikasi sesuai batas eksklusif 'Lebih dari 5 hari?'.
- Sinkronisasi status ketika beberapa langkah paralel (seperti verifikasi HRD dan penunjukan pengganti) selesai bersamaan perlu penanganan konkurensi di basis data.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHRDVerification`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveTeamNotification`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestInclusiveBranches`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestVerifyHRD`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestVerifyHRDEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestAssignSubstituteEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestNotifyTeamEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestHandoverTasks`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHandoverTasksEndpoint`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 15 calls · 187121 tokens · 244 s
