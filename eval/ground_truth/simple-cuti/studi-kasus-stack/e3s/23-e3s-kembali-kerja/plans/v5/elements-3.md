# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_return_process.up.sql

Buat migrasi database untuk proses konfirmasi dan kepulangan cuti

Menambahkan peran 'hrd' ke dalam constraint CHECK pada tabel employees. Memperbarui status yang valid pada CHECK constraint leave_requests untuk mendukung status penyelesaian ('COMPLETED'). Menambahkan kolom-kolom baru pada leave_requests: return_report (teks laporan kembali, maksimal 500 karakter), return_report_at (waktu penyerahan laporan), return_work_date (tanggal masuk kembali dari HRD yang dicatat pada return_recorded_at oleh return_recorded_by), confirm_by_employee_required (boolean), confirm_by_manager_required (boolean), confirmed_by_employee_at (timestamp), confirmed_by_manager_at (timestamp).

- Migrasi 000003_return_process.up.sql berhasil dijalankan pada database postgres.
- Role 'hrd' dapat disimpan pada tabel employees.
- Status 'COMPLETED' dapat disimpan pada tabel leave_requests.
- Constraint panjang return_report menolak teks dengan lebih dari 500 karakter.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'COMPLETED'));

ALTER TABLE leave_requests
    ADD COLUMN return_report TEXT CHECK (return_report IS NULL OR char_length(return_report) <= 500),
    ADD COLUMN return_report_at TIMESTAMPTZ,
    ADD COLUMN return_work_date DATE,
    ADD COLUMN return_recorded_by TEXT REFERENCES employees(id),
    ADD COLUMN return_recorded_at TIMESTAMPTZ,
    ADD COLUMN confirm_by_employee_req BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN confirm_by_manager_req BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN confirmed_by_employee_at TIMESTAMPTZ,
    ADD COLUMN confirmed_by_manager_at TIMESTAMPTZ;
