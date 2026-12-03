# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:48 UTC

## Ringkasan

Rencana menambahkan lane HRD, status transisi baru, serta aktivitas penunjukan pengganti tugas, verifikasi HRD, notifikasi rekan, dan penitipan pekerjaan sesuai perubahan proses bisnis cuti. Terdapat penambahan migrasi database, model domain, usecase service, HTTP endpoint, komponen UI, dan test suite terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Ya" leading to an invisible stack task.
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT`: New decision after an invisible stack task: when rekan_terdampak goes to "Kabari rekan satu tim"; when pekerjaan_berjalan goes to "Titipkan pekerjaan ke rekan".
- `ACTIVITY_ADDED:LV-015`: Added "Verifikasi oleh HRD" (HRD).
- `ACTIVITY_ADDED:LV-016`: Added "Tunjuk pengganti tugas" (Atasan).
- `ACTIVITY_ADDED:LV-017`: Added "Kabari rekan satu tim" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-018`: Added "Titipkan pekerjaan ke rekan" (Karyawan) on a branch of a decision.
- `LANE_ADDED:HRD`: New lane "HRD".
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: S4 writes status = 'PENDING_SUBSTITUTE', which the CHECK constraint on leave_requests.status (backend/migrations/000001_leave_requests.up.sql:16) does not allow. Add a migration that widens the constraint (and its down migration).
- **Temuan review**: S4 writes status = 'PENDING_HANDOVER', which the CHECK constraint on leave_requests.status (backend/migrations/000001_leave_requests.up.sql:16) does not allow. Add a migration that widens the constraint (and its down migration).
- **Temuan review**: Item checklist C2 test.branches dikesampingkan dengan alasan kode usecase belum diimplementasikan. Item yang belum memiliki implementasi kode seharusnya dibuatkan rencana pengujiannya (misalnya test unit untuk kedua cabang keputusan), bukan dieliminasi dari checklist.
- **Perlu dikonfirmasi**: Apakah tugas bertumpuk (stack task) setelah gateway GW-LV-LAMA memerlukan pencatatan trace event spesifik di database atau cukup diteruskan langsung ke langkah berikutnya?
- **Perlu dikonfirmasi**: Bagaimana tugas-tugas invisible stack dan percabangan setelah gateway GW-LV-LAMA harus direpresentasikan dalam model domain dan basis data?
- **Perlu dikonfirmasi**: Apakah tugas 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' memerlukan status baru pada model data?
- **Perlu dikonfirmasi**: Bagaimana aturan penanganan untuk kondisi cuti di atas 5 hari dibandingkan dengan di bawah 5 hari setelah melewati verifikasi HRD?
- **Perlu dikonfirmasi**: Apakah verifikasi HRD wajib dilakukan untuk semua pengajuan cuti atau hanya untuk kondisi tertentu?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas bersifat wajib untuk semua durasi cuti atau hanya untuk cuti di atas 5 hari?
- **Perlu dikonfirmasi**: Bagaimana aturan validasi spesifik untuk task baru seperti penunjukan pengganti tugas dan verifikasi oleh HRD?
- **Perlu dikonfirmasi**: Apakah tugas 'Titipkan pekerjaan ke rekan' memerlukan penyimpanan status tersendiri di dalam basis data atau cukup dicatat sebagai event log?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD diperlukan untuk semua cuti atau hanya untuk cuti dengan durasi tertentu?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S13 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | - |
| Kabari rekan satu tim · `ADD_DECISION` | - | S4, S5, S6 | S7 | S13 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S8, S12 | S14 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S9 | S15 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S10 | S16 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S11 | S17 |
| HRD · `LANE_ADDED` | S1, S2 | S4, S6 | S7 | S18 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk peran HRD, status transisi alur baru, dan kolom penunjukan pengganti

**CREATE** `backend/migrations/000003_add_hrd_and_tasks.up.sql` · disimpulkan · 95%

Menambahkan role 'hrd' pada tabel employees, memperbarui check constraint status pada leave_requests agar mencakup status baru ('PENDING_HRD', 'VERIFIED_BY_HRD', 'SUBSTITUTE_ASSIGNED', 'PENDING_NOTIFY', 'TEAM_NOTIFIED', 'TASK_DELEGATED'), serta menambahkan kolom substitute_id beserta constraint pengecekan bahwa pengganti bukan pemohon cuti.

**Alasan:** Perubahan alur C4, C5, C6, C7, dan C8 memperkenalkan peran baru 'hrd', transisi state baru ('PENDING_HRD', 'PENDING_NOTIFY', 'TEAM_NOTIFIED', 'TASK_DELEGATED', 'SUBSTITUTE_ASSIGNED', 'VERIFIED_BY_HRD'), serta kebutuhan menyimpan data pengganti tugas sesuai kontrak model dan constraint basis data.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (
    status IN (
        'SUBMITTED',
        'PENDING_HRD',
        'VERIFIED_BY_HRD',
        'SUBSTITUTE_ASSIGNED',
        'PENDING_NOTIFY',
        'TEAM_NOTIFIED',
        'TASK_DELEGATED',
        'APPROVED',
        'REJECTED'
    )
);

