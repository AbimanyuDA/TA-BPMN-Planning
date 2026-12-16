# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 05:59 UTC

## Ringkasan

Rencana perubahan ini menambahkan fungsionalitas peninjau pengganti dan peninjauan oleh HRD ketika atasan berhalangan. Perubahan mencakup migrasi skema basis data baru, penyesuaian aturan domain dan use case untuk evaluasi keputusan bertingkat, serta penambahan antarmuka form pengajuan dan panel peninjauan untuk peran HRD.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-WAKIL-SPLIT`: New decision after an invisible stack task: when pilih_atasan_pengganti goes to "Tinjau sebagai atasan pengganti"; when pilih_hrd goes to "Tinjau oleh HRD".
- `REMOVE_BRANCH:LV-002>LV-003`: "Tinjau permintaan cuti" lost the outcome "Disetujui" leading to "Catat cuti disetujui".
- `REMOVE_BRANCH:LV-002>LV-004`: "Tinjau permintaan cuti" lost the outcome "Ditolak" leading to "Catat penolakan cuti".
- `ACTIVITY_ADDED:LV-032`: Added "Tinjau sebagai atasan pengganti" (Atasan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-033`: Added "Tinjau oleh HRD" (HRD) on a branch of a decision.
- `NOTE_CHANGED:GW-LV-DECISION`: New note on the decision "Cuti disetujui?": "Bila ditinjau peninjau pengganti, cuti disetujui hanya jika semua peninjau yang dipilih menyetujui. Satu penolakan cukup untuk menolak."
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION`: "Tinjau permintaan cuti" now leads to an invisible step between two gateways through an exclusive merge (XOR).

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana penggabungan keputusan dilakukan secara teknis pada DB jika kedua cabang (atasan pengganti dan HRD) berjalan paralel sebelum merge di R2/R3?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S1, S6, S7, S9 | S11 | S16, S17, S18 |
| Tinjau sebagai atasan pengganti · `ADD_DECISION` | - | S1, S6, S7, S9 | S10, S11 | S16, S18 |
| Tinjau sebagai atasan pengganti · `ACTIVITY_ADDED` | S2, S3 | S1, S4, S5, S7, S8, S9 | S10, S12, S15 | S17, S18 |
| Tinjau oleh HRD · `ACTIVITY_ADDED` | S2, S3 | S4, S5, S6, S7, S8, S9 | S10, S13, S15 | S17, S19 |
| Cuti disetujui? · `NOTE_CHANGED` | - | S4, S6, S7, S8 | - | S20 |
| HRD · `LANE_ADDED` | S2, S3 | - | S10, S14 | S21 |

## Langkah per lapisan

### Database

#### S2. Migrasi skema database untuk peninjau pengganti, peran HRD, dan pencatatan ulasan

**CREATE** `backend/migrations/000003_substitute_and_hrd_review.up.sql` · disimpulkan · 100%

Perbarui batasan check role pada tabel employees agar mencakup 'hrd'. Tambahkan kolom atasan_berhalangan, substitute_manager_id, dan require_hrd pada tabel leave_requests. Buat tabel leave_reviews dengan relasi foreign key ke leave_requests dan employees beserta batasan unik (request_id, reviewer_id). Tambahkan akun demo HRD e-maya.

**Alasan:** Sesuai C5, C6, dan C8, sistem membutuhkan penyimpanan informasi penunjukan peninjau pengganti dan peran HRD pada tabel leave_requests dan employees, serta tabel leave_reviews untuk menyimpan riwayat ulasan masing-masing peninjau.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN atasan_berhalangan BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees(id),
    ADD COLUMN require_hrd BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE leave_reviews (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests(id) ON DELETE CASCADE,
    reviewer_id TEXT NOT NULL REFERENCES employees(id),
    reviewer_role TEXT NOT NULL CHECK (reviewer_role IN ('substitute_manager', 'hrd')),
    decision TEXT NOT NULL CHECK (decision IN ('APPROVED', 'REJECTED')),
    note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_request_reviewer UNIQUE (request_id, reviewer_id)
);

INSERT INTO employees (id, name, role) VALUES ('e-maya', 'Maya HRD', 'hrd') ON CONFLICT (id) DO NOTHING;
```

**Kriteria penerimaan:**

- Migrasi 000003_substitute_and_hrd_review.up.sql dapat dijalankan tanpa error pada PostgreSQL.
- Role 'hrd' diizinkan masuk ke tabel employees.
- Tabel leave_requests memiliki kolom atasan_berhalangan, substitute_manager_id, dan require_hrd.
- Tabel leave_reviews terbentuk dengan constraint unique_request_reviewer.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S3. Migrasi rollback untuk peninjau pengganti dan peran HRD

**CREATE** `backend/migrations/000003_substitute_and_hrd_review.down.sql` · disimpulkan · 100%

Buat migrasi down untuk membatalkan perubahan migrasi 000003: hapus data pengguna demo HRD 'e-maya', hapus tabel leave_reviews, hapus kolom atasan_berhalangan, substitute_manager_id, require_hrd dari tabel leave_requests, dan kembalikan check constraint role pada employees ke ('employee', 'manager').

**Alasan:** Memastikan skema database dapat dikembalikan ke keadaan sebelum migrasi 000003 jika diperlukan rollback skema.

```sql
DELETE FROM employees WHERE id = 'e-maya';
DROP TABLE IF EXISTS leave_reviews;
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS atasan_berhalangan,
    DROP COLUMN IF EXISTS substitute_manager_id,
    DROP COLUMN IF EXISTS require_hrd;
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi down dapat dijalankan dan mengembalikan struktur tabel employees dan leave_requests ke kondisi migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S1. Perbarui Store.Create dan Store.scan untuk mendukung atribut peninjau pengganti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 100%

Perbarui query INSERT INTO leave_requests pada Store.Create untuk menyimpan field atasan_berhalangan, substitute_manager_id, dan require_hrd. Perbarui juga fungsi query dan pemindaian (scan) pada store.go agar membaca field-field tersebut saat mengambil entitas LeaveRequest.

**Alasan:** Data pengajuan dari karyawan dengan atasan berhalangan harus tersimpan ke database secara persisten bersama event LV-001 dalam satu transaksi.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, atasan_berhalangan, substitute_manager_id, require_hrd)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
			req.AtasanBerhalangan, req.SubstituteManagerID, req.RequireHRD,
		).Scan(&created.ID); err != nil {
			return err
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

- Store.Create berhasil menyimpan record baru dengan atasan_berhalangan, substitute_manager_id, dan require_hrd.
- Store.Request dan Store.Requests memetakan nilai field-field tersebut kembali ke domain.LeaveRequest.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:43-51` (exemplar)

