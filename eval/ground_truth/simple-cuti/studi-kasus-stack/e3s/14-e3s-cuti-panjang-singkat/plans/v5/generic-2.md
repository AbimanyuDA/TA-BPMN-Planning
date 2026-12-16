# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 10:50 UTC

## Ringkasan

Rencana perubahan menambahkan alur pengajuan cuti baru berdasarkan durasi cuti: cuti panjang (> 5 hari) melalui verifikasi HRD dan penunjukan pengganti oleh atasan secara paralel, sedangkan cuti singkat (<= 5 hari) melalui percabangan inklusif konfirmasi notifikasi tim dan serah terima pekerjaan. Rencana mencakup migrasi database, entitas domain, service, endpoint API, antarmuka web, styling, dan unit test pengujian.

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

- **Temuan review**: Gateway [R3] merupakan percabangan inklusif (OR) berdasarkan kondisi 'rekan_terdampak' dan 'pekerjaan_berjalan', namun rencana tidak mendefinisikan bagaimana kondisi ini dicatat atau dievaluasi saat pengajuan cuti (LV-001/Ajukan permintaan cuti). Tidak ada penambahan kolom/flag 'rekan_terdampak' dan 'pekerjaan_berjalan' pada skema database atau payload pengajuan cuti, serta CanReview tidak memvalidasi penyelesaian cabang aktif [R4] untuk cuti singkat.
- **Perlu dikonfirmasi**: Apa yang terjadi jika pengajuan cuti <= 5 hari namun kedua kondisi (rekan_terdampak dan pekerjaan_berjalan) bernilai salah (false)? Apakah alur langsung lanjut ke 'Tinjau permintaan cuti' atau minimal salah satu wajib dipilih?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD memiliki opsi penolakan cuti secara langsung atau hanya menandai persetujuan/verifikasi kelayakan data sebelum persetujuan atasan?
- **Perlu dikonfirmasi**: Apakah atasan langsung menentukan pengganti tugas saat itu juga bersamaan dengan review, atau penunjukan pengganti tugas harus diselesaikan secara terpisah sebelum tombol Setujui/Tolak dapat ditekan?
- **Perlu dikonfirmasi**: Apakah pesan atau daftar nama rekan yang dikabari perlu disimpan secara terperinci, atau cukup berupa konfirmasi pengiriman pemberitahuan?
- **Perlu dikonfirmasi**: Apakah notifikasi kepada rekan satu tim dikirimkan secara otomatis melalui email/sistem saat tombol ditekan atau murni pencatatan konfirmasi manual oleh karyawan?
- **Perlu dikonfirmasi**: Apakah penunjukan rekan untuk titip pekerjaan dibatasi hanya satu rekan atau bisa banyak rekan tim?
- **Perlu dikonfirmasi**: Apakah rekan yang dititipi pekerjaan perlu memberikan konfirmasi/persetujuan sebelum pengajuan maju ke tahap peninjauan atasan (LV-002)?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S16 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S16 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S4, S5, S6 | - | S16 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S15 | S17, S18 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S11, S15 | S17, S19, S20 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S12, S15 | S17, S21 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S13, S15 | S17, S19, S22 |
| HRD · `LANE_ADDED` | S1, S2 | S4 | S7, S14 | S20 |

## Langkah per lapisan

### Database

#### S1. Migrasi penambahan peran HRD dan kolom ekstensi pengajuan cuti

**CREATE** `backend/migrations/000003_extended_leave_flow.up.sql` · disimpulkan · 98%

Menambahkan nilai enum peran 'hrd' pada constraint CHECK tabel employees dan menambahkan data karyawan contoh dengan peran hrd ('e-siti'). Menambahkan kolom hr_verified_by, hr_verified_at, substitute_id, team_notified_at, handover_to, dan handover_notes pada tabel leave_requests, serta menambahkan constraint check_substitute_not_self agar pengganti tidak boleh merupakan pemohon sendiri.

**Alasan:** Sesuai perubahan C4, C5, C6, C7, dan C8, sistem membutuhkan penyimpanan verifikasi HRD, penunjukan pengganti tugas, pemberitahuan rekan tim, serta serah terima pekerjaan ke rekan sebelum pengajuan ditinjau oleh atasan.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti', 'hrd') ON CONFLICT (id) DO NOTHING;

ALTER TABLE leave_requests
    ADD COLUMN hr_verified_by TEXT REFERENCES employees (id),
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN team_notified_at TIMESTAMPTZ,
    ADD COLUMN handover_to TEXT REFERENCES employees (id),
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_substitute_not_self CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Constraint employees_role_check mengizinkan 'employee', 'manager', dan 'hrd'.
- Record employee e-siti tersimpan dengan peran 'hrd'.
- Tabel leave_requests memiliki kolom hr_verified_by, hr_verified_at, substitute_id, team_notified_at, handover_to, dan handover_notes.
- Constraint check_substitute_not_self menolak nilai substitute_id yang sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Migrasi rollback ekstensi pengajuan cuti dan peran HRD

**CREATE** `backend/migrations/000003_extended_leave_flow.down.sql` · disimpulkan · 98%

Menghapus kolom tambahan pada leave_requests (hr_verified_by, hr_verified_at, substitute_id, team_notified_at, handover_to, handover_notes) dan constraint check_substitute_not_self. Menghapus data demo karyawan 'e-siti' dan mengembalikan constraint employees_role_check ke ('employee', 'manager').

**Alasan:** Menyediakan skrip rollback yang bersih untuk membatalkan perubahan migrasi versi 000003.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_substitute_not_self,
    DROP COLUMN IF EXISTS hr_verified_by,
    DROP COLUMN IF EXISTS hr_verified_at,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS team_notified_at,
    DROP COLUMN IF EXISTS handover_to,
    DROP COLUMN IF EXISTS handover_notes;

DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error.
- Kolom dan constraint tambahan pada leave_requests terhapus.
- Constraint role tabel employees kembali hanya menerima 'employee' dan 'manager'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasikan metode simpan verifikasi HR, penunjukan pengganti, notifikasi rekan tim, dan serah terima pekerjaan pada postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan implementasi method Store untuk menyimpan perubahan status/langkah baru ke PostgreSQL: SaveHRVerification, SaveSubstitute, SaveTeamNotified, dan SaveHandover. Masing-masing fungsi dijalankan dalam transaksi pgx.BeginFunc, memperbarui kolom terkait di leave_requests dengan status guard SUBMITTED, dan mencatat event ke tabel leave_events dengan trace domain yang sesuai (LV-015, LV-016, LV-017, LV-018). Memperbarui fungsi scan Request/Requests untuk memetakan kolom baru.

**Alasan:** Setiap langkah proses bisnis (verifikasi HR, penunjukan pengganti tugas, pemberitahuan tim, serah terima) harus disimpan secara transaksional bersama event log auditnya sesuai pola Store yang ada.

```go
func (s Store) SaveHRVerification(ctx context.Context, id, hrdID, trace string, verifiedAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET hr_verified_by = $2, hr_verified_at = $3
WHERE id::text = $1 AND status = 'SUBMITTED' AND hr_verified_at IS NULL`,
			id, hrdID, verifiedAt)
		if err != nil { return fmt.Errorf("save hr verification: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, hrdID, trace, "HR_VERIFIED", nil)
	})
}

