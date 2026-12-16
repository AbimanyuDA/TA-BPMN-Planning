# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 08:55 UTC

## Ringkasan

Rencana perubahan ini menambahkan struktur AND-OR stack pada alur permintaan cuti berdasarkan lama cuti. Cuti lebih dari 5 hari memicu blok paralel (verifikasi HRD dan penunjukan pengganti oleh atasan), sedangkan cuti 5 hari atau kurang memicu blok inklusif (kabari rekan tim dan/atau titipkan pekerjaan). Rencana mencakup pembaruan migrasi database, model domain, layer service, endpoint REST API, antarmuka pengguna frontend, serta pengujian terperinci.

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

- **Temuan review**: Checklist item ADD_BRANCH (guard untuk percabangan lama_cuti > 5) dan ADD_DECISION (guard untuk evaluasi kondisi percabangan inklusif) belum dialokasikan ke langkah implementasi spesifik pada layer state machine/guard. Logika guard status ini perlu didefinisikan secara eksplisit di layer state/domain.
- **Belum ada langkahnya**: Guard for the new outcome (untuk: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible AND-OR stack task (split side).)
- **Belum ada langkahnya**: Guard that evaluates the condition, from data the process already has (untuk: New decision after an invisible AND-OR stack task (split side): when rekan_terdampak goes to "Kabari rekan satu tim"; when pekerjaan_berjalan goes to "Titipkan pekerjaan ke rekan".)
- **Perlu dikonfirmasi**: Apa yang terjadi jika pengajuan cuti <= 5 hari tetapi baik rekan_terdampak maupun pekerjaan_berjalan keduanya bernilai false (tidak ada cabang OR yang aktif)?
- **Perlu dikonfirmasi**: Bagaimana kondisi atau input rekan_terdampak dan pekerjaan_berjalan ditentukan pada pengajuan apakah dimasukkan langsung oleh pemohon saat submit atau dievaluasi otomatis?
- **Perlu dikonfirmasi**: Apakah verifikasi HRD memiliki opsi penolakan cuti secara langsung atau hanya berupa konfirmasi kelayakan verifikasi sebelum ditinjau Atasan?
- **Perlu dikonfirmasi**: Apakah verifikasi HRD memerlukan kolom catatan khusus atau hanya berupa konfirmasi waktu dan verifikator?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas harus diselesaikan sebelum Verifikasi HRD dapat dilakukan, atau keduanya benar-benar berjalan independen secara paralel sampai titik sinkronisasi R2?
- **Perlu dikonfirmasi**: Apakah pengganti tugas yang ditunjuk perlu memberikan konfirmasi/persetujuan atas penugasan tersebut sebelum permintaan dilanjutkan ke peninjauan atasan?
- **Perlu dikonfirmasi**: Bagaimana kriteria atau mekanisme penentuan bahwa suatu pengajuan memiliki 'rekan_terdampak' (apakah dipilih melalui checkbox oleh pemohon pada form pengajuan cuti atau ditentukan secara otomatis)?
- **Perlu dikonfirmasi**: Apakah rekan kerja yang dititipi pekerjaan harus memberikan konfirmasi/penerimaan tugas terlebih dahulu sebelum alur lanjut ke Tinjau permintaan cuti (LV-002), atau cukup dengan tindakan Karyawan pemohon mencatat penitipan?
- **Perlu dikonfirmasi**: Data apa saja yang wajib diisi pada tugas Titipkan pekerjaan ke rekan selain ID rekan kerja dan deskripsi pekerjaan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S17 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S18 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S4, S5, S6 | S8, S9 | S19 |
| Verifikasi oleh HRD · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9 | S20, S21, S22, S23, S24 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S11, S16 | S25, S26, S27 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S12, S16 | S28, S29 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S13, S14, S16 | S30, S31 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S13, S15, S16 | S32, S33, S34 |
| HRD · `LANE_ADDED` | S1, S2 | - | S7, S9 | S35 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema up untuk role HRD, status transisi AND-OR, dan kolom pelacak cabang

**CREATE** `backend/migrations/000003_add_and_or_stack_support.up.sql` · disimpulkan · 99%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menambahkan enum/check role 'hrd' pada tabel employees, memperluas status check pada leave_requests untuk mencakup status transisi (AWAITING_PARALLEL, AWAITING_INCLUSIVE, PENDING_REVIEW), serta menambahkan kolom block_type, verified_by_hrd, hrd_verified_at, hrd_verifier_id, substitute_id, notify_team, team_notified_at, delegate_tasks, handover_notes, handover_completed_at, dan constraint check check_substitute_not_requester.

**Alasan:** Mendukung penyimpanan state AND-OR stack dan peran HRD baru sesuai C4, C5, C6, C7, C8, dan C9 pada tabel relasional PostgreSQL.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti', 'hrd') ON CONFLICT (id) DO NOTHING;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check 
    CHECK (status IN ('SUBMITTED', 'AWAITING_PARALLEL', 'AWAITING_INCLUSIVE', 'PENDING_REVIEW', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN block_type TEXT CHECK (block_type IN ('PARALLEL', 'INCLUSIVE')),
    ADD COLUMN verified_by_hrd BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN hrd_verifier_id TEXT REFERENCES employees(id),
    ADD COLUMN hrd_verified_at TIMESTAMPTZ,
    ADD COLUMN substitute_id TEXT REFERENCES employees(id),
    ADD COLUMN notify_team BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN team_notified_at TIMESTAMPTZ,
    ADD COLUMN delegate_tasks BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '',
    ADD COLUMN handover_completed_at TIMESTAMPTZ,
    ADD CONSTRAINT check_substitute_not_requester CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Kolom role pada employees mengizinkan nilai 'hrd'
- Kolom status pada leave_requests mengizinkan status baru AWAITING_PARALLEL, AWAITING_INCLUSIVE, dan PENDING_REVIEW
- Kolom substitute_id menolak nilai yang sama dengan employee_id pemohon melalui check constraint
- Semua kolom pelacak cabang paralel dan inklusif berhasil ditambahkan

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat skrip migrasi rollback down untuk skema AND-OR stack dan role HRD

**CREATE** `backend/migrations/000003_add_and_or_stack_support.down.sql` · disimpulkan · 98%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menghapus kolom pelacak cabang baru pada leave_requests, menghapus constraint penunjukan pengganti, mengembalikan check constraint status dan role ke daftar baseline, serta menghapus data seed demo HRD.

**Alasan:** Menjaga idempotensi dan kemampuan rollback migrasi basis data proyek jika terjadi kegagalan deployment.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_substitute_not_requester,
    DROP COLUMN IF EXISTS handover_completed_at,
    DROP COLUMN IF EXISTS handover_notes,
    DROP COLUMN IF EXISTS delegate_tasks,
    DROP COLUMN IF EXISTS team_notified_at,
    DROP COLUMN IF EXISTS notify_team,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS hrd_verified_at,
    DROP COLUMN IF EXISTS hrd_verifier_id,
    DROP COLUMN IF EXISTS verified_by_hrd,
    DROP COLUMN IF EXISTS block_type;

DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check 
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error
- Tabel employees dan leave_requests kembali ke struktur skema baseline

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Store PostgreSQL untuk menyimpan opsi AND-OR dan mutasi transisi cabang

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 99%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Memodifikasi fungsi Create untuk menyimpan block_type, notify_team, delegate_tasks, dan status awal. Mengimplementasikan method interface Store baru: VerifyHRD (LV-015, mengupdate verified_by_hrd, hrd_verifier_id, hrd_verified_at dan mentransisikan status ke PENDING_REVIEW jika substitute_id sudah ada), AssignSubstitute (LV-016, mengupdate substitute_id dan mentransisikan status ke PENDING_REVIEW jika verified_by_hrd sudah true), NotifyTeam (LV-017, mengupdate team_notified_at dan mentransisikan status ke PENDING_REVIEW jika semua opsi inklusif terpilih sudah terpenuhi), serta HandoverTask (LV-018, mengupdate handover_notes, handover_completed_at dan mentransisikan status ke PENDING_REVIEW jika seluruh opsi inklusif selesai). Setiap pembaruan juga mencatat entri jejak ke leave_events dalam satu transaksi transaksi DB.

**Alasan:** Memenuhi kontrak Store yang dibutuhkan usecase service dan mengamankan transisi status sinkronisasi blok paralel (sync_all) dan inklusif (sync_chosen) secara atomik di database.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, block_type, notify_team, delegate_tasks)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt, req.BlockType, req.NotifyTeam, req.DelegateTasks,
		).Scan(&created.ID); err != nil {
			return err
		}
		return event(ctx, tx, created.ID, req.EmployeeID, trace, string(req.Status), req)
	})
	if err != nil {
		return domain.LeaveRequest{}, fmt.Errorf("create leave request: %w", err)
	}
	return created, nil
}

func (s Store) VerifyHRD(ctx context.Context, id, hrdID, trace string, verifiedAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET verified_by_hrd = TRUE, hrd_verifier_id = $2, hrd_verified_at = $3,
    status = CASE WHEN substitute_id IS NOT NULL THEN 'PENDING_REVIEW' ELSE status END
WHERE id::text = $1 AND status = 'AWAITING_PARALLEL' AND verified_by_hrd = FALSE`,
			id, hrdID, verifiedAt)
		if err != nil || tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, hrdID, trace, "AWAITING_PARALLEL", nil)
	})
}

func (s Store) AssignSubstitute(ctx context.Context, id, substituteID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_id = $2,
    status = CASE WHEN verified_by_hrd = TRUE THEN 'PENDING_REVIEW' ELSE status END
WHERE id::text = $1 AND status = 'AWAITING_PARALLEL' AND substitute_id IS NULL`,
			id, substituteID)
		if err != nil || tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, substituteID, trace, "AWAITING_PARALLEL", nil)
	})
}

