# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 05:47 UTC

## Ringkasan

Rencana perubahan mengimplementasikan alur peninjauan pengganti ketika atasan berhalangan, mencakup pilihan peninjau atasan pengganti dan/atau HRD (inclusive gateway). Rencana mencakup penambahan migrasi database (tabel `leave_substitute_reviews` dan kolom opsi pada `leave_requests`), pembaruan domain dan service logic backend untuk agregasi keputusan (persetujuan penuh vs satu penolakan), pembaruan handler API serta penyesuaian UI dan pengujian komprehensif pada frontend dan backend.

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

- **Perlu dikonfirmasi**: Apakah atasan pengganti dan HRD dapat meninjau secara independen dalam urutan bebas, dan apakah penolakan langsung dari salah satu pihak membatalkan keharusan tinjauan pihak kedua?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5, S6, S7 | S9, S10, S12 | S13, S14 |
| Tinjau sebagai atasan pengganti · `ADD_DECISION` | - | S5, S6, S7 | S8, S9, S10, S12 | S13, S15 |
| Tinjau sebagai atasan pengganti · `STACK_FORMED` | S1, S2 | S3, S5, S6, S7 | S8, S9, S10, S12 | S13, S14, S15, S16 |
| Tinjau sebagai atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S10, S11, S12 | S14, S16, S17 |
| Tinjau oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S10, S11, S12 | S14, S16, S17 |
| Cuti disetujui? · `NOTE_CHANGED` | S1, S2 | S4, S5, S6 | - | S15 |
| HRD · `LANE_ADDED` | S1, S2 | - | S8, S10 | S17 |
| Tinjau permintaan cuti · `SUCCESSOR_ADDED` | - | S4, S5, S6 | - | S14 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk peran HRD dan peninjauan pengganti

**CREATE** `backend/migrations/000003_add_substitute_reviewers.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Menambahkan tipe data/constraint role 'hrd' pada tabel employees, menambah data seed karyawan HRD, menambahkan kolom opsi peninjau pengganti pada tabel leave_requests (atasan_berhalangan, pilih_atasan_pengganti, substitute_approver_id, pilih_hrd), serta membuat tabel leave_substitute_reviews untuk mencatat keputusan masing-masing cabang peninjau pengganti (atasan pengganti dan/atau HRD).

**Alasan:** Sesuai keputusan C5, C6, C7, C8, dan C9, database membutuhkan peran baru 'hrd', penyimpanan konfigurasi cabang peninjau saat pengajuan, dan pelacakan status keputusan per peninjau pengganti untuk mengevaluasi agregasi persetujuan/penolakan.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-hrd', 'Siti HRD', 'hrd') ON CONFLICT (id) DO NOTHING;

ALTER TABLE leave_requests
    ADD COLUMN atasan_berhalangan BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN pilih_atasan_pengganti BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN substitute_approver_id TEXT REFERENCES employees(id),
    ADD COLUMN pilih_hrd BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE leave_substitute_reviews (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests(id) ON DELETE CASCADE,
    reviewer_type TEXT NOT NULL CHECK (reviewer_type IN ('substitute_manager', 'hrd')),
    reviewer_id TEXT REFERENCES employees(id),
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED')),
    note TEXT NOT NULL DEFAULT '',
    decided_at TIMESTAMPTZ,
    CONSTRAINT uq_request_reviewer_type UNIQUE (request_id, reviewer_type)
);
```

**Kriteria penerimaan:**

- Migrasi 000003_add_substitute_reviewers.up.sql dapat dieksekusi tanpa error pada PostgreSQL.
- Karyawan dengan role 'hrd' berhasil divalidasi oleh check constraint pada tabel employees.
- Tabel leave_substitute_reviews dan kolom baru pada leave_requests berhasil terbuat.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi down rollback skema peran HRD dan peninjauan pengganti

**CREATE** `backend/migrations/000003_add_substitute_reviewers.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Menghapus tabel leave_substitute_reviews, menghapus kolom-kolom peninjau pengganti dari tabel leave_requests, menghapus seed karyawan HRD, dan mengembalikan check constraint role pada tabel employees.

**Alasan:** Setiap migrasi up harus memiliki pasangan migrasi down yang membersihkan dan memulihkan skema ke versi 000002 sebelumnya.

```sql
DROP TABLE IF EXISTS leave_substitute_reviews;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS pilih_hrd,
    DROP COLUMN IF EXISTS substitute_approver_id,
    DROP COLUMN IF EXISTS pilih_atasan_pengganti,
    DROP COLUMN IF EXISTS atasan_berhalangan;

DELETE FROM employees WHERE id = 'e-hrd';

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi down dapat dieksekusi setelah migrasi up dan mengembalikan kondisi skema ke migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Store.Create untuk menyimpan opsi peninjau pengganti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Memodifikasi fungsi Create agar query INSERT ke leave_requests memasukkan nilai kolom atasan_berhalangan, pilih_atasan_pengganti, substitute_approver_id, dan pilih_hrd. Jika atasan_berhalangan bernilai true, masukkan juga entri status 'PENDING' ke leave_substitute_reviews untuk cabang-cabang yang dipilih (substitute_manager dan/atau hrd) dalam transaksi yang sama.

