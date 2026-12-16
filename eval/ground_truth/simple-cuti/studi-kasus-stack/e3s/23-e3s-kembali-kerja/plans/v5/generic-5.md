# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 07:02 UTC

## Ringkasan

Rencana ini menambahkan alur penyelesaian dan kepulangan cuti baru setelah persetujuan: cabang > 5 hari yang mewajibkan laporan kerja dari karyawan dan pencatatan kehadiran oleh HRD, serta cabang <= 5 hari dengan konfirmasi fleksibel oleh karyawan, atasan, atau keduanya. Rencana mencakup migrasi basis data, logika usecase dan status baru, penambahan endpoint API, antarmuka pengguna (termasuk peran HRD), serta rangkaian unit test terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT`: "Catat cuti disetujui" gained the outcome "Tidak" leading to an invisible stack task.
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT`: "Catat cuti disetujui" gained the outcome "Ya" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT`: New decision after an invisible stack task: when konfirmasi_karyawan goes to "Konfirmasi kembali bekerja"; when konfirmasi_atasan goes to "Konfirmasi kehadiran karyawan".
- `ACTIVITY_ADDED:LV-036`: Added "Serahkan laporan kembali kerja" (Karyawan).
- `ACTIVITY_ADDED:LV-037`: Added "Catat kehadiran kembali" (HRD).
- `ACTIVITY_ADDED:LV-038`: Added "Konfirmasi kembali bekerja" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-039`: Added "Konfirmasi kehadiran karyawan" (Atasan) on a branch of a decision.
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-003>LV-007`: "Catat cuti disetujui" no longer leads to "Lihat keputusan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah pengajuan cuti <= 5 hari yang memilih konfirmasi_karyawan menggunakan alur form yang sama dengan laporan kembali kerja atau form konfirmasi terpisah?
- **Perlu dikonfirmasi**: Apakah tanggal masuk kembali yang diisi oleh HRD harus dibatasi tidak boleh lebih awal dari tanggal selesai cuti yang telah disetujui?
- **Perlu dikonfirmasi**: Apakah konfirmasi kembali bekerja oleh karyawan memiliki batas waktu minimal atau maksimal (misalnya hanya bisa dikonfirmasi pada/setelah tanggal selesai cuti)?
- **Perlu dikonfirmasi**: Kapan batas waktu paling cepat atasan dapat melakukan konfirmasi kehadiran karyawan (apakah harus menunggu setelah tanggal selesai cuti terlewati atau bisa kapan saja setelah cuti disetujui)?
- **Perlu dikonfirmasi**: Apakah atasan yang mengonfirmasi kehadiran harus merupakan atasan yang sama yang menyetujui pengajuan cuti, atau manajer mana pun dapat melakukannya?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S7 | - | S19 |
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S7 | - | S19 |
| Konfirmasi kembali bekerja · `ADD_DECISION` | S1, S2 | S3, S7, S8, S9 | S10, S11 | S19 |
| Serahkan laporan kembali kerja · `ACTIVITY_ADDED` | S1, S2 | S4, S7, S8, S9 | S10, S12, S13, S14, S15, S18 | S20, S21, S22 |
| Catat kehadiran kembali · `ACTIVITY_ADDED` | S1, S2 | S5, S7, S8, S9 | S10, S15, S16, S18 | S20, S23 |
| Konfirmasi kembali bekerja · `ACTIVITY_ADDED` | S1, S2 | S6, S7, S8, S9 | S10, S13, S17, S18 | S20, S24 |
| Konfirmasi kehadiran karyawan · `ACTIVITY_ADDED` | S1, S2 | S6, S7, S8, S9 | S10, S11, S13, S18 | S20, S21, S25 |
| HRD · `LANE_ADDED` | S1, S2 | S7, S8 | S10, S15 | S25 |

## Langkah per lapisan

### Database

#### S1. Migrasikan skema untuk peran HRD dan pelacakan kepulangan cuti

**CREATE** `backend/migrations/000003_return_flow_and_hrd.up.sql` · disimpulkan · 95%

Menambahkan peran 'hrd' pada check constraint tabel `employees`, menambahkan data demo user HRD, memperbarui status enum/check constraint `leave_requests` (misalnya menambahkan status COMPLETED jika cuti selesai), serta menambahkan kolom-kolom baru: `require_employee_confirmation`, `require_manager_confirmation`, `return_report`, `return_reported_at`, `return_date`, `recorded_by_hrd_id`, `employee_confirmed_at`, dan `manager_confirmed_at`.

**Alasan:** Sesuai perubahan C1-C8, diperlukan peran HRD, flag konfirmasi atasan untuk cuti <= 5 hari, serta penyimpanan data laporan kembali kerja, tanggal kembali HRD, dan konfirmasi kehadiran karyawan/atasan pada tabel leave_requests.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));
INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti HRD', 'hrd') ON CONFLICT (id) DO NOTHING;

ALTER TABLE leave_requests
    ADD COLUMN require_employee_confirmation BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN require_manager_confirmation BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN return_report TEXT CHECK (return_report IS NULL OR char_length(return_report) <= 500),
    ADD COLUMN return_reported_at TIMESTAMPTZ,
    ADD COLUMN return_date DATE,
    ADD COLUMN recorded_by_hrd_id TEXT REFERENCES employees(id),
    ADD COLUMN employee_confirmed_at TIMESTAMPTZ,
    ADD COLUMN manager_confirmed_at TIMESTAMPTZ;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'COMPLETED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_return_flow_and_hrd.up.sql berhasil dieksekusi tanpa error.
- Constraint role pada employees menerima 'hrd'.
- Kolom-kolom baru pada leave_requests tersedia dan validasi panjang return_report maksimal 500 karakter aktif.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Rollback skema kepulangan cuti dan peran HRD

**CREATE** `backend/migrations/000003_return_flow_and_hrd.down.sql` · disimpulkan · 95%

Menghapus kolom-kolom baru pada `leave_requests`, mengembalikan constraint status ke semula, menghapus user demo HRD, dan mengembalikan constraint role pada tabel `employees`.

**Alasan:** Setiap file migrasi up memerlukan file pasangan down yang membatalkan perubahannya secara bersih sesuai konvensi migrasi proyek.

```sql
DELETE FROM employees WHERE id = 'e-siti';
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS require_employee_confirmation,
    DROP COLUMN IF EXISTS require_manager_confirmation,
    DROP COLUMN IF EXISTS return_report,
    DROP COLUMN IF EXISTS return_reported_at,
    DROP COLUMN IF EXISTS return_date,
    DROP COLUMN IF EXISTS recorded_by_hrd_id,
    DROP COLUMN IF EXISTS employee_confirmed_at,
    DROP COLUMN IF EXISTS manager_confirmed_at;