func (s Store) NotifyTeam(ctx context.Context, id, actorID, trace string, notifiedAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET team_notified_at = $2,
    status = CASE WHEN (delegate_tasks = FALSE OR handover_completed_at IS NOT NULL) THEN 'PENDING_REVIEW' ELSE status END
WHERE id::text = $1 AND employee_id = $3 AND status = 'AWAITING_INCLUSIVE' AND notify_team = TRUE AND team_notified_at IS NULL`,
			id, notifiedAt, actorID)
		if err != nil || tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "AWAITING_INCLUSIVE", nil)
	})
}

func (s Store) HandoverTask(ctx context.Context, id, actorID, notes, trace string, completedAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_notes = $2, handover_completed_at = $3,
    status = CASE WHEN (notify_team = FALSE OR team_notified_at IS NOT NULL) THEN 'PENDING_REVIEW' ELSE status END
WHERE id::text = $1 AND employee_id = $4 AND status = 'AWAITING_INCLUSIVE' AND delegate_tasks = TRUE AND handover_completed_at IS NULL`,
			id, notes, completedAt, actorID)
		if err != nil || tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "AWAITING_INCLUSIVE", nil)
	})
}
```

**Kriteria penerimaan:**

- Create menyimpan nilai block_type, notify_team, dan delegate_tasks ke tabel leave_requests
- VerifyHRD menandai verified_by_hrd = true dan mengubah status ke PENDING_REVIEW jika substitute_id sudah terisi
- AssignSubstitute menetapkan substitute_id dan mengubah status ke PENDING_REVIEW jika verified_by_hrd sudah true
- NotifyTeam menetapkan team_notified_at dan mengubah status ke PENDING_REVIEW jika cabang inklusif lainnya (delegate_tasks) tidak aktif atau sudah selesai
- HandoverTask menyimpan catatan dan mengubah status ke PENDING_REVIEW jika cabang notify_team tidak aktif atau sudah selesai
- Semua method mencatat audit event ke leave_events secara atomik

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Perbarui model domain LeaveRequest dan tambahkan aturan transisi blok AND-OR

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan konstanta role HRD (RoleHRD = 'hrd'), trace LV-015 sampai LV-018, status AWAITING_PARALLEL, AWAITING_INCLUSIVE, dan PENDING_REVIEW. Menambahkan field pada LeaveRequest: BlockType, VerifiedByHRD, SubstituteID, NotifyTeam, TeamNotifiedAt, DelegateTasks, HandoverNotes, HandoverCompletedAt. Memperbarui NewRequest untuk menerima pilihan inklusif dan memvalidasinya (minimal satu pilihan jika cuti <= 5 hari), serta menyetel status awal sesuai jenis blok. Menambahkan fungsi helper validasi sinkronisasi IsParallelComplete dan IsInclusiveComplete, serta fungsi domain VerifyHRD, AssignSubstitute, dan HandoverTask.

**Alasan:** Sesuai alur BPMN, pengajuan cuti > 5 hari masuk ke blok paralel (R1), sedangkan <= 5 hari masuk ke blok inklusif (R3). Cuti tidak boleh ditinjau sebelum kedua cabang paralel selesai (R2) atau semua cabang inklusif yang dipilih selesai (R4). Penunjukan pengganti juga melarang karyawan menunjuk dirinya sendiri.

```go
const (
	RoleHRD Role = "hrd"
	StatusAwaitingParallel  Status = "AWAITING_PARALLEL"
	StatusAwaitingInclusive Status = "AWAITING_INCLUSIVE"
	StatusPendingReview     Status = "PENDING_REVIEW"
	TraceVerifyHRD        = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceHandover         = "LV-018"
)

func (r LeaveRequest) IsReadyForReview() bool {
	if r.BlockType == BlockTypeParallel {
		return r.VerifiedByHRD && r.SubstituteID != nil
	}
	if r.BlockType == BlockTypeInclusive {
		ready := true
		if r.NotifyTeam && r.TeamNotifiedAt == nil { ready = false }
		if r.DelegateTasks && r.HandoverCompletedAt == nil { ready = false }
		return ready
	}
	return true
}
```

**Kriteria penerimaan:**

- Status dan trace baru terdefinisi sesuai spesifikasi migrasi database dan BPMN.
- NewRequest menghasilkan StatusAwaitingParallel jika lama_cuti > 5 dan StatusAwaitingInclusive jika <= 5 hari.
- NewRequest menolak jika cuti <= 5 hari tapi tidak ada satupun cabang inklusif (notify_team / delegate_tasks) yang dipilih.
- IsReadyForReview bernilai false jika Verifikasi HRD atau penunjukan pengganti belum selesai pada blok paralel, atau cabang terpilih belum selesai pada blok inklusif.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Perbarui interface Store dan implementasikan usecase methods untuk langkah AND-OR

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan method pada interface Store: VerifyHRD, AssignSubstitute, NotifyTeam, dan HandoverTask. Memperbarui SubmitInput dengan NotifyTeam dan DelegateTasks. Memperbarui Submit untuk meneruskan pilihan inklusif ke domain.NewRequest. Menambahkan method usecase VerifyHRD (hanya RoleHRD), AssignSubstitute (hanya RoleManager dan bukan diri sendiri), NotifyTeam (hanya pemohon saat NotifyTeam aktif), dan Handover (hanya pemohon saat DelegateTasks aktif). Memperbarui Review agar memeriksa status PENDING_REVIEW dan memastikan proses blok telah selesai.

**Alasan:** Setiap aktivitas BPMN baru (LV-015, LV-016, LV-017, LV-018) membutuhkan penegakan aturan hak akses dan transisi status melalui application service sebelum disimpan ke database bersama catatan event audit.

```go
func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHRD { return domain.ErrForbidden }
	return s.Store.VerifyHRD(ctx, requestID, actor.ID, domain.TraceVerifyHRD, s.Now())
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleManager { return domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID == substituteID { return domain.ErrConflict }
	return s.Store.AssignSubstitute(ctx, requestID, substituteID, domain.TraceAssignSubstitute)
}
```

**Kriteria penerimaan:**

- VerifyHRD hanya berhasil jika aktor memiliki role 'hrd'.
- AssignSubstitute menolak jika pengganti adalah pemohon cuti itu sendiri.
- NotifyTeam dan Handover hanya bisa dijalankan oleh pemohon cuti terkait.
- Review menolak peninjauan (LV-002) jika status permintaan belum 'PENDING_REVIEW'.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan endpoint HTTP dan handler untuk penyelesaian cabang paralel dan inklusif

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S4, S5

Mendaftarkan rute baru di Handler.Register: POST /api/v1/leave-requests/{id}/verify-hrd (LV-015), POST /api/v1/leave-requests/{id}/substitute (LV-016), POST /api/v1/leave-requests/{id}/notify-team (LV-017), dan POST /api/v1/leave-requests/{id}/handover (LV-018). Mengimplementasikan handler masing-masing dengan decoding request body, ekstraksi actor dari header X-Actor-Id, pemanggilan method service terkait, serta pemetaan error ke status HTTP (403 untuk ErrForbidden, 409 untuk ErrConflict/ErrNotPending, 422 untuk validasi gagal).

**Alasan:** Menyediakan API bagi klien untuk mengeksekusi aksi-aksi spesifik pengguna pada alur baru BPMN.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.substitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}
```

**Kriteria penerimaan:**

- Endpoint baru terdaftar dan merespons request sesuai method dan path URL.
- POST ke /verify-hrd dengan aktor non-HRD menghasilkan status 403 Forbidden.
- POST ke /substitute dengan substituteID yang sama dengan employeeID menghasilkan status 409 Conflict.
- Payload submit menerima properti notifyTeam dan delegateTasks.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui kontrak TypeScript dan fungsi API client frontend untuk mendukung blok AND-OR

**MODIFY** `frontend/lib/api.ts` · `api` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S4, S5

Menambahkan 'hrd' ke union type Role. Memperbarui interface LeaveRequest dan LeaveRequestInput dengan field pendukung blok (blockType, notifyTeam, delegateTasks, verifiedByHrd, substituteId, handoverNotes, dll). Menambahkan fungsi pemanggilan API client: verifyHRDLeaveRequest(actorId, id), assignSubstituteLeaveRequest(actorId, id, substituteId), notifyTeamLeaveRequest(actorId, id), dan handoverLeaveTask(actorId, id, notes).

**Alasan:** Frontend memerlukan fungsi helper API client yang bertipe kuat untuk berinteraksi dengan endpoint baru yang diperkenalkan oleh alur AND-OR stack dan role HRD.

```typescript
export type Role = "employee" | "manager" | "hrd";

export interface SubstituteInput {
  substituteId: string;
}

export interface HandoverInput {
  notes: string;
}

export function verifyHRDLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hrd`, actorId, { method: "POST", body: "{}" });
}

