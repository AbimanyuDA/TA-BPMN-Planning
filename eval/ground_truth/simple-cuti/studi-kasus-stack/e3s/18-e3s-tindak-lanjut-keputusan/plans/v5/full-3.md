# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 12:37 UTC

## Ringkasan

Rencana ini menambahkan alur AND-OR stack untuk proses permintaan cuti, yaitu percabangan paralel setelah persetujuan (pencatatan persetujuan dan konfirmasi kontak darurat oleh karyawan) serta percabangan inklusif setelah penolakan (pencatatan penolakan dan usulan tanggal alternatif oleh atasan). Implementasi mencakup migrasi database, model domain, usecase service, HTTP endpoint baru, antarmuka formulir kontak darurat dan usulan tanggal, serta rangkaian pengujian.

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

Tidak ada catatan.

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat penolakan cuti · `ADD_DECISION` | - | S6, S7, S8, S10 | S11, S12 | S18, S19, S20, S21 |
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S7, S8, S9, S10 | S11, S12, S13, S14 | S18, S19, S20, S21, S22, S23 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S8, S9, S10 | S11, S13, S14, S15, S17 | S20, S23, S24 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S6, S7, S8, S10 | S11, S12, S16, S17 | S18, S19, S20, S21 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk status stack, kontak darurat, dan usulan tanggal penolakan

**CREATE** `backend/migrations/000003_add_stack_and_activities.up.sql` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Perbarui constraint status pada tabel leave_requests agar mengizinkan nilai baru 'APPROVED_PENDING_CONTACT'. Tambahkan kolom emergency_contact_name (TEXT), emergency_contact_phone (TEXT), suggested_start_date (DATE), suggested_end_date (DATE), dan active_block (TEXT). Tambahkan CHECK constraint check_suggested_dates untuk memastikan suggested_end_date >= suggested_start_date jika kedua tanggal diisi.

**Alasan:** CHECK constraint leave_requests_status_check di baseline (backend/migrations/000001_leave_requests.up.sql:16) membatasi status ke 'SUBMITTED', 'APPROVED', 'REJECTED'. Diperlukan penambahan status 'APPROVED_PENDING_CONTACT' untuk blok paralel persetujuan serta kolom-kolom baru untuk menyimpan data kontak darurat (LV-025), usulan tanggal penolakan (LV-026), dan penanda active_block stack.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'APPROVED_PENDING_CONTACT'));

ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT,
    ADD COLUMN emergency_contact_phone TEXT,
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE,
    ADD COLUMN active_block TEXT,
    ADD CONSTRAINT check_suggested_dates CHECK (
        (suggested_start_date IS NULL AND suggested_end_date IS NULL) OR
        (suggested_end_date >= suggested_start_date)
    );
```

**Kriteria penerimaan:**

- Migrasi 000003_add_stack_and_activities.up.sql berhasil dieksekusi tanpa error.
- Status 'APPROVED_PENDING_CONTACT' dapat disimpan ke dalam leave_requests.
- Kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, suggested_end_date, dan active_block tersedia di tabel leave_requests.
- Constraint check_suggested_dates menolak baris jika suggested_end_date < suggested_start_date.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Buat migrasi rollback untuk status stack, kontak darurat, dan usulan tanggal penolakan

**CREATE** `backend/migrations/000003_add_stack_and_activities.down.sql` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Kembalikan perubahan skema: hapus constraint check_suggested_dates, hapus kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, suggested_end_date, dan active_block, lalu kembalikan CHECK constraint leave_requests_status_check ke status awal ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Menyediakan proses rollback migrasi 000003_add_stack_and_activities sesuai standar proyek.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_suggested_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS suggested_start_date,
    DROP COLUMN IF EXISTS suggested_end_date,
    DROP COLUMN IF EXISTS active_block;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi rollback 000003_add_stack_and_activities.down.sql berhasil dieksekusi.
- Struktur tabel leave_requests kembali ke kondisi migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

### Backend

#### S3. Perbarui selectRequest dan fungsi pembantu scan untuk kolom-kolom baru

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `scan` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Perbarui konstanta selectRequest pada backend/internal/leave/adapter/postgres/store.go untuk menyertakan kolom r.emergency_contact_name, r.emergency_contact_phone, r.suggested_start_date, r.suggested_end_date, dan r.active_block. Sesuaikan pemanggilan row.Scan pada fungsi helper scan untuk membaca nilai kolom-kolom baru tersebut ke struct domain.LeaveRequest.

**Alasan:** Store harus mampu membaca kembali kolom-kolom data stack AND-OR, data kontak darurat, dan usulan tanggal penolakan yang disimpan.

```go
const selectRequest = `
SELECT r.id, r.employee_id, r.start_date, r.end_date, r.days, r.reason, r.status,
       r.reviewer_id, r.review_note, r.created_at, r.decided_at,
       r.emergency_contact_name, r.emergency_contact_phone,
       r.suggested_start_date, r.suggested_end_date, r.active_block
FROM leave_requests r`

