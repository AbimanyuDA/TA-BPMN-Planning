# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:52 UTC

## Ringkasan

Rencana perubahan ini menambahkan cabang cuti mendadak menggunakan blok paralel (XOR-AND stack) setelah pengajuan cuti. Jika tanggal mulai kurang dari 3 hari dari pengajuan, sistem menyetel status ke AWAITING_EMERGENCY_DETAILS dan mewajibkan pemohon mengisi alasan mendadak serta menunjuk rekan cadangan sebelum permintaan beralih ke status SUBMITTED untuk ditinjau oleh atasan. Rencana mencakup migrasi database, model domain, layer usecase, endpoint HTTP, antarmuka UI, serta unit test di backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible XOR-AND stack task (split side).
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Tulis alasan cuti mendadak", "Tunjuk rekan cadangan"). · τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Item checklist 'ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT state.guard' tercatat belum tertangani oleh langkah mana pun dalam rencana. Walaupun fungsi domain IsMendadak disebutkan pada langkah S5, aturan guard transisi status domain secara eksplisit harus dipetakan dan dikonfigurasi ke dalam checklist implementasi layer state.
- **Belum ada langkahnya**: Guard for the new outcome (untuk: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible XOR-AND stack task (split side).)
- **Perlu dikonfirmasi**: Apakah alasan cuti mendadak langsung digabungkan pada formulir pengajuan awal saat tanggal terdeteksi kurang dari 3 hari, ataukah mutlak harus disimpan sebagai tindakan terpisah setelah pengajuan dibuat?
- **Perlu dikonfirmasi**: Apakah atasan tetap dapat melihat draf pengajuan cuti sebelum alasan mendadak dan rekan cadangan selesai dilengkapi?
- **Perlu dikonfirmasi**: Apakah penunjukan rekan cadangan memerlukan konfirmasi/persetujuan dari rekan yang ditunjuk sebelum permohonan dapat ditinjau oleh atasan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | S15 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | S16, S17 |
| Tulis alasan cuti mendadak · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S9 | S18, S19, S20 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S10, S11, S14 | S21, S22 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S12, S13, S14 | S23, S24 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema database untuk mendukung cabang cuti mendadak dan blok paralel

**CREATE** `backend/migrations/000003_emergency_leave_parallel.up.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Tambahkan file migrasi up baru 000003_emergency_leave_parallel.up.sql. Hapus constraint CHECK leave_requests_status_check sebelumnya pada tabel leave_requests dan pasang CHECK baru yang mengizinkan 'AWAITING_EMERGENCY_DETAILS', 'SUBMITTED', 'APPROVED', dan 'REJECTED'. Tambahkan kolom urgent_reason bertipe TEXT (dengan validasi panjang maksimal 300 karakter) dan kolom backup_employee_id TEXT yang merujuk foreign key ke employees(id).

**Alasan:** Sesuai perubahan C3, C4, dan C5 serta checklist db.schema dan state.sync_all, migrasi baru diperlukan untuk menampung status penantian paralel dan data dari dua cabang paralel (alasan mendadak dan rekan cadangan) tanpa mengubah migrasi lama.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('AWAITING_EMERGENCY_DETAILS', 'SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT CHECK (urgent_reason IS NULL OR char_length(urgent_reason) BETWEEN 1 AND 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id);
```

**Kriteria penerimaan:**

- Migrasi 000003_emergency_leave_parallel.up.sql berjalan sukses tanpa error.
- Kolom status menerima nilai 'AWAITING_EMERGENCY_DETAILS'.
- Kolom urgent_reason menolak string lebih dari 300 karakter.
- Kolom backup_employee_id memiliki foreign key constraint ke tabel employees.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat skrip rollback migrasi cabang cuti mendadak dan blok paralel

**CREATE** `backend/migrations/000003_emergency_leave_parallel.down.sql` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Buat file migrasi down 000003_emergency_leave_parallel.down.sql yang menjatuhkan kolom backup_employee_id dan urgent_reason, serta mengembalikan constraint leave_requests_status_check hanya pada ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Menjaga konsistensi migrasi skema database agar dapat di-rollback dengan aman sesuai konvensi project.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;

ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi dan mengembalikan skema tabel leave_requests ke kondisi migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui adapter store Postgres untuk penyimpanan data paralel dan sinkronisasi status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Perbarui implementasi store.go: (1) Perbarui method Create agar jika status request adalah StatusAwaitingEmergencyDetails, tetap tersimpan dengan benar; (2) Implementasikan SetUrgentReason(ctx, id, actorID, reason) yang mengupdate urgent_reason pada status 'AWAITING_EMERGENCY_DETAILS', dan jika backup_employee_id sudah tidak NULL maka otomatis memajukan status ke 'SUBMITTED' (sinkronisasi join R2), sekaligus mencatat trace LV-023 ke leave_events dalam satu transaksi; (3) Implementasikan AssignBackup(ctx, id, actorID, backupID) yang mengupdate backup_employee_id pada status 'AWAITING_EMERGENCY_DETAILS', dan jika urgent_reason sudah terisi maka otomatis memajukan status ke 'SUBMITTED', sekaligus mencatat trace LV-024 ke leave_events dalam satu transaksi.

**Alasan:** Sesuai keputusan analis C3, C4, dan C5 serta checklist db.schema, state.sync_all, dan state.transition, pembaruan data cabang paralel harus tersimpan secara persisten bersama event audit dan melakukan evaluasi sinkronisasi penyelesaian blok paralel XOR-AND stack.

```go
func (s Store) SetUrgentReason(ctx context.Context, id, actorID, reason string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var backupID *string
		err := tx.QueryRow(ctx, `
UPDATE leave_requests
SET urgent_reason = $2,
    status = CASE WHEN backup_employee_id IS NOT NULL THEN 'SUBMITTED' ELSE status END
WHERE id::text = $1 AND status = 'AWAITING_EMERGENCY_DETAILS'
RETURNING backup_employee_id`, id, reason).Scan(&backupID)
		if err != nil {
			return fmt.Errorf("set urgent reason: %w", err)
		}
		newStatus := domain.StatusAwaitingEmergencyDetails
		if backupID != nil {
			newStatus = domain.StatusSubmitted
		}
		return event(ctx, tx, id, actorID, domain.TraceUrgentReason, newStatus, nil)
	})
}

func (s Store) AssignBackup(ctx context.Context, id, actorID, backupID string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var reason *string
		err := tx.QueryRow(ctx, `