**Alasan:** Saat pengajuan cuti dibuat dengan atasan berhalangan, cabang yang dipilih harus tersimpan di tabel leave_requests dan tabel pelacak peninjauan leave_substitute_reviews sesuai keputusan C5.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, created_at, atasan_berhalangan, pilih_atasan_pengganti, substitute_approver_id, pilih_hrd)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
			req.AtasanBerhalangan, req.PilihAtasanPengganti, req.SubstituteApproverID, req.PilihHRD,
		).Scan(&created.ID); err != nil {
			return err
		}
		if req.AtasanBerhalangan {
			if req.PilihAtasanPengganti {
				if _, err := tx.Exec(ctx, `INSERT INTO leave_substitute_reviews (request_id, reviewer_type) VALUES ($1::uuid, 'substitute_manager')`, created.ID); err != nil {
					return err
				}
			}
			if req.PilihHRD {
				if _, err := tx.Exec(ctx, `INSERT INTO leave_substitute_reviews (request_id, reviewer_type) VALUES ($1::uuid, 'hrd')`, created.ID); err != nil {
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

- Pemanggilan Create dengan AtasanBerhalangan bernilai true menyimpan record pada leave_requests dan record pending pada leave_substitute_reviews.
- Pemanggilan Create tanpa AtasanBerhalangan tetap berjalan seperti semula tanpa membuat entri di leave_substitute_reviews.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Perbarui Store.SaveDecision dan tambahkan SaveSubstituteDecision

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · disimpulkan · 95%

Memperbarui Store untuk mendukung penyimpanan keputusan dari peninjau pengganti. Jika peninjauan dilakukan oleh peninjau pengganti, catat review pada leave_substitute_reviews. Lakukan pengecekan agregasi: jika ada satu penolakan, mutakhirkan leave_requests menjadi 'REJECTED'; jika seluruh peninjau yang dipilih berstatus 'APPROVED', mutakhirkan leave_requests menjadi 'APPROVED'. Tetap jalankan validasi guard status 'SUBMITTED' dan penulisan leave_events dalam satu transaksi.

**Alasan:** Sesuai aturan C8: 'Bila ditinjau peninjau pengganti, cuti disetujui hanya jika semua peninjau yang dipilih menyetujui. Satu penolakan cukup untuk menolak.'

```go
func (s Store) SaveSubstituteDecision(ctx context.Context, requestID string, reviewerType string, reviewerID string, status string, note string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_substitute_reviews
SET status = $3, reviewer_id = $4, note = $5, decided_at = NOW()
WHERE request_id = $1::uuid AND reviewer_type = $2 AND status = 'PENDING'`, requestID, reviewerType, status, reviewerID, note)
		if err != nil || tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		var pendingCount, rejectedCount int
		err = tx.QueryRow(ctx, `
SELECT COUNT(*) FILTER (WHERE status = 'PENDING'), COUNT(*) FILTER (WHERE status = 'REJECTED')
FROM leave_substitute_reviews WHERE request_id = $1::uuid`, requestID).Scan(&pendingCount, &rejectedCount)
		if err != nil { return err }
		if rejectedCount > 0 {
			_, err = tx.Exec(ctx, `UPDATE leave_requests SET status = 'REJECTED', review_note = $2, decided_at = NOW() WHERE id::text = $1 AND status = 'SUBMITTED'`, requestID, note)
		} else if pendingCount == 0 {
			_, err = tx.Exec(ctx, `UPDATE leave_requests SET status = 'APPROVED', reviewer_id = $2, decided_at = NOW() WHERE id::text = $1 AND status = 'SUBMITTED'`, requestID, reviewerID)
		}
		if err != nil { return err }
		return event(ctx, tx, requestID, reviewerID, trace, status, map[string]any{"reviewer_type": reviewerType, "note": note})
	})
}
```

**Kriteria penerimaan:**

- Satu penolakan dari peninjau pengganti mengubah status leave_requests menjadi REJECTED.
- Seluruh peninjau menyetujui mengubah status leave_requests menjadi APPROVED.
- Jika masih ada peninjau yang PENDING dan belum ada penolakan, leave_requests tetap berstatus SUBMITTED.
- Upaya peninjauan duplikat untuk jenis peninjau yang sama mengembalikan domain.ErrConflict.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui entitas domain, konstanta role, dan validasi pengajuan serta keputusan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S1, S2, S3, S4

Tambahkan konstanta RoleHRD = "hrd" dan trace untuk review pengganti (TraceReviewSubstitute = "LV-032", TraceReviewHRD = "LV-033"). Tambahkan atribut AtasanBerhalangan, PilihAtasanPengganti, SubstituteApproverID, dan PilihHRD pada struct LeaveRequest. Perbarui NewRequest untuk memvalidasi aturan cabang: jika AtasanBerhalangan true, minimal salah satu dari PilihAtasanPengganti atau PilihHRD harus true; jika PilihAtasanPengganti true, SubstituteApproverID wajib diisi dan tidak boleh sama dengan ID karyawan pemohon. Modifikasi Decide agar mengizinkan role manager atau HRD (untuk jalur HRD) dan menolak self-review.

**Alasan:** Mendukung percabangan atasan berhalangan (C1), validasi inclusive choice peninjau pengganti (C2, C5), penugasan review pada atasan pengganti dan HRD (C6, C7), agregasi aturan peninjauan pengganti (C8), serta rute status menuju merge gateway (C10).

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

var ErrInvalidSubstitute = errors.New("invalid substitute reviewer configuration")
```

**Kriteria penerimaan:**

- NewRequest menghasilkan ErrInvalidSubstitute jika AtasanBerhalangan true namun tidak ada peninjau yang dipilih (keduanya false).
- NewRequest menghasilkan ErrInvalidSubstitute jika PilihAtasanPengganti true tetapi SubstituteApproverID kosong atau sama dengan Employee.ID.
- RoleHRD terdefinisi dengan nilai string 'hrd'.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S6. Perbarui Service.Submit dan Service.Review untuk peninjau pengganti dan peran HRD

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S1, S2, S3, S4