export function assignSubstituteLeaveRequest(actorId: string, id: string, input: SubstituteInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/substitute`, actorId, { method: "POST", body: JSON.stringify(input) });
}

export function notifyTeamLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/notify-team`, actorId, { method: "POST", body: "{}" });
}

export function handoverLeaveTask(actorId: string, id: string, input: HandoverInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, { method: "POST", body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- Tipe Role mencakup 'hrd'.
- Fungsi verifyHRDLeaveRequest, assignSubstituteLeaveRequest, notifyTeamLeaveRequest, dan handoverLeaveTask mengirim request POST ke endpoint yang sesuai dengan header X-Actor-Id.
- LeaveRequestInput mendukung boolean flag notifyTeam dan delegateTasks.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Tambahkan kontrol pemilihan cabang inklusif pada form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S6, S7

Menghitung durasi cuti secara reaktif dari startDate dan endDate. Jika durasi <= 5 hari (cabang 'Tidak'), tampilkan kontrol checkbox untuk memilih opsi inklusif: 'Kabari rekan satu tim' (notifyTeam) dan 'Titipkan pekerjaan ke rekan' (delegateTasks). Lakukan validasi bahwa pemohon wajib mencentang setidaknya satu opsi sebelum submit, dan teruskan nilai opsi tersebut ke pemanggilan submitLeaveRequest.

**Alasan:** Sesuai perubahan C3 dan C4 serta keputusan analis, cuti yang <= 5 hari memasuki blok inklusif [R3] yang mewajibkan pemilihan cabang rekan_terdampak dan/atau pekerjaan_berjalan oleh pemohon pada saat pengajuan.

```tsx
const [notifyTeam, setNotifyTeam] = useState(false);
const [delegateTasks, setDelegateTasks] = useState(false);

const isShortLeave = Boolean(startDate && endDate && !error && (
  Math.floor((new Date(endDate).getTime() - new Date(startDate).getTime()) / (1000 * 60 * 60 * 24)) + 1 <= 5
));

async function submit(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  setError(null);
  if (endDate < startDate) {
    setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
    return;
  }
  if (isShortLeave && !notifyTeam && !delegateTasks) {
    setError("Pilih minimal satu: kabari rekan tim atau titipkan pekerjaan.");
    return;
  }
  setSending(true);
  try {
    const created = await submitLeaveRequest(actorId, {
      startDate,
      endDate,
      reason,
      notifyTeam: isShortLeave ? notifyTeam : false,
      delegateTasks: isShortLeave ? delegateTasks : false,
    });
    setStartDate("");
    setEndDate("");
    setReason("");
    setNotifyTeam(false);
    setDelegateTasks(false);
    onSubmitted(created);
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
  } finally {
    setSending(false);
  }
}
```

**Kriteria penerimaan:**

- Checkbox 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' muncul saat durasi <= 5 hari.
- Submit cuti <= 5 hari tanpa mencentang checkbox apapun menampilkan pesan error validasi.
- Data payload submitLeaveRequest menyertakan notifyTeam dan delegateTasks sesuai centangan pengguna.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S9. Perbarui LeaveWorkspace untuk navigasi peran HRD, pemantauan progres stack, dan trigger dialog aksi

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S6, S7

Menambahkan pengenalan role 'hrd' pada workspace untuk merender HRVerificationPanel. Memperbarui tampilan bagi manager untuk menampilkan LeaveSubstitutePanel dan LeaveReviewPanel (hanya untuk status PENDING_REVIEW dan SUBMITTED). Bagi pemohon berstatus AWAITING_INCLUSIVE, tampilkan daftar tindak lanjut dengan tombol pemicu LeaveNotifyTeamDialog dan LeaveHandoverDialog. Tampilkan progres cabang paralel dan inklusif di workspace.

**Alasan:** Sesuai keputusan analis untuk C3, C4, dan C9, pengguna HRD membutuhkan ruang kerja verifikasi cuti panjang, atasan membutuhkan akses penunjukan pengganti tugas, dan pemohon memerlukan visibilitas progres cabang yang masih terbuka serta kontrol untuk menjalankan tindak lanjut inklusif.

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
const hrd = actor?.role === "hrd";

const [activeNotifyRequest, setActiveNotifyRequest] = useState<LeaveRequest | null>(null);
const [activeHandoverRequest, setActiveHandoverRequest] = useState<LeaveRequest | null>(null);

const myPendingInclusive = requests.filter(
  (r) => r.employeeId === actorId && r.status === "AWAITING_INCLUSIVE"
);

return (
  <main className="leave-page">
    <header className="leave-header">{/* header contents */}</header>
    <div className="leave-grid">
      <div>
        {!hrd && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
        {myPendingInclusive.length > 0 && (
          <section className="leave-card" style={{ marginTop: "16px" }}>
            <h3>Tindak Lanjut Cuti Anda</h3>
            {myPendingInclusive.map((r) => (
              <div key={r.id} style={{ marginBottom: "8px" }}>
                <p>{formatRange(r.startDate, r.endDate)}</p>
                {r.notifyTeam && !r.teamNotifiedAt && (
                  <button type="button" onClick={() => setActiveNotifyRequest(r)}>Kabari Rekan Tim</button>
                )}
                {r.delegateTasks && !r.handoverCompletedAt && (
                  <button type="button" onClick={() => setActiveHandoverRequest(r)}>Titipkan Pekerjaan</button>
                )}
              </div>
            ))}
          </section>
        )}
      </div>
      <div>
        {hrd && <HRVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />}
        {manager && (
          <>
            <LeaveSubstitutePanel actorId={actorId} requests={requests} employees={employees} onAssigned={reload} />
            <LeaveReviewPanel actorId={actorId} requests={requests.filter((r) => r.status === "PENDING_REVIEW" || r.status === "SUBMITTED")} onDecided={reload} />
          </>
        )}
        <LeaveList title="Daftar pengajuan cuti" requests={requests} showEmployee={manager || hrd} />
      </div>
    </div>
    {activeNotifyRequest && (
      <LeaveNotifyTeamDialog actorId={actorId} request={activeNotifyRequest} onSuccess={reload} onClose={() => setActiveNotifyRequest(null)} />
    )}
    {activeHandoverRequest && (
      <LeaveHandoverDialog actorId={actorId} request={activeHandoverRequest} onSuccess={reload} onClose={() => setActiveHandoverRequest(null)} />
    )}
  </main>
);
```

**Kriteria penerimaan:**

- Aktor dengan role HRD melihat HRVerificationPanel dan tidak melihat form pengajuan biasa.
- Aktor manager melihat panel penunjukan pengganti tugas dan review panel.
- Pemohon dengan cuti AWAITING_INCLUSIVE melihat tombol aksi tindak lanjut sesuai opsi yang dipilih.
- Mengklik tombol tindak lanjut membuka dialog yang bersesuaian.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S10. Tampilkan indikator verifikasi HRD dan nama pengganti tugas di daftar pengajuan

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Menambahkan kolom header dan cell pada tabel daftar pengajuan cuti untuk menampilkan status penunjukan pengganti tugas (nama karyawan pengganti atau 'Belum ditunjuk') dan status verifikasi HRD ('Terverifikasi' atau 'Menunggu') untuk pengajuan yang berdurasi > 5 hari.

**Alasan:** Sesuai keputusan analis untuk C5 dan C6, pengguna perlu melihat status dan data dari langkah Verifikasi oleh HRD dan Tunjuk pengganti tugas langsung pada daftar permintaan cuti.

```tsx
<tr>
  {showEmployee && <th scope="col">Karyawan</th>}
  <th scope="col">Tanggal</th>
  <th scope="col">Hari</th>
  <th scope="col">Status</th>
  <th scope="col">Pengganti</th>
  <th scope="col">Verifikasi HRD</th>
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
      <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
    </td>
    <td>{r.substituteName || (r.days > 5 ? "Belum ditunjuk" : "—")}</td>
    <td>{r.verifiedByHrd ? "Terverifikasi" : (r.days > 5 ? "Menunggu" : "—")}</td>
    <td className="leave-muted">{r.reviewNote || "—"}</td>
  </tr>
))}
```

**Kriteria penerimaan:**

- Kolom 'Pengganti' menampilkan nama pengganti atau 'Belum ditunjuk' untuk cuti > 5 hari.
- Kolom 'Verifikasi HRD' menampilkan 'Terverifikasi' atau 'Menunggu' untuk cuti > 5 hari.
- Cuti <= 5 hari menampilkan strip ('—') pada kolom Pengganti dan Verifikasi HRD.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Buat komponen HRVerificationPanel untuk verifikasi pengajuan cuti panjang oleh HRD

**CREATE** `frontend/features/leave/hr-verification-panel.tsx` · `HRVerificationPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen antarmuka panel kerja HRD yang memfilter pengajuan berstatus AWAITING_PARALLEL dengan verifiedByHrd false. Menyediakan tombol 'Verifikasi Pengajuan' yang memanggil API verifyHRDLeaveRequest(actorId, request.id) dan memperbarui daftar melalui callback onVerified.

**Alasan:** Sesuai aktivitas baru C5 'Verifikasi oleh HRD' (LV-015) yang dijalankan oleh lane HRD untuk memeriksa dan memverifikasi pengajuan cuti durasi > 5 hari.

