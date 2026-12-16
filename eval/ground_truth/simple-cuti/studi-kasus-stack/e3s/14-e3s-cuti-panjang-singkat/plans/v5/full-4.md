# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 10:35 UTC

## Ringkasan

Rencana perubahan mengimplementasikan percabangan AND-OR stack untuk pengajuan cuti. Cuti lebih dari 5 hari memerlukan penyelesaian paralel berupa verifikasi HRD dan penunjukan pengganti oleh manajer, sedangkan cuti 5 hari atau kurang memerlukan pemilihan cabang inklusif untuk pemberitahuan tim dan/atau serah terima tugas sebelum dapat ditinjau oleh atasan. Rencana telah mencakup migrasi database, model domain, use case/service, API endpoint, UI panel, serta unit test yang komprehensif di backend dan frontend.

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

- **Perlu dikonfirmasi**: Apa yang terjadi jika kedua kondisi 'rekan_terdampak' dan 'pekerjaan_berjalan' bernilai false untuk cuti berdurasi 5 hari atau kurang, apakah ada cabang default atau validasi minimal harus memilih salah satu?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD dapat disertai penolakan langsung (rejection) atau hanya berupa konfirmasi kelayakan/verifikasi dokumen sebelum ditinjau Atasan?
- **Perlu dikonfirmasi**: Bagaimana urutan penanganan status bersamaan antara 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' sebelum keduanya selesai dan dapat ditinjau oleh Atasan?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas harus diselesaikan sebelum peninjauan akhir oleh atasan (LV-002), atau boleh dilakukan secara bersamaan dengan verifikasi HRD tanpa urutan khusus selain sinkronisasi join [R2]?
- **Perlu dikonfirmasi**: Apakah aksi mengabari rekan satu tim hanya berupa konfirmasi tombol manual oleh pemohon atau mengirimkan email/pesan sistem secara otomatis?
- **Perlu dikonfirmasi**: Bagaimana kriteria pasti untuk menentukan kapan kondisi 'rekan_terdampak' bernilai true pada pengajuan cuti?
- **Perlu dikonfirmasi**: Apakah rincian tugas yang dititipkan membutuhkan daftar checklist pekerjaan terstruktur atau cukup catatan deskriptif bebas?
- **Perlu dikonfirmasi**: Apakah rekan yang dititipi pekerjaan perlu memberikan konfirmasi/persetujuan penerimaan tugas sebelum permohonan dapat lanjut ke tahap peninjauan atasan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S17 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S18 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S4, S5, S6 | S7, S8 | S17, S18 |
| Verifikasi oleh HRD · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9 | S17, S18, S19, S20, S21, S22 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S11, S16 | S18, S20, S23 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S12, S13, S16 | S18, S20, S24 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S14, S16 | S18, S20, S25 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S15, S16 | S18, S20, S26 |
| HRD · `LANE_ADDED` | S1, S2 | S4 | S7, S9 | S22 |
| Ajukan permintaan cuti · `SUCCESSOR_REMOVED` | - | S4 | - | S20 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk peran HRD, status, dan pelacakan AND-OR stack

**CREATE** `backend/migrations/000003_and_or_stack.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Perbarui constraint tabel employees untuk mengizinkan role 'hrd' dan tambahkan seed user HRD. Modifikasi CHECK constraint status pada leave_requests untuk mendukung status alur baru (misal: 'WAITING_PARALLEL', 'WAITING_INCLUSIVE', 'READY_FOR_REVIEW', 'APPROVED', 'REJECTED'). Tambahkan kolom-kolom baru pada leave_requests: block_type ('PARALLEL', 'INCLUSIVE'), hr_verified_by, hr_verified_at, substitute_id, requires_notify_team, team_notified_at, requires_handover, handover_to_id, handover_at. Tambahkan foreign key untuk hr_verified_by, substitute_id, dan handover_to_id yang merujuk ke tabel employees.

**Alasan:** Sesuai perubahan C4-C9, pengajuan cuti kini bercabang ke blok paralel (verifikasi HRD & tunjuk pengganti) jika > 5 hari atau inklusif (kabari tim & serah terima pekerjaan) jika <= 5 hari, serta pengenalan peran HRD.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti', 'hrd') ON CONFLICT (id) DO NOTHING;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check 
    CHECK (status IN ('SUBMITTED', 'WAITING_PARALLEL', 'WAITING_INCLUSIVE', 'READY_FOR_REVIEW', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN block_type TEXT CHECK (block_type IN ('PARALLEL', 'INCLUSIVE') OR block_type IS NULL),
    ADD COLUMN hr_verified_by TEXT REFERENCES employees (id),
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN substitute_assigned_at TIMESTAMPTZ,
    ADD COLUMN requires_notify_team BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN team_notified_at TIMESTAMPTZ,
    ADD COLUMN requires_handover BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN handover_to_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_at TIMESTAMPTZ;
```

**Kriteria penerimaan:**

- Migrasi 000003_and_or_stack.up.sql berhasil dieksekusi tanpa error pada PostgreSQL.
- Karyawan baru dengan peran 'hrd' dapat dimasukkan dan tersimpan.
- Kolom untuk verifikasi HRD, pengganti, notifikasi rekan, dan serah terima pekerjaan tersedia dengan foreign key yang valid.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk AND-OR stack dan peran HRD

