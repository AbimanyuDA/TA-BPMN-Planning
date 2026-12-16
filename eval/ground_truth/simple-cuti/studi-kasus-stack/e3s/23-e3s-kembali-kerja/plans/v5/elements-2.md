# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_return_process.up.sql

Buat migrasi skema untuk alur kepulangan dan peran HRD

Menambahkan peran 'hrd' pada batasan tabel employees, memperbarui batasan status pada leave_requests agar mendukung status kepulangan ('COMPLETED'), serta menambahkan kolom konfigurasi konfirmasi atasan (require_employee_confirmation, require_manager_confirmation) dan data laporan/kehadiran kepulangan (return_report, return_date, employee_confirmed_at, manager_confirmed_at).

- Migrasi 000003_return_process.up.sql berhasil dieksekusi tanpa error.
- Kolom role pada employees menerima nilai 'hrd'.
- Kolom status pada leave_requests menerima nilai 'COMPLETED'.
- Kolom baru untuk konfirmasi dan laporan kembali kerja tersedia di leave_requests.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'COMPLETED'));

ALTER TABLE leave_requests
  ADD COLUMN require_employee_confirmation BOOLEAN NOT NULL DEFAULT FALSE,
  ADD COLUMN require_manager_confirmation BOOLEAN NOT NULL DEFAULT FALSE,
  ADD COLUMN return_report TEXT NOT NULL DEFAULT '' CHECK (char_length(return_report) <= 500),
  ADD COLUMN return_date DATE,
  ADD COLUMN employee_confirmed_at TIMESTAMPTZ,
  ADD COLUMN manager_confirmed_at TIMESTAMPTZ;
```

## S2 [db] CREATE backend/migrations/000003_return_process.down.sql

Buat migrasi rollback untuk alur kepulangan

Mengembalikan perubahan kolom pada leave_requests, mengembalikan CHECK constraint status leave_requests dan role employees seperti kondisi sebelumnya.

- Migrasi 000003_return_process.down.sql berhasil membatalkan perubahan migrasi up tanpa menyisakan error.

```sql
ALTER TABLE leave_requests
  DROP COLUMN IF EXISTS require_employee_confirmation,
  DROP COLUMN IF EXISTS require_manager_confirmation,
  DROP COLUMN IF EXISTS return_report,
  DROP COLUMN IF EXISTS return_date,
  DROP COLUMN IF EXISTS employee_confirmed_at,
  DROP COLUMN IF EXISTS manager_confirmed_at;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui selectRequest dan mapping domain untuk kolom kepulangan

Perbarui konstanta selectRequest di Store PostgreSQL untuk memilih kolom-kolom baru: require_employee_confirmation, require_manager_confirmation, return_report, return_date, employee_confirmed_at, manager_confirmed_at dan sesuaikan fungsi pemindaian (scan) baris hasil query.

