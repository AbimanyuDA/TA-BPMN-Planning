# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_return_from_leave.up.sql

Migrasi skema database untuk alur konfirmasi dan laporan kembali kerja

Menambahkan peran 'hr' ke tabel employees, memperbarui batasan CHECK status cuti pada tabel leave_requests (mendukung status baru seperti 'COMPLETED' saat kepulangan selesai dicatat, atau status transisi kepulangan jika diperlukan), serta membuat tabel pelacakan konfirmasi kepulangan dan laporan kembali kerja (LV-036, LV-037, LV-038, LV-039). Menambahkan kolom konfigurasi konfirmasi atasan (konfirmasi_karyawan, konfirmasi_atasan) dan relasi data laporan kepulangan (ringkasan maks 500 karakter) serta pencatatan kehadiran HRD.

- Migrasi 000003_return_from_leave.up.sql berhasil dieksekusi tanpa error.
- Role 'hr' dapat disimpan pada tabel employees.
- Status 'COMPLETED' valid pada leave_requests.
- Kolom-kolom baru tersedia dengan constraint panjang karakter return_report <= 500.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hr'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check 
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'COMPLETED'));

ALTER TABLE leave_requests
    ADD COLUMN req_employee_confirm BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN req_manager_confirm  BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN return_report        TEXT CHECK (return_report IS NULL OR char_length(return_report) <= 500),
    ADD COLUMN return_reported_at   TIMESTAMPTZ,
    ADD COLUMN hr_recorded_date     DATE,
    ADD COLUMN hr_recorded_at       TIMESTAMPTZ,
    ADD COLUMN hr_recorded_by       TEXT REFERENCES employees(id),
    ADD COLUMN employee_confirmed_at TIMESTAMPTZ,
    ADD COLUMN manager_confirmed_at  TIMESTAMPTZ;

```

## S2 [db] CREATE backend/migrations/000003_return_from_leave.down.sql

Migrasi rollback untuk skema pelacakan kembali kerja

Menyediakan skrip rollback untuk menghapus kolom tambahan pada leave_requests dan mengembalikan batasan role employees serta status leave_requests ke kondisi semula.

- Migrasi down dapat dijalankan dan mengembalikan struktur tabel employees dan leave_requests ke versi 000002.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS manager_confirmed_at,
    DROP COLUMN IF EXISTS employee_confirmed_at,
    DROP COLUMN IF EXISTS hr_recorded_by,
    DROP COLUMN IF EXISTS hr_recorded_at,
    DROP COLUMN IF EXISTS hr_recorded_date,
    DROP COLUMN IF EXISTS return_reported_at,
    DROP COLUMN IF EXISTS return_report,
    DROP COLUMN IF EXISTS req_manager_confirm,
    DROP COLUMN IF EXISTS req_employee_confirm;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check 
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));

```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · Store

Perbarui Store query dan method penyimpan keputusan cuti serta aksi kembali kerja

Perbarui konstanta selectRequest dan fungsi scan untuk memetakan kolom baru (return_report, hr_recorded_date, flags konfirmasi). Tambahkan field baru saat SaveDecision untuk menyimpan pilihan konfirmasi atasan (req_employee_confirm, req_manager_confirm). Tambahkan method baru pada Store untuk menyimpan laporan kembali kerja LV-036 (SaveReturnReport), pencatatan kehadiran HRD LV-037 (RecordHRReturn), konfirmasi karyawan LV-038 (ConfirmReturnEmployee), dan konfirmasi atasan LV-039 (ConfirmReturnManager), masing-masing memanggil helper event() untuk mencatat ke leave_events dalam satu transaksi.

- Store.SaveDecision berhasil menyimpan flag req_employee_confirm dan req_manager_confirm bersama status APPROVED.
- Store menyediakan operasi atomik untuk LV-036, LV-037, LV-038, dan LV-039 yang mencatat ke leave_requests dan tabel leave_events dalam satu transaksi.
- Query pembacaan request menyertakan atribut-atribut status kembali kerja yang baru.

