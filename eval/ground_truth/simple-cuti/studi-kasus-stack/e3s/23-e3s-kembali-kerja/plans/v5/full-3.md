# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:39 UTC

## Ringkasan

Rencana perubahan ini menambahkan alur kepulangan/kembali bekerja setelah cuti disetujui, mencakup percabangan paralel untuk cuti di atas 5 hari (laporan karyawan dan pencatatan oleh role HRD baru) serta percabangan inklusif untuk cuti 5 hari atau kurang (konfirmasi oleh karyawan, atasan, atau keduanya). Rencana telah mencakup migrasi skema baru, pembaruan lapis domain/usecase/HTTP, integrasi UI, dan pengujian secara komprehensif.

## Perubahan BPMN

- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT`: "Catat cuti disetujui" gained the outcome "Tidak" leading to an invisible AND-OR stack task (split side).
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT`: "Catat cuti disetujui" gained the outcome "Ya" leading to an invisible AND-OR stack task (split side).
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT`: New decision after an invisible AND-OR stack task (split side): when konfirmasi_karyawan goes to "Konfirmasi kembali bekerja"; when konfirmasi_atasan goes to "Konfirmasi kehadiran karyawan".
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI`: New AND-OR stack: a choice now leads straight into a parallel block and a multi-choice block ("Konfirmasi kembali bekerja", "Konfirmasi kehadiran karyawan", "Serahkan laporan kembali kerja", "Catat kehadiran kembali"). · τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT
- `ACTIVITY_ADDED:LV-036`: Added "Serahkan laporan kembali kerja" (Karyawan).
- `ACTIVITY_ADDED:LV-037`: Added "Catat kehadiran kembali" (HRD).
- `ACTIVITY_ADDED:LV-038`: Added "Konfirmasi kembali bekerja" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-039`: Added "Konfirmasi kehadiran karyawan" (Atasan) on a branch of a decision.
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-003>LV-007`: "Catat cuti disetujui" no longer leads to "Lihat keputusan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah tanggal masuk kembali yang diisi oleh HRD dibatasi harus setelah tanggal selesai cuti atau ada rentang tanggal tertentu yang diizinkan?
- **Perlu dikonfirmasi**: Apakah status pengajuan cuti langsung berpindah atau menunggu penyelesaian cabang paralel 'Serahkan laporan kembali kerja' terlebih dahulu sebelum status akhir cuti selesai?
- **Perlu dikonfirmasi**: Kapan persisnya konfirmasi kepulangan oleh karyawan dapat dilakukan: apakah boleh kapan saja setelah cuti disetujui, atau dibatasi hanya mulai hari terakhir / setelah cuti selesai?
- **Perlu dikonfirmasi**: Apakah atasan yang mengonfirmasi kehadiran karyawan harus sama dengan atasan yang menyetujui permintaan cuti tersebut, atau boleh sembarang atasan?
- **Perlu dikonfirmasi**: Apakah konfirmasi kehadiran oleh atasan memiliki batas waktu tertentu setelah tanggal selesai cuti?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S3, S7 | - | S18 |
| Catat cuti disetujui · `ADD_BRANCH` | S1, S2 | S3, S7 | - | S18, S19 |
| Konfirmasi kembali bekerja · `ADD_DECISION` | S1, S2 | S3, S4, S7, S9 | S11 | S18, S20 |
| Konfirmasi kembali bekerja · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S7, S8, S9 | S10, S11, S12 | S18, S19, S20, S21, S22, S23, S24, S25 |
| Serahkan laporan kembali kerja · `ACTIVITY_ADDED` | S1, S2 | S5, S6, S7, S8, S9 | S10, S12, S13, S14, S17 | S19, S20, S22 |
| Catat kehadiran kembali · `ACTIVITY_ADDED` | S1, S2 | S5, S6, S7, S8, S9 | S10, S12, S13, S15, S17 | S19, S20, S23 |
| Konfirmasi kembali bekerja · `ACTIVITY_ADDED` | S1, S2 | S4, S6, S7, S8, S9 | S10, S12, S13, S16, S17 | S19, S20, S24 |
| Konfirmasi kehadiran karyawan · `ACTIVITY_ADDED` | S1, S2 | S4, S6, S7, S8, S9 | S10, S11, S13, S17 | S19, S20, S25 |
| HRD · `LANE_ADDED` | S1, S2 | S7 | S10, S12 | S26 |
| Catat cuti disetujui · `SUCCESSOR_REMOVED` | S1, S2 | S3 | - | - |

## Langkah per lapisan

### Database

#### S1. Buat migrasi database untuk alur kembali bekerja dan role HRD

**CREATE** `backend/migrations/000003_add_return_flow_and_hrd.up.sql` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Menambahkan migration baru yang memperbarui CHECK constraint pada tabel employees agar mendukung role 'hrd', memperbarui CHECK constraint pada kolom status di tabel leave_requests untuk mencakup status baru ('AWAITING_RETURN' dan 'COMPLETED'), serta menambahkan kolom-kolom baru pada leave_requests: return_flow (PARALLEL/INCLUSIVE), konfirmasi_karyawan (BOOLEAN), konfirmasi_atasan (BOOLEAN), return_report (VARCHAR(500)), return_reported_at (TIMESTAMPTZ), return_date (DATE), employee_confirmed_at (TIMESTAMPTZ), dan manager_confirmed_at (TIMESTAMPTZ). Selain itu, tambahkan 1 pengguna HRD demo (misal 'e-siti') ke tabel employees.

**Alasan:** Sesuai perubahan C1-C10 dan BPMN baru, pengajuan cuti yang disetujui tidak lagi langsung selesai melainkan masuk ke alur kepulangan (AND-OR stack). Cuti > 5 hari wajib laporan kembali kerja dan pencatatan kehadiran HRD (role baru HRD pada C9), sedangkan cuti <= 5 hari membutuhkan pemilihan konfirmasi (karyawan, atasan, atau keduanya). Data ini perlu disimpan dan divalidasi pada schema Postgres.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'AWAITING_RETURN', 'COMPLETED'));

ALTER TABLE leave_requests
    ADD COLUMN return_flow TEXT CHECK (return_flow IN ('PARALLEL', 'INCLUSIVE')),
    ADD COLUMN konfirmasi_karyawan BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN konfirmasi_atasan BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN return_report TEXT CHECK (return_report IS NULL OR char_length(return_report) <= 500),
    ADD COLUMN return_reported_at TIMESTAMPTZ,
    ADD COLUMN return_date DATE,
    ADD COLUMN employee_confirmed_at TIMESTAMPTZ,
    ADD COLUMN manager_confirmed_at TIMESTAMPTZ;

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti HRD', 'hrd');
```

**Kriteria penerimaan:**

- Migrasi 000003_add_return_flow_and_hrd.up.sql dapat dieksekusi tanpa error pada database PostgreSQL.
- Role 'hrd' valid untuk kolom role di tabel employees.
- Tabel leave_requests dapat menerima status 'AWAITING_RETURN' dan 'COMPLETED'.
- Kolom return_report, return_date, return_flow, konfirmasi_karyawan, konfirmasi_atasan, employee_confirmed_at, dan manager_confirmed_at tersimpan sesuai constraint.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk alur kembali bekerja dan role HRD

**CREATE** `backend/migrations/000003_add_return_flow_and_hrd.down.sql` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Menyediakan skrip rollback untuk menghapus data demo HRD, menghapus kolom baru terkait alur kembali bekerja pada leave_requests, serta mengembalikan constraint role dan status ke versi awal.

**Alasan:** Setiap file migrasi .up.sql memerlukan pasangan .down.sql untuk memastikan database dapat di-rollback secara konsisten sesuai konvensi golang-migrate proyek.

```sql
DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS manager_confirmed_at,
    DROP COLUMN IF EXISTS employee_confirmed_at,
    DROP COLUMN IF EXISTS return_date,
    DROP COLUMN IF EXISTS return_reported_at,
    DROP COLUMN IF EXISTS return_report,
    DROP COLUMN IF EXISTS konfirmasi_atasan,
    DROP COLUMN IF EXISTS konfirmasi_karyawan,
    DROP COLUMN IF EXISTS return_flow;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Skrip migrasi rollback berhasil dijalankan dan mengembalikan schema leave_requests serta employees ke struktur migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui SaveDecision untuk menginisialisasi alur kembali kerja saat disetujui

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Perbarui Store.SaveDecision agar ketika atasan menyetujui (status transisi ke 'AWAITING_RETURN' atau 'APPROVED' menuju proses kepulangan), fungsi menyimpan konfigurasi return_flow ('PARALLEL' jika days > 5, 'INCLUSIVE' jika <= 5) beserta flag konfirmasi_karyawan dan konfirmasi_atasan yang dipilih atasan. Status record disimpan sebagai AWAITING_RETURN dengan status guard tetap memeriksa status awal 'SUBMITTED'.

