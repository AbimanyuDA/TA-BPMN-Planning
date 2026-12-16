# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_return_workflow.up.sql

Buat migrasi skema untuk alur konfirmasi kepulangan kerja dan penambahan peran HRD

Perbarui constraint role pada tabel employees untuk menyertakan 'hrd'. Perbarui constraint status pada tabel leave_requests untuk mencakup status baru terkait alur kepulangan kerja ('COMPLETED', serta status jika ada seperti 'AWAITING_RETURN'). Tambahkan kolom-kolom baru pada leave_requests: return_report TEXT CHECK (char_length(return_report) <= 500), return_report_at TIMESTAMPTZ, return_recorded_date DATE, return_recorded_at TIMESTAMPTZ, return_recorded_by TEXT REFERENCES employees(id), return_confirm_employee_required BOOLEAN NOT NULL DEFAULT FALSE, return_confirm_manager_required BOOLEAN NOT NULL DEFAULT FALSE, employee_confirmed_at TIMESTAMPTZ, manager_confirmed_at TIMESTAMPTZ, manager_confirmed_by TEXT REFERENCES employees(id), completed_at TIMESTAMPTZ. Tambahkan check constraint bahwa jika cuti <= 5 hari dan disetujui, konfirmasi harus dipilih minimal satu (return_confirm_employee_required OR return_confirm_manager_required).

- Migrasi 000003_return_workflow.up.sql berhasil dijalankan tanpa error di postgres.
- Role 'hrd' diizinkan di tabel employees.
- Kolom return_report tidak mengizinkan teks lebih dari 500 karakter.
- Status 'COMPLETED' diizinkan di tabel leave_requests.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'COMPLETED'));

ALTER TABLE leave_requests
  ADD COLUMN return_report TEXT CHECK (char_length(return_report) <= 500),
  ADD COLUMN return_report_at TIMESTAMPTZ,
  ADD COLUMN return_recorded_date DATE,
  ADD COLUMN return_recorded_at TIMESTAMPTZ,
  ADD COLUMN return_recorded_by TEXT REFERENCES employees(id),
  ADD COLUMN return_confirm_employee_required BOOLEAN NOT NULL DEFAULT FALSE,
  ADD COLUMN return_confirm_manager_required BOOLEAN NOT NULL DEFAULT FALSE,
  ADD COLUMN employee_confirmed_at TIMESTAMPTZ,
  ADD COLUMN manager_confirmed_at TIMESTAMPTZ,
  ADD COLUMN manager_confirmed_by TEXT REFERENCES employees(id),
  ADD COLUMN completed_at TIMESTAMPTZ;

```

## S2 [db] CREATE backend/migrations/000003_return_workflow.down.sql

Buat migrasi rollback untuk alur konfirmasi kepulangan kerja

Mengembalikan perubahan skema: menghapus kolom-kolom baru pada tabel leave_requests, mengembalikan CHECK constraint status leave_requests ke ('SUBMITTED', 'APPROVED', 'REJECTED'), dan mengembalikan CHECK constraint role employees ke ('employee', 'manager').

- Migrasi down berhasil dijalankan dan skema kembali ke kondisi sebelum migrasi 000003.

```sql
ALTER TABLE leave_requests
  DROP COLUMN IF EXISTS completed_at,
  DROP COLUMN IF EXISTS manager_confirmed_by,
  DROP COLUMN IF EXISTS manager_confirmed_at,
  DROP COLUMN IF EXISTS employee_confirmed_at,
  DROP COLUMN IF EXISTS return_confirm_manager_required,
  DROP COLUMN IF EXISTS return_confirm_employee_required,
  DROP COLUMN IF EXISTS return_recorded_by,
  DROP COLUMN IF EXISTS return_recorded_at,
  DROP COLUMN IF EXISTS return_recorded_date,
  DROP COLUMN IF EXISTS return_report_at,
  DROP COLUMN IF EXISTS return_report;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));