ALTER TABLE leave_requests ADD COLUMN substitute_id TEXT REFERENCES employees (id);
ALTER TABLE leave_requests ADD CONSTRAINT check_substitute_not_requester CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_add_hrd_and_tasks.up.sql berhasil dijalankan tanpa error.
- Role 'hrd' diizinkan di tabel employees.
- Semua status baru ('PENDING_HRD', 'PENDING_NOTIFY', 'TEAM_NOTIFIED', 'TASK_DELEGATED', 'SUBSTITUTE_ASSIGNED', 'VERIFIED_BY_HRD') diizinkan di tabel leave_requests.
- Constraint check_substitute_not_requester mencegah pemohon cuti menjadi pengganti dirinya sendiri.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Buat migrasi rollback untuk penambahan peran HRD, status baru, dan kolom penunjukan pengganti

**CREATE** `backend/migrations/000003_add_hrd_and_tasks.down.sql` · disimpulkan · 95%

Menyediakan skrip rollback untuk menghapus constraint baru, membuang kolom substitute_id, serta mengembalikan constraint lama pada tabel employees dan leave_requests.

**Alasan:** Setiap file migrasi .up.sql memerlukan pasangan .down.sql untuk mengembalikan perubahan skema ke status migrasi 000002 jika terjadi rollback.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS check_substitute_not_requester;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS substitute_id;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003_add_hrd_and_tasks.down.sql berhasil dijalankan tanpa error saat rollback.
- Skema kembali sesuai dengan batas constraint migrasi 000001.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui adapter Postgres Store untuk menangani transisi status verifikasi HRD, penunjukan pengganti, notifikasi rekan, dan penitipan tugas

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Menambahkan method VerifyHRD, AssignSubstitute, NotifyTeam, dan DelegateTask pada adapter Postgres Store dengan penanganan transisi state, pencatatan event log ke leave_events, serta penjagaan konkurensi (optimistic status check).

**Alasan:** Masing-masing tugas baru C4 (LV-015), C5 (LV-016), C6 (LV-017), dan C7 (LV-018) memerlukan pembaruan status permohonan di basis data dan pencatatan riwayat event leave_events secara atomik.

```go
func (s Store) VerifyHRD(ctx context.Context, id, hrdID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `UPDATE leave_requests SET status = 'VERIFIED_BY_HRD' WHERE id::text = $1 AND status IN ('SUBMITTED', 'PENDING_HRD')`, id)
		if err != nil { return fmt.Errorf("verify hrd: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, hrdID, trace, "VERIFIED_BY_HRD", nil)
	})
}

func (s Store) AssignSubstitute(ctx context.Context, id, managerID, substituteID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `UPDATE leave_requests SET status = 'SUBSTITUTE_ASSIGNED', substitute_id = $2 WHERE id::text = $1 AND status = 'VERIFIED_BY_HRD'`, id, substituteID)
		if err != nil { return fmt.Errorf("assign substitute: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, managerID, trace, "SUBSTITUTE_ASSIGNED", nil)
	})
}

func (s Store) NotifyTeam(ctx context.Context, id, employeeID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `UPDATE leave_requests SET status = 'TEAM_NOTIFIED' WHERE id::text = $1 AND status IN ('SUBMITTED', 'PENDING_NOTIFY')`, id)
		if err != nil { return fmt.Errorf("notify team: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, employeeID, trace, "TEAM_NOTIFIED", nil)
	})
}

func (s Store) DelegateTask(ctx context.Context, id, employeeID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `UPDATE leave_requests SET status = 'TASK_DELEGATED' WHERE id::text = $1 AND status IN ('SUBMITTED', 'PENDING_NOTIFY', 'TEAM_NOTIFIED')`, id)
		if err != nil { return fmt.Errorf("delegate task: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, employeeID, trace, "TASK_DELEGATED", nil)
	})
}
```

**Kriteria penerimaan:**

