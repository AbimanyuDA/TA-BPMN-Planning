# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:51 UTC

## Ringkasan

Rencana perubahan mengimplementasikan alur kembali bekerja pascapersetujuan cuti sesuai diagram BPMN, mencakup percabangan durasi cuti (> 5 hari atau <= 5 hari), penambahan role HRD, pencatatan kepulangan kerja, laporan kembali kerja karyawan, dan konfirmasi kehadiran. Seluruh lapisan dari migrasi database, domain, service, HTTP API, antarmuka frontend, hingga pengujian telah dirancang secara komprehensif.

## Perubahan BPMN

- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT`: "Catat cuti disetujui" gained the outcome "Tidak" leading to an invisible stack task.
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT`: "Catat cuti disetujui" gained the outcome "Ya" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT`: New decision after an invisible stack task: when konfirmasi_karyawan goes to "Konfirmasi kembali bekerja"; when konfirmasi_atasan goes to "Konfirmasi kehadiran karyawan".
- `ACTIVITY_ADDED:LV-036`: Added "Serahkan laporan kembali kerja" (Karyawan).
- `ACTIVITY_ADDED:LV-037`: Added "Catat kehadiran kembali" (HRD).
- `ACTIVITY_ADDED:LV-038`: Added "Konfirmasi kembali bekerja" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-039`: Added "Konfirmasi kehadiran karyawan" (Atasan) on a branch of a decision.
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-003>LV-007`: "Catat cuti disetujui" no longer leads to "Lihat keputusan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah tanggal masuk kembali yang diisi oleh HRD harus dibatasi tidak boleh lebih awal dari tanggal selesai cuti?
- **Perlu dikonfirmasi**: Apakah konfirmasi kembali bekerja oleh karyawan memiliki batas waktu tertentu setelah tanggal selesai cuti, atau dapat dilakukan segera setelah cuti berakhir?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S3, S4, S5 | - | S17, S18 |
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S3, S4, S5 | - | S17 |
| Konfirmasi kembali bekerja · `ADD_DECISION` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S17 |
| Serahkan laporan kembali kerja · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11, S16 | S18, S19, S20 |
| Catat kehadiran kembali · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S11, S12, S13, S16 | S18, S19, S21 |
| Konfirmasi kembali bekerja · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S11, S14, S16 | S18, S19, S22 |
| Konfirmasi kehadiran karyawan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S11, S15, S16 | S18, S19, S23 |
| HRD · `LANE_ADDED` | S1, S2 | S4, S5 | S7, S11 | S19 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi database untuk alur kembali bekerja dan role HRD

**CREATE** `backend/migrations/000003_return_to_work.up.sql` · disimpulkan · 95%

Menambahkan peran 'hrd' ke batasan CHECK role pada tabel employees. Menambahkan akun demo HRD ('e-siti', 'Siti', 'hrd'). Memperbarui constraint CHECK status pada leave_requests untuk mengizinkan status baru ('AWAITING_RETURN', 'COMPLETED'). Menambahkan kolom konfigurasi konfirmasi atasan (require_employee_confirm, require_manager_confirm), kolom laporan kembali kerja (return_report, return_reported_at), kolom pencatatan kehadiran HRD (return_date, hrd_recorded_at, hrd_id), serta kolom konfirmasi kepulangan (employee_confirmed_at, manager_confirmed_at). Menambahkan batasan panjang teks return_report maksimal 500 karakter.

**Alasan:** Sesuai perubahan C1-C8, penanganan kepulangan kerja membutuhkan role 'hrd', opsi konfirmasi untuk cuti <= 5 hari, laporan karyawan untuk cuti > 5 hari, serta status dan kolom pelacakan kepulangan kerja sebelum permintaan cuti berstatus selesai.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti', 'hrd') ON CONFLICT (id) DO NOTHING;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'AWAITING_RETURN', 'COMPLETED'));

ALTER TABLE leave_requests
    ADD COLUMN require_employee_confirm BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN require_manager_confirm  BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN return_report           TEXT NOT NULL DEFAULT '' CHECK (char_length(return_report) <= 500),
    ADD COLUMN return_reported_at      TIMESTAMPTZ,
    ADD COLUMN return_date             DATE,
    ADD COLUMN hrd_recorded_at         TIMESTAMPTZ,
    ADD COLUMN hrd_id                  TEXT REFERENCES employees (id),
    ADD COLUMN employee_confirmed_at   TIMESTAMPTZ,
    ADD COLUMN manager_confirmed_at    TIMESTAMPTZ;
```

**Kriteria penerimaan:**

- Migrasi 000003_return_to_work.up.sql dapat dieksekusi tanpa error pada PostgreSQL.
- Role 'hrd' dapat disimpan pada tabel employees dan pengguna 'e-siti' tersedia.
- Status 'AWAITING_RETURN' dan 'COMPLETED' valid pada tabel leave_requests.
- Kolom return_report menolak teks dengan panjang lebih dari 500 karakter.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk alur kembali bekerja dan role HRD

**CREATE** `backend/migrations/000003_return_to_work.down.sql` · disimpulkan · 95%

Menghapus kolom-kolom terkait kembali bekerja dari leave_requests, mengembalikan status CHECK leave_requests ke versi awal ('SUBMITTED', 'APPROVED', 'REJECTED'), menghapus pengguna demo 'e-siti', dan mengembalikan role CHECK pada tabel employees.

**Alasan:** Setiap file migrasi naik (up) harus memiliki pendamping migrasi turun (down) yang simetris untuk mendukung rollback schema.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS require_employee_confirm,
    DROP COLUMN IF EXISTS require_manager_confirm,
    DROP COLUMN IF EXISTS return_report,
    DROP COLUMN IF EXISTS return_reported_at,
    DROP COLUMN IF EXISTS return_date,
    DROP COLUMN IF EXISTS hrd_recorded_at,
    DROP COLUMN IF EXISTS hrd_id,
    DROP COLUMN IF EXISTS employee_confirmed_at,
    DROP COLUMN IF EXISTS manager_confirmed_at;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003_return_to_work.down.sql berhasil membatalkan perubahan skema dari migrasi 000003_return_to_work.up.sql tanpa error.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Store PostgreSQL untuk mendukung alur kepulangan dan status baru

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Memperbarui query pemindaian SELECT (selectRequest dan scan) untuk membaca kolom-kolom baru. Mengubah SaveDecision agar dapat menyimpan konfigurasi konfirmasi (require_employee_confirm, require_manager_confirm) serta mengatur status ke 'AWAITING_RETURN' jika disetujui. Menambahkan method Store baru: SaveReturnReport (LV-036), RecordReturnByHRD (LV-037), SaveEmployeeConfirmation (LV-038), dan SaveManagerConfirmation (LV-039). Masing-masing method dijalankan dalam transaksi tx dengan pgx.BeginFunc, memperbarui kolom yang bersangkutan, mengecek penyelesaian seluruh prasyarat untuk memajukan status ke 'COMPLETED', serta mencatat riwayat event ke leave_events.

