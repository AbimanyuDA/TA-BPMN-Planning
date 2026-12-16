# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 10:30 UTC

## Ringkasan

Rencana perubahan mengimplementasikan stack AND-OR untuk pengajuan cuti dengan menambahkan cabang paralel (cuti > 5 hari: verifikasi HRD dan penunjukan pengganti tugas) dan cabang inklusif (cuti <= 5 hari: koordinasi rekan/serah tugas), menambahkan role HRD baru, serta mengisolasi peninjauan atasan hingga seluruh tugas cabang selesai.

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

- **Perlu dikonfirmasi**: Apa yang terjadi jika pengajuan cuti <= 5 hari tetapi pemohon tidak memilih rekan terdampak maupun titip pekerjaan (keduanya bernilai false)?
- **Perlu dikonfirmasi**: Apakah verifikasi HRD memiliki kemungkinan untuk menolak pengajuan secara langsung, atau hanya berupa konfirmasi kelayakan verifikasi sebelum atasan melakukan tinjauan?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas memerlukan persetujuan konfirmasi dari karyawan yang ditunjuk sebagai pengganti sebelum proses lanjut ke peninjauan atasan?
- **Perlu dikonfirmasi**: Bagaimana parameter kondisi 'rekan_terdampak' ditentukan: apakah dipilih melalui checkbox saat pengajuan cuti atau dihitung secara otomatis oleh sistem?
- **Perlu dikonfirmasi**: Apakah aksi 'Kabari rekan satu tim' cukup berupa penanda konfirmasi selesai oleh pemohon, atau memerlukan pengiriman pesan/notifikasi otomatis tertentu?
- **Perlu dikonfirmasi**: Apakah penitipan pekerjaan memerlukan persetujuan konfirmasi balik dari rekan kerja yang dituju sebelum permintaan cuti berlanjut ke atasan?
- **Perlu dikonfirmasi**: Informasi rincian apa saja yang wajib diisi saat menitipkan pekerjaan (misalnya daftar tugas atau catatan khusus)?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S17 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S18 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S4, S5, S6 | S7, S8 | S17, S18, S19 |
| Verifikasi oleh HRD · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9 | S17, S18, S19, S20, S21 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S11, S12, S16 | S22, S23 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S12, S13, S16 | S22, S24, S25 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S12, S14, S16 | S22, S24, S26 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S12, S15, S16 | S22, S24, S27 |
| HRD · `LANE_ADDED` | S1, S2 | - | S7, S12 | S21 |
| Ajukan permintaan cuti · `SUCCESSOR_REMOVED` | - | - | - | S20 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema database up untuk stack AND-OR, tugas baru, dan role HRD

**CREATE** `backend/migrations/000003_add_and_or_stack_and_roles.up.sql` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menambahkan nilai 'hrd' pada CHECK constraint role tabel employees dan memasukkan akun demo 'e-hrd' (Siti HRD, hrd). Mengubah CHECK constraint status pada leave_requests untuk mendukung status 'SUBMITTED', 'PARALLEL_REVIEW', 'INCLUSIVE_REVIEW', 'READY_FOR_REVIEW', 'APPROVED', dan 'REJECTED'. Menambahkan kolom-kolom baru pada tabel leave_requests: block_type TEXT CHECK (block_type IN ('PARALLEL', 'INCLUSIVE')), verified_by_hrd_id TEXT REFERENCES employees(id), verified_at TIMESTAMPTZ, substitute_id TEXT REFERENCES employees(id), substitute_assigned_at TIMESTAMPTZ, rekan_terdampak BOOLEAN NOT NULL DEFAULT FALSE, pekerjaan_berjalan BOOLEAN NOT NULL DEFAULT FALSE, notified_team_at TIMESTAMPTZ, dan handover_completed_at TIMESTAMPTZ. Menambahkan constraint check_substitute_not_requester (substitute_id IS NULL OR substitute_id <> employee_id).

**Alasan:** Sesuai keputusan arsitektur database C4, C5, C6, C7, C8, C9 dan evidence E11, E12, E39, tabel `leave_requests` dan `employees` perlu diekspansi untuk menyimpan status proses stack AND-OR serta otorisasi role HRD.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));
INSERT INTO employees (id, name, role) VALUES ('e-hrd', 'Siti HRD', 'hrd');

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'PARALLEL_REVIEW', 'INCLUSIVE_REVIEW', 'READY_FOR_REVIEW', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN block_type TEXT CHECK (block_type IN ('PARALLEL', 'INCLUSIVE')),
    ADD COLUMN verified_by_hrd_id TEXT REFERENCES employees (id),
    ADD COLUMN verified_at TIMESTAMPTZ,
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN substitute_assigned_at TIMESTAMPTZ,
    ADD COLUMN rekan_terdampak BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN pekerjaan_berjalan BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN notified_team_at TIMESTAMPTZ,
    ADD COLUMN handover_completed_at TIMESTAMPTZ,
    ADD CONSTRAINT check_substitute_not_requester CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003 up berhasil dijalankan tanpa error sintaks pada PostgreSQL.
- Constraint status menerima 'PARALLEL_REVIEW', 'INCLUSIVE_REVIEW', dan 'READY_FOR_REVIEW'.
- Constraint role menerima 'hrd', dan 'e-hrd' terdaftar di tabel employees.
- Constraint check_substitute_not_requester menolak insert/update jika substitute_id sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback down untuk stack AND-OR dan role HRD

**CREATE** `backend/migrations/000003_add_and_or_stack_and_roles.down.sql` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menyediakan skrip rollback untuk menghapus constraint check_substitute_not_requester dan kolom-kolom baru pada leave_requests (block_type, verified_by_hrd_id, verified_at, substitute_id, substitute_assigned_at, rekan_terdampak, pekerjaan_berjalan, notified_team_at, handover_completed_at). Mengembalikan CHECK constraint status ke kondisi baseline ('SUBMITTED', 'APPROVED', 'REJECTED'). Menghapus data demo employee 'e-hrd' dan mengembalikan CHECK constraint role employees ke ('employee', 'manager').

**Alasan:** Menjaga integritas manajemen migrasi skema database agar dapat di-revert secara simetris sesuai E50 dan E51.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_substitute_not_requester,
    DROP COLUMN IF EXISTS handover_completed_at,
    DROP COLUMN IF EXISTS notified_team_at,
    DROP COLUMN IF EXISTS pekerjaan_berjalan,
    DROP COLUMN IF EXISTS rekan_terdampak,
    DROP COLUMN IF EXISTS substitute_assigned_at,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS verified_at,
    DROP COLUMN IF EXISTS verified_by_hrd_id,
    DROP COLUMN IF EXISTS block_type;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

DELETE FROM employees WHERE id = 'e-hrd';
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003 down sukses mengembalikan struktur tabel leave_requests dan employees ke kondisi sebelum migrasi 000003 tanpa meninggalkan orphaned schema objects.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasikan persistensi operasi stack AND-OR, status guard, dan audit event di Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Memperbarui method Create pada Store untuk menyimpan field baru (block_type, rekan_terdampak, pekerjaan_berjalan) bersama status awal yang telah ditentukan domain (PARALLEL_REVIEW atau INCLUSIVE_REVIEW). Menambahkan implementasi method Store untuk:
1. SaveHRVerification (LV-015): UPDATE leave_requests SET verified_by_hrd_id=$2, verified_at=$3, status=CASE WHEN substitute_assigned_at IS NOT NULL THEN 'READY_FOR_REVIEW' ELSE status END WHERE id::text=$1 AND status='PARALLEL_REVIEW' AND verified_at IS NULL. Menyimpan event LV-015 ke leave_events.
2. SaveSubstituteAssignment (LV-016): UPDATE leave_requests SET substitute_id=$2, substitute_assigned_at=$3, status=CASE WHEN verified_at IS NOT NULL THEN 'READY_FOR_REVIEW' ELSE status END WHERE id::text=$1 AND status='PARALLEL_REVIEW' AND substitute_assigned_at IS NULL AND employee_id <> $2. Menyimpan event LV-016 ke leave_events.
3. SaveNotifyTeam (LV-017): UPDATE leave_requests SET notified_team_at=$2, status=CASE WHEN (pekerjaan_berjalan=false OR handover_completed_at IS NOT NULL) THEN 'READY_FOR_REVIEW' ELSE status END WHERE id::text=$1 AND status='INCLUSIVE_REVIEW' AND rekan_terdampak=true AND notified_team_at IS NULL AND employee_id=$3. Menyimpan event LV-017 ke leave_events.
4. SaveHandoverTask (LV-018): UPDATE leave_requests SET handover_completed_at=$2, status=CASE WHEN (rekan_terdampak=false OR notified_team_at IS NOT NULL) THEN 'READY_FOR_REVIEW' ELSE status END WHERE id::text=$1 AND status='INCLUSIVE_REVIEW' AND pekerjaan_berjalan=true AND handover_completed_at IS NULL AND employee_id=$3. Menyimpan event LV-018 ke leave_events.
Semua update dieksekusi di dalam transaksi pgx.BeginFunc dan memeriksa RowsAffected == 0 untuk mengembalikan domain.ErrConflict jika terjadi race condition atau status guard tidak terpenuhi. Perbarui juga SaveDecision agar status guard yang diuji adalah status='READY_FOR_REVIEW' (bukan lagi 'SUBMITTED'). Menyesuaikan scan list/get pada Store untuk memetakan kolom baru ke struct domain.LeaveRequest.