```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri selectRequest dan mapper database Store untuk memuat field kepulangan

Perbarui konstanta selectRequest di Store untuk menyertakan seluruh kolom baru yang berkaitan dengan kepulangan kerja (return_report, return_report_at, return_recorded_date, return_recorded_at, return_recorded_by, return_confirm_employee_required, return_confirm_manager_required, employee_confirmed_at, manager_confirmed_at, manager_confirmed_by, completed_at). Perbarui fungsi pemindaian baris (scan) di Store agar menyalin nilai kolom tersebut ke domain LeaveRequest.

- Kueri selectRequest mengambil seluruh field kepulangan kerja dan membaca nilainya tanpa error scanning pgx.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.return_report, ''), r.return_report_at, r.return_recorded_date, r.return_recorded_at,
       COALESCE(r.return_recorded_by, ''), r.return_confirm_employee_required, r.return_confirm_manager_required,
       r.employee_confirmed_at, r.manager_confirmed_at, COALESCE(r.manager_confirmed_by, ''), r.completed_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

```

## S4 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Tambahkan method persistensi untuk update kepulangan cuti pada Store

Tambahkan method pada Store (misal UpdateReturnReport, RecordReturnPresence, ConfirmReturnEmployee, ConfirmReturnManager, CompleteLeave) yang mengeksekusi update baris leave_requests serta mencatat event terkait ke leave_events dalam satu transaksi pgx (menggunakan tx.BeginFunc).

- Data status dan field kepulangan berhasil diperbarui pada leave_requests.
- Record baru berhasil dituliskan ke tabel leave_events dalam satu transaksi.

```go
func (s Store) Update(ctx context.Context, req domain.LeaveRequest, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, return_report = $3, return_report_at = $4, return_recorded_date = $5,
    return_recorded_at = $6, return_recorded_by = NULLIF($7, ''),
    return_confirm_employee_required = $8, return_confirm_manager_required = $9,
    employee_confirmed_at = $10, manager_confirmed_at = $11, manager_confirmed_by = NULLIF($12, ''),
    completed_at = $13
WHERE id = $1::uuid`, req.ID, req.Status, req.ReturnReport, req.ReturnReportAt, req.ReturnRecordedDate,
			req.ReturnRecordedAt, req.ReturnRecordedBy, req.ReturnConfirmEmployeeRequired,
			req.ReturnConfirmManagerRequired, req.EmployeeConfirmedAt, req.ManagerConfirmedAt,
			req.ManagerConfirmedBy, req.CompletedAt)
		if err != nil {
			return err
		}
		return event(ctx, tx, req.ID, actorID, trace, req.Status, req)
	})
}

```

## S5 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui domain LeaveRequest, konstanta role, status, dan method alur kepulangan

Tambahkan RoleHRD = "hrd", StatusCompleted = "COMPLETED", serta TraceReturnReport, TraceReturnPresence, TraceConfirmEmployee, TraceConfirmManager ke domain constants. Tambahkan kolom kepulangan ke struct LeaveRequest (ReturnReport, ReturnReportAt, ReturnRecordedDate, ReturnRecordedAt, ReturnRecordedBy, ReturnConfirmEmployeeRequired, ReturnConfirmManagerRequired, EmployeeConfirmedAt, ManagerConfirmedAt, ManagerConfirmedBy, CompletedAt). Modifikasi Decide atau fungsi persetujuan untuk menerima opsi konfirmasi bagi cuti <= 5 hari (harus memilih minimal satu konfirmasi). Tambahkan fungsi/metode domain: SubmitReturnReport (LV-036: hanya RoleEmployee, hanya bisa dikirim mulai hari setelah end_date, max 500 karakter, memeriksa kelengkapan untuk transisi ke StatusCompleted jika > 5 hari dan kehadiran sudah dicatat), RecordReturnPresence (LV-037: hanya RoleHRD, mencatat tanggal kehadiran kembali, memeriksa kelengkapan untuk transisi ke StatusCompleted jika > 5 hari dan laporan sudah diserahkan), ConfirmReturnEmployee (LV-038: hanya RoleEmployee pemilik cuti, jika cuti <= 5 hari dan required, periksa penyelesaian), ConfirmReturnManager (LV-039: hanya RoleManager, jika cuti <= 5 hari dan required, periksa penyelesaian).

- LeaveRequest memiliki field pelaporan dan konfirmasi kepulangan sesuai skema migrasi.
- RoleHRD dan StatusCompleted didefinisikan.
- SubmitReturnReport menolak jika dikirim sebelum hari setelah tanggal selesai cuti atau karakter > 500.
- Status berubah menjadi COMPLETED saat seluruh prasyarat gateway terpenuhi.

```go
const (
	RoleHRD = "hrd"
	StatusCompleted = "COMPLETED"
	TraceReturnReport = "return_report"
	TraceReturnPresence = "return_presence"
	TraceConfirmEmployee = "confirm_employee"
	TraceConfirmManager = "confirm_manager"
)

