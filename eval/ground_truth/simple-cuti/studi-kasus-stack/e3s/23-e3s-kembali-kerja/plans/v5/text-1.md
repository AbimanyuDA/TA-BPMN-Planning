# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_return_from_leave.up.sql

Migrasi skema database untuk alur konfirmasi dan laporan kembali bekerja

Menambahkan peran 'hr' ke tabel employees, menambahkan status 'COMPLETED' pada enum/CHECK constraint status leave_requests, serta menambahkan kolom konfigurasi konfirmasi atasan (require_return_employee, require_return_manager) dan kolom pencatatan kembali kerja (return_report, return_report_at, return_date, return_recorded_by, return_recorded_at, employee_confirmed_at, manager_confirmed_at). Menambahkan constraint panjang maksimal ringkasan laporan 500 karakter.

- Migrasi 000003_return_from_leave.up.sql berhasil dieksekusi tanpa error.
- Role 'hr' diizinkan pada tabel employees.
- Status 'COMPLETED' diizinkan pada tabel leave_requests.
- Panjang karakter kolom return_report dibatasi maksimal 500 karakter.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hr'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'COMPLETED'));

ALTER TABLE leave_requests
    ADD COLUMN require_return_employee BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN require_return_manager  BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN return_report           TEXT NOT NULL DEFAULT '' CHECK (char_length(return_report) <= 500),
    ADD COLUMN return_report_at        TIMESTAMPTZ,
    ADD COLUMN return_date             DATE,
    ADD COLUMN return_recorded_by      TEXT REFERENCES employees (id),
    ADD COLUMN return_recorded_at      TIMESTAMPTZ,
    ADD COLUMN employee_confirmed_at   TIMESTAMPTZ,
    ADD COLUMN manager_confirmed_at    TIMESTAMPTZ;
```

## S2 [db] CREATE backend/migrations/000003_return_from_leave.down.sql

Migrasi rollback untuk skema alur kembali bekerja

Menghapus kolom-kolom baru pada leave_requests dan mengembalikan CHECK constraint tabel leave_requests dan employees ke kondisi sebelum migrasi 000003.

- Migrasi 000003_return_from_leave.down.sql berhasil mengeksekusi rollback dan mengembalikan skema seperti semula.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS manager_confirmed_at,
    DROP COLUMN IF EXISTS employee_confirmed_at,
    DROP COLUMN IF EXISTS return_recorded_at,
    DROP COLUMN IF EXISTS return_recorded_by,
    DROP COLUMN IF EXISTS return_date,
    DROP COLUMN IF EXISTS return_report_at,
    DROP COLUMN IF EXISTS return_report,
    DROP COLUMN IF EXISTS require_return_manager,
    DROP COLUMN IF EXISTS require_return_employee;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui kueri SQL dan implementasikan fungsi persistensi alur kembali bekerja

Memperbarui kueri konstanta selectRequest untuk membaca kolom kepulangan (return_report, return_date, return_recorded_by, return_recorded_at, employee_confirmed_at, manager_confirmed_at, require_return_employee, require_return_manager). Memperbarui SaveDecision untuk menyimpan konfigurasi konfirmasi bila cuti <= 5 hari. Menambahkan fungsi-fungsi mutasi baru dalam transaksi pgx.BeginFunc dengan pencatatan leave_events: SubmitReturnReport (LV-036), RecordReturnAttendance (LV-037), ConfirmEmployeeReturn (LV-038), dan ConfirmManagerReturn (LV-039). Fungsi tersebut mengupdate status ke 'COMPLETED' apabila seluruh syarat pemenuhan jalur gateway terkait telah terpenuhi.

- selectRequest memetakan seluruh kolom baru.
- SubmitReturnReport memperbarui laporan kembali kerja dan mengeset status menjadi COMPLETED jika kehadiran HRD sudah dicatat.
- Semua perubahan status mencatat entri baru ke tabel leave_events.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.require_return_employee, r.require_return_manager, r.return_report,
       r.return_report_at, r.return_date, COALESCE(r.return_recorded_by, ''),
       r.return_recorded_at, r.employee_confirmed_at, r.manager_confirmed_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SubmitReturnReport(ctx context.Context, id, report string, at time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET return_report = $2, return_report_at = $3,
    status = CASE WHEN return_date IS NOT NULL THEN 'COMPLETED' ELSE status END
WHERE id::text = $1 AND status = 'APPROVED' AND days > 5 AND return_report = ''`,
			id, report, at)
		if err != nil || tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, "employee", trace, "REPORT_SUBMITTED", nil)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui entitas domain, konstanta, dan error untuk alur kembali bekerja