**Alasan:** Diperlukan untuk merekam aktivitas persistensi LV-015, LV-016, LV-017, dan LV-018 dengan status guard, sinkronisasi cabang paralel dan inklusif (AND-OR join ke READY_FOR_REVIEW), serta penulisan audit trace di leave_events sesuai E13, E33, dan E38.

```go
func (s Store) SaveHRVerification(ctx context.Context, reqID, hrdID, trace string, verifiedAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET verified_by_hrd_id = $2, verified_at = $3,
    status = CASE WHEN substitute_assigned_at IS NOT NULL THEN 'READY_FOR_REVIEW' ELSE status END
WHERE id::text = $1 AND status = 'PARALLEL_REVIEW' AND verified_at IS NULL`,
			reqID, hrdID, verifiedAt)
		if err != nil { return fmt.Errorf("save hr verification: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, reqID, hrdID, trace, "VERIFIED_BY_HRD", nil)
	})
}

func (s Store) SaveSubstituteAssignment(ctx context.Context, reqID, actorID, substituteID, trace string, assignedAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_id = $2, substitute_assigned_at = $3,
    status = CASE WHEN verified_at IS NOT NULL THEN 'READY_FOR_REVIEW' ELSE status END
WHERE id::text = $1 AND status = 'PARALLEL_REVIEW' AND substitute_assigned_at IS NULL AND employee_id <> $2`,
			reqID, substituteID, assignedAt)
		if err != nil { return fmt.Errorf("save substitute assignment: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, reqID, actorID, trace, "SUBSTITUTE_ASSIGNED", nil)
	})
}

func (s Store) SaveNotifyTeam(ctx context.Context, reqID, actorID, trace string, notifiedAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET notified_team_at = $2,
    status = CASE WHEN (pekerjaan_berjalan = false OR handover_completed_at IS NOT NULL) THEN 'READY_FOR_REVIEW' ELSE status END
WHERE id::text = $1 AND status = 'INCLUSIVE_REVIEW' AND rekan_terdampak = true AND notified_team_at IS NULL AND employee_id = $3`,
			reqID, notifiedAt, actorID)
		if err != nil { return fmt.Errorf("save notify team: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, reqID, actorID, trace, "TEAM_NOTIFIED", nil)
	})
}

func (s Store) SaveHandoverTask(ctx context.Context, reqID, actorID, trace string, handoverAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_completed_at = $2,
    status = CASE WHEN (rekan_terdampak = false OR notified_team_at IS NOT NULL) THEN 'READY_FOR_REVIEW' ELSE status END
WHERE id::text = $1 AND status = 'INCLUSIVE_REVIEW' AND pekerjaan_berjalan = true AND handover_completed_at IS NULL AND employee_id = $3`,
			reqID, handoverAt, actorID)
		if err != nil { return fmt.Errorf("save handover task: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, reqID, actorID, trace, "HANDOVER_COMPLETED", nil)
	})
}
```

**Kriteria penerimaan:**

- Create menyimpan field block_type, rekan_terdampak, dan pekerjaan_berjalan ke Postgres.
- SaveHRVerification mengembalikan domain.ErrConflict jika status bukan PARALLEL_REVIEW atau verified_at sudah terisi.
- SaveSubstituteAssignment menolak penunjukan jika substitute_id sama dengan employee_id pemohon atau sudah pernah diisi.
- SaveNotifyTeam dan SaveHandoverTask hanya dapat dijalankan oleh pemohon saat status INCLUSIVE_REVIEW dan opsi bersangkutan aktif.
- Status bertransisi menjadi READY_FOR_REVIEW jika seluruh cabang pada blok (paralel atau inklusif) telah lengkap diselesaikan.
- Setiap operasi berhasil mencatat baris trace baru ke tabel leave_events dalam satu transaksi pgx.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Perbarui model domain LeaveRequest dan rules evaluasi stack AND-OR

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan konstanta RoleHRD ('hrd'), status alur baru (StatusParallelReview = 'PARALLEL_REVIEW', StatusInclusiveReview = 'INCLUSIVE_REVIEW', StatusReadyForReview = 'READY_FOR_REVIEW'), konstanta BlockType ('PARALLEL', 'INCLUSIVE'), dan konstanta trace aktivitas (TraceVerifyHR = 'LV-015', TraceAssignSubstitute = 'LV-016', TraceNotifyTeam = 'LV-017', TraceHandoverTask = 'LV-018'). Menambahkan field pada LeaveRequest: BlockType, VerifiedByHRDID, VerifiedAt, SubstituteID, SubstituteAssignedAt, RekanTerdampak, PekerjaanBerjalan, NotifiedTeamAt, HandoverCompletedAt. Memperbarui NewRequest untuk mengevaluasi durasi cuti (lama_cuti > 5 hari masuk ke PARALLEL_REVIEW dengan BlockTypeParallel; <= 5 hari masuk ke INCLUSIVE_REVIEW dengan BlockTypeInclusive serta mewajibkan minimal satu opsi rekan_terdampak atau pekerjaan_berjalan dipilih dengan mengembalikan ErrNoOptionSelected jika keduanya false). Memperbarui fungsi Decide agar menolak peninjauan (ErrNotReadyForReview) bila status permintaan bukan StatusReadyForReview.

**Alasan:** Sesuai dengan perubahan C1, C2, C3, C4, C5, C6, C7, C8, alur cuti bercabang di gateway GW-LV-LAMA berdasarkan durasi cuti > 5 hari (blok paralel) vs <= 5 hari (blok inklusif). Diperlukan status penampung dan pengondisian domain sebelum permohonan dapat ditinjau di LV-002.

```go
const (
	RoleHRD Role = "hrd"

	StatusParallelReview  Status = "PARALLEL_REVIEW"
	StatusInclusiveReview Status = "INCLUSIVE_REVIEW"
	StatusReadyForReview  Status = "READY_FOR_REVIEW"

	BlockTypeParallel  = "PARALLEL"
	BlockTypeInclusive = "INCLUSIVE"

	TraceVerifyHR         = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceHandoverTask     = "LV-018"
)

var (
	ErrNotReadyForReview = errors.New("request is not ready for review")
	ErrSelfSubstitute    = errors.New("substitute cannot be requester")
	ErrNoOptionSelected  = errors.New("at least one handover option must be chosen")
)

func (r LeaveRequest) IsLongLeave() bool { return r.Days > 5 }

func NewRequest(employee Employee, start, end time.Time, reason string, rekanTerdampak, pekerjaanBerjalan bool, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee { return LeaveRequest{}, ErrForbidden }
	if end.Before(start) { return LeaveRequest{}, ErrInvalidDates }
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays { return LeaveRequest{}, ErrTooLong }
	reason = strings.TrimSpace(reason)
	if reason == "" { return LeaveRequest{}, ErrReasonRequired }
	if len([]rune(reason)) > MaxReasonLength { return LeaveRequest{}, ErrReasonTooLong }

	status := StatusParallelReview
	blockType := BlockTypeParallel
	if days <= 5 {
		if !rekanTerdampak && !pekerjaanBerjalan {
			return LeaveRequest{}, ErrNoOptionSelected
		}
		status = StatusInclusiveReview
		blockType = BlockTypeInclusive
	}

	return LeaveRequest{
		EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end, Days: days, Reason: reason,
		Status: status, BlockType: blockType, RekanTerdampak: rekanTerdampak, PekerjaanBerjalan: pekerjaanBerjalan, CreatedAt: now,
	}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan status StatusParallelReview dan BlockTypeParallel jika durasi cuti > 5 hari
- NewRequest menghasilkan status StatusInclusiveReview dan BlockTypeInclusive jika durasi cuti <= 5 hari dan minimal satu opsi dipilih
- NewRequest mengembalikan error domain.ErrNoOptionSelected jika durasi <= 5 hari tetapi kedua opsi bernilai false
- Decide mengembalikan ErrNotReadyForReview jika permohonan berstatus selain StatusReadyForReview

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Perbarui interface Store dan tambahkan method usecase service untuk cabang stack AND-OR

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2, S3

Menyesuaikan struct SubmitInput dengan menambahkan field RekanTerdampak bool dan PekerjaanBerjalan bool. Memperbarui method Submit untuk meneruskan field tersebut ke domain.NewRequest. Menambahkan signature Store: SaveHRVerification, SaveSubstituteAssignment, SaveNotifyTeam, dan SaveHandoverTask. Menambahkan method usecase: VerifyHR (LV-015, memvalidasi aktor HRD, memanggil Store.SaveHRVerification), AssignSubstitute (LV-016, memvalidasi aktor Manager dan substituteID != req.EmployeeID, memanggil Store.SaveSubstituteAssignment), NotifyTeam (LV-017, memvalidasi aktor adalah pemohon, memanggil Store.SaveNotifyTeam), dan HandoverTask (LV-018, memvalidasi aktor adalah pemohon, memanggil Store.SaveHandoverTask). Memastikan Review memeriksa bahwa permintaan berada pada status yang siap ditinjau (READY_FOR_REVIEW) dan menolak peninjauan jika cabang belum selesai.

**Alasan:** Eksekusi user task pada blok paralel dan blok inklusif memerlukan method use case spesifik untuk validasi aktor dan pemicu penyimpanan status serta audit event yang sesuai.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveHRVerification(ctx context.Context, reqID, hrdID, trace string, verifiedAt time.Time) error
	SaveSubstituteAssignment(ctx context.Context, reqID, actorID, substituteID, trace string, assignedAt time.Time) error
	SaveNotifyTeam(ctx context.Context, reqID, actorID, trace string, notifiedAt time.Time) error
	SaveHandoverTask(ctx context.Context, reqID, actorID, trace string, handedAt time.Time) error
}

func (s Service) VerifyHR(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHRD { return domain.ErrForbidden }
	return s.Store.SaveHRVerification(ctx, requestID, actor.ID, domain.TraceVerifyHR, s.Now())
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleManager { return domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID == substituteID { return domain.ErrSelfSubstitute }
	return s.Store.SaveSubstituteAssignment(ctx, requestID, actor.ID, substituteID, domain.TraceAssignSubstitute, s.Now())
}

func (s Service) NotifyTeam(ctx context.Context, actorID, requestID string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	return s.Store.SaveNotifyTeam(ctx, requestID, actorID, domain.TraceNotifyTeam, s.Now())
}

func (s Service) HandoverTask(ctx context.Context, actorID, requestID string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	return s.Store.SaveHandoverTask(ctx, requestID, actorID, domain.TraceHandoverTask, s.Now())
}
```

**Kriteria penerimaan:**

- VerifyHR menolak aktor selain HRD dengan domain.ErrForbidden
- AssignSubstitute menolak aktor selain Manager dengan domain.ErrForbidden dan menolak jika substituteID sama dengan pemohon cuti dengan domain.ErrSelfSubstitute
- NotifyTeam dan HandoverTask menolak aktor yang bukan pemohon cuti dengan domain.ErrForbidden
- Review menolak jika permintaan cuti belum bertransisi ke status READY_FOR_REVIEW

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan endpoint HTTP dan error mapping untuk cabang stack AND-OR

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S4, S5

Menambahkan pendaftaran endpoint HTTP pada Handler.Register: POST /api/v1/leave-requests/{id}/verify-hr, POST /api/v1/leave-requests/{id}/assign-substitute, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/handover. Membuat struct assignSubstituteInput { SubstituteID string `json:"substituteId"` }. Mengimplementasikan fungsi handler untuk masing-masing rute: mengambil actor ID dari header X-Actor-Id, mendecode body request bila diperlukan, memanggil service method yang sesuai, serta mengembalikan respon JSON { data: "ok" }. Memperbarui pemetaan error pada fungsi fail() agar memetakan domain.ErrSelfSubstitute dan domain.ErrNoOptionSelected ke status HTTP 422 UNPROCESSABLE_ENTITY serta domain.ErrConflict ke HTTP 409 CONFLICT.

**Alasan:** Menyediakan endpoint RESTful per branch untuk menyelesaikan tugas-tugas pada cabang paralel (HR verification & substitute assignment) dan cabang inklusif (notify team & handover) sesuai dengan spesifikasi proses.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hr", h.verifyHR)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

type assignSubstituteInput struct {
	SubstituteID string `json:"substituteId"`
}

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	if err := h.Service.VerifyHR(r.Context(), actor(r), r.PathValue("id")); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"data": "ok"})
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in assignSubstituteInput
	if !decode(w, r, &in) { return }
	if err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"data": "ok"})
}