**CREATE** `backend/migrations/000003_and_or_stack.down.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Hapus kolom-kolom baru dari leave_requests, kembalikan constraint status leave_requests ke kondisi awal ('SUBMITTED', 'APPROVED', 'REJECTED'), hapus seed data HRD, dan kembalikan constraint role employees ke ('employee', 'manager').

**Alasan:** Menyediakan skrip rollback bersih untuk migrasi versi 000003 sesuai konvensi golang-migrate.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS block_type,
    DROP COLUMN IF EXISTS hr_verified_by,
    DROP COLUMN IF EXISTS hr_verified_at,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS substitute_assigned_at,
    DROP COLUMN IF EXISTS requires_notify_team,
    DROP COLUMN IF EXISTS team_notified_at,
    DROP COLUMN IF EXISTS requires_handover,
    DROP COLUMN IF EXISTS handover_to_id,
    DROP COLUMN IF EXISTS handover_at;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003_and_or_stack.down.sql berhasil dijalankan dan mengembalikan skema database seperti semula.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Store untuk mendukung inisialisasi AND-OR stack dan mutasi tiap cabang

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Perbarui Store.Create untuk menyimpan field block_type ('PARALLEL' atau 'INCLUSIVE') serta status penanda cabang inklusif (requires_notify_team, requires_handover) sesuai kondisi pengajuan. Tambahkan method baru pada Store: VerifyByHR (LV-015), AssignSubstitute (LV-016), NotifyTeam (LV-017), dan HandoverTask (LV-018). Setiap mutasi mencatat event terkait ke leave_events dalam satu transaksi. Tambahkan pengecekan sinkronisasi (sync_all / sync_chosen): jika seluruh tugas cabang pada blok telah selesai, perbarui status pengajuan menjadi 'READY_FOR_REVIEW'. Perbarui SaveDecision agar status awal yang ditinjau adalah 'READY_FOR_REVIEW' (bukan lagi 'SUBMITTED').

**Alasan:** Sesuai alur BPMN, verifikasi HRD dan penunjukan pengganti tugas dilakukan paralel pada pengajuan > 5 hari; notifikasi tim dan serah terima pekerjaan dipilih pada pengajuan <= 5 hari. Tinjau permintaan cuti oleh Atasan hanya dapat diproses setelah cabang-cabang tersebut selesai.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, block_type, requires_notify_team, requires_handover)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
			req.BlockType, req.RequiresNotifyTeam, req.RequiresHandover,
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

func (s Store) VerifyByHR(ctx context.Context, id, hrID, trace string, verifiedAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hr_verified_by = $2, hr_verified_at = $3,
    status = CASE WHEN substitute_id IS NOT NULL THEN 'READY_FOR_REVIEW' ELSE status END
WHERE id::text = $1 AND status = 'WAITING_PARALLEL' AND hr_verified_at IS NULL`,
			id, hrID, verifiedAt)
		if err != nil || tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, hrID, trace, "HR_VERIFIED", nil)
	})
}
```

**Kriteria penerimaan:**

- Store.Create berhasil menyimpan data permintaan beserta kolom block_type dan opsi cabang inklusif.
- Store.VerifyByHR berhasil mencatat verifikator HRD dan event LV-015; jika penunjukan pengganti sudah selesai, status otomatis berubah menjadi 'READY_FOR_REVIEW'.
- Store.AssignSubstitute menolak jika pengganti adalah pemohon sendiri dan berhasil mencatat event LV-016.
- Store.NotifyTeam dan Store.HandoverTask berhasil mencatat penyelesaian cabang inklusif dan memajukan status ke 'READY_FOR_REVIEW' jika semua cabang terpilih sudah selesai.
- Store.SaveDecision hanya mengizinkan persetujuan/penolakan jika status pengajuan saat ini adalah 'READY_FOR_REVIEW'.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Perbarui domain LeaveRequest dengan dukungan AND-OR stack dan transisi cabang

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 98%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2, S3

Perbarui tipe domain `Role` untuk menambahkan `RoleHRD` ('hrd'). Tambahkan konstanta status baru (`StatusWaitingParallel`, `StatusWaitingInclusive`, `StatusReadyForReview`), konstanta trace (`TraceVerifyHR` = 'LV-015', `TraceSubstitute` = 'LV-016', `TraceNotifyTeam` = 'LV-017', `TraceHandover` = 'LV-018'), serta tipe `BlockType` ('PARALLEL', 'INCLUSIVE'). Tambahkan field baru pada `LeaveRequest`: `BlockType`, `HRVerifiedBy`, `HRVerifiedAt`, `SubstituteID`, `SubstituteAssignedAt`, `RequiresNotifyTeam`, `TeamNotifiedAt`, `RequiresHandover`, `HandoverToID`, `HandoverAt`. Perbarui fungsi `NewRequest` agar menerima parameter `rekanTerdampak` dan `pekerjaanBerjalan`. Jika `days > 5`, tetapkan `BlockType = "PARALLEL"` dan `Status = StatusWaitingParallel`. Jika `days <= 5`, validasi bahwa minimal satu dari `rekanTerdampak` atau `pekerjaanBerjalan` bernilai true (kembalikan error jika tidak ada yang dipilih), lalu set `BlockType = "INCLUSIVE"`, `Status = StatusWaitingInclusive`, `RequiresNotifyTeam = rekanTerdampak`, dan `RequiresHandover = pekerjaanBerjalan`. Tambahkan method domain: `VerifyHR(req, actor)` untuk memvalidasi aktor `RoleHRD` dan status `StatusWaitingParallel`; `AssignSubstitute(req, actor, substituteID)` untuk memvalidasi aktor `RoleManager` (atasan) dan bahwa `substituteID != req.EmployeeID`; `NotifyTeam(req, actor)` untuk pemohon; `HandoverTask(req, actor, toID)` untuk pemohon dengan validasi `toID != req.EmployeeID`. Perbarui `Decide` agar menolak peninjauan bila status bukan `StatusReadyForReview`.

**Alasan:** Sesuai alur BPMN, pengajuan > 5 hari masuk ke parallel block (Verifikasi HRD & Tunjuk pengganti) sedangkan <= 5 hari masuk inclusive block (Kabari tim dan/atau Titipkan pekerjaan). Peninjauan atasan (Tinjau permintaan cuti) hanya dapat berjalan setelah blok selesai ('READY_FOR_REVIEW').

```go
const (
	RoleHRD Role = "hrd"
	StatusWaitingParallel  Status = "WAITING_PARALLEL"
	StatusWaitingInclusive Status = "WAITING_INCLUSIVE"
	StatusReadyForReview   Status = "READY_FOR_REVIEW"
	TraceVerifyHR    = "LV-015"
	TraceSubstitute  = "LV-016"
	TraceNotifyTeam  = "LV-017"
	TraceHandover    = "LV-018"
)

func NewRequest(employee Employee, start, end time.Time, reason string, rekanTerdampak, pekerjaanBerjalan bool, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee { return LeaveRequest{}, ErrForbidden }
	if end.Before(start) { return LeaveRequest{}, ErrInvalidDates }
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays { return LeaveRequest{}, ErrTooLong }
	reason = strings.TrimSpace(reason)
	if reason == "" { return LeaveRequest{}, ErrReasonRequired }
	if len([]rune(reason)) > MaxReasonLength { return LeaveRequest{}, ErrReasonTooLong }
	status, blockType := StatusWaitingParallel, "PARALLEL"
	if days <= 5 {
		if !rekanTerdampak && !pekerjaanBerjalan { return LeaveRequest{}, errors.New("at least one task must be chosen") }
		status, blockType = StatusWaitingInclusive, "INCLUSIVE"
	}
	return LeaveRequest{
		EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end, Days: days, Reason: reason,
		Status: status, CreatedAt: now, BlockType: blockType, RequiresNotifyTeam: rekanTerdampak && days <= 5, RequiresHandover: pekerjaanBerjalan && days <= 5,
	}, nil
}
```

**Kriteria penerimaan:**

- Pengajuan cuti dengan durasi > 5 hari mendapatkan status WAITING_PARALLEL dan BlockType PARALLEL.
- Pengajuan cuti dengan durasi <= 5 hari mendapatkan status WAITING_INCLUSIVE, BlockType INCLUSIVE, dan minimal satu opsi antara rekanTerdampak atau pekerjaanBerjalan bernilai true.
- RoleHRD ('hrd') diakui di level domain dan fungsi Decide menolak pengajuan yang belum berstatus READY_FOR_REVIEW.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Perbarui Service Application dengan usecase percabangan AND-OR dan method penyelesaian cabang

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 96%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2, S3

Perbarui struct `SubmitInput` untuk menambahkan `RekanTerdampak bool` dan `PekerjaanBerjalan bool`. Perbarui interface `Store` dengan method baru: `VerifyByHR(ctx, id, hrID, trace, now)`, `AssignSubstitute(ctx, id, subID, actorID, trace, now)`, `NotifyTeam(ctx, id, actorID, trace, now)`, dan `HandoverTask(ctx, id, toID, actorID, trace, now)`. Perbarui method `Submit` agar mempassing flag `rekan_terdampak` dan `pekerjaan_berjalan` ke `domain.NewRequest`. Tambahkan method-method use case pada `Service`: `VerifyHR(ctx context.Context, actorID, requestID string)` untuk memeriksa role HRD sebelum memanggil `Store.VerifyByHR`; `AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string)` untuk memeriksa atasan dan memanggil `Store.AssignSubstitute`; `NotifyTeam(ctx context.Context, actorID, requestID string)` untuk pemohon cuti memanggil `Store.NotifyTeam`; serta `HandoverTask(ctx context.Context, actorID, requestID, toID string)` untuk memproses penyerahan tugas ke rekan.

**Alasan:** Application service mengoordinasikan interaksi antara domain rules, validasi aktor, dan persistence store untuk setiap cabang dari stack AND-OR.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

func (s Service) VerifyHR(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHRD { return domain.ErrForbidden }
	return s.Store.VerifyByHR(ctx, requestID, actor.ID, domain.TraceVerifyHR, s.Now())
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, subID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleManager { return domain.ErrForbidden }
	return s.Store.AssignSubstitute(ctx, requestID, subID, actor.ID, domain.TraceSubstitute, s.Now())
}
```

