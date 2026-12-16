# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 12:13 UTC

## Ringkasan

Rencana perubahan mengimplementasikan alur cuti mendadak dan blok paralel (penulisan alasan mendadak dan penunjukan rekan cadangan). Perubahan mencakup penambahan migrasi skema database, penyesuaian domain model dan validasi status/aturan, pembuatan endpoint HTTP dan API client, penyediaan komponen UI terpisah untuk kedua cabang paralel, serta cakupan pengujian komprehensif di backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible XOR-AND stack task (split side).
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Tulis alasan cuti mendadak", "Tunjuk rekan cadangan"). · τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah penulisan alasan cuti mendadak dilakukan di layar form terpisah setelah pengajuan dibuat, ataukah menjadi langkah bertahap dalam antarmuka pengajuan cuti pemohon?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5, S6 | - | S16, S17 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5, S6 | - | S16, S17 |
| Tulis alasan cuti mendadak · `STACK_FORMED` | S1, S2 | S4, S5, S6, S7 | S8, S9, S10 | S16, S17, S18, S19 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S11, S12, S15 | S18, S20 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S13, S14, S15 | S17, S18, S21 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk mendukung cuti mendadak dan rekan cadangan

**CREATE** `backend/migrations/000003_add_urgent_leave_and_stack.up.sql` · disimpulkan · 98%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Tambahkan file migrasi baru `000003_add_urgent_leave_and_stack.up.sql`. Migrasi menambahkan kolom `urgent_reason` bertipe `TEXT` (dengan CHECK panjang maksimal 300 karakter) dan kolom `backup_employee_id` bertipe `TEXT REFERENCES employees(id)`. Modifikasi check constraint pada kolom `status` agar mengizinkan nilai baru 'PENDING_URGENT', serta pastikan constraint `backup_employee_id <> employee_id` terpenuhi.

**Alasan:** Analyst C3, C4, dan C5 menetapkan migrasi baru bernomor urut 000003 setelah migrasi terakhir 000002_demo_employees untuk menyimpan kolom urgent_reason, backup_employee_id, dan status XOR-AND stack.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('PENDING_URGENT', 'SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT CHECK (urgent_reason IS NULL OR char_length(urgent_reason) <= 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_backup_not_requester CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi berhasil dijalankan tanpa error pada basis data PostgreSQL
- Kolom urgent_reason dan backup_employee_id berhasil ditambahkan pada tabel leave_requests
- Status 'PENDING_URGENT' dapat disimpan di tabel leave_requests
- Pemberian backup_employee_id sama dengan employee_id ditolak oleh constraint check_backup_not_requester
- urgent_reason yang melebihi 300 karakter ditolak oleh constraint

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk penambahan cuti mendadak

**CREATE** `backend/migrations/000003_add_urgent_leave_and_stack.down.sql` · disimpulkan · 98%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Buat file rollback `000003_add_urgent_leave_and_stack.down.sql` untuk menghapus kolom `urgent_reason`, `backup_employee_id`, dan mengembalikan check constraint `status` tabel `leave_requests` ke versi sebelumnya ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Sesuai konvensi folder migrations yang mewajibkan berkas .down.sql untuk setiap berkas .up.sql.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_backup_not_requester,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;

ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan dan mengembalikan struktur tabel leave_requests ke versi 000002

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Tambahkan method persistensi Store untuk alasan mendadak dan penunjukan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 94%

Modifikasi `store.go` untuk menambahkan method pembantu pembaruan data cuti mendadak (seperti `SetUrgentReason` dan `AssignBackup`, atau gabungan transaksional `UpdateUrgentLeaveDetails`). Method memastikan pembaruan dilakukan pada baris dengan status 'PENDING_URGENT', memvalidasi apakah kedua cabang telah terisi untuk melakukan transisi status ke 'SUBMITTED' (sinkronisasi XOR-AND join R2), serta mencatat event terkait di `leave_events`.

**Alasan:** Mengimplementasikan persistensi ke database untuk tugas karyawan 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan' serta pencatatan audit log di leave_events sesuai instruksi analis C4 dan C5.

```go
func (s Store) AssignBackup(ctx context.Context, id, actorID, backupID string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET backup_employee_id = $2,
    status = CASE WHEN urgent_reason IS NOT NULL AND length(trim(urgent_reason)) > 0 THEN 'SUBMITTED' ELSE status END
WHERE id::text = $1 AND status = 'PENDING_URGENT' AND employee_id <> $2`,
			id, backupID)
		if err != nil { return fmt.Errorf("assign backup: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, actorID, domain.TraceAssignBackup, domain.StatusPendingUrgent, nil)
	})
}
```

**Kriteria penerimaan:**

- AssignBackup berhasil mengupdate backup_employee_id pada leave_requests berstatus PENDING_URGENT
- AssignBackup gagal atau mengembalikan ErrConflict jika backup_employee_id sama dengan employee_id atau jika status bukan PENDING_URGENT
- Tercatat baris baru pada leave_events dengan trace 'LV-024'
- Status otomatis beralih menjadi 'SUBMITTED' jika alasan cuti mendadak dan rekan cadangan keduanya telah terisi

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Tambah status pengajuan mendadak, trace element, dan guard IsMendadak

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3

Perbarui domain model `leave_request.go` untuk mendefinisikan status baru `StatusPendingUrgent` ('PENDING_URGENT'), trace element `TraceUrgentReason` ('LV-023') dan `TraceAssignBackup` ('LV-024'), serta fungsi guard `IsMendadak(start, createdAt time.Time) bool` yang memeriksa apakah `start` kurang dari 3 hari (72 jam atau 3 hari kalender) dari `createdAt`. Tambahkan juga field `UrgentReason` (*string) dan `BackupEmployeeID` (*string) pada struct `LeaveRequest` berserta validasinya.

**Alasan:** Sesuai keputusan C1 dan alur XOR-AND stack cuti mendadak, sistem harus mengevaluasi kondisi apakah cuti mendadak dan menempatkan permohonan ke dalam status tunggu paralel jika mendadak.

```go
const (
	StatusPendingUrgent Status = "PENDING_URGENT"
	TraceUrgentReason          = "LV-023"
	TraceAssignBackup          = "LV-024"
)

