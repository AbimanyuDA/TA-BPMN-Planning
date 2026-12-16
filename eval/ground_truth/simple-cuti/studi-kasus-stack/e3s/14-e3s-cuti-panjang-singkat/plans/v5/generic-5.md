# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:02 UTC

## Ringkasan

Rencana perubahan ini menambahkan percabangan alur pengajuan cuti berdasarkan durasi cuti (> 5 hari vs <= 5 hari). Untuk cuti lebih dari 5 hari, alur memerlukan verifikasi HRD dan penunjukan pengganti oleh atasan sebelum ditinjau. Untuk cuti 5 hari atau kurang, alur mencakup koordinasi opsional (pemberitahuan rekan dan serah terima pekerjaan). Rencana mencakup migrasi database, model domain, use case, endpoint HTTP, antarmuka pengguna, serta pengujian.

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

- **Temuan review**: Pada gerbang paralel R1-R2 (cuti > 5 hari), kedua cabang ('Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas') harus selesai sebelum masuk ke 'Tinjau permintaan cuti'. Implementasi status saat ini menimpa status permohonan menjadi 'HR_VERIFIED' atau 'SUBSTITUTE_ASSIGNED' dan SaveDecision mengizinkan peninjauan jika salah satu status tersebut tercapai. Ini melanggar semantik parallel join (AND) karena memungkinkan atasan meninjau cuti sebelum KEDUA aktivitas selesai.
- **Temuan review**: Pada percabangan R3-R4 (inclusive choice OR untuk cuti <= 5 hari), jika pengguna memilih KEDUA kondisi (rekan_terdampak dan pekerjaan_berjalan), alur harus menunggu kedua tugas selesai sebelum dapat ditinjau. Penggunaan status linear tunggal ('TEAM_NOTIFIED' dan 'HANDOVER_COMPLETED') serta kondisi guard pada SaveDecision memungkinkan peninjauan dilakukan padahal salah satu tugas yang dipilih belum selesai.
- **Perlu dikonfirmasi**: Apakah minimal salah satu dari 'rekan_terdampak' atau 'pekerjaan_berjalan' wajib bernilai true jika cuti <= 5 hari, atau keduanya boleh bernilai false dan langsung menuju ke 'Tinjau permintaan cuti'?
- **Perlu dikonfirmasi**: Apakah verifikasi HRD dapat menolak pengajuan secara langsung atau hanya berupa konfirmasi verifikasi bahwa syarat administratif terpenuhi?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas memerlukan konfirmasi atau persetujuan terlebih dahulu dari karyawan yang ditunjuk sebagai pengganti?
- **Perlu dikonfirmasi**: Bagaimana kriteria atau mekanisme penentuan apakah seorang karyawan memiliki 'rekan_terdampak' pada gateway inclusive choice (apakah ditentukan melalui checkbox pada form pengajuan cuti atau dievaluasi otomatis dari data tim)?
- **Perlu dikonfirmasi**: Apakah tugas 'Kabari rekan satu tim' hanya berupa konfirmasi selesai di sistem atau sistem harus mengirimkan email/notifikasi otomatis ke alamat email rekan kerja?
- **Perlu dikonfirmasi**: Apakah tugas 'Titipkan pekerjaan ke rekan' memerlukan konfirmasi penerimaan dari rekan yang ditunjuk sebelum alur berlanjut ke review atasan, atau cukup pencatatan sepihak oleh pemohon?
- **Perlu dikonfirmasi**: Bagaimana evaluasi kondisi inclusive gateway 'pekerjaan_berjalan' ditentukan, apakah dari checkbox pada form pengajuan awal atau kriteria sistem lainnya?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S1, S9, S10 | - | S21 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S1, S9, S10 | - | S21, S22 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S1, S9, S10, S11 | S12, S13 | S21, S23 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S2, S3 | S4, S5, S9, S10, S11 | S12, S13, S14, S15, S20 | S22, S24, S25 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S2, S3 | S5, S6, S9, S10, S11 | S12, S16, S17, S20 | S22, S24, S26 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S2, S3 | S5, S7, S10, S11 | S12, S17, S18, S20 | S22, S24, S27 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S2, S3 | S5, S8, S9, S10, S11 | S12, S17, S19, S20 | S22, S24, S28 |
| HRD · `LANE_ADDED` | S2, S3 | - | S12, S13 | S29 |
| Ajukan permintaan cuti · `SUCCESSOR_REMOVED` | - | S5 | - | - |

## Langkah per lapisan

### Database

#### S2. Migrasi database untuk penambahan peran HRD, status transisi alur, dan atribut pendukung

**CREATE** `backend/migrations/000003_extended_leave_workflow.up.sql` · disimpulkan · 100%