**Kriteria penerimaan:**

- Method Submit memvalidasi tanggal, membangun request domain dengan status cabang yang sesuai, dan memanggil Store.Create.
- Method VerifyHR menolak aktor non-HRD dengan ErrForbidden.
- Method AssignSubstitute menolak aktor non-Manager dengan ErrForbidden.
- Method NotifyTeam dan HandoverTask mengeksekusi aksi use case dan mencatat event dengan trace LV-017 dan LV-018.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan rute HTTP dan handler baru untuk penyelesaian cabang AND-OR

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S4, S5

Pada `Handler.Register`, daftarkan endpoint baru: `POST /api/v1/leave-requests/{id}/verify-hr` ke `h.verifyHR`, `POST /api/v1/leave-requests/{id}/substitute` ke `h.assignSubstitute`, `POST /api/v1/leave-requests/{id}/notify-team` ke `h.notifyTeam`, dan `POST /api/v1/leave-requests/{id}/handover` ke `h.handoverTask`. Implementasikan fungsi masing-masing handler untuk mem-parsing path param `{id}`, me-decode JSON payload (misal: struct `{ SubstituteID string }` untuk substitute dan `{ HandoverToID string }` untuk handover), memanggil service application terkait dengan menyertakan `actor(r)`, dan mengembalikan respons HTTP StatusOK / StatusNoContent atau memanggil `fail(w, r, err)`. Perbarui mapping error pada `fail` untuk menangani status HTTP yang tepat saat aturan bisnis dilanggar.

**Alasan:** Setiap user task baru pada diagram proses BPMN memerlukan endpoint HTTP yang dapat dipanggil oleh klien antarmuka.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hr", h.verifyHR)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handoverTask)
}

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	if err := h.Service.VerifyHR(r.Context(), actor(r), r.PathValue("id")); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": "ok"})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hr merespons 200 OK saat dipanggil HRD dan 403 Forbidden bila bukan HRD.
- Endpoint POST /api/v1/leave-requests/{id}/substitute menerima substituteId dan merespons 200 OK bila valid.
- Endpoint POST /api/v1/leave-requests/{id}/notify-team dan /handover merespons sesuai validasi aktor.
- Request submit menerima field rekanTerdampak dan pekerjaanBerjalan.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui klien API frontend untuk role HRD dan endpoint cabang AND-OR

**MODIFY** `frontend/lib/api.ts` · `LeaveRequestInput` · disimpulkan · 98%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S4, S5

Perbarui tipe `Role` dengan menambahkan nilai `'hrd'`. Perluas antarmuka `LeaveRequestInput` agar menyertakan opsi `rekanTerdampak?: boolean` dan `pekerjaanBerjalan?: boolean`. Tambahkan field-field status dan pelacakan pada antarmuka `LeaveRequest` (`blockType`, `hrVerifiedAt`, `substituteId`, `requiresNotifyTeam`, `teamNotifiedAt`, `requiresHandover`, `handoverToId`). Tambahkan fungsi API klien: `verifyLeaveRequestHR(actorId: string, id: string): Promise<void>`, `assignSubstitute(actorId: string, id: string, substituteId: string): Promise<void>`, `notifyTeam(actorId: string, id: string): Promise<void>`, dan `handoverTask(actorId: string, id: string, handoverToId: string): Promise<void>`.

**Alasan:** Klien frontend membutuhkan tipe definisi yang mutakhir dan fungsi API pembantu untuk memanggil endpoint cabang proses baru yang ditambahkan pada backend.

```typescript
export type Role = 'employee' | 'manager' | 'hrd';

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  rekanTerdampak?: boolean;
  pekerjaanBerjalan?: boolean;
}

export function verifyLeaveRequestHR(actorId: string, id: string): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${id}/verify-hr`, actorId, { method: 'POST', body: '{}' });
}

export function assignSubstitute(actorId: string, id: string, substituteId: string): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${id}/substitute`, actorId, { method: 'POST', body: JSON.stringify({ substituteId }) });
}

export function notifyTeam(actorId: string, id: string): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${id}/notify-team`, actorId, { method: 'POST', body: '{}' });
}

export function handoverTask(actorId: string, id: string, handoverToId: string): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${id}/handover`, actorId, { method: 'POST', body: JSON.stringify({ handoverToId }) });
}
```

**Kriteria penerimaan:**

- Tipe Role mencakup 'hrd'.
- LeaveRequestInput mendukung pengiriman flag rekanTerdampak dan pekerjaanBerjalan.
- Fungsi verifyLeaveRequestHR, assignSubstitute, notifyTeam, dan handoverTask berhasil memanggil endpoint API terkait dengan metode POST dan header X-Actor-Id.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Sediakan kontrol pemilihan cabang inklusif pada formulir pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S6, S7

Perbarui komponen LeaveRequestForm agar menghitung durasi hari secara reaktif ketika tanggal mulai dan selesai dipilih. Jika durasi cuti <= 5 hari, tampilkan kontrol checkbox untuk memilih apakah rekan terdampak (rekan_terdampak) dan/atau pekerjaan sedang berjalan (pekerjaan_berjalan). Saat tombol ajukan diklik untuk cuti <= 5 hari, validasi bahwa minimal satu dari kedua opsi tersebut harus dipilih; jika tidak ada yang dipilih, tampilkan pesan error validasi tanpa memanggil API. Sertakan nilai boolean rekanTerdampak dan pekerjaanBerjalan ke dalam pemanggilan fungsi submitLeaveRequest.

**Alasan:** Sesuai keputusan analis pada C3 (ui.outcome) dan C4 (ui.choice), saat pengajuan cuti berdurasi <= 5 hari, pemohon menentukan cabang koordinasi tim yang harus dijalankan sebelum permohonan dapat ditinjau oleh atasan.

