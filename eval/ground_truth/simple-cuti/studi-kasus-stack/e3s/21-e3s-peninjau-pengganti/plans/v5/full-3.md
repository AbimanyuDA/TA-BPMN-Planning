# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 05:45 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan alur pengajuan cuti baru yang mendukung kondisi atasan berhalangan dengan peninjau pengganti (atasan pengganti dan/atau HRD). Perubahan mencakup penambahan migrasi skema database, penyesuaian domain model dan logika evaluasi penggabungan keputusan [R3], pembaruan handler dan API, serta antarmuka form pengajuan dan panel peninjauan cuti beserta pengujian unitnya.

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

- **Perlu dikonfirmasi**: Apakah atasan pengganti dapat melihat catatan pengajuan sebelum memutuskan jika ada tinjauan paralel oleh HRD?
- **Perlu dikonfirmasi**: Bagaimana mekanisme penggabungan keputusan pada join R2 jika peninjau memilih 'keduanya' (atasan pengganti dan HRD): apakah status permintaan tetap 'Menunggu' sampai kedua belah pihak memutuskan, dan di mana status persetujuan parsial disimpan sebelum keputusan final tercapai?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5, S6, S7 | S8, S9 | S13, S14 |
| Tinjau sebagai atasan pengganti · `ADD_DECISION` | - | S5, S6, S7 | S8, S9 | S13, S15 |
| Tinjau sebagai atasan pengganti · `STACK_FORMED` | S1, S2 | S3, S5, S6, S7 | S8, S10, S12 | S13, S14, S15, S16, S17 |
| Tinjau sebagai atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S11, S12 | S14, S16, S17 |
| Tinjau oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S11, S12 | S14, S17 |
| Cuti disetujui? · `NOTE_CHANGED` | - | S5, S6 | - | S15 |
| HRD · `LANE_ADDED` | S1, S2 | - | S8, S10 | S17 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi database untuk peninjau pengganti dan peran HRD

**CREATE** `backend/migrations/000003_substitute_and_hrd_review.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Menambahkan peran 'hrd' pada check constraint tabel employees, menambahkan kolom untuk peninjau pengganti (atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, substitute_manager_id, hrd_reviewer_id, substitute_note, hrd_note, substitute_decision, hrd_decision) pada tabel leave_requests, serta menyisipkan data seed akun demo HRD.

**Alasan:** Perubahan alur stack XOR-OR (C5), penambahan tugas peninjauan atasan pengganti (C6), penugasan HRD (C7), serta lane baru HRD (C9) membutuhkan skema penyimpanan data review ganda/paralel dan validasi role HRD di tabel employees.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN atasan_berhalangan BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN pilih_atasan_pengganti BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN pilih_hrd BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_manager_id TEXT REFERENCES employees (id),
    ADD COLUMN substitute_decision TEXT CHECK (substitute_decision IN ('setujui', 'tolak') OR substitute_decision IS NULL),
    ADD COLUMN substitute_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN hrd_reviewer_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_decision TEXT CHECK (hrd_decision IN ('setujui', 'tolak') OR hrd_decision IS NULL),
    ADD COLUMN hrd_note TEXT NOT NULL DEFAULT '';

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti', 'hrd');
```

**Kriteria penerimaan:**

- Migrasi 000003_substitute_and_hrd_review.up.sql dapat dieksekusi tanpa galat pada database PostgreSQL.
- Role 'hrd' diizinkan pada tabel employees dan record demo 'e-siti' tersimpan dengan role 'hrd'.
- Kolom atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, substitute_manager_id, dan hrd_reviewer_id berhasil ditambahkan pada leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk peninjau pengganti dan peran HRD

**CREATE** `backend/migrations/000003_substitute_and_hrd_review.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Menghapus akun demo HRD, menghapus kolom-kolom peninjau pengganti dan HRD dari leave_requests, serta mengembalikan constraint role employees ke semula ('employee', 'manager').

**Alasan:** Menjaga konsistensi siklus hidup migrasi database agar dapat di-revert secara bersih sesuai konvensi golang-migrate proyek.

```sql
DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS hrd_note,
    DROP COLUMN IF EXISTS hrd_decision,
    DROP COLUMN IF EXISTS hrd_reviewer_id,
    DROP COLUMN IF EXISTS substitute_note,
    DROP COLUMN IF EXISTS substitute_decision,
    DROP COLUMN IF EXISTS substitute_manager_id,
    DROP COLUMN IF EXISTS pilih_hrd,
    DROP COLUMN IF EXISTS pilih_atasan_pengganti,
    DROP COLUMN IF EXISTS atasan_berhalangan;

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi rollback 000003_substitute_and_hrd_review.down.sql dapat dieksekusi tanpa galat.
- Kolom-kolom peninjauan pengganti terhapus dari leave_requests dan record demo HRD terhapus.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S3. Perbarui fungsi Create di Store untuk menyimpan konfigurasi atasan berhalangan dan peninjau pengganti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Modifikasi query SQL INSERT pada fungsi Create agar menyimpan kolom atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id dari entitas domain LeaveRequest ke tabel leave_requests.

