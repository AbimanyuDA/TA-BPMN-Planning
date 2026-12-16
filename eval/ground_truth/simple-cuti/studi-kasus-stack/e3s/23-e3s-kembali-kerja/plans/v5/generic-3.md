# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:56 UTC

## Ringkasan

Rencana ini menambahkan alur kepulangan cuti setelah persetujuan, mencakup pemisahan alur berdasarkan durasi cuti (> 5 hari atau <= 5 hari), peran HRD baru, penyerahan laporan kembali kerja, pencatatan kehadiran oleh HRD, serta konfirmasi kehadiran oleh karyawan atau atasan hingga status pengajuan cuti mencapai COMPLETED.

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

- **Temuan review**: Item checklist style.screen untuk aktivitas penambahan 'Konfirmasi kembali bekerja' (LV-038) belum ditangani dalam rencana. Style untuk layar/komponen konfirmasi karyawan perlu didefinisikan dan dipetakan.
- **Belum ada langkahnya**: Styles for that screen, reusing existing components and tokens (untuk: Added "Konfirmasi kembali bekerja" (Karyawan) on a branch of a decision.)
- **Perlu dikonfirmasi**: Apakah tanggal masuk kembali yang diisi oleh HRD dibatasi tidak boleh lebih awal dari tanggal selesai cuti?
- **Perlu dikonfirmasi**: Apakah konfirmasi kembali bekerja oleh karyawan memiliki batas waktu minimal atau maksimal (misalnya hanya dapat diklik setelah tanggal cuti berakhir atau kapan saja setelah cuti disetujui)?
- **Perlu dikonfirmasi**: Apakah konfirmasi kehadiran oleh atasan memiliki batas waktu tertentu setelah tanggal selesai cuti terlewati?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S4, S5 | - | S16, S17 |
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S4, S5 | - | S16, S17 |
| Konfirmasi kembali bekerja · `ADD_DECISION` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9 | S16, S18 |
| Serahkan laporan kembali kerja · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11, S15 | S17, S19 |
| Catat kehadiran kembali · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S12, S15 | S17, S20 |
| Konfirmasi kembali bekerja · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S13, S14 | S17, S18, S21 |
| Konfirmasi kehadiran karyawan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S10, S15 | S17, S22 |
| HRD · `LANE_ADDED` | S1, S2 | S4 | S7, S9 | S22 |

## Langkah per lapisan

### Database

#### S1. Migrasikan skema database untuk mendukung alur kepulangan cuti dan peran HRD

**CREATE** `backend/migrations/000003_return_workflow.up.sql` · disimpulkan · 95%

Membuat migrasi 000003_return_workflow.up.sql untuk: (1) Menyesuaikan constraint role pada tabel employees agar mendukung 'hrd', dan menyisipkan contoh akun HRD ('e-siti'); (2) Memperbarui constraint status pada leave_requests untuk mencakup status baru ('COMPLETED'); (3) Menambahkan kolom penanganan konfirmasi atasan (require_employee_confirm BOOLEAN, require_manager_confirm BOOLEAN); (4) Menambahkan kolom pelaporan kembali kerja (return_report VARCHAR(500), return_reported_at TIMESTAMPTZ); (5) Menambahkan kolom kehadiran kembali oleh HRD (return_attendance_date DATE, return_attendance_recorded_at TIMESTAMPTZ); (6) Menambahkan kolom konfirmasi kembali bekerja oleh karyawan dan manajer (employee_confirmed_at TIMESTAMPTZ, manager_confirmed_at TIMESTAMPTZ).

**Alasan:** Sesuai perubahan C1-C8, penambahan lane HRD membutuhkan nilai role baru pada tabel employees. Alur kepulangan cuti baru selesai setelah kepulangan tercatat (status 'COMPLETED' dan event pencatatan terkait). Cuti <= 5 hari membutuhkan pilihan konfirmasi kepulangan, sedangkan cuti > 5 hari membutuhkan laporan kembali kerja dan pencatatan kehadiran HRD.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti', 'hrd') ON CONFLICT (id) DO NOTHING;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'COMPLETED'));

ALTER TABLE leave_requests
    ADD COLUMN require_employee_confirm BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN require_manager_confirm BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN return_report TEXT CHECK (return_report IS NULL OR char_length(return_report) <= 500),
    ADD COLUMN return_reported_at TIMESTAMPTZ,
    ADD COLUMN return_attendance_date DATE,
    ADD COLUMN return_attendance_recorded_at TIMESTAMPTZ,
    ADD COLUMN employee_confirmed_at TIMESTAMPTZ,
    ADD COLUMN manager_confirmed_at TIMESTAMPTZ;