func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var req domain.LeaveRequest
	err := row.Scan(
		&req.ID, &req.EmployeeID, &req.StartDate, &req.EndDate, &req.Days,
		&req.Reason, &req.Status, &req.ReviewerID, &req.ReviewNote,
		&req.CreatedAt, &req.DecidedAt,
		&req.EmergencyContactName, &req.EmergencyContactPhone,
		&req.SuggestedStartDate, &req.SuggestedEndDate, &req.ActiveBlock,
	)
	return req, err
}
```

**Kriteria penerimaan:**

- Store.Request dan fungsi query lainnya membaca nilai EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, SuggestedEndDate, dan ActiveBlock dengan tepat tanpa error scanning.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui SaveDecision untuk menyimpan usulan tanggal dan status blok stack

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Perbarui method SaveDecision pada postgres Store untuk meng-update status, reviewer_id, review_note, decided_at, suggested_start_date, suggested_end_date, dan active_block dalam satu transaksi database. Guard query tetap mempertahankan WHERE id::text = $1 AND status = 'SUBMITTED' agar mencegah persetujuan ganda, dan mencatat event riwayat ke leave_events dengan trace terkait (misal 'LV-026' jika mengusulkan tanggal lain, atau decision trace).

**Alasan:** Saat keputusan diambil, sistem mencatat apakah masuk ke blok paralel persetujuan ('APPROVED_PENDING_CONTACT') atau inklusif penolakan ('REJECTED') beserta cabang tanggal usulan jika dipilih.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    suggested_start_date = $6, suggested_end_date = $7, active_block = $8
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.SuggestedStartDate, req.SuggestedEndDate, req.ActiveBlock)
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

- Query UPDATE mengupdate status, suggested_start_date, suggested_end_date, dan active_block saat status adalah SUBMITTED.
- Mengembalikan domain.ErrConflict jika status saat ini bukan SUBMITTED.
- Menulis event audit ke tabel leave_events dengan trace dan status terbaru.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Tambahkan method SaveEmergencyContact untuk menyelesaikan konfirmasi kontak darurat

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Implementasikan method SaveEmergencyContact(ctx context.Context, req domain.LeaveRequest, trace string) error pada postgres/store.go. Method ini mengeksekusi UPDATE leave_requests SET emergency_contact_name = $2, emergency_contact_phone = $3, status = $4 WHERE id::text = $1 AND status = 'APPROVED_PENDING_CONTACT' AND employee_id = $5 dalam transaksi pgx, lalu mencatat event audit trace (TraceConfirmEmergencyContact) ke tabel leave_events.

**Alasan:** Sesuai aktivitas baru LV-025 ('Konfirmasi kontak darurat'), karyawan mengisi kontak darurat dan menyelesaikan blok paralel (transisi dari status 'APPROVED_PENDING_CONTACT' ke 'APPROVED'). Status guard memastikan hanya pengajuan berstatus 'APPROVED_PENDING_CONTACT' dan milik pemohon yang dapat diupdate.

```go
func (s Store) SaveEmergencyContact(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3, status = $4
WHERE id::text = $1 AND employee_id = $5 AND status = 'APPROVED_PENDING_CONTACT'`,
			req.ID, req.EmergencyContactName, req.EmergencyContactPhone, req.Status, req.EmployeeID)
		if err != nil {
			return fmt.Errorf("save emergency contact: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Berhasil menyimpan emergency_contact_name dan emergency_contact_phone dan mengubah status menjadi APPROVED jika status sebelumnya APPROVED_PENDING_CONTACT.
- Mengembalikan error domain.ErrConflict jika status saat ini bukan APPROVED_PENDING_CONTACT atau employee_id tidak cocok.
- Menyimpan audit event trace LV-025 ke tabel leave_events.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S6. Perbarui model LeaveRequest, konstanta, dan error domain untuk AND-OR stack

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

Tambahkan konstanta TraceConfirmEmergencyContact ('LV-025') dan TraceSuggestDates ('LV-026'), status stack StatusApprovedPendingContact ('APPROVED_PENDING_CONTACT'), konstanta ActiveBlock ('PARALLEL', 'INCLUSIVE'), serta field baru pada struct LeaveRequest: EmergencyContactName (*string), EmergencyContactPhone (*string), SuggestedStartDate (*time.Time), SuggestedEndDate (*time.Time), dan ActiveBlock (*string). Tambahkan error domain baru: ErrInvalidSuggestedDates, ErrSuggestedDatesTooLong, ErrEmergencyContactRequired, dan ErrInvalidPhoneNumber.

**Alasan:** Model domain memerlukan pelacakan cabang blok AND-OR serta penyimpanan data baru sesuai diagram BPMN (kontak darurat dan usulan tanggal penolakan).

```go
const (
	TraceConfirmEmergencyContact = "LV-025"
	TraceSuggestDates            = "LV-026"
	StatusApprovedPendingContact Status = "APPROVED_PENDING_CONTACT"
	BlockParallel  = "PARALLEL"
	BlockInclusive = "INCLUSIVE"
)

var (
	ErrInvalidSuggestedDates   = errors.New("suggested date cannot be before today or end before start")
	ErrSuggestedDatesTooLong   = errors.New("suggested dates range exceeds 30 days")
	ErrEmergencyContactRequired = errors.New("emergency contact name and phone are required")
)
```

**Kriteria penerimaan:**

- StatusApprovedPendingContact dan tipe string blok didefinisikan
- Struct LeaveRequest memuat field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, SuggestedEndDate, dan ActiveBlock
- Error domain baru tersedia untuk digunakan di Decide dan ConfirmEmergencyContact

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S7. Perbarui fungsi Decide domain untuk mendukung percabangan paralel dan inklusif penolakan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

Ubah fungsi Decide agar menerima parameter usulan tanggal opsional (suggestedStart, suggestedEnd *time.Time). Saat decision == DecisionApprove, set ActiveBlock = 'PARALLEL' dan Status = StatusApprovedPendingContact (menunggu konfirmasi kontak darurat). Saat decision == DecisionReject, set ActiveBlock = 'INCLUSIVE' dan Status = StatusRejected. Jika usulan tanggal diisi, validasi: suggestedStart tidak boleh sebelum today (start of day), suggestedEnd tidak boleh sebelum suggestedStart, dan durasi (suggestedEnd - suggestedStart + 1 hari) tidak lebih dari 30 hari; jika valid, simpan ke SuggestedStartDate dan SuggestedEndDate.

**Alasan:** Sesuai aturan BPMN, persetujuan membuka blok paralel yang memerlukan kontak darurat, sedangkan penolakan selalu mencatat penolakan dan dapat menyertakan usulan tanggal baru dengan batasan maksimal 30 hari dan tidak sebelum hari ini.

```go
func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, sugStart, sugEnd *time.Time, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == reviewer.ID { return LeaveRequest{}, ErrSelfReview }
	if req.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	note = strings.TrimSpace(note)
	next := req
	switch decision {
	case DecisionApprove:
		next.Status = StatusApprovedPendingContact
		blk := BlockParallel
		next.ActiveBlock = &blk
	case DecisionReject:
		if note == "" { return LeaveRequest{}, ErrNoteRequired }
		next.Status = StatusRejected
		blk := BlockInclusive
		next.ActiveBlock = &blk
		if sugStart != nil && sugEnd != nil {
			today := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())
			if sugStart.Before(today) || sugEnd.Before(*sugStart) {
				return LeaveRequest{}, ErrInvalidSuggestedDates
			}
			days := int(sugEnd.Sub(*sugStart).Hours()/24) + 1
			if days > MaxDays { return LeaveRequest{}, ErrSuggestedDatesTooLong }
			next.SuggestedStartDate = sugStart
			next.SuggestedEndDate = sugEnd
		}
	default:
		return LeaveRequest{}, ErrUnknownDecision
	}
	dec := now
	next.ReviewerID = reviewer.ID
	next.ReviewNote = note
	next.DecidedAt = &dec
	return next, nil
}
```

**Kriteria penerimaan:**

- Persetujuan mengubah status ke StatusApprovedPendingContact dan menandai ActiveBlock sebagai PARALLEL
- Penolakan tanpa tanggal usulan mengubah status ke StatusRejected dan ActiveBlock sebagai INCLUSIVE
- Penolakan dengan tanggal usulan memvalidasi durasi maksimal 30 hari dan tanggal tidak di masa lalu
- Reviewer yang sama dengan pemohon tetap ditolak dengan ErrSelfReview

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S8. Perbarui interface Store dan tambahkan method usecase ReviewWithSuggestions & ConfirmEmergencyContact

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

Perbarui Store interface di application/service.go untuk menyertakan `SaveEmergencyContact(ctx context.Context, req domain.LeaveRequest, trace string) error`. Tambahkan struct `ReviewOptions` dengan field `SuggestedStartDate` dan `SuggestedEndDate` string opsional. Perbarui fungsi `Review` untuk meneruskan usulan tanggal jika ada. Tambahkan method `ConfirmEmergencyContact(ctx context.Context, actorID, requestID, name, phone string) (domain.LeaveRequest, error)` yang memvalidasi actor, memanggil `domain.ConfirmEmergencyContact`, lalu menyimpan melalui `s.Store.SaveEmergencyContact`.

**Alasan:** Menghubungkan adapter database dan handler HTTP dengan use case bisnis untuk review penolakan berusulan tanggal serta pengisian kontak darurat.

```go
type ReviewOptions struct {
	Note               string
	SuggestedStartDate *string
	SuggestedEndDate   *string
}

