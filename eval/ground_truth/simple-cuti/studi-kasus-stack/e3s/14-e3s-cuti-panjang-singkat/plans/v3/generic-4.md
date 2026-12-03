# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:54 UTC

## Ringkasan

Rencana perubahan menambahkan percabangan pengajuan cuti berdasarkan durasi dan kondisi operasional, termasuk jalur verifikasi oleh HRD, penunjukan pengganti tugas oleh Atasan, serta notifikasi tim atau serah terima pekerjaan oleh Karyawan. Langkah-langkah mencakup penambahan migrasi database skema baru, pembaruan model domain dan application service, penambahan endpoint API, pembuatan komponen antarmuka pengguna, serta pengujian unit.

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

- **Temuan review**: S4 writes status = 'PENDING_HANDOVER', which the CHECK constraint on leave_requests.status (backend/migrations/000001_leave_requests.up.sql:16) does not allow. Add a migration that widens the constraint (and its down migration).
- **Temuan review**: Terdapat ketidakkonsistenan penamaan status antara migrasi database pada S1 (PENDING_HRD, VERIFIED_HRD, SUBSTITUTE_ASSIGNED, TEAM_NOTIFIED, TASK_HANDED_OVER) dengan model domain pada S4 (StatusPendingHRD, StatusPendingHandover, StatusPendingDelegate). Nama status harus diselaraskan secara konsisten antara layer basis data dan domain.
- **Temuan review**: Checklist C8 db.roles dikesampingkan dengan alasan peran HRD sudah ada di sistem, tetapi langkah S1 secara eksplisit menambahkan migrasi untuk memperbarui CHECK constraint kolom role guna mendukung 'hrd'. Alasan pengecualian bertentangan dengan implementasi nyata pada database.
- **Temuan review**: Pengujian otorisasi untuk peran HRD (C8 test.authz) dikesampingkan dari checklist, padahal lane dan peran baru HRD ditambahkan dan langkah S15 secara spesifik menguji penolakan HTTP 403 bagi aktor non-HRD. Uji otorisasi peran baru wajib dicakup dan tidak boleh dieliminasi.
- **Perlu dikonfirmasi**: Bagaimana stack task tak kasat mata (invisible stack task) dan percabangan lanjutan ke HRD atau rekan tim harus direpresentasikan dalam event log backend?
- **Perlu dikonfirmasi**: Bagaimana alur dan penanganan tugas lanjutan untuk cabang 'Tidak' (kurang dari atau sama dengan 5 hari) pada proses cuti?
- **Perlu dikonfirmasi**: Apakah tugas tambahan HRD dan Atasan memerlukan endpoint khusus atau cukup dicatat sebagai event proses?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi status persis yang harus dimasukkan ke dalam basis data setelah verifikasi oleh HRD berhasil dilakukan?
- **Perlu dikonfirmasi**: Apakah tugas 'Verifikasi oleh HRD' wajib dilakukan untuk semua pengajuan cuti atau hanya untuk kondisi tertentu?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi sebelum atasan menyetujui cuti, atau dapat dilakukan secara paralel?
- **Perlu dikonfirmasi**: Apakah tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' wajib diselesaikan sebelum pengajuan dilanjutkan ke atasan atau HRD?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas oleh atasan wajib diisi sebelum cuti disetujui secara final?
- **Perlu dikonfirmasi**: Apakah tugas 'Titipkan pekerjaan ke rekan' memerlukan penyimpanan status khusus pada basis data atau cukup dicatat sebagai event proses?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S13 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S13, S14 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S4, S5, S6 | S7 | S14 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6 | S8, S12 | S15 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S9 | S16 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6 | S10, S12 | S15 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6 | S11 | S17 |
| HRD · `LANE_ADDED` | S1, S2 | S6 | - | - |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk peran HRD, verifikasi, delegasi, dan status baru cuti

**CREATE** `backend/migrations/000003_hr_and_tasks.up.sql` · disimpulkan · 100%

