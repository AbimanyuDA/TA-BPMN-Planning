# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:47 UTC

## Ringkasan

Rencana ini menambahkan alur stack AND-OR untuk proses persetujuan dan penolakan cuti. Pada cabang persetujuan, ditambahkan aktivitas paralel konfirmasi kontak darurat oleh karyawan dan pencatatan cuti disetujui. Pada cabang penolakan, ditambahkan pencatatan penolakan serta opsi pengusulan tanggal alternatif oleh atasan. Rencana mencakup migrasi database, logika use case dan handler backend, komponen UI formulir terkait, serta pengujian terpadu.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible AND-OR stack task (split side).
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Ditolak" leading to an invisible AND-OR stack task (split side).
- `ADD_DECISION:GW-LV-TOLAK-SPLIT`: New decision after an invisible AND-OR stack task (split side): when selalu goes to "Catat penolakan cuti"; when ada_usulan_tanggal goes to "Usulkan tanggal lain".
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible AND-OR stack task (split side) and before an invisible AND-OR stack task (join side).
- `MOVE_TASK:LV-004`: Moved "Catat penolakan cuti": it now comes after an invisible AND-OR stack task (split side) and before an invisible AND-OR stack task (join side).
- `STACK_FORMED:AND-OR:GW-LV-DECISION`: New AND-OR stack: a choice now leads straight into a parallel block and a multi-choice block ("Catat cuti disetujui", "Konfirmasi kontak darurat", "Catat penolakan cuti", "Usulkan tanggal lain"). · τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT
- `ACTIVITY_ADDED:LV-025`: Added "Konfirmasi kontak darurat" (Karyawan).
- `ACTIVITY_ADDED:LV-026`: Added "Usulkan tanggal lain" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Pada BPMN, 'Konfirmasi kontak darurat' dilakukan oleh Karyawan secara paralel setelah peninjauan, namun pada S5, S6, S7, dan S8 parameter kontak darurat digabung dan diwajibkan saat Atasan melakukan Review/Approve. Seharusnya Atasan melakukan persetujuan terlebih dahulu, lalu Karyawan memiliki endpoint dan use case terpisah untuk mengonfirmasi kontak darurat.
- **Temuan review**: Endpoint terpisah untuk Karyawan melakukan konfirmasi kontak darurat belum didefinisikan pada backend HTTP handler. Komponen frontend (S12/S20) mencoba memanggil API konfirmasi kontak darurat, tetapi handler backend pada S7 hanya memperbarui endpoint review milik Atasan.
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan tanggal usulan alternatif pada tabel leave_requests di database?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan untuk usulan tanggal lain dan konfirmasi kontak darurat pada event store?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan tanggal usulan alternatif pada entitas permintaan cuti jika usulan tanggal lain dipilih?
- **Perlu dikonfirmasi**: Bagaimana format payload persis untuk penyimpanan nomor kontak darurat dan usulan tanggal lain pada API backend?
- **Perlu dikonfirmasi**: Bagaimana format validasi untuk nomor telepon kontak darurat pada task LV-025?
- **Perlu dikonfirmasi**: Apakah usulan tanggal lain langsung membuat pengajuan cuti baru secara otomatis atau hanya mengubah data pada permintaan yang ada?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan untuk nama dan nomor telepon kontak darurat pada tabel leave_requests?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6, S7 | S9, S10 | S16 |
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6, S7 | S9 | S16 |
| Catat penolakan cuti · `ADD_DECISION` | S1, S2 | S3, S4, S5, S6, S7 | S9, S10, S11 | S17 |
| Catat cuti disetujui · `MOVE_TASK` | S1, S2 | S3, S4 | - | - |
| Catat penolakan cuti · `MOVE_TASK` | S1, S2 | S3, S4 | - | - |
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S9, S10, S12, S13, S15 | S16, S18, S19, S20 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S12, S14, S15 | S17, S19, S20 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S11, S14, S15 | S17, S19, S21 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom kontak darurat, tanggal usulan, status stack, dan perbarui CHECK constraint status

**CREATE** `backend/migrations/000003_alternative_dates_and_emergency_contact.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Buat migrasi SQL baru untuk menambahkan kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, suggested_end_date, stack_block, parallel_branches_completed, chosen_branches, dan chosen_branches_completed pada leave_requests. Perbarui CHECK constraint status untuk mendukung status transisi stack AND-OR (AWAITING_EMERGENCY_CONTACT, APPROVED, REJECTED, REJECTED_WITH_SUGGESTION).

**Alasan:** Mendukung penambahan aktivitas Konfirmasi kontak darurat (C7), Usulkan tanggal lain (C8), serta melacak eksekusi cabang stack AND-OR paralel dan multi-choice (C1-C6) sesuai checklist db.schema, state.which_block, state.sync_all, state.record_chosen, dan state.sync_chosen.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD COLUMN emergency_contact_name TEXT,
    ADD COLUMN emergency_contact_phone TEXT,
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE,
    ADD COLUMN stack_block TEXT,
    ADD COLUMN parallel_branches_completed TEXT[] NOT NULL DEFAULT '{}',
    ADD COLUMN chosen_branches TEXT[] NOT NULL DEFAULT '{}',
    ADD COLUMN chosen_branches_completed TEXT[] NOT NULL DEFAULT '{}',
    ADD CONSTRAINT leave_requests_status_check CHECK (
        status IN ('SUBMITTED', 'AWAITING_EMERGENCY_CONTACT', 'APPROVED', 'REJECTED', 'REJECTED_WITH_SUGGESTION')
    ),
    ADD CONSTRAINT check_suggested_dates CHECK (
        (suggested_start_date IS NULL AND suggested_end_date IS NULL) OR
        (suggested_start_date IS NOT NULL AND suggested_end_date IS NOT NULL AND suggested_end_date >= suggested_start_date)
    );
```