- Query selectRequest membaca seluruh kolom baru terkait kepulangan.
- Fungsi pembaruan status kepulangan menyimpan data ke tabel leave_requests dan mencatat entri ke leave_events dalam satu transaksi.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       r.require_employee_confirmation, r.require_manager_confirmation, r.return_report,
       r.return_date, r.employee_confirmed_at, r.manager_confirmed_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) UpdateReturnProcess(ctx context.Context, req domain.LeaveRequest, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $1, return_report = $2, return_date = $3,
    employee_confirmed_at = $4, manager_confirmed_at = $5
WHERE id = $6`, req.Status, req.ReturnReport, req.ReturnDate, req.EmployeeConfirmedAt, req.ManagerConfirmedAt, req.ID)
		if err != nil {
			return err
		}
		return event(ctx, tx, req.ID, actorID, trace, req.Status, req)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · domain

Perbarui model domain LeaveRequest dan tambahkan logika transisi kepulangan

Perbarui konstanta Status (tambahkan StatusCompleted = "COMPLETED") dan Role (tambahkan RoleHRD = "hrd"). Perluas struct LeaveRequest dengan kolom-kolom baru: RequireEmployeeConfirmation, RequireManagerConfirmation, ReturnReport, ReturnDate, EmployeeConfirmedAt, ManagerConfirmedAt. Sesuaikan fungsi Decide agar saat cuti <= 5 hari dan disetujui, menerima konfigurasi konfirmasi (minimal salah satu harus true). Tambahkan fungsi domain untuk: SubmitReturnReport (LV-036, karyawan pengaju, teks <= 500 karakter, hanya dapat dikirim hari setelah end_date), RecordReturnDate (LV-037, role HRD, mengisi return_date), ConfirmReturnEmployee (LV-038, karyawan pengaju), dan ConfirmReturnManager (LV-039, manager). Setiap fungsi memeriksa apakah seluruh syarat kepulangan telah terpenuhi (jika cuti > 5 hari: laporan ada DAN tanggal kembali ada; jika <= 5 hari: semua konfirmasi yang disyaratkan terpenuhi) untuk mengubah status menjadi StatusCompleted.

- LeaveRequest memiliki kolom pelacakan kepulangan yang sesuai dengan migrasi db
- Pengajuan laporan kembali (LV-036) ditolak jika panjang karakter > 500 atau diajukan sebelum hari setelah end_date
- Pencatatan kehadiran (LV-037) hanya dapat dilakukan oleh role 'hrd'
- Konfirmasi <= 5 hari mewajibkan atasan memilih minimal salah satu konfirmasi (karyawan, atasan, atau keduanya)
- Status berubah menjadi COMPLETED saat seluruh prasyarat alur kepulangan terpenuhi

```go
const (
	StatusCompleted = "COMPLETED"
	RoleHRD         = "hrd"
	TraceReturnReport  = "RETURN_REPORT"
	TraceRecordReturn  = "RECORD_RETURN"
	TraceConfirmReturn = "CONFIRM_RETURN"
)

type LeaveRequest struct {
	// existing fields...
	RequireEmployeeConfirmation bool
	RequireManagerConfirmation  bool
	ReturnReport                string
	ReturnDate                  *time.Time
	EmployeeConfirmedAt         *time.Time
	ManagerConfirmedAt          *time.Time
}

func (r LeaveRequest) isReturnComplete() bool {
	if r.Days > 5 {
		return r.ReturnReport != "" && r.ReturnDate != nil
	}
	if r.RequireEmployeeConfirmation && r.EmployeeConfirmedAt == nil {
		return false
	}
	if r.RequireManagerConfirmation && r.ManagerConfirmedAt == nil {
		return false
	}
	return true
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui Service application untuk persetujuan bersyarat dan usecase kepulangan

Tambahkan tipe input ApproveInput (berisi RequireEmployeeConfirmation, RequireManagerConfirmation, Note) dan ubah/sesuaikan Review. Tambahkan method pada Service: SubmitReturnReport (LV-036), RecordReturnDate (LV-037), ConfirmReturnEmployee (LV-038), ConfirmReturnManager (LV-039). Setiap method memvalidasi aktor melalui s.actor(ctx, actorID), memuat request via s.Store.Request(ctx, requestID), memanggil logika domain yang sesuai, dan menyimpannya melalui Store.UpdateReturnProcess.

- Service menyediakan fungsi untuk SubmitReturnReport, RecordReturnDate, ConfirmReturnEmployee, dan ConfirmReturnManager
- Persetujuan cuti dengan durasi <= 5 hari menyimpan flag require_employee_confirmation dan require_manager_confirmation
- Pembaruan data kepulangan memanggil s.Store.UpdateReturnProcess dengan trace audit yang sesuai

```go
type ApproveInput struct {
	Note                        string `json:"note"`
	RequireEmployeeConfirmation bool   `json:"require_employee_confirmation"`
	RequireManagerConfirmation  bool   `json:"require_manager_confirmation"`
}

type ReturnReportInput struct {
	Report string `json:"report"`
}

type RecordReturnInput struct {
	ReturnDate string `json:"return_date"`
}

func (s Service) SubmitReturnReport(ctx context.Context, actorID, requestID, report string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := domain.SubmitReturnReport(req, actor, report, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	err = s.Store.UpdateReturnProcess(ctx, updated, actorID, domain.TraceReturnReport)
	return updated, err
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP untuk persetujuan konfiguratif dan tahapan kepulangan

Daftarkan rute HTTP baru di Handler.Register: POST /api/v1/leave-requests/{id}/return-report (LV-036), POST /api/v1/leave-requests/{id}/record-return (LV-037), POST /api/v1/leave-requests/{id}/confirm-return-employee (LV-038), dan POST /api/v1/leave-requests/{id}/confirm-return-manager (LV-039). Perbarui method approve untuk menerima payload JSON (ApproveInput) yang memuat konfigurasi konfirmasi untuk cuti <= 5 hari.

- Endpoint POST /api/v1/leave-requests/{id}/return-report tersedia dan menangani input laporan kembali
- Endpoint POST /api/v1/leave-requests/{id}/record-return menerima tanggal kehadiran dari HRD
- Endpoint konfirmasi karyawan dan konfirmasi atasan merespons dengan status 200 OK saat berhasil
- Endpoint approve dapat menerima konfigurasi require_employee_confirmation dan require_manager_confirmation

```go
func (h Handler) Register(mux *http.ServeMux) {
	// existing routes...
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.returnReport)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/record-return", h.recordReturn)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return-employee", h.confirmReturnEmployee)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return-manager", h.confirmReturnManager)
}