**Alasan:** Sesuai perubahan C1, C2, C3, dan C10, keputusan persetujuan cuti tidak lagi menandai pengajuan selesai melainkan memulai alur kepulangan sesuai durasi cuti dan pilihan konfirmasi dari atasan.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    return_flow = $6, konfirmasi_karyawan = $7, konfirmasi_atasan = $8
WHERE id::text = $1 AND status = 'SUBMITTED'`, 
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.ReturnFlow, req.KonfirmasiKaryawan, req.KonfirmasiAtasan)
		if err != nil {
			return fmt.Errorf("save decision: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- SaveDecision memperbarui field return_flow, konfirmasi_karyawan, dan konfirmasi_atasan di database.
- Status berubah menjadi AWAITING_RETURN bila disetujui, atau REJECTED bila ditolak.
- Conflict (domain.ErrConflict) tetap dikembalikan bila status awal bukan SUBMITTED.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasikan fungsi store untuk konfirmasi kepulangan blok inklusif

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Tambahkan method ConfirmEmployeeReturn(ctx, reqID, actorID, trace) untuk task LV-038 dan ConfirmManagerReturn(ctx, reqID, actorID, trace) untuk task LV-039. Method memperbarui masing-masing employee_confirmed_at atau manager_confirmed_at pada leave_requests dengan guard status = 'AWAITING_RETURN'. Method mengevaluasi apakah seluruh cabang yang dipilih (konfirmasi_karyawan dan konfirmasi_atasan) telah selesai: jika ya, status diperbarui menjadi 'COMPLETED' (sinkronisasi join R4/R5) dan leave_event dicatat.

**Alasan:** Sesuai C3, C4, C7, dan C8, blok inklusif R3-R4 hanya menunggu konfirmasi dari pihak yang dipilih saat persetujuan. Setelah seluruh pihak terpilih mengonfirmasi, alur bergabung di R4 lalu ke R5.

```go
func (s Store) ConfirmEmployeeReturn(ctx context.Context, id, actorID string, confirmedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var completed bool
		err := tx.QueryRow(ctx, `
UPDATE leave_requests
SET employee_confirmed_at = $2,
    status = CASE WHEN (NOT konfirmasi_atasan OR manager_confirmed_at IS NOT NULL) THEN 'COMPLETED' ELSE status END
WHERE id::text = $1 AND status = 'AWAITING_RETURN' AND konfirmasi_karyawan = TRUE AND employee_confirmed_at IS NULL
RETURNING status = 'COMPLETED'`, id, confirmedAt).Scan(&completed)
		if err != nil {
			if errors.Is(err, pgx.ErrNoRows) { return domain.ErrConflict }
			return fmt.Errorf("confirm employee return: %w", err)
		}
		status := "AWAITING_RETURN"
		if completed { status = "COMPLETED" }
		return event(ctx, tx, id, actorID, trace, status, map[string]any{"confirmed": true})
	})
}
```

**Kriteria penerimaan:**

- ConfirmEmployeeReturn dan ConfirmManagerReturn mencatat timestamp konfirmasi masing-masing pihak.
- Status berubah menjadi COMPLETED tepat saat seluruh cabang yang dipilih (sesuai flag konfirmasi_karyawan dan konfirmasi_atasan) telah terkonfirmasi.
- Event LV-038 dan LV-039 tercatat di leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Implementasikan fungsi store untuk penyelesaian task kembali kerja paralel (Karyawan dan HRD)

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Tambahkan method SaveReturnReport(ctx, reqID, actorID, report, trace) untuk task 'Serahkan laporan kembali kerja' (LV-036) dan RecordReturnWork(ctx, reqID, actorID, returnDate, trace) untuk task 'Catat kehadiran kembali' (LV-037). Kedua fungsi ini memperbarui field masing-masing pada leave_requests dengan guard status = 'AWAITING_RETURN'. Jika kedua cabang paralel sudah terisi (return_reported_at IS NOT NULL dan return_date IS NOT NULL), fungsi otomatis mentransisikan status cuti menjadi 'COMPLETED' (sinkronisasi join R2/R5) dalam transaksi yang sama dan menulis leave_event.

**Alasan:** Sesuai C4, C5, dan C6, blok paralel R1-R2 mensyaratkan kedua cabang selesai sebelum alur dapat berlanjut ke penyelesaian pengajuan cuti (R5). Status pengajuan harus sinkron dan atomic.

```go
func (s Store) SaveReturnReport(ctx context.Context, id, actorID, report string, reportedAt time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var completed bool
		err := tx.QueryRow(ctx, `
UPDATE leave_requests
SET return_report = $2, return_reported_at = $3,
    status = CASE WHEN return_date IS NOT NULL THEN 'COMPLETED' ELSE status END
WHERE id::text = $1 AND status = 'AWAITING_RETURN' AND return_reported_at IS NULL
RETURNING status = 'COMPLETED'`, id, report, reportedAt).Scan(&completed)
		if err != nil {
			if errors.Is(err, pgx.ErrNoRows) { return domain.ErrConflict }
			return fmt.Errorf("save return report: %w", err)
		}
		status := "AWAITING_RETURN"
		if completed { status = "COMPLETED" }
		return event(ctx, tx, id, actorID, trace, status, map[string]any{"report": report})
	})
}
```

**Kriteria penerimaan:**

- SaveReturnReport menyimpan return_report dan return_reported_at dengan guard id dan status AWAITING_RETURN.
- Jika return_date sudah terisi sebelumnya, status otomatis berubah menjadi COMPLETED.
- Event LV-036 dicatat ke tabel leave_events dalam transaksi yang sama.
- RecordReturnWork bekerja dengan mekanisme sinkronisasi serupa untuk tanggal kembali HRD.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:43-51` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S6. Perbarui pemindaian (scan) query leave_requests untuk menyertakan field alur kembali kerja

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `scan` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Perbarui query SELECT konstanta dan fungsi helper scan pada store.go agar membaca kolom-kolom baru: return_flow, konfirmasi_karyawan, konfirmasi_atasan, return_report, return_reported_at, return_date, employee_confirmed_at, dan manager_confirmed_at ke dalam struct domain.LeaveRequest.

**Alasan:** Data alur kepulangan yang disimpan di tabel leave_requests harus dapat dibaca kembali oleh query seperti Requests() dan GetByID() untuk ditampilkan di antarmuka pengguna.

```go
// In selectRequest query string and scan function:
func scan(row pgx.CollectableRow) (domain.LeaveRequest, error) {
	var r domain.LeaveRequest
	err := row.Scan(
		&r.ID, &r.EmployeeID, &r.StartDate, &r.EndDate, &r.Days, &r.Reason, &r.Status,
		&r.ReviewerID, &r.ReviewNote, &r.CreatedAt, &r.DecidedAt,
		&r.ReturnFlow, &r.KonfirmasiKaryawan, &r.KonfirmasiAtasan,
		&r.ReturnReport, &r.ReturnReportedAt, &r.ReturnDate,
		&r.EmployeeConfirmedAt, &r.ManagerConfirmedAt,
	)
	return r, err
}
```

**Kriteria penerimaan:**

- Fungsi Requests() dan query terkait dapat membaca seluruh kolom baru tanpa error pemindaian database NULL maupun type mismatch.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:43-51` (baseline)

#### S7. Perbarui domain leave_request untuk alur kembali kerja dan validasi keputusan atasan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 98%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S1, S2, S3, S4, S5, S6

Tambahkan konstanta RoleHRD ('hrd'), StatusAwaitingReturn ('AWAITING_RETURN'), StatusCompleted ('COMPLETED'), TraceReturnReport ('LV-036'), TraceReturnWork ('LV-037'), TraceConfirmEmployee ('LV-038'), TraceConfirmManager ('LV-039'), ReturnFlowParallel ('PARALLEL'), dan ReturnFlowInclusive ('INCLUSIVE'). Tambahkan field pada struct LeaveRequest (ReturnFlow, KonfirmasiKaryawan, KonfirmasiAtasan, ReturnReport, ReturnReportedAt, ReturnDate, EmployeeConfirmedAt, ManagerConfirmedAt). Perbarui fungsi Decide untuk menerima parameter konfirmasi (konfirmasiKaryawan, konfirmasiAtasan bool). Jika disetujui (DecisionApprove), periksa durasi cuti: jika Days > 5, atur ReturnFlow = ReturnFlowParallel dan Status = StatusAwaitingReturn; jika Days <= 5, validasi bahwa minimal salah satu dari konfirmasiKaryawan atau konfirmasiAtasan bernilai true (kembalikan ErrChoiceRequired jika keduanya false), set ReturnFlow = ReturnFlowInclusive, simpan flag konfirmasi, dan set Status = StatusAwaitingReturn. Tambahkan juga metode validasi domain SubmitReturnReport (panjang laporan 1-500 karakter, hanya pemilik cuti, status StatusAwaitingReturn, hanya boleh dikirim mulai hari setelah EndDate), RecordReturnWork (hanya role HRD, status StatusAwaitingReturn, tanggal masuk tidak kosong), ConfirmReturnEmployee (hanya pemilik cuti, status StatusAwaitingReturn, flag KonfirmasiKaryawan aktif), dan ConfirmReturnManager (hanya manager dan bukan pemohon, status StatusAwaitingReturn, flag KonfirmasiAtasan aktif).

**Alasan:** Sesuai keputusan BPMN untuk gateway 'Lebih dari 5 hari?' (GW-LV-KEMBALI) dan gateway konfirmasi kepulangan (GW-LV-KONFIRMASI-SPLIT) serta penambahan aktivitas LV-036 s/d LV-039 dan role HRD.

```go
const (
	RoleHRD Role = "hrd"
	StatusAwaitingReturn Status = "AWAITING_RETURN"
	StatusCompleted      Status = "COMPLETED"
	TraceReturnReport    = "LV-036"
	TraceReturnWork      = "LV-037"
	TraceConfirmEmployee = "LV-038"
	TraceConfirmManager  = "LV-039"
)