**Alasan:** Sesuai keputusan C5 dan alur baru, saat karyawan memilih atasan berhalangan, data peninjau pengganti (atasan pengganti dan/atau HRD) harus disimpan saat pengajuan cuti dibuat.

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
		return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
	})
	if err != nil {
		return domain.LeaveRequest{}, fmt.Errorf("create leave request: %w", err)
	}
	return created, nil
}
```

**Kriteria penerimaan:**

- Fungsi Create menyimpan nilai atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id dengan benar.
- Data permintaan cuti baru berhasil di-insert ke PostgreSQL beserta event log pertamanya.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S4. Perbarui fungsi SaveDecision di Store untuk mendukung keputusan peninjauan majemuk atau parsial

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · disimpulkan · 90%

Menyesuaikan SaveDecision atau menyediakan penanganan penyimpanan keputusan peninjauan dari atasan pengganti dan HRD pada tabel leave_requests, mencatat peninjau dan status keputusan masing-masing peran, serta mengupdate status akhir jika syarat evaluasi terpenuhi.

**Alasan:** Sesuai C6 dan C7, peninjauan dapat dilakukan oleh atasan pengganti dan HRD secara terpisah. Query penyimpanan keputusan harus mengakomodasi penyimpanan keputusan per cabang peninjau.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    substitute_decision = $6, substitute_note = $7,
    hrd_reviewer_id = $8, hrd_decision = $9, hrd_note = $10
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.SubstituteDecision, req.SubstituteNote,
			req.HRDReviewerID, req.HRDDecision, req.HRDNote)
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

- SaveDecision mampu memperbarui data review atasan utama, atasan pengganti, maupun HRD.
- Menghasilkan error domain.ErrConflict jika status cuti bukan lagi 'SUBMITTED' (concurrency guard tetap berlaku).

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S5. Perbarui model domain, aturan pembuatan pengajuan, dan evaluasi keputusan review peninjau pengganti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S1, S2, S3, S4

Menambahkan RoleHRD ('hrd'), konstanta trace peninjauan LV-032 dan LV-033, error domain (ErrSubstituteRequired, ErrInvalidSubstituteChoice), serta field-field peninjau pengganti pada struct LeaveRequest (AtasanBerhalangan, PilihAtasanPengganti, PilihHRD, SubstituteManagerID, SubstituteDecision, SubstituteNote, HRDReviewerID, HRDDecision, HRDNote). Memperbarui fungsi NewRequest untuk memvalidasi pilihan percabangan jika AtasanBerhalangan bernilai true (minimal salah satu dari PilihAtasanPengganti atau PilihHRD harus true; jika PilihAtasanPengganti true maka SubstituteManagerID tidak boleh kosong). Memperbarui fungsi Decide agar mendukung peninjauan langsung oleh manajer (LV-002), peninjauan oleh atasan pengganti (LV-032), dan peninjauan oleh HRD (LV-033), serta mengimplementasikan aturan gateway penggabungan [R3]: jika peninjau pengganti digunakan, pengajuan disetujui hanya bila seluruh peninjau yang ditugaskan telah menyetujui, dan satu penolakan langsung berakibat status StatusRejected.

**Alasan:** Sesuai keputusan arsitektur C1, C2, C5, C6, C7, dan C8, domain harus mengawal integritas pilihan peninjau pengganti dan mengevaluasi hasil keputusan majemuk/parsial sesuai proses bisnis baru.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit            = "LV-001"
	TraceSubstituteReview  = "LV-032"
	TraceHRDReview         = "LV-033"
	TraceApprove           = "LV-003"
	TraceReject            = "LV-004"
)

var (
	ErrInvalidSubstituteChoice = errors.New("pilihan peninjau pengganti tidak valid")
	ErrSubstituteRequired      = errors.New("atasan pengganti wajib dipilih")
)

// Pada struct LeaveRequest tambahkan:
// AtasanBerhalangan, PilihAtasanPengganti, PilihHRD bool
// SubstituteManagerID, SubstituteDecision, SubstituteNote string
// HRDReviewerID, HRDDecision, HRDNote string
```

**Kriteria penerimaan:**

- NewRequest menolak pengajuan jika AtasanBerhalangan=true namun kedua opsi peninjau bernilai false dengan ErrInvalidSubstituteChoice
- NewRequest menolak jika PilihAtasanPengganti=true tanpa menyertakan SubstituteManagerID dengan ErrSubstituteRequired
- Decide mengizinkan RoleHRD melakukan review jika PilihHRD=true
- Decide mengizinkan atasan pengganti yang ditunjuk melakukan review jika PilihAtasanPengganti=true
- Decide mengubah status menjadi StatusApproved hanya jika semua peninjau yang dipilih menyetujui, atau langsung StatusRejected jika salah satu menolak

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S6. Perbarui use case SubmitInput, Submit, dan Review untuk peninjauan pengganti

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S1, S2, S3, S4

Menambahkan field AtasanBerhalangan, PilihAtasanPengganti, PilihHRD, dan SubstituteManagerID pada struct SubmitInput. Menyesuaikan metode Submit untuk meneruskan konfigurasi tersebut ke domain.NewRequest dan menyimpannya. Memperbarui metode Review agar menentukan trace task yang sesuai (TraceSubstituteReview jika peninjau adalah atasan pengganti, TraceHRDReview jika HRD, atau TraceApprove/TraceReject untuk review langsung), memvalidasi status melalui domain.Decide, dan memanggil Store.SaveDecision.

**Alasan:** Use case bertindak sebagai orkestrator yang menjembatani data request dan pemanggilan domain logic untuk aturan inclusive review sesuai C1, C2, C5, C6, C7, C8.

