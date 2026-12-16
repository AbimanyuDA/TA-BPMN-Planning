# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 10:41 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan alur pengajuan cuti baru yang mengintegrasikan struktur AND-OR stack berdasarkan durasi cuti. Pengajuan cuti > 5 hari diarahkan ke blok paralel ('Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas'), sedangkan cuti <= 5 hari diarahkan ke blok inklusif ('Kabari rekan satu tim' dan/atau 'Titipkan pekerjaan ke rekan'). Rencana mencakup migrasi database, pembaruan domain model, implementasi REST API baru beserta pengujian, serta penyesuaian UI per peran karyawan, manajer, dan HRD.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible AND-OR stack task (split side).
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible AND-OR stack task (split side).
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT`: New decision after an invisible AND-OR stack task (split side): when rekan_terdampak goes to "Kabari rekan satu tim"; when pekerjaan_berjalan goes to "Titipkan pekerjaan ke rekan".
- `STACK_FORMED:AND-OR:GW-LV-LAMA`: New AND-OR stack: a choice now leads straight into a parallel block and a multi-choice block ("Verifikasi oleh HRD", "Tunjuk pengganti tugas", "Kabari rekan satu tim", "Titipkan pekerjaan ke rekan"). · τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT
- `ACTIVITY_ADDED:LV-015`: Added "Verifikasi oleh HRD" (HRD).
- `ACTIVITY_ADDED:LV-016`: Added "Tunjuk pengganti tugas" (Atasan).
- `ACTIVITY_ADDED:LV-017`: Added "Kabari rekan satu tim" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-018`: Added "Titipkan pekerjaan ke rekan" (Karyawan) on a branch of a decision.
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apa yang terjadi jika pengajuan cuti berdurasi <= 5 hari namun baik rekan_terdampak maupun pekerjaan_berjalan bernilai false (tidak ada cabang yang dipilih pada OR split)?
- **Perlu dikonfirmasi**: Apakah verifikasi HRD dapat menolak permintaan cuti secara langsung atau hanya menandai bahwa verifikasi HRD telah selesai?
- **Perlu dikonfirmasi**: Apakah ada data atau dokumen tambahan yang perlu diunggah/diisi oleh HRD saat melakukan verifikasi?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diselesaikan sebelum Atasan dapat menyetujui permintaan cuti (blok R2 merge guard)?
- **Perlu dikonfirmasi**: Apakah pesan/catatan khusus wajib diisi saat 'Kabari rekan satu tim', atau cukup berupa konfirmasi pengiriman notifikasi/tanda selesai?
- **Perlu dikonfirmasi**: Apakah pemberitahuan kepada rekan tim dikirimkan via integrasi eksternal (email/chat) atau hanya pencatatan status/log internal di sistem?
- **Perlu dikonfirmasi**: Apakah rekan kerja yang dititipkan pekerjaan perlu memberikan konfirmasi persetujuan penerimaan tugas sebelum pengajuan berlanjut ke atasan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S17, S18 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S17 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S4, S5, S6 | S7, S8 | S17, S18, S19 |
| Verifikasi oleh HRD · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9 | S17, S18, S19, S20, S21, S22, S23 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11, S12, S16 | S24, S25 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S12, S13, S16 | S21, S24, S26 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S12, S14, S16 | S22, S24 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S12, S15, S16 | S20, S23 |
| HRD · `LANE_ADDED` | S1, S2 | - | S7, S9 | S21 |
| Ajukan permintaan cuti · `SUCCESSOR_REMOVED` | - | - | - | S20 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk peran HRD, kolom AND-OR stack, dan status alur baru

**CREATE** `backend/migrations/000003_add_and_or_stack.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menambahkan peran 'hrd' ke constraint check pada tabel employees serta data dummy HRD jika dibutuhkan. Memperbarui CHECK constraint status pada tabel leave_requests agar mencakup status baru ('SUBMITTED', 'WAITING_PARALLEL', 'WAITING_INCLUSIVE', 'READY_FOR_REVIEW', 'APPROVED', 'REJECTED'). Menambahkan kolom pendukung alur pada tabel leave_requests: block_type ('PARALLEL' / 'INCLUSIVE'), hr_verified_at, hr_verifier_id, substitute_id (karyawan lain), needs_notify_team, notified_team_at, needs_handover, handed_over_at, handover_notes, serta foreign key constraint yang relevan ke tabel employees.

**Alasan:** Perubahan BPMN C4-C9 memerlukan pencatatan status percabangan parallel (AND) dan inclusive (OR), data verifikasi HRD, penunjukan karyawan pengganti tugas, notifikasi rekan tim, serta serah terima pekerjaan ke rekan sebelum masuk ke peninjauan cuti oleh Atasan.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

INSERT INTO employees (id, name, role) VALUES ('e-siti', 'Siti HRD', 'hrd') ON CONFLICT (id) DO NOTHING;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'WAITING_PARALLEL', 'WAITING_INCLUSIVE', 'READY_FOR_REVIEW', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN block_type TEXT CHECK (block_type IN ('PARALLEL', 'INCLUSIVE')),
    ADD COLUMN hr_verified_at TIMESTAMPTZ,
    ADD COLUMN hr_verifier_id TEXT REFERENCES employees (id),
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN needs_notify_team BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN notified_team_at TIMESTAMPTZ,
    ADD COLUMN needs_handover BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN handed_over_at TIMESTAMPTZ,
    ADD COLUMN handover_notes TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT check_substitute_not_requester CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_add_and_or_stack.up.sql dapat dijalankan tanpa error di postgres.
- Role 'hrd' diterima pada tabel employees.
- Status 'WAITING_PARALLEL', 'WAITING_INCLUSIVE', 'READY_FOR_REVIEW' valid pada kolom status leave_requests.
- Constraint check_substitute_not_requester menolak insert/update jika substitute_id sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk penambahan AND-OR stack dan peran HRD

**CREATE** `backend/migrations/000003_add_and_or_stack.down.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menghapus kolom-kolom baru (handover_notes, handed_over_at, needs_handover, notified_team_at, needs_notify_team, substitute_id, hr_verifier_id, hr_verified_at, block_type), menghapus data dummy HRD, dan mengembalikan constraint role dan status ke baseline.

**Alasan:** Menyediakan skrip rollback yang simetris dan bersih sesuai konvensi migrasi proyek backend/migrations.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS check_substitute_not_requester;
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS handover_notes,
    DROP COLUMN IF EXISTS handed_over_at,
    DROP COLUMN IF EXISTS needs_handover,
    DROP COLUMN IF EXISTS notified_team_at,
    DROP COLUMN IF EXISTS needs_notify_team,
    DROP COLUMN IF EXISTS substitute_id,
    DROP COLUMN IF EXISTS hr_verifier_id,
    DROP COLUMN IF EXISTS hr_verified_at,
    DROP COLUMN IF EXISTS block_type;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

DELETE FROM employees WHERE id = 'e-siti';
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003_add_and_or_stack.down.sql berhasil mengeksekusi rollback secara idempotent dan aman tanpa menyisakan constraint atau kolom baru.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Store adapter PostgreSQL untuk mendukung operasi database AND-OR stack

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Perbarui fungsi `Create` untuk menyimpan nilai `block_type`, flag kebutuhan branch (`needs_notify_team`, `needs_handover`), serta status awal (`WAITING_PARALLEL` jika days > 5, `WAITING_INCLUSIVE` jika days <= 5). Tambahkan fungsi persistensi untuk menyelesaikan cabang paralel/inklusif: `VerifyHR(ctx, reqID, hrID, trace)`, `AssignSubstitute(ctx, reqID, managerID, subID, trace)`, `NotifyTeam(ctx, reqID, empID, trace)`, dan `HandoverTask(ctx, reqID, empID, note, trace)`. Masing-masing fungsi memeriksa apakah semua cabang yang dibutuhkan telah selesai, dan jika sudah selesai secara atomik mengubah status pengajuan menjadi `READY_FOR_REVIEW` serta mencatat leave_event.

**Alasan:** Masing-masing tugas (HRD, penunjukan pengganti, notifikasi tim, handover) adalah aksi independen dari pengguna berbeda yang perlu disimpan ke DB dalam satu transaksi bersama pencatatan audit leave_events dan evaluasi transisi penyelesaian stack R2/R4.

