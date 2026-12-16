# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_return_from_leave.up.sql

Tambah kolom dan constraint untuk alur konfirmasi kembali kerja

Buat migrasi SQL baru untuk mendukung alur kembali bekerja (LV-036, LV-037, LV-038, LV-039). Perbarui batasan role pada tabel employees agar mencakup role 'hrd'. Perbarui check constraint status pada leave_requests untuk menambahkan status baru (COMPLETED, atau status terkait penyelesaian kepulangan cuti jika dibutuhkan). Tambahkan kolom-kolom terkait keputusan konfirmasi atasan (konfirmasi_karyawan, konfirmasi_atasan), laporan kembali kerja karyawan (LV-036: return_report varchar(500), return_reported_at), pencatatan kehadiran oleh HRD (LV-037: actual_return_date date, hr_recorded_by, hr_recorded_at), serta konfirmasi kepulangan untuk cuti <= 5 hari (LV-038, LV-039: employee_confirmed_at, manager_confirmed_at).

- Migrasi 000003_return_from_leave.up.sql berjalan sukses tanpa error pada database PostgreSQL.
- Role 'hrd' valid untuk disimpan pada tabel employees.
- Status 'COMPLETED' diizinkan pada tabel leave_requests.
- Kolom-kolom baru untuk kepulangan dan konfirmasi berhasil ditambahkan ke leave_requests dengan batasan panjang laporan <= 500 karakter.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'COMPLETED'));

ALTER TABLE leave_requests
    ADD COLUMN require_employee_confirmation BOOLEAN DEFAULT FALSE,
    ADD COLUMN require_manager_confirmation BOOLEAN DEFAULT FALSE,
    ADD COLUMN return_report TEXT CHECK (return_report IS NULL OR char_length(return_report) <= 500),
    ADD COLUMN return_reported_at TIMESTAMPTZ,
    ADD COLUMN actual_return_date DATE,
    ADD COLUMN hr_recorder_id TEXT REFERENCES employees(id),
    ADD COLUMN hr_recorded_at TIMESTAMPTZ,
    ADD COLUMN employee_confirmed_at TIMESTAMPTZ,
    ADD COLUMN manager_confirmed_at TIMESTAMPTZ;