#### S4. Tambahkan Store.SaveReview dan Store.GetReviews untuk mencatat review peninjau pengganti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · disimpulkan · 100%

Tambahkan method SaveReview(ctx context.Context, review domain.LeaveReview, trace string) error pada struct Store untuk menyimpan ulasan individual ke tabel leave_reviews dan mencatat jejak audit event (LV-032 / LV-033). Tambahkan method GetReviews(ctx context.Context, requestID string) ([]domain.LeaveReview, error) untuk membaca seluruh riwayat tinjauan pada suatu permintaan.

**Alasan:** Sesuai C7, keputusan final cuti bergantung pada agregasi seluruh ulasan peninjau pengganti. Data tinjauan parsial dari atasan pengganti dan HRD harus disimpan dan dapat dibaca kembali oleh usecase sebelum evaluasi keputusan final dilakukan.

```go
func (s Store) SaveReview(ctx context.Context, review domain.LeaveReview, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO leave_reviews (request_id, reviewer_id, reviewer_role, decision, note, created_at)
VALUES ($1, $2, $3, $4, $5, $6)`, review.RequestID, review.ReviewerID, review.ReviewerRole, review.Decision, review.Note, review.CreatedAt)
		if err != nil {
			return fmt.Errorf("save review: %w", err)
		}
		return event(ctx, tx, review.RequestID, review.ReviewerID, trace, string(review.Decision), review)
	})
}

func (s Store) GetReviews(ctx context.Context, requestID string) ([]domain.LeaveReview, error) {
	rows, err := s.Pool.Query(ctx, `SELECT request_id, reviewer_id, reviewer_role, decision, note, created_at FROM leave_reviews WHERE request_id::text = $1 ORDER BY created_at ASC`, requestID)
	if err != nil { return nil, err }
	defer rows.Close()
	var revs []domain.LeaveReview
	for rows.Next() {
		var r domain.LeaveReview
		if err := rows.Scan(&r.RequestID, &r.ReviewerID, &r.ReviewerRole, &r.Decision, &r.Note, &r.CreatedAt); err != nil { return nil, err }
		revs = append(revs, r)
	}
	return revs, nil
}
```

**Kriteria penerimaan:**

- Store.SaveReview berhasil menyimpan ulasan baru ke tabel leave_reviews dan menambahkan jejak event di leave_events dalam satu transaksi.
- Store.GetReviews mengembalikan array seluruh ulasan yang berkaitan dengan requestID.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S5. Kelola transisi status dokumen pada aktivitas peninjauan pengganti (LV-032 dan LV-033)

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 100%

Bergantung pada: S1, S2, S3, S4

Definisikan aturan transisi status dokumen untuk aktivitas peninjauan pengganti LV-032 dan LV-033: saat pengajuan masuk melalui cabang berhalangan, dokumen tetap berada pada status 'SUBMITTED' (menunggu penyelesaian seluruh peninjau yang ditugaskan). Selama belum semua peninjau menyetujui dan belum ada penolakan, dokumen bertahan di status 'SUBMITTED'. Dokumen bertransisi ke 'APPROVED' hanya jika semua peninjau yang dipilih telah memberikan persetujuan, atau bertransisi ke 'REJECTED' seketika salah satu peninjau menolak.

**Alasan:** Memenuhi checklist state.transition untuk aktivitas baru LV-032 dan LV-033: menetapkan status dokumen saat berada di cabang peninjauan pengganti dan HRD, serta mendefinisikan transisi keluar menuju status terminal APPROVED atau REJECTED.

```go
// State transitions for substitute/HRD review branches (LV-032 / LV-033):
// - Initial state: StatusSubmitted (waiting for assigned reviewers)
// - Intermediate state: StatusSubmitted (partial approval received, awaiting others)
// - Terminal state APPROVED: reached when ALL required reviewers approve
// - Terminal state REJECTED: reached immediately when ANY reviewer rejects
func EvaluateReviews(req LeaveRequest, reviews []LeaveReview) (Status, bool) {
	for _, rev := range reviews {
		if rev.Decision == DecisionReject {
			return StatusRejected, true
		}
	}
	needSub := req.SubstituteManagerID != nil && *req.SubstituteManagerID != ""
	needHRD := req.RequireHRD
	hasSub, hasHRD := false, false
	for _, rev := range reviews {
		if rev.Decision == DecisionApprove {
			if rev.ReviewerRole == "substitute_manager" { hasSub = true }
			if rev.ReviewerRole == "hrd" { hasHRD = true }
		}
	}
	if (!needSub || hasSub) && (!needHRD || hasHRD) {
		return StatusApproved, true
	}
	return StatusSubmitted, false
}
```

**Kriteria penerimaan:**

- EvaluateReviews mengembalikan StatusSubmitted dan bool false jika ulasan peninjau pengganti baru sebagian disetujui.
- EvaluateReviews mengembalikan StatusApproved dan bool true jika semua peninjau yang ditentukan telah menyetujui.
- EvaluateReviews mengembalikan StatusRejected dan bool true jika salah satu ulasan berisi penolakan.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S6. Perbarui entitas LeaveRequest, Role, dan validasi pengajuan peninjau pengganti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Menambahkan konstanta RoleHRD Role = "hrd", konstanta jejak TraceReviewSubstitute = "LV-032" dan TraceReviewHRD = "LV-033", serta field pada struct LeaveRequest (AtasanBerhalangan, SubstituteManagerID, RequireHRD). Menambahkan struct LeaveReview. Memperbarui NewRequest agar memvalidasi bahwa jika atasan berhalangan (AtasanBerhalangan == true), minimal salah satu peninjau pengganti harus dipilih (SubstituteManagerID != "" atau RequireHRD == true), dan jika SubstituteManagerID diisi maka tidak boleh sama dengan ID karyawan pemohon.

**Alasan:** Sesuai keputusan analis pada C1, C2, C6, dan model data yang didefinisikan pada migrasi skema tabel leave_requests dan leave_reviews.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit            = "LV-001"
	TraceReviewSubstitute  = "LV-032"
	TraceReviewHRD         = "LV-033"
	TraceApprove           = "LV-003"
	TraceReject            = "LV-004"
)

var (
	ErrInvalidSubstitute = errors.New("invalid substitute reviewer configuration")
)

type LeaveReview struct {
	RequestID    string    `json:"request_id"`
	ReviewerID   string    `json:"reviewer_id"`
	ReviewerRole string    `json:"reviewer_role"`
	Decision     Decision  `json:"decision"`
	Note         string    `json:"note"`
	CreatedAt    time.Time `json:"created_at"`
}
```

