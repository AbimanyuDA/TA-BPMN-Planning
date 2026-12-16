# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:53 UTC

## Ringkasan

Rencana perubahan ini menambahkan alur pasca-persetujuan cuti (return workflow) yang membedakan cuti berdasarkan durasi (> 5 hari atau <= 5 hari). Alur ini melibatkan penyerahan laporan oleh karyawan dan pencatatan kehadiran oleh peran baru HRD untuk cuti panjang, serta konfirmasi kehadiran oleh karyawan dan/atau atasan untuk cuti pendek hingga mencapai status selesai.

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

- **Perlu dikonfirmasi**: Apakah ada batas waktu akhir maksimal (deadline) bagi karyawan untuk menyerahkan laporan kembali kerja setelah cuti selesai?
- **Perlu dikonfirmasi**: Apakah tanggal masuk kembali yang diisi oleh HRD memiliki batasan tertentu (misalnya tidak boleh sebelum tanggal selesai cuti)?
- **Perlu dikonfirmasi**: Apakah ada batasan waktu paling lambat bagi karyawan untuk mengonfirmasi kembali bekerja setelah periode cutinya selesai?
- **Perlu dikonfirmasi**: Bagaimana jika atasan memilih konfirmasi oleh keduanya: apakah status pengajuan cuti selesai menunggu keduanya selesai tanpa urutan tertentu?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S4 | - | S15, S16 |
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S4 | - | S15, S16 |
| Konfirmasi kembali bekerja · `ADD_DECISION` | S1, S2 | S3, S4, S5, S6 | S8 | S15 |
| Serahkan laporan kembali kerja · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11, S14 | S16, S17, S18 |
| Catat kehadiran kembali · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S11, S12, S14 | S16, S17, S19 |
| Konfirmasi kembali bekerja · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S11, S13, S14 | S16, S17, S20 |
| Konfirmasi kehadiran karyawan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S14 | S16, S17, S21 |
| HRD · `LANE_ADDED` | S1, S2 | S4 | S7, S11 | S22 |

## Langkah per lapisan

### Database

#### S1. Migrasi skema database untuk alur kepulangan cuti dan role HRD

**CREATE** `backend/migrations/000003_return_workflow.up.sql` · disimpulkan · 95%

Menambahkan enum/check role 'hrd' pada tabel employees, menambah status alur cuti baru ('RETURN_PENDING', 'COMPLETED') pada tabel leave_requests, dan menambahkan kolom-kolom baru: konfirmasi_karyawan (boolean), konfirmasi_atasan (boolean), return_report (text), return_reported_at (timestamptz), return_date (date), manager_confirmed_at (timestamptz), employee_confirmed_at (timestamptz). Serta menambahkan data demo untuk karyawan dengan peran HRD.

**Alasan:** Sesuai perubahan BPMN, cuti yang disetujui tidak langsung selesai tetapi harus melalui konfirmasi/laporan kembali kerja. Kolom dan constraint status baru diperlukan untuk mendukung lane HRD dan cabang cuti > 5 hari serta <= 5 hari.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'RETURN_PENDING', 'COMPLETED'));

ALTER TABLE leave_requests
    ADD COLUMN req_employee_confirm BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN req_manager_confirm BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN return_report TEXT CHECK (return_report IS NULL OR char_length(return_report) <= 500),
    ADD COLUMN return_reported_at TIMESTAMPTZ,
    ADD COLUMN return_date DATE,
    ADD COLUMN employee_confirmed_at TIMESTAMPTZ,
    ADD COLUMN manager_confirmed_at TIMESTAMPTZ;

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti', 'hrd') ON CONFLICT DO NOTHING;
```

**Kriteria penerimaan:**

- Migrasi 000003_return_workflow.up.sql dapat dieksekusi tanpa error
- Tabel employees menerima role 'hrd'
- Tabel leave_requests mendukung kolom-kolom baru untuk laporan dan konfirmasi kepulangan
- Constraint panjang laporan maksimal 500 karakter ditegakkan

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Rollback migrasi skema database alur kepulangan cuti dan role HRD

**CREATE** `backend/migrations/000003_return_workflow.down.sql` · disimpulkan · 95%

Menyediakan rollback script yang menghapus kolom tambahan pada leave_requests, mengembalikan check constraint role dan status ke versi awal, serta menghapus data seed HRD.

**Alasan:** Setiap file migrasi PostgreSQL up wajib memiliki migrasi rollback down yang sesuai.

```sql
DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS req_employee_confirm,
    DROP COLUMN IF EXISTS req_manager_confirm,
    DROP COLUMN IF EXISTS return_report,
    DROP COLUMN IF EXISTS return_reported_at,
    DROP COLUMN IF EXISTS return_date,
    DROP COLUMN IF EXISTS employee_confirmed_at,
    DROP COLUMN IF EXISTS manager_confirmed_at;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- File down migration berhasil dijalankan mengembalikan skema seperti semula

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui pemindaian kolom dan operasi penyimpanan kepulangan pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Memperbarui kueri SQL dan scan helper di store.go untuk membaca kolom baru (return_report, return_date, dsb.), serta mengimplementasikan fungsi penyimpanan baru: SaveReturnReport, SaveReturnDate, SaveEmployeeConfirmation, dan SaveManagerConfirmation yang mencatat event ke tabel leave_events dan memperbarui status permintaan cuti.

**Alasan:** Data laporan kembali kerja, tanggal kembali HRD, dan konfirmasi harus disimpan ke database bersama audit event di tabel leave_events.