UPDATE leave_requests
SET backup_employee_id = $2,
    status = CASE WHEN urgent_reason IS NOT NULL AND urgent_reason <> '' THEN 'SUBMITTED' ELSE status END
WHERE id::text = $1 AND status = 'AWAITING_EMERGENCY_DETAILS'
RETURNING urgent_reason`, id, backupID).Scan(&reason)
		if err != nil {
			return fmt.Errorf("assign backup: %w", err)
		}
		newStatus := domain.StatusAwaitingEmergencyDetails
		if reason != nil && *reason != "" {
			newStatus = domain.StatusSubmitted
		}
		return event(ctx, tx, id, actorID, domain.TraceBackup, newStatus, nil)
	})
}
```

**Kriteria penerimaan:**

- SetUrgentReason mengupdate kolom urgent_reason dan mencatat event dengan trace 'LV-023'.
- AssignBackup mengupdate kolom backup_employee_id dan mencatat event dengan trace 'LV-024'.
- Jika kedua cabang paralel telah terisi, status otomatis berubah menjadi 'SUBMITTED'.
- Aksi gagal dan mengembalikan error jika status pengajuan bukan 'AWAITING_EMERGENCY_DETAILS'.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Definisikan status, error, dan struktur data domain untuk cabang cuti mendadak

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3

Perbarui leave_request.go untuk mendeklarasikan status baru StatusAwaitingEmergencyDetails = 'AWAITING_EMERGENCY_DETAILS', trace audit TraceUrgentReason = 'LV-023' dan TraceBackup = 'LV-024', error domain ErrBackupIsRequester, ErrUrgentReasonRequired, dan ErrUrgentReasonTooLong, serta tambahkan field UrgentReason dan BackupEmployeeID pada entitas LeaveRequest.

**Alasan:** Sesuai keputusan analis C4 dan C5 serta checklist state.transition, domain model harus memiliki representasi status penantian paralel dan error guard transisi untuk kelengkapan blok paralel.

```go
const (
	StatusAwaitingEmergencyDetails Status = "AWAITING_EMERGENCY_DETAILS"
	StatusSubmitted                Status = "SUBMITTED"
	StatusApproved                 Status = "APPROVED"
	StatusRejected                 Status = "REJECTED"

	TraceSubmit       = "LV-001"
	TraceUrgentReason = "LV-023"
	TraceBackup       = "LV-024"
	TraceApprove      = "LV-003"
	TraceReject       = "LV-004"
)

var (
	ErrBackupIsRequester    = errors.New("backup employee cannot be the requester")
	ErrUrgentReasonRequired = errors.New("urgent reason is required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason exceeds 300 characters")
)

type LeaveRequest struct {
	ID               string
	EmployeeID       string
	EmployeeName     string
	StartDate        time.Time
	EndDate          time.Time
	Days             int
	Reason           string
	UrgentReason     string
	BackupEmployeeID string
	Status           Status
	ReviewerID       *string
	ReviewNote       string
	CreatedAt        time.Time
	DecidedAt        *time.Time
}
```

**Kriteria penerimaan:**

- Konstanta StatusAwaitingEmergencyDetails bernilai 'AWAITING_EMERGENCY_DETAILS'.
- Struct LeaveRequest memuat field UrgentReason dan BackupEmployeeID.
- Error domain didefinisikan dengan jelas.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Perbarui pembuatan permintaan cuti dan validasi cabang cuti mendadak

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S4

Perbarui fungsi NewRequest untuk memeriksa kondisi cuti mendadak menggunakan domain.IsMendadak(start, now). Jika bernilai true, set status awal menjadi StatusAwaitingEmergencyDetails; jika false (cabang 'Tidak'), set status ke StatusSubmitted. Tambahkan juga method AssignBackup(employee Employee, backup Employee) untuk validasi bahwa rekan cadangan bukan diri sendiri dan pemohon adalah pemilik request, serta ValidateUrgentReason(reason string) error untuk memastikan alasan mendadak tidak kosong dan maksimal 300 karakter.

**Alasan:** Sesuai keputusan analis C1, C2, C3, C4, dan C5 serta model BPMN: pengajuan cuti mendadak memerlukan alur blok paralel sebelum masuk ke peninjauan. Guard IsMendadak menentukan status awal, dan bisnis mensyaratkan rekan cadangan tidak boleh diri sendiri serta alasan mendadak maksimal 300 karakter.

```go
func NewRequest(employee Employee, start, end time.Time, reason string, now time.Time) (LeaveRequest, error) {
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
	status := StatusSubmitted
	if IsMendadak(start, now) {
		status = StatusAwaitingEmergencyDetails
	}
	return LeaveRequest{
		EmployeeID:   employee.ID,
		EmployeeName: employee.Name,
		StartDate:    start,
		EndDate:      end,
		Days:         days,
		Reason:       reason,
		Status:       status,
		CreatedAt:    now,
	}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan status AWAITING_EMERGENCY_DETAILS jika selisih waktu mulai dan now < 72 jam.
- NewRequest menghasilkan status SUBMITTED jika selisih waktu mulai dan now >= 72 jam.
- Validasi tanggal mulai, selesai, dan panjang alasan umum tetap berjalan seperti semula.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S6. Tambahkan method usecase untuk cabang paralel dan perbarui interface Store

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S4

Perbarui interface Store pada layer application dengan method SetUrgentReason(ctx context.Context, id, actorID, reason string) error dan AssignBackup(ctx context.Context, id, actorID, backupID string) error. Tambahkan method ProvideUrgentReason dan AssignBackup pada struct Service untuk memvalidasi actor (harus pemohon pemilik request), validasi input (alasan tidak boleh kosong & maksimal 300 karakter; rekan cadangan tidak boleh diri sendiri), dan memanggil Store. Pastikan Review menolak permohonan yang belum berada dalam status SUBMITTED (menolak AWAITING_EMERGENCY_DETAILS).

**Alasan:** Menangani aktivitas C4 (Tulis alasan cuti mendadak) dan C5 (Tunjuk rekan cadangan), serta menjamin usecase.after_block di mana peninjauan oleh atasan hanya diperbolehkan jika kedua cabang paralel telah selesai (mencapai status SUBMITTED).

```go
type Store interface {
	Employee(ctx context.Context, id string) (domain.Employee, error)
	Employees(ctx context.Context) ([]domain.Employee, error)
	Requests(ctx context.Context, employeeID string) ([]domain.LeaveRequest, error)
	Request(ctx context.Context, id string) (domain.LeaveRequest, error)
	Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error)
	SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error
	SetUrgentReason(ctx context.Context, id, actorID, reason string) error
	AssignBackup(ctx context.Context, id, actorID, backupID string) error
}