Perbarui struct SubmitInput agar memuat AtasanBerhalangan, PilihAtasanPengganti, SubstituteApproverID, dan PilihHRD. Pada method Submit, teruskan data ini ke domain.NewRequest dan Store.Create. Pada method Review, tambahkan dukungan peninjauan untuk peran Manager dan HRD. Jika permintaan cuti menggunakan peninjau pengganti (AtasanBerhalangan == true), validasi bahwa aktor adalah atasan pengganti yang ditunjuk (tipe substitute_manager) atau HRD (tipe hrd), lalu simpan keputusan cabang melalui Store.SaveSubstituteDecision dengan trace LV-032 (atasan pengganti) atau LV-033 (HRD).

**Alasan:** Menghubungkan input pengajuan cabang atasan berhalangan ke penyimpanan transaksi (C1, C2, C5), mengeksekusi use case peninjauan oleh peninjau pengganti / HRD (C6, C7), dan menjalankan aturan agregasi keputusan (C8, C10).

```go
type SubmitInput struct {
	StartDate            string `json:"start_date"`
	EndDate              string `json:"end_date"`
	Reason               string `json:"reason"`
	AtasanBerhalangan    bool   `json:"atasan_berhalangan"`
	PilihAtasanPengganti bool   `json:"pilih_atasan_pengganti"`
	SubstituteApproverID string `json:"substitute_approver_id"`
	PilihHRD             bool   `json:"pilih_hrd"`
}

// Review memproses review reguler maupun review peninjau pengganti / HRD
func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string) (domain.LeaveRequest, error) {
```

**Kriteria penerimaan:**

- Submit berhasil membuat permintaan cuti berstatus SUBMITTED beserta entri cabang peninjau pengganti saat AtasanBerhalangan true.
- HRD dapat memberikan persetujuan atau penolakan dengan trace 'LV-033'.
- Atasan pengganti dapat memberikan persetujuan atau penolakan dengan trace 'LV-032'.
- Pengguna lain yang bukan HRD atau atasan pengganti yang ditunjuk ditolak dengan ErrForbidden.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S7. Perbarui payload HTTP submit dan endpoint review untuk mendukung atasan pengganti dan HRD

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S5, S6

Perbarui handler HTTP submit untuk membaca field atasan_berhalangan, pilih_atasan_pengganti, substitute_approver_id, dan pilih_hrd dari JSON body. Tambahkan mapping error domain.ErrInvalidSubstitute pada daftar failures HTTP handler dengan status HTTP 400 (Bad Request). Pastikan endpoint review (approve & reject) dapat diakses dan diautentikasi untuk aktor dengan role HRD maupun atasan pengganti melalui header X-Actor-Id.

**Alasan:** Menerima payload pengajuan baru melalui HTTP API (C1, C2, C5) dan memastikan endpoint approve/reject melayani atasan pengganti serta HRD (C6, C7).

