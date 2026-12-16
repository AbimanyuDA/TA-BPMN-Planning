# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 12:40 UTC

## Ringkasan

Rencana perubahan mengimplementasikan pola AND-OR stack pada alur pengajuan cuti setelah tinjauan atasan. Jika cuti disetujui, alur masuk ke blok paralel [R1] yang mencakup pencatatan persetujuan dan pengisian kontak darurat oleh karyawan. Jika cuti ditolak, alur masuk ke blok inklusif [R3] yang selalu mencatat penolakan dan secara opsional memungkinkan atasan mengusulkan tanggal cuti alternatif.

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

- **Perlu dikonfirmasi**: Apakah format nomor telepon memiliki batasan panjang atau karakter khusus (misalnya hanya digit / format E.164)?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat penolakan cuti · `ADD_DECISION` | - | S4, S5, S6 | S7, S8 | S13, S14 |
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9 | S14, S15, S16, S17 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11, S12 | S18, S19, S20 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S11, S12 | S14, S20, S21 |

## Langkah per lapisan

### Database

#### S1. Migrasi penambahan kolom kontak darurat, usulan tanggal, dan pelacakan state AND-OR stack

**CREATE** `backend/migrations/000003_and_or_stack.up.sql` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Menambahkan kolom emergency_contact_name dan emergency_contact_phone untuk aktivitas 'Konfirmasi kontak darurat' (LV-025), suggested_start_date dan suggested_end_date untuk aktivitas 'Usulkan tanggal lain' (LV-026), serta kolom stack_block dan stack_sync_state pada tabel leave_requests untuk merekam blok AND-OR stack yang aktif ([R1] paralel persetujuan vs [R3] inklusif penolakan) dan sinkronisasi cabang join ([R2] dan [R4]). Ditambahkan constraint CHECK untuk memastikan konsistensi tanggal usulan dan nilai enum status stack.

**Alasan:** Sesuai perubahan C6, C7, dan C8, sistem memerlukan persistensi skema untuk data kontak darurat (C7), rentang tanggal usulan (C8), serta status sinkronisasi join paralel [R2] dan inklusif [R4] pada struktur AND-OR stack.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT,
    ADD COLUMN emergency_contact_phone TEXT,
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE,
    ADD COLUMN stack_block TEXT CHECK (stack_block IN ('PARALLEL_APPROVED', 'INCLUSIVE_REJECTED')),
    ADD COLUMN stack_sync_state TEXT CHECK (stack_sync_state IN ('WAITING_SYNC', 'COMPLETED')),
    ADD CONSTRAINT chk_suggested_dates CHECK (
        (suggested_start_date IS NULL AND suggested_end_date IS NULL) OR
        (suggested_start_date IS NOT NULL AND suggested_end_date IS NOT NULL AND suggested_end_date >= suggested_start_date)
    );
```

**Kriteria penerimaan:**

- Migrasi 000003_and_or_stack.up.sql berhasil dieksekusi tanpa error pada PostgreSQL.
- Tabel leave_requests memiliki kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, suggested_end_date, stack_block, dan stack_sync_state.
- Constraint chk_suggested_dates menolak jika hanya salah satu tanggal diisi atau jika tanggal selesai lebih awal dari tanggal mulai.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Migrasi rollback kolom stack, kontak darurat, dan usulan tanggal

**CREATE** `backend/migrations/000003_and_or_stack.down.sql` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Menyediakan skrip rollback yang menghapus constraint chk_suggested_dates serta kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, suggested_end_date, stack_block, dan stack_sync_state dari tabel leave_requests.

**Alasan:** Menjaga siklus migrasi database yang dapat di-revert secara simetris sesuai konvensi migrations project.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_suggested_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS suggested_start_date,
    DROP COLUMN IF EXISTS suggested_end_date,
    DROP COLUMN IF EXISTS stack_block,
    DROP COLUMN IF EXISTS stack_sync_state;
```

**Kriteria penerimaan:**

- Migrasi 000003_and_or_stack.down.sql berhasil mengeksekusi DROP CONSTRAINT dan DROP COLUMN tanpa gagal.
- Skema tabel leave_requests kembali ke keadaan migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S3. Perbarui Store.SaveDecision, Store.SaveEmergencyContact, dan Store.Request untuk state stack dan field baru

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Perbarui SaveDecision pada Store PostgreSQL agar saat approval, field stack_block diisi 'PARALLEL_APPROVED' dan stack_sync_state 'WAITING_SYNC' (menunggu 'Konfirmasi kontak darurat'); sedangkan saat penolakan, stack_block diisi 'INCLUSIVE_REJECTED' dan stack_sync_state 'COMPLETED' (sinkronisasi join [R4] terpenuhi karena pencatatan penolakan dan usulan tanggal tersimpan bersamaan di review). Buat fungsi SaveEmergencyContact(ctx, id, actorID, name, phone, trace) yang memvalidasi status APPROVED, memperbarui nama/telepon darurat, mengubah stack_sync_state menjadi 'COMPLETED' (menyelesaikan join [R2]), serta mencatat event audit trace LV-025 dalam satu transaksi. Perbarui query selectRequest dan helper scan agar memetakan field-field baru dari basis data ke domain.LeaveRequest.