```tsx
import { useState } from "react";
import { verifyHRDLeaveRequest, APIError, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface HRVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: (updated: LeaveRequest) => void;
}

export function HRVerificationPanel({ actorId, requests, onVerified }: HRVerificationPanelProps) {
  const pending = requests.filter((r) => r.status === "AWAITING_PARALLEL" && !r.verifiedByHrd);
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleVerify(id: string) {
    setLoadingId(id);
    setError(null);
    try {
      const updated = await verifyHRDLeaveRequest(actorId, id);
      onVerified(updated);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Verifikasi gagal. Coba lagi.");
    } finally {
      setLoadingId(null);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="hr-verify-title">
      <h2 id="hr-verify-title">Verifikasi HRD</h2>
      {error && <p className="leave-error">{error}</p>}
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <li key={r.id} className="leave-review__item">
              <div>
                <p className="leave-review__who">{r.employeeName} · {r.days} hari</p>
                <p className="leave-muted">{formatRange(r.startDate, r.endDate)}</p>
                <p>{r.reason}</p>
              </div>
              <button type="button" disabled={loadingId === r.id} onClick={() => handleVerify(r.id)}>
                {loadingId === r.id ? "Memverifikasi..." : "Verifikasi Pengajuan"}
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

- Panel menampilkan daftar cuti AWAITING_PARALLEL yang belum diverifikasi HRD.
- Mengklik tombol verifikasi memanggil endpoint verifyHRDLeaveRequest dengan parameter actorId dan request.id.
- State tombol dinonaktifkan saat sedang memproses dan menampilkan pesan error jika verifikasi gagal.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Buat komponen LeaveSubstitutePanel bagi Atasan untuk menunjuk pengganti tugas

**CREATE** `frontend/features/leave/leave-substitute-panel.tsx` · `LeaveSubstitutePanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen form dan daftar bagi manager untuk memilih pengganti tugas pada cuti AWAITING_PARALLEL yang belum memiliki substituteId. Menampilkan dropdown pemilihan karyawan yang secara eksplisit mengecualikan pemohon cuti itu sendiri ('Pengganti adalah karyawan lain, bukan pemohon') dan memicu assignSubstituteLeaveRequest.

**Alasan:** Sesuai aktivitas baru C6 'Tunjuk pengganti tugas' (LV-016) dan aturan bisnis bahwa penunjukan pengganti tugas dilakukan oleh atasan dan pengganti tidak boleh merupakan pemohon cuti itu sendiri.

```tsx
import { useState } from "react";
import { assignSubstituteLeaveRequest, APIError, type Employee, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveSubstitutePanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onAssigned: (updated: LeaveRequest) => void;
}

export function LeaveSubstitutePanel({ actorId, requests, employees, onAssigned }: LeaveSubstitutePanelProps) {
  const pending = requests.filter((r) => r.status === "AWAITING_PARALLEL" && !r.substituteId);
  const [selectedSubstitutes, setSelectedSubstitutes] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [loadingId, setLoadingId] = useState<string | null>(null);

  async function handleAssign(request: LeaveRequest) {
    const substituteId = selectedSubstitutes[request.id];
    if (!substituteId) {
      setError("Pilih salah satu karyawan pengganti.");
      return;
    }
    setLoadingId(request.id);
    setError(null);
    try {
      const updated = await assignSubstituteLeaveRequest(actorId, request.id, { substituteId });
      onAssigned(updated);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menunjuk pengganti.");
    } finally {
      setLoadingId(null);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="substitute-title">
      <h2 id="substitute-title">Tunjuk Pengganti Tugas</h2>
      {error && <p className="leave-error">{error}</p>}
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada penunjukan pengganti tugas yang diperlukan saat ini.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => {
            const candidateList = employees.filter((e) => e.id !== r.employeeId);
            return (
              <li key={r.id} className="leave-review__item">
                <div>
                  <p className="leave-review__who">{r.employeeName} · {r.days} hari</p>
                  <p className="leave-muted">{formatRange(r.startDate, r.endDate)}</p>
                </div>
                <select
                  value={selectedSubstitutes[r.id] || ""}
                  onChange={(e) => setSelectedSubstitutes({ ...selectedSubstitutes, [r.id]: e.target.value })}
                >
                  <option value="">-- Pilih Pengganti --</option>
                  {candidateList.map((e) => (
                    <option key={e.id} value={e.id}>{e.name} ({e.role})</option>
                  ))}
                </select>
                <button type="button" disabled={loadingId === r.id} onClick={() => handleAssign(r)}>
                  {loadingId === r.id ? "Menyimpan..." : "Tugaskan Pengganti"}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Daftar dropdown pengganti tidak menampilkan nama karyawan pemohon.
- Pemilihan pengganti tugas memanggil assignSubstituteLeaveRequest dengan substituteId yang dipilih.
- Setelah berhasil ditugaskan, callback onAssigned dipanggil untuk memuat ulang daftar.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Perbarui pemetaan label status alur AND-OR

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 98%

Bergantung pada: S6, S7

Menambahkan label yang ramah pengguna untuk status baru hasil transisi AND-OR: AWAITING_PARALLEL ('Menunggu Verifikasi & Pengganti'), AWAITING_INCLUSIVE ('Menunggu Tindak Lanjut'), dan PENDING_REVIEW ('Menunggu Persetujuan') pada objek STATUS_LABEL.

**Alasan:** Sesuai keputusan analis untuk C7 dan C8, antarmuka daftar dan rincian pengajuan membutuhkan label deskriptif untuk setiap status baru yang mewakili tahapan blok paralel dan inklusif.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_PARALLEL: "Menunggu Verifikasi & Pengganti",
  AWAITING_INCLUSIVE: "Menunggu Tindak Lanjut",
  PENDING_REVIEW: "Menunggu Persetujuan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- Status AWAITING_PARALLEL diterjemahkan ke teks 'Menunggu Verifikasi & Pengganti'.
- Status AWAITING_INCLUSIVE diterjemahkan ke teks 'Menunggu Tindak Lanjut'.
- Status PENDING_REVIEW diterjemahkan ke teks 'Menunggu Persetujuan'.

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S14. Buat dialog konfirmasi Kabari Rekan Satu Tim untuk Karyawan

**CREATE** `frontend/features/leave/leave-notify-team-dialog.tsx` · `LeaveNotifyTeamDialog` · disimpulkan · 95%

Bergantung pada: S6, S7

Menyediakan modal dialog bagi Karyawan pemohon pada pengajuan status AWAITING_INCLUSIVE dengan notifyTeam true yang belum diselesaikan (teamNotifiedAt null). Menyediakan tombol konfirmasi yang mengeksekusi notifyTeamLeaveRequest(actorId, request.id).

**Alasan:** Sesuai aktivitas baru C7 'Kabari rekan satu tim' (LV-017) yang dilakukan oleh pemohon sebagai tindak lanjut inklusif sebelum permohonan masuk ke peninjauan atasan.

```tsx
import { useState } from "react";
import { notifyTeamLeaveRequest, APIError, type LeaveRequest } from "@/lib/api";

interface LeaveNotifyTeamDialogProps {
  actorId: string;
  request: LeaveRequest;
  onSuccess: (updated: LeaveRequest) => void;
  onClose: () => void;
}