```

## S2 [db] CREATE backend/migrations/000003_return_from_leave.down.sql

Rollback migrasi alur konfirmasi kembali kerja

Sediakan script SQL pembatalan (down migration) untuk migrasi 000003_return_from_leave. Menghapus kolom-kolom baru pada leave_requests dan mengembalikan check constraint role employees dan status leave_requests ke kondisi semula.

- Migrasi 000003_return_from_leave.down.sql berjalan sukses dan mengembalikan skema tabel employees dan leave_requests ke skema 000002.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS require_employee_confirmation,
    DROP COLUMN IF EXISTS require_manager_confirmation,
    DROP COLUMN IF EXISTS return_report,
    DROP COLUMN IF EXISTS return_reported_at,
    DROP COLUMN IF EXISTS actual_return_date,
    DROP COLUMN IF EXISTS hr_recorder_id,
    DROP COLUMN IF EXISTS hr_recorded_at,
    DROP COLUMN IF EXISTS employee_confirmed_at,
    DROP COLUMN IF EXISTS manager_confirmed_at;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui kueri SQL dan fungsi persistence pada Postgres Store

Perbarui `selectRequest` untuk membaca kolom-kolom baru terkait kepulangan dan konfirmasi. Perbarui `SaveDecision` untuk menyimpan preferensi konfirmasi (konfirmasi_karyawan dan konfirmasi_atasan saat persetujuan cuti <= 5 hari). Tambahkan fungsi repositori baru untuk: menyimpan laporan kembali kerja karyawan (LV-036: SubmitReturnReport), mencatat kehadiran oleh HRD (LV-037: RecordActualReturn), konfirmasi karyawan (LV-038: ConfirmReturnEmployee), dan konfirmasi atasan (LV-039: ConfirmReturnManager). Setiap pembaruan state harus memanggil fungsi helper `event` untuk mencatat riwayat ke tabel `leave_events` secara transaksional.

- Fungsi `selectRequest` berhasil memetakan semua field baru kepulangan.
- Fungsi penanganan LV-036, LV-037, LV-038, dan LV-039 berhasil melakukan update transaksional dan menulis event ke `leave_events`.
- Conflict (domain.ErrConflict) dikembalikan jika ID atau status permintaan cuti tidak cocok.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.require_employee_confirmation, r.require_manager_confirmation,
       COALESCE(r.return_report, ''), r.return_reported_at, r.actual_return_date,
       COALESCE(r.hr_recorder_id, ''), r.hr_recorded_at,
       r.employee_confirmed_at, r.manager_confirmed_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) SubmitReturnReport(ctx context.Context, id, empID, report string, at time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET return_report = $2, return_reported_at = $3
WHERE id::text = $1 AND employee_id = $4 AND status = 'APPROVED'`, id, report, at, empID)
		if err != nil { return fmt.Errorf("submit return report: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, empID, trace, "RETURN_REPORTED", nil)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain, aturan transisi status, dan validasi kembali bekerja

Tambahkan konstanta RoleHRD ('hrd'), StatusCompleted ('COMPLETED'), serta trace event baru ('RETURN_REPORTED', 'HR_RETURN_RECORDED', 'RETURN_CONFIRMED_EMPLOYEE', 'RETURN_CONFIRMED_MANAGER'). Tambahkan field baru pada struct LeaveRequest untuk menampung preferensi konfirmasi (RequireEmployeeConfirmation, RequireManagerConfirmation), laporan kembali kerja (ReturnReport, ReturnReportedAt), pencatatan HRD (ActualReturnDate, HRRecorderID, HRRecordedAt), serta konfirmasi kepulangan (EmployeeConfirmedAt, ManagerConfirmedAt). Modifikasi fungsi Decide agar menerima preferensi konfirmasi saat menyetujui permohonan dengan durasi <= 5 hari (memvalidasi minimal salah satu dipilih) dan menetapkan status awal persetujuan. Tambahkan domain method baru: SubmitReturnReport (LV-036: memeriksa role employee, batas maksimal 500 karakter, hanya bisa dikirim setelah tanggal selesai cuti), RecordActualReturn (LV-037: memeriksa role HRD), ConfirmReturnEmployee (LV-038: memeriksa kepemilikan karyawan dan persyaratan konfirmasi karyawan), dan ConfirmReturnManager (LV-039: memeriksa peran atasan dan persyaratan konfirmasi atasan). Sediakan helper untuk mengecek pemenuhan syarat selesai (status menjadi COMPLETED).

- LeaveRequest memiliki field pelacakan konfirmasi kepulangan dan status COMPLETED.
- LV-036 menolak pengisian laporan jika tanggal sekarang belum melewati EndDate atau laporan melebihi 500 karakter.
- Untuk cuti <= 5 hari, Decide menolak persetujuan jika tidak ada pihak yang dipilih untuk konfirmasi.
- Status berubah menjadi COMPLETED saat seluruh prasyarat alur kembali (paralel untuk > 5 hari, inklusif untuk <= 5 hari) terpenuhi.

```go
const (
	RoleHRD = "hrd"
	StatusCompleted = "COMPLETED"
	TraceReturnReported = "RETURN_REPORTED"
	TraceHRRecorded = "HR_RETURN_RECORDED"
	TraceConfirmedEmployee = "RETURN_CONFIRMED_EMPLOYEE"
	TraceConfirmedManager = "RETURN_CONFIRMED_MANAGER"
)

var (
	ErrReportTooEarly = errors.New("laporan kembali kerja hanya dapat dikirim setelah cuti selesai")
	ErrReportTooLong = errors.New("laporan kembali kerja melebihi 500 karakter")
	ErrConfirmationRequired = errors.New("paling sedikit satu konfirmasi harus dipilih")
)

func (r *LeaveRequest) CheckCompletion() {
	if r.Days > 5 {
		if r.ReturnReportedAt != nil && r.HRRecordedAt != nil {
			r.Status = StatusCompleted
		}
	} else {
		empDone := !r.RequireEmployeeConfirmation || r.EmployeeConfirmedAt != nil
		mgrDone := !r.RequireManagerConfirmation || r.ManagerConfirmedAt != nil
		if empDone && mgrDone {
			r.Status = StatusCompleted
		}
	}
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui interface repositori dan implementasi use case alur konfirmasi kembali bekerja

Perbarui interface Store agar mencakup method untuk submit laporan kembali kerja (SubmitReturnReport), pencatatan kehadiran oleh HRD (RecordActualReturn), konfirmasi karyawan (ConfirmReturnEmployee), dan konfirmasi atasan (ConfirmReturnManager). Perbarui ReviewInput untuk menerima RequireEmployeeConfirmation dan RequireManagerConfirmation pada persetujuan cuti. Tambahkan use case method pada Service: SubmitReturnReport (LV-036), RecordActualReturn (LV-037), ConfirmReturnEmployee (LV-038), dan ConfirmReturnManager (LV-039). Setiap fungsi use case memvalidasi aktor melalui s.actor(ctx, actorID), memanggil aturan domain terkait, dan menyimpannya melalui repositori Store.

- Service menyediakan fungsi untuk LV-036, LV-037, LV-038, dan LV-039.
- Store interface mencakup semua kontrak persistence yang diimplementasikan di lapisan database adapter.
- Validasi peran dan tanggal dilakukan sebelum pembaruan status disimpan ke database.

```go
type Store interface {
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SubmitReturnReport(ctx context.Context, id, empID, report string, at time.Time, trace string) error
	RecordActualReturn(ctx context.Context, id, hrID string, returnDate time.Time, at time.Time, trace string) error
	ConfirmReturnEmployee(ctx context.Context, id, empID string, at time.Time, trace string) error
	ConfirmReturnManager(ctx context.Context, id, mgrID string, at time.Time, trace string) error
}

func (s Service) SubmitReturnReport(ctx context.Context, actorID, requestID, report string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if err := req.CanSubmitReport(actor, s.Now()); err != nil { return err }
	return s.Store.SubmitReturnReport(ctx, requestID, actor.ID, report, s.Now(), domain.TraceReturnReported)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambah endpoint HTTP untuk laporan kembali kerja, pencatatan HRD, dan konfirmasi kepulangan

Perbarui method Register di Handler untuk mendaftarkan rute baru: 'POST /api/v1/leave-requests/{id}/return-report' (LV-036), 'POST /api/v1/leave-requests/{id}/record-return' (LV-037), 'POST /api/v1/leave-requests/{id}/confirm-return-employee' (LV-038), dan 'POST /api/v1/leave-requests/{id}/confirm-return-manager' (LV-039). Perbarui payload handler persetujuan (approve) untuk membaca konfigurasi konfirmasi (require_employee_confirmation, require_manager_confirmation). Implementasikan handler untuk masing-masing rute baru dengan decoding payload JSON menggunakan fungsi decode(), validasi actor(r), memanggil Service, serta merespons dengan JSON standar.

- Endpoint POST untuk return-report, record-return, confirm-return-employee, dan confirm-return-manager terdaftar pada ServeMux.
- Request tanpa header X-Actor-Id atau dengan data tidak valid menghasilkan HTTP 400 atau error problem JSON yang sesuai.
- Request yang berhasil mengembalikan status HTTP 200 dengan payload JSON.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.submitReturnReport)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/record-return", h.recordReturn)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return-employee", h.confirmEmployee)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return-manager", h.confirmManager)
}