var (
	ErrChoiceRequired = errors.New("at least one confirmation required")
	ErrReportTooEarly = errors.New("report can only be submitted after leave end date")
	ErrReportTooLong  = errors.New("report must be at most 500 characters")
)

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, kKaryawan, kAtasan bool, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == reviewer.ID { return LeaveRequest{}, ErrSelfReview }
	if req.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	next := req
	switch decision {
	case DecisionApprove:
		next.Status = StatusAwaitingReturn
		if req.Days > 5 {
			next.ReturnFlow = "PARALLEL"
		} else {
			if !kKaryawan && !kAtasan { return LeaveRequest{}, ErrChoiceRequired }
			next.ReturnFlow = "INCLUSIVE"
			next.KonfirmasiKaryawan = kKaryawan
			next.KonfirmasiAtasan = kAtasan
		}
	case DecisionReject:
		if strings.TrimSpace(note) == "" { return LeaveRequest{}, ErrNoteRequired }
		next.Status = StatusRejected
	default: return LeaveRequest{}, ErrUnknownDecision
	}
	decided := now
	next.ReviewerID = reviewer.ID
	next.ReviewNote = strings.TrimSpace(note)
	next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- Fungsi Decide untuk cuti > 5 hari menetapkan return_flow 'PARALLEL' dan status 'AWAITING_RETURN'
- Fungsi Decide untuk cuti <= 5 hari menetapkan return_flow 'INCLUSIVE' jika konfirmasiKaryawan atau konfirmasiAtasan true, atau mengembalikan ErrChoiceRequired jika keduanya false
- Role HRD dan konstanta trace LV-036 sampai LV-039 terdefinisi

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S8. Perbarui interface Store dan implementasikan use case method alur kembali kerja pada application.Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 96%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S1, S2, S3, S4, S5, S6

Perbarui interface Store pada application.Service dengan method baru: SaveReturnReport(ctx context.Context, id, actorID, report string, reportedAt time.Time, trace string) error, RecordReturnWork(ctx context.Context, id, actorID string, returnDate time.Time, trace string) error, ConfirmEmployeeReturn(ctx context.Context, id, actorID string, confirmedAt time.Time, trace string) error, dan ConfirmManagerReturn(ctx context.Context, id, actorID string, confirmedAt time.Time, trace string) error. Perbarui method Review untuk menerima parameter konfirmasi kKaryawan dan kAtasan. Tambahkan method-method use case pada Service: SubmitReturnReport (LV-036), RecordReturnWork (LV-037), ConfirmEmployeeReturn (LV-038), dan ConfirmReturnManager (LV-039) yang mengambil aktor dan data request, melakukan validasi guard domain, dan memanggil fungsi Store yang bersangkutan.

**Alasan:** Menjembatani domain logic alur kembali kerja (paralel dan inklusif) dengan adapter penyimpanan PostgreSQL serta memvalidasi izin aktor dan tanggal pengajuan.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string, kKaryawan, kAtasan bool) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	decided, err := domain.Decide(req, reviewer, decision, note, kKaryawan, kAtasan, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil { return domain.LeaveRequest{}, err }
	return decided, nil
}

func (s Service) SubmitReturnReport(ctx context.Context, actorID, reqID, report string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return err }
	if req.EmployeeID != actor.ID { return domain.ErrForbidden }
	if req.Status != domain.StatusAwaitingReturn { return domain.ErrNotPending }
	if s.Now().Before(req.EndDate.AddDate(0, 0, 1)) { return domain.ErrReportTooEarly }
	report = strings.TrimSpace(report)
	if report == "" || len([]rune(report)) > 500 { return domain.ErrReportTooLong }
	return s.Store.SaveReturnReport(ctx, reqID, actor.ID, report, s.Now(), domain.TraceReturnReport)
}
```

**Kriteria penerimaan:**

- Store interface memuat keempat method kembali kerja
- Review menerima parameter kKaryawan dan kAtasan dan meneruskannya ke domain.Decide
- SubmitReturnReport menolak pengiriman jika aktor bukan pemohon atau dikirim sebelum hari setelah EndDate
- RecordReturnWork menolak eksekusi jika aktor bukan role HRD

**Bukti:**

- `backend/internal/leave/application/service.go:44-53` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S9. Daftarkan route HTTP dan implementasikan HTTP handler alur kembali bekerja

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 97%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S7, S8

Perbarui Register() untuk mendaftarkan rute baru: POST /api/v1/leave-requests/{id}/return-report, POST /api/v1/leave-requests/{id}/return-work, POST /api/v1/leave-requests/{id}/confirm-return, dan POST /api/v1/leave-requests/{id}/confirm-manager. Perbarui approve() dan review() agar menerima payload JSON berisi KonfirmasiKaryawan dan KonfirmasiAtasan. Tambahkan handler submitReturnReport, recordReturnWork, confirmEmployeeReturn, dan confirmReturnManager dengan validasi input, pemanggilan use case service terkait, dan mapping error domain baru ke HTTP status yang sesuai (400 untuk ErrChoiceRequired, ErrReportTooEarly, ErrReportTooLong; 403 untuk ErrForbidden; 409 untuk ErrConflict dan ErrNotPending). Perbarui list() agar bila aktor memiliki peran HRD, request list dikembalikan lengkap seperti role manager.

**Alasan:** Menyediakan endpoint RESTful bagi antarmuka pengguna untuk melakukan aksi pengesahan cuti dan penyelesaian alur kepulangan kerja.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-report", h.submitReturnReport) // LV-036
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/return-work", h.recordReturnWork)       // LV-037
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-return", h.confirmEmployeeReturn) // LV-038
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-manager", h.confirmReturnManager) // LV-039
}

type approveInput struct {
	KonfirmasiKaryawan bool `json:"konfirmasiKaryawan"`
	KonfirmasiAtasan   bool `json:"konfirmasiAtasan"`
}

func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	var in approveInput
	_ = decode(w, r, &in)
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), domain.DecisionApprove, "", in.KonfirmasiKaryawan, in.KonfirmasiAtasan)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/approve menerima flag konfirmasi kepulangan
- Endpoint POST untuk LV-036, LV-037, LV-038, dan LV-039 terdaftar dan merespon 200 OK saat berhasil
- Error domain dimetakan ke HTTP status code yang sesuai pada helper fail()

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S10. Perbarui tipe data dan fungsi client API frontend untuk alur kembali bekerja dan role HRD

**MODIFY** `frontend/lib/api.ts` · `api` · disimpulkan · 98%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S7, S8

Perbarui type Role untuk mencakup 'hrd'. Perbarui tipe LeaveRequest dengan properti alur kepulangan (returnFlow, konfirmasiKaryawan, konfirmasiAtasan, returnReport, returnReportedAt, returnDate, employeeConfirmedAt, managerConfirmedAt). Perbarui approveLeaveRequest untuk menerima opsi konfirmasi (options?: { konfirmasiKaryawan?: boolean; konfirmasiAtasan?: boolean }). Tambahkan fungsi-fungsi pemanggilan API: submitReturnReport(actorId: string, id: string, report: string), recordReturnWork(actorId: string, id: string, returnDate: string), confirmEmployeeReturn(actorId: string, id: string), dan confirmManagerAttendance(actorId: string, id: string).

**Alasan:** Menyesuaikan interface API frontend dengan endpoint backend baru sesuai spesifikasi kontrak alur kepulangan dan penambahan role HRD.

```ts
export type Role = 'employee' | 'manager' | 'hrd';

