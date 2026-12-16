# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 05:43 UTC

## Ringkasan

Rencana ini menambahkan alur peninjauan pengganti ketika atasan berhalangan, memungkinkan karyawan memilih atasan pengganti, HRD, atau keduanya (blok XOR-OR). Rencana mencakup migrasi database untuk review parsial dan peran HRD, pembaruan domain serta service usecase untuk otorisasi dan agregasi keputusan, pembaruan API/HTTP handler, serta penyesuaian UI dan pengujian menyeluruh.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-WAKIL-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when pilih_atasan_pengganti goes to "Tinjau sebagai atasan pengganti"; when pilih_hrd goes to "Tinjau oleh HRD".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `REMOVE_BRANCH:LV-002>LV-004`: "Tinjau permintaan cuti" lost the outcome "Ditolak" leading to "Catat penolakan cuti".
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Tinjau sebagai atasan pengganti", "Tinjau oleh HRD"). · τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT
- `ACTIVITY_ADDED:LV-032`: Added "Tinjau sebagai atasan pengganti" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-033`: Added "Tinjau oleh HRD" (HRD) on a branch of a decision.
- `NOTE_CHANGED:GW-LV-DECISION`: New note on the decision "Cuti disetujui?": "Bila ditinjau peninjau pengganti, cuti disetujui hanya jika semua peninjau yang dipilih menyetujui. Satu penolakan cukup untuk menolak."
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION`: "Tinjau permintaan cuti" now leads to an invisible step between two gateways through an exclusive merge (XOR).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah atasan pengganti harus berstatus peran manager dalam tabel employees atau rekan kerja dengan peran employee juga diperbolehkan menjadi pengganti?
- **Perlu dikonfirmasi**: Bagaimana mekanisme teknis penyimpanan keputusan bertahap jika karyawan memilih kedua peninjau (atasan pengganti dan HRD) secara bersamaan sebelum status akhir disetujui atau ditolak?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S5, S6, S7 | S9 | S14, S15 |
| Tinjau sebagai atasan pengganti · `ADD_DECISION` | S1, S2 | S3, S5, S6, S7 | S8, S9 | S14, S16 |
| Tinjau sebagai atasan pengganti · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S10, S13 | S14, S15, S16, S17 |
| Tinjau sebagai atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S11, S13 | S15, S17, S18 |
| Tinjau oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S11, S13 | S15, S17, S18 |
| Cuti disetujui? · `NOTE_CHANGED` | S1, S2 | S4, S5, S6 | - | S16 |
| HRD · `LANE_ADDED` | S1, S2 | - | S8, S12 | S18 |
| Tinjau permintaan cuti · `SUCCESSOR_ADDED` | - | S4, S5, S6 | - | S15 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk peran HRD dan peninjau pengganti

**CREATE** `backend/migrations/000003_add_substitute_reviewers_and_hrd.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Menambahkan peran 'hrd' ke dalam constraint check tabel employees, menambahkan kolom atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, substitute_manager_id pada tabel leave_requests, membuat tabel leave_substitute_reviews untuk mencatat peninjauan parsial dari atasan pengganti dan HRD beserta status ('PENDING', 'APPROVED', 'REJECTED'), serta menyisipkan seed data pengguna HRD.

**Alasan:** Mendukung alur baru XOR-OR stack saat atasan berhalangan (C1, C2, C5), penugasan atasan pengganti (C6), lane HRD (C7, C9), dan pencatatan keputusan masing-masing peninjau untuk mengevaluasi keputusan gabungan (C8).

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN atasan_berhalangan BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN pilih_atasan_pengganti BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN pilih_hrd BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees(id);

CREATE TABLE leave_substitute_reviews (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests(id) ON DELETE CASCADE,
    reviewer_role TEXT NOT NULL CHECK (reviewer_role IN ('substitute_manager', 'hrd')),
    reviewer_id TEXT REFERENCES employees(id),
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED')),
    note TEXT NOT NULL DEFAULT '',
    decided_at TIMESTAMPTZ,
    UNIQUE(request_id, reviewer_role)
);

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti HRD', 'hrd');
```

**Kriteria penerimaan:**

- Migrasi 000003 berhasil dijalankan tanpa error pada postgres.
- Constraint check role pada employees mengizinkan 'hrd'.
- Kolom atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id terbentuk di leave_requests.
- Tabel leave_substitute_reviews memiliki unique constraint pada pasangan (request_id, reviewer_role).

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk peninjau pengganti dan peran HRD

**CREATE** `backend/migrations/000003_add_substitute_reviewers_and_hrd.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Menghapus seed data pengguna HRD, menghapus tabel leave_substitute_reviews, menghapus kolom-kolom terkait peninjau pengganti dari leave_requests, dan mengembalikan constraint check role pada tabel employees ke bentuk semula ('employee', 'manager').

**Alasan:** Menyediakan proses rollback yang bersih dan konsisten sesuai konvensi migrasi proyek.

```sql
DELETE FROM employees WHERE id = 'e-siti';
DROP TABLE IF EXISTS leave_substitute_reviews;
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS substitute_manager_id,
    DROP COLUMN IF EXISTS pilih_hrd,
    DROP COLUMN IF EXISTS pilih_atasan_pengganti,
    DROP COLUMN IF EXISTS atasan_berhalangan;
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan dan skema kembali ke kondisi migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Store.Create untuk menyimpan field peninjau pengganti dan inisialisasi entri review

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Memperbarui query INSERT pada Store.Create agar memasukkan nilai atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id. Jika atasan_berhalangan bernilai true, fungsi juga menginisialisasi baris di tabel leave_substitute_reviews untuk cabang yang dipilih ('substitute_manager' dan/atau 'hrd') dengan status 'PENDING' dalam transaksi yang sama.