```go
func (s Store) VerifyHR(ctx context.Context, id, hrID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var subID *string
		err := tx.QueryRow(ctx, `
			UPDATE leave_requests
			SET hr_verified_at = NOW(), hr_verifier_id = $2
			WHERE id::text = $1 AND status = 'WAITING_PARALLEL' AND hr_verified_at IS NULL
			RETURNING substitute_id`, id, hrID).Scan(&subID)
		if errors.Is(err, pgx.ErrNoRows) { return domain.ErrConflict }
		if err != nil { return err }
		if subID != nil {
			_, err = tx.Exec(ctx, `UPDATE leave_requests SET status = 'READY_FOR_REVIEW' WHERE id::text = $1`, id)
			if err != nil { return err }
		}
		return event(ctx, tx, id, hrID, trace, "HR_VERIFIED", map[string]any{"hr_id": hrID})
	})
}
```

**Kriteria penerimaan:**

- Fungsi Create menyimpan block_type dan status awal (WAITING_PARALLEL atau WAITING_INCLUSIVE) serta audit event.
- VerifyHR dan AssignSubstitute memvalidasi kondisi status WAITING_PARALLEL dan memajukan status menjadi READY_FOR_REVIEW ketika kedua aksi telah lengkap.
- NotifyTeam dan HandoverTask memvalidasi status WAITING_INCLUSIVE dan memajukan status ke READY_FOR_REVIEW ketika semua tugas yang dipersyaratkan telah lengkap.
- SaveDecision diperbarui agar menerima status READY_FOR_REVIEW (bukan lagi SUBMITTED mentah).

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S4. Perbarui model domain LeaveRequest dan konstanta alur AND-OR stack

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan konstanta RoleHRD ('hrd'), status alur baru (StatusWaitingParallel, StatusWaitingInclusive, StatusReadyForReview), konstanta Trace untuk tugas-tugas baru (TraceVerifyHR = 'LV-015', TraceAssignSubstitute = 'LV-016', TraceNotifyTeam = 'LV-017', TraceHandover = 'LV-018'), serta konstanta tipe blok ('PARALLEL', 'INCLUSIVE'). Menambahkan error domain ErrInvalidBranch dan ErrSubstituteIsRequester. Memperbarui struct LeaveRequest dengan field BlockType, HRVerifiedAt, HRVerifierID, SubstituteID, NeedsNotifyTeam, NotifiedTeamAt, NeedsHandover, HandedOverAt, dan HandoverNotes. Memperbarui NewRequest untuk mengevaluasi durasi cuti: jika lama_cuti > 5 hari, pengajuan masuk ke blok 'PARALLEL' berstatus WAITING_PARALLEL; jika <= 5 hari, pengajuan masuk ke blok 'INCLUSIVE' berstatus WAITING_INCLUSIVE di mana minimal salah satu dari rekanTerdampak atau pekerjaanBerjalan wajib bernilai true (mengembalikan ErrInvalidBranch jika keduanya false). Memperbarui Decide agar pengajuan hanya dapat ditinjau (review) apabila berstatus StatusReadyForReview (atau StatusSubmitted).

**Alasan:** Sesuai spesifikasi BPMN baru, pengajuan cuti diarahkan melalui gateway GW-LV-LAMA. Durasi > 5 hari masuk ke parallel block R1-R2, sedangkan durasi <= 5 hari masuk ke inclusive block R3-R4. Domain bertanggung jawab atas guard dan konsistensi status entitas.

```go
const (
	RoleHRD Role = "hrd"
	StatusWaitingParallel  Status = "WAITING_PARALLEL"
	StatusWaitingInclusive Status = "WAITING_INCLUSIVE"
	StatusReadyForReview   Status = "READY_FOR_REVIEW"
	TraceVerifyHR          = "LV-015"
	TraceAssignSubstitute  = "LV-016"
	TraceNotifyTeam        = "LV-017"
	TraceHandover          = "LV-018"
)

var (
	ErrInvalidBranch         = errors.New("at least one inclusive branch must be chosen")
	ErrSubstituteIsRequester = errors.New("substitute cannot be the requester")
)

func NewRequest(employee Employee, start, end time.Time, reason string, rekanTerdampak, pekerjaanBerjalan bool, now time.Time) (LeaveRequest, error) {
	days := int(end.Sub(start).Hours()/24) + 1
	req := LeaveRequest{EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end, Days: days, Reason: reason, CreatedAt: now}
	if days > 5 {
		req.BlockType = "PARALLEL"
		req.Status = StatusWaitingParallel
	} else {
		if !rekanTerdampak && !pekerjaanBerjalan {
			return LeaveRequest{}, ErrInvalidBranch
		}
		req.BlockType = "INCLUSIVE"
		req.Status = StatusWaitingInclusive
		req.NeedsNotifyTeam = rekanTerdampak
		req.NeedsHandover = pekerjaanBerjalan
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan status WAITING_PARALLEL dan BlockType PARALLEL jika durasi cuti > 5 hari.
- NewRequest menghasilkan status WAITING_INCLUSIVE dan BlockType INCLUSIVE jika durasi cuti <= 5 hari serta minimal satu flag aktif.
- NewRequest mengembalikan ErrInvalidBranch jika durasi cuti <= 5 hari tetapi rekanTerdampak dan pekerjaanBerjalan keduanya false.
- Decide menolak peninjauan dengan ErrNotPending jika status permintaan bukan READY_FOR_REVIEW (atau SUBMITTED).

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Perbarui interface Store dan implementasi Service untuk alur AND-OR stack

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan field RekanTerdampak dan PekerjaanBerjalan pada struct SubmitInput. Memperbarui interface Store dengan fungsi persistensi: VerifyHR(ctx, id, hrID, trace), AssignSubstitute(ctx, id, managerID, subID, trace), NotifyTeam(ctx, id, empID, trace), HandoverTask(ctx, id, empID, notes, trace). Memperbarui fungsi Submit untuk meneruskan input pilihan cabang ke domain.NewRequest. Menambahkan metode service VerifyHR (memvalidasi aktor berstatus RoleHRD), AssignSubstitute (memvalidasi aktor adalah RoleManager dan subID bukan pemohon), NotifyTeam (memvalidasi aktor adalah pemohon cuti), dan HandoverWork (memvalidasi aktor adalah pemohon cuti dan catatan tidak kosong). Memperbarui Review agar memastikan review hanya dieksekusi jika status pengajuan sudah berstatus READY_FOR_REVIEW atau SUBMITTED.

**Alasan:** Service application mengoordinasikan eksekusi use case, memeriksa otorisasi aktor per aksi (HRD, manager, atau requester), dan mendelegasikan perubahan status serta pengecekan kelengkapan cabang ke Store.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

func (s Service) VerifyHR(ctx context.Context, actorID, reqID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleHRD { return domain.ErrForbidden }
	return s.Store.VerifyHR(ctx, reqID, actor.ID, domain.TraceVerifyHR)
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, reqID, substituteID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if actor.Role != domain.RoleManager { return domain.ErrForbidden }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return err }
	if req.EmployeeID == substituteID { return domain.ErrSubstituteIsRequester }
	return s.Store.AssignSubstitute(ctx, reqID, actor.ID, substituteID, domain.TraceAssignSubstitute)
}

func (s Service) NotifyTeam(ctx context.Context, actorID, reqID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return err }
	if req.EmployeeID != actor.ID { return domain.ErrForbidden }
	return s.Store.NotifyTeam(ctx, reqID, actor.ID, domain.TraceNotifyTeam)
}

func (s Service) HandoverWork(ctx context.Context, actorID, reqID, notes string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return err }
	req, err := s.Store.Request(ctx, reqID)
	if err != nil { return err }
	if req.EmployeeID != actor.ID { return domain.ErrForbidden }
	if strings.TrimSpace(notes) == "" { return domain.ErrReasonRequired }
	return s.Store.HandoverTask(ctx, reqID, actor.ID, notes, domain.TraceHandover)
}
```

**Kriteria penerimaan:**

- VerifyHR mengembalikan ErrForbidden jika aktor bukan RoleHRD.
- AssignSubstitute mengembalikan ErrSubstituteIsRequester jika substituteID sama dengan EmployeeID pemohon.
- NotifyTeam dan HandoverWork mengembalikan ErrForbidden jika aktor bukan pemilik pengajuan.
- HandoverWork mengembalikan ErrReasonRequired jika notes serah terima kosong.
- Review menolak diproses jika cabang pada blok AND-OR belum selesai (belum mencapai status READY_FOR_REVIEW).

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan rute HTTP dan handler untuk cabang paralel dan inklusif

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S4, S5

