# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 10:25 UTC

## Ringkasan

Rencana ini menambahkan alur AND-OR stack untuk pengajuan cuti berdasarkan durasi cuti: cuti > 5 hari masuk ke blok paralel yang memerlukan verifikasi HRD dan penunjukan pengganti oleh atasan, sedangkan cuti <= 5 hari masuk ke blok inklusif yang melibatkan pemberitahuan tim dan/atau pelimpahan tugas sebelum diteruskan ke peninjauan atasan.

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

- **Perlu dikonfirmasi**: Apa yang terjadi jika pengajuan cuti <= 5 hari tetapi kedua kondisi (rekan_terdampak dan pekerjaan_berjalan) bernilai false? Apakah sistem menolak permohonan atau langsung melompati kedua tugas menuju 'Tinjau permintaan cuti'?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD dapat menolak pengajuan cuti secara langsung atau hanya berupa konfirmasi/persetujuan kelayakan sebelum diteruskan ke peninjauan atasan?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas harus diselesaikan sebelum atasan dapat menyetujui permintaan cuti (gate R2 sinkronisasi sebelum LV-002), atau apakah form penunjukan pengganti digabung langsung pada layar ulasan cuti?
- **Perlu dikonfirmasi**: Bagaimana kriteria atau mekanisme penentuan variabel kondisi 'rekan_terdampak' (apakah dipilih melalui checkbox pada form pengajuan atau ditentukan otomatis oleh sistem)?
- **Perlu dikonfirmasi**: Apakah aksi 'Kabari rekan satu tim' memicu pengiriman notifikasi/email otomatis kepada anggota tim atau hanya berupa pencatatan konfirmasi tugas selesai?
- **Perlu dikonfirmasi**: Apakah ada batasan khusus mengenai rekan yang dapat dipilih untuk dititipkan pekerjaan (misal: apakah harus satu divisi/departemen yang sama)?
- **Perlu dikonfirmasi**: Apakah rekan kerja yang dititipi pekerjaan perlu memberikan konfirmasi persetujuan penerimaan tugas di sistem, atau cukup pencatatan satu arah oleh pemohon?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S1, S5 | - | S18 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S1, S5, S6 | - | S19 |
| Kabari rekan satu tim · `ADD_DECISION` | S2, S3 | S1, S5, S6, S7 | S8, S9, S10 | S18, S19 |
| Verifikasi oleh HRD · `STACK_FORMED` | S2, S3 | S1, S4, S5, S6, S7 | S8, S9, S10, S11 | S18, S19, S20, S21, S22, S23, S24, S25, S26 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S2, S3 | S4, S5, S6, S7 | S8, S12, S13, S17 | S19, S20, S21, S23 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S2, S3 | S4, S5, S6, S7 | S8, S11, S12, S14, S17 | S19, S20, S21, S24 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S2, S3 | S4, S5, S6, S7 | S8, S10, S12, S15, S17 | S19, S20, S21, S22, S25 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S2, S3 | S4, S5, S6, S7 | S8, S10, S11, S12, S16, S17 | S19, S20, S21, S22, S26 |
| HRD · `LANE_ADDED` | S2, S3 | - | S8, S10 | S24 |

## Langkah per lapisan

### Database

#### S2. Buat migrasi skema untuk peran HRD, kolom AND-OR stack, dan tugas-tugas baru

**CREATE** `backend/migrations/000003_add_and_or_stack_and_tasks.up.sql` · disimpulkan · 98%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Membuat file migrasi SQL baru 000003_add_and_or_stack_and_tasks.up.sql. Memperbarui check constraint tabel employees agar mengizinkan role 'hrd'. Memperbarui check constraint status pada leave_requests untuk mengizinkan status alur proses baru ('SUBMITTED', 'PENDING_AND_SYNC', 'PENDING_OR_SYNC', 'PENDING_REVIEW', 'APPROVED', 'REJECTED'). Menambahkan kolom konfigurasi cabang dan pelacakan alur: block_type ('PARALLEL', 'INCLUSIVE'), rekan_terdampak (boolean), pekerjaan_berjalan (boolean), hr_verified_at (timestamptz), hr_verifier_id (text references employees), substitute_id (text references employees), notified_team_at (timestamptz), delegatee_id (text references employees), handover_notes (text), dan delegated_at (timestamptz). Menambahkan akun seed HRD pada tabel employees.

**Alasan:** Sesuai dengan penambahan lane HRD (C9) dan langkah-langkah tugas baru (C3, C4, C5, C6, C7, C8), skema database perlu menyimpan data pelacakan cabang AND-OR, data penugasan tugas baru, dan relasi peran hrd.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_AND_SYNC', 'PENDING_OR_SYNC', 'PENDING_REVIEW', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN block_type TEXT CHECK (block_type IN ('PARALLEL', 'INCLUSIVE')),
    ADD COLUMN rekan_terdampak BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN pekerjaan_berjalan BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD COLUMN hr_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN notified_team_at TIMESTAMPTZ,
    ADD COLUMN delegatee_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT DEFAULT '',
    ADD COLUMN delegated_at TIMESTAMPTZ;

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti', 'hrd');
```

**Kriteria penerimaan:**

- Migrasi 000003 berhasil dieksekusi tanpa error pada PostgreSQL.
- Role 'hrd' valid untuk disimpan pada tabel employees.
- Kolom-kolom baru (block_type, rekan_terdampak, pekerjaan_berjalan, hr_verifier_id, substitute_id, delegatee_id, dll.) berhasil terpasang di leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S3. Buat migrasi rollback untuk skema AND-OR stack dan tugas baru

**CREATE** `backend/migrations/000003_add_and_or_stack_and_tasks.down.sql` · disimpulkan · 98%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Membuat file migrasi SQL rollback 000003_add_and_or_stack_and_tasks.down.sql yang membatalkan seluruh perubahan struktur kolom pada leave_requests, mengembalikan check constraint status dan roles, serta menghapus data seed karyawan ber-role HRD.

**Alasan:** Menyediakan skrip rollback yang konsisten dengan pola migrasi PostgreSQL yang ada di backend/migrations.

```sql
DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS block_type,
    DROP COLUMN IF EXISTS rekan_terdampak,
    DROP COLUMN IF EXISTS pekerjaan_berjalan,
    DROP COLUMN IF EXISTS hr_verified_at,
    DROP COLUMN IF EXISTS hr_verifier_id,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS notified_team_at,
    DROP COLUMN IF EXISTS delegatee_id,
    DROP COLUMN IF EXISTS handover_notes,
    DROP COLUMN IF EXISTS delegated_at;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check
    CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi rollback 000003 berhasil dieksekusi dan mengembalikan skema database seperti semula.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S1. Perbarui Store.Create untuk menyimpan block_type, flag cabang inklusif, dan status awal

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Memperbarui fungsi Create pada backend/internal/leave/adapter/postgres/store.go untuk menyertakan block_type, rekan_terdampak, pekerjaan_berjalan, serta status awal alur (PENDING_AND_SYNC jika lama cuti > 5 hari, PENDING_OR_SYNC jika <= 5 hari dan memiliki cabang aktif, atau PENDING_REVIEW jika tidak ada cabang aktif). Query INSERT disesuaikan untuk memasukkan kolom-kolom ini dan mencatat leave_events pertama.

**Alasan:** Sesuai keputusan C1, C2, C3, dan C4, saat pengajuan cuti dibuat, sistem harus menentukan apakah masuk ke blok paralel AND (lama_cuti > 5) atau blok inklusif OR (lama_cuti <= 5) beserta rute pilihan rekan_terdampak dan pekerjaan_berjalan.