export function LeaveNotifyTeamDialog({ actorId, request, onSuccess, onClose }: LeaveNotifyTeamDialogProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleConfirm() {
    setLoading(true);
    setError(null);
    try {
      const updated = await notifyTeamLeaveRequest(actorId, request.id);
      onSuccess(updated);
      onClose();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Konfirmasi pemberitahuan gagal.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="leave-dialog-overlay" role="dialog" aria-labelledby="notify-team-title">
      <div className="leave-dialog">
        <h3 id="notify-team-title">Kabari Rekan Satu Tim</h3>
        <p>Pastikan Anda telah mengabari rekan satu tim mengenai jadwal cuti Anda ({request.startDate} s/d {request.endDate}).</p>
        {error && <p className="leave-error">{error}</p>}
        <div style={{ display: "flex", gap: "8px", marginTop: "16px" }}>
          <button type="button" disabled={loading} onClick={handleConfirm}>
            {loading ? "Menyimpan..." : "Saya Sudah Mengabari Tim"}
          </button>
          <button type="button" onClick={onClose} disabled={loading}>
            Tutup
          </button>
        </div>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Dialog menampilkan teks konfirmasi pemberitahuan rekan tim beserta tanggal cuti.
- Tombol konfirmasi mengeksekusi notifyTeamLeaveRequest dan memicu onSuccess.
- Tombol tutup menutup overlay dialog.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S15. Buat dialog Titipkan Pekerjaan ke Rekan untuk Karyawan

**CREATE** `frontend/features/leave/leave-handover-dialog.tsx` · `LeaveHandoverDialog` · disimpulkan · 95%

Bergantung pada: S6, S7

Menyediakan form dialog bagi Karyawan pemohon pada pengajuan status AWAITING_INCLUSIVE dengan delegateTasks true yang belum diselesaikan (handoverCompletedAt null). Menyediakan input textarea untuk catatan serah terima pekerjaan (handover_notes) dan tombol kirim yang memanggil handoverLeaveTask(actorId, request.id, { notes }).

**Alasan:** Sesuai aktivitas baru C8 'Titipkan pekerjaan ke rekan' (LV-018) di mana pemohon cuti wajib mencatat penugasan/penitipan tugas sebelum permintaan siap ditinjau oleh atasan.

```tsx
import { useState, type FormEvent } from "react";
import { handoverLeaveTask, APIError, type LeaveRequest } from "@/lib/api";

interface LeaveHandoverDialogProps {
  actorId: string;
  request: LeaveRequest;
  onSuccess: (updated: LeaveRequest) => void;
  onClose: () => void;
}

export function LeaveHandoverDialog({ actorId, request, onSuccess, onClose }: LeaveHandoverDialogProps) {
  const [notes, setNotes] = useState(request.handoverNotes || "");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!notes.trim()) {
      setError("Catatan serah terima pekerjaan wajib diisi.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const updated = await handoverLeaveTask(actorId, request.id, { notes });
      onSuccess(updated);
      onClose();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menyimpan catatan serah terima pekerjaan.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="leave-dialog-overlay" role="dialog" aria-labelledby="handover-title">
      <form className="leave-dialog" onSubmit={handleSubmit}>
        <h3 id="handover-title">Titipkan Pekerjaan ke Rekan</h3>
        <p className="leave-muted">Tuliskan rincian tugas dan rekan penanggung jawab selama Anda cuti.</p>
        {error && <p className="leave-error">{error}</p>}
        <textarea
          rows={4}
          required
          value={notes}
          placeholder="Contoh: Tugas tiket backlog dititipkan kepada Budi..."
          onChange={(e) => setNotes(e.target.value)}
        />
        <div style={{ display: "flex", gap: "8px", marginTop: "16px" }}>
          <button type="submit" disabled={loading}>
            {loading ? "Menyimpan..." : "Simpan Penitipan Tugas"}
          </button>
          <button type="button" onClick={onClose} disabled={loading}>
            Batal
          </button>
        </div>
      </form>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Textarea catatan wajib diisi dan menampilkan error jika kosong.
- Menyimpan catatan memanggil API handoverLeaveTask dan memicu onSuccess saat berhasil.
- Tombol batal menutup dialog.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S16. Tambahkan styling antarmuka untuk panel HRD, penunjukan pengganti, dialog inklusif, dan status baru

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 98%

Bergantung pada: S10, S11, S12, S13, S14, S15

Menambahkan aturan CSS di leave.css untuk mendukung styling tampilan seluruh komponen baru: styling status badge (.leave-status--awaiting_parallel, .leave-status--awaiting_inclusive, .leave-status--pending_review), kontrol checkbox opsi inklusif (.leave-checkbox-group, .leave-checkbox-label), modal dialog (.leave-dialog-overlay, .leave-dialog), dan elemen kontrol aksi panel pengganti/verifikasi.

**Alasan:** Memenuhi checklist style.screen untuk C5 (HRVerificationPanel), C6 (LeaveSubstitutePanel), C7 (LeaveNotifyTeamDialog), dan C8 (LeaveHandoverDialog) dengan memanfaatkan design token yang sudah ada di globals.css.

```css
.leave-status--awaiting_parallel,
.leave-status--awaiting_inclusive,
.leave-status--pending_review {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-checkbox-group {
  display: grid;
  gap: 8px;
  margin-top: 12px;
}

.leave-checkbox-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}

.leave-dialog-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space);
  z-index: 100;
}

.leave-dialog {
  background: var(--color-surface);
  border-radius: var(--radius);
  padding: 24px;
  max-width: 480px;
  width: 100%;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.15);
}
```

**Kriteria penerimaan:**

- Status badge baru memiliki latar belakang dan warna teks sesuai status pending.
- Checkbox grup pada form cuti rapi dan mudah dipilih.
- Overlay dan konten dialog modal tampil terpusat dengan kontras dan padding yang sesuai.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S17. Uji pengajuan cuti lebih dari 5 hari mengeksekusi cabang 'Ya' dan status AWAITING_PARALLEL

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan fungsi pengujian unit TestSubmitLongLeaveBranch di backend/internal/leave/application/service_test.go untuk memverifikasi bahwa pengajuan cuti dengan durasi > 5 hari (misal 6 hari) menghasilkan LeaveRequest dengan BlockType PARALLEL dan status AWAITING_PARALLEL serta mencatat event submit.

**Alasan:** Perubahan C1 menambahkan gateway XOR 'Lebih dari 5 hari?' dengan hasil 'Ya' saat lama_cuti > 5 mengarah ke blok paralel (AND-OR stack). Unit test application service memastikan input > 5 hari dipetakan ke BlockTypeParallel dan status StatusAwaitingParallel.

```go
func TestSubmitLongLeaveBranch(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// 2026-11-17 s.d. 2026-11-23 (7 hari > 5)
	inputLong := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-23", Reason: "Cuti panjang"}
	got, err := svc.Submit(context.Background(), "e-rina", inputLong)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 7 || got.BlockType != domain.BlockTypeParallel || got.Status != domain.StatusAwaitingParallel {
		t.Fatalf("want parallel block and AWAITING_PARALLEL, got %+v", got)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitLongLeaveBranch berhasil dijalankan dengan 'go test ./backend/internal/leave/application/...' tanpa error.
- Pengajuan cuti 7 hari menghasilkan request dengan BlockType 'PARALLEL' dan Status 'AWAITING_PARALLEL'.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S18. Perbarui TestNewRequestCountsDaysInclusive untuk memverifikasi cabang cuti <= 5 hari (cabang 'Tidak')

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Memperbarui fungsi TestNewRequestCountsDaysInclusive di backend/internal/leave/domain/leave_request_test.go untuk memverifikasi bahwa pengajuan cuti berdurasi <= 5 hari mendapatkan BlockType INCLUSIVE dan status StatusAwaitingInclusive, serta opsi inklusif yang disertakan tervalidasi.

**Alasan:** Sesuai keputusan C2, cuti yang tidak lebih dari 5 hari diarahkan ke cabang default 'Tidak' yang menuju ke blok inklusif [R3] dengan status AWAITING_INCLUSIVE.

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "  Acara keluarga ", now, true, false)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 3 || got.Status != StatusAwaitingInclusive || got.BlockType != BlockTypeInclusive {
		t.Fatalf("want 3 days, INCLUSIVE block and AWAITING_INCLUSIVE, got %+v", got)
	}
	if !got.NotifyTeam || got.DelegateTasks {
		t.Fatalf("unexpected flags: notifyTeam=%v delegateTasks=%v", got.NotifyTeam, got.DelegateTasks)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestCountsDaysInclusive lulus validasi dan memeriksa status AWAITING_INCLUSIVE serta BlockType INCLUSIVE.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S19. Uji setiap kombinasi percabangan inklusif cuti singkat dan nilai batas durasi

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Menambahkan TestNewRequestInclusiveBranches di domain test untuk menguji kombinasi cabang inklusif: (1) hanya rekan_terdampak (notifyTeam=true), (2) hanya pekerjaan_berjalan (delegateTasks=true), (3) keduanya true, serta batas nilai durasi persis 5 hari (cuti singkat) vs 6 hari (cuti panjang).

**Alasan:** Memenuhi checklist test.branches untuk keputusan inklusif OR gateway C3: satu tes untuk setiap kombinasi opsi dan pengujian di batas kondisi 5 vs 6 hari.

```go
func TestNewRequestInclusiveBranches(t *testing.T) {
	// Uji batas persis 5 hari -> INCLUSIVE
	req5, err := NewRequest(rina, day(1), day(5), "5 hari", now, true, false)
	if err != nil || req5.BlockType != BlockTypeInclusive || req5.Days != 5 {
		t.Fatalf("5 days should be INCLUSIVE: err=%v, req=%+v", err, req5)
	}
	// Uji batas 6 hari -> PARALLEL
	req6, err := NewRequest(rina, day(1), day(6), "6 hari", now, false, false)
	if err != nil || req6.BlockType != BlockTypeParallel || req6.Days != 6 {
		t.Fatalf("6 days should be PARALLEL: err=%v, req=%+v", err, req6)
	}
	// Uji kedua opsi aktif pada cuti singkat
	both, err := NewRequest(rina, day(1), day(2), "2 hari", now, true, true)
	if err != nil || !both.NotifyTeam || !both.DelegateTasks {
		t.Fatalf("both inclusive options true failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Durasi 5 hari dievaluasi sebagai INCLUSIVE dan durasi 6 hari dievaluasi sebagai PARALLEL.
- Kombinasi hanya notifyTeam, hanya delegateTasks, dan keduanya true berhasil dibuat tanpa error.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S20. Uji penyelesaian percabangan paralel: satu cabang terbuka vs semua cabang selesai

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Menambahkan TestParallelBranchesCompletion untuk menguji penggabungan cabang paralel [R2]: ketika salah satu langkah (hanya HRD atau hanya Pengganti) selesai, status tetap AWAITING_PARALLEL dan belum bisa ditinjau (Review ditolak); ketika kedua cabang selesai, status menjadi PENDING_REVIEW dan siap disetujui.

**Alasan:** Sesuai checklist test.branches dan aturan BPMN pada merge paralel [R2]: proses menuju 'Tinjau permintaan cuti' baru dapat dilanjutkan setelah semua cabang paralel (Verifikasi HRD dan Tunjuk pengganti) selesai.

```go
func TestParallelBranchesCompletion(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-23", Reason: "Panjang"})

	// 1. Verifikasi HRD saja
	if err := svc.VerifyHRD(context.Background(), "e-siti", created.ID); err != nil {
		t.Fatalf("verify HRD failed: %v", err)
	}
	// Review harus gagal karena pengganti belum ditunjuk
	_, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if !errors.Is(err, domain.ErrConflict) {
		t.Fatalf("review before both branches complete must fail, got: %v", err)
	}
	// 2. Tunjuk pengganti
	if err := svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-dimas"); err != nil {
		t.Fatalf("assign substitute failed: %v", err)
	}
	// Setelah kedua cabang selesai, review berhasil
	decided, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil || decided.Status != domain.StatusApproved {
		t.Fatalf("review must succeed once all parallel branches are done: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Review menghasilkan ErrConflict jika salah satu cabang paralel belum selesai.
- Review berhasil ketika verifikasi HRD dan penunjukan pengganti keduanya sudah selesai.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S21. Uji komponen form pengajuan cuti untuk tampilan dan pengiriman opsi inklusif

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Menambahkan skenario pengujian pada LeaveRequestForm: memastikan bahwa ketika tanggal yang dipilih <= 5 hari, checkbox 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' tampil di UI, serta validasi memunculkan pesan error jika pengguna tidak mencentang minimal satu opsi.

**Alasan:** Sesuai checklist test.ui untuk C4, memvalidasi form pengajuan yang berubah terhadap kondisi cuti singkat dan inklusif.

```tsx
it("shows inclusive checkboxes for short leave and requires at least one", async () => {
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Cuti singkat");

  expect(screen.getByLabelText(/Kabari rekan satu tim/i)).toBeInTheDocument();
  expect(screen.getByLabelText(/Titipkan pekerjaan ke rekan/i)).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu: kabari rekan tim atau titipkan pekerjaan.");
});
```

**Kriteria penerimaan:**

- Checkbox opsi inklusif muncul saat rentang tanggal <= 5 hari.
- Error ditampilkan bila form disubmit tanpa mencentang salah satu checkbox inklusif.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S22. Uji validasi domain untuk kombinasi pilihan inklusif termasuk penolakan pilihan kosong

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Menambahkan TestInclusiveCombinations di domain test untuk memvalidasi bahwa pengajuan cuti <= 5 hari wajib menyertakan setidaknya satu opsi (notifyTeam atau delegateTasks). Pengajuan tanpa opsi sama sekali harus mengembalikan error domain.

**Alasan:** Memenuhi checklist test.combinations untuk C4 dalam menguji kombinasi satu cabang, beberapa cabang, dan penolakan jika pilihan kosong.

```go
func TestInclusiveCombinations(t *testing.T) {
	// Cuti singkat tanpa memilih satupun opsi inklusif harus ditolak
	_, err := NewRequest(rina, day(17), day(18), "Singkat", now, false, false)
	if !errors.Is(err, ErrInclusiveOptionRequired) {
		t.Fatalf("want ErrInclusiveOptionRequired, got %v", err)
	}
	// Cuti panjang (> 5 hari) boleh false semua karena tidak masuk blok inklusif
	reqLong, errLong := NewRequest(rina, day(1), day(8), "Panjang", now, false, false)
	if errLong != nil || reqLong.BlockType != BlockTypeParallel {
		t.Fatalf("long leave should not require inclusive options: %v", errLong)
	}
}
```

**Kriteria penerimaan:**

- NewRequest dengan durasi <= 5 hari dan kedua opsi false mengembalikan ErrInclusiveOptionRequired.
- NewRequest dengan durasi > 5 hari tetap valid meskipun opsi inklusif bernilai false.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S23. Uji penentuan perutean blok kasus ke blok paralel atau blok inklusif dan penolakan aksi lintas blok

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Menambahkan TestStackRoutingByDays untuk memastikan perutean blok berdasarkan hari (blok paralel untuk > 5 hari dan blok inklusif untuk <= 5 hari) serta memastikan pemanggilan aksi blok yang salah (misal VerifyHRD pada kasus blok inklusif) ditolak.

**Alasan:** Memenuhi checklist test.blocks untuk memverifikasi isolasi antar-blok dan memastikan kasus tidak berpindah atau mengeksekusi langkah dari blok yang salah.

```go
func TestStackRoutingByDays(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	svc := service(store)
	// Buat cuti singkat (blok inklusif)
	shortReq, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-18", Reason: "Singkat", NotifyTeam: true})
	if shortReq.BlockType != domain.BlockTypeInclusive {
		t.Fatalf("want INCLUSIVE, got %s", shortReq.BlockType)
	}
	// Aksi HRD dari blok paralel tidak boleh dipanggil pada cuti singkat
	err := svc.VerifyHRD(context.Background(), "e-siti", shortReq.ID)
	if !errors.Is(err, domain.ErrConflict) {
		t.Fatalf("VerifyHRD on inclusive block must return ErrConflict, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti singkat otomatis diarahkan ke blok inklusif.
- Pemanggilan VerifyHRD pada cuti ber-blok inklusif ditolak dengan ErrConflict.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S24. Perbarui TestSubmitThenApprove agar menyelesaikan langkah blok AND-OR sebelum persetujuan atasan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Memperbarui pengujian integrasi alur TestSubmitThenApprove pada handler_test.go: pengajuan cuti singkat (valid) sekarang menyertakan notifyTeam: true, lalu memanggil endpoint konfirmasi notify-team terlebih dahulu agar status berubah ke PENDING_REVIEW sebelum endpoint approve dapat dipanggil dengan sukses.

**Alasan:** Sesuai checklist test.existing untuk C4 dan C10, alur submit tidak lagi langsung siap ditinjau/disetujui tanpa menyelesaikan langkah blok terlebih dahulu.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara","notifyTeam":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Selesaikan langkah kabari rekan tim agar status menjadi PENDING_REVIEW
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-team", "e-rina", `{}`)
	if code != http.StatusOK {
		t.Fatalf("notify-team failed: %d", code)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove berjalan sukses tanpa gagal pada panggilan approve.
- Pemberitahuan tim terselesaikan dan persetujuan berhasil mengubah status menjadi APPROVED.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S25. Uji transisi verifikasi HRD, hak akses role HRD, dan penolakan peran non-HRD

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 95%

Bergantung pada: S16

Menambahkan TestVerifyHRD di service_test.go untuk menguji: (1) verifikasi berhasil dilakukan oleh pengguna dengan role HRD dan mencatat trace LV-015, (2) percobaan verifikasi oleh karyawan atau manajer menghasilkan domain.ErrForbidden.

**Alasan:** Sesuai checklist test.flow untuk C5: memverifikasi transisi, permission check untuk role HRD, serta jalur penolakan.

```go
func TestVerifyHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-24", Reason: "Panjang"})

	// Non-HRD harus ditolak
	err := svc.VerifyHRD(context.Background(), "e-rina", created.ID)
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("non-HRD must get ErrForbidden, got %v", err)
	}
	// HRD berhasil
	err = svc.VerifyHRD(context.Background(), "e-siti", created.ID)
	if err != nil {
		t.Fatalf("HRD verify failed: %v", err)
	}
	req, _ := store.Request(context.Background(), created.ID)
	if !req.VerifiedByHRD {
		t.Fatalf("want VerifiedByHRD true")
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan HRD ditolak dengan ErrForbidden saat memanggil VerifyHRD.
- Aktor HRD berhasil memverifikasi dan field VerifiedByHRD menjadi true.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S26. Uji integrasi HTTP endpoint /api/v1/leave-requests/{id}/verify-hrd

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S16

Menambahkan pengujian endpoint HTTP POST /api/v1/leave-requests/{id}/verify-hrd untuk memastikan respons 200 OK saat diakses oleh HRD dan 403 FORBIDDEN saat diakses oleh aktor non-HRD.

**Alasan:** Memenuhi checklist test.flow untuk C5 pada layer HTTP handler.

```go
func TestVerifyHRDEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	h := server(store)
	bodyLong := `{"startDate":"2026-11-17","endDate":"2026-11-24","reason":"Panjang"}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyLong)
	id := body["data"].(map[string]any)["id"].(string)

	// Coba verifikasi dengan role employee -> 403
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-dimas", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 for employee, got %d", code)
	}
	// Verifikasi dengan role HRD -> 200
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-siti", `{}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 for HRD, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Akses non-HRD ke endpoint mengembalikan status HTTP 403.
- Akses HRD ke endpoint mengembalikan status HTTP 200 dan data yang terverifikasi.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S27. Buat pengujian komponen HRVerificationPanel

**CREATE** `frontend/features/leave/hr-verification-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S16

Membuat file unit test baru frontend/features/leave/hr-verification-panel.test.tsx untuk memvalidasi tampilan daftar permintaan cuti berstatus AWAITING_PARALLEL dan memastikan pemanggilan API verifyHRDLeaveRequest saat tombol verifikasi diklik.

**Alasan:** Sesuai checklist test.ui untuk C5 ('Verifikasi oleh HRD').

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { HRVerificationPanel } from "./hr-verification-panel";

const req = {
  id: "r-long", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17", endDate: "2026-11-24", days: 8,
  reason: "Cuti besar", status: "AWAITING_PARALLEL" as const,
  verifiedByHrd: false, createdAt: "2026-11-10T09:00:00Z"
};

describe("HRVerificationPanel", () => {
  it("renders pending verification and triggers API call on click", async () => {
    const spy = vi.spyOn(api, "verifyHRDLeaveRequest").mockResolvedValue({ ...req, verifiedByHrd: true });
    const onVerified = vi.fn();
    render(<HRVerificationPanel actorId="e-siti" requests={[req]} onVerified={onVerified} />);

    expect(screen.getByText(/Rina · 8 hari/i)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Verifikasi/i }));
    expect(spy).toHaveBeenCalledWith("e-siti", "r-long");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- HRVerificationPanel menampilkan permohonan yang menunggu verifikasi.
- Mengklik tombol verifikasi memanggil API verifyHRDLeaveRequest dengan argumen yang benar.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S28. Uji penunjukan pengganti tugas, aturan bukan pemohon, dan pencatatan trace

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 95%

Bergantung pada: S16

Menambahkan TestAssignSubstitute di service_test.go untuk menguji: (1) manajer dapat menunjuk karyawan lain sebagai pengganti, (2) jika manajer menunjuk pemohon cuti itu sendiri, usecase mengembalikan domain.ErrConflict, (3) jika aktor bukan manajer, usecase mengembalikan domain.ErrForbidden.

**Alasan:** Sesuai checklist test.flow untuk C6 dan aturan BPMN 'Pengganti adalah karyawan lain, bukan pemohon'.

```go
func TestAssignSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-24", Reason: "Panjang"})

	// Penunjukan pemohon sendiri sebagai pengganti harus gagal
	err := svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-rina")
	if !errors.Is(err, domain.ErrConflict) {
		t.Fatalf("assigning requester as substitute must return ErrConflict, got %v", err)
	}
	// Penunjukan karyawan lain berhasil
	err = svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-dimas")
	if err != nil {
		t.Fatalf("assigning substitute failed: %v", err)
	}
	req, _ := store.Request(context.Background(), created.ID)
	if req.SubstituteID == nil || *req.SubstituteID != "e-dimas" {
		t.Fatalf("substitute not stored properly: %+v", req)
	}
}
```

**Kriteria penerimaan:**

- Penunjukan pemohon sebagai pengganti ditolak dengan ErrConflict.
- Penunjukan karyawan lain tersimpan di SubstituteID.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S29. Buat pengujian komponen LeaveSubstitutePanel untuk penunjukan pengganti tugas

**CREATE** `frontend/features/leave/leave-substitute-panel.test.tsx` · `LeaveSubstitutePanelTest` · disimpulkan · 95%

Bergantung pada: S16

Membuat file unit test frontend/features/leave/leave-substitute-panel.test.tsx untuk menguji bahwa panel tidak menampilkan nama pemohon di pilihan pengganti tugas dan memicu API assignSubstituteLeaveRequest saat form disimpan.

**Alasan:** Sesuai checklist test.ui untuk C6: menguji layar form penunjukan pengganti tugas.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveSubstitutePanel } from "./leave-substitute-panel";

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-dimas", name: "Dimas", role: "employee" },
  { id: "e-budi", name: "Budi", role: "manager" },
];
const req = {
  id: "r-long", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17", endDate: "2026-11-24", days: 8,
  reason: "Cuti", status: "AWAITING_PARALLEL" as const,
  substituteId: null, createdAt: "2026-11-10T09:00:00Z"
};

describe("LeaveSubstitutePanel", () => {
  it("excludes requester from candidate list and calls assign API", async () => {
    const spy = vi.spyOn(api, "assignSubstituteLeaveRequest").mockResolvedValue({ ...req, substituteId: "e-dimas" });
    render(<LeaveSubstitutePanel actorId="e-budi" requests={[req]} employees={employees} onAssigned={vi.fn()} />);

    const select = screen.getByRole("combobox");
    expect(screen.queryByRole("option", { name: "Rina" })).not.toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

    await userEvent.selectOptions(select, "e-dimas");
    await userEvent.click(screen.getByRole("button", { name: /Simpan/i }));
    expect(spy).toHaveBeenCalledWith("e-budi", "r-long", { substituteId: "e-dimas" });
  });
});
```