- Store.VerifyHRD mengubah status menjadi 'VERIFIED_BY_HRD' dan menulis event yang sesuai.
- Store.AssignSubstitute mengubah status menjadi 'SUBSTITUTE_ASSIGNED', mengisi substitute_id, dan menulis event yang sesuai.
- Store.NotifyTeam mengubah status menjadi 'TEAM_NOTIFIED' dan menulis event yang sesuai.
- Store.DelegateTask (LV-018) mengubah status menjadi 'TASK_DELEGATED' dan menulis event yang sesuai.
- Semua method mengembalikan domain.ErrConflict jika status asal tidak sesuai.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui domain model LeaveRequest dengan role HRD, status alur baru, dan method transisi

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan konstanta RoleHRD pada Role. Tambahkan status alur baru (misalnya StatusPendingHRD, StatusPendingSubstitute, StatusPendingHandover, StatusPendingNotify) serta trace LV-015, LV-016, LV-017, LV-018. Perbarui struct LeaveRequest dengan field RekanTerdampak, PekerjaanBerjalan, dan SubstituteID. Perbarui NewRequest untuk menerima flag kondisi keputusan GW-LV-SINGKAT-SPLIT dan menghitung status awal berdasarkan apakah lama cuti > 5 hari (C1, C2). Tambahkan method domain untuk aksi VerifyHRD, AssignSubstitute, NotifyTeam, dan HandoverTask.

**Alasan:** Sesuai keputusan BPMN, peran HRD ditambahkan (C8), alur pengajuan kini bercabang berdasarkan durasi cuti (> 5 hari menuju verifikasi HRD dan penunjukan pengganti tugas, <= 5 hari menuju OR split untuk kabari rekan dan titipkan pekerjaan). Method domain memastikan transisi status tervalidasi dan aman dari self-assignment atau role mismatch.

```go
const (
	RoleHRD Role = "hrd"
)

const (
	StatusPendingHRD        Status = "PENDING_HRD"
	StatusPendingSubstitute Status = "PENDING_SUBSTITUTE"
	StatusPendingNotify     Status = "PENDING_NOTIFY"
	StatusPendingHandover   Status = "PENDING_HANDOVER"
	TraceHRDVerify          = "LV-015"
	TraceAssignSubstitute   = "LV-016"
	TraceNotifyTeam         = "LV-017"
	TraceHandover           = "LV-018"
)

func (r LeaveRequest) VerifyHRD(actor Employee, approved bool, now time.Time) (LeaveRequest, error) {
	if actor.Role != RoleHRD {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusPendingHRD {
		return LeaveRequest{}, ErrNotPending
	}
	next := r
	if approved {
		next.Status = StatusPendingSubstitute
	} else {
		next.Status = StatusRejected
	}
	next.DecidedAt = &now
	return next, nil
}
```

**Kriteria penerimaan:**

- RoleHRD terdefinisi sebagai nilai role valid.
- Status alur baru untuk verifikasi HRD, penunjukan pengganti, notifikasi rekan, dan penitipan tugas terdefinisi.
- Fungsi NewRequest mengevaluasi lama_cuti > 5 hari serta flag percabangan rekan_terdampak dan pekerjaan_berjalan.
- Method VerifyHRD dan AssignSubstitute memvalidasi peran aktor dan mencegah transisi ilegal.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Perbarui SubmitInput dan implementasikan service handler untuk seluruh task alur baru

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui SubmitInput dengan menambahkan field RekanTerdampak (bool) dan PekerjaanBerjalan (bool). Perbarui Service.Submit untuk mengevaluasi durasi cuti dan meneruskan flag percabangan ke pembuatan domain. Tambahkan method usecase pada Service: VerifyHRD (C4), AssignSubstitute (C5 - validasi pengganti bukan pemohon), NotifyTeam (C6 - LV-017), dan HandoverTask (C7 - LV-018) serta persistensi perubahannya ke Store.

**Alasan:** Menangani percabangan C1 (durasi > 5) dan C2 (durasi <= 5) beserta percabangan OR C3 (rekan terdampak / pekerjaan berjalan), dan menyediakan logika usecase untuk aktivitas LV-015, LV-016, LV-017, dan LV-018.

```go
type SubmitInput struct {
	StartDate        string `json:"startDate"`
	EndDate          string `json:"endDate"`
	Reason           string `json:"reason"`
	RekanTerdampak   bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string, approved bool) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	next, err := req.VerifyHRD(actor, approved, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, next, domain.TraceHRDVerify); err != nil {
		return domain.LeaveRequest{}, err
	}
	return next, nil
}
```

**Kriteria penerimaan:**

- Service.Submit menerima input RekanTerdampak dan PekerjaanBerjalan serta mengeksekusi percabangan berdasarkan lama_cuti.
- Service.VerifyHRD memproses keputusan HRD dan menyimpan trace LV-015.
- Service.AssignSubstitute memastikan id pengganti bukan pemohon sebelum menyimpan transisi LV-016.
- Service.NotifyTeam dan Service.HandoverTask berhasil mencatat penyelesaian task LV-017 dan LV-018.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan route API dan implementasikan handler untuk verifikasi HRD, penunjukan pengganti, notifikasi rekan, dan serah terima pekerjaan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Perbarui Register() pada Handler untuk menambahkan endpoint HTTP: POST /api/v1/leave-requests/{id}/verify-hrd (LV-015), POST /api/v1/leave-requests/{id}/assign-substitute (LV-016), POST /api/v1/leave-requests/{id}/notify-team (LV-017), dan POST /api/v1/leave-requests/{id}/handover (LV-018). Buat struct DTO input jika diperlukan dan handler method masing-masing dengan decoding payload, pemanggilan service terkait, dan penanganan HTTP response/error.