```go
// In Create (LV-001):
if req.Days > 5 {
	req.BlockType = "PARALLEL"
	req.Status = "PENDING_AND_SYNC"
} else {
	req.BlockType = "INCLUSIVE"
	if req.RekanTerdampak || req.PekerjaanBerjalan {
		req.Status = "PENDING_OR_SYNC"
	} else {
		req.Status = "PENDING_REVIEW"
	}
}

err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
	if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (
	employee_id, start_date, end_date, days, reason, status, created_at,
	block_type, rekan_terdampak, pekerjaan_berjalan
) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
RETURNING id::text`,
		req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
		req.BlockType, req.RekanTerdampak, req.PekerjaanBerjalan,
	).Scan(&created.ID); err != nil {
		return err
	}
	return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
})
```

**Kriteria penerimaan:**

- Fungsi Create menyimpan kolom block_type, rekan_terdampak, dan pekerjaan_berjalan ke tabel leave_requests.
- Status awal yang tersimpan adalah PENDING_AND_SYNC untuk durasi > 5 hari atau PENDING_OR_SYNC untuk durasi <= 5 hari jika cabang aktif.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Tambahkan method persistence untuk verifikasi HRD, tunjuk pengganti, kabari rekan, dan titipkan pekerjaan beserta sinkronisasi status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 94%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menambahkan method VerifyHR (LV-015), AssignSubstitute (LV-016), NotifyTeam (LV-017), dan DelegateTask (LV-018) pada Store. Setiap method menjalankan transaksi database: melakukan update data langkah terkait, memeriksa apakah semua prasyarat cabang pada blok (AND/OR stack) telah terpenuhi, dan bila seluruh cabang yang diperlukan telah selesai, memperbarui status permintaan cuti menjadi 'PENDING_REVIEW' agar dapat ditinjau oleh atasan (LV-002). Setiap method juga mencatat riwayat ke tabel leave_events.

**Alasan:** Masing-masing tugas baru dilakukan secara independen/paralel dan harus dicatat ke database beserta audit event. Status permintaan hanya boleh beranjak ke peninjauan setelah sinkronisasi blok selesai (C4).

```go
func (s Store) VerifyHR(ctx context.Context, id string, hrID string, verifiedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hr_verified_at = $2, hr_verifier_id = $3,
    status = CASE WHEN substitute_id IS NOT NULL THEN 'PENDING_REVIEW' ELSE status END
WHERE id::text = $1 AND status = 'PENDING_AND_SYNC' AND hr_verified_at IS NULL`,
			id, verifiedAt, hrID)
		if err != nil { return fmt.Errorf("verify hr: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, hrID, trace, "HR_VERIFIED", nil)
	})
}

func (s Store) AssignSubstitute(ctx context.Context, id string, managerID string, subID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_id = $2,
    status = CASE WHEN hr_verified_at IS NOT NULL THEN 'PENDING_REVIEW' ELSE status END
WHERE id::text = $1 AND status = 'PENDING_AND_SYNC' AND substitute_id IS NULL AND employee_id <> $2`,
			id, subID)
		if err != nil { return fmt.Errorf("assign substitute: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, managerID, trace, "SUBSTITUTE_ASSIGNED", nil)
	})
}
```

**Kriteria penerimaan:**

- VerifyHR berhasil mengupdate hr_verified_at dan hr_verifier_id serta mencatat event.
- AssignSubstitute menolak jika substitute_id sama dengan employee_id pemohon cuti.
- Status berubah menjadi PENDING_REVIEW setelah cabang-cabang paralel (HR dan Pengganti) selesai.
- NotifyTeam dan DelegateTask memperbarui status ke PENDING_REVIEW saat seluruh cabang inklusif yang dipilih telah lengkap.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui model domain, konstanta alur, guard percabangan AND-OR stack, dan method Decide

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2, S3, S4

Perbarui domain leave_request.go:
1. Tambahkan konstanta Role: RoleHRD = 'hrd'.
2. Tambahkan konstanta Status: StatusPendingAndSync = 'PENDING_AND_SYNC', StatusPendingOrSync = 'PENDING_OR_SYNC', StatusPendingReview = 'PENDING_REVIEW'.
3. Tambahkan tipe dan konstanta BlockType: BlockTypeParallel = 'PARALLEL', BlockTypeInclusive = 'INCLUSIVE'.
4. Tambahkan konstanta trace: TraceVerifyHR = 'LV-015', TraceAssignSubstitute = 'LV-016', TraceNotifyTeam = 'LV-017', TraceDelegateTask = 'LV-018'.
5. Tambahkan error sentinel domain: ErrNoInclusiveBranchChosen = errors.New('at least one inclusive branch must be selected'), ErrSelfAssign = errors.New('cannot assign requester as substitute or delegatee'), ErrNotPendingSync = errors.New('request is not awaiting sync completion'), ErrAlreadyCompleted = errors.New('task has already been completed').
6. Tambahkan field pada struct LeaveRequest: BlockType string, RekanTerdampak bool, PekerjaanBerjalan bool, HRVerifiedAt *time.Time, HRVerifierID string, SubstituteID string, NotifiedTeamAt *time.Time, DelegateeID string, HandoverNotes string, DelegatedAt *time.Time.
7. Ubah NewRequest untuk menerima parameter rekanTerdampak dan pekerjaanBerjalan boolean. Terapkan guard: jika days > 5, atur BlockType = BlockTypeParallel dan Status = StatusPendingAndSync; jika days <= 5, atur BlockType = BlockTypeInclusive, dan validasi bahwa minimal satu cabang harus dipilih (!rekanTerdampak && !pekerjaanBerjalan mengembalikan ErrNoInclusiveBranchChosen), serta atur Status = StatusPendingOrSync.
8. Perbarui fungsi Decide (LV-002) agar hanya menerima permintaan jika req.Status == StatusPendingReview (sehingga menolak permintaan jika blok paralel atau inklusif belum selesai disinkronisasi).

**Alasan:** Sesuai alur BPMN, pengajuan cuti > 5 hari masuk ke blok paralel (R1) sedangkan <= 5 hari masuk ke blok inklusif (R3) yang wajib memilih minimal satu cabang. Langkah peninjauan (Tinjau permintaan cuti) hanya dapat diproses setelah blok R2 atau R4 selesai yang ditandai dengan status PENDING_REVIEW.

```go
const (
	RoleHRD Role = "hrd"
	StatusPendingAndSync Status = "PENDING_AND_SYNC"
	StatusPendingOrSync  Status = "PENDING_OR_SYNC"
	StatusPendingReview  Status = "PENDING_REVIEW"
	BlockTypeParallel    = "PARALLEL"
	BlockTypeInclusive   = "INCLUSIVE"
	TraceVerifyHR         = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceDelegateTask     = "LV-018"
)

var (
	ErrNoInclusiveBranchChosen = errors.New("at least one inclusive branch must be selected")
	ErrSelfAssign              = errors.New("cannot assign requester as substitute or delegatee")
	ErrNotPendingSync          = errors.New("request is not awaiting sync completion")
	ErrAlreadyCompleted        = errors.New("task has already been completed")
)