Tambahkan konstanta RoleHR ('hr') dan StatusCompleted ('COMPLETED'). Tambahkan trace konstanta baru: TraceReport ('LV-036'), TraceAttendance ('LV-037'), TraceConfirmEmployee ('LV-038'), TraceConfirmManager ('LV-039'). Tambahkan error domain baru (ErrReportTooEarly, ErrReturnDateInvalid, ErrConfirmRequirement, ErrAlreadyConfirmed, ErrNotEligible). Tambahkan field baru pada struct LeaveRequest: RequireReturnEmployee bool, RequireReturnManager bool, ReturnReport string, ReturnReportAt *time.Time, ReturnDate *time.Time, ReturnRecordedBy string, ReturnRecordedAt *time.Time, EmployeeConfirmedAt *time.Time, ManagerConfirmedAt *time.Time. Perbarui Decide untuk menerima konfigurasi konfirmasi jika cuti <= 5 hari (memvalidasi bahwa minimal salah satu dipilih). Tambahkan fungsi validasi domain untuk penyerahan laporan (hanya karyawan pemilik, setelah tanggal selesai cuti, maksimal 500 karakter), pencatatan kehadiran oleh HRD (hanya role HR), konfirmasi karyawan, dan konfirmasi atasan.

- StatusCompleted bernilai 'COMPLETED' dan RoleHR bernilai 'hr'.
- Validasi memastikan cuti <= 5 hari mengharuskan minimal satu opsi konfirmasi dipilih (karyawan/atasan).
- Validasi penyerahan laporan menolak bila dilakukan sebelum hari setelah tanggal selesai cuti atau karakter melebihi 500.

```go
const (
	RoleHR = "hr"
	StatusCompleted = "COMPLETED"
	TraceReport = "LV-036"
	TraceAttendance = "LV-037"
	TraceConfirmEmployee = "LV-038"
	TraceConfirmManager = "LV-039"
)

var (
	ErrReportTooEarly = errors.New("laporan hanya dapat dikirim setelah cuti berakhir")
	ErrConfirmRequirement = errors.New("minimal satu pihak harus dipilih untuk konfirmasi")
	ErrReturnDateInvalid = errors.New("tanggal masuk tidak valid")
)

type LeaveRequest struct {
	// existing fields...
	RequireReturnEmployee bool
	RequireReturnManager  bool
	ReturnReport          string
	ReturnReportAt        *time.Time
	ReturnDate            *time.Time
	ReturnRecordedBy      string
	ReturnRecordedAt      *time.Time
	EmployeeConfirmedAt   *time.Time
	ManagerConfirmedAt    *time.Time
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui interface Store dan implementasikan use case alur kembali kerja

Perbarui parameter Review/ApproveInput untuk mendukung konfirmasi atasan (RequireReturnEmployee dan RequireReturnManager bila cuti <= 5 hari). Tambahkan method baru pada Service: SubmitReturnReport (LV-036), RecordAttendance (LV-037), ConfirmEmployeeReturn (LV-038), dan ConfirmManagerReturn (LV-039). Masing-masing memverifikasi identitas dan role actor melalui s.actor(ctx, actorID), memvalidasi status permintaan saat ini ('APPROVED'), aturan bisnis domain, dan memanggil method Store terkait.

- Service.SubmitReturnReport menolak pengajuan laporan dari actor yang bukan pemohon cuti.
- Service.RecordAttendance menolak actor yang bukan memiliki peran 'hr'.
- Service.Review menyimpan opsi require_return_employee dan require_return_manager jika cuti <= 5 hari.

```go
type ApproveInput struct {
	Note                  string `json:"note"`
	RequireReturnEmployee bool   `json:"require_return_employee"`
	RequireReturnManager  bool   `json:"require_return_manager"`
}