type UrgentReasonInput struct {
	Reason string `json:"reason"`
}

type AssignBackupInput struct {
	BackupEmployeeID string `json:"backupEmployeeId"`
}

func (s Service) ProvideUrgentReason(ctx context.Context, actorID, requestID string, in UrgentReasonInput) error {
	reason := strings.TrimSpace(in.Reason)
	if reason == "" {
		return domain.ErrUrgentReasonRequired
	}
	if len([]rune(reason)) > 300 {
		return domain.ErrUrgentReasonTooLong
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return err
	}
	if req.EmployeeID != actorID {
		return domain.ErrForbidden
	}
	if req.Status != domain.StatusAwaitingEmergencyDetails {
		return domain.ErrConflict
	}
	return s.Store.SetUrgentReason(ctx, requestID, actorID, reason)
}

func (s Service) AssignBackup(ctx context.Context, actorID, requestID string, in AssignBackupInput) error {
	if in.BackupEmployeeID == "" || in.BackupEmployeeID == actorID {
		return domain.ErrBackupIsRequester
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return err
	}
	if req.EmployeeID != actorID {
		return domain.ErrForbidden
	}
	if req.Status != domain.StatusAwaitingEmergencyDetails {
		return domain.ErrConflict
	}
	return s.Store.AssignBackup(ctx, requestID, actorID, in.BackupEmployeeID)
}
```

**Kriteria penerimaan:**

- ProvideUrgentReason menolak alasan kosong dengan ErrUrgentReasonRequired dan alasan > 300 karakter dengan ErrUrgentReasonTooLong.
- AssignBackup menolak bila backupEmployeeId sama dengan actorID dengan ErrBackupIsRequester.
- Kedua method menolak jika actorID bukan pemohon (ErrForbidden) atau status bukan AWAITING_EMERGENCY_DETAILS (ErrConflict).
- Service.Review menolak request yang statusnya belum SUBMITTED.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Daftarkan endpoint HTTP untuk pengisian alasan mendadak dan penunjukan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S5, S6

Tambahkan rute POST /api/v1/leave-requests/{id}/urgent-reason dan POST /api/v1/leave-requests/{id}/backup pada method Register. Implementasikan method provideUrgentReason dan assignBackup pada Handler, decode body ke struct input yang sesuai, panggil usecase di application.Service, serta petakan error domain baru (ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupIsRequester) pada daftar failures ke HTTP status 422 Unprocessable Entity.

**Alasan:** Menyediakan endpoint RESTful bagi Karyawan untuk menyelesaikan dua user task paralel pada BPMN versi baru (C4 dan C5) serta penanganan error yang sesuai standar API project.

```go
// Tambahkan pada failures:
// {domain.ErrUrgentReasonRequired, http.StatusUnprocessableEntity, problem{"INVALID_URGENT_REASON", "Alasan cuti mendadak wajib diisi."}},
// {domain.ErrUrgentReasonTooLong, http.StatusUnprocessableEntity, problem{"INVALID_URGENT_REASON", "Alasan cuti mendadak maksimal 300 karakter."}},
// {domain.ErrBackupIsRequester, http.StatusUnprocessableEntity, problem{"INVALID_BACKUP_EMPLOYEE", "Rekan cadangan harus karyawan lain, bukan pemohon."}},

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/urgent-reason", h.provideUrgentReason)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/backup", h.assignBackup)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