func (h Handler) submitReturnReport(w http.ResponseWriter, r *http.Request) {
	var in struct{ Report string `json:"report"` }
	if !decode(w, r, &in) { return }
	err := h.Service.SubmitReturnReport(r.Context(), actor(r), r.PathValue("id"), in.Report)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"message": "Laporan kembali kerja berhasil dikirim."})
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Perbarui interface TypeScript dan tambahkan fungsi pemanggilan API alur kembali kerja

Perbarui interface LeaveRequest di TypeScript dengan field baru: status ('SUBMITTED' | 'APPROVED' | 'REJECTED' | 'COMPLETED'), require_employee_confirmation, require_manager_confirmation, return_report, return_reported_at, actual_return_date, hr_recorder_id, hr_recorded_at, employee_confirmed_at, manager_confirmed_at. Tambahkan fungsi client API: submitReturnReport(actorId, id, report), recordActualReturn(actorId, id, actualReturnDate), confirmReturnEmployee(actorId, id), dan confirmReturnManager(actorId, id). Perbarui approveLeaveRequest agar menerima parameter konfirmasi opsional.

- Tipe LeaveRequest menyertakan status 'COMPLETED' dan properti kepulangan kerja.
- Fungsi client API untuk submitReturnReport, recordActualReturn, confirmReturnEmployee, dan confirmReturnManager tersedia dan memanggil endpoint yang tepat dengan method POST dan header aktor.