**Alasan:** Menyimpan data cabang peninjau pengganti yang dipilih saat pengajuan diajukan (C1, C2, C5) dan mencatat cabang mana saja yang harus diselesaikan pada stack XOR-OR (C5, C6, C7).

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, substitute_manager_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
			req.AtasanBerhalangan, req.PilihAtasanPengganti, req.PilihHRD, req.SubstituteManagerID,
		).Scan(&created.ID); err != nil {
			return err
		}
		if req.AtasanBerhalangan {
			if req.PilihAtasanPengganti {
				if _, err := tx.Exec(ctx, `INSERT INTO leave_substitute_reviews (request_id, reviewer_role, status) VALUES ($1, 'substitute_manager', 'PENDING')`, created.ID); err != nil {
					return err
				}
			}
			if req.PilihHRD {
				if _, err := tx.Exec(ctx, `INSERT INTO leave_substitute_reviews (request_id, reviewer_role, status) VALUES ($1, 'hrd', 'PENDING')`, created.ID); err != nil {
					return err
				}
			}
		}
		return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
	})
	if err != nil {
		return domain.LeaveRequest{}, fmt.Errorf("create leave request: %w", err)
	}
	return created, nil
}
```

**Kriteria penerimaan:**

- Kolom atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id tersimpan saat Create dipanggil.
- Jika atasan_berhalangan bernilai true, tabel leave_substitute_reviews memiliki entri PENDING untuk setiap cabang peninjau yang dipilih.
- Semua operasi tersimpan dalam satu transaksi database atomik.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Perbarui Store.SaveDecision untuk mendukung multi-peninjau pengganti dan agregasi keputusan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Menyesuaikan Store.SaveDecision agar dapat menangani keputusan dari peninjau langsung (alur utama) maupun peninjau pengganti (atasan pengganti atau HRD). Untuk peninjauan pengganti, fungsi memperbarui baris di leave_substitute_reviews, kemudian memeriksa aturan agregasi: jika ada satu yang REJECTED, status leave_requests diubah menjadi 'REJECTED'; jika seluruh review yang terdaftar bernilai 'APPROVED', status diperbarui menjadi 'APPROVED'; jika masih ada peninjau lain yang berstatus 'PENDING', status pengajuan tetap 'SUBMITTED'.

**Alasan:** Menerapkan aturan bisnis peninjau pengganti pada XOR-OR stack di mana cuti disetujui hanya bila semua peninjau menyetujui, dan satu penolakan langsung menolak (C8, C10, C5).

```go
// SaveSubstituteDecision records a substitute reviewer decision and resolves final status if all branches finished or one rejected.
func (s Store) SaveSubstituteDecision(ctx context.Context, reqID, reviewerRole, reviewerID, status, note string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_substitute_reviews
SET reviewer_id = $3, status = $4, note = $5, decided_at = NOW()
WHERE request_id = $1::uuid AND reviewer_role = $2 AND status = 'PENDING'`, reqID, reviewerRole, reviewerID, status, note)
		if err != nil || tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		var pendingCount, rejectedCount int
		if err := tx.QueryRow(ctx, `SELECT COUNT(*) FILTER (WHERE status = 'PENDING'), COUNT(*) FILTER (WHERE status = 'REJECTED') FROM leave_substitute_reviews WHERE request_id = $1::uuid`, reqID).Scan(&pendingCount, &rejectedCount); err != nil {
			return err
		}
		finalStatus := ""
		if rejectedCount > 0 {
			finalStatus = "REJECTED"
		} else if pendingCount == 0 {
			finalStatus = "APPROVED"
		}
		if finalStatus != "" {
			if _, err := tx.Exec(ctx, `UPDATE leave_requests SET status = $2, reviewer_id = $3, review_note = $4, decided_at = NOW() WHERE id::text = $1 AND status = 'SUBMITTED'`, reqID, finalStatus, reviewerID, note); err != nil {
				return err
			}
		}
		return event(ctx, tx, reqID, reviewerID, trace, status, nil)
	})
}
```

**Kriteria penerimaan:**

- Pemberian keputusan oleh atasan pengganti atau HRD mengupdate tabel leave_substitute_reviews.
- Jika satu peninjau menolak, status permohonan di tabel leave_requests menjadi 'REJECTED'.
- Jika semua peninjau menyetujui, status permohonan menjadi 'APPROVED'.
- Jika salah satu peninjau menyetujui namun peninjau lain masih 'PENDING', status permohonan tetap 'SUBMITTED'.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S5. Perbarui domain leave_request untuk entitas peninjau pengganti, peran HRD, dan evaluasi keputusan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S1, S2, S3, S4

Perbarui file domain/leave_request.go untuk mendefinisikan RoleHRD = 'hrd', konstanta trace task peninjauan LV-032 (TraceSubstituteReview = 'LV-032') dan LV-033 (TraceHRDReview = 'LV-033'), serta error domain ErrInvalidReviewerSelection dan ErrInvalidSubstitute. Tambahkan field AtasanBerhalangan, PilihAtasanPengganti, PilihHRD, dan SubstituteManagerID pada struct LeaveRequest. Perbarui fungsi NewRequest (atau buat NewRequestWithSubstitutes) untuk menerapkan validasi percabangan XOR-OR: jika AtasanBerhalangan bernilai true, minimal satu di antara PilihAtasanPengganti atau PilihHRD harus bernilai true (ErrInvalidReviewerSelection); jika PilihAtasanPengganti bernilai true, SubstituteManagerID tidak boleh nil/kosong dan tidak boleh sama dengan employee.ID (ErrInvalidSubstitute). Perbarui logika Decide/DecideSubstitute untuk memvalidasi otorisasi peran peninjau atasan pengganti dan HRD sesuai alur BPMN.

**Alasan:** Sesuai keputusan analis untuk C1, C2, C5, C6, C7, C8, dan C10, domain layer bertanggung jawab atas aturan pemilihan peninjau (state.guard, usecase.choose), pendefinisian trace dan role HRD (usecase.handler), serta aturan batas keputusan agregasi (usecase.rule, state.transition).

```go
const (
	RoleHRD Role = "hrd"
	TraceSubstituteReview = "LV-032"
	TraceHRDReview        = "LV-033"
)

var (
	ErrInvalidReviewerSelection = errors.New("substitute reviewer selection required")
	ErrInvalidSubstitute        = errors.New("invalid substitute manager")
)

type LeaveRequest struct {
	// existing fields...
	AtasanBerhalangan    bool    `json:"atasan_berhalangan"`
	PilihAtasanPengganti bool    `json:"pilih_atasan_pengganti"`
	PilihHRD             bool    `json:"pilih_hrd"`
	SubstituteManagerID  *string `json:"substitute_manager_id,omitempty"`
}

func NewRequestWithSubstitutes(emp Employee, start, end time.Time, reason string, now time.Time, berhalangan, pilihSub, pilihHrd bool, subID *string) (LeaveRequest, error) {
	req, err := NewRequest(emp, start, end, reason, now)
	if err != nil {
		return LeaveRequest{}, err
	}
	if berhalangan {
		if !pilihSub && !pilihHrd {
			return LeaveRequest{}, ErrInvalidReviewerSelection
		}
		if pilihSub && (subID == nil || strings.TrimSpace(*subID) == "" || *subID == emp.ID) {
			return LeaveRequest{}, ErrInvalidSubstitute
		}
		req.AtasanBerhalangan = true
		req.PilihAtasanPengganti = pilihSub
		req.PilihHRD = pilihHrd
		req.SubstituteManagerID = subID
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- NewRequestWithSubstitutes mengembalikan ErrInvalidReviewerSelection jika AtasanBerhalangan true tetapi kedua cabang false
- NewRequestWithSubstitutes mengembalikan ErrInvalidSubstitute jika PilihAtasanPengganti true tetapi substitute manager tidak valid atau sama dengan pemohon
- RoleHRD ('hrd') dan Trace LV-032 serta LV-033 terdefinisi dengan benar

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S6. Perbarui Service.Submit dan Service.Review untuk percabangan peninjau pengganti dan peran HRD

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S1, S2, S3, S4

Perbarui application/service.go: Tambahkan field AtasanBerhalangan, PilihAtasanPengganti, PilihHRD, dan SubstituteManagerID pada struct SubmitInput. Pada Service.Submit, gunakan NewRequestWithSubstitutes agar field peninjau pengganti diteruskan ke pembuatan domain LeaveRequest lalu disimpan ke Store.Create. Pada Service.Review, evaluasi kondisi req.AtasanBerhalangan: jika bernilai true, lakukan otorisasi spesifik: jika reviewer.Role == domain.RoleHRD dan req.PilihHRD maka set reviewerRole = 'hrd' dengan trace LV-033; jika reviewer.Role == domain.RoleManager dan req.PilihAtasanPengganti serta reviewer.ID sesuai req.SubstituteManagerID maka set reviewerRole = 'substitute_manager' dengan trace LV-032; selain itu kembalikan domain.ErrForbidden. Simpan keputusan peninjau pengganti ke Store.SaveSubstituteDecision. Jika pengajuan adalah alur biasa (!req.AtasanBerhalangan), jalankan peninjauan reguler dengan Store.SaveDecision.

**Alasan:** Mengimplementasikan alur use case pengajuan dengan opsi peninjau pengganti (usecase.branch, usecase.after_block), pemrosesan review untuk tugas LV-032 dan LV-033 (usecase.handler), evaluasi keputusan parsial/final (usecase.rule), dan pengarahan alur ke gateway keputusan (usecase.next).

```go
type SubmitInput struct {
	StartDate            string  `json:"start_date"`
	EndDate              string  `json:"end_date"`
	Reason               string  `json:"reason"`
	AtasanBerhalangan    bool    `json:"atasan_berhalangan"`
	PilihAtasanPengganti bool    `json:"pilih_atasan_pengganti"`
	PilihHRD             bool    `json:"pilih_hrd"`
	SubstituteManagerID  *string `json:"substitute_manager_id,omitempty"`
}

// Pada Review():
if req.AtasanBerhalangan {
	reviewerRole := ""
	trace := domain.TraceApprove
	if decision == domain.DecisionReject {
		trace = domain.TraceReject
	}
	if reviewer.Role == domain.RoleHRD && req.PilihHRD {
		reviewerRole = "hrd"
		trace = domain.TraceHRDReview
	} else if reviewer.Role == domain.RoleManager && req.PilihAtasanPengganti && req.SubstituteManagerID != nil && *req.SubstituteManagerID == reviewer.ID {
		reviewerRole = "substitute_manager"
		trace = domain.TraceSubstituteReview
	} else {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if decision == domain.DecisionReject && strings.TrimSpace(note) == "" {
		return domain.LeaveRequest{}, domain.ErrNoteRequired
	}
	status := "APPROVED"
	if decision == domain.DecisionReject {
		status = "REJECTED"
	}
	if err := s.Store.SaveSubstituteDecision(ctx, req.ID, reviewerRole, reviewer.ID, status, strings.TrimSpace(note), trace); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Request(ctx, req.ID)
}
```

**Kriteria penerimaan:**

- Service.Submit menyimpan pengajuan dengan konfigurasi peninjau pengganti dan trace LV-001
- Service.Review mengenali peninjauan oleh HRD pada pengajuan yang memilih HRD dan mencatat trace LV-033
- Service.Review mengenali peninjauan oleh atasan pengganti yang ditunjuk dan mencatat trace LV-032
- Service.Review menolak aktor yang bukan HRD atau bukan atasan pengganti yang ditugaskan dengan ErrForbidden

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S7. Perbarui HTTP handler submit dan review untuk payload peninjau pengganti serta pemetaan error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S5, S6

Perbarui adapter/http/handler.go: (1) Perbarui daftar failures dengan memetakan domain.ErrInvalidReviewerSelection ke status 400 Bad Request dengan code INVALID_REVIEWER_SELECTION, dan domain.ErrInvalidSubstitute ke status 400 Bad Request dengan code INVALID_SUBSTITUTE; (2) Perbarui decode payload pada method submit untuk memetakan JSON fields atasanBerhalangan (atasan_berhalangan), pilihAtasanPengganti (pilih_atasan_pengganti), pilihHrd (pilih_hrd), dan substituteManagerId (substitute_manager_id) ke SubmitInput; (3) Pastikan handler approve dan reject tetap mendelegasikan aksi peninjauan ke Service.Review yang sudah mendukung otorisasi peran manager dan hrd.

**Alasan:** Sesuai keputusan analis untuk C1, C2, C5, C6, dan C7, handler HTTP perlu menerima parameter keputusan cabang peninjau pengganti (api.decision, api.choice), memetakan error domain terkait ke kode problem JSON yang tepat (api.errors), dan melayani eksekusi endpoint untuk peninjau atasan pengganti maupun HRD (api.endpoint).

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	{domain.ErrForbidden, http.StatusForbidden, problem{"FORBIDDEN", "Peran Anda tidak diizinkan."}},
	{domain.ErrInvalidDates, http.StatusBadRequest, problem{"INVALID_DATES", "Tanggal selesai sebelum tanggal mulai."}},
	{domain.ErrTooLong, http.StatusBadRequest, problem{"TOO_LONG", "Maksimal 30 hari dalam satu pengajuan."}},
	{domain.ErrReasonRequired, http.StatusBadRequest, problem{"REASON_REQUIRED", "Alasan cuti wajib diisi."}},
	{domain.ErrReasonTooLong, http.StatusBadRequest, problem{"REASON_TOO_LONG", "Alasan cuti maksimal 200 karakter."}},
	{domain.ErrSelfReview, http.StatusBadRequest, problem{"SELF_REVIEW", "Tidak boleh meninjau permintaan sendiri."}},
	{domain.ErrNotPending, http.StatusConflict, problem{"NOT_PENDING", "Permintaan sudah tidak menunggu keputusan."}},
	{domain.ErrNoteRequired, http.StatusBadRequest, problem{"NOTE_REQUIRED", "Penolakan wajib disertai catatan."}},
	{domain.ErrInvalidReviewerSelection, http.StatusBadRequest, problem{"INVALID_REVIEWER_SELECTION", "Pilih minimal satu peninjau pengganti."}},
	{domain.ErrInvalidSubstitute, http.StatusBadRequest, problem{"INVALID_SUBSTITUTE", "Atasan pengganti tidak valid."}},
	{domain.ErrConflict, http.StatusConflict, problem{"CONFLICT", "Permintaan sudah diputuskan atau sedang dalam konflik."}},
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests menerima payload berisi peninjau pengganti dan mengembalikan 201 Created
- Pengajuan dengan konfigurasi peninjau pengganti yang keliru menghasilkan HTTP 400 dengan error code INVALID_REVIEWER_SELECTION atau INVALID_SUBSTITUTE
- POST /api/v1/leave-requests/{id}/approve dan reject berhasil dijalankan oleh pengguna berwenang berstatus HRD atau atasan pengganti

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui kontrak TypeScript API client untuk peran HRD, input peninjau pengganti, dan client function peninjauan

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S5, S6

Perbarui lib/api.ts: (1) Perbarui type Role agar mencakup 'hrd' di samping 'employee' dan 'manager'; (2) Tambahkan field atasanBerhalangan?: boolean, pilihAtasanPengganti?: boolean, pilihHrd?: boolean, substituteManagerId?: string pada LeaveRequestInput; (3) Tambahkan properti atasanBerhalangan, pilihAtasanPengganti, pilihHrd, dan substituteManagerId pada interface LeaveRequest; (4) Tambahkan fungsi client reviewLeaveRequestAsSubstitute dan reviewLeaveRequestAsHRD (atau pastikan approveLeaveRequest dan rejectLeaveRequest mendukung pemanggilan untuk tugas peninjauan LV-032 dan LV-033 oleh aktor HRD atau atasan pengganti).

**Alasan:** Menyediakan pembaruan kontrak API klien frontend untuk peran baru 'hrd' (api.authz), payload pengajuan percabangan peninjau pengganti (api.decision, api.choice), serta client functions dan type definitions untuk peninjauan Atasan Pengganti LV-032 dan HRD LV-033 (api.client).

```typescript
export type Role = 'employee' | 'manager' | 'hrd';

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  atasanBerhalangan?: boolean;
  pilihAtasanPengganti?: boolean;
  pilihHrd?: boolean;
  substituteManagerId?: string;
}

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: 'SUBMITTED' | 'APPROVED' | 'REJECTED';
  atasanBerhalangan: boolean;
  pilihAtasanPengganti: boolean;
  pilihHrd: boolean;
  substituteManagerId?: string;
  reviewerId?: string;
  reviewNote?: string;
  createdAt: string;
  decidedAt?: string;
}