```

**Kriteria penerimaan:**

- Migrasi 000003_return_workflow.up.sql dapat dijalankan tanpa error di PostgreSQL.
- Role 'hrd' diizinkan pada tabel employees dan record e-siti terdaftar.
- Status 'COMPLETED' diizinkan pada leave_requests.
- Semua kolom baru (return_report, return_reported_at, return_attendance_date, employee_confirmed_at, manager_confirmed_at, require_employee_confirm, require_manager_confirm) tersedia di tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk alur kepulangan cuti dan peran HRD

**CREATE** `backend/migrations/000003_return_workflow.down.sql` · disimpulkan · 95%

Membuat file migrasi 000003_return_workflow.down.sql untuk mengembalikan perubahan kolom leave_requests, menghapus user demo HRD, serta mengembalikan constraint role dan status ke bentuk semula.

**Alasan:** Setiap file migrasi up memerlukan pendamping down.sql agar skema database dapat dikembalikan (rollback) secara bersih dan konsisten.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS require_employee_confirm,
    DROP COLUMN IF EXISTS require_manager_confirm,
    DROP COLUMN IF EXISTS return_report,
    DROP COLUMN IF EXISTS return_reported_at,
    DROP COLUMN IF EXISTS return_attendance_date,
    DROP COLUMN IF EXISTS return_attendance_recorded_at,
    DROP COLUMN IF EXISTS employee_confirmed_at,
    DROP COLUMN IF EXISTS manager_confirmed_at;

DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- File 000003_return_workflow.down.sql berhasil dieksekusi tanpa error.
- Tabel leave_requests dan employees kembali ke skema migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Store PostgreSQL untuk mendukung kolom dan aksi kepulangan cuti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Perbarui query SELECT dan pemindaian `scan` untuk memuat kolom-kolom baru (require_employee_confirm, require_manager_confirm, return_report, return_reported_at, return_attendance_date, return_attendance_recorded_at, employee_confirmed_at, manager_confirmed_at). Tambahkan method persistensi baru pada Store: (1) SaveReturnReport untuk karyawan menyerahkan laporan kembali kerja; (2) SaveReturnAttendance untuk HRD mencatat tanggal masuk kembali; (3) SaveEmployeeReturnConfirmation untuk konfirmasi kepulangan karyawan; (4) SaveManagerReturnConfirmation untuk konfirmasi kehadiran oleh atasan; serta perbarui SaveDecision untuk menyimpan konfigurasi konfirmasi (require_employee_confirm dan require_manager_confirm). Setiap pembaruan mengeksekusi tx dan menuliskan event audit ke tabel leave_events dalam satu transaksi.

**Alasan:** Data kepulangan cuti perlu disimpan ke database secara transaksional bersama dengan pencatatan trace di leave_events sesuai konvensi Store.

```go
func (s Store) SaveEmployeeReturnConfirmation(ctx context.Context, id, employeeID string, confirmedAt time.Time, newStatus string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET employee_confirmed_at = $2, status = CASE WHEN $3 <> '' THEN $3 ELSE status END
WHERE id::text = $1 AND employee_id = $4 AND status = 'APPROVED' AND employee_confirmed_at IS NULL`,
			id, confirmedAt, newStatus, employeeID)
		if err != nil {
			return fmt.Errorf("save employee return confirmation: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, employeeID, trace, newStatus, map[string]any{"confirmed_at": confirmedAt})
	})
}
```

**Kriteria penerimaan:**

- Metode SaveEmployeeReturnConfirmation berhasil memperbarui kolom employee_confirmed_at dan mencatat audit event.
- Semua query SELECT memetakan kolom baru ke domain LeaveRequest tanpa panic/error scanning.
- Transaksi rollback jika terjadi kegagalan penulisan leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:43-51` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Perbarui model domain, aturan persetujuan, dan metode transisi kepulangan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan RoleHRD ('hrd') dan StatusCompleted ('COMPLETED') serta konstanta trace untuk langkah baru: TraceReturnReport ('LV-036'), TraceReturnAttendance ('LV-037'), TraceConfirmEmployee ('LV-038'), dan TraceConfirmManager ('LV-039'). Memperbarui struct LeaveRequest dengan field kepulangan (RequireEmployeeConfirm, RequireManagerConfirm, ReturnReport, ReturnReportedAt, ReturnAttendanceDate, ReturnAttendanceRecordedAt, EmployeeConfirmedAt, ManagerConfirmedAt). Menyesuaikan Decide agar untuk cuti <= 5 hari memvalidasi minimal salah satu opsi konfirmasi (karyawan atau atasan) aktif. Menambahkan method validasi domain: SubmitReturnReport (hanya pemilik, status APPROVED, laporan maksimal 500 karakter, tanggal kirim minimal H+1 dari EndDate), RecordReturnAttendance (hanya role HRD, status APPROVED), ConfirmEmployeeReturn (hanya pemilik, status APPROVED, require_employee_confirm aktif), dan ConfirmManagerReturn (hanya atasan/bukan pemilik, status APPROVED, require_manager_confirm aktif). Menghitung transisi status menuju COMPLETED jika seluruh prasyarat kepulangan telah terpenuhi.

**Alasan:** Sesuai keputusan analisis C1, C2, C3, C4, C5, C6, C7, dan C8, domain perlu mendukung percabangan durasi cuti, pemilihan konfirmasi atasan, pelaporan pasca cuti, serta peran HRD.

```go
const (
	RoleHrd Role = "hrd"
	StatusCompleted Status = "COMPLETED"
	TraceReturnReport     = "LV-036"
	TraceReturnAttendance = "LV-037"
	TraceConfirmEmployee  = "LV-038"
	TraceConfirmManager   = "LV-039"
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, reqEmp, reqMgr bool, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == reviewer.ID { return LeaveRequest{}, ErrSelfReview }
	if req.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	next := req
	if decision == DecisionApprove {
		next.Status = StatusApproved
		if req.Days <= 5 {
			if !reqEmp && !reqMgr { return LeaveRequest{}, errors.New("at least one confirmation required") }
			next.RequireEmployeeConfirm, next.RequireManagerConfirm = reqEmp, reqMgr
		}
	} else if decision == DecisionReject {
		if strings.TrimSpace(note) == "" { return LeaveRequest{}, ErrNoteRequired }
		next.Status = StatusRejected
	} else { return LeaveRequest{}, ErrUnknownDecision }
	next.ReviewerID, next.ReviewNote, next.DecidedAt = reviewer.ID, strings.TrimSpace(note), &now
	return next, nil
}
```

**Kriteria penerimaan:**

- Persetujuan cuti berdurasi <= 5 hari menolak jika kedua flag konfirmasi bernilai false.
- RoleHRD dan StatusCompleted terdefinisi pada domain.
- Laporan kembali kerja ditolak jika diserahkan pada atau sebelum EndDate atau melebihi 500 karakter.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Perbarui interface Store dan usecase service untuk aksi-aksi kepulangan cuti

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan method pada interface Store: SaveReturnReport, SaveReturnAttendance, SaveEmployeeReturnConfirmation, dan SaveManagerReturnConfirmation. Memperbarui signature method Review untuk menerima parameter konfirmasi (requireEmp, requireMgr bool). Menambahkan method usecase pada Service: SubmitReturnReport (memanggil domain SubmitReturnReport dan store SaveReturnReport dengan trace LV-036), RecordReturnAttendance (memanggil domain RecordReturnAttendance dan store SaveReturnAttendance dengan trace LV-037), ConfirmReturnByEmployee (memanggil domain dan store SaveEmployeeReturnConfirmation dengan trace LV-038), dan ConfirmReturnByManager (memanggil domain dan store SaveManagerReturnConfirmation dengan trace LV-039). Menentukan apakah alur selesai sehingga status di-update menjadi COMPLETED.

**Alasan:** Usecase service mengoordinasikan interaksi antara domain logic dan database persistence untuk seluruh langkah kepulangan cuti baru.

```go
func (s Service) SubmitReturnReport(ctx context.Context, actorID, requestID, report string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	newStatus, err := req.ValidateReturnReport(actor, report, s.Now())
	if err != nil { return err }
	return s.Store.SaveReturnReport(ctx, req.ID, report, s.Now(), newStatus, domain.TraceReturnReport)
}

func (s Service) RecordReturnAttendance(ctx context.Context, actorID, requestID, attDate string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	date, err := time.Parse(time.DateOnly, attDate)
	if err != nil { return ErrBadDate }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	newStatus, err := req.ValidateReturnAttendance(actor, date, s.Now())
	if err != nil { return err }
	return s.Store.SaveReturnAttendance(ctx, req.ID, date, s.Now(), newStatus, domain.TraceReturnAttendance)
}
```

**Kriteria penerimaan:**

- SubmitReturnReport memanggil Store.SaveReturnReport dengan trace LV-036.
- RecordReturnAttendance memvalidasi tanggal format YYYY-MM-DD dan memanggil Store.SaveReturnAttendance dengan trace LV-037.
- ConfirmReturnByEmployee dan ConfirmReturnByManager memvalidasi aktor dan mencatat event masing-masing.

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan route endpoint HTTP dan implementasikan handler untuk alur kepulangan cuti

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan route handler baru pada method Register: (1) POST /api/v1/leave-requests/{id}/return-report untuk penyerahan laporan oleh karyawan, (2) POST /api/v1/leave-requests/{id}/return-attendance untuk pencatatan kehadiran oleh HRD, (3) POST /api/v1/leave-requests/{id}/confirm-return untuk konfirmasi kepulangan oleh karyawan, dan (4) POST /api/v1/leave-requests/{id}/confirm-return-manager untuk konfirmasi oleh atasan. Memperbarui handler approve untuk menerima payload JSON berisi requireEmployeeConfirm dan requireManagerConfirm.

**Alasan:** Menyediakan API HTTP sesuai keputusan analis C3, C4, C5, C6, dan C7 untuk melayani interaksi dari antarmuka web.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.submitReturnReport)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-attendance", h.recordReturnAttendance)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return", h.confirmReturnEmployee)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return-manager", h.confirmReturnManager)

func (h Handler) submitReturnReport(w http.ResponseWriter, r *http.Request) {
	var in struct { Report string `json:"report"` }
	if !decode(w, r, &in) { return }
	err := h.Service.SubmitReturnReport(r.Context(), actor(r), r.PathValue("id"), in.Report)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/approve menerima flag pilihan konfirmasi.
- Endpoint POST /api/v1/leave-requests/{id}/return-report memproses pelaporan dan mengembalikan 200 OK jika valid.
- Endpoint POST /api/v1/leave-requests/{id}/return-attendance memproses input tanggal kehadiran dari HRD.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S7. Perbarui type definisi dan client method frontend untuk alur kepulangan cuti

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4, S5

Menambahkan tipe Role 'hrd' pada union type Role. Memperbarui interface LeaveRequest dengan field-field baru (requireEmployeeConfirm, requireManagerConfirm, returnReport, returnReportedAt, returnAttendanceDate, returnAttendanceRecordedAt, employeeConfirmedAt, managerConfirmedAt). Memperbarui fungsi approveLeaveRequest untuk menerima opsi konfirmasi (requireEmployeeConfirm, requireManagerConfirm). Menambahkan fungsi pemanggilan client API baru: submitReturnReport, recordReturnAttendance, confirmEmployeeReturn, dan confirmManagerReturn.

**Alasan:** Frontend client library harus mendukung penambahan peran HRD, pengiriman pilihan konfirmasi atasan, serta pemanggilan API untuk empat user task baru pasca-cuti.

```ts
export type Role = 'employee' | 'manager' | 'hrd';

export function approveLeaveRequest(actorId: string, id: string, opts?: { requireEmployeeConfirm?: boolean; requireManagerConfirm?: boolean }): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, { method: 'POST', body: JSON.stringify(opts || {}) });
}