```ts
export function submitReturnReport(actorId: string, id: string, report: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/return-report`, actorId, {
    method: "POST",
    body: JSON.stringify({ report }),
  });
}

export function recordActualReturn(actorId: string, id: string, actualReturnDate: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/record-return`, actorId, {
    method: "POST",
    body: JSON.stringify({ actual_return_date: actualReturnDate }),
  });
}

export function confirmReturnEmployee(actorId: string, id: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/confirm-return-employee`, actorId, { method: "POST" });
}

export function confirmReturnManager(actorId: string, id: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/confirm-return-manager`, actorId, { method: "POST" });
}
```

## S8 [style] MODIFY frontend/app/globals.css

Tambah variabel warna untuk status COMPLETED

Menambahkan variabel CSS custom properties `--color-completed` dan `--color-completed-bg` ke root styles agar status kepulangan selesai dapat ditampilkan secara konsisten.

- Variabel CSS `--color-completed` dan `--color-completed-bg` terdefinisi di :root
- Komponen status dapat merujuk warna ini tanpa error styling

```css
:root {
  /* ... existing vars ... */
  --color-completed: #1a4f7c;
  --color-completed-bg: #e2edf8;
}
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambah styling status COMPLETED dan form tindakan alur kembali kerja

Tambahkan class `.leave-status--completed` pada komponen status. Tambahkan rule styling untuk opsi pemilihan konfirmasi atasan saat persetujuan, input laporan kepulangan karyawan (LV-036), input kehadiran HRD (LV-037), serta tombol konfirmasi kehadiran (LV-038, LV-039).

- Class `.leave-status--completed` menerapkan warna dari `--color-completed` dan `--color-completed-bg`
- Elemen form baru untuk konfirmasi dan pengembalian kerja tertata rapi sesuai desain form yang ada

```css
.leave-status--completed {
  color: var(--color-completed);
  background: var(--color-completed-bg);
}

.leave-return-actions {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
}

.leave-checkbox-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
}
```

## S10 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Perbarui pemetaan label status dengan status COMPLETED

Perbarui objek STATUS_LABEL agar memiliki pemetaan teks untuk status 'COMPLETED' (misalnya 'Selesai').

- STATUS_LABEL memiliki key COMPLETED dengan nilai 'Selesai'
- TypeScript compiler tidak mengalami error missing keys pada Record<LeaveStatus, string>

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  COMPLETED: "Selesai",
};
```

## S11 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambahkan opsi konfigurasi konfirmasi kepulangan saat atasan menyetujui permohonan