```

## S2 [db] CREATE backend/migrations/000003_return_process.down.sql

Buat skrip rollback migrasi proses kepulangan

Menghapus kolom-kolom terkait kepulangan/konfirmasi dari leave_requests, mengembalikan CHECK constraint status leave_requests ke versi awal ('SUBMITTED', 'APPROVED', 'REJECTED'), serta mengembalikan constraint role employees ke ('employee', 'manager').

- Skrip 000003_return_process.down.sql berhasil mengeksekusi rollback tanpa error.
- Struktur tabel leave_requests dan employees kembali seperti pada migrasi 000002.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS confirmed_by_manager_at,
    DROP COLUMN IF EXISTS confirmed_by_employee_at,
    DROP COLUMN IF EXISTS confirm_by_manager_req,
    DROP COLUMN IF EXISTS confirm_by_employee_req,
    DROP COLUMN IF EXISTS return_recorded_at,
    DROP COLUMN IF EXISTS return_recorded_by,
    DROP COLUMN IF EXISTS return_work_date,
    DROP COLUMN IF EXISTS return_report_at,
    DROP COLUMN IF EXISTS return_report;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri dan method repository Postgres untuk data laporan dan konfirmasi kepulangan

Perbarui konstanta selectRequest dan fungsi pemindaian baris (scan) untuk menyertakan kolom-kolom baru: return_report, return_report_at, return_work_date, return_recorded_by, return_recorded_at, confirm_by_employee_req, confirm_by_manager_req, confirmed_by_employee_at, confirmed_by_manager_at. Tambahkan method penyimpanan untuk menyelesaikan tugas LV-036 (SaveReturnReport), LV-037 (RecordReturnWorkDate), LV-038 (ConfirmReturnByEmployee), LV-039 (ConfirmReturnByManager), serta konfigurasi konfirmasi pada saat persetujuan manager.

- Fungsi select dan query repository berhasil memetakan semua kolom kepulangan yang baru tanpa error scanning nil/type mismatch.
- Update data kepulangan dan konfirmasi berhasil menulis perubahan ke tabel leave_requests dan mencatat jejak di leave_events jika dibutuhkan.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.return_report, ''), r.return_report_at, r.return_work_date,
       COALESCE(r.return_recorded_by, ''), r.return_recorded_at,
       r.confirm_by_employee_req, r.confirm_by_manager_req,
       r.confirmed_by_employee_at, r.confirmed_by_manager_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) UpdateReturnReport(ctx context.Context, id, report string, at time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		cmd, err := tx.Exec(ctx, `UPDATE leave_requests SET return_report = $2, return_report_at = $3 WHERE id = $1`, id, report, at)
		if err != nil { return err }
		if cmd.RowsAffected() == 0 { return domain.ErrNotFound }
		return nil
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui model domain LeaveRequest dan tambahkan aturan bisnis kepulangan cuti

Tambahkan konstanta RoleHRD = "hrd" dan StatusCompleted = "COMPLETED". Tambahkan trace baru TraceSubmitReport, TraceRecordReturn, TraceConfirmEmployee, TraceConfirmManager. Perluas struct LeaveRequest dengan field ReturnReport, ReturnReportAt, ReturnWorkDate, ReturnRecordedBy, ReturnRecordedAt, ConfirmByEmployeeReq, ConfirmByManagerReq, ConfirmedByEmployeeAt, ConfirmedByManagerAt. Tambahkan konstanta MaxReportLength = 500 dan error baru ErrReportTooLong, ErrReportTooEarly, ErrAlreadyCompleted, ErrReturnNotRequired, ErrInvalidConfirmationOption. Implementasikan method/fungsi domain untuk memvalidasi: (1) persetujuan cuti <= 5 hari wajib memilih setidaknya satu opsi konfirmasi (karyawan, atasan, atau keduanya), (2) penyerahan laporan kepulangan (LV-036) oleh karyawan dengan panjang maksimal 500 karakter dan hanya dapat diserahkan mulai H+1 setelah EndDate, (3) pencatatan tanggal masuk kembali (LV-037) oleh pengguna ber-role HRD, (4) konfirmasi kehadiran oleh karyawan (LV-038) dan atasan (LV-039) untuk cuti <= 5 hari, serta (5) logika evaluasi penyelesaian cuti (transisi status menjadi COMPLETED jika seluruh kewajiban kepulangan telah terpenuhi).

- Unit test domain memvalidasi bahwa laporan kembali ditolak jika lebih dari 500 karakter atau diajukan sebelum H+1 setelah tanggal selesai cuti.
- Pencatatan tanggal masuk kembali oleh HRD mengubah status menjadi COMPLETED jika laporan kembali sudah diserahkan.
- Approval untuk cuti <= 5 hari gagal jika tidak ada opsi konfirmasi yang dipilih.
- Cuti <= 5 hari otomatis beralih ke COMPLETED ketika seluruh konfirmasi yang diwajibkan telah terisi.

```go
const (
	RoleHRD = "hrd"
	StatusCompleted = "COMPLETED"
	MaxReportLength = 500
)

var (
	ErrReportTooLong = errors.New("laporan kembali maksimal 500 karakter")
	ErrReportTooEarly = errors.New("laporan kembali baru bisa dikirim mulai hari setelah tanggal selesai cuti")
	ErrInvalidConfirmationOption = errors.New("paling sedikit satu konfirmasi harus dipilih")
)