```go
var failures = []failure{
	{domain.ErrInvalidDates, http.StatusBadRequest, problem{"BAD_DATES", "Tanggal selesai mendahului tanggal mulai."}},
	{domain.ErrTooLong, http.StatusBadRequest, problem{"TOO_LONG", "Permintaan paling lama 30 hari."}},
	{domain.ErrReasonRequired, http.StatusBadRequest, problem{"NO_REASON", "Alasan wajib diisi."}},
	{domain.ErrInvalidSubstitute, http.StatusBadRequest, problem{"INVALID_SUBSTITUTE", "Pilihan peninjau pengganti tidak valid."}},
	{domain.ErrForbidden, http.StatusForbidden, problem{"FORBIDDEN", "Peran pengguna tidak berwenang."}},
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests dengan atasan_berhalangan=true tanpa memilih peninjau mengembalikan HTTP 400 dengan code 'INVALID_SUBSTITUTE'.
- POST /api/v1/leave-requests/{id}/approve dan reject berhasil dieksekusi oleh aktor ber-role 'hrd' atau atasan pengganti.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui tipe Role, LeaveRequestInput, LeaveRequest, dan fungsi API client di frontend

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S5, S6

Perbarui tipe Role agar mencakup 'hrd'. Tambahkan field atasanBerhalangan, pilihAtasanPengganti, substituteApproverId, dan pilihHrd pada interface LeaveRequestInput dan LeaveRequest. Sediakan atau sesuaikan fungsi client reviewLeaveRequest / approveLeaveRequest / rejectLeaveRequest agar dapat digunakan oleh aktor HRD maupun Atasan Pengganti.

**Alasan:** Menyelaraskan kontrak API client frontend dengan penambahan role HRD (C9), opsi peninjau pengganti pada pengajuan (C2, C5), dan endpoint review untuk aktor peninjau baru (C6, C7).

```typescript
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  atasanBerhalangan?: boolean;
  pilihAtasanPengganti?: boolean;
  substituteApproverId?: string;
  pilihHrd?: boolean;
}

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "APPROVED" | "REJECTED";
  atasanBerhalangan?: boolean;
  pilihAtasanPengganti?: boolean;
  substituteApproverId?: string | null;
  pilihHrd?: boolean;
  createdAt: string;
}
```

**Kriteria penerimaan:**

- Tipe Role pada frontend mendukung 'hrd'.
- submitLeaveRequest mengirimkan payload dengan atribut atasanBerhalangan, pilihAtasanPengganti, substituteApproverId, dan pilihHrd.
- Pemanggilan API review dapat menggunakan actorId milik pengguna ber-role HRD.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S9. Perbarui formulir pengajuan cuti dengan pilihan atasan berhalangan dan peninjau pengganti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S7, S8

Menambahkan state dan kontrol input untuk 'atasanBerhalangan', 'pilihAtasanPengganti', 'substituteApproverId', dan 'pilihHrd'. Menerima prop daftar atasan/manajer yang tersedia untuk dipilih sebagai atasan pengganti. Ketika opsi 'Atasan berhalangan' dicentang, tampilkan pilihan peninjau pengganti (atasan pengganti dan/atau HRD). Tambahkan validasi sisi klien: bila atasan berhalangan dicentang, minimal satu peninjau pengganti wajib dipilih; dan jika atasan pengganti dicentang, atasan pengganti wajib dipilih dan tidak boleh diri sendiri (actorId). Kirimkan nilai-nilai tersebut ke API submitLeaveRequest.

**Alasan:** Sesuai keputusan analis pada C1, C2, dan C5 serta diagram alur proses baru, karyawan dapat menandai saat atasan berhalangan dan memilih peninjau pengganti (atasan pengganti, HRD, atau keduanya).

```tsx
export function LeaveRequestForm({ actorId, managers = [], onSubmitted }: LeaveRequestFormProps) {
  const [atasanBerhalangan, setAtasanBerhalangan] = useState(false);
  const [pilihAtasanPengganti, setPilihAtasanPengganti] = useState(false);
  const [substituteApproverId, setSubstituteApproverId] = useState("");
  const [pilihHrd, setPilihHrd] = useState(false);
  // Dalam fungsi submit:
  if (atasanBerhalangan && !pilihAtasanPengganti && !pilihHrd) {
    setError("Pilih minimal satu peninjau pengganti (Atasan Pengganti atau HRD).");
    return;
  }
  if (atasanBerhalangan && pilihAtasanPengganti && !substituteApproverId) {
    setError("Pilih atasan pengganti.");
    return;
  }
  const payload = { startDate, endDate, reason, atasanBerhalangan, pilihAtasanPengganti, substituteApproverId: pilihAtasanPengganti ? substituteApproverId : undefined, pilihHrd };
  const created = await submitLeaveRequest(actorId, payload);
```

**Kriteria penerimaan:**

- Checkbox 'Atasan sedang berhalangan' dapat dicentang pada formulir pengajuan cuti.
- Saat 'Atasan sedang berhalangan' aktif, opsi checkbox 'Atasan Pengganti' (beserta pilihan dropdown karyawan manager selain actorId) dan 'HRD' muncul.
- Validasi menampilkan pesan galat jika atasan berhalangan dicentang tanpa memilih satupun dari Atasan Pengganti atau HRD.
- Payload submitLeaveRequest memuat nilai atasanBerhalangan, pilihAtasanPengganti, substituteApproverId, dan pilihHrd yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S10. Perbarui LeaveWorkspace untuk mendukung navigasi peran HRD, filter peninjauan, dan opsi peninjau pengganti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S7, S8

Menyesuaikan `LeaveWorkspace` agar mengenali peran `hrd` (misalnya `const isHRD = actor?.role === 'hrd'`, `const isApprover = manager || isHRD`). Menyesuaikan rendering tampilan: jika aktor adalah `manager` atau `hrd`, tampilkan `LeaveReviewPanel`. Meneruskan daftar manajer (karyawan dengan role `manager` selain aktor) ke `LeaveRequestForm` sebagai opsi atasan pengganti. Meneruskan informasi role dan aktor ke `LeaveReviewPanel` sehingga daftar tugas tinjau pengganti atau HRD dimuat sesuai peran yang aktif.

**Alasan:** Sesuai keputusan analis C2, C5, C6, C7, dan C9, workspace perlu menampilkan panel review untuk peran HRD dan menyuplai data/kontrol yang dibutuhkan formulir pengajuan cuti peninjau pengganti.

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
const isHRD = actor?.role === "hrd";
const managers = employees.filter((e) => e.role === "manager" && e.id !== actorId);

return (
  <main className="leave-page">
    {/* ... header seleksi aktor ... */}
    <div className="leave-grid">
      <LeaveRequestForm actorId={actorId} managers={managers} onSubmitted={reload} />
      <div>
        {(manager || isHRD) && (
          <LeaveReviewPanel actorId={actorId} role={actor?.role} requests={requests} onDecided={reload} />
        )}
        <LeaveList title="Permintaan saya" requests={myRequests} />
      </div>
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Pengguna dapat berpindah ke akun berpenan HRD ('hrd') dari daftar aktor.
- Aktor dengan peran HRD melihat LeaveReviewPanel untuk tugas 'Tinjau oleh HRD'.
- Daftar manager diteruskan ke LeaveRequestForm untuk pemilihan atasan pengganti.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Perbarui LeaveReviewPanel untuk memfilter permintaan cuti bagi Atasan Pengganti dan HRD

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Memperbarui kriteria filter pada `LeaveReviewPanel` agar mencakup peninjau pengganti. Untuk aktor dengan role 'hrd', tampilkan permintaan berstatus 'SUBMITTED' yang memilih `pilihHrd: true` dan bukan diajukan oleh HRD itu sendiri. Untuk aktor manager, tampilkan permintaan reguler yang ditujukan padanya atau permintaan di mana `pilihAtasanPengganti: true` dan `substituteApproverId === actorId`. Menampilkan badge atau label penanda bahwa peninjauan dilakukan sebagai 'Atasan Pengganti' atau 'HRD'.

**Alasan:** Mendukung penugasan tugas BPMN C6 ('Tinjau sebagai atasan pengganti') dan C7 ('Tinjau oleh HRD') pada layar antarmuka aktor terkait.

```tsx
export function LeaveReviewPanel({ actorId, role, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => {
    if (r.status !== "SUBMITTED" || r.employeeId === actorId) return false;
    if (role === "hrd") return Boolean(r.pilihHrd);
    if (r.atasanBerhalangan) {
      return Boolean(r.pilihAtasanPengganti && r.substituteApproverId === actorId);
    }
    return role === "manager";
  });
  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Menunggu keputusan Anda</h2>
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

- Aktor manager yang ditunjuk sebagai atasan pengganti melihat permintaan cuti tersebut di daftar review.
- Aktor HRD melihat permintaan cuti yang menandai HRD sebagai peninjau di daftar review.
- Tombol persetujuan dan penolakan pada ReviewItem berfungsi memproses keputusan peninjau pengganti.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S12. Tambahkan gaya CSS untuk seleksi peninjau pengganti dan label peninjau pada form dan panel review

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S9, S10, S11

Menambahkan kelas CSS `.leave-form__substitute`, `.leave-form__substitute-options`, dan `.leave-review__badge` untuk menata tampilan checkbox opsi atasan berhalangan, dropdown atasan pengganti, dan penanda peran reviewer pada item review sesuai tema desain token di globals.css.

**Alasan:** Menjaga konsistensi visual saat kontrol form tambahan C1/C2/C5 dan badge tugas C6/C7 ditampilkan pada layar pengajuan dan review cuti.

```css
.leave-form__substitute {
  display: grid;
  gap: 8px;
  margin-top: 12px;
  padding: 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
}

.leave-form__checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}

.leave-review__badge {
  display: inline-block;
  font-size: 0.75rem;
  padding: 2px 6px;
  border-radius: 4px;
  background: var(--color-pending-bg);
  color: var(--color-pending);
  font-weight: 600;
}
```

**Kriteria penerimaan:**

- Bagian pemilihan peninjau pengganti memiliki jarak, batas, dan latar belakang yang rapi dan konsisten dengan komponen form lainnya.
- Badge peran reviewer di panel review terlihat jelas dengan warna status pending.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Uji interaksi pemilihan opsi atasan berhalangan dan peninjau pengganti pada LeaveRequestForm

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S12

Menambahkan test case pada `leave-request-form.test.tsx` untuk memvalidasi: (1) Checkbox atasan berhalangan menampilkan opsi peninjau pengganti, (2) Validasi error jika atasan berhalangan dicentang namun tidak memilih peninjau pengganti maupun HRD, (3) Validasi error jika memilih atasan pengganti tetapi dropdown approver kosong, dan (4) Payload pengajuan mengirimkan field `atasanBerhalangan`, `pilihAtasanPengganti`, `substituteApproverId`, serta `pilihHrd` saat form disubmit.

**Alasan:** Sesuai keputusan analis pada C1, C2, dan C5 untuk menguji cabang atasan berhalangan, gateway inklusif peninjau pengganti/HRD, dan komponen UI form saat mengirim payload pengajuan.

```tsx
it("submits substitute reviewer payload when atasan berhalangan is selected", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const managers = [{ id: "e-budi", name: "Budi", role: "manager" as const }];
  render(<LeaveRequestForm actorId="e-rina" managers={managers} onSubmitted={vi.fn()} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara");
  await user.click(screen.getByLabelText("Atasan sedang berhalangan"));
  await user.click(screen.getByLabelText("Atasan Pengganti"));
  await user.selectOptions(screen.getByLabelText("Pilih atasan pengganti"), "e-budi");
  await user.click(screen.getByLabelText("HRD"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    atasanBerhalangan: true,
    pilihAtasanPengganti: true,
    substituteApproverId: "e-budi",
    pilihHrd: true
  }));
});
```

**Kriteria penerimaan:**

- Test memastikan form menampilkan pesan peringatan jika atasan berhalangan dicentang tanpa memilih cabang pengganti sama sekali.
- Test memverifikasi pemanggilan `submitLeaveRequest` mengirim flag `atasanBerhalangan`, `pilihAtasanPengganti`, `substituteApproverId`, dan `pilihHrd` secara tepat.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S14. Uji service layer untuk alur pengajuan dan review oleh peninjau pengganti serta HRD

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S12

Menambahkan test case unit/integrasi service pada `service_test.go`: (1) `TestSubmitStoresTheRequestWithItsTrace` diperluas untuk mencakup opsi peninjau pengganti, (2) `TestReviewSubstitute` untuk memastikan atasan pengganti yang ditunjuk dapat menyetujui/menolak dengan pencatatan trace `TraceReviewSubstitute` (LV-032) dan menolak aktor yang tidak ditunjuk, (3) `TestReviewByHRD` untuk memastikan aktor ber-role HRD dapat mengeksekusi review dengan pencatatan trace `TraceReviewHRD` (LV-033), dan (4) Memastikan penolakan memerlukan catatan.

**Alasan:** Memenuhi checklist test.branches (C1), test.combinations (C5), test.flow (C6, C7, C10) pada service layer.

```go
func TestReviewSubstituteAndHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "HRD Siti", Role: domain.RoleHRD}
	svc := service(store)
	inp := SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara",
		AtasanBerhalangan: true, PilihAtasanPengganti: true, SubstituteApproverID: "e-budi", PilihHRD: true,
	}
	created, err := svc.Submit(context.Background(), "e-rina", inp)
	if err != nil {
		t.Fatalf("submit failed: %v", err)
	}
	// Review oleh atasan pengganti
	_, err = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("substitute review failed: %v", err)
	}
	// Review oleh HRD
	got, err := svc.Review(context.Background(), "e-hrd", created.ID, domain.DecisionApprove, "")
	if err != nil {
		t.Fatalf("hrd review failed: %v", err)
	}
	if got.Status != domain.StatusApproved {
		t.Fatalf("want APPROVED after all substitute reviewers approve, got %s", got.Status)
	}
}
```

**Kriteria penerimaan:**

- Peninjauan oleh Atasan Pengganti dan HRD tercatat ke dalam store event log dengan trace masing-masing LV-032 dan LV-033.
- Reviewer yang bukan merupakan atasan pengganti yang ditunjuk dan bukan ber-role HRD ditolak dengan error otorisasi.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S15. Uji validasi domain pengajuan cuti dengan peninjau pengganti dan aturan keputusan

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S12

Menambahkan test case domain di `leave_request_test.go` untuk memverifikasi validasi pembentukan `LeaveRequest` baru saat atasan berhalangan: (1) Gagal dengan `ErrInvalidSubstitute` jika `AtasanBerhalangan` bernilai true namun `PilihAtasanPengganti` dan `PilihHRD` keduanya false, (2) Gagal jika `PilihAtasanPengganti` true tetapi `SubstituteApproverID` kosong atau sama dengan ID pemohon, (3) Berhasil jika kombinasi memilih salah satu atau keduanya valid, dan (4) Memverifikasi trace konstan `TraceReviewSubstitute` (LV-032) dan `TraceReviewHRD` (LV-033).

**Alasan:** Memenuhi checklist test.branches dan test.combinations pada C2 & C5, serta test.rule pada C8 untuk validasi domain model LeaveRequest.

```go
func TestNewRequestWithSubstituteReviewers(t *testing.T) {
	rina := Employee{ID: "e-rina", Name: "Rina", Role: RoleEmployee}
	cases := []struct {
		name        string
		berhalangan bool
		pilihWakil  bool
		wakilID     string
		pilihHRD    bool
		wantErr     error
	}{
		{"berhalangan tanpa peninjau", true, false, "", false, ErrInvalidSubstitute},
		{"wakil kosong", true, true, "", false, ErrInvalidSubstitute},
		{"wakil diri sendiri", true, true, "e-rina", false, ErrInvalidSubstitute},
		{"hanya wakil manajer", true, true, "e-budi", false, nil},
		{"hanya hrd", true, false, "", true, nil},
		{"keduanya", true, true, "e-budi", true, nil},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			req := LeaveRequest{
				EmployeeID: rina.ID, StartDate: day(17), EndDate: day(19), Reason: "Liburan",
				AtasanBerhalangan: c.berhalangan, PilihAtasanPengganti: c.pilihWakil,
				SubstituteApproverID: c.wakilID, PilihHRD: c.pilihHRD,
			}
			err := req.Validate()
			if !errors.Is(err, c.wantErr) {
				t.Fatalf("want %v, got %v", c.wantErr, err)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi bahwa konfigurasi peninjau pengganti yang tidak valid mengembalikan `domain.ErrInvalidSubstitute`.
- Kombinasi cabang peninjau pengganti tunggal (hanya atasan pengganti atau hanya HRD) dan ganda (keduanya) lulus validasi domain tanpa error.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S16. Uji HTTP endpoint untuk pengajuan cuti peninjau pengganti dan aksi review pengganti/HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-HALANGAN → GW-LV-WAKIL-SPLIT

Bergantung pada: S12

Menambahkan test case di `handler_test.go`: (1) Mengirim POST `/api/v1/leave-requests` dengan payload atasan berhalangan dan peninjau pengganti/HRD, (2) Memanggil POST `/api/v1/leave-requests/{id}/approve` menggunakan header `X-Actor-Id` milik atasan pengganti dan HRD (`e-hrd`), (3) Memverifikasi penolakan mengembalikan status HTTP 422 jika `note` kosong, dan (4) Memverifikasi aktor tanpa izin mengembalikan HTTP 403 `FORBIDDEN`.

**Alasan:** Sesuai keputusan analis C5, C6, dan C7 untuk menguji handler HTTP dengan payload baru, alur review pengganti/HRD, dan pemetaan error.

```go
func TestSubstituteAndHRDReviewEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-hrd"] = domain.Employee{ID: "e-hrd", Name: "HRD Siti", Role: domain.RoleHRD}
	h := server(store)
	subBody := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara","atasanBerhalangan":true,"pilihAtasanPengganti":true,"substituteApproverId":"e-budi","pilihHrd":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", subBody)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Substitute manager approves
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK {
		t.Fatalf("substitute approve: %d", code)
	}
	// Non-HRD non-substitute cannot review
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-dimas", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("unauthorized approve: want 403 got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint submit menerima payload peninjau pengganti dan mengembalikan HTTP 201.
- Endpoint approve/reject dapat diproses oleh pengguna dengan role HRD maupun atasan pengganti yang ditunjuk, serta menolak aktor lain dengan HTTP 403.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S17. Uji LeaveReviewPanel untuk otorisasi dan pemfilteran daftar peninjauan peran HRD dan Atasan Pengganti

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan skenario unit test di `leave-review-panel.test.tsx` untuk memastikan: (1) Ketika `role` adalah 'hrd', panel menampilkan permintaan yang memiliki `pilihHrd: true` dan bukan diajukan oleh HRD itu sendiri, (2) Ketika `role` adalah 'manager', panel menampilkan permintaan di mana `pilihAtasanPengganti: true` dan `substituteApproverId === actorId`, (3) Badge peninjau pengganti / HRD ditampilkan, dan (4) Tombol Setujui/Tolak memanggil API review yang sesuai.

**Alasan:** Memenuhi checklist test.authz (C9), test.ui (C6, C7), dan test.flow pada komponen panel peninjauan frontend.

```tsx
it("shows requests waiting for HRD review when actor has hrd role", () => {
  const reqForHRD: api.LeaveRequest = {
    ...base,
    id: "r-hrd",
    atasanBerhalangan: true,
    pilihHrd: true,
  };
  const reqNormal: api.LeaveRequest = {
    ...base,
    id: "r-reg",
    atasanBerhalangan: false,
  };
  render(<LeaveReviewPanel actorId="e-hrd" role="hrd" requests={[reqForHRD, reqNormal]} onDecided={vi.fn()} />);
  expect(screen.getAllByRole("listitem")).toHaveLength(1);
  expect(screen.getByText(/Rina/)).toBeInTheDocument();
});

it("shows requests assigned to substitute manager", () => {
  const reqSub: api.LeaveRequest = {
    ...base,
    id: "r-sub",
    atasanBerhalangan: true,
    pilihAtasanPengganti: true,
    substituteApproverId: "e-budi",
  };
  render(<LeaveReviewPanel actorId="e-budi" role="manager" requests={[reqSub]} onDecided={vi.fn()} />);
  expect(screen.getAllByRole("listitem")).toHaveLength(1);
});
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD hanya melihat permintaan cuti dengan flag `pilihHrd: true`.
- Aktor manajer pengganti hanya melihat permohonan yang menunjuk dirinya sebagai `substituteApproverId` saat atasan berhalangan.
- Permintaan yang diajukan oleh diri sendiri disaring dan tidak ditampilkan dalam daftar review.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `ui.decision`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S13, S14)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S5)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `ui.outcome`: ditangani (S9, S10)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S13, S15)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Perubahan C3 hanya memindahkan titik tujuan alur BPMN dari 'Tinjau permintaan cuti' langsung ke 'Catat cuti disetujui' menjadi melalui penggabungan rute [R3] sebelum gerbang keputusan 'Cuti disetujui?'. Opsi persetujuan bagi atasan tetap ada dan tidak dihapus dari UI peninjauan.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan persetujuan ('setujui') tetap sah dan digunakan dalam alur proses bisnis melalui gateway [R3], sehingga endpoint dan parameter API tidak menolak keputusan persetujuan.)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Branch persetujuan tidak ditiadakan dari sistem, melainkan dialihkan menuju simpul penggabungan keputusan [R3] bersama jalur peninjauan lainnya. Guard status SUBMITTED dan transisi status APPROVED tetap dipertahankan.)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada data pada branch yang perlu dimigrasikan karena entitas permintaan cuti yang sudah disetujui tetap berstatus APPROVED dan skema basis data tidak mengalami perubahan akibat pemindahan konektor alur ini.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Pengujian keputusan persetujuan masih berlaku penuh karena hasil keputusan cuti disetujui tetap merupakan bagian integral dari proses bisnis setelah penggabungan rute evaluasi.)
- `REMOVE_BRANCH:LV-002>LV-004` `ui.decision`: tidak berlaku (Opsi penolakan tidak dihapus dari antarmuka peninjauan (LeaveReviewPanel); peninjau tetap dapat menolak cuti. Perubahan diagram hanya mengalihkan alur setelah peninjauan ke titik temu (join) [R3] sebelum masuk ke gateway keputusan 'Cuti disetujui?'.)
- `REMOVE_BRANCH:LV-002>LV-004` `api.decision`: tidak berlaku (Nilai keputusan penolakan (DecisionReject) pada endpoint POST /api/v1/leave-requests/{id}/reject tidak ditolak atau dihilangkan, karena proses bisnis masih mendukung penolakan cuti yang kemudian dialirkan ke 'Catat penolakan cuti'.)
- `REMOVE_BRANCH:LV-002>LV-004` `state.guard`: tidak berlaku (Cabang langsung dari 'Tinjau permintaan cuti' ke 'Catat penolakan cuti' digantikan oleh alur yang melewati merge [R3] dan gateway 'Cuti disetujui?'. Kondisi status dan transisi penolakan tetap berlaku di tingkat domain sehingga tidak ada guard status yang perlu dihapus.)
- `REMOVE_BRANCH:LV-002>LV-004` `db.migration`: tidak berlaku (Tidak ada data riwayat atau status yang usang; status 'REJECTED' dan struktur tabel leave_requests serta leave_events tetap dipakai oleh alur penolakan melalui gateway keputusan.)
- `REMOVE_BRANCH:LV-002>LV-004` `test.branches`: tidak berlaku (Pengujian untuk fungsionalitas penolakan cuti (seperti TestReviewRecordsTheBranchTask) tetap harus ada dan valid karena tindakan menolak tetap dieksekusi dalam alur proses bisnis yang baru.)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.record_chosen`: ditangani (S1, S3, S5)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.sync_chosen`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.after_block`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.choice`: ditangani (S7, S8)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `ui.choice`: ditangani (S9, S10)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.combinations`: ditangani (S13, S14, S15)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.ui`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.existing`: ditangani (S16)
- `ACTIVITY_ADDED:LV-032` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-032` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-032` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-032` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-032` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-032` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-032` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-032` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-032` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-032` `test.flow`: ditangani (S14, S16, S17)
- `ACTIVITY_ADDED:LV-032` `test.ui`: ditangani (S17)
- `ACTIVITY_ADDED:LV-033` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-033` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-033` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-033` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-033` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-033` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-033` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-033` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-033` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-033` `test.flow`: ditangani (S14, S16, S17)
- `ACTIVITY_ADDED:LV-033` `test.ui`: ditangani (S17)
- `NOTE_CHANGED:GW-LV-DECISION` `usecase.rule`: ditangani (S5, S6)
- `NOTE_CHANGED:GW-LV-DECISION` `api.validation`: tidak berlaku (Perubahan ini merupakan aturan agregasi logika backend untuk menentukan status akhir (disetujui/ditolak) berdasarkan keputusan peninjau pengganti, tidak mengubah validasi format request API review yang sudah ada (setujui/tolak).)
- `NOTE_CHANGED:GW-LV-DECISION` `ui.feedback`: tidak berlaku (Perubahan C8 hanya berupa aturan bisnis logika penentuan keputusan pada gateway keputusan; penyajian UI review dan daftar permintaan ditangani oleh task/perubahan UI terkait (seperti C6, C7, atau panel peninjauan).)
- `NOTE_CHANGED:GW-LV-DECISION` `db.data`: ditangani (S1, S4)
- `NOTE_CHANGED:GW-LV-DECISION` `test.rule`: ditangani (S15)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S8)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S10)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S17)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `state.transition`: ditangani (S4, S5)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `usecase.next`: ditangani (S6)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `test.flow`: ditangani (S14)