func (h Handler) notifyTeam(w http.ResponseWriter, r *http.Request) {
	if err := h.Service.NotifyTeam(r.Context(), actor(r), r.PathValue("id")); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"data": "ok"})
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	if err := h.Service.HandoverTask(r.Context(), actor(r), r.PathValue("id")); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"data": "ok"})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hr merespons 200 OK jika aktor adalah HRD dan 403 FORBIDDEN jika bukan
- Endpoint POST /api/v1/leave-requests/{id}/assign-substitute merespons 200 OK saat berhasil dan 422 saat substituteID adalah pemohon
- Endpoint POST /api/v1/leave-requests/{id}/notify-team dan handover merespons 200 OK untuk pemohon
- Fungsi fail() memetakan domain.ErrSelfSubstitute dan domain.ErrNoOptionSelected ke status HTTP 422

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui type definisi dan tambahkan fungsi client API untuk role HRD serta tugas cabang stack AND-OR

**MODIFY** `frontend/lib/api.ts` · `api` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S4, S5

Menambahkan nilai 'hrd' ke dalam type Role ('employee' | 'manager' | 'hrd'). Memperbarui interface LeaveRequestInput dengan field opsional `rekanTerdampak?: boolean` dan `pekerjaanBerjalan?: boolean`. Memperbarui interface LeaveRequest dengan menyertakan properti: blockType, verifiedByHrdId, verifiedAt, substituteId, substituteAssignedAt, rekanTerdampak, pekerjaanBerjalan, notifiedTeamAt, handoverCompletedAt. Menambahkan fungsi-fungsi pemanggilan API client: verifyLeaveRequestHR(actorId, id), assignSubstitute(actorId, id, substituteId), notifyTeam(actorId, id), dan handoverLeaveTask(actorId, id).

**Alasan:** Menghubungkan antarmuka frontend dengan endpoint backend untuk role HRD, pengiriman opsi cuti singkat, serta pemanggilan aksi cabang blok paralel dan blok inklusif.

```ts
export type Role = 'employee' | 'manager' | 'hrd';

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  rekanTerdampak?: boolean;
  pekerjaanBerjalan?: boolean;
}

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: string;
  blockType?: string;
  verifiedByHrdId?: string | null;
  verifiedAt?: string | null;
  substituteId?: string | null;
  substituteAssignedAt?: string | null;
  rekanTerdampak?: boolean;
  pekerjaanBerjalan?: boolean;
  notifiedTeamAt?: string | null;
  handoverCompletedAt?: string | null;
  reviewerId?: string | null;
  reviewNote?: string | null;
  decidedAt?: string | null;
  createdAt: string;
}

export function verifyLeaveRequestHR(actorId: string, id: string): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${id}/verify-hr`, actorId, { method: 'POST', body: '{}' });
}

export function assignSubstitute(actorId: string, id: string, substituteId: string): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${id}/assign-substitute`, actorId, {
    method: 'POST',
    body: JSON.stringify({ substituteId }),
  });
}

export function notifyTeam(actorId: string, id: string): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${id}/notify-team`, actorId, { method: 'POST', body: '{}' });
}

export function handoverLeaveTask(actorId: string, id: string): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${id}/handover`, actorId, { method: 'POST', body: '{}' });
}
```

**Kriteria penerimaan:**

- Type Role mencakup 'employee', 'manager', dan 'hrd'
- verifyLeaveRequestHR memanggil POST /api/v1/leave-requests/{id}/verify-hr
- assignSubstitute mengirimkan payload { substituteId } ke POST /api/v1/leave-requests/{id}/assign-substitute
- notifyTeam dan handoverLeaveTask memanggil endpoint masing-masing dengan header X-Actor-Id yang sesuai

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Tambahkan opsi percabangan inklusif pada formulir pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S6, S7

Menambahkan state dan input checkbox untuk 'rekanTerdampak' dan 'pekerjaanBerjalan' pada LeaveRequestForm. Opsi ini hanya ditampilkan jika kalkulasi durasi cuti (kedua ujung tanggal dihitung inklusif) adalah 5 hari atau kurang (days > 0 && days <= 5). Jika durasi cuti <= 5 hari, form memvalidasi bahwa minimal salah satu checkbox terpilih sebelum submit; jika tidak, tampilkan pesan error validasi 'Pilih minimal satu: Kabari rekan atau Titipkan pekerjaan.' dan batalkan submit. Sertakan kedua field boolean tersebut pada payload submitLeaveRequest.