```go
type SubmitInput struct {
	StartDate            string `json:"start_date"`
	EndDate              string `json:"end_date"`
	Reason               string `json:"reason"`
	AtasanBerhalangan    bool   `json:"atasan_berhalangan"`
	PilihAtasanPengganti bool   `json:"pilih_atasan_pengganti"`
	PilihHRD             bool   `json:"pilih_hrd"`
	SubstituteManagerID  string `json:"substitute_manager_id"`
}

// Pada Review, tentukan trace berdasarkan peran peninjau:
// trace := domain.TraceApprove
// if req.AtasanBerhalangan && reviewer.Role == domain.RoleHRD { trace = domain.TraceHRDReview }
// else if req.AtasanBerhalangan && reviewer.ID == req.SubstituteManagerID { trace = domain.TraceSubstituteReview }
```

**Kriteria penerimaan:**

- Service.Submit menyimpan data atasan berhalangan dan peninjau pengganti ke database
- Service.Review mengeksekusi peninjauan untuk atasan pengganti maupun HRD
- Peninjauan yang ditolak atau disetujui menghasilkan catatan audit event dengan trace LV-032 atau LV-033 jika via pengganti

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S7. Perbarui HTTP handler submit, approve, reject, dan mapping error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S5, S6

Memperbarui binding struct SubmitInput pada handler HTTP untuk membaca atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id. Menambahkan pemetaan error domain domain.ErrInvalidSubstituteChoice dan domain.ErrSubstituteRequired ke status HTTP 422 (Unprocessable Entity). Memastikan endpoint approve dan reject dapat diakses serta mengotorisasi aktor berstatus HRD atau atasan pengganti.

**Alasan:** Endpoint HTTP harus mengizinkan peran HRD dan atasan pengganti untuk memanggil /approve dan /reject serta memvalidasi payload pengajuan cuti sesuai C1, C2, C5, C6, C7.

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	// existing mappings...
	{domain.ErrInvalidSubstituteChoice, http.StatusUnprocessableEntity, problem{"INVALID_SUBSTITUTE_CHOICE", "Pilih minimal satu peninjau pengganti."}},
	{domain.ErrSubstituteRequired, http.StatusUnprocessableEntity, problem{"SUBSTITUTE_MANAGER_REQUIRED", "Atasan pengganti wajib dipilih."}},
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests dengan atasan_berhalangan=true tanpa peninjau pengganti mengembalikan 422 INVALID_SUBSTITUTE_CHOICE
- POST /api/v1/leave-requests/{id}/approve dan reject berhasil dieksekusi oleh pengguna berrole hrd dan manager pengganti

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui tipe Role, LeaveRequestInput, dan LeaveRequest di client frontend

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S5, S6

Memperbarui tipe Role agar mencakup 'hrd'. Memperbarui tipe LeaveRequestInput pada frontend agar mendukung atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id. Menambahkan field-field peninjau pengganti dan keputusan pada interface LeaveRequest agar komponen antarmuka dapat membaca status dan riwayat review pengganti.

**Alasan:** Frontend client memerlukan keselarasan tipe dan parameter request untuk mendukung alur peninjau pengganti dan lane baru HRD sesuai C1, C2, C5, C7, C9.

```ts
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  atasan_berhalangan?: boolean;
  pilih_atasan_pengganti?: boolean;
  pilih_hrd?: boolean;
  substitute_manager_id?: string;
}

export interface LeaveRequest {
  id: string;
  // existing fields...
  atasan_berhalangan: boolean;
  pilih_atasan_pengganti: boolean;
  pilih_hrd: boolean;
  substitute_manager_id?: string;
  substitute_decision?: "setujui" | "tolak" | null;
  substitute_note?: string;
  hrd_reviewer_id?: string;
  hrd_decision?: "setujui" | "tolak" | null;
  hrd_note?: string;
}
```

**Kriteria penerimaan:**

- Tipe Role mengizinkan nilai 'hrd'
- Fungsi submitLeaveRequest dapat mengirimkan atasan_berhalangan dan rincian peninjau pengganti tanpa type error
- Interface LeaveRequest menyediakan data status peninjau pengganti dan catatan HRD/atasan pengganti

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S9. Perbarui form pengajuan cuti dengan opsi atasan berhalangan dan pemilihan peninjau pengganti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 98%

Bergantung pada: S7, S8

Menambahkan kontrol input dan state untuk 'Atasan berhalangan' (checkbox). Ketika dicentang, antarmuka memunculkan opsi peninjau pengganti: checkbox 'Atasan pengganti' beserta pilihan dropdown manajer pengganti (menerima prop managers yang difilter di luar aktor saat ini), dan checkbox 'HRD'. Menambahkan validasi lokal sebelum pengiriman: jika atasan berhalangan aktif, minimal salah satu peninjau pengganti harus dipilih; jika atasan pengganti dicentang, nilai dropdown atasan pengganti tidak boleh kosong. Mengirimkan payload LeaveRequestInput lengkap (start_date, end_date, reason, atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, substitute_manager_id) ke fungsi submitLeaveRequest.

**Alasan:** Sesuai keputusan gateway GW-LV-HALANGAN (C1) dan GW-LV-WAKIL-SPLIT (C2), karyawan menandai saat mengajukan bila atasan berhalangan dan memilih peninjau pengganti (atasan pengganti, HRD, atau keduanya) minimal satu.

