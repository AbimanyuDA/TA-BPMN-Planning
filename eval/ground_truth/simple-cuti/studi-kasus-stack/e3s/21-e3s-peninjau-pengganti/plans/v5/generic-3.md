# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 05:57 UTC

## Ringkasan

Rencana ini menambahkan alur peninjauan pengganti ketika atasan berhalangan, yang mencakup penunjukan atasan pengganti dan/atau reviu oleh HRD (peran baru). Perubahan mencakup migrasi database untuk tabel reviu pengganti dan peran HRD, pembaruan domain model serta application service untuk evaluasi persetujuan gabungan, penambahan endpoint HTTP HRD, serta penyesuaian formulir pengajuan dan panel reviu di frontend.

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

- **Perlu dikonfirmasi**: Bagaimana mekanisme penggabungan keputusan jika pemohon memilih kedua peninjau (atasan pengganti dan HRD) secara bersamaan: apakah status perantara baru diperlukan di database untuk menyimpan status persetujuan parsial?
- **Perlu dikonfirmasi**: Apakah semua pengguna berpenanda peran HRD berhak meninjau setiap pengajuan yang memilih opsi HRD, atau apakah peninjau HRD harus ditunjuk secara spesifik oleh karyawan saat pengajuan?
- **Perlu dikonfirmasi**: Jika salah satu peninjau pengganti telah menolak pengajuan, apakah peninjau pengganti lainnya masih perlu memberikan tinjauan atau pengajuan langsung otomatis ditutup dengan status Ditolak?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5, S6 | S7, S8 | S12, S13, S14 |
| Tinjau sebagai atasan pengganti · `ADD_DECISION` | - | S4, S5, S6 | S7, S8 | S12, S14 |
| Tinjau sebagai atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S9, S11 | S15, S16 |
| Tinjau oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S11 | S15, S16, S17 |
| Cuti disetujui? · `NOTE_CHANGED` | S1, S2 | S3, S4, S5, S6 | S9 | S18 |
| HRD · `LANE_ADDED` | S1, S2 | - | S7, S10 | S16 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema database untuk mendukung peran HRD, atasan pengganti, dan reviu pengganti

**CREATE** `backend/migrations/000003_substitute_review_support.up.sql` · disimpulkan · 95%

Menambahkan opsi peran 'hrd' pada batasan tabel employees beserta seed data demo karyawan HRD; menambahkan kolom atasan_berhalangan, substitute_approver_id, require_hrd_review pada tabel leave_requests; serta membuat tabel leave_substitute_reviews untuk mencatat keputusan review dan catatan dari masing-masing peninjau pengganti (atasan pengganti atau HRD).

**Alasan:** Sesuai dengan perubahan C5, C6, C7, dan C8 serta analisis arsitektur, sistem memerlukan perluasan batasan role HRD (E11), penandaan alur berhalangan dan atasan pengganti (E12), serta pencatatan independen reviu pengganti agar evaluasi konsensus persetujuan semua pihak dapat dilakukan.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti', 'hrd') ON CONFLICT (id) DO NOTHING;

ALTER TABLE leave_requests
    ADD COLUMN atasan_berhalangan BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_approver_id TEXT REFERENCES employees (id),
    ADD COLUMN require_hrd_review BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE leave_substitute_reviews (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    reviewer_id TEXT NOT NULL REFERENCES employees (id),
    role_type TEXT NOT NULL CHECK (role_type IN ('manager', 'hrd')),
    decision TEXT NOT NULL CHECK (decision IN ('setujui', 'tolak')),
    review_note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT uq_leave_substitute_reviews UNIQUE (request_id, reviewer_id),
    CHECK (decision <> 'tolak' OR review_note <> '')
);

