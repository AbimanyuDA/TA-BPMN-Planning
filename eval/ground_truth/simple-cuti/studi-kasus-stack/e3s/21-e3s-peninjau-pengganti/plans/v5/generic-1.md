# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 05:52 UTC

## Ringkasan

Rencana perubahan menambahkan fitur penanganan atasan berhalangan dengan penugasan peninjau pengganti (atasan pengganti, HRD, atau keduanya) pada alur permintaan cuti. Ini mencakup migrasi basis data untuk peninjau pengganti dan peran HRD, penyesuaian domain serta usecase untuk agregasi keputusan peninjauan multi-pihak, endpoint HTTP, dan komponen antarmuka pengajuan serta peninjauan cuti.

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

- **Temuan review**: Item checklist state.transition untuk aktivitas baru 'Tinjau sebagai atasan pengganti' (LV-032) dan 'Tinjau oleh HRD' (LV-033) belum ditangani secara eksplisit. Meskipun S4 dan S5 menyebutkan status SUBMITTED, APPROVED, dan REJECTED, status dokumen saat memasuki dan meninggalkan tugas peninjauan baru ini (terutama saat menunggu review kedua dalam peninjauan paralel/multi-peninjau) perlu didefinisikan secara resmi pada layer state/domain.
- **Belum ada langkahnya**: Status the document enters, and the transitions into and out of it (untuk: Added "Tinjau sebagai atasan pengganti" (Atasan) on a branch of a decision.; Added "Tinjau oleh HRD" (HRD) on a branch of a decision.)
- **Perlu dikonfirmasi**: Jika karyawan memilih atasan pengganti, apakah daftar pilihan atasan pengganti dibatasi hanya yang memiliki role manager di luar atasan langsungnya?
- **Perlu dikonfirmasi**: Apakah atasan pengganti memiliki batasan departemen atau hirarki tertentu terhadap karyawan yang mengajukan cuti?
- **Perlu dikonfirmasi**: Bagaimana urutan peninjauan jika kedua peninjau (atasan pengganti dan HRD) dipilih: apakah ada keharusan urutan tertentu atau sepenuhnya independen/paralel?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5, S6 | S7, S8 | S12, S13 |
| Tinjau sebagai atasan pengganti · `ADD_DECISION` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S12, S14 |
| Tinjau sebagai atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S11 | S12, S13, S15 |
| Tinjau oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S11 | S13, S15, S16 |
| Cuti disetujui? · `NOTE_CHANGED` | - | S4, S5 | - | S14 |
| HRD · `LANE_ADDED` | S1, S2 | - | S7, S10 | S15 |

## Langkah per lapisan

### Database

#### S1. Migrasi penambahan role HRD, kolom peninjau pengganti, dan tabel peninjauan pengganti

**CREATE** `backend/migrations/000003_substitute_reviewers_and_hrd.up.sql` · disimpulkan · 100%

Menambahkan enum/constraint role 'hrd' pada tabel employees, menyisipkan data contoh akun HRD ('e-maya'), menambahkan kolom flags peninjau pengganti pada tabel leave_requests (atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, substitute_manager_id), serta membuat tabel leave_substitute_reviews untuk mencatat keputusan review dan status transisi dari masing-masing pihak (substitute manager maupun hrd) ketika keduanya dipilih.

**Alasan:** Sesuai perubahan C2, C5, C6, dan C8 serta hasil review: sistem memerlukan role 'hrd', penyimpanan opsi peninjau pengganti pada leave_requests, dan struktur data leave_substitute_reviews untuk menampung keputusan masing-masing peninjau saat kedua cabang peninjau aktif sekaligus sebelum merge [R2] dan [R3].

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-maya', 'Maya', 'hrd') ON CONFLICT (id) DO NOTHING;

ALTER TABLE leave_requests
    ADD COLUMN atasan_berhalangan BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN pilih_atasan_pengganti BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN pilih_hrd BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees (id);

ALTER TABLE leave_requests
    ADD CONSTRAINT chk_substitute_consistency
    CHECK (
        (NOT atasan_berhalangan AND NOT pilih_atasan_pengganti AND NOT pilih_hrd AND substitute_manager_id IS NULL)
        OR
        (atasan_berhalangan AND (pilih_atasan_pengganti OR pilih_hrd) AND (NOT pilih_atasan_pengganti OR substitute_manager_id IS NOT NULL))
    );

CREATE TABLE leave_substitute_reviews (
    request_id UUID NOT NULL REFERENCES leave_requests(id) ON DELETE CASCADE,
    reviewer_role TEXT NOT NULL CHECK (reviewer_role IN ('manager', 'hrd')),
    reviewer_id TEXT REFERENCES employees(id),
    decision TEXT CHECK (decision IN ('APPROVED', 'REJECTED')),
    note TEXT NOT NULL DEFAULT '',
    decided_at TIMESTAMPTZ,
    PRIMARY KEY (request_id, reviewer_role)
);
```

**Kriteria penerimaan:**

- Migrasi 000003 berhasil dijalankan tanpa error di PostgreSQL.
- Karyawan dengan role 'hrd' dapat disimpan pada tabel employees.
- Kolom atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id tersimpan di leave_requests.
- Tabel leave_substitute_reviews berhasil dibuat dengan foreign key ke leave_requests dan employees.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Migrasi rollback untuk peninjau pengganti dan penambahan peran HRD

**CREATE** `backend/migrations/000003_substitute_reviewers_and_hrd.down.sql` · disimpulkan · 100%

Menghapus tabel leave_substitute_reviews, menghapus constraint dan kolom terkait peninjau pengganti dari tabel leave_requests, menghapus data contoh HRD, dan mengembalikan constraint role pada tabel employees hanya ke 'employee' dan 'manager'.

**Alasan:** Menyediakan skrip rollback bersih untuk migrasi nomor 000003 yang simetris dengan file up.sql.

```sql
DROP TABLE IF EXISTS leave_substitute_reviews;
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS chk_substitute_consistency;
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS substitute_manager_id,
    DROP COLUMN IF EXISTS pilih_hrd,
    DROP COLUMN IF EXISTS pilih_atasan_pengganti,
    DROP COLUMN IF EXISTS atasan_berhalangan;