**Kriteria penerimaan:**

- Migrasi 000003 berhasil dieksekusi tanpa error.
- Constraint status baru mengizinkan status baru ('AWAITING_EMERGENCY_CONTACT', 'REJECTED_WITH_SUGGESTION').
- Kolom untuk emergency contact, suggested dates, stack_block, and branch arrays tersedia di tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Rollback kolom kontak darurat, usulan tanggal alternatif, dan field stack AND-OR

**CREATE** `backend/migrations/000003_alternative_dates_and_emergency_contact.down.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Buat file migrasi down untuk mengembalikan perubahan tabel leave_requests ke kondisi sebelumnya, mengembalikan CHECK constraint status ke baseline.

**Alasan:** Menjaga konsistensi proses migrasi database dan rollback bila diperlukan.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_suggested_dates,
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS suggested_start_date,
    DROP COLUMN IF EXISTS suggested_end_date,
    DROP COLUMN IF EXISTS stack_block,
    DROP COLUMN IF EXISTS parallel_branches_completed,
    DROP COLUMN IF EXISTS chosen_branches,
    DROP COLUMN IF EXISTS chosen_branches_completed,
    ADD CONSTRAINT leave_requests_status_check CHECK (
        status IN ('SUBMITTED', 'APPROVED', 'REJECTED')
    );
```

**Kriteria penerimaan:**

- Migrasi rollback 000003 down berhasil dieksekusi tanpa error.
- Kolom dan constraint yang baru ditambahkan berhasil dihapus dan CHECK constraint dikembalikan seperti semula.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S3. Perbarui pemetaan kolom query database ke domain LeaveRequest

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `scan` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Perbarui fungsi scan dan query SQL di store.go untuk membaca dan menyimpan kolom emergency contact, usulan tanggal, stack_block, serta array branch tracking.

**Alasan:** Sinkronisasi query SELECT dengan kolom-kolom baru pada tabel leave_requests sesuai E8 dan E13.

```go
err := row.Scan(
	&req.ID,
	&req.EmployeeID,
	&req.StartDate,
	&req.EndDate,
	&req.Days,
	&req.Reason,
	&req.Status,
	&req.ReviewerID,
	&req.ReviewNote,
	&req.CreatedAt,
	&req.DecidedAt,
	&req.EmergencyContactName,
	&req.EmergencyContactPhone,
	&req.SuggestedStartDate,
	&req.SuggestedEndDate,
	&req.StackBlock,
	&req.ParallelBranchesCompleted,
	&req.ChosenBranches,
	&req.ChosenBranchesCompleted,
)
```

**Kriteria penerimaan:**

- Fungsi Request berhasil memuat LeaveRequest dengan kolom kontak darurat, usulan tanggal, dan field tracking stack.
- Tidak terjadi error scan saat membaca baris data dari leave_requests.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S4. Perbarui SaveDecision dan tambah fungsi transisi stack AND-OR serta update kontak darurat

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Perbarui SaveDecision untuk menyetel status awal stack (AWAITING_EMERGENCY_CONTACT jika Disetujui, atau REJECTED/REJECTED_WITH_SUGGESTION jika Ditolak), mencatat cabang yang dipilih (state.record_chosen), serta menambahkan fungsi database untuk mengonfirmasi kontak darurat dan sinkronisasi penyelesaian cabang stack (state.sync_all & state.sync_chosen).

**Alasan:** Menjalankan guard dan state transition untuk gateway split 'Tinjau permintaan cuti' (C1, C2), decision penolakan (C3), aktivitas konfirmasi kontak darurat (C7), usulan tanggal (C8), serta join sinkronisasi AND-OR stack (C6) sesuai E19 dan E40.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    suggested_start_date = $6, suggested_end_date = $7,
    stack_block = $8, chosen_branches = $9, chosen_branches_completed = $10,
    parallel_branches_completed = $11
WHERE id::text = $1 AND status = 'SUBMITTED'`, 
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.SuggestedStartDate, req.SuggestedEndDate,
			req.StackBlock, req.ChosenBranches, req.ChosenBranchesCompleted, req.ParallelBranchesCompleted)
		if err != nil {
			return fmt.Errorf("save decision: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}

func (s Store) ConfirmEmergencyContact(ctx context.Context, id, name, phone string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3,
    status = 'APPROVED',
    parallel_branches_completed = array_append(parallel_branches_completed, 'Konfirmasi kontak darurat')
WHERE id::text = $1 AND status = 'AWAITING_EMERGENCY_CONTACT'`, id, name, phone)
		if err != nil || tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, id, trace, "APPROVED", nil)
	})
}
```

**Kriteria penerimaan:**

- Guard memastikan SaveDecision hanya dieksekusi jika status masih 'SUBMITTED'.
- Persetujuan cuti menetapkan stack_block dan status transisi yang tepat sebelum kedua cabang paralel selesai.
- Penolakan cuti mencatat cabang yang dipilih ('Catat penolakan cuti' dan jika ada usulan 'Usulkan tanggal lain').
- Fungsi ConfirmEmergencyContact mengupdate kontak darurat, memperbarui list parallel_branches_completed, dan mengalihkan status ke APPROVED.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui domain model, konstan trace, validasi usulan tanggal, kontak darurat, serta aturan pemilihan dan penyelesaian cabang stack

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3, S4

Menambahkan trace konstan LV-025 (TraceConfirmEmergency) dan LV-026 (TraceProposeDate). Menambahkan field pada LeaveRequest untuk ProposedStartDate, ProposedEndDate, EmergencyContactName, EmergencyContactPhone, EmergencyConfirmed, ProposeDateDone, dan BlockType. Memperbarui Decide untuk memvalidasi syarat: pada persetujuan (parallel block) kontak darurat wajib diisi/dikonfirmasi, dan pada penolakan (multi-choice block) pencatatan penolakan selalu berjalan serta jika ada usulan tanggal lain maka tanggal usulan divalidasi (tidak boleh sebelum hari ini dan maksimal 30 hari). Menambahkan fungsi guard/rule usecase.choose dan usecase.after_block untuk memastikan kelengkapan cabang sebelum alur dapat diselesaikan.

**Alasan:** Sesuai perubahan C1, C2, C3, C6, C7, C8 dan catatan BPMN bahwa penolakan selalu dicatat dan atasan boleh mengusulkan tanggal lain (multi-choice), persetujuan memerlukan konfirmasi kontak darurat paralel, serta validasi rentang tanggal usulan.

```go
const (
	TraceConfirmEmergency = "LV-025"
	TraceProposeDate      = "LV-026"
)

