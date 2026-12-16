# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 05:40 UTC

## Ringkasan

Rencana ini menambahkan alur atasan berhalangan dengan stack XOR-OR yang memungkinkan karyawan memilih peninjau pengganti: atasan pengganti, HRD, atau keduanya. Perubahan mencakup penambahan migrasi basis data untuk melacak review pengganti dan peran HRD, pembaruan domain model dan application service untuk validasi dan agregasi keputusan inklusif, penyesuaian handler HTTP dan API client, serta penyesuaian UI form pengajuan dan panel peninjauan cuti beserta pengujian komprehensif.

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

- **Perlu dikonfirmasi**: Apakah catatan penolakan dari HRD akan menggantikan atau digabungkan dengan catatan penolakan dari atasan pengganti jika keduanya meninjau?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S6, S7, S10, S11 | S14 | S18, S19, S20 |
| Tinjau sebagai atasan pengganti · `ADD_DECISION` | - | S6, S7, S10, S11 | S12, S14 | S18, S20 |
| Tinjau sebagai atasan pengganti · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S7, S8, S9, S10, S11 | S12, S13, S14, S15 | S18, S19, S20, S21 |
| Tinjau sebagai atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S9, S10, S11 | S13, S16, S17 | S20, S22 |
| Tinjau oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S8, S9, S10, S11 | S13, S16, S17 | S21, S22, S23 |
| Cuti disetujui? · `NOTE_CHANGED` | S1, S2 | S4, S9, S10, S11 | - | S24 |
| HRD · `LANE_ADDED` | S1, S2 | S10 | S12, S15 | S23 |

## Langkah per lapisan

### Database

#### S1. Migrasi skema untuk role HRD, flag atasan berhalangan, dan tinjauan pengganti

**CREATE** `backend/migrations/000003_substitute_reviewers.up.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Menambahkan enum 'hrd' pada CHECK constraint tabel employees, menyisipkan akun seed HRD demo ('e-siti'), menambahkan kolom atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id pada tabel leave_requests, serta membuat tabel substitute_reviews untuk melacak review dari atasan pengganti dan HRD.

**Alasan:** Sesuai perubahan C5, C6, C7, C8, dan C9, proses memerlukan pencatatan cabang tinjauan pengganti (atasan pengganti dan HRD) serta role HRD di database.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti HRD', 'hrd');

ALTER TABLE leave_requests
    ADD COLUMN atasan_berhalangan BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN pilih_atasan_pengganti BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN pilih_hrd BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees (id);

CREATE TABLE substitute_reviews (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    reviewer_role TEXT NOT NULL CHECK (reviewer_role IN ('substitute_manager', 'hrd')),
    reviewer_id TEXT REFERENCES employees (id),
    decision TEXT CHECK (decision IN ('APPROVED', 'REJECTED')),
    note TEXT NOT NULL DEFAULT '',
    decided_at TIMESTAMPTZ,
    UNIQUE (request_id, reviewer_role)
);
```

**Kriteria penerimaan:**

- Migrasi 000003_substitute_reviewers.up.sql berjalan tanpa error pada database PostgreSQL yang ada.
- Constraint role pada employees menerima nilai 'hrd'.
- Akun demo 'e-siti' tersimpan dengan role 'hrd'.
- Tabel leave_requests memiliki kolom atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id.
- Tabel substitute_reviews terbentuk dengan foreign key dan unique constraint yang sesuai.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Migrasi rollback untuk peninjau pengganti dan peran HRD

**CREATE** `backend/migrations/000003_substitute_reviewers.down.sql` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Menghapus tabel substitute_reviews, mencabut kolom peninjau pengganti pada leave_requests, menghapus data akun seed demo HRD, dan mengembalikan constraint role employees ke nilai semula.

**Alasan:** Setiap migrasi up harus memiliki padanan down yang bersih untuk mendukung rollback pengujian dan deployment.