```go
// SaveDecision diperbarui untuk menyimpan flag konfirmasi pada cuti <= 5 hari
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    req_employee_confirm = $6, req_manager_confirm = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.ReqEmployeeConfirm, req.ReqManagerConfirm)
		if err != nil {
			return fmt.Errorf("save decision: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}

// SubmitReturnReport menyimpan LV-036
func (s Store) SubmitReturnReport(ctx context.Context, reqID, actorID, report, trace string, complete bool) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		newStatus := "APPROVED"
		if complete { newStatus = "COMPLETED" }
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET return_report = $2, return_reported_at = NOW(), status = $3
WHERE id::text = $1 AND return_reported_at IS NULL AND status = 'APPROVED'`,
			reqID, report, newStatus)
		if err != nil { return fmt.Errorf("submit return report: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, reqID, actorID, trace, "RETURN_REPORT_SUBMITTED", report)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui domain model LeaveRequest, role, status, dan method validasi kembali kerja

Tambahkan konstanta RoleHR ('hr') dan StatusCompleted ('COMPLETED'). Tambahkan field pelacakan kembali kerja pada struct LeaveRequest (ReqEmployeeConfirm, ReqManagerConfirm, ReturnReport, ReturnReportedAt, HrRecordedDate, HrRecordedAt, HrRecordedBy, EmployeeConfirmedAt, ManagerConfirmedAt). Perbarui fungsi Decide untuk menerima konfigurasi konfirmasi (konfirmasi_karyawan dan konfirmasi_atasan, wajib dipilih minimal satu jika cuti <= 5 hari sesuai NOTE-GW-LV-KONFIRMASI-SPLIT). Buat domain methods baru: SubmitReport (LV-036, validasi panjang ringkasan maks 500 karakter dan tanggal laporan setelah EndDate), RecordHRReturn (LV-037, role HR mengisi tanggal masuk kembali), ConfirmReturnEmployee (LV-038), dan ConfirmReturnManager (LV-039), beserta pengecekan transisi menuju StatusCompleted jika semua syarat kepulangan terpenuhi.

- StatusCompleted bernilai 'COMPLETED' dan RoleHR bernilai 'hr'
- Decide mengembalikan error jika durasi cuti <= 5 hari dan tidak ada satupun opsi konfirmasi yang dipilih
- SubmitReport menolak teks > 500 karakter atau jika waktu pengajuan sebelum EndDate + 1 hari
- IsReturnComplete mengembalikan true hanya saat syarat kepulangan (cuti > 5 hari atau <= 5 hari) terpenuhi secara lengkap

```go
const (
	RoleHR = "hr"
	StatusCompleted = "COMPLETED"
	TraceReturnReport = "LV-036"
	TraceHRRecord = "LV-037"
	TraceConfirmEmp = "LV-038"
	TraceConfirmMgr = "LV-039"
)

func (r LeaveRequest) IsReturnComplete() bool {
	if r.Days > 5 {
		return r.ReturnReportedAt != nil && r.HrRecordedAt != nil
	}
	empDone := !r.ReqEmployeeConfirm || r.EmployeeConfirmedAt != nil
	mgrDone := !r.ReqManagerConfirm || r.ManagerConfirmedAt != nil
	return empDone && mgrDone
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui Service Review dan tambahkan use case method kembali kerja

Perbarui Service.Review untuk menerima parameter opsi konfirmasi kepulangan (reqEmployeeConfirm, reqManagerConfirm bool) saat cuti disetujui. Tambahkan method use case baru: SubmitReturnReport (LV-036), RecordHRReturn (LV-037), ConfirmReturnEmployee (LV-038), dan ConfirmReturnManager (LV-039). Setiap method memverifikasi actor melalui s.actor(ctx, actorID), memvalidasi status dan hak akses, menerapkan aturan domain, memeriksa apakah seluruh proses kepulangan selesai melalui IsReturnComplete(), lalu memanggil Store yang sesuai dalam transaksi.

- Method Review meneruskan flag konfirmasi ke domain.Decide dan Store.SaveDecision
- SubmitReturnReport hanya mengizinkan pemilik cuti mengirim laporan
- RecordHRReturn hanya mengizinkan actor dengan RoleHR
- ConfirmReturnEmployee dan ConfirmReturnManager memvalidasi actor yang berhak dan mengupdate status cuti menjadi COMPLETED jika semua syarat terpenuhi

```go
type ApproveInput struct {
	Note               string `json:"note"`
	ReqEmployeeConfirm bool   `json:"reqEmployeeConfirm"`
	ReqManagerConfirm  bool   `json:"reqManagerConfirm"`
}

func (s Service) SubmitReturnReport(ctx context.Context, actorID, reqID, report string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := domain.ApplyReturnReport(req, actor, report, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	err = s.Store.SubmitReturnReport(ctx, reqID, actorID, report, domain.TraceReturnReport, updated.IsReturnComplete())
	return updated, err
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP baru untuk konfirmasi dan pelaporan kembali kerja

Daftarkan rute baru di Handler.Register(): POST /api/v1/leave-requests/{id}/return-report (LV-036), POST /api/v1/leave-requests/{id}/hr-record (LV-037), POST /api/v1/leave-requests/{id}/confirm-employee (LV-038), dan POST /api/v1/leave-requests/{id}/confirm-manager (LV-039). Perbarui endpoint approve untuk mendecode ApproveInput yang memuat reqEmployeeConfirm dan reqManagerConfirm. Buat fungsi handler masing-masing untuk mendecode request body, mengekstrak path variable id dan header X-Actor-Id, memanggil Service, serta mengembalikan respons HTTP yang seragam.

- Handler.Register mendaftarkan 4 rute baru di bawah /api/v1/leave-requests/{id}/
- Endpoint POST approve menerima konfigurasi konfirmasi atasan dan meneruskannya ke Service
- Setiap endpoint baru mengembalikan HTTP 200 OK dengan format JSON {"data": ...} jika sukses, atau HTTP status error yang sesuai jika validasi gagal

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.returnReport)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/hr-record", h.hrRecord)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-employee", h.confirmEmployee)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-manager", h.confirmManager)
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Tambahkan tipe data dan client API call untuk pelaporan dan konfirmasi kembali kerja

Perbarui interface LeaveRequest dengan field tambahan (reqEmployeeConfirm, reqManagerConfirm, returnReport, returnReportedAt, hrRecordedDate, hrRecordedAt, hrRecordedBy, employeeConfirmedAt, managerConfirmedAt). Perbarui fungsi approveLeaveRequest untuk menerima opsi konfirmasi. Tambahkan fungsi client API: submitReturnReport (LV-036), recordHRReturn (LV-037), confirmReturnEmployee (LV-038), dan confirmReturnManager (LV-039).

- Tipe LeaveRequest mencakup field status 'COMPLETED' dan properti kepulangan baru
- Fungsi client API untuk LV-036, LV-037, LV-038, dan LV-039 tersedia dan menggunakan endpoint serta method HTTP yang sesuai

```ts
export interface ApproveLeaveInput {
  note?: string;
  reqEmployeeConfirm?: boolean;
  reqManagerConfirm?: boolean;
}

export function submitReturnReport(actorId: string, id: string, report: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/return-report`, actorId, { method: 'POST', body: JSON.stringify({ report }) });
}

