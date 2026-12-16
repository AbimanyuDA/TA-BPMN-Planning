# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-14 06:02 UTC

## Ringkasan

Rencana ini menambahkan alur peninjau pengganti dan peninjauan oleh HRD saat atasan berhalangan, mencakup migrasi basis data, penyesuaian domain dan usecase service, endpoint API baru, serta antarmuka form pengajuan dan panel peninjauan atasan pengganti dan HRD.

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

- **Temuan review**: Item checklist transisi status dokumen untuk aktivitas baru LV-032 (Tinjau sebagai atasan pengganti) dan LV-033 (Tinjau oleh HRD) belum memiliki langkah implementasi status dan siklus transisi yang jelas ketika dokumen sedang menunggu salah satu atau kedua peninjau tersebut.
- **Belum ada langkahnya**: Status the document enters, and the transitions into and out of it (untuk: Added "Tinjau sebagai atasan pengganti" (Atasan) on a branch of a decision.; Added "Tinjau oleh HRD" (HRD) on a branch of a decision.)
- **Perlu dikonfirmasi**: Apakah atasan pengganti dapat melihat seluruh detail riwayat cuti karyawan atau hanya pengajuan yang secara eksplisit menunjuk dirinya?
- **Perlu dikonfirmasi**: Bagaimana urutan peninjauan jika kedua peninjau (atasan pengganti dan HRD) dipilih: apakah paralel independen atau ada hierarki persetujuan tertentu?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5, S6, S7 | S8, S9 | S16, S17 |
| Tinjau sebagai atasan pengganti · `ADD_DECISION` | S1, S2 | S3, S5, S6, S7 | S8, S10 | S16, S18, S19 |
| Tinjau sebagai atasan pengganti · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S11, S14 | S20, S21 |
| Tinjau oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S12, S13, S15 | S19, S21, S22 |
| Cuti disetujui? · `NOTE_CHANGED` | S1, S2 | S4, S5, S6 | - | S18 |
| HRD · `LANE_ADDED` | S1, S2 | S7 | S8, S13 | S23 |

## Langkah per lapisan

### Database

#### S1. Migrasi skema basis data untuk peninjau pengganti, peran HRD, dan keputusan per-peninjau

**CREATE** `backend/migrations/000003_add_substitute_reviewers.up.sql` · disimpulkan · 100%

Membuat file migrasi 000003_add_substitute_reviewers.up.sql yang memodifikasi batasan tabel employees untuk peran 'hrd', menambahkan data awal HRD, dan menambahkan kolom konfigurasi serta kolom hasil peninjauan oleh atasan pengganti dan HRD pada tabel leave_requests.

**Alasan:** Sesuai keputusan analis untuk C2, C5, C6, C7, dan C8, sistem memerlukan penambahan kolom konfigurasi dan keputusan peninjau pengganti pada tabel leave_requests serta pembaruan CHECK constraint peran 'hrd' pada employees.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti', 'hrd') ON CONFLICT (id) DO NOTHING;

ALTER TABLE leave_requests
    ADD COLUMN atasan_berhalangan BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN pilih_atasan_pengganti BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN pilih_hrd BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN atasan_pengganti_id TEXT REFERENCES employees (id),
    ADD COLUMN substitute_decision TEXT CHECK (substitute_decision IN ('setujui', 'tolak')),
    ADD COLUMN substitute_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN substitute_decided_at TIMESTAMPTZ,
    ADD COLUMN hrd_reviewer_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_decision TEXT CHECK (hrd_decision IN ('setujui', 'tolak')),
    ADD COLUMN hrd_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN hrd_decided_at TIMESTAMPTZ;

ALTER TABLE leave_requests ADD CONSTRAINT check_substitute_reviewer_chosen CHECK (
    NOT atasan_berhalangan OR (pilih_atasan_pengganti OR pilih_hrd)
);
ALTER TABLE leave_requests ADD CONSTRAINT check_substitute_manager_id CHECK (
    NOT pilih_atasan_pengganti OR atasan_pengganti_id IS NOT NULL
);
```

**Kriteria penerimaan:**

- Migrasi 000003_add_substitute_reviewers.up.sql berhasil dieksekusi tanpa error.
- Role 'hrd' valid untuk tabel employees dan 'e-siti' terdaftar dengan role 'hrd'.
- Kolom atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, atasan_pengganti_id, substitute_decision, substitute_note, substitute_decided_at, hrd_reviewer_id, hrd_decision, hrd_note, hrd_decided_at tersedia pada tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Migrasi rollback untuk skema peninjau pengganti dan peran HRD

**CREATE** `backend/migrations/000003_add_substitute_reviewers.down.sql` · disimpulkan · 100%

Membuat file rollback migrasi 000003_add_substitute_reviewers.down.sql untuk menghapus batasan dan kolom yang ditambahkan ke tabel leave_requests, menghapus record 'e-siti', serta mengembalikan batasan peran employees ke 'employee' dan 'manager'.

**Alasan:** Setiap file migrasi up wajib memiliki padanan down migration agar perubahan skema database dapat dibatalkan dengan konsisten ke kondisi migrasi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_substitute_manager_id,
    DROP CONSTRAINT IF EXISTS check_substitute_reviewer_chosen,
    DROP COLUMN IF EXISTS hrd_decided_at,
    DROP COLUMN IF EXISTS hrd_note,
    DROP COLUMN IF EXISTS hrd_decision,
    DROP COLUMN IF EXISTS hrd_reviewer_id,
    DROP COLUMN IF EXISTS substitute_decided_at,
    DROP COLUMN IF EXISTS substitute_note,
    DROP COLUMN IF EXISTS substitute_decision,
    DROP COLUMN IF EXISTS atasan_pengganti_id,
    DROP COLUMN IF EXISTS pilih_hrd,
    DROP COLUMN IF EXISTS pilih_atasan_pengganti,
    DROP COLUMN IF EXISTS atasan_berhalangan;

DELETE FROM employees WHERE id = 'e-siti';

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003_add_substitute_reviewers.down.sql dapat dieksekusi setelah up migration dan mengembalikan skema ke state 000002 tanpa error.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Simpan field atasan berhalangan dan konfigurasi peninjau pengganti saat pembuatan permintaan cuti

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 100%

Memperbarui method Create pada adapter postgres store untuk memasukkan nilai kolom atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan atasan_pengganti_id ke dalam perintah INSERT tabel leave_requests.

**Alasan:** Menyimpan data pilihan karyawan saat mengajukan cuti dengan peninjau pengganti (C2, C5) ke database relasional.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (
	employee_id, start_date, end_date, days, reason, status, created_at,
	atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, atasan_pengganti_id
)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
			req.AtasanBerhalangan, req.PilihAtasanPengganti, req.PilihHRD, req.AtasanPenggantiID,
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

- Kolom atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, dan atasan_pengganti_id tersimpan saat pemanggilan Store.Create.
- Event audit trace tetap tersimpan bersamaan dalam transaksi yang sama.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Perbarui Store untuk mendukung pembacaan dan penyimpanan keputusan peninjauan oleh peninjau pengganti dan HRD

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Memperbarui query SELECT dan helper scan pada store.go agar membaca kolom peninjau pengganti baru (atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, atasan_pengganti_id, substitute_decision, substitute_note, substitute_decided_at, hrd_reviewer_id, hrd_decision, hrd_note, hrd_decided_at). Menambahkan method SaveSubstituteReview pada Store untuk memperbarui record keputusan peninjau (atasan pengganti atau HRD) secara atomik dengan status guard SUBMITTED, memperbarui status akhir dokumen (SUBMITTED/APPROVED/REJECTED), dan mencatat event audit trace.

**Alasan:** Diperlukan untuk membaca seluruh atribut peninjauan pengganti kembali ke entitas domain dan mencatat review per peninjau (LV-032 dan LV-033) sesuai kontrak use case Service.

```go
// SaveSubstituteReview menyimpan keputusan LV-032 (atasan pengganti) atau LV-033 (HRD)
func (s Store) SaveSubstituteReview(ctx context.Context, reqID string, reviewerID string, isHRD bool, decision string, note string, decidedAt time.Time, finalStatus domain.Status, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		query := `
UPDATE leave_requests
SET substitute_decision = $2, substitute_note = $3, substitute_decided_at = $4, status = $5, reviewer_id = COALESCE(reviewer_id, $6), review_note = COALESCE(NULLIF(review_note, ''), $3), decided_at = CASE WHEN $5 IN ('APPROVED', 'REJECTED') THEN $4 ELSE decided_at END
WHERE id::text = $1 AND status = 'SUBMITTED' AND substitute_decision IS NULL`
		if isHRD {
			query = `
UPDATE leave_requests
SET hrd_reviewer_id = $6, hrd_decision = $2, hrd_note = $3, hrd_decided_at = $4, status = $5, reviewer_id = COALESCE(reviewer_id, $6), review_note = COALESCE(NULLIF(review_note, ''), $3), decided_at = CASE WHEN $5 IN ('APPROVED', 'REJECTED') THEN $4 ELSE decided_at END
WHERE id::text = $1 AND status = 'SUBMITTED' AND hrd_decision IS NULL`
		}
		tag, err := tx.Exec(ctx, query, reqID, decision, note, decidedAt, string(finalStatus), reviewerID)
		if err != nil {
			return fmt.Errorf("save substitute review: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, reviewerID, trace, string(finalStatus), map[string]any{"decision": decision, "note": note, "is_hrd": isHRD})
	})
}
```

**Kriteria penerimaan:**

- Request dan Requests membaca seluruh kolom konfigurasi dan keputusan peninjau pengganti ke domain.LeaveRequest.
- SaveSubstituteReview memperbarui field peninjau yang sesuai dan mengembalikan domain.ErrConflict jika review sudah pernah dicatat atau status bukan SUBMITTED.
- Catatan leave_events tersimpan dengan trace yang sesuai (TraceReviewSubstitute atau TraceReviewHRD).

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:43-51` (exemplar)