/** LV-032 Tinjau sebagai atasan pengganti */
export function reviewAsSubstitute(actorId: string, id: string, decision: 'approve' | 'reject', note: string = ''): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/${decision}`, actorId, {
    method: 'POST',
    body: JSON.stringify({ note }),
  });
}

/** LV-033 Tinjau oleh HRD */
export function reviewAsHRD(actorId: string, id: string, decision: 'approve' | 'reject', note: string = ''): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/${decision}`, actorId, {
    method: 'POST',
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- Role mendukung nilai 'hrd'
- LeaveRequestInput dan LeaveRequest memiliki field atasanBerhalangan, pilihAtasanPengganti, pilihHrd, dan substituteManagerId
- Fungsi client API untuk review oleh HRD dan peninjau pengganti tersedia dengan signature type yang benar

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S9. Integrasikan kontrol seleksi peninjau pengganti ke dalam formulir pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 98%

Bergantung pada: S7, S8

Perbarui komponen LeaveRequestForm untuk menerima prop `managers: Employee[]`. Tambahkan state lokal untuk `atasanBerhalangan`, `pilihAtasanPengganti`, `pilihHrd`, dan `substituteManagerId`. Render komponen SubstituteReviewerSelector di bawah input alasan cuti. Tambahkan validasi sisi klien sebelum pemanggilan API: bila `atasanBerhalangan` true, minimal satu di antara `pilihAtasanPengganti` atau `pilihHrd` harus true (jika keduanya false, tampilkan pesan error 'Pilih minimal satu peninjau pengganti: atasan pengganti atau HRD.'). Bila `pilihAtasanPengganti` true dan `substituteManagerId` kosong, tampilkan error 'Pilih atasan pengganti yang ditugaskan.'. Saat validasi lolos, sertakan field-field tersebut ke dalam payload `submitLeaveRequest`.

**Alasan:** Sesuai keputusan C1 dan C2 serta catatan diagram BPMN: saat mengajukan cuti, karyawan dapat menandai bahwa atasan sedang berhalangan dan memilih peninjau pengganti (atasan pengganti dan/atau HRD, minimal satu).

```tsx
import { SubstituteReviewerSelector } from "./substitute-reviewer-selector";
import type { Employee } from "@/lib/api";

interface LeaveRequestFormProps {
  actorId: string;
  managers?: Employee[];
  onSubmitted: (created: api.LeaveRequest) => void;
}

export function LeaveRequestForm({ actorId, managers = [], onSubmitted }: LeaveRequestFormProps) {
  const [atasanBerhalangan, setAtasanBerhalangan] = useState(false);
  const [pilihAtasanPengganti, setPilihAtasanPengganti] = useState(false);
  const [pilihHrd, setPilihHrd] = useState(false);
  const [substituteManagerId, setSubstituteManagerId] = useState("");
  // ...
  if (atasanBerhalangan) {
    if (!pilihAtasanPengganti && !pilihHrd) {
      setError("Pilih minimal satu peninjau pengganti: atasan pengganti atau HRD.");
      return;
    }
    if (pilihAtasanPengganti && !substituteManagerId) {
      setError("Pilih atasan pengganti yang ditugaskan.");
      return;
    }
  }
  const created = await submitLeaveRequest(actorId, {
    startDate, endDate, reason,
    atasanBerhalangan,
    pilihAtasanPengganti,
    pilihHrd,
    substituteManagerId: pilihAtasanPengganti ? substituteManagerId : undefined,
  });
```

**Kriteria penerimaan:**

- Formulir merender kontrol atasan berhalangan dan pilihan pengganti dengan prop managers yang diteruskan.
- Mengajukan saat atasan berhalangan aktif tanpa memilih atasan pengganti maupun HRD memunculkan pesan error dan tidak memanggil API.
- Memilih atasan pengganti tanpa memilih figur atasan memunculkan pesan error.
- Pengajuan berhasil mengirimkan field atasanBerhalangan, pilihAtasanPengganti, pilihHrd, dan substituteManagerId.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S10. Buat komponen formulir SubstituteReviewerSelector untuk pemilihan peninjau pengganti

**CREATE** `frontend/features/leave/substitute-reviewer-selector.tsx` · `SubstituteReviewerSelector` · disimpulkan · 98%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S7, S8

Buat komponen SubstituteReviewerSelector yang menampilkan checkbox 'Atasan sedang berhalangan'. Jika dicentang, komponen membuka bagian pilihan peninjau pengganti yang berisi: (1) checkbox 'Atasan Pengganti' beserta elemen select dropdown daftar atasan (dari prop `managers`), dan (2) checkbox 'HRD'. Komponen menerima props callback `onToggleBerhalangan`, `onToggleAtasanPengganti`, `onToggleHrd`, dan `onSelectSubstituteManager`.

**Alasan:** Mewadahi alur inclusive XOR-OR stack (C5) di mana karyawan dapat memilih salah satu atau kedua cabang peninjau pengganti.

```tsx
import type { Employee } from "@/lib/api";

interface Props {
  atasanBerhalangan: boolean;
  onToggleBerhalangan: (val: boolean) => void;
  pilihAtasanPengganti: boolean;
  onToggleAtasanPengganti: (val: boolean) => void;
  pilihHrd: boolean;
  onToggleHrd: (val: boolean) => void;
  substituteManagerId: string;
  onSelectSubstituteManager: (id: string) => void;
  managers: Employee[];
}

export function SubstituteReviewerSelector({
  atasanBerhalangan,
  onToggleBerhalangan,
  pilihAtasanPengganti,
  onToggleAtasanPengganti,
  pilihHrd,
  onToggleHrd,
  substituteManagerId,
  onSelectSubstituteManager,
  managers,
}: Props) {
  return (
    <fieldset className="leave-substitute-selector">
      <legend className="sr-only">Peninjau Pengganti</legend>
      <label className="leave-checkbox">
        <input type="checkbox" checked={atasanBerhalangan} onChange={(e) => onToggleBerhalangan(e.target.checked)} />
        Atasan sedang berhalangan
      </label>
      {atasanBerhalangan && (
        <div className="leave-substitute-options">
          <label className="leave-checkbox">
            <input type="checkbox" checked={pilihAtasanPengganti} onChange={(e) => onToggleAtasanPengganti(e.target.checked)} />
            Atasan Pengganti
          </label>
          {pilihAtasanPengganti && (
            <label className="leave-field">
              Pilih Atasan Pengganti
              <select value={substituteManagerId} onChange={(e) => onSelectSubstituteManager(e.target.value)} required>
                <option value="">-- Pilih Atasan --</option>
                {managers.map((m) => (<option key={m.id} value={m.id}>{m.name}</option>))}
              </select>
            </label>
          )}
          <label className="leave-checkbox">
            <input type="checkbox" checked={pilihHrd} onChange={(e) => onToggleHrd(e.target.checked)} />
            HRD
          </label>
        </div>
      )}
    </fieldset>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender checkbox 'Atasan sedang berhalangan'.
- Opsi peninjau pengganti tersembunyi jika atasan berhalangan tidak dicentang dan terbuka jika dicentang.
- Dropdown daftar manajer pengganti hanya muncul ketika checkbox Atasan Pengganti aktif.
- Setiap pergantian kontrol memicu callback prop yang bersangkutan.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Perbarui filter dan tampilan LeaveReviewPanel untuk peninjauan Atasan Pengganti dan HRD

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 98%

Bergantung pada: S7, S8

Perbarui komponen LeaveReviewPanel untuk menerima prop `actorRole: 'manager' | 'hrd'`. Modifikasi penyaringan daftar pengajuan berstatus 'SUBMITTED' yang menunggu tindakan: (1) jika `actorRole === 'hrd'`, filter permintaan di mana `r.atasanBerhalangan === true && r.pilihHrd === true`; (2) jika `actorRole === 'manager'`, tampilkan pengajuan langsung (`!r.atasanBerhalangan`) atau pengajuan sebagai pengganti (`r.atasanBerhalangan && r.pilihAtasanPengganti && r.substituteManagerId === actorId`). Tampilkan judul panel secara kontekstual: 'Tinjauan HRD' untuk peran HRD dan 'Menunggu keputusan Anda' untuk Atasan/Atasan Pengganti. Pada ReviewItem, tampilkan badge peran peninjauan ('Atasan Pengganti' atau 'HRD') untuk memberikan konteks tugas.

**Alasan:** Mewadahi tugas user 'Tinjau sebagai atasan pengganti' (C6/LV-032) dan 'Tinjau oleh HRD' (C7/LV-033) agar hanya aktor yang ditunjuk/berperan sesuai yang melihat dan dapat mengambil keputusan pada antarmuka peninjauan.

```tsx
interface LeaveReviewPanelProps {
  actorId: string;
  actorRole: "manager" | "hrd";
  requests: LeaveRequest[];
  onDecided: (decided: LeaveRequest) => void;
}

export function LeaveReviewPanel({ actorId, actorRole, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => {
    if (r.status !== "SUBMITTED" || r.employeeId === actorId) return false;
    if (actorRole === "hrd") {
      return r.atasanBerhalangan && r.pilihHrd;
    }
    if (actorRole === "manager") {
      return (!r.atasanBerhalangan) || (r.pilihAtasanPengganti && r.substituteManagerId === actorId);
    }
    return false;
  });

  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">{actorRole === "hrd" ? "Tinjauan HRD" : "Menunggu keputusan Anda"}</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((request) => (
            <ReviewItem key={request.id} actorId={actorId} request={request} onDecided={onDecided} />
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Pengguna dengan actorRole 'hrd' melihat judul 'Tinjauan HRD' dan hanya menerima daftar pengajuan dengan pilihHrd aktif.
- Pengguna dengan actorRole 'manager' melihat pengajuan langsung dan pengajuan di mana mereka ditunjuk sebagai substituteManagerId.
- Manajer yang tidak ditunjuk sebagai pengganti pada pengajuan atasan berhalangan tidak melihat pengajuan tersebut di panelnya.
- ReviewItem menampilkan badge indikator peran 'Atasan Pengganti' atau 'HRD'.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S12. Perbarui LeaveWorkspace untuk navigasi peran HRD dan passing daftar manajer

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 98%

Bergantung pada: S8

Perbarui komponen LeaveWorkspace untuk mengenali peran 'hrd' pada `actor`. Tentukan flag `isReviewer = actor?.role === 'manager' || actor?.role === 'hrd'`. Saring daftar manajer (`employees.filter(e => e.role === 'manager' && e.id !== actorId)`) dan teruskan ke prop `managers` pada `LeaveRequestForm`. Render `LeaveReviewPanel` jika `isReviewer` bernilai true dengan meneruskan `actorRole={actor.role as 'manager' | 'hrd'}`.

**Alasan:** Lane baru 'HRD' (C9) membutuhkan akses ke alur peninjauan cuti dan tampilan kerja yang sesuai di antarmuka web Simple Cuti.

```tsx
export function LeaveWorkspace() {
  // ...
  const actor = employees.find((e) => e.id === actorId);
  const isReviewer = actor?.role === "manager" || actor?.role === "hrd";
  const managers = employees.filter((e) => e.role === "manager" && e.id !== actorId);

  return (
    <main className="leave-page">
      {/* ... header & actor selector ... */}
      <div className="leave-grid">
        <LeaveRequestForm
          actorId={actorId}
          managers={managers}
          onSubmitted={() => reload()}
        />
        <div className="leave-main">
          {isReviewer && (
            <LeaveReviewPanel
              actorId={actorId}
              actorRole={actor.role as "manager" | "hrd"}
              requests={requests}
              onDecided={() => reload()}
            />
          )}
          <LeaveList title="Semua permintaan" requests={requests} showEmployee />
        </div>
      </div>
    </main>
  );
}
```

**Kriteria penerimaan:**

- Aktor dengan role 'hrd' dapat dipilih pada selector switch aktor.
- Panel peninjauan cuti (LeaveReviewPanel) tampil saat aktor aktif adalah manager maupun HRD.
- LeaveRequestForm menerima daftar manajer selain pemohon untuk keperluan pilihan peninjau pengganti.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave.css:1-40` (baseline)

#### S13. Tambahkan gaya CSS untuk kontrol peninjau pengganti dan elemen panel peninjauan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 97%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S10, S11

Tambahkan kelas gaya baru pada `frontend/features/leave/leave.css` untuk kontrol formulir seleksi peninjau pengganti (`.leave-substitute-selector`, `.leave-substitute-options`, `.leave-checkbox`, `.leave-field`) dan badge indikator peran review pada panel peninjauan (`.leave-badge--substitute`, `.leave-badge--hrd`). Manfaatkan token desain CSS variables yang tersedia pada globals.css (`--color-line`, `--radius`, `--space`, `--color-accent`, `--color-pending-bg`, `--color-pending`).

**Alasan:** Menyediakan visualisasi terstruktur bagi multi-cabang peninjau pengganti (C5) dan layar peninjauan tugas Atasan Pengganti (C6/LV-032) serta HRD (C7/LV-033) sesuai design tokens aplikasi.

```css
.leave-substitute-selector {
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: 12px;
  margin-top: 12px;
  display: grid;
  gap: 12px;
}

.leave-substitute-options {
  display: grid;
  gap: 8px;
  padding-left: 8px;
  border-left: 2px solid var(--color-accent);
}

.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.95rem;
  cursor: pointer;
}

.leave-field {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}

.leave-badge--substitute,
.leave-badge--hrd {
  display: inline-block;
  font-size: 0.75rem;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: var(--radius);
  background: var(--color-pending-bg);
  color: var(--color-pending);
  margin-left: 8px;
}
```

**Kriteria penerimaan:**

- Kontrol atasan berhalangan dan pilihan pengganti memiliki border, padding, dan indentation yang rapi.
- Badge peran peninjau pada ReviewItem dirender dengan token warna pending/badge yang konsisten.
- Semua styling menggunakan token variabel dari globals.css tanpa hardcoded style yang melenceng.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Perbarui pengujian UI form pengajuan cuti untuk percabangan atasan berhalangan dan peninjau pengganti

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S13

Menambahkan pengujian komponen React untuk alur atasan berhalangan: (1) mencentang atasan berhalangan menampilkan opsi peninjau pengganti, (2) gagal submit ketika tidak memilih atasan pengganti maupun HRD, (3) gagal submit ketika memilih opsi atasan pengganti tetapi tidak memilih figur manajer pengganti, dan (4) pengiriman payload lengkap yang menyertakan atasanBerhalangan, pilihAtasanPengganti, pilihHrd, dan substituteManagerId saat formulir valid.

**Alasan:** Sesuai keputusan analis pada C1, C2, dan C5 untuk menguji antarmuka form pengajuan (checklist test.branches, test.combinations, test.ui).

```tsx
it("validates substitute reviewer when atasan berhalangan is checked", async () => {
  const user = userEvent.setup();
  render(<LeaveRequestForm actorId="e-rina" managers={[{ id: "e-agus", name: "Agus", role: "manager" }]} onSubmitted={vi.fn()} />);
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Cuti darurat");
  await user.click(screen.getByLabelText("Atasan sedang berhalangan"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu peninjau pengganti");
});
```

**Kriteria penerimaan:**

- Pengujian memverifikasi checkbox 'Atasan sedang berhalangan' memunculkan kontrol pemilihan peninjau pengganti
- Pengujian memastikan validasi client menolak submit jika tidak ada opsi peninjau pengganti yang dicentang saat atasan berhalangan
- Pengujian memastikan submit berhasil mengirimkan payload atasanBerhalangan, pilihAtasanPengganti, pilihHrd, dan substituteManagerId ke API

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S15. Tambahkan pengujian integration usecase service untuk pengajuan dan peninjauan peninjau pengganti

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S13

Menambahkan test case pada application service: (1) TestSubmitWithSubstitutes memastikan submit dengan atasan_berhalangan = true tersimpan dengan benar dan mencatat trace LV-001, (2) TestReviewRecordsTheBranchTask memverifikasi peninjauan oleh atasan pengganti mencatat trace LV-032 dan peninjauan oleh HRD mencatat trace LV-033, (3) pengujian otorisasi memastikan manajer lain yang tidak ditunjuk atau bukan HRD tidak dapat mereview dan menghasilkan ErrForbidden, serta (4) alur reguler tetap menghasilkan transisi normal.

**Alasan:** Sesuai keputusan analis pada C1, C5, C6, C7, dan C10 untuk menguji usecase Submit dan Review dengan event trace LV-032 dan LV-033 serta alur merge.

```go
func TestReviewBySubstituteAndHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti HRD", Role: domain.RoleHRD}
	svc := service(store)
	subID := "e-budi"
	created, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		AtasanBerhalangan: true, PilihAtasanPengganti: true, PilihHRD: true, SubstituteManagerID: &subID,
	})
	if err != nil {
		t.Fatalf("submit failed: %v", err)
	}
	_, err = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "OK")
	if err != nil {
		t.Fatalf("substitute review failed: %v", err)
	}
	_, err = svc.Review(context.Background(), "e-siti", created.ID, domain.DecisionApprove, "OK HRD")
	if err != nil {
		t.Fatalf("hrd review failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi alur pengajuan cuti dengan atasan berhalangan dan peninjau pengganti tersimpan sukses
- Pengujian memverifikasi atasan pengganti menghasilkan trace LV-032 dan pengguna HRD menghasilkan trace LV-033
- Pengujian memverifikasi peninjau yang tidak berwenang ditolak dengan ErrForbidden

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S16. Tambahkan pengujian unit domain untuk kombinasi peninjau pengganti dan aturan keputusan R3

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S13

Menambahkan pengujian kombinasi pilihan cabang peninjau pengganti pada pembuatan LeaveRequest: memilih hanya atasan pengganti, hanya HRD, keduanya, serta penolakan ErrInvalidReviewerSelection saat atasan_berhalangan = true namun kedua pilihan false. Menambahkan pula pengujian fungsi keputusan peninjau pengganti dan evaluasi aturan agregasi keputusan cuti (C8): penolakan oleh salah satu peninjau berujung penolakan cuti, sedangkan persetujuan membutuhkan persetujuan seluruh peninjau yang dipilih.

**Alasan:** Sesuai keputusan analis pada C2, C5, dan C8 untuk menguji validasi domain pada cabang OR, kombinasi stack, dan catatan aturan keputusan R3.

```go
func TestNewRequestSubstituteCombinations(t *testing.T) {
	sub := "e-budi"
	// atasan berhalangan tapi tidak memilih peninjau pengganti sama sekali
	_, err := NewRequestWithSubstitutes(rina, day(17), day(19), "Acara", now, true, false, false, nil)
	if !errors.Is(err, ErrInvalidReviewerSelection) {
		t.Fatalf("want ErrInvalidReviewerSelection, got %v", err)
	}
	// memilih atasan pengganti tanpa id manajer
	_, err = NewRequestWithSubstitutes(rina, day(17), day(19), "Acara", now, true, true, false, nil)
	if !errors.Is(err, ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute, got %v", err)
	}
	// valid kombinasi keduanya
	req, err := NewRequestWithSubstitutes(rina, day(17), day(19), "Acara", now, true, true, true, &sub)
	if err != nil || !req.AtasanBerhalangan || !req.PilihAtasanPengganti || !req.PilihHRD {
		t.Fatalf("unexpected request: %+v, err: %v", req, err)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestSubstituteCombinations menguji seluruh kombinasi cabang peninjau pengganti dan edge case ketiadaan pilihan
- Pengujian memverifikasi error ErrInvalidReviewerSelection dan ErrInvalidSubstitute dikeluarkan pada kondisi tidak valid
- Pengujian aturan keputusan memverifikasi pengajuan ditolak jika salah satu menolak dan disetujui hanya jika semua menyetujui

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S17. Perbarui pengujian HTTP handler untuk payload peninjau pengganti, endpoint review HRD, dan penanganan error

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S13

Menyesuaikan handler_test.go: (1) memastikan payload submit dengan atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id diterima dengan status 201 Created, (2) memastikan kesalahan konfigurasi peninjau pengganti memetakan ke status 400 Bad Request dengan code INVALID_REVIEWER_SELECTION atau INVALID_SUBSTITUTE, (3) menguji peninjauan endpoint approve/reject oleh akun HRD dan atasan pengganti, serta (4) memastikan alur default regular (C5) tetap lulus.

**Alasan:** Sesuai keputusan analis pada C5, C6, dan C7 untuk menguji layer adapter HTTP dan kode kegagalan baru.

```go
func TestSubmitWithSubstituteAndReviewHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti HRD", Role: domain.RoleHRD}
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Cuti","atasanBerhalangan":true,"pilihHrd":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-siti", `{}`)
	if code != http.StatusOK {
		t.Fatalf("hrd approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi submit dengan payload peninjau pengganti menghasilkan respons HTTP 201
- Pengujian memverifikasi bahwa aktor HRD dapat memanggil endpoint approve dan menghasilkan HTTP 200
- Pengujian memverifikasi bahwa pemilihan peninjau pengganti yang salah menghasilkan HTTP 400 dengan error code yang sesuai

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S18. Perbarui pengujian UI LeaveReviewPanel untuk otorisasi dan filtering peran Atasan Pengganti dan HRD

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S13

Menambahkan pengujian komponen pada LeaveReviewPanel: (1) memastikan pengguna dengan actorRole 'hrd' hanya melihat daftar permintaan di mana atasanBerhalangan true dan pilihHrd true, (2) memastikan pengguna dengan actorRole 'manager' melihat permintaan reguler dan permintaan sebagai pengganti (pilihAtasanPengganti true dan substituteManagerId cocok dengan actorId), (3) memastikan manajer lain yang tidak ditunjuk tidak melihat pengajuan tersebut, dan (4) menguji aksi persetujuan dan penolakan oleh aktor HRD.

**Alasan:** Sesuai keputusan analis pada C6, C7, dan C9 untuk memvalidasi otorisasi UI peran HRD dan atasan pengganti (checklist test.authz, test.ui).

```tsx
it("shows requests designated for HRD when actorRole is hrd", () => {
  const hrdRequest: api.LeaveRequest = {
    ...base,
    id: "r-hrd",
    atasanBerhalangan: true,
    pilihHrd: true,
    pilihAtasanPengganti: false,
  };
  const regularRequest: api.LeaveRequest = { ...base, id: "r-reg", atasanBerhalangan: false };
  render(<LeaveReviewPanel actorId="e-siti" actorRole="hrd" requests={[hrdRequest, regularRequest]} onDecided={vi.fn()} />);
  expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("Tinjauan HRD");
  expect(screen.getAllByRole("listitem")).toHaveLength(1);
  expect(screen.getByText("Rina · 3 hari")).toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- Pengujian memastikan LeaveReviewPanel memfilter daftar review sesuai actorRole 'hrd' atau 'manager'
- Pengujian memastikan judul dan badge panel sesuai konteks peninjau HRD atau Atasan
- Pengujian memastikan pemanggilan aksi approve/reject berjalan dengan actorId dan parameter yang sesuai

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S1, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `ui.decision`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S14, S15)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S1, S5)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S14, S16)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Perubahan C3 hanya memindahkan routing keluar dari tugas 'Tinjau permintaan cuti' ke merge gateway / titik temu [R3], bukan menghapus opsi keputusan persetujuan bagi pengguna pada layar tinjauan.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Keputusan 'setujui' (approve) tetap valid dan tidak ditolak oleh API; hanya jalur diagram BPMN langsung dari LV-002 ke LV-003 yang digantikan oleh alur gabungan menuju [R3].)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Guard status dan transisi persetujuan cuti tetap dipertahankan karena hasil keputusan 'Disetujui' dievaluasi setelah titik temu [R3].)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada migrasi atau pembersihan data yang diperlukan untuk penghapusan branch langsung ini karena status persetujuan ('APPROVED') tetap digunakan.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian fungsional untuk keputusan persetujuan tetap berlaku karena skenario menyetujui cuti masih ada dalam alur proses melalui gateway keputusan [R3].)
- `REMOVE_BRANCH:LV-002>LV-004` `ui.decision`: tidak berlaku (Opsi penolakan tidak dihapus dari UI. Dalam diagram baru, 'Tinjau permintaan cuti' dialihkan ke gateway keputusan terpadu 'Cuti disetujui?' (R3/GW-LV-DECISION), sehingga tindakan/opsi tolak tetap tersedia bagi peninjau.)
- `REMOVE_BRANCH:LV-002>LV-004` `api.decision`: tidak berlaku (Nilai keputusan penolakan (DecisionReject) tidak ditolak atau dihilangkan dari API, karena alur penolakan tetap ada dan bermuara ke 'Catat penolakan cuti' setelah evaluasi gateway.)
- `REMOVE_BRANCH:LV-002>LV-004` `state.guard`: tidak berlaku (Perubahan ini hanya merupakan restrukturisasi alur (rerouting cabang langsung ke gateway XOR R3), bukan penghapusan transisi status atau guard penolakan dari sistem.)
- `REMOVE_BRANCH:LV-002>LV-004` `db.migration`: tidak berlaku (Data pengajuan cuti yang sudah ada atau berstatus ditolak tetap valid; tidak ada perubahan skema database atau migrasi data yang diperlukan untuk penghapusan percabangan langsung ini.)
- `REMOVE_BRANCH:LV-002>LV-004` `test.branches`: tidak berlaku (Kasus uji untuk alur penolakan tidak dihapus karena penolakan masih merupakan hasil yang sah dari proses peninjauan melalui gateway R3.)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.record_chosen`: ditangani (S1, S3)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.sync_chosen`: ditangani (S1, S4)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.after_block`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.choice`: ditangani (S7, S8)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `ui.choice`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.combinations`: ditangani (S14, S15, S16)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.ui`: ditangani (S14)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.existing`: ditangani (S17)
- `ACTIVITY_ADDED:LV-032` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-032` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-032` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-032` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-032` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-032` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-032` `state.transition`: ditangani (S1, S4, S5)
- `ACTIVITY_ADDED:LV-032` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-032` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-032` `test.flow`: ditangani (S15, S17, S18)
- `ACTIVITY_ADDED:LV-032` `test.ui`: ditangani (S18)
- `ACTIVITY_ADDED:LV-033` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-033` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-033` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-033` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-033` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-033` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-033` `state.transition`: ditangani (S1, S4, S5)
- `ACTIVITY_ADDED:LV-033` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-033` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-033` `test.flow`: ditangani (S15, S17, S18)
- `ACTIVITY_ADDED:LV-033` `test.ui`: ditangani (S18)
- `NOTE_CHANGED:GW-LV-DECISION` `usecase.rule`: ditangani (S5, S6)
- `NOTE_CHANGED:GW-LV-DECISION` `api.validation`: tidak berlaku (Validasi parameter review dasar (misal catatan penolakan wajib) tetap sama pada request API; agregasi logika keputusan ditangani pada layer domain/usecase tanpa memerlukan skema validasi endpoint baru.)
- `NOTE_CHANGED:GW-LV-DECISION` `ui.feedback`: tidak berlaku (Perubahan C8 hanya berupa aturan bisnis evaluasi keputusan ('Cuti disetujui?') di sisi backend; komponen UI peninjauan dan status permintaan sudah menampilkan status dan catatan hasil keputusan.)
- `NOTE_CHANGED:GW-LV-DECISION` `db.data`: ditangani (S1, S4)
- `NOTE_CHANGED:GW-LV-DECISION` `test.rule`: ditangani (S16)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S8)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S12)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S18)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `state.transition`: ditangani (S4, S5)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `usecase.next`: ditangani (S6)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `test.flow`: ditangani (S15)