```

**Kriteria penerimaan:**

- Migrasi 000003_return_flow_and_hrd.down.sql dapat dieksekusi untuk membatalkan migrasi up ke kondisi migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui SaveDecision untuk menyimpan konfigurasi konfirmasi kepulangan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Modifikasi kueri UPDATE di `SaveDecision` untuk menyimpan nilai `require_employee_confirmation` dan `require_manager_confirmation` yang dipilih atasan saat menyetujui cuti berdurasi <= 5 hari.

**Alasan:** Saat cuti <= 5 hari disetujui, atasan menentukan apakah kepulangan dikonfirmasi oleh karyawan, atasan, atau keduanya (minimal satu). Nilai ini perlu disimpan saat status beralih ke APPROVED.

```go
tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    require_employee_confirmation = $6, require_manager_confirmation = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
	req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
	req.RequireEmployeeConfirmation, req.RequireManagerConfirmation)
```

**Kriteria penerimaan:**

- SaveDecision menyimpan flag require_employee_confirmation dan require_manager_confirmation.
- Audit event tetap tersimpan dalam transaksi yang sama.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambahkan method SaveReturnReport pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan fungsi `SaveReturnReport(ctx context.Context, req domain.LeaveRequest, trace string) error` untuk mengupdate `return_report` dan `return_reported_at` pada tabel `leave_requests`, serta mencatat audit event trace 'LV-036' pada `leave_events` dalam satu transaksi.

**Alasan:** Mendukung langkah baru 'Serahkan laporan kembali kerja' oleh Karyawan (C4).

```go
func (s Store) SaveReturnReport(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET return_report = $2, return_reported_at = $3, status = $4
WHERE id::text = $1 AND status IN ('APPROVED', 'SUBMITTED')`,
			req.ID, req.ReturnReport, req.ReturnReportedAt, req.Status)
		if err != nil {
			return fmt.Errorf("save return report: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Kolom return_report dan return_reported_at terupdate.
- Event LV-036 tercatat pada leave_events dalam satu transaksi.
- Mengembalikan domain.ErrConflict jika baris data tidak terupdate.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Tambahkan method SaveReturnWork pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method `SaveReturnWork(ctx context.Context, req domain.LeaveRequest, trace string) error` untuk menyimpan `return_date` dan `recorded_by_hrd_id` pada `leave_requests` dan mencatat event trace 'LV-037' pada `leave_events` secara transaksional.

**Alasan:** Mendukung langkah baru 'Catat kehadiran kembali' oleh pengguna ber-role HRD (C5).

```go
func (s Store) SaveReturnWork(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET return_date = $2, recorded_by_hrd_id = $3, status = $4
WHERE id::text = $1 AND status IN ('APPROVED', 'SUBMITTED')`,
			req.ID, req.ReturnDate, req.RecordedByHRDID, req.Status)
		if err != nil {
			return fmt.Errorf("save return work: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.RecordedByHRDID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Kolom return_date dan recorded_by_hrd_id tersimpan pada record yang bersangkutan.
- Pencatatan event trace LV-037 tersimpan pada tabel leave_events.
- Mengembalikan domain.ErrConflict jika id tidak ditemukan atau status tidak sesuai.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S6. Tambahkan method SaveConfirmation pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan implementasi method `SaveConfirmation(ctx context.Context, req domain.LeaveRequest, actorID string, isManager bool, trace string) error` untuk menyimpan timestamp konfirmasi (`employee_confirmed_at` atau `manager_confirmed_at`) dan memperbarui status jika seluruh konfirmasi terpenuhi, beserta pencatatan event LV-038 / LV-039.

**Alasan:** Mendukung implementasi aktivitas C6 ('Konfirmasi kembali bekerja') dan C7 ('Konfirmasi kehadiran karyawan').

```go
func (s Store) SaveConfirmation(ctx context.Context, req domain.LeaveRequest, actorID string, isManager bool, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		query := `
UPDATE leave_requests
SET employee_confirmed_at = COALESCE($2, employee_confirmed_at),
    manager_confirmed_at = COALESCE($3, manager_confirmed_at),
    status = $4
WHERE id::text = $1 AND status IN ('APPROVED', 'SUBMITTED')`
		tag, err := tx.Exec(ctx, query, req.ID, req.EmployeeConfirmedAt, req.ManagerConfirmedAt, req.Status)
		if err != nil {
			return fmt.Errorf("save confirmation: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, actorID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Waktu konfirmasi karyawan atau atasan tersimpan pada leave_requests.
- Event jejak audit LV-038 atau LV-039 tersimpan bersamaan dalam transaksi database.
- Mendukung penyelesaian pengajuan ke status COMPLETED jika semua konfirmasi yang disyaratkan terpenuhi.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S7. Perbarui entitas domain, konstanta, dan aturan transisi leave request

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4, S5, S6

Menambahkan konstanta RoleHRD ('hrd'), StatusCompleted ('COMPLETED'), trace LV-036 s.d LV-039, serta field baru pada struct LeaveRequest (RequireEmployeeConfirmation, RequireManagerConfirmation, ReturnReport, ReturnReportedAt, ReturnDate, RecordedByHRDID, EmployeeConfirmedAt, ManagerConfirmedAt). Memperbarui fungsi Decide untuk memvalidasi pilihan konfirmasi kepulangan bila durasi cuti <= 5 hari (harus memilih minimal satu konfirmasi). Menambahkan fungsi domain: SubmitReturnReport (validasi pelapor adalah karyawan pemilik, status APPROVED, panjang laporan <= 500 karakter, dan waktu lapor >= hari setelah end_date), RecordReturnWork (validasi aktor adalah HRD dan status APPROVED), ConfirmReturnByEmployee (validasi aktor adalah karyawan pemilik, status APPROVED, dan require_employee_confirmation = true), serta ConfirmManagerReturn (validasi aktor adalah manager bukan pemohon, status APPROVED, dan require_manager_confirmation = true). Fungsi-fungsi ini mengevaluasi apakah seluruh prasyarat kepulangan sudah terpenuhi untuk memperbarui status menjadi StatusCompleted.

**Alasan:** Sesuai aturan BPMN untuk alur kepulangan cuti baru (LV-036 s.d LV-039), percabangan XOR durasi > 5 hari (C1, C2), dan inclusive gateway untuk durasi <= 5 hari (C3) yang memerlukan atasan memilih minimal satu opsi konfirmasi.

```go
const (
	RoleHRD Role = "hrd"
	StatusCompleted Status = "COMPLETED"
	TraceReturnReport = "LV-036"
	TraceReturnWork   = "LV-037"
	TraceConfirmEmp   = "LV-038"
	TraceConfirmMgr   = "LV-039"
)

func (r LeaveRequest) IsReturnComplete() bool {
	if r.Days > 5 {
		return r.ReturnReportedAt != nil && r.ReturnDate != nil
	}
	empDone := !r.RequireEmployeeConfirmation || r.EmployeeConfirmedAt != nil
	mgrDone := !r.RequireManagerConfirmation || r.ManagerConfirmedAt != nil
	return empDone && mgrDone
}

func SubmitReturnReport(req LeaveRequest, actor Employee, report string, now time.Time) (LeaveRequest, error) {
	if actor.ID != req.EmployeeID { return LeaveRequest{}, ErrForbidden }
	if req.Status != StatusApproved { return LeaveRequest{}, ErrNotPending }
	if now.Before(req.EndDate.AddDate(0, 0, 1)) { return LeaveRequest{}, ErrEarlyReturnReport }
	report = strings.TrimSpace(report)
	if len([]rune(report)) == 0 || len([]rune(report)) > 500 { return LeaveRequest{}, ErrInvalidReport }
	next := req
	next.ReturnReport = &report
	next.ReturnReportedAt = &now
	if next.IsReturnComplete() { next.Status = StatusCompleted }
	return next, nil
}
```

**Kriteria penerimaan:**

- Persetujuan cuti dengan durasi <= 5 hari menolak jika kedua flag konfirmasi bernilai false.
- SubmitReturnReport gagal jika dipanggil sebelum hari setelah tanggal selesai cuti atau jika teks laporan kosong atau melebihi 500 karakter.
- RecordReturnWork gagal jika aktor bukan RoleHRD.
- Status berubah menjadi COMPLETED ketika seluruh prasyarat kepulangan terpenuhi (baik cabang > 5 hari maupun <= 5 hari).

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S8. Perbarui Application Service dan interface Store untuk alur kepulangan cuti

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4, S5, S6

Menambahkan method pada interface Store (SaveReturnReport, SaveReturnWork, SaveConfirmation) dan memperbarui Review pada Service agar menerima input konfirmasi (requireEmployee, requireManager). Menambahkan method usecase baru pada Service: SubmitReturnReport(ctx, actorID, requestID, report), RecordReturnWork(ctx, actorID, requestID, returnDate), ConfirmReturnEmployee(ctx, actorID, requestID), dan ConfirmManagerReturn(ctx, actorID, requestID). Memperbarui Service.List agar pengguna dengan RoleHRD dapat melihat seluruh daftar cuti.

**Alasan:** Menjembatani domain logic alur kepulangan karyawan dan otorisasi aktor dengan persistence layer Store sesuai trace BPMN LV-036, LV-037, LV-038, dan LV-039.

```go
func (s Service) SubmitReturnReport(ctx context.Context, actorID, requestID, report string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := domain.SubmitReturnReport(req, actor, report, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveReturnReport(ctx, updated, domain.TraceReturnReport); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}

func (s Service) RecordReturnWork(ctx context.Context, actorID, requestID string, returnDate time.Time) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := domain.RecordReturnWork(req, actor, returnDate, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveReturnWork(ctx, updated, domain.TraceReturnWork); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Review usecase berhasil meneruskan opsi konfirmasi ke domain.Decide dan Store.SaveDecision.
- SubmitReturnReport, RecordReturnWork, ConfirmReturnEmployee, dan ConfirmManagerReturn memanggil store method yang sesuai dan menyimpan event trace masing-masing.
- Pengguna dengan RoleHRD dapat memanggil List dan mendapatkan seluruh daftar permohonan cuti.

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S9. Daftarkan endpoint HTTP dan mapping error baru untuk proses kepulangan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Menambahkan rute HTTP baru pada Handler.Register:
- POST /api/v1/leave-requests/{id}/return-report (LV-036, submitReturnReport)
- POST /api/v1/leave-requests/{id}/record-return (LV-037, recordReturnWork)
- POST /api/v1/leave-requests/{id}/confirm-return-employee (LV-038, confirmReturnEmployee)
- POST /api/v1/leave-requests/{id}/confirm-manager-return (LV-039, confirmManagerReturn)
Memperbarui handler approve untuk menerima payload konfirmasi kepulangan jika durasi cuti <= 5 hari. Mendaftarkan pemetaan error baru pada slice failures (misalnya ErrEarlyReturnReport, ErrInvalidReport, domain.ErrForbidden, domain.ErrConflict) ke HTTP status dan kode problem yang sesuai.

**Alasan:** Menyediakan akses REST API untuk setiap interaksi user task alur kepulangan dan percabangan keputusan atasan.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.submitReturnReport)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/record-return", h.recordReturnWork)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return-employee", h.confirmReturnEmployee)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-manager-return", h.confirmManagerReturn)
}

func (h Handler) submitReturnReport(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in struct{ Report string `json:"report"` }
	if !decode(w, r, &in) { return }
	res, err := h.Service.SubmitReturnReport(r.Context(), actor(r), id, in.Report)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/return-report berhasil dipanggil dengan header X-Actor-Id.
- Endpoint POST /api/v1/leave-requests/{id}/record-return memvalidasi tanggal masuk kembali.
- Endpoint konfirmasi karyawan dan konfirmasi atasan merespons status 200 OK jika valid dan mengembalikan objek leave request terbaru.
- Error domain baru dipetakan ke status HTTP 400 Bad Request atau 403 Forbidden dengan payload JSON yang seragam.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S10. Perbarui tipe data TypeScript dan fungsi client API frontend

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S7, S8

Menambahkan 'hrd' ke dalam tipe union Role. Menambahkan properti baru pada interface LeaveRequest (require_employee_confirmation, require_manager_confirmation, return_report, return_reported_at, return_date, employee_confirmed_at, manager_confirmed_at). Menambahkan fungsi pemanggil client API: submitReturnReport, recordReturnWork, confirmReturnEmployee, confirmManagerReturn, dan memperbarui approveLeaveRequest agar mendukung passing parameter konfirmasi pilihan atasan.

**Alasan:** Menyesuaikan kontrak klien API pada frontend agar mendukung peran HRD dan pemanggilan user task proses kepulangan cuti.

```tsx
export type Role = 'employee' | 'manager' | 'hrd';

export interface ApproveLeaveInput {
  note?: string;
  requireEmployeeConfirmation?: boolean;
  requireManagerConfirmation?: boolean;
}

export function submitReturnReport(actorId: string, id: string, report: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/return-report`, actorId, {
    method: 'POST',
    body: JSON.stringify({ report }),
  });
}

export function recordReturnWork(actorId: string, id: string, returnDate: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/record-return`, actorId, {
    method: 'POST',
    body: JSON.stringify({ returnDate }),
  });
}

export function confirmReturnEmployee(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/confirm-return-employee`, actorId, { method: 'POST' });
}

export function confirmManagerReturn(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/confirm-manager-return`, actorId, { method: 'POST' });
}
```

**Kriteria penerimaan:**

- Tipe Role mengizinkan nilai 'hrd'.
- Fungsi client API untuk submitReturnReport, recordReturnWork, confirmReturnEmployee, dan confirmManagerReturn mengeksekusi request HTTP POST dengan format payload dan URL yang benar.
- Interface LeaveRequest mencakup semua field status kepulangan cuti.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S11. Perbarui panel review atasan untuk pilihan konfirmasi kepulangan dan aksi konfirmasi kehadiran

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 98%

Bergantung pada: S9, S10

Modifikasi ReviewItem agar saat cuti berdurasi <= 5 hari (request.days <= 5), atasan wajib mencentang opsi konfirmasi kepulangan (karyawan, atasan, atau keduanya, minimal satu) sebelum menyetujui, lalu mengirimkan preferensi tersebut melalui approveLeaveRequest(actorId, request.id, { requireEmployeeConfirmation, requireManagerConfirmation }). Tambahkan pula seksi daftar baru pada LeaveReviewPanel bagi atasan untuk mengonfirmasi kehadiran karyawan (LV-039) bagi permohonan yang disetujui dengan requireManagerConfirmation true dan belum dikonfirmasi (managerConfirmedAt null) dengan tombol aksi memanggil confirmManagerReturn(actorId, request.id).

**Alasan:** Sesuai keputusan BPMN GW-LV-KONFIRMASI-SPLIT dan aktivitas LV-039: saat cuti <= 5 hari disetujui, atasan menentukan siapa yang mengonfirmasi kepulangan dan atasan dapat mengonfirmasi kehadiran karyawan bila opsi tersebut aktif.

```tsx
const [reqEmp, setReqEmp] = useState(true);
const [reqMgr, setReqMgr] = useState(false);

if (decision === "approve" && request.days <= 5 && !reqEmp && !reqMgr) {
  setError("Pilih minimal satu pihak untuk konfirmasi kepulangan.");
  return;
}
const decided = decision === "approve"
  ? await approveLeaveRequest(actorId, request.id, { requireEmployeeConfirmation: reqEmp, requireManagerConfirmation: reqMgr })
  : await rejectLeaveRequest(actorId, request.id, note);
onDecided(decided);
```

**Kriteria penerimaan:**

- Jika request.days <= 5 dan kedua checkbox konfirmasi tidak dicentang saat klik Setujui, pesan error validasi muncul dan request API tidak terkirim.
- Jika minimal satu checkbox dicentang, approveLeaveRequest dipanggil dengan payload konfirmasi yang sesuai.
- Daftar konfirmasi kehadiran karyawan muncul untuk permohonan yang membutuhkan konfirmasi atasan, dan mengklik konfirmasi memanggil confirmManagerReturn.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)

#### S12. Buat form penyerahan laporan kembali kerja karyawan

**CREATE** `frontend/features/leave/leave-return-report-form.tsx` · `LeaveReturnReportForm` · disimpulkan · 98%

Bergantung pada: S9, S10

Buat komponen formulir LeaveReturnReportForm untuk aktivitas LV-036. Form hanya ditampilkan atau diizinkan bagi pemohon cuti berdurasi > 5 hari yang telah berstatus APPROVED. Komponen memvalidasi bahwa tanggal sekarang minimal adalah hari setelah request.endDate (now > endDate), membatasi teks ringkasan laporan maksimal 500 karakter, dan saat diserahkan memanggil client API submitReturnReport(actorId, request.id, report).

**Alasan:** Sesuai BPMN LV-036: Karyawan menyerahkan laporan kembali kerja paling banyak 500 karakter dan baru bisa dikirim mulai hari setelah tanggal selesai cuti.

```tsx
export function LeaveReturnReportForm({ actorId, request, onSubmitted }: Props) {
  const [report, setReport] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const isEligible = new Date().toISOString().slice(0, 10) > request.endDate;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!isEligible) { setError("Laporan baru bisa dikirim mulai hari setelah cuti selesai."); return; }
    if (!report.trim() || report.length > 500) { setError("Laporan wajib diisi (maks 500 karakter)."); return; }
    setLoading(true);
    try {
      const res = await submitReturnReport(actorId, request.id, report);
      onSubmitted(res);
    } catch (err: any) { setError(err.message || "Gagal menyerahkan laporan"); }
    finally { setLoading(false); }
  }
  return (
    <form className="leave-card leave-form leave-return-form" onSubmit={submit}>
      <h3>Laporan Kembali Kerja</h3>
      <textarea maxLength={500} value={report} onChange={(e) => setReport(e.target.value)} disabled={!isEligible} />
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={loading || !isEligible}>Kirim Laporan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Textarea dibatasi maksimal 500 karakter.
- Jika tanggal sekarang belum melewati request.endDate, tombol kirim dinonaktifkan atau submit dicegah dengan pesan error.
- Pemanggilan submitReturnReport berhasil meneruskan teks laporan ke API backend dan memicu callback onSubmitted.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S13. Perbarui label status cuti dan pemetaan status kepulangan

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 99%

Bergantung pada: S9, S10

Perbarui pemetaan STATUS_LABEL pada frontend/features/leave/status.ts dengan menambahkan status COMPLETED ('Selesai'). Tambahkan fungsi pembantu formatReturnProgress untuk menghasilkan label deskriptif kondisi permohonan cuti disetujui (misalnya menunggu laporan karyawan, menunggu kehadiran HRD, atau menunggu konfirmasi).

**Alasan:** Status COMPLETED ditambahkan ke siklus hidup pengajuan cuti setelah proses kepulangan selesai, dan label status perlu ditampilkan seragam pada daftar antarmuka.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  COMPLETED: "Selesai",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['COMPLETED'] mengembalikan string 'Selesai'.
- Komponen yang mengimpor STATUS_LABEL dapat merender status COMPLETED tanpa galat tipe TypeScript.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S14. Perbarui tabel LeaveList untuk menampilkan status dan info kepulangan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 98%

Bergantung pada: S9, S10

Modifikasi rendering kolom status dan catatan pada komponen LeaveList di frontend/features/leave/leave-list.tsx untuk menampilkan badge status COMPLETED, serta informasi tambahan seperti tanggal kembali bekerja yang dicatat HRD (returnDate) atau indikator ringkasan laporan kepulangan jika ada.

**Alasan:** Sesuai catatan diagram BPMN bahwa karyawan dan reviewer dapat melihat perkembangan keputusan cuti dan kepulangan pada daftar permintaan cuti.

```tsx
<td>
  <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
    {STATUS_LABEL[r.status] ?? r.status}
  </span>
  {r.returnDate && <small className="leave-muted"> (Masuk: {r.returnDate})</small>}
</td>
```

**Kriteria penerimaan:**

- Tabel cuti menampilkan badge status 'Selesai' ketika request berstatus COMPLETED.
- Jika request memiliki returnDate, tanggal tersebut ditampilkan di samping status cuti.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S15. Integrasikan peran HRD dan pasang seluruh komponen kepulangan kerja pada workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 98%

Bergantung pada: S9, S10

Perbarui LeaveWorkspace untuk mendukung peran baru HRD (lane C8). Periksa role aktor aktif (const isHrd = actor?.role === 'hrd'). Jika pengguna adalah HRD, tampilkan panel LeaveHrdPanel dan daftar seluruh permohonan cuti. Jika pengguna adalah karyawan, pasang komponen LeaveReturnConfirmPanel dan formulir penyerahan laporan kembali kerja LeaveReturnReportForm bagi permohonan yang berstatus APPROVED, durasi > 5 hari, dan belum memiliki returnReport.

**Alasan:** Mengintegrasikan lane HRD (C8) dan alur user task baru (LV-036, LV-037, LV-038) ke dalam antarmuka kerja utama /cuti.

```tsx
const isHrd = actor?.role === "hrd";
const isManager = actor?.role === "manager";

return (
  <main className="leave-page">
    {/* ... header ... */}
    <div className="leave-grid">
      {isHrd && <LeaveHrdPanel actorId={actorId} requests={requests} onRecorded={reload} />}
      {!isHrd && !isManager && (
        <>
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
          <LeaveReturnConfirmPanel actorId={actorId} requests={requests} onConfirmed={reload} />
          {requests.filter(r => r.employeeId === actorId && r.days > 5 && r.status === 'APPROVED' && !r.returnReport).map(r => (
            <LeaveReturnReportForm key={r.id} actorId={actorId} request={r} onSubmitted={reload} />
          ))}
        </>
      )}
      {/* ... review panel & list ... */}
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Aktor dengan role HRD melihat komponen LeaveHrdPanel dan tidak melihat form pengajuan cuti baru.
- Aktor karyawan dengan cuti > 5 hari yang disetujui melihat form LeaveReturnReportForm.
- Aktor karyawan dengan cuti <= 5 hari yang mewajibkan konfirmasi melihat LeaveReturnConfirmPanel.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S16. Buat komponen panel HRD untuk mencatat kehadiran kembali

**CREATE** `frontend/features/leave/leave-hrd-panel.tsx` · `LeaveHrdPanel` · disimpulkan · 98%

Bergantung pada: S9, S10

Buat komponen LeaveHrdPanel untuk aktivitas LV-037 yang hanya diakses pengguna dengan peran HRD. Panel memfilter daftar permohonan cuti yang telah disetujui (status APPROVED) dengan durasi > 5 hari yang belum memiliki returnDate. HRD dapat memasukkan tanggal masuk kembali pada input date dan menekan tombol pencatatan yang memanggil recordReturnWork(actorId, requestId, returnDate).

**Alasan:** Sesuai BPMN LV-037: Pengguna dengan peran HRD mencatat kehadiran kembali karyawan dengan mengisi tanggal masuk kembali.

```tsx
export function LeaveHrdPanel({ actorId, requests, onRecorded }: Props) {
  const pendingHrd = requests.filter((r) => r.status === "APPROVED" && r.days > 5 && !r.returnDate);
  const [dateMap, setDateMap] = useState<Record<string, string>>({});

  async function handleRecord(id: string) {
    const date = dateMap[id];
    if (!date) return;
    const res = await recordReturnWork(actorId, id, date);
    onRecorded(res);
  }
  return (
    <section className="leave-card leave-hrd-panel">
      <h2>Pencatatan Kehadiran Kembali (HRD)</h2>
      {pendingHrd.length === 0 ? <p className="leave-muted">Tidak ada data yang menunggu.</p> : (
        <ul className="leave-hrd-list">
          {pendingHrd.map((r) => (
            <li key={r.id} className="leave-hrd-item">
              <span>{r.employeeName} ({r.days} hari) - Selesai: {r.endDate}</span>
              <input type="date" value={dateMap[r.id] || ""} onChange={(e) => setDateMap({ ...dateMap, [r.id]: e.target.value })} />
              <button type="button" onClick={() => handleRecord(r.id)}>Catat Masuk</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Hanya menampilkan cuti disetujui > 5 hari yang belum memiliki returnDate.
- Menginput tanggal kembali dan mengklik Catat Masuk memanggil recordReturnWork(actorId, id, date).
- Setelah pemanggilan berhasil, callback onRecorded dipanggil untuk memuat ulang daftar data.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S17. Buat panel konfirmasi kembali bekerja oleh karyawan

**CREATE** `frontend/features/leave/leave-return-confirm-panel.tsx` · `LeaveReturnConfirmPanel` · disimpulkan · 98%

Bergantung pada: S9, S10

Buat komponen LeaveReturnConfirmPanel untuk aktivitas LV-038. Komponen memfilter permohonan cuti milik karyawan aktif yang disetujui (status APPROVED), berdurasi <= 5 hari, memiliki requireEmployeeConfirmation bernilai true, dan belum dikonfirmasi (employeeConfirmedAt bernilai null). Menyediakan tombol 'Saya Sudah Kembali Bekerja' yang memanggil confirmReturnEmployee(actorId, request.id) dan meneruskan hasil ke callback onConfirmed.

**Alasan:** Sesuai BPMN LV-038: Karyawan mengonfirmasi bahwa ia telah kembali bekerja setelah cuti durasi singkat yang mewajibkan konfirmasi karyawan.

```tsx
export function LeaveReturnConfirmPanel({ actorId, requests, onConfirmed }: Props) {
  const needsConfirm = requests.filter(
    (r) => r.employeeId === actorId && r.requireEmployeeConfirmation && !r.employeeConfirmedAt && r.status === "APPROVED"
  );
  if (needsConfirm.length === 0) return null;
  return (
    <section className="leave-card leave-confirm-panel">
      <h2>Konfirmasi Kembali Bekerja</h2>
      <ul className="leave-confirm-list">
        {needsConfirm.map((r) => (
          <li key={r.id} className="leave-confirm-item">
            <span>Cuti {formatRange(r.startDate, r.endDate)} ({r.days} hari)</span>
            <button type="button" onClick={async () => onConfirmed(await confirmReturnEmployee(actorId, r.id))}>
              Saya Sudah Kembali Bekerja
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen tidak merender apa pun jika tidak ada cuti yang membutuhkan konfirmasi karyawan.
- Menampilkan daftar cuti yang menunggu konfirmasi karyawan dengan benar.
- Menekan tombol konfirmasi memanggil confirmReturnEmployee(actorId, request.id).

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S18. Tambahkan gaya visual untuk badge completed, form laporan kembali, panel HRD, dan panel konfirmasi

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 99%

Bergantung pada: S11, S12, S13, S14, S15, S16, S17

Perbarui frontend/features/leave/leave.css dengan menambahkan styling untuk badge status completed (.leave-status--completed), tata letak opsi checkbox konfirmasi kepulangan pada panel atasan (.leave-checkbox-group, .leave-checkbox), form penyerahan laporan kembali kerja (.leave-return-form), panel pencatatan kehadiran HRD (.leave-hrd-panel, .leave-hrd-list, .leave-hrd-item), serta panel konfirmasi kembali kerja (.leave-confirm-panel, .leave-confirm-list, .leave-confirm-item) menggunakan token CSS desain sistem yang telah tersedia.

**Alasan:** Menyediakan implementasi gaya CSS menyeluruh sesuai checklist style.screen untuk aktivitas LV-036, LV-037, LV-038, dan LV-039.

```css
.leave-status--completed {
  background: #e6f4ea;
  color: #137333;
}

.leave-checkbox-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 12px 0;
}

.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}

.leave-return-form textarea {
  width: 100%;
  min-height: 80px;
  margin-top: 8px;
}

.leave-hrd-list, .leave-confirm-list {
  list-style: none;
  padding: 0;
  margin: 12px 0 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.leave-hrd-item, .leave-confirm-item {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}
```

**Kriteria penerimaan:**

- Badge .leave-status--completed menampilkan warna latar dan teks status selesai yang terbaca jelas.
- Checkbox konfirmasi pada panel review memiliki tata letak teratur dan label dapat diklik.
- Elemen input tanggal dan aksi pada panel HRD dan panel konfirmasi tertata rapi sesuai token CSS dan ukuran layar responsif.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S19. Uji aturan cabang persetujuan durasi cuti dan validasi pilihan konfirmasi kepulangan

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Perbarui TestApproveRecordsTheDecision dan tambahkan unit test untuk memverifikasi logika percabangan: durasi <= 5 hari (cabang Tidak) dan durasi > 5 hari (cabang Ya). Verifikasi bahwa cuti <= 5 hari mewajibkan atasan memilih minimal satu pihak konfirmasi (karyawan, atasan, atau keduanya), serta menolak persetujuan jika tidak ada opsi konfirmasi yang dipilih.

**Alasan:** Sesuai keputusan analis untuk C1, C2, dan C3 serta aturan diagram bahwa cuti <= 5 hari mewajibkan pemilihan konfirmasi kepulangan (karyawan, atasan, atau keduanya) minimal satu.

```go
func TestApproveConfirmationOptions(t *testing.T) {
	reqShort, _ := NewRequest(rina, day(17), day(19), "Singkat", now) // 3 hari <= 5
	// Gagal jika kedua opsi false
	_, err := DecideWithConfirmation(reqShort, budi, DecisionApprove, "", false, false, now)
	if !errors.Is(err, ErrConfirmationRequired) {
		t.Fatalf("want ErrConfirmationRequired, got %v", err)
	}
	// Berhasil jika salah satu atau keduanya dipilih
	got, err := DecideWithConfirmation(reqShort, budi, DecisionApprove, "", true, false, now)
	if err != nil || !got.RequireEmployeeConfirmation || got.RequireManagerConfirmation {
		t.Fatalf("unexpected result: %+v", got)
	}
	reqLong, _ := NewRequest(rina, day(1), day(10), "Panjang", now) // 10 hari > 5
	gotLong, err := DecideWithConfirmation(reqLong, budi, DecisionApprove, "", false, false, now)
	if err != nil || gotLong.Status != StatusApproved {
		t.Fatalf("cuti > 5 hari harus lolos tanpa opsi konfirmasi pendek: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memastikan cuti <= 5 hari menolak persetujuan jika RequireEmployeeConfirmation dan RequireManagerConfirmation bernilai false
- Pengujian memastikan cuti <= 5 hari berhasil disetujui jika minimal satu opsi konfirmasi dipilih
- Pengujian memastikan cuti > 5 hari berhasil disetujui untuk masuk ke cabang laporan/kehadiran kerja

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S20. Uji usecase alur kepulangan: serahkan laporan, catat kehadiran HRD, dan konfirmasi kepulangan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S18

Tambahkan unit tests pada application/service_test.go untuk menguji SubmitReturnReport (menolak jika pelapor bukan pemohon, status bukan APPROVED, teks > 500 karakter, atau belum hari setelah selesai cuti; sukses mencatat TraceReturnReport LV-036), RecordReturnWork (menolak jika bukan peran HRD; sukses mencatat TraceReturnWork LV-037), ConfirmReturnEmployee (menolak jika bukan pemohon atau tidak butuh konfirmasi; mencatat LV-038), dan ConfirmManagerReturn (menolak jika bukan manajer atau pemohon sendiri; mencatat LV-039). Pastikan status transisi ke COMPLETED jika seluruh prasyarat kepulangan selesai.

**Alasan:** Memenuhi checklist test.flow untuk C4, C5, C6, dan C7 guna memastikan service layer menegakkan kontrol akses, validasi bisnis, dan pencatatan audit log trace.

```go
func TestSubmitReturnReportRules(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// req dibuat dan disetujui dengan durasi > 5 hari
	req, _ := store.Create(context.Background(), domain.LeaveRequest{
		EmployeeID: "e-rina", Status: domain.StatusApproved, Days: 6,
		EndDate: time.Date(2026, 11, 20, 0, 0, 0, 0, time.UTC),
	}, domain.TraceApprove)
	// Laporan ditolak jika dikirim sebelum hari setelah selesai cuti
	svc.Now = func() time.Time { return time.Date(2026, 11, 20, 10, 0, 0, 0, time.UTC) }
	_, err := svc.SubmitReturnReport(context.Background(), "e-rina", req.ID, "Laporan selesai")
	if !errors.Is(err, domain.ErrEarlyReturnReport) {
		t.Fatalf("want ErrEarlyReturnReport, got %v", err)
	}
	// Sukses jika hari setelahnya
	svc.Now = func() time.Time { return time.Date(2026, 11, 21, 8, 0, 0, 0, time.UTC) }
	updated, err := svc.SubmitReturnReport(context.Background(), "e-rina", req.ID, "Laporan ringkas")
	if err != nil || updated.ReturnReport == nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Unit test memverifikasi laporan gagal bila dikirim pada atau sebelum tanggal berakhirnya cuti
- Unit test memverifikasi laporan gagal jika karakter melebihi 500 karakter atau dilakukan bukan oleh pemohon
- Unit test memverifikasi pencatatan kehadiran oleh HRD gagal bila actor bukan HRD
- Unit test memverifikasi konfirmasi karyawan dan manager menghasilkan trace event LV-038 dan LV-039
- Unit test memverifikasi status berubah menjadi COMPLETED saat seluruh kepulangan lengkap

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S21. Uji handler HTTP endpoint penyerahan laporan dan konfirmasi kepulangan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S18

Tambahkan pengujian HTTP handler untuk rute POST /api/v1/leave-requests/{id}/return-report dan POST /api/v1/leave-requests/{id}/confirm-manager-return. Verifikasi mapping status response HTTP (200 OK untuk payload valid, 400/422 jika input tidak valid, 403 Forbidden untuk aktor tidak berwenang).

**Alasan:** Sesuai checklist test.flow pada layer HTTP handler untuk memastikan controller mem-parsing parameter, memanggil usecase, dan merespons format JSON serta HTTP status yang benar.

```go
func TestSubmitReturnReportEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// setup request approved
	req, _ := store.Create(context.Background(), domain.LeaveRequest{
		EmployeeID: "e-rina", Status: domain.StatusApproved, Days: 6,
		EndDate: time.Date(2026, 11, 10, 0, 0, 0, 0, time.UTC),
	}, domain.TraceApprove)
	payload := `{"report":"Ringkasan pekerjaan kembali lancar."}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+req.ID+"/return-report", "e-rina", payload)
	if code != http.StatusOK || body["data"] == nil {
		t.Fatalf("submit return report handler failed: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/return-report mengembalikan 200 OK saat payload valid dan pemohon sesuai
- POST /api/v1/leave-requests/{id}/confirm-manager-return mengembalikan 200 OK untuk atasan dan 403/400 jika tidak valid

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S22. Uji komponen LeaveReturnReportForm untuk validasi panjang teks dan pengiriman API

**CREATE** `frontend/features/leave/leave-return-report-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S18

Buat unit test komponen LeaveReturnReportForm menggunakan React Testing Library dan Vitest. Uji batas karakter <= 500, penonaktifan tombol / pesan kesalahan jika tanggal belum melewati tanggal selesai cuti, serta pemanggilan submitReturnReport dengan payload teks yang tepat.

**Alasan:** Memenuhi checklist test.ui untuk C4 dalam memvalidasi perilaku form laporan kembali kerja.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnReportForm } from "./leave-return-report-form";

describe("LeaveReturnReportForm", () => {
  it("validates character length and submits report", async () => {
    const submitSpy = vi.spyOn(api, "submitReturnReport").mockResolvedValue({ id: "r1" } as any);
    const onSubmitted = vi.fn();
    const req = { id: "r1", endDate: "2020-01-01", status: "APPROVED" as const } as any;
    render(<LeaveReturnReportForm actorId="e-rina" request={req} onSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.type(screen.getByRole("textbox"), "Laporan kembali bekerja.");
    await user.click(screen.getByRole("button", { name: "Kirim Laporan" }));

    expect(submitSpy).toHaveBeenCalledWith("e-rina", "r1", "Laporan kembali bekerja.");
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender textarea dengan batas maxLength 500
- Komponen menampilkan pesan error jika teks kosong atau tanggal cuti belum terlewati
- Komponen memanggil submitReturnReport saat tombol kirim diklik dengan data valid

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S23. Uji komponen LeaveHrdPanel untuk pencatatan tanggal kehadiran kembali oleh HRD

**CREATE** `frontend/features/leave/leave-hrd-panel.test.tsx` · disimpulkan · 90%

Bergantung pada: S18

Buat unit test untuk LeaveHrdPanel yang memverifikasi daftar cuti yang menunggu tanggal masuk kembali, input tanggal masuk kembali, dan pemanggilan client API recordReturnWork saat tombol diklik.

**Alasan:** Memenuhi checklist test.ui untuk C5 untuk memastikan interaksi komponen pencatatan kepulangan oleh HRD bekerja semestinya.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHrdPanel } from "./leave-hrd-panel";

describe("LeaveHrdPanel", () => {
  it("renders approved leaves > 5 days and records return date", async () => {
    const recordSpy = vi.spyOn(api, "recordReturnWork").mockResolvedValue({ id: "r1" } as any);
    const onRecorded = vi.fn();
    const requests = [{ id: "r1", employeeName: "Rina", days: 6, endDate: "2026-11-20", status: "APPROVED" as const, returnDate: null }] as any;
    render(<LeaveHrdPanel actorId="e-siti" requests={requests} onRecorded={onRecorded} />);

    expect(screen.getByText(/Rina/)).toBeInTheDocument();
    const dateInput = screen.getByRole("textbox"); // atau input[type=date]
    await userEvent.type(dateInput, "2026-11-21");
    await userEvent.click(screen.getByRole("button", { name: "Catat Masuk" }));

    expect(recordSpy).toHaveBeenCalledWith("e-siti", "r1", "2026-11-21");
    expect(onRecorded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Panel menampilkan baris cuti yang berstatus APPROVED, durasi > 5 hari, dan returnDate bernilai null
- Menginput tanggal dan mengklik 'Catat Masuk' memanggil recordReturnWork dengan parameter yang sesuai

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S24. Uji komponen LeaveReturnConfirmPanel untuk konfirmasi kehadiran mandiri oleh karyawan

**CREATE** `frontend/features/leave/leave-return-confirm-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S18

Buat unit test untuk LeaveReturnConfirmPanel yang memverifikasi bahwa pengajuan cuti yang memerlukan konfirmasi karyawan (requireEmployeeConfirmation === true && !employeeConfirmedAt) ditampilkan dan tombol konfirmasi memanggil confirmReturnEmployee.

**Alasan:** Memenuhi checklist test.ui untuk C6 dalam menguji antarmuka konfirmasi mandiri karyawan pemohon.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnConfirmPanel } from "./leave-return-confirm-panel";

describe("LeaveReturnConfirmPanel", () => {
  it("allows employee to confirm their return to work", async () => {
    const confirmSpy = vi.spyOn(api, "confirmReturnEmployee").mockResolvedValue({ id: "r1" } as any);
    const onConfirmed = vi.fn();
    const reqs = [{
      id: "r1", employeeId: "e-rina", days: 3, status: "APPROVED" as const,
      requireEmployeeConfirmation: true, employeeConfirmedAt: null,
      startDate: "2026-11-17", endDate: "2026-11-19"
    }] as any;
    render(<LeaveReturnConfirmPanel actorId="e-rina" requests={reqs} onConfirmed={onConfirmed} />);

    const btn = screen.getByRole("button", { name: "Saya Sudah Kembali Bekerja" });
    await userEvent.click(btn);

    expect(confirmSpy).toHaveBeenCalledWith("e-rina", "r1");
    expect(onConfirmed).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Panel hanya menampilkan pengajuan milik karyawan dengan requireEmployeeConfirmation = true dan belum dikonfirmasi
- Mengklik tombol memanggil confirmReturnEmployee dan memicu callback onConfirmed

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S25. Uji panel review atasan untuk pilihan konfirmasi cuti <= 5 hari, aksi konfirmasi kehadiran, dan otorisasi

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S18

Perbarui leave-review-panel.test.tsx untuk menguji bahwa saat menyetujui cuti <= 5 hari, checkbox konfirmasi (karyawan / atasan) wajib dipilih minimal satu sebelum request approve dikirim. Tambahkan test untuk pengujian konfirmasi kehadiran karyawan oleh atasan (confirmManagerReturn) serta pengujian autorisasi peran (test.authz) memastikan hanya atasan yang dapat melihat/menjalankan aksi review.

**Alasan:** Memenuhi checklist test.ui dan test.authz untuk C7 dan C8, memvalidasi form review atasan dan pemisahan hak akses.

```tsx
it("requires at least one confirmation party when approving leave <= 5 days", async () => {
  const approveSpy = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);

  // Asumsi default satu checkbox terpilih; uncheck semua lalu klik Setujui
  const checkboxes = screen.getAllByRole("checkbox");
  for (const cb of checkboxes) {
    if ((cb as HTMLInputElement).checked) await userEvent.click(cb);
  }
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByText("Pilih minimal satu pihak untuk konfirmasi kepulangan.")).toBeInTheDocument();
  expect(approveSpy).not.toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Validasi error muncul jika atasan mengosongkan kedua opsi konfirmasi kepulangan pada cuti <= 5 hari
- approveLeaveRequest dipanggil menyertakan requireEmployeeConfirmation dan requireManagerConfirmation
- Aksi konfirmasi atasan memanggil confirmManagerReturn dengan actorId dan requestId yang benar

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S7)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' (Ya vs Tidak) dievaluasi otomatis oleh sistem berdasarkan data lama cuti yang tersimpan, bukan dipilih oleh pengguna melalui antarmuka.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `api.decision`: tidak berlaku (Cabang 'Tidak' dihasilkan secara otomatis oleh sistem dari data lama cuti yang sudah ada, sehingga tidak ada nilai input keputusan baru pada API persetujuan.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S7)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S19)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `state.guard`: ditangani (S7)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `ui.decision`: tidak berlaku (Keputusan apakah cuti lebih dari 5 hari (lama_cuti > 5) dievaluasi secara otomatis oleh sistem berdasarkan data pengajuan yang tersimpan, bukan dipilih manual oleh pengguna di antarmuka.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `api.decision`: tidak berlaku (Evaluasi lama_cuti > 5 ditangani secara internal oleh sistem dari data pengajuan cuti yang sudah ada, sehingga endpoint API keputusan persetujuan tidak memerlukan penambahan parameter opsi keputusan baru untuk cabang ini.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `usecase.branch`: ditangani (S7)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `test.branches`: ditangani (S19)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S7)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S7)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `ui.outcome`: ditangani (S11)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `api.decision`: ditangani (S9)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S19)
- `ACTIVITY_ADDED:LV-036` `ui.screen`: ditangani (S12, S15)
- `ACTIVITY_ADDED:LV-036` `style.screen`: ditangani (S18)
- `ACTIVITY_ADDED:LV-036` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-036` `api.client`: ditangani (S10)
- `ACTIVITY_ADDED:LV-036` `api.errors`: ditangani (S9)
- `ACTIVITY_ADDED:LV-036` `usecase.handler`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-036` `state.transition`: ditangani (S7)
- `ACTIVITY_ADDED:LV-036` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-036` `ui.status_label`: ditangani (S13, S14)
- `ACTIVITY_ADDED:LV-036` `test.flow`: ditangani (S20, S21)
- `ACTIVITY_ADDED:LV-036` `test.ui`: ditangani (S22)
- `ACTIVITY_ADDED:LV-037` `ui.screen`: ditangani (S15, S16)
- `ACTIVITY_ADDED:LV-037` `style.screen`: ditangani (S18)
- `ACTIVITY_ADDED:LV-037` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-037` `api.client`: ditangani (S10)
- `ACTIVITY_ADDED:LV-037` `api.errors`: ditangani (S9)
- `ACTIVITY_ADDED:LV-037` `usecase.handler`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-037` `state.transition`: ditangani (S7)
- `ACTIVITY_ADDED:LV-037` `db.schema`: ditangani (S1, S2, S5)
- `ACTIVITY_ADDED:LV-037` `ui.status_label`: ditangani (S16)
- `ACTIVITY_ADDED:LV-037` `test.flow`: ditangani (S20)
- `ACTIVITY_ADDED:LV-037` `test.ui`: ditangani (S23)
- `ACTIVITY_ADDED:LV-038` `ui.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-038` `style.screen`: ditangani (S18)
- `ACTIVITY_ADDED:LV-038` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-038` `api.client`: ditangani (S10)
- `ACTIVITY_ADDED:LV-038` `api.errors`: ditangani (S9)
- `ACTIVITY_ADDED:LV-038` `usecase.handler`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-038` `state.transition`: ditangani (S7)
- `ACTIVITY_ADDED:LV-038` `db.schema`: ditangani (S1, S2, S6)
- `ACTIVITY_ADDED:LV-038` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-038` `test.flow`: ditangani (S20)
- `ACTIVITY_ADDED:LV-038` `test.ui`: ditangani (S24)
- `ACTIVITY_ADDED:LV-039` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-039` `style.screen`: ditangani (S18)
- `ACTIVITY_ADDED:LV-039` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-039` `api.client`: ditangani (S10)
- `ACTIVITY_ADDED:LV-039` `api.errors`: ditangani (S9)
- `ACTIVITY_ADDED:LV-039` `usecase.handler`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-039` `state.transition`: ditangani (S7)
- `ACTIVITY_ADDED:LV-039` `db.schema`: ditangani (S1, S2, S6)
- `ACTIVITY_ADDED:LV-039` `ui.status_label`: ditangani (S11, S13)
- `ACTIVITY_ADDED:LV-039` `test.flow`: ditangani (S20, S21)
- `ACTIVITY_ADDED:LV-039` `test.ui`: ditangani (S25)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S10)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S15)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S25)

## Asumsi

- Evaluasi 'Lebih dari 5 hari?' dilakukan secara otomatis oleh sistem menggunakan atribut lama cuti (days) yang telah dihitung saat pengajuan cuti.
- lama_cuti dihitung dari field days yang sudah tersimpan pada pengajuan cuti (leave_requests.days), yang kedua ujungnya sudah dihitung sejak pengajuan awal.
- Pilihan konfirmasi kepulangan (karyawan, atasan, atau keduanya) dikirimkan oleh atasan bersamaan dengan aksi persetujuan (approve) untuk cuti berdurasi <= 5 hari.
- Pengajuan cuti yang memerlukan laporan kembali kerja adalah cuti dengan lama cuti > 5 hari yang telah disetujui (status APPROVED).
- Status utama entitas tetap APPROVED sampai proses paralel kehadiran kembali (HRD) dan laporan selesai.
- Peran HRD direpresentasikan dengan nilai 'hrd' pada kolom role di tabel employees.
- Pencatatan kehadiran kembali oleh HRD dilakukan pada permintaan cuti berdurasi lebih dari 5 hari yang telah disetujui (APPROVED).
- Karyawan hanya dapat melakukan 'Konfirmasi kembali bekerja' jika status permintaan telah disetujui, durasi cuti <= 5 hari, dan opsi konfirmasi_karyawan dipilih saat persetujuan cuti.
- Aksi konfirmasi hanya dapat dijalankan oleh karyawan pemilik permohonan cuti tersebut.
- Atasan yang berhak mengonfirmasi kehadiran adalah atasan dari karyawan atau pengguna dengan peran manager.
- Aksi konfirmasi kehadiran karyawan dapat dilakukan setelah cuti disetujui jika opsi konfirmasi_atasan dipilih pada gateway split.
- Peran pengguna pada database disimpan sebagai teks/string sederhana (misal 'hrd') pada kolom role tabel employees seperti contoh 'employee' dan 'manager'.

## Risiko

- Apakah pengajuan cuti berstatus APPROVED beralih ke status intermediate khusus saat menunggu laporan/konfirmasi, atau tetap berstatus APPROVED hingga COMPLETED saat kedua cabang selesai?
- Apakah batas waktu pengisian kehadiran kembali oleh HRD dibatasi maksimal sekian hari setelah cuti selesai, atau fleksibel kapan pun karyawan hadir?
- Apakah konfirmasi kembali bekerja oleh karyawan dan kehadiran oleh atasan memiliki urutan tertentu jika keduanya dipilih oleh atasan, atau sepenuhnya paralel tanpa dependensi?
- Apakah pelaporan kembali kerja dan pencatatan oleh HRD dapat dilakukan tanpa batasan waktu maksimal setelah tanggal selesai cuti terlewati?
- Apakah ada batasan waktu (deadline/SLA) maksimal berapa hari setelah tanggal selesai cuti karyawan wajib menyerahkan laporan atau HRD mencatat kehadiran kembali?
- Apakah atasan yang menyetujui cuti berhak mengubah pilihan konfirmasi kepulangan setelah status APPROVED tersimpan jika terjadi perubahan kondisi tim?
- Konkurensi saat dua aksi paralel (laporan karyawan dan pencatatan kehadiran HRD) atau dua konfirmasi selesai dalam waktu bersamaan untuk memperbarui status akhir menjadi COMPLETED.

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`db.schema`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveReturnReport`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveReturnWork`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveConfirmation`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- item: a usecase step cannot address this checklist item (`api.authz`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::Role`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitReturnReport`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubmitReturnReportEndpoint`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 15 calls · 181608 tokens · 165 s