```sql
DROP TABLE IF EXISTS substitute_reviews;
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS substitute_manager_id,
    DROP COLUMN IF EXISTS pilih_hrd,
    DROP COLUMN IF EXISTS pilih_atasan_pengganti,
    DROP COLUMN IF EXISTS atasan_berhalangan;
DELETE FROM employees WHERE id = 'e-siti';
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi mengembalikan skema ke versi 000002 tanpa meninggalkan relasi yatim atau error foreign key.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Simpan pilihan peninjau pengganti dan inisialisasi baris substitute_reviews pada Create

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Memperbarui query INSERT pada Store.Create untuk menyimpan nilai atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id. Jika atasan_berhalangan bernilai true, simpan entri pending di substitute_reviews untuk masing-masing cabang peninjau yang dipilih dalam transaksi database yang sama.

**Alasan:** Sesuai checklist state.record_chosen dan state.sync_chosen, cabang inklusif yang dipilih harus direkam saat pengajuan dibuat agar sistem tahu cabang mana yang harus menunggu sebelum merge R2/R3.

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
				if _, err := tx.Exec(ctx, `INSERT INTO substitute_reviews (request_id, reviewer_role) VALUES ($1, 'substitute_manager')`, created.ID); err != nil {
					return err
				}
			}
			if req.PilihHRD {
				if _, err := tx.Exec(ctx, `INSERT INTO substitute_reviews (request_id, reviewer_role) VALUES ($1, 'hrd')`, created.ID); err != nil {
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

- Permohonan baru tersimpan dengan atribut atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id.
- Jika atasan_berhalangan true, tabel substitute_reviews memuat satu baris untuk 'substitute_manager' jika pilih_atasan_pengganti true, dan/atau satu baris untuk 'hrd' jika pilih_hrd true.
- Event log pertama (LV-001) tersimpan dalam satu transaksi bersama data permohonan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Implementasikan SaveSubstituteReview untuk transisi peninjau pengganti dan agregasi keputusan akhir

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Menambahkan fungsi Store.SaveSubstituteReview untuk mencatat transisi status peninjauan dari aktivitas LV-032 (Atasan Pengganti) dan LV-033 (HRD). Fungsi ini menyimpan keputusan individu pada substitute_reviews, mencatat event trace (LV-032 atau LV-033), dan mengagregasi keputusan akhir: jika salah satu peninjau menolak, leave_requests langsung ditolak (REJECTED); jika semua peninjau yang terdaftar menyetujui, status leave_requests ditransisikan menjadi APPROVED; jika masih ada peninjau lain yang pending, status leave_requests tetap SUBMITTED (menunggu).

**Alasan:** Memenuhi aturan C6 dan C7 (state.transition tugas peninjauan LV-032 dan LV-033) serta aturan sinkronisasi inclusive merge R2/R3 dan keputusan C8 di mana permohonan berpindah status hanya saat keputusan individu diisi.

```go
func (s Store) SaveSubstituteReview(ctx context.Context, reqID string, role string, reviewerID string, decision string, note string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE substitute_reviews
SET reviewer_id = $3, decision = $4, note = $5, decided_at = NOW()
WHERE request_id::text = $1 AND reviewer_role = $2 AND decision IS NULL`, reqID, role, reviewerID, decision, note)
		if err != nil {
			return fmt.Errorf("save substitute review: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		rows, err := tx.Query(ctx, `SELECT decision FROM substitute_reviews WHERE request_id::text = $1`, reqID)
		if err != nil {
			return err
		}
		defer rows.Close()
		allApproved := true
		hasPending := false
		hasRejected := false
		for rows.Next() {
			var d *string
			if err := rows.Scan(&d); err != nil { return err }
			if d == nil { hasPending = true }
			else if *d == "REJECTED" { hasRejected = true; allApproved = false }
		}
		var newStatus domain.Status = domain.StatusSubmitted
		if hasRejected {
			newStatus = domain.StatusRejected
			_, err = tx.Exec(ctx, `UPDATE leave_requests SET status = 'REJECTED', reviewer_id = $2, review_note = $3, decided_at = NOW() WHERE id::text = $1 AND status = 'SUBMITTED'`, reqID, reviewerID, note)
		} else if !hasPending && allApproved {
			newStatus = domain.StatusApproved
			_, err = tx.Exec(ctx, `UPDATE leave_requests SET status = 'APPROVED', reviewer_id = $2, review_note = $3, decided_at = NOW() WHERE id::text = $1 AND status = 'SUBMITTED'`, reqID, reviewerID, note)
		}
		if err != nil { return err }
		var req domain.LeaveRequest
		req, err = scan(tx.QueryRow(ctx, selectRequest+` WHERE r.id::text = $1`, reqID))
		if err != nil { return err }
		return event(ctx, tx, reqID, reviewerID, trace, newStatus, req)
	})
}
```

**Kriteria penerimaan:**

- Keputusan peninjau (substitute_manager atau hrd) tercatat pada substitute_reviews beserta reviewer_id, catatan, dan waktu keputusan.
- Jika peninjau menolak, leave_requests langsung ditransisikan ke status REJECTED dan event tercatat.
- Jika peninjau menyetujui namun peninjau cabang lainnya belum memutuskan, status leave_requests tetap SUBMITTED.
- Jika semua peninjau yang terdaftar telah menyetujui, status leave_requests ditransisikan ke APPROVED dan event tercatat.
- Percobaan meninjau ulang row peninjauan yang sudah diputuskan mengembalikan domain.ErrConflict.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S5. Perbarui kueri selectRequest dan fungsi scan untuk memuat field peninjau pengganti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Memperbarui konstanta SQL selectRequest pada store.go agar menyertakan kolom r.atasan_berhalangan, r.pilih_atasan_pengganti, r.pilih_hrd, dan r.substitute_manager_id, serta memperbarui fungsi scan untuk memetakan kolom-kolom baru tersebut ke struct domain.LeaveRequest.

**Alasan:** Memastikan data peninjau pengganti yang disimpan pada leave_requests dapat dibaca kembali oleh fungsi Request dan Requests untuk evaluasi use case maupun tampilan pengguna.

```go
const selectRequest = `
SELECT r.id, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       r.reviewer_id, r.review_note, r.created_at, r.decided_at,
       r.atasan_berhalangan, r.pilih_atasan_pengganti, r.pilih_hrd, r.substitute_manager_id
FROM leave_requests r
JOIN employees e ON e.id = r.employee_id`

func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var req domain.LeaveRequest
	var decidedAt *time.Time
	var reviewerID, reviewNote *string
	err := row.Scan(
		&req.ID, &req.EmployeeID, &req.EmployeeName, &req.StartDate, &req.EndDate, &req.Days,
		&req.Reason, &req.Status, &reviewerID, &reviewNote, &req.CreatedAt, &decidedAt,
		&req.AtasanBerhalangan, &req.PilihAtasanPengganti, &req.PilihHRD, &req.SubstituteManagerID,
	)
	if reviewerID != nil { req.ReviewerID = *reviewerID }
	if reviewNote != nil { req.ReviewNote = *reviewNote }
	req.DecidedAt = decidedAt
	return req, err
}
```

**Kriteria penerimaan:**

- Fungsi Request dan Requests mengembalikan objek domain.LeaveRequest lengkap dengan nilai AtasanBerhalangan, PilihAtasanPengganti, PilihHRD, dan SubstituteManagerID.
- Nilai NULL pada substitute_manager_id dipetakan dengan aman tanpa runtime panic.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:43-51` (exemplar)

#### S6. Validasi aturan percabangan atasan berhalangan dan pilihan peninjau pengganti pada NewRequest

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

Memperbarui NewRequest agar menerima parameter atasanBerhalangan (bool), pilihPengganti (bool), pilihHRD (bool), dan substituteManagerID (*string). Memvalidasi aturan inclusive gateway: jika atasanBerhalangan true, minimal satu dari pilihPengganti atau pilihHRD wajib bernilai true; jika pilihPengganti true, substituteManagerID wajib diisi dan tidak boleh sama dengan employee.ID. Jika atasanBerhalangan false, flag pengganti di-reset atau dipastikan false.

**Alasan:** Mengimplementasikan aturan bisnis C1, C2, dan C5 untuk pencatatan dan validasi pemilihan peninjau saat pengajuan permohonan cuti.

```go
func NewRequest(employee Employee, start, end time.Time, reason string, atasanBerhalangan, pilihPengganti, pilihHRD bool, substituteManagerID *string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if end.Before(start) {
		return LeaveRequest{}, ErrInvalidDates
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return LeaveRequest{}, ErrTooLong
	}
	reason = strings.TrimSpace(reason)
	if reason == "" {
		return LeaveRequest{}, ErrReasonRequired
	}
	if len([]rune(reason)) > MaxReasonLength {
		return LeaveRequest{}, ErrReasonTooLong
	}
	if atasanBerhalangan {
		if !pilihPengganti && !pilihHRD {
			return LeaveRequest{}, ErrInvalidSubstitute
		}
		if pilihPengganti && (substituteManagerID == nil || *substituteManagerID == "" || *substituteManagerID == employee.ID) {
			return LeaveRequest{}, ErrInvalidSubstitute
		}
	} else {
		pilihPengganti = false
		pilihHRD = false
		substituteManagerID = nil
	}
	return LeaveRequest{
		EmployeeID:           employee.ID,
		EmployeeName:         employee.Name,
		StartDate:            start,
		EndDate:              end,
		Days:                 days,
		Reason:               reason,
		Status:               StatusSubmitted,
		CreatedAt:            now,
		AtasanBerhalangan:    atasanBerhalangan,
		PilihAtasanPengganti: pilihPengganti,
		PilihHRD:             pilihHRD,
		SubstituteManagerID:  substituteManagerID,
	}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menolak dengan ErrInvalidSubstitute jika atasanBerhalangan true tetapi pilihPengganti dan pilihHRD false
- NewRequest menolak jika pilihPengganti true tetapi substituteManagerID nil, string kosong, atau sama dengan employee.ID
- NewRequest berhasil menginisialisasi request dengan field AtasanBerhalangan, PilihAtasanPengganti, PilihHRD, dan SubstituteManagerID yang valid

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S7. Perbarui SubmitInput dan Service.Submit untuk memproses atasan berhalangan dan peninjau pengganti

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

Menambahkan field AtasanBerhalangan, PilihAtasanPengganti, PilihHRD, dan SubstituteManagerID pada struct SubmitInput di application service. Meneruskan field tersebut ke pemanggilan domain.NewRequest sebelum menyimpan entitas melalui s.Store.Create.

**Alasan:** Menghubungkan input pengajuan dari HTTP handler ke logika domain NewRequest dan penyimpanan database sesuai keputusan analis.

```go
type SubmitInput struct {
	StartDate            string  `json:"start_date"`
	EndDate              string  `json:"end_date"`
	Reason               string  `json:"reason"`
	AtasanBerhalangan    bool    `json:"atasan_berhalangan"`
	PilihAtasanPengganti bool    `json:"pilih_atasan_pengganti"`
	PilihHRD             bool    `json:"pilih_hrd"`
	SubstituteManagerID  *string `json:"substitute_manager_id"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil {
		return domain.LeaveRequest{}, ErrBadDate
	}
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.AtasanBerhalangan, in.PilihAtasanPengganti, in.PilihHRD, in.SubstituteManagerID, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

**Kriteria penerimaan:**

- SubmitInput menerima field atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id
- Service.Submit meneruskan seluruh parameter baru ke domain.NewRequest
- Pengajuan berhasil tersimpan di store dengan trace domain.TraceSubmit (LV-001)

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S8. Perbarui model domain, konstanta peran HRD, dan trace BPMN untuk peninjau pengganti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

Menambahkan konstanta RoleHRD ('hrd') pada tipe Role. Menambahkan trace task LV-032 ('LV-032') untuk tinjauan atasan pengganti dan trace task LV-033 ('LV-033') untuk tinjauan HRD. Menambahkan error domain ErrInvalidSubstitute untuk validasi konfigurasi peninjau pengganti dan ErrOpenSubstituteReviews untuk menolak finalisasi jika cabang peninjau masih terbuka. Memperbarui struct LeaveRequest dengan field AtasanBerhalangan, PilihAtasanPengganti, PilihHRD, dan SubstituteManagerID.

**Alasan:** Sesuai keputusan analis untuk C5 dan C7, domain model perlu mengenali peran HRD, task BPMN LV-032 dan LV-033, serta field pencatat percabangan peninjau pengganti.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit           = "LV-001"
	TraceApprove          = "LV-003"
	TraceReject           = "LV-004"
	TraceReviewSubstitute = "LV-032"
	TraceReviewHRD        = "LV-033"
)

var (
	ErrInvalidSubstitute    = errors.New("invalid substitute reviewer configuration")
	ErrOpenSubstituteReviews = errors.New("substitute reviews are still open")
)

type LeaveRequest struct {
	ID                   string
	EmployeeID           string
	EmployeeName         string
	StartDate            time.Time
	EndDate              time.Time
	days                 int
	Reason               string
	Status               Status
	CreatedAt            time.Time
	ReviewerID           string
	ReviewNote           string
	DecidedAt            *time.Time
	AtasanBerhalangan    bool
	PilihAtasanPengganti bool
	PilihHRD             bool
	SubstituteManagerID  *string
}
```

**Kriteria penerimaan:**

- Konstanta RoleHRD bernilai 'hrd'
- Konstanta TraceReviewSubstitute ('LV-032') dan TraceReviewHRD ('LV-033') terdefinisi
- Struct LeaveRequest memiliki field AtasanBerhalangan, PilihAtasanPengganti, PilihHRD, dan SubstituteManagerID
- Error ErrInvalidSubstitute dan ErrOpenSubstituteReviews terdefinisi

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S9. Perbarui Service.Review untuk penanganan branching peninjau pengganti, HRD, dan penjagaan join block

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

Menyesuaikan Service.Review: bila req.AtasanBerhalangan adalah false, jalankan alur reguler peninjauan atasan (domain.Decide dan Store.SaveDecision). Bila req.AtasanBerhalangan adalah true: tolak self-review jika req.EmployeeID == reviewer.ID, pastikan req.Status masih StatusSubmitted. Periksa otorisasi aktor: jika reviewer.Role adalah RoleManager, pastikan req.PilihAtasanPengganti aktif dan req.SubstituteManagerID == reviewer.ID (role 'substitute_manager', trace domain.TraceReviewSubstitute / LV-032); jika reviewer.Role adalah RoleHRD, pastikan req.PilihHRD aktif (role 'hrd', trace domain.TraceReviewHRD / LV-033); selain itu tolak dengan domain.ErrForbidden. Validasi bahwa penolakan wajib disertai catatan (ErrNoteRequired). Panggil Store.SaveSubstituteReview yang mengagregasi keputusan; langkah setelah blok inclusive (R2/R3) memastikan bahwa jika salah satu cabang masih pending/terbuka dan belum ada penolakan, status permohonan tetap menahan status SUBMITTED dan tidak berpindah ke disetujui sampai seluruh cabang selesai.

**Alasan:** Menerapkan aturan bisnis peninjauan oleh atasan pengganti dan HRD sesuai alur BPMN baru, menjaga join synchronization gateway [R2]/[R3], serta mengeksekusi penolakan jika peninjau tidak berwenang.

```go
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if !req.AtasanBerhalangan {
		decided, err := domain.Decide(req, reviewer, decision, note, s.Now())
		if err != nil { return domain.LeaveRequest{}, err }
		if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil { return domain.LeaveRequest{}, err }
		return decided, nil
	}
	if req.EmployeeID == reviewer.ID {
		return domain.LeaveRequest{}, domain.ErrSelfReview
	}
	if req.Status != domain.StatusSubmitted {
		return domain.LeaveRequest{}, domain.ErrNotPending
	}
	var roleName, trace string
	if reviewer.Role == domain.RoleManager {
		if !req.PilihAtasanPengganti || req.SubstituteManagerID == nil || *req.SubstituteManagerID != reviewer.ID {
			return domain.LeaveRequest{}, domain.ErrForbidden
		}
		roleName, trace = "substitute_manager", domain.TraceReviewSubstitute
	} else if reviewer.Role == domain.RoleHRD {
		if !req.PilihHRD {
			return domain.LeaveRequest{}, domain.ErrForbidden
		}
		roleName, trace = "hrd", domain.TraceReviewHRD
	} else {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if decision == domain.DecisionReject && strings.TrimSpace(note) == "" {
		return domain.LeaveRequest{}, domain.ErrNoteRequired
	}
	dbDecision := "APPROVED"
	if decision == domain.DecisionReject { dbDecision = "REJECTED" }
	if err := s.Store.SaveSubstituteReview(ctx, req.ID, roleName, reviewer.ID, dbDecision, strings.TrimSpace(note), trace); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Request(ctx, req.ID)
}
```

**Kriteria penerimaan:**

- Peninjauan dengan req.AtasanBerhalangan false tetap menggunakan domain.Decide dan Store.SaveDecision
- Peninjauan atasan pengganti divalidasi harus cocok dengan SubstituteManagerID dan tersimpan dengan trace domain.TraceReviewSubstitute (LV-032)
- Peninjauan HRD divalidasi harus memiliki role HRD dan req.PilihHRD aktif, tersimpan dengan trace domain.TraceReviewHRD (LV-033)
- Service.Review menolak jika reviewer bukan peninjau yang ditunjuk dengan domain.ErrForbidden
- Langkah setelah inclusive block menolak finalisasi APPROVED jika masih ada cabang peninjau terpilih yang berstatus pending

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S10. Perbarui pemetaan error HTTP handler untuk error peninjau pengganti

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `fail` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S6, S7, S8, S9

Menambahkan pemetaan domain.ErrInvalidSubstitute ke HTTP status 400 Bad Request dengan kode 'INVALID_SUBSTITUTE' dan pesan 'Pilihan peninjau pengganti tidak valid.' serta domain.ErrOpenSubstituteReviews ke HTTP status 409 Conflict dengan kode 'OPEN_SUBSTITUTE_REVIEWS' pada slice failures.

**Alasan:** Memastikan pesan kesalahan domain saat validasi form pengajuan dan review dipetakan ke kode status HTTP dan format error JSON problem yang konsisten.

```go
var failures = [...]struct {
	err     error
	status  int
	problem problem
}{
	{domain.ErrInvalidSubstitute, http.StatusBadRequest, problem{"INVALID_SUBSTITUTE", "Pilihan peninjau pengganti tidak valid."}},
	{domain.ErrOpenSubstituteReviews, http.StatusConflict, problem{"OPEN_SUBSTITUTE_REVIEWS", "Masih terdapat peninjau pengganti yang belum memutuskan."}},
	{domain.ErrInvalidDates, http.StatusBadRequest, problem{"INVALID_DATES", "Tanggal selesai tidak boleh sebelum tanggal mulai."}},
	{domain.ErrTooLong, http.StatusBadRequest, problem{"TOO_LONG", "Permintaan paling lama 30 hari."}},
	{domain.ErrReasonRequired, http.StatusBadRequest, problem{"REASON_REQUIRED", "Alasan wajib diisi."}},
	{domain.ErrReasonTooLong, http.StatusBadRequest, problem{"REASON_TOO_LONG", "Alasan terlalu panjang."}},
	{domain.ErrSelfReview, http.StatusBadRequest, problem{"SELF_REVIEW", "Atasan tidak boleh meninjau permintaannya sendiri."}},
	{domain.ErrNoteRequired, http.StatusBadRequest, problem{"NOTE_REQUIRED", "Penolakan wajib disertai catatan."}},
	{domain.ErrNotPending, http.StatusConflict, problem{"NOT_PENDING", "Permintaan sudah tidak menunggu tinjauan."}},
	{domain.ErrConflict, http.StatusConflict, problem{"CONFLICT", "Permintaan telah diputuskan oleh peninjau lain."}},
	{domain.ErrForbidden, http.StatusForbidden, problem{"FORBIDDEN", "Anda tidak berhak melakukan aksi ini."}},
}
```

**Kriteria penerimaan:**

- domain.ErrInvalidSubstitute menghasilkan respons HTTP 400 dengan error code 'INVALID_SUBSTITUTE'
- domain.ErrOpenSubstituteReviews menghasilkan respons HTTP 409 dengan error code 'OPEN_SUBSTITUTE_REVIEWS'
- Error lainnya tetap terpetakan sesuai baseline

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

#### S11. Dukung payload catatan review pada endpoint approve dan reject

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `review` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S6, S7, S8, S9

Memperbarui implementasi reviewInput dan parsing request body pada h.review sehingga endpoint approve dan reject dapat menerima catatan (note) opsional maupun wajib dari peninjau biasa, atasan pengganti, dan HRD.

**Alasan:** Memenuhi checklist api.endpoint dan api.decision pada adapter HTTP agar request peninjauan meneruskan note ke application service.

```go
type reviewInput struct {
	Note string `json:"note"`
}

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if r.Body != nil && r.ContentLength > 0 {
		if !decode(w, r, &in) {
			return
		}
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, in.Note)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/approve dapat menerima JSON body dengan field note opsional
- POST /api/v1/leave-requests/{id}/reject menerima JSON body dengan field note
- Panggilan diproses oleh Service.Review dengan actor(r) yang sesuai

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S12. Perbarui interface TypeScript LeaveRequestInput, LeaveRequest, dan Role

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S6, S7, S8, S9

Menambahkan 'hrd' pada tipe Role. Memperbarui interface LeaveRequestInput dan LeaveRequest dengan properti atasan_berhalangan (boolean), pilih_atasan_pengganti (boolean), pilih_hrd (boolean), dan substitute_manager_id (string | null).

**Alasan:** Menyelaraskan kontrak tipe data frontend client dengan schema backend dan model data baru.

```typescript
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  atasan_berhalangan?: boolean;
  pilih_atasan_pengganti?: boolean;
  pilih_hrd?: boolean;
  substitute_manager_id?: string | null;
}

export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: Status;
  created_at: string;
  reviewer_id?: string;
  review_note?: string;
  decided_at?: string;
  atasan_berhalangan?: boolean;
  pilih_atasan_pengganti?: boolean;
  pilih_hrd?: boolean;
  substitute_manager_id?: string | null;
}
```

**Kriteria penerimaan:**

- Type Role mencakup 'hrd'
- Interface LeaveRequestInput memiliki field opsional atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id
- Interface LeaveRequest memuat field informasi peninjau pengganti

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S13. Perbarui fungsi API client approve dan reject untuk mendukung peninjauan pengganti

**MODIFY** `frontend/lib/api.ts` · `approveLeaveRequest` · disimpulkan · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S6, S7, S8, S9

Memperbarui fungsi approveLeaveRequest untuk menerima parameter catatan opsional (note: string = '') dan mengirimkannya dalam body request POST, serta memastikan rejectLeaveRequest mengirimkan body dengan catatan penolakan. Kedua fungsi ini digunakan untuk tinjauan reguler (LV-002), atasan pengganti (LV-032), maupun HRD (LV-033).

**Alasan:** Menyediakan fungsi client frontend yang dibutuhkan oleh komponen UI peninjau pengganti dan HRD.

```typescript
/** LV-002, LV-032, LV-033: Menyetujui permintaan cuti */
export function approveLeaveRequest(actorId: string, id: string, note: string = ""): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}

/** LV-002, LV-032, LV-033: Menolak permintaan cuti */
export function rejectLeaveRequest(actorId: string, id: string, note: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/reject`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- approveLeaveRequest mengirimkan HTTP POST ke /api/v1/leave-requests/{id}/approve dengan header X-Actor-Id dan body JSON berisi note
- rejectLeaveRequest mengirimkan HTTP POST ke /api/v1/leave-requests/{id}/reject dengan body JSON berisi note
- Mengembalikan data bertipe LeaveRequest yang telah diperbarui

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S14. Tambah kontrol dan validasi atasan berhalangan serta pemilihan peninjau pengganti pada form pengajuan

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S10, S11, S12, S13

Perbarui komponen LeaveRequestForm agar menerima prop employees (daftar karyawan bertipe Employee[]). Tambahkan state lokal atasanBerhalangan (boolean), pilihPengganti (boolean), pilihHrd (boolean), dan substituteManagerId (string). Ketika atasan berhalangan dicentang (true), tampilkan grup pemilihan peninjau pengganti: checkbox 'Atasan Pengganti' (beserta dropdown pemilihan karyawan manajer) dan checkbox 'HRD'. Pada saat form di-submit, validasi aturan: jika atasan berhalangan aktif, minimal salah satu dari pilihPengganti atau pilihHrd harus dipilih. Jika pilihPengganti dipilih, substituteManagerId wajib dipilih dan tidak boleh bernilai sama dengan actorId. Kirimkan properti atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id ke payload submitLeaveRequest.

**Alasan:** Sesuai perubahan C1 (GW-LV-HALANGAN: Atasan berhalangan?), C2, dan C5 (GW-LV-WAKIL-SPLIT), pemohon perlu menandai apakah atasannya berhalangan dan memilih kombinasi peninjau pengganti (atasan pengganti, HRD, atau keduanya) dengan minimal satu terpilih.

```tsx
export function LeaveRequestForm({ actorId, employees = [], onSubmitted }: LeaveRequestFormProps) {
  const [atasanBerhalangan, setAtasanBerhalangan] = useState(false);
  const [pilihPengganti, setPilihPengganti] = useState(false);
  const [pilihHrd, setPilihHrd] = useState(false);
  const [substituteManagerId, setSubstituteManagerId] = useState("");

  // Pada submit():
  if (atasanBerhalangan) {
    if (!pilihPengganti && !pilihHrd) {
      setError("Pilih minimal satu peninjau pengganti (Atasan Pengganti atau HRD).");
      return;
    }
    if (pilihPengganti && (!substituteManagerId || substituteManagerId === actorId)) {
      setError("Pilih atasan pengganti yang valid.");
      return;
    }
  }
  const created = await submitLeaveRequest(actorId, {
    start_date: startDate,
    end_date: endDate,
    reason,
    atasan_berhalangan: atasanBerhalangan,
    pilih_atasan_pengganti: atasanBerhalangan ? pilihPengganti : false,
    pilih_hrd: atasanBerhalangan ? pilihHrd : false,
    substitute_manager_id: atasanBerhalangan && pilihPengganti ? substituteManagerId : null,
  });
```

**Kriteria penerimaan:**

- Mencentang checkbox 'Atasan berhalangan' menampilkan opsi peninjau Atasan Pengganti dan HRD.
- Validasi error muncul jika atasan berhalangan dicentang namun tidak ada peninjau yang dipilih saat form disubmit.
- Validasi error muncul jika Atasan Pengganti dipilih namun belum memilih manajer pengganti dari dropdown.
- Payload submitLeaveRequest memuat nilai atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id yang tepat.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S15. Dukung navigasi dan peran HRD serta teruskan daftar manajer ke form pengajuan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S10, S11, S12, S13

Perbarui LeaveWorkspace untuk mendukung peran baru HRD ('hrd'). Deteksi isReviewer menjadi true jika pengguna aktif memiliki role 'manager' atau 'hrd'. Filter daftar karyawan bertipe manajer (role === 'manager') dan teruskan sebagai prop employees ke komponen LeaveRequestForm. Teruskan objek karyawan lengkap aktor saat ini (actor) ke LeaveReviewPanel sehingga panel peninjauan dapat menentukan filter dan label berdasarkan peran pengguna yang masuk.

**Alasan:** Sesuai keputusan C9 (lane HRD baru) dan C5, pengguna dengan peran HRD harus dapat mengakses antarmuka peninjauan cuti dan form pengajuan harus menyediakan daftar kandidat manajer pengganti.

```tsx
const actor = employees.find((e) => e.id === actorId);
const isManager = actor?.role === "manager";
const isHrd = actor?.role === "hrd";
const isReviewer = isManager || isHrd;
const managers = employees.filter((e) => e.role === "manager");

return (
  <main className="leave-page">
    {/* ... header selektor akun ... */}
    <div className="leave-grid">
      <div>
        <LeaveRequestForm actorId={actorId} employees={managers} onSubmitted={reload} />
      </div>
      <div>
        {isReviewer && actor && (
          <LeaveReviewPanel actor={actor} requests={requests} onDecided={reload} />
        )}
        <LeaveList title="Permintaan cuti" requests={requests} showEmployee={isReviewer} />
      </div>
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Pengguna dengan peran 'hrd' pada selektor akun dapat melihat panel peninjauan (LeaveReviewPanel) dan kolom karyawan pada daftar cuti.
- Komponen LeaveRequestForm menerima daftar karyawan berjabatan manager.
- Komponen LeaveReviewPanel menerima prop actor lengkap dengan informasi role.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S16. Filter antrean peninjauan dan tampilkan status label peran untuk Atasan Pengganti dan HRD

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Bergantung pada: S10, S11, S13

Perbarui antarmuka LeaveReviewPanel agar menerima prop actor: Employee (bukan hanya actorId). Sesuaikan logika filter daftar permintaan cuti yang menunggu persetujuan (waiting): jika actor.role === 'hrd', tampilkan permintaan cuti berstatus 'SUBMITTED' yang memiliki r.atasan_berhalangan === true dan r.pilih_hrd === true. Jika actor.role === 'manager', tampilkan permintaan reguler (r.atasan_berhalangan === false) serta permintaan di mana r.pilih_atasan_pengganti === true dan r.substitute_manager_id === actor.id. Tampilkan label indikator peran review pada masing-masing item (misalnya 'Tinjau sebagai Atasan Pengganti' atau 'Tinjau oleh HRD'). Tetap cegah peninjauan diri sendiri (r.employee_id !== actor.id).

**Alasan:** Sesuai aktivitas baru C6 (LV-032: Tinjau sebagai atasan pengganti) dan C7 (LV-033: Tinjau oleh HRD), antrean persetujuan harus diarahkan kepada aktor peninjau yang berhak secara spesifik.

```tsx
export function LeaveReviewPanel({ actor, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => {
    if (r.status !== "SUBMITTED" || r.employee_id === actor.id) return false;
    if (actor.role === "hrd") {
      return Boolean(r.atasan_berhalangan && r.pilih_hrd);
    }
    if (actor.role === "manager") {
      if (!r.atasan_berhalangan) return true;
      return Boolean(r.pilih_atasan_pengganti && r.substitute_manager_id === actor.id);
    }
    return false;
  });

  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Menunggu keputusan Anda</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((req) => (
            <ReviewItem key={req.id} actor={actor} request={req} onDecided={onDecided} />
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Aktor HRD hanya melihat permohonan yang menandai atasan berhalangan dan memilih HRD.
- Aktor Manager melihat permohonan reguler dan permohonan yang menunjuk dirinya sebagai atasan pengganti.
- Karyawan tidak dapat meninjau permohonannya sendiri sekalipun ditunjuk sebagai peninjau pengganti.
- Terdapat indikator peran peninjauan yang membedakan peninjauan atasan pengganti dan HRD.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S17. Tambahkan gaya tampilan untuk layar tinjauan Atasan Pengganti dan HRD serta opsi form peninjau

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S16

Tambahkan aturan CSS baru pada leave.css untuk mendukung layar peninjauan Atasan Pengganti (LV-032) dan HRD (LV-033), serta opsi pemilihan peninjau pengganti pada form pengajuan cuti. Atur tampilan kontainer opsi peninjau (.leave-form__substitute, .leave-form__checkbox-group) dan badge indikator peran peninjau (.leave-badge--substitute, .leave-badge--hrd) dengan memanfaatkan CSS token warna dan layout yang sudah ada seperti var(--color-surface), var(--color-line), var(--color-pending-bg), var(--color-pending), var(--radius), dan var(--space).

**Alasan:** Memenuhi checklist style.screen untuk aktivitas baru LV-032 dan LV-033 agar tampilan antrean tinjauan atasan pengganti, tinjauan HRD, dan kontrol peninjau pengganti konsisten dengan desain sistem yang ada.

```css
.leave-form__substitute {
  margin-top: 12px;
  padding: 12px;
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  display: grid;
  gap: 8px;
}

.leave-form__checkbox-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.leave-badge--substitute {
  display: inline-block;
  padding: 2px 8px;
  font-size: 0.75rem;
  font-weight: 600;
  border-radius: var(--radius);
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-badge--hrd {
  display: inline-block;
  padding: 2px 8px;
  font-size: 0.75rem;
  font-weight: 600;
  border-radius: var(--radius);
  background: var(--color-approved-bg);
  color: var(--color-approved);
}
```

**Kriteria penerimaan:**

- Elemen kontainer opsi peninjau pengganti memiliki border, background surface, dan padding yang rapi.
- Badge indikator peran peninjau Atasan Pengganti dan HRD memiliki styling yang konsisten dan menggunakan token warna yang tepat.
- Komponen form dan panel review responsive pada berbagai ukuran viewport.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S18. Perbarui unit test NewRequest untuk validasi opsi atasan berhalangan dan peninjau pengganti

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S14, S15

Perbarui seluruh pemanggilan `NewRequest` yang ada di `leave_request_test.go` agar menyertakan parameter baru: `atasanBerhalangan`, `pilihPengganti`, `pilihHRD`, dan `substituteManagerID`. Tambahkan pengujian kasus kombinasi: pengajuan dengan atasan berhalangan berhasil jika memilih atasan pengganti saja, HRD saja, atau keduanya; serta gagal menghasilkan `ErrInvalidSubstitute` jika atasan berhalangan bernilai true namun tidak ada peninjau yang dipilih, atau jika memilih atasan pengganti tetapi ID manajer pengganti kosong atau bernilai sama dengan ID karyawan pemohon.

**Alasan:** Sesuai keputusan C2 dan C5 pada layer domain, model domain `NewRequest` mewajibkan karyawan memilih minimal satu peninjau pengganti (atasan pengganti atau HRD) bila atasan berhalangan dicentang.

```go
func TestNewRequestSubstituteReviewers(t *testing.T) {
	subManagerID := "e-budi"
	// Berhasil: atasan berhalangan dengan HRD dan Manager pengganti
	req, err := NewRequest(rina, day(17), day(19), "Acara", true, true, true, &subManagerID, now)
	if err != nil || !req.AtasanBerhalangan || !req.PilihAtasanPengganti || !req.PilihHRD {
		t.Fatalf("unexpected: %v, %+v", err, req)
	}

	// Edge case gagal: atasan berhalangan tanpa memilih peninjau
	_, err = NewRequest(rina, day(17), day(19), "Acara", true, false, false, nil, now)
	if !errors.Is(err, ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Semua pemanggilan NewRequest yang ada diperbarui dengan parameter peninjau pengganti default tanpa error.
- Pembuatan permintaan dengan atasan berhalangan dan pilihan atasan pengganti/HRD valid berhasil.
- Pembuatan permintaan dengan atasan berhalangan tanpa pilihan peninjau mengembalikan ErrInvalidSubstitute.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S19. Perbarui unit test Service.Submit untuk skenario atasan berhalangan dan backward compatibility

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S14, S15

Perbarui struct pemanggilan `SubmitInput` pada service_test.go agar kompatibel dengan penambahan field baru. Tambahkan test case untuk `Submit` dengan `AtasanBerhalangan: true` yang memilih peninjau pengganti dan memastikan request tersimpan dengan trace `LV-001` (TraceSubmit). Pastikan pengujian eksisting untuk default `AtasanBerhalangan: false` tetap berjalan normal.

**Alasan:** Sesuai keputusan C1 dan C5, `Service.Submit` menerima input baru untuk percabangan atasan berhalangan dan mencatat trace awal `LV-001`.

```go
func TestSubmitStoresRequestWithSubstituteReviewers(t *testing.T) {
	store := leavetest.NewStore()
	sub := "e-budi"
	in := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		AtasanBerhalangan: true, PilihAtasanPengganti: true, PilihHRD: true, SubstituteManagerID: &sub,
	}
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil || !got.AtasanBerhalangan || !got.PilihHRD {
		t.Fatalf("unexpected submit: %v, %+v", err, got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want LV-001, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengujian Service.Submit berhasil menyimpan data dengan atasan berhalangan dan peninjau pengganti.
- Trace yang dihasilkan tetap domain.TraceSubmit (LV-001).
- Pengujian lama dengan atasan tidak berhalangan tetap lolos.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)

#### S20. Perbarui pengujian LeaveRequestForm untuk kontrol atasan berhalangan dan peninjau pengganti

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S17

Perbarui pengujian pada `leave-request-form.test.tsx`. Tambahkan test case interaksi: mencentang checkbox 'Atasan berhalangan' memunculkan opsi pilihan peninjau pengganti (checkbox 'Atasan Pengganti' beserta dropdown manajer, dan checkbox 'HRD'). Uji validasi error di layar bila atasan berhalangan dicentang namun tidak ada peninjau yang dipilih, serta bila opsi atasan pengganti dicentang namun dropdown belum dipilih. Uji pengiriman data submitLeaveRequest lengkap dengan payload `atasan_berhalangan`, `pilih_atasan_pengganti`, `pilih_hrd`, dan `substitute_manager_id`.

**Alasan:** Memenuhi checklist pengujian cabang, UI, dan validasi form untuk perubahan C1, C2, C5, dan C6 pada antarmuka pengajuan cuti.

```tsx
it("shows substitute reviewer options and validates selection", async () => {
  render(<LeaveRequestForm actorId="e-rina" employees={[{ id: "e-budi", name: "Budi", role: "manager" }]} onSubmitted={vi.fn()} />);
  const berhalanganCheckbox = screen.getByLabelText(/atasan berhalangan/i);
  await userEvent.click(berhalanganCheckbox);
  expect(screen.getByLabelText(/atasan pengganti/i)).toBeInTheDocument();
  expect(screen.getByLabelText(/hrd/i)).toBeInTheDocument();

  // Submit tanpa memilih peninjau memunculkan error alert
  await userEvent.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent(/pilih minimal satu peninjau/i);
});
```

**Kriteria penerimaan:**

- Checkbox atasan berhalangan menampilkan opsi peninjau saat dicentang.
- Pesan error tampil di layar jika tidak ada peninjau yang dipilih saat submit.
- Payload submitLeaveRequest memuat nilai boolean dan id pengganti yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S21. Perbarui handler_test.go untuk endpoint submit baru dan peninjauan oleh HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S17

Perbarui payload pengujian `TestSubmitThenApprove` dan skenario `TestErrorsMapToStatusAndCode` pada `handler_test.go` untuk menangani field submit baru. Tambahkan test function `TestHRDReviewEndpoints` untuk menguji endpoint `/api/v1/leave-requests/{id}/approve` dan `/reject` ketika dipanggil oleh aktor HRD (`e-siti`), memastikan respon mengembalikan status HTTP 200 OK saat disetujui dan status 422 jika penolakan tanpa catatan.

**Alasan:** Sesuai keputusan C5 dan C7, handler HTTP harus diuji untuk kompatibilitas skema payload pengajuan baru dan alur review oleh pengguna HRD.

```go
func TestHRDReviewEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	h := server(store)
	subBody := `{"start_date":"2026-11-17","end_date":"2026-11-19","reason":"Acara","atasan_berhalangan":true,"pilih_hrd":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", subBody)
	if code != http.StatusCreated { t.Fatalf("submit: %d %v", code, body) }
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-siti", `{}`)
	if code != http.StatusOK { t.Fatalf("hrd approve: %d %v", code, body) }
}
```

**Kriteria penerimaan:**

- Permintaan submit cuti dengan atasan berhalangan melalui HTTP POST mengembalikan 201 Created.
- Endpoint review POST approve oleh user dengan role HRD mengembalikan status 200 OK.
- Endpoint review POST reject tanpa note mengembalikan status 422 NOTE_REQUIRED.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S22. Tambah pengujian Service.Review untuk Atasan Pengganti dan HRD

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S17

Tambahkan unit test `TestReviewBySubstituteReviewers` di `service_test.go`. Pastikan atasan pengganti yang ditunjuk dapat mereview dengan trace `LV-032` (TraceReviewSubstitute) dan menolak jika manajer yang mereview bukan manajer yang ditunjuk. Pastikan akun dengan peran HRD (`RoleHRD`) dapat mereview permohonan yang menandai `pilih_hrd` dengan trace `LV-033` (TraceReviewHRD), serta menolak jika akun HRD mereview permohonan yang tidak memilih HRD.

**Alasan:** Memverifikasi implementasi C6 (peninjauan atasan pengganti) dan C7 (peninjauan HRD) pada usecase layer serta pengecekan otorisasi masing-masing peninjau.

```go
func TestReviewBySubstituteReviewers(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti HRD", Role: domain.RoleHRD}
	svc := service(store)
	sub := "e-budi"
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Cuti",
		AtasanBerhalangan: true, PilihAtasanPengganti: true, PilihHRD: true, SubstituteManagerID: &sub,
	})

	// Review oleh atasan pengganti
	_, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("substitute manager review failed: %v", err)
	}

	// Review oleh HRD
	_, err = svc.Review(context.Background(), "e-siti", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("hrd review failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Atasan pengganti yang sah berhasil meninjau permohonan cuti pengganti.
- Pengguna selain atasan pengganti yang dipilih ditolak dengan ErrForbidden saat mencoba meninjau sebagai atasan pengganti.
- Pengguna dengan RoleHRD berhasil meninjau permohonan cuti dan mencatat trace LV-033.
- Pengguna HRD ditolak jika permohonan tidak menandai pilih_hrd.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S23. Perbarui LeaveReviewPanel test untuk hak akses dan visibilitas peran HRD

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S17

Perbarui komponen test pada `leave-review-panel.test.tsx` untuk mengakomodasi prop `actor` (object karyawan dengan properti role). Tambahkan skenario pengujian: ketika aktor adalah pengguna dengan role `hrd`, panel hanya menampilkan permohonan yang menandai `atasan_berhalangan: true` dan `pilih_hrd: true`. Pastikan pengguna HRD dapat melakukan aksi setujui / tolak yang memicu pemanggilan `approveLeaveRequest` / `rejectLeaveRequest` dengan benar.

**Alasan:** Memenuhi pengujian UI flow C7 dan otorisasi lane HRD C9 untuk memastikan hanya daftar permintaan yang ditujukan ke HRD yang dapat dilihat dan dieksekusi oleh HRD.

```tsx
it("shows only requests assigned to HRD when actor is HRD", async () => {
  const hrdActor: api.Employee = { id: "e-siti", name: "Siti", role: "hrd" };
  const reqRegular = { ...base, id: "r1", atasan_berhalangan: false };
  const reqHrd = { ...base, id: "r2", atasan_berhalangan: true, pilih_hrd: true };
  render(<LeaveReviewPanel actor={hrdActor} requests={[reqRegular, reqHrd]} onDecided={vi.fn()} />);

  expect(screen.getAllByRole("listitem")).toHaveLength(1);
  expect(screen.getByText(/Tinjau oleh HRD/i)).toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- Pengguna dengan role HRD hanya melihat permintaan dengan atasan_berhalangan = true dan pilih_hrd = true.
- Permintaan reguler tidak tampil pada daftar review HRD.
- Aksi setujui/tolak memanggil fungsi API review dengan actorId HRD.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S24. Uji agregasi keputusan peninjau pengganti pada Postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store_test.go` · disimpulkan · 100%

Bergantung pada: S10, S11

Tambahkan fungsi uji integrasi `TestSubstituteReviewAggregateDecision` di `store_test.go`. Uji aturan multi-peninjau dari catatan keputusan 'Cuti disetujui?': jika terdapat dua peninjau (atasan pengganti dan HRD), cuti hanya berubah menjadi APPROVED setelah kedua peninjau memberikan APPROVED. Bila salah satu peninjau memberikan REJECTED, status permohonan langsung berubah menjadi REJECTED.

**Alasan:** Memverifikasi aturan bisnis C8 bahwa bila ditinjau peninjau pengganti, persetujuan membutuhkan persetujuan seluruh peninjau terpilih, sedangkan satu penolakan langsung menolak permohonan.

```go
func TestSubstituteReviewAggregateDecision(t *testing.T) {
	pool := connect(t)
	ctx := context.Background()
	store := Store{Pool: pool}
	sub := "e-budi"
	req, _ := domain.NewRequest(rina, day(17), day(19), "Acara", true, true, true, &sub, now)
	created, _ := store.Create(ctx, req, domain.TraceSubmit)

	// Review pertama approve dari atasan pengganti: status tetap SUBMITTED karena menunggu HRD
	_ = store.SaveSubstituteReview(ctx, created.ID, "substitute_manager", "e-budi", "APPROVED", "ok", domain.TraceReviewSubstitute)
	l1, _ := store.Request(ctx, created.ID)
	if l1.Status != domain.StatusSubmitted { t.Fatalf("want SUBMITTED, got %s", l1.Status) }

	// Review kedua approve dari HRD: status berubah menjadi APPROVED
	_ = store.SaveSubstituteReview(ctx, created.ID, "hrd", "e-siti", "APPROVED", "ok", domain.TraceReviewHRD)
	l2, _ := store.Request(ctx, created.ID)
	if l2.Status != domain.StatusApproved { t.Fatalf("want APPROVED, got %s", l2.Status) }
}
```

**Kriteria penerimaan:**

- Permintaan tetap berstatus SUBMITTED jika masih ada peninjau pengganti yang belum memutuskan.
- Permintaan berubah menjadi APPROVED jika semua peninjau pengganti menyetujui.
- Permintaan berubah menjadi REJECTED jika salah satu peninjau menolak.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store_test.go:1-80` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `ui.decision`: ditangani (S14)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S11)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S6, S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S18, S19, S20)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S6)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `ui.outcome`: ditangani (S14)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S11, S12)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S18, S20)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Perubahan C3 hanya memindahkan routing alur BPMN dari 'Tinjau permintaan cuti' langsung ke 'Catat cuti disetujui' menjadi melewati join gateway R3/Cuti disetujui?. Opsi keputusan 'Setujui' bagi peninjau pada antarmuka pengguna tidak dihapus karena atasan tetap memberikan keputusan persetujuan.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan persetujuan ('approve' / domain.DecisionApprove) tidak ditolak oleh API karena atasan masih memiliki kewenangan menyetujui pengajuan cuti; perubahan alur hanya memodifikasi percabangan BPMN setelah peninjauan.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Guard transisi persetujuan dari 'Tinjau permintaan cuti' tidak dihapus melainkan dialihkan menuju simpul penggabungan R3 sebelum evaluasi gateway keputusan akhir, sehingga tidak ada guard status yang dimatikan.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak diperlukan migrasi data atau skema basis data untuk perubahan branch C3 karena status cuti dan data permohonan yang ada tetap valid dan kompatibel dengan alur baru.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Tidak ada pengujian branch yang perlu dihapus karena kasus pengujian keputusan persetujuan tetap berlaku dan dipertahankan dalam alur baru.)
- `REMOVE_BRANCH:LV-002>LV-004` `ui.decision`: tidak berlaku (Perubahan C4 mencerminkan restrukturisasi diagram di mana cabang langsung dari 'Tinjau permintaan cuti' ke 'Catat penolakan cuti' dipindahkan ke gateway gabungan R3 ('Cuti disetujui?'). Opsi tolak bagi peninjau pada UI tidak dihapus karena keputusan penolakan tetap ada dan dievaluasi pada gateway berikutnya.)
- `REMOVE_BRANCH:LV-002>LV-004` `api.decision`: tidak berlaku (Nilai keputusan tolak (reject) tidak dihapus atau ditolak oleh API karena opsi penolakan cuti masih sah di alur proses baru melalui gateway keputusan bersama.)
- `REMOVE_BRANCH:LV-002>LV-004` `state.guard`: tidak berlaku (Alur penolakan tetap ada pada model proses secara keseluruhan (melalui penggabungan R3 menuju 'Catat penolakan cuti'), sehingga guard dan transisi penolakan di use case/domain tetap dipertahankan.)
- `REMOVE_BRANCH:LV-002>LV-004` `db.migration`: tidak berlaku (Tidak ada data pada branch yang perlu dimigrasikan atau dihapus karena status REJECTED dan pencatatan penolakan tetap menjadi outcome resmi dari proses cuti.)
- `REMOVE_BRANCH:LV-002>LV-004` `test.branches`: tidak berlaku (Tidak ada pengujian branch penolakan yang perlu dihapus untuk perubahan C4 karena skenario penolakan cuti masih berlaku di alur keputusan akhir.)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.record_chosen`: ditangani (S1, S3, S5, S8)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.sync_chosen`: ditangani (S3, S4, S8)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.choose`: ditangani (S6, S7, S8)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.after_block`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.choice`: ditangani (S11, S12)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `ui.choice`: ditangani (S14, S15)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.client`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.combinations`: ditangani (S18, S20)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.ui`: ditangani (S20)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.existing`: ditangani (S19, S21)
- `ACTIVITY_ADDED:LV-032` `ui.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-032` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-032` `api.endpoint`: ditangani (S11, S13)
- `ACTIVITY_ADDED:LV-032` `api.client`: ditangani (S13)
- `ACTIVITY_ADDED:LV-032` `api.errors`: ditangani (S10)
- `ACTIVITY_ADDED:LV-032` `usecase.handler`: ditangani (S9)
- `ACTIVITY_ADDED:LV-032` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-032` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-032` `ui.status_label`: ditangani (S16)
- `ACTIVITY_ADDED:LV-032` `test.flow`: ditangani (S22)
- `ACTIVITY_ADDED:LV-032` `test.ui`: ditangani (S20)
- `ACTIVITY_ADDED:LV-033` `ui.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-033` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-033` `api.endpoint`: ditangani (S11, S13)
- `ACTIVITY_ADDED:LV-033` `api.client`: ditangani (S13)
- `ACTIVITY_ADDED:LV-033` `api.errors`: ditangani (S10)
- `ACTIVITY_ADDED:LV-033` `usecase.handler`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-033` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-033` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-033` `ui.status_label`: ditangani (S16)
- `ACTIVITY_ADDED:LV-033` `test.flow`: ditangani (S21, S22, S23)
- `ACTIVITY_ADDED:LV-033` `test.ui`: ditangani (S23)
- `NOTE_CHANGED:GW-LV-DECISION` `usecase.rule`: ditangani (S9)
- `NOTE_CHANGED:GW-LV-DECISION` `api.validation`: ditangani (S10)
- `NOTE_CHANGED:GW-LV-DECISION` `ui.feedback`: tidak berlaku (Perubahan C8 berfokus pada catatan aturan evaluasi gateway keputusan (GW-LV-DECISION) di sisi domain/backend; perubahan antarmuka untuk masing-masing peran peninjau ditangani pada perubahan activity terkait (C6, C7).)
- `NOTE_CHANGED:GW-LV-DECISION` `db.data`: ditangani (S1, S4)
- `NOTE_CHANGED:GW-LV-DECISION` `test.rule`: ditangani (S24)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S12)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S15)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S23)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `state.transition`: tidak berlaku (Perubahan C10 hanya mendefinisikan penyambungan jalur (exclusive merge/routing) dari task LV-002 'Tinjau permintaan cuti' menuju gateway penggabungan rute sebelum evaluasi keputusan cuti ('Cuti disetujui?'). Alur transisi status pada domain dari status SUBMITTED menjadi APPROVED atau REJECTED setelah ditinjau oleh atasan tetap sama dan sudah ditangani pada implementasi Decide dan Review.)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `usecase.next`: tidak berlaku (Langkah LV-002 saat diselesaikan langsung mengarahkan alur ke evaluasi keputusan yang sudah dijalankan oleh usecase Service.Review melalui pemanggilan Decide serta SaveDecision, sehingga tidak memerlukan perubahan logika usecase untuk perutean internal BPMN ini.)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `test.flow`: tidak berlaku (Alur pengujian peninjauan oleh atasan langsung dan pencatatan keputusan (approve/reject) sudah diuji secara menyeluruh di unit/integration test yang ada (seperti service_test.go dan handler_test.go), dan perutean merge tidak mengubah urutan eksekusi tugas peninjauan LV-002.)

## Asumsi

- Field flag `atasan_berhalangan` dikirimkan bersama payload pengajuan cuti awal oleh karyawan.
- Bila atasan tidak berhalangan (`atasan_berhalangan == false`), permintaan cuti akan diproses melalui peninjauan atasan langsung standar seperti pada baseline.
- Identitas atasan pengganti yang spesifik dipilih dari daftar pengguna ber-role manager atau ditentukan saat pengajuan form.
- Branch keputusan langsung dari LV-002 ke LV-003 dialihkan ke gateway keputusan bersama (R3) melalui implementasi join yang ditangani pada perubahan C10.
- Penghapusan branch langsung dari 'Tinjau permintaan cuti' ke 'Catat penolakan cuti' adalah konsekuensi dari perutean ulang keluaran peninjauan ke join/gateway evaluasi bersama R3 (C10), bukan penghapusan kemampuan penolakan cuti.
- Jika opsi 'atasan berhalangan' bernilai false/tidak dipilih, proses berjalan seperti alur awal langsung menuju LV-002 'Tinjau permintaan cuti'.
- Atasan pengganti memiliki role manager atau atasan yang sah dalam sistem.
- Data atasan pengganti yang dipilih karyawan disimpan pada data permintaan cuti saat pengajuan.
- Pengguna dengan peran HRD diidentifikasi melalui kolom role bernilai 'hrd' pada tabel employees.
- Data pemilihan peninjau pengganti (apakah menyertakan HRD atau atasan pengganti) disimpan saat pengajuan cuti diajukan (LV-001).
- Jika peninjau pengganti hanya satu pihak (misal hanya HRD atau hanya atasan pengganti), keputusannya langsung menjadi keputusan akhir permintaan cuti.
- Role HRD disimpan dalam kolom role pada tabel employees dengan identifier 'hrd'.
- Pengguna dengan peran HRD memiliki antarmuka tinjauan yang serupa dengan manajer tetapi difilter untuk permohonan yang dialihkan ke HRD.
- Perubahan C10 merupakan penataan gateway/perutean graf BPMN (exclusive merge sebelum evaluasi keputusan) dan penanganan spesifik untuk peninjau pengganti/HRD ditangani oleh perubahan terkait (C1-C8).

## Risiko

- Jika kedua peninjau pengganti (atasan pengganti dan HRD) memberikan penolakan dengan catatan yang berbeda pada waktu yang hampir bersamaan, perlu ditentukan di BPMN catatan peninjau mana yang menjadi review_note utama pada data permintaan cuti akhir.
- Bagaimana perilaku sistem jika peninjau pertama menyetujui, namun peninjau kedua belum memberikan keputusan dalam jangka waktu lama? Apakah ada mekanisme pembatalan atau eskalasi batas waktu peninjauan pengganti pada BPMN?
- Apakah peninjau yang sudah memberikan persetujuan diperbolehkan mengubah keputusannya menjadi tolak sebelum peninjau lainnya memutuskan?
- Bagaimana UI menginformasikan pemohon jika permohonan sudah disetujui sebagian (misal HRD sudah menyetujui namun atasan pengganti belum memutuskan) belum diatur secara spesifik pada BPMN, sehingga UI saat ini mempertahankan status SUBMITTED ('Menunggu') hingga keputusan final tercapai.
- Jika kedua peninjau (atasan pengganti dan HRD) melakukan submit peninjauan secara bersamaan (konkurensi tinggi), transaksi database berbasis serializable/locking pada SaveSubstituteReview perlu dipastikan tidak mengalami dead-lock pada substitute_reviews dan leave_requests.
- Jika peninjau pengganti telah memutuskan setuju namun peninjau kedua belum memberikan review, status permintaan di database tetap SUBMITTED. Pemohon atau peninjau lain yang membuka permintaan harus memahami bahwa status cuti masih menunggu kelengkapan review seluruh peninjau pengganti terpilih.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.Create`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveSubstituteReview`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::selectRequest`)
- item: a db step cannot address this checklist item (`db.data`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestReviewBySubstituteReviewers`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHRDReviewEndpoints`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store_test.go::TestSubstituteReviewAggregateDecision`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 19 calls · 239228 tokens · 196 s