func (r LeaveRequest) SubmitReport(actor Employee, report string, now time.Time) (LeaveRequest, error) {
	if actor.ID != r.EmployeeID { return r, ErrForbidden }
	if r.Status != StatusApproved { return r, ErrStatusConflict }
	if now.Before(r.EndDate.AddDate(0, 0, 1)) { return r, ErrReportTooEarly }
	report = strings.TrimSpace(report)
	if len([]rune(report)) > MaxReportLength { return r, ErrReportTooLong }
	r.ReturnReport = report
	r.ReturnReportAt = &now
	if r.ReturnRecordedAt != nil { r.Status = StatusCompleted }
	return r, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui interface Store dan implementasikan use case kepulangan serta konfirmasi

Perbarui interface Store dengan method update/save untuk laporan kepulangan (LV-036), pencatatan kehadiran oleh HRD (LV-037), dan konfirmasi kepulangan (LV-038 & LV-039). Perbarui method Review untuk menerima parameter konfigurasi konfirmasi (confirmEmployee, confirmManager) saat cuti disetujui (<= 5 hari). Tambahkan method baru pada Service: SubmitReturnReport(ctx, actorID, requestID, report), RecordReturnWorkDate(ctx, actorID, requestID, workDateStr), ConfirmReturnByEmployee(ctx, actorID, requestID), dan ConfirmReturnByManager(ctx, actorID, requestID). Pastikan setiap usecase memverifikasi aktor melalui s.actor(), mengecek status melalui domain, dan menyimpannya melalui Store bersama audit trail.

- SubmitReturnReport hanya berhasil jika dipanggil oleh karyawan pemilik cuti dan laporan valid.
- RecordReturnWorkDate hanya berhasil jika dipanggil oleh pengguna dengan role HRD.
- ConfirmReturnByEmployee dan ConfirmReturnByManager memperbarui status konfirmasi dan mengubah status ke COMPLETED jika semua syarat terpenuhi.

```go
func (s Service) SubmitReturnReport(ctx context.Context, actorID, requestID, report string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := req.SubmitReport(actor, report, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveReturnReport(ctx, updated); err != nil { return domain.LeaveRequest{}, err }
	return updated, nil
}

func (s Service) RecordReturnWorkDate(ctx context.Context, actorID, requestID, workDateStr string) (domain.LeaveRequest, error) {
	hr, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	date, err := time.Parse(time.DateOnly, workDateStr)
	if err != nil { return domain.LeaveRequest{}, ErrBadDate }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := req.RecordReturn(hr, date, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveReturnRecord(ctx, updated); err != nil { return domain.LeaveRequest{}, err }
	return updated, nil
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler.Register

Daftarkan endpoint HTTP untuk proses kepulangan dan konfirmasi cuti

Perbarui fungsi Handler.Register untuk menambahkan rute-rute baru:
1. POST /api/v1/leave-requests/{id}/return-report (LV-036, serahkan laporan kembali kerja)
2. POST /api/v1/leave-requests/{id}/return-record (LV-037, catat kehadiran kembali oleh HRD)
3. POST /api/v1/leave-requests/{id}/confirm-return-employee (LV-038, konfirmasi kembali kerja oleh karyawan)
4. POST /api/v1/leave-requests/{id}/confirm-return-manager (LV-039, konfirmasi kehadiran oleh atasan)
Perbarui handler approve untuk mendekode pilihan konfirmasi (confirmEmployeeReq, confirmManagerReq). Buat handler fungsi submitReturnReport, recordReturnWorkDate, confirmReturnEmployee, confirmReturnManager dengan pemanggilan ke Service dan penanganan respon/error sesuai standar.

- Request POST ke /api/v1/leave-requests/{id}/return-report dengan payload JSON { "report": "..." } mengembalikan 200 OK dengan data cuti terbaru.
- Request POST ke /api/v1/leave-requests/{id}/return-record oleh pengguna non-HRD mengembalikan 403 Forbidden.
- Request POST ke rute konfirmasi berhasil memperbarui status kehadiran.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.submitReturnReport) // LV-036
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-record", h.recordReturn)       // LV-037
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return-employee", h.confirmReturnEmployee) // LV-038
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return-manager", h.confirmReturnManager)   // LV-039
}

type returnReportBody struct { Report string `json:"report"` }

func (h Handler) submitReturnReport(w http.ResponseWriter, r *http.Request) {
	var in returnReportBody
	if !decode(w, r, &in) { return }
	res, err := h.Service.SubmitReturnReport(r.Context(), actor(r), r.PathValue("id"), in.Report)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · api

Perbarui type data LeaveRequest dan fungsi client API untuk proses kepulangan

Perbarui tipe data TypeScript LeaveRequest dan LeaveRequestStatus untuk menyertakan status 'COMPLETED', kolom-kolom kepulangan (returnReport, returnReportAt, returnWorkDate, returnRecordedBy, returnRecordedAt, confirmByEmployeeReq, confirmByManagerReq, confirmedByEmployeeAt, confirmedByManagerAt). Perbarui fungsi approveLeaveRequest untuk menerima opsi konfirmasi jika cuti <= 5 hari. Tambahkan fungsi client API:
1. submitReturnReport(actorId: string, id: string, report: string): Promise<LeaveRequest>
2. recordReturnWorkDate(actorId: string, id: string, returnWorkDate: string): Promise<LeaveRequest>
3. confirmReturnByEmployee(actorId: string, id: string): Promise<LeaveRequest>
4. confirmReturnByManager(actorId: string, id: string): Promise<LeaveRequest>

- Fungsi submitReturnReport, recordReturnWorkDate, confirmReturnByEmployee, dan confirmReturnByManager berhasil memanggil endpoint API yang bersesuaian dengan metode POST dan header X-Actor-Id.
- Type checking TypeScript lolos tanpa error untuk tipe LeaveRequest dan panggilan API terkait.

```ts
export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "APPROVED" | "REJECTED" | "COMPLETED";
  returnReport?: string;
  returnReportAt?: string;
  returnWorkDate?: string;
  returnRecordedBy?: string;
  returnRecordedAt?: string;
  confirmByEmployeeReq: boolean;
  confirmByManagerReq: boolean;
  confirmedByEmployeeAt?: string;
  confirmedByManagerAt?: string;
}