```tsx
export function LeaveRequestForm({ actorId, managers = [], onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [atasanBerhalangan, setAtasanBerhalangan] = useState(false);
  const [pilihAtasanPengganti, setPilihAtasanPengganti] = useState(false);
  const [substituteManagerId, setSubstituteManagerId] = useState("");
  const [pilihHrd, setPilihHrd] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) return setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
    if (atasanBerhalangan) {
      if (!pilihAtasanPengganti && !pilihHrd) return setError("Pilih minimal satu peninjau pengganti.");
      if (pilihAtasanPengganti && !substituteManagerId) return setError("Atasan pengganti wajib dipilih.");
    }
    try {
      const created = await submitLeaveRequest(actorId, {
        start_date: startDate,
        end_date: endDate,
        reason,
        atasan_berhalangan: atasanBerhalangan,
        pilih_atasan_pengganti: pilihAtasanPengganti,
        pilih_hrd: pilihHrd,
        substitute_manager_id: pilihAtasanPengganti ? substituteManagerId : undefined,
      });
      onSubmitted(created);
    } catch (e) { setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim."); }
  }
```

**Kriteria penerimaan:**

- Checkbox atasan berhalangan menampilkan opsi peninjau pengganti ketika dicentang.
- Form menolak submit dan menampilkan pesan kesalahan jika atasan berhalangan dicentang namun tidak ada peninjau yang dipilih atau manajer pengganti belum dipilih.
- Payload pengajuan membawa atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S10. Sesuaikan workspace untuk mendukung peran HRD dan passing daftar manager ke form

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 98%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S7, S8

Memperbarui LeaveWorkspace untuk mengenali peran HRD ('hrd'). Pengguna dengan peran 'hrd' atau 'manager' dapat melihat panel peninjauan cuti (LeaveReviewPanel) dengan prop actorRole masing-masing. Meneruskan daftar manager yang valid (selain aktor saat ini) ke komponen LeaveRequestForm.

**Alasan:** Mendukung penambahan jalur peran HRD (C9) dan penyediaan data manajer untuk kontrol pemilihan peninjau (C5).

```tsx
const actor = employees.find((e) => e.id === actorId);
const isManager = actor?.role === "manager";
const isHRD = actor?.role === "hrd";
const canReview = isManager || isHRD;
const availableManagers = employees.filter((e) => e.role === "manager" && e.id !== actorId);

return (
  <main className="leave-page">
    {/* ...header and actor selector... */}
    <div className="leave-grid">
      <LeaveRequestForm actorId={actorId} managers={availableManagers} onSubmitted={reload} />
      <div>
        {canReview && <LeaveReviewPanel actorId={actorId} actorRole={actor?.role} requests={requests} onDecided={reload} />}
        <LeaveList title="Permintaan saya" requests={myRequests} />
      </div>
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Pengguna dengan peran HRD dapat dipilih pada dropdown 'Masuk sebagai'.
- Panel peninjauan cuti muncul ketika peran aktif adalah manager atau HRD.
- Daftar manager selain aktor yang sedang aktif diteruskan ke LeaveRequestForm.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/app/page.tsx:3-5` (exemplar)
- `frontend/app/cuti/page.tsx:3-5` (exemplar)

#### S11. Perbarui filter antrean pada LeaveReviewPanel untuk atasan pengganti dan HRD

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 98%

Bergantung pada: S7, S8

Memperbarui LeaveReviewPanel untuk menerima prop actorRole ('employee' | 'manager' | 'hrd'). Menyaring pengajuan cuti yang berstatus 'SUBMITTED' dan bukan milik aktor: jika aktor adalah HRD, hanya tampilkan pengajuan dengan atasan_berhalangan = true, pilih_hrd = true, dan belum diputuskan oleh HRD (hrd_decision null); jika aktor adalah manajer, tampilkan pengajuan langsung (atasan_berhalangan = false) ATAU pengajuan dengan atasan_berhalangan = true di mana substitusi ditugaskan kepadanya (substitute_manager_id == actorId) dan belum diputuskan (substitute_decision null). Memberikan label indikator peran peninjauan ('Tinjau sebagai Atasan Pengganti' atau 'Tinjau oleh HRD').

**Alasan:** Mengimplementasikan task baru LV-032 (Tinjau sebagai atasan pengganti) dan LV-033 (Tinjau oleh HRD) pada antarmuka peninjauan.

```tsx
interface LeaveReviewPanelProps {
  actorId: string;
  actorRole?: Role;
  requests: LeaveRequest[];
  onDecided: (req: LeaveRequest) => void;
}

export function LeaveReviewPanel({ actorId, actorRole, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => {
    if (r.status !== "SUBMITTED" || r.employeeId === actorId) return false;
    if (actorRole === "hrd") {
      return r.atasan_berhalangan && r.pilih_hrd && !r.hrd_decision;
    }
    if (actorRole === "manager") {
      if (!r.atasan_berhalangan) return true;
      return r.pilih_atasan_pengganti && r.substitute_manager_id === actorId && !r.substitute_decision;
    }
    return false;
  });
  // ...render listitem with badge role...
}
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD hanya melihat permintaan cuti yang menandai HRD sebagai peninjau pengganti dan belum diputuskan.
- Aktor manajer melihat permintaan pengganti yang ditugaskan kepadanya bila atasan berhalangan.
- Label status peninjau pengganti dan HRD ditampilkan pada tiap item ulasan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/lib/api.ts:68-70` (baseline)
- `frontend/lib/api.ts:73-78` (baseline)

#### S12. Tambahkan tata letak dan gaya komponen peninjau pengganti dan lencana peran review

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 98%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S10, S11