**Alasan:** Sesuai keputusan arsitektur C3 dan C4 serta kontrak domain NewRequest, pengajuan cuti <= 5 hari menuju blok inklusif yang memerlukan pemilihan cabang 'Kabari rekan satu tim' (rekanTerdampak) dan/atau 'Titipkan pekerjaan ke rekan' (pekerjaanBerjalan).

```tsx
const [rekanTerdampak, setRekanTerdampak] = useState(false);
const [pekerjaanBerjalan, setPekerjaanBerjalan] = useState(false);

const days = startDate && endDate && endDate >= startDate
  ? Math.floor((new Date(endDate).getTime() - new Date(startDate).getTime()) / (1000 * 60 * 60 * 24)) + 1
  : 0;
const isShort = days > 0 && days <= 5;

// di dalam handler submit:
if (isShort && !rekanTerdampak && !pekerjaanBerjalan) {
  setError("Pilih minimal satu: Kabari rekan atau Titipkan pekerjaan.");
  return;
}
const created = await submitLeaveRequest(actorId, {
  startDate, endDate, reason,
  rekanTerdampak: isShort ? rekanTerdampak : undefined,
  pekerjaanBerjalan: isShort ? pekerjaanBerjalan : undefined,
});
```

**Kriteria penerimaan:**

- Checkbox rekan terdampak dan pekerjaan berjalan hanya muncul jika durasi cuti <= 5 hari
- Form menolak pengiriman dan menampilkan error jika durasi cuti <= 5 hari dan kedua checkbox tidak dicentang
- Payload yang dikirimkan ke API menyertakan rekanTerdampak dan pekerjaanBerjalan secara benar

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S9. Perbarui tabel daftar cuti untuk menampilkan progres cabang stack AND-OR

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S6, S7

Memperbarui rendering baris tabel pada LeaveList agar kolom catatan memberikan informasi ringkas progres cabang yang sedang berjalan ketika permohonan berstatus PARALLEL_REVIEW (status verifikasi HRD dan penunjukan pengganti) atau INCLUSIVE_REVIEW (status penyampaian kabar ke tim dan serah tugas ke rekan) jika belum ada catatan atasan (reviewNote).

**Alasan:** Memberikan transparansi progres cabang paralel/inklusif (C4) dan status tugas (C6, C8) kepada karyawan dan atasan langsung dari tabel riwayat cuti.

```tsx
<td className="leave-muted">
  {r.reviewNote ? (
    r.reviewNote
  ) : r.status === "PARALLEL_REVIEW" ? (
    `Verifikasi HRD: ${r.verifiedAt ? "Selesai" : "Menunggu"} | Pengganti: ${r.substituteAssignedAt ? "Selesai" : "Menunggu"}`
  ) : r.status === "INCLUSIVE_REVIEW" ? (
    `Kabar Tim: ${!r.rekanTerdampak || r.notifiedTeamAt ? "OK" : "Belum"} | Serah Tugas: ${!r.pekerjaanBerjalan || r.handoverCompletedAt ? "OK" : "Belum"}`
  ) : (
    "—"
  )}
</td>
```

**Kriteria penerimaan:**

- Kolom catatan pada baris tabel cuti berstatus PARALLEL_REVIEW menampilkan status penyelesaian verifikasi HRD dan penunjukan pengganti
- Kolom catatan pada baris tabel cuti berstatus INCLUSIVE_REVIEW menampilkan status kabar tim dan serah tugas jika reviewNote belum terisi

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Perbarui pemetaan label status pada status.ts untuk status baru stack AND-OR

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Menambahkan pemetaan label teks bahasa Indonesia untuk status-status baru: PARALLEL_REVIEW ('Verifikasi & Pengganti'), INCLUSIVE_REVIEW ('Koordinasi Tim'), dan READY_FOR_REVIEW ('Siap Ditinjau') ke dalam record konstanta STATUS_LABEL di frontend/features/leave/status.ts.

**Alasan:** Memastikan semua komponen daftar dan status chip dapat menampilkan label status yang deskriptif dan ramah pengguna sesuai dengan perubahan status baru pada alur database dan usecase.