CREATE INDEX leave_substitute_reviews_req_idx ON leave_substitute_reviews (request_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_substitute_review_support.up.sql berhasil dieksekusi tanpa galat pada database postgres.
- Role 'hrd' diterima sebagai nilai kolom role di tabel employees.
- Kolom atasan_berhalangan, substitute_approver_id, dan require_hrd_review terbentuk pada tabel leave_requests.
- Tabel leave_substitute_reviews berhasil dibuat dengan foreign key ke leave_requests dan employees serta unique constraint per request dan reviewer.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk dukungan peninjau pengganti dan peran HRD

**CREATE** `backend/migrations/000003_substitute_review_support.down.sql` · disimpulkan · 95%

Menghapus tabel leave_substitute_reviews, mengembalikan kolom di tabel leave_requests, menghapus demo data karyawan HRD, dan mengembalikan batasan peran employees ke ('employee', 'manager').

**Alasan:** Setiap file migrasi PostgreSQL up wajib memiliki migrasi down terkait untuk menjaga kemampuan rollback skema database.

```sql
DROP TABLE IF EXISTS leave_substitute_reviews;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS require_hrd_review,
    DROP COLUMN IF EXISTS substitute_approver_id,
    DROP COLUMN IF EXISTS atasan_berhalangan;

DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan dan menghapus tabel leave_substitute_reviews serta kolom tambahan pada leave_requests tanpa galat.
- Batasan check role pada employees kembali ke 'employee' dan 'manager'.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Store PostgreSQL untuk menangani data pengajuan berhalangan dan pencatatan reviu pengganti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Modifikasi fungsi Create untuk menyertakan atasan_berhalangan, substitute_approver_id, dan require_hrd_review. Tambahkan method SaveSubstituteReview untuk mencatat reviu peninjau pengganti dan mengevaluasi status akhir (APPROVED bila seluruh peninjau yang ditunjuk menyetujui, atau REJECTED bila ada satu penolakan) dalam satu transaksi database.

**Alasan:** Sesuai aturan bisnis C7, satu penolakan dari peninjau pengganti langsung menolak permintaan cuti, sedangkan persetujuan membutuhkan persetujuan seluruh peninjau pengganti yang dipilih (atasan pengganti dan/atau HRD). Store harus memfasilitasi pencatatan per review dan update status permintaan.

```go
func (s Store) SaveSubstituteReview(ctx context.Context, review domain.SubstituteReview, trace string) (domain.LeaveRequest, error) {
	var updated domain.LeaveRequest
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO leave_substitute_reviews (request_id, reviewer_id, role_type, decision, review_note, created_at)
VALUES ($1, $2, $3, $4, $5, $6)`,
			review.RequestID, review.ReviewerID, review.RoleType, review.Decision, review.ReviewNote, review.CreatedAt)
		if err != nil {
			return fmt.Errorf("insert substitute review: %w", err)
		}
		// Logika evaluasi status berdasarkan C7 dan update leave_requests status bila sudah selesai
		return nil
	})
	return updated, err
}
```

**Kriteria penerimaan:**

- Store.Create berhasil menyimpan atribut atasan_berhalangan, substitute_approver_id, dan require_hrd_review saat pengajuan cuti dibuat.
- Store.SaveSubstituteReview berhasil menyimpan catatan reviu ke tabel leave_substitute_reviews.
- Jika peninjau menolak, status permintaan cuti pada leave_requests diperbarui menjadi REJECTED dengan review_note yang sesuai.
- Jika semua peninjau yang diwajibkan telah menyetujui, status permintaan cuti diperbarui menjadi APPROVED.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Perbarui entitas domain LeaveRequest, validasi opsi peninjau pengganti, dan konstanta HRD

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3

Tambahkan RoleHRD ('hrd') pada definisi peran. Tambahkan field AtasanBerhalangan (bool), SubstituteApproverID (*string), dan RequireHRDReview (bool) pada struct LeaveRequest. Buat struct SubstituteReview untuk menampung keputusan peninjau pengganti. Tambahkan konstanta TraceSubstituteReview = 'LV-032' dan TraceHRDReview = 'LV-033', serta error domain ErrInvalidSubstitute, ErrUnauthorizedReviewer, dan ErrReviewAlreadySubmitted. Modifikasi fungsi NewRequest untuk memvalidasi: bila AtasanBerhalangan true, minimal salah satu dari SubstituteApproverID (tidak nil/tidak kosong) atau RequireHRDReview (true) harus dipilih (inclusive gateway C2); bila AtasanBerhalangan false, peninjau pengganti tidak boleh diisi.

**Alasan:** Sesuai alur BPMN baru, pengajuan dapat memilih cabang 'Atasan berhalangan?' (C1) dan memilih peninjau pengganti minimal satu (C2). Peninjauan juga dapat dilakukan oleh pengguna berrole HRD (C6) serta menghasilkan evaluasi parsial/jamak (C7).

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
	TraceSubstituteReview = "LV-032"
	TraceHRDReview        = "LV-033"
)

var (
	ErrInvalidSubstitute      = errors.New("invalid substitute reviewer configuration")
	ErrUnauthorizedReviewer   = errors.New("reviewer is not authorized for this request")
	ErrReviewAlreadySubmitted = errors.New("review already submitted by this reviewer")
)

type SubstituteReview struct {
	RequestID  string
	ReviewerID string
	RoleType   Role
	Decision   Decision
	ReviewNote string
	CreatedAt  time.Time
}

func NewRequest(employee Employee, start, end time.Time, reason string, berhalangan bool, substituteID *string, requireHRD bool, now time.Time) (LeaveRequest, error) {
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
	if berhalangan {
		hasSub := substituteID != nil && strings.TrimSpace(*substituteID) != ""
		if !hasSub && !requireHRD {
			return LeaveRequest{}, ErrInvalidSubstitute
		}
	} else if substituteID != nil || requireHRD {
		return LeaveRequest{}, ErrInvalidSubstitute
	}
	return LeaveRequest{
		EmployeeID:           employee.ID,
		EmployeeName:         employee.Name,
		StartDate:            start,
		EndDate:              end,
		Days:                 days,
		Reason:               reason,
		Status:               StatusSubmitted,
		AtasanBerhalangan:    berhalangan,
		SubstituteApproverID: substituteID,
		RequireHRDReview:     requireHRD,
		CreatedAt:            now,
	}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan ErrInvalidSubstitute jika atasan_berhalangan true tetapi atasan pengganti dan HRD tidak dipilih
- NewRequest berhasil membuat LeaveRequest dengan status SUBMITTED saat konfigurasi peninjau pengganti valid
- Konstanta RoleHRD ('hrd') dan jejak audit LV-032 serta LV-033 terdefinisi

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Perbarui Application Service untuk pengajuan peninjau pengganti dan peninjauan oleh HRD serta Atasan Pengganti

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3

Perbarui SubmitInput pada layer application dengan menambahkan AtasanBerhalangan (bool), SubstituteApproverID (*string), dan RequireHRDReview (bool). Sesuaikan method Submit untuk meneruskan nilai tersebut ke domain.NewRequest. Perbarui method Review: bila pengajuan memiliki AtasanBerhalangan true, pastikan aktor peninjau merupakan substitute_approver_id yang sah dan simpan reviu via SaveSubstituteReview dengan trace TraceSubstituteReview (LV-032). Tambahkan method ReviewByHRD untuk task LV-033: validasi bahwa aktor memiliki RoleHRD dan permintaan memiliki RequireHRDReview true, lalu simpan keputusan dengan SaveSubstituteReview menggunakan trace TraceHRDReview (LV-033).

**Alasan:** Menangani proses orkestrasional use case untuk cabang pengajuan berhalangan (C1, C2), peninjauan atasan pengganti (C5), peninjauan HRD (C6), dan evaluasi multi-reviu (C7).

```go
type SubmitInput struct {
	StartDate            string  `json:"start_date"`
	EndDate              string  `json:"end_date"`
	Reason               string  `json:"reason"`
	AtasanBerhalangan    bool    `json:"atasan_berhalangan"`
	SubstituteApproverID *string `json:"substitute_approver_id"`
	RequireHRDReview     bool    `json:"require_hrd_review"`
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
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.AtasanBerhalangan, in.SubstituteApproverID, in.RequireHRDReview, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}

func (s Service) ReviewByHRD(ctx context.Context, actorID, requestID string, decision domain.Decision, note string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if reviewer.Role != domain.RoleHRD {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if !req.RequireHRDReview {
		return domain.LeaveRequest{}, domain.ErrUnauthorizedReviewer
	}
	review := domain.SubstituteReview{
		RequestID: requestID, ReviewerID: reviewer.ID, RoleType: domain.RoleHRD,
		Decision: decision, ReviewNote: strings.TrimSpace(note), CreatedAt: s.Now(),
	}
	return s.Store.SaveSubstituteReview(ctx, review, domain.TraceHRDReview)
}
```

**Kriteria penerimaan:**

- Submit menyimpan pengajuan dengan nilai atasan_berhalangan, substitute_approver_id, dan require_hrd_review yang sesuai
- Review menolak atasan yang bukan atasan pengganti yang ditugaskan jika atasan_berhalangan bernilai true
- ReviewByHRD menolak pengguna non-HRD dengan ErrForbidden dan memproses reviu untuk permintaan yang membutuhkan review HRD

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Perbarui HTTP handler untuk rute reviu HRD dan pemetaan error peninjauan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 100%

Bergantung pada: S4, S5

Daftarkan rute POST /api/v1/leave-requests/{id}/review-hrd di mux. Daftarkan method handler reviewHRD untuk mengonsumsi JSON payload dengan decision ('setujui' | 'tolak') dan note. Hubungkan error domain baru ke tabel kegagalan (failures): ErrInvalidSubstitute -> 422 Unprocessable Entity (INVALID_SUBSTITUTE), ErrUnauthorizedReviewer -> 403 Forbidden (FORBIDDEN), ErrReviewAlreadySubmitted -> 409 Conflict (ALREADY_REVIEWED). Pastikan endpoint peninjauan existing (approve dan reject) dapat memicu peninjauan atasan pengganti.

**Alasan:** Menyediakan endpoint RESTful bagi task LV-033 (HRD) dan merespons status code serta kode error terstruktur untuk validasi branching dan hak otorisasi peninjau.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/review-hrd", h.reviewHRD)
}

func (h Handler) reviewHRD(w http.ResponseWriter, r *http.Request) {
	var in struct {
		Decision string `json:"decision"`
		Note     string `json:"note"`
	}
	if !decode(w, r, &in) {
		return
	}
	if in.Decision != "setujui" && in.Decision != "tolak" {
		respond(w, http.StatusUnprocessableEntity, problem{"INVALID_DECISION", "Keputusan tidak valid."})
		return
	}
	if in.Decision == "tolak" && strings.TrimSpace(in.Note) == "" {
		respond(w, http.StatusUnprocessableEntity, problem{"NOTE_REQUIRED", "Penolakan wajib disertai catatan."})
		return
	}
	res, err := h.Service.ReviewByHRD(r.Context(), actor(r), r.PathValue("id"), domain.Decision(in.Decision), in.Note)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/review-hrd terdaftar dan mengembalikan HTTP 200 saat berhasil ditinjau oleh HRD
- POST /api/v1/leave-requests/{id}/review-hrd mengembalikan HTTP 422 jika keputusan 'tolak' tidak memiliki catatan
- Failures mapping mengembalikan HTTP 422 untuk ErrInvalidSubstitute, HTTP 403 untuk ErrUnauthorizedReviewer, dan HTTP 409 untuk ErrReviewAlreadySubmitted

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui tipe data client frontend dan fungsi pemanggilan API untuk peninjau pengganti serta HRD

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Bergantung pada: S4, S5

Perbarui tipe Role pada frontend/lib/api.ts untuk menyertakan 'hrd'. Tambahkan properti atasan_berhalangan, substitute_approver_id, dan require_hrd_review pada LeaveRequestInput dan tipe LeaveRequest. Buat fungsi reviewLeaveRequestAsSubstitute (LV-032) yang memanfaatkan endpoint approve/reject existing namun didedikasikan secara eksplisit untuk peninjauan atasan pengganti. Buat fungsi reviewLeaveRequestByHRD (LV-033) untuk memanggil POST /api/v1/leave-requests/{id}/review-hrd dengan parameter actorId, requestId, decision, dan note.

**Alasan:** Menyediakan kontrak antarmuka TypeScript client yang lengkap untuk konsumsi komponen UI form dan review panel, mencakup LV-032 (atasan pengganti) dan LV-033 (HRD).

```typescript
export type Role = 'employee' | 'manager' | 'hrd';

export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  atasan_berhalangan?: boolean;
  substitute_approver_id?: string | null;
  require_hrd_review?: boolean;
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
  atasan_berhalangan?: boolean;
  substitute_approver_id?: string | null;
  require_hrd_review?: boolean;
  reviewerId?: string | null;
  reviewNote?: string;
  createdAt: string;
  decidedAt?: string | null;
}

/** LV-032 Tinjau sebagai atasan pengganti */
export function reviewLeaveRequestAsSubstitute(
  actorId: string,
  requestId: string,
  decision: 'setujui' | 'tolak',
  note: string = ''
): Promise<LeaveRequest> {
  const path = decision === 'setujui' ? `/leave-requests/${requestId}/approve` : `/leave-requests/${requestId}/reject`;
  return api<LeaveRequest>(path, actorId, {
    method: 'POST',
    body: JSON.stringify({ note }),
  });
}

/** LV-033 Tinjau oleh HRD */
export function reviewLeaveRequestByHRD(
  actorId: string,
  requestId: string,
  decision: 'setujui' | 'tolak',
  note: string = ''
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/review-hrd`, actorId, {
    method: 'POST',
    body: JSON.stringify({ decision, note }),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role menyertakan 'hrd'
- Fungsi reviewLeaveRequestAsSubstitute memanggil endpoint /approve atau /reject dengan menyertakan catatan
- Fungsi reviewLeaveRequestByHRD memanggil endpoint POST /leave-requests/{id}/review-hrd dengan body decision dan note yang sesuai

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Perbarui LeaveRequestForm untuk mendukung opsi atasan berhalangan dan pemilihan peninjau pengganti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Tambahkan state `atasanBerhalangan` (boolean), `substituteApproverId` (string atau null), dan `requireHrdReview` (boolean). Ketika checkbox penanda 'Atasan berhalangan' dicentang (C1), tampilkan opsi peninjau pengganti (C2) yaitu pemilihan Atasan Pengganti melalui dropdown karyawan (berperan manager dan bukan pemohon) dan/atau peninjauan oleh HRD melalui checkbox. Lakukan validasi sebelum submit: jika 'Atasan berhalangan' aktif, pemohon harus memilih minimal satu peninjau pengganti (atasan pengganti dipilih atau requireHrdReview dicentang). Kirim nilai `atasan_berhalangan`, `substitute_approver_id`, dan `require_hrd_review` ke fungsi `submitLeaveRequest`.

**Alasan:** Sesuai BPMN pada keputusan XOR 'Atasan berhalangan?' (C1) dan OR gateway 'GW-LV-WAKIL-SPLIT' (C2), karyawan menandai saat mengajukan bila atasannya berhalangan dan memilih peninjau pengganti (atasan pengganti, HRD, atau keduanya; minimal satu).

```tsx
export function LeaveRequestForm({ actorId, employees, onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [reason, setReason] = useState('');
  const [atasanBerhalangan, setAtasanBerhalangan] = useState(false);
  const [substituteApproverId, setSubstituteApproverId] = useState('');
  const [requireHrdReview, setRequireHrdReview] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError('Tanggal selesai tidak boleh sebelum tanggal mulai.');
      return;
    }
    if (atasanBerhalangan && !substituteApproverId && !requireHrdReview) {
      setError('Pilih minimal satu peninjau pengganti (Atasan Pengganti atau HRD).');
      return;
    }
    const input: LeaveRequestInput = {
      start_date: startDate,
      end_date: endDate,
      reason,
      atasan_berhalangan: atasanBerhalangan,
      substitute_approver_id: atasanBerhalangan && substituteApproverId ? substituteApproverId : null,
      require_hrd_review: atasanBerhalangan && requireHrdReview,
    };
    const created = await submitLeaveRequest(actorId, input);
    onSubmitted(created);
  }
}
```

**Kriteria penerimaan:**

- Tersedia input checkbox penanda 'Atasan berhalangan' pada formulir pengajuan cuti.
- Ketika checkbox dicentang, opsi pemilihan atasan pengganti dan checkbox HRD muncul.
- Jika atasan berhalangan dicentang namun tidak ada peninjau pengganti yang dipilih, formulir menolak pengiriman dan menampilkan pesan kesalahan.
- Data atasan_berhalangan, substitute_approver_id, dan require_hrd_review terkirim dengan benar saat submitLeaveRequest dipanggil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S9. Perbarui LeaveReviewPanel untuk reviu atasan pengganti dan HRD beserta feedback evaluasi persetujuan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Perbarui penyaringan permohonan yang menunggu keputusan di `LeaveReviewPanel`. Untuk aktor manager: sertakan permintaan langsung (tanpa berhalangan dan bukan miliknya) serta permintaan di mana ia ditunjuk sebagai `substitute_approver_id`. Untuk aktor HRD: filter permintaan dengan `require_hrd_review` aktif yang belum direviu oleh HRD. Pada `ReviewItem`, gunakan API `reviewLeaveRequestByHRD` jika aktor adalah HRD, dan `approveLeaveRequest` / `rejectLeaveRequest` jika aktor adalah manajer/atasan pengganti. Tampilkan petunjuk feedback (C7) bahwa permohonan dengan peninjau pengganti memerlukan persetujuan semua pihak yang dipilih dan satu penolakan langsung menolak permohonan. Tampilkan label peran peninjau pada item kartu pengajuan.

**Alasan:** Mendukung user task baru 'Tinjau sebagai atasan pengganti' (C5, LV-032) dan 'Tinjau oleh HRD' (C6, LV-033), serta menampilkan feedback aturan evaluasi keputusan cuti (C7) sesuai catatan diagram.

```tsx
export function LeaveReviewPanel({ actor, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => {
    if (r.status !== 'SUBMITTED' || r.employeeId === actor.id) return false;
    if (actor.role === 'hrd') return Boolean(r.require_hrd_review);
    if (actor.role === 'manager') {
      if (!r.atasan_berhalangan) return true;
      return r.substitute_approver_id === actor.id;
    }
    return false;
  });
  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Menunggu keputusan Anda</h2>
      <p className="leave-hint">Bila ditinjau peninjau pengganti, persetujuan membutuhkan persetujuan semua peninjau yang dipilih. Satu penolakan cukup untuk menolak.</p>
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

- Aktor manager dapat melihat permintaan cuti langsung dan permintaan di mana dirinya menjadi atasan pengganti.
- Aktor HRD dapat melihat seluruh permintaan cuti yang menandai kebutuhan tinjauan HRD.
- Reviewer HRD memanggil endpoint /review-hrd untuk menyetujui atau menolak dengan catatan.
- Pesan petunjuk evaluasi persetujuan bersama (C7) ditampilkan secara jelas pada panel reviu.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/lib/api.ts:68-70` (baseline)
- `frontend/lib/api.ts:73-78` (baseline)

#### S10. Perbarui LeaveWorkspace untuk navigasi peran HRD dan passing props ke form serta review panel

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S7

Perbarui `LeaveWorkspace` untuk mengenali peran `hrd` (lane baru C8) di samping `manager` dan `employee`. Sediakan dropdown actor switcher yang mendukung karyawan berrole HRD (seperti 'Siti'). Berikan hak akses tampilan `LeaveReviewPanel` kepada pengguna dengan peran HRD (`isReviewer = actor?.role === 'manager' || actor?.role === 'hrd'`). Teruskan daftar karyawan (`employees`) ke `LeaveRequestForm` agar pemohon dapat memilih atasan pengganti yang valid.

**Alasan:** Sesuai penambahan Lane HRD (C8), antarmuka kerja harus mengenali pengguna HRD dan menampilkan panel tinjauan permintaan cuti serta opsi pemilihan aktor HRD.

```tsx
export function LeaveWorkspace() {
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [actorId, setActorId] = useState('');
  const [requests, setRequests] = useState<LeaveRequest[]>([]);

  const actor = employees.find((e) => e.id === actorId);
  const isReviewer = actor?.role === 'manager' || actor?.role === 'hrd';

  return (
    <main className="leave-page">
      {/* header & actor select */}
      <div className="leave-grid">
        <LeaveRequestForm actorId={actorId} employees={employees} onSubmitted={reload} />
        <div className="leave-main">
          {isReviewer && actor && (
            <LeaveReviewPanel actor={actor} requests={requests} onDecided={reload} />
          )}
          <LeaveList title="Permintaan saya" requests={requests.filter((r) => r.employeeId === actorId)} />
        </div>
      </div>
    </main>
  );
}
```

**Kriteria penerimaan:**

- Pengguna dengan peran HRD dapat dipilih pada selector aktor.
- Saat berpindah ke aktor HRD, panel peninjauan cuti (LeaveReviewPanel) tampil di layar.
- Daftar karyawan diteruskan ke LeaveRequestForm untuk pemilihan atasan pengganti.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S11. Tambahkan class CSS pendukung komponen form peninjau pengganti dan catatan hint evaluasi reviu

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Tambahkan selector CSS untuk tata letak opsi peninjau pengganti pada formulir (.leave-form__substitute, .leave-form__checkbox-group) dan teks petunjuk evaluasi keputusan (.leave-hint) pada panel reviu dengan memanfaatkan variabel desain yang sudah ada (--color-ink-muted, --color-surface, --color-line, --space, --radius).

**Alasan:** Menjaga konsistensi styling antarmuka pengajuan dan peninjauan cuti untuk elemen baru formulir peninjau pengganti dan petunjuk keputusan bersama (C5, C6).

```css
.leave-form__substitute {
  display: grid;
  gap: 12px;
  padding: 12px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  margin-top: 8px;
}

.leave-form__checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}

.leave-hint {
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
  margin: 4px 0 16px;
  line-height: 1.4;
}
```

**Kriteria penerimaan:**

- Grup opsi peninjau pengganti tertata rapi di dalam card form pengajuan cuti.
- Teks hint evaluasi keputusan ditampilkan dengan warna muted dan margin yang proporsional sesuai design token.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Uji pengajuan domain dengan cabang atasan berhalangan dan konfigurasi peninjau pengganti

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S8

Perbarui pemanggilan domain.NewRequest pada pengujian unit domain agar sesuai dengan parameter baru (atasan berhalangan, substitute approver ID, require HRD review). Tambahkan kasus uji untuk setiap kombinasi branching luaran: (1) atasan berhalangan false dengan opsi peninjau pengganti kosong (berhasil), (2) atasan berhalangan true dengan hanya atasan pengganti (berhasil), (3) atasan berhalangan true dengan hanya HRD (berhasil), (4) atasan berhalangan true dengan keduanya (berhasil), (5) atasan berhalangan true tanpa satupun peninjau pengganti yang menghasilkan ErrInvalidSubstitute, dan (6) atasan berhalangan false namun menyertakan opsi peninjau pengganti yang menghasilkan ErrInvalidSubstitute.

**Alasan:** Sesuai keputusan analis untuk C1 dan C2 serta checklist test.branches: menguji setiap luaran gateway keputusan inklusif peninjau pengganti dan edge kondisinya pada level domain.

```go
func TestNewRequestSubstituteBranches(t *testing.T) {
	subID := "e-budi"
	cases := []struct {
		name     string
		halangan bool
		sub      *string
		hrd      bool
		wantErr  error
	}{
		{"tanpa halangan valid", false, nil, false, nil},
		{"halangan hanya manager", true, &subID, false, nil},
		{"halangan hanya hrd", true, nil, true, nil},
		{"halangan keduanya", true, &subID, true, nil},
		{"halangan tanpa opsi", true, nil, false, ErrInvalidSubstitute},
		{"tidak halangan bawa opsi", false, &subID, false, ErrInvalidSubstitute},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := NewRequest(rina, day(17), day(19), "Acara", c.halangan, c.sub, c.hrd, now)
			if !errors.Is(err, c.wantErr) {
				t.Fatalf("want %v, got %v", c.wantErr, err)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Semua kombinasi branching peninjau pengganti lolos uji NewRequest sesuai aturan validasi domain.
- Kasus edge tanpa peninjau pengganti saat berhalangan atau peninjau pengganti diisi saat tidak berhalangan menghasilkan domain.ErrInvalidSubstitute.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S13. Uji penyerahan service dengan parameter atasan berhalangan dan jejak audit LV-001

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 100%

Bergantung pada: S8

Perbarui TestSubmitStoresTheRequestWithItsTrace untuk menguji SubmitInput saat AtasanBerhalangan bernilai false maupun true (disertai penunjukan peninjau pengganti yang valid). Verifikasi bahwa request tersimpan dengan benar dan log jejak berisi TraceSubmit (LV-001).

**Alasan:** Memenuhi checklist test.branches untuk keputusan C1 di application service serta memastikan payload diteruskan ke penyimpanan dengan jejak trace yang sesuai.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	subID := "e-budi"
	in := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		AtasanBerhalangan: true, SubstituteApproverID: &subID, RequireHRDReview: true,
	}
	got, err := svc.Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !got.AtasanBerhalangan || got.SubstituteApproverID != "e-budi" || !got.RequireHRDReview {
		t.Fatalf("unexpected saved request: %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want one LV-001 event, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Submit dengan parameter atasan berhalangan dan peninjau pengganti berhasil menyimpan entitas ke store.
- Store mencatat trace TraceSubmit (LV-001) pada log audit.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)

#### S14. Uji komponen LeaveRequestForm untuk interaksi atasan berhalangan dan pilihan peninjau pengganti

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S8

Perbarui leave-request-form.test.tsx untuk memvalidasi interaksi UI: (1) Menampilkan checkbox 'Atasan berhalangan'; ketika dicentang, opsi pemilihan atasan pengganti dan checkbox HRD muncul; (2) Memastikan pesan error validasi muncul jika checkbox atasan berhalangan dicentang namun tidak ada satupun peninjau pengganti yang dipilih; (3) Memastikan pemanggilan submitLeaveRequest menyertakan payload atasan_berhalangan, substitute_approver_id, dan require_hrd_review yang sesuai saat form disubmit.

**Alasan:** Memenuhi checklist test.branches pada lapisan UI form sesuai analis untuk perubahan C1 dan C2.

```tsx
it("submits request with substitute reviewers when manager is unavailable", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue({ id: "r1" } as api.LeaveRequest);
  const employees = [{ id: "e-budi", name: "Budi", role: "manager" as const }];
  render(<LeaveRequestForm actorId="e-rina" employees={employees} onSubmitted={vi.fn()} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara");
  await user.click(screen.getByLabelText("Atasan berhalangan"));
  await user.click(screen.getByLabelText("Tinjau oleh HRD"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    atasan_berhalangan: true,
    require_hrd_review: true,
  }));
});
```

**Kriteria penerimaan:**

- Pemeriksaan form memunculkan kontrol pengganti hanya bila checkbox atasan berhalangan aktif.
- Submit dicegah dan menampilkan pesan error bila berhalangan namun tidak memilih satupun peninjau pengganti.
- Data payload yang dikirim ke API memuat nilai atasan_berhalangan, substitute_approver_id, dan require_hrd_review secara tepat.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S15. Uji reviu oleh atasan pengganti (LV-032) dan HRD (LV-033) pada application service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Tambahkan unit test di application service untuk: (1) Reviu oleh atasan pengganti yang ditugaskan, memverifikasi jejak TraceSubstituteReview (LV-032) dan penolakan (ErrUnauthorizedReviewer) bagi manager yang bukan atasan pengganti yang ditunjuk; (2) Reviu oleh HRD melalui method ReviewByHRD, memverifikasi jejak TraceHRDReview (LV-033) dan penolakan hak akses (ErrForbidden) jika aktor bukan pengguna dengan RoleHRD.

**Alasan:** Memenuhi checklist test.flow untuk aktivitas C5 dan C6: menguji transisi reviu, pengecekan izin akses peran, dan jalur penolakan.

```go
func TestReviewBySubstituteAndHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	svc := service(store)
	subID := "e-budi"
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Cuti",
		AtasanBerhalangan: true, SubstituteApproverID: &subID, RequireHRDReview: true,
	})

	// Non-HRD review via ReviewByHRD ditolak
	_, err := svc.ReviewByHRD(context.Background(), "e-dimas", created.ID, domain.DecisionApprove, "")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// HRD review valid
	_, err = svc.ReviewByHRD(context.Background(), "e-siti", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("unexpected HRD review error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan HRD ditolak saat memanggil ReviewByHRD dengan domain.ErrForbidden.
- HRD yang sah berhasil meninjau permohonan yang membutuhkan review HRD.
- Store mencatat trace LV-032 untuk atasan pengganti dan LV-033 untuk HRD.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S16. Uji otorisasi dan komponen UI panel reviu untuk aktor HRD dan Atasan Pengganti

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Perbarui leave-review-panel.test.tsx untuk memvalidasi rendering UI dan pemanggilan API (test.ui dan test.authz): (1) Verifikasi bahwa panel menampilkan teks hint evaluasi multi-peninjau pengganti; (2) Verifikasi bagi aktor HRD ('e-siti') hanya menampilkan permohonan dengan require_hrd_review = true dan tombol persetujuannya mengirimkan panggilan reviewLeaveRequestByHRD; (3) Verifikasi bagi aktor Atasan Pengganti hanya menampilkan permohonan yang ditugaskan padanya (substitute_approver_id matching) saat atasan berhalangan dan tombol aksinya mengirimkan panggilan persetujuan/penolakan yang sesuai.

**Alasan:** Menuntaskan checklist test.ui untuk aktivitas baru C5 (LV-032) dan C6 (LV-033) serta checklist test.authz untuk lane HRD C8 pada komponen tampilan reviu.

```tsx
it("shows requests requiring HRD review to HRD actor and invokes reviewLeaveRequestByHRD", async () => {
  const reviewHRD = vi.spyOn(api, "reviewLeaveRequestByHRD").mockResolvedValue({ ...base, status: "APPROVED" });
  const hrdActor = { id: "e-siti", name: "Siti", role: "hrd" as const };
  const reqs = [
    { ...base, id: "r1", require_hrd_review: true },
    { ...base, id: "r2", require_hrd_review: false },
  ];
  render(<LeaveReviewPanel actor={hrdActor} requests={reqs} onDecided={vi.fn()} />);

  expect(screen.getAllByRole("listitem")).toHaveLength(1);
  expect(screen.getByText(/Bila ditinjau peninjau pengganti/i)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(reviewHRD).toHaveBeenCalledWith("e-siti", "r1", "setujui", "");
});

it("shows assigned substitute requests to substitute manager and invokes substitute review API", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const mgrActor = { id: "e-budi", name: "Budi", role: "manager" as const };
  const reqs = [
    { ...base, id: "r1", atasan_berhalangan: true, substitute_approver_id: "e-budi" },
    { ...base, id: "r2", atasan_berhalangan: true, substitute_approver_id: "e-lain" },
  ];
  render(<LeaveReviewPanel actor={mgrActor} requests={reqs} onDecided={vi.fn()} />);

  expect(screen.getAllByRole("listitem")).toHaveLength(1);
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("e-budi", "r1");
});
```

**Kriteria penerimaan:**

- Aktor HRD hanya dapat melihat item yang membutuhkan review HRD dan panggilan aksi ditujukan ke reviewLeaveRequestByHRD.
- Aktor manager hanya melihat tugas reviu pengganti yang sesuai dengan ID dirinya saat atasan berhalangan.
- Komponen menampilkan hint tata cara evaluasi keputusan multi-peninjau pengganti.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S17. Uji endpoint HTTP peninjauan HRD POST /api/v1/leave-requests/{id}/review-hrd

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S11

Tambahkan skenario pengujian pada handler HTTP untuk rute POST /api/v1/leave-requests/{id}/review-hrd: (1) Reviu sukses oleh HRD ('e-siti') mengembalikan HTTP 200, (2) Pemanggilan oleh aktor non-HRD mengembalikan HTTP 403 Forbidden, (3) Penolakan tanpa catatan mengembalikan HTTP 422 Unprocessable Entity dengan kode NOTE_REQUIRED, dan (4) Permohonan yang tidak ditemukan mengembalikan HTTP 404 NOT_FOUND.

**Alasan:** Sesuai keputusan analis untuk C6 dan checklist test.flow: menguji routing HTTP, mapping kegagalan hak akses peran HRD, dan validasi catatan penolakan.

```go
func TestHRDReviewEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	h := server(store)
	sreq := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"x","atasan_berhalangan":true,"substitute_approver_id":"e-budi","require_hrd_review":true}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", sreq)
	id := body["data"].(map[string]any)["id"].(string)

	// Non-HRD actor returns 403
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/review-hrd", "e-budi", `{"decision":"setujui"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403, got %d", code)
	}

	// Valid HRD approve returns 200
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/review-hrd", "e-siti", `{"decision":"setujui"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan HRD menerima respons HTTP 403 FORBIDDEN.
- Reviu penolakan HRD tanpa catatan menerima respons HTTP 422 NOTE_REQUIRED.
- Reviu persetujuan HRD yang valid menghasilkan respons HTTP 200 OK.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S18. Uji aturan evaluasi persetujuan multi-peninjau pengganti pada domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestApproveRecordsTheDecision` · disimpulkan · 100%

Bergantung pada: S9

Tambahkan pengujian unit domain untuk memverifikasi evaluasi keputusan peninjau pengganti (C7): jika terdapat beberapa peninjau pengganti (atasan pengganti dan HRD), status cuti hanya menjadi APPROVED jika semua peninjau memberikan persetujuan; jika salah satu peninjau memberikan penolakan, status langsung menjadi REJECTED. Uji kedua sisi kondisi serta kasus batas (satu peninjau menolak vs seluruh peninjau menyetujui).

**Alasan:** Memenuhi checklist test.rule untuk C7 pada note gateway keputusan cuti disetujui: memastikan logika 'semua menyetujui untuk approved, satu menolak cukup untuk rejected' teruji secara menyeluruh.

```go
func TestSubstituteReviewEvaluationRule(t *testing.T) {
	reviewsWithReject := []SubstituteReview{
		{RoleType: RoleManager, Decision: DecisionApprove},
		{RoleType: RoleHRD, Decision: DecisionReject, ReviewNote: "Kuota tim habis"},
	}
	gotStatus := EvaluateSubstituteStatus(reviewsWithReject, 2)
	if gotStatus != StatusRejected {
		t.Fatalf("want StatusRejected, got %s", gotStatus)
	}

	reviewsAllApprove := []SubstituteReview{
		{RoleType: RoleManager, Decision: DecisionApprove},
		{RoleType: RoleHRD, Decision: DecisionApprove},
	}
	gotStatus = EvaluateSubstituteStatus(reviewsAllApprove, 2)
	if gotStatus != StatusApproved {
		t.Fatalf("want StatusApproved, got %s", gotStatus)
	}
}
```

**Kriteria penerimaan:**

- Evaluasi menghasilkan status StatusRejected jika ada minimal satu penolakan, meskipun ada peninjau lain yang menyetujui.
- Evaluasi menghasilkan status StatusApproved jika seluruh peninjau yang ditugaskan telah memberikan persetujuan.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S12, S13, S14)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S12, S14)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Perubahan C3 hanya memindahkan routing keluaran 'Disetujui' dari LV-002 melalui gateway perantara (merge XOR R3 ke decision cuti disetujui). Pilihan persetujuan pada UI peninjau tetap ada dan tidak dihapus.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' (approve) tetap valid dan tidak ditolak oleh API; endpoint approval tetap digunakan oleh alur peninjauan.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Pencabutan cabang langsung dari LV-002 ke LV-003 merupakan restrukturisasi alur BPMN menjadi penggabungan R3 sebelum evaluasi 'Cuti disetujui?'. Kondisi guard 'keputusan == setujui' tetap dipakai pada gateway evaluasi hasil akhir.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada data pada branch lama yang terpengaruh atau perlu dimigrasi karena status dan data permintaan yang disetujui tetap konsisten ('APPROVED').)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Cabang persetujuan tidak dihilangkan dari fungsionalitas sistem, melainkan dialirkan melalui evaluasi keputusan akhir pada R3, sehingga pengujian approval tetap dipertahankan.)
- `REMOVE_BRANCH:LV-002>LV-004` `ui.decision`: tidak berlaku (Perubahan C4 hanya merestrukturisasi diagram di mana cabang Ditolak dari 'Tinjau permintaan cuti' sekarang melewati intermediate gateway R3 sebelum menuju 'Catat penolakan cuti'. Opsi penolakan oleh Atasan tetap ada di UI (LeaveReviewPanel) sehingga tidak ada opsi yang dihapus dari tampilan pengguna.)
- `REMOVE_BRANCH:LV-002>LV-004` `api.decision`: tidak berlaku (Keputusan penolakan ('reject') tidak dihapus atau ditolak dari API; rute POST /api/v1/leave-requests/{id}/reject tetap valid karena gateway R3 tetap mengevaluasi keputusan penolakan ke 'Catat penolakan cuti'.)
- `REMOVE_BRANCH:LV-002>LV-004` `state.guard`: tidak berlaku (Alur penolakan tetap berujung pada status penolakan ('Catat penolakan cuti') melalui gateway R3, sehingga guard atau transisi status penolakan tidak dihilangkan dari sistem.)
- `REMOVE_BRANCH:LV-002>LV-004` `db.migration`: tidak berlaku (Data permintaan cuti dan status REJECTED yang ada di basis data tetap valid dan tidak mengalami perubahan skema maupun kebutuhan migrasi data untuk perubahan C4 ini.)
- `REMOVE_BRANCH:LV-002>LV-004` `test.branches`: tidak berlaku (Cabang penolakan tidak dihapus dari logika bisnis keseluruhan (hanya dialihkan melewati simpul penggabungan/keputusan R3), sehingga pengujian penolakan tetap diperlukan dan tidak dihapus.)
- `ACTIVITY_ADDED:LV-032` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-032` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-032` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-032` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-032` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-032` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-032` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-032` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-032` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-032` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-032` `test.ui`: ditangani (S16)
- `ACTIVITY_ADDED:LV-033` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-033` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-033` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-033` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-033` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-033` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-033` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-033` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-033` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-033` `test.flow`: ditangani (S15, S17)
- `ACTIVITY_ADDED:LV-033` `test.ui`: ditangani (S16)
- `NOTE_CHANGED:GW-LV-DECISION` `usecase.rule`: ditangani (S4, S5)
- `NOTE_CHANGED:GW-LV-DECISION` `api.validation`: ditangani (S6)
- `NOTE_CHANGED:GW-LV-DECISION` `ui.feedback`: ditangani (S9)
- `NOTE_CHANGED:GW-LV-DECISION` `db.data`: ditangani (S1, S3)
- `NOTE_CHANGED:GW-LV-DECISION` `test.rule`: ditangani (S18)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S10)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S16)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `state.transition`: tidak berlaku (Perubahan C9 hanya memindahkan routing alur keluar dari 'Tinjau permintaan cuti' ke exclusive merge (XOR) sebelum gateway keputusan cuti. Hasil akhir peninjauan oleh atasan langsung tetap menghasilkan keputusan setuju atau tolak yang sama tanpa adanya status perantara baru pada transisi ini.)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `usecase.next`: tidak berlaku (Pada use case layer, Review mengevaluasi keputusan dan menyimpannya secara atomik ke status APPROVED atau REJECTED via domain.Decide dan Store.SaveDecision. Penggabungan XOR ke gateway keputusan tidak mengubah logika transisi use case peninjauan oleh atasan.)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `test.flow`: tidak berlaku (Alur pengujian unit dan integrasi untuk peninjauan cuti oleh atasan langsung (LV-002) yang langsung mengevaluasi persetujuan/penolakan sudah tercakup dalam test suite yang ada dan perilakunya tetap sama.)