```tsx
const days = (startDate && endDate && endDate >= startDate)
  ? Math.floor((new Date(endDate).getTime() - new Date(startDate).getTime()) / (1000 * 60 * 60 * 24)) + 1
  : 0;
const [rekanTerdampak, setRekanTerdampak] = useState(false);
const [pekerjaanBerjalan, setPekerjaanBerjalan] = useState(false);

// saat submit:
if (days > 0 && days <= 5 && !rekanTerdampak && !pekerjaanBerjalan) {
  setError("Pilih minimal satu: kabari rekan kerja atau titipkan pekerjaan.");
  return;
}
const created = await submitLeaveRequest(actorId, {
  startDate, endDate, reason, rekanTerdampak, pekerjaanBerjalan
});
```

**Kriteria penerimaan:**

- Checkbox koordinasi rekan tim dan pekerjaan berjalan hanya muncul jika durasi cuti <= 5 hari.
- Pengajuan cuti <= 5 hari gagal disubmit dan menampilkan pesan validasi jika kedua checkbox tidak dicentang.
- submitLeaveRequest mengirimkan payload dengan flag rekanTerdampak dan pekerjaanBerjalan yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S9. Integrasikan peran HRD, navigasi panel stack AND-OR, dan pelacakan progres di workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S6, S7

Perbarui LeaveWorkspace untuk: (1) mendeteksi peran 'hrd' pada pemilih aktor dan menampilkan komponen LeaveHRVerificationPanel; (2) menampilkan kontrol aksi bagi pemohon cuti yang memiliki permintaan berstatus WAITING_INCLUSIVE berupa LeaveNotifyTeamCard jika requiresNotifyTeam aktif dan belum selesai, serta LeaveHandoverPanel jika requiresHandover aktif dan belum selesai; (3) merender LeaveSubstituteForm untuk peran manager jika terdapat pengajuan WAITING_PARALLEL yang belum ditetapkan penggantinya; dan (4) memperbarui LeaveReviewPanel untuk meninjau permintaan berstatus READY_FOR_REVIEW serta menampilkan indikator progres cabang pada pengajuan yang sedang menunggu penyelesaian stack AND-OR.

**Alasan:** Mengimplementasikan keputusan analis C4 [ui.progress], C8 [ui.screen], dan C9 [ui.navigation] agar workspace mengenali peran HRD dan memandu setiap aktor menyelesaikan tugas pada stack AND-OR.

```tsx
const isHrd = actor?.role === "hrd";
const isManager = actor?.role === "manager";

const pendingInclusive = requests.find(
  (r) => r.employeeId === actorId && r.status === "WAITING_INCLUSIVE"
);

// Pada render sections:
{isHrd && <LeaveHRVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />}
{isManager && (
  <>
    <LeaveSubstituteForm actorId={actorId} requests={requests} employees={employees} onAssigned={reload} />
    <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
  </>
)}
{pendingInclusive?.requiresNotifyTeam && !pendingInclusive.teamNotifiedAt && (
  <LeaveNotifyTeamCard actorId={actorId} request={pendingInclusive} onDone={reload} />
)}
{pendingInclusive?.requiresHandover && !pendingInclusive.handoverAt && (
  <LeaveHandoverPanel actorId={actorId} request={pendingInclusive} colleagues={employees} onDone={reload} />
)}
```

**Kriteria penerimaan:**

- Aktor dengan peran 'hrd' melihat panel verifikasi HRD dan dapat memproses verifikasi.
- Pemohon dengan cuti WAITING_INCLUSIVE melihat kartu 'Kabari rekan' dan/atau 'Titipkan pekerjaan' sesuai cabang yang dipilih saat submit.
- Manager melihat formulir penunjukan pengganti tugas untuk cuti berstatus WAITING_PARALLEL.
- LeaveReviewPanel hanya menampilkan pengajuan cuti yang telah berstatus READY_FOR_REVIEW.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Perbarui kamus status cuti dengan status blok AND-OR

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui mapping STATUS_LABEL pada frontend/features/leave/status.ts untuk memetakan status WAITING_PARALLEL, WAITING_INCLUSIVE, dan READY_FOR_REVIEW ke dalam label bahasa Indonesia yang ramah pengguna.

**Alasan:** Sesuai keputusan analis pada C5, C7, dan C8 [ui.status_label] agar label status baru dapat ditampilkan secara konsisten di seluruh antarmuka daftar dan rincian cuti.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  WAITING_PARALLEL: "Menunggu HRD & Pengganti",
  WAITING_INCLUSIVE: "Menunggu Koordinasi Tim",
  READY_FOR_REVIEW: "Siap Ditinjau Atasan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki teks terjemahan untuk status WAITING_PARALLEL, WAITING_INCLUSIVE, dan READY_FOR_REVIEW.
- Tidak terjadi TypeScript error saat mengakses STATUS_LABEL dengan tipe LeaveStatus baru.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Buat komponen panel verifikasi cuti untuk HRD

**CREATE** `frontend/features/leave/leave-hr-verification-panel.tsx` · `LeaveHRVerificationPanel` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen LeaveHRVerificationPanel yang menampilkan daftar permintaan cuti berstatus 'WAITING_PARALLEL' yang belum diverifikasi HRD (hrVerifiedAt bernilai null). Sediakan tombol aksi 'Verifikasi Cuti' yang memanggil API verifyLeaveRequestHR(actorId, request.id) dan memperbarui daftar setelah selesai verifikasi.

**Alasan:** Mewadahi user task baru 'Verifikasi oleh HRD' (LV-015) bagi aktor dengan peran HRD sesuai keputusan C5 [ui.screen].

```tsx
import { useState } from "react";
import { verifyLeaveRequestHR, LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRVerificationPanel({ actorId, requests, onVerified }: Props) {
  const [busyId, setBusyId] = useState<string | null>(null);
  const waiting = requests.filter((r) => r.status === "WAITING_PARALLEL" && !r.hrVerifiedAt);

  async function handleVerify(id: string) {
    setBusyId(id);
    try {
      await verifyLeaveRequestHR(actorId, id);
      onVerified();
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="leave-card leave-hr-panel">
      <h2>Verifikasi HRD</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti menunggu verifikasi HRD.</p>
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

- Hanya menampilkan permohonan berstatus WAITING_PARALLEL yang belum diverifikasi HRD.
- Mengklik tombol 'Verifikasi Cuti' memanggil verifyLeaveRequestHR dengan ID permohonan dan actorId yang aktif, kemudian memanggil callback onVerified.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/app/globals.css:1-40` (exemplar)

#### S12. Buat komponen formulir penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/leave-substitute-form.tsx` · `LeaveSubstituteForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen LeaveSubstituteForm yang memfasilitasi atasan (manager) untuk memilih dan menetapkan karyawan pengganti tugas bagi permohonan cuti > 5 hari yang berstatus WAITING_PARALLEL dan belum memiliki substituteId. Dropdown daftar pengganti wajib mengecualikan karyawan pemohon cuti itu sendiri.