**Kriteria penerimaan:**

- RoleHRD bernilai 'hrd' terdefinisi di package domain.
- LeaveRequest memuat AtasanBerhalangan (bool), SubstituteManagerID (*string atau string), dan RequireHRD (bool).
- NewRequest menolak jika AtasanBerhalangan true namun tidak ada peninjau pengganti (tidak ada substitute_manager_id dan require_hrd false) dengan ErrInvalidSubstitute.
- NewRequest menolak jika SubstituteManagerID sama dengan ID karyawan pemohon.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S7. Perbarui application.Submit dan perbarui application.Review untuk menangani peninjau pengganti dan HRD

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Menambahkan field AtasanBerhalangan, SubstituteManagerID, dan RequireHRD ke dalam struct SubmitInput. Pada method Submit, mapping field-field ini ke domain.NewRequest. Pada method Review, validasi bahwa aktor berhak meninjau menggunakan domain request; simpan ulasan menggunakan Store.SaveReview, kemudian periksa daftar ulasan yang sudah ada untuk mengevaluasi apakah status akhir cuti sudah tercapai (Approved / Rejected) via domain.EvaluateReviews, lalu panggil Store.SaveDecision jika keputusan akhir telah terbentuk.

**Alasan:** Sesuai keputusan analis C1, C2, C5, C6, C7 untuk menerapkan logika orkestrasi di layer use case.

```go
type SubmitInput struct {
	StartDate           string  `json:"start_date"`
	EndDate             string  `json:"end_date"`
	Reason              string  `json:"reason"`
	AtasanBerhalangan   bool    `json:"atasan_berhalangan"`
	SubstituteManagerID *string `json:"substitute_manager_id"`
	RequireHRD          bool    `json:"require_hrd"`
}

// Pada Service.Review:
if !req.IsReviewerAuthorized(reviewer) {
	return domain.LeaveRequest{}, domain.ErrForbidden
}
review := domain.LeaveReview{
	RequestID: requestID, ReviewerID: reviewer.ID, Decision: decision, Note: note, CreatedAt: s.Now(),
	ReviewerRole: func() string { if reviewer.Role == domain.RoleHRD { return "hrd" }; return "substitute_manager" }(),
}
trace := domain.TraceReviewSubstitute
if reviewer.Role == domain.RoleHRD { trace = domain.TraceReviewHRD }
if err := s.Store.SaveReview(ctx, review, trace); err != nil { return domain.LeaveRequest{}, err }
// Evaluasi agregasi keputusan akhir jika selesai...
```

**Kriteria penerimaan:**

- SubmitInput menerima atasan_berhalangan, substitute_manager_id, dan require_hrd.
- Review mencatat review melalui Store.SaveReview dengan trace LV-032 atau LV-033.
- Jika seluruh reviewer selesai atau ada satu penolakan, status akhir diperbarui dan disimpan dengan Store.SaveDecision.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:75-92` (baseline)

#### S8. Perbarui Decide dan tambahkan evaluasi peninjauan bertingkat

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Menyesuaikan domain logic untuk memvalidasi hak peninjauan: jika AtasanBerhalangan false, peninjau harus RoleManager dan bukan diri sendiri; jika AtasanBerhalangan true, peninjau dapat berupa atasan pengganti (Reviewer.ID == req.SubstituteManagerID) atau HRD (Reviewer.Role == RoleHRD). Menambahkan fungsi evaluasi EvaluateReviews untuk memeriksa apakah keputusan akhir menjadi StatusApproved (semua peninjau yang ditugaskan telah menyetujui) atau StatusRejected (salah satu menolak).

**Alasan:** Sesuai aturan bisnis C5, C6, dan C7 yang menyatakan bahwa cuti disetujui hanya jika semua peninjau yang dipilih menyetujui, dan satu penolakan cukup untuk menolak.

```go
func (r LeaveRequest) IsReviewerAuthorized(reviewer Employee) bool {
	if !r.AtasanBerhalangan {
		return reviewer.Role == RoleManager && reviewer.ID != r.EmployeeID
	}
	if r.SubstituteManagerID != nil && *r.SubstituteManagerID == reviewer.ID {
		return true
	}
	if r.RequireHRD && reviewer.Role == RoleHRD {
		return true
	}
	return false
}

func EvaluateReviews(req LeaveRequest, reviews []LeaveReview) (Status, bool) {
	for _, rev := range reviews {
		if rev.Decision == DecisionReject {
			return StatusRejected, true
		}
	}
	needSub := req.SubstituteManagerID != nil && *req.SubstituteManagerID != ""
	needHRD := req.RequireHRD
	hasSub, hasHRD := false, false
	for _, rev := range reviews {
		if rev.Decision == DecisionApprove {
			if rev.ReviewerRole == "substitute_manager" { hasSub = true }
			if rev.ReviewerRole == "hrd" { hasHRD = true }
		}
	}
	if (!needSub || hasSub) && (!needHRD || hasHRD) {
		return StatusApproved, true
	}
	return StatusSubmitted, false
}
```

**Kriteria penerimaan:**

- Fungsi otorisasi peninjau memverifikasi kesesuaian antara peran/ID peninjau dengan konfigurasi pengajuan cuti.
- EvaluateReviews mengembalikan StatusRejected jika ada salah satu peninjau yang menolak.
- EvaluateReviews mengembalikan StatusApproved hanya jika semua peninjau yang diwajibkan telah menyetujui.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)
- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)

#### S9. Daftarkan endpoint review untuk HRD dan atasan pengganti serta sesuaikan penanganan error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 90%

Bergantung pada: S6, S7, S8

Menambahkan route POST /api/v1/leave-requests/{id}/hrd-review atau memastikan endpoint POST /api/v1/leave-requests/{id}/approve dan reject memfasilitasi peran HRD dan atasan pengganti dengan meneruskan actor ke Service.Review. Menambahkan pemetaan ErrInvalidSubstitute pada tabel failures dengan HTTP 400 Bad Request.

**Alasan:** Sesuai keputusan analis pada C1, C2, C5, dan C6 agar handler HTTP mampu menerima input peninjau pengganti dan memproses aksi review HRD.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)               // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve) // LV-002, LV-032, LV-033
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)   // LV-002, LV-032, LV-033
}

// Pada daftar failures:
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	// existing failures...
	{domain.ErrInvalidSubstitute, http.StatusBadRequest, problem{"INVALID_SUBSTITUTE", "Pilihan peninjau pengganti tidak valid."}},
}
```

**Kriteria penerimaan:**