## Asumsi

- Field penanda `atasan_berhalangan` dikirimkan sebagai boolean opsional/default false dalam permintaan pengajuan cuti.
- Jika atasan tidak berhalangan, opsi peninjau pengganti tidak aktif atau diabaikan.
- Data pilihan peninjau pengganti disimpan ke dalam basis data bersama permintaan cuti.
- Perubahan C3 adalah perubahan topologi BPMN di mana keluaran 'Disetujui' dari LV-002 digabungkan ke join gateway R3 bersama alur peninjau pengganti sebelum mengevaluasi keputusan akhir cuti.
- Perubahan C4 merupakan perubahan topologi diagram BPMN yang memindahkan target langsung cabang Ditolak ke gateway bersama R3 bersamaan dengan perubahan C9 dan C7, tanpa menghilangkan fungsionalitas penolakan permintaan cuti.
- Atasan pengganti dipilih dari daftar karyawan dengan role 'manager' selain atasan langsung atau pemohon saat pengajuan dilakukan.
- Aktor HRD dapat diidentifikasi melalui atribut role ('hrd') pada tabel employees dan header aktor saat ini.
- Komponen antarmuka peninjauan untuk atasan (LeaveReviewPanel) dapat digunakan kembali atau disesuaikan untuk peran HRD.
- Jika peninjau tunggal (atasan langsung saat tidak berhalangan) meninjau, alur keputusan tetap berlaku langsung seperti sebelumnya.
- Dalam kasus peninjau pengganti ganda, penolakan oleh salah satu peninjau dapat langsung membatalkan/menolak pengajuan cuti tanpa harus menunggu persetujuan dari pihak lainnya.
- Peran HRD direpresentasikan dengan string 'hrd' pada kolom role di tabel employees dan sistem autentikasi frontend/backend.
- Jika atasan tidak berhalangan, permintaan cuti hanya memerlukan peninjauan dari atasan langsung tersebut dan langsung bermuara pada keputusan akhir (disetujui/ditolak) seperti sebelumnya.