func (s Store) SaveSubstitute(ctx context.Context, id, managerID, substituteID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_id = $2
WHERE id::text = $1 AND status = 'SUBMITTED' AND employee_id <> $2`,
			id, substituteID)
		if err != nil { return fmt.Errorf("save substitute: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, managerID, trace, "SUBSTITUTE_ASSIGNED", nil)
	})
}

func (s Store) SaveTeamNotified(ctx context.Context, id, employeeID, trace string, notifiedAt time.Time) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET team_notified_at = $2
WHERE id::text = $1 AND employee_id = $3 AND status = 'SUBMITTED' AND team_notified_at IS NULL`,
			id, notifiedAt, employeeID)
		if err != nil { return fmt.Errorf("save team notified: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, employeeID, trace, "TEAM_NOTIFIED", nil)
	})
}

func (s Store) SaveHandover(ctx context.Context, id, employeeID, handoverTo, notes, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET handover_to = $2, handover_notes = $3
WHERE id::text = $1 AND employee_id = $4 AND status = 'SUBMITTED' AND employee_id <> $2`,
			id, handoverTo, notes, employeeID)
		if err != nil { return fmt.Errorf("save handover: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, employeeID, trace, "HANDOVER_RECORDED", nil)
	})
}
```

**Kriteria penerimaan:**

- SaveHRVerification menyimpan hr_verified_by dan hr_verified_at serta menulis leave_events dengan trace LV-015.
- SaveSubstitute memperbarui substitute_id dan menolak bila substitute_id sama dengan employee_id atau status bukan SUBMITTED.
- SaveTeamNotified menyimpan team_notified_at dan menulis leave_events dengan trace LV-017.
- SaveHandover menyimpan handover_to dan handover_notes serta menulis leave_events dengan trace LV-018.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Perbarui domain leave_request dengan peran HRD, konstanta trace, error, dan guard prasyarat peninjauan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan RoleHRD ('hrd'), konstanta trace LV-015 ('LV-015'), LV-016 ('LV-016'), LV-017 ('LV-017'), dan LV-018 ('LV-018'). Perluas tipe LeaveRequest dengan field HRVerifiedBy, HRVerifiedAt, SubstituteID, TeamNotifiedAt, HandoverTo, dan HandoverNotes. Tambahkan error domain ErrSelfSubstitute, ErrNotReadyForReview, ErrHandoverToSelf, dan ErrEmptyHandover. Tambahkan helper IsLongLeave() bool, fungsi validasi ValidateSubstitute(req, substituteID) error, ValidateHandover(req, handoverTo, notes) error, dan CanReview(req) error yang memastikan cuti > 5 hari telah diverifikasi HRD dan memiliki pengganti sebelum ditinjau manajer, serta perbarui Decide() agar memanggil CanReview.

**Alasan:** Memenuhi spesifikasi BPMN untuk alur paralel [R2] (Verifikasi HRD dan Tunjuk pengganti) sebelum tugas 'Tinjau permintaan cuti' dapat dijalankan, validasi bahwa karyawan pengganti atau penerima delegasi tugas bukan pemohon sendiri, serta penetapan trace element BPMN baru.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceVerifyHR   = "LV-015"
	TraceSubstitute = "LV-016"
	TraceNotifyTeam = "LV-017"
	TraceHandover   = "LV-018"
)

var (
	ErrSelfSubstitute     = errors.New("substitute cannot be requester")
	ErrNotReadyForReview  = errors.New("request prerequisites not met for review")
	ErrHandoverToSelf     = errors.New("handover cannot be assigned to requester")
	ErrEmptyHandover      = errors.New("handover recipient and notes are required")
)

func (r LeaveRequest) IsLongLeave() bool {
	return r.Days > 5
}

func (r LeaveRequest) CanReview() error {
	if r.IsLongLeave() {
		if r.HRVerifiedAt == nil || r.SubstituteID == nil || *r.SubstituteID == "" {
			return ErrNotReadyForReview
		}
	}
	return nil
}

func ValidateSubstitute(req LeaveRequest, substituteID string) error {
	if substituteID == "" {
		return errors.New("substitute required")
	}
	if req.EmployeeID == substituteID {
		return ErrSelfSubstitute
	}
	return nil
}

func ValidateHandover(req LeaveRequest, handoverTo, notes string) error {
	if handoverTo == "" || strings.TrimSpace(notes) == "" {
		return ErrEmptyHandover
	}
	if req.EmployeeID == handoverTo {
		return ErrHandoverToSelf
	}
	return nil
}
```

**Kriteria penerimaan:**

- IsLongLeave mengembalikan true jika Days > 5 dan false jika Days <= 5
- CanReview menolak pengajuan cuti > 5 hari yang belum memiliki HRVerifiedAt atau SubstituteID dengan ErrNotReadyForReview
- ValidateSubstitute menolak penunjukan pemohon cuti sebagai pengganti dengan ErrSelfSubstitute
- ValidateHandover menolak serah terima ke pemohon sendiri dengan ErrHandoverToSelf dan menolak catatan kosong dengan ErrEmptyHandover

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Perbarui interface Store dan tambahkan usecase handler verifikasi HR, penunjukan pengganti, notifikasi rekan, dan serah terima tugas

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perluas interface Store dengan SaveHRVerification, SaveSubstitute, SaveTeamNotified, dan SaveHandover. Pada Service, tambahkan fungsi VerifyHR (hanya role HRD), AssignSubstitute (hanya role Manager dan validasi bukan pemohon), NotifyTeam (hanya pemohon pengajuan), dan Handover (hanya pemohon pengajuan dengan validasi domain). Pada fungsi Review, tambahkan pengecekan domain req.CanReview() sebelum memutuskan cuti untuk mencegah peninjauan mendahului penyelesaian prasyarat alur [R2].

**Alasan:** Menjalankan aturan bisnis BPMN untuk aktivitas LV-015, LV-016, LV-017, dan LV-018 serta memastikan join [R2] terpenuhi sebelum manajer melakukan aksi tinjau permintaan cuti (LV-002).

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveHRVerification(ctx context.Context, id, hrdID, trace string, verifiedAt time.Time) error
	SaveSubstitute(ctx context.Context, id, managerID, substituteID, trace string) error
	SaveTeamNotified(ctx context.Context, id, employeeID, trace string, notifiedAt time.Time) error
	SaveHandover(ctx context.Context, id, employeeID, handoverTo, notes, trace string) error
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
	if err := domain.ValidateSubstitute(req, substituteID); err != nil { return err }
	return s.Store.SaveSubstitute(ctx, requestID, actor.ID, substituteID, domain.TraceSubstitute)
}

func (s Service) NotifyTeam(ctx context.Context, actorID, requestID string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	return s.Store.SaveTeamNotified(ctx, requestID, actorID, domain.TraceNotifyTeam, s.Now())
}

func (s Service) Handover(ctx context.Context, actorID, requestID, handoverTo, notes string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	if err := domain.ValidateHandover(req, handoverTo, notes); err != nil { return err }
	return s.Store.SaveHandover(ctx, requestID, actorID, handoverTo, notes, domain.TraceHandover)
}
```