export function submitReturnReport(actorId: string, id: string, report: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/return-report`, actorId, { method: "POST", body: JSON.stringify({ report }) });
}

export function recordReturnWorkDate(actorId: string, id: string, returnWorkDate: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/return-record`, actorId, { method: "POST", body: JSON.stringify({ returnWorkDate }) });
}
```

## S8 [style] MODIFY frontend/app/globals.css

Tambahkan variabel warna tema untuk status COMPLETED

Tambahkan variabel CSS token warna untuk status 'COMPLETED' (selesai): --color-completed dan --color-completed-bg pada selector :root.

- Variabel CSS --color-completed dan --color-completed-bg tersedia di :root.
- Variabel dapat digunakan oleh kelas .leave-status--completed.

```css
  --color-completed: #1a4f78;
  --color-completed-bg: #deecf9;

```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan styling untuk status completed, form opsi konfirmasi, dan panel aksi kepulangan

Tambahkan aturan CSS untuk .leave-status--completed, checkbox group pada form approval atasan (.leave-checkbox-group, .leave-checkbox), dan panel/tindakan kepulangan kerja (.leave-return-panel, .leave-action-box, textarea counter).

- Elemen dengan class .leave-status--completed memiliki warna teks dan latar sesuai token completed.
- Checkbox konfirmasi dan panel aksi kepulangan tersusun rapi tanpa merusak tata letak responsif .leave-grid.

```css
.leave-status--completed {
  color: var(--color-completed);
  background: var(--color-completed-bg);
}

.leave-checkbox-group {
  display: grid;
  gap: 8px;
  margin-top: 6px;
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

.leave-char-count {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
}

.leave-return-actions {
  display: grid;
  gap: 16px;
  margin-top: 12px;
}
```

## S10 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Perbarui mapping label status untuk menyertakan COMPLETED

Perbarui object STATUS_LABEL dengan menambahkan entri status 'COMPLETED' bernilai 'Selesai'.

- STATUS_LABEL['COMPLETED'] menghasilkan string 'Selesai'.
- TypeScript tidak menghasilkan type check error dengan tipe data LeaveStatus.

```tsx
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  COMPLETED: "Selesai",
};
```

## S11 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui form persetujuan manajer untuk memilih pihak pengonfirmasi pada cuti <= 5 hari

Pada ReviewItem saat request.days <= 5, sediakan opsi pilihan konfirmasi (GW-LV-KONFIRMASI-SPLIT): karyawan, atasan, atau keduanya. Validasi bahwa saat approve diklik, paling sedikit satu opsi harus dipilih. Kirim flag confirmEmployeeReq dan confirmManagerReq ke approveLeaveRequest.

- Jika request.days <= 5, muncul pilihan checkbox untuk konfirmasi oleh Karyawan dan Atasan.
- Jika tidak ada satupun opsi konfirmasi yang dipilih saat menyetujui cuti <= 5 hari, tampilkan pesan kesalahan 'Paling sedikit satu konfirmasi harus dipilih.' dan permintaan tidak dikirim.
- Jika request.days > 5, pilihan checkbox konfirmasi tidak ditampilkan.

```tsx
  const isShortLeave = request.days <= 5;
  const [confirmEmployee, setConfirmEmployee] = useState(true);
  const [confirmManager, setConfirmManager] = useState(false);

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "approve" && isShortLeave && !confirmEmployee && !confirmManager) {
      setError("Paling sedikit satu konfirmasi harus dipilih.");
      return;
    }
    setBusy(true);
    try {
      const decided = decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, isShortLeave ? { confirmEmployeeReq: confirmEmployee, confirmManagerReq: confirmManager } : undefined)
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

Buat komponen panel penanganan tugas kepulangan dan konfirmasi kembali kerja