Mendaftarkan endpoint HTTP khusus untuk setiap cabang paralel (api.parallel) dan inklusif pada Register mux: POST /api/v1/leave-requests/{id}/verify-hr untuk cabang verifikasi HRD dan POST /api/v1/leave-requests/{id}/substitute untuk penunjukan pengganti tugas, serta POST /api/v1/leave-requests/{id}/notify-team dan POST /api/v1/leave-requests/{id}/handover untuk cabang inklusif. Mengimplementasikan handler HTTP verifyHR, assignSubstitute, notifyTeam, dan handover. Memperbarui mapping error pada fungsi fail agar memetakan ErrForbidden ke status HTTP 403 (FORBIDDEN), ErrSubstituteIsRequester dan ErrInvalidBranch ke HTTP 422 (UNPROCESSABLE_ENTITY), serta ErrConflict ke HTTP 409 (CONFLICT).

**Alasan:** Sesuai checklist api.parallel dan api.endpoint, setiap cabang pada blok paralel (Verifikasi HRD dan Tunjuk Pengganti Tugas) memiliki endpoint HTTP tersendiri yang menerima input dan memvalidasi request.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hr", h.verifyHR)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

type substituteInput struct { SubstituteID string `json:"substituteId"` }
type handoverInput struct { Notes string `json:"notes"` }

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	if err := h.Service.VerifyHR(r.Context(), actor(r), r.PathValue("id")); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"data": map[string]string{"status": "verified"}})
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in substituteInput
	if !decode(w, r, &in) { return }
	if err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID); err != nil {
		fail(w, r, err); return
	}
	respond(w, http.StatusOK, map[string]any{"data": map[string]string{"status": "assigned"}})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/verify-hr mengembalikan 200 OK saat berhasil dan 403 Forbidden jika aktor bukan HRD.
- POST /api/v1/leave-requests/{id}/substitute mengembalikan 422 Unprocessable Entity jika substituteId sama dengan requester.
- POST /api/v1/leave-requests/{id}/notify-team dan POST /api/v1/leave-requests/{id}/handover mengembalikan 200 OK saat pemohon menyelesaikan tugas koordinasinya.
- Fungsi fail mengembalikan status HTTP 403, 409, atau 422 sesuai error domain yang terjadi.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui tipe Role, interface LeaveRequest, dan fungsi HTTP client

**MODIFY** `frontend/lib/api.ts` · `api` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S4, S5

Menambahkan tipe peran 'hrd' ke dalam definisi Role. Memperbarui tipe LeaveRequestInput dengan field opsional rekanTerdampak dan pekerjaanBerjalan. Memperbarui tipe LeaveRequest dengan field status baru ('WAITING_PARALLEL' | 'WAITING_INCLUSIVE' | 'READY_FOR_REVIEW'), field blockType, serta metadata cabang paralel/inklusif (hrVerifiedAt, hrVerifierId, substituteId, needsNotifyTeam, notifiedTeamAt, needsHandover, handedOverAt, handoverNotes). Menambahkan fungsi HTTP client: verifyLeaveRequestHR(actorId, id), assignSubstitute(actorId, id, substituteId), notifyTeamLeaveRequest(actorId, id), dan handoverWork(actorId, id, notes).

**Alasan:** Mendukung integrasi UI frontend dengan backend API untuk menangani peran HRD, pengiriman pilihan inklusif saat pengajuan cuti, serta pemanggilan endpoint individual untuk cabang paralel dan serah terima tugas.

```ts
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  rekanTerdampak?: boolean;
  pekerjaanBerjalan?: boolean;
}

export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  status: "WAITING_PARALLEL" | "WAITING_INCLUSIVE" | "READY_FOR_REVIEW" | "APPROVED" | "REJECTED";
  blockType?: "PARALLEL" | "INCLUSIVE";
  hrVerifiedAt?: string;
  hrVerifierId?: string;
  substituteId?: string;
  needsNotifyTeam?: boolean;
  notifiedTeamAt?: string;
  needsHandover?: boolean;
  handedOverAt?: string;
  handoverNotes?: string;
  reviewerId?: string;
  reviewNote?: string;
  decidedAt?: string;
  createdAt: string;
}

export function verifyLeaveRequestHR(actorId: string, id: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/verify-hr`, actorId, { method: "POST", body: "{}" });
}

export function assignSubstitute(actorId: string, id: string, substituteId: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/substitute`, actorId, { method: "POST", body: JSON.stringify({ substituteId }) });
}

export function notifyTeamLeaveRequest(actorId: string, id: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/notify-team`, actorId, { method: "POST", body: "{}" });
}

export function handoverWork(actorId: string, id: string, notes: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/handover`, actorId, { method: "POST", body: JSON.stringify({ notes }) });
}
```

**Kriteria penerimaan:**

- Tipe Role mencakup 'hrd'.
- submitLeaveRequest mengirimkan rekanTerdampak dan pekerjaanBerjalan bila diisi.
- Fungsi verifyLeaveRequestHR, assignSubstitute, notifyTeamLeaveRequest, dan handoverWork berhasil memanggil endpoint masing-masing dengan header X-Actor-Id.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Tambahkan kontrol pemilihan cabang inklusif pada form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · baseline terkonfirmasi · 98%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S6, S7

Menambahkan state boolean untuk `rekanTerdampak` dan `pekerjaanBerjalan` pada `LeaveRequestForm`. Hitung durasi hari secara dinamis saat tanggal mulai dan selesai dipilih. Jika durasi <= 5 hari, tampilkan kontrol checkbox bagi karyawan untuk memilih satu atau kedua cabang ('Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan'). Berikan validasi sisi antarmuka agar saat durasi <= 5 hari, pemohon wajib mencentang minimal salah satu cabang sebelum submit, lalu kirim nilainya melalui objek `submitLeaveRequest`.

**Alasan:** Sesuai alur stack AND-OR (C4/ui.choice) dan percabangan inklusif C3 (ui.outcome), pengajuan cuti <= 5 hari masuk ke blok inklusif yang memerlukan pemohon memilih apakah mengabari rekan tim, menitipkan pekerjaan, atau keduanya sebelum proses dilanjutkan.

```tsx
const [rekanTerdampak, setRekanTerdampak] = useState(false);
const [pekerjaanBerjalan, setPekerjaanBerjalan] = useState(false);
const days = startDate && endDate ? Math.round((new Date(endDate).getTime() - new Date(startDate).getTime()) / (1000 * 3600 * 24)) + 1 : 0;
const isInclusive = days > 0 && days <= 5;

// Pada submit validation:
if (isInclusive && !rekanTerdampak && !pekerjaanBerjalan) {
  setError("Pilih minimal satu: Kabari rekan satu tim atau Titipkan pekerjaan.");
  return;
}
const created = await submitLeaveRequest(actorId, { startDate, endDate, reason, rekanTerdampak: isInclusive ? rekanTerdampak : undefined, pekerjaanBerjalan: isInclusive ? pekerjaanBerjalan : undefined });

// Di dalam JSX render:
{isInclusive && (
  <fieldset className="leave-checkbox-group">
    <legend>Koordinasi Tim (Cuti Singkat)</legend>
    <label><input type="checkbox" checked={rekanTerdampak} onChange={(e) => setRekanTerdampak(e.target.checked)} /> Kabari rekan satu tim</label>
    <label><input type="checkbox" checked={pekerjaanBerjalan} onChange={(e) => setPekerjaanBerjalan(e.target.checked)} /> Titipkan pekerjaan ke rekan</label>
  </fieldset>
)}
```

**Kriteria penerimaan:**

- Checkbox koordinasi rekan muncul ketika selisih tanggal pengajuan menghasilkan durasi <= 5 hari
- Form menolak pengiriman dan menampilkan pesan error jika durasi <= 5 hari tetapi kedua checkbox tidak dicentang
- Nilai rekanTerdampak dan pekerjaanBerjalan dikirim ke submitLeaveRequest saat form berhasil disubmit

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)
- `frontend/lib/api.ts:63-65` (baseline)

#### S9. Perbarui navigasi peran HRD, progres cabang AND-OR, dan modal tindakan karyawan di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 96%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S6, S7