Membuat file migrasi SQL backend/migrations/000003_extended_leave_workflow.up.sql yang memperbarui constraint role pada employees (menambahkan 'hrd'), constraint status pada leave_requests (menambahkan status 'HR_VERIFIED', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_COMPLETED'), serta menambahkan kolom hr_verifier_id, hr_verified_at, substitute_id, notified_team_at, handover_to_id, handover_notes, affected_team, dan active_work. Selain itu, menyisipkan data contoh pengguna HRD ('e-maya').

**Alasan:** Perubahan BPMN C4, C5, C6, C7, C8 memerlukan kolom baru pada tabel permohonan cuti, enum nilai status baru, serta penambahan role 'hrd' pada tabel employees agar persistensi data tugas verifikasi dan koordinasi dapat disimpan sesuai skema.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'HR_VERIFIED', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_COMPLETED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN hr_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN notified_team_at TIMESTAMPTZ,
    ADD COLUMN handover_to_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT,
    ADD COLUMN affected_team BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN active_work BOOLEAN NOT NULL DEFAULT FALSE;

INSERT INTO employees (id, name, role) VALUES ('e-maya', 'Maya HRD', 'hrd') ON CONFLICT (id) DO NOTHING;
```

**Kriteria penerimaan:**

- Migrasi 000003_extended_leave_workflow.up.sql berhasil dieksekusi tanpa error di Postgres.
- Role 'hrd' valid untuk disimpan pada tabel employees.
- Status 'HR_VERIFIED', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', dan 'HANDOVER_COMPLETED' dapat disimpan di tabel leave_requests.
- Kolom koordinasi dan verifikasi (hr_verifier_id, substitute_id, notified_team_at, handover_to_id, handover_notes, affected_team, active_work) tersedia di tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S3. Migrasi rollback skema alur verifikasi cuti dan peran HRD

**CREATE** `backend/migrations/000003_extended_leave_workflow.down.sql` · disimpulkan · 100%

Membuat file migrasi rollback SQL backend/migrations/000003_extended_leave_workflow.down.sql untuk mengembalikan constraint tabel leave_requests dan employees ke kondisi sebelum migrasi 000003, menghapus data akun HRD contoh ('e-maya'), serta menghapus kolom-kolom baru yang ditambahkan.

**Alasan:** Setiap migrasi database up harus memiliki pasangan rollback (down) yang dapat dijalankan secara bersih sesuai konvensi golang-migrate proyek.

```sql
DELETE FROM employees WHERE id = 'e-maya';

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS hr_verifier_id,
    DROP COLUMN IF EXISTS hr_verified_at,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS notified_team_at,
    DROP COLUMN IF EXISTS handover_to_id,
    DROP COLUMN IF EXISTS handover_notes,
    DROP COLUMN IF EXISTS affected_team,
    DROP COLUMN IF EXISTS active_work;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil mengembalikan skema tabel employees dan leave_requests ke kondisi migrasi 000002.
- Data 'e-maya' terhapus dari tabel employees saat rollback dijalankan.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S1. Perbarui Store.Create untuk menyimpan field affected_team dan active_work

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 100%

Memperbarui fungsi Create pada backend/internal/leave/adapter/postgres/store.go agar query INSERT ke tabel leave_requests turut menyertakan kolom affected_team dan active_work dari struct domain.LeaveRequest, serta memetakan kedua kolom ini pada query pembacaan Request/Requests.

**Alasan:** Percabangan cuti singkat (C3) mengevaluasi kondisi rekan_terdampak dan pekerjaan_berjalan yang diinput saat pengajuan (C1, C2). Nilai ini perlu disimpan ke database saat permohonan pertama kali dibuat.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, affected_team, active_work, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.AffectedTeam, req.ActiveWork, req.CreatedAt,
		).Scan(&created.ID); err != nil {
			return err
		}
		return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
	})
	if err != nil {
		return domain.LeaveRequest{}, fmt.Errorf("create leave request: %w", err)
	}
	return created, nil
}
```

**Kriteria penerimaan:**

- Kolom affected_team dan active_work tersimpan secara tepat saat Create dijalankan.
- Pemanggilan Create tetap berhasil dan menyimpan event LV-001 ke leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Simpan verifikasi HRD dan audit event ke database

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 100%

Menambahkan method SaveHRVerification pada struct Store di backend/internal/leave/adapter/postgres/store.go. Method ini mengeksekusi UPDATE leave_requests untuk mengisi hr_verifier_id, hr_verified_at, dan status baru (StatusHRVerified) dengan guard id dan hr_verified_at IS NULL dalam transaksi tunggal, lalu mencatat event audit trace LV-015 ke tabel leave_events.

**Alasan:** Aktivitas 'Verifikasi oleh HRD' (LV-015, C4) membutuhkan persistensi data pemeriksa, timestamp verifikasi, dan pencatatan audit log trace LV-015.

```go
// SaveHRVerification is LV-015: records HR verification and logs the audit event.
func (s Store) SaveHRVerification(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, hr_verifier_id = $3, hr_verified_at = $4
WHERE id::text = $1 AND hr_verified_at IS NULL`,
			req.ID, req.Status, req.HRVerifierID, req.HRVerifiedAt)
		if err != nil {
			return fmt.Errorf("save hr verification: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.HRVerifierID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- SaveHRVerification memperbarui status, hr_verifier_id, dan hr_verified_at permohonan cuti pada basis data.
- Percobaan verifikasi ganda mengembalikan domain.ErrConflict.
- Satu baris entri audit tersimpan pada tabel leave_events dengan trace 'LV-015'.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S5. Perbarui status guard pada SaveDecision untuk mendukung transisi status baru

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · disimpulkan · 100%

Memperbarui query UPDATE pada SaveDecision di backend/internal/leave/adapter/postgres/store.go agar klausa WHERE tidak hanya mengizinkan status 'SUBMITTED', melainkan juga status hasil penyelesaian prasyarat alur baru ('HR_VERIFIED', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_COMPLETED').

**Alasan:** Pada diagram alur baru (C9, R2, R4), sebelum 'Tinjau permintaan cuti' (LV-003/LV-004) dieksekusi oleh atasan, status permohonan telah bertransisi dari verifikasi HRD, penunjukan pengganti, notifikasi rekan, atau serah terima tugas.

```go
// SaveDecision is LV-003 / LV-004. The status guard allows decisions from any valid pending status.
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5
WHERE id::text = $1 AND status IN ('SUBMITTED', 'HR_VERIFIED', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_COMPLETED')`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt)
		if err != nil {
			return fmt.Errorf("save decision: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Permohonan cuti yang berstatus 'SUBMITTED', 'HR_VERIFIED', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', atau 'HANDOVER_COMPLETED' dapat disetujui atau ditolak oleh atasan.
- Permohonan yang telah berstatus final ('APPROVED' atau 'REJECTED') ditolak dengan domain.ErrConflict.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S6. Simpan penunjukan pengganti tugas dan audit event ke database

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 100%

Menambahkan method SaveSubstitute pada struct Store di backend/internal/leave/adapter/postgres/store.go. Method ini mengeksekusi UPDATE leave_requests untuk mengisi substitute_id dan status baru (StatusSubstituteAssigned) dengan guard substitute_id IS NULL dalam sebuah transaksi bersama pencatatan audit event trace LV-016 ke tabel leave_events.

**Alasan:** Aktivitas 'Tunjuk pengganti tugas' (LV-016, C5) mewajibkan penyimpanan id karyawan pengganti dan audit trace LV-016 ke database.

```go
// SaveSubstitute is LV-016: assigns a substitute employee and logs the audit event.
func (s Store) SaveSubstitute(ctx context.Context, req domain.LeaveRequest, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, substitute_id = $3
WHERE id::text = $1 AND substitute_id IS NULL`,
			req.ID, req.Status, req.SubstituteID)
		if err != nil {
			return fmt.Errorf("save substitute: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, actorID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- SaveSubstitute memperbarui status dan substitute_id pada tabel leave_requests.
- Mengembalikan domain.ErrConflict jika substitute_id sudah terisi sebelumnya.
- Satu baris entri audit tersimpan pada tabel leave_events dengan trace 'LV-016' dan actorID atasan terkait.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S7. Simpan konfirmasi pemberitahuan rekan tim dan audit event ke database

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 100%

Menambahkan method SaveTeamNotification pada struct Store di backend/internal/leave/adapter/postgres/store.go. Method ini memperbarui notified_team_at dan transisi status (StatusTeamNotified) pada leave_requests dengan guard notified_team_at IS NULL, serta menulis entri audit event trace LV-017 ke tabel leave_events dalam transaksi database tunggal.

**Alasan:** Aktivitas 'Kabari rekan satu tim' (LV-017, C6) membutuhkan transisi status dokumen cuti masuk ke StatusTeamNotified dan penyimpanan timestamp notifikasi beserta event audit trace LV-017.

```go
// SaveTeamNotification is LV-017: records team notification completion and logs the audit event.
func (s Store) SaveTeamNotification(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, notified_team_at = $3
WHERE id::text = $1 AND notified_team_at IS NULL`,
			req.ID, req.Status, req.NotifiedTeamAt)
		if err != nil {
			return fmt.Errorf("save team notification: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- SaveTeamNotification memperbarui notified_team_at dan status menjadi TEAM_NOTIFIED.
- Mengembalikan domain.ErrConflict jika pemohon sudah mengabari sebelumnya (notified_team_at tidak null).
- Tersimpan entri audit event pada tabel leave_events dengan trace 'LV-017'.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S8. Simpan serah terima pekerjaan dan audit event ke database

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 100%

Menambahkan method SaveHandover pada struct Store di backend/internal/leave/adapter/postgres/store.go. Method ini memperbarui handover_to_id, handover_notes, dan transisi status (StatusHandoverCompleted) pada tabel leave_requests dengan guard handover_to_id IS NULL, serta menulis entri event trace LV-018 ke tabel leave_events dalam satu transaksi.

**Alasan:** Aktivitas 'Titipkan pekerjaan ke rekan' (LV-018, C7) membutuhkan penyimpanan rekan serah terima, catatan tugas, dan transisi status permohonan ke HANDOVER_COMPLETED disertai audit trace LV-018.

```go
// SaveHandover is LV-018: records task handover details and logs the audit event.
func (s Store) SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, handover_to_id = $3, handover_notes = $4
WHERE id::text = $1 AND handover_to_id IS NULL`,
			req.ID, req.Status, req.HandoverToID, req.HandoverNotes)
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

- SaveHandover memperbarui kolom handover_to_id, handover_notes, dan status menjadi HANDOVER_COMPLETED.
- Mengembalikan domain.ErrConflict jika serah terima pekerjaan sudah pernah dicatat sebelumnya.
- Entri baru tercatat pada tabel leave_events dengan trace 'LV-018' dan actor ID pemohon cuti.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S9. Perbarui entitas domain dan tambahkan fungsi validasi untuk alur verifikasi cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3, S4, S5, S6, S8

Perbarui domain leave_request.go dengan menambahkan role RoleHRD ('hrd'), status baru (StatusHRVerified, StatusSubstituteAssigned, StatusTeamNotified, StatusHandoverCompleted), konstanta trace (TraceVerifyHR = 'LV-015', TraceAssignSubstitute = 'LV-016', TraceNotifyTeam = 'LV-017', TraceHandover = 'LV-018'), error domain baru, dan atribut baru pada entitas LeaveRequest (HRVerifierID, HRVerifiedAt, SubstituteID, NotifiedTeamAt, HandoverToID, HandoverNotes, AffectedTeam, ActiveWork). Tambahkan method domain NewRequest dengan atribut koordinasi, serta fungsi domain VerifyHR, AssignSubstitute, dan HandoverWork sesuai aturan BPMN (pengganti bukan pemohon, hanya role terkait yang berwenang, dan status valid).

**Alasan:** Sesuai keputusan analis dan perubahan C1-C7, entitas domain harus mendukung alur percabangan cuti panjang (>5 hari) dan cuti singkat (<=5 hari), serta menyediakan validasi aturan bisnis untuk tugas LV-015, LV-016, LV-017, dan LV-018 sebelum persistensi.

```go
const (
	RoleHRD Role = "hrd"

	StatusHRVerified         Status = "HR_VERIFIED"
	StatusSubstituteAssigned Status = "SUBSTITUTE_ASSIGNED"
	StatusTeamNotified       Status = "TEAM_NOTIFIED"
	StatusHandoverCompleted  Status = "HANDOVER_COMPLETED"

	TraceVerifyHR         = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceHandover         = "LV-018"
)

var (
	ErrSelfSubstitute = errors.New("pengganti harus karyawan lain")
	ErrNotPendingHR   = errors.New("permintaan belum diverifikasi HR")
)

func (r LeaveRequest) IsLongLeave() bool { return r.Days > 5 }

func (r LeaveRequest) VerifyHR(hr Employee, now time.Time) (LeaveRequest, error) {
	if hr.Role != RoleHRD { return LeaveRequest{}, ErrForbidden }
	if r.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	next := r
	next.HRVerifierID = hr.ID
	next.HRVerifiedAt = &now
	next.Status = StatusHRVerified
	return next, nil
}
```

**Kriteria penerimaan:**

- RoleHRD terdefinisi sebagai 'hrd'
- Konstanta trace LV-015, LV-016, LV-017, LV-018 terdefinisi
- Method IsLongLeave mengembalikan true jika Days > 5
- AssignSubstitute menolak jika pengganti sama dengan pemohon cuti

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S10. Implementasikan logika aplikasi use case untuk alur koordinasi dan verifikasi cuti

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3, S4, S5, S6, S7, S8

Perbarui interface Store pada Service untuk menyertakan SaveHRVerification, SaveSubstitute, SaveTeamNotification, dan SaveHandover. Perluas struct SubmitInput agar memuat field AffectedTeam dan ActiveWork. Tambahkan use case method VerifyHR, AssignSubstitute, NotifyTeam, dan Handover pada Service. Setiap method memvalidasi aktor yang sedang bertindak (HRD untuk verifikasi HR, Atasan/manager untuk penunjukan pengganti, karyawan pemohon untuk notify team dan handover pekerjaan), memeriksa eksistensi data permohonan melalui s.Store.Request, menerapkan domain rule, dan memanggil adapter store terkait dalam transaksi.

**Alasan:** Service bertindak sebagai orkestrator use case yang menerapkan autorisasi aktor dan koordinasi alur proses baru sesuai C1, C2, C3, C4, C5, C6, dan C7 sebelum data disimpan ke database.

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveHRVerification(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveSubstitute(ctx context.Context, req domain.LeaveRequest, actorID string, trace string) error
	SaveTeamNotification(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveHandover(ctx context.Context, req domain.LeaveRequest, trace string) error
}

type SubmitInput struct {
	StartDate    string `json:"startDate"`
	EndDate      string `json:"endDate"`
	Reason       string `json:"reason"`
	AffectedTeam bool   `json:"affectedTeam"`
	ActiveWork   bool   `json:"activeWork"`
}

func (s Service) VerifyHR(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	hr, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	verified, err := req.VerifyHR(hr, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveHRVerification(ctx, verified, domain.TraceVerifyHR); err != nil { return domain.LeaveRequest{}, err }
	return verified, nil
}
```

**Kriteria penerimaan:**

- Interface Store mencakup metode SaveHRVerification, SaveSubstitute, SaveTeamNotification, dan SaveHandover
- VerifyHR hanya berhasil jika aktor memiliki role 'hrd'
- AssignSubstitute memvalidasi bahwa aktor adalah manager dan pengganti bukan pemohon
- NotifyTeam dan Handover hanya dapat dijalankan oleh pemohon cuti

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S11. Tambahkan endpoint HTTP API untuk verifikasi HR, penunjukan pengganti, pemberitahuan rekan, dan serah terima tugas

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S10

Perbarui Handler.Register untuk mendaftarkan endpoint rute baru: POST /api/v1/leave-requests/{id}/verify-hr, POST /api/v1/leave-requests/{id}/substitute, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/handover. Implementasikan fungsi handler verifyHR, assignSubstitute, notifyTeam, dan handover dengan membaca identitas aktor dari header ActorHeader (X-Actor-Id), memvalidasi request body bila diperlukan, memanggil method Service terkait, serta merespons dengan HTTP 200/OK atau mengembalikan pesan error yang sesuai (400, 403, 404, 409).

**Alasan:** Mengekspos operasi BPMN baru ke klien frontend melalui REST API sesuai kontrak HTTP adapter yang ada.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hr", h.verifyHR)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.VerifyHR(r.Context(), actor(r), r.PathValue("id"))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/verify-hr terdaftar dan mengembalikan HTTP 200 saat berhasil
- POST /api/v1/leave-requests/{id}/substitute mendecode body penunjukan pengganti dan memanggil Service.AssignSubstitute
- POST /api/v1/leave-requests/{id}/notify-team memanggil Service.NotifyTeam
- POST /api/v1/leave-requests/{id}/handover mendecode body catatan serah terima dan memanggil Service.Handover

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S12. Perbarui tipe Role, LeaveRequest, dan tambahkan client fungsi API untuk tugas baru

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 100%

Bergantung pada: S9, S10

Perbarui tipe Role di api.ts agar menyertakan 'hrd'. Perbarui tipe LeaveRequest dan LeaveRequestInput dengan field pendukung (affectedTeam, activeWork, hrVerifierId, hrVerifiedAt, substituteId, notifiedTeamAt, handoverToId, handoverNotes). Tambahkan fungsi pemanggil API di frontend: verifyLeaveRequestHR(actorId, id), assignSubstitute(actorId, id, substituteId), notifyTeam(actorId, id), dan handoverLeaveRequest(actorId, id, input).

**Alasan:** Menyelaraskan kontrak tipe data di sisi frontend dengan backend dan menyediakan helper API yang dapat langsung dipanggil oleh komponen antarmuka pengguna.

```ts
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  affectedTeam?: boolean;
  activeWork?: boolean;
}

export function verifyLeaveRequestHR(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hr`, actorId, { method: "POST" });
}

export function assignSubstitute(actorId: string, id: string, substituteId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substituteId }),
  });
}

export function notifyTeam(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/notify-team`, actorId, { method: "POST" });
}

export function handoverLeaveRequest(actorId: string, id: string, input: { handoverToId: string; notes: string }): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role mencakup 'hrd'
- Fungsi verifyLeaveRequestHR memanggil endpoint POST /leave-requests/{id}/verify-hr
- Fungsi assignSubstitute memanggil endpoint POST /leave-requests/{id}/substitute dengan substituteId pada payload
- Fungsi notifyTeam dan handoverLeaveRequest mengirim request POST ke endpoint yang sesuai

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S13. Integrasikan peran HRD, verifikasi HR, penunjukan pengganti, dan alur tindak lanjut pada workspace cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 98%

Bergantung pada: S11, S12

Perbarui komponen LeaveWorkspace untuk mendeteksi peran aktor aktif: jika berperan 'hrd', tampilkan komponen LeaveHRPanel di kolom sebelah kiri dan daftar semua permohonan di tabel. Jika 'manager', tampilkan LeaveSubstitutePanel bersama LeaveReviewPanel. Jika 'employee', tampilkan LeaveRequestForm serta dialog/panel interaktif tugas lanjutan (LeaveNotifyTeamDialog jika affectedTeam true dan belum ada notifikasi, LeaveHandoverPanel jika activeWork true dan belum diserahkan) untuk permohonan cuti singkat (days <= 5). Callback onVerified, onAssigned, onNotified, dan onHandedOver memutakhirkan state requests.

**Alasan:** Sesuai alur BPMN, cuti panjang (> 5 hari) masuk ke cabang split parallel HRD dan penunjukan pengganti oleh Atasan, sedangkan cuti singkat (<= 5 hari) membuka opsi tugas mengabari tim atau titip pekerjaan. Lane HRD membutuhkan tampilan kerja khusus saat pengguna berperan 'hrd'.

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
const isHRD = actor?.role === "hrd";

const handleRequestUpdated = (updated: LeaveRequest) => {
  setRequests((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
};

return (
  <main className="leave-page">
    <header className="leave-header">
      <div>
        <p className="leave-eyebrow">Simple Cuti</p>
        <h1>Pengajuan cuti</h1>
      </div>
      <label className="leave-actor">
        Masuk sebagai
        <select value={actorId} onChange={(e) => setActorId(e.target.value)}>
          {employees.map((e) => (
            <option key={e.id} value={e.id}>{e.name} ({e.role})</option>
          ))}
        </select>
      </label>
    </header>
    <div className="leave-grid">
      <div>
        {isHRD ? (
          <LeaveHRPanel actorId={actorId} requests={requests} onVerified={handleRequestUpdated} />
        ) : manager ? (
          <>
            <LeaveSubstitutePanel actorId={actorId} requests={requests} employees={employees} onAssigned={handleRequestUpdated} />
            <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={handleRequestUpdated} />
          </>
        ) : (
          <>
            <LeaveRequestForm actorId={actorId} onSubmitted={(created) => setRequests((p) => [created, ...p])} />
            {requests.filter((r) => r.employeeId === actorId && r.days <= 5).map((r) => (
              <div key={r.id}>
                {r.affectedTeam && !r.notifiedTeamAt && (
                  <LeaveNotifyTeamDialog actorId={actorId} request={r} onNotified={handleRequestUpdated} />
                )}
                {r.activeWork && !r.handoverToId && (
                  <LeaveHandoverPanel actorId={actorId} request={r} employees={employees} onHandedOver={handleRequestUpdated} />
                )}
              </div>
            ))}
          </>
        )}
      </div>
      <LeaveList title={manager || isHRD ? "Semua permohonan" : "Permintaan saya"} requests={requests} showEmployee={manager || isHRD} />
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Aktor dengan peran 'hrd' melihat LeaveHRPanel dan tabel berisi seluruh permohonan cuti.
- Aktor dengan peran 'manager' melihat LeaveSubstitutePanel dan LeaveReviewPanel.
- Pemohon dengan cuti <= 5 hari yang memiliki flag affectedTeam atau activeWork melihat dialog/panel tindak lanjut yang sesuai hingga diselesaikan.
- Pembaruan status dari aksi panel memperbarui tampilan tabel secara reaktif.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Daftarkan label Bahasa Indonesia untuk status verifikasi dan tindak lanjut cuti

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S11, S12

Perbarui pemetaan STATUS_LABEL di frontend/features/leave/status.ts dengan menambahkan label teks untuk status alur baru: HR_VERIFIED ('Diverifikasi HRD'), SUBSTITUTE_ASSIGNED ('Pengganti Ditunjuk'), TEAM_NOTIFIED ('Rekan Dikabari'), dan HANDOVER_COMPLETED ('Pekerjaan Dititipkan').

**Alasan:** Status-status baru yang diperkenalkan pada migrasi dan usecase harus memiliki representasi label yang ramah pengguna dalam Bahasa Indonesia pada tabel dan badge status antarmuka.

```typescript
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  HR_VERIFIED: "Diverifikasi HRD",
  SUBSTITUTE_ASSIGNED: "Pengganti Ditunjuk",
  TEAM_NOTIFIED: "Rekan Dikabari",
  HANDOVER_COMPLETED: "Pekerjaan Dititipkan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memetakan nilai enum HR_VERIFIED ke 'Diverifikasi HRD'.
- STATUS_LABEL memetakan SUBSTITUTE_ASSIGNED, TEAM_NOTIFIED, dan HANDOVER_COMPLETED ke teks representasi Bahasa Indonesia yang sesuai.
- Tidak ada type error TypeScript terkait LeaveStatus.

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S15. Buat komponen panel verifikasi cuti untuk aktor HRD

**CREATE** `frontend/features/leave/leave-hr-panel.tsx` · `LeaveHRPanel` · disimpulkan · 98%

Bergantung pada: S11, S12

Buat komponen antarmuka LeaveHRPanel yang menerima actorId, daftar requests, dan callback onVerified. Komponen ini memfilter pengajuan cuti berdurasi lebih dari 5 hari (days > 5) dengan status 'SUBMITTED' yang belum memiliki hrVerifierId. Sediakan tombol verifikasi yang saat diklik memanggil verifyLeaveRequestHR dari lib/api, menangani status loading, dan menampilkan pesan error bila verifikasi gagal.

**Alasan:** Sesuai aktivitas baru BPMN 'Verifikasi oleh HRD' (LV-015), hanya pengguna berperan HRD yang melakukan tugas verifikasi atas permohonan cuti > 5 hari.

```tsx
import { useState } from "react";
import { verifyLeaveRequestHR, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHRPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: (updated: LeaveRequest) => void;
}

export function LeaveHRPanel({ actorId, requests, onVerified }: LeaveHRPanelProps) {
  const pending = requests.filter((r) => r.days > 5 && !r.hrVerifierId && r.status === "SUBMITTED");
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleVerify(id: string) {
    setError(null);
    setLoadingId(id);
    try {
      const updated = await verifyLeaveRequestHR(actorId, id);
      onVerified(updated);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal memverifikasi cuti.");
    } finally {
      setLoadingId(null);
    }
  }

  return (
    <section className="leave-card">
      <h2>Verifikasi HRD (Cuti &gt; 5 Hari)</h2>
      {error && <p className="leave-error">{error}</p>}
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permohonan cuti panjang yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <li key={r.id} className="leave-review__item leave-hr-item">
              <div>
                <p className="leave-review__who">{r.employeeName} · {r.days} hari</p>
                <p className="leave-muted">{formatRange(r.startDate, r.endDate)}</p>
                <p>{r.reason}</p>
              </div>
              <button type="button" disabled={loadingId === r.id} onClick={() => handleVerify(r.id)}>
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

- Menampilkan daftar cuti dengan durasi > 5 hari yang berstatus 'SUBMITTED' dan belum diverifikasi HR.
- Mengklik 'Verifikasi Cuti' memanggil verifyLeaveRequestHR dengan actorId dan request ID.
- Memanggil callback onVerified dengan data mutakhir dan menonaktifkan tombol saat loading.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S16. Buat komponen panel penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/leave-substitute-panel.tsx` · `LeaveSubstitutePanel` · disimpulkan · 98%

Bergantung pada: S11, S12

Buat komponen antarmuka LeaveSubstitutePanel untuk Atasan yang menampilkan daftar permohonan cuti panjang (days > 5) yang belum memiliki substituteId dan berstatus aktif (bukan REJECTED/APPROVED). Komponen menyediakan dropdown karyawan pengganti yang mengecualikan pemohon cuti, tombol konfirmasi yang memanggil assignSubstitute dari lib/api, dan validasi bahwa pengganti tidak boleh kosong atau sama dengan pemohon.

**Alasan:** Sesuai aktivitas BPMN 'Tunjuk pengganti tugas' (LV-016), Atasan wajib menunjuk karyawan lain (bukan pemohon) sebagai pengganti sebelum permohonan dapat ditinjau sepenuhnya.

```tsx
import { useState } from "react";
import { assignSubstitute, type Employee, type LeaveRequest, APIError } from "@/lib/api";

interface LeaveSubstitutePanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onAssigned: (updated: LeaveRequest) => void;
}

export function LeaveSubstitutePanel({ actorId, requests, employees, onAssigned }: LeaveSubstitutePanelProps) {
  const needsSub = requests.filter((r) => r.days > 5 && !r.substituteId && r.status !== "REJECTED" && r.status !== "APPROVED");
  const [selectedSub, setSelectedSub] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  async function handleAssign(reqId: string, applicantId: string) {
    const subId = selectedSub[reqId];
    if (!subId || subId === applicantId) {
      setError("Pilih karyawan pengganti yang bukan pemohon.");
      return;
    }
    try {
      const res = await assignSubstitute(actorId, reqId, subId);
      onAssigned(res);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menunjuk pengganti.");
    }
  }

  return (
    <section className="leave-card leave-substitute-panel">
      <h2>Tunjuk Pengganti Tugas</h2>
      {error && <p className="leave-error">{error}</p>}
      {needsSub.length === 0 ? (
        <p className="leave-muted">Tidak ada permohonan yang membutuhkan penunjukan pengganti.</p>
      ) : (
        needsSub.map((r) => (
          <div key={r.id} className="leave-substitute-item" style={{ marginBottom: 12 }}>
            <p><strong>{r.employeeName}</strong> ({r.days} hari): {r.reason}</p>
            <select value={selectedSub[r.id] || ""} onChange={(e) => setSelectedSub({ ...selectedSub, [r.id]: e.target.value })}>
              <option value="">-- Pilih Karyawan Pengganti --</option>
              {employees.filter((emp) => emp.id !== r.employeeId).map((emp) => (
                <option key={emp.id} value={emp.id}>{emp.name}</option>
              ))}
            </select>
            <button type="button" onClick={() => handleAssign(r.id, r.employeeId)}>Tunjuk Pengganti</button>
          </div>
        ))
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Hanya merender permohonan cuti > 5 hari yang belum memiliki substituteId.
- Dropdown pilihan pengganti tidak memuat nama pemohon permohonan cuti tersebut.
- Memanggil API assignSubstitute dengan id pengganti yang dipilih dan memicu callback onAssigned.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S17. Tampilkan informasi karyawan pengganti dan catatan serah terima pada daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 96%

Bergantung pada: S11, S12

Perbarui komponen LeaveList pada tabel permohonan cuti agar menampilkan label/informasi karyawan pengganti tugas di bawah badge status jika substituteId ada, serta menampilkan teks catatan serah terima pekerjaan (handoverNotes) di kolom Catatan berdampingan atau sebagai alternatif catatan peninjau (reviewNote).

**Alasan:** Pengguna pemohon, atasan, dan HRD perlu melihat progres langkah yang telah dilakukan, termasuk pengganti tugas yang ditunjuk dan catatan serah terima tugas yang disimpan.

```tsx
{requests.map((r) => (
  <tr key={r.id}>
    {showEmployee && <td>{r.employeeName}</td>}
    <td>{formatRange(r.startDate, r.endDate)}</td>
    <td>{r.days}</td>
    <td>
      <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
      {r.substituteId && <small className="leave-substitute-tag"><br />Pengganti: {r.substituteId}</small>}
    </td>
    <td className="leave-muted">
      {r.reviewNote || r.handoverNotes || "—"}
    </td>
  </tr>
))}
```

**Kriteria penerimaan:**

- Kolom Status menampilkan badge status terformat sesuai STATUS_LABEL beserta tag penunjukan pengganti jika substituteId terisi.
- Kolom Catatan memprioritaskan reviewNote dan menampilkan handoverNotes jika catatan review belum ada.
- Format rentang tanggal dan jumlah hari tetap tampil konsisten.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S18. Buat komponen dialog konfirmasi pengabaran rekan satu tim

**CREATE** `frontend/features/leave/leave-notify-team-dialog.tsx` · `LeaveNotifyTeamDialog` · disimpulkan · 98%

Bergantung pada: S11, S12

Buat komponen antarmuka LeaveNotifyTeamDialog yang ditampilkan untuk karyawan pemohon cuti ketika opsi affectedTeam aktif dan notifiedTeamAt masih kosong. Komponen ini menampilkan pesan instruksi koordinasi, tombol aksi untuk menandai bahwa tim telah dikabari yang memanggil endpoint notifyTeam dari lib/api, dan memicu onNotified saat berhasil.

**Alasan:** Sesuai aktivitas BPMN 'Kabari rekan satu tim' (LV-017) pada cabang cuti <= 5 hari jika terdapat rekan terdampak.

```tsx
import { useState } from "react";
import { notifyTeam, type LeaveRequest, APIError } from "@/lib/api";

interface LeaveNotifyTeamDialogProps {
  actorId: string;
  request: LeaveRequest;
  onNotified: (updated: LeaveRequest) => void;
}

export function LeaveNotifyTeamDialog({ actorId, request, onNotified }: LeaveNotifyTeamDialogProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleConfirm() {
    setLoading(true);
    setError(null);
    try {
      const res = await notifyTeam(actorId, request.id);
      onNotified(res);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal memperbarui notifikasi tim.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="leave-notify-dialog">
      <p><strong>Tugas:</strong> Harap kabari rekan satu tim terkait cuti Anda ({request.days} hari).</p>
      {error && <p className="leave-error">{error}</p>}
      <button type="button" disabled={loading} onClick={handleConfirm}>
        {loading ? "Menyimpan..." : "Saya Sudah Mengabari Rekan Tim"}
      </button>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Komponen menampilkan teks pengingat untuk mengabari rekan satu tim.
- Mengklik tombol konfirmasi memanggil notifyTeam dengan actorId dan request.id.
- Memanggil callback onNotified dengan objek permohonan cuti yang telah diperbarui.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S19. Buat komponen formulir titip pekerjaan ke rekan kerja

**CREATE** `frontend/features/leave/leave-handover-panel.tsx` · `LeaveHandoverPanel` · disimpulkan · 98%

Bergantung pada: S11, S12

Buat komponen antarmuka LeaveHandoverPanel bagi pemohon cuti yang memiliki pekerjaan berjalan (activeWork == true) dan belum diserahterimakan (handoverToId masih null/kosong). Komponen menyediakan dropdown pilihan rekan kerja (mengecualikan aktor pemohon), textarea catatan titipan pekerjaan, serta tombol serah terima yang memanggil fungsi handoverLeaveRequest dari lib/api.

**Alasan:** Sesuai aktivitas BPMN 'Titipkan pekerjaan ke rekan' (LV-018) pada cabang cuti <= 5 hari jika terdapat pekerjaan berjalan.

```tsx
import { useState, type FormEvent } from "react";
import { handoverLeaveRequest, type Employee, type LeaveRequest, APIError } from "@/lib/api";

interface LeaveHandoverPanelProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onHandedOver: (updated: LeaveRequest) => void;
}

export function LeaveHandoverPanel({ actorId, request, employees, onHandedOver }: LeaveHandoverPanelProps) {
  const [handoverToId, setHandoverToId] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!handoverToId || !notes.trim()) {
      setError("Pilih rekan dan isi catatan titipan pekerjaan.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await handoverLeaveRequest(actorId, request.id, { handoverToId, notes });
      onHandedOver(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan serah terima.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-handover-panel" onSubmit={handleSubmit}>
      <h3>Titipkan Pekerjaan ke Rekan</h3>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Pilih Rekan:
        <select value={handoverToId} onChange={(e) => setHandoverToId(e.target.value)} required>
          <option value="">-- Pilih Rekan --</option>
          {employees.filter((emp) => emp.id !== actorId).map((emp) => (
            <option key={emp.id} value={emp.id}>{emp.name}</option>
          ))}
        </select>
      </label>
      <label>
        Catatan Pekerjaan:
        <textarea value={notes} onChange={(e) => setNotes(e.target.value)} required rows={2} />
      </label>
      <button type="submit" disabled={loading}>{loading ? "Menyimpan..." : "Serahkan Tugas"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Dropdown pilihan rekan kerja tidak menyertakan diri pemohon sendiri.
- Formulir mewajibkan pengisian rekan dan catatan titipan pekerjaan.
- Submit memanggil handoverLeaveRequest dan mengeksekusi onHandedOver dengan respons data baru.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S20. Tambahkan gaya CSS untuk panel HRD, penunjukan pengganti, dialog pengabaran tim, panel titip pekerjaan, dan badge status

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 99%

Bergantung pada: S13, S14, S15, S16, S17, S18, S19

Perbarui frontend/features/leave/leave.css dengan aturan tata letak dan style untuk komponen alur baru: panel verifikasi HRD (.leave-hr-item), panel penunjukan pengganti (.leave-substitute-panel, .leave-substitute-item), dialog pengabaran tim (.leave-notify-dialog), form serah terima (.leave-handover-panel), label pengganti (.leave-substitute-tag), dan modifier warna badge status (.leave-status--hr_verified, .leave-status--substitute_assigned, .leave-status--team_notified, .leave-status--handover_completed) menggunakan token warna variabel yang tersedia seperti --color-surface, --color-line, --color-pending, dan --color-pending-bg.

**Alasan:** Semua layar baru (LV-015, LV-016, LV-017, LV-018) memerlukan styling yang konsisten dan selaras dengan tema UI Simple Cuti yang sudah ada.

```css
.leave-notify-dialog,
.leave-handover-panel,
.leave-substitute-item {
  display: grid;
  gap: var(--space);
  margin-top: var(--space);
  padding: var(--space);
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-hr-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: var(--space);
}

.leave-status--hr_verified,
.leave-status--substitute_assigned,
.leave-status--team_notified,
.leave-status--handover_completed {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-substitute-tag {
  color: var(--color-ink-muted);
  font-size: 0.75rem;
}
```

**Kriteria penerimaan:**

- Panel LeaveHRPanel, LeaveSubstitutePanel, LeaveNotifyTeamDialog, dan LeaveHandoverPanel memiliki jarak, border, dan padding yang selaras dengan komponen kartu lainnya.
- Badge untuk status HR_VERIFIED, SUBSTITUTE_ASSIGNED, TEAM_NOTIFIED, dan HANDOVER_COMPLETED menggunakan token pending (--color-pending-bg dan --color-pending).
- Penanda pengganti pada tabel daftar permohonan cuti tampil rapi dengan warna teks yang diredam.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S21. Perbarui unit test domain untuk evaluasi batas durasi cuti dan percabangan koordinasi

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · disimpulkan · 95%

Bergantung pada: S13

Perbarui berkas domain test untuk menguji batas kondisi durasi cuti (lama_cuti > 5 hari sebagai cabang cuti panjang 'Ya' dan <= 5 hari sebagai 'Tidak' melalui method IsLongLeave). Tambahkan pengujian pembuatan entitas LeaveRequest dengan field koordinasi (AffectedTeam dan ActiveWork) serta validasi domain method VerifyHR, AssignSubstitute, dan HandoverWork sesuai aturan BPMN (misalnya penolakan jika pengganti adalah pemohon sendiri).

**Alasan:** Sesuai keputusan analis untuk C1, C2, dan C3, domain test perlu memverifikasi perhitungan durasi dan batas 5 hari serta evaluasi kombinasi kondisi pada inclusive gateway (rekan_terdampak dan pekerjaan_berjalan).

```go
func TestLeaveRequestBranchesAndCoordination(t *testing.T) {
	reqShort, err := NewRequest(rina, day(17), day(21), "5 hari kerja", now)
	if err != nil || reqShort.IsLongLeave() {
		t.Fatalf("harus <= 5 hari (bukan cuti panjang): %+v", reqShort)
	}
	reqLong, err := NewRequest(rina, day(17), day(22), "6 hari kerja", now)
	if err != nil || !reqLong.IsLongLeave() {
		t.Fatalf("harus > 5 hari (cuti panjang): %+v", reqLong)
	}
	hrd := Employee{ID: "e-maya", Name: "Maya", Role: RoleHRD}
	verified, err := reqLong.VerifyHR(hrd, now)
	if err != nil || verified.Status != StatusHRVerified {
		t.Fatalf("verifikasi HR gagal: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memastikan cuti 5 hari menghasilkan IsLongLeave() == false dan cuti 6 hari menghasilkan IsLongLeave() == true.
- Pengujian memverifikasi bahwa VerifyHR hanya menerima aktor dengan RoleHRD dan mengubah status menjadi StatusHRVerified.
- Semua pengujian unit di domain/leave_request_test.go lulus ('go test ./backend/internal/leave/domain/...').

#### S22. Perbarui unit test application service untuk seluruh alur verifikasi cuti dan pencatatan trace

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · disimpulkan · 95%

Bergantung pada: S20

Tambahkan skenario pengujian di service_test.go untuk: (1) Submit pengajuan cuti <= 5 hari dengan flag AffectedTeam dan ActiveWork; (2) VerifyHR untuk memastikan peran HRD berhasil mencatat trace LV-015 dan non-HRD ditolak; (3) AssignSubstitute untuk memastikan atasan dapat menunjuk pengganti dengan trace LV-016 serta penolakan jika pengganti adalah pemohon; (4) NotifyTeam untuk pemohon mencatat trace LV-017; (5) Handover untuk serah terima tugas dengan trace LV-018.

**Alasan:** Sesuai keputusan analis untuk C2, C4, C5, C6, dan C7, use case service test harus memverifikasi transisi status, otorisasi aktor peran, dan pencatatan riwayat trace event pada Store.

```go
func TestExtendedLeaveWorkflowService(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-maya"] = domain.Employee{ID: "e-maya", Name: "Maya HRD", Role: domain.RoleHRD}
	svc := service(store)
	longReq, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-24", Reason: "Cuti panjang",
	})
	vHR, err := svc.VerifyHR(context.Background(), "e-maya", longReq.ID)
	if err != nil || vHR.Status != domain.StatusHRVerified {
		t.Fatalf("HR verification failed: %v", err)
	}
	vSub, err := svc.AssignSubstitute(context.Background(), "e-budi", longReq.ID, "e-dimas")
	if err != nil || vSub.SubstituteID != "e-dimas" {
		t.Fatalf("Assign substitute failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi bahwa VerifyHR menghasilkan event trace LV-015 pada store.
- Pengujian memverifikasi bahwa AssignSubstitute gagal jika aktor mencoba menunjuk pemohon sendiri (ErrSelfSubstitute) dan berhasil dengan trace LV-016 jika menunjuk karyawan lain.
- Pengujian memverifikasi alur NotifyTeam (LV-017) dan Handover (LV-018) berjalan sesuai wewenang pemohon.
- Semua pengujian pada application/service_test.go lulus ('go test ./backend/internal/leave/application/...').

#### S23. Perbarui unit test form pengajuan cuti untuk opsi koordinasi cuti singkat

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · disimpulkan · 90%

Bergantung pada: S13

Perbarui leave-request-form.test.tsx untuk memverifikasi interaksi form ketika memilih checkbox rekan_terdampak (affectedTeam) dan titip pekerjaan (activeWork) saat durasi pengajuan cuti <= 5 hari, serta memastikan nilai boolean tersebut dikirimkan ke fungsi submitLeaveRequest pada API client.

**Alasan:** Sesuai keputusan analis untuk C3, pengujian unit form UI perlu memastikan interaksi pengguna pada cabang inclusive gateway cuti singkat terfasilitasi dan terkirim dengan benar.

```tsx
it("submits coordination flags when checkboxes are selected", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");
  const teamCheck = screen.queryByLabelText(/Rekan Terdampak/i);
  if (teamCheck) await user.click(teamCheck);
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({ affectedTeam: true }));
});
```

**Kriteria penerimaan:**

- Pengujian memverifikasi bahwa checkbox rekan kerja terdampak dan serah terima pekerjaan mengirimkan nilai affectedTeam dan activeWork yang tepat ke submitLeaveRequest.
- Pengujian form pengajuan cuti yang sudah ada tetap lulus.

#### S24. Perbarui HTTP handler test untuk endpoint verifikasi HR, penunjukan pengganti, notifikasi rekan, dan handover

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · disimpulkan · 95%

Bergantung pada: S20

Tambahkan pengujian integrasi HTTP handler untuk rute baru: POST /api/v1/leave-requests/{id}/verify-hr, POST /api/v1/leave-requests/{id}/substitute, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/handover. Uji keberhasilan pemanggilan dengan aktor yang berwenang (misalnya HRD untuk verify-hr, Manager untuk substitute, Pemohon untuk notify-team dan handover) serta uji skenario error (403 Forbidden untuk aktor yang tidak berwenang, 400 Bad Request untuk payload/pengganti yang tidak valid).

**Alasan:** Sesuai keputusan analis untuk C4, C5, C6, dan C7, HTTP handler test memastikan rute API mengekspos status HTTP, kode error, dan payload respon yang sesuai spesifikasi handler.

```go
func TestExtendedWorkflowEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-maya"] = domain.Employee{ID: "e-maya", Name: "Maya", Role: domain.RoleHRD}
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", validLong)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-dimas", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 when non-HR verifies, got %d", code)
	}
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-maya", `{}`)
	if code != http.StatusOK || res["data"].(map[string]any)["status"] != "HR_VERIFIED" {
		t.Fatalf("HR verification endpoint failed: %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Endpoint verify-hr mengembalikan 200 OK jika dipanggil oleh HRD ('e-maya') dan 403 Forbidden jika dipanggil oleh aktor lain.
- Endpoint substitute mengembalikan 200 OK dengan data substituteId jika dipanggil oleh manager, dan menolak penunjukan diri sendiri.
- Endpoint notify-team dan handover mengembalikan 200 OK saat dijalankan oleh pemohon dan menolak aktor asing.
- Semua pengujian pada adapter/http/handler_test.go lulus ('go test ./backend/internal/leave/adapter/http/...').

#### S25. Buat unit test komponen LeaveHRPanel

**CREATE** `frontend/features/leave/leave-hr-panel.test.tsx` · `LeaveHRPanelTest` · disimpulkan · 95%

Bergantung pada: S20

Buat file pengujian komponen LeaveHRPanel untuk memverifikasi: (1) Hanya menampilkan permohonan cuti > 5 hari berstatus 'SUBMITTED' yang belum diverifikasi HR; (2) Menampilkan pesan kosong ketika tidak ada cuti panjang yang menunggu verifikasi; (3) Memanggil fungsi verifyLeaveRequestHR dengan actorId dan request ID saat tombol 'Verifikasi Cuti' diklik; (4) Menampilkan penanganan pesan error jika panggilan API gagal.

**Alasan:** Sesuai keputusan analis untuk C4, test.ui pada panel verifikasi HRD diperlukan untuk memvalidasi rendering data dan pemanggilan API klien.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRPanel } from "./leave-hr-panel";

const reqLong: api.LeaveRequest = {
  id: "r-long", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-24T00:00:00Z",
  days: 6, reason: "Liburan panjang", status: "SUBMITTED", createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRPanel", () => {
  it("renders pending long leave requests and calls verifyLeaveRequestHR", async () => {
    const spy = vi.spyOn(api, "verifyLeaveRequestHR").mockResolvedValue({ ...reqLong, status: "HR_VERIFIED", hrVerifierId: "e-maya" });
    const onVerified = vi.fn();
    render(<LeaveHRPanel actorId="e-maya" requests={[reqLong]} onVerified={onVerified} />);

    expect(screen.getByText(/Rina · 6 hari/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Verifikasi Cuti" }));
    expect(spy).toHaveBeenCalledWith("e-maya", "r-long");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Tes memverifikasi bahwa pengajuan cuti <= 5 hari tidak ditampilkan dalam panel HRD.
- Tes memverifikasi tombol Verifikasi memanggil verifyLeaveRequestHR dan mengeksekusi callback onVerified.
- Semua pengujian unit di vitest lulus.

#### S26. Buat unit test komponen LeaveSubstitutePanel

**CREATE** `frontend/features/leave/leave-substitute-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S20

Buat file unit test untuk komponen LeaveSubstitutePanel guna menguji: (1) Permohonan cuti > 5 hari yang belum memiliki substituteId ditampilkan untuk penunjukan pengganti; (2) Dropdown pengganti tidak mengizinkan atau menolak pemilihan pemohon sendiri; (3) Pilihan karyawan pengganti yang sah memanggil assignSubstitute dari lib/api dan memicu callback onAssigned.

**Alasan:** Sesuai keputusan analis untuk C5, pengujian komponen UI panel pengganti memastikan aturan pemilihan karyawan (pengganti bukan pemohon) dan integrasi API teruji dengan baik.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveSubstitutePanel } from "./leave-substitute-panel";

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-dimas", name: "Dimas", role: "employee" },
  { id: "e-budi", name: "Budi", role: "manager" },
];

const reqLong: api.LeaveRequest = {
  id: "r-long", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-24T00:00:00Z",
  days: 6, reason: "Liburan panjang", status: "SUBMITTED", createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveSubstitutePanel", () => {
  it("assigns substitute to a different employee", async () => {
    const spy = vi.spyOn(api, "assignSubstitute").mockResolvedValue({ ...reqLong, substituteId: "e-dimas", status: "SUBSTITUTE_ASSIGNED" });
    const onAssigned = vi.fn();
    render(<LeaveSubstitutePanel actorId="e-budi" requests={[reqLong]} employees={employees} onAssigned={onAssigned} />);

    await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await userEvent.click(screen.getByRole("button", { name: /Tunjuk Pengganti/i }));
    expect(spy).toHaveBeenCalledWith("e-budi", "r-long", "e-dimas");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Tes memverifikasi pemilihan pengganti valid memanggil assignSubstitute dengan parameter yang benar.
- Tes memverifikasi pesan kesalahan muncul jika pengganti yang dipilih adalah pemohon sendiri atau form belum dipilih.
- Semua pengujian unit vitest berjalan tanpa error.

#### S27. Buat unit test komponen LeaveNotifyTeamDialog

**CREATE** `frontend/features/leave/leave-notify-team-dialog.test.tsx` · `LeaveNotifyTeamDialogTest` · disimpulkan · 95%

Bergantung pada: S20

Buat file unit test untuk komponen LeaveNotifyTeamDialog guna memverifikasi dialog konfirmasi mengabari rekan satu tim bagi karyawan pemohon cuti singkat (days <= 5). Uji pemanggilan fungsi notifyTeam dari lib/api saat tombol diklik dan pembaruan callback onNotified.

**Alasan:** Sesuai keputusan analis untuk C6, pengujian UI memastikan interaksi aksi konfirmasi 'Kabari rekan satu tim' berjalan semestinya dan menangani feedback aksi.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveNotifyTeamDialog } from "./leave-notify-team-dialog";

const reqShort: api.LeaveRequest = {
  id: "r-short", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
  days: 3, reason: "Acara", status: "SUBMITTED", createdAt: "2026-11-10T09:00:00Z", affectedTeam: true,
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveNotifyTeamDialog", () => {
  it("calls notifyTeam API when confirmation button is clicked", async () => {
    const spy = vi.spyOn(api, "notifyTeam").mockResolvedValue({ ...reqShort, status: "TEAM_NOTIFIED", notifiedTeamAt: "2026-11-10T10:00:00Z" });
    const onNotified = vi.fn();
    render(<LeaveNotifyTeamDialog actorId="e-rina" request={reqShort} onNotified={onNotified} />);

    await userEvent.click(screen.getByRole("button", { name: /Saya Sudah Mengabari Rekan Tim/i }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r-short");
    expect(onNotified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Tes memverifikasi dialog menampilkan instruksi dan durasi cuti dengan tepat.
- Tes memverifikasi klik tombol memanggil notifyTeam dan mengeksekusi onNotified setelah berhasil.
- Semua pengujian unit vitest lulus.

#### S28. Buat unit test komponen LeaveHandoverPanel

**CREATE** `frontend/features/leave/leave-handover-panel.test.tsx` · `LeaveHandoverPanelTest` · disimpulkan · 95%

Bergantung pada: S20

Buat file unit test untuk LeaveHandoverPanel untuk memastikan komponen serah terima pekerjaan bagi cuti singkat yang memiliki activeWork merender input rekan dan catatan pekerjaan, memfilter pemohon dari pilihan rekan, serta memanggil handoverLeaveRequest dengan payload yang sesuai.

**Alasan:** Sesuai keputusan analis untuk C7, pengujian UI panel serah terima tugas memvalidasi interaksi formulir dan transmisi data ke API.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverPanel } from "./leave-handover-panel";

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-dimas", name: "Dimas", role: "employee" },
];
const reqShort: api.LeaveRequest = {
  id: "r-short", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
  days: 3, reason: "Acara", status: "SUBMITTED", createdAt: "2026-11-10T09:00:00Z", activeWork: true,
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverPanel", () => {
  it("submits handover details to colleague", async () => {
    const spy = vi.spyOn(api, "handoverLeaveRequest").mockResolvedValue({ ...reqShort, handoverToId: "e-dimas", handoverNotes: "Selesaikan tiket #42", status: "HANDOVER_COMPLETED" });
    const onHandedOver = vi.fn();
    render(<LeaveHandoverPanel actorId="e-rina" request={reqShort} employees={employees} onHandedOver={onHandedOver} />);

    await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await userEvent.type(screen.getByRole("textbox"), "Selesaikan tiket #42");
    await userEvent.click(screen.getByRole("button", { name: /Titipkan Pekerjaan/i }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r-short", { handoverToId: "e-dimas", notes: "Selesaikan tiket #42" });
    expect(onHandedOver).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Tes memverifikasi pilihan dropdown tidak menyertakan pemohon sendiri ('e-rina').
- Tes memverifikasi bahwa pengiriman form tanpa catatan atau rekan ditolak dengan validasi pesan error.
- Tes memverifikasi handoverLeaveRequest dipanggil dan memicu onHandedOver.
- Semua pengujian unit vitest lulus.

#### S29. Verifikasi hak akses dan tampilan peran HRD pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · disimpulkan · 90%

Bergantung pada: S13

Verifikasi integrasi tampilan dan otorisasi role HRD di LeaveWorkspace: pastikan bahwa ketika aktor yang dipilih memiliki role 'hrd', workspace merender LeaveHRPanel dan tidak merender form pengajuan cuti karyawan (LeaveRequestForm) atau panel persetujuan manajer (LeaveReviewPanel/LeaveSubstitutePanel).

**Alasan:** Sesuai keputusan analis untuk C8, pengujian dan verifikasi workspace memastikan pemisahan lane peran BPMN berjalan konsisten dan role HRD hanya mengakses panel verifikasi cuti miliknya.

```tsx
// Evaluasi pada conditional rendering LeaveWorkspace:
// {isHRD ? (
//   <LeaveHRPanel actorId={actorId} requests={requests} onVerified={handleRequestUpdated} />
// ) : manager ? (
//   <>
//     <LeaveSubstitutePanel actorId={actorId} requests={requests} employees={employees} onAssigned={handleRequestUpdated} />
//     <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={handleRequestUpdated} />
//   </>
// ) : (
//   <LeaveRequestForm ... />
// )}
```

**Kriteria penerimaan:**

- Workspace menampilkan LeaveHRPanel secara eksklusif bagi pengguna berstatus role 'hrd'.
- Pengguna dengan peran HRD tidak melihat tombol atau form pengajuan cuti pemohon dan penunjukan pengganti/peninjauan manajer.
- Perpindahan aktor pada dropdown Masuk sebagai merender panel lane yang sesuai.

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dihitung secara otomatis oleh sistem berdasarkan tanggal mulai dan selesai pengajuan, bukan pilihan manual dari formulir antarmuka pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint atau payload API baru untuk keputusan ini karena penentuan rute cuti panjang dihitung langsung dari tanggal cuti pada saat pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S9, S10)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S21)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' merupakan exclusive gateway berbasis data (lama_cuti > 5) yang dihitung secara otomatis oleh sistem dari rentang tanggal pengajuan, bukan pilihan manual yang dipilih pengguna di antarmuka UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Kondisi percabangan dievaluasi secara otomatis oleh backend dari nilai durasi hari (lama_cuti), sehingga API tidak memerlukan parameter keputusan tambahan dari payload request.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S9, S10)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S21, S22)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S9)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S9, S10)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S13)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S11, S12)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S21, S23)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S13, S15)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S20)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S4, S5, S9)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S2, S3, S4)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S22, S24)
- `ACTIVITY_ADDED:LV-015` `test.ui`: ditangani (S25)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-016` `style.screen`: ditangani (S20)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S5, S6, S9)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S2, S3, S6)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: ditangani (S17)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S22, S24)
- `ACTIVITY_ADDED:LV-016` `test.ui`: ditangani (S26)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S18)
- `ACTIVITY_ADDED:LV-017` `style.screen`: ditangani (S20)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S10)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S5, S7)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S2, S3, S7)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: ditangani (S17)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S22, S24)
- `ACTIVITY_ADDED:LV-017` `test.ui`: ditangani (S27)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S19)
- `ACTIVITY_ADDED:LV-018` `style.screen`: ditangani (S20)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S11)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S12)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S11)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S5, S8, S9)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S2, S3, S8)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: ditangani (S17)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S22, S24)
- `ACTIVITY_ADDED:LV-018` `test.ui`: ditangani (S28)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S12)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S13)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S29)

## Asumsi

- Evaluasi percabangan 'Lebih dari 5 hari?' didasarkan pada atribut days yang sudah dihitung secara inklusif saat pengajuan cuti dibuat.
- Durasi cuti dihitung inklusif berdasarkan tanggal mulai dan tanggal selesai sesuai implementasi yang sudah ada pada domain NewRequest.
- Detail tugas-tugas lanjutan untuk alur cuti singkat ('Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan') direncanakan pada perubahan C3, C6, dan C7.
- Karyawan menentukan pilihan rekan_terdampak dan pekerjaan_berjalan saat mengajukan cuti jika durasi cuti tidak melebihi 5 hari.
- Pengguna dengan peran HRD ditandai dengan role 'hrd' pada tabel employees.
- Tugas LV-015 hanya berlaku untuk pengajuan cuti dengan lama cuti lebih dari 5 hari sesuai percabangan R1 pada diagram BPMN.
- Verifikasi HRD tidak langsung mengubah status menjadi disetujui, melainkan mencatat verifikasi untuk memenuhi prasyarat merge R2 sebelum Atasan meninjau permintaan cuti.
- Atasan memiliki akses ke daftar seluruh karyawan aktif untuk dipilih sebagai pengganti tugas.
- Tugas LV-016 dapat dijalankan secara paralel dengan verifikasi HRD pada pengajuan cuti lebih dari 5 hari.
- Aksi 'Kabari rekan satu tim' hanya dapat dilakukan oleh karyawan pemohon cuti itu sendiri.
- Kondisi 'rekan_terdampak' terpenuhi untuk cuti jangka pendek (<= 5 hari) yang memerlukan notifikasi ke rekan kerja sebelum tinjauan atasan dilakukan.
- Karyawan yang mengajukan cuti adalah pengguna yang berhak mengisi dan mengirimkan serah terima pekerjaan (LV-018).
- Kondisi inclusive gateway 'pekerjaan_berjalan' dievaluasi berdasarkan data yang dikirim saat pengajuan atau status yang relevan sehingga memerlukan langkah serah terima pekerjaan sebelum atasan melakukan review.
- Role HRD diidentifikasi menggunakan string 'hrd' pada kolom role tabel employees.
- Aplikasi tidak memiliki sistem login penuh; pemilihan peran/identitas dilakukan melalui dropdown pemilih aktor (X-Actor-Id).

## Risiko

- Jika kedua cabang R1 ('Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas') dijalankan secara paralel, status akhir sebelum berlanjut ke 'Tinjau permintaan cuti' harus mempertimbangkan apakah kedua aktivitas telah selesai (sinkronisasi join R2) atau dikelola melalui status kombinasi/pengecekan kolom non-null.
- Apakah tinjauan oleh Atasan (Tinjau permintaan cuti) boleh dilakukan sebelum kedua tugas paralel (Verifikasi oleh HRD dan Tunjuk pengganti tugas) selesai, atau mutlak harus menunggu keduanya (join gateway [R2])?
- Apakah pengajuan cuti berdurasi <= 5 hari wajib memilih setidaknya satu dari rekan_terdampak atau pekerjaan_berjalan, ataukah keduanya boleh bernilai false sehingga langsung menuju Tinjau permintaan cuti?
- Apakah tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' harus diselesaikan seluruhnya sebelum Atasan dapat melakukan persetujuan pada cuti singkat, ataukah Atasan diizinkan meninjau secara paralel? Implementasi UI saat ini mengizinkan aksi koordinasi dilakukan karyawan segera setelah pengajuan dibuat.
- Bagaimana urutan prioritas antara verifikasi HRD dan penunjukan pengganti tugas pada cuti panjang (> 5 hari) jika keduanya berada dalam parallel split? UI menampilkan kedua aksi pada masing-masing peran secara independen.
- Apakah permohonan cuti > 5 hari yang belum diverifikasi oleh HRD tetap dapat ditunjuk penggantinya oleh Atasan secara simultan (paralel split), atau penunjukan pengganti wajib menunggu verifikasi HRD selesai terlebih dahulu? Saat ini diimplementasikan secara paralel independen sesuai diagram alur BPMN.
- Pada diagram BPMN, untuk alur cuti panjang (> 5 hari) terdapat parallel split ke 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas', yang kemudian di-join pada [R2]. Diperlukan kejelasan apakah atasan boleh meninjau permohonan jika hanya salah satu dari verifikasi HRD atau pengganti yang selesai, atau wajib menunggu keduanya selesai.
- Pada diagram alur cuti singkat (<= 5 hari), jika kedua kondisi rekan_terdampak dan pekerjaan_berjalan terpenuhi (OR join di [R4]), urutan penyelesaian tugas oleh karyawan bersifat bebas; sistem saat ini mencatat status terakhir yang diperbarui.
- Kondisi balapan (race condition) pada penyelesaian tugas paralel jika dua aktor (HRD dan Atasan) melakukan pembaruan status pada saat yang bersamaan tanpa mekanisme penggabungan status yang tepat.
- Permohonan cuti singkat yang tidak membutuhkan notifikasi rekan maupun titip tugas berisiko tertahan jika guard SaveDecision mewajibkan salah satu status koordinasi.

## Temuan reviewer lain

- **medium** (S5, S9, S10): Pada percabangan R3 (inclusive OR), ada kemungkinan pengajuan cuti <= 5 hari tidak memiliki rekan_terdampak maupun pekerjaan_berjalan (keduanya false). Rencana belum mendefinisikan transisi status langsung ke 'Tinjau permintaan cuti' (atau status SUBMITTED yang tetap dapat ditinjau) saat tidak ada tugas koordinasi yang dipilih.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHRVerification`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveTeamNotification`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHandover`)
- item: a db step cannot address this checklist item (`db.schema`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- evidence: id was never given (`backend/internal/leave/domain/leave_request_test.go:17-25`)
- evidence: id was never given (`backend/internal/leave/domain/leave_request_test.go:27-46`)
- evidence: id was never given (`backend/internal/leave/domain/leave_request_test.go:101-105`)
- evidence: id was never given (`backend/internal/leave/application/service_test.go:21-33`)
- evidence: id was never given (`backend/internal/leave/application/service_test.go:49-71`)
- evidence: id was never given (`backend/internal/leave/leavetest/store.go:1-80`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestVerifyHREndpoint`)
- evidence: id was never given (`backend/internal/leave/adapter/http/handler_test.go:39-56`)
- evidence: id was never given (`backend/internal/leave/adapter/http/handler_test.go:69-96`)
- evidence: id was never given (`backend/internal/leave/adapter/http/handler_test.go:98-108`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.test.tsx:1-40`)
- item: a test step cannot address this checklist item (`test.ui`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.test.tsx:1-40`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.test.tsx:1-40`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.test.tsx:1-40`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.test.tsx:1-40`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.test.tsx:1-40`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.test.tsx:1-40`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.test.tsx:1-40`)
- evidence: id was never given (`frontend/features/leave/leave-workspace.tsx:10-49`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.test.tsx:1-40`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 16 calls · 213630 tokens · 266 s