#### S5. Perbarui entitas domain, konstanta peran/trace, dan validasi review peninjau pengganti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Menambahkan RoleHRD ('hrd'), TraceReviewSubstitute ('LV-032'), dan TraceReviewHRD ('LV-033'). Memperbarui struct LeaveRequest dengan field atasan_berhalangan, pilih_atasan_pengganti, pilih_hrd, atasan_pengganti_id, serta field keputusan masing-masing peninjau pengganti. Memperbarui NewRequest untuk memvalidasi bahwa jika atasan berhalangan, minimal salah satu peninjau pengganti dipilih dan jika memilih atasan pengganti maka atasan_pengganti_id wajib diisi. Menambahkan fungsi DecideSubstitute dan DecideHRD untuk memvalidasi otorisasi peran, memastikan aktor tidak mereview permintaannya sendiri, dan menghitung status akhir pengajuan: ditolak jika salah satu menolak, atau disetujui jika seluruh peninjau yang dipilih telah menyetujui.

**Alasan:** Sesuai keputusan BPMN pada peninjau pengganti (C1, C2, C5, C6, C7), pengajuan cuti dengan atasan berhalangan memerlukan pemilihan peninjau pengganti (atasan pengganti atau HRD), validasi aturan review masing-masing pihak, serta agregasi keputusan.

```go
const (
	RoleHRD Role = "hrd"
	TraceReviewSubstitute = "LV-032"
	TraceReviewHRD        = "LV-033"
)

var (
	ErrNoSubstituteChosen = errors.New("paling sedikit satu peninjau pengganti harus dipilih")
	ErrSubstituteRequired = errors.New("atasan pengganti wajib dipilih")
)

func (r LeaveRequest) AggregateStatus(subDecision, hrdDecision Decision) Status {
	if (r.PilihAtasanPengganti && subDecision == DecisionReject) || (r.PilihHRD && hrdDecision == DecisionReject) {
		return StatusRejected
	}
	subOk := !r.PilihAtasanPengganti || subDecision == DecisionApprove
	hrdOk := !r.PilihHRD || hrdDecision == DecisionApprove
	if subOk && hrdOk {
		return StatusApproved
	}
	return StatusSubmitted
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan error ErrNoSubstituteChosen jika AtasanBerhalangan true tetapi tidak memilih atasan pengganti maupun HRD
- NewRequest menghasilkan error ErrSubstituteRequired jika PilihAtasanPengganti true tetapi AtasanPenggantiID kosong
- DecideSubstitute menolak jika aktor bukan RoleManager atau bukan AtasanPenggantiID yang ditunjuk, atau jika aktor adalah pemohon sendiri
- DecideHRD menolak jika aktor bukan RoleHRD atau aktor adalah pemohon sendiri
- Evaluasi keputusan menghasilkan StatusRejected jika salah satu menolak, StatusApproved jika semua yang dipilih menyetujui, atau tetap StatusSubmitted jika masih menunggu peninjau lain

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S6. Perbarui SubmitInput dan tambahkan use case ReviewAsSubstitute serta ReviewByHRD

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Menambahkan field AtasanBerhalangan, PilihAtasanPengganti, PilihHRD, dan AtasanPenggantiID pada SubmitInput, serta meneruskannya pada pemanggilan domain.NewRequest di Service.Submit. Menambahkan method ReviewAsSubstitute dan ReviewByHRD pada struct Service untuk memvalidasi aktor, memanggil Store.SaveSubstituteReview dengan evaluasi status akhir menggunakan aturan agregasi domain, dan mencatat event audit trace yang sesuai (TraceReviewSubstitute atau TraceReviewHRD).

**Alasan:** Mendukung alur pendelegasian peninjauan saat atasan berhalangan ke atasan pengganti dan/atau HRD serta memastikan penyimpanan keputusan dilakukan sesuai aturan agregasi alur baru.

```go
type SubmitInput struct {
	StartDate            string `json:"startDate"`
	EndDate              string `json:"endDate"`
	Reason               string `json:"reason"`
	AtasanBerhalangan    bool   `json:"atasanBerhalangan"`
	PilihAtasanPengganti bool   `json:"pilihAtasanPengganti"`
	PilihHRD             bool   `json:"pilihHRD"`
	AtasanPenggantiID    string `json:"atasanPenggantiId"`
}