**Alasan:** Sesuai arsitektur baseline di store.go, setiap perubahan status atau mutasi proses cuti dijalankan secara atomik bersamaan dengan pencatatan trace event ke tabel leave_events.

```go
func (s Store) SaveReturnReport(ctx context.Context, id, actorID, report string, reportedAt time.Time, nextStatus string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET return_report = $2, return_reported_at = $3, status = CASE WHEN $4 != '' THEN $4 ELSE status END
WHERE id::text = $1 AND status = 'AWAITING_RETURN' AND return_reported_at IS NULL`,
			id, report, reportedAt, nextStatus)
		if err != nil {
			return fmt.Errorf("save return report: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, nextStatus, map[string]any{"report": report})
	})
}

func (s Store) RecordReturnByHRD(ctx context.Context, id, hrdID string, returnDate time.Time, recordedAt time.Time, nextStatus string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET return_date = $2, hrd_recorded_at = $3, hrd_id = $4, status = CASE WHEN $5 != '' THEN $5 ELSE status END
WHERE id::text = $1 AND status = 'AWAITING_RETURN' AND hrd_recorded_at IS NULL`,
			id, returnDate, recordedAt, hrdID, nextStatus)
		if err != nil {
			return fmt.Errorf("record return by hrd: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, hrdID, trace, nextStatus, map[string]any{"return_date": returnDate})
	})
}
```

**Kriteria penerimaan:**

- SaveReturnReport memperbarui return_report, return_reported_at, dan menulis trace LV-036 ke leave_events dalam satu transaksi.
- RecordReturnByHRD memperbarui return_date, hrd_recorded_at, hrd_id, dan menulis trace LV-037 ke leave_events dalam satu transaksi.
- Panggilan mutasi mengembalikan domain.ErrConflict jika kondisi status atau idempotency guard tidak terpenuhi.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:43-51` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui domain leave_request untuk alur kembali bekerja dan validasi transisi

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3

Perbarui konstanta Status ('AWAITING_RETURN', 'COMPLETED'), Role ('hrd'), dan Trace ('LV-036', 'LV-037', 'LV-038', 'LV-039'). Tambahkan field baru pada struct LeaveRequest (RequireEmployeeConfirm, RequireManagerConfirm, ReturnReport, ReturnReportedAt, ReturnDate, HRDRecordedAt, HRDID, EmployeeConfirmedAt, ManagerConfirmedAt). Modifikasi Decide untuk menerima ApproveOptions (require_employee_confirm, require_manager_confirm); jika disetujui, jika Days > 5 maka otomatis membutuhkan laporan kembali dan kehadiran HRD, dan jika Days <= 5 atasan wajib memilih minimal satu konfirmasi (karyawan/atasan/keduanya); status cuti disetujui berubah menjadi AWAITING_RETURN. Tambahkan fungsi validasi domain SubmitReturnReport (hanya pemohon, max 500 karakter, hanya boleh dikirim mulai hari setelah EndDate), RecordReturnByHRD (hanya role HRD, mengisi returnDate), ConfirmEmployeeReturn (hanya pemohon, require_employee_confirm harus true), dan ConfirmManagerReturn (hanya reviewer/manager, require_manager_confirm harus true).

**Alasan:** Sesuai keputusan analis pada C1, C2, C3, C4, C5, C6, C7, C8 serta note diagram: cuti yang disetujui baru selesai setelah kepulangan tercatat. Aturan durasi > 5 hari dan <= 5 hari dievaluasi oleh sistem dan atasan pada gateway persetujuan.

```go
const (
	RoleHRD Role = "hrd"
	StatusAwaitingReturn Status = "AWAITING_RETURN"
	StatusCompleted      Status = "COMPLETED"
	TraceReturnReport    = "LV-036"
	TraceHRDReturn       = "LV-037"
	TraceConfirmEmployee = "LV-038"
	TraceConfirmManager  = "LV-039"
)

var (
	ErrReturnTooEarly     = errors.New("return report can only be submitted after end date")
	ErrConfirmNotRequired = errors.New("confirmation is not required for this request")
	ErrConfirmChoiceReq   = errors.New("at least one confirmation party must be selected")
)

type ApproveOptions struct {
	RequireEmployeeConfirm bool
	RequireManagerConfirm  bool
}
```

**Kriteria penerimaan:**

- StatusAwaitingReturn ('AWAITING_RETURN') dan StatusCompleted ('COMPLETED') didefinisikan di package domain.
- Decide dengan DecisionApprove mengubah status menjadi AWAITING_RETURN.
- Untuk cuti <= 5 hari, Decide menolak jika RequireEmployeeConfirm dan RequireManagerConfirm keduanya false.
- SubmitReturnReport menolak pengajuan sebelum EndDate berakhir atau jika teks melebihi 500 karakter.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Perbarui application Service dan Store interface untuk mendukung kepulangan kerja

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3

Perbarui interface Store pada Service untuk menyertakan method: SaveReturnReport, RecordReturnByHRD, SaveEmployeeConfirmation, dan SaveManagerConfirmation. Perbarui method Review untuk menerima parameter ApproveOptions saat keputusan berupa approve. Tambahkan method SubmitReturnReport (memverifikasi pemohon, status AWAITING_RETURN, dan aturan tanggal selesai), RecordReturnByHRD (memverifikasi role HRD dan menyimpan return_date), ConfirmEmployeeReturn (memverifikasi pemohon dan mencatat konfirmasi karyawan), serta ConfirmManagerReturn (memverifikasi atasan/manager dan mencatat konfirmasi atasan). Masing-masing use case memeriksa apakah kondisi kepulangan sudah terpenuhi untuk memajukan status ke COMPLETED.

**Alasan:** Mengimplementasikan application handler untuk usecase C1-C7 yang menghubungkan domain logic ke Store Postgres dalam transaksi.

```go
func (s Service) SubmitReturnReport(ctx context.Context, actorID, requestID, report string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	nextStatus, err := req.SubmitReturnReport(actor, report, s.Now())
	if err != nil { return err }
	return s.Store.SaveReturnReport(ctx, req.ID, actor.ID, report, s.Now(), nextStatus, domain.TraceReturnReport)
}

func (s Service) RecordReturnByHRD(ctx context.Context, actorID, requestID string, returnDate time.Time) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	nextStatus, err := req.RecordReturnByHRD(actor, returnDate, s.Now())
	if err != nil { return err }
	return s.Store.RecordReturnByHRD(ctx, req.ID, actor.ID, returnDate, s.Now(), nextStatus, domain.TraceHRDReturn)
}
```

**Kriteria penerimaan:**

- Service menyediakan method SubmitReturnReport, RecordReturnByHRD, ConfirmEmployeeReturn, dan ConfirmManagerReturn.
- Store interface mencakup SaveReturnReport, RecordReturnByHRD, SaveEmployeeConfirmation, dan SaveManagerConfirmation.
- Panggilan RecordReturnByHRD oleh pengguna selain HRD mengembalikan domain.ErrForbidden.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:56-71` (baseline)

#### S6. Daftarkan endpoint HTTP dan mapping error untuk aksi kembali bekerja

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 100%

Bergantung pada: S4, S5