func NewRequest(employee Employee, start, end time.Time, reason string, now time.Time, rekanTerdampak, pekerjaanBerjalan bool) (LeaveRequest, error) {
	// ... validasi role, tanggal, max days, reason ...
	days := int(end.Sub(start).Hours()/24) + 1
	var blockType string
	var status Status
	if days > 5 {
		blockType = BlockTypeParallel
		status = StatusPendingAndSync
	} else {
		blockType = BlockTypeInclusive
		if !rekanTerdampak && !pekerjaanBerjalan {
			return LeaveRequest{}, ErrNoInclusiveBranchChosen
		}
		status = StatusPendingOrSync
	}
	return LeaveRequest{
		EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end, Days: days, Reason: reason,
		Status: status, BlockType: blockType, RekanTerdampak: rekanTerdampak, PekerjaanBerjalan: pekerjaanBerjalan, CreatedAt: now,
	}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan status PENDING_AND_SYNC dan block_type PARALLEL untuk durasi > 5 hari.
- NewRequest mengembalikan ErrNoInclusiveBranchChosen jika durasi <= 5 hari tetapi kedua flag bernilai false.
- NewRequest menghasilkan status PENDING_OR_SYNC dan block_type INCLUSIVE untuk durasi <= 5 hari dengan minimal satu flag bernilai true.
- Decide mengembalikan ErrNotPending jika status permintaan bukan PENDING_REVIEW.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S6. Perbarui interface Store dan implementasikan use case percabangan dan tugas AND-OR stack

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2, S3, S4

Perbarui application/service.go:
1. Tambahkan field RekanTerdampak dan PekerjaanBerjalan pada struct SubmitInput.
2. Tambahkan struct AssignSubstituteInput { SubstituteID string } dan DelegateTaskInput { DelegateeID string; HandoverNotes string }.
3. Perbarui antarmuka Store dengan menambahkan method: VerifyHR(ctx, id, hrID, verifiedAt, trace), AssignSubstitute(ctx, id, managerID, subID, trace), NotifyTeam(ctx, id, employeeID, notifiedAt, trace), DelegateTask(ctx, id, employeeID, delegateeID, notes, delegatedAt, trace).
4. Sesuaikan method Submit() agar meneruskan in.RekanTerdampak dan in.PekerjaanBerjalan ke domain.NewRequest.
5. Implementasikan method VerifyHR(ctx context.Context, actorID, id string) error: validasi peran aktor harus RoleHRD (menolak dengan domain.ErrForbidden jika bukan), panggil Store.VerifyHR dengan trace domain.TraceVerifyHR.
6. Implementasikan method AssignSubstitute(ctx context.Context, actorID, id string, in AssignSubstituteInput) error: validasi peran aktor harus RoleManager, ambil permohonan dengan Store.Request(ctx, id), pastikan permohonan berstatus StatusPendingAndSync, pastikan in.SubstituteID != permohonan.EmployeeID (jika sama kembalikan domain.ErrSelfAssign), lalu panggil Store.AssignSubstitute dengan trace domain.TraceAssignSubstitute.
7. Implementasikan method NotifyTeam(ctx context.Context, actorID, id string) error: ambil permohonan, pastikan actorID == permohonan.EmployeeID (menolak dengan domain.ErrForbidden jika bukan), pastikan status permohonan StatusPendingOrSync dan permohonan.RekanTerdampak bernilai true, lalu panggil Store.NotifyTeam dengan trace domain.TraceNotifyTeam.
8. Implementasikan method DelegateTask(ctx context.Context, actorID, id string, in DelegateTaskInput) error: ambil permohonan, pastikan actorID == permohonan.EmployeeID, pastikan status permohonan StatusPendingOrSync dan permohonan.PekerjaanBerjalan bernilai true, pastikan in.DelegateeID != permohonan.EmployeeID (jika sama kembalikan domain.ErrSelfAssign), lalu panggil Store.DelegateTask dengan trace domain.TraceDelegateTask.
9. Periksa pada Review() bahwa permintaan berstatus domain.StatusPendingReview sebelum domain.Decide dipanggil.

**Alasan:** Setiap user task pada alur baru membutuhkan use case tersendiri dengan validasi peran aktor, kepemilikan tiket, aturan penugasan pengganti bukan pemohon, dan verifikasi status sebelum persetujuan akhir.

```go
type SubmitInput struct {
	StartDate        string `json:"startDate"`
	EndDate          string `json:"endDate"`
	Reason           string `json:"reason"`
	RekanTerdampak   bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

type AssignSubstituteInput struct {
	SubstituteID string `json:"substituteID"`
}

type DelegateTaskInput struct {
	DelegateeID   string `json:"delegateeId"`
	HandoverNotes string `json:"handoverNotes"`
}

func (s Service) VerifyHR(ctx context.Context, actorID, id string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHRD { return domain.ErrForbidden }
	return s.Store.VerifyHR(ctx, id, actor.ID, s.Now(), domain.TraceVerifyHR)
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, id string, in AssignSubstituteInput) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleManager { return domain.ErrForbidden }
	req, err := s.Store.Request(ctx, id)
	if err != nil { return err }
	if req.EmployeeID == in.SubstituteID { return domain.ErrSelfAssign }
	return s.Store.AssignSubstitute(ctx, id, actor.ID, in.SubstituteID, domain.TraceAssignSubstitute)
}
```

**Kriteria penerimaan:**

- VerifyHR menolak aktor yang bukan berkedudukan sebagai HRD dengan ErrForbidden.
- AssignSubstitute menolak jika pengganti yang ditunjuk adalah pemohon sendiri dengan ErrSelfAssign.
- NotifyTeam dan DelegateTask menolak aktor yang bukan merupakan pemilik permohonan cuti dengan ErrForbidden.
- DelegateTask menolak jika rekan penerima pekerjaan adalah pemohon cuti sendiri dengan ErrSelfAssign.
- Review menolak meninjau jika status permohonan belum berada di PENDING_REVIEW.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Daftarkan route endpoint REST dan pemetaan error untuk tugas cabang AND-OR stack

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S5, S6

Perbarui adapter http/handler.go:
1. Daftarkan rute baru pada Register(mux):
   - 'POST /api/v1/leave-requests/{id}/verify-hr' diarahkan ke handler h.verifyHR (C5: endpoint verifikasi HRD pada blok paralel)
   - 'POST /api/v1/leave-requests/{id}/substitute' diarahkan ke handler h.assignSubstitute (C6: endpoint penunjukan pengganti tugas pada blok paralel)
   - 'POST /api/v1/leave-requests/{id}/notify-team' diarahkan ke handler h.notifyTeam (C7: endpoint kabari rekan satu tim pada blok inklusif)
   - 'POST /api/v1/leave-requests/{id}/delegate-task' diarahkan ke handler h.delegateTask (C8: endpoint penitipan pekerjaan pada blok inklusif)
2. Implementasikan method verifyHR, assignSubstitute, notifyTeam, dan delegateTask dengan validasi body JSON bila diperlukan serta pemanggilan method Service terkait.
3. Perbarui pemetaan error pada fungsi fail() agar memetakan:
   - domain.ErrNoInclusiveBranchChosen -> HTTP 422 Unprocessable Entity (code: 'NO_BRANCH_CHOSEN')
   - domain.ErrSelfAssign -> HTTP 422 Unprocessable Entity (code: 'SELF_ASSIGN_FORBIDDEN')
   - domain.ErrNotPendingSync -> HTTP 409 Conflict (code: 'NOT_PENDING_SYNC')
   - domain.ErrAlreadyCompleted -> HTTP 409 Conflict (code: 'ALREADY_COMPLETED')

**Alasan:** Sesuai kontrak API dan arsitektur AND-OR stack, setiap cabang paralel (HRD dan Atasan) serta inklusif (Kabari rekan dan Titip pekerjaan) memiliki endpoint HTTP independen yang mencatat penyelesaian langkah dan memetakan kesalahan bisnis secara konsisten.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hr", h.verifyHR)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate-task", h.delegateTask)

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	if err := h.Service.VerifyHR(r.Context(), actor(r), r.PathValue("id")); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in application.AssignSubstituteInput
	if !decode(w, r, &in) { return }
	if err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/verify-hr mengembalikan 200 OK dengan {'ok': true} bila berhasil dieksekusi oleh HRD.
- POST /api/v1/leave-requests/{id}/substitute mengembalikan 200 OK saat Atasan berhasil menunjuk rekan pengganti.
- POST /api/v1/leave-requests/{id}/notify-team mengembalikan 200 OK saat pemohon mengonfirmasi pemberitahuan rekan tim.
- POST /api/v1/leave-requests/{id}/delegate-task mengembalikan 200 OK saat pemohon berhasil menitipkan tugas.
- fail() menghasilkan status HTTP 422 dengan kode error NO_BRANCH_CHOSEN jika pengajuan cuti <= 5 hari tidak memilih minimal satu cabang.
- fail() menghasilkan status HTTP 422 dengan kode SELF_ASSIGN_FORBIDDEN jika penunjukan pengganti atau delegasi tugas mengarah ke diri sendiri.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui definisi tipe klien frontend dan tambahkan fungsi panggilan endpoint API

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S5, S6

Perbarui file frontend/lib/api.ts:
1. Tambahkan peran 'hrd' pada tipe union Role: export type Role = 'employee' | 'manager' | 'hrd'.
2. Perbarui LeaveStatus union type dengan status baru: 'SUBMITTED' | 'PENDING_AND_SYNC' | 'PENDING_OR_SYNC' | 'PENDING_REVIEW' | 'APPROVED' | 'REJECTED'.
3. Perbarui LeaveRequestInput untuk memuat properti rekanTerdampak?: boolean dan pekerjaanBerjalan?: boolean.
4. Perbarui interface LeaveRequest dengan atribut: blockType?: 'PARALLEL' | 'INCLUSIVE', rekanTerdampak?: boolean, pekerjaanBerjalan?: boolean, hrVerifiedAt?: string | null, hrVerifierId?: string | null, substituteId?: string | null, notifiedTeamAt?: string | null, delegateeId?: string | null, handoverNotes?: string, delegatedAt?: string | null.
5. Tambahkan fungsi client API:
   - verifyLeaveRequestHR(actorId: string, id: string): Promise<{ ok: boolean }>
   - assignSubstitute(actorId: string, id: string, substituteId: string): Promise<{ ok: boolean }>
   - notifyTeamLeaveRequest(actorId: string, id: string): Promise<{ ok: boolean }>
   - delegateTask(actorId: string, id: string, input: { delegateeId: string; handoverNotes: string }): Promise<{ ok: boolean }>.

**Alasan:** Frontend memerlukan type safety untuk peran baru 'hrd', payload opsi cabang pada form pengajuan cuti, serta fungsi client untuk berinteraksi dengan keempat endpoint tugas baru pada AND-OR stack.

```ts
export type Role = 'employee' | 'manager' | 'hrd';
export type LeaveStatus = 'SUBMITTED' | 'PENDING_AND_SYNC' | 'PENDING_OR_SYNC' | 'PENDING_REVIEW' | 'APPROVED' | 'REJECTED';

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  rekanTerdampak?: boolean;
  pekerjaanBerjalan?: boolean;
}

export function verifyLeaveRequestHR(actorId: string, id: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/verify-hr`, actorId, { method: 'POST', body: '{}' });
}

export function assignSubstitute(actorId: string, id: string, substituteId: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/substitute`, actorId, {
    method: 'POST',
    body: JSON.stringify({ substituteId }),
  });
}

export function notifyTeamLeaveRequest(actorId: string, id: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/notify-team`, actorId, { method: 'POST', body: '{}' });
}