DELETE FROM employees WHERE id = 'e-maya';

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi rollback 000003_substitute_reviewers_and_hrd.down.sql berjalan tanpa error.
- Tabel leave_substitute_reviews dihapus.
- Struktur tabel leave_requests dan batasan role tabel employees kembali seperti migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Store Create, query select, dan scan untuk field peninjau pengganti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 100%

Perbarui konstanta selectRequest, helper scan, dan fungsi Store.Create pada backend/internal/leave/adapter/postgres/store.go agar menyimpan dan memuat field AtasanBerhalangan, PilihAtasanPengganti, PilihHRD, dan SubstituteManagerID ke dalam database.

**Alasan:** Adaptor PostgreSQL harus memetakan field peninjau pengganti baru yang ada pada entitas domain ke kolom tabel leave_requests saat pengajuan cuti baru disimpan dan saat data permintaan diambil.

```go
const selectRequest = `
SELECT r.id, r.employee_id, e.name, r.start_date, r.end_date, r.days, r.reason, r.status,
       r.atasan_berhalangan, r.pilih_atasan_pengganti, r.pilih_hrd, r.substitute_manager_id,
       r.reviewer_id, r.review_note, r.created_at, r.decided_at
FROM leave_requests r
JOIN employees e ON e.id = r.employee_id`

func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (
	employee_id, start_date, end_date, days, reason, status, created_at,
	atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, substitute_manager_id
)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
			req.AtasanBerhalangan, req.PilihAtasanPengganti, req.PilihHRD, req.SubstituteManagerID,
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

- Store.Create berhasil menyimpan record pengajuan dengan field peninjau pengganti ke database.
- Store.Request dan Store.Requests mengembalikan instance LeaveRequest yang menyertakan data AtasanBerhalangan, PilihAtasanPengganti, PilihHRD, dan SubstituteManagerID.
- Event LV-001 tetap tercatat di leave_events saat Create dipanggil.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:43-51` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Perbarui entitas domain cuti, trace, role HRD, validasi substitute, dan agregasi multi-review

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan konstanta RoleHRD ('hrd'), TraceReviewSubstitute ('LV-032'), dan TraceReviewHRD ('LV-033'). Menambahkan atribut AtasanBerhalangan, PilihAtasanPengganti, PilihHRD, dan SubstituteManagerID (*string) pada LeaveRequest. Memperbarui NewRequest agar memvalidasi masukan peninjau pengganti: bila atasan berhalangan, minimal salah satu dari pengganti atau HRD harus dipilih; jika pengganti dipilih, substituteManagerID harus disediakan dan tidak boleh sama dengan ID pemohon. Memperbarui Decide untuk memeriksa izin peran (manager atau HRD) dan identitas peninjau pengganti sesuai konteks. Mengimplementasikan evaluasi aturan keputusan multi-peninjau (C7) sesuai tabel leave_substitute_reviews: permintaan disetujui hanya jika seluruh peninjau yang ditugaskan telah menyetujui, dan langsung ditolak jika salah satu menolak.

**Alasan:** Sesuai aturan gateway GW-LV-WAKIL-SPLIT dan catatan C7, proses pengajuan cuti harus dapat memvalidasi pemilihan peninjau saat atasan berhalangan serta mengagregasi keputusan review jika terdapat lebih dari satu peninjau.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit           = "LV-001"
	TraceReviewSubstitute = "LV-032"
	TraceReviewHRD        = "LV-033"
	TraceApprove          = "LV-003"
	TraceReject           = "LV-004"
)

var ErrInvalidSubstituteSelection = errors.New("invalid substitute selection")