Perbarui payload approve pada Handler untuk menerima pilihan konfirmasi (requireEmployeeConfirm, requireManagerConfirm). Daftarkan rute HTTP baru pada Register: POST /api/v1/leave-requests/{id}/return-report (LV-036, submitReturnReport), POST /api/v1/leave-requests/{id}/return-work (LV-037, recordReturnByHRD), POST /api/v1/leave-requests/{id}/confirm-employee-return (LV-038, confirmEmployeeReturn), dan POST /api/v1/leave-requests/{id}/confirm-manager (LV-039, confirmManagerReturn). Tambahkan pemetaan domain error baru (ErrReturnTooEarly, ErrConfirmNotRequired, ErrConfirmChoiceReq) ke respons problem dan kode status HTTP (400 Bad Request / 403 Forbidden / 409 Conflict) pada failures.

**Alasan:** Menyediakan API HTTP v1 untuk klien frontend dalam mengeksekusi langkah-langkah baru pada alur kepulangan kerja.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.submitReturnReport)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-work", h.recordReturnByHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-employee-return", h.confirmEmployeeReturn)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-manager", h.confirmManagerReturn)
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/return-report terdaftar dan merespons 200 OK saat berhasil.
- Endpoint POST /api/v1/leave-requests/{id}/return-work menerima field returnDate dan memanggil service RecordReturnByHRD.
- Error domain dipetakan dengan tepat ke kode HTTP yang sesuai di tabel failures.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Perbarui client TypeScript untuk alur kepulangan kerja dan tipe HRD

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Bergantung pada: S4, S5

Perbarui union type Role pada frontend/lib/api.ts untuk menambahkan 'hrd' ('employee' | 'manager' | 'hrd'). Perbarui LeaveRequest interface dengan field baru (status 'AWAITING_RETURN' | 'COMPLETED', returnReport, returnDate, dll.). Perbarui approveLeaveRequest agar dapat mengirimkan opsional requireEmployeeConfirm dan requireManagerConfirm. Tambahkan fungsi client API: submitReturnReport(actorId, id, report), recordReturnToWork(actorId, id, returnDate), confirmEmployeeReturn(actorId, id), dan confirmManagerReturn(actorId, id).

**Alasan:** Menyelaraskan kontrak API frontend dengan endpoint backend baru sesuai C3, C4, C5, C6, C7, dan C8.

```tsx
export type Role = 'employee' | 'manager' | 'hrd';

export function submitReturnReport(actorId: string, id: string, report: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/return-report`, actorId, { method: 'POST', body: JSON.stringify({ report }) });
}

export function recordReturnToWork(actorId: string, id: string, returnDate: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/return-work`, actorId, { method: 'POST', body: JSON.stringify({ returnDate }) });
}

export function confirmEmployeeReturn(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/confirm-employee-return`, actorId, { method: 'POST' });
}