export function delegateTask(actorId: string, id: string, input: { delegateeId: string; handoverNotes: string }): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/delegate-task`, actorId, {
    method: 'POST',
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role mengizinkan nilai 'hrd'.
- Tipe LeaveRequestInput mendukung boolean opsional rekanTerdampak dan pekerjaanBerjalan.
- Fungsi verifyLeaveRequestHR mengirimkan POST ke /api/v1/leave-requests/{id}/verify-hr.
- Fungsi assignSubstitute mengirimkan payload { substituteId } ke /api/v1/leave-requests/{id}/substitute.
- Fungsi notifyTeamLeaveRequest mengirimkan POST ke /api/v1/leave-requests/{id}/notify-team.
- Fungsi delegateTask mengirimkan payload { delegateeId, handoverNotes } ke /api/v1/leave-requests/{id}/delegate-task.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S9. Tambahkan opsi cabang inklusif pada LeaveRequestForm

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S7, S8

Menambahkan checkbox untuk memilih cabang inklusif 'rekanTerdampak' ('Rekan satu tim terdampak oleh cuti') dan 'pekerjaanBerjalan' ('Ada pekerjaan berjalan yang perlu dititipkan'). Checkbox ditampilkan pada form pengajuan cuti dan nilainya dikirimkan ke pemanggilan submitLeaveRequest saat cuti berdurasi 5 hari atau kurang.

**Alasan:** Sesuai keputusan arsitektur C3 dan C4 (ui.outcome dan ui.choice), ketika pengajuan cuti bernilai <= 5 hari, pemohon dapat menentukan cabang inklusif mana yang aktif (rekan terdampak, pekerjaan berjalan, atau keduanya) sebelum proses diteruskan ke peninjauan.

```tsx
const [rekanTerdampak, setRekanTerdampak] = useState(false);
const [pekerjaanBerjalan, setPekerjaanBerjalan] = useState(false);

// Pada submit handler:
const created = await submitLeaveRequest(actorId, {
  startDate,
  endDate,
  reason,
  rekanTerdampak,
  pekerjaanBerjalan,
});

// Dalam JSX form:
<div className="leave-form__inclusive-options">
  <label className="leave-checkbox">
    <input
      type="checkbox"
      checked={rekanTerdampak}
      onChange={(e) => setRekanTerdampak(e.target.checked)}
    />
    Ada rekan satu tim yang terdampak
  </label>
  <label className="leave-checkbox">
    <input
      type="checkbox"
      checked={pekerjaanBerjalan}
      onChange={(e) => setPekerjaanBerjalan(e.target.checked)}
    />
    Ada pekerjaan berjalan yang perlu diserahterimakan
  </label>
</div>
```

**Kriteria penerimaan:**

- Form pengajuan menampilkan dua checkbox untuk rekanTerdampak dan pekerjaanBerjalan
- Mengirimkan nilai boolean kedua flag ke API submitLeaveRequest
- State checkbox di-reset kembali ke false setelah pengajuan sukses

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S10. Perbarui LeaveWorkspace untuk navigasi peran HRD dan orkestrasi kartu tugas alur

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S7, S8

Memperbarui LeaveWorkspace: (1) Menyesuaikan pemilihan aktor dan pengecekan role untuk mengenali role 'hrd'; (2) Menampilkan LeaveHRVerificationPanel ketika aktor adalah HRD; (3) Menampilkan LeaveReviewPanel ketika aktor adalah manager (dengan meneruskan daftar employees); (4) Untuk karyawan, menampilkan kartu tugas LeaveNotifyTeamCard dan/atau DelegateTaskForm untuk permohonan berstatus 'PENDING_OR_SYNC' yang membutuhkan tindakan.

**Alasan:** Sesuai penambahan Lane HRD (C9) dan percabangan tugas karyawan (C7, C8), workspace harus menyajikan tampilan yang tepat berdasarkan role pengguna yang sedang aktif.

```tsx
const isHR = actor?.role === "hrd";
const isManager = actor?.role === "manager";

return (
  <main className="leave-page">
    {/* header & actor select */}
    {isHR && (
      <LeaveHRVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />
    )}
    {isManager && (
      <LeaveReviewPanel actorId={actorId} requests={requests} employees={employees} onDecided={reload} />
    )}
    {!isHR && !isManager && (
      <div className="leave-grid">
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
        <div className="leave-stack">
          {requests
            .filter((r) => r.employeeId === actorId && r.status === "PENDING_OR_SYNC")
            .map((req) => (
              <Fragment key={req.id}>
                {req.rekanTerdampak && !req.notifiedTeamAt && (
                  <LeaveNotifyTeamCard actorId={actorId} request={req} onNotified={reload} />
                )}
                {req.pekerjaanBerjalan && !req.delegatedAt && (
                  <DelegateTaskForm actorId={actorId} request={req} employees={employees} onDelegated={reload} />
                )}
              </Fragment>
            ))}
          <LeaveList title="Permintaan saya" requests={requests.filter((r) => r.employeeId === actorId)} />
        </div>
      </div>
    )}
  </main>
);
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD melihat LeaveHRVerificationPanel
- Aktor dengan peran manager melihat LeaveReviewPanel dengan daftar karyawan lengkap untuk penunjukan pengganti
- Karyawan melihat kartu tugas konfirmasi kabar tim dan penyerahan tugas jika cabangnya aktif pada permohonan berstatus PENDING_OR_SYNC

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S11. Tampilkan indikator progress cabang AND-OR stack dan detail delegasi pada LeaveList

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S7, S8

Memperbarui tabel LeaveList untuk menampilkan visualisasi progress cabang paralel dan inklusif (ui.progress). Untuk cuti > 5 hari dalam blok paralel, tampilkan badge status masing-masing cabang: Verifikasi HRD (Selesai/Menunggu) dan Pengganti Tugas (Nama Pengganti/Menunggu). Untuk blok inklusif, tampilkan status koordinasi tim dan serah terima tugas beserta catatan handover.

**Alasan:** Memenuhi kriteria ui.progress (STACK_FORMED:AND-OR:GW-LV-LAMA) dan ui.status_label agar karyawan dan manajer dapat melihat cabang mana yang telah selesai dan mana yang masih tertunda sebelum peninjauan atasan.

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Status</th>
    <th scope="col">Progress Cabang</th>
    <th scope="col">Catatan</th>
  </tr>