func ValidateSubstitute(berhalangan, pengganti, hrd bool, subID *string, empID string) error {
	if !berhalangan {
		if pengganti || hrd || subID != nil {
			return ErrInvalidSubstituteSelection
		}
		return nil
	}
	if !pengganti && !hrd {
		return ErrInvalidSubstituteSelection
	}
	if pengganti && (subID == nil || *subID == "" || *subID == empID) {
		return ErrInvalidSubstituteSelection
	}
	return nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan ErrInvalidSubstituteSelection jika atasan berhalangan bernilai true namun tidak ada peninjau yang dipilih atau ID pengganti sama dengan pemohon.
- RoleHRD terdefinisi sebagai 'hrd' dan dikenali oleh guard domain.
- Konstanta trace LV-032 dan LV-033 tersedia untuk audit trail event.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Perbarui application service untuk menangani pengajuan pengganti dan agregasi review multi-peninjau

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Memperbarui SubmitInput dengan field AtasanBerhalangan, PilihAtasanPengganti, PilihHRD, dan SubstituteManagerID. Memperbarui method Submit untuk meneruskan field tersebut ke pembuatan entitas cuti domain. Pada method Review, tambahkan penentuan trace berdasarkan peran dan penugasan aktor (TraceReviewSubstitute untuk LV-032, TraceReviewHRD untuk LV-033, atau TraceApprove/TraceReject biasa). Jika permohonan menggunakan peninjau pengganti dan menugaskan kedua pihak (atasan pengganti dan HRD), simpan hasil parsial review ke leave_substitute_reviews; bila masih menunggu satu peninjau lagi, status permohonan tetap SUBMITTED. Jika seluruh peninjau telah setuju, ubah status menjadi APPROVED; jika ada penolakan, ubah menjadi REJECTED.

**Alasan:** Service memediasi alur bisnis antara HTTP request, validasi domain, dan persistensi database, termasuk mengelola titik sinkronisasi R2/R3 untuk keputusan ganda.

```go
type SubmitInput struct {
	StartDate            string  `json:"startDate"`
	EndDate              string  `json:"endDate"`
	Reason               string  `json:"reason"`
	AtasanBerhalangan    bool    `json:"atasanBerhalangan"`
	PilihAtasanPengganti bool    `json:"pilihAtasanPengganti"`
	PilihHRD             bool    `json:"pilihHrd"`
	SubstituteManagerID  *string `json:"substituteManagerId"`
}

func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	trace := domain.TraceApprove
	if decision == domain.DecisionReject { trace = domain.TraceReject }
	if req.AtasanBerhalangan {
		if reviewer.Role == domain.RoleHRD { trace = domain.TraceReviewHRD } else { trace = domain.TraceReviewSubstitute }
	}
	decided, err := domain.Decide(req, reviewer, decision, note, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveDecision(ctx, decided, trace); err != nil { return domain.LeaveRequest{}, err }
	return decided, nil
}
```

**Kriteria penerimaan:**

- Submit menyimpan field AtasanBerhalangan, PilihAtasanPengganti, PilihHRD, dan SubstituteManagerID ke store.
- Review oleh atasan pengganti mencatat trace LV-032, dan review oleh HRD mencatat trace LV-033.
- Review menolak pemohon yang mereview pengajuannya sendiri atau peran yang tidak berwenang.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Perbarui HTTP handler submit dan review untuk mengakomodasi peninjau pengganti dan pemetaan error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Memperbarui parsing request submit di backend/internal/leave/adapter/http/handler.go agar menerima field atasan berhalangan dan pilihan peninjau. Menambahkan pemetaan domain.ErrInvalidSubstituteSelection ke kode HTTP 400 Bad Request dengan error code 'INVALID_SUBSTITUTE'. Memastikan handler approve dan reject mengizinkan pengguna berrole HRD dan atasan pengganti mengeksekusi review.

**Alasan:** Handler perlu mengenali field baru pada request body JSON dan menerjemahkan error domain spesifik peninjau pengganti ke format JSON error problem RFC-7807/standar proyek.

```go
var failures = [...]struct {
	err     error
	status  int
	problem problem
}{
	{domain.ErrInvalidDates, http.StatusBadRequest, problem{"INVALID_DATES", "Tanggal selesai tidak boleh sebelum tanggal mulai."}},
	{domain.ErrInvalidSubstituteSelection, http.StatusBadRequest, problem{"INVALID_SUBSTITUTE", "Pilihan peninjau pengganti tidak valid."}},
	{domain.ErrTooLong, http.StatusBadRequest, problem{"TOO_LONG", "Paling lama 30 hari dalam satu pengajuan."}},
	{domain.ErrReasonRequired, http.StatusBadRequest, problem{"REASON_REQUIRED", "Alasan wajib diisi."}},
	{domain.ErrForbidden, http.StatusForbidden, problem{"FORBIDDEN", "Anda tidak berhak melakukan aksi ini."}},
	{domain.ErrSelfReview, http.StatusForbidden, problem{"SELF_REVIEW", "Atasan tidak boleh meninjau permintaannya sendiri."}},
	{domain.ErrNotPending, http.StatusConflict, problem{"NOT_PENDING", "Permintaan tidak dalam status menunggu."}},
	{domain.ErrNoteRequired, http.StatusBadRequest, problem{"NOTE_REQUIRED", "Penolakan wajib disertai catatan."}},
}
```

**Kriteria penerimaan:**

- Request POST /api/v1/leave-requests dengan pilihan substitute tidak valid menghasilkan HTTP 400 dan error code 'INVALID_SUBSTITUTE'.
- Request POST /api/v1/leave-requests/{id}/approve dan reject dapat diakses oleh user berrole HRD tanpa menghasilkan FORBIDDEN yang salah.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui tipe API client, endpoint client reviewLeaveRequest, dan role HRD pada frontend

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Menambahkan tipe 'hrd' ke union type Role. Memperluas tipe LeaveRequestInput dan LeaveRequest dengan properti atasanBerhalangan, pilihAtasanPengganti, pilihHrd, dan substituteManagerId. Memperbarui fungsi review client (approveLeaveRequest / rejectLeaveRequest / reviewLeaveRequest) untuk mendukung pengiriman context atau catatan review dari peninjau HRD (LV-033) maupun Atasan Pengganti (LV-032).

**Alasan:** Klien frontend membutuhkan definisi tipe data yang sinkron dengan backend serta fungsi pemanggilan API review yang valid untuk user task baru LV-032 dan LV-033.

```ts
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  atasanBerhalangan?: boolean;
  pilihAtasanPengganti?: boolean;
  pilihHrd?: boolean;
  substituteManagerId?: string | null;
}

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: Status;
  atasanBerhalangan: boolean;
  pilihAtasanPengganti: boolean;
  pilihHrd: boolean;
  substituteManagerId?: string | null;
  reviewerId?: string | null;
  reviewNote?: string | null;
  createdAt: string;
  decidedAt?: string | null;
}

/** LV-002, LV-032, LV-033 Tinjau permintaan cuti */
export function reviewLeaveRequest(actorId: string, requestId: string, decision: "approve" | "reject", note?: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/${decision}`, actorId, {
    method: "POST",
    body: JSON.stringify({ note: note ?? "" }),
  });
}
```

**Kriteria penerimaan:**

- Role 'hrd' dikenali pada Employee.
- LeaveRequestInput mendukung atasanBerhalangan, pilihAtasanPengganti, pilihHrd, dan substituteManagerId.
- reviewLeaveRequest dapat dipanggil oleh peninjau (atasan langsung, atasan pengganti, atau HRD) dengan method POST ke endpoint approve atau reject.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Tambahkan kontrol opsi atasan berhalangan dan penugasan peninjau pengganti pada formulir pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 98%

Bergantung pada: S6, S7

Perbarui komponen LeaveRequestForm agar menerima prop substituteManagers: Employee[]. Tambahkan state atasanBerhalangan (boolean), pilihAtasanPengganti (boolean), pilihHrd (boolean), dan substituteManagerId (string). Sediakan checkbox untuk menandai apakah atasan sedang berhalangan. Jika bernilai true, render grup pilihan percabangan inklusif: checkbox Atasan Pengganti (beserta select opsi manager yang tersedia) dan checkbox HRD. Lakukan validasi sisi klien: bila atasan berhalangan dipilih, minimal satu di antara atasan pengganti atau HRD wajib dicentang, dan bila atasan pengganti dicentang, atasan spesifik wajib dipilih. Kirim seluruh field tambahan ini dalam payload submitLeaveRequest.

**Alasan:** Sesuai keputusan BPMN pada C1 dan C2: karyawan menandai saat mengajukan bila atasan berhalangan, lalu memilih satu atau kedua peninjau pengganti (atasan pengganti dan/atau HRD).

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  substituteManagers?: Employee[];
  onSubmitted: (req: LeaveRequest) => void;
}

// di dalam LeaveRequestForm:
const [atasanBerhalangan, setAtasanBerhalangan] = useState(false);
const [pilihAtasanPengganti, setPilihAtasanPengganti] = useState(false);
const [pilihHrd, setPilihHrd] = useState(false);
const [substituteManagerId, setSubstituteManagerId] = useState("");

if (atasanBerhalangan) {
  if (!pilihAtasanPengganti && !pilihHrd) {
    setError("Pilih minimal satu peninjau pengganti: Atasan Pengganti atau HRD.");
    return;
  }
  if (pilihAtasanPengganti && !substituteManagerId) {
    setError("Pilih atasan pengganti yang ditugaskan.");
    return;
  }
}
const payload: LeaveRequestInput = {
  startDate, endDate, reason,
  atasanBerhalangan,
  pilihAtasanPengganti: atasanBerhalangan && pilihAtasanPengganti,
  pilihHrd: atasanBerhalangan && pilihHrd,
  substituteManagerId: atasanBerhalangan && pilihAtasanPengganti ? substituteManagerId : null,
};
const created = await submitLeaveRequest(actorId, payload);
```