func (h Handler) returnReport(w http.ResponseWriter, r *http.Request) {
	var in application.ReturnReportInput
	if !decode(w, r, &in) { return }
	id := r.PathValue("id")
	res, err := h.Service.SubmitReturnReport(r.Context(), actor(r), id, in.Report)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · api

Tambahkan tipe data kepulangan dan fungsi pemanggilan API terkait di client

Perbarui interface LeaveRequest pada TypeScript agar memuat kolom-kolom baru (require_employee_confirmation, require_manager_confirmation, return_report, return_date, employee_confirmed_at, manager_confirmed_at) dan role 'hrd'. Ekspor fungsi client: submitReturnReport (LV-036), recordReturnDate (LV-037), confirmReturnEmployee (LV-038), dan confirmReturnManager (LV-039). Perbarui fungsi approveLeaveRequest untuk menerima konfigurasi konfirmasi kepulangan jika cuti <= 5 hari.

- Fungsi submitReturnReport, recordReturnDate, confirmReturnEmployee, dan confirmReturnManager tersedia di api.ts
- Interface LeaveRequest mencakup atribut kepulangan baru
- Semua panggilan API menyertakan header aktor yang sesuai

```ts
export interface ApproveLeaveInput {
  note?: string;
  require_employee_confirmation?: boolean;
  require_manager_confirmation?: boolean;
}

export function submitReturnReport(actorId: string, id: string, report: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/return-report`, actorId, { method: "POST", body: JSON.stringify({ report }) });
}

export function recordReturnDate(actorId: string, id: string, returnDate: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/record-return`, actorId, { method: "POST", body: JSON.stringify({ return_date: returnDate }) });
}

export function confirmReturnEmployee(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/confirm-return-employee`, actorId, { method: "POST" });
}

export function confirmReturnManager(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/confirm-return-manager`, actorId, { method: "POST" });
}
```

## S8 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Perbarui STATUS_LABEL untuk mendukung status COMPLETED

Tambahkan label untuk status baru COMPLETED ('Selesai') pada pemetaan STATUS_LABEL sehingga data cuti yang telah selesai diproses ditampilkan dengan benar pada tabel dan kartu antarmuka.

- STATUS_LABEL memiliki kunci 'COMPLETED' dengan teks label 'Selesai'
- TypeScript tidak melaporkan type error untuk Record<LeaveStatus, string>

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  COMPLETED: "Selesai",
};

```

## S9 [style] MODIFY frontend/features/leave/leave.css · .leave-status--completed

Tambahkan kelas style status completed dan kontrol kepulangan

Tambahkan styling untuk .leave-status--completed serta kelas pembantu untuk form konfirmasi/kepulangan seperti checkbox group atasan saat approval dan panel form tindakan kepulangan.

- Elemen dengan class .leave-status--completed memiliki kontras warna teks dan background yang sesuai
- .leave-checkbox-group dan .leave-action-card tersusun rapi tanpa merusak tata letak mobile atau desktop

```css
.leave-status--completed {
  color: #1a4f7c;
  background: #e2effa;
}

.leave-checkbox-group {
  display: grid;
  gap: 8px;
  margin: 4px 0;
}

.leave-checkbox-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}

.leave-checkbox-label input[type="checkbox"] {
  width: auto;
}

.leave-action-card {
  display: grid;
  gap: 12px;
  padding-top: 12px;
  border-top: 1px dashed var(--color-line);
}

```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui form persetujuan manajer untuk memilih konfirmasi kepulangan

Pada ReviewItem (LV-002 / GW-LV-KONFIRMASI-SPLIT), jika permintaan cuti bernilai 5 hari atau kurang (request.days <= 5), tampilkan checkbox pilihan siapa yang mengonfirmasi kepulangan (karyawan, atasan, atau keduanya). Pastikan validasi bahwa minimal satu checkbox harus dicentang sebelum menyetujui, lalu kirim opsi require_employee_confirmation dan require_manager_confirmation ke approveLeaveRequest.

- Jika request.days <= 5, form menampilkan pilihan konfirmasi karyawan dan konfirmasi atasan
- Jika atasan tidak memilih keduanya saat approve, muncul error validasi lokal dan request tidak dikirim
- approveLeaveRequest dipanggil dengan payload ApproveLeaveInput yang sesuai

```tsx
  const isShort = request.days <= 5;
  const [requireEmp, setRequireEmp] = useState(true);
  const [requireMgr, setRequireMgr] = useState(false);

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "approve" && isShort && !requireEmp && !requireMgr) {
      setError("Pilih minimal satu pihak untuk mengonfirmasi kepulangan.");
      return;
    }
    setBusy(true);
    try {
      const decided = decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, {
            note,
            require_employee_confirmation: isShort ? requireEmp : false,
            require_manager_confirmation: isShort ? requireMgr : false,
          })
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