Modifikasi ReviewItem untuk menangani gateway persetujuan: jika cuti <= 5 hari (request.days <= 5), tampilkan checkbox konfirmasi karyawan (`konfirmasi_karyawan`) dan konfirmasi atasan (`konfirmasi_atasan`). Berikan validasi bahwa minimal satu harus dipilih saat menyetujui. Teruskan nilai ini saat memanggil `approveLeaveRequest`.

- Jika request.days <= 5, form persetujuan menampilkan opsi konfirmasi karyawan dan atasan
- Validasi menolak persetujuan jika kedua opsi konfirmasi tidak dicentang
- Persetujuan mengirimkan nilai konfigurasi ke endpoint API

```tsx
const [reqEmp, setReqEmp] = useState(true);
const [reqMgr, setReqMgr] = useState(false);

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "approve" && request.days <= 5 && !reqEmp && !reqMgr) {
    setError("Pilih paling sedikit satu pihak untuk konfirmasi kepulangan.");
    return;
  }
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  setBusy(true);
  try {
    const decided = decision === "approve"
      ? await approveLeaveRequest(actorId, request.id, request.days <= 5 ? { requireEmployeeConfirmation: reqEmp, requireManagerConfirmation: reqMgr } : undefined)
      : await rejectLeaveRequest(actorId, request.id, note);
    onDecided(decided);
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
  } finally {
    setBusy(false);
  }
}
```

## S12 [ui] CREATE frontend/features/leave/leave-return-panel.tsx · LeaveReturnPanel

Buat panel aksi proses kembali bekerja untuk Karyawan, Atasan, dan HRD

Buat komponen `LeaveReturnPanel` untuk menampilkan tugas kembali bekerja sesuai aktor/peran:
1. Karyawan (LV-036 jika cuti > 5 hari dan belum ada return_reported_at: form textarea maks 500 karakter dan hanya aktif hari setelah end_date; LV-038 jika cuti <= 5 hari, require_employee_confirmation true, dan belum employee_confirmed_at: tombol konfirmasi kembali bekerja).
2. Atasan (LV-039 jika cuti <= 5 hari, require_manager_confirmation true, dan belum manager_confirmed_at: tombol konfirmasi kehadiran karyawan).
3. HRD (LV-037 jika cuti > 5 hari dan belum ada actual_return_date: input date tanggal masuk kembali dan tombol simpan).
Komponen memanggil fungsi API terkait (`submitReturnReport`, `confirmReturnEmployee`, `confirmReturnManager`, `recordActualReturn`) dan memanggil callback `onUpdated`.

- LV-036: Menampilkan input teks laporan (maksimal 500 karakter) bagi karyawan yang mengajukan cuti > 5 hari setelah cuti berakhir
- LV-037: Menampilkan input tanggal masuk kembali bagi pengguna dengan peran 'hrd' pada cuti > 5 hari
- LV-038: Menampilkan tombol konfirmasi kembali bekerja bagi karyawan bersangkutan jika cuti <= 5 hari dan memerlukan konfirmasi karyawan
- LV-039: Menampilkan tombol konfirmasi kehadiran bagi atasan jika cuti <= 5 hari dan memerlukan konfirmasi atasan
- Panggilan API berhasil memperbarui daftar permohonan melalui callback onUpdated

```tsx
import { useState } from "react";
import type { Employee, LeaveRequest } from "@/lib/api";
import { submitReturnReport, recordActualReturn, confirmReturnEmployee, confirmReturnManager, APIError } from "@/lib/api";

interface LeaveReturnPanelProps {
  actor: Employee;
  requests: LeaveRequest[];
  onUpdated: () => void;
}

export function LeaveReturnPanel({ actor, requests, onUpdated }: LeaveReturnPanelProps) {
  const pendingReturns = requests.filter(r => r.status === "APPROVED");
  if (pendingReturns.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="leave-return-title">
      <h2 id="leave-return-title">Tindakan Kembali Bekerja</h2>
      <div className="leave-return-list">
        {pendingReturns.map(r => (
          <ReturnItem key={r.id} actor={actor} request={r} onUpdated={onUpdated} />
        ))}
      </div>
    </section>
  );
}
```