</thead>
<tbody>
  {requests.map((r) => (
    <tr key={r.id}>
      {showEmployee && <td>{r.employeeName}</td>}
      <td>{formatRange(r.startDate, r.endDate)}</td>
      <td>{r.days}</td>
      <td>
        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
          {STATUS_LABEL[r.status] ?? r.status}
        </span>
      </td>
      <td className="leave-progress-cell">
        {r.blockType === "PARALLEL" && (
          <div className="leave-branch-tags">
            <span className={`tag ${r.hrVerifiedAt ? "tag--done" : "tag--open"}`}>
              HR: {r.hrVerifiedAt ? "✓" : "Menunggu"}
            </span>
            <span className={`tag ${r.substituteId ? "tag--done" : "tag--open"}`}>
              Pengganti: {r.substituteId ? "✓" : "Menunggu"}
            </span>
          </div>
        )}
        {r.blockType === "INCLUSIVE" && (
          <div className="leave-branch-tags">
            {r.rekanTerdampak && (
              <span className={`tag ${r.notifiedTeamAt ? "tag--done" : "tag--open"}`}>
                Kabar Tim: {r.notifiedTeamAt ? "✓" : "Menunggu"}
              </span>
            )}
            {r.pekerjaanBerjalan && (
              <span className={`tag ${r.delegatedAt ? "tag--done" : "tag--open"}`}>
                Tugas: {r.delegatedAt ? "✓" : "Menunggu"}
              </span>
            )}
          </div>
        )}
      </td>
      <td className="leave-muted">{r.reviewNote || r.handoverNotes || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Tabel menampilkan kolom Progress Cabang dengan indikator status cabang paralel (HRD dan Pengganti)
- Cabang yang sudah selesai ditandai centang/selesai, cabang yang belum ditandai menunggu
- Menampilkan rincian pengganti atau delegasi dan catatan serah terima jika tersedia

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S12. Perbarui pemetaan label status alur cuti untuk sinkronisasi AND-OR stack

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S7, S8

Memperbarui konstanta STATUS_LABEL di frontend/features/leave/status.ts dengan menambahkan label teks deskriptif untuk status-status baru: 'PENDING_AND_SYNC' ('Menunggu Verifikasi & Pengganti'), 'PENDING_OR_SYNC' ('Menunggu Koordinasi Tim'), dan 'PENDING_REVIEW' ('Menunggu Persetujuan Atasan'). Hal ini mencakup kebutuhan label status bagi langkah verifikasi HRD (LV-015), tunjuk pengganti (LV-016), kabari tim (LV-017), dan serah terima tugas (LV-018).

**Alasan:** Sesuai perubahan skema status di database dan tipe domain yang membagi proses menjadi blok paralel dan inklusif sebelum review atasan, antarmuka pengguna membutuhkan representasi label status yang ramah pengguna dalam Bahasa Indonesia.

```typescript
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  PENDING_AND_SYNC: "Menunggu Verifikasi & Pengganti",
  PENDING_OR_SYNC: "Menunggu Koordinasi Tim",
  PENDING_REVIEW: "Menunggu Persetujuan Atasan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki entri lengkap untuk SUBMITTED, PENDING_AND_SYNC, PENDING_OR_SYNC, PENDING_REVIEW, APPROVED, dan REJECTED
- Setiap label bertipe LeaveStatus terpetakan ke teks bahasa Indonesia yang tepat

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S13. Buat komponen LeaveHRVerificationPanel untuk verifikasi HRD

**CREATE** `frontend/features/leave/leave-hr-verification-panel.tsx` · `LeaveHRVerificationPanel` · disimpulkan · 100%

Bergantung pada: S7, S8

Membuat komponen antarmuka LeaveHRVerificationPanel untuk peran HRD. Menyaring pengajuan dengan status 'PENDING_AND_SYNC' yang belum diverifikasi HR (hrVerifiedAt null). Menyediakan tombol 'Verifikasi Cuti' yang mengeksekusi verifyLeaveRequestHR(actorId, request.id) dan memanggil callback onVerified.

**Alasan:** Mewadahi tugas 'Verifikasi oleh HRD' (LV-015) pada cabang paralel permohonan cuti > 5 hari khusus pengguna dengan peran HRD.

```tsx
import { useState } from "react";
import { LeaveRequest, verifyLeaveRequestHR } from "@/lib/api";
import { formatRange } from "./status";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRVerificationPanel({ actorId, requests, onVerified }: Props) {
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const waiting = requests.filter((r) => r.status === "PENDING_AND_SYNC" && !r.hrVerifiedAt);

  async function handleVerify(id: string) {
    setBusyId(id);
    setError(null);
    try {
      await verifyLeaveRequestHR(actorId, id);
      onVerified();
    } catch (e: any) {
      setError(e.message || "Gagal memverifikasi permohonan cuti.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="leave-card leave-hr-panel" aria-labelledby="hr-verify-title">
      <h2 id="hr-verify-title">Verifikasi Cuti Panjang (HRD)</h2>
      {error && <p className="leave-error">{error}</p>}
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permohonan cuti yang membutuhkan verifikasi HRD.</p>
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

- Hanya me-render pengajuan cuti dengan status PENDING_AND_SYNC yang belum memiliki hrVerifiedAt
- Menampilkan rincian nama karyawan, lama hari, tanggal, dan alasan cuti
- Tombol 'Verifikasi Cuti' memanggil verifyLeaveRequestHR dan memicu reload data melalui onVerified

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S14. Perbarui LeaveReviewPanel untuk pemilihan pengganti tugas dan peninjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 100%

Bergantung pada: S7, S8

Memperbarui LeaveReviewPanel dan ReviewItem untuk: (1) Menampilkan pengajuan cuti yang berstatus 'PENDING_AND_SYNC' (belum ada substituteId) atau 'PENDING_REVIEW' yang bukan milik manajer aktif; (2) Menyediakan formulir penunjukan pengganti tugas (LV-016) dengan dropdown daftar karyawan yang mengecualikan pemohon cuti; (3) Membatasi tombol aksi keputusan (Setujui / Tolak) hanya aktif saat status permohonan telah mencapai 'PENDING_REVIEW'; (4) Menampilkan status indikator apakah verifikasi HRD sudah terpenuhi.

**Alasan:** Sesuai aktivitas 'Tunjuk pengganti tugas' (LV-016) dan 'Tinjau permintaan cuti' (LV-002), manajer harus menunjuk pengganti sebelum peninjauan akhir dapat dilakukan, dan pengganti tidak boleh merupakan pemohon itu sendiri.

```tsx
interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onDecided: () => void;
}

function ReviewItem({ actorId, request, employees, onDecided }: ReviewItemProps) {
  const [substituteId, setSubstituteId] = useState(request.substituteId || "");
  const [busySub, setBusySub] = useState(false);
  const availableEmployees = employees.filter((e) => e.id !== request.employeeId);

  async function handleAssignSub() {
    if (!substituteId) return;
    setBusySub(true);
    try {
      await assignSubstitute(actorId, request.id, substituteId);
      onDecided();
    } finally {
      setBusySub(false);
    }
  }

  return (
    <li className="leave-review__item">
      <div>
        <p className="leave-review__who">{request.employeeName} · {request.days} hari</p>
        <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
        <p>{request.reason}</p>
      </div>
      {request.status === "PENDING_AND_SYNC" && !request.substituteId && (
        <div className="leave-substitute-form">
          <label>
            Tunjuk Pengganti Tugas (Wajib):
            <select value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} required>
              <option value="">-- Pilih Rekan Pengganti --</option>
              {availableEmployees.map((e) => (
                <option key={e.id} value={e.id}>{e.name}</option>
              ))}
            </select>
          </label>
          <button type="button" onClick={handleAssignSub} disabled={!substituteId || busySub}>
            {busySub ? "Menyimpan..." : "Simpan Pengganti"}
          </button>
        </div>
      )}
      {request.status === "PENDING_REVIEW" && (
        /* Form keputusan Setujui / Tolak seperti baseline */
        null
      )}
    </li>
  );
}
```

**Kriteria penerimaan:**

- Dropdown pengganti tugas tidak mencantumkan nama karyawan pemohon
- Menyimpan penunjukan pengganti memanggil API assignSubstitute
- Tombol persetujuan dan penolakan hanya dapat digunakan jika status pengajuan PENDING_REVIEW

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S15. Buat komponen LeaveNotifyTeamCard untuk konfirmasi kabar rekan tim

**CREATE** `frontend/features/leave/leave-notify-team-card.tsx` · `LeaveNotifyTeamCard` · disimpulkan · 100%

Bergantung pada: S7, S8

Membuat komponen LeaveNotifyTeamCard untuk langkah 'Kabari rekan satu tim' (LV-017). Komponen menampilkan kartu tugas bagi pemohon ketika pengajuan berstatus 'PENDING_OR_SYNC', memiliki rekanTerdampak = true, dan belum dikonfirmasi (notifiedTeamAt null). Menyediakan tombol 'Saya Sudah Mengabari Rekan Tim' yang memanggil API notifyTeamLeaveRequest.

**Alasan:** Memenuhi aktivitas user task LV-017 pada cabang inklusif permohonan cuti yang berdampak pada rekan tim.

```tsx
import { useState } from "react";
import { LeaveRequest, notifyTeamLeaveRequest } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  onNotified: () => void;
}

export function LeaveNotifyTeamCard({ actorId, request, onNotified }: Props) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleNotify() {
    setLoading(true);
    setError(null);
    try {
      await notifyTeamLeaveRequest(actorId, request.id);
      onNotified();
    } catch (e: any) {
      setError(e.message || "Gagal mengonfirmasi pemberitahuan rekan tim.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="leave-card leave-task-card">
      <h3>Kabari Rekan Satu Tim</h3>
      <p className="leave-muted">
        Permintaan cuti Anda berdampak pada tim. Pastikan rekan satu tim telah dikabari sebelum cuti ditinjau atasan.
      </p>
      {error && <p className="leave-error">{error}</p>}
      <button type="button" onClick={handleNotify} disabled={loading}>
        {loading ? "Menyimpan..." : "Saya Sudah Mengabari Rekan Tim"}
      </button>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan pesan konfirmasi pemberitahuan rekan tim untuk pengajuan yang relevan
- Tombol aksi memanggil API notifyTeamLeaveRequest dengan actorId dan request.id
- Menjalankan callback onNotified saat konfirmasi berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S16. Buat komponen DelegateTaskForm untuk penitipan pekerjaan ke rekan

**CREATE** `frontend/features/leave/delegate-task-form.tsx` · `DelegateTaskForm` · disimpulkan · 100%

Bergantung pada: S7, S8

Membuat komponen DelegateTaskForm untuk langkah 'Titipkan pekerjaan ke rekan' (LV-018). Karyawan pemohon dapat memilih rekan kerja penanggung jawab tugas (mengecualikan diri sendiri) dan menuliskan catatan serah terima pekerjaan (handoverNotes), kemudian memanggil API delegateTask.

**Alasan:** Memenuhi aktivitas user task LV-018 pada cabang inklusif ketika ada pekerjaan berjalan yang perlu diserahterimakan.

```tsx
import { useState, FormEvent } from "react";
import { LeaveRequest, Employee, delegateTask } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onDelegated: () => void;
}

export function DelegateTaskForm({ actorId, request, employees, onDelegated }: Props) {
  const [delegateeId, setDelegateeId] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const candidateEmployees = employees.filter((e) => e.id !== actorId);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!delegateeId) {
      setError("Pilih rekan kerja yang dititipkan pekerjaan.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await delegateTask(actorId, request.id, { delegateeId, handoverNotes: notes });
      onDelegated();
    } catch (err: any) {
      setError(err.message || "Gagal menyerahkan tugas ke rekan.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card delegate-task-form" onSubmit={handleSubmit}>
      <h3>Titipkan Pekerjaan Berjalan</h3>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Rekan Penanggung Jawab
        <select value={delegateeId} onChange={(e) => setDelegateeId(e.target.value)} required>
          <option value="">-- Pilih Rekan Kerja --</option>
          {candidateEmployees.map((e) => (
            <option key={e.id} value={e.id}>{e.name}</option>
          ))}
        </select>
      </label>
      <label>
        Catatan Penyerahan Pekerjaan
        <textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Tuliskan detail tugas atau instruksi serah terima..." />
      </label>
      <button type="submit" disabled={submitting}>
        {submitting ? "Menyimpan..." : "Serahkan Pekerjaan"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Pilihan rekan kerja tidak menampilkan karyawan pemohon sendiri
- Form melakukan validasi pemilihan rekan penanggung jawab sebelum pengiriman
- Memanggil delegateTask dengan parameter delegateeId dan handoverNotes

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S17. Tambahkan gaya styling untuk panel verifikasi HRD, kartu tugas tim, formulir serah terima, dan tag progress

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S10, S11, S12, S13, S14, S15, S16

Menambahkan styling CSS untuk komponen antarmuka baru: .leave-hr-panel (LV-015), .leave-substitute-form (LV-016), .leave-task-card (LV-017), .delegate-task-form (LV-018), serta indikator badge/tag progress cabang (.leave-branch-tags, .tag--done, .tag--open) menggunakan token desain seperti --color-line, --color-accent, --color-surface, --radius, dan --color-pending-bg.

**Alasan:** Menjaga konsistensi estetika desain aplikasi pengajuan cuti sesuai token desain pada globals.css dan leave.css untuk seluruh antarmuka tugas baru.

```css
.leave-hr-panel {
  margin-bottom: 24px;
}

.leave-substitute-form,
.delegate-task-form {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--color-line);
}

.leave-task-card {
  display: grid;
  gap: 12px;
  border-left: 4px solid var(--color-accent);
}

.leave-branch-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.tag {
  font-size: 0.75rem;
  padding: 2px 6px;
  border-radius: var(--radius);
  white-space: nowrap;
}

.tag--done {
  background: var(--color-approved-bg);
  color: var(--color-approved);
}

.tag--open {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Kelas styling .leave-hr-panel, .leave-task-card, .leave-substitute-form, dan .delegate-task-form terdefinisi dengan rapi
- Tag status progres .tag--done dan .tag--open menggunakan token warna yang konsisten dari globals.css
- Form dan kartu tugas beradaptasi dengan baik pada tata letak grid dan stack yang ada

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S18. Perbarui pengujian domain NewRequest untuk rute AND-OR stack dan kombinasi inclusive split

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S9, S10, S11

Perbarui TestNewRequestCountsDaysInclusive dan tambahkan kasus pengujian kombinasi cabang inklusif pada backend/internal/leave/domain/leave_request_test.go. Uji bahwa: (1) Cuti > 5 hari menghasilkan BlockTypeParallel ('PARALLEL') dan StatusPendingAndSync ('PENDING_AND_SYNC'); (2) Cuti <= 5 hari menghasilkan BlockTypeInclusive ('INCLUSIVE'); (3) Jika durasi <= 5 hari dan kedua flag inklusif false, NewRequest mengembalikan ErrNoInclusiveBranchChosen (empty choice); (4) Jika salah satu flag bernilai true (rekanTerdampak saja atau pekerjaanBerjalan saja) atau keduanya true, mengembalikan StatusPendingOrSync ('PENDING_OR_SYNC').

**Alasan:** Sesuai keputusan analis untuk C1, C3, dan C4 (checklist test.branches, test.combinations, test.blocks), model domain harus memvalidasi rute stack paralel vs inklusif serta seluruh kombinasi flag cabang inklusif termasuk penolakan saat pilihan kosong.

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	// > 5 hari -> PARALLEL & PENDING_AND_SYNC
	gotLong, err := NewRequest(rina, day(17), day(23), "Cuti panjang", now, false, false)
	if err != nil || gotLong.Days != 7 || gotLong.BlockType != BlockTypeParallel || gotLong.Status != StatusPendingAndSync {
		t.Fatalf("cuti > 5 hari want PARALLEL & PENDING_AND_SYNC, got: %+v err: %v", gotLong, err)
	}

	// <= 5 hari tanpa cabang inklusif -> ErrNoInclusiveBranchChosen
	_, err = NewRequest(rina, day(17), day(19), "Cuti singkat", now, false, false)
	if !errors.Is(err, ErrNoInclusiveBranchChosen) {
		t.Fatalf("want ErrNoInclusiveBranchChosen, got: %v", err)
	}

	// <= 5 hari kombinasi inklusif
	for _, c := range []struct{ rekan, kerja bool }{{true, false}, {false, true}, {true, true}} {
		got, err := NewRequest(rina, day(17), day(19), "Cuti singkat", now, c.rekan, c.kerja)
		if err != nil || got.BlockType != BlockTypeInclusive || got.Status != StatusPendingOrSync {
			t.Fatalf("kombinasi (%v, %v) want INCLUSIVE & PENDING_OR_SYNC, got: %+v err: %v", c.rekan, c.kerja, got, err)
		}
	}
}
```

**Kriteria penerimaan:**

- Pengujian NewRequest memverifikasi penetapan BlockType PARALLEL dan status PENDING_AND_SYNC jika lama_cuti > 5 hari.
- Pengujian NewRequest memverifikasi penolakan ErrNoInclusiveBranchChosen jika lama_cuti <= 5 hari dan tidak ada cabang inklusif yang dipilih.
- Pengujian memverifikasi bahwa pengaktifan salah satu atau kedua cabang inklusif menghasilkan BlockType INCLUSIVE dan status PENDING_OR_SYNC.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S19. Perbarui unit test alur service untuk pengajuan durasi cuti, verifikasi HRD, pengganti, tim, dan review

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S17

Perbarui backend/internal/leave/application/service_test.go: (1) Perbarui TestSubmitStoresTheRequestWithItsTrace untuk menguji Submit cuti singkat (<= 5 hari, cabang 'Tidak') dengan flag inklusif dan memverifikasi status PENDING_OR_SYNC; (2) Perbarui TestReviewRecordsTheBranchTask agar request berstatus PENDING_REVIEW sebelum direview atasan; (3) Tambahkan TestVerifyHRFlow: validasi penolakan non-HRD (domain.ErrForbidden) dan keberhasilan verifikasi oleh HRD (trace LV-015); (4) Tambahkan TestAssignSubstituteFlow: validasi penolakan non-manager dan penolakan bila pengganti adalah pemohon sendiri (domain.ErrSelfAssign); (5) Tambahkan TestNotifyTeamFlow dan TestDelegateTaskFlow untuk memeriksa otorisasi pemohon dan pencatatan trace LV-017 dan LV-018.

**Alasan:** Memenuhi checklist test.branches, test.flow, dan test.existing pada service_test.go sesuai perubahan C2, C3, C4, C5, C6, C7, C8.

```go
func TestVerifyHRFlow(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-24", Reason: "Cuti panjang",
	})

	err := svc.VerifyHR(context.Background(), "e-budi", created.ID)
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for manager, got %v", err)
	}

	if err := svc.VerifyHR(context.Background(), "e-siti", created.ID); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceVerifyHR {
		t.Fatalf("want trace LV-015, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitStoresTheRequestWithItsTrace memverifikasi pembentukan request cuti singkat dan cuti panjang.
- TestVerifyHRFlow menolak aktor non-HRD dengan ErrForbidden dan menerima HRD dengan pencatatan trace LV-015.
- TestAssignSubstituteFlow menolak penunjukan diri sendiri dengan ErrSelfAssign dan aktor selain manager.
- TestReviewRecordsTheBranchTask memastikan peninjauan atasan dilakukan setelah status permohonan mencapai PENDING_REVIEW.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S20. Perbarui leavetest.Store dengan data HRD dan implementasi method cabang AND-OR stack

**MODIFY** `backend/internal/leave/leavetest/store.go` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S17

Perbarui backend/internal/leave/leavetest/store.go dengan menambahkan akun karyawan dengan peran HRD ('e-siti') di NewStore(). Implementasikan method persistence VerifyHR, AssignSubstitute, NotifyTeam, dan DelegateTask pada struct leavetest.Store. Setiap method harus memperbarui field terkait, mencatat event ke Log dengan trace yang sesuai (LV-015, LV-016, LV-017, LV-018), dan mengubah status ke PENDING_REVIEW saat kondisi sinkronisasi blok selesai.

**Alasan:** Pembaruan mock test store leavetest diperlukan agar pengujian lapisan usecase (service_test) dan api (handler_test) dapat mengeksekusi dan memvalidasi alur blok paralel dan inklusif secara terisolasi.

```go
func (s *Store) VerifyHR(_ context.Context, id, hrID string, verifiedAt time.Time, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.HRVerifiedAt = &verifiedAt
	r.HRVerifierID = hrID
	if r.SubstituteID != "" { r.Status = domain.StatusPendingReview }
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) AssignSubstitute(_ context.Context, id, managerID, subID string, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	if r.EmployeeID == subID { return domain.ErrSelfAssign }
	r.SubstituteID = subID
	if r.HRVerifiedAt != nil { r.Status = domain.StatusPendingReview }
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

**Kriteria penerimaan:**

- NewStore menyediakan karyawan 'e-siti' dengan role domain.RoleHRD.
- Method VerifyHR, AssignSubstitute, NotifyTeam, dan DelegateTask dapat dipanggil tanpa error dan mencatat trace event yang benar.
- Status berubah menjadi domain.StatusPendingReview bila semua prasyarat blok cabang telah terpenuhi.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S21. Perbarui pengujian HTTP handler untuk alur integrasi stack dan endpoint tugas baru

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S17

Perbarui backend/internal/leave/adapter/http/handler_test.go: (1) Sesuaikan TestSubmitThenApprove agar request cuti melewati penyelesaian cabang blok AND-OR stack (mencapai status PENDING_REVIEW) sebelum pemanggilan endpoint approve atasan; (2) Tambahkan pengujian endpoint POST /api/v1/leave-requests/{id}/verify-hr untuk menguji respon 200 OK untuk HRD ('e-siti') dan 403 Forbidden untuk non-HRD; (3) Tambahkan pengujian POST /api/v1/leave-requests/{id}/substitute untuk penunjukan pengganti (validasi aktor manajer dan penolakan 422 bila memilih pemohon sendiri); (4) Tambahkan pengujian POST /api/v1/leave-requests/{id}/notify-team dan POST /api/v1/leave-requests/{id}/delegate-task termasuk uji otorisasi pemohon.

**Alasan:** Sesuai keputusan analis dan checklist test.existing serta test.flow pada handler_test.go untuk memverifikasi kontrak HTTP API pada endpoint-endpoint baru.

```go
func TestVerifyHREndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-17","endDate":"2026-11-24","reason":"Libur panjang"}`)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-budi", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 for non-hrd, got %d", code)
	}

	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-siti", `{}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 for hrd, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove berhasil menjalankan alur lengkap dari pengajuan, penyelesaian tugas blok stack, hingga persetujuan atasan.
- Endpoint verify-hr mengembalikan 403 Forbidden untuk aktor non-HRD dan 200 OK untuk HRD.
- Endpoint substitute mengembalikan 422/409 saat memilih diri sendiri dan 200 OK jika valid.
- Endpoint notify-team dan delegate-task berhasil dijalankan oleh pemohon.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S22. Perbarui unit test LeaveRequestForm untuk opsi cabang inklusif dan pengiriman payload

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S17

Perbarui frontend/features/leave/leave-request-form.test.tsx untuk memverifikasi elemen input opsi cabang inklusif. Uji bahwa form menampilkan checkbox rekanTerdampak dan pekerjaanBerjalan, serta saat dicentang, submitLeaveRequest dipanggil dengan nilai boolean yang sesuai pada payload pengajuan cuti.

**Alasan:** Memenuhi checklist test.ui dan test.combinations pada form pengajuan yang berubah, menguji apa yang ditampilkan komponen dan apa yang dikirimkannya ke API klien.

```tsx
it("submits inclusive branch options when checked", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");
  await user.click(screen.getByLabelText(/rekan satu tim/i));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", {
    startDate: "2026-11-17",
    endDate: "2026-11-19",
    reason: "Acara keluarga",
    rekanTerdampak: true,
    pekerjaanBerjalan: false,
  });
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Test memastikan checkbox cabang inklusif dirender dalam formulir pengajuan.
- Test memverifikasi pengiriman rekanTerdampak dan pekerjaanBerjalan ke fungsi submitLeaveRequest.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S23. Buat unit test komponen LeaveHRVerificationPanel

**CREATE** `frontend/features/leave/leave-hr-verification-panel.test.tsx` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S17

Buat test suite Vitest pada frontend/features/leave/leave-hr-verification-panel.test.tsx. Uji bahwa LeaveHRVerificationPanel menampilkan permohonan berstatus PENDING_AND_SYNC yang belum memiliki hrVerifiedAt, dan ketika tombol 'Verifikasi Cuti' diklik, fungsi verifyLeaveRequestHR dipanggil dengan argumen actorId dan ID permohonan yang tepat kemudian memicu callback onVerified.

**Alasan:** Sesuai checklist test.ui untuk komponen baru verifikasi HRD (C5).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRVerificationPanel } from "./leave-hr-verification-panel";

const req: api.LeaveRequest = {
  id: "r-long", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-24T00:00:00Z", days: 7,
  reason: "Cuti tahunan", status: "PENDING_AND_SYNC", hrVerifiedAt: null,
  createdAt: "2026-11-10T09:00:00Z"
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRVerificationPanel", () => {
  it("renders waiting requests and calls verify API on click", async () => {
    const verifyMock = vi.spyOn(api, "verifyLeaveRequestHR").mockResolvedValue({ ok: true });
    const onVerified = vi.fn();
    render(<LeaveHRVerificationPanel actorId="e-siti" requests={[req]} onVerified={onVerified} />);

    expect(screen.getByText(/Rina · 7 hari/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Verifikasi Cuti" }));

    expect(verifyMock).toHaveBeenCalledWith("e-siti", "r-long");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveHRVerificationPanel merender daftar permintaan cuti berstatus PENDING_AND_SYNC tanpa hrVerifiedAt.
- Mengklik tombol 'Verifikasi Cuti' memanggil verifyLeaveRequestHR dengan actorId dan id request.
- Callback onVerified dipanggil setelah verifikasi sukses.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S24. Perbarui unit test LeaveReviewPanel untuk penunjukan pengganti tugas dan pembatasan peran

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S17

Perbarui frontend/features/leave/leave-review-panel.test.tsx untuk menguji penunjukan pengganti tugas (LV-016) dan peran HRD (C9): (1) Permohonan dengan status PENDING_AND_SYNC menampilkan dropdown pemilihan pengganti yang mengecualikan pemohon; (2) Pemilihan pengganti dan klik 'Simpan Pengganti' memanggil assignSubstitute; (3) Tombol persetujuan (Setujui/Tolak) hanya aktif bila status mencapai PENDING_REVIEW; (4) Pengujian otorisasi peran bahwa panel menolak/menyembunyikan aksi jika aktor bukan manager.

**Alasan:** Memenuhi checklist test.ui, test.flow, dan test.authz untuk alur penunjukan pengganti oleh manajer dan pembedaan peran HRD.

```tsx
it("shows substitute selection for PENDING_AND_SYNC and calls assignSubstitute", async () => {
  const assignSub = vi.spyOn(api, "assignSubstitute").mockResolvedValue({ ok: true });
  const onDecided = vi.fn();
  const req: api.LeaveRequest = { ...base, status: "PENDING_AND_SYNC", substituteId: null };
  const employees: api.Employee[] = [
    { id: "e-rina", name: "Rina", role: "employee" },
    { id: "e-dimas", name: "Dimas", role: "employee" },
  ];

  render(<LeaveReviewPanel actorId="e-budi" requests={[req]} employees={employees} onDecided={onDecided} />);

  const select = screen.getByRole("combobox");
  expect(screen.queryByText("Rina")).not.toBeInTheDocument();
  expect(screen.getByText("Dimas")).toBeInTheDocument();

  await userEvent.selectOptions(select, "e-dimas");
  await userEvent.click(screen.getByRole("button", { name: "Simpan Pengganti" }));

  expect(assignSub).toHaveBeenCalledWith("e-budi", "r1", "e-dimas");
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Pemohon tidak muncul dalam opsi dropdown penunjukan pengganti.
- Mengklik 'Simpan Pengganti' memanggil fungsi assignSubstitute dengan ID aktor, permohonan, dan pengganti.
- Form keputusan akhir (Setujui / Tolak) hanya ditampilkan saat status PENDING_REVIEW.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S25. Buat unit test komponen LeaveNotifyTeamCard

**CREATE** `frontend/features/leave/leave-notify-team-card.test.tsx` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S17

Buat test suite Vitest pada frontend/features/leave/leave-notify-team-card.test.tsx. Uji tampilan kartu tugas kabar rekan satu tim dan pastikan tombol 'Saya Sudah Mengabari Rekan Tim' memanggil fungsi API notifyTeamLeaveRequest dengan actorId serta request ID yang sesuai, lalu memanggil callback onNotified.

**Alasan:** Sesuai checklist test.ui untuk komponen kartu tugas kabar rekan tim (C7).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveNotifyTeamCard } from "./leave-notify-team-card";

const testRequest: api.LeaveRequest = {
  id: "r-short", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z", days: 3,
  reason: "Acara", status: "PENDING_OR_SYNC", rekanTerdampak: true,
  createdAt: "2026-11-10T09:00:00Z"
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveNotifyTeamCard", () => {
  it("calls notifyTeamLeaveRequest when confirmation button is clicked", async () => {
    const notifyMock = vi.spyOn(api, "notifyTeamLeaveRequest").mockResolvedValue({ ok: true });
    const onNotified = vi.fn();
    render(<LeaveNotifyTeamCard actorId="e-rina" request={testRequest} onNotified={onNotified} />);

    await userEvent.click(screen.getByRole("button", { name: "Saya Sudah Mengabari Rekan Tim" }));

    expect(notifyMock).toHaveBeenCalledWith("e-rina", "r-short");
    expect(onNotified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveNotifyTeamCard merender pesan informasi tugas koordinasi rekan tim.
- Mengklik tombol konfirmasi memanggil notifyTeamLeaveRequest dan onNotified callback.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S26. Buat unit test komponen DelegateTaskForm

**CREATE** `frontend/features/leave/delegate-task-form.test.tsx` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S17

Buat test suite Vitest pada frontend/features/leave/delegate-task-form.test.tsx. Uji bahwa DelegateTaskForm mengecualikan pemohon cuti dari pilihan rekan tugas pengganti, menguji validasi pilihan rekan tugas, dan memverifikasi pemanggilan fungsi API delegateTask dengan delegateeId serta catatan serah terima pekerjaan saat form dikirimkan.

**Alasan:** Sesuai checklist test.ui untuk komponen form serah terima tugas (C8).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { DelegateTaskForm } from "./delegate-task-form";

const testRequest: api.LeaveRequest = {
  id: "r-short", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z", days: 3,
  reason: "Acara", status: "PENDING_OR_SYNC", pekerjaanBerjalan: true,
  createdAt: "2026-11-10T09:00:00Z"
};
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-dimas", name: "Dimas", role: "employee" },
];

afterEach(() => vi.restoreAllMocks());

describe("DelegateTaskForm", () => {
  it("excludes actor from select and submits delegation payload", async () => {
    const delegateMock = vi.spyOn(api, "delegateTask").mockResolvedValue({ ok: true });
    const onDelegated = vi.fn();
    render(<DelegateTaskForm actorId="e-rina" request={testRequest} employees={employees} onDelegated={onDelegated} />);

    const select = screen.getByRole("combobox");
    expect(screen.queryByText("Rina")).not.toBeInTheDocument();
    expect(screen.getByText("Dimas")).toBeInTheDocument();

    await userEvent.selectOptions(select, "e-dimas");
    await userEvent.type(screen.getByRole("textbox"), "Serah terima tugas bantuan");
    await userEvent.click(screen.getByRole("button", { name: "Simpan Penyerahan Pekerjaan" }));

    expect(delegateMock).toHaveBeenCalledWith("e-rina", "r-short", {
      delegateeId: "e-dimas",
      handoverNotes: "Serah terima tugas bantuan",
    });
    expect(onDelegated).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Pemohon cuti tidak ditampilkan dalam daftar pilihan rekan kerja penerima delegasi.
- Mengisi rekan kerja dan catatan serah terima lalu submit memanggil API delegateTask dengan argumen yang valid.
- Callback onDelegated dipanggil saat penyerahan berhasil disimpan.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem berdasarkan lama_cuti (tanggal mulai dan selesai), bukan opsi input manual oleh pengguna di antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru dari pengguna karena gateway XOR ini adalah keputusan data/sistem yang dievaluasi otomatis dari lama cuti pada permintaan yang diajukan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S18)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem berdasarkan tanggal mulai dan selesai yang tersimpan (lama_cuti), bukan merupakan opsi input manual bagi pengguna pada antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint atau payload API keputusan yang dikirim oleh pengguna karena percabangan 'Lebih dari 5 hari?' dihitung secara otomatis oleh sistem dari rentang tanggal cuti.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S19)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S9, S10)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S18, S19)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: ditangani (S11)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.after_block`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.client`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S18, S19)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.ui`: ditangani (S22, S23, S24, S25, S26)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.record_chosen`: ditangani (S1, S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S4, S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S18, S22)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S1, S2, S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S18, S20)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.existing`: ditangani (S19, S21)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S2, S3, S4)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S19, S20, S21, S23)
- `ACTIVITY_ADDED:LV-015` `test.ui`: ditangani (S23)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-016` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S2, S3, S4)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: ditangani (S11, S12, S14)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S19, S20, S21, S24)
- `ACTIVITY_ADDED:LV-016` `test.ui`: ditangani (S24)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S10, S15)
- `ACTIVITY_ADDED:LV-017` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S2, S3, S4)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S19, S20, S21, S25)
- `ACTIVITY_ADDED:LV-017` `test.ui`: ditangani (S22, S25)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S10, S16)
- `ACTIVITY_ADDED:LV-018` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S2, S3, S4)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: ditangani (S11, S12)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S19, S20, S21, S26)
- `ACTIVITY_ADDED:LV-018` `test.ui`: ditangani (S22, S26)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S2, S3)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S8)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S10)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S24)