func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, opts ReviewOptions) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	var sStart, sEnd *time.Time
	if opts.SuggestedStartDate != nil && opts.SuggestedEndDate != nil {
		t1, err1 := time.Parse(time.DateOnly, *opts.SuggestedStartDate)
		t2, err2 := time.Parse(time.DateOnly, *opts.SuggestedEndDate)
		if err1 != nil || err2 != nil { return domain.LeaveRequest{}, ErrBadDate }
		sStart, sEnd = &t1, &t2
	}
	decided, err := domain.Decide(req, reviewer, decision, opts.Note, sStart, sEnd, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	trace := decision.Trace()
	if sStart != nil { trace = domain.TraceSuggestDates }
	if err := s.Store.SaveDecision(ctx, decided, trace); err != nil { return domain.LeaveRequest{}, err }
	return decided, nil
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, requestID, name, phone string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := domain.ConfirmEmergencyContact(req, actor, name, phone)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveEmergencyContact(ctx, updated, domain.TraceConfirmEmergencyContact); err != nil { return domain.LeaveRequest{}, err }
	return updated, nil
}
```

**Kriteria penerimaan:**

- Store interface memuat SaveEmergencyContact
- Review memproses parsing tanggal usulan dan meneruskannya ke domain.Decide
- ConfirmEmergencyContact memvalidasi actor dan memperbarui data via SaveEmergencyContact
- Trace yang dicatat sesuai dengan aksi yang dieksekusi (TraceSuggestDates atau TraceConfirmEmergencyContact)

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S9. Tambahkan method ConfirmEmergencyContact pada domain

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3, S4, S5

Buat fungsi `ConfirmEmergencyContact(req LeaveRequest, actor Employee, name, phone string) (LeaveRequest, error)` di package domain. Validasi bahwa actor.ID == req.EmployeeID, req.Status == StatusApprovedPendingContact, serta name dan phone tidak boleh kosong setelah di-trim. Jika valid, perbarui status menjadi StatusApproved (selesai blok paralel) dan simpan nilai EmergencyContactName dan EmergencyContactPhone.

**Alasan:** Memenuhi task 'Konfirmasi kontak darurat' (LV-025) yang dilakukan oleh karyawan yang mengajukan cuti sebelum alur berlanjut ke 'Lihat keputusan cuti'.

```go
func ConfirmEmergencyContact(req LeaveRequest, actor Employee, name, phone string) (LeaveRequest, error) {
	if actor.Role != RoleEmployee || actor.ID != req.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusApprovedPendingContact {
		return LeaveRequest{}, ErrNotPending
	}
	name = strings.TrimSpace(name)
	phone = strings.TrimSpace(phone)
	if name == "" || phone == "" {
		return LeaveRequest{}, ErrEmergencyContactRequired
	}
	next := req
	next.EmergencyContactName = &name
	next.EmergencyContactPhone = &phone
	next.Status = StatusApproved
	return next, nil
}
```

**Kriteria penerimaan:**

- Fungsi mengembalikan ErrForbidden jika actor bukan pemilik pengajuan
- Fungsi mengembalikan ErrNotPending jika status bukan StatusApprovedPendingContact
- Fungsi mengembalikan ErrEmergencyContactRequired jika nama atau nomor telepon kosong
- Status berubah menjadi StatusApproved setelah kontak darurat berhasil dikonfirmasi

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S10. Perbarui endpoint reject, approve, tambahkan endpoint emergency-contact, dan perbarui error mapping

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S6, S7, S8, S9

Perbarui Handler.Register untuk mendaftarkan route `POST /api/v1/leave-requests/{id}/emergency-contact`. Modifikasi struct `reviewInput` untuk menyertakan `SuggestedStartDate *string` dan `SuggestedEndDate *string`. Sesuaikan `approve` dan `reject` handler untuk memanggil `h.Service.Review` dengan payload baru. Buat handler `confirmEmergencyContact` untuk memproses input kontak darurat. Pada helper `fail`, tambahkan pemetaan domain error: ErrInvalidSuggestedDates & ErrSuggestedDatesTooLong -> HTTP 422 INVALID_SUGGESTED_DATES, ErrEmergencyContactRequired -> HTTP 422 EMERGENCY_CONTACT_REQUIRED.

**Alasan:** Menyediakan API RESTful untuk aksi konfirmasi kontak darurat dan pengiriman usulan tanggal saat penolakan, serta memetakan pesan error domain ke status HTTP yang sesuai.

```go
type reviewInput struct {
	Note               string  `json:"note"`
	SuggestedStartDate *string `json:"suggestedStartDate"`
	SuggestedEndDate   *string `json:"suggestedEndDate"`
}

type emergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergencyContact)
}

func (h Handler) confirmEmergencyContact(w http.ResponseWriter, r *http.Request) {
	var in emergencyContactInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), r.PathValue("id"), in.Name, in.Phone)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/reject menerima opsional suggestedStartDate dan suggestedEndDate
- POST /api/v1/leave-requests/{id}/emergency-contact menerima name dan phone serta mengembalikan 200 OK dengan data terupdate
- Error validasi usulan tanggal menghasilkan HTTP 422 dengan code INVALID_SUGGESTED_DATES
- Error validasi kontak darurat kosong menghasilkan HTTP 422 dengan code EMERGENCY_CONTACT_REQUIRED

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S11. Perbarui client TypeScript api.ts untuk mendukung kontak darurat dan tanggal usulan penolakan

**MODIFY** `frontend/lib/api.ts` · `rejectLeaveRequest` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S6, S7, S8, S9

Perbarui type `LeaveRequest` untuk menyertakan properti opsional `emergencyContactName?: string`, `emergencyContactPhone?: string`, `suggestedStartDate?: string`, `suggestedEndDate?: string`, dan `activeBlock?: string`. Perbarui fungsi `rejectLeaveRequest(actorId: string, id: string, note: string, suggestedStartDate?: string, suggestedEndDate?: string): Promise<LeaveRequest>` agar mengirimkan suggestedStartDate dan suggestedEndDate bila ada. Tambahkan fungsi client `confirmEmergencyContact(actorId: string, id: string, input: { name: string; phone: string }): Promise<LeaveRequest>` yang memanggil `POST /leave-requests/${id}/emergency-contact`.

**Alasan:** Menyesuaikan interface API frontend dengan endpoint backend baru dan mendukung form kontak darurat serta usulan tanggal penolakan di layer UI.

```typescript
export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: "SUBMITTED" | "APPROVED" | "REJECTED" | "APPROVED_PENDING_CONTACT";
  reviewerId?: string;
  reviewNote?: string;
  createdAt: string;
  decidedAt?: string;
  emergencyContactName?: string;
  emergencyContactPhone?: string;
  suggestedStartDate?: string;
  suggestedEndDate?: string;
  activeBlock?: "PARALLEL" | "INCLUSIVE";
}

export function rejectLeaveRequest(
  actorId: string,
  id: string,
  note: string,
  suggestedStartDate?: string,
  suggestedEndDate?: string
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/reject`, actorId, {
    method: "POST",
    body: JSON.stringify({ note, suggestedStartDate, suggestedEndDate }),
  });
}

