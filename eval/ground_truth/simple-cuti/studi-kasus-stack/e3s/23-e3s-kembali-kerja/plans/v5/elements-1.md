# Permintaan cuti: rencana tanpa graf (elements)

## S1 [db] CREATE backend/migrations/000003_return_process.up.sql

Buat migrasi skema untuk peran HRD, status baru, dan data kepulangan karyawan

Menambahkan peran 'hrd' pada tabel employees, memperbarui constraint status pada tabel leave_requests untuk mencakup status pasca persetujuan ('COMPLETED', serta status terkait pelaporan/konfirmasi jika diperlukan), menambahkan kolom konfigurasi konfirmasi atasan (require_employee_confirmation, require_manager_confirmation), kolom laporan kembali kerja (ringkasan maks 500 karakter), tanggal konfirmasi karyawan, catatan kehadiran HRD beserta tanggal masuk kembali, serta konfirmasi kehadiran atasan.

- Migrasi 000003_return_process.up.sql berhasil dijalankan pada PostgreSQL.
- Karyawan dengan role 'hrd' dapat ditambahkan ke tabel employees.
- Status 'COMPLETED' valid pada kolom leave_requests.status.
- Field return_report menolak teks dengan panjang karakter lebih dari 500.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'COMPLETED'));

ALTER TABLE leave_requests
    ADD COLUMN return_report TEXT CHECK (char_length(return_report) <= 500),
    ADD COLUMN return_reported_at TIMESTAMPTZ,
    ADD COLUMN return_work_date DATE,
    ADD COLUMN hrd_recorded_by TEXT REFERENCES employees(id),
    ADD COLUMN hrd_recorded_at TIMESTAMPTZ,
    ADD COLUMN req_emp_conf BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN req_mgr_conf BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN emp_confirmed_at TIMESTAMPTZ,
    ADD COLUMN mgr_confirmed_by TEXT REFERENCES employees(id),
    ADD COLUMN mgr_confirmed_at TIMESTAMPTZ;
```

## S2 [db] CREATE backend/migrations/000003_return_process.down.sql

Buat migrasi rollback untuk proses kepulangan

Menghapus kolom-kolom baru proses kepulangan pada leave_requests, mengembalikan CHECK constraint leave_requests.status, dan mengembalikan CHECK constraint role pada employees.

- Migrasi 000003_return_process.down.sql berhasil dijalankan dan skema kembali ke kondisi sebelum migrasi 000003.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS return_report,
    DROP COLUMN IF EXISTS return_reported_at,
    DROP COLUMN IF EXISTS return_work_date,
    DROP COLUMN IF EXISTS hrd_recorded_by,
    DROP COLUMN IF EXISTS hrd_recorded_at,
    DROP COLUMN IF EXISTS req_emp_conf,
    DROP COLUMN IF EXISTS req_mgr_conf,
    DROP COLUMN IF EXISTS emp_confirmed_at,
    DROP COLUMN IF EXISTS mgr_confirmed_by,
    DROP COLUMN IF EXISTS mgr_confirmed_at;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · selectRequest

Perbarui kueri SQL dan fungsi baca/tulis store PostgreSQL

Perbarui konstanta `selectRequest` dan pemindaian baris query untuk memuat kolom-kolom proses kepulangan (return_report, return_work_date, hrd_recorded_by, req_emp_conf, req_mgr_conf, konfirmasi tanggal). Tambahkan metode pembaruan status kepulangan pada Store untuk mendukung LV-036, LV-037, LV-038, LV-039 serta penyelesaian cuti ke 'COMPLETED' di dalam transaksi bersama pencatatan event audit.

- Store membaca seluruh atribut kepulangan baru dari basis data tanpa error scanning.
- Store.UpdateReturnProcess memperbarui data kepulangan dan mencatat rekaman di leave_events secara atomik dalam satu transaksi.

```go
const selectRequest = `
SELECT r.id::text, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       COALESCE(r.reviewer_id, ''), r.review_note, r.created_at, r.decided_at,
       COALESCE(r.return_report, ''), r.return_reported_at, r.return_work_date,
       COALESCE(r.hrd_recorded_by, ''), r.hrd_recorded_at,
       r.req_emp_conf, r.req_mgr_conf, r.emp_confirmed_at,
       COALESCE(r.mgr_confirmed_by, ''), r.mgr_confirmed_at
FROM leave_requests r JOIN employees e ON e.id = r.employee_id`

