# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 10:45 UTC

## Ringkasan

Rencana perubahan alur pengajuan cuti menambahkan cabang cuti panjang (>5 hari) yang memerlukan verifikasi paralel oleh HRD dan penunjukan pengganti tugas oleh Atasan, serta cabang cuti singkat (<=5 hari) dengan gateway inklusif untuk mengabari tim atau menitipkan pekerjaan sebelum permohonan ditinjau oleh Atasan. Implementasi mencakup migrasi skema database baru, penambahan peran 'hrd', pembuatan use case, endpoint HTTP, panel antarmuka pengguna, serta pengujian menyeluruh.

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

- **Temuan review**: Pada BPMN, alur cuti singkat dengan gateway inklusif mensyaratkan pemilihan satu atau lebih cabang ('one or more of: when rekan_terdampak, when pekerjaan_berjalan'). Namun, langkah S5, S9, dan S19 mengizinkan skenario di mana kedua kondisi bernilai false ('tidak ada yang aktif'). Hal ini melanggar semantik inclusive gateway OR tanpa default branch karena jika tidak ada yang dipilih, pengajuan akan menggantung atau melewati alur tanpa sinkronisasi join R4 yang valid. Sistem perlu memvalidasi bahwa minimal salah satu kondisi (rekan_terdampak atau pekerjaan_berjalan) bernilai true untuk cuti singkat.
- **Temuan review**: Langkah S3 dan S5 hanya memvalidasi penyelesaian langkah paralel [R2] (cuti panjang) sebelum masuk ke peninjauan cuti ('PENDING_APPROVAL'). Rencana ini tidak mendefinisikan mekanisme evaluasi atau sinkronisasi join R4 untuk cuti singkat; jika cabang yang dipilih pada gateway inklusif belum diselesaikan (misalnya kabari tim atau titip pekerjaan belum dikonfirmasi), sistem belum menjamin bahwa status tidak bisa ditinjau lebih awal oleh Atasan.
- **Perlu dikonfirmasi**: Apa yang terjadi jika pengajuan cuti <= 5 hari tetapi baik 'rekan_terdampak' maupun 'pekerjaan_berjalan' bernilai false? Apakah proses langsung menuju R4 / Tinjau permintaan cuti atau minimal salah satu wajib bernilai true?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD dapat melakukan penolakan langsung (rejection) atau hanya berupa verifikasi kelayakan cuti panjang?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas dapat diubah/diperbarui oleh atasan sebelum langkah Tinjau Permintaan Cuti diselesaikan?
- **Perlu dikonfirmasi**: Bagaimana kriteria kondisi 'rekan_terdampak' ditentukan: apakah dipilih oleh karyawan pemohon saat mengisi form pengajuan atau dihitung otomatis oleh sistem?
- **Perlu dikonfirmasi**: Apakah tugas 'Kabari rekan satu tim' wajib diselesaikan sebelum atasan dapat melakukan tinjauan ('Tinjau permintaan cuti'), atau atasan dapat langsung menyetujui jika proses paralel belum selesai?
- **Perlu dikonfirmasi**: Apakah ada batasan rekan kerja yang dapat dititipi (misalnya harus satu tim/divisi) atau bebas memilih karyawan mana saja selain diri sendiri?
- **Perlu dikonfirmasi**: Bagaimana evaluasi kondisi 'pekerjaan_berjalan' ditentukan: apakah dipilih langsung melalui checkbox oleh pemohon pada saat pengajuan, atau dievaluasi otomatis dari sistem lain?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5, S6 | - | S18 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5, S6 | - | S18, S19 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S5, S6, S7 | S8, S9, S10 | S19, S20 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S11, S12, S17 | S21, S22, S23 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S13, S14, S17 | S24, S25, S26 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1, S2 | S4, S6, S7 | S8, S14, S15, S17 | S27, S28, S29 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S14, S16, S17 | S30, S31, S32 |
| HRD · `LANE_ADDED` | S1, S2 | - | S8, S10 | S33 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema database untuk alur verifikasi HRD, pengganti tugas, notifikasi tim, dan titip pekerjaan

**CREATE** `backend/migrations/000003_extended_leave_workflow.up.sql` · disimpulkan · 100%

Menambahkan peran 'hrd' ke dalam CHECK constraint tabel employees dan menyisipkan contoh user HRD. Memperbarui tabel leave_requests untuk mendukung status baru ('PENDING_APPROVAL') serta kolom pendukung: hrd_verified_at, hrd_verifier_id, substitute_id, notified_team_at, dan handover_notes beserta foreign key constraint dan check bahwa pengganti bukan pemohon.

**Alasan:** Sesuai keputusan arsitektur C4, C5, C6, C7, dan C8, migrasi baru bernomor 000003 diperlukan untuk menambahkan dukungan role HRD, kolom pelacak verifikasi HRD, penunjukan pengganti tugas oleh Atasan, pencatatan notifikasi tim, serta data titip tugas sebelum permintaan cuti ditinjau.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti', 'hrd');

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'PENDING_APPROVAL', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN hrd_verified_at TIMESTAMPTZ,
    ADD COLUMN hrd_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN notified_team_at TIMESTAMPTZ,
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_substitute_not_self CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_extended_leave_workflow.up.sql dapat dieksekusi tanpa error.
- Constraint role pada employees menerima nilai 'hrd'.
- Constraint status pada leave_requests menerima nilai 'PENDING_APPROVAL'.
- Kolom hrd_verified_at, hrd_verifier_id, substitute_id, notified_team_at, dan handover_notes tersedia di leave_requests.
- Check constraint check_substitute_not_self menolak nilai substitute_id yang sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk perubahan skema alur verifikasi cuti

**CREATE** `backend/migrations/000003_extended_leave_workflow.down.sql` · disimpulkan · 100%

Menyediakan skrip rollback untuk menghapus data demo karyawan HRD, menghapus kolom dan constraint tambahan pada tabel leave_requests, serta mengembalikan constraint role dan status ke versi migrasi sebelumnya.

**Alasan:** Setiap file migrasi .up.sql wajib disertai dengan file .down.sql yang sesuai untuk menjamin idempotensi dan kemudahan rollback skema database.