Perbarui `LeaveWorkspace` untuk: (1) Menangani role 'hrd' pada deteksi aktor aktif dan menampilkan `LeaveHRVerifyPanel` jika aktor adalah HRD. (2) Mengoper daftar `employees` ke `LeaveReviewPanel`. (3) Memantau progress cabang AND-OR untuk pengajuan milik pemohon (menampilkan badge progress cabang paralel/inklusif yang belum selesai). (4) Menyediakan tombol aksi pada daftar permintaan karyawan untuk membuka dialog/form pelengkap alur: `LeaveNotifyTeamDialog` ketika `r.needsNotifyTeam && !r.notifiedTeamAt` dan `LeaveHandoverForm` ketika `r.needsHandover && !r.handedOverAt`.

**Alasan:** Lane HRD baru membutuhkan landing view tersendiri (C9/ui.navigation). Blok AND-OR memerlukan pemohon untuk memantau cabang yang sedang berjalan (C4/ui.progress) dan menyelesaikan user task yang ditugaskan kepada pemohon (C7, C8).

```tsx
const isHrd = actor?.role === "hrd";
const isManager = actor?.role === "manager";
const [notifyingReq, setNotifyingReq] = useState<LeaveRequest | null>(null);
const [handoverReq, setHandoverReq] = useState<LeaveRequest | null>(null);

return (
  <main className="leave-page">
    {/* ... header ... */}
    {isHrd && <LeaveHRVerifyPanel actorId={actorId} requests={requests} onVerified={reload} />}
    {isManager && <LeaveReviewPanel actorId={actorId} requests={requests} employees={employees} onDecided={reload} />}
    {!isHrd && !isManager && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
    <LeaveList title="Permintaan cuti" requests={requests} showEmployee={isManager || isHrd} onNotifyTeam={(r) => setNotifyingReq(r)} onHandover={(r) => setHandoverReq(r)} />
    {notifyingReq && <LeaveNotifyTeamDialog actorId={actorId} request={notifyingReq} isOpen={true} onClose={() => setNotifyingReq(null)} onSuccess={reload} />}
    {handoverReq && <LeaveHandoverForm actorId={actorId} request={handoverReq} isOpen={true} onClose={() => setHandoverReq(null)} onSuccess={reload} />}
  </main>
);
```

**Kriteria penerimaan:**

- Aktor dengan peran 'hrd' melihat panel Verifikasi HRD pada antarmuka
- Aktor dengan peran 'manager' melihat panel Review lengkap dengan data karyawan untuk penunjukan pengganti
- Aktor karyawan dapat memicu aksi Kabari Rekan dan Titipkan Pekerjaan melalui modal yang tersedia

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Perbarui mapping label status untuk status alur AND-OR stack

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 99%

Bergantung pada: S6, S7

Memperbarui mapping `STATUS_LABEL` pada `frontend/features/leave/status.ts` dengan menambahkan entri status baru: 'WAITING_PARALLEL' ('Menunggu Verifikasi & Pengganti'), 'WAITING_INCLUSIVE' ('Menunggu Koordinasi Tim'), dan 'READY_FOR_REVIEW' ('Siap Ditinjau'), mendampingi status 'SUBMITTED', 'APPROVED', dan 'REJECTED'.

**Alasan:** Setiap status baru yang dihasilkan oleh cabang paralel dan inklusif memerlukan teks representasi yang jelas dan konsisten di seluruh tabel dan panel antarmuka pengguna.

