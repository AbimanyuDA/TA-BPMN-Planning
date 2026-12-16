# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_return_from_leave.up.sql

Migrasi skema database untuk alur konfirmasi dan laporan kembali kerja

Menambahkan peran 'hr' ke tabel employees, memperbarui batasan status pada leave_requests dengan status baru 'COMPLETED', serta menambahkan kolom-kolom baru pada leave_requests untuk menangani alur kembali kerja: return_confirm_by (opsi 'employee', 'manager', 'both' untuk cuti <= 5 hari), report_summary (laporan kembali kerja karyawan untuk cuti > 5 hari, maksimal 500 karakter), return_date (tanggal kembali kerja yang dicatat oleh HRD), employee_confirmed_at (waktu konfirmasi kembali oleh karyawan), manager_confirmed_at (waktu konfirmasi kehadiran oleh atasan), dan completed_at (waktu cuti selesai secara keseluruhan).

- Migrasi 000003_return_from_leave.up.sql dapat dieksekusi tanpa error pada PostgreSQL.
- Role 'hr' dapat disimpan ke dalam tabel employees.
- Status 'COMPLETED' diizinkan di tabel leave_requests.
- Kolom return_confirm_by, report_summary, return_date, employee_confirmed_at, manager_confirmed_at, dan completed_at tersedia di tabel leave_requests.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hr'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'COMPLETED'));

ALTER TABLE leave_requests
    ADD COLUMN return_confirm_by TEXT CHECK (return_confirm_by IN ('employee', 'manager', 'both')),
    ADD COLUMN report_summary TEXT CHECK (report_summary IS NULL OR char_length(report_summary) <= 500),
    ADD COLUMN return_date DATE,
    ADD COLUMN employee_confirmed_at TIMESTAMPTZ,
    ADD COLUMN manager_confirmed_at TIMESTAMPTZ,
    ADD COLUMN completed_at TIMESTAMPTZ;

```

## S2 [db] CREATE backend/migrations/000003_return_from_leave.down.sql

Migrasi rollback untuk alur konfirmasi dan laporan kembali kerja

Menghapus kolom tambahan pada tabel leave_requests, mengembalikan batasan CHECK status ke SUBMITTED, APPROVED, REJECTED, dan mengembalikan batasan CHECK role employees ke employee dan manager.

- Migrasi 000003_return_from_leave.down.sql dapat dieksekusi dan mengembalikan skema leave_requests dan employees ke kondisi sebelum migrasi 000003.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS completed_at,
    DROP COLUMN IF EXISTS manager_confirmed_at,
    DROP COLUMN IF EXISTS employee_confirmed_at,
    DROP COLUMN IF EXISTS return_date,
    DROP COLUMN IF EXISTS report_summary,
    DROP COLUMN IF EXISTS return_confirm_by;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));

```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL dan fungsi adapter PostgreSQL untuk mendukung alur kembali kerja

Memperbarui konstanta kueri selectRequest untuk membaca field baru (return_confirm_by, report_summary, return_date, employee_confirmed_at, manager_confirmed_at, completed_at). Menambahkan fungsi SaveReturnReport (LV-036), RecordReturnAttendance (LV-037), ConfirmReturnEmployee (LV-038), dan ConfirmReturnManager (LV-039) atau fungsi pembaruan status pengembalian cuti yang mencatat event di tabel leave_events dalam transaksi database.