- Handler mendaftarkan endpoint yang dapat dipanggil oleh atasan pengganti dan HRD.
- ErrInvalidSubstitute dipetakan ke HTTP status 400 Bad Request dengan kode masalah INVALID_SUBSTITUTE.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S10. Perbarui definisi tipe Role, LeaveRequest, LeaveRequestInput, dan tambahkan helper review HRD di frontend client

**MODIFY** `frontend/lib/api.ts` · `LeaveRequestInput` · disimpulkan · 95%

Bergantung pada: S6, S7, S8

Menambahkan 'hrd' ke union type Role. Menambahkan properti atasan_berhalangan, substitute_manager_id, dan require_hrd ke interface LeaveRequest dan LeaveRequestInput. Menambahkan fungsi helper reviewLeaveRequestByHRD atau memanfaatkan reviewLeaveRequest yang ada untuk aktor HRD.

**Alasan:** Sesuai keputusan analis C2, C5, C6, dan C8 untuk penyesuaian API client frontend terhadap peran HRD dan peninjau pengganti.

```tsx
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  atasan_berhalangan?: boolean;
  substitute_manager_id?: string | null;
  require_hrd?: boolean;
}

export interface LeaveReview {
  request_id: string;
  reviewer_id: string;
  reviewer_role: "substitute_manager" | "hrd";
  decision: "approve" | "reject";
  note: string;
  created_at: string;
}

export function reviewLeaveRequestByHRD(actorId: string, id: string, decision: "approve" | "reject", note: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/${decision}`, actorId, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}
```

**Kriteria penerimaan:**

- Role mencakup 'employee' | 'manager' | 'hrd'.
- LeaveRequestInput mencakup atasan_berhalangan, substitute_manager_id, dan require_hrd.
- Fungsi client API untuk submit dan review mendukung parameter peninjau pengganti dan HRD.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S11. Tambah opsi atasan berhalangan dan pemilihan peninjau pengganti pada form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10

Perbarui LeaveRequestForm untuk menyertakan checkbox 'Atasan sedang berhalangan'. Ketika dicentang, tampilkan pilihan peninjau pengganti: pilihan dropdown atasan pengganti (dari daftar manajer selain pemohon) dan/atau opsi review oleh HRD. Validasi sebelum submit bahwa minimal salah satu peninjau pengganti dipilih jika opsi berhalangan dicentang. Sertakan field atasan_berhalangan, substitute_manager_id, dan require_hrd dalam payload submitLeaveRequest.

**Alasan:** Sesuai keputusan C1 dan C2 pada BPMN di mana karyawan menandai saat mengajukan bila atasannya sedang berhalangan dan memilih peninjau pengganti (atasan pengganti, HRD, atau keduanya; minimal satu).

```tsx
  const [atasanBerhalangan, setAtasanBerhalangan] = useState(false);
  const [substituteManagerId, setSubstituteManagerId] = useState("");
  const [requireHrd, setRequireHrd] = useState(false);
  // Dalam submit:
  if (atasanBerhalangan && !substituteManagerId && !requireHrd) {
    setError("Pilih minimal satu peninjau pengganti (atasan pengganti atau HRD).");
    return;
  }
  await submitLeaveRequest(actorId, {
    startDate, endDate, reason,
    atasan_berhalangan: atasanBerhalangan,
    substitute_manager_id: atasanBerhalangan && substituteManagerId ? substituteManagerId : null,
    require_hrd: atasanBerhalangan ? requireHrd : false,
  });
```

**Kriteria penerimaan:**

- Checkbox 'Atasan sedang berhalangan' muncul di form pengajuan cuti.
- Ketika checkbox dicentang, form menampilkan pilihan atasan pengganti dan checkbox HRD.
- Jika dicentang namun tidak ada peninjau pengganti yang dipilih, pesan validasi muncul dan pengajuan dicegah.
- Payload submitLeaveRequest mengirimkan atasan_berhalangan, substitute_manager_id, dan require_hrd.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S12. Perbarui filter permintaan pada panel review manajer untuk mencakup atasan pengganti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10

Perbarui logika penyaringan permintaan pada LeaveReviewPanel agar menampilkan permintaan cuti yang menunggu persetujuan dari manajer langsung (bukan berhalangan) atau di mana pengguna bertindak sebagai atasan pengganti yang ditunjuk (substituteManagerId === actorId).

**Alasan:** Sesuai aktivitas C5 'Tinjau sebagai atasan pengganti', atasan yang dipilih sebagai peninjau pengganti harus melihat dan meninjau permintaan tersebut di panel review.

```tsx
  const waiting = requests.filter((r) => {
    if (r.status !== "SUBMITTED" || r.employeeId === actorId) return false;
    if (r.atasan_berhalangan) {
      return r.substitute_manager_id === actorId;
    }
    return true;
  });
```

**Kriteria penerimaan:**

- Manajer dapat melihat pengajuan cuti yang mendaulat dirinya sebagai substitute_manager_id.
- Pengajuan cuti yang menandai atasan berhalangan tidak muncul pada manajer yang bukan merupakan atasan pengganti yang dipilih.
- Atasan pengganti dapat melakukan persetujuan atau penolakan dengan catatan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S13. Buat komponen panel review cuti khusus peran HRD

**CREATE** `frontend/features/leave/leave-hrd-review-panel.tsx` · `LeaveHRDReviewPanel` · disimpulkan · 95%

Bergantung pada: S9, S10

Buat komponen LeaveHRDReviewPanel yang menyaring permintaan dengan status SUBMITTED dan require_hrd === true. Sediakan antarmuka untuk menyetujui atau menolak dengan catatan penolakan wajib, memanggil fungsi reviewLeaveRequestByHRD atau approve/reject yang sesuai.

**Alasan:** Mendukung penugasan C6 'Tinjau oleh HRD' bagi pengguna dengan lane/role HRD untuk memeriksa permohonan cuti yang membutuhkan persetujuan HRD.

```tsx
import { useState } from "react";
import { approveLeaveRequest, rejectLeaveRequest, LeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHRDReviewPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onDecided: (decided: LeaveRequest) => void;
}