**Kriteria penerimaan:**

- VerifyHR hanya berhasil jika aktor memiliki RoleHRD, selain itu mengembalikan ErrForbidden
- AssignSubstitute menolak selain manajer dengan ErrForbidden dan menolak pemohon sendiri dengan ErrSelfSubstitute
- NotifyTeam dan Handover hanya dapat dipanggil oleh pemilik permohonan cuti
- Review menolak peninjauan pengajuan cuti > 5 hari yang belum menyelesaikan verifikasi HR dan penunjukan pengganti dengan ErrNotReadyForReview

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S6. Daftarkan rute endpoint HTTP dan handler untuk verifikasi HR, penunjukan pengganti, notifikasi rekan, dan delegasi tugas

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Daftarkan endpoint POST /api/v1/leave-requests/{id}/verify-hr (LV-015), POST /api/v1/leave-requests/{id}/substitute (LV-016), POST /api/v1/leave-requests/{id}/notify-team (LV-017), dan POST /api/v1/leave-requests/{id}/handover (LV-018) pada Handler.Register. Buat struct payload substituteInput dan handoverInput. Implementasikan handler verifyHR, assignSubstitute, notifyTeam, dan handover dengan decode JSON, validasi input, pemanggilan usecase Service terkait, dan penanganan mapping error status HTTP domain ke respons JSON (400 untuk bad input/self-assignment, 403 untuk unauthorized role/actor, 404 untuk not found, dan 409 untuk conflict).

**Alasan:** Menyediakan antarmuka HTTP RESTful bagi frontend untuk mengirimkan aksi alur verifikasi HR, penunjukan pengganti tugas, notifikasi tim, dan titip pekerjaan sesuai kontrak BPMN.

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
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
}

type substituteInput struct {
	SubstituteID string `json:"substituteId"`
}

type handoverInput struct {
	HandoverTo string `json:"handoverTo"`
	Notes      string `json:"notes"`
}

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	err := h.Service.VerifyHR(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"message": "verified"})
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in substituteInput
	if !decode(w, r, &in) { return }
	err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"message": "substitute assigned"})
}

func (h Handler) notifyTeam(w http.ResponseWriter, r *http.Request) {
	err := h.Service.NotifyTeam(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"message": "team notified"})
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in handoverInput
	if !decode(w, r, &in) { return }
	err := h.Service.Handover(r.Context(), actor(r), r.PathValue("id"), in.HandoverTo, in.Notes)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"message": "handover recorded"})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/verify-hr mengembalikan 200 saat aktor adalah HRD dan 403 bila bukan
- POST /api/v1/leave-requests/{id}/substitute mengembalikan 200 jika berhasil dan 400 jika pengganti adalah pemohon
- POST /api/v1/leave-requests/{id}/notify-team mengembalikan 200 jika dipanggil pemohon dan 403 jika dipanggil aktor lain
- POST /api/v1/leave-requests/{id}/handover mengembalikan 200 dengan payload valid dan 400 jika delegasi ditujukan ke diri sendiri atau catatan kosong

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui Role, LeaveRequest interface, dan tambahkan fungsi client API untuk verifikasi HR, penunjukan pengganti, notifikasi, dan serah terima pekerjaan

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Perbarui tipe Role dengan menambahkan nilai 'hrd'. Perbarui interface LeaveRequest dengan field opsional hrVerifiedBy, hrVerifiedAt, substituteId, teamNotifiedAt, handoverTo, dan handoverNotes. Tambahkan fungsi API client: verifyHRLeaveRequest(actorId, id), assignSubstitute(actorId, id, substituteId), notifyTeam(actorId, id), dan recordHandover(actorId, id, handoverTo, notes) dengan memanggil helper api<T>.

**Alasan:** Menyediakan definisi tipe dan fungsi pemanggilan API HTTP yang dibutuhkan oleh modul UI untuk mengeksekusi semua langkah alur BPMN baru.

```ts
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: LeaveStatus;
  reviewerId?: string | null;
  reviewNote?: string;
  decidedAt?: string | null;
  hrVerifiedBy?: string | null;
  hrVerifiedAt?: string | null;
  substituteId?: string | null;
  teamNotifiedAt?: string | null;
  handoverTo?: string | null;
  handoverNotes?: string;
  createdAt: string;
}

/** LV-015 Verifikasi oleh HRD */
export function verifyHRLeaveRequest(actorId: string, id: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/verify-hr`, actorId, { method: "POST" });
}

/** LV-016 Tunjuk pengganti tugas */
export function assignSubstitute(actorId: string, id: string, substituteId: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substituteId }),
  });
}