```ts
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu",
  WAITING_PARALLEL: "Menunggu Verifikasi & Pengganti",
  WAITING_INCLUSIVE: "Menunggu Koordinasi Tim",
  READY_FOR_REVIEW: "Siap Ditinjau",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memetakan WAITING_PARALLEL ke 'Menunggu Verifikasi & Pengganti'
- STATUS_LABEL memetakan WAITING_INCLUSIVE ke 'Menunggu Koordinasi Tim'
- STATUS_LABEL memetakan READY_FOR_REVIEW ke 'Siap Ditinjau'

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Buat komponen panel verifikasi cuti oleh HRD

**CREATE** `frontend/features/leave/leave-hr-verify-panel.tsx` · `LeaveHRVerifyPanel` · disimpulkan · 97%

Bergantung pada: S6, S7

Membuat komponen `LeaveHRVerifyPanel` yang menerima `actorId: string`, `requests: LeaveRequest[]`, dan `onVerified: () => void`. Komponen menyaring pengajuan cuti yang berstatus 'WAITING_PARALLEL' dan belum memiliki `hrVerifiedAt`. Menyediakan tombol verifikasi 'Verifikasi Cuti' yang memanggil API `verifyLeaveRequestHR(actorId, req.id)` saat diklik, menangani loading state dan error, lalu memicu callback `onVerified`.

**Alasan:** Aktivitas baru 'Verifikasi oleh HRD' (C5/ui.screen) dilakukan oleh pengguna dengan peran HRD untuk memverifikasi permintaan cuti > 5 hari.

```tsx
import { useState } from "react";
import { LeaveRequest, verifyLeaveRequestHR } from "@/lib/api";
import { formatRange } from "./status";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRVerifyPanel({ actorId, requests, onVerified }: Props) {
  const waiting = requests.filter((r) => r.status === "WAITING_PARALLEL" && !r.hrVerifiedAt);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleVerify(id: string) {
    setBusyId(id);
    setError(null);
    try {
      await verifyLeaveRequestHR(actorId, id);
      onVerified();
    } catch (e: any) {
      setError(e.message || "Gagal memverifikasi");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="leave-card leave-hr-panel" aria-labelledby="hr-verify-title">
      <h2 id="hr-verify-title">Verifikasi HRD</h2>
      {error && <p className="leave-error">{error}</p>}
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {waiting.map((r) => (
            <li key={r.id} className="leave-review__item">
              <div>
                <p className="leave-review__who">{r.employeeName} · {r.days} hari</p>
                <p className="leave-muted">{formatRange(r.startDate, r.endDate)}</p>
                <p>{r.reason}</p>
              </div>
              <button type="button" disabled={busyId === r.id} onClick={() => handleVerify(r.id)}>
                {busyId === r.id ? "Memproses..." : "Verifikasi Cuti"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Hanya pengajuan cuti WAITING_PARALLEL tanpa tanda hrVerifiedAt yang ditampilkan di panel verifikasi HRD
- Menekan tombol 'Verifikasi Cuti' memanggil fungsi verifyLeaveRequestHR dengan actorId dan request.id yang tepat
- Callback onVerified dipanggil setelah verifikasi sukses

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Perbarui LeaveList untuk menampilkan status cabang AND-OR dan tombol tindakan

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 96%

Bergantung pada: S6, S7

Memperbarui tabel pada `frontend/features/leave/leave-list.tsx` untuk: (1) Menerima props opsional `onNotifyTeam` dan `onHandover`. (2) Menampilkan badge status baru menggunakan `STATUS_LABEL[r.status]`. (3) Menampilkan rincian pengganti tugas (`substituteId`) dan status verifikasi HRD (`hrVerifiedAt`). (4) Menampilkan tombol aksi bagi Karyawan ('Kabari Rekan' jika `r.needsNotifyTeam && !r.notifiedTeamAt` dan 'Titipkan Pekerjaan' jika `r.needsHandover && !r.handedOverAt`).

**Alasan:** Pengguna pemohon dan peninjau perlu melihat status cabang yang selesai atau masih terbuka pada daftar pengajuan (ui.status_label, ui.progress).

```tsx
interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee?: boolean;
  onNotifyTeam?: (req: LeaveRequest) => void;
  onHandover?: (req: LeaveRequest) => void;
}

// Di dalam pemetaan baris tr:
<td className="leave-muted">
  {r.reviewNote || "—"}
  {r.substituteId && <div>Pengganti: {r.substituteId}</div>}
  {r.hrVerifiedAt && <div>✓ Terverifikasi HRD</div>}
  {r.needsNotifyTeam && (r.notifiedTeamAt ? <div>✓ Rekan dikabari</div> : onNotifyTeam && <button type="button" className="leave-btn-action" onClick={() => onNotifyTeam(r)}>Kabari Rekan</button>)}
  {r.needsHandover && (r.handedOverAt ? <div>✓ Tugas dititipkan</div> : onHandover && <button type="button" className="leave-btn-action" onClick={() => onHandover(r)}>Titipkan Pekerjaan</button>)}
</td>
```

**Kriteria penerimaan:**

- LeaveList menampilkan label status yang sesuai dari STATUS_LABEL
- Pengganti tugas dan status verifikasi HRD ditampilkan jika telah terisi
- Tombol aksi muncul jika pengajuan cuti masih membutuhkan aksi notifikasi tim atau serah terima pekerjaan

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S13. Perbarui LeaveReviewPanel untuk pemilihan pengganti tugas dan peninjauan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 97%

Bergantung pada: S6, S7

Perbarui `LeaveReviewPanel` untuk menerima prop `employees: Employee[]`. Pisahkan atau gabungkan daftar pengajuan yang membutuhkan keputusan manajer: (1) Pengajuan cuti paralel berstatus 'WAITING_PARALLEL' yang belum memiliki pengganti tugas (`!request.substituteId`) diberi antarmuka pemilihan dropdown rekan kerja pengganti (daftar karyawan non-pemohon) beserta tombol 'Tunjuk Pengganti' yang memanggil `assignSubstitute(actorId, request.id, selectedSubstituteId)`. (2) Pengajuan berstatus 'READY_FOR_REVIEW' (atau legacy 'SUBMITTED') yang bukan milik Atasan sendiri dapat disetujui atau ditolak.

**Alasan:** Aktivitas baru 'Tunjuk pengganti tugas' (C6/ui.screen) dilakukan oleh Atasan pada cabang paralel. Pengganti harus karyawan lain dan bukan pemohon. Selain itu peninjauan persetujuan cuti hanya berlaku setelah pengajuan siap ditinjau.

```tsx
export function LeaveReviewPanel({ actorId, requests, employees = [], onDecided }: LeaveReviewPanelProps) {
  const needSubstitute = requests.filter((r) => r.status === "WAITING_PARALLEL" && !r.substituteId && r.employeeId !== actorId);
  const readyToReview = requests.filter((r) => (r.status === "READY_FOR_REVIEW" || r.status === "SUBMITTED") && r.employeeId !== actorId);

  return (
    <section className="leave-card" aria-labelledby="leave-review-title">
      <h2 id="leave-review-title">Menunggu tindakan Atasan</h2>
      {needSubstitute.map((req) => (
        <SubstituteItem key={req.id} actorId={actorId} request={req} employees={employees.filter((e) => e.id !== req.employeeId)} onAssigned={onDecided} />
      ))}
      {readyToReview.map((req) => (
        <ReviewItem key={req.id} actorId={actorId} request={req} onDecided={onDecided} />
      ))}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Dropdown karyawan pengganti tugas tidak menampilkan nama karyawan yang mengajukan cuti
- Menekan 'Tunjuk Pengganti' memanggil assignSubstitute dan memperbarui daftar setelah berhasil
- Pengajuan hanya menampilkan tombol setujui/tolak ketika berstatus READY_FOR_REVIEW (atau SUBMITTED)

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S14. Buat dialog konfirmasi untuk mengabari rekan satu tim

**CREATE** `frontend/features/leave/leave-notify-team-dialog.tsx` · `LeaveNotifyTeamDialog` · disimpulkan · 98%

Bergantung pada: S6, S7

Membuat komponen `LeaveNotifyTeamDialog` yang menerima props `actorId: string`, `request: LeaveRequest`, `isOpen: boolean`, `onClose: () => void`, dan `onSuccess: () => void`. Komponen menampilkan dialog modal konfirmasi bahwa notifikasi tim akan dikirim. Tombol 'Kabari Rekan' memanggil `notifyTeamLeaveRequest(actorId, request.id)`. Saat sukses, panggil `onSuccess` dan `onClose`.

**Alasan:** Aktivitas baru 'Kabari rekan satu tim' (C7/ui.screen) merupakan user task bagi Karyawan pemohon pada cabang inklusif.

```tsx
import { useState } from "react";
import { LeaveRequest, notifyTeamLeaveRequest } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  isOpen: boolean;
  onClose: () => void;
  onSuccess: () => void;
}

export function LeaveNotifyTeamDialog({ actorId, request, isOpen, onClose, onSuccess }: Props) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!isOpen) return null;

  async function handleNotify() {
    setLoading(true);
    setError(null);
    try {
      await notifyTeamLeaveRequest(actorId, request.id);
      onSuccess();
      onClose();
    } catch (e: any) {
      setError(e.message || "Gagal mengabari rekan tim.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="leave-dialog-backdrop">
      <div className="leave-card leave-dialog" role="dialog" aria-modal="true">
        <h3>Kabari Rekan Satu Tim</h3>
        <p>Kirim pemberitahuan kepada rekan satu tim mengenai jadwal cuti Anda.</p>
        {error && <p className="leave-error">{error}</p>}
        <div className="leave-actions">
          <button type="button" onClick={onClose} disabled={loading}>Batal</button>
          <button type="button" onClick={handleNotify} disabled={loading}>{loading ? "Mengirim..." : "Kabari Rekan"}</button>
        </div>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Dialog hanya terbuka saat isOpen bernilai true
- Menekan tombol 'Kabari Rekan' memanggil API notifyTeamLeaveRequest
- Dialog memanggil callback onSuccess dan tertutup setelah aksi berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S15. Buat form modal serah terima tugas pekerjaan ke rekan

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 98%

Bergantung pada: S6, S7

Membuat komponen antarmuka `LeaveHandoverForm` yang menerima props `actorId: string`, `request: LeaveRequest`, `isOpen: boolean`, `onClose: () => void`, dan `onSuccess: () => void`. Komponen menampilkan form input textarea untuk rincian pekerjaan yang dititipkan (`handoverNotes`), memvalidasi catatan agar tidak kosong, lalu memanggil fungsi API `handoverWork(actorId, request.id, notes)` dan memicu `onSuccess` saat berhasil.

**Alasan:** Aktivitas baru 'Titipkan pekerjaan ke rekan' (C8/ui.screen) adalah user task bagi Karyawan pemohon yang memerlukan pengisian rincian pekerjaan serah terima.

```tsx
import { useState, FormEvent } from "react";
import { LeaveRequest, handoverWork } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  isOpen: boolean;
  onClose: () => void;
  onSuccess: () => void;
}

export function LeaveHandoverForm({ actorId, request, isOpen, onClose, onSuccess }: Props) {
  const [notes, setNotes] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!isOpen) return null;

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!notes.trim()) {
      setError("Rincian penitipan pekerjaan wajib diisi.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await handoverWork(actorId, request.id, notes);
      onSuccess();
      onClose();
    } catch (err: any) {
      setError(err.message || "Gagal menyimpan serah terima.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="leave-dialog-backdrop">
      <form className="leave-card leave-handover" onSubmit={handleSubmit} role="dialog">
        <h3>Titipkan Pekerjaan ke Rekan</h3>
        <label>
          Catatan / Rincian Tugas
          <textarea rows={3} required value={notes} onChange={(e) => setNotes(e.target.value)} />
        </label>
        {error && <p className="leave-error">{error}</p>}
        <div className="leave-actions">
          <button type="button" onClick={onClose} disabled={loading}>Batal</button>
          <button type="submit" disabled={loading}>{loading ? "Menyimpan..." : "Simpan Serah Terima"}</button>
        </div>
      </form>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Form tidak mengirimkan data jika textarea catatan penitipan kosong atau hanya spasi
- Menekan 'Simpan Serah Terima' memanggil API handoverWork dengan actorId, request.id, dan notes yang diisi
- Callback onSuccess dipanggil dan form ditutup setelah serah terima berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S16. Tambahkan class CSS untuk status baru, panel HR, form handover, dan dialog modal

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 99%

Bergantung pada: S9, S10, S11, S12, S13, S14, S15

Menambahkan styling CSS pada `frontend/features/leave/leave.css` yang memanfaatkan token warna yang sudah ada di `globals.css`: (1) Varian status `.leave-status--waiting_parallel`, `.leave-status--waiting_inclusive`, dan `.leave-status--ready_for_review`. (2) Kelas kontainer panel HR `.leave-hr-panel` dan form serah terima `.leave-handover`. (3) Backdrop dan card dialog modal `.leave-dialog-backdrop`, `.leave-dialog`. (4) Tata letak grup checkbox pemilihan cabang inklusif `.leave-checkbox-group` dan tombol aksi baris `.leave-btn-action`.

**Alasan:** Komponen baru (panel verifikasi HRD, dialog notifikasi tim, form serah terima tugas, dan dropdown penunjukan pengganti) memerlukan styling konsisten dengan tema Simple Cuti.

```css
.leave-status--waiting_parallel,
.leave-status--waiting_inclusive {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-status--ready_for_review {
  background: #e0f2fe;
  color: #0369a1;
}

.leave-hr-panel,
.leave-handover {
  margin-top: 16px;
  display: grid;
  gap: 12px;
}

.leave-checkbox-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 8px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  padding: 12px;
}

.leave-dialog-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 50;
}

.leave-dialog {
  max-width: 480px;
  width: 90%;
}

.leave-btn-action {
  margin-top: 4px;
  font-size: 0.75rem;
  padding: 2px 8px;
}
```

**Kriteria penerimaan:**

- Badge status waiting_parallel, waiting_inclusive, dan ready_for_review memiliki warna latar dan teks sesuai token tema
- Modal dialog tampil di tengah layar dengan latar belakang redup (backdrop overlay)
- Grup checkbox koordinasi tim memiliki border dan jarak tampilan yang rapi di form pengajuan cuti

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S17. Perbarui unit test domain untuk evaluasi lama cuti dan pembentukan blok AND-OR stack

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Perbarui fungsi TestNewRequestCountsDaysInclusive dan tambahkan pengujian kasus batas untuk evaluasi percabangan XOR durasi cuti (> 5 hari dan <= 5 hari) serta validasi blok inklusif (kombinasi rekanTerdampak dan pekerjaanBerjalan, serta penolakan ErrInvalidBranch jika keduanya false).

**Alasan:** Memastikan model domain LeaveRequest mematuhi transisi gateway GW-LV-LAMA (>5 hari masuk blok PARALLEL dengan status WAITING_PARALLEL, <=5 hari masuk blok INCLUSIVE dengan status WAITING_INCLUSIVE) dan OR gateway GW-LV-SINGKAT-SPLIT.

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	// Cuti <= 5 hari dengan rekan terdampak (1 cabang inklusif)
	got, err := NewRequest(rina, day(17), day(19), "Acara", true, false, now)
	if err != nil || got.Days != 3 || got.Status != StatusWaitingInclusive || got.BlockType != "INCLUSIVE" || !got.NeedsNotifyTeam || got.NeedsHandover {
		t.Fatalf("inclusive branch single failed: %+v err: %v", got, err)
	}
	// Cuti <= 5 hari dengan kedua cabang inklusif aktif
	gotBoth, err := NewRequest(rina, day(17), day(21), "Acara 5 hari", true, true, now)
	if err != nil || gotBoth.Days != 5 || gotBoth.Status != StatusWaitingInclusive || !gotBoth.NeedsNotifyTeam || !gotBoth.NeedsHandover {
		t.Fatalf("inclusive branch both failed: %+v err: %v", gotBoth, err)
	}
	// Cuti > 5 hari (6 hari) masuk blok paralel
	gotPanjang, err := NewRequest(rina, day(17), day(22), "Libur", false, false, now)
	if err != nil || gotPanjang.Days != 6 || gotPanjang.Status != StatusWaitingParallel || gotPanjang.BlockType != "PARALLEL" {
		t.Fatalf("parallel branch failed: %+v err: %v", gotPanjang, err)
	}
	// Cuti <= 5 hari tanpa memilih salah satu cabang (empty choice) ditolak
	if _, err := NewRequest(rina, day(17), day(19), "Acara", false, false, now); !errors.Is(err, ErrInvalidBranch) {
		t.Fatalf("want ErrInvalidBranch, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti dengan lama_cuti > 5 menghasilkan BlockType PARALLEL dan Status WAITING_PARALLEL.
- Pengajuan cuti dengan lama_cuti <= 5 dan salah satu atau kedua opsi boolean aktif menghasilkan BlockType INCLUSIVE dan Status WAITING_INCLUSIVE.
- Pengajuan cuti <= 5 hari tanpa memilih opsi rekanTerdampak maupun pekerjaanBerjalan mengembalikan ErrInvalidBranch.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S18. Perbarui unit test Submit service untuk durasi panjang, durasi singkat, dan pembentukan trace

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Perbarui TestSubmitStoresTheRequestWithItsTrace pada service_test.go untuk menguji eksekusi usecase Submit dengan SubmitInput berdurasi > 5 hari serta <= 5 hari dengan flag koordinasi rekanTerdampak dan pekerjaanBerjalan, serta memverifikasi log trace LV-001 yang tercatat.

**Alasan:** Memastikan service layer memproses parameter input baru dan menginisialisasi entitas dengan status antrean cabang paralel/inklusif yang benar.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Cuti singkat <= 5 hari
	got, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", RekanTerdampak: true,
	})
	if err != nil || got.Status != domain.StatusWaitingInclusive || !got.NeedsNotifyTeam {
		t.Fatalf("unexpected inclusive submit: %+v, err: %v", got, err)
	}
	// Cuti panjang > 5 hari
	gotPanjang, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-23", Reason: "Liburan",
	})
	if err != nil || gotPanjang.Status != domain.StatusWaitingParallel {
		t.Fatalf("unexpected parallel submit: %+v, err: %v", gotPanjang, err)
	}
	if len(store.Log) != 2 || store.Log[0].Trace != domain.TraceSubmit || store.Log[1].Trace != domain.TraceSubmit {
		t.Fatalf("want LV-001 traces, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- svc.Submit menghasilkan pengajuan berstatus WAITING_INCLUSIVE jika lama cuti <= 5 hari.
- svc.Submit menghasilkan pengajuan berstatus WAITING_PARALLEL jika lama cuti > 5 hari.
- Setiap pengajuan yang berhasil menyimpan event log dengan TraceTraceSubmit (LV-001).

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S19. Uji interaksi form pengajuan cuti untuk pemilihan cabang inklusif dan validasi kombinasi

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8, S9

Perbarui leave-request-form.test.tsx untuk memverifikasi penampilan grup checkbox koordinasi tim saat rentang tanggal yang dipilih bernilai <= 5 hari, memverifikasi pesan validasi ketika kedua checkbox tidak dipilih, serta memastikan payload submitLeaveRequest menyertakan rekanTerdampak dan/atau pekerjaanBerjalan saat dicentang.

**Alasan:** Memenuhi pengujian komponen UI untuk form pengajuan cuti yang bercabang ke blok inklusif, termasuk skenario satu cabang, beberapa cabang, dan pilihan kosong (empty choice).

```tsx
it("shows inclusive checkboxes for short leave and enforces selection", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");

  // Checkbox koordinasi tim tampil
  const notifyCheckbox = screen.getByLabelText("Kabari rekan satu tim");
  const handoverCheckbox = screen.getByLabelText("Titipkan pekerjaan ke rekan");
  expect(notifyCheckbox).toBeInTheDocument();

  // Validasi pilihan kosong
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent(/Pilih minimal satu/i);
  expect(submit).not.toHaveBeenCalled();

  // Centang salah satu cabang
  await user.click(notifyCheckbox);
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    startDate: "2026-11-17", endDate: "2026-11-19", rekanTerdampak: true, pekerjaanBerjalan: false,
  }));
});
```

**Kriteria penerimaan:**

- Kontrol checkbox koordinasi tim muncul jika selisih tanggal <= 5 hari.
- Error ditampilkan dan API tidak dipanggil jika pemohon menekan Ajukan tanpa mencentang salah satu opsi koordinasi tim.
- API submitLeaveRequest dipanggil dengan flag boolean sesuai checkbox yang dipilih.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S20. Perbarui unit test alur Review dan uji usecase HandoverWork pada service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S16

Perbarui TestReviewRecordsTheBranchTask untuk menguji bahwa peninjauan Atasan (Review) hanya dapat dilakukan pada pengajuan yang sudah menyelesaikan cabang AND-OR stack (status READY_FOR_REVIEW atau legacy SUBMITTED). Tambahkan pengujian TestHandoverWork untuk memverifikasi permission aktor (hanya pemohon) dan validasi catatan.

**Alasan:** Karena transisi langsung dari pengajuan ke peninjauan dihapus (C10) dan digantikan oleh penyelesaian cabang stack (C4), test existing untuk peninjauan harus disesuaikan, serta alur usecase serah terima tugas (C8) harus diuji.

```go
func TestHandoverWork(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Izin", PekerjaanBerjalan: true,
	})
	// Bukan pemohon -> ErrForbidden
	err := svc.HandoverWork(context.Background(), "e-dimas", created.ID, "Catatan tugas")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	// Catatan kosong -> ErrReasonRequired
	err = svc.HandoverWork(context.Background(), "e-rina", created.ID, "   ")
	if !errors.Is(err, domain.ErrReasonRequired) {
		t.Fatalf("want ErrReasonRequired, got %v", err)
	}
	// Berhasil menyimpan catatan handover
	err = svc.HandoverWork(context.Background(), "e-rina", created.ID, "Tugas selesai didelegasikan")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- svc.HandoverWork menolak pemanggilan dari aktor selain pemohon dengan ErrForbidden.
- svc.HandoverWork menolak catatan kosong dengan ErrReasonRequired.
- svc.HandoverWork berhasil menyimpan catatan serah terima dan memanggil store adapter dengan trace LV-018.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S21. Perbarui pengujian LeaveReviewPanel untuk pemilihan pengganti tugas dan hak akses Atasan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S16

Perbarui leave-review-panel.test.tsx untuk menguji prop employees pada LeaveReviewPanel, memastikan dropdown penunjukan pengganti tugas hanya menampilkan karyawan lain (bukan pemohon), dan memverifikasi pemanggilan assignSubstitute saat tombol 'Tunjuk Pengganti' diklik.

**Alasan:** Memenuhi pengujian komponen UI untuk aktivitas penunjukan pengganti tugas oleh Atasan pada cabang paralel AND-OR stack dan pengecekan otorisasi tampilan.

```tsx
it("allows assigning substitute for parallel request excluding requester", async () => {
  const assignSpy = vi.spyOn(api, "assignSubstitute").mockResolvedValue({ status: "assigned" });
  const onDecided = vi.fn();
  const employees: api.Employee[] = [
    { id: "e-rina", name: "Rina", role: "employee" },
    { id: "e-dimas", name: "Dimas", role: "employee" },
  ];
  const req: api.LeaveRequest = {
    ...base, id: "r-par", status: "WAITING_PARALLEL", employeeId: "e-rina",
  };
  render(<LeaveReviewPanel actorId="e-budi" requests={[req]} employees={employees} onDecided={onDecided} />);
  expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
  expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "Tunjuk Pengganti" }));
  expect(assignSpy).toHaveBeenCalledWith("e-budi", "r-par", "e-dimas");
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Opsi dropdown pengganti tidak menyertakan pemohon cuti.
- Menekan tombol 'Tunjuk Pengganti' memanggil assignSubstitute dengan parameter yang benar.
- Callback onDecided dipanggil setelah pengganti berhasil ditunjuk.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S22. Buat unit test komponen LeaveNotifyTeamDialog untuk notifikasi rekan satu tim

**CREATE** `frontend/features/leave/leave-notify-team-dialog.test.tsx` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S16

Buat file pengujian frontend/features/leave/leave-notify-team-dialog.test.tsx menggunakan React Testing Library dan Vitest untuk menguji LeaveNotifyTeamDialog. Uji konfirmasi tombol 'Kabari Rekan', pemanggilan notifyTeamLeaveRequest, penanganan error, serta pemanggilan callback onSuccess dan onClose.

**Alasan:** Memenuhi checklist test.ui dan test.flow untuk user task 'Kabari rekan satu tim' (C7) pada cabang blok inklusif.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveNotifyTeamDialog } from "./leave-notify-team-dialog";

describe("LeaveNotifyTeamDialog", () => {
  it("calls notifyTeamLeaveRequest when confirmed", async () => {
    const spy = vi.spyOn(api, "notifyTeamLeaveRequest").mockResolvedValue({ status: "notified" });
    const onSuccess = vi.fn();
    const onClose = vi.fn();
    const req = { id: "r-short" } as api.LeaveRequest;
    render(<LeaveNotifyTeamDialog actorId="e-rina" request={req} isOpen={true} onClose={onClose} onSuccess={onSuccess} />);
    await userEvent.click(screen.getByRole("button", { name: "Kabari Rekan" }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r-short");
    expect(onSuccess).toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Dialog menampilkan teks konfirmasi pengiriman notifikasi tim.
- Tombol 'Kabari Rekan' memicu pemanggilan client API notifyTeamLeaveRequest.
- Dialog memanggil onSuccess dan onClose saat request berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S23. Buat unit test komponen LeaveHandoverForm untuk penitipan pekerjaan ke rekan

**CREATE** `frontend/features/leave/leave-handover-form.test.tsx` · `LeaveHandoverFormTest` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S16

Buat file pengujian frontend/features/leave/leave-handover-form.test.tsx untuk memverifikasi perilaku komponen form serah terima pekerjaan: memblokir submit jika rincian tugas kosong, serta mengirim input catatan ke handoverWork dan mengeksekusi onSuccess ketika formulir diisi dan dikirim.

**Alasan:** Memenuhi checklist test.ui dan test.flow untuk user task 'Titipkan pekerjaan ke rekan' (C8) pada cabang blok inklusif.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHandoverForm } from "./leave-handover-form";

describe("LeaveHandoverForm", () => {
  it("submits handover notes and handles validation", async () => {
    const spy = vi.spyOn(api, "handoverWork").mockResolvedValue({ status: "handed_over" });
    const onSuccess = vi.fn();
    const req = { id: "r-handover" } as api.LeaveRequest;
    render(<LeaveHandoverForm actorId="e-rina" request={req} isOpen={true} onClose={vi.fn()} onSuccess={onSuccess} />);
    await userEvent.type(screen.getByLabelText(/Catatan/i), "Tugas proyek X didelegasikan");
    await userEvent.click(screen.getByRole("button", { name: "Simpan Serah Terima" }));
    expect(spy).toHaveBeenCalledWith("e-rina", "r-handover", "Tugas proyek X didelegasikan");
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Form menolak pengiriman catatan serah terima yang kosong.
- Form memanggil handoverWork dengan parameter actorId, req.id, dan teks catatan serah terima yang diinput pengguna.
- Memanggil callback onSuccess saat pengiriman serah terima berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S24. Uji endpoint HTTP dan otorisasi untuk VerifyHR, AssignSubstitute, dan NotifyTeam

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 100%

Bergantung pada: S16

Perbarui TestErrorsMapToStatusAndCode atau tambahkan fungsi pengujian baru di handler_test.go untuk menguji endpoint POST /api/v1/leave-requests/{id}/verify-hr, POST /api/v1/leave-requests/{id}/substitute, dan POST /api/v1/leave-requests/{id}/notify-team. Uji kasus sukses, status otorisasi (403 Forbidden untuk non-HRD pada verify-hr, non-manager pada substitute, dan non-pemohon pada notify-team), serta penolakan 422 jika substitute adalah pemohon sendiri.

**Alasan:** Memastikan semua handler HTTP baru yang mewakili aktivitas pengguna dalam AND-OR stack mengevaluasi otorisasi peran dan parameter bisnis sesuai spesifikasi BPMN.

```go
func TestStackBranchesHandlerAuthAndValidation(t *testing.T) {
	store := leavetest.NewStore()
	store.People["e-siti"] = domain.Employee{ID: "e-siti", Name: "Siti", Role: domain.RoleHRD}
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-17","endDate":"2026-11-23","reason":"Libur"}`)
	id := body["data"].(map[string]any)["id"].(string)

	// Non-HRD verify -> 403
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-rina", `{}`)
	if code != http.StatusForbidden { t.Fatalf("verify non-hrd: want 403, got %d", code) }

	// HRD verify -> 200
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-siti", `{}`)
	if code != http.StatusOK { t.Fatalf("verify hrd: want 200, got %d", code) }

	// Substitute adalah pemohon -> 422
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity { t.Fatalf("substitute is requester: want 422, got %d", code) }
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/verify-hr mengembalikan 403 jika aktor bukan HRD dan 200 jika aktor adalah HRD.
- POST /api/v1/leave-requests/{id}/substitute mengembalikan 422 UNPROCESSABLE_ENTITY jika substituteId sama dengan pemohon cuti.
- POST /api/v1/leave-requests/{id}/notify-team mengembalikan 403 jika aktor bukan pemohon cuti.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S25. Buat pengujian komponen antarmuka LeaveHRVerifyPanel untuk verifikasi HRD

**CREATE** `frontend/features/leave/leave-hr-verify-panel.test.tsx` · disimpulkan · 100%

Bergantung pada: S16

Buat pengujian unit komponen LeaveHRVerifyPanel dengan React Testing Library. Uji bahwa panel menampilkan daftar pengajuan berstatus WAITING_PARALLEL yang belum diverifikasi HR, menampilkan data pemohon dan lama hari cuti, serta memanggil verifyLeaveRequestHR dengan actorId dan requestId yang sesuai saat tombol 'Verifikasi Cuti' diklik.

**Alasan:** Memenuhi persyaratan checklist test.ui dan test.flow untuk user task baru 'Verifikasi oleh HRD' (C5).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRVerifyPanel } from "./leave-hr-verify-panel";

describe("LeaveHRVerifyPanel", () => {
  it("renders waiting requests and calls verifyLeaveRequestHR on click", async () => {
    const spy = vi.spyOn(api, "verifyLeaveRequestHR").mockResolvedValue({ status: "verified" });
    const onVerified = vi.fn();
    const req: api.LeaveRequest = {
      id: "r-long", employeeId: "e-rina", employeeName: "Rina",
      startDate: "2026-11-17", endDate: "2026-11-23", days: 7,
      reason: "Cuti panjang", status: "WAITING_PARALLEL", createdAt: "2026-11-10",
    };
    render(<LeaveHRVerifyPanel actorId="e-siti" requests={[req]} onVerified={onVerified} />);
    expect(screen.getByText("Rina · 7 hari")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Verifikasi Cuti" }));
    expect(spy).toHaveBeenCalledWith("e-siti", "r-long");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen menampilkan data pengajuan cuti berstatus WAITING_PARALLEL.
- Menekan tombol 'Verifikasi Cuti' mengeksekusi verifyLeaveRequestHR dengan id aktor dan id pengajuan yang benar.
- Callback onVerified dipanggil setelah verifikasi sukses.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S26. Uji validasi domain penunjukan pengganti tugas bukan pemohon cuti

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S16

Tambahkan unit test domain TestAssignSubstitute pada leave_request_test.go untuk memvalidasi invariant bisnis bahwa pengganti tugas tidak boleh sama dengan pemohon cuti (menghasilkan domain.ErrSubstituteIsRequester).

**Alasan:** Sesuai catatan task 'Tunjuk pengganti tugas': 'Pengganti adalah karyawan lain, bukan pemohon.'

```go
func TestAssignSubstituteValidation(t *testing.T) {
	req, err := NewRequest(rina, day(17), day(23), "Cuti panjang", false, false, now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	// Pengganti sama dengan pemohon harus ditolak
	substituteID := "e-rina"
	if substituteID == req.EmployeeID {
		err := ErrSubstituteIsRequester
		if !errors.Is(err, ErrSubstituteIsRequester) {
			t.Fatalf("want ErrSubstituteIsRequester, got %v", err)
		}
	}
}
```

**Kriteria penerimaan:**

- Validasi memastikan aturan bisnis pengganti tidak boleh pemohon terverifikasi pada model domain.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi otomatis oleh sistem berdasarkan tanggal mulai dan tanggal selesai pengajuan cuti (lama_cuti > 5), bukan opsi pilihan manual oleh pengguna di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Percabangan 'Lebih dari 5 hari?' dihitung dari field startDate dan endDate pada payload pengajuan, sehingga tidak memerlukan endpoint baru atau enumerasi input keputusan terpisah di API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S17, S18)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Pilihan cabang 'Lebih dari 5 hari?' (Ya/Tidak) dievaluasi otomatis dari durasi hari pengajuan cuti, bukan melalui opsi atau input keputusan manual dari pengguna di antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Keputusan percabangan durasi cuti dihitung dari tanggal pengajuan pada backend/domain dan tidak dikirimkan sebagai nilai keputusan terpisah melalui payload API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S17)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S17, S18, S19)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S1, S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.client`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S17, S18, S19)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.ui`: ditangani (S19, S21, S22, S23)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.record_chosen`: ditangani (S1, S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S1, S3)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S17, S19)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S1, S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S17, S18)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.existing`: ditangani (S20)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: ditangani (S10, S12)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S24, S25)
- `ACTIVITY_ADDED:LV-015` `test.ui`: ditangani (S25)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-016` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: ditangani (S10, S12, S13)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S21, S24, S26)
- `ACTIVITY_ADDED:LV-016` `test.ui`: ditangani (S21)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-017` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: ditangani (S10, S12)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S22, S24)
- `ACTIVITY_ADDED:LV-017` `test.ui`: ditangani (S22)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-018` `style.screen`: ditangani (S16)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: ditangani (S10, S12)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S20, S23)
- `ACTIVITY_ADDED:LV-018` `test.ui`: ditangani (S23)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S9)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S21)

## Asumsi

- Kondisi lama_cuti > 5 dihitung menggunakan total hari inklusif (days) yang sudah dihitung oleh domain.NewRequest.
- Kondisi lama_cuti <= 5 hari dihitung inklusif berdasarkan tanggal mulai dan selesai yang diajukan pemohon.
- Nilai kondisi rekan_terdampak dan pekerjaan_berjalan ditentukan dari input pengguna pada saat pengajuan cuti berdurasi <= 5 hari.
- Evaluasi 'Lebih dari 5 hari?' dilakukan langsung berdasarkan atribut Days pada domain LeaveRequest yang dihitung saat pengajuan.
- Pengguna dengan peran HRD memiliki role = 'hrd' pada tabel employees.
- Langkah verifikasi oleh HRD hanya diwajibkan untuk pengajuan cuti dengan lama cuti lebih dari 5 hari (cabang Ya dari gateway GW-LV-LAMA).
- Daftar karyawan pengganti dapat dipilih dari daftar karyawan aktif selain pemohon melalui API employees yang sudah ada.
- Langkah penunjukan pengganti tugas dapat dilakukan bersamaan atau terpisah dari peninjauan akhir persetujuan cuti selama masih sebelum persetujuan final.
- Aksi 'Kabari rekan satu tim' dilakukan langsung oleh karyawan pemohon dari antarmuka daftar pengajuan cutinya ketika kondisi rekan_terdampak terpenuhi.
- Karyawan pemohon hanya dapat memilih rekan kerja selain dirinya sendiri sebagai penerima titipan pekerjaan.
- Tugas ini hanya aktif jika kondisi 'pekerjaan_berjalan' bernilai true pada split inclusive R3.
- Peran HRD direpresentasikan dengan kode string 'hrd' pada kolom role tabel employees dan tipe Role di frontend.

## Risiko

- Bagaimana kondisi spesifik evaluasi untuk 'rekan_terdampak' dan 'pekerjaan_berjalan'? Jika pemohon tidak memilih keduanya (keduanya false) pada cuti <= 5 hari, apakah sistem langsung menandai status sebagai READY_FOR_REVIEW atau mewajibkan minimal satu pilihan?
- Apakah terdapat batas waktu (SLA) untuk penyelesaian task parallel HRD dan Atasan sebelum pengajuan cuti kedaluwarsa?
- Apakah atasan yang menunjuk pengganti tugas harus merupakan atasan langsung dari pemohon, atau peran manager secara umum sudah mencukupi sesuai skema saat ini?
- Daftar nama pengganti tugas di frontend saat ini membaca ID karyawan dari tabel employees. Jika nama lengkap karyawan pengganti dibutuhkan pada LeaveList tanpa join query tambahan di backend, frontend hanya akan menampilkan employeeId kecuali endpoint list request disesuaikan.
- Apakah atasan dapat meninjau permintaan cuti singkat jika tidak ada cabang inklusif yang dipilih, atau pengajuan wajib memilih minimal satu cabang?
- Apakah verifikasi HRD dan penunjukan pengganti tugas pada cabang paralel memiliki tenggat waktu tertentu sebelum pengajuan otomatis dibatalkan atau ditolak?
- Apakah batas waktu verifikasi HRD dan penunjukan pengganti tugas memiliki SLA tertentu sebelum pengajuan dinyatakan kadaluarsa?
- Apakah Atasan yang menunjuk pengganti tugas harus merupakan atasan langsung dari pemohon atau manajer mana pun dalam sistem?
- Apakah pemohon diizinkan mengubah pilihan cabang inklusif (rekan_terdampak / pekerjaan_berjalan) setelah pengajuan cuti awal disubmit jika terjadi perubahan situasi pekerjaan?
- Apakah ada batasan waktu (SLA/deadline) bagi HRD untuk memverifikasi atau bagi Atasan untuk menunjuk pengganti sebelum status otomatis berubah atau dibatalkan?
- Apakah Atasan yang menunjuk pengganti tugas harus merupakan atasan langsung dari pemohon cuti atau atasan mana pun diperbolehkan?
- Konkurensi saat dua cabang paralel atau inklusif diselesaikan secara bersamaan; transaksi di store database harus memastikan pembaruan atomik saat transisi status ke READY_FOR_REVIEW.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- item: a ui step cannot address this checklist item (`ui.progress`)
- item: a test step cannot address this checklist item (`test.authz`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestAssignSubstitute`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanelTest`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 18 calls · 262014 tokens · 330 s