Buat komponen panel tindakan kepulangan karyawan, HRD, dan atasan

Buat komponen LeaveReturnActions untuk menampilkan tugas kepulangan sesuai aktor dan peran:
1. Karyawan (LV-036): Mengisi laporan kembali kerja (maks 500 karakter), hanya aktif jika tanggal hari ini >= sehari setelah endDate dan request.days > 5 serta laporan belum terisi.
2. Karyawan (LV-038): Tombol 'Konfirmasi kembali bekerja' jika cuti <= 5 hari, require_employee_confirmation bernilai true, dan belum dikonfirmasi.
3. HRD (LV-037): Form input tanggal masuk kembali (return_date) untuk cuti > 5 hari yang belum memiliki tanggal kembali.
4. Atasan (LV-039): Tombol 'Konfirmasi kehadiran karyawan' jika cuti <= 5 hari, require_manager_confirmation bernilai true, dan belum dikonfirmasi.
Panggil API yang sesuai (submitReturnReport, recordReturnDate, confirmReturnEmployee, confirmReturnManager) dan perbarui state melalui callback onUpdated.

- Karyawan melihat form laporan kembali kerja hanya untuk cuti > 5 hari yang berstatus APPROVED
- HRD melihat input tanggal masuk kembali hanya untuk cuti > 5 hari yang berstatus APPROVED
- Karyawan dan atasan melihat tombol konfirmasi kembali hanya untuk cuti <= 5 hari jika disyaratkan
- Setelah pemanggilan API sukses, data permintaan cuti terbarui dan komponen memicu onUpdated

```tsx
"use client";
import { useState, type FormEvent } from "react";
import { APIError, LeaveRequest, Employee, submitReturnReport, recordReturnDate, confirmReturnEmployee, confirmReturnManager } from "@/lib/api";

export function LeaveReturnActions({ actor, request, onUpdated }: { actor: Employee; request: LeaveRequest; onUpdated: (req: LeaveRequest) => void }) {
  const [report, setReport] = useState("");
  const [returnDate, setReturnDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const isShort = request.days <= 5;
  const isOwner = actor.id === request.employeeId;
  const isHRD = actor.role === "hrd";
  const isManager = actor.role === "manager" && !isOwner;

  const canSubmitReport = isOwner && !isShort && !request.returnReport;
  const canRecordHRD = isHRD && !isShort && !request.returnDate;
  const canConfirmEmp = isOwner && isShort && request.requireEmployeeConfirmation && !request.employeeConfirmedAt;
  const canConfirmMgr = isManager && isShort && request.requireManagerConfirmation && !request.managerConfirmedAt;

  if (!canSubmitReport && !canRecordHRD && !canConfirmEmp && !canConfirmMgr) return null;

  return (
    <div className="leave-action-card">
      {canSubmitReport && (
        <form onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true); setError(null);
          try { onUpdated(await submitReturnReport(actor.id, request.id, report)); }
          catch (err) { setError(err instanceof APIError ? err.message : "Gagal kirim laporan"); }
          finally { setBusy(false); }
        }}>
          <label>Laporan Kembali Kerja (maks 500 karakter)
            <textarea maxLength={500} required value={report} onChange={(e) => setReport(e.target.value)} />
          </label>
          <button className="leave-button" disabled={busy} type="submit">Kirim Laporan</button>
        </form>
      )}
      {canRecordHRD && (
        <form onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true); setError(null);
          try { onUpdated(await recordReturnDate(actor.id, request.id, returnDate)); }
          catch (err) { setError(err instanceof APIError ? err.message : "Gagal catat kehadiran"); }
          finally { setBusy(false); }
        }}>
          <label>Tanggal Masuk Kembali
            <input type="date" required value={returnDate} onChange={(e) => setReturnDate(e.target.value)} />
          </label>
          <button className="leave-button" disabled={busy} type="submit">Catat Kehadiran (HRD)</button>
        </form>
      )}
      {canConfirmEmp && (
        <button className="leave-button" disabled={busy} onClick={async () => {
          setBusy(true); setError(null);
          try { onUpdated(await confirmReturnEmployee(actor.id, request.id)); }
          catch (err) { setError(err instanceof APIError ? err.message : "Gagal konfirmasi"); }
          finally { setBusy(false); }
        }}>Konfirmasi Kembali Bekerja</button>
      )}
      {canConfirmMgr && (
        <button className="leave-button" disabled={busy} onClick={async () => {
          setBusy(true); setError(null);
          try { onUpdated(await confirmReturnManager(actor.id, request.id)); }
          catch (err) { setError(err instanceof APIError ? err.message : "Gagal konfirmasi"); }
          finally { setBusy(false); }
        }}>Konfirmasi Kehadiran Karyawan</button>
      )}
      {error && <p className="leave-error">{error}</p>}
    </div>
  );
}

```