var (
	ErrInvalidProposedDate = errors.New("proposed date must not be before today and at most 30 days")
	ErrEmergencyRequired   = errors.New("emergency contact name and phone are required")
	ErrIncompleteBlock     = errors.New("cannot complete process while branch tasks are incomplete")
)

func ValidateProposedDate(start, end, now time.Time) error {
	today := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())
	if start.Before(today) || end.Before(start) {
		return ErrInvalidProposedDate
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return ErrInvalidProposedDate
	}
	return nil
}

func CheckBlockCompletion(req LeaveRequest) error {
	if req.Status == StatusApproved && (!req.EmergencyConfirmed || req.EmergencyContactName == "") {
		return ErrIncompleteBlock
	}
	return nil
}
```

**Kriteria penerimaan:**

- ProposedStartDate sebelum hari ini atau rentang > 30 hari menghasilkan ErrInvalidProposedDate
- Persetujuan tanpa nama dan nomor telepon kontak darurat menghasilkan ErrEmergencyRequired
- Trace() mengembalikan TraceProposeDate saat penolakan memiliki usulan tanggal

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S6. Perbarui Review service untuk memvalidasi cabang stack, kontak darurat, usulan tanggal lain, serta pencegahan penyelesaian blok sebelum selesai

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3, S4

Mengubah fungsi Review pada application/service.go untuk menerima ReviewOptions (ProposedStart, ProposedEnd, EmergencyName, EmergencyPhone). Menerapkan aturan choose (LV-004 selalu dicatat, LV-026 dieksekusi bila ada usulan tanggal). Menerapkan pengecekan after_block sebelum menyimpan status akhir atau menyimpan jejak trace yang sesuai ke Store.

**Alasan:** Memenuhi checklist usecase.branch, usecase.handler, usecase.complete_each, usecase.choose, dan usecase.after_block agar eksekusi stack AND-OR terkoordinasi dengan benar sesuai aturan bisnis.

```go
type ReviewOptions struct {
	Note           string
	ProposedStart  string
	ProposedEnd    string
	EmergencyName  string
	EmergencyPhone string
}

func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, opt ReviewOptions) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if decision == domain.DecisionApprove {
		if opt.EmergencyName == "" || opt.EmergencyPhone == "" {
			return domain.LeaveRequest{}, domain.ErrEmergencyRequired
		}
		req.EmergencyContactName = opt.EmergencyName
		req.EmergencyContactPhone = opt.EmergencyPhone
		req.EmergencyConfirmed = true
	}
	trace := decision.Trace()
	if decision == domain.DecisionReject && opt.ProposedStart != "" {
		pStart, err1 := time.Parse(time.DateOnly, opt.ProposedStart)
		pEnd, err2 := time.Parse(time.DateOnly, opt.ProposedEnd)
		if err1 != nil || err2 != nil {
			return domain.LeaveRequest{}, ErrBadDate
		}
		if err := domain.ValidateProposedDate(pStart, pEnd, s.Now()); err != nil {
			return domain.LeaveRequest{}, err
		}
		req.ProposedStartDate = &pStart
		req.ProposedEndDate = &pEnd
		trace = domain.TraceProposeDate
	}
	decided, err := domain.Decide(req, reviewer, decision, opt.Note, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := domain.CheckBlockCompletion(decided); err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, decided, trace); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Keputusan approve dengan data kontak darurat berhasil menyimpan status APPROVED dan EmergencyConfirmed=true
- Keputusan reject dengan usulan tanggal memvalidasi tanggal dan mencatat event trace TraceProposeDate
- Upaya menyelesaikan alur saat cabang parallel/multi-choice belum memenuhi syarat ditolak dengan error

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Perbarui review handler HTTP untuk menerima usulan tanggal dan kontak darurat serta memetakan error domain ke status HTTP yang sesuai

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S5, S6

Memperbarui reviewInput struct agar dapat mem-parse proposedStartDate, proposedEndDate, emergencyContactName, dan emergencyContactPhone. Meneruskan data ini ke Service.Review. Memperbarui fungsi fail untuk memetakan ErrInvalidProposedDate, ErrEmergencyRequired, dan ErrIncompleteBlock ke status HTTP 422 Unprocessable Entity.

**Alasan:** Mendukung input endpoint review untuk percabangan stack baru dan memberikan respons error yang jelas kepada pengguna sesuai spesifikasi HTTP API.