## Asumsi

- Perhitungan lama_cuti tetap menggunakan selisih hari inklusif (kedua ujung dihitung) sesuai implementasi eksisting pada NewRequest.
- Durasi cuti dihitung inklusif (kedua ujung dihitung), sehingga jika days <= 5 maka otomatis masuk ke cabang 'Tidak'.
- Cuti singkat (lama_cuti <= 5 hari) memerlukan setidaknya satu kondisi terpenuhi (rekan_terdampak atau pekerjaan_berjalan bernilai true), sesuai sifat inclusive choice OR split pada BPMN.
- Evaluasi penentuan blok dilakukan secara otomatis oleh sistem saat pengajuan cuti (LV-001) dibuat berdasarkan nilai lama hari cuti.
- Pengguna dengan peran HRD diidentifikasi melalui kolom role = 'hrd' pada tabel employees dan dikirim via header X-Actor-Id.
- Daftar karyawan untuk dipilih sebagai pengganti tugas dapat diambil melalui endpoint GET /api/v1/employees yang sudah tersedia.
- Kondisi 'rekan_terdampak' pada gateway GW-LV-SINGKAT-SPLIT ditentukan saat pengajuan cuti singkat atau otomatis aktif jika ada anggota satu tim.
- Tugas 'Kabari rekan satu tim' dilakukan langsung oleh Karyawan pemohon sebagai konfirmasi bahwa dirinya telah memberitahukan rencana ketidakhadirannya kepada tim.
- Karyawan yang mengajukan cuti memilih rekan kerja yang aktif di timnya saat menitipkan pekerjaan.
- Langkah 'Titipkan pekerjaan ke rekan' dieksekusi setelah pengajuan cuti dibuat jika kondisi 'pekerjaan_berjalan' bernilai true pada evaluasi inclusive OR.
- Aktor HRD diidentifikasi menggunakan string role 'hrd' pada data karyawan dan header X-Actor-Id.