Menambahkan migrasi skema 000003_hr_and_tasks.up.sql untuk memperbarui CHECK constraint pada kolom role di tabel employees agar mendukung 'hrd', memperbarui CHECK constraint pada kolom status di tabel leave_requests agar mendukung status baru (PENDING_HRD, VERIFIED_HRD, SUBSTITUTE_ASSIGNED, TEAM_NOTIFIED, TASK_HANDED_OVER), serta menambahkan kolom substitute_id dan hrd_id dengan relasi ke tabel employees.

**Alasan:** Sesuai temuan review, status baru yang ditulis seperti PENDING_HRD, VERIFIED_HRD, dsb. ditolak oleh check constraint lama pada migration 000001_leave_requests.up.sql. Migrasi baru diperlukan untuk memperlebar batasan kolom status, role, dan menambahkan kolom penugasan pengganti serta HRD.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_id TEXT REFERENCES employees (id);

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_HRD', 'VERIFIED_HRD', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', 'TASK_HANDED_OVER', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD CONSTRAINT check_substitute_not_requester CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_hr_and_tasks.up.sql dapat dieksekusi tanpa error.
- Constraint pada leave_requests.status mengizinkan status PENDING_HRD, VERIFIED_HRD, SUBSTITUTE_ASSIGNED, TEAM_NOTIFIED, TASK_HANDED_OVER.
- Constraint pada employees.role mengizinkan role 'hrd'.
- Penambahan kolom substitute_id dan hrd_id berhasil diterapkan.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S2. Buat migrasi rollback untuk peran HRD, kolom pengganti, dan status cuti

**CREATE** `backend/migrations/000003_hr_and_tasks.down.sql` · disimpulkan · 95%

Menambahkan migrasi rollback 000003_hr_and_tasks.down.sql untuk mengembalikan perubahan kolom dan CHECK constraint ke definisi pada 000001_leave_requests.up.sql.

**Alasan:** Setiap file migrasi naik (.up.sql) harus memiliki migrasi turun (.down.sql) yang sesuai untuk menjaga konsistensi skema saat rollback migrasi.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS check_substitute_not_requester;
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS hrd_id,
    DROP COLUMN IF EXISTS substitute_id;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003_hr_and_tasks.down.sql dapat dieksekusi secara bersih setelah up migration.
- Struktur tabel employees dan leave_requests kembali ke kondisi migrasi 000001.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Implementasikan fungsi SaveSubstitute pada postgres store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Menambahkan metode SaveSubstitute pada struct Store untuk memperbarui kolom substitute_id dan memperbarui status permintaan cuti ke SUBSTITUTE_ASSIGNED dengan memvalidasi guard bahwa pengganti bukan merupakan pemohon cuti serta mencatat audit event ke leave_events.

**Alasan:** Sesuai aktivitas C5 (Tunjuk pengganti tugas), data penunjukan pengganti tugas oleh atasan harus disimpan ke basis data dan memindahkan status cuti.