**Alasan:** Mewadahi user task baru 'Tunjuk pengganti tugas' (LV-016) sesuai spesifikasi diagram dan catatan BPMN serta keputusan analis C6 [ui.screen].

```tsx
import { useState } from "react";
import { assignSubstitute, Employee, LeaveRequest } from "@/lib/api";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onAssigned: () => void;
}

export function LeaveSubstituteForm({ actorId, requests, employees, onAssigned }: Props) {
  const [substituteId, setSubstituteId] = useState("");
  const [busy, setBusy] = useState(false);
  const unassigned = requests.filter((r) => r.status === "WAITING_PARALLEL" && !r.substituteId);
  if (unassigned.length === 0) return null;
  const target = unassigned[0];
  const candidates = employees.filter((e) => e.id !== target.employeeId && e.role === "employee");

  async function handleAssign(e: React.FormEvent) {
    e.preventDefault();
    if (!substituteId) return;
    setBusy(true);
    try {
      await assignSubstitute(actorId, target.id, substituteId);
      onAssigned();
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card leave-substitute-form" onSubmit={handleAssign}>
      <h2>Tunjuk Pengganti Tugas</h2>
      <p>Pengajuan: <strong>{target.employeeName}</strong> ({target.days} hari)</p>
      <label className="leave-substitute-label">
        Karyawan Pengganti
        <select value={substituteId} required onChange={(e) => setSubstituteId(e.target.value)}>
          <option value="">-- Pilih Pengganti --</option>
          {candidates.map((c) => (<option key={c.id} value={c.id}>{c.name}</option>))}
        </select>
      </label>
      <button type="submit" disabled={busy || !substituteId}>{busy ? "Menyimpan..." : "Tetapkan Pengganti"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir hanya tampil jika ada permohonan berstatus WAITING_PARALLEL tanpa substituteId.
- Karyawan pemohon tidak muncul dalam opsi pilihan dropdown pengganti tugas.
- Mengirimkan formulir memanggil assignSubstitute dan memicu callback onAssigned.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Tampilkan informasi karyawan pengganti tugas pada tabel daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui tabel pada frontend/features/leave/leave-list.tsx dengan menambahkan kolom 'Pengganti' untuk menampilkan nama atau ID karyawan yang ditunjuk sebagai pengganti tugas.

**Alasan:** Sesuai keputusan analis pada C6 [ui.status_label] agar karyawan dan manajer dapat melihat pengganti yang ditugaskan.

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
      <td>{r.substituteId || "—"}</td>
      <td><span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span></td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Kolom header 'Pengganti' muncul di tabel LeaveList.
- Baris cuti menampilkan ID/nama pengganti jika ada, atau tanda hubung '—' jika belum ada pengganti.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S14. Buat kartu antarmuka user task kabari rekan satu tim

**CREATE** `frontend/features/leave/leave-notify-team-card.tsx` · `LeaveNotifyTeamCard` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen LeaveNotifyTeamCard bagi pemohon untuk menyelesaikan tugas user task 'Kabari rekan satu tim' (LV-017) pada cuti yang memerlukan koordinasi tim. Menyediakan tombol konfirmasi yang memanggil fungsi API notifyTeam.

**Alasan:** Mewadahi aktivitas LV-017 sesuai alur BPMN dan keputusan C7 [ui.screen].

```tsx
import { useState } from "react";
import { notifyTeam, LeaveRequest } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  onDone: () => void;
}