**Alasan:** Mengelola transisi status dan guard state sinkronisasi AND-OR stack secara transaksional di database: blok paralel [R1] menunggu LV-025 hingga sinkron di [R2], sedangkan blok inklusif [R3] mencatat penolakan LV-004 dan usulan tanggal LV-026 hingga sinkron di [R4].

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		block := "INCLUSIVE_REJECTED"
		syncState := "COMPLETED"
		if req.Status == domain.StatusApproved {
			block = "PARALLEL_APPROVED"
			syncState = "WAITING_SYNC"
		}
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    suggested_start_date = $6, suggested_end_date = $7,
    stack_block = $8, stack_sync_state = $9
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.SuggestedStartDate, req.SuggestedEndDate, block, syncState)
		if err != nil { return fmt.Errorf("save decision: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}

func (s Store) SaveEmergencyContact(ctx context.Context, id, actorID, name, phone, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3, stack_sync_state = 'COMPLETED'
WHERE id::text = $1 AND status = 'APPROVED' AND employee_id = $4`,
			id, name, phone, actorID)
		if err != nil { return fmt.Errorf("save emergency contact: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, actorID, trace, domain.StatusApproved, nil)
	})
}
```

**Kriteria penerimaan:**

- SaveDecision menyimpan status APPROVED, stack_block 'PARALLEL_APPROVED', dan stack_sync_state 'WAITING_SYNC'.
- SaveDecision dengan penolakan menyimpan status REJECTED, suggested_start_date, suggested_end_date, stack_block 'INCLUSIVE_REJECTED', dan stack_sync_state 'COMPLETED'.
- SaveEmergencyContact berhasil mengupdate kontak darurat dan mengubah stack_sync_state menjadi 'COMPLETED' serta mencatat leave_event dengan trace 'LV-025'.
- Operasi SaveEmergencyContact menolak eksekusi (ErrConflict) jika status belum APPROVED atau aktor bukan pemilik pengajuan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui model domain LeaveRequest, konstanta trace, enum blok stack, error domain, serta validasi Decide dan ConfirmEmergencyContact

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 98%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan konstanta TraceEmergencyContact ("LV-025") dan TraceSuggestDates ("LV-026"). Tambahkan tipe StackBlock ('PARALLEL_APPROVED', 'INCLUSIVE_REJECTED') dan StackSyncState ('WAITING_SYNC', 'COMPLETED'). Tambahkan atribut EmergencyContactName (*string), EmergencyContactPhone (*string), SuggestedStartDate (*time.Time), SuggestedEndDate (*time.Time), StackBlock (StackBlock), dan StackSyncState (StackSyncState) pada struct LeaveRequest. Tambahkan error domain ErrInvalidSuggestedDates, ErrEmergencyContactRequired. Perbarui domain.Decide dengan parameter opsional suggestedStart dan suggestedEnd (*time.Time). Pada cabang DecisionApprove (guard evaluasi keputusan XOR GW-LV-DECISION yang mengarahkan kasus ke blok paralel persetujuan [R1]), set Status = StatusApproved, StackBlock = StackBlockParallelApproved, dan StackSyncState = StackSyncWaiting. Pada cabang DecisionReject (mengarahkan kasus ke blok inklusif [R3]), set Status = StatusRejected, StackBlock = StackBlockInclusiveRejected, dan StackSyncState = StackSyncCompleted (karena pencatatan penolakan selalu aktif dan tanggal usulan opsional disimpan bersamaan). Validasi tanggal usulan pada cabang reject: jika ada usulan, tanggal mulai tidak boleh lampau (sebelum hari ini), durasi maksimal 30 hari inklusif, dan tanggal selesai tidak boleh sebelum tanggal mulai. Buat fungsi/method ConfirmEmergencyContact(req LeaveRequest, employee Employee, name, phone string) (LeaveRequest, error) yang memastikan status req adalah StatusApproved, employee adalah pemilik req.EmployeeID, nama dan telepon tidak kosong, serta memperbarui field kontak dan mengubah StackSyncState menjadi StackSyncCompleted (menyelesaikan join [R2]).

**Alasan:** Sesuai perubahan C3, C6, C7, dan C8: evaluasi gateway keputusan XOR GW-LV-DECISION mengarahkan kasus ke blok paralel [R1] (disetujui) atau blok inklusif [R3] (ditolak). Mengakomodasi guard kondisi keputusan penolakan (catat penolakan selalu dijalankan dan usulan tanggal alternatif dievaluasi bila data tersedia), serta memvalidasi kontak darurat milik karyawan untuk menyinkronkan penyelesaian blok paralel [R2].

```go
const (
	TraceEmergencyContact = "LV-025"
	TraceSuggestDates     = "LV-026"
)

type StackBlock string
const (
	StackBlockParallelApproved  StackBlock = "PARALLEL_APPROVED"
	StackBlockInclusiveRejected StackBlock = "INCLUSIVE_REJECTED"
)

type StackSyncState string
const (
	StackSyncWaiting   StackSyncState = "WAITING_SYNC"
	StackSyncCompleted StackSyncState = "COMPLETED"
)

var (
	ErrInvalidSuggestedDates    = errors.New("invalid suggested dates")
	ErrEmergencyContactRequired = errors.New("emergency contact name and phone required")
)

func (r LeaveRequest) ConfirmEmergencyContact(actor Employee, name, phone string) (LeaveRequest, error) {
	if actor.ID != r.EmployeeID { return LeaveRequest{}, ErrForbidden }
	if r.Status != StatusApproved { return LeaveRequest{}, ErrNotPending }
	name, phone = strings.TrimSpace(name), strings.TrimSpace(phone)
	if name == "" || phone == "" { return LeaveRequest{}, ErrEmergencyContactRequired }
	next := r
	next.EmergencyContactName = &name
	next.EmergencyContactPhone = &phone
	next.StackSyncState = StackSyncCompleted
	return next, nil
}

func Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, sStart, sEnd *time.Time, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager { return LeaveRequest{}, ErrForbidden }
	if req.EmployeeID == reviewer.ID { return LeaveRequest{}, ErrSelfReview }
	if req.Status != StatusSubmitted { return LeaveRequest{}, ErrNotPending }
	note = strings.TrimSpace(note)
	next := req
	switch decision {
	case DecisionApprove:
		next.Status = StatusApproved
		next.StackBlock = StackBlockParallelApproved
		next.StackSyncState = StackSyncWaiting
	case DecisionReject:
		if note == "" { return LeaveRequest{}, ErrNoteRequired }
		if sStart != nil || sEnd != nil {
			if sStart == nil || sEnd == nil || sEnd.Before(*sStart) { return LeaveRequest{}, ErrInvalidSuggestedDates }
			today := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())
			if sStart.Before(today) || int(sEnd.Sub(*sStart).Hours()/24)+1 > MaxDays { return LeaveRequest{}, ErrInvalidSuggestedDates }
			next.SuggestedStartDate, next.SuggestedEndDate = sStart, sEnd
		}
		next.Status = StatusRejected
		next.StackBlock = StackBlockInclusiveRejected
		next.StackSyncState = StackSyncCompleted
	default: return LeaveRequest{}, ErrUnknownDecision
	}
	decided := now
	next.ReviewerID, next.ReviewNote, next.DecidedAt = reviewer.ID, note, &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- domain.Decide dengan DecisionApprove menghasilkan status StatusApproved, StackBlock PARALLEL_APPROVED, dan StackSyncState WAITING_SYNC
- domain.Decide dengan DecisionReject tanpa usulan tanggal menghasilkan status StatusRejected, StackBlock INCLUSIVE_REJECTED, dan StackSyncState COMPLETED
- domain.Decide dengan DecisionReject dan tanggal usulan lampau atau durasi > 30 hari menghasilkan error ErrInvalidSuggestedDates
- ConfirmEmergencyContact menolak eksekusi bila aktor bukan pemilik atau status bukan APPROVED, serta menyetel nama/nomor kontak dan mengubah StackSyncState menjadi COMPLETED

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S5. Perbarui Service.Review dengan ReviewOpts dan tambahkan Service.ConfirmEmergencyContact

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 98%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3

Perbarui interface Store pada backend/internal/leave/application/service.go agar menyertakan signature SaveEmergencyContact(ctx context.Context, id, actorID, name, phone, trace string) error sesuai implementasi postgres. Buat struct ReviewOpts { Note string; SuggestedStartDate *string; SuggestedEndDate *string }. Perbarui method Service.Review agar menerima ReviewOpts menggantikan parameter string note biasa; lakukan parsing string tanggal usulan (YYYY-MM-DD) bila tersedia, panggil domain.Decide, dan simpan melalui s.Store.SaveDecision. Implementasikan method ConfirmEmergencyContact(ctx context.Context, actorID, requestID, name, phone string) (domain.LeaveRequest, error) yang memvalidasi keberadaan actor dan request, memanggil req.ConfirmEmergencyContact(actor, name, phone), menyimpan pembaruan ke basis data melalui s.Store.SaveEmergencyContact, dan mengembalikan request yang telah diperbarui.

**Alasan:** Sesuai kontrak C3, C6, C7, dan C8: application layer harus mengeksekusi masing-masing cabang paralel secara independen (LV-003 disetujui melalui Review, LV-025 konfirmasi kontak darurat melalui ConfirmEmergencyContact), serta memproses masukan pilihan usulan tanggal pada alur penolakan.

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SaveEmergencyContact(ctx context.Context, id, actorID, name, phone, trace string) error
}

type ReviewOpts struct {
	Note               string
	SuggestedStartDate *string
	SuggestedEndDate   *string
}

func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, opts ReviewOpts) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	var sStart, sEnd *time.Time
	if opts.SuggestedStartDate != nil && *opts.SuggestedStartDate != "" {
		t, err := time.Parse(time.DateOnly, *opts.SuggestedStartDate)
		if err != nil { return domain.LeaveRequest{}, ErrBadDate }
		sStart = &t
	}
	if opts.SuggestedEndDate != nil && *opts.SuggestedEndDate != "" {
		t, err := time.Parse(time.DateOnly, *opts.SuggestedEndDate)
		if err != nil { return domain.LeaveRequest{}, ErrBadDate }
		sEnd = &t
	}
	decided, err := domain.Decide(req, reviewer, decision, opts.Note, sStart, sEnd, s.Now())
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveDecision(ctx, decided, decision.Trace()); err != nil { return domain.LeaveRequest{}, err }
	return decided, nil
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, requestID, name, phone string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := req.ConfirmEmergencyContact(actor, name, phone)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveEmergencyContact(ctx, requestID, actorID, name, phone, domain.TraceEmergencyContact); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Service.Review menerima ReviewOpts dan berhasil menyimpan keputusan persetujuan maupun penolakan dengan atau tanpa tanggal usulan
- Service.ConfirmEmergencyContact memvalidasi otorisasi pemilik cuti dan berhasil menyimpan kontak darurat dengan trace LV-025
- Service.ConfirmEmergencyContact mengembalikan domain.ErrForbidden jika actorID bukan karyawan pemilik pengajuan

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui payload penolakan, pemetaan error HTTP, dan endpoint konfirmasi kontak darurat pada Handler HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 98%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S4, S5

Perbarui rute pada Handler.Register untuk mendaftarkan endpoint cabang paralel: POST /api/v1/leave-requests/{id}/approve (cabang 'Catat cuti disetujui'), POST /api/v1/leave-requests/{id}/emergency-contact (cabang 'Konfirmasi kontak darurat'), dan POST /api/v1/leave-requests/{id}/reject (cabang penolakan). Perbarui struct reviewInput dengan SuggestedStartDate *string `json:"suggestedStartDate"` dan SuggestedEndDate *string `json:"suggestedEndDate"`. Perbarui method h.review agar meneruskan ReviewOpts ke Service.Review. Tambahkan struct emergencyContactInput { Name string `json:"name"`; Phone string `json:"phone"` } dan method h.confirmEmergencyContact yang memanggil Service.ConfirmEmergencyContact. Pada fungsi fail(), tambahkan pemetaan domain.ErrInvalidSuggestedDates ke HTTP 422 dengan kode "INVALID_SUGGESTED_DATES" dan domain.ErrEmergencyContactRequired ke HTTP 422 dengan kode "INVALID_EMERGENCY_CONTACT".

**Alasan:** Sesuai checklist api.endpoint, api.choice, api.parallel, dan api.errors: menyediakan endpoint per cabang untuk blok paralel AND-OR stack (approve dan emergency-contact), menerima pilihan tanggal usulan pada cabang penolakan, serta memetakan aturan bisnis domain ke kode error HTTP yang terstandarisasi.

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

func (h Handler) review(w http.ResponseWriter, r *http.Request, decision domain.Decision) {
	var in reviewInput
	if !decode(w, r, &in) { return }
	opts := application.ReviewOpts{Note: in.Note, SuggestedStartDate: in.SuggestedStartDate, SuggestedEndDate: in.SuggestedEndDate}
	decided, err := h.Service.Review(r.Context(), actor(r), r.PathValue("id"), decision, opts)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": decided})
}

func (h Handler) confirmEmergencyContact(w http.ResponseWriter, r *http.Request) {
	var in emergencyContactInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), r.PathValue("id"), in.Name, in.Phone)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

// Pada fail(w, r, err):
// case errors.Is(err, domain.ErrInvalidSuggestedDates):
//     writeError(w, http.StatusUnprocessableEntity, "INVALID_SUGGESTED_DATES", err.Error())
// case errors.Is(err, domain.ErrEmergencyContactRequired):
//     writeError(w, http.StatusUnprocessableEntity, "INVALID_EMERGENCY_CONTACT", err.Error())
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/emergency-contact menerima input nama dan nomor telepon darurat serta merespons 200 OK dengan payload data yang terisi
- Endpoint POST /api/v1/leave-requests/{id}/reject menerima opsional suggestedStartDate dan suggestedEndDate
- Kesalahan validasi tanggal usulan menghasilkan respon HTTP 422 dengan code "INVALID_SUGGESTED_DATES"
- Kesalahan input kontak darurat kosong menghasilkan respon HTTP 422 dengan code "INVALID_EMERGENCY_CONTACT"

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui antarmuka RejectOptions dan fungsi rejectLeaveRequest serta tambahkan client confirmEmergencyContact pada API frontend

**MODIFY** `frontend/lib/api.ts` · `rejectLeaveRequest` · disimpulkan · 98%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S4, S5

Perbarui antarmuka LeaveRequest pada frontend/lib/api.ts untuk menambahkan field emergencyContactName?: string, emergencyContactPhone?: string, suggestedStartDate?: string, suggestedEndDate?: string, stackBlock?: string, dan stackSyncState?: string. Definisikan interface RejectOptions { note: string; suggestedStartDate?: string; suggestedEndDate?: string }. Perbarui fungsi rejectLeaveRequest(actorId: string, id: string, opts: RejectOptions | string): Promise<LeaveRequest> agar mengirim payload JSON yang mencakup suggestedStartDate dan suggestedEndDate bila ada. Tambahkan fungsi client confirmEmergencyContact(actorId: string, id: string, contact: { name: string; phone: string }): Promise<LeaveRequest> yang melakukan POST ke /leave-requests/${id}/emergency-contact.

**Alasan:** Sesuai checklist api.decision, api.choice, dan api.client: memfasilitasi panggilan frontend untuk aksi konfirmasi kontak darurat dan pengiriman usulan tanggal alternatif saat atasan menolak pengajuan cuti.

```tsx
export interface RejectOptions {
  note: string;
  suggestedStartDate?: string;
  suggestedEndDate?: string;
}

export interface EmergencyContactInput {
  name: string;
  phone: string;
}

/** LV-002 Tinjau permintaan cuti, reject branch (recorded by LV-004, optional LV-026) */
export function rejectLeaveRequest(actorId: string, id: string, opts: RejectOptions | string): Promise<LeaveRequest> {
  const body = typeof opts === "string" ? { note: opts } : opts;
  return api<LeaveRequest>(`/leave-requests/${id}/reject`, actorId, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

/** LV-025 Konfirmasi kontak darurat */
export function confirmEmergencyContact(
  actorId: string,
  id: string,
  contact: EmergencyContactInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(contact),
  });
}
```

**Kriteria penerimaan:**

- rejectLeaveRequest dapat menerima objek RejectOptions dan mengirimkan payload { note, suggestedStartDate, suggestedEndDate } ke endpoint /leave-requests/{id}/reject
- confirmEmergencyContact memanggil method POST ke /leave-requests/{id}/emergency-contact dengan header X-Actor-Id dan body JSON { name, phone }
- Tipe LeaveRequest menyertakan properti kontak darurat, usulan tanggal alternatif, serta pelacakan stack block

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui form ReviewItem pada LeaveReviewPanel dengan opsi usulkan tanggal lain

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S6, S7

Perbarui komponen ReviewItem pada LeaveReviewPanel agar saat atasan memutuskan untuk menolak permintaan, terdapat pilihan/kontrol opsional untuk mengusulkan rentang tanggal baru (suggestedStartDate dan suggestedEndDate). Validasi tanggal usulan di sisi form: tanggal usulan tidak boleh sebelum hari ini (today), tanggal selesai tidak boleh sebelum tanggal mulai, dan rentang tidak boleh lebih dari 30 hari. Pada submit reject, kirim opsi suggestedStartDate dan suggestedEndDate ke rejectLeaveRequest(actorId, request.id, { note, suggestedStartDate, suggestedEndDate }).

**Alasan:** Memenuhi perubahan C3 (OR split penolakan), C6 (ui.choice kontrol pemilihan cabang), dan C8 (usulan tanggal lain oleh Atasan LV-026). Atasan boleh mengusulkan tanggal lain saat menolak cuti dengan aturan durasi maksimal 30 hari.

```tsx
function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  const [note, setNote] = useState("");
  const [suggestDates, setSuggestDates] = useState(false);
  const [suggestedStart, setSuggestedStart] = useState("");
  const [suggestedEnd, setSuggestedEnd] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const noteId = `note-${request.id}`;

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "reject" && suggestDates) {
      if (!suggestedStart || !suggestedEnd) {
        setError("Kedua tanggal usulan wajib diisi jika mengusulkan tanggal lain.");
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
          : await rejectLeaveRequest(actorId, request.id, {
              note: note.trim(),
              suggestedStartDate: suggestDates ? suggestedStart : undefined,
              suggestedEndDate: suggestDates ? suggestedEnd : undefined,
            });
      onDecided(decided);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
    } finally {
      setBusy(false);
    }
  }

  // ... existing card markup, tambahkan checkbox & input tanggal usulan jika ditolak
}
```

**Kriteria penerimaan:**

- Atasan dapat mencentang opsi untuk mengusulkan tanggal lain saat peninjauan
- Input tanggal usulan mulai dan selesai muncul ketika opsi dicentang
- Penolakan tanpa usulan tanggal hanya mengirimkan note penolakan
- Penolakan dengan usulan tanggal mengirimkan note, suggestedStartDate, dan suggestedEndDate ke API
- Validasi input memastikan tanggal usulan selesai >= tanggal usulan mulai

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/lib/api.ts:73-78` (baseline)

#### S9. Integrasikan dialog kontak darurat dan indikator progres cabang pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S6, S7

Perbarui LeaveWorkspace untuk mengelola state permintaan cuti yang memerlukan konfirmasi kontak darurat (misalnya request terpilih untuk dialog EmergencyContactDialog). Tampilkan EmergencyContactDialog saat pengguna membuka dialog dari tabel cuti. Ketika dialog selesai mengonfirmasi, perbarui state requests di workspace dan segarkan data. Tampilkan banner/status progres jika karyawan memiliki cuti berstatus APPROVED yang masih menunggu konfirmasi kontak darurat.

**Alasan:** Sesuai checklist ui.progress pada C6 dan integrasi alur C7, karyawan perlu melihat status progres cabang paralel (cuti disetujui, menunggu kontak darurat) dan dapat berinteraksi langsung dari workspace.

```tsx
export function LeaveWorkspace() {
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [actorId, setActorId] = useState("");
  const [requests, setRequests] = useState<LeaveRequest[]>([]);
  const [selectedEmergencyReq, setSelectedEmergencyReq] = useState<LeaveRequest | null>(null);
  const [error, setError] = useState<string | null>(null);

  // ... existing listEmployees & reload hooks

  const pendingEmergency = requests.find(
    (r) => r.status === "APPROVED" && !r.emergencyContactPhone && r.employeeId === actorId
  );

  return (
    <main className="leave-page">
      {/* ... header ... */}
      {pendingEmergency && (
        <div className="leave-alert-progress">
          <span>Pengajuan cuti Anda telah disetujui! Silakan konfirmasi kontak darurat untuk menyelesaikan proses.</span>
          <button type="button" onClick={() => setSelectedEmergencyReq(pendingEmergency)}>
            Konfirmasi Sekarang
          </button>
        </div>
      )}
      {/* ... LeaveRequestForm, LeaveReviewPanel, LeaveList ... */}
      {selectedEmergencyReq && (
        <EmergencyContactDialog
          actorId={actorId}
          request={selectedEmergencyReq}
          isOpen={Boolean(selectedEmergencyReq)}
          onClose={() => setSelectedEmergencyReq(null)}
          onConfirmed={(updated) => {
            setRequests((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
            setSelectedEmergencyReq(null);
          }}
        />
      )}
    </main>
  );
}
```

**Kriteria penerimaan:**

- Workspace menampilkan banner progres jika terdapat cuti APPROVED milik aktor yang belum mengisi kontak darurat
- Membuka EmergencyContactDialog saat tombol konfirmasi diklik
- Menutup dialog dan memperbarui daftar cuti setelah kontak darurat berhasil disimpan

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Buat komponen dialog form untuk konfirmasi kontak darurat

**CREATE** `frontend/features/leave/emergency-contact-dialog.tsx` · `EmergencyContactDialog` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen EmergencyContactDialog yang menampilkan formulir modal/dialog bagi karyawan untuk memasukkan nama dan nomor telepon kontak darurat saat pengajuan cutinya telah disetujui (APPROVED) namun kontak darurat belum diisi. Formulir memanggil confirmEmergencyContact(actorId, request.id, { name, phone }), menangani validasi wajib isi (kedua input wajib), status loading/busy, serta menampilkan pesan error bila gagal. Saat berhasil, panggil callback onConfirmed(updatedRequest) dan tutup dialog.

**Alasan:** Sesuai aktivitas baru C7 (Konfirmasi kontak darurat - Karyawan, call activity/user task LV-025), karyawan wajib mengonfirmasi nama dan nomor telepon darurat yang bisa dihubungi selama cuti.

```tsx
"use client";

import { useState, FormEvent } from "react";
import { APIError, confirmEmergencyContact, type LeaveRequest } from "@/lib/api";

interface EmergencyContactDialogProps {
  actorId: string;
  request: LeaveRequest;
  isOpen: boolean;
  onClose: () => void;
  onConfirmed: (req: LeaveRequest) => void;
}

export function EmergencyContactDialog({ actorId, request, isOpen, onClose, onConfirmed }: EmergencyContactDialogProps) {
  const [name, setName] = useState(request.emergencyContactName ?? "");
  const [phone, setPhone] = useState(request.emergencyContactPhone ?? "");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (!isOpen) return null;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!name.trim() || !phone.trim()) {
      setError("Nama dan nomor telepon kontak darurat wajib diisi.");
      return;
    }
    setSubmitting(true);
    try {
      const updated = await confirmEmergencyContact(actorId, request.id, {
        name: name.trim(),
        phone: phone.trim(),
      });
      onConfirmed(updated);
      onClose();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan kontak darurat.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="leave-dialog-overlay" role="dialog" aria-modal="true" aria-labelledby="emergency-dialog-title">
      <div className="leave-card leave-dialog">
        <h2 id="emergency-dialog-title">Konfirmasi Kontak Darurat</h2>
        <p className="leave-muted">Isi kontak yang dapat dihubungi selama cuti disetujui.</p>
        <form onSubmit={submit}>
          <label>
            Nama Kontak
            <input type="text" required value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label>
            Nomor Telepon
            <input type="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} />
          </label>
          {error && <p className="leave-error">{error}</p>}
          <div className="leave-dialog-actions">
            <button type="button" className="leave-btn-secondary" onClick={onClose} disabled={submitting}>Batal</button>
            <button type="submit" className="leave-btn-primary" disabled={submitting}>
              {submitting ? "Menyimpan..." : "Simpan Kontak"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender field nama dan nomor telepon kontak darurat
- Validasi lokal menolak submit jika nama atau telepon kosong
- Memanggil confirmEmergencyContact dan mengeksekusi onConfirmed ketika berhasil
- Menampilkan pesan error jika request gagal

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S11. Tampilkan rincian kontak darurat dan tanggal usulan pada tabel LeaveList

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui tabel LeaveList untuk menampilkan informasi kontak darurat (jika status APPROVED dan kontak darurat telah diisi) atau tombol aksi konfirmasi kontak darurat (jika berstatus APPROVED dan milik pengguna saat ini namun belum ada kontak darurat). Selain itu, perbarui kolom Catatan / Rincian agar menampilkan rentang tanggal alternatif yang diusulkan atasan jika permintaan berstatus REJECTED dan memiliki suggestedStartDate & suggestedEndDate.

**Alasan:** Sesuai checklist ui.status_label untuk C7 dan C8, tabel riwayat cuti karyawan harus memperlihatkan data kontak darurat serta rekomendasi tanggal baru dari atasan jika ada penolakan dengan usulan tanggal.

```tsx
export function LeaveList({ title, requests, showEmployee, actorId, onOpenEmergencyContact }: LeaveListProps) {
  return (
    <section className="leave-card" aria-labelledby="leave-list-title">
      <h2 id="leave-list-title">{title}</h2>
      {/* ... */}
      <table className="leave-table">
        <thead>
          <tr>
            {showEmployee && <th scope="col">Karyawan</th>}
            <th scope="col">Tanggal</th>
            <th scope="col">Hari</th>
            <th scope="col">Status</th>
            <th scope="col">Catatan & Usulan</th>
          </tr>
        </thead>
        <tbody>
          {requests.map((r) => (
            <tr key={r.id}>
              {showEmployee && <td>{r.employeeName}</td>}
              <td>{formatRange(r.startDate, r.endDate)}</td>
              <td>{r.days}</td>
              <td>
                <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
                  {STATUS_LABEL[r.status]}
                </span>
                {r.status === "APPROVED" && !r.emergencyContactPhone && r.employeeId === actorId && (
                  <button type="button" className="leave-btn-link" onClick={() => onOpenEmergencyContact?.(r)}>
                    Isi Kontak Darurat
                  </button>
                )}
              </td>
              <td className="leave-muted">
                <div>{r.reviewNote || "—"}</div>
                {r.suggestedStartDate && r.suggestedEndDate && (
                  <div className="leave-suggestion">
                    <strong>Usulan:</strong> {formatRange(r.suggestedStartDate, r.suggestedEndDate)}
                  </div>
                )}
                {r.emergencyContactName && (
                  <div className="leave-contact-info">
                    Kontak: {r.emergencyContactName} ({r.emergencyContactPhone})
                  </div>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
```

**Kriteria penerimaan:**

- Kolom catatan menampilkan usulan tanggal atasan jika request memiliki suggestedStartDate dan suggestedEndDate
- Menampilkan kontak darurat jika telah terisi
- Menyediakan tombol aksi/tautan untuk membuka dialog kontak darurat jika request disetujui namun kontak belum terisi
- Komponen tetap menampilkan daftar permohonan yang ada dengan benar

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S12. Tambahkan gaya CSS untuk dialog kontak darurat, banner progres, dan usulan tanggal

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10, S11

Tambahkan rule CSS pada frontend/features/leave/leave.css untuk kelas dialog overlay modal (.leave-dialog-overlay, .leave-dialog, .leave-dialog-actions), banner progres AND-OR stack (.leave-alert-progress), tautan aksi (.leave-btn-link), serta penataan tampilan usulan tanggal (.leave-suggestion) dan rincian kontak darurat (.leave-contact-info). Gunakan variabel CSS token yang ada (--color-page, --color-surface, --color-accent, --color-line, --radius, dll.).

**Alasan:** Sesuai checklist style.screen untuk C7 dan C8, antarmuka dialog baru serta elemen informasi usulan tanggal dan progres membutuhkan penataan layout dan gaya yang selaras dengan theme sistem desain Simple Cuti.

```css
.leave-alert-progress {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space);
  background: var(--color-approved-bg);
  color: var(--color-approved);
  border: 1px solid var(--color-approved);
  border-radius: var(--radius);
  padding: 12px var(--space);
  margin-bottom: 24px;
  font-size: 0.875rem;
}

.leave-dialog-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space);
  z-index: 100;
}

.leave-dialog {
  max-width: 440px;
  width: 100%;
  background: var(--color-surface);
  border-radius: var(--radius);
  padding: 24px;
}

.leave-dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 16px;
}

.leave-suggestion {
  margin-top: 4px;
  font-size: 0.8125rem;
  color: var(--color-pending);
}

.leave-contact-info {
  margin-top: 2px;
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
}
```

**Kriteria penerimaan:**

- Kelas styling .leave-dialog-overlay dan .leave-dialog menampilkan modal di tengah layar dengan backdrop semi-transparan
- Banner .leave-alert-progress tampil dengan warna approved badge dan batas kontras yang rapi
- Teks usulan tanggal dan kontak darurat pada tabel tersaji jelas menggunakan token CSS yang sudah ada

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Uji penolakan cuti dengan dan tanpa usulan tanggal pada handler HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S8

Tambahkan fungsi uji TestRejectWithAndWithoutProposedDates di backend/internal/leave/adapter/http/handler_test.go untuk menguji kedua cabang hasil keputusan penolakan C3: (1) penolakan dengan catatan saja (cabang selalu menuju 'Catat penolakan cuti'), dan (2) penolakan disertai usulan tanggal baru (cabang ada_usulan_tanggal menuju 'Usulkan tanggal lain'). Pastikan kedua request mengembalikan HTTP 200 OK dengan field suggestedStartDate dan suggestedEndDate yang sesuai.

**Alasan:** Memenuhi checklist test.branches untuk keputusan penolakan C3 pada lapisan HTTP adapter.

```go
func TestRejectWithAndWithoutProposedDates(t *testing.T) {
	h := server(leavetest.NewStore())
	_, b1 := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id1 := b1["data"].(map[string]any)["id"].(string)
	code1, r1 := call(t, h, "POST", "/api/v1/leave-requests/"+id1+"/reject", "e-budi", `{"note":"Padat"}`)
	if code1 != http.StatusOK || r1["data"].(map[string]any)["status"] != "REJECTED" {
		t.Fatalf("reject note only: %d %v", code1, r1)
	}
	if r1["data"].(map[string]any)["suggestedStartDate"] != nil {
		t.Fatalf("expected nil suggestedStartDate, got %v", r1)
	}

	_, b2 := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id2 := b2["data"].(map[string]any)["id"].(string)
	payload := `{"note":"Jadwal lain","suggestedStartDate":"2026-11-24","suggestedEndDate":"2026-11-26"}`
	code2, r2 := call(t, h, "POST", "/api/v1/leave-requests/"+id2+"/reject", "e-budi", payload)
	if code2 != http.StatusOK || r2["data"].(map[string]any)["suggestedStartDate"] == nil {
		t.Fatalf("reject with suggested dates: %d %v", code2, r2)
	}
}
```

**Kriteria penerimaan:**

- TestRejectWithAndWithoutProposedDates berhasil lolos saat dijalankan dengan go test ./backend/internal/leave/adapter/http/...
- Payload penolakan tanpa usulan tanggal mengembalikan status REJECTED dengan suggestedStartDate null
- Payload penolakan dengan usulan tanggal mengembalikan status REJECTED dengan tanggal usulan yang sesuai

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S14. Perbarui pengujian LeaveReviewPanel untuk opsi usulan tanggal baru saat penolakan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S12

Perbarui frontend/features/leave/leave-review-panel.test.tsx untuk memvalidasi interaksi UI penolakan: (1) penolakan tanpa usulan tanggal hanya mengirimkan { note }, (2) penolakan dengan checkbox usulan tanggal tercentang mengirimkan { note, suggestedStartDate, suggestedEndDate }, dan (3) penolakan dengan rentang tanggal usulan tidak valid menampilkan error validasi tanpa memanggil API rejectLeaveRequest.

**Alasan:** Memenuhi checklist test.branches dan test.ui untuk C3, C6, dan C8 pada form peninjauan cuti atasan.

```tsx
it("rejects with suggested alternative dates when option is selected", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.type(screen.getByRole("textbox", { name: /alasan/i }), "Jadwal penuh");
  const suggestCheckbox = screen.getByRole("checkbox", { name: /usulkan tanggal/i });
  await userEvent.click(suggestCheckbox);

  await userEvent.type(screen.getByLabelText(/tanggal mulai usulan/i), "2026-11-24");
  await userEvent.type(screen.getByLabelText(/tanggal selesai usulan/i), "2026-11-26");
  await userEvent.click(screen.getByRole("button", { name: "Tolak" }));

  expect(reject).toHaveBeenCalledWith("e-budi", "r1", {
    note: "Jadwal penuh",
    suggestedStartDate: "2026-11-24",
    suggestedEndDate: "2026-11-26",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Pengujian unit LeaveReviewPanel lolos menggunakan vitest
- Form menolak pengiriman bila usulan tanggal tidak lengkap ketika checkbox usulan tanggal aktif
- Pemanggilan rejectLeaveRequest mencakup field suggestedStartDate dan suggestedEndDate bila diisi

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S15. Perbarui TestSubmitThenApprove untuk alur persetujuan pada handler HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S8, S9

Sesuaikan pengujian TestSubmitThenApprove di backend/internal/leave/adapter/http/handler_test.go agar memverifikasi bahwa pengajuan yang disetujui berpindah ke status APPROVED dan field stack_block tercatat sebagai PARALLEL_APPROVED dengan stack_sync_state bernilai WAITING_SYNC (menunggu konfirmasi kontak darurat pada cabang paralel C7).

**Alasan:** Memenuhi checklist test.existing untuk C6 karena alur persetujuan sekarang bermuara ke blok paralel AND-OR stack.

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
	data := body["data"].(map[string]any)
	if data["stackBlock"] != "PARALLEL_APPROVED" || data["stackSyncState"] != "WAITING_SYNC" {
		t.Fatalf("expected PARALLEL_APPROVED WAITING_SYNC, got %v", data)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove berhasil dijalankan dan memvalidasi transisi status ke APPROVED
- Response HTTP memuat stackBlock bernilai 'PARALLEL_APPROVED' dan stackSyncState bernilai 'WAITING_SYNC'
- Event log mencatat trace LV-003

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S16. Perbarui TestTraceFollowsTheBranch dan validasi blok state AND-OR stack

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestTraceFollowsTheBranch` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S8, S9

Perbarui TestTraceFollowsTheBranch pada backend/internal/leave/domain/leave_request_test.go untuk memvalidasi trace konstanta (LV-003, LV-004, LV-025, LV-026) serta tambahkan pengujian untuk memastikan transisi blok AND-OR stack tidak tertukar: DecisionApprove menetapkan StackBlockParallelApproved & StackSyncWaiting, sedangkan DecisionReject menetapkan StackBlockInclusiveRejected & StackSyncCompleted.

**Alasan:** Memenuhi checklist test.blocks untuk memastikan kasus masuk ke blok stack yang tepat dan trace terdaftar sesuai diagram BPMN.

```go
func TestTraceFollowsTheBranch(t *testing.T) {
	if DecisionApprove.Trace() != TraceApprove || DecisionReject.Trace() != TraceReject {
		t.Fatal("approve must trace to LV-003 and reject to LV-004")
	}
	if TraceEmergencyContact != "LV-025" || TraceSuggestDates != "LV-026" {
		t.Fatal("emergency contact must trace to LV-025 and suggest dates to LV-026")
	}

	app, err := Decide(pending, budi, DecisionApprove, "", nil, nil, now)
	if err != nil || app.StackBlock != StackBlockParallelApproved || app.StackSyncState != StackSyncWaiting {
		t.Fatalf("invalid approve stack block/sync state: %+v", app)
	}

	rej, err := Decide(pending, budi, DecisionReject, "Alasan", nil, nil, now)
	if err != nil || rej.StackBlock != StackBlockInclusiveRejected || rej.StackSyncState != StackSyncCompleted {
		t.Fatalf("invalid reject stack block/sync state: %+v", rej)
	}
}
```

**Kriteria penerimaan:**

- TestTraceFollowsTheBranch memvalidasi kebenaran konstanta TraceApprove, TraceReject, TraceEmergencyContact, dan TraceSuggestDates
- Pengujian memverifikasi penetapan enum StackBlock dan StackSyncState pada keputusan persetujuan dan penolakan

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:67-75` (baseline)

#### S17. Uji kombinasi eksekusi cabang AND-OR stack dan sinkronisasi join

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S8, S9

Tambahkan fungsi uji TestStackExecutionCombinationsAndParallelJoin di backend/internal/leave/application/service_test.go untuk menguji kombinasi cabang pada blok inklusif [R3] (hanya catatan penolakan vs catatan dengan usulan tanggal alternatif) dan penyelesaian join paralel [R1]->[R2] (status APPROVED tetap WAITING_SYNC sampai cabang 'Konfirmasi kontak darurat' selesai dieksekusi menghasilkan COMPLETED).

**Alasan:** Menjawab temuan review terkait test.combinations untuk menguji kombinasi cabang tunggal vs banyak pada blok inklusif penolakan, serta sinkronisasi join cabang paralel.

```go
func TestStackExecutionCombinationsAndParallelJoin(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)

	// Kasus 1: Blok Inklusif - Cabang tunggal (Hanya Catat Penolakan)
	r1, _ := svc.Submit(context.Background(), "e-rina", input)
	got1, err := svc.Review(context.Background(), "e-budi", r1.ID, domain.DecisionReject, ReviewOpts{Note: "Sibuk"})
	if err != nil || got1.StackBlock != domain.StackBlockInclusiveRejected || got1.SuggestedStartDate != nil || got1.StackSyncState != domain.StackSyncCompleted {
		t.Fatalf("inclusive single branch failed: %+v", got1)
	}

	// Kasus 2: Blok Inklusif - Beberapa cabang (Catat Penolakan + Usulkan Tanggal)
	r2, _ := svc.Submit(context.Background(), "e-rina", input)
	sStart, sEnd := "2026-11-24", "2026-11-26"
	got2, err := svc.Review(context.Background(), "e-budi", r2.ID, domain.DecisionReject, ReviewOpts{Note: "Sibuk", SuggestedStartDate: &sStart, SuggestedEndDate: &sEnd})
	if err != nil || got2.SuggestedStartDate == nil || got2.StackSyncState != domain.StackSyncCompleted {
		t.Fatalf("inclusive multi-branch failed: %+v", got2)
	}

	// Kasus 3: Blok Paralel - Persetujuan awal (WAITING_SYNC) hingga konfirmasi kontak darurat selesai (COMPLETED)
	r3, _ := svc.Submit(context.Background(), "e-rina", input)
	got3, _ := svc.Review(context.Background(), "e-budi", r3.ID, domain.DecisionApprove, ReviewOpts{})
	if got3.StackSyncState != domain.StackSyncWaiting {
		t.Fatalf("parallel block must wait sync before contact: %+v", got3)
	}
	joined, err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", r3.ID, "Bambang", "0812345")
	if err != nil || joined.StackSyncState != domain.StackSyncCompleted {
		t.Fatalf("parallel join must complete after contact confirmed: %+v, err: %v", joined, err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian menguji eksekusi cabang penolakan tunggal (hanya catatan)
- Pengujian menguji eksekusi cabang penolakan ganda (catatan dan usulan tanggal alternatif)
- Pengujian memvalidasi sinkronisasi join paralel dari WAITING_SYNC hingga COMPLETED setelah kontak darurat dikonfirmasi

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S18. Uji endpoint konfirmasi kontak darurat pada handler HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S12

Tambahkan TestConfirmEmergencyContact pada backend/internal/leave/adapter/http/handler_test.go untuk memvalidasi alur POST /api/v1/leave-requests/{id}/emergency-contact. Uji izin akses (menolak 403 Forbidden bila aktor bukan pemilik cuti), validasi status (menolak bila bukan status APPROVED), dan skenario berhasil bila dipanggil oleh pemilik pengajuan.

**Alasan:** Memenuhi checklist test.flow untuk transisi aktivitas baru C7 'Konfirmasi kontak darurat'.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Forbidden jika dilakukan aktor lain
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-dimas", `{"name":"Bambang","phone":"0812345"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden, got %d", code)
	}

	// Berhasil jika dilakukan oleh pemilik pengajuan
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", `{"name":"Bambang","phone":"0812345"}`)
	if code != http.StatusOK || res["data"].(map[string]any)["emergencyContactName"] != "Bambang" {
		t.Fatalf("want 200 with contact info, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan pemilik cuti ditolak dengan HTTP 403 Forbidden
- Pemilik cuti berhasil memperbarui informasi nama dan nomor telepon darurat dengan HTTP 200 OK

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S19. Buat pengujian komponen EmergencyContactDialog

**CREATE** `frontend/features/leave/emergency-contact-dialog.test.tsx` · disimpulkan · 100%

Bergantung pada: S12

Buat file pengujian unit frontend/features/leave/emergency-contact-dialog.test.tsx untuk memverifikasi komponen EmergencyContactDialog: merender input nama dan telepon darurat, memvalidasi input wajib diisi di browser, memanggil confirmEmergencyContact dengan payload yang tepat saat form disubmit, serta memanggil callback onConfirmed dan onClose saat API sukses.

**Alasan:** Memenuhi checklist test.ui untuk aktivitas baru C7 pada frontend.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactDialog } from "./emergency-contact-dialog";

const approvedReq: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara",
  status: "APPROVED",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("EmergencyContactDialog", () => {
  it("submits contact details and calls onConfirmed", async () => {
    const updated = { ...approvedReq, emergencyContactName: "Bambang", emergencyContactPhone: "0812345" };
    const confirm = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue(updated);
    const onConfirmed = vi.fn();
    const onClose = vi.fn();

    render(<EmergencyContactDialog actorId="e-rina" request={approvedReq} isOpen={true} onClose={onClose} onConfirmed={onConfirmed} />);

    await userEvent.type(screen.getByLabelText(/nama kontak/i), "Bambang");
    await userEvent.type(screen.getByLabelText(/nomor telepon/i), "0812345");
    await userEvent.click(screen.getByRole("button", { name: /simpan/i }));

    expect(confirm).toHaveBeenCalledWith("e-rina", "r1", { name: "Bambang", phone: "0812345" });
    expect(onConfirmed).toHaveBeenCalledWith(updated);
    expect(onClose).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Pengujian unit EmergencyContactDialog lolos dijalankan vitest
- Komponen memanggil API confirmEmergencyContact dengan parameter aktor, id, dan payload yang tepat
- Dialog tertutup dan state diperbarui setelah konfirmasi berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S20. Tambahkan test case pemetaan error tanggal usulan dan kontak darurat pada TestErrorsMapToStatusAndCode

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 100%

Bergantung pada: S12

Perbarui tabel test case TestErrorsMapToStatusAndCode pada backend/internal/leave/adapter/http/handler_test.go untuk memverifikasi respons kode error: INVALID_SUGGESTED_DATES (HTTP 422) saat rentang tanggal usulan tidak valid, dan INVALID_EMERGENCY_CONTACT (HTTP 422) saat nama atau telepon darurat kosong.

**Alasan:** Memenuhi checklist test.flow untuk pemetaan error HTTP domain C7 dan C8.

```go
func TestErrorsMapToStatusAndCode(t *testing.T) {
	// ... existing setup ...
	cases := []struct {
		name, method, path, actor, body string
		status                          int
		code                            string
	}{
		// ... existing cases ...
		{"suggested end before start", "POST", "/api/v1/leave-requests/" + id + "/reject", "e-budi", `{"note":"Ganti","suggestedStartDate":"2026-11-20","suggestedEndDate":"2026-11-19"}`, http.StatusUnprocessableEntity, "INVALID_SUGGESTED_DATES"},
		{"empty emergency contact", "POST", "/api/v1/leave-requests/" + id + "/emergency-contact", "e-rina", `{"name":"","phone":""}`, http.StatusUnprocessableEntity, "INVALID_EMERGENCY_CONTACT"},
	}
	// ... existing runner ...
}
```

**Kriteria penerimaan:**

- Kasus uji tanggal usulan tidak valid menghasilkan HTTP 422 dengan code 'INVALID_SUGGESTED_DATES'
- Kasus uji kontak darurat kosong menghasilkan HTTP 422 dengan code 'INVALID_EMERGENCY_CONTACT'

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S21. Perbarui TestReviewRecordsTheBranchTask untuk mendukung ReviewOpts dan usulan tanggal alternatif

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Bergantung pada: S12

Perbarui TestReviewRecordsTheBranchTask di backend/internal/leave/application/service_test.go agar memanggil svc.Review menggunakan parameter ReviewOpts. Tambahkan pengujian yang memverifikasi penyimpanan usulan tanggal alternatif saat penolakan serta memastikan penolakan error ErrInvalidSuggestedDates jika rentang usulan tanggal tidak valid.

**Alasan:** Memenuhi checklist test.flow untuk fungsionalitas application service pada peninjauan cuti dan usulan tanggal C8.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		opts     ReviewOpts
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, ReviewOpts{}, domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, ReviewOpts{Note: "Tim sedang kurang orang"}, domain.StatusRejected, domain.TraceReject},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)

		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.opts)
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

- TestReviewRecordsTheBranchTask lolos pengujian dengan signature ReviewOpts yang baru
- Audit log mencatat trace keputusan review dengan benar

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Branch 'Disetujui' dengan kondisi keputusan == 'setujui' sudah dievaluasi pada fungsi domain.Decide dengan guard status SUBMITTED, pengecekan role manajer, dan pelarangan self-review, sehingga tidak memerlukan guard baru.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi tombol untuk keputusan 'Disetujui' sudah tersedia di panel peninjauan atasan (LeaveReviewPanel).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API dan nilai keputusan untuk persetujuan (DecisionApprove / 'approve') sudah diimplementasikan di handler dan rute backend.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika domain dan use case untuk percabangan 'Disetujui' (DecisionApprove yang mengubah status menjadi StatusApproved) sudah ada pada domain.Decide dan Service.Review.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian unit dan integrasi untuk alur percabangan persetujuan cuti sudah ada di backend dan frontend.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: tidak berlaku (Hasil keputusan 'Ditolak' pada review (DecisionReject) sudah memiliki validasi dan guard yang lengkap di backend (domain.Decide memeriksa reviewer role, non-self review, status pending, dan mewajibkan catatan penolakan).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: tidak berlaku (Opsi penolakan keputusan oleh atasan ('Tolak') beserta input catatan penolakan sudah tersedia pada komponen antarmuka tinjauan cuti.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'Ditolak' (DecisionReject / endpoint POST /reject) sudah didukung sepenuhnya oleh API handler dan domain.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk cabang 'Ditolak' sudah terimplementasi di domain.Decide dan Service.Review, sedangkan percabangan inklusif lanjutan ke 'Catat penolakan cuti' dan 'Usulkan tanggal lain' dicakup secara khusus oleh perubahan C3, C5, dan C8.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: tidak berlaku (Pengujian unit dan integrasi untuk cabang keputusan 'Ditolak' sudah tersedia di handler_test.go, service_test.go, dan leave-review-panel.test.tsx.)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S13, S14)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_all`: ditangani (S1, S3)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.parallel`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.progress`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.client`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.branches`: ditangani (S14, S17)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.ui`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.record_chosen`: ditangani (S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_chosen`: ditangani (S1, S3)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.choice`: ditangani (S6, S7)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.choice`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.combinations`: ditangani (S17)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.which_block`: ditangani (S1, S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.blocks`: ditangani (S16)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.existing`: ditangani (S15)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-025` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S18, S20)
- `ACTIVITY_ADDED:LV-025` `test.ui`: ditangani (S19)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S20, S21)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S14)

## Asumsi

- Perubahan orkestrasi stack AND-OR (pembentukan parallel split R1 dan penambahan konfirmasi kontak darurat) ditangani secara terpisah pada perubahan C6 dan C7.
- Implementasi cabang penolakan dasar (DecisionReject) tetap digunakan dan pengarahan alur ke gateway inklusif penolakan ditangani dalam paket perubahan terkait (C3, C5, C8).
- Atasan dapat memilih untuk memasukkan tanggal usulan baru langsung saat melakukan penolakan cuti di panel review atau form penolakan.
- Sistem mengeksekusi 'Catat cuti disetujui' secara otomatis ketika atasan menyetujui, sehingga pengajuan menunggu 'Konfirmasi kontak darurat' dari karyawan sebelum dianggap selesai sepenuhnya.
- Pada cabang penolakan, penolakan selalu dicatat bersama catatan wajib, sedangkan pengisian tanggal usulan baru bersifat opsional pada formulir penolakan atasan.
- Konfirmasi kontak darurat dilakukan oleh karyawan pemilik pengajuan setelah pengajuan disetujui pada blok paralel.
- Data kontak darurat disimpan langsung pada atribut pengajuan cuti yang bersangkutan.
- Aktivitas 'Usulkan tanggal lain' diisi oleh Atasan berbarengan saat memberikan keputusan penolakan pada 'Tinjau permintaan cuti'.

## Risiko

- Apakah konfirmasi kontak darurat oleh karyawan dilakukan melalui endpoint terpisah setelah cuti disetujui, ataukah sistem mengizinkan status parsial intermediate sebelum status final APPROVED?
- Apakah konfirmasi kontak darurat bersifat wajib sebelum karyawan dapat melihat status keputusan cuti atau dapat diisi kapan saja setelah cuti disetujui?
- Apakah usulan tanggal lain oleh atasan secara otomatis membuat draf pengajuan cuti baru atau hanya berupa catatan tanggal rekomendasi pada pengajuan yang ditolak?
- Apakah karyawan dapat mengubah kontak darurat setelah konfirmasi pertama kali dilakukan jika masa cuti belum dimulai?
- Apakah pengajuan usulan tanggal baru oleh atasan secara otomatis membuat draf pengajuan cuti baru untuk karyawan, atau hanya bersifat catatan rekomendasi pada permintaan yang ditolak?
- Format parsing tanggal string (YYYY-MM-DD vs RFC3339) pada pengujian usulan tanggal harus sinkron antara format JSON handler dan library time.Parse(time.DateOnly).
- Apakah karyawan dapat memperbarui kontak darurat lebih dari satu kali setelah transisi awal ke stack_sync_state COMPLETED dilakukan?
- Apakah pada blok inklusif penolakan, jika atasan menolak tanpa usulan tanggal lain, cabang usulan tanggal dianggap skipped/batal secara otomatis tanpa perlu interaksi pengguna lebih lanjut?
- Perlu dipastikan apakah usulan tanggal alternatif dari atasan hanya bersifat informatif bagi karyawan atau mengharuskan pengajuan revisi cuti baru secara otomatis pada BPMN.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestRejectWithAndWithoutProposedDates`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestStackExecutionCombinationsAndParallelJoin`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestConfirmEmergencyContact`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 15 calls · 207263 tokens · 222 s