export function confirmEmergencyContact(
  actorId: string,
  id: string,
  input: { name: string; phone: string }
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Tipe LeaveRequest menyertakan properti emergencyContactName, emergencyContactPhone, suggestedStartDate, suggestedEndDate, dan activeBlock
- rejectLeaveRequest mengirimkan payload opsional tanggal usulan
- confirmEmergencyContact mengeksekusi request POST ke /api/v1/leave-requests/${id}/emergency-contact dengan header X-Actor-Id yang sesuai

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S12. Perbarui LeaveReviewPanel dan ReviewItem untuk usulan tanggal alternatif saat penolakan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S10, S11

Menambahkan checkbox opsi 'Usulkan tanggal lain' beserta input tanggal mulai dan selesai usulan pada saat manajer menolak cuti. Memvalidasi bahwa tanggal usulan tidak boleh sebelum hari ini dan rentang maksimal 30 hari. Mengirimkan parameter suggestedStartDate dan suggestedEndDate ke rejectLeaveRequest.

**Alasan:** Sesuai keputusan gateway inclusive split pada C3 dan task C8 (LV-026 'Usulkan tanggal lain'), penolakan selalu dicatat dan atasan boleh mengusulkan tanggal lain.

```tsx
  const [suggestDates, setSuggestDates] = useState(false);
  const [suggestedStart, setSuggestedStart] = useState("");
  const [suggestedEnd, setSuggestedEnd] = useState("");

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "reject" && suggestDates) {
      if (!suggestedStart || !suggestedEnd) {
        setError("Kedua tanggal usulan wajib diisi.");
        return;
      }
      if (suggestedEnd < suggestedStart) {
        setError("Tanggal usulan selesai tidak boleh sebelum tanggal mulai.");
        return;
      }
    }
    setBusy(true);
    try {
      const decided =
        decision === "approve"
          ? await approveLeaveRequest(actorId, request.id)
          : await rejectLeaveRequest(
              actorId,
              request.id,
              note,
              suggestDates ? suggestedStart : undefined,
              suggestDates ? suggestedEnd : undefined
            );
      onDecided(decided);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
    } finally {
      setBusy(false);
    }
  }
```

**Kriteria penerimaan:**

- Checkbox untuk mengusulkan tanggal baru tersedia ketika menolak permohonan
- Input tanggal usulan divalidasi tidak boleh tanggal selesai < tanggal mulai
- Fungsi rejectLeaveRequest dipanggil beserta tanggal usulan saat opsi diaktifkan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/lib/api.ts:73-78` (baseline)

#### S13. Perbarui label status untuk status baru APPROVED_PENDING_CONTACT

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S10, S11

Menambahkan pemetaan label teks bahasa Indonesia untuk status 'APPROVED_PENDING_CONTACT' pada objek STATUS_LABEL agar pengguna dapat melihat status penantian konfirmasi kontak darurat.

**Alasan:** Status baru StatusApprovedPendingContact ('APPROVED_PENDING_CONTACT') diperkenalkan pada domain backend saat cuti disetujui untuk menunggu penyelesaian user task LV-025 Konfirmasi kontak darurat.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  APPROVED_PENDING_CONTACT: "Menunggu Kontak Darurat",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['APPROVED_PENDING_CONTACT'] menghasilkan 'Menunggu Kontak Darurat'

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S14. Integrasikan EmergencyContactForm pada LeaveWorkspace untuk karyawan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S10, S11

Menemukan permintaan cuti milik karyawan saat ini yang berstatus 'APPROVED_PENDING_CONTACT'. Jika ada, tampilkan EmergencyContactForm di panel samping/atas agar karyawan dapat segera mengonfirmasi nomor kontak darurat.

**Alasan:** Ketika cuti disetujui, alur paralel menahan penyelesaian akhir hingga karyawan mengisi task LV-025 'Konfirmasi kontak darurat'.

```tsx
      const pendingContact = requests.find(
        (r) => r.employeeId === actorId && r.status === "APPROVED_PENDING_CONTACT"
      );

      // Di dalam render grid karyawan:
      {pendingContact ? (
        <EmergencyContactForm
          actorId={actorId}
          request={pendingContact}
          onConfirmed={reload}
        />
      ) : (
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
      )}
```

**Kriteria penerimaan:**

- Karyawan yang memiliki permintaan berstatus APPROVED_PENDING_CONTACT melihat EmergencyContactForm
- Setelah konfirmasi berhasil, memanggil reload() sehingga status diperbarui menjadi APPROVED

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Buat komponen formulir konfirmasi kontak darurat (LV-025)

**CREATE** `frontend/features/leave/emergency-contact-form.tsx` · `EmergencyContactForm` · disimpulkan · 95%

Bergantung pada: S10, S11

Membuat komponen EmergencyContactForm yang menerima props actorId, request, dan onConfirmed. Menampilkan input untuk nama kontak darurat dan nomor telepon yang bisa dihubungi, memanggil API confirmEmergencyContact, dan menampilkan pesan kesalahan jika validasi gagal.

**Alasan:** Mengimplementasikan task baru LV-025 'Konfirmasi kontak darurat' di mana karyawan wajib mengisi nama dan nomor telepon yang bisa dihubungi selama cuti.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { confirmEmergencyContact, type LeaveRequest, APIError } from "@/lib/api";
import { formatRange } from "./status";

interface EmergencyContactFormProps {
  actorId: string;
  request: LeaveRequest;
  onConfirmed: (updated: LeaveRequest) => void;
}

export function EmergencyContactForm({ actorId, request, onConfirmed }: EmergencyContactFormProps) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (!name.trim() || !phone.trim()) {
      setError("Nama dan nomor telepon kontak darurat wajib diisi.");
      return;
    }
    setSending(true);
    try {
      const updated = await confirmEmergencyContact(actorId, request.id, { name: name.trim(), phone: phone.trim() });
      onConfirmed(updated);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menyimpan kontak darurat. Coba lagi.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-emergency-form" onSubmit={submit}>
      <h3>Konfirmasi Kontak Darurat</h3>
      <p className="leave-muted">Untuk cuti {formatRange(request.startDate, request.endDate)}</p>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Nama Kontak
        <input type="text" required value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label>
        Nomor Telepon
        <input type="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} />
      </label>
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Konfirmasi Kontak"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender formulir dengan field nama kontak dan nomor telepon
- Menolak submit jika nama atau nomor telepon kosong dengan menampilkan pesan error
- Memanggil confirmEmergencyContact dan meneruskan hasil ke callback onConfirmed saat berhasil disubmit

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S16. Tampilkan usulan tanggal alternatif pada rincian daftar permintaan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S10, S11

Menampilkan usulan tanggal alternatif (suggestedStartDate & suggestedEndDate) pada baris tabel LeaveList di bawah kolom catatan/status jika permintaan cuti ditolak dan memiliki usulan tanggal dari atasan.

**Alasan:** Sesuai task LV-007 'Lihat keputusan cuti', daftar 'Permintaan saya' menampilkan status dan catatan atasan serta usulan tanggal lain jika ada.

```tsx
                      <td className="leave-muted">
                        <div>{r.reviewNote || "—"}</div>
                        {r.suggestedStartDate && r.suggestedEndDate && (
                          <div className="leave-suggested-date">
                            <strong>Usulan atasan:</strong> {formatRange(r.suggestedStartDate, r.suggestedEndDate)}
                          </div>
                        )}
                      </td>
```

**Kriteria penerimaan:**

- Jika request memiliki suggestedStartDate dan suggestedEndDate, rentang tanggal usulan ditampilkan di kolom catatan
- Jika tidak ada usulan tanggal alternatif, tampilan tetap seperti semula

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S17. Tambahkan aturan CSS untuk formulir kontak darurat dan usulan tanggal alternatif

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S12, S13, S14, S15, S16

Menambahkan styling CSS untuk kelas .leave-emergency-form, badge status .leave-status--approved_pending_contact, dan styling label usulan tanggal .leave-suggested-date menggunakan token warna CSS yang sudah ada di globals.css.

**Alasan:** Menjaga konsistensi visual antarmuka pengajuan cuti, form konfirmasi kontak darurat, serta penanda status persetujuan yang tertunda.

```css
.leave-emergency-form {
  display: grid;
  gap: var(--space);
}

.leave-suggested-date {
  margin-top: 4px;
  font-size: 0.8125rem;
  color: var(--color-ink);
}

.leave-status--approved_pending_contact {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Kelas .leave-emergency-form memiliki layout grid dan spacing konsisten
- Status badge .leave-status--approved_pending_contact memiliki warna yang terdefinisi dengan baik
- Kelas .leave-suggested-date menampilkan teks usulan tanggal dengan format rapi

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S18. Uji aturan domain penolakan dengan usulan tanggal alternatif

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S17

Perbarui `TestRejectNeedsANote` atau tambahkan `TestRejectWithSuggestedDates` di `domain/leave_request_test.go` untuk menguji: penolakan tanpa tanggal usulan (blok inclusive), penolakan dengan tanggal selesai sebelum tanggal mulai (`ErrInvalidSuggestedDates`), tanggal mulai di masa lalu (`ErrInvalidSuggestedDates`), rentang usulan melebihi 30 hari (`ErrSuggestedDatesTooLong`), dan penolakan valid dengan usulan tanggal.

**Alasan:** Sesuai BPMN dan catatan usulan tanggal alternatif: 'Tanggal usulan tidak boleh sebelum hari ini dan paling lama 30 hari, kedua ujung dihitung'.

```go
func TestRejectWithSuggestedDates(t *testing.T) {
	past := now.AddDate(0, 0, -1)
	future := now.AddDate(0, 0, 5)
	if _, err := Decide(pending, budi, DecisionReject, "Alasan", &past, &future, now); !errors.Is(err, ErrInvalidSuggestedDates) {
		t.Fatalf("want ErrInvalidSuggestedDates, got %v", err)
	}
	tooLongEnd := now.AddDate(0, 0, MaxDays)
	if _, err := Decide(pending, budi, DecisionReject, "Alasan", &now, &tooLongEnd, now); !errors.Is(err, ErrSuggestedDatesTooLong) {
		t.Fatalf("want ErrSuggestedDatesTooLong, got %v", err)
	}
	s1, s2 := now.AddDate(0, 0, 2), now.AddDate(0, 0, 4)
	ok, err := Decide(pending, budi, DecisionReject, "Coba ganti tanggal", &s1, &s2, now)
	if err != nil || ok.Status != StatusRejected || *ok.ActiveBlock != BlockInclusive || ok.SuggestedStartDate == nil {
		t.Fatalf("unexpected reject result: %+v, %v", ok, err)
	}
}
```

**Kriteria penerimaan:**

- Decide menolak tanggal usulan di masa lampau.
- Decide menolak rentang tanggal usulan melebihi MaxDays (30 hari).
- Decide berhasil menolak dan menetapkan ActiveBlock ke INCLUSIVE serta merekam tanggal usulan.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:67-75` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S19. Perbarui TestReviewRecordsTheBranchTask dan uji penyelesaian percabangan paralel/usulan tanggal

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S17

Sesuaikan pemanggilan `svc.Review` dalam `TestReviewRecordsTheBranchTask` agar menggunakan struct `ReviewOptions`. Tambahkan skenario pengujian usecase: 1) Penolakan disertai usulan tanggal mencatat trace `LV-026` (`TraceSuggestDates`), 2) Persetujuan menempatkan status dalam `APPROVED_PENDING_CONTACT`, 3) Pemanggilan `svc.ConfirmEmergencyContact` menyelesaikan blok paralel dan mencatat event `LV-025` (`TraceConfirmEmergencyContact`).

**Alasan:** Memenuhi checklist test.branches dan test.flow pada application service untuk alur stack AND-OR paralel dan usulan tanggal penolakan.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	// Approve -> Blok Paralel
	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, ReviewOptions{})
	if err != nil || got.Status != domain.StatusApprovedPendingContact {
		t.Fatalf("approve: got %v, err %v", got.Status, err)
	}

	// Konfirmasi kontak darurat menyelesaikan blok
	final, err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", created.ID, "Bapak", "081234567")
	if err != nil || final.Status != domain.StatusApproved || store.Log[2].Trace != domain.TraceConfirmEmergencyContact {
		t.Fatalf("confirm emergency: got %+v, log: %+v, err: %v", final, store.Log, err)
	}
}
```

**Kriteria penerimaan:**

- Persetujuan menghasilkan status APPROVED_PENDING_CONTACT.
- ConfirmEmergencyContact menghasilkan status APPROVED dan mencatat event TraceConfirmEmergencyContact (LV-025).
- Penolakan dengan tanggal usulan mencatat event TraceSuggestDates (LV-026).

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S20. Perbarui pengujian HTTP handler untuk endpoint baru, error mapping, dan status setelah approve

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S17

Perbarui `TestSubmitThenApprove` karena status pengajuan setelah `approve` adalah `APPROVED_PENDING_CONTACT`. Tambahkan pengujian pemanggilan `POST /api/v1/leave-requests/{id}/emergency-contact`. Pada `TestErrorsMapToStatusAndCode`, tambahkan test cases untuk: tanggal usulan tidak valid (`INVALID_SUGGESTED_DATES`), kontak darurat kosong (`EMERGENCY_CONTACT_REQUIRED`), dan kontak darurat diisi bukan oleh pemiliknya (`FORBIDDEN`). Pada `TestRejectWithoutANoteIsRefused`, tambahkan kasus penolakan dengan usulan tanggal valid dan tanpa tanggal.

**Alasan:** Memverifikasi seluruh endpoint HTTP baru dan pemetaan kode error sesuai kontrak handler dan BPMN.

```go
func TestConfirmEmergencyContactEndpoint(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", `{"name":"Keluarga","phone":"08111111"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("want OK APPROVED, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove mengecek status APPROVED_PENDING_CONTACT.
- POST emergency-contact merespon HTTP 200 dengan status APPROVED bila valid.
- TestErrorsMapToStatusAndCode mencakup penanganan INVALID_SUGGESTED_DATES dan EMERGENCY_CONTACT_REQUIRED.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S21. Uji komponen LeaveReviewPanel untuk opsi usulan tanggal pada penolakan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S17

Perbarui unit test pada `leave-review-panel.test.tsx` untuk menguji: 1) Penolakan standar hanya dengan catatan alasan, memanggil `rejectLeaveRequest` tanpa argumen usulan tanggal, 2) Menandai checkbox usulan tanggal lain, mengisi tanggal mulai dan selesai usulan, lalu memanggil `rejectLeaveRequest` dengan menyertakan tanggal usulan, 3) Validasi UI saat tanggal usulan selesai mendahului tanggal mulai.

**Alasan:** Memastikan interaksi form review pada antarmuka Atasan berjalan sesuai spesifikasi alur penolakan dan usulan tanggal alternatif (LV-026).

```tsx
it("rejects with suggested dates when checked", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.type(screen.getByPlaceholderText(/alasan penolakan/i), "Silakan jadwal ulang");
  await userEvent.click(screen.getByRole("checkbox", { name: /usulkan tanggal lain/i }));
  await userEvent.type(screen.getByLabelText(/tanggal mulai usulan/i), "2026-11-25");
  await userEvent.type(screen.getByLabelText(/tanggal selesai usulan/i), "2026-11-27");
  await userEvent.click(screen.getByRole("button", { name: "Tolak" }));

  expect(reject).toHaveBeenCalledWith("e-budi", "r1", "Silakan jadwal ulang", "2026-11-25", "2026-11-27");
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- LeaveReviewPanel memanggil rejectLeaveRequest tanpa tanggal usulan jika checkbox tidak dicentang.
- LeaveReviewPanel memanggil rejectLeaveRequest dengan tanggal usulan jika diisi.
- Menampilkan error validasi jika tanggal usulan selesai sebelum tanggal mulai usulan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S22. Tambahkan mock SaveEmergencyContact pada Store test memory

**MODIFY** `backend/internal/leave/leavetest/store.go` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S12, S13, S14

Implementasikan method `SaveEmergencyContact(ctx context.Context, r domain.LeaveRequest, trace string) error` pada `leavetest.Store` agar memenuhi interface `application.Store` yang diperbarui. Method ini mengupdate data `r` pada `s.Saved[r.ID]` dan menambahkan event baru ke `s.Log` dengan `trace` terkait.

**Alasan:** Interface application.Store menambahkan SaveEmergencyContact. Test memory double harus memenuhi interface ini agar pengujian di layer usecase/service dan HTTP handler dapat berjalan tanpa error kompilasi.

```go
func (s *Store) SaveEmergencyContact(_ context.Context, r domain.LeaveRequest, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	if _, ok := s.Saved[r.ID]; !ok {
		return domain.ErrNotFound
	}
	s.Saved[r.ID] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

**Kriteria penerimaan:**

- leavetest.Store mengimplementasikan application.Store termasuk SaveEmergencyContact.
- Pemanggilan SaveEmergencyContact mencatat Event ke store.Log dan memperbarui s.Saved.

**Bukti:**

- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S23. Uji aturan domain konfirmasi kontak darurat dan transisi blok paralel

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S17

Tambahkan unit test `TestEmergencyContactValidation` pada `domain/leave_request_test.go` untuk menguji: pemanggilan oleh non-pemilik (menghasilkan `ErrForbidden`), pemanggilan saat status bukan `APPROVED_PENDING_CONTACT` (menghasilkan `ErrNotPending`), input nama atau nomor telepon kosong (menghasilkan `ErrEmergencyContactRequired`), dan pemanggilan valid yang mengubah status menjadi `APPROVED` serta menyimpan kontak.

**Alasan:** Sesuai keputusan analis untuk C6 dan C7 pada test.flow dan test.blocks, memastikan transisi status paralel konfirmasi kontak darurat memenuhi aturan otorisasi dan validasi.

```go
func TestEmergencyContactValidation(t *testing.T) {
	req, _ := Decide(pending, budi, DecisionApprove, "", nil, nil, now)
	if req.Status != StatusApprovedPendingContact || *req.ActiveBlock != BlockParallel {
		t.Fatalf("want APPROVED_PENDING_CONTACT and PARALLEL, got %+v", req)
	}
	if _, err := ConfirmEmergencyContact(req, budi, "Andi", "0812"); !errors.Is(err, ErrForbidden) {
		t.Fatalf("want ErrForbidden for manager, got %v", err)
	}
	if _, err := ConfirmEmergencyContact(req, rina, "", "0812"); !errors.Is(err, ErrEmergencyContactRequired) {
		t.Fatalf("want ErrEmergencyContactRequired, got %v", err)
	}
	ok, err := ConfirmEmergencyContact(req, rina, "Andi", "0812345678")
	if err != nil || ok.Status != StatusApproved || *ok.EmergencyContactName != "Andi" {
		t.Fatalf("unexpected result: %+v, %v", ok, err)
	}
}
```

**Kriteria penerimaan:**

- ConfirmEmergencyContact menolak jika dilakukan selain oleh pemohon cuti.
- ConfirmEmergencyContact menolak input kosong.
- ConfirmEmergencyContact berhasil mengubah status menjadi APPROVED.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)

#### S24. Buat unit test komponen EmergencyContactForm

**CREATE** `frontend/features/leave/emergency-contact-form.test.tsx` · `EmergencyContactFormTest` · disimpulkan · 100%

Bergantung pada: S17

Buat test suite baru `emergency-contact-form.test.tsx` untuk menguji komponen `EmergencyContactForm`: 1) Validasi input wajib nama dan nomor telepon di sisi client, 2) Pemanggilan API `confirmEmergencyContact` dengan data yang benar, 3) Pemanggilan callback `onConfirmed` setelah respon sukses, 4) Penanganan pesan error ketika API mengembalikan APIError.