func (r LeaveRequest) SubmitReturnReport(actor Employee, report string, now time.Time) (LeaveRequest, error) {
	if actor.Role != RoleEmployee || actor.ID != r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusApproved {
		return LeaveRequest{}, ErrInvalidStatus
	}
	if now.Before(r.EndDate.AddDate(0, 0, 1)) {
		return LeaveRequest{}, ErrReportTooEarly
	}
	report = strings.TrimSpace(report)
	if len([]rune(report)) == 0 || len([]rune(report)) > 500 {
		return LeaveRequest{}, ErrInvalidReportLength
	}
	r.ReturnReport = report
	r.ReturnReportAt = &now
	if r.Days > 5 && r.ReturnRecordedDate != nil {
		r.Status = StatusCompleted
		r.CompletedAt = &now
	}
	return r, nil
}
```

## S6 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui Service dengan usecase kepulangan LV-036, LV-037, LV-038, LV-039 dan persetujuan opsi kepulangan

Perbarui interface Store pada Service untuk menyediakan method Update(ctx, req, actorID, trace). Perbarui method Review untuk menerima opsi konfirmasi jika menyetujui cuti <= 5 hari (memvalidasi minimal satu opsi dipilih antara konfirmasi karyawan dan/atau konfirmasi atasan). Tambahkan method usecase baru pada Service: SubmitReturnReport (LV-036), RecordReturnPresence (LV-037), ConfirmReturnEmployee (LV-038), dan ConfirmReturnManager (LV-039) yang mengambil request dari Store, memanggil validasi domain, dan menyimpannya melalui Store.Update.

- Service memiliki method SubmitReturnReport, RecordReturnPresence, ConfirmReturnEmployee, dan ConfirmReturnManager.
- Method Review mendukung penentuan return_confirm_employee_required dan return_confirm_manager_required saat status APPROVED.
- Store.Update dipanggil dengan trace yang sesuai untuk audit trail di leave_events.

```go
func (s Service) SubmitReturnReport(ctx context.Context, actorID, requestID, report string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := req.SubmitReturnReport(actor, report, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.Update(ctx, updated, actor.ID, domain.TraceReturnReport); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}

func (s Service) RecordReturnPresence(ctx context.Context, actorID, requestID string, returnDate string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	d, err := time.Parse(time.DateOnly, returnDate)
	if err != nil {
		return domain.LeaveRequest{}, ErrBadDate
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := req.RecordReturnPresence(actor, d, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.Update(ctx, updated, actor.ID, domain.TraceReturnPresence); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

## S7 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP baru untuk alur kepulangan kerja

Daftarkan rute baru di Handler.Register(): POST /api/v1/leave-requests/{id}/return-report (LV-036), POST /api/v1/leave-requests/{id}/record-presence (LV-037), POST /api/v1/leave-requests/{id}/confirm-return/employee (LV-038), dan POST /api/v1/leave-requests/{id}/confirm-return/manager (LV-039). Perbarui handler approve untuk membaca payload konfirmasi kepulangan bagi cuti <= 5 hari. Buat method handler masing-masing rute untuk membaca context actor, mendecode body request, memanggil service usecase, dan mengembalikan respon JSON.

- Endpoint POST /api/v1/leave-requests/{id}/return-report mengembalikan 200 OK dengan data permintaan cuti yang diperbarui.
- Endpoint POST /api/v1/leave-requests/{id}/record-presence mengembalikan 200 OK dan menolak input non-HRD.
- Endpoint konfirmasi LV-038 dan LV-039 dapat dipanggil oleh karyawan dan atasan.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.returnReport)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/record-presence", h.recordPresence)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return/employee", h.confirmEmployee)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return/manager", h.confirmManager)
}

type returnReportInput struct { Report string `json:"report"` }

func (h Handler) returnReport(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in returnReportInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.SubmitReturnReport(r.Context(), actor(r), id, in.Report)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S8 [api] MODIFY frontend/lib/api.ts · api

Tambahkan method klien API frontend untuk alur kepulangan

Perbarui tipe LeaveRequest dan tambahkan tipe ReturnReportInput, RecordPresenceInput, serta ApproveInput (jika menyertakan flag konfirmasi). Tambahkan fungsi klien: submitReturnReport(actorId, requestId, report), recordReturnPresence(actorId, requestId, returnDate), confirmReturnEmployee(actorId, requestId), dan confirmReturnManager(actorId, requestId).

- Fungsi submitReturnReport, recordReturnPresence, confirmReturnEmployee, dan confirmReturnManager tersedia di api.ts.
- Tipe LeaveRequest mencakup status COMPLETED dan kolom data kepulangan.

```ts
export function submitReturnReport(actorId: string, id: string, report: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/return-report`, actorId, {
    method: "POST",
    body: JSON.stringify({ report }),
  });
}