export function recordHRReturn(actorId: string, id: string, returnDate: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/hr-record`, actorId, { method: 'POST', body: JSON.stringify({ returnDate }) });
}
```

## S8 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Tambahkan label status COMPLETED pada kamus status

Perbarui kamus STATUS_LABEL di frontend/features/leave/status.ts untuk memetakan status 'COMPLETED' menjadi teks 'Selesai'.

- STATUS_LABEL.COMPLETED menghasilkan teks 'Selesai'.
- TypeScript tidak menghasilkan error saat menerima status 'COMPLETED'.

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  COMPLETED: "Selesai",
};
```

## S9 [style] MODIFY frontend/features/leave/leave.css

Tambahkan styling untuk status COMPLETED dan form aksi kepulangan

Tambahkan aturan CSS untuk kelas .leave-status--completed serta kelas pembantu untuk form konfirmasi dan pelaporan kembali kerja (misalnya .leave-action-box, .leave-checkbox-group).

- Elemen dengan class .leave-status--completed memiliki tampilan warna teks dan background yang sesuai.
- Komponen form checkbox dan panel aksi kepulangan tertata rapi tanpa overflow.

```css
.leave-status--completed {
  color: #1a5276;
  background: #d4e6f1;
}

.leave-checkbox-group {
  display: flex;
  gap: 16px;
  align-items: center;
  margin-top: 4px;
}