export function submitReturnReport(actorId: string, id: string, report: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/return-report`, actorId, { method: 'POST', body: JSON.stringify({ report }) });
}

export function recordReturnAttendance(actorId: string, id: string, returnAttendanceDate: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/return-attendance`, actorId, { method: 'POST', body: JSON.stringify({ returnAttendanceDate }) });
}

export function confirmEmployeeReturn(actorId: string, id: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/confirm-return`, actorId, { method: 'POST' });
}

export function confirmManagerReturn(actorId: string, id: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/confirm-return-manager`, actorId, { method: 'POST' });
}
```

**Kriteria penerimaan:**

- Tipe Role mencakup 'hrd'.
- Fungsi approveLeaveRequest mengirimkan payload requireEmployeeConfirm dan requireManagerConfirm.
- Fungsi submitReturnReport, recordReturnAttendance, confirmEmployeeReturn, dan confirmManagerReturn tersedia dan mengarah ke endpoint yang benar.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Tambahkan opsi pemilihan konfirmasi kepulangan dan aksi konfirmasi kehadiran karyawan oleh atasan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 100%

Bergantung pada: S6, S7

Modifikasi ReviewItem di frontend/features/leave/leave-review-panel.tsx: jika cuti memiliki days <= 5, sediakan checkbox pilihan 'Konfirmasi Karyawan' (requireEmployeeConfirm) dan 'Konfirmasi Atasan' (requireManagerConfirm) dengan default keduanya dicentang dan validasi minimal satu harus dipilih. Teruskan opsi ini ke approveLeaveRequest. Selain itu, pada LeaveReviewPanel, tambahkan bagian 'Menunggu konfirmasi kehadiran karyawan' yang memuat permintaan berstatus 'APPROVED' dengan requireManagerConfirm === true dan managerConfirmedAt === null beserta tombol untuk memanggil confirmManagerReturn(actorId, request.id). Tampilkan pula status konfirmasi pada panel tersebut.

**Alasan:** Sesuai keputusan C3 (pilihan konfirmasi untuk <= 5 hari) dan C7 (aktivitas konfirmasi kehadiran karyawan oleh Atasan).

```tsx
export function LeaveReviewPanel({ actorId, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => r.status === "SUBMITTED" && r.employeeId !== actorId);
  const waitingConfirm = requests.filter((r) => r.status === "APPROVED" && r.requireManagerConfirm && !r.managerConfirmedAt);

  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Tinjauan & Konfirmasi Atasan</h2>
      {waiting.length > 0 && (
        <ul className="leave-review">
          {waiting.map((req) => <ReviewItem key={req.id} actorId={actorId} request={req} onDecided={onDecided} />)}
        </ul>
      )}
      {waitingConfirm.length > 0 && (
        <div style={{ marginTop: '16px' }}>
          <h3>Menunggu Konfirmasi Kehadiran Karyawan</h3>
          {waitingConfirm.map((req) => (
            <div key={req.id} className="leave-confirm-item">
              <span>{req.employeeName} ({formatRange(req.startDate, req.endDate)})</span>
              <button type="button" onClick={() => confirmManagerReturn(actorId, req.id).then(onDecided)}>Konfirmasi Kehadiran</button>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Checkbox konfirmasi karyawan dan atasan tampil pada cuti <= 5 hari dan minimal salah satu harus dicentang sebelum persetujuan
- Daftar permintaan yang menunggu konfirmasi kehadiran manajer muncul dan tombol konfirmasi memanggil confirmManagerReturn
- Status peninjauan dan konfirmasi kehadiran ter-update setelah tombol ditekan

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/lib/api.ts:68-70` (baseline)

#### S9. Integrasikan lane peran HRD, form laporan, panel konfirmasi, dan kehadiran pada workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui LeaveWorkspace di frontend/features/leave/leave-workspace.tsx untuk mengenali peran HRD (isHrd = actor?.role === 'hrd') pada navigasi aktor cuti. Tampilkan komponen antarmuka yang relevan secara kondisional: (1) Form pengajuan cuti hanya jika bukan HRD; (2) Panel kehadiran kembali LeaveReturnAttendancePanel jika HRD; (3) Panel LeaveReviewPanel jika Atasan (manager); (4) Panel konfirmasi kepulangan EmployeeReturnPanel dan form laporan kembali kerja LeaveReturnReportForm jika Karyawan dengan pengajuan yang memenuhi syarat (> 5 hari, APPROVED, belum ada returnReport). Berikan judul tabel yang relevan bagi manager atau HRD ('Semua Permintaan') dibandingkan karyawan ('Permintaan Saya').

**Alasan:** Sesuai lane baru HRD (C8), integrasi form laporan kerja (C4), kehadiran HRD (C5), serta konfirmasi kepulangan (C3, C6).

```tsx
export function LeaveWorkspace() {
  // ... state & fetch hooks ...
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const isHrd = actor?.role === "hrd";
  const pendingReport = requests.find((r) => r.employeeId === actorId && r.days > 5 && r.status === "APPROVED" && !r.returnReport);

  return (
    <main className="leave-page">
      {/* header & actor picker */}
      <div className="leave-grid">
        <div>
          {!isHrd && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
          {actor?.role === "employee" && <EmployeeReturnPanel actorId={actorId} requests={requests} onConfirmed={reload} />}
          {actor?.role === "employee" && pendingReport && (
            <LeaveReturnReportForm actorId={actorId} request={pendingReport} onReported={reload} />
          )}
          {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
          {isHrd && <LeaveReturnAttendancePanel actorId={actorId} requests={requests} onRecorded={reload} />}
        </div>
        <div>
          <LeaveList title={manager || isHrd ? "Semua Permintaan" : "Permintaan Saya"} requests={requests} showEmployee={manager || isHrd} />
        </div>
      </div>
    </main>
  );
}
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD dapat dipilih pada dropdown 'Masuk sebagai'
- Pengguna HRD melihat LeaveReturnAttendancePanel dan tabel semua permintaan
- Pengguna Karyawan melihat EmployeeReturnPanel dan LeaveReturnReportForm saat ada cuti yang disetujui yang memerlukan tindakan kepulangan
- Pengguna Manager melihat LeaveReviewPanel dengan kemampuan review dan konfirmasi

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Tampilkan rincian status kepulangan kerja, laporan, kehadiran HRD, dan konfirmasi pada daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S6, S7

Modifikasi frontend/features/leave/leave-list.tsx pada kolom catatan atau status untuk menampilkan status kepulangan: untuk cuti > 5 hari, tampilkan status penyerahan laporan kembali kerja (sudah diserahkan / belum) dan tanggal kehadiran kembali HRD jika sudah dicatat; untuk cuti <= 5 hari, tampilkan status konfirmasi kehadiran bila disyaratkan.

**Alasan:** Memenuhi checklist ui.status_label untuk langkah LV-036 (C4), LV-037 (C5), C6, dan LV-039 (C7) agar aktor dapat melihat status kemajuan kepulangan.

```tsx
<td className="leave-muted">
  {r.reviewNote || "—"}
  {r.days > 5 && r.status === "APPROVED" && (
    <div className="leave-substatus">
      Laporan: {r.returnReport ? "Terkirim" : "Menunggu"} | Masuk HRD: {r.returnAttendanceDate || "Menunggu"}
    </div>
  )}
  {r.days <= 5 && r.status === "APPROVED" && (
    <div className="leave-substatus">
      {r.requireEmployeeConfirm && `Karyawan: ${r.employeeConfirmedAt ? "Sudah" : "Belum"}`}
      {r.requireEmployeeConfirm && r.requireManagerConfirm && " | "}
      {r.requireManagerConfirm && `Atasan: ${r.managerConfirmedAt ? "Sudah" : "Belum"}`}
    </div>
  )}
</td>
```

**Kriteria penerimaan:**

- Tabel menampilkan indikator laporan terkirim dan tanggal masuk HRD pada cuti berdurasi > 5 hari
- Tabel menampilkan indikator konfirmasi karyawan dan konfirmasi atasan pada cuti <= 5 hari
- Badge status menampilkan label Selesai untuk cuti dengan status COMPLETED

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Buat form penyerahan laporan kembali kerja untuk karyawan

**CREATE** `frontend/features/leave/leave-return-report-form.tsx` · `LeaveReturnReportForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen LeaveReturnReportForm yang menerima prop actorId, request (LeaveRequest), dan callback onReported. Form ini menampilkan ringkasan pengajuan cuti dan textarea laporan kembali kerja maksimal 500 karakter dengan validasi wajib diisi. Form memanggil submitReturnReport(actorId, request.id, report) saat disubmit.

**Alasan:** Sesuai aktivitas LV-036 (C4) di mana karyawan menyerahkan ringkasan laporan kembali kerja maksimal 500 karakter.

```tsx
import { useState, FormEvent } from "react";
import { LeaveRequest, submitReturnReport, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  onReported: () => void;
}

export function LeaveReturnReportForm({ actorId, request, onReported }: Props) {
  const [report, setReport] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!report.trim()) return setError("Laporan wajib diisi.");
    setSending(true);
    try {
      await submitReturnReport(actorId, request.id, report.trim());
      onReported();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyerahkan laporan.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Laporan Kembali Kerja</h2>
      <p className="leave-muted">Cuti {request.days} hari. Ringkasan laporan maksimal 500 karakter.</p>
      <textarea maxLength={500} rows={4} value={report} onChange={(e) => setReport(e.target.value)} required />
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={sending}>Kirim Laporan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Textarea dibatasi maksimal 500 karakter dan wajib diisi
- Form memanggil submitReturnReport dengan payload actorId, requestId, dan teks laporan
- Memanggil callback onReported setelah penyerahan berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Buat panel pencatatan kehadiran kembali untuk HRD

**CREATE** `frontend/features/leave/leave-return-attendance-panel.tsx` · `LeaveReturnAttendancePanel` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen LeaveReturnAttendancePanel untuk pengguna dengan role HRD yang memfilter pengajuan cuti berstatus 'APPROVED' dengan lama cuti > 5 hari yang belum memiliki returnAttendanceDate. Komponen menyediakan input tanggal (input type date) dan tombol simpan yang memanggil recordReturnAttendance(actorId, request.id, attendanceDate). Panel juga menampilkan status apakah kehadiran telah dicatat atau masih menunggu.

**Alasan:** Sesuai aktivitas LV-037 (C5) untuk mencatat kehadiran kembali karyawan oleh HRD.

```tsx
import { useState } from "react";
import { LeaveRequest, recordReturnAttendance } from "@/lib/api";
import { formatRange } from "./status";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onRecorded: () => void;
}

export function LeaveReturnAttendancePanel({ actorId, requests, onRecorded }: Props) {
  const pending = requests.filter((r) => r.status === "APPROVED" && r.days > 5 && !r.returnAttendanceDate);
  const [dates, setDates] = useState<Record<string, string>>({});

  return (
    <section className="leave-card">
      <h2>Pencatatan Kehadiran Kembali (HRD)</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada kehadiran kembali yang perlu dicatat.</p>
      ) : (
        pending.map((req) => (
          <div key={req.id} className="leave-confirm-item">
            <div>
              <p><strong>{req.employeeName}</strong> · {req.days} hari</p>
              <p className="leave-muted">{formatRange(req.startDate, req.endDate)}</p>
              <span className="leave-substatus">Status Kehadiran: Menunggu Tanggal Masuk</span>
            </div>
            <div style={{ display: 'flex', gap: '8px' }}>
              <input type="date" required aria-label="tanggal masuk" value={dates[req.id] || ""} onChange={(e) => setDates({ ...dates, [req.id]: e.target.value })} />
              <button type="button" disabled={!dates[req.id]} onClick={() => recordReturnAttendance(actorId, req.id, dates[req.id]).then(onRecorded)}>Simpan</button>
            </div>
          </div>
        ))
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar cuti > 5 hari dengan status APPROVED yang belum memiliki tanggal kehadiran
- Menampilkan status kehadiran 'Menunggu Tanggal Masuk' pada baris data
- Memanggil recordReturnAttendance dengan actorId, requestId, dan tanggal yang diinput

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Perbarui pemetaan status cuti untuk mencakup status COMPLETED

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui kamus STATUS_LABEL di frontend/features/leave/status.ts untuk memetakan status 'COMPLETED' ke teks tampilan bahasa Indonesia 'Selesai'. Ini memastikan status request yang telah menyelesaikan alur kembali bekerja ditampilkan dengan benar di tabel dan badge status.

**Alasan:** Sesuai perubahan C6 dan penambahan status 'COMPLETED' pada alur kembali bekerja yang selesai.

```typescript
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  COMPLETED: "Selesai",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL.COMPLETED menghasilkan string 'Selesai'
- Semua status dari tipe LeaveStatus terpetakan tanpa error TypeScript

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S14. Buat panel aksi konfirmasi kembali bekerja untuk karyawan

**CREATE** `frontend/features/leave/employee-return-panel.tsx` · `EmployeeReturnPanel` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen EmployeeReturnPanel untuk karyawan yang memiliki pengajuan cuti berstatus 'APPROVED' dengan requireEmployeeConfirm === true dan employeeConfirmedAt === null. Panel menampilkan pesan dan tombol aksi 'Saya Sudah Kembali Bekerja' yang memanggil confirmEmployeeReturn(actorId, request.id) kemudian memicu callback onConfirmed.

**Alasan:** Sesuai aktivitas LV-038 (C6) pada alur kepulangan cuti pendek atau konfirmasi mandiri karyawan.

```tsx
import { LeaveRequest, confirmEmployeeReturn } from "@/lib/api";
import { formatRange } from "./status";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onConfirmed: () => void;
}

export function EmployeeReturnPanel({ actorId, requests, onConfirmed }: Props) {
  const needsConfirm = requests.filter(
    (r) => r.employeeId === actorId && r.status === "APPROVED" && r.requireEmployeeConfirm && !r.employeeConfirmedAt
  );
  if (needsConfirm.length === 0) return null;

  return (
    <section className="leave-card">
      <h2>Konfirmasi Kembali Bekerja</h2>
      {needsConfirm.map((req) => (
        <div key={req.id} className="leave-confirm-item">
          <div>
            <p>{formatRange(req.startDate, req.endDate)} ({req.days} hari)</p>
            <span className="leave-substatus">Status: Menunggu konfirmasi Anda</span>
          </div>
          <button type="button" onClick={() => confirmEmployeeReturn(actorId, req.id).then(onConfirmed)}>
            Saya Sudah Kembali Bekerja
          </button>
        </div>
      ))}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Hanya merender permintaan milik karyawan aktif dengan status APPROVED, requireEmployeeConfirm true, dan belum dikonfirmasi
- Menampilkan label status bahwa pengajuan sedang menunggu konfirmasi karyawan
- Tombol aksi memanggil API confirmEmployeeReturn dan memicu onConfirmed

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Tambahkan style CSS untuk status COMPLETED, konfirmasi kehadiran, form laporan, dan kehadiran HRD

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9, S10, S11, S12

Tambahkan selektor styling di frontend/features/leave/leave.css untuk badge `.leave-status--completed`, substatus keterangan kembali bekerja `.leave-substatus`, grup checkbox konfirmasi `.leave-checkbox-group`, dan item aksi konfirmasi kehadiran atasan `.leave-confirm-item` menggunakan variabel CSS token yang ada (--color-approved, --color-line, dsb).

**Alasan:** Menyediakan style tampilan komponen baru untuk laporan kerja (C4), form pencatatan kehadiran HRD (C5), dan panel konfirmasi kehadiran oleh atasan (C7).

```css
.leave-status--completed {
  background: var(--color-approved-bg);
  color: var(--color-approved);
}

.leave-substatus {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  margin-top: 4px;
}

.leave-checkbox-group {
  display: flex;
  gap: var(--space);
  margin: 8px 0;
  font-size: 0.875rem;
}

.leave-confirm-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 0;
  border-bottom: 1px solid var(--color-line);
}
```

**Kriteria penerimaan:**

- Status badge completed memiliki gaya warna yang sesuai dengan token desain
- Elemen checkbox dan list konfirmasi tersusun rapi dengan spasi dan border yang tepat

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S16. Perbarui unit test domain untuk persetujuan cuti dan cabang konfirmasi kepulangan

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Perbarui panggilan fungsi `Decide` di TestApproveRecordsTheDecision dengan parameter requireEmployeeConfirm dan requireManagerConfirm. Tambahkan kasus uji baru TestApproveReturnConfirmationBranch untuk menguji gateway GW-LV-KONFIRMASI-SPLIT: ketika cuti <= 5 hari, verifikasi penolakan jika kedua opsi false, penerimaan jika salah satu atau keduanya true, serta memastikan cuti > 5 hari tidak terpengaruh oleh flag konfirmasi tersebut.

**Alasan:** Sesuai keputusan analis untuk C1, C2, dan C3, domain `Decide` sekarang menerima opsi konfirmasi dan memvalidasi aturan cuti <= 5 hari wajib memilih minimal satu konfirmasi.

```go
func TestApproveRecordsTheDecision(t *testing.T) {
	got, err := Decide(pending, budi, DecisionApprove, "", true, false, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != StatusApproved || !got.RequireEmployeeConfirm || got.RequireManagerConfirm {
		t.Fatalf("unexpected request: %+v", got)
	}
}

func TestApproveReturnConfirmationBranch(t *testing.T) {
	// <= 5 hari butuh minimal 1 konfirmasi
	_, err := Decide(pending, budi, DecisionApprove, "", false, false, now)
	if err == nil {
		t.Fatal("expected error when both confirmations are false for <= 5 days")
	}
	// > 5 hari
	longPending, _ := NewRequest(rina, day(1), day(7), "libur panjang", now)
	approvedLong, err := Decide(longPending, budi, DecisionApprove, "", false, false, now)
	if err != nil {
		t.Fatalf("unexpected error for > 5 days: %v", err)
	}
	if approvedLong.Status != StatusApproved {
		t.Fatalf("expected APPROVED, got %v", approvedLong.Status)
	}
}
```

**Kriteria penerimaan:**

- TestApproveRecordsTheDecision lulus pengujian dengan signature baru `Decide`.
- TestApproveReturnConfirmationBranch memverifikasi error jika konfirmasi kosong pada cuti <= 5 hari.
- TestApproveReturnConfirmationBranch memverifikasi pengajuan > 5 hari dapat disetujui tanpa konfirmasi atasan/karyawan.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S17. Perbarui dan tambahkan pengujian service untuk review, laporan kembali, kehadiran HRD, dan konfirmasi

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Perbarui pemanggilan `svc.Review` pada TestReviewRecordsTheBranchTask untuk menyertakan argumen konfirmasi. Tambahkan metode uji baru pada service_test.go: TestSubmitReturnReport (memverifikasi penyerahan laporan, pembatasan tanggal H+1, limit 500 karakter, dan trace LV-036), TestRecordReturnAttendance (memverifikasi pencatatan kehadiran oleh HRD dengan trace LV-037 dan penolakan untuk non-HRD), TestConfirmReturnByEmployee (trace LV-038 dan otorisasi pemilik), serta TestConfirmReturnByManager (trace LV-039).

**Alasan:** Mengimplementasikan pengujian application/service layer untuk C1, C2, C4, C5, C6, dan C7 sesuai skenario flow transisi dan penolakan.

```go
func TestSubmitReturnReport(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// buat cuti > 5 hari dan setujui
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-10", EndDate: "2026-11-18", Reason: "Liburan"})
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "", false, false)

	// gagal jika tanggal belum lewat (sebelum H+1)
	// dan sukses jika valid
	err := svc.SubmitReturnReport(context.Background(), "e-rina", created.ID, "Laporan kembali kerja normal")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}

func TestRecordReturnAttendance(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-10", EndDate: "2026-11-18", Reason: "Liburan"})
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "", false, false)

	errNonHrd := svc.RecordReturnAttendance(context.Background(), "e-rina", created.ID, "2026-11-19")
	if !errors.Is(errNonHrd, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", errNonHrd)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berjalan dengan sukses pada alur persetujuan baru.
- TestSubmitReturnReport memvalidasi batas teks 500 karakter dan izin karyawan pemilik.
- TestRecordReturnAttendance menolak pengguna non-HRD dan menerima pengguna HRD.
- TestConfirmReturnByEmployee dan TestConfirmReturnByManager memverifikasi trace LV-038 dan LV-039 tercatat.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S18. Perbarui pengujian handler HTTP untuk persetujuan dengan opsi konfirmasi dan endpoint konfirmasi karyawan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10, S13, S14

Perbarui payload JSON pada TestSubmitThenApprove di handler_test.go agar menyertakan `{"requireEmployeeConfirm": true, "requireManagerConfirm": false}` untuk mematuhi validasi cuti <= 5 hari. Tambahkan pengujian TestConfirmReturnByEmployeeEndpoint untuk memverifikasi pemanggilan endpoint `POST /api/v1/leave-requests/{id}/confirm-return` menghasilkan status 200 OK saat dipanggil oleh karyawan pemilik.

**Alasan:** Sesuai keputusan analis untuk C3 dan C6, endpoint approve memerlukan payload opsi konfirmasi dan endpoint konfirmasi kepulangan karyawan memerlukan cakupan uji HTTP handler.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"requireEmployeeConfirm":true}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}

func TestConfirmReturnByEmployeeEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"requireEmployeeConfirm":true}`)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/confirm-return", "e-rina", "")
	if code != http.StatusOK {
		t.Fatalf("confirm return want 200, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/approve sukses menerima konfigurasi konfirmasi.
- Endpoint POST /api/v1/leave-requests/{id}/confirm-return merespons dengan status 200 OK.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S19. Buat unit test komponen LeaveReturnReportForm

**CREATE** `frontend/features/leave/leave-return-report-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Buat file pengujian untuk LeaveReturnReportForm: memastikan form merender textarea dan tombol kirim, menolak/mencegah input lebih dari 500 karakter, memvalidasi input wajib diisi, serta memanggil api.submitReturnReport dengan argumen yang benar ketika form disubmit.

**Alasan:** Sesuai keputusan analis untuk C4 [test.ui] dan menguji batasan catatan diagram BPMN (maks 500 karakter).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnReportForm } from "./leave-return-report-form";

const req = { id: "r1", employeeId: "e-rina", days: 6, status: "APPROVED" } as api.LeaveRequest;
afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnReportForm", () => {
  it("renders and submits return report up to 500 characters", async () => {
    const submit = vi.spyOn(api, "submitReturnReport").mockResolvedValue({ ok: true });
    const onReported = vi.fn();
    render(<LeaveReturnReportForm actorId="e-rina" request={req} onReported={onReported} />);

    const user = userEvent.setup();
    const textarea = screen.getByRole("textbox");
    await user.type(textarea, "Laporan selesai tepat waktu");
    await user.click(screen.getByRole("button", { name: /kirim laporan/i }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", "Laporan selesai tepat waktu");
    expect(onReported).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Form merender textarea laporan kembali kerja.
- submitReturnReport terpanggil dengan actorId, requestId, dan teks laporan yang tepat saat disubmit.
- Callback onReported dijalankan setelah API sukses merespons.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S20. Buat unit test komponen LeaveReturnAttendancePanel

**CREATE** `frontend/features/leave/leave-return-attendance-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Buat file pengujian untuk LeaveReturnAttendancePanel: memeriksa apakah panel hanya menampilkan permintaan berstatus 'APPROVED' dengan cuti > 5 hari yang belum memiliki returnAttendanceDate, serta memverifikasi pemanggilan api.recordReturnAttendance saat HRD menginput tanggal dan menekan tombol simpan.

**Alasan:** Sesuai keputusan analis untuk C5 [test.ui] dalam menguji interaksi antarmuka panel pencatatan kehadiran HRD.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnAttendancePanel } from "./leave-return-attendance-panel";

const reqs = [
  { id: "r1", employeeId: "e-rina", days: 6, status: "APPROVED", returnAttendanceDate: null },
  { id: "r2", employeeId: "e-dimas", days: 3, status: "APPROVED", returnAttendanceDate: null },
] as api.LeaveRequest[];
afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnAttendancePanel", () => {
  it("displays only > 5 days approved requests and records attendance date", async () => {
    const record = vi.spyOn(api, "recordReturnAttendance").mockResolvedValue({ ok: true });
    const onRecorded = vi.fn();
    render(<LeaveReturnAttendancePanel actorId="e-siti" requests={reqs} onRecorded={onRecorded} />);

    expect(screen.queryByText(/r2/i)).not.toBeInTheDocument();
    const user = userEvent.setup();
    const input = screen.getByLabelText(/tanggal masuk/i);
    await user.type(input, "2026-11-20");
    await user.click(screen.getByRole("button", { name: /simpan/i }));

    expect(record).toHaveBeenCalledWith("e-siti", "r1", "2026-11-20");
    expect(onRecorded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Panel menyaring dan hanya menampilkan permohonan cuti > 5 hari yang disetujui tanpa tanggal kehadiran.
- recordReturnAttendance terpanggil dengan parameter actorId, ID permohonan, dan tanggal yang dimasukkan.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S21. Buat unit test komponen EmployeeReturnPanel

**CREATE** `frontend/features/leave/employee-return-panel.test.tsx` · `EmployeeReturnPanelTest` · disimpulkan · 95%

Bergantung pada: S9, S10, S13, S14

Buat file pengujian untuk EmployeeReturnPanel: memverifikasi bahwa panel hanya muncul bagi karyawan yang bersangkutan dengan status APPROVED, requireEmployeeConfirm === true, dan employeeConfirmedAt === null, serta memverifikasi fungsi api.confirmEmployeeReturn dipanggil ketika tombol konfirmasi ditekan.

**Alasan:** Sesuai keputusan analis untuk C6 [test.ui] dalam memastikan fungsionalitas panel konfirmasi kembali bekerja oleh karyawan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmployeeReturnPanel } from "./employee-return-panel";

const req = {
  id: "r1",
  employeeId: "e-rina",
  status: "APPROVED",
  requireEmployeeConfirm: true,
  employeeConfirmedAt: null,
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
} as api.LeaveRequest;
afterEach(() => vi.restoreAllMocks());

describe("EmployeeReturnPanel", () => {
  it("triggers confirmEmployeeReturn upon button click", async () => {
    const confirm = vi.spyOn(api, "confirmEmployeeReturn").mockResolvedValue({ ok: true });
    const onConfirmed = vi.fn();
    render(<EmployeeReturnPanel actorId="e-rina" requests={[req]} onConfirmed={onConfirmed} />);

    const btn = screen.getByRole("button", { name: /saya sudah kembali bekerja/i });
    await userEvent.click(btn);

    expect(confirm).toHaveBeenCalledWith("e-rina", "r1");
    expect(onConfirmed).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Panel menampilkan tombol konfirmasi bagi permohonan yang membutuhkan konfirmasi karyawan.
- confirmEmployeeReturn dipanggil saat tombol diklik dan callback onConfirmed dipanggil.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S22. Perbarui unit test LeaveReviewPanel untuk konfirmasi kehadiran atasan dan pemisahan peran

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Perbarui leave-review-panel.test.tsx untuk: (1) Menguji pemilihan checkbox konfirmasi kepulangan saat cuti disetujui (memastikan approveLeaveRequest menerima payload konfirmasi); (2) Menguji daftar 'Menunggu konfirmasi kehadiran karyawan' dan pemanggilan api.confirmManagerReturn saat tombol konfirmasi ditekan oleh atasan; (3) Menguji bahwa peran HRD dan karyawan tidak melihat antarmuka aksi peninjauan milik manager.

**Alasan:** Sesuai keputusan analis untuk C7 [test.ui] dan C8 [test.authz] guna memvalidasi panel konfirmasi manager serta diferensiasi otorisasi peran.

```tsx
it("approves with confirmation options selected for <= 5 days", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("e-budi", "r1", expect.objectContaining({
    requireEmployeeConfirm: expect.any(Boolean),
    requireManagerConfirm: expect.any(Boolean)
  }));
});

it("allows manager to confirm attendance for return confirmation", async () => {
  const confirmMgr = vi.spyOn(api, "confirmManagerReturn").mockResolvedValue({ ok: true });
  const waitingMgrConfirm = {
    ...base,
    id: "r2",
    status: "APPROVED" as const,
    requireManagerConfirm: true,
    managerConfirmedAt: null,
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[waitingMgrConfirm]} onDecided={vi.fn()} />);

  const btn = screen.getByRole("button", { name: /konfirmasi kehadiran/i });
  await userEvent.click(btn);
  expect(confirmMgr).toHaveBeenCalledWith("e-budi", "r2");
});
```

**Kriteria penerimaan:**

- Panggilan approveLeaveRequest menyertakan parameter konfigurasi konfirmasi kepulangan.
- Tombol konfirmasi kehadiran memanggil confirmManagerReturn dengan actorId dan ID permohonan yang sesuai.
- Pengujian memverifikasi peran non-manajer tidak dapat menjalankan aksi review manajer.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `ui.decision`: tidak berlaku (Percabangan 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem berdasarkan data pengajuan cuti (days/lama_cuti), bukan merupakan pilihan manual di antarmuka pengguna.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `api.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dihitung dari durasi hari pengajuan cuti dan tidak menerima input nilai keputusan baru melalui parameter API tersendiri.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S16, S17)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' (GW-LV-KEMBALI) merupakan exclusive gateway sistem yang dievaluasi otomatis berdasarkan data pengajuan (lama_cuti > 5), bukan pilihan input manual oleh pengguna di antarmuka.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `api.decision`: tidak berlaku (Kondisi percabangan dihitung secara otomatis oleh sistem dari jumlah hari cuti yang tersimpan, sehingga endpoint API persetujuan cuti tidak memerlukan nilai keputusan baru dari payload request.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `test.branches`: ditangani (S16, S17)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S16, S18)
- `ACTIVITY_ADDED:LV-036` `ui.screen`: ditangani (S9, S11)
- `ACTIVITY_ADDED:LV-036` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-036` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-036` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-036` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-036` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-036` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-036` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-036` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-036` `test.flow`: ditangani (S17)
- `ACTIVITY_ADDED:LV-036` `test.ui`: ditangani (S19)
- `ACTIVITY_ADDED:LV-037` `ui.screen`: ditangani (S9, S12)
- `ACTIVITY_ADDED:LV-037` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-037` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-037` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-037` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-037` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-037` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-037` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-037` `ui.status_label`: ditangani (S10, S12)
- `ACTIVITY_ADDED:LV-037` `test.flow`: ditangani (S17)
- `ACTIVITY_ADDED:LV-037` `test.ui`: ditangani (S20)
- `ACTIVITY_ADDED:LV-038` `ui.screen`: ditangani (S9, S14)
- `ACTIVITY_ADDED:LV-038` `style.screen`: belum ditangani
- `ACTIVITY_ADDED:LV-038` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-038` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-038` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-038` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-038` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-038` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-038` `ui.status_label`: ditangani (S10, S13)
- `ACTIVITY_ADDED:LV-038` `test.flow`: ditangani (S17, S18)
- `ACTIVITY_ADDED:LV-038` `test.ui`: ditangani (S21)
- `ACTIVITY_ADDED:LV-039` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-039` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-039` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-039` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-039` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-039` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-039` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-039` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-039` `ui.status_label`: ditangani (S8, S10)
- `ACTIVITY_ADDED:LV-039` `test.flow`: ditangani (S17)
- `ACTIVITY_ADDED:LV-039` `test.ui`: ditangani (S22)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S9)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S22)

## Asumsi

- Durasi cuti (lama_cuti) dihitung inklusif antara start_date dan end_date sesuai field days pada leave_requests.
- Nilai `lama_cuti` mengacu pada field `Days` yang sudah tersimpan pada entitas permintaan cuti.
- Perubahan status spesifik atau penyimpanan tugas untuk cabang Ya (laporan kembali dan kehadiran HRD) ditangani oleh perubahan terkait C4 dan C5.
- Pilihan konfirmasi kepulangan hanya relevan dan divalidasi ketika durasi cuti 5 hari atau kurang (sesuai catatan diagram).
- Pilihan konfirmasi dari atasan disimpan langsung pada entitas permintaan cuti (leave_requests) saat aksi persetujuan dilakukan.
- Format waktu yang digunakan untuk memeriksa hari setelah tanggal selesai cuti mengacu pada tanggal kalender lokal server saat request diterima.
- Pengguna dengan role 'hrd' telah ditambahkan pada master data karyawan atau diperbolehkan dalam sistem.
- Pencatatan kehadiran kembali dilakukan setelah cuti disetujui untuk cuti lebih dari 5 hari atau sesuai alur yang ditentukan.
- Konfirmasi kembali bekerja hanya dapat dilakukan oleh karyawan pemilik pengajuan cuti yang bersangkutan.
- Tugas ini hanya aktif jika pada saat persetujuan cuti (<= 5 hari), opsi konfirmasi karyawan dipilih.
- Atasan yang berhak melakukan konfirmasi kehadiran karyawan adalah manajer dari karyawan yang bersangkutan atau atasan yang menyetujui pengajuan tersebut.
- Peran HRD direpresentasikan dengan identifier 'hrd' pada kolom role di tabel employees sesuai konvensi peran yang sudah ada ('employee', 'manager').

## Risiko

- Apakah status pengajuan cuti saat menunggu konfirmasi/laporan tetap 'APPROVED' atau berpindah ke status transisi baru (misalnya 'AWAITING_RETURN') sebelum akhirnya menjadi 'COMPLETED'?
- Apakah konfirmasi oleh atasan atau karyawan pada cuti <= 5 hari dapat dilakukan sebelum tanggal selesai cuti tercapai, atau wajib sesudah tanggal selesai cuti seperti laporan kembali kerja?
- Apakah pengajuan cuti yang telah berstatus COMPLETED masih dapat dilihat oleh karyawan pada daftar 'Permintaan saya'?
- Apakah tanggal kehadiran kembali yang diinput oleh HRD harus dibatasi tidak boleh mendahului tanggal selesai cuti?
- Apakah tanggal kembali bekerja pada laporan karyawan harus divalidasi tidak boleh dikirim sebelum H+1 berdasarkan zona waktu klien atau UTC server?
- Perlu dipastikan leavetest.Store di backend memiliki mock implementasi untuk method-method baru (SaveReturnReport, SaveReturnAttendance, SaveEmployeeReturnConfirmation, SaveManagerReturnConfirmation) agar test suite service dan handler tidak panic.
- Pengguna HRD baru memerlukan inisialisasi akun dan hak akses yang tepat pada data produksi agar tidak memblokir penyelesaian alur cuti > 5 hari.

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`db.migration`)
- item: a db step cannot address this checklist item (`db.migration`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 15 calls · 178972 tokens · 158 s