export interface ApproveLeaveOptions {
  konfirmasiKaryawan?: boolean;
  konfirmasiAtasan?: boolean;
}

export function approveLeaveRequest(actorId: string, id: string, options?: ApproveLeaveOptions): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: 'POST',
    body: JSON.stringify(options ?? {}),
  });
}

export function submitReturnReport(actorId: string, id: string, report: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/return-report`, actorId, { method: 'POST', body: JSON.stringify({ report }) });
}

export function recordReturnWork(actorId: string, id: string, returnDate: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/return-work`, actorId, { method: 'POST', body: JSON.stringify({ returnDate }) });
}

export function confirmEmployeeReturn(actorId: string, id: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/confirm-return`, actorId, { method: 'POST', body: '{}' });
}

export function confirmManagerAttendance(actorId: string, id: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/confirm-manager`, actorId, { method: 'POST', body: '{}' });
}
```

**Kriteria penerimaan:**

- Tipe Role mencakup 'hrd'
- approveLeaveRequest mendukung passing options konfirmasi
- Fungsi submitReturnReport, recordReturnWork, confirmEmployeeReturn, dan confirmManagerAttendance tersedia dan mengeksekusi path HTTP yang tepat

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S11. Tambahkan opsi konfirmasi pada persetujuan cuti <= 5 hari dan daftar konfirmasi kehadiran karyawan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 98%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S9, S10

Ubah komponen ReviewItem di dalam LeaveReviewPanel agar saat request memiliki durasi <= 5 hari dan atasan memilih persetujuan, muncul kontrol checkbox untuk konfirmasi_karyawan dan konfirmasi_atasan. Jika kedua checkbox kosong saat persetujuan cuti <= 5 hari, tampilkan pesan kesalahan validasi sebelum API dipanggil. Saat disetujui, teruskan opsi tersebut ke approveLeaveRequest. Selain itu, perbarui LeaveReviewPanel untuk menampilkan bagian tugas konfirmasi kehadiran karyawan bagi atasan (status AWAITING_RETURN, alur INCLUSIVE, konfirmasiAtasan bernilai true, dan managerConfirmedAt bernilai null) lengkap dengan tombol aksi yang memanggil confirmManagerAttendance.

**Alasan:** Sesuai aturan gateway GW-LV-KONFIRMASI-SPLIT (C3, C4) dan user task 'Konfirmasi kehadiran karyawan' (C8, LV-039), atasan harus memilih pihak pengonfirmasi (minimal 1) untuk cuti <= 5 hari dan melakukan konfirmasi kehadiran karyawan yang ditugaskan kepadanya.

```tsx
// In ReviewItem:
const [kKaryawan, setKKaryawan] = useState(false);
const [kAtasan, setKAtasan] = useState(false);

async function decide(decision: 'approve' | 'reject') {
  if (decision === 'approve' && request.days <= 5 && !kKaryawan && !kAtasan) {
    setError('Pilih minimal satu pihak untuk mengonfirmasi kepulangan.');
    return;
  }
  setBusy(true);
  try {
    const decided = decision === 'approve'
      ? await approveLeaveRequest(actorId, request.id, { konfirmasiKaryawan: kKaryawan, konfirmasiAtasan: kAtasan })
      : await rejectLeaveRequest(actorId, request.id, note);
    onDecided(decided);
  } catch (e: any) { setError(e.message); } finally { setBusy(false); }
}

// In LeaveReviewPanel sub-list:
const needConfirm = requests.filter(r => r.status === 'AWAITING_RETURN' && r.konfirmasiAtasan && !r.managerConfirmedAt);
// Render daftar konfirmasi dan tombol confirmManagerAttendance(actorId, r.id)
```

**Kriteria penerimaan:**

- Form persetujuan cuti berdurasi <= 5 hari menampilkan checkbox konfirmasi karyawan dan konfirmasi atasan.
- Submit persetujuan cuti <= 5 hari tanpa memilih salah satu checkbox ditolak dengan pesan kesalahan.
- Daftar permintaan cuti yang menunggu konfirmasi kehadiran oleh atasan menampilkan tombol konfirmasi yang berhasil memicu confirmManagerAttendance.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)

#### S12. Integrasikan peran HRD, navigasi lane, pelaporan kembali kerja, dan indikator progres cabang ke LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 98%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S9, S10

Perbarui komponen utama LeaveWorkspace untuk mengidentifikasi peran HRD (actor?.role === 'hrd'). Jika peran HRD aktif, tampilkan LeaveReturnPanel dan sembunyikan formulir pengajuan cuti karyawan. Untuk karyawan, tampilkan EmployeeReturnPanel serta formulir LeaveReturnReportForm pada cuti berdurasi > 5 hari yang menunggu laporan (returnFlow 'PARALLEL' dan returnReport masih null). Tampilkan indikator status progres percabangan pada kartu pengajuan cuti yang sedang dalam tahap kepulangan.

**Alasan:** Menghubungkan seluruh komponen antarmuka yang baru dibuat dengan navigasi berbasis peran (C9), penyajian form serahkan laporan kembali kerja (C5), pencatatan kehadiran kembali HRD (C6), konfirmasi kembali bekerja karyawan (C7), serta menampilkan kejelasan progres cabang AND-OR yang sedang berjalan atau sudah selesai (C4).

```tsx
// In LeaveWorkspace:
const isManager = actor?.role === "manager";
const isHRD = actor?.role === "hrd";
const isEmployee = actor?.role === "employee";
const myReportNeeded = requests.find(r => r.employeeId === actorId && r.status === 'AWAITING_RETURN' && r.returnFlow === 'PARALLEL' && !r.returnReport);