## S13 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveReturnPanel ke dalam LeaveWorkspace dan dukung role HRD

Modifikasi `LeaveWorkspace` agar merender komponen `LeaveReturnPanel` untuk menangani tugas kepulangan cuti bagi peran Employee, Manager, maupun HRD. Pastikan dropdown pemilih peran/aktor juga mendukung karyawan dengan peran HRD.

- Pengguna dengan role 'hrd' dapat dipilih pada selector aktor
- LeaveReturnPanel ditampilkan di halaman jika ada permintaan cuti berstatus APPROVED yang membutuhkan tindakan kepulangan
- Daftar permohonan cuti diperbarui secara otomatis setelah tindakan kepulangan berhasil dilakukan

```tsx
import { LeaveReturnPanel } from "./leave-return-panel";

// Di dalam return LeaveWorkspace:
<div className="leave-grid">
  <div>
    {!manager && actor?.role !== "hrd" && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
    {actor && <LeaveReturnPanel actor={actor} requests={requests} onUpdated={reload} />}
  </div>
  <div>
    {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
    <LeaveList title="Daftar permohonan cuti" requests={requests} showEmployee={manager || actor?.role === "hrd"} />
  </div>
</div>
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock Store untuk mendukung method alur kembali bekerja

Perbarui struct leavetest.Store dan implementasikan method baru dari interface domain/application.Store: SubmitReturnReport, RecordActualReturn, ConfirmReturnEmployee, dan ConfirmReturnManager. Setiap method mencatat event ke s.Log dengan trace yang sesuai serta memperbarui data leave request di map s.Saved (termasuk memicu pembaruan status ke COMPLETED bila syarat terpenuhi via CheckCompletion).

- leavetest.Store memenuhi interface application.Store
- Setiap panggilan method kembali bekerja mencatat event ID dan trace ke s.Log
- Memanggil CheckCompletion() memperbarui status permohonan ke COMPLETED ketika seluruh kewajiban selesai

```go
func (s *Store) SubmitReturnReport(_ context.Context, id, empID, report string, at time.Time, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.ReturnReport = report
	r.ReturnReportedAt = &at
	r.CheckCompletion()
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) RecordActualReturn(_ context.Context, id, hrID string, d, at time.Time, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.ActualReturnDate = &d
	r.HRRecorderID = hrID
	r.HRRecordedAt = &at
	r.CheckCompletion()
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) ConfirmReturnEmployee(_ context.Context, id, _ string, at time.Time, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.EmployeeConfirmedAt = &at
	r.CheckCompletion()
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) ConfirmReturnManager(_ context.Context, id, _ string, at time.Time, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.ManagerConfirmedAt = &at
	r.CheckCompletion()
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

## S15 [test] MODIFY backend/internal/leave/domain/leave_request_test.go

Tambah unit test domain untuk aturan kembali bekerja

Tambahkan pengujian unit di paket domain untuk memvalidasi: 1) Atasan menyetujui cuti <= 5 hari wajib memilih minimal satu pihak konfirmasi (ErrConfirmationRequired). 2) Laporan kembali kerja (LV-036) hanya boleh dikirim setelah tanggal selesai cuti (ErrReportTooEarly) dan panjang karakter tidak melebihi 500 (ErrReportTooLong). 3) Transisi status ke StatusCompleted pada CheckCompletion() baik untuk cuti > 5 hari (menunggu laporan karyawan dan pencatatan HRD) maupun <= 5 hari (menunggu konfirmasi karyawan dan/atau atasan).