func IsMendadak(start, now time.Time) bool {
	return start.Sub(now) < 3*24*time.Hour
}

func (r *LeaveRequest) IsUrgentComplete() bool {
	return r.UrgentReason != nil && strings.TrimSpace(*r.UrgentReason) != "" && r.BackupEmployeeID != nil && *r.BackupEmployeeID != ""
}
```

**Kriteria penerimaan:**

- IsMendadak mengembalikan true jika selisih tanggal mulai dan created_at kurang dari 3 hari (72 jam)
- Konstanta StatusPendingUrgent, TraceUrgentReason, dan TraceAssignBackup terdefinisi
- Struct LeaveRequest memiliki field UrgentReason dan BackupEmployeeID

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui pembuatan LeaveRequest dan tambahkan aturan domain cuti mendadak serta rekan cadangan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S4

Perbarui fungsi NewRequest untuk memeriksa apakah pengajuan tergolong mendadak menggunakan guard IsMendadak(start, now). Jika mendadak, status pengajuan diinisialisasi menjadi StatusPendingUrgent ('PENDING_URGENT'); jika tidak, tetap StatusSubmitted ('SUBMITTED'). Definisikan error domain ErrInvalidUrgentReason, ErrInvalidBackup, ErrNotPendingUrgent. Tambahkan method ProvideUrgentReason(reason string) dan AssignBackup(requesterID, backupEmployeeID string) pada struct LeaveRequest untuk menerapkan validasi alasan (wajib diisi, maksimal 300 karakter) dan rekan cadangan (tidak boleh pemohon sendiri) serta mengecek apakah kedua cabang terpenuhi untuk transisi status ke SUBMITTED.

**Alasan:** Sesuai aturan gateway cuti mendadak (GW-LV-MENDADAK) dan blok paralel XOR-AND stack (C1, C2, C3, C4, C5), pengajuan dengan tanggal mulai kurang dari 3 hari berstatus PENDING_URGENT sampai kedua cabang selesai.

```go
var (
	ErrInvalidUrgentReason = errors.New("urgent reason required and max 300 chars")
	ErrInvalidBackup       = errors.New("backup colleague cannot be requester")
	ErrNotPendingUrgent    = errors.New("request is not awaiting urgent details")
)

func (r *LeaveRequest) ProvideUrgentReason(reason string) error {
	reason = strings.TrimSpace(reason)
	if reason == "" || len([]rune(reason)) > 300 {
		return ErrInvalidUrgentReason
	}
	r.UrgentReason = &reason
	if r.IsUrgentComplete() {
		r.Status = StatusSubmitted
	}
	return nil
}

func (r *LeaveRequest) AssignBackup(backupID string) error {
	if backupID == "" || backupID == r.EmployeeID {
		return ErrInvalidBackup
	}
	r.BackupEmployeeID = &backupID
	if r.IsUrgentComplete() {
		r.Status = StatusSubmitted
	}
	return nil
}
```

**Kriteria penerimaan:**

- NewRequest menghasilkan status StatusPendingUrgent jika tanggal mulai kurang dari 3 hari dari waktu pengajuan
- NewRequest menghasilkan status StatusSubmitted jika tanggal mulai 3 hari atau lebih dari waktu pengajuan
- ProvideUrgentReason mengembalikan ErrInvalidUrgentReason jika string kosong atau lebih dari 300 karakter
- AssignBackup mengembalikan ErrInvalidBackup jika backupID kosong atau sama dengan EmployeeID
- Status berubah menjadi StatusSubmitted saat kedua alasan mendadak dan rekan cadangan telah lengkap

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S6. Perbarui interface Store dan tambahkan method usecase penyelesaian cabang cuti mendadak

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S4

Perbarui interface Store pada package application dengan method UpdateUrgentReason(ctx context.Context, id, actorID, reason string) (domain.LeaveRequest, error) dan AssignBackup(ctx context.Context, id, actorID, backupID string) (domain.LeaveRequest, error). Tambahkan method Service.ProvideUrgentReason(ctx context.Context, actorID, requestID, reason string) (domain.LeaveRequest, error) dan Service.AssignBackup(ctx context.Context, actorID, requestID, backupID string) (domain.LeaveRequest, error) yang memvalidasi bahwa aktor adalah pemilik permintaan (pemohon) dan berstatus PENDING_URGENT sebelum mendelegasikan pembaruan ke Store.

**Alasan:** Menjalankan aktivitas bisnis 'Tulis alasan cuti mendadak' (LV-023) dan 'Tunjuk rekan cadangan' (LV-024) serta menjaga join R2 dari parallel block sebelum peninjauan.

```go
func (s Service) ProvideUrgentReason(ctx context.Context, actorID, requestID, reason string) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actorID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if req.Status != domain.StatusPendingUrgent {
		return domain.LeaveRequest{}, domain.ErrNotPendingUrgent
	}
	if err := req.ProvideUrgentReason(reason); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.UpdateUrgentReason(ctx, requestID, actorID, *req.UrgentReason)
}

