# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_return_from_leave.up.sql

Buat migrasi skema database untuk alur kembali kerja dan peran HRD

Menambahkan peran 'hrd' pada tabel employees. Menambahkan status 'COMPLETED' pada enum status cuti di CHECK constraint tabel leave_requests. Menambahkan kolom konfirmasi kepulangan dan pelaporan pada leave_requests: return_report (ringkasan kembali kerja maks 500 karakter), return_report_at, hrd_return_date, hrd_recorded_by (referensi employees), hrd_recorded_at, employee_confirmed_at, manager_confirmed_at, manager_confirmed_by (referensi employees), serta return_confirmation_req (kombinasi opsi konfirmasi: EMPLOYEE, MANAGER, BOTH).

- Migrasi 000003_return_from_leave.up.sql berhasil dieksekusi tanpa galat.
- Role 'hrd' diizinkan pada tabel employees.
- Status 'COMPLETED' diizinkan pada tabel leave_requests.
- Kolom return_report, return_report_at, hrd_return_date, hrd_recorded_by, hrd_recorded_at, employee_confirmed_at, manager_confirmed_at, manager_confirmed_by, dan return_confirmation_req tersedia di leave_requests dengan batasan integritas yang tepat.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'COMPLETED'));

ALTER TABLE leave_requests
    ADD COLUMN return_report TEXT CHECK (return_report IS NULL OR char_length(return_report) <= 500),
    ADD COLUMN return_report_at TIMESTAMPTZ,
    ADD COLUMN hrd_return_date DATE,
    ADD COLUMN hrd_recorded_by TEXT REFERENCES employees (id),
    ADD COLUMN hrd_recorded_at TIMESTAMPTZ,
    ADD COLUMN employee_confirmed_at TIMESTAMPTZ,
    ADD COLUMN manager_confirmed_at TIMESTAMPTZ,
    ADD COLUMN manager_confirmed_by TEXT REFERENCES employees (id),
    ADD COLUMN return_confirmation_req TEXT CHECK (return_confirmation_req IS NULL OR return_confirmation_req IN ('EMPLOYEE', 'MANAGER', 'BOTH'));
```

## S2 [db] CREATE backend/migrations/000003_return_from_leave.down.sql

Buat migrasi rollback untuk alur kembali kerja dan peran HRD

Menghapus kolom-kolom baru pada leave_requests dan mengembalikan batasan CHECK pada tabel leave_requests dan employees seperti pada migrasi 000001.

- Migrasi 000003_return_from_leave.down.sql berhasil dijalankan dan mengembalikan struktur skema sesuai kondisi sebelumnya.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS return_report,
    DROP COLUMN IF EXISTS return_report_at,
    DROP COLUMN IF EXISTS hrd_return_date,
    DROP COLUMN IF EXISTS hrd_recorded_by,
    DROP COLUMN IF EXISTS hrd_recorded_at,
    DROP COLUMN IF EXISTS employee_confirmed_at,
    DROP COLUMN IF EXISTS manager_confirmed_at,
    DROP COLUMN IF EXISTS manager_confirmed_by,
    DROP COLUMN IF EXISTS return_confirmation_req;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL selectRequest dan pemetaan database adapter Postgres

Perbarui konstanta selectRequest di adapter Postgres agar menyertakan kolom baru terkait kembali kerja (return_report, return_report_at, hrd_return_date, hrd_recorded_by, hrd_recorded_at, employee_confirmed_at, manager_confirmed_at, manager_confirmed_by, return_confirmation_req) serta tambahkan fungsi pembaruan status kembali kerja ke dalam Store.

- Fungsi kueri pemetaan membaca semua kolom baru tanpa error NULL scan.
- UpdateReturnInfo menyimpan perubahan data kembali kerja dan mencatat leave_event baru dalam satu transaksi.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.return_report, ''), r.return_report_at, r.hrd_return_date,
       COALESCE(r.hrd_recorded_by, ''), r.hrd_recorded_at,
       r.employee_confirmed_at, r.manager_confirmed_at, COALESCE(r.manager_confirmed_by, ''),
       COALESCE(r.return_confirmation_req, '')
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) UpdateReturnInfo(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
UPDATE leave_requests SET
	status = $1, return_report = $2, return_report_at = $3,
	hrd_return_date = $4, hrd_recorded_by = NULLIF($5, ''), hrd_recorded_at = $6,
	employee_confirmed_at = $7, manager_confirmed_at = $8, manager_confirmed_by = NULLIF($9, ''),
	return_confirmation_req = NULLIF($10, '')
WHERE id = $11`, req.Status, req.ReturnReport, req.ReturnReportAt, req.HRDReturnDate, req.HRDRecordedBy,
			req.HRDRecordedAt, req.EmployeeConfirmedAt, req.ManagerConfirmedAt, req.ManagerConfirmedBy,
			req.ReturnConfirmationReq, req.ID)
		if err != nil { return err }
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui entitas domain LeaveRequest, konstanta peran, status, dan method proses penyelesaian cuti