.leave-checkbox-group label {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.875rem;
  cursor: pointer;
}

.leave-return-panel {
  display: grid;
  gap: 16px;
  margin-top: 16px;
}
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui panel review atasan dengan opsi konfirmasi kepulangan untuk cuti <= 5 hari

Perbarui ReviewItem pada frontend/features/leave/leave-review-panel.tsx agar saat cuti bernilai <= 5 hari (request.days <= 5), atasan wajib memilih minimal salah satu opsi konfirmasi (karyawan, atasan, atau keduanya) sesuai anotasi NOTE-GW-LV-KONFIRMASI-SPLIT sebelum menyetujui (approveLeaveRequest).

- Jika lama cuti <= 5 hari dan tidak ada checkbox konfirmasi yang dicentang saat klik setujui, sistem menampilkan pesan validasi error.
- Parameter reqEmployeeConfirm dan reqManagerConfirm dikirim ke approveLeaveRequest saat disetujui.

```tsx
  const [reqEmpConfirm, setReqEmpConfirm] = useState(true);
  const [reqMgrConfirm, setReqMgrConfirm] = useState(false);

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "approve" && request.days <= 5 && !reqEmpConfirm && !reqMgrConfirm) {
      setError("Pilih minimal satu pihak untuk konfirmasi kepulangan.");
      return;
    }
    setBusy(true);
    try {
      const decided = decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, {
            note,
            reqEmployeeConfirm: request.days <= 5 ? reqEmpConfirm : false,
            reqManagerConfirm: request.days <= 5 ? reqMgrConfirm : false,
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

Buat komponen panel penanganan kembali kerja untuk Karyawan, Atasan, dan HRD

Buat komponen LeaveReturnPanel di frontend/features/leave/leave-return-panel.tsx untuk menangani empat tugas BPMN: LV-036 (karyawan menyerahkan ringkasan laporan kembali kerja maksimal 500 karakter mulai hari setelah tanggal selesai), LV-037 (HRD mencatat tanggal masuk kembali), LV-038 (karyawan mengonfirmasi kembali bekerja), dan LV-039 (atasan mengonfirmasi kehadiran karyawan).

- Karyawan dapat memasukkan ringkasan laporan (LV-036) maksimal 500 karakter untuk cuti > 5 hari.
- HRD dapat mengisi tanggal masuk kembali (LV-037) untuk cuti > 5 hari.
- Karyawan dan atasan dapat mengonfirmasi kehadiran (LV-038 & LV-039) untuk cuti <= 5 hari jika dikonfigurasi.
- Setelah aksi berhasil, callback onUpdated dipanggil untuk memperbarui data.

```tsx
import { useState } from 'react';
import type { LeaveRequest } from '@/lib/api';
import { submitReturnReport, recordHRReturn, confirmReturnEmployee, confirmReturnManager, APIError } from '@/lib/api';

interface LeaveReturnPanelProps {
  actorId: string;
  actorRole: 'employee' | 'manager' | 'hr';
  requests: LeaveRequest[];
  onUpdated: (req: LeaveRequest) => void;
}