Menambahkan styling CSS pada leave.css untuk kontrol pemilihan peninjau pengganti di form pengajuan (kontainer leave-form__substitute, leave-form__checkbox-label, leave-form__substitute-options) serta gaya badge peran peninjauan pada panel review (leave-review__badge, leave-review__badge--substitute, leave-review__badge--hrd) dengan memanfaatkan CSS token warna dan radius yang ada.

**Alasan:** Menyediakan visualisasi terstruktur untuk pilihan peninjau pengganti pada form (C5) serta lencana identitas peninjauan pada layar task review LV-032 dan LV-033 (C6, C7).

```css
.leave-form__substitute {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
  border: 1px solid var(--color-line);
}
.leave-form__checkbox-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}
.leave-form__substitute-options {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-left: 20px;
}
.leave-review__badge {
  display: inline-block;
  padding: 2px 8px;
  font-size: 0.75rem;
  font-weight: 600;
  border-radius: var(--radius);
  margin-bottom: 4px;
}
.leave-review__badge--substitute {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
.leave-review__badge--hrd {
  background: var(--color-approved-bg);
  color: var(--color-approved);
}
```

**Kriteria penerimaan:**

- Kontrol atasan berhalangan dan pilihan peninjau pengganti memiliki jarak, batas, dan padding yang rapi sesuai token tema.
- Badge peninjau atasan pengganti dan HRD pada review panel memiliki warna latar dan tipografi yang jelas.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Uji interaksi form pengajuan untuk atasan berhalangan dan peninjau pengganti

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S12

Menambahkan unit test pada frontend/features/leave/leave-request-form.test.tsx: 1. Memverifikasi bahwa mencentang opsi 'Atasan berhalangan' memunculkan opsi checkbox peninjau (atasan pengganti dan HRD). 2. Memvalidasi bahwa jika atasan berhalangan dipilih tanpa memilih peninjau pengganti, form menampilkan error 'Pilih minimal satu peninjau pengganti.' dan tidak memanggil API submitLeaveRequest. 3. Memvalidasi bahwa jika opsi atasan pengganti dicentang tanpa memilih manager di dropdown, muncul error 'Atasan pengganti wajib dipilih.'. 4. Memverifikasi pemanggilan submitLeaveRequest membawa payload atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id secara benar.

**Alasan:** Sesuai keputusan analis untuk C1, C2, dan C5 (test.branches, test.combinations, test.ui), form pengajuan cuti harus diuji perilakunya saat percabangan atasan berhalangan diaktifkan.

```tsx
it("validates substitute reviewers when manager is unavailable and submits valid payload", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue({ id: "r2" } as any);
  const managers = [{ id: "e-budi", name: "Budi", role: "manager" as const }];
  const user = userEvent.setup();
  render(<LeaveRequestForm actorId="e-rina" managers={managers} onSubmitted={vi.fn()} />);
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Cuti darurat");
  await user.click(screen.getByLabelText(/Atasan berhalangan/i));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Pilih minimal satu peninjau pengganti.");
  await user.click(screen.getByLabelText(/HRD/i));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    atasan_berhalangan: true, pilih_hrd: true, pilih_atasan_pengganti: false
  }));
});
```

**Kriteria penerimaan:**

- Test lulus saat menjalankan `vitest run frontend/features/leave/leave-request-form.test.tsx`.
- Error validasi muncul jika checkbox atasan berhalangan aktif namun tidak ada peninjau yang dipilih.
- submitLeaveRequest terpanggil dengan atribut atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan substitute_manager_id.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S14. Uji pencatatan trace event pada usecase Submit dan Review untuk peninjau pengganti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S12

Menambahkan test case pada application/service_test.go: 1. Pada TestSubmitStoresTheRequestWithItsTrace, memverifikasi submit dengan konfigurasi AtasanBerhalangan=true tersimpan dan mencatat trace LV-001. 2. Pada TestReviewRecordsTheBranchTask, menambahkan skenario peninjauan oleh Atasan Pengganti yang mencatat event trace TraceSubstituteReview (LV-032) dan peninjauan oleh HRD yang mencatat event trace TraceHRDReview (LV-033). 3. Memastikan leavetest.Store menyertakan user HRD 'e-siti'.

**Alasan:** Sesuai keputusan analis untuk C1, C5, C6, dan C7 (test.branches, test.combinations, test.flow) guna memastikan alur peninjauan baru mencatat trace task LV-032 dan LV-033.