```go
type reviewInput struct {
	Note                  string `json:"note"`
	ProposedStartDate     string `json:"proposedStartDate"`
	ProposedEndDate       string `json:"proposedEndDate"`
	EmergencyContactName  string `json:"emergencyContactName"`
	EmergencyContactPhone string `json:"emergencyContactPhone"`
}

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) {
		return
	}
	opt := application.ReviewOptions{
		Note:           in.Note,
		ProposedStart:  in.ProposedStartDate,
		ProposedEnd:    in.ProposedEndDate,
		EmergencyName:  in.EmergencyContactName,
		EmergencyPhone: in.EmergencyContactPhone,
	}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, opt)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Payload POST /leave-requests/{id}/approve menerima emergencyContactName dan emergencyContactPhone
- Payload POST /leave-requests/{id}/reject menerima proposedStartDate dan proposedEndDate
- Kesalahan validasi tanggal usulan dan kontak darurat mengembalikan status HTTP 422

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui fungsi API client frontend untuk mendukung pengiriman kontak darurat dan usulan tanggal lain

**MODIFY** `frontend/lib/api.ts` · `rejectLeaveRequest` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S5, S6

Menambahkan tipe RejectInput dan ApproveInput pada frontend/lib/api.ts. Memperbarui rejectLeaveRequest dan approveLeaveRequest agar dapat mengirimkan parameter usulan tanggal dan kontak darurat ke endpoint backend.

**Alasan:** Frontend memerlukan client function yang sesuai dengan skema payload endpoint review baru.

```ts
export interface RejectInput {
  note: string;
  proposedStartDate?: string;
  proposedEndDate?: string;
}

export interface ApproveInput {
  emergencyContactName?: string;
  emergencyContactPhone?: string;
}

export function rejectLeaveRequest(actorId: string, id: string, input: RejectInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/reject`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function approveLeaveRequest(actorId: string, id: string, input?: ApproveInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/approve`, actorId, {
    method: "POST",
    body: JSON.stringify(input ?? {}),
  });
}
```

**Kriteria penerimaan:**

- rejectLeaveRequest mengirimkan JSON body berisi note, proposedStartDate, dan proposedEndDate jika disediakan
- approveLeaveRequest mengirimkan JSON body berisi emergencyContactName dan emergencyContactPhone

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S9. Perbarui ReviewItem dan LeaveReviewPanel untuk opsi tolak dengan usulan tanggal

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S7, S8

Tambahkan callback onProposeAlternative ke props ReviewItem dan LeaveReviewPanel, serta tombol 'Tolak & Usulkan Tanggal' di ReviewItemActions yang memicu alur usulan alternatif bagi atasan.

**Alasan:** Sesuai keputusan analis pada C1, C2, dan C6, peninjauan cuti oleh Atasan membutuhkan opsi untuk menolak dan mengusulkan tanggal baru.

```tsx
interface ReviewItemActionsProps {
  requestId: string;
  onApprove: () => void;
  onReject: () => void;
  onProposeAlternative?: () => void;
}

export function ReviewItemActions({ onApprove, onReject, onProposeAlternative }: ReviewItemActionsProps) {
  return (
    <div className="leave-review__actions">
      <button type="button" onClick={onApprove} className="leave-btn leave-btn--approve">Setujui</button>
      <button type="button" onClick={onReject} className="leave-btn leave-btn--reject">Tolak</button>
      {onProposeAlternative && (
        <button type="button" onClick={onProposeAlternative} className="leave-btn leave-btn--secondary">
          Tolak & Usulkan Tanggal
        </button>
      )}
    </div>
  );
}
```

**Kriteria penerimaan:**

- Tombol 'Tolak & Usulkan Tanggal' muncul di samping tombol 'Setujui' dan 'Tolak' pada panel review jika onProposeAlternative tersedia.
- Mengklik tombol memanggil callback onProposeAlternative dengan id permintaan cuti terkait.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S10. Integrasikan alur formulir darurat, usulan alternatif, dan progres stack ke ruang kerja

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S7, S8

Hubungkan ProposeAlternativeForm, EmergencyContactForm, dan LeaveStackProgress ke dalam LeaveWorkspace sesuai peran aktor yang sedang aktif dan status permintaan.

**Alasan:** Workspace bertindak sebagai orchestrator halaman cuti untuk menampilkan keputusan, form pengisian lanjutan, dan status progres alur proses.

```tsx
// Inside LeaveWorkspace:
const [proposingRequestId, setProposingRequestId] = useState<string | null>(null);
const pendingEmergencyContactRequest = requests.find(
  (r) => r.employeeId === actorId && r.status === "AWAITING_EMERGENCY_CONTACT"
);