## S12 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Tampilkan rincian status kepulangan dan aksi pada daftar cuti

Perluas LeaveList dengan menerima props actor dan callback onUpdated. Tampilkan informasi progres kepulangan (misalnya: 'Menunggu Laporan' / 'Menunggu HRD' / 'Menunggu Konfirmasi') di baris tabel atau di bawahnya, dan render LeaveReturnActions pada baris permintaan yang berstatus 'APPROVED'.

- Tabel menampilkan kolom dan status cuti termasuk 'COMPLETED' jika sudah selesai
- LeaveReturnActions dirender untuk setiap baris cuti berstatus APPROVED jika actor dan onUpdated tersedia
- Daftar memperbarui tampilan secara reaktif saat ada aksi kepulangan yang diselesaikan

```tsx
import type { LeaveRequest, Employee } from "@/lib/api";
import { LeaveReturnActions } from "./leave-return-actions";

interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee?: boolean;
  actor?: Employee;
  onUpdated?: (updated: LeaveRequest) => void;
}

// di dalam LeaveList map tr:
<tr key={r.id}>
  {showEmployee && <td>{r.employeeName}</td>}
  <td>{formatRange(r.startDate, r.endDate)}</td>
  <td>{r.days}</td>
  <td>
    <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
    {r.status === "APPROVED" && actor && onUpdated && (
      <LeaveReturnActions actor={actor} request={r} onUpdated={onUpdated} />
    )}
  </td>
  <td className="leave-muted">{r.reviewNote || "—"}</td>
</tr>

```

## S13 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan peran HRD dan pembaruan kepulangan pada workspace

Perbarui LeaveWorkspace untuk mendukung pengguna dengan role 'hrd' (misal label 'HRD' di pemilih akun), serta teruskan objek actor dan handler onUpdated (reload atau penggantian state lokal) ke komponen LeaveList.