## Risiko

- Apakah pemohon diizinkan memilih dirinya sendiri atau karyawan tanpa wewenang sebagai substitute_approver_id? Perlu validasi apakah peninjau pengganti harus memiliki peran 'manager'.
- Bila karyawan memilih kedua peninjau (atasan pengganti dan HRD), urutan peninjauan dilakukan paralel atau berurutan tidak ditentukan di BPMN, sehingga diasumsikan paralel independen.
- Bagaimana urutan tampilan pengajuan pada daftar peninjauan jika peninjau pengganti (atasan pengganti dan HRD) meninjau secara konkuren: apakah catatan review terdahulu dari salah satu pihak harus dapat dilihat oleh pihak peninjau kedua sebelum ia memutuskan?
- Apakah pemohon diizinkan mengubah atau membatalkan pilihan peninjau pengganti setelah permintaan diajukan namun sebelum reviu dimulai?
- Apakah peninjauan oleh HRD dan atasan pengganti memiliki batas waktu atau urutan prioritas tertentu saat keduanya dipilih bersamaan?
- Jika kedua peninjau pengganti menyetujui secara bersamaan pada waktu yang hampir bersamaan (race condition pada database), perlu dipastikan mekanisme locking atau isolasi transaksi pada SaveSubstituteReview mencegah inkonsistensi status evaluasi akhir.
- Jika kedua peninjau pengganti (atasan pengganti dan HRD) melakukan reviu pada saat bersamaan (concurrency/race condition), diperlukan penguncian baris (row locking) atau transaksi serializable di database agar status akhir LeaveRequest dievaluasi secara konsisten.
- Kondisi balapan (race condition) saat dua peninjau pengganti mengirimkan keputusan reviu secara bersamaan; penanganan atomik pada transaksi database harus dipastikan mencegah status permintaan inkonsisten.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::reviewLeaveRequestByHRD`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestSubstituteBranches`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHRDReviewEndpoints`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 17 calls · 191598 tokens · 167 s