export function LeaveNotifyTeamCard({ actorId, request, onDone }: Props) {
  const [busy, setBusy] = useState(false);
  async function handleNotify() {
    setBusy(true);
    try {
      await notifyTeam(actorId, request.id);
      onDone();
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="leave-card leave-notify-card">
      <h3>Kabari Rekan Satu Tim</h3>
      <p>Pengajuan cuti Anda ({request.days} hari) memerlukan konfirmasi bahwa Anda telah memberi tahu rekan satu tim.</p>
      <button type="button" disabled={busy} onClick={handleNotify}>
        {busy ? "Memproses..." : "Saya Sudah Mengabari Tim"}
      </button>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan pesan konfirmasi user task kabari rekan.
- Mengklik tombol memanggil notifyTeam dengan actorId dan request.id yang tepat, lalu menjalankan callback onDone.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Buat panel pendelegasian pekerjaan berjalan ke rekan

**CREATE** `frontend/features/leave/leave-handover-panel.tsx` · `LeaveHandoverPanel` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen LeaveHandoverPanel bagi karyawan pemohon untuk memilih rekan kerja penerima titipan pekerjaan pada permintaan cuti yang memerlukan serah terima tugas. Opsi dropdown rekan kerja mengecualikan aktor pemohon sendiri.

**Alasan:** Mewadahi aktivitas user task 'Titipkan pekerjaan ke rekan' (LV-018) sesuai keputusan C8 [ui.screen].

```tsx
import { useState } from "react";
import { handoverTask, Employee, LeaveRequest } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  colleagues: Employee[];
  onDone: () => void;
}

export function LeaveHandoverPanel({ actorId, request, colleagues, onDone }: Props) {
  const [targetId, setTargetId] = useState("");
  const [busy, setBusy] = useState(false);
  const available = colleagues.filter((c) => c.id !== actorId);

  async function handleHandover(e: React.FormEvent) {
    e.preventDefault();
    if (!targetId) return;
    setBusy(true);
    try {
      await handoverTask(actorId, request.id, targetId);
      onDone();
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card leave-handover-form" onSubmit={handleHandover}>
      <h3>Titipkan Pekerjaan ke Rekan</h3>
      <label className="leave-handover-label">
        Pilih Rekan Penerima Pekerjaan
        <select value={targetId} required onChange={(e) => setTargetId(e.target.value)}>
          <option value="">-- Pilih Rekan --</option>
          {available.map((c) => (<option key={c.id} value={c.id}>{c.name}</option>))}
        </select>
      </label>
      <button type="submit" disabled={busy || !targetId}>{busy ? "Menyimpan..." : "Serahkan Tugas"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Pemohon tidak muncul dalam opsi dropdown penerima delegasi tugas.
- Mengirimkan formulir memanggil handoverTask dan memicu callback onDone.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S16. Tambahkan gaya CSS untuk form serah terima, kartu tim, panel pengganti, dan verifikasi HRD

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S10, S11, S12, S13, S14, S15

Perbarui frontend/features/leave/leave.css dengan menambahkan styling untuk seluruh layar/komponen aktivitas baru: panel verifikasi HRD (.leave-hr-panel), formulir penunjukan pengganti tugas (.leave-substitute-form, .leave-substitute-label), kartu notifikasi rekan tim (.leave-notify-card), dan form serah terima pekerjaan (.leave-handover-form, .leave-handover-label, .leave-inclusive-options), serta badge penanda progres cabang dengan memanfaatkan design tokens pada globals.css.

**Alasan:** Memenuhi checklist style.screen untuk seluruh aktivitas baru C5 (LV-015 Verifikasi oleh HRD), C6 (LV-016 Tunjuk pengganti tugas), C7 (LV-017 Kabari rekan satu tim), dan C8 (LV-018 Titipkan pekerjaan ke rekan) menggunakan token dan tata letak yang konsisten.

```css
.leave-hr-panel,
.leave-substitute-form,
.leave-notify-card,
.leave-handover-form {
  margin-bottom: var(--space);
}

.leave-substitute-label,
.leave-handover-label {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 12px 0 16px;
  font-size: 0.875rem;
  font-weight: 500;
}

.leave-inclusive-options {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
  padding: 12px;
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-progress-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  font-size: 0.75rem;
  border-radius: 9999px;
  font-weight: 600;
}
.leave-progress-badge--done {
  background: var(--color-approved-bg);
  color: var(--color-approved);
}
.leave-progress-badge--pending {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Komponen panel HRD, formulir penunjukan pengganti, kartu kabari tim, dan panel serah terima tertata rapi mengikuti variabel jarak (--space), warna, dan radius yang ada.
- Kelas styling .leave-hr-panel, .leave-substitute-form, .leave-notify-card, dan .leave-handover-form terdefinisi dengan baik tanpa konflik visual.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S17. Uji inisialisasi NewRequest untuk percabangan AND-OR durasi cuti dan kombinasi inklusif

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Perbarui pemanggilan domain.NewRequest yang ada dengan menyertakan argumen rekanTerdampak dan pekerjaanBerjalan. Tambahkan pengujian cabang durasi > 5 hari (menghasilkan BlockType PARALLEL dan StatusWaitingParallel) serta durasi <= 5 hari (menghasilkan BlockType INCLUSIVE dan StatusWaitingInclusive). Tambahkan pengujian kombinasi inklusif: hanya rekan, hanya titip pekerjaan, keduanya aktif, serta error jika keduanya kosong.

**Alasan:** Memastikan logika gateway XOR ('Lebih dari 5 hari?') dan inklusif OR pada domain LeaveRequest terverifikasi pada level entity domain sesuai aturan bisnis baru.

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	// <= 5 hari, inclusive
	got, err := NewRequest(rina, day(17), day(19), "Acara keluarga", true, false, now)
	if err != nil || got.BlockType != "INCLUSIVE" || got.Status != StatusWaitingInclusive || !got.RequiresNotifyTeam {
		t.Fatalf("want inclusive request, got %+v (err: %v)", got, err)
	}
	// > 5 hari (6 hari), parallel
	longReq, err := NewRequest(rina, day(17), day(22), "Cuti panjang", false, false, now)
	if err != nil || longReq.BlockType != "PARALLEL" || longReq.Status != StatusWaitingParallel {
		t.Fatalf("want parallel request, got %+v (err: %v)", longReq, err)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan dengan durasi > 5 hari menghasilkan block_type PARALLEL dan status WAITING_PARALLEL.
- Pengajuan dengan durasi <= 5 hari tanpa memilih salah satu cabang inklusif menghasilkan error validasi.
- Pengajuan dengan durasi <= 5 hari dan salah satu atau kedua opsi terpilih menghasilkan block_type INCLUSIVE dan status WAITING_INCLUSIVE.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S18. Perbarui unit test Service untuk transisi cabang dan eksekusi use case AND-OR

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S16

Perbarui TestSubmitStoresTheRequestWithItsTrace agar payload SubmitInput memuat opsi rekanTerdampak/pekerjaanBerjalan. Tambahkan unit test Service baru: TestVerifyHR (memeriksa izin peran HRD dan penolakan untuk peran non-HRD), TestAssignSubstitute (memvalidasi atasan yang menugaskan karyawan lain, bukan pemohon), TestNotifyTeam (konfirmasi tim oleh pemohon), dan TestHandoverTask (serah terima delegasi tugas ke rekan kerja). Uji pula transisi status ke READY_FOR_REVIEW saat semua cabang selesai.

**Alasan:** Setiap use case baru pada layer aplikasi harus diuji alur suksesnya, otorisasi perannya, serta pencatatan audit log trace-nya (LV-015, LV-016, LV-017, LV-018).

```go
func TestVerifyHRFlow(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-23", Reason: "Libur panjang"})
	err := svc.VerifyHR(context.Background(), "e-budi", created.ID)
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("manager should not verify HR, got %v", err)
	}
	err = svc.VerifyHR(context.Background(), "e-siti", created.ID)
	if err != nil {
		t.Fatalf("unexpected HR verify error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Aktor non-HRD gagal melakukan VerifyHR dengan ErrForbidden.
- Aktor atasan tidak dapat menunjuk pemohon cuti sendiri sebagai substitute.
- Trace LV-015, LV-016, LV-017, dan LV-018 tercatat sesuai use case yang dieksekusi.
- Status berubah menjadi READY_FOR_REVIEW hanya setelah seluruh cabang prasyarat selesai.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S19. Perbarui test double in-memory Store untuk mendukung mutasi cabang AND-OR

**MODIFY** `backend/internal/leave/leavetest/store.go` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Perbarui mock Store di leavetest untuk mendukung penambahan role HRD pada People (e-siti), serta implementasi method VerifyByHR, AssignSubstitute, NotifyTeam, dan HandoverTask sesuai interface baru pada application/service.go. Pastikan status LeaveRequest di-update menjadi StatusReadyForReview saat semua cabang selesai pada blok masing-masing.

**Alasan:** Semua pengujian service_test dan handler_test menggunakan leavetest.Store. Perubahan interface Store memerlukan implementasi pada mock test double agar unit test dapat terkompilasi dan menguji alur cabang secara lengkap.

```go
func (s *Store) VerifyByHR(_ context.Context, id, hrID, trace string, verifiedAt time.Time) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.HRVerifiedBy, r.HRVerifiedAt = hrID, &verifiedAt
	if r.SubstituteID != "" { r.Status = domain.StatusReadyForReview }
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

**Kriteria penerimaan:**

- leavetest.Store mengimplementasikan interface Store dari application layer tanpa error kompilasi.
- Method VerifyByHR, AssignSubstitute, NotifyTeam, dan HandoverTask memperbarui status request dan mencatat log event yang sesuai.

**Bukti:**

- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S20. Perbarui HTTP handler tests untuk rute baru AND-OR dan alur review

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S16

Sesuaikan TestSubmitThenApprove: pengajuan cuti tidak bisa langsung disetujui (approve) sebelum melewati cabang peninjauan (AND-OR stack). Daftarkan skenario uji HTTP endpoint baru: POST /verify-hr, POST /substitute, POST /notify-team, dan POST /handover. Verifikasi status HTTP 403 Forbidden ketika aktor salah peran atau bukan pemohon, serta status HTTP 200/204 untuk kasus sukses.

**Alasan:** Karena alur C10 menghapus transisi langsung dari submit ke review, handler test yang lama akan gagal kecuali langkah-langkah cabang diselesaikan terlebih dahulu. Endpoint-endpoint baru juga membutuhkan pengujian HTTP.

```go
func TestSubmitThenCompleteStackThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// Submit cuti 2 hari dengan rekan_terdampak
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-17","endDate":"2026-11-18","reason":"Izin","rekanTerdampak":true}`)
	id := body["data"].(map[string]any)["id"].(string)
	// Approve langsung harus gagal karena status WAITING_INCLUSIVE
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusConflict { t.Fatalf("direct approve should conflict, got %d", code) }
	// Selesaikan task kabari tim
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-team", "e-rina", `{}`)
	// Sekarang approve berhasil
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK { t.Fatalf("approve after stack complete: want 200, got %d", code) }
}
```

**Kriteria penerimaan:**

- Panggilan approve sebelum stack AND-OR selesai mengembalikan HTTP 409 Conflict.
- Endpoint /verify-hr mengembalikan 403 Forbidden untuk pemanggil non-HRD.
- Endpoint /substitute, /notify-team, dan /handover merespons sesuai validasi aktor dan payload.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S21. Uji tampilan checkbox koordinasi tim pada formulir pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Perbarui unit test LeaveRequestForm untuk menguji tampilan opsi inklusif (rekan_terdampak dan pekerjaan_berjalan) saat tanggal yang dipilih menghasilkan durasi cuti <= 5 hari. Verifikasi bahwa form menampilkan pesan validasi jika pengguna tidak memilih minimal salah satu checkbox pada cuti <= 5 hari, serta mengirimkan payload yang sesuai saat di-submit.

**Alasan:** Sesuai keputusan C4 UI checklist, form pengajuan cuti kini menampilkan pilihan cabang inklusif dan memvalidasinya sebelum memanggil API.

```tsx
it("requires at least one inclusive option for leave <= 5 days", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  await fill("2026-11-17", "2026-11-18", "Acara singkat");
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu: kabari rekan kerja atau titipkan pekerjaan.");
  expect(submit).not.toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Form menampilkan opsi pilihan cabang jika durasi cuti <= 5 hari.
- Form menolak submit jika tidak ada opsi cabang inklusif yang dipilih untuk cuti <= 5 hari.
- Payload submitLeaveRequest menyertakan rekanTerdampak dan pekerjaanBerjalan.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S22. Perbarui unit test LeaveReviewPanel untuk status READY_FOR_REVIEW

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Perbarui LeaveReviewPanel test agar data pengajuan yang siap ditinjau menggunakan status baru 'READY_FOR_REVIEW' (bukan lagi 'SUBMITTED' mentah yang masih menunggu stack AND-OR), serta memverifikasi panel tetap menolak pengajuan milik manajer sendiri.

**Alasan:** Sesuai alur baru, pengajuan cuti hanya bisa ditinjau oleh atasan setelah berstatus READY_FOR_REVIEW (semua cabang AND-OR telah selesai).

```tsx
const base: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara keluarga",
  status: "READY_FOR_REVIEW",
  createdAt: "2026-11-10T09:00:00Z",
};
```

**Kriteria penerimaan:**

- LeaveReviewPanel merender pengajuan dengan status READY_FOR_REVIEW.
- Pengajuan dengan status SUBMITTED, WAITING_PARALLEL, atau WAITING_INCLUSIVE tidak ditampilkan pada panel review atasan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S23. Buat unit test komponen LeaveHRVerificationPanel untuk verifikasi HRD

**CREATE** `frontend/features/leave/leave-hr-verification-panel.test.tsx` · `LeaveHRVerificationPanelTest` · disimpulkan · 95%

Bergantung pada: S16

Buat unit test untuk komponen LeaveHRVerificationPanel yang memverifikasi bahwa panel menampilkan daftar permintaan berstatus WAITING_PARALLEL yang belum diverifikasi HRD, menyembunyikan permintaan yang sudah diverifikasi, serta memanggil verifyLeaveRequestHR dengan id pengajuan dan actorId yang tepat saat tombol diklik.

**Alasan:** Mendukung penambahan user task baru 'Verifikasi oleh HRD' (C5) dan checklist test.ui.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRVerificationPanel } from "./leave-hr-verification-panel";

describe("LeaveHRVerificationPanel", () => {
  it("renders unverified requests and calls api on click", async () => {
    const spy = vi.spyOn(api, "verifyLeaveRequestHR").mockResolvedValue({ data: "ok" });
    const req = { id: "r1", employeeName: "Rina", days: 7, status: "WAITING_PARALLEL", hrVerifiedAt: null } as any;
    render(<LeaveHRVerificationPanel actorId="e-siti" requests={[req]} onVerified={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Verifikasi Cuti" }));
    expect(spy).toHaveBeenCalledWith("e-siti", "r1");
  });
});
```

**Kriteria penerimaan:**

- Panel merender permintaan berstatus WAITING_PARALLEL dengan hrVerifiedAt bernilai null.
- Klik tombol verifikasi memanggil API verifyLeaveRequestHR dengan parameter yang benar.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S24. Buat unit test komponen LeaveSubstituteForm penunjukan pengganti tugas

**CREATE** `frontend/features/leave/leave-substitute-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S16

Buat unit test untuk komponen LeaveSubstituteForm guna memastikan kandidat pengganti tugas memfilter pemohon (karyawan pemohon tidak muncul dalam dropdown pilihan), serta memastikan submit formulir memanggil assignSubstitute dengan target id dan substitute id yang dipilih.

**Alasan:** Mendukung user task 'Tunjuk pengganti tugas' (C6) dengan catatan aturan bisnis bahwa pengganti tugas bukan pemohon cuti.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveSubstituteForm } from "./leave-substitute-form";

describe("LeaveSubstituteForm", () => {
  it("excludes requester from candidates and submits chosen substitute", async () => {
    const spy = vi.spyOn(api, "assignSubstitute").mockResolvedValue({ data: "ok" });
    const req = [{ id: "r1", employeeId: "e-rina", employeeName: "Rina", days: 6, status: "WAITING_PARALLEL", substituteId: null }] as any;
    const emps = [{ id: "e-rina", name: "Rina", role: "employee" }, { id: "e-dimas", name: "Dimas", role: "employee" }] as any;
    render(<LeaveSubstituteForm actorId="e-budi" requests={req} employees={emps} onAssigned={vi.fn()} />);
    expect(screen.queryByText("Rina")).toBeInTheDocument(); // as title
    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await userEvent.click(screen.getByRole("button", { name: "Tetapkan Pengganti" }));
    expect(spy).toHaveBeenCalledWith("e-budi", "r1", "e-dimas");
  });
});
```

**Kriteria penerimaan:**

- Dropdown pilihan tidak memuat nama pemohon cuti.
- Pemanggilan API assignSubstitute mengirim actorId, request ID, dan substitute ID yang dipilih.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S25. Buat unit test komponen LeaveNotifyTeamCard konfirmasi tim

**CREATE** `frontend/features/leave/leave-notify-team-card.test.tsx` · disimpulkan · 95%

Bergantung pada: S16

Buat unit test untuk komponen LeaveNotifyTeamCard guna memastikan teks informasi ditampilkan dan klik tombol memanggil fungsi API notifyTeam dengan request ID dan actorId yang sesuai.

**Alasan:** Mendukung penambahan user task 'Kabari rekan satu tim' (C7) sesuai checklist test.ui.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveNotifyTeamCard } from "./leave-notify-team-card";

describe("LeaveNotifyTeamCard", () => {
  it("calls notifyTeam API when clicked", async () => {
    const spy = vi.spyOn(api, "notifyTeam").mockResolvedValue({ data: "ok" });
    const req = { id: "r1", days: 3 } as any;
    render(<LeaveNotifyTeamCard actorId="e-rina" request={req} onDone={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Saya Sudah Mengabari Tim" }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r1");
  });
});
```

**Kriteria penerimaan:**

- Komponen merender tombol konfirmasi dengan benar.
- Klik tombol memanggil API notifyTeam.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S26. Buat unit test komponen LeaveHandoverPanel delegasi tugas

**CREATE** `frontend/features/leave/leave-handover-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S16

Buat unit test untuk LeaveHandoverPanel guna memastikan dropdown penerima delegasi tugas tidak menyertakan pemohon sendiri, dan saat formulir dikirimkan memanggil API handoverTask dengan ID target rekan yang dipilih.

**Alasan:** Mendukung pengujian UI untuk user task 'Titipkan pekerjaan ke rekan' (C8) sesuai checklist test.ui.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverPanel } from "./leave-handover-panel";

describe("LeaveHandoverPanel", () => {
  it("excludes current actor from options and calls handoverTask", async () => {
    const spy = vi.spyOn(api, "handoverTask").mockResolvedValue({ data: "ok" });
    const req = { id: "r1", days: 3 } as any;
    const colleagues = [{ id: "e-rina", name: "Rina" }, { id: "e-dimas", name: "Dimas" }] as any;
    render(<LeaveHandoverPanel actorId="e-rina" request={req} colleagues={colleagues} onDone={vi.fn()} />);
    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await userEvent.click(screen.getByRole("button", { name: "Serahkan Tugas" }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "e-dimas");
  });
});
```

**Kriteria penerimaan:**

- Daftar pilihan rekan kerja tidak menampilkan diri pemohon.
- Formulir memicu pemanggilan API handoverTask dengan parameter penerima tugas yang benar.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem dari lama hari cuti yang dihitung (lama_cuti > 5), bukan merupakan pilihan manual pengguna di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' bukan input endpoint API melainkan evaluasi kondisi data durasi cuti pada backend.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S17)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem berdasarkan tanggal mulai dan selesai (lama_cuti), bukan dipilih secara manual oleh pengguna di UI form.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Keputusan percabangan dihitung otomatis di backend berdasarkan kalkulasi lama hari cuti dari data tanggal yang dikirim, sehingga tidak memerlukan payload opsi keputusan tersendiri di API submit.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S18)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S7)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S17, S18)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S1, S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.client`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S17, S18, S21)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.ui`: ditangani (S21)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.record_chosen`: ditangani (S1, S2, S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S1, S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S17)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S1, S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S17, S19)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.existing`: ditangani (S18, S19, S20, S22)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S18, S20)
- `ACTIVITY_ADDED:LV-015` `test.ui`: ditangani (S23)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-016` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S18, S20)
- `ACTIVITY_ADDED:LV-016` `test.ui`: ditangani (S24)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-017` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S18, S20)
- `ACTIVITY_ADDED:LV-017` `test.ui`: ditangani (S25)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S9, S15)
- `ACTIVITY_ADDED:LV-018` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S18, S20)
- `ACTIVITY_ADDED:LV-018` `test.ui`: ditangani (S26)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S9)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S22)