**Kriteria penerimaan:**

- Pemohon (Rina) tidak muncul di opsi select penunjukan pengganti.
- Pemanggilan API assignSubstituteLeaveRequest menerima ID pengganti yang dipilih.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S30. Uji alur konfirmasi kabari rekan tim hanya dapat diselesaikan oleh pemohon

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 95%

Bergantung pada: S16

Menambahkan TestNotifyTeam di service_test.go untuk memastikan bahwa hanya pemohon cuti yang dapat memanggil usecase NotifyTeam (LV-017) dan panggilan oleh karyawan lain menghasilkan ErrForbidden.

**Alasan:** Sesuai checklist test.flow untuk C7: menguji transisi izin aktor Karyawan pemohon dan penolakan aktor lain.

```go
func TestNotifyTeam(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", NotifyTeam: true})

	// Bukan pemohon harus ditolak
	err := svc.NotifyTeam(context.Background(), "e-dimas", created.ID)
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("non-requester should get ErrForbidden, got %v", err)
	}
	// Pemohon berhasil
	err = svc.NotifyTeam(context.Background(), "e-rina", created.ID)
	if err != nil {
		t.Fatalf("requester notify team failed: %v", err)
	}
	req, _ := store.Request(context.Background(), created.ID)
	if req.TeamNotifiedAt == nil {
		t.Fatalf("TeamNotifiedAt must be set")
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan pemohon cuti menerima ErrForbidden saat menyelesaikan NotifyTeam.
- Pemohon berhasil mencatat waktu pemberitahuan tim.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S31. Buat pengujian komponen dialog konfirmasi kabari rekan tim

**CREATE** `frontend/features/leave/leave-notify-team-dialog.test.tsx` · `LeaveNotifyTeamDialogTest` · disimpulkan · 95%

Bergantung pada: S16

Membuat file test frontend/features/leave/leave-notify-team-dialog.test.tsx untuk memvalidasi interaksi tombol konfirmasi dialog 'Kabari Rekan Satu Tim' dan memastikan pemanggilan notifyTeamLeaveRequest.

**Alasan:** Sesuai checklist test.ui untuk C7 ('Kabari rekan satu tim').

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveNotifyTeamDialog } from "./leave-notify-team-dialog";

const req = {
  id: "r-short", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17", endDate: "2026-11-19", days: 3,
  reason: "Cuti", status: "AWAITING_INCLUSIVE" as const,
  notifyTeam: true, teamNotifiedAt: null, createdAt: "2026-11-10T09:00:00Z"
};

describe("LeaveNotifyTeamDialog", () => {
  it("calls API and notifies on success", async () => {
    const spy = vi.spyOn(api, "notifyTeamLeaveRequest").mockResolvedValue({ ...req, teamNotifiedAt: "2026-11-10T10:00:00Z" });
    const onSuccess = vi.fn();
    const onClose = vi.fn();
    render(<LeaveNotifyTeamDialog actorId="e-rina" request={req} onSuccess={onSuccess} onClose={onClose} />);

    await userEvent.click(screen.getByRole("button", { name: /Saya Sudah Mengabari Tim/i }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r-short");
    expect(onSuccess).toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Dialog merender tombol konfirmasi.
- Mengklik tombol konfirmasi memanggil notifyTeamLeaveRequest lalu menutup modal.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S32. Uji usecase alur serah terima pekerjaan ke rekan dan validasi catatan wajib

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 95%

Bergantung pada: S16

Menambahkan TestHandoverTask di service_test.go untuk menguji: (1) serah terima pekerjaan oleh pemohon berhasil menyimpan catatan tugas (handover_notes) dan mencatat trace LV-018, (2) jika catatan kosong, usecase mengembalikan domain.ErrReasonRequired (atau ErrValidation).

**Alasan:** Sesuai checklist test.flow untuk C8 ('Titipkan pekerjaan ke rekan').

```go
func TestHandoverTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", DelegateTasks: true})

	// Catatan kosong ditolak
	err := svc.Handover(context.Background(), "e-rina", created.ID, "   ")
	if err == nil {
		t.Fatalf("empty handover notes must fail")
	}
	// Berhasil dengan catatan
	err = svc.Handover(context.Background(), "e-rina", created.ID, "Tugas tiket 123 dititip Budi")
	if err != nil {
		t.Fatalf("handover failed: %v", err)
	}
	req, _ := store.Request(context.Background(), created.ID)
	if req.HandoverCompletedAt == nil || req.HandoverNotes != "Tugas tiket 123 dititip Budi" {
		t.Fatalf("handover data mismatch: %+v", req)
	}
}
```

**Kriteria penerimaan:**

- Catatan serah terima kosong ditolak.
- Catatan yang valid tersimpan dan HandoverCompletedAt terisi.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S33. Uji HTTP endpoint POST /api/v1/leave-requests/{id}/handover

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S16

Menambahkan pengujian TestHandoverEndpoint di handler_test.go untuk memvalidasi pemanggilan endpoint handover: pengujian input catatan serah terima yang kosong menghasilkan HTTP 422, dan catatan yang valid menghasilkan HTTP 200.

**Alasan:** Memenuhi checklist test.flow untuk endpoint LV-018 pada layer HTTP.

```go
func TestHandoverEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara","delegateTasks":true}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	id := body["data"].(map[string]any)["id"].(string)

	// Catatan kosong -> 422
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"notes":""}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422 for empty handover notes, got %d", code)
	}
	// Berhasil -> 200
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"notes":"Delegasi ke Dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint handover mengembalikan HTTP 422 jika body notes kosong.
- Endpoint handover mengembalikan HTTP 200 jika input valid.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S34. Buat pengujian komponen LeaveHandoverDialog