Buat komponen LeaveReturnPanel yang menangani 4 user task BPMN untuk cuti berstatus 'APPROVED':
1. LV-036 (Karyawan, cuti > 5 hari): Form input teks laporan kembali kerja (maksimal 500 karakter, validasi tombol disabled / error jika waktu sekarang sebelum H+1 setelah tanggal selesai cuti).
2. LV-037 (HRD, cuti > 5 hari): Form input tanggal masuk kembali oleh pengguna berperan HRD.
3. LV-038 (Karyawan, cuti <= 5 hari): Tombol konfirmasi kembali bekerja jika confirmByEmployeeReq aktif dan belum dikonfirmasi.
4. LV-039 (Atasan, cuti <= 5 hari): Tombol konfirmasi kehadiran karyawan jika confirmByManagerReq aktif dan belum dikonfirmasi.
Panggil API client helper yang sesuai (submitReturnReport, recordReturnWorkDate, confirmReturnByEmployee, confirmReturnByManager) dan panggil callback onUpdated setelah sukses.

- Karyawan pemilik cuti > 5 hari dapat melihat form laporan kembali kerja (LV-036) dan dibatasi maksimal 500 karakter.
- Pengguna HRD dapat mengisi tanggal masuk kembali untuk cuti > 5 hari (LV-037).
- Karyawan dapat menekan tombol konfirmasi kembali jika diminta pada cuti <= 5 hari (LV-038).
- Atasan dapat menekan tombol konfirmasi kehadiran jika diminta pada cuti <= 5 hari (LV-039).
- Tugas yang sudah diselesaikan tidak lagi menampilkan form/tombol submit.

```tsx
import { useState, type FormEvent } from "react";
import { type LeaveRequest, type Employee, submitReturnReport, recordReturnWorkDate, confirmReturnByEmployee, confirmReturnByManager, APIError } from "@/lib/api";

interface LeaveReturnPanelProps {
  actor: Employee;
  requests: LeaveRequest[];
  onUpdated: (updated: LeaveRequest) => void;
}

export function LeaveReturnPanel({ actor, requests, onUpdated }: LeaveReturnPanelProps) {
  const activeApproved = requests.filter((r) => r.status === "APPROVED");
  if (activeApproved.length === 0) return null;

  return (
    <section className="leave-card leave-return-actions" aria-labelledby="leave-return-title">
      <h2 id="leave-return-title">Tugas Kepulangan & Konfirmasi Cuti</h2>
      {activeApproved.map((req) => (
        <ReturnActionItem key={req.id} actor={actor} request={req} onUpdated={onUpdated} />
      ))}
    </section>
  );
}
```

## S13 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveReturnPanel ke dalam ruang kerja utama cuti

Import LeaveReturnPanel dan render di LeaveWorkspace. Teruskan data actor (Employee), requests, dan callback reload/update data pengajuan. Sesuaikan tampilan daftar dan layout sesuai peran aktor (termasuk peran HRD).

- LeaveReturnPanel ditampilkan di workspace ketika aktor login sebagai employee, manager, atau hrd.
- Ketika laporan atau konfirmasi kepulangan dikirim, daftar pengajuan langsung diperbarui.
- Role 'hrd' dapat melihat daftar permintaan cuti dengan nama karyawan pemohon.

```tsx
import { LeaveReturnPanel } from "./leave-return-panel";

// di dalam LeaveWorkspace:
  const isHRD = actor?.role === "hrd";

  const handleUpdated = (updated: LeaveRequest) => {
    setRequests((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
  };

  return (
    <main className="leave-page">
      {/* ... header ... */}
      <div className="leave-grid">
        <div>
          {actor?.role === "employee" && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
          {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
          {actor && <LeaveReturnPanel actor={actor} requests={requests} onUpdated={handleUpdated} />}
        </div>
        <div>
          <LeaveList
            title={isHRD || manager ? "Semua Permintaan Cuti" : "Permintaan Cuti Saya"}
            requests={requests}
            showEmployee={isHRD || manager}
          />
        </div>
      </div>
    </main>
  );
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock leavetest.Store untuk mendukung peran HRD dan method penyimpanan kepulangan

Tambahkan data pengguna peran HRD ('e-siti') di NewStore. Tambahkan implementasi method mock SaveReturnReport, SaveReturnRecord, SaveConfirmEmployee, dan SaveConfirmManager pada *Store sesuai interface Store yang diperbarui pada layer usecase, lengkap dengan pencatatan trace ke dalam s.Log.

- Store di leavetest mengembalikan karyawan e-siti dengan peran domain.RoleHRD.
- Method SaveReturnReport, SaveReturnRecord, SaveConfirmEmployee, dan SaveConfirmManager memperbarui entri s.Saved dan mencatat trace yang bersangkutan ke s.Log.

```go
func NewStore() *Store {
	return &Store{
		People: map[string]domain.Employee{
			"e-rina":  {ID: "e-rina", Name: "Rina", Role: domain.RoleEmployee},
			"e-dimas": {ID: "e-dimas", Name: "Dimas", Role: domain.RoleEmployee},
			"e-budi":  {ID: "e-budi", Name: "Budi", Role: domain.RoleManager},
			"e-siti":  {ID: "e-siti", Name: "Siti", Role: domain.RoleHRD},
		},
		Saved: map[string]domain.LeaveRequest{},
	}
}