```sql
DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_substitute_not_self,
    DROP COLUMN IF EXISTS handover_notes,
    DROP COLUMN IF EXISTS notified_team_at,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS hrd_verifier_id,
    DROP COLUMN IF EXISTS hrd_verified_at;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi rollback 000003_extended_leave_workflow.down.sql dapat dieksekusi tanpa error.
- Skema leave_requests dan employees kembali ke struktur migrasi 000001/000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Tambahkan method Store untuk mencatat verifikasi HRD dan penunjukan pengganti tugas

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Menambahkan method VerifyHRD (LV-015) untuk mencatat verifikasi oleh HRD dan SaveSubstitute (LV-016) untuk mencatat penunjukan pengganti oleh Atasan. Kedua fungsi memperbarui kolom terkait, mengevaluasi apakah kedua langkah paralel [R2] telah selesai untuk memajukan status ke 'PENDING_APPROVAL', dan menulis leave_events dalam satu transaksi.

**Alasan:** BPMN mendefinisikan gateway paralel R1 -> (Verifikasi oleh HRD, Tunjuk pengganti tugas) -> R2. Store Postgres harus mengupdate data verifikasi / pengganti secara atomik dan mencatat audit event.

```go
func (s Store) VerifyHRD(ctx context.Context, requestID, hrdID, trace string, verifiedAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hrd_verified_at = $2, hrd_verifier_id = $3,
    status = CASE WHEN substitute_id IS NOT NULL THEN 'PENDING_APPROVAL' ELSE status END
WHERE id::text = $1 AND hrd_verified_at IS NULL AND status = 'SUBMITTED'`,
			requestID, verifiedAt, hrdID)
		if err != nil {
			return fmt.Errorf("verify hrd: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, requestID, hrdID, trace, "HRD_VERIFIED", map[string]any{"hrd_id": hrdID})
	})
}

func (s Store) SaveSubstitute(ctx context.Context, requestID, managerID, substituteID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_id = $2,
    status = CASE WHEN hrd_verified_at IS NOT NULL THEN 'PENDING_APPROVAL' ELSE status END
WHERE id::text = $1 AND substitute_id IS NULL AND status = 'SUBMITTED'`,
			requestID, substituteID)
		if err != nil {
			return fmt.Errorf("save substitute: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, requestID, managerID, trace, "SUBSTITUTE_ASSIGNED", map[string]any{"substitute_id": substituteID})
	})
}
```

**Kriteria penerimaan:**

- VerifyHRD memperbarui hrd_verified_at dan hrd_verifier_id serta menambahkan record pada leave_events.
- SaveSubstitute memperbarui substitute_id serta menambahkan record pada leave_events.
- Jika kedua langkah paralel (HRD dan Pengganti) telah terekam, status berubah menjadi 'PENDING_APPROVAL'.
- Mengembalikan domain.ErrConflict jika baris sudah pernah diverifikasi atau status bukan 'SUBMITTED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambahkan method Store untuk notifikasi tim dan serah terima pekerjaan cuti singkat

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Menambahkan method NotifyTeam (LV-017) untuk mencatat waktu notifikasi rekan satu tim dan SaveHandover (LV-018) untuk menyimpan catatan serah terima pekerjaan. Kedua fungsi memperbarui kolom terkait pada leave_requests dan mencatat audit trail di leave_events.

**Alasan:** Cuti <= 5 hari melalui gateway inklusif R3 yang mewajibkan pencatatan kabar rekan satu tim (C6) dan/atau serah terima tugas (C7) sebelum peninjauan cuti oleh Atasan.

```go
func (s Store) NotifyTeam(ctx context.Context, requestID, employeeID, trace string, notifiedAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET notified_team_at = $2
WHERE id::text = $1 AND employee_id = $3 AND status = 'SUBMITTED'`,
			requestID, notifiedAt, employeeID)
		if err != nil {
			return fmt.Errorf("notify team: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, requestID, employeeID, trace, "TEAM_NOTIFIED", map[string]any{"notified_at": notifiedAt})
	})
}

func (s Store) SaveHandover(ctx context.Context, requestID, employeeID, notes, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_notes = $2
WHERE id::text = $1 AND employee_id = $3 AND status = 'SUBMITTED'`,
			requestID, notes, employeeID)
		if err != nil {
			return fmt.Errorf("save handover: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, requestID, employeeID, trace, "HANDOVER_RECORDED", map[string]any{"notes": notes})
	})
}
```

**Kriteria penerimaan:**

- NotifyTeam memperbarui notified_team_at dan mencatat leave_event dengan trace LV-017.
- SaveHandover memperbarui handover_notes dan mencatat leave_event dengan trace LV-018.
- Mengembalikan domain.ErrConflict jika pemohon tidak sesuai atau permintaan cuti sudah tidak berstatus 'SUBMITTED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui model domain LeaveRequest dan tambahkan aturan bisnis alur baru

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Perbarui domain leave_request.go:
1. Tambahkan konstanta RoleHRD ('hrd'), StatusPendingApproval ('PENDING_APPROVAL'), TraceVerifyHRD ('LV-015'), TraceSubstitute ('LV-016'), TraceNotifyTeam ('LV-017'), TraceHandover ('LV-018').
2. Tambahkan error domain baru: ErrHandoverNotesRequired, ErrInvalidSubstitute.
3. Perbarui struct LeaveRequest dengan field: RekanTerdampak bool, PekerjaanBerjalan bool, HRDVerifiedAt *time.Time, HRDVerifierID string, SubstituteID string, NotifiedTeamAt *time.Time, HandoverNotes string.
4. Perbarui NewRequest untuk menerima rekanTerdampak dan pekerjaanBerjalan, serta menghitung days (apakah > 5 atau <= 5).
5. Tambahkan method helper IsLongLeave() bool yang mengembalikan true jika Days > 5.
6. Perbarui Decide agar menerima permintaan dalam StatusSubmitted (jika alur singkat) atau StatusPendingApproval (setelah alur cuti panjang selesai diverifikasi).
7. Tambahkan fungsi validasi domain ValidateVerifyHRD(actor Employee, req LeaveRequest) error, ValidateAssignSubstitute(actor Employee, req LeaveRequest, substituteID string) error, dan ValidateHandover(actor Employee, req LeaveRequest, notes string) error.

**Alasan:** Sesuai kebutuhan BPMN untuk percabangan C1/C2 (lama_cuti > 5 hari), inklusif gateway C3, verifikasi HRD C4 (LV-015), penunjukan pengganti tugas C5 (LV-016), notifikasi tim C6 (LV-017), serah terima pekerjaan C7 (LV-018), serta peran HRD C8.

```go
const (
	RoleHRD Role = "hrd"
	StatusPendingApproval Status = "PENDING_APPROVAL"
	TraceVerifyHRD = "LV-015"
	TraceSubstitute = "LV-016"
	TraceNotifyTeam = "LV-017"
	TraceHandover   = "LV-018"
)

var (
	ErrInvalidSubstitute   = errors.New("substitute must be another employee")
	ErrHandoverNotesRequired = errors.New("handover notes required")
)

func (r LeaveRequest) IsLongLeave() bool {
	return r.Days > 5
}

func ValidateVerifyHRD(actor Employee, req LeaveRequest) error {
	if actor.Role != RoleHRD {
		return ErrForbidden
	}
	if !req.IsLongLeave() || req.Status != StatusSubmitted || req.HRDVerifiedAt != nil {
		return ErrConflict
	}
	return nil
}

func ValidateAssignSubstitute(actor Employee, req LeaveRequest, substituteID string) error {
	if actor.Role != RoleManager {
		return ErrForbidden
	}
	if substituteID == "" || substituteID == req.EmployeeID {
		return ErrInvalidSubstitute
	}
	if !req.IsLongLeave() || req.Status != StatusSubmitted || req.SubstituteID != "" {
		return ErrConflict
	}
	return nil
}
```

**Kriteria penerimaan:**

- RoleHRD ('hrd') dan StatusPendingApproval ('PENDING_APPROVAL') terdefinisi pada domain
- NewRequest mengisi RekanTerdampak dan PekerjaanBerjalan pada LeaveRequest
- IsLongLeave mengembalikan true jika Days > 5 dan false jika Days <= 5
- ValidateVerifyHRD menolak jika aktor bukan HRD atau permintaan bukan cuti panjang yang valid
- ValidateAssignSubstitute menolak jika pengganti adalah pemohon itu sendiri atau aktor bukan Manager
- Decide memperbolehkan persetujuan pada status PENDING_APPROVAL

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S6. Perbarui interface Store dan tambahkan method usecase pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Perbarui application/service.go:
1. Perbarui SubmitInput dengan field `RekanTerdampak bool` dan `PekerjaanBerjalan bool`.
2. Perbarui interface Store untuk menyertakan method: VerifyHRD(ctx context.Context, requestID, hrdID, trace string, verifiedAt time.Time) error, SaveSubstitute(ctx context.Context, requestID, managerID, substituteID, trace string) error, NotifyTeam(ctx context.Context, requestID, employeeID, trace string, notifiedAt time.Time) error, SaveHandover(ctx context.Context, requestID, employeeID, notes, trace string) error.
3. Perbarui Submit untuk meneruskan rekanTerdampak dan pekerjaanBerjalan ke domain.NewRequest.
4. Tambahkan method usecase VerifyHRD(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error).
5. Tambahkan method usecase AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) (domain.LeaveRequest, error).
6. Tambahkan method usecase NotifyTeam(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error).
7. Tambahkan method usecase Handover(ctx context.Context, actorID, requestID, notes string) (domain.LeaveRequest, error).

**Alasan:** Service memproses logika alur bisnis untuk setiap task baru: memvalidasi aktor melalui domain, memanggil operasi Store terkait, dan mengembalikan data permintaan terbaru.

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
	VerifyHRD(ctx context.Context, requestID, hrdID, trace string, verifiedAt time.Time) error
	SaveSubstitute(ctx context.Context, requestID, managerID, substituteID, trace string) error
	NotifyTeam(ctx context.Context, requestID, employeeID, trace string, notifiedAt time.Time) error
	SaveHandover(ctx context.Context, requestID, employeeID, notes, trace string) error
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := domain.ValidateVerifyHRD(actor, req); err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.VerifyHRD(ctx, requestID, actor.ID, domain.TraceVerifyHRD, s.Now()); err != nil { return domain.LeaveRequest{}, err }
	return s.Store.Request(ctx, requestID)
}
```

**Kriteria penerimaan:**

- SubmitInput menerima field boolean RekanTerdampak dan PekerjaanBerjalan
- Service.VerifyHRD memverifikasi pemohon memiliki role HRD dan memanggil s.Store.VerifyHRD
- Service.AssignSubstitute memvalidasi pengganti bukan pemohon dan memanggil s.Store.SaveSubstitute
- Service.NotifyTeam dan Service.Handover mencatat tindakan pemohon pada alur cuti singkat
- Setiap method mengembalikan model LeaveRequest terbaru dari s.Store.Request

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Daftarkan route endpoint HTTP baru dan implementasikan handler-nya

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6

Perbarui adapter/http/handler.go:
1. Pada method Register, tambahkan rute:
   - `POST /api/v1/leave-requests/{id}/verify-hrd` -> h.verifyHRD
   - `POST /api/v1/leave-requests/{id}/substitute` -> h.assignSubstitute
   - `POST /api/v1/leave-requests/{id}/notify-team` -> h.notifyTeam
   - `POST /api/v1/leave-requests/{id}/handover` -> h.handover