export function recordReturnPresence(actorId: string, id: string, returnDate: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/record-presence`, actorId, {
    method: "POST",
    body: JSON.stringify({ return_date: returnDate }),
  });
}

export function confirmReturnEmployee(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/confirm-return/employee`, actorId, { method: "POST" });
}

export function confirmReturnManager(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/confirm-return/manager`, actorId, { method: "POST" });
}
```

## S9 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Perbarui pemetaan label status dengan status COMPLETED

Tambahkan entri untuk status COMPLETED pada STATUS_LABEL menjadi 'Selesai'. Ini memastikan status permintaan cuti yang sudah menyelesaikan seluruh alur kepulangan kerja ditampilkan dengan label yang tepat.

- STATUS_LABEL['COMPLETED'] bernilai 'Selesai'
- Komponen UI yang memformat status dapat menampilkan status COMPLETED tanpa error tipe TypeScript

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  COMPLETED: "Selesai",
};
```

## S10 [style] MODIFY frontend/features/leave/leave.css · .leave-status--completed

Tambahkan class CSS status completed dan elemen alur kepulangan

Tambahkan styling untuk .leave-status--completed dengan warna aksen selesai (misalnya biru atau abu tua kontras). Tambahkan juga styling untuk checkbox pilihan konfirmasi (.leave-confirm-options, .leave-checkbox), aksi kepulangan (.leave-return-actions), serta form kehadiran HRD.

- Elemen dengan class .leave-status--completed memiliki tampilan visual yang sesuai dan terbaca jelas
- Elemen .leave-checkbox mensejajarkan checkbox dan teks label secara rapi

```css
.leave-status--completed {
  color: #1a4f7a;
  background: #e2f0fb;
}

.leave-confirm-options {
  display: grid;
  gap: 8px;
  margin-top: 6px;
}

.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
}

.leave-checkbox input[type="checkbox"] {
  width: auto;
}