Tambahkan konstanta RoleHRD = 'hrd', StatusCompleted = 'COMPLETED', opsi konfirmasi (ReturnConfirmEmployee, ReturnConfirmManager, ReturnConfirmBoth), dan trace log baru (TraceReturnReport, TraceHRDRecord, TraceConfirmEmployee, TraceConfirmManager). Perbarui struct LeaveRequest dengan field terkait pelaporan kembali dan konfirmasi sesuai skema DB. Tambahkan method domain: SubmitReturnReport (LV-036), RecordHRDReturn (LV-037), ConfirmReturnEmployee (LV-038), dan ConfirmReturnManager (LV-039). Perbarui method Decide (LV-002) agar jika cuti disetujui (StatusApproved) dan lama cuti <= 5 hari, wajib memvalidasi opsi return_confirmation_req (karyawan, atasan, atau keduanya). Evaluasi penyelesaian cuti: untuk cuti > 5 hari, status otomatis menjadi COMPLETED jika laporan (LV-036) dan pencatatan HRD (LV-037) terpenuhi; untuk cuti <= 5 hari, status menjadi COMPLETED jika konfirmasi yang dipersyaratkan terpenuhi.

- LeaveRequest memiliki field baru: ReturnReport, ReturnReportAt, HRDReturnDate, HRDRecordedBy, HRDRecordedAt, EmployeeConfirmedAt, ManagerConfirmedAt, ManagerConfirmedBy, ReturnConfirmationReq.
- RoleHRD dan StatusCompleted didefinisikan dan dikenali.
- SubmitReturnReport menolak laporan > 500 karakter atau yang dikirim sebelum H+1 tanggal selesai cuti.
- RecordHRDReturn hanya dapat dipanggil oleh pengguna dengan peran hrd.
- Cuti berpindah status ke COMPLETED saat seluruh persyaratan kepulangan (sesuai lama cuti >5 hari atau <=5 hari) terpenuhi.