/** LV-017 Kabari rekan satu tim */
export function notifyTeam(actorId: string, id: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/notify-team`, actorId, { method: "POST" });
}

/** LV-018 Titipkan pekerjaan ke rekan */
export function recordHandover(actorId: string, id: string, handoverTo: string, notes: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify({ handoverTo, notes }),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role menerima nilai 'hrd'
- Interface LeaveRequest memiliki properti penanda ekstensi alur kerja baru
- recordHandover mengirimkan HTTP POST ke endpoint /leave-requests/{id}/handover dengan body JSON { handoverTo, notes }

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Perbarui pemetaan label status dan helper info status ekstensi

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui pemetaan label status permintaan cuti di status.ts serta tambahkan fungsi helper formatStatusDetail(request) untuk menampilkan status verifikasi HRD, nama pengganti tugas, notifikasi rekan satu tim, dan status titip pekerjaan pada daftar cuti.

**Alasan:** Sesuai checklist ui.status_label untuk C4, C5, C6, dan C7, pengguna perlu melihat indikator status dan data langkah baru (LV-015 verifikasi HR, LV-016 pengganti tugas, LV-017 kabari rekan, LV-018 titip pekerjaan).

```tsx
import type { LeaveRequest, LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};

export function getLeaveProgress(r: LeaveRequest): string[] {
  const details: string[] = [];
  if (r.days > 5) {
    details.push(r.hrVerifiedAt ? "Terverifikasi HRD" : "Menunggu HRD");
    details.push(r.substituteId ? "Pengganti ditentukan" : "Menunggu pengganti");
  } else {
    if (r.teamNotifiedAt) details.push("Tim dikabari");
    if (r.handoverTo) details.push("Tugas dititipkan");
  }
  return details;
}
```

**Kriteria penerimaan:**

- STATUS_LABEL mencakup semua status dasar (SUBMITTED, APPROVED, REJECTED)
- getLeaveProgress mengembalikan label progress yang tepat untuk cuti panjang (>5 hari) dan cuti singkat

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S9. Tampilkan informasi langkah alur baru pada tabel daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Modifikasi tabel daftar cuti pada LeaveList untuk menampilkan label detail progress dari getLeaveProgress (status verifikasi HRD, pengganti tugas, notifikasi tim, serah terima pekerjaan) di bawah badge status.

**Alasan:** Memenuhi checklist ui.status_label pada aktivitas baru C4, C5, C6, dan C7 agar pengguna pemohon maupun peninjau dapat melihat data dan status langkah alur baru secara transparan.

```tsx
import { STATUS_LABEL, formatRange, getLeaveProgress } from "./status";

// Pada perulangan tr LeaveList:
<td className="leave-status-cell">
  <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
    {STATUS_LABEL[r.status]}
  </span>
  {getLeaveProgress(r).length > 0 && (
    <ul className="leave-status-badges">
      {getLeaveProgress(r).map((item, idx) => (
        <li key={idx} className="leave-badge-detail">{item}</li>
      ))}
    </ul>
  )}
</td>
```

**Kriteria penerimaan:**

- Kolom status menampilkan badge status utama dan rincian progress langkah baru jika ada
- Informasi verifikasi HRD dan pengganti tampil pada pengajuan > 5 hari
- Informasi notifikasi rekan dan serah terima tampil pada pengajuan yang relevan

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S10. Buat komponen panel verifikasi cuti oleh HRD

**CREATE** `frontend/features/leave/leave-hr-panel.tsx` · `LeaveHRPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen antarmuka React LeaveHRPanel untuk menampilkan daftar permohonan cuti > 5 hari (lama_cuti > 5) yang masih berstatus SUBMITTED dan belum diverifikasi HR (hrVerifiedAt null). Berikan tombol Verifikasi yang mengeksekusi verifyHRLeaveRequest(actorId, req.id) dan tangani error serta state loading.

**Alasan:** Sesuai checklist ui.screen untuk C4 (LV-015: Verifikasi oleh HRD).

```tsx
"use client";

import { useState } from "react";
import { verifyHRLeaveRequest, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHRPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRPanel({ actorId, requests, onVerified }: LeaveHRPanelProps) {
  const pending = requests.filter((r) => r.status === "SUBMITTED" && r.days > 5 && !r.hrVerifiedAt);
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleVerify(id: string) {
    setError(null);
    setLoadingId(id);
    try {
      await verifyHRLeaveRequest(actorId, id);
      onVerified();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Verifikasi HRD gagal. Coba lagi.");
    } finally {
      setLoadingId(null);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="hr-verify-title">
      <h2 id="hr-verify-title">Verifikasi HRD (&gt; 5 Hari)</h2>
      {error && <p className="leave-error">{error}</p>}
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti panjang yang perlu diverifikasi.</p>
      ) : (
        <ul className="leave-hr">
          {pending.map((req) => (
            <li key={req.id} className="leave-hr__item">
              <div>
                <strong>{req.employeeName}</strong> · {req.days} hari
                <p className="leave-muted">{formatRange(req.startDate, req.endDate)}</p>
                <p>{req.reason}</p>
              </div>
              <button type="button" disabled={loadingId === req.id} onClick={() => handleVerify(req.id)}>
                {loadingId === req.id ? "Memverifikasi..." : "Verifikasi"}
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

- Hanya menampilkan pengajuan cuti berstatus SUBMITTED dengan durasi > 5 hari yang belum diverifikasi HR
- Menampilkan tombol verifikasi yang memanggil verifyHRLeaveRequest
- Memanggil callback onVerified setelah verifikasi berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)

#### S11. Perbarui LeaveReviewPanel untuk memilih karyawan pengganti tugas

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Perbarui LeaveReviewPanel dan ReviewItem agar menerima prop employees. Untuk pengajuan cuti > 5 hari, sediakan form pemilihan karyawan pengganti tugas (substituteId) yang mengecualikan pemohon cuti itu sendiri (emp.id !== request.employeeId). Tambahkan pemanggilan assignSubstitute(actorId, request.id, substituteId) saat manajer memilih atau menyimpan pengganti.

**Alasan:** Sesuai checklist ui.screen untuk C5 (LV-016: Tunjuk pengganti tugas oleh Atasan). Pengganti wajib karyawan lain, bukan pemohon.

```tsx
import { useState } from "react";
import { assignSubstitute, approveLeaveRequest, rejectLeaveRequest, type Employee, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface ReviewItemProps {
  actorId: string;
  request: LeaveRequest;
  employees: Employee[];
  onDecided: (updated: LeaveRequest) => void;
}

// Di dalam ReviewItem:
const [substituteId, setSubstituteId] = useState(request.substituteId || "");
const isLongLeave = request.days > 5;
const validSubstitutes = employees.filter((e) => e.id !== request.employeeId);

async function handleAssignSubstitute() {
  if (!substituteId) return;
  await assignSubstitute(actorId, request.id, substituteId);
}
```

**Kriteria penerimaan:**

- Pilihan dropdown karyawan pengganti mengecualikan pemohon cuti
- Tombol simpan pengganti memanggil assignSubstitute dengan parameter yang tepat
- Status pengganti yang sudah dipilih ditampilkan pada form peninjauan

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S12. Buat komponen formulir konfirmasi notifikasi rekan tim

**CREATE** `frontend/features/leave/leave-notify-team-form.tsx` · `LeaveNotifyTeamForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen formulir LeaveNotifyTeamForm untuk pemohon cuti berdurasi <= 5 hari yang belum memberi kabar ke tim (teamNotifiedAt null). Menyediakan tombol 'Sudah Kabari Rekan Tim' yang memanggil API notifyTeam(actorId, request.id).

**Alasan:** Sesuai checklist ui.screen untuk C6 (LV-017: Kabari rekan satu tim oleh Karyawan).

```tsx
"use client";

import { useState } from "react";
import { notifyTeam, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveNotifyTeamFormProps {
  actorId: string;
  requests: LeaveRequest[];
  onUpdated: () => void;
}

export function LeaveNotifyTeamForm({ actorId, requests, onUpdated }: LeaveNotifyTeamFormProps) {
  const unnotified = requests.filter(
    (r) => r.employeeId === actorId && r.status === "SUBMITTED" && r.days <= 5 && !r.teamNotifiedAt
  );
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleNotify(id: string) {
    setError(null);
    setLoadingId(id);
    try {
      await notifyTeam(actorId, id);
      onUpdated();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal konfirmasi notifikasi tim.");
    } finally {
      setLoadingId(null);
    }
  }

  if (unnotified.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="notify-team-title">
      <h2 id="notify-team-title">Kabari Rekan Satu Tim</h2>
      {error && <p className="leave-error">{error}</p>}
      <ul className="leave-notify-team">
        {unnotified.map((req) => (
          <li key={req.id} className="leave-notify-team__item">
            <div>
              <p className="leave-muted">{formatRange(req.startDate, req.endDate)} ({req.days} hari)</p>
              <p>{req.reason}</p>
            </div>
            <button type="button" disabled={loadingId === req.id} onClick={() => handleNotify(req.id)}>
              {loadingId === req.id ? "Memproses..." : "Sudah Kabari Rekan Tim"}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar cuti milik pemohon yang berstatus SUBMITTED, durasi <= 5 hari, dan belum mencatat teamNotifiedAt
- Menjalankan notifyTeam saat tombol konfirmasi diklik
- Memanggil callback onUpdated setelah sukses

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Buat komponen formulir titip pekerjaan ke rekan

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen antarmuka LeaveHandoverForm untuk pemohon cuti berdurasi <= 5 hari yang belum menyerahkan pekerjaan (handoverTo null atau kosong). Menyediakan input pemilihan rekan kerja penerima titipan pekerjaan (mengecualikan diri sendiri) dan catatan serah terima (handoverNotes), serta tombol simpan yang memanggil recordHandover(actorId, request.id, handoverTo, notes).

**Alasan:** Sesuai checklist ui.screen untuk C7 (LV-018: Titipkan pekerjaan ke rekan oleh Karyawan).

```tsx
"use client";

import { useState } from "react";
import { recordHandover, type Employee, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHandoverFormProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onUpdated: () => void;
}

export function LeaveHandoverForm({ actorId, requests, employees, onUpdated }: LeaveHandoverFormProps) {
  const unhandled = requests.filter(
    (r) => r.employeeId === actorId && r.status === "SUBMITTED" && r.days <= 5 && !r.handoverTo
  );
  const [selectedReq, setSelectedReq] = useState<string>(unhandled[0]?.id || "");
  const [handoverTo, setHandoverTo] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const candidates = employees.filter((e) => e.id !== actorId);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedReq || !handoverTo || !notes.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await recordHandover(actorId, selectedReq, handoverTo, notes.trim());
      setNotes("");
      setHandoverTo("");
      onUpdated();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyerahkan pekerjaan.");
    } finally {
      setBusy(false);
    }
  }

  if (unhandled.length === 0) return null;

  return (
    <form className="leave-card leave-handover" onSubmit={handleSubmit}>
      <h2>Titipkan Pekerjaan ke Rekan</h2>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Pilih Pengajuan Cuti
        <select value={selectedReq} onChange={(e) => setSelectedReq(e.target.value)}>
          {unhandled.map((r) => (
            <option key={r.id} value={r.id}>{formatRange(r.startDate, r.endDate)} - {r.reason}</option>
          ))}
        </select>
      </label>
      <label>
        Titipkan Kepada
        <select required value={handoverTo} onChange={(e) => setHandoverTo(e.target.value)}>
          <option value="">Pilih rekan...</option>
          {candidates.map((c) => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </select>
      </label>
      <label>
        Catatan Pekerjaan
        <textarea required rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
      </label>
      <button type="submit" disabled={busy}>{busy ? "Menyimpan..." : "Simpan Titipan Pekerjaan"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Hanya menampilkan pengajuan cuti <= 5 hari milik pemohon yang belum memiliki catatan serah terima pekerjaan
- Pilihan rekan yang dititipkan mengecualikan aktor pemohon sendiri
- Memanggil recordHandover dan memicu callback onUpdated setelah berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Perbarui navigasi LeaveWorkspace untuk lane peran HRD dan integrasi form baru

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S7

Perbarui LeaveWorkspace untuk mendukung peran HRD (isHrd = actor?.role === 'hrd'). Lewatkan prop employees ke LeaveReviewPanel dan LeaveHandoverForm. Render LeaveHRPanel jika aktor adalah HRD. Render LeaveNotifyTeamForm dan LeaveHandoverForm pada tampilan Karyawan.

**Alasan:** Sesuai checklist ui.navigation untuk C8 (lane baru HRD) dan penyelarasan tampilan peran Karyawan, Manajer, dan HRD.

```tsx
import { LeaveHRPanel } from "./leave-hr-panel";
import { LeaveNotifyTeamForm } from "./leave-notify-team-form";
import { LeaveHandoverForm } from "./leave-handover-form";

// Di dalam LeaveWorkspace:
const isHrd = actor?.role === "hrd";

// Pada render layout grid:
<div className="leave-grid">
  <div>
    {!manager && !isHrd && (
      <>
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
        <LeaveNotifyTeamForm actorId={actorId} requests={requests} onUpdated={reload} />
        <LeaveHandoverForm actorId={actorId} requests={requests} employees={employees} onUpdated={reload} />
      </>
    )}
    {manager && (
      <LeaveReviewPanel actorId={actorId} requests={requests} employees={employees} onDecided={reload} />
    )}
    {isHrd && (
      <LeaveHRPanel actorId={actorId} requests={requests} onVerified={reload} />
    )}
  </div>
  <LeaveList title={manager || isHrd ? "Semua Permintaan" : "Permintaan Saya"} requests={requests} showEmployee={manager || isHrd} />
</div>
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD dapat dipilih di dropdown dan melihat panel LeaveHRPanel
- Aktor manager melihat LeaveReviewPanel lengkap dengan daftar karyawan pengganti
- Aktor karyawan melihat form pengajuan, notifikasi rekan, dan titip pekerjaan jika relevan

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S15. Tambahkan class CSS untuk panel verifikasi HRD, penunjukan pengganti, notifikasi rekan, serah terima tugas, dan badge status

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10, S11, S12, S13

Tambahkan aturan styling CSS pada leave.css untuk komponen verifikasi HRD (.leave-hr), form notifikasi rekan (.leave-notify-team), form serah terima pekerjaan (.leave-handover), serta rincian status langkah baru (.leave-status-badges, .leave-badge-detail). Menggunakan variabel token warna dan spasi dari globals.css.

**Alasan:** Sesuai checklist style.screen untuk C4, C5, C6, dan C7 guna memastikan konsistensi desain dan keselarasan antarmuka layar/panel baru.

```css
.leave-hr,
.leave-notify-team,
.leave-handover {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: var(--space);
}

.leave-hr__item,
.leave-notify-team__item {
  padding: var(--space);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  display: grid;
  gap: 12px;
}

.leave-substitute-select {
  margin-top: 8px;
  display: grid;
  gap: 4px;
}

.leave-status-badges {
  list-style: none;
  margin: 4px 0 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.leave-badge-detail {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
}
```

**Kriteria penerimaan:**

- Class CSS .leave-hr, .leave-notify-team, .leave-handover, .leave-substitute-select, dan .leave-status-badges terdefinisi
- Menggunakan CSS variable yang sudah ada seperti --space, --color-line, --radius, dan --color-ink-muted
- Layout tampilan rapi dan selaras dengan kartu cuti yang sudah ada

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S16. Uji evaluasi percabangan durasi cuti, validasi delegasi, dan pengganti tugas pada domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Perbarui unit test domain di backend/internal/leave/domain/leave_request_test.go untuk menguji kondisi batas durasi cuti (lama_cuti > 5 vs <= 5) menggunakan req.IsLongLeave(), prasyarat CanReview() untuk cuti panjang, validasi penunjukan pengganti ValidateSubstitute(req, substituteID) (memastikan error ErrSelfSubstitute ketika substituteID == req.EmployeeID), serta validasi titip pekerjaan ValidateHandover(req, handoverTo, notes) (memastikan ErrHandoverToSelf dan ErrEmptyHandover).

**Alasan:** Sesuai keputusan analis untuk C1, C2, dan C3 serta aturan bisnis BPMN di mana cuti > 5 hari memerlukan pengganti dan verifikasi HRD sebelum review, sedangkan cuti <= 5 hari dapat melibatkan delegasi pekerjaan yang tidak boleh ke diri sendiri.

```go
func TestLeaveBranchesAndValidations(t *testing.T) {
	shortReq, _ := NewRequest(rina, day(17), day(21), "5 days", now) // 5 hari
	if shortReq.IsLongLeave() {
		t.Fatalf("expected 5 days not to be long leave")
	}
	if err := shortReq.CanReview(); err != nil {
		t.Fatalf("short leave should be ready for review by default: %v", err)
	}

	longReq, _ := NewRequest(rina, day(17), day(22), "6 days", now) // 6 hari
	if !longReq.IsLongLeave() {
		t.Fatalf("expected 6 days to be long leave")
	}
	if err := longReq.CanReview(); !errors.Is(err, ErrNotReadyForReview) {
		t.Fatalf("long leave without HR and substitute should return ErrNotReadyForReview, got %v", err)
	}

	if err := ValidateSubstitute(longReq, rina.ID); !errors.Is(err, ErrSelfSubstitute) {
		t.Fatalf("want ErrSelfSubstitute, got %v", err)
	}
	if err := ValidateHandover(shortReq, rina.ID, "notes"); !errors.Is(err, ErrHandoverToSelf) {
		t.Fatalf("want ErrHandoverToSelf, got %v", err)
	}
	if err := ValidateHandover(shortReq, "e-dimas", ""); !errors.Is(err, ErrEmptyHandover) {
		t.Fatalf("want ErrEmptyHandover, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memastikan bahwa durasi 5 hari menghasilkan IsLongLeave() == false dan 6 hari menghasilkan IsLongLeave() == true.
- Pengujian memastikan CanReview() menolak pengajuan cuti panjang yang belum diverifikasi HR atau belum memiliki pengganti.
- Pengujian memastikan ValidateSubstitute menolak pengganti yang sama dengan pemohon.
- Pengujian memastikan ValidateHandover menolak delegasi ke diri sendiri atau dengan catatan kosong.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S17. Uji endpoint HTTP verifikasi HR, penunjukan pengganti, notifikasi tim, dan titip tugas

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Perbarui backend/internal/leave/adapter/http/handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/verify-hr, POST /api/v1/leave-requests/{id}/substitute, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/handover. Verifikasi status respon sukses (200 OK) dan penolakan izin (403 FORBIDDEN untuk peran/aktor tidak sah) serta bad request (400 untuk input tidak valid atau penunjukan diri sendiri).

**Alasan:** Mencakup kebutuhan test.flow untuk C4, C5, C6, dan C7 pada HTTP handler layer termasuk pengecekan otorisasi peran (HRD untuk verify-hr, manager untuk substitute, pemohon untuk notify-team dan handover).

```go
func TestExtendedLeaveFlowHandlers(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// LV-015: Non-HRD ditolak 403, HRD berhasil 200
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-dimas", `{}`)
	if code != http.StatusForbidden { t.Fatalf("non-hrd: want 403, got %d", code) }
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-siti", `{}`)
	if code != http.StatusOK { t.Fatalf("hrd: want 200, got %d", code) }

	// LV-016: Pengganti diri sendiri 400, manajer berhasil 200
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-rina"}`)
	if code != http.StatusBadRequest { t.Fatalf("self substitute: want 400, got %d", code) }
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-dimas"}`)
	if code != http.StatusOK { t.Fatalf("assign substitute: want 200, got %d", code) }

	// LV-017 & LV-018: Aktor bukan pemohon ditolak 403, pemohon berhasil 200
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-team", "e-dimas", `{}`)
	if code != http.StatusForbidden { t.Fatalf("non-owner notify: want 403, got %d", code) }
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"handoverTo":"e-dimas","notes":"Tugas A"}`)
	if code != http.StatusOK { t.Fatalf("handover: want 200, got %d", code) }
}
```

**Kriteria penerimaan:**

- POST /verify-hr mengembalikan 403 jika aktor bukan HRD dan 200 jika aktor HRD.
- POST /substitute mengembalikan 400 jika pengganti adalah pemohon sendiri dan 200 jika ditunjuk oleh manajer dengan pengganti valid.
- POST /notify-team mengembalikan 403 jika aktor bukan pemilik pengajuan dan 200 jika dipanggil oleh pemilik pengajuan.
- POST /handover mengembalikan 200 saat diberikan target rekan yang valid dan catatan tugas.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S18. Buat unit test antarmuka untuk komponen LeaveHRPanel

**CREATE** `frontend/features/leave/leave-hr-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Buat file frontend/features/leave/leave-hr-panel.test.tsx untuk memvalidasi komponen LeaveHRPanel. Pastikan panel hanya memfilter pengajuan cuti dengan days > 5 yang masih berstatus SUBMITTED dan belum diverifikasi HR (!hrVerifiedAt), serta memanggil fungsi verifyHRLeaveRequest saat tombol verifikasi diklik.

**Alasan:** Sesuai checklist test.ui untuk C4 dalam memverifikasi komponen antarmuka yang baru dibuat untuk peran HRD.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRPanel } from "./leave-hr-panel";

const reqs: api.LeaveRequest[] = [
  { id: "r1", employeeId: "e-rina", employeeName: "Rina", startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-25T00:00:00Z", days: 9, reason: "Liburan", status: "SUBMITTED", createdAt: "2026-11-10T09:00:00Z" },
  { id: "r2", employeeId: "e-dimas", employeeName: "Dimas", startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z", days: 3, reason: "Acara", status: "SUBMITTED", createdAt: "2026-11-10T09:00:00Z" },
];

describe("LeaveHRPanel", () => {
  it("renders only pending long leave requests and calls verify on click", async () => {
    const verifyMock = vi.spyOn(api, "verifyHRLeaveRequest").mockResolvedValue({ message: "verified" });
    const onVerified = vi.fn();
    render(<LeaveHRPanel actorId="e-siti" requests={reqs} onVerified={onVerified} />);

    expect(screen.getByText(/Rina/)).toBeInTheDocument();
    expect(screen.queryByText(/Dimas/)).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Verifikasi" }));
    expect(verifyMock).toHaveBeenCalledWith("e-siti", "r1");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveHRPanel hanya menampilkan pengajuan berdurasi > 5 hari yang belum diverifikasi HR.
- Mengklik tombol 'Verifikasi' mengeksekusi verifyHRLeaveRequest dengan actorId dan id pengajuan yang benar.
- Callback onVerified dipanggil setelah verifikasi sukses.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S19. Uji usecase AssignSubstitute dan Handover pada Service layer

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Tambahkan pengujian unit di backend/internal/leave/application/service_test.go untuk menguji metode AssignSubstitute dan Handover. Pastikan aturan peran terpenuhi (hanya Manager yang dapat menunjuk pengganti, hanya pemohon yang dapat melakukan serah terima pekerjaan), dan aturan penolakan self-assignment (ErrSelfSubstitute dan ErrHandoverToSelf) berjalan semestinya.

**Alasan:** Memenuhi checklist test.flow untuk alur penunjukan pengganti tugas (C5) dan alur titipkan pekerjaan ke rekan (C7) pada layer service/usecase.

```go
func TestAssignSubstituteAndHandover(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	// AssignSubstitute checks
	err := svc.AssignSubstitute(context.Background(), "e-dimas", created.ID, "e-dimas")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("non-manager assign: want ErrForbidden, got %v", err)
	}
	err = svc.AssignSubstitute(context.Background(), "e-budi", created.ID, "e-rina")
	if !errors.Is(err, domain.ErrSelfSubstitute) {
		t.Fatalf("self substitute: want ErrSelfSubstitute, got %v", err)
	}

	// Handover checks
	err = svc.Handover(context.Background(), "e-dimas", created.ID, "e-budi", "catatan")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("non-owner handover: want ErrForbidden, got %v", err)
	}
	err = svc.Handover(context.Background(), "e-rina", created.ID, "e-rina", "catatan")
	if !errors.Is(err, domain.ErrHandoverToSelf) {
		t.Fatalf("self handover: want ErrHandoverToSelf, got %v", err)
	}
	err = svc.Handover(context.Background(), "e-rina", created.ID, "e-dimas", "Projek backend")
	if err != nil {
		t.Fatalf("valid handover failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- AssignSubstitute menolak aktor bukan manager dengan domain.ErrForbidden.
- AssignSubstitute menolak penunjukan diri sendiri dengan domain.ErrSelfSubstitute.
- Handover menolak aktor bukan pemohon dengan domain.ErrForbidden.
- Handover menolak delegasi ke diri sendiri dengan domain.ErrHandoverToSelf dan berhasil pada input yang valid.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S20. Perbarui LeaveReviewPanel test untuk pemilihan pengganti tugas dan autorisasi

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Perbarui file frontend/features/leave/leave-review-panel.test.tsx untuk menyediakan prop employees ke LeaveReviewPanel, memvalidasi opsi pilihan pengganti tugas mengecualikan pemohon cuti, dan memastikan pemanggilan assignSubstitute berjalan saat pengganti dipilih.

**Alasan:** Memenuhi checklist test.ui dan test.authz untuk C5 dan C8 pada LeaveReviewPanel.

```tsx
const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-dimas", name: "Dimas", role: "employee" },
  { id: "e-budi", name: "Budi", role: "manager" },
];

it("allows assigning substitute excluding the requester for long leave", async () => {
  const assignMock = vi.spyOn(api, "assignSubstitute").mockResolvedValue({ message: "assigned" });
  const longReq = { ...base, id: "r-long", days: 8 };
  render(<LeaveReviewPanel actorId="e-budi" requests={[longReq]} employees={employees} onDecided={vi.fn()} />);

  const select = screen.getByRole("combobox");
  expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
  expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

  await userEvent.selectOptions(select, "e-dimas");
  await userEvent.click(screen.getByRole("button", { name: "Simpan Pengganti" }));
  expect(assignMock).toHaveBeenCalledWith("e-budi", "r-long", "e-dimas");
});
```

**Kriteria penerimaan:**

- Pilihan pengganti tugas tidak menampilkan nama pemohon cuti.
- Pemanggilan assignSubstitute mengirimkan actorId, request.id, dan substituteId yang dipilih.
- Komponen merender kontrol pengganti tugas pada pengajuan cuti > 5 hari.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S21. Buat unit test antarmuka untuk LeaveNotifyTeamForm

**CREATE** `frontend/features/leave/leave-notify-team-form.test.tsx` · `LeaveNotifyTeamFormTest` · disimpulkan · 95%

Bergantung pada: S15

Buat frontend/features/leave/leave-notify-team-form.test.tsx untuk menguji LeaveNotifyTeamForm. Pastikan form menampilkan pengajuan cuti singkat (days <= 5) milik aktor yang belum dikabari (!teamNotifiedAt), dan memanggil fungsi API notifyTeam saat tombol konfirmasi diklik.

**Alasan:** Memenuhi checklist test.ui untuk C6 (Kabari rekan satu tim).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveNotifyTeamForm } from "./leave-notify-team-form";

const testReq: api.LeaveRequest = {
  id: "r-short",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-18T00:00:00Z",
  days: 2,
  reason: "Urusan keluarga",
  status: "SUBMITTED",
  createdAt: "2026-11-10T09:00:00Z",
};

describe("LeaveNotifyTeamForm", () => {
  it("calls notifyTeam API when confirmation button is clicked", async () => {
    const notifyMock = vi.spyOn(api, "notifyTeam").mockResolvedValue({ message: "ok" });
    const onUpdated = vi.fn();
    render(<LeaveNotifyTeamForm actorId="e-rina" requests={[testReq]} onUpdated={onUpdated} />);

    const button = screen.getByRole("button", { name: "Sudah Kabari Rekan Tim" });
    await userEvent.click(button);

    expect(notifyMock).toHaveBeenCalledWith("e-rina", "r-short");
    expect(onUpdated).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveNotifyTeamForm menampilkan pengajuan cuti singkat yang belum dikonfirmasi notifikasinya.
- Mengklik tombol konfirmasi memanggil api.notifyTeam dengan argumen actorId dan requestId yang sesuai.
- Callback onUpdated dipanggil setelah operasi selesai.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S22. Buat unit test antarmuka untuk LeaveHandoverForm

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Buat file frontend/features/leave/leave-handover-form.test.tsx untuk memvalidasi komponen LeaveHandoverForm. Pastikan form merender daftar kandidat penerima pekerjaan tanpa menyertakan pemohon itu sendiri, dan memanggil fungsi API recordHandover dengan input yang sesuai saat form disubmit.

**Alasan:** Menjawab temuan review high: melengkapi cakupan test.ui untuk langkah LV-018 (ACTIVITY_ADDED: C7 'Titipkan pekerjaan ke rekan').

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

const testReq: api.LeaveRequest = {
  id: "r-short",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-18T00:00:00Z",
  days: 2,
  reason: "Urusan",
  status: "SUBMITTED",
  createdAt: "2026-11-10T09:00:00Z",
};

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "employee" },
  { id: "e-dimas", name: "Dimas", role: "employee" },
];

describe("LeaveHandoverForm", () => {
  it("submits handover data excluding the requester from options", async () => {
    const handoverMock = vi.spyOn(api, "recordHandover").mockResolvedValue({ message: "ok" });
    const onUpdated = vi.fn();
    render(<LeaveHandoverForm actorId="e-rina" requests={[testReq]} employees={employees} onUpdated={onUpdated} />);

    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByRole("combobox", { name: /Pilih Rekan Penerima/i }), "e-dimas");
    await userEvent.type(screen.getByRole("textbox", { name: /Catatan Serah Terima/i }), "Pekerjaan sprint 12");
    await userEvent.click(screen.getByRole("button", { name: /Titipkan Pekerjaan/i }));

    expect(handoverMock).toHaveBeenCalledWith("e-rina", "r-short", "e-dimas", "Pekerjaan sprint 12");
    expect(onUpdated).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveHandoverForm tidak menampilkan pemohon cuti dalam daftar rekan penerima titipan pekerjaan.
- Submisi formulir memicu pemanggilan api.recordHandover dengan actorId, requestId, handoverTo, dan notes.
- Callback onUpdated dipanggil setelah submisi berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan percabangan 'Lebih dari 5 hari?' dihitung secara otomatis oleh sistem berdasarkan tanggal mulai dan selesai pengajuan, bukan melalui opsi atau pilihan input pengguna pada antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint atau payload API baru untuk menerima input keputusan karena evaluasi lama_cuti > 5 ditentukan secara internal dari tanggal cuti yang diajukan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S16)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan XOR 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem dari tanggal mulai dan selesai; tidak ada pilihan manual oleh pengguna di antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Penentuan cabang dilakukan berdasarkan atribut tanggal yang dikirimkan pada payload pengajuan, sehingga tidak memerlukan nilai payload keputusan khusus pada API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S16)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: tidak berlaku (Perubahan C3 hanya memodelkan inclusive gateway (OR) pada alur backend/logika proses; pemilihan input atau form pengajuan dicakup oleh tugas pengajuan LV-001 dan tampilan tugas pengguna baru dikelola pada rencana perubahan C6/C7 terpisah.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S16)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S17)
- `ACTIVITY_ADDED:LV-015` `test.ui`: ditangani (S18)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-016` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S17, S19)
- `ACTIVITY_ADDED:LV-016` `test.ui`: ditangani (S20)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-017` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S17)
- `ACTIVITY_ADDED:LV-017` `test.ui`: ditangani (S21)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-018` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S17, S19)
- `ACTIVITY_ADDED:LV-018` `test.ui`: ditangani (S22)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S14)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S20)

## Asumsi

- Perhitungan lama_cuti mengacu pada atribut Days yang dihitung secara inklusif (end - start + 1 hari) sesuai fungsi domain NewRequest.
- Perhitungan lama_cuti tetap mencakup kedua tanggal batas (inklusif) sebagaimana aturan pada formulir pengajuan.
- Kondisi 'rekan_terdampak' dan 'pekerjaan_berjalan' disediakan oleh pemohon saat mengajukan cuti, atau dievaluasi dari parameter pengajuan yang bersangkutan.
- Bila salah satu atau kedua kondisi terpenuhi, permintaan cuti akan menunggu tugas terkait (LV-017 / LV-018) diselesaikan sebelum lanjut ke tinjauan atasan.
- HRD adalah pengguna dengan role 'hrd' pada data master employee.
- Tugas verifikasi oleh HRD hanya berlaku untuk cuti dengan durasi > 5 hari sesuai percabangan pada BPMN.
- Atasan menunjuk pengganti tugas dari daftar karyawan yang tersedia saat meninjau permohonan cuti > 5 hari.
- Data karyawan pengganti disimpan di dalam kolom substitute_id pada tabel leave_requests.
- Aksi 'Kabari rekan satu tim' dilakukan oleh pemohon cuti yang sama (Karyawan) setelah cuti <= 5 hari diajukan dan rekan terdampak dipilih.
- Pelaksanaan langkah ini menandai pemenuhan cabang inclusive gateway sebelum permintaan dapat diteruskan ke atasan untuk ditinjau.
- Aktivitas LV-018 'Titipkan pekerjaan ke rekan' dilakukan oleh pemohon (Karyawan) ketika pengajuan cuti <= 5 hari dan pekerjaan_berjalan bernilai benar.
- Data serah terima tugas (handover) disimpan dalam permintaan cuti atau tabel relasi, mencakup rekan yang ditugaskan (handover_to) dan catatan pekerjaan (handover_notes).
- Peran HRD direpresentasikan sebagai nilai string 'hrd' di kolom role pada tabel employees.
- Autentikasi pada demo aplikasi mengandalkan pemilihan aktor (X-Actor-Id) di frontend tanpa sistem login penuh.

## Risiko

- Apakah verifikasi HRD dan penunjukan pengganti tugas mengubah kolom status utama leave_requests atau hanya mengisi kolom hr_verified_at dan substitute_id sebelum status dievaluasi ke tahap persetujuan atasan?
- Bagaimana kriteria kondisi boolean untuk rekan_terdampak dan pekerjaan_berjalan ditentukan pada saat pengajuan cuti, apakah disimpan sebagai flag boolean pada leave_requests saat pembuatan awal?
- Apakah tugas 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' harus keduanya selesai sebelum atasan dapat melakukan 'Tinjau permintaan cuti' (sinkronisasi join [R2]), atau peninjauan atasan diperbolehkan saat salah satunya selesai jika penunjukan pengganti dilakukan oleh atasan itu sendiri?
- Apakah pada inclusive gateway [R3], jika kedua kondisi rekan_terdampak dan pekerjaan_berjalan tidak terpenuhi (false), pengajuan cuti langsung menuju ke peninjauan atasan tanpa menunggu tindakan tambahan?
- Kriteria pasti untuk menentukan kapan kondisi cabang 'pekerjaan_berjalan' (Titipkan pekerjaan ke rekan) aktif pada UI pengajuan cuti belum didefinisikan secara eksplisit dalam form input pemohon pada BPMN.
- Bagaimana sistem mendeteksi secara otomatis apakah rekan_terdampak atau pekerjaan_berjalan bernilai true pada gateway OR jika input form tidak secara eksplisit menyediakannya?
- Apakah verifikasi HRD dan penunjukan pengganti tugas pada cuti > 5 hari wajib diselesaikan keduanya sebelum atasan diizinkan melakukan persetujuan (approve) di panel review?
- Apakah tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) pada cabang cuti singkat diwajibkan harus selesai seluruhnya sebelum atasan dapat menyetujui/menolak pengajuan cuti, atau dapat berjalan paralel tanpa memblokir keputusan atasan?
- Apakah verifikasi HRD dan penunjukan pengganti tugas pada cuti panjang (> 5 hari) harus diselesaikan dalam urutan tertentu, atau keduanya dapat dilakukan dalam urutan bebas sebelum tinjauan atasan?
- Diagram BPMN belum merinci apakah pengajuan cuti <= 5 hari wajib memilih minimal satu dari 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' saat pengajuan, atau keduanya bersifat opsional tergantung ada tidaknya rekan terdampak / pekerjaan berjalan.
- Apakah penentuan kondisi rekan_terdampak dan pekerjaan_berjalan pada alur cuti <= 5 hari ditentukan murni oleh pemohon saat pengajuan atau terpicu secara kondisional dari konfigurasi proyek/tim?
- Apakah verifikasi HRD dan penunjukan pengganti tugas (LV-015 dan LV-016) harus selesai keduanya sebelum atasan diizinkan melakukan persetujuan (approve), sesuai logika CanReview pada domain backend?
- Jika kondisi rekan_terdampak dan pekerjaan_berjalan tidak ditentukan saat pengajuan cuti, pengguna cuti singkat berisiko terbebani mengisi kedua formulir secara default atau bahkan melewati prasyarat sebelum cuti ditinjau oleh atasan.

## Temuan reviewer lain

- **medium** (S11): Pada LeaveReviewPanel (S11), penunjukan pengganti tugas digabungkan ke dalam panel peninjauan cuti atasan, padahal menurut BPMN penunjukan pengganti ('Tunjuk pengganti tugas') adalah tugas terpisah sebelum gerbang paralel [R2] bergabung menuju 'Tinjau permintaan cuti'. Atasan seharusnya dapat menunjuk pengganti tanpa harus langsung menyetujui/menolak di form peninjauan yang sama.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::Role`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestVerifyHR`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignSubstitute`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 18 calls · 235565 tokens · 272 s