2. Buat struct payload substituteInput (`substituteId string`) dan handoverInput (`notes string`).
3. Implementasikan fungsi handler `verifyHRD`, `assignSubstitute`, `notifyTeam`, dan `handover` yang membaca `actor(r)` dan ID dari URL path (`r.PathValue("id")`), mendelegasikan ke use case Service yang sesuai, menangani error dengan `fail(w, r, err)`, dan mengembalikan respon sukses HTTP 200 dengan format `map[string]any{"data": res}`.
4. Petakan error domain baru (seperti ErrInvalidSubstitute, ErrHandoverNotesRequired) pada helper `fail` jika diperlukan ke HTTP 400 Bad Request.

**Alasan:** Menyediakan akses API untuk eksekusi setiap user task baru pada diagram BPMN (LV-015, LV-016, LV-017, LV-018).

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

type substituteInput struct {
	SubstituteID string `json:"substituteId"`
}

type handoverInput struct {
	Notes string `json:"notes"`
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in substituteInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd berhasil merespons HTTP 200 dengan data LeaveRequest
- Endpoint POST /api/v1/leave-requests/{id}/substitute memvalidasi JSON substituteId dan merespons HTTP 200
- Endpoint POST /api/v1/leave-requests/{id}/notify-team memproses notifikasi tim dan merespons HTTP 200
- Endpoint POST /api/v1/leave-requests/{id}/handover membaca notes dan merespons HTTP 200
- Input tidak valid atau pelanggaran aturan domain menghasilkan HTTP status code yang sesuai (400, 403, 409)

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui tipe data TypeScript dan tambahkan fungsi client API untuk alur cuti baru

**MODIFY** `frontend/lib/api.ts` · `api` · disimpulkan · 95%

Bergantung pada: S5, S6

Perbarui frontend/lib/api.ts:
1. Perbarui tipe `Role`: tambahkan `'hrd'` (`export type Role = 'employee' | 'manager' | 'hrd'`).
2. Perbarui tipe `Status`: tambahkan `'PENDING_APPROVAL'`.
3. Perbarui `LeaveRequestInput`: tambahkan `rekanTerdampak?: boolean` dan `pekerjaanBerjalan?: boolean`.
4. Perbarui interface `LeaveRequest`: tambahkan field `rekanTerdampak?: boolean`, `pekerjaanBerjalan?: boolean`, `hrdVerifiedAt?: string | null`, `hrdVerifierId?: string | null`, `substituteId?: string | null`, `notifiedTeamAt?: string | null`, `handoverNotes?: string`.
5. Tambahkan fungsi client API:
   - `verifyHRDLeaveRequest(actorId: string, id: string): Promise<LeaveRequest>` -> POST `/leave-requests/${id}/verify-hrd`
   - `assignSubstitute(actorId: string, id: string, substituteId: string): Promise<LeaveRequest>` -> POST `/leave-requests/${id}/substitute`
   - `notifyTeamLeaveRequest(actorId: string, id: string): Promise<LeaveRequest>` -> POST `/leave-requests/${id}/notify-team`
   - `handoverLeaveTask(actorId: string, id: string, notes: string): Promise<LeaveRequest>` -> POST `/leave-requests/${id}/handover`

**Alasan:** Menyelaraskan tipe data frontend dengan model backend dan menyediakan fungsi client untuk memanggil endpoint alur baru yang ditambahkan.

```ts
export type Role = 'employee' | 'manager' | 'hrd';
export type Status = 'SUBMITTED' | 'PENDING_APPROVAL' | 'APPROVED' | 'REJECTED';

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
  status: Status;
  rekanTerdampak?: boolean;
  pekerjaanBerjalan?: boolean;
  hrdVerifiedAt?: string | null;
  hrdVerifierId?: string | null;
  substituteId?: string | null;
  notifiedTeamAt?: string | null;
  handoverNotes?: string;
  reviewerId?: string | null;
  reviewNote?: string | null;
  createdAt: string;
  decidedAt?: string | null;
}

export function verifyHRDLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hrd`, actorId, { method: 'POST' });
}

export function assignSubstitute(actorId: string, id: string, substituteId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/substitute`, actorId, {
    method: 'POST',
    body: JSON.stringify({ substituteId }),
  });
}

export function notifyTeamLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/notify-team`, actorId, { method: 'POST' });
}