export function LeaveReturnPanel({ actorId, actorRole, requests, onUpdated }: LeaveReturnPanelProps) {
  const [report, setReport] = useState<Record<string, string>>({});
  const [hrDate, setHrDate] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const approved = requests.filter((r) => r.status === 'APPROVED');
  if (approved.length === 0) return null;

  return (
    <section className="leave-card leave-return-panel" aria-labelledby="return-tasks-title">
      <h2 id="return-tasks-title">Aktivitas Kembali Bekerja</h2>
      {error && <p className="leave-error">{error}</p>}
      {approved.map((r) => (
        <div key={r.id} className="leave-review__item">
          <p><strong>{r.employeeName}</strong> ({r.startDate} - {r.endDate})</p>
          {r.days > 5 ? (
            <>
              {actorRole === 'employee' && r.employeeId === actorId && !r.returnReportedAt && (
                <div>
                  <textarea maxLength={500} placeholder="Laporan kembali kerja (maks 500 karakter)" value={report[r.id] || ''} onChange={(e) => setReport({ ...report, [r.id]: e.target.value })} />
                  <button className="leave-button" disabled={busy} onClick={async () => {
                    setBusy(true); setError(null);
                    try { onUpdated(await submitReturnReport(actorId, r.id, report[r.id] || '')); } catch (e: any) { setError(e.message); } finally { setBusy(false); }
                  }}>Kirim Laporan</button>
                </div>
              )}
              {actorRole === 'hr' && !r.hrRecordedAt && (
                <div>
                  <input type="date" value={hrDate[r.id] || ''} onChange={(e) => setHrDate({ ...hrDate, [r.id]: e.target.value })} />
                  <button className="leave-button" disabled={busy} onClick={async () => {
                    setBusy(true); setError(null);
                    try { onUpdated(await recordHRReturn(actorId, r.id, hrDate[r.id])); } catch (e: any) { setError(e.message); } finally { setBusy(false); }
                  }}>Catat Masuk HRD</button>
                </div>
              )}
            </>
          ) : (
            <>
              {actorRole === 'employee' && r.employeeId === actorId && r.reqEmployeeConfirm && !r.employeeConfirmedAt && (
                <button className="leave-button" disabled={busy} onClick={async () => {
                  setBusy(true); setError(null);
                  try { onUpdated(await confirmReturnEmployee(actorId, r.id)); } catch (e: any) { setError(e.message); } finally { setBusy(false); }
                }}>Konfirmasi Kembali Kerja</button>
              )}
              {actorRole === 'manager' && r.employeeId !== actorId && r.reqManagerConfirm && !r.managerConfirmedAt && (
                <button className="leave-button" disabled={busy} onClick={async () => {
                  setBusy(true); setError(null);
                  try { onUpdated(await confirmReturnManager(actorId, r.id)); } catch (e: any) { setError(e.message); } finally { setBusy(false); }
                }}>Konfirmasi Kehadiran Karyawan</button>
              )}
            </>
          )}
        </div>
      ))}
    </section>
  );
}
```

## S12 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveReturnPanel dan perbarui tampilan daftar sesuai role HRD

Perbarui LeaveWorkspace di frontend/features/leave/leave-workspace.tsx untuk mengenali role HR ('hr') selain 'manager' dan 'employee', serta menampilkan LeaveReturnPanel di halaman /cuti untuk menangani tugas-tugas konfirmasi dan laporan kepulangan.

- Pengguna dengan role HR dapat dipilih di dropdown 'Masuk sebagai'.
- Panel LeaveReturnPanel muncul saat terdapat cuti berstatus APPROVED yang membutuhkan aksi kembali kerja sesuai role pengguna yang aktif.
- Status cuti pada daftar ter-refresh otomatis setelah aksi kembali kerja selesai dieksekusi.

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const isHR = actor?.role === "hr";

  // Di dalam JSX render:
  <LeaveReturnPanel
    actorId={actorId}
    actorRole={actor?.role ?? "employee"}
    requests={requests}
    onUpdated={(updated) => {
      setRequests((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
    }}
  />
```

## S13 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestReturnFlowValidation

Uji aturan domain alur kembali kerja dan konfirmasi atasan

Perbarui unit test domain untuk menguji: (1) validasi konfigurasi konfirmasi saat cuti disetujui (cuti <= 5 hari wajib memilih karyawan, atasan, atau keduanya; cuti > 5 hari otomatis melalui laporan dan HRD); (2) aturan LV-036 (laporan karyawan maksimal 500 karakter dan hanya dapat diajukan setelah EndDate); (3) aturan LV-037 (pencatatan kehadiran hanya oleh peran HR); (4) aturan LV-038 & LV-039 (konfirmasi kepulangan); dan (5) transisi status ke COMPLETED hanya jika seluruh kewajiban kembali kerja terpenuhi.