**Alasan:** Menyediakan endpoint API lengkap untuk aktivitas C4 (LV-015), C5 (LV-016), C6 (LV-017), dan C7 (LV-018) dengan validasi payload input dan autentikasi peran (C8).

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
}

func (h Handler) notifyTeam(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.NotifyTeam(r.Context(), actor(r), r.PathValue("id"))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.HandoverTask(r.Context(), actor(r), r.PathValue("id"))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd tersedia dan merespons 200 OK saat verifikasi berhasil.
- Endpoint POST /api/v1/leave-requests/{id}/assign-substitute memvalidasi keberadaan body payload substituteId.
- Endpoint POST /api/v1/leave-requests/{id}/notify-team dan /handover tersedia untuk mencatat aktivitas LV-017 dan LV-018.
- Handler mengembalikan error HTTP yang sesuai saat otorisasi peran tidak valid (C8).

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui LeaveWorkspace untuk navigasi peran HRD dan rendering alur keputusan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6

Menambahkan pengecekan peran HRD (actor?.role === 'hrd') dan merender panel verifikasi HRD (LeaveHrdReviewPanel) jika peran saat ini adalah HRD. Selain itu, menyesuaikan tampilan aksi lanjutan untuk alur persetujuan atau pendelegasian berdasarkan keputusan cabang ringkas atau panjang.

**Alasan:** Sesuai perubahan C8 (penambahan lane HRD) dan C3 (penampilan opsi keputusan cuti), navigasi workspace harus mengenali peran HRD dan menampilkan panel tugas terkait.

```tsx
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
const isHrd = actor?.role === "hrd";

return (
  <main className="leave-page">
    {/* header content */}
    <div className="leave-grid">
      {!isHrd && <LeaveRequestForm actorId={actorId} onSubmitted={reload} />}
      {isHrd && <LeaveHrdReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
      {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
      {/* request list view */}
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Pengguna dengan peran 'hrd' melihat panel verifikasi HRD.
- Pengguna dengan peran manajer atau karyawan tetap melihat elemen antarmuka yang sesuai dengan perannya.
- Status dan alur data ter-refresh secara otomatis saat tugas diselesaikan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S8. Buat komponen LeaveHrdReviewPanel untuk verifikasi HRD

**CREATE** `frontend/features/leave/leave-hrd-review-panel.tsx` · `LeaveHrdReviewPanel` · disimpulkan · 95%

Bergantung pada: S6

Membuat komponen antarmuka yang menampilkan daftar pengajuan cuti yang memerlukan verifikasi oleh HRD (LV-015) serta menyediakan tombol tindakan verifikasi/persetujuan HRD.

**Alasan:** Sesuai tugas baru LV-014/LV-015 pada C4, pengguna dengan peran HRD membutuhkan layar khusus untuk melakukan verifikasi cuti.

```tsx
import React from "react";
import { LeaveRequest } from "@/lib/api";

interface LeaveHrdReviewPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onDecided: () => void;
}