```go
const (
	RoleHRD = "hrd"
	StatusCompleted = "COMPLETED"
	ReturnConfirmEmployee = "EMPLOYEE"
	ReturnConfirmManager  = "MANAGER"
	ReturnConfirmBoth     = "BOTH"
	TraceReturnReport     = "return_report"
	TraceHRDRecord        = "hrd_return_record"
	TraceConfirmEmployee  = "employee_confirm_return"
	TraceConfirmManager   = "manager_confirm_return"
)

func (r LeaveRequest) SubmitReturnReport(actor Employee, report string, now time.Time) (LeaveRequest, error) {
	if actor.Role != RoleEmployee || actor.ID != r.EmployeeID { return r, ErrForbidden }
	if r.Status != StatusApproved || r.Days <= 5 { return r, ErrBadStatus }
	if now.Before(r.EndDate.AddDate(0, 0, 1)) { return r, ErrReportTooEarly }
	report = strings.TrimSpace(report)
	if report == "" || len([]rune(report)) > 500 { return r, ErrInvalidReport }
	r.ReturnReport = report
	r.ReturnReportAt = &now
	if r.HRDRecordedAt != nil { r.Status = StatusCompleted }
	return r, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui Application Service untuk alur approval dengan opsi konfirmasi dan use case kembali kerja

Perbarui DTO ReviewInput dan method Review agar dapat menerima ReturnConfirmationReq ketika menyetujui permohonan dengan durasi <= 5 hari. Tambahkan DTO dan method use case: SubmitReturnReport (LV-036), RecordHRDReturn (LV-037), ConfirmReturnEmployee (LV-038), dan ConfirmReturnManager (LV-039). Setiap method memverifikasi actor melalui s.actor(ctx, actorID), memuat LeaveRequest dari store, mengeksekusi domain logic, dan menyimpan pembaruan melalui Store.UpdateReturnInfo.

- Service memiliki method SubmitReturnReport, RecordHRDReturn, ConfirmReturnEmployee, dan ConfirmReturnManager.
- Method Review mendukung parameter return_confirmation_req untuk approval cuti <= 5 hari.
- Store.UpdateReturnInfo dipanggil dengan trace event yang sesuai saat data kepulangan disimpan.

```go
type ReturnReportInput struct { Report string `json:"report"` }
type HRDReturnInput struct { ReturnDate string `json:"return_date"` }

func (s Service) SubmitReturnReport(ctx context.Context, actorID, id string, in ReturnReportInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, id)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := req.SubmitReturnReport(actor, in.Report, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.UpdateReturnInfo(ctx, updated, domain.TraceReturnReport); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Tambahkan endpoint HTTP API untuk pelaporan dan konfirmasi kembali kerja

Daftarkan rute baru pada mux di Register(): POST /api/v1/leave-requests/{id}/return-report (LV-036), POST /api/v1/leave-requests/{id}/hrd-record (LV-037), POST /api/v1/leave-requests/{id}/confirm-employee (LV-038), dan POST /api/v1/leave-requests/{id}/confirm-manager (LV-039). Buat method handler masing-masing yang membaca aktor dari header X-Actor-Id, mendekode payload (bila ada), memanggil service yang relevan, dan mengembalikan HTTP 200 dengan payload {"data": req} atau memanggil fail(w, r, err).

- Endpoint POST /api/v1/leave-requests/{id}/return-report terdaftar dan memproses laporan kembalinya karyawan.
- Endpoint POST /api/v1/leave-requests/{id}/hrd-record terdaftar dan memproses tanggal kembali dari HRD.
- Endpoint konfirmasi karyawan dan manager terdaftar dan mengembalikan status 200 jika berhasil.
- Request tanpa header X-Actor-Id ditolak dengan status unauthorized/forbidden.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.submitReturnReport)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/hrd-record", h.recordHRDReturn)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-employee", h.confirmReturnEmployee)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-manager", h.confirmReturnManager)

func (h Handler) submitReturnReport(w http.ResponseWriter, r *http.Request) {
	var in application.ReturnReportInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.SubmitReturnReport(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Perbarui tipe data TypeScript dan helper fungsi API klien untuk kembali kerja

Perbarui interface LeaveRequest di lib/api.ts untuk menyertakan field baru: return_report, return_report_at, hrd_return_date, hrd_recorded_by, hrd_recorded_at, employee_confirmed_at, manager_confirmed_at, manager_confirmed_by, return_confirmation_req, serta nilai status 'COMPLETED'. Tambahkan fungsi wrapper API: submitReturnReport, recordHRDReturn, confirmReturnEmployee, dan confirmReturnManager.

- Tipe LeaveRequest di frontend menyertakan semua properti kembali kerja dan status 'COMPLETED'.
- Fungsi submitReturnReport, recordHRDReturn, confirmReturnEmployee, dan confirmReturnManager tersedia dan melakukan pemanggilan HTTP ke endpoint yang benar.

```typescript
export function submitReturnReport(actorId: string, id: string, report: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/return-report`, actorId, {
    method: "POST",
    body: JSON.stringify({ report }),
  });
}