return (
  <main className="leave-page">
    {/* ... header ... */}
    <div className="leave-grid">
      <div>
        {isEmployee && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
        {isEmployee && myReportNeeded && (
          <div className="leave-card">
            <h3>Laporan Kembali Kerja</h3>
            <LeaveReturnReportForm actorId={actorId} request={myReportNeeded} onSubmitted={reload} />
          </div>
        )}
        {isEmployee && <EmployeeReturnPanel actorId={actorId} requests={requests} onConfirmed={reload} />}
        {isHRD && <LeaveReturnPanel actorId={actorId} requests={requests} onRecorded={reload} />}
      </div>
      <div>
        {isManager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
        <LeaveList title="Permintaan cuti" requests={requests} showEmployee={isManager || isHRD} />
      </div>
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Pengguna dengan peran HRD melihat LeaveReturnPanel dan tidak melihat LeaveRequestForm.
- Karyawan yang memiliki cuti > 5 hari berstatus AWAITING_RETURN melihat LeaveReturnReportForm hingga laporan tersimpan.
- Karyawan melihat EmployeeReturnPanel jika ada cuti yang memerlukan konfirmasi karyawan.
- Tabel cuti menampilkan kolom Karyawan untuk aktor manager dan HRD.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S13. Perbarui pemetaan label status cuti untuk status alur kepulangan

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S9, S10

Tambahkan label teks Bahasa Indonesia untuk nilai status baru yang diperkenalkan oleh alur kepulangan: 'AWAITING_RETURN' ('Menunggu Kepulangan') dan 'COMPLETED' ('Selesai'). Pastikan kamus STATUS_LABEL mencakup kedua status ini sehingga tabel dan badge UI merendernya dengan tepat.

**Alasan:** Diperlukan oleh checklist ui.status_label pada aktivitas LV-036, LV-037, LV-038, dan LV-039 agar status alur kembali kerja dan status akhir pengajuan ditampilkan dengan jelas kepada pengguna di tabel dan komponen UI.

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  AWAITING_RETURN: "Menunggu Kepulangan",
  COMPLETED: "Selesai",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_RETURN'] menghasilkan teks 'Menunggu Kepulangan'.
- STATUS_LABEL['COMPLETED'] menghasilkan teks 'Selesai'.
- Tabel daftar permintaan cuti menampilkan label status baru tanpa galat tipe TypeScript.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S14. Buat komponen form laporan kembali kerja karyawan

**CREATE** `frontend/features/leave/leave-return-report-form.tsx` · `LeaveReturnReportForm` · disimpulkan · 98%

Bergantung pada: S9, S10

Buat komponen LeaveReturnReportForm yang memfasilitasi karyawan dalam mengirimkan ringkasan laporan kembali kerja. Lakukan validasi tanggal di antarmuka pengguna: laporan hanya dapat dikirim mulai hari setelah tanggal selesai cuti (H+1 dari endDate). Terapkan batas teks maksimal 500 karakter dengan penghitung karakter, dan panggil API submitReturnReport ketika formulir disubmit.

**Alasan:** Sesuai spesifikasi task LV-036 ('Serahkan laporan kembali kerja'), karyawan harus mengisi ringkasan maksimal 500 karakter dan pengiriman hanya dapat dilakukan mulai hari setelah tanggal selesai cuti.

```tsx
import { useState, FormEvent } from "react";
import { submitReturnReport, LeaveRequest } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  onSubmitted: () => void;
}

export function LeaveReturnReportForm({ actorId, request, onSubmitted }: Props) {
  const [report, setReport] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const canSubmit = new Date() >= new Date(new Date(request.endDate).getTime() + 86400000);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!canSubmit) { setError("Laporan baru bisa dikirim mulai hari setelah tanggal selesai cuti."); return; }
    if (!report.trim() || report.length > 500) { setError("Ringkasan wajib diisi maksimal 500 karakter."); return; }
    setSubmitting(true);
    try {
      await submitReturnReport(actorId, request.id, report.trim());
      onSubmitted();
    } catch (err: any) { setError(err.message); } finally { setSubmitting(false); }
  }

  return (
    <form onSubmit={handleSubmit} className="leave-return-report">
      <label>Ringkasan Laporan Kembali Kerja
        <textarea rows={3} maxLength={500} value={report} onChange={(e) => setReport(e.target.value)} required />
      </label>
      <p className="leave-char-count">{report.length}/500</p>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={submitting || !canSubmit}>Kirim Laporan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir mencegah pengiriman dan menampilkan pesan peringatan jika tanggal saat ini belum melewati hari setelah cuti berakhir.
- Input teks membatasi isian maksimal 500 karakter dan menampilkan indikator sisa/jumlah karakter.
- Pemanggilan fungsi API submitReturnReport berhasil dipicu dengan parameter id cuti dan ringkasan teks.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Buat komponen antarmuka pencatatan kehadiran kembali untuk HRD

**CREATE** `frontend/features/leave/leave-return-panel.tsx` · `LeaveReturnPanel` · disimpulkan · 98%

Bergantung pada: S9, S10

Buat komponen LeaveReturnPanel khusus peran HRD. Tampilkan daftar cuti berstatus 'AWAITING_RETURN' dengan returnFlow 'PARALLEL' yang belum memiliki returnDate. Sediakan input pemilih tanggal masuk kembali dan tombol aksi untuk menyimpan pencatatan dengan memanggil API recordReturnWork.

**Alasan:** Sesuai spesifikasi task LV-037 ('Catat kehadiran kembali') pada lane HRD, pengguna HRD harus memiliki panel tersendiri untuk melihat cuti yang menunggu pencatatan kepulangan dan menginput tanggal masuk kembali karyawan.

```tsx
import { useState } from "react";
import { LeaveRequest, recordReturnWork } from "@/lib/api";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onRecorded: () => void;
}

export function LeaveReturnPanel({ actorId, requests, onRecorded }: Props) {
  const pending = requests.filter(r => r.status === "AWAITING_RETURN" && r.returnFlow === "PARALLEL" && !r.returnDate);
  const [dates, setDates] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);

  async function handleRecord(id: string) {
    const d = dates[id];
    if (!d) return;
    setBusy(id);
    try {
      await recordReturnWork(actorId, id, d);
      onRecorded();
    } catch (e: any) { alert(e.message || "Gagal mencatat kehadiran kembali."); } finally { setBusy(null); }
  }

  return (
    <section className="leave-card leave-hrd-panel">
      <h2>Pencatatan Kehadiran Kembali (HRD)</h2>
      {pending.length === 0 ? <p className="leave-muted">Tidak ada kehadiran yang perlu dicatat.</p> : (
        <ul className="leave-review">
          {pending.map(r => (
            <li key={r.id} className="leave-review__item">
              <p><strong>{r.employeeName}</strong> ({r.days} hari)</p>
              <input type="date" value={dates[r.id] || ""} onChange={e => setDates({...dates, [r.id]: e.target.value})} required />
              <button type="button" onClick={() => handleRecord(r.id)} disabled={busy === r.id}>Catat Kehadiran</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Hanya menampilkan pengajuan cuti yang berstatus AWAITING_RETURN, beralur PARALLEL, dan returnDate masih kosong.
- Input tanggal menerima tanggal kembali dan tombol 'Catat Kehadiran' memanggil API recordReturnWork.
- Callback onRecorded dipanggil setelah pencatatan kehadiran berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S16. Buat komponen panel konfirmasi kembali bekerja untuk karyawan

**CREATE** `frontend/features/leave/employee-return-panel.tsx` · `EmployeeReturnPanel` · disimpulkan · 98%

Bergantung pada: S9, S10

Buat komponen EmployeeReturnPanel yang menampilkan daftar cuti milik karyawan saat ini yang memerlukan konfirmasi kembali bekerja (status 'AWAITING_RETURN', returnFlow 'INCLUSIVE', konfirmasiKaryawan bernilai true, dan employeeConfirmedAt bernilai null). Sediakan tombol aksi untuk mengonfirmasi bahwa karyawan telah kembali bekerja dengan memanggil API confirmEmployeeReturn.

**Alasan:** Sesuai spesifikasi task LV-038 ('Konfirmasi kembali bekerja') pada alur percabangan inklusif, karyawan harus dapat mengonfirmasi kepulangan mereka.

```tsx
import { useState } from "react";
import { LeaveRequest, confirmEmployeeReturn } from "@/lib/api";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onConfirmed: () => void;
}

export function EmployeeReturnPanel({ actorId, requests, onConfirmed }: Props) {
  const pending = requests.filter(r => r.employeeId === actorId && r.status === "AWAITING_RETURN" && r.konfirmasiKaryawan && !r.employeeConfirmedAt);
  const [busy, setBusy] = useState<string | null>(null);

  if (pending.length === 0) return null;

  async function handleConfirm(id: string) {
    setBusy(id);
    try {
      await confirmEmployeeReturn(actorId, id);
      onConfirmed();
    } catch (e: any) { alert(e.message || "Gagal mengonfirmasi kepulangan."); } finally { setBusy(null); }
  }

  return (
    <section className="leave-card leave-employee-return">
      <h2>Konfirmasi Kembali Bekerja</h2>
      <ul className="leave-review">
        {pending.map(r => (
          <li key={r.id} className="leave-review__item">
            <p>Masa cuti Anda ({r.days} hari) telah usai.</p>
            <button type="button" onClick={() => handleConfirm(r.id)} disabled={busy === r.id}>Konfirmasi Sudah Masuk Kerja</button>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender pengajuan milik karyawan aktif yang memiliki flag konfirmasiKaryawan true dan belum dikonfirmasi.
- Komponen tidak tampil (return null) jika tidak ada cuti yang menunggu konfirmasi karyawan.
- Mengklik tombol 'Konfirmasi Sudah Masuk Kerja' memanggil confirmEmployeeReturn(actorId, id).

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S17. Tambahkan gaya CSS untuk form laporan, panel aksi kepulangan HRD, dan atasan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 98%

Bergantung pada: S11, S12, S13, S14, S15, S16

Perbarui stylesheet leave.css untuk menambahkan aturan visual bagi komponen alur kepulangan: styling form laporan kembali kerja (.leave-return-report, .leave-char-count), badge status baru (.leave-status--awaiting_return dan .leave-status--completed) menggunakan token warna penantian dan persetujuan yang ada, serta penataan tata letak pada panel HRD (.leave-hrd-panel), panel konfirmasi karyawan (.leave-employee-return), dan grup opsi konfirmasi atasan (.leave-review__confirm-options).

**Alasan:** Memenuhi checklist style.screen untuk aktivitas C5 (LV-036), C6 (LV-037), C7 (LV-038), dan C8 (LV-039) dengan memanfaatkan token warna dan radius dari globals.css.

```css
.leave-status--awaiting_return {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}
.leave-status--completed {
  color: var(--color-approved);
  background: var(--color-approved-bg);
}
.leave-return-report {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 8px;
}
.leave-char-count {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
  margin: -4px 0 0;
}
.leave-review__confirm-options {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 8px 0;
  padding: 8px;
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
}
```

**Kriteria penerimaan:**

- Badge status untuk 'awaiting_return' dan 'completed' terformat dengan palet warna token CSS yang sesuai.
- Form laporan kembali kerja memiliki tata letak vertikal yang rapi beserta indikator jumlah karakter di kanan bawah.
- Panel pencatatan kehadiran HRD dan konfirmasi kepulangan terintegrasi secara proporsional di dalam grid halaman cuti.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S18. Perbarui unit test domain untuk keputusan persetujuan dan percabangan alur kepulangan

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S11, S12

Perbarui TestApproveRecordsTheDecision dan tambahkan skenario pengujian unit domain untuk keputusan persetujuan: 1) Jika cuti > 5 hari, verifikasi hasil status adalah StatusAwaitingReturn dengan ReturnFlow 'PARALLEL' tanpa memerlukan checkbox; 2) Jika cuti <= 5 hari, verifikasi ReturnFlow adalah 'INCLUSIVE', dan minimal satu konfirmasi (karyawan atau atasan) bernilai true; 3) Jika cuti <= 5 hari dan kedua konfirmasi false, verifikasi menghasilkan ErrChoiceRequired.

**Alasan:** Sesuai keputusan arsitektur C1, C2, C3, dan C4, logika persetujuan cuti kini terbagi ke blok paralel (jika > 5 hari) atau blok inklusif (<= 5 hari dengan validasi minimal 1 konfirmasi terpilih).

```go
func TestApproveRecordsTheDecision(t *testing.T) {
	// Cuti <= 5 hari tanpa opsi konfirmasi harus gagal
	_, err := Decide(pending, budi, DecisionApprove, "", false, false, now)
	if !errors.Is(err, ErrChoiceRequired) {
		t.Fatalf("want ErrChoiceRequired, got %v", err)
	}

	// Cuti <= 5 hari dengan salah satu konfirmasi (INCLUSIVE)
	gotShort, err := Decide(pending, budi, DecisionApprove, "", true, false, now)
	if err != nil || gotShort.Status != StatusAwaitingReturn || gotShort.ReturnFlow != "INCLUSIVE" || !gotShort.KonfirmasiKaryawan {
		t.Fatalf("unexpected short leave decision: %+v, %v", gotShort, err)
	}

	// Cuti > 5 hari (PARALLEL)
	longPending, _ := NewRequest(rina, day(1), day(7), "Liburan panjang", now)
	gotLong, err := Decide(longPending, budi, DecisionApprove, "", false, false, now)
	if err != nil || gotLong.Status != StatusAwaitingReturn || gotLong.ReturnFlow != "PARALLEL" {
		t.Fatalf("unexpected long leave decision: %+v, %v", gotLong, err)
	}
}
```

**Kriteria penerimaan:**

- TestApproveRecordsTheDecision memvalidasi error ErrChoiceRequired saat durasi <= 5 hari tanpa opsi terpilih
- TestApproveRecordsTheDecision memastikan status StatusAwaitingReturn dan ReturnFlow INCLUSIVE untuk cuti pendek
- TestApproveRecordsTheDecision memastikan status StatusAwaitingReturn dan ReturnFlow PARALLEL untuk cuti > 5 hari

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S19. Perbarui dan tambahkan pengujian service application untuk alur persetujuan dan aktivitas kepulangan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S17

Perbarui pemanggilan Service.Review pada TestReviewRecordsTheBranchTask untuk menyertakan opsi konfirmasi. Tambahkan metode pengujian unit usecase baru: TestSubmitReturnReport (LV-036) untuk validasi batas 500 karakter dan larangan submit sebelum H+1; TestRecordReturnWork (LV-037) untuk memastikan hanya aktor HRD yang dapat mencatat tanggal kembali; TestConfirmEmployeeReturn (LV-038) untuk memvalidasi kepemilikan dan konfirmasi karyawan; serta TestConfirmReturnManager (LV-039) untuk konfirmasi kehadiran oleh atasan, sekaligus memastikan status berpindah ke COMPLETED saat seluruh cabang selesai.

**Alasan:** Setiap use case baru di application.Service yang menangani tugas kepulangan (LV-036, LV-037, LV-038, LV-039) memerlukan pengujian alur bisnis, izin aktor, dan validasi transisi status.

```go
func TestSubmitReturnReport(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-01", EndDate: "2026-11-10", Reason: "Cuti panjang"})
	_, _ = svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "", false, false)

	svc.Now = func() time.Time { return time.Date(2026, 11, 10, 10, 0, 0, 0, time.UTC) }
	err := svc.SubmitReturnReport(context.Background(), "e-rina", req.ID, "Laporan selesai")
	if !errors.Is(err, domain.ErrReportTooEarly) {
		t.Fatalf("want ErrReportTooEarly, got %v", err)
	}

	svc.Now = func() time.Time { return time.Date(2026, 11, 11, 8, 0, 0, 0, time.UTC) }
	err = svc.SubmitReturnReport(context.Background(), "e-rina", req.ID, "Laporan selesai")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask berhasil menjalankan Review dengan argumen opsi konfirmasi baru
- TestSubmitReturnReport memverifikasi penolakan jika dikirim sebelum H+1 dan menerima jika pada/setelah H+1
- TestRecordReturnWork memastikan penolakan jika aktor bukan HRD
- TestConfirmEmployeeReturn dan TestConfirmReturnManager memastikan status menjadi COMPLETED saat cabang terakhir selesai

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:84-95` (baseline)

#### S20. Perbarui HTTP handler tests untuk alur persetujuan baru dan endpoint tugas kepulangan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S17

Perbarui TestSubmitThenApprove agar mengirimkan payload { konfirmasiKaryawan: true } saat melakukan POST ke /approve dan memverifikasi status 'AWAITING_RETURN'. Tambahkan pengujian handler untuk POST /return-report (LV-036), POST /return-work (LV-037), POST /confirm-return (LV-038), dan POST /confirm-manager (LV-039) dengan memverifikasi kode status HTTP dan format trace.

**Alasan:** Handler endpoint HTTP untuk persetujuan mengalami perubahan kontrak payload dan status, serta terdapat rute API baru untuk setiap tugas kepulangan.

```go
func TestReturnEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{"konfirmasiKaryawan":true}`)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/confirm-return", "e-rina", `{}`)
	if code != http.StatusOK {
		t.Fatalf("confirm-return: want 200, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove berhasil dengan payload konfirmasi dan menerima respons status AWAITING_RETURN
- Endpoint POST /api/v1/leave-requests/{id}/confirm-return mengembalikan status 200 OK untuk karyawan bersangkutan
- Endpoint POST /api/v1/leave-requests/{id}/return-work mengembalikan 403 Forbidden bila dipanggil non-HRD

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S21. Sesuaikan store_test dengan parameter persetujuan baru dan kolom alur kepulangan

**MODIFY** `backend/internal/leave/adapter/postgres/store_test.go` · `TestCreateDecideAndTrace` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S11, S12

Perbarui TestCreateDecideAndTrace agar pemanggilan domain.Decide menyertakan argumen konfirmasi (misalnya konfirmasiKaryawan = true, konfirmasiAtasan = false) dan memastikan persistensi kolom return_flow ('INCLUSIVE') serta status 'AWAITING_RETURN' di database PostgreSQL.

**Alasan:** Fungsi domain.Decide dan store.SaveDecision telah diperbarui dengan kolom dan parameter baru sehingga tes integrasi store lama perlu disesuaikan.

```go
	approved, _ := domain.Decide(loaded, budi, domain.DecisionApprove, "", true, false, now.Add(time.Hour))
	if err := store.SaveDecision(ctx, approved, domain.TraceApprove); err != nil {
		t.Fatalf("approve: %v", err)
	}
	reloaded, err := store.Request(ctx, created.ID)
	if err != nil || reloaded.ReturnFlow != "INCLUSIVE" || !reloaded.KonfirmasiKaryawan {
		t.Fatalf("unexpected return flow data: %+v", reloaded)
	}
```

**Kriteria penerimaan:**

- TestCreateDecideAndTrace lolos kompilasi dan eksekusi terhadap skema basis data baru
- Nilai return_flow dan konfirmasi_karyawan terverifikasi tersimpan dan terbaca kembali dari Postgres

**Bukti:**

- `backend/internal/leave/adapter/postgres/store_test.go:38-77` (baseline)

#### S22. Buat unit test komponen LeaveReturnReportForm

**CREATE** `frontend/features/leave/leave-return-report-form.test.tsx` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S17

Buat pengujian komponen menggunakan Vitest dan React Testing Library untuk LeaveReturnReportForm. Uji rendering elemen input form, validasi tanggal (tidak bisa kirim sebelum H+1 dari tanggal selesai cuti), validasi karakter maksimal 500, dan pemanggilan submitReturnReport saat tombol kirim diklik.

**Alasan:** Memenuhi checklist pengujian antarmuka pengguna (test.ui) untuk tugas LV-036 'Serahkan laporan kembali kerja' dalam blok paralel AND-OR stack.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi, afterEach } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnReportForm } from "./leave-return-report-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnReportForm", () => {
  const req: api.LeaveRequest = {
    id: "r1", employeeId: "e-rina", employeeName: "Rina",
    startDate: "2026-11-01T00:00:00Z", endDate: "2026-11-08T00:00:00Z",
    days: 8, reason: "Cuti", status: "AWAITING_RETURN", createdAt: "2026-10-30T00:00:00Z",
  };

  it("submits return report when valid", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-10T09:00:00Z"));
    const spy = vi.spyOn(api, "submitReturnReport").mockResolvedValue();
    const onSubmitted = vi.fn();
    render(<LeaveReturnReportForm actorId="e-rina" request={req} onSubmitted={onSubmitted} />);

    const user = userEvent.setup({ delay: null });
    await user.type(screen.getByRole("textbox"), "Laporan ringkas kembali bekerja.");
    await user.click(screen.getByRole("button", { name: "Kirim Laporan" }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "Laporan ringkas kembali bekerja.");
    expect(onSubmitted).toHaveBeenCalled();
    vi.useRealTimers();
  });
});
```

**Kriteria penerimaan:**

- LeaveReturnReportForm merender textarea dengan batas karakter 500
- Form menolak submit jika tanggal sistem belum mencapai H+1 dari tanggal cuti berakhir
- submitReturnReport dipanggil dengan actorId, id cuti, dan teks laporan saat valid

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S23. Buat unit test komponen LeaveReturnPanel untuk HRD

**CREATE** `frontend/features/leave/leave-return-panel.test.tsx` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S17

Buat tes komponen LeaveReturnPanel untuk memverifikasi tampilan daftar cuti berstatus AWAITING_RETURN dengan alur PARALLEL, input tanggal masuk kembali oleh HRD, dan pemanggilan API recordReturnWork saat tombol aksi ditekan.

**Alasan:** Memenuhi checklist test.ui dan test.flow untuk task 'Catat kehadiran kembali' (LV-037) yang dilakukan oleh HRD.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi, afterEach } from "vitest";
import * as api from "@/lib/api";
import { LeaveReturnPanel } from "./leave-return-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveReturnPanel", () => {
  const req: api.LeaveRequest = {
    id: "r1", employeeId: "e-rina", employeeName: "Rina",
    startDate: "2026-11-01", endDate: "2026-11-08", days: 8,
    reason: "Cuti", status: "AWAITING_RETURN", returnFlow: "PARALLEL",
    createdAt: "2026-10-30",
  };

  it("records return date when HRD inputs date", async () => {
    const spy = vi.spyOn(api, "recordReturnWork").mockResolvedValue();
    const onRecorded = vi.fn();
    render(<LeaveReturnPanel actorId="e-siti" requests={[req]} onRecorded={onRecorded} />);

    expect(screen.getByText(/Rina/)).toBeInTheDocument();
    const input = screen.getByRole("textbox", { hidden: true }) || document.querySelector('input[type="date"]');
    await userEvent.type(input!, "2026-11-09");
    await userEvent.click(screen.getByRole("button", { name: "Catat Kehadiran" }));

    expect(spy).toHaveBeenCalledWith("e-siti", "r1", "2026-11-09");
    expect(onRecorded).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveReturnPanel menampilkan daftar pengajuan cuti yang memerlukan pencatatan tanggal kembali
- recordReturnWork terpanggil dengan payload actorId, id request, dan tanggal saat HRD submit

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S24. Buat unit test komponen EmployeeReturnPanel untuk karyawan

**CREATE** `frontend/features/leave/employee-return-panel.test.tsx` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S17

Buat unit test untuk EmployeeReturnPanel guna memverifikasi bahwa panel hanya muncul bila terdapat cuti milik karyawan dengan konfirmasiKaryawan = true dan belum dikonfirmasi, serta tombol aksi memanggil API confirmEmployeeReturn.

**Alasan:** Memenuhi checklist test.ui dan test.flow untuk task LV-038 'Konfirmasi kembali bekerja' pada cabang inklusif.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi, afterEach } from "vitest";
import * as api from "@/lib/api";
import { EmployeeReturnPanel } from "./employee-return-panel";

afterEach(() => vi.restoreAllMocks());

describe("EmployeeReturnPanel", () => {
  const req: api.LeaveRequest = {
    id: "r1", employeeId: "e-rina", employeeName: "Rina",
    startDate: "2026-11-17", endDate: "2026-11-19", days: 3,
    reason: "Cuti", status: "AWAITING_RETURN", konfirmasiKaryawan: true,
    createdAt: "2026-11-10",
  };

  it("calls confirmEmployeeReturn when clicked", async () => {
    const spy = vi.spyOn(api, "confirmEmployeeReturn").mockResolvedValue();
    const onConfirmed = vi.fn();
    render(<EmployeeReturnPanel actorId="e-rina" requests={[req]} onConfirmed={onConfirmed} />);

    await userEvent.click(screen.getByRole("button", { name: "Konfirmasi Sudah Masuk Kerja" }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r1");
    expect(onConfirmed).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- EmployeeReturnPanel merender kartu aksi konfirmasi bagi karyawan bersangkutan
- Tombol konfirmasi memanggil confirmEmployeeReturn dengan ID yang sesuai

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S25. Perbarui unit test LeaveReviewPanel untuk opsi konfirmasi dan aksi kehadiran atasan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-KEMBALI → GW-LV-KONFIRMASI-SPLIT, τ AND-OR GW-LV-KEMBALI → GW-LV-WAJIB-SPLIT

Bergantung pada: S17

Perbarui leave-review-panel.test.tsx untuk memverifikasi penambahan checkbox opsi konfirmasi kepulangan pada cuti <= 5 hari, validasi minimal satu opsi dipilih sebelum disetujui, dan sub-daftar konfirmasi kehadiran karyawan oleh atasan (LV-039) yang memanggil confirmManagerAttendance.

**Alasan:** Memenuhi checklist test.ui dan test.flow untuk task LV-039 serta formulir persetujuan pada gateway percabangan kepulangan.

```tsx
it("requires at least one confirmation choice for leaves <= 5 days", async () => {
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(screen.getByText("Pilih minimal satu pihak untuk mengonfirmasi kepulangan.")).toBeInTheDocument();
});

it("approves leave <= 5 days when confirmation option is selected", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "AWAITING_RETURN" });
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={vi.fn()} />);
  await userEvent.click(screen.getByLabelText(/Karyawan/i));
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("e-budi", "r1", { konfirmasiKaryawan: true, konfirmasiAtasan: false });
});
```

**Kriteria penerimaan:**

- Persetujuan cuti <= 5 hari menampilkan pesan error jika tidak ada opsi konfirmasi yang dipilih
- approveLeaveRequest dipanggil beserta parameter konfirmasi yang dicentang
- Sub-daftar konfirmasi kehadiran memanggil confirmManagerAttendance saat diklik atasan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S26. Buat unit test otorisasi tampilan LeaveWorkspace untuk role HRD

**CREATE** `frontend/features/leave/leave-workspace.test.tsx` · disimpulkan · 100%

Bergantung pada: S12

Buat file pengujian baru leave-workspace.test.tsx untuk menguji autorisasi tampilan berbasis role. Pastikan ketika pengguna aktif memiliki role 'hrd', komponen LeaveReturnPanel ditampilkan dan form pengajuan cuti karyawan tidak dirender.

**Alasan:** Memenuhi checklist test.authz untuk lane baru 'HRD' (C9) yang memastikan hanya pengguna dengan role HRD yang dapat melihat dan menjalankan tugas pencatatan kehadiran kembali.

```tsx
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi, afterEach } from "vitest";
import * as api from "@/lib/api";
import { LeaveWorkspace } from "./leave-workspace";

afterEach(() => vi.restoreAllMocks());

describe("LeaveWorkspace HRD role authorization", () => {
  it("renders LeaveReturnPanel for HRD role", async () => {
    vi.spyOn(api, "listEmployees").mockResolvedValue([
      { id: "e-siti", name: "Siti HRD", role: "hrd" },
      { id: "e-rina", name: "Rina", role: "employee" },
    ]);
    vi.spyOn(api, "listLeaveRequests").mockResolvedValue([]);

    render(<LeaveWorkspace />);
    expect(await screen.findByText(/Pencatatan Kehadiran Kembali \(HRD\)/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ajukan" })).not.toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- LeaveWorkspace merender LeaveReturnPanel saat actor berposisi role HRD
- Formulir pengajuan cuti karyawan disembunyikan saat actor berperan HRD

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S3, S7)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `ui.decision`: tidak berlaku (Keputusan percabangan 'Lebih dari 5 hari?' (Ya vs Tidak) dievaluasi otomatis oleh sistem berdasarkan data lama_cuti (<= 5 hari), sehingga tidak ada opsi manual untuk memilih cabang ini di antarmuka pengguna (pilihan konfirmasi ditangani pada tugas persetujuan atau sub-gateway terkait).)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `api.decision`: tidak berlaku (Hasil cabang 'Tidak' dari gateway 'Lebih dari 5 hari?' dihitung secara otomatis oleh sistem dari durasi pengajuan cuti yang sudah ada di database/request, bukan nilai enum keputusan yang dikirimkan oleh klien API.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S7)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S18)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `state.guard`: ditangani (S3, S7)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `ui.decision`: tidak berlaku (Pilihan cabang 'Ya' pada gateway 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem berdasarkan data pengajuan (lama_cuti > 5 hari), bukan merupakan pilihan manual yang diinput oleh atasan di UI.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `api.decision`: tidak berlaku (Keputusan di API tetap berupa persetujuan ('approve'); kondisi lebih dari 5 hari dihitung oleh sistem dari data durasi cuti yang tersimpan dan tidak menambah payload nilai keputusan baru pada endpoint API approve.)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `usecase.branch`: ditangani (S7)
- `ADD_BRANCH:LV-003>tau:GW-LV-KEMBALI>GW-LV-WAJIB-SPLIT` `test.branches`: ditangani (S18, S19)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `state.guard`: ditangani (S3, S4, S7)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `usecase.branch`: ditangani (S7)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `ui.outcome`: ditangani (S11)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `api.decision`: ditangani (S9)
- `ADD_DECISION:GW-LV-KONFIRMASI-SPLIT` `test.branches`: ditangani (S18, S20)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.sync_all`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.guard`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.complete_each`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `api.parallel`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `ui.progress`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.after_block`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `api.client`: ditangani (S10)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.branches`: ditangani (S18, S19, S20)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.ui`: ditangani (S22, S23, S24, S25)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.record_chosen`: ditangani (S1, S3)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.sync_chosen`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `usecase.choose`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `api.choice`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `ui.choice`: ditangani (S11)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.combinations`: ditangani (S18)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `state.which_block`: ditangani (S1, S3)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.blocks`: ditangani (S19)
- `STACK_FORMED:AND-OR:GW-LV-KEMBALI` `test.existing`: ditangani (S20, S21)
- `ACTIVITY_ADDED:LV-036` `ui.screen`: ditangani (S12, S14)
- `ACTIVITY_ADDED:LV-036` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-036` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-036` `api.client`: ditangani (S10)
- `ACTIVITY_ADDED:LV-036` `api.errors`: ditangani (S9)
- `ACTIVITY_ADDED:LV-036` `usecase.handler`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-036` `state.transition`: ditangani (S5, S7)
- `ACTIVITY_ADDED:LV-036` `db.schema`: ditangani (S1, S2, S5, S6)
- `ACTIVITY_ADDED:LV-036` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-036` `test.flow`: ditangani (S19, S20, S22)
- `ACTIVITY_ADDED:LV-036` `test.ui`: ditangani (S22)
- `ACTIVITY_ADDED:LV-037` `ui.screen`: ditangani (S12, S15)
- `ACTIVITY_ADDED:LV-037` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-037` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-037` `api.client`: ditangani (S10)
- `ACTIVITY_ADDED:LV-037` `api.errors`: ditangani (S9)
- `ACTIVITY_ADDED:LV-037` `usecase.handler`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-037` `state.transition`: ditangani (S5, S7)
- `ACTIVITY_ADDED:LV-037` `db.schema`: ditangani (S1, S2, S5, S6)
- `ACTIVITY_ADDED:LV-037` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-037` `test.flow`: ditangani (S19, S20, S23)
- `ACTIVITY_ADDED:LV-037` `test.ui`: ditangani (S23)
- `ACTIVITY_ADDED:LV-038` `ui.screen`: ditangani (S12, S16)
- `ACTIVITY_ADDED:LV-038` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-038` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-038` `api.client`: ditangani (S10)
- `ACTIVITY_ADDED:LV-038` `api.errors`: ditangani (S9)
- `ACTIVITY_ADDED:LV-038` `usecase.handler`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-038` `state.transition`: ditangani (S4, S7)
- `ACTIVITY_ADDED:LV-038` `db.schema`: ditangani (S1, S2, S4, S6)
- `ACTIVITY_ADDED:LV-038` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-038` `test.flow`: ditangani (S19, S20, S24)
- `ACTIVITY_ADDED:LV-038` `test.ui`: ditangani (S24)
- `ACTIVITY_ADDED:LV-039` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-039` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-039` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-039` `api.client`: ditangani (S10)
- `ACTIVITY_ADDED:LV-039` `api.errors`: ditangani (S9)
- `ACTIVITY_ADDED:LV-039` `usecase.handler`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-039` `state.transition`: ditangani (S4, S7)
- `ACTIVITY_ADDED:LV-039` `db.schema`: ditangani (S1, S2, S4, S6)
- `ACTIVITY_ADDED:LV-039` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-039` `test.flow`: ditangani (S19, S20, S25)
- `ACTIVITY_ADDED:LV-039` `test.ui`: ditangani (S25)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S10)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S12)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S26)

## Asumsi

- Perhitungan lama cuti (kedua ujung dihitung) telah tersimpan pada atribut days/lama_cuti saat pengajuan dibuat.
- Status transisi untuk cuti yang disetujui dengan durasi <= 5 hari tetap mempertahankan penandaan jejak LV-003 sebelum masuk ke blok percabangan konfirmasi kepulangan.
- Nilai `lama_cuti` dihitung dari hari kalender (inklusif kedua ujung) dan telah tersimpan di kolom `days` pada model `LeaveRequest`.
- Pilihan opsi konfirmasi kepulangan (karyawan, atasan, atau keduanya) hanya wajib diisi oleh atasan jika durasi cuti yang disetujui adalah 5 hari atau kurang.
- Durasi pengajuan cuti dihitung inklusif antara tanggal mulai dan tanggal selesai sesuai rumus yang ada di NewRequest.
- Keputusan penolakan (Reject) tidak masuk ke dalam AND-OR stack dan langsung menuju penyelesaian penolakan.
- Waktu 'hari setelah tanggal selesai cuti' dihitung berdasarkan tanggal hari ini (current date) terhadap end_date permintaan cuti.
- Formulir penyerahan laporan hanya dapat diakses dan dikirim oleh karyawan pembuat pengajuan cuti yang bersangkutan.
- Aktor dengan lane/peran HRD akan ditambahkan ke data karyawan (employees) dengan role 'hrd'.
- Pencatatan kehadiran kembali oleh HRD hanya berlaku untuk pengajuan cuti yang disetujui dengan lama cuti > 5 hari, berjalan paralel dengan penyerahan laporan oleh karyawan.
- Cuti 5 hari atau kurang yang disetujui atasan dan mengaktifkan konfirmasi_karyawan akan masuk ke status menunggu konfirmasi kepulangan sebelum mencapai tahap penyelesaian pengajuan cuti.
- Hanya karyawan pemilik pengajuan cuti yang berhak melakukan aksi 'Konfirmasi kembali bekerja'.
- Atasan yang berhak melakukan konfirmasi kehadiran adalah atasan pengguna (role manager).
- Permintaan cuti 5 hari atau kurang yang memerlukan konfirmasi atasan berada dalam status menunggu konfirmasi kepulangan hingga proses konfirmasi selesai.
- Peran HRD diidentifikasi menggunakan string nilai 'hrd' pada kolom role di tabel employees.

## Risiko

- Apakah pelaporan kembali kerja (task LV-036) yang mensyaratkan 'baru bisa dikirim mulai hari setelah tanggal selesai cuti' perlu dicek secara ketat pada level constraint CHECK di basis data atau cukup divalidasi pada business usecase layer?
- Apakah diperlukan tabel riwayat tersendiri untuk konfirmasi kepulangan jika di masa depan satu pengajuan cuti dapat memiliki revisi jadwal masuk kembali?
- Apakah pelaporan kembali kerja (LV-036) memiliki batas waktu maksimal setelah tanggal selesai cuti terlewati?
- Apakah HRD dapat mencatat kehadiran kembali sebelum tanggal selesai cuti jika karyawan masuk kerja lebih awal dari rencana?
- Apakah karyawan dapat menyerahkan laporan kembali kerja sebelum tanggal cuti selesai bila masuk kerja lebih awal, ataukah mutlak harus menunggu H+1 setelah tanggal selesai cuti sesuai catatan BPMN?
- Apakah tanggal kembali kerja yang dicatat oleh HRD pada task 'Catat kehadiran kembali' memiliki validasi batas tanggal tertentu terhadap tanggal selesai cuti atau tanggal pengajuan?
- Penanganan konkurensi saat dua cabang paralel (karyawan dan HRD) atau dua cabang inklusif menyelesaikan tugas secara bersamaan perlu dipastikan aman dari race condition saat memeriksa status akhir dan mengubahnya ke COMPLETED.

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`state.transition`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveParallelReturnTasks`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveInclusiveReturnTasks`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 17 calls · 240847 tokens · 210 s