```go
func (s Store) SaveReturnDate(ctx context.Context, id, hrdID string, returnDate time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET return_date = $2
WHERE id::text = $1 AND status = 'RETURN_PENDING'`, id, returnDate)
		if err != nil {
			return fmt.Errorf("save return date: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, hrdID, trace, "RETURN_PENDING", map[string]any{"return_date": returnDate})
	})
}
```

**Kriteria penerimaan:**

- Metode pembacaan (scan) permintaan cuti mengambil kolom kepulangan tanpa error
- Penyimpanan mutasi data kepulangan mencatat entri pada leave_events dalam satu transaksi
- Menolak penyimpanan (ErrConflict) jika kondisi status tidak sesuai

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:43-51` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui model domain LeaveRequest dan tambahkan validasi alur kepulangan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan RoleHRD ('hrd'), StatusReturnPending ('RETURN_PENDING'), StatusCompleted ('COMPLETED'), serta trace konstanta baru: TraceReturnReport ('LV-036'), TraceReturnHRD ('LV-037'), TraceConfirmEmployee ('LV-038'), TraceConfirmManager ('LV-039'). Menambahkan error-error domain: ErrEarlyReturnReport, ErrReportTooLong, ErrConfirmationRequired, dan ErrInvalidStatus. Memperbarui Decide untuk menerima konfirmasi_karyawan dan konfirmasi_atasan ketika cuti disetujui (minimal satu dipilih jika days <= 5), serta status transisi: jika cuti disetujui, status berpindah ke StatusReturnPending. Menambahkan method validasi domain SubmitReturnReport, RecordReturnDate, ConfirmReturnByEmployee, dan ConfirmReturnByManager.

**Alasan:** Sesuai keputusan analis C1-C7, alur persetujuan cuti kini bertransisi ke alur kepulangan cuti sebelum selesai. Cuti <= 5 hari mewajibkan atasan memilih minimal salah satu konfirmasi kepulangan, sedangkan cuti > 5 hari mewajibkan laporan kembali kerja dan pencatatan kehadiran oleh HRD.

```go
const (
	RoleHRD Role = "hrd"
	StatusReturnPending Status = "RETURN_PENDING"
	StatusCompleted     Status = "COMPLETED"
	TraceReturnReport = "LV-036"
	TraceReturnHRD    = "LV-037"
	TraceConfirmEmployee = "LV-038"
	TraceConfirmManager  = "LV-039"
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, reqEmp, reqMgr bool, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == reviewer.ID { return LeaveRequest{}, ErrSelfReview }
	if req.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	next := req
	switch decision {
	case DecisionApprove:
		if req.Days <= 5 && !reqEmp && !reqMgr { return LeaveRequest{}, ErrConfirmationRequired }
		next.Status = StatusReturnPending
		next.ReqEmployeeConfirm, next.ReqManagerConfirm = reqEmp, reqMgr
	case DecisionReject:
		if strings.TrimSpace(note) == "" { return LeaveRequest{}, ErrNoteRequired }
		next.Status = StatusRejected
	}
	next.ReviewerID, next.ReviewNote, next.DecidedAt = reviewer.ID, strings.TrimSpace(note), &now
	return next, nil
}
```

**Kriteria penerimaan:**

- Persetujuan cuti dengan durasi <= 5 hari tanpa memilih salah satu dari konfirmasi karyawan atau atasan menghasilkan ErrConfirmationRequired
- Persetujuan cuti berhasil mengubah status cuti menjadi RETURN_PENDING
- Penyerahan laporan kembali kerja sebelum hari setelah tanggal selesai cuti ditolak dengan ErrEarlyReturnReport
- Pencatatan tanggal masuk kembali hanya dapat dilakukan oleh pengguna berkedudukan RoleHRD
- Aktor bukan pemilik cuti dilarang menyerahkan laporan kembali atau konfirmasi kembali bekerja

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Perbarui interface Store dan tambahkan method usecase alur kepulangan cuti di Service

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan method baru pada Store interface: SaveReturnReport, SaveReturnDate, SaveEmployeeConfirmation, SaveManagerConfirmation. Memperbarui Review agar menerima reqEmployeeConfirm dan reqManagerConfirm. Menambahkan method usecase baru di Service: SubmitReturnReport (memvalidasi laporan dan memanggil SaveReturnReport dengan trace LV-036), RecordReturn (memvalidasi aktor HRD dan memanggil SaveReturnDate dengan trace LV-037), ConfirmReturnByEmployee (memvalidasi pemohon cuti dan memanggil SaveEmployeeConfirmation dengan trace LV-038), dan ConfirmReturnByManager (memvalidasi peran manager dan memanggil SaveManagerConfirmation dengan trace LV-039). Menyesuaikan List agar aktor dengan RoleHRD dapat melihat semua permohonan cuti seperti halnya atasan.

**Alasan:** Menerapkan alur bisnis use case untuk mencatat keputusan atasan (C3), laporan kerja kembali karyawan (C4), tanggal kehadiran kembali HRD (C5), serta konfirmasi penyelesaian dari karyawan dan manajer (C6, C7).

```go
type Store interface {
	// ... existing methods
	SaveReturnReport(ctx context.Context, id, empID, report string, trace string) error
	SaveReturnDate(ctx context.Context, id, hrdID string, returnDate time.Time, trace string) error
	SaveEmployeeConfirmation(ctx context.Context, id, empID string, trace string) error
	SaveManagerConfirmation(ctx context.Context, id, mgrID string, trace string) error
}

func (s Service) SubmitReturnReport(ctx context.Context, actorID, requestID, report string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if actor.ID != req.EmployeeID { return domain.ErrForbidden }
	if s.Now().Before(req.EndDate.AddDate(0, 0, 1)) { return domain.ErrEarlyReturnReport }
	if len([]rune(strings.TrimSpace(report))) == 0 || len([]rune(report)) > 500 { return domain.ErrReportTooLong }
	return s.Store.SaveReturnReport(ctx, requestID, actor.ID, report, domain.TraceReturnReport)
}
```

**Kriteria penerimaan:**