func (s Service) SubmitReturnReport(ctx context.Context, actorID, requestID, report string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actor.ID { return domain.ErrForbidden }
	if !s.Now().After(req.EndDate) { return domain.ErrReportTooEarly }
	return s.Store.SubmitReturnReport(ctx, requestID, report, s.Now(), domain.TraceReport)
}

func (s Service) RecordAttendance(ctx context.Context, actorID, requestID string, returnDate time.Time) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHR { return domain.ErrForbidden }
	return s.Store.RecordReturnAttendance(ctx, requestID, actor.ID, returnDate, s.Now(), domain.TraceAttendance)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP dan handler baru untuk proses kepulangan cuti

Di method Register, tambahkan rute:
- POST /api/v1/leave-requests/{id}/return-report (LV-036)
- POST /api/v1/leave-requests/{id}/record-attendance (LV-037)
- POST /api/v1/leave-requests/{id}/confirm-employee (LV-038)
- POST /api/v1/leave-requests/{id}/confirm-manager (LV-039)
Perbarui handler approve untuk menerima payload JSON ApproveInput yang berisi opsi konfirmasi bila cuti <= 5 hari. Implementasikan fungsi handler untuk setiap endpoint baru dengan membaca actor(r), request ID dari URL path, mendecode payload bila ada, memanggil Service, dan memetakan error ke HTTP status yang sesuai (400 untuk validasi, 403 untuk forbidden, 409 untuk conflict).

- POST /api/v1/leave-requests/{id}/return-report menerima body JSON dan mengembalikan HTTP 200 saat berhasil.
- POST /api/v1/leave-requests/{id}/record-attendance mengembalikan 403 Forbidden bila aktor bukan HRD.
- POST /api/v1/leave-requests/{id}/approve menerima flag konfirmasi pemulangan cuti.

```go
func (h Handler) Register(mux *http.ServeMux) {
	// existing routes...
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.returnReport)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/record-attendance", h.recordAttendance)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-employee", h.confirmEmployee)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-manager", h.confirmManager)
}

func (h Handler) returnReport(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in struct{ Report string `json:"report"` }
	if !decode(w, r, &in) { return }
	if err := h.Service.SubmitReturnReport(r.Context(), actor(r), id, in.Report); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Laporan berhasil dikirim"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · LeaveRequest

Perbarui TypeScript interface dan fungsi pemanggilan API client

Perbarui type LeaveRequest dengan field-field baru (require_return_employee, require_return_manager, return_report, return_date, return_recorded_by, return_recorded_at, employee_confirmed_at, manager_confirmed_at). Tambahkan fungsi API client baru:
- submitReturnReport(actorId, id, report)
- recordReturnAttendance(actorId, id, returnDate)
- confirmEmployeeReturn(actorId, id)
- confirmManagerReturn(actorId, id)
Perbarui approveLeaveRequest agar menerima parameter opsional konfirmasi (requireReturnEmployee, requireReturnManager).

- Fungsi submitReturnReport mengirimkan method POST dengan payload report ke endpoint yang tepat.
- Fungsi recordReturnAttendance mengirimkan body return_date dengan actorId di header X-Actor-Id.
- Tipe LeaveRequest mencakup semua status baru termasuk 'COMPLETED' dan properti kepulangan.

```ts
export interface LeaveRequest {
  // existing fields...
  require_return_employee?: boolean;
  require_return_manager?: boolean;
  return_report?: string;
  return_date?: string;
  return_recorded_by?: string;
  employee_confirmed_at?: string;
  manager_confirmed_at?: string;
}

export function submitReturnReport(actorId: string, id: string, report: string): Promise<{ message: string }> {
  return api(`leave-requests/${id}/return-report`, actorId, { method: "POST", body: JSON.stringify({ report }) });
}