func (s Service) ReviewAsSubstitute(ctx context.Context, actorID, requestID string, decision domain.Decision, note string) (domain.LeaveRequest, error) {
	// Validasi aktor & request, hitung finalStatus via req.AggregateStatus, simpan via Store.SaveSubstituteReview
	return s.reviewSubstituteHelper(ctx, actorID, requestID, decision, note, false)
}

func (s Service) ReviewByHRD(ctx context.Context, actorID, requestID string, decision domain.Decision, note string) (domain.LeaveRequest, error) {
	return s.reviewSubstituteHelper(ctx, actorID, requestID, decision, note, true)
}
```

**Kriteria penerimaan:**

- Service.Submit menyimpan data pengajuan beserta informasi atasan berhalangan dan pilihan peninjau pengganti
- Service.ReviewAsSubstitute berhasil merekam keputusan atasan pengganti dan memperbarui status pengajuan
- Service.ReviewByHRD berhasil merekam keputusan HRD dan memperbarui status pengajuan
- Konflik dikembalikan (ErrConflict) jika pengajuan sudah bukan SUBMITTED atau peninjau yang bersangkutan sudah pernah mereview

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S7. Daftarkan endpoint review pengganti dan HRD serta perbarui payload penanganan submit

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6

Menambahkan rute POST /api/v1/leave-requests/{id}/substitute-review/approve, POST /api/v1/leave-requests/{id}/substitute-review/reject, POST /api/v1/leave-requests/{id}/hrd-review/approve, dan POST /api/v1/leave-requests/{id}/hrd-review/reject pada Register. Menambahkan handler method reviewSubstitute dan reviewHRD yang membaca path parameter ID, mendekode reviewInput, dan memanggil Service.ReviewAsSubstitute atau Service.ReviewByHRD. Memperbarui pemetaan error pada tabel failures untuk ErrNoSubstituteChosen dan ErrSubstituteRequired.

**Alasan:** Menyediakan akses HTTP bagi user task peninjauan oleh Atasan Pengganti (LV-032) dan HRD (LV-033) serta meneruskan input pemilihan peninjau saat pengajuan (C1, C2, C5, C6, C8).

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute/approve", h.substituteApprove)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute/reject", h.substituteReject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/hrd/approve", h.hrdApprove)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/hrd/reject", h.hrdReject)
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/substitute/approve dan reject merespons 200 OK dengan data permintaan yang telah diperbarui
- Endpoint POST /api/v1/leave-requests/{id}/hrd/approve dan reject merespons 200 OK dengan data permintaan yang telah diperbarui
- Mengembalikan status 403 Forbidden bila aktor tidak berwenang meninjau sebagai atasan pengganti atau HRD
- Mengembalikan status 400 Bad Request jika penolakan tidak disertai catatan

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui interface TypeScript dan tambahkan fungsi client API untuk peninjauan atasan pengganti dan HRD

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S5, S6

Memperbarui tipe Role agar mencakup 'hrd'. Menambahkan field AtasanBerhalangan, PilihAtasanPengganti, PilihHRD, dan AtasanPenggantiID pada LeaveRequestInput dan LeaveRequest. Menambahkan fungsi reviewAsSubstitute dan reviewLeaveRequestAsHRD yang menerima actorId, requestId, decision ('approve' | 'reject'), dan note opsional/wajib.

**Alasan:** Frontend memerlukan penyesuaian payload pengajuan cuti berhalangan serta fungsi pemanggilan endpoint peninjauan pengganti dan HRD sesuai kontrak backend.

```tsx
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  atasanBerhalangan?: boolean;
  pilihAtasanPengganti?: boolean;
  pilihHRD?: boolean;
  atasanPenggantiId?: string;
}