func (s Store) UpdateReturnProcess(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
UPDATE leave_requests SET
    status = $1, return_report = $2, return_reported_at = $3,
    return_work_date = $4, hrd_recorded_by = $5, hrd_recorded_at = $6,
    req_emp_conf = $7, req_mgr_conf = $8, emp_confirmed_at = $9,
    mgr_confirmed_by = $10, mgr_confirmed_at = $11
WHERE id = $12::uuid`, req.Status, req.ReturnReport, req.ReturnReportedAt, req.ReturnWorkDate,
			req.HRDRecordedBy, req.HRDRecordedAt, req.ReqEmpConf, req.ReqMgrConf,
			req.EmpConfirmedAt, req.MgrConfirmedBy, req.MgrConfirmedAt, req.ID)
		if err != nil {
			return err
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui entitas domain LeaveRequest, konstanta peran/status, dan aturan bisnis kepulangan kerja

Tambahkan konstanta RoleHRD ('hrd'), StatusCompleted ('COMPLETED'), serta trace actions terkait (TraceReturnReport, TraceRecordReturn, TraceEmpConfirm, TraceMgrConfirm). Perbarui struct LeaveRequest dengan kolom kepulangan (ReturnReport, ReturnReportedAt, ReturnWorkDate, HRDRecordedBy, HRDRecordedAt, ReqEmpConf, ReqMgrConf, EmpConfirmedAt, MgrConfirmedBy, MgrConfirmedAt). Perbarui fungsi Decide untuk cuti <= 5 hari agar menerima pilihan konfirmasi (paling sedikit satu: reqEmpConf atau reqMgrConf). Tambahkan metode domain untuk: (1) SubmitReturnReport (LV-036): hanya oleh pemilik cuti, status APPROVED, laporan maks 500 karakter, hanya dapat diserahkan mulai hari setelah EndDate; (2) RecordReturn (LV-037): hanya oleh HRD, status APPROVED, mencatat ReturnWorkDate; (3) ConfirmReturnEmployee (LV-038): hanya jika ReqEmpConf true, oleh karyawan; (4) ConfirmReturnManager (LV-039): hanya jika ReqMgrConf true, oleh manager. Jika semua syarat konfirmasi terpenuhi (untuk > 5 hari: laporan LV-036 dan kehadiran LV-037 selesai; untuk <= 5 hari: semua konfirmasi yang diwajibkan telah terisi), status otomatis berubah menjadi StatusCompleted.

- Cuti dengan durasi > 5 hari hanya bertransisi ke COMPLETED jika LV-036 (laporan) dan LV-037 (kehadiran oleh HRD) telah diisi.
- Cuti dengan durasi <= 5 hari mewajibkan atasan memilih minimal salah satu dari ReqEmpConf atau ReqMgrConf saat persetujuan, dan bertransisi ke COMPLETED jika konfirmasi yang dipilih telah lengkap.
- Pengiriman laporan sebelum hari setelah tanggal selesai cuti atau melebihi 500 karakter ditolak dengan error yang sesuai.

```go
const (
	RoleHRD = "hrd"
	StatusCompleted = "COMPLETED"
	TraceReturnReport = "return_report"
	TraceRecordReturn = "record_return"
	TraceEmpConfirm   = "emp_confirm"
	TraceMgrConfirm   = "mgr_confirm"
)

func (r LeaveRequest) SubmitReturnReport(actor Employee, report string, now time.Time) (LeaveRequest, error) {
	if actor.ID != r.EmployeeID { return LeaveRequest{}, ErrForbidden }
	if r.Status != StatusApproved { return LeaveRequest{}, ErrInvalidStatus }
	if !now.After(r.EndDate) && now.Format(time.DateOnly) <= r.EndDate.Format(time.DateOnly) {
		return LeaveRequest{}, ErrTooEarlyForReport
	}
	report = strings.TrimSpace(report)
	if report == "" || len([]rune(report)) > 500 { return LeaveRequest{}, ErrInvalidReport }
	r.ReturnReport = report
	r.ReturnReportedAt = &now
	if r.isReturnFinished() { r.Status = StatusCompleted }
	return r, nil
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Perbarui Application Service untuk menangani alur kepulangan cuti

Perbarui method Review (atau Approval) untuk menerima parameter opsi konfirmasi kepulangan bagi cuti <= 5 hari (ReqEmpConf, ReqMgrConf). Tambahkan use case methods baru pada struct Service: SubmitReturnReport(ctx, actorID, reqID, report), RecordReturn(ctx, actorID, reqID, returnDate), ConfirmReturnEmployee(ctx, actorID, reqID), dan ConfirmReturnManager(ctx, actorID, reqID). Setiap method mengambil data aktor dan leave request terkait, memanggil domain method yang sesuai, dan menyimpannya menggunakan s.Store.UpdateReturnProcess.

- Method Service memvalidasi keberadaan aktor dan izin akses yang relevan untuk setiap tahapan kepulangan.
- Store.UpdateReturnProcess dipanggil dengan data transaksi yang telah diperbarui dan event audit trace yang tepat.

```go
func (s Service) SubmitReturnReport(ctx context.Context, actorID, reqID, report string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := req.SubmitReturnReport(actor, report, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.UpdateReturnProcess(ctx, updated, domain.TraceReturnReport); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan rute HTTP dan handler untuk pelaporan dan konfirmasi kepulangan

Perbarui Register() pada Handler untuk menambahkan endpoint:
- POST /api/v1/leave-requests/{id}/return-report (LV-036)
- POST /api/v1/leave-requests/{id}/record-return (LV-037)
- POST /api/v1/leave-requests/{id}/confirm-return-employee (LV-038)
- POST /api/v1/leave-requests/{id}/confirm-return-manager (LV-039)
Serta sesuaikan payload endpoint /approve agar menerima pilihan konfirmasi atasan (req_emp_conf, req_mgr_conf). Buat fungsi handler masing-masing yang membaca aktor dari header X-Actor-Id, mendekode payload JSON, memanggil method Service terkait, dan membalas dengan status 200 OK berserta data entitas yang diperbarui.

- Setiap endpoint memverifikasi header X-Actor-Id dan mengembalikan kode status 400 jika payload tidak valid atau 403 jika aktor tidak berhak.
- Respon sukses berformat JSON dengan wrapper key 'data' dan status 200 OK.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.returnReport)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/record-return", h.recordReturn)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return-employee", h.confirmReturnEmployee)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return-manager", h.confirmReturnManager)
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Tambahkan tipe data dan fungsi pemanggilan API untuk proses kepulangan

Perbarui interface LeaveRequest di TypeScript agar menyertakan atribut-atribut baru: return_report, return_reported_at, return_work_date, hrd_recorded_by, hrd_recorded_at, req_emp_conf, req_mgr_conf, emp_confirmed_at, mgr_confirmed_by, mgr_confirmed_at. Tambahkan fungsi API helper:
- submitReturnReport(actorId: string, id: string, report: string)
- recordReturn(actorId: string, id: string, returnWorkDate: string)
- confirmReturnEmployee(actorId: string, id: string)
- confirmReturnManager(actorId: string, id: string)
Serta perbarui approveLeaveRequest agar dapat mengirimkan flag konfirmasi opsional.

- Fungsi API mengeksekusi request HTTP POST dengan endpoint dan format body yang sesuai.
- Tipe LeaveRequest mencakup semua field status dan pelaporan kepulangan.

```ts
export function submitReturnReport(actorId: string, id: string, report: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/return-report`, actorId, {
    method: "POST",
    body: JSON.stringify({ report }),
  });
}

export function recordReturn(actorId: string, id: string, returnWorkDate: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/record-return`, actorId, {
    method: "POST",
    body: JSON.stringify({ return_work_date: returnWorkDate }),
  });
}
```

## S8 [ui] MODIFY frontend/features/leave/status.ts · STATUS_LABEL

Tambahkan label status COMPLETED pada kamus status

Perbarui kamus STATUS_LABEL agar memetakan status 'COMPLETED' menjadi label teks bahasa Indonesia 'Selesai'.

- STATUS_LABEL.COMPLETED menghasilkan teks 'Selesai'.
- TypeScript tidak menghasilkan type error pada status COMPLETED.

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  COMPLETED: "Selesai",
};
```

## S9 [style] MODIFY frontend/features/leave/leave.css · .leave-status--completed

Tambahkan styling badge status completed dan formulir kepulangan

Tambahkan class CSS `.leave-status--completed` untuk warna badge status selesai, serta styling untuk pilihan checkbox konfirmasi dan form input kepulangan kerja.

- Badge dengan class .leave-status--completed memiliki kontras warna yang sesuai.
- Komponen aksi kepulangan dan checkbox tampil teratur.

```css
.leave-status--completed {
  color: #1a4971;
  background: #e2eef9;
}

.leave-return-actions {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
}

.leave-checkbox-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 8px 0;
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
```

## S10 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Perbarui form persetujuan atasan dengan pilihan konfirmasi kepulangan

Perbarui ReviewItem di `leave-review-panel.tsx`. Jika cuti memiliki durasi <= 5 hari (`request.days <= 5`), tampilkan pilihan checkbox 'Konfirmasi oleh karyawan' (`reqEmpConf`) dan 'Konfirmasi oleh atasan' (`reqMgrConf`). Validasi bahwa saat menyetujui, atasan harus memilih paling sedikit satu konfirmasi. Kirim nilai opsi ke fungsi `approveLeaveRequest`.

- Untuk cuti <= 5 hari, checkbox pilihan konfirmasi kepulangan karyawan dan atasan ditampilkan.
- Jika kedua checkbox tidak dicentang saat klik Setujui pada cuti <= 5 hari, muncul pesan error validasi dan form tidak dikirim.
- Fungsi approveLeaveRequest dipanggil dengan konfigurasi konfirmasi yang dipilih.

```tsx
const isShortLeave = request.days <= 5;
const [reqEmpConf, setReqEmpConf] = useState(true);
const [reqMgrConf, setReqMgrConf] = useState(false);

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (decision === "approve" && isShortLeave && !reqEmpConf && !reqMgrConf) {
    setError("Pilih paling sedikit satu pihak untuk mengonfirmasi kepulangan.");
    return;
  }
  setBusy(true);
  try {
    const decided =
      decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, isShortLeave ? { reqEmpConf, reqMgrConf } : undefined)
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

Buat panel aksi kepulangan karyawan sesuai peran pengguna

Buat komponen `LeaveReturnPanel` yang menampilkan daftar permintaan cuti dengan status 'APPROVED' yang membutuhkan tindakan kepulangan:
1. LV-036 (Karyawan): Laporan kembali kerja dengan textarea ringkasan maks 500 karakter. Tombol submit hanya aktif/valid jika tanggal saat ini sudah melewati tanggal selesai cuti (`now > endDate`). Memanggil `submitReturnReport`.
2. LV-037 (HRD): Input tanggal masuk kembali (`returnWorkDate`). Memanggil `recordReturn`.
3. LV-038 (Karyawan): Tombol konfirmasi kembali bekerja jika `req_emp_conf` bernilai true dan belum dikonfirmasi. Memanggil `confirmReturnEmployee`.
4. LV-039 (Atasan/Manager): Tombol konfirmasi kehadiran karyawan jika `req_mgr_conf` bernilai true dan belum dikonfirmasi. Memanggil `confirmReturnManager`.
Setelah berhasil, panggil callback `onUpdated(updatedRequest)`.

- Karyawan melihat form LV-036 jika cuti miliknya berstatus APPROVED, hari ini > endDate, dan belum menyerahkan laporan.
- HRD melihat input tanggal masuk kembali (LV-037) untuk cuti berstatus APPROVED > 5 hari yang belum dicatat HRD.
- Karyawan melihat tombol konfirmasi LV-038 jika req_emp_conf true dan belum dikonfirmasi.
- Manager melihat tombol konfirmasi LV-039 jika req_mgr_conf true dan belum dikonfirmasi.

```tsx
export function LeaveReturnPanel({ actor, requests, onUpdated }: LeaveReturnPanelProps) {
  const active = requests.filter((r) => r.status === "APPROVED");
  const today = new Date().toISOString().split("T")[0];
  if (active.length === 0) return null;

  return (
    <section className="leave-card" aria-labelledby="leave-return-title">
      <h2 id="leave-return-title">Tindak Lanjut Kepulangan Cuti</h2>
      <ul className="leave-review">
        {active.map((req) => (
          <ReturnItem key={req.id} actor={actor} request={req} today={today} onUpdated={onUpdated} />
        ))}
      </ul>
    </section>
  );
}
```

## S12 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan LeaveReturnPanel ke dalam ruang kerja cuti

Perbarui `LeaveWorkspace` untuk mengimpor dan merender `LeaveReturnPanel` di samping `LeaveRequestForm` dan `LeaveReviewPanel`. Lewatkan objek aktor yang sedang aktif, daftar permintaan cuti, dan fungsi reload/onUpdated.

- LeaveReturnPanel tampil di workspace saat aktor yang sesuai dipilih.
- Setelah aksi kepulangan berhasil dilakukan, daftar permintaan cuti otomatis diperbarui.

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";

// di dalam JSX grid:
<div className="leave-grid__actions">
  {actor?.role === "employee" && (
    <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
  )}
  {manager && (
    <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
  )}
  {actor && (
    <LeaveReturnPanel actor={actor} requests={requests} onUpdated={reload} />
  )}
</div>
```

## S13 [test] MODIFY backend/internal/leave/leavetest/store.go · UpdateReturnProcess

Tambahkan metode UpdateReturnProcess pada in-memory test store

Perbarui `leavetest.Store` agar mengimplementasikan metode `UpdateReturnProcess(ctx context.Context, req domain.LeaveRequest, trace string) error`. Metode ini menyimpan pembaruan ke `s.Saved[req.ID]`, menambahkan event `{RequestID: req.ID, Trace: trace}` ke dalam slice `s.Log`, dan mengembalikan error jika `s.FailWithConflict` bernilai true.

- Metode UpdateReturnProcess tersedia pada leavetest.Store dan memperbarui entitas di map Saved.
- Event log menambahkan entri baru dengan RequestID dan Trace yang dikirimkan.
- Mengembalikan domain.ErrConflict jika FailWithConflict diatur true.

```go
func (s *Store) UpdateReturnProcess(_ context.Context, r domain.LeaveRequest, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

## S14 [test] MODIFY backend/internal/leave/domain/leave_request_test.go · TestReturnProcessRules

Uji aturan bisnis domain proses kepulangan cuti

Tambahkan pengujian unit domain untuk alur kepulangan cuti: (1) Cuti <= 5 hari membutuhkan minimal satu konfirmasi saat Decide/Approve (req_emp_conf atau req_mgr_conf), sedangkan jika keduanya false akan ditolak; (2) SubmitReturnReport (LV-036) hanya diizinkan untuk pemilik cuti, status APPROVED, laporan maksimal 500 karakter, dan hanya jika now berada setelah tanggal selesai cuti; (3) RecordReturn (LV-037) hanya dapat dilakukan oleh peran HRD; (4) ConfirmReturnEmployee (LV-038) dan ConfirmReturnManager (LV-039) hanya jika flag masing-masing aktif; (5) Status otomatis beralih ke COMPLETED ketika seluruh prasyarat kepulangan terpenuhi.

- Tes memverifikasi bahwa penyerahan laporan kembali kerja sebelum hari setelah tanggal selesai cuti menghasilkan ErrTooEarlyForReport.
- Tes memverifikasi pembatasan panjang laporan maksimal 500 karakter.
- Tes memverifikasi bahwa konfirmasi cuti <= 5 hari wajib memilih minimal salah satu dari karyawan atau atasan.
- Tes memverifikasi bahwa status berpindah ke COMPLETED setelah seluruh aksi kepulangan yang diwajibkan selesai.

```go
func TestSubmitReturnReportRules(t *testing.T) {
	req := domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusApproved, EndDate: day(19)}
	actorEmp := domain.Employee{ID: "e-rina", Role: domain.RoleEmployee}
	otherEmp := domain.Employee{ID: "e-dimas", Role: domain.RoleEmployee}

	// Terlalu awal (sebelum atau pas hari selesai)
	_, err := req.SubmitReturnReport(actorEmp, "Laporan selesai", day(19))
	if !errors.Is(err, domain.ErrTooEarlyForReport) {
		t.Fatalf("want ErrTooEarlyForReport, got %v", err)
	}

	// Bukan pemilik
	_, err = req.SubmitReturnReport(otherEmp, "Laporan selesai", day(20))
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Laporan melebihi 500 karakter
	_, err = req.SubmitReturnReport(actorEmp, strings.Repeat("a", 501), day(20))
	if !errors.Is(err, domain.ErrInvalidReport) {
		t.Fatalf("want ErrInvalidReport, got %v", err)
	}
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestReturnProcessServices

Uji service application untuk pelaporan dan konfirmasi kepulangan

Tambahkan unit test pada `service_test.go` untuk menguji usecase methods: `SubmitReturnReport`, `RecordReturn`, `ConfirmReturnEmployee`, dan `ConfirmReturnManager`. Pastikan bahwa masing-masing usecase memuat aktor dan request, memanggil domain logic yang sesuai, menyimpan melalui `Store.UpdateReturnProcess`, dan menambahkan entri log trace yang tepat (TraceReturnReport, TraceRecordReturn, TraceEmpConfirm, TraceMgrConfirm).

- Tes memverifikasi eksekusi usecase SubmitReturnReport berhasil menyimpan trace TraceReturnReport.
- Tes memverifikasi usecase RecordReturn menolak jika aktor bukan HRD.
- Tes memverifikasi konfirmasi karyawan dan manager memperbarui entitas dan mencatat trace masing-masing.

```go
func TestSubmitReturnReportRecordsTrace(t *testing.T) {
	store := leavetest.NewStore()
	req := domain.LeaveRequest{ID: "r1", EmployeeID: "e-rina", Status: domain.StatusApproved, EndDate: time.Date(2026, 11, 19, 0, 0, 0, 0, time.UTC)}
	store.Saved["r1"] = req
	svc := application.Service{Store: store, Now: func() time.Time { return time.Date(2026, 11, 20, 9, 0, 0, 0, time.UTC) }}

	got, err := svc.SubmitReturnReport(context.Background(), "e-rina", "r1", "Kembali bekerja sehat")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.ReturnReport != "Kembali bekerja sehat" {
		t.Fatalf("unexpected report: %v", got.ReturnReport)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceReturnReport {
		t.Fatalf("unexpected log: %+v", store.Log)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestReturnEndpoints

Uji endpoint HTTP untuk pelaporan dan konfirmasi kepulangan

Tambahkan skenario pengujian pada `handler_test.go` untuk rute-rute baru: `POST /api/v1/leave-requests/{id}/return-report`, `POST /api/v1/leave-requests/{id}/record-return`, `POST /api/v1/leave-requests/{id}/confirm-return-employee`, dan `POST /api/v1/leave-requests/{id}/confirm-return-manager`. Uji juga bahwa endpoint approve menerima opsi konfirmasi `req_emp_conf` dan `req_mgr_conf`.

- Endpoint POST /api/v1/leave-requests/{id}/return-report merespons 200 OK jika payload dan aktor valid.
- Endpoint POST /api/v1/leave-requests/{id}/record-return merespons 200 OK saat dipanggil oleh HRD.
- Endpoint POST /api/v1/leave-requests/{id}/confirm-return-employee dan manager mengembalikan status yang telah diperbarui.

```go
func TestReturnReportEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	store.Saved["r1"] = domain.LeaveRequest{
		ID: "r1", EmployeeID: "e-rina", Status: domain.StatusApproved,
		EndDate: time.Date(2026, 11, 8, 0, 0, 0, 0, time.UTC),
	}

	body := `{"report":"Sudah masuk kantor kembali"}`
	code, res := call(t, h, "POST", "/api/v1/leave-requests/r1/return-report", "e-rina", body)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, res)
	}
	data := res["data"].(map[string]any)
	if data["return_report"] != "Sudah masuk kantor kembali" {
		t.Fatalf("unexpected return report: %v", data["return_report"])
	}
}
```

## S17 [test] CREATE frontend/features/leave/leave-return-panel.test.tsx

Uji komponen LeaveReturnPanel untuk peran Karyawan, HRD, dan Atasan

Buat file pengujian untuk komponen `LeaveReturnPanel`: (1) Untuk Karyawan, uji bahwa form laporan kepulangan (LV-036) merender textarea dengan batas 500 karakter dan memanggil API `submitReturnReport`, serta tombol konfirmasi kembali (LV-038) memanggil `confirmReturnEmployee` jika diperlukan; (2) Untuk HRD, uji bahwa input tanggal masuk kembali (LV-037) memanggil `recordReturn`; (3) Untuk Atasan (Manager), uji bahwa tombol konfirmasi kehadiran (LV-039) memanggil `confirmReturnManager`.

- Tes merender panel tindakan kepulangan jika terdapat cuti berstatus APPROVED.
- Karyawan dapat menginput dan mengirimkan laporan kembali kerja yang memanggil submitReturnReport.
- HRD dapat menginput tanggal masuk kembali dan memanggil recordReturn.
- Atasan dapat melihat dan menekan tombol konfirmasi kehadiran karyawan jika diwajibkan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnPanel } from "./leave-return-panel";

afterEach(() => vi.restoreAllMocks());

const approvedReq: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-01T00:00:00Z",
  endDate: "2026-11-03T00:00:00Z",
  days: 3,
  reason: "Acara",
  status: "APPROVED",
  createdAt: "2026-10-25T00:00:00Z",
  req_emp_conf: true,
  req_mgr_conf: false,
};

describe("LeaveReturnPanel", () => {
  it("allows employee to submit return report and confirm return", async () => {
    const spySubmit = vi.spyOn(api, "submitReturnReport").mockResolvedValue(approvedReq);
    const onUpdated = vi.fn();
    render(<LeaveReturnPanel actor={{ id: "e-rina", name: "Rina", role: "employee" }} requests={[approvedReq]} onUpdated={onUpdated} />);
    
    await userEvent.type(screen.getByLabelText(/Ringkasan Kembali Kerja/i), "Sudah kembali bekerja");
    await userEvent.click(screen.getByRole("button", { name: /Kirim Laporan/i }));
    expect(spySubmit).toHaveBeenCalledWith("e-rina", "r1", "Sudah kembali bekerja");
  });
});
```