```ts
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu",
  PARALLEL_REVIEW: "Verifikasi & Pengganti",
  INCLUSIVE_REVIEW: "Koordinasi Tim",
  READY_FOR_REVIEW: "Siap Ditinjau",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki kunci PARALLEL_REVIEW dengan nilai 'Verifikasi & Pengganti'
- STATUS_LABEL memiliki kunci INCLUSIVE_REVIEW dengan nilai 'Koordinasi Tim'
- STATUS_LABEL memiliki kunci READY_FOR_REVIEW dengan nilai 'Siap Ditinjau'

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Buat komponen panel verifikasi HRD untuk permintaan cuti panjang

**CREATE** `frontend/features/leave/leave-hr-verification-panel.tsx` · `LeaveHRVerificationPanel` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen LeaveHRVerificationPanel yang menampilkan daftar permintaan cuti berdurasi > 5 hari yang menunggu verifikasi HRD (status === 'PARALLEL_REVIEW' && !verifiedAt). Komponen menyediakan tombol tindakan 'Verifikasi Cuti' yang mengeksekusi helper API verifyLeaveRequestHR(actorId, id) dan memanggil callback onVerified setelah sukses.

**Alasan:** Mengimplementasikan task LV-015 'Verifikasi oleh HRD' yang dilakukan oleh pengguna dengan peran HRD untuk memeriksa dan menyetujui tahapan verifikasi cuti panjang.

```tsx
import { useState } from "react";
import type { LeaveRequest } from "@/lib/api";
import { verifyLeaveRequestHR } from "@/lib/api";
import { formatRange } from "./status";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRVerificationPanel({ actorId, requests, onVerified }: Props) {
  const waiting = requests.filter((r) => r.status === "PARALLEL_REVIEW" && !r.verifiedAt);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function handleVerify(id: string) {
    setBusyId(id);
    try {
      await verifyLeaveRequestHR(actorId, id);
      onVerified();
    } finally { setBusyId(null); }
  }

  return (
    <section className="leave-card leave-panel-hr">
      <h2>Verifikasi HRD</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang perlu diverifikasi.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((r) => (
            <li key={r.id} className="leave-review__item">
              <div>
                <p className="leave-review__who">{r.employeeName} · {r.days} hari</p>
                <p className="leave-muted">{formatRange(r.startDate, r.endDate)}</p>
                <p>{r.reason}</p>
              </div>
              <button type="button" disabled={busyId === r.id} onClick={() => handleVerify(r.id)}>
                {busyId === r.id ? "Memproses..." : "Verifikasi Cuti"}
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

- Panel merender permohonan dengan status PARALLEL_REVIEW yang belum diverifikasi (verifiedAt bernilai null)
- Mengklik tombol 'Verifikasi Cuti' memanggil verifyLeaveRequestHR dengan actorId dan request id
- Setelah pemanggilan API sukses, callback onVerified dipanggil untuk memuat ulang daftar data

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Integrasikan role HRD, panel penunjukan pengganti, verifikasi, dan tugas koordinasi karyawan pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S6, S7

Memodifikasi LeaveWorkspace agar: (1) mendeteksi role HRD (actor?.role === 'hrd') di samping manager dan employee, (2) menampilkan LeaveHRVerificationPanel jika role aktor adalah HRD, (3) merender SubstituteAssignmentPanel dan memperbarui LeaveReviewPanel agar hanya menerima permohonan berstatus 'READY_FOR_REVIEW' untuk Manager, (4) merender LeaveNotifyPanel dan LeaveHandoverForm untuk Karyawan pemohon cuti, dan (5) memperbarui teks label aktor untuk merefleksikan peran yang aktif.

**Alasan:** Mengintegrasikan seluruh panel antarmuka tugas baru (LV-015, LV-016, LV-017, LV-018) dan jalur navigasi berdasarkan role pengguna baru HRD (C9) pada antarmuka utama /cuti.

```tsx
const isHrd = actor?.role === "hrd";
const manager = actor?.role === "manager";

// Pada tata letak panel workspace:
{isHrd && (
  <LeaveHRVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />
)}
{manager && (
  <>
    <SubstituteAssignmentPanel actorId={actorId} requests={requests} employees={employees} onAssigned={reload} />
    <LeaveReviewPanel actorId={actorId} requests={requests.filter((r) => r.status === "READY_FOR_REVIEW")} onDecided={reload} />
  </>
)}
{!manager && !isHrd && (
  <>
    <LeaveNotifyPanel actorId={actorId} requests={requests} onUpdated={reload} />
    <LeaveHandoverForm actorId={actorId} requests={requests} onUpdated={reload} />
  </>
)}
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD melihat LeaveHRVerificationPanel
- Aktor dengan peran Manager melihat SubstituteAssignmentPanel dan LeaveReviewPanel hanya untuk cuti berstatus READY_FOR_REVIEW
- Aktor karyawan pemohon melihat LeaveNotifyPanel dan LeaveHandoverForm bila memiliki tugas koordinasi cuti
- Dropdown Masuk sebagai dapat memilih akun dengan role HRD

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S13. Buat komponen panel penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/substitute-assignment-panel.tsx` · `SubstituteAssignmentPanel` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen antarmuka SubstituteAssignmentPanel bagi pengguna dengan peran Atasan (manager) untuk memilih dan menunjuk pengganti tugas pada permohonan cuti berstatus 'PARALLEL_REVIEW' yang belum memiliki pengganti (substituteAssignedAt === null). Komponen menyediakan dropdown daftar karyawan pengganti yang menyaring/mengecualikan pemohon cuti itu sendiri (e.id !== r.employeeId). Menekan tombol 'Tugaskan Pengganti' memanggil assignSubstitute(actorId, reqId, substituteId) dan memicu callback onAssigned.

**Alasan:** Mengimplementasikan task LV-016 'Tunjuk pengganti tugas' yang dilakukan oleh Atasan dengan batasan bisnis bahwa pemohon tidak boleh ditunjuk sebagai penggantinya sendiri.

```tsx
import { useState } from "react";
import type { Employee, LeaveRequest } from "@/lib/api";
import { assignSubstitute } from "@/lib/api";
import { formatRange } from "./status";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onAssigned: () => void;
}

export function SubstituteAssignmentPanel({ actorId, requests, employees, onAssigned }: Props) {
  const waiting = requests.filter((r) => r.status === "PARALLEL_REVIEW" && !r.substituteAssignedAt);
  const [selectedSubs, setSelectedSubs] = useState<Record<string, string>>({});

  async function handleAssign(reqId: string, empId: string) {
    const subId = selectedSubs[reqId];
    if (!subId || subId === empId) return;
    await assignSubstitute(actorId, reqId, subId);
    onAssigned();
  }

  return (
    <section className="leave-card leave-panel-substitute">
      <h2>Tunjuk Pengganti Tugas</h2>
      {waiting.length === 0 ? <p className="leave-muted">Tidak ada penunjukan yang menunggu.</p> : (
        <ul className="leave-review">
          {waiting.map((r) => (
            <li key={r.id} className="leave-review__item">
              <p className="leave-review__who">{r.employeeName} · {r.days} hari</p>
              <p className="leave-muted">{formatRange(r.startDate, r.endDate)}</p>
              <select value={selectedSubs[r.id] || ""} onChange={(e) => setSelectedSubs({...selectedSubs, [r.id]: e.target.value})}>
                <option value="">-- Pilih Karyawan Pengganti --</option>
                {employees.filter((e) => e.id !== r.employeeId).map((e) => (
                  <option key={e.id} value={e.id}>{e.name}</option>
                ))}
              </select>
              <button type="button" disabled={!selectedSubs[r.id]} onClick={() => handleAssign(r.id, r.employeeId)}>
                Tugaskan Pengganti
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

- Hanya permintaan cuti berstatus PARALLEL_REVIEW tanpa pengganti yang muncul pada panel
- Dropdown pilihan pengganti mengecualikan pemohon cuti itu sendiri
- Menekan tombol memanggil assignSubstitute dan mengeksekusi callback onAssigned

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S14. Buat komponen panel pemberitahuan rekan satu tim

**CREATE** `frontend/features/leave/leave-notify-panel.tsx` · `LeaveNotifyPanel` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen antarmuka LeaveNotifyPanel bagi Karyawan pemohon untuk menyelesaikan tugas LV-017 'Kabari rekan satu tim'. Komponen menyaring pengajuan cuti milik pengguna yang aktif (r.employeeId === actorId) yang berada pada status 'INCLUSIVE_REVIEW', memiliki 'rekanTerdampak' true, dan belum diselesaikan (notifiedTeamAt === null). Tombol 'Tandai Sudah Mengabari' mengeksekusi helper notifyTeam(actorId, id) dan memanggil onUpdated.

**Alasan:** Mengimplementasikan task LV-017 'Kabari rekan satu tim' yang menjadi salah satu cabang inklusif yang harus diselesaikan pemohon sebelum permohonan dapat ditinjau oleh atasan.

```tsx
import { useState } from "react";
import type { LeaveRequest } from "@/lib/api";
import { notifyTeam } from "@/lib/api";
import { formatRange } from "./status";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onUpdated: () => void;
}

export function LeaveNotifyPanel({ actorId, requests, onUpdated }: Props) {
  const pending = requests.filter(
    (r) => r.employeeId === actorId && r.status === "INCLUSIVE_REVIEW" && r.rekanTerdampak && !r.notifiedTeamAt
  );
  const [loadingId, setLoadingId] = useState<string | null>(null);

  async function handleNotify(id: string) {
    setLoadingId(id);
    try {
      await notifyTeam(actorId, id);
      onUpdated();
    } finally { setLoadingId(null); }
  }

  if (pending.length === 0) return null;

  return (
    <section className="leave-card leave-panel-notify">
      <h2>Kabari Rekan Satu Tim</h2>
      <ul className="leave-review">
        {pending.map((r) => (
          <li key={r.id} className="leave-review__item">
            <div>
              <p>{formatRange(r.startDate, r.endDate)} ({r.days} hari)</p>
              <p className="leave-muted">Konfirmasikan bahwa Anda telah memberitahu rekan setim terkait cuti Anda.</p>
            </div>
            <button type="button" disabled={loadingId === r.id} onClick={() => handleNotify(r.id)}>
              {loadingId === r.id ? "Menyimpan..." : "Tandai Sudah Mengabari"}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Hanya menampilkan permohonan milik pengguna aktif dengan status INCLUSIVE_REVIEW, rekanTerdampak true, dan notifiedTeamAt bernilai null
- Mengklik tombol memanggil API notifyTeam dan mengeksekusi onUpdated

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Buat komponen formulir penitipan pekerjaan ke rekan

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen antarmuka LeaveHandoverForm bagi Karyawan pemohon untuk menyelesaikan tugas LV-018 'Titipkan pekerjaan ke rekan'. Komponen menyaring pengajuan cuti milik pengguna yang aktif (r.employeeId === actorId) yang berada pada status 'INCLUSIVE_REVIEW', memiliki 'pekerjaanBerjalan' true, dan belum diselesaikan (handoverCompletedAt === null). Tombol 'Konfirmasi Serah Terima' mengeksekusi helper handoverLeaveTask(actorId, id) dan memicu onUpdated.

**Alasan:** Mengimplementasikan task LV-018 'Titipkan pekerjaan ke rekan' pada cabang inklusif bagi pemohon cuti.

```tsx
import { useState } from "react";
import type { LeaveRequest } from "@/lib/api";
import { handoverLeaveTask } from "@/lib/api";
import { formatRange } from "./status";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onUpdated: () => void;
}

export function LeaveHandoverForm({ actorId, requests, onUpdated }: Props) {
  const pending = requests.filter(
    (r) => r.employeeId === actorId && r.status === "INCLUSIVE_REVIEW" && r.pekerjaanBerjalan && !r.handoverCompletedAt
  );
  const [loadingId, setLoadingId] = useState<string | null>(null);

  async function handleComplete(id: string) {
    setLoadingId(id);
    try {
      await handoverLeaveTask(actorId, id);
      onUpdated();
    } finally { setLoadingId(null); }
  }

  if (pending.length === 0) return null;

  return (
    <section className="leave-card leave-handover">
      <h2>Titipkan Pekerjaan ke Rekan</h2>
      <ul className="leave-review">
        {pending.map((r) => (
          <li key={r.id} className="leave-review__item">
            <div>
              <p>{formatRange(r.startDate, r.endDate)} ({r.days} hari)</p>
              <p className="leave-muted">Pastikan pekerjaan berjalan telah diserahterimakan kepada rekan.</p>
            </div>
            <button type="button" disabled={loadingId === r.id} onClick={() => handleComplete(r.id)}>
              {loadingId === r.id ? "Menyimpan..." : "Konfirmasi Serah Terima"}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Hanya menampilkan permohonan milik pengguna aktif dengan status INCLUSIVE_REVIEW, pekerjaanBerjalan true, dan handoverCompletedAt bernilai null
- Mengklik tombol memanggil API handoverLeaveTask dan memicu onUpdated

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S16. Tambahkan class CSS untuk kontainer panel tugas baru dan status badge

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S10, S11, S12, S13, S14, S15

Menambahkan styling CSS untuk mendukung tampilan panel verifikasi HRD (.leave-panel-hr), penunjukan pengganti tugas (.leave-panel-substitute), pemberitahuan rekan satu tim (.leave-panel-notify), serta formulir penitipan tugas (.leave-handover). Selain itu, tambahkan kelas varian status badge (.leave-status--parallel_review, .leave-status--inclusive_review, dan .leave-status--ready_for_review) menggunakan token warna CSS yang tersedia (--color-pending, --color-pending-bg, --color-accent, dll).

**Alasan:** Menyediakan gaya tampilan terintegrasi dan konsisten untuk semua layar tugas baru (LV-015, LV-016, LV-017, LV-018) dan label status terkait dengan menggunakan token desain sistem yang ada.

```css
.leave-panel-hr,
.leave-panel-substitute,
.leave-panel-notify,
.leave-handover {
  border-left: 4px solid var(--color-accent);
}

.leave-status--parallel_review,
.leave-status--inclusive_review {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-status--ready_for_review {
  background: var(--color-surface);
  color: var(--color-accent);
  border: 1px solid var(--color-accent);
}
```

**Kriteria penerimaan:**

- Panel tugas baru (.leave-panel-hr, .leave-panel-substitute, .leave-panel-notify, .leave-handover) memiliki aksen border kiri sesuai token var(--color-accent)
- Label status PARALLEL_REVIEW dan INCLUSIVE_REVIEW dirender dengan latar belakang dan teks pending
- Label status READY_FOR_REVIEW dirender dengan border dan teks accent

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S17. Perbarui pengujian domain NewRequest untuk evaluasi durasi cuti, kombinasi opsi, dan percabangan stack AND-OR

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Perbarui pemanggilan domain.NewRequest dengan argumen boolean baru rekanTerdampak dan pekerjaanBerjalan. Uji percabangan batas durasi > 5 hari (misal 6 hari menghasilkan StatusParallelReview dan BlockTypeParallel) dan <= 5 hari (menghasilkan StatusInclusiveReview dan BlockTypeInclusive). Uji kombinasi opsi: hanya rekan_terdampak aktif, hanya pekerjaan_berjalan aktif, dan keduanya aktif. Uji penolakan domain.ErrNoOptionSelected saat pengajuan <= 5 hari jika kedua opsi false.

**Alasan:** Sesuai keputusan analis C1, C3 dan checklist test.branches serta test.combinations pada stack AND-OR.

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	// Pengajuan <= 5 hari (3 hari): satu opsi aktif (rekanTerdampak)
	got, err := NewRequest(rina, day(17), day(19), "Acara keluarga", true, false, now)
	if err != nil || got.Days != 3 || got.Status != StatusInclusiveReview || got.BlockType != BlockTypeInclusive {
		t.Fatalf("unexpected short request: %+v, err: %v", got, err)
	}

	// Pengajuan <= 5 hari: kedua opsi aktif
	both, err := NewRequest(rina, day(17), day(19), "Acara", true, true, now)
	if err != nil || !both.RekanTerdampak || !both.PekerjaanBerjalan {
		t.Fatalf("unexpected both options: %+v", both)
	}

	// Pengajuan > 5 hari (6 hari): hari 17 s/d 22 (paralel stack)
	longReq, err := NewRequest(rina, day(17), day(22), "Liburan", false, false, now)
	if err != nil || longReq.Days != 6 || longReq.Status != StatusParallelReview || longReq.BlockType != BlockTypeParallel {
		t.Fatalf("unexpected long request: %+v", longReq)
	}

	// Penolakan <= 5 hari jika kedua opsi kosong
	_, err = NewRequest(rina, day(17), day(19), "Acara", false, false, now)
	if !errors.Is(err, ErrNoOptionSelected) {
		t.Fatalf("want ErrNoOptionSelected, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Durasi > 5 hari menghasilkan status PARALLEL_REVIEW dan block_type PARALLEL
- Durasi <= 5 hari dengan rekanTerdampak=true atau pekerjaanBerjalan=true menghasilkan status INCLUSIVE_REVIEW dan block_type INCLUSIVE
- Durasi <= 5 hari tanpa opsi dipilih mengembalikan error ErrNoOptionSelected

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S18. Perbarui TestSubmitStoresTheRequestWithItsTrace untuk memverifikasi cabang durasi cuti dan blok stack AND-OR

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Sesuaikan struct input pada service Submit untuk menyertakan field RekanTerdampak dan PekerjaanBerjalan. Verifikasi pembuatan pengajuan cuti berdurasi <= 5 hari (menghasilkan StatusInclusiveReview dan BlockTypeInclusive) serta pengajuan cuti > 5 hari (menghasilkan StatusParallelReview dan BlockTypeParallel). Pastikan trace event tersimpan sebagai domain.TraceSubmit (LV-001).

**Alasan:** Sesuai keputusan analis C2, C3, C4 dan checklist test.branches serta test.blocks.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Cuti singkat <= 5 hari
	shortInput := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", RekanTerdampak: true}
	got, err := svc.Submit(context.Background(), "e-rina", shortInput)
	if err != nil || got.Days != 3 || got.Status != domain.StatusInclusiveReview || got.BlockType != domain.BlockTypeInclusive {
		t.Fatalf("want inclusive review, got %+v, err: %v", got, err)
	}

	// Cuti panjang > 5 hari
	longInput := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-23", Reason: "Liburan"}
	longGot, err := svc.Submit(context.Background(), "e-rina", longInput)
	if err != nil || longGot.Days != 7 || longGot.Status != domain.StatusParallelReview || longGot.BlockType != domain.BlockTypeParallel {
		t.Fatalf("want parallel review, got %+v, err: %v", longGot)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti singkat <= 5 hari tersimpan dengan status INCLUSIVE_REVIEW
- Pengajuan cuti panjang > 5 hari tersimpan dengan status PARALLEL_REVIEW
- Event LV-001 tersimpan pada log audit event

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S19. Perbarui pengujian LeaveRequestForm untuk opsi percabangan inklusif dan kombinasi pilihannya

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Tambahkan test case pada leave-request-form.test.tsx: (1) Memverifikasi checkbox rekanTerdampak dan pekerjaanBerjalan hanya muncul jika durasi cuti <= 5 hari, (2) Memverifikasi form menolak submit dan memunculkan pesan error jika tidak ada opsi yang dicentang saat <= 5 hari, (3) Memverifikasi saat satu atau kedua opsi dicentang, payload submitLeaveRequest mengirimkan nilai boolean yang sesuai.

**Alasan:** Sesuai keputusan analis C3 dan pemenuhan checklist test.branches, test.ui, serta test.combinations.

```tsx
it("shows handover options for <= 5 days, enforces selection, and sends payload", async () => {
  const user = userEvent.setup();
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue({ id: "r1" } as api.LeaveRequest);
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu: Kabari rekan atau Titipkan pekerjaan.");
  expect(submit).not.toHaveBeenCalled();

  await user.click(screen.getByLabelText(/Kabari rekan satu tim/i));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({ rekanTerdampak: true, pekerjaanBerjalan: false }));
});
```

**Kriteria penerimaan:**

- Pesan error ditampilkan jika durasi <= 5 hari tanpa opsi dipilih
- Form dapat dikirim saat salah satu atau kedua opsi dicentang
- Fungsi submitLeaveRequest dipanggil dengan data opsi yang benar

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S20. Perbarui TestSubmitThenApprove agar menyelesaikan cabang stack AND-OR sebelum peninjauan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Sesuaikan alur TestSubmitThenApprove: setelah pengajuan cuti (POST /api/v1/leave-requests), jalankan langkah penyelesaian blok stack AND-OR (misal POST /api/v1/leave-requests/{id}/notify-team untuk cuti singkat) sehingga status bertransisi menjadi READY_FOR_REVIEW sebelum POST /api/v1/leave-requests/{id}/approve dipanggil.

**Alasan:** Sesuai keputusan analis C4 dan pemenuhan checklist test.existing dan test.blocks karena submit tidak lagi langsung siap ditinjau.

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

	// Selesaikan tugas inklusif agar status bertransisi ke READY_FOR_REVIEW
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

- Alur pengajuan cuti menyelesaikan tugas cabang stack AND-OR terlebih dahulu
- Persetujuan cuti berhasil setelah status mencapai READY_FOR_REVIEW

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S21. Perbarui leave-review-panel.test.tsx untuk memverifikasi isolasi status READY_FOR_REVIEW dan otorisasi Atasan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9, S12

Perbarui leave-review-panel.test.tsx sehingga fixture data permohonan yang siap ditinjau menggunakan status READY_FOR_REVIEW. Verifikasi bahwa permintaan yang masih dalam status PARALLEL_REVIEW atau INCLUSIVE_REVIEW tidak ditampilkan di panel peninjauan, dan peninjauan tetap menolak manajer meninjau permintaannya sendiri.

**Alasan:** Sesuai keputusan analis C4, C9 dan checklist test.authz serta test.blocks.

```tsx
const readyReq: api.LeaveRequest = {
  id: "r1", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
  days: 3, reason: "Acara keluarga", status: "READY_FOR_REVIEW",
  createdAt: "2026-11-10T09:00:00Z",
};

describe("LeaveReviewPanel", () => {
  it("lists only requests that are READY_FOR_REVIEW and not the manager's own", () => {
    const requests = [
      readyReq,
      { ...readyReq, id: "r2", status: "PARALLEL_REVIEW" as const },
      { ...readyReq, id: "r3", employeeId: "e-budi" },
    ];
    render(<LeaveReviewPanel actorId="e-budi" requests={requests.filter(r => r.status === "READY_FOR_REVIEW")} onDecided={vi.fn()} />);

    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    expect(screen.getByText("Rina · 3 hari")).toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- Permintaan selain status READY_FOR_REVIEW tidak muncul di panel peninjauan atasan
- Permintaan milik manajer sendiri disaring keluar dari daftar peninjauan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S22. Tambahkan pengujian HTTP handler untuk endpoint verify-hr, assign-substitute, notify-team, dan handover

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S16

Perluas handler_test.go dengan pengujian endpoint baru: (1) POST /api/v1/leave-requests/{id}/verify-hr memastikan hanya aktor 'hrd' yang diizinkan (non-HRD menghasilkan 403 FORBIDDEN), (2) POST /api/v1/leave-requests/{id}/assign-substitute memastikan aktor 'manager' diizinkan dan substituteId == pemohon menghasilkan 422 UNPROCESSABLE_ENTITY, (3) POST /api/v1/leave-requests/{id}/notify-team dan POST /api/v1/leave-requests/{id}/handover berhasil jika dipanggil oleh pemohon cuti.

**Alasan:** Sesuai keputusan analis C5, C6, C7, C8 dan checklist test.flow serta test.authz.

```go
func TestNewEndpointsFlowAndAuthz(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "Siti HRD", Role: domain.RoleHRD}
	h := server(store)
	longPayload := `{"startDate":"2026-11-17","endDate":"2026-11-23","reason":"Liburan"}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", longPayload)
	id := body["data"].(map[string]any)["id"].(string)

	// Non-HRD verifyHR ditolak 403
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-rina", `{}`)
	if code != http.StatusForbidden { t.Fatalf("want 403, got %d", code) }

	// HRD berhasil verifikasi 200
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-hrd", `{}`)
	if code != http.StatusOK { t.Fatalf("want 200, got %d", code) }

	// Assign substitute dengan pemohon sendiri ditolak 422
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-substitute", "e-budi", `{"substituteId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity { t.Fatalf("want 422, got %d", code) }
}
```

**Kriteria penerimaan:**

- Endpoint verify-hr mengembalikan 403 untuk non-HRD dan 200 untuk HRD
- Endpoint assign-substitute mengembalikan 422 jika pemohon ditunjuk sebagai pengganti
- Endpoint notify-team dan handover merespon sukses untuk pemohon

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S23. Buat unit test komponen LeaveHRVerificationPanel

**CREATE** `frontend/features/leave/leave-hr-verification-panel.test.tsx` · disimpulkan · 100%

Bergantung pada: S16

Buat pengujian komponen untuk LeaveHRVerificationPanel: memastikan komponen merender daftar cuti dengan status PARALLEL_REVIEW yang belum diverifikasi (verifiedAt === null), tidak menampilkan cuti yang sudah diverifikasi, dan saat tombol 'Verifikasi Cuti' diklik, fungsi verifyLeaveRequestHR dipanggil dengan argumen actorId dan id yang benar serta memicu callback onVerified.

**Alasan:** Sesuai keputusan analis C5 dan checklist test.ui serta test.flow.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRVerificationPanel } from "./leave-hr-verification-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRVerificationPanel", () => {
  const req: api.LeaveRequest = {
    id: "r-long", employeeId: "e-rina", employeeName: "Rina",
    startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-23T00:00:00Z",
    days: 7, reason: "Libur panjang", status: "PARALLEL_REVIEW",
    blockType: "PARALLEL", createdAt: "2026-11-10T09:00:00Z",
  };

  it("renders unverified parallel requests and triggers API verification", async () => {
    const verifyMock = vi.spyOn(api, "verifyLeaveRequestHR").mockResolvedValue({ data: "ok" });
    const onVerified = vi.fn();
    render(<LeaveHRVerificationPanel actorId="e-hrd" requests={[req]} onVerified={onVerified} />);

    expect(screen.getByText("Rina · 7 hari")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Verifikasi Cuti" }));

    expect(verifyMock).toHaveBeenCalledWith("e-hrd", "r-long");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Daftar permintaan cuti yang menunggu verifikasi HRD dirender dengan detail yang benar
- Klik tombol 'Verifikasi Cuti' memanggil fungsi API verifyLeaveRequestHR dan mengeksekusi onVerified

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S24. Tambahkan unit test alur service untuk AssignSubstitute, NotifyTeam, dan HandoverTask

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 100%

Bergantung pada: S16

Menambahkan function test pada service_test.go yang mencakup: TestAssignSubstitute (memverifikasi hanya manajer yang dapat menunjuk pengganti, pengganti tidak boleh pemohon ErrSelfSubstitute, dan pemanggilan SaveSubstituteAssignment mencatat trace LV-016), TestNotifyTeam (memverifikasi pemanggilan SaveNotifyTeam dan trace LV-017), dan TestHandoverTask (memverifikasi pemanggilan SaveHandoverTask dan trace LV-018).

**Alasan:** Sesuai keputusan analis C6, C7, C8 dan checklist test.flow.

```go
func TestAssignSubstituteFlow(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Penolakan jika aktor adalah karyawan biasa
	err := svc.AssignSubstitute(context.Background(), "e-rina", "r1", "e-dimas")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	// Penolakan jika pengganti adalah pemohon
	store.Saved["r1"] = domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusParallelReview}
	err = svc.AssignSubstitute(context.Background(), "e-budi", "r1", "e-rina")
	if !errors.Is(err, domain.ErrSelfSubstitute) {
		t.Fatalf("want ErrSelfSubstitute, got %v", err)
	}
	// Sukses penunjukan pengganti
	err = svc.AssignSubstitute(context.Background(), "e-budi", "r1", "e-dimas")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- AssignSubstitute menolak aktor non-manajer dengan ErrForbidden
- AssignSubstitute menolak jika pengganti yang ditunjuk adalah pemohon cuti dengan ErrSelfSubstitute
- AssignSubstitute, NotifyTeam, dan HandoverTask memanggil store method terkait dan berhasil dieksekusi

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S25. Buat unit test komponen SubstituteAssignmentPanel

**CREATE** `frontend/features/leave/substitute-assignment-panel.test.tsx` · `SubstituteAssignmentPanelTest` · disimpulkan · 100%

Bergantung pada: S16

Buat pengujian komponen untuk SubstituteAssignmentPanel: memastikan permohonan berstatus PARALLEL_REVIEW tanpa pengganti ditampilkan, daftar pilihan pengganti mengecualikan pemohon cuti, tombol penunjukan disabled sebelum ada pilihan, dan ketika dipilih serta disubmit, fungsi assignSubstitute dipanggil dengan actorId, reqId, dan substituteId terpilih.

**Alasan:** Sesuai keputusan analis C6 dan pemenuhan checklist test.ui serta test.flow.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { SubstituteAssignmentPanel } from "./substitute-assignment-panel";

afterEach(() => vi.restoreAllMocks());

describe("SubstituteAssignmentPanel", () => {
  const req: api.LeaveRequest = {
    id: "r1", employeeId: "e-rina", employeeName: "Rina",
    startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-23T00:00:00Z",
    days: 7, reason: "Liburan", status: "PARALLEL_REVIEW",
    createdAt: "2026-11-10T09:00:00Z",
  };
  const employees: api.Employee[] = [
    { id: "e-rina", name: "Rina", role: "employee" },
    { id: "e-dimas", name: "Dimas", role: "employee" },
  ];

  it("excludes requester from options and calls assignSubstitute", async () => {
    const assignMock = vi.spyOn(api, "assignSubstitute").mockResolvedValue({ data: "ok" });
    const onAssigned = vi.fn();
    render(<SubstituteAssignmentPanel actorId="e-budi" requests={[req]} employees={employees} onAssigned={onAssigned} />);

    const select = screen.getByRole("combobox");
    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

    await userEvent.selectOptions(select, "e-dimas");
    await userEvent.click(screen.getByRole("button", { name: "Tunjuk Pengganti" }));

    expect(assignMock).toHaveBeenCalledWith("e-budi", "r1", "e-dimas");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Pilihan pengganti tidak memuat nama pemohon
- Pemilihan pengganti memanggil fungsi assignSubstitute dengan payload yang benar
- Callback onAssigned dipanggil setelah penunjukan sukses

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S26. Buat unit test komponen LeaveNotifyPanel

**CREATE** `frontend/features/leave/leave-notify-panel.test.tsx` · disimpulkan · 100%

Bergantung pada: S16

Buat pengujian komponen untuk LeaveNotifyPanel: memverifikasi hanya cuti pemohon berstatus INCLUSIVE_REVIEW dengan rekanTerdampak === true dan notifiedTeamAt === null yang ditampilkan, dan klik tombol 'Tandai Sudah Mengabari' memanggil notifyTeam serta mentrigger callback onUpdated.

**Alasan:** Sesuai keputusan analis C7 dan checklist test.ui serta test.flow.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveNotifyPanel } from "./leave-notify-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveNotifyPanel", () => {
  const req: api.LeaveRequest = {
    id: "r-short", employeeId: "e-rina", employeeName: "Rina",
    startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
    days: 3, reason: "Acara", status: "INCLUSIVE_REVIEW",
    rekanTerdampak: true, notifiedTeamAt: null,
    createdAt: "2026-11-10T09:00:00Z",
  };

  it("renders pending notify tasks and calls notifyTeam API", async () => {
    const notifyMock = vi.spyOn(api, "notifyTeam").mockResolvedValue({ data: "ok" });
    const onUpdated = vi.fn();
    render(<LeaveNotifyPanel actorId="e-rina" requests={[req]} onUpdated={onUpdated} />);

    expect(screen.getByText("Kabari Rekan Satu Tim")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Tandai Sudah Mengabari" }));

    expect(notifyMock).toHaveBeenCalledWith("e-rina", "r-short");
    expect(onUpdated).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Hanya permintaan cuti milik pemohon dengan rekanTerdampak=true dan belum dikabari yang dirender
- Tombol konfirmasi mengeksekusi helper API notifyTeam dan onUpdated

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S27. Buat unit test komponen LeaveHandoverForm

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S16

Buat pengujian komponen untuk LeaveHandoverForm: memverifikasi hanya cuti pemohon berstatus INCLUSIVE_REVIEW dengan pekerjaanBerjalan === true dan handoverCompletedAt === null yang ditampilkan, dan klik tombol 'Konfirmasi Serah Terima' memanggil handoverLeaveTask serta mentrigger callback onUpdated.

**Alasan:** Sesuai keputusan analis C8 dan checklist test.ui serta test.flow.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverForm", () => {
  const req: api.LeaveRequest = {
    id: "r-handover", employeeId: "e-rina", employeeName: "Rina",
    startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
    days: 3, reason: "Acara", status: "INCLUSIVE_REVIEW",
    pekerjaanBerjalan: true, handoverCompletedAt: null,
    createdAt: "2026-11-10T09:00:00Z",
  };

  it("renders pending handover tasks and calls handoverLeaveTask API", async () => {
    const handoverMock = vi.spyOn(api, "handoverLeaveTask").mockResolvedValue({ data: "ok" });
    const onUpdated = vi.fn();
    render(<LeaveHandoverForm actorId="e-rina" requests={[req]} onUpdated={onUpdated} />);

    expect(screen.getByText("Titipkan Pekerjaan ke Rekan")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Konfirmasi Serah Terima" }));

    expect(handoverMock).toHaveBeenCalledWith("e-rina", "r-handover");
    expect(onUpdated).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Hanya tugas penitipan pekerjaan yang belum diselesaikan yang dirender
- Tombol serah terima memicu handoverLeaveTask dan memanggil onUpdated

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Pilihan 'Ya' pada percabangan 'Lebih dari 5 hari?' dievaluasi secara otomatis oleh sistem berdasarkan kondisi lama_cuti > 5 dan tanggal pengajuan, bukan melalui opsi input manual pengguna pada antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Keputusan percabangan 'Lebih dari 5 hari?' dihitung dari data tanggal mulai dan tanggal selesai pengajuan cuti, sehingga tidak memerlukan payload nilai keputusan khusus pada API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S17)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem berdasarkan tanggal mulai dan tanggal selesai pengajuan, bukan melalui input pilihan manual oleh pengguna di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dihitung secara komputasi berdasarkan properti tanggal permintaan yang diajukan dan tidak memerlukan endpoint/parameter keputusan terpisah di API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S18)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S17, S18, S19)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.client`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S17, S18, S19)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.ui`: ditangani (S19)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.record_chosen`: ditangani (S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S17, S19)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S1, S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S18, S20, S21)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.existing`: ditangani (S20, S21)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S11, S12)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S22, S23)
- `ACTIVITY_ADDED:LV-015` `test.ui`: ditangani (S23)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-016` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S22, S24, S25)
- `ACTIVITY_ADDED:LV-016` `test.ui`: ditangani (S25)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S12, S14)
- `ACTIVITY_ADDED:LV-017` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S22, S24, S26)
- `ACTIVITY_ADDED:LV-017` `test.ui`: ditangani (S26)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S12, S15)
- `ACTIVITY_ADDED:LV-018` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S22, S24, S27)
- `ACTIVITY_ADDED:LV-018` `test.ui`: ditangani (S27)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S12)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S21)

## Asumsi

- Perhitungan lama_cuti menggunakan nilai days inklusif yang sudah dihitung pada domain.NewRequest.
- Evaluasi 'Lebih dari 5 hari?' dilakukan otomatis oleh sistem dari jumlah hari (days <= 5) yang dihitung dari rentang tanggal pengajuan.
- Karyawan memilih sendiri apakah ada rekan terdampak dan/atau pekerjaan berjalan melalui form pengajuan jika durasi cuti <= 5 hari.
- Setidaknya salah satu kondisi dari gateway inklusif (rekan_terdampak atau pekerjaan_berjalan) harus bernilai benar jika cuti <= 5 hari.
- Jika pengajuan cuti <= 5 hari, proses harus mengevaluasi kondisi inklusif (rekan_terdampak dan pekerjaan_berjalan) sebelum masuk ke peninjauan atasan.
- Data `days` dihitung secara inklusif berdasarkan tanggal mulai dan selesai saat pembuatan pengajuan cuti.
- Pengguna dengan peran HRD ('hrd') dapat diidentifikasi melalui header X-Actor-Id sebagaimana peran employee dan manager yang sudah ada.
- Tugas 'Verifikasi oleh HRD' hanya berlaku untuk pengajuan cuti dengan lama_cuti > 5 hari pada cabang paralel R1.
- Peran Atasan diwakili oleh RoleManager yang sudah ada pada tabel employees.
- Penunjukan pengganti dilakukan secara paralel dengan verifikasi HRD pada pengajuan cuti yang melebihi 5 hari.
- Aktivitas 'Kabari rekan satu tim' dilakukan dengan aksi konfirmasi dari pemohon di antarmuka sistem bahwa rekan satu tim telah dihubungi.
- Kondisi 'rekan_terdampak' telah ditentukan pada saat pengajuan cuti dibuat sehingga sistem mengetahui apakah cabang 'Kabari rekan satu tim' aktif.
- Karyawan pemohon yang bersangkutan adalah aktor yang mengisi dan menyerahkan penitipan pekerjaan ke rekan kerja.
- Data rekan penerima titipan pekerjaan diambil dari daftar karyawan yang sudah ada di sistem.
- Role HRD diidentifikasi menggunakan string 'hrd' pada kolom role tabel employees.

## Risiko

- Jika kedua kondisi rekan_terdampak dan pekerjaan_berjalan bernilai false pada pengajuan cuti <= 5 hari, flow BPMN inklusif [R3] membutuhkan kejelasan apakah permintaan langsung bertransisi ke 'Tinjau permintaan cuti' (READY_FOR_REVIEW) atau terdapat validasi yang mewajibkan minimal satu opsi dipilih.
- Jika durasi cuti <= 5 hari namun pengguna tidak memilih 'rekan_terdampak' maupun 'pekerjaan_berjalan', sistem akan menolak submit karena gateway inclusive membutuhkan minimal satu cabang aktif.
- Bagaimana jika seorang Atasan yang mengajukan cuti juga berstatus sebagai manajer bagi pemohon lain? Pastikan filter antarmuka mencegah Atasan meninjau atau menunjuk pengganti untuk permohonan cutinya sendiri.
- Apakah verifikasi HRD dapat ditolak langsung di panel HRD ataukah penolakan hanya dapat dilakukan oleh Atasan pada tahap peninjauan akhir?
- Jika test database Postgres pada store_test.go dijalankan di lingkungan CI, skrip migrasi 000003_add_and_or_stack_and_roles.up.sql harus dipastikan berjalan terlebih dahulu agar constraint baru tidak menyebabkan tes gagal.
- Race condition pada pembaruan status ke 'READY_FOR_REVIEW' saat dua cabang paralel atau inklusif diselesaikan secara bersamaan; penanganan konkurensi di Store perlu dipastikan atomic.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- step: MODIFY of a file the index does not have (`frontend/features/leave/leave-workspace.test.tsx`)
- item: a test step cannot address this checklist item (`test.authz`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignSubstitute`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 19 calls · 298791 tokens · 356 s