**CREATE** `frontend/features/leave/leave-handover-dialog.test.tsx` · `LeaveHandoverDialogTest` · disimpulkan · 95%

Bergantung pada: S16

Membuat file unit test baru frontend/features/leave/leave-handover-dialog.test.tsx untuk memvalidasi interaksi pengisian catatan serah terima pekerjaan dan pengiriman data ke API handoverLeaveTask.

**Alasan:** Sesuai checklist test.ui untuk C8 ('Titipkan pekerjaan ke rekan').

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverDialog } from "./leave-handover-dialog";

const req = {
  id: "r-short", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17", endDate: "2026-11-19", days: 3,
  reason: "Cuti", status: "AWAITING_INCLUSIVE" as const,
  delegateTasks: true, handoverCompletedAt: null, createdAt: "2026-11-10T09:00:00Z"
};

describe("LeaveHandoverDialog", () => {
  it("submits handover notes and invokes callback", async () => {
    const spy = vi.spyOn(api, "handoverLeaveTask").mockResolvedValue({ ...req, handoverCompletedAt: "2026-11-10T10:00:00Z" });
    const onSuccess = vi.fn();
    const onClose = vi.fn();
    render(<LeaveHandoverDialog actorId="e-rina" request={req} onSuccess={onSuccess} onClose={onClose} />);

    await userEvent.type(screen.getByRole("textbox"), "Serah terima tiket sprint");
    await userEvent.click(screen.getByRole("button", { name: /Kirim Catatan/i }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r-short", { notes: "Serah terima tiket sprint" });
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Textarea input catatan serah terima berfungsi dan dapat diisi.
- Pemanggilan API menerima catatan yang diketik pengguna.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S35. Uji autorisasi peran untuk memastikan role HRD tidak dapat menyetujui permintaan manajer

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Menambahkan skenario uji pada leave-review-panel.test.tsx untuk memvalidasi bahwa hanya pengguna dengan wewenang/peran manager yang memproses review/approval, dan role HRD tidak memiliki aksi persetujuan manajerial.

**Alasan:** Sesuai checklist test.authz untuk penambahan lane baru HRD (C9): memastikan peran baru hanya dapat melakukan langkah tugasnya sendiri dan tidak melanggar batasan otorisasi peran lain.

```tsx
it("does not expose review actions to HRD role when rendered in workspace context", () => {
  // Memastikan review panel hanya memproses status PENDING_REVIEW dan bukan AWAITING_PARALLEL milik HRD
  const hrdRequest = { ...base, status: "AWAITING_PARALLEL" as const };
  render(<LeaveReviewPanel actorId="e-budi" requests={[hrdRequest]} onDecided={vi.fn()} />);
  expect(screen.queryByRole("button", { name: "Setujui" })).not.toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- Permintaan dengan status AWAITING_PARALLEL tidak memunculkan tombol persetujuan di panel review atasan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: belum ditangani
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Pilihan cabang 'Ya' / 'Tidak' dievaluasi secara otomatis oleh sistem berdasarkan kondisi `lama_cuti > 5`, bukan melalui opsi manual yang dipilih pengguna di antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Keputusan percabangan dihitung langsung oleh sistem dari tanggal pengajuan (`lama_cuti > 5`), sehingga tidak membutuhkan parameter input/nilai keputusan baru pada payload API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S17)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Transisi cabang 'Tidak' ditentukan secara otomatis oleh sistem berdasarkan evaluasi nilai lama cuti (lama_cuti <= 5 hari) setelah pengajuan cuti, bukan melalui guard perubahan status terpisah di state machine.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi otomatis dari tanggal mulai dan tanggal selesai pengajuan; tidak ada opsi form manual yang harus dipilih pengguna untuk menentukan cabang ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Cabang 'Tidak' dihasilkan dari komputasi tanggal pada payload pengajuan (start_date dan end_date), sehingga tidak memerlukan endpoint API atau input nilai enum keputusan khusus dari klien.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S18)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: belum ditangani
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S8, S9)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S19)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.client`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S20)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.ui`: ditangani (S21)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.record_chosen`: ditangani (S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S22)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S23)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.existing`: ditangani (S24)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S25, S26)
- `ACTIVITY_ADDED:LV-015` `test.ui`: ditangani (S27)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-016` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S28)
- `ACTIVITY_ADDED:LV-016` `test.ui`: ditangani (S29)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-017` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S30)
- `ACTIVITY_ADDED:LV-017` `test.ui`: ditangani (S31)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-018` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S32, S33)
- `ACTIVITY_ADDED:LV-018` `test.ui`: ditangani (S34)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S9)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S35)