- Pengujian memvalidasi kegagalan persetujuan jika cuti <= 5 hari tanpa memilih salah satu pihak konfirmasi
- Pengujian memvalidasi pengiriman laporan sebelum tgl selesai memunculkan ErrReportTooEarly
- Pengujian memvalidasi laporan > 500 karakter memunculkan ErrReportTooLong
- Status berubah menjadi COMPLETED saat seluruh prasyarat terpenuhi

```go
func TestApproveShortLeaveRequiresConfirmationChoice(t *testing.T) { ... }

func TestSubmitReturnReportRules(t *testing.T) {
	// test report too early
	// test report > 500 characters
	// test valid report
}

func TestCheckCompletionTransitionsToCompleted(t *testing.T) {
	// test > 5 days completion (LV-036 & LV-037)
	// test <= 5 days completion with split confirmation (LV-038 & LV-039)
}
```

## S16 [test] MODIFY backend/internal/leave/application/service_test.go

Tambah unit test application service untuk use case kembali bekerja

Tambahkan pengujian service untuk method baru: SubmitReturnReport, RecordActualReturn, ConfirmReturnEmployee, dan ConfirmReturnManager. Uji skenario otorisasi aktor (misal: hanya HRD yang boleh RecordActualReturn, hanya karyawan pemilik yang boleh SubmitReturnReport dan ConfirmReturnEmployee), serta pencatatan audit log trace yang sesuai (LV-036, LV-037, LV-038, LV-039).

- Aktor bukan HRD ditolak saat mencatat kehadiran kembali di RecordActualReturn
- Karyawan berhasil mengirim laporan kembali kerja jika tanggal memenuhi syarat
- Trace yang tepat dicatat ke dalam store.Log

```go
func TestSubmitReturnReportSuccess(t *testing.T) {
	store := leavetest.NewStore()
	s := service(store)
	// setup approved request > 5 days with past end date
	err := s.SubmitReturnReport(context.Background(), "e-rina", "r1", "Laporan kembali")
	if err != nil {
		t.Fatalf("unexpected err: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceReturnReported {
		t.Fatalf("want trace RETURN_REPORTED")
	}
}

func TestRecordActualReturnHROnly(t *testing.T) {
	// verify non-HR actor gets ErrForbidden, HR actor succeeds with TraceHRRecorded
}
```

## S17 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go

Tambah pengujian integrasi HTTP handler untuk rute kembali bekerja

Tambahkan pengujian HTTP untuk rute-rute baru: POST /api/v1/leave-requests/{id}/return-report, POST /api/v1/leave-requests/{id}/record-return, POST /api/v1/leave-requests/{id}/confirm-return-employee, dan POST /api/v1/leave-requests/{id}/confirm-return-manager. Perbarui pengujian POST /api/v1/leave-requests/{id}/approve untuk mengirimkan opsi konfirmasi jika cuti <= 5 hari.

- Endpoint POST return-report merespons HTTP 200 dengan payload valid
- Endpoint POST record-return merespons HTTP 403 jika aktor bukan HRD
- Semua endpoint handler baru mengembalikan format JSON konsisten

```go
func TestReturnFromLeaveEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// buat dan setujui permohonan cuti
	// test POST /return-report
	code, body := call(t, h, "POST", "/api/v1/leave-requests/r1/return-report", "e-rina", `{"report":"Kembali bekerja dengan baik."}`)
	if code != http.StatusOK {
		t.Fatalf("return-report failed: %d %v", code, body)
	}
	// test POST /record-return oleh HRD
	// test konfirmasi kembali oleh karyawan dan atasan
}
```

## S18 [test] CREATE frontend/features/leave/leave-return-panel.test.tsx

Buat unit test komponen LeaveReturnPanel

Buat pengujian React Testing Library untuk LeaveReturnPanel: 1) Menampilkan form laporan kembali kerja (LV-036) untuk karyawan jika cuti disetujui > 5 hari, membatasi karakter (maks 500) dan mendisable jika belum melewati tanggal selesai cuti. 2) Menampilkan input pencatatan kehadiran (LV-037) hanya untuk aktor dengan role HRD. 3) Menampilkan tombol konfirmasi kembali bekerja karyawan (LV-038) dan atasan (LV-039) untuk cuti <= 5 hari yang mensyaratkannya. Memvalidasi pemanggilan fungsi API yang sesuai saat form/tombol disubmit.