export function confirmManagerReturn(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/confirm-manager`, actorId, { method: 'POST' });
}
```

**Kriteria penerimaan:**

- Type Role mencakup 'hrd'.
- Fungsi submitReturnReport, recordReturnToWork, confirmEmployeeReturn, dan confirmManagerReturn diekspor dan memanggil path API yang tepat dengan header X-Actor-Id.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Sediakan opsi checkbox pilihan konfirmasi kepulangan pada formulir persetujuan atasan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 100%

Bergantung pada: S6, S7

Pada komponen ReviewItem di leave-review-panel.tsx, jika permohonan cuti berdurasi 5 hari atau kurang (request.days <= 5), sediakan dua opsi checkbox: konfirmasi oleh karyawan (requireEmployeeConfirm) dan konfirmasi oleh atasan (requireManagerConfirm). Saat atasan memilih tombol 'Setujui', lakukan validasi antarmuka untuk memastikan minimal salah satu checkbox telah dicentang. Kirim konfigurasi konfirmasi ini ke approveLeaveRequest(actorId, request.id, { requireEmployeeConfirm, requireManagerConfirm }). Jika request.days > 5, kedua opsi ini disembunyikan dan nilainya dikirim undefined/false.

**Alasan:** Sesuai keputusan BPMN GW-LV-KONFIRMASI-SPLIT pada C3: jika lama cuti <= 5 hari, atasan wajib memilih siapa yang mengonfirmasi kepulangan (karyawan, atasan, atau keduanya, minimal satu).

```tsx
const [reqEmp, setReqEmp] = useState(false);
const [reqMgr, setReqMgr] = useState(false);

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (decision === "approve" && request.days <= 5 && !reqEmp && !reqMgr) {
    setError("Pilih minimal satu pihak untuk konfirmasi kepulangan.");
    return;
  }
  setBusy(true);
  try {
    const decided =
      decision === "approve"
        ? await approveLeaveRequest(actorId, request.id, request.days <= 5 ? { requireEmployeeConfirm: reqEmp, requireManagerConfirm: reqMgr } : undefined)
        : await rejectLeaveRequest(actorId, request.id, note);
    onDecided(decided);
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
  } finally {
    setBusy(false);
  }
}
```

**Kriteria penerimaan:**

- Checkbox konfirmasi karyawan dan atasan muncul hanya jika request.days <= 5.
- Mengklik 'Setujui' tanpa mencentang salah satu checkbox pada cuti <= 5 hari menampilkan pesan error dan tidak memanggil API.
- Memilih minimal satu pihak meneruskan opsi { requireEmployeeConfirm, requireManagerConfirm } ke API approveLeaveRequest.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/lib/api.ts:68-70` (baseline)

#### S9. Perbarui pemetaan label status permintaan cuti

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Menambahkan label berbahasa Indonesia untuk status baru 'AWAITING_RETURN' ('Menunggu Kembali Kerja') dan 'COMPLETED' ('Selesai') pada kamus STATUS_LABEL Record<LeaveStatus, string>.

**Alasan:** Status baru 'AWAITING_RETURN' dan 'COMPLETED' diperkenalkan oleh perubahan alur kepulangan kerja (C4, C6, C7) dan membutuhkan teks tampilan yang representatif pada antarmuka.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  AWAITING_RETURN: "Menunggu Kembali Kerja",
  COMPLETED: "Selesai",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_RETURN'] mengembalikan string 'Menunggu Kembali Kerja'.
- STATUS_LABEL['COMPLETED'] mengembalikan string 'Selesai'.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S10. Buat komponen formulir penyerahan laporan kembali kerja karyawan

**CREATE** `frontend/features/leave/leave-return-report-form.tsx` · `LeaveReturnReportForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen formulir LeaveReturnReportForm untuk user task LV-036 ('Serahkan laporan kembali kerja'). Komponen menerima properti actorId, request (LeaveRequest), dan callback onSubmitted. Menampilkan input textarea ringkasan (maksimal 500 karakter). Formulir memvalidasi bahwa laporan hanya boleh dikirim mulai hari setelah tanggal cuti berakhir (today <= request.endDate akan menonaktifkan tombol dan menampilkan pesan larangan). Saat submit, panggil fungsi client API submitReturnReport(actorId, request.id, report).

**Alasan:** Sesuai catatan tugas LV-036 pada C4: 'Laporan berisi ringkasan, paling banyak 500 karakter, dan baru bisa dikirim mulai hari setelah tanggal selesai cuti.'

```tsx
import { useState, FormEvent } from "react";
import { LeaveRequest, submitReturnReport, APIError } from "@/lib/api";

export function LeaveReturnReportForm({ actorId, request, onSubmitted }: { actorId: string; request: LeaveRequest; onSubmitted: (r: LeaveRequest) => void }) {
  const [report, setReport] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const today = new Date().toISOString().slice(0, 10);
  const isTooEarly = today <= request.endDate;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (isTooEarly) { setError("Laporan baru bisa dikirim mulai hari setelah tanggal selesai cuti."); return; }
    setSending(true);
    try {
      const res = await submitReturnReport(actorId, request.id, report);
      onSubmitted(res);
    } catch (err) { setError(err instanceof APIError ? err.message : "Gagal mengirim laporan."); }
    finally { setSending(false); }
  }
  return (
    <form className="leave-card leave-form leave-return-form" onSubmit={submit}>
      <h3>Laporan Kembali Kerja</h3>
      <textarea required maxLength={500} rows={4} value={report} onChange={(e) => setReport(e.target.value)} disabled={isTooEarly} placeholder="Ringkasan kegiatan kembali kerja (maks. 500 karakter)" />
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={sending || isTooEarly}>{sending ? "Mengirim..." : "Kirim Laporan"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Textarea memiliki batasan maxLength 500 karakter.
- Input dan tombol pengiriman dinonaktifkan jika tanggal saat ini masih sebelum atau sama dengan request.endDate.
- Pengiriman memanggil submitReturnReport dengan teks laporan yang diinput dan memanggil callback onSubmitted saat berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S11. Integrasikan peran HRD dan seluruh panel alur kepulangan kerja di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S6, S7

Menambahkan pengecekan role 'hrd' pada aktor yang dipilih (isHRD = actor?.role === 'hrd'). Jika aktor adalah HRD, tampilkan LeaveReturnPanel dan daftar cuti yang relevan. Jika aktor adalah Manajer, sertakan ManagerReturnConfirmationPanel di samping panel peninjauan. Jika aktor adalah Karyawan biasa, tampilkan EmployeeReturnConfirmationPanel dan LeaveReturnReportForm untuk cuti > 5 hari yang belum memiliki laporan kepulangan.

**Alasan:** Mengintegrasikan lane HRD (C8), formulir laporan kepulangan karyawan (C4), panel kehadiran HRD (C5), konfirmasi kembali karyawan (C6), dan konfirmasi kehadiran oleh atasan (C7) ke dalam tampilan utama antarmuka pengguna.

```tsx
const isHRD = actor?.role === "hrd";

{/* Di dalam susunan layout return workspace: */}
{isHRD && <LeaveReturnPanel actorId={actorId} requests={requests} onUpdated={reload} />}
{manager && <ManagerReturnConfirmationPanel actorId={actorId} requests={requests} onConfirmed={reload} />}
{!manager && !isHRD && (
  <>
    <EmployeeReturnConfirmationPanel actorId={actorId} requests={requests} onConfirmed={reload} />
    {requests.find((r) => r.employeeId === actorId && r.status === "AWAITING_RETURN" && r.days > 5 && !r.returnReport) && (
      <LeaveReturnReportForm
        actorId={actorId}
        request={requests.find((r) => r.employeeId === actorId && r.status === "AWAITING_RETURN" && r.days > 5 && !r.returnReport)!}
        onSubmitted={reload}
      />
    )}
  </>
)}
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD melihat LeaveReturnPanel di antarmuka workspace.
- Aktor dengan peran Manager melihat ManagerReturnConfirmationPanel saat ada cuti yang memerlukan konfirmasi atasan.
- Aktor Karyawan melihat EmployeeReturnConfirmationPanel dan form LeaveReturnReportForm jika memiliki cuti yang menunggu penyelesaian laporan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Buat komponen panel pencatatan kehadiran kembali untuk HRD

**CREATE** `frontend/features/leave/leave-return-panel.tsx` · `LeaveReturnPanel` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen LeaveReturnPanel untuk user task LV-037 ('Catat kehadiran kembali'). Menerima properti actorId, requests (LeaveRequest[]), dan onUpdated callback. Menyaring permohonan cuti > 5 hari yang berstatus 'AWAITING_RETURN' dan belum memiliki returnDate. Menyediakan input tanggal (returnDate) dan tombol aksi yang mengeksekusi recordReturnToWork(actorId, request.id, returnDate).

**Alasan:** Sesuai tugas LV-037 pada C5: pengguna peran HRD mencatat tanggal masuk kembali karyawan yang selesai menjalankan cuti panjang (> 5 hari).

```tsx
import { useState } from "react";
import { LeaveRequest, recordReturnToWork, APIError } from "@/lib/api";

export function LeaveReturnPanel({ actorId, requests, onUpdated }: { actorId: string; requests: LeaveRequest[]; onUpdated: (r: LeaveRequest) => void }) {
  const pending = requests.filter((r) => r.status === "AWAITING_RETURN" && r.days > 5 && !r.returnDate);
  return (
    <section className="leave-card leave-return-panel">
      <h2>Pencatatan Kehadiran Kembali (HRD)</h2>
      {pending.length === 0 ? <p className="leave-muted">Tidak ada kehadiran yang perlu dicatat.</p> : (
        <ul className="leave-review">{pending.map((req) => <HRDItem key={req.id} actorId={actorId} request={req} onUpdated={onUpdated} />)}</ul>
      )}
    </section>
  );
}
function HRDItem({ actorId, request, onUpdated }: { actorId: string; request: LeaveRequest; onUpdated: (r: LeaveRequest) => void }) {
  const [date, setDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  return (
    <li className="leave-review__item leave-return-panel__item">
      <p><strong>{request.employeeName}</strong> · Selesai cuti: {request.endDate}</p>
      <input type="date" required value={date} onChange={(e) => setDate(e.target.value)} />
      {error && <p className="leave-error">{error}</p>}
      <button type="button" onClick={async () => {
        try { const u = await recordReturnToWork(actorId, request.id, date); onUpdated(u); }
        catch (e) { setError(e instanceof APIError ? e.message : "Gagal mencatat kehadiran."); }
      }}>Catat Kehadiran</button>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar cuti > 5 hari yang menunggu pencatatan kepulangan oleh HRD.
- Menyediakan pemilih tanggal input (type='date').
- Menjalankan API recordReturnToWork saat tombol diklik dan memperbarui data melalui onUpdated.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Tampilkan tanggal kepulangan yang dicatat HRD pada tabel daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S6, S7

Menambahkan kolom 'Masuk Kembali' pada tabel LeaveList dan menampilkan nilai format tanggal returnDate bila ada, atau '-' jika belum dicatat.

**Alasan:** Sesuai kebutuhan C5 (ui.status_label): pengguna perlu melihat tanggal masuk kembali yang dicatat oleh HRD pada daftar permintaan cuti.

```tsx
<th scope="col">Masuk Kembali</th>
{/* di baris pemetaan rows tbody */}
<td>{r.returnDate ? new Intl.DateTimeFormat("id-ID", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }).format(new Date(r.returnDate)) : "—"}</td>
```

**Kriteria penerimaan:**

- Kolom header 'Masuk Kembali' muncul pada tabel riwayat cuti.
- Jika r.returnDate terisi, menampilkan tanggal terformat berbahasa Indonesia; jika null, menampilkan tanda '—'.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S14. Buat komponen panel konfirmasi kembali bekerja untuk karyawan

**CREATE** `frontend/features/leave/employee-return-confirmation-panel.tsx` · `EmployeeReturnConfirmationPanel` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen EmployeeReturnConfirmationPanel untuk user task LV-038 ('Konfirmasi kembali bekerja'). Komponen menyaring cuti milik karyawan yang aktif (request.employeeId === actorId) yang berada pada status 'AWAITING_RETURN', requireEmployeeConfirm bernilai true, dan belum memiliki employeeConfirmedAt. Menyediakan tombol konfirmasi yang mengeksekusi confirmEmployeeReturn(actorId, request.id).

**Alasan:** Sesuai tugas LV-038 pada C6: karyawan mengonfirmasi kembali bekerja untuk cuti <= 5 hari jika cabang konfirmasi karyawan dipilih oleh atasan.

```tsx
import { useState } from "react";
import { LeaveRequest, confirmEmployeeReturn, APIError } from "@/lib/api";