export function recordHRDReturn(actorId: string, id: string, returnDate: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/hrd-record`, actorId, {
    method: "POST",
    body: JSON.stringify({ return_date: returnDate }),
  });
}

export function confirmReturnEmployee(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/confirm-employee`, actorId, { method: "POST" });
}

export function confirmReturnManager(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/confirm-manager`, actorId, { method: "POST" });
}
```

## S8 [style] MODIFY frontend/app/globals.css

Tambahkan variabel warna untuk status COMPLETED

Menambahkan variabel CSS `--color-completed` dan `--color-completed-bg` pada root agar styling status badge 'COMPLETED' (Selesai) selaras dengan palet tema permohonan cuti.

- Variabel CSS --color-completed dan --color-completed-bg tersedia di :root frontend/app/globals.css

```css
      --color-rejected-bg: #f8e3e1;
+      --color-completed: #1a4f7c;
+      --color-completed-bg: #dceaf7;
      --radius: 8px;
```

## S9 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Perbarui label status untuk nilai COMPLETED

Menambahkan entri status COMPLETED dengan label 'Selesai' pada mapping dictionary STATUS_LABEL.

- STATUS_LABEL.COMPLETED menghasilkan string 'Selesai'

```tsx
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  COMPLETED: "Selesai",
};
```

## S10 [style] MODIFY frontend/features/leave/leave.css

Tambahkan kelas styling untuk status completed dan kontrol kembali kerja

Menambahkan styling `.leave-status--completed` serta kelas pembantu untuk form dan tombol aksi pelaporan serta konfirmasi kembali kerja (`.leave-return-section`, `.leave-actions-group`, `.leave-radio-group`).

- Tersedia class .leave-status--completed dengan warna teks dan latar belakang yang sesuai
- Form dan komponen return-panel memiliki padding dan susunan visual teratur

```css
.leave-status--completed {
  color: var(--color-completed);
  background: var(--color-completed-bg);
}

.leave-return-section {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
}

.leave-radio-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.leave-actions-group {
  display: flex;
  gap: 8px;
  align-items: center;
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui form persetujuan atasan dengan pilihan konfirmasi kembali kerja untuk cuti <= 5 hari

Memperbarui komponen ReviewItem agar saat cuti berdurasi <= 5 hari, atasan wajib memilih opsi konfirmasi kepulangan (`EMPLOYEE`, `MANAGER`, atau `BOTH`) sebelum menyetujui. Opsi ini diteruskan ke pemanggilan approveLeaveRequest API.

- Jika request.days <= 5, muncul pilihan radio atau dropdown konfirmasi kepulangan (karyawan, atasan, keduanya)
- Memanggil approveLeaveRequest dengan parameter returnConfirmationReq saat disetujui

```tsx
  const [confirmReq, setConfirmReq] = useState<"EMPLOYEE" | "MANAGER" | "BOTH">("BOTH");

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
          ? await approveLeaveRequest(actorId, request.id, request.days <= 5 ? confirmReq : undefined)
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

Buat komponen panel kembali kerja untuk tugas pelaporan, pencatatan HRD, dan konfirmasi

Membuat komponen `LeaveReturnPanel` yang menampilkan daftar cuti berstatus APPROVED yang membutuhkan tindakan penyelesaian kepulangan sesuai lane aktor saat ini: 
1. Karyawan (LV-036): Serahkan laporan kembali kerja (ringkasan maks 500 karakter, valid hanya mulai hari setelah end_date) bila days > 5 dan belum dilaporkan. 
2. HRD (LV-037): Catat kehadiran kembali dengan memilih tanggal masuk kembali bila days > 5 dan belum dicatat. 
3. Karyawan (LV-038): Konfirmasi kembali bekerja dengan tombol konfirmasi bila days <= 5 dan return_confirmation_req mengikutsertakan EMPLOYEE dan belum dikonfirmasi. 
4. Atasan (LV-039): Konfirmasi kehadiran karyawan dengan tombol konfirmasi bila days <= 5 dan return_confirmation_req mengikutsertakan MANAGER dan belum dikonfirmasi.

- Karyawan melihat form teks laporan jika days > 5 dan return_report_at masih kosong
- HRD melihat input tanggal masuk kembali jika days > 5 dan hrd_recorded_at masih kosong
- Karyawan melihat tombol konfirmasi kembali jika days <= 5, return_confirmation_req butuh EMPLOYEE, dan employee_confirmed_at kosong
- Atasan melihat tombol konfirmasi kehadiran jika days <= 5, return_confirmation_req butuh MANAGER, dan manager_confirmed_at kosong
- Setelah pemanggilan API selesai, callback onUpdated dipanggil dengan request hasil pembaruan

```tsx
import { useState } from "react";
import { LeaveRequest, submitReturnReport, recordHRDReturn, confirmReturnEmployee, confirmReturnManager, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  role: "employee" | "manager" | "hrd";
  requests: LeaveRequest[];
  onUpdated: (req: LeaveRequest) => void;
}

export function LeaveReturnPanel({ actorId, role, requests, onUpdated }: Props) {
  const pending = requests.filter((r) => r.status === "APPROVED");
  if (pending.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="leave-return-title">
      <h2 id="leave-return-title">Penyelesaian & Kepulangan Cuti</h2>
      <ul className="leave-review">
        {pending.map((r) => (
          <ReturnActionItem key={r.id} actorId={actorId} role={role} request={r} onUpdated={onUpdated} />
        ))}
      </ul>
    </section>
  );
}
```

## S13 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveReturnPanel dan dukungan peran HRD ke layar cuti

Menampilkan `LeaveReturnPanel` pada layar `/cuti` sesuai peran aktor yang sedang dipilih (employee, manager, atau hrd). Serta menyesuaikan daftar `showEmployee` di `LeaveList` bila aktor adalah HRD.

- Aktor dengan peran 'hrd' dapat melihat LeaveReturnPanel untuk mencatat kehadiran kembali (LV-037)
- Karyawan dan atasan melihat aksi kembali kerja yang relevan di LeaveReturnPanel
- Tabel permohonan cuti menampilkan kolom Karyawan bila login sebagai manager atau hrd

```tsx
      const actor = employees.find((e) => e.id === actorId);
      const manager = actor?.role === "manager";
      const hrd = actor?.role === "hrd";

      return (
        <main className="leave-page">
          {/* ... existing header ... */}
          <div className="leave-grid">
            <div className="leave-grid__side">
              {!hrd && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
              {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
              {actor && <LeaveReturnPanel actorId={actorId} role={actor.role} requests={requests} onUpdated={reload} />}
            </div>
            <div className="leave-grid__main">
              <LeaveList title="Daftar Permintaan" requests={requests} showEmployee={manager || hrd} />
            </div>
          </div>
        </main>
      );
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · UpdateReturnInfo

Perbarui test double Store leavetest untuk mendukung UpdateReturnInfo dan karyawan HRD

Tambahkan method `UpdateReturnInfo(ctx context.Context, r domain.LeaveRequest, trace string) error` ke `Store` di leavetest agar menyimpan perubahan request ke dalam map `s.Saved` dan mencatat event trace ke `s.Log`. Tambahkan juga data pengguna berinisial peran HRD (misal: 'e-maya' dengan role domain.RoleHRD) pada pembuat `NewStore()` untuk pengujian use case pencatatan HRD.

- Store leavetest mengimplementasikan method UpdateReturnInfo sesuai signature interface Store di application/service.go.
- Pemanggilan UpdateReturnInfo memperbarui data di Saved dan menambahkan Event ke Log.
- NewStore() menyediakan aktor dengan RoleHRD (e-maya).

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

func (s *Store) UpdateReturnInfo(_ context.Context, r domain.LeaveRequest, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

## S15 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestReturnFromLeave

Tambahkan unit test domain logic pelaporan dan konfirmasi kembali kerja

Tambahkan unit tests di domain layer untuk memverifikasi alur kembali kerja: (1) Cuti <= 5 hari wajib memilih return_confirmation_req saat persetujuan, dan konfirmasi oleh Employee/Manager mengubah status menjadi COMPLETED saat seluruh pihak yang disyaratkan telah konfirmasi. (2) Cuti > 5 hari: pelaporan kembali LV-036 hanya boleh dilakukan setelah end_date, ringkasan tidak kosong dan <= 500 karakter. (3) Pencatatan kembali HRD LV-037 hanya bisa dilakukan oleh HRD. (4) Cuti > 5 hari otomatis beralih ke status COMPLETED jika kedua tugas selesai (laporan kembali + pencatatan HRD).

- Test memastikan SubmitReturnReport menolak laporan yang dikirim sebelum/pada EndDate dengan ErrReportTooEarly.
- Test memastikan SubmitReturnReport menolak teks > 500 karakter dengan ErrInvalidReport.
- Test memastikan RecordHRDReturn menolak aktor yang bukan HRD dengan ErrForbidden.
- Test memastikan status berubah menjadi COMPLETED saat kedua cabang selesai pada cuti > 5 hari, atau konfirmasi terpenuhi pada cuti <= 5 hari.

```go
func TestReturnLongLeave(t *testing.T) {
	maya := Employee{ID: "e-maya", Role: RoleHRD}
	req := LeaveRequest{ID: "r1", EmployeeID: rina.ID, Days: 6, Status: StatusApproved, EndDate: day(10)}
	// Report too early
	if _, err := req.SubmitReturnReport(rina, "Laporan kerja", day(10)); !errors.Is(err, ErrReportTooEarly) {
		t.Fatalf("want ErrReportTooEarly, got %v", err)
	}
	// Valid report
	reported, err := req.SubmitReturnReport(rina, "Laporan kerja lancar", day(11))
	if err != nil || reported.ReturnReportAt == nil || reported.Status != StatusApproved {
		t.Fatalf("unexpected submit report: %v %+v", err, reported)
	}
	// HRD records attendance completes the request
	completed, err := reported.RecordHRDReturn(maya, day(11), now)
	if err != nil || completed.Status != StatusCompleted {
		t.Fatalf("want StatusCompleted, got %v %+v", err, completed)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/application/service_test.go · TestServiceReturnFromLeave

Tambahkan unit test application service untuk pelaporan dan konfirmasi kembali kerja

Tambahkan pengujian pada `service_test.go` untuk method `SubmitReturnReport`, `RecordHRDReturn`, `ConfirmReturnEmployee`, dan `ConfirmReturnManager`. Pastikan bahwa setiap pemanggilan memvalidasi aktor yang berhak, memanggil domain logic yang benar, memutakhirkan Store dengan `UpdateReturnInfo`, serta menghasilkan event log dengan trace yang sesuai (`TraceReturnReport`, `TraceHRDRecord`, `TraceConfirmEmployee`, `TraceConfirmManager`).

- Semua method kembali kerja pada application service teruji keberhasilannya.
- Store.Log mencatat trace event yang tepat untuk masing-masing pemanggilan usecase.
- Error dari store atau domain (seperti aktor tidak valid atau tanggal invalid) diteruskan dengan benar.

```go
func TestServiceSubmitReturnReport(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Days: 7, Status: domain.StatusApproved,
		EndDate: time.Date(2026, 11, 10, 0, 0, 0, 0, time.UTC),
	}
	svc := Service{Store: store, Now: func() time.Time { return time.Date(2026, 11, 11, 9, 0, 0, 0, time.UTC) }}
	got, err := svc.SubmitReturnReport(context.Background(), "e-rina", "r1", ReturnReportInput{Report: "Kembali bertugas."})
	if err != nil || got.ReturnReport != "Kembali bertugas." {
		t.Fatalf("unexpected result: %v %+v", err, got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceReturnReport {
		t.Fatalf("expected TraceReturnReport, got %+v", store.Log)
	}
}
```

## S17 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestReturnFromLeaveEndpoints

Tambahkan pengujian HTTP handler untuk endpoint kembali kerja dan approval dengan opsi konfirmasi

Tambahkan test function di `handler_test.go` yang menguji endpoint baru: POST `/api/v1/leave-requests/{id}/return-report`, POST `/api/v1/leave-requests/{id}/hrd-record`, POST `/api/v1/leave-requests/{id}/confirm-employee`, POST `/api/v1/leave-requests/{id}/confirm-manager`, serta endpoint `/approve` yang menyertakan field `returnConfirmationReq`. Verifikasi status HTTP 200/201 dan verifikasi struktur response JSON.

- Pengujian memverifikasi pemanggilan POST pada 4 endpoint baru mengembalikan HTTP 200 dengan payload `data`.
- Memverifikasi otentikasi header X-Actor-Id diperiksa oleh endpoint.
- Memverifikasi respons kode error bila input tidak valid.

```go
func TestHRDRecordEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Days: 6, Status: domain.StatusApproved,
	}
	h := server(store)
	payload := `{"return_date":"2026-11-12"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests/r1/hrd-record", "e-maya", payload)
	if code != http.StatusOK {
		t.Fatalf("expected 200 OK, got %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["hrdReturnDate"] == "" && data["hrd_return_date"] == "" {
		t.Fatalf("expected hrd return date recorded, got %v", data)
	}
}
```

## S18 [test] MODIFY frontend/lib/api.test.ts · api.test.ts

Tambahkan unit test untuk wrapper API kembali kerja di frontend

Tambahkan unit test pada `api.test.ts` untuk fungsi: `submitReturnReport`, `recordHRDReturn`, `confirmReturnEmployee`, dan `confirmReturnManager`. Periksa bahwa HTTP method, URL path, header `X-Actor-Id`, serta request body JSON dikirimkan sesuai spesifikasi endpoint.

- Pengujian mencakup submitReturnReport, recordHRDReturn, confirmReturnEmployee, dan confirmReturnManager.
- Setiap pengujian memeriksa kesesuaian URL, method POST, header X-Actor-Id, dan payload JSON.

```ts
it("submits return report with correct path and body", async () => {
  const fetchMock = reply(200, { data: { id: "r1", return_report: "Laporan selesai" } });
  const res = await submitReturnReport("e-rina", "r1", "Laporan selesai");

  expect(res.return_report).toBe("Laporan selesai");
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/return-report");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-rina");
  expect(JSON.parse(init.body)).toEqual({ report: "Laporan selesai" });
});
```

## S19 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui pengujian LeaveReviewPanel untuk opsi konfirmasi kembali kerja

Perbarui unit test pada `leave-review-panel.test.tsx` untuk memastikan bahwa saat atasan menyetujui permohonan dengan durasi <= 5 hari, pilihan opsi konfirmasi kembali kerja (`BOTH`, `EMPLOYEE`, atau `MANAGER`) diteruskan ke pemanggilan `approveLeaveRequest`.

- Test memastikan pemanggilan approveLeaveRequest menyertakan parameter konfirmasi untuk cuti 3 hari (<= 5 hari).
- Test memastikan fungsi penolakan (reject) tetap berjalan dengan validasi catatan.

```tsx
it("approves leave request <= 5 days passing confirmation requirement", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));

  expect(approve).toHaveBeenCalledWith("e-budi", "r1", "BOTH");
  expect(onDecided).toHaveBeenCalled();
});
```

## S20 [test] CREATE frontend/features/leave/leave-return-panel.test.tsx · LeaveReturnPanel

Buat pengujian komponen LeaveReturnPanel untuk alur kembali kerja

Buat file test baru `leave-return-panel.test.tsx` untuk menguji fungsionalitas UI komponen `LeaveReturnPanel`: (1) Merender form laporan kembali kerja untuk Karyawan jika cuti > 5 hari dan memanggil `submitReturnReport`. (2) Merender input tanggal kehadiran kembali untuk HRD dan memanggil `recordHRDReturn`. (3) Merender tombol konfirmasi kepulangan untuk Karyawan dan Atasan jika cuti <= 5 hari dan memanggil `confirmReturnEmployee` / `confirmReturnManager`.

- Pengujian memverifikasi aksi laporan karyawan (LV-036) memanggil submitReturnReport.
- Pengujian memverifikasi aksi pencatatan HRD (LV-037) memanggil recordHRDReturn.
- Pengujian memverifikasi aksi konfirmasi kembali kerja (LV-038 & LV-039) memanggil confirmReturnEmployee dan confirmReturnManager.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnPanel } from "./leave-return-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnPanel", () => {
  it("renders HRD attendance record action for HRD role on long leave", async () => {
    const req: api.LeaveRequest = {
      id: "r1",
      employeeId: "e-rina",
      employeeName: "Rina",
      startDate: "2026-11-01T00:00:00Z",
      endDate: "2026-11-07T00:00:00Z",
      days: 7,
      reason: "Liburan",
      status: "APPROVED",
      createdAt: "2026-10-25T00:00:00Z",
    };
    const record = vi.spyOn(api, "recordHRDReturn").mockResolvedValue({ ...req, status: "COMPLETED" });
    const onUpdated = vi.fn();
    render(<LeaveReturnPanel actorId="e-maya" role="hrd" requests={[req]} onUpdated={onUpdated} />);

    const input = screen.getByLabelText(/Tanggal Masuk Kembali/i);
    await userEvent.type(input, "2026-11-08");
    await userEvent.click(screen.getByRole("button", { name: /Catat Kehadiran/i }));

    expect(record).toHaveBeenCalledWith("e-maya", "r1", "2026-11-08");
    expect(onUpdated).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN tidak menjelaskan apa yang terjadi jika HRD memasukkan tanggal masuk kembali yang berbeda dari rentang jadwal cuti atau tanggal laporan kerja.
- BPMN tidak menspesifikasikan batas waktu maksimal pengiriman laporan kembali kerja setelah cuti berakhir.
- Apakah cuti yang berdurasi tepat 5 hari dapat diselesaikan jika atasan tidak memilih opsi konfirmasi saat menyetujui cuti? Diimplementasikan bahwa atasan wajib memilih minimal satu opsi konfirmasi (karyawan, atasan, atau keduanya) saat approve cuti <= 5 hari.
- Bagaimana jika tanggal masuk kembali yang diinput oleh HRD mendahului tanggal akhir cuti? Saat ini BPMN tidak membatasi validasi rentang tanggal masuk HRD secara eksplisit selain format tanggal yang valid.
- Apakah pelaporan kembali oleh karyawan (LV-036) memperbolehkan tanggal laporan tepat pada hari terakhir cuti atau harus hari kalender berikutnya (H+1 dari end_date)?
- Jika zona waktu server backend dan klien frontend berbeda saat memvalidasi tanggal kirim laporan kembali kerja (mulai hari setelah end_date), pengujian tanggal bisa gagal jika tidak menggunakan format tanggal UTC atau helper waktu yang seragam.
- BPMN tidak menjelaskan apa yang terjadi jika HRD mencatat tanggal masuk kembali sebelum tanggal berakhir cuti atau jauh di masa depan; implementasi pengujian mengikuti batasan validitas tanggal yang ada.