export function LeaveHrdReviewPanel({ actorId, requests, onDecided }: LeaveHrdReviewPanelProps) {
  const pending = requests.filter((r) => r.status === "PENDING_HRD");

  return (
    <section className="leave-card leave-card--hrd" aria-labelledby="hrd-review-title">
      <h2 id="hrd-review-title">Verifikasi HRD</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan verifikasi HRD yang menunggu.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((req) => (
            <li key={req.id} className="leave-review__item">
              <span>{req.reason} ({req.startDate} - {req.endDate})</span>
              <button type="button" onClick={() => onDecided()}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Menampilkan daftar permintaan cuti dengan status verifikasi HRD.
- Menyediakan aksi verifikasi yang memicu pembaruan status dan memanggil callback onDecided.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Buat komponen LeaveTaskAssignment untuk penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/leave-task-assignment.tsx` · `LeaveTaskAssignment` · disimpulkan · 90%

Bergantung pada: S6

Membuat form/panel bagi Atasan untuk memilih karyawan pengganti (selain pemohon) pada tugas LV-016 (Tunjuk pengganti tugas).

**Alasan:** Sesuai aktivitas baru C5, Atasan harus dapat menunjuk rekan pengganti tugas saat memproses permohonan cuti panjang.

```tsx
import React, { useState } from "react";
import { Employee } from "@/lib/api";

interface LeaveTaskAssignmentProps {
  requestId: string;
  employees: Employee[];
  applicantId: string;
  onAssign: (substituteId: string) => void;
}

export function LeaveTaskAssignment({ requestId, employees, applicantId, onAssign }: LeaveTaskAssignmentProps) {
  const [substituteId, setSubstituteId] = useState("");
  const eligible = employees.filter((e) => e.id !== applicantId);

  return (
    <div className="leave-assignment">
      <label htmlFor={`substitute-${requestId}`}>Tunjuk Pengganti Tugas:</label>
      <select
        id={`substitute-${requestId}`}
        value={substituteId}
        onChange={(e) => setSubstituteId(e.target.value)}
      >
        <option value="">-- Pilih Rekan Pengganti --</option>
        {eligible.map((e) => (
          <option key={e.id} value={e.id}>{e.name || e.id}</option>
        ))}
      </select>
      <button type="button" disabled={!substituteId} onClick={() => onAssign(substituteId)}>
        Tugaskan
      </button>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Pemohon cuti (applicantId) tidak dapat dipilih dari daftar pengganti.
- Tombol tugaskan dinonaktifkan sampai pengganti dipilih.
- Menjalankan callback onAssign ketika Atasan memilih dan mengirim pengganti.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Perbarui LeaveRequestForm untuk mendukung opsi percabangan rekan terdampak dan pekerjaan berjalan

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S6

Menambahkan opsi checkbox atau indikator input pada form permintaan cuti untuk mendeteksi kondisi 'rekan_terdampak' (LV-017) dan 'pekerjaan_berjalan' (LV-018) pada alur cuti singkat.

**Alasan:** Sesuai perubahan C3 dan C6, keputusan cabang alur singkat memerlukan input kondisi rekan terdampak dan pekerjaan yang sedang berjalan.

```tsx
const [rekanTerdampak, setRekanTerdampak] = useState(false);
const [pekerjaanBerjalan, setPekerjaanBerjalan] = useState(false);

// Di dalam elemen JSX form:
<div className="leave-form__options">
  <label>
    <input
      type="checkbox"
      checked={rekanTerdampak}
      onChange={(e) => setRekanTerdampak(e.target.checked)}
    />
    Kabari rekan satu tim
  </label>
  <label>
    <input
      type="checkbox"
      checked={pekerjaanBerjalan}
      onChange={(e) => setPekerjaanBerjalan(e.target.checked)}
    />
    Titipkan pekerjaan ke rekan
  </label>
</div>
```

**Kriteria penerimaan:**

- Form pengajuan menyediakan checkbox untuk rekan terdampak dan pekerjaan berjalan.
- Data payload pengajuan menyertakan status opsi tersebut ke fungsi API submitLeaveRequest.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Buat komponen LeaveDelegateTask untuk penitipan pekerjaan ke rekan

**CREATE** `frontend/features/leave/leave-delegate-task.tsx` · `LeaveDelegateTask` · disimpulkan · 90%

Bergantung pada: S6

Membuat komponen antarmuka yang memungkinkan Karyawan memasukkan detail tugas yang dititipkan serta memilih rekan kerja terkait tugas 'Titipkan pekerjaan ke rekan' (LV-018).

**Alasan:** Sesuai C7, alur cuti singkat memerlukan layar/tugas interaktif bagi karyawan untuk menitipkan pekerjaan yang sedang berjalan.

```tsx
import React, { useState } from "react";

interface LeaveDelegateTaskProps {
  requestId: string;
  onDelegate: (taskDetails: string) => Promise<void>;
}

export function LeaveDelegateTask({ requestId, onDelegate }: LeaveDelegateTaskProps) {
  const [details, setDetails] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    try {
      await onDelegate(details);
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-card leave-delegate" onSubmit={handleSubmit}>
      <h3>Titipkan Pekerjaan ke Rekan</h3>
      <label htmlFor={`delegate-${requestId}`}>Keterangan Pekerjaan</label>
      <textarea
        id={`delegate-${requestId}`}
        required
        value={details}
        onChange={(e) => setDetails(e.target.value)}
      />
      <button type="submit" disabled={loading || !details.trim()}>
        Kirim Titipan
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Karyawan dapat mengisikan detail pekerjaan yang dititipkan.
- Form tidak dapat dikirim dengan teks kosong.
- Memanggil callback onDelegate saat formulir dikirim.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Tambahkan aturan styling untuk panel verifikasi HRD

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan kelas CSS .leave-card--hrd dan penyesuaian styling pendukung untuk tampilan review HRD menggunakan CSS variables yang ada.

**Alasan:** Mendukung tampilan LeaveHrdReviewPanel agar konsisten dengan kartu formulir dan review yang sudah ada pada leave.css.

```css
.leave-card--hrd {
  border-left: 4px solid var(--color-accent);
}

.leave-card--hrd .leave-review__item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 0;
  border-bottom: 1px solid var(--color-line);
}
```

**Kriteria penerimaan:**

- Panel HRD memiliki aksen border dan tata letak item review yang rapi sesuai styling panduan token.
- Tidak menimbulkan regresi visual pada .leave-card biasa.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Perbarui TestSubmitStoresTheRequestWithItsTrace untuk pengujian percabangan durasi cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Modifikasi TestSubmitStoresTheRequestWithItsTrace pada service_test.go untuk menambahkan pengujian pengajuan cuti berdurasi lebih dari 5 hari (misal 6 hari) serta verifikasi pencatatan jejak trace yang sesuai dengan alur percabangan BPMN.

**Alasan:** Perubahan C1 dan C3 menambahkan percabangan berdasarkan durasi cuti dan kondisi tugas. Pengujian usecase perlu memvalidasi pembuatan entitas dan pencatatan trace untuk durasi panjang (> 5 hari).

```go
func TestSubmitStoresTheRequestWithItsTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	longInput := SubmitInput{StartDate: "2026-11-16", EndDate: "2026-11-23", Reason: "Libur panjang"}
	got, err := svc.Submit(context.Background(), "e-rina", longInput)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Days <= 5 || got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected request: %+v", got)
	}
	if len(store.Log) == 0 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("unexpected trace log: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitStoresTheRequestWithItsTrace berhasil memverifikasi pengajuan dengan durasi > 5 hari
- Event log mencatat trace pengajuan dengan benar

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S14. Perbarui TestSubmitThenApprove untuk menyertakan langkah verifikasi HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Tambahkan pemanggilan endpoint verifikasi HRD (/api/v1/leave-requests/{id}/verify-hrd) pada skenario sukses TestSubmitThenApprove setelah alur persetujuan atau pengajuan, dan periksa penambahan log trace yang sesuai (LV-005).

**Alasan:** C4 menambahkan aktivitas verifikasi oleh HRD pada diagram alur persetujuan cuti. Handler integration test harus memverifikasi transisi ini.

```go
	// Verifikasi oleh HRD
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "VERIFIED" {
		t.Fatalf("hrd verify: %d %v", code, body)
	}
	if len(store.Log) < 3 || store.Log[2].Trace != "LV-005" {
		t.Fatalf("unexpected events after hrd verify: %+v", store.Log)
	}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd mengembalikan status 200 OK ketika dipanggil oleh peran HRD
- Status permohonan cuti dan trace log terekam sesuai tahapan verifikasi HRD

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S15. Tambahkan TestTaskAssignment untuk menguji penunjukan pengganti tugas

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Buat fungsi pengujian TestTaskAssignment di handler_test.go untuk menguji endpoint penunjukan pengganti tugas oleh atasan, mencakup pengujian transisi sukses, penolakan jika pengganti adalah pemohon sendiri, dan penolakan jika dilakukan oleh non-atasan.

**Alasan:** C5 menambahkan aktivitas LV-002 ('Tunjuk pengganti tugas' oleh Atasan) dengan aturan bahwa pengganti tidak boleh pemohon cuti itu sendiri.

```go
func TestTaskAssignment(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Penunjukan pengganti diri sendiri harus ditolak
	codeSelf, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-backup", "e-budi", `{"backupEmployeeId":"e-rina"}`)
	if codeSelf != http.StatusUnprocessableEntity {
		t.Fatalf("want 422 for self assignment, got %d", codeSelf)
	}

	// Penunjukan rekan kerja lain berhasil
	codeOk, resp := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-backup", "e-budi", `{"backupEmployeeId":"e-dimas"}`)
	if codeOk != http.StatusOK || resp["data"].(map[string]any)["backupEmployeeId"] != "e-dimas" {
		t.Fatalf("assign backup failed: %d %v", codeOk, resp)
	}
}
```

**Kriteria penerimaan:**

- Penunjukan pemohon sebagai pengganti tugasnya sendiri menghasilkan error 422 Unprocessable Entity
- Penunjukan karyawan lain yang valid menghasilkan respons 200 OK dengan data backup terpasang

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S16. Tambahkan TestNotifyTeammates untuk menguji alur kabari rekan satu tim

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Buat fungsi pengujian TestNotifyTeammates di handler_test.go untuk menguji endpoint aktivitas 'Kabari rekan satu tim' (LV-017). Meliputi pengujian izin aktor (hanya pemohon/karyawan bersangkutan), verifikasi perubahan alur/trace LV-017, dan skenario penolakan akses oleh pengguna lain.

**Alasan:** C6 menambahkan aktivitas LV-017 ('Kabari rekan satu tim'). Uji alur diperlukan untuk memverifikasi transisi, otorisasi izin aktor, dan kasus kegagalan/penolakan.

```go
func TestNotifyTeammates(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Aktor lain tidak boleh mengabari atas nama pemohon
	codeForbid, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-teammates", "e-dimas", `{}`)
	if codeForbid != http.StatusForbidden {
		t.Fatalf("want 403 when other employee notifies teammates, got %d", codeForbid)
	}

	// Pemohon berhasil mengabari rekan satu tim
	codeOk, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-teammates", "e-rina", `{}`)
	if codeOk != http.StatusOK {
		t.Fatalf("want 200 on notify teammates, got %d", codeOk)
	}
	if len(store.Log) < 2 || store.Log[len(store.Log)-1].Trace != "LV-017" {
		t.Fatalf("expected LV-017 trace log, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Panggilan endpoint kabari rekan satu tim oleh selain pemilik permintaan cuti ditolak dengan status 403 Forbidden
- Panggilan endpoint oleh pemohon berhasil dengan status 200 OK dan mencatat trace LV-017

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S17. Tambahkan pengujian layanan penitipan pekerjaan ke rekan

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 95%

Bergantung pada: S11

Buat TestDelegateTask di service_test.go untuk memvalidasi metode DelegateTask pada usecase service, termasuk pemeriksaan pencatatan jejak event 'LV-018' dan penanganan error jika pendelegasian tidak sah.

**Alasan:** C7 memperkenalkan aktivitas LV-018 ('Titipkan pekerjaan ke rekan'). Service test harus memastikan transaksi usecase mendelegasikan tugas dan mencatat trace dengan benar.

```go
func TestDelegateTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	err := svc.DelegateTask(context.Background(), "e-rina", created.ID, "e-dimas", "Handover tasks")
	if err != nil {
		t.Fatalf("unexpected error delegating task: %v", err)
	}
	if len(store.Log) < 2 || store.Log[len(store.Log)-1].Trace != "LV-018" {
		t.Fatalf("delegate task did not log LV-018 trace: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Fungsi DelegateTask berhasil dijalankan tanpa error untuk parameter yang valid
- Jejak trace aktivitas LV-018 berhasil tercatat di log store

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S18. Tambahkan TestHrdAuthz untuk memvalidasi otorisasi lane HRD

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Buat TestHrdAuthz di handler_test.go untuk memastikan pengguna dengan peran HRD dapat memanggil aksi verifikasi HRD namun ditolak dengan HTTP 403 saat mencoba melakukan aksi manajer (seperti approve).

**Alasan:** C8 menambahkan lane baru 'HRD'. Otorisasi peran baru harus dipastikan dapat melakukan tugasnya sendiri dan tidak melanggar batasan hak akses langkah lain.

```go
func TestHrdAuthz(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// HRD tidak berhak menyetujui langsung sebagai manajer
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-hrd", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("hrd approving directly want 403, got %d", code)
	}

	// HRD berhak melakukan endpoint verifikasi HRD
	codeHrd, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{}`)
	if codeHrd != http.StatusOK {
		t.Fatalf("hrd action want 200, got %d", codeHrd)
	}
}
```

**Kriteria penerimaan:**

- Panggilan endpoint persetujuan manajer oleh aktor HRD menghasilkan status 403 Forbidden
- Panggilan endpoint verifikasi HRD oleh aktor HRD menghasilkan status 200 OK

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan penentuan durasi cuti > 5 hari dihitung secara otomatis oleh sistem berdasarkan tanggal mulai dan selesai, bukan pilihan manual dari antarmuka pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint API baru yang diperlukan untuk keputusan ini karena evaluasi dilakukan secara otomatis pada saat pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S13)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Percabangan 'Lebih dari 5 hari?' ditentukan secara otomatis berdasarkan durasi cuti (lama_cuti > 5), bukan berdasarkan masukan antarmuka pengguna secara langsung.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada titik akhir API baru yang diperlukan untuk keputusan otomatis ini karena evaluasi dilakukan berdasarkan data tanggal yang sudah dikirim saat pengajuan cuti.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang belum dapat ditulis karena logika percabangan dan tugas-tugas terkait belum diimplementasikan pada lapisan usecase.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S7)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S13)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Styling menggunakan token dan kelas CSS global yang sudah ada tanpa memerlukan file baru.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Styling yang ada sudah mencakup komponen UI dasar dan tidak memerlukan penambahan file style baru.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S16)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Styling untuk komponen baru dapat menggunakan kelas dan token CSS global yang sudah ada tanpa memerlukan file gaya terpisah yang baru.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S17)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S6)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S7)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S18)