## S18 [test] MODIFY frontend/features/leave/leave-review-panel.test.tsx · LeaveReviewPanel

Perbarui pengujian LeaveReviewPanel untuk opsi konfirmasi kepulangan cuti <= 5 hari

Perbarui unit test pada `leave-review-panel.test.tsx` untuk memverifikasi perilaku gateway `GW-LV-KONFIRMASI-SPLIT`: ketika cuti berdurasi <= 5 hari, formulir persetujuan menampilkan opsi konfirmasi kepulangan (karyawan, atasan). Pastikan tombol 'Setujui' meneruskan opsi konfirmasi yang dipilih ke `approveLeaveRequest`, dan menampilkan pesan kesalahan jika tidak ada satupun opsi konfirmasi yang dipilih.

- Tes memverifikasi munculnya opsi checkbox konfirmasi kepulangan pada cuti <= 5 hari.
- Tes memverifikasi validasi kesalahan jika atasan tidak memilih karyawan maupun atasan.
- Tes memverifikasi panggilan approveLeaveRequest menyertakan parameter reqEmpConf dan reqMgrConf.

```tsx
it("requires at least one confirmation option when approving short leave", async () => {
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);
  const user = userEvent.setup();

  const empCheckbox = screen.getByLabelText("Konfirmasi oleh karyawan");
  const mgrCheckbox = screen.getByLabelText("Konfirmasi oleh atasan");

  // Hapus semua centang
  if (empCheckbox.getAttribute("aria-checked") === "true" || (empCheckbox as HTMLInputElement).checked) {
    await user.click(empCheckbox);
  }
  if (mgrCheckbox.getAttribute("aria-checked") === "true" || (mgrCheckbox as HTMLInputElement).checked) {
    await user.click(mgrCheckbox);
  }

  await user.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih paling sedikit satu pihak untuk mengonfirmasi kepulangan.");
});
```