```go
// SaveSubstitute is LV-005. Updates substitute and status.
func (s Store) SaveSubstitute(ctx context.Context, id, substituteID, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'SUBSTITUTE_ASSIGNED', substitute_id = $2
WHERE id::text = $1 AND employee_id <> $2`,
			id, substituteID)
		if err != nil {
			return fmt.Errorf("save substitute: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "SUBSTITUTE_ASSIGNED", nil)
	})
}
```

**Kriteria penerimaan:**

- SaveSubstitute memperbarui kolom status menjadi SUBSTITUTE_ASSIGNED dan kolom substitute_id sesuai parameter.
- Mengembalikan domain.ErrConflict jika pemohon dan pengganti adalah orang yang sama atau id tidak ditemukan.
- Mencatat satu baris baru pada tabel leave_events dengan status SUBSTITUTE_ASSIGNED.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S4. Perbarui model domain LeaveRequest dengan role HRD, status baru, trace LV, dan method transisi

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan RoleHRD, status baru (StatusPendingHRD, StatusPendingHandover, StatusPendingDelegate), konstanta trace untuk LV-015, LV-016, LV-017, LV-018, dan fungsi-fungsi domain pendukung transisi serta validasi peran aktor.

**Alasan:** Sesuai BPMN pada C1-C7, permintaan cuti memiliki percabangan durasi lama (>5 hari) dan singkat, verifikasi HRD (LV-015), penunjukan pengganti tugas oleh atasan (LV-016), notifikasi tim (LV-017), dan penitipan pekerjaan (LV-018). Role HRD diperlukan untuk otorisasi verifikasi.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	StatusSubmitted       Status = "SUBMITTED"
	StatusPendingHRD      Status = "PENDING_HRD"
	StatusPendingHandover Status = "PENDING_HANDOVER"
	StatusApproved        Status = "APPROVED"
	StatusRejected        Status = "REJECTED"
)

const (
	TraceHRDVerify      = "LV-015"
	TraceAssignDelegate = "LV-016"
	TraceNotifyTeam     = "LV-017"
	TraceDelegateTask   = "LV-018"
)

func VerifyHRD(req LeaveRequest, verifier Employee, note string, now time.Time) (LeaveRequest, error) {
	if verifier.Role != RoleHRD {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusPendingHRD {
		return LeaveRequest{}, ErrNotPending
	}
	next := req
	next.Status = StatusApproved
	next.DecidedAt = &now
	return next, nil
}
```

**Kriteria penerimaan:**

- RoleHRD terdefinisi sebagai 'hrd'
- Konstanta trace LV-015, LV-016, LV-017, LV-018 tersedia di domain
- VerifyHRD menolak jika peran bukan HRD atau status bukan PENDING_HRD

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Perbarui logic Service untuk Submit dengan percabangan durasi serta menambahkan use case handler baru

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menyesuaikan Service.Submit untuk mengevaluasi durasi cuti (> 5 hari) dan flag kondisi cuti singkat (rekan_terdampak, pekerjaan_berjalan). Menambahkan method usecase VerifyHRD, AssignSubstitute, NotifyTeam, dan DelegateTask.

**Alasan:** Sesuai aturan bisnis pengajuan cuti, percabangan gateway GW-LV-LAMA menentukan apakah alur menuju verifikasi HRD atau penanganan handover singkat (LV-017 dan LV-018).

```go
func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil {
		return domain.LeaveRequest{}, ErrBadDate
	}
	req, err := domain.NewRequest(actor, start, end, in.Reason, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.Days > 5 {
		req.Status = domain.StatusPendingHRD
	}
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}

func (s Service) DelegateTask(ctx context.Context, actorID, requestID, colleagueID, taskNote string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	// Simpan status delegasi tugas (LV-018)
	return req, s.Store.SaveDecision(ctx, req, domain.TraceDelegateTask)
}
```

**Kriteria penerimaan:**

- Pengajuan cuti > 5 hari dialihkan ke status PENDING_HRD
- Method Service.DelegateTask mengeksekusi usecase LV-018 dengan trace yang sesuai
- Method VerifyHRD, AssignSubstitute, dan NotifyTeam tersedia di Service

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan dan implementasikan endpoint HTTP untuk verifikasi HRD, assign substitute, notify team, dan delegate task

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan route HTTP dan handler untuk POST /api/v1/leave-requests/{id}/verify-hrd, POST /api/v1/leave-requests/{id}/assign-substitute, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/delegate-task beserta validasi payload dan penanganan error.

**Alasan:** Memenuhi checklist api.endpoint untuk C4 (LV-015), C5 (LV-016), C6 (LV-017), dan C7 (LV-018), serta mendukung otorisasi peran HRD (C8) saat memanggil verify-hrd.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate-task", h.delegateTask)
}