**Alasan:** Komponen baru EmergencyContactForm (LV-025) memerlukan pengujian unit terisolasi untuk form submission dan validasi input pengguna.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactForm } from "./emergency-contact-form";

const baseRequest: api.LeaveRequest = {
  id: "req-1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Liburan",
  status: "APPROVED_PENDING_CONTACT",
  createdAt: "2026-11-10T09:00:00Z",
};

describe("EmergencyContactForm", () => {
  it("submits emergency contact information", async () => {
    const spy = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue({ ...baseRequest, status: "APPROVED" });
    const onConfirmed = vi.fn();
    render(<EmergencyContactForm actorId="e-rina" request={baseRequest} onConfirmed={onConfirmed} />);

    await userEvent.type(screen.getByLabelText(/nama kontak/i), "Budi Darurat");
    await userEvent.type(screen.getByLabelText(/nomor telepon/i), "08123456789");
    await userEvent.click(screen.getByRole("button", { name: /simpan|konfirmasi/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "req-1", { name: "Budi Darurat", phone: "08123456789" });
    expect(onConfirmed).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Pengujian memverifikasi validasi form jika field nama atau telepon kosong.
- Pengujian memverifikasi pemanggilan confirmEmergencyContact dengan payload { name, phone }.
- Pengujian memverifikasi pemanggilan callback onConfirmed.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Perubahan C1 menambahkan percabangan 'Disetujui' dengan kondisi keputusan == 'setujui'. Pada baseline domain logic, validasi kondisi keputusan sudah dievaluasi oleh sistem melalui guard DecisionApprove dan pengecekan status StatusSubmitted.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Antarmuka peninjauan cuti (LeaveReviewPanel) pada baseline sudah menyediakan tombol dan aksi untuk menyetujui permintaan cuti ('Setujui').)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API dan nilai keputusan untuk persetujuan (approve / domain.DecisionApprove) sudah diimplementasikan di handler dan domain.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika eksekusi untuk keputusan persetujuan cuti sudah ada dalam usecase (domain.Decide dan Service.Review) dan penanganan transisi lanjutan ke blok paralel ditangani oleh perubahan terkait (C4, C6, C7).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian unit dan integrasi untuk percabangan persetujuan (approve) sudah dicakup secara komprehensif pada service_test.go dan leave-review-panel.test.tsx.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: tidak berlaku (Hasil keputusan 'Ditolak' pada 'Tinjau permintaan cuti' telah memiliki guard di domain (req.Status == StatusSubmitted dan req.EmployeeID != reviewer.ID) dan tidak memerlukan guard baru untuk percabangan ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: tidak berlaku (Opsi penolakan sudah tersedia di antarmuka 'Tinjau permintaan cuti' (LeaveReviewPanel) pada baseline melalui aksi tolak yang memanggil endpoint penolakan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'reject' sudah didukung oleh API endpoint penolakan (/api/v1/leave-requests/{id}/reject) dan tipe domain DecisionReject.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: tidak berlaku (Logika evaluasi dan penanganan cabang keputusan 'Ditolak' sudah diimplementasikan di domain.Decide dan Service.Review pada baseline; rincian percabangan inklusif setelah penolakan (C3, C5, C8) direncanakan dalam tugas perubahan terkait.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang penolakan sudah ada di tingkat service dan handler baseline (TestReviewRecordsTheBranchTask dan TestDecidingTwiceIsAConflict).)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S7)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S8)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: ditangani (S12)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S10, S11)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S18, S19, S20, S21)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_all`: ditangani (S5, S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.guard`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.complete_each`: ditangani (S8, S9)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.parallel`: ditangani (S10)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.progress`: ditangani (S13, S14)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.after_block`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.client`: ditangani (S11)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.branches`: ditangani (S18, S19, S20, S21)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.ui`: ditangani (S21)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.record_chosen`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_chosen`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.choose`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.choice`: ditangani (S10)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.choice`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.combinations`: ditangani (S20)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.which_block`: ditangani (S1, S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.blocks`: ditangani (S18, S23)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.existing`: ditangani (S19, S20, S22)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S14, S15)
- `ACTIVITY_ADDED:LV-025` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S10)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S11)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S10)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S8, S9)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S5, S9)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1, S2, S3, S5)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S20, S23, S24)
- `ACTIVITY_ADDED:LV-025` `test.ui`: ditangani (S24)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S17)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S10)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S11)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S10)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S1, S2, S3, S4)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: ditangani (S16)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S18, S19, S20)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S21)