.leave-return-section {
  display: grid;
  gap: 16px;
  margin-top: 24px;
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambahkan pilihan konfirmasi kepulangan pada persetujuan atasan untuk cuti <= 5 hari

Pada ReviewItem, periksa apakah cuti memiliki r.days <= 5. Jika ya, tampilkan checkbox untuk memilih apakah kepulangan dikonfirmasi oleh Karyawan (returnConfirmEmployee), Atasan (returnConfirmManager), atau keduanya (inclusive gateway GW-LV-KONFIRMASI-SPLIT). Berikan validasi bahwa minimal satu opsi harus dipilih saat atasan menekan Approve. Teruskan opsi ini ke pemanggilan approveLeaveRequest.

- Untuk pengajuan cuti <= 5 hari, checkbox konfirmasi Karyawan dan Atasan muncul
- Jika atasan menyetujui tanpa mencentang salah satu dari kedua opsi, sistem menampilkan pesan error dan membatalkan pengiriman
- Untuk pengajuan cuti > 5 hari, checkbox opsi konfirmasi kepulangan tidak ditampilkan

```tsx
const [reqEmployee, setReqEmployee] = useState(false);
const [reqManager, setReqManager] = useState(false);

// saat decide("approve"):
if (request.days <= 5 && !reqEmployee && !reqManager) {
  setError("Pilih minimal satu pihak untuk mengonfirmasi kepulangan.");
  return;
}
// panggil approveLeaveRequest(actorId, request.id, { requireEmployee: reqEmployee, requireManager: reqManager })

{request.days <= 5 && (
  <div className="leave-confirm-options">
    <p className="leave-muted">Pihak konfirmasi kepulangan (min. 1):</p>
    <label className="leave-checkbox">
      <input type="checkbox" checked={reqEmployee} onChange={(e) => setReqEmployee(e.target.checked)} />
      Karyawan
    </label>
    <label className="leave-checkbox">
      <input type="checkbox" checked={reqManager} onChange={(e) => setReqManager(e.target.checked)} />
      Atasan
    </label>
  </div>
)}
```

## S12 [ui] CREATE frontend/features/leave/leave-return-panel.tsx · LeaveReturnPanel

Buat komponen panel alur kepulangan kerja untuk karyawan, HRD, dan atasan

Buat komponen LeaveReturnPanel untuk menangani task kepulangan kerja: LV-036 (karyawan menyerahkan laporan kembali kerja <= 500 karakter mulai hari setelah end_date untuk cuti > 5 hari), LV-037 (HRD mencatat tanggal kehadiran kembali untuk cuti > 5 hari), LV-038 (karyawan mengonfirmasi kembali bekerja untuk cuti <= 5 hari jika diwajibkan), dan LV-039 (atasan mengonfirmasi kehadiran karyawan untuk cuti <= 5 hari jika diwajibkan). Komponen memanggil method submitReturnReport, recordReturnPresence, confirmReturnEmployee, atau confirmReturnManager sesuai role dan status item.

- Karyawan hanya dapat melihat form kirim laporan kembali kerja (LV-036) jika cuti miliknya > 5 hari dan tanggal saat ini sudah melewati end_date cuti
- Form laporan membatasi panjang teks maksimal 500 karakter
- Pengguna HRD dapat memasukkan tanggal kehadiran kembali (LV-037) untuk cuti > 5 hari
- Karyawan dan atasan melihat tombol konfirmasi kembali bekerja sesuai pembagian task LV-038 dan LV-039 jika diwajibkan pada cuti <= 5 hari

```tsx
import { useState } from "react";
import { Employee, LeaveRequest, submitReturnReport, recordReturnPresence, confirmReturnEmployee, confirmReturnManager } from "@/lib/api";

interface LeaveReturnPanelProps {
  actor: Employee;
  requests: LeaveRequest[];
  onUpdated: (req: LeaveRequest) => void;
}

export function LeaveReturnPanel({ actor, requests, onUpdated }: LeaveReturnPanelProps) {
  const pendingReturns = requests.filter((r) => r.status === "APPROVED");
  if (pendingReturns.length === 0) return null;

  return (
    <section className="leave-card leave-return-section" aria-labelledby="return-tasks-title">
      <h2 id="return-tasks-title">Tugas Kepulangan Kerja</h2>
      <ul className="leave-review">
        {pendingReturns.map((r) => (
          <ReturnItem key={r.id} actor={actor} request={r} onUpdated={onUpdated} />
        ))}
      </ul>
    </section>
  );
}
```

## S13 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveReturnPanel dan dukungan role HRD pada LeaveWorkspace

Perbarui LeaveWorkspace untuk menampilkan LeaveReturnPanel di bawah LeaveReviewPanel atau daftar pengajuan. Dukung pemilihan role HRD pada dropdown aktor ('Masuk sebagai'). Saat data diperbarui via onUpdated dari LeaveReturnPanel atau onDecided dari LeaveReviewPanel, panggil reload() atau perbarui state requests sehingga daftar dan status selalu mutakhir.

- Dropdown pemilih aktor menampilkan opsi karyawan dengan peran 'hrd'
- Komponen LeaveReturnPanel ditampilkan ketika aktor aktif terpilih
- Setelah aksi kepulangan dikirim, daftar pengajuan dimuat ulang dengan status terbaru

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
const hrd = actor?.role === "hrd";

// Pada JSX kembalian:
{manager && (
  <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
)}
{actor && (
  <LeaveReturnPanel actor={actor} requests={requests} onUpdated={reload} />
)}
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · Update

Tambahkan method Update dan user HRD pada leavetest.Store

Perbarui leavetest.NewStore agar menyertakan karyawan berstatus HRD (misalnya e-maya dengan nama Maya dan Role RoleHRD). Implementasikan method Update(ctx context.Context, r domain.LeaveRequest, actorID, trace string) error pada struct leavetest.Store untuk mengupdate item pada s.Saved dan menambahkan Event{RequestID: r.ID, Trace: trace} ke log, sehingga kompatibel dengan interface Store di application/service.go.

- Store in-memory menyediakan e-maya dengan domain.RoleHRD
- Store.Update memperbarui instance LeaveRequest pada s.Saved dan merekam Event dengan Trace yang sesuai ke s.Log

```go
func NewStore() *Store {
	return &Store{
		People: map[string]domain.Employee{
			"e-rina":  {ID: "e-rina", Name: "Rina", Role: domain.RoleEmployee},
			"e-dimas": {ID: "e-dimas", Name: "Dimas", Role: domain.RoleEmployee},
			"e-budi":  {ID: "e-budi", Name: "Budi", Role: domain.RoleManager},
			"e-maya":  {ID: "e-maya", Name: "Maya", Role: domain.RoleHRD},
		},
		Saved: map[string]domain.LeaveRequest{},
	}
}

func (s *Store) Update(_ context.Context, r domain.LeaveRequest, _ string, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

## S15 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestReturnWorkflow

Uji aturan domain alur kepulangan kerja (LV-036, LV-037, LV-038, LV-039)

Tambahkan unit test untuk method domain baru: SubmitReturnReport (memastikan batas <= 500 karakter, hanya bisa dikirim mulai hari setelah end_date, hanya oleh pemilik pengajuan cuti, dan jika cuti > 5 hari serta kehadiran HRD sudah tercatat, status berubah jadi COMPLETED), RecordReturnPresence (hanya role HRD, transisi ke COMPLETED jika cuti > 5 hari dan laporan kembali sudah ada), serta alur konfirmasi <= 5 hari (memastikan atasan memilih minimal 1 opsi konfirmasi saat menyetujui, konfirmasi karyawan LV-038, konfirmasi atasan LV-039, serta transisi ke COMPLETED saat semua yang diwajibkan telah terkonfirmasi).

- SubmitReturnReport menolak pengiriman sebelum hari setelah end_date dengan ErrReportTooEarly
- SubmitReturnReport menolak teks lebih dari 500 karakter dengan ErrInvalidReportLength
- RecordReturnPresence menolak pemanggilan oleh selain RoleHRD dengan ErrForbidden
- LeaveRequest dengan Days > 5 berubah menjadi StatusCompleted ketika kedua userTask LV-036 dan LV-037 selesai
- LeaveRequest dengan Days <= 5 berubah menjadi StatusCompleted ketika seluruh pihak yang diwajibkan telah mengonfirmasi

```go
func TestSubmitReturnReportRules(t *testing.T) {
	now := time.Date(2026, 11, 20, 9, 0, 0, 0, time.UTC)
	req, _ := NewRequest(rina, day(10), day(18), "Cuti panjang", now)
	req.Status = StatusApproved

	// Terlalu awal (sebelum H+1 end date)
	_, err := req.SubmitReturnReport(rina, "Laporan selesai", time.Date(2026, 11, 18, 10, 0, 0, 0, time.UTC))
	if !errors.Is(err, ErrReportTooEarly) {
		t.Fatalf("want ErrReportTooEarly, got %v", err)
	}

	// Lebih dari 500 karakter
	longReport := string(make([]rune, 501))
	_, err = req.SubmitReturnReport(rina, longReport, now)
	if !errors.Is(err, ErrInvalidReportLength) {
		t.Fatalf("want ErrInvalidReportLength, got %v", err)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/application/service_test.go · TestReturnWorkflowServices

Uji service usecase alur kepulangan kerja dan audit trace event

Tambahkan unit test di application/service_test.go yang memverifikasi method SubmitReturnReport, RecordReturnPresence, ConfirmReturnEmployee, dan ConfirmReturnManager. Pastikan usecase memanggil Store.Update dan menghasilkan log trace domain.TraceReturnReport, domain.TraceReturnPresence, domain.TraceConfirmEmployee, dan domain.TraceConfirmManager ke store.

- svc.SubmitReturnReport berhasil mengupdate data dan merekam domain.TraceReturnReport di log store
- svc.RecordReturnPresence berhasil dijalankan oleh e-maya dan merekam domain.TraceReturnPresence
- Status cuti > 5 hari berganti ke StatusCompleted setelah laporan dan presensi dicatat

```go
func TestServiceReturnWorkflow(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Siapkan data pengajuan disetujui 7 hari
	req, _ := store.Create(context.Background(), domain.LeaveRequest{
		EmployeeID: "e-rina", Days: 7, Status: domain.StatusApproved,
		EndDate: time.Date(2026, 11, 15, 0, 0, 0, 0, time.UTC),
	}, domain.TraceApprove)

	// e-rina submit return report
	updated, err := svc.SubmitReturnReport(context.Background(), "e-rina", req.ID, "Laporan kembali")
	if err != nil || updated.ReturnReport != "Laporan kembali" {
		t.Fatalf("submit return report: %v, %+v", err, updated)
	}

	// e-maya (HRD) record return presence
	completed, err := svc.RecordReturnPresence(context.Background(), "e-maya", req.ID, "2026-11-16")
	if err != nil || completed.Status != domain.StatusCompleted {
		t.Fatalf("record presence: %v, status=%s", err, completed.Status)
	}
}
```

## S17 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestReturnWorkflowEndpoints

Uji endpoint HTTP untuk alur kepulangan kerja

Tambahkan test integrasi handler HTTP untuk rute-rute baru: POST /api/v1/leave-requests/{id}/return-report, POST /api/v1/leave-requests/{id}/record-presence, POST /api/v1/leave-requests/{id}/confirm-return/employee, dan POST /api/v1/leave-requests/{id}/confirm-return/manager. Verifikasi respon status HTTP 200 OK serta payload data yang diperbarui.

- POST /api/v1/leave-requests/{id}/return-report merespons HTTP 200 dan mengembalikan atribut returnReport
- POST /api/v1/leave-requests/{id}/record-presence dengan aktor HRD merespons HTTP 200
- POST /api/v1/leave-requests/{id}/confirm-return/employee dan /manager merespons HTTP 200

```go
func TestReturnReportEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// Buat request cuti yang sudah approved
	req, _ := store.Create(context.Background(), domain.LeaveRequest{
		EmployeeID: "e-rina", Days: 6, Status: domain.StatusApproved,
		EndDate: time.Date(2026, 11, 8, 0, 0, 0, 0, time.UTC),
	}, domain.TraceApprove)

	body := `{"report":"Kembali bekerja dalam keadaan sehat"}`
	code, out := call(t, h, "POST", "/api/v1/leave-requests/"+req.ID+"/return-report", "e-rina", body)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d: %v", code, out)
	}
	data := out["data"].(map[string]any)
	if data["returnReport"] != "Kembali bekerja dalam keadaan sehat" {
		t.Fatalf("unexpected report response: %v", data)
	}
}
```

## S18 [test] CREATE frontend/features/leave/leave-return-panel.test.tsx

Buat unit test komponen LeaveReturnPanel

Tulis rangkaian pengujian komponen untuk LeaveReturnPanel menggunakan React Testing Library dan Vitest. Uji skenario: 1) Form penyerahan laporan kembali kerja (LV-036) hanya muncul untuk karyawan pemilik dan memanggil submitReturnReport; 2) Input pencatatan kehadiran HRD (LV-037) hanya muncul jika aktor berperan HRD dan memanggil recordReturnPresence; 3) Tombol konfirmasi kepulangan (LV-038 & LV-039) muncul jika diwajibkan untuk cuti <= 5 hari sesuai peran karyawan atau atasan.