## Risiko

- BPMN tidak menjelaskan apakah cuti yang berada di status 'APPROVED' otomatis berpindah ke sub-status tertentu saat menunggu pelaporan kembali kerja, atau tetap 'APPROVED' sampai semua konfirmasi terpenuhi lalu menjadi 'COMPLETED'.
- BPMN menyebutkan bahwa untuk cuti <= 5 hari, atasan memilih minimal satu pihak konfirmasi saat menyetujui cuti; perlu konfirmasi mekanisme validasi bila tidak ada opsi yang dipilih saat approval.
- BPMN tidak menjelaskan apa yang terjadi jika tanggal masuk kembali yang diinput oleh HRD mendahului tanggal selesai cuti atau terpaut jauh di masa depan.
- BPMN tidak mendefinisikan batas waktu toleransi (SLA) bagi penyerahan laporan kembali kerja dan konfirmasi kehadiran sebelum permintaan cuti dianggap kadaluarsa.
- Apakah batas waktu pengiriman laporan kembali kerja (mulai hari setelah tanggal selesai cuti) menggunakan zona waktu lokal browser karyawan atau zona waktu UTC server?
- Apakah cuti lebih dari 5 hari (durasi > 5) memerlukan persetujuan opsi konfirmasi kepulangan oleh atasan, ataukah secara otomatis kedua tugas wajib (LV-036 dan LV-037) selalu berlaku tanpa perlu memilih konfirmasi atasan?
- Bagaimana urutan waktu eksekusi parallel gateway GW-LV-WAJIB-SPLIT dan GW-LV-WAJIB-JOIN jika salah satu pihak (HRD atau Karyawan) mencatat kehadiran lebih awal dari yang lain?