```go
func TestReviewBySubstituteAndHRDTraces(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	svc := service(store)
	created, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		AtasanBerhalangan: true, PilihAtasanPengganti: true, SubstituteManagerID: "e-budi",
		PilihHRD: true,
	})
	if err != nil { t.Fatalf("submit: %v", err) }
	_, err = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil || store.Log[len(store.Log)-1].Trace != domain.TraceSubstituteReview {
		t.Fatalf("want LV-032 trace, got %+v", store.Log)
	}
	_, err = svc.Review(context.Background(), "e-siti", created.ID, domain.DecisionApprove, "")
	if err != nil || store.Log[len(store.Log)-1].Trace != domain.TraceHRDReview {
		t.Fatalf("want LV-033 trace, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Test lulus saat menjalankan `go test ./internal/leave/application/...`.
- Store mencatat trace TraceSubstituteReview (LV-032) saat atasan pengganti melakukan peninjauan.
- Store mencatat trace TraceHRDReview (LV-033) saat HRD melakukan peninjauan.

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S15. Uji validasi domain NewRequest dan aturan keputusan gateway [R3]

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S12

Menambahkan unit test pada domain/leave_request_test.go untuk menguji: 1. Pembuatan request saat AtasanBerhalangan=true menolak kombinasi tanpa peninjau dengan ErrInvalidSubstituteChoice. 2. Pembuatan request saat PilihAtasanPengganti=true menolak tanpa SubstituteManagerID dengan ErrSubstituteRequired. 3. Pembuatan request sukses untuk ketiga kombinasi valid (hanya atasan pengganti, hanya HRD, atau keduanya). 4. Evaluasi aturan gateway [R3] pada fungsi Decide: jika peninjau pengganti dipilih keduanya, permintaan disetujui hanya bila kedua peninjau menyetujui, dan satu penolakan langsung mengubah status menjadi StatusRejected.

**Alasan:** Sesuai keputusan analis untuk C2 (test.branches), C5 (test.combinations), dan C8 (test.rule) terkait validasi input cabang OR dan implementasi evaluasi keputusan gabungan.

```go
func TestSubstituteValidationAndJointApprovalRule(t *testing.T) {
	_, err := NewRequest(rina, day(17), day(19), "Acara", now, true, false, false, "")
	if !errors.Is(err, ErrInvalidSubstituteChoice) {
		t.Fatalf("want ErrInvalidSubstituteChoice, got %v", err)
	}
	req, err := NewRequest(rina, day(17), day(19), "Acara", now, true, true, true, budi.ID)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	sitiHRD := Employee{ID: "e-siti", Name: "Siti", Role: RoleHRD}
	decided, err := Decide(req, sitiHRD, DecisionReject, "Ditolak HRD", now)
	if err != nil || decided.Status != StatusRejected {
		t.Fatalf("satu penolakan dari HRD harus membuat status StatusRejected, got %v", decided.Status)
	}
}
```

**Kriteria penerimaan:**

- Test lulus saat menjalankan `go test ./internal/leave/domain/...`.
- ErrInvalidSubstituteChoice dikembalikan bila AtasanBerhalangan=true tetapi kedua pilihan false.
- Status berubah menjadi StatusRejected jika salah satu peninjau pengganti menolak.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S16. Perbarui handler_test untuk endpoint submit peninjau pengganti dan otorisasi review

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S12

Menyesuaikan payload dan assertions di handler_test.go: 1. Memperbarui TestErrorsMapToStatusAndCode untuk menambahkan skenario validasi HTTP 422: INVALID_SUBSTITUTE_CHOICE (ketika atasan_berhalangan true tetapi peninjau pengganti kosong) dan SUBSTITUTE_MANAGER_REQUIRED (ketika pilih_atasan_pengganti true namun substitute_manager_id kosong). 2. Menambahkan skenario test HTTP endpoint /approve dan /reject ketika dipanggil oleh atasan pengganti atau aktor peran HRD.

**Alasan:** Sesuai keputusan analis untuk C5 dan C6 (test.existing, test.flow) untuk memastikan kontrak API HTTP endpoint mencakup peninjau pengganti.

```go
// Tambahkan kasus pada TestErrorsMapToStatusAndCode di handler_test.go:
{"empty substitute choice", "POST", "/api/v1/leave-requests", "e-rina",
	`{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"x","atasan_berhalangan":true,"pilih_atasan_pengganti":false,"pilih_hrd":false}`,
	http.StatusUnprocessableEntity, "INVALID_SUBSTITUTE_CHOICE"},
{"missing substitute manager", "POST", "/api/v1/leave-requests", "e-rina",
	`{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"x","atasan_berhalangan":true,"pilih_atasan_pengganti":true,"substitute_manager_id":""}`,
	http.StatusUnprocessableEntity, "SUBSTITUTE_MANAGER_REQUIRED"},