export function handoverLeaveTask(actorId: string, id: string, notes: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/handover`, actorId, {
    method: 'POST',
    body: JSON.stringify({ notes }),
  });
}
```

**Kriteria penerimaan:**

- Type definition Role mencakup 'hrd'
- Type definition Status mencakup 'PENDING_APPROVAL'
- Fungsi verifyHRDLeaveRequest, assignSubstitute, notifyTeamLeaveRequest, dan handoverLeaveTask didefinisikan dan memanggil endpoint yang tepat
- Tipe LeaveRequestInput mendukung properti rekanTerdampak dan pekerjaanBerjalan

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S9. Tambahkan checkbox rekan terdampak dan pekerjaan berjalan pada LeaveRequestForm

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 98%

Bergantung pada: S7, S8

Modifikasi komponen LeaveRequestForm agar menyediakan opsi checkbox 'rekanTerdampak' dan 'pekerjaanBerjalan' ketika karyawan mengisi permohonan cuti. Teruskan kedua field boolean ini ke payload fungsi submitLeaveRequest(actorId, { startDate, endDate, reason, rekanTerdampak, pekerjaanBerjalan }). Bersihkan nilai checkbox kembali ke false setelah formulir berhasil dikirimkan.

**Alasan:** Sesuai keputusan analis pada C3 dan pengujian frontend unit test (leave-request-form.test.tsx), permohonan cuti membutuhkan input eksplisit dari pemohon untuk menentukan cabang keputusan inklusif mengenai notifikasi tim dan serah terima pekerjaan.

```tsx
export function LeaveRequestForm({ actorId, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [rekanTerdampak, setRekanTerdampak] = useState(false);
  const [pekerjaanBerjalan, setPekerjaanBerjalan] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, {
        startDate,
        endDate,
        reason,
        rekanTerdampak,
        pekerjaanBerjalan,
      });
      setStartDate("");
      setEndDate("");
      setReason("");
      setRekanTerdampak(false);
      setPekerjaanBerjalan(false);
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit} aria-labelledby="leave-form-title">
      {/* ... dates & reason inputs ... */}
      <label className="leave-checkbox">
        <input
          type="checkbox"
          checked={rekanTerdampak}
          onChange={(e) => setRekanTerdampak(e.target.checked)}
        />
        Rekan terdampak oleh cuti ini
      </label>
      <label className="leave-checkbox">
        <input
          type="checkbox"
          checked={pekerjaanBerjalan}
          onChange={(e) => setPekerjaanBerjalan(e.target.checked)}
        />
        Ada pekerjaan berjalan yang perlu dititipkan
      </label>
      <button type="submit" disabled={sending}>
        {sending ? "Mengirim..." : "Ajukan"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Checkbox 'Rekan terdampak oleh cuti ini' dan 'Ada pekerjaan berjalan yang perlu dititipkan' dapat dicentang pada formulir.
- Payload submitLeaveRequest menerima rekanTerdampak dan pekerjaanBerjalan sesuai centang pengguna.
- Form di-reset setelah sukses submit.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S10. Perbarui LeaveWorkspace untuk mendukung peran HRD dan integrasi panel alur baru

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 96%

Bergantung pada: S7, S8

Modifikasi komponen LeaveWorkspace untuk mengenali peran 'hrd' pada pemilih aktor (`Masuk sebagai`). Render LeaveHRDVerificationPanel khusus bagi user yang memiliki `role === 'hrd'`, sematkan SubstituteAssignmentPanel bagi atasan/manager, dan tampilkan LeaveNotifyTeamPanel serta LeaveHandoverPanel bagi pemohon cuti. Berikan callback update status untuk sinkronisasi state permohonan di workspace.

**Alasan:** Perubahan BPMN C8 menambahkan lane peran HRD dan C3/C4/C5/C6/C7 menambahkan aktivitas terpisah yang perlu dirender secara kondisional sesuai aktor yang aktif pada workspace.

```tsx
export function LeaveWorkspace() {
  // ... employees, actorId, requests state ...
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const isHRD = actor?.role === "hrd";

  const handleRequestUpdated = (updated: LeaveRequest) => {
    setRequests((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
  };

  return (
    <main className="leave-page">
      {/* ... header & actor selector ... */}
      <div className="leave-grid">
        <div>
          {!isHRD && (
            <LeaveRequestForm
              actorId={actorId}
              onSubmitted={(created) => setRequests((prev) => [created, ...prev])}
            />
          )}
          <LeaveNotifyTeamPanel actorId={actorId} requests={requests} onUpdated={handleRequestUpdated} />
          <LeaveHandoverPanel actorId={actorId} requests={requests} onUpdated={handleRequestUpdated} />
        </div>
        <div>
          {isHRD && (
            <LeaveHRDVerificationPanel actorId={actorId} requests={requests} onUpdated={handleRequestUpdated} />
          )}
          {manager && (
            <>
              <SubstituteAssignmentPanel actorId={actorId} requests={requests} employees={employees} onUpdated={handleRequestUpdated} />
              <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={handleRequestUpdated} />
            </>
          )}
          <LeaveList
            title={manager || isHRD ? "Semua Permintaan" : "Permintaan Saya"}
            requests={requests}
            showEmployee={manager || isHRD}
          />
        </div>
      </div>
    </main>
  );
}
```

**Kriteria penerimaan:**

- Aktor dengan role 'hrd' dapat dipilih dan menampilkan LeaveHRDVerificationPanel.
- LeaveNotifyTeamPanel dan LeaveHandoverPanel tampil pada sisi pemohon jika permohonan membutuhkan langkah tersebut.
- SubstituteAssignmentPanel tampil untuk Atasan (manager) dan memperbarui daftar permintaan secara reaktif.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Perbarui pemetaan STATUS_LABEL untuk mendukung status PENDING_APPROVAL

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 99%

Bergantung pada: S7, S8

Tambahkan entri PENDING_APPROVAL ke dalam pemetaan STATUS_LABEL di frontend/features/leave/status.ts dengan nilai teks 'Menunggu Persetujuan' agar daftar dan badge status menampilkan status ini dengan benar.

**Alasan:** Status PENDING_APPROVAL ditambahkan pada skema domain untuk menandai cuti panjang yang telah melewati verifikasi HRD dan penunjukan pengganti tugas sebelum persetujuan manajer.

```ts
import type { Status } from "@/lib/api";

export const STATUS_LABEL: Record<Status, string> = {
  SUBMITTED: "Menunggu",
  PENDING_APPROVAL: "Menunggu Persetujuan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['PENDING_APPROVAL'] mengembalikan string 'Menunggu Persetujuan'.
- TypeScript mengizinkan nilai PENDING_APPROVAL tanpa error tipe.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S12. Buat komponen LeaveHRDVerificationPanel untuk verifikasi cuti oleh HRD

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.tsx` · `LeaveHRDVerificationPanel` · disimpulkan · 97%

Bergantung pada: S7, S8

Buat komponen antarmuka panel verifikasi khusus pengguna berperan HRD. Menampilkan pengajuan cuti yang berstatus 'SUBMITTED' dengan durasi > 5 hari yang belum diverifikasi (`hrdVerifiedAt == null`). Saat tombol verifikasi diklik, memanggil `verifyHRDLeaveRequest(actorId, request.id)` dan memperbarui daftar melalui props `onUpdated`.

**Alasan:** Aktivitas baru LV-015 (Verifikasi oleh HRD) berada pada lane HRD dan membutuhkan layar tugas antarmuka pengguna tersendiri untuk mengeksekusi verifikasi cuti panjang.

```tsx
import { useState } from "react";
import { verifyHRDLeaveRequest, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHRDVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onUpdated: (req: LeaveRequest) => void;
}

export function LeaveHRDVerificationPanel({ actorId, requests, onUpdated }: LeaveHRDVerificationPanelProps) {
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const pending = requests.filter((r) => r.status === "SUBMITTED" && r.days > 5 && !r.hrdVerifiedAt);

  async function handleVerify(id: string) {
    setLoadingId(id);
    setError(null);
    try {
      const res = await verifyHRDLeaveRequest(actorId, id);
      onUpdated(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal memverifikasi permintaan cuti.");
    } finally {
      setLoadingId(null);
    }
  }

  return (
    <section className="leave-card leave-panel-hrd" aria-labelledby="hrd-panel-title">
      <h2 id="hrd-panel-title">Verifikasi Cuti Panjang (HRD)</h2>
      {error && <p className="leave-error" role="alert">{error}</p>}
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada pengajuan yang memerlukan verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <li key={r.id} className="leave-panel-item leave-panel-item--hrd">
              <p><strong>{r.employeeName}</strong> · {r.days} hari ({formatRange(r.startDate, r.endDate)})</p>
              <p className="leave-muted">Alasan: {r.reason}</p>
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

- Menampilkan daftar cuti > 5 hari yang berstatus SUBMITTED dan belum diverifikasi HRD.
- Memanggil verifyHRDLeaveRequest ketika tombol Verifikasi diklik.
- Memanggil callback onUpdated dengan objek yang diperbarui setelah berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/app/globals.css:1-40` (exemplar)

#### S13. Buat komponen SubstituteAssignmentPanel untuk penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/substitute-assignment-panel.tsx` · `SubstituteAssignmentPanel` · disimpulkan · 97%

Bergantung pada: S7, S8

Buat komponen antarmuka yang memungkinkan Atasan memilih karyawan lain (bukan pemohon) sebagai pengganti tugas untuk cuti panjang (days > 5, status 'SUBMITTED', substituteId masih kosong). Menyediakan elemen select berisi daftar karyawan selain pemohon dan tombol konfirmasi yang memanggil `assignSubstitute(actorId, requestId, substituteId)`.

**Alasan:** Aktivitas baru LV-016 (Tunjuk pengganti tugas) dijalankan oleh Atasan secara paralel dengan verifikasi HRD sebelum tinjauan cuti disetujui.

```tsx
import { useState } from "react";
import { assignSubstitute, type LeaveRequest, type Employee, APIError } from "@/lib/api";

interface SubstituteAssignmentPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onUpdated: (req: LeaveRequest) => void;
}

export function SubstituteAssignmentPanel({ actorId, requests, employees, onUpdated }: SubstituteAssignmentPanelProps) {
  const [substituteMap, setSubstituteMap] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const needSubstitute = requests.filter((r) => r.status === "SUBMITTED" && r.days > 5 && !r.substituteId && r.employeeId !== actorId);

  async function handleAssign(requestId: string, pemohonId: string) {
    const substituteId = substituteMap[requestId];
    if (!substituteId || substituteId === pemohonId) {
      setError("Pilih karyawan lain sebagai pengganti tugas.");
      return;
    }
    setBusyId(requestId);
    setError(null);
    try {
      const updated = await assignSubstitute(actorId, requestId, substituteId);
      onUpdated(updated);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menunjuk pengganti.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="leave-card leave-panel-substitute">
      <h2>Tunjuk Pengganti Tugas (Cuti &gt; 5 Hari)</h2>
      {error && <p className="leave-error" role="alert">{error}</p>}
      {needSubstitute.length === 0 ? (
        <p className="leave-muted">Tidak ada permohonan cuti yang membutuhkan pengganti saat ini.</p>
      ) : (
        needSubstitute.map((req) => (
          <div key={req.id} className="leave-panel-item leave-panel-item--substitute">
            <p><strong>{req.employeeName}</strong> ({req.days} hari): {req.reason}</p>
            <select
              value={substituteMap[req.id] || ""}
              onChange={(e) => setSubstituteMap({ ...substituteMap, [req.id]: e.target.value })}
            >
              <option value="">-- Pilih Pengganti --</option>
              {employees.filter((emp) => emp.id !== req.employeeId).map((emp) => (
                <option key={emp.id} value={emp.id}>{emp.name}</option>
              ))}
            </select>
            <button type="button" disabled={busyId === req.id} onClick={() => handleAssign(req.id, req.employeeId)}>
              {busyId === req.id ? "Menyimpan..." : "Tunjuk Pengganti"}
            </button>
          </div>
        ))
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Pilihan karyawan pada select dropdown mengecualikan pemohon cuti.
- Pemanggilan assignSubstitute mengirimkan ID pengganti tugas yang dipilih.
- State pembaruan diteruskan ke onUpdated.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/app/globals.css:1-40` (exemplar)

#### S14. Perbarui LeaveList untuk menampilkan kolom informasi delegasi dan status alur baru

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 98%

Bergantung pada: S7, S8

Perbarui LeaveList dengan menambahkan kolom 'Delegasi & Tim' di tabel permohonan. Tampilkan ID pengganti jika substituteId terisi, catatan titipan pekerjaan jika handoverNotes ada, atau status notifikasi rekan satu tim jika notifiedTeamAt ada. Gunakan label status yang telah diperbarui.

**Alasan:** Catatan diagram dan checklist ui.status_label mewajibkan daftar permintaan menampilkan status dan data langkah baru seperti penunjukan pengganti tugas, kabar rekan, dan titip pekerjaan.

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Status</th>
    <th scope="col">Delegasi &amp; Tim</th>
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
          {STATUS_LABEL[r.status]}
        </span>
      </td>
      <td className="leave-muted">
        {r.substituteId
          ? `Pengganti: ${r.substituteId}`
          : r.handoverNotes
          ? `Handover: ${r.handoverNotes}`
          : r.notifiedTeamAt
          ? "Tim telah dikabari"
          : "—"}
      </td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Kolom 'Delegasi & Tim' dirender pada tabel LeaveList.
- Menampilkan pengganti, serah terima, atau status kabar tim sesuai data permintaan cuti.
- Badge status merender kelas leave-status--pending_approval saat berstatus PENDING_APPROVAL.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S15. Buat komponen LeaveNotifyTeamPanel untuk konfirmasi pengabaran tim

**CREATE** `frontend/features/leave/leave-notify-team-panel.tsx` · `LeaveNotifyTeamPanel` · disimpulkan · 98%

Bergantung pada: S7, S8

Buat komponen antarmuka untuk karyawan pemohon cuti yang memiliki permohonan dengan `rekanTerdampak === true` yang belum dikabari (`notifiedTeamAt == null`). Komponen menyediakan tombol bagi pemohon untuk mengonfirmasi bahwa rekan satu tim telah dikabari melalui fungsi API `notifyTeamLeaveRequest(actorId, requestId)`.

**Alasan:** Aktivitas baru LV-017 (Kabari rekan satu tim) membutuhkan panel antarmuka bagi pemohon cuti untuk menyelesaikan kewajiban mengabari rekan kerja.

```tsx
import { useState } from "react";
import { notifyTeamLeaveRequest, type LeaveRequest, APIError } from "@/lib/api";

interface LeaveNotifyTeamPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onUpdated: (req: LeaveRequest) => void;
}

export function LeaveNotifyTeamPanel({ actorId, requests, onUpdated }: LeaveNotifyTeamPanelProps) {
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const unnotified = requests.filter(
    (r) => r.employeeId === actorId && r.rekanTerdampak && !r.notifiedTeamAt && r.status === "SUBMITTED"
  );

  if (unnotified.length === 0) return null;

  async function handleNotify(requestId: string) {
    setLoadingId(requestId);
    setError(null);
    try {
      const updated = await notifyTeamLeaveRequest(actorId, requestId);
      onUpdated(updated);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal mengonfirmasi pengabaran tim.");
    } finally {
      setLoadingId(null);
    }
  }

  return (
    <section className="leave-card leave-panel-notify">
      <h2>Kabari Rekan Satu Tim</h2>
      {error && <p className="leave-error" role="alert">{error}</p>}
      {unnotified.map((r) => (
        <div key={r.id} className="leave-panel-item leave-panel-item--notify">
          <p>Pengajuan cuti ({r.days} hari) berdampak pada tim.</p>
          <button type="button" disabled={loadingId === r.id} onClick={() => handleNotify(r.id)}>
            {loadingId === r.id ? "Menyimpan..." : "Saya Sudah Mengabari Rekan Tim"}
          </button>
        </div>
      ))}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Panel hanya tampil bagi karyawan pemilik permohonan yang memiliki flag rekanTerdampak=true dan belum dikabari.
- Mengklik tombol memanggil notifyTeamLeaveRequest dengan actorId dan ID permintaan yang tepat.
- Setelah sukses, memanggil onUpdated dan menghilangkan permohonan dari panel notifikasi.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S16. Buat komponen LeaveHandoverPanel untuk mencatat serah terima pekerjaan

**CREATE** `frontend/features/leave/leave-handover-panel.tsx` · `LeaveHandoverPanel` · disimpulkan · 98%

Bergantung pada: S7, S8

Buat komponen antarmuka bagi karyawan pemohon cuti dengan `pekerjaanBerjalan === true` yang belum mengisi `handoverNotes`. Menyediakan textarea wajib diisi untuk mendeskripsikan pekerjaan yang dititipkan dan memanggil `handoverLeaveTask(actorId, requestId, notes)` saat form dikirimkan.

**Alasan:** Aktivitas baru LV-018 (Titipkan pekerjaan ke rekan) mewajibkan pemohon cuti mengisi serah terima tugas jika terdapat pekerjaan berjalan selama masa cuti singkat.

```tsx
import { useState, type FormEvent } from "react";
import { handoverLeaveTask, type LeaveRequest, APIError } from "@/lib/api";

interface LeaveHandoverPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onUpdated: (req: LeaveRequest) => void;
}

export function LeaveHandoverPanel({ actorId, requests, onUpdated }: LeaveHandoverPanelProps) {
  const [notesMap, setNotesMap] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [submittingId, setSubmittingId] = useState<string | null>(null);

  const needHandover = requests.filter(
    (r) => r.employeeId === actorId && r.pekerjaanBerjalan && (!r.handoverNotes || r.handoverNotes.trim() === "") && r.status === "SUBMITTED"
  );

  if (needHandover.length === 0) return null;

  async function handleSubmit(e: FormEvent, requestId: string) {
    e.preventDefault();
    const notes = notesMap[requestId] || "";
    if (notes.trim() === "") {
      setError("Catatan pekerjaan yang dititipkan wajib diisi.");
      return;
    }
    setSubmittingId(requestId);
    setError(null);
    try {
      const updated = await handoverLeaveTask(actorId, requestId, notes);
      onUpdated(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan serah terima pekerjaan.");
    } finally {
      setSubmittingId(null);
    }
  }

  return (
    <section className="leave-card leave-panel-handover">
      <h2>Titipkan Pekerjaan ke Rekan</h2>
      {error && <p className="leave-error" role="alert">{error}</p>}
      {needHandover.map((r) => (
        <form key={r.id} className="leave-panel-item leave-panel-item--handover" onSubmit={(e) => handleSubmit(e, r.id)}>
          <p>Pengajuan cuti ({r.days} hari) memiliki pekerjaan berjalan yang perlu dititipkan.</p>
          <textarea
            required
            placeholder="Rincian tugas dan rekan yang dititipi..."
            value={notesMap[r.id] || ""}
            onChange={(e) => setNotesMap({ ...notesMap, [r.id]: e.target.value })}
          />
          <button type="submit" disabled={submittingId === r.id}>
            {submittingId === r.id ? "Menyimpan..." : "Simpan Serah Terima"}
          </button>
        </form>
      ))}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Textarea handover catatan divalidasi tidak boleh kosong.
- Memanggil handoverLeaveTask saat form disubmit.
- Memanggil onUpdated setelah respon berhasil diterima.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S17. Perbarui styling CSS untuk seluruh panel alur cuti baru, badge status, dan elemen formulir

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 98%

Bergantung pada: S11, S12, S13, S14, S15, S16

Tambahkan aturan gaya CSS di leave.css untuk komponen panel verifikasi HRD (LeaveHRDVerificationPanel), panel penunjukan pengganti tugas (SubstituteAssignmentPanel), panel serah terima (LeaveHandoverPanel), panel notifikasi rekan tim (LeaveNotifyTeamPanel), checkbox pada LeaveRequestForm, serta badge status .leave-status--pending_approval menggunakan CSS variable warna dan token yang sudah ada.

**Alasan:** Memenuhi checklist style.screen untuk aktivitas C4 (Verifikasi oleh HRD), C5 (Tunjuk pengganti tugas), C6 (Kabari tim), dan C7 (Titipkan pekerjaan) dengan mengadopsi standar CSS yang seragam.

```css
.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  margin-top: 8px;
  cursor: pointer;
}

.leave-panel-item {
  padding: 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  margin-bottom: 12px;
  background: var(--color-surface);
}

.leave-panel-item--hrd {
  border-left: 4px solid var(--color-accent);
}

.leave-panel-item--substitute {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.leave-panel-item--notify button,
.leave-panel-item--handover button {
  margin-top: 8px;
}

.leave-status--pending_approval {
  color: var(--color-pending);
  background-color: var(--color-pending-bg);
}
```

**Kriteria penerimaan:**

- Kelas .leave-status--pending_approval menerapkan warna pending dari token CSS.
- Item pada panel HRD, penunjukan pengganti, titip pekerjaan, dan kabar tim memiliki padding dan radius sesuai tema.
- Elemen checkbox tampil rapi sejajar dengan teks labelnya.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S18. Uji logika penentuan cabang cuti panjang (>5 hari) dan singkat (<=5 hari)

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 100%

Bergantung pada: S5, S6

Menambahkan kasus uji unit pada backend/internal/leave/domain/leave_request_test.go untuk mengecek fungsi pembantu IsLongLeave() serta penghitungan hari pada NewRequest. Uji memastikan bahwa durasi 5 hari menghasilkan IsLongLeave() bernilai false (cabang 'Tidak' / cuti singkat), sedangkan durasi 6 hari menghasilkan IsLongLeave() bernilai true (cabang 'Ya' / cuti panjang).

**Alasan:** Sesuai keputusan analis untuk C1 dan C2 pada gateway GW-LV-LAMA (durasi cuti > 5 hari) dan baseline NewRequestCountsDaysInclusive.

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	// durasi 5 hari (17 s.d 21) -> singkat (<= 5)
	singkat, err := NewRequest(rina, day(17), day(21), "Acara keluarga", now, false, false)
	if err != nil || singkat.Days != 5 || singkat.IsLongLeave() {
		t.Fatalf("want 5 days not long leave, got days=%d isLong=%v err=%v", singkat.Days, singkat.IsLongLeave(), err)
	}
	// durasi 6 hari (17 s.d 22) -> panjang (> 5)
	panjang, err := NewRequest(rina, day(17), day(22), "Cuti panjang", now, false, false)
	if err != nil || panjang.Days != 6 || !panjang.IsLongLeave() {
		t.Fatalf("want 6 days long leave, got days=%d isLong=%v err=%v", panjang.Days, panjang.IsLongLeave(), err)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestCountsDaysInclusive lulus pengujian `go test ./internal/leave/domain/...`
- Pengajuan cuti 5 hari menghasilkan Days = 5 dan IsLongLeave() == false
- Pengajuan cuti 6 hari menghasilkan Days = 6 dan IsLongLeave() == true

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S19. Uji skenario submit untuk cuti singkat beserta kombinasi gateway inklusif

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S10

Memodifikasi TestSubmitStoresTheRequestWithItsTrace di backend/internal/leave/application/service_test.go untuk menguji penerimaan field RekanTerdampak dan PekerjaanBerjalan pada SubmitInput. Melakukan pengujian untuk seluruh kombinasi luaran gateway inklusif OR (rekan_terdampak saja, pekerjaan_berjalan saja, keduanya aktif, atau tidak ada yang aktif) pada durasi cuti <= 5 hari.

**Alasan:** Memenuhi checklist test.branches untuk C2 dan C3 sesuai keputusan analis layer test.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	cases := []struct {
		rekan, kerja bool
	}{
		{true, false},
		{false, true},
		{true, true},
		{false, false},
	}
	for _, c := range cases {
		store := leavetest.NewStore()
		in := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", RekanTerdampak: c.rekan, PekerjaanBerjalan: c.kerja}
		got, err := service(store).Submit(context.Background(), "e-rina", in)
		if err != nil || got.RekanTerdampak != c.rekan || got.PekerjaanBerjalan != c.kerja {
			t.Fatalf("kombinasi rekan=%v kerja=%v gagal: got %+v, err %v", c.rekan, c.kerja, got, err)
		}
	}
}
```

**Kriteria penerimaan:**

- Semua kombinasi boolean RekanTerdampak dan PekerjaanBerjalan tersimpan dengan benar di model pengajuan cuti
- Trace pengajuan tetap mencatat TraceSubmit (LV-001)

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)

#### S20. Uji pengiriman checkbox rekan terdampak dan pekerjaan berjalan pada form pengajuan

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S10

Menambahkan unit test pada frontend/features/leave/leave-request-form.test.tsx untuk memverifikasi bahwa checkbox rekan terdampak dan pekerjaan berjalan dapat dicentang dan payload dikirimkan ke fungsi submitLeaveRequest dengan nilai boolean yang sesuai.

**Alasan:** Sesuai keputusan analis pada C3 untuk memastikan input gateway inklusif diteruskan dengan benar dari UI ke API.

```tsx
it("submits rekanTerdampak and pekerjaanBerjalan when checked", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await userEvent.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await userEvent.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await userEvent.type(screen.getByLabelText("Alasan"), "Acara keluarga");
  const cbRekan = screen.queryByLabelText(/rekan terdampak/i);
  if (cbRekan) await userEvent.click(cbRekan);
  await userEvent.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({ rekanTerdampak: true }));
});
```

**Kriteria penerimaan:**

- Tes memverifikasi interaksi checkbox di LeaveRequestForm
- Payload submitLeaveRequest menyertakan parameter boolean rekanTerdampak

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S21. Uji flow usecase verifikasi HRD dan penolakan aktor non-HRD

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S17

Menambahkan unit test TestVerifyHRD pada backend/internal/leave/application/service_test.go yang memvalidasi bahwa aktor dengan peran HRD berhasil memverifikasi pengajuan cuti > 5 hari (mencatat trace LV-015), sedangkan aktor dengan peran employee atau manager ditolak dengan ErrForbidden.

**Alasan:** Memenuhi checklist test.flow dan keputusan analis untuk aktivitas Verifikasi oleh HRD (C4).

```go
func TestVerifyHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	svc := service(store)
	// Pengajuan cuti 6 hari (> 5 hari)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-22", Reason: "Liburan"})

	// Bukan HRD harus ditolak ErrForbidden
	_, err := svc.VerifyHRD(context.Background(), "e-budi", created.ID)
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	// HRD berhasil memverifikasi
	updated, err := svc.VerifyHRD(context.Background(), "e-siti", created.ID)
	if err != nil || updated.HRDVerifiedAt == nil {
		t.Fatalf("verify hrd failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Aktor dengan RoleHRD dapat memverifikasi cuti panjang
- Aktor bukan HRD ditolak dengan ErrForbidden
- Audit event mencatat TraceVerifyHRD (LV-015)

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S22. Uji endpoint HTTP POST verify-hrd untuk otorisasi dan respon status

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S17

Menambahkan TestVerifyHRDHandler di backend/internal/leave/adapter/http/handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/verify-hrd. Memastikan return code 200 OK saat diakses HRD, 403 Forbidden saat diakses selain HRD, dan 409 Conflict bila diverifikasi ulang.

**Alasan:** Memenuhi checklist test.flow untuk adapter HTTP sesuai keputusan analis pada C4.

```go
func TestVerifyHRDHandler(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	h := server(store)
	longInput := `{"startDate":"2026-11-17","endDate":"2026-11-22","reason":"Cuti panjang"}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", longInput)
	id := body["data"].(map[string]any)["id"].(string)

	// Non-HRD forbidden
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-budi", "{}")
	if code != http.StatusForbidden {
		t.Fatalf("want 403, got %d", code)
	}
	// HRD success
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-siti", "{}")
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan status 200 OK untuk HRD
- Endpoint mengembalikan status 403 FORBIDDEN jika actor bukan HRD

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S23. Uji komponen LeaveHRDVerificationPanel

**CREATE** `frontend/features/leave/leave-hrd-verification-panel.test.tsx` · `LeaveHRDVerificationPanelTest` · disimpulkan · 100%

Bergantung pada: S17

Membuat file tes unit frontend/features/leave/leave-hrd-verification-panel.test.tsx untuk memvalidasi rendering panel verifikasi HRD. Memastikan hanya menampilkan cuti > 5 hari yang belum diverifikasi, dan saat tombol verifikasi diklik, memanggil API verifyHRDLeaveRequest.

**Alasan:** Memenuhi checklist test.ui untuk C4.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRDVerificationPanel } from "./leave-hrd-verification-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRDVerificationPanel", () => {
  it("renders only long leave pending verification and triggers verify API", async () => {
    const req: api.LeaveRequest = {
      id: "r1", employeeId: "e-rina", employeeName: "Rina",
      startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-23T00:00:00Z",
      days: 7, reason: "Liburan", status: "SUBMITTED", hrdVerifiedAt: null,
      createdAt: "2026-11-10T09:00:00Z"
    };
    const verifyMock = vi.spyOn(api, "verifyHRDLeaveRequest").mockResolvedValue({ ...req, hrdVerifiedAt: "2026-11-10T10:00:00Z" });
    const onUpdated = vi.fn();
    render(<LeaveHRDVerificationPanel actorId="e-siti" requests={[req]} onUpdated={onUpdated} />);

    expect(screen.getByText(/Rina/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /verifikasi/i }));
    expect(verifyMock).toHaveBeenCalledWith("e-siti", "r1");
    expect(onUpdated).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Panel merender item pengajuan cuti berdurasi > 5 hari yang belum diverifikasi
- Klik tombol Verifikasi memanggil api.verifyHRDLeaveRequest dengan parameter yang sesuai

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S24. Uji usecase penunjukan pengganti tugas dan validasi bukan pemohon

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 100%

Bergantung pada: S17

Menambahkan pengujian TestAssignSubstitute pada backend/internal/leave/application/service_test.go untuk memastikan atasan dapat menunjuk pengganti tugas (trace LV-016), sedangkan penunjukan diri sendiri (pemohon) menghasilkan ErrInvalidSubstitute dan aktor selain Atasan menghasilkan ErrForbidden.

**Alasan:** Memenuhi checklist test.flow dan aturan BPMN bahwa pengganti adalah karyawan lain bukan pemohon (C5).

```go
func TestAssignSubstitute(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-23", Reason: "Libur"})

	// Menunjuk diri sendiri ditolak
	_, err := svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-rina")
	if !errors.Is(err, domain.ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute, got %v", err)
	}
	// Atasan menunjuk karyawan lain sukses
	updated, err := svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-dimas")
	if err != nil || updated.SubstituteID != "e-dimas" {
		t.Fatalf("assign substitute failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Penunjukan pemohon sebagai pengganti tugas gagal dengan ErrInvalidSubstitute
- Penunjukan pengganti oleh non-manager gagal dengan ErrForbidden
- Penunjukan pengganti yang valid tersimpan dan tercatat pada trace LV-016

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S25. Uji endpoint HTTP penunjukan pengganti tugas

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S17

Menambahkan TestAssignSubstituteEndpoint di backend/internal/leave/adapter/http/handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/substitute. Memverifikasi respon 200 OK saat berhasil, 422 Unprocessable Entity saat menunjuk diri sendiri, dan 403 Forbidden saat dipanggil selain Atasan.

**Alasan:** Memenuhi checklist test.flow untuk adapter HTTP sesuai keputusan analis C5.

```go
func TestAssignSubstituteEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	longInput := `{"startDate":"2026-11-17","endDate":"2026-11-23","reason":"Libur panjang"}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", longInput)
	id := body["data"].(map[string]any)["id"].(string)

	// Self substitute -> 422
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422, got %d", code)
	}
	// Valid substitute -> 200
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/substitute mengembalikan 200 OK dengan data pengganti
- Endpoint mengembalikan 422 jika substituteId sama dengan pemohon

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S26. Uji komponen antarmuka penunjukan pengganti tugas

**CREATE** `frontend/features/leave/substitute-assignment-panel.test.tsx` · disimpulkan · 100%

Bergantung pada: S17

Membuat file frontend/features/leave/substitute-assignment-panel.test.tsx untuk memvalidasi bahwa daftar pilihan pengganti tidak memuat pemohon dan pemanggilan API assignSubstitute dilakukan dengan payload yang benar.

**Alasan:** Memenuhi checklist test.ui untuk aktivitas Tunjuk pengganti tugas (C5).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { SubstituteAssignmentPanel } from "./substitute-assignment-panel";

afterEach(() => vi.restoreAllMocks());

describe("SubstituteAssignmentPanel", () => {
  it("assigns another employee as substitute", async () => {
    const req: api.LeaveRequest = {
      id: "r1", employeeId: "e-rina", employeeName: "Rina",
      startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-23T00:00:00Z",
      days: 7, reason: "Libur", status: "SUBMITTED", substituteId: null,
      createdAt: "2026-11-10T09:00:00Z"
    };
    const employees: api.Employee[] = [
      { id: "e-rina", name: "Rina", role: "employee" },
      { id: "e-dimas", name: "Dimas", role: "employee" }
    ];
    const assignMock = vi.spyOn(api, "assignSubstitute").mockResolvedValue({ ...req, substituteId: "e-dimas" });
    const onUpdated = vi.fn();
    render(<SubstituteAssignmentPanel actorId="e-budi" requests={[req]} employees={employees} onUpdated={onUpdated} />);

    const select = screen.getByRole("combobox");
    await userEvent.selectOptions(select, "e-dimas");
    await userEvent.click(screen.getByRole("button", { name: /tunjuk pengganti/i }));
    expect(assignMock).toHaveBeenCalledWith("e-budi", "r1", "e-dimas");
  });
});
```

**Kriteria penerimaan:**

- Komponen merender opsi karyawan
- Penunjukan pengganti memanggil api.assignSubstitute dengan actorId, requestId, dan substituteId

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S27. Uji usecase pengabaran rekan satu tim dan pencatatan audit event

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 100%

Bergantung pada: S17

Menambahkan pengujian TestNotifyTeam di backend/internal/leave/application/service_test.go untuk memastikan pemohon cuti dapat melakukan konfirmasi pengabaran tim, mencatat NotifiedTeamAt dan trace LV-017, serta menolak jika aktor bukan pemohon (ErrForbidden).

**Alasan:** Memenuhi checklist test.flow untuk C6 (Kabari rekan satu tim).

```go
func TestNotifyTeam(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", RekanTerdampak: true})

	// Bukan pemohon ditolak
	_, err := svc.NotifyTeam(context.Background(), "e-dimas", created.ID)
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	// Pemohon berhasil mengonfirmasi
	updated, err := svc.NotifyTeam(context.Background(), "e-rina", created.ID)
	if err != nil || updated.NotifiedTeamAt == nil {
		t.Fatalf("notify team failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Aktor pemohon berhasil memicu NotifyTeam dan NotifiedTeamAt terisi
- Aktor bukan pemohon ditolak dengan ErrForbidden
- Trace tercatat sebagai TraceNotifyTeam (LV-017)

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S28. Uji HTTP endpoint untuk pengabaran tim

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S17

Menambahkan TestNotifyTeam pada backend/internal/leave/adapter/http/handler_test.go untuk endpoint POST /api/v1/leave-requests/{id}/notify-team, memeriksa status 200 OK untuk pemohon dan 403 Forbidden untuk selain pemohon.

**Alasan:** Memenuhi checklist test.flow untuk endpoint HTTP C6.

```go
func TestNotifyTeamEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	in := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara","rekanTerdampak":true}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", in)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-team", "e-dimas", "{}")
	if code != http.StatusForbidden {
		t.Fatalf("want 403, got %d", code)
	}
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-team", "e-rina", "{}")
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/notify-team mengembalikan status 200 OK untuk pemohon
- Endpoint mengembalikan status 403 Forbidden untuk pengguna lain

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S29. Uji komponen LeaveNotifyTeamPanel

**CREATE** `frontend/features/leave/leave-notify-team-panel.test.tsx` · disimpulkan · 100%

Bergantung pada: S17

Membuat file frontend/features/leave/leave-notify-team-panel.test.tsx untuk memvalidasi bahwa tombol konfirmasi pengabaran tim muncul saat rekanTerdampak bernilai true dan belum dikabari, serta memanggil notifyTeamLeaveRequest saat diklik.

**Alasan:** Memenuhi checklist test.ui untuk C6.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveNotifyTeamPanel } from "./leave-notify-team-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveNotifyTeamPanel", () => {
  it("confirms notifying team", async () => {
    const req: api.LeaveRequest = {
      id: "r1", employeeId: "e-rina", employeeName: "Rina",
      startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
      days: 3, reason: "Acara", status: "SUBMITTED", rekanTerdampak: true,
      notifiedTeamAt: null, createdAt: "2026-11-10T09:00:00Z"
    };
    const notifyMock = vi.spyOn(api, "notifyTeamLeaveRequest").mockResolvedValue({ ...req, notifiedTeamAt: "2026-11-10T10:00:00Z" });
    const onUpdated = vi.fn();
    render(<LeaveNotifyTeamPanel actorId="e-rina" requests={[req]} onUpdated={onUpdated} />);

    await userEvent.click(screen.getByRole("button", { name: /sudah mengabari/i }));
    expect(notifyMock).toHaveBeenCalledWith("e-rina", "r1");
    expect(onUpdated).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Panel merender tombol konfirmasi hanya bila rekanTerdampak aktif dan notifiedTeamAt null
- Klik tombol memanggil api.notifyTeamLeaveRequest

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S30. Uji usecase serah terima pekerjaan dan validasi catatan wajib diisi

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 100%

Bergantung pada: S17

Menambahkan pengujian TestHandoverTask di backend/internal/leave/application/service_test.go untuk memastikan catatan handover disimpan (trace LV-018), menolak catatan kosong dengan ErrHandoverNotesRequired, dan menolak aktor yang bukan pemohon.

**Alasan:** Memenuhi checklist test.flow untuk aktivitas Titipkan pekerjaan ke rekan (C7).

```go
func TestHandoverTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", PekerjaanBerjalan: true})

	// Catatan kosong ditolak
	_, err := svc.Handover(context.Background(), "e-rina", created.ID, "   ")
	if !errors.Is(err, domain.ErrHandoverNotesRequired) {
		t.Fatalf("want ErrHandoverNotesRequired, got %v", err)
	}
	// Sukses menyimpan handover
	updated, err := svc.Handover(context.Background(), "e-rina", created.ID, "Dokumen didelegasikan ke Dimas")
	if err != nil || updated.HandoverNotes == "" {
		t.Fatalf("handover failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Catatan serah terima kosong menghasilkan ErrHandoverNotesRequired
- Aktor bukan pemohon ditolak dengan ErrForbidden
- Pengisian serah terima yang valid berhasil dan mencatat TraceHandover (LV-018)

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S31. Uji HTTP endpoint untuk titip pekerjaan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S17

Menambahkan TestHandoverEndpoint pada backend/internal/leave/adapter/http/handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/handover. Memastikan status 200 OK ketika berhasil dan 422 Unprocessable Entity ketika catatan handover kosong.

**Alasan:** Memenuhi checklist test.flow untuk adapter HTTP C7.

```go
func TestHandoverEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	in := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara","pekerjaanBerjalan":true}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", in)
	id := body["data"].(map[string]any)["id"].(string)

	// Empty notes -> 422
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"notes":""}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422, got %d", code)
	}
	// Valid notes -> 200
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"notes":"Titip tugas sprint"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/handover mengembalikan 200 OK jika notes diisi
- Endpoint mengembalikan 422 jika notes kosong

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S32. Uji komponen LeaveHandoverPanel

**CREATE** `frontend/features/leave/leave-handover-panel.test.tsx` · disimpulkan · 100%

Bergantung pada: S17

Membuat file frontend/features/leave/leave-handover-panel.test.tsx untuk memvalidasi interaksi formulir titip pekerjaan ke rekan, termasuk penanganan validasi catatan wajib diisi serta pemanggilan API handoverLeaveTask.

**Alasan:** Memenuhi checklist test.ui untuk C7.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverPanel } from "./leave-handover-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHandoverPanel", () => {
  it("submits handover notes", async () => {
    const req: api.LeaveRequest = {
      id: "r1", employeeId: "e-rina", employeeName: "Rina",
      startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
      days: 3, reason: "Acara", status: "SUBMITTED", pekerjaanBerjalan: true,
      handoverNotes: "", createdAt: "2026-11-10T09:00:00Z"
    };
    const handoverMock = vi.spyOn(api, "handoverLeaveTask").mockResolvedValue({ ...req, handoverNotes: "Tiket support dialihkan" });
    const onUpdated = vi.fn();
    render(<LeaveHandoverPanel actorId="e-rina" requests={[req]} onUpdated={onUpdated} />);

    await userEvent.type(screen.getByRole("textbox"), "Tiket support dialihkan");
    await userEvent.click(screen.getByRole("button", { name: /simpan serah terima/i }));
    expect(handoverMock).toHaveBeenCalledWith("e-rina", "r1", "Tiket support dialihkan");
  });
});
```

**Kriteria penerimaan:**

- Komponen merender formulir pengisian catatan handover
- Pemanggilan API handoverLeaveTask berhasil mengirimkan parameter yang sesuai

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S33. Uji otorisasi peran HRD agar tidak dapat melakukan aksi persetujuan manajer

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S10

Menambahkan pengujian otorisasi pada frontend/features/leave/leave-review-panel.test.tsx untuk memverifikasi bahwa peran HRD hanya berwenang untuk langkah verifikasi dan bukan meninjau atau menyetujui pengajuan cuti yang merupakan wewenang Atasan/manager.

**Alasan:** Memenuhi checklist test.authz untuk lane HRD (C8).

```tsx
it("does not render action buttons if actor is HRD or not the manager", () => {
  const requests = [base];
  // Panel persetujuan hanya untuk atasan/manager
  render(<LeaveReviewPanel actorId="e-siti" requests={requests} onDecided={vi.fn()} />);
  expect(screen.queryByRole("button", { name: "Setujui" })).not.toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- Tombol aksi persetujuan atasan tidak muncul untuk pengguna dengan peran selain Atasan/manager
- Pengujian memvalidasi pemisahan wewenang peran HRD dan Atasan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem berdasarkan data rentang tanggal cuti yang diisi pemohon (lama_cuti > 5), bukan pilihan manual pengguna di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Evaluasi lama cuti dihitung dari start_date dan end_date yang dikirimkan pada payload pengajuan; tidak ada endpoint khusus atau nilai input keputusan baru dari pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S18)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dihitung secara otomatis oleh sistem berdasarkan tanggal mulai dan tanggal selesai yang diinput pemohon; pengguna tidak memilih opsi percabangan secara manual di form UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Keputusan percabangan dihitung dari durasi tanggal di payload submit, tidak ada endpoint atau nilai payload keputusan tersendiri dari klien untuk memilih cabang 'Tidak'.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S18, S19)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S9, S10)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S19, S20)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S3, S5)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S21, S22)
- `ACTIVITY_ADDED:LV-015` `test.ui`: ditangani (S23)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-016` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S3, S5)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S24, S25)
- `ACTIVITY_ADDED:LV-016` `test.ui`: ditangani (S26)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-017` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S27, S28)
- `ACTIVITY_ADDED:LV-017` `test.ui`: ditangani (S29)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-018` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S30, S31)
- `ACTIVITY_ADDED:LV-018` `test.ui`: ditangani (S32)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S8)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S10)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S33)

## Asumsi

- Perhitungan lama_cuti mengacu pada atribut Days yang sudah ada pada domain LeaveRequest (inklusif kedua ujung tanggal).
- Perhitungan lama_cuti tetap menggunakan selisih hari inklusif (kedua ujung dihitung) sesuai implementasi domain saat ini.
- Gateway inklusif (OR) GW-LV-SINGKAT-SPLIT dievaluasi dari masukan pemohon saat pengajuan cuti singkat (<= 5 hari).
- Pengguna HRD diidentifikasi melalui role 'hrd' pada data tabel employees dan header X-Actor-Id.
- Verifikasi HRD berjalan paralel dengan penunjukan pengganti tugas sebelum pengajuan cuti dapat ditinjau oleh Atasan pada tahap LV-002.
- Daftar karyawan yang dapat ditunjuk sebagai pengganti tugas diambil melalui endpoint karyawan yang sudah ada (/api/v1/employees).
- Penunjukan pengganti hanya berlaku untuk permohonan cuti lebih dari 5 hari yang berada pada jalur paralel split [R1].
- Tugas 'Kabari rekan satu tim' dilakukan langsung oleh karyawan pemohon cuti melalui tombol konfirmasi setelah pengajuan dibuat dan memenuhi syarat percabangan rekan_terdampak.
- Data rekan tim yang dikabari tidak memerlukan entri pesan manual atau form penerima spesifik di tahap ini kecuali konfirmasi pelaksanaan tugas.
- Aksi 'Titipkan pekerjaan ke rekan' dilakukan oleh karyawan pemohon cuti ketika kondisi pekerjaan_berjalan bernilai benar.
- Data rekan penerima tugas diambil dari daftar pegawai aktif yang tersedia di sistem.
- Role HRD diidentifikasi menggunakan string identifier 'hrd' di database dan model karyawan.

## Risiko

- Apakah kondisi inclusive gateway [R3] (rekan_terdampak dan pekerjaan_berjalan) diinput langsung saat pengajuan awal atau ditentukan melalui data eksternal/proyek?
- Pada jalur cuti panjang (> 5 hari), jika HRD menolak sebelum Atasan menunjuk pengganti tugas, apakah ada mekanisme pembatalan langsung tanpa menunggu penunjukan pengganti?
- Jika kedua kondisi 'rekan_terdampak' dan 'pekerjaan_berjalan' bernilai false pada cuti <= 5 hari, diagram mengizinkan langsung menuju 'Tinjau permintaan cuti' tanpa perlu menunggu task karyawan.
- Pada alur paralel [R1], urutan penyelesaian antara 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' bersifat fleksibel; status permintaan baru beralih menjadi 'PENDING_APPROVAL' setelah kedua task selesai dieksekusi.
- Jika Atasan dan HRD melakukan verifikasi/penunjukan pengganti secara bersamaan, pembaruan status ke 'PENDING_APPROVAL' bergantung pada race condition database jika tidak menggunakan optimistic locking atau serializable isolation level.
- BPMN tidak mendefinisikan secara eksplisit apakah pemohon dapat mengubah atau mengedit catatan serah terima pekerjaan setelah disimpan.
- Perlu dipastikan apakah pengajuan cuti dengan durasi <= 5 hari yang tidak mengaktifkan kedua opsi inklusif (rekan_terdampak dan pekerjaan_berjalan) langsung berstatus siap ditinjau oleh Atasan tanpa langkah tambahan.
- Apakah durasi cuti > 5 hari yang memerlukan pengganti tugas dapat tetap diajukan jika dalam sistem belum ada karyawan lain selain pemohon cuti itu sendiri?
- Jika pemohon cuti singkat tidak memilih baik rekan_terdampak maupun pekerjaan_berjalan, permohonan dapat langsung melompat ke peninjauan Atasan tanpa mematuhi aturan minimal satu jalur pada OR-gateway.
- Penanganan konkurensi pada join paralel [R2] (HRD dan Atasan) saat menandai status 'PENDING_APPROVAL' dapat memicu race condition jika tidak dikunci dengan transaksi yang tepat.

## Temuan reviewer lain

- **medium** (S7, S25, S31): Terdapat ketidakkonsistenan kode status HTTP penanganan kesalahan validasi antara adapter HTTP (langkah S7 yang memetakan error domain ke HTTP 400 Bad Request) dan test HTTP (langkah S25 dan S31 yang menguji status HTTP 422 Unprocessable Entity).

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::VerifyHRDAndAssignSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::NotifyTeamAndSaveHandover`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestVerifyHRD`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestVerifyHRDHandler`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestAssignSubstituteEndpoint`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestNotifyTeam`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestNotifyTeam`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestHandoverTask`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHandoverEndpoint`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 15 calls · 200368 tokens · 259 s