- LeaveReturnPanel memvalidasi role karyawan untuk penyerahan laporan kembali kerja (LV-036)
- LeaveReturnPanel memvalidasi role HRD untuk pencatatan kehadiran (LV-037) dan memanggil recordReturnPresence
- LeaveReturnPanel menampilkan tombol konfirmasi kembali bagi karyawan dan atasan pada cuti <= 5 hari

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnPanel } from "./leave-return-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnPanel", () => {
  it("allows HRD to record return presence for > 5 days leave", async () => {
    const recordSpy = vi.spyOn(api, "recordReturnPresence").mockResolvedValue({} as any);
    const onUpdated = vi.fn();
    const hrdActor: api.Employee = { id: "e-maya", name: "Maya", role: "hrd" };
    const req: api.LeaveRequest = {
      id: "r1", employeeId: "e-rina", employeeName: "Rina", days: 6,
      status: "APPROVED", startDate: "2026-11-10", endDate: "2026-11-16",
      reason: "Liburan", createdAt: "2026-11-01",
    };

    render(<LeaveReturnPanel actor={hrdActor} requests={[req]} onUpdated={onUpdated} />);
    await userEvent.type(screen.getByLabelText(/Tanggal Kehadiran Kembali/i), "2026-11-17");
    await userEvent.click(screen.getByRole("button", { name: /Catat Kehadiran/i }));

    expect(recordSpy).toHaveBeenCalledWith("e-maya", "r1", "2026-11-17");
  });
});
```

## Risiko

- BPMN tidak mendefinisikan secara eksplisit status промежуточный (intermediate status) saat cuti disetujui namun menunggu konfirmasi kepulangan sebelum mencapai status selesai (completed).
- Apakah ada batas waktu maksimal pengumpulan laporan kembali kerja atau pencatatan kehadiran oleh HRD setelah tanggal cuti berakhir?
- Apakah atasan yang mengonfirmasi kehadiran karyawan pada LV-039 harus atasan yang sama yang menyetujui pengajuan cuti, atau manajer mana pun?
- Apakah karyawan dapat mengirim laporan kembali kerja (LV-036) jika kehadiran belum dicatat oleh HRD (LV-037), atau sebaliknya? Dalam implementasi paralel gateway ini, keduanya dapat dikerjakan tanpa ketergantungan urutan.
- BPMN mencatat bahwa cuti yang disetujui baru selesai setelah kepulangan tercatat. Perlu dipastikan apakah pengingat atau batasan waktu keterlambatan konfirmasi kepulangan perlu ditampilkan di antarmuka jika karyawan tidak segera melapor.
- Format tanggal kembalinya karyawan di task LV-037 apakah memerlukan validasi jam kerja atau hanya nilai tanggal (YYYY-MM-DD); saat ini diimplementasikan sebagai format tanggal (DateOnly).
- BPMN tidak mendefinisikan batas waktu toleransi pelaporan kembali kerja bagi karyawan jika melebihi batas waktu tertentu setelah cuti berakhir.