export function LeaveHRDReviewPanel({ actorId, requests, onDecided }: LeaveHRDReviewPanelProps) {
  const waiting = requests.filter((r) => r.status === "SUBMITTED" && r.require_hrd);
  return (
    <section className="leave-card" aria-labelledby="leave-hrd-review-title">
      <h2 id="leave-hrd-review-title">Tinjauan HRD</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang memerlukan tinjauan HRD.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((req) => (
            <li key={req.id} className="leave-review__item">
              <p className="leave-review__who">{req.employeeName} · {req.days} hari</p>
              <p className="leave-muted">{formatRange(req.startDate, req.endDate)}</p>
              <p>{req.reason}</p>
              <button type="button" className="leave-button" onClick={() => approveLeaveRequest(actorId, req.id).then(onDecided)}>Setujui (HRD)</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- LeaveHRDReviewPanel berhasil me-render daftar permintaan cuti dengan status SUBMITTED dan require_hrd = true.
- HRD dapat menyetujui dan menolak permohonan cuti.
- Pemberian catatan penolakan divalidasi tidak boleh kosong saat menolak.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/lib/api.ts:68-70` (baseline)
- `frontend/lib/api.ts:73-78` (baseline)

#### S14. Perbarui LeaveWorkspace untuk mendukung navigasi dan panel peran HRD

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S10

Perbarui LeaveWorkspace agar mengenali aktor dengan peran 'hrd' (actor?.role === 'hrd'). Jika aktor adalah HRD, tampilkan LeaveHRDReviewPanel di samping daftar permohonan cuti (LeaveList). Sediakan pula daftar semua karyawan yang berperan manager ke LeaveRequestForm untuk pemilihan atasan pengganti.

**Alasan:** Sesuai penambahan lane C8 'HRD' pada BPMN dan instruksi analis untuk mendukung navigasi antarmuka pemilihan aktor serta perenderan workspace HRD.

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const isHRD = actor?.role === "hrd";
  const managers = employees.filter((e) => e.role === "manager");

  // Di dalam JSX leave-grid:
  {isHRD ? (
    <LeaveHRDReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
  ) : manager ? (
    <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
  ) : (
    <LeaveRequestForm actorId={actorId} managers={managers} onSubmitted={reload} />
  )}
```

**Kriteria penerimaan:**

- Dropdown 'Masuk sebagai' dapat memilih user dengan role HRD (misal: Maya HRD).
- Saat user HRD dipilih, tampilan menampilkan LeaveHRDReviewPanel.
- Saat user karyawan dipilih, form cuti menerima daftar manager untuk dipilih sebagai peninjau pengganti jika berhalangan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave.css:1-40` (baseline)

#### S15. Tambahkan gaya tata letak opsi peninjau pengganti dan elemen panel HRD

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S12, S13

Tambahkan aturan CSS untuk tata letak checkbox atasan berhalangan dan grup opsi peninjau pengganti (.leave-form__substitute) pada LeaveRequestForm agar konsisten dengan gaya desain form yang ada.

**Alasan:** Memastikan elemen input peninjau pengganti dan panel review baru tertata rapi sesuai token gaya dan desain sistem aplikasi.

```css
.leave-form__substitute {
  display: grid;
  gap: 8px;
  padding: 12px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  margin-top: 8px;
}

.leave-form__checkbox-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}
```

**Kriteria penerimaan:**

- Kotak pemilihan peninjau pengganti memiliki styling batas dan latar belakang yang serasi.
- Komponen form tersusun rapi baik di tampilan desktop maupun mobile.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S16. Uji validasi pembuatan pengajuan cuti dengan atasan berhalangan dan pemilihan peninjau pengganti

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 98%

Bergantung pada: S11

Menambahkan unit test pada domain/leave_request_test.go untuk memvalidasi pembentukan LeaveRequest saat atasan berhalangan (C1, C2). Uji mencakup: (1) Atasan berhalangan = false (default alur normal), (2) Atasan berhalangan = true dengan memilih atasan pengganti saja, (3) Atasan berhalangan = true dengan memilih HRD saja, (4) Atasan berhalangan = true dengan memilih keduanya (atasan pengganti dan HRD), (5) Penolakan ErrInvalidSubstitute jika atasan berhalangan = true tetapi tidak memilih pengganti sama sekali, dan (6) Penolakan jika karyawan pemohon menunjuk dirinya sendiri sebagai atasan pengganti.

**Alasan:** Mengimplementasikan checklist test.branches untuk C1 dan C2, memastikan aturan domain pembentukan permintaan cuti divalidasi pada seluruh kombinasi cabang gateway GW-LV-HALANGAN dan GW-LV-WAKIL-SPLIT.

```go
func TestNewRequestWithSubstituteSelection(t *testing.T) {
	subManagerID := "e-budi"
	selfID := rina.ID

	// Sukses: hanya atasan pengganti
	got, err := NewRequest(rina, day(17), day(19), "Acara", now, true, &subManagerID, false)
	if err != nil || !got.AtasanBerhalangan || got.SubstituteManagerID == nil || *got.SubstituteManagerID != "e-budi" {
		t.Fatalf("unexpected: %v, %+v", err, got)
	}

	// Sukses: hanya HRD
	got, err = NewRequest(rina, day(17), day(19), "Acara", now, true, nil, true)
	if err != nil || !got.RequireHRD {
		t.Fatalf("unexpected HRD branch: %v", err)
	}

	// Sukses: keduanya
	got, err = NewRequest(rina, day(17), day(19), "Acara", now, true, &subManagerID, true)
	if err != nil || !got.RequireHRD || *got.SubstituteManagerID != "e-budi" {
		t.Fatalf("unexpected both branch: %v", err)
	}

	// Gagal: berhalangan tapi tidak memilih peninjau
	_, err = NewRequest(rina, day(17), day(19), "Acara", now, true, nil, false)
	if !errors.Is(err, ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute, got %v", err)
	}

	// Gagal: memilih diri sendiri sebagai pengganti
	_, err = NewRequest(rina, day(17), day(19), "Acara", now, true, &selfID, false)
	if !errors.Is(err, ErrInvalidSubstitute) {
		t.Fatalf("want ErrInvalidSubstitute, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil (pass) jika NewRequest menerima kombinasi pengganti yang valid saat atasan berhalangan.
- Pengujian memastikan ErrInvalidSubstitute dikembalikan jika atasan berhalangan tanpa peninjau pengganti atau menunjuk diri sendiri.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S17. Uji alur service untuk pengajuan dan peninjauan oleh atasan pengganti serta HRD

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Menambahkan unit test pada application/service_test.go untuk: (1) Mengajukan cuti dengan AtasanBerhalangan = true, SubstituteManagerID = 'e-budi', RequireHRD = true dan memverifikasi log event LV-001 tercatat, (2) Memastikan Review oleh aktor atasan pengganti ('e-budi') merekam trace LV-032, (3) Memastikan Review oleh pengguna HRD ('e-maya') merekam trace LV-033, (4) Memverifikasi peninjau yang tidak berwenang (misal manajer lain yang tidak dipilih) ditolak dengan domain.ErrForbidden, dan (5) Memverifikasi bahwa setelah kedua peninjau menyetujui, status pengajuan menjadi StatusApproved dan trace LV-003 tercatat.

**Alasan:** Memenuhi checklist test.flow dan test.branches untuk perubahan C1, C5, dan C6 pada lapisan application service.

```go
func TestReviewSubstituteAndHRDFlow(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-maya"] = domain.Employee{ID: "e-maya", Name: "Maya", Role: domain.RoleHRD}
	svc := service(store)
	sub := "e-budi"

	created, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		AtasanBerhalangan: true, SubstituteManagerID: &sub, RequireHRD: true,
	})
	if err != nil {
		t.Fatalf("submit failed: %v", err)
	}

	// Review oleh yang tidak berwenang harus ditolak
	_, err = svc.Review(context.Background(), "e-dimas", created.ID, domain.DecisionApprove, "")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Atasan pengganti menyetujui (LV-032)
	_, err = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("substitute review failed: %v", err)
	}

	// HRD menyetujui (LV-033) dan menyelesaikan alur (LV-003)
	final, err := svc.Review(context.Background(), "e-maya", created.ID, domain.DecisionApprove, "")
	if err != nil || final.Status != domain.StatusApproved {
		t.Fatalf("hrd review failed: %v, status: %s", err, final.Status)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti saat atasan berhalangan berhasil tersimpan dengan metadata peninjau pengganti.
- Aktor di luar peninjau yang ditunjuk ditolak dengan ErrForbidden.
- Peninjauan oleh atasan pengganti dan HRD merekam jejak audit trace yang sesuai (LV-032 dan LV-033).
- Setelah persetujuan lengkap, status permohonan menjadi APPROVED.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S18. Uji interaksi formulir pengajuan saat opsi atasan berhalangan dipilih

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Menambahkan test case pada frontend/features/leave/leave-request-form.test.tsx untuk: (1) Menguji bahwa elemen pemilihan peninjau pengganti tampil saat checkbox 'Atasan sedang berhalangan' dicentang, (2) Memvalidasi pesan error di UI jika opsi berhalangan dicentang namun tidak ada peninjau pengganti yang dipilih saat tombol submit diklik, dan (3) Memverifikasi bahwa payload submitLeaveRequest menyertakan atasan_berhalangan, substitute_manager_id, dan require_hrd ketika form dikirimkan dengan benar.

**Alasan:** Memenuhi checklist test.branches dan test.ui untuk C1, C2, dan C5 pada komponen pengajuan cuti antarmuka pengguna.

```tsx
it("shows substitute options and validates mandatory selection when manager is away", async () => {
  const user = userEvent.setup();
  const managers = [{ id: "e-budi", name: "Budi", role: "manager" as const }];
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" managers={managers} onSubmitted={vi.fn()} />);

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara");
  await user.click(screen.getByLabelText(/Atasan sedang berhalangan/i));

  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu peninjau pengganti");
  expect(submit).not.toHaveBeenCalled();

  await user.click(screen.getByLabelText(/Tinjau oleh HRD/i));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    atasan_berhalangan: true,
    require_hrd: true,
  }));
});
```

**Kriteria penerimaan:**

- Checkbox atasan berhalangan menampilkan kontrol input peninjau pengganti.
- Form menolak pengiriman tanpa peninjau pengganti yang dipilih saat opsi berhalangan aktif.
- Fungsi submitLeaveRequest dipanggil dengan data peninjau pengganti yang dipilih.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S19. Buat unit test untuk komponen LeaveHRDReviewPanel

**CREATE** `frontend/features/leave/leave-hrd-review-panel.test.tsx` · disimpulkan · 96%

Bergantung pada: S15

Membuat file unit test baru frontend/features/leave/leave-hrd-review-panel.test.tsx untuk memverifikasi fungsionalitas panel tinjauan HRD (LV-033): (1) Memastikan hanya permintaan dengan status SUBMITTED dan require_hrd = true yang ditampilkan dalam daftar antarmuka, (2) Menguji klik tombol setujui memanggil API persetujuan dengan ID aktor HRD, dan (3) Menampilkan pesan kosong yang sesuai jika tidak ada permintaan yang membutuhkan tinjauan HRD.

**Alasan:** Memenuhi checklist test.ui untuk komponen baru LeaveHRDReviewPanel (C6) sesuai format pengujian panel peninjauan yang sudah ada.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRDReviewPanel } from "./leave-hrd-review-panel";

const baseHRDReq: api.LeaveRequest = {
  id: "r-hrd", employeeId: "e-rina", employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
  days: 3, reason: "Acara", status: "SUBMITTED", createdAt: "2026-11-10T09:00:00Z",
  require_hrd: true, atasan_berhalangan: true,
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRDReviewPanel", () => {
  it("renders only submitted requests requiring HRD review", () => {
    const normalReq = { ...baseHRDReq, id: "r-normal", require_hrd: false };
    render(<LeaveHRDReviewPanel actorId="e-maya" requests={[baseHRDReq, normalReq]} onDecided={vi.fn()} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    expect(screen.getByText("Rina · 3 hari")).toBeInTheDocument();
  });

  it("approves leave request as HRD", async () => {
    const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...baseHRDReq, status: "APPROVED" });
    const onDecided = vi.fn();
    render(<LeaveHRDReviewPanel actorId="e-maya" requests={[baseHRDReq]} onDecided={onDecided} />);
    await userEvent.click(screen.getByRole("button", { name: "Setujui (HRD)" }));
    expect(approve).toHaveBeenCalledWith("e-maya", "r-hrd");
    expect(onDecided).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveHRDReviewPanel hanya menampilkan permohonan cuti berstatus SUBMITTED yang memiliki flag require_hrd = true.
- Interaksi tombol persetujuan memanggil API review dengan identitas aktor HRD.
- Callback onDecided terpanggil setelah aksi peninjauan selesai.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S20. Uji aturan evaluasi persetujuan dan penolakan peninjau pengganti

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · disimpulkan · 98%

Bergantung pada: S6, S7, S8

Menambahkan unit test pada domain/leave_request_test.go untuk memvalidasi fungsi EvaluateReviews sesuai catatan C7: jika cuti melibatkan peninjau pengganti, status menjadi StatusApproved hanya jika semua peninjau yang ditugaskan memberikan persetujuan (DecisionApprove); sedangkan satu penolakan (DecisionReject) dari salah satu peninjau cukup untuk langsung menetapkan status StatusRejected. Uji juga kondisi ketika baru sebagian peninjau menyetujui, di mana status harus tetap StatusSubmitted.

**Alasan:** Memenuhi checklist test.rule untuk C7 guna memastikan aturan agregasi keputusan peninjauan pengganti (atasan pengganti dan HRD) teruji di sisi edge, persetujuan penuh, dan penolakan.

```go
func TestEvaluateReviewsRule(t *testing.T) {
	subManagerID := "e-budi"
	reqBoth := LeaveRequest{ID: "r1", AtasanBerhalangan: true, SubstituteManagerID: &subManagerID, RequireHRD: true, Status: StatusSubmitted}

	revSubApprove := LeaveReview{RequestID: "r1", ReviewerRole: "substitute_manager", Decision: DecisionApprove}
	revHRDApprove := LeaveReview{RequestID: "r1", ReviewerRole: "hrd", Decision: DecisionApprove}
	revSubReject := LeaveReview{RequestID: "r1", ReviewerRole: "substitute_manager", Decision: DecisionReject, Note: "Tidak bisa"}

	// Parsial: hanya atasan pengganti yang setuju, HRD belum
	status, decided := EvaluateReviews(reqBoth, []LeaveReview{revSubApprove})
	if decided || status != StatusSubmitted {
		t.Fatalf("want pending, got decided=%v status=%s", decided, status)
	}

	// Lengkap: keduanya menyetujui -> Approved
	status, decided = EvaluateReviews(reqBoth, []LeaveReview{revSubApprove, revHRDApprove})
	if !decided || status != StatusApproved {
		t.Fatalf("want Approved, got decided=%v status=%s", decided, status)
	}

	// Satu menolak -> Langsung Rejected
	status, decided = EvaluateReviews(reqBoth, []LeaveReview{revSubReject})
	if !decided || status != StatusRejected {
		t.Fatalf("want Rejected, got decided=%v status=%s", decided, status)
	}
}
```

**Kriteria penerimaan:**

- EvaluateReviews menghasilkan (StatusSubmitted, false) jika baru sebagian peninjau yang menyetujui.
- EvaluateReviews menghasilkan (StatusApproved, true) jika seluruh peninjau yang disyaratkan telah menyetujui.
- EvaluateReviews menghasilkan (StatusRejected, true) segera setelah salah satu peninjau menolak.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:54-65` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S21. Uji hak akses peran manajer dan atasan pengganti pada LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Menambahkan test case pada frontend/features/leave/leave-review-panel.test.tsx untuk memvalidasi batasan peran (authz): (1) Manajer utama hanya melihat permohonan biasa (bukan atasan berhalangan) atau permohonan di mana dirinya ditunjuk sebagai atasan pengganti (substitute_manager_id === actorId), (2) Permintaan di mana atasan berhalangan dan ditugaskan ke manajer pengganti lain tidak muncul di panel.

**Alasan:** Memenuhi checklist test.authz untuk memastikan pemisahan akses peran manajer dan peninjau pengganti pada komponen tinjauan.

```tsx
it("shows substitute requests only to the assigned substitute manager", () => {
  const reqAssignedToBudi: api.LeaveRequest = {
    ...base,
    id: "r-sub",
    atasan_berhalangan: true,
    substitute_manager_id: "e-budi",
  };
  const reqAssignedToOther: api.LeaveRequest = {
    ...base,
    id: "r-other",
    atasan_berhalangan: true,
    substitute_manager_id: "e-other-mgr",
  };

  render(<LeaveReviewPanel actorId="e-budi" requests={[reqAssignedToBudi, reqAssignedToOther]} onDecided={vi.fn()} />);

  const items = screen.getAllByRole("listitem");
  expect(items).toHaveLength(1);
});
```

**Kriteria penerimaan:**

- Permohonan dengan atasan berhalangan hanya muncul pada panel manajer yang ditunjuk sebagai substitute_manager_id.
- Permohonan untuk manajer pengganti lain tidak ditampilkan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `ui.decision`: ditangani (S11)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S6, S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S16, S17, S18)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S6)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `ui.outcome`: ditangani (S11)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S9, S10)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S16, S18)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Perubahan C3 hanya memindahkan routing keputusan 'Disetujui' dari LV-002 langsung ke LV-003 menjadi melalui gateway merge [R3] yang mengevaluasi hasil persetujuan (didukung oleh C9 dan C7). Opsi 'Setujui' pada antarmuka peninjau (LeaveReviewPanel) tetap ada dan tidak dihapus.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' (DecisionApprove) tidak ditolak atau dihapus dari API; atasan tetap mengirim keputusan persetujuan yang diteruskan ke evaluasi gateway gabungan.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Guard dan transisi keputusan 'Disetujui' tidak dihilangkan, melainkan digabungkan ke gateway keputusan terpadu [R3] (dikelola pada perubahan C7/C9).)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada data pada branch lama yang terdampak atau memerlukan migrasi tabel basis data terpisah untuk perubahan C3.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian fungsional untuk alur persetujuan tetap berlaku dan dicakup dalam konteks perubahan join/decision C7 dan C9.)
- `REMOVE_BRANCH:LV-002>LV-004` `ui.decision`: tidak berlaku (Perubahan C4 hanya merestrukturisasi alur BPMN di mana penolakan cuti tidak lagi dicatat langsung dari 'Tinjau permintaan cuti', melainkan melalui titik temu/keputusan terpadu 'Cuti disetujui?' ([R3]). Opsi untuk menolak cuti tetap ada bagi peninjau di antarmuka pengguna sehingga tidak ada tombol atau opsi penolakan yang dihapus dari UI.)
- `REMOVE_BRANCH:LV-002>LV-004` `api.decision`: tidak berlaku (Nilai keputusan penolakan (DecisionReject / endpoint reject) tetap valid dalam proses bisnis secara keseluruhan untuk menghasilkan status penolakan pada keputusan akhir [R3], sehingga API tidak menolak nilai keputusan ini.)
- `REMOVE_BRANCH:LV-002>LV-004` `state.guard`: tidak berlaku (Transisi status penolakan cuti masih digunakan dalam alur setelah merge [R3] menuju 'Catat penolakan cuti', dan penghapusan branch langsung ini ditangani oleh perancangan gateway/orstrasi baru (C7/C9).)
- `REMOVE_BRANCH:LV-002>LV-004` `db.migration`: tidak berlaku (Penghapusan branch langsung dari tugas LV-002 menuju 'Catat penolakan cuti' tidak mengubah struktur penyimpanan data atau migrasi data lama, karena status penolakan (REJECTED) dan riwayat tetap valid.)
- `REMOVE_BRANCH:LV-002>LV-004` `test.branches`: tidak berlaku (Branch penolakan tidak dihapus dari sistem pengajuan cuti secara keseluruhan (hanya dialihkan melalui merge [R3] pada perubahan C9), sehingga pengujian logika penolakan tetap dipertahankan.)
- `ACTIVITY_ADDED:LV-032` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-032` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-032` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-032` `api.client`: ditangani (S10)
- `ACTIVITY_ADDED:LV-032` `api.errors`: ditangani (S9)
- `ACTIVITY_ADDED:LV-032` `usecase.handler`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-032` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-032` `db.schema`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-032` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-032` `test.flow`: ditangani (S17)
- `ACTIVITY_ADDED:LV-032` `test.ui`: ditangani (S18)
- `ACTIVITY_ADDED:LV-033` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-033` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-033` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-033` `api.client`: ditangani (S10)
- `ACTIVITY_ADDED:LV-033` `api.errors`: ditangani (S9)
- `ACTIVITY_ADDED:LV-033` `usecase.handler`: ditangani (S6, S7, S8)
- `ACTIVITY_ADDED:LV-033` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-033` `db.schema`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-033` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-033` `test.flow`: ditangani (S17)
- `ACTIVITY_ADDED:LV-033` `test.ui`: ditangani (S19)
- `NOTE_CHANGED:GW-LV-DECISION` `usecase.rule`: ditangani (S7, S8)
- `NOTE_CHANGED:GW-LV-DECISION` `api.validation`: tidak berlaku (Perubahan C7 berfokus pada aturan evaluasi keputusan cuti di gateway GW-LV-DECISION (agregasi persetujuan/penolakan peninjau), endpoint review tetap menerima keputusan persetujuan/penolakan beserta catatan yang valid tanpa perubahan skema validasi request API.)
- `NOTE_CHANGED:GW-LV-DECISION` `ui.feedback`: tidak berlaku (Catatan perubahan hanya mengatur kondisi evaluasi keputusan pada gateway keputusan; penyajian status disetujui atau ditolak pada panel pengguna ditangani oleh tugas penampil keputusan yang sudah ada.)
- `NOTE_CHANGED:GW-LV-DECISION` `db.data`: ditangani (S4)
- `NOTE_CHANGED:GW-LV-DECISION` `test.rule`: ditangani (S20)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S10)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S14)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S21)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `state.transition`: tidak berlaku (Perubahan C9 hanya menghubungkan keluaran 'Tinjau permintaan cuti' ke exclusive merge (XOR) sebelum gateway keputusan cuti, di mana logika transisi status (SUBMITTED ke APPROVED/REJECTED) dan pencatatan keputusan tetap sama dan ditangani oleh domain/usecase yang sudah ada.)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `usecase.next`: tidak berlaku (Aliran dari 'Tinjau permintaan cuti' ke pencatatan keputusan langsung dievaluasi melalui use case Review yang sudah ada pada backend/internal/leave/application/service.go tanpa memerlukan logika perpindahan langkah use case tambahan tersendiri untuk gateway routing gabungan.)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `test.flow`: tidak berlaku (Alur peninjauan langsung dari atasan utama ke keputusan cuti telah diuji pada pengujian backend (service_test.go dan handler_test.go), dan penggabungan gateway routing ini tidak mengubah urutan eksekusi peninjauan langsung atasan yang ada pada baseline.)

## Asumsi

- Opsi 'Atasan berhalangan' dikirim sebagai nilai boolean dalam permintaan pengajuan cuti (submit) dari sisi frontend ke backend.
- Detail penanganan peninjau pengganti dan HRD diproses pada tiket perubahan C2, C5, dan C6 yang terkait.
- Gateway OR GW-LV-WAKIL-SPLIT dievaluasi berdasarkan input yang dikirim karyawan saat melakukan submit pengajuan cuti ketika kondisi atasan_berhalangan bernilai true.
- Penghapusan branch langsung dari LV-002 ke LV-003 merupakan bagian dari refaktorisasi BPMN agar alur peninjauan bergabung di [R3] sebelum menuju LV-003 atau LV-004.
- Penghapusan branch langsung C4 merupakan bagian dari refactoring routing BPMN menuju gateway penggabungan [R3] yang diatur bersamaan dengan perubahan C7 dan C9.
- Atasan pengganti dipilih oleh karyawan pada saat pengajuan dari daftar pengguna yang memiliki peran atasan/manager.
- Tindakan persetujuan atau penolakan oleh atasan pengganti menggunakan aksi approve/reject yang sama namun divalidasi terhadap identitas atasan pengganti yang ditunjuk.
- Pengguna dengan role 'hrd' diidentifikasi melalui data pegawai (employees) dengan kolom role='hrd'.
- Jika hanya satu peninjau pengganti yang dipilih (misal hanya atasan pengganti atau hanya HRD), satu keputusan persetujuan langsung memenuhi syarat semua peninjau menyetujui.
- Bila ada dua peninjau dan peninjau pertama menyetujui, permintaan cuti tetap berada dalam status menunggu review lanjutan hingga peninjau kedua memberikan keputusan.
- Peran pengguna dalam sistem disimpan pada kolom role di tabel employees dengan nilai string 'hrd'.
- Autentikasi pada demo aplikasi mengandalkan header X-Actor-Id yang memilih pengguna dari daftar karyawan.
- Jalur peninjauan standar oleh atasan langsung (ketika atasan tidak berhalangan) tetap menghasilkan pencatatan keputusan langsung ke status APPROVED atau REJECTED sesuai keputusan atasan tanpa menunggu peninjau lain.

## Risiko

- Apakah ada batas waktu (SLA/timeout) jika salah satu peninjau pengganti atau HRD tidak memberikan keputusan tinjauan?
- Jika karyawan memilih atasan pengganti dan HRD sekaligus, apakah urutan peninjauan antara atasan pengganti dan HRD harus berurutan atau boleh sepenuhnya paralel tanpa batasan urutan?
- Bagaimana bila salah satu peninjau pengganti belum memberikan keputusan dalam jangka waktu tertentu, apakah ada mekanisme kedaluwarsa atau eskalasi otomatis?
- Jika atasan pengganti dan HRD keduanya dipilih, belum ada indikator visual pada UI daftar permintaan yang menampilkan status parsial dari masing-masing peninjau sebelum keputusan final disetujui atau ditolak secara agregat.
- Evaluasi keputusan ganda (substitute manager dan HRD) harus memastikan penanganan konkurensi saat kedua peninjau melakukan aksi secara simultan

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`db.data`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::EvaluateReviews`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestWithSubstituteSelection`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestEvaluateReviewsRule`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestReviewSubstituteAndHRDFlow`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestFormSubstituteTests`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanelAuthorization`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 16 calls · 163799 tokens · 129 s