func (s *Store) SaveReturnReport(_ context.Context, r domain.LeaveRequest) error {
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, domain.TraceSubmitReport})
	return nil
}

func (s *Store) SaveReturnRecord(_ context.Context, r domain.LeaveRequest) error {
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, domain.TraceRecordReturn})
	return nil
}

func (s *Store) SaveConfirmEmployee(_ context.Context, r domain.LeaveRequest) error {
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, domain.TraceConfirmEmployee})
	return nil
}

func (s *Store) SaveConfirmManager(_ context.Context, r domain.LeaveRequest) error {
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, domain.TraceConfirmManager})
	return nil
}
```

## S15 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestReturnProcessRules

Tambah unit test domain untuk aturan bisnis kepulangan cuti dan konfirmasi

Tambahkan pengujian unit di domain untuk memverifikasi: (1) validasi approval cuti <= 5 hari wajib memilih minimal satu opsi konfirmasi (ErrInvalidConfirmationOption), (2) penyerahan laporan kembali (LV-036) menolak laporan > 500 karakter (ErrReportTooLong) atau jika dikirim sebelum H+1 setelah EndDate (ErrReportTooEarly), serta mengubah status menjadi COMPLETED jika kehadiran sudah dicatat oleh HRD, (3) pencatatan kehadiran oleh HRD (LV-037) hanya boleh oleh role hrd (ErrForbidden) dan menuntaskan cuti jika laporan sudah ada, (4) konfirmasi LV-038 & LV-039 oleh masing-masing pihak yang bersangkutan dan transisi ke COMPLETED saat semua kewajiban konfirmasi terpenuhi.

- Test memastikan penyerahan laporan kembali ditolak bila aktor bukan pemilik cuti, tanggal sebelum H+1, atau teks > 500 karakter.
- Test memastikan pencatatan tanggal masuk kembali hanya dapat dilakukan oleh HRD.
- Test memastikan cuti berpindah ke StatusCompleted hanya setelah semua persyaratan jalur (baik wajib split/join untuk > 5 hari maupun konfirmasi untuk <= 5 hari) terpenuhi.

```go
func TestReturnReportValidation(t *testing.T) {
	req := LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: StatusApproved,
		StartDate: day(10), EndDate: day(17),
	}
	// Terlalu awal (sebelum EndDate + 1 hari)
	_, err := req.SubmitReport(rina, "Laporan selesai", day(17).Add(time.Hour))
	if !errors.Is(err, ErrReportTooEarly) {
		t.Fatalf("want ErrReportTooEarly, got %v", err)
	}
	// Lebih dari 500 karakter
	longReport := strings.Repeat("a", 501)
	_, err = req.SubmitReport(rina, longReport, day(18))
	if !errors.Is(err, ErrReportTooLong) {
		t.Fatalf("want ErrReportTooLong, got %v", err)
	}
	// Sukses dan belum completed bila HRD belum mencatat
	updated, err := req.SubmitReport(rina, "Laporan valid", day(18))
	if err != nil || updated.ReturnReport != "Laporan valid" || updated.Status != StatusApproved {
		t.Fatalf("unexpected result: %+v, err: %v", updated, err)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/application/service_test.go · TestReturnServiceUseCases

Tambah unit test pada application service untuk alur kepulangan dan konfirmasi

Tambahkan skenario pengujian pada Service untuk method SubmitReturnReport, RecordReturnWorkDate, ConfirmReturnByEmployee, dan ConfirmReturnByManager. Pastikan audit trace yang tersimpan di store.Log sesuai dengan TraceSubmitReport (LV-036), TraceRecordReturn (LV-037), TraceConfirmEmployee (LV-038), dan TraceConfirmManager (LV-039).

- TestSubmitReturnReport memverifikasi bahwa aktor e-rina berhasil mengirim laporan dan event LV-036 tercatat.
- TestRecordReturnWorkDate memverifikasi bahwa peran HRD berhasil mencatat tanggal kembali dan event LV-037 tercatat.
- Test memvalidasi penolakan error bila aktor yang tidak berhak mencoba memanggil use case.

```go
func TestSubmitReturnReportRecordsTrace(t *testing.T) {
	store := leavetest.NewStore()
	req := domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusApproved,
		StartDate: time.Date(2026, 11, 10, 0, 0, 0, 0, time.UTC),
		EndDate:   time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC),
		Days:      8,
	}
	store.Saved["r1"] = req
	svc := service(store)
	svc.Now = func() time.Time { return time.Date(2026, 11, 18, 9, 0, 0, 0, time.UTC) }

	updated, err := svc.SubmitReturnReport(context.Background(), "e-rina", "r1", "Sudah kembali kerja")
	if err != nil {
		t.Fatalf("unexpected err: %v", err)
	}
	if updated.ReturnReport != "Sudah kembali kerja" {
		t.Fatalf("unexpected return report: %v", updated.ReturnReport)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmitReport {
		t.Fatalf("want LV-036 trace, got %+v", store.Log)
	}
}
```

## S17 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestReturnEndpoints

Tambah endpoint integration test untuk rute kepulangan dan konfirmasi cuti

Tambahkan pengujian HTTP handler untuk rute baru:
1. POST /api/v1/leave-requests/{id}/return-report (LV-036)
2. POST /api/v1/leave-requests/{id}/return-record (LV-037)
3. POST /api/v1/leave-requests/{id}/confirm-return-employee (LV-038)
4. POST /api/v1/leave-requests/{id}/confirm-return-manager (LV-039)
Serta perbarui TestSubmitThenApprove untuk menyertakan opsi konfirmasi ketika menyetujui cuti berdurasi <= 5 hari.

- POST /api/v1/leave-requests/{id}/return-report mengembalikan 200 OK dan data yang telah diperbarui.
- POST /api/v1/leave-requests/{id}/return-record mengembalikan 200 OK saat dipanggil oleh aktor HRD.
- POST /api/v1/leave-requests/{id}/confirm-return-employee dan confirm-return-manager merespons sesuai hak akses aktor.

```go
func TestReturnReportEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusApproved,
		StartDate: time.Date(2026, 11, 1, 0, 0, 0, 0, time.UTC),
		EndDate:   time.Date(2026, 11, 8, 0, 0, 0, 0, time.UTC),
		Days:      8,
	}
	h := server(store)
	body := `{"report":"Kembali bekerja dengan sehat"}`
	code, res := call(t, h, "POST", "/api/v1/leave-requests/r1/return-report", "e-rina", body)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d: %v", code, res)
	}
	data := res["data"].(map[string]any)
	if data["returnReport"] != "Kembali bekerja dengan sehat" {
		t.Fatalf("unexpected data: %v", data)
	}
}
```

## S18 [test] CREATE frontend/features/leave/leave-return-panel.test.tsx

Buat unit test komponen LeaveReturnPanel untuk tugas kepulangan dan konfirmasi

Buat unit test untuk komponen LeaveReturnPanel dengan Vitest dan Testing Library yang menguji:
1. Tidak menampilkan apa pun bila tidak ada cuti dengan status APPROVED.
2. Untuk cuti > 5 hari: menampilkan form penyerahan laporan kerja bagi karyawan (LV-036) dan form tanggal kembali bagi HRD (LV-037), memanggil submitReturnReport dan recordReturnWorkDate saat di-submit.
3. Untuk cuti <= 5 hari: menampilkan tombol konfirmasi bagi karyawan (LV-038) dan atasan (LV-039) sesuai flag confirmByEmployeeReq dan confirmByManagerReq, lalu memanggil fungsi API terkait.

- Komponen merender elemen form LV-036 bagi karyawan pada pengajuan cuti > 5 hari dan memanggil api.submitReturnReport.
- Komponen merender kontrol LV-037 bagi pengguna HRD dan memanggil api.recordReturnWorkDate.
- Komponen merender tombol konfirmasi LV-038 & LV-039 sesuai flag kebutuhan konfirmasi pengajuan <= 5 hari.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnPanel } from "./leave-return-panel";