- Test memastikan decide approve dengan hari <= 5 gagal jika kedua flag konfirmasi false.
- Test memastikan ApplyReturnReport menolak teks melebihi 500 karakter dan menolak pengiriman sebelum atau pada EndDate.
- Test memastikan ApplyHRRecord menolak aktor selain RoleHR.
- Test memastikan IsReturnComplete menghasilkan true hanya jika seluruh pihak yang diwajibkan telah selesai.

```go
func TestReturnValidation(t *testing.T) {
	hrd := domain.Employee{ID: "e-hr", Name: "Maya", Role: domain.RoleHR}
	// Cuti <= 5 hari wajib memilih minimal satu konfirmasi
	_, err := domain.Decide(pending, budi, domain.DecisionApprove, "", now, false, false)
	if !errors.Is(err, domain.ErrConfirmRequired) {
		t.Fatalf("want ErrConfirmRequired, got %v", err)
	}

	// LV-036: Laporan > 500 karakter ditolak
	longReport := string(make([]byte, 501))
	longLeave := domain.LeaveRequest{Status: domain.StatusApproved, Days: 6, EndDate: day(10)}
	_, err = domain.ApplyReturnReport(longLeave, rina, longReport, day(11))
	if !errors.Is(err, domain.ErrReportTooLong) {
		t.Fatalf("want ErrReportTooLong, got %v", err)
	}

	// LV-037: Hanya role HR yang boleh mencatat kehadiran
	_, err = domain.ApplyHRRecord(longLeave, budi, day(11), day(11))
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go

Perbarui mock in-memory store dengan data HR dan method aksi kembali kerja

Tambahkan karyawan ber-role HR ('hr') pada NewStore(). Implementasikan method baru pada Store mock: SubmitReturnReport, RecordHRReturn, ConfirmReturnEmployee, dan ConfirmReturnManager untuk memperbarui state objek LeaveRequest dan mencatat trace event ke log (TraceReturnReport, TraceHRRecord, TraceConfirmEmp, TraceConfirmMgr). Perbarui pula SaveDecision untuk menyimpan field konfirmasi pilihan.

- NewStore memuat pengguna dengan role HR.
- Store mock memiliki method SubmitReturnReport, RecordHRReturn, ConfirmReturnEmployee, dan ConfirmReturnManager yang mencatat Event ke s.Log.
- Store mock dapat memperbarui status permintaan menjadi COMPLETED saat flag complete bernilai true.

```go
func NewStore() *Store {
	return &Store{
		People: map[string]domain.Employee{
			"e-rina":  {ID: "e-rina", Name: "Rina", Role: domain.RoleEmployee},
			"e-dimas": {ID: "e-dimas", Name: "Dimas", Role: domain.RoleEmployee},
			"e-budi":  {ID: "e-budi", Name: "Budi", Role: domain.RoleManager},
			"e-hr":    {ID: "e-hr", Name: "Maya", Role: domain.RoleHR},
		},
		Saved: map[string]domain.LeaveRequest{},
	}
}