- Komponen tidak menampilkan aksi yang tidak relevan dengan peran aktor yang aktif
- Tombol konfirmasi kepulangan memanggil fungsi API yang tepat
- Pengiriman laporan kembali kerja memanggil submitReturnReport dengan teks laporan yang dimasukkan

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi, afterEach } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnPanel } from "./leave-return-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnPanel", () => {
  it("renders return report form for employee with approved leave > 5 days", async () => {
    // verify LV-036 form rendering and submission
  });

  it("renders HR return recording inputs only for HRD role", async () => {
    // verify LV-037 form rendering and submission
  });

  it("renders employee confirmation button for short leave", async () => {
    // verify LV-038 button click calls confirmReturnEmployee
  });

  it("renders manager confirmation button for short leave", async () => {
    // verify LV-039 button click calls confirmReturnManager
  });
});
```

## S19 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx

Perbarui unit test LeaveReviewPanel untuk pemilihan konfirmasi kepulangan

Perbarui leave-review-panel.test.tsx untuk memverifikasi bahwa ketika permintaan cuti <= 5 hari disetujui, terdapat opsi checkbox untuk konfirmasi karyawan dan/atau atasan. Uji bahwa sistem menampilkan pesan validasi error jika atasan tidak memilih salah satu pihak konfirmasi, dan memanggil approveLeaveRequest dengan konfigurasi yang dipilih.

- Persetujuan ditolak di UI jika tidak ada pihak konfirmasi yang dipilih untuk cuti <= 5 hari
- Persetujuan berhasil memanggil approveLeaveRequest dengan opsi requireEmployeeConfirmation dan requireManagerConfirmation

```tsx
it("requires at least one confirmation choice when approving short leave", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest");
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);
  const user = userEvent.setup();

  // Uncheck both confirmation checkboxes if present
  const empCheckbox = screen.getByLabelText(/Konfirmasi Karyawan/i);
  const mgrCheckbox = screen.getByLabelText(/Konfirmasi Atasan/i);
  await user.click(empCheckbox); // uncheck

  await user.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih paling sedikit satu pihak untuk konfirmasi kepulangan.");
  expect(approve).not.toHaveBeenCalled();
});
```

## Risiko

- Apakah permohonan cuti setelah semua tugas kepulangan terpenuhi (join gateway GW-LV-WAJIB-JOIN atau GW-LV-KONFIRMASI-JOIN) otomatis berpindah status menjadi 'COMPLETED', atau tetap 'APPROVED' hingga pengguna membuka 'Lihat keputusan cuti' (LV-007)?
- Bagaimana jika atasan saat menyetujui cuti <= 5 hari tidak memilih opsi konfirmasi sama sekali (walaupun anotasi mewajibkan minimal satu)?
- BPMN tidak mendefinisikan batasan waktu (deadline/SLA) maksimal pelaporan kembali kerja dan pencatatan oleh HRD setelah masa cuti berakhir.
- Perlu dipastikan apakah pengajuan cuti yang ditolak (REJECTED) langsung selesai atau juga melewati gerbang kembali kerja (pada BPMN saat ini aliran ditolak langsung menuju GW-LV-MERGE dan selesai).
- Apakah karyawan dapat mengirim laporan kembali kerja (LV-036) jika tanggal hari ini tepat pada hari cuti berakhir atau harus strictly H+1 setelah tanggal selesai? BPMN note menyebutkan 'mulai hari setelah tanggal selesai cuti'.
- Apakah karyawan yang cuti <= 5 hari dengan require_employee_confirmation true diperbolehkan mengonfirmasi sebelum tanggal cuti berakhir atau harus menunggu cuti selesai?