## Asumsi

- Penanganan transisi baru ke stack paralel (AND-OR stack split) dan tugas-tugas berikutnya seperti 'Konfirmasi kontak darurat' dikelola dan direncanakan dalam perubahan pendamping (C4, C6, C7).
- Perubahan C2 menghubungkan keputusan penolakan ke blok inklusif baru (C3, C5, C8), sementara penanganan keputusan tolak pada tugas 'Tinjau permintaan cuti' sudah mencakup transisi penolakan yang ada.
- Kondisi 'ada_usulan_tanggal' dipicu secara langsung jika peninjau (atasan) mengisi tanggal alternatif pada form penolakan di LV-002.
- Skema database menggunakan PostgreSQL sehingga migrasi baru dibuat pada backend/migrations dengan prefiks urutan berikutnya (000003_add_and_or_stack_state.up.sql).
- Hanya karyawan pemohon cuti yang memiliki hak untuk mengisi kontak darurat atas pengajuan miliknya.
- Data kontak darurat wajib diisi sebelum alur paralel [R2] dapat ditutup dan dilanjutkan ke 'Lihat keputusan cuti'.
- Aktivitas LV-026 'Usulkan tanggal lain' dapat dilakukan langsung bersamaan dengan aksi penolakan oleh atasan pada antarmuka peninjauan cuti (LV-002 / LV-004).
- Jika atasan tidak mengisi usulan tanggal alternatif, penolakan tetap valid asalkan catatan penolakan diisi.