## Asumsi

- Perhitungan lama_cuti mengacu pada atribut days yang sudah dihitung secara inklusif pada pembuatan permintaan cuti.
- Perhitungan lama_cuti dihitung secara inklusif (kedua ujung dihitung) sesuai aturan pada formulir dan domain model (days = end - start + 1).
- Karyawan dapat memilih satu atau kedua kondisi (rekan_terdampak dan pekerjaan_berjalan) secara bersamaan saat mengajukan cuti berdurasi 5 hari atau kurang.
- Jika lama cuti <= 5 hari, pemohon menentukan kondisi rekan_terdampak dan pekerjaan_berjalan langsung saat pengajuan permintaan cuti.
- Nilai trace baru akan dicatat pada leave_events untuk setiap langkah baru yang diselesaikan dalam stack.
- Pengguna dengan peran HRD ditandai dengan role 'hrd' pada data tabel employees.
- Status cuti yang masuk ke cabang paralel cuti panjang (> 5 hari) akan membutuhkan konfirmasi verifikasi HRD sebelum dapat dilanjutkan ke persetujuan Atasan.
- Daftar karyawan untuk dipilih sebagai pengganti dapat diperoleh dari endpoint GET /api/v1/employees yang sudah ada.
- Aktor yang berhak menunjuk pengganti tugas adalah atasan (role 'manager').
- Aksi 'Kabari rekan satu tim' dilakukan secara eksplisit oleh karyawan pemohon melalui antarmuka web untuk menandai bahwa tim telah diberi tahu.
- Kondisi inclusive gateway 'rekan_terdampak' telah ditentukan saat pengajuan atau dievaluasi dari data pengajuan cuti singkat.
- Karyawan hanya melakukan titip pekerjaan ke rekan jika kondisi cabang inclusive 'pekerjaan_berjalan' bernilai true.
- Rekan yang dititipkan pekerjaan dipilih dari daftar karyawan aktif yang bukan merupakan pemohon sendiri.
- Peran HRD direpresentasikan dengan string 'hrd' pada kolom role tabel employees.
- Aplikasi demo menentukan lane/otorisasi berdasarkan pemilihan aktor pengguna di antarmuka (X-Actor-Id).

