# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_return_from_leave.up.sql

Buat migrasi skema database untuk mendukung alur kepulangan cuti dan peran HRD

Menambahkan peran 'hrd' pada tabel employees. Memperbarui CHECK constraint status pada leave_requests untuk menyertakan status baru (misal 'AWAITING_RETURN' dan 'COMPLETED'). Menambahkan kolom baru pada leave_requests untuk alur konfirmasi dan pelaporan kepulangan: return_report_summary, return_report_submitted_at, hr_return_date, hr_recorded_by, hr_recorded_at, req_confirm_employee, req_confirm_manager, emp_confirmed_at, mgr_confirmed_at, mgr_confirmed_by.

- Migrasi 000003_return_from_leave.up.sql berhasil dieksekusi tanpa error.
- Role 'hrd' diizinkan masuk ke tabel employees.
- Status 'AWAITING_RETURN' dan 'COMPLETED' diizinkan pada tabel leave_requests.
- Kolom-kolom pendukung laporan kembali kerja, tanggal HRD, dan konfirmasi kepulangan terpasang pada tabel leave_requests.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'AWAITING_RETURN', 'COMPLETED'));

ALTER TABLE leave_requests
    ADD COLUMN req_confirm_employee BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN req_confirm_manager BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN return_report_summary TEXT CHECK (return_report_summary IS NULL OR char_length(return_report_summary) <= 500),
    ADD COLUMN return_report_submitted_at TIMESTAMPTZ,
    ADD COLUMN hr_return_date DATE,
    ADD COLUMN hr_recorded_by TEXT REFERENCES employees(id),
    ADD COLUMN hr_recorded_at TIMESTAMPTZ,
    ADD COLUMN emp_confirmed_at TIMESTAMPTZ,
    ADD COLUMN mgr_confirmed_at TIMESTAMPTZ,
    ADD COLUMN mgr_confirmed_by TEXT REFERENCES employees(id);