- Service.Review berhasil meneruskan pilihan konfirmasi dan menyimpan perubahan status pengajuan cuti
- Service.SubmitReturnReport menolak pengajuan jika aktor bukan pemohon atau sebelum hari setelah cuti selesai
- Service.RecordReturn menolak pengguna jika role bukan HRD
- Semua method event mencatat trace yang bersesuaian (LV-036, LV-037, LV-038, LV-039)

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan endpoint HTTP alur kepulangan cuti dan tambahkan pemetaan kegagalan baru

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan rute baru pada Handler.Register: POST /api/v1/leave-requests/{id}/return-report, POST /api/v1/leave-requests/{id}/return, POST /api/v1/leave-requests/{id}/confirm-employee, dan POST /api/v1/leave-requests/{id}/confirm-manager. Memperbarui handler approve untuk menerima JSON body opsi konfirmasi (confirmEmployee, confirmManager). Menambahkan fungsi handler submitReturnReport, recordReturn, confirmReturnEmployee, confirmReturnManager. Memetakan domain errors baru (ErrConfirmationRequired, ErrEarlyReturnReport, ErrReportTooLong, ErrForbidden) pada daftar failures dengan kode HTTP 400 dan 403.

**Alasan:** Menyediakan endpoint REST API bagi klien frontend untuk mengeksekusi langkah-langkah baru pada alur cuti serta menerjemahkan aturan bisnis domain menjadi HTTP respons standar.

```go
func (h Handler) Register(mux *http.ServeMux) {
	// ... existing routes
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.submitReturnReport)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return", h.recordReturn)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-employee", h.confirmReturnEmployee)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-manager", h.confirmManagerAttendance)
}

type approveInput struct {
	Note            string `json:"note"`
	ConfirmEmployee bool   `json:"confirmEmployee"`
	ConfirmManager  bool   `json:"confirmManager"`
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/approve menerima payload confirmEmployee dan confirmManager
- POST /api/v1/leave-requests/{id}/return-report mengembalikan HTTP 200 saat laporan valid dan HTTP 400 saat laporan melanggar aturan
- POST /api/v1/leave-requests/{id}/return mengembalikan HTTP 403 jika aktor bukan HRD
- Endpoint konfirmasi mengembalikan status HTTP 200 saat berhasil

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S7. Perbarui tipe data TypeScript dan tambahkan client API untuk kepulangan cuti

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Memperbarui tipe Role untuk menyertakan 'hrd'. Menambahkan status baru pada LeaveRequest ('RETURN_PENDING', 'COMPLETED') dan field-field kepulangan: reqEmployeeConfirm, reqManagerConfirm, returnReport, returnDate, returnReportedAt, employeeConfirmedAt, managerConfirmedAt. Menambahkan fungsi-fungsi API client: submitReturnReport(actorId, id, report), recordReturnDate(actorId, id, returnDate), confirmReturnByEmployee(actorId, id), dan confirmManagerAttendance(actorId, id), serta memperbarui approveLeaveRequest agar mendukung parameter opsi konfirmasi kepulangan.

**Alasan:** Menyelaraskan kontrak API di frontend dengan backend untuk mendukung aksi kepulangan cuti dan role HRD baru.

```tsx
export type Role = "employee" | "manager" | "hrd";
export type Status = "SUBMITTED" | "APPROVED" | "REJECTED" | "RETURN_PENDING" | "COMPLETED";

export function submitReturnReport(actorId: string, id: string, report: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/return-report`, actorId, { method: "POST", body: JSON.stringify({ report }) });
}

export function recordReturnDate(actorId: string, id: string, returnDate: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/return`, actorId, { method: "POST", body: JSON.stringify({ returnDate }) });
}

export function confirmReturnByEmployee(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/confirm-employee`, actorId, { method: "POST" });
}

export function confirmManagerAttendance(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/confirm-manager`, actorId, { method: "POST" });
}
```

**Kriteria penerimaan:**

- Tipe Role di frontend menerima 'hrd'
- Fungsi-fungsi client API mengirim request HTTP POST ke endpoint yang sesuai dengan menyertakan header X-Actor-Id
- Struktur tipe LeaveRequest di frontend mencakup semua kolom status dan field verifikasi kepulangan baru

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Sediakan opsi pemilihan pihak konfirmasi kepulangan dan aksi konfirmasi kehadiran karyawan oleh atasan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 100%

Bergantung pada: S6, S7

Pada ReviewItem, tambahkan opsi checkbox bagi atasan saat menyetujui cuti berdurasi <= 5 hari untuk memilih konfirmasi karyawan, atasan, atau keduanya (minimal satu wajib dipilih) sebelum memanggil approveLeaveRequest. Pada LeaveReviewPanel, tampilkan daftar cuti berstatus RETURN_PENDING dengan reqManagerConfirm bernilai true dan managerConfirmedAt masih null, lengkap dengan tombol 'Konfirmasi Kehadiran' yang memanggil confirmManagerAttendance.

**Alasan:** Sesuai keputusan C3 atasan harus memilih pihak konfirmasi untuk cuti <= 5 hari. Sesuai C7 (LV-039) atasan bertugas mengonfirmasi kehadiran karyawan saat cabang konfirmasi atasan aktif.

```tsx
const [confirmEmp, setConfirmEmp] = useState(true);
const [confirmMgr, setConfirmMgr] = useState(false);
// di dalam handler setujui:
if (request.days <= 5 && !confirmEmp && !confirmMgr) {
  setError("Pilih minimal satu pihak konfirmasi kepulangan.");
  return;
}
await approveLeaveRequest(actorId, request.id, { note, confirmEmployee: confirmEmp, confirmManager: confirmMgr });

// Pada LeaveReviewPanel konfirmasi kehadiran karyawan:
const toConfirm = requests.filter(r => r.status === "RETURN_PENDING" && r.reqManagerConfirm && !r.managerConfirmedAt);
return (
  <>
    {/* existing review section */}
    {toConfirm.length > 0 && (
      <section className="leave-card leave-confirm-section">
        <h3>Konfirmasi Kehadiran Karyawan</h3>
        <ul className="leave-review">
          {toConfirm.map(r => (
            <li key={r.id} className="leave-review__item leave-confirm-item">
              <span>{r.employeeName} · {formatRange(r.startDate, r.endDate)}</span>
              <button type="button" onClick={async () => { await confirmManagerAttendance(actorId, r.id); onDecided(r); }}>
                Konfirmasi Kehadiran
              </button>
            </li>
          ))}
        </ul>
      </section>
    )}
  </>
);
```

**Kriteria penerimaan:**

- Persetujuan cuti <= 5 hari menolak submit jika tidak ada pihak konfirmasi yang dicentang
- Daftar permohonan yang membutuhkan konfirmasi atasan ditampilkan dan tombol memanggil confirmManagerAttendance

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)

#### S9. Perbarui pemetaan label status untuk alur kepulangan cuti

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Menambahkan label untuk status baru RETURN_PENDING ('Menunggu Kepulangan') dan COMPLETED ('Selesai') pada kamus STATUS_LABEL agar antarmuka daftar cuti dan riwayat menampilkan teks status yang sesuai.

**Alasan:** Perubahan alur cuti menambahkan status RETURN_PENDING saat cuti disetujui hingga kepulangan selesai tercatat, serta COMPLETED setelah kepulangan dipenuhi.

```ts
import type { Status } from "@/lib/api";