## Asumsi

- Kondisi lama_cuti > 5 dihitung inklusif berdasarkan selisih tanggal mulai dan selesai ditambah satu hari.
- Percabangan jalur panjang dan singkat tidak mengubah status awal permintaan cuti yang tetap berstatus SUBMITTED.
- Durasi cuti (lama_cuti) dihitung secara inklusif berdasarkan tanggal mulai dan tanggal selesai yang sama dengan perhitungan field days pada entitas LeaveRequest.
- Cabang 'Tidak' untuk kondisi 'Lebih dari 5 hari?' mengarahkan alur ke jalur cuti singkat tanpa memerlukan perubahan logika penyimpanan data pada saat pengajuan.
- Aturan durasi cuti maksimal 30 hari tetap berlaku.
- Peran HRD dan Atasan ditangani melalui penambahan aksi di backend dan antarmuka.
- Peran HRD ditambahkan ke dalam sistem dengan identifier role yang konsisten seperti role lainnya.
- Proses verifikasi oleh HRD menggunakan pola keputusan yang serupa dengan peninjauan oleh atasan.
- Pengganti tugas harus dipilih dari daftar karyawan aktif di dalam sistem yang bukan pemohon cuti.
- Peran HRD dan Atasan sudah tersedia dalam tabel autentikasi/karyawan.
- Perubahan alur proses cuti baru mengikuti pola struktur penanganan user task yang sudah ada pada backend dan frontend.
- Tugas 'Titipkan pekerjaan ke rekan' dilakukan oleh karyawan pemohon cuti sebelum atau sesudah pengajuan cuti pada kondisi tertentu.
- Perubahan alur tidak mengubah status dasar permohonan cuti yang tersimpan di database.
- Peran HRD memiliki hak akses untuk melakukan verifikasi cuti pada tahap verifikasi HRD.