func (s Service) AssignBackup(ctx context.Context, actorID, requestID, backupID string) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actorID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if req.Status != domain.StatusPendingUrgent {
		return domain.LeaveRequest{}, domain.ErrNotPendingUrgent
	}
	if err := req.AssignBackup(backupID); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Store.AssignBackup(ctx, requestID, actorID, *req.BackupEmployeeID)
}
```

**Kriteria penerimaan:**

- Aktor bukan pemilik pengajuan ditolak dengan domain.ErrForbidden
- Pengajuan yang bukan berstatus PENDING_URGENT ditolak dengan domain.ErrNotPendingUrgent
- Alasan mendadak yang valid tersimpan dan mengembalikan LeaveRequest terbarui
- Penunjukan rekan cadangan yang bukan diri sendiri tersimpan dan mengembalikan LeaveRequest terbarui

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Daftarkan route endpoint HTTP dan error mapping untuk pengisian alasan mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S5, S6

Perbarui Register pada Handler untuk menambahkan rute POST /api/v1/leave-requests/{id}/urgent-reason dan POST /api/v1/leave-requests/{id}/backup. Buat handler method provideUrgentReason dan assignBackup yang men-decode payload, memanggil service usecase terkait dengan actor header, dan mengembalikan data yang diperbarui. Perbarui slice failures untuk memetakan domain.ErrInvalidUrgentReason ke 422 INVALID_URGENT_REASON, domain.ErrInvalidBackup ke 422 INVALID_BACKUP, dan domain.ErrNotPendingUrgent ke 409 CONFLICT.

**Alasan:** Menyediakan API endpoint beserta penanganan validasi dan HTTP status code untuk user task baru pada stack paralel cuti mendadak.

```go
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
	var in struct{ Reason string `json:"reason"` }
	if !decode(w, r, &in) { return }
	res, err := h.Service.ProvideUrgentReason(r.Context(), actor(r), r.PathValue("id"), in.Reason)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) assignBackup(w http.ResponseWriter, r *http.Request) {
	var in struct{ BackupEmployeeID string `json:"backupEmployeeId"` }
	if !decode(w, r, &in) { return }
	res, err := h.Service.AssignBackup(r.Context(), actor(r), r.PathValue("id"), in.BackupEmployeeID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/urgent-reason menerima reason dan mengembalikan HTTP 200 dengan data LeaveRequest
- POST /api/v1/leave-requests/{id}/urgent-reason mengembalikan HTTP 422 INVALID_URGENT_REASON jika reason kosong atau > 300 karakter
- POST /api/v1/leave-requests/{id}/backup menerima backupEmployeeId dan mengembalikan HTTP 200
- POST /api/v1/leave-requests/{id}/backup mengembalikan HTTP 422 INVALID_BACKUP jika backupEmployeeId sama dengan pemohon
- Pemanggilan endpoint pada pengajuan yang tidak berstatus PENDING_URGENT mengembalikan HTTP 409 CONFLICT

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S8. Tambahkan tipe model dan fungsi API client untuk alasan mendadak dan penunjukan rekan cadangan

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S5, S6

Perbarui interface LeaveRequest di api.ts dengan menambahkan field opsional urgentReason?: string dan backupEmployeeId?: string. Tambahkan fungsi API submitUrgentReason(actorId: string, id: string, reason: string): Promise<LeaveRequest> dan assignBackupColleague(actorId: string, id: string, backupEmployeeId: string): Promise<LeaveRequest> yang memanggil endpoint POST masing-masing.

**Alasan:** Menghubungkan layar frontend dengan endpoint backend untuk menyelesaikan masing-masing cabang paralel pada pengajuan cuti mendadak.

```tsx
export interface LeaveRequest {
  id: string;
  employeeId: string;
  employeeName: string;
  startDate: string;
  endDate: string;
  days: number;
  reason: string;
  urgentReason?: string | null;
  backupEmployeeId?: string | null;
  status: "PENDING_URGENT" | "SUBMITTED" | "APPROVED" | "REJECTED";
  createdAt: string;
}

/** LV-023 Tulis alasan cuti mendadak */
export function submitUrgentReason(actorId: string, id: string, reason: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/urgent-reason`, actorId, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

/** LV-024 Tunjuk rekan cadangan */
export function assignBackupColleague(actorId: string, id: string, backupEmployeeId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/backup`, actorId, {
    method: "POST",
    body: JSON.stringify({ backupEmployeeId }),
  });
}
```

**Kriteria penerimaan:**

- Interface LeaveRequest memuat field urgentReason, backupEmployeeId, dan status PENDING_URGENT
- submitUrgentReason melakukan HTTP POST ke /api/v1/leave-requests/{id}/urgent-reason dengan payload { reason }
- assignBackupColleague melakukan HTTP POST ke /api/v1/leave-requests/{id}/backup dengan payload { backupEmployeeId }
- Mengembalikan objek data LeaveRequest yang terbarui saat pemanggilan berhasil

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S9. Tampilkan progres cabang paralel cuti mendadak dan sematkan formulir pelengkap

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S7, S8

Perbarui LeaveWorkspace untuk memeriksa pengajuan milik aktor yang berstatus PENDING_URGENT. Tampilkan section progres pengisian cabang paralel cuti mendadak (menampilkan status apakah alasan mendadak sudah diisi dan apakah rekan cadangan sudah ditunjuk). Sediakan inline form LeaveUrgentReasonForm bila urgentReason masih kosong, dan AssignBackupForm bila backupEmployeeId masih kosong. Berikan callback reload setelah data berhasil disimpan.

**Alasan:** Menjawab checklist ui.progress untuk blok paralel XOR-AND stack (C3), memastikan pengguna dapat melihat progres kedua cabang dan melengkapinya.

```tsx
import { LeaveUrgentReasonForm } from "./leave-urgent-reason-form";
import { AssignBackupForm } from "./assign-backup-form";

// Di dalam LeaveWorkspace:
const pendingUrgentRequests = requests.filter(
  (r) => r.employeeId === actorId && r.status === "PENDING_URGENT"
);

// Render dalam kolom workspace karyawan:
{pendingUrgentRequests.length > 0 && (
  <section className="leave-card leave-urgent-tasks" aria-labelledby="urgent-tasks-title">
    <h2 id="urgent-tasks-title">Kelengkapan Cuti Mendadak</h2>
    {pendingUrgentRequests.map((req) => (
      <div key={req.id} className="leave-urgent-item">
        <p className="leave-urgent-item__dates">
          Pengajuan cuti ({formatRange(req.startDate, req.endDate)})
        </p>
        <div className="leave-urgent-item__branches">
          <div className="leave-branch">
            <span className="leave-branch__title">
              1. Alasan Mendadak: {req.urgentReason ? "✓ Lengkap" : "⏳ Menunggu diisi"}
            </span>
            {!req.urgentReason && (
              <LeaveUrgentReasonForm actorId={actorId} requestId={req.id} onSuccess={reload} />
            )}
          </div>
          <div className="leave-branch">
            <span className="leave-branch__title">
              2. Rekan Cadangan: {req.backupEmployeeId ? "✓ Ditunjuk" : "⏳ Menunggu ditunjuk"}
            </span>
            {!req.backupEmployeeId && (
              <AssignBackupForm actorId={actorId} requestId={req.id} employees={employees} onSuccess={reload} />
            )}
          </div>
        </div>
      </div>
    ))}
  </section>
)}
```

**Kriteria penerimaan:**

- Permintaan dengan status PENDING_URGENT memunculkan section kelengkapan cuti mendadak
- Formulir alasan cuti mendadak disembunyikan jika urgentReason sudah terisi
- Formulir rekan cadangan disembunyikan jika backupEmployeeId sudah terisi
- Setelah kedua cabang tersimpan, reload dipanggil dan pengajuan berpindah status ke SUBMITTED

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Tampilkan informasi cuti mendadak pada ReviewItem dan pastikan filter SUBMITTED terjaga

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S7, S8

Perbarui LeaveReviewPanel untuk tetap memfilter permintaan cuti dengan status SUBMITTED (sehingga PENDING_URGENT tidak tampil sebelum kedua cabang selesai). Perbarui komponen anak ReviewItem untuk menampilkan informasi alasan mendadak (urgentReason) dan nama/indikator rekan cadangan bila tersedia.

**Alasan:** Sesuai BPMN, 'Tinjau permintaan cuti' baru boleh dilakukan setelah blok paralel selesai (R2 tercapai dan status berubah ke SUBMITTED). Atasan juga membutuhkan konteks alasan mendadak saat meninjau.

```tsx
// Pada ReviewItem:
<div className="leave-review__details">
  <p className="leave-review__who">
    {request.employeeName} · {request.days} hari
  </p>
  <p className="leave-muted">{formatRange(request.startDate, request.endDate)}</p>
  <p><strong>Alasan:</strong> {request.reason}</p>
  {request.urgentReason && (
    <p className="leave-urgent-badge">
      <strong>Alasan Mendadak:</strong> {request.urgentReason}
    </p>
  )}
  {request.backupEmployeeId && (
    <p className="leave-muted">
      <strong>Rekan Cadangan:</strong> {request.backupEmployeeId}
    </p>
  )}
</div>
```

**Kriteria penerimaan:**

- LeaveReviewPanel hanya menyaring permintaan dengan status SUBMITTED dan employeeId bukan actorId
- ReviewItem menampilkan alasan mendadak dan informasi cadangan jika data tersedia

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S11. Perbarui pemetaan STATUS_LABEL untuk mendukung status PENDING_URGENT

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S7, S8

Perbarui kamus STATUS_LABEL di frontend/features/leave/status.ts dengan menambahkan entri status PENDING_URGENT yang bernilai 'Menunggu kelengkapan'. Hal ini menjamin status permintaan cuti mendadak yang baru dibuat ditampilkan dengan label deskriptif sebelum kedua cabang paralel terpenuhi.

**Alasan:** Saat cuti mendadak diajukan, statusnya diinisialisasi sebagai PENDING_URGENT oleh domain. Komponen LeaveList dan tampilan lainnya memerlukan terjemahan label yang tepat agar tidak menghasilkan undefined.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  PENDING_URGENT: "Menunggu kelengkapan",
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['PENDING_URGENT'] menghasilkan teks 'Menunggu kelengkapan'
- TypeScript tidak melaporkan compile error untuk key status baru

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S12. Buat komponen formulir pengisian alasan cuti mendadak

**CREATE** `frontend/features/leave/leave-urgent-reason-form.tsx` · `LeaveUrgentReasonForm` · disimpulkan · 100%

Bergantung pada: S7, S8

Buat komponen React LeaveUrgentReasonForm yang menerima props actorId, requestId, dan onSuccess callback. Formulir ini memuat textarea untuk alasan mendadak dengan validasi wajib diisi dan maksimal 300 karakter. Saat formulir dikirim, fungsi API submitUrgentReason dipanggil dan onSuccess dijalankan membawa objek LeaveRequest terbaru.

**Alasan:** Sesuai BPMN task 'Tulis alasan cuti mendadak' (LV-023), karyawan harus mengisi alasan dengan batasan maksimal 300 karakter pada pengajuan cuti mendadak.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { submitUrgentReason, APIError, type LeaveRequest } from "@/lib/api";

interface LeaveUrgentReasonFormProps {
  actorId: string;
  requestId: string;
  onSuccess: (updated: LeaveRequest) => void;
}

export function LeaveUrgentReasonForm({ actorId, requestId, onSuccess }: LeaveUrgentReasonFormProps) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    const trimmed = reason.trim();
    if (!trimmed) {
      setError("Alasan mendadak wajib diisi.");
      return;
    }
    if (trimmed.length > 300) {
      setError("Alasan mendadak paling banyak 300 karakter.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await submitUrgentReason(actorId, requestId, trimmed);
      onSuccess(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan alasan cuti mendadak.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-urgent-form" onSubmit={handleSubmit}>
      <label htmlFor={`urgent-reason-${requestId}`} className="leave-label">
        Alasan Cuti Mendadak (maks. 300 karakter)
      </label>
      <textarea
        id={`urgent-reason-${requestId}`}
        rows={3}
        maxLength={300}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        placeholder="Tuliskan alasan pengajuan mendadak..."
        required
      />
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={submitting} className="leave-btn-primary">
        {submitting ? "Menyimpan..." : "Simpan Alasan"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir menolak pengiriman bila alasan kosong atau hanya spasi
- Karakter pada textarea dibatasi maksimal 300 karakter
- Memanggil submitUrgentReason dengan parameter yang sesuai dan memanggil callback onSuccess saat berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S13. Buat komponen formulir penunjukan rekan cadangan

**CREATE** `frontend/features/leave/assign-backup-form.tsx` · `AssignBackupForm` · disimpulkan · 100%

Bergantung pada: S7, S8

Buat komponen React AssignBackupForm yang menerima props actorId, requestId, employees, dan onSuccess callback. Komponen menampilkan elemen select untuk memilih rekan cadangan dari daftar karyawan, dengan menyaring/mengecualikan actorId (pemohon) agar tidak dapat memilih dirinya sendiri sesuai aturan BPMN. Saat disubmit, komponen memanggil assignBackupColleague dan meneruskan hasilnya ke onSuccess.

**Alasan:** Sesuai aktivitas BPMN 'Tunjuk rekan cadangan' (LV-024) dengan batasan 'Rekan cadangan adalah karyawan lain, bukan pemohon'.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { assignBackupColleague, APIError, type Employee, type LeaveRequest } from "@/lib/api";

interface AssignBackupFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onSuccess: (updated: LeaveRequest) => void;
}

export function AssignBackupForm({ actorId, requestId, employees, onSuccess }: AssignBackupFormProps) {
  const [backupId, setBackupId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const eligibleEmployees = employees.filter((e) => e.id !== actorId);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    if (!backupId) {
      setError("Pilih rekan cadangan terlebih dahulu.");
      return;
    }
    if (backupId === actorId) {
      setError("Rekan cadangan harus karyawan lain, bukan pemohon.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await assignBackupColleague(actorId, requestId, backupId);
      onSuccess(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menunjuk rekan cadangan.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-backup-form" onSubmit={handleSubmit}>
      <label htmlFor={`backup-select-${requestId}`} className="leave-label">
        Tunjuk Rekan Cadangan
      </label>
      <select
        id={`backup-select-${requestId}`}
        value={backupId}
        onChange={(e) => setBackupId(e.target.value)}
        required
      >
        <option value="">-- Pilih Rekan Cadangan --</option>
        {eligibleEmployees.map((emp) => (
          <option key={emp.id} value={emp.id}>
            {emp.name}
          </option>
        ))}
      </select>
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={submitting} className="leave-btn-primary">
        {submitting ? "Menyimpan..." : "Tunjuk Cadangan"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Daftar dropdown hanya menampilkan rekan kerja lain dan tidak memunculkan nama pemohon (actorId)
- Memanggil assignBackupColleague dengan parameter actorId, requestId, dan backupId yang dipilih
- Memanggil callback onSuccess dengan data yang telah diperbarui

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Tampilkan kolom informasi rekan cadangan pada LeaveList

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S7, S8

Perbarui komponen LeaveList di frontend/features/leave/leave-list.tsx untuk menampilkan kolom baru 'Cadangan' di header tabel dan sel data berisi ID/keterangan rekan cadangan (atau tanda '—' jika bukan cuti mendadak / belum ditunjuk). Pastikan label status mendukung PENDING_URGENT dengan style badge yang sesuai.

**Alasan:** Menjawab checklist ui.status_label untuk C5 agar karyawan dan atasan dapat melihat rekan cadangan yang ditunjuk langsung pada daftar permintaan cuti.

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
      <td>{r.backupEmployeeId || "—"}</td>
      <td>
        <span className={`leave-status leave-status--${r.status.toLowerCase().replace(/_/g, "-")}`}>
          {STATUS_LABEL[r.status] || r.status}
        </span>
      </td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Kolom 'Cadangan' muncul pada tabel riwayat cuti
- Menampilkan ID/nama rekan cadangan jika tersedia atau strip jika kosong
- Class styling status menggunakan format terstandar seperti leave-status--pending-urgent

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S15. Tambahkan aturan CSS untuk formulir kelengkapan cuti mendadak dan status pending-urgent

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S11, S12, S13, S14

Perbarui file frontend/features/leave/leave.css dengan menambahkan class styling untuk .leave-urgent-tasks, .leave-urgent-item, .leave-branch, .leave-urgent-form, .leave-backup-form, serta badge .leave-status--pending-urgent menggunakan variabel CSS yang sudah didefinisikan di globals.css.

**Alasan:** Mendukung tampilan form baru pada LeaveUrgentReasonForm dan AssignBackupForm serta badge status PENDING_URGENT agar serasi dengan desain tema Simple Cuti.

```css
.leave-urgent-tasks {
  margin-bottom: var(--space);
  border-left: 4px solid var(--color-pending);
}

.leave-urgent-item {
  padding: 12px 0;
  border-bottom: 1px solid var(--color-line);
}

.leave-urgent-item:last-child {
  border-bottom: none;
}

.leave-urgent-item__branches {
  display: grid;
  gap: var(--space);
  margin-top: 8px;
}

.leave-branch {
  background: var(--color-page);
  padding: 12px;
  border-radius: var(--radius);
}

.leave-branch__title {
  font-weight: 600;
  font-size: 0.875rem;
  display: block;
  margin-bottom: 8px;
}

.leave-urgent-form,
.leave-backup-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.leave-status--pending-urgent {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}
```

**Kriteria penerimaan:**

- Class .leave-status--pending-urgent menerapkan warna sesuai token --color-pending dan --color-pending-bg
- Tata letak formulir kelengkapan rapi dan konsisten dengan komponen form lainnya di leave.css

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S16. Uji logika penentuan cabang cuti mendadak dan non-mendadak di domain model

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S9, S10

Perbarui unit test domain leave_request_test.go untuk memvalidasi fungsi NewRequest dan guard IsMendadak. Pastikan pengajuan dengan selisih waktu mulai kurang dari 3 hari (72 jam) menghasilkan status StatusPendingUrgent ('PENDING_URGENT'), sedangkan pengajuan cuti dengan selisih waktu 3 hari atau lebih tetap berstatus StatusSubmitted ('SUBMITTED').

**Alasan:** Memenuhi checklist test.branches untuk keputusan 'Cuti mendadak?' pada C1 dan C2, serta test.existing pada C3 untuk memastikan inisialisasi status domain berjalan sesuai kontrak BPMN.

```go
func TestNewRequestMendadakBranch(t *testing.T) {
	reqMendadak, err := NewRequest(rina, now.Add(2*24*time.Hour), now.Add(4*24*time.Hour), "Mendadak", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if reqMendadak.Status != StatusPendingUrgent {
		t.Fatalf("want status PENDING_URGENT, got %s", reqMendadak.Status)
	}

	reqNormal, err := NewRequest(rina, now.Add(3*24*time.Hour), now.Add(5*24*time.Hour), "Terencana", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if reqNormal.Status != StatusSubmitted {
		t.Fatalf("want status SUBMITTED, got %s", reqNormal.Status)
	}
}
```

**Kriteria penerimaan:**

- NewRequest dengan tanggal mulai < 3 hari dari waktu pengajuan menghasilkan status domain StatusPendingUrgent.
- NewRequest dengan tanggal mulai >= 3 hari dari waktu pengajuan menghasilkan status domain StatusSubmitted.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S17. Uji alur application service untuk cabang mendadak, eksekusi cabang paralel, dan penunjukan rekan cadangan

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S15

Tambahkan dan perbarui pengujian di service_test.go untuk: (1) Submit pengajuan mendadak yang menghasilkan PENDING_URGENT, (2) Submit pengajuan normal yang menghasilkan SUBMITTED, (3) Eksekusi cabang paralel ProvideUrgentReason dan AssignBackup secara terpisah saat satu cabang belum selesai (status tetap PENDING_URGENT), (4) Transisi status menjadi SUBMITTED setelah kedua cabang terisi, dan (5) Penolakan AssignBackup jika menunjuk pemohon sendiri (ErrInvalidBackup).

**Alasan:** Mencakup checklist test.branches untuk C1, C2, C3 dan test.flow untuk C5 di application service layer.

```go
func TestUrgentLeaveParallelCompletion(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	urgentInput := SubmitInput{StartDate: "2026-11-11", EndDate: "2026-11-12", Reason: "Mendesak"}
	created, err := svc.Submit(context.Background(), "e-rina", urgentInput)
	if err != nil || created.Status != domain.StatusPendingUrgent {
		t.Fatalf("expected PENDING_URGENT, got %v (%+v)", err, created)
	}

	// Rekan cadangan tidak boleh diri sendiri
	_, err = svc.AssignBackup(context.Background(), "e-rina", created.ID, "e-rina")
	if !errors.Is(err, domain.ErrInvalidBackup) {
		t.Fatalf("want ErrInvalidBackup, got %v", err)
	}

	// Isi satu cabang: rekan cadangan valid
	oneBranch, err := svc.AssignBackup(context.Background(), "e-rina", created.ID, "e-dimas")
	if err != nil || oneBranch.Status != domain.StatusPendingUrgent {
		t.Fatalf("status must remain PENDING_URGENT until both done, got %v", err)
	}

	// Isi cabang kedua: alasan mendadak -> transisi ke SUBMITTED
	completed, err := svc.ProvideUrgentReason(context.Background(), "e-rina", created.ID, "Urusan keluarga darurat")
	if err != nil || completed.Status != domain.StatusSubmitted {
		t.Fatalf("want SUBMITTED after both branches complete, got %v (%+v)", err, completed)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan mendadak tersimpan dengan status PENDING_URGENT di store.
- AssignBackup dengan backupID == actorID ditolak dengan ErrInvalidBackup.
- Status tetap PENDING_URGENT jika hanya salah satu cabang paralel yang selesai.
- Status bertransisi ke SUBMITTED saat kedua cabang paralel (alasan mendadak dan rekan cadangan) selesai.

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S18. Uji endpoint HTTP untuk pengisian alasan mendadak dan penunjukan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S15

Perbarui handler_test.go untuk: (1) Menyesuaikan payload pengujian TestSubmitThenApprove agar menggunakan tanggal yang berjarak >= 3 hari sehingga tidak tertahan di status PENDING_URGENT, (2) Menguji POST /api/v1/leave-requests/{id}/urgent-reason dengan alasan valid dan invalid (>300 karakter atau kosong menghasilkan INVALID_URGENT_REASON), dan (3) Menguji POST /api/v1/leave-requests/{id}/backup dengan rekan valid dan rekan diri sendiri yang menghasilkan HTTP 422 INVALID_BACKUP.

**Alasan:** Menangani checklist test.existing untuk TestSubmitThenApprove (C3) dan checklist test.flow untuk C4 dan C5 pada layer HTTP handler.

```go
func TestSubmitUrgentReasonAndAssignBackupEndpoints(t *testing.T) {
	h := server(leavetest.NewStore())
	urgentPayload := `{"startDate":"2026-11-11","endDate":"2026-11-12","reason":"Darurat"}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", urgentPayload)
	id := body["data"].(map[string]any)["id"].(string)

	// C4: Validasi alasan > 300 karakter gagal
	longReason := strings.Repeat("a", 301)
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/urgent-reason", "e-rina", `{"reason":"`+longReason+`"}`)
	if code != http.StatusUnprocessableEntity || res["code"] != "INVALID_URGENT_REASON" {
		t.Fatalf("want 422 INVALID_URGENT_REASON, got %d %v", code, res)
	}

	// C5: Validasi rekan cadangan tidak boleh pemohon
	code, res = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup", "e-rina", `{"backupEmployeeId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity || res["code"] != "INVALID_BACKUP" {
		t.Fatalf("want 422 INVALID_BACKUP, got %d %v", code, res)
	}

	// C4 & C5: Pengisian sukses kedua cabang
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/urgent-reason", "e-rina", `{"reason":"Keluarga darurat"}`)
	if code != http.StatusOK { t.Fatalf("reason submit failed: %d", code) }
	code, res = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup", "e-rina", `{"backupEmployeeId":"e-dimas"}`)
	if code != http.StatusOK || res["data"].(map[string]any)["status"] != "SUBMITTED" {
		t.Fatalf("want 200 and SUBMITTED status, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- POST ke /urgent-reason dengan teks kosong atau lebih dari 300 karakter menghasilkan HTTP 422 dan code INVALID_URGENT_REASON.
- POST ke /backup dengan backupEmployeeId sama dengan actorId menghasilkan HTTP 422 dan code INVALID_BACKUP.
- Pengisian kedua cabang berhasil mengembalikan HTTP 200 dan memperbarui status permintaan menjadi SUBMITTED.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S19. Perbarui unit test LeaveRequestForm untuk mendukung respons permintaan cuti mendadak

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S9, S10

Perbarui file pengujian leave-request-form.test.tsx agar memverifikasi bahwa pengiriman form pengajuan cuti dapat menerima respons status pengajuan berupa PENDING_URGENT selain SUBMITTED dan memanggil callback onSubmitted dengan data yang sesuai.

**Alasan:** Memenuhi checklist test.ui pada C3 untuk memastikan form pengajuan memicu transisi state ke alur pengisian cabang paralel bila cuti mendadak diajukan.

```tsx
it("handles submission response when leave is pending urgent", async () => {
  const urgentCreated: api.LeaveRequest = {
    id: "r2",
    employeeId: "e-rina",
    employeeName: "Rina",
    startDate: "2026-11-11",
    endDate: "2026-11-12",
    days: 2,
    reason: "Darurat",
    status: "PENDING_URGENT",
    createdAt: "2026-11-10T09:00:00Z",
  };
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(urgentCreated);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await fill("2026-11-11", "2026-11-12", "Darurat");

  expect(submit).toHaveBeenCalledWith("e-rina", {
    startDate: "2026-11-11",
    endDate: "2026-11-12",
    reason: "Darurat",
  });
  expect(onSubmitted).toHaveBeenCalledWith(urgentCreated);
});
```

**Kriteria penerimaan:**

- LeaveRequestForm memanggil api.submitLeaveRequest dengan payload tanggal dan alasan.
- Callback onSubmitted dipanggil dengan objek LeaveRequest berstatus PENDING_URGENT.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:10-16` (exemplar)

#### S20. Buat komponen test untuk form pengisian alasan cuti mendadak

**CREATE** `frontend/features/leave/leave-urgent-reason-form.test.tsx` · `LeaveUrgentReasonFormTest` · disimpulkan · 100%

Bergantung pada: S15

Buat file test frontend/features/leave/leave-urgent-reason-form.test.tsx menggunakan React Testing Library dan Vitest untuk menguji LeaveUrgentReasonForm: (1) Validasi input textarea (wajib diisi, batas maksimal 300 karakter), (2) Pemanggilan API submitUrgentReason dengan parameter actorId, requestId, dan alasan yang diinput, dan (3) Pemanggilan callback onSuccess dengan objek hasil pembaruan.

**Alasan:** Memenuhi checklist test.ui pada C4 untuk user task baru 'Tulis alasan cuti mendadak'.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveUrgentReasonForm } from "./leave-urgent-reason-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveUrgentReasonForm", () => {
  it("validates empty reason and submits valid reason", async () => {
    const updated = { id: "r1", urgentReason: "Keluarga sakit" } as api.LeaveRequest;
    const submit = vi.spyOn(api, "submitUrgentReason").mockResolvedValue(updated);
    const onSuccess = vi.fn();
    const user = userEvent.setup();

    render(<LeaveUrgentReasonForm actorId="e-rina" requestId="r1" onSuccess={onSuccess} />);
    await user.click(screen.getByRole("button", { name: /simpan/i }));
    expect(screen.getByRole("alert")).toHaveTextContent("Alasan mendadak wajib diisi.");
    expect(submit).not.toHaveBeenCalled();

    await user.type(screen.getByPlaceholderText(/tuliskan alasan pengajuan mendadak/i), "Keluarga sakit");
    await user.click(screen.getByRole("button", { name: /simpan/i }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", "Keluarga sakit");
    expect(onSuccess).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Pesan error ditampilkan jika tombol simpan diklik tanpa mengisi alasan.
- submitUrgentReason dipanggil dengan argumen actorId, requestId, dan alasan yang telah di-trim.
- onSuccess dipanggil saat API berhasil menyimpan alasan.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:10-16` (exemplar)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S21. Buat komponen test untuk form penunjukan rekan cadangan

**CREATE** `frontend/features/leave/assign-backup-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S15

Buat file test frontend/features/leave/assign-backup-form.test.tsx menggunakan React Testing Library dan Vitest untuk menguji AssignBackupForm: (1) Memastikan opsi dropdown mengecualikan pemohon/aktor (tidak dapat memilih diri sendiri), (2) Validasi error jika belum memilih rekan cadangan, dan (3) Pemanggilan API assignBackupColleague serta pemanggilan callback onSuccess saat berhasil.

**Alasan:** Memenuhi checklist test.ui pada C5 untuk user task baru 'Tunjuk rekan cadangan'.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { AssignBackupForm } from "./assign-backup-form";

afterEach(() => vi.restoreAllMocks());

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

describe("AssignBackupForm", () => {
  it("excludes the requester and submits selected backup colleague", async () => {
    const updated = { id: "r1", backupEmployeeId: "e-dimas" } as api.LeaveRequest;
    const assign = vi.spyOn(api, "assignBackupColleague").mockResolvedValue(updated);
    const onSuccess = vi.fn();
    const user = userEvent.setup();

    render(<AssignBackupForm actorId="e-rina" requestId="r1" employees={employees} onSuccess={onSuccess} />);

    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText(/tunjuk rekan cadangan/i), "e-dimas");
    await user.click(screen.getByRole("button", { name: /tunjuk/i }));

    expect(assign).toHaveBeenCalledWith("e-rina", "r1", "e-dimas");
    expect(onSuccess).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Dropdown tidak menampilkan nama pemohon (actorId).
- Pemanggilan assignBackupColleague dilakukan dengan actorId, requestId, dan backupId yang dipilih.
- Callback onSuccess dijalankan dengan data hasil respon dari API.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' dievaluasi secara otomatis oleh sistem berdasarkan selisih tanggal mulai dan tanggal pengajuan, bukan melalui pilihan manual oleh pengguna di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Percabangan dihitung secara otomatis oleh sistem dari data pengajuan (tanggal mulai dan tanggal submit), sehingga tidak memerlukan endpoint atau parameter input keputusan terpisah pada API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S16, S17)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' dievaluasi otomatis oleh sistem dari tanggal pengajuan dan tanggal mulai, bukan merupakan pilihan input manual bagi pengguna pada UI form pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Keputusan percabangan dihitung secara otomatis oleh sistem di backend dari data tanggal pengajuan, tidak ada nilai enum atau parameter keputusan eksplisit yang dikirimkan melalui payload API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S16, S17)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.sync_all`: ditangani (S1, S4)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.complete_each`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.parallel`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.progress`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.after_block`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S16, S17)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.ui`: ditangani (S19)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.existing`: ditangani (S16, S18)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-023` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S3, S4, S5)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S18)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S20)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-024` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S3, S4, S5)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S17, S18)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S21)

## Asumsi

- Perhitungan selisih 'kurang dari 3 hari' dihitung berdasarkan selisih hari kalender antara tanggal pengajuan (now) dan tanggal mulai cuti (start_date).
- Perhitungan 'kurang dari 3 hari setelah tanggal pengajuan' dihitung berdasarkan selisih hari kalender antara tanggal mulai cuti dan tanggal pengajuan saat ini.
- Jika pengajuan bukan cuti mendadak (>= 3 hari), pengajuan langsung masuk ke status SUBMITTED dan dapat langsung ditinjau oleh atasan.
- Kedua tugas paralel dilakukan oleh pemohon (Karyawan) pada pengajuan yang telah tersimpan.
- Pengajuan cuti mendadak memerlukan penyimpanan data alasan tersendiri yang wajib diisi oleh karyawan pemohon sebelum proses dapat ditinjau oleh atasan.
- Daftar karyawan yang dapat dipilih sebagai rekan cadangan diambil dari data endpoint /api/v1/employees yang sudah ada.
- Form penunjukan rekan cadangan muncul bagi pemohon saat pengajuan teridentifikasi sebagai cuti mendadak.

## Risiko

- Perlu kepastian apakah transisi dari PENDING_URGENT ke SUBMITTED langsung dilakukan otomatis saat cabang terakhir dari blok paralel selesai diisi, atau memerlukan tindakan eksplisit 'Kirim Ulang/Submit' dari karyawan pemohon.
- Apakah atasan diizinkan meninjau permohonan cuti mendadak jika salah satu cabang paralel belum diisi, ataukah seluruh aksi review wajib diblokir hingga status beranjak ke SUBMITTED?
- Apakah nama karyawan untuk rekan cadangan perlu diekspos melalui relasi objek (misalnya backupEmployeeName) atau cukup menampilkan employeeId pada LeaveList dan ReviewItem?
- Apakah ada batas waktu (timeout/SLA) bagi pemohon untuk melengkapi alasan mendadak dan menunjuk rekan cadangan sebelum pengajuan dianggap kedaluwarsa atau dibatalkan otomatis?
- Perhitungan selisih tanggal pengajuan dan tanggal mulai (kurang dari 3 hari) perlu memperhatikan konsistensi zona waktu antara server database, backend Go, dan input frontend agar evaluasi cuti mendadak tidak ambigu di perbatasan hari kalender.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::IsMendadak`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::UpdateUrgentDetails`)
- item: a db step cannot address this checklist item (`state.sync_all`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitUrgentReason`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- item: a ui step cannot address this checklist item (`ui.status_label`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestMendadakBranch`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestUrgentLeaveParallelCompletion`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubmitUrgentReasonAndAssignBackupEndpoints`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 10 calls · 115681 tokens · 436 s