- Pengguna dengan peran 'hrd' dapat dipilih pada dropdown 'Masuk sebagai'
- Judul daftar dan visibilitas kolom karyawan menyesuaikan peran HRD
- Aksi kepulangan memperbarui daftar cuti seketika tanpa perlu memuat ulang seluruh halaman

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const isHRD = actor?.role === "hrd";

  const handleUpdated = useCallback((updated: LeaveRequest) => {
    setRequests((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
  }, []);

  // saat render LeaveList:
  <LeaveList
    title={isHRD ? "Semua Permintaan Cuti (HRD)" : manager ? "Semua Permintaan Cuti" : "Permintaan Cuti Saya"}
    requests={requests}
    showEmployee={manager || isHRD}
    actor={actor}
    onUpdated={handleUpdated}
  />

```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock Store untuk mendukung role HRD dan method UpdateReturnProcess

Tambahkan pengguna berpe ran HRD (misal 'e-siti' dengan role RoleHRD) ke dalam NewStore agar dapat digunakan pada pengujian aktor HRD. Tambahkan implementasi method UpdateReturnProcess(ctx context.Context, r domain.LeaveRequest, actorID string, trace string) error pada struct Store agar kompatibel dengan interface Store dan Service yang telah diperbarui.

- Store in-memory menyediakan akun peran HRD ('e-siti')
- UpdateReturnProcess memperbarui entri s.Saved dan mencatat event trace ke s.Log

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

func (s *Store) UpdateReturnProcess(_ context.Context, r domain.LeaveRequest, actorID, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

## S15 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestReturnProcessRules

Uji aturan domain alur kepulangan dan verifikasi transisi status COMPLETED

Tambahkan unit test domain untuk memvalidasi: 1) Atasan memilih minimal 1 opsi konfirmasi saat cuti <= 5 hari (Decide menolak jika keduanya false); 2) SubmitReturnReport hanya dapat dikirim oleh karyawan pemohon, teks <= 500 karakter, dan hanya pada hari setelah tanggal selesai cuti; 3) RecordReturnDate hanya bisa dipanggil oleh peran HRD; 4) ConfirmReturnEmployee dan ConfirmReturnManager; 5) Transisi status menjadi COMPLETED saat semua persyaratan kepulangan terpenuhi (cuti > 5 hari membutuhkan laporan + tanggal kembali HRD; cuti <= 5 hari membutuhkan konfirmasi sesuai konfigurasi saat disetujui).

- Persetujuan cuti <= 5 hari tanpa memilih konfirmasi menghasilkan error validasi
- SubmitReturnReport sebelum h+1 tanggal akhir cuti ditolak
- Pengisian laporan melebihi 500 karakter ditolak
- RecordReturnDate oleh non-HRD ditolak
- Status berubah menjadi COMPLETED saat seluruh persyaratan kepulangan terpenuhi

```go
func TestReturnProcessForShortAndLongLeaves(t *testing.T) {
	siti := Employee{ID: "e-siti", Name: "Siti", Role: RoleHRD}
	rShort, _ := NewRequest(rina, day(17), day(19), "Acara", now) // 3 days
	rLong, _ := NewRequest(rina, day(1), day(10), "Liburan", now)  // 10 days

	// Short leave approval validation
	_, err := Decide(rShort, budi, DecisionApprove, "ok", now, false, false)
	if err == nil {
		t.Fatal("want error when no confirmation chosen for <= 5 days")
	}
	appShort, _ := Decide(rShort, budi, DecisionApprove, "ok", now, true, false)
	if appShort.Status != StatusApproved {
		t.Fatalf("want APPROVED, got %v", appShort.Status)
	}
	// Confirm short
	doneShort, err := ConfirmReturnEmployee(appShort, rina, now)
	if err != nil || doneShort.Status != StatusCompleted {
		t.Fatalf("want COMPLETED, got %v (err %v)", doneShort.Status, err)
	}

	// Long leave approval
	appLong, _ := Decide(rLong, budi, DecisionApprove, "ok", now, false, false)
	beforeEnd := day(10)
	dayAfter := day(11)
	_, err = SubmitReturnReport(appLong, rina, "Ringkasan", beforeEnd)
	if err == nil {
		t.Fatal("report should only be allowed after end date")
	}
	repLong, err := SubmitReturnReport(appLong, rina, "Ringkasan kepulangan", dayAfter)
	if err != nil || repLong.Status != StatusApproved {
		t.Fatalf("expected APPROVED pending HRD, got %v", repLong.Status)
	}
	retDate := day(11)
	doneLong, err := RecordReturnDate(repLong, siti, retDate, dayAfter)
	if err != nil || doneLong.Status != StatusCompleted {
		t.Fatalf("want COMPLETED once report and HRD date present, got %v", doneLong.Status)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/application/service_test.go · TestReturnProcessService

Uji service application untuk persetujuan dengan konfirmasi dan tahapan kepulangan

Tambahkan unit test Service untuk menguji eksekusi usecase persetujuan (dengan ApproveInput opsi konfirmasi), SubmitReturnReport (LV-036), RecordReturnDate (LV-037), ConfirmReturnEmployee (LV-038), dan ConfirmReturnManager (LV-039). Pastikan trace event dan status yang tersimpan di Store sesuai spesifikasi.

- Review persetujuan berhasil mencatat status APPROVED
- SubmitReturnReport berhasil mengupdate teks laporan dan trace RETURN_REPORT
- RecordReturnDate oleh aktor HRD berhasil mencatat return_date dan mengubah status ke COMPLETED bila laporan sudah ada

```go
func TestServiceReturnProcess(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	ctx := context.Background()

	// Buat dan setujui cuti > 5 hari (8 hari)
	req, err := svc.Submit(ctx, "e-rina", SubmitInput{StartDate: "2026-11-01", EndDate: "2026-11-08", Reason: "Pulang kampung"})
	if err != nil { t.Fatal(err) }

	_, err = svc.Review(ctx, "e-budi", req.ID, domain.DecisionApprove, ApproveInput{Note: "OK"})
	if err != nil { t.Fatal(err) }

	// Karyawan serahkan laporan kepulangan (LV-036)
	rep, err := svc.SubmitReturnReport(ctx, "e-rina", req.ID, "Laporan selesai pekerjaan")
	if err != nil { t.Fatalf("submit report: %v", err) }
	if rep.ReturnReport != "Laporan selesai pekerjaan" {
		t.Fatalf("unexpected report: %v", rep.ReturnReport)
	}

	// HRD catat kehadiran kembali (LV-037)
	done, err := svc.RecordReturnDate(ctx, "e-siti", req.ID, "2026-11-09")
	if err != nil { t.Fatalf("record return date: %v", err) }
	if done.Status != domain.StatusCompleted {
		t.Fatalf("want COMPLETED, got %v", done.Status)
	}
}
```

## S17 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestReturnEndpoints

Uji endpoint HTTP untuk alur kepulangan cuti

Tambahkan pengujian integration-level HTTP handler untuk endpoint baru: POST /api/v1/leave-requests/{id}/return-report, POST /api/v1/leave-requests/{id}/record-return, POST /api/v1/leave-requests/{id}/confirm-return-employee, dan POST /api/v1/leave-requests/{id}/confirm-return-manager. Periksa status HTTP 200 OK serta payload respons.

- Endpoint approve menerima opsi konfirmasi JSON dan mengembalikan 200 OK
- Endpoint POST /api/v1/leave-requests/{id}/confirm-return-employee mengembalikan 200 OK dan status COMPLETED

```go
func TestReturnProcessEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	// Buat cuti 3 hari
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Approve dengan require_employee_confirmation = true
	approveBody := `{"note":"ok","require_employee_confirmation":true,"require_manager_confirmation":false}`
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", approveBody)
	if code != http.StatusOK { t.Fatalf("approve status: %d", code) }

	// Konfirmasi kepulangan karyawan (LV-038)
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/confirm-return-employee", "e-rina", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "COMPLETED" {
		t.Fatalf("confirm return employee failed: %d %v", code, body)
	}
}
```

## S18 [test] MODIFY backend/internal/leave/adapter/postgres/store_test.go · TestUpdateReturnProcessStore

Uji persistensi Store PostgreSQL untuk kolom kepulangan dan UpdateReturnProcess

Perbarui TestCreateDecideAndTrace atau tambahkan pengujian integrasi database untuk memvalidasi pemanggilan Store.UpdateReturnProcess. Pastikan nilai return_report, return_date, employee_confirmed_at, manager_confirmed_at, dan status COMPLETED tersimpan dan dapat dibaca kembali via Store.Request.

- UpdateReturnProcess berhasil mengeksekusi update pada kolom kepulangan
- Request membaca kembali data return_report, return_date, dan status COMPLETED secara akurat

```go
func TestStoreReturnProcessPersistence(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	now := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	rina, _ := store.Employee(ctx, "e-rina")

	req, _ := domain.NewRequest(rina, time.Date(2026, 11, 17, 0, 0, 0, 0, time.UTC), time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC), "Acara keluarga", now)
	created, err := store.Create(ctx, req, domain.TraceSubmit)
	if err != nil { t.Fatal(err) }

	retDate := time.Date(2026, 11, 20, 0, 0, 0, 0, time.UTC)
	created.Status = domain.StatusCompleted
	created.ReturnReport = "Laporan tugas selesai"
	created.ReturnDate = &retDate
	err = store.UpdateReturnProcess(ctx, created, "e-siti", domain.TraceRecordReturn)
	if err != nil { t.Fatalf("UpdateReturnProcess: %v", err) }

	loaded, err := store.Request(ctx, created.ID)
	if err != nil || loaded.Status != domain.StatusCompleted || loaded.ReturnReport != "Laporan tugas selesai" || loaded.ReturnDate == nil {
		t.Fatalf("loaded request invalid: %+v (err: %v)", loaded, err)
	}
}
```

## S19 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Uji antarmuka LeaveReviewPanel untuk opsi konfirmasi kepulangan cuti pendek

Perbarui unit test LeaveReviewPanel untuk memverifikasi pemilihan konfirmasi saat meninjau cuti <= 5 hari (GW-LV-KONFIRMASI-SPLIT). Pastikan jika semua checkbox konfirmasi tidak dicentang saat persetujuan, muncul pesan error validasi dan approveLeaveRequest tidak dipanggil. Verifikasi bahwa opsi require_employee_confirmation dan require_manager_confirmation diteruskan ke fungsi approveLeaveRequest.

- Menampilkan pesan validasi jika persetujuan cuti <= 5 hari diajukan tanpa konfirmasi kepulangan terpilih
- Mengirim payload konfigurasi konfirmasi saat disetujui

```tsx
it("requires at least one confirmation party when approving leave <= 5 days", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);

  const empCheckbox = screen.getByLabelText(/Karyawan mengonfirmasi/i);
  await userEvent.click(empCheckbox); // Uncheck default checked

  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu pihak untuk mengonfirmasi kepulangan.");
  expect(approve).not.toHaveBeenCalled();

  await userEvent.click(empCheckbox);
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("e-budi", "r1", expect.objectContaining({
    require_employee_confirmation: true,
    require_manager_confirmation: false,
  }));
});
```

## S20 [test] CREATE frontend/features/leave/leave-return-actions.test.tsx · LeaveReturnActions

Buat unit test untuk komponen LeaveReturnActions

Buat test suite untuk LeaveReturnActions guna menguji perilaku tampilan dan aksi kepulangan: 1) Form laporan kembali kerja (LV-036) tampil untuk karyawan pengaju pada cuti > 5 hari dan memanggil submitReturnReport; 2) Form input tanggal kembali (LV-037) tampil untuk user peran HRD dan memanggil recordReturnDate; 3) Tombol konfirmasi karyawan (LV-038) tampil jika require_employee_confirmation bernilai true dan memanggil confirmReturnEmployee; 4) Tombol konfirmasi atasan (LV-039) tampil untuk manajer jika require_manager_confirmation bernilai true dan memanggil confirmReturnManager.