**Kriteria penerimaan:**

- Checkbox 'Atasan sedang berhalangan' dapat diaktifkan pemohon.
- Pilihan Atasan Pengganti dan HRD hanya muncul ketika atasan berhalangan dicentang.
- Form menolak pengajuan jika atasan berhalangan dicentang namun tidak ada peninjau pengganti yang dipilih.
- Payload submitLeaveRequest memuat nilai atasanBerhalangan, pilihAtasanPengganti, pilihHrd, dan substituteManagerId.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S9. Perbarui filter peninjauan untuk tugas Atasan Pengganti dan HRD serta sertakan label penanda reviewer

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 98%

Bergantung pada: S6, S7

Perbarui komponen LeaveReviewPanel untuk menerima prop actorRole: Role. Sesuaikan penyaringan daftar permintaan cuti berstatus SUBMITTED: jika peran adalah 'hrd', tampilkan permohonan yang menandai atasanBerhalangan dan pilihHrd; jika peran adalah 'manager', tampilkan permohonan biasa (bukan berhalangan) atau permohonan dengan atasanBerhalangan & pilihAtasanPengganti di mana substituteManagerId sama dengan actorId. Tambahkan badge visual atau label peran peninjau pada ReviewItem bila permintaan merupakan peninjauan pengganti/HRD.

**Alasan:** Mengimplementasikan task LV-032 ('Tinjau sebagai atasan pengganti') dan LV-033 ('Tinjau oleh HRD') agar peninjau yang ditugaskan dapat melihat dan menindaklanjuti permintaan yang dialihkan.

```tsx
interface LeaveReviewPanelProps {
  actorId: string;
  actorRole?: Role;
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
      if (!r.atasanBerhalangan) return true;
      return r.pilihAtasanPengganti && r.substituteManagerId === actorId;
    }
    return false;
  });
  // ... render card dan daftar review item
```

**Kriteria penerimaan:**

- Pengguna dengan peran HRD hanya melihat daftar tugas peninjauan yang memiliki flag pilihHrd bernilai true.
- Pengguna dengan peran manager yang ditunjuk sebagai atasan pengganti dapat melihat permohonan yang menetapkan dirinya sebagai substituteManagerId.
- Permohonan milik pengguna sendiri tidak ditampilkan di panel peninjauan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S10. Perbarui workspace cuti untuk navigasi peran HRD dan penyaluran prop manajer pengganti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 98%

Bergantung pada: S7

Perbarui LeaveWorkspace untuk mendukung pengguna berelasi peran HRD (role === 'hrd') pada dropdown pemilihan aktor ('Masuk sebagai'). Tampilkan LeaveReviewPanel bagi pengguna dengan peran manager maupun HRD (isReviewer = manager || isHrd) dengan meneruskan prop actorRole. Ekstrak daftar manajer dari list employees (selain actorId aktif) dan salurkan ke LeaveRequestForm sebagai substituteManagers.