func (s *Store) SubmitReturnReport(_ context.Context, id, actorID, report, trace string, complete bool) error {
	r, ok := s.Saved[id]
	if !ok { return domain.ErrNotFound }
	r.ReturnReport = report
	if complete { r.Status = domain.StatusCompleted }
	s.Saved[id] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestReturnWorkFlows

Uji service use case konfirmasi dan pelaporan kembali kerja

Tambahkan pengujian di service_test.go untuk menguji: (1) Review use case dengan ApproveInput cuti <= 5 hari dan > 5 hari; (2) use case SubmitReturnReport (LV-036); (3) RecordHRReturn (LV-037); (4) ConfirmReturnEmployee (LV-038); dan (5) ConfirmReturnManager (LV-039). Verifikasi bahwa trace event tersimpan di store dan status terupdate menjadi StatusCompleted ketika seluruh kewajiban selesai.

- Skenario cuti > 5 hari: berhasil transisi ke COMPLETED setelah SubmitReturnReport dan RecordHRReturn dipanggil.
- Skenario cuti <= 5 hari: berhasil transisi ke COMPLETED setelah pihak yang ditentukan menyelesaikan konfirmasinya.
- Log store mencatat trace ID yang sesuai (LV-036, LV-037, LV-038, LV-039).

```go
func TestServiceReturnWorkFlowLongLeave(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Setup approved leave > 5 days
	// Eksekusi SubmitReturnReport oleh karyawan (LV-036)
	_, err := svc.SubmitReturnReport(context.Background(), "e-rina", "r1", "Ringkasan selesai tugas")
	if err != nil { t.Fatalf("unexpected error: %v", err) }

	// Eksekusi RecordHRReturn oleh HRD (LV-037)
	updated, err := svc.RecordHRReturn(context.Background(), "e-hr", "r1", "2026-11-20")
	if err != nil { t.Fatalf("unexpected error: %v", err) }
	if updated.Status != domain.StatusCompleted {
		t.Fatalf("want COMPLETED, got %v", updated.Status)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestReturnEndpoints

Uji endpoint HTTP untuk pelaporan dan konfirmasi kembali kerja

Perbarui TestSubmitThenApprove agar menyertakan payload konfigurasi konfirmasi. Tambahkan skenario test baru untuk memanggil endpoint: POST /api/v1/leave-requests/{id}/return-report, POST /api/v1/leave-requests/{id}/hr-record, POST /api/v1/leave-requests/{id}/confirm-employee, dan POST /api/v1/leave-requests/{id}/confirm-manager. Pastikan status respons HTTP 200 OK dan format JSON respons sesuai kontrak.

- Test approve menerima body JSON konfigurasi konfirmasi.
- Endpoint return-report, hr-record, confirm-employee, dan confirm-manager mengembalikan kode 200 saat payload dan hak akses valid.
- Trace event LV-036/LV-037/LV-038/LV-039 tercatat di log store.

```go
func TestReturnEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// approve dengan reqEmployeeConfirm = true
	approveBody := `{"note":"OK","reqEmployeeConfirm":true,"reqManagerConfirm":false}`
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/r1/approve", "e-budi", approveBody)
	if code != http.StatusOK { t.Fatalf("approve status: %d", code) }

	// confirm employee (LV-038)
	code, body := call(t, h, "POST", "/api/v1/leave-requests/r1/confirm-employee", "e-rina", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "COMPLETED" {
		t.Fatalf("confirm-employee failed: %d %v", code, body)
	}
}
```

## S17 [test] MODIFY frontend/lib/api.test.ts

Uji fungsi API client pelaporan dan konfirmasi kembali kerja

Tambahkan unit test untuk memverifikasi fungsi submitReturnReport, recordHRReturn, confirmReturnEmployee, dan confirmReturnManager. Pastikan method HTTP POST, endpoint path, header X-Actor-Id, serta serialization body payload yang dikirim sudah sesuai spesifikasi.

- Test submitReturnReport mengirim request POST ke /api/v1/leave-requests/{id}/return-report dengan payload { report }.
- Test recordHRReturn mengirim request POST ke /api/v1/leave-requests/{id}/hr-record dengan payload { returnDate }.
- Test confirmReturnEmployee dan confirmReturnManager memanggil endpoint POST masing-masing dengan header X-Actor-Id.

```ts
it("submits return report with correct path and body", async () => {
  const fetchMock = reply(200, { data: { id: "r1", returnReport: "Selesai" } });
  const res = await submitReturnReport("e-rina", "r1", "Selesai");
  expect(res.id).toBe("r1");
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/v1/leave-requests/r1/return-report");
  expect(init.method).toBe("POST");
  expect(init.headers["X-Actor-Id"]).toBe("e-rina");
  expect(JSON.parse(init.body)).toEqual({ report: "Selesai" });
});
```

## S18 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx

Uji opsi pemilihan konfirmasi kepulangan pada panel review atasan

Perbarui unit test LeaveReviewPanel untuk menguji skenario cuti 5 hari atau kurang: (1) memastikan munculnya pilihan konfirmasi (karyawan, atasan, keduanya); (2) memvalidasi error jika tidak ada opsi konfirmasi yang dipilih saat menyetujui; dan (3) memastikan approveLeaveRequest dipanggil bersama konfigurasi konfirmasi yang dipilih.

- Pilihan konfirmasi hanya tampil untuk pengajuan dengan days <= 5.
- Persetujuan ditolak dan alert muncul jika kedua opsi konfirmasi tidak dicentang.
- Fungsi approveLeaveRequest dipanggil dengan flag reqEmployeeConfirm dan reqManagerConfirm saat valid.

```tsx
it("requires at least one return confirmation option for leave <= 5 days", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest");
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);
  const user = userEvent.setup();

  // Uncheck semua checkbox konfirmasi jika default tercentang
  const empCheckbox = screen.getByLabelText(/karyawan/i);
  await user.click(empCheckbox);

  await user.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu pihak untuk konfirmasi kepulangan.");
  expect(approve).not.toHaveBeenCalled();
});
```

## S19 [test] CREATE frontend/features/leave/leave-return-panel.test.tsx

Buat unit test komponen LeaveReturnPanel

Buat berkas pengujian komponen LeaveReturnPanel untuk menguji: (1) karyawan melihat form serahkan laporan (LV-036) jika days > 5 dan belum melaporkan; (2) HRD melihat form catat tanggal masuk (LV-037) jika days > 5; (3) karyawan melihat tombol konfirmasi kembali bekerja (LV-038) jika reqEmployeeConfirm aktif; dan (4) manajer melihat tombol konfirmasi kehadiran (LV-039) jika reqManagerConfirm aktif.

- Form laporan kembali kerja (LV-036) hanya muncul bagi karyawan pemilik cuti yang memiliki hari > 5.
- Form catat tanggal masuk kembali (LV-037) hanya muncul untuk pengguna dengan peran HR ('hr').
- Aksi konfirmasi LV-038 dan LV-039 tampil sesuai konfigurasi yang diminta.
- Pemanggilan API yang berhasil memicu callback onUpdated.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnPanel } from "./leave-return-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnPanel", () => {
  const reqLong: api.LeaveRequest = {
    id: "r-long", employeeId: "e-rina", employeeName: "Rina", days: 6,
    status: "APPROVED", startDate: "2026-11-10", endDate: "2026-11-16"
  } as any;

  it("allows employee to submit return report for leave > 5 days", async () => {
    const submit = vi.spyOn(api, "submitReturnReport").mockResolvedValue({ ...reqLong, returnReportedAt: "2026-11-17T08:00:00Z" });
    render(<LeaveReturnPanel actorId="e-rina" actorRole="employee" requests={[reqLong]} onUpdated={vi.fn()} />);

    await userEvent.type(screen.getByPlaceholderText(/laporan kembali kerja/i), "Laporan tugas selesai");
    await userEvent.click(screen.getByRole("button", { name: /kirim laporan/i }));
    expect(submit).toHaveBeenCalledWith("e-rina", "r-long", "Laporan tugas selesai");
  });
});
```