func (h Handler) provideUrgentReason(w http.ResponseWriter, r *http.Request) {
	var in application.UrgentReasonInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.ProvideUrgentReason(r.Context(), actor(r), r.PathValue("id"), in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": map[string]string{"status": "ok"}})
}

func (h Handler) assignBackup(w http.ResponseWriter, r *http.Request) {
	var in application.AssignBackupInput
	if !decode(w, r, &in) {
		return
	}
	if err := h.Service.AssignBackup(r.Context(), actor(r), r.PathValue("id"), in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": map[string]string{"status": "ok"}})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/urgent-reason menerima JSON {reason} dan mengembalikan 200 OK saat berhasil.
- POST /api/v1/leave-requests/{id}/backup menerima JSON {backupEmployeeId} dan mengembalikan 200 OK saat berhasil.
- Error validasi alasan mendadak mengembalikan 422 dengan code INVALID_URGENT_REASON.
- Error rekan cadangan sama dengan pemohon mengembalikan 422 dengan code INVALID_BACKUP_EMPLOYEE.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S8. Perbarui client API frontend untuk mendukung aksi cuti mendadak

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S5, S6

Perbarui type LeaveRequest dengan field urgentReason?: string dan backupEmployeeId?: string serta status baru 'AWAITING_EMERGENCY_DETAILS'. Tambahkan fungsi client submitUrgentReason(actorId: string, id: string, reason: string): Promise<void> dan assignBackupEmployee(actorId: string, id: string, backupEmployeeId: string): Promise<void> yang memanggil rute backend masing-masing.

**Alasan:** Menyediakan fungsi antarmuka API client yang dipanggil oleh layer UI pada frontend untuk menyelesaikan form pengisian alasan cuti mendadak dan pemilihan rekan cadangan.

```tsx
export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  urgentReason?: string;
  backupEmployeeId?: string;
  status: "AWAITING_EMERGENCY_DETAILS" | "SUBMITTED" | "APPROVED" | "REJECTED";
  reviewerId?: string | null;
  reviewNote?: string;
  createdAt: string;
  decidedAt?: string | null;
}

/** LV-023 Tulis alasan cuti mendadak */
export function submitUrgentReason(actorId: string, id: string, reason: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/urgent-reason`, actorId, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

/** LV-024 Tunjuk rekan cadangan */
export function assignBackupEmployee(actorId: string, id: string, backupEmployeeId: string): Promise<{ status: string }> {
  return api<{ status: string }>(`/leave-requests/${id}/backup`, actorId, {
    method: "POST",
    body: JSON.stringify({ backupEmployeeId }),
  });
}
```

**Kriteria penerimaan:**

- submitUrgentReason mengirimkan request POST ke /api/v1/leave-requests/:id/urgent-reason dengan payload { reason }.
- assignBackupEmployee mengirimkan request POST ke /api/v1/leave-requests/:id/backup dengan payload { backupEmployeeId }.
- Header X-Actor-Id terlampir pada setiap pemanggilan.

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S9. Integrasikan progres pemenuhan cabang cuti mendadak pada workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S7, S8

Perbarui LeaveWorkspace untuk memeriksa apakah karyawan pemohon memiliki permohonan dengan status 'AWAITING_EMERGENCY_DETAILS'. Jika ada, tampilkan panel panduan progres yang menyajikan komponen UrgentReasonForm (bila urgentReason belum diisi) dan LeaveBackupModal (bila backupEmployeeId belum ditentukan) hingga kedua cabang selesai.

**Alasan:** Sesuai requirement C3 dan BPMN stack XOR-AND, pemohon harus dapat melihat cabang mana yang sudah selesai dan mana yang masih terbuka, serta mengisi kelengkapan tersebut.

```tsx
import { UrgentReasonForm } from "./urgent-reason-form";
import { LeaveBackupModal } from "./leave-backup-modal";

// Di dalam LeaveWorkspace render:
const urgentRequests = requests.filter(
  (r) => r.employeeId === actorId && r.status === "AWAITING_EMERGENCY_DETAILS"
);

return (
  <main className="leave-page">
    {/* ... header ... */}
    {urgentRequests.map((r) => (
      <section key={r.id} className="leave-urgent-banner">
        <h3>Kelengkapan Cuti Mendadak</h3>
        <p>Permintaan cuti mendadak Anda memerlukan alasan khusus dan penunjukan rekan cadangan.</p>
        <div className="leave-grid">
          {!r.urgentReason ? (
            <UrgentReasonForm actorId={actorId} requestId={r.id} onSubmitted={reload} />
          ) : (
            <div className="leave-card"><p><strong>Alasan Mendadak:</strong> {r.urgentReason}</p></div>
          )}
          {!r.backupEmployeeId ? (
            <LeaveBackupModal actorId={actorId} requestId={r.id} employees={employees} onAssigned={reload} />
          ) : (
            <div className="leave-card"><p><strong>Rekan Cadangan:</strong> {employees.find(e => e.id === r.backupEmployeeId)?.name || r.backupEmployeeId}</p></div>
          )}
        </div>
      </section>
    ))}
    {/* ... rest of workspace ... */}
  </main>
);
```

**Kriteria penerimaan:**

- Permintaan dengan status AWAITING_EMERGENCY_DETAILS memunculkan panel kelengkapan cuti mendadak
- Form alasan mendadak disembunyikan jika urgentReason sudah terisi
- Form penunjukan rekan cadangan disembunyikan jika backupEmployeeId sudah terisi
- Setelah kedua cabang terisi, status permintaan berubah dan panel otomatis tertutup setelah reload

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave.css:1-40` (baseline)

#### S10. Perbarui STATUS_LABEL untuk mendukung status AWAITING_EMERGENCY_DETAILS

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S7, S8

Tambahkan pemetaan label status untuk 'AWAITING_EMERGENCY_DETAILS' pada objek kamus STATUS_LABEL dengan teks 'Menunggu Data Mendadak'. Hal ini memungkinkan komponen daftar dan tampilan cuti mengenali serta menampilkan label status perantara saat alur cuti mendadak sedang berlangsung.

**Alasan:** Sesuai perubahan C4 dan penambahan enum status baru di database dan model domain, UI memerlukan label status yang ramah bagi pengguna saat permintaan cuti berada dalam status paralel AWAITING_EMERGENCY_DETAILS.

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  AWAITING_EMERGENCY_DETAILS: "Menunggu Data Mendadak",
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_EMERGENCY_DETAILS'] menghasilkan string 'Menunggu Data Mendadak'
- TypeScript tidak melaporkan compile error untuk LeaveStatus 'AWAITING_EMERGENCY_DETAILS'

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Buat komponen formulir pengisian alasan cuti mendadak

**CREATE** `frontend/features/leave/urgent-reason-form.tsx` · `UrgentReasonForm` · disimpulkan · 100%

Bergantung pada: S7, S8

Buat komponen UrgentReasonForm yang menerima properti actorId, requestId, dan callback onSubmitted. Komponen menampilkan textarea dengan batasan maxLength 300 dan validasi alasan wajib diisi. Saat tombol kirim diklik, panggil API submitUrgentReason(actorId, requestId, reason) dan tangani error.

**Alasan:** BPMN task LV-023 'Tulis alasan cuti mendadak' memerlukan form khusus bagi karyawan pemohon dengan aturan 'Alasan mendadak wajib diisi, paling banyak 300 karakter.'

```tsx
import { useState, type FormEvent } from "react";
import { submitUrgentReason } from "@/lib/api";

interface UrgentReasonFormProps {
  actorId: string;
  requestId: string;
  onSubmitted: () => void;
}

export function UrgentReasonForm({ actorId, requestId, onSubmitted }: UrgentReasonFormProps) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!reason.trim()) {
      setError("Alasan cuti mendadak wajib diisi.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await submitUrgentReason(actorId, requestId, reason.trim());
      onSubmitted();
    } catch (err: any) {
      setError(err?.message || "Gagal menyimpan alasan mendadak.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="leave-card">
      <h3>Alasan Cuti Mendadak</h3>
      <textarea
        maxLength={300}
        required
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        placeholder="Tuliskan alasan cuti mendadak (maks. 300 karakter)"
      />
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={loading}>Simpan Alasan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form menolak pengiriman string kosong dengan pesan validasi
- Textarea dibatasi maksimum 300 karakter
- Memanggil submitUrgentReason dan memicu callback onSubmitted jika sukses

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S12. Buat komponen pemilihan rekan cadangan cuti

**CREATE** `frontend/features/leave/leave-backup-modal.tsx` · `LeaveBackupModal` · disimpulkan · 100%

Bergantung pada: S7, S8

Buat komponen LeaveBackupModal yang menampilkan daftar dropdown karyawan selain pemohon (actorId). Komponen memvalidasi agar pemohon tidak dapat memilih dirinya sendiri, memanggil fungsi assignBackupEmployee(actorId, requestId, backupEmployeeId) saat form dikirimkan, serta memicu onAssigned setelah berhasil.

**Alasan:** Sesuai tugas LV-024 'Tunjuk rekan cadangan' dengan catatan bahwa 'Rekan cadangan adalah karyawan lain, bukan pemohon.'

```tsx
import { useState, type FormEvent } from "react";
import { assignBackupEmployee, type Employee } from "@/lib/api";

interface LeaveBackupModalProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onAssigned: () => void;
}

export function LeaveBackupModal({ actorId, requestId, employees, onAssigned }: LeaveBackupModalProps) {
  const [backupId, setBackupId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const candidates = employees.filter((e) => e.id !== actorId);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!backupId || backupId === actorId) {
      setError("Rekan cadangan harus karyawan lain, bukan pemohon.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await assignBackupEmployee(actorId, requestId, backupId);
      onAssigned();
    } catch (err: any) {
      setError(err?.message || "Gagal menunjuk rekan cadangan.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="leave-card leave-backup-modal">
      <h3>Tunjuk Rekan Cadangan</h3>
      <select value={backupId} onChange={(e) => setBackupId(e.target.value)} required>
        <option value="">Pilih rekan cadangan...</option>
        {candidates.map((c) => (
          <option key={c.id} value={c.id}>{c.name}</option>
        ))}
      </select>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={loading}>Tunjuk Rekan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Pilihan rekan cadangan tidak memuat karyawan pemohon (actorId)
- Memanggil assignBackupEmployee saat form disubmit dan memanggil callback onAssigned jika sukses

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Tampilkan informasi rekan cadangan pada tabel daftar permintaan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S7, S8

Perbarui komponen LeaveList untuk menambahkan kolom atau keterangan rekan cadangan pada baris tabel permintaan cuti jika data rekan cadangan tersedia pada entitas LeaveRequest.

**Alasan:** Sesuai checklist ui.status_label pada perubahan C5, informasi mengenai penunjukan rekan cadangan perlu ditampilkan di daftar/panel permintaan cuti agar terlihat oleh pengguna.

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Cadangan</th>
    <th scope="col">Status</th>
    <th scope="col">Catatan</th>
  </tr>
</thead>
<tbody>
  {requests.map((r) => (
    <tr key={r.id}>
      {showEmployee && <td>{r.employeeName}</td>}
      <td>{formatRange(r.startDate, r.endDate)}</td>
      <td>{r.days}</td>
      <td>{r.backupEmployeeId ? "Ditunjuk" : "—"}</td>
      <td>
        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
          {STATUS_LABEL[r.status]}
        </span>
      </td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Tabel permintaan cuti menampilkan kolom Cadangan dengan status penunjukan
- Status AWAITING_EMERGENCY_DETAILS dirender dengan teks label dari STATUS_LABEL

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S14. Tambahkan gaya CSS untuk badge status cuti mendadak dan form paralel

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S10, S11, S12, S13

Tambahkan styling untuk kelas modifier badge status `.leave-status--awaiting_emergency_details`, kontainer kartu form pengisian alasan cuti mendadak, serta styling modal dan opsi rekan cadangan dengan menggunakan variabel desain yang sudah ada seperti `--color-pending`, `--color-pending-bg`, `--space`, dan `--radius`.

**Alasan:** Menjaga konsistensi visual aplikasi sesuai panduan desain yang ditentukan dalam file globals.css dan leave.css saat menampilkan komponen baru untuk pengisian alasan cuti mendadak dan pemilihan rekan cadangan.

```css
.leave-status--awaiting_emergency_details {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-urgent-banner {
  background: var(--color-pending-bg);
  border: 1px solid var(--color-pending);
  border-radius: var(--radius);
  padding: var(--space);
  margin-bottom: var(--space);
}

.leave-backup-modal {
  display: flex;
  flex-direction: column;
  gap: var(--space);
}
```

**Kriteria penerimaan:**

- Badge status dengan class leave-status--awaiting_emergency_details memiliki latar belakang dan warna teks tema pending
- Elemen form dan modal memiliki padding dan radius konsisten dengan token desain

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S15. Uji percabangan kondisi cuti mendadak pada unit test domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S5

Tambahkan unit test TestNewRequestMendadakBranch pada backend/internal/leave/domain/leave_request_test.go untuk memvalidasi bahwa ketika tanggal mulai kurang dari 3 hari setelah pengajuan, fungsi NewRequest menghasilkan permohonan berstatus StatusAwaitingEmergencyDetails (cabang 'Mendadak').

**Alasan:** Sesuai catatan gateway GW-LV-MENDADAK (C1), cuti mendadak bernilai true jika tanggal mulai kurang dari 3 hari dari waktu pengajuan, mengarahkan pengajuan ke blok paralel (status penantian).

```go
func TestNewRequestMendadakBranch(t *testing.T) {
	// Pengajuan dilakukan pada 'now' (10 Nov), tanggal mulai berjarak 2 hari (12 Nov < 3 hari)
	startUrgent := now.Add(48 * time.Hour)
	endUrgent := startUrgent.Add(24 * time.Hour)
	got, err := NewRequest(rina, startUrgent, endUrgent, "Keluarga sakit mendadak", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != StatusAwaitingEmergencyDetails {
		t.Fatalf("want StatusAwaitingEmergencyDetails, got %s", got.Status)
	}
}
```

**Kriteria penerimaan:**

- TestNewRequestMendadakBranch mengonfirmasi bahwa pengajuan berjarak kurang dari 3 hari menghasilkan status StatusAwaitingEmergencyDetails
- Pengujian berhasil lolos (PASS) dengan go test ./backend/internal/leave/domain/...

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S16. Verifikasi cabang cuti normal (bukan mendadak) menghasilkan status SUBMITTED

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 100%

Bergantung pada: S5

Perbarui TestNewRequestCountsDaysInclusive untuk memverifikasi cabang 'Tidak' ketika tanggal mulai cuti berjarak minimal 3 hari dari tanggal pengajuan (misalnya 7 hari, 17 Nov vs 10 Nov), memastikan permohonan langsung berstatus StatusSubmitted.

**Alasan:** Memastikan cabang 'Tidak' (C2) dari gateway GW-LV-MENDADAK langsung mengarahkan permohonan ke antrean peninjauan atasan tanpa melalui penantian data mendadak.

```go
func TestNewRequestCountsDaysInclusive(t *testing.T) {
	// 17 Nov berjarak 7 hari dari now (10 Nov) -> bukan mendadak
	got, err := NewRequest(rina, day(17), day(19), "  Acara keluarga ", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 3 || got.Status != StatusSubmitted || got.Reason != "Acara keluarga" || got.EmployeeID != rina.ID {
		t.Fatalf("unexpected request: %+v", got)
	}
}
```

**Kriteria penerimaan:**

- Permohonan cuti dengan selisih >= 3 hari diinisialisasi langsung dengan StatusSubmitted
- TestNewRequestCountsDaysInclusive lolos tanpa error

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S17. Verifikasi submission cuti non-mendadak pada application service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 100%

Bergantung pada: S5

Pastikan TestSubmitStoresTheRequestWithItsTrace pada backend/internal/leave/application/service_test.go menggunakan tanggal mulai >= 3 hari dari waktu pengajuan sehingga menguji alur cabang 'Tidak' yang menghasilkan StatusSubmitted dan pencatatan trace domain.TraceSubmit.

**Alasan:** Memastikan use case Submit menangani cabang default 'Tidak' secara end-to-end pada lapisan aplikasi.

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	got, err := service(store).Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days != 3 || got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected request: %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want one LV-001 event, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Panggilan Submit pada service menghasilkan entitas berstatus SUBMITTED
- Log event mencatat trace LV-001

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S18. Uji penyelesaian blok paralel XOR-AND stack hingga R2 bergabung

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S9

Tambahkan method pengujian TestEmergencyLeaveBranches pada backend/internal/leave/application/service_test.go untuk menguji: (1) pengajuan cuti mendadak menghasilkan AWAITING_EMERGENCY_DETAILS; (2) atasan ditolak me-review saat status masih AWAITING_EMERGENCY_DETAILS; (3) pengisian hanya alasan mendadak belum memindahkan status ke SUBMITTED; (4) setelah kedua cabang (alasan & rekan cadangan) diisi, status bertransisi ke SUBMITTED dan dapat ditinjau.

**Alasan:** Membuktikan aturan XOR-AND stack (C3) bahwa semua cabang paralel ('Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan') harus selesai sebelum case berpindah ke 'Tinjau permintaan cuti'.

```go
func TestEmergencyLeaveBranches(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Ajukan cuti mendadak (besok)
	urgentInput := SubmitInput{StartDate: "2026-11-11", EndDate: "2026-11-12", Reason: "Mendesak"}
	created, err := svc.Submit(context.Background(), "e-rina", urgentInput)
	if err != nil || created.Status != domain.StatusAwaitingEmergencyDetails {
		t.Fatalf("want AWAITING_EMERGENCY_DETAILS, got %v status %s", err, created.Status)
	}
	// Review ditolak saat masih menunggu cabang paralel
	if _, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, ""); !errors.Is(err, domain.ErrConflict) {
		t.Fatalf("reviewing incomplete emergency request: want ErrConflict, got %v", err)
	}
	// Cabang 1: Berikan alasan
	_ = svc.ProvideUrgentReason(context.Background(), "e-rina", created.ID, UrgentReasonInput{Reason: "Ada urusan keluarga darurat"})
	// Cabang 2: Tunjuk cadangan -> bergabung ke SUBMITTED
	_ = svc.AssignBackup(context.Background(), "e-rina", created.ID, AssignBackupInput{BackupEmployeeID: "e-dimas"})
	updated, _ := store.Request(context.Background(), created.ID)
	if updated.Status != domain.StatusSubmitted {
		t.Fatalf("want SUBMITTED after both branches done, got %s", updated.Status)
	}
}
```

**Kriteria penerimaan:**

- Permintaan ditolak untuk direview selama status AWAITING_EMERGENCY_DETAILS
- Setelah kedua use case ProvideUrgentReason dan AssignBackup dieksekusi, status request menjadi SUBMITTED

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S19. Perbarui component test formulir pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S9

Perbarui berkas frontend/features/leave/leave-request-form.test.tsx untuk memvalidasi pemanggilan submitLeaveRequest serta memastikan data yang dikembalikan dengan status AWAITING_EMERGENCY_DETAILS maupun SUBMITTED diteruskan dengan benar ke callback onSubmitted.

**Alasan:** Memverifikasi bahwa form pengajuan cuti mendampingi perubahan alur respons baik untuk cuti normal maupun cuti mendadak.

```tsx
it("handles submission returning AWAITING_EMERGENCY_DETAILS status", async () => {
  const created = { id: "r2", status: "AWAITING_EMERGENCY_DETAILS" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await fill("2026-11-11", "2026-11-12", "Mendesak");

  expect(submit).toHaveBeenCalledWith("e-rina", { startDate: "2026-11-11", endDate: "2026-11-12", reason: "Mendesak" });
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Formulir memicu onSubmitted dengan objek LeaveRequest baru tanpa error
- Seluruh assertion pengujian form pengajuan cuti berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:10-16` (exemplar)

#### S20. Sesuaikan pengujian integrasi alur HTTP pengajuan dan persetujuan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S9

Perbarui payload tanggal pengajuan pada TestSubmitThenApprove di backend/internal/leave/adapter/http/handler_test.go agar tanggal mulai berjarak >= 3 hari dari waktu pengajuan (jalur normal 'Tidak'), sehingga request langsung berstatus SUBMITTED dan dapat disetujui tanpa terhalang penantian blok mendadak.

**Alasan:** Mengadaptasi pengujian regresi alur submit-lalu-approve terhadap keberadaan validasi cuti mendadak.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// Gunakan tanggal cuti normal (misal 7 hari ke depan) agar langsung SUBMITTED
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

- TestSubmitThenApprove berjalan sukses tanpa konflik status penantian mendadak
- Audit event mencatat LV-001 diikuti LV-003

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S21. Uji usecase pengisian alasan cuti mendadak

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S14

Tambahkan method TestProvideUrgentReason pada backend/internal/leave/application/service_test.go untuk menguji: (1) alasan berhasil disimpan dengan trace LV-023; (2) penolakan bila alasan kosong (ErrUrgentReasonRequired); (3) penolakan bila alasan > 300 karakter (ErrUrgentReasonTooLong); (4) penolakan bila aktor bukan pemilik pengajuan (ErrForbidden); (5) penolakan bila status bukan AWAITING_EMERGENCY_DETAILS.

**Alasan:** Memverifikasi batasan dan otorisasi aktivitas 'Tulis alasan cuti mendadak' (C4) sesuai spesifikasi diagram BPMN.

```go
func TestProvideUrgentReason(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	urgentInput := SubmitInput{StartDate: "2026-11-11", EndDate: "2026-11-12", Reason: "Mendesak"}
	created, _ := svc.Submit(context.Background(), "e-rina", urgentInput)

	// Gagal: bukan pemilik
	err := svc.ProvideUrgentReason(context.Background(), "e-dimas", created.ID, UrgentReasonInput{Reason: "Alasan"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	// Gagal: kosong
	err = svc.ProvideUrgentReason(context.Background(), "e-rina", created.ID, UrgentReasonInput{Reason: "   "})
	if !errors.Is(err, domain.ErrUrgentReasonRequired) {
		t.Fatalf("want ErrUrgentReasonRequired, got %v", err)
	}
	// Gagal: > 300 karakter
	err = svc.ProvideUrgentReason(context.Background(), "e-rina", created.ID, UrgentReasonInput{Reason: strings.Repeat("a", 301)})
	if !errors.Is(err, domain.ErrUrgentReasonTooLong) {
		t.Fatalf("want ErrUrgentReasonTooLong, got %v", err)
	}
	// Berhasil
	err = svc.ProvideUrgentReason(context.Background(), "e-rina", created.ID, UrgentReasonInput{Reason: "Alasan sah"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Semua skenario validasi alasan darurat (kosong, >300 karakter, non-owner) ditolak dengan error domain yang tepat
- Pengisian alasan yang valid tersimpan tanpa error

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S22. Buat unit test komponen UrgentReasonForm

**CREATE** `frontend/features/leave/urgent-reason-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S14

Buat file frontend/features/leave/urgent-reason-form.test.tsx untuk menguji komponen UrgentReasonForm. Pengujian memverifikasi: (1) textarea memiliki batasan maxLength 300; (2) tombol submit memanggil API submitUrgentReason dengan actorId, requestId, dan alasan yang diisi; (3) error ditampilkan ketika API menolak permintaan.

**Alasan:** Memastikan antarmuka pengguna untuk tugas 'Tulis alasan cuti mendadak' (C4) bekerja sesuai spesifikasi.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { UrgentReasonForm } from "./urgent-reason-form";

afterEach(() => vi.restoreAllMocks());

describe("UrgentReasonForm", () => {
  it("submits the urgent reason", async () => {
    const spy = vi.spyOn(api, "submitUrgentReason").mockResolvedValue({ status: "ok" });
    const onSubmitted = vi.fn();
    render(<UrgentReasonForm actorId="e-rina" requestId="r1" onSubmitted={onSubmitted} />);

    const textarea = screen.getByRole("textbox");
    expect(textarea).toHaveAttribute("maxLength", "300");
    await userEvent.type(textarea, "Ada keadaan darurat keluarga");
    await userEvent.click(screen.getByRole("button", { name: "Simpan Alasan" }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "Ada keadaan darurat keluarga");
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- UrgentReasonForm mengirimkan data ke submitUrgentReason dengan benar
- Komponen meng-enforce batas karakter maxLength=300
- Callback onSubmitted dipanggil setelah pengiriman berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:10-16` (exemplar)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S23. Uji usecase penunjukan rekan cadangan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S14

Tambahkan method TestAssignBackup pada backend/internal/leave/application/service_test.go untuk menguji: (1) penunjukan berhasil dengan trace LV-024; (2) penolakan saat pemohon menunjuk dirinya sendiri (ErrBackupIsRequester); (3) penolakan saat aktor bukan pemilik pengajuan (ErrForbidden); (4) penolakan jika status bukan AWAITING_EMERGENCY_DETAILS.

**Alasan:** Memverifikasi aturan bisnis BPMN bahwa rekan cadangan harus karyawan lain dan bukan pemohon itu sendiri (C5).

```go
func TestAssignBackup(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	urgentInput := SubmitInput{StartDate: "2026-11-11", EndDate: "2026-11-12", Reason: "Mendesak"}
	created, _ := svc.Submit(context.Background(), "e-rina", urgentInput)

	// Gagal: menunjuk diri sendiri
	err := svc.AssignBackup(context.Background(), "e-rina", created.ID, AssignBackupInput{BackupEmployeeID: "e-rina"})
	if !errors.Is(err, domain.ErrBackupIsRequester) {
		t.Fatalf("want ErrBackupIsRequester, got %v", err)
	}
	// Gagal: aktor bukan pemilik pengajuan
	err = svc.AssignBackup(context.Background(), "e-dimas", created.ID, AssignBackupInput{BackupEmployeeID: "e-budi"})
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
	// Berhasil: menunjuk rekan lain
	err = svc.AssignBackup(context.Background(), "e-rina", created.ID, AssignBackupInput{BackupEmployeeID: "e-dimas"})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Percobaan menunjuk diri sendiri mengembalikan domain.ErrBackupIsRequester
- Aktor bukan pemilik ditolak dengan domain.ErrForbidden
- Penunjukan karyawan lain berhasil tanpa error

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S24. Buat unit test komponen pemilihan rekan cadangan

**CREATE** `frontend/features/leave/leave-backup-modal.test.tsx` · `LeaveBackupModalTest` · disimpulkan · 100%

Bergantung pada: S14

Buat berkas frontend/features/leave/leave-backup-modal.test.tsx untuk menguji komponen LeaveBackupModal. Pengujian mencakup: (1) dropdown hanya menampilkan kandidat selain pemohon (memfilter actorId); (2) pemanggilan assignBackupEmployee ketika rekan dipilih dan form disubmit; (3) pemanggilan callback onAssigned.

**Alasan:** Memastikan interaksi komponen penunjukan rekan cadangan mematuhi aturan bahwa pemohon tidak boleh menunjuk dirinya sendiri pada level UI (C5).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveBackupModal } from "./leave-backup-modal";

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveBackupModal", () => {
  it("excludes the actor and assigns the selected backup employee", async () => {
    const spy = vi.spyOn(api, "assignBackupEmployee").mockResolvedValue({ status: "ok" });
    const onAssigned = vi.fn();
    render(<LeaveBackupModal actorId="e-rina" requestId="r1" employees={employees} onAssigned={onAssigned} />);

    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await userEvent.click(screen.getByRole("button", { name: "Tunjuk Rekan" }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "e-dimas");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Dropdown pilihan tidak memuat opsi nama pemohon (actorId)
- Komponen memanggil assignBackupEmployee dengan id rekan yang dipilih
- Callback onAssigned dipicu setelah berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: belum ditangani
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' dievaluasi otomatis oleh sistem berdasarkan tanggal mulai dan tanggal pengajuan, bukan melalui input pilihan oleh pengguna pada layar.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan cabang tidak dikirimkan oleh pemanggil API sebagai parameter input terpisah karena dihitung secara otomatis oleh sistem dari tanggal pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S15)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: tidak berlaku (Cabang 'Tidak' langsung mengalir ke peninjauan cuti (SUBMITTED) seperti pada baseline tanpa memerlukan status perantara atau guard status tambahan tersendiri di database.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Pilihan cabang 'Mendadak' vs 'Tidak' dievaluasi secara otomatis oleh sistem berdasarkan selisih tanggal pengajuan dan tanggal mulai cuti, bukan melalui input/opsi keputusan manual dari pengguna di layar.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Tidak ada parameter atau nilai keputusan baru pada API karena percabangan 'Tidak' dievaluasi oleh sistem di backend berdasarkan data tanggal pengajuan dan tanggal mulai.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S16, S17)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.sync_all`: ditangani (S1, S3, S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.complete_each`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.parallel`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.progress`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.after_block`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S18)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.ui`: ditangani (S19)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.existing`: ditangani (S20)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-023` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S3, S4, S5)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S21)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S22)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-024` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S3, S4, S5)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S23)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S24)

## Asumsi

- Perhitungan selisih 'kurang dari 3 hari setelah tanggal pengajuan' dihitung berdasarkan selisih hari kalender antara tanggal pengajuan (created_at / now) dan start_date.
- Perhitungan selisih hari untuk penentuan cuti mendadak dihitung menggunakan tanggal kalender murni dari tanggal pengajuan (s.Now()) hingga startDate.
- Jika pengajuan bukan cuti mendadak (tanggal mulai >= 3 hari setelah pengajuan), status langsung menjadi SUBMITTED dan dapat langsung ditinjau oleh atasan.
- Pengisian alasan cuti mendadak (LV-023) dilakukan sebagai langkah terpisah setelah pengajuan awal terdeteksi sebagai cuti mendadak dalam blok paralel bersama penunjukan rekan cadangan.
- Hanya pemohon cuti yang berhak mengisi alasan cuti mendadak untuk pengajuan miliknya.
- Daftar karyawan yang dapat dipilih sebagai rekan cadangan diambil dari endpoint yang sudah ada, yaitu GET /api/v1/employees.
- Data rekan cadangan dapat diisi segera setelah pengajuan cuti mendadak terbuat di backend.

## Risiko

- Apakah batas waktu 3 hari pada cuti mendadak dihitung murni 72 jam kalender dari timestamp pengajuan atau berdasarkan tanggal kalender (00:00)? Implementasi saat ini mengasumsikan selisih durasi start.Sub(now) < 72 jam.
- Bagaimana urutan penulisan alasan mendadak dan penunjukan rekan cadangan jika pengguna membatalkan salah satunya saat berkas masih berstatus AWAITING_EMERGENCY_DETAILS?
- Apakah rekan cadangan harus berstatus karyawan aktif atau memiliki batasan departemen yang sama tidak didefinisikan dalam BPMN, sehingga hanya divalidasi bahwa ID rekan cadangan bukan ID pemohon.
- Apakah atasan dapat meninjau alasan mendadak dan rekan cadangan secara detail di layar peninjauan (LeaveReviewPanel), atau hanya pemohon yang melihat informasi tersebut di daftar permintaan?
- Apakah terdapat batas waktu maksimum bagi pemohon untuk menyelesaikan blok paralel (pengisian alasan mendadak dan rekan cadangan) sebelum pengajuan cuti mendadak dibatalkan otomatis oleh sistem?
- Kondisi perlombaan (race condition) pada saat penyelesaian paralel: pengisian alasan dan penunjukan rekan cadangan dapat terjadi bersamaan, sehingga mekanisme sinkronisasi database untuk memajukan status ke SUBMITTED memerlukan transaksi atau locking yang tepat pada baris permohonan.

## Dibuang oleh validator

- step: new file of a type the state layer does not use (`backend/internal/leave/domain/mendadak.go`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::StatusAwaitingEmergencyDetails`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.Register`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitUrgentReason`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-status--awaiting_emergency_details`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestMendadakBranch`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestEmergencyLeaveBranches`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestProvideUrgentReason`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignBackup`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 143402 tokens · 181 s