## Risiko

- Jika pada blok inklusif (cuti <= 5 hari) kedua flag rekan_terdampak dan pekerjaan_berjalan bernilai false, pengajuan langsung bertransisi ke PENDING_REVIEW; perlu konfirmasi apakah pemohon cuti diwajibkan memilih minimal satu opsi pada formulir.
- Jika durasi cuti <= 5 hari tetapi pemohon tidak memilih rekan_terdampak maupun pekerjaan_berjalan, alur langsung berpindah ke status PENDING_REVIEW; perlu konfirmasi apakah setidaknya satu pilihan wajib dipilih atau diizinkan keduanya false.
- Apakah karyawan pemohon dapat membatalkan atau mengubah delegasi pekerjaan jika rekan yang ditunjuk menolak, atau apakah alur membutuhkan konfirmasi persetujuan dari rekan penerima tugas sebelum dilanjutkan ke peninjauan atasan?
- Apakah cuti <= 5 hari yang tidak mencentang rekan_terdampak maupun pekerjaan_berjalan diperbolehkan langsung bertransisi ke status PENDING_REVIEW tanpa tugas koordinasi tim sama sekali, ataukah minimal salah satu opsi harus dipilih pada form pengajuan?
- Apakah permohonan cuti berdurasi <= 5 hari yang tidak memilih salah satu pun dari cabang inklusif (keduanya false) diperbolehkan langsung melompat ke peninjauan atasan atau harus mewajibkan minimal salah satu cabang dipilih?
- Apakah manajer diizinkan menolak pengajuan cuti secara langsung saat pengajuan masih berada dalam blok paralel (misal sebelum verifikasi HRD selesai) atau harus menunggu hingga semua cabang paralel sinkron?
- Jika durasi cuti <= 5 hari diajukan tanpa memilih salah satu cabang inklusif ('rekan_terdampak' atau 'pekerjaan_berjalan'), aturan BPMN mengharuskan minimal satu cabang inklusif dipilih; pastikan form UI mencegah submit tanpa pilihan cabang atau memunculkan pesan validasi yang jelas.
- Jika pengguna cuti <= 5 hari tidak memilih opsi cabang inklusif sama sekali di awal pengajuan, form akan menolak pengajuan sehingga panduan/validasi di antarmuka pengguna perlu dipastikan jelas.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/leavetest/store.go::Store`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 18 calls · 272586 tokens · 298 s