## Risiko

- BPMN tidak menjelaskan apakah status cuti setelah semua konfirmasi/pencatatan kembali kerja selesai harus beralih ke status baru (misalnya 'COMPLETED') atau tetap 'APPROVED' sebelum LV-007.
- BPMN tidak mendefinisikan apa yang terjadi jika cuti <= 5 hari tetapi atasan tidak memilih konfirmasi karyawan maupun atasan; catatan hanya menyebut 'Paling sedikit satu', validasi perlu ditegakkan di layer usecase.
- BPMN tidak mendefinisikan batas waktu (deadline) pengiriman laporan kembali kerja atau konfirmasi kehadiran setelah cuti selesai, sehingga saat ini permintaan dapat tertahan dalam status 'APPROVED' tanpa batasan waktu kadaluwarsa.
- BPMN tidak mendefinisikan batasan apakah tanggal pencatatan masuk kembali oleh HRD (LV-037) harus sama dengan atau setelah tanggal selesai cuti. Diperlukan konfirmasi aturan validasi tanggal dari analis bisnis.
- Apakah tanggal pelaporan kembali kerja (LV-036) diperbolehkan dikirim sebelum hari setelah cuti berakhir jika karyawan pulang lebih awal, ataukah sistem wajib memblokir hingga hari setelah endDate sesuai catatan NOTE-LV-036?
- Apakah cuti yang berstatus APPROVED namun menunggu proses kembali kerja memerlukan status antara khusus (misalnya 'RETURNING') untuk membedakan cuti yang sedang berjalan dengan yang siap dikonfirmasi kembali bekerja?