export const STATUS_LABEL: Record<Status, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  RETURN_PENDING: "Menunggu Kepulangan",
  COMPLETED: "Selesai",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['RETURN_PENDING'] mengembalikan 'Menunggu Kepulangan'
- STATUS_LABEL['COMPLETED'] mengembalikan 'Selesai'

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S10. Buat modal penyerahan laporan kembali kerja bagi karyawan

**CREATE** `frontend/features/leave/leave-return-report-modal.tsx` · `LeaveReturnReportModal` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen LeaveReturnReportModal yang menampilkan form ringkasan laporan (maksimal 500 karakter). Validasi mencegah pengiriman bila tanggal saat ini belum mencapai H+1 setelah tanggal selesai cuti. Saat dikirimkan, form memanggil submitReturnReport(actorId, request.id, report).

**Alasan:** Sesuai aktivitas baru LV-036 pada C4, karyawan wajib menyerahkan laporan kembali kerja maksimal 500 karakter yang hanya dapat dikirim mulai hari setelah cuti selesai.

```tsx
"use client";
import { useState, type FormEvent } from "react";
import { submitReturnReport, type LeaveRequest } from "@/lib/api";

export function LeaveReturnReportModal({ actorId, request, onClose, onSuccess }: {
  actorId: string; request: LeaveRequest; onClose: () => void; onSuccess: (updated: LeaveRequest) => void;
}) {
  const [report, setReport] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const isEarly = new Date() < new Date(new Date(request.endDate).getTime() + 86400000);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (isEarly) { setError("Laporan baru bisa dikirim mulai hari setelah tanggal selesai cuti."); return; }
    if (!report.trim()) { setError("Laporan wajib diisi."); return; }
    setLoading(true);
    try {
      const updated = await submitReturnReport(actorId, request.id, report);
      onSuccess(updated);
      onClose();
    } catch (err: any) { setError(err?.message || "Gagal menyerahkan laporan."); }
    finally { setLoading(false); }
  }
  return (
    <div className="leave-modal-backdrop"><div className="leave-card leave-modal">
      <h3>Serahkan Laporan Kembali Kerja</h3>
      {error && <p className="leave-error">{error}</p>}
      <form onSubmit={handleSubmit}>
        <textarea maxLength={500} rows={4} value={report} onChange={(e) => setReport(e.target.value)} disabled={isEarly} required />
        <div className="leave-char-count">{report.length}/500 karakter</div>
        <button type="submit" disabled={loading || isEarly}>Kirim Laporan</button>
        <button type="button" onClick={onClose}>Batal</button>
      </form>
    </div></div>
  );
}
```

**Kriteria penerimaan:**

- Textarea dibatasi maksimum 500 karakter dan menampilkan indikator panjang karakter
- Tombol submit atau input nonaktif serta menampilkan pesan error jika tanggal sekarang belum mencapai H+1 dari tanggal selesai cuti
- Memanggil submitReturnReport saat disubmit dengan data yang valid

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Dukung peran HRD dan integrasikan panel-panel alur kepulangan cuti pada ruang kerja

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui LeaveWorkspace untuk mengenali peran HRD ('hrd'). Jika aktor berstatus HRD, tampilkan LeaveReturnPanel dan daftar seluruh permohonan cuti. Jika aktor berstatus karyawan biasa, tampilkan LeaveReturnConfirmPanel, form permohonan cuti, serta pemicu tombol modal LeaveReturnReportModal pada daftar cuti berdurasi > 5 hari yang belum menyerahkan laporan.

**Alasan:** Sesuai C8 (LANE_ADDED HRD) dan integrasi antarmuka untuk tugas kepulangan C4, C5, dan C6.

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
const hrd = actor?.role === "hrd";
const [selectedReportReq, setSelectedReportReq] = useState<LeaveRequest | null>(null);

// Pada tata letak render:
{hrd && <LeaveReturnPanel actorId={actorId} requests={requests} onUpdated={reload} />}
{!manager && !hrd && (
  <>
    <LeaveReturnConfirmPanel actorId={actorId} requests={requests} onUpdated={reload} />
    <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
  </>
)}
{selectedReportReq && (
  <LeaveReturnReportModal actorId={actorId} request={selectedReportReq} onClose={() => setSelectedReportReq(null)} onSuccess={reload} />
)}
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD melihat panel LeaveReturnPanel
- Aktor karyawan dapat melihat panel konfirmasi kepulangan dan dapat memicu modal penyerahan laporan kembali kerja

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Buat komponen panel pencatatan kehadiran kembali untuk peran HRD

**CREATE** `frontend/features/leave/leave-return-panel.tsx` · `LeaveReturnPanel` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat LeaveReturnPanel untuk menampilkan permohonan cuti > 5 hari berstatus RETURN_PENDING yang belum memiliki returnDate. Sediakan input tanggal kehadiran kembali dan tombol untuk mengeksekusi recordReturnDate(actorId, request.id, returnDate).

**Alasan:** Sesuai aktivitas baru LV-037 pada C5, HRD mencatat tanggal masuk kembali karyawan yang disetujui cuti lebih dari 5 hari.