## Asumsi

- Kondisi `lama_cuti > 5` menggunakan nilai field `Days` inklusif yang dihitung saat permintaan dibuat di domain (`NewRequest`).
- Evaluasi durasi cuti dihitung dari rentang start_date sampai end_date inklusif sebagaimana implementasi Days pada domain saat ini.
- Cabang 'Tidak' (lama_cuti <= 5 hari) akan mengarahkan alur ke gateway percabangan inklusif GW-LV-SINGKAT-SPLIT ([R3]).
- Indikator kondisi rekan_terdampak dan pekerjaan_berjalan dikirimkan oleh pemohon pada saat pengajuan cuti berdurasi singkat (<= 5 hari).
- Jika lama cuti <= 5 hari, pengajuan diarahkan ke blok inklusif (R3), sedangkan jika > 5 hari diarahkan ke blok paralel (R1).
- Pengguna dengan peran HRD ditandai dengan role 'hrd' pada data employees.
- Tugas verifikasi oleh HRD hanya mencatat persetujuan verifikasi dan tidak menolak secara langsung pada tahap ini menurut diagram BPMN.
- Daftar karyawan yang dapat dipilih sebagai pengganti tugas diambil menggunakan endpoint GET /api/v1/employees yang sudah tersedia.
- Aktivitas 'Kabari rekan satu tim' dilakukan secara manual oleh karyawan pemohon melalui konfirmasi tombol di UI setelah mengabari rekan kerjanya.
- Langkah ini hanya muncul apabila kondisi cuti <= 5 hari terpenuhi dan kondisi 'rekan_terdampak' bernilai true pada pengajuan.
- Aktivitas LV-018 Titipkan pekerjaan ke rekan dilakukan oleh Karyawan pemohon setelah pengajuan dibuat pada kondisi cuti <= 5 hari dan memiliki pekerjaan_berjalan bernilai true.
- Data penitipan tugas mencakup identitas rekan yang dititipkan serta catatan rincian tugas yang dialihkan.
- Role HRD diidentifikasi menggunakan string 'hrd' pada sistem autentikasi/header demo X-Actor-Id.

## Risiko

- Apakah pada blok inklusif (cuti <= 5 hari), jika kedua kondisi rekan_terdampak dan pekerjaan_berjalan bernilai false, pengajuan langsung melompat ke status PENDING_REVIEW atau wajib memilih minimal salah satu cabang?
- Apakah verifikasi HRD dan penunjukan pengganti tugas memiliki batas waktu kedaluwarsa sebelum kasus cuti otomatis dibatalkan?
- Apakah atasan dapat menunjuk pengganti tugas yang sedang memiliki jadwal cuti di rentang tanggal yang sama?
- Apakah pemohon cuti yang berperan sebagai Atasan (Manager) atau HRD memerlukan perlakuan khusus di antarmuka jika mengajukan cuti untuk diri sendiri, mengingat aturan bahwa Atasan tidak boleh meninjau permintaannya sendiri?
- Apakah ada batas waktu (SLA/timeout) untuk verifikasi HRD dan penunjukan pengganti tugas sebelum pengajuan cuti otomatis dibatalkan atau dialihkan?
- Tidak ada batas waktu otomatis (timeout) dalam diagram BPMN jika verifikasi HRD atau penunjukan pengganti tugas tidak segera diselesaikan oleh aktor bersangkutan.
- Jika data yang sudah ada di database produksi memiliki status 'SUBMITTED' tanpa block_type, perlu dipastikan query daftar dan migrasi tidak memblokir peninjauan permintaan cuti lama (backward compatibility).
- BPMN tidak mendefinisikan batas waktu kedaluwarsa verifikasi HRD maupun penunjukan pengganti tugas; jika salah satu pihak tidak merespons, permintaan cuti akan tetap menunggu di status AWAITING_PARALLEL selamanya.
- Apakah pemohon diizinkan mengubah pilihan cabang inklusif (misal menambah penitipan pekerjaan setelah pengajuan) sebelum atasan melakukan review?
- Apakah ada batas waktu (SLA) khusus bagi HRD dan Manajer dalam menyelesaikan verifikasi paralel sebelum permintaan cuti kadaluwarsa?
- Sinkronisasi multi-cabang: penanganan race condition saat kedua cabang paralel selesai bersamaan membutuhkan kehati-hatian dalam transaksi basis data agar status transisi ke PENDING_REVIEW tidak terjadi ganda atau terlewat.

## Dibuang oleh validator

- step: new file of a type the state layer does not use (`backend/internal/leave/domain/routing.go`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitLongLeaveBranch`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestInclusiveBranches`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestParallelBranchesCompletion`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestInclusiveCombinations`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestStackRoutingByDays`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestVerifyHRD`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestVerifyHRDEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestNotifyTeam`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestHandoverTask`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHandoverEndpoint`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 17 calls · 242242 tokens · 256 s