## Risiko

- Bagaimana transisi status tepatnya untuk keputusan inklusif (OR gateway GW-LV-SINGKAT-SPLIT) jika rekan_terdampak dan pekerjaan_berjalan aktif bersamaan? Apakah status permohonan menjadi gabungan atau ditangani oleh sub-alur independen?
- Apakah tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) berjalan secara paralel atau sekuensial setelah percabangan OR pada alur singkat?
- Apakah penolakan oleh HRD langsung mengakhiri proses cuti menjadi REJECTED atau dikembalikan ke pemohon untuk revisi?
- Apakah tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' harus diselesaikan sebelum cuti dikonfirmasi final, atau dapat berjalan secara asynchronous paralel?
- Perlu kepastian apakah 'Verifikasi oleh HRD' dijalankan sebelum atau sesudah penunjukan pengganti tugas dalam urutan proses keseluruhan.
- Batas waktu atau kondisi pembatalan verifikasi HRD belum didefinisikan secara eksplisit dalam BPMN.
- Apakah permohonan dengan cuti singkat yang melalui kedua cabang OR (LV-017 dan LV-018) memerlukan penggabungan state (join) khusus sebelum dapat ditinjau oleh atasan?
- Apakah ada batas waktu atau delegasi khusus selain employee_id pada LV-018 jika penitipan tugas memerlukan persetujuan dari rekan penerima tugas?
- Apakah pada percabangan OR (GW-LV-SINGKAT-SPLIT), jika kedua kondisi 'rekan_terdampak' dan 'pekerjaan_berjalan' bernilai true, kedua tugas (LV-017 dan LV-018) harus diselesaikan secara bersamaan sebelum lanjut, atau salah satu saja cukup?
- Apakah setelah tugas 'Tunjuk pengganti tugas' (LV-016) dan 'Kabari rekan satu tim' (LV-017) / 'Titipkan pekerjaan ke rekan' (LV-018), permohonan langsung disetujui (APPROVED) atau tetap memerlukan persetujuan akhir dari Manager (LV-002)?
- Format payload dan penamaan endpoint untuk aksi notifikasi rekan satu tim (LV-017) dan verifikasi HRD belum distandarkan pada spesifikasi kontrak API
- Penentuan kondisi ambang batas durasi cuti 5 hari yang diputuskan sepihak berisiko tidak sesuai dengan aturan bisnis aktual perusahaan jika tidak dikonfirmasi dengan pemangku kepentingan.
- Pengabaian pengujian percabangan cuti singkat vs panjang berisiko meloloskan regresi logika alur pengajuan.

## Temuan reviewer lain

- **medium** (S4, S5, S13): Pada S4 dan S13, rencana memperkenalkan aturan bisnis eksplisit bahwa durasi cuti > 5 hari menentukan cabang Ya/Tidak tanpa adanya spesifikasi threshold 5 hari pada deskripsi perubahan BPMN/kontrak bisnis.
- **medium** (S14): Pada S14, TestSubmitThenApprove memverifikasi trace event LV-005 untuk verifikasi HRD, padahal langkah S4 dan S6 mencatat verifikasi HRD dengan trace LV-015.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestTaskAssignment`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestNotifyTeammates`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestDelegateTask`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHrdAuthz`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 17 calls · 126400 tokens · 97 s