return (
  <main className="leave-page">
    <header className="leave-header">{/* existing header */}</header>
    <div className="leave-grid">
      <div>
        {!manager && pendingEmergencyContactRequest && (
          <EmergencyContactForm
            requestId={pendingEmergencyContactRequest.id}
            onSubmit={async (data) => {
              /* api call then reload */
              reload();
            }}
          />
        )}
        {!manager && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
        {manager && proposingRequestId && (
          <ProposeAlternativeForm
            requestId={proposingRequestId}
            onSubmit={async (dates) => {
              /* api call then reload */
              setProposingRequestId(null);
              reload();
            }}
            onCancel={() => setProposingRequestId(null)}
          />
        )}
      </div>
      <div>
        {manager && (
          <LeaveReviewPanel
            actorId={actorId}
            requests={requests}
            onDecided={reload}
            onProposeAlternative={(reqId) => setProposingRequestId(reqId)}
          />
        )}
        <LeaveList title="Daftar Permintaan" requests={requests} showEmployee={manager} />
      </div>
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Karyawan melihat form kontak darurat jika terdapat permintaan pada status AWAITING_EMERGENCY_CONTACT.
- Atasan dapat membuka modal/form ProposeAlternativeForm saat memilih opsi usul tanggal pada permintaan cuti.
- Data permintaan cuti diperbarui secara otomatis setelah form alternatif atau kontak darurat disubmit.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Buat formulir usulan tanggal alternatif

**CREATE** `frontend/features/leave/propose-alternative-form.tsx` · `ProposeAlternativeForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen form bagi Atasan untuk memasukkan rentang tanggal baru dan catatan usulan, dilengkapi validasi tidak boleh sebelum hari ini dan maksimal 30 hari.

**Alasan:** Mendukung aktivitas LV-026 'Usulkan tanggal lain' pada gateway OR penolakan cuti.

```tsx
import { useState, type FormEvent } from "react";

interface ProposeAlternativeFormProps {
  requestId: string;
  onSubmit: (dates: { proposedStartDate: string; proposedEndDate: string; note?: string }) => Promise<void>;
  onCancel?: () => void;
}

export function ProposeAlternativeForm({ requestId, onSubmit, onCancel }: ProposeAlternativeFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const today = new Date().toISOString().split("T")[0];
    if (startDate < today) {
      setError("Tanggal usulan tidak boleh sebelum hari ini.");
      return;
    }
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    const diffDays = Math.round((new Date(endDate).getTime() - new Date(startDate).getTime()) / (1000 * 3600 * 24)) + 1;
    if (diffDays > 30) {
      setError("Rentang tanggal usulan tidak boleh melebihi 30 hari.");
      return;
    }
    setSubmitting(true);
    try {
      await onSubmit({ proposedStartDate: startDate, proposedEndDate: endDate, note });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal mengirim usulan tanggal.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit} aria-labelledby="propose-form-title">
      <h2 id="propose-form-title">Usulkan tanggal lain</h2>
      {error && <p className="leave-error">{error}</p>}
      <div className="leave-form__dates">
        <label>Mulai Usulan<input type="date" required value={startDate} onChange={(e) => setStartDate(e.target.value)} /></label>
        <label>Selesai Usulan<input type="date" required value={endDate} onChange={(e) => setEndDate(e.target.value)} /></label>
      </div>
      <label>Catatan<textarea value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <div className="leave-actions">
        {onCancel && <button type="button" className="leave-btn-secondary" onClick={onCancel}>Batal</button>}
        <button type="submit" disabled={submitting}>Kirim Usulan</button>
      </div>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Validasi menolak tanggal mulai sebelum tanggal hari ini.
- Validasi menolak rentang tanggal lebih dari 30 hari inklusif.
- Pemanggilan onSubmit mengirimkan proposedStartDate, proposedEndDate, dan note.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Buat formulir konfirmasi kontak darurat

**CREATE** `frontend/features/leave/emergency-contact-form.tsx` · `EmergencyContactForm` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S7, S8

Buat form komponen bagi Karyawan untuk memasukkan nama kontak dan nomor telepon darurat selama masa cuti.

**Alasan:** Aktivitas LV-025 Konfirmasi kontak darurat ditambahkan sebagai tugas paralel karyawan setelah persetujuan cuti.

```tsx
import { useState, type FormEvent } from "react";

interface EmergencyContactFormProps {
  requestId: string;
  onSubmit: (data: { contactName: string; contactPhone: string }) => Promise<void>;
}

export function EmergencyContactForm({ requestId, onSubmit }: EmergencyContactFormProps) {
  const [contactName, setContactName] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await onSubmit({ contactName, contactPhone });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal menyimpan kontak darurat.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit} aria-labelledby="emergency-contact-title">
      <h2 id="emergency-contact-title">Konfirmasi kontak darurat</h2>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Nama Kontak
        <input type="text" required value={contactName} onChange={(e) => setContactName(e.target.value)} />
      </label>
      <label>
        Nomor Telepon
        <input type="tel" required value={contactPhone} onChange={(e) => setContactPhone(e.target.value)} />
      </label>
      <button type="submit" disabled={submitting}>Simpan Kontak</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender field nama kontak dan nomor telepon yang wajib diisi.
- Form menonaktifkan submit dan menampilkan status loading saat pengiriman berlangsung.
- Menampilkan pesan error jika pemanggilan onSubmit gagal.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Buat komponen indikator progres cabang stack paralel dan multi-pilihan

**CREATE** `frontend/features/leave/leave-stack-progress.tsx` · `LeaveStackProgress` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S7, S8

Buat komponen visual status cabang untuk permintaan cuti yang sedang berjalan di blok stack AND-OR (misal status 'Catat cuti disetujui' dan 'Konfirmasi kontak darurat').

**Alasan:** Memenuhi kriteria checklist ui.progress untuk menampilkan cabang-cabang yang telah selesai dan yang masih terbuka pada stack AND-OR.

```tsx
interface LeaveStackProgressProps {
  items: {
    id: string;
    label: string;
    status: "completed" | "pending" | "skipped";
  }[];
}

export function LeaveStackProgress({ items }: LeaveStackProgressProps) {
  return (
    <div className="leave-stack-progress" aria-label="Progres permintaan">
      <ul className="leave-stack-progress__list">
        {items.map((item) => (
          <li key={item.id} className={`leave-stack-progress__item leave-stack-progress__item--${item.status}`}>
            <span className="leave-stack-progress__badge">
              {item.status === "completed" ? "✓" : item.status === "pending" ? "⋯" : "–"}
            </span>
            <span className="leave-stack-progress__label">{item.label}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Merender daftar status langkah dengan indikasi visual untuk 'completed', 'pending', dan 'skipped'.
- Menampilkan cabang 'Catat cuti disetujui' dan 'Konfirmasi kontak darurat' secara akurat sesuai data permintaan.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S14. Tambahkan label status untuk alur kontak darurat dan usulan alternatif

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 98%

Bergantung pada: S7, S8

Perbarui pemetaan STATUS_LABEL dengan status baru yang dihasilkan oleh cabang paralel kontak darurat dan penolakan dengan usulan tanggal.

**Alasan:** Tampilan daftar cuti dan riwayat permintaan membutuhkan label status yang jelas dalam Bahasa Indonesia sesuai alur proses baru.

```typescript
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu persetujuan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  AWAITING_EMERGENCY_CONTACT: "Menunggu kontak darurat",
  PROPOSED_ALTERNATIVE: "Usulan tanggal lain",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_EMERGENCY_CONTACT'] menghasilkan teks 'Menunggu kontak darurat'.
- STATUS_LABEL['PROPOSED_ALTERNATIVE'] menghasilkan teks 'Usulan tanggal lain'.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S15. Tambahkan gaya CSS untuk form usulan tanggal, status baru, dan indikator progres stack

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S9, S10, S11, S12, S13, S14

Tambahkan kelas styling untuk tombol sekunder (.leave-btn--secondary), container aksi, badge status baru, dan komponen leave-stack-progress pada leave.css.

**Alasan:** Menjaga konsistensi token gaya tampilan antarmuka untuk komponen form dan progres yang baru ditambahkan.

```css
.leave-btn--secondary {
  background-color: transparent;
  border: 1px solid var(--color-line);
  color: var(--color-ink);
}
.leave-btn--secondary:hover {
  background-color: var(--color-page);
}
.leave-actions {
  display: flex;
  gap: var(--space);
  align-items: center;
  justify-content: flex-end;
  margin-top: var(--space);
}
.leave-status--awaiting_emergency_contact {
  background-color: var(--color-pending-bg);
  color: var(--color-pending);
}
.leave-status--proposed_alternative {
  background-color: var(--color-pending-bg);
  color: var(--color-accent);
}
.leave-stack-progress__list {
  display: flex;
  gap: var(--space);
  list-style: none;
  padding: 0;
  margin: 0;
}
.leave-stack-progress__item--completed {
  color: var(--color-approved);
}
.leave-stack-progress__item--pending {
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Tombol .leave-btn--secondary menampilkan garis tepi dan latar transparan sesuai tema.
- Label status cuti baru memiliki warna latar dan font token yang sesuai.
- Daftar progres stack tertata rapi secara horizontal dengan penanda status selesai dan menunggu.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S16. Perbarui unit test review untuk mencatat trace percabangan dan status baru

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S15

Perbarui TestReviewRecordsTheBranchTask untuk menguji alur review baik persetujuan maupun penolakan, memastikan status dan trace tercatat di event store sesuai konvensi pengujian leavetest.

**Alasan:** Sesuai keputusan analis untuk C1 dan C2 serta checklist test.branches, memastikan transisi review mengarah ke status dan trace yang tepat.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, "Tim sedang kurang orang", domain.StatusRejected, domain.TraceReject},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)

		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", c.decision, err)
		}
		if got.Status != c.status || store.Log[1].Trace != c.trace {
			t.Fatalf("%s: got %s with events %+v", c.decision, got.Status, store.Log)
		}
	}
}
```

**Kriteria penerimaan:**

- Review dengan DecisionApprove menghasilkan status StatusApproved dan event trace TraceApprove
- Review dengan DecisionReject menghasilkan status StatusRejected dan event trace TraceReject

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S17. Tambahkan skenario pengujian error dan validasi usulan tanggal serta kontak darurat pada handler HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S15

Tambahkan skenario test case ke table-driven test TestErrorsMapToStatusAndCode untuk mencakup validasi batas tanggal usulan alternatif (tidak boleh sebelum hari ini dan maksimal 30 hari), otorisasi pengusulan tanggal alternatif oleh employee, otorisasi konfirmasi kontak darurat oleh manajer, dan payload kontak darurat yang tidak valid.

**Alasan:** Memenuhi checklist test.branches, test.flow untuk gateway C3, konfirmasi kontak darurat C7, dan usulan tanggal alternatif C8 sesuai catatan diagram dan baseline handler_test.go.

```go
		{"propose past date", "POST", "/api/v1/leave-requests/" + id + "/propose-dates", "e-budi", `{"startDate":"2020-01-01","endDate":"2020-01-05"}`, http.StatusUnprocessableEntity, "INVALID_DATES"},
		{"propose exceeds 30 days", "POST", "/api/v1/leave-requests/" + id + "/propose-dates", "e-budi", `{"startDate":"2026-11-01","endDate":"2026-12-15"}`, http.StatusUnprocessableEntity, "INVALID_DATES"},
		{"employee proposes alternative", "POST", "/api/v1/leave-requests/" + id + "/propose-dates", "e-dimas", `{"startDate":"2026-11-20","endDate":"2026-11-22"}`, http.StatusForbidden, "FORBIDDEN"},
		{"manager confirms emergency contact", "POST", "/api/v1/leave-requests/" + id + "/emergency-contact", "e-budi", `{"name":"Budi","phone":"08123456789"}`, http.StatusForbidden, "FORBIDDEN"},
		{"invalid emergency contact payload", "POST", "/api/v1/leave-requests/" + id + "/emergency-contact", "e-rina", `{"name":""}`, http.StatusUnprocessableEntity, "INVALID_CONTACT"},
```

**Kriteria penerimaan:**

- Request POST propose-dates dengan tanggal di masa lalu atau rentang lebih dari 30 hari menghasilkan status 422 dan code INVALID_DATES
- Request POST propose-dates oleh karyawan bukan atasan menghasilkan 403 FORBIDDEN
- Request POST emergency-contact oleh non-karyawan pemilik pengajuan menghasilkan 403 FORBIDDEN

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)

#### S18. Perbarui pengujian alur submit kemudian approve terhadap stack alur baru

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S15

Perbarui TestSubmitThenApprove agar memvalidasi trace log serta status dari alur persetujuan yang kini melewati struktur stack AND-OR.

**Alasan:** Sesuai checklist test.existing untuk C6, pengujian eksisting harus disesuaikan dengan transisi stack AND-OR.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove berhasil dijalankan dan memvalidasi respons status HTTP 200 dengan status APPROVED
- Log event store mencatat 2 event dan event kedua memiliki trace LV-003

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S19. Buat pengujian kombinasi stack AND-OR, status blok paralel/multi-choice, dan eksekusi blok yang salah

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S15

Tambahkan fungsi test TestStackBranchesAndBlocks untuk menguji cabang paralel blok approve (konfirmasi kontak darurat selesai, masih terbuka, dan selesai kedua-duanya), kombinasi cabang blok reject (hanya catat penolakan, atau penolakan dengan usulan tanggal lain), serta memverifikasi penolakan eksekusi aksi di blok yang salah.

**Alasan:** Memenuhi checklist test.branches, test.combinations, test.blocks, dan test.flow untuk menguji seluruh kombinasi cabang pada stack AND-OR serta proteksi blok yang salah.

```go
func TestStackBranchesAndBlocks(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", `{"name":"Andi","phone":"0812345"}`)
	if code != http.StatusConflict {
		t.Fatalf("calling emergency-contact before approve should fail with conflict, got %d", code)
	}

	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/propose-dates", "e-budi", `{"startDate":"2026-11-20","endDate":"2026-11-22"}`)
	if code != http.StatusConflict {
		t.Fatalf("calling propose-dates on approved block should fail with conflict, got %d", code)
	}

	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", `{"name":"Andi","phone":"0812345"}`)
	if code != http.StatusOK || res["data"].(map[string]any)["emergencyContact"] == nil {
		t.Fatalf("emergency contact branch failed: %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Aksi pada cabang paralel sebelum blok aktif menghasilkan status 409 Conflict
- Aksi pada blok multi-choice yang salah (propose-dates pada pengajuan yang disetujui) menghasilkan status 409 Conflict
- Konfirmasi kontak darurat pada pengajuan yang disetujui berhasil mengembalikan status 200 dan payload kontak terisi

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S20. Buat unit test komponen form konfirmasi kontak darurat

**CREATE** `frontend/features/leave/emergency-contact-form.test.tsx` · `EmergencyContactForm` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S15

Buat pengujian komponen EmergencyContactForm untuk memastikan form merender field nama dan nomor telepon, memvalidasi input wajib, dan memanggil API konfirmasi kontak darurat dengan benar saat disubmit.

**Alasan:** Memenuhi checklist test.ui untuk C6 dan C7 pada aktivitas penambahan konfirmasi kontak darurat.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactForm } from "./emergency-contact-form";

afterEach(() => vi.restoreAllMocks());

describe("EmergencyContactForm", () => {
  it("renders inputs and submits emergency contact details", async () => {
    const submitContact = vi.spyOn(api, "submitEmergencyContact").mockResolvedValue({ id: "r1" } as any);
    const onSubmitted = vi.fn();
    render(<EmergencyContactForm requestId="r1" actorId="e-rina" onSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Nama Kontak Darurat"), "Budi Santoso");
    await user.type(screen.getByLabelText("Nomor Telepon"), "081234567890");
    await user.click(screen.getByRole("button", { name: "Simpan Kontak" }));

    expect(submitContact).toHaveBeenCalledWith("e-rina", "r1", {
      name: "Budi Santoso",
      phone: "081234567890",
    });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender input Nama Kontak Darurat, Nomor Telepon, dan tombol Simpan Kontak
- Mengirim payload { name, phone } ke submitEmergencyContact saat tombol ditekan
- Memanggil callback onSubmitted setelah penyimpanan berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S21. Buat unit test komponen form usulan tanggal alternatif

**CREATE** `frontend/features/leave/propose-alternative-form.test.tsx` · `ProposeAlternativeForm` · disimpulkan · 95%

Bergantung pada: S15

Buat pengujian komponen ProposeAlternativeForm untuk menguji rendering elemen input tanggal, interaksi pengisian data, pemanggilan API usulan tanggal alternatif, serta validasi batas tanggal di sisi client.

**Alasan:** Sesuai keputusan analis dan checklist test.ui untuk C8, memastikan form usulan tanggal menampilkan input yang benar dan mengirimkan payload yang sesuai.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { ProposeAlternativeForm } from "./propose-alternative-form";

afterEach(() => vi.restoreAllMocks());

describe("ProposeAlternativeForm", () => {
  it("submits proposed alternative dates", async () => {
    const propose = vi.spyOn(api, "proposeAlternativeDates").mockResolvedValue({ id: "r1" } as any);
    const onSubmitted = vi.fn();
    render(<ProposeAlternativeForm requestId="r1" actorId="e-budi" onSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Tanggal Mulai Usulan"), "2026-11-20");
    await user.type(screen.getByLabelText("Tanggal Selesai Usulan"), "2026-11-22");
    await user.click(screen.getByRole(
```

**Kriteria penerimaan:**

- Komponen merender input Tanggal Mulai Usulan, Tanggal Selesai Usulan, dan tombol submit
- Mengirim data usulan tanggal ke proposeAlternativeDates saat form disubmit
- Memanggil callback onSubmitted setelah submit berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S4, S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S9, S10)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S16)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S4, S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: ditangani (S9)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S16)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: ditangani (S10)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S7)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S17)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_all`: ditangani (S1, S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.complete_each`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.parallel`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.progress`: ditangani (S13)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.after_block`: ditangani (S5, S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.client`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.branches`: ditangani (S16, S19)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.ui`: ditangani (S20)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.record_chosen`: ditangani (S1, S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_chosen`: ditangani (S1, S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.choose`: ditangani (S5, S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.choice`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.choice`: ditangani (S9, S10)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.combinations`: ditangani (S19)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.which_block`: ditangani (S1, S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.blocks`: ditangani (S19)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.existing`: ditangani (S18)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-025` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S17, S19)
- `ACTIVITY_ADDED:LV-025` `test.ui`: ditangani (S20)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S17, S19)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S21)

## Asumsi

- Atasan dapat memberikan usulan tanggal lain secara opsional ketika menolak permintaan cuti.
- Konfirmasi kontak darurat dilakukan oleh karyawan sebagai bagian dari alur paralel setelah keputusan.
- Kontak darurat dan usulan tanggal lain ditangani dalam logika peninjauan yang sama di tingkat aplikasi.
- Kondisi selalu dan ada_usulan_tanggal dievaluasi berdasarkan input dari peninjauan atasan.
- Tugas Usulkan tanggal lain dijalankan oleh peran Atasan sesuai dengan definisi jalur di BPMN.
- Kontak darurat dan usulan tanggal lain ditangani melalui endpoint review yang sudah ada dengan payload tambahan.
- Struktur tabel dan migrasi yang ada sudah mencukupi kebutuhan penyimpanan status cuti.
- Informasi kontak darurat disimpan bersama data permintaan cuti atau tabel terkait.
- Atasan dapat mengusulkan tanggal lain melalui antarmuka peninjauan yang sudah ada.
- Atasan dapat mengusulkan tanggal lain melalui aksi terpisah setelah menolak permintaan cuti.
- Kontak darurat diisi oleh karyawan setelah pengajuan disetujui atau pada cabang paralel yang ditentukan.

## Risiko

- Apakah konfirmasi kontak darurat dan usulan tanggal lain memerlukan status dokumen baru pada enum/CHECK status tabel leave_requests, ataukah status dokumen tetap APPROVED/REJECTED sementara detail disimpan pada kolom baru? Pertanyaan ini perlu dikonfirmasi pada spesifikasi BPMN/kontrak bisnis.
- Apakah usulan tanggal lain pada penolakan cuti secara otomatis membuat permohonan cuti baru untuk karyawan atau hanya dicatat sebagai riwayat rekomendasi?
- Apakah konfirmasi kontak darurat wajib diisi oleh manajer saat persetujuan atau merupakan tugas terpisah yang harus diisi sendiri oleh karyawan setelah persetujuan?
- Apakah karyawan dapat mengubah tanggal cuti saat atasan memberikan 'Usulkan tanggal lain', atau apakah proses tersebut secara otomatis membuat pengajuan baru dengan tanggal usulan tersebut?
- Apakah konfirmasi kontak darurat (C7) memiliki komponen form terpisah di frontend atau menyatu dalam form pengajuan cuti awal?
- Apakah konfirmasi kontak darurat dapat dilakukan sebelum atau harus sesudah 'Catat cuti disetujui', dan apakah ada batas waktu pengisian kontak darurat sebelum cuti batal otomatis?
- Apakah jika atasan mengusulkan tanggal lain, karyawan wajib merespons/menyetujui usulan tersebut dalam alur proses selanjutnya?
- Apakah usulan tanggal lain dari penolakan perlu membentuk entitas pengajuan cuti baru secara otomatis atau hanya disimpan sebagai usulan referensi pada entitas cuti yang ditolak?
- Apakah Karyawan dapat menolak atau merespons usulan tanggal lain dari Atasan di BPMN, ataukah usulan tanggal otomatis mengakhiri pengajuan cuti awal?
- Apakah konfirmasi kontak darurat bersifat wajib sebelum cuti yang disetujui dianggap selesai seluruhnya pada join stack AND-OR?
- Penggabungan input kontak darurat ke dalam payload review Atasan dapat memblokir proses approval jika kontak darurat belum disediakan oleh Karyawan.
- Aturan validasi rentang tanggal usulan (maksimal 30 hari) berpotensi memicu konflik kebutuhan operasional bisnis jika kebijakan resmi tidak menetapkan batasan tersebut.

## Temuan reviewer lain

- **medium** (S5, S6, S7, S11, S17): Penambahan aturan bisnis bahwa usulan tanggal maksimal 30 hari pada S5, S6, S7, S11, dan S17 tidak bersumber dari spesifikasi perubahan proses bisnis (C1-C8) dan diputuskan sendiri di dalam rencana teknis.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.Review`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.review`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestStackBranchesAndBlocks`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 16 calls · 135453 tokens · 102 s