- Kueri selectRequest mengambil seluruh kolom baru tanpa error pemindaian (scan error).
- Setiap aksi pengembalian cuti memperbarui data leave_requests dan mencatat entri ke leave_events dalam satu transaksi database.
- Jika data leave_requests tidak ditemukan, Store mengembalikan domain.ErrNotFound atau domain.ErrConflict.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.return_confirm_by, ''), COALESCE(r.report_summary, ''), r.return_date,
       r.employee_confirmed_at, r.manager_confirmed_at, r.completed_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) UpdateReturnFlow(ctx context.Context, req domain.LeaveRequest, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, return_confirm_by = $3, report_summary = $4, return_date = $5,
    employee_confirmed_at = $6, manager_confirmed_at = $7, completed_at = $8
WHERE id::text = $1`, req.ID, req.Status, req.ReturnConfirmBy, req.ReportSummary, req.ReturnDate,
			req.EmployeeConfirmedAt, req.ManagerConfirmedAt, req.CompletedAt)
		if err != nil {
			return fmt.Errorf("update return flow: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrNotFound
		}
		return event(ctx, tx, req.ID, actorID, trace, req.Status, req)
	})
}

```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model LeaveRequest, konstanta trace, dan method domain untuk alur penyelesaian cuti

Menambahkan RoleHR ('hr') dan StatusCompleted ('COMPLETED'), serta field ReturnConfirmBy, ReportSummary, ReturnDate, EmployeeConfirmedAt, ManagerConfirmedAt, CompletedAt ke struct LeaveRequest. Memperbarui Decide untuk menerima returnConfirmBy jika durasi cuti <= 5 hari dan menyetujui. Menambahkan fungsi-fungsi domain: SubmitReturnReport (LV-036), RecordReturnAttendance (LV-037), ConfirmReturnEmployee (LV-038), dan ConfirmReturnManager (LV-039). Menambahkan logika transisi ke StatusCompleted jika semua syarat terpenuhi (untuk > 5 hari: report_summary ada dan return_date ada; untuk <= 5 hari: sesuai return_confirm_by).

- LeaveRequest memiliki field return_confirm_by, report_summary, return_date, employee_confirmed_at, manager_confirmed_at, dan completed_at.
- RoleHR ('hr') dan StatusCompleted ('COMPLETED') didefinisikan.
- Method domain memvalidasi batas 500 karakter untuk laporan kerja dan tanggal kirim setelah tanggal selesai cuti.
- Status berubah menjadi COMPLETED saat semua konfirmasi/laporan yang dipersyaratkan terpenuhi.

```go
const (
	RoleHR = "hr"
	StatusCompleted = "COMPLETED"
	TraceReturnReport = "LV-036"
	TraceRecordAttendance = "LV-037"
	TraceConfirmReturnEmployee = "LV-038"
	TraceConfirmReturnManager = "LV-039"
)

func (r LeaveRequest) CheckCompleted(now time.Time) (LeaveRequest, bool) {
	if r.Days > 5 {
		if r.ReportSummary != "" && !r.ReturnDate.IsZero() {
			r.Status = StatusCompleted
			r.CompletedAt = &now
			return r, true
		}
	} else {
		employeeDone := r.EmployeeConfirmedAt != nil
		managerDone := r.ManagerConfirmedAt != nil
		if (r.ReturnConfirmBy == "employee" && employeeDone) ||
			(r.ReturnConfirmBy == "manager" && managerDone) ||
			(r.ReturnConfirmBy == "both" && employeeDone && managerDone) {
			r.Status = StatusCompleted
			r.CompletedAt = &now
			return r, true
		}
	}
	return r, false
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui Service dengan method use case alur pengembalian/selesai cuti

Perbarui method Review (LV-002) untuk menerima returnConfirmBy jika cuti disetujui dan durasi <= 5 hari (memvalidasi pilihan 'employee', 'manager', atau 'both'). Tambahkan method SubmitReturnReport (LV-036), RecordReturnAttendance (LV-037), ConfirmReturnEmployee (LV-038), dan ConfirmReturnManager (LV-039) pada Service yang memeriksa peran aktor, mengambil data request via Store, menjalankan aturan domain, dan menyimpan pembaruan dengan Store.UpdateReturnFlow.

- Review menyetujui pengajuan <= 5 hari dengan opsi returnConfirmBy yang valid ('employee', 'manager', atau 'both').
- SubmitReturnReport hanya diizinkan untuk pemilik cuti, durasi > 5 hari, dan tanggal saat ini setelah end_date cuti.
- RecordReturnAttendance hanya diizinkan untuk aktor dengan peran 'hr'.
- ConfirmReturnEmployee dan ConfirmReturnManager hanya diizinkan untuk aktor yang berhak sesuai konfigurasi cuti.
- Update tersimpan ke database via UpdateReturnFlow bersama log trace event yang sesuai.

```go
func (s Service) SubmitReturnReport(ctx context.Context, actorID, requestID, summary string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := domain.SubmitReport(req, actor, summary, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.UpdateReturnFlow(ctx, updated, actorID, domain.TraceReturnReport); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambah endpoint HTTP untuk alur kembali kerja dan perbarui review handler

Menambahkan route dan method handler pada Handler:
1. Update approve handler agar menerima JSON body opsional return_confirm_by jika cuti <= 5 hari.
2. POST /api/v1/leave-requests/{id}/report (LV-036)
3. POST /api/v1/leave-requests/{id}/record-attendance (LV-037)
4. POST /api/v1/leave-requests/{id}/confirm-employee (LV-038)
5. POST /api/v1/leave-requests/{id}/confirm-manager (LV-039)

- Endpoint POST /api/v1/leave-requests/{id}/report terdaftar dan memproses laporan kerja (LV-036).
- Endpoint POST /api/v1/leave-requests/{id}/record-attendance terdaftar dan memproses tanggal masuk kembali dari HRD (LV-037).
- Endpoint POST /api/v1/leave-requests/{id}/confirm-employee dan /confirm-manager terdaftar dan memproses konfirmasi kehadiran (LV-038 & LV-039).
- Endpoint approve menerima payload return_confirm_by untuk cuti <= 5 hari.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/report", h.submitReport)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/record-attendance", h.recordAttendance)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-employee", h.confirmEmployee)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-manager", h.confirmManager)

func (h Handler) submitReport(w http.ResponseWriter, r *http.Request) {
	var in struct{ Summary string `json:"summary"` }
	if !decode(w, r, &in) { return }
	res, err := h.Service.SubmitReturnReport(r.Context(), actor(r), r.PathValue("id"), in.Summary)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Perbarui tipe data dan fungsi pemanggil API di frontend/lib/api.ts

Perbarui type LeaveRequest dengan field return_confirm_by, report_summary, return_date, employee_confirmed_at, manager_confirmed_at, dan completed_at. Perbarui fungsi approveLeaveRequest untuk menerima returnConfirmBy opsional. Tambahkan fungsi API baru: submitReturnReport, recordReturnAttendance, confirmReturnEmployee, dan confirmReturnManager.

- Tipe LeaveRequest mencakup field status 'COMPLETED' dan properti alur pengembalian cuti.
- Fungsi submitReturnReport, recordReturnAttendance, confirmReturnEmployee, dan confirmReturnManager diekspor dan memanggil URL serta method HTTP yang sesuai.

```typescript
export function submitReturnReport(actorId: string, id: string, summary: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/report`, actorId, { method: 'POST', body: JSON.stringify({ summary }) });
}
export function recordReturnAttendance(actorId: string, id: string, returnDate: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/record-attendance`, actorId, { method: 'POST', body: JSON.stringify({ return_date: returnDate }) });
}
export function confirmReturnEmployee(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/confirm-employee`, actorId, { method: 'POST' });
}
export function confirmReturnManager(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/confirm-manager`, actorId, { method: 'POST' });
}
```

## S8 [style] MODIFY frontend/app/globals.css

Tambah variabel warna status selesai (completed) pada CSS root

Menambahkan variabel warna CSS `--color-completed` dan `--color-completed-bg` ke `:root` di `frontend/app/globals.css` untuk merepresentasikan visual status cuti COMPLETED.

- Variabel `--color-completed` dan `--color-completed-bg` terdefinisi di `:root`.

```css
  --color-rejected: #9b2c2c;
  --color-rejected-bg: #f8e3e1;
  --color-completed: #1d4ed8;
  --color-completed-bg: #dbeafe;
  --radius: 8px;
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambah style status completed dan komponen form kembali kerja

Menambahkan selektor `.leave-status--completed` serta kelas-kelas styling pendukung untuk formulir laporan kembali kerja dan panel konfirmasi kepulangan (`.leave-return-panel`, `.leave-actions-group`, `.leave-select`).

- Badge `.leave-status--completed` memiliki warna teks `--color-completed` dan latar `--color-completed-bg`.
- Komponen card dan item kembali kerja memiliki margin dan perataan yang rapi.

```css
.leave-status--rejected {
  color: var(--color-rejected);
  background: var(--color-rejected-bg);
}

.leave-status--completed {
  color: var(--color-completed);
  background: var(--color-completed-bg);
}

.leave-return-item {
  display: grid;
  gap: 12px;
  padding-bottom: 20px;
  border-bottom: 1px solid var(--color-line);
}

.leave-return-item:last-child {
  border-bottom: 0;
  padding-bottom: 0;
}
```

## S10 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Tambahkan label status COMPLETED pada kamus STATUS_LABEL

Menambahkan pemetaan nilai `COMPLETED: 'Selesai'` pada objek konstanta `STATUS_LABEL` di `frontend/features/leave/status.ts` agar status baru dapat dirender dengan benar dalam Bahasa Indonesia.

- STATUS_LABEL['COMPLETED'] bernilai 'Selesai'.
- TypeScript tidak melaporkan compile error untuk tipe Record<LeaveStatus, string>.

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  COMPLETED: "Selesai",
};
```

## S11 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui form persetujuan atasan dengan pilihan konfirmasi kembali untuk cuti <= 5 hari

Memperbarui komponen `ReviewItem` untuk menampilkan input pilihan (`return_confirm_by`: 'employee', 'manager', 'both') jika pengajuan cuti yang disetujui memiliki durasi `request.days <= 5`. Menyesuaikan pemanggilan `approveLeaveRequest(actorId, request.id, returnConfirmBy)` sesuai gateway konfirmasi split BPMN (GW-LV-KONFIRMASI-SPLIT).

- Saat pengajuan cuti <= 5 hari, formulir review menampilkan opsi konfirmasi kepulangan ('Karyawan', 'Atasan', 'Keduanya').
- Nilai confirmBy dikirim ke `approveLeaveRequest` ketika tombol Setujui ditekan.

```tsx
  const [confirmBy, setConfirmBy] = useState<"employee" | "manager" | "both">("employee");

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    setBusy(true);
    try {
      const decided =
        decision === "approve"
          ? await approveLeaveRequest(actorId, request.id, request.days <= 5 ? confirmBy : undefined)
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

Buat komponen panel kembali kerja untuk tugas karyawan, HRD, dan atasan

Membuat komponen `LeaveReturnPanel` yang menampilkan daftar tugas kembali kerja yang relevan bagi aktor yang sedang aktif:
1. LV-036: Karyawan menyerahkan laporan kembali kerja (summary maks 500 karakter, hanya jika hari ini setelah end_date dan belum dikirim) untuk cuti > 5 hari.
2. LV-037: Pengguna dengan peran 'hr' mencatat kehadiran kembali (input tanggal masuk) untuk cuti disetujui > 5 hari.
3. LV-038: Karyawan mengonfirmasi kembali bekerja untuk cuti <= 5 hari dengan `return_confirm_by` in ('employee', 'both').
4. LV-039: Atasan mengonfirmasi kehadiran karyawan untuk cuti <= 5 hari dengan `return_confirm_by` in ('manager', 'both').

- Karyawan melihat form input LV-036 bila cuti > 5 hari dan `report_summary` masih kosong.
- HRD melihat input tanggal LV-037 bila cuti > 5 hari dan `return_date` masih kosong.
- Karyawan melihat tombol konfirmasi LV-038 jika cuti <= 5 hari dan `employee_confirmed_at` null.
- Atasan melihat tombol konfirmasi LV-039 jika cuti <= 5 hari dan `manager_confirmed_at` null.
- Memanggil callback onUpdated setelah aksi berhasil dieksekusi.

```tsx
import { useState } from "react";
import { LeaveRequest, submitReturnReport, recordReturnAttendance, confirmReturnEmployee, confirmReturnManager, APIError } from "@/lib/api";

interface LeaveReturnPanelProps {
  actorId: string;
  actorRole: "employee" | "manager" | "hr";
  requests: LeaveRequest[];
  onUpdated: (req: LeaveRequest) => void;
}

export function LeaveReturnPanel({ actorId, actorRole, requests, onUpdated }: LeaveReturnPanelProps) {
  const activeRequests = requests.filter(r => r.status === "APPROVED");
  if (activeRequests.length === 0) return null;

  return (
    <section className="leave-card leave-return-panel" aria-labelledby="return-panel-title">
      <h2 id="return-panel-title">Tindak Lanjut Kembali Kerja</h2>
      <ul className="leave-review">
        {activeRequests.map((req) => (
          <ReturnItem key={req.id} req={req} actorId={actorId} role={actorRole} onUpdated={onUpdated} />
        ))}
      </ul>
    </section>
  );
}
```

## S13 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveReturnPanel dan dukungan peran HRD di LeaveWorkspace

Memperbarui `LeaveWorkspace` untuk mendeteksi peran HRD (`actor?.role === 'hr'`), menyertakan komponen `LeaveReturnPanel`, dan memperbarui daftar permintaan ketika callback `onUpdated` dipicu.

- Pengguna dengan peran HRD dapat dipilih di dropdown aktor.
- `LeaveReturnPanel` ditampilkan di grid workspace.
- Tabel permintaan cuti me-refresh atau memperbarui state lokal setelah tindakan kembali kerja dilakukan.

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const role = actor?.role ?? "employee";
  const isManager = role === "manager";

  const handleUpdated = (updated: LeaveRequest) => {
    setRequests((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
  };

  return (
    <main className="leave-page">
      {/* ... header & forms ... */}
      <div className="leave-grid">
        <div>
          {!isManager && role !== "hr" && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
          {isManager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
          <LeaveReturnPanel actorId={actorId} actorRole={role} requests={requests} onUpdated={handleUpdated} />
        </div>
        <LeaveList title="Daftar Cuti" requests={requests} showEmployee={isManager || role === "hr"} />
      </div>
    </main>
  );
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock Store untuk mendukung update status alur kembali kerja

Perbarui `backend/internal/leave/leavetest/store.go` dengan menambahkan data HR ('e-siti') di `NewStore()` dan mengimplementasikan method `UpdateReturnFlow(ctx context.Context, r domain.LeaveRequest, actorID, trace string) error` agar mock store dapat digunakan pada pengujian service dan handler alur kembali kerja (LV-036, LV-037, LV-038, LV-039).

- Store memiliki employee dengan role 'hr' (e-siti).
- Method UpdateReturnFlow memperbarui data di s.Saved dan menambahkan trace log ke s.Log.

```go
func NewStore() *Store {
	return &Store{
		People: map[string]domain.Employee{
			"e-rina":  {ID: "e-rina", Name: "Rina", Role: domain.RoleEmployee},
			"e-dimas": {ID: "e-dimas", Name: "Dimas", Role: domain.RoleEmployee},
			"e-budi":  {ID: "e-budi", Name: "Budi", Role: domain.RoleManager},
			"e-siti":  {ID: "e-siti", Name: "Siti", Role: domain.RoleHR},
		},
		Saved: map[string]domain.LeaveRequest{},
	}
}

func (s *Store) UpdateReturnFlow(_ context.Context, r domain.LeaveRequest, actorID, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	if _, ok := s.Saved[r.ID]; !ok {
		return domain.ErrNotFound
	}
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

## S15 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestReturnFlowRules

Tambah unit test aturan domain kembali kerja dan transisi status COMPLETED

Menambahkan unit test pada `backend/internal/leave/domain/leave_request_test.go` untuk menguji: (1) LV-036 SubmitReturnReport: karyawan dapat menyerahkan ringkasan maks 500 karakter hanya setelah tanggal selesai cuti, (2) LV-037 RecordReturnAttendance: hanya HRD yang dapat mencatat tanggal kembali kerja, (3) LV-038 & LV-039 Konfirmasi kembali kerja: karyawan/atasan mengonfirmasi sesuai opsi `return_confirm_by`, dan (4) Gateway pengecekan selesai (CheckCompleted): cuti bertransisi ke status COMPLETED jika semua syarat terpenuhi.

- Pengujian memverifikasi validasi waktu penyerahan laporan kembali kerja (hanya setelah end_date).
- Pengujian memverifikasi batas panjang laporan <= 500 karakter.
- Pengujian memverifikasi otorisasi HRD untuk pencatatan kehadiran.
- Pengujian memverifikasi transisi status ke COMPLETED saat kondisi split/join terpenuhi.

```go
func TestSubmitReturnReportRules(t *testing.T) {
	req := domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Days: 6, EndDate: day(19), Status: domain.StatusApproved}
	actorRina := domain.Employee{ID: "e-rina", Role: domain.RoleEmployee}

	// Gagal jika dikirim sebelum hari setelah tanggal selesai cuti
	_, err := domain.SubmitReport(req, actorRina, "Laporan kerja", day(19))
	if err == nil {
		t.Fatal("want error when submitted before end date + 1")
	}

	// Gagal jika ringkasan melebihi 500 karakter
	longText := string(make([]byte, 501))
	_, err = domain.SubmitReport(req, actorRina, longText, day(20))
	if err == nil {
		t.Fatal("want error when report summary > 500 chars")
	}

	// Berhasil jika valid
	updated, err := domain.SubmitReport(req, actorRina, "Ringkasan selesai", day(20))
	if err != nil || updated.ReportSummary != "Ringkasan selesai" {
		t.Fatalf("unexpected result: %+v, %v", updated, err)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/application/service_test.go · TestReturnFlowService

Tambah unit test service untuk alur kembali kerja dan logging trace event

Menambahkan skenario unit test pada `backend/internal/leave/application/service_test.go` untuk menguji pemanggilan `SubmitReturnReport` (LV-036), `RecordReturnAttendance` (LV-037), `ConfirmReturnEmployee` (LV-038), dan `ConfirmReturnManager` (LV-039). Pastikan event trace yang sesuai dicatat ke log store.

- SubmitReturnReport berhasil mencatat event dengan trace 'LV-036'.
- RecordReturnAttendance berhasil mencatat event dengan trace 'LV-037'.
- ConfirmReturnEmployee dan ConfirmReturnManager mencatat trace 'LV-038' dan 'LV-039'.

```go
func TestReturnFlowServiceTraces(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	// Siapkan cuti disetujui > 5 hari
	req := domain.LeaveRequest{ID: "r-long", EmployeeID: "e-rina", Days: 6, EndDate: time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC), Status: domain.StatusApproved}
	store.Saved[req.ID] = req

	// LV-036 Laporan kembali kerja
	_, err := svc.SubmitReturnReport(ctx, "e-rina", req.ID, "Laporan selesai")
	if err != nil {
		t.Fatalf("submit return report: %v", err)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceReturnReport {
		t.Fatalf("want trace %s, got %+v", domain.TraceReturnReport, store.Log)
	}

	// LV-037 Catat kehadiran oleh HR
	_, err = svc.RecordReturnAttendance(ctx, "e-siti", req.ID, "2026-11-20")
	if err != nil {
		t.Fatalf("record attendance: %v", err)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != domain.TraceRecordAttendance {
		t.Fatalf("want trace %s, got %+v", domain.TraceRecordAttendance, store.Log)
	}
}
```

## S17 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestReturnFlowEndpoints

Tambah integration test HTTP handler untuk alur kembali kerja

Menambahkan skenario pengujian pada `backend/internal/leave/adapter/http/handler_test.go` untuk rute POST `/api/v1/leave-requests/{id}/report`, `/record-attendance`, `/confirm-employee`, dan `/confirm-manager`, serta verifikasi payload approval yang memuat opsi `return_confirm_by`.

- Endpoint POST /report mengembalikan 200 OK untuk payload valid dari karyawan yang bersangkutan.
- Endpoint POST /record-attendance mengembalikan 200 OK untuk input tanggal dari pengguna HRD.
- Endpoint POST /confirm-employee dan /confirm-manager mengembalikan 200 OK dan memperbarui status cuti menjadi COMPLETED jika seluruh konfirmasi selesai.

```go
func TestReturnFlowEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	req := domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Days: 3, Status: domain.StatusSubmitted}
	store.Saved[req.ID] = req

	// Approve dengan return_confirm_by
	code, body := call(t, h, "POST", "/api/v1/leave-requests/r1/approve", "e-budi", `{"return_confirm_by":"both"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["return_confirm_by"] != "both" {
		t.Fatalf("approve with confirm_by failed: %d %v", code, body)
	}

	// Confirm employee (LV-038)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/r1/confirm-employee", "e-rina", `{}`)
	if code != http.StatusOK {
		t.Fatalf("confirm-employee failed: %d", code)
	}

	// Confirm manager (LV-039) -> seharusnya menjadi COMPLETED
	code, body = call(t, h, "POST", "/api/v1/leave-requests/r1/confirm-manager", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "COMPLETED" {
		t.Fatalf("confirm-manager completed failed: %d %v", code, body)
	}
}
```

## S18 [test] CREATE frontend/features/leave/leave-return-panel.test.tsx

Buat unit test komponen LeaveReturnPanel

Membuat file unit test baru `frontend/features/leave/leave-return-panel.test.tsx` untuk menguji rendering dan interaksi form kembali kerja: (1) Penyerahan laporan kembali kerja (LV-036) untuk cuti > 5 hari oleh karyawan, (2) Input pencatatan tanggal kehadiran (LV-037) oleh peran HRD, (3) Tombol konfirmasi kehadiran oleh karyawan (LV-038) dan atasan (LV-039) untuk cuti <= 5 hari.

- Form laporan muncul untuk karyawan pada cuti berstatus APPROVED dengan durasi > 5 hari.
- Form pencatatan kehadiran muncul untuk aktor berstatus 'hr' pada cuti berstatus APPROVED dengan durasi > 5 hari.
- Tombol konfirmasi kepulangan muncul untuk cuti <= 5 hari sesuai nilai return_confirm_by.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnPanel } from "./leave-return-panel";

afterEach(() => vi.restoreAllMocks());

const base: api.LeaveRequest = {
  id: "r-long",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-10T00:00:00Z",
  endDate: "2026-11-18T00:00:00Z",
  days: 9,
  reason: "Libur panjang",
  status: "APPROVED",
  createdAt: "2026-11-01T09:00:00Z",
};

describe("LeaveReturnPanel", () => {
  it("renders submit report button for employee on approved leave > 5 days", async () => {
    const submit = vi.spyOn(api, "submitReturnReport").mockResolvedValue({ ...base, report_summary: "Sudah kembali" });
    render(<LeaveReturnPanel actorId="e-rina" actorRole="employee" requests={[base]} onUpdated={vi.fn()} />);
    
    await userEvent.type(screen.getByLabelText(/Laporan Kembali Kerja/i), "Sudah kembali bekerja");
    await userEvent.click(screen.getByRole("button", { name: /Kirim Laporan/i }));
    expect(submit).toHaveBeenCalledWith("e-rina", "r-long", "Sudah kembali bekerja");
  });

  it("renders record attendance date input for HR role", async () => {
    const record = vi.spyOn(api, "recordReturnAttendance").mockResolvedValue({ ...base, return_date: "2026-11-19" });
    render(<LeaveReturnPanel actorId="e-siti" actorRole="hr" requests={[base]} onUpdated={vi.fn()} />);
    
    await userEvent.type(screen.getByLabelText(/Tanggal Masuk Kembali/i), "2026-11-19");
    await userEvent.click(screen.getByRole("button", { name: /Catat Kehadiran/i }));
    expect(record).toHaveBeenCalledWith("e-siti", "r-long", "2026-11-19");
  });
});
```

## S19 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui pengujian LeaveReviewPanel dengan opsi pemilihan konfirmasi kembali

Memperbarui pengujian `frontend/features/leave/leave-review-panel.test.tsx` untuk memverifikasi bahwa saat menyetujui pengajuan cuti dengan durasi <= 5 hari, formulir review menyertakan kontrol pemilihan konfirmasi kembali (pilihan: 'employee', 'manager', 'both') dan meneruskannya ke fungsi `approveLeaveRequest`.

- Pengujian memastikan opsi konfirmasi kepulangan ('employee', 'manager', 'both') dirender untuk permintaan cuti <= 5 hari.
- Pemanggilan fungsi approveLeaveRequest membawa parameter opsi konfirmasi kepulangan yang dipilih.

```tsx
it("approves leave <= 5 days with return confirmation selection", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED", return_confirm_by: "both" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  const select = screen.getByLabelText(/Konfirmasi Kepulangan/i);
  await userEvent.selectOptions(select, "both");
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", "both");
  expect(onDecided).toHaveBeenCalled();
});
```

## Risiko

- BPMN menyebutkan kondisi 'saat menyetujui cuti 5 hari atau kurang, atasan memilih siapa yang mengonfirmasi kepulangan: karyawan, atasan, atau keduanya', tetapi tidak mendefinisikan secara eksplisit nilai default jika atasan tidak memilih salah satu.
- BPMN tidak menjelaskan status transisi eksplisit antara APPROVED dan COMPLETED selama menunggu penyelesaian laporan / konfirmasi (apakah tetap APPROVED atau membutuhkan sub-status pending return).
- Bagaimana penanganan jika cuti <= 5 hari telah disetujui sebelum aturan baru diterapkan dan belum memiliki nilai return_confirm_by?
- Apakah tanggal kembali kerja yang dicatat oleh HRD pada LV-037 harus diverifikasi agar sama atau setelah tanggal mulai kerja kembali yang diharapkan?
- Apakah tanggal saat karyawan dapat mengirimkan laporan kembali kerja (LV-036) dibatasi secara ketat di sisi klien dengan zona waktu lokal pengguna atau zona waktu server UTC?
- Apakah HRD diizinkan untuk mencatat kehadiran kembali (LV-037) sebelum tanggal cuti berakhir atau harus menunggu tanggal selesai?
- Jika zona waktu browser berbeda dari UTC pada tanggal kembali kerja (return_date), perbandingan tanggal untuk validasi pengiriman laporan kembali kerja (LV-036) perlu memastikan konsistensi format tanggal ISO YYYY-MM-DD.