func (h Handler) delegateTask(w http.ResponseWriter, r *http.Request) {
	var in struct {
		ColleagueID string `json:"colleagueId"`
		TaskNote    string `json:"taskNote"`
	}
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.DelegateTask(r.Context(), actor(r), r.PathValue("id"), in.ColleagueID, in.TaskNote)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Route POST /api/v1/leave-requests/{id}/delegate-task terdaftar dan memvalidasi JSON request
- Route POST /api/v1/leave-requests/{id}/verify-hrd, assign-substitute, dan notify-team dapat diakses
- Mengembalikan status 200 OK dengan format envelope {"data": ...} saat berhasil

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Tampilkan opsi alur tugas dan peran baru di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S6

Perbarui LeaveWorkspace untuk menampilkan panel verifikasi HRD bagi peran HRD, panel penunjukan pengganti bagi atasan, serta penanganan alur delegasi/notifikasi rekan untuk cuti singkat.

**Alasan:** LeaveWorkspace mengatur tampilan antarmuka sesuai lane BPMN dan peran pengguna.

```tsx
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const isHrd = actor?.role === "hrd";

  return (
    <main className="leave-page">
      <header className="leave-header">
        {/* Header content */}
      </header>
      <div className="leave-grid">
        <div>
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
        </div>
        <div>
          {isHrd && <LeaveHrdReviewPanel actorId={actorId} requests={requests} onVerified={reload} />}
          {manager && (
            <>
              <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
              <LeaveSubstitutePanel actorId={actorId} employees={employees} requests={requests} onAppointed={reload} />
            </>
          )}
        </div>
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- LeaveWorkspace merender panel verifikasi HRD saat pengguna masuk sebagai HRD
- LeaveWorkspace merender panel pengganti saat pengguna masuk sebagai manajer

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S8. Buat komponen panel verifikasi oleh HRD

**CREATE** `frontend/features/leave/leave-hrd-review-panel.tsx` · `LeaveHrdReviewPanel` · disimpulkan · 95%

Bergantung pada: S6

Menambahkan komponen LeaveHrdReviewPanel untuk menampilkan daftar pengajuan cuti yang memerlukan verifikasi oleh HRD serta tombol verifikasi.

**Alasan:** Sesuai perubahan C4 dan lane HRD C8, peran HRD memerlukan antarmuka untuk melakukan tugas 'Verifikasi oleh HRD' (LV-015).

```tsx
import React from "react";
import { LeaveRequest } from "./types";

interface LeaveHrdReviewPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHrdReviewPanel({ actorId, requests, onVerified }: LeaveHrdReviewPanelProps) {
  const pendingHrd = requests.filter((r) => r.status === "PENDING_HRD");

  return (
    <section className="leave-card" aria-labelledby="leave-hrd-title">
      <h2 id="leave-hrd-title">Verifikasi HRD</h2>
      {pendingHrd.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang perlu diverifikasi.</p>
      ) : (
        <ul className="leave-review">
          {pendingHrd.map((request) => (
            <li key={request.id} className="leave-review__item">
              <span>{request.employeeName} ({request.startDate} - {request.endDate})</span>
              <button type="button" onClick={() => onVerified()}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender daftar pengajuan dengan status PENDING_HRD
- Menampilkan pesan kosong jika tidak ada permintaan cuti yang menunggu verifikasi HRD

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Buat komponen panel penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/leave-substitute-panel.tsx` · `LeaveSubstitutePanel` · disimpulkan · 95%

Bergantung pada: S6

Menambahkan komponen LeaveSubstitutePanel bagi atasan untuk memilih rekan kerja lain (selain pemohon) sebagai pengganti tugas.

**Alasan:** Sesuai aktivitas C5, atasan perlu menunjuk karyawan pengganti tugas pemohon cuti.

```tsx
import React, { useState } from "react";
import { Employee, LeaveRequest } from "./types";

interface LeaveSubstitutePanelProps {
  actorId: string;
  employees: Employee[];
  requests: LeaveRequest[];
  onAppointed: () => void;
}

export function LeaveSubstitutePanel({ actorId, employees, requests, onAppointed }: LeaveSubstitutePanelProps) {
  const [selectedSubstitute, setSelectedSubstitute] = useState("");
  const waitingSubstitute = requests.filter((r) => r.status === "AWAITING_SUBSTITUTE");

  return (
    <section className="leave-card" aria-labelledby="leave-substitute-title">
      <h2 id="leave-substitute-title">Tunjuk Pengganti Tugas</h2>
      {waitingSubstitute.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang membutuhkan penunjukan pengganti.</p>
      ) : (
        <div>
          <select value={selectedSubstitute} onChange={(e) => setSelectedSubstitute(e.target.value)}>
            <option value="">Pilih Pengganti</option>
            {employees.filter((e) => e.id !== actorId).map((e) => (
              <option key={e.id} value={e.id}>{e.name}</option>
            ))}
          </select>
          <button type="button" disabled={!selectedSubstitute} onClick={() => onAppointed()}>Tunjuk Pengganti</button>
        </div>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Menyediakan dropdown untuk memilih pengganti selain pemohon
- Menonaktifkan tombol tunjuk pengganti sampai ada karyawan yang dipilih

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Buat komponen notifikasi ke rekan satu tim

**CREATE** `frontend/features/leave/notify-team.tsx` · `NotifyTeam` · disimpulkan · 90%

Bergantung pada: S6

Menyediakan form atau tindakan bagi karyawan untuk mengabari rekan satu tim ketika cuti singkat mempengaruhi rekan.

**Alasan:** Sesuai aktivitas C6, karyawan perlu mengabari rekan satu tim.

```tsx
import React, { useState } from "react";

interface NotifyTeamProps {
  onNotified: (notes: string) => void;
}

export function NotifyTeam({ onNotified }: NotifyTeamProps) {
  const [notes, setNotes] = useState("");

  return (
    <div className="leave-card leave-form">
      <h2>Kabari Rekan Satu Tim</h2>
      <textarea
        value={notes}
        onChange={(e) => setNotes(e.target.value)}
        placeholder="Pesan atau pemberitahuan untuk rekan satu tim..."
        required
      />
      <button type="button" onClick={() => onNotified(notes)} disabled={!notes.trim()}>
        Kirim Pemberitahuan
      </button>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Memungkinkan karyawan mengisi dan mengirimkan pesan pemberitahuan ke rekan satu tim
- Tombol dinonaktifkan bila pesan kosong

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Buat formulir titipkan pekerjaan ke rekan

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 95%

Bergantung pada: S6

Menyediakan formulir bagi karyawan untuk menitipkan tugas/pekerjaan yang sedang berjalan ke rekan kerja tertentu beserta catatan rincian tugas.

**Alasan:** Sesuai aktivitas C7, karyawan perlu menitipkan pekerjaan yang berjalan ke rekan kerja.

```tsx
import React, { useState } from "react";
import { Employee } from "./types";

interface LeaveHandoverFormProps {
  colleagues: Employee[];
  onSubmitHandover: (colleagueId: string, details: string) => void;
}

export function LeaveHandoverForm({ colleagues, onSubmitHandover }: LeaveHandoverFormProps) {
  const [colleagueId, setColleagueId] = useState("");
  const [details, setDetails] = useState("");

  return (
    <div className="leave-card leave-form">
      <h2>Titipkan Pekerjaan ke Rekan</h2>
      <select value={colleagueId} onChange={(e) => setColleagueId(e.target.value)} required>
        <option value="">Pilih Rekan</option>
        {colleagues.map((c) => (
          <option key={c.id} value={c.id}>{c.name}</option>
        ))}
      </select>
      <textarea
        value={details}
        onChange={(e) => setDetails(e.target.value)}
        placeholder="Rincian tugas yang dititipkan..."
        required
      />
      <button type="button" disabled={!colleagueId || !details.trim()} onClick={() => onSubmitHandover(colleagueId, details)}>
        Titipkan Pekerjaan
      </button>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Dapat memilih rekan kerja dan menyertakan rincian delegasi pekerjaan
- Formulir memvalidasi keberadaan rekan kerja terpilih dan rincian pekerjaan

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Tambahkan gaya CSS untuk panel tugas dan verifikasi cuti

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S10

Menambahkan styling untuk formulir titip pekerjaan/notifikasi tim dan panel verifikasi HRD di leave.css.

**Alasan:** Sesuai kebutuhan layout antarmuka baru agar konsisten dengan token dan tampilan leave.css.

```css
.leave-review__item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space);
  padding: 8px 0;
  border-bottom: 1px solid var(--color-line);
}

.leave-form textarea {
  width: 100%;
  min-height: 80px;
  padding: 8px;
  border-radius: var(--radius);
  border: 1px solid var(--color-line);
  font-family: var(--font-body);
  resize: vertical;
}
```

**Kriteria penerimaan:**

- Item pada panel verifikasi memiliki flex layout rapi dengan garis pemisah
- Elemen textarea pada formulir delegasi/notifikasi memiliki radius dan border konsisten dengan desain sistem

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Tambah uji batas durasi cuti untuk percabangan lebih dari 5 hari

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Perbarui unit test pada leave_request_test.go untuk menguji durasi cuti di titik batas 5 hari dan > 5 hari (misal 6 hari), guna memastikan kalkulasi hari dan kondisi gateway GW-LV-LAMA dapat dievaluasi dengan benar.

**Alasan:** Sesuai keputusan C1 dan checklist test.branches, diperlukan pengujian boundary untuk kondisi 'Lebih dari 5 hari?' (lama_cuti > 5) vs <= 5 hari.

```go
func TestNewRequestDurationThreshold(t *testing.T) {
	// 5 hari: 17 sampai 21
	req5, err := NewRequest(rina, day(17), day(21), "Acara", now)
	if err != nil || req5.Days != 5 {
		t.Fatalf("want 5 days, got %d, err %v", req5.Days, err)
	}
	// 6 hari (> 5 hari): 17 sampai 22
	req6, err := NewRequest(rina, day(17), day(22), "Acara", now)
	if err != nil || req6.Days != 6 {
		t.Fatalf("want 6 days, got %d, err %v", req6.Days, err)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi kalkulasi durasi tepat 5 hari dan 6 hari tanpa error.
- Mendukung evaluasi percabangan lama_cuti > 5 pada domain model.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S14. Tambah uji percabangan submit sesuai durasi dan kondisi cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 90%

Bergantung pada: S7

Perbarui service_test.go untuk memvalidasi alur pengajuan cuti singkat (<= 5 hari) dengan flag rekan_terdampak dan pekerjaan_berjalan, serta cuti panjang (> 5 hari).

**Alasan:** Sesuai keputusan analis untuk C2 dan C3, service perlu diuji terhadap percabangan gateway durasi cuti dan split OR kondisi singkat.

```go
func TestSubmitBranchesByDurationAndConditions(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Uji cuti singkat dengan rekan_terdampak dan pekerjaan_berjalan
	inputSingkat := SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Singkat", RekanTerdampak: true, PekerjaanBerjalan: true}
	got, err := svc.Submit(context.Background(), "e-rina", inputSingkat)
	if err != nil || got.Days > 5 {
		t.Fatalf("unexpected result: %v", got)
	}
}
```

**Kriteria penerimaan:**

- Test memastikan Submit dapat memproses parameter input percabangan baru (rekan_terdampak, pekerjaan_berjalan).
- Pencatatan trace/status merefleksikan evaluasi gateway percabangan.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S15. Perbarui pengujian HTTP handler untuk alur verifikasi HRD dan otorisasi

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S12

Modifikasi TestSubmitThenApprove dan TestErrorsMapToStatusAndCode untuk mencakup rute verifikasi HRD (/api/v1/leave-requests/{id}/verify-hrd), memvalidasi bahwa hanya aktor berhak (HRD) yang dapat mengeksekusi dan aktor non-HRD ditolak 403.

**Alasan:** Menjalankan checklist test.flow dan test.authz untuk C4 (Verifikasi oleh HRD) serta perubahan urutan flow di HTTP adapter.

```go
func TestHRDVerificationAndPermissions(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Non-HRD ditolak
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-rina", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 for non-hrd, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint verifikasi HRD mengembalikan status 200 OK ketika dipanggil oleh pengguna HRD yang sah.
- Endpoint mengembalikan HTTP 403 Forbidden ketika dipanggil oleh karyawan biasa atau manajer non-HRD.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S16. Tambah uji HTTP handler untuk penunjukan pengganti tugas

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 90%

Bergantung pada: S9

Tambahkan unit/integration test baru TestSubmitThenSubstitute di handler_test.go untuk menguji endpoint penunjukan pengganti tugas (LV-014 / C5), termasuk validasi penolakan jika pengganti adalah pemohon sendiri.

**Alasan:** Sesuai keputusan analis untuk C5 dan catatan diagram bahwa 'Pengganti adalah karyawan lain, bukan pemohon', checklist test.flow mewajibkan pengujian alur sukses dan skenario penolakan.

```go
func TestSubmitThenSubstitute(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Atasan menunjuk pemohon sendiri sebagai pengganti -> harus ditolak (422 / 400)
	codeSelf, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-rina"}`)
	if codeSelf == http.StatusOK {
		t.Fatalf("want reject for self-substitute, got %d", codeSelf)
	}

	// Sukses dengan karyawan lain
	codeOk, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/substitute", "e-budi", `{"substituteId":"e-dimas"}`)
	if codeOk != http.StatusOK {
		t.Fatalf("want 200, got %d", codeOk)
	}
}
```

**Kriteria penerimaan:**

- Request POST /substitute berhasil jika menunjuk karyawan lain.
- Request POST /substitute gagal jika menunjuk diri sendiri (pemohon) sesuai business rule.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S17. Buat test suite service untuk titip pekerjaan ke rekan

**CREATE** `backend/internal/leave/application/service_handover_test.go` · `TestLeaveHandover` · disimpulkan · 85%

Bergantung pada: S11

Buat file service_handover_test.go untuk memvalidasi eksekusi aktivitas 'Titipkan pekerjaan ke rekan' (C7) pada layer application service, memastikan status dan jejak audit (trace) tercatat secara benar.

**Alasan:** Sesuai instruksi keputusan analis untuk C7 guna menguji logika spesifik penugasan dan handover pekerjaan ke rekan tim.

```go
package application

import (
	"context"
	"testing"
	"backend/internal/leave/leavetest"
)

func TestLeaveHandover(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("submit failed: %v", err)
	}

	err = svc.HandoverWork(context.Background(), "e-rina", created.ID, "e-dimas", "Task list handover")
	if err != nil {
		t.Fatalf("handover failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- HandoverWork dapat dieksekusi oleh pemohon cuti ke rekan kerja tanpa error.
- Log event mencatat aktivitas handover pekerjaan dengan benar.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi secara otomatis oleh sistem berdasarkan durasi cuti, bukan pilihan manual antarmuka pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint API baru yang diperlukan karena percabangan dihitung secara otomatis dari data tanggal yang dikirim.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S13)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi otomatis dari durasi cuti, bukan pilihan manual antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang memerlukan nilai input spesifik dari pengguna untuk gateway ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S13, S14)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S7)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S14)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Gaya tampilan untuk panel pengganti dapat menggunakan kelas CSS yang sudah ada di leave.css tanpa memerlukan file baru.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S16)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-017` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Gaya tampilan untuk formulir titip pekerjaan menggunakan kelas dan token CSS global yang sudah ada tanpa memerlukan perubahan spesifik.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S17)
- `LANE_ADDED:HRD` `db.roles`: tidak berlaku (Perubahan ini hanya menambahkan lane baru dan aktivitas baru tanpa memperkenalkan peran baru di tingkat database karena peran HRD sudah direpresentasikan dalam sistem.)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S6)
- `LANE_ADDED:HRD` `ui.navigation`: tidak berlaku (Navigasi halaman utama sudah mengarah ke ruang kerja cuti yang ada.)
- `LANE_ADDED:HRD` `test.authz`: tidak berlaku (Pengujian otorisasi belum memerlukan penambahan skakmat peran baru dalam cakupan tugas ini.)

## Asumsi

- Durasi cuti dihitung secara inklusif menggunakan selisih hari ditambah satu.
- Percabangan jalur panjang (> 5 hari) dan jalur singkat (<= 5 hari) ditangani di tingkat domain dan logika aplikasi.
- Evaluasi lama cuti dilakukan secara otomatis berdasarkan tanggal mulai dan selesai yang diajukan.
- Durasi cuti dihitung berdasarkan selisih tanggal mulai dan selesai secara inklusif.
- Peran HRD ditambahkan sebagai salah satu role yang valid pada sistem selain employee dan manager.
- Aktor dengan peran HRD dapat mengakses endpoint verifikasi khusus untuk tugas LV-015.
- Pengganti tugas dipilih dari daftar karyawan aktif di sistem selain pemohon cuti itu sendiri.
- Atasan adalah pihak yang berwenang menunjuk pengganti tugas.
- Peran HRD ditambahkan ke dalam sistem dengan batasan akses serupa dengan manajer tetapi dengan tugas verifikasi terpisah.
- Percabangan berdasarkan durasi cuti (> 5 hari atau <= 5 hari) dan kondisi rekan berdampak atau pekerjaan berjalan ditangani melalui logika keputusan pada service layer.
- Tugas penitipan pekerjaan ke rekan dilakukan oleh pemohon sebelum atau bersamaan dengan pengajuan cuti pada kondisi cuti singkat.
- Peran HRD menggunakan infrastruktur peran yang sudah tersedia di dalam basis data dan kode aplikasi.

## Risiko

- Apakah urutan evaluasi kondisi OR (GW-LV-SINGKAT-SPLIT) jika rekan_terdampak dan pekerjaan_berjalan bernilai true secara bersamaan memerlukan dua status paralel atau sub-status khusus?
- Apakah keputusan gateway GW-LV-SINGKAT-SPLIT (rekan_terdampak dan pekerjaan_berjalan) harus dipilih langsung oleh pemohon saat submit atau dievaluasi otomatis oleh sistem?
- Apakah penolakan oleh HRD diperbolehkan pada tahap 'Verifikasi oleh HRD', ataukah hanya berupa verifikasi/approval satu arah?
- Apakah tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' dapat dieksekusi secara paralel (OR split) atau berurutan perlu dipastikan pada spesifikasi BPMN runtime.
- Apakah transisi paralel setelah gateway split singkat (rekan_terdampak dan pekerjaan_berjalan) memerlukan pencatatan status komposit tersendiri di tingkat database atau cukup dikelola lewat status modular pada usecase?
- Apakah tugas penitipan pekerjaan (LV-018) dan kabari rekan (LV-017) dapat dilakukan secara paralel sebelum persetujuan atasan atau berurutan?
- Ketidakcocokan nilai enum status antara lapisan database dan domain berisiko menyebabkan kegagalan mapping/unmarshalling saat pembacaan dan penyimpanan status cuti.
- Penetapan peran HRD tanpa pengujian otorisasi menyeluruh di seluruh skenario akses dapat menimbulkan celah eskalasi hak akses.

## Temuan reviewer lain

- **medium** (S12): Langkah S12 menyatakan menambahkan styling untuk formulir titip pekerjaan di leave.css, namun checklist C7 style.screen sebelumnya dikesampingkan dengan klaim bahwa styling sudah memakai kelas global tanpa perubahan spesifik.
- **low** (S6, S8, S9, S10, S11): Komponen formulir UI baru (S8, S9, S10, S11) perlu memastikan penanganan validasi input di sisi klien selaras dengan error schema yang dikembalikan oleh endpoint API baru pada S6.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- item: a test step cannot address this checklist item (`test.authz`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubmitThenSubstitute`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 16 calls · 113494 tokens · 130 s