export function reviewAsSubstitute(actorId: string, id: string, decision: "approve" | "reject", note?: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/substitute/${decision}`, actorId, {
    method: "POST",
    body: JSON.stringify({ note: note ?? "" }),
  });
}

export function reviewLeaveRequestAsHRD(actorId: string, id: string, decision: "approve" | "reject", note?: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/hrd/${decision}`, actorId, {
    method: "POST",
    body: JSON.stringify({ note: note ?? "" }),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role mengizinkan nilai 'hrd'
- submitLeaveRequest mengirimkan nilai field atasanBerhalangan, pilihAtasanPengganti, pilihHRD, dan atasanPenggantiId jika tersedia
- reviewAsSubstitute memanggil endpoint /substitute/approve atau /substitute/reject dengan header actorId dan body catatan yang sesuai
- reviewLeaveRequestAsHRD memanggil endpoint /hrd/approve atau /hrd/reject dengan header actorId dan body catatan yang sesuai

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S9. Tambahkan opsi atasan berhalangan dan kontrol peninjau pengganti pada form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Menambahkan state dan input checkbox 'Atasan sedang berhalangan' pada LeaveRequestForm sesuai keputusan gateway C1. Jika dicentang, tampilkan komponen LeaveSubstituteSelector dan teruskan nilai atasanBerhalangan, pilihAtasanPengganti, pilihHRD, serta atasanPenggantiId ke fungsi API submitLeaveRequest. Validasi bahwa bila atasan berhalangan, minimal satu peninjau pengganti harus dipilih dan jika memilih atasan pengganti maka nama atasan pengganti wajib dipilih.

**Alasan:** Sesuai perubahan BPMN C1 (ADD_BRANCH) dan checklist ui.decision, karyawan menandai saat mengajukan bila atasannya sedang berhalangan sehingga alur dialihkan ke pemilihan peninjau pengganti.

```tsx
import { LeaveSubstituteSelector } from './leave-substitute-selector';
import type { Employee } from '@/lib/api';

interface LeaveRequestFormProps {
  actorId: string;
  employees?: Employee[];
  onSubmitted: (req: any) => void;
}

// di dalam LeaveRequestForm:
const [atasanBerhalangan, setAtasanBerhalangan] = useState(false);
const [pilihAtasanPengganti, setPilihAtasanPengganti] = useState(false);
const [pilihHrd, setPilihHrd] = useState(false);
const [atasanPenggantiId, setAtasanPenggantiId] = useState('');

if (atasanBerhalangan && !pilihAtasanPengganti && !pilihHrd) {
  setError('Paling sedikit satu peninjau pengganti harus dipilih.');
  return;
}
if (atasanBerhalangan && pilihAtasanPengganti && !atasanPenggantiId) {
  setError('Atasan pengganti wajib dipilih.');
  return;
}
await submitLeaveRequest(actorId, {
  startDate,
  endDate,
  reason,
  atasanBerhalangan,
  pilihAtasanPengganti,
  pilihHRD: pilihHrd,
  atasanPenggantiId: pilihAtasanPengganti ? atasanPenggantiId : undefined,
});
```

**Kriteria penerimaan:**

- Checkbox 'Atasan sedang berhalangan' muncul di form pengajuan cuti.
- Komponen pemilihan peninjau pengganti tampil saat checkbox dicentang.
- Validasi error muncul jika dicentang tetapi tidak ada peninjau pengganti yang dipilih.
- submitLeaveRequest mengirimkan payload konfigurasi peninjau pengganti ke API.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S10. Buat komponen pemilihan peninjau pengganti untuk karyawan

**CREATE** `frontend/features/leave/leave-substitute-selector.tsx` · `LeaveSubstituteSelector` · disimpulkan · 95%

Bergantung pada: S7, S8

Membuat komponen LeaveSubstituteSelector yang menampilkan opsi pilihan peninjau pengganti: checkbox 'Atasan Pengganti' dan checkbox 'HRD'. Jika opsi atasan pengganti dipilih, sediakan dropdown select berisi daftar manajer aktif selain aktor saat ini.

**Alasan:** Sesuai gateway inklusif C2 dan checklist ui.outcome, karyawan harus memilih paling sedikit satu peninjau pengganti: atasan pengganti, HRD, atau keduanya.

```tsx
import type { Employee } from '@/lib/api';

interface LeaveSubstituteSelectorProps {
  employees: Employee[];
  currentActorId: string;
  pilihAtasanPengganti: boolean;
  setPilihAtasanPengganti: (v: boolean) => void;
  pilihHrd: boolean;
  setPilihHrd: (v: boolean) => void;
  atasanPenggantiId: string;
  setAtasanPenggantiId: (id: string) => void;
}

export function LeaveSubstituteSelector({ employees, currentActorId, pilihAtasanPengganti, setPilihAtasanPengganti, pilihHrd, setPilihHrd, atasanPenggantiId, setAtasanPenggantiId }: LeaveSubstituteSelectorProps) {
  const managers = employees.filter((e) => e.role === 'manager' && e.id !== currentActorId);
  return (
    <fieldset className="leave-substitute-selector">
      <legend>Pilih Peninjau Pengganti</legend>
      <label className="leave-checkbox">
        <input type="checkbox" checked={pilihAtasanPengganti} onChange={(e) => setPilihAtasanPengganti(e.target.checked)} /> Atasan Pengganti
      </label>
      {pilihAtasanPengganti && (
        <label>
          Nama Atasan Pengganti
          <select required value={atasanPenggantiId} onChange={(e) => setAtasanPenggantiId(e.target.value)}>
            <option value="">-- Pilih Atasan --</option>
            {managers.map((m) => (<option key={m.id} value={m.id}>{m.name}</option>))}
          </select>
        </label>
      )}
      <label className="leave-checkbox">
        <input type="checkbox" checked={pilihHrd} onChange={(e) => setPilihHrd(e.target.checked)} /> HRD
      </label>
    </fieldset>
  );
}
```

**Kriteria penerimaan:**

- Komponen menampilkan opsi checkbox peninjau Atasan Pengganti dan HRD.
- Dropdown select menampilkan manajer yang dapat dipilih saat opsi Atasan Pengganti dicentang.
- Aktor yang mengajukan cuti tidak dapat memilih dirinya sendiri sebagai atasan pengganti.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Perbarui LeaveReviewPanel untuk mendukung tugas peninjauan oleh atasan pengganti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Memperbarui filter daftar peninjauan pada LeaveReviewPanel agar memasukkan permintaan cuti di mana aktor berstatus sebagai atasan pengganti (atasanBerhalangan = true, pilihAtasanPengganti = true, atasanPenggantiId === actorId, dan substituteDecision belum terisi). Saat menyetujui atau menolak sebagai atasan pengganti, panggil fungsi API reviewAsSubstitute.

**Alasan:** Sesuai aktivitas baru C5 (LV-032 'Tinjau sebagai atasan pengganti') dan checklist ui.screen serta ui.status_label, atasan yang ditunjuk sebagai pengganti harus dapat melihat dan memutuskan permohonan cuti pada panel peninjauan atasan.

```tsx
import { approveLeaveRequest, rejectLeaveRequest, reviewAsSubstitute } from '@/lib/api';

export function LeaveReviewPanel({ actorId, requests, onDecided }: LeaveReviewPanelProps) {
  const waiting = requests.filter((r) => {
    if (r.status !== 'SUBMITTED' || r.employeeId === actorId) return false;
    if (r.atasanBerhalangan) {
      return r.pilihAtasanPengganti && r.atasanPenggantiId === actorId && !r.substituteDecision;
    }
    return !r.reviewerId;
  });

  // Di dalam ReviewItem saat memutuskan:
  const isSubstitute = request.atasanBerhalangan && request.atasanPenggantiId === actorId;
  const decided = isSubstitute
    ? await reviewAsSubstitute(actorId, request.id, decision, decision === 'reject' ? note : undefined)
    : decision === 'approve'
      ? await approveLeaveRequest(actorId, request.id)
      : await rejectLeaveRequest(actorId, request.id, note);
  onDecided(decided);
}
```

**Kriteria penerimaan:**

- Permintaan cuti yang menunjuk aktor sebagai atasan pengganti muncul di panel peninjauan saat status masih SUBMITTED.
- Aksi setujui/tolak memanggil reviewAsSubstitute ketika diputuskan oleh atasan pengganti.
- Atasan tidak dapat meninjau pengajuannya sendiri.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/lib/api.ts:68-70` (baseline)
- `frontend/lib/api.ts:73-78` (baseline)

#### S12. Buat panel antarmuka peninjauan cuti untuk pengguna dengan peran HRD

**CREATE** `frontend/features/leave/leave-hrd-review-panel.tsx` · `LeaveHRDReviewPanel` · disimpulkan · 95%

Bergantung pada: S7, S8

Membuat komponen LeaveHRDReviewPanel untuk menampilkan permohonan cuti yang memerlukan persetujuan HRD (atasanBerhalangan = true, pilihHRD = true, hrdDecision masih kosong, status SUBMITTED, dan bukan pengajuan HRD sendiri). Sediakan tombol Setujui dan Tolak (dengan catatan wajib saat tolak) yang memanggil reviewLeaveRequestAsHRD.

**Alasan:** Sesuai aktivitas baru C6 (LV-033 'Tinjau oleh HRD') dan checklist ui.screen serta ui.status_label, pengguna dengan peran HRD memerlukan antarmuka khusus untuk meninjau dan memutuskan permohonan cuti.

```tsx
import { useState } from 'react';
import { formatRange } from './status';
import { reviewLeaveRequestAsHRD, APIError, type LeaveRequest } from '@/lib/api';

interface LeaveHRDReviewPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onDecided: (req: LeaveRequest) => void;
}

export function LeaveHRDReviewPanel({ actorId, requests, onDecided }: LeaveHRDReviewPanelProps) {
  const waiting = requests.filter((r) => r.status === 'SUBMITTED' && r.employeeId !== actorId && r.atasanBerhalangan && r.pilihHRD && !r.hrdDecision);
  return (
    <section className="leave-card leave-card--hrd" aria-labelledby="leave-hrd-review-title">
      <h2 id="leave-hrd-review-title">Menunggu peninjauan HRD</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang menunggu peninjauan HRD.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((req) => (
            <HRDReviewItem key={req.id} actorId={actorId} request={req} onDecided={onDecided} />
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- LeaveHRDReviewPanel menampilkan permohonan yang menunggu persetujuan HRD.
- Menyetujui atau menolak permohonan memanggil API reviewLeaveRequestAsHRD.
- Penolakan permohonan wajib menyertakan catatan penolakan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S13. Perbarui ruang kerja cuti untuk mendukung navigasi dan rendering antarmuka peran HRD

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S7, S8

Memperbarui LeaveWorkspace agar mendeteksi peran 'hrd', merender LeaveHRDReviewPanel untuk pengguna berperan HRD, menampilkan daftar 'Semua permintaan cuti' untuk HRD dan manajer, serta meneruskan properti daftar karyawan (employees) ke LeaveRequestForm.

**Alasan:** Sesuai penambahan lane baru HRD pada C8 (checklist ui.navigation) dan aktivitas C6 (checklist ui.screen), aktor berperan HRD harus diarahkan ke antarmuka peninjauan HRD di workspace.

```tsx
import { LeaveHRDReviewPanel } from './leave-hrd-review-panel';

// di dalam LeaveWorkspace:
const actor = employees.find((e) => e.id === actorId);
const isManager = actor?.role === 'manager';
const isHRD = actor?.role === 'hrd';

return (
  <div className="leave-grid">
    <div>
      <LeaveRequestForm actorId={actorId} employees={employees} onSubmitted={reload} />
    </div>
    <div className="leave-main-stack">
      {isManager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
      {isHRD && <LeaveHRDReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
      <LeaveList title="Permintaan saya" requests={requests.filter((r) => r.employeeId === actorId)} />
      {(isManager || isHRD) && (
        <LeaveList title="Semua permintaan cuti" requests={requests} showEmployee />
      )}
    </div>
  </div>
);
```

**Kriteria penerimaan:**

- Pengguna dengan peran 'hrd' melihat LeaveHRDReviewPanel.
- Pengguna dengan peran 'hrd' dapat melihat daftar 'Semua permintaan cuti'.
- Daftar karyawan berhasil diteruskan ke LeaveRequestForm untuk pemilihan atasan pengganti.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S14. Tambahkan styling badge dan indikator peran atasan pengganti pada layar peninjauan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Menambahkan styling CSS untuk badge penanda atasan pengganti (.leave-review__badge--substitute) dan styling elemen pemilih peninjau pengganti (.leave-substitute-selector, .leave-checkbox) dengan menggunakan token tema warna yang sudah tersedia (--color-line, --radius, --color-pending, --color-pending-bg).

**Alasan:** Memenuhi checklist style.screen untuk aktivitas C5 (LV-032 'Tinjau sebagai atasan pengganti') agar peninjau pengganti memiliki kejelasan visual saat meninjau dan komponen form tersusun rapi.

```css
.leave-substitute-selector {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  padding: 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}

.leave-review__badge--substitute {
  display: inline-block;
  margin-left: 8px;
  padding: 2px 8px;
  border-radius: var(--radius);
  font-size: 0.75rem;
  font-weight: 600;
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Styling fieldset dan checkbox peninjau pengganti tersaji rapi dan proporsional.
- Tersedia kelas styling .leave-review__badge--substitute yang konsisten dengan token desain di globals.css.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

#### S15. Tambahkan styling aksen untuk panel peninjauan HRD

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S12, S13

Menambahkan kelas styling penanda panel HRD (.leave-card--hrd) pada leave.css dengan memanfaatkan token CSS variable aksen (--color-accent) yang konsisten dengan tema desain.

**Alasan:** Sesuai checklist style.screen untuk aktivitas C6, panel HRD memerlukan aksen visual penanda antarmuka peninjau HRD.

```css
.leave-card--hrd {
  border-left: 4px solid var(--color-accent);
}
```

**Kriteria penerimaan:**

- Panel LeaveHRDReviewPanel memiliki garis aksen border-left berwarna hijau aksen yang membedakannya dari panel umum.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S16. Uji interaksi checkbox atasan berhalangan dan validasi peninjau pengganti pada form pengajuan

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S10

Menambahkan unit test pada `leave-request-form.test.tsx` untuk memverifikasi perilaku komponen: (1) Menampilkan pemilih peninjau pengganti ketika checkbox 'Atasan sedang berhalangan' dicentang; (2) Memvalidasi keharusan memilih minimal satu peninjau pengganti jika opsi berhalangan dipilih; (3) Memvalidasi pemilihan dropdown atasan pengganti jika opsi atasan pengganti dicentang; (4) Memastikan fungsi submitLeaveRequest dipanggil dengan data payload atasanBerhalangan, pilihAtasanPengganti, pilihHRD, dan atasanPenggantiId.

**Alasan:** Sesuai keputusan C1 dan C2, form pengajuan harus menangani cabang baru di mana atasan berhalangan dan karyawan memilih peninjau pengganti (atasan pengganti, HRD, atau keduanya).

```tsx
it('validates substitute selection when atasan berhalangan is checked', async () => {
  const user = userEvent.setup();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} employees={[{ id: 'e-budi', name: 'Budi', role: 'manager' }]} />);
  await user.type(screen.getByLabelText('Mulai'), '2026-11-17');
  await user.type(screen.getByLabelText('Selesai'), '2026-11-19');
  await user.type(screen.getByLabelText('Alasan'), 'Cuti');
  await user.click(screen.getByRole('checkbox', { name: /atasan sedang berhalangan/i }));
  await user.click(screen.getByRole('button', { name: 'Ajukan' }));
  expect(screen.getByRole('alert')).toHaveTextContent('Paling sedikit satu peninjau pengganti harus dipilih.');
});
```

**Kriteria penerimaan:**

- Pesan kesalahan muncul jika atasan berhalangan dicentang tanpa memilih peninjau pengganti.
- submitLeaveRequest terpanggil dengan payload peninjau pengganti saat validasi terpenuhi.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S17. Uji use case Submit pengajuan cuti dengan atasan berhalangan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 100%

Bergantung pada: S9

Menambahkan test case pada `backend/internal/leave/application/service_test.go` untuk menguji use case `Submit` saat atasan berhalangan bernilai true vs false, serta memastikan data flag peninjau tersimpan pada entitas dan tercatat trace `domain.TraceSubmit` ('LV-001').

**Alasan:** Sesuai C1 (ADD_BRANCH) pada gateway GW-LV-HALANGAN, pengajuan cuti dengan kondisi atasan berhalangan harus tersimpan dan dapat diteruskan ke alur peninjau pengganti.

```go
func TestSubmitWithSubstituteStoresRequest(t *testing.T) {
	store := leavetest.NewStore()
	in := input
	in.AtasanBerhalangan = true
	in.PilihHRD = true
	got, err := service(store).Submit(context.Background(), "e-rina", in)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !got.AtasanBerhalangan || !got.PilihHRD {
		t.Fatalf("want AtasanBerhalangan and PilihHRD true, got %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want trace LV-001, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memastikan Submit berhasil menyimpan pengajuan cuti dengan field AtasanBerhalangan dan PilihHRD.
- Trace LV-001 tercatat pada log kejadian.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S18. Uji validasi pembuatan permohonan pengganti dan aturan agregasi keputusan di domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 100%

Bergantung pada: S10

Menambahkan test case pada `leave_request_test.go` untuk memvalidasi: (1) `NewRequest` mengembalikan `ErrNoSubstituteChosen` bila atasan berhalangan dicentang namun tidak memilih atasan pengganti maupun HRD; (2) `NewRequest` mengembalikan `ErrSubstituteRequired` bila memilih atasan pengganti tanpa mencantumkan ID atasan pengganti; (3) Evaluasi method `AggregateStatus` untuk memastikan cuti disetujui hanya jika semua peninjau yang dipilih menyetujui, dan ditolak jika salah satu menolak.

**Alasan:** Sesuai keputusan C2 untuk gateway inklusif dan C7 untuk aturan agregasi keputusan peninjau pengganti pada catatan 'Cuti disetujui?'.

```go
func TestSubstituteValidationAndAggregation(t *testing.T) {
	req := LeaveRequest{PilihAtasanPengganti: true, PilihHRD: true}
	if got := req.AggregateStatus(DecisionApprove, DecisionReject); got != StatusRejected {
		t.Fatalf("want StatusRejected, got %v", got)
	}
	if got := req.AggregateStatus(DecisionApprove, ""); got != StatusSubmitted {
		t.Fatalf("want StatusSubmitted, got %v", got)
	}
	if got := req.AggregateStatus(DecisionApprove, DecisionApprove); got != StatusApproved {
		t.Fatalf("want StatusApproved, got %v", got)
	}
}
```

**Kriteria penerimaan:**

- AggregateStatus mengembalikan StatusRejected jika ada keputusan penolakan.
- AggregateStatus mengembalikan StatusApproved jika semua peninjau yang dipilih telah menyetujui.
- AggregateStatus mengembalikan StatusSubmitted jika keputusan belum lengkap.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S19. Uji endpoint pengajuan peninjau pengganti dan peninjauan oleh HRD via HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Bergantung pada: S15

Memperbarui `backend/internal/leave/adapter/http/handler_test.go` untuk menguji POST `/api/v1/leave-requests` dengan kombinasi peninjau pengganti, serta menguji endpoint POST `/api/v1/leave-requests/{id}/hrd/approve` dan `/reject`. Memastikan otorisasi ditolak (403 FORBIDDEN) bagi non-HRD dan diterima bagi peran HRD.

**Alasan:** Sesuai C2 (ADD_DECISION) dan C6 (peninjauan HRD beserta endpoint API-nya).

```go
func TestHRDReviewEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	h := server(store)
	_, b := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Cuti","atasanBerhalangan":true,"pilihHRD":true}`)
	id := b["data"].(map[string]any)["id"].(string)
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/hrd/approve", "e-dimas", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden, got %d", code)
	}
	code, b = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/hrd/approve", "e-siti", `{}`)
	if code != http.StatusOK || b["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("want 200 APPROVED, got %d %v", code, b)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan HRD mendapat respon HTTP 403 saat memanggil endpoint peninjauan HRD.
- Aktor HRD berhasil menyetujui permintaan cuti dan status terupdate menjadi APPROVED.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S20. Uji komponen LeaveReviewPanel untuk peninjauan sebagai atasan pengganti

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S14

Menambahkan test case komponen pada `leave-review-panel.test.tsx` untuk menguji tugas peninjauan LV-032 (Tinjau sebagai atasan pengganti): menampilkan badge penanda atasan pengganti, memverifikasi permohonan tampil pada daftar atasan pengganti yang ditunjuk, serta memastikan aksi persetujuan dan penolakan memanggil API `reviewAsSubstitute` dengan parameter yang benar.

**Alasan:** Sesuai C5 (ACTIVITY_ADDED: Tinjau sebagai atasan pengganti) untuk memenuhi checklist test.ui pada komponen antarmuka yang berubah.

```tsx
it('renders substitute badge and calls reviewAsSubstitute when decided', async () => {
  const subReq: api.LeaveRequest = {
    ...base,
    atasanBerhalangan: true,
    pilihAtasanPengganti: true,
    atasanPenggantiId: 'e-budi',
  };
  const spy = vi.spyOn(api, 'reviewAsSubstitute').mockResolvedValue({ ...subReq, status: 'APPROVED' });
  render(<LeaveReviewPanel actorId="e-budi" requests={[subReq]} onDecided={vi.fn()} />);
  expect(screen.getByText(/pengganti/i)).toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Setujui' }));
  expect(spy).toHaveBeenCalledWith('e-budi', 'r1', 'approve', undefined);
});
```

**Kriteria penerimaan:**

- Badge pengganti muncul pada item permohonan cuti peninjau pengganti.
- Tombol Setujui memanggil API reviewAsSubstitute dengan id aktor dan id pengajuan yang sesuai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S21. Uji service peninjauan oleh atasan pengganti dan HRD beserta pencatatan trace

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S14, S15

Menambahkan pengujian pada `service_test.go` untuk use case `ReviewAsSubstitute` dan `ReviewByHRD`. Memverifikasi: (1) Otorisasi peran atasan pengganti dan HRD; (2) Larangan meninjau permohonan sendiri; (3) Pencatatan audit trace event yang sesuai (`LV-032` untuk pengganti dan `LV-033` untuk HRD); (4) Transisi status yang bertahap saat kedua peninjau dipilih.

**Alasan:** Sesuai C5 dan C6 untuk memastikan alur kerja peninjauan LV-032 dan LV-033 terekam dalam audit trail dan transisi status data sesuai spesifikasi.

```go
func TestReviewAsSubstituteAndHRD(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Cuti", AtasanBerhalangan: true, PilihAtasanPengganti: true, PilihHRD: true, AtasanPenggantiID: "e-budi"})
	got1, err := svc.ReviewAsSubstitute(context.Background(), "e-budi", req.ID, domain.DecisionApprove, "")
	if err != nil || got1.Status != domain.StatusSubmitted {
		t.Fatalf("first review: %v %+v", err, got1)
	}
	got2, err := svc.ReviewByHRD(context.Background(), "e-siti", req.ID, domain.DecisionApprove, "")
	if err != nil || got2.Status != domain.StatusApproved {
		t.Fatalf("second review: %v %+v", err, got2)
	}
}
```

**Kriteria penerimaan:**

- ReviewAsSubstitute mencatat trace event LV-032 dan memperbarui status.
- ReviewByHRD mencatat trace event LV-033 dan memperbarui status ke StatusApproved jika seluruh peninjau setuju.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S22. Buat unit test komponen LeaveHRDReviewPanel

**CREATE** `frontend/features/leave/leave-hrd-review-panel.test.tsx` · disimpulkan · 100%

Bergantung pada: S15

Membuat file test baru `leave-hrd-review-panel.test.tsx` untuk menguji antarmuka peninjauan HRD: (1) Menampilkan daftar permohonan yang menunggu persetujuan HRD; (2) Menyembunyikan permohonan milik pengguna HRD itu sendiri; (3) Memastikan tombol 'Setujui' memanggil `reviewLeaveRequestAsHRD` dengan 'approve'; (4) Memastikan penolakan mewajibkan pengisian catatan penolakan sebelum memanggil API.

**Alasan:** Sesuai C6 (ACTIVITY_ADDED: Tinjau oleh HRD) untuk menguji komponen UI peninjauan HRD baru.

```tsx
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/lib/api';
import { LeaveHRDReviewPanel } from './leave-hrd-review-panel';

afterEach(() => vi.restoreAllMocks());

describe('LeaveHRDReviewPanel', () => {
  const req: api.LeaveRequest = { id: 'r1', employeeId: 'e-rina', employeeName: 'Rina', startDate: '2026-11-17T00:00:00Z', endDate: '2026-11-19T00:00:00Z', days: 3, reason: 'Liburan', status: 'SUBMITTED', atasanBerhalangan: true, pilihHRD: true, createdAt: '2026-11-10T09:00:00Z' };
  it('calls reviewLeaveRequestAsHRD on approve', async () => {
    const spy = vi.spyOn(api, 'reviewLeaveRequestAsHRD').mockResolvedValue({ ...req, status: 'APPROVED' });
    render(<LeaveHRDReviewPanel actorId="e-siti" requests={[req]} onDecided={vi.fn()} />);
    await userEvent.click(screen.getByRole('button', { name: 'Setujui' }));
    expect(spy).toHaveBeenCalledWith('e-siti', 'r1', 'approve', undefined);
  });
});
```

**Kriteria penerimaan:**

- Komponen hanya menampilkan permohonan cuti yang membutuhkan peninjauan HRD.
- Aksi persetujuan memanggil reviewLeaveRequestAsHRD dengan benar.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S23. Uji pembatasan otorisasi peran pada panel peninjauan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S13

Menambahkan test case pada `leave-review-panel.test.tsx` untuk memastikan batas wewenang antara manajer dan peran baru HRD: LeaveReviewPanel hanya ditujukan untuk manajer/atasan pengganti dan tidak memproses permohonan yang ditujukan khusus untuk alur HRD saja.

**Alasan:** Sesuai C8 (LANE_ADDED: Lane HRD) untuk menguji pemisahan otorisasi peran.

```tsx
it('does not display requests designated solely for HRD in LeaveReviewPanel', () => {
  const hrdOnlyReq: api.LeaveRequest = {
    ...base,
    atasanBerhalangan: true,
    pilihHRD: true,
    pilihAtasanPengganti: false,
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[hrdOnlyReq]} onDecided={vi.fn()} />);
  expect(screen.queryByRole('listitem')).not.toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- LeaveReviewPanel tidak menampilkan permohonan yang hanya ditugaskan ke HRD jika aktor bukan peninjau yang bersangkutan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `ui.decision`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-HALANGAN>GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S16, S17)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `state.guard`: ditangani (S5)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `ui.outcome`: ditangani (S10)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_DECISION:GW-LV-WAKIL-SPLIT` `test.branches`: ditangani (S16, S18, S19)
- `REMOVE_BRANCH:LV-002>LV-003` `ui.decision`: tidak berlaku (Perubahan C3 hanya memindahkan routing keluaran 'Disetujui' dari LV-002 langsung ke LV-003 menjadi melalui gateway merge/join [R3]. Pilihan tombol persetujuan 'Setujui' pada antarmuka peninjauan (LeaveReviewPanel) tetap ada dan tidak dihapus.)
- `REMOVE_BRANCH:LV-002>LV-003` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' (DecisionApprove) tidak ditolak atau dihilangkan dari sistem. Keputusan 'setujui' tetap valid dan digunakan untuk melanjutkan pengajuan ke tahap persetujuan melalui merge [R3].)
- `REMOVE_BRANCH:LV-002>LV-003` `state.guard`: tidak berlaku (Guard dan transisi status untuk keputusan setujui tidak dihapus dari sistem; logika transisi ke status APPROVED tetap dipertahankan karena pencatatan cuti disetujui (LV-003) tetap menjadi bagian dari alur setelah penggabungan di [R3].)
- `REMOVE_BRANCH:LV-002>LV-003` `db.migration`: tidak berlaku (Tidak ada data pada branch lama yang menjadi tidak valid atau memerlukan migrasi basis data, karena status 'APPROVED' dan relasi penyimpanannya masih tetap digunakan di dalam sistem.)
- `REMOVE_BRANCH:LV-002>LV-003` `test.branches`: tidak berlaku (Branch keluaran 'Disetujui' tidak dihapus dari keseluruhan alur bisnis melainkan dialihkan menuju join/merge [R3]; pengujian alur persetujuan tetap berjalan dan tidak perlu dihapus.)
- `REMOVE_BRANCH:LV-002>LV-004` `ui.decision`: tidak berlaku (Perubahan C4 hanya merestrukturisasi alur BPMN di mana penolakan cuti tetap ada melalui gateway evaluasi keputusan (R3), sehingga aksi dan tombol tolak pada UI peninjauan cuti tetap dipertahankan dan tidak dihapus.)
- `REMOVE_BRANCH:LV-002>LV-004` `api.decision`: tidak berlaku (Nilai keputusan penolakan (DecisionReject / reject endpoint) tidak ditolak atau dihapus karena keputusan penolakan tetap menjadi bagian dari alur proses pada evaluasi akhir keputusan cuti.)
- `REMOVE_BRANCH:LV-002>LV-004` `state.guard`: tidak berlaku (Guard dan transisi status penolakan (StatusRejected) tidak dihapus dari sistem karena cabang penolakan cuti tetap dialirkan melalui gateway gabungan [R3] menuju 'Catat penolakan cuti'.)
- `REMOVE_BRANCH:LV-002>LV-004` `db.migration`: tidak berlaku (Tidak ada perubahan skema database atau migrasi data yang diperlukan karena rekaman yang berstatus ditolak tetap valid dalam riwayat dan domain proses.)
- `REMOVE_BRANCH:LV-002>LV-004` `test.branches`: tidak berlaku (Kasus uji penolakan (rejection) tetap diperlukan dan valid untuk memverifikasi fungsionalitas pencatatan penolakan cuti yang berpindah ke gateway keputusan terpadu.)
- `ACTIVITY_ADDED:LV-032` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-032` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-032` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-032` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-032` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-032` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-032` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-032` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-032` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-032` `test.flow`: ditangani (S21)
- `ACTIVITY_ADDED:LV-032` `test.ui`: ditangani (S20)
- `ACTIVITY_ADDED:LV-033` `ui.screen`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-033` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-033` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-033` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-033` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-033` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-033` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-033` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-033` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-033` `test.flow`: ditangani (S19, S21)
- `ACTIVITY_ADDED:LV-033` `test.ui`: ditangani (S22)
- `NOTE_CHANGED:GW-LV-DECISION` `usecase.rule`: ditangani (S5, S6)
- `NOTE_CHANGED:GW-LV-DECISION` `api.validation`: tidak berlaku (Endpoint peninjauan cuti yang sudah ada tetap menerima keputusan setuju/tolak dan catatan tanpa penambahan validasi payload baru dari sisi HTTP handler.)
- `NOTE_CHANGED:GW-LV-DECISION` `ui.feedback`: tidak berlaku (Catatan perubahan hanya mencakup aturan evaluasi keputusan pada gateway Cuti disetujui?; tampilan feedback hasil keputusan ke pengguna sudah ditangani pada antarmuka pengajuan dan riwayat cuti.)
- `NOTE_CHANGED:GW-LV-DECISION` `db.data`: ditangani (S1, S4)
- `NOTE_CHANGED:GW-LV-DECISION` `test.rule`: ditangani (S18)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7, S8)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S13)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S23)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `state.transition`: tidak berlaku (Perubahan C9 hanya memindahkan routing alur keluar dari 'Tinjau permintaan cuti' menuju gateway penggabungan XOR (GW-LV-HALANGAN-MERGE) sebelum keputusan cuti, tanpa mengubah siklus status record itu sendiri karena pada peninjauan oleh atasan langsung status tetap langsung menuju APPROVED/REJECTED seperti semula.)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `usecase.next`: tidak berlaku (Alur peninjauan langsung pada use case Service.Review dan domain.Decide tetap memproses keputusan langsung ke cabang setuju atau tolak tanpa perlu penanganan langkah perantara baru untuk jalur peninjau langsung.)
- `SUCCESSOR_ADDED:LV-002>tau:GW-LV-HALANGAN-MERGE>GW-LV-DECISION` `test.flow`: tidak berlaku (Pengujian alur review langsung atasan ('Tinjau permintaan cuti') sudah diuji pada TestReviewRecordsTheBranchTask dan TestDecidingTwiceIsAConflict, sehingga perubahan sambungan penggabungan XOR ini tidak memerlukan pengujian alur baru tersendiri pada skenario atasan langsung.)

## Asumsi

- Pilihan atasan berhalangan dikirim bersamaan dengan pengajuan cuti awal (LV-001) sebagai field boolean.
- Pilihan peninjau pengganti (pilih_atasan_pengganti, pilih_hrd) dikirimkan langsung oleh karyawan saat pengajuan cuti awal pada langkah 'Ajukan permintaan cuti'.
- Jika pilih_atasan_pengganti aktif, karyawan juga memilih karyawan dengan peran atasan (manager) lain sebagai atasan pengganti.
- Perubahan C3 merupakan pembaruan diagram BPMN di mana keluaran langsung dari LV-002 ke LV-003 digantikan oleh alur yang menuju merge gateway [R3] sebelum mengevaluasi keputusan persetujuan.
- Logika eksekusi peninjauan langsung oleh atasan reguler tetap menghasilkan keputusan setuju yang mengarah pada pencatatan cuti disetujui.
- Penghapusan cabang langsung dari 'Tinjau permintaan cuti' ke 'Catat penolakan cuti' merupakan bagian dari refactoring routing BPMN menuju gateway penggabungan [R3] yang mengevaluasi keputusan (Disetujui/Ditolak), sehingga API dan logika domain penolakan cuti tetap berfungsi.
- Atasan pengganti dipilih oleh karyawan dari daftar karyawan dengan role 'manager' pada saat pengajuan ketika atasan utama berhalangan.
- Aktor HRD diidentifikasi melalui role 'hrd' pada tabel employees dan diteruskan melalui header X-Actor-Id.
- Jika ada dua peninjau yang dipilih, penolakan oleh peninjau pertama langsung memfinalisasi pengajuan menjadi Ditolak tanpa harus menunggu review dari peninjau kedua.
- Peran HRD disimpan pada kolom role di tabel employees sebagaimana peran 'employee' dan 'manager' yang sudah ada.
- Aktor dapat dipilih melalui dropdown demo frontend dengan nilai peran baru 'hrd'.
- Jalur 'Tinjau permintaan cuti' oleh atasan langsung (ketika atasan_berhalangan = false) tetap mengevaluasi keputusan secara tunggal dan langsung menentukan status akhir (APPROVED atau REJECTED) di gerbang keputusan GW-LV-DECISION.

## Risiko

- Apakah batas waktu (SLA) untuk review oleh atasan pengganti dan HRD ditentukan bila salah satu pihak tidak memberikan keputusan?
- Jika kedua peninjau pengganti (atasan pengganti dan HRD) melakukan review secara bersamaan, potensi race condition saat mengevaluasi status akhir dihindari dengan mekanisme transaksi SaveSubstituteReview pada layer database.
- Kondisi balapan (race condition) jika atasan pengganti dan HRD melakukan review secara bersamaan pada pengajuan yang sama perlu dipastikan teratasi oleh status guard atomik di tingkat store.
- Perbedaan rute URL antara definisi handler dan pengujian unit dapat menyebabkan kegagalan integrasi jika tidak diselaraskan.

## Temuan reviewer lain

- **medium** (S7, S19): Terdapat ketidaksesuaian path endpoint HTTP peninjauan HRD: langkah S7 mendaftarkan rute '/api/v1/leave-requests/{id}/hrd-review/approve' dan reject, namun pada pengujian di S19 memanggil path '/api/v1/leave-requests/{id}/hrd/approve' dan reject.

## Dibuang oleh validator

- item: a db step cannot address this checklist item (`db.data`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveSubstituteReview`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-review__badge--substitute`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-card--hrd`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestReviewAsSubstitute`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 18 calls · 215951 tokens · 174 s