- Form input laporan terisi dan memanggil submitReturnReport untuk karyawan pada cuti > 5 hari
- Form input tanggal kembali memanggil recordReturnDate untuk pengguna HRD
- Panggilan API yang berhasil meneruskan data hasil ke callback onUpdated

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnActions } from "./leave-return-actions";

const employeeActor: api.Employee = { id: "e-rina", name: "Rina", role: "employee" };
const hrdActor: api.Employee = { id: "e-siti", name: "Siti", role: "hrd" };
const longReq: api.LeaveRequest = {
  id: "r-long", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-01T00:00:00Z", endDate: "2026-11-08T00:00:00Z", days: 8,
  reason: "Cuti panjang", status: "APPROVED", createdAt: "2026-11-01T00:00:00Z",
  requireEmployeeConfirmation: false, requireManagerConfirmation: false,
  returnReport: "", returnDate: null, employeeConfirmedAt: null, managerConfirmedAt: null,
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnActions", () => {
  it("allows employee to submit return report for leave > 5 days", async () => {
    const submitSpy = vi.spyOn(api, "submitReturnReport").mockResolvedValue({ ...longReq, returnReport: "Selesai" });
    const onUpdated = vi.fn();
    render(<LeaveReturnActions actor={employeeActor} request={longReq} onUpdated={onUpdated} />);

    const input = screen.getByLabelText(/Laporan Kembali Kerja/i);
    await userEvent.type(input, "Tugas di luar kota selesai");
    await userEvent.click(screen.getByRole("button", { name: /Kirim Laporan/i }));

    expect(submitSpy).toHaveBeenCalledWith("e-rina", "r-long", "Tugas di luar kota selesai");
    expect(onUpdated).toHaveBeenCalled();
  });

  it("allows HRD to record return date for leave > 5 days", async () => {
    const recordSpy = vi.spyOn(api, "recordReturnDate").mockResolvedValue({ ...longReq, returnDate: "2026-11-09" });
    render(<LeaveReturnActions actor={hrdActor} request={longReq} onUpdated={vi.fn()} />);

    const dateInput = screen.getByLabelText(/Tanggal Masuk Kembali/i);
    await userEvent.type(dateInput, "2026-11-09");
    await userEvent.click(screen.getByRole("button", { name: /Simpan Tanggal/i }));

    expect(recordSpy).toHaveBeenCalledWith("e-siti", "r-long", "2026-11-09");
  });
});
```

## Risiko

- BPMN tidak menjelaskan apakah karyawan dan atasan dapat mengonfirmasi kembali bekerja sebelum tanggal selesai cuti terlewati atau apakah tanggal selesai cuti harus sudah berlalu.
- BPMN belum menspesifikasikan batas waktu maksimal penyerahan laporan kembali kerja (LV-036) dan pencatatan kehadiran oleh HRD (LV-037).
- Apakah pelaporan kembali (LV-036) memiliki batas waktu kedaluwarsa setelah tanggal selesai cuti terlewati?
- Apakah HRD dapat mencatat tanggal kembali (LV-037) yang berbeda dari tanggal rencana selesai cuti (misal kembali lebih awal atau terlambat) tanpa proses perpanjangan formal?
- BPMN menyatakan bahwa laporan kembali kerja (LV-036) baru bisa dikirim mulai hari setelah tanggal selesai cuti; jika waktu lokal browser berbeda zona waktu dengan UTC tanggal selesai backend, validasi frontend mungkin berbeda dan harus dipastikan konsisten dengan backend.
- Apakah pengajuan laporan kembali kerja oleh karyawan (LV-036) memiliki tenggat waktu maksimal setelah tanggal akhir cuti, atau hanya batas awal mulai hari setelah tanggal selesai cuti?