export function recordReturnAttendance(actorId: string, id: string, returnDate: string): Promise<{ message: string }> {
  return api(`leave-requests/${id}/record-attendance`, actorId, { method: "POST", body: JSON.stringify({ return_date: returnDate }) });
}
```

## S8 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Tambahkan label status COMPLETED pada pemetaan status cuti

Perbarui kamus STATUS_LABEL di frontend/features/leave/status.ts untuk memetakan status 'COMPLETED' ke teks bahasa Indonesia 'Selesai'.

- STATUS_LABEL memiliki key 'COMPLETED' dengan nilai 'Selesai'
- Komponen UI yang memanggil STATUS_LABEL['COMPLETED'] tidak menghasilkan error typescript atau undefined

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  COMPLETED: "Selesai",
};
```

## S9 [style] MODIFY frontend/features/leave/leave.css · .leave-status--completed

Tambahkan styling badge status completed dan formulir kepulangan cuti

Tambahkan aturan CSS untuk kelas badge .leave-status--completed serta kelas pendukung untuk input checkbox konfirmasi atasan dan kartu aksi kepulangan/kehadiran kerja.

- Elemen dengan class .leave-status--completed memiliki warna teks dan latar belakang biru lembut
- Elemen checkbox pada modal/panel persetujuan tampil rapi secara vertikal

```css
.leave-status--completed {
  color: #1d4ed8;
  background: #dbeafe;
}

.leave-checkbox-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 8px;
}

.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}

.leave-checkbox input[type="checkbox"] {
  width: auto;
}

.leave-return-panel {
  display: grid;
  gap: 16px;
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui panel peninjauan untuk mendukung opsi konfirmasi atasan pada cuti <= 5 hari

Perbarui komponen ReviewItem pada frontend/features/leave/leave-review-panel.tsx. Ketika lama cuti (request.days) <= 5 hari, tampilkan opsi pilihan checkbox siapa yang mengonfirmasi kepulangan: 'Konfirmasi karyawan' (requireReturnEmployee) dan 'Konfirmasi atasan' (requireReturnManager). Validasi minimal salah satu checkbox dipilih saat menyetujui. Kirim opsi tersebut ke fungsi approveLeaveRequest.

- Permintaan cuti dengan lama <= 5 hari menampilkan checkbox konfirmasi karyawan dan konfirmasi atasan
- Jika kedua checkbox tidak dicentang saat klik Setujui, muncul pesan error validasi dan permintaan tidak dikirim ke API
- Permintaan cuti dengan lama > 5 hari tidak menampilkan checkbox tersebut
- Menyetujui cuti berhasil mengirim nilai requireReturnEmployee dan requireReturnManager ke backend

```tsx
  const isShortLeave = request.days <= 5;
  const [reqEmp, setReqEmp] = useState(true);
  const [reqMgr, setReqMgr] = useState(false);

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "approve" && isShortLeave && !reqEmp && !reqMgr) {
      setError("Pilih minimal satu pihak untuk mengonfirmasi kepulangan.");
      return;
    }
    setBusy(true);
    try {
      const decided = decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, isShortLeave ? { requireReturnEmployee: reqEmp, requireReturnManager: reqMgr } : undefined)
        : await rejectLeaveRequest(actorId, request.id, note);
      onDecided(decided);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
    } finally {
      setBusy(false);
    }
  }