```

## S2 [db] CREATE backend/migrations/000003_return_from_leave.down.sql

Buat rollback migrasi untuk skema kepulangan cuti

Menghapus kolom-kolom baru yang ditambahkan pada leave_requests dan mengembalikan batasan CHECK status serta role employees ke bentuk semula.

- Migrasi down berhasil di-rollback tanpa sisa kolom baru atau kegagalan relasi pada PostgreSQL.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS req_confirm_employee,
    DROP COLUMN IF EXISTS req_confirm_manager,
    DROP COLUMN IF EXISTS return_report_summary,
    DROP COLUMN IF EXISTS return_report_submitted_at,
    DROP COLUMN IF EXISTS hr_return_date,
    DROP COLUMN IF EXISTS hr_recorded_by,
    DROP COLUMN IF EXISTS hr_recorded_at,
    DROP COLUMN IF EXISTS emp_confirmed_at,
    DROP COLUMN IF EXISTS mgr_confirmed_at,
    DROP COLUMN IF EXISTS mgr_confirmed_by;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui select query dan tambahkan method transaksi penyelesaian kepulangan cuti

Modifikasi selectRequest untuk memuat kolom-kolom baru kepulangan cuti dan konfigurasi konfirmasi. Tambahkan fungsi/metode repository di Store: SubmitReturnReport (LV-036), RecordHRReturn (LV-037), ConfirmEmployeeReturn (LV-038), dan ConfirmManagerReturn (LV-039). Setiap mutasi memvalidasi status dan mengecek apakah prasyarat kepulangan sudah terpenuhi untuk mengubah status menjadi 'COMPLETED', serta menuliskan riwayat ke leave_events menggunakan fungsi helper event().

- Store membaca seluruh atribut kepulangan cuti baru saat memanggil query selectRequest.
- Store.SubmitReturnReport mengunci status AWAITING_RETURN dan mengubah status menjadi COMPLETED jika HRD sudah mencatat kehadiran kembali.
- Setiap operasi kepulangan cuti merekam entri leave_events baru dengan actor_id dan trace yang sesuai.

```go
func (s Store) SubmitReturnReport(ctx context.Context, id, actorID, summary string, submittedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET return_report_summary = $2, return_report_submitted_at = $3,
    status = CASE WHEN days > 5 AND hr_return_date IS NOT NULL THEN 'COMPLETED' ELSE status END
WHERE id::text = $1 AND employee_id = $4 AND return_report_submitted_at IS NULL AND status = 'AWAITING_RETURN'`,
			id, summary, submittedAt, actorID)
		if err != nil {
			return fmt.Errorf("submit return report: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "REPORT_SUBMITTED", summary)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui domain LeaveRequest dengan entitas status baru, peran hrd, trace baru, dan validasi penyelesaian cuti

Tambahkan konstanta RoleHRD = "hrd", StatusAwaitingReturn = "AWAITING_RETURN", StatusCompleted = "COMPLETED". Tambahkan trace TraceReturnReport = "LV-036", TraceRecordHRReturn = "LV-037", TraceConfirmEmployee = "LV-038", TraceConfirmManager = "LV-039". Tambahkan atribut pada struct LeaveRequest untuk menampung flag konfirmasi (ReqConfirmEmployee, ReqConfirmManager), laporan kembali kerja (ReturnReportSummary, ReturnReportSubmittedAt), kepulangan HRD (HRReturnDate, HRRecordedBy, HRRecordedAt), dan konfirmasi kembali (EmpConfirmedAt, MgrConfirmedAt, MgrConfirmedBy). Modifikasi fungsi Decide agar cuti yang disetujui (DecisionApprove) bertransisi ke StatusAwaitingReturn (bukan selesai), serta tambahkan fungsi pembantu atau validasi untuk alur LV-036, LV-037, LV-038, dan LV-039 (misal pengecekan laporan LV-036 max 500 karakter dan tidak boleh sebelum hari setelah tanggal selesai cuti).

- Konstanta status, role hrd, dan trace baru didefinisikan di package domain.
- Struct LeaveRequest memuat field-field kepulangan baru yang cocok dengan database.
- Cuti yang disetujui bertransisi ke status AWAITING_RETURN.

```go
const (
	RoleHRD = "hrd"
	StatusAwaitingReturn = "AWAITING_RETURN"
	StatusCompleted      = "COMPLETED"

	TraceReturnReport    = "LV-036"
	TraceRecordHRReturn  = "LV-037"
	TraceConfirmEmployee = "LV-038"
	TraceConfirmManager  = "LV-039"
)

var (
	ErrReportTooEarly = errors.New("laporan hanya dapat dikirim mulai hari setelah cuti selesai")
	ErrReportTooLong  = errors.New("laporan maksimal 500 karakter")
	ErrRequireAtLeastOneConfirm = errors.New("minimal satu konfirmasi harus dipilih")
)

type LeaveRequest struct {
	// existing fields...
	ReqConfirmEmployee       bool       `json:"reqConfirmEmployee"`
	ReqConfirmManager        bool       `json:"reqConfirmManager"`
	ReturnReportSummary      *string    `json:"returnReportSummary,omitempty"`
	ReturnReportSubmittedAt  *time.Time `json:"returnReportSubmittedAt,omitempty"`
	HRReturnDate             *time.Time `json:"hrReturnDate,omitempty"`
	HRRecordedBy             *string    `json:"hrRecordedBy,omitempty"`
	HRRecordedAt             *time.Time `json:"hrRecordedAt,omitempty"`
	EmpConfirmedAt           *time.Time `json:"empConfirmedAt,omitempty"`
	MgrConfirmedAt           *time.Time `json:"mgrConfirmedAt,omitempty"`
	MgrConfirmedBy           *string    `json:"mgrConfirmedBy,omitempty"`
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui Service Review dan tambahkan usecase SubmitReturnReport, RecordHRReturn, ConfirmEmployeeReturn, ConfirmManagerReturn

Perbarui Review (LV-002) agar menerima opsi konfirmasi (confirmEmployee, confirmManager) saat cuti <= 5 hari (memvalidasi minimal satu opsi dipilih jika disetujui). Tambahkan method pada Service:
1. SubmitReturnReport (LV-036): dipanggil oleh karyawan pemilik cuti (RoleEmployee), memvalidasi waktu pengiriman harus > end_date cuti dan panjang ringkasan <= 500 karakter.
2. RecordHRReturn (LV-037): dipanggil oleh actor dengan RoleHRD untuk mencatat tanggal masuk kembali.
3. ConfirmEmployeeReturn (LV-038): dipanggil oleh karyawan pemilik cuti.
4. ConfirmManagerReturn (LV-039): dipanggil oleh atasan.

- SubmitReturnReport menolak laporan yang dikirim sebelum hari setelah tanggal selesai cuti.
- SubmitReturnReport membatasi panjang ringkasan maksimal 500 karakter.
- RecordHRReturn hanya mengizinkan aktor dengan peran 'hrd'.
- Review untuk cuti <= 5 hari memvalidasi minimal salah satu dari konfirmasi karyawan atau atasan aktif.

```go
type ApproveInput struct {
	Note            string `json:"note"`
	ConfirmEmployee bool   `json:"confirmEmployee"`
	ConfirmManager  bool   `json:"confirmManager"`
}

func (s Service) SubmitReturnReport(ctx context.Context, actorID, id, summary string) error {
	req, err := s.Store.Request(ctx, id)
	if err != nil { return err }
	act, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if act.ID != req.EmployeeID { return domain.ErrForbidden }
	if s.Now().Before(req.EndDate.AddDate(0, 0, 1)) { return domain.ErrReportTooEarly }
	if len([]rune(summary)) > 500 { return domain.ErrReportTooLong }
	return s.Store.SubmitReturnReport(ctx, id, actorID, summary, s.Now(), domain.TraceReturnReport)
}

func (s Service) RecordHRReturn(ctx context.Context, actorID, id string, returnDate time.Time) error {
	act, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if act.Role != domain.RoleHRD { return domain.ErrForbidden }
	return s.Store.RecordHRReturn(ctx, id, actorID, returnDate, s.Now(), domain.TraceRecordHRReturn)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP untuk alur persetujuan dengan opsi konfirmasi dan langkah-langkah kepulangan

Perbarui Register() untuk menambahkan rute-rute baru:
- POST /api/v1/leave-requests/{id}/return-report (LV-036)
- POST /api/v1/leave-requests/{id}/hr-record (LV-037)
- POST /api/v1/leave-requests/{id}/confirm-return/employee (LV-038)
- POST /api/v1/leave-requests/{id}/confirm-return/manager (LV-039)
Perbarui handler approve untuk menerima payload JSON (ApproveInput) yang memuat note dan pilihan flag konfirmasi jika cuti <= 5 hari. Implementasikan masing-masing handler method yang mem-parsing input, memanggil service usecase terkait, dan mengembalikan respons JSON.

- Rute baru untuk submit-return-report, hr-record, confirm-return/employee, dan confirm-return/manager terdaftar pada mux.
- Endpoint mengembalikan status 200 OK saat berhasil.
- Handler mem-parsing X-Actor-Id dan body request sesuai format JSON.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.submitReturnReport) // LV-036
mux.HandleFunc("POST /api/v1/leave-requests/{id}/hr-record", h.recordHRReturn)          // LV-037
mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return/employee", h.confirmReturnEmployee) // LV-038
mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return/manager", h.confirmReturnManager)   // LV-039

func (h Handler) submitReturnReport(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var in struct{ Summary string `json:"summary"` }
	if !decode(w, r, &in) { return }
	if err := h.Service.SubmitReturnReport(r.Context(), actor(r), id, in.Summary); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "Laporan kembali kerja berhasil diserahkan"})
}
```

## S7 [api] MODIFY frontend/lib/api.ts · api

Perbarui tipe TypeScript LeaveRequest dan buat fungsi API client untuk alur kepulangan cuti

Perbarui tipe data Role (tambah 'hrd') dan LeaveStatus (tambah 'AWAITING_RETURN' dan 'COMPLETED') serta tipe LeaveRequest di frontend/lib/api.ts. Tambahkan fungsi client API:
- submitReturnReport(actorId, id, summary): LV-036
- recordHRReturn(actorId, id, returnDate): LV-037
- confirmEmployeeReturn(actorId, id): LV-038
- confirmManagerReturn(actorId, id): LV-039
Perbarui approveLeaveRequest agar dapat mengirimkan pilihan confirmEmployee dan confirmManager.

- Fungsi submitReturnReport, recordHRReturn, confirmEmployeeReturn, dan confirmManagerReturn diekspor dari frontend/lib/api.ts.
- Role 'hrd' dan status 'AWAITING_RETURN' serta 'COMPLETED' terdefinisi dalam tipe TypeScript.

```tsx
export type Role = 'employee' | 'manager' | 'hrd';
export type LeaveStatus = 'SUBMITTED' | 'APPROVED' | 'REJECTED' | 'AWAITING_RETURN' | 'COMPLETED';

/** LV-036 Serahkan laporan kembali kerja */
export function submitReturnReport(actorId: string, id: string, summary: string): Promise<{ message: string }> {
  return api(`/leave-requests/${id}/return-report`, actorId, { method: 'POST', body: JSON.stringify({ summary }) });
}

/** LV-037 Catat kehadiran kembali oleh HRD */
export function recordHRReturn(actorId: string, id: string, returnDate: string): Promise<{ message: string }> {
  return api(`/leave-requests/${id}/hr-record`, actorId, { method: 'POST', body: JSON.stringify({ returnDate }) });
}

/** LV-038 Konfirmasi kembali bekerja */
export function confirmEmployeeReturn(actorId: string, id: string): Promise<{ message: string }> {
  return api(`/leave-requests/${id}/confirm-return/employee`, actorId, { method: 'POST' });
}

/** LV-039 Konfirmasi kehadiran karyawan oleh atasan */
export function confirmManagerReturn(actorId: string, id: string): Promise<{ message: string }> {
  return api(`/leave-requests/${id}/confirm-return/manager`, actorId, { method: 'POST' });
}
```

## S8 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Perbarui pemetaan label status cuti untuk status kepulangan dan selesai

Menambahkan label status dalam bahasa Indonesia untuk status baru yang diperkenalkan dalam proses BPMN: `AWAITING_RETURN` ("Menunggu Kepulangan") dan `COMPLETED` ("Selesai").

- STATUS_LABEL memiliki kunci AWAITING_RETURN dan COMPLETED tanpa galat tipe TypeScript.
- STATUS_LABEL['AWAITING_RETURN'] mengembalikan string 'Menunggu Kepulangan'.
- STATUS_LABEL['COMPLETED'] mengembalikan string 'Selesai'.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  AWAITING_RETURN: "Menunggu Kepulangan",
  COMPLETED: "Selesai",
};
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan gaya visual badge status baru dan kontrol kepulangan cuti

Menambahkan selektor styling CSS untuk `.leave-status--awaiting_return` dan `.leave-status--completed`. Selain itu, tambahkan kelas tata letak checkbox konfirmasi untuk persetujuan cuti `<= 5 hari`, panel tindakan kepulangan kerja karyawan/atasan/HRD, dan counter karakter.

- Badge dengan kelas .leave-status--awaiting_return dan .leave-status--completed memiliki latar belakang dan warna teks yang kontras serta sesuai tema.
- Kontrol checkbox dan panel aksi kepulangan tertata rapi tanpa overflow horizontal.

```css
.leave-status--awaiting_return {
  color: #1e40af;
  background: #dbeafe;
}

.leave-status--completed {
  color: #065f46;
  background: #d1fae5;
}

.leave-review__confirm-options {
  display: grid;
  gap: 8px;
  margin-top: 6px;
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

.leave-return-actions {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed var(--color-line);
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Tambahkan opsi konfigurasi konfirmasi kepulangan pada persetujuan cuti <= 5 hari

Perbarui komponen `ReviewItem` untuk menangani aturan gateway `GW-LV-KONFIRMASI-SPLIT` dan `NOTE-GW-LV-KONFIRMASI-SPLIT`: jika cuti `<= 5` hari, tampilkan checkbox untuk memilih pihak yang mengonfirmasi kepulangan (`confirmEmployee` dan `confirmManager`). Validasi di sisi UI bahwa minimal satu opsi dipilih saat atasan menekan tombol 'Setujui'. Teruskan pilihan tersebut ke fungsi `approveLeaveRequest(actorId, request.id, { note, confirmEmployee, confirmManager })`.

- Untuk permintaan dengan days <= 5, muncul pilihan checkbox konfirmasi karyawan dan konfirmasi atasan.
- Untuk permintaan dengan days > 5, pilihan checkbox konfirmasi tidak ditampilkan.
- Jika kedua checkbox tidak dicentang saat menyetujui permintaan <= 5 hari, tampilkan pesan validasi 'Pilih minimal satu pihak yang mengonfirmasi kepulangan.' dan permintaan tidak dikirim.
- Data confirmEmployee dan confirmManager berhasil dikirimkan bersama payload persetujuan.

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
      setError("Pilih minimal satu pihak yang mengonfirmasi kepulangan.");
      return;
    }
    setBusy(true);
    try {
      const decided =
        decision === "approve"
          ? await approveLeaveRequest(actorId, request.id, {
              note,
              confirmEmployee: isShortLeave ? confirmEmployee : false,
              confirmManager: isShortLeave ? confirmManager : false,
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

## S11 [ui] CREATE frontend/features/leave/leave-return-panel.tsx · LeaveReturnPanel

Buat komponen panel penyelesaian kepulangan cuti (LV-036, LV-037, LV-038, LV-039)

Membuat komponen `LeaveReturnPanel` yang menampilkan daftar permintaan cuti berstatus `AWAITING_RETURN` yang memerlukan tindakan dari aktor yang sedang aktif:
1. Karyawan (LV-036): Menyerahkan ringkasan laporan kembali kerja (maks 500 karakter, hanya aktif mulai hari setelah `endDate`) jika cuti > 5 hari dan belum diserahkan.
2. Karyawan (LV-038): Tombol 'Konfirmasi Kembali Bekerja' jika cuti <= 5 hari, `reqConfirmEmployee === true`, dan belum dikonfirmasi.
3. Atasan (LV-039): Tombol 'Konfirmasi Kehadiran Karyawan' jika cuti <= 5 hari, `reqConfirmManager === true`, aktor adalah atasan, dan belum dikonfirmasi.
4. HRD (LV-037): Formulir pencatatan tanggal masuk kembali kerja (`hrReturnDate`) untuk cuti > 5 hari jika aktor memiliki peran `hrd`.

- LV-036: Textarea ringkasan laporan dinonaktifkan jika tanggal saat ini belum melewati tanggal selesai cuti, dan tombol kirim memanggil submitReturnReport.
- LV-037: Input tanggal masuk kembali kerja muncul untuk pengguna dengan peran 'hrd' pada cuti > 5 hari dan memanggil recordHRReturn.
- LV-038: Tombol konfirmasi karyawan muncul untuk pemilik cuti jika reqConfirmEmployee bernilai true dan memanggil confirmEmployeeReturn.
- LV-039: Tombol konfirmasi kehadiran atasan muncul untuk manager jika reqConfirmManager bernilai true dan memanggil confirmManagerReturn.

```tsx
"use client";

import { useState } from "react";
import type { LeaveRequest, Role } from "@/lib/api";
import { submitReturnReport, recordHRReturn, confirmEmployeeReturn, confirmManagerReturn, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveReturnPanelProps {
  actorId: string;
  actorRole: Role;
  requests: LeaveRequest[];
  onUpdated: () => void;
}

export function LeaveReturnPanel({ actorId, actorRole, requests, onUpdated }: LeaveReturnPanelProps) {
  const activeReturns = requests.filter((r) => r.status === "AWAITING_RETURN");
  if (activeReturns.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="leave-return-title">
      <h2 id="leave-return-title">Penyelesaian Kepulangan Cuti</h2>
      <ul className="leave-review">
        {activeReturns.map((r) => (
          <ReturnItem key={r.id} actorId={actorId} actorRole={actorRole} request={r} onUpdated={onUpdated} />
        ))}
      </ul>
    </section>
  );
}

function ReturnItem({ actorId, actorRole, request, onUpdated }: { actorId: string; actorRole: Role; request: LeaveRequest; onUpdated: () => void }) {
  const [summary, setSummary] = useState("");
  const [hrDate, setHrDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const isOwner = request.employeeId === actorId;
  const isLong = request.days > 5;
  const isPastEndDate = new Date().toISOString().split("T")[0] > request.endDate;

  return (
    <li className="leave-review__item">
      <p className="leave-review__who">{request.employeeName} · {request.days} hari</p>
      <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
      {error && <p className="leave-error">{error}</p>}
      <div className="leave-return-actions">
        {isOwner && isLong && !request.returnReportSubmittedAt && (
          <div>
            <label>Ringkasan Laporan Kembali Kerja (maks 500 karakter)
              <textarea maxLength={500} rows={2} value={summary} onChange={(e) => setSummary(e.target.value)} disabled={!isPastEndDate} />
            </label>
            {!isPastEndDate && <p className="leave-muted">Laporan baru bisa dikirim mulai hari setelah cuti selesai.</p>}
            <button type="button" className="leave-button" disabled={busy || !isPastEndDate || !summary.trim()}
              onClick={async () => {
                setBusy(true); setError(null);
                try { await submitReturnReport(actorId, request.id, summary); onUpdated(); }
                catch (e) { setError(e instanceof APIError ? e.message : "Gagal menyerahkan laporan."); }
                finally { setBusy(false); }
              }}>Kirim Laporan</button>
          </div>
        )}
        {actorRole === "hrd" && isLong && !request.hrReturnDate && (
          <div>
            <label>Tanggal Masuk Kembali (HRD)
              <input type="date" required value={hrDate} onChange={(e) => setHrDate(e.target.value)} />
            </label>
            <button type="button" className="leave-button" disabled={busy || !hrDate}
              onClick={async () => {
                setBusy(true); setError(null);
                try { await recordHRReturn(actorId, request.id, hrDate); onUpdated(); }
                catch (e) { setError(e instanceof APIError ? e.message : "Gagal mencatat kehadiran HRD."); }
                finally { setBusy(false); }
              }}>Catat Kehadiran HRD</button>
          </div>
        )}
        {isOwner && !isLong && request.reqConfirmEmployee && !request.empConfirmedAt && (
          <button type="button" className="leave-button" disabled={busy}
            onClick={async () => {
              setBusy(true); setError(null);
              try { await confirmEmployeeReturn(actorId, request.id); onUpdated(); }
              catch (e) { setError(e instanceof APIError ? e.message : "Gagal konfirmasi."); }
              finally { setBusy(false); }
            }}>Konfirmasi Kembali Bekerja (Karyawan)</button>
        )}
        {actorRole === "manager" && !isOwner && !isLong && request.reqConfirmManager && !request.mgrConfirmedAt && (
          <button type="button" className="leave-button" disabled={busy}
            onClick={async () => {
              setBusy(true); setError(null);
              try { await confirmManagerReturn(actorId, request.id); onUpdated(); }
              catch (e) { setError(e instanceof APIError ? e.message : "Gagal konfirmasi."); }
              finally { setBusy(false); }
            }}>Konfirmasi Kehadiran Karyawan (Atasan)</button>
        )}
      </div>
    </li>
  );
}
```

## S12 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveReturnPanel ke dalam ruang kerja cuti dan dukung peran HRD

Modifikasi `LeaveWorkspace` untuk mengimpor dan merender `LeaveReturnPanel`. Lewatkan `actorRole` ke komponen terkait. Tampilkan `LeaveReturnPanel` di samping panel review atau form pengajuan sesuai peran aktif aktor (karyawan, atasan, atau HRD).

- LeaveReturnPanel dirender di dalam LeaveWorkspace dan menerima daftar requests serta reload callback.
- Ketika pengguna beralih ke akun berstatus HRD, antarmuka menampilkan opsi tindakan pencatatan kehadiran kepulangan untuk cuti > 5 hari.
- Daftar permintaan cuti otomatis diperbarui setelah aksi di LeaveReturnPanel selesai dilakukan.

```tsx
import { LeaveReturnPanel } from "./leave-return-panel";

// di dalam fungsi LeaveWorkspace:
  const actor = employees.find((e) => e.id === actorId);
  const role = actor?.role ?? "employee";
  const manager = role === "manager";

  return (
    <main className="leave-page">
      {/* ... header and actor selector ... */}
      <div className="leave-grid">
        <div className="leave-grid__sidebar">
          {role !== "hrd" && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
          {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
          <LeaveReturnPanel actorId={actorId} actorRole={role} requests={requests} onUpdated={reload} />
        </div>
        <div className="leave-grid__main">
          <LeaveList title={manager || role === "hrd" ? "Semua permintaan cuti" : "Permintaan saya"} requests={requests} showEmployee={manager || role === "hrd"} />
        </div>
      </div>
    </main>
  );
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestApproveSetsAwaitingReturnAndShortConfirmationValidation

Perbarui unit test domain untuk status AWAITING_RETURN dan validasi konfirmasi kepulangan

Perbarui pengujian domain pada `leave_request_test.go` untuk memverifikasi bahwa `Decide` dengan keputusan approve (`DecisionApprove`) menghasilkan status `StatusAwaitingReturn` (`AWAITING_RETURN`), bukan langsung `APPROVED` atau selesai. Tambahkan juga kasus uji untuk validasi batas laporan kembali kerja (LV-036: maksimal 500 karakter dan tidak boleh dikirim sebelum hari setelah tanggal selesai cuti) serta validasi gateway konfirmasi `GW-LV-KONFIRMASI-SPLIT` (cuti <= 5 hari wajib memilih minimal satu pihak konfirmasi).

- Test `TestApproveTransitionsToAwaitingReturn` memastikan cuti yang disetujui menghasilkan status `StatusAwaitingReturn`.
- Test validasi laporan kembali kerja memastikan penolakan laporan jika dikirim sebelum `endDate + 1` hari dengan `ErrReportTooEarly`.
- Test memastikan ringkasan laporan lebih dari 500 karakter ditolak dengan `ErrReportTooLong`.

```go
func TestApproveTransitionsToAwaitingReturn(t *testing.T) {
	got, err := Decide(pending, budi, DecisionApprove, "OK", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != StatusAwaitingReturn {
		t.Fatalf("want status %s, got %s", StatusAwaitingReturn, got.Status)
	}
}

func TestValidateReturnReportConstraints(t *testing.T) {
	req := domain.LeaveRequest{EndDate: day(19)}
	// sebelum hari setelah endDate
	if err := req.ValidateReturnReport(day(19), "ringkasan"); !errors.Is(err, ErrReportTooEarly) {
		t.Fatalf("want ErrReportTooEarly, got %v", err)
	}
	// lebih dari 500 karakter
	tooLong := string(make([]byte, 501))
	if err := req.ValidateReturnReport(day(20), tooLong); !errors.Is(err, ErrReportTooLong) {
		t.Fatalf("want ErrReportTooLong, got %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock in-memory Store leavetest untuk mendukung peran HRD dan metode kepulangan cuti

Tambahkan data pegawai dengan peran HRD (`e-hrd`, role: `RoleHRD`) di `NewStore`. Tambahkan implementasi stub method pada mock `Store`: `SubmitReturnReport` (LV-036), `RecordHRReturn` (LV-037), `ConfirmEmployeeReturn` (LV-038), dan `ConfirmManagerReturn` (LV-039). Setiap method memperbarui field terkait pada `s.Saved[id]`, mencatat trace event ke `s.Log`, dan mengalihkan status ke `StatusCompleted` jika kondisi penyelesaian terpenuhi (cuti > 5 hari: laporan + catat HR; cuti <= 5 hari: konfirmasi terpenuhi).

- Mock Store menyertakan user berinisial peran `RoleHRD` (`e-hrd`).
- `SubmitReturnReport`, `RecordHRReturn`, `ConfirmEmployeeReturn`, dan `ConfirmManagerReturn` dapat dieksekusi dan mencatat event trace sesuai instruksi (`LV-036`, `LV-037`, `LV-038`, `LV-039`).

```go
// di leavetest/store.go
func NewStore() *Store {
	return &Store{
		People: map[string]domain.Employee{
			"e-rina":  {ID: "e-rina", Name: "Rina", Role: domain.RoleEmployee},
			"e-dimas": {ID: "e-dimas", Name: "Dimas", Role: domain.RoleEmployee},
			"e-budi":  {ID: "e-budi", Name: "Budi", Role: domain.RoleManager},
			"e-hrd":   {ID: "e-hrd", Name: "Dewi", Role: domain.RoleHRD},
		},
		Saved: map[string]domain.LeaveRequest{},
	}
}

func (s *Store) SubmitReturnReport(_ context.Context, id, actorID, summary string, at time.Time, trace string) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.ReturnReportSummary = &summary
	r.ReturnReportSubmittedAt = &at
	if r.Days > 5 && r.HRReturnDate != nil { r.Status = domain.StatusCompleted }
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
// tambahkan RecordHRReturn, ConfirmEmployeeReturn, ConfirmManagerReturn
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestReturnFromLeaveUsecases

Tambah unit test service untuk alur persetujuan konfirmasi dan usecase kepulangan cuti

Tambahkan pengujian unit service untuk alur usecase baru: 1. Peninjauan cuti (Review) dengan validasi opsi konfirmasi untuk cuti <= 5 hari (menolak jika tidak ada pihak yang dipilih). 2. `SubmitReturnReport` (LV-036): menolak jika bukan pemilik cuti, menolak jika dikirim sebelum `endDate + 1`, menolak jika panjang > 500 karakter, dan berhasil mencatat trace `LV-036`. 3. `RecordHRReturn` (LV-037): menolak jika aktor bukan HRD (`RoleHRD`), berhasil mencatat trace `LV-037`. 4. `ConfirmEmployeeReturn` (LV-038) dan `ConfirmManagerReturn` (LV-039): memverifikasi hak akses aktor dan pencatatan trace.

- Pengujian memverifikasi bahwa hanya karyawan pemilik cuti yang dapat mengirimkan laporan kembali kerja (LV-036).
- Pengujian memverifikasi bahwa pengiriman laporan sebelum `endDate + 1` mengembalikan `ErrReportTooEarly`.
- Pengujian memverifikasi bahwa hanya aktor dengan peran `RoleHRD` yang dapat mencatat kehadiran kembali (LV-037).
- Pengujian memverifikasi bahwa atasan menyetujui cuti <= 5 hari tanpa memilih konfirmasi akan ditolak dengan `ErrRequireAtLeastOneConfirm`.

```go
func TestSubmitReturnReportValidationAndAuthorization(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// siapkan request cuti disetujui berdurasi 7 hari
	ctx := context.Background()
	req, _ := svc.Submit(ctx, "e-rina", SubmitInput{StartDate: "2026-11-10", EndDate: "2026-11-16", Reason: "Liburan"})
	_ = svc.Approve(ctx, "e-budi", req.ID, ApproveInput{Note: "OK"})

	// Aktor bukan pemilik
	err := svc.SubmitReturnReport(ctx, "e-dimas", req.ID, "Laporan selesai")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Pengiriman sebelum tanggal selesai + 1
	svc.Now = func() time.Time { return time.Date(2026, 11, 16, 10, 0, 0, 0, time.UTC) }
	err = svc.SubmitReturnReport(ctx, "e-rina", req.ID, "Laporan selesai")
	if !errors.Is(err, domain.ErrReportTooEarly) {
		t.Fatalf("want ErrReportTooEarly, got %v", err)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestSubmitThenApprove

Perbarui integration test HTTP untuk alur persetujuan AWAITING_RETURN dan endpoint kepulangan

Perbarui `TestSubmitThenApprove` pada `handler_test.go` agar memverifikasi bahwa respons persetujuan cuti menghasilkan status `AWAITING_RETURN` (bukan `APPROVED`). Tambahkan tes endpoint HTTP baru: `POST /api/v1/leave-requests/{id}/return-report` (LV-036), `POST /api/v1/leave-requests/{id}/hr-record` (LV-037), `POST /api/v1/leave-requests/{id}/confirm-return/employee` (LV-038), dan `POST /api/v1/leave-requests/{id}/confirm-return/manager` (LV-039). Pastikan respon HTTP status 200 OK dan event trace tercatat pada store.

- `TestSubmitThenApprove` memverifikasi status setelah approve adalah `AWAITING_RETURN`.
- Endpoint POST `/api/v1/leave-requests/{id}/confirm-return/employee` mengembalikan status HTTP 200 OK saat dipanggil pemilik cuti.
- Endpoint POST `/api/v1/leave-requests/{id}/hr-record` mengembalikan 403 Forbidden bila aktor bukan HRD dan 200 OK bila aktor adalah HRD.

```go
func TestReturnFromLeaveEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Approve with confirmation
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"confirmEmployee": true}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"].(string) != "AWAITING_RETURN" {
		t.Fatalf("approve want AWAITING_RETURN, got: %d %v", code, body)
	}

	// LV-038 Employee confirms return
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/confirm-return/employee", "e-rina", `{}`)
	if code != http.StatusOK {
		t.Fatalf("confirm return employee failed: %d", code)
	}
}
```

## S17 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui unit test LeaveReviewPanel untuk opsi konfirmasi persetujuan cuti <= 5 hari

Perbarui unit test pada `leave-review-panel.test.tsx`: saat cuti <= 5 hari, verifikasi bahwa checkbox konfirmasi kepulangan ('Karyawan' dan 'Atasan') ditampilkan. Tambahkan skenario penolakan validasi client-side jika atasan membatalkan pilihan kedua checkbox konfirmasi dan menekan tombol 'Setujui' (menampilkan pesan error 'Pilih minimal satu pihak yang mengonfirmasi kepulangan.'). Uji bahwa pemanggilan `approveLeaveRequest` menyertakan parameter `confirmEmployee` dan `confirmManager`.

- Test memastikan checkbox pemilihan konfirmasi kepulangan muncul untuk permintaan cuti <= 5 hari.
- Test memastikan peringatan muncul dan API `approveLeaveRequest` tidak dipanggil jika tidak ada checkbox yang dicentang.
- Test memastikan `approveLeaveRequest` menerima objek konfigurasi `confirmEmployee` dan `confirmManager` saat persetujuan berhasil.

```tsx
it("requires at least one confirmation party when approving leave <= 5 days", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest");
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);
  const user = userEvent.setup();

  const empCheckbox = screen.getByLabelText(/Karyawan/i);
  if (empCheckbox) await user.click(empCheckbox); // uncheck

  await user.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu pihak yang mengonfirmasi kepulangan.");
  expect(approve).not.toHaveBeenCalled();
});
```

## S18 [test] CREATE frontend/features/leave/leave-return-panel.test.tsx · LeaveReturnPanelTest

Buat unit test komponen LeaveReturnPanel untuk alur kepulangan cuti

Buat unit test baru `leave-return-panel.test.tsx` untuk menguji fungsionalitas komponen `LeaveReturnPanel`: 1. Menampilkan item cuti dengan status `AWAITING_RETURN`. 2. Untuk cuti > 5 hari: menampilkan form ringkasan laporan kembali kerja (LV-036) bagi karyawan pemilik jika sudah melewati `endDate`, serta memanggil API `submitReturnReport`. 3. Untuk cuti > 5 hari: menampilkan input tanggal kehadiran bagi pengguna dengan role `hrd` (LV-037), serta memanggil `recordHRReturn`. 4. Untuk cuti <= 5 hari: menampilkan tombol konfirmasi karyawan (LV-038) dan atasan (LV-039) sesuai konfigurasi flag.

- Pengujian memverifikasi aksi penyerahan laporan kerja LV-036 memanggil `submitReturnReport`.
- Pengujian memverifikasi pencatatan tanggal kembali oleh HRD LV-037 memanggil `recordHRReturn`.
- Pengujian memverifikasi tombol konfirmasi LV-038 dan LV-039 merespons klik dan memanggil API yang bersangkutan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnPanel } from "./leave-return-panel";

afterEach(() => vi.restoreAllMocks());

const awaitingReq: api.LeaveRequest = {
  id: "r-long", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-10T00:00:00Z", endDate: "2026-11-18T00:00:00Z",
  days: 9, reason: "Libur panjang", status: "AWAITING_RETURN", createdAt: "2026-11-01T00:00:00Z"
};

describe("LeaveReturnPanel", () => {
  it("renders return report submission for employee on long leaves", async () => {
    const submitSpy = vi.spyOn(api, "submitReturnReport").mockResolvedValue({ message: "ok" });
    const onUpdated = vi.fn();
    render(<LeaveReturnPanel actorId="e-rina" actorRole="employee" requests={[awaitingReq]} onUpdated={onUpdated} />);
    
    const textarea = screen.getByPlaceholderText(/Ringkasan kegiatan/i);
    await userEvent.type(textarea, "Kembali bertugas dan proyek siap dilanjutkan");
    await userEvent.click(screen.getByRole("button", { name: /Kirim Laporan/i }));
    
    expect(submitSpy).toHaveBeenCalledWith("e-rina", "r-long", "Kembali bertugas dan proyek siap dilanjutkan");
    expect(onUpdated).toHaveBeenCalled();
  });
});
```