## Asumsi

- Karyawan dapat menandai apakah atasan berhalangan melalui form pengajuan 'Ajukan permintaan cuti'.
- Pilihan atasan pengganti atau HRD akan ditangani pada integrasi cabang berikutnya (C2/C5).
- Karyawan memilih opsi peninjau pengganti pada saat pengajuan cuti (LV-001) ketika menandai atasan berhalangan.
- Data pilihan peninjau disimpan dalam entitas leave_requests agar alur peninjauan pengganti dapat menentukan tugas peninjauan yang aktif.
- Perubahan C3 merepresentasikan pergeseran sequence flow grafis di BPMN dari task 'Tinjau permintaan cuti' langsung ke 'Catat cuti disetujui' menjadi menuju routing XOR merge [R3] yang kemudian mengevaluasi kondisi persetujuan secara terpusat.
- Logika persetujuan oleh atasan pada tugas 'Tinjau permintaan cuti' tetap menghasilkan luaran keputusan yang sama untuk diproses oleh gateway berikutnya.
- Penghapusan cabang langsung dari 'Tinjau permintaan cuti' ke 'Catat penolakan cuti' (C4) merupakan restrukturisasi alur BPMN di mana hasil tinjauan dialirkan ke join/gateway [R3] ('Cuti disetujui?'), sehingga logika bisnis dan endpoint eksekusi penolakan di backend tidak ditiadakan melainkan diintegrasikan ke evaluasi keputusan terpusat.
- Daftar pengguna dengan peran HRD dan atasan pengganti dapat diambil dari daftar karyawan yang sudah ada melalui endpoint employees.
- Bila atasan_berhalangan bernilai false, pengajuan cuti diproses langsung melalui jalur normal 'Tinjau permintaan cuti' seperti sebelumnya.
- Atasan pengganti memiliki role manager dalam data employees dan dipilih oleh pemohon saat atasan utama berhalangan.
- Pengguna dengan peran HRD memiliki role 'hrd' pada data tabel employees.
- Dukungan penyimpanan status per peninjau (atasan pengganti dan HRD) diperlukan agar sistem dapat mengetahui apakah seluruh peninjau yang dipilih sudah menyetujui atau ada yang menolak.
- Peran HRD diidentifikasi menggunakan string 'hrd' pada kolom role tabel employees.
- Pengguna HRD dapat dipilih melalui selector aktor yang sudah ada pada LeaveWorkspace.
- Jika atasan tidak berhalangan, alur langsung mengalir dari 'Tinjau permintaan cuti' melalui GW-LV-HALANGAN-MERGE menuju keputusan akhir persetujuan/penolakan (GW-LV-DECISION).