```

## S11 [ui] CREATE frontend/features/leave/leave-return-actions.tsx · LeaveReturnActions

Buat komponen panel aksi kembali bekerja untuk Karyawan, Atasan, dan HRD

Buat komponen LeaveReturnActions yang menangani tugas kembali bekerja berdasarkan peran dan kepemilikan permintaan:
1. LV-036: Serahkan laporan kembali kerja (Karyawan pemilik, cuti > 5 hari, status APPROVED, belum ada laporan, hanya setelah hari selesai cuti, maksimal 500 karakter).
2. LV-037: Catat kehadiran kembali (Pengguna peran HRD, cuti > 5 hari, status APPROVED, input tanggal masuk kembali).
3. LV-038: Konfirmasi kembali bekerja (Karyawan pemilik, cuti <= 5 hari, require_return_employee = true, employee_confirmed_at null).
4. LV-039: Konfirmasi kehadiran karyawan (Atasan, cuti <= 5 hari, require_return_manager = true, manager_confirmed_at null).
Memanggil API submitReturnReport, recordReturnAttendance, confirmEmployeeReturn, dan confirmManagerReturn.

- Karyawan melihat formulir serahkan laporan kembali kerja untuk cuti > 5 hari yang disetujui hanya setelah cuti berakhir
- HRD melihat daftar cuti > 5 hari yang disetujui untuk memasukkan tanggal kembali kerja
- Karyawan melihat tombol konfirmasi kembali bekerja untuk cuti <= 5 hari jika require_return_employee bernilai true
- Atasan melihat tombol konfirmasi kehadiran karyawan untuk cuti <= 5 hari jika require_return_manager bernilai true
- Setelah aksi berhasil dikirim, callback onUpdated dipanggil untuk memperbarui data daftar permintaan

```tsx
import { useState } from "react";
import { submitReturnReport, recordReturnAttendance, confirmEmployeeReturn, confirmManagerReturn, type LeaveRequest, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  actorRole: "employee" | "manager" | "hr";
  requests: LeaveRequest[];
  onUpdated: () => void;
}