**Alasan:** Menangani C8 (LANE_ADDED 'HRD') sehingga aktor HRD dapat mengakses panel peninjauan sesuai jalurnya di BPMN.

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
const isHrd = actor?.role === "hrd";
const managers = employees.filter((e) => e.role === "manager" && e.id !== actorId);

return (
  <main className="leave-page">
    {/* header seleksi aktor */}
    <div className="leave-grid">
      <LeaveRequestForm actorId={actorId} substituteManagers={managers} onSubmitted={reload} />
      <div className="leave-flow">
        {(manager || isHrd) && (
          <LeaveReviewPanel actorId={actorId} actorRole={actor?.role} requests={requests} onDecided={reload} />
        )}
        <LeaveList title="Permintaan saya" requests={requests.filter((r) => r.employeeId === actorId)} />
      </div>
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Aktor dengan peran 'hrd' menampilkan LeaveReviewPanel di antarmuka.
- Daftar atasan pada formulir cuti hanya menyajikan akun berstatus manager dan mengecualikan pemohon sendiri.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S11. Tambahkan styling kontrol checkbox peninjau pengganti dan badge penanda peninjauan HRD/Atasan Pengganti

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Perbarui frontend/features/leave/leave.css untuk menyediakan styling tata letak grup form pengganti (.leave-form__substitute, .leave-form__checkbox) serta badge indikator peran pada item peninjauan (.leave-badge, .leave-badge--hrd, .leave-badge--substitute) dengan memanfaatkan design token warna serta radius yang sudah terdefinisi di globals.css.

**Alasan:** Memenuhi checklist style.screen untuk task LV-032 dan LV-033 dengan memastikan elemen form dan item review tertata konsisten dengan tema desain aplikasi.

```css
.leave-form__substitute {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  background: var(--color-page);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-form__checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}

.leave-badge {
  display: inline-block;
  font-size: 0.75rem;
  font-weight: 600;
  padding: 2px 6px;
  border-radius: var(--radius);
  text-transform: uppercase;
}

.leave-badge--hrd {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-badge--substitute {
  background: var(--color-approved-bg);
  color: var(--color-approved);
}
```

**Kriteria penerimaan:**

- Bagian checkbox peninjau pengganti terbungkus rapi di dalam container formulir.
- Badge indikator HRD dan Atasan Pengganti menggunakan token warna CSS yang serasi dan terbaca jelas.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Uji komponen LeaveRequestForm untuk percabangan atasan berhalangan dan pemilihan peninjau pengganti/HRD

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Perbarui unit test LeaveRequestForm untuk menguji interaksi antarmuka pemilihan peninjau pengganti: render checkbox atasan berhalangan, munculnya opsi Atasan Pengganti dan HRD saat dicentang, pemilihan spesifik manager pengganti, validasi form sisi klien ketika tidak ada peninjau yang dipilih atau manager belum dipilih, serta verifikasi bahwa payload yang dikirim ke API memuat atasanBerhalangan, pilihAtasanPengganti, pilihHrd, dan substituteManagerId secara benar.

**Alasan:** Sesuai keputusan analis untuk C1, C2, dan C5 serta checklist test.branches dan test.ui, komponen form harus diuji secara menyeluruh terkait apa yang ditampilkan saat kondisi berhalangan aktif dan payload apa yang dikirim ke fungsi API submitLeaveRequest.

```tsx
it("shows substitute options when absent checked and validates requirement", async () => {
  const user = userEvent.setup();
  const managers = [{ id: "e-budi", name: "Budi", role: "manager" as const }];
  render(<LeaveRequestForm actorId="e-rina" substituteManagers={managers} onSubmitted={vi.fn()} />);

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");

  const absentCb = screen.getByLabelText(/atasan sedang berhalangan/i);
  await user.click(absentCb);
  expect(screen.getByLabelText(/atasan pengganti/i)).toBeInTheDocument();
  expect(screen.getByLabelText(/hrd/i)).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent(/pilih minimal satu peninjau pengganti/i);
});
```

**Kriteria penerimaan:**

- Form menampilkan kontrol opsi atasan berhalangan dan kontrol kondisional peninjau pengganti/HRD.
- Error validasi muncul saat atasan berhalangan dicentang tanpa memilih peninjau.
- Payload submitLeaveRequest memuat atasanBerhalangan, pilihAtasanPengganti, pilihHrd, dan substituteManagerId.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S13. Uji service pengajuan berhalangan dan pencatatan task review pengganti/HRD

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Perbarui service_test.go untuk menguji: (1) alur Submit saat AtasanBerhalangan bernilai true beserta flag pengganti (C1), (2) eksekusi Review oleh atasan pengganti yang menghasilkan trace event LV-032 (C5), dan (3) eksekusi Review oleh aktor berpekan RoleHRD yang menghasilkan trace event LV-033 (C6), termasuk penolakan aksi bila aktor tidak memiliki izin.

**Alasan:** Sesuai keputusan analis untuk C1, C5, dan C6 serta checklist test.branches dan test.flow pada lapisan aplikasi.

```go
func TestReviewSubstituteAndHRDTraces(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-maya"] = domain.Employee{ID: "e-maya", Name: "Maya", Role: domain.RoleHRD}
	svc := service(store)
	subMgr := "e-budi"
	req, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		AtasanBerhalangan: true, PilihAtasanPengganti: true, PilihHRD: true, SubstituteManagerID: &subMgr,
	})
	if err != nil {
		t.Fatalf("submit: %v", err)
	}
	_, err = svc.Review(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "")
	if err != nil || store.Log[len(store.Log)-1].Trace != domain.TraceReviewSubstitute {
		t.Fatalf("want LV-032 trace, got %+v (err: %v)", store.Log, err)
	}
	_, err = svc.Review(context.Background(), "e-maya", req.ID, domain.DecisionApprove, "")
	if err != nil || store.Log[len(store.Log)-1].Trace != domain.TraceReviewHRD {
		t.Fatalf("want LV-033 trace, got %+v (err: %v)", store.Log, err)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti saat atasan berhalangan berhasil tersimpan dalam store.
- Review oleh atasan pengganti mencatat event dengan trace LV-032.
- Review oleh peninjau HRD mencatat event dengan trace LV-033.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S14. Uji domain logic untuk validasi percabangan inklusif peninjau pengganti dan aturan keputusan peninjauan

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Perbarui unit test domain pada backend/internal/leave/domain/leave_request_test.go dengan menambahkan TestNewRequestInclusiveBranches untuk memvalidasi seluruh kombinasi pilihan pengganti: (1) gagal jika atasan berhalangan tapi tidak memilih keduanya, (2) gagal jika memilih atasan pengganti tanpa id atau id sama dengan pemohon, (3) berhasil jika hanya atasan pengganti dengan id valid, (4) berhasil jika hanya HRD, (5) berhasil jika keduanya dipilih, dan (6) gagal jika pilihan disetel saat atasan tidak berhalangan. Tambahkan pula pengujian aturan agregasi review (C7): pengajuan disetujui hanya jika semua peninjau menyetujui, dan ditolak jika salah satu menolak.

**Alasan:** Memenuhi checklist test.branches untuk keputusan GW-LV-WAKIL-SPLIT (C2) dan checklist test.rule untuk aturan baru C7 pada keputusan 'Cuti disetujui?'.

```go
func TestNewRequestInclusiveBranches(t *testing.T) {
	mgrID := "e-budi"
	cases := []struct {
		name        string
		berhalangan bool
		pengganti   bool
		hrd         bool
		subID       *string
		wantErr     bool
	}{
		{"none selected when absent", true, false, false, nil, true},
		{"substitute only without id", true, true, false, nil, true},
		{"substitute only with id", true, true, false, &mgrID, false},
		{"hrd only", true, false, true, nil, false},
		{"both selected", true, true, true, &mgrID, false},
		{"selection set when not absent", false, true, false, &mgrID, true},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			err := ValidateSubstitute(c.berhalangan, c.pengganti, c.hrd, c.subID, rina.ID)
			if (err != nil) != c.wantErr {
				t.Fatalf("want err %v, got %v", c.wantErr, err)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestInclusiveBranches menguji batas validasi pilihan atasan pengganti dan HRD.
- Pengujian memverifikasi penolakan jika atasan pengganti bernilai sama dengan id pemohon.
- Test mengonfirmasi keputusan persetujuan dan penolakan multi-reviewer sesuai aturan C7.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S15. Uji komponen LeaveReviewPanel untuk tugas peninjauan Atasan Pengganti dan HRD

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Perbarui leave-review-panel.test.tsx untuk memverifikasi perilaku UI pada panel review (LV-032 dan LV-033): memastikan apa yang ditampilkan (hanya tiket yang relevan bagi peran HRD atau Atasan Pengganti yang ditunjuk, serta badge indikator peran) dan apa yang dikirim saat tombol persetujuan atau penolakan diklik oleh peran HRD maupun Atasan Pengganti.

**Alasan:** Memenuhi checklist test.ui dan test.authz untuk penambahan aktivitas baru 'Tinjau sebagai atasan pengganti' (C5) dan 'Tinjau oleh HRD' (C6) serta penambahan lane 'HRD' (C8).

```tsx
it("renders HRD review item with badge and triggers review action", async () => {
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...base, status: "APPROVED" });
  const reqHRD: api.LeaveRequest = {
    ...base,
    id: "r-hrd",
    atasanBerhalangan: true,
    pilihHrd: true,
    pilihAtasanPengganti: false,
  };
  render(<LeaveReviewPanel actorId="e-maya" actorRole="hrd" requests={[reqHRD]} onDecided={vi.fn()} />);

  expect(screen.getByText(/hrd/i)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("e-maya", "r-hrd");
});
```

**Kriteria penerimaan:**

- LeaveReviewPanel menampilkan badge HRD ketika item cuti ditujukan untuk HRD.
- Item peninjauan atasan pengganti hanya muncul jika actorId cocok dengan substituteManagerId.
- Aksi Setujui memanggil API approveLeaveRequest dengan actorId dan requestId yang benar.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S16. Uji endpoint HTTP review oleh HRD dan pemetaan error substitute tidak valid

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Perbarui backend/internal/leave/adapter/http/handler_test.go dengan menambahkan pengujian peninjauan oleh HRD pada endpoint review (/approve dan /reject) dengan aktor berrole HRD (Trace LV-033). Tambahkan juga skenario pada TestErrorsMapToStatusAndCode untuk memastikan submit payload dengan kombinasi peninjau tidak valid menghasilkan status HTTP 400 Bad Request dengan code 'INVALID_SUBSTITUTE'.

**Alasan:** Memenuhi checklist test.flow untuk C6 (endpoint HTTP peninjauan HRD) dan pemetaan error API baru.

```go
func TestApproveByHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-maya"] = domain.Employee{ID: "e-maya", Name: "Maya", Role: domain.RoleHRD}
	h := server(store)

	subBody := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara","atasanBerhalangan":true,"pilihHrd":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", subBody)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-maya", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve by hrd: %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != domain.TraceReviewHRD {
		t.Fatalf("unexpected trace: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Aktor HRD dapat melakukan persetujuan melalui HTTP endpoint dan menghasilkan status 200 OK serta trace LV-033.
- Payload submit yang tidak valid menghasilkan error HTTP 400 dengan kode INVALID_SUBSTITUTE.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S12, S13)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S12, S14)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Perubahan C3 hanya memindahkan titik percabangan keputusan dari keluaran langsung tugas LV-002 menjadi melalui gateway merge [R3] setelah peninjau pengganti/HRD ditambahkan. Opsi aksi 'Setujui' tetap tersedia pada antarmuka peninjau (E14, E22) dan tidak dihapus.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' (DecisionApprove) tidak ditolak atau dihapus dari API (E23, E24, E29), karena alur proses baru tetap memiliki jalur persetujuan yang bermuara pada 'Catat cuti disetujui' setelah melewati gateway keputusan.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Tidak ada guard atau transisi persetujuan yang dihapus; perubahan C3 adalah restrukturisasi routing BPMN yang menggabungkan hasil peninjauan atasan dan peninjau pengganti ke gateway penggabungan [R3] sebelum evaluasi keputusan (E28, E29).)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Status 'APPROVED' dan skema data permintaan cuti tidak diubah atau dihapus (E12), sehingga tidak ada migrasi data untuk rekaman pada cabang ini.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan (approve) tetap valid dan tetap diperlukan karena hasil akhir 'Catat cuti disetujui' tetap dipertahankan pada diagram baru (E18, E25, E26).)
- `REMOVE_BRANCH:LV-002>LV-004` `ui.decision`: tidak berlaku (Perubahan C4 hanya merestrukturisasi alur BPMN di mana penolakan dari 'Tinjau permintaan cuti' tidak lagi langsung mengarah ke 'Catat penolakan cuti' secara sepihak tanpa melewati gateway keputusan penggabungan/evaluasi [R3] ('Cuti disetujui?'). Opsi tolak bagi atasan peninjau tetap ada pada antarmuka peninjauan.)
- `REMOVE_BRANCH:LV-002>LV-004` `api.decision`: tidak berlaku (Nilai keputusan penolakan (reject) tidak dihapus dari sistem karena Atasan maupun peninjau pengganti tetap dapat menolak permintaan cuti melalui API yang ada.)
- `REMOVE_BRANCH:LV-002>LV-004` `state.guard`: tidak berlaku (Guard dan transisi status penolakan tidak dihapus karena status REJECTED dan pencatatan penolakan tetap menjadi bagian dari alur proses melalui gateway keputusan [R3].)
- `REMOVE_BRANCH:LV-002>LV-004` `db.migration`: tidak berlaku (Tidak ada perubahan struktur data atau migrasi yang diperlukan khusus untuk C4 karena data permintaan cuti yang berstatus ditolak tetap valid dan skema tabel tidak berubah akibat perubahan rute ini.)
- `REMOVE_BRANCH:LV-002>LV-004` `test.branches`: tidak berlaku (Branch penolakan cuti tetap ada dan diuji dalam alur bisnis; tidak ada penghapusan test suite penolakan karena penolakan tetap diuji sebagai salah satu hasil peninjauan cuti.)
- `ACTIVITY_ADDED:LV-032` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-032` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-032` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-032` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-032` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-032` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-032` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-032` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-032` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-032` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-032` `test.ui`: ditangani (S12, S15)
- `ACTIVITY_ADDED:LV-033` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-033` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-033` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-033` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-033` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-033` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-033` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-033` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-033` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-033` `test.flow`: ditangani (S13, S16)
- `ACTIVITY_ADDED:LV-033` `test.ui`: ditangani (S15)
- `NOTE_CHANGED:GW-LV-DECISION` `usecase.rule`: ditangani (S4, S5)
- `NOTE_CHANGED:GW-LV-DECISION` `api.validation`: tidak berlaku (Aturan agregasi keputusan peninjau pengganti (Cuti disetujui?) dievaluasi pada layer use case/domain setelah review disubmit, sehingga tidak ada skema validasi request API baru.)
- `NOTE_CHANGED:GW-LV-DECISION` `ui.feedback`: tidak berlaku (Pesan status persetujuan atau penolakan akhir sudah ditangani oleh tampilan keputusan yang sudah ada (status/catatan), tidak memerlukan feedback UI baru khusus untuk aturan agregasi ini.)
- `NOTE_CHANGED:GW-LV-DECISION` `db.data`: tidak berlaku (Penyimpanan keputusan peninjauan pengganti dan evaluasi status akhir dicakup dalam perubahan skema/tabel penugasan peninjau yang ditangani terpisah oleh C2/C5/C6.)
- `NOTE_CHANGED:GW-LV-DECISION` `test.rule`: ditangani (S14)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S10)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S15)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `state.transition`: tidak berlaku (Perubahan C9 hanya menyambungkan 'Tinjau permintaan cuti' ke exclusive merge gateway (GW-LV-HALANGAN-MERGE) sebelum keputusan cuti (GW-LV-DECISION). Transisi status pengajuan cuti secara langsung tidak berubah pada langkah ini karena peninjauan oleh atasan langsung tetap menghasilkan keputusan setujui atau tolak (menuju status APPROVED atau REJECTED seperti yang diatur pada C3/C4/C7).)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `usecase.next`: tidak berlaku (Alur use case untuk peninjauan cuti oleh atasan langsung (Service.Review) sudah mengeksekusi domain.Decide dan menyimpan keputusan (E28, E34). Penyatuan jalur routing (merge XOR) di tingkat diagram BPMN tidak memerlukan penambahan logika kode baru di lapisan use case untuk langkah ini secara tersendiri.)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `test.flow`: tidak berlaku (Pengujian alur keputusan peninjauan oleh atasan langsung sudah tercakup dalam test case eksisting (TestReviewRecordsTheBranchTask di backend/internal/leave/application/service_test.go, E18). Penggabungan cabang routing tanpa kondisi baru pada langkah ini tidak memerlukan perubahan pada file pengujian.)

## Asumsi

- Branch Ya pada 'Atasan berhalangan?' ditentukan oleh nilai boolean atasan_berhalangan yang dikirimkan oleh karyawan pada saat pengajuan.
- Jika pilih_atasan_pengganti dipilih, karyawan juga memilih salah satu atasan/manager yang tersedia sebagai atasan pengganti dalam form pengajuan.
- Bila atasan_berhalangan bernilai false, pengajuan tetap diarahkan ke alur default 'Tinjau permintaan cuti' oleh atasan langsung.
- Perubahan C3 merupakan penyesuaian diagram BPMN di mana keluaran langsung dari LV-002 dialihkan menuju gateway penggabungan [R3] (bersama dengan peninjau pengganti), sementara aksi fungsional menyetujui cuti tetap dipertahankan.
- Perubahan C4 merupakan restrukturisasi graf alur di mana percabangan penolakan dari 'Tinjau permintaan cuti' dialihkan ke gateway penggabungan [R3] (bersama dengan peninjau pengganti) daripada langsung menuju 'Catat penolakan cuti', sehingga fungsionalitas penolakan atasan tetap berjalan seperti semula.
- Atasan pengganti dipilih dari daftar pengguna dengan role manager pada saat pengajuan cuti.
- Bila karyawan memilih atasan pengganti dan HRD sekaligus, masing-masing melakukan tinjauan secara terpisah pada antarmukanya masing-masing.
- Pengguna HRD diidentifikasi melalui kolom role bernilai 'hrd' pada tabel employees dan dikirim via header X-Actor-Id.
- Keputusan dari masing-masing peninjau pengganti dicatat terpisah hingga semua peninjau memberikan keputusan atau ada yang menolak terlebih dahulu.
- Sistem penanganan peran menggunakan nilai string role 'hrd' pada data karyawan (employees).
- Cabang dari 'Tinjau permintaan cuti' menuju gateway penggabungan (GW-LV-HALANGAN-MERGE) tidak mengubah perilaku atau validasi peninjauan standar oleh atasan langsung saat atasan tidak berhalangan.

## Risiko

- Bila kedua peninjau (atasan pengganti dan HRD) dipilih, mekanisme apakah peninjauan memerlukan tabel child reviews terpisah atau cukup peninjauan parsial belum dispesifikasikan secara eksplisit dalam BPMN diagram.
- Jika karyawan memilih kedua peninjau pengganti (atasan pengganti DAN HRD), apakah peninjauan dilakukan secara sekuensial atau paralel dengan persetujuan bertahap di entitas cuti belum dirinci dalam skema penyimpanan tunggal saat ini; implementasi mengasumsikan peninjau pertama yang menolak langsung membatalkan atau salah satu review mencatat keputusan.
- Jika seorang karyawan cuti dan memilih Atasan Pengganti serta HRD sekaligus, apakah keputusan approval di frontend dievaluasi setelah kedua reviewer memutuskan atau perantara status parsial ditampilkan? Spesifikasi menyatakan cuti disetujui jika semua menyetujui dan satu penolakan cukup, yang dievaluasi di level usecase/backend.
- Jika kedua peninjau (atasan pengganti dan HRD) dipilih pada pengajuan yang sama, BPMN menyatakan bahwa 'semua peninjau yang dipilih harus menyetujui'. Perlu dipastikan implementasi database/state menangani status peninjauan paralel/sekuensial tanpa race condition bila kedua peninjau melakukan review secara bersamaan.
- Pada BPMN tidak dispesifikasikan apakah saat kedua peninjau pengganti dipilih (Atasan Pengganti dan HRD), mereka harus meninjau secara sekuensial atau boleh paralel; implementasi skema menyediakannya secara independen tanpa batas urutan.
- BPMN tidak menjelaskan apakah penolakan langsung mengubah status akhir pengajuan menjadi REJECTED sebelum peninjau lain memberikan review jika kedua peninjau dipilih; usecase menghentikan pengajuan begitu penolakan pertama masuk sesuai aturan 'Satu penolakan cukup untuk menolak'.
- Jika kedua peninjau pengganti dipilih dan peninjau pertama menyetujui sementara permohonan menunggu peninjau kedua, diperlukan kejelasan di diagram BPMN apakah peninjau pertama diperbolehkan mengubah keputusannya sebelum evaluasi final di gateway R3.
- Bila seorang HRD mengajukan cuti dengan mencentang peninjau HRD, apakah verifikasi pencegahan self-review otomatis membatasi akun HRD tersebut sehingga peninjauan wajib dilakukan oleh personel HRD lain.
- Apakah atasan pengganti boleh meninjau jika karyawan yang mengajukan adalah dirinya sendiri? Sudah ditangani dengan validasi subID != empID, namun perlu dikonfirmasi jika ada skenario delegasi melingkar.
- Penanganan race condition pada usecase agregasi keputusan peninjau jika atasan pengganti dan HRD melakukan tinjauan secara bersamaan.
- Ketidaksesuaian antarmuka jika pengguna memiliki peran HRD sekaligus atasan pengganti yang ditunjuk pada tiket yang sama.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.Submit`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.submit`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::reviewLeaveRequest`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestInclusiveBranches`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestApproveByHRD`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 19 calls · 212589 tokens · 194 s