## Risiko

- Jika pada blok inklusif kedua opsi (rekan_terdampak dan pekerjaan_berjalan) bernilai false, alur memerlukan penanganan apakah langsung beralih ke READY_FOR_REVIEW atau mewajibkan minimal satu opsi dipilih.
- BPMN tidak mendefinisikan batas waktu (timeout/SLA) jika salah satu cabang pada parallel block (HRD atau Pengganti tugas) tidak pernah diselesaikan oleh aktor terkait.
- BPMN tidak membatasi apakah seorang karyawan pengganti tugas atau penerima titipan pekerjaan boleh ditunjuk untuk beberapa permohonan cuti yang bertabrakan di tanggal yang sama.
- Apakah batas waktu pengabaran tim dan serah terima tugas memiliki batasan hari tertentu atau tetap menggantung sampai karyawan mengonfirmasinya di UI?
- Jika batas waktu koordinasi tim (kabari rekan/serah terima tugas) tidak didefinisikan dalam BPMN, permintaan cuti dapat menggantung dalam status WAITING_INCLUSIVE tanpa tenggat kadaluarsa.
- Potensi race condition saat dua cabang paralel diselesaikan hampir bersamaan jika transaksi database tidak mengunci baris permintaan cuti saat mengecek penyelesaian semua cabang untuk transisi ke READY_FOR_REVIEW.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.Register`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/leavetest/store.go::Store`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 16 calls · 203413 tokens · 284 s