export function LeaveReturnActions({ actorId, actorRole, requests, onUpdated }: Props) {
  const [reportText, setReportText] = useState<Record<string, string>>({});
  const [returnDate, setReturnDate] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const today = new Date().toISOString().slice(0, 10);

  return (
    <section className="leave-card leave-return-panel" aria-labelledby="leave-return-title">
      <h2 id="leave-return-title">Aksi Kepulangan & Kembali Bekerja</h2>
      {error && <p className="leave-error">{error}</p>}
      {/* Render item tindakan LV-036, LV-037, LV-038, LV-039 */}
    </section>
  );
}
```

## S12 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan peran HRD dan panel aksi kembali bekerja ke dalam workspace cuti

Perbarui LeaveWorkspace di frontend/features/leave/leave-workspace.tsx untuk mendukung peran HR ('hr') pada dropdown pemilihan aktor, dan render komponen LeaveReturnActions di bawah grid bila terdapat tindakan kepulangan kerja yang relevan bagi aktor yang sedang aktif.

- Dropdown 'Masuk sebagai' dapat memilih pengguna dengan peran HRD
- Komponen LeaveReturnActions dirender dan terhubung dengan fungsi reload
- Pengguna HRD dapat melihat seluruh daftar cuti dengan kolom nama karyawan ditampilkan

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const hr = actor?.role === "hr";

  return (
    <main className="leave-page">
      {/* Header and selector */}
      <div className="leave-grid">
        {!hr && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
        <div className="leave-main-col">
          {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
          <LeaveReturnActions actorId={actorId} actorRole={actor?.role ?? "employee"} requests={requests} onUpdated={reload} />
          <LeaveList title={hr ? "Semua Permintaan Cuti" : "Permintaan Saya"} requests={requests} showEmployee={manager || hr} />
        </div>
      </div>
    </main>
  );
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock Store untuk mendukung metode alur kembali bekerja

Perbarui in-memory Store pada leavetest untuk mengimplementasikan interface method yang ditambahkan pada Service: SubmitReturnReport, RecordReturnAttendance, ConfirmEmployeeReturn, dan ConfirmManagerReturn. Simpan perubahan field pada Saved map dan catat trace ke Log.

- Store mengimplementasikan SubmitReturnReport, RecordReturnAttendance, ConfirmEmployeeReturn, dan ConfirmManagerReturn
- Setiap pemanggilan mencatat Event dengan trace masing-masing ke Log

```go
func (s *Store) SubmitReturnReport(_ context.Context, id, report string, at time.Time, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.ReturnReport = report
	r.ReturnReportAt = &at
	if r.ReturnDate != nil { r.Status = domain.StatusCompleted }
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) RecordReturnAttendance(_ context.Context, id, actorID string, d time.Time, at time.Time, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.ReturnDate = &d
	r.ReturnRecordedBy = actorID
	r.ReturnRecordedAt = &at
	if r.ReturnReport != "" { r.Status = domain.StatusCompleted }
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S14 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestReturnFlowValidation

Tambahkan unit test untuk validasi alur kembali bekerja pada domain

Tambahkan pengujian unit di paket domain untuk memverifikasi aturan alur kembali cuti: penolakan bila laporan diserahkan sebelum cuti berakhir (ErrReportTooEarly), batasan karakter laporan (maks 500 karakter), validasi konfirmasi atasan bila cuti <= 5 hari (minimal salah satu pihak dipilih: ErrConfirmRequirement), dan transisi status ke COMPLETED.

- Persetujuan cuti <= 5 hari gagal jika RequireReturnEmployee dan RequireReturnManager bernilai false
- Laporan pengembalian gagal jika diserahkan pada atau sebelum end_date
- Laporan pengembalian lebih dari 500 karakter ditolak

```go
func TestShortLeaveRequiresReturnConfirmation(t *testing.T) { 
	shortReq, _ := NewRequest(rina, day(17), day(18), "Urusan", now)
	_, err := Decide(shortReq, budi, DecisionApprove, "", now, ApproveOptions{
		RequireReturnEmployee: false,
		RequireReturnManager:  false,
	})
	if !errors.Is(err, ErrConfirmRequirement) {
		t.Fatalf("want ErrConfirmRequirement, got %v", err)
	}
}

func TestReportTooEarlyRejected(t *testing.T) {
	req, _ := NewRequest(rina, day(17), day(25), "Liburan", now)
	err := req.ValidateReturnReport(day(20), "Laporan selesai")
	if !errors.Is(err, ErrReportTooEarly) {
		t.Fatalf("want ErrReportTooEarly, got %v", err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestReturnUseCases

Tambahkan unit test untuk use case alur kepulangan cuti di layer application

Tambahkan pengujian Service untuk memverifikasi SubmitReturnReport (LV-036, hanya pemilik cuti), RecordAttendance (LV-037, hanya peran HR), ConfirmEmployeeReturn (LV-038), dan ConfirmManagerReturn (LV-039). Pastikan trace event yang sesuai dicatat ke store.

- SubmitReturnReport menghasilkan ErrForbidden jika actor bukan pemilik cuti
- RecordAttendance menghasilkan ErrForbidden jika actor bukan peran HR
- Event tercatat dengan trace yang benar (LV-036, LV-037, LV-038, LV-039)

```go
func TestSubmitReturnReportForbiddenForOtherEmployees(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", inputLong)
	_ = store.SaveDecision(context.Background(), req, domain.TraceApprove)
	err := svc.SubmitReturnReport(context.Background(), "e-dimas", req.ID, "Laporan")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}

func TestRecordAttendanceOnlyHR(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	err := svc.RecordAttendance(context.Background(), "e-budi", "r1", time.Now())
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for manager, got %v", err)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestReturnEndpoints

Tambahkan endpoint integration test untuk handler alur kepulangan cuti

Tambahkan pengujian HTTP handler untuk rute POST /api/v1/leave-requests/{id}/return-report, POST /api/v1/leave-requests/{id}/record-attendance, POST /api/v1/leave-requests/{id}/confirm-employee, dan POST /api/v1/leave-requests/{id}/confirm-manager.

- Endpoint return-report merespon 200 OK saat laporan valid dikirimkan oleh karyawan
- Endpoint record-attendance merespon 200 OK saat diakses oleh HR dan mencatat trace LV-037
- Mengembalikan status 403 Forbidden bila aktor tidak berwenang

```go
func TestReturnAttendanceByHR(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hr"] = domain.Employee{ID: "e-hr", Name: "HR Staff", Role: domain.RoleHR}
	h := server(store)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/r1/record-attendance", "e-hr", `{"return_date":"2026-11-26"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d", code)
	}
	if len(store.Log) == 0 || store.Log[len(store.Log)-1].Trace != "LV-037" {
		t.Fatalf("want LV-037 trace, got %+v", store.Log)
	}
}
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui unit test LeaveReviewPanel untuk opsi konfirmasi cuti <= 5 hari

Perbarui unit test LeaveReviewPanel untuk memverifikasi bahwa checkbox konfirmasi ditampilkan ketika cuti <= 5 hari, memvalidasi bahwa minimal satu checkbox dipilih sebelum menyetujui, dan memanggil approveLeaveRequest dengan konfigurasi konfirmasi yang dipilih.

- Peringatan ditampilkan jika kedua opsi konfirmasi dikosongkan pada cuti <= 5 hari
- approveLeaveRequest dipanggil beserta parameter requireReturnEmployee dan requireReturnManager

```tsx
it("requires at least one return confirmation option for leave <= 5 days", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest");
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);
  const user = userEvent.setup();

  await user.click(screen.getByLabelText("Konfirmasi karyawan"));
  await user.click(screen.getByRole("button", { name: "Setujui" }));

  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu pihak untuk mengonfirmasi kepulangan.");
  expect(approve).not.toHaveBeenCalled();
});
```

## S18 [test] CREATE frontend/features/leave/leave-return-actions.test.tsx · LeaveReturnActions

Buat unit test untuk komponen LeaveReturnActions

Buat file pengujian untuk komponen LeaveReturnActions. Tes skenario: penampilan aksi serahkan laporan (LV-036) untuk cuti > 5 hari bagi karyawan, pencatatan tanggal kehadiran (LV-037) bagi peran HR, tombol konfirmasi kepulangan karyawan (LV-038), dan tombol konfirmasi kepulangan oleh atasan (LV-039).

- Aksi LV-036 hanya muncul untuk karyawan pemilik dengan cuti > 5 hari
- Aksi LV-037 hanya muncul untuk role hr dengan cuti > 5 hari
- Aksi LV-038 dan LV-039 muncul sesuai flag require_return_employee dan require_return_manager

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnActions } from "./leave-return-actions";

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnActions", () => {
  it("allows HR to record attendance date for approved leave > 5 days", async () => {
    const record = vi.spyOn(api, "recordReturnAttendance").mockResolvedValue({ message: "ok" });
    const req: api.LeaveRequest = {
      id: "r-long", employeeId: "e-rina", employeeName: "Rina",
      startDate: "2026-11-01", endDate: "2026-11-10", days: 10,
      reason: "Cuti", status: "APPROVED", createdAt: "2026-10-20"
    };
    render(<LeaveReturnActions actorId="e-hr" actorRole="hr" requests={[req]} onUpdated={vi.fn()} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Tanggal Masuk Kembali"), "2026-11-11");
    await user.click(screen.getByRole("button", { name: "Catat Kehadiran" }));
    expect(record).toHaveBeenCalledWith("e-hr", "r-long", "2026-11-11");
  });
});
```

## Risiko

- BPMN tidak mendefinisikan apakah karyawan diperbolehkan merevisi laporan kembali bekerja setelah dikirim jika HRD belum mencatat kehadiran.
- Perlu dipastikan apakah pengguna dengan peran 'hr' diizinkan mencatat kehadiran untuk permohonan cuti miliknya sendiri jika ada staf HR yang mengajukan cuti.
- Apakah ada batas tenggat waktu toleransi maksimal bagi karyawan untuk mengirimkan laporan kembali kerja setelah cuti selesai?
- Jika atasan memilih kedua pihak (karyawan dan atasan) untuk mengonfirmasi pada cuti <= 5 hari, apakah ada urutan wajib mana yang harus melakukan konfirmasi terlebih dahulu?
- Apakah batas pengiriman laporan kembali kerja (LV-036) 'mulai hari setelah tanggal selesai cuti' menggunakan zona waktu lokal browser pengguna atau UTC backend?
- Apakah atasan yang mengonfirmasi kehadiran karyawan (LV-039) harus atasan yang menyetujui cuti atau atasan mana pun?
- Pengujian integrasi Postgres (backend/internal/leave/adapter/postgres/store_test.go) memerlukan TEST_DATABASE_URL yang aktif untuk memverifikasi penegakan foreign key return_recorded_by dan batasan CHECK panjang return_report <= 500 karakter.
- BPMN tidak mendefinisikan batasan toleransi maksimal tanggal masuk kembali yang dicatat HRD (LV-037), sehingga pengujian hanya memvalidasi format tanggal yang valid.