```tsx
"use client";
import { useState } from "react";
import { recordReturnDate, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

export function LeaveReturnPanel({ actorId, requests, onUpdated }: {
  actorId: string; requests: LeaveRequest[]; onUpdated: () => void;
}) {
  const [dates, setDates] = useState<Record<string, string>>({});
  const pending = requests.filter(r => r.status === "RETURN_PENDING" && r.days > 5 && !r.returnDate);

  return (
    <section className="leave-card leave-return-panel">
      <h2>Pencatatan Kehadiran Kembali (HRD)</h2>
      {pending.length === 0 ? <p className="leave-muted">Tidak ada kepulangan yang perlu dicatat.</p> : (
        <ul className="leave-review">
          {pending.map(r => (
            <li key={r.id} className="leave-review__item leave-return-item">
              <div><strong>{r.employeeName}</strong> · {formatRange(r.startDate, r.endDate)} ({r.days} hari)</div>
              <div className="leave-form__dates">
                <input type="date" required value={dates[r.id] || ""} onChange={e => setDates({ ...dates, [r.id]: e.target.value })} />
                <button type="button" disabled={!dates[r.id]} onClick={async () => {
                  await recordReturnDate(actorId, r.id, dates[r.id]);
                  onUpdated();
                }}>Catat Kehadiran</button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar cuti durasi > 5 hari yang menunggu pencatatan tanggal kembali
- Memanggil recordReturnDate ketika tanggal diinput dan tombol submit diklik

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Buat komponen panel konfirmasi kembali bekerja bagi karyawan

**CREATE** `frontend/features/leave/leave-return-confirm-panel.tsx` · `LeaveReturnConfirmPanel` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat LeaveReturnConfirmPanel yang merender permohonan cuti milik karyawan aktif yang berstatus RETURN_PENDING dengan reqEmployeeConfirm bernilai true dan employeeConfirmedAt bernilai null. Terdapat tombol 'Saya Sudah Kembali Bekerja' yang memanggil confirmReturnByEmployee.

**Alasan:** Sesuai aktivitas baru LV-038 pada C6, karyawan melakukan konfirmasi kepulangan bekerja jika opsi konfirmasi karyawan dipilih atasan saat cuti disetujui.

```tsx
"use client";
import { confirmReturnByEmployee, type LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

export function LeaveReturnConfirmPanel({ actorId, requests, onUpdated }: {
  actorId: string; requests: LeaveRequest[]; onUpdated: () => void;
}) {
  const pending = requests.filter(r => r.employeeId === actorId && r.status === "RETURN_PENDING" && r.reqEmployeeConfirm && !r.employeeConfirmedAt);
  if (pending.length === 0) return null;

  return (
    <section className="leave-card leave-confirm-panel">
      <h2>Konfirmasi Kembali Bekerja</h2>
      <ul className="leave-review">
        {pending.map(r => (
          <li key={r.id} className="leave-review__item leave-confirm-item">
            <div><p>Cuti: {formatRange(r.startDate, r.endDate)} ({r.days} hari)</p></div>
            <button type="button" onClick={async () => { await confirmReturnByEmployee(actorId, r.id); onUpdated(); }}>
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

- Hanya merender permohonan cuti milik actorId yang memerlukan konfirmasi karyawan dan belum dikonfirmasi
- Menjalankan confirmReturnByEmployee saat tombol konfirmasi diklik

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Tambahkan aturan CSS untuk modal laporan kembali kerja, badge status baru, dan panel konfirmasi kepulangan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9, S10, S11, S12, S13

Menambahkan style untuk backdrop modal (.leave-modal-backdrop) dan kontainer modal (.leave-modal), indikator batas karakter (.leave-char-count), badge status baru (.leave-status--return_pending, .leave-status--completed), tata letak panel HRD (.leave-return-panel, .leave-return-item), serta panel dan item konfirmasi kepulangan (.leave-confirm-panel, .leave-confirm-section, .leave-confirm-item) untuk LV-038 dan LV-039.

**Alasan:** Memenuhi checklist style.screen untuk aktivitas laporan kembali kerja (C4/LV-036), pencatatan kehadiran HRD (C5/LV-037), konfirmasi kepulangan karyawan (C6/LV-038), dan konfirmasi kehadiran atasan (C7/LV-039) menggunakan CSS token yang sudah ada.

```css
.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 50;
}
.leave-modal {
  width: 100%;
  max-width: 480px;
  background: var(--color-surface);
  border-radius: var(--radius);
  padding: 24px;
}
.leave-char-count {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
  margin-top: 4px;
}
.leave-status--return_pending {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
.leave-status--completed {
  background: var(--color-approved-bg);
  color: var(--color-approved);
}
.leave-return-panel, .leave-confirm-panel, .leave-confirm-section {
  margin-bottom: var(--space);
}
.leave-return-item, .leave-confirm-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: var(--space);
}
```

**Kriteria penerimaan:**

- Modal laporan kembali kerja terpusat dan memiliki backdrop transparan
- Badge status RETURN_PENDING dan COMPLETED memiliki background dan teks yang sesuai token
- Panel dan baris item konfirmasi kepulangan karyawan serta atasan memiliki margin dan alignment yang rapi

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S15. Perbarui unit test domain untuk persetujuan cuti dan cabang durasi/konfirmasi

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Sesuaikan pemanggilan domain.Decide pada skenario persetujuan cuti dengan menambahkan parameter reqEmployeeConfirm dan reqManagerConfirm. Uji bahwa persetujuan menghasilkan status RETURN_PENDING. Uji kondisi <= 5 hari (cabang Tidak) harus memilih minimal satu konfirmasi kepulangan dan menghasilkan ErrConfirmationRequired jika keduanya false. Uji pula untuk cuti > 5 hari (cabang Ya).

**Alasan:** Mengikuti perubahan signature Decide pada domain untuk mendukung percabangan durasi cuti dan pemilihan pihak yang mengonfirmasi kepulangan (C1, C2, C3).

```go
func TestApproveRecordsTheDecision(t *testing.T) {
	got, err := Decide(pending, budi, DecisionApprove, "", true, false, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != StatusReturnPending || got.ReviewerID != budi.ID || !got.ReqEmployeeConfirm || got.ReqManagerConfirm {
		t.Fatalf("unexpected request: %+v", got)
	}
	// <= 5 hari tanpa konfirmasi harus gagal
	_, err = Decide(pending, budi, DecisionApprove, "", false, false, now)
	if !errors.Is(err, ErrConfirmationRequired) {
		t.Fatalf("want ErrConfirmationRequired, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestApproveRecordsTheDecision memverifikasi transisi status ke StatusReturnPending saat disetujui
- TestApproveRecordsTheDecision memverifikasi pengembalian ErrConfirmationRequired jika cuti <= 5 hari disetujui tanpa konfirmasi karyawan maupun atasan
- Test lulus saat dijalankan dengan go test ./backend/internal/leave/domain/...

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S16. Perbarui unit test service untuk alur persetujuan dan kepulangan cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Perbarui TestReviewRecordsTheBranchTask untuk mencakup parameter boolean konfirmasi pada pemanggilan svc.Review. Tambahkan pengujian TestSubmitReturnReport (memastikan batas <= 500 karakter, validasi tanggal sebelum H+1 mengembalikan ErrEarlyReturnReport, dan otorisasi hanya karyawan pemohon), TestRecordReturn (memastikan hanya HRD yang diizinkan), TestConfirmReturnByEmployee, dan TestConfirmManagerAttendance.

**Alasan:** Memverifikasi business flow dari layer usecase/service untuk seluruh task kepulangan baru (C4, C5, C6, C7) dan cabang persetujuan (C1, C2).

```go
func TestSubmitReturnReport(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "", true, false)
	// Pengujian otorisasi bukan pemilik
	err := svc.SubmitReturnReport(context.Background(), "e-dimas", created.ID, "Laporan selesai")
	if !errors.Is(err, domain.ErrForbidden) { t.Fatalf("want ErrForbidden, got %v", err) }
	// Pengujian laporan valid
	err = svc.SubmitReturnReport(context.Background(), "e-rina", created.ID, "Laporan kembali bekerja valid")
	if err != nil { t.Fatalf("submit return report: %v", err) }
}
```

**Kriteria penerimaan:**

- Pengujian Service.Review lulus dengan parameter konfirmasi kepulangan
- Pengujian SubmitReturnReport menolak pengiriman oleh aktor selain pemohon cuti dan memvalidasi batas laporan
- Pengujian RecordReturn menolak eksekusi oleh pengguna yang bukan berstatus HRD
- Pengujian konfirmasi atasan dan karyawan mencatat trace masing-masing secara benar

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S17. Tambahkan pengujian HTTP handler untuk endpoint alur kepulangan cuti

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 90%

Bergantung pada: S14

Tambahkan pengujian integrasi endpoint HTTP: POST /api/v1/leave-requests/{id}/return-report, POST /api/v1/leave-requests/{id}/return, POST /api/v1/leave-requests/{id}/confirm-employee, dan POST /api/v1/leave-requests/{id}/confirm-manager. Pastikan status code HTTP yang dihasilkan sesuai (200/201 untuk sukses, 400 untuk validasi tanggal/panjang teks, dan 403 untuk larangan hak akses aktor).

**Alasan:** Memastikan adapter HTTP mengekspos endpoint rute baru dengan deserialisasi body yang tepat dan pemetaan HTTP status yang benar.

```go
func TestReturnWorkflowHandlers(t *testing.T) {
	h := server(leavetest.NewStore())
	_, b := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := b["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"confirmEmployee":true}`)

	// Test Employee Return Report
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/return-report", "e-rina", `{"report":"Laporan selesai."}`)
	if code != http.StatusOK && code != http.StatusCreated { t.Fatalf("return-report failed: %d", code) }

	// Test HRD Record Return
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/return", "e-siti", `{"returnDate":"2026-11-20"}`)
	if code != http.StatusOK { t.Fatalf("hrd return failed: %d", code) }
}
```

**Kriteria penerimaan:**

- Endpoint POST return-report berhasil dipanggil oleh karyawan pemilik
- Endpoint POST return mengembalikan HTTP 403 jika dipanggil oleh selain HRD
- Endpoint POST confirm-employee dan confirm-manager berhasil dijalankan
- Semua pengujian handler lulus di handler_test.go

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S18. Buat unit test komponen LeaveReturnReportModal

**CREATE** `frontend/features/leave/leave-return-report-modal.test.tsx` · disimpulkan · 95%

Bergantung pada: S14

Menguji rendering komponen LeaveReturnReportModal, memvalidasi pembatasan panjang karakter laporan (<= 500 karakter), validasi disable/error jika tanggal belum melewati tanggal selesai cuti, dan pemanggilan submitReturnReport dari API client ketika form disubmit.

**Alasan:** Memastikan komponen modal laporan kepulangan bekerja sesuai spesifikasi batas karakter dan tanggal (C4).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnReportModal } from "./leave-return-report-modal";

const sample = { id: "r1", employeeId: "e-rina", endDate: "2026-11-19T00:00:00Z" } as api.LeaveRequest;
afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnReportModal", () => {
  it("submits the report text when valid", async () => {
    const spy = vi.spyOn(api, "submitReturnReport").mockResolvedValue(sample);
    const onSuccess = vi.fn();
    render(<LeaveReturnReportModal actorId="e-rina" request={sample} onClose={vi.fn()} onSuccess={onSuccess} />);
    await userEvent.type(screen.getByRole("textbox"), "Laporan tugas selesai.");
    await userEvent.click(screen.getByRole("button", { name: "Kirim Laporan" }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "Laporan tugas selesai.");
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender textbox dengan batasan karakter 500
- Memanggil api.submitReturnReport saat form valid disubmit
- Menampilkan pesan error jika dikirim saat belum hari H+1
- Test lulus pada suite vitest

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S19. Buat unit test komponen LeaveReturnPanel untuk peran HRD

**CREATE** `frontend/features/leave/leave-return-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S14

Menguji komponen LeaveReturnPanel untuk memverifikasi daftar permintaan cuti > 5 hari yang menunggu pencatatan kepulangan (RETURN_PENDING tanpa returnDate), input tanggal kembali, dan pemanggilan recordReturnDate saat tombol Catat Kehadiran diklik.

**Alasan:** Menjamin fungsionalitas UI pencatatan kehadiran kembali oleh HRD berfungsi dengan validasi formulir tanggal yang sesuai (C5).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnPanel } from "./leave-return-panel";

const req = { id: "r2", employeeName: "Rina", days: 6, status: "RETURN_PENDING", returnDate: null } as any;
afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnPanel", () => {
  it("records return date when submitted", async () => {
    const spy = vi.spyOn(api, "recordReturnDate").mockResolvedValue(req);
    const reload = vi.fn();
    render(<LeaveReturnPanel actorId="e-siti" requests={[req]} onUpdated={reload} />);
    const dateInput = screen.getByDisplayValue("");
    await userEvent.type(dateInput, "2026-11-20");
    await userEvent.click(screen.getByRole("button", { name: "Catat Kehadiran" }));
    expect(spy).toHaveBeenCalledWith("e-siti", "r2", "2026-11-20");
    expect(reload).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveReturnPanel hanya menampilkan item dengan lama cuti > 5 hari berstatus RETURN_PENDING tanpa returnDate
- Tombol 'Catat Kehadiran' memicu pemanggilan recordReturnDate dengan tanggal yang dipilih
- Menampilkan pesan kosong jika tidak ada permintaan yang perlu dicatat
- Test lulus pada runner vitest

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S20. Buat unit test komponen LeaveReturnConfirmPanel untuk konfirmasi karyawan

**CREATE** `frontend/features/leave/leave-return-confirm-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S14

Menguji komponen LeaveReturnConfirmPanel memastikan rendering item hanya untuk cuti milik actorId yang bersangkutan dengan flag reqEmployeeConfirm=true dan employeeConfirmedAt bernilai null. Memverifikasi pemanggilan confirmReturnByEmployee saat tombol konfirmasi diklik.

**Alasan:** Memastikan fungsionalitas task 'Konfirmasi kembali bekerja' pada sisi tampilan karyawan berjalan dan memicu endpoint yang tepat (C6).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnConfirmPanel } from "./leave-return-confirm-panel";

const item = { id: "r3", employeeId: "e-rina", status: "RETURN_PENDING", reqEmployeeConfirm: true, employeeConfirmedAt: null, days: 3 } as any;
afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnConfirmPanel", () => {
  it("confirms return when button is clicked", async () => {
    const spy = vi.spyOn(api, "confirmReturnByEmployee").mockResolvedValue(item);
    const onUpdated = vi.fn();
    render(<LeaveReturnConfirmPanel actorId="e-rina" requests={[item]} onUpdated={onUpdated} />);
    await userEvent.click(screen.getByRole("button", { name: "Saya Sudah Kembali Bekerja" }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r3");
    expect(onUpdated).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender tombol konfirmasi hanya jika reqEmployeeConfirm aktif dan belum dikonfirmasi
- Klik tombol mengeksekusi api.confirmReturnByEmployee dengan argumen actorId dan requestId yang sesuai
- Komponen merender null jika tidak ada daftar yang cocok
- Test suite berjalan sukses

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S21. Buat unit test interaksi konfirmasi kehadiran oleh atasan

**CREATE** `frontend/features/leave/leave-manager-confirmation.test.tsx` · disimpulkan · 95%

Bergantung pada: S14

Menguji bagian antarmuka konfirmasi kehadiran karyawan oleh atasan (pada leave-review-panel), memastikan daftar permohonan berstatus RETURN_PENDING dengan reqManagerConfirm=true dan managerConfirmedAt null ditampilkan dengan tombol 'Konfirmasi Kehadiran', serta memicu pemanggilan confirmManagerAttendance.

**Alasan:** Memvalidasi komponen UI yang menjalankan user task 'Konfirmasi kehadiran karyawan' oleh atasan (C7).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReviewPanel } from "./leave-review-panel";

const item = { id: "r4", employeeId: "e-rina", employeeName: "Rina", status: "RETURN_PENDING", reqManagerConfirm: true, managerConfirmedAt: null, days: 3 } as any;
afterEach(() => vi.restoreAllMocks());

describe("Manager Confirmation in LeaveReviewPanel", () => {
  it("confirms employee attendance by manager", async () => {
    const spy = vi.spyOn(api, "confirmManagerAttendance").mockResolvedValue(item);
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[item]} onDecided={onDecided} />);
    const btn = screen.getByRole("button", { name: "Konfirmasi Kehadiran" });
    await userEvent.click(btn);
    expect(spy).toHaveBeenCalledWith("e-budi", "r4");
  });
});
```

**Kriteria penerimaan:**

- Item RETURN_PENDING dengan reqManagerConfirm dirender di panel atasan
- Tombol konfirmasi kehadiran memanggil api.confirmManagerAttendance
- Test lulus di Vitest

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S22. Perbarui skenario pengujian otorisasi peran atasan dan pembatasan peran HRD

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan tes otorisasi pada review panel untuk memastikan peran HRD tidak merender kontrol review persetujuan milik manajer dan bahwa form persetujuan durasi <= 5 hari menyediakan opsi pemilihan pihak konfirmasi kepulangan sesuai hak akses atasan.

**Alasan:** Memastikan pemisahan lane peran baru HRD dari lane peran Atasan pada pengujian antarmuka frontend (C8).

```tsx
it("requires at least one confirmation party when approving <= 5 days", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "RETURN_PENDING" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("e-budi", "r1", expect.objectContaining({ confirmEmployee: expect.any(Boolean) }));
});
```

**Kriteria penerimaan:**

- Tes memverifikasi pengiriman opsi konfirmasi kepulangan pada persetujuan cuti <= 5 hari
- Tes otorisasi memisahkan kontrol atasan dari peran lain
- Semua pengujian pada leave-review-panel.test.tsx lulus

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `ui.decision`: tidak berlaku (Keputusan gateway 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem berdasarkan data lama_cuti yang tersimpan, bukan pilihan input pengguna pada UI.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `api.decision`: tidak berlaku (Cabang XOR 'Lebih dari 5 hari?' dihitung secara internal oleh sistem dari data durasi cuti, bukan melalui parameter enum atau input keputusan baru pada request API.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S15, S16)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `ui.decision`: tidak berlaku (Percabangan 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem berdasarkan data lama_cuti (lama_cuti > 5) yang tersimpan pada pengajuan cuti, bukan opsi manual yang dipilih pengguna di layar.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `api.decision`: tidak berlaku (Percabangan XOR 'Lebih dari 5 hari?' ditentukan otomatis oleh sistem dari nilai hari (lama_cuti) yang sudah tersimpan di permintaan cuti, sehingga tidak menambah nilai input keputusan pada API.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `test.branches`: ditangani (S15, S16)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S15)
- `ACTIVITY_ADDED:LV-036` `ui.screen`: ditangani (S10, S11)
- `ACTIVITY_ADDED:LV-036` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-036` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-036` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-036` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-036` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-036` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-036` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-036` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-036` `test.flow`: ditangani (S16, S17)
- `ACTIVITY_ADDED:LV-036` `test.ui`: ditangani (S18)
- `ACTIVITY_ADDED:LV-037` `ui.screen`: ditangani (S11, S12)
- `ACTIVITY_ADDED:LV-037` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-037` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-037` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-037` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-037` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-037` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-037` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-037` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-037` `test.flow`: ditangani (S16, S17)
- `ACTIVITY_ADDED:LV-037` `test.ui`: ditangani (S19)
- `ACTIVITY_ADDED:LV-038` `ui.screen`: ditangani (S11, S13)
- `ACTIVITY_ADDED:LV-038` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-038` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-038` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-038` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-038` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-038` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-038` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-038` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-038` `test.flow`: ditangani (S16, S17)
- `ACTIVITY_ADDED:LV-038` `test.ui`: ditangani (S20)
- `ACTIVITY_ADDED:LV-039` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-039` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-039` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-039` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-039` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-039` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-039` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-039` `db.schema`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-039` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-039` `test.flow`: ditangani (S16, S17)
- `ACTIVITY_ADDED:LV-039` `test.ui`: ditangani (S21)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S11)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S22)

## Asumsi

- Nilai `lama_cuti` sesuai dengan field `days` yang telah dihitung dan divalidasi pada saat pengajuan cuti dibuat.
- lama_cuti dihitung berdasarkan atribut days pada LeaveRequest yang mencakup kedua tanggal batas (inklusif).
- Pilihan konfirmasi kepulangan (karyawan, atasan, atau keduanya) dikirim bersamaan dengan aksi persetujuan cuti oleh atasan ketika lama cuti <= 5 hari.
- Pengiriman laporan kembali kerja hanya dapat dilakukan jika permintaan cuti telah disetujui (APPROVED) dan memiliki durasi lebih dari 5 hari.
- Batas waktu 'mulai hari setelah tanggal selesai cuti' dihitung berdasarkan waktu saat ini (current date > end_date).
- Peran pengguna (role) HRD ditambahkan sebagai nilai enum baru ('hrd') pada tabel data pegawai (employees).
- Permintaan cuti yang menunggu verifikasi kepulangan oleh HRD berada pada status cuti yang telah disetujui (APPROVED) dengan lama cuti lebih dari 5 hari sesuai alur paralel split.
- Cuti 5 hari atau kurang yang memerlukan konfirmasi karyawan akan berpindah ke status khusus (misalnya AWAITING_RETURN_CONFIRMATION) saat disetujui oleh atasan.
- Aksi konfirmasi kembali bekerja hanya dapat dilakukan setelah tanggal selesai cuti atau saat karyawan telah kembali masuk kerja.
- Atasan yang berwenang melakukan konfirmasi adalah pengguna dengan peran manager.
- Tugas LV-039 hanya aktif jika opsi konfirmasi atasan (konfirmasi_atasan) dipilih saat persetujuan cuti 5 hari atau kurang.
- Format peran (role) disimpan sebagai string (misalnya 'hrd') pada kolom role tabel employees.
- Aktor HRD dapat dipilih melalui selector impersonasi aktor yang ada di frontend demo.

## Risiko

- Belum ada definisi eksplisit apakah transisi status akhir COMPLETED dievaluasi secara otomatis ketika seluruh prasyarat kepulangan paralel terpenuhi atau melalui aksi terpisah di BPMN.
- Apakah cuti yang berdurasi tepat 5 hari wajib memilih minimal satu opsi konfirmasi atasan/karyawan, ataukah batas 'lebih dari 5 hari' dievaluasi secara eksklusif (> 5)? Berdasarkan catatan diagram, '5 hari atau kurang' menggunakan pilihan konfirmasi atasan/karyawan.
- Bagaimana penanganan jika salah satu pihak pada alur paralel (laporan karyawan atau pencatatan HRD) tertunda dalam waktu lama? BPMN belum menentukan mekanisme pengingat (reminder/timeout).
- Apakah karyawan yang mengambil cuti <= 5 hari diperbolehkan mengubah atau membatalkan konfirmasi kembali bekerja jika tombol sudah terlanjur ditekan?
- Apakah tanggal kehadiran kembali yang diinput oleh HRD boleh bernilai tanggal di masa depan (rencana kembali) atau harus hari ini/masa lampau?
- Apakah ada batas tenggat waktu maksimal setelah tanggal selesai cuti bagi HRD untuk mencatat kehadiran kembali sebelum status otomatis disesuaikan oleh sistem?
- Apakah ada mekanisme eskalasi jika salah satu dari karyawan atau atasan tidak memberikan konfirmasi kepulangan setelah jangka waktu tertentu?
- Perlu memastikan sinkronisasi waktu server dan zona waktu lokal saat memvalidasi H+1 setelah tanggal selesai cuti pada submit laporan kembali kerja.

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`db.migration`)
- item: a db step cannot address this checklist item (`db.migration`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::Role`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubmitReturnReportHandler`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 15 calls · 176151 tokens · 156 s