## Risiko

- Apakah konfirmasi kontak darurat dan usulan tanggal alternatif memerlukan status state baru pada enum CHECK (status) atau dikelola melalui flag penyelesaian di active_block?
- Apakah usulan tanggal lain dari atasan memerlukan persetujuan balik dari karyawan sebelum permintaan cuti dianggap sepenuhnya selesai?
- Jika atasan menyetujui pengajuan cuti, apakah ada batas waktu bagi karyawan untuk mengisi konfirmasi kontak darurat sebelum permintaan kedaluwarsa?
- Apakah karyawan dapat mengubah usulan tanggal lain yang diajukan atasan, atau harus membuat pengajuan cuti baru secara terpisah?
- Jika seorang karyawan memiliki lebih dari satu pengajuan cuti yang berstatus APPROVED_PENDING_CONTACT secara bersamaan, antarmuka saat ini hanya menampilkan formulir untuk pengajuan pertama yang ditemukan.
- Apakah karyawan dapat mengubah kontak darurat setelah status menjadi APPROVED jika terjadi perubahan kontak sebelum cuti berlangsung?
- Apakah usulan tanggal alternatif pada saat penolakan (LV-026) dapat diusulkan kembali jika karyawan mengajukan revisi permintaan cuti, ataukah usulan tanggal hanya bersifat rekomendasi catatan pada pengajuan yang berstatus REJECTED?
- Jika karyawan tidak mengisi formulir kontak darurat, permintaan cuti yang telah disetujui atasan akan tertahan pada status penantian konfirmasi kontak darurat.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveEmergencyContact`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::ConfirmEmergencyContact`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-emergency-form`)
- symbol: symbol not found in that file (`backend/internal/leave/leavetest/store.go::Store.SaveEmergencyContact`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestEmergencyContactValidation`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestRejectWithSuggestedDates`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 156184 tokens · 264 s