## Asumsi

- Karyawan dapat mencentang indikator atasan berhalangan langsung pada formulir pengajuan cuti (LeaveRequestForm).
- Jika atasan tidak berhalangan, pilihan peninjau pengganti diabaikan atau bernilai false.
- Data pilihan peninjau pengganti disimpan pada entitas permintaan cuti atau tabel relasi terkait untuk memfasilitasi peninjauan oleh Atasan Pengganti dan HRD.
- Penghapusan branch langsung dari 'Tinjau permintaan cuti' ke 'Catat cuti disetujui' (C3) merupakan refactoring diagram BPMN karena hasil tinjauan kini dialirkan terlebih dahulu ke titik penggabungan [R3] sebelum menuju keputusan 'Cuti disetujui?'.
- Penghapusan cabang langsung dari 'Tinjau permintaan cuti' ke 'Catat penolakan cuti' merupakan bagian dari perapihan routing menuju gateway merge R3 (GW-LV-DECISION) bersama cabang-cabang peninjau pengganti/HRD.
- Logika pencatatan penolakan dan endpoint penolakan yang sudah ada tetap dipertahankan untuk mengeksekusi keputusan tolak dari peninjau.
- Daftar atasan pengganti yang dapat dipilih diambil dari daftar pegawai dengan role 'manager'.
- Field atasan_berhalangan bernilai false secara default jika tidak dicentang oleh karyawan.
- Atasan pengganti dipilih oleh karyawan saat pengajuan (LV-001) dan disimpan dalam data permintaan cuti.
- Aksi persetujuan dan penolakan oleh atasan pengganti tetap menggunakan endpoint review yang ada (/approve dan /reject) dengan validasi tambahan terhadap identitas atasan pengganti.
- Pengguna dengan peran 'hrd' diidentifikasi melalui kolom role pada data karyawan.
- Jika cabang 'Tinjau oleh HRD' dipilih bersamaan dengan 'Tinjau sebagai atasan pengganti', sistem akan mengagregasi keputusan sesuai catatan gateway sebelum memutuskan status akhir cuti.
- Jika peninjau pengganti hanya satu (misalnya hanya Atasan Pengganti atau hanya HRD), satu keputusan dari peninjau tersebut langsung menentukan status akhir (Disetujui/Ditolak).
- Jika kedua peninjau dipilih dan salah satu menolak lebih awal, status permintaan dapat langsung menjadi Ditolak tanpa harus menunggu persetujuan dari pihak lainnya.
- Peran HRD disimpan sebagai nilai string 'hrd' pada kolom role di tabel employees sebagaimana nilai 'employee' dan 'manager'.
- Jika atasan tidak berhalangan (jalur default/Tidak), alur peninjauan langsung menuju exclusive merge GW-LV-HALANGAN-MERGE dan gateway keputusan akhir GW-LV-DECISION tanpa memerlukan status perantara tambahan bagi pengajuan tunggal oleh atasan utama.