```

**Kriteria penerimaan:**

- Test lulus saat menjalankan `go test ./internal/leave/adapter/http/...`.
- Request POST /api/v1/leave-requests dengan atasan berhalangan tanpa opsi peninjau menghasilkan status HTTP 422 dan code INVALID_SUBSTITUTE_CHOICE.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S17. Uji komponen panel review untuk atasan pengganti dan HRD

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S12

Memperbarui dan menambahkan test case pada frontend/features/leave/leave-review-panel.test.tsx: 1. Memverifikasi pengujian tampilan UI untuk Atasan Pengganti (LV-032, C6 test.ui): manajer yang ditugaskan sebagai substitute_manager_id melihat pengajuan cuti dengan label/badge 'Atasan Pengganti', serta tombol Setujui dan Tolak mengirimkan permintaan review yang sesuai. 2. Memverifikasi pengujian tampilan UI untuk HRD (LV-033, C7 test.ui): aktor dengan peran HRD melihat pengajuan yang dialihkan ke HRD dengan badge 'HRD', serta dapat mengirimkan keputusan review. 3. Memverifikasi otorisasi/akses peran (C9 test.authz): pengguna HRD hanya melihat pengajuan dengan pilih_hrd = true dan manajer yang bukan atasan pengganti tidak melihat pengajuan tersebut.

**Alasan:** Sesuai keputusan analis untuk C5, C6 (test.ui), C7 (test.ui), dan C9 (test.authz), serta menjawab temuan review agar test.ui untuk LV-032 (Tinjau sebagai atasan pengganti) dicakup secara tuntas.

```tsx
it("displays review item for substitute manager and submits approval", async () => {
  const subRequest: api.LeaveRequest = {
    ...base,
    id: "r-sub",
    atasan_berhalangan: true,
    pilih_atasan_pengganti: true,
    substitute_manager_id: "e-budi",
    substitute_decision: null,
  };
  const approve = vi.spyOn(api, "approveLeaveRequest").mockResolvedValue({ ...subRequest, status: "APPROVED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" actorRole="manager" requests={[subRequest]} onDecided={onDecided} />);
  expect(screen.getByRole("listitem")).toBeInTheDocument();
  expect(screen.getByText(/Atasan Pengganti/i)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Setujui" }));
  expect(approve).toHaveBeenCalledWith("e-budi", "r-sub");
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Test lulus saat menjalankan `vitest run frontend/features/leave/leave-review-panel.test.tsx`.
- Komponen menampilkan badge 'Atasan Pengganti' saat manajer ditugaskan sebagai substitute_manager_id.
- Komponen menampilkan badge 'HRD' saat aktor memiliki peran HRD dan pilih_hrd = true.
- Aksi klik 'Setujui' memanggil approveLeaveRequest dengan ID aktor dan request yang benar.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `ui.decision`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S13, S14)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S5)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S13, S15)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Perubahan C3 hanya memindahkan routing keluar dari tugas 'Tinjau permintaan cuti' ke exclusive join/merge gateway [R3] sebelum keputusan 'Cuti disetujui?'. Pilihan aksi setujui di UI tetap ada bagi peninjau.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' tidak ditolak atau dihapus dari sistem; keputusan tersebut tetap valid dan dievaluasi pada gateway bersama setelah proses review.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Transisi status dan guard untuk persetujuan cuti tidak dihapus, melainkan diarahkan kembali melalui evaluasi gateway [R3] yang menggabungkan hasil peninjauan atasan dan peninjau pengganti.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada data yang perlu dimigrasi atau dihapus karena pencatatan cuti disetujui tetap menggunakan status dan tabel yang ada.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian cabang persetujuan tidak dihapus karena alur persetujuan masih berjalan melalui gateway keputusan [R3] menuju 'Catat cuti disetujui'.)
- `REMOVE_BRANCH:LV-002>LV-004` `ui.decision`: tidak berlaku (Opsi penolakan pada UI tidak dihapus. Pada flow BPMN baru, keputusan penolakan ('Ditolak') tetap tersedia setelah merge R3 menuju 'Catat penolakan cuti'; perubahan C4 hanya restrukturisasi diagram routing di mana cabang langsung dari 'Tinjau permintaan cuti' ke 'Catat penolakan cuti' dipindahkan ke gateway gabungan R3 ('Cuti disetujui?').)
- `REMOVE_BRANCH:LV-002>LV-004` `api.decision`: tidak berlaku (Keputusan penolakan ('reject') tidak ditolak atau dihilangkan dari API, melainkan tetap didukung oleh endpoint review dan domain logic untuk menghasilkan status penolakan setelah gateway evaluasi.)
- `REMOVE_BRANCH:LV-002>LV-004` `state.guard`: tidak berlaku (Tidak ada guard atau transisi status penolakan yang dihapus dari state machine/domain model; hasil penolakan tetap valid dan bertransisi ke status REJECTED.)
- `REMOVE_BRANCH:LV-002>LV-004` `db.migration`: tidak berlaku (Tidak ada data pada branch yang dihapus yang memerlukan migrasi skema atau pembersihan data, karena status REJECTED dan pencatatan penolakan tetap eksis dalam model data.)
- `REMOVE_BRANCH:LV-002>LV-004` `test.branches`: tidak berlaku (Pengujian fungsional penolakan cuti (rejection) tetap diperlukan dan dipertahankan pada suite pengujian karena hasil penolakan tetap menjadi bagian dari alur proses bisnis.)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.record_chosen`: ditangani (S1, S3)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.sync_chosen`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.after_block`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.choice`: ditangani (S7, S8)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `ui.choice`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.combinations`: ditangani (S13, S14, S15, S17)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.ui`: ditangani (S13, S17)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.existing`: ditangani (S16)
- `ACTIVITY_ADDED:LV-032` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-032` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-032` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-032` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-032` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-032` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-032` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-032` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-032` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-032` `test.flow`: ditangani (S14, S16)
- `ACTIVITY_ADDED:LV-032` `test.ui`: ditangani (S17)
- `ACTIVITY_ADDED:LV-033` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-033` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-033` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-033` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-033` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-033` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-033` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-033` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-033` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-033` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-033` `test.ui`: ditangani (S17)
- `NOTE_CHANGED:GW-LV-DECISION` `usecase.rule`: ditangani (S5, S6)
- `NOTE_CHANGED:GW-LV-DECISION` `api.validation`: tidak berlaku (Validasi payload keputusan (setujui/tolak) di endpoint HTTP tetap menggunakan skema yang sama dan penolakan tetap memvalidasi catatan wajib; aturan penggabungan keputusan ditangani di usecase/domain.)
- `NOTE_CHANGED:GW-LV-DECISION` `ui.feedback`: tidak berlaku (Catatan ini mengatur logika evaluasi keputusan pada gateway keputusan; UI review dan daftar permintaan cuti menampilkan status hasil akhir dan feedback yang sudah ditangani pada task/antarmuka masing-masing.)
- `NOTE_CHANGED:GW-LV-DECISION` `db.data`: tidak berlaku (Struktur penyimpanan status keputusan dan review telah tersedia atau dikelola dalam perubahan skema peninjau pengganti pada perubahan terkait lainnya.)
- `NOTE_CHANGED:GW-LV-DECISION` `test.rule`: ditangani (S15)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S8)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S10)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S17)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `state.transition`: tidak berlaku (Perubahan C10 hanya merutekan keluaran tugas 'Tinjau permintaan cuti' ke exclusive merge join gateway (GW-LV-HALANGAN-MERGE) sebelum gateway keputusan 'Cuti disetujui?'. Transisi status permintaan cuti saat ditinjau langsung oleh atasan tetap bertransisi dari SUBMITTED ke status akhir (APPROVED atau REJECTED), sehingga tidak ada transisi status baru yang perlu dibuat.)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `usecase.next`: tidak berlaku (Alur peninjauan langsung pada usecase Review di backend/internal/leave/application/service.go sudah langsung memproses keputusan dan memajukan status ke APPROVED atau REJECTED melalui domain.Decide, sehingga penggabungan routing visual (merge join gateway) tidak memerlukan perubahan usecase baru.)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `test.flow`: tidak berlaku (Alur pengujian untuk peninjauan langsung oleh atasan (LV-002) menuju keputusan telah diuji secara komprehensif pada service_test.go dan handler_test.go, dan merge routing tak berantara (invisible XOR merge) tidak mengubah perilaku eksekusi yang sudah ada.)