const employee: api.Employee = { id: "e-rina", name: "Rina", role: "employee" };
const approvedReq: api.LeaveRequest = {
  id: "r1", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-01", endDate: "2026-11-08", days: 8,
  reason: "Cuti panjang", status: "APPROVED",
  confirmByEmployeeReq: false, confirmByManagerReq: false,
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnPanel", () => {
  it("submits return report for long leave (> 5 days)", async () => {
    const submit = vi.spyOn(api, "submitReturnReport").mockResolvedValue({ ...approvedReq, returnReport: "Selesai" });
    const onUpdated = vi.fn();
    render(<LeaveReturnPanel actor={employee} requests={[approvedReq]} onUpdated={onUpdated} />);

    const input = screen.getByLabelText(/Laporan Kembali/i);
    await userEvent.type(input, "Kembali bekerja");
    await userEvent.click(screen.getByRole("button", { name: /Kirim Laporan/i }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", "Kembali bekerja");
    expect(onUpdated).toHaveBeenCalled();
  });
});
```

## S19 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui pengujian LeaveReviewPanel untuk opsi konfirmasi kepulangan cuti singkat

Perbarui unit test LeaveReviewPanel untuk memverifikasi bahwa saat menyetujui cuti berdurasi <= 5 hari, opsi pengonfirmasi (karyawan, atasan, atau keduanya) ditampilkan, validasi minimal satu opsi terpilih berjalan, dan nilai confirmEmployeeReq & confirmManagerReq diteruskan ke approveLeaveRequest.

- Test memastikan pesan error 'Paling sedikit satu konfirmasi harus dipilih.' muncul jika kedua opsi konfirmasi tidak dicentang.
- Test memastikan approveLeaveRequest dipanggil beserta parameter konfirmasi yang dipilih saat disetujui.

```tsx
it("requires at least one confirmation option when approving short leave", async () => {
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);
  const user = userEvent.setup();

  const employeeCheckbox = screen.getByLabelText(/Konfirmasi oleh karyawan/i);
  const managerCheckbox = screen.getByLabelText(/Konfirmasi oleh atasan/i);

  // Uncheck kedua opsi
  if (employeeCheckbox.hasAttribute("checked")) await user.click(employeeCheckbox);
  if (managerCheckbox.hasAttribute("checked")) await user.click(managerCheckbox);

  await user.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Paling sedikit satu konfirmasi harus dipilih.");
});
```

## Risiko

- Apakah cuti <= 5 hari yang membutuhkan konfirmasi (GW-LV-KONFIRMASI-SPLIT) langsung berpindah status ke COMPLETED bila syarat konfirmasi terpenuhi, atau memerlukan trigger otomatis/pencatatan status eksplisit tersendiri?
- Apakah karyawan dapat mengirim laporan kembali kerja jika tanggal cuti dibatalkan atau berakhir sebelum waktu semestinya, dan bagaimana sistem menghitung batas tanggal mulai pengiriman laporan jika zona waktu berbeda?
- Bagaimana perilaku sistem jika cuti > 5 hari tetapi karyawan tidak pernah menyerahkan laporan (LV-036) atau HRD lupa mencatat kehadiran (LV-037)? BPMN belum mendefinisikan batas waktu (timeout/reminder) untuk penyelesaian kepulangan cuti.
- BPMN tidak menspesifikasikan apakah HRD dapat mencatat tanggal masuk kembali sebelum karyawan menyerahkan laporan, atau keduanya dapat dilakukan secara independen sebelum merge.
- Perhitungan waktu H+1 setelah tanggal selesai cuti pada klien mengandalkan perbandingan waktu lokal vs waktu UTC; perbedaan zona waktu pengguna dapat memengaruhi status aktivasi form laporan jika tidak diselaraskan dengan backend.
- BPMN tidak mendefinisikan tanggal default atau batasan rentang tanggal masuk kembali yang diinput oleh HRD; validasi saat ini diserahkan pada input tanggal standar browser dan backend.
- Jika batas waktu penyerahan laporan LV-036 menggunakan tanggal lokal pengguna yang berbeda dari zona waktu server, penentuan validitas H+1 setelah tanggal selesai cuti berpotensi mengalami selisih hari. Pengujian perlu mengunci time zone (UTC) pada mock waktu.