## Risiko

- Apakah atasan pengganti dapat ditolak/divalidasi jika karyawan memilih manajer yang sama dengan atasannya sendiri?
- Bila kedua peninjau pengganti menolak, review_note final pada leave_requests akan menyimpan catatan penolak pertama atau catatan penolak terakhir?
- Apakah catatan penolakan dari satu peninjau pengganti langsung menutup proses dan membatalkan peninjauan yang belum diselesaikan oleh peninjau lain secara permanen, atau apakah peninjau lain masih diizinkan memberikan catatan?
- Jika backend mengizinkan multi-tahap peninjauan yang belum selesai, apakah kartu permintaan di LeaveReviewPanel tetap tampil dengan status peninjauan peninjau lain atau menghilang setelah peninjau pertama menyetujui? Perlu konfirmasi apakah UI perlu menampilkan status parsial dari tabel leave_substitute_reviews.
- Apakah jika kedua peninjau (atasan pengganti dan HRD) dipilih dan peninjau pertama menolak, peninjau kedua masih diperbolehkan memberikan keputusan atau pengajuan langsung otomatis terkunci sebagai REJECTED?
- Apakah pemohon cuti boleh membatalkan pengajuan yang berstatus SUBMITTED jika salah satu peninjau pengganti sudah memutuskan sebelum peninjau lainnya selesai?
- Bagaimana penanganan batas waktu (timeout) atau pembatalan jika salah satu dari peninjau pengganti (atasan pengganti atau HRD) tidak kunjung memberikan respon/keputusan peninjauan?
- Apakah karyawan pemohon diizinkan mengajukan pembatalan cuti saat salah satu cabang peninjau pengganti sudah menyetujui namun cabang lainnya masih menunggu keputusan?
- Jika pengajuan melibatkan dua peninjau (atasan pengganti dan HRD), race condition berpotensi terjadi saat kedua peninjau melakukan submit keputusan secara bersamaan jika locking pada level transaksi database tidak diterapkan dengan hati-hati.

## Dibuang oleh validator

- item: a style step cannot address this checklist item (`ui.choice`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestCombinations`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitWithSubstitutesAndReviewFlows`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubstituteAndHRDReviewEndpoints`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 18 calls · 207643 tokens · 151 s