## Asumsi

- Field penanda atasan berhalangan dikirim bersamaan dengan data pengajuan cuti (start_date, end_date, reason) pada formulir pengajuan.
- Jika atasan berhalangan dipilih, pilihan peninjau pengganti (atasan pengganti dan/atau HRD) disertakan langsung pada saat pengajuan cuti (LV-001).
- Perubahan C3 merepresentasikan pergeseran relasi graf BPMN di mana aksi dari 'Tinjau permintaan cuti' dialihkan ke gateway penggabungan [R3] alih-alih langsung terhubung ke tugas 'Catat cuti disetujui'.
- Perubahan C4 (REMOVE_BRANCH) adalah refaktorisasi graf BPMN di mana percabangan keputusan setelah 'Tinjau permintaan cuti' digabungkan ke gateway konsolidasi R3 ('Cuti disetujui?'), sehingga opsi penolakan cuti bagi peninjau tidak dihilangkan secara fungsional.
- Jika atasan berhalangan tidak dicentang (Tidak), sistem tetap menggunakan alur peninjauan langsung oleh atasan seperti semula.
- Bila karyawan memilih atasan pengganti, karyawan memilih karyawan lain yang memiliki peran manajer/atasan sebagai pengganti.
- Atasan pengganti memiliki role 'manager' di database pegawai.
- Data atasan pengganti disimpan di baris pengajuan cuti pada saat pengajuan.
- Aktor HRD diidentifikasi melalui role 'hrd' pada data pengguna (tabel employees) melalui header X-Actor-Id.
- Formulir dan tombol persetujuan/penolakan untuk HRD menggunakan komponen antarmuka yang sama dengan tinjauan atasan pada LeaveReviewPanel.
- Pilihan peninjau pengganti (atasan pengganti, HRD, atau keduanya) beserta rekam jejak keputusan masing-masing peninjau tersimpan pada entitas LeaveRequest sehingga evaluasi aturan keputusan majemuk dapat dihitung oleh domain.
- Peran HRD direpresentasikan sebagai nilai 'hrd' pada kolom role pengguna di tabel employees.
- Jalur peninjauan standar oleh atasan langsung (LV-002) ketika atasan tidak berhalangan tetap memproses persetujuan/penolakan secara langsung dalam satu langkah peninjauan seperti pada baseline.

## Risiko

- Jika kedua peninjau (atasan pengganti dan HRD) melakukan submit keputusan secara bersamaan, diperlukan mekanisme konkurensi (optimistic locking atau transaction check) pada usecase/db agar status akhir sinkron sesuai aturan C8 (semua setuju = disetujui, salah satu tolak = ditolak).
- Apakah atasan pengganti yang ditunjuk boleh merupakan manajer dari departemen lain atau dibatasi pada hierarki tertentu? Domain saat ini mengizinkan setiap pengguna dengan peran 'manager' yang bukan pengaju sendiri.
- Bila kedua peninjau (atasan pengganti dan HRD) dipilih dan peninjau pertama memberikan penolakan ('tolak'), apakah peninjau kedua masih diizinkan memberikan ulasan atau permintaan langsung ditutup?
- Jika seorang karyawan juga memiliki peran sebagai manajer dan memilih dirinya sendiri sebagai atasan pengganti, pastikan dropdown pemohon mengecualikan pemohon itu sendiri agar tidak melanggar aturan review mandiri.
- Bila kedua peninjau pengganti (atasan pengganti dan HRD) dipilih, bagaimana UI menampilkan status parsial kepada pemohon jika baru salah satu pihak yang memberikan persetujuan sebelum status akhir menjadi APPROVED.
- Jika peninjauan cuti dilakukan secara bersamaan oleh atasan pengganti dan HRD pada pengajuan yang sama, potensi race condition saat memperbarui status keputusan perlu dipastikan tertangani dengan mekanisme concurrency control / locking pada tingkat database.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::Role`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestSubstituteValidationAndJointApprovalRule`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 18 calls · 199516 tokens · 138 s