## Risiko

- BPMN tidak menjelaskan apa yang terjadi jika karyawan menyerahkan laporan cuti atau HRD mencatat tanggal kepulangan sebelum atau jauh setelah tanggal cuti selesai, selain catatan bahwa laporan baru bisa dikirim mulai hari setelah tanggal selesai cuti.
- BPMN tidak mendefinisikan secara spesifik apakah status cuti setelah disetujui langsung menjadi 'APPROVED' yang menunggu kepulangan atau memiliki status peralihan eksplisit di database.
- Apakah tanggal kembali kerja yang dicatat oleh HRD pada LV-037 memiliki batasan minimal/maksimal (misalnya tidak boleh sebelum tanggal selesai cuti)?
- Bila atasan menyetujui cuti <= 5 hari dan memilih kedua konfirmasi (karyawan dan atasan), apakah ada batas urutan siapa yang harus mengonfirmasi terlebih dahulu?
- BPMN tidak menjelaskan apakah HRD boleh mencatat kehadiran kembali sebelum tanggal cuti berakhir atau jika ada batasan tanggal maksimal pengisian; saat ini diasumsikan HRD dapat mengisi tanggal yang valid melalui input date HTML.
- BPMN tidak mendefinisikan secara spesifik apakah atasan yang mengajukan cuti memerlukan konfirmasi kepulangan oleh atasan lain atau mandiri; saat ini pengecekan non-self review dan non-self manager confirm diterapkan konsisten dengan aturan LV-002.
- Perlu dipastikan apakah pengujian integrasi Store Postgres (store_test.go) memerlukan penyesuaian khusus dengan container database lokal ketika migrasi 000003 dijalankan.
- Perhitungan hari cuti 'kedua ujung dihitung' dan tanggal pengiriman laporan 'mulai hari setelah tanggal selesai cuti' sensitif terhadap zona waktu (UTC vs zona lokal) saat pengujian waktu pada fungsi Now().