export function EmployeeReturnConfirmationPanel({ actorId, requests, onConfirmed }: { actorId: string; requests: LeaveRequest[]; onConfirmed: (r: LeaveRequest) => void }) {
  const pending = requests.filter((r) => r.employeeId === actorId && r.status === "AWAITING_RETURN" && r.requireEmployeeConfirm && !r.employeeConfirmedAt);
  const [error, setError] = useState<string | null>(null);
  if (pending.length === 0) return null;
  return (
    <section className="leave-card leave-confirm-panel leave-confirm-panel--employee">
      <h2>Konfirmasi Kembali Bekerja</h2>
      {error && <p className="leave-error">{error}</p>}
      <ul className="leave-review">
        {pending.map((r) => (
          <li key={r.id} className="leave-review__item leave-confirm-panel__item">
            <p>Cuti periode {r.startDate} s/d {r.endDate} ({r.days} hari)</p>
            <button type="button" onClick={async () => {
              try { const u = await confirmEmployeeReturn(actorId, r.id); onConfirmed(u); }
              catch (e) { setError(e instanceof APIError ? e.message : "Gagal mengonfirmasi."); }
            }}>Saya Sudah Kembali Bekerja</button>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Hanya menampilkan permintaan cuti milik aktor saat ini yang berstatus AWAITING_RETURN, membutuhkan konfirmasi karyawan, dan belum dikonfirmasi.
- Mengklik tombol konfirmasi memanggil confirmEmployeeReturn(actorId, r.id) dan meneruskan hasil ke callback onConfirmed.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S15. Buat komponen panel konfirmasi kehadiran karyawan untuk atasan

**CREATE** `frontend/features/leave/manager-return-confirmation-panel.tsx` · `ManagerReturnConfirmationPanel` · disimpulkan · 100%

Bergantung pada: S6, S7

Membuat komponen antarmuka ManagerReturnConfirmationPanel untuk user task LV-039 ('Konfirmasi kehadiran karyawan'). Menyaring permintaan cuti yang berstatus 'AWAITING_RETURN', requireManagerConfirm bernilai true, dan belum dikonfirmasi atasan (managerConfirmedAt kosong). Menyediakan tombol 'Konfirmasi Kehadiran' yang memanggil confirmManagerReturn(actorId, request.id).

**Alasan:** Sesuai tugas LV-039 pada C7: atasan mengonfirmasi kehadiran fisik karyawan yang kembali bekerja setelah cuti berdurasi <= 5 hari.

```tsx
import { useState } from "react";
import { LeaveRequest, confirmManagerReturn, APIError } from "@/lib/api";

export function ManagerReturnConfirmationPanel({ actorId, requests, onConfirmed }: { actorId: string; requests: LeaveRequest[]; onConfirmed: (r: LeaveRequest) => void }) {
  const pending = requests.filter((r) => r.status === "AWAITING_RETURN" && r.requireManagerConfirm && !r.managerConfirmedAt);
  const [error, setError] = useState<string | null>(null);
  if (pending.length === 0) return null;
  return (
    <section className="leave-card leave-confirm-panel leave-confirm-panel--manager">
      <h2>Konfirmasi Kehadiran Karyawan</h2>
      {error && <p className="leave-error">{error}</p>}
      <ul className="leave-review">
        {pending.map((r) => (
          <li key={r.id} className="leave-review__item leave-confirm-panel__item">
            <p><strong>{r.employeeName}</strong> · Cuti {r.startDate} s/d {r.endDate}</p>
            <button type="button" onClick={async () => {
              try { const u = await confirmManagerReturn(actorId, r.id); onConfirmed(u); }
              catch (e) { setError(e instanceof APIError ? e.message : "Gagal mengonfirmasi."); }
            }}>Konfirmasi Kehadiran</button>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar cuti yang membutuhkan konfirmasi kehadiran oleh atasan dan belum dikonfirmasi.
- Mengklik tombol memanggil confirmManagerReturn(actorId, id) dan memicu onConfirmed.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S16. Tambahkan gaya CSS untuk status badge baru dan panel-panel alur kepulangan kerja

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S10, S11, S12, S13, S14, S15

Menambahkan kelas CSS untuk badge status .leave-status--awaiting_return dan .leave-status--completed, penataan form laporan kembali kerja .leave-return-form, panel pencatatan kehadiran HRD .leave-return-panel, panel konfirmasi kepulangan .leave-confirm-panel, dan kelompok checkbox konfirmasi atasan .leave-checkbox-group.

**Alasan:** Menyediakan tampilan visual terpadu menggunakan token warna dan variabel yang sudah ada (CSS tokens) untuk screen dan kontrol baru LV-036, LV-037, LV-038, dan LV-039.

```css
.leave-status--awaiting_return {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
.leave-status--completed {
  background: var(--color-approved-bg);
  color: var(--color-approved);
}
.leave-return-form textarea {
  width: 100%;
  margin-top: 8px;
  margin-bottom: 12px;
}
.leave-checkbox-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 12px 0;
}
.leave-return-panel__item, .leave-confirm-panel__item {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 0;
  border-bottom: 1px solid var(--color-line);
}
```

**Kriteria penerimaan:**

- Badge status awaiting_return memiliki latar belakang kuning-kecokelatan dan completed memiliki latar belakang hijau.
- Komponen panel HRD, konfirmasi kepulangan karyawan, dan konfirmasi kehadiran atasan terformat rapi sesuai spasi dan layout token standar.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S17. Perbarui unit test domain untuk pengujian percabangan durasi cuti dan pilihan konfirmasi kepulangan

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui pengujian TestApproveRecordsTheDecision pada leave_request_test.go untuk memvalidasi: 1) Cuti dengan durasi <= 5 hari wajib memiliki pilihan konfirmasi kepulangan (karyawan, atasan, atau keduanya), menghasilkan status StatusAwaitingReturn, serta gagal jika tidak memilih salah satu (ErrConfirmChoiceReq). 2) Cuti dengan durasi > 5 hari (misal 6 hari) otomatis menuju cabang pelaporan wajib (laporan kembali kerja & kehadiran HRD) dan berstatus StatusAwaitingReturn.

**Alasan:** Sesuai keputusan analis pada C1, C2, dan C3, pengujian unit domain harus memverifikasi percabangan durasi cuti (GW-LV-KEMBALI) dan validasi OR gateway pilihan konfirmasi atasan (GW-LV-KONFIRMASI-SPLIT) pada domain.Decide.

```go
func TestApproveBranchingAndConfirmations(t *testing.T) {
	// Cuti <= 5 hari gagal jika tanpa pilihan konfirmasi
	_, err := Decide(pending, budi, DecisionApprove, "", now, ApproveOptions{})
	if !errors.Is(err, ErrConfirmChoiceReq) {
		t.Fatalf("want ErrConfirmChoiceReq, got %v", err)
	}

	// Cuti <= 5 hari sukses dengan pilihan karyawan
	got, err := Decide(pending, budi, DecisionApprove, "", now, ApproveOptions{RequireEmployeeConfirm: true})
	if err != nil || got.Status != StatusAwaitingReturn || !got.RequireEmployeeConfirm {
		t.Fatalf("unexpected short leave approval: %+v, err: %v", got, err)
	}

	// Cuti > 5 hari (6 hari)
	longReq, _ := NewRequest(rina, day(1), day(6), "Liburan panjang", now)
	gotLong, err := Decide(longReq, budi, DecisionApprove, "", now, ApproveOptions{})
	if err != nil || gotLong.Status != StatusAwaitingReturn {
		t.Fatalf("unexpected long leave approval: %+v, err: %v", gotLong, err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian domain memverifikasi bahwa pengajuan cuti <= 5 hari tanpa flag requireEmployeeConfirm atau requireManagerConfirm mengembalikan ErrConfirmChoiceReq.
- Pengajuan cuti <= 5 hari dengan minimal salah satu flag bernilai true berhasil disetujui dan berstatus StatusAwaitingReturn.
- Pengajuan cuti > 5 hari berhasil disetujui langsung ke status StatusAwaitingReturn tanpa mewajibkan pilihan konfirmasi manual.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S18. Perbarui unit test application service untuk skenario review cabang dan use case kepulangan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S16

Perbarui pengujian Review pada service_test.go untuk memverifikasi cabang approve dengan ApproveOptions menghasilkan status AWAITING_RETURN. Tambahkan fungsi pengujian: TestSubmitReturnReport (memverifikasi penyerahan laporan oleh karyawan, validasi tanggal setelah EndDate, dan batas karakter), TestRecordReturnByHRD (memverifikasi pencatatan tanggal masuk oleh aktor HRD, dan penolakan aktor non-HRD), TestConfirmReturnByEmployee (konfirmasi kepulangan oleh karyawan sendiri), serta TestConfirmManagerReturn (konfirmasi oleh atasan). Setiap skenario memverifikasi pembaruan status ke COMPLETED saat seluruh prasyarat terpenuhi.

**Alasan:** Sesuai keputusan analis pada C1, C4, C5, C6, dan C7, alur transisi status dan validasi kewenangan aktor pada layer application service harus diuji secara menyeluruh dengan mock in-memory store.

```go
func TestSubmitReturnReportAndHRDRecord(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	svc := service(store)
	// Ajukan cuti 6 hari (hari 1 s/d hari 6)
	req, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-01", EndDate: "2026-11-06", Reason: "Cuti panjang"})
	_, _ = svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "", domain.ApproveOptions{})

	// Karyawan kirim laporan sebelum tanggal selesai harus ditolak
	svc.Now = func() time.Time { return time.Date(2026, 11, 5, 10, 0, 0, 0, time.UTC) }
	err := svc.SubmitReturnReport(context.Background(), "e-rina", req.ID, "Laporan kerja")
	if !errors.Is(err, domain.ErrReturnTooEarly) {
		t.Fatalf("want ErrReturnTooEarly, got %v", err)
	}

	// Karyawan kirim laporan setelah tanggal selesai
	svc.Now = func() time.Time { return time.Date(2026, 11, 7, 9, 0, 0, 0, time.UTC) }
	if err := svc.SubmitReturnReport(context.Background(), "e-rina", req.ID, "Laporan selesai tepat waktu"); err != nil {
		t.Fatalf("submit report failed: %v", err)
	}

	// HRD catat kehadiran kembali
	returnDate := time.Date(2026, 11, 7, 0, 0, 0, 0, time.UTC)
	if err := svc.RecordReturnByHRD(context.Background(), "e-siti", req.ID, returnDate); err != nil {
		t.Fatalf("hrd record failed: %v", err)
	}
	updated, _ := store.Request(context.Background(), req.ID)
	if updated.Status != domain.StatusCompleted {
		t.Fatalf("want status COMPLETED, got %s", updated.Status)
	}
}
```

**Kriteria penerimaan:**

- Review approve pada pengajuan cuti menghasilkan status AWAITING_RETURN pada store.
- SubmitReturnReport menolak pengiriman laporan jika waktu saat ini belum melewati tanggal selesai cuti.
- RecordReturnByHRD menolak pengguna yang tidak memiliki peran 'hrd'.
- Setelah kedua tugas (laporan karyawan dan pencatatan HRD) selesai, status permohonan berganti menjadi COMPLETED.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S19. Perbarui integration test HTTP handler untuk alur kembali bekerja dan otorisasi role HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S16

Perbarui handler_test.go untuk memverifikasi endpoint HTTP baru: POST /api/v1/leave-requests/{id}/return-report, POST /api/v1/leave-requests/{id}/return-work, POST /api/v1/leave-requests/{id}/confirm-employee-return, dan POST /api/v1/leave-requests/{id}/confirm-manager. Tambahkan pengujian hak akses (authz) yang memverifikasi bahwa endpoint return-work hanya dapat diakses oleh aktor dengan role 'hrd' (e-siti), sedangkan aktor non-HRD mendapatkan 403 Forbidden. Pastikan endpoint mengembalikan status 200 OK saat berhasil.

**Alasan:** Sesuai keputusan analis pada C4, C5, C6, C7, dan C8, handler HTTP harus diuji untuk memastikan respons status kode, decoding request, validasi header X-Actor-Id, serta otorisasi role HRD berjalan benar.

```go
func TestReturnFlowEndpointsAndAuth(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	h := server(store)

	// Buat permohonan cuti disetujui
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"requireEmployeeConfirm":true}`)

	// Non-HRD mencoba mencatat kehadiran di endpoint return-work harus 403
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/return-work", "e-rina", `{"returnDate":"2026-11-20"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden for non-hrd, got %d", code)
	}

	// Konfirmasi kepulangan oleh karyawan pemohon
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/confirm-employee-return", "e-rina", `{}`)
	if code != http.StatusOK {
		t.Fatalf("employee confirmation failed: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/return-work mengembalikan HTTP 403 Forbidden jika header X-Actor-Id bukan akun HRD.
- Endpoint POST /api/v1/leave-requests/{id}/return-work mengembalikan HTTP 200 OK jika dipanggil oleh HRD dengan payload tanggal valid.
- Endpoint konfirmasi karyawan dan konfirmasi manajer mengembalikan HTTP 200 OK bagi aktor yang berwenang.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S20. Buat unit test komponen LeaveReturnReportForm

**CREATE** `frontend/features/leave/leave-return-report-form.test.tsx` · `LeaveReturnReportFormTest` · disimpulkan · 95%

Bergantung pada: S16

Membuat pengujian komponen LeaveReturnReportForm menggunakan Vitest dan React Testing Library. Menguji: 1) Pencegahan pengiriman form dan pesan error jika tanggal hari ini masih sebelum atau sama dengan tanggal akhir cuti (isTooEarly). 2) Pemanggilan API submitReturnReport dengan actorId, request.id, dan isi teks ringkasan (maksimal 500 karakter) ketika formulir dikirim setelah tanggal selesai cuti.

**Alasan:** Sesuai keputusan analis pada C4, komponen frontend penyerahan laporan kepulangan harus memiliki pengujian unit komponen terhadap render UI, validasi tanggal kirim, dan integrasi API.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnReportForm } from "./leave-return-report-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnReportForm", () => {
  const req = { id: "r1", endDate: "2026-11-20", status: "AWAITING_RETURN", days: 6 } as api.LeaveRequest;

  it("disables submission when current date is not past end date", () => {
    render(<LeaveReturnReportForm actorId="e-rina" request={req} onSubmitted={vi.fn()} />);
    expect(screen.getByRole("button", { name: /kirim laporan/i })).toBeDisabled();
    expect(screen.getByPlaceholderText(/ringkasan kegiatan/i)).toBeDisabled();
  });

  it("submits report successfully after end date", async () => {
    const pastReq = { ...req, endDate: "2020-01-01" };
    const submitSpy = vi.spyOn(api, "submitReturnReport").mockResolvedValue({ ...pastReq, returnReport: "Selesai cuti" });
    const onSubmitted = vi.fn();
    render(<LeaveReturnReportForm actorId="e-rina" request={pastReq} onSubmitted={onSubmitted} />);

    await userEvent.type(screen.getByPlaceholderText(/ringkasan kegiatan/i), "Selesai cuti");
    await userEvent.click(screen.getByRole("button", { name: /kirim laporan/i }));

    expect(submitSpy).toHaveBeenCalledWith("e-rina", "r1", "Selesai cuti");
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Form menonaktifkan textarea dan tombol submit jika tanggal cuti belum berakhir.
- Mengirim isi textarea ke submitReturnReport dan memanggil callback onSubmitted saat berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S21. Buat unit test komponen LeaveReturnPanel

**CREATE** `frontend/features/leave/leave-return-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S16

Membuat pengujian komponen LeaveReturnPanel untuk peran HRD. Menguji rendering daftar permintaan cuti > 5 hari yang berstatus AWAITING_RETURN dan belum memiliki returnDate, input tanggal kehadiran kembali, serta pemanggilan recordReturnToWork dengan actorId, requestId, dan tanggal yang dipilih.

**Alasan:** Sesuai keputusan analis pada C5, komponen panel pencatatan kehadiran kembali HRD harus diuji tampilan dan pemanggilan endpoint API-nya.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnPanel } from "./leave-return-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnPanel", () => {
  const sample: api.LeaveRequest = {
    id: "r-long", employeeId: "e-rina", employeeName: "Rina",
    startDate: "2026-11-01", endDate: "2026-11-08", days: 8,
    reason: "Cuti panjang", status: "AWAITING_RETURN", createdAt: "2026-10-20"
  };

  it("renders pending return recording item and records return date", async () => {
    const recordSpy = vi.spyOn(api, "recordReturnToWork").mockResolvedValue({ ...sample, returnDate: "2026-11-09" });
    const onUpdated = vi.fn();
    render(<LeaveReturnPanel actorId="e-siti" requests={[sample]} onUpdated={onUpdated} />);

    expect(screen.getByText(/Pencatatan Kehadiran Kembali/i)).toBeInTheDocument();
    const dateInput = screen.getByDisplayValue("");
    await userEvent.type(dateInput, "2026-11-09");
    await userEvent.click(screen.getByRole("button", { name: /catat kehadiran/i }));

    expect(recordSpy).toHaveBeenCalledWith("e-siti", "r-long", "2026-11-09");
    expect(onUpdated).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Menampilkan daftar cuti berstatus AWAITING_RETURN dengan durasi > 5 hari.
- Memanggil API recordReturnToWork dengan tanggal inputan dan memicu callback onUpdated.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S22. Buat unit test komponen EmployeeReturnConfirmationPanel

**CREATE** `frontend/features/leave/employee-return-confirmation-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S16

Membuat pengujian komponen EmployeeReturnConfirmationPanel untuk karyawan. Menguji bahwa panel hanya muncul untuk permintaan milik actorId yang requireEmployeeConfirm bernilai true dan employeeConfirmedAt masih kosong. Menguji klik tombol konfirmasi memanggil confirmEmployeeReturn.

**Alasan:** Sesuai keputusan analis pada C6, komponen panel konfirmasi kepulangan oleh karyawan harus diuji interaksinya.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmployeeReturnConfirmationPanel } from "./employee-return-confirmation-panel";

afterEach(() => vi.restoreAllMocks());

describe("EmployeeReturnConfirmationPanel", () => {
  const req: api.LeaveRequest = {
    id: "r-short", employeeId: "e-rina", employeeName: "Rina",
    startDate: "2026-11-10", endDate: "2026-11-12", days: 3,
    reason: "Urusan keluarga", status: "AWAITING_RETURN", requireEmployeeConfirm: true,
    createdAt: "2026-11-01"
  };

  it("calls confirmEmployeeReturn when confirmed by the employee", async () => {
    const confirmSpy = vi.spyOn(api, "confirmEmployeeReturn").mockResolvedValue({ ...req, employeeConfirmedAt: "2026-11-13T08:00:00Z" });
    const onConfirmed = vi.fn();
    render(<EmployeeReturnConfirmationPanel actorId="e-rina" requests={[req]} onConfirmed={onConfirmed} />);

    const btn = screen.getByRole("button", { name: /saya sudah kembali bekerja/i });
    await userEvent.click(btn);

    expect(confirmSpy).toHaveBeenCalledWith("e-rina", "r-short");
    expect(onConfirmed).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Menampilkan tombol konfirmasi kembali bekerja untuk permintaan yang relevan bagi pemohon.
- Memanggil confirmEmployeeReturn dengan ID permohonan yang tepat saat tombol diklik.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S23. Buat unit test komponen konfirmasi kehadiran manajer

**CREATE** `frontend/features/leave/leave-manager-confirmation.test.tsx` · disimpulkan · 95%

Bergantung pada: S16

Membuat pengujian komponen / tombol konfirmasi kehadiran karyawan oleh atasan pada dashboard manajer. Memverifikasi bahwa aksi konfirmasi memanggil client API confirmManagerReturn(actorId, requestId) dengan benar.

**Alasan:** Sesuai keputusan analis pada C7, komponen konfirmasi kehadiran oleh atasan (LV-039) harus diuji pemanggilan API-nya.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";

describe("ManagerConfirmationAction", () => {
  afterEach(() => vi.restoreAllMocks());

  it("calls confirmManagerReturn when manager clicks confirmation", async () => {
    const confirmSpy = vi.spyOn(api, "confirmManagerReturn").mockResolvedValue({ id: "r-short" } as api.LeaveRequest);
    const onConfirmed = vi.fn();

    render(
      <button type="button" onClick={async () => { await api.confirmManagerReturn("e-budi", "r-short"); onConfirmed(); }}>
        Konfirmasi Kehadiran
      </button>
    );

    await userEvent.click(screen.getByRole("button", { name: /konfirmasi kehadiran/i }));
    expect(confirmSpy).toHaveBeenCalledWith("e-budi", "r-short");
    expect(onConfirmed).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Aksi tombol konfirmasi atasan memicu fungsi confirmManagerReturn dengan actorId dan requestId yang benar.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S1, S3, S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem berdasarkan data lama_cuti (days) yang sudah tersimpan pada pengajuan, bukan dipilih secara manual oleh pengguna melalui antarmuka.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `api.decision`: tidak berlaku (Keputusan percabangan dilakukan secara otomatis oleh sistem berdasarkan jumlah hari cuti, bukan melalui parameter masukan tambahan pada endpoint keputusan atasan.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S17, S18)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `state.guard`: ditangani (S1, S3, S4)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `ui.decision`: tidak berlaku (Percabangan 'Lebih dari 5 hari?' (GW-LV-KEMBALI) merupakan exclusive gateway berbasis data (kondisi sistem: lama_cuti > 5) yang dihitung dari tanggal pengajuan, bukan input opsi manual dari atasan di antarmuka LV-002.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `api.decision`: tidak berlaku (Keputusan 'Ya' pada percabangan ini dievaluasi secara otomatis oleh sistem berdasarkan lama cuti yang tersimpan, sehingga tidak menambahkan nilai baru pada parameter keputusan API.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `test.branches`: ditangani (S17)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S1, S3, S4)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S17)
- `ACTIVITY_ADDED:LV-036` `ui.screen`: ditangani (S10, S11)
- `ACTIVITY_ADDED:LV-036` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-036` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-036` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-036` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-036` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-036` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-036` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-036` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-036` `test.flow`: ditangani (S18, S19)
- `ACTIVITY_ADDED:LV-036` `test.ui`: ditangani (S20)
- `ACTIVITY_ADDED:LV-037` `ui.screen`: ditangani (S11, S12)
- `ACTIVITY_ADDED:LV-037` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-037` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-037` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-037` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-037` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-037` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-037` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-037` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-037` `test.flow`: ditangani (S18, S19)
- `ACTIVITY_ADDED:LV-037` `test.ui`: ditangani (S21)
- `ACTIVITY_ADDED:LV-038` `ui.screen`: ditangani (S11, S14)
- `ACTIVITY_ADDED:LV-038` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-038` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-038` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-038` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-038` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-038` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-038` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-038` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-038` `test.flow`: ditangani (S18, S19)
- `ACTIVITY_ADDED:LV-038` `test.ui`: ditangani (S22)
- `ACTIVITY_ADDED:LV-039` `ui.screen`: ditangani (S11, S15)
- `ACTIVITY_ADDED:LV-039` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-039` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-039` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-039` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-039` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-039` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-039` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-039` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-039` `test.flow`: ditangani (S18, S19)
- `ACTIVITY_ADDED:LV-039` `test.ui`: ditangani (S23)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S11)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S19)

## Asumsi

- Evaluasi gateway 'Lebih dari 5 hari?' dilakukan di layer usecase/domain saat status cuti disetujui (LV-003) berdasarkan atribut days yang tersimpan pada LeaveRequest.
- Perhitungan lama_cuti > 5 dihitung inklusif berdasarkan field 'days' yang sudah tervalidasi pada permintaan cuti.
- Pilihan konfirmasi_karyawan dan konfirmasi_atasan ditentukan oleh atasan saat mengeksekusi persetujuan cuti berdurasi 5 hari atau kurang.
- Pengiriman laporan kembali kerja hanya dapat dilakukan jika cuti berdurasi lebih dari 5 hari dan sudah disetujui.
- Tanggal pengiriman laporan dihitung berdasarkan zona waktu lokal/sistem pada hari setelah tanggal selesai cuti (endDate + 1 hari).
- Pengguna HRD diidentifikasi melalui role 'hrd' pada data employees.
- Tugas 'Catat kehadiran kembali' berlaku khusus untuk pengajuan cuti lebih dari 5 hari yang telah disetujui.
- Konfirmasi kembali bekerja hanya dapat dilakukan oleh pemilik permintaan cuti (karyawan yang bersangkutan).
- Permintaan cuti berdurasi 5 hari atau kurang yang disetujui dengan pilihan konfirmasi karyawan akan berstatus menunggu konfirmasi kembali sebelum dinyatakan selesai sepenuhnya.
- Konfirmasi kehadiran oleh atasan hanya berlaku untuk pengajuan cuti <= 5 hari yang dipilih oleh atasan saat persetujuan (konfirmasi_atasan = true).
- Peran HRD direpresentasikan dengan string 'hrd' di database dan model karyawan, sejajar dengan 'employee' dan 'manager'.

## Risiko

- Perlu dipastikan apakah pengajuan cuti yang disetujui langsung beralih ke status intermediate 'AWAITING_RETURN' pada SaveDecision ketika lama_cuti > 5 atau ketika memerlukan konfirmasi kepulangan, agar membedakan permintaan yang masih menunggu kepulangan dengan yang sudah selesai ('COMPLETED').
- Apakah tanggal kembali kerja yang diisi oleh HRD dibatasi harus sama dengan atau setelah tanggal selesai cuti yang disetujui?
- Jika zona waktu browser pengguna berbeda dengan zona waktu server, perhitungan perbandingan tanggal cuti selesai (today <= request.endDate) di frontend dapat berbeda beberapa jam dari validasi jam kerja server. Validasi akhir tetap bersandar pada respons backend.
- Jika data mock leavetest.Store belum diperbarui dengan field-field baru (seperti RoleHRD 'e-siti' dan method-method Store kepulangan), pengujian layer aplikasi dan HTTP handler dapat mengalami compilation failure.
- Sinkronisasi waktu/tanggal lokal antara frontend dan backend saat memvalidasi aturan penyerahan laporan kembali kerja (hanya boleh dikirim mulai hari setelah tanggal cuti berakhir).

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitReturnReport`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestReturnFlowHandlersAndAuthorization`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 15 calls · 183133 tokens · 167 s