## Risiko

- Apakah penolakan oleh salah satu peninjau pengganti harus langsung membatalkan peninjauan yang tersisa atau membiarkan peninjau lainnya tetap dapat memberikan catatan evaluasi sebelum finalisasi?
- Apakah atasan pengganti yang dipilih harus memiliki tingkatan jabatan tertentu atau cukup setiap pengguna dengan peran 'manager' selain pemohon?
- Bila karyawan memilih kedua peninjau (atasan pengganti dan HRD), apakah penolakan langsung membatalkan peninjauan yang tersisa atau membiarkan peninjau lain tetap melihat statusnya?
- Jika data karyawan yang dikembalikan backend belum memuat karyawan dengan role 'manager' lain selain pemohon, dropdown atasan pengganti akan kosong sehingga pengajuan dengan atasan pengganti tidak dapat dilanjutkan.
- Bila kedua peninjau pengganti (Atasan Pengganti dan HRD) dipilih, bagaimana indikasi status parsial (misal salah satu sudah setuju sementara yang lain belum) ditampilkan pada UI sebelum keputusan final terbentuk?
- Jika kedua peninjau pengganti (Atasan Pengganti dan HRD) melakukan aksi review secara hampir bersamaan, race condition dapat terjadi pada pemutakhiran status agregasi permintaan cuti di tabel leave_requests; pengujian konkurensi diperlukan.
- Kondisi perlombaan (race condition) pada konkurensi saat atasan pengganti dan HRD melakukan peninjauan secara bersamaan; penanganan agregasi status pada Store/DB harus menggunakan row locking (SELECT ... FOR UPDATE) atau transaksi serializable.

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`state.sync_chosen`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestWithSubstituteReviewers`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestReviewSubstituteAndHRD`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubstituteAndHRDReviewEndpoints`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 15 calls · 154497 tokens · 113 s
